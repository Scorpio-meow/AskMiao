import asyncio
import json
import logging
import tracemalloc
from datetime import timedelta
from types import SimpleNamespace
import bcrypt
import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.dialects import sqlite
from sqlalchemy.exc import IntegrityError, TimeoutError as SQLAlchemyTimeoutError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import QueuePool, StaticPool
from sqlalchemy.schema import CreateTable
from app.api import admin as admin_api
from app.api import auth as auth_api
from app.api import chat as chat_api
from app.core import body_limit, lifespan as lifespan_module, security_logging
from app.core.body_limit import LARGE_BODY_ROUTES, RequestBodyLimitMiddleware
from app.core.config import settings
from app.core.jwt_auth import (
    PasswordManager,
    TokenManager,
    create_token_pair,
    get_current_admin_user,
    revoke_token,
    token_subject,
    user_for_access_token,
    verify_refresh_token,
)
from app.core.limits import (
    JSON_ITEM_BYTES,
    LARGE_BODY_GRACE_SECONDS,
    LARGE_BODY_MIN_BYTES_PER_SECOND,
    MAX_ATTACHMENT_TEXT_CHARS,
    MAX_CHAT_ATTACHMENTS,
    MAX_CHAT_MESSAGE_CHARS,
    MAX_CHAT_REQUEST_BODY_BYTES,
    MAX_HELD_CHAT_BODY_BYTES_PER_USER,
    MAX_REPORTED_VALIDATION_ERRORS,
    MAX_VALIDATION_MESSAGE_CHARS,
    MIB,
    REFRESH_REUSE_GRACE_SECONDS,
)
from app.core.login_throttle import FailureTracker
from app.core.security_logging import SecurityLogHandler, log_security_event, security_log_is_failing
from app.core.token_revocation import token_hash
from app.core.user_context import get_current_user_id
from app.crud import crud_user
from app.models import Conversation, FileAttachment, LlmConnection, Message, MessageCreate, RevokedToken, User, database
from app.models.database import Base, get_db, upgrade_schema
OLD_PASSWORD = "Kumquat-Lantern-8"
RESET_PASSWORD = "Walnut-Harbour-4"
NEW_PASSWORD = "Juniper-Compass-6"
FORM = "multipart/form-data; boundary=b"
@pytest.fixture
def sessions(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    monkeypatch.setattr(database, "SessionLocal", Session)
    with Session() as db:
        crud_user.create_user(db, "member", "member@example.com", OLD_PASSWORD)
        crud_user.create_user(db, "root", "root@example.com", OLD_PASSWORD, role="admin", is_admin=True)
    yield Session
    engine.dispose()
def auth_app(Session):
    def override_db():
        with Session() as db:
            yield db
    app = FastAPI()
    app.include_router(auth_api.router)
    app.include_router(admin_api.router, prefix="/api/admin")
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_admin_user] = lambda: {"user_id": 2, "username": "root", "is_admin": True}
    return app
@pytest.fixture
def http(sessions):
    return TestClient(auth_app(sessions))
def reset_password(Session, user_id=1):
    with Session() as db:
        assert crud_user.update_user_password(db, user_id, RESET_PASSWORD)
def login(http, password=OLD_PASSWORD, name="member"):
    http.cookies.clear()
    response = http.post("/api/auth/login", json={"username": name, "password": password})
    http.cookies.clear()
    return response
def bearer(response):
    return {"Authorization": f"Bearer {response.json()['tokens']['access_token']}"}
def refresh(http, token):
    http.cookies.clear()
    response = http.post("/api/auth/refresh", headers={"Cookie": f"refresh_token={token}"})
    http.cookies.clear()
    return response
def access_token(Session, user_id):
    with Session() as db:
        return create_token_pair(token_subject(db.get(User, user_id)))["access_token"]
class RecordingApp:
    def __init__(self):
        self.calls = 0
    async def __call__(self, scope, receive, send):
        self.calls += 1
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"{}"})
async def call(app, path, headers, receive=None):
    sent = []
    async def send(message):
        sent.append(message)
    async def body_must_not_be_read():
        raise AssertionError("request body was read")
    scope = {
        "type": "http", "method": "POST", "path": path, "query_string": b"", "client": ("10.0.0.1", 1),
        "headers": [(name.encode(), value.encode()) for name, value in headers],
    }
    await app(scope, receive or body_must_not_be_read, send)
    return sent[0]["status"], dict(sent[0]["headers"]), sent[1]["body"].decode("utf-8")
async def until(condition):
    for _ in range(300):
        if condition():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("condition was not reached")
@pytest.mark.anyio
@pytest.mark.parametrize("content_types, status", [
    ([f"{FORM}; charset=utf-16"], 400),
    (['Multipart/Form-Data; Charset="latin-1"; boundary=b'], 400),
    ([f"{FORM}; charset=no-such-codec"], 400),
    ([f"{FORM}; charset=utf-16", FORM], 400),
    ([FORM], 200),
    ([f"{FORM}; charset=UTF-8"], 200),
    (["application/json; charset=utf-16"], 200),
    ([], 200),
])
async def test_multipart_forms_only_accept_utf8(content_types, status):
    inner = RecordingApp()
    received, _, body = await call(RequestBodyLimitMiddleware(inner), "/api/any", [("content-type", value) for value in content_types])
    assert (received, inner.calls) == (status, int(status == 200))
    if status == 400:
        assert json.loads(body) == {"detail": "表單只接受 UTF-8 編碼"}
@pytest.mark.anyio
@pytest.mark.parametrize("path", [*LARGE_BODY_ROUTES, "/api/chat/send/"])
async def test_large_body_routes_need_a_valid_login_before_the_body_is_read(sessions, path):
    inner = RecordingApp()
    app = RequestBodyLimitMiddleware(inner)
    for headers in ([], [("content-length", "100")], [("authorization", "Bearer bad"), ("content-length", str(3 * MIB))]):
        status, headers, body = await call(app, path, headers)
        assert (status, headers[b"www-authenticate"], json.loads(body)) == (401, b"Bearer", {"detail": "需要有效的登入"})
    assert inner.calls == 0
