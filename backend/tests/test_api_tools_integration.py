import json
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api import api_tools
from app.core.jwt_auth import get_current_user_from_token
from app.core.limits import MAX_TOOL_NAME_CHARS
from app.models.database import Base, engine, SessionLocal
from app.models import CustomApiTool
from app.services.openapi_parser import OpenApiParser
from app.rag.tools import ResearchToolRegistry
from app.api.api_tools import execute_http_api_tool, _serialize_tool_model
ADMIN_USER = {"user_id": 1, "username": "admin", "email": "admin@example.com", "role": "admin", "is_admin": True}
@pytest.mark.anyio
async def test_custom_api_tools_lifecycle():
    Base.metadata.create_all(bind=engine)
    oas2_yaml = """
swagger: '2.0'
info:
  title: Test Weather API
  version: 1.0.0
host: httpbin.org
basePath: /
schemes:
  - https
paths:
  /get:
    get:
      summary: Get weather by city
      operationId: getWeatherByCity
      parameters:
        - name: city
          in: query
          required: true
          type: string
"""
    parsed = await OpenApiParser.parse(oas2_yaml, None, [])
    assert len(parsed["endpoints"]) == 1
    endpoint = parsed["endpoints"][0]
    db = SessionLocal()
    db.query(CustomApiTool).filter(CustomApiTool.name == endpoint["name"]).delete()
    db.commit()
    import json
    new_tool = CustomApiTool(
        name=endpoint["name"],
        display_name=endpoint["display_name"],
        description=endpoint["description"],
        method=endpoint["method"],
        url=endpoint["full_url"],
        base_url=endpoint["base_url"],
        path=endpoint["path"],
        parameters_schema=json.dumps(endpoint["parameters_schema"]),
        param_locations=json.dumps(endpoint["param_locations"]),
        is_enabled=True,
        requires_approval=False,
        spec_version=endpoint["spec_version"]
    )
    db.add(new_tool)
    db.commit()
    db.refresh(new_tool)
    registry = ResearchToolRegistry()
    defs = registry.get_tool_definitions()
    tool_names = [t["function"]["name"] for t in defs]
    assert endpoint["name"] in tool_names
    tool_dict = _serialize_tool_model(new_tool)
    res = await execute_http_api_tool(tool_dict, {"city": "Taipei"}, "test_tool")
    assert res["status_code"] == 200
    assert res["is_success"] is True
    assert "Taipei" in str(res["data"])
    new_tool.is_enabled = False
    db.commit()
    defs_after = registry.get_tool_definitions()
    tool_names_after = [t["function"]["name"] for t in defs_after]
    assert endpoint["name"] not in tool_names_after
    db.delete(new_tool)
    db.commit()
    db.close()
    print("Custom API Tools 完整生命週期測試通過！")
def admin_client():
    app = FastAPI()
    app.include_router(api_tools.router, prefix="/api/api-tools")
    app.dependency_overrides[get_current_user_from_token] = lambda: ADMIN_USER
    return TestClient(app)
def import_item(name, **fields):
    return {"name": name, "display_name": name, "description": "d", "method": "GET", "path": "/x",
            "full_url": "https://api.example.com/x", **fields}
def test_tool_names_over_the_limit_are_rejected():
    Base.metadata.create_all(bind=engine)
    client = admin_client()
    long_name = "a" * (MAX_TOOL_NAME_CHARS + 1)
    created = client.post("/api/api-tools", json={"name": long_name, "display_name": "d", "description": "d",
                                                  "method": "GET", "url": "https://api.example.com/x"})
    assert created.status_code == 400
    imported = client.post("/api/api-tools/import", json={"tools": [import_item(long_name)]})
    assert imported.status_code == 400
    with SessionLocal() as db:
        assert db.query(CustomApiTool).filter(CustomApiTool.name == long_name).count() == 0
