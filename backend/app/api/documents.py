from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile, File
from fastapi.responses import Response
from sqlalchemy.orm import Session
from app.models.database import get_db
from app.models import Document as DBDocument, RagChunk
from app.core.rag_manager import get_rag_system
from app.services.document_removal import remove_document
from app.core.user_context import get_current_user_id
from app.core.jwt_auth import get_current_admin_user
from app.core.limits import ADMIN_UPLOAD_EXTRACTION_LIMITS, MAX_DOCUMENT_CHUNKS, MAX_FILENAME_BYTES, MAX_FILES_PER_UPLOAD, MAX_STARTUP_INDEX_ATTEMPTS
from app.core.security_logging import log_security_event
from app.rag.tools import invalidate_knowledge_base_description
from app.services.conversation_files import ConversationFileError
from app.services.document_processor import DocumentLimitExceeded, DocumentProcessor, DocumentRejected
from app.services.file_builders import ExtractionBusy, extraction_slots
from app.services.file_preview import preview_json, render_pdf_page, text_preview
from app.services.pdf_service import pdf_pages
from app.services.structured_data import ExtractionResult, record_chunks
from app.services.system_models import page_ocr, system_model_target
from pydantic import BaseModel
import re
import asyncio
from langchain_core.documents import Document as LangChainDocument
import os
from typing import Callable, List, Optional, Tuple
import logging
from datetime import datetime
from app.core.config import settings
logger = logging.getLogger(__name__)
router = APIRouter()
MAX_FILE_SIZE_MB = settings.MAX_FILE_SIZE_MB
MAX_DOCUMENT_TEXT_CHARS = MAX_FILE_SIZE_MB * 1024 * 1024
UPLOAD_DIR = settings.UPLOAD_DIR
ALLOWED_EXTENSIONS = DocumentProcessor.SUPPORTED_EXTENSIONS
PDF_EXTENSION = ".pdf"
Q_LINE_PATTERN = re.compile(r"\s*[QＱ]\s*[：:]\s*(.*)")
A_LINE_PATTERN = re.compile(r"\s*[AＡ]\s*[：:]\s*(.*)")
def validate_filename(filename: str) -> str:
    dangerous_chars = ['/', '\\', '..', '<', '>', ':', '"', '|', '?', '*', '\0']
    for char in dangerous_chars:
        if char in filename:
            raise ValueError(f"檔名包含不允許的字元: {char}")
    from pathlib import Path
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError(f"不允許的檔案類型: {ext}")
    if len(filename.encode("utf-8")) > MAX_FILENAME_BYTES:
        raise ValueError("檔名過長")
    return filename.replace(" ", "_")
def split_faq(text: str):
    pairs = []
    question = None
    answer = None
    def flush():
        if question is not None and answer is not None:
            q = "\n".join(question).strip()
            a = "\n".join(answer).strip()
            if q and a:
                pairs.append((q, a))
    for line in text.splitlines():
        q_match = Q_LINE_PATTERN.match(line)
        if q_match and (question is None or answer is not None):
            flush()
            question = [q_match.group(1)]
            answer = None
            continue
        if question is None:
            if line.strip():
                return []
            continue
        if answer is None:
            a_match = A_LINE_PATTERN.match(line)
            if a_match:
                answer = [a_match.group(1)]
            else:
                question.append(line)
        else:
            answer.append(line)
    flush()
    return pairs
def ensure_indexable(extraction: ExtractionResult) -> None:
    if not extraction.records and len(extraction.text or "") > MAX_DOCUMENT_TEXT_CHARS:
        raise DocumentLimitExceeded(f"文件的文字內容超過 {MAX_DOCUMENT_TEXT_CHARS} 字，請拆成較小的檔案")
