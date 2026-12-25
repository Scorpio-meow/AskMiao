import asyncio
import ipaddress
import json
import time
from unittest.mock import AsyncMock, patch
import httpx
import pytest
from app.services import mcp_service
from app.services.mcp_service import MCP_HTTP_ACCEPT, MCP_LEGACY_PROTOCOL_VERSION, McpHttpClient, McpManager
PUBLIC_IP = ipaddress.ip_address("93.184.216.34")
URL = "https://mcp.example.com/mcp"
@pytest.fixture
def upstream(monkeypatch):
    state = {"sent": [], "handler": None}
    async def fake_send(self, request):
        await request.aread()
        state["sent"].append(request)
        return state["handler"](request)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", fake_send)
    with patch("app.core.ssrf_protection.resolve_hostname", new_callable=AsyncMock) as mock_dns:
        mock_dns.return_value = [PUBLIC_IP]
        yield state
def sse(*messages):
    body = "".join(f"event: message\r\ndata: {json.dumps(m)}\r\n\r\n" for m in messages)
    return {"content": body.encode(), "headers": {"content-type": "text/event-stream"}}
def streamable_server(pages):
    def handler(request):
        if request.method == "DELETE":
            return httpx.Response(200, request=request)
        body = json.loads(request.content)
        method = body.get("method")
        if method == "initialize":
            result = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "s"}}
            return httpx.Response(
                200, json={"jsonrpc": "2.0", "id": body["id"], "result": result},
                headers={"mcp-session-id": "session-abc"}, request=request,
            )
        if method == "notifications/initialized":
            return httpx.Response(202, request=request)
        if method == "tools/list":
            page = int(body["params"].get("cursor", "0"))
            result = {"tools": [{"name": f"tool_{page}"}]}
            if page + 1 < pages:
                result["nextCursor"] = str(page + 1)
            return httpx.Response(200, request=request, **sse(
                {"jsonrpc": "2.0", "method": "notifications/message", "params": {"level": "info"}},
                {"jsonrpc": "2.0", "id": body["id"], "method": "roots/list"},
                {"jsonrpc": "2.0", "id": body["id"], "result": result},
            ))
        if method == "tools/call":
            return httpx.Response(200, request=request, **sse(
                {"jsonrpc": "2.0", "id": body["id"], "result": {"content": [{"type": "text", "text": "ok"}]}},
            ))
        return httpx.Response(400, request=request)
    return handler
@pytest.mark.anyio
async def test_streamable_http_handshake_session_and_paginated_sse(upstream):
    upstream["handler"] = streamable_server(pages=3)
    tools, init, _ = await McpManager.discover_server_tools({"transport_type": "http", "url": URL, "timeout": 5})
    assert [t["name"] for t in tools] == ["tool_0", "tool_1", "tool_2"]
    assert init["protocolVersion"] == "2025-06-18"
    assert upstream["sent"][-1].method == "DELETE"
    methods = [json.loads(r.content).get("method") for r in upstream["sent"][:-1]]
    assert methods == ["server/discover", "initialize", "notifications/initialized", "tools/list", "tools/list", "tools/list"]
    assert all(r.headers["accept"] == MCP_HTTP_ACCEPT for r in upstream["sent"])
    assert all("mcp-session-id" not in r.headers for r in upstream["sent"][:2])
    for request in upstream["sent"][2:]:
        assert request.headers["mcp-session-id"] == "session-abc"
        assert request.headers["mcp-protocol-version"] == "2025-06-18"
    assert json.loads(upstream["sent"][3].content)["params"] == {}
    assert json.loads(upstream["sent"][4].content)["params"] == {"cursor": "1"}
@pytest.mark.anyio
async def test_streamable_http_tool_call_reads_sse_result(upstream):
    upstream["handler"] = streamable_server(pages=1)
    result = await McpManager.execute_mcp_tool({"transport_type": "http", "url": URL, "timeout": 5}, "tool_0", {})
    assert result["is_success"] is True
    assert result["content"] == [{"type": "text", "text": "ok"}]
@pytest.mark.anyio
async def test_sse_stream_without_response_fails(upstream):
    upstream["handler"] = lambda request: httpx.Response(200, request=request, **sse(
        {"jsonrpc": "2.0", "method": "notifications/progress", "params": {}},
    ))
    with pytest.raises(RuntimeError, match="SSE"):
        await McpHttpClient(url=URL).list_tools()
@pytest.mark.anyio
async def test_endless_pagination_is_bounded(upstream, monkeypatch):
    monkeypatch.setattr(mcp_service, "MAX_MCP_TOOL_PAGES", 3)
    def handler(request):
        body = json.loads(request.content)
        result = {"tools": [{"name": "t"}], "nextCursor": "again"}
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": result}, request=request)
    upstream["handler"] = handler
    with pytest.raises(RuntimeError, match="3 頁"):
        await McpHttpClient(url=URL).list_tools()
    assert len(upstream["sent"]) == 3
