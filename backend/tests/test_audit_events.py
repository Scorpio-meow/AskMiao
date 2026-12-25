import json
from datetime import datetime
from unittest.mock import AsyncMock, Mock
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.api import admin as admin_api
from app.api import api_tools as api_tools_api
from app.api import auth as auth_api
from app.api import documents as documents_api
from app.api import mcp as mcp_api
from app.api import skills as skills_api
from app.core import jwt_auth
from app.core.jwt_auth import get_current_admin_user
from app.core.security_logging import sanitize_sensitive_data
from app.core.tool_secrets import SECRET_MASK
from app.core.user_context import get_current_user_id
from app.models import AgentSkill, Conversation, Document, Message, User
from app.models.database import Base, get_db
ADMIN = {"user_id": 99, "username": "root", "is_admin": True}
@pytest.fixture
def session_factory():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine)
    engine.dispose()
@pytest.fixture
def client(session_factory):
    def override_db():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()
    app = FastAPI()
    app.include_router(admin_api.router, prefix="/api/admin")
    app.include_router(api_tools_api.router, prefix="/api/api-tools")
    app.include_router(mcp_api.router, prefix="/api/mcp")
    app.include_router(documents_api.router, prefix="/api/documents")
    app.include_router(skills_api.router, prefix="/api/skills")
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_admin_user] = lambda: ADMIN
    app.dependency_overrides[get_current_user_id] = lambda: ADMIN["user_id"]
    return TestClient(app)
@pytest.fixture
def events(monkeypatch):
    captured = []
    for module in (admin_api, api_tools_api, mcp_api, documents_api, skills_api):
        monkeypatch.setattr(module, "log_security_event", lambda event, **kwargs: captured.append((event, kwargs)))
    yield captured
    for _, kwargs in captured:
        assert kwargs["user_id"] == ADMIN["user_id"]
        assert sanitize_sensitive_data(kwargs.get("details")) == kwargs.get("details")
def test_reading_and_deleting_someone_elses_conversation_is_audited(client, events, session_factory):
    with session_factory() as db:
        conversation = Conversation(user_id=7, title="薪資問題")
        db.add(conversation)
        db.flush()
        conversation_id = conversation.id
        db.add(Message(conversation_id=conversation_id, is_user=True, content="我的薪水是多少"))
        db.commit()
    subject = {"conversation_id": conversation_id, "owner_user_id": 7, "messages": 1}
    assert client.get("/api/admin/conversations").status_code == 200
    assert client.get(f"/api/admin/conversations/{conversation_id}/messages").status_code == 200
    assert client.delete(f"/api/admin/conversations/{conversation_id}").status_code == 200
    assert client.delete(f"/api/admin/conversations/{conversation_id}").status_code == 404
    assert [(event, kwargs["details"]) for event, kwargs in events] == [
        ("ADMIN_CONVERSATIONS_LISTED", {"conversations": 1}),
        ("ADMIN_CONVERSATION_READ", subject),
        ("ADMIN_CONVERSATION_DELETED", subject),
    ]
    assert "薪" not in str([kwargs["details"] for _, kwargs in events])
def test_vector_store_operations_are_audited(client, events, monkeypatch):
    rag_system = Mock()
    rag_system.get_vector_store_info.return_value = {}
    rag_system.force_reindex.side_effect = [True, False, RuntimeError("disk full")]
    monkeypatch.setattr(admin_api, "get_rag_system", lambda: rag_system)
    assert client.delete("/api/admin/vector-store/clear").status_code == 200
    assert [client.post("/api/admin/vector-store/reindex").status_code for _ in range(3)] == [200, 200, 500]
    assert [(event, kwargs["severity"]) for event, kwargs in events] == [
        ("ADMIN_VECTOR_STORE_CLEARED", "WARNING"),
        ("ADMIN_VECTOR_STORE_REINDEXED", "INFO"),
        ("ADMIN_VECTOR_STORE_REINDEXED", "WARNING"),
        ("ADMIN_VECTOR_STORE_REINDEX_FAILED", "ERROR"),
    ]
def test_non_admins_calling_admin_endpoints_are_audited(client, monkeypatch):
    denied = []
    monkeypatch.setattr(jwt_auth, "log_security_event", lambda event, **kwargs: denied.append((event, kwargs)))
    del client.app.dependency_overrides[get_current_admin_user]
    client.app.dependency_overrides[jwt_auth.get_current_active_user] = lambda: {"user_id": 7, "username": "member", "is_admin": False}
    assert client.get("/api/admin/users").status_code == 403
    [(event, kwargs)] = denied
    assert (event, kwargs["user_id"], kwargs["request"].url.path) == ("ADMIN_ACCESS_DENIED", 7, "/api/admin/users")
