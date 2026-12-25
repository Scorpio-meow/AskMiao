
import calendar
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional, Dict, Any
import logging
import bcrypt as bcrypt_lib
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.limits import MIN_PASSWORD_CHARS
from app.core.request_context import bind_request_user
from app.core.security_logging import log_security_event
from app.core.token_revocation import is_revoked, record_revocation
from app.models import User
from app.models.database import get_db
logger = logging.getLogger(__name__)
ACCESS_TOKEN_EXPIRE_MINUTES = settings.ACCESS_TOKEN_EXPIRE_MINUTES
REFRESH_TOKEN_EXPIRE_DAYS = settings.REFRESH_TOKEN_EXPIRE_DAYS
ALGORITHM = "RS256"
from app.core.rsa_keys import rsa_manager
RSA_PRIVATE_KEY = rsa_manager.get_private_key_pem()
RSA_PUBLIC_KEY = rsa_manager.get_public_key_pem()
COMMON_PASSWORDS = frozenset(Path(__file__).with_name("common_passwords.txt").read_text(encoding="utf-8").splitlines())
password_hasher = PasswordHasher()
security = HTTPBearer()
def _numeric_date(moment: datetime) -> float:
    return calendar.timegm(moment.utctimetuple()) + moment.microsecond / 1_000_000
def _normalize_legacy_bcrypt_password(password: str, max_bytes: int = 72) -> str:
    encoded_password = password.encode("utf-8")
    if len(encoded_password) <= max_bytes:
        return password
    return encoded_password[:max_bytes].decode("utf-8", errors="ignore")
class PasswordManager:
    
    @staticmethod
    def hash_password(password: str) -> str:
        return password_hasher.hash(password)
    @staticmethod
    def verify_password(plain_password: str, hashed_password: str) -> bool:
        if hashed_password.startswith("$2"):
            plain_password = _normalize_legacy_bcrypt_password(plain_password)
            try:
                return bcrypt_lib.checkpw(
                    plain_password.encode("utf-8"),
                    hashed_password.encode("utf-8"),
                )
            except ValueError:
                return False
        try:
            return password_hasher.verify(hashed_password, plain_password)
        except (VerificationError, InvalidHashError):
            return False
    @staticmethod
    def needs_rehash(hashed_password: str) -> bool:
        return hashed_password.startswith("$2") or password_hasher.check_needs_rehash(hashed_password)
class TokenManager:
    
    @staticmethod
    def create_access_token(
        data: Dict[str, Any],
        expires_delta: Optional[timedelta] = None
    ) -> str:
        to_encode = data.copy()
        
        if expires_delta:
            expire = datetime.utcnow() + expires_delta
        else:
            expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
        
        to_encode.update({
            "exp": expire,
            "type": "access",
            "iat": _numeric_date(datetime.utcnow())
        })
        
        return jwt.encode(to_encode, RSA_PRIVATE_KEY, algorithm=ALGORITHM)
    
    @staticmethod
    def create_refresh_token(
        data: Dict[str, Any],
        expires_delta: Optional[timedelta] = None
    ) -> str:
        to_encode = data.copy()
        
        if expires_delta:
            expire = datetime.utcnow() + expires_delta
        else:
            expire = datetime.utcnow() + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)
        
        to_encode.update({
            "exp": expire,
            "type": "refresh",
            "iat": _numeric_date(datetime.utcnow())
        })
        
        return jwt.encode(to_encode, RSA_PRIVATE_KEY, algorithm=ALGORITHM)
    
    @staticmethod
    def _decode(token: str, verify_exp: bool) -> Dict[str, Any]:
        if "=" in token:
            raise jwt.DecodeError("Token padding is not allowed")
        return jwt.decode(
            token,
            RSA_PUBLIC_KEY,
            algorithms=[ALGORITHM],
            options={"verify_signature": True, "verify_exp": verify_exp, "require": ["exp"]}
        )

    @staticmethod
    def decode_token(token: str) -> Dict[str, Any]:
        try:
            return TokenManager._decode(token, verify_exp=True)
        except jwt.PyJWTError as exc:
            logger.warning("無效的認證權杖: %s", type(exc).__name__)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="認證權杖無效：驗證失敗",
                headers={"WWW-Authenticate": "Bearer"},
            )
    
    @staticmethod
    def decode_token_ignoring_expiry(token: str) -> Dict[str, Any]:
        try:
            return TokenManager._decode(token, verify_exp=False)
        except jwt.PyJWTError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="認證權杖無效：驗證失敗",
                headers={"WWW-Authenticate": "Bearer"},
            )
    
    @staticmethod
    def verify_token_type(payload: Dict[str, Any], expected_type: str) -> bool:
        return payload.get("type") == expected_type
