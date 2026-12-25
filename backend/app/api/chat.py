from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.orm import Session
from app.models.database import get_db
from app.models import AgentInstructionsUpdate, Conversation, LlmConnection, MessageCreate, ConversationResponse, User
from app.services.chat_service import AttachmentQuotaExceeded, ChatService
from app.services.conversation_files import (
    ConversationFileError,
    content_disposition,
    delete_file,
    extension_of,
    get_file,
    list_files,
    storage_lock,
    summary,
    view_grant,
    view_token,
)
from app.core.rag_manager import get_rag_system
from app.core.user_context import get_current_user_id
from app.core.error_response import SafeClientError, build_error_payload
from app.core.request_context import current_request_id
from app.rag.agent import ModelCallFailed
from app.services.chat_generations import STOPPED_EVENT, Generation, generations, sse_event
from datetime import datetime
from typing import Any, AsyncIterator, Callable, Dict, List, NamedTuple, Optional, Tuple
import asyncio
import contextlib
import logging
import re
import secrets
logger = logging.getLogger(__name__)
import json
from app.core.config import settings
from app.core.limits import (
    ACCESS_RECHECK_SECONDS,
    CHAT_ATTACHMENT_EXTRACTION_LIMITS,
    CONVERSATION_BUSY_GRACE_SECONDS,
    FILE_VIEW_TOKEN_SECONDS,
    MAX_CONCURRENT_CHAT_STREAMS_PER_USER,
    MAX_GENERATION_FOLLOWERS,
    MAX_QUESTION_ANSWER_CHARS,
)
from app.services.external_tool_definitions import split_option_values
from app.services.file_builders import ExtractionBusy, extraction_slots
from app.services.file_preview import HTML_EXTENSIONS, preview_json, recent_pdfs, render_pdf_page, without_outside_connections
from app.rag.tool_approval import approval_broker
from app.services.llm_connections import chat_option, connections_for_user, models_of, requires_public_address, resolve_chat_endpoint, visible_to
from app.services.agent_instructions import AccountNotFound, get_instructions, instructions_prompt, set_instructions
from pydantic import BaseModel, Field, ValidationError
from starlette.requests import ClientDisconnect
router = APIRouter()
chat_service = ChatService()
_active_streams: Dict[int, int] = {}
def _has_stream_slot(user_id: int) -> bool:
    return _active_streams.get(user_id, 0) < MAX_CONCURRENT_CHAT_STREAMS_PER_USER
def _acquire_stream_slot(user_id: int) -> bool:
    if not _has_stream_slot(user_id):
        return False
    _active_streams[user_id] = _active_streams.get(user_id, 0) + 1
    return True
def _release_stream_slot(user_id: int) -> None:
    remaining = _active_streams.get(user_id, 0) - 1
    if remaining > 0:
        _active_streams[user_id] = remaining
    else:
        _active_streams.pop(user_id, None)
def _stream_limit_detail() -> str:
    return f"每位使用者最多同時進行 {MAX_CONCURRENT_CHAT_STREAMS_PER_USER} 個對話回應，請等待目前的回應完成"
CONVERSATION_BUSY_DETAIL = "這個對話正在產生回答，請等它完成或先停止"
RETRY_NOT_LATEST_DETAIL = "這則訊息已經有後續內容，無法重新產生，請重新輸入問題"
NO_GENERATION_DETAIL = "這個對話目前沒有正在產生的回答"
CONVERSATION_NOT_FOUND_DETAIL = "找不到該對話"
TOO_MANY_FOLLOWERS_DETAIL = "這個回答已經在太多分頁中開啟，請先關閉其他分頁"
ACCESS_CHANGED_DETAIL = "你的帳號或這個 API 連線的使用權限已變更，回答已停止"
FILE_VIEWER_COOKIE = "askmiao_file_viewer"
FILE_VIEWER_COOKIE_PATH = "/api/chat/files"
FILE_VIEWER_PATTERN = re.compile(r"[\w-]{43}", re.ASCII)
SSE_HEADERS = {
    "Cache-Control": "no-store",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no"
}
_busy_conversations: Dict[int, asyncio.Event] = {}
class _ConversationClaim:
    def __init__(self, conversation_id: int):
        self.conversation_id = conversation_id
        self.released = asyncio.Event()
        _busy_conversations[conversation_id] = self.released
    def release(self) -> None:
        if _busy_conversations.get(self.conversation_id) is self.released:
            del _busy_conversations[self.conversation_id]
        self.released.set()
