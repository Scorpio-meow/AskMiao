from datetime import datetime
import inspect
import ipaddress
import sys
from unittest.mock import AsyncMock, patch
import httpx
import pytest
@pytest.fixture
def public_dns():
    with patch("app.core.ssrf_protection.resolve_hostname", new_callable=AsyncMock) as mock_dns:
        mock_dns.return_value = [ipaddress.ip_address("93.184.216.34")]
        yield mock_dns
@pytest.fixture
def upstream(monkeypatch):
    state = {"sent": [], "handler": None}
    async def fake_send(self, request):
        state["sent"].append(request)
        response = state["handler"](request)
        return await response if inspect.isawaitable(response) else response
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", fake_send)
    return state
@pytest.fixture(autouse=True)
def no_leftover_chat_generations(monkeypatch):
    chat_api = sys.modules.get("app.api.chat")
    if chat_api is None:
        yield
        return
    monkeypatch.setattr(chat_api, "_busy_conversations", {})
    monkeypatch.setattr(chat_api, "_active_streams", {})
    monkeypatch.setattr(chat_api.generations, "_active", {})
    yield
    assert (chat_api.generations._active, chat_api._busy_conversations) == ({}, {}), "測試結束時還有回答在產生，請在測試中停止或等它完成"
@pytest.fixture(autouse=True)
def inline_parsing(monkeypatch):
    from app.services import parse_sandbox
    monkeypatch.setattr(parse_sandbox, "inline", True)
@pytest.fixture(autouse=True)
def no_email_unless_a_test_enables_it(monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "EMAIL_ENABLED", False)
@pytest.fixture(autouse=True)
def no_events_from_earlier_tests(monkeypatch):
    from app.core import security_logging
    monkeypatch.setattr(security_logging, "repeated_events", security_logging.RepeatedEvents())
@pytest.fixture(autouse=True)
def no_failed_attempts_from_earlier_tests():
    from app.core.login_throttle import email_changes, email_recipients, login_throttle, registration_attempts, registrations
    known, unknown = login_throttle._known, login_throttle._unknown
    failures = (known.pairs, known.totals, unknown.pairs, unknown.totals, login_throttle._addresses)
    for tracker in (*failures, registrations, registration_attempts, email_changes, email_recipients):
        tracker._records.clear()
@pytest.fixture(scope="session", autouse=True)
def isolated_log_dir(tmp_path_factory):
    from app.core.config import settings
    from app.core.security_logging import ensure_security_log_handler, security_file_handlers, security_logger
    assert not security_file_handlers(), "安全日誌 handler 在測試改寫 LOG_DIR 之前就已建立"
    original_log_dir = settings.LOG_DIR
    log_dir = tmp_path_factory.mktemp("logs")
    settings.LOG_DIR = str(log_dir)
    ensure_security_log_handler()
    yield log_dir
    for handler in security_file_handlers():
        security_logger.removeHandler(handler)
        handler.close()
    settings.LOG_DIR = original_log_dir
@pytest.fixture
def existing_users():
    from sqlalchemy import text
    from app.models import User
    from app.models.database import Base, SessionLocal, engine
    def ensure(*users):
        Base.metadata.create_all(bind=engine)
        with SessionLocal() as db:
            for user in users:
                if db.get(User, user["user_id"]) is None:
                    name = f"fixture-user-{user['user_id']}"
                    db.add(User(id=user["user_id"], username=name, email=f"{name}@example.com", hashed_password="x",
                                is_active=True, is_admin=user["is_admin"], role=user["role"],
                                created_at=datetime.utcnow(), tokens_valid_after=datetime.utcnow()))
            db.commit()
            if engine.dialect.name == "postgresql":
                db.execute(text("SELECT setval(pg_get_serial_sequence('users', 'id'), (SELECT MAX(id) FROM users))"))
                db.commit()
    return ensure