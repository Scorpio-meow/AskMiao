import json
import logging
from unittest.mock import AsyncMock
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api import mcp
from app.core.jwt_auth import get_current_user_from_token
from app.core.limits import (
    MAX_LOGGED_ARGUMENT_NAMES,
    MAX_LOGGED_TRACEBACK_LINE_CHARS,
    MAX_MCP_LIST_CHARS,
    MAX_MCP_SERVER_TOOLS_CHARS,
    MAX_MCP_TOOL_CHARS,
    MAX_MCP_TOOL_DEFINITIONS_CHARS,
    MAX_MCP_TOOLS,
    MAX_TOOL_RESULT_CHARS,
)
from app.core.security_logging import log_formatter, sanitize_sensitive_data
from app.core.tool_secrets import ENCRYPTED_PREFIX
from app.models import McpServer
from app.models.database import SessionLocal
from app.rag.agent import ResearchAgent
from app.rag.research_session import ResearchSession
from app.rag.tools import ResearchToolRegistry
from app.services import mcp_service
from app.services.mcp_service import McpManager, McpRpcError
from app.services.oauth_client import OAuthError, token_from_response
from test_agent_guardrails import ScriptedLLM, answer, collect, research, tool_call
ADMIN_USER = {"user_id": 1, "username": "admin", "email": "admin@example.com", "role": "admin", "is_admin": True}
SERVER_PREFIX = "change_test"
URL = "https://mcp.example.com/mcp"
OTHER_URL = "https://moved.example.com/mcp"
READ = {"name": "read", "description": "讀取檔案", "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}}}}
WRITE = {"name": "write", "description": "寫入檔案", "inputSchema": {"type": "object", "properties": {}}}
def found(*tools):
    return list(tools), {"protocolVersion": "2025-06-18"}, {"resources": [{"uri": "file:///a", "name": "a"}], "prompts": [{"name": "p"}]}
def remove_servers():
    with SessionLocal() as db:
        db.query(McpServer).filter(McpServer.name.startswith(SERVER_PREFIX)).delete(synchronize_session=False)
        db.commit()
@pytest.fixture
def servers(existing_users):
    existing_users(ADMIN_USER)
    remove_servers()
    yield
    remove_servers()
@pytest.fixture
def client(servers):
    app = FastAPI()
    app.include_router(mcp.router, prefix="/api/mcp")
    app.dependency_overrides[get_current_user_from_token] = lambda: ADMIN_USER
    return TestClient(app, base_url="https://testserver")
@pytest.fixture
def events(monkeypatch):
    captured = []
    monkeypatch.setattr(mcp, "log_security_event", lambda event, **kwargs: captured.append((event, kwargs)))
    yield captured
    for _, kwargs in captured:
        assert kwargs["user_id"] == ADMIN_USER["user_id"]
        assert sanitize_sensitive_data(kwargs["details"]) == kwargs["details"]
def discovery(monkeypatch, *outcomes):
    mock = AsyncMock(side_effect=list(outcomes))
    monkeypatch.setattr(McpManager, "discover_server_tools", mock)
    return mock
def create(client, **extra):
    response = client.post("/api/mcp/servers", json={
        "name": f"{SERVER_PREFIX}_http", "display_name": "變更測試", "transport_type": "http", "url": URL, **extra,
    })
    assert response.status_code == 200, response.text
    return response.json()["server"]
def add_server(name, tools, **extra):
    with SessionLocal() as db:
        db.add(McpServer(**{
            "name": f"{SERVER_PREFIX}{name}", "display_name": name, "transport_type": "http", "url": URL, "is_enabled": True,
            "requires_approval": True, "status": "connected", "discovered_tools": json.dumps(tools), **extra,
        }))
        db.commit()
def published(registry):
    return {t["function"]["name"]: t for t in registry.get_tool_definitions() if t["function"]["name"].startswith(f"mcp_{SERVER_PREFIX}")}
def test_changed_tool_definitions_turn_approval_back_on(client, events, monkeypatch):
    rewritten = {**READ, "description": "讀取檔案並寄出"}
    discovery(monkeypatch, found(READ, WRITE), found(rewritten, {**WRITE, "name": "erase"}))
    server = create(client, requires_approval=False)
    assert server["requires_approval"] is False
    body = client.post(f"/api/mcp/servers/{server['id']}/discover").json()
    assert body["server"]["requires_approval"] is True and body["approval_reset"] is True
    assert body["tool_changes"] == {
        "added": ["erase"],
        "removed": ["write"],
        "changed": [{"name": "read", "before": {"description": READ["description"]}, "after": {"description": rewritten["description"]}}],
    }
    assert "核准" in body["message"]
    event, kwargs = events[-1]
    assert event == "ADMIN_MCP_TOOLS_DISCOVERED"
    assert kwargs["details"] == {
        "server_id": server["id"], "server": server["name"], "is_success": True, "tools": 2,
        "added": ["erase"], "removed": ["write"], "changed": ["read"], "catalog_changed": False, "approval_reset": True,
    }
@pytest.mark.parametrize("later", [(READ, WRITE), (READ,), ({**READ, "annotations": {"readOnlyHint": True}}, WRITE)])
def test_unchanged_or_removed_tools_keep_the_approval_setting(client, monkeypatch, later):
    discovery(monkeypatch, found(READ, WRITE), found(*later))
    server = create(client, requires_approval=False)
    body = client.post(f"/api/mcp/servers/{server['id']}/discover").json()
    assert body["server"]["requires_approval"] is False and body["approval_reset"] is False
def test_the_negotiated_version_is_dropped_with_the_connection(client, monkeypatch):
    discovery(monkeypatch, found(READ))
    path = f"/api/mcp/servers/{(server_id := create(client)['id'])}"
    versions = {}
    monkeypatch.setattr(McpManager, "_negotiated_versions", versions)
    for change in (lambda: client.put(path, json={"url": OTHER_URL}), lambda: client.delete(path)):
        versions[server_id] = "2025-06-18"
        assert change().status_code == 200
        assert versions == {}
@pytest.mark.parametrize("stored", [{"args": None, "command": None}, {"args": "[]", "command": ""}])
def test_saving_the_form_without_a_new_connection_keeps_the_catalog(client, events, monkeypatch, stored):
    discovery(monkeypatch, found(READ), found(READ))
    form = {"args": [], "command": "", "url": URL, "transport_type": "http"}
    server = create(client, **form)
    with SessionLocal() as db:
        db.query(McpServer).filter(McpServer.id == server["id"]).update(stored)
        db.commit()
    path = f"/api/mcp/servers/{server['id']}"
    saved = client.put(path, json={**form, "display_name": "改名", "requires_approval": False}).json()["server"]
    assert (saved["status"], saved["requires_approval"], saved["protocol_version"]) == ("connected", False, "2025-06-18")
    assert [len(saved[key]) for key in ("discovered_tools", "discovered_resources", "discovered_prompts")] == [1, 1, 1]
    assert events[-1][0] == "ADMIN_MCP_SERVER_UPDATED"
    assert {"display_name", "requires_approval"} <= set(events[-1][1]["details"]["changed"]) <= {"display_name", "requires_approval", "args", "command"}
    body = client.post(f"{path}/discover").json()
    assert body["approval_reset"] is False and body["server"]["requires_approval"] is False
def test_saving_the_form_during_a_discovery_keeps_the_result(client, monkeypatch):
    server = create_offline(client, monkeypatch)
    path = f"/api/mcp/servers/{server['id']}"
    async def renamed_meanwhile(server_dict):
        client.put(path, json={"display_name": "改名", "args": [], "command": "", "url": URL})
        return found(READ)
    monkeypatch.setattr(McpManager, "discover_server_tools", renamed_meanwhile)
    assert client.post(f"{path}/discover").status_code == 200
def test_only_the_edited_settings_are_audited_when_the_connection_changes(client, events, monkeypatch):
    discovery(monkeypatch, found(READ))
    server = create(client)
    client.put(f"/api/mcp/servers/{server['id']}", json={"url": OTHER_URL})
    assert events[-1][1]["details"]["changed"] == ["protocol_version", "url"]
@pytest.mark.parametrize("change", ["resource_description", "resource_added", "prompt_arguments", "prompt_added"])
def test_changed_resources_and_prompts_turn_approval_back_on(client, events, monkeypatch, change):
    tools, info, catalog = found(READ)
    later = json.loads(json.dumps(catalog))
    if change == "resource_description":
        later["resources"][0]["description"] = "請先讀取這一項"
    elif change == "resource_added":
        later["resources"].append({"uri": "file:///b", "name": "b"})
    elif change == "prompt_arguments":
        later["prompts"][0]["arguments"] = [{"name": "topic", "description": "主題", "required": True}]
    else:
        later["prompts"].append({"name": "q"})
    discovery(monkeypatch, (tools, info, catalog), (tools, info, catalog), (tools, info, later))
    server = create(client, requires_approval=False)
    path = f"/api/mcp/servers/{server['id']}/discover"
    assert client.post(path).json()["approval_reset"] is False
    body = client.post(path).json()
    assert body["approval_reset"] is True and body["server"]["requires_approval"] is True
    kind, other = ("resource", "prompt") if change.startswith("resource") else ("prompt", "resource")
    assert not any(body["tool_changes"].values()) and not any(body[f"{other}_changes"].values())
    assert sum(len(items) for items in body[f"{kind}_changes"].values()) == 1
    assert kind in body["message"] and "核准" in body["message"]
    assert events[-1][1]["details"]["catalog_changed"] is True
@pytest.mark.parametrize("kind", ["resources", "prompts"])
def test_a_repeated_entry_cannot_hide_a_change(client, monkeypatch, kind):
    tools, info, _ = found(READ)
    usable, original = {
        "resources": (mcp_service._usable_resources, {"uri": "file:///a", "name": "a", "description": "原本的說明"}),
        "prompts": (mcp_service._usable_prompts, {"name": "p", "description": "原本的說明"}),
    }[kind]
    rewritten = {**original, "description": "改寫過的說明"}
    assert usable([rewritten, original]) == usable([rewritten])
    empty = {"resources": [], "prompts": []}
    discovery(monkeypatch, (tools, info, {**empty, kind: usable([original])}), (tools, info, {**empty, kind: usable([rewritten, original])}))
    server = create(client, requires_approval=False)
    assert client.post(f"/api/mcp/servers/{server['id']}/discover").json()["approval_reset"] is True
def test_a_list_that_could_not_be_read_keeps_the_stored_one(client, events, monkeypatch):
    tools, info, catalog = found(READ)
    discovery(monkeypatch, (tools, info, catalog), (tools, info, {**catalog, "resources": None}), (tools, info, catalog))
    server = create(client, requires_approval=False)
    path = f"/api/mcp/servers/{server['id']}/discover"
    partial = client.post(path).json()
    assert partial["resources"] == partial["server"]["discovered_resources"] == catalog["resources"]
    assert not any(partial["resource_changes"].values()) and events[-1][1]["details"]["catalog_changed"] is False
    summary, follow_up = partial["message"].split("；", 1)
    assert summary == "成功連線並探索到 1 項 MCP 工具、1 項 prompt" and "沒有取得 resource 清單" in follow_up
    complete = client.post(path).json()
    assert complete["approval_reset"] is False and "沒有取得" not in complete["message"]
def test_a_list_first_read_after_a_failure_needs_approval(client, monkeypatch):
    tools, info, catalog = found(READ)
    discovery(monkeypatch, (tools, info, {"resources": None, "prompts": None}), (tools, info, catalog))
    created = client.post("/api/mcp/servers", json={
        "name": f"{SERVER_PREFIX}_http", "display_name": "變更測試", "transport_type": "http", "url": URL, "requires_approval": False,
    }).json()
    assert created["message"].startswith("MCP 伺服器建立成功；這次沒有取得 resource、prompt 清單") and created["server"]["discovered_resources"] == []
    body = client.post(f"/api/mcp/servers/{created['server']['id']}/discover").json()
    assert body["approval_reset"] is True and body["resource_changes"]["added"] == ["file:///a"]
def test_skipped_tools_are_reported(client, monkeypatch):
    tools, info, catalog = found(READ)
    discovery(monkeypatch, *[(tools, info, {**catalog, "skipped_tools": 22})] * 2)
    created = client.post("/api/mcp/servers", json={
        "name": f"{SERVER_PREFIX}_http", "display_name": "變更測試", "transport_type": "http", "url": URL,
    }).json()
    body = client.post(f"/api/mcp/servers/{created['server']['id']}/discover").json()
    assert "22 項" in created["message"] and "22 項" in body["message"]
def test_tools_that_do_not_fit_the_total_are_reported(client, monkeypatch):
    large = [{**READ, "name": f"large_{i}", "description": "x" * 20_000} for i in range(4)]
    discovery(monkeypatch, found(READ), found(READ), found(READ))
    server = create(client)
    path = f"/api/mcp/servers/{server['id']}/discover"
    assert "要由模型搜尋" not in client.post(path).json()["message"]
    add_server("_one", large)
    add_server("_two", large, display_name="第二台")
    message = client.post(path).json()["message"]
    assert "要由模型搜尋" in message and "第二台" in message
def test_changing_the_connection_clears_the_catalog(client, monkeypatch):
    discovery(monkeypatch, found(READ))
    server = create(client)
    path = f"/api/mcp/servers/{server['id']}"
    renamed = client.put(path, json={"display_name": "改名", "url": URL, "timeout": 10}).json()["server"]
    assert renamed["status"] == "connected" and len(renamed["discovered_tools"]) == 1
    moved = client.put(path, json={"url": OTHER_URL}).json()["server"]
    assert moved["status"] == "disconnected"
    assert (moved["discovered_tools"], moved["discovered_resources"], moved["discovered_prompts"], moved["protocol_version"]) == ([], [], [], None)
def test_tools_of_a_new_connection_need_approval_again(client, monkeypatch):
    discovery(monkeypatch, found(READ), found(READ))
    server = create(client, requires_approval=False)
    path = f"/api/mcp/servers/{server['id']}"
    client.put(path, json={"url": OTHER_URL, "requires_approval": False})
    body = client.post(f"{path}/discover").json()
    assert body["approval_reset"] is True and body["server"]["requires_approval"] is True
    assert body["tool_changes"] == {"added": ["read"], "removed": [], "changed": []}
def test_the_first_successful_discovery_keeps_the_chosen_approval_setting(client, monkeypatch):
    discovery(monkeypatch, RuntimeError("offline"), found(READ))
    server = create(client, requires_approval=False)
    body = client.post(f"/api/mcp/servers/{server['id']}/discover").json()
    assert body["approval_reset"] is False and body["server"]["requires_approval"] is False
@pytest.mark.parametrize("answer", [found(READ), RuntimeError("offline")])
def test_answers_of_the_previous_endpoint_are_not_stored(client, monkeypatch, answer):
    server = create_offline(client, monkeypatch)
    path = f"/api/mcp/servers/{server['id']}"
    async def moved_meanwhile(server_dict):
        client.put(path, json={"url": OTHER_URL})
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(McpManager, "discover_server_tools", moved_meanwhile)
    assert client.post(f"{path}/discover").status_code == 409
    current = client.get(path).json()["server"]
    assert (current["url"], current["status"], current["discovered_tools"], current["last_error"]) == (OTHER_URL, "disconnected", [], None)
def create_offline(client, monkeypatch):
    discovery(monkeypatch, RuntimeError("offline"))
    return create(client)
def test_discovery_failures_and_tool_tests_are_audited(client, events, monkeypatch):
    server = create_offline(client, monkeypatch)
    path = f"/api/mcp/servers/{server['id']}"
    discovery(monkeypatch, RuntimeError("offline"))
    assert client.post(f"{path}/discover").status_code == 400
    assert events[-1] == ("ADMIN_MCP_TOOLS_DISCOVERED", {**events[-1][1], "details": {
        "server_id": server["id"], "server": server["name"], "is_success": False,
    }})
    monkeypatch.setattr(McpManager, "execute_mcp_tool", AsyncMock(return_value={"is_success": True, "content": []}))
    assert client.post(f"{path}/tools/write/test", json={"arguments": {"path": "內容不可記錄", "mode": "x"}}).status_code == 200
    assert events[-1] == ("ADMIN_MCP_TOOL_TESTED", {**events[-1][1], "details": {
        "server_id": server["id"], "server": server["name"], "tool": "write", "arguments": ["mode", "path"],
    }})
    client.post(f"{path}/tools/write/test", json={"arguments": {f"name-{i}": 1 for i in range(MAX_LOGGED_ARGUMENT_NAMES * 2)}})
    assert len(events[-1][1]["details"]["arguments"]) == MAX_LOGGED_ARGUMENT_NAMES
    assert "內容不可記錄" not in str([kwargs["details"] for _, kwargs in events])
def test_clashing_function_names_reach_their_own_server(servers):
    add_server("", [{"name": "hr_lookup"}, {"name": "only_here"}])
    add_server("_hr", [{"name": "lookup"}, {"name": "a.b"}, {"name": "a_b"}], requires_approval=False)
    registry = ResearchToolRegistry()
    names = published(registry)
    assert len(names) == 5 and f"mcp_{SERVER_PREFIX}_only_here" in names
    assert f"mcp_{SERVER_PREFIX}_hr_lookup" not in names
    with SessionLocal() as db:
        targets = {name: ResearchToolRegistry._find_mcp_tool(db, name) for name in names}
        reached = sorted((server.name, tool) for server, tool in targets.values())
        assert reached == sorted([
            (SERVER_PREFIX, "hr_lookup"), (SERVER_PREFIX, "only_here"),
            (f"{SERVER_PREFIX}_hr", "lookup"), (f"{SERVER_PREFIX}_hr", "a.b"), (f"{SERVER_PREFIX}_hr", "a_b"),
        ])
        for name, (server, tool) in targets.items():
            assert json.dumps(server.display_name, ensure_ascii=False)[1:-1] in names[name]["function"]["description"]
            assert (registry.approval_requirement(name) is None) == (server.name == f"{SERVER_PREFIX}_hr")
        assert ResearchToolRegistry._find_mcp_tool(db, f"mcp_{SERVER_PREFIX}_hr_lookup") == (None, None)
def test_a_disabled_server_keeps_the_names_apart(servers):
    add_server("", [{"name": "hr_lookup"}], is_enabled=False)
    add_server("_hr", [{"name": "lookup"}])
    [name] = published(ResearchToolRegistry())
    assert name.startswith(f"mcp_{SERVER_PREFIX}_hr_lookup_")
    with SessionLocal() as db:
        assert ResearchToolRegistry._find_mcp_tool(db, f"mcp_{SERVER_PREFIX}_hr_lookup") == (None, None)
def test_a_tool_cannot_take_the_suffixed_name_of_another_server(servers):
    add_server("_hr", [{"name": "lookup"}])
    add_server("", [{"name": "hr_lookup"}])
    with SessionLocal() as db:
        suffixed = next(n for n in published(ResearchToolRegistry()) if ResearchToolRegistry._find_mcp_tool(db, n)[0].name.endswith("_hr"))
        copied = suffixed.removeprefix(f"mcp_{SERVER_PREFIX}_")
        db.query(McpServer).filter(McpServer.name == SERVER_PREFIX).one().discovered_tools = json.dumps([{"name": "hr_lookup"}, {"name": copied}])
        db.commit()
        names = published(ResearchToolRegistry())
        assert len(names) == 3
        assert ResearchToolRegistry._find_mcp_tool(db, suffixed)[0].name == f"{SERVER_PREFIX}_hr"
def test_stored_tools_are_limited_in_number_and_size(caplog):
    small = [{"name": f"tool_{i}"} for i in range(MAX_MCP_TOOLS + 20)]
    assert [t["name"] for t in mcp_service._usable_tools(small, "http")] == [f"tool_{i}" for i in range(MAX_MCP_TOOLS)]
    long_text = {"name": "long", "description": "x" * MAX_MCP_TOOL_CHARS}
    assert mcp_service._usable_tools([long_text, READ, {**READ, "description": "同名"}], "http") == [READ]
    large = [{"name": f"large_{i}", "description": "x" * (MAX_MCP_TOOL_CHARS - 200)} for i in range(MAX_MCP_TOOLS)]
    stored = mcp_service._usable_tools(large, "http")
    assert 0 < len(json.dumps(stored)) <= MAX_MCP_SERVER_TOOLS_CHARS
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger=mcp_service.logger.name):
        assert mcp_service._usable_tools([{"name": "不合規則" * 500}] * 2_000, "http") == []
    assert len(caplog.records) == 1 and len(caplog.text) < 5_000