async def _claim_conversation(conversation_id: int) -> _ConversationClaim:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + CONVERSATION_BUSY_GRACE_SECONDS
    while (busy := _busy_conversations.get(conversation_id)) is not None:
        try:
            await asyncio.wait_for(busy.wait(), deadline - loop.time())
        except TimeoutError:
            raise HTTPException(status_code=409, detail=CONVERSATION_BUSY_DETAIL)
    return _ConversationClaim(conversation_id)
@router.get("/models")
def get_available_models(
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id)
):
    return {"connections": [chat_option(c) for c in connections_for_user(db, user_id)], "web_search_enabled": settings.ENABLE_WEB_SEARCH}
@router.get("/tools")
def get_available_tools(user_id: int = Depends(get_current_user_id)):
    try:
        tool_defs, _ = split_option_values(get_rag_system().pipeline.tool_registry.get_tool_definitions(user_id))
        return {
            "status": "success",
            "tools": tool_defs
        }
    except Exception as e:
        error_payload = build_error_payload(logger, "取得可用工具清單失敗", e)
        from app.rag.tools import ResearchToolRegistry
        tool_defs, _ = split_option_values(ResearchToolRegistry().get_tool_definitions(user_id))
        return {
            "status": "partial",
            "tools": tool_defs,
            "error": error_payload["detail"],
            "error_id": error_payload["error_id"],
            "request_id": error_payload["request_id"]
        }
async def _read_message(request: Request) -> MessageCreate:
    try:
        return MessageCreate.model_validate_json(b"".join([chunk async for chunk in request.stream()]))
    except ClientDisconnect:
        raise HTTPException(status_code=400, detail="訊息沒有傳送完成，請重新送出")
    except ValidationError as e:
        errors = e.errors(include_url=False, include_context=False, include_input=False)
        raise RequestValidationError([{**error, "loc": ("body", *error["loc"])} for error in errors])