def test_reusing_a_revoked_refresh_token_is_audited(client, session_factory, monkeypatch):
    captured = []
    monkeypatch.setattr(auth_api, "log_security_event", lambda event, **kwargs: captured.append((event, kwargs["user_id"])))
    client.app.include_router(auth_api.router)
    with session_factory() as db:
        db.add(User(id=7, username="member", email="member@example.com", hashed_password="x", is_active=True, is_admin=False,
                    role="user", created_at=datetime(2026, 1, 1), tokens_valid_after=datetime(2026, 1, 1)))
        db.commit()
    cookie = {"Cookie": f"{auth_api.REFRESH_COOKIE_NAME}={jwt_auth.TokenManager.create_refresh_token({'sub': '7'})}"}
    client.cookies.clear()
    assert client.post("/api/auth/refresh", headers=cookie).status_code == 200
    client.cookies.clear()
    replayed = client.post("/api/auth/refresh", headers=cookie)
    assert (replayed.status_code, replayed.json()["detail"]) == (401, "權杖已被撤銷")
    assert captured == [("TOKEN_REFRESHED", 7), ("REFRESH_TOKEN_REUSED", 7)]
def test_api_tool_changes_are_audited_without_secret_values(client, events):
    created = client.post("/api/api-tools", json={
        "name": "weather", "display_name": "天氣", "description": "d", "method": "GET",
        "url": "https://api.example.com/weather", "headers": {"X-Api-Key": "sk-original"},
    }).json()["tool"]
    assert events[-1] == ("ADMIN_API_TOOL_CREATED", {**events[-1][1], "details": {
        "tool_id": created["id"], "tool": created["name"], "method": "GET", "is_enabled": True, "requires_approval": False,
    }})
    client.put(f"/api/api-tools/{created['id']}", json={"description": "d", "headers": {"X-Api-Key": SECRET_MASK}})
    assert len(events) == 1
    client.put(f"/api/api-tools/{created['id']}", json={"headers": {"X-Api-Key": "sk-rotated"}, "requires_approval": True})
    event, kwargs = events[-1]
    assert event == "ADMIN_API_TOOL_UPDATED"
    assert kwargs["details"]["changed"] == ["headers", "requires_approval"]
    assert kwargs["details"]["requires_approval"] is True
    client.patch(f"/api/api-tools/{created['id']}/toggle")
    assert events[-1][1]["details"]["changed"] == ["is_enabled"]
    assert events[-1][1]["details"]["is_enabled"] is False
    client.delete(f"/api/api-tools/{created['id']}")
    assert events[-1][0] == "ADMIN_API_TOOL_DELETED"
    assert events[-1][1]["details"] == {"tool_id": created["id"], "tool": created["name"]}
    client.post("/api/api-tools/import", json={"tools": [{
        "name": "imported_tool", "display_name": "i", "description": "d", "method": "GET", "path": "/x",
        "full_url": "https://api.example.com/x",
    }]})
    assert events[-1] == ("ADMIN_API_TOOLS_IMPORTED", {**events[-1][1], "details": {"imported": 1, "updated": 0, "tools": ["imported_tool"]}})
    assert "sk-original" not in str(events) and "sk-rotated" not in str(events)
def test_mcp_server_changes_are_audited_without_secret_values(client, events, monkeypatch):
    monkeypatch.setattr(mcp_api.McpManager, "discover_server_tools", AsyncMock(side_effect=RuntimeError("offline")))
    created = client.post("/api/mcp/servers", json={
        "name": "files", "display_name": "檔案", "transport_type": "stdio", "command": "files-mcp",
        "env_vars": {"FILES_TOKEN": "original-value"},
    }).json()["server"]
    assert events[-1][0] == "ADMIN_MCP_SERVER_CREATED"
    assert events[-1][1]["details"] == {
        "server_id": created["id"], "server": "files", "transport_type": "stdio", "is_enabled": True, "requires_approval": True,
    }
    client.put(f"/api/mcp/servers/{created['id']}", json={"display_name": "檔案"})
    assert len(events) == 1
    client.put(f"/api/mcp/servers/{created['id']}", json={"env_vars": {"FILES_TOKEN": "rotated-value"}, "requires_approval": False})
    assert events[-1][0] == "ADMIN_MCP_SERVER_UPDATED"
    assert events[-1][1]["details"]["changed"] == ["env_vars", "requires_approval"]
    client.patch(f"/api/mcp/servers/{created['id']}/toggle")
    assert events[-1][1]["details"]["changed"] == ["is_enabled"]
    client.delete(f"/api/mcp/servers/{created['id']}/oauth")
    assert events[-1] == ("ADMIN_MCP_OAUTH_REVOKED", {**events[-1][1], "details": {"server": "files"}})
    client.delete(f"/api/mcp/servers/{created['id']}")
    assert events[-1][0] == "ADMIN_MCP_SERVER_DELETED"
    assert events[-1][1]["details"] == {"server_id": created["id"], "server": "files"}
    assert "original-value" not in str(events) and "rotated-value" not in str(events)