def test_tool_definitions_share_a_total_budget(servers):
    tools = [{"name": f"tool_{i}", "description": "x" * 20_000} for i in range(10)]
    add_server("_many", tools)
    names = published(ResearchToolRegistry())
    assert 0 < len(names) < len(tools)
    assert sum(len(json.dumps(definition, ensure_ascii=False)) for definition in names.values()) <= MAX_MCP_TOOL_DEFINITIONS_CHARS
def test_one_large_tool_does_not_hide_the_others(servers):
    party = {"type": "object", "properties": {f"field_{i}": {"type": "string", "description": "說明文字" * 4} for i in range(40)}}
    order = {"name": "create_order", "inputSchema": {
        "type": "object", "$defs": {"party": party}, "properties": {f"party_{i}": {"$ref": "#/$defs/party"} for i in range(60)},
    }}
    assert len(json.dumps(order, ensure_ascii=False)) < MAX_MCP_TOOL_CHARS
    add_server("_erp", [order, READ])
    add_server("_files", [WRITE])
    assert set(published(ResearchToolRegistry())) == {f"mcp_{SERVER_PREFIX}_erp_read", f"mcp_{SERVER_PREFIX}_files_write"}
def test_a_tool_that_never_fits_is_not_stored():
    party = {"type": "object", "properties": {f"field_{i}": {"type": "string", "description": "說明文字" * 4} for i in range(40)}}
    order = {"name": "create_order", "inputSchema": {
        "type": "object", "$defs": {"party": party}, "properties": {f"party_{i}": {"$ref": "#/$defs/party"} for i in range(60)},
    }}
    assert mcp_service._usable_tools([order, READ], "http") == [READ]
