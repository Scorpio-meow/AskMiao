import asyncio
import itertools
import json
import time
import anthropic
import httpx
import httpx2
import pytest
import pytest_asyncio
from app.core import llm_client, personal_llm_transport as transport_module
from app.core.llm_client import LlmEndpoint
from app.core.personal_llm_transport import LINE_END, SSE_EVENT_END, LimitedResponseStream, PersonalLlmHttpx2Transport, ResponseLimitError
from app.core.ssrf_protection import DnsPool
from app.services.llm_connections import describe_connection_error, validate_connection
PERSONAL = LlmEndpoint("openai", "https://models.example.com/v1", "k", None, True)
QUESTION = [{"role": "user", "content": "hi"}]
class ChunkStream(httpx.AsyncByteStream, httpx2.AsyncByteStream):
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
    monkeypatch.setattr(transport_module, "MAX_PERSONAL_LLM_ERROR_BYTES", 100)
    monkeypatch.setattr(transport_module, "MAX_PERSONAL_LLM_RECORD_ITEMS", 20)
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
    ([b"data: x\ndata: y\n" * 5, b"\n"] * 5, SSE_EVENT_END),
    ([b"\n" * 1_000], SSE_EVENT_END),
    ([b"[[],{}]\n"] * 20, LINE_END),
    ([b"[" + b"[],", b"[]" * 9 + b"]\n"] * 5, LINE_END),
])
async def test_responses_within_the_limits_pass_unchanged(small_limits, chunks, record_end):
    assert await read(chunks, record_end) == b"".join(chunks)
@pytest.mark.asyncio
@pytest.mark.parametrize("chunks, record_end", [
    ([b"a" * 100 + b"\n"] * 10, LINE_END),
    ([b"a" * 100, b"a" * 101], LINE_END),
    ([b"x\n" + b"a" * 201], LINE_END),
    ([b"a\n"] * 101, SSE_EVENT_END),
    ([b"data: x\n\n" + b"\r" * 201], SSE_EVENT_END),
    ([b"data: [[[[[[[[[[\n", b"data: [[[[[[[[[[[\n\n"], SSE_EVENT_END),
    ([b"[]," * 6, b"[]," * 5], LINE_END),
    ([b"data: x\n\n" + b"{" * 21], SSE_EVENT_END),
])
async def test_total_record_and_line_limits_stop_the_response(small_limits, chunks, record_end):
    with pytest.raises(ResponseLimitError, match="大小上限"):
        await read(chunks, record_end)
async def sse_events(pieces):
    return [event for piece in pieces async for event in llm_client._sse_events(httpx2.Response(200, content=piece))]
@pytest.mark.asyncio
async def test_no_claude_event_is_split_over_two_pieces():
    for length in range(1, 6):
        for body in map(b"".join, itertools.product((b"event:a", b"data:1", b"\r", b"\n"), repeat=length)):
            whole = await sse_events([body])
            splits = [[body], [body[index:index + 1] for index in range(len(body))], *([body[:index], body[index:]] for index in range(1, len(body)))]
            for chunks in splits:
                stream = LimitedResponseStream(ChunkStream(chunks), 1_000, SSE_EVENT_END, time.monotonic() + 60)
                pieces = [piece async for piece in stream]
                assert b"".join(pieces) == body
                assert await sse_events(pieces) == whole
@pytest.mark.asyncio
@pytest.mark.parametrize("status", [200, 201, 206])
async def test_every_successful_stream_has_a_limit_for_one_record(small_limits, monkeypatch, public_dns, status):
    async def send(self, request):
        return httpx2.Response(status, stream=ChunkStream([b"data: [[[[[[[[[[[\n", b"data: [[[[[[[[[[[\n\n", b"data: 1\n\n"]))
    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", send)
    async with httpx2.AsyncClient(transport=PersonalLlmHttpx2Transport(DnsPool.PERSONAL_LLM)) as client:
        with pytest.raises(ResponseLimitError, match="大小上限"):
            async with client.stream("POST", "https://models.example.com/v1/messages") as response:
                async for _ in response.aiter_bytes():
                    pytest.fail("record was passed on")
def personal_claude(monkeypatch, send):
    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", send)
    monkeypatch.setattr(llm_client, "_anthropic_output_limits", {("https://models.example.com", "m"): 100})
    monkeypatch.setattr(llm_client, "_anthropic_http_clients", {})
    return LlmEndpoint("anthropic", "https://models.example.com", "k", None, True)
