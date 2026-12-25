import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.api import auth as auth_api
from app.core.config import settings
from app.core.jwt_auth import validate_password_strength
from app.models import User
from app.models.database import Base, get_db
from scripts.create_user import create_account
NEW_USER = {"username": "newbie", "email": "newbie@example.com", "password": "Kumquat-Lantern-8"}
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
    app.include_router(auth_api.router)
    app.dependency_overrides[get_db] = override_db
    return TestClient(app)
def test_registration_is_rejected_when_closed(client, session_factory, monkeypatch):
    monkeypatch.setattr(settings, "ALLOW_REGISTRATION", False)
    assert client.get("/api/auth/registration").json() == {"enabled": False, "email_verification": False}
    response = client.post("/api/auth/register", json=NEW_USER)
    assert response.status_code == 403
    with session_factory() as session:
        assert session.query(User).count() == 0
def test_registration_works_when_open(client, monkeypatch):
    monkeypatch.setattr(settings, "ALLOW_REGISTRATION", True)
    assert client.get("/api/auth/registration").json() == {"enabled": True, "email_verification": False}
    response = client.post("/api/auth/register", json=NEW_USER)
    assert response.status_code == 201
    assert response.json()["user"]["is_admin"] is False
@pytest.mark.parametrize("username", ["аdmin", "ａdmin", "alice\n"])
def test_registration_rejects_lookalike_and_trailing_newline_usernames(client, session_factory, monkeypatch, username):
    monkeypatch.setattr(settings, "ALLOW_REGISTRATION", True)
    response = client.post("/api/auth/register", json={**NEW_USER, "username": username})
    assert response.status_code == 422
    assert "使用者名稱只能包含" in response.text
    with session_factory() as session:
        assert session.query(User).count() == 0
        with pytest.raises(ValueError, match="使用者名稱只能包含"):
            create_account(session, username, NEW_USER["email"], NEW_USER["password"], is_admin=False)
def test_registration_accepts_chinese_usernames(client, monkeypatch):
    monkeypatch.setattr(settings, "ALLOW_REGISTRATION", True)
    response = client.post("/api/auth/register", json={**NEW_USER, "username": "王小明_01"})
    assert response.status_code == 201
def test_create_account_script_applies_registration_rules(session_factory):
    with session_factory() as session:
        admin = create_account(session, "root", "root@example.com", "Kumquat-Lantern-8", is_admin=True)
        assert admin.is_admin is True and admin.role == "admin"
        assert admin.tokens_valid_after == admin.created_at
        member = create_account(session, "member", "member@example.com", "Kumquat-Lantern-8", is_admin=False)
        assert member.is_admin is False and member.role == "user"
        for username, email, password, message in (
            ("root", "other@example.com", "Kumquat-Lantern-8", "使用者名稱"),
            ("other", "root@example.com", "Kumquat-Lantern-8", "電子郵件"),
            ("weak", "weak@example.com", "Password123", "太常見"),
            ("bad name", "bad@example.com", "Kumquat-Lantern-8", "使用者名稱"),
            ("short-pw", "short@example.com", "Ab1", "8"),
        ):
            with pytest.raises(ValueError, match=message):
                create_account(session, username, email, password, is_admin=False)
def test_passwords_need_no_character_classes_but_cannot_be_common():
    assert validate_password_strength("kumquat lantern river") == (True, "")
    for common in ("Password123", "PASSWORD123", " password123 "):
        assert validate_password_strength(common) == (False, "這個密碼太常見，容易被猜中，請換一個")
    for too_short in ("short", " " * 8, "qwerty  ", " 1234567"):
        assert validate_password_strength(too_short) == (False, "密碼長度至少需要 8 個字元，前後的空白不算")
    assert validate_password_strength("  kumquat lantern  ") == (True, "")