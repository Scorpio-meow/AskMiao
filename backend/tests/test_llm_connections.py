import asyncio
import ipaddress
import json
import threading
from datetime import datetime
from types import SimpleNamespace
from urllib.parse import urlparse
import pytest
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.api import admin as admin_api
from app.api import chat as chat_api
from app.core.config import settings
from app.api import llm_connections as connections_api
from app.core import llm_client, ssrf_protection
from app.core.error_response import SafeClientError
from app.core.jwt_auth import get_current_active_user
from app.core.ssrf_protection import SSRFProtectionError
from app.models import LlmConnection, LlmConnectionCreate, LlmConnectionTestRequest, LlmConnectionUpdate, LlmModelDiscoveryRequest, User
from app.models.database import Base, get_db
from app.services import llm_connections as connections_service
RESOLVED = {
    "api.example.com": "93.184.216.34",
    "intranet.example.com": "10.0.0.5",
}
@pytest.fixture
def env(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    now = datetime.utcnow()
    with Session() as session:
        for username, is_admin in (("root", True), ("alice", False), ("bob", False)):
            session.add(User(username=username, email=f"{username}@example.com", hashed_password="x", is_active=True,
                             is_admin=is_admin, role="admin" if is_admin else "user", created_at=now, tokens_valid_after=now))
        session.commit()
        ids = {user.username: user.id for user in session.query(User).all()}
    async def fake_resolve(hostname, port, dns_pool):
        return [ipaddress.ip_address(RESOLVED[hostname])] if hostname in RESOLVED else []
    monkeypatch.setattr(ssrf_protection, "resolve_hostname", fake_resolve)
    monkeypatch.setattr(admin_api, "log_security_event", lambda *args, **kwargs: None)
    monkeypatch.setattr(connections_api, "log_security_event", lambda *args, **kwargs: None)
    current = {}
    def override_db():
        session = Session()
        try:
            yield session
        finally:
            session.close()
    app = FastAPI()
    app.include_router(connections_api.router)
    app.include_router(connections_api.admin_router)
    app.include_router(chat_api.router, prefix="/api/chat")
    app.include_router(admin_api.router, prefix="/api/admin")
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_active_user] = lambda: dict(current)
    client = TestClient(app)
    def login(username):
        current.clear()
        current.update({"user_id": ids[username], "username": username, "is_admin": username == "root"})
        return client
    yield login, Session, ids
    engine.dispose()
def personal(**overrides):
    payload = {
        "name": "我的 OpenAI",
        "provider": "openai",
        "api_base": "https://api.example.com/v1",
        "api_key": "sk-alice",
        "models": ["gpt-6-sol", " gpt-6-sol ", "gpt-6-luna"],
    }
    return {**payload, **overrides}
def test_personal_connections_are_private_and_keys_are_never_returned(env):
    login, Session, ids = env
    created = login("alice").post("/api/llm-connections", json=personal())
    assert created.status_code == 201
    body = created.json()
    assert body["models"] == ["gpt-6-sol", "gpt-6-luna"]
    assert body["has_api_key"] is True and body["scope"] == "personal"
    assert "sk-alice" not in created.text
    with Session() as session:
        stored = session.get(LlmConnection, body["id"])
        assert stored.owner_id == ids["alice"]
        assert stored.api_key.startswith("fernet:") and "sk-alice" not in stored.api_key
    updated = login("alice").put(f"/api/llm-connections/{body['id']}", json={"name": "改名"})
    assert updated.json()["name"] == "改名"
    with Session() as session:
        assert connections_service.endpoint_of(session, session.get(LlmConnection, body["id"])).api_key == "sk-alice"
    bob = login("bob")
    assert bob.get("/api/llm-connections").json() == {"personal": [], "shared": []}
    assert bob.put(f"/api/llm-connections/{body['id']}", json={"name": "搶走"}).status_code == 404
    assert bob.delete(f"/api/llm-connections/{body['id']}").status_code == 404
    assert bob.get("/api/chat/models").json() == {"connections": [], "web_search_enabled": settings.ENABLE_WEB_SEARCH}
    alice = login("alice")
    assert [c["name"] for c in alice.get("/api/llm-connections").json()["personal"]] == ["改名"]
    assert alice.delete(f"/api/llm-connections/{body['id']}").status_code == 200
    assert alice.get("/api/llm-connections").json()["personal"] == []
