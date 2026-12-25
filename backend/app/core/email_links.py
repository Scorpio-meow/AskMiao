from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Any, Dict, Optional
import jwt
from app.core.config import settings
from app.core.jwt_auth import ALGORITHM, RSA_PRIVATE_KEY, RSA_PUBLIC_KEY
from app.core.limits import EMAIL_LINK_VALID_MINUTES
from app.models import User
AUDIENCE = "askmiao-email"
REGISTER = "register"
CHANGE_EMAIL = "change_email"
class InvalidEmailLink(ValueError):
    pass
@dataclass(frozen=True)
class EmailChange:
    user_id: int
    email: str
    previous: str
    epoch: str
    verified: Optional[str]
    @classmethod
    def for_account(cls, user: User, email: str) -> "EmailChange":
        verified = user.email_verified_at and user.email_verified_at.isoformat()
        return cls(user.id, email, user.email, user.tokens_valid_after.isoformat(), verified)
def _sign(purpose: str, claims: Dict[str, Any]) -> str:
    expires = datetime.utcnow() + timedelta(minutes=EMAIL_LINK_VALID_MINUTES)
    return jwt.encode({**claims, "purpose": purpose, "aud": AUDIENCE, "exp": expires}, RSA_PRIVATE_KEY, algorithm=ALGORITHM)
def _verified_claims(token: str, purpose: str) -> Dict[str, Any]:
    if "=" in token or not settings.EMAIL_ENABLED:
        raise InvalidEmailLink()
    try:
        claims = jwt.decode(
            token, RSA_PUBLIC_KEY, algorithms=[ALGORITHM], audience=AUDIENCE, options={"require": ["exp", "aud"]}
        )
    except jwt.PyJWTError as e:
        raise InvalidEmailLink() from e
    if claims.get("purpose") != purpose:
        raise InvalidEmailLink()
    return claims
def sign_registration(email: str) -> str:
    return _sign(REGISTER, {"email": email})
def read_registration(token: str) -> str:
    return _verified_claims(token, REGISTER)["email"]
def sign_email_change(change: EmailChange) -> str:
    return _sign(CHANGE_EMAIL, asdict(change))
def read_email_change(token: str) -> EmailChange:
    claims = _verified_claims(token, CHANGE_EMAIL)
    return EmailChange(claims["user_id"], claims["email"], claims["previous"], claims["epoch"], claims["verified"])