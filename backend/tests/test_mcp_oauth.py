import ipaddress
import json
import time
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlparse
import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api import mcp
from app.core.jwt_auth import get_current_user_from_token
from app.core.limits import MAX_MCP_AUTH_CHALLENGE_CHARS
from app.core.security_logging import sanitize_sensitive_data
from app.core.tool_secrets import decrypt_json, encrypt_json
from app.models import McpServer, User
from app.models.database import SessionLocal
from app.services.mcp_oauth import bearer_challenge
from app.services.mcp_service import McpHttpStatusError, McpInsufficientScopeError, McpManager
PUBLIC_IP = ipaddress.ip_address("93.184.216.34")
ADMIN_USER = {"user_id": 1, "username": "admin", "email": "admin@example.com", "role": "admin", "is_admin": True}
SERVER_NAME = "oauth_test_server"
MCP_URL = "https://mcp.example.com/mcp"
class FakeServers:
    def __init__(self, registration=True):
        self.registration = registration
        self.token_requests = []
        self.registrations = []
        self.mcp_auth = []
        self.issued = 0
        self.issuer = "https://auth.example.com"
        self.scopes = ["mcp"]
        self.metadata_issuer = None
        self.resource = MCP_URL
        self.pkce = True
        self.iss_supported = False
        self.metadata_document = False
        self.challenge_scope = None
        self.insufficient_scope = None
    def handle(self, request):
        host = request.headers["host"]
        path = request.url.path
        if host == "mcp.example.com" and path == "/mcp":
            auth = request.headers.get("authorization")
            self.mcp_auth.append(auth)
            if auth not in {f"Bearer access-{i}" for i in range(1, self.issued + 1)} or auth == "Bearer access-1" and self.issued > 1:
                challenge = 'Bearer resource_metadata="https://mcp.example.com/.well-known/oauth-protected-resource/mcp"'
                if self.challenge_scope:
                    challenge += f', scope="{self.challenge_scope}"'
                return httpx.Response(401, headers={"www-authenticate": challenge}, request=request)
            if self.insufficient_scope:
                return httpx.Response(403, headers={
                    "www-authenticate": f'Bearer error="insufficient_scope", scope="{self.insufficient_scope}", error_description="need more"'
                }, request=request)
            body = json.loads(request.content)
            if "id" not in body:
                return httpx.Response(202, request=request)
            if body["method"] == "server/discover":
                return httpx.Response(400, request=request)
            result = {"capabilities": {"tools": {}}} if body["method"] == "initialize" else {"tools": [{"name": "secure_tool"}]}
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": result}, request=request)
        if host == "mcp.example.com" and path == "/.well-known/oauth-protected-resource/mcp":
            return httpx.Response(200, json={"resource": self.resource, "authorization_servers": [self.issuer], "scopes_supported": self.scopes}, request=request)
        if f"https://{host}" == self.issuer and path == "/.well-known/oauth-authorization-server":
            metadata = {
                "issuer": self.metadata_issuer or self.issuer,
                "authorization_endpoint": f"{self.issuer}/authorize",
                "token_endpoint": f"{self.issuer}/token",
            }
            if self.pkce:
                metadata["code_challenge_methods_supported"] = ["S256"]
            if self.registration:
                metadata["registration_endpoint"] = f"{self.issuer}/register"
            if self.iss_supported:
                metadata["authorization_response_iss_parameter_supported"] = True
            if self.metadata_document:
                metadata["client_id_metadata_document_supported"] = True
            return httpx.Response(200, json=metadata, request=request)
        if f"https://{host}" == self.issuer and path == "/register":
            self.registrations.append(json.loads(request.content))
            return httpx.Response(201, json={"client_id": f"registered-client-{len(self.registrations)}"}, request=request)
        if f"https://{host}" == self.issuer and path == "/token":
            form = parse_qs(request.content.decode())
            self.token_requests.append(form)
            self.issued += 1
            return httpx.Response(200, json={"access_token": f"access-{self.issued}", "refresh_token": f"refresh-{self.issued}", "expires_in": 3600}, request=request)
        return httpx.Response(404, request=request)
@pytest.fixture
def fake(monkeypatch):
    servers = FakeServers()
    async def fake_send(self, request):
        await request.aread()
        return servers.handle(request)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", fake_send)
    with patch("app.core.ssrf_protection.resolve_hostname", new_callable=AsyncMock) as mock_dns:
        mock_dns.return_value = [PUBLIC_IP]
        yield servers