@pytest.mark.anyio
@pytest.mark.parametrize("path", ["/api/documents/upload", "/api/skills/upload", "/api/skills/upload-folder/"])
async def test_admin_uploads_are_refused_before_the_body_is_read(sessions, path):
    inner = RecordingApp()
    app = RequestBodyLimitMiddleware(inner)
    status, _, body = await call(app, path, [("content-type", FORM), ("authorization", f"Bearer {access_token(sessions, 1)}")])
    assert (status, json.loads(body)) == (403, {"detail": "需要管理員權限"})
    assert inner.calls == 0
    status, _, _ = await call(app, path, [("content-type", FORM), ("authorization", f"Bearer {access_token(sessions, 2)}")])
    assert (status, inner.calls) == (200, 1)
def test_large_body_allowance_follows_the_current_state_of_the_account(sessions):
    headers = {b"authorization": f"Bearer {access_token(sessions, 2)}".encode()}
    assert body_limit._access_token_user(headers) == {"user_id": 2, "is_admin": True}
    with sessions() as db:
        db.get(User, 2).is_admin = False
        db.commit()
    assert body_limit._access_token_user(headers) == {"user_id": 2, "is_admin": False}
    with sessions() as db:
        db.get(User, 2).is_active = False
        db.commit()
    assert body_limit._access_token_user(headers) is None
def member_requests(monkeypatch, inner):
    monkeypatch.setattr(body_limit, "_access_token_user", lambda headers: {"user_id": int(headers[b"authorization"]), "is_admin": True})
    app = RequestBodyLimitMiddleware(inner)
    def post(user_id, *chunks, path="/api/chat/send", declared=None):
        headers = [("authorization", str(user_id))] + ([("content-length", str(declared))] if declared is not None else [])
        messages = [{"type": "http.request", "body": chunk, "more_body": index < len(chunks) - 1} for index, chunk in enumerate(chunks)]
        async def receive():
            return messages.pop(0)
        return asyncio.wait_for(call(app, path, headers, receive), 5)
    return app, post
async def read_body(receive):
    while (await receive()).get("more_body"):
        pass
@pytest.fixture
def small_body_limits(monkeypatch):
    monkeypatch.setattr(body_limit, "MAX_REQUEST_BODY_BYTES", 10)
    monkeypatch.setattr(body_limit, "MAX_HELD_CHAT_BODY_BYTES_PER_USER", 200)
    monkeypatch.setattr(body_limit, "MAX_HELD_CHAT_BODY_BYTES", 300)
@pytest.mark.anyio
async def test_chat_bodies_in_memory_are_limited_per_user_and_in_total(monkeypatch, small_body_limits):
    finish = asyncio.Event()
    async def slow_answer(scope, receive, send):
        await read_body(receive)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await finish.wait()
        await send({"type": "http.response.body", "body": b"{}"})
    app, post = member_requests(monkeypatch, slow_answer)
    pending = [asyncio.create_task(post(1, b"x" * 80, b"x" * 40, declared=120))]
    await until(lambda: app._held_bytes.total() == 120)
    status, headers, body = await post(1, declared=81)
    assert (status, headers[b"retry-after"], json.loads(body)["detail"]) == (429, b"5", "同時傳送的大型內容過多，請稍後再試")
    assert (await post(1, b"x" * 40, b"x" * 41))[0] == 429
    pending.append(asyncio.create_task(post(2, b"x" * 180)))
    await until(lambda: app._held_bytes.total() == 300)
    assert (await post(3, b"x" * 11))[0] == 429
    pending.append(asyncio.create_task(post(3, b"x" * 10)))
    await until(lambda: app._held_bytes.total() == 310)
    finish.set()
    assert {status for status, _, _ in await asyncio.gather(*pending)} == {200}
    assert not app._held_bytes
    assert (await post(1, b"x" * 200))[0] == 200
@pytest.mark.anyio
async def test_memory_of_a_failed_request_is_given_back(monkeypatch, small_body_limits):
    async def failing(scope, receive, send):
        await read_body(receive)
        raise RuntimeError("boom")
    app, post = member_requests(monkeypatch, failing)
    with pytest.raises(RuntimeError):
        await post(1, b"x" * 100)
    assert not app._held_bytes
