import asyncio
import re
import time
from typing import Any, AsyncIterator, Awaitable, Callable, Optional
import httpx
import httpx2
from app.core.limits import (
    MAX_PERSONAL_LLM_ERROR_BYTES,
    MAX_PERSONAL_LLM_RECORD_BYTES,
    MAX_PERSONAL_LLM_RECORD_ITEMS,
    MAX_PERSONAL_LLM_RESPONSE_BYTES,
    MAX_PERSONAL_LLM_RESPONSE_SECONDS,
)
from app.core.ssrf_protection import IDENTITY_ENCODING, SSRFSafeHttpx2Transport, SSRFSafeTransport
LINE_END = re.compile(rb"\n")
SSE_EVENT_END = re.compile(rb"\n\r?\n")
LONGEST_RECORD_END = 3
TOO_LARGE_MESSAGE = "模型端點的回應超過大小上限，已中斷"
class ResponseLimitError(RuntimeError):
    pass
class LimitedResponseStream(httpx.AsyncByteStream, httpx2.AsyncByteStream):
    def __init__(self, stream: Any, max_bytes: int, record_end: "Optional[re.Pattern[bytes]]", deadline: float, cut_off: bool = False) -> None:
        self._stream = stream
        self._max_bytes = max_bytes
        self._record_end = record_end
        self._deadline = deadline
        self._cut_off = cut_off
    async def __aiter__(self) -> AsyncIterator[bytes]:
        received = 0
        pending = bytearray()
        async for chunk in self._stream:
            if time.monotonic() > self._deadline:
                raise ResponseLimitError(f"模型端點的回應超過 {MAX_PERSONAL_LLM_RESPONSE_SECONDS} 秒，已中斷")
            received += len(chunk)
            search_from = max(0, len(pending) + 1 - LONGEST_RECORD_END)
            pending += chunk
            complete = 0
            for match in self._record_end.finditer(pending, search_from) if self._record_end else ():
                if match.end() - complete > MAX_PERSONAL_LLM_RECORD_ITEMS:
                    self._require_few_items(pending, complete, match.end())
                complete = match.end()
            if self._cut_off and received >= self._max_bytes:
                yield bytes(pending[:self._max_bytes])
                return
            if received > self._max_bytes or len(pending) - complete > MAX_PERSONAL_LLM_RECORD_BYTES:
                raise ResponseLimitError(TOO_LARGE_MESSAGE)
            if complete:
                records = bytes(pending[:complete])
                del pending[:complete]
                yield records
        if pending:
            self._require_few_items(pending, 0, len(pending))
            yield bytes(pending)
    def _require_few_items(self, data: bytearray, start: int, end: int) -> None:
        if sum(data.count(mark, start, end) for mark in (b"[", b"{", b",")) > MAX_PERSONAL_LLM_RECORD_ITEMS:
            raise ResponseLimitError(TOO_LARGE_MESSAGE)
    async def aclose(self) -> None:
        await self._stream.aclose()
async def _send_limited(send: Callable[[Any], Awaitable[Any]], request: Any, record_end: "re.Pattern[bytes]") -> Any:
    deadline = time.monotonic() + MAX_PERSONAL_LLM_RESPONSE_SECONDS
    try:
        async with asyncio.timeout(MAX_PERSONAL_LLM_RESPONSE_SECONDS):
            response = await send(request)
    except (httpx.DecodingError, httpx2.DecodingError) as exc:
        raise ResponseLimitError("模型端點回傳了壓縮過的內容，個人連線不接受") from exc
    response.headers.pop("Set-Cookie", None)
    if not response.is_success:
        response.stream = LimitedResponseStream(response.stream, MAX_PERSONAL_LLM_ERROR_BYTES, None, deadline, cut_off=True)
    elif request.method == "POST":
        max_bytes = MAX_PERSONAL_LLM_RESPONSE_BYTES if response.status_code == 200 else MAX_PERSONAL_LLM_RECORD_BYTES
        response.stream = LimitedResponseStream(response.stream, max_bytes, record_end, deadline)
    else:
        response.stream = LimitedResponseStream(response.stream, MAX_PERSONAL_LLM_RECORD_BYTES, None, deadline)
    return response
class PersonalLlmTransport(SSRFSafeTransport):
    accepted_encodings = IDENTITY_ENCODING
    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        return await _send_limited(super().handle_async_request, request, LINE_END)
class PersonalLlmHttpx2Transport(SSRFSafeHttpx2Transport):
    accepted_encodings = IDENTITY_ENCODING
    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        return await _send_limited(super().handle_async_request, request, SSE_EVENT_END)