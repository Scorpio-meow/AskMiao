# Authentication & Security Design

[繁體中文](security-design.md) | [English](security-design_en.md)

> Authentication and authorization, outbound request protection, the tool-output trust boundary, error codes and log redaction in AskMiao. To report a vulnerability, follow the [security policy](../.github/SECURITY_en.md).

## Contents

- [Overview](#overview)
- [Threat coverage](#threat-coverage)
- [Authentication and authorization](#authentication-and-authorization)
- [SSRF protection](#ssrf-protection)
- [Tool-output trust boundary and web restrictions](#tool-output-trust-boundary-and-web-restrictions)
- [Error codes (CWE-209 / CWE-497)](#error-codes-cwe-209--cwe-497)
- [Two-layer log redaction](#two-layer-log-redaction)
- [Other protections](#other-protections)

## Overview

- **Authentication**: RSA-2048 signed JWT access tokens (the backend refuses to start without usable RSA keys), with the account's status and permissions read from the database on every request; the refresh token lives in an HttpOnly cookie and is single-use; logout revokes both; a password change invalidates every token the account was issued before; passwords are hashed with Argon2 (legacy bcrypt hashes are upgraded at login).
- **Sign-in and registration**: once one login identifier or one source address reaches its failure threshold within the time window, logins pause and return `429` with `Retry-After` (thresholds set by the `LOGIN_*` settings); with `ALLOW_REGISTRATION=false`, self-registration is closed and an admin creates accounts with `scripts/create_user.py`.
- **Outbound requests**: OpenAPI spec URLs, `web_fetch`, custom API tools, and the MCP HTTP transport go through `ssrf_protection.py`, which re-checks every redirect, pins the connection to the validated IP, and blocks private networks, cloud metadata endpoints, and dangerous ports; user-supplied URLs and admin-configured endpoints each use their own DNS thread pool.
- **Tool credentials and parameters**: tool credentials are encrypted at rest with `TOOL_SECRETS_KEY` (Fernet) and can no longer be read through the admin API; custom API tools accept only the parameters declared in `parameters_schema` and answer anything else with `400`.
- **Resource limits**: request bodies, message length, attachment count and size, chat attachment parsing, tool results, concurrent streams, and attachment storage are all capped; see [resource limits](configuration_en.md#resource-limits).
- **Error codes**: unexpected exceptions reach clients only as a random error code, while full stack traces stay in the server log (CWE-209 / CWE-497).
- **Log redaction**: recursive object masking plus regex masking render passwords, tokens, and Authorization headers as `[REDACTED]`.
- **Dependencies**: the backend's `requirements.txt` pins every package version by hash, and the hashes are verified on install; the frontend commits `bun.lock` and sets `frozenLockfile = true`.
- **Deployment**: the compose PostgreSQL is accessed as a non-superuser; `HOST`, `RELOAD`, and `COOKIE_SECURE` must be set explicitly; the interactive API docs are served only with `ENABLE_API_DOCS=true`.
- **More**: security response headers, per-IP rate limiting (`X-Forwarded-For` is ignored unless a trusted reverse proxy is named in `FORWARDED_ALLOW_IPS`), a CORS allowlist, filename and path traversal checks, clickjacking protection in the frontend, and a CSP written into `index.html` at build time.

## Threat coverage

| Threat | Protection | Where |
|---|---|---|
| Prompt injection in documents or web pages | Tool results are wrapped in an `<untrusted_tool_result>` marker whose id changes per question, and attachments and the knowledge-base catalog have markers of their own; hidden characters, forged markers, and model role tokens in the content are neutralized before wrapping; `web_fetch` may only read whole URLs that appeared in the user's messages or this question's tool results | `rag/research_session.py`, `core/untrusted_text.py` |
| A web page file in a conversation sending its content out | The preview sits in an isolated iframe, does not run scripts by default, and blocks external resources and early connections; scripts run only after the user clicks "執行腳本" (run scripts) | `api/chat.py`, `services/file_preview.py` |
| A model endpoint entered by a user exhausting the backend | Replies on personal connections are capped in size, size per record, and total time, and compressed replies are refused | `core/personal_llm_transport.py` |
| Forging or flushing out logs | Control characters are escaped and stack traces prefixed; an invalid token writes one line, and requests blocked by the rate limit and security events repeated within a short time are only summarized | `core/security_logging.py`, `core/security.py` |
| SSRF and DNS rebinding | Scheme, port, hostname, IP, and DNS results are validated on every hop, and connections are pinned to the approved IP | `core/ssrf_protection.py` |
| The agent changing external systems on its own | Tool calls with side effects need the asking user's approval | `rag/tool_approval.py` |
| Abuse of tool configuration | Only admins manage tools; `stdio` subprocesses never inherit backend secrets and run in an empty temporary directory | `api/api_tools.py`, `api/mcp.py`, `services/mcp_service.py` |
| The model slipping in parameters a tool does not offer | Custom API tools accept only the parameters declared in `parameters_schema`; query parameters fixed in the tool URL cannot be overridden | `api/api_tools.py` |
| Tool credentials leaking with a database or backup | Custom API tools' headers and auth settings and MCP servers' environment variables and headers are encrypted with `TOOL_SECRETS_KEY`, and the admin API returns only a mask | `core/tool_secrets.py` |
| Tokens outliving a disabled account | Account status and role are read by `sub` on every request, and refresh tokens are single-use | `core/jwt_auth.py`, `api/auth.py` |
| A stolen token renewing indefinitely | A password change updates `users.tokens_valid_after`, invalidating every access and refresh token issued before it | `core/jwt_auth.py`, `crud/crud_user.py` |
| Password guessing | Failures are counted per login identifier and per source address, and logins pause with `429` once a threshold is reached | `core/login_throttle.py` |
| Anyone registering and using the knowledge base and tools | With `ALLOW_REGISTRATION=false`, registration returns `403` and admins create the accounts | `api/auth.py`, `backend/scripts/create_user.py` |
| Resource exhaustion | Request bodies, attachments and attachment parsing, tool results, streams, and concurrent password hashes are capped; documents are parsed in separate processes that are killed past a time or memory limit | `core/limits.py`, `core/body_limit.py`, `services/parse_sandbox.py` |
| A malicious file taking over a parsing library | A parsing process never receives the database connection or the encryption key; on Linux kernels with Landlock it can only read the program and the files handed to it and write to its own temporary directory; what it returns is read as data only | `services/parse_sandbox.py`, `core/landlock.py` |
| Leaking internals | Clients only get error codes; logs are redacted in two layers with field lengths capped | `core/error_response.py`, `core/security_logging.py` |
| SQL injection escalating to system commands | The compose PostgreSQL is accessed as a non-superuser, which cannot run commands with `COPY ... TO PROGRAM` or read server files | `backend/init-app-role.sh` |
| Injected HTML running scripts | The build writes a CSP into `index.html` that allows only the built scripts and the hashes of inline scripts | `frontend/vite.config.js` |
| Installing tampered or unreviewed package versions | The backend installs `requirements.txt` by hash, and the frontend installs from the frozen `bun.lock` | `backend/requirements.in`, `frontend/bun.lock` |

## Authentication and authorization

```mermaid
sequenceDiagram
    autonumber
    actor User as User (frontend)
    participant API as FastAPI
    participant BL as Revocation list (database)
    participant DB as Database

    User->>API: POST /api/auth/login (username or email, password)
    API->>API: Login throttling: return 429 at once while the identifier or source address is paused
    API->>DB: Look up the account and verify the password with Argon2 (failures are counted)
    API-->>User: Access token (JSON) + refresh token (HttpOnly cookie)
    User->>API: Call the API (Authorization: Bearer)
    API->>BL: Check whether the token is revoked
    API->>API: Verify the RS256 signature, expiry, and token type
    API->>DB: Load the account by sub: exists, active, token not issued before tokens_valid_after
    API-->>User: Response (identity and permissions from the database)
    Note over User,API: With less than 5 minutes left or on a 401, the frontend calls /api/auth/refresh
    User->>API: POST /api/auth/refresh (cookie)
    API->>DB: Likewise confirm by sub that the account exists, is active, and the token is not older than tokens_valid_after
    API->>BL: Revoke the used refresh token
    API-->>User: New access token + reset cookie
    User->>API: POST /api/auth/logout (signature only, so an expired access token works)
    API->>BL: Revoke both tokens until they expire
    API-->>User: Delete the cookie
```

| Aspect | Design |
|---|---|
| Signing | Always RSA-2048 RS256; the key pair lives in `backend/keys/` and is generated on first start. If the keys cannot be loaded or generated, the backend refuses to start in every environment; there is no shared-secret fallback |
| Access token | Valid for `ACCESS_TOKEN_EXPIRE_MINUTES` minutes; carries `sub`, `username`, `email`, `role`, `is_admin`, `iat`, and `type: access` |
| Account binding | On every request `resolve_token_user()` loads the account by `sub`: a missing or deactivated account, or an `iat` earlier than the account's `tokens_valid_after` (equal to `created_at` when the account is created, so a deleted account's reused id gets no old tokens; set to the current time on a password change; `iat` keeps microseconds, so a token issued earlier within the same second is rejected too), gets `401`; `username`, `role`, and `is_admin` come from the database, not the token |
| Refresh token | Valid for `REFRESH_TOKEN_EXPIRE_DAYS` days; carries only `sub` and `type: refresh`, stored in an HttpOnly cookie (path `/api/auth`, `Secure` per the required `COOKIE_SECURE`, no longer derived from `ENVIRONMENT`, `SameSite` `lax` by default); single-use, so each exchange revokes the old token and resets the cookie |
| Passwords | Argon2 hashes; legacy bcrypt hashes still verify and are re-hashed with Argon2 on sign-in. Registration, password changes, and admin password resets require 8 to 256 characters of any kind (leading and trailing spaces do not count toward the minimum) but reject common passwords (the entries of 8 or more characters in the UK NCSC list of the 100,000 most used passwords, compared case-insensitively; the list is `core/common_passwords.txt`); hashing and verification run in worker threads, at most 4 at once |
| Password change | `POST /api/auth/change-password` moves `tokens_valid_after` to the current time and clears the refresh token cookie: every token the account was issued before (on other devices, possibly leaked, and the current one) stops working, and the frontend clears the sign-in state and returns to the login page |
| Login throttling | `app/core/login_throttle.py` counts failures per login identifier (case-insensitive, surrounding whitespace ignored) and per source address: once `LOGIN_MAX_FAILURES_PER_ACCOUNT` or `LOGIN_MAX_FAILURES_PER_ADDRESS` failures occur within `LOGIN_FAILURE_WINDOW_SECONDS`, logins for that identifier or address pause for `LOGIN_LOCKOUT_SECONDS` seconds, during which passwords are not checked and the API returns `429` with `Retry-After` (logged as `LOGIN_THROTTLED`). The lockout is checked again after a password-hashing slot is acquired, and a failure is recorded before the slot is released, so once locked, a burst of concurrent requests completes at most the 4 already being verified. Unknown and deactivated accounts are counted too and verify the password against a dummy hash, so they get the same response, in the same time, as existing ones; a successful login clears only that identifier's record. The counts live in process memory, with at most 10,000 identifiers and 10,000 addresses tracked, evicting those without a recent failure first |
| Registration | With `ALLOW_REGISTRATION=false`, `POST /api/auth/register` returns `403` and writes a security log entry (`REGISTER_REJECTED`); `GET /api/auth/registration` (no login needed) returns `{"enabled": bool}`, which the frontend uses to show or hide the sign-up link. Accounts, including the first admin, are created with `backend/scripts/create_user.py`, which applies the same rules as registration, creates an admin with `--admin`, and reads the password interactively; admins can also create accounts from the admin dashboard with `POST /api/admin/users` (security log `ADMIN_USER_CREATED`) |
| Authorization | Admin endpoints check the account's `is_admin` in the database, so changes apply on the next request. `GET /api/admin/users` and `PUT /api/admin/users/{user_id}` return only `UserProfile` fields, never the password hash; changes to an account's role or status and account deletions are written to the security log (`ADMIN_USER_UPDATED`, `ADMIN_USER_DELETED`). Admins reset another account's password with `PUT /api/admin/users/{user_id}/password` (their own still has to be changed from the profile page), which likewise moves `tokens_valid_after` to the current time and is written to the security log (`ADMIN_PASSWORD_RESET`) |
| Revocation | Logout writes the SHA-256 hashes of the tokens (not the tokens themselves) and their expiry to the database's `revoked_tokens` table until they expire, deleting expired rows whenever a new one is written; revocations survive restarts and every process shares them. Logout verifies only the access token's signature, so it still revokes the refresh token and clears the cookie after the access token expires, but the `Authorization` header is still required, so a cross-site form cannot trigger a logout |

**Known limitations**: the login failure counts are cleared on restart and are not shared across processes. See [API reference: known limitations](api_en.md#known-limitations).

## SSRF protection

Every outbound request driven by user input (OpenAPI spec URLs, `web_fetch`, custom API tools, the MCP HTTP transport, and non-admin users' personal LLM API connections) goes through `app/core/ssrf_protection.py`:

```mermaid
flowchart LR
    Input["URL"] --> Scheme{"Scheme<br/>http / https"}
    Scheme --> Port{"Port<br/>dangerous port list"}
    Port --> Host{"Hostname<br/>localhost, .internal, ..."}
    Host --> Resolve["Resolve every IP via DNS<br/>dedicated thread pool per source, 5 s timeout"]
    Resolve --> IPCheck{"IP ranges"}
    IPCheck -->|private, loopback, link-local, reserved, cloud metadata| Block["Reject (SSRFProtectionError)"]
    IPCheck -->|public| Allow["Connect to the validated IP; re-validate every redirect"]
```

| Category | Blocked |
|---|---|
| IPv4 | `0.0.0.0/8`, `10.0.0.0/8`, `100.64.0.0/10`, `127.0.0.0/8`, `169.254.0.0/16` (including the cloud metadata address `169.254.169.254`), `172.16.0.0/12`, `192.0.0.0/24`, `192.0.2.0/24`, `192.88.99.0/24`, `192.168.0.0/16`, `198.18.0.0/15`, `198.51.100.0/24`, `203.0.113.0/24`, `224.0.0.0/4`, `240.0.0.0/4`, `255.255.255.255/32` |
| IPv6 | `::/128`, `::1/128`, `::ffff:0:0/96` (the embedded IPv4 address is checked too), `64:ff9b::/96`, `64:ff9b:1::/48` (NAT64 local-use), `100::/64`, `2001::/23`, `2001:db8::/32`, `2002::/16` (6to4), `fc00::/7`, `fe80::/10`, `ff00::/8` |
| Hostnames | `localhost`, `localhost.localdomain`, `broadcasthost`, `ip6-localhost`, `ip6-loopback`, `local`, `internal`, `metadata.google.internal`, `metadata.internal`, and names ending in `.localhost`, `.local`, `.internal`, `.lan`, `.home.arpa`, `.localdomain`, or `.corp` |
| Ports | 22, 23, 25, 111, 135, 139, 445, 1433, 1521, 2375, 2376, 3306, 5432, 6379, 11211, 27017 |

The httpx clients of custom API tools and the MCP HTTP transport use `SSRFSafeTransport`: it re-validates before the first request and every redirect and pins the connection to the IP approved during validation (the `Host` header and TLS SNI and certificate checks keep the original hostname), so a second DNS lookup at connect time cannot be steered into the intranet by DNS rebinding; redirects are followed by hand with `send_following_redirects`, and redirect response bodies are never read. `safe_fetch_text` (`web_fetch` and spec URLs) validates each redirect by hand, pins the IP the same way, and caps the download size and the number of redirects. DNS lookups run in two dedicated thread pools by source: user-supplied URLs (`web_fetch` and non-admin users' personal LLM API connection endpoints, `DnsPool.USER_URL`, 8 threads) and admin-configured endpoints (custom API tools, MCP HTTP servers, OpenAPI spec URLs, `DnsPool.CONFIGURED_ENDPOINT`, 4 threads). `getaddrinfo` cannot be cancelled, so a user who fills the first pool with slow domains does not stall the checks for tools and spec imports; a lookup that exceeds the 5-second timeout is treated as unresolvable, and neither pool occupies the shared thread pool. These clients ignore the `HTTP_PROXY` and `HTTPS_PROXY` environment variables. `backend/tests/test_ssrf_protection.py` covers this behavior.

Whether an LLM API connection is checked depends on its owner: a non-admin user's personal connection has its API address validated against the rules above when it is created or updated, and the requests actually sent (chat, connection tests, model list lookups) also go through `SSRFSafeTransport` (`SSRFSafeHttpx2Transport` for the Claude SDK client), which re-validates before every request and pins the connection to the validated IP, so it cannot reach intranet addresses. Because users enter these addresses themselves, the replies are also capped in total size, size per record, and total time, and compressed replies are refused (`core/personal_llm_transport.py`; values in [resource limits](configuration_en.md#resource-limits)). Shared connections, admins' personal connections, and system models are configured by admins and are not checked (`public_only=False`), so they may point at model servers on the intranet.

> [!NOTE]
> The SSRF demo on the intro site (`site/`) reproduces this check order and these block lists in the browser; update `site/index.html` and `site/main.js` whenever the rules change.

## Tool-output trust boundary and web restrictions

Tool results (knowledge-base chunks, web pages, external API responses) may carry prompt injection. The agent always wraps them in an `<untrusted_tool_result>` marker whose id changes per question; the system prompt treats them as data only and forbids splicing conversation or knowledge-base content into URLs or search queries. Code enforces three more limits:

1. **URL provenance**: `web_fetch` may only read URLs that appeared as a whole URL in the user's messages or in the data fields of this question's built-in tool results (both sides normalized to httpx's form and compared exactly; the matched URL is what gets fetched). When the user picks one of the model's own `ask_user` options, a URL in that option does not count as one the user supplied.
2. **Domain allowlist**: `WEB_FETCH_ALLOWED_DOMAINS` restricts the readable domains (subdomains included); only an explicit `*` means unrestricted. The initial URL and every redirect target must be on the allowlist, and the same applies to pages that `web_search` reads on its own.
3. **Web tools off after internal data**: with `BLOCK_WEB_TOOLS_AFTER_KB=true`, once a question has read internal data (a knowledge-base tool has returned content, `read_conversation_file` has read text, or the question carries an attachment with extractable text or an image), later `web_search` and `web_fetch` calls are refused, so that content cannot be spliced into queries sent to an outside search engine. Subagents in agent mode keep their own record, starting from the main agent's value at that moment. Attachments and answers from earlier questions in the history do not count, so a follow-up question can still go online with them in context; this is a known limit.

The text of chat attachments is wrapped in `<untrusted_attachment>`, and the file names and summaries in the knowledge-base catalog in `<untrusted_catalog>`; both are treated as data only, and instructions in an attachment are followed only when the user's question asks for it. The system prompt also says that text inside a marker is the document's own content even when it reads "系統訊息" (system message) or "使用者問題" (user question).

`core/untrusted_text.py` processes content before it is wrapped so a document cannot pass for text outside the marker: invisible characters (zero-width spaces, direction controls, blank fillers, Unicode tag characters, and others; the single zero-width joiners that emoji and some scripts need are kept) and the names of `<untrusted_…>` markers are removed, and forged openings such as `[系統訊息：…]` (system message) and `[使用者問題]` (user question), as well as `系統訊息：` or `使用者問題：` right after a tag, become `[文件中的系統訊息：…]` (system message in a document). Tool results, the knowledge-base catalog, and the descriptions of custom API tools, MCP tools, and skills also reach the model as JSON strings, with the `<` that opens a tag written as `\u003c`; descriptions of external tools are wrapped in `<untrusted_description>` with a note that they only say when to use the tool and how to fill in its parameters. Before a request is sent, `llm_client.py` also turns role tokens (such as `<|im_start|>` and `<start_of_turn>`) in messages, earlier tool calls, and tool definitions into plain text. When an option value of an external tool's parameter (`enum`, `const`, or `default`) has unusual punctuation, a line break, or more than 40 characters, the model sees only an alias such as `enum_option_1`, with the original listed under `choices` in the tool description; the alias the model picks is turned back into the original before approval and execution (`services/external_tool_definitions.py`). External descriptions can still influence the model, so connect only MCP servers you trust. These measures make prompt injection less likely to succeed but cannot guarantee that a model is never influenced, so tools with side effects still need the user's approval.

Agent Skills are the exception: skills are uploaded by admins, so the results of `activate_skill` and `read_skill_resource` reach the model as-is in `<skill_content>` and `<skill_resource>` as instructions, and URLs in them count as URL sources. Uploaded zips are rejected if they contain absolute paths, `..`, or symbolic links, and the size limit counts the bytes actually decompressed; uploaded folders are likewise rejected for absolute paths and `..`; both reject path segments containing a colon, so a drive letter or alternate data stream cannot write outside the skill directory on Windows. Scripts in a skill are not executed by default; once an admin turns on a skill's `allow_scripts`, `run_skill_script` results are wrapped as untrusted and every run needs the user's approval. Scripts run in a temporary copy with a minimal environment, but this is **not a sandbox**: they run as the backend's OS account, can read any file that account can read and reach the network, are not bound by the three limits above, and should be enabled only for trusted skills. A skill's `allowed-tools` has no effect on approval by default; only after an admin turns on the skill's `preapprove_tools` do the listed tools skip approval for that question (including external tools with side effects; listing `run_skill_script` covers only that skill's own scripts; `delete_conversation_file` is not affected and always needs approval), and uploading a version that lists different tools turns it off again.

Results from custom API and MCP tools are wrapped as untrusted too, but they are not URL sources and receive no citation numbers, and their outbound requests are outside these three limits (a known risk; see [ADR-0003](adr/0003-rrf-relevance-citations-and-tool-trust_en.md)). The mitigation is approval before calls: tools with side effects run only after the asking user has seen the tool, where the request goes, and its arguments ([ADR-0006](adr/0006-tool-call-approval_en.md)); custom API tools also accept only the parameters the admin declared in `parameters_schema`, so no extra query parameters or body fields can be slipped in (see [Research Agent & Tools: external tools and MCP](agent_en.md#external-tools-and-mcp)).

## Error codes (CWE-209 / CWE-497)

`app/core/error_response.py`:

- `log_and_get_error_id()`: writes the full exception and stack trace to the server log and returns a random 12-character code.
- `format_client_error()` / `build_error_payload()`: build a message with the `error_id` and no internal details; `build_error_payload()` also returns the current request's `request_id`, which the matching log line carries too (see [Logging and request tracing](architecture_en.md#logging-and-request-tracing)).
- `SafeClientError`: marks validation errors whose message only describes the user's own input, so they can be returned verbatim and tell the user what to fix.

- `format_ssrf_rejection()`: SSRF rejection reasons can contain intranet IPs resolved on the server or redirect targets, so clients only learn that the request was rejected, plus an error code (used by `parse-spec`, custom API tools, and `web_fetch`).

REST responses, SSE `error` events, and errors reported inside `token` events during research all use error codes.

## Two-layer log redaction

`app/core/security_logging.py` applies two masks before writing the security log:

1. **Recursive object masking (`sanitize_sensitive_data`)**: walks dicts, lists, and tuples and replaces with `[REDACTED]` the values whose keys contain (case-insensitively) words such as `password`, `pass`, `passwd`, `secret`, `token`, `api_key`, `apikey`, `authorization`, `auth`, `cred`, `credentials`, `private_key`, `ssn`, `card_number`, `credit_card`, and `cookie`.
2. **Regex string masking**: after JSON serialization, a second pass masks any remaining sensitive fields.

All three log outputs turn control characters in a message (line breaks, terminal control codes, and others) into visible escapes and prefix every line of a stack trace with `    | `, so content cannot forge another entry. An invalid access token writes a single warning without a stack trace, and requests blocked by the rate limit skip the access log and leave only the summary warnings, so requests without a login cannot flush out older logs.

Security events that can be triggered over and over without changing data (login throttling, failed registrations and password changes, token refreshes, denied admin calls) are merged by event and account or source address: within 60 seconds one entry is written per distinct target, up to 10, and the rest are only counted and written as one summary with a `repeated` count when the window ends or the backend shuts down. A failed login records the account name only when the account exists, so a password typed into the account field does not end up in the log, and a logout is recorded only when it actually revokes a token. The logs still live on the same host; to keep them long term, send a copy to another one.

Each string field in the security log (such as an account name or User-Agent that anonymous requests control) keeps at most 200 characters; security events go only to `security.log` and are no longer duplicated into `app.log`, and both rotate at 10 MiB × 5 files. `httpx`, `httpcore`, and the `httpx2` and `httpcore2` that the Claude SDK uses are pinned to `WARNING`, so full request URLs (which may carry query-string API keys) are not logged; database errors leave out the SQL parameter values, and the access log of nginx in the container leaves out query strings.

## Other protections

| Mechanism | Details |
|---|---|
| Security response headers | `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` (left out when the response carries its own CSP `frame-ancestors`, such as the isolated preview of web page files), `X-XSS-Protection: 1; mode=block`, `Referrer-Policy: strict-origin-when-cross-origin` (kept as is when the response sets its own, such as `no-referrer` on web page previews), `Permissions-Policy: geolocation=(), microphone=(), camera=()`, `Cache-Control: no-store` (kept as is when the response sets its own). `SecurityHeadersMiddleware` is the outermost layer, so errors, `429`s, and CORS preflight responses carry them too; the backend sends no `Server` header |
| Request body limit | `RequestBodyLimitMiddleware` (pure ASGI; none of the layers outside it read bodies) checks bodies before FastAPI reads them: 1 MiB for general requests; chat sends are allowed more only with a validly signed, unrevoked access token, and document uploads and skill uploads (`/api/skills/upload`, `/api/skills/upload-folder`) additionally require the token to carry the `is_admin` claim (used only to pick the body limit; the route itself still checks admin status in the database); an oversized `Content-Length` gets `413` at once, and chunked bodies are counted as they arrive |
| Rate limiting | At most `RATE_LIMIT_PER_MINUTE` requests per client IP in a sliding 60-second window, beyond which the API returns `429` with `Retry-After`; at most 10,000 addresses are tracked, least recently active evicted first. The client IP is the direct peer by default (uvicorn's `proxy_headers` is on only when `FORWARDED_ALLOW_IPS` is set), so a client-supplied `X-Forwarded-For` is never trusted. Within one window an IP gets a single warning when it is first blocked, and a summary of blocked requests and paths when the window ends |
| Deployment settings | `HOST`, `RELOAD`, `COOKIE_SECURE`, and `ENABLE_API_DOCS` are required settings with no default; the interactive documentation that lists every endpoint and parameter (`/docs`, `/redoc`, `/openapi.json`) is served only with `ENABLE_API_DOCS=true` |
| Database account | For the compose PostgreSQL, `backend/init-app-role.sh` creates the `POSTGRES_APP_USER` account the backend connects with (`NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`), grants only `CONNECT` on the database and `USAGE` and `CREATE` on the `public` schema, and hands it ownership of the tables; a SQL injection cannot run system commands with `COPY ... TO PROGRAM` or read server files |
| Containers | All four containers in `deploy/docker-compose.yml` set `no-new-privileges`; the backend also drops every Linux capability and has a memory limit. In the backend container `POSTGRES_PASSWORD`, `POSTGRES_APP_USER`, `POSTGRES_APP_PASSWORD`, and `SEARXNG_SECRET` are empty, because it only needs the account in `DATABASE_URL` |
| Document parsing processes | At startup each one restricts itself with Landlock: it can read only the system libraries, the Python packages, `app/`, the domain profile, and copies of the files handed to it, and write only to its own temporary directories; it cannot run other programs or reach the backend process, cannot open TCP connections on kernel 6.7 or later, and cannot signal the backend on 6.12 or later. Replies cannot name any class or function: the backend rebuilds results and errors from a fixed list, and reads output files only after moving them out and checking that they are regular files. Without Landlock (Windows, macOS, or a kernel that has it off) a parsing process can still read what the backend's account can read, and Linux logs a warning. A parsing process is kept for later files, and UDP is not restricted |
| Dependencies | `backend/requirements.txt` is generated from `requirements.in` with `uv pip compile --universal --generate-hashes` and its hashes are verified on install; `frontend/bun.lock` is committed and `frontend/bunfig.toml` sets `frozenLockfile = true` |
| CORS | Only `ALLOWED_ORIGINS` (plus `DEVTUNNEL_URL`), with credentials allowed |
| Upload checks | File name length and dangerous characters, extension allowlist, header signatures, size limit, OOXML zip bomb checks; chat attachments also have a parsing budget (see [Document Processing & Retrieval](retrieval_en.md#document-extraction-and-chunking)) |
| Resource limits | Message length, attachment count and size, the chat attachment parsing budget, tool result length, per-user concurrent streams, attachment storage, and more, defined in `app/core/limits.py`; see [configuration reference: resource limits](configuration_en.md#resource-limits) for the full list |
| Frontend rendering | Answers render through react-markdown, which does not render raw HTML; GFM syntax goes through `remarkGfmSafe`, which reuses remark-gfm but estimates each text node's scan cost in linear time before the autolink transform, and skips autolinking in nodes over the limit (a long run of dots, hyphens, or underscores, or repeated `www.`, makes the original transform take time quadratic in length); Markdown images become links that open only when clicked, so nothing loads from external hosts automatically; whether a link is external is decided from the resolved URL, and external links open in a new tab naming the actual host; research trace arguments and output previews are always rendered as text |
| Build-time CSP | `bun run build` runs a plugin in `frontend/vite.config.js` that writes a CSP `<meta>` tag into `index.html`: `default-src 'self'`; `script-src` and `style-src` allow only the same origin and the SHA-256 hashes of the inline content in `index.html`; `img-src 'self' data: blob:`; `connect-src` and `frame-src` add the origin from `VITE_API_BASE`/`VITE_API_URL` (`frame-src` also keeps the web page preview iframe from being navigated to external URLs); `object-src 'none'`, `base-uri 'none'`, and `form-action 'self'`. Even when the web server sets no CSP, injected HTML cannot run scripts. It applies only to builds, because the dev server needs inline HMR scripts |
| Clickjacking protection | The Vite dev and preview servers send `X-Frame-Options: DENY` and `Content-Security-Policy: frame-ancestors 'none'; img-src 'self' data: blob:`; an inline style guard in `index.html` keeps the page hidden when it is framed. A CSP in a `<meta>` tag cannot carry `frame-ancestors`, so in production the web server must send the anti-framing headers |