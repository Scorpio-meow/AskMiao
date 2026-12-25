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

- **Authentication**: JWT access tokens signed with RSA keys, with the account's status and permissions read from the database on every request.
- **Sign-in and registration**: failed logins and registrations are limited.
- **Outbound requests**: URLs that come from user input are checked before connecting; for what this covers and the exceptions, see [SSRF protection](#ssrf-protection).
- **Tool credentials and parameters**: credentials are encrypted at rest, and custom API tools accept only declared parameters.
- **Resource limits**: requests, attachments, tool results, and each user's usage are capped.
- **Error codes**: unexpected exceptions reach clients only as a random error code.
- **Log redaction**: in the security log, values whose keys name sensitive data such as passwords and tokens become `[REDACTED]`.
- **Dependencies**: the backend and the frontend both pin every package version.
- **Deployment**: `HOST`, `RELOAD`, `COOKIE_SECURE`, and `ENABLE_API_DOCS` must be set explicitly.
- **More**: security response headers, per-IP rate limiting, a CORS allowlist, upload checks, and clickjacking protection.

## Threat coverage

| Threat | Protection | Where | Details |
|---|---|---|---|
| Prompt injection in documents or web pages | Untrusted content is processed and wrapped in markers, and `web_fetch` is limited in which URLs it may read; this only lowers the chance of success | `rag/research_session.py`, `core/untrusted_text.py` | [URL provenance, Before wrapping](#tool-output-trust-boundary-and-web-restrictions) |
| A web page file in a conversation sending its content out | Previews sit in an isolated iframe and do not run scripts by default | `api/chat.py`, `services/file_preview.py` | [Web page previews](#other-protections) |
| A model endpoint entered by a user exhausting the backend | Replies on non-admin users' personal connections, connections per user, and simultaneous tests are capped | `core/personal_llm_transport.py`, `api/llm_connections.py` | [LLM API connections](#ssrf-protection) |
| Forging or flushing out logs | Control characters are escaped, repeated events are only summarized, and admin operations go to a log file of their own | `core/security_logging.py`, `core/security.py` | [Two-layer log redaction](#two-layer-log-redaction) |
| SSRF and DNS rebinding | URLs and DNS results are validated on every hop, and connections are pinned to the approved IP | `core/ssrf_protection.py` | [Connections and redirects](#ssrf-protection) |
| The agent changing external systems on its own | Tools with side effects need the asking user's approval by default | `rag/tool_approval.py`, `rag/agent.py` | [Custom API and MCP tools](#tool-output-trust-boundary-and-web-restrictions) |
| Abuse of tool configuration | Only admins manage tools, and `stdio` subprocesses never inherit backend secrets | `api/api_tools.py`, `api/mcp.py`, `services/mcp_service.py` | [Custom API and MCP tools](#tool-output-trust-boundary-and-web-restrictions) |
| The model slipping in parameters a tool does not offer | Custom API tools accept only declared parameters | `api/api_tools.py` | [Custom API and MCP tools](#tool-output-trust-boundary-and-web-restrictions) |
| Tool credentials leaking with a database or backup | Credentials are encrypted at rest, and the admin API returns only a mask | `core/tool_secrets.py` | [Tool credentials](#tool-output-trust-boundary-and-web-restrictions) |
| Tool credentials going to another host | Credentials go only to the place they were set up for | `api/api_tools.py`, `services/arazzo.py`, `services/mcp_oauth.py` | [Tool credentials](#tool-output-trust-boundary-and-web-restrictions) |
| Tokens outliving a disabled account | The account's status is read on every request, and answers being generated are re-checked regularly | `core/jwt_auth.py`, `api/chat.py` | [Account binding, Authorization](#authentication-and-authorization) |
| A stolen token renewing indefinitely | Refresh tokens are single-use, and a password change invalidates every token issued before it | `core/jwt_auth.py`, `core/token_revocation.py`, `crud/crud_user.py` | [Refresh token, Password change](#authentication-and-authorization) |
| Password guessing | Failures are counted per account and source address, and logins pause once a threshold is reached | `core/login_throttle.py` | [Login throttling](#authentication-and-authorization) |
| Anyone registering and using the knowledge base and tools | Self-registration can be turned off or made to require a verified email address | `api/auth.py`, `core/email_links.py`, `services/mailer.py`, `backend/scripts/create_user.py` | [Registration, Email verification](#authentication-and-authorization) |
| Resource exhaustion | Requests, attachments, tool results, and streams are capped, and documents are parsed in separate processes | `core/limits.py`, `core/body_limit.py`, `services/parse_sandbox.py` | [Request body limit, Resource limits](#other-protections) |
| A malicious file taking over a parsing library | A parsing process never receives the backend's secrets and is not shared between users; limits on files and the network depend on the operating system and kernel | `services/parse_sandbox.py`, `core/landlock.py`, `core/seccomp.py` | [Document parsing processes](#other-protections) |
| Leaking internals | Clients only get error codes, and the security log masks sensitive fields | `core/error_response.py`, `core/security_logging.py` | [Error codes](#error-codes-cwe-209--cwe-497), [Two-layer log redaction](#two-layer-log-redaction) |
| SQL injection escalating to system commands | The compose PostgreSQL is accessed as a non-superuser | `backend/init-app-role.sh` | [Database account](#other-protections) |
| Injected HTML running scripts | The CSP of builds allows only same-origin scripts and those with known hashes | `frontend/vite.config.js` | [Build-time CSP](#other-protections) |
| Installing tampered or unreviewed package versions | The backend and the frontend both install pinned versions, and the backend also verifies hashes | `backend/requirements.in`, `frontend/bun.lock` | [Dependencies](#other-protections) |

## Authentication and authorization

```mermaid
sequenceDiagram
    autonumber
    actor User as User (frontend)
    participant API as FastAPI
    participant BL as Revocation list (database)
    participant DB as Database

    User->>API: POST /api/auth/login (username or email, password)
    API->>API: Login throttling: return 429 at once while the account or source address is paused
    API->>DB: Look up the account and verify the password with Argon2 (failures are counted)
    API-->>User: Access token (JSON) + refresh token (HttpOnly cookie)
    User->>API: Call the API (Authorization: Bearer)
    API->>API: Verify the RS256 signature, expiry, and token type
    API->>BL: Check whether the token or its session is revoked
    API->>DB: Load the account by sub: exists, active, iat and epoch of the token match tokens_valid_after
    API-->>User: Response (identity and permissions from the database)
    Note over User,API: With less than 5 minutes left or on a 401, the frontend calls /api/auth/refresh
    User->>API: POST /api/auth/refresh (cookie)
    API->>BL: Check the revocation list: a token exchanged more than 30 seconds ago revokes the whole session and gets 401
    API->>DB: Likewise confirm by sub that the account exists, is active, and the token matches tokens_valid_after
    API->>BL: Revoke the used refresh token
    API-->>User: New access token + reset cookie
    User->>API: POST /api/auth/logout (signature only, so an expired access token works)
    API->>BL: Revoke both tokens and their session, which also ends the tokens exchanged earlier in the same sign-in
    API-->>User: Delete the cookie
```

| Aspect | Design |
|---|---|
| Signing | RSA-2048 RS256 only; the key pair lives in `backend/keys/` and is generated on first start. If the keys cannot be loaded or generated, the backend refuses to start in every environment; there is no shared-secret fallback |
| Access token | Valid for `ACCESS_TOKEN_EXPIRE_MINUTES` minutes; carries `sub`, `sid` (the session's id, the same for every token exchanged within one sign-in), `epoch` (the account's `tokens_valid_after` when the token was issued), `username`, `email`, `role`, `is_admin`, `iat`, and `type: access` |
| Account binding | On every request `resolve_token_user()` loads the account by `sub`; `username`, `role`, and `is_admin` come from the database, not the token |
| Refresh token | Valid for `REFRESH_TOKEN_EXPIRE_DAYS` days, stored in an HttpOnly cookie, and single-use; carries only `sub`, `sid`, `epoch`, `iat`, and `type: refresh` |
| Passwords | Argon2 hashes; 8 to 256 characters of any kind, but not a common password |
| Password change | `POST /api/auth/change-password` stops every token the account was issued before from working: on other devices, possibly leaked, and the current one |
| Login throttling | Once a failure threshold is reached, logins pause for `LOGIN_LOCKOUT_SECONDS` seconds, during which passwords are not checked and the API returns `429` with `Retry-After` (logged as `LOGIN_THROTTLED`) |
| Registration | With `ALLOW_REGISTRATION=false`, `POST /api/auth/register` returns `403` and writes a security log entry (`REGISTER_REJECTED`) |
| Email change | `PUT /api/auth/me` needs the current password whether or not email is turned on; a wrong one shares the failure counts of logins and is written to the security log (`EMAIL_CHANGE_FAILED`). A change is logged as `USER_EMAIL_UPDATED`, and tokens already issued are not affected |
| Email verification | Optional, on with `EMAIL_ENABLED=true` (`core/email_links.py`, `services/mailer.py`); registrations and email changes are completed only by opening the link in a letter |
| Links in letters | Valid for 60 minutes; signed with the key of the login tokens (RS256), but a link cannot be used as a login token and a login token cannot be used as a link |
| Email limits and logs | Requests, attempts to complete a registration, and letters received all have hourly limits; the logs contain neither the address nor the link |
| Authorization | Admin endpoints check the account's `is_admin` in the database, so changes apply on the next request |
| Revocation | The revocation list is the database's `revoked_tokens` table; it survives restarts and every process shares it |

**Account binding**: any of these gets `401`.

- The account is missing or deactivated.
- `iat` is earlier than the account's `tokens_valid_after`. That time equals `created_at` when the account is created, so a deleted account's reused id gets no old tokens, and moves to the current time on a password change. `iat` keeps microseconds, so a token issued earlier within the same second is rejected too.
- The token's `epoch` differs from the account's current `tokens_valid_after`. A sign-in or token exchange that runs at the same time as a password reset therefore yields no usable token.

**Refresh token**

- The cookie's path is `/api/auth`; `Secure` follows the required `COOKIE_SECURE` and is not derived from `ENVIRONMENT`; `SameSite` is `lax` by default.
- An exchange creates the new tokens first, then revokes the old token and resets the cookie. An unexpected error returns `503`; the frontend signs out only on a `401`.
- Using an exchanged token again gets `401`. Within 30 seconds of the exchange (`REFRESH_REUSE_GRACE_SECONDS`), it is taken for tabs of the same browser renewing at the same time, and the session goes on; after 30 seconds, the whole session ends, including the access tokens of that sign-in.
- `REFRESH_TOKEN_REUSED` in the security log records with `session_ended` whether the session ended.

**Passwords**

- The rules on length and common passwords apply to registration, password changes, and admin password resets; leading and trailing spaces do not count toward the minimum.
- Common passwords are the entries of 8 or more characters in the UK NCSC list of the 100,000 most used passwords, compared case-insensitively; the list is `core/common_passwords.txt`.
- Legacy bcrypt hashes still verify and are re-hashed with Argon2 on sign-in. As long as any active account still has a bcrypt hash, every failed login runs one Argon2 and one bcrypt verification, so response times stay the same.
- Hashing and verification run in worker threads, at most 4 at once.

**Password change**

- It moves `users.tokens_valid_after` to the current time and clears the refresh token cookie. The frontend then clears the sign-in state, and every tab of the same browser returns to the login page.
- A wrong current password shares the failure counts of logins and returns `429` during a pause.
- If the password was changed elsewhere in the meantime, the request returns `401` and changes nothing.

**Login throttling** (`app/core/login_throttle.py`): three counts are kept within `LOGIN_FAILURE_WINDOW_SECONDS` seconds.

- **One source address for one account**: after `LOGIN_MAX_FAILURES_PER_ACCOUNT` failures, that address pauses for that account, while other addresses go on.
- **One account over all addresses**: at 5 times the number above (`LOGIN_ACCOUNT_TOTAL_MULTIPLIER`), every address pauses for that account.
- **One source address**: after `LOGIN_MAX_FAILURES_PER_ADDRESS` failures, all logins from that address pause.

How failures are counted:

- **What counts as one account**: an existing account is counted by its account id, so its username and email share one count; any other name is counted by the text entered, and a different case or extra whitespace counts separately.
- **Unknown or deactivated accounts**: they are counted too and verify the password against a dummy hash, so they get the same response, in the same time, as existing ones.
- **Bursts of concurrent requests**: the pause is checked again after a password-hashing slot is acquired, and a failure is recorded before the slot is released, so once paused, at most the 4 already being verified complete.
- **A successful login**: it clears only that address's record for that account.
- **Caps**: the counts live in process memory. Records of an address and an account (existing and unknown accounts separately), unknown accounts, and source addresses are each capped at 10,000. When one is full, only expired records are removed, counts and pauses still in effect stay, and new entries are not recorded. The totals of existing accounts have no such cap.

**Registration**

- `GET /api/auth/registration` (no login needed) returns `{"enabled": bool, "email_verification": bool}`, which the frontend uses to show or hide the sign-up link.
- When registration is open, each source address gets at most 100 attempts an hour (passwords that break the rules are not counted), and each account at most 20 email changes an hour. Beyond that the API returns `429` with `Retry-After`.
- Usernames and email addresses must be unique regardless of case, while signing in still needs the original case.
- `backend/scripts/create_user.py` creates accounts, including the first admin, under the same rules as registration; `--admin` creates an admin, and the password is read interactively.
- Admins can also create accounts from the admin dashboard with `POST /api/admin/users` (security log `ADMIN_USER_CREATED`).

**Email verification**

- To register, a person first asks for a verification letter, and only the link in it can create the account, which shows that they receive mail at the address.
- A changed address takes effect only when the link sent to the new address is opened while signed in to the account that asked for it; the previous address is then notified.
- The response to a request is the same whether or not the address has an account; that is looked up only when the letter is sent in the background, and the letter tells the recipient.
- Accounts created by an admin and addresses entered by an admin do not count as verified.

**Links in letters**

- The `aud` is `askmiao-email`, and the link states its purpose.
- Once the address has an account, a registration link cannot create another one. A link that confirms a change stops working when the password, the email address, or its verification changes after the request. All links stop working when email is turned off.
- The token is in the URL fragment, which browsers do not send to the server, so it does not appear in access logs; the page removes it from the address as soon as it has read it.
- Links are built only from `PUBLIC_URL`, never from request headers.

**Email limits and logs**

- Each source address gets at most 100 requests for verification letters and 100 attempts to complete a registration an hour.
- One email address gets at most 20 attempts to complete a registration and 5 letters of the same kind an hour.
- One account can ask for at most 20 changes an hour. Letters about a requested change, sent to the new address, show at most 20 characters of the username and say that the applicant chose the name.
- `starttls` and `tls` verify the mail server's certificate; a password cannot be set for an unencrypted connection.
- Requests are written to the security log (`REGISTER_EMAIL_REQUESTED`, `USER_EMAIL_CHANGE_REQUESTED`); neither the security log nor the record of a failed letter contains the address or the link.

**Authorization**

- An answer being generated is re-checked every 3 seconds. It stops once the account is disabled, deleted, or changes its password, or its access to the API connection or model is withdrawn.
- `GET /api/admin/users` and `PUT /api/admin/users/{user_id}` return only `UserProfile` fields, never the password hash.
- Changes to an account's role or status and account deletions are written to the security log (`ADMIN_USER_UPDATED`, `ADMIN_USER_DELETED`).
- Admins reset another account's password with `PUT /api/admin/users/{user_id}/password`, which likewise moves `tokens_valid_after` to the current time and is written to the security log (`ADMIN_PASSWORD_RESET`). Their own still has to be changed from the profile page.

**Revocation**

- The list holds the SHA-256 hash of a token or of a session id (not the token itself), the time it was revoked (`revoked_at`), and its expiry. Entries are kept until they expire, and expired ones are deleted whenever a new one is written.
- Verifying a token checks both the token itself and its session.
- Logout revokes the access token and the refresh token in the cookie and ends the session they belong to, so tokens exchanged earlier in the same sign-in stop working too; sign-ins on other devices are not affected.
- Logout verifies only the access token's signature, so it still revokes the refresh token and clears the cookie after the access token expires. The `Authorization` header is still required, so a cross-site form cannot trigger a logout.

**Known limitations**: the login failure counts are cleared on restart and are not shared across processes; a username and an email address share one failure count, so the pauses can reveal that both belong to the same account. See [API reference: known limitations](api_en.md#known-limitations).

For email:

- With `EMAIL_ENABLED=false`, nothing checks that an address belongs to the person who entered it. With it on, verification only shows that mail was received at that time, not who the person is; accounts from before it was turned on stay unverified and keep working.
- Completing a registration shows whether a username is taken; only the limits on attempts apply.
- One source address can have registration letters sent to at most 100 different addresses an hour; aliases such as `user+tag@example.com` count as different addresses.
- The letter counts and the letters waiting to be sent are in process memory: a restart resets the counts and loses the letters. At most 10,000 recipients are tracked at once; while there is no room, new recipients get no letters.
- The link that confirms a change is signed but not encrypted, and contains the previous and the new address. If the new address was mistyped, the person who receives the letter can see these and the username.
- With `SMTP_SECURITY=none`, letters and their links travel to the mail server in clear text.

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

**Connections and redirects**

- **`SSRFSafeTransport`**: used by the httpx clients of custom API tools and the MCP HTTP transport. It re-validates before the first request and every redirect and pins the connection to the IP approved during validation, so DNS is not resolved again at connect time, where DNS rebinding could steer it into the intranet. The `Host` header, TLS SNI, and certificate checks keep the original hostname. Redirects are followed by hand with `send_following_redirects`, and redirect response bodies are never read.
- **`safe_fetch_text`**: used by `web_fetch` and spec URLs. It validates each redirect and pins the IP the same way, and also caps the download size and the number of redirects; one URL, redirects included, takes at most 60 seconds (`MAX_OUTBOUND_FETCH_SECONDS`).
- **Response content**: only gzip, deflate, or uncompressed responses are accepted, at most 64 KiB is decompressed at a time, and the size is counted while reading. Only common text encodings are used to decode the text; anything else is read as UTF-8.
- **Connections**: every request opens a new connection, so different hostnames never share a TLS connection; the `HTTP_PROXY` and `HTTPS_PROXY` environment variables are ignored.

**DNS lookups**: they run in three dedicated thread pools by source, none of which occupies the shared thread pool. A user who fills the first two pools with slow domains does not stall the checks for tools and spec imports.

| Pool | Used for | Threads |
|---|---|---|
| `DnsPool.USER_URL` | User-supplied URLs: `web_fetch` and the pages a search reads on its own | 32 |
| `DnsPool.PERSONAL_LLM` | Non-admin users' personal LLM API connection endpoints | 32 |
| `DnsPool.CONFIGURED_ENDPOINT` | Admin-configured endpoints: custom API tools, MCP HTTP servers, the OAuth endpoints of both, and OpenAPI spec URLs | 4 |

- A lookup times out after 5 seconds and is treated as unresolvable.
- The first two pools are counted separately: each user has at most 4 lookups at once in each of them (`MAX_DNS_LOOKUPS_PER_USER`), and the wait for a slot counts toward the 5 seconds.

`backend/tests/test_ssrf_protection.py` covers the behavior above.

**LLM API connections**: whether a connection is checked depends on its owner.

- **Non-admin users' personal connections**: the API address is validated against the rules above when the connection is created or updated. The requests actually sent (chat, connection tests, model list lookups) also go through `SSRFSafeTransport` (`SSRFSafeHttpx2Transport` for the Claude SDK client), which re-validates before every request and pins the connection to the validated IP, so it cannot reach intranet addresses.
- **Replies on those connections**: total size, size per record, and total time are capped, only the first 4 KiB of an error reply is read, and compressed replies are refused (`core/personal_llm_transport.py`; values in [resource limits](configuration_en.md#resource-limits)).
- **Shared connections, admins' personal connections, and system models**: configured by admins and not checked (`public_only=False`), so they may point at model servers on the intranet.
- **Counts**: each user can have at most 20 personal connections and run at most 2 connection tests and model list lookups at once, each taking no longer than `LLM_TIMEOUT` in total.

> [!NOTE]
> When you change the check order or the block lists, update the SSRF demo on the intro site (`site/`) too: `site/index.html` and `site/main.js`.

## Tool-output trust boundary and web restrictions

Tool results (knowledge-base chunks, web pages, external API responses) may carry prompt injection. The agent wraps them in an `<untrusted_tool_result>` marker whose id changes per question; the system prompt treats them as data only and forbids splicing conversation or knowledge-base content into URLs or search queries. Code enforces three more limits:

1. **URL provenance**: `web_fetch` may only read URLs that appeared as a whole URL in the user's messages or in the data fields of this question's built-in tool results. Both sides are normalized to httpx's form and compared exactly, and the matched URL is what gets fetched.
   - **Not limited and not asked about**: URLs the user typed in this question, in earlier messages of the history, or in an `ask_user` answer, URLs listed in search results, and links attached to knowledge-base records (record fields that are one whole URL). When the user picks one of the model's own `ask_user` options, a URL in that option does not count as one the user supplied.
   - **Limited**: URLs that appear only in the content of documents, web pages, skills, or attachments can be read at most 20 times per question in total, subagents and repeated reads included.
   - **Needs approval**: once the question has read internal data (defined as in item 3, plus attachments in earlier messages), the asking user has to approve each read of a URL that appears only in content, on a card that shows the site's host and the full URL. This keeps hostile content that lists many URLs from having the model carry internal data out through which one it picks.
   - **What an approval covers**: 「這次提問都允許」 ("allow for this question") covers only the same site; after a denial, the same site is not asked about again in the question. A skill cannot waive this approval, and subagents cannot read URLs that need it, so the main agent asks instead.
2. **Domain allowlist**: `WEB_FETCH_ALLOWED_DOMAINS` restricts the readable domains (subdomains included); only an explicit `*` means unrestricted. The initial URL and every redirect target must be on the allowlist, and so must the pages that `web_search` reads on its own.
3. **Web tools off after internal data**: with `BLOCK_WEB_TOOLS_AFTER_KB=true`, once a question has read internal data, later `web_search` and `web_fetch` calls are refused, so that content cannot be spliced into queries sent to an outside search engine.
   - **Reading internal data** means any of these: a knowledge-base tool has returned content; a custom API tool, an MCP tool, or a skill script has returned a result; a conversation file has been edited, `list_conversation_files` has listed files, or `read_conversation_file` has read text; the question carries an attachment with extractable text or an image.
   - **Subagents**: in agent mode each keeps its own record, starting from the main agent's value at that moment, and it is merged back into the main agent when it finishes.
   - **Known limit (history)**: attachments and answers from earlier questions do not count, so a follow-up question can still go online with them in context (with attachments in the history, opening a URL found only in content still needs approval).
   - **Known limit (knowledge-base catalog)**: its file names and summaries reach the model with every question and do not count as internal data either.

**Attachments and the knowledge-base catalog**

- The text of chat attachments is wrapped in `<untrusted_attachment>`, and the file names and summaries in the knowledge-base catalog in `<untrusted_catalog>`; both are treated as data only. A document whose summary is being written gets the attachment wrapper too.
- Instructions in an attachment are followed only when the user's question asks for it.
- The system prompt also says that text inside a marker is the document's own content even when it reads "系統訊息" (system message) or "使用者問題" (user question).

**Before wrapping** (`core/untrusted_text.py`): content is processed so that a document cannot pass for text outside the marker.

- **Removed**: invisible characters (zero-width spaces, direction controls, blank fillers, Unicode tag characters, and others) and the names of `<untrusted_…>` markers. The single zero-width joiners that emoji and some scripts need are kept.
- **Rewritten**: forged openings such as `[系統訊息：…]` (system message) and `[使用者問題]` (user question), as well as `系統訊息：` or `使用者問題：` right after a tag, become `[文件中的系統訊息：…]` (system message in a document).
- **Turned into plain text**: the model control tokens `[INST]`, `[SYSTEM_PROMPT]`, `[AVAILABLE_TOOLS]`, `[TOOL_CALLS]`, `[TOOL_RESULTS]`, `[TOOL_CONTENT]`, and `[THINK]`; in attachments and in document content used for summaries, also `<s>`, `<think>`, `<tool_call>`, `<tool_response>`, and `<<SYS>>`.
- **Restored**: when the model writes such text into a conversation file, the original characters come back (see [Research Agent & Tools](agent_en.md#conversation-files) for the exceptions).

**What the model receives**

- Tool results, the knowledge-base catalog, and the descriptions of custom API tools, MCP tools, and skills also reach the model as JSON strings, with the `<` that opens a tag written as `\u003c`.
- Descriptions of external tools are wrapped in `<untrusted_description>` with a note that they only say when to use the tool and how to fill in its parameters.
- Before a request is sent, `llm_client.py` also turns role tokens (such as `<|im_start|>` and `<start_of_turn>`) in messages, earlier tool calls, and tool definitions into plain text.
- When an option value of an external tool's parameter (`enum`, `const`, or `default`) has unusual punctuation, a line break, or more than 40 characters, the model sees only an alias such as `enum_option_1`, with the original listed under `choices` in the tool description. The alias the model picks is turned back into the original before approval and execution (`services/external_tool_definitions.py`).

**Limits**: these measures make prompt injection less likely to succeed but cannot guarantee that a model is never influenced, so tools with side effects still need the user's approval. External descriptions can still influence the model; connect only MCP servers you trust.

**Agent Skills are the exception**: skills are uploaded by admins, so the results of `activate_skill` and `read_skill_resource` reach the model as-is in `<skill_content>` and `<skill_resource>` as instructions, and URLs in them count as URL sources.

- **Upload checks**: zips and uploaded folders are both rejected for absolute paths, `..`, and path segments containing a colon; the last keeps a drive letter or alternate data stream from writing outside the skill directory on Windows. Zips are also rejected for symbolic links, and their size limit counts the bytes actually decompressed.
- **Scripts**: not executed by default. They can run only after an admin turns on the skill's `allow_scripts`; `run_skill_script` results are then wrapped as untrusted, and every run needs the user's approval (it can be skipped as described under `allowed-tools` and "這次提問都允許" below). An update that changes the skill's bundled files turns `allow_scripts` off again.
- **Scripts are not sandboxed**: they run in a temporary copy with a minimal environment, but as the backend's OS account. They can read any file that account can read, reach the network, and are not bound by the three limits above; enable them only for trusted skills.
- **`allowed-tools`**: no effect on approval by default. Only after an admin turns on the skill's `preapprove_tools` do the listed tools skip approval for that question, including external tools with side effects. Listing `run_skill_script` covers only that skill's own scripts; `delete_conversation_file` and URLs found in content are not affected and still need approval.
- **Turning `preapprove_tools` off**: the skill's settings are read again before every skipped approval, so turning it off takes effect at once. It turns off by itself when an uploaded version lists different tools; when a listed API tool is created, is deleted, or has its method, URL, or workflow changed; or when rediscovery adds or changes a listed MCP tool.

**Custom API and MCP tools**

- **Tool configuration**: only admins manage tools. The subprocesses of `stdio` MCP servers never inherit backend secrets and run in an empty temporary directory.
- **Known risk**: their results are wrapped as untrusted too, but they are not URL sources and receive no citation numbers; their outbound requests are outside the three limits above (see [ADR-0003](adr/0003-rrf-relevance-citations-and-tool-trust_en.md)).
- **Approval before calls**: this is the mitigation. Tools with side effects run only after the asking user has seen the tool, where the request goes, and its arguments ([ADR-0006](adr/0006-tool-call-approval_en.md)).
- **"這次提問都允許" (allow for this question)**: the same tool does not ask again within that question. For skill scripts, MCP resources, and MCP prompts, this covers only the same item, for URLs found in content only the same site, and `delete_conversation_file` needs approval every time.
- **Security log**: the outcome of an approval is logged as `TOOL_APPROVAL_RESOLVED`, and an approval skipped through "這次提問都允許" or a skill as `TOOL_APPROVAL_SKIPPED`.
- **MCP rediscovery**: when it finds new or changed tools, resources, or prompts on a server whose approval was turned off, approval is turned back on.
- **Parameters**: custom API tools accept only the parameters the admin declared in `parameters_schema` and answer any other with `400`; query parameters fixed in the tool URL cannot be overridden (see [Research Agent & Tools: external tools and MCP](agent_en.md#external-tools-and-mcp)).

**Tool credentials**: encrypted at rest and sent only to the place they were set up for.

- **Storage**: custom API tools' headers and auth settings and MCP servers' environment variables and headers are encrypted with `TOOL_SECRETS_KEY` (Fernet), and the admin API returns only a mask.
- **Custom API tools**: when the scheme, host, or port changes, or an edit changes the OAuth2 token URL, the stored credentials are cleared and have to be entered again.
- **Spec imports**: the shared headers and authentication apply only to tools with the same origin as `global_base_url`, or, when that field is left out, only if all tools share one origin.
- **Arazzo workflows**: credentials go to one origin only (the host of the first step that needs authentication), and steps on other hosts carry none.
- **Remote MCP OAuth**: it can be authorized only when the `resource` in the metadata has the same origin as the server URL and the same path or a parent of it. A client entered by an admin is used only with the issuer the admin confirmed. Tokens are sent only while the server URL is the one they were granted for.

## Error codes (CWE-209 / CWE-497)

`app/core/error_response.py`:

- `log_and_get_error_id()`: writes the full exception and stack trace to the server log and returns a random 12-character code.
- `format_client_error()` / `build_error_payload()`: build a message with the `error_id` and no internal details; `build_error_payload()` also returns the current request's `request_id`, which the matching log line carries too (see [Logging and request tracing](architecture_en.md#logging-and-request-tracing)).
- `SafeClientError`: marks validation errors whose message only describes the user's own input, so they can be returned verbatim and tell the user what to fix.
- `invalid_request_response()`: the `422` for requests that fail field validation; each item carries only `type`, `loc`, and `msg`, never the received content, with at most 20 items.
- `format_ssrf_rejection()`: SSRF rejection reasons can contain intranet IPs resolved on the server or redirect targets, so clients only learn that the request was rejected, plus an error code (used by `parse-spec`, custom API tools, and `web_fetch`).

REST responses, SSE `error` events, and errors reported inside `token` events during research all use error codes.

## Two-layer log redaction

`app/core/security_logging.py` applies two masks before writing the security log:

1. **Recursive object masking (`sanitize_sensitive_data`)**: walks dicts, lists, and tuples and replaces with `[REDACTED]` the values whose keys contain (case-insensitively) words such as `password`, `pass`, `passwd`, `secret`, `token`, `api_key`, `apikey`, `authorization`, `auth`, `cred`, `credentials`, `private_key`, `ssn`, `card_number`, `credit_card`, and `cookie`.
2. **Regex string masking**: after JSON serialization, a second pass masks any remaining sensitive fields.

**Against forged or flushed-out logs** (all log outputs)

- Control characters in a message (line breaks, terminal control codes, and others) become visible escapes, and every line of a stack trace is prefixed with `    | `, so content cannot forge another entry.
- Each line of a stack trace keeps at most 2,000 characters, and a trace of more than 200 lines keeps only its beginning and end.
- An invalid access token writes a single warning without a stack trace, and requests blocked by the rate limit skip the access log and leave only the summary warnings, so requests without a login cannot flush out older logs.

**Repeated security events**: events that ordinary users can trigger over and over are merged. They are login throttling, sign-ins and sign-outs, failed registrations, requests for verification letters, password and email changes, token refreshes, creating, updating, and deleting personal API connections, tool approvals, and denied admin calls.

- They are merged by event and account or source address; tool approvals are also counted apart by tool and outcome, and the summary names both.
- Within 60 seconds one entry is written per distinct content, up to 10, and the rest are only counted. A progress entry (`ongoing`) is written at 10, 100, 1,000, and 10,000 repeats.
- Every 60 seconds a background task writes one summary with a `repeated` count for each window that has ended; the backend also writes them when it shuts down.

**Field contents**

- Each string field in the security log (such as an account name or User-Agent that anonymous requests control) keeps at most 200 characters.
- A failed login records the account name only when the account exists, so a password typed into the account field does not end up in the log; a logout is recorded only when it actually revokes a token.
- Database errors are logged with their code and summary only, without the SQL parameter values.
- `httpx`, `httpcore`, and the `httpx2` and `httpcore2` that the Claude SDK uses are pinned to `WARNING`, so full request URLs (which may carry query-string API keys) are not logged.
- The access log of nginx in the container leaves out query strings and keeps at most 512 characters of the path and 256 of the User-Agent.

**Files and retention**

- Admin operations (events starting with `ADMIN_`, except `ADMIN_ACCESS_DENIED`) go to `security-admin.log`, where other events cannot push them out, and other security events to `security.log`. Neither is duplicated into `app.log`. The three files each rotate at 10 MiB × 5 files.
- When a security event cannot be written to its file, it goes to the console and `app.log` instead, and `security_log` in `GET /health` changes from `ok` to `failing`.
- The logs still live on the same host; to keep them long term, send a copy to another one.

## Other protections

| Mechanism | Details |
|---|---|
| Security response headers | `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` (left out when the response carries its own CSP `frame-ancestors`, such as the isolated preview of web page files), `X-XSS-Protection: 1; mode=block`, `Referrer-Policy: strict-origin-when-cross-origin` (kept as is when the response sets its own, such as `no-referrer` on web page previews), `Permissions-Policy: geolocation=(), microphone=(), camera=()`, `Cache-Control: no-store` (kept as is when the response sets its own). Errors, `429`s, and CORS preflight responses carry them too (`SecurityHeadersMiddleware` is the outermost layer); the backend sends no `Server` header |
| Request body limit | `RequestBodyLimitMiddleware` checks bodies before FastAPI reads them: 1 MiB for general requests; chat sends and the three upload paths get a higher limit only after a sign-in check, see the details below the table |
| Rate limiting | At most `RATE_LIMIT_PER_MINUTE` requests per client IP in a sliding 60-second window, beyond which the API returns `429` with `Retry-After`; how the client IP is determined is described below the table |
| Deployment settings | `HOST`, `RELOAD`, `COOKIE_SECURE`, and `ENABLE_API_DOCS` are required settings with no default; the interactive documentation that lists every endpoint and parameter (`/docs`, `/redoc`, `/openapi.json`) is served only with `ENABLE_API_DOCS=true` |
| Database account | For the compose PostgreSQL, `backend/init-app-role.sh` creates the `POSTGRES_APP_USER` account the backend connects with (`NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`), grants only `CONNECT` on the database and `USAGE` and `CREATE` on the `public` schema, and hands it ownership of the tables; a SQL injection cannot run system commands with `COPY ... TO PROGRAM` or read server files |
| Containers | All four containers in `deploy/docker-compose.yml` set `no-new-privileges`; the backend also drops every Linux capability and has a memory limit. The backend only needs the account in `DATABASE_URL`, so `POSTGRES_PASSWORD`, `POSTGRES_APP_USER`, `POSTGRES_APP_PASSWORD`, and `SEARXNG_SECRET` are empty in its container. nginx caps bodies at 1 MiB on ordinary paths; only the four upload paths allow 120 MiB, and nginx passes those bodies straight to the backend's checks instead of collecting them first. Each container keeps at most 10 MB × 5 files of logs |
| Document parsing processes | Documents and OpenAPI specs are both parsed in separate processes with restricted access to files, the network, and other processes; without Landlock or outside Linux there are fewer restrictions, see the details below the table |
| Dependencies | `backend/requirements.txt` is generated from `requirements.in` with `uv pip compile --universal --generate-hashes` and its hashes are verified on install; `frontend/bun.lock` is committed and `frontend/bunfig.toml` sets `frozenLockfile = true` |
| CORS | Only `ALLOWED_ORIGINS` (plus `DEVTUNNEL_URL`), with credentials allowed |
| Upload checks | File name length, dangerous characters, path traversal, extension allowlist, header signatures, size limit, OOXML zip bomb checks; chat attachments also have a parsing budget (see [Document Processing & Retrieval](retrieval_en.md#document-extraction-and-chunking)) |
| Resource limits | Message length, attachment count and size, the chat attachment parsing budget, tool result length, per-user concurrent streams, per-user storage, and more, defined in `app/core/limits.py`; see [configuration reference: resource limits](configuration_en.md#resource-limits) for the values |
| Frontend rendering | Answers render through react-markdown, which does not render raw HTML; research trace arguments and output previews are rendered as text; see the details below the table |
| Web page previews | Web page files in a conversation sit in an isolated iframe that blocks external resources and early connections; scripts do not run by default, only after the user clicks "執行腳本" (run scripts). A preview link expires after 5 minutes and opens only in the browser that requested it and, over HTTPS or on localhost, only in an iframe |
| Build-time CSP | `bun run build` runs a plugin in `frontend/vite.config.js` that writes a CSP `<meta>` tag into `index.html`, so injected HTML cannot run scripts even when the web server sets no CSP. Its contents are listed below the table |
| Clickjacking protection | The Vite dev and preview servers send `X-Frame-Options: DENY` and `Content-Security-Policy: frame-ancestors 'none'; img-src 'self' data: blob:`; an inline style guard in `index.html` keeps the page hidden when it is framed. A CSP in a `<meta>` tag cannot carry `frame-ancestors`, so in production the web server must send the anti-framing headers |

**Request body limit**

- The paths with a higher limit are `/api/chat/send`, `/api/documents/upload`, `/api/skills/upload`, and `/api/skills/upload-folder`. The access token's account is looked up in the database first: without a valid sign-in the request gets `401`, and on the last three paths an account that is not an admin gets `403`.
- A `Content-Length` over the limit gets `413` at once; bodies are counted as they arrive and may not exceed the declared `Content-Length` either.
- On these four paths the body has to arrive within 60 seconds plus 1 second per 32 KiB, or the request gets `408`.
- The memory held by chat bodies counts until the response ends, at most 64 MiB per account and 512 MiB for the whole site; beyond that the request gets `429`.
- `multipart/form-data` accepts only UTF-8, and any other declared charset gets `400`.

**Rate limiting**

- The client IP is the direct peer by default, and a client-supplied `X-Forwarded-For` is not trusted; uvicorn's `proxy_headers` is on only when `FORWARDED_ALLOW_IPS` is set.
- With Docker Compose, nginx in the container overwrites that header with the address that actually connected, and trusts only `X-Forwarded-For` and `X-Forwarded-Proto` from the front proxy named in `FRONT_PROXY_IP`.
- At most 10,000 addresses are tracked, least recently active evicted first.
- Within one window an IP gets a single warning when it is first blocked, and a summary of blocked requests and paths when the window ends.

**Document parsing processes**

- **Limits**: a process is killed past a time or memory limit.
- **Secrets**: it never receives the database connection or the encryption key.
- **Files**: each process restricts itself with Landlock at startup. It can read only the system libraries, the Python packages, `app/`, the domain profile, and copies of the files handed to it, and write only to its own temporary directories.
- **Other processes**: Landlock also keeps it from running other programs and reaching the backend process, and from signalling the backend on kernel 6.12 or later.
- **Network**: a seccomp system call filter keeps it from opening any socket (TCP, UDP, DNS lookups, and Unix sockets) and from using `io_uring` instead. This does not depend on Landlock and covers Linux on x86-64 and ARM64.
- **What is not restricted**: without Landlock (Windows, macOS, or a kernel that has it off), a parsing process can still read what the backend's account can read; on Windows and macOS its network access is not restricted either. Linux logs a warning for each restriction that is missing.
- **Replies**: they cannot name any class or function. The backend rebuilds results and errors from a fixed list, and reads output files only after moving them out and checking that they are regular files.
- **Not shared between users**: a process that has handled a file is kept only for the same user's later files (at most 4 stay idle); another user gets a process that has not handled any file (one is prepared in the background), so a process taken over by a malicious file cannot reach other people's files. Work without a signed-in user, such as finishing indexes at startup, ends its process afterwards.

**Frontend rendering**

- **Autolinks**: GFM syntax goes through `remarkGfmSafe`, which reuses remark-gfm but first estimates each text node's scan cost in linear time and skips autolinking in nodes over the limit. A long run of dots, hyphens, or underscores, or repeated `www.`, makes the original transform take time quadratic in length.
- **Images**: Markdown images become links that open only when clicked, so nothing loads from external hosts automatically.
- **External links**: decided from the resolved URL and opened in a new tab; the actual host is shown beside a link whose text does not start with it.
- **Content that is costly to parse**: parsed in a Web Worker and shown as plain text when it takes more than 10 seconds, nests more than 200 levels, or produces too large a result.

**Build-time CSP**

- `default-src 'self'`; `script-src` and `style-src` allow only the same origin and the SHA-256 hashes of the inline content in `index.html`; `img-src 'self' data: blob:`; `object-src 'none'`, `base-uri 'none'`, and `form-action 'self'`.
- `connect-src` and `frame-src` add the origin from `VITE_API_BASE`/`VITE_API_URL`; `frame-src` also keeps the web page preview iframe from being navigated to external URLs.
- It applies only to builds, because the dev server needs inline HMR scripts.