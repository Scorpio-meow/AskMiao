# AskMiao Architecture & Design

[繁體中文](architecture.md) | [English](architecture_en.md)

> The overall architecture of AskMiao **2026.12.2**: layers and modules, project structure, startup, data model, frontend architecture, and deployment and operations. The subsystems have their own documents: [Document Processing & Retrieval](retrieval_en.md), [Research Agent & Tools](agent_en.md), and [Authentication & Security Design](security-design_en.md); the trade-offs behind the design are recorded in the [architecture decision records (ADR)](adr/README_en.md).

## Contents

- [System overview](#system-overview)
- [Project structure](#project-structure)
- [Startup](#startup)
- [Data model](#data-model)
- [Frontend architecture](#frontend-architecture)
- [Deployment and operations](#deployment-and-operations)

## System overview

AskMiao separates frontend and backend. The frontend is built with React 19, TypeScript 7, and Vite 8 (packages managed by Bun); the backend is FastAPI serving REST and SSE, with SQLAlchemy on SQLite or PostgreSQL. The vector index (FAISS) and keyword index (Whoosh BM25) are local files, while the authoritative chunk data and the token revocation list live in the database; rate limit and login failure counters, concurrent stream counts, pending tool approvals, and statistics cache live in the backend process's memory, with no Redis or other external dependency.

```mermaid
flowchart TB
    subgraph Client ["Frontend · React 19 + TypeScript 7 + Vite 8"]
        ChatUI["Chat (SSE streaming, research trace, citations)"]
        DocsUI["Knowledge base (admin)"]
        ToolsUI["AI tools (admin)"]
        AdminUI["Admin dashboard (admin)"]
    end

    subgraph Gateway ["Middleware (outermost first)"]
        SecHeaders["SecurityHeadersMiddleware<br/>security response headers"]
        CORS["CORSMiddleware<br/>origin allowlist"]
        RateLimit["RateLimitMiddleware<br/>per-IP rate limit (when RATE_LIMIT_ENABLED)"]
        AccessLog["AccessLogMiddleware<br/>request ID and access log"]
        ErrLayer["UnhandledErrorMiddleware<br/>500 for uncaught exceptions"]
        BodyLimit["RequestBodyLimitMiddleware<br/>request body limit"]
    end

    subgraph Backend ["FastAPI routers and services"]
        AuthAPI["/api/auth<br/>jwt_auth.py"]
        ChatAPI["/api/chat<br/>SSE streaming"]
        DocAPI["/api/documents<br/>document_processor.py"]
        ToolAPI["/api/api-tools, /api/mcp<br/>openapi_parser.py, arazzo.py, mcp_service.py, mcp_oauth.py"]
        AdminAPI["/api/admin"]
        LlmConnAPI["/api/llm-connections, /api/admin/llm-connections, /api/admin/system-models<br/>llm_connections.py, system_models.py"]
        SkillAPI["/api/skills<br/>agent_skills.py"]
        RAG["HybridContextualRAG<br/>reconciliation, writes, and search"]
        Agent["ResearchAgent + ResearchSession"]
        Approval["ToolApprovalBroker<br/>tool call approval"]
        Registry["ResearchToolRegistry"]
        LLM["llm_client.py"]
        SSRF["ssrf_protection.py"]
        Err["error_response.py"]
    end

    subgraph Storage ["Storage"]
        DB[("SQLite / PostgreSQL")]
        FAISS["FAISS IndexIDMap2"]
        BM25["Whoosh BM25"]
        Files["data/uploads"]
        Skills["SKILLS_DIR<br/>skill files"]
        Mem[("Process memory<br/>rate and login failure counters, pending approvals, cache")]
    end

    Client --> SecHeaders --> CORS --> RateLimit --> AccessLog --> ErrLayer --> BodyLimit
    BodyLimit --> AuthAPI & ChatAPI & DocAPI & ToolAPI & AdminAPI & LlmConnAPI & SkillAPI
    ChatAPI --> Agent --> Registry
    Agent --> Approval
    ChatAPI --> Approval
    Agent --> LLM
    DocAPI --> LLM
    LLM --> SSRF
    Registry --> RAG
    Registry --> SSRF
    Registry --> Skills
    ToolAPI --> SSRF
    LlmConnAPI --> SSRF
    DocAPI --> RAG
    AdminAPI --> RAG
    RAG --> FAISS & BM25
    RAG --> DB
    DocAPI --> Files
    AuthAPI --> DB
    AuthAPI --> Mem
    ToolAPI --> DB
    LlmConnAPI --> DB
    SkillAPI --> DB
    SkillAPI --> Skills
    ChatAPI -.-> Err
    ToolAPI -.-> Err
```

| Layer | Main modules | Responsibility |
|---|---|---|
| Routers | `app/api/*.py` | Request validation, permission checks, response shape |
| Core | `app/core/*.py` | Settings, authentication and login throttling, LLM calls, SSRF, tool credential encryption, error codes, log redaction |
| RAG | `app/rag/` | Chunk storage, indexes, hybrid retrieval, the research agent and tools |
| Services | `app/services/` | Conversation persistence, document extraction and summaries, OpenAPI and Arazzo parsing, MCP client and remote OAuth, LLM API connections and system models (`llm_connections.py`, `system_models.py`), Agent Skills (`agent_skills.py`) |
| Background task | `app/tasks/uploads_watcher.py` | Periodically checks for missing uploads (warnings only) |

## Project structure

```text
AskMiao/
├── backend/                            # FastAPI backend
│   ├── main.py                         # Entry point (python main.py)
│   ├── app/
│   │   ├── __init__.py                 # Backend version __version__
│   │   ├── middleware.py               # Registers the middleware stack in order
│   │   ├── prompts.py                  # Prompts and tool descriptions sent to models
│   │   ├── api/                        # Routers: auth, chat, documents, api_tools, mcp, skills, llm_connections, admin
│   │   ├── core/                       # Settings, auth, security, and the LLM layer
│   │   │   ├── config.py               # Settings: every environment variable and its validation
│   │   │   ├── lifespan.py             # Startup and shutdown: create tables, initialize RAG, background tasks
│   │   │   ├── rag_manager.py          # Holds the single RAG system instance
│   │   │   ├── llm_client.py           # One calling layer for six providers (tool calls, streaming)
│   │   │   ├── jwt_auth.py             # RSA JWT, Argon2 password hashing, password rules, revocation checks
│   │   │   ├── common_passwords.txt    # Common passwords rejected at registration and password changes (source in common_passwords_NOTICE.md)
│   │   │   ├── rsa_keys.py             # Generates and loads the RSA keys for JWT
│   │   │   ├── token_revocation.py     # Revocation list of tokens and sessions (revoked_tokens table)
│   │   │   ├── user_context.py         # FastAPI dependency that returns the signed-in user's ID
│   │   │   ├── login_throttle.py       # Login failure throttling (per account and source address) and limits on registrations, email changes, and letters
│   │   │   ├── email_links.py          # Links that verify an email address: signing and checking
│   │   │   ├── security.py             # Security response headers and per-IP rate limiting
│   │   │   ├── body_limit.py           # Limits on the size, memory, and transfer time of request bodies
│   │   │   ├── access_log.py           # Request IDs and the access log
│   │   │   ├── request_context.py      # Current request ID and user, for logs, error codes, and choosing a parsing process
│   │   │   ├── ssrf_protection.py      # Outbound URL validation, per-hop SSRF checks, and IP pinning
│   │   │   ├── tool_secrets.py         # Tool credential encryption and admin API masking
│   │   │   ├── tool_names.py           # Names of the built-in tools and reserved names custom API tools cannot use
│   │   │   ├── limits.py               # Resource limit constants
│   │   │   ├── landlock.py             # Restricts a process's file and network access with Linux Landlock
│   │   │   ├── seccomp.py              # Keeps a process from opening sockets, with seccomp
│   │   │   ├── error_response.py       # Client-facing error codes
│   │   │   ├── security_logging.py     # Two-layer log redaction, control character escapes, and stack trace prefixes
│   │   │   ├── untrusted_text.py       # Neutralizes hidden characters, forged markers, and role tokens before content reaches the model
│   │   │   ├── personal_llm_transport.py # Size and time limits for replies on users' personal LLM connections
│   │   │   ├── audit.py                # Which columns an edit changed, for security events (credentials compared decrypted)
│   │   │   ├── cache.py                # In-process cache
│   │   │   ├── html_text.py            # HTML-to-text and title extraction
│   │   │   ├── safe_yaml.py            # Strict YAML loader (aliases rejected)
│   │   │   └── domain_profile.py       # Domain profile loading and validation
│   │   ├── models/                     # SQLAlchemy tables and Pydantic request models
│   │   ├── schemas/, crud/             # Auth request models and account database operations
│   │   ├── rag/                        # Retrieval and agentic RAG core
│   │   │   ├── contextual_rag.py       # HybridContextualRAG: facade for reconciliation, writes, and search
│   │   │   ├── agent.py                # ResearchAgent: ReAct tool loop and streaming events
│   │   │   ├── agent_mode.py           # Agent mode: plans, questions, and subagents
│   │   │   ├── research_session.py     # Per-question citations, URL provenance, untrusted-data wrapping
│   │   │   ├── tools.py                # Built-in tools plus custom API and MCP tool registration and execution
│   │   │   ├── file_tools.py           # Conversation file tools: create, read, edit, and delete
│   │   │   ├── web_pages.py            # Web page reading and relevant passages
│   │   │   ├── tool_approval.py        # In-chat approval for tools with side effects
│   │   │   ├── pipeline.py             # Chunking and the agent streaming pipeline
│   │   │   ├── tokenizers.py           # jieba tokenizer and tokenizer signature
│   │   │   ├── evaluator.py            # Retrieval evaluation (hit@k, MRR, negative rejection)
│   │   │   ├── answer_evaluator.py     # Answer-level evaluation
│   │   │   ├── agent_evaluator.py      # Agent mode evaluation: cases, checks, and grading
│   │   │   ├── indices/                # chunk_store (rag_chunks), vector_store (FAISS), bm25_store
│   │   │   └── retrievers/hybrid.py    # RRF fusion, exact matches, reranking, relevance threshold
│   │   ├── services/
│   │   │   ├── chat_service.py         # Conversation and message storage
│   │   │   ├── agent_instructions.py   # Organization and personal standing instructions
│   │   │   ├── document_processor.py   # Document extraction and AI summaries (PDF extraction in pdf_service.py)
│   │   │   ├── parse_sandbox.py        # Parses documents and OpenAPI specs in separate processes with time, memory, and file access limits, never reusing one for another user
│   │   │   ├── structured_data/        # Parses JSON, YAML, CSV, and XLSX into structured records
│   │   │   ├── image_files.py          # Image format and size checks, PNG conversion (shared by OCR and previews)
│   │   │   ├── document_removal.py     # Deletes a document's row, uploaded file, chunks, and vectors
│   │   │   ├── conversation_files.py   # Conversation file storage and quotas
│   │   │   ├── file_builders.py        # Creates and edits Word, Excel, PowerPoint, PDF, and other files
│   │   │   ├── file_preview.py         # File previews and structure checks
│   │   │   ├── web_page_check.py       # Finds what the preview blocks in web page files
│   │   │   ├── openapi_*.py, jsonpath.py, arazzo.py  # OpenAPI, Overlay, and Arazzo parsing
│   │   │   ├── spec_budget.py, linear_regex.py  # Work budget while parsing specs, linear-time regex matching
│   │   │   ├── api_tool_request.py     # Parameter serialization for custom API tools
│   │   │   ├── oauth_client.py         # OAuth2 client credentials
│   │   │   ├── mcp_service.py, mcp_tools.py, mcp_oauth.py  # MCP client, tool conversion, and OAuth
│   │   │   ├── external_tool_definitions.py  # External tool definitions as the model sees them, with option aliases
│   │   │   ├── agent_skills.py         # Installing, loading, and running Agent Skills scripts
│   │   │   ├── mailer.py               # Email: letter texts, the waiting queue, and SMTP delivery
│   │   │   └── llm_connections.py, system_models.py  # API connections and system models
│   │   └── tasks/uploads_watcher.py    # Missing-upload watcher (warnings only)
│   ├── config/domain_profile.json      # Domain profile
│   ├── eval/                           # Retrieval, answer, and agent golden sets, built-in benchmark corpus (corpus/)
│   ├── scripts/                        # Maintenance scripts, see "Maintenance scripts" below
│   ├── tests/                          # pytest suite
│   ├── docker-compose.yml              # Optional PostgreSQL 17 (local 127.0.0.1:7690)
│   ├── init.sql                        # PostgreSQL schema bootstrap
│   ├── init-app-role.sh                # PostgreSQL account the backend connects with (non-superuser)
│   ├── init_db.py                      # Compatibility patch for older PostgreSQL databases
│   ├── requirements.in                 # Direct dependencies; edit this file to add or upgrade packages
│   ├── requirements.txt                # Generated from requirements.in, with pinned versions and hashes
│   └── .env.example                    # Backend settings template
├── frontend/                           # React 19 + TypeScript + Vite 8
│   ├── src/
│   │   ├── pages/                      # Chat/, AiTools/, Admin/, Documents, AdminDashboard, login, register, verify email, profile
│   │   ├── components/                 # Layout, route guards, FilePreviewPanel, InstructionsCard/, LlmConnections/, and the ui/ library
│   │   ├── hooks/                      # useChat (streaming and stop), useAuth, useDocuments, useLlmProviders, and more
│   │   ├── services/                   # api.ts (Axios and token refresh), authService.ts, sse.ts (SSE parser)
│   │   ├── utils/                      # Helpers for reasoning levels, network status, downloads, the clipboard, and more
│   │   ├── contexts/ThemeContext.tsx   # Light / dark / follow system
│   │   ├── config/brand.ts             # Product name and branding
│   │   └── styles/                     # Design tokens and reset
│   ├── vite.config.js                  # Dev server proxy and the CSP written at build time
│   ├── package.json                    # Frontend version and scripts
│   ├── bun.lock, bunfig.toml           # Pinned frontend dependencies (frozenLockfile)
│   └── .env.example
├── deploy/
│   ├── docker-compose.yml              # PostgreSQL, backend, nginx frontend, and SearXNG
│   ├── Dockerfile.backend, Dockerfile.frontend  # The two images
│   ├── nginx.conf                      # Serves the frontend and reverse-proxies /api
│   ├── nginx-front-proxy.sh            # Sets which front proxy nginx trusts from FRONT_PROXY_IP at startup
│   ├── searxng/settings.yml            # SearXNG settings (JSON only, selected engines)
│   ├── gen-env.sh                      # Generates deploy/.env with random secrets
│   └── filter_requirements.py          # Drops GPU-only and test-only packages when building the image
├── site/                               # GitHub Pages intro site (static)
├── docs/
│   ├── api.md, api/                    # API reference and per-path endpoint documents
│   ├── architecture.md                 # Architecture (this document)
│   ├── retrieval.md                    # Document processing and retrieval
│   ├── agent.md                        # Research agent and tools
│   ├── security-design.md              # Authentication and security design
│   ├── configuration.md                # Configuration reference
│   ├── deployment.md                   # Deployment guide (Docker Compose)
│   ├── troubleshooting.md              # Troubleshooting
│   ├── upgrading.md, upgrading-legacy.md  # Upgrade guides (8.0.0 and later, older releases)
│   └── adr/                            # Architecture decision records
├── .github/
│   ├── workflows/ci.yml                # Backend tests, frontend checks and build, Docker image builds
│   ├── workflows/release.yml           # Runs CI after a vX.Y.Z tag is pushed and creates a GitHub Release if it passes
│   ├── workflows/deploy-pages.yml      # Deploys site/ to GitHub Pages
│   ├── scripts/                        # release_notes.py (release notes from the CHANGELOG), stamp_site.py (version info on the intro site, video structured data on the watch page)
│   └── ISSUE_TEMPLATE/ and more        # Issue and PR templates, contributing guide, security policy, code of conduct, accessibility statement
├── llms.txt                            # Project guide for AI agents
├── CHANGELOG.md                        # Release notes
├── README.md
└── LICENSE
```

Every document has an English counterpart ending in `_en`.

## Startup

```mermaid
sequenceDiagram
    autonumber
    participant Main as python main.py
    participant Cfg as Settings
    participant Imp as Module imports
    participant Life as lifespan
    participant RAG as HybridContextualRAG

    Main->>Cfg: Read backend/.env and the environment
    Cfg->>Cfg: Validate required settings, ranges, the email settings, and the TOOL_SECRETS_KEY format, resolve relative paths
    Cfg->>Cfg: Export HF_* variables (before any model loads)
    Main->>Imp: Import routers
    Imp->>Imp: Validate the domain profile, load or generate RSA keys
    Main->>Main: Configure logging, register middleware and routers (/docs only with ENABLE_API_DOCS=true)
    Main->>Life: uvicorn starts with HOST, PORT, and RELOAD
    Life->>Life: Create tables (create_all), add missing columns and indexes, and encrypt plaintext tool credentials (upgrade_schema)
    Life->>Life: Delete skill staging directories left in SKILLS_DIR by unfinished uploads (cleanup_staging_directories)
    Life->>Life: Delete the chunks left by documents whose indexing never finished (remove_unfinished_chunks)
    Life->>RAG: Initialize
    RAG->>RAG: Configure the jieba dictionary and compute the tokenizer signature
    RAG->>RAG: Load the embedding model and FAISS (legacy format renamed .legacy.bak, dimension mismatch renamed .mismatch.bak)
    RAG->>RAG: Load BM25 and the reranker (a reranker failure aborts startup)
    RAG->>RAG: Reconcile FAISS and BM25 against rag_chunks
    Life->>Life: Start the background tasks that watch uploads and summarize security events
    Life->>RAG: Once connections are accepted, index documents whose indexing never finished in the background (index_unprocessed_documents, PDFs may call the OCR system model)
```

This indexing runs in the background: the backend starts serving without waiting for it, and these documents cannot be found until it is done. When the service is interrupted 3 times in a row (`MAX_STARTUP_INDEX_ATTEMPTS`) while indexing the same document, later starts no longer retry it automatically; use Rebuild index to try again.

On shutdown, requests in progress get at most 5 more seconds (`SHUTDOWN_GRACE_SECONDS`); then the background indexing is cancelled, answers being generated and the uploads watcher are stopped, and security event summaries not yet written are written out.

Common startup failures:

| Stage | Cause | Message |
|---|---|---|
| Settings validation | A missing required setting, an out-of-range value, a malformed `WEB_FETCH_ALLOWED_DOMAINS`, incomplete email settings with `EMAIL_ENABLED=true`, or a `TOOL_SECRETS_KEY` that is not a valid Fernet key (for example still the template value) | `Field required`, `Input should be ...`, a domain format explanation, "EMAIL_ENABLED=true requires ..." (in Chinese), or "TOOL_SECRETS_KEY must be a Fernet key" (in Chinese) |
| Domain profile | The file is missing or malformed | "domain profile not found" or "domain profile format error" (in Chinese) |
| RSA keys | The keys in `backend/keys/` cannot be loaded or generated (any `ENVIRONMENT`) | The key read or write exception raised while importing `jwt_auth.py` |
| jieba dictionary | `JIEBA_DICTIONARY` points to a missing file | "JIEBA_DICTIONARY file not found" (in Chinese) |
| Models | The embedding model or reranker cannot load | "cannot load the embedding model" / "cannot load the reranker model" (in Chinese) |
| FAISS | The index file is corrupted or locked | "vector index failed to load" (the file is kept; move it away and restart to rebuild from the database) |

## Data model

```mermaid
erDiagram
    users ||--o{ conversations : "owns"
    conversations ||--o{ messages : "contains"
    conversations ||--o{ conversation_files : "stores"
    users ||--o{ documents : "uploads"
    documents ||--o{ rag_chunks : "split into"
    users ||--o{ llm_connections : "owns (personal connections)"
    llm_connections ||--o{ system_models : "serves"
    users ||--o| agent_instructions : "personal instructions"

    users {
        int id PK
        string username UK
        string email UK
        string hashed_password "Argon2"
        bool is_active
        bool is_admin
        string role
        datetime created_at
        datetime last_login
        datetime tokens_valid_after "tokens issued earlier are invalid"
        datetime email_verified_at "when the email address was verified, empty if it was not"
    }
    revoked_tokens {
        string token_hash PK "SHA-256 of the token or session"
        datetime revoked_at "when it was revoked"
        datetime expires_at "deleted after it expires"
    }
    conversations {
        int id PK
        int user_id FK
        string title
        datetime created_at
        datetime updated_at
    }
    messages {
        int id PK
        int conversation_id FK
        text content
        bool is_user
        text context_used "JSON: sources and trace, or attachments"
        string model_name
        datetime created_at
    }
    documents {
        int id PK
        string filename
        text content "full extracted text"
        string file_type
        text description "AI summary"
        int uploaded_by FK
        bool is_processed
        int index_attempts "interrupted startup indexing in a row"
        datetime created_at
    }
    rag_chunks {
        int id PK "chunk_id"
        int document_id FK
        int chunk_index
        text content
        text chunk_metadata "JSON"
        datetime created_at
    }
    custom_api_tools {
        int id PK
        string name UK
        string method
        string url
        text headers "encrypted JSON"
        text auth_config "encrypted JSON"
        text parameters_schema "JSON"
        text param_locations "JSON"
        string body_content_type
        bool is_enabled
        bool requires_approval
    }
    mcp_servers {
        int id PK
        string name UK
        string transport_type
        string command
        text env_vars "encrypted JSON"
        string url
        text headers "encrypted JSON"
        text discovered_tools "JSON tool cache"
        text discovered_resources "JSON resource cache"
        text discovered_prompts "JSON prompt cache"
        string protocol_version "negotiated MCP version"
        text oauth_config "encrypted JSON"
        text oauth_tokens "encrypted JSON"
        string status
        bool is_enabled
        bool requires_approval
    }
    agent_skills {
        int id PK
        string name UK
        text description
        text allowed_tools
        bool is_enabled
        bool allow_scripts
        bool preapprove_tools
        text allowed_user_ids "JSON, empty means everyone"
    }
    llm_connections {
        int id PK
        string name
        string provider
        string api_base
        text api_key "encrypted JSON"
        text models "JSON"
        int max_output_tokens
        int owner_id FK "empty for a shared connection"
        text allowed_user_ids "JSON, users of a shared connection"
    }
    agent_instructions {
        int id PK
        int user_id FK "empty for the organization"
        text content
    }
    system_models {
        string purpose PK "document_summary, pdf_ocr"
        int connection_id FK
        string model_name
        string reasoning_effort
    }
    conversation_files {
        int id PK
        int conversation_id FK
        int user_id FK
        string filename
        string media_type
        int size_bytes
        bytes data "loaded lazily"
        string origin "user, assistant"
        int parent_id "edited from"
        int root_id "first version of the series"
        int version
        datetime created_at
    }
```

- **`rag_chunks` is the source of truth for chunks**: its `id` is the chunk_id that keys both FAISS and BM25. `chunk_metadata` holds `source`, `document_id`, `chunk_index`, `original_filename`, and `content_type`, plus `question` for Q&A chunks and, for structured records, `record_index`, `part`, and `part_count`, along with `label`, `links`, `group`, `sheet`, and `row` depending on the source (see [Document Processing & Retrieval: structured data](retrieval_en.md#structured-data)).
- **`messages.context_used`**: assistant messages store `sources`, `sources_detail`, `research_trace`, and `files` (the conversation files this answer created, edited, or deleted); user messages store `attachments`. Image attachments keep their base64 `data_url`; the original file of any other attachment is saved as a conversation file, and only its `file_id` is kept here, with no base64. Up to 50,000 characters of each attachment's extracted text go into that attachment's `content` so later questions can carry it in the history. `/api/chat` responses carry only the parsed fields, and `context_used` is always `null`.
- **`conversation_files`**: the files in a conversation, both document attachments the user uploaded (`origin=user`) and files the research assistant created or edited (`origin=assistant`); the content lives in the `data` column and is loaded only for downloads and reads. Edits are always saved as a new version: `parent_id` points to the file it was edited from, `root_id` to the first version of the series, and `version` increases within the series. For each user, the content and `context_used` of all their messages (questions, answers, research traces, and attachments) plus their conversation files are capped at 200 MiB in total. Files are deleted with their conversation (including when an admin deletes the conversation or the user); see [Conversation files](agent_en.md#conversation-files).
- **`requires_approval`**: the approval-before-call flag of custom API tools and MCP servers; see [Research Agent & Tools: external tools and MCP](agent_en.md#external-tools-and-mcp).
- **`users.tokens_valid_after`**: access and refresh tokens issued before this moment are rejected. It equals `created_at` when the account is created (so old tokens never map to a new account that reuses a deleted account's id) and is set to the current time on a password change or an admin password reset; tokens record its value at issue as `epoch` and are also rejected when that differs from the current value; see [Authentication & Security Design: authentication and authorization](security-design_en.md#authentication-and-authorization).
- **Tool credential columns**: `headers` and `auth_config` of `custom_api_tools` and `env_vars`, `headers`, `oauth_config`, and `oauth_tokens` of `mcp_servers` are stored encrypted with `TOOL_SECRETS_KEY` (Fernet), starting with `fernet:`; see [Research Agent & Tools: external tools and MCP](agent_en.md#external-tools-and-mcp). LLM API connection keys (`llm_connections.api_key`) are encrypted with the same key.
- **LLM API connections and system models**: an `llm_connections` row with an `owner_id` is that user's personal connection, and one without is a shared connection an admin created (`allowed_user_ids` limits which accounts may use it, empty meaning everyone); `system_models` assigns a model and reasoning effort from a shared connection to document summaries (`document_summary`) and PDF OCR (`pdf_ocr`).
- **`agent_skills`**: holds only skill metadata and settings; the skill files live in `SKILLS_DIR`, and the database has no copy of them.
- **Files outside the database**: `backend/data/` (`faiss_index.bin`, `index_metadata.json`, `bm25_index/`, `uploads/`, `jieba_cache/`, plus `openvino_cache/`, the compiled reranker cache, when `RERANKER_OPENVINO_DEVICE` is set), `SKILLS_DIR` (Agent Skills files, template value `data/skills`), `backend/keys/` (the JWT key pair), `backend/mcp_filesystem_sandbox/` (the root of the filesystem MCP preset), and `backend/logs/` (logs, located by `LOG_DIR`).

Tables are created at startup with SQLAlchemy `create_all`, after which `upgrade_schema()` adds columns introduced later to existing tables and backfills them (currently the two `requires_approval` columns: API tools are backfilled from their method, `true` for anything other than `GET`, `HEAD`, and `OPTIONS`; MCP servers are always `true`; `custom_api_tools.body_content_type`, backfilled with `application/json`; `param_styles` and `workflow_definition` of `custom_api_tools`, `discovered_resources`, `discovered_prompts`, `protocol_version`, `oauth_config`, and `oauth_tokens` of `mcp_servers`, and `allow_scripts`, `allowed_user_ids`, and `preapprove_tools` of `agent_skills`; `system_models.reasoning_effort`, backfilled with `none`; `users.tokens_valid_after`, backfilled from `created_at`; `users.email_verified_at` and `revoked_tokens.revoked_at`, left empty; and `documents.index_attempts`, backfilled with `0`). Rows with no value in `users.tokens_valid_after` or either `requires_approval`, such as those created while an older version was running, are backfilled by the same rules on every start. On every start `upgrade_schema()` also creates the case-insensitive unique indexes `uq_users_username_lower` and `uq_users_email_lower` (skipped when accounts differ only in case, with a warning that lists the account ids; rename them and restart to create the index), deletes personal LLM API connections whose owner's account no longer exists, and encrypts tool credentials still stored in plaintext (values that are not valid JSON are cleared with a warning). New SQLite databases create `users`, `conversations`, `messages`, `conversation_files`, `documents`, `rag_chunks`, `llm_connections`, and `agent_instructions` with `AUTOINCREMENT`, so deleted ids are never reused. `backend/init.sql` is the schema bootstrap for the PostgreSQL container, after which `backend/init-app-role.sh` creates the non-superuser account the backend connects with and hands it ownership of the tables (see [deployment and operations](#deployment-and-operations)).

## Frontend architecture

| Route | Page | Access |
|---|---|---|
| `/login` | Sign in | Signed out (signed-in users are sent to the page they wanted, or home) |
| `/register` | Register; only an explanation when self-registration is closed, and with email turned on, the address is verified first and the link in the letter leads to the user name and password | Signed out (signed-in users are sent home, or asked whether to sign out when they opened a registration link) |
| `/verify-email` | Confirms the email address the signed-in account will use, opened from the link in a letter; signed-out users go to the login page first and come back afterwards | Opens without signing in; confirming needs it |
| `/` | Redirects to `/chat` | — |
| `/chat` | Chat | Signed in |
| `/profile` | Profile, email change and verification letter, password change, and personal API connections (plus the shared connections available to the user) | Signed in |
| `/documents` | Knowledge base | Admin |
| `/tools` | AI tools: custom API tools, MCP servers, and Agent Skills | Admin |
| `/admin` | Admin dashboard: statistics, users, shared API connections, and system models | Admin |

- **Route guards**: `PrivateRoute` sends signed-out users to the login page; `AdminRoute` shows a "no permission" page to non-admins; `PublicRoute` moves signed-in users away from the login page; the register and email confirmation pages check the sign-in state themselves. Pages load lazily with `React.lazy`; a page that fails shows an explanation with a reload button (`PageError`), and an error in a file preview or in the content of an answer replaces only that part (`ErrorBoundary`).
- **API client** (`services/api.ts`): an Axios instance attaches the access token, refreshes it when less than 5 minutes remain or it has expired, and on a `401` refreshes and retries once; only one refresh request runs at a time (a refresh token works only once), and the chat send `fetch` shares the same refresh, refreshing and resending once on a `401`; `401` responses from the login, register, and refresh endpoints themselves never trigger a refresh. Only a `401` from the refresh signs the user out, while `429`, `5xx`, and network errors keep the sign-in; when another tab of the same browser has already refreshed, its new token is used. Failed requests log only the status code and error message to the console (`utils/secureLogger.ts`), never the axios error object with passwords, API keys, and access tokens.
- **Sign-in state**: the login page uses `GET /api/auth/registration` to decide whether to show the sign-up link (a failed lookup counts as closed); a successful password change clears the sign-in state and returns to the login page. When one tab signs out, switches accounts, or changes the password, the other tabs of the same browser clear their sign-in state and return to the login page too. When a rejected refresh ends the sign-in, the frontend also calls the logout endpoint to revoke the session; when the server cannot confirm a logout, the login page warns that the sign-in credentials may still be valid.
- **Links in letters** (`hooks/useEmailLinkToken.ts`): the tokens for registering and for confirming an email address are in the URL fragment (`#token=…`). The page reads the token, removes it from the address at once, keeps it in this tab's `sessionStorage`, and deletes it when it has been used or is no longer valid. Confirming an email address needs a click on the button; opening the link alone changes nothing.
- **SSE** (`services/sse.ts`, `services/chatSession.ts`, `hooks/useChat.ts`): reads the stream with `fetch` and parses events per the spec (handling events split across reads, CRLF, and multi-line data). The state of the answer in progress lives outside the page in `chatSession`, so switching conversations or pages does not interrupt the stream; it supports stopping (through the stop API, not by closing the connection), regenerating in place, and following an answer the backend is still generating after a reload or a dropped connection. When a send fails with a `422` validation error, each item's message is shown (for example an oversized attachment).
- **Tool approval card** (`pages/Chat/ToolApprovalCard`): on `approval_required`, the answer shows the tool name, where the request is actually sent (`target`), and every argument, outside any scrolling box, with control and format characters (bidirectional controls, zero-width characters, Unicode tag characters, and so on) in all three marked as `⟦U+…⟧`; the card also explains that 「這次提問都允許」 ("allow for this question") covers only the same item for skill scripts, MCP resources, and MCP prompts, and only the same site for URLs found in content; the approve or deny button calls `POST /api/chat/approvals/{approval_id}`; the card closes on `approval_resolved` or when the stream stops. On the AI tools page, the custom API tool and MCP server forms each have a checkbox requiring the user's confirmation (「AI 呼叫前需使用者在對話中確認」 and 「AI 呼叫此伺服器的工具前需使用者在對話中確認」, "ask the user in the chat before the AI calls it"), pre-checked for API tools according to the HTTP method.
- **Markdown rendering** (`pages/Chat/MarkdownContent.tsx`, `markdownTree.ts`, `markdownBackground.ts`): content that is costly to parse goes to a Web Worker (`markdownWorker.ts`), so the page stays responsive, and plain text or the previous result is shown until parsing finishes; it stays plain text when parsing takes more than 10 seconds, nests more than 200 levels, or produces too large a result. When the worker script cannot be loaded (for example right after an update), the user is asked to reload the page.
- **Admin forms**: editing a user, an API connection, an MCP server, or a custom API tool sends only the changed fields (`utils/changedFields.js`), so two admins changing different fields at the same time do not overwrite each other. Before the access list of a shared connection, a skill, or a user is saved, the current list is read again; if it differs from the one that was opened, nothing is saved and the admin is asked to open it again (`services/accessUpdates.ts`).
- **Appearance**: `ThemeContext` offers light, dark, and follow-system, stored in `localStorage` under `askmiao_theme_mode`; an inline script in `index.html` applies it before first paint to avoid a white flash.
- **Component library** (`components/ui/`): Dialog, Menu, Tooltip, Snackbar, and others built on the native `<dialog>` and ARIA patterns, with keyboard support and focus management; design tokens live in `styles/tokens.css`.
- **Model list**: the chat page calls `GET /api/chat/models` for the available connections and models on every load, without caching; `localStorage` keeps only the selected connection and model (`askmiao_selected_model`) and the reasoning effort (`askmiao_reasoning_effort`).
- **Times**: the backend stores times in UTC and returns them without a time zone; the frontend always parses them as UTC with `parseServerDate()` in `utils/serverDate.ts`, then displays them in the browser's time zone.

## Deployment and operations

- **Single process**: the rate limit and login failure counters, the letter counts and the letters waiting to be sent, answers in progress, the per-conversation claim and per-user slots, pending tool approvals, and statistics cache live in the backend process's memory. With several workers or hosts these states are not shared (each process throttles logins on its own counts), and on restart the login failure counts are cleared and letters that were not sent yet are lost.
- **Serving other devices**: `python main.py` listens on `HOST` (the template has `127.0.0.1`); change it to `0.0.0.0` only when a container or a reverse proxy on another host must connect, and set `COOKIE_SECURE` to `true` when serving over HTTPS. The Vite dev and preview servers listen on `localhost` only. To serve other devices, build with `bun run build` and let a real web server serve `frontend/build/`, send anti-framing headers, and reverse-proxy `/api`; if that proxy overwrites `X-Forwarded-For`, set its address as `FORWARDED_ALLOW_IPS` so rate limiting and per-address login throttling count real client IPs. With Docker Compose and another reverse proxy in front, name that proxy's address in `FRONT_PROXY_IP` in `deploy/.env` instead.
- **Docker Compose deployment**: the Docker Compose setup in `deploy/` runs PostgreSQL, the backend, and nginx on one host; see the [deployment guide](deployment_en.md).
- **PostgreSQL container**: `backend/docker-compose.yml` requires `POSTGRES_PASSWORD` (the superuser, for administration only) plus `POSTGRES_APP_USER` and `POSTGRES_APP_PASSWORD` (the non-superuser account the backend connects with, used in `DATABASE_URL`), and binds `127.0.0.1:7690` only. A new data volume runs `10-init.sql` (`backend/init.sql`) and then `20-app-role.sh` (`backend/init-app-role.sh`); a volume initialized by an older release needs a one-time `docker compose exec postgres bash /docker-entrypoint-initdb.d/20-app-role.sh` (safe to rerun).
- **Data and backups**: back up the database, `backend/data/` (indexes, uploads, model cache), and `SKILLS_DIR` (skill files, which the database has no copy of; the template value `data/skills` is inside `backend/data/`); indexes can be rebuilt from the database, and the uploaded originals are used to re-extract text. If `backend/keys/` is lost, a new key pair is generated and every existing token becomes invalid; if the directory is not writable or the keys are corrupt, the backend cannot start. If `TOOL_SECRETS_KEY` is lost or changed, the encrypted tool credentials and LLM API connection keys in the database can no longer be decrypted and must be entered again.
- **Logs**: application logs go to `LOG_DIR/app.log`, security events of admin operations to `LOG_DIR/security-admin.log`, and all other security events to `LOG_DIR/security.log` (the template value `logs` resolves against `backend/`, giving `backend/logs/`); the three files each rotate at 10 MiB × 5 files. When a security event cannot be written to its file, it goes to the console and `app.log` instead, and `security_log` in `GET /health` changes from `ok` to `failing`. With Docker Compose, each container keeps at most 10 MB × 5 files of console logs. Security events from the backend tests go to a pytest temporary directory. Search the logs for an error code to find the full exception; the format and request IDs are described in the next section.

### Logging and request tracing

The console, `app.log`, `security.log`, and `security-admin.log` share one format with one entry per line; line breaks and other control characters inside a message become escapes such as `\n`, and every line of a stack trace starts with `    | `, so neither can forge another line. `LOG_LEVEL` sets the level of the console and `app.log` and does not affect security events; rotation is listed under [Configuration: resource limits](configuration_en.md#resource-limits).

```text
2026-11-02 03:10:12 - app.access - INFO - [4f9c2a7e1b3d5f60] method=POST path=/api/chat/send status=200 duration_ms=8123 bytes=5120 ip=127.0.0.1 user=1
```

The value in brackets is the request ID. `AccessLogMiddleware` (pure ASGI, inside CORS and the rate limit) generates a 16-character ID for every HTTP request that gets past those two; CORS preflights and `429` responses from the rate limit get no ID and no access log line; a well-formed incoming `X-Request-ID` (starts with a letter or digit, only letters, digits, `.`, `_`, and `-`, 8 to 64 characters) is reused so entries can be matched with the reverse proxy's. When serving other devices, have the reverse proxy overwrite this header (for example nginx with `proxy_set_header X-Request-ID $request_id;`) so client-supplied values do not get in. The ID appears in:

- the `X-Request-ID` response header (CORS also lets the frontend read it);
- every log line written during the request, including work handed to threads (such as document parsing and indexing); lines outside a request (startup, periodic scans) show `[-]`;
- the `request_id` field of the JSON in `security.log` and `security-admin.log`;
- the error content returned by `build_error_payload()` (such as the chat stream's `error` event).

| Log | Logger | Level | Fields |
|---|---|---|---|
| Access | `app.access` | `INFO`; `WARNING` for `5xx` or an exception | One line per `/api` request when it ends: `method`, `path`, `query_keys` (parameter names only), `status`, `duration_ms` (streamed responses count until the last byte), `bytes`, `ip`, `user` (the account id from the token or a successful login, `-` when anonymous), `error` (exception class) |
| Model calls | `app.core.llm_client` | `INFO` for start, completion, and cancellation; `WARNING` for failures | Start: `mode` (`chat`/`stream`), `provider`, `model`, `host`, `messages`, `prompt_chars`, `images`, `tools`, `reasoning`, `timeout_s`. Completion: `duration_ms`, `output_chars`, `tool_calls`, `stop_reason`, and the usage the provider returned: `input_tokens`, `output_tokens`, `cached_tokens`, `reasoning_tokens` (Claude reports `cache_read_tokens` and `cache_creation_tokens`, plus `served_model` when the server switched models; Ollama adds `load_ms`, `prompt_eval_ms`, `eval_ms`, and `total_ms`). Streams add `first_chunk_ms` and `chunks`. Failure: `error` (exception class), `detail`, `timeout_s` |
| Tool calls | `app.rag.tools` | `INFO` on success; `WARNING` when the result has an `error` or the tool raises | `tool`, `kind` (`builtin`, `skill_script`, `mcp`, `api`), `user` (the asking account's id), `status` (`ok`, `error`, `exception`, `cancelled`), `duration_ms`, `arg_keys` (parameter names only), `result_chars`, `error` |
| Tool calls that did not run | `app.rag.agent` | `INFO` | Calls the research loop blocked or skipped: `tool`, `status` (`refused` when a research rule refused it or the model's output limit cut off its arguments, `not_approved` when the user declined or the approval timed out, `approval_unavailable` when no user could approve), `duration_ms` (including time spent waiting for approval) |
| Rate limiting | `app.core.security` | `WARNING` | Two lines per client IP and window: when it is first blocked (`ip`, `path`, `limit`, `period_s`) and when the window ends (`blocked` and the count per path, up to `MAX_RATE_LIMIT_LOGGED_PATHS` paths) |

The exception class of a model timeout shows where the call got stuck: `ConnectTimeout` means the server could not be reached, `PoolTimeout` that no connection pool slot freed up, and `ReadTimeout` that the request was sent but nothing arrived for `timeout_s` seconds in a row (when a final answer is regenerated, whether `first_chunk_ms` has a value tells a reply that never started from one that stalled). On success, Ollama's `load_ms`, `prompt_eval_ms`, and `eval_ms` are the time spent loading the model, reading the prompt, and generating the answer.

These logs never record passwords, API keys, JWTs, cookies, the `Authorization` header, or query parameter values, nor prompts, conversations, or document content; they record only parameter names, lengths, and usage, the research loop's `[Agent Step n] 呼叫工具` line likewise records parameter names only, and the retriever's `Retrieval` line records only the query length (`query_chars`) and the chunk counts at each stage. To investigate a problem, find one line by its error code or time, then search for the request ID in its brackets to see everything that request logged.

### Maintenance scripts

Run them from `backend/` with `python scripts/<script>`:

| Script | Purpose |
|---|---|
| `create_user.py` | Create an account (including the first admin): `--username` and `--email` are required, `--admin` creates an admin, and the password is entered interactively; see [Create the first admin](../README_en.md#4-create-the-first-admin) |
| `send_test_email.py` | Sends a test letter to the given address with the current settings and prints whether it worked or why it failed; sends nothing with `EMAIL_ENABLED=false`; see [Sending email](configuration_en.md#sending-email) |
| `evaluate_retrieval.py` | Evaluate retrieval quality with a golden set and compare relevance thresholds (read-only, safe to run alongside the backend; `--corpus` builds a knowledge base from given files in a temporary environment instead); see [calibrating the relevance threshold](configuration_en.md#calibrating-the-relevance-threshold) |
| `evaluate_answers.py` | Run the full research loop with a given model and grade the final answers (facts, citations, whether the knowledge base was searched, a judge model), repeating each question to measure stability; builds a knowledge base from the `--corpus` files in a temporary environment; see [evaluating the final answers](configuration_en.md#calibrating-the-relevance-threshold) |
| `evaluate_agent.py` | Run the agent question set with a given model: multi-step tasks with files, subagents, follow-up questions, multi-turn conversations, and long-term instructions, grading task completion and agent behavior (planning, asking, delegating, whether subagent instructions stand on their own); builds a knowledge base and conversations in a temporary environment; see [evaluating agent mode](configuration_en.md#calibrating-the-relevance-threshold) |
| `reprocess_existing_docs.py` | Runs the same rebuild as Rebuild index, offline: re-extract text, generate summaries for documents without one (existing summaries are kept), re-chunk, and re-index. Stop the backend first |
| `reset_faiss.py` | Delete the index files that `FAISS_INDEX_PATH`, `METADATA_PATH`, and `BM25_INDEX_DIR` point to, then recompute them from `rag_chunks` (asks for confirmation first) |
| `docx_to_txt.py` | Convert `.docx` files in the upload directory to `.txt`, extracted in a parsing process with the same text format as the knowledge base |