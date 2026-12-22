
import logging
import json
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from logging.handlers import RotatingFileHandler
from datetime import datetime
from typing import Optional, Dict, Any, List, Set, Tuple
from fastapi import Request
import h11
import os
from app.core.config import settings
from app.core.limits import (
    LOG_FILE_BACKUP_COUNT,
    LOG_FILE_MAX_BYTES,
    MALFORMED_REQUEST_LOG_INTERVAL_SECONDS,
    MAX_LOG_FIELD_CHARS,
    MAX_REPEATED_EVENT_TARGETS,
    MAX_TRACKED_ADDRESSES,
    REPEATED_EVENT_WINDOW_SECONDS,
)
from app.core.request_context import current_request_id
LOG_FORMAT = '%(asctime)s - %(name)s - %(levelname)s - [%(request_id)s] %(message)s'
LOG_DATE_FORMAT = '%Y-%m-%d %H:%M:%S'
CONTROL_CHARACTER_ESCAPES = {code: f"\\u{code:04x}" for code in (*range(0x20), *range(0x7F, 0xA0), 0x2028, 0x2029)}
CONTROL_CHARACTER_ESCAPES.update({ord("\t"): "\\t", ord("\n"): "\\n", ord("\r"): "\\r"})
TRACEBACK_LINE_PREFIX = "    | "
UVICORN_INVALID_REQUEST_MESSAGE = "Invalid HTTP request received."
MALFORMED_REQUEST_LOGGERS = ("uvicorn.error", "asyncio")
REPEATABLE_EVENTS = frozenset({
    "ADMIN_ACCESS_DENIED",
    "LOGIN_THROTTLED",
    "PASSWORD_CHANGE_FAILED",
    "REFRESH_TOKEN_REUSED",
    "REGISTER_FAILED",
    "REGISTER_REJECTED",
    "TOKEN_REFRESHED",
    "TOKEN_REFRESH_ERROR",
})
class SingleLineMessageFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        if not hasattr(record, "request_id"):
            record.request_id = current_request_id()
        message, *traceback_lines = super().format(record).split("\n")
        return "\n".join([message, *(TRACEBACK_LINE_PREFIX + line.translate(CONTROL_CHARACTER_ESCAPES) for line in traceback_lines)])
    def formatMessage(self, record: logging.LogRecord) -> str:
        return super().formatMessage(record).translate(CONTROL_CHARACTER_ESCAPES)
class MalformedRequestLogFilter(logging.Filter):
    def __init__(self) -> None:
        super().__init__()
        self._quiet_until = float("-inf")
    def filter(self, record: logging.LogRecord) -> bool:
        error = record.exc_info[1] if record.exc_info else None
        if record.getMessage() != UVICORN_INVALID_REQUEST_MESSAGE and not isinstance(error, h11.ProtocolError):
            return True
        now = time.monotonic()
        if now < self._quiet_until:
            return False
        self._quiet_until = now + MALFORMED_REQUEST_LOG_INTERVAL_SECONDS
        record.exc_info = None
        return True
def limit_malformed_request_logs() -> None:
    malformed_requests = MalformedRequestLogFilter()
    for name in MALFORMED_REQUEST_LOGGERS:
        logging.getLogger(name).addFilter(malformed_requests)
def log_formatter() -> SingleLineMessageFormatter:
    return SingleLineMessageFormatter(LOG_FORMAT, datefmt=LOG_DATE_FORMAT)
def configure_log_handler(handler: logging.Handler) -> logging.Handler:
    handler.setLevel(settings.LOG_LEVEL)
    handler.setFormatter(log_formatter())
    return handler
def rotating_log_file_handler(filename: str) -> RotatingFileHandler:
    os.makedirs(settings.LOG_DIR, exist_ok=True)
    return RotatingFileHandler(
        os.path.join(settings.LOG_DIR, filename), maxBytes=LOG_FILE_MAX_BYTES, backupCount=LOG_FILE_BACKUP_COUNT, encoding='utf-8', delay=True
    )
security_logger = logging.getLogger("security")
security_logger.setLevel(logging.INFO)
security_logger.propagate = False
_security_handler_lock = threading.Lock()
def security_file_handlers() -> list[RotatingFileHandler]:
    return [h for h in security_logger.handlers if isinstance(h, RotatingFileHandler)]
def ensure_security_log_handler() -> None:
    with _security_handler_lock:
        if security_file_handlers():
            return
        file_handler = rotating_log_file_handler("security.log")
        file_handler.setLevel(logging.INFO)
        file_handler.setFormatter(log_formatter())
        security_logger.addHandler(file_handler)