@pytest.mark.anyio
async def test_json_with_very_many_items_counts_as_a_large_body(monkeypatch):
    held = []
    async def reader(scope, receive, send):
        await read_body(receive)
        held.append(app._held_bytes[1])
        await RecordingApp()(scope, receive, send)
    app, post = member_requests(monkeypatch, reader)
    items = b"{}," * (MAX_HELD_CHAT_BODY_BYTES_PER_USER // (2 * JSON_ITEM_BYTES))
    assert len(items) < 2 * MIB
    status, _, body = await post(1, items)
    assert (status, json.loads(body)["detail"], held) == (413, "請求內容超過大小上限", [])
    longest_texts = b"," * (MAX_CHAT_MESSAGE_CHARS + MAX_CHAT_ATTACHMENTS * MAX_ATTACHMENT_TEXT_CHARS)
    assert (await post(1, longest_texts))[0] == 200
    assert held[0] - len(longest_texts) + MAX_CHAT_REQUEST_BODY_BYTES <= MAX_HELD_CHAT_BODY_BYTES_PER_USER
    assert 2 * MAX_CHAT_REQUEST_BODY_BYTES <= MAX_HELD_CHAT_BODY_BYTES_PER_USER
@pytest.mark.anyio
async def test_admin_uploads_do_not_use_up_the_memory_for_chat_bodies(monkeypatch, small_body_limits):
    async def reader(scope, receive, send):
        await read_body(receive)
        await RecordingApp()(scope, receive, send)
    app, post = member_requests(monkeypatch, reader)
    app._held_bytes[1] = 200
    assert (await post(1, b"x" * 500, path="/api/documents/upload"))[0] == 200
    assert app._held_bytes == {1: 200}
@pytest.mark.anyio
@pytest.mark.parametrize("path", ["/api/chat/send", "/api/documents/upload"])
async def test_a_body_cannot_be_larger_than_declared(monkeypatch, path):
    async def reader(scope, receive, send):
        await read_body(receive)
        await RecordingApp()(scope, receive, send)
    _, post = member_requests(monkeypatch, reader)
    assert (await post(1, b"x" * 5, declared=5, path=path))[0] == 200
    assert (await post(1, b"x" * 5, b"x", declared=5, path=path))[0] == 413
@pytest.mark.anyio
async def test_an_upload_that_never_finishes_is_ended_but_a_long_answer_is_not(monkeypatch):
    monkeypatch.setattr(body_limit, "LARGE_BODY_GRACE_SECONDS", 0.05)
    monkeypatch.setattr(body_limit, "_access_token_user", lambda headers: {"user_id": 1, "is_admin": True})
    async def reader(scope, receive, send):
        await read_body(receive)
        assert (await receive())["type"] == "http.disconnect"
        await RecordingApp()(scope, receive, send)
    app = RequestBodyLimitMiddleware(reader)
    def receiver(*messages):
        waiting = list(messages)
        async def receive():
            if waiting:
                return waiting.pop(0)
            await asyncio.sleep(0.2 if messages[-1]["more_body"] is False else 60)
            return {"type": "http.disconnect"}
        return receive
    part = {"type": "http.request", "body": b"x" * 5, "more_body": True}
    for path in LARGE_BODY_ROUTES:
        status, _, body = await asyncio.wait_for(call(app, path, [("content-length", "10")], receiver(part)), 5)
        assert (status, json.loads(body)["detail"]) == (408, "上傳時間過長，請檢查網路後再試")
        assert not app._held_bytes
        finished = receiver(part, {**part, "more_body": False})
        assert (await asyncio.wait_for(call(app, path, [("content-length", "10")], finished), 5))[0] == 200
MESSAGE = {"content": "hi", "connection_id": 1, "model_name": "m"}
@pytest.fixture
def chat_app(sessions, monkeypatch):
    app = FastAPI()
    app.include_router(chat_api.router, prefix="/api/chat")
    app.dependency_overrides[get_db] = lambda: None
    app.dependency_overrides[get_current_user_id] = lambda: 1
    monkeypatch.setattr(chat_api, "_access_state", lambda *args: chat_api._Access(None, False, False))
    return app
@pytest.mark.anyio
async def test_the_body_of_a_message_is_not_kept_while_it_is_answered(chat_app, monkeypatch):
    in_use = []
    def record_memory(*args):
        in_use.append(tracemalloc.get_traced_memory()[0])
        return chat_api._Access(None, False, False)
    monkeypatch.setattr(chat_api, "_access_state", record_memory)
    async def send_message(body):
        async def receive():
            return {"type": "http.request", "body": body, "more_body": False}
        status, _, _ = await call(chat_app, "/api/chat/send", [("content-type", "application/json")], receive)
        assert status == 401
    small, large = (json.dumps({**MESSAGE, "other": "a" * size + "\U0001f600"}).encode() for size in (1, 500_000))
    await send_message(small)
    tracemalloc.start()
    try:
        await send_message(small)
        await send_message(large)
    finally:
        tracemalloc.stop()
    assert in_use[2] - in_use[1] < len(large) // 4
def test_every_text_of_a_message_has_a_limit():
    schema = chat_api.MESSAGE_SCHEMA
    fields = {**schema["properties"], **schema["$defs"]["FileAttachment"]["properties"]}
    texts = {
        name: option for name, field in fields.items() for option in field.get("anyOf", [field]) if option["type"] == "string"
    }
    assert {name for name, option in texts.items() if "maxLength" not in option and "pattern" not in option} == {"data_url"}
    assert {"content", "model_name", "reasoning_effort", "mode", "filename", "file_type", "data_url"} <= set(texts)
    with pytest.raises(ValidationError):
        MessageCreate(**MESSAGE, reasoning_effort="x" * 21)
    assert MessageCreate(**MESSAGE, reasoning_effort=None).reasoning_effort is None
@pytest.mark.parametrize("letter", ["\u5716", "\U00020bb7"])
def test_attachment_data_only_contains_ascii(letter):
    FileAttachment(filename=letter, file_type="image/png", data_url="data:image/png;name=a;base64,QUFB")
    with pytest.raises(ValidationError):
        FileAttachment(filename="a", file_type="image/png", data_url=f"data:image/png;name={letter};base64,QUFB")
@pytest.mark.parametrize("body, location", [
    ({}, ["body", "content"]),
    ({**MESSAGE, "content": "x" * (MAX_CHAT_MESSAGE_CHARS + 1)}, ["body", "content"]),
    ({**MESSAGE, "attachments": [{"filename": "a", "file_type": "b", "data_url": "bad"}]}, ["body", "attachments", 0, "data_url"]),
])
def test_a_rejected_message_names_the_field(chat_app, body, location):
    client = TestClient(chat_app)
    response = client.post("/api/chat/send", json=body)
    assert (response.status_code, response.json()["detail"][0]["loc"]) == (422, location)
    assert client.post("/api/chat/send", content=b"{", headers={"Content-Type": "application/json"}).status_code == 422
    assert client.post("/api/chat/send", json=MESSAGE).status_code == 401
@pytest.mark.anyio
async def test_a_message_that_stops_halfway_is_not_a_server_error(chat_app):
    messages = [{"type": "http.request", "body": b"{", "more_body": True}, {"type": "http.disconnect"}]
    async def receive():
        return messages.pop(0)
    status, _, _ = await call(chat_app, "/api/chat/send", [("content-type", "application/json")], receive)
    assert status == 400
def test_the_api_description_still_lists_the_fields_of_a_message(chat_app):
    description = chat_app.openapi()
    body = description["paths"]["/api/chat/send"]["post"]["requestBody"]["content"]["application/json"]["schema"]
    assert set(body["properties"]) == set(MessageCreate.model_fields)
    assert json.dumps(body["properties"]).count("#/components/schemas/FileAttachment") == 1
    assert "FileAttachment" in description["components"]["schemas"]
def test_slow_connections_have_time_for_the_largest_attachments():
    seconds = LARGE_BODY_GRACE_SECONDS + MAX_CHAT_REQUEST_BODY_BYTES / LARGE_BODY_MIN_BYTES_PER_SECOND
    assert MAX_CHAT_REQUEST_BODY_BYTES * 8 / seconds < 300_000
def test_rejected_input_is_not_sent_back():
    import main
    from app.core.error_response import invalid_request_response
    assert main.app.exception_handlers[RequestValidationError] is invalid_request_response
    response = TestClient(main.app).post("/api/auth/login", json={"username": [{"marker-value": 1}] * 50, "password": "Secret-value-1"})
    [error] = response.json()["detail"]
    assert response.status_code == 422
    assert (error["loc"], set(error)) == (["body", "username"], {"type", "loc", "msg"})
    assert "marker-value" not in response.text and "Secret-value-1" not in response.text
@pytest.mark.anyio
async def test_the_list_of_input_errors_has_a_limit():
    from app.core.error_response import invalid_request_response
    errors = [{"type": "value_error", "loc": ("body", index, "k" * 5_000), "msg": "m" * 5_000, "input": "i", "ctx": {}} for index in range(500)]
    response = await invalid_request_response(None, RequestValidationError(errors))
    detail = json.loads(response.body)["detail"]
    assert len(detail) == MAX_REPORTED_VALIDATION_ERRORS
    assert detail[3] == {
        "type": "value_error", "loc": ["body", 3, "k" * MAX_VALIDATION_MESSAGE_CHARS], "msg": "m" * MAX_VALIDATION_MESSAGE_CHARS,
    }
@pytest.mark.parametrize("padding", ["=", "==", "===="])
def test_a_token_has_only_one_accepted_spelling(sessions, padding):
    with sessions() as db:
        tokens = create_token_pair(token_subject(db.get(User, 1)))
        header, payload, signature = tokens["access_token"].split(".")
        variants = [f"{header}.{payload}.{signature}{padding}", f"{header}.{payload}{padding}.{signature}", f"{header}{padding}.{payload}.{signature}"]
        for variant in variants:
            with pytest.raises(HTTPException) as refused:
                user_for_access_token(db, variant)
            assert refused.value.status_code == 401
            with pytest.raises(HTTPException):
                TokenManager.decode_token_ignoring_expiry(variant)
            assert not revoke_token(db, variant)
        with pytest.raises(HTTPException):
            verify_refresh_token(db, tokens["refresh_token"] + padding)
        assert user_for_access_token(db, tokens["access_token"]).id == 1
def test_revoked_tokens_stay_revoked_in_any_spelling_and_from_older_rows(http, sessions):
    first = login(http)
    refresh_token = first.cookies["refresh_token"]
    with sessions() as db:
        expires_at = crud_user.datetime.utcnow() + timedelta(days=1)
        db.add(RevokedToken(token_hash=token_hash(refresh_token), expires_at=expires_at, revoked_at=None))
        db.add(RevokedToken(token_hash=token_hash(first.json()["tokens"]["access_token"]), expires_at=expires_at, revoked_at=None))
        db.commit()
    for suffix in ("", "=", "=="):
        assert refresh(http, refresh_token + suffix).status_code == 401
        headers = {"Authorization": bearer(first)["Authorization"] + suffix}
        assert http.get("/api/auth/me", headers=headers).status_code == 401
    assert bearer_works(http, login(http))
def bearer_works(http, response):
    return http.get("/api/auth/me", headers=bearer(response)).status_code == 200
def test_a_login_that_overlaps_a_reset_gets_no_working_tokens(http, sessions, monkeypatch):
    authenticate = auth_api.authenticate_user
    def reset_after_check(*args):
        user = authenticate(*args)
        reset_password(sessions)
        return user
    monkeypatch.setattr(auth_api, "authenticate_user", reset_after_check)
    overlapping = login(http)
    assert not bearer_works(http, overlapping)
    assert refresh(http, overlapping.cookies["refresh_token"]).status_code == 401
    monkeypatch.undo()
    assert login(http, RESET_PASSWORD).status_code == 200
def test_a_refresh_that_overlaps_a_reset_gets_no_working_tokens(http, sessions, monkeypatch):
    refresh_token = login(http).cookies["refresh_token"]
    revoke = auth_api.revoke_token
    def reset_before_rotation(db, token):
        reset_password(sessions)
        return revoke(db, token)
    monkeypatch.setattr(auth_api, "revoke_token", reset_before_rotation)
    overlapping = refresh(http, refresh_token)
    headers = {"Authorization": f"Bearer {overlapping.json()['access_token']}"}
    assert http.get("/api/auth/me", headers=headers).status_code == 401
    assert refresh(http, overlapping.cookies["refresh_token"]).status_code == 401
def test_a_password_change_that_overlaps_a_reset_does_not_replace_the_new_password(http, sessions, monkeypatch):
    headers = bearer(login(http))
    update = auth_api.update_user_password
    def reset_before_write(*args):
        reset_password(sessions)
        return update(*args)
    monkeypatch.setattr(auth_api, "update_user_password", reset_before_write)
    response = http.post("/api/auth/change-password", headers=headers, json={
        "current_password": OLD_PASSWORD, "new_password": NEW_PASSWORD, "confirm_password": NEW_PASSWORD,
    })
    assert (response.status_code, response.json()["detail"]) == (401, "密碼已在其他地方變更，請重新登入")
    assert login(http, NEW_PASSWORD).status_code == 401
    assert login(http, RESET_PASSWORD).status_code == 200
def legacy_hash(password):
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(4)).decode()
def test_a_hash_upgrade_that_overlaps_a_reset_does_not_restore_the_old_password(sessions, monkeypatch):
    with sessions() as db:
        db.get(User, 1).hashed_password = legacy_hash(OLD_PASSWORD)
        db.commit()
    needs_rehash = PasswordManager.needs_rehash
    def reset_before_upgrade(stored):
        reset_password(sessions)
        return needs_rehash(stored)
    monkeypatch.setattr(PasswordManager, "needs_rehash", staticmethod(reset_before_upgrade))
    with sessions() as db:
        assert crud_user.authenticate_user(db, "member", OLD_PASSWORD) is None
    with sessions() as db:
        assert PasswordManager.verify_password(RESET_PASSWORD, db.get(User, 1).hashed_password)
