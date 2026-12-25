import json
import logging
import queue
import re
import smtplib
import socketserver
import ssl
import threading
from collections import Counter
from datetime import datetime, timedelta
from email import message_from_bytes, policy
import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from app.api import admin as admin_api
from app.api import auth as auth_api
from app.core import email_links, security_logging
from app.core.config import Settings, settings
from app.core.email_links import EmailChange, InvalidEmailLink, read_email_change, read_registration, sign_email_change, sign_registration
from app.core.jwt_auth import ALGORITHM, RSA_PRIVATE_KEY, create_token_pair, get_current_admin_user, token_subject
from app.core.limits import (
    MAX_EMAIL_LINK_TOKEN_CHARS, MAX_EMAILS_PER_RECIPIENT, MAX_REGISTRATION_ATTEMPTS_PER_EMAIL, MAX_USERNAME_CHARS_IN_LETTERS
)
from app.core.login_throttle import FailureTracker
from app.crud import crud_user
from app.models import User, database
from app.models.database import Base, get_db, upgrade_schema
from app.services import mailer
from scripts import send_test_email
PASSWORD = "Kumquat-Lantern-8"
NEW_PASSWORD = "Juniper-Compass-6"
SITE = "https://askmiao.example.com"
SMTP = {
    "EMAIL_ENABLED": True, "PUBLIC_URL": SITE, "SMTP_HOST": "smtp.example.com", "SMTP_PORT": 587, "SMTP_SECURITY": "starttls",
    "SMTP_USERNAME": "mailer", "SMTP_PASSWORD": "smtp-secret", "EMAIL_FROM": "askmiao@example.com",
}
class FakeSmtpSession(socketserver.StreamRequestHandler):
    def reply(self, line):
        self.wfile.write(line.encode() + b"\r\n")
    def handle(self):
        self.reply("220 test")
        for line in self.rfile:
            command = line.decode("utf-8").strip().upper()
            if command.startswith("RCPT"):
                self.server.recipients += re.findall(r"<(.+)>", line.decode("utf-8"))
                self.reply(self.server.refusal or "250 ok")
            elif command == "DATA":
                self.reply("354 go ahead")
                content = b"".join(iter(self.rfile.readline, b".\r\n"))
                self.server.messages.append(message_from_bytes(content, policy=policy.default))
                self.reply("250 ok")
            elif command == "QUIT":
                self.reply("221 bye")
                return
            else:
                self.reply("250 ok")
class FakeSmtpServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    def __init__(self):
        super().__init__(("127.0.0.1", 0), FakeSmtpSession)
        self.messages = []
        self.recipients = []
        self.refusal = None
    def sent(self):
        mailer._waiting.join()
        messages, self.messages = self.messages, []
        return [(message["To"], message.get_content()) for message in messages]
@pytest.fixture
def smtp(monkeypatch):
    with FakeSmtpServer() as server:
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        for name, value in {**SMTP, "SMTP_HOST": "127.0.0.1", "SMTP_PORT": server.server_address[1], "SMTP_SECURITY": "none",
                            "SMTP_USERNAME": None, "SMTP_PASSWORD": None, "ALLOW_REGISTRATION": True}.items():
            monkeypatch.setattr(settings, name, value)
        yield server
        mailer._waiting.join()
        server.shutdown()
@pytest.fixture
def sessions(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'email.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    monkeypatch.setattr(database, "SessionLocal", Session)
    with Session() as db:
        crud_user.create_user(db, "member", "member@example.com", PASSWORD)
        crud_user.create_user(db, "root", "root@example.com", PASSWORD, role="admin", is_admin=True)
    yield Session
    engine.dispose()
@pytest.fixture
def http(sessions):
    def override_db():
        with sessions() as db:
            yield db
    app = FastAPI()
    app.include_router(auth_api.router)
    app.include_router(admin_api.router, prefix="/api/admin")
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_admin_user] = lambda: {"user_id": 2, "username": "root", "is_admin": True}
    return TestClient(app)
def headers_for(Session, user_id):
    with Session() as db:
        return {"Authorization": f"Bearer {create_token_pair(token_subject(db.get(User, user_id)))['access_token']}"}
def stored(Session, user_id=1):
    with Session() as db:
        user = db.get(User, user_id)
        return user.email, user.email_verified_at is not None
def change_for(Session, email, user_id=1):
    with Session() as db:
        return EmailChange.for_account(db.get(User, user_id), email)