def test_reimport_keeps_stored_credentials_and_enabled_state(existing_users):
    existing_users(ADMIN_USER)
    name = "reimport_keeps_credentials"
    with SessionLocal() as db:
        db.query(CustomApiTool).filter(CustomApiTool.name == name).delete()
        db.commit()
    client = admin_client()
    spec_auth = {"auth_type": "api_key", "auth_config": {"key_name": "X-API-Key", "key_in": "header", "key_value": ""}}
    try:
        assert client.post("/api/api-tools/import", json={"tools": [import_item(name, **spec_auth)]}).status_code == 200
        with SessionLocal() as db:
            tool_id = db.query(CustomApiTool).filter(CustomApiTool.name == name).one().id
        client.put(f"/api/api-tools/{tool_id}", json={
            "headers": {"X-Tenant": "tenant-1"},
            "auth_config": {"key_name": "X-API-Key", "key_in": "header", "key_value": "secret-1"},
            "is_enabled": False,
        })
        def stored():
            with SessionLocal() as db:
                return _serialize_tool_model(db.query(CustomApiTool).filter(CustomApiTool.id == tool_id).one())
        assert client.post("/api/api-tools/import", json={"tools": [import_item(name, **spec_auth)]}).json()["updated"] == 1
        tool = stored()
        assert tool["headers"] == {"X-Tenant": "tenant-1"}
        assert (tool["auth_type"], tool["auth_config"]["key_value"]) == ("api_key", "secret-1")
        assert tool["is_enabled"] is False
        client.post("/api/api-tools/import", json={
            "tools": [import_item(name, **spec_auth)],
            "global_headers": {"Accept": "application/json"},
            "global_auth_type": "api_key",
            "global_auth_config": {"key_value": "secret-2"},
        })
        tool = stored()
        assert tool["headers"] == {"X-Tenant": "tenant-1", "Accept": "application/json"}
        assert tool["auth_config"]["key_value"] == "secret-2"
        client.put(f"/api/api-tools/{tool_id}", json={"auth_type": "bearer", "auth_config": {"token": "bearer-1"}})
        client.post("/api/api-tools/import", json={"tools": [import_item(name, **spec_auth)]})
        tool = stored()
        assert (tool["auth_type"], tool["auth_config"]) == ("bearer", {"token": "bearer-1"})
    finally:
        with SessionLocal() as db:
            db.query(CustomApiTool).filter(CustomApiTool.name == name).delete()
            db.commit()
@pytest.mark.anyio
async def test_stored_tool_name_over_the_limit_is_fitted_for_the_model(existing_users, monkeypatch):
    import re
    from app.services.openapi_parser import fit_tool_name
    existing_users(ADMIN_USER)
    name = "legacy_" + "x" * 63
    with SessionLocal() as db:
        db.query(CustomApiTool).filter(CustomApiTool.name == name).delete()
        db.add(CustomApiTool(name=name, display_name="舊工具", description="d", method="POST", url="https://api.example.com/x",
                             is_enabled=True, requires_approval=True, created_by=ADMIN_USER["user_id"]))
        db.commit()
    calls = []
    async def fake_execute(tool_dict, arguments, tool_name):
        calls.append((tool_dict["name"], arguments))
        return {"ok": True}
    monkeypatch.setattr(api_tools, "execute_http_api_tool", fake_execute)
    try:
        registry = ResearchToolRegistry()
        fitted = fit_tool_name(name)
        names = [t["function"]["name"] for t in registry.get_tool_definitions()]
        assert len(name) == 70 and fitted in names and name not in names
        assert re.fullmatch(rf"[a-zA-Z0-9_-]{{1,{MAX_TOOL_NAME_CHARS}}}", fitted)
        assert registry.approval_requirement(fitted)["display_name"] == "舊工具"
        assert await registry.execute_tool(fitted, {"q": 1}) == {"ok": True}
        assert calls == [(name, {"q": 1})]
    finally:
        with SessionLocal() as db:
            db.query(CustomApiTool).filter(CustomApiTool.name == name).delete()
            db.commit()
KEY_AUTH = {"auth_type": "api_key", "auth_config": {"key_name": "X-API-Key", "key_in": "header", "key_value": ""}}
OAUTH = {"client_id": "app", "client_secret": "secret-1", "token_url": "https://login.example.com/token"}
@pytest.fixture
def imported_tools(existing_users):
    existing_users(ADMIN_USER)
    Base.metadata.create_all(bind=engine)
    client = admin_client()
    names = ["credential_origin_a", "credential_origin_b"]
    def remove():
        with SessionLocal() as db:
            db.query(CustomApiTool).filter(CustomApiTool.name.in_(names)).delete(synchronize_session=False)
            db.commit()
    def run(*tools, **shared):
        response = client.post("/api/api-tools/import", json={"tools": list(tools), **shared})
        assert response.status_code == 200, response.text
        return response.json()
    def stored(name):
        with SessionLocal() as db:
            return _serialize_tool_model(db.query(CustomApiTool).filter(CustomApiTool.name == name).one())
    remove()
    yield client, run, stored
    remove()