def test_two_logins_that_upgrade_the_same_hash_both_succeed(sessions, monkeypatch):
    with sessions() as db:
        db.get(User, 1).hashed_password = legacy_hash(OLD_PASSWORD)
        db.commit()
    needs_rehash = PasswordManager.needs_rehash
    other_logins = []
    def other_login_first(stored):
        if not other_logins:
            other_logins.append(None)
            with sessions() as db:
                other_logins[0] = crud_user.authenticate_user(db, "member", OLD_PASSWORD).id
        return needs_rehash(stored)
    monkeypatch.setattr(PasswordManager, "needs_rehash", staticmethod(other_login_first))
    with sessions() as db:
        assert crud_user.authenticate_user(db, "member", OLD_PASSWORD).id == 1
    assert other_logins == [1]
def test_a_legacy_hash_is_still_upgraded_at_login(sessions):
    with sessions() as db:
        db.get(User, 1).hashed_password = legacy_hash(OLD_PASSWORD)
        db.commit()
        user = crud_user.authenticate_user(db, "member", OLD_PASSWORD)
        assert user.hashed_password.startswith("$argon2") and user.last_login is not None
        assert crud_user.authenticate_user(db, "member", OLD_PASSWORD).id == 1
def test_failed_logins_do_the_same_hashing_work_for_every_account(sessions, monkeypatch):
    with sessions() as db:
        dormant = crud_user.create_user(db, "dormant", "dormant@example.com", OLD_PASSWORD)
        dormant.hashed_password = legacy_hash(OLD_PASSWORD)
        crud_user.create_user(db, "former", "former@example.com", OLD_PASSWORD).is_active = False
        db.commit()
        crud_user._dummy_password_hash()
        checked = []
        monkeypatch.setattr(PasswordManager, "verify_password", staticmethod(lambda password, stored: checked.append(stored[:2]) or False))
        for name in ("member", "dormant", "former", "nobody"):
            assert crud_user.authenticate_user(db, name, "wrong") is None
            assert sorted(checked) == ["$2", "$a"], name
            checked.clear()