def ask_to_register(http, email):
    return http.post("/api/auth/register/email", json={"email": email})
def complete(http, token, username="newbie", password=NEW_PASSWORD):
    return http.post("/api/auth/register/complete", json={"token": token, "username": username, "password": password})
def ask_to_change(http, headers, email, password=PASSWORD):
    return http.put("/api/auth/me", headers=headers, json={"email": email, "current_password": password})
def confirm(http, headers, token):
    return http.post("/api/auth/me/email/confirm", headers=headers, json={"token": token})
def answer(response):
    return response.status_code, response.json().get("detail")
def link_token(letter, page):
    [token] = re.findall(rf"^{re.escape(SITE)}/{page}#token=(\S+)$", letter, re.MULTILINE)
    return token
INVALID_LINK = (400, "連結無效或已過期，請重新申請")
def test_email_settings_are_required_only_when_email_is_enabled(monkeypatch):
    assert Settings(**SMTP).PUBLIC_URL == SITE
    assert Settings(**{**SMTP, "PUBLIC_URL": f"{SITE}/miao/"}).PUBLIC_URL == f"{SITE}/miao"
    assert Settings(**{**SMTP, "SMTP_USERNAME": "", "SMTP_PASSWORD": " ", "SMTP_SECURITY": "none"}).SMTP_PASSWORD is None
    for name in ("PUBLIC_URL", "SMTP_HOST", "SMTP_PORT", "SMTP_SECURITY", "EMAIL_FROM"):
        for blank in (None, "", " "):
            with pytest.raises(ValidationError, match=f"EMAIL_ENABLED=true 時必須設定 {name}"):
                Settings(**{**SMTP, name: blank})
    blank = {name: "" for name in SMTP if name != "EMAIL_ENABLED"}
    assert Settings(EMAIL_ENABLED=False, **blank).SMTP_PORT is None
    monkeypatch.delenv("EMAIL_ENABLED", raising=False)
    with pytest.raises(ValidationError, match="EMAIL_ENABLED"):
        Settings(_env_file=None)
@pytest.mark.parametrize("change, message", [
    ({"SMTP_USERNAME": None}, "要一起設定"),
    ({"SMTP_PASSWORD": None}, "要一起設定"),
    ({"SMTP_SECURITY": "none"}, "SMTP_SECURITY=none"),
    ({"SMTP_SECURITY": "ssl"}, "SMTP_SECURITY"),
    ({"SMTP_PORT": 0}, "SMTP_PORT"),
    ({"EMAIL_FROM": "askmiao"}, "EMAIL_FROM"),
    *(({"PUBLIC_URL": url}, "PUBLIC_URL") for url in (
        "askmiao.example.com", "ftp://askmiao.example.com", "https://", "https://a:b@askmiao.example.com", f"{SITE}/?a=1", f"{SITE}/#a", f"{SITE}/a b",
        f"{SITE}:80a", f"{SITE}:99999", f"{SITE}:0", f"{SITE},https://other.example.com",
    )),
])
def test_unusable_email_settings_are_rejected_without_showing_the_password(change, message):
    with pytest.raises(ValidationError, match=message) as error:
        Settings(**{**SMTP, **change})
    assert "smtp-secret" not in str(error.value)
def test_registration_answers_are_the_same_for_known_and_unknown_addresses(http, smtp):
    assert http.get("/api/auth/registration").json() == {"enabled": True, "email_verification": True}
    known, unknown = ask_to_register(http, "MEMBER@example.com"), ask_to_register(http, "newbie@example.com")
    assert (known.status_code, known.content) == (unknown.status_code, unknown.content) == (202, unknown.content)
    letters = dict(smtp.sent())
    assert "帳號「member」" in letters["MEMBER@example.com"] and "#token=" not in letters["MEMBER@example.com"]
    assert read_registration(link_token(letters["newbie@example.com"], "register")) == "newbie@example.com"
def test_a_letter_has_the_headers_of_an_automatic_message(http, smtp):
    ask_to_register(http, "newbie@example.com")
    mailer._waiting.join()
    [message] = smtp.messages
    assert (message["From"], message["Auto-Submitted"]) == ("askmiao@example.com", "auto-generated")
    assert message["Subject"] == "AskMiao：驗證電子郵件，完成註冊" and message["Message-ID"].endswith("@example.com>") and message["Date"]
    assert message.get_content_type() == "text/plain"
