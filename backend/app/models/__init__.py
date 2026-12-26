from sqlalchemy import Column, Integer, String, DateTime, Text, Boolean, ForeignKey, LargeBinary
from sqlalchemy.orm import deferred, relationship
from datetime import datetime
import re
from pydantic import BaseModel, Field, field_validator, model_validator
from typing import List, Optional, Dict, Any
from app.core.limits import (
    MAX_AGENT_INSTRUCTIONS_CHARS,
    MAX_ATTACHMENT_TEXT_CHARS,
    MAX_CHAT_ATTACHMENT_BYTES,
    MAX_CHAT_ATTACHMENTS,
    MAX_CHAT_ATTACHMENTS_TOTAL_BYTES,
    MAX_CHAT_MESSAGE_CHARS,
)
from app.core.config import settings
from app.core.llm_client import REASONING_EFFORT_VALUES
from .database import Base
class User(Base):
    __tablename__ = "users"
    __table_args__ = {"sqlite_autoincrement": True}
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True)
    email = Column(String, unique=True, index=True)
    hashed_password = Column(String)
    is_active = Column(Boolean, default=True)
    is_admin = Column(Boolean, default=False)
    role = Column(String, default="user")
    created_at = Column(DateTime, default=datetime.utcnow)
    last_login = Column(DateTime, nullable=True)
    tokens_valid_after = Column(DateTime, nullable=False)
    email_verified_at = Column(DateTime, nullable=True)
    
    conversations = relationship("Conversation", back_populates="user")
    @property
    def email_verified(self) -> Optional[bool]:
        return self.email_verified_at is not None if settings.EMAIL_ENABLED else None
class RevokedToken(Base):
    __tablename__ = "revoked_tokens"
    token_hash = Column(String(64), primary_key=True)
    expires_at = Column(DateTime, nullable=False, index=True)
    revoked_at = Column(DateTime, nullable=True)
class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = {"sqlite_autoincrement": True}
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    title = Column(String, default="New Conversation")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow)
    
    user = relationship("User", back_populates="conversations")
    messages = relationship("Message", back_populates="conversation")
class Message(Base):
    __tablename__ = "messages"
    __table_args__ = {"sqlite_autoincrement": True}
    
    id = Column(Integer, primary_key=True, index=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"), index=True)
    content = Column(Text)
    is_user = Column(Boolean)
    created_at = Column(DateTime, default=datetime.utcnow)
    context_used = Column(Text)
    model_name = Column(String, nullable=True)

    conversation = relationship("Conversation", back_populates="messages")
class ConversationFile(Base):
    __tablename__ = "conversation_files"
    __table_args__ = {"sqlite_autoincrement": True}
    id = Column(Integer, primary_key=True, index=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id", ondelete="CASCADE"), index=True, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    filename = Column(String, nullable=False)
    media_type = Column(String, nullable=False)
    size_bytes = Column(Integer, nullable=False)
    data = deferred(Column(LargeBinary, nullable=False))
    origin = Column(String, nullable=False)
    parent_id = Column(Integer, nullable=True)
    root_id = Column(Integer, nullable=True)
    version = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
class Document(Base):
    __tablename__ = "documents"
    __table_args__ = {"sqlite_autoincrement": True}
    
    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String)
    content = Column(Text)
    file_type = Column(String)
    description = Column(Text, nullable=True)
    uploaded_by = Column(Integer, ForeignKey("users.id"), index=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    is_processed = Column(Boolean, default=False)
    index_attempts = Column(Integer, default=0)
class RagChunk(Base):
    __tablename__ = "rag_chunks"
    __table_args__ = {"sqlite_autoincrement": True}
    id = Column(Integer, primary_key=True, index=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), index=True, nullable=False)
    chunk_index = Column(Integer, nullable=False)
    content = Column(Text, nullable=False)
    chunk_metadata = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
class CustomApiTool(Base):
    __tablename__ = "custom_api_tools"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, index=True)
    display_name = Column(String)
    description = Column(Text)
    category = Column(String, default="custom_api")
    method = Column(String, default="GET")
    url = Column(String)
    base_url = Column(String, nullable=True)
    path = Column(String, nullable=True)
    headers = Column(Text, nullable=True)
    auth_type = Column(String, default="none")
    auth_config = Column(Text, nullable=True)
    parameters_schema = Column(Text, nullable=True)
    request_body_schema = Column(Text, nullable=True)
    param_locations = Column(Text, nullable=True)
    param_styles = Column(Text, nullable=True)
    workflow_definition = Column(Text, nullable=True)
    body_content_type = Column(String, nullable=True)
    response_mapping = Column(Text, nullable=True)
    is_enabled = Column(Boolean, default=True)
    requires_approval = Column(Boolean, nullable=False)
    timeout = Column(Integer, default=15)
    spec_version = Column(String, nullable=True)
    raw_spec = Column(Text, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
class McpServer(Base):
    __tablename__ = "mcp_servers"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, index=True)
    display_name = Column(String)
    description = Column(Text, nullable=True)
    transport_type = Column(String, default="stdio")
    command = Column(String, nullable=True)
    args = Column(Text, nullable=True)
    env_vars = Column(Text, nullable=True)
    url = Column(String, nullable=True)
    headers = Column(Text, nullable=True)
    is_enabled = Column(Boolean, default=True)
    requires_approval = Column(Boolean, nullable=False)
    status = Column(String, default="disconnected")
    last_error = Column(Text, nullable=True)
    discovered_tools = Column(Text, nullable=True)
    discovered_resources = Column(Text, nullable=True)
    discovered_prompts = Column(Text, nullable=True)
    protocol_version = Column(String, nullable=True)
    oauth_config = Column(Text, nullable=True)
    oauth_tokens = Column(Text, nullable=True)
    timeout = Column(Integer, default=30)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