MESSAGE_SCHEMA = MessageCreate.model_json_schema(ref_template="#/components/schemas/{model}")
@router.post("/send", responses={422: {"description": "Validation Error"}}, openapi_extra={
    "requestBody": {"required": True, "content": {"application/json": {"schema": MESSAGE_SCHEMA}}}
})
async def send_message(
    message_data: MessageCreate = Depends(_read_message),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id)
):
    access = await asyncio.to_thread(_access_state, db, user_id, message_data.connection_id, message_data.model_name)
    if access.account is None:
        raise HTTPException(status_code=401, detail="認證權杖無效：驗證失敗", headers={"WWW-Authenticate": "Bearer"})
    try:
        endpoint = await asyncio.to_thread(
            resolve_chat_endpoint, db, user_id, message_data.connection_id, message_data.model_name
        )
    except SafeClientError as e:
        raise HTTPException(status_code=400, detail=str(e))
    retry = None
    claim_id = None
    if message_data.retry_message_id is not None:
        retry = await asyncio.to_thread(chat_service.get_owned_message, db, message_data.retry_message_id, user_id)
        if retry is None:
            raise HTTPException(status_code=404, detail="找不到這則訊息")
        if message_data.conversation_id is not None and message_data.conversation_id != retry.conversation_id:
            raise HTTPException(status_code=409, detail=RETRY_NOT_LATEST_DETAIL)
        claim_id = retry.conversation_id
    elif message_data.conversation_id is not None and await asyncio.to_thread(
        chat_service.owns_conversation, db, message_data.conversation_id, user_id
    ):
        claim_id = message_data.conversation_id
    await asyncio.to_thread(db.close)
    claim = await _claim_conversation(claim_id) if claim_id is not None else None
    has_slot = False
    try:
        if not _has_stream_slot(user_id):
            raise HTTPException(status_code=429, detail=_stream_limit_detail())
        replaced_answers: List[int] = []
        if retry is not None:
            replaced = await asyncio.to_thread(chat_service.answers_replaced_by_retry, db, retry) if retry.is_user else None
            if replaced is None:
                raise HTTPException(status_code=409, detail=RETRY_NOT_LATEST_DETAIL)
            replaced_answers = replaced
            attachments, save_extracted_texts = await asyncio.to_thread(chat_service.retry_attachments, db, retry, user_id)
            query = retry.content
            conv_id = retry.conversation_id
            user_message_id = retry.id
            attachment_file_ids = [att.get("file_id") for att in attachments]
        else:
            attachments = message_data.attachments or []
            async with (storage_lock if attachments else contextlib.nullcontext()):
                try:
                    user_message = await asyncio.to_thread(
                        chat_service.save_user_message,
                        db,
                        user_id,
                        message_data.content,
                        message_data.conversation_id,
                        attachments,
                        message_data.model_name,
                    )
                except AttachmentQuotaExceeded:
                    raise HTTPException(status_code=413, detail="儲存空間已達上限，請刪除部分對話或對話檔案後再試")
                except ConversationFileError as e:
                    raise HTTPException(status_code=400, detail=str(e))
            query = message_data.content
            conv_id = user_message.conversation_id
            user_message_id = user_message.id
            attachment_file_ids = [att.file_id for att in attachments]
            save_extracted_texts = True
            if claim is None or claim.conversation_id != conv_id:
                if claim is not None:
                    claim.release()
                claim = await _claim_conversation(conv_id)
        conversation_history = await asyncio.to_thread(
            chat_service.get_recent_history,
            db,
            conv_id,
            before_message_id=user_message_id,
            limit=settings.CONVERSATION_HISTORY_MESSAGES
        )
        instructions = await asyncio.to_thread(instructions_prompt, db, user_id)
        title = await asyncio.to_thread(chat_service.conversation_title, db, conv_id)
        if title is None:
            raise HTTPException(status_code=404, detail=CONVERSATION_NOT_FOUND_DETAIL)
        bind = db.get_bind()
        has_slot = _acquire_stream_slot(user_id)
        if has_slot:
            await asyncio.to_thread(chat_service.delete_messages, db, replaced_answers)
        await asyncio.to_thread(db.close)
    except BaseException:
        if has_slot:
            _release_stream_slot(user_id)
        if claim is not None:
            claim.release()
        raise
    if not has_slot:
        claim.release()
        return _event_stream(_single_event("error", {"detail": _stream_limit_detail()}))
    generation = Generation(user_id, conv_id, user_message_id, title)
    generations.start(generation, _run_generation(
        generation,
        claim,
        access,
        bind=bind,
        message_data=message_data,
        endpoint=endpoint,
        query=query,
        conversation_history=conversation_history,
        attachments=attachments,
        attachment_file_ids=attachment_file_ids,
        save_extracted_texts=save_extracted_texts,
        instructions=instructions,
    ))
    return _event_stream(generation.subscribe())
def _event_stream(events: AsyncIterator[str]) -> StreamingResponse:
    return StreamingResponse(events, media_type="text/event-stream", headers=SSE_HEADERS)
class _FollowerStream(StreamingResponse):
    def __init__(self, generation: Generation):
        super().__init__(generation.subscribe(), media_type="text/event-stream", headers=SSE_HEADERS)
        self._generation = generation
    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        self._generation.followers += 1
        try:
            await super().__call__(scope, receive, send)
        finally:
            self._generation.followers -= 1
async def _single_event(name: str, data: Dict[str, Any]) -> AsyncIterator[str]:
    yield sse_event(name, data)
def _save_attachment_texts(bind: Any, generation: Generation, contents: List[Optional[str]]) -> None:
    with Session(bind=bind) as session:
        chat_service.save_attachment_texts(
            session, generation.user_id, generation.conversation_id, generation.user_message_id, contents
        )
def _save_answer(bind: Any, user_id: int, content: str, conversation_id: int, context: str, model_name: str) -> Optional[int]:
    with Session(bind=bind) as session:
        message = chat_service.save_message(session, user_id, content, False, conversation_id, context, model_name=model_name)
        return message.id if message else None