@pytest.fixture
def client(existing_users):
    existing_users(ADMIN_USER)
    db = SessionLocal()
    db.query(McpServer).filter(McpServer.name == SERVER_NAME).delete()
    db.commit()
    db.close()
    app = FastAPI()
    app.include_router(mcp.router, prefix="/api/mcp")
    app.include_router(mcp.oauth_callback_router, prefix="/api/mcp")
    app.dependency_overrides[get_current_user_from_token] = lambda: ADMIN_USER
    yield TestClient(app, base_url="https://testserver")
    db = SessionLocal()
    db.query(McpServer).filter(McpServer.name == SERVER_NAME).delete()
    db.commit()
    db.close()
def create_server(client, **extra):
    response = client.post("/api/mcp/servers", json={
        "name": SERVER_NAME, "display_name": "OAuth 測試", "transport_type": "http", "url": MCP_URL, **extra,
    })
    assert response.status_code == 200, response.text
    return response.json()["server"]
def authorize(client):
    server = create_server(client)
    assert server["status"] == "error"
    assert "OAuth" in server["last_error"]
    start = client.post(f"/api/mcp/servers/{server['id']}/oauth/start")
    assert start.status_code == 200, start.text
    url = urlparse(start.json()["authorization_url"])
    params = {k: v[0] for k, v in parse_qs(url.query).items()}
    return server, url, params
def test_full_authorization_code_flow(fake, client):
    server, url, params = authorize(client)
    assert f"{url.scheme}://{url.netloc}{url.path}" == "https://auth.example.com/authorize"
    assert params["client_id"] == "registered-client-1"
    assert fake.registrations[0]["application_type"] == "web"
    assert params["code_challenge_method"] == "S256" and len(params["code_challenge"]) == 43
    assert params["resource"] == MCP_URL
    assert params["scope"] == "mcp"
    assert params["redirect_uri"] == "https://testserver/api/mcp/oauth/callback"
    page = client.get("/api/mcp/oauth/callback", params={"state": params["state"], "code": "the-code"})
    assert page.status_code == 200 and "授權完成" in page.text
    exchange = fake.token_requests[0]
    assert exchange["grant_type"] == ["authorization_code"] and exchange["code"] == ["the-code"]
    assert len(exchange["code_verifier"][0]) >= 43 and exchange["resource"] == [MCP_URL]
    replay = client.get("/api/mcp/oauth/callback", params={"state": params["state"], "code": "the-code"})
    assert replay.status_code == 400
    listed = client.get("/api/mcp/servers").json()["servers"]
    stored = next(s for s in listed if s["name"] == SERVER_NAME)
    assert stored["oauth_authorized"] is True
    assert "access-1" not in json.dumps(listed)
    discovered = client.post(f"/api/mcp/servers/{server['id']}/discover")
    assert discovered.status_code == 200, discovered.text
    assert [t["name"] for t in discovered.json()["tools"]] == ["secure_tool"]
    assert fake.mcp_auth[-1] == "Bearer access-1"
def test_expired_token_is_refreshed_before_use(fake, client):
    server, _, params = authorize(client)
    client.get("/api/mcp/oauth/callback", params={"state": params["state"], "code": "c"})
    with SessionLocal() as db:
        row = db.get(McpServer, server["id"])
        tokens = decrypt_json(row.oauth_tokens)
        tokens["expires_at"] = time.time() - 10
        row.oauth_tokens = encrypt_json(tokens)
        db.commit()
    discovered = client.post(f"/api/mcp/servers/{server['id']}/discover")
    assert discovered.status_code == 200, discovered.text
    assert fake.token_requests[-1]["grant_type"] == ["refresh_token"]
    assert fake.token_requests[-1]["refresh_token"] == ["refresh-1"]
    assert fake.mcp_auth[-1] == "Bearer access-2"
def test_rejected_or_unknown_callback_does_not_store_tokens(fake, client):
    server, _, params = authorize(client)
    denied = client.get("/api/mcp/oauth/callback", params={"state": params["state"], "error": "access_denied"})
    assert denied.status_code == 400
    assert client.get("/api/mcp/oauth/callback", params={"state": "forged", "code": "x"}).status_code == 400
    assert fake.token_requests == []
    with SessionLocal() as db:
        assert db.get(McpServer, server["id"]).oauth_tokens is None