def process_document_for_rag(
    extraction: ExtractionResult, metadata: dict, rag_system
) -> Tuple[List[LangChainDocument], int, int]:
    if extraction.records:
        langchain_docs = [
            LangChainDocument(page_content=text, metadata={**metadata, **record_metadata})
            for record in extraction.records
            for text, record_metadata in record_chunks(record, rag_system.chunk_size)
        ]
        logger.info(f"檢測到 {len(extraction.records)} 筆結構化記錄，切成 {len(langchain_docs)} 個片段")
        return langchain_docs, 0, len(extraction.records)
    ensure_indexable(extraction)
    content = extraction.text
    qa_pairs = []
    if not extraction.structured_format:
        try:
            qa_pairs = split_faq(content)
        except Exception:
            qa_pairs = []
    if 0 < len(qa_pairs) <= MAX_DOCUMENT_CHUNKS:
        langchain_docs = []
        for i, (q, a) in enumerate(qa_pairs):
            chunk_content = f"Q：{q}\nA：{a}"
            qa_metadata = {
                **metadata,
                "qa_index": i,
                "question": q[:2000],
                "preserve_whole": len(chunk_content) <= rag_system.chunk_size
            }
            langchain_docs.append(LangChainDocument(
                page_content=chunk_content,
                metadata=qa_metadata
            ))
        logger.info(f"檢測到 {len(qa_pairs)} 個 Q&A 對，不超過切塊長度者作為完整塊處理")
        return langchain_docs, len(qa_pairs), 0
    pages = pdf_pages(content) if metadata["source"].lower().endswith(PDF_EXTENSION) else []
    if 0 < len(pages) <= MAX_DOCUMENT_CHUNKS:
        return [
            LangChainDocument(page_content=body, metadata={**metadata, "page": page})
            for page, body in pages
        ], 0, 0
    langchain_docs = [LangChainDocument(
        page_content=content,
        metadata=metadata
    )]
    return langchain_docs, 0, 0
async def reextract_or_stored(
    doc, missing_source_files: List[str], ocr: Optional[Callable[[bytes], str]]
) -> ExtractionResult:
    file_path = os.path.join(UPLOAD_DIR, doc.filename)
    if not os.path.exists(file_path):
        missing_source_files.append(doc.filename)
        return DocumentProcessor.stored_text_extraction(doc.filename, doc.content)
    try:
        extraction = await asyncio.to_thread(
            DocumentProcessor.extract_document, file_path, doc.file_type or "text/plain", ADMIN_UPLOAD_EXTRACTION_LIMITS, ocr
        )
    except Exception as e:
        logger.warning(f"重新擷取檔案 {doc.filename} 失敗，使用資料庫快取: {e}")
        return DocumentProcessor.stored_text_extraction(doc.filename, doc.content)
    if not extraction.text or not extraction.text.strip():
        return DocumentProcessor.stored_text_extraction(doc.filename, doc.content)
    doc.content = extraction.text.strip()
    return extraction
_rebuild_lock = asyncio.Lock()
def remove_unfinished_chunks(db: Session) -> List[int]:
    unfinished = db.query(DBDocument.id).filter(DBDocument.is_processed.isnot(True))
    removed = db.query(RagChunk).filter(RagChunk.document_id.in_(unfinished)).delete(synchronize_session=False)
    db.commit()
    if removed:
        logger.warning(f"已移除 {removed} 個索引未完成的文件片段，稍後重新建立")
    return [document_id for document_id, in unfinished.order_by(DBDocument.id)]
def _set_index_attempts(db: Session, document_id: int, attempts: int) -> bool:
    db.rollback()
    updated = db.query(DBDocument).filter(DBDocument.id == document_id).update({"index_attempts": attempts}, synchronize_session=False)
    db.commit()
    return bool(updated)
