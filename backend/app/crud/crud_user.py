
import secrets
from functools import lru_cache
from sqlalchemy.engine import Row
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy import func, or_
from typing import Optional
from datetime import datetime
from pydantic import ValidationError
from app.models import User
from app.core.jwt_auth import PasswordManager, validate_password_strength
from app.schemas.auth import UserRegister
@lru_cache(maxsize=1)
def _dummy_password_hash() -> str:
    return PasswordManager.hash_password(secrets.token_urlsafe(16))
def get_user_by_id(db: Session, user_id: int) -> Optional[User]:
    return db.query(User).filter(User.id == user_id).first()
def _taken_by(db: Session, column, value: str, except_user_id: Optional[int]) -> Optional[Row]:
    query = db.query(User.id, User.username).filter(func.lower(column) == func.lower(value))
    if except_user_id is not None:
        query = query.filter(User.id != except_user_id)
    return query.first()
def is_username_taken(db: Session, username: str, except_user_id: Optional[int] = None) -> bool:
    return _taken_by(db, User.username, username, except_user_id) is not None
def is_email_taken(db: Session, email: str, except_user_id: Optional[int] = None) -> bool:
    return _taken_by(db, User.email, email, except_user_id) is not None
def find_email_owner(db: Session, email: str) -> Optional[Row]:
    return _taken_by(db, User.email, email, None)
def get_user_by_username_or_email(db: Session, identifier: str) -> Optional[User]:
    return db.query(User).filter(
        or_(User.username == identifier, User.email == identifier)
    ).first()
def find_login_account(db: Session, identifier: str) -> Optional[Row]:
    account = db.query(User.id, User.username).filter(
        or_(User.username == identifier, User.email == identifier)
    ).first()
    db.rollback()
    return account
def create_user(
    db: Session,
    username: str,
    email: str,
    password: str,
    role: str = "user",
    is_admin: bool = False,
    email_verified_at: Optional[datetime] = None
) -> User:
    hashed_password = PasswordManager.hash_password(password)
    now = datetime.utcnow()
    
    db_user = User(
        username=username,
        email=email,
        hashed_password=hashed_password,
        role=role,
        is_admin=is_admin,
        is_active=True,
        created_at=now,
        tokens_valid_after=now,
        email_verified_at=email_verified_at
    )
    
    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    
    return db_user
def create_account(
    db: Session, username: str, email: str, password: str, is_admin: bool, email_verified_at: Optional[datetime] = None
) -> User:
    try:
        validated = UserRegister(username=username, email=email, password=password)
    except ValidationError as e:
        raise ValueError("; ".join(error["msg"].removeprefix("Value error, ") for error in e.errors())) from e
    is_valid, error_msg = validate_password_strength(validated.password)
    if not is_valid:
        raise ValueError(error_msg)
    if is_username_taken(db, validated.username):
        raise ValueError("使用者名稱已被使用")
    if is_email_taken(db, validated.email):
        raise ValueError("電子郵件已被使用")
    try:
        return create_user(
            db=db,
            username=validated.username,
            email=validated.email,
            password=validated.password,
            role="admin" if is_admin else "user",
            is_admin=is_admin,
            email_verified_at=email_verified_at,
        )
    except IntegrityError as e:
        db.rollback()
        raise ValueError("使用者名稱或電子郵件已被使用") from e
def _match_legacy_hash_cost(db: Session, password: str, checked_hash: str) -> None:
    if checked_hash.startswith("$2"):
        PasswordManager.verify_password(password, _dummy_password_hash())
        return
    legacy_hash = db.query(User.hashed_password).filter(
        User.is_active.is_(True), User.hashed_password.like("$2%")
    ).limit(1).scalar()
    if legacy_hash:
        PasswordManager.verify_password(password, legacy_hash)
def authenticate_user(
    db: Session,
    username_or_email: str,
    password: str
) -> Optional[User]:
    user = get_user_by_username_or_email(db, username_or_email)
    known = user is not None and user.is_active
    verified_hash = user.hashed_password if known else _dummy_password_hash()
    if not PasswordManager.verify_password(password, verified_hash) or not known:
        _match_legacy_hash_cost(db, password, verified_hash)
        return None
    valid_after = user.tokens_valid_after
    stored_hash = PasswordManager.hash_password(password) if PasswordManager.needs_rehash(verified_hash) else verified_hash
    updated = db.query(User).filter(
        User.id == user.id, User.is_active.is_(True), User.hashed_password == verified_hash
    ).update({User.hashed_password: stored_hash, User.last_login: datetime.utcnow()}, synchronize_session=False)
    db.commit()
    if not updated:
        return authenticate_user(db, username_or_email, password)
    db.refresh(user)
    if user.tokens_valid_after != valid_after:
        return None
    
    return user
def update_user_password(
    db: Session,
    user_id: int,
    new_password: str,
    replaces_hash: Optional[str] = None
) -> bool:
    new_hash = PasswordManager.hash_password(new_password)
    account = db.query(User).filter(User.id == user_id)
    if replaces_hash is not None:
        account = account.filter(User.hashed_password == replaces_hash)
    updated = account.update(
        {User.hashed_password: new_hash, User.tokens_valid_after: datetime.utcnow()}, synchronize_session=False
    )
    db.commit()
    return bool(updated)
def update_user_email(db: Session, user: User, new_email: str, verified_at: Optional[datetime]) -> bool:
    updated = db.query(User).filter(
        User.id == user.id, User.email == user.email, User.tokens_valid_after == user.tokens_valid_after
    ).update({User.email: new_email, User.email_verified_at: verified_at}, synchronize_session=False)
    db.commit()
    return bool(updated)