import asyncio
import json
from collections import Counter
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, Mapping, Optional
from fastapi import HTTPException, Request
from python_multipart.multipart import parse_options_header
from app.core.config import settings
from app.core.limits import (
    JSON_ITEM_BYTES,
    LARGE_BODY_GRACE_SECONDS,
    LARGE_BODY_MIN_BYTES_PER_SECOND,
    MAX_CHAT_REQUEST_BODY_BYTES,
    MAX_FILES_PER_UPLOAD,
    MAX_HELD_CHAT_BODY_BYTES,
    MAX_HELD_CHAT_BODY_BYTES_PER_USER,
    MAX_REQUEST_BODY_BYTES,
    MAX_SKILL_ARCHIVE_BYTES,
    MAX_SKILL_UNCOMPRESSED_BYTES,
    MIB,
)
from app.core.security_logging import log_security_event
@dataclass(frozen=True)
class LargeBodyRoute:
    limit: int
    admin_only: bool
LARGE_BODY_ROUTES: Dict[str, LargeBodyRoute] = {
    "/api/chat/send": LargeBodyRoute(limit=MAX_CHAT_REQUEST_BODY_BYTES, admin_only=False),
    "/api/documents/upload": LargeBodyRoute(
        limit=MAX_FILES_PER_UPLOAD * settings.MAX_FILE_SIZE_MB * MIB + 1 * MIB, admin_only=True
    ),
    "/api/skills/upload": LargeBodyRoute(limit=MAX_SKILL_ARCHIVE_BYTES + 1 * MIB, admin_only=True),
    "/api/skills/upload-folder": LargeBodyRoute(limit=MAX_SKILL_UNCOMPRESSED_BYTES + 1 * MIB, admin_only=True),
}
TOO_LARGE_DETAIL = "請求內容超過大小上限"
def _has_unsupported_form_charset(content_type: bytes) -> bool:
    media_type, options = parse_options_header(content_type)
    return media_type == b"multipart/form-data" and options.get(b"charset", b"utf-8").lower() not in (b"utf-8", b"utf8")
def _access_token_user(headers: Dict[bytes, bytes]) -> Optional[Dict[str, Any]]:
    authorization = headers.get(b"authorization", b"").decode("latin-1")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None
    from app.core.jwt_auth import user_for_access_token
    from app.models import database
    with database.SessionLocal() as db:
        try:
            user = user_for_access_token(db, token)
        except HTTPException:
            return None
        return {"user_id": user.id, "is_admin": bool(user.is_admin)}
def _parsed_size(body: bytes) -> int:
    return len(body) + JSON_ITEM_BYTES * sum(body.count(mark) for mark in (b",", b"[", b"{"))
class RequestBodyLimitMiddleware:
    def __init__(self, app):
        self.app = app
        self._held_bytes: "Counter[int]" = Counter()
    def _check_room(self, user_id: int, held: int, more: int) -> None:
        if held + more > MAX_HELD_CHAT_BODY_BYTES_PER_USER:
            raise HTTPException(status_code=413, detail=TOO_LARGE_DETAIL)
        total_is_full = held + more > MAX_REQUEST_BODY_BYTES and self._held_bytes.total() + more > MAX_HELD_CHAT_BODY_BYTES
        if total_is_full or self._held_bytes[user_id] + more > MAX_HELD_CHAT_BODY_BYTES_PER_USER:
            raise HTTPException(status_code=429, detail="同時傳送的大型內容過多，請稍後再試", headers={"Retry-After": "5"})
    async def __call__(self, scope, receive: Callable[[], Awaitable[dict]], send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        raw_headers = scope.get("headers") or []
        if any(name == b"content-type" and _has_unsupported_form_charset(value) for name, value in raw_headers):
            await _send_error(send, 400, "表單只接受 UTF-8 編碼")
            return
        headers = dict(raw_headers)
        route = LARGE_BODY_ROUTES.get(scope.get("path", "").rstrip("/"))
        user = await asyncio.to_thread(_access_token_user, headers) if route else None
        if route and user is None:
            await _send_error(send, 401, "需要有效的登入", {"WWW-Authenticate": "Bearer"})
            return
        if route and route.admin_only and not user["is_admin"]:
            log_security_event("ADMIN_ACCESS_DENIED", request=Request(scope), user_id=user["user_id"], severity="WARNING")
            await _send_error(send, 403, "需要管理員權限")
            return
        limit = route.limit if route else MAX_REQUEST_BODY_BYTES
        content_length = headers.get(b"content-length")
        if content_length is not None:
            try:
                declared = int(content_length)
            except ValueError:
                declared = -1
            if declared < 0 or declared > limit:
                await _send_error(send, 413, TOO_LARGE_DETAIL)
                return
            limit = declared
        counted_user = user["user_id"] if route and not route.admin_only else None
        deadline = None
        if route:
            deadline = asyncio.get_running_loop().time() + LARGE_BODY_GRACE_SECONDS + limit / LARGE_BODY_MIN_BYTES_PER_SECOND
        received = 0
        held = 0
        response_started = False
        async def limited_receive() -> dict:
            nonlocal received, held, deadline
            try:
                async with asyncio.timeout_at(deadline):
                    message = await receive()
            except TimeoutError:
                raise HTTPException(status_code=408, detail="上傳時間過長，請檢查網路後再試")
            if message["type"] == "http.request":
                body = message.get("body", b"")
                received += len(body)
                if received > limit:
                    raise HTTPException(status_code=413, detail=TOO_LARGE_DETAIL)
                if counted_user is not None:
                    size = _parsed_size(body)
                    self._check_room(counted_user, held, size)
                    self._held_bytes[counted_user] += size
                    held += size
            if not message.get("more_body"):
                deadline = None
            return message
        async def tracking_send(message: dict) -> None:
            nonlocal response_started
            response_started = response_started or message["type"] == "http.response.start"
            await send(message)
        try:
            if counted_user is not None and content_length is not None:
                self._check_room(counted_user, 0, limit)
            await self.app(scope, limited_receive, tracking_send)
        except HTTPException as exc:
            if response_started:
                raise
            await _send_error(send, exc.status_code, exc.detail, exc.headers)
        finally:
            self._held_bytes[counted_user] -= held
            self._held_bytes += Counter()
async def _send_error(send, status: int, detail: str, extra_headers: Optional[Mapping[str, str]] = None) -> None:
    body = json.dumps({"detail": detail}, ensure_ascii=False).encode("utf-8")
    await send({
        "type": "http.response.start",
        "status": status,
        "headers": [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode()),
            (b"connection", b"close"),
            *((name.lower().encode(), value.encode()) for name, value in (extra_headers or {}).items()),
        ],
    })
    await send({"type": "http.response.body", "body": body})