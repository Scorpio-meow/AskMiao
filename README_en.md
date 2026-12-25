<div align="center">

<img src="site/assets/logo-256.png" alt="AskMiao mascot: a black cat with a scorpion tail" width="120" height="120">

# AskMiao

**An enterprise knowledge-base chat system that checks its own sources and cites them**

AskMiao answers with hybrid retrieval (FAISS + BM25 + Cross-Encoder) and agentic RAG research,<br>so every claim in an answer traces back to a document passage or web page, and it says so when the knowledge base has nothing relevant.

[繁體中文](README.md) | [English](README_en.md)

[![Version](https://img.shields.io/badge/version-2026.12.2-2563eb?style=flat)](CHANGELOG_en.md)
[![CI](https://github.com/Scorpio-meow/AskMiao/actions/workflows/ci.yml/badge.svg?branch=New)](https://github.com/Scorpio-meow/AskMiao/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.12+-3776AB?style=flat&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-005571?style=flat&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-19.3-61DAFB?style=flat&logo=react&logoColor=black)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-7-3178C6?style=flat&logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![Vite](https://img.shields.io/badge/Vite-8-646CFF?style=flat&logo=vite&logoColor=white)](https://vite.dev/)
[![Bun](https://img.shields.io/badge/Bun-1.x-000000?style=flat&logo=bun&logoColor=white)](https://bun.sh/)
[![License](https://img.shields.io/badge/License-MIT-16a34a?style=flat)](LICENSE)
[![M8ven Score](https://m8ven.ai/badge/mcp/scorpio-meow/askmiao)](https://m8ven.ai/mcp/scorpio-meow/askmiao?s=readme)

[Website](https://scorpio-meow.github.io/AskMiao/) · [Quick Start](#quick-start) · [Documentation](#documentation) · [Changelog](CHANGELOG_en.md) · [Upgrade Guide](docs/upgrading_en.md)

</div>

<br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="site/assets/screens/hero-chat-dark.webp">
  <img src="site/assets/screens/hero-chat-light.webp" alt="AskMiao chat: an answer comparing NIST SP 800-63B-4 with the company password policy, citing sources as [n] and listing the cited web page and document passages below" width="1440">
</picture>

> [!TIP]
> Before upgrading from an older release, read the [upgrade guide](docs/upgrading_en.md), which lists every change that needs manual steps. To deploy AskMiao on a host for a team, see the [deployment guide](docs/deployment_en.md).

## Contents

- [Highlights](#highlights)
- [Features](#features)
- [Screenshots](#screenshots)
- [Architecture](#architecture)
- [Quick Start](#quick-start)
- [Configuration](#configuration)
- [Troubleshooting](#troubleshooting)
- [Documentation](#documentation)
- [Versioning](#versioning)
- [Contributing](#contributing)
- [License](#license)

---

## Highlights

| | Capability | What it means |
|---|---|---|
| 1 | **Traceable answers** | Answers cite evidence as `[n]`, and the source badges list only the passages or pages actually cited, one click away from the original text |
| 2 | **Honest "nothing found"** | Chunks below the reranker probability threshold are dropped, and when nothing passes the agent says so instead of improvising |
| 3 | **Autonomous research** | A ReAct agent decides whether to search the knowledge base, count records precisely, search the web, or read a page, with the research trace shown live |
| 4 | **Hybrid retrieval** | Vector search and BM25 always both run, fused by rank with RRF and reranked by a Cross-Encoder; chunks are keyed by a database chunk_id |
| 5 | **Six LLM providers** | Ollama, vLLM, OpenAI, Microsoft Foundry, Anthropic Claude, and Google Gemini all support tool calling and streaming |
| 6 | **External tools and MCP** | Paste an OpenAPI spec to import API tools or connect MCP servers (with OAuth); managed by admins only, and calls with side effects need the user's approval first |
| 7 | **Agent Skills** | Upload a skill folder (a whole collection of skills at once), a zip, or a `SKILL.md`; the model loads a skill's instructions and reference files when a question calls for it |
| 8 | **Defense in depth** | RSA JWT, Argon2 password hashing with login failure throttling, per-hop SSRF validation with the connection pinned to the checked IP, tool credentials encrypted at rest, a trust boundary for tool output, resource limits, and error codes instead of stack traces |

## Features

### Agentic RAG research

- **ReAct research loop**: `ResearchAgent` gathers evidence over several rounds with native tool calling; when the model stops calling tools, that response is the final answer. A question gets at most 12 rounds; after that, the answer uses the evidence gathered so far.
- **Four built-in tools**:

  | Tool | Purpose |
  |---|---|
  | `search_knowledge_base` | Search knowledge-base chunks, optionally restricted to one document with `target_document` |
  | `filter_and_count_records` | Count structured records precisely by date, author, or keyword (for example all posts in a month) |
  | `web_search` | Web search through a self-hosted SearXNG; it also reads the pages of the first few results and attaches the passages most relevant to the query. Users can turn the web tools off with the 「上網」 switch beside the input box |
  | `web_fetch` | Read a web page, returning only the most relevant passages when given what to look for; limited to URLs that appear verbatim in the user's message or in this question's tool results |

- **Research trace**: each step's tool, arguments, result preview, and duration stream over SSE and appear as a collapsible timeline.
- **Multimodal questions**: attach images and files (up to 5 per message, 15 MiB each, 20 MiB in total); images go to vision models as `image_url` parts, and text attachments are extracted into the question.
- **Conversation files**: the research assistant can create Word, Excel, PowerPoint, PDF, Markdown, CSV, and other files as well as web pages in a conversation; edits to uploaded documents are saved as a new version and the original stays unchanged. Files are previewed and downloaded from under the answer or from the "Conversation files" list in the header, and web pages open in the chat inside an isolated iframe, where their scripts run only after you press 「執行腳本」 (run scripts); the research assistant asks the user for approval before deleting a file. Each user's conversations, attachments, and files may take at most 200 MiB in total.
- **Agent mode**: the chat page switches between research and agent mode. Following Claude Code and Codex, agent mode lists a plan, works through it step by step, reads files back to check them, stops to ask when it needs to, notes what each step is doing, and can hand independent research to parallel subagents, with the plan checklist and completed count shown live; it makes at most 30 model calls and then reports its progress.
- **Preview**: conversation files and knowledge base documents can be previewed without downloading (PDF pages as images; Word, Excel, and PowerPoint as web pages), and cited web pages first show a preview card with the title, site, and snippet; the `[n]` marks in the answer text open the same card.
- **Conversation history**: each question loads the latest `CONVERSATION_HISTORY_MESSAGES` messages from the database, so restarts keep the context.

### Traceable answers

- Each question builds a citation table keyed by chunk_id for knowledge-base chunks and by URL for web pages; numbers are assigned on first appearance and the model cites them as `[n]`.
- Source badges list only the entries the answer cites, in order of first citation, such as "[2] 員工手冊.pdf（段落 3）"; no citations means no badges.
- Every tool result is wrapped in an `<untrusted_tool_result>` marker whose id changes per question, so the model treats it as data and ignores instructions hidden in documents or web pages.

### Hybrid retrieval engine

```mermaid
flowchart LR
    Q["Question"] --> V["FAISS vector search<br/>TOP_K"]
    Q --> B["BM25 keyword search<br/>jieba words + Han unigrams and bigrams, TOP_K"]
    Q --> E["Exact matches<br/>URL / post ID / date / @account"]
    V --> F["RRF fusion<br/>Σ 1 / (RRF_K + rank)"]
    B --> F
    F --> R["Cross-Encoder rerank<br/>top RERANK_TOP_K"]
    E --> R
    R --> T{"Reranker probability ≥<br/>RERANK_RELEVANCE_THRESHOLD"}
    T -->|pass| K["Top FINAL_K chunks<br/>go to the model"]
    T -->|none pass| N["Report nothing relevant"]
```

- **Both tracks always run**: chunks found by only one track still reach the reranker, so proper nouns and codes are no longer drowned out.
- **The threshold reads the reranker probability**: exact URL, post ID, and date matches are exempt and ranked first.
- **The database is the source of truth**: chunks live in the `rag_chunks` table, and FAISS (`IndexIDMap2`) and BM25 are keyed by chunk_id; startup reconciles both indexes automatically, and deleting a document removes only its vectors.
- **Measurable**: `scripts/evaluate_retrieval.py` measures retrieval quality against a golden set and compares relevance thresholds, `scripts/evaluate_answers.py` evaluates the final answers with a real model, and `scripts/evaluate_agent.py` evaluates agent mode on multi-step tasks, multi-turn conversations, and long-term instructions; see [maintenance scripts](docs/architecture_en.md#maintenance-scripts).

### Multi-provider LLM

- One calling layer supports **Ollama, vLLM, OpenAI, Microsoft Foundry, Anthropic Claude (official SDK), and Google Gemini**, routed by the connection's provider and the model name, all with tool calling and streaming.
- The frontend switches models and six reasoning levels: `None`, `Low`, `Medium`, `High`, `X-High`, and `Max`; the level is mapped to what each provider supports and passed to the model (OpenAI, Microsoft Foundry, Claude, Gemini, Ollama, vLLM), and levels a model does not support are disabled in the UI.
- Each account sets up its own API connections (address, key, models) in its profile, and admins can create shared connections and choose which accounts may use them; `.env` configures no provider. See [configuration reference: API connections](docs/configuration_en.md#api-connections).
- Document summaries and OCR of scanned PDFs each use a shared connection, model, and reasoning effort an admin picks under "Admin → System models"; see [configuration reference: system models](docs/configuration_en.md#system-models).

### Knowledge base and document processing

- 32 file extensions: `.txt`, `.md`, `.markdown`, `.pdf`, `.docx`, `.pptx`, `.xlsx`, `.csv`, `.json`, `.jsonl`, `.yaml`, `.yml`, `.xml`, `.html`, `.htm`, `.log`, `.py`, `.js`, `.ts`, `.tsx`, `.jsx`, `.java`, `.cpp`, `.c`, `.sql`, `.sh`, `.ini`, `.env`, `.png`, `.jpg`, `.jpeg`, `.webp`.
- **Images**: PNG, JPEG, and WebP are turned into text by the OCR system model the admin chose, then stored; phone photos are turned upright from their EXIF orientation first, and anything over 25 MP is shrunk first. Without an OCR model, images cannot be uploaded.
- **Robust PDF extraction**: PyMuPDF extracts text and repairs wrong characters caused by embedded fonts that lack Unicode mappings; blank or garbled pages go to the OCR system model an admin chose (no OCR when none is chosen), with pypdf as the last fallback. See [text extraction](docs/retrieval_en.md#text-extraction) for details.
- **Smart chunking**: JSON, JSONL, YAML, CSV, and XLSX are parsed into structured records that become one chunk each (nested fields kept, long records split into parts that repeat the header), Q&A documents that start with a "Q:" line become one chunk per question-answer pair (pairs longer than the chunk size are split), and everything else is split recursively on Chinese punctuation.
- **AI outlines and summaries**: uploads get a summary from the document summary system model an admin chose, which can be regenerated or edited; rule-based summaries take over when no system model is chosen or the call fails. The summaries also form the knowledge-base catalog the agent uses to decide which document to search.

### External tools and MCP

- **Custom API tools**: create them with a form, or import Swagger 2.0 and OpenAPI 3.0–3.2 specs in bulk (optionally applying Overlay 1.0–1.2, with external `$ref`s loaded too); Arazzo 1.0/1.1 workflows become tools that chain several API calls. Parameters are serialized by OpenAPI `style`/`explode` and request bodies are sent with their declared media type, with Bearer, API key (header / query / cookie), Basic, and OAuth2 client credentials, plus a live test. Calls accept only the parameters declared in `parameters_schema`, and fixed query parameters in the tool URL cannot be overridden.
- **MCP client**: `stdio` and HTTP transports (2026-07-28 protocol first, with legacy handshake-only servers still supported) and OAuth for remote servers, automatic tool discovery, and tools added to the agent as `mcp_<server>_<tool>`; presets for time and filesystem servers are built in (the filesystem preset exposes only the dedicated sandbox directory `backend/mcp_filesystem_sandbox`).
- **Loaded dynamically**: enabled tools are read from the database whenever tool definitions are assembled, so changes need no restart.
- **Approval before calls**: tools with side effects run only after the asking user approves them in the chat; see [tool call approval](#tool-call-approval) below.
- **Admins only**: tools are shared by every user's agent, so `/api/api-tools`, `/api/mcp`, `/api/skills`, and the AI tools page are admin-only (except the MCP OAuth callback and client metadata endpoints); `stdio` subprocesses never see the backend's keys and run in an empty temporary directory ([ADR-0004](docs/adr/0004-tool-admin-permissions-and-subprocess-isolation_en.md)).
- **Credentials encrypted at rest**: custom API tools' headers and auth settings and MCP servers' environment variables and headers are encrypted with `TOOL_SECRETS_KEY` before they reach the database; the admin API returns only `••••••••`, and leaving the mask unchanged when editing keeps the stored value. When a custom API tool moves to another host, or its OAuth2 token URL changes, the stored credentials are not carried over and must be entered again.

### Agent Skills

Skills following the [Agent Skills](https://agentskills.io/specification) specification are supported; see [API reference: Agent Skills](docs/api/skills_en.md).

- **Upload**: "AI tools → Upload skill" accepts a folder, a `.zip` of the skill directory, or a single instructions-only `SKILL.md`. Every directory in the folder that contains a `SKILL.md` is installed as one skill, so a collection such as `~/.agents/skills` installs in one go; invalid or duplicate skills are skipped and listed with the reason.
- **Progressive loading**: with enabled skills, the agent gets two tools, `activate_skill` and `read_skill_resource`. The tool description lists only skill names and descriptions; the `SKILL.md` body and file list arrive after the model activates a skill, and reference files are read one at a time when needed.
- **Choosing a skill**: a message starting with `/skill-name` loads that skill first; typing `/` in the input lists the available skills.
- **Scripts**: not run by default. Once an admin turns on script execution for a skill, the agent can run its scripts with `run_skill_script`, and every run needs the asking user's approval (see the exception in the table under [tool call approval](#tool-call-approval)). Scripts run as the backend's OS account and are **not sandboxed**, so enable this only for trusted skills. Updating a skill with changed scripts or resource files switches this off, until an admin has checked them and turns it on again.
- **Who can use it**: each skill is available to everyone or only to chosen accounts.

### Tool call approval

The agent can look things up on its own, but it will not submit a request, delete a record, or call a write API on your behalf by itself. When it calls a tool marked "requires approval", the agent pauses and a confirmation card appears in the answer, listing the tool, where the request is actually sent, and every argument; the tool runs only if the asking user approves, and a denial or no answer within 300 seconds means it does not run. See [Research Agent & Tools: tool call approval](docs/agent_en.md#tool-call-approval) for the flow and stream events.

| Tool type | Default | Notes |
|---|---|---|
| Built-in tools (`search_knowledge_base` and 3 others) | Not required | Read-only; guarded by URL provenance and SSRF rules, except in the next row |
| The built-in `web_fetch`, opening a URL that appears only in content | Required once the question has read internal data | Keeps hostile content from carrying internal data out through URLs; URLs you typed and search results are not asked about, and a skill's `allowed-tools` cannot waive it |
| Custom API tools using `GET`, `HEAD`, or `OPTIONS` | Not required | Admins can still tick 「AI 呼叫前需使用者在對話中確認」 ("ask the user in the chat before the AI calls it") per tool |
| Custom API tools using any other method | Required | Existing tools without a value get one from their HTTP method when the backend starts |
| MCP servers | Required | Set per server; the card shows "server → tool". After approval is turned off, discovering the server again turns it back on if there are new or changed tools, resources, or prompts |
| Skill scripts (`run_skill_script`) | Required | When an admin turns on "技能列出的工具免核准" (tools the skill lists skip approval) and its `allowed-tools` lists `run_skill_script`, that skill's scripts are not asked about again within the same question |
| Deleting conversation files (`delete_conversation_file`) | Always required | A skill's `allowed-tools` cannot waive it; users deleting files themselves in the interface need no approval |

- The card offers 「這次提問都允許」 (allow for this question): calls to the same tool (for skill scripts, the same script; for MCP resources and prompts, the same item; for URLs found in content, the same site) within the same answer are not asked about again. Deleting a conversation file needs approval every time.
- When an API tool or MCP tool listed in a skill's `allowed-tools` is added or changed, "技能列出的工具免核准" is switched off for that skill until an admin has checked it and turns it on again.
- A pending approval is bound to the asking user; any other account replying with the same `approval_id` gets `404`.
- Agent runs not started by a user in a chat have nobody to approve, so these tools never run there.
- See [ADR-0006](docs/adr/0006-tool-call-approval_en.md) for the rationale and trade-offs; the [website](https://scorpio-meow.github.io/AskMiao/#approval) has an interactive demo.

### Security

- **Authentication**: RSA-signed JWT access tokens, single-use refresh tokens, Argon2 password hashing, and login failure throttling; signing out ends the whole session, and every request checks the account's current state in the database.
- **Outbound requests**: every connection made by web reading, custom API tools, and the MCP HTTP transport is checked for SSRF hop by hop and pinned to the verified IP.
- **Tools**: credentials are encrypted with `TOOL_SECRETS_KEY`; tool results are wrapped in untrusted-data markers, so instructions hidden in documents or web pages are not followed.
- **Public surface**: unexpected errors return only an error code, logs mask passwords and tokens, and every entry point has resource limits.

See [Authentication & Security Design](docs/security-design_en.md) for the overview and threat coverage, and [configuration reference: resource limits](docs/configuration_en.md#resource-limits) for each limit.

### Frontend experience

- Stop an answer mid-stream or retry a failed one; pressing Enter to pick a character in Zhuyin, Cangjie, and other input methods does not send the message.
- Light, dark, and follow-system appearance, applied before first paint with no white flash.
- Fully usable with a keyboard and screen readers, with WCAG AA contrast; phones get a single-row top bar and a chat page that fits one viewport.
- Deletions ask for confirmation, offline and back-online states are announced, and non-admins see a "no permission" page on admin routes. Signing out or changing the password in one tab takes the other tabs of the same browser back to the sign-in page.
- Markdown images in answers appear as links that open in a new tab only when clicked, so nothing is loaded from external hosts automatically; external links open in a new tab and name the actual host.

## Screenshots

<table>
  <tr>
    <td width="33%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="site/assets/screens/feature-trace-dark.webp">
        <img src="site/assets/screens/feature-trace-light.webp" alt="AI research trace: a web search, a deep page read, and a knowledge-base search, each step showing its arguments, result preview, and duration">
      </picture>
      <p align="center"><b>Research trace</b><br>Each step's tool, arguments, and result</p>
    </td>
    <td width="33%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="site/assets/screens/feature-docs-dark.webp">
        <img src="site/assets/screens/feature-docs-light.webp" alt="Knowledge base page: uploaded documents, each with an AI outline and summary that can be edited, regenerated, or deleted">
      </picture>
      <p align="center"><b>Knowledge base</b><br>Uploads, AI summaries, index rebuilds</p>
    </td>
    <td width="33%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="site/assets/screens/feature-tools-dark.webp">
        <img src="site/assets/screens/feature-tools-light.webp" alt="AI tools overview: counts of built-in tools, MCP servers, and custom API tools with management shortcuts">
      </picture>
      <p align="center"><b>AI tools</b><br>OpenAPI import and MCP servers</p>
    </td>
  </tr>
</table>

> The screenshots come from the real frontend with demo data; the documents, conversations, and numbers shown are illustrative. The interface itself is in Traditional Chinese.

## Architecture

```mermaid
flowchart TB
    subgraph Client ["Frontend · React 19 + TypeScript + Vite 8 (Bun)"]
        ChatUI["Chat<br/>SSE streaming, research trace, citations"]
        DocsUI["Knowledge base (admin)"]
        ToolsUI["AI tools (admin)"]
        AdminUI["Admin dashboard (admin)"]
    end

    subgraph Backend ["Backend · FastAPI (Python 3.12+)"]
        MW["Middleware<br/>security headers, rate limit, CORS"]
        Auth["Auth /api/auth<br/>RSA JWT, revocation list"]
        ChatAPI["Chat /api/chat (SSE)"]
        DocAPI["Documents /api/documents"]
        ToolAPI["Tools /api/api-tools, /api/mcp, /api/skills"]

        subgraph Core ["Agentic RAG core"]
            Agent["ResearchAgent<br/>ReAct tool loop"]
            Session["ResearchSession<br/>citations, URL provenance, trust boundary"]
            Registry["ResearchToolRegistry<br/>built-in, custom API, MCP tools, skills"]
            Retriever["HybridRetriever<br/>RRF, exact matches, rerank, threshold"]
            LLM["llm_client<br/>Ollama, vLLM, OpenAI, Foundry, Claude, Gemini"]
        end

        SSRF["SSRF guard<br/>per-hop validation"]
    end

    subgraph Storage ["Storage"]
        DB[("SQLite / PostgreSQL<br/>users, conversations, documents, rag_chunks, tools")]
        FAISS["FAISS IndexIDMap2<br/>keyed by chunk_id"]
        BM25["Whoosh BM25<br/>keyed by chunk_id"]
        Files["Uploads data/uploads"]
    end

    Client --> MW
    MW --> Auth & ChatAPI & DocAPI & ToolAPI
    ChatAPI --> Agent
    Agent --> Session
    Agent --> Registry
    Agent --> LLM
    Registry --> Retriever
    Registry --> SSRF
    SSRF -.-> Ext["External sites, APIs, and MCP servers"]
    Retriever --> FAISS & BM25
    DocAPI --> Files
    DocAPI --> DB
    Retriever -.->|reconciled at startup| DB
    Auth --> DB
    ToolAPI --> DB
```

See [Architecture](docs/architecture_en.md) for module-level design; retrieval, the research agent, and security each have their own document: [Document Processing & Retrieval](docs/retrieval_en.md), [Research Agent & Tools](docs/agent_en.md), and [Authentication & Security Design](docs/security-design_en.md).

## Quick Start

### Requirements

| Item | Requirement | Notes |
|---|---|---|
| Python | 3.12 or later | Backend |
| Bun | 1.x | Frontend package manager, dev server, and build |
| Database | SQLite (bundled with Python) or PostgreSQL | SQLite works with zero dependencies |
| Models | About 1.2 GB downloaded on first start | Embedding model `BAAI/bge-small-zh-v1.5` and reranker `BAAI/bge-reranker-base` |
| LLM | Any one | A local Ollama or vLLM, or an OpenAI, Microsoft Foundry, Anthropic, or Gemini API key |

### 1. Get the source

```bash
git clone https://github.com/Scorpio-meow/AskMiao.git
cd AskMiao
```

### 2. Configure and start the backend

```bash
cd backend

# create and activate a virtual environment (on Windows you can use py -m venv .venv)
python -m venv .venv
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
# Linux / macOS
source .venv/bin/activate

# requirements.txt pins every package version with hashes, verified on install
pip install -r requirements.txt
cp .env.example .env
```

Edit `backend/.env` before starting:

1. **Database**: the template's `DATABASE_URL` points to PostgreSQL; for a zero-dependency start use `DATABASE_URL=sqlite:///./chatbot.db`.
2. **Keys**: replace `TOOL_SECRETS_KEY` with a Fernet key generated for this deployment (the template value is not a valid key, and the backend refuses to start until it is replaced):

   ```bash
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```

   JWTs are always signed with the RSA keys in `backend/keys/`, so no separate signing secret is needed.
3. **Models**: `.env` needs no provider settings. Model addresses and keys are set up as API connections in the UI after the backend starts; see step 5.
4. **Web access**: `web_search` queries a self-hosted SearXNG, and the template's `WEB_SEARCH_ENDPOINT` points to `http://127.0.0.1:18888/search` on this machine; see [configuration reference: SearXNG](docs/configuration_en.md#searxng) for how to start it. If you do not need web access, set `ENABLE_WEB_SEARCH=false` instead.

The template provides the other required settings, and their template values suit local development: `HOST=127.0.0.1` accepts local connections only, `RELOAD=false`, `COOKIE_SECURE=false` (must be `true` when serving over HTTPS), `ENABLE_API_DOCS=false`, `ALLOW_REGISTRATION=false` (see step 4 for the first admin), `EMAIL_ENABLED=false` (no letters to verify email addresses), and the four login failure throttling thresholds; see [Configuration](#configuration) for each. Then run the backend:

```bash
python main.py
```

The first start creates the database tables, generates the RSA keys for JWT (`backend/keys/`, which the backend account must be able to write; the backend refuses to start if the keys cannot be loaded), and downloads the embedding and reranker models. When it is up:

- API: `http://localhost:8001`
- Interactive API docs (Swagger UI): `http://localhost:8001/docs`, served only with `ENABLE_API_DOCS=true` (the template has `false`; keep it off for public deployments)

> [!NOTE]
> `init_db.py` is a compatibility script that adds columns and indexes to older PostgreSQL databases; fresh installs do not need it, and SQLite does not support its `ADD COLUMN IF NOT EXISTS` statement.

### 3. Start the frontend

In another terminal:

```bash
cd frontend
bun install
bun run dev
```

`bun install` installs only what the committed `bun.lock` records (`frontend/bunfig.toml` sets `frozenLockfile = true`) and fails when `bun.lock` and `package.json` disagree.

Open `http://localhost:3000`. Without `frontend/.env`, the frontend calls the relative path `/api`, which the Vite dev server proxies to `http://127.0.0.1:8001`, so no CORS setup is needed. If you copied `frontend/.env.example` (`PORT=3001`, calling the backend directly), open `http://localhost:3001` instead.

> [!NOTE]
> The Vite dev and preview servers listen on `localhost` only, so other devices on the LAN cannot reach them. To serve other devices, build with `bun run build` and serve `frontend/build/` from a real web server that reverse-proxies `/api`.

### 4. Create the first admin

The knowledge base, AI tools, and admin dashboard pages are admin-only, and no admin account exists out of the box. The template's `ALLOW_REGISTRATION=false` keeps self-registration closed (the login page shows no sign-up link and `POST /api/auth/register` returns `403`), so an admin creates accounts with `scripts/create_user.py`:

1. In `backend/` (with the virtual environment active), run the command below and enter the password twice when prompted. User names are 3 to 50 characters of Chinese characters, English letters, digits, underscores, and hyphens, and like emails they must be unique regardless of case, while signing in needs the original upper and lower case; passwords need at least 8 characters and must not be a common password.

   ```bash
   python scripts/create_user.py --username admin --email admin@example.com --admin
   ```

2. Sign in to the frontend with that account to see the admin pages. Create other accounts with the same script (without `--admin` for a regular user), or promote existing users in the admin dashboard.

The password is entered interactively, so it never lands in the shell history or the process list. The script applies the same rules as registration and goes through the backend's own settings and database connection, so it works for both SQLite and PostgreSQL; run it from `backend/` so that a relative path such as `sqlite:///./chatbot.db` points to the database the backend uses.

With `ALLOW_REGISTRATION=true` you can instead create an account on the frontend's register page, then run the command below in `backend/` to make it an admin (replace `your_username` with the name you just registered) and sign out and back in:

```bash
python -c "from sqlalchemy import text; from app.models.database import engine; conn = engine.connect(); conn.execute(text('UPDATE users SET is_admin = :flag WHERE username = :name'), {'flag': True, 'name': 'your_username'}); conn.commit()"
```

### 5. Upload documents and ask

1. As an admin, open "Admin → Shared API connections", create a connection, and choose which accounts may use it (each account can also create its own under "Profile → My API connections"). To have uploads summarized by a model and scanned PDFs recognized, pick a model for each under "Admin → System models".
2. Open the knowledge base page and upload documents (up to 10 files per upload, each within `MAX_FILE_SIZE_MB`). AskMiao extracts the text, writes a summary, and indexes it.
3. Back in chat, pick a connection's model and a reasoning level, then ask. Each `[n]` in the answer maps to a source badge below it.

### Using PostgreSQL (optional)

`backend/docker-compose.yml` provides PostgreSQL 17. When the data volume is first initialized, it runs `init.sql` (creates the tables) and then `init-app-role.sh` (creates the non-superuser account the backend connects with and hands it ownership of the tables). First set these three in `backend/.env` (compose refuses to start if any is missing), using two different random passwords, and point `DATABASE_URL` at the application account:

```dotenv
POSTGRES_PASSWORD=<password of the postgres superuser>
POSTGRES_APP_USER=askmiao_app
POSTGRES_APP_PASSWORD=<password of the application account>
DATABASE_URL=postgresql+psycopg2://askmiao_app:<password of the application account>@localhost:7690/chatbot
```

Then start the container:

```bash
cd backend
docker compose up -d
```

The container is published on the loopback address `127.0.0.1:7690` only, so neither the LAN nor the internet can reach it. `POSTGRES_PASSWORD` is only for compose and database administration, and the backend never reads it; the backend connects as a non-superuser, so even a SQL injection cannot run system commands or read server files. If a password contains characters such as `@`, `:`, or `/`, percent-encode them in `DATABASE_URL`.

### Deploying with Docker Compose

To deploy AskMiao on a host (for example a VM) for a team, `deploy/` provides a Docker Compose setup with PostgreSQL, the backend, nginx, and SearXNG; see the **[deployment guide](docs/deployment_en.md)** for the steps.

## Configuration

Backend settings live in `backend/.env`; the template `backend/.env.example` provides recommended values, and only `TOOL_SECRETS_KEY` must be generated. 28 settings have no default and the backend refuses to start if any is missing; see [required settings](docs/configuration_en.md#required-settings) for the list. Model providers are not configured in `.env` but as API connections in the UI.

Every setting's default, template value, and effect, along with provider routing, resource limits, and frontend variables, is in the **[configuration reference](docs/configuration_en.md)**.

## Troubleshooting

Common problems such as the backend failing to start, sign-in being paused, the frontend not reaching the backend, every question finding nothing, or tools always asking for approval are collected in **[Troubleshooting](docs/troubleshooting_en.md)**. For problems with a Docker Compose deployment, see the [deployment guide](docs/deployment_en.md).

## Documentation

| Document | Contents |
|---|---|
| [Deployment Guide](docs/deployment_en.md) | Deploying on a host with Docker Compose, HTTPS, backups, and updates |
| [Configuration Reference](docs/configuration_en.md) | Defaults and effects of every environment variable, provider routing, resource limits, threshold calibration, frontend settings |
| [Upgrade Guide](docs/upgrading_en.md) | Steps, rollback, and troubleshooting for every release from 8.0.0 on; older releases are in [Upgrading from Older Releases](docs/upgrading-legacy_en.md) |
| [Troubleshooting](docs/troubleshooting_en.md) | Common errors at startup, sign-in, in the frontend, and with tools, and how to fix them |
| [API Reference](docs/api_en.md) | Conventions, the endpoint overview, and error codes; request and response formats per path live in [`docs/api/`](docs/api/) |
| [Architecture](docs/architecture_en.md) | Layers, project structure, startup, data model, frontend architecture, deployment and operations |
| [Document Processing & Retrieval](docs/retrieval_en.md) | Text extraction, chunking, chunk storage and index consistency, hybrid retrieval and reranking |
| [Research Agent & Tools](docs/agent_en.md) | Research loop, prompts, agent mode, tool call approval, conversation files, the LLM layer, custom API tools, and MCP |
| [Authentication & Security Design](docs/security-design_en.md) | Authentication and authorization, threat coverage, SSRF protection, the tool-output trust boundary, error codes, and log redaction |
| [Architecture Decision Records](docs/adr/README_en.md) | Context, trade-offs, and amendments of major design decisions |
| [llms_en.txt](llms_en.txt) | File map, system constraints, and verification steps for AI agents |
| [Changelog](CHANGELOG_en.md) | What was added, changed, removed, and fixed in each release |
| [Website](https://scorpio-meow.github.io/AskMiao/) | Interactive demos of citations, the retrieval threshold, tool call approval, and outbound protection |

## Versioning

- **Current version**: 2026.12.2 (2026-12-25); see the [changelog](CHANGELOG_en.md).
- **Policy**: year.month.number, so `2026.12.0` is the first release of December 2026. The month has no leading zero, and the number starts at 0 each month. The version does not say whether a release is compatible: incompatible changes, such as new required settings or changes to API permissions or the index format, are stated at the top of that release's changelog entry and in the [upgrade guide](docs/upgrading_en.md). Releases up to 12.0.0 used [Semantic Versioning](https://semver.org/).
- **Where the version lives**: `__version__` in `backend/app/__init__.py` (used by the OpenAPI document and the MCP handshake) and `frontend/package.json`, updated together with `CHANGELOG.md` for each release.

## Contributing

Issues and pull requests are welcome. See [Contributing](.github/CONTRIBUTING_en.md) for the rules on branches and commit messages, test and check commands, dependencies, bilingual documentation, and keeping the intro site in sync, and read the [Code of Conduct](.github/CODE_OF_CONDUCT_en.md) before taking part.

- **Reporting problems**: bugs, feature requests, documentation issues, and accessibility barriers each have an [issue template](https://github.com/Scorpio-meow/AskMiao/issues/new/choose).
- **Security vulnerabilities**: report them privately as described in the [Security Policy](.github/SECURITY_en.md), not in a public issue.
- **Accessibility**: see the [Accessibility Statement](.github/ACCESSIBILITY_en.md) for what is in place, supported environments, and known limitations.

## License

Released under the [MIT License](LICENSE).