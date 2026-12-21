import hashlib
from datetime import datetime, timezone
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.models import RevokedToken
def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)
def is_revoked(db: Session, token: str) -> bool:
    return db.get(RevokedToken, token_hash(token)) is not None
def record_revocation(db: Session, token: str, expires_at: datetime) -> bool:
    now = utc_now()
    db.query(RevokedToken).filter(RevokedToken.expires_at <= now).delete(synchronize_session=False)
    if expires_at <= now:
        db.commit()
        return False
    db.add(RevokedToken(token_hash=token_hash(token), expires_at=expires_at))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return False
    return True