async def index_unprocessed_documents(db: Session, document_ids: List[int]) -> None:
    async with _rebuild_lock:
        rag_system = get_rag_system()
        ocr = page_ocr(system_model_target(db, "pdf_ocr"))
        missing_source_files = []
        for document_id in document_ids:
            doc = db.get(DBDocument, document_id)
            if doc is None or doc.is_processed:
                continue
            filename = doc.filename
            attempts = doc.index_attempts or 0
            if attempts >= MAX_STARTUP_INDEX_ATTEMPTS:
                logger.error(
                    f"文件 {document_id} ({filename}) 連續 {attempts} 次補建索引時服務中斷，不再自動重試；"
                    "可以用「重建索引」再試一次，仍然失敗時請刪除後重新上傳"
                )
                continue
            try:
                doc.index_attempts = attempts + 1
                db.commit()
                extraction = await reextract_or_stored(doc, missing_source_files, ocr)
                base_metadata = {
                    "source": filename,
                    "document_id": document_id,
                    "uploaded_by": doc.uploaded_by,
                    "content_type": doc.file_type,
                    "original_filename": filename
                }
                langchain_docs, _, _ = await asyncio.to_thread(
                    process_document_for_rag,
                    extraction,
                    base_metadata,
                    rag_system
                )
                added_chunks = await asyncio.to_thread(rag_system.add_documents, langchain_docs)
                doc.is_processed = True
                db.commit()
                logger.warning(f"文件 {document_id} ({filename}) 上傳時未完成索引，已補建 {added_chunks} 個切塊")
            except asyncio.CancelledError:
                _set_index_attempts(db, document_id, attempts)
                raise
            except Exception:
                if _set_index_attempts(db, document_id, 0):
                    logger.exception(f"補建文件 {document_id} ({filename}) 的索引失敗")
                else:
                    logger.info(f"文件 {document_id} ({filename}) 在補建索引時已刪除，略過")
        if missing_source_files:
            logger.warning(f"以下文件的原始檔已遺失，改以資料庫內容補建索引，請重新上傳: {missing_source_files}")
