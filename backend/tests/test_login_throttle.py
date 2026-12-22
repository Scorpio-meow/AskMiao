import asyncio
import time
from datetime import datetime
import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.api import auth as auth_api
from app.core import login_throttle as throttle_module
from app.core.limits import MAX_CONCURRENT_PASSWORD_HASHES
from app.core.login_throttle import LoginThrottle
from app.crud import crud_user
from app.models.database import Base, get_db
class FakeClock:
    def __init__(self):
        self.now = 1000.0
    def __call__(self):
        return self.now
def make_throttle(clock, *, per_account=3, per_address=5, window=60, lockout=300):
    return LoginThrottle(
        max_failures_per_account=per_account,
        max_failures_per_address=per_address,
        window_seconds=window,
        lockout_seconds=lockout,
        clock=clock,
    )
def test_account_is_locked_after_threshold_and_unlocks_after_lockout():
    clock = FakeClock()
    throttle = make_throttle(clock)
    for attempt in range(2):
        assert not throttle.record_failure("Alice", f"10.0.0.{attempt}")
    assert throttle.retry_after("alice", "10.0.0.9") == 0
    assert throttle.record_failure(" ALICE ", "10.0.0.3")
    assert throttle.retry_after("alice", "10.0.0.9") == 300
    clock.now += 299.5
    assert throttle.retry_after("alice", "10.0.0.9") == 1
    clock.now += 1
    assert throttle.retry_after("alice", "10.0.0.9") == 0
    assert throttle.retry_after("bob", "10.0.0.9") == 0
def test_failures_outside_the_window_are_forgotten():
    clock = FakeClock()
    throttle = make_throttle(clock)
    throttle.record_failure("alice", "10.0.0.1")
    throttle.record_failure("alice", "10.0.0.1")
    clock.now += 61
    assert not throttle.record_failure("alice", "10.0.0.1")
    assert throttle.retry_after("alice", "10.0.0.1") == 0
def test_address_is_locked_across_accounts_and_success_only_clears_the_account():
    clock = FakeClock()
    throttle = make_throttle(clock, per_account=10, per_address=3)
    throttle.record_failure("alice", "203.0.113.5")
    throttle.record_success("alice")
    throttle.record_failure("bob", "203.0.113.5")
    assert throttle.record_failure("carol", "203.0.113.5")
    assert throttle.retry_after("dave", "203.0.113.5") == 300
    assert throttle.retry_after("dave", "203.0.113.6") == 0
    assert throttle.retry_after("dave", None) == 0
def test_tracked_keys_are_bounded(monkeypatch):
    monkeypatch.setattr(throttle_module, "MAX_TRACKED_LOGIN_ACCOUNTS", 3)
    clock = FakeClock()
    throttle = make_throttle(clock, per_account=2)
    throttle.record_failure("victim", None)
    for index in range(3):
        throttle.record_failure(f"other-{index}", None)
    assert len(throttle._accounts._records) == 3
    assert "victim" not in throttle._accounts._records
