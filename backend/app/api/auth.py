from fastapi import APIRouter, Depends, HTTPException, status, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from typing import Any, Dict, Hashable, Optional, Tuple
import asyncio
import contextlib
import logging
import math
import time
from datetime import datetime
logger = logging.getLogger(__name__)
from app.models import User
from app.models.database import get_db
from app.schemas.auth import (
    UserRegister, UserLogin, Token,
    UserProfile, UserUpdate, PasswordChange,
    LoginResponse, MessageResponse,
    EmailConfirmation, NewCredentials, ProfileUpdateResponse,
    RegistrationCompletion, RegistrationEmail
)
from app.crud.crud_user import (
    authenticate_user, create_account, find_login_account,
    get_user_by_id, is_email_taken,
    update_user_password, update_user_email
)
from app.core.jwt_auth import (
    create_token_pair, token_subject, verify_refresh_token,
    get_current_active_user,
    validate_password_strength,
    PasswordManager, RevokedTokenError, TokenManager, revoke_token, resolve_token_user
)
from app.core.config import settings
from app.core.email_links import EmailChange, InvalidEmailLink, read_email_change, read_registration
from app.core.limits import MAX_CONCURRENT_PASSWORD_HASHES
from app.core.login_throttle import (
    Account, FailureTracker, email_changes, login_throttle, registration_attempts, registrations
)
from app.core.request_context import bind_request_user
from app.core.security_logging import log_security_event
from app.core.token_revocation import end_reused_session, end_session, token_hash
from app.services import mailer
REFRESH_COOKIE_NAME = "refresh_token"
REFRESH_COOKIE_PATH = "/api/auth"
router = APIRouter(prefix="/api/auth", tags=["Authentication"])
security = HTTPBearer()
_password_hash_slots = asyncio.Semaphore(MAX_CONCURRENT_PASSWORD_HASHES)
async def _run_password_work(func, *args):
    async with _password_hash_slots:
        return await asyncio.to_thread(func, *args)
def _get_cookie_samesite() -> str:
    return settings.COOKIE_SAMESITE or "lax"
def _client_address(request: Request) -> Optional[str]:
    return request.client.host if request.client else None
def _too_many_attempts(detail: str, retry_after: float) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=detail,
        headers={"Retry-After": str(math.ceil(retry_after))},
    )
def _reject_if_throttled(
    request: Request, account: Account, address: Optional[str], detail: str = "登入失敗次數過多，請稍後再試"
) -> None:
    retry_after = login_throttle.retry_after(account, address)
    if retry_after:
        log_security_event("LOGIN_THROTTLED", request=request, details={"retry_after": retry_after}, severity="WARNING")
        raise _too_many_attempts(detail, retry_after)
def _count_attempt(attempts: FailureTracker, source: Hashable) -> None:
    now = time.monotonic()
    retry_after = attempts.retry_after(source, now)
    if retry_after:
        raise _too_many_attempts("嘗試次數過多，請稍後再試", retry_after)
    attempts.record_failure(source, now)
def _invalid_email_link() -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="連結無效或已過期，請重新申請")
def _password_changed_elsewhere() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="密碼已在其他地方變更，請重新登入",
        headers={"WWW-Authenticate": "Bearer"},
    )
async def _verify_current_password(request: Request, db: Session, user_id: int, password: str, failure_event: str) -> str:
    verified_hash = db.query(User.hashed_password).filter(User.id == user_id).scalar()
    db.rollback()

    if not verified_hash:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="使用者不存在"
        )

    address = _client_address(request)
    throttled_detail = "密碼錯誤次數過多，請稍後再試"
    _reject_if_throttled(request, user_id, address, throttled_detail)
    async with _password_hash_slots:
        _reject_if_throttled(request, user_id, address, throttled_detail)
        if not await asyncio.to_thread(PasswordManager.verify_password, password, verified_hash):
            locked = login_throttle.record_failure(user_id, address)
            log_security_event(failure_event, request=request, user_id=user_id, details={
                "reason": "目前的密碼錯誤",
                "locked": locked
            }, severity="WARNING" if locked else "INFO")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="目前的密碼錯誤"
            )
    login_throttle.record_success(user_id, address)
    return verified_hash