def test_admin_client_is_used_without_registration(fake, client):
    fake.registration = False
    server = create_server(client, oauth_client={"client_id": "admin-client", "client_secret": "admin-secret", "scope": "read", "client_issuer": fake.issuer})
    assert server["oauth_client"] == {"client_id": "admin-client", "client_secret": "••••••••", "scope": "read", "client_issuer": fake.issuer}
    params = {k: v[0] for k, v in parse_qs(urlparse(client.post(f"/api/mcp/servers/{server['id']}/oauth/start").json()["authorization_url"]).query).items()}
    assert params["client_id"] == "admin-client" and params["scope"] == "read"
    client.get("/api/mcp/oauth/callback", params={"state": params["state"], "code": "c"})
    assert fake.token_requests[0]["code"] == ["c"]
    edited = client.put(f"/api/mcp/servers/{server['id']}", json={
        "display_name": "改名", "oauth_client": {"client_id": "admin-client", "client_secret": "••••••••", "scope": "read"},
    })
    assert edited.json()["server"]["oauth_authorized"] is True
    changed = client.put(f"/api/mcp/servers/{server['id']}", json={
        "oauth_client": {"client_id": "other-client", "client_secret": "••••••••", "scope": "read"},
    })
    assert changed.json()["server"]["oauth_authorized"] is False
    revoked = client.delete(f"/api/mcp/servers/{server['id']}/oauth")
    assert revoked.json()["server"]["oauth_authorized"] is False
def test_url_change_registers_a_new_client(fake, client):
    registrations = []
    handle = fake.handle
    def counting(request):
        if request.url.path == "/register":
            registrations.append(request)
        return handle(request)
    fake.handle = counting
    server, _, params = authorize(client)
    assert params["client_id"] == "registered-client-1"
    client.get("/api/mcp/oauth/callback", params={"state": params["state"], "code": "c"})
    edited = client.put(f"/api/mcp/servers/{server['id']}", json={"url": f"{MCP_URL}?tenant=2"})
    assert edited.json()["server"]["oauth_authorized"] is False
    with SessionLocal() as db:
        assert db.get(McpServer, server["id"]).oauth_config is None
    assert client.post(f"/api/mcp/servers/{server['id']}/oauth/start").status_code == 200
    assert len(registrations) == 2
def test_url_change_keeps_the_admin_client(fake, client):
    fake.registration = False
    server = create_server(client, oauth_client={"client_id": "admin-client", "client_secret": "admin-secret", "scope": "read", "client_issuer": fake.issuer})
    edited = client.put(f"/api/mcp/servers/{server['id']}", json={"url": f"{MCP_URL}?tenant=2"})
    assert edited.json()["server"]["oauth_client"]["client_id"] == "admin-client"
    params = {k: v[0] for k, v in parse_qs(urlparse(client.post(f"/api/mcp/servers/{server['id']}/oauth/start").json()["authorization_url"]).query).items()}
    assert params["client_id"] == "admin-client"
def test_missing_client_without_registration_is_reported(fake, client):
    fake.registration = False
    server = create_server(client)
    response = client.post(f"/api/mcp/servers/{server['id']}/oauth/start")
    assert response.status_code == 400
    assert "client_id" in response.json()["detail"]
def test_callback_validates_the_issuer_when_the_server_advertises_it(fake, client):
    fake.iss_supported = True
    _, _, params = authorize(client)
    missing = client.get("/api/mcp/oauth/callback", params={"state": params["state"], "code": "c"})
    assert missing.status_code == 400 and "發行者" in missing.text
    _, _, params = authorize_again(client)
    forged = client.get("/api/mcp/oauth/callback", params={"state": params["state"], "code": "c", "iss": "https://auth.example.com/"})
    assert forged.status_code == 400
    _, _, params = authorize_again(client)
    accepted = client.get("/api/mcp/oauth/callback", params={"state": params["state"], "code": "c", "iss": "https://auth.example.com"})
    assert accepted.status_code == 200
    assert len(fake.token_requests) == 1
def test_present_issuer_is_compared_even_without_advertisement(fake, client):
    _, _, params = authorize(client)
    mismatch = client.get("/api/mcp/oauth/callback", params={"state": params["state"], "code": "c", "iss": "https://evil.example.com"})
    assert mismatch.status_code == 400
    assert fake.token_requests == []
def authorize_again(client):
    server = next(s for s in client.get("/api/mcp/servers").json()["servers"] if s["name"] == SERVER_NAME)
    start = client.post(f"/api/mcp/servers/{server['id']}/oauth/start")
    assert start.status_code == 200, start.text
    url = urlparse(start.json()["authorization_url"])
    return server, url, {k: v[0] for k, v in parse_qs(url.query).items()}