def test_reimport_to_another_host_drops_stored_credentials(imported_tools):
    client, run, stored = imported_tools
    name = "credential_origin_a"
    run(import_item(name, **KEY_AUTH))
    client.put(f"/api/api-tools/{stored(name)['id']}", json={
        "headers": {"X-Tenant": "tenant-1", "Authorization": "Bearer secret-1"}, "auth_config": {**KEY_AUTH["auth_config"], "key_value": "secret-1"},
    })
    same_host = run(import_item(name, **{**KEY_AUTH, "path": "/y", "full_url": "https://api.example.com/y"}))
    assert stored(name)["auth_config"]["key_value"] == "secret-1"
    moved = run(import_item(name, **{**KEY_AUTH, "full_url": "https://other.example.net/x"}))
    assert stored(name)["url"] == "https://other.example.net/x"
    assert "secret-1" not in str(stored(name))
    assert same_host["credentials_cleared"] == []
    assert moved["credentials_cleared"] == [name] and name in moved["message"]
@pytest.mark.parametrize("incoming, expected_key", [
    ({"auth_type": "api_key", "auth_config": {"key_name": "X-Other", "key_in": "query", "key_value": ""}}, "X-API-Key"),
    ({"auth_type": "api_key", "auth_config": {"key_name": "X-Other", "key_in": "query", "key_value": "secret-2"}}, "X-Other"),
])
def test_reimport_keeps_how_a_stored_key_is_sent_unless_a_new_key_is_given(imported_tools, incoming, expected_key):
    _, run, stored = imported_tools
    name = "credential_origin_a"
    for saved in ({**KEY_AUTH["auth_config"], "key_value": "secret-1"}, {"key_value": "secret-1"}):
        run(import_item(name, base_url="https://other.example.net", auth_type="none"))
        run(import_item(name, auth_type="api_key", auth_config=saved))
        result = run(import_item(name, **incoming))
        kept = expected_key == "X-API-Key"
        assert stored(name)["auth_config"] == (saved if kept else incoming["auth_config"])
        assert result["credentials_kept"] == ([name] if kept else [])
        assert ("手動修改" in result["message"]) is kept
def test_reimport_reports_a_different_auth_type_that_was_not_applied(imported_tools):
    _, run, stored = imported_tools
    name = "credential_origin_a"
    run(import_item(name, base_url="https://other.example.net", auth_type="none"))
    run(import_item(name, auth_type="api_key", auth_config={"key_name": "X-API-Key", "key_value": "secret-1"}))
    for auth in ({"auth_type": "bearer", "auth_config": {"token": ""}}, {"auth_type": "basic", "auth_config": {}}):
        result = run(import_item(name, **auth))
        assert stored(name)["auth_type"] == "api_key"
        assert result["credentials_kept"] == [name] and name in result["message"]
    assert run(import_item(name, auth_type="none"))["credentials_kept"] == []
    replaced = run(import_item(name, auth_type="bearer", auth_config={"token": "secret-2"}))
    assert (stored(name)["auth_type"], replaced["credentials_kept"]) == ("bearer", [])
def test_reimport_keeps_the_stored_token_url_and_scope_with_the_client_secret(imported_tools):
    _, run, stored = imported_tools
    name = "credential_origin_a"
    saved = {**OAUTH, "scope": ""}
    run(import_item(name, auth_type="oauth2_client_credentials", auth_config=saved))
    blank = {**OAUTH, "client_id": "", "client_secret": ""}
    assert run(import_item(name, auth_type="oauth2_client_credentials", auth_config=blank))["credentials_kept"] == []
    for changed in ({"scope": "admin:write"}, {"token_url": "https://login.example.net/token"}):
        result = run(import_item(name, auth_type="oauth2_client_credentials", auth_config={**blank, **changed}))
        assert stored(name)["auth_config"] == saved
        assert (result["credentials_cleared"], result["credentials_kept"]) == ([], [name])
        assert name in result["message"]