def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(key=REFRESH_COOKIE_NAME, path=REFRESH_COOKIE_PATH)
def _set_refresh_cookie(response: Response, refresh_token: str) -> None:
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=_get_cookie_samesite(),
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        path=REFRESH_COOKIE_PATH,
    )
@router.get("/registration")
async def get_registration_status():
    return {"enabled": settings.ALLOW_REGISTRATION, "email_verification": settings.EMAIL_ENABLED}
def _require_open_registration(request: Request) -> None:
    if not settings.ALLOW_REGISTRATION:
        log_security_event("REGISTER_REJECTED", request=request, details={"reason": "未開放註冊"})
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="目前不開放註冊，請聯絡管理員建立帳號"
        )
async def _register_account(
    request: Request,
    response: Response,
    db: Session,
    credentials: NewCredentials,
    email: str,
    email_verified_at: Optional[datetime] = None
) -> LoginResponse:
    username = credentials.username

    is_valid, error_msg = validate_password_strength(credentials.password)
    if not is_valid:
        log_security_event("REGISTER_FAILED", request=request, details={"username": username, "reason": error_msg})
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=error_msg
        )

    _count_attempt(registrations, _client_address(request))
    if email_verified_at:
        _count_attempt(registration_attempts, email.lower())

    try:
        try:
            new_user = await _run_password_work(
                create_account, db, username, email, credentials.password, False, email_verified_at
            )
        except ValueError as e:
            log_security_event("REGISTER_FAILED", request=request, details={"username": username, "reason": str(e)})
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

        tokens = create_token_pair(token_subject(new_user))

        _set_refresh_cookie(response, tokens["refresh_token"])
        
        log_security_event("USER_REGISTERED", request=request, user_id=new_user.id, details={
            "username": new_user.username
        })
        
        return LoginResponse(
            user=UserProfile.model_validate(new_user),
            tokens=Token(
                access_token=tokens["access_token"],
                token_type=tokens["token_type"],
                refresh_token=""
            ),
            message="註冊成功"
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger = logging.getLogger(__name__)
        logger.exception("使用者註冊失敗")
        log_security_event("REGISTER_ERROR", request=request, details={"error": "internal_error"})
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="註冊失敗: 內部錯誤，請聯絡系統管理員"
        )
@router.post("/register", response_model=LoginResponse, status_code=status.HTTP_201_CREATED)
async def register(
    user_data: UserRegister,
    request: Request,
    response: Response,
    db: Session = Depends(get_db)
):
    _require_open_registration(request)
    if settings.EMAIL_ENABLED:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="請先驗證電子郵件，再建立帳號")
    return await _register_account(request, response, db, user_data, user_data.email)
@router.post("/register/email", response_model=MessageResponse, status_code=status.HTTP_202_ACCEPTED)
async def request_registration_email(data: RegistrationEmail, request: Request):
    _require_open_registration(request)
    if not settings.EMAIL_ENABLED:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="目前沒有啟用寄信，請直接註冊")
    _count_attempt(registrations, ("email", _client_address(request)))
    mailer.send_registration_letter(data.email)
    log_security_event("REGISTER_EMAIL_REQUESTED", request=request)
    return MessageResponse(message="驗證信已寄出，請開啟信中的連結完成註冊")
@router.post("/register/complete", response_model=LoginResponse, status_code=status.HTTP_201_CREATED)
async def complete_registration(
    data: RegistrationCompletion,
    request: Request,
    response: Response,
    db: Session = Depends(get_db)
):
    _require_open_registration(request)
    try:
        email = read_registration(data.token)
    except InvalidEmailLink:
        raise _invalid_email_link()
    return await _register_account(request, response, db, data, email, datetime.utcnow())