@router.post("/upload")
async def upload_document(
    request: Request,
    file: List[UploadFile] = File(...),
    db: Session = Depends(get_db),
    user_id: int = Depends(get_current_user_id),
    current_user: dict = Depends(get_current_admin_user)
):
    if not file or len(file) == 0:
        raise HTTPException(status_code=400, detail="請上傳至少一個文件")
    if len(file) > MAX_FILES_PER_UPLOAD:
        raise HTTPException(
            status_code=400, 
            detail=f"單次最多只能上傳 {MAX_FILES_PER_UPLOAD} 個檔案"
        )
    upload_dir = UPLOAD_DIR
    os.makedirs(upload_dir, exist_ok=True)
    ocr = page_ocr(system_model_target(db, "pdf_ocr"))
    summary_model = system_model_target(db, "document_summary")
    results = []
    for up in file:
        file_path = None
        stored_document = None
        try:
            try:
                safe_filename = validate_filename(up.filename or "")
            except ValueError as e:
                logger.warning(f"檔名驗證失敗: {up.filename} - {str(e)}")
                results.append({
                    "filename": up.filename,
                    "status": "failed",
                    "detail": "檔名驗證失敗: 無效的檔名或不允許的副檔名",
                    "http_status": 400
                })
                continue
            if not DocumentProcessor.validate_file_type(up.content_type, up.filename):
                results.append({
                    "filename": up.filename,
                    "status": "failed",
                    "detail": f"不支援的文件類型: {up.content_type}",
                    "http_status": 400
                })
                continue
            max_size = MAX_FILE_SIZE_MB * 1024 * 1024
            base_name, ext = os.path.splitext(safe_filename)
            file_path = os.path.join(upload_dir, safe_filename)
            counter = 1
            while os.path.exists(file_path) or db.query(DBDocument.id).filter(DBDocument.filename == safe_filename).first():
                suffix = f"_{counter}{ext}"
                kept_bytes = MAX_FILENAME_BYTES - len(suffix.encode("utf-8"))
                safe_filename = base_name.encode("utf-8")[:kept_bytes].decode("utf-8", "ignore") + suffix
                file_path = os.path.join(upload_dir, safe_filename)
                counter += 1
            bytes_written = 0
            with open(file_path, "wb") as buffer:
                while True:
                    chunk = await up.read(1024 * 1024)
                    if not chunk:
                        break
                    buffer.write(chunk)
                    bytes_written += len(chunk)
                    if bytes_written > max_size:
                        buffer.close()
                        if os.path.exists(file_path):
                            os.remove(file_path)
                        results.append({
                            "filename": up.filename,
                            "status": "failed",
                            "detail": f"文件大小不能超過 {MAX_FILE_SIZE_MB}MB",
                            "http_status": 400
                        })
                        break
            if bytes_written > max_size:
                continue
            try:
                extraction = await asyncio.to_thread(
                    DocumentProcessor.extract_document, file_path, up.content_type, ADMIN_UPLOAD_EXTRACTION_LIMITS, ocr
                )
                ensure_indexable(extraction)
                content = extraction.text
            except ValueError as ve:
                if os.path.exists(file_path):
                    os.remove(file_path)
                logger.warning("File extraction rejected for %s: %s", up.filename, str(ve))
                results.append({
                    "filename": safe_filename,
                    "status": "failed",
                    "detail": ve.reason if isinstance(ve, DocumentRejected) else "安全驗證失敗: 上傳的檔案未通過安全檢查",
                    "http_status": 400
                })
                continue
            except Exception as e:
                if os.path.exists(file_path):
                    os.remove(file_path)
                logger.exception("File processing error for %s", up.filename)
                results.append({
                    "filename": safe_filename,
                    "status": "failed",
                    "detail": "檔案處理錯誤: 內部錯誤，請聯絡系統管理員",
                    "http_status": 500
                })
                continue
            if not content or not content.strip():
                if os.path.exists(file_path):
                    os.remove(file_path)
                results.append({
                    "filename": safe_filename,
                    "status": "failed",
                    "detail": "無法從文件中擷取文字內容",
                    "http_status": 400
                })
                continue
            content = content.strip()
            existing = await asyncio.to_thread(
                lambda: db.query(DBDocument.id).filter(DBDocument.content == content).first()
            )
            if existing:
                logger.info(f"Duplicate upload detected for file {up.filename}; existing document id={existing.id}")
                try:
                    if os.path.exists(file_path):
                        os.remove(file_path)
                except Exception:
                    pass
                results.append({
                    "filename": safe_filename,
                    "status": "duplicate",
                    "detail": "內容已存在",
                    "existing_document_id": existing.id,
                    "http_status": 409
                })
                continue
            doc_desc = await DocumentProcessor.generate_document_summary_async(
                safe_filename, content, up.content_type or "", extraction, summary_model
            )
            document = DBDocument(
                filename=safe_filename,
                content=content,
                file_type=up.content_type,
                description=doc_desc,
                uploaded_by=user_id
            )
            db.add(document)
            db.commit()
            stored_document = document
            invalidate_knowledge_base_description()
            db.refresh(document)
            rag_system = get_rag_system()
            base_metadata = {
                "source": safe_filename,
                "document_id": document.id,
                "uploaded_by": user_id,
                "content_type": up.content_type,
                "original_filename": up.filename
            }
            logger.info(f"正在對文件 {safe_filename} ({len(content)} 字元) 進行切塊處理...")
            langchain_docs, qa_count, record_count = await asyncio.to_thread(
                process_document_for_rag, extraction, base_metadata, rag_system
            )
            logger.info(f"正在將文件 {safe_filename} 提交至 RAG 引擎進行切塊與向量化...")
            added_chunks = await asyncio.to_thread(rag_system.add_documents, langchain_docs)
            document.is_processed = True
            db.commit()
            invalidate_knowledge_base_description()
            logger.info(f"文件 {safe_filename} 成功入庫並完成向量索引 (共 {added_chunks} 塊)")
            log_security_event("ADMIN_DOCUMENT_UPLOADED", request=request, user_id=user_id, details={
                "document_id": document.id, "filename": safe_filename, "content_type": up.content_type, "chunks": added_chunks,
            })
            results.append({
                "filename": safe_filename,
                "status": "success",
                "document_id": document.id,
                "content_length": len(content),
                "content_type": up.content_type,
                "qa_detected": qa_count > 0,
                "qa_pairs": qa_count,
                "record_count": record_count,
                "warning": extraction.warning,
                "http_status": 201
            })
        except Exception as e:
            logger.exception("處理文件 %s 失敗", up.filename)
            try:
                db.rollback()
                if stored_document is not None:
                    await remove_document(db, stored_document)
            except Exception:
                logger.exception("清除上傳失敗的文件 %s 失敗", up.filename)
            try:
                if file_path and os.path.exists(file_path):
                    os.remove(file_path)
            except Exception:
                pass
            results.append({
                "filename": up.filename,
                "status": "failed",
                "detail": "內部錯誤，處理失敗。請聯絡系統管理員。",
                "http_status": 500
            })
    return {"results": results}
