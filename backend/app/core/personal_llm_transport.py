import asyncio
import re
import time
from typing import Any, AsyncIterator, Awaitable, Callable
import httpx
import httpx2
from app.core.limits import (
    MAX_PERSONAL_LLM_RECORD_BYTES,
    MAX_PERSONAL_LLM_RECORD_LINES,
    MAX_PERSONAL_LLM_RESPONSE_BYTES,
    MAX_PERSONAL_LLM_RESPONSE_SECONDS,
)
from app.core.ssrf_protection import SSRFSafeHttpx2Transport, SSRFSafeTransport
LINE_END = re.compile(rb"\n")
SSE_EVENT_END = re.compile(rb"\r\n\r\n|\n\n|\r\r")
LONGEST_RECORD_END = 4
class ResponseLimitError(RuntimeError):
    pass
class LimitedResponseStream(httpx.AsyncByteStream, httpx2.AsyncByteStream):
    def __init__(self, stream: Any, max_bytes: int, record_end: "re.Pattern[bytes]", deadline: float) -> None:
        self._stream = stream
        self._max_bytes = max_bytes
        self._record_end = record_end
        self._deadline = deadline
    async def __aiter__(self) -> AsyncIterator[bytes]:
        received = record_bytes = record_lines = 0
        tail = b""
        async for chunk in self._stream:
            if time.monotonic() > self._deadline:
                raise ResponseLimitError(f"模型端點的回應超過 {MAX_PERSONAL_LLM_RESPONSE_SECONDS} 秒，已中斷")
            received += len(chunk)
            record_start = 0
            for match in self._record_end.finditer(tail + chunk):
                record_start = max(0, match.end() - len(tail))
            tail = (tail + chunk)[1 - LONGEST_RECORD_END:]
            if record_start:
                record_bytes = record_lines = 0
            record_bytes += len(chunk) - record_start
            record_lines += chunk.count(b"\n", record_start) + chunk.count(b"\r", record_start)
            if received > self._max_bytes or record_bytes > MAX_PERSONAL_LLM_RECORD_BYTES or record_lines > MAX_PERSONAL_LLM_RECORD_LINES:
                raise ResponseLimitError("模型端點的回應超過大小上限，已中斷")
            yield chunk
    async def aclose(self) -> None:
        await self._stream.aclose()
async def _send_limited(send: Callable[[Any], Awaitable[Any]], request: Any, record_end: "re.Pattern[bytes]") -> Any:
    request.headers["Accept-Encoding"] = "identity"
    deadline = time.monotonic() + MAX_PERSONAL_LLM_RESPONSE_SECONDS
    async with asyncio.timeout(MAX_PERSONAL_LLM_RESPONSE_SECONDS):
        response = await send(request)
    if response.headers.get("Content-Encoding", "identity").strip().lower() != "identity":
        await response.aclose()
        raise ResponseLimitError("模型端點回傳了壓縮過的內容，個人連線不接受")
    is_stream = request.method == "POST" and response.status_code == 200
    max_bytes = MAX_PERSONAL_LLM_RESPONSE_BYTES if is_stream else MAX_PERSONAL_LLM_RECORD_BYTES
    response.stream = LimitedResponseStream(response.stream, max_bytes, record_end, deadline)
    return response
class PersonalLlmTransport(SSRFSafeTransport):
    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        return await _send_limited(super().handle_async_request, request, LINE_END)
class PersonalLlmHttpx2Transport(SSRFSafeHttpx2Transport):
    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        return await _send_limited(super().handle_async_request, request, SSE_EVENT_END)