class AgentSkill(Base):
    __tablename__ = "agent_skills"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, index=True, nullable=False)
    description = Column(Text, nullable=False)
    license = Column(String, nullable=True)
    compatibility = Column(Text, nullable=True)
    skill_metadata = Column(Text, nullable=True)
    allowed_tools = Column(Text, nullable=True)
    warnings = Column(Text, nullable=True)
    is_enabled = Column(Boolean, nullable=False)
    allow_scripts = Column(Boolean, nullable=False, default=False)
    preapprove_tools = Column(Boolean, nullable=False, default=False)
    allowed_user_ids = Column(Text, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
class AgentSkillSettingsUpdate(BaseModel):
    allow_scripts: Optional[bool] = None
    preapprove_tools: Optional[bool] = None
    allowed_user_ids: Optional[List[int]] = None
class LlmConnection(Base):
    __tablename__ = "llm_connections"
    __table_args__ = {"sqlite_autoincrement": True}
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    provider = Column(String, nullable=False)
    api_base = Column(String, nullable=False)
    api_key = Column(Text, nullable=True)
    models = Column(Text, nullable=False)
    max_output_tokens = Column(Integer, nullable=True)
    omit_reasoning_effort = Column(Boolean, nullable=True)
    owner_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=True)
    allowed_user_ids = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