@router.post("/login", response_model=LoginResponse)
async def login(
    credentials: UserLogin,
    request: Request,
    response: Response,
    db: Session = Depends(get_db)
):
    address = _client_address(request)
    account = await asyncio.to_thread(find_login_account, db, credentials.username)
    account_key = account.id if account else credentials.username
    _reject_if_throttled(request, account_key, address)
    async with _password_hash_slots:
        _reject_if_throttled(request, account_key, address)
        user = await asyncio.to_thread(authenticate_user, db, credentials.username, credentials.password)
        if not user:
            locked = login_throttle.record_failure(account_key, address)
            log_security_event("LOGIN_FAILED", request=request, details={
                "username": account.username if account else None,
                "known_account": account is not None,
                "reason": "無效的憑證",
                "locked": locked
            }, severity="WARNING" if locked else "INFO")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="使用者名稱或密碼錯誤",
                headers={"WWW-Authenticate": "Bearer"},
            )
    bind_request_user(user.id)
    login_throttle.record_success(user.id, address)

    tokens = create_token_pair(token_subject(user))

    _set_refresh_cookie(response, tokens["refresh_token"])
    
    log_security_event("USER_LOGIN", request=request, user_id=user.id, details={
        "username": user.username
    })
    
    return LoginResponse(
        user=UserProfile.model_validate(user),
        tokens=Token(
            access_token=tokens["access_token"],
            token_type=tokens["token_type"],
            refresh_token=""
        ),
        message="登入成功"
    )
def _session_id(payload: Dict[str, Any], refresh_token: str) -> str:
    return payload.get("sid") or token_hash(refresh_token)
def _rotate_refresh_token(db: Session, request: Request, token: str) -> Tuple[int, Dict[str, str]]:
    try:
        payload = verify_refresh_token(db, token)
        subject = token_subject(resolve_token_user(db, payload))
        tokens = create_token_pair(subject, _session_id(payload, token))
        if not revoke_token(db, token):
            raise RevokedTokenError()
        return subject["user_id"], tokens
    except RevokedTokenError:
        payload = TokenManager.decode_token_ignoring_expiry(token)
        session_ended = end_reused_session(db, token, _session_id(payload, token))
        log_security_event("REFRESH_TOKEN_REUSED", request=request, user_id=int(payload["sub"]), details={
            "session_ended": session_ended
        }, severity="WARNING")
        raise
@router.post("/refresh", response_model=Token)
async def refresh_token(
    request: Request,
    response: Response,
    db: Session = Depends(get_db)
):
    try:
        refresh_token_value = request.cookies.get(REFRESH_COOKIE_NAME)
        
        if not refresh_token_value:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="找不到重新整理權杖"
            )
        
        user_id, tokens = _rotate_refresh_token(db, request, refresh_token_value)
        _set_refresh_cookie(response, tokens["refresh_token"])
        
        log_security_event("TOKEN_REFRESHED", request=request, user_id=user_id)
        
        return Token(
            access_token=tokens["access_token"],
            token_type=tokens["token_type"],
            refresh_token=""
        )
        
    except HTTPException:
        raise
    except Exception as e:
        log_security_event("TOKEN_REFRESH_ERROR", request=request, details={"error": str(e)})
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="伺服器暫時無法更新登入狀態，請稍後再試"
        )
@router.get("/me", response_model=UserProfile)
async def get_current_user_profile(
    user: dict = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    user = get_user_by_id(db, user["user_id"])
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="使用者不存在"
        )
    
    return UserProfile.model_validate(user)
def _change_email(request: Request, db: Session, account: User, email: str, verified_at: Optional[datetime]) -> User:
    user_id = account.id
    email_taken = HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="該電子郵件已被使用")
    if is_email_taken(db, email, except_user_id=user_id):
        raise email_taken
    try:
        changed = update_user_email(db, account, email, verified_at)
    except IntegrityError:
        db.rollback()
        raise email_taken
    if not changed:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="帳號資料已在其他地方變更，請重新整理後再試")
    log_security_event("USER_EMAIL_UPDATED", request=request, user_id=user_id)
    return get_user_by_id(db, user_id)
