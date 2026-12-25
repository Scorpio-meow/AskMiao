import asyncio
import json
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy import func
from app.models.database import get_db
from app.models import AgentInstructionsUpdate, User, Conversation, Message, Document, CustomApiTool, McpServer, AgentSkill
from app.core.rag_manager import get_rag_system
from app.core.error_response import SafeClientError
from app.core.jwt_auth import get_current_admin_user, validate_password_strength
from app.core.limits import MAX_PASSWORD_CHARS
from app.crud.crud_user import create_account, is_email_taken, is_username_taken, update_user_password
from app.core.cache import cache_response, invalidate_cache
from app.core.security_logging import log_security_event
from app.services.agent_instructions import delete_user_instructions, get_instructions, set_instructions
from app.services.conversation_files import delete_files_for_conversations
from app.services.llm_connections import remove_user_connections, set_user_shared_access, user_connection_access
from app.api.documents import DOCUMENT_LIST_COLUMNS, delete_document_and_log
from app.schemas.auth import EmailAddress, UserProfile, validate_username
from typing import List, Dict, Any, Optional
from datetime import datetime, timedelta
from pydantic import BaseModel, Field, field_validator
router = APIRouter()
class UserUpdate(BaseModel):
    username: Optional[str] = Field(default=None, min_length=3, max_length=50)
    email: Optional[EmailAddress] = None
    is_active: Optional[bool] = None
    is_admin: Optional[bool] = None
    @field_validator("username")
    @classmethod
    def _validate_username(cls, value: Optional[str]) -> Optional[str]:
        return value if value is None else validate_username(value)
class AdminUserCreate(BaseModel):
    username: str = Field(max_length=50)
    email: str = Field(max_length=254)
    password: str = Field(max_length=MAX_PASSWORD_CHARS)
    is_admin: bool
class AdminPasswordReset(BaseModel):
    new_password: str = Field(max_length=MAX_PASSWORD_CHARS)
class UserSharedConnectionsUpdate(BaseModel):
    shared_connection_ids: List[int]
class AdminUserUpdateResponse(BaseModel):
    message: str
    user: UserProfile