def test_registration_needs_a_verified_address(http, sessions, smtp, monkeypatch):
    direct = http.post("/api/auth/register", json={"username": "newbie", "email": "newbie@example.com", "password": NEW_PASSWORD})
    assert answer(direct) == (400, "請先驗證電子郵件，再建立帳號")
    ask_to_register(http, "newbie@example.com")
    [(_, letter)] = smtp.sent()
    token = link_token(letter, "register")
    assert answer(complete(http, token, username="member")) == (400, "使用者名稱已被使用")
    created = complete(http, token)
    assert (created.status_code, created.json()["user"]["email"], created.json()["user"]["email_verified"]) == (201, "newbie@example.com", True)
    assert created.cookies["refresh_token"] and stored(sessions, 3) == ("newbie@example.com", True)
    assert answer(complete(http, token, username="second")) == (400, "電子郵件已被使用")
    monkeypatch.setattr(settings, "ALLOW_REGISTRATION", False)
    closed = (403, "目前不開放註冊，請聯絡管理員建立帳號")
    assert answer(ask_to_register(http, "other@example.com")) == answer(complete(http, sign_registration("other@example.com"))) == closed
    assert smtp.sent() == []
def test_requests_for_registration_letters_are_limited_per_source(http, smtp, monkeypatch):
    monkeypatch.setattr(auth_api, "registrations", FailureTracker(2, 60, 60, 100))
    assert [ask_to_register(http, f"new{index}@example.com").status_code for index in range(3)] == [202, 202, 429]