@pytest.mark.anyio
async def test_rejected_initialized_notification_fails(upstream):
    def handler(request):
        body = json.loads(request.content)
        if body.get("method") == "initialize":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": {}}, request=request)
        return httpx.Response(400, request=request)
    upstream["handler"] = handler
    with pytest.raises(RuntimeError, match="400"):
        await McpHttpClient(url=URL).initialize(MCP_LEGACY_PROTOCOL_VERSION)
@pytest.mark.anyio
async def test_expired_session_is_reinitialized_once(upstream):
    state = {"sessions": 0, "expired": True}
    def handler(request):
        body = json.loads(request.content)
        if body.get("method") == "initialize":
            state["sessions"] += 1
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": {}},
                                  headers={"mcp-session-id": f"s{state['sessions']}"}, request=request)
        if "id" not in body:
            return httpx.Response(202, request=request)
        if request.headers.get("mcp-session-id") == "s1" and state["expired"]:
            return httpx.Response(404, request=request)
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": {"tools": [{"name": "t"}]}}, request=request)
    upstream["handler"] = handler
    client = McpHttpClient(url=URL)
    await client.initialize(MCP_LEGACY_PROTOCOL_VERSION)
    tools = await client.list_tools()
    assert [t["name"] for t in tools] == ["t"]
    assert state["sessions"] == 2
class LegacyStream(httpx.AsyncByteStream):
    def __init__(self, posts):
        self.posts = posts
    async def __aiter__(self):
        yield b"event: endpoint\ndata: /messages?session=1\n\n"
        while True:
            payload = await self.posts.get()
            if payload is None:
                return
            yield f"event: message\ndata: {json.dumps(payload)}\n\n".encode()
    async def aclose(self):
        self.posts.put_nowait(None)
@pytest.mark.anyio
async def test_falls_back_to_legacy_sse_transport(upstream):
    posts = asyncio.Queue()
    def handler(request):
        if request.method == "GET":
            assert request.headers["accept"] == "text/event-stream"
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=LegacyStream(posts), request=request)
        if request.url.path == "/mcp":
            return httpx.Response(405, request=request)
        body = json.loads(request.content)
        if "id" in body:
            result = {"tools": [{"name": "legacy_tool"}]} if body["method"] == "tools/list" else {"protocolVersion": "2024-11-05"}
            posts.put_nowait({"jsonrpc": "2.0", "id": body["id"], "result": result})
        return httpx.Response(202, request=request)
    upstream["handler"] = handler
    tools, init, _ = await McpManager.discover_server_tools({"transport_type": "sse", "url": URL, "timeout": 5})
    assert [t["name"] for t in tools] == ["legacy_tool"]
    assert init["protocolVersion"] == "2024-11-05"
    posted = [json.loads(r.content)["method"] for r in upstream["sent"] if r.method == "POST" and r.url.path == "/messages"]
    assert posted == ["initialize", "notifications/initialized", "tools/list"]
@pytest.mark.anyio
async def test_legacy_endpoint_on_other_origin_is_rejected(upstream):
    class OtherOrigin(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b"event: endpoint\ndata: https://evil.example.net/messages\n\n"
    def handler(request):
        if request.method == "GET":
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=OtherOrigin(), request=request)
        return httpx.Response(404, request=request)
    upstream["handler"] = handler
    with pytest.raises(RuntimeError, match="其他來源"):
        await McpManager.discover_server_tools({"transport_type": "sse", "url": URL, "timeout": 5})
class UnreadBody(httpx.AsyncByteStream):
    def __init__(self):
        self.chunks_read = 0
        self.closed = False
    async def __aiter__(self):
        for _ in range(100):
            self.chunks_read += 1
            yield b"x" * 1024
    async def aclose(self):
        self.closed = True
@pytest.mark.anyio
async def test_closing_a_session_does_not_read_the_reply(upstream):
    body = UnreadBody()
    served = streamable_server(pages=1)
    upstream["handler"] = lambda request: (
        httpx.Response(200, stream=body, request=request) if request.method == "DELETE" else served(request)
    )
    result = await McpManager.execute_mcp_tool({"transport_type": "http", "url": URL, "timeout": 5}, "tool_0", {})
    assert result["is_success"] is True
    assert upstream["sent"][-1].method == "DELETE"
    assert (body.chunks_read, body.closed) == (0, True)
