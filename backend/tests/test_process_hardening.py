import asyncio
import logging
import sys
import threading
import time
from logging.handlers import RotatingFileHandler
import psutil
import pytest
from fastapi.routing import APIRoute
from pydantic import ValidationError
from app.api import auth as auth_api
from app.api import chat as chat_api
from app.core import security as security_module
from app.core.rsa_keys import RSAKeyManager
from app.core.limits import MAX_LOG_FIELD_CHARS, MAX_LOGGED_MESSAGE_CHARS, MAX_LOGGED_TRACEBACK_LINES, MAX_LOGIN_IDENTIFIER_CHARS
from app.core.security_logging import SingleLineMessageFormatter, security_logger, truncate_log_value
from app.core.user_context import get_current_user_id
from app.rag import tokenizers
from app.rag import tools as tools_module
from app.rag.tools import ResearchToolRegistry
from app.schemas.auth import UserLogin
from app.services.mcp_service import McpStdioClient
def test_security_log_fields_are_truncated_and_not_duplicated():
    long_name = "a" * 10_000
    truncated = truncate_log_value({"details": {"username": long_name}})
    assert len(truncated["details"]["username"]) < MAX_LOG_FIELD_CHARS + 20
    assert security_logger.propagate is False
    security_files = [h for h in security_logger.handlers if getattr(h, "baseFilename", "").endswith("security.log")]
    assert security_files and all(isinstance(h, RotatingFileHandler) for h in security_files)
    with pytest.raises(ValidationError):
        UserLogin(username="u" * (MAX_LOGIN_IDENTIFIER_CHARS + 1), password="x")
def test_log_messages_cannot_forge_extra_lines():
    formatter = SingleLineMessageFormatter("%(levelname)s - %(message)s")
    record = logging.LogRecord("app", logging.INFO, __file__, 1, "model %s", ("gpt\n2026-10-31 - app - ERROR - forged",), None)
    assert formatter.format(record) == "INFO - model gpt\\n2026-10-31 - app - ERROR - forged"
    try:
        raise ValueError("boom\n2026-10-31 - app - ERROR - forged\r\x1b[2K\u2028x")
    except ValueError:
        record = logging.LogRecord("app", logging.ERROR, __file__, 1, "failed", (), sys.exc_info())
    first, *traceback_lines = formatter.format(record).splitlines()
    assert first == "ERROR - failed"
    assert traceback_lines[0] == "    | Traceback (most recent call last):"
    assert all(line.startswith("    | ") for line in traceback_lines)
    assert traceback_lines[-1] == "    | 2026-10-31 - app - ERROR - forged\\r\\u001b[2K\\u2028x"
def test_long_messages_are_cut_before_they_are_escaped():
    formatter = SingleLineMessageFormatter("%(message)s")
    try:
        raise ValueError("\x1b" * 1_000_000)
    except ValueError:
        record = logging.LogRecord("app", logging.ERROR, __file__, 1, "\x1b" * 1_000_000, (), sys.exc_info())
    message, *lines = formatter.format(record).splitlines()
    assert message.startswith("\\u001b" * 100) and len(message) < MAX_LOGGED_MESSAGE_CHARS + 20
    assert sum(map(len, lines)) < 5_000
def test_an_error_with_many_lines_does_not_fill_the_log():
    try:
        raise ValueError("first" + "\nmore" * 50_000 + "\nlast")
    except ValueError:
        record = logging.LogRecord("app", logging.ERROR, __file__, 1, "failed", (), sys.exc_info())
    _, *lines = SingleLineMessageFormatter("%(message)s").format(record).splitlines()
    assert len(lines) == MAX_LOGGED_TRACEBACK_LINES + 1
    assert lines[0] == "    | Traceback (most recent call last):" and lines[-1] == "    | last"
    assert sum("行)" in line for line in lines) == 1
@pytest.mark.anyio
async def test_password_hashing_runs_off_the_event_loop(monkeypatch):
    loop_thread = threading.get_ident()
    seen = []
    def fake_authenticate(db, username, password):
        seen.append(threading.get_ident())
        return None
    monkeypatch.setattr(auth_api, "authenticate_user", fake_authenticate)
    monkeypatch.setattr(auth_api, "find_login_account", lambda db, identifier: None)
    request = type("R", (), {"client": None, "method": "POST", "url": type("U", (), {"path": "/api/auth/login"})(), "headers": {}})()
    with pytest.raises(Exception):
        await auth_api.login(UserLogin(username="someone", password="wrong"), request, response=None, db=None)
    assert seen and seen[0] != loop_thread
