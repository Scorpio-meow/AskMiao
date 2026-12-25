import asyncio
import logging
import os
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.rag_manager import get_rag_system
from app.models import Document, RagChunk
from app.rag.tools import invalidate_knowledge_base_description
logger = logging.getLogger(__name__)
async def remove_document(db: Session, document: Document) -> None:
    await asyncio.to_thread(_remove_document, db, document)
def _remove_document(db: Session, document: Document) -> None:
    document_id = document.id
    filename = document.filename
    db.query(RagChunk).filter(RagChunk.document_id == document_id).delete(synchronize_session=False)
    db.delete(document)
    db.commit()
    invalidate_knowledge_base_description()
    try:
        get_rag_system().remove_document_from_indices(document_id)
    finally:
        try:
            file_path = os.path.join(settings.UPLOAD_DIR, filename)
            if os.path.exists(file_path):
                os.remove(file_path)
        except Exception as e:
            logger.warning("Failed to remove physical file: %s", str(e))