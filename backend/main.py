import os
import logging
import torch
import uvicorn
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from app import __version__
from app.core.config import settings
from app.core.error_response import invalid_request_response
from app.core.lifespan import lifespan
from app.core.limits import SHUTDOWN_GRACE_SECONDS
from app.core.security_logging import configure_log_handler, limit_malformed_request_logs, rotating_log_file_handler, security_log_is_failing
from app.middleware import setup_middlewares
from app.api import chat, admin, documents, auth, api_tools, mcp, skills, llm_connections
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
app_log_handler = configure_log_handler(rotating_log_file_handler('app.log'))
logging.basicConfig(level=settings.LOG_LEVEL, handlers=[configure_log_handler(logging.StreamHandler()), app_log_handler])
logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
for http_client in ("httpx", "httpcore", "httpx2", "httpcore2"):
    logging.getLogger(http_client).setLevel(logging.WARNING)
limit_malformed_request_logs()
logger = logging.getLogger(__name__)
app = FastAPI(
    title="AskMiao API",
    description="AskMiao 智慧知識庫對話系統：Agentic RAG 自主研究、混合檢索與外部工具整合",
    version=__version__,
    lifespan=lifespan,
    docs_url="/docs" if settings.ENABLE_API_DOCS else None,
    redoc_url="/redoc" if settings.ENABLE_API_DOCS else None,
    openapi_url="/openapi.json" if settings.ENABLE_API_DOCS else None
)
app.add_exception_handler(RequestValidationError, invalid_request_response)
setup_middlewares(app)
app.include_router(auth.router, tags=["authentication"])
app.include_router(chat.router, prefix="/api/chat", tags=["chat"])
app.include_router(admin.router, prefix="/api/admin", tags=["admin"])
app.include_router(documents.router, prefix="/api/documents", tags=["documents"])
app.include_router(api_tools.router, prefix="/api/api-tools", tags=["api_tools"])
app.include_router(mcp.router, prefix="/api/mcp", tags=["mcp"])
app.include_router(mcp.oauth_callback_router, prefix="/api/mcp", tags=["mcp"])
app.include_router(skills.router, prefix="/api/skills", tags=["skills"])
app.include_router(llm_connections.router)
app.include_router(llm_connections.admin_router)
app.include_router(llm_connections.system_models_router)
@app.get("/")
async def root():
    return {"message": "ChatBot API is running"}
@app.get("/health")
async def health_check():
    return {"status": "healthy", "security_log": "failing" if security_log_is_failing() else "ok"}
def create_app():
    try:
        cuda_available = torch.cuda.is_available()
    except Exception:
        cuda_available = False
    logger.info(f"Startup status: torch.cuda.is_available() = {cuda_available}")
    try:
        import faiss
        faiss_gpu_available = hasattr(faiss, 'StandardGpuResources') and faiss.get_num_gpus() > 0
        logger.info(f"FAISS gpu available: {faiss_gpu_available}; num_gpus = {faiss.get_num_gpus() if faiss_gpu_available else 0}")
    except Exception as e:
        logger.warning("FAISS not importable or CPU-only. If you intended to use GPU FAISS, ensure faiss-gpu is installed and CUDA is configured. Error: %s", e)
    return app
if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Run AskMiao ChatBot Backend API Server")
    parser.add_argument("--host", type=str, default=settings.HOST, help=f"Host address (default: {settings.HOST})")
    parser.add_argument("--port", type=int, default=settings.PORT, help=f"Port number (default: {settings.PORT})")
    parser.add_argument("--reload", action=argparse.BooleanOptionalAction, default=settings.RELOAD, help=f"Enable/disable auto-reload (default: RELOAD={settings.RELOAD})")
    args = parser.parse_args()
    if args.reload:
        logging.getLogger().removeHandler(app_log_handler)
        app_log_handler.close()
    reload_dirs = [os.path.join(BASE_DIR, "app")]
    reload_excludes = [
        "*.log", "*.db", "*.bin", "*.pkl", "*.sqlite*",
        "data", "logs", "data/*", "logs/*", "data/**", "logs/**"
    ]
    uvicorn.run(
        "main:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        reload_dirs=reload_dirs if args.reload else None,
        reload_excludes=reload_excludes if args.reload else None,
        app_dir=BASE_DIR,
        timeout_graceful_shutdown=SHUTDOWN_GRACE_SECONDS,
        log_config=None,
        server_header=False,
        proxy_headers=bool(settings.FORWARDED_ALLOW_IPS),
        forwarded_allow_ips=settings.FORWARDED_ALLOW_IPS
    )