@pytest.mark.parametrize("change", ["no_pkce", "issuer_mismatch"])
def test_unsafe_authorization_server_metadata_is_refused(fake, client, change):
    if change == "no_pkce":
        fake.pkce = False
    else:
        fake.metadata_issuer = "https://honest.example.com"
    server = create_server(client)
    response = client.post(f"/api/mcp/servers/{server['id']}/oauth/start")
    assert response.status_code == 400
    assert fake.registrations == []
def test_client_id_metadata_document_is_preferred_over_registration(fake, client):
    fake.metadata_document = True
    _, _, params = authorize(client)
    assert params["client_id"] == "https://testserver/api/mcp/oauth/client-metadata.json"
    assert fake.registrations == []
    document = client.get("/api/mcp/oauth/client-metadata.json").json()
    assert document["client_id"] == params["client_id"]
    assert document["redirect_uris"] == [params["redirect_uri"]]
    assert document["token_endpoint_auth_method"] == "none"
def test_challenged_scope_is_requested_instead_of_scopes_supported(fake, client):
    fake.challenge_scope = "files:read"
    _, _, params = authorize(client)
    assert params["scope"] == "files:read"
def test_plain_http_redirect_uri_is_refused(fake, existing_users):
    existing_users(ADMIN_USER)
    app = FastAPI()
    app.include_router(mcp.router, prefix="/api/mcp")
    app.include_router(mcp.oauth_callback_router, prefix="/api/mcp")
    app.dependency_overrides[get_current_user_from_token] = lambda: ADMIN_USER
    plain = TestClient(app)
    db = SessionLocal()
    db.query(McpServer).filter(McpServer.name == SERVER_NAME).delete()
    db.commit()
    db.close()
    server = create_server(plain)
    try:
        response = plain.post(f"/api/mcp/servers/{server['id']}/oauth/start")
        assert response.status_code == 400 and "HTTPS" in response.json()["detail"]
    finally:
        db = SessionLocal()
        db.query(McpServer).filter(McpServer.name == SERVER_NAME).delete()
        db.commit()
        db.close()
def test_insufficient_scope_requests_step_up_authorization(fake, client):
    server, _, params = authorize(client)
    client.get("/api/mcp/oauth/callback", params={"state": params["state"], "code": "c"})
    fake.insufficient_scope = "files:write"
    discovered = client.post(f"/api/mcp/servers/{server['id']}/discover")
    assert discovered.status_code == 400
    listed = next(s for s in client.get("/api/mcp/servers").json()["servers"] if s["name"] == SERVER_NAME)
    assert "額外的 OAuth 權限" in listed["last_error"]
    _, _, params = authorize_again(client)
    assert params["scope"] == "mcp files:write"
def test_registered_client_is_replaced_when_the_authorization_server_changes(fake, client):
    server, _, params = authorize(client)
    client.get("/api/mcp/oauth/callback", params={"state": params["state"], "code": "c"})
    fake.issuer = "https://auth2.example.com"
    fake.scopes = ["files:read"]
    _, url, params = authorize_again(client)
    assert url.netloc == "auth2.example.com"
    assert (params["client_id"], params["scope"]) == ("registered-client-2", "files:read")
    finish(client, params)
    assert decrypt_json(stored_server(server["id"]).oauth_config)["client_id"] == "registered-client-2"
def test_the_previous_grant_is_used_until_the_new_one_is_stored(fake, client):
    hosts = []
    handle = fake.handle
    def recorded(request):
        if request.url.path == "/token":
            hosts.append(request.headers["host"])
        return handle(request)
    fake.handle = recorded
    server, _, params = authorize(client)
    finish(client, params)
    def expire():
        with SessionLocal() as db:
            row = db.get(McpServer, server["id"])
            row.oauth_tokens = encrypt_json({**decrypt_json(row.oauth_tokens), "expires_at": time.time() - 10})
            db.commit()
        return stored_server(server["id"])
    before = expire()
    first_issuer = fake.issuer
    fake.issuer = "https://auth2.example.com"
    params = start_params(client, server["id"])
    pending = stored_server(server["id"])
    assert (pending.oauth_config, pending.oauth_tokens) == (before.oauth_config, before.oauth_tokens)
    fake.issuer = first_issuer
    assert client.post(f"/api/mcp/servers/{server['id']}/discover").status_code == 200
    assert hosts == ["auth.example.com"] * 2
    fake.issuer = "https://auth2.example.com"
    assert finish(client, params).status_code == 200
    config = decrypt_json(stored_server(server["id"]).oauth_config)
    assert (config["issuer"], config["client_id"], config["granted_scope"]) == (fake.issuer, "registered-client-2", "mcp")
    expire()
    client.post(f"/api/mcp/servers/{server['id']}/discover")
    assert hosts == ["auth.example.com"] * 2 + ["auth2.example.com"] * 2
    assert fake.token_requests[-1]["client_id"] == ["registered-client-2"]
