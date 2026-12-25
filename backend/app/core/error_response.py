import logging
import uuid
from typing import Any, Dict
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from app.core.limits import MAX_REPORTED_VALIDATION_ERRORS, MAX_VALIDATION_MESSAGE_CHARS
from app.core.request_context import current_request_id
unhandled_logger = logging.getLogger(__name__)
GENERIC_ERROR_MESSAGE = "伺服器內部錯誤，請聯絡系統管理員並提供錯誤代碼"
class SafeClientError(ValueError):
    pass
def log_and_get_error_id(
    logger: logging.Logger,
    context: str,
    exc: BaseException,
    level: int = logging.ERROR,
) -> str:
    error_id = uuid.uuid4().hex[:12]
    logger.log(level, "[%s] %s", error_id, context, exc_info=exc)
    return error_id
def format_client_error(error_id: str) -> str:
    return f"{GENERIC_ERROR_MESSAGE}（錯誤代碼：{error_id}）"
def format_ssrf_rejection(error_id: str) -> str:
    return (
        "SSRF 防護拒絕連線：網址或其轉址目標未通過安全檢查，完整原因記錄於伺服器日誌"
        f"（錯誤代碼：{error_id}）"
    )
def build_error_payload(
    logger: logging.Logger,
    context: str,
    exc: BaseException,
    level: int = logging.ERROR,
) -> Dict[str, Any]:
    error_id = log_and_get_error_id(logger, context, exc, level)
    return {"detail": format_client_error(error_id), "error_id": error_id, "request_id": current_request_id()}
async def invalid_request_response(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": [
        {
            "type": error["type"],
            "loc": [part if isinstance(part, int) else str(part)[:MAX_VALIDATION_MESSAGE_CHARS] for part in error["loc"]],
            "msg": error["msg"][:MAX_VALIDATION_MESSAGE_CHARS],
        }
        for error in exc.errors()[:MAX_REPORTED_VALIDATION_ERRORS]
    ]})
class UnhandledErrorMiddleware:
    def __init__(self, app: ASGIApp):
        self.app = app
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        response_started = False
        async def tracking_send(message: Message) -> None:
            nonlocal response_started
            response_started = response_started or message["type"] == "http.response.start"
            await send(message)
        try:
            await self.app(scope, receive, tracking_send)
        except HTTPException:
            raise
        except Exception as exc:
            if response_started:
                raise
            payload = build_error_payload(unhandled_logger, "未處理的例外", exc)
            await JSONResponse(payload, status_code=500)(scope, receive, send)