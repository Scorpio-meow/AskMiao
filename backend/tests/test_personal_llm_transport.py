import asyncio
import json
import time
import anthropic
import httpx
import httpx2
import pytest
import pytest_asyncio
from app.core import llm_client, personal_llm_transport as transport_module
from app.core.llm_client import LlmEndpoint
from app.core.personal_llm_transport import LINE_END, SSE_EVENT_END, LimitedResponseStream, ResponseLimitError
from app.services.llm_connections import describe_connection_error
PERSONAL = LlmEndpoint("openai", "https://models.example.com/v1", "k", None, True)
QUESTION = [{"role": "user", "content": "hi"}]
class ChunkStream(httpx.AsyncByteStream):
    def __init__(self, chunks, pause=0.0):
        self.chunks = chunks
        self.pause = pause
        self.closed = False
    async def __aiter__(self):
        for chunk in self.chunks:
            await asyncio.sleep(self.pause)
            yield chunk
    async def aclose(self):
        self.closed = True
@pytest.fixture
def small_limits(monkeypatch):
    monkeypatch.setattr(transport_module, "MAX_PERSONAL_LLM_RESPONSE_BYTES", 1_000)
    monkeypatch.setattr(transport_module, "MAX_PERSONAL_LLM_RECORD_BYTES", 200)
    monkeypatch.setattr(transport_module, "MAX_PERSONAL_LLM_RECORD_LINES", 5)
@pytest_asyncio.fixture
async def personal_client(monkeypatch, public_dns):
    monkeypatch.setattr(llm_client, "_public_http_client", None)
    yield
    await llm_client._public_http_client.aclose()
async def read(chunks, record_end=LINE_END, max_bytes=1_000, seconds=60.0):
    stream = LimitedResponseStream(ChunkStream(chunks), max_bytes, record_end, time.monotonic() + seconds)
    return b"".join([chunk async for chunk in stream])
@pytest.mark.asyncio
@pytest.mark.parametrize("chunks, record_end", [
    ([b"a" * 199 + b"\n"] * 5, LINE_END),
    ([b"a" * 150, b"a" * 50 + b"\nb"], LINE_END),
    ([b"event: x\ndata: 1\n\n"] * 20, SSE_EVENT_END),
    ([b"event: x\r\ndata: 1\r\n\r\n"] * 20, SSE_EVENT_END),
    ([b"event: x\n", b"data: 1\n", b"\n"] * 20, SSE_EVENT_END),
    ([b"data: 1\r", b"\n\r", b"\n"] * 20, SSE_EVENT_END),
])
async def test_responses_within_the_limits_pass_unchanged(small_limits, chunks, record_end):
    assert await read(chunks, record_end) == b"".join(chunks)
@pytest.mark.asyncio
@pytest.mark.parametrize("chunks, record_end", [
    ([b"a" * 100 + b"\n"] * 10, LINE_END),
    ([b"a" * 100, b"a" * 101], LINE_END),
    ([b"x\n" + b"a" * 201], LINE_END),
    ([b"a\n"] * 6, SSE_EVENT_END),
    ([b"data: x\n\n" + b"a\r" * 6], SSE_EVENT_END),
])
async def test_total_record_and_line_limits_stop_the_response(small_limits, chunks, record_end):
    with pytest.raises(ResponseLimitError, match="大小上限"):
        await read(chunks, record_end)
@pytest.mark.asyncio
async def test_a_response_that_never_ends_is_stopped_at_the_deadline():
    with pytest.raises(ResponseLimitError, match="秒"):
        await read([b"a\n"], seconds=-1.0)
@pytest.mark.asyncio
async def test_personal_connections_refuse_compressed_responses(upstream, personal_client):
    stream = ChunkStream([b"compressed"])
    upstream["handler"] = lambda request: httpx.Response(200, headers={"Content-Encoding": "gzip"}, stream=stream)
    with pytest.raises(ResponseLimitError, match="壓縮"):
        await llm_client.list_models(PERSONAL)
    assert upstream["sent"][0].headers["accept-encoding"] == "identity"
    assert stream.closed