def age_revocation(Session, token):
    with Session() as db:
        db.get(RevokedToken, token_hash(token)).revoked_at -= timedelta(seconds=REFRESH_REUSE_GRACE_SECONDS + 1)
        db.commit()
def test_reusing_an_old_refresh_token_ends_the_session_that_came_from_it(http, sessions, monkeypatch):
    events = []
    monkeypatch.setattr(auth_api, "log_security_event", lambda event, **kwargs: events.append((event, kwargs.get("details"))))
    stolen, other_device = login(http), login(http)
    first_token = stolen.cookies["refresh_token"]
    rotated = refresh(http, first_token)
    newest = refresh(http, rotated.cookies["refresh_token"])
    age_revocation(sessions, first_token)
    events.clear()
    assert refresh(http, first_token).status_code == 401
    assert events == [("REFRESH_TOKEN_REUSED", {"session_ended": True})]
    assert refresh(http, newest.cookies["refresh_token"]).status_code == 401
    assert http.get("/api/auth/me", headers={"Authorization": f"Bearer {newest.json()['access_token']}"}).status_code == 401
    assert bearer_works(http, other_device)
    assert refresh(http, other_device.cookies["refresh_token"]).status_code == 200
def log_out(http, access, refresh_token):
    http.cookies.clear()
    response = http.post("/api/auth/logout", headers={"Authorization": f"Bearer {access}", "Cookie": f"refresh_token={refresh_token}"})
    http.cookies.clear()
    return response.status_code
def test_logging_out_ends_tokens_that_were_already_renewed_elsewhere(http):
    device, other_device = login(http), login(http)
    renewed = refresh(http, device.cookies["refresh_token"])
    assert log_out(http, device.json()["tokens"]["access_token"], device.cookies["refresh_token"]) == 200
    assert refresh(http, renewed.cookies["refresh_token"]).status_code == 401
    assert http.get("/api/auth/me", headers={"Authorization": f"Bearer {renewed.json()['access_token']}"}).status_code == 401
    assert bearer_works(http, other_device)
@pytest.mark.parametrize("session", [{}, {"sid": "from-the-cookie"}])
def test_logging_out_ends_the_session_of_the_cookie_as_well(http, session):
    other_device = login(http)
    cookie = TokenManager.create_refresh_token({"sub": "1", **session})
    renewed = refresh(http, cookie)
    assert renewed.status_code == 200
    assert log_out(http, TokenManager.create_access_token({"sub": "1"}), cookie) == 200
    assert refresh(http, renewed.cookies["refresh_token"]).status_code == 401
    assert http.get("/api/auth/me", headers={"Authorization": f"Bearer {renewed.json()['access_token']}"}).status_code == 401
    assert bearer_works(http, other_device)
def test_a_cookie_that_is_not_a_token_does_not_prevent_logging_out(http):
    device = login(http)
    assert log_out(http, device.json()["tokens"]["access_token"], "not-a-token") == 200
    assert not bearer_works(http, device)
def test_a_renewal_that_overlaps_a_logout_gets_no_working_tokens(http, monkeypatch):
    device = login(http)
    renew = auth_api._rotate_refresh_token
    def log_out_before_the_answer(*args):
        renewed = renew(*args)
        assert log_out(TestClient(http.app), device.json()["tokens"]["access_token"], device.cookies["refresh_token"]) == 200
        return renewed
    monkeypatch.setattr(auth_api, "_rotate_refresh_token", log_out_before_the_answer)
    late = refresh(http, device.cookies["refresh_token"])
    monkeypatch.undo()
    assert late.status_code == 200
    assert refresh(http, late.cookies["refresh_token"]).status_code == 401
    assert http.get("/api/auth/me", headers={"Authorization": f"Bearer {late.json()['access_token']}"}).status_code == 401
def test_tokens_from_before_sessions_were_recorded_are_protected_from_the_first_renewal(http, sessions):
    earlier = TokenManager.create_refresh_token({"sub": "1"})
    renewed = refresh(http, earlier)
    assert renewed.status_code == 200
    age_revocation(sessions, earlier)
    assert refresh(http, earlier).status_code == 401
    assert refresh(http, renewed.cookies["refresh_token"]).status_code == 401
def test_two_tabs_refreshing_at_once_keep_the_session(http):
    first_token = login(http).cookies["refresh_token"]
    rotated = refresh(http, first_token)
    assert refresh(http, first_token).status_code == 401
    assert refresh(http, rotated.cookies["refresh_token"]).status_code == 200