def _profile_update(account: User, verification_sent: bool) -> ProfileUpdateResponse:
    return ProfileUpdateResponse(**UserProfile.model_validate(account).model_dump(), verification_sent=verification_sent)
@router.put("/me", response_model=ProfileUpdateResponse)
async def update_current_user_profile(
    user_update: UserUpdate,
    request: Request,
    user: dict = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    user_id = user["user_id"]
    account = get_user_by_id(db, user_id)

    if not account:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="使用者不存在"
        )

    email = user_update.email
    if not email or (email == account.email and account.email_verified is not False):
        return _profile_update(account, verification_sent=False)
    if not user_update.current_password:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="請輸入目前的密碼")

    verified_hash = await _verify_current_password(request, db, user_id, user_update.current_password, "EMAIL_CHANGE_FAILED")
    _count_attempt(email_changes, user_id)
    account = get_user_by_id(db, user_id)
    if not account or account.hashed_password != verified_hash:
        raise _password_changed_elsewhere()

    if not settings.EMAIL_ENABLED:
        return _profile_update(_change_email(request, db, account, email, None), verification_sent=False)
    mailer.send_confirmation_letter(account.username, EmailChange.for_account(account, email))
    log_security_event("USER_EMAIL_CHANGE_REQUESTED", request=request, user_id=user_id)
    return _profile_update(account, verification_sent=True)
@router.post("/me/email/confirm", response_model=UserProfile)
async def confirm_email(
    data: EmailConfirmation,
    request: Request,
    user: dict = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    try:
        change = read_email_change(data.token)
    except InvalidEmailLink:
        raise _invalid_email_link()
    if change.user_id != user["user_id"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="這個連結屬於另一個帳號，請用申請的帳號登入後再開啟"
        )
    account = get_user_by_id(db, change.user_id)
    if not account or change != EmailChange.for_account(account, change.email):
        raise _invalid_email_link()
    account = _change_email(request, db, account, change.email, datetime.utcnow())
    if change.email != change.previous:
        mailer.send_changed_notice(account.username, change.previous)
    return UserProfile.model_validate(account)
@router.post("/change-password", response_model=MessageResponse)
async def change_password(
    password_data: PasswordChange,
    request: Request,
    response: Response,
    user: dict = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    user_id = user["user_id"]
    verified_hash = await _verify_current_password(request, db, user_id, password_data.current_password, "PASSWORD_CHANGE_FAILED")

    is_valid, error_msg = validate_password_strength(password_data.new_password)
    if not is_valid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=error_msg
        )
    
    if not await _run_password_work(update_user_password, db, user_id, password_data.new_password, verified_hash):
        raise _password_changed_elsewhere()
    _clear_refresh_cookie(response)
    log_security_event("PASSWORD_CHANGED", request=request, user_id=user_id)

    return MessageResponse(message="密碼修改成功，所有裝置都需要以新密碼重新登入")
@router.post("/logout", response_model=MessageResponse)
async def logout(
    request: Request,
    response: Response,
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
):
    payload = TokenManager.decode_token_ignoring_expiry(credentials.credentials)
    if not TokenManager.verify_token_type(payload, "access"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="權杖類型無效",
            headers={"WWW-Authenticate": "Bearer"},
        )
    revoked = [revoke_token(db, credentials.credentials)]
    session_ids = {payload.get("sid")}
    refresh_token_value = request.cookies.get(REFRESH_COOKIE_NAME)
    if refresh_token_value:
        with contextlib.suppress(HTTPException):
            session_ids.add(_session_id(TokenManager.decode_token_ignoring_expiry(refresh_token_value), refresh_token_value))
        revoked.append(revoke_token(db, refresh_token_value))
    revoked += [end_session(db, session_id) for session_id in session_ids if session_id]
    _clear_refresh_cookie(response)
    if any(revoked):
        log_security_event("USER_LOGOUT", request=request, user_id=int(payload["sub"]))
    return MessageResponse(message="登出成功")
@router.post("/validate-token", response_model=MessageResponse)
async def validate_token(
    user: dict = Depends(get_current_active_user)
):
    return MessageResponse(message="權杖有效")