@router.get("/users", response_model=List[UserProfile])
async def get_users(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    users = db.query(User).order_by(User.id).all()
    return users
@router.post("/users", response_model=UserProfile, status_code=201)
async def create_user_account(
    data: AdminUserCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    try:
        user = await asyncio.to_thread(create_account, db, data.username, data.email, data.password, data.is_admin)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    log_security_event("ADMIN_USER_CREATED", request=request, user_id=current_user["user_id"], details={
        "target_user_id": user.id,
        "username": user.username,
        "is_admin": bool(user.is_admin)
    }, severity="WARNING")
    invalidate_cache("admin_stats")
    return UserProfile.model_validate(user)
@router.put("/users/{user_id}/password")
async def reset_user_password(
    user_id: int,
    data: AdminPasswordReset,
    request: Request,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    if user_id == current_user["user_id"]:
        raise HTTPException(status_code=400, detail="請在「個人資料」以目前的密碼變更自己的密碼")
    if not db.get(User, user_id):
        raise HTTPException(status_code=404, detail="使用者不存在")
    is_valid, error_msg = validate_password_strength(data.new_password)
    if not is_valid:
        raise HTTPException(status_code=400, detail=error_msg)
    await asyncio.to_thread(update_user_password, db, user_id, data.new_password)
    log_security_event("ADMIN_PASSWORD_RESET", request=request, user_id=current_user["user_id"], details={
        "target_user_id": user_id
    }, severity="WARNING")
    return {"message": "已重設密碼，這個帳號在所有裝置都需要以新密碼重新登入"}
@router.get("/users/{user_id}/llm-connections")
def get_user_llm_connections(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    if not db.get(User, user_id):
        raise HTTPException(status_code=404, detail="使用者不存在")
    return user_connection_access(db, user_id)
@router.put("/users/{user_id}/llm-connections")
def update_user_llm_connections(
    user_id: int,
    data: UserSharedConnectionsUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    if not db.get(User, user_id):
        raise HTTPException(status_code=404, detail="使用者不存在")
    try:
        set_user_shared_access(db, user_id, data.shared_connection_ids)
    except SafeClientError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    db.commit()
    access = user_connection_access(db, user_id)
    log_security_event("ADMIN_USER_LLM_ACCESS_UPDATED", request=request, user_id=current_user["user_id"], details={
        "target_user_id": user_id,
        "shared_connection_ids": [c["id"] for c in access["shared"] if c["allowed"]]
    })
    return access
@router.get("/statistics")
@cache_response(ttl=180, key_prefix="admin_stats")
async def get_statistics(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
) -> Dict[str, Any]:
    from sqlalchemy import case
    
    user_stats = db.query(
        func.count(User.id).label('total'),
        func.sum(case((User.is_active == True, 1), else_=0)).label('active'),
        func.sum(case((User.is_admin == True, 1), else_=0)).label('admins')
    ).first()
    
    total_users = user_stats.total or 0
    active_users = user_stats.active or 0
    admin_users = user_stats.admins or 0
    
    total_conversations = db.query(func.count(Conversation.id)).scalar()
    total_messages = db.query(func.count(Message.id)).scalar()
    
    seven_days_ago = datetime.utcnow() - timedelta(days=7)
    recent_messages = db.query(func.count(Message.id)).filter(
        Message.created_at >= seven_days_ago
    ).scalar()
    
    doc_stats = db.query(
        func.count(Document.id).label('total'),
        func.sum(case((Document.is_processed == True, 1), else_=0)).label('processed')
    ).first()
    
    total_documents = doc_stats.total or 0
    processed_documents = doc_stats.processed or 0
    
    daily_query = db.query(
        func.date(Message.created_at).label('date'),
        func.count(Message.id).label('count')
    ).filter(
        Message.created_at >= seven_days_ago
    ).group_by(func.date(Message.created_at)).all()
    
    daily_counts = {str(row.date): row.count for row in daily_query}
    
    daily_stats = []
    for i in range(7):
        date = datetime.utcnow() - timedelta(days=i)
        date_str = date.strftime("%Y-%m-%d")
        daily_stats.append({
            "date": date_str,
            "messages": daily_counts.get(date_str, 0)
        })
    
    return {
        "users": {
            "total": total_users,
            "active": active_users,
            "admins": admin_users
        },
        "conversations": {
            "total": total_conversations,
        },
        "messages": {
            "total": total_messages,
            "recent_7_days": recent_messages
        },
        "documents": {
            "total": total_documents,
            "processed": processed_documents
        },
        "daily_stats": daily_stats
    }
@router.get("/conversations")
async def get_conversations(
    request: Request,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    conversations = db.query(Conversation).order_by(
        Conversation.updated_at.desc()
    ).limit(50).all()
    log_security_event("ADMIN_CONVERSATIONS_LISTED", request=request, user_id=current_user["user_id"], details={
        "conversations": len(conversations)
    })
    return conversations
@router.get("/conversations/{conversation_id}/messages")
async def get_conversation_messages(
    conversation_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    messages = db.query(Message).filter(
        Message.conversation_id == conversation_id
    ).order_by(Message.created_at.asc()).all()
    log_security_event("ADMIN_CONVERSATION_READ", request=request, user_id=current_user["user_id"], details={
        "conversation_id": conversation_id,
        "owner_user_id": db.query(Conversation.user_id).filter(Conversation.id == conversation_id).scalar(),
        "messages": len(messages)
    })
    return messages
@router.delete("/conversations/{conversation_id}")
async def delete_conversation(
    conversation_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    conversation = db.query(Conversation).filter(Conversation.id == conversation_id).first()
    if not conversation:
        raise HTTPException(status_code=404, detail="對話不存在")
    
    owner_user_id = conversation.user_id
    delete_files_for_conversations(db, [conversation_id])
    deleted_messages = db.query(Message).filter(Message.conversation_id == conversation_id).delete()
    db.delete(conversation)
    db.commit()
    log_security_event("ADMIN_CONVERSATION_DELETED", request=request, user_id=current_user["user_id"], details={
        "conversation_id": conversation_id,
        "owner_user_id": owner_user_id,
        "messages": deleted_messages
    }, severity="WARNING")
    return {"message": "對話刪除成功"}
@router.get("/documents")
def get_documents(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    rows = db.query(*DOCUMENT_LIST_COLUMNS).order_by(Document.created_at.desc()).all()
    return [row._asdict() for row in rows]
@router.delete("/documents/{document_id}")
async def delete_document(
    document_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    document = db.query(Document).filter(Document.id == document_id).first()
    if not document:
        raise HTTPException(status_code=404, detail="文件不存在")
    await delete_document_and_log(db, document, request, current_user)
    return {"message": "文件刪除成功"}
@router.put("/users/{user_id}", response_model=AdminUserUpdateResponse)
async def update_user(
    user_id: int,
    user_update: UserUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="使用者不存在")
    if user_id == current_user["user_id"] and (user_update.is_active is False or user_update.is_admin is False):
        raise HTTPException(status_code=400, detail="不能停用自己的帳號或移除自己的管理員權限")
    before = {field: getattr(user, field) for field in ("username", "email", "is_active", "is_admin")}
    
    if user_update.username is not None and user_update.username != user.username:
        if is_username_taken(db, user_update.username, except_user_id=user_id):
            raise HTTPException(status_code=400, detail="使用者名稱已存在")
        user.username = user_update.username
    
    if user_update.email is not None and user_update.email != user.email:
        if is_email_taken(db, user_update.email, except_user_id=user_id):
            raise HTTPException(status_code=400, detail="電子郵件已存在")
        user.email = user_update.email
        user.email_verified_at = None
    
    if user_update.is_active is not None:
        if user.is_active and not user_update.is_active:
            user.tokens_valid_after = datetime.utcnow()
        user.is_active = user_update.is_active
    
    if user_update.is_admin is not None and user_update.is_admin != user.is_admin:
        user.is_admin = user_update.is_admin
        if user.is_admin:
            user.role = "admin"
        elif user.role == "admin":
            user.role = "user"
    
    changes = {
        field: {"from": before[field], "to": getattr(user, field)}
        for field in before
        if before[field] != getattr(user, field)
    }
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="使用者名稱或電子郵件已被使用")
    db.refresh(user)
    if changes:
        log_security_event("ADMIN_USER_UPDATED", request=request, user_id=current_user["user_id"], details={
            "target_user_id": user_id,
            "changes": changes
        }, severity="WARNING")
    
    invalidate_cache("admin_stats")
    
    return AdminUserUpdateResponse(message="使用者更新成功", user=UserProfile.model_validate(user))
@router.delete("/users/{user_id}")
async def delete_user(
    user_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    if user_id == current_user["user_id"]:
        raise HTTPException(status_code=400, detail="不能刪除自己的帳號")
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="使用者不存在")
    
    conversations = db.query(Conversation).filter(Conversation.user_id == user_id).all()
    delete_files_for_conversations(db, [conv.id for conv in conversations])
    for conv in conversations:
        db.query(Message).filter(Message.conversation_id == conv.id).delete()
        db.delete(conv)
    
    for column in (Document.uploaded_by, CustomApiTool.created_by, McpServer.created_by, AgentSkill.created_by):
        db.query(column.class_).filter(column == user_id).update({column: None}, synchronize_session=False)
    for skill in db.query(AgentSkill).filter(AgentSkill.allowed_user_ids.isnot(None)).all():
        remaining = [uid for uid in json.loads(skill.allowed_user_ids) if uid != user_id]
        skill.allowed_user_ids = json.dumps(remaining)
    remove_user_connections(db, user_id)
    delete_user_instructions(db, user_id)
    deleted = {"target_user_id": user_id, "username": user.username, "was_admin": bool(user.is_admin)}
    db.delete(user)
    db.commit()
    log_security_event("ADMIN_USER_DELETED", request=request, user_id=current_user["user_id"], details=deleted, severity="WARNING")
    
    invalidate_cache("admin_stats")
    
    return {"message": "使用者刪除成功"}
@router.get("/agent-instructions")
def get_organization_instructions(db: Session = Depends(get_db), current_user: dict = Depends(get_current_admin_user)):
    return {"content": get_instructions(db, None)}
@router.put("/agent-instructions")
def update_organization_instructions(
    update: AgentInstructionsUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    content = set_instructions(db, None, update.content)
    log_security_event("ADMIN_AGENT_INSTRUCTIONS_UPDATED", request=request, user_id=current_user["user_id"], details={"chars": len(content)})
    return {"content": content}
@router.get("/vector-store/info")
async def get_vector_store_info(
    current_user: dict = Depends(get_current_admin_user)
):
    rag_system = get_rag_system()
    return rag_system.get_vector_store_info()
@router.get("/rag-config")
async def get_rag_config(
    current_user: dict = Depends(get_current_admin_user)
):
    rag_system = get_rag_system()
    return {
        "chunk_size": rag_system.chunk_size,
        "chunk_overlap": rag_system.chunk_overlap,
        "top_k": rag_system.top_k,
        "rrf_k": rag_system.rrf_k,
        "rerank_top_k": rag_system.rerank_top_k,
        "final_k": rag_system.final_k,
        "rerank_weight": rag_system.rerank_weight,
        "rerank_relevance_threshold": rag_system.relevance_threshold,
        "rerank_best_relevance_threshold": rag_system.best_relevance_threshold,
        "batch_size": rag_system.vector_store.batch_size,
        "embedding_dimension": rag_system.embedding_dimension,
        "device": str(rag_system.device),
        "use_faiss_gpu": rag_system.use_faiss_gpu
    }
@router.get("/vector-store/statistics")
async def get_vector_store_statistics(
    current_user: dict = Depends(get_current_admin_user)
):
    rag_system = get_rag_system()
    return rag_system.get_statistics()
@router.delete("/vector-store/clear")
async def clear_vector_store(
    request: Request,
    current_user: dict = Depends(get_current_admin_user)
):
    rag_system = get_rag_system()
    await asyncio.to_thread(rag_system.clear_indices)
    log_security_event("ADMIN_VECTOR_STORE_CLEARED", request=request, user_id=current_user["user_id"], severity="WARNING")
    return {"message": "向量庫已清空"}
@router.post("/vector-store/reindex")
async def force_reindex(
    request: Request,
    current_user: dict = Depends(get_current_admin_user)
):
    try:
        rag_system = get_rag_system()
        ok = await asyncio.to_thread(rag_system.force_reindex)
        log_security_event("ADMIN_VECTOR_STORE_REINDEXED", request=request, user_id=current_user["user_id"], details={"ok": bool(ok)}, severity="INFO" if ok else "WARNING")
        return {"message": "索引重建已觸發", "ok": bool(ok), "info": rag_system.get_vector_store_info()}
    except Exception as e:
        import logging
        logger = logging.getLogger(__name__)
        logger.exception("強制索引重建失敗")
        log_security_event("ADMIN_VECTOR_STORE_REINDEX_FAILED", request=request, user_id=current_user["user_id"], severity="ERROR")
        raise HTTPException(status_code=500, detail="重建失敗: 內部錯誤，請聯絡系統管理員")