def test_members_cannot_point_personal_connections_at_internal_networks(env):
    login, _, _ = env
    alice = login("alice")
    for api_base in ("http://127.0.0.1:11434", "http://10.1.2.3", "https://intranet.example.com", "https://unknown.example.com"):
        response = alice.post("/api/llm-connections", json=personal(provider="ollama", api_base=api_base, api_key=None))
        assert response.status_code == 400
        assert response.json()["detail"] == connections_service.PRIVATE_ADDRESS_MESSAGE
        assert "10.0.0.5" not in response.text
    created = alice.post("/api/llm-connections", json=personal()).json()
    moved = alice.put(f"/api/llm-connections/{created['id']}", json={"api_base": "https://intranet.example.com"})
    assert moved.status_code == 400
    assert alice.get("/api/llm-connections").json()["personal"][0]["api_base"] == "https://api.example.com/v1"
    root = login("root")
    assert root.post("/api/llm-connections", json=personal(provider="ollama", api_base="http://localhost:11434", api_key=None)).status_code == 201
def test_changing_provider_or_address_drops_the_stored_key(env):
    login, Session, _ = env
    alice = login("alice")
    connection_id = alice.post("/api/llm-connections", json=personal()).json()["id"]
    renamed = alice.put(f"/api/llm-connections/{connection_id}", json={"name": "改名", "provider": "openai", "api_base": "https://api.example.com/v1"})
    assert renamed.json()["has_api_key"] is True
    keyed = alice.put(f"/api/llm-connections/{connection_id}", json={"provider": "anthropic", "max_output_tokens": 8000})
    assert keyed.status_code == 400 and "重新輸入" in keyed.json()["detail"]
    with Session() as session:
        assert connections_service.endpoint_of(session, session.get(LlmConnection, connection_id)).api_key == "sk-alice"
    moved = alice.put(f"/api/llm-connections/{connection_id}", json={"api_base": "https://api.example.com/other"})
    assert moved.status_code == 200 and moved.json()["has_api_key"] is False
    with Session() as session:
        assert session.get(LlmConnection, connection_id).api_key is None
def test_explicit_nulls_cannot_clear_required_fields(env):
    login, Session, _ = env
    alice = login("alice")
    connection_id = alice.post("/api/llm-connections", json=personal()).json()["id"]
    for field in ("name", "provider", "api_base", "models", "omit_reasoning_effort"):
        response = alice.put(f"/api/llm-connections/{connection_id}", json={field: None})
        assert response.status_code == 400 and field in response.json()["detail"]
    with Session() as session:
        stored = session.get(LlmConnection, connection_id)
        assert (stored.name, stored.provider, stored.api_base, json.loads(stored.models)) == (
            "我的 OpenAI", "openai", "https://api.example.com/v1", ["gpt-6-sol", "gpt-6-luna"]
        )
    assert alice.put(f"/api/llm-connections/{connection_id}", json={"max_output_tokens": 8000}).json()["max_output_tokens"] == 8000
    assert alice.put(f"/api/llm-connections/{connection_id}", json={"max_output_tokens": None}).json()["max_output_tokens"] is None
    root = login("root")
    shared_id = root.post("/api/admin/llm-connections", json={**personal(name="共用"), "allowed_user_ids": []}).json()["id"]
    assert root.put(f"/api/admin/llm-connections/{shared_id}", json={"models": None}).status_code == 400
    assert root.get("/api/admin/llm-connections").json()["connections"][0]["models"] == ["gpt-6-sol", "gpt-6-luna"]
@pytest.mark.parametrize("overrides, message", [
    ({"provider": "anthropic", "api_key": None, "max_output_tokens": 8000}, "金鑰"),
    ({"provider": "foundry", "api_base": "https://example.services.ai.azure.com", "models": ["claude-opus-5-5"]}, "輸出 token 上限"),
    ({"provider": "foundry", "api_base": "https://api.example.com", "models": ["claude-sonnet-5-5"], "max_output_tokens": 8000}, "services.ai.azure.com"),
    ({"models": [" ", ""]}, "模型"),
    ({"api_base": "ftp://api.example.com"}, "http"),
    ({"provider": "deepseek"}, "pattern"),
])
def test_invalid_connections_are_rejected(env, overrides, message):
    login, _, _ = env
    response = login("alice").post("/api/llm-connections", json=personal(**overrides))
    assert response.status_code in (400, 422)
    assert message in response.text