def test_an_unfinished_authorization_reuses_the_registered_client(fake, client):
    server, _, first = authorize(client)
    assert start_params(client, server["id"])["client_id"] == first["client_id"]
    assert len(fake.registrations) == 1
@pytest.mark.parametrize("change", ["url", "client", "revoked"])
def test_a_changed_server_refuses_the_callback_of_a_renewed_grant(fake, client, change):
    client_fields = {"client_id": "admin-client", "client_secret": "admin-secret", "scope": "read", "client_issuer": fake.issuer}
    server = create_server(client, oauth_client=client_fields)
    finish(client, start_params(client, server["id"]))
    params = start_params(client, server["id"])
    path = f"/api/mcp/servers/{server['id']}"
    with SessionLocal() as db:
        row = db.get(McpServer, server["id"])
        if change == "url":
            row.url = OTHER_URL
        elif change == "client":
            row.oauth_config = encrypt_json({**decrypt_json(row.oauth_config), "scope": "write"})
        db.commit()
    if change == "revoked":
        client.delete(f"{path}/oauth")
    exchanged = len(fake.token_requests)
    assert finish(client, params).status_code == 400
    assert len(fake.token_requests) == exchanged
def test_a_scope_challenge_does_not_end_the_authorization_in_progress(fake, client):
    server, _, params = authorize(client)
    finish(client, params)
    params = start_params(client, server["id"])
    with pytest.raises(McpInsufficientScopeError):
        McpManager._record_scope_challenge(
            {"id": server["id"], "url": MCP_URL}, McpHttpStatusError(403, www_authenticate='Bearer error="insufficient_scope", scope="files:write"')
        )
    assert finish(client, params).status_code == 200
def test_admin_client_is_not_reused_with_another_authorization_server(fake, client):
    fake.registration = False
    server = create_server(client, oauth_client={"client_id": "admin-client", "client_secret": "admin-secret", "scope": "read", "client_issuer": fake.issuer})
    assert client.post(f"/api/mcp/servers/{server['id']}/oauth/start").status_code == 200
    fake.issuer = "https://auth2.example.com"
    response = client.post(f"/api/mcp/servers/{server['id']}/oauth/start")
    assert response.status_code == 400 and "client_id" in response.json()["detail"]
OTHER_ADMIN = {"user_id": 9101, "username": "other-admin", "email": "other-admin@example.com", "role": "admin", "is_admin": True}
OTHER_URL = "https://moved.example.com/mcp"
def start_params(client, server_id):
    start = client.post(f"/api/mcp/servers/{server_id}/oauth/start")
    assert start.status_code == 200, start.text
    return {k: v[0] for k, v in parse_qs(urlparse(start.json()["authorization_url"]).query).items()}
def stored_server(server_id):
    with SessionLocal() as db:
        row = db.get(McpServer, server_id)
        db.expunge_all()
        return row
def finish(client, params):
    return client.get("/api/mcp/oauth/callback", params={"state": params["state"], "code": "c"})
@pytest.mark.parametrize("change", ["demoted", "deactivated", "sessions_ended", "deleted"])
def test_callback_needs_the_initiator_to_still_be_an_admin(fake, client, existing_users, change):
    existing_users(OTHER_ADMIN)
    server = create_server(client)
    client.app.dependency_overrides[get_current_user_from_token] = lambda: OTHER_ADMIN
    params = start_params(client, server["id"])
    try:
        with SessionLocal() as db:
            user = db.get(User, OTHER_ADMIN["user_id"])
            if change == "demoted":
                user.is_admin = False
            elif change == "deactivated":
                user.is_active = False
            elif change == "sessions_ended":
                user.tokens_valid_after = datetime.utcnow() + timedelta(seconds=1)
            else:
                db.delete(user)
            db.commit()
        page = finish(client, params)
        assert page.status_code == 400
        assert fake.token_requests == []
        assert stored_server(server["id"]).oauth_tokens is None
    finally:
        with SessionLocal() as db:
            db.query(User).filter(User.id == OTHER_ADMIN["user_id"]).delete()
            db.commit()
