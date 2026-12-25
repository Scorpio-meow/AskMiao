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
from app.core.limits import LOGIN_ACCOUNT_TOTAL_MULTIPLIER, MAX_CONCURRENT_PASSWORD_HASHES
from app.core.login_throttle import FailureTracker, LoginThrottle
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
    for _ in range(2):
        assert not throttle.record_failure("alice", "10.0.0.9")
    assert throttle.retry_after("alice", "10.0.0.9") == 0
    assert throttle.record_failure("alice", "10.0.0.9")
    assert throttle.retry_after("alice", "10.0.0.9") == 300
    clock.now += 299.5
    assert throttle.retry_after("alice", "10.0.0.9") == 1
    clock.now += 1
    assert throttle.retry_after("alice", "10.0.0.9") == 0
    assert throttle.retry_after("bob", "10.0.0.9") == 0
def test_failures_from_one_address_do_not_lock_the_account_for_other_addresses():
    throttle = make_throttle(FakeClock())
    for _ in range(3):
        throttle.record_failure(7, "10.0.0.1")
    assert throttle.retry_after(7, "10.0.0.1") == 300
    assert throttle.retry_after(7, "10.0.0.2") == 0
def test_failures_from_many_addresses_reach_the_total_of_the_account():
    throttle = make_throttle(FakeClock())
    total = 3 * LOGIN_ACCOUNT_TOTAL_MULTIPLIER
    for attempt in range(total - 1):
        assert not throttle.record_failure(7, f"10.0.0.{attempt}")
    throttle.record_success(7, "10.0.0.0")
    assert throttle.retry_after(7, "192.0.2.1") == 0
    assert throttle.record_failure(7, "10.0.1.1")
    assert throttle.retry_after(7, "192.0.2.1") == 300
    assert throttle.retry_after(8, "192.0.2.1") == 0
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
    throttle.record_success("alice", "203.0.113.5")
    throttle.record_failure("bob", "203.0.113.5")
    assert throttle.record_failure("carol", "203.0.113.5")
    assert throttle.retry_after("dave", "203.0.113.5") == 300
    assert throttle.retry_after("dave", "203.0.113.6") == 0
    assert throttle.retry_after("dave", None) == 0
def test_a_full_table_keeps_live_records_and_reuses_expired_ones(monkeypatch):
    monkeypatch.setattr(throttle_module, "MAX_TRACKED_LOGIN_ACCOUNTS", 3)
    clock = FakeClock()
    throttle = make_throttle(clock, per_account=2, per_address=100)
    for _ in range(2):
        throttle.record_failure("locked", "10.0.0.1")
    throttle.record_failure("counted", "10.0.0.1")
    for index in range(10):
        throttle.record_failure(f"other-{index}", "10.0.0.2")
        throttle.record_failure(100 + index, "10.0.0.2")
    assert len(throttle._unknown.pairs._records) == len(throttle._known.pairs._records) == 3
    assert throttle.retry_after("locked", "10.0.0.1") == 300
    assert throttle.record_failure("counted", "10.0.0.1")
    clock.now += 301
    throttle.record_failure("newcomer", "10.0.0.2")
    assert set(throttle._unknown.pairs._records) == {("newcomer", "10.0.0.2")}
def test_the_total_of_an_existing_account_is_counted_when_other_records_are_full(monkeypatch):
    monkeypatch.setattr(throttle_module, "MAX_TRACKED_LOGIN_ACCOUNTS", 3)
    throttle = make_throttle(FakeClock(), per_address=100)
    for account in range(100, 110):
        throttle.record_failure(account, "10.0.0.2")
    total = 3 * LOGIN_ACCOUNT_TOTAL_MULTIPLIER
    assert [throttle.record_failure(7, f"10.0.1.{attempt}") for attempt in range(total)] == [False] * (total - 1) + [True]
    assert throttle.retry_after(7, "192.0.2.1") == 300
def test_a_late_failure_does_not_shorten_how_long_a_lock_is_kept():
    tracker = FailureTracker(max_failures=2, window_seconds=60, lockout_seconds=300, max_keys=1)
    assert [tracker.record_failure("locked", now) for now in (0, 1, 2)] == [False, True, False]
    assert not tracker.record_failure("newcomer", 63)
    assert tracker.retry_after("locked", 63) == 238