def test_claude_connection_may_leave_the_output_limit_to_the_model(env):
    login, _, _ = env
    created = login("alice").post("/api/llm-connections", json=personal(provider="anthropic", api_base="https://api.example.com", models=["claude-opus-5-5"]))
    assert created.status_code == 201 and created.json()["max_output_tokens"] is None
def test_shared_connections_reach_only_the_accounts_the_admin_chose(env):
    login, _, ids = env
    root = login("root")
    shared = root.post("/api/admin/llm-connections", json={
        **personal(name="公司 Ollama", provider="ollama", api_base="http://localhost:11434", api_key=None, models=["qwen3:8b"]),
        "allowed_user_ids": [ids["alice"]],
    })
    assert shared.status_code == 201
    shared_id = shared.json()["id"]
    assert shared.json()["allowed_user_ids"] == [ids["alice"]]
    alice_models = login("alice").get("/api/chat/models").json()["connections"]
    assert alice_models == [{"id": shared_id, "name": "公司 Ollama", "provider": "ollama", "scope": "shared", "models": ["qwen3:8b"], "omit_reasoning_effort": False}]
    assert "localhost" not in login("alice").get("/api/llm-connections").text
    assert login("bob").get("/api/chat/models").json()["connections"] == []
    assert login("bob").get("/api/admin/llm-connections").status_code == 403
    assert login("bob").put(f"/api/llm-connections/{shared_id}", json={"name": "x"}).status_code == 404
    opened = login("root").put(f"/api/admin/llm-connections/{shared_id}", json={"allowed_user_ids": []})
    assert opened.json()["allowed_user_ids"] is None
    assert [c["id"] for c in login("bob").get("/api/chat/models").json()["connections"]] == [shared_id]
    unknown = login("root").put(f"/api/admin/llm-connections/{shared_id}", json={"allowed_user_ids": [999]})
    assert unknown.status_code == 400
    assert login("root").get("/api/admin/llm-connections").json()["connections"][0]["allowed_user_ids"] is None
def test_chat_endpoint_resolution_checks_access_models_and_network_scope(env):
    login, Session, ids = env
    alice_conn = login("alice").post("/api/llm-connections", json=personal()).json()["id"]
    root_conn = login("root").post("/api/llm-connections", json=personal(provider="ollama", api_base="http://localhost:11434", api_key=None)).json()["id"]
    shared_conn = login("root").post("/api/admin/llm-connections", json={
        **personal(name="共用", api_key="sk-company"), "allowed_user_ids": [ids["alice"]],
    }).json()["id"]
    with Session() as session:
        endpoint = connections_service.resolve_chat_endpoint(session, ids["alice"], alice_conn, "gpt-6-luna")
        assert (endpoint.provider, endpoint.api_key, endpoint.public_only) == ("openai", "sk-alice", True)
        assert connections_service.resolve_chat_endpoint(session, ids["alice"], shared_conn, "gpt-6-sol").public_only is False
        assert connections_service.resolve_chat_endpoint(session, ids["root"], root_conn, "gpt-6-sol").public_only is False
        for user, connection_id, model in (
            ("bob", alice_conn, "gpt-6-sol"),
            ("bob", shared_conn, "gpt-6-sol"),
            ("alice", root_conn, "gpt-6-sol"),
            ("alice", alice_conn, "claude-opus-5-5"),
        ):
            with pytest.raises(SafeClientError):
                connections_service.resolve_chat_endpoint(session, ids[user], connection_id, model)