class _Access(NamedTuple):
    account: Optional[datetime]
    usable: bool
    public_only: bool
    def withdrawn_since(self, before: "_Access") -> bool:
        return self.account != before.account or not self.usable or (self.public_only and not before.public_only)
def _access_state(db: Session, user_id: int, connection_id: int, model_name: str) -> _Access:
    account = db.query(User.tokens_valid_after).filter(User.id == user_id, User.is_active.is_(True)).scalar()
    connection = db.get(LlmConnection, connection_id)
    usable = connection is not None and visible_to(connection, user_id) and model_name in models_of(connection)
    return _Access(account, usable, usable and requires_public_address(db, connection))
def _current_access(bind: Any, user_id: int, connection_id: int, model_name: str) -> _Access:
    with Session(bind=bind) as session:
        return _access_state(session, user_id, connection_id, model_name)
async def _stop_when_access_is_withdrawn(generation: Generation, access: _Access, bind: Any, connection_id: int, model_name: str) -> None:
    while True:
        await asyncio.sleep(ACCESS_RECHECK_SECONDS)
        try:
            current = await asyncio.to_thread(_current_access, bind, generation.user_id, connection_id, model_name)
        except Exception as e:
            logger.warning("檢查回答的使用權限失敗: %s", type(e).__name__)
            continue
        if current.withdrawn_since(access):
            generation.stop_reason = ACCESS_CHANGED_DETAIL
            await generation.stop()
            return
async def _run_generation(generation: Generation, claim: _ConversationClaim, access: _Access, **request: Any) -> None:
    outcome: Tuple[str, Dict[str, Any]] = (STOPPED_EVENT, {"conversation_id": generation.conversation_id})
    message_data = request["message_data"]
    watch = asyncio.create_task(
        _stop_when_access_is_withdrawn(generation, access, request["bind"], message_data.connection_id, message_data.model_name)
    )
    try:
        outcome = await _answer(generation, **request)
    except asyncio.CancelledError:
        if generation.stop_reason is not None:
            outcome = ("error", {"detail": generation.stop_reason, "request_id": current_request_id()})
    finally:
        watch.cancel()
        _release_stream_slot(generation.user_id)
        claim.release()
        generations.remove(generation)
        generation.finish(*outcome)
