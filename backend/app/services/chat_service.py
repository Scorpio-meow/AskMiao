import base64
import json
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from sqlalchemy.orm import Session
from app import prompts
from app.models import Conversation, ConversationFile, FileAttachment, Message, MessageResponse, ConversationResponse
from app.core.config import settings
from app.core.limits import MAX_ATTACHMENT_TEXT_CHARS
from app.rag.agent import attachment_context, query_with_attachments
from app.services.conversation_files import (
    AttachmentQuotaExceeded,
    ConversationFileError,
    add_file,
    clean_filename,
    delete_files_for_conversations,
    ensure_file_capacity,
    ensure_storage_quota,
    get_file,
)
DEFAULT_CONVERSATION_TITLE = settings.DEFAULT_CONVERSATION_TITLE
MAX_TITLE_PREVIEW_LENGTH = 50
MAX_LISTED_CONVERSATIONS = 200
MAX_CONVERSATION_MESSAGES = 500
MAX_HISTORY_ATTACHMENT_CHARS = MAX_ATTACHMENT_TEXT_CHARS
def _build_message_response(msg: Message) -> MessageResponse:
    sources = []
    sources_detail = []
    research_trace = []
    plan = None
    attachments = []
    files = []
    truncated = False
    incomplete = False
    error_id = None
    if msg.context_used:
        try:
            parsed = json.loads(msg.context_used)
            if isinstance(parsed, dict):
                sources = parsed.get("sources", [])
                sources_detail = parsed.get("sources_detail", [])
                research_trace = parsed.get("research_trace", [])
                plan = parsed.get("plan")
                attachments = parsed.get("attachments", [])
                files = parsed.get("files", [])
                truncated = parsed.get("truncated") is True
                incomplete = parsed.get("incomplete") is True
                error_id = parsed.get("error_id")
            elif isinstance(parsed, list):
                sources = parsed
        except Exception:
            pass
    return MessageResponse(
        id=msg.id,
        content=msg.content,
        is_user=msg.is_user,
        created_at=msg.created_at,
        context_used=None,
        model_name=getattr(msg, "model_name", None),
        attachments=attachments,
        sources=sources,
        sources_detail=sources_detail,
        research_trace=research_trace,
        plan=plan,
        files=files,
        truncated=truncated,
        incomplete=incomplete,
        error_id=error_id
    )
def _referenced_file_ids(message: MessageResponse) -> List[int]:
    ids = [attachment.file_id for attachment in message.attachments or []]
    ids += [(event.get("file") or {}).get("id") for event in message.files or []]
    return list(dict.fromkeys(file_id for file_id in ids if isinstance(file_id, int)))
def _stored_attachments(msg: Message) -> List[Dict]:
    try:
        parsed = json.loads(msg.context_used)
    except ValueError:
        return []
    return parsed.get("attachments", []) if isinstance(parsed, dict) else []
def _is_incomplete_answer(msg: Message) -> bool:
    if msg.is_user or not msg.context_used:
        return False
    try:
        parsed = json.loads(msg.context_used)
    except ValueError:
        return False
    return isinstance(parsed, dict) and parsed.get("incomplete") is True