import re
SENSITIVE_KEYS = {
    "password",
    "pass",
    "passwd",
    "secret",
    "token",
    "access_token",
    "refresh_token",
    "api_key",
    "apikey",
    "authorization",
    "auth",
    "cred",
    "credentials",
    "private_key",
    "ssn",
    "card_number",
    "credit_card",
    "cookie",
}
SENSITIVE_JSON_RE = re.compile(
    r'(?i)("(?:password|passwd|pass|secret|token|access_token|refresh_token|api_key|apikey|authorization|auth|credentials|cred|private_key)"\s*:\s*)"[^"]*"',
)
def truncate_log_value(value: Any) -> Any:
    if isinstance(value, str) and len(value) > MAX_LOG_FIELD_CHARS:
        return value[:MAX_LOG_FIELD_CHARS] + f"…(+{len(value) - MAX_LOG_FIELD_CHARS})"
    if isinstance(value, dict):
        return {truncate_log_value(k): truncate_log_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [truncate_log_value(item) for item in value]
    return value
def log_fields(**fields: Any) -> str:
    parts = []
    for key, value in fields.items():
        if value is None:
            continue
        text = truncate_log_value(str(value))
        if not text or any(ch.isspace() or ch in '"=' for ch in text):
            text = json.dumps(text, ensure_ascii=False)
        parts.append(f"{key}={text}")
    return " ".join(parts)
def sanitize_sensitive_data(data: Any) -> Any:
    if isinstance(data, dict):
        sanitized = {}
        for key, value in data.items():
            key_str = str(key)
            key_lower = key_str.lower()
            if any(s in key_lower for s in SENSITIVE_KEYS):
                sanitized[key_str] = "[REDACTED]"
            else:
                sanitized[key_str] = sanitize_sensitive_data(value)
        return sanitized
    elif isinstance(data, list):
        return [sanitize_sensitive_data(item) for item in data]
    elif isinstance(data, tuple):
        return tuple(sanitize_sensitive_data(item) for item in data)
    return data
@dataclass
class _EventWindow:
    entry: Dict[str, Any]
    started: float
    targets: Set[Tuple[Any, ...]] = field(default_factory=set)
    repeated: int = 0
    last_seen: str = ""
class RepeatedEvents:
    def __init__(self) -> None:
        self._windows: "OrderedDict[Tuple[Any, ...], _EventWindow]" = OrderedDict()
        self._lock = threading.Lock()
    @staticmethod
    def _summary(window: _EventWindow) -> Dict[str, Any]:
        source = {key: window.entry[key] for key in ("event_type", "severity", "user_id", "client_ip") if key in window.entry}
        return {"timestamp": window.last_seen, **source, "details": {"repeated": window.repeated, "first_seen": window.entry["timestamp"]}}
    def close_windows(self, started_before: float) -> List[Dict[str, Any]]:
        closed = []
        with self._lock:
            while self._windows:
                oldest = next(iter(self._windows.values()))
                if oldest.started > started_before and len(self._windows) <= MAX_TRACKED_ADDRESSES:
                    break
                closed.append(self._windows.popitem(last=False)[1])
        return [self._summary(window) for window in closed if window.repeated]
    def should_write(self, entry: Dict[str, Any], now: float) -> bool:
        details = entry.get("details") or {}
        source = entry["user_id"] if entry["user_id"] is not None else entry.get("client_ip")
        target = (entry.get("path"), details.get("username"), details.get("email"))
        with self._lock:
            window = self._windows.setdefault((entry["event_type"], source), _EventWindow(entry, now))
            if target not in window.targets and len(window.targets) < MAX_REPEATED_EVENT_TARGETS:
                window.targets.add(target)
                return True
            window.repeated += 1
            window.last_seen = entry["timestamp"]
            return False
repeated_events = RepeatedEvents()
def flush_repeated_events(started_before: float = float("inf")) -> None:
    for summary in repeated_events.close_windows(started_before):
        _write_security_entry(summary)
def _write_security_entry(entry: Dict[str, Any]) -> None:
    sanitized_entry = truncate_log_value(sanitize_sensitive_data(entry))
    log_message = json.dumps(sanitized_entry, ensure_ascii=False)
    log_message = SENSITIVE_JSON_RE.sub(r'\1"[REDACTED]"', log_message)
    ensure_security_log_handler()
    security_logger.log(logging.getLevelNamesMapping()[entry["severity"]], log_message)
def log_security_event(
    event_type: str,
    request: Optional[Request] = None,
    user_id: Optional[int] = None,
    details: Optional[Dict[str, Any]] = None,
    severity: str = "INFO"
):
    log_entry = {
        "timestamp": datetime.utcnow().isoformat(),
        "event_type": event_type,
        "severity": severity,
        "user_id": user_id,
        "request_id": current_request_id(),
    }
    
    if request:
        log_entry.update({
            "client_ip": request.client.host if request.client else "unknown",
            "method": request.method,
            "path": request.url.path,
            "user_agent": request.headers.get("user-agent", "unknown"),
        })
    
    if details:
        log_entry["details"] = details
    
    now = time.monotonic()
    flush_repeated_events(now - REPEATED_EVENT_WINDOW_SECONDS)
    if event_type not in REPEATABLE_EVENTS or repeated_events.should_write(log_entry, now):
        _write_security_entry(log_entry)