@pytest.mark.parametrize("change", ["url", "client", "revoked", "other_issuer", "deleted"])
def test_callback_is_refused_when_the_server_changed_after_the_start(fake, client, change):
    server = create_server(client, oauth_client={
        "client_id": "admin-client", "client_secret": "admin-secret", "scope": "read", "client_issuer": fake.issuer,
    })
    params = start_params(client, server["id"])
    path = f"/api/mcp/servers/{server['id']}"
    if change == "url":
        assert client.put(path, json={"url": OTHER_URL}).status_code == 200
    elif change == "client":
        assert client.put(path, json={"oauth_client": {"client_id": "admin-client", "client_secret": "rotated", "scope": "read"}}).status_code == 200
    elif change == "revoked":
        assert client.delete(f"{path}/oauth").status_code == 200
    elif change == "other_issuer":
        fake.issuer = "https://auth2.example.com"
        client.put(path, json={"oauth_client": {
            "client_id": "admin-client", "client_secret": "••••••••", "scope": "read", "client_issuer": fake.issuer,
        }})
        assert client.post(f"{path}/oauth/start").status_code == 200
    else:
        assert client.delete(path).status_code == 200
    assert finish(client, params).status_code == 400
    assert fake.token_requests == []
    if change != "deleted":
        assert stored_server(server["id"]).oauth_tokens is None
def interrupt_token_requests(fake, grant_type, action):
    handle = fake.handle
    def interrupted(request):
        if request.url.path == "/token" and parse_qs(request.content.decode())["grant_type"] == [grant_type]:
            action()
        return handle(request)
    fake.handle = interrupted
@pytest.mark.parametrize("change", ["revoked", "url"])
def test_changes_during_the_code_exchange_discard_the_tokens(fake, client, change):
    server, _, params = authorize(client)
    path = f"/api/mcp/servers/{server['id']}"
    interrupt_token_requests(
        fake, "authorization_code",
        lambda: client.delete(f"{path}/oauth") if change == "revoked" else client.put(path, json={"url": OTHER_URL}),
    )
    assert finish(client, params).status_code == 400
    assert len(fake.token_requests) == 1
    assert stored_server(server["id"]).oauth_tokens is None
@pytest.mark.parametrize("change", ["revoked", "url"])
def test_changes_during_a_refresh_discard_the_new_tokens(fake, client, change):
    server, _, params = authorize(client)
    finish(client, params)
    with SessionLocal() as db:
        row = db.get(McpServer, server["id"])
        row.oauth_tokens = encrypt_json({**decrypt_json(row.oauth_tokens), "expires_at": time.time() - 10})
        db.commit()
    path = f"/api/mcp/servers/{server['id']}"
    interrupt_token_requests(
        fake, "refresh_token",
        lambda: client.delete(f"{path}/oauth") if change == "revoked" else client.put(path, json={"url": OTHER_URL}),
    )
    client.post(f"{path}/discover")
    assert fake.token_requests[-1]["grant_type"] == ["refresh_token"]
    assert stored_server(server["id"]).oauth_tokens is None
    assert "Bearer access-2" not in fake.mcp_auth
@pytest.mark.anyio
@pytest.mark.parametrize("force_refresh", [False, True])
async def test_tokens_of_the_current_url_are_not_sent_to_the_previous_one(fake, client, force_refresh):
    server = create_server(client)
    config = {"issuer": fake.issuer, "token_endpoint": f"{fake.issuer}/token", "resource": OTHER_URL, "client_id": "c"}
    with SessionLocal() as db:
        row = db.get(McpServer, server["id"])
        row.url = OTHER_URL
        row.oauth_config = encrypt_json(config)
        row.oauth_tokens = encrypt_json({"access_token": "for-the-new-url", "refresh_token": "r", "expires_at": None})
        db.commit()
    snapshot = {"id": server["id"], "url": MCP_URL, "headers": {}, "oauth_authorized": True}
    assert "Authorization" not in await McpManager._http_headers(snapshot, force_refresh=force_refresh)
    assert fake.token_requests == []
    current = await McpManager._http_headers({**snapshot, "url": OTHER_URL})
    assert current["Authorization"] == "Bearer for-the-new-url"