def test_a_shared_client_secret_is_not_stored_for_a_token_url_on_another_host(imported_tools):
    _, run, stored = imported_tools
    own, other = "credential_origin_a", "credential_origin_b"
    shared = {"global_base_url": "https://api.example.com", "global_auth_type": "oauth2_client_credentials"}
    secret = {"client_id": "app", "client_secret": "secret-1"}
    tools = [
        import_item(own, auth_type="oauth2_client_credentials", auth_config={"token_url": "https://api.example.com/token"}),
        import_item(other, auth_type="oauth2_client_credentials", auth_config={"token_url": "https://login.example.net/token"}),
    ]
    result = run(*tools, **shared, global_auth_config=secret)
    assert stored(own)["auth_config"]["client_secret"] == "secret-1" and "secret-1" not in str(stored(other))
    assert result["credentials_not_applied"] == [other] and other in result["message"]
    named = run(*tools, **shared, global_auth_config={**secret, "token_url": "https://login.example.org/token"})
    assert named["credentials_not_applied"] == []
    assert stored(other)["auth_config"]["token_url"] == "https://login.example.org/token"
def test_shared_credentials_are_only_stored_for_the_shared_host(imported_tools):
    _, run, stored = imported_tools
    own, other = "credential_origin_a", "credential_origin_b"
    shared = {"global_headers": {"Authorization": "Bearer secret-1"}, "global_auth_type": "api_key", "global_auth_config": {"key_value": "secret-2"}}
    tools = [import_item(own, **KEY_AUTH), import_item(other, base_url="https://other.example.net", **KEY_AUTH)]
    result = run(*tools, global_base_url="https://api.example.com", **shared)
    assert stored(own)["headers"] == {"Authorization": "Bearer secret-1"} and stored(own)["auth_config"]["key_value"] == "secret-2"
    assert "secret" not in str(stored(other))
    assert result["credentials_not_applied"] == [other] and other in result["message"]
    without_base = run(*tools, **shared)
    assert without_base["credentials_not_applied"] == [own, other]
    explicit = {**KEY_AUTH, "auth_config": {**KEY_AUTH["auth_config"], "key_value": "secret-3"}}
    run(import_item(other, base_url="https://other.example.net", **explicit), global_base_url="https://api.example.com", **shared)
    assert stored(other)["auth_config"]["key_value"] == "secret-3"
def test_editing_the_host_of_a_tool_needs_the_credentials_again(imported_tools):
    client, run, stored = imported_tools
    name = "credential_origin_a"
    run(import_item(name, headers={"Accept": "application/json", "Authorization": "Bearer secret-1"}, auth_type="oauth2_client_credentials", auth_config=OAUTH))
    url = f"/api/api-tools/{stored(name)['id']}"
    shown = client.get(url).json()
    shown = shown.get("tool", shown)
    masked = {"headers": shown["headers"], "auth_config": shown["auth_config"]}
    assert client.put(url, json={"url": "https://api.example.com/v2/x", **masked}).status_code == 200
    assert stored(name)["auth_config"] == OAUTH
    refused = client.put(url, json={"url": "https://other.example.net/x", **masked})
    assert refused.status_code == 400 and "重新輸入" in refused.json()["detail"]
    refused = client.put(url, json={"auth_config": {**masked["auth_config"], "token_url": "https://login.example.net/token"}})
    assert refused.status_code == 400
    assert stored(name)["url"] == "https://api.example.com/v2/x" and stored(name)["auth_config"] == OAUTH
    moved = client.put(url, json={"url": "https://other.example.net/x"})
    assert moved.status_code == 200 and "重新輸入" in moved.json()["message"]
    assert moved.json()["credentials_cleared"] == [name]
    assert stored(name)["headers"] == {"Accept": "application/json"}
    assert "secret-1" not in str(stored(name))
    entered = client.put(url, json={"url": "https://third.example.org/x", "headers": {"Authorization": "Bearer secret-4"}, "auth_config": {**OAUTH, "client_secret": "secret-5"}})
    assert entered.status_code == 200 and stored(name)["auth_config"]["client_secret"] == "secret-5"
    assert entered.json()["credentials_cleared"] == []
def test_a_bearer_token_on_a_single_tool_is_stored_without_shared_credentials(imported_tools):
    _, run, stored = imported_tools
    own, other = "credential_origin_a", "credential_origin_b"
    bearer = {"auth_type": "bearer", "auth_config": {"token": "secret-1"}}
    no_shared = {"global_base_url": "https://api.example.com", "global_auth_type": "none", "global_auth_config": {}}
    first = run(import_item(own), import_item(other, base_url="https://other.example.net:8443", **bearer), **no_shared)
    assert (first["credentials_cleared"], first["credentials_not_applied"]) == ([], [])
    assert (stored(own)["auth_type"], stored(own)["auth_config"]) == ("none", None)
    assert (stored(other)["auth_type"], stored(other)["auth_config"]) == ("bearer", {"token": "secret-1"})
    replaced = run(import_item(other, base_url="https://third.example.org", auth_type="bearer", auth_config={"token": "secret-2"}), **no_shared)
    assert replaced["credentials_cleared"] == []
    assert stored(other)["auth_config"] == {"token": "secret-2"}