@pytest.mark.parametrize("step", ["verify_refresh_token", "resolve_token_user", "create_token_pair", "revoke_token"])
def test_a_server_problem_during_a_refresh_does_not_end_the_session(http, monkeypatch, step):
    events = []
    monkeypatch.setattr(auth_api, "log_security_event", lambda event, **kwargs: events.append(event))
    refresh_token = login(http).cookies["refresh_token"]
    events.clear()
    def database_is_busy(*args):
        raise SQLAlchemyTimeoutError("connection pool is full")
    with monkeypatch.context() as broken:
        broken.setattr(auth_api, step, database_is_busy)
        response = refresh(http, refresh_token)
    assert (response.status_code, response.json()["detail"]) == (503, "伺服器暫時無法更新登入狀態，請稍後再試")
    assert "set-cookie" not in response.headers and "connection pool" not in response.text
    assert events == ["TOKEN_REFRESH_ERROR"]
    assert refresh(http, refresh_token).status_code == 200
def test_a_server_problem_while_ending_a_reused_session_is_not_a_rejected_token(http, monkeypatch):
    refresh_token = login(http).cookies["refresh_token"]
    assert refresh(http, refresh_token).status_code == 200
    def database_is_busy(*args):
        raise SQLAlchemyTimeoutError("connection pool is full")
    monkeypatch.setattr(auth_api, "end_reused_session", database_is_busy)
    assert refresh(http, refresh_token).status_code == 503
def test_refresh_tokens_that_are_not_valid_are_rejected(http, sessions):
    expired = TokenManager.create_refresh_token({"sub": "1"}, expires_delta=timedelta(seconds=-60))
    valid = login(http).cookies["refresh_token"]
    header, payload, signature = valid.split(".")
    for token in ("not-a-token", expired, f"{header}.{payload}.{signature[::-1]}", access_token(sessions, 1)):
        assert refresh(http, token).status_code == 401
    http.cookies.clear()
    assert http.post("/api/auth/refresh").status_code == 401
class WaitingSlots:
    def __init__(self):
        self.waiting = 0
        self.free = asyncio.Event()
    async def __aenter__(self):
        self.waiting += 1
        await self.free.wait()
    async def __aexit__(self, *exc):
        return None
@pytest.mark.anyio
async def test_requests_waiting_to_hash_a_password_hold_no_database_connection(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "ALLOW_REGISTRATION", True)
    engine = create_engine(f"sqlite:///{tmp_path / 'pool.db'}", connect_args={"check_same_thread": False}, poolclass=QueuePool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    with Session() as db:
        crud_user.create_user(db, "member", "member@example.com", OLD_PASSWORD)
    headers = {"Authorization": f"Bearer {access_token(Session, 1)}"}
    slots = WaitingSlots()
    monkeypatch.setattr(auth_api, "_password_hash_slots", slots)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=auth_app(Session)), base_url="http://test") as client:
        pending = [asyncio.create_task(request) for request in (
            client.post("/api/auth/register", json={"username": "newbie", "email": "newbie@example.com", "password": NEW_PASSWORD}),
            client.post("/api/auth/login", json={"username": "member", "password": OLD_PASSWORD}),
            client.post("/api/auth/change-password", headers=headers, json={
                "current_password": "wrong", "new_password": NEW_PASSWORD, "confirm_password": NEW_PASSWORD,
            }),
            client.put("/api/auth/me", headers=headers, json={"email": "renamed@example.com", "current_password": OLD_PASSWORD}),
        )]
        await until(lambda: slots.waiting == len(pending))
        held = engine.pool.checkedout()
        slots.free.set()
        responses = await asyncio.gather(*pending)
    engine.dispose()
    assert held == 0
    assert [response.status_code for response in responses] == [201, 200, 400, 200]
def test_new_accounts_and_email_changes_are_limited_per_source(http, monkeypatch):
    monkeypatch.setattr(settings, "ALLOW_REGISTRATION", True)
    monkeypatch.setattr(auth_api, "registrations", FailureTracker(2, 60, 60, 100))
    monkeypatch.setattr(auth_api, "email_changes", FailureTracker(2, 60, 60, 100))
    def register(client, name, password=NEW_PASSWORD):
        return client.post("/api/auth/register", json={"username": name, "email": f"{name}@example.com", "password": password})
    assert register(http, "weak", "password123").status_code == 400
    assert [register(http, name).status_code for name in ("first", "member", "third")] == [201, 400, 429]
    assert register(http, "third").headers["Retry-After"] == "60"
    assert register(TestClient(http.app, client=("192.0.2.9", 1)), "third").status_code == 201
    headers = bearer(login(http))
    def change(email):
        return http.put("/api/auth/me", headers=headers, json={"email": email, "current_password": OLD_PASSWORD})
    assert [change("member@example.com").status_code for _ in range(3)] == [200] * 3
    assert [change(email).status_code for email in ("root@example.com", "a@example.com", "b@example.com")] == [400, 200, 429]
def test_an_office_behind_one_address_can_register(http, monkeypatch):
    monkeypatch.setattr(settings, "ALLOW_REGISTRATION", True)
    monkeypatch.setattr(PasswordManager, "hash_password", staticmethod(lambda password: "x"))
    statuses = [
        http.post("/api/auth/register", json={"username": f"staff-{index}", "email": f"staff-{index}@example.com", "password": NEW_PASSWORD}).status_code
        for index in range(60)
    ]
    assert statuses == [201] * 60
def test_a_name_or_email_taken_at_the_same_moment_is_a_normal_error(http, sessions, monkeypatch):
    monkeypatch.setattr(settings, "ALLOW_REGISTRATION", True)
    headers = bearer(login(http))
    upgrade_schema(sessions.kw["bind"])
    for module in (crud_user, admin_api, auth_api):
        for check in ("is_username_taken", "is_email_taken"):
            monkeypatch.setattr(module, check, lambda *args, **kwargs: False, raising=False)
    twin = {"username": "ROOT", "email": "ROOT@example.com", "password": NEW_PASSWORD}
    either = "使用者名稱或電子郵件已被使用"
    for response, detail in (
        (http.post("/api/auth/register", json=twin), either),
        (http.post("/api/admin/users", json={**twin, "is_admin": False}), either),
        (http.put("/api/admin/users/1", json={"username": "ROOT"}), either),
        (http.put("/api/auth/me", headers=headers, json={"email": "ROOT@example.com", "current_password": OLD_PASSWORD}), "該電子郵件已被使用"),
    ):
        assert (response.status_code, response.json()["detail"]) == (400, detail)
    with sessions() as db:
        assert [(user.username, user.email) for user in db.query(User).order_by(User.id)] == [
            ("member", "member@example.com"), ("root", "root@example.com"),
        ]