def test_scope_challenges_of_the_previous_url_are_ignored(fake, client):
    server, _, _ = authorize(client)
    with SessionLocal() as db:
        db.get(McpServer, server["id"]).url = OTHER_URL
        db.commit()
    error = McpHttpStatusError(403, www_authenticate='Bearer error="insufficient_scope", scope="files:write"')
    with pytest.raises(McpInsufficientScopeError):
        McpManager._record_scope_challenge({"id": server["id"], "url": MCP_URL}, error)
    assert "step_up_scopes" not in decrypt_json(stored_server(server["id"]).oauth_config)
def test_start_is_refused_when_the_url_changes_meanwhile(fake, client):
    server = create_server(client)
    handle = fake.handle
    def interrupted(request):
        if request.url.path == "/register":
            client.put(f"/api/mcp/servers/{server['id']}", json={"url": OTHER_URL})
        return handle(request)
    fake.handle = interrupted
    assert client.post(f"/api/mcp/servers/{server['id']}/oauth/start").status_code == 409
    row = stored_server(server["id"])
    assert (row.url, row.oauth_config) == (OTHER_URL, None)
@pytest.mark.parametrize("resource", [
    "https://drive.example.net/api", "http://mcp.example.com/mcp", "https://mcp.example.com/mc",
    "https://mcp.example.com/mcp/other", "https://mcp.example.com/mcp#part", "https://mcp.example.com:8443/mcp", "not a url",
])
def test_metadata_for_another_resource_is_refused(fake, client, resource):
    fake.resource = resource
    server = create_server(client)
    response = client.post(f"/api/mcp/servers/{server['id']}/oauth/start")
    assert response.status_code == 400 and "resource" in response.json()["detail"]
    assert fake.registrations == []
@pytest.mark.parametrize("resource", [MCP_URL, "https://mcp.example.com", "https://mcp.example.com/", "https://MCP.example.com:443/mcp/"])
def test_metadata_for_the_server_or_its_parent_is_accepted(fake, client, resource):
    fake.resource = resource
    _, _, params = authorize(client)
    assert params["resource"] == resource
def test_admin_client_needs_the_confirmed_authorization_server(fake, client):
    client_fields = {"client_id": "admin-client", "client_secret": "admin-secret", "scope": "read"}
    server = create_server(client, oauth_client=client_fields)
    path = f"/api/mcp/servers/{server['id']}"
    refused = client.post(f"{path}/oauth/start")
    assert refused.status_code == 400
    for shown in (fake.issuer, f"{fake.issuer}/authorize", f"{fake.issuer}/token"):
        assert shown in refused.json()["detail"]
    confirmed = client.put(path, json={"oauth_client": {**client_fields, "client_secret": "••••••••", "client_issuer": fake.issuer}})
    assert confirmed.json()["server"]["oauth_client"]["client_issuer"] == fake.issuer
    finish(client, start_params(client, server["id"]))
    resaved = client.put(path, json={"oauth_client": {**client_fields, "client_secret": "••••••••"}}).json()["server"]
    assert resaved["oauth_authorized"] is True and resaved["oauth_client"]["client_issuer"] == fake.issuer
    replaced = client.put(path, json={"oauth_client": {**client_fields, "client_id": "other-client"}}).json()["server"]
    assert replaced["oauth_authorized"] is False and replaced["oauth_client"]["client_issuer"] == ""
@pytest.mark.parametrize("authorized", [False, True])
def test_an_issuer_recorded_without_confirmation_is_not_trusted(fake, client, authorized):
    client_fields = {"client_id": "admin-client", "client_secret": "admin-secret", "scope": "read"}
    server = create_server(client, oauth_client=client_fields)
    path = f"/api/mcp/servers/{server['id']}"
    with SessionLocal() as db:
        row = db.get(McpServer, server["id"])
        row.oauth_config = encrypt_json({
            **client_fields, "client_source": "admin", "client_issuer": fake.issuer, "issuer": fake.issuer,
            "authorization_endpoint": f"{fake.issuer}/authorize", "token_endpoint": f"{fake.issuer}/token", "resource": MCP_URL,
        })
        row.oauth_tokens = encrypt_json({"access_token": "a", "refresh_token": "r", "expires_at": None}) if authorized else None
        db.commit()
    shown = client.get(path).json()["server"]["oauth_client"]
    assert shown["client_id"] == "admin-client" and shown["client_issuer"] == ""
    resaved = client.put(path, json={"display_name": "改名", "oauth_client": shown}).json()["server"]
    assert resaved["oauth_authorized"] is authorized and resaved["oauth_client"]["client_issuer"] == ""
    assert client.post(f"{path}/oauth/start").status_code == 400
    assert fake.token_requests == []
    moved = client.put(path, json={"url": OTHER_URL}).json()["server"]
    assert moved["oauth_client"]["client_issuer"] == ""
    client.put(path, json={"url": MCP_URL, "oauth_client": {**shown, "client_issuer": fake.issuer}})
    assert client.post(f"{path}/oauth/start").status_code == 200