@pytest.mark.asyncio
async def test_only_successful_streams_get_the_larger_limit(small_limits, upstream, personal_client):
    lines = [b": ping\n" * 50, b'data: {"choices": [{"delta": {"content": "ok"}}]}\n']
    upstream["handler"] = lambda request: httpx.Response(200, stream=ChunkStream(lines))
    assert (await llm_client.chat_completion(QUESTION, endpoint=PERSONAL, model_name="m"))["content"] == "ok"
    upstream["handler"] = lambda request: httpx.Response(500, stream=ChunkStream(lines))
    with pytest.raises(ResponseLimitError):
        await llm_client.chat_completion(QUESTION, endpoint=PERSONAL, model_name="m")
    upstream["handler"] = lambda request: httpx.Response(200, stream=ChunkStream(lines))
    with pytest.raises(ResponseLimitError):
        await llm_client.list_models(PERSONAL)
@pytest.mark.asyncio
async def test_waiting_for_the_response_headers_counts_toward_the_time_limit(monkeypatch, upstream, personal_client):
    monkeypatch.setattr(transport_module, "MAX_PERSONAL_LLM_RESPONSE_SECONDS", 0.05)
    async def never_answers(request):
        await asyncio.sleep(30)
    upstream["handler"] = never_answers
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(llm_client.list_models(PERSONAL), 5)
def test_claude_connections_report_why_the_response_was_stopped():
    error = anthropic.APIConnectionError(request=httpx.Request("POST", "https://models.example.com"))
    error.__cause__ = ResponseLimitError("模型端點的回應超過大小上限，已中斷")
    assert describe_connection_error(error) == "模型端點的回應超過大小上限，已中斷"
def test_one_reply_cannot_pile_up_tool_calls_or_text(monkeypatch):
    monkeypatch.setattr(llm_client, "MAX_TOOL_CALLS_PER_REPLY", 2)
    monkeypatch.setattr(llm_client, "MAX_REPLY_TEXT_CHARS", 4)
    message = {}
    llm_client._merge_delta(message, {"content": "ab", "tool_calls": [{"index": 0, "id": "a"}, {"index": 1, "id": "b"}]})
    llm_client._merge_delta(message, {"content": "cd", "tool_calls": [{"index": 1, "function": {"arguments": "{}"}}]})
    assert message["content"] == "abcd" and len(message["tool_calls"]) == 2
    with pytest.raises(RuntimeError, match="工具呼叫超過 2 個"):
        llm_client._merge_delta(message, {"tool_calls": [{"index": 2, "id": "c"}]})
    with pytest.raises(RuntimeError, match="超過 4 個字元"):
        llm_client._merge_delta(message, {"content": "e"})
@pytest.mark.asyncio
async def test_ollama_replies_share_the_tool_call_limit(monkeypatch):
    monkeypatch.setattr(llm_client, "MAX_TOOL_CALLS_PER_REPLY", 2)
    line = b'{"message": {"tool_calls": [{}, {}, {}]}}\n'
    monkeypatch.setattr(llm_client, "_http_client", httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(200, content=line))))
    with pytest.raises(RuntimeError, match="工具呼叫超過 2 個"):
        await llm_client.chat_completion(QUESTION, endpoint=LlmEndpoint("ollama", "http://localhost:11434", None, None, False), model_name="m")
@pytest.mark.asyncio
@pytest.mark.parametrize("provider, model, chat", [("anthropic", "claude-opus-5-5", "_anthropic_chat"), ("openai", "gpt-6-sol", "_responses_chat"), ("ollama", "m", "_ollama_chat"), ("vllm", "m", "_openai_chat")])
@pytest.mark.parametrize("message, error", [({"content": "abcde"}, "超過 4 個字元"), ({"content": "", "tool_calls": [{}, {}, {}]}, "工具呼叫超過 2 個")])
async def test_every_provider_shares_the_reply_limits(monkeypatch, provider, model, chat, message, error):
    monkeypatch.setattr(llm_client, "MAX_TOOL_CALLS_PER_REPLY", 2)
    monkeypatch.setattr(llm_client, "MAX_REPLY_TEXT_CHARS", 4)
    async def reply(*args):
        return {"role": "assistant", **message}, {}
    monkeypatch.setattr(llm_client, chat, reply)
    with pytest.raises(RuntimeError, match=error):
        await llm_client.chat_completion(QUESTION, endpoint=LlmEndpoint(provider, "http://localhost:1/v1", "k", None, False), model_name=model)