class ChatService:
    def get_recent_history(
        self,
        db: Session,
        conversation_id: int,
        before_message_id: int,
        limit: int
    ) -> List[Dict[str, str]]:
        if limit <= 0:
            return []
        rows = db.query(Message).filter(
            Message.conversation_id == conversation_id,
            Message.id < before_message_id
        ).order_by(Message.id.desc()).limit(limit).all()
        attachment_budget = MAX_HISTORY_ATTACHMENT_CHARS
        history = []
        for msg in rows:
            entry = {"role": "user" if msg.is_user else "assistant", "content": msg.content}
            if msg.is_user and msg.context_used and attachment_budget > 0:
                doc_contexts = []
                for att in _stored_attachments(msg):
                    text = (att.get("content") or "")[:attachment_budget]
                    if text:
                        doc_contexts.append(attachment_context(att["filename"], text, att.get("file_id")))
                        attachment_budget -= len(text)
                    elif att.get("file_id") is not None:
                        doc_contexts.append(attachment_context(att["filename"], prompts.ATTACHMENT_TEXT_NOT_KEPT, att["file_id"]))
                if doc_contexts:
                    entry.update(content=query_with_attachments(msg.content, doc_contexts), typed=msg.content)
            if entry["content"]:
                history.append(entry)
        history.reverse()
        while history and history[0]["role"] != "user":
            history.pop(0)
        return history
    def ensure_attachment_quota(self, db: Session, user_id: int, new_bytes: int) -> None:
        ensure_storage_quota(db, user_id, new_bytes)
    def owns_conversation(self, db: Session, conversation_id: int, user_id: int) -> bool:
        return db.query(Conversation.id).filter(Conversation.id == conversation_id, Conversation.user_id == user_id).first() is not None
    def get_owned_message(self, db: Session, message_id: int, user_id: int) -> Optional[Message]:
        return db.query(Message).join(Conversation, Message.conversation_id == Conversation.id).filter(
            Message.id == message_id, Conversation.user_id == user_id
        ).first()
    def conversation_title(self, db: Session, conversation_id: int) -> Optional[str]:
        return db.query(Conversation.title).filter(Conversation.id == conversation_id).scalar()
    def answers_replaced_by_retry(self, db: Session, message: Message) -> Optional[List[int]]:
        later = db.query(Message).filter(
            Message.conversation_id == message.conversation_id, Message.id > message.id
        ).all()
        if not all(_is_incomplete_answer(item) for item in later):
            return None
        return [item.id for item in later]
    def delete_messages(self, db: Session, message_ids: List[int]) -> None:
        if not message_ids:
            return
        db.query(Message).filter(Message.id.in_(message_ids)).delete(synchronize_session=False)
        db.commit()
    def retry_attachments(self, db: Session, message: Message, user_id: int) -> Tuple[List[Dict], bool]:
        attachments = _stored_attachments(message) if message.context_used else []
        reloaded = False
        for attachment in attachments:
            if attachment.get("content") or attachment.get("data_url") or attachment.get("file_id") is None:
                continue
            try:
                stored = get_file(db, attachment["file_id"], user_id, message.conversation_id, with_data=True)
            except ConversationFileError:
                continue
            attachment["data_url"] = f"data:{attachment['file_type']};base64,{base64.b64encode(stored.data).decode()}"
            reloaded = True
        return attachments, reloaded
    @staticmethod
    def _attachment_context(attachments: List[FileAttachment], stored: List[FileAttachment]) -> str:
        return json.dumps({
            "attachments": [att.model_dump(exclude={"data_url"}) if any(att is item for item in stored) else att.model_dump() for att in attachments]
        }, ensure_ascii=False)
    def save_user_message(
        self,
        db: Session,
        user_id: int,
        content: str,
        conversation_id: Optional[int],
        attachments: List[FileAttachment],
        model_name: str,
    ) -> Message:
        documents = []
        for attachment in attachments:
            attachment.file_id = None
            attachment.filename = clean_filename(attachment.filename)
            if attachment.data_url and not attachment.file_type.lower().startswith("image/"):
                documents.append((attachment, base64.b64decode(attachment.data_url.split(",", 1)[1])))
        stored = [attachment for attachment, _ in documents]
        context = self._attachment_context(attachments, stored) if attachments else None
        if attachments:
            owned = db.query(Conversation.id).filter(Conversation.id == conversation_id, Conversation.user_id == user_id).first()
            ensure_file_capacity(db, owned.id if owned else None, len(documents))
        stored_text = len((content + (context or "")).encode("utf-8"))
        self.ensure_attachment_quota(db, user_id, stored_text + sum(len(data) for _, data in documents))
        message = self.save_message(db, user_id, content, True, conversation_id, context_used=context, model_name=model_name)
        if documents:
            for attachment, data in documents:
                attachment.file_id = add_file(
                    db,
                    conversation_id=message.conversation_id,
                    user_id=user_id,
                    filename=attachment.filename,
                    data=data,
                    origin="user",
                    parent=None,
                    enforce_limits=False,
                ).id
            message.context_used = self._attachment_context(attachments, stored)
            db.commit()
            db.refresh(message)
        return message
    def create_conversation(self, db: Session, user_id: int, title: Optional[str] = None):
        conversation = Conversation(
            user_id=user_id,
            title=title or DEFAULT_CONVERSATION_TITLE,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow()
        )
        db.add(conversation)
        db.commit()
        db.refresh(conversation)
        return conversation
    def save_message(
        self,
        db: Session,
        user_id: int,
        content: str,
        is_user: bool,
        conversation_id: Optional[int] = None,
        context_used: Optional[str] = None,
        model_name: Optional[str] = None
    ):
        conversation = None
        if conversation_id is not None:
            conversation = db.query(Conversation).filter(
                Conversation.id == conversation_id,
                Conversation.user_id == user_id
            ).first()
        if not conversation:
            if not is_user:
                return None
            conversation = self.create_conversation(db, user_id)
        message = Message(
            conversation_id=conversation.id,
            content=content,
            is_user=is_user,
            created_at=datetime.utcnow(),
            context_used=context_used,
            model_name=model_name
        )
        db.add(message)
        conversation.updated_at = datetime.utcnow()
        if is_user and len(content) > 0:
            if conversation.title == DEFAULT_CONVERSATION_TITLE:
                conversation.title = content[:MAX_TITLE_PREVIEW_LENGTH] + "..." if len(content) > MAX_TITLE_PREVIEW_LENGTH else content
        db.commit()
        db.refresh(message)
        return message
    def save_attachment_texts(self, db: Session, user_id: int, conversation_id: int, message_id: int, contents: List[Optional[str]]) -> None:
        message = self.get_owned_message(db, message_id, user_id)
        if not message or message.conversation_id != conversation_id or not message.context_used:
            return
        context = json.loads(message.context_used)
        for attachment, content in zip(context["attachments"], contents):
            if content:
                attachment["content"] = content
        updated = json.dumps(context, ensure_ascii=False)
        try:
            self.ensure_attachment_quota(db, user_id, len(updated.encode("utf-8")) - len(message.context_used.encode("utf-8")))
        except AttachmentQuotaExceeded:
            return
        message.context_used = updated
        db.commit()
    def get_user_conversations(self, db: Session, user_id: int) -> List[ConversationResponse]:
        conversations = db.query(Conversation).filter(
            Conversation.user_id == user_id
        ).order_by(Conversation.updated_at.desc()).limit(MAX_LISTED_CONVERSATIONS).all()
        return [
            ConversationResponse(
                id=conv.id,
                title=conv.title,
                created_at=conv.created_at,
                updated_at=conv.updated_at,
                messages=[]
            )
            for conv in conversations
        ]
    def get_conversation_with_messages(
        self, 
        db: Session, 
        conversation_id: int, 
        user_id: int
    ) -> Optional[ConversationResponse]:
        conversation = db.query(Conversation).filter(
            Conversation.id == conversation_id,
            Conversation.user_id == user_id
        ).first()
        if not conversation:
            return None
        return ConversationResponse(
            id=conversation.id,
            title=conversation.title,
            created_at=conversation.created_at,
            updated_at=conversation.updated_at,
            messages=[]
        )
    def delete_conversation(self, db: Session, conversation_id: int, user_id: int) -> bool:
        conversation = db.query(Conversation).filter(
            Conversation.id == conversation_id,
            Conversation.user_id == user_id
        ).first()
        if not conversation:
            return False
        delete_files_for_conversations(db, [conversation_id])
        db.query(Message).filter(Message.conversation_id == conversation_id).delete()
        db.delete(conversation)
        db.commit()
        return True
    def get_conversation_messages(
        self, 
        db: Session, 
        conversation_id: int, 
        user_id: int,
        limit: int = 20,
        offset: int = 0
    ) -> List[MessageResponse]:
        conversation = db.query(Conversation).filter(
            Conversation.id == conversation_id,
            Conversation.user_id == user_id
        ).first()
        if not conversation:
            return []
        messages = db.query(Message).filter(
            Message.conversation_id == conversation_id
        ).order_by(Message.created_at.desc(), Message.id.desc()).offset(max(0, offset)).limit(max(0, min(limit, MAX_CONVERSATION_MESSAGES))).all()
        responses = [_build_message_response(msg) for msg in reversed(messages)]
        referenced = [_referenced_file_ids(response) for response in responses]
        wanted = {file_id for ids in referenced for file_id in ids}
        if wanted:
            existing = {row.id for row in db.query(ConversationFile.id).filter(
                ConversationFile.conversation_id == conversation_id, ConversationFile.id.in_(wanted)
            )}
            for response, ids in zip(responses, referenced):
                response.deleted_file_ids = [file_id for file_id in ids if file_id not in existing]
        return responses