def test_document_and_skill_changes_are_audited(client, events, session_factory, monkeypatch):
    with session_factory() as db:
        db.add(Document(id=7, filename="leave.txt", content="請假規定", file_type="text/plain", uploaded_by=3, created_at=datetime.utcnow()))
        db.add(AgentSkill(id=5, name="pdf-report", description="d", is_enabled=True, allow_scripts=False))
        db.commit()
    client.put("/api/documents/7/summary", json={"description": "新的大綱"})
    assert events[-1] == ("ADMIN_DOCUMENT_SUMMARY_UPDATED", {**events[-1][1], "details": {
        "document_id": 7, "filename": "leave.txt", "regenerated": False,
    }})
    async def fake_remove(db, document):
        db.delete(document)
        db.commit()
    monkeypatch.setattr(documents_api, "remove_document", fake_remove)
    assert client.delete("/api/documents/7").status_code == 200
    assert events[-1] == ("ADMIN_DOCUMENT_DELETED", {**events[-1][1], "details": {
        "document_id": 7, "filename": "leave.txt", "uploaded_by": 3,
    }})
    client.patch("/api/skills/5/toggle")
    assert events[-1] == ("ADMIN_SKILL_SETTINGS_UPDATED", {**events[-1][1], "details": {"skill": "pdf-report", "is_enabled": False}})
def last_security_entry(log_dir):
    line = (log_dir / "security-admin.log").read_text(encoding="utf-8").splitlines()[-1]
    return json.loads(line.split("] ", 1)[1])
def test_imported_tool_names_are_logged_in_full(client, isolated_log_dir):
    names = [f"imported_{index}_" + "x" * 50 for index in range(4)]
    client.post("/api/api-tools/import", json={"tools": [{
        "name": name, "display_name": name, "description": "d", "method": "GET", "path": "/x", "full_url": "https://api.example.com/x",
    } for name in names]})
    entry = last_security_entry(isolated_log_dir)
    assert entry["event_type"] == "ADMIN_API_TOOLS_IMPORTED"
    assert entry["details"]["tools"] == names
def test_audit_field_names_survive_security_log_redaction(client, isolated_log_dir):
    tool = client.post("/api/api-tools", json={
        "name": "logged_tool", "display_name": "l", "description": "d", "method": "POST", "url": "https://api.example.com/x",
    }).json()["tool"]
    client.patch(f"/api/api-tools/{tool['id']}/toggle")
    entry = last_security_entry(isolated_log_dir)
    assert entry["event_type"] == "ADMIN_API_TOOL_UPDATED"
    assert entry["details"] == {
        "tool_id": tool["id"], "tool": tool["name"], "changed": ["is_enabled"], "is_enabled": False, "requires_approval": True,
    }
def test_testing_an_api_tool_is_audited_without_argument_values(client, events, monkeypatch):
    execute = AsyncMock(return_value={"status_code": 200, "is_success": True})
    monkeypatch.setattr(api_tools_api, "execute_api_tool", execute)
    created = client.post("/api/api-tools", json={
        "name": "salary_lookup", "display_name": "薪資", "description": "d", "method": "GET", "url": "https://api.example.com/x",
    }).json()["tool"]
    arguments = {f"field{i:02d}": "王小明" for i in range(60)}
    assert client.post(f"/api/api-tools/{created['id']}/test", json={"arguments": arguments}).status_code == 200
    event, kwargs = events[-1]
    assert event == "ADMIN_API_TOOL_TESTED"
    assert kwargs["details"] == {"tool_id": created["id"], "tool": "salary_lookup", "method": "GET", "arguments": sorted(arguments)[:50]}
    assert "王小明" not in str(kwargs["details"])
    execute.assert_awaited_once()