DOCUMENT_LIST_COLUMNS = (
    DBDocument.id,
    DBDocument.filename,
    DBDocument.file_type,
    DBDocument.description,
    DBDocument.uploaded_by,
    DBDocument.created_at,
    DBDocument.is_processed,
)
@router.get("/upload-limits")
def get_upload_limits(current_user: dict = Depends(get_current_admin_user)):
    return {"max_file_size_mb": MAX_FILE_SIZE_MB}
@router.get("/")
def get_documents(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    return [row._asdict() for row in db.query(*DOCUMENT_LIST_COLUMNS).all()]
class DocumentSummaryUpdate(BaseModel):
    description: str
def _document_source(db: Session, document_id: int) -> Tuple[DBDocument, Optional[str]]:
    doc = db.query(DBDocument).filter(DBDocument.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="找不到這份文件")
    path = os.path.join(UPLOAD_DIR, doc.filename)
    return doc, path if os.path.isfile(path) else None
def _read_file(path: str) -> bytes:
    with open(path, "rb") as handle:
        return handle.read()
def _stored_preview(filename: str, path: str) -> bytes:
    return preview_json(filename, _read_file(path), ADMIN_UPLOAD_EXTRACTION_LIMITS, False)
def _stored_page(path: str, page: int) -> bytes:
    return render_pdf_page(_read_file(path), page)
@router.get("/{document_id}/preview")
async def preview_document(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    doc, path = await asyncio.to_thread(_document_source, db, document_id)
    if path is None:
        return {**text_preview(doc.content or ""), "notice": "伺服器上找不到原始檔，以下是擷取出的文字"}
    await asyncio.to_thread(db.close)
    try:
        preview = await extraction_slots.run(current_user["user_id"], _stored_preview, doc.filename, path)
    except ExtractionBusy as e:
        raise HTTPException(status_code=429, detail=str(e))
    return Response(content=preview, media_type="application/json")
@router.get("/{document_id}/pages/{page}")
async def document_page(
    document_id: int,
    page: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    doc, path = await asyncio.to_thread(_document_source, db, document_id)
    if path is None:
        raise HTTPException(status_code=404, detail="伺服器上找不到原始檔")
    await asyncio.to_thread(db.close)
    try:
        image = await extraction_slots.run(current_user["user_id"], _stored_page, path, page)
    except ExtractionBusy as e:
        raise HTTPException(status_code=429, detail=str(e))
    except ConversationFileError:
        raise HTTPException(status_code=404, detail="找不到這一頁")
    return Response(content=image, media_type="image/png", headers={"Cache-Control": "private, no-store"})
def _log_summary_updated(request: Request, current_user: dict, document: DBDocument, regenerated: bool) -> None:
    log_security_event("ADMIN_DOCUMENT_SUMMARY_UPDATED", request=request, user_id=current_user["user_id"], details={
        "document_id": document.id, "filename": document.filename, "regenerated": regenerated,
    })
async def delete_document_and_log(db: Session, document: DBDocument, request: Optional[Request], current_user: dict) -> None:
    details = {"document_id": document.id, "filename": document.filename, "uploaded_by": document.uploaded_by}
    try:
        await remove_document(db, document)
    except Exception as e:
        log_security_event("ADMIN_DOCUMENT_DELETE_FAILED", request=request, user_id=current_user["user_id"], severity="WARNING", details={
            **details, "error": type(e).__name__,
        })
        raise
    log_security_event("ADMIN_DOCUMENT_DELETED", request=request, user_id=current_user["user_id"], details=details)
@router.post("/{document_id}/regenerate-summary")
async def regenerate_document_summary(
    document_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    document = db.query(DBDocument).filter(DBDocument.id == document_id).first()
    if not document:
        raise HTTPException(status_code=404, detail="文件不存在")
    new_desc = await DocumentProcessor.generate_document_summary_async(
        document.filename, document.content, document.file_type or "text/plain", None,
        system_model_target(db, "document_summary")
    )
    document.description = new_desc
    db.add(document)
    db.commit()
    invalidate_knowledge_base_description()
    db.refresh(document)
    _log_summary_updated(request, current_user, document, regenerated=True)
    return {
        "message": "文件大綱與摘要重新生成成功",
        "document_id": document.id,
        "description": new_desc
    }
@router.put("/{document_id}/summary")
async def update_document_summary(
    document_id: int,
    payload: DocumentSummaryUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    document = db.query(DBDocument).filter(DBDocument.id == document_id).first()
    if not document:
        raise HTTPException(status_code=404, detail="文件不存在")
    document.description = payload.description.strip()
    db.add(document)
    db.commit()
    invalidate_knowledge_base_description()
    db.refresh(document)
    _log_summary_updated(request, current_user, document, regenerated=False)
    return {
        "message": "文件大綱更新成功",
        "document_id": document.id,
        "description": document.description
    }
@router.delete("/{document_id}")
async def delete_document(
    document_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    document = db.query(DBDocument).filter(DBDocument.id == document_id).first()
    if not document:
        raise HTTPException(status_code=404, detail="文件不存在")
    await delete_document_and_log(db, document, request, current_user)
    return {"message": "文件刪除成功"}
@router.post("/rebuild-index")
async def rebuild_index(
    request: Request,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    if _rebuild_lock.locked():
        raise HTTPException(status_code=409, detail="索引重建或補建正在進行中，請等待完成後再試")
    async with _rebuild_lock:
        try:
            result = await _rebuild_all_documents(db, current_user)
        except HTTPException:
            log_security_event("ADMIN_INDEX_REBUILD_FAILED", request=request, user_id=current_user["user_id"], severity="ERROR")
            raise
        failed = [item["document_id"] for item in result["failed_documents"]]
        log_security_event("ADMIN_INDEX_REBUILT", request=request, user_id=current_user["user_id"], severity="WARNING" if failed else "INFO", details={
            "documents": result["document_count"], "chunks": result["chunk_count"],
            "failed_document_ids": failed, "missing_source_files": len(result["missing_source_files"]),
        })
        return result
async def _rebuild_all_documents(db: Session, current_user: dict):
    try:
        logger.info(f"管理員 {current_user.get('username', 'unknown')} 觸發完整索引重建（含重新切塊與補齊摘要）")
        rag_system = get_rag_system()
        logger.info("從資料庫重新載入文件...")
        documents_from_db = db.query(DBDocument).all()
        if not documents_from_db:
            logger.warning("資料庫中沒有文件")
            return {
                "message": "索引重建完成（沒有文件）",
                "document_count": 0,
                "chunk_count": 0,
                "qa_pairs_detected": 0,
                "records_detected": 0,
                "missing_source_files": [],
                "failed_documents": [],
                "timestamp": datetime.now().isoformat()
            }
        logger.info(f"用新設定重新處理 {len(documents_from_db)} 份文件（chunk_size={rag_system.chunk_size}, chunk_overlap={rag_system.chunk_overlap}）...")
        total_chunks = 0
        total_qa_pairs = 0
        total_records = 0
        missing_source_files = []
        failed_documents = []
        deleted_count = 0
        ocr = page_ocr(system_model_target(db, "pdf_ocr"))
        summary_model = system_model_target(db, "document_summary")
        for doc, document_id, filename in [(doc, doc.id, doc.filename) for doc in documents_from_db]:
            try:
                extraction = await reextract_or_stored(doc, missing_source_files, ocr)
                if not (doc.description or "").strip():
                    doc.description = await DocumentProcessor.generate_document_summary_async(
                        doc.filename, extraction.text, doc.file_type or "text/plain", extraction, summary_model
                    )
                db.add(doc)
                db.commit()
                invalidate_knowledge_base_description()
                base_metadata = {
                    "source": doc.filename,
                    "document_id": doc.id,
                    "uploaded_by": doc.uploaded_by,
                    "content_type": doc.file_type,
                    "original_filename": doc.filename
                }
                langchain_docs, qa_count, record_count = await asyncio.to_thread(
                    process_document_for_rag, extraction, base_metadata, rag_system
                )
                doc.is_processed = False
                doc.index_attempts = 0
                db.commit()
                await asyncio.to_thread(rag_system.remove_document_by_id, doc.id)
                chunks_added = await asyncio.to_thread(rag_system.add_documents, langchain_docs)
                doc.is_processed = True
                db.commit()
                total_chunks += chunks_added or 0
                total_qa_pairs += qa_count
                total_records += record_count
                logger.info(
                    f"處理文件 {doc.id} ({doc.filename}): {chunks_added} 個切塊（{qa_count} 個 Q&A 對、{record_count} 筆記錄）"
                )
            except Exception:
                db.rollback()
                if db.get(DBDocument, document_id) is None:
                    logger.info(f"文件 {document_id} ({filename}) 在重建索引時已刪除，略過")
                    deleted_count += 1
                    continue
                logger.exception(f"處理文件 {document_id} ({filename}) 失敗")
                failed_documents.append({"document_id": document_id, "filename": filename})
        doc_count = len(documents_from_db) - deleted_count
        vector_count = rag_system.index.ntotal
        logger.info(
            f"索引重建完成: {doc_count} 份文件 -> {vector_count} 個向量塊 "
            f"(含 {total_qa_pairs} 個 Q&A 對、{total_records} 筆結構化記錄)"
        )
        if missing_source_files:
            logger.warning(f"以下文件的原始檔已遺失，改以資料庫內容重建，請重新上傳: {missing_source_files}")
        if failed_documents:
            logger.warning(f"以下文件重建索引失敗: {failed_documents}")
        return {
            "message": (
                f"索引重建完成，但有 {len(failed_documents)} 份文件處理失敗"
                if failed_documents
                else "索引重建成功（已用新設定重新切塊，並替缺少摘要的文件生成 AI 智慧大綱）"
            ),
            "document_count": doc_count,
            "chunk_count": vector_count,
            "qa_pairs_detected": total_qa_pairs,
            "records_detected": total_records,
            "missing_source_files": missing_source_files,
            "failed_documents": failed_documents,
            "chunk_size": rag_system.chunk_size,
            "chunk_overlap": rag_system.chunk_overlap,
            "timestamp": datetime.now().isoformat()
        }
    except Exception as e:
        logger.exception("索引重建失敗")
        raise HTTPException(status_code=500, detail="索引重建失敗: 內部錯誤，請聯絡系統管理員")