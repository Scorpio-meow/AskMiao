import json
from datetime import datetime
from unittest.mock import AsyncMock
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.api import api_tools as api_tools_api
from app.api import documents as documents_api
from app.api import mcp as mcp_api
from app.api import skills as skills_api
from app.core.jwt_auth import get_current_admin_user
from app.core.security_logging import sanitize_sensitive_data
from app.core.tool_secrets import SECRET_MASK
from app.core.user_context import get_current_user_id
from app.models import AgentSkill, Document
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
    for module in (api_tools_api, mcp_api, documents_api, skills_api):
        monkeypatch.setattr(module, "log_security_event", lambda event, **kwargs: captured.append((event, kwargs)))
    yield captured
    for _, kwargs in captured:
        assert kwargs["user_id"] == ADMIN["user_id"]
        assert sanitize_sensitive_data(kwargs["details"]) == kwargs["details"]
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
    line = (log_dir / "security.log").read_text(encoding="utf-8").splitlines()[-1]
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