def test_connection_test_reports_errors_without_internal_addresses(env, monkeypatch):
    login, _, ids = env
    alice = login("alice")
    connection_id = alice.post("/api/llm-connections", json=personal()).json()["id"]
    calls = []
    async def fake_call_llm(messages, *, endpoint, model_name, timeout=None, reasoning_effort=None, tools=None):
        calls.append((endpoint.api_key, model_name, tools))
        return "OK"
    monkeypatch.setattr(connections_api, "call_llm", fake_call_llm)
    assert alice.post(f"/api/llm-connections/{connection_id}/test", json={"model_name": "gpt-6-sol"}).json() == {"ok": True, "reply": "OK"}
    assert calls == [("sk-alice", "gpt-6-sol", None)]
    assert alice.post(f"/api/llm-connections/{connection_id}/test", json={"model_name": "other"}).status_code == 400
    async def blocked(*args, **kwargs):
        try:
            raise SSRFProtectionError("SSRF 防護拒絕連線: 主機解析至受保護或私有 IP 位址 (10.0.0.5)")
        except SSRFProtectionError as e:
            raise RuntimeError("Connection error.") from e
    monkeypatch.setattr(connections_api, "call_llm", blocked)
    result = alice.post(f"/api/llm-connections/{connection_id}/test", json={"model_name": "gpt-6-sol"}).json()
    assert result == {"ok": False, "error": connections_service.PRIVATE_ADDRESS_MESSAGE}
    shared_id = login("root").post("/api/admin/llm-connections", json={**personal(name="共用"), "allowed_user_ids": []}).json()["id"]
    assert login("alice").post(f"/api/llm-connections/{shared_id}/test", json={"model_name": "gpt-6-sol"}).status_code == 404
def test_deleting_an_account_removes_its_connections_and_access(env):
    login, Session, ids = env
    login("alice").post("/api/llm-connections", json=personal())
    shared_id = login("root").post("/api/admin/llm-connections", json={
        **personal(name="共用"), "allowed_user_ids": [ids["alice"], ids["bob"]],
    }).json()["id"]
    assert login("root").delete(f"/api/admin/users/{ids['alice']}").status_code == 200
    with Session() as session:
        assert session.query(LlmConnection).filter(LlmConnection.owner_id == ids["alice"]).count() == 0
        assert json.loads(session.get(LlmConnection, shared_id).allowed_user_ids) == [ids["bob"]]
