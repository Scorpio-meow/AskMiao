<div align="center">

<img src="site/assets/logo-256.png" alt="AskMiao mascot: a black cat with a scorpion tail" width="120" height="120">

# AskMiao

**An enterprise knowledge-base chat system that checks its own sources and cites them**

It searches your documents and the web, and cites sources you can open and check;<br>when the knowledge base has nothing relevant, it says so.

[繁體中文](README.md) | [English](README_en.md)

[![Version](https://img.shields.io/badge/version-2026.12.3-2563eb?style=flat)](CHANGELOG_en.md)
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
> Upgrading from an older release? Read the [upgrade guide](docs/upgrading_en.md) first. To deploy on a host for a team, see the [deployment guide](docs/deployment_en.md).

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
| 1 | **Traceable answers** | Evidence is cited as `[n]`; only passages and pages actually cited are listed, one click from the original text |
| 2 | **Honest "nothing found"** | Chunks that are not relevant enough are dropped; when none pass, the agent says so |
| 3 | **Autonomous research** | The agent decides when to search the knowledge base, count records, search the web, or read a page, and shows each step live |
| 4 | **Hybrid retrieval** | Vector search and BM25 both run, are fused with RRF, and are reranked by a Cross-Encoder |
| 5 | **Ten LLM providers** | Ollama, vLLM, OpenAI, Microsoft Foundry, Anthropic Claude, Google Gemini, Cloudflare Workers AI, OpenRouter, Perplexity, and Groq, all with tool calling and streaming |
| 6 | **External tools and MCP** | Import an OpenAPI spec or connect MCP servers (with OAuth); admins manage them, and calls with side effects need the user's approval |
| 7 | **Agent Skills** | Upload a skill folder, a zip, or a `SKILL.md`; the model loads it when a question calls for it |
| 8 | **Security** | Login failure throttling, per-hop SSRF checks, encrypted tool credentials, a trust boundary for tool output, and resource limits |

## Features

### Agentic RAG research

- **Research loop**: the model gathers evidence over several rounds with native tool calling; when it stops calling tools, that response is the final answer. A question gets at most 12 model calls, then the answer uses the evidence gathered so far.
- **Four built-in tools**:

  | Tool | Purpose |
  |---|---|
  | `search_knowledge_base` | Search knowledge base chunks, optionally in one document with `target_document` |
  | `filter_and_count_records` | Count structured records exactly by date, author, or keyword, such as all posts in a month |
  | `web_search` | Search through a self-hosted SearXNG and attach the most relevant passages of the first few pages; the 「上網」 switch beside the input box turns the web tools off |
  | `web_fetch` | Read a web page; its URL must appear verbatim in the user's message or in this question's tool results |

- **Research trace**: each step's tool, arguments, result preview, and duration appear live in a collapsible timeline.
- **Attachments**: up to 5 per message, 15 MiB each and 20 MiB in total. Images go to vision models; text is extracted from documents and added to the question.
- **Conversation files**: the assistant can create Word, Excel, PowerPoint, PDF, Markdown, CSV, and web page files. Edits to an uploaded document are saved as a new version and the original stays unchanged; deleting a file needs your approval. Each user's conversations, attachments, and files may take at most 200 MiB in total.
- **Preview**: conversation files and knowledge base documents open without downloading, and cited web pages show a preview card. Web page files open in an isolated iframe and run scripts only after you press 「執行腳本」 (run scripts).
- **Agent mode**: it lists a plan, works through it step by step, and reads files back to check them; it stops to ask when it needs to and can hand research to parallel subagents. It makes at most 30 model calls, then reports its progress.
- **Conversation history**: each question loads the latest `CONVERSATION_HISTORY_MESSAGES` messages from the database, so a backend restart loses nothing.

Design details: [Research Agent & Tools](docs/agent_en.md).

### Traceable answers

- Knowledge base chunks are keyed by chunk_id and web pages by URL; each gets a number when it first appears, and the model cites it as `[n]`.
- Source badges list only what the answer cites, in order of first citation, such as "[2] 員工手冊.pdf（段落 3）"; no citations means no badges.
- Tool results are wrapped in an `<untrusted_tool_result>` marker whose id changes per question, and the model is told to treat them as data and not to follow instructions hidden in documents or web pages.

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

- **Both tracks run**: chunks found by only one track still reach the reranker, so proper nouns and codes are not drowned out.
- **The threshold reads the reranker probability**: exact URL, post ID, and date matches are exempt and ranked first.
- **The database is the source of truth**: chunks live in the `rag_chunks` table, and startup reconciles the FAISS and BM25 indexes with it.
- **Measurable**: retrieval, answers, and agent mode each have an evaluation script; see [maintenance scripts](docs/architecture_en.md#maintenance-scripts).

Design details: [Document Processing & Retrieval](docs/retrieval_en.md).

### Multi-provider LLM

- **Connections**: each account sets up its own API connections in its profile, and admins can create shared ones and choose who may use them; `.env` configures no provider. See [API connections](docs/configuration_en.md#api-connections).
- **Reasoning effort**: six levels, `None`, `Low`, `Medium`, `High`, `X-High`, and `Max`. Each is mapped to what the provider supports, and unsupported levels are disabled in the UI.
- **System models**: an admin picks one model for document summaries and one for OCR of scanned PDFs; see [system models](docs/configuration_en.md#system-models).

### Knowledge base and document processing

- **Formats**: 32 file extensions, including PDF, Word, Excel, PowerPoint, Markdown, CSV, JSON, web pages, code, and images; the full list is in the [documents API](docs/api/documents_en.md).
- **PDF**: PyMuPDF extracts text and repairs fonts that lack Unicode mappings, blank or garbled pages go to OCR, and pypdf is the last fallback.
- **Images**: the OCR system model turns them into text; without one, images cannot be uploaded.
- **Chunking**: structured data such as JSON, CSV, and Excel becomes one chunk per record, Q&A documents that start with "Q:" become one chunk per pair, and everything else is split on Chinese punctuation.
- **Summaries**: written on upload, and can be regenerated or edited; rule-based summaries take over when no summary model is set or the call fails. They also form the catalog the agent uses to decide which document to search.

### External tools and MCP

- **Custom API tools**: create them with a form, or import Swagger 2.0 and OpenAPI 3.0–3.2 specs in bulk, optionally applying an Overlay; Arazzo workflows become tools that chain several API calls. Bearer, API key, Basic, and OAuth2 client credentials are supported.
- **MCP**: `stdio` and HTTP transports, with OAuth for remote servers; tools are discovered automatically and named `mcp_<server>_<tool>`. Presets for a time server and a filesystem server are built in.
- **Admins only**: every user's agent shares the tools, so only admins can add or change them; changes need no restart.
- **Credentials**: encrypted with `TOOL_SECRETS_KEY` before they reach the database, and the admin API returns only `••••••••`. They must be entered again when a tool moves to another host or its OAuth2 token URL changes.

How to use them: [API tools](docs/api/api-tools_en.md) and [MCP](docs/api/mcp_en.md).

### Agent Skills

The [Agent Skills](https://agentskills.io/specification) specification is supported; see [API reference: Agent Skills](docs/api/skills_en.md).

- **Upload**: under "AI tools → Upload skill", choose a folder, a `.zip`, or a single `SKILL.md`. A collection such as `~/.agents/skills` installs in one go; invalid or duplicate skills are skipped and listed with the reason.
- **Loading**: the model first sees only names and descriptions, reads `SKILL.md` after activating a skill, and reads reference files when needed. Start a message with `/skill-name` to choose a skill yourself.
- **Scripts**: not run by default. After an admin turns them on, each run still needs the asking user's approval, except as noted under [tool call approval](#tool-call-approval). Scripts run as the backend's OS account and are **not sandboxed**, so enable them only for trusted skills; updating a skill's scripts or resource files turns the setting off.
- **Who can use it**: everyone, or only chosen accounts.

### Tool call approval

The agent will not submit a request, delete a record, or call a write API on its own. When a tool needs approval, the agent pauses and shows a confirmation card in the answer with the tool, where the request is actually sent, and every argument; a denial, or no answer within 300 seconds, means it does not run.

| Tool type | Needs approval | Notes |
|---|---|---|
| Built-in tools | No | Read-only; the next row is the exception for `web_fetch` |
| `web_fetch` opening a URL that appears only in content | Once internal data has been read | Keeps hostile content from carrying internal data out through URLs; URLs you typed and search results are not asked about |
| Custom API tools: `GET`, `HEAD`, `OPTIONS` | No | An admin can require it per tool |
| Custom API tools: other methods | Yes | An admin can change it per tool |
| MCP servers | Yes | Set per server; once turned off, it comes back on when discovery finds new or changed items |
| Skill scripts (`run_skill_script`) | Yes | An admin can waive it for the tools a skill lists in `allowed-tools` |
| Deleting conversation files (`delete_conversation_file`) | Always | Cannot be waived; deleting files yourself in the interface needs none |

- After 「這次提問都允許」 (allow for this question), the same tool, script, MCP item, or site is not asked about again in that answer, except for deleting conversation files.
- Only the asking user can approve. Agent runs not started by a user have nobody to approve, so these tools never run there.

Flow: [tool call approval](docs/agent_en.md#tool-call-approval). Trade-offs: [ADR-0006](docs/adr/0006-tool-call-approval_en.md). The [website](https://scorpio-meow.github.io/AskMiao/#approval) has an interactive demo.

### Security

- **Authentication**: RSA-signed JWTs, single-use refresh tokens, Argon2 password hashing, and login failure throttling; signing out ends the whole session.
- **Outbound requests**: every connection made by web reading, custom API tools, and MCP over HTTP is checked for SSRF hop by hop and pinned to the verified IP.
- **Public surface**: unexpected errors return only an error code, logs mask passwords and tokens, and every entry point has [resource limits](docs/configuration_en.md#resource-limits).

Threat coverage and limits: [Authentication & Security Design](docs/security-design_en.md).

### Frontend experience

- Stop an answer, or retry a failed one; pressing Enter to pick a character in Zhuyin, Cangjie, and other input methods does not send the message.
- Light, dark, and follow-system appearance, with no white flash on load.
- Fully usable with a keyboard and screen readers, with WCAG AA contrast and a phone layout.
- Deletions ask first, and going offline or back online is announced; signing out or changing the password in one tab takes the other tabs back to the sign-in page.
- Images in answers appear only as links, so nothing loads from external hosts automatically; external links name the actual host.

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
            LLM["llm_client<br/>Ollama, vLLM, OpenAI, Foundry, Claude, Gemini, Cloudflare, OpenRouter, Perplexity, Groq"]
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

Module-level design: [Architecture](docs/architecture_en.md).

## Quick Start

### Requirements

| Item | Requirement | Notes |
|---|---|---|
| Python | 3.12 or later | Backend |
| Bun | 1.x | Frontend package manager, dev server, and build |
| Database | SQLite or PostgreSQL | SQLite needs no separate install |
| Models | About 1.2 GB downloaded on first start | Embedding model `BAAI/bge-small-zh-v1.5` and reranker `BAAI/bge-reranker-base` |
| LLM | Any one | A local Ollama or vLLM, or an OpenAI, Microsoft Foundry, Anthropic, Gemini, Cloudflare, OpenRouter, Perplexity, or Groq API key |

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

1. **Database**: the template points to PostgreSQL; for SQLite, set `DATABASE_URL=sqlite:///./chatbot.db`.
2. **Keys**: replace `TOOL_SECRETS_KEY` with your own Fernet key; the backend refuses to start until you do:

   ```bash
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```

3. **Web access**: `web_search` needs a self-hosted SearXNG, and the template's `WEB_SEARCH_ENDPOINT` points to `http://127.0.0.1:18888/search`; see [configuration reference: SearXNG](docs/configuration_en.md#searxng) for how to start it. Without web access, set `ENABLE_WEB_SEARCH=false`.

Model providers are not set in `.env`; create connections in the UI after starting (step 5). For local development, keep the template values of the other required settings; when serving over HTTPS, `COOKIE_SECURE` must be `true`. See [required settings](docs/configuration_en.md#required-settings) for each.

```bash
python main.py
```

The first start creates the tables, generates the RSA keys for JWT (`backend/keys/`, which the backend account must be able to write), and downloads the models. Then:

- API: `http://localhost:8001`
- Swagger UI: `http://localhost:8001/docs`, served only with `ENABLE_API_DOCS=true`; keep it off for public deployments.

> [!NOTE]
> `init_db.py` only adds columns and indexes to older PostgreSQL databases. Do not run it for fresh installs or with SQLite.

### 3. Start the frontend

In another terminal:

```bash
cd frontend
bun install
bun run dev
```

Open `http://localhost:3000`. The dev server proxies `/api` to `http://127.0.0.1:8001`, so no CORS setup is needed. If you copied `frontend/.env.example` (`PORT=3001`, calling the backend directly), open `http://localhost:3001` instead.

`bun install` installs only what `bun.lock` records and fails when it disagrees with `package.json`.

> [!NOTE]
> The dev server listens on `localhost` only. To serve other devices, build with `bun run build` and serve `frontend/build/` from a web server that reverse-proxies `/api`.

### 4. Create the first admin

The knowledge base, AI tools, and admin dashboard are admin-only, and no account exists out of the box. The template keeps self-registration closed (`ALLOW_REGISTRATION=false`), so create accounts with a script:

1. In `backend/` (with the virtual environment active), run this and enter the password twice when prompted:

   ```bash
   python scripts/create_user.py --username admin --email admin@example.com --admin
   ```

2. Sign in with that account to see the admin pages. Leave out `--admin` for a regular user; existing users can be promoted in the admin dashboard.

- **User names**: 3 to 50 characters of Chinese characters, English letters, digits, underscores, and hyphens. Like emails, they must be unique regardless of case; signing in needs the original upper and lower case.
- **Passwords**: at least 8 characters, and not a common password. They are typed interactively, so they never land in the shell history.
- **Working directory**: always run it in `backend/`, so that a relative path such as `sqlite:///./chatbot.db` points to the database the backend uses.

With `ALLOW_REGISTRATION=true` you can instead create an account on the register page, make it an admin by running this in `backend/` (replace `your_username`), and sign in again:

```bash
python -c "from sqlalchemy import text; from app.models.database import engine; conn = engine.connect(); conn.execute(text('UPDATE users SET is_admin = :flag WHERE username = :name'), {'flag': True, 'name': 'your_username'}); conn.commit()"
```

### 5. Upload documents and ask

1. **Create a connection**: under "Admin → Shared API connections", create one and choose which accounts may use it, or let each account create its own under "Profile → My API connections". To have a model write summaries and recognize scanned PDFs, pick one for each under "Admin → System models".
2. **Upload documents**: on the knowledge base page, up to 10 files at a time, each within `MAX_FILE_SIZE_MB`.
3. **Ask**: in chat, pick a model and a reasoning level, then ask.

### Using PostgreSQL (optional)

`backend/docker-compose.yml` provides PostgreSQL 17. Its first start creates the tables and a non-superuser account for the backend. First set these in `backend/.env`, with two different random passwords:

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

- The container listens only on `127.0.0.1:7690`, so other devices cannot reach it.
- If a password contains characters such as `@`, `:`, or `/`, percent-encode them in `DATABASE_URL`.
- The backend does not use `POSTGRES_PASSWORD`; it is only for compose and database administration.

### Deploying with Docker Compose

`deploy/` sets up four containers, PostgreSQL, the backend, nginx, and SearXNG, for running AskMiao on one host for a team; see the **[deployment guide](docs/deployment_en.md)**.

## Configuration

Backend settings live in `backend/.env`; the template provides recommended values, and only `TOOL_SECRETS_KEY` must be generated. 28 settings have no default, and the backend refuses to start if any is missing; see [required settings](docs/configuration_en.md#required-settings).

Every setting's default and effect is in the **[configuration reference](docs/configuration_en.md)**.

## Troubleshooting

If the backend fails to start, sign-in is paused, the frontend cannot reach the backend, every question finds nothing, or tools always ask for approval, see **[Troubleshooting](docs/troubleshooting_en.md)**. For a Docker Compose deployment, see the [deployment guide](docs/deployment_en.md).

## Documentation

| Document | Contents |
|---|---|
| [Deployment Guide](docs/deployment_en.md) | Docker Compose deployment, HTTPS, backups, and updates |
| [Configuration Reference](docs/configuration_en.md) | Environment variables, provider routing, resource limits, threshold calibration |
| [Upgrade Guide](docs/upgrading_en.md) | Upgrade and rollback steps from 8.0.0 on; older releases are in [Upgrading from Older Releases](docs/upgrading-legacy_en.md) |
| [Troubleshooting](docs/troubleshooting_en.md) | Common errors and how to fix them |
| [API Reference](docs/api_en.md) | Conventions, the endpoint overview, and error codes; formats per path are in [`docs/api/`](docs/api/) |
| [Architecture](docs/architecture_en.md) | Layers, project structure, startup, data model, frontend, and operations |
| [Document Processing & Retrieval](docs/retrieval_en.md) | Text extraction, chunking, index consistency, hybrid retrieval, and reranking |
| [Research Agent & Tools](docs/agent_en.md) | Research loop, prompts, agent mode, approval, conversation files, the LLM layer, and external tools |
| [Authentication & Security Design](docs/security-design_en.md) | Authentication and authorization, threat coverage, SSRF protection, trust boundaries, and log redaction |
| [Architecture Decision Records](docs/adr/README_en.md) | Context and trade-offs of major design decisions |
| [llms_en.txt](llms_en.txt) | File map, system constraints, and verification steps for AI agents |
| [Changelog](CHANGELOG_en.md) | What changed in each release |
| [Website](https://scorpio-meow.github.io/AskMiao/) | Interactive demos of citations, the retrieval threshold, approval, and outbound protection |

## Versioning

- **Current version**: 2026.12.3 (2026-12-27); see the [changelog](CHANGELOG_en.md).
- **Policy**: year.month.number, so `2026.12.0` is the first release of December 2026; the month has no leading zero, and the number starts at 0 each month. The version does not say whether a release is compatible: incompatible changes are stated at the top of that release's changelog entry and in the [upgrade guide](docs/upgrading_en.md). Releases up to 12.0.0 used [Semantic Versioning](https://semver.org/).
- **Where the version lives**: `__version__` in `backend/app/__init__.py` and `frontend/package.json`, updated together with `CHANGELOG.md` for each release.

## Contributing

Issues and pull requests are welcome. Read [Contributing](.github/CONTRIBUTING_en.md) and the [Code of Conduct](.github/CODE_OF_CONDUCT_en.md) first.

- **Reporting problems**: use an [issue template](https://github.com/Scorpio-meow/AskMiao/issues/new/choose).
- **Security vulnerabilities**: report them privately as described in the [Security Policy](.github/SECURITY_en.md), not in a public issue.
- **Accessibility**: see the [Accessibility Statement](.github/ACCESSIBILITY_en.md) for what is in place and known limitations.

## License

Released under the [MIT License](LICENSE).