# AskMiao API Reference

[繁體中文](api.md) | [English](api_en.md)

> REST and SSE streaming endpoints of the AskMiao **2026.12.2** backend, written against the actual routers in `backend/app/api/`. API messages are in Traditional Chinese; the English glosses are for reference only.
>
> With `ENABLE_API_DOCS=true` the backend also serves interactive docs at `http://localhost:8001/docs` (Swagger UI) and `http://localhost:8001/redoc`, and the OpenAPI document at `/openapi.json`. These three paths need no sign-in and list every endpoint and parameter, so keep `ENABLE_API_DOCS=false` (the template value) for public deployments; all three then return `404`.

## Contents

- [Endpoint documents](#endpoint-documents)
- [Conventions](#conventions)
- [Health checks](#health-checks)
- [Error handling](#error-handling)
- [Known limitations](#known-limitations)

## Endpoint documents

| Document | Path | Contents |
|---|---|---|
| [Authentication](api/auth_en.md) | `/api/auth` | Registration, sign-in, token refresh, profile, email verification and password change |
| [Chat and research](api/chat_en.md) | `/api/chat` | Sending messages and the SSE stream, model and tool lists, conversations, tool approval, agent-mode questions, conversation files, standing instructions |
| [API connections](api/llm-connections_en.md) | `/api/llm-connections` | Managing, testing and discovering models for personal API connections |
| [Knowledge-base documents](api/documents_en.md) | `/api/documents` | Upload, summaries, deletion, previews and index rebuilds |
| [Custom API tools](api/api-tools_en.md) | `/api/api-tools` | Parsing and importing OpenAPI and Arazzo specs, managing and testing tools |
| [MCP servers](api/mcp_en.md) | `/api/mcp` | Server management, tool discovery and testing, OAuth |
| [Agent Skills](api/skills_en.md) | `/api/skills` | Uploading skills, enabling them and setting who can use them |
| [Admin](api/admin_en.md) | `/api/admin` | Accounts, statistics, conversations and documents, index maintenance, shared connections, system models, organization instructions |

## Conventions

| Item | Description |
|---|---|
| Base URL | `http://localhost:8001` (set by `HOST` / `PORT`) |
| Authentication | Send `Authorization: Bearer <access_token>`; the refresh token lives in the HttpOnly cookie `refresh_token` (path `/api/auth`) and is sent by the browser automatically |
| Content types | `multipart/form-data` for uploads, `text/event-stream` for chat streaming, the file's own type for conversation file downloads, `application/json` for everything else |
| Timestamps | ISO 8601 in UTC without a timezone suffix (for example `2026-09-25T02:30:00`) |
| Rate limit | `RATE_LIMIT_PER_MINUTE` requests per client IP per 60 seconds (default 300); beyond that the API returns `429`. The client IP is the direct peer unless `FORWARDED_ALLOW_IPS` names a proxy whose `X-Forwarded-For` is trusted |
| Request body limit | 1 MiB for general requests; sending a message and the three upload endpoints allow more, see [Large request bodies](#large-request-bodies). Larger bodies get `413` `{"detail": "請求內容超過大小上限"}` |

### Permission levels

| Level | Requirement | Otherwise |
|---|---|---|
| Public | No token needed | — |
| Signed in | A valid, unrevoked access token whose session is still active and whose account still exists and is active, issued no earlier than the account's current `tokens_valid_after` | `401` |
| Admin | The account's `is_admin` is `true` in the database | `403` (`{"detail": "需要管理員權限"}`, "admin permission required") |

> [!NOTE]
> Every request loads the account named by the token's `sub` from the database, and `is_admin` and the role also come from the database:
>
> - Once an account is deleted or deactivated, its issued access tokens stop working immediately. Admin changes apply on the next request.
> - `tokens_valid_after` equals the creation time when the account is created, so an old token cannot map to a new account that reuses a deleted account's id. A password change sets it to the current time; see [Token model](api/auth_en.md#token-model).

### Large request bodies

`POST /api/chat/send`, `POST /api/documents/upload`, `POST /api/skills/upload`, and `POST /api/skills/upload-folder` accept bodies larger than 1 MiB; the limit of each path is in [configuration reference: resource limits](configuration_en.md#resource-limits). The backend first looks up the access token's account and its current permissions in the database and reads the body only when the check passes; otherwise it responds right away.

| Status | When |
|---|---|
| `400` | `表單只接受 UTF-8 編碼` ("forms must use UTF-8"): the `charset` of a `multipart/form-data` body is not utf-8 (applies to every path) |
| `401` | `需要有效的登入` ("a valid sign-in is required"): no access token, or an invalid one |
| `403` | `需要管理員權限`: the account is not currently an admin (the three upload endpoints) |
| `408` | `上傳時間過長，請檢查網路後再試` ("the upload took too long; check your network and try again"): the body did not arrive in time. The limit is 60 seconds plus 1 second per 32 KiB of `Content-Length`; without `Content-Length` it is calculated from the path's limit |
| `413` | `請求內容超過大小上限` ("the request body exceeds the size limit"): the body is over its limit, more data arrives than `Content-Length` states, or `Content-Length` is not a valid number (applies to every path) |
| `429` | `同時傳送的大型內容過多，請稍後再試` ("too much large content is being sent at once; try again later") with `Retry-After: 5`: the message bodies being processed are over the totals below (`POST /api/chat/send` only) |

The message bodies being processed may total at most 64 MiB per account and 512 MiB for the whole site, and are released when the response ends:

- The size is estimated as the byte count plus 128 bytes for each `,`, `[`, and `{`.
- Messages estimated at 1 MiB or less are exempt from the site-wide limit.
- A single message estimated at more than 64 MiB gets `413`.

### Endpoint overview

| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/auth/registration` | Public | Whether self-registration is open, and whether the email address must be verified first |
| POST | `/api/auth/register` | Public | Register and sign in (only with `ALLOW_REGISTRATION=true` and `EMAIL_ENABLED=false`) |
| POST | `/api/auth/register/email` | Public | Send the verification letter for a registration (only with `ALLOW_REGISTRATION=true` and `EMAIL_ENABLED=true`) |
| POST | `/api/auth/register/complete` | Public | Complete the registration with the token from the link in the letter, and sign in |
| POST | `/api/auth/login` | Public | Sign in |
| POST | `/api/auth/refresh` | Public (cookie required) | Exchange the refresh token for new tokens |
| GET | `/api/auth/me` | Signed in | Get the current profile |
| PUT | `/api/auth/me` | Signed in | Change the email address (needs the current password) |
| POST | `/api/auth/me/email/confirm` | Signed in | Confirm an email address with the token from the link in the letter |
| POST | `/api/auth/change-password` | Signed in | Change the password |
| POST | `/api/auth/logout` | Access token (signature only) | Sign out and revoke tokens |
| POST | `/api/auth/validate-token` | Signed in | Check that the access token is valid |
| POST | `/api/chat/send` | Signed in | Send a message; the reply streams over SSE |
| GET | `/api/chat/generations` | Signed in | Answers being generated for you |
| GET | `/api/chat/conversations/{conversation_id}/generation` | Signed in (owner only) | Attach to an answer being generated (SSE stream) |
| POST | `/api/chat/conversations/{conversation_id}/generation/stop` | Signed in (owner only) | Stop an answer being generated |
| GET | `/api/chat/models` | Signed in | The caller's API connections and models |
| GET | `/api/chat/tools` | Signed in | Tool definitions currently available to the agent |
| POST | `/api/chat/approvals/{approval_id}` | Signed in (asking user only) | Approve or deny a pending tool call |
| POST | `/api/chat/questions/{question_id}` | Signed in (asking user only) | Answer a question the research assistant asked in agent mode |
| GET | `/api/chat/instructions` | Signed in | Your personal instructions |
| PUT | `/api/chat/instructions` | Signed in | Set or clear your personal instructions |
| GET | `/api/chat/conversations` | Signed in | Your conversations |
| POST | `/api/chat/conversations` | Signed in | Create a conversation |
| GET | `/api/chat/conversations/{conversation_id}` | Signed in | One conversation (without messages) |
| GET | `/api/chat/conversations/{conversation_id}/messages` | Signed in | Paged messages |
| DELETE | `/api/chat/conversations/{conversation_id}` | Signed in | Delete a conversation |
| GET | `/api/chat/conversations/{conversation_id}/files` | Signed in (owner only) | List conversation files |
| GET | `/api/chat/files/{file_id}` | Signed in (owner only) | Download a conversation file |
| DELETE | `/api/chat/files/{file_id}` | Signed in (owner only) | Delete a conversation file |
| GET | `/api/chat/files/{file_id}/preview` | Signed in (owner only) | Preview content of a conversation file |
| GET | `/api/chat/files/{file_id}/pages/{page}` | Signed in (owner only) | One page of a PDF conversation file as an image |
| POST | `/api/chat/files/{file_id}/view-token` | Signed in (owner only) | Short-lived token for previewing a web page file |
| GET | `/api/chat/files/{file_id}/view` | Preview token | Open a web page file in an isolated environment |
| GET | `/api/llm-connections/providers` | Signed in | Supported providers with their default API address and models |
| GET | `/api/llm-connections` | Signed in | The caller's personal connections and the shared connections granted to them |
| POST | `/api/llm-connections` | Signed in | Add a personal connection |
| PUT | `/api/llm-connections/{connection_id}` | Signed in (owner only) | Update a personal connection |
| DELETE | `/api/llm-connections/{connection_id}` | Signed in (owner only) | Delete a personal connection |
| POST | `/api/llm-connections/{connection_id}/test` | Signed in (owner for personal, admin for shared connections) | Test a connection with one model |
| POST | `/api/llm-connections/discover-models` | Signed in | Ask the provider which model names it offers |
| POST | `/api/documents/upload` | Admin | Upload and index documents |
| GET | `/api/documents/` | Admin | List documents |
| POST | `/api/documents/{document_id}/regenerate-summary` | Admin | Regenerate the AI summary |
| PUT | `/api/documents/{document_id}/summary` | Admin | Edit the summary |
| DELETE | `/api/documents/{document_id}` | Admin | Delete a document |
| GET | `/api/documents/{document_id}/preview` | Admin | Preview content of a knowledge-base document |
| GET | `/api/documents/{document_id}/pages/{page}` | Admin | One page of a PDF document as an image |
| POST | `/api/documents/rebuild-index` | Admin | Fully rebuild the index from the database |
| GET | `/api/documents/upload-limits` | Admin | Per-file upload limit |
| POST | `/api/api-tools/parse-spec` | Admin | Parse a Swagger 2.0, OpenAPI 3.0–3.2, or Arazzo document (optionally applying Overlays) |
| POST | `/api/api-tools/import` | Admin | Bulk-import tools |
| GET | `/api/api-tools` | Admin | List tools |
| POST | `/api/api-tools` | Admin | Create a tool manually |
| GET | `/api/api-tools/{tool_id}` | Admin | Get one tool |
| PUT | `/api/api-tools/{tool_id}` | Admin | Update a tool |
| PATCH | `/api/api-tools/{tool_id}/toggle` | Admin | Enable or disable a tool |
| DELETE | `/api/api-tools/{tool_id}` | Admin | Delete a tool |
| POST | `/api/api-tools/{tool_id}/test` | Admin | Call a tool once |
| GET | `/api/mcp/presets` | Admin | MCP server presets |
| GET | `/api/mcp/servers` | Admin | List MCP servers |
| POST | `/api/mcp/servers` | Admin | Add a server and discover its tools |
| GET | `/api/mcp/servers/{server_id}` | Admin | Get one server |
| PUT | `/api/mcp/servers/{server_id}` | Admin | Update a server |
| DELETE | `/api/mcp/servers/{server_id}` | Admin | Delete a server |
| POST | `/api/mcp/servers/{server_id}/discover` | Admin | Rediscover tools |
| PATCH | `/api/mcp/servers/{server_id}/toggle` | Admin | Enable or disable a server |
| POST | `/api/mcp/servers/{server_id}/tools/{tool_name}/test` | Admin | Call an MCP tool once |
| POST | `/api/mcp/servers/{server_id}/oauth/start` | Admin | Start OAuth authorization and get the authorization URL |
| GET | `/api/mcp/oauth/callback` | Public | Where the OAuth authorization server redirects back |
| DELETE | `/api/mcp/servers/{server_id}/oauth` | Admin | Clear the stored OAuth tokens |
| GET | `/api/mcp/oauth/client-metadata.json` | Public | AskMiao's OAuth Client ID Metadata Document |
| GET | `/api/skills/enabled` | Signed in | Names and descriptions of the enabled skills the caller may use |
| GET | `/api/skills` | Admin | List skills |
| GET | `/api/skills/{skill_id}` | Admin | One skill with its `SKILL.md` body |
| POST | `/api/skills/upload` | Admin | Upload and install a skill |
| POST | `/api/skills/upload-folder` | Admin | Upload a folder and install the one or more skills in it |
| PATCH | `/api/skills/{skill_id}/toggle` | Admin | Toggle enabled state |
| PATCH | `/api/skills/{skill_id}/settings` | Admin | Set script execution and which accounts may use the skill |
| DELETE | `/api/skills/{skill_id}` | Admin | Delete a skill and its files |
| GET | `/api/admin/users` | Admin | List users |
| PUT | `/api/admin/users/{user_id}` | Admin | Update a user |
| POST | `/api/admin/users` | Admin | Add a user |
| PUT | `/api/admin/users/{user_id}/password` | Admin | Reset another account's password |
| GET | `/api/admin/users/{user_id}/llm-connections` | Admin | The account's personal connections and the shared connections it may use |
| PUT | `/api/admin/users/{user_id}/llm-connections` | Admin | Set the shared connections an account may use |
| DELETE | `/api/admin/users/{user_id}` | Admin | Delete a user |
| GET | `/api/admin/llm-connections` | Admin | Shared connections, with the accounts allowed to use them |
| POST | `/api/admin/llm-connections` | Admin | Add a shared connection |
| PUT | `/api/admin/llm-connections/{connection_id}` | Admin | Update a shared connection or its accounts |
| DELETE | `/api/admin/llm-connections/{connection_id}` | Admin | Delete a shared connection |
| GET | `/api/admin/system-models` | Admin | Connection and model chosen for document summaries and PDF OCR |
| PUT | `/api/admin/system-models` | Admin | Choose or clear the connection and model for document summaries and PDF OCR |
| GET | `/api/admin/agent-instructions` | Admin | Organization instructions |
| PUT | `/api/admin/agent-instructions` | Admin | Set or clear the organization instructions |
| GET | `/api/admin/statistics` | Admin | System statistics (cached for 180 seconds) |
| GET | `/api/admin/conversations` | Admin | The 50 most recent conversations |
| GET | `/api/admin/conversations/{conversation_id}/messages` | Admin | Messages of any conversation |
| DELETE | `/api/admin/conversations/{conversation_id}` | Admin | Delete any conversation |
| GET | `/api/admin/documents` | Admin | List documents (newest first) |
| DELETE | `/api/admin/documents/{document_id}` | Admin | Delete a document |
| GET | `/api/admin/rag-config` | Admin | Current retrieval parameters |
| GET | `/api/admin/vector-store/info` | Admin | Basic index information |
| GET | `/api/admin/vector-store/statistics` | Admin | Index statistics |
| POST | `/api/admin/vector-store/reindex` | Admin | Recompute vectors from the existing chunks |
| DELETE | `/api/admin/vector-store/clear` | Admin | Clear chunks and indexes |
| GET | `/` | Public | Liveness message |
| GET | `/health` | Public | Health check |

### Removed endpoints

- **`GET /api/tags`**: it only returned the system model list configured in `.env`, and `.env` no longer configures any provider. See [`GET /api/chat/models`](api/chat_en.md#get-apichatmodels) for the models an account can use and [System models](api/admin_en.md#system-models) for the models used by document summaries and PDF OCR.
- **`GET /api/external-tags`** (no sign-in, not used by the frontend): use `GET /api/chat/models` for model lists.
- **WebSocket `/api/chat/ws/{user_id}`** (a demo, not used by the frontend): use the [SSE stream of `POST /api/chat/send`](api/chat_en.md#post-apichatsend) for chat.

## Health checks

| Method | Path | Response |
|---|---|---|
| GET | `/` | `{"message": "ChatBot API is running"}` |
| GET | `/health` | `{"status": "healthy", "security_log": "ok"}` |

`security_log` is `failing` while the security log cannot be written; the status code stays `200` and `status` stays `healthy`.

## Error handling

### Response format

Most error responses are JSON with the message in the `detail` field:

```json
{"detail": "找不到該自訂 API 工具"}
```

The exception is the rate limit's `429`: it is the plain text `Rate limit exceeded. Please try again later.` and has no `detail`.

For field validation failures (`422`), `detail` is an array of at most 20 errors. Each has only `type`, `loc`, and `msg` (at most 500 characters), without the submitted content. When sending a chat message fails, the frontend shows each item's `msg`, for example for an oversized attachment:

```json
{"detail": [{"type": "missing", "loc": ["body", "content"], "msg": "Field required"}]}
```

### Error codes

Unexpected server exceptions **never** return exception messages or stack traces (CWE-209 / CWE-497); the full exception goes to the server log only. Depending on the endpoint, the client gets one of three responses:

1. **With an error code**: most endpoints return a random 12-character error code that you can look up in the log. The code is embedded in the `detail` string, with no separate `error_id` field. The status depends on the endpoint, for example `500` for [`POST /api/api-tools/parse-spec`](api/api-tools_en.md#post-apiapi-toolsparse-spec) and `400` for [`POST /api/mcp/servers/{server_id}/discover`](api/mcp_en.md#post-apimcpserversserver_iddiscover):

   ```json
   {"detail": "伺服器內部錯誤，請聯絡系統管理員並提供錯誤代碼（錯誤代碼：9f2c71a4b8de）"}
   ```

2. **A fixed message without a code**: some `500`s return only a fixed message, and the log has no code to look it up by, for example:
   - Registration: `註冊失敗: 內部錯誤，請聯絡系統管理員` ("registration failed: internal error, contact the administrator")
   - [`POST /api/documents/rebuild-index`](api/documents_en.md#post-apidocumentsrebuild-index): `索引重建失敗: 內部錯誤，請聯絡系統管理員` ("index rebuild failed: …")
   - `POST /api/admin/vector-store/reindex`: `重建失敗: 內部錯誤，請聯絡系統管理員` ("rebuild failed: …")
3. **`UnhandledErrorMiddleware`**: an exception the endpoint does not catch returns `500` with `detail` (including the error code), `error_id`, and `request_id`, for example when [`DELETE /api/documents/{document_id}`](api/documents_en.md#delete-apidocumentsdocument_id) fails to remove the document from the indexes.

The `error_id` field has the same value as the code in the message and appears only in:

- The third kind of response above
- The chat stream's `error` event (see [`POST /api/chat/send`](api/chat_en.md#post-apichatsend))
- The `partial` response of [`GET /api/chat/tools`](api/chat_en.md#get-apichattools)
- Tool results: the `result` of [`POST /api/api-tools/{tool_id}/test`](api/api-tools_en.md#post-apiapi-toolstool_idtest) and [`POST /api/mcp/servers/{server_id}/tools/{tool_name}/test`](api/mcp_en.md#post-apimcpserversserver_idtoolstool_nametest), and the tool results the agent receives

Responses carry an `X-Request-ID` header, and the chat stream's `error` event and the tool list's `partial` response also include the same `request_id`. The rate limit's `429` and CORS preflight responses come from middleware further out and lack this header. Once the error code leads you to a log line, search for the request ID in that line's brackets to see the request's access entry and its model and tool calls (see [Architecture: logging](architecture_en.md#logging-and-request-tracing)).

Validation errors that only describe the user's own input (such as an invalid OpenAPI spec) return an actionable message. SSRF rejection reasons can contain intranet IPs resolved on the server or redirect targets, so `parse-spec`, custom API tools, and `web_fetch` only report "SSRF 防護拒絕連線" (connection rejected by the SSRF guard) with an error code, and the full reason goes to the server log only.

### Common status codes

| Status | Meaning |
|---|---|
| `400` | Bad request content: duplicate names, spec parsing failures (including YAML aliases) or specs over a limit, URLs rejected by SSRF validation, password rules not met, unsupported model, or 20 personal API connections already in place |
| `400` | `••••••••` sent back when updating a tool or MCP server although there is no stored value or the tool's target host changed |
| `401` | `Not authenticated`: no access token |
| `401` | `認證權杖無效：驗證失敗` ("token verification failed"): an invalid access token, a deleted or deactivated account, or a token issued before a password change |
| `401` | `權杖已被撤銷` ("token revoked"): a revoked token or an ended session |
| `401` | `需要有效的登入` ("a valid sign-in is required"): a large request with no access token or an invalid one |
| `401` | `使用者名稱或密碼錯誤` ("wrong username or password"): failed sign-in |
| `403` | Insufficient permission (`需要管理員權限`), a registration request with `ALLOW_REGISTRATION=false` (`目前不開放註冊，請聯絡管理員建立帳號`), or an invalid preview link for a web page file |
| `404` | The resource (conversation, document, tool, MCP server, user, pending tool call) does not exist, or `/docs`, `/redoc`, and `/openapi.json` with `ENABLE_API_DOCS=false` |
| `408` | The body of a large request did not arrive in time (see [Large request bodies](#large-request-bodies)) |
| `409` | Conflict with the current state: the conversation is generating an answer, the message to retry already has a follow-up, a skill with the same name exists, the skill is being updated, the index is being rebuilt or backfilled, or the MCP server's settings changed while the request was processed |
| `413` | The request body exceeds its limit, or the user's storage is full (`儲存空間已達上限，請刪除部分對話或對話檔案後再試`, "storage is full; delete some conversations or conversation files and try again") |
| `422` | Field validation failed (including length, count, and size limits) |
| `429` | Rate limit exceeded: the plain text `Rate limit exceeded. Please try again later.` with `Retry-After: 60` |
| `429` | `登入失敗次數過多，請稍後再試`: logins are paused after too many wrong passwords, with `Retry-After` set to the remaining seconds; this applies during the pause even with the right password |
| `429` | `密碼錯誤次數過多，請稍後再試`: password and email changes are paused for the same reason |
| `429` | `嘗試次數過多，請稍後再試`: too many registrations or email changes |
| `429` | Too much at once: too many large messages being sent, 2 answers already being generated for the same user, the same answer already followed in 10 tabs, too many files waiting to be processed for a preview, or 2 API connection tests or model queries already running |
| `500` | Unexpected exception: an error code in `detail`, or a fixed message (see [Error codes](#error-codes)) |
| `503` | `POST /api/auth/refresh` cannot issue new tokens right now (`伺服器暫時無法更新登入狀態，請稍後再試`, "the server cannot refresh the sign-in right now; try again later"); the sign-in state is unchanged and the request can be retried |

Custom API tool results (from [`POST /api/api-tools/{tool_id}/test`](api/api-tools_en.md#post-apiapi-toolstool_idtest) and the agent's tool results) carry their own `status_code` field. It is not an HTTP status of the API itself; the test endpoint still returns `200`. Once the request is sent, it is the upstream status; when the backend stops the call itself, `error` is included and the status is:

- `400`: invalid parameters
- `403`: SSRF rejection
- `500`: unexpected exception
- `502`: upstream response over 1 MiB, or no OAuth2 access token could be obtained
- `504`: the tool's overall deadline passed

### Security response headers

Responses carry these headers, and no `Server` header:

- `X-Content-Type-Options: nosniff`
- `X-Frame-Options: DENY` (left out when the response's CSP contains `frame-ancestors`, currently only the [isolated preview of web page files](api/chat_en.md#get-apichatfilesfile_idview))
- `X-XSS-Protection: 1; mode=block`
- `Referrer-Policy: strict-origin-when-cross-origin` (unless the endpoint sets its own)
- `Permissions-Policy: geolocation=(), microphone=(), camera=()`
- `Cache-Control: no-store` (unless the endpoint sets its own)

The middleware runs from outside in as SecurityHeaders → CORS → RateLimit → AccessLog (adds `X-Request-ID`) → UnhandledError → BodyLimit, so the rate limit's `429`, a `413` for an oversized body, CORS preflight (`OPTIONS`) responses, and the `500` for an uncaught exception carry the security headers too.

## Known limitations

- **`expires_in`**: always `1800` in token responses, regardless of `ACCESS_TOKEN_EXPIRE_MINUTES`.
- **State kept in memory**: the following lives in one backend process's memory, is not shared across processes or hosts, and is cleared on restart (which also lifts any login pause):
  - Rate limit counters: at most 10,000 source IPs are tracked, and the least recently active are evicted first.
  - Login throttling counts and pauses: tracked records are limited too; see [login throttling](api/auth_en.md#post-apiauthlogin) for what happens when the limit is reached.
  - Registration, email change, and letter counts, and letters waiting to be sent.
  - Per-user concurrent streams and pending tool approvals.
- **One source IP behind a proxy**: rate limiting, login throttling, and registration counts all work per source IP. Without `FORWARDED_ALLOW_IPS`, every user who connects through the Vite dev proxy or a reverse proxy shares one source IP:
  - They share the rate limit and the registration allowance.
  - Their failed logins add up toward the per-address threshold; once it is reached, every login through that proxy is paused.
- **No automatic cleanup of stored data**: once a user's messages, answers, research steps, attachments, and conversation files total 200 MiB, they must delete conversations or conversation files before they can send questions again or have the research assistant create files.
- **Attachments sent with 8.3.0 or earlier**: still stored as base64 in their messages; they display and carry into the history as usual, but they are not in the conversation file list and the research assistant cannot edit them.