def resolve_token_user(db: Session, payload: Dict[str, Any]) -> User:
    invalid = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="認證權杖無效：驗證失敗",
        headers={"WWW-Authenticate": "Bearer"},
    )
    sub = payload.get("sub")
    issued_at = payload.get("iat")
    if sub is None or not isinstance(issued_at, (int, float)):
        raise invalid
    try:
        user_id = int(sub)
    except (TypeError, ValueError):
        raise invalid
    user = db.query(User).filter(User.id == user_id).first()
    if user is None or not user.is_active or user.tokens_valid_after is None:
        raise invalid
    valid_after = _numeric_date(user.tokens_valid_after)
    if issued_at < valid_after or payload.get("epoch", valid_after) != valid_after:
        raise invalid
    bind_request_user(user.id)
    return user
def user_for_access_token(db: Session, token: str) -> User:
    payload = TokenManager.decode_token(token)
    ensure_not_revoked(db, token, payload)
    if not TokenManager.verify_token_type(payload, "access"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="權杖類型無效",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return resolve_token_user(db, payload)
def get_current_user_from_token(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db)
) -> Dict[str, Any]:
    user = user_for_access_token(db, credentials.credentials)
    return {
        "user_id": user.id,
        "username": user.username,
        "email": user.email,
        "role": user.role,
        "is_admin": bool(user.is_admin)
    }
async def get_current_active_user(
    current_user: Dict[str, Any] = Depends(get_current_user_from_token)
) -> Dict[str, Any]:
    return current_user
async def get_current_admin_user(
    request: Request,
    current_user: Dict[str, Any] = Depends(get_current_active_user)
) -> Dict[str, Any]:
    if not current_user.get("is_admin", False):
        log_security_event("ADMIN_ACCESS_DENIED", request=request, user_id=current_user["user_id"], severity="WARNING")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="需要管理員權限"
        )
    
    return current_user
def token_subject(user: User) -> Dict[str, Any]:
    return {
        "user_id": user.id,
        "username": user.username,
        "email": user.email,
        "role": user.role,
        "is_admin": user.is_admin,
        "tokens_valid_after": user.tokens_valid_after
    }
def create_token_pair(user_data: Dict[str, Any], session_id: Optional[str] = None) -> Dict[str, str]:
    session_claims = {"sub": str(user_data["user_id"]), "sid": session_id or secrets.token_hex(16)}
    if user_data.get("tokens_valid_after") is not None:
        session_claims["epoch"] = _numeric_date(user_data["tokens_valid_after"])
    token_data = {
        **session_claims,
        "username": user_data.get("username"),
        "email": user_data.get("email"),
        "role": user_data.get("role", "user"),
        "is_admin": user_data.get("is_admin", False)
    }
    
    access_token = TokenManager.create_access_token(token_data)
    refresh_token = TokenManager.create_refresh_token(session_claims)
    
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer"
    }
def verify_refresh_token(db: Session, token: str) -> Dict[str, Any]:
    payload = TokenManager.decode_token(token)
    ensure_not_revoked(db, token, payload)

    if not TokenManager.verify_token_type(payload, "refresh"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="重新整理權杖類型無效"
        )
    
    return payload
def validate_password_strength(password: str) -> tuple[bool, str]:
    stripped = password.strip()
    if len(stripped) < MIN_PASSWORD_CHARS:
        return False, f"密碼長度至少需要 {MIN_PASSWORD_CHARS} 個字元，前後的空白不算"
    if stripped.lower() in COMMON_PASSWORDS:
        return False, "這個密碼太常見，容易被猜中，請換一個"
    return True, ""
class RevokedTokenError(HTTPException):
    def __init__(self) -> None:
        super().__init__(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="權杖已被撤銷",
            headers={"WWW-Authenticate": "Bearer"},
        )
def ensure_not_revoked(db: Session, token: str, payload: Dict[str, Any]) -> None:
    if is_revoked(db, token, payload.get("sid")):
        raise RevokedTokenError()
def revoke_token(db: Session, token: str) -> bool:
    try:
        payload = TokenManager.decode_token_ignoring_expiry(token)
    except HTTPException:
        return False
    expires_at = datetime.fromtimestamp(payload["exp"], timezone.utc).replace(tzinfo=None)
    return record_revocation(db, token, expires_at)