class AgentInstruction(Base):
    __tablename__ = "agent_instructions"
    __table_args__ = {"sqlite_autoincrement": True}
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, unique=True, index=True)
    content = Column(Text, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
class SystemModel(Base):
    __tablename__ = "system_models"
    purpose = Column(String, primary_key=True)
    connection_id = Column(Integer, ForeignKey("llm_connections.id"), nullable=False, index=True)
    model_name = Column(String, nullable=False)
    reasoning_effort = Column(String, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
LLM_PROVIDER_PATTERN = r"^(openai|anthropic|gemini|foundry|ollama|vllm|cloudflare|openrouter|perplexity|groq)$"
MAX_LLM_CONNECTION_MODELS = 50
SYSTEM_MODEL_PURPOSES = ("document_summary", "pdf_ocr")
REASONING_EFFORT_PATTERN = f"^({'|'.join(REASONING_EFFORT_VALUES)})$"
RESEARCH_MODE = "research"
AGENT_MODE = "agent"
CHAT_MODE_PATTERN = f"^({RESEARCH_MODE}|{AGENT_MODE})$"
class LlmConnectionValidator(BaseModel):
    @field_validator("name", "api_base", check_fields=False)
    @classmethod
    def _strip(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("不可為空白")
        return value
    @field_validator("api_base", check_fields=False)
    @classmethod
    def _validate_api_base(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and not re.match(r"^https?://[^\s/]+", value, re.IGNORECASE):
            raise ValueError("API 位址必須是 http:// 或 https:// 開頭的網址")
        return value
    @field_validator("models", check_fields=False)
    @classmethod
    def _normalize_models(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        if value is None:
            return value
        models = list(dict.fromkeys(m.strip() for m in value if m.strip()))
        if not models:
            raise ValueError("至少要填一個模型名稱")
        if any(len(m) > 200 for m in models):
            raise ValueError("模型名稱不可超過 200 個字元")
        return models
class LlmConnectionCreate(LlmConnectionValidator):
    name: str = Field(max_length=100)
    provider: str = Field(pattern=LLM_PROVIDER_PATTERN)
    api_base: str = Field(max_length=500)
    api_key: Optional[str] = Field(default=None, min_length=1, max_length=1000)
    models: List[str] = Field(max_length=MAX_LLM_CONNECTION_MODELS)
    max_output_tokens: Optional[int] = Field(default=None, ge=1)
    omit_reasoning_effort: bool = False
class LlmConnectionUpdate(LlmConnectionValidator):
    name: Optional[str] = Field(default=None, max_length=100)
    provider: Optional[str] = Field(default=None, pattern=LLM_PROVIDER_PATTERN)
    api_base: Optional[str] = Field(default=None, max_length=500)
    api_key: Optional[str] = Field(default=None, min_length=1, max_length=1000)
    models: Optional[List[str]] = Field(default=None, max_length=MAX_LLM_CONNECTION_MODELS)
    max_output_tokens: Optional[int] = Field(default=None, ge=1)
    omit_reasoning_effort: Optional[bool] = None
class SharedLlmConnectionCreate(LlmConnectionCreate):
    allowed_user_ids: List[int]
class SharedLlmConnectionUpdate(LlmConnectionUpdate):
    allowed_user_ids: Optional[List[int]] = None
class LlmConnectionTestRequest(BaseModel):
    model_name: str = Field(min_length=1, max_length=200)
class LlmModelDiscoveryRequest(LlmConnectionValidator):
    provider: str = Field(pattern=LLM_PROVIDER_PATTERN)
    api_base: str = Field(max_length=500)
    api_key: Optional[str] = Field(default=None, min_length=1, max_length=1000)
    connection_id: Optional[int] = None
class SystemModelAssignment(BaseModel):
    connection_id: int
    model_name: str = Field(min_length=1, max_length=200)
    reasoning_effort: str = Field(pattern=REASONING_EFFORT_PATTERN)
class SystemModelsUpdate(BaseModel):
    document_summary: Optional[SystemModelAssignment]
    pdf_ocr: Optional[SystemModelAssignment]
class UserCreate(BaseModel):
    username: str
    email: str
    password: str
class UserResponse(BaseModel):
    id: int
    username: str
    email: str
    is_active: bool
    is_admin: bool
    created_at: datetime
DATA_URL_HEADER_PATTERN = re.compile(r"^data:[\w.+-]+/[\w.+-]+(;[\w.+-]+=[\w.+-]+)*;base64$", re.IGNORECASE | re.ASCII)
BASE64_BODY_PATTERN = re.compile(r"^[A-Za-z0-9+/]*={0,2}$")
def decoded_data_url_size(data_url: str) -> int:
    body = data_url.split(",", 1)[1]
    return (len(body) * 3) // 4 - body[-2:].count("=")
class FileAttachment(BaseModel):
    filename: str = Field(max_length=255)
    file_type: str = Field(max_length=255)
    file_size: Optional[int] = None
    data_url: Optional[str] = None
    content: Optional[str] = Field(default=None, max_length=MAX_ATTACHMENT_TEXT_CHARS)
    file_id: Optional[int] = None
    @field_validator("data_url")
    @classmethod
    def validate_data_url(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        header, separator, body = value.partition(",")
        if not separator or not DATA_URL_HEADER_PATTERN.match(header):
            raise ValueError("附件必須是 base64 編碼的 data: URL")
        if len(body) % 4 != 0 or not BASE64_BODY_PATTERN.match(body):
            raise ValueError("附件的 base64 內容格式無效")
        if decoded_data_url_size(value) > MAX_CHAT_ATTACHMENT_BYTES:
            raise ValueError(f"單一附件不可超過 {MAX_CHAT_ATTACHMENT_BYTES // (1024 * 1024)} MiB")
        return value
class MessageCreate(BaseModel):
    content: str = Field(max_length=MAX_CHAT_MESSAGE_CHARS)
    conversation_id: Optional[int] = None
    connection_id: int
    model_name: str = Field(min_length=1, max_length=200)
    reasoning_effort: Optional[str] = Field(default="medium", max_length=20)
    mode: str = Field(default=RESEARCH_MODE, pattern=CHAT_MODE_PATTERN)
    allow_web: bool = True
    attachments: Optional[List[FileAttachment]] = Field(default=[], max_length=MAX_CHAT_ATTACHMENTS)
    retry_message_id: Optional[int] = None
    @model_validator(mode="after")
    def validate_attachment_total(self) -> "MessageCreate":
        total = sum(decoded_data_url_size(att.data_url) for att in self.attachments or [] if att.data_url)
        if total > MAX_CHAT_ATTACHMENTS_TOTAL_BYTES:
            raise ValueError(f"單則訊息的附件總量不可超過 {MAX_CHAT_ATTACHMENTS_TOTAL_BYTES // (1024 * 1024)} MiB")
        return self
class AgentInstructionsUpdate(BaseModel):
    content: str = Field(max_length=MAX_AGENT_INSTRUCTIONS_CHARS)
class MessageResponse(BaseModel):
    id: int
    content: str
    is_user: bool
    created_at: datetime
    context_used: Optional[str] = None
    model_name: Optional[str] = None
    reasoning_effort: Optional[str] = None
    attachments: Optional[List[FileAttachment]] = None
    sources: Optional[List[str]] = None
    sources_detail: Optional[List[Dict[str, Any]]] = None
    research_trace: Optional[List[Dict[str, Any]]] = None
    plan: Optional[List[Dict[str, Any]]] = None
    files: Optional[List[Dict[str, Any]]] = None
    truncated: bool = False
    incomplete: bool = False
    error_id: Optional[str] = None
    deleted_file_ids: List[int] = []
class ConversationResponse(BaseModel):
    id: int
    title: str
    created_at: datetime
    updated_at: datetime
    messages: List[MessageResponse] = []
class ChatResponse(BaseModel):
    message: MessageResponse
    conversation_id: int
BODY_CONTENT_TYPES = ("application/json", "application/x-www-form-urlencoded", "multipart/form-data")
MEDIA_TYPE_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9!#$&^_.+-]{0,126}/[A-Za-z0-9][A-Za-z0-9!#$&^_.+-]{0,126}$")
OAUTH2_CLIENT_CREDENTIALS = "oauth2_client_credentials"
AUTH_TYPES = ("none", "bearer", "api_key", "basic", OAUTH2_CLIENT_CREDENTIALS)
class ApiToolOptionsValidator(BaseModel):
    @field_validator("body_content_type", check_fields=False)
    @classmethod
    def _validate_body_content_type(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and not MEDIA_TYPE_PATTERN.match(value):
            raise ValueError("body_content_type 必須是媒體型別，例如 application/json、application/merge-patch+json、application/xml")
        return value
    @field_validator("auth_type", check_fields=False)
    @classmethod
    def _validate_auth_type(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and value not in AUTH_TYPES:
            raise ValueError(f"auth_type 只能是 {', '.join(AUTH_TYPES)}")
        return value
class CustomApiToolCreate(ApiToolOptionsValidator):
    name: str
    display_name: str
    description: str
    category: Optional[str] = "custom_api"
    method: Optional[str] = "GET"
    url: str
    base_url: Optional[str] = None
    path: Optional[str] = None
    headers: Optional[Dict[str, str]] = None
    auth_type: Optional[str] = "none"
    auth_config: Optional[Dict[str, Any]] = None
    parameters_schema: Optional[Dict[str, Any]] = None
    request_body_schema: Optional[Dict[str, Any]] = None
    param_locations: Optional[Dict[str, str]] = None
    param_styles: Optional[Dict[str, Dict[str, Any]]] = None
    body_content_type: Optional[str] = None
    response_mapping: Optional[str] = None
    is_enabled: Optional[bool] = True
    requires_approval: Optional[bool] = None
    timeout: Optional[int] = 15
    spec_version: Optional[str] = "manual"
    raw_spec: Optional[str] = None
class CustomApiToolUpdate(ApiToolOptionsValidator):
    name: Optional[str] = None
    display_name: Optional[str] = None
    description: Optional[str] = None
    category: Optional[str] = None
    method: Optional[str] = None
    url: Optional[str] = None
    base_url: Optional[str] = None
    path: Optional[str] = None
    headers: Optional[Dict[str, str]] = None
    auth_type: Optional[str] = None
    auth_config: Optional[Dict[str, Any]] = None
    parameters_schema: Optional[Dict[str, Any]] = None
    request_body_schema: Optional[Dict[str, Any]] = None
    param_locations: Optional[Dict[str, str]] = None
    param_styles: Optional[Dict[str, Dict[str, Any]]] = None
    body_content_type: Optional[str] = None
    response_mapping: Optional[str] = None
    is_enabled: Optional[bool] = None
    requires_approval: Optional[bool] = None
    timeout: Optional[int] = None
class CustomApiToolResponse(BaseModel):
    id: int
    name: str
    display_name: str
    description: str
    category: str
    method: str
    url: str
    base_url: Optional[str] = None
    path: Optional[str] = None
    headers: Optional[Dict[str, str]] = None
    auth_type: str
    auth_config: Optional[Dict[str, Any]] = None
    parameters_schema: Optional[Dict[str, Any]] = None
    request_body_schema: Optional[Dict[str, Any]] = None
    param_locations: Optional[Dict[str, str]] = None
    param_styles: Optional[Dict[str, Dict[str, Any]]] = None
    workflow_definition: Optional[Dict[str, Any]] = None
    body_content_type: Optional[str] = None
    response_mapping: Optional[str] = None
    is_enabled: bool
    requires_approval: bool
    timeout: int
    spec_version: Optional[str] = None
    created_at: datetime
    updated_at: datetime
class OpenApiParseRequest(BaseModel):
    spec_content_or_url: str
    default_base_url: Optional[str] = None
    overlays: List[str] = Field(default_factory=list, max_length=10)
class OpenApiImportItem(ApiToolOptionsValidator):
    name: str
    display_name: str
    description: str
    method: str
    path: str
    base_url: Optional[str] = None
    full_url: str
    headers: Optional[Dict[str, str]] = None
    auth_type: Optional[str] = "none"
    auth_config: Optional[Dict[str, Any]] = None
    parameters_schema: Optional[Dict[str, Any]] = None
    request_body_schema: Optional[Dict[str, Any]] = None
    param_locations: Optional[Dict[str, str]] = None
    param_styles: Optional[Dict[str, Dict[str, Any]]] = None
    workflow_definition: Optional[Dict[str, Any]] = None
    requires_approval: Optional[bool] = None
    body_content_type: Optional[str] = None
    spec_version: Optional[str] = None
class OpenApiImportRequest(BaseModel):
    tools: List[OpenApiImportItem]
    global_base_url: Optional[str] = None
    global_headers: Optional[Dict[str, str]] = None
    global_auth_type: Optional[str] = "none"
    global_auth_config: Optional[Dict[str, Any]] = None
class ToolTestRequest(BaseModel):
    arguments: Optional[Dict[str, Any]] = {}
class McpServerCreate(BaseModel):
    name: str
    display_name: str
    description: Optional[str] = None
    transport_type: Optional[str] = "stdio"
    command: Optional[str] = None
    args: Optional[List[str]] = None
    env_vars: Optional[Dict[str, str]] = None
    url: Optional[str] = None
    headers: Optional[Dict[str, str]] = None
    oauth_client: Optional[Dict[str, str]] = None
    is_enabled: Optional[bool] = True
    requires_approval: Optional[bool] = None
    timeout: Optional[int] = 30
class McpServerUpdate(BaseModel):
    display_name: Optional[str] = None
    description: Optional[str] = None
    transport_type: Optional[str] = None
    command: Optional[str] = None
    args: Optional[List[str]] = None
    env_vars: Optional[Dict[str, str]] = None
    url: Optional[str] = None
    headers: Optional[Dict[str, str]] = None
    oauth_client: Optional[Dict[str, str]] = None
    is_enabled: Optional[bool] = None
    requires_approval: Optional[bool] = None
    timeout: Optional[int] = None
class McpServerResponse(BaseModel):
    id: int
    name: str
    display_name: str
    description: Optional[str] = None
    transport_type: str
    command: Optional[str] = None
    args: Optional[List[str]] = None
    env_vars: Optional[Dict[str, str]] = None
    url: Optional[str] = None
    headers: Optional[Dict[str, str]] = None
    is_enabled: bool
    requires_approval: bool
    status: str
    last_error: Optional[str] = None
    discovered_tools: Optional[List[Dict[str, Any]]] = None
    discovered_resources: Optional[List[Dict[str, Any]]] = None
    discovered_prompts: Optional[List[Dict[str, Any]]] = None
    timeout: int
    created_at: datetime
    updated_at: datetime
class McpToolTestRequest(BaseModel):
    arguments: Optional[Dict[str, Any]] = {}