def test_names_and_emails_that_differ_only_in_case_are_taken(http, sessions, monkeypatch):
    monkeypatch.setattr(settings, "ALLOW_REGISTRATION", True)
    for name, email, message in (("Member", "x@example.com", "使用者名稱已被使用"), ("other", "Member@example.com", "電子郵件已被使用")):
        response = http.post("/api/auth/register", json={"username": name, "email": email, "password": NEW_PASSWORD})
        assert (response.status_code, response.json()["detail"]) == (400, message)
        with sessions() as db, pytest.raises(ValueError, match=message):
            crud_user.create_account(db, name, email, NEW_PASSWORD, is_admin=False)
    headers = bearer(login(http))
    for email, status in (("Root@example.com", 400), ("Member@example.com", 200)):
        assert http.put("/api/auth/me", headers=headers, json={"email": email, "current_password": OLD_PASSWORD}).status_code == status
    for change, message in (({"username": "ROOT"}, "使用者名稱已存在"), ({"email": "Root@example.com"}, "電子郵件已存在")):
        response = http.put("/api/admin/users/1", json=change)
        assert (response.status_code, response.json()["detail"]) == (400, message)
    assert http.put("/api/admin/users/1", json={"username": "MEMBER"}).json()["user"]["username"] == "MEMBER"
def test_an_existing_case_conflict_does_not_block_other_changes(http, sessions):
    with sessions() as db:
        twin = crud_user.create_user(db, "Member", "Member@example.com", OLD_PASSWORD).id
    response = http.put(f"/api/admin/users/{twin}", json={"username": "Member", "email": "Member@example.com", "is_active": False})
    assert (response.status_code, response.json()["user"]["is_active"]) == (200, False)
def user_indexes(engine):
    with engine.connect() as conn:
        return set(conn.execute(text("SELECT name FROM sqlite_master WHERE type = 'index' AND name LIKE 'uq_users_%'")).scalars())
def test_startup_adds_case_insensitive_unique_indexes_unless_accounts_conflict(sessions, http, monkeypatch, caplog):
    engine = sessions.kw["bind"]
    with sessions() as db:
        twin = crud_user.create_user(db, "Member", "twin@example.com", OLD_PASSWORD).id
    with caplog.at_level(logging.WARNING, logger=database.__name__):
        upgrade_schema(engine)
    assert user_indexes(engine) == {"uq_users_email_lower"}
    [warning] = [record.getMessage() for record in caplog.records if record.name == database.__name__]
    assert "users.username" in warning and f"1, {twin}" in warning and "Member" not in warning
    with sessions() as db:
        db.get(User, twin).username = "renamed"
        db.commit()
    upgrade_schema(engine)
    upgrade_schema(engine)
    assert user_indexes(engine) == {"uq_users_username_lower", "uq_users_email_lower"}
    with sessions() as db, pytest.raises(IntegrityError):
        crud_user.create_user(db, "MEMBER", "another@example.com", OLD_PASSWORD)
    monkeypatch.setattr(settings, "ALLOW_REGISTRATION", True)
    monkeypatch.setattr(crud_user, "is_username_taken", lambda *args: False)
    response = http.post("/api/auth/register", json={"username": "MEMBER", "email": "another@example.com", "password": NEW_PASSWORD})
    assert (response.status_code, response.json()["detail"]) == (400, "使用者名稱或電子郵件已被使用")
def test_connections_from_an_older_version_keep_sending_the_reasoning_effort(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'older.db'}")
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE llm_connections DROP COLUMN omit_reasoning_effort"))
        conn.execute(text("INSERT INTO llm_connections (name, provider, api_base, models) VALUES ('舊連線', 'openai', 'https://api.example.com/v1', '[]')"))
    upgrade_schema(engine)
    upgrade_schema(engine)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT omit_reasoning_effort FROM llm_connections")).scalar_one() == 0
    engine.dispose()