def whole_buffer_events(chunks):
    events = []
    buffer = b""
    for chunk in chunks:
        *raw_events, buffer = (buffer + chunk).replace(b"\r\n", b"\n").split(b"\n\n")
        for raw in raw_events:
            name = "message"
            data_lines = []
            for line in raw.decode("utf-8", errors="replace").split("\n"):
                if line.startswith("event:"):
                    name = line[6:].strip()
                elif line.startswith("data:"):
                    data_lines.append(line[5:].removeprefix(" "))
            if data_lines:
                events.append((name, "\n".join(data_lines)))
    return events
SSE_SAMPLES = (
    b"event: endpoint\ndata: /messages?session=1\n\n",
    'event: message\r\ndata: {"id": 1, "文字": "內容"}\r\n\r\ndata: a\ndata:  b\n\n'.encode(),
    b": comment\n\nid: 5\ndata: x\r\n\ndata: y\n\r\n\n\n\ndata: z\n\r\n",
    b"\r\n\r\ndata: only\r\n\r\ndata: unfinished",
)
@pytest.mark.parametrize("body", SSE_SAMPLES)
@pytest.mark.parametrize("size", [1, 2, 3, 5, 1000])
def test_sse_events_do_not_depend_on_the_chunks(body, size):
    reader = mcp_service.SseReader()
    chunks = [body[i:i + size] for i in range(0, len(body), size)] + [b"\n\n"]
    assert [event for chunk in chunks for event in reader.feed(chunk)] == whole_buffer_events(chunks) == whole_buffer_events([body, b"\n\n"])
class Chunks(httpx.AsyncByteStream):
    def __init__(self, chunks):
        self.chunks = chunks
    async def __aiter__(self):
        for chunk in self.chunks:
            yield chunk
async def turns_of_other_work(work):
    turns = 0
    async def other_work():
        nonlocal turns
        while True:
            turns += 1
            await asyncio.sleep(0)
    other = asyncio.create_task(other_work())
    await work
    other.cancel()
    return turns
@pytest.mark.anyio
@pytest.mark.parametrize("empty_event", [b"data:\n\n", b":\n\n"])
@pytest.mark.parametrize("transport", ["streamable", "legacy"])
async def test_streams_of_tiny_events_let_other_work_run(upstream, transport, empty_event):
    async def turns(chunks):
        last = b"event: endpoint\ndata: /messages\n\n" if transport == "legacy" else b'data: {"jsonrpc": "2.0", "id": 1, "result": {}}\n\n'
        upstream["handler"] = lambda request: httpx.Response(
            200, headers={"content-type": "text/event-stream"}, stream=Chunks([empty_event * 500] * chunks + [last]), request=request
        )
        if transport == "streamable":
            return await turns_of_other_work(McpHttpClient(url=URL).request("ping"))
        client = mcp_service.McpLegacySseClient(url=URL)
        try:
            return await turns_of_other_work(client.start())
        finally:
            await client.close()
    assert await turns(20) >= await turns(1) + 19
@pytest.mark.anyio
async def test_discovery_counts_the_skipped_tools(upstream):
    serve = streamable_server(pages=1)
    def handler(request):
        body = json.loads(request.content) if request.method == "POST" else {}
        if body.get("method") != "tools/list":
            return serve(request)
        result = {"tools": [{"name": "kept"}, {"name": "kept"}, {"name": "不合規則"}]}
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": result}, request=request)
    upstream["handler"] = handler
    tools, _, catalog = await McpManager.discover_server_tools({"transport_type": "http", "url": URL, "timeout": 5})
    assert [t["name"] for t in tools] == ["kept"] and catalog["skipped_tools"] == 2
@pytest.mark.anyio
async def test_a_failed_list_is_not_reported_as_empty(upstream):
    offered = {"tools": {}, "resources": {}, "prompts": {}}
    def handler(request):
        if request.method == "DELETE":
            return httpx.Response(200, request=request)
        body = json.loads(request.content)
        if "id" not in body:
            return httpx.Response(202, request=request)
        if body["method"] in ("server/discover", "resources/list"):
            return httpx.Response(500, request=request)
        if body["method"] == "prompts/list":
            error = {"code": mcp_service.METHOD_NOT_FOUND_ERROR, "message": "Method not found"}
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "error": error}, request=request)
        result = {"capabilities": offered} if body["method"] == "initialize" else {"tools": []}
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": result}, request=request)
    upstream["handler"] = handler
    _, _, catalog = await McpManager.discover_server_tools({"transport_type": "http", "url": URL, "timeout": 5})
    assert catalog["resources"] is None and catalog["prompts"] == []
def test_unfinished_sse_events_are_scanned_once():
    def seconds(size):
        reader = mcp_service.SseReader()
        started = time.perf_counter()
        for _ in range(size):
            assert reader.feed(b"x") == []
        return time.perf_counter() - started
    small, large = (min(seconds(size) for _ in range(3)) for size in (25_000, 100_000))
    assert large < small * 10