@pytest.mark.asyncio
@pytest.mark.parametrize("status", [200, 201])
async def test_a_long_claude_event_is_not_copied_for_every_line(monkeypatch, public_dns, status):
    async def seconds(long_line, short_lines):
        start = {"type": "message_start", "message": {"content": [{"type": "text", "text": "ok"}]}}
        body = f"event: message_start\ndata: {json.dumps(start)}\n\nevent: x\n: ".encode() + b"a" * long_line + b"\n" + b":\n" * short_lines + b"\n"
        async def send(self, request):
            return httpx2.Response(status, stream=ChunkStream([body]))
        endpoint = personal_claude(monkeypatch, send)
        timings = []
        for _ in range(3):
            started = time.perf_counter()
            assert (await llm_client.chat_completion(QUESTION, endpoint=endpoint, model_name="m"))["content"] == "ok"
            timings.append(time.perf_counter() - started)
        return min(timings)
    long_line, short_lines = await seconds(500_000, 1), await seconds(1, 3_000)
    assert await seconds(500_000, 3_000) < 4 * (long_line + short_lines)
@pytest.mark.asyncio
async def test_only_the_beginning_of_an_error_reply_is_read(monkeypatch, public_dns):
    monkeypatch.setattr(transport_module, "MAX_PERSONAL_LLM_ERROR_BYTES", 100)
    async def error_text(chunks):
        read_chunks = []
        async def body():
            for chunk in chunks:
                read_chunks.append(chunk)
                yield chunk
        async def send(self, request):
            stream = httpx2.Response(400, content=body()).stream
            return httpx2.Response(400, stream=stream)
        with pytest.raises(anthropic.BadRequestError) as failure:
            await llm_client.chat_completion(QUESTION, endpoint=personal_claude(monkeypatch, send), model_name="m")
        return describe_connection_error(failure.value), len(read_chunks)
    assert await error_text([b'{"error": {"message": "', "模型不存在".encode(), b'"}}']) == ("API 回應錯誤 (400): 400 模型不存在 (path: /v1/messages)", 3)
    assert await error_text([b"a" * 60] * 50) == ("API 回應錯誤 (400): 400 " + "a" * 100 + " (path: /v1/messages)", 2)
@pytest.mark.asyncio
async def test_error_replies_with_many_objects_cost_about_as_much_as_plain_text(monkeypatch, public_dns):
    async def seconds(failed_checks):
        body = json.dumps({"error": {"type": "x", "message": "m", "details": {"error_code": "storage_verification_failed", "failed_checks": failed_checks}}}).encode()
        async def send(self, request):
            return httpx2.Response(400, stream=ChunkStream([body]))
        endpoint = personal_claude(monkeypatch, send)
        timings = []
        for _ in range(3):
            started = time.perf_counter()
            with pytest.raises(anthropic.BadRequestError):
                await llm_client.chat_completion(QUESTION, endpoint=endpoint, model_name="m")
            timings.append(time.perf_counter() - started)
        return min(timings)
    assert await seconds([{}] * 5_000) < 5 * await seconds(["x" * 20_000])
@pytest.mark.asyncio
async def test_events_with_many_data_lines_pass_unchanged():
    chunks = [b"event: x\n" + b"data: 1\n" * 1_500 + b"\n", b"data: " + b"a" * 1_000_000 + b"\n\n"]
    body = await read(chunks, SSE_EVENT_END, max_bytes=2_000_000)
    assert body == b"".join(chunks)
    assert await sse_events([body]) == [("x", "\n".join(["1"] * 1_500))]