async def _answer(
    generation: Generation,
    *,
    bind: Any,
    message_data: MessageCreate,
    endpoint: Any,
    query: str,
    conversation_history: List[Dict[str, str]],
    attachments: List[Any],
    attachment_file_ids: List[Optional[int]],
    save_extracted_texts: bool,
    instructions: str,
) -> Tuple[str, Dict[str, Any]]:
    user_id = generation.user_id
    conv_id = generation.conversation_id
    user_message_id = generation.user_message_id
    try:
        generation.emit("start", {
            "conversation_id": conv_id,
            "user_message_id": user_message_id,
            "attachment_file_ids": attachment_file_ids,
        })
        rag_system = get_rag_system()
        collected_tokens = ""
        collected_sources = []
        collected_sources_detail = []
        collected_research_trace = []
        collected_plan = None
        collected_files = []
        truncated = False
        incomplete = False
        error_id = None
        events = rag_system.generate_response_stream(
            query,
            conversation_history=conversation_history,
            endpoint=endpoint,
            model_name=message_data.model_name,
            reasoning_effort=message_data.reasoning_effort,
            attachments=attachments,
            approval_user_id=user_id,
            conversation_id=conv_id,
            mode=message_data.mode,
            instructions=instructions,
            allow_web=message_data.allow_web
        )
        async with contextlib.aclosing(events):
            async for event_item in events:
                ev = event_item.get("event")
                data = event_item.get("data", {})
                if ev in ("approval_required", "approval_resolved", "question", "question_resolved", "step_start"):
                    generation.emit(ev, data)
                elif ev == "attachments_extracted" and save_extracted_texts:
                    await asyncio.to_thread(_save_attachment_texts, bind, generation, data["contents"])
                elif ev == "step_end":
                    collected_research_trace.append(data)
                    generation.emit(ev, data)
                elif ev == "plan":
                    collected_plan = data.get("items")
                    generation.emit(ev, data)
                elif ev == "file":
                    collected_files.append(data)
                    generation.emit(ev, data)
                elif ev == "token":
                    content = data.get("content", "")
                    collected_tokens += content
                    generation.emit_text(content)
                elif ev == "answer_reset":
                    collected_tokens = data.get("content", "")
                    generation.emit(ev, data)
                elif ev == "sources":
                    collected_sources = data.get("sources", [])
                    collected_sources_detail = data.get("sources_detail", [])
                    generation.emit(ev, data)
                elif ev == "done":
                    collected_tokens = data.get("answer") or collected_tokens
                    if not collected_sources:
                        collected_sources = data.get("sources", [])
                        collected_sources_detail = data.get("sources_detail", [])
                    if not collected_research_trace:
                        collected_research_trace = data.get("research_trace", [])
                    if collected_plan is None:
                        collected_plan = data.get("plan")
                    truncated = data.get("truncated") is True
                    incomplete = data.get("incomplete") is True
                    error_id = data.get("error_id")
        result = {
            "sources": collected_sources,
            "sources_detail": collected_sources_detail,
            "research_trace": collected_research_trace,
            "plan": collected_plan,
            "files": collected_files,
            "truncated": truncated,
            "incomplete": incomplete,
            "error_id": error_id
        }
        generation.saving = True
        message_id = await asyncio.to_thread(
            _save_answer, bind, user_id, collected_tokens, conv_id, json.dumps(result, ensure_ascii=False), message_data.model_name
        )
        return "done", {"message_id": message_id, "conversation_id": conv_id, "answer": collected_tokens, **result}
    except ModelCallFailed as e:
        return "error", {"detail": str(e), "error_id": e.error_id, "request_id": current_request_id()}
    except Exception as e:
        return "error", build_error_payload(logger, "處理訊息串流時發生錯誤", e)
def _active_generation(conversation_id: int, user_id: int) -> Generation:
    generation = generations.find(conversation_id, user_id)
    if generation is None:
        raise HTTPException(status_code=404, detail=NO_GENERATION_DETAIL)
    return generation
@router.get("/generations")
async def list_generations(user_id: int = Depends(get_current_user_id)):
    return {"generations": [generation.summary() for generation in generations.of_user(user_id)]}
@router.get("/conversations/{conversation_id}/generation")
async def follow_generation(
    conversation_id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id)
):
    await asyncio.to_thread(db.close)
    generation = _active_generation(conversation_id, user_id)
    if generation.followers >= MAX_GENERATION_FOLLOWERS:
        raise HTTPException(status_code=429, detail=TOO_MANY_FOLLOWERS_DETAIL)
    return _FollowerStream(generation)
@router.post("/conversations/{conversation_id}/generation/stop")
async def stop_generation(
    conversation_id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id)
):
    await asyncio.to_thread(db.close)
    await _active_generation(conversation_id, user_id).stop()
    return {"stopped": True}
class ToolApprovalDecision(BaseModel):
    approved: bool
    remember: bool = False
@router.post("/approvals/{approval_id}")
async def resolve_tool_approval(
    approval_id: str,
    decision: ToolApprovalDecision,
    user_id: int = Depends(get_current_user_id)
):
    if not approval_broker.resolve(approval_id, user_id, decision.approved, decision.remember):
        raise HTTPException(status_code=404, detail="找不到待核准的工具呼叫，可能已逾時或已處理")
    return {"approval_id": approval_id, "approved": decision.approved, "remember": decision.approved and decision.remember}
@router.get("/instructions")
def get_personal_instructions(db: Session = Depends(get_db), user_id: int = Depends(get_current_user_id)):
    return {"content": get_instructions(db, user_id)}
@router.put("/instructions")
def update_personal_instructions(
    update: AgentInstructionsUpdate,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id)
):
    try:
        return {"content": set_instructions(db, user_id, update.content)}
    except AccountNotFound:
        raise HTTPException(status_code=404, detail="這個帳號已不存在，沒有儲存個人指示")