@pytest.fixture
def client(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    with Session() as session:
        crud_user.create_user(session, "member", "member@example.com", "Secret123")
    def override_db():
        session = Session()
        try:
            yield session
        finally:
            session.close()
    clock = FakeClock()
    monkeypatch.setattr(auth_api, "login_throttle", make_throttle(clock))
    app = FastAPI()
    app.include_router(auth_api.router)
    app.dependency_overrides[get_db] = override_db
    yield TestClient(app), clock
    engine.dispose()
def test_login_route_returns_429_while_locked_even_with_the_right_password(client):
    http, clock = client
    for _ in range(3):
        assert http.post("/api/auth/login", json={"username": "member", "password": "wrong"}).status_code == 401
    locked = http.post("/api/auth/login", json={"username": "member", "password": "Secret123"})
    assert locked.status_code == 429
    assert locked.headers["Retry-After"] == "300"
    clock.now += 300
    assert http.post("/api/auth/login", json={"username": "member", "password": "Secret123"}).status_code == 200
def test_successful_login_resets_the_account_counter(client):
    http, _ = client
    for _ in range(2):
        http.post("/api/auth/login", json={"username": "member", "password": "wrong"})
    assert http.post("/api/auth/login", json={"username": "member", "password": "Secret123"}).status_code == 200
    for _ in range(2):
        assert http.post("/api/auth/login", json={"username": "member", "password": "wrong"}).status_code == 401
    assert http.post("/api/auth/login", json={"username": "member", "password": "Secret123"}).status_code == 200
def test_password_change_clears_the_refresh_cookie_and_ends_the_session(client, monkeypatch):
    http, _ = client
    login = http.post("/api/auth/login", json={"username": "member", "password": "Secret123"})
    access = login.json()["tokens"]["access_token"]
    headers = {"Authorization": f"Bearer {access}"}
    later = datetime.utcnow().replace(microsecond=0)
    monkeypatch.setattr(crud_user, "datetime", type("Later", (datetime,), {
        "utcnow": classmethod(lambda cls: later.replace(year=later.year + 1)),
    }))
    changed = http.post("/api/auth/change-password", headers=headers, json={
        "current_password": "Secret123",
        "new_password": "Changed456",
        "confirm_password": "Changed456",
    })
    assert changed.status_code == 200
    assert 'refresh_token=""' in changed.headers["set-cookie"]
    assert http.get("/api/auth/me", headers=headers).status_code == 401
def test_profile_update_changes_the_email_but_never_the_password(client):
    http, _ = client
    login = http.post("/api/auth/login", json={"username": "member", "password": "Secret123"})
    headers = {"Authorization": f"Bearer {login.json()['tokens']['access_token']}"}
    updated = http.put("/api/auth/me", headers=headers, json={
        "email": "renamed@example.com",
        "current_password": "wrong",
        "new_password": "Changed456",
    })
    assert updated.status_code == 200
    assert http.get("/api/auth/me", headers=headers).json()["email"] == "renamed@example.com"
    assert http.post("/api/auth/login", json={"username": "member", "password": "Secret123"}).status_code == 200
def test_refresh_token_can_be_used_only_once(client):
    http, _ = client
    login = http.post("/api/auth/login", json={"username": "member", "password": "Secret123"})
    cookie = {"Cookie": f"refresh_token={login.cookies['refresh_token']}"}
    assert http.post("/api/auth/refresh", headers=cookie).status_code == 200
    assert http.post("/api/auth/refresh", headers=cookie).status_code == 401
def test_logout_with_an_expired_access_token_revokes_the_refresh_cookie(client):
    from datetime import timedelta
    from app.core.jwt_auth import TokenManager
    http, _ = client
    login = http.post("/api/auth/login", json={"username": "member", "password": "Secret123"})
    refresh_cookie = {"Cookie": f"refresh_token={login.cookies['refresh_token']}"}
    user_id = login.json()["user"]["id"]
    expired = TokenManager.create_access_token({"sub": str(user_id)}, expires_delta=timedelta(seconds=-60))
    assert http.post("/api/auth/logout").status_code in (401, 403)
    response = http.post("/api/auth/logout", headers={"Authorization": f"Bearer {expired}", **refresh_cookie})
    assert response.status_code == 200
    assert 'refresh_token=""' in response.headers["set-cookie"]
    assert http.post("/api/auth/refresh", headers=refresh_cookie).status_code == 401
def test_only_a_logout_that_ends_a_session_is_recorded(client, monkeypatch):
    logged = []
    monkeypatch.setattr(auth_api, "log_security_event", lambda event, **kwargs: logged.append((event, kwargs.get("user_id"))))
    http, _ = client
    login = http.post("/api/auth/login", json={"username": "member", "password": "Secret123"}).json()
    headers = {"Authorization": f"Bearer {login['tokens']['access_token']}"}
    logged.clear()
    for _ in range(3):
        assert http.post("/api/auth/logout", headers=headers).status_code == 200
    assert logged == [("USER_LOGOUT", login["user"]["id"])]
def test_failed_logins_record_only_names_of_existing_accounts(client, monkeypatch):
    logged = []
    monkeypatch.setattr(auth_api, "log_security_event", lambda event, **kwargs: logged.append((event, kwargs.get("details"))))
    http, _ = client
    for name in ("member@example.com", "my-secret-password"):
        http.post("/api/auth/login", json={"username": name, "password": "wrong"})
    assert [(d["username"], d["known_account"]) for _, d in logged] == [("member", True), (None, False)]
    assert "my-secret-password" not in str(logged)
@pytest.mark.asyncio
async def test_concurrent_wrong_passwords_stop_at_the_lockout(client, monkeypatch):
    http, _ = client
    def slow_wrong_password(db, username, password):
        time.sleep(0.02)
        return None
    monkeypatch.setattr(auth_api, "authenticate_user", slow_wrong_password)
    monkeypatch.setattr(auth_api, "_password_hash_slots", asyncio.Semaphore(MAX_CONCURRENT_PASSWORD_HASHES))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=http.app), base_url="http://test") as concurrent:
        responses = await asyncio.gather(*(
            concurrent.post("/api/auth/login", json={"username": "member", "password": f"wrong-{index}"})
            for index in range(30)
        ))
    checked = sum(response.status_code == 401 for response in responses)
    assert checked <= 3 + MAX_CONCURRENT_PASSWORD_HASHES
    assert sum(response.status_code == 429 for response in responses) == 30 - checked
def test_missing_and_inactive_accounts_still_verify_a_password(client, monkeypatch):
    calls = []
    original = crud_user.PasswordManager.verify_password
    monkeypatch.setattr(crud_user.PasswordManager, "verify_password", staticmethod(
        lambda plain, hashed: calls.append(hashed) or original(plain, hashed)
    ))
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as session:
        inactive = crud_user.create_user(session, "former", "former@example.com", "Secret123")
        inactive.is_active = False
        session.commit()
        assert crud_user.authenticate_user(session, "nobody", "Secret123") is None
        assert crud_user.authenticate_user(session, "former", "Secret123") is None
    assert len(calls) == 2
    engine.dispose()