def test_tools_list_requires_login():
    route = next(r for r in chat_api.router.routes if isinstance(r, APIRoute) and r.path == "/tools")
    dependencies = {dependency.call for dependency in route.dependant.dependencies}
    assert get_current_user_id in dependencies
def test_knowledge_base_description_is_cached(monkeypatch):
    tools_module.invalidate_knowledge_base_description()
    builds = []
    monkeypatch.setattr(ResearchToolRegistry, "_build_knowledge_base_description", lambda self: builds.append(1) or ("desc", []))
    registry = ResearchToolRegistry()
    assert registry._generate_knowledge_base_description() == ("desc", [])
    assert registry._generate_knowledge_base_description() == ("desc", [])
    assert len(builds) == 1
    tools_module.invalidate_knowledge_base_description()
    registry._generate_knowledge_base_description()
    assert len(builds) == 2
    tools_module.invalidate_knowledge_base_description()
@pytest.mark.anyio
async def test_stdio_close_terminates_grandchildren():
    launcher = (
        "import subprocess, sys, time;"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']);"
        "print(child.pid, flush=True);"
        "time.sleep(60)"
    )
    client = McpStdioClient(command=sys.executable, args=["-c", launcher])
    await client.start()
    grandchild_pid = int((await asyncio.wait_for(client.process.stdout.readline(), timeout=10)).strip())
    assert psutil.pid_exists(grandchild_pid)
    await client.close()
    deadline = time.monotonic() + 5
    while psutil.pid_exists(grandchild_pid) and time.monotonic() < deadline:
        try:
            if psutil.Process(grandchild_pid).status() == psutil.STATUS_ZOMBIE:
                break
        except psutil.NoSuchProcess:
            break
        await asyncio.sleep(0.1)
    alive = psutil.pid_exists(grandchild_pid) and psutil.Process(grandchild_pid).status() != psutil.STATUS_ZOMBIE
    assert not alive
def test_jieba_cache_lives_in_the_data_directory(monkeypatch, tmp_path):
    monkeypatch.setattr(tokenizers, "JIEBA_CACHE_DIR", str(tmp_path / "jieba_cache"))
    monkeypatch.setattr(tokenizers, "_configured_with", None)
    tokenizers.configure_tokenizer(None, ["測試詞"])
    assert tokenizers._jieba_tokenizer.tmp_dir == str(tmp_path / "jieba_cache")
    assert (tmp_path / "jieba_cache").is_dir()
@pytest.mark.skipif(sys.platform == "win32", reason="POSIX 權限位元")
def test_rsa_private_key_is_created_owner_only(tmp_path):
    manager = RSAKeyManager(keys_dir=str(tmp_path / "keys"))
    assert (tmp_path / "keys").stat().st_mode & 0o777 == 0o700
    assert manager.private_key_path.stat().st_mode & 0o777 == 0o600
    manager.public_key_path.unlink()
    RSAKeyManager(keys_dir=str(tmp_path / "keys"))
    assert manager.public_key_path.exists()
    assert manager.private_key_path.stat().st_mode & 0o777 == 0o600
@pytest.mark.anyio
async def test_rate_limiter_tracks_a_bounded_number_of_addresses(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    monkeypatch.setattr(security_module, "MAX_TRACKED_ADDRESSES", 3)
    app = FastAPI()
    @app.get("/ping")
    async def ping():
        return {"ok": True}
    limiter = security_module.RateLimitMiddleware(app, calls=2, period=60)
    for index in range(5):
        client = TestClient(limiter, client=(f"198.51.100.{index}", 1234))
        assert client.get("/ping").status_code == 200
    assert list(limiter.clients) == ["198.51.100.2", "198.51.100.3", "198.51.100.4"]
    client = TestClient(limiter, client=("198.51.100.4", 1234))
    assert client.get("/ping").status_code == 200
    assert client.get("/ping").status_code == 429