def test_one_link_cannot_try_many_names(http, smtp, monkeypatch):
    monkeypatch.setattr(auth_api, "create_account", lambda *args: (_ for _ in ()).throw(ValueError("使用者名稱已被使用")))
    statuses = [complete(http, sign_registration(email), f"name-{index}").status_code for index, email in enumerate(
        ["newbie@example.com", "NEWBIE@example.com"] * (MAX_REGISTRATION_ATTEMPTS_PER_EMAIL // 2 + 1)
    )]
    assert statuses == [400] * MAX_REGISTRATION_ATTEMPTS_PER_EMAIL + [429] * 2
    assert complete(http, sign_registration("other@example.com")).status_code == 400
def test_one_source_cannot_try_many_names_with_many_links(http, smtp, monkeypatch):
    monkeypatch.setattr(auth_api, "registrations", FailureTracker(2, 60, 60, 100))
    emails = [f"new{index}@example.com" for index in range(3)]
    assert [ask_to_register(http, email).status_code for email in emails[:2]] == [202] * 2
    monkeypatch.setattr(auth_api, "create_account", lambda *args: (_ for _ in ()).throw(ValueError("使用者名稱已被使用")))
    assert [complete(http, sign_registration(email)).status_code for email in emails] == [400, 400, 429]
def test_each_address_gets_a_limited_number_of_letters(http, smtp, monkeypatch):
    for email in ["Member@example.com", "member@example.com"] * MAX_EMAILS_PER_RECIPIENT:
        assert ask_to_register(http, email).status_code == 202
    assert len(smtp.sent()) == MAX_EMAILS_PER_RECIPIENT
    monkeypatch.setattr(mailer, "email_recipients", FailureTracker(5, 60, 60, 1))
    for email in ("first@example.com", "second@example.com", "first@example.com"):
        assert ask_to_register(http, email).status_code == 202
    assert [recipient for recipient, _ in smtp.sent()] == ["first@example.com"] * 2
def test_requests_by_others_do_not_use_up_the_letters_of_an_address(http, sessions, smtp):
    member, root = headers_for(sessions, 1), headers_for(sessions, 2)
    for _ in range(MAX_EMAILS_PER_RECIPIENT + 1):
        ask_to_change(http, member, "owner@example.com")
        ask_to_change(http, root, "member@example.com")
        ask_to_register(http, "member@example.com")
    assert Counter(recipient for recipient, _ in smtp.sent()) == {
        "owner@example.com": MAX_EMAILS_PER_RECIPIENT, "member@example.com": 2 * MAX_EMAILS_PER_RECIPIENT,
    }
    ask_to_register(http, "owner@example.com")
    ask_to_change(http, member, "member@example.com")
    letters = dict(smtp.sent())
    assert complete(http, link_token(letters["owner@example.com"], "register")).status_code == 201
    assert confirm(http, member, link_token(letters["member@example.com"], "verify-email")).status_code == 200
def test_an_encoded_address_is_refused_and_never_decoded(http, sessions, smtp):
    email = "=?utf-8?q?member?=@example.com"
    assert ask_to_register(http, email).status_code == ask_to_change(http, headers_for(sessions, 1), email).status_code == 422
    assert http.put("/api/admin/users/1", json={"email": email}).status_code == 422
    created = http.post("/api/admin/users", json={"username": "colleague", "email": email, "password": PASSWORD, "is_admin": False})
    assert answer(created) == answer(complete(http, sign_registration(email))) == (400, "電子郵件不可包含「=?」")
    mailer.deliver(email, "subject", "text")
    assert smtp.recipients == [email]
def test_links_only_work_for_their_own_purpose(http, sessions, smtp, monkeypatch):
    headers = headers_for(sessions, 1)
    registration, change = sign_registration("newbie@example.com"), sign_email_change(change_for(sessions, "renamed@example.com"))
    login = headers["Authorization"].removeprefix("Bearer ")
    for token in (registration, change):
        assert http.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
        assert http.post("/api/auth/logout", headers={"Authorization": f"Bearer {token}"}).status_code == 401
        assert http.post("/api/auth/refresh", headers={"Cookie": f"refresh_token={token}"}).status_code == 401
    claims = {"email": "newbie@example.com", "purpose": "register"}
    soon = datetime.utcnow() + timedelta(minutes=5)
    signed = [jwt.encode({**claims, **extra}, RSA_PRIVATE_KEY, algorithm=ALGORITHM) for extra in (
        {"aud": email_links.AUDIENCE}, {"exp": soon}, {"exp": soon, "aud": "other"}, {"exp": soon - timedelta(minutes=6), "aud": email_links.AUDIENCE},
    )]
    for token in (change, login, "not-a-token", f"{registration}=", registration[:-8] + "AAAAAAAA", *signed):
        assert answer(complete(http, token)) == INVALID_LINK
    for token in (registration, login, "not-a-token", f"{change}="):
        assert answer(confirm(http, headers, token)) == INVALID_LINK
    monkeypatch.setattr(email_links, "EMAIL_LINK_VALID_MINUTES", -1)
    assert answer(complete(http, sign_registration("newbie@example.com"))) == INVALID_LINK
    with pytest.raises(InvalidEmailLink):
        read_email_change(sign_email_change(change_for(sessions, "renamed@example.com")))
    with sessions() as db:
        assert db.query(User).count() == 2
def test_the_longest_addresses_fit_in_a_link(http, sessions):
    longest = "\U00020bb7" * 60 + "@example.com"
    token = sign_email_change(EmailChange(2 ** 31, longest, longest, *[datetime.utcnow().isoformat()] * 2))
    assert len(token) < MAX_EMAIL_LINK_TOKEN_CHARS
    assert complete(http, "x" * (MAX_EMAIL_LINK_TOKEN_CHARS + 1)).status_code == 422
def test_a_new_address_is_used_only_after_its_owner_confirms_it(http, sessions, smtp):
    headers = headers_for(sessions, 1)
    free, taken = ask_to_change(http, headers, "renamed@example.com"), ask_to_change(http, headers, "ROOT@example.com")
    assert (free.status_code, free.content) == (taken.status_code, taken.content) == (200, taken.content)
    assert (free.json()["email"], free.json()["email_verified"], free.json()["verification_sent"]) == ("member@example.com", False, True)
    assert stored(sessions) == ("member@example.com", False)
    letters = dict(smtp.sent())
    assert "「member」" in letters["ROOT@example.com"] and "#token=" not in letters["ROOT@example.com"]
    token = link_token(letters["renamed@example.com"], "verify-email")
    assert confirm(http, {}, token).status_code in (401, 403)
    assert answer(confirm(http, headers_for(sessions, 2), token)) == (403, "這個連結屬於另一個帳號，請用申請的帳號登入後再開啟")
    assert stored(sessions) == ("member@example.com", False)
    confirmed = confirm(http, headers, token)
    assert (confirmed.status_code, confirmed.json()["email"], confirmed.json()["email_verified"]) == (200, "renamed@example.com", True)
    [(recipient, notice)] = smtp.sent()
    assert recipient == "member@example.com" and "「member」" in notice and "renamed@example.com" not in notice
    assert answer(confirm(http, headers, token)) == INVALID_LINK
    assert smtp.sent() == []
def test_links_stay_used_after_the_address_changes_back(http, sessions, smtp):
    headers, links = headers_for(sessions, 1), []
    for email in ("renamed@example.com", "member@example.com"):
        links.append(sign_email_change(change_for(sessions, email)))
        assert confirm(http, headers, links[-1]).status_code == 200
    assert len(smtp.sent()) == 2
    assert [answer(confirm(http, headers, link)) for link in links] == [INVALID_LINK] * 2
    assert stored(sessions) == ("member@example.com", True) and smtp.sent() == []
def test_letters_to_others_shorten_and_explain_the_account_name(http, sessions, smtp):
    username = "帳" * MAX_USERNAME_CHARS_IN_LETTERS + "號"
    with sessions() as db:
        db.get(User, 1).username = username
        db.commit()
    for email in ("renamed@example.com", "root@example.com"):
        ask_to_change(http, headers_for(sessions, 1), email)
    letters = [letter for _, letter in smtp.sent()]
    assert len(letters) == 2
    for letter in letters:
        assert f"「{username[:-1]}…」" in letter and "引號內是申請人自己取的名稱，不是本網站的訊息" in letter and username not in letter
def test_the_previous_address_is_told_even_after_many_other_letters(http, sessions, smtp):
    for _ in range(MAX_EMAILS_PER_RECIPIENT):
        ask_to_register(http, "member@example.com")
    assert len(smtp.sent()) == MAX_EMAILS_PER_RECIPIENT
    assert confirm(http, headers_for(sessions, 1), sign_email_change(change_for(sessions, "renamed@example.com"))).status_code == 200
    assert [recipient for recipient, _ in smtp.sent()] == ["member@example.com"]
def test_the_current_address_can_be_verified_once(http, sessions, smtp):
    headers = headers_for(sessions, 1)
    assert http.put("/api/auth/me", headers=headers, json={"email": "member@example.com"}).status_code == 400
    assert ask_to_change(http, headers, "member@example.com").json()["verification_sent"] is True
    [(recipient, letter)] = smtp.sent()
    token = link_token(letter, "verify-email")
    assert recipient == "member@example.com" and confirm(http, headers, token).json()["email_verified"] is True
    assert answer(confirm(http, headers, token)) == INVALID_LINK
    again = http.put("/api/auth/me", headers=headers, json={"email": "member@example.com"})
    assert (again.status_code, again.json()["email_verified"], again.json()["verification_sent"]) == (200, True, False)
    assert smtp.sent() == []
def test_a_link_stops_working_when_the_account_has_changed(http, sessions, smtp):
    token = sign_email_change(change_for(sessions, "renamed@example.com"))
    with sessions() as db:
        crud_user.update_user_password(db, 1, NEW_PASSWORD)
    assert answer(confirm(http, headers_for(sessions, 1), token)) == INVALID_LINK
    token = sign_email_change(change_for(sessions, "renamed@example.com"))
    assert http.put("/api/admin/users/1", json={"email": "admin-set@example.com"}).status_code == 200
    assert answer(confirm(http, headers_for(sessions, 1), token)) == INVALID_LINK
    assert stored(sessions) == ("admin-set@example.com", False)
def test_an_address_taken_after_the_letter_was_sent_is_refused(http, sessions, smtp, monkeypatch):
    token = sign_email_change(change_for(sessions, "Root@example.com"))
    taken = (400, "該電子郵件已被使用")
    assert answer(confirm(http, headers_for(sessions, 1), token)) == taken
    upgrade_schema(sessions.kw["bind"])
    monkeypatch.setattr(auth_api, "is_email_taken", lambda *args, **kwargs: False)
    assert answer(confirm(http, headers_for(sessions, 1), token)) == taken
    assert stored(sessions) == ("member@example.com", False) and smtp.sent() == []
@pytest.mark.parametrize("enabled", [False, True])
def test_a_password_reset_during_the_check_stops_the_change(http, sessions, smtp, monkeypatch, enabled):
    monkeypatch.setattr(settings, "EMAIL_ENABLED", enabled)
    headers = headers_for(sessions, 1)
    verify = auth_api.PasswordManager.verify_password
    def reset_while_checking(*args):
        with sessions() as db:
            crud_user.update_user_password(db, 1, NEW_PASSWORD)
        return verify(*args)
    monkeypatch.setattr(auth_api.PasswordManager, "verify_password", staticmethod(reset_while_checking))
    assert answer(ask_to_change(http, headers, "renamed@example.com")) == (401, "密碼已在其他地方變更，請重新登入")
    assert stored(sessions) == ("member@example.com", False) and smtp.sent() == []
def test_administrators_do_not_verify_addresses_for_others(http, sessions, smtp):
    assert confirm(http, headers_for(sessions, 1), sign_email_change(change_for(sessions, "renamed@example.com"))).status_code == 200
    created = http.post("/api/admin/users", json={"username": "colleague", "email": "colleague@example.com", "password": PASSWORD, "is_admin": False})
    assert (created.status_code, created.json()["email_verified"]) == (201, False)
    assert {user["username"]: user["email_verified"] for user in http.get("/api/admin/users").json()} == {
        "member": True, "root": False, "colleague": False,
    }
    renamed = http.put("/api/admin/users/1", json={"username": "renamed", "email": "renamed@example.com"}).json()["user"]
    assert renamed["email_verified"] is True
    assert http.put("/api/admin/users/1", json={"email": "other@example.com"}).json()["user"]["email_verified"] is False
def test_without_email_the_address_changes_at_once(http, sessions, smtp, monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_ENABLED", False)
    assert http.get("/api/auth/registration").json() == {"enabled": True, "email_verification": False}
    assert answer(ask_to_register(http, "newbie@example.com")) == (400, "目前沒有啟用寄信，請直接註冊")
    created = http.post("/api/auth/register", json={"username": "newbie", "email": "newbie@example.com", "password": NEW_PASSWORD})
    assert (created.status_code, created.json()["user"]["email_verified"]) == (201, None)
    headers = headers_for(sessions, 1)
    assert answer(complete(http, sign_registration("other@example.com"))) == INVALID_LINK
    assert answer(confirm(http, headers, sign_email_change(change_for(sessions, "other@example.com")))) == INVALID_LINK
    with sessions() as db:
        db.get(User, 1).email_verified_at = datetime.utcnow()
        db.commit()
    changed = ask_to_change(http, headers, "renamed@example.com").json()
    assert (changed["email"], changed["email_verified"], changed["verification_sent"]) == ("renamed@example.com", None, False)
    assert stored(sessions) == ("renamed@example.com", False) and smtp.sent() == []
def test_existing_accounts_are_unverified_after_the_upgrade(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, username VARCHAR, email VARCHAR, created_at TIMESTAMP, tokens_valid_after TIMESTAMP)"))
        conn.execute(text("INSERT INTO users (id, username, email) VALUES (1, 'member', 'member@example.com')"))
    upgrade_schema(engine)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT email_verified_at FROM users")).all() == [(None,)]
    engine.dispose()
def test_a_slow_mail_server_does_not_delay_requests_and_only_notices_pass_the_limit(http, sessions, smtp, monkeypatch, caplog):
    release = threading.Event()
    delivered = []
    def slow(recipient, subject, body):
        assert release.wait(30)
        delivered.append(recipient)
    monkeypatch.setattr(mailer, "deliver", slow)
    monkeypatch.setattr(mailer, "MAX_WAITING_EMAILS", 3)
    monkeypatch.setattr(mailer, "_waiting", queue.Queue())
    monkeypatch.setattr(mailer, "_senders", [])
    monkeypatch.setattr(mailer, "MAX_CONCURRENT_EMAILS", 0)
    with caplog.at_level(logging.WARNING, logger=mailer.__name__):
        assert [ask_to_register(http, f"new{index}@example.com").status_code for index in range(5)] == [202] * 5
    dropped = [record for record in caplog.records if record.name == mailer.__name__]
    assert confirm(http, headers_for(sessions, 1), sign_email_change(change_for(sessions, "renamed@example.com"))).status_code == 200
    monkeypatch.setattr(mailer, "MAX_CONCURRENT_EMAILS", 1)
    mailer._start_senders()
    assert ask_to_register(http, "other@example.com").status_code == 202 and delivered == []
    release.set()
    mailer._waiting.join()
    assert delivered[:4] == [*(f"new{index}@example.com" for index in range(3)), "member@example.com"]
    assert len(dropped) == 2 and all(sender.daemon for sender in mailer._senders)
def test_letters_dropped_from_a_full_queue_do_not_count(http, smtp, monkeypatch):
    monkeypatch.setattr(mailer, "MAX_WAITING_EMAILS", 0)
    for _ in range(MAX_EMAILS_PER_RECIPIENT):
        ask_to_register(http, "newbie@example.com")
    assert smtp.sent() == []
    monkeypatch.setattr(mailer, "MAX_WAITING_EMAILS", 1)
    ask_to_register(http, "newbie@example.com")
    assert len(smtp.sent()) == 1
def test_failed_letters_are_logged_without_the_address_or_the_link(http, smtp, caplog):
    smtp.refusal = "550 no such user newbie@example.com"
    with caplog.at_level(logging.INFO, logger=mailer.__name__):
        ask_to_register(http, "newbie@example.com")
        assert smtp.sent() == []
    assert [record.getMessage() for record in caplog.records if record.name == mailer.__name__] == [
        "信件寄送失敗 error=SMTPRecipientsRefused smtp_code=550"
    ]
    smtp.refusal = None
    ask_to_register(http, "newbie@example.com")
    assert len(smtp.sent()) == 1
def test_security_events_leave_out_addresses_and_links(http, sessions, smtp, monkeypatch):
    entries = []
    monkeypatch.setattr(security_logging, "_write_security_entry", entries.append)
    headers = headers_for(sessions, 1)
    ask_to_register(http, "newbie@example.com")
    ask_to_change(http, headers, "renamed@example.com", password="wrong")
    ask_to_change(http, headers, "renamed@example.com")
    confirm(http, headers, sign_email_change(change_for(sessions, "renamed@example.com")))
    complete(http, sign_registration("newbie@example.com"))
    events = [entry["event_type"] for entry in entries]
    assert events == ["REGISTER_EMAIL_REQUESTED", "EMAIL_CHANGE_FAILED", "USER_EMAIL_CHANGE_REQUESTED", "USER_EMAIL_UPDATED", "USER_REGISTERED"]
    assert set(events) - security_logging.REPEATABLE_EVENTS == {"USER_REGISTERED"}
    assert "example.com" not in json.dumps(entries) and "eyJ" not in json.dumps(entries)
class RecordingSmtp:
    def __init__(self, calls, name):
        self.calls, self.name = calls, name
    def __call__(self, host, port, **options):
        self.calls.append((self.name, host, port, options.get("context")))
        assert options["timeout"] > 0
        return self
    def __enter__(self):
        return self
    def __exit__(self, *exc):
        return None
    def starttls(self, context):
        self.calls.append(("starttls", context))
    def login(self, username, password):
        self.calls.append(("login", username, password))
    def send_message(self, message, to_addrs):
        self.calls.append(("send", to_addrs))
@pytest.mark.parametrize("security, steps", [
    ("starttls", ["SMTP", "starttls", "login", "send"]), ("tls", ["SMTP_SSL", "login", "send"]), ("none", ["SMTP", "send"]),
])
def test_passwords_are_only_sent_over_verified_connections(monkeypatch, security, steps):
    calls = []
    login = {"SMTP_USERNAME": None, "SMTP_PASSWORD": None} if security == "none" else {}
    for name, value in {**SMTP, "SMTP_SECURITY": security, **login}.items():
        monkeypatch.setattr(settings, name, value)
    for name in ("SMTP", "SMTP_SSL"):
        monkeypatch.setattr(smtplib, name, RecordingSmtp(calls, name))
    mailer.deliver("member@example.com", "subject", "text")
    assert [call[0] for call in calls] == steps
    if security != "none":
        [context] = [value for call in calls for value in call if isinstance(value, ssl.SSLContext)]
        assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
        assert ("login", "mailer", "smtp-secret") in calls
def test_a_server_without_starttls_gets_no_letter(smtp, monkeypatch):
    monkeypatch.setattr(settings, "SMTP_SECURITY", "starttls")
    with pytest.raises(smtplib.SMTPNotSupportedError):
        mailer.deliver("member@example.com", "subject", "text")
    assert smtp.sent() == []
def test_the_test_letter_script_reports_the_result(smtp, monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["send_test_email.py", "admin@example.com"])
    assert send_test_email.main() == 0
    assert [recipient for recipient, _ in smtp.sent()] == ["admin@example.com"]
    smtp.refusal = "550 no such user"
    assert send_test_email.main() == 1
    assert "SMTPRecipientsRefused" in capsys.readouterr().err
    monkeypatch.setattr(settings, "EMAIL_ENABLED", False)
    assert send_test_email.main() == 1
    assert "EMAIL_ENABLED=false" in capsys.readouterr().err