@pytest.mark.asyncio
async def test_long_formatted_model_lists_pass_unchanged(monkeypatch, public_dns):
    body = json.dumps({"data": [{"id": f"m{number}", "object": "model"} for number in range(3_000)]}, indent=2).encode()
    async def send(self, request):
        return httpx2.Response(200, stream=ChunkStream([body[:60_000], body[60_000:]]))
    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", send)
    async with httpx2.AsyncClient(transport=PersonalLlmHttpx2Transport(DnsPool.PERSONAL_LLM)) as client:
        assert (await client.get("https://models.example.com/v1/models")).content == body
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
    with pytest.raises(RuntimeError, match="500") as failure:
        await llm_client.chat_completion(QUESTION, endpoint=PERSONAL, model_name="m")
    assert str(failure.value).endswith((": ping\n" * 50)[:100])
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
    monkeypatch.setattr(llm_client, "MAX_REPLY_TEXT_CHARS", 6)
    reply = llm_client._ChatCompletionReply()
    reply.add({"content": "ab", "tool_calls": [{"index": 0, "id": "a"}, {"index": 1, "id": "b"}]})
    reply.add({"content": "cd", "tool_calls": [{"index": 1, "function": {"arguments": "{}"}}]})
    message = reply.message()
    assert message["content"] == "abcd" and len(message["tool_calls"]) == 2
    with pytest.raises(RuntimeError, match="工具呼叫超過 2 個"):
        reply.add({"tool_calls": [{"index": 2, "id": "c"}]})
    with pytest.raises(RuntimeError, match="超過 6 個字元"):
        reply.add({"content": "e"})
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
@pytest.mark.asyncio
async def test_unfinished_records_are_passed_on_in_one_piece():
    chunks = [b"data: " + b"a" * 90] + [b"b"] * 50 + [b"\n\ndata: 1", b"\n\ndata: 2\n\nda", b"ta: 3"]
    stream = LimitedResponseStream(ChunkStream(chunks), 1_000, SSE_EVENT_END, time.monotonic() + 60)
    assert [chunk async for chunk in stream] == [b"data: " + b"a" * 90 + b"b" * 50 + b"\n\n", b"data: 1\n\ndata: 2\n\n", b"data: 3"]
@pytest.mark.asyncio
@pytest.mark.parametrize("provider, model, line, final_answer", [
    ("openai", "gpt-6-sol", b'data: {"type": "response.output_text.delta", "delta": [[]]}\n', False),
    ("vllm", "m", b'data: {"choices": [{"delta": {"content": [[]]}}]}\n', True),
    ("ollama", "m", b'{"message": {"content": [[]]}}\n', False),
    ("ollama", "m", b'{"message": {"content": [[]]}}\n', True),
    ("ollama", "m", b'{"message": {"thinking": [[]]}}\n', False),
])
async def test_text_that_is_not_a_string_stops_the_reply_at_once(monkeypatch, provider, model, line, final_answer):
    read_lines = []
    async def lines():
        for _ in range(5):
            read_lines.append(line)
            yield line
    async def no_limit(*args):
        return None
    monkeypatch.setattr(llm_client, "_vllm_output_tokens", no_limit)
    monkeypatch.setattr(llm_client, "_http_client", httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(200, content=lines()))))
    endpoint = LlmEndpoint(provider, "http://localhost:1/v1", "k", None, False)
    with pytest.raises(RuntimeError, match="格式不正確"):
        if final_answer:
            async for _ in llm_client.stream_completion(QUESTION, endpoint=endpoint, model_name=model):
                pass
        else:
            await llm_client.chat_completion(QUESTION, endpoint=endpoint, model_name=model)
    assert len(read_lines) == 1
@pytest.mark.asyncio
async def test_personal_models_and_page_reading_count_lookups_separately(monkeypatch, upstream, personal_client, public_dns):
    monkeypatch.setattr(llm_client, "_anthropic_http_clients", {})
    upstream["handler"] = lambda request: httpx.Response(200, json={"data": [{"id": "m"}]})
    await llm_client.list_models(PERSONAL)
    await validate_connection("openai", PERSONAL.api_base, True, ["m"], None, True)
    assert public_dns.call_count == 2
    assert {call.args[2] for call in public_dns.call_args_list} == {DnsPool.PERSONAL_LLM}
    claude = llm_client._anthropic_http_client(True)
    assert claude._transport._dns_pool is DnsPool.PERSONAL_LLM
    await claude.aclose()
@pytest.mark.asyncio
async def test_personal_endpoints_cannot_leave_cookies_in_the_shared_client(upstream, personal_client):
    upstream["handler"] = lambda request: httpx.Response(200, json={"data": [{"id": "m"}]}, headers=[("Set-Cookie", "a=1"), ("Set-Cookie", "b=2")])
    for _ in range(2):
        assert await llm_client.list_models(PERSONAL) == ["m"]
    assert "cookie" not in upstream["sent"][1].headers
    assert not llm_client._public_http_client.cookies