class QuestionAnswer(BaseModel):
    answer: str = Field(min_length=1, max_length=MAX_QUESTION_ANSWER_CHARS)
@router.post("/questions/{question_id}")
async def answer_agent_question(
    question_id: str,
    reply: QuestionAnswer,
    user_id: int = Depends(get_current_user_id)
):
    answer = reply.answer.strip()
    if not answer:
        raise HTTPException(status_code=422, detail="回答不可空白")
    if not approval_broker.answer(question_id, user_id, answer):
        raise HTTPException(status_code=404, detail="找不到等待回答的問題，可能已逾時或已回答")
    return {"question_id": question_id, "answered": True}
@router.get("/conversations", response_model=List[ConversationResponse])
def get_conversations(
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id)
):
    conversations = chat_service.get_user_conversations(db, user_id)
    return conversations
@router.get("/conversations/{conversation_id}", response_model=ConversationResponse)
def get_conversation(
    conversation_id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id)
):
    conversation = chat_service.get_conversation_with_messages(db, conversation_id, user_id)
    if not conversation:
        raise HTTPException(status_code=404, detail=CONVERSATION_NOT_FOUND_DETAIL)
    
    return conversation
@router.get("/conversations/{conversation_id}/messages")
def get_conversation_messages_endpoint(
    conversation_id: int,
    limit: int = 100,
    offset: int = 0,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id)
):
    messages = chat_service.get_conversation_messages(db, conversation_id, user_id, limit=limit, offset=offset)
    return messages
@router.post("/conversations", response_model=ConversationResponse)
def create_conversation(
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id)
):
    conversation = chat_service.create_conversation(db, user_id)
    return ConversationResponse(
        id=conversation.id,
        title=conversation.title,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        messages=[]
    )
@router.delete("/conversations/{conversation_id}")
async def delete_conversation(
    conversation_id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id)
):
    generation = generations.find(conversation_id, user_id)
    if generation is not None:
        await asyncio.to_thread(db.close)
        await generation.stop()
    success = await asyncio.to_thread(chat_service.delete_conversation, db, conversation_id, user_id)
    if not success:
        raise HTTPException(status_code=404, detail=CONVERSATION_NOT_FOUND_DETAIL)
    return {"message": "對話已刪除"}
@router.get("/conversations/{conversation_id}/files")
def list_conversation_files(
    conversation_id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id)
):
    owned = db.query(Conversation.id).filter(Conversation.id == conversation_id, Conversation.user_id == user_id).first()
    if not owned:
        raise HTTPException(status_code=404, detail=CONVERSATION_NOT_FOUND_DETAIL)
    return {"files": [summary(file) for file in list_files(db, conversation_id, user_id)]}
def _owned_file(db: Session, file_id: int, user_id: int, with_data: bool):
    try:
        return get_file(db, file_id, user_id, None, with_data=with_data)
    except ConversationFileError:
        raise HTTPException(status_code=404, detail="找不到這個檔案")
def _preview_bytes(bind: Any, file) -> bytes:
    def load() -> bytes:
        with Session(bind=bind) as session:
            return _owned_file(session, file.id, file.user_id, with_data=True).data
    return recent_pdfs.get((file.id, str(file.created_at)), load) if extension_of(file.filename) == ".pdf" else load()
def _file_preview(bind: Any, file) -> bytes:
    return preview_json(file.filename, _preview_bytes(bind, file), CHAT_ATTACHMENT_EXTRACTION_LIMITS, True)
def _file_page(bind: Any, file, page: int) -> bytes:
    return render_pdf_page(_preview_bytes(bind, file), page)
async def _read_in_slot(db: Session, file_id: int, user_id: int, read: Callable[..., Any], *args: Any) -> Any:
    file = await asyncio.to_thread(_owned_file, db, file_id, user_id, False)
    bind = db.get_bind()
    await asyncio.to_thread(db.close)
    try:
        return await extraction_slots.run(user_id, read, bind, file, *args)
    except ExtractionBusy as e:
        raise HTTPException(status_code=429, detail=str(e))
