from fastapi import APIRouter, Depends, HTTPException, status, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
from typing import Optional
import asyncio
import logging
logger = logging.getLogger(__name__)
from app.models.database import get_db
from app.schemas.auth import (
    UserRegister, UserLogin, Token,
    UserProfile, UserUpdate, PasswordChange,
    LoginResponse, MessageResponse
)
from app.crud.crud_user import (
    get_user_by_username, get_user_by_email,
    get_user_by_username_or_email,
    create_user, authenticate_user,
    update_user_password, update_user_email,
    update_user_last_login, get_user_by_id
)
from app.core.jwt_auth import (
    create_token_pair, verify_refresh_token,
    get_current_active_user,
    validate_password_strength,
    PasswordManager, RevokedTokenError, TokenManager, revoke_token, resolve_token_user
)
from app.core.config import settings
from app.core.limits import MAX_CONCURRENT_PASSWORD_HASHES
from app.core.login_throttle import login_throttle
from app.core.request_context import bind_request_user
from app.core.security_logging import log_security_event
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
def _reject_if_throttled(request: Request, username: str, address: Optional[str]) -> None:
    retry_after = login_throttle.retry_after(username, address)
    if retry_after:
        log_security_event("LOGIN_THROTTLED", request=request, details={"retry_after": retry_after}, severity="WARNING")
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="登入失敗次數過多，請稍後再試",
            headers={"Retry-After": str(retry_after)},
        )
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
    return {"enabled": settings.ALLOW_REGISTRATION}
@router.post("/register", response_model=LoginResponse, status_code=status.HTTP_201_CREATED)
async def register(
    user_data: UserRegister,
    request: Request,
    response: Response,
    db: Session = Depends(get_db)
):
    if not settings.ALLOW_REGISTRATION:
        log_security_event("REGISTER_REJECTED", request=request, details={"reason": "未開放註冊"})
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="目前不開放註冊，請聯絡管理員建立帳號"
        )
    username = user_data.username
    if get_user_by_username(db, username):
        log_security_event("REGISTER_FAILED", request=request, details={"username": username, "reason": "使用者名稱已存在"})
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="使用者名稱已被使用"
        )
    
    if get_user_by_email(db, user_data.email):
        log_security_event("REGISTER_FAILED", request=request, details={"email": user_data.email, "reason": "電子郵件已存在"})
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="電子郵件已被使用"
        )
    
    is_valid, error_msg = validate_password_strength(user_data.password)
    if not is_valid:
        log_security_event("REGISTER_FAILED", request=request, details={"username": username, "reason": error_msg})
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=error_msg
        )
    
    try:
        new_user = await _run_password_work(
            lambda: create_user(
                db=db,
                username=username,
                email=user_data.email,
                password=user_data.password,
                role="user",
                is_admin=False
            )
        )
        
        tokens = create_token_pair({
            "user_id": new_user.id,
            "username": new_user.username,
            "email": new_user.email,
            "role": new_user.role,
            "is_admin": new_user.is_admin
        })
        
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
        
    except Exception as e:
        logger = logging.getLogger(__name__)
        logger.exception("使用者註冊失敗")
        log_security_event("REGISTER_ERROR", request=request, details={"error": "internal_error"})
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="註冊失敗: 內部錯誤，請聯絡系統管理員"
        )
@router.post("/login", response_model=LoginResponse)
async def login(
    credentials: UserLogin,
    request: Request,
    response: Response,
    db: Session = Depends(get_db)
):
    address = _client_address(request)
    _reject_if_throttled(request, credentials.username, address)
    async with _password_hash_slots:
        _reject_if_throttled(request, credentials.username, address)
        user = await asyncio.to_thread(authenticate_user, db, credentials.username, credentials.password)
        if not user:
            locked = login_throttle.record_failure(credentials.username, address)
            account = get_user_by_username_or_email(db, credentials.username)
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
    login_throttle.record_success(credentials.username)
    update_user_last_login(db, user.id)
    
    tokens = create_token_pair({
        "user_id": user.id,
        "username": user.username,
        "email": user.email,
        "role": user.role,
        "is_admin": user.is_admin
    })
    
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
        
        payload = verify_refresh_token(db, refresh_token_value)
        user = resolve_token_user(db, payload)
        if not revoke_token(db, refresh_token_value):
            raise RevokedTokenError()
        tokens = create_token_pair({
            "user_id": user.id,
            "username": user.username,
            "email": user.email,
            "role": user.role,
            "is_admin": user.is_admin
        })
        
        _set_refresh_cookie(response, tokens["refresh_token"])
        
        log_security_event("TOKEN_REFRESHED", request=request, user_id=user.id)
        
        return Token(
            access_token=tokens["access_token"],
            token_type=tokens["token_type"],
            refresh_token=""
        )
        
    except RevokedTokenError:
        owner = TokenManager.decode_token_ignoring_expiry(refresh_token_value)["sub"]
        log_security_event("REFRESH_TOKEN_REUSED", request=request, user_id=int(owner), severity="WARNING")
        raise
    except HTTPException:
        raise
    except Exception as e:
        log_security_event("TOKEN_REFRESH_ERROR", request=request, details={"error": str(e)})
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="重新整理權杖失敗"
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
@router.put("/me", response_model=UserProfile)
async def update_current_user_profile(
    user_update: UserUpdate,
    request: Request,
    user: dict = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    user_obj = get_user_by_id(db, user["user_id"])
    
    if not user_obj:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="使用者不存在"
        )
    
    if user_update.email:
        existing_user = get_user_by_email(db, user_update.email)
        if existing_user and existing_user.id != user_obj.id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="該電子郵件已被使用"
            )
        update_user_email(db, user_obj.id, user_update.email)
        log_security_event("USER_EMAIL_UPDATED", request=request, user_id=user_obj.id)
    
    user_obj = get_user_by_id(db, user_obj.id)
    return UserProfile.model_validate(user_obj)
@router.post("/change-password", response_model=MessageResponse)
async def change_password(
    password_data: PasswordChange,
    request: Request,
    response: Response,
    user: dict = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    user_obj = get_user_by_id(db, user["user_id"])
    
    if not user_obj:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="使用者不存在"
        )
    
    if not await _run_password_work(PasswordManager.verify_password, password_data.current_password, user_obj.hashed_password):
        log_security_event("PASSWORD_CHANGE_FAILED", request=request, user_id=user_obj.id, details={
            "reason": "目前的密碼錯誤"
        })
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="目前的密碼錯誤"
        )
    
    is_valid, error_msg = validate_password_strength(password_data.new_password)
    if not is_valid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=error_msg
        )
    
    await _run_password_work(update_user_password, db, user_obj.id, password_data.new_password)
    _clear_refresh_cookie(response)
    log_security_event("PASSWORD_CHANGED", request=request, user_id=user_obj.id)
    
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
    tokens = [credentials.credentials, request.cookies.get(REFRESH_COOKIE_NAME)]
    revoked = [revoke_token(db, token) for token in tokens if token]
    _clear_refresh_cookie(response)
    if any(revoked):
        log_security_event("USER_LOGOUT", request=request, user_id=int(payload["sub"]))
    return MessageResponse(message="登出成功")
@router.post("/validate-token", response_model=MessageResponse)
async def validate_token(
    user: dict = Depends(get_current_active_user)
):
    return MessageResponse(message="權杖有效")