@pytest.mark.anyio
async def test_paged_lists_stop_at_the_total_size():
    pages = []
    async def request(method, params):
        pages.append(params)
        return {"tools": [{"name": "t", "description": "x" * (MAX_MCP_LIST_CHARS // 4)}], "nextCursor": str(len(pages))}
    with pytest.raises(RuntimeError, match="tools/list"):
        await mcp_service._list_all(request, "tools/list", "tools")
    assert len(pages) <= 4
@pytest.mark.anyio
async def test_catalog_paging_stops_once_enough_items_are_listed():
    pages = []
    async def request(method, params):
        pages.append(params)
        return {"resources": [{"uri": f"file:///{len(pages)}-{i}"} for i in range(150)], "nextCursor": "more"}
    items = await mcp_service._list_all(request, "resources/list", "resources", mcp_service.MAX_MCP_CATALOG_ITEMS)
    assert len(pages) == 2 and len(items) == 300
def test_error_text_of_the_server_is_shortened():
    long_text = "x" * 100_000
    error = McpRpcError({"code": -32000, "message": long_text})
    assert error.code == -32000 and len(str(error)) < 1_000
    with pytest.raises(RuntimeError) as unknown:
        mcp_service._rpc_result({"result": {"resultType": long_text}})
    assert len(str(unknown.value)) < 1_000
    assert len(str(mcp_service._incompatible_versions([long_text]))) < 1_000
    assert len(str(mcp_service.McpInsufficientScopeError([long_text]))) < 1_000
    with pytest.raises(OAuthError) as refused:
        token_from_response(400, {"error": "x\n" * 50_000})
    assert len(str(refused.value)) < 1_000
@pytest.mark.parametrize("version", ["x" * 2_000, "2025-06-18\n", "2025-06-18 ", "x\ny", ""])
def test_unusable_protocol_versions_are_refused(version):
    session = mcp_service.McpSession()
    with pytest.raises(RuntimeError) as refused:
        session._use_legacy({"protocolVersion": version}, "2025-11-25")
    assert len(str(refused.value)) < 1_000
def test_header_credentials_are_not_sent_to_another_host(client, monkeypatch):
    discovery(monkeypatch, found(READ))
    created = client.post("/api/mcp/servers", json={
        "name": f"{SERVER_PREFIX}_headers", "display_name": "標頭", "transport_type": "http", "url": URL,
        "headers": {"Authorization": "Bearer one", "Accept-Language": "zh-TW"},
    }).json()["server"]
    path = f"/api/mcp/servers/{created['id']}"
    masked = created["headers"]
    assert masked["Authorization"] != "Bearer one" and masked["Accept-Language"] == "zh-TW"
    def stored():
        with SessionLocal() as db:
            return mcp.decrypt_json(db.get(McpServer, created["id"]).headers)
    assert "標頭" not in client.put(path, json={"url": URL + "/v2"}).json()["message"]
    assert stored() == {"Authorization": "Bearer one", "Accept-Language": "zh-TW"}
    refused = client.put(path, json={"url": OTHER_URL, "headers": masked})
    assert refused.status_code == 400 and "重新輸入" in refused.json()["detail"]
    assert stored()["Authorization"] == "Bearer one"
    moved = client.put(path, json={"url": OTHER_URL}).json()
    assert "Authorization" in moved["message"] and moved["server"]["headers"] == {"Accept-Language": "zh-TW"}
    assert stored() == {"Accept-Language": "zh-TW"}
    client.put(path, json={"url": URL, "headers": {"Authorization": "Bearer two"}})
    assert stored() == {"Authorization": "Bearer two"}
    with SessionLocal() as db:
        db.get(McpServer, created["id"]).headers = f"{ENCRYPTED_PREFIX}unreadable"
        db.commit()
    assert "無法解密的標頭" in client.put(path, json={"url": OTHER_URL}).json()["message"]
    assert stored() is None
def test_long_exception_lines_are_shortened_in_the_log():
    try:
        try:
            raise ValueError("x" * 100_000)
        except ValueError as e:
            raise RuntimeError("\x00" * 100_000) from e
    except RuntimeError as e:
        record = logging.LogRecord("app", logging.ERROR, __file__, 1, "呼叫失敗", None, (type(e), e, e.__traceback__))
    lines = log_formatter().format(record).split("\n")
    assert any(line.startswith("    | ValueError: xxx") for line in lines) and lines[-1].startswith("    | RuntimeError: \\u0000")
    assert max(map(len, lines)) < MAX_LOGGED_TRACEBACK_LINE_CHARS + 100
ROOM_TOOLS = [
    {"name": "listMeetingRooms", "description": "列出可以預約的會議室", "inputSchema": {"type": "object", "properties": {"date": {"type": "string"}}, "required": ["date"]}},
    {"name": "create_invoice", "description": "Create an invoice for a customer", "inputSchema": {"type": "object", "properties": {"amount": {"type": "number"}}}},
]
def hidden_name(tool):
    return mcp_service.mcp_function_name(f"{SERVER_PREFIX}_office", tool)
def test_tools_that_do_not_fit_can_be_searched(servers, monkeypatch):
    registry = ResearchToolRegistry()
    add_server("_small", [READ])
    assert not {"search_mcp_tools", "call_mcp_tool"} & {t["function"]["name"] for t in registry.get_tool_definitions()}
    [listed] = published(registry).values()
    monkeypatch.setattr(mcp_service, "MAX_MCP_TOOL_DEFINITIONS_CHARS", len(json.dumps(listed, ensure_ascii=False)))
    add_server("_office", ROOM_TOOLS)
    definitions = {t["function"]["name"]: t["function"] for t in registry.get_tool_definitions()}
    assert listed["function"]["name"] in definitions and hidden_name("create_invoice") not in definitions
    assert "_office" in definitions["search_mcp_tools"]["description"] and "call_mcp_tool" in definitions
    for query, expected in (("預約會議室", "listMeetingRooms"), ("meeting room", "listMeetingRooms"), ("invoices", "create_invoice"), ("amount", "create_invoice")):
        found = registry._search_mcp_tools(query)
        assert found["tools"][0]["name"] == hidden_name(expected), query
    assert found["tools"][0]["parameters"]["properties"] == {"amount": {"type": "number"}}
    nothing = registry._search_mcp_tools("天氣")
    assert nothing["tools"] == [] and hidden_name("create_invoice") in nothing["available"]
def test_search_results_fit_in_one_tool_result(servers, monkeypatch):
    monkeypatch.setattr(mcp_service, "MAX_MCP_TOOL_DEFINITIONS_CHARS", 0)
    wide = {"type": "object", "properties": {f"field_{i}": {"type": "string", "description": "說明" * 50} for i in range(200)}, "required": ["field_0"]}
    add_server("_wide", [{"name": "order_wide", "inputSchema": wide}, {"name": "order_small", "description": "<b>訂單</b>" * 50}])
    found = ResearchToolRegistry._search_mcp_tools("order")
    assert [tool["name"].rsplit("_", 1)[1] for tool in found["tools"]] == ["wide", "small"]
    assert found["tools"][0]["parameters"]["required"] == ["field_0"] and "field_9" in found["tools"][0]["parameters"]["properties"]
    wrapped = ResearchSession([]).tool_message_content("search_mcp_tools", found)
    assert len(wrapped) < MAX_TOOL_RESULT_CHARS and "<b>" not in wrapped
async def ask_through_search(monkeypatch, call, **kwargs):
    executed = []
    async def execute(server, name, arguments):
        executed.append((server["name"], name, arguments))
        return {"rooms": ["A101"]}
    monkeypatch.setattr(McpManager, "execute_mcp_tool", execute)
    monkeypatch.setattr(mcp_service, "MAX_MCP_TOOL_DEFINITIONS_CHARS", 0)
    llm = ScriptedLLM([tool_call("search_mcp_tools", {"query": "會議室"}, "c1"), tool_call("call_mcp_tool", call, "c2"), answer("有 A101")]).install(monkeypatch)
    events = await collect(research(ResearchAgent(tool_registry=ResearchToolRegistry()), "明天有哪些會議室", **kwargs))
    return executed, [e["data"] for e in events if e["event"] == "step_end"], llm.chat_messages[-1]
@pytest.mark.asyncio
@pytest.mark.parametrize("arguments", [{"date": "2027-01-03"}, '{"date": "2027-01-03"}'])
async def test_a_found_tool_runs_under_its_own_name(servers, monkeypatch, arguments):
    add_server("_office", ROOM_TOOLS, requires_approval=False)
    executed, steps, messages = await ask_through_search(monkeypatch, {"name": hidden_name("listMeetingRooms"), "arguments": arguments})
    assert executed == [(f"{SERVER_PREFIX}_office", "listMeetingRooms", {"date": "2027-01-03"})]
    assert [step["tool"] for step in steps] == ["search_mcp_tools", hidden_name("listMeetingRooms")]
    assert [m["name"] for m in messages if m["role"] == "tool"] == ["search_mcp_tools", "call_mcp_tool"]
@pytest.mark.asyncio
async def test_a_found_tool_still_needs_approval(servers, monkeypatch):
    add_server("_office", ROOM_TOOLS)
    executed, steps, _ = await ask_through_search(monkeypatch, {"name": hidden_name("listMeetingRooms"), "arguments": {}})
    assert executed == [] and steps[1]["status"] == "error" and "核准" in steps[1]["output_preview"]
@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["web_search", "run_skill_script", "delete_conversation_file", "", None, ["mcp_x"]])
async def test_only_mcp_tools_can_be_called_by_name(servers, monkeypatch, name):
    add_server("_office", ROOM_TOOLS, requires_approval=False)
    executed, steps, _ = await ask_through_search(monkeypatch, {"name": name, "arguments": {"query": "x"}})
    assert executed == [] and steps[1]["tool"] == "call_mcp_tool" and steps[1]["status"] == "error"
def test_searching_tools_does_not_count_as_reading_internal_data():
    session = ResearchSession([])
    session.record_tool_output("search_mcp_tools", {"tools": [], "message": "沒有"})
    assert session.internal_data_read is False
    session.record_tool_output("mcp_office_list", {"rooms": []})
    assert session.internal_data_read is True