def test_vllm_shared_connection_needs_no_key_and_its_test_checks_tool_calling(env, monkeypatch):
    login, _, _ = env
    root = login("root")
    providers = {preset["provider"]: preset for preset in root.get("/api/llm-connections/providers").json()["providers"]}
    assert providers["vllm"]["requires_api_key"] is False
    assert providers["vllm"]["uses_max_output_tokens"] is True
    created = root.post("/api/admin/llm-connections", json={
        "name": "內部 vLLM",
        "provider": "vllm",
        "api_base": "http://intranet.example.com:8000/v1",
        "models": ["Qwen/Qwen3-32B"],
        "max_output_tokens": 8192,
        "allowed_user_ids": [],
    })
    assert created.status_code == 201
    connection = created.json()
    assert connection["provider"] == "vllm" and connection["has_api_key"] is False
    lookups, requests = [], []
    def handler(request):
        if request.method == "GET":
            lookups.append(request.url.path)
            return httpx.Response(200, json={"object": "list", "data": [{"id": "Qwen/Qwen3-32B", "max_model_len": 65536}]})
        requests.append((request.url.path, request.headers.get("Authorization"), json.loads(request.content)))
        return httpx.Response(400, json={"error": {
            "message": '"auto" tool choice requires --enable-auto-tool-choice and --tool-call-parser to be set',
            "type": "BadRequestError",
            "code": 400,
        }})
    monkeypatch.setattr(llm_client, "_http_client", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    result = root.post(f"/api/llm-connections/{connection['id']}/test", json={"model_name": "Qwen/Qwen3-32B"}).json()
    assert result == {"ok": False, "error": llm_client.VLLM_TOOLS_DISABLED_MESSAGE}
    assert lookups == ["/v1/models"]
    path, authorization, payload = requests[0]
    assert path == "/v1/chat/completions" and authorization is None
    assert payload["tools"] == connections_service.CONNECTION_TEST_TOOLS
    assert payload["tool_choice"] == "auto"
    assert payload["reasoning_effort"] == "none"
    assert payload["max_completion_tokens"] == 8192
@pytest.mark.parametrize("provider, needs_limit", [("openrouter", False), ("perplexity", False), ("groq", True)])
def test_gateway_connections_need_a_key_and_are_tested_with_a_tool(env, monkeypatch, provider, needs_limit):
    login, _, _ = env
    alice = login("alice")
    preset = next(p for p in alice.get("/api/llm-connections/providers").json()["providers"] if p["provider"] == provider)
    assert preset["requires_api_key"] and preset["uses_max_output_tokens"] and preset["models"]
    monkeypatch.setitem(RESOLVED, urlparse(preset["api_base"]).hostname, "93.184.216.34")
    def create(**overrides):
        return alice.post("/api/llm-connections", json=personal(provider=provider, api_base=preset["api_base"], models=preset["models"], max_output_tokens=16000, **overrides))
    assert "金鑰" in create(api_key=None).json()["detail"]
    created = create().json()
    payloads = []
    def handler(request):
        payloads.append(json.loads(request.content))
        return httpx.Response(200, text='data: {"choices": [{"delta": {"content": "OK"}, "finish_reason": "stop"}]}\n\ndata: [DONE]\n\n')
    monkeypatch.setattr(llm_client, "_public_http_client", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert alice.post(f"/api/llm-connections/{created['id']}/test", json={"model_name": preset["models"][0]}).json() == {"ok": True, "reply": "OK"}
    assert payloads[0]["tools"] == connections_service.CONNECTION_TEST_TOOLS and payloads[0]["max_tokens"] == 16000
    cleared = alice.put(f"/api/llm-connections/{created['id']}", json={"max_output_tokens": None})
    assert (cleared.status_code == 400 and "1,024" in cleared.json()["detail"]) if needs_limit else cleared.status_code == 200
def test_a_compatible_connection_can_leave_out_the_reasoning_effort(env, monkeypatch):
    login, Session, ids = env
    alice = login("alice")
    presets = alice.get("/api/llm-connections/providers").json()["providers"]
    assert [preset["provider"] for preset in presets if preset["can_omit_reasoning_effort"]] == ["openai"]
    payloads = []
    def handler(request):
        payloads.append(json.loads(request.content))
        if "reasoning_effort" in payloads[-1]:
            return httpx.Response(400, json={"error": {"message": "reasoning_effort none is not supported"}})
        return httpx.Response(200, text='data: {"choices": [{"delta": {"content": "OK"}, "finish_reason": "stop"}]}\n\ndata: [DONE]\n\n')
    monkeypatch.setattr(llm_client, "_public_http_client", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    created = alice.post("/api/llm-connections", json=personal(models=["grok-4.7"])).json()
    assert created["omit_reasoning_effort"] is False
    path = f"/api/llm-connections/{created['id']}"
    assert alice.post(f"{path}/test", json={"model_name": "grok-4.7"}).json()["ok"] is False
    assert alice.put(path, json={"omit_reasoning_effort": True}).json()["omit_reasoning_effort"] is True
    assert alice.post(f"{path}/test", json={"model_name": "grok-4.7"}).json() == {"ok": True, "reply": "OK"}
    assert [payload.get("reasoning_effort") for payload in payloads] == ["none", None]
    assert alice.get("/api/chat/models").json()["connections"][0]["omit_reasoning_effort"] is True
    with Session() as session:
        assert connections_service.resolve_chat_endpoint(session, ids["alice"], created["id"], "grok-4.7").omit_reasoning_effort is True
    assert alice.put(path, json={"provider": "gemini", "api_key": "k"}).json()["omit_reasoning_effort"] is False
def test_cloudflare_connection_needs_an_account_a_key_and_an_output_limit(env, monkeypatch):
    login, _, _ = env
    root = login("root")
    preset = next(p for p in root.get("/api/llm-connections/providers").json()["providers"] if p["provider"] == "cloudflare")
    assert preset["requires_api_key"] is True and preset["uses_max_output_tokens"] is True
    api_base = f"https://api.cloudflare.com/client/v4/accounts/{'0a' * 16}/ai/v1"
    connection = personal(provider="cloudflare", api_base=api_base, api_key="cf-token", models=preset["models"], max_output_tokens=16000)
    for changes, reason in (
        ({"api_base": preset["api_base"]}, "帳號 ID"),
        ({"api_base": f"{api_base}/chat/completions"}, "帳號 ID"),
        ({"api_key": None}, "API 金鑰"),
        ({"max_output_tokens": None}, "輸出 token 上限"),
    ):
        refused = root.post("/api/llm-connections", json={**connection, **changes})
        assert refused.status_code == 400 and reason in refused.json()["detail"]
    created = root.post("/api/llm-connections", json=connection)
    assert created.status_code == 201
    payloads = []
    def handler(request):
        payloads.append(json.loads(request.content))
        return httpx.Response(401, json={"result": None, "success": False, "errors": [{"code": 10000, "message": "Authentication error"}], "messages": []})
    monkeypatch.setattr(llm_client, "_http_client", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    result = root.post(f"/api/llm-connections/{created.json()['id']}/test", json={"model_name": preset["models"][0]}).json()
    assert result["ok"] is False and "Authentication error" in result["error"]
    assert payloads[0]["tools"] == connections_service.CONNECTION_TEST_TOOLS and payloads[0]["max_tokens"] == 16000
@pytest.fixture
def direct(env, monkeypatch):
    _, Session, ids = env
    session = Session()
    during_check = {"run": lambda: None}
    async def check(*args):
        during_check["run"]()
    monkeypatch.setattr(connections_api, "validate_connection", check)
    user = {"user_id": ids["alice"], "username": "alice", "is_admin": False}
    async def create():
        session.get(User, ids["alice"])
        return await connections_api.create_my_connection(LlmConnectionCreate(**personal()), None, session, user)
    async def update(connection_id, **changes):
        session.get(User, ids["alice"])
        return await connections_api.update_my_connection(connection_id, LlmConnectionUpdate(**changes), None, session, user)
    yield SimpleNamespace(create=create, update=update, during_check=during_check, session=session, Session=Session, alice=ids["alice"])
    session.close()
@pytest.mark.asyncio
async def test_no_database_connection_is_held_while_an_address_is_checked(direct):
    held = []
    direct.during_check["run"] = lambda: held.append(direct.session.in_transaction())
    created = await direct.create()
    updated = await direct.update(created["id"], name="改名", api_base="https://api.example.com/other")
    assert (updated["name"], updated["api_base"], updated["has_api_key"]) == ("改名", "https://api.example.com/other", False)
    assert held == [False, False]
@pytest.mark.asyncio
async def test_a_connection_deleted_during_the_check_is_not_updated(direct):
    created = await direct.create()
    def delete():
        with direct.Session() as other:
            other.query(LlmConnection).delete()
            other.commit()
    direct.during_check["run"] = delete
    with pytest.raises(HTTPException) as error:
        await direct.update(created["id"], name="改名")
    assert error.value.status_code == 404
@pytest.mark.asyncio
async def test_saving_a_checked_connection_does_not_wait_for_the_database_on_the_event_loop(direct):
    threads = []
    event.listen(direct.Session.kw["bind"], "before_cursor_execute", lambda *args: threads.append(threading.get_ident()))
    direct.during_check["run"] = threads.clear
    created = await direct.create()
    assert threads and threading.get_ident() not in threads
    await direct.update(created["id"], name="改名")
    assert threads and threading.get_ident() not in threads
@pytest.mark.asyncio
@pytest.mark.parametrize("foreign_keys", [False, True])
@pytest.mark.parametrize("next_account", [None, "carol"])
async def test_a_connection_is_not_created_for_an_account_deleted_during_the_check(direct, foreign_keys, next_account):
    def delete():
        with direct.Session() as other:
            other.query(User).filter(User.id == direct.alice).delete()
            if next_account:
                other.add(User(id=direct.alice, username=next_account, email="carol@example.com", hashed_password="x", tokens_valid_after=datetime.utcnow()))
            other.commit()
    if foreign_keys:
        direct.session.execute(text("PRAGMA foreign_keys=ON"))
        direct.session.rollback()
    direct.during_check["run"] = delete
    with pytest.raises(HTTPException) as error:
        await direct.create()
    assert error.value.status_code == 401
    with direct.Session() as other:
        assert other.query(LlmConnection).count() == 0
def test_personal_connections_have_a_maximum_number(env, monkeypatch):
    monkeypatch.setattr(connections_api, "MAX_PERSONAL_LLM_CONNECTIONS", 2)
    login, _, _ = env
    alice = login("alice")
    created = [alice.post("/api/llm-connections", json=personal(name=str(number))) for number in range(3)]
    assert [response.status_code for response in created] == [201, 201, 400]
    assert "最多 2 個" in created[2].json()["detail"]
    assert len(alice.get("/api/llm-connections").json()["personal"]) == 2
    assert login("bob").post("/api/llm-connections", json=personal()).status_code == 201
@pytest.mark.asyncio
async def test_one_user_can_run_only_a_few_connection_checks_at_once(env, monkeypatch):
    _, Session, ids = env
    login, _, _ = env
    connection_id = login("alice").post("/api/llm-connections", json=personal()).json()["id"]
    finish = asyncio.Event()
    async def waits(*args, **kwargs):
        await finish.wait()
        return "OK"
    async def lists(endpoint):
        await finish.wait()
        return ["m"]
    monkeypatch.setattr(connections_api, "call_llm", waits)
    monkeypatch.setattr(connections_api, "list_models", lists)
    def as_user(name):
        return {"user_id": ids[name], "username": name, "is_admin": False}
    async def test_as(name):
        with Session() as session:
            return await connections_api.test_connection(connection_id, LlmConnectionTestRequest(model_name="gpt-6-sol"), session, as_user(name))
    async def discover_as(name):
        with Session() as session:
            return await connections_api.discover_models(LlmModelDiscoveryRequest(provider="openai", api_base="https://api.example.com/v1"), session, as_user(name))
    running = [asyncio.create_task(test_as("alice")), asyncio.create_task(discover_as("alice")), asyncio.create_task(discover_as("bob"))]
    await asyncio.sleep(0.05)
    for extra in (test_as, discover_as):
        with pytest.raises(HTTPException) as error:
            await asyncio.wait_for(extra("alice"), 1)
        assert error.value.status_code == 429
    finish.set()
    assert await asyncio.gather(*running) == [{"ok": True, "reply": "OK"}, {"models": ["m"]}, {"models": ["m"]}]
    assert (await test_as("alice"))["ok"] is True
def test_connection_checks_have_a_total_time_limit(env, monkeypatch):
    monkeypatch.setattr(settings, "LLM_TIMEOUT", 0.05)
    login, _, _ = env
    alice = login("alice")
    connection_id = alice.post("/api/llm-connections", json=personal()).json()["id"]
    async def slow(*args, **kwargs):
        await asyncio.sleep(2)
        return "OK"
    monkeypatch.setattr(connections_api, "call_llm", slow)
    monkeypatch.setattr(connections_api, "list_models", slow)
    tested = alice.post(f"/api/llm-connections/{connection_id}/test", json={"model_name": "gpt-6-sol"})
    assert tested.json() == {"ok": False, "error": "連線逾時，請確認 API 位址可以連線"}
    discovered = alice.post("/api/llm-connections/discover-models", json={"provider": "openai", "api_base": "https://api.example.com/v1"})
    assert (discovered.status_code, discovered.json()["detail"]) == (400, "連線逾時，請確認 API 位址可以連線")
def test_changes_to_shared_connections_are_logged_by_field(env, monkeypatch):
    login, _, _ = env
    logged = []
    monkeypatch.setattr(connections_api, "log_security_event", lambda event, details, **kwargs: logged.append((event, details)))
    root = login("root")
    shared_id = root.post("/api/admin/llm-connections", json={**personal(name="共用"), "allowed_user_ids": []}).json()["id"]
    root.put(f"/api/admin/llm-connections/{shared_id}", json={"name": "共用", "api_base": "https://api.example.com/other", "api_key": "sk-other"})
    root.put(f"/api/admin/llm-connections/{shared_id}", json={"name": "改名"})
    assert [(event, details["api_base"], details.get("changed")) for event, details in logged] == [
        ("ADMIN_LLM_CONNECTION_CREATED", "https://api.example.com/v1", None),
        ("ADMIN_LLM_CONNECTION_UPDATED", "https://api.example.com/other", ["api_base", "api_key"]),
        ("ADMIN_LLM_CONNECTION_UPDATED", "https://api.example.com/other", ["name"]),
    ]
    assert "sk-" not in str(logged)