@pytest.mark.anyio
async def test_parse_spec_returns_the_text_from_the_parser(existing_users, monkeypatch):
    existing_users(ADMIN_USER)
    spec = {"openapi": "3.1.0", "info": {"title": "請假", "version": "1"}, "servers": [{"url": "https://api.example.com"}], "paths": {"/a": {"get": {}}}}
    client = admin_client()
    encoded = []
    monkeypatch.setattr("fastapi.routing.serialize_response", lambda **kwargs: encoded.append(1))
    response = client.post("/api/api-tools/parse-spec", json={"spec_content_or_url": json.dumps(spec)})
    assert response.status_code == 200 and response.headers["content-type"] == "application/json"
    assert response.json() == {"status": "success", "data": await OpenApiParser.parse(json.dumps(spec), None, [])}
    assert encoded == []
    assert client.post("/api/api-tools/parse-spec", json={"spec_content_or_url": "{}"}).status_code == 400
@pytest.mark.parametrize("name", ["mcp_crm_lookup", "web_search", "run_skill_script", "read_mcp_resource", "delete_conversation_file", "ask_user"])
def test_api_tools_cannot_use_a_reserved_name(imported_tools, caplog, name):
    client, _, stored = imported_tools
    def published():
        return [definition["function"]["name"] for definition in ResearchToolRegistry().get_tool_definitions()]
    def warnings():
        return [record.getMessage() for record in caplog.records if record.name == "app.rag.tools" and record.levelname == "WARNING"]
    others = published()
    refused = client.post("/api/api-tools/import", json={"tools": [import_item(name)]})
    assert refused.status_code == 400 and name in refused.json()["detail"]
    created = client.post("/api/api-tools", json={"name": name, "display_name": "d", "description": "d", "method": "GET", "url": "https://api.example.com/x"})
    tool = created.json()["tool"]
    try:
        assert tool["name"] == f"api_{name}"
        client.put(f"/api/api-tools/{tool['id']}", json={"name": name})
        assert stored(tool["name"])["id"] == tool["id"]
        assert sorted(published()) == sorted([*others, tool["name"]])
        assert warnings() == []
        with SessionLocal() as db:
            db.query(CustomApiTool).filter(CustomApiTool.id == tool["id"]).update({"name": name})
            db.commit()
        assert published() == others
        assert len(warnings()) == 1 and name in warnings()[0]
    finally:
        client.delete(f"/api/api-tools/{tool['id']}")
def test_every_built_in_tool_has_a_reserved_name(monkeypatch):
    from types import SimpleNamespace
    from app.core.config import settings
    from app.core.tool_names import MCP_TOOL_PREFIX, RESERVED_TOOL_NAMES
    from app.rag import agent_mode
    from app.rag.image_zoom import IMAGE_ZOOM_TOOL
    from app.services.mcp_service import OmittedMcpTool
    from app.services.mcp_tool_search import search_tool_definitions
    Base.metadata.create_all(bind=engine)
    skill = SimpleNamespace(name="report", description="d", allow_scripts=True)
    server = SimpleNamespace(name="docs", display_name="Docs", discovered_resources='[{"uri": "file:///a"}]', discovered_prompts='[{"name": "p"}]')
    monkeypatch.setattr(ResearchToolRegistry, "_enabled_skills", lambda self, user_id: [skill])
    monkeypatch.setattr(settings, "ENABLE_WEB_SEARCH", True)
    registry = ResearchToolRegistry()
    definitions = [
        *registry.get_tool_definitions(1, 10),
        *registry._mcp_catalog_tool_definitions([server]),
        *search_tool_definitions([OmittedMcpTool(server, "mcp_docs_find", {"name": "find"})]),
        IMAGE_ZOOM_TOOL,
        *(value for value in vars(agent_mode).values() if isinstance(value, dict) and value.get("type") == "function"),
    ]
    with SessionLocal() as db:
        custom = {name for name, in db.query(CustomApiTool.name)}
    names = {definition["function"]["name"] for definition in definitions}
    assert {name for name in names - custom if not name.startswith(MCP_TOOL_PREFIX)} == RESERVED_TOOL_NAMES