def html_view_policy(run_scripts: bool) -> str:
    ancestors = " ".join(["'self'", *settings.allowed_origins_list])
    scripts = "sandbox allow-scripts; script-src 'unsafe-inline'" if run_scripts else "sandbox; script-src 'none'"
    return (
        f"{scripts}; default-src 'none'; style-src 'unsafe-inline'; "
        f"img-src data: blob:; font-src data:; media-src data: blob:; base-uri 'none'; form-action 'none'; frame-ancestors {ancestors}"
    )
@router.get("/files/{file_id}")
def download_conversation_file(
    file_id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id)
):
    file = _owned_file(db, file_id, user_id, with_data=True)
    return Response(
        content=file.data,
        media_type=file.media_type,
        headers={
            "Content-Disposition": content_disposition(file.filename),
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
@router.get("/files/{file_id}/preview")
async def preview_conversation_file(
    file_id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id)
):
    return Response(content=await _read_in_slot(db, file_id, user_id, _file_preview), media_type="application/json")
@router.get("/files/{file_id}/pages/{page}")
async def conversation_file_page(
    file_id: int,
    page: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id)
):
    try:
        image = await _read_in_slot(db, file_id, user_id, _file_page, page)
    except ConversationFileError:
        raise HTTPException(status_code=404, detail="找不到這一頁")
    return Response(content=image, media_type="image/png", headers={"Cache-Control": "private, no-store"})
class HtmlViewRequest(BaseModel):
    run_scripts: bool
@router.post("/files/{file_id}/view-token")
def create_conversation_file_view_token(
    file_id: int,
    view: HtmlViewRequest,
    response: Response,
    viewer: Optional[str] = Cookie(default=None, alias=FILE_VIEWER_COOKIE),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id)
):
    file = _owned_file(db, file_id, user_id, with_data=False)
    if extension_of(file.filename) not in HTML_EXTENSIONS:
        raise HTTPException(status_code=400, detail="只有網頁檔（.html）可以預覽成網頁")
    if viewer is None or not FILE_VIEWER_PATTERN.fullmatch(viewer):
        viewer = secrets.token_urlsafe(32)
    response.set_cookie(
        key=FILE_VIEWER_COOKIE,
        value=viewer,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite="none" if settings.COOKIE_SAMESITE.lower() == "none" else "strict",
        max_age=FILE_VIEW_TOKEN_SECONDS,
        path=FILE_VIEWER_COOKIE_PATH,
    )
    return {"token": view_token(user_id, file.id, view.run_scripts, viewer), "expires_in": FILE_VIEW_TOKEN_SECONDS}
@router.get("/files/{file_id}/view")
def view_conversation_file(
    file_id: int,
    token: str,
    viewer: Optional[str] = Cookie(default=None, alias=FILE_VIEWER_COOKIE),
    opened_as: Optional[str] = Header(default=None, alias="Sec-Fetch-Dest"),
    db: Session = Depends(get_db)
):
    grant = view_grant(token, file_id, viewer or "") if opened_as in (None, "iframe") else None
    if grant is None or not db.query(User.id).filter(User.id == grant[0], User.is_active.is_(True)).first():
        raise HTTPException(status_code=403, detail="預覽連結無效或已過期，請重新開啟預覽")
    owner, run_scripts = grant
    file = _owned_file(db, file_id, owner, with_data=True)
    if extension_of(file.filename) not in HTML_EXTENSIONS:
        raise HTTPException(status_code=404, detail="找不到這個檔案")
    return Response(
        content=without_outside_connections(file.data),
        media_type="text/html; charset=utf-8",
        headers={
            "Content-Security-Policy": html_view_policy(run_scripts),
            "Cache-Control": "private, no-store",
            "Referrer-Policy": "no-referrer",
            "X-DNS-Prefetch-Control": "off",
            "X-Content-Type-Options": "nosniff",
        },
    )
@router.delete("/files/{file_id}")
def delete_conversation_file(
    file_id: int,
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id)
):
    try:
        removed = delete_file(db, file_id, user_id, None)
    except ConversationFileError:
        raise HTTPException(status_code=404, detail="找不到這個檔案")
    return {"file": removed}