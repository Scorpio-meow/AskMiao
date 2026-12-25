import asyncio
import logging
import time
from contextlib import asynccontextmanager
from typing import List
from fastapi import FastAPI
from app.core.config import settings
from app.core.limits import REPEATED_EVENT_WINDOW_SECONDS
from app.models.database import create_tables, SessionLocal
from app.tasks.uploads_watcher import watch_missing_uploads
from app.core.rag_manager import get_rag_system
from app.core.security_logging import flush_repeated_events
from app.api.documents import index_unprocessed_documents, remove_unfinished_chunks
from app.services.agent_skills import cleanup_staging_directories
from app.services.chat_generations import generations
logger = logging.getLogger(__name__)
async def summarize_repeated_events(interval: float) -> None:
    while True:
        await asyncio.sleep(interval)
        flush_repeated_events(time.monotonic() - REPEATED_EVENT_WINDOW_SECONDS)
async def finish_unprocessed_documents(document_ids: List[int]) -> None:
    try:
        with SessionLocal() as db:
            await index_unprocessed_documents(db, document_ids)
    except Exception:
        logger.exception("補建未完成的文件索引失敗")
@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting ChatBot application...")
    
    await create_tables()
    cleanup_staging_directories()
    
    with SessionLocal() as db:
        unfinished_documents = remove_unfinished_chunks(db)
    logger.info("Initializing global RAG system...")
    rag_system = get_rag_system()
    logger.info(f"RAG system initialized: {rag_system.get_vector_store_info()}")
    indexing_task = asyncio.create_task(finish_unprocessed_documents(unfinished_documents)) if unfinished_documents else None
    
    uploads_watcher_task = asyncio.create_task(
        watch_missing_uploads(settings.UPLOADS_WATCHER_INTERVAL)
    )
    app.state._uploads_watcher_task = uploads_watcher_task
    logger.info("Uploads watcher task started")
    event_summary_task = asyncio.create_task(summarize_repeated_events(REPEATED_EVENT_WINDOW_SECONDS))
    
    logger.info("ChatBot application startup complete")
    
    yield
    
    logger.info("Shutting down ChatBot application...")
    if indexing_task:
        indexing_task.cancel()
        await asyncio.wait([indexing_task])
    await generations.stop_all()

    task = getattr(app.state, '_uploads_watcher_task', None)
    if task:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        logger.info("Uploads watcher task stopped")
        
    event_summary_task.cancel()
    flush_repeated_events()
    logger.info("ChatBot application shutdown complete")