@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'login.db'}", connect_args={"check_same_thread": False})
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
def test_user_name_and_email_share_one_failure_count(client):
    http, _ = client
    for name in ("member", "member@example.com", "member"):
        assert http.post("/api/auth/login", json={"username": name, "password": "wrong"}).status_code == 401
    for name in ("member", "member@example.com"):
        assert http.post("/api/auth/login", json={"username": name, "password": "Secret123"}).status_code == 429
    elsewhere = TestClient(http.app, client=("192.0.2.7", 1234))
    assert elsewhere.post("/api/auth/login", json={"username": "member", "password": "Secret123"}).status_code == 200
@pytest.mark.parametrize("respell", [str.upper, str.title, " {}".format, "{} ".format])
@pytest.mark.parametrize("domain", ["", "@example.com"])
def test_other_spellings_of_a_name_do_not_show_whether_it_exists(client, domain, respell):
    http, _ = client
    def answers(name):
        address = TestClient(http.app, client=(f"{name}.example", 1))
        return [
            address.post("/api/auth/login", json={"username": typed, "password": "wrong"}).status_code
            for typed in [name + domain] * 4 + [respell(name + domain)]
        ]
    assert answers("member") == answers("nobody") == [401, 401, 401, 429, 401]
def test_login_does_not_wait_for_the_database_on_the_event_loop(client, monkeypatch):
    http, _ = client
    find = auth_api.find_login_account
    def find_outside_the_event_loop(*args):
        with pytest.raises(RuntimeError):
            asyncio.get_running_loop()
        return find(*args)
    monkeypatch.setattr(auth_api, "find_login_account", find_outside_the_event_loop)
    assert http.post("/api/auth/login", json={"username": "member", "password": "Secret123"}).status_code == 200
def test_logging_in_to_another_account_does_not_clear_the_count(client):
    http, _ = client
    with next(iter(http.app.dependency_overrides[get_db]())) as session:
        crud_user.create_user(session, "Member", "Member@example.com", "Secret456")
    for _ in range(2):
        assert http.post("/api/auth/login", json={"username": "member", "password": "wrong"}).status_code == 401
    assert http.post("/api/auth/login", json={"username": "Member", "password": "Secret456"}).status_code == 200
    assert http.post("/api/auth/login", json={"username": "member", "password": "wrong"}).status_code == 401
    assert http.post("/api/auth/login", json={"username": "member", "password": "Secret123"}).status_code == 429
def test_wrong_current_passwords_are_limited_like_logins(client):
    http, clock = client
    login = http.post("/api/auth/login", json={"username": "member", "password": "Secret123"})
    headers = {"Authorization": f"Bearer {login.json()['tokens']['access_token']}"}
    def change(current):
        return http.post("/api/auth/change-password", headers=headers, json={
            "current_password": current, "new_password": "Kumquat-Lantern-8", "confirm_password": "Kumquat-Lantern-8",
        })
    assert [change("wrong").status_code for _ in range(3)] == [400] * 3
    limited = change("Secret123")
    assert (limited.status_code, limited.headers["Retry-After"]) == (429, "300")
    assert limited.json()["detail"] == "密碼錯誤次數過多，請稍後再試"
    clock.now += 300
    assert change("Secret123").status_code == 200
def test_wrong_passwords_for_a_new_email_are_limited_like_logins(client):
    http, clock = client
    login = http.post("/api/auth/login", json={"username": "member", "password": "Secret123"})
    headers = {"Authorization": f"Bearer {login.json()['tokens']['access_token']}"}
    def change(**password):
        return http.put("/api/auth/me", headers=headers, json={"email": "renamed@example.com", **password})
    missing = change()
    assert (missing.status_code, missing.json()["detail"]) == (400, "請輸入目前的密碼")
    wrong = [change(current_password="wrong") for _ in range(3)]
    assert [(answer.status_code, answer.json()["detail"]) for answer in wrong] == [(400, "目前的密碼錯誤")] * 3
    assert change(current_password="Secret123").status_code == 429
    assert http.get("/api/auth/me", headers=headers).json()["email"] == "member@example.com"
    clock.now += 300
    changed = change(current_password="Secret123")
    assert (changed.status_code, changed.json()["email"], changed.json()["verification_sent"]) == (200, "renamed@example.com", False)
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
        "current_password": "Secret123",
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