@pytest.mark.asyncio
@pytest.mark.parametrize("provider, model, line", [
    ("vllm", "m", b'data: {"choices": [{"delta": {"content": "ab"}}]}\n'),
    ("openai", "gpt-6-sol", b'data: {"type": "response.output_text.delta", "delta": "ab"}\n'),
    ("ollama", "m", b'{"message": {"content": "ab"}}\n'),
    ("ollama", "m", b'{"message": {"thinking": "ab"}}\n'),
])
async def test_reading_stops_as_soon_as_a_reply_is_too_long(monkeypatch, provider, model, line):
    monkeypatch.setattr(llm_client, "MAX_REPLY_TEXT_CHARS", 4)
    read_lines = []
    async def lines():
        for _ in range(100):
            read_lines.append(line)
            yield line
    monkeypatch.setattr(llm_client, "_http_client", httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(200, content=lines()))))
    shown = []
    with pytest.raises(RuntimeError, match="超過 4 個字元"):
        await llm_client.chat_completion(QUESTION, endpoint=LlmEndpoint(provider, "http://localhost:1/v1", "k", None, False), model_name=model, on_text=shown.append)
    assert len(read_lines) < 10 and len("".join(shown)) <= 4
@pytest.mark.asyncio
async def test_claude_replies_and_model_lists_stop_at_their_limits(monkeypatch):
    monkeypatch.setattr(llm_client, "MAX_REPLY_TEXT_CHARS", 4)
    requests = []
    def event(kind, **body):
        return f"event: {kind}\ndata: {json.dumps({'type': kind, **body})}\n\n"
    def reply(request):
        requests.append(request)
        if request.method == "GET":
            return httpx2.Response(200, json={"data": [{"id": "m1", "type": "model", "display_name": "m", "created_at": "2026-01-01T00:00:00Z"}], "has_more": True, "first_id": "m1", "last_id": "m1"})
        message = {"id": "m", "type": "message", "role": "assistant", "model": "x", "content": [], "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}
        delta = event("content_block_delta", index=0, delta={"type": "text_delta", "text": "ab"})
        body = event("message_start", message=message) + event("content_block_start", index=0, content_block={"type": "text", "text": ""}) + delta * 50
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=body.encode())
    async def limit(*args):
        return 100
    monkeypatch.setattr(llm_client, "_anthropic_max_tokens", limit)
    monkeypatch.setattr(llm_client, "_anthropic_http_client", lambda public_only: httpx2.AsyncClient(transport=httpx2.MockTransport(reply)))
    endpoint = LlmEndpoint("anthropic", "http://localhost:1", "k", None, False)
    assert await llm_client.list_models(endpoint) == ["m1"]
    assert len(requests) == 1
    shown = []
    with pytest.raises(RuntimeError, match="超過 4 個字元"):
        await llm_client.chat_completion(QUESTION, endpoint=endpoint, model_name="claude-opus-5-5", on_text=shown.append)
    assert shown == ["ab", "ab"]
@pytest.mark.asyncio
async def test_streamed_answers_stop_at_the_text_limit(monkeypatch):
    monkeypatch.setattr(llm_client, "MAX_REPLY_TEXT_CHARS", 4)
    async def chunks(*args):
        for text in ("ab", "cd", "e", "f"):
            yield text
    monkeypatch.setattr(llm_client, "_ollama_stream", chunks)
    received = []
    with pytest.raises(RuntimeError, match="超過 4 個字元"):
        async for chunk in llm_client.stream_completion(QUESTION, endpoint=LlmEndpoint("ollama", "http://localhost:11434", None, None, False), model_name="m"):
            received.append(chunk)
    assert received == ["ab", "cd"]
@pytest.mark.asyncio
@pytest.mark.parametrize("public_only", [False, True])
async def test_claude_connections_do_not_follow_redirects(monkeypatch, public_only):
    monkeypatch.setattr(llm_client, "_anthropic_http_clients", {})
    client = llm_client._anthropic_http_client(public_only)
    assert client.follow_redirects is False
    await client.aclose()