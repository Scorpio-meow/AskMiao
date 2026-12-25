import hashlib
from datetime import datetime, timedelta, timezone
from typing import Optional
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.limits import REFRESH_REUSE_GRACE_SECONDS
from app.models import RevokedToken
def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)
def session_key(session_id: str) -> str:
    return f"session:{session_id}"
def is_revoked(db: Session, token: str, session_id: Optional[str]) -> bool:
    hashes = [token_hash(token)]
    if session_id:
        hashes.append(token_hash(session_key(session_id)))
    return db.query(RevokedToken.token_hash).filter(RevokedToken.token_hash.in_(hashes)).first() is not None
def end_session(db: Session, session_id: str) -> bool:
    longest_token_life = timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS, minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    return record_revocation(db, session_key(session_id), utc_now() + longest_token_life)
def end_reused_session(db: Session, token: str, session_id: str) -> bool:
    revoked_at = db.query(RevokedToken.revoked_at).filter(RevokedToken.token_hash == token_hash(token)).scalar()
    if revoked_at is None or utc_now() - revoked_at < timedelta(seconds=REFRESH_REUSE_GRACE_SECONDS):
        return False
    return end_session(db, session_id)
def record_revocation(db: Session, token: str, expires_at: datetime) -> bool:
    now = utc_now()
    db.query(RevokedToken).filter(RevokedToken.expires_at <= now).delete(synchronize_session=False)
    if expires_at <= now:
        db.commit()
        return False
    db.add(RevokedToken(token_hash=token_hash(token), expires_at=expires_at, revoked_at=now))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return False
    return True