def test_requested_step_up_scopes_are_bounded_and_can_be_cleared(fake, client):
    server, _, params = authorize(client)
    finish(client, params)
    def challenge(scope):
        with pytest.raises(McpInsufficientScopeError):
            McpManager._record_scope_challenge(
                {"id": server["id"], "url": MCP_URL}, McpHttpStatusError(403, www_authenticate=f'Bearer error="insufficient_scope", scope="{scope}"')
            )
        return decrypt_json(stored_server(server["id"]).oauth_config)["step_up_scopes"]
    assert challenge("files:write") == ["files:write"]
    stored = stored_server(server["id"]).oauth_config
    assert challenge("files:write") == ["files:write"] and stored_server(server["id"]).oauth_config == stored
    assert challenge("files:read") == ["files:write", "files:read"]
    for i in range(4):
        scopes = challenge(" ".join(f"scope-{i}-{n}" for n in range(200)))
        assert f"scope-{i}-199" in scopes and len(" ".join(scopes)) <= MAX_MCP_AUTH_CHALLENGE_CHARS
    assert client.delete(f"/api/mcp/servers/{server['id']}/oauth").status_code == 200
    assert "step_up_scopes" not in decrypt_json(stored_server(server["id"]).oauth_config)
    assert start_params(client, server["id"])["scope"] == "mcp"
def test_the_start_response_names_the_authorization_server(fake, client):
    server = create_server(client)
    assert client.post(f"/api/mcp/servers/{server['id']}/oauth/start").json()["issuer"] == fake.issuer
BLANK_CLIENT = {"client_id": "", "client_secret": "", "scope": "", "client_issuer": ""}
def test_a_blank_client_clears_settings_that_cannot_be_read(fake, client):
    server = create_server(client)
    foreign = "fernet:" + Fernet(Fernet.generate_key()).encrypt(b'{"client_id": "old"}').decode("ascii")
    with SessionLocal() as db:
        row = db.get(McpServer, server["id"])
        row.oauth_config = row.oauth_tokens = foreign
        db.commit()
    path = f"/api/mcp/servers/{server['id']}"
    renamed = client.put(path, json={"display_name": "改名"}).json()["server"]
    assert renamed["credentials_unreadable"] is True and stored_server(server["id"]).oauth_config == foreign
    saved = client.put(path, json={"oauth_client": BLANK_CLIENT}).json()["server"]
    assert saved["credentials_unreadable"] is False and saved["oauth_authorized"] is False
    row = stored_server(server["id"])
    assert row.oauth_config is None and row.oauth_tokens is None
def test_a_blank_client_keeps_the_registered_client(fake, client):
    server, _, params = authorize(client)
    finish(client, params)
    before = stored_server(server["id"])
    assert client.put(f"/api/mcp/servers/{server['id']}", json={"oauth_client": BLANK_CLIENT}).status_code == 200
    after = stored_server(server["id"])
    assert (after.oauth_config, after.oauth_tokens) == (before.oauth_config, before.oauth_tokens)
def test_starting_an_authorization_is_audited(fake, client, monkeypatch):
    events = []
    monkeypatch.setattr(mcp, "log_security_event", lambda event, **kwargs: events.append((event, kwargs)))
    server, _, params = authorize(client)
    details = {"server_id": server["id"], "server": SERVER_NAME, "issuer": fake.issuer}
    event, kwargs = events[-1]
    assert (event, kwargs["user_id"], kwargs["details"]) == ("ADMIN_MCP_OAUTH_STARTED", ADMIN_USER["user_id"], details)
    assert sanitize_sensitive_data(details) == details
def test_long_challenge_headers_are_ignored():
    assert bearer_challenge('Bearer realm="r", scope="files:read files:write", error="insufficient_scope"') == {
        "realm": "r", "scope": "files:read files:write", "error": "insufficient_scope",
    }
    assert bearer_challenge('Bearer scope="files:read", note="' + "a" * MAX_MCP_AUTH_CHALLENGE_CHARS + '"') == {}
    assert bearer_challenge("a" * MAX_MCP_AUTH_CHALLENGE_CHARS) == {}