def test_tools_without_an_approval_setting_get_the_default_on_every_start(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE custom_api_tools (id INTEGER PRIMARY KEY, method VARCHAR, headers TEXT, auth_config TEXT, requires_approval BOOLEAN)"))
        conn.execute(text("CREATE TABLE mcp_servers (id INTEGER PRIMARY KEY, env_vars TEXT, headers TEXT, oauth_config TEXT, oauth_tokens TEXT, requires_approval BOOLEAN)"))
        conn.execute(text("INSERT INTO custom_api_tools (id, method, requires_approval) VALUES (1, 'get', NULL), (2, 'POST', NULL), (3, NULL, NULL), (4, 'DELETE', 0)"))
        conn.execute(text("INSERT INTO mcp_servers (id, requires_approval) VALUES (1, NULL), (2, 0)"))
    upgrade_schema(engine)
    with engine.connect() as conn:
        tools = dict(conn.execute(text("SELECT id, requires_approval FROM custom_api_tools")).all())
        servers = dict(conn.execute(text("SELECT id, requires_approval FROM mcp_servers")).all())
    engine.dispose()
    assert (tools, servers) == ({1: 0, 2: 1, 3: 0, 4: 0}, {1: 1, 2: 0})
def test_personal_connections_of_missing_accounts_are_deleted_at_startup(tmp_path, caplog):
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    with Session() as db:
        crud_user.create_user(db, "member", "member@example.com", OLD_PASSWORD)
        for name, owner_id in (("own", 1), ("shared", None), ("left", 99)):
            db.add(LlmConnection(name=name, provider="ollama", api_base="http://127.0.0.1:9", models="[]", owner_id=owner_id))
        db.commit()
    with caplog.at_level(logging.WARNING, logger=database.__name__):
        upgrade_schema(engine)
        upgrade_schema(engine)
    with Session() as db:
        assert {name for name, in db.query(LlmConnection.name)} == {"own", "shared"}
    engine.dispose()
    assert [record.getMessage() for record in caplog.records if record.name == database.__name__] == ["已刪除 1 個個人模型連線：擁有者的帳號已不存在"]
def test_older_revocation_tables_get_the_new_column(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE revoked_tokens (token_hash VARCHAR(64) PRIMARY KEY, expires_at DATETIME NOT NULL)"))
    upgrade_schema(engine)
    assert "revoked_at" in {column["name"] for column in inspect(engine).get_columns("revoked_tokens")}
    engine.dispose()
@pytest.mark.parametrize("model", [Conversation, Message])
def test_ids_of_deleted_conversations_and_messages_are_not_reused(model):
    assert "AUTOINCREMENT" in str(CreateTable(model.__table__).compile(dialect=sqlite.dialect()))
def read_events(log_dir, filename):
    path = log_dir / filename
    return [json.loads(line.split("] ", 1)[1]) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
@pytest.fixture
def own_security_log(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "LOG_DIR", str(tmp_path))
    handlers = [SecurityLogHandler("security.log", admin_events=False), SecurityLogHandler("security-admin.log", admin_events=True)]
    monkeypatch.setattr(security_logging.security_logger, "handlers", handlers)
    yield tmp_path
    for handler in handlers:
        handler.close()
def test_user_events_cannot_rotate_administrator_events_away(own_security_log, monkeypatch):
    for handler in security_logging.security_file_handlers():
        handler.maxBytes, handler.backupCount = 2_000, 1
    log_security_event("ADMIN_CONVERSATION_READ", user_id=2, details={"conversation_id": 5})
    for index in range(50):
        log_security_event("LOGIN_FAILED", details={"username": f"user-{index}"})
    assert [entry["event_type"] for entry in read_events(own_security_log, "security-admin.log")] == ["ADMIN_CONVERSATION_READ"]
    assert (own_security_log / "security.log.1").exists()
    log_security_event("ADMIN_ACCESS_DENIED", user_id=1, severity="WARNING")
    assert read_events(own_security_log, "security.log")[-1]["event_type"] == "ADMIN_ACCESS_DENIED"
@pytest.mark.parametrize("event", ["TOOL_APPROVAL_SKIPPED", "TOOL_APPROVAL_RESOLVED"])
def test_repeated_tool_approvals_are_counted_instead_of_written(own_security_log, event):
    for index in range(1_000):
        log_security_event(event, user_id=7, details={"tool": "delete_conversation_file", "reason": "remembered"})
    log_security_event(event, user_id=8, details={"tool": "other", "reason": "remembered"})
    entries = read_events(own_security_log, "security.log")
    assert len(entries) < 15 and {entry["user_id"] for entry in entries} == {7, 8}
def test_many_approvals_of_one_tool_do_not_hide_another_tool(own_security_log):
    def resolved(tool, item, outcome="approved"):
        log_security_event("TOOL_APPROVAL_RESOLVED", user_id=7, details={"tool": tool, "item": item, "outcome": outcome})
    for index in range(30):
        resolved("delete_conversation_file", f"檔案 #{index}")
    resolved("api_issue_refund", "退款")
    resolved("delete_conversation_file", "檔案 #1", "refused")
    security_logging.flush_repeated_events()
    entries = [entry["details"] for entry in read_events(own_security_log, "security.log")]
    assert {"tool": "api_issue_refund", "item": "退款", "outcome": "approved"} in entries
    assert {"tool": "delete_conversation_file", "item": "檔案 #1", "outcome": "refused"} in entries
    [summary] = [details for details in entries if "repeated" in details and "ongoing" not in details]
    assert (summary["tool"], summary["outcome"], summary["repeated"]) == ("delete_conversation_file", "approved", 20)
def test_large_administrator_events_are_written_whole(own_security_log):
    details = {"tools": [f"generated_tool_name_{index:05}" for index in range(5_000)], "credentials_cleared": ["last"]}
    log_security_event("ADMIN_API_TOOLS_IMPORTED", user_id=1, details=details)
    [entry] = read_events(own_security_log, "security-admin.log")
    assert entry["details"]["tools"] == details["tools"] and len(entry["details"]) == 2
@pytest.mark.anyio
async def test_a_security_log_that_cannot_be_written_is_reported(own_security_log, caplog):
    import main
    assert await main.health_check() == {"status": "healthy", "security_log": "ok"}
    blocked = own_security_log / "security.log"
    blocked.mkdir()
    with caplog.at_level(logging.ERROR, logger=security_logging.__name__):
        log_security_event("LOGIN_FAILED", details={"username": "member", "password": "Secret123"})
    [record] = [record for record in caplog.records if record.name == security_logging.__name__]
    message = record.getMessage()
    assert "安全日誌寫入失敗" in message and "LOGIN_FAILED" in message and "Secret123" not in message
    assert security_log_is_failing()
    assert await main.health_check() == {"status": "healthy", "security_log": "failing"}
    blocked.rmdir()
    log_security_event("LOGIN_FAILED", details={"username": "member"})
    assert not security_log_is_failing()
    assert [entry["event_type"] for entry in read_events(own_security_log, "security.log")] == ["LOGIN_FAILED"]
@pytest.mark.anyio
async def test_counts_of_repeated_events_are_written_without_waiting_for_another_event(own_security_log, monkeypatch):
    async def nothing(*args):
        return None
    monkeypatch.setattr(lifespan_module, "REPEATED_EVENT_WINDOW_SECONDS", 0.01)
    monkeypatch.setattr(lifespan_module, "create_tables", nothing)
    monkeypatch.setattr(lifespan_module, "cleanup_staging_directories", lambda: None)
    monkeypatch.setattr(lifespan_module, "remove_unfinished_chunks", lambda db: None)
    monkeypatch.setattr(lifespan_module, "get_rag_system", lambda: SimpleNamespace(get_vector_store_info=lambda: {}))
    monkeypatch.setattr(lifespan_module, "index_unprocessed_documents", nothing)
    monkeypatch.setattr(lifespan_module, "watch_missing_uploads", nothing)
    async with lifespan_module.lifespan(FastAPI()):
        for _ in range(3):
            log_security_event("ADMIN_ACCESS_DENIED", user_id=1, severity="WARNING")
        await until(lambda: len(read_events(own_security_log, "security.log")) >= 2)
        entries = read_events(own_security_log, "security.log")
    assert "details" not in entries[0]
    assert sum(entry.get("details", {}).get("repeated", 1) for entry in entries) == 3