import json
import logging
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from app.core.config import settings
DATABASE_URL = settings.DATABASE_URL
POOL_SIZE = settings.DB_POOL_SIZE
MAX_OVERFLOW = settings.DB_MAX_OVERFLOW
POOL_RECYCLE = settings.DB_POOL_RECYCLE
POOL_PRE_PING = settings.DB_POOL_PRE_PING
ECHO_SQL = settings.SQLALCHEMY_ECHO
if DATABASE_URL.startswith("sqlite"):
    engine = create_engine(
        DATABASE_URL, 
        connect_args={"check_same_thread": False},
        echo=ECHO_SQL,
        hide_parameters=True,
        pool_size=5,
        max_overflow=10,
        pool_recycle=POOL_RECYCLE
    )
else:
    engine = create_engine(
        DATABASE_URL,
        echo=ECHO_SQL,
        hide_parameters=True,
        pool_size=POOL_SIZE,
        max_overflow=MAX_OVERFLOW,
        pool_recycle=POOL_RECYCLE,
        pool_pre_ping=POOL_PRE_PING,
        pool_use_lifo=True
    )
DATA_EXCEPTION_CLASS = "22"
@event.listens_for(engine, "handle_error")
def keep_stored_values_out_of_error_messages(context) -> None:
    error = context.original_exception
    details = getattr(error, "diag", None)
    if details is None or not details.sqlstate:
        return
    message = f"SQLSTATE {details.sqlstate}"
    if not details.sqlstate.startswith(DATA_EXCEPTION_CLASS):
        message = f"{details.message_primary} ({message})"
    error.args = (message,)
    if context.sqlalchemy_exception is not None:
        context.sqlalchemy_exception.args = (f"({type(error).__module__}.{type(error).__name__}) {message}",)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()
COLUMN_UPGRADES = (
    (
        "custom_api_tools",
        "requires_approval",
        "BOOLEAN",
        "UPDATE custom_api_tools SET requires_approval = "
        "(UPPER(COALESCE(method, 'GET')) NOT IN ('GET', 'HEAD', 'OPTIONS'))",
    ),
    ("mcp_servers", "requires_approval", "BOOLEAN", "UPDATE mcp_servers SET requires_approval = TRUE"),
    ("custom_api_tools", "body_content_type", "VARCHAR", "UPDATE custom_api_tools SET body_content_type = 'application/json'"),
    ("mcp_servers", "discovered_resources", "TEXT", "UPDATE mcp_servers SET discovered_resources = NULL"),
    ("mcp_servers", "discovered_prompts", "TEXT", "UPDATE mcp_servers SET discovered_prompts = NULL"),
    ("mcp_servers", "oauth_config", "TEXT", "UPDATE mcp_servers SET oauth_config = NULL"),
    ("mcp_servers", "oauth_tokens", "TEXT", "UPDATE mcp_servers SET oauth_tokens = NULL"),
    ("mcp_servers", "protocol_version", "VARCHAR", "UPDATE mcp_servers SET protocol_version = NULL"),
    ("agent_skills", "allow_scripts", "BOOLEAN", "UPDATE agent_skills SET allow_scripts = FALSE"),
    ("agent_skills", "preapprove_tools", "BOOLEAN", "UPDATE agent_skills SET preapprove_tools = FALSE"),
    ("agent_skills", "allowed_user_ids", "TEXT", "UPDATE agent_skills SET allowed_user_ids = NULL"),
    ("custom_api_tools", "param_styles", "TEXT", "UPDATE custom_api_tools SET param_styles = NULL"),
    ("custom_api_tools", "workflow_definition", "TEXT", "UPDATE custom_api_tools SET workflow_definition = NULL"),
    ("users", "tokens_valid_after", "TIMESTAMP", "UPDATE users SET tokens_valid_after = created_at"),
    ("users", "email_verified_at", "TIMESTAMP", "UPDATE users SET email_verified_at = NULL"),
    ("system_models", "reasoning_effort", "VARCHAR", "UPDATE system_models SET reasoning_effort = 'none'"),
    ("revoked_tokens", "revoked_at", "TIMESTAMP", "UPDATE revoked_tokens SET revoked_at = NULL"),
    ("documents", "index_attempts", "INTEGER", "UPDATE documents SET index_attempts = 0"),
    ("llm_connections", "omit_reasoning_effort", "BOOLEAN", "UPDATE llm_connections SET omit_reasoning_effort = FALSE"),
)
ROW_BACKFILLS = (
    ("users", "UPDATE users SET tokens_valid_after = created_at WHERE tokens_valid_after IS NULL"),
    (
        "custom_api_tools",
        "UPDATE custom_api_tools SET requires_approval = "
        "(UPPER(COALESCE(method, 'GET')) NOT IN ('GET', 'HEAD', 'OPTIONS')) WHERE requires_approval IS NULL",
    ),
    ("mcp_servers", "UPDATE mcp_servers SET requires_approval = TRUE WHERE requires_approval IS NULL"),
)
CASE_INSENSITIVE_USER_COLUMNS = ("username", "email")
ENCRYPTED_TOOL_SECRET_COLUMNS = (
    ("custom_api_tools", ("headers", "auth_config")),
    ("mcp_servers", ("env_vars", "headers", "oauth_config", "oauth_tokens")),
)
logger = logging.getLogger(__name__)
def encrypt_stored_tool_secrets(conn, inspector, tables) -> None:
    from app.core.tool_secrets import encrypt_json, is_encrypted
    for table, columns in ENCRYPTED_TOOL_SECRET_COLUMNS:
        if table not in tables:
            continue
        existing_columns = {c["name"] for c in inspector.get_columns(table)}
        for column in columns:
            if column not in existing_columns:
                continue
            rows = conn.execute(text(f"SELECT id, {column} FROM {table} WHERE {column} IS NOT NULL")).all()
            for row_id, stored in rows:
                if is_encrypted(stored):
                    continue
                try:
                    value = json.loads(stored)
                except json.JSONDecodeError:
                    logger.warning("%s.%s（id %s）不是有效的 JSON，已清空，請重新輸入", table, column, row_id)
                    value = None
                encrypted = encrypt_json(value) if isinstance(value, dict) else None
                conn.execute(text(f"UPDATE {table} SET {column} = :value WHERE id = :id"), {"value": encrypted, "id": row_id})
def create_case_insensitive_user_indexes(conn, inspector) -> None:
    existing_columns = {c["name"] for c in inspector.get_columns("users")}
    for column in CASE_INSENSITIVE_USER_COLUMNS:
        if column not in existing_columns:
            continue
        conflicts = conn.execute(text(
            f"SELECT id FROM users WHERE lower({column}) IN "
            f"(SELECT lower({column}) FROM users GROUP BY lower({column}) HAVING COUNT(*) > 1) ORDER BY id"
        )).scalars().all()
        if conflicts:
            logger.warning(
                "users.%s 有 %d 個帳號只差大小寫（id %s），沒有建立不分大小寫的唯一索引；請到使用者管理改名後重新啟動",
                column, len(conflicts), ", ".join(map(str, conflicts[:20])),
            )
            continue
        conn.execute(text(f"CREATE UNIQUE INDEX IF NOT EXISTS uq_users_{column}_lower ON users (lower({column}))"))
def delete_connections_without_owner(conn) -> None:
    deleted = conn.execute(text(
        "DELETE FROM llm_connections WHERE owner_id IS NOT NULL AND owner_id NOT IN (SELECT id FROM users)"
    )).rowcount
    if deleted:
        logger.warning("已刪除 %d 個個人模型連線：擁有者的帳號已不存在", deleted)
def upgrade_schema(target_engine=None) -> None:
    target_engine = target_engine or engine
    inspector = inspect(target_engine)
    tables = set(inspector.get_table_names())
    with target_engine.begin() as conn:
        for table, column, column_type, backfill in COLUMN_UPGRADES:
            if table not in tables:
                continue
            if column in {c["name"] for c in inspector.get_columns(table)}:
                continue
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {column_type}"))
            conn.execute(text(backfill))
        for table, backfill in ROW_BACKFILLS:
            if table in tables:
                conn.execute(text(backfill))
        if "users" in tables:
            create_case_insensitive_user_indexes(conn, inspector)
        if {"users", "llm_connections"} <= tables:
            delete_connections_without_owner(conn)
        encrypt_stored_tool_secrets(conn, inspector, tables)
async def create_tables():
    Base.metadata.create_all(bind=engine)
    upgrade_schema()
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()