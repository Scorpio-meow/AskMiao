import asyncio
import io
import json
import logging
import traceback
from types import SimpleNamespace
import h11
import httpx
import pytest
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from app.core import body_limit, llm_client
from app.core.access_log import AccessLogMiddleware
from app.core.config import Settings, settings
from app.core.error_response import build_error_payload
from app.core.llm_client import LlmEndpoint
from app.core.request_context import REQUEST_ID_HEADER, begin_request, bind_request_user, current_request_id, end_request
from app.core.security import RateLimitMiddleware, SecurityHeadersMiddleware
from app.core import security_logging
from app.core.security_logging import MalformedRequestLogFilter, configure_log_handler, log_fields, log_formatter, log_security_event, rotating_log_file_handler
from app.middleware import setup_middlewares
from app.models.database import engine, keep_stored_values_out_of_error_messages
from app.rag.tools import ResearchToolRegistry
from test_llm_providers import completion_stream
LOCAL_OLLAMA = LlmEndpoint("ollama", "http://localhost:11434", None, None, False)
OPENAI = LlmEndpoint("openai", "https://api.openai.com/v1", "sk-test-secret", None, False)
SECRET_PROMPT = "請保密的提問內容"
@pytest.fixture
def formatted_logs():
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(log_formatter())
    loggers = [logging.getLogger(name) for name in ("app.access", "tests.request_logging", "app.core.llm_client", "app.rag.tools", "app.core.security")]
    levels = [lg.level for lg in loggers]
    for lg in loggers:
        lg.addHandler(handler)
        lg.setLevel(logging.INFO)
    yield stream
    for lg, level in zip(loggers, levels):
        lg.removeHandler(handler)
        lg.setLevel(level)
def _access_app() -> FastAPI:
    app = FastAPI()
    request_logger = logging.getLogger("tests.request_logging")
    def current_user() -> int:
        bind_request_user(7)
        return 7
    @app.get("/api/items")
    def list_items(user_id: int = Depends(current_user)):
        request_logger.info("handler ran")
        return {"user_id": user_id, "request_id": current_request_id()}
    @app.get("/api/boom")
    async def boom():
        raise RuntimeError("boom")
    @app.get("/health")
    async def health():
        return {"status": "healthy"}
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(AccessLogMiddleware)
    return app
def _access_lines(stream: io.StringIO):
    return [line for line in stream.getvalue().splitlines() if " - app.access - " in line]
def test_access_log_records_request_and_shares_request_id_with_handler_logs(formatted_logs):
    client = TestClient(_access_app(), client=("203.0.113.9", 4321))
    response = client.get(
        "/api/items?code=oauth-secret-code&state=s3cret&limit=5",
        headers={"Authorization": "Bearer jwt-secret-token", "Cookie": "refresh_token=cookie-secret"},
    )
    assert response.status_code == 200
    request_id = response.headers[REQUEST_ID_HEADER]
    assert response.json() == {"user_id": 7, "request_id": request_id}
    output = formatted_logs.getvalue()
    handler_line = next(line for line in output.splitlines() if "handler ran" in line)
    assert f"[{request_id}]" in handler_line
    [access_line] = _access_lines(formatted_logs)
    assert f"[{request_id}]" in access_line
    for expected in ("method=GET", "path=/api/items", "query_keys=code,state,limit", "status=200", "ip=203.0.113.9", "user=7", "duration_ms=", "bytes="):
        assert expected in access_line
    for secret in ("oauth-secret-code", "s3cret", "jwt-secret-token", "cookie-secret"):
        assert secret not in output
def test_values_sent_without_a_name_are_not_logged_as_query_keys(formatted_logs):
    TestClient(_access_app()).get("/api/items?bare-secret&limit=5&&=nameless")
    [access_line] = _access_lines(formatted_logs)
    assert "query_keys=limit" in access_line and "bare-secret" not in access_line
def test_the_libraries_that_call_models_do_not_log_request_addresses():
    import main
    assert main.app
    for name in ("httpx", "httpx2", "httpcore.connection", "httpcore2.connection"):
        assert not logging.getLogger(name).isEnabledFor(logging.INFO)
def test_database_errors_do_not_repeat_the_stored_values(formatted_logs):
    stored = "stored-secret"
    with pytest.raises(DBAPIError) as failure, engine.connect() as connection:
        connection.execute(text("SELECT * FROM no_such_table WHERE v = :v"), {"v": stored})
    logged = "".join(traceback.format_exception(failure.value))
    assert "no_such_table" in logged and stored not in logged
@pytest.mark.parametrize("sqlstate, primary, expected", [
    ("23505", 'duplicate key value violates unique constraint "users_email_key"', 'duplicate key value violates unique constraint "users_email_key" (SQLSTATE 23505)'),
    ("22P02", 'invalid input syntax for type integer: "stored-secret"', "SQLSTATE 22P02"),
])
def test_postgresql_errors_keep_only_the_part_without_stored_values(sqlstate, primary, expected):
    error = Exception(f"{primary}\nLINE 1: INSERT INTO users VALUES ('stored-secret')\nDETAIL:  Key (email)=(stored-secret) already exists.")
    error.diag = SimpleNamespace(sqlstate=sqlstate, message_primary=primary)
    wrapped = DBAPIError("INSERT INTO users VALUES (%(v)s)", {"v": "stored-secret"}, error, hide_parameters=True)
    keep_stored_values_out_of_error_messages(SimpleNamespace(original_exception=error, sqlalchemy_exception=wrapped))
    assert str(error) == expected
    assert expected in str(wrapped) and "stored-secret" not in str(wrapped)
def test_errors_before_the_request_is_read_keep_the_error_format_and_headers(monkeypatch, formatted_logs):
    def database_is_down(headers):
        raise RuntimeError("database is down")
    monkeypatch.setattr(body_limit, "_access_token_user", database_is_down)
    app = FastAPI()
    setup_middlewares(app)
    response = TestClient(app, raise_server_exceptions=False).post("/api/chat/send", json={}, headers={"Origin": settings.allowed_origins_list[0]})
    assert response.status_code == 500
    assert response.json()["request_id"] == response.headers[REQUEST_ID_HEADER]
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Access-Control-Allow-Origin"] == settings.allowed_origins_list[0]
    assert "database is down" not in response.text
def test_trusted_request_id_is_reused_and_malformed_ones_are_replaced(formatted_logs):
    client = TestClient(_access_app())
    reused = client.get("/api/items", headers={REQUEST_ID_HEADER: "proxy-req-0001"})
    assert reused.headers[REQUEST_ID_HEADER] == "proxy-req-0001"
    for malformed in ("short", "has space in it", "x" * 65, "bad‮id-00000"):
        response = client.get("/api/items", headers={REQUEST_ID_HEADER: malformed.encode("utf-8")})
        assert response.headers[REQUEST_ID_HEADER] != malformed
        assert len(response.headers[REQUEST_ID_HEADER]) == 16
def test_unhandled_error_is_logged_as_server_error_and_non_api_paths_are_skipped(formatted_logs):
    client = TestClient(_access_app(), raise_server_exceptions=False)
    assert client.get("/api/boom").status_code == 500
    assert client.get("/health").status_code == 200
    [access_line] = _access_lines(formatted_logs)
    assert " - WARNING - " in access_line
    assert "status=500" in access_line and "error=RuntimeError" in access_line
    assert "user=-" in access_line
def test_error_payload_and_security_events_carry_the_request_id(isolated_log_dir):
    token = begin_request("req-for-error-001")
    try:
        payload = build_error_payload(logging.getLogger("tests.request_logging"), "失敗", RuntimeError("x"))
        log_security_event("REQUEST_ID_CHECK", details={"marker": "request-id-check"})
    finally:
        end_request(token)
    assert payload["request_id"] == "req-for-error-001"
    assert current_request_id() == "-"
    security_line = next(
        line for line in (isolated_log_dir / "security.log").read_text(encoding="utf-8").splitlines() if "request-id-check" in line
    )
    assert "[req-for-error-001]" in security_line
    assert json.loads(security_line.split("] ", 1)[1])["request_id"] == "req-for-error-001"
def _security_entries(log_dir, event_type, filename="security.log"):
    path = log_dir / filename
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    entries = [json.loads(line.split("] ", 1)[1]) for line in lines]
    return [entry for entry in entries if entry["event_type"] == event_type]
def test_repeated_denials_are_counted_instead_of_written_one_by_one(isolated_log_dir, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(security_logging.time, "monotonic", lambda: now[0])
    before = len(_security_entries(isolated_log_dir, "ADMIN_ACCESS_DENIED"))
    for _ in range(300):
        log_security_event("ADMIN_ACCESS_DENIED", user_id=7, severity="WARNING")
    log_security_event("ADMIN_ACCESS_DENIED", user_id=8, severity="WARNING")
    now[0] += 61
    log_security_event("USER_LOGIN", user_id=7)
    first, *progress, other_user, summary = _security_entries(isolated_log_dir, "ADMIN_ACCESS_DENIED")[before:]
    assert [(entry["details"]["repeated"], entry["details"]["ongoing"]) for entry in progress] == [(10, True), (100, True)]
    assert (first["user_id"], other_user["user_id"], "details" in first) == (7, 8, False)
    assert (summary["user_id"], summary["severity"], summary["details"]["repeated"]) == (7, "WARNING", 299)
def test_different_targets_are_written_up_to_a_limit_and_counts_survive_a_shutdown(isolated_log_dir):
    before = len(_security_entries(isolated_log_dir, "REGISTER_FAILED"))
    for index in range(15):
        log_security_event("REGISTER_FAILED", details={"username": f"u{index}", "reason": "使用者名稱已存在"})
    security_logging.flush_repeated_events()
    entries = _security_entries(isolated_log_dir, "REGISTER_FAILED")[before:]
    assert [entry["details"].get("username") for entry in entries] == [f"u{index}" for index in range(10)] + [None]
    assert entries[-1]["details"]["repeated"] == 5
def test_changes_are_always_written_one_by_one(isolated_log_dir):
    before = len(_security_entries(isolated_log_dir, "ADMIN_USER_UPDATED", "security-admin.log"))
    for _ in range(5):
        log_security_event("ADMIN_USER_UPDATED", user_id=1, details={"target_user_id": 2})
    assert len(_security_entries(isolated_log_dir, "ADMIN_USER_UPDATED", "security-admin.log")) == before + 5
    assert _security_entries(isolated_log_dir, "ADMIN_USER_UPDATED") == []
def test_repeated_changes_by_one_user_to_their_own_account_are_counted(isolated_log_dir):
    changes = {
        "LLM_CONNECTION_UPDATED": {"connection_id": 3}, "USER_EMAIL_UPDATED": {"new_email": "a@example.com"},
        "USER_LOGIN": {"username": "member"}, "USER_LOGOUT": None, "PASSWORD_CHANGED": None,
    }
    for event, details in changes.items():
        before = len(_security_entries(isolated_log_dir, event))
        for _ in range(5):
            log_security_event(event, user_id=41, details=details)
        security_logging.flush_repeated_events()
        first, summary = _security_entries(isolated_log_dir, event)[before:]
        assert first.get("details") == details and summary["details"]["repeated"] == 4
def test_different_changes_to_the_same_path_are_written_separately(isolated_log_dir):
    before = len(_security_entries(isolated_log_dir, "USER_EMAIL_UPDATED"))
    for address in ("a@example.com", "b@example.com"):
        log_security_event("USER_EMAIL_UPDATED", user_id=42, details={"new_email": address})
    assert [entry["details"] for entry in _security_entries(isolated_log_dir, "USER_EMAIL_UPDATED")[before:]] == [
        {"new_email": "a@example.com"}, {"new_email": "b@example.com"},
    ]
def test_an_unused_handler_on_the_same_file_does_not_block_rotation(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "LOG_DIR", str(tmp_path))
    monkeypatch.setattr(security_logging, "LOG_FILE_MAX_BYTES", 200)
    attached = rotating_log_file_handler("app.log")
    stray = rotating_log_file_handler("app.log")
    errors = []
    monkeypatch.setattr(attached, "handleError", lambda record: errors.append(record))
    rotation_logger = logging.getLogger("tests.request_logging.rotation")
    monkeypatch.setattr(rotation_logger, "propagate", False)
    rotation_logger.addHandler(attached)
    try:
        for index in range(20):
            rotation_logger.warning("x" * 40 + str(index))
    finally:
        rotation_logger.removeHandler(attached)
        attached.close()
        stray.close()
    assert errors == []
    assert {"app.log", "app.log.1", "app.log.2"} <= {path.name for path in tmp_path.iterdir()}
def test_log_handlers_follow_log_level_and_fields_are_quoted(monkeypatch):
    monkeypatch.setattr(settings, "LOG_LEVEL", "WARNING")
    handler = configure_log_handler(logging.StreamHandler(io.StringIO()))
    assert handler.level == logging.WARNING
    assert log_fields(a=1, b=None, c="x y", d="k=v", e="") == 'a=1 c="x y" d="k=v" e=""'
    assert Settings(LOG_LEVEL=" debug ").LOG_LEVEL == "DEBUG"
    with pytest.raises(ValidationError):
        Settings(LOG_LEVEL="verbose")
def test_blocked_requests_reach_neither_the_token_check_nor_the_access_log(monkeypatch, formatted_logs):
    from app import middleware
    from app.core.jwt_auth import TokenManager
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 2)
    decoded = []
    decode = TokenManager.decode_token
    monkeypatch.setattr(TokenManager, "decode_token", staticmethod(lambda token: decoded.append(token) or decode(token)))
    app = FastAPI()
    middleware.setup_middlewares(app)
    @app.post("/api/chat/send")
    async def send():
        return {"ok": True}
    origin = settings.allowed_origins_list[0]
    with TestClient(app) as client:
        responses = [client.post("/api/chat/send", headers={"Authorization": "Bearer forged", "Origin": origin}) for _ in range(5)]
    assert [response.status_code for response in responses] == [401, 401, 429, 429, 429]
    assert responses[-1].headers["access-control-allow-origin"] == origin
    assert len(decoded) == 2 and len(_access_lines(formatted_logs)) == 2
def test_every_response_carries_the_security_headers(monkeypatch):
    from app import middleware
    from app.core.limits import MAX_REQUEST_BODY_BYTES
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "RATE_LIMIT_PER_MINUTE", 5)
    app = FastAPI()
    middleware.setup_middlewares(app)
    @app.get("/api/items")
    async def items():
        return {"ok": True}
    @app.get("/api/boom")
    async def boom():
        raise RuntimeError("秘密的錯誤內容")
    origin = {"Origin": settings.allowed_origins_list[0]}
    client = TestClient(app)
    chunks = iter([b"a" * MAX_REQUEST_BODY_BYTES, b"a"])
    responses = [
        client.get("/api/items", headers=origin),
        client.get("/api/missing", headers=origin),
        client.get("/api/boom", headers=origin),
        client.post("/api/items", headers=origin, content=b"a" * (MAX_REQUEST_BODY_BYTES + 1)),
        client.request("GET", "/api/items", headers=origin, content=chunks),
        client.get("/api/items", headers=origin),
        client.options("/api/items", headers={**origin, "Access-Control-Request-Method": "GET"}),
    ]
    assert [response.status_code for response in responses] == [200, 404, 500, 413, 200, 429, 200]
    for response in responses:
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-frame-options"] == "DENY"
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["access-control-allow-origin"] == origin["Origin"]
    failure = responses[2]
    assert "秘密" not in failure.text and failure.json()["error_id"] in failure.json()["detail"]
    assert failure.json()["request_id"] == failure.headers[REQUEST_ID_HEADER]
def test_malformed_requests_leave_one_short_line_per_interval(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(security_logging.time, "monotonic", lambda: now[0])
    lines = []
    handler = logging.Handler()
    handler.emit = lambda record: lines.append(log_formatter().format(record))
    noisy = logging.getLogger("tests.malformed")
    monkeypatch.setattr(noisy, "propagate", False)
    noisy.addHandler(handler)
    limit = MalformedRequestLogFilter()
    noisy.addFilter(limit)
    try:
        for _ in range(3):
            noisy.warning("Invalid HTTP request received.")
            noisy.error("Fatal error: protocol.data_received() call failed.", exc_info=h11.LocalProtocolError("x"))
        assert len(lines) == 1
        noisy.error("別的錯誤", exc_info=ValueError("保留堆疊"))
        assert "保留堆疊" in lines[-1]
        now[0] = 61.0
        noisy.error("Fatal error: protocol.data_received() call failed.", exc_info=h11.LocalProtocolError("x"))
        assert len(lines) == 3 and "\n" not in lines[-1]
    finally:
        noisy.removeHandler(handler)
        noisy.removeFilter(limit)
def test_an_invalid_token_is_logged_as_one_line(caplog):
    from app.core.jwt_auth import TokenManager
    with caplog.at_level(logging.INFO, logger="app.core.jwt_auth"), pytest.raises(HTTPException):
        TokenManager.decode_token("forged")
    [record] = caplog.records
    assert record.getMessage() == "無效的認證權杖: DecodeError" and record.exc_info is None
def _llm_lines(stream: io.StringIO):
    return [line for line in stream.getvalue().splitlines() if " - app.core.llm_client - " in line]
@pytest.mark.asyncio
async def test_ollama_chat_logs_duration_usage_and_phase_timings(monkeypatch, formatted_logs):
    def handler(request):
        return httpx.Response(200, json={
            "message": {"role": "assistant", "content": "答案"},
            "done": True,
            "done_reason": "stop",
            "prompt_eval_count": 321,
            "eval_count": 12,
            "load_duration": 2_000_000,
            "prompt_eval_duration": 150_000_000,
            "eval_duration": 90_000_000,
            "total_duration": 250_000_000,
        })
    monkeypatch.setattr(llm_client, "_http_client", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    stats = {}
    message = await llm_client.chat_completion(
        [{"role": "user", "content": SECRET_PROMPT}], endpoint=LOCAL_OLLAMA, model_name="qwen3:8b", timeout=42, on_stats=stats.update
    )
    assert message == {"role": "assistant", "content": "答案"}
    assert stats["stop_reason"] == "stop" and not llm_client.hit_output_limit(stats)
    start, done = _llm_lines(formatted_logs)
    assert "LLM 呼叫開始" in start and "timeout_s=42" in start and f"prompt_chars={len(SECRET_PROMPT)}" in start
    assert "host=localhost" in start
    for expected in ("LLM 呼叫完成", "mode=chat", "status=ok", "input_tokens=321", "output_tokens=12", "load_ms=2",
                     "prompt_eval_ms=150", "eval_ms=90", "total_ms=250", "stop_reason=stop", "duration_ms=", "output_chars=2"):
        assert expected in done
    assert SECRET_PROMPT not in formatted_logs.getvalue()
@pytest.mark.asyncio
async def test_llm_timeout_logs_which_phase_failed_and_the_timeout(monkeypatch, formatted_logs):
    def handler(request):
        raise httpx.ReadTimeout("", request=request)
    monkeypatch.setattr(llm_client, "_http_client", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    with pytest.raises(httpx.ReadTimeout):
        await llm_client.chat_completion([{"role": "user", "content": "hi"}], endpoint=LOCAL_OLLAMA, model_name="qwen3:8b", timeout=300)
    failed = _llm_lines(formatted_logs)[-1]
    assert " - WARNING - " in failed
    for expected in ("LLM 呼叫失敗", "status=error", "error=ReadTimeout", "timeout_s=300", "duration_ms="):
        assert expected in failed
@pytest.mark.asyncio
async def test_openai_chat_logs_usage_without_secrets(monkeypatch, formatted_logs):
    def handler(request):
        return completion_stream({"role": "assistant", "content": "", "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "search_knowledge_base", "arguments": "{}"}}
        ]}, "tool_calls", {"prompt_tokens": 50, "completion_tokens": 7, "prompt_tokens_details": {"cached_tokens": 32},
                          "completion_tokens_details": {"reasoning_tokens": 4}})
    monkeypatch.setattr(llm_client, "_http_client", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    await llm_client.chat_completion([{"role": "user", "content": "hi"}], endpoint=OPENAI, model_name="gpt-5.4")
    done = _llm_lines(formatted_logs)[-1]
    for expected in ("input_tokens=50", "output_tokens=7", "cached_tokens=32", "reasoning_tokens=4", "tool_calls=1", "stop_reason=tool_calls"):
        assert expected in done
    assert "sk-test-secret" not in formatted_logs.getvalue()
@pytest.mark.asyncio
async def test_ollama_stream_logs_first_chunk_and_final_usage(monkeypatch, formatted_logs):
    def handler(request):
        return httpx.Response(200, content=(
            b'{"message":{"content":"ab"},"done":false}\n'
            b'{"message":{"content":"cd"},"done":false}\n'
            b'{"message":{"content":""},"done":true,"done_reason":"length","prompt_eval_count":9,"eval_count":2,"eval_duration":5000000}\n'
        ))
    monkeypatch.setattr(llm_client, "_http_client", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    stats = {}
    chunks = [chunk async for chunk in llm_client.stream_completion(
        [{"role": "user", "content": "hi"}], endpoint=LOCAL_OLLAMA, model_name="qwen3:8b", on_stats=stats.update
    )]
    assert chunks == ["ab", "cd"]
    assert llm_client.hit_output_limit(stats)
    start, done = _llm_lines(formatted_logs)
    assert f"timeout_s={settings.LLM_TIMEOUT}" in start
    for expected in ("LLM 呼叫完成", "mode=stream", "chunks=2", "output_chars=4", "first_chunk_ms=", "input_tokens=9",
                     "output_tokens=2", "eval_ms=5", "stop_reason=length"):
        assert expected in done
@pytest.mark.asyncio
async def test_stream_stopped_by_the_consumer_is_logged_as_cancelled(monkeypatch, formatted_logs):
    def handler(request):
        return httpx.Response(200, content=b'{"message":{"content":"ab"}}\n{"message":{"content":"cd"}}\n')
    monkeypatch.setattr(llm_client, "_http_client", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    stream = llm_client.stream_completion([{"role": "user", "content": "hi"}], endpoint=LOCAL_OLLAMA, model_name="qwen3:8b")
    assert await stream.__anext__() == "ab"
    await stream.aclose()
    stopped = _llm_lines(formatted_logs)[-1]
    assert "LLM 呼叫中止" in stopped and "status=cancelled" in stopped and "chunks=1" in stopped
def test_anthropic_and_responses_usage_are_normalized():
    usage = {"input_tokens": 10, "output_tokens": 3, "cache_read_input_tokens": 8, "cache_creation_input_tokens": None}
    response = {"usage": usage, "stop_reason": "end_turn", "model": "claude-sonnet-5-5"}
    assert llm_client._anthropic_stats(response, "claude-opus-5-5") == {
        "input_tokens": 10, "output_tokens": 3, "cache_read_tokens": 8, "stop_reason": "end_turn", "served_model": "claude-sonnet-5-5",
    }
    assert llm_client._anthropic_stats({"stop_reason": None, "content": []}, "m") == {}
    assert llm_client._responses_stats({"status": "completed", "usage": {
        "input_tokens": 5, "output_tokens": 6, "input_tokens_details": {"cached_tokens": 1}, "output_tokens_details": {"reasoning_tokens": 2},
    }}) == {"input_tokens": 5, "output_tokens": 6, "cached_tokens": 1, "reasoning_tokens": 2, "stop_reason": "completed"}
def _tool_lines(stream: io.StringIO):
    return [line for line in stream.getvalue().splitlines() if " - app.rag.tools - " in line and "工具呼叫" in line]
@pytest.mark.asyncio
async def test_tool_calls_log_name_duration_and_status_without_argument_values(monkeypatch, formatted_logs):
    registry = ResearchToolRegistry()
    assert "error" in await registry.execute_tool("search_knowledge_base", {"query": SECRET_PROMPT, "top_k": 2})
    async def succeed(name, arguments, user_id, conversation_id):
        return {"ok": True}
    async def explode(name, arguments, user_id, conversation_id):
        raise ValueError("bad top_k")
    monkeypatch.setattr(registry, "_dispatch_tool", succeed)
    assert await registry.execute_tool("mcp_weather_now", {"city": "台北"}, user_id=7) == {"ok": True}
    monkeypatch.setattr(registry, "_dispatch_tool", explode)
    with pytest.raises(ValueError):
        await registry.execute_tool("exchange_rate", {})
    errored, succeeded, raised = _tool_lines(formatted_logs)
    assert " - WARNING - " in errored
    for expected in ("tool=search_knowledge_base", "kind=builtin", "status=error", "arg_keys=query,top_k", "duration_ms=", "result_chars=", "error="):
        assert expected in errored
    for expected in ("tool=mcp_weather_now", "kind=mcp", "user=7", "status=ok", "arg_keys=city"):
        assert expected in succeeded
    for expected in ("工具呼叫失敗", "tool=exchange_rate", "kind=api", "status=exception", "error=ValueError"):
        assert expected in raised
    assert SECRET_PROMPT not in "\n".join(_tool_lines(formatted_logs)) and "台北" not in formatted_logs.getvalue()
@pytest.mark.anyio
@pytest.mark.parametrize("user_id, decision, status", [(5, False, "not_approved"), (None, None, "approval_unavailable")])
async def test_tool_calls_that_never_run_are_logged_with_the_reason(monkeypatch, caplog, user_id, decision, status):
    from test_tool_approval import approval_agent, run_with_decision
    agent, executed = approval_agent(monkeypatch)
    with caplog.at_level(logging.INFO, logger="app.rag.agent"):
        await run_with_decision(agent, decision, user_id=user_id)
    assert executed == []
    messages = [record.getMessage() for record in caplog.records if record.name == "app.rag.agent"]
    step = next(message for message in messages if "呼叫工具" in message)
    assert "tool=create_order" in step and "arg_keys=item,qty" in step and "'item'" not in step
    skipped = next(message for message in messages if "工具呼叫未執行" in message)
    assert "tool=create_order" in skipped and f"status={status}" in skipped and "duration_ms=" in skipped
def test_retrieval_log_records_query_length_only(monkeypatch, caplog):
    from test_hybrid_retrieval import FakeCrossEncoder, chunk, make_retriever
    documents = [chunk(1, "特休依年資計算"), chunk(2, "病假需附證明")]
    retriever = make_retriever(monkeypatch, documents, documents, documents, FakeCrossEncoder({}, default_relevance=0.9))
    with caplog.at_level(logging.INFO, logger="app.rag.retrievers.hybrid"):
        retriever.rank(SECRET_PROMPT)
    [line] = [record.getMessage() for record in caplog.records if record.getMessage().startswith("Retrieval ")]
    assert f"query_chars={len(SECRET_PROMPT)}" in line and "reranked=2" in line
    assert SECRET_PROMPT not in line
def _rate_limited_app(period: float) -> RateLimitMiddleware:
    app = FastAPI()
    @app.get("/{name}")
    async def ping(name: str):
        return {"ok": True}
    return RateLimitMiddleware(app, calls=1, period=period)
def _rate_lines(stream: io.StringIO):
    return [line for line in stream.getvalue().splitlines() if " - app.core.security - " in line]
@pytest.mark.asyncio
async def test_rate_limit_warns_once_per_window_and_summarizes_blocked_requests(formatted_logs):
    limiter = _rate_limited_app(period=0.3)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=limiter, client=("198.51.100.7", 1)), base_url="http://test") as client:
        statuses = [(await client.get(path)).status_code for path in ("/a", "/a", "/a", "/b")]
        assert statuses == [200, 429, 429, 429]
        assert len(_rate_lines(formatted_logs)) == 1
        await asyncio.sleep(0.5)
    started, summary = _rate_lines(formatted_logs)
    assert "速率限制開始擋下請求" in started and "ip=198.51.100.7" in started and "path=/a" in started and "limit=1" in started
    assert "速率限制視窗結束" in summary and "blocked=3" in summary and "/a×2" in summary and "/b×1" in summary
    assert limiter.blocked_windows == {}
@pytest.mark.asyncio
async def test_stale_rate_limit_window_is_closed_before_a_new_one_starts(formatted_logs):
    limiter = _rate_limited_app(period=60)
    limiter._record_block("198.51.100.8", "/a", 0.0)
    first_window = limiter.blocked_windows["198.51.100.8"]
    limiter._record_block("198.51.100.8", "/a", 10.0)
    limiter._record_block("198.51.100.8", "/b", 61.0)
    current_window = limiter.blocked_windows["198.51.100.8"]
    started, summary, restarted = _rate_lines(formatted_logs)
    assert "blocked=2" in summary and "path=/b" in restarted
    limiter._expire_blocked_window("198.51.100.8", first_window)
    assert limiter.blocked_windows["198.51.100.8"] is current_window
    assert current_window.blocked == 1