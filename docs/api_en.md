# AskMiao API Reference

[繁體中文](api.md) | [English](api_en.md)

> REST and SSE streaming endpoints of the AskMiao **9.0.0** backend, written against the actual routers in `backend/app/api/`. With `ENABLE_API_DOCS=true` the backend also serves interactive docs at `http://localhost:8001/docs` (Swagger UI) and `http://localhost:8001/redoc`, and the OpenAPI document at `/openapi.json`. These three paths need no sign-in and list every endpoint and parameter, so keep `ENABLE_API_DOCS=false` (the template value) for public deployments; all three then return `404`.

## Contents

- [0. Conventions](#0-conventions)
- [1. Authentication `/api/auth`](#1-authentication-apiauth)
- [2. Chat and research `/api/chat`](#2-chat-and-research-apichat)
- [3. API connections `/api/llm-connections`](#3-api-connections-apillm-connections)
- [4. Knowledge-base documents `/api/documents`](#4-knowledge-base-documents-apidocuments)
- [5. Custom API tools `/api/api-tools`](#5-custom-api-tools-apiapi-tools)
- [6. MCP servers `/api/mcp`](#6-mcp-servers-apimcp)
- [7. Agent Skills `/api/skills`](#7-agent-skills-apiskills)
- [8. Admin `/api/admin`](#8-admin-apiadmin)
- [9. Health checks](#9-health-checks)
- [10. Error handling](#10-error-handling)
- [11. Known limitations](#11-known-limitations)

---

## 0. Conventions

| Item | Description |
|---|---|
| Base URL | `http://localhost:8001` (set by `HOST` / `PORT`) |
| Authentication | Send `Authorization: Bearer <access_token>`; the refresh token lives in the HttpOnly cookie `refresh_token` (path `/api/auth`) and is sent by the browser automatically |
| Content types | `multipart/form-data` for uploads, `text/event-stream` for chat streaming, the file's own type for conversation file downloads, `application/json` for everything else |
| Timestamps | ISO 8601 in UTC without a timezone suffix (for example `2026-09-25T02:30:00`) |
| Rate limit | `RATE_LIMIT_PER_MINUTE` requests per client IP per 60 seconds (default 60); beyond that the API returns `429`. The client IP is the direct peer unless `FORWARDED_ALLOW_IPS` names a proxy whose `X-Forwarded-For` is trusted |
| Request body limit | 1 MiB for general requests; `POST /api/chat/send` allows more with a valid access token, and `POST /api/documents/upload`, `POST /api/skills/upload`, and `POST /api/skills/upload-folder` only when the valid access token's `is_admin` claim is `true`. Larger bodies get `413` `{"detail": "請求內容超過大小上限"}`; see [configuration reference: resource limits](configuration_en.md#resource-limits) |

### Permission levels

| Level | Requirement | Otherwise |
|---|---|---|
| Public | No token needed | — |
| Signed in | A valid, unrevoked access token whose account still exists and is active, issued no earlier than the account's `tokens_valid_after` | `401` |
| Admin | The account's `is_admin` is `true` in the database | `403` (`{"detail": "需要管理員權限"}`, "admin permission required") |

> [!NOTE]
> Every request loads the account named by the token's `sub` from the database: once an account is deleted or deactivated, its issued access tokens stop working immediately, and `is_admin` and the role also come from the database, so admin changes apply on the next request. Tokens issued before the account's `tokens_valid_after` get `401`: it equals the creation time when the account is created (so an old token cannot map to a new account that reuses a deleted account's id) and is set to the current time on a password change (see [Token model](#token-model)).

API messages are in Traditional Chinese; the English glosses in this document are for reference only.

### Endpoint overview

| Method | Path | Access | Description |
|---|---|---|---|
| GET | `/api/auth/registration` | Public | Whether self-registration is open |
| POST | `/api/auth/register` | Public | Register and sign in (only with `ALLOW_REGISTRATION=true`) |
| POST | `/api/auth/login` | Public | Sign in |
| POST | `/api/auth/refresh` | Public (cookie required) | Exchange the refresh token for new tokens |
| GET | `/api/auth/me` | Signed in | Get the current profile |
| PUT | `/api/auth/me` | Signed in | Update email |
| POST | `/api/auth/change-password` | Signed in | Change the password |
| POST | `/api/auth/logout` | Access token (signature only) | Sign out and revoke tokens |
| POST | `/api/auth/validate-token` | Signed in | Check that the access token is valid |
| POST | `/api/chat/send` | Signed in | Send a message; the reply streams over SSE |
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

> [!NOTE]
> `GET /api/external-tags`, which needed no sign-in, and the demo WebSocket `/api/chat/ws/{user_id}` have been removed (the frontend used neither): use `GET /api/chat/models` for model lists and the [SSE endpoint in 2.1](#21-post-apichatsend) for chat.

### Removed endpoints

`GET /api/tags` has been removed: it only returned the system model list configured in `.env`, and `.env` no longer configures any provider. See [2.2](#22-get-apichatmodels) for the models an account can use and [8.6](#86-system-models) for the models used by document summaries and PDF OCR.

---

## 1. Authentication `/api/auth`

### Token model

| Token | Where it lives | Lifetime | Purpose |
|---|---|---|---|
| Access token | `tokens.access_token` in the JSON response; the frontend sends it in the `Authorization` header | `ACCESS_TOKEN_EXPIRE_MINUTES` (30 minutes by default) | Calls every signed-in endpoint; carries `sub`, `username`, `email`, `role`, and `is_admin`, but the backend uses only `sub` and `iat` to find the database account, whose identity and permissions are authoritative |
| Refresh token | HttpOnly cookie `refresh_token`, path `/api/auth` | `REFRESH_TOKEN_EXPIRE_DAYS` (7 days by default) | Used only by `POST /api/auth/refresh`, and only once; every exchange resets the cookie |

Tokens are always signed RS256 with an RSA-2048 private key; the backend refuses to start if the RSA keys cannot be loaded. `tokens.refresh_token` in the JSON response is always an empty string because the real refresh token only lives in the cookie, and `expires_in` is currently always `1800`; the `exp` claim inside the token is authoritative. The `iat` of access and refresh tokens is in seconds with a microsecond fraction (RFC 7519 NumericDate allows fractions, for example `1791561600.640123`), while `exp` stays in whole seconds; clients that decode tokens themselves should not assume `iat` is an integer.

**A password change revokes every token**: `users.tokens_valid_after` equals the creation time when an account is created and is set to the current time on a password change ([1.6](#16-post-apiauthchange-password)) or when an admin deactivates the account, so reactivating it later does not bring old tokens back; access and refresh tokens issued (`iat`) before it get `401`, including the access token that made the request and sessions on other devices. The comparison is to the microsecond, so tokens issued earlier in the same second as the password change are rejected too, while tokens issued after the change (for example by signing in again right away) work as usual. A successful change also clears the refresh token cookie, so the client must sign in again with the new password (the frontend clears its sign-in state and returns to the login page).

### 1.1 POST /api/auth/register

Create an account and sign in: the access token is returned and the refresh token is set as a cookie. New accounts are always regular users.

Registration is open only when the required setting `ALLOW_REGISTRATION` is `true`. With `false` (the template value) registration requests get `403` and a security log entry (`REGISTER_REJECTED`), and accounts, including the first admin, are created by an administrator running `python scripts/create_user.py --username <name> --email <email>` in `backend/`: the password is entered interactively twice and follows the same rules as registration, and `--admin` creates an admin (see [configuration reference: registration and account creation](configuration_en.md#registration-and-account-creation)). Clients can check whether registration is open with [1.9](#19-get-apiauthregistration) first.

**Request body**

| Field | Type | Required | Rules |
|---|---|---|---|
| `username` | string | Yes | 3–50 characters: Chinese characters, ASCII letters, digits, underscores, and hyphens only (other scripts and full-width letters are rejected) |
| `email` | string | Yes | A valid email address |
| `password` | string | Yes | 8–256 characters with an uppercase letter, a lowercase letter, and a digit |

**Response**: `201 Created`

```json
{
  "user": {
    "id": 1,
    "username": "miao_user",
    "email": "user@example.com",
    "role": "user",
    "is_active": true,
    "is_admin": false,
    "created_at": "2026-09-25T02:30:00",
    "last_login": null
  },
  "tokens": {
    "access_token": "eyJhbGciOiJSUzI1NiIs...",
    "refresh_token": "",
    "token_type": "bearer",
    "expires_in": 1800
  },
  "message": "註冊成功"
}
```

| Status | When |
|---|---|
| `400` | The username or email is taken (`使用者名稱已被使用`, `電子郵件已被使用`), or the password is too weak (for example `密碼必須包含至少一個大寫字母`, "must contain an uppercase letter") |
| `403` | `目前不開放註冊，請聯絡管理員建立帳號` ("registration is closed; ask an administrator for an account"), when `ALLOW_REGISTRATION=false` |
| `422` | Field format errors (length, characters, email format) |

### 1.2 POST /api/auth/login

Sign in with a username **or** an email address.

**Request body**: `{"username": "miao_user", "password": "Secret123"}` (`username` at most 254 characters, `password` at most 256)

**Response**: `200 OK` with the same shape as registration (`message` is `登入成功`), and `last_login` is updated. Passwords stored as legacy bcrypt hashes are re-hashed with Argon2 on a successful sign-in.

**Login throttling**:

- Failures are counted separately per login identifier and per source IP. The login identifier is the value of the `username` field (trimmed and case-insensitive; a username and an email address are counted separately), and unknown accounts are counted too; the source IP is determined the same way as for rate limiting (see [0. Conventions](#0-conventions)).
- Once one identifier fails `LOGIN_MAX_FAILURES_PER_ACCOUNT` times, or one source IP fails `LOGIN_MAX_FAILURES_PER_ADDRESS` times, within `LOGIN_FAILURE_WINDOW_SECONDS` seconds, logins for that identifier or IP pause for `LOGIN_LOCKOUT_SECONDS` seconds. The attempt that reaches the threshold still gets `401`; during the pause every login request gets `429` with `Retry-After` set to the remaining seconds (rounded up), the password is not checked even when it is correct, and the response does not reveal whether it was. The pause lifts on its own and counting starts over; it affects only sign-ins, and tokens already issued keep working.
- A successful sign-in clears only that identifier's failures; failures from the same IP against other identifiers still count. When users reach the backend through a proxy and share one source IP, set the per-address threshold higher than the per-account one.
- All four settings are required (minimum 1); `backend/.env.example` uses `5`, `20`, `900`, and `900`. See [configuration reference: login throttling](configuration_en.md#login-throttling).

| Status | When |
|---|---|
| `401` | `使用者名稱或密碼錯誤` (wrong username or password); unknown accounts, wrong passwords, and deactivated accounts all get the same response |
| `422` | A field exceeds its length limit |
| `429` | `登入失敗次數過多，請稍後再試` ("too many failed sign-ins; try again later"): logins for the identifier or source IP are paused; the response includes `Retry-After` |

> [!NOTE]
> Failure counts and pauses live in the backend process's memory: they are cleared on restart and counted separately by each process. At most 10,000 login identifiers and 10,000 source IPs are tracked; beyond that, those that have gone longest without a new failure are evicted first, along with their failures and any pause.

### 1.3 POST /api/auth/refresh

Read the refresh token from the cookie, issue a new access token, and reset the cookie; no `Authorization` header is needed. The token is likewise mapped to the database account by `sub` (the account must exist and be active, and the token must not be older than `tokens_valid_after`), and the used refresh token is revoked immediately, so reusing it returns `401`.

**Response**: `200 OK`

```json
{
  "access_token": "eyJhbGciOiJSUzI1NiIs...",
  "refresh_token": "",
  "token_type": "bearer",
  "expires_in": 1800
}
```

| Status | When |
|---|---|
| `401` | Refresh token missing (`找不到重新整理權杖`), of the wrong type (`重新整理權杖類型無效`), or revoked (`權杖已被撤銷`, including an already used token), or `認證權杖無效：驗證失敗` ("token verification failed": invalid signature, expired, account missing or deactivated, or the password changed after it was issued); other errors return `重新整理權杖失敗` ("refresh failed") |

### 1.4 GET /api/auth/me

Get the signed-in user's profile (`UserProfile`: `id`, `username`, `email`, `role`, `is_active`, `is_admin`, `created_at`, `last_login`).

### 1.5 PUT /api/auth/me

Update the email; change the password with [1.6](#16-post-apiauthchange-password).

| Field | Type | Required | Description |
|---|---|---|---|
| `email` | string | No | New email, unique across users |

**Response**: `200 OK` with the updated `UserProfile`. An email already in use returns `400` (`該電子郵件已被使用`). Changing the email leaves tokens alone.

### 1.6 POST /api/auth/change-password

| Field | Type | Required | Description |
|---|---|---|---|
| `current_password` | string | Yes | Current password |
| `new_password` | string | Yes | New password, same rules as registration |
| `confirm_password` | string | Yes | Must equal `new_password`, otherwise `422` |

**Response**: `200 OK` `{"message": "密碼修改成功，所有裝置都需要以新密碼重新登入", "success": true}` ("password changed; every device must sign in again with the new password"); a wrong current password returns `400` `目前的密碼錯誤`; a new password shorter than 8 or longer than 256 characters fails field validation with `422`, and one missing an uppercase letter, a lowercase letter, or a digit returns `400` with a password strength message.

After a successful change, every token issued to the account, including the access token used for this request and sessions on other devices, stops working at once; the response also clears the refresh token cookie, and the client must sign in again with the new password (see [Token model](#token-model)).

### 1.7 POST /api/auth/logout

Add the access token from the `Authorization` header and the refresh token from the cookie to the revocation list (each kept until it expires), and delete the cookie.

Only the access token's signature and type are verified; its expiry, revocation, and the account's status are not checked, so you can still sign out after the access token expires: the refresh token is still revoked and the cookie still cleared (an expired access token is already invalid and is not added to the revocation list). The `Authorization` header is still required, so a cross-site form cannot trigger a logout.

**Response**: `200 OK` `{"message": "登出成功", "success": true}`

| Status | When |
|---|---|
| `401` | No `Authorization` header (`Not authenticated`), an invalid signature (`認證權杖無效：驗證失敗`), or not an access token (`權杖類型無效`, "invalid token type") |

> [!NOTE]
> The revocation list lives in the backend process's memory (at most 100,000 entries; when full, the entries expiring soonest are evicted first). It is cleared when the backend restarts, and unexpired tokens become valid again. Invalidation caused by a password change is checked against `tokens_valid_after` in the database and survives restarts.

### 1.8 POST /api/auth/validate-token

**Response**: `200 OK` `{"message": "權杖有效", "success": true}`; an invalid token returns `401`.

### 1.9 GET /api/auth/registration

Whether self-registration is open; no sign-in is needed, and the value is `ALLOW_REGISTRATION`. The frontend uses it to decide whether the login page shows the sign-up link; when registration is closed or the query fails, the sign-up page shows an explanation instead.

**Response**: `200 OK` `{"enabled": false}`

---

## 2. Chat and research `/api/chat`

### 2.1 POST /api/chat/send

Send a message and start the `ResearchAgent`. The response is a **Server-Sent Events** stream (`Content-Type: text/event-stream`, with `Cache-Control: no-cache` and `X-Accel-Buffering: no`).

**Request body**

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| `content` | string | Yes | — | The user's question, at most 20,000 characters; when it starts with `/skill-name` for an enabled skill, that skill is loaded first, the prefix is removed, and an `activate_skill` step is recorded in the research trace |
| `conversation_id` | integer | No | `null` | Conversation ID; a new conversation is created when it is empty, unknown, or not yours |
| `connection_id` | integer | Yes | — | API connection to use; it must be the caller's personal connection or a shared connection granted to them (see [2.2](#22-get-apichatmodels)), otherwise `400` `找不到這個 API 連線，或你沒有使用權限` ("connection not found or not allowed") |
| `model_name` | string | Yes | — | Model to use; it must be in that connection's model list, otherwise `400` `這個 API 連線沒有提供此模型` ("model not offered by this connection"); never falls back to another connection or a system model |
| `reasoning_effort` | string | No | `medium` | Reasoning level, mapped per provider before it is sent; see below |
| `mode` | string | No | `research` | `research` is research mode; `agent` is agent mode, which uses the agent system prompt and adds an `update_plan` tool; see [Architecture: Agent mode](architecture_en.md#agent-mode). Other values return `422` |
| `allow_web` | boolean | No | `true` | Whether this question may go online (the 「上網」 switch beside the chat input box): with `true`, `web_search` and `web_fetch` are offered and the system prompt asks the model to search the web when the knowledge base has nothing and the question may be about public information; with `false` they are not offered, calls to them are refused, and the system prompt tells the model the user turned the web off. With `ENABLE_WEB_SEARCH=false` on the server neither is offered and no web rule is added |
| `attachments` | array | No | `[]` | Attachments, at most 5; see the table below |

`attachments[]` fields:

| Field | Type | Description |
|---|---|---|
| `filename` | string | File name, at most 255 characters |
| `file_type` | string | MIME type, at most 255 characters; `image/png`, `image/jpeg`, `image/gif`, and `image/webp` go to the vision model, `image/svg+xml` and non-image types are extracted as text; other image types (for example BMP or TIFF) are not read, and the model is told to ask the user for PNG, JPEG, GIF, or WebP instead |
| `file_size` | integer | Optional file size |
| `data_url` | string | Optional; must be a base64 `data:` URL (remote URLs such as `http(s)://` are rejected), at most 15 MiB decoded per attachment and 20 MiB in total per message; required for images |
| `content` | string | Optional pre-extracted plain text, at most 50,000 characters; when absent, text is extracted from the decoded `data_url` (at most 20 PDF pages are OCR'd) |
| `file_id` | integer | Responses only: the id of the conversation file the attachment was saved as; any value sent in a request is ignored |

A non-image attachment with a `data_url` is decoded and saved as a file of this conversation (`origin` is `user`; see [2.10](#210-get-apichatconversationsconversation_idfiles)), which the research assistant can read and edit into a new version and the user can download again; the user message records only the `file_id` and no longer keeps the base64. The file name is stripped of any path and disallowed characters; files without an extension are saved too, but the research assistant can only read supported formats. Image attachments are still stored in the message as a `data_url`.

At most 50,000 characters of each attachment's text go into the model context; the rest is truncated. Text extracted from a `data_url` is subject to a chat attachment parsing budget that is stricter than for admin uploads (for example, at most 64 MiB uncompressed for a `.docx`, `.pptx`, or `.xlsx`, and at most 8 MiB in total of the XML that `.docx` and `.pptx` parsing builds into a DOM), and each backend process parses at most 2 attachments at a time while the rest wait. An attachment over budget does not fail the request; the model is told that it was not read (附件超過解析上限，未讀取內容, "the attachment exceeds the parsing limit; content not read"). An attachment that cannot be read (for example an invalid Office file, or a PDF that is password-protected or has no extractable text) does not fail the request either; the model is told it was not read, with the reason (附件未讀取內容, "attachment content not read"). The extracted text (at most 50,000 characters per attachment) is saved back to the `content` of that user message's attachment and returned by [2.7](#27-get-apichatconversationsconversation_idmessages); later questions in the same conversation carry it in the history, with earlier attachments' text capped at 50,000 characters in total, counted from the newest message back. See [configuration reference: resource limits](configuration_en.md#resource-limits) for all limits.

| Status | When |
|---|---|
| `400` | `model_name` is not in the available model list; an attachment's file name is empty once disallowed characters are removed, or this conversation would exceed 100 files |
| `413` | The request body exceeds its limit (1 MiB without a valid access token), or this user's stored attachments and conversation files would exceed 200 MiB (`附件儲存空間已達上限…`, "attachment storage is full") |
| `422` | Field validation failed: message too long, too many or too large attachments, a `data_url` that is not a base64 `data:` URL, and so on |
| `429` | This user already has 2 answers streaming |

**How `reasoning_effort` is handled**: the frontend offers `none`, `low`, `medium`, `high`, `xhigh`, and `max`; the backend accepts `none`, `minimal`, `low`, `medium`, `high`, `xhigh`, and `max`, and drops any other value. Per-provider mapping: GPT models on OpenAI and Microsoft Foundry get it as is (`gpt-6*` and GPT models on Foundry use the Responses API, where only `luna` models accept `none` and the rest get `low`, and `minimal` always becomes `low`); Claude gets `output_config.effort` (`none` and `minimal` become `low`); Gemini maps to `minimal` through `high` (`none` becomes `minimal`, `xhigh` and `max` become `high`); Ollama maps to `think` (`none` is `false`, `xhigh` and `max` become `high`), and vLLM gets the value as is (vLLM applies it through the model's chat template; `none`, for example, turns Qwen3's thinking off); non-OpenAI models on Foundry get nothing. For OpenAI models on Chat Completions, `gpt-5.x` models (names containing `gpt-5.`) always get `none` when tools are attached; the original `gpt-5`, `gpt-5-mini`, and `gpt-5-nano` do not accept `none`, `xhigh`, or `max`: `none` becomes `minimal` and `xhigh` and `max` become `high`, and otherwise the user's choice is sent.

#### SSE events

Each event is formatted as `event: <name>\ndata: <JSON>\n\n`, in this order:

| Event | When | `data` fields |
|---|---|---|
| `start` | The user message has been saved | `conversation_id`, `user_message_id`, `attachment_file_ids` (in the order of `attachments`: the file id for attachments saved as conversation files, otherwise `null`) |
| `step_start` | A tool call starts | `step` (from 1), `tool`, `arguments`; the first step of a turn also has `note` when the model wrote text alongside its tool calls, and subagent steps have `agent` (for example `子任務 1：國內出差`, "sub-task 1: domestic trips") |
| `approval_required` | The tool needs approval and the agent pauses (see [2.9](#29-post-apichatapprovalsapproval_id)) | `approval_id`, `step`, `tool`, `kind`, `tool_display_name`, `target`, `arguments` |
| `approval_resolved` | The user answered or the wait timed out | `approval_id`, `approved` (`false` on timeout), `remember` |
| `question` | In agent mode, the model called `ask_user` with a valid question and the agent waits for the answer (see [2.17](#217-post-apichatquestionsquestion_id)) | `question_id`, `step`, `question`, `options` (may be empty) |
| `question_resolved` | The user answered or the wait timed out | `question_id`, `answered` (`false` on timeout) |
| `plan` | In agent mode, the model called `update_plan` with a valid plan | `items`: the whole plan, each step `{step, status}` with `status` `pending`, `in_progress`, or `completed` |
| `step_end` | A tool call ends | `step`, `tool`, `arguments`, `output_preview` (first 300 characters of the result JSON), `duration_seconds`, `status` (`success` / `error`), and the `note` from `step_start` |
| `file` | A conversation file tool succeeded, right after that call's `step_end` | `action` (`created`, `updated`, `deleted`), `file` (the file object; see [2.10](#210-get-apichatconversationsconversation_idfiles)) |
| `token` | Answer text | `content` |
| `answer_reset` | Text already sent as `token` events was a draft and must be cleared: the model still called tools at the end of that turn, or the model call failed | None (an empty object) |
| `sources` | After the answer | `sources` (deduplicated source names), `sources_detail` (see below) |
| `done` | The assistant message has been saved; it is not saved when the conversation was deleted during the stream | `message_id` (`null` when not saved), `conversation_id`, `answer`, `sources`, `sources_detail`, `research_trace` (every `step_end` payload), `plan` (the last plan, `null` when there is none), `files` (every `file` event payload) |
| `error` | An unexpected exception in the API layer; or no stream slot is free when the stream starts (this user already has 2 answers streaming), in which case it is sent before `start` and the stream ends | `detail` (a message with an error code), `error_id`, `request_id`; only `detail` when no stream slot is free |

`sources_detail` lists only the entries the answer cites as `[n]`, in order of first citation; with no citations, `sources` and `sources_detail` are both empty. Fields depend on the source:

| Source tool | Fields |
|---|---|
| `search_knowledge_base` | `citation`, `source` (file name), `chunk` (chunk number), `score`, `snippet` (first 200 characters) |
| `filter_and_count_records` | `citation`, `source`, `snippet` |
| `web_search`, `web_fetch` | `citation`, `source` (page title or URL), `url`, `snippet` |

In `approval_required`, `tool_display_name` is the tool's display name (`<server display name> → <tool name>` for MCP tools), `kind` is the tool category, and `target` names where this call actually goes:

| Tool | `kind` | `target` format | Example |
|---|---|---|---|
| Custom API tool | `custom_api` | HTTP method and the host of the tool's configured URL (with the port when one is given; no path or query string) | `POST api.example.com` |
| MCP server (`http` / `sse`) | `mcp` | Upper-case transport and the host of the server URL | `HTTP mcp.example.com:8443` |
| MCP server (`stdio`) | `mcp` | `本機指令` ("local command") followed by the command's file name (no path or arguments) | `本機指令 npx` |
| `run_skill_script` | `skill_script` | `本機指令` ("local command") followed by the interpreter | `本機指令 python` |
| `delete_conversation_file` | `file` | The file id and file name, with a note when this conversation has no such file | `#5「採購合約.docx」` |

**Stream example**

```text
event: start
data: {"conversation_id": 42, "user_message_id": 107}

event: step_start
data: {"step": 1, "tool": "search_knowledge_base", "arguments": {"query": "特休假 申請流程"}}

event: step_end
data: {"step": 1, "tool": "search_knowledge_base", "arguments": {"query": "特休假 申請流程"}, "output_preview": "{\"query\": \"特休假 申請流程\", \"target_document\": null, \"total_found\": 2, ...", "duration_seconds": 4.21, "status": "success"}

event: token
data: {"content": "特休假需先在系統填寫假單，經直屬主管核准後生效 [1]。"}

event: sources
data: {"sources": ["員工手冊.pdf"], "sources_detail": [{"citation": 1, "source": "員工手冊.pdf", "chunk": 3, "score": 0.9412, "snippet": "特休假申請需於系統填寫假單……"}]}

event: done
data: {"message_id": 108, "conversation_id": 42, "answer": "特休假需先在系統填寫假單，經直屬主管核准後生效 [1]。", "sources": ["員工手冊.pdf"], "sources_detail": [...], "research_trace": [...]}
```

**Behavior details**

- On each model call, once the text passes 300 characters (`MAX_STEP_NOTE_CHARS`, longer than the one-sentence progress note before a tool call), it is streamed over several `token` events as it is generated; when that turn still ends with a tool call or the model call fails, `answer_reset` is sent and the client must clear the text received so far for this assistant message. A shorter answer arrives in **one** `token` event when the turn ends; when the model returns empty content and is asked to answer again, the answer is likewise streamed over several `token` events. `answer` in `done` is the final answer with unknown citation numbers removed, and clients should replace the streamed text with it.
- A failed model call or an interrupted stream is reported inside a `token` event with an error code (for example 在執行自主研究時遇到連線異常（錯誤代碼：…）, "a connection error occurred during research"), not as an `error` event; the code maps to the full exception in the server log. When the research trace already has steps, the model is asked to answer from what it has gathered and the answer ends with [模型呼叫失敗，回答可能不完整（錯誤代碼：…）] ("the model call failed, the answer may be incomplete"); when the model produces no text at all, the answer is [模型沒有產生回答內容，請重新提問或改用其他模型] ("the model produced no answer; ask again or switch models").
- The assistant message is saved only after the stream completes. If the client disconnects mid-stream (for example by pressing stop), that answer is not saved, while the user message already is.
- A new conversation takes the first 50 characters of its first message as its title, followed by `...` when the message is longer.
- The assistant message stores `sources`, `sources_detail`, `research_trace`, and `plan` as JSON in its `context_used` database column; attachment details are stored in the user message's `context_used`. API responses carry only the parsed fields and no longer return the raw `context_used`.
- Each tool result is truncated to 20,000 characters before it enters the model context.
- While streaming, the backend returns its database connection to the pool and takes one again at the end to save the answer.

### 2.2 GET /api/chat/models

Requires sign-in. Returns the API connections the account may use with their models: personal connections first, then the shared connections granted to it (see [configuration reference: API connections](configuration_en.md#api-connections)). Shared connections do not include their API address.

```json
{
  "connections": [
    {"id": 3, "name": "My OpenAI", "provider": "openai", "scope": "personal", "models": ["gpt-6-sol"]},
    {"id": 1, "name": "Company Ollama", "provider": "ollama", "scope": "shared", "models": ["qwen3:8b"]}
  ],
  "web_search_enabled": true
}
```

`web_search_enabled` is the server's `ENABLE_WEB_SEARCH`; the frontend shows the 「上網」 switch beside the input box only when it is `true`.

### 2.3 GET /api/chat/tools

The tool definitions currently available to the agent (sign-in required), in the OpenAI Function Calling `tools` format:

- Built-in tools `search_knowledge_base`, `filter_and_count_records`, `web_search`, and `web_fetch` (the last two are omitted when `ENABLE_WEB_SEARCH=false`). The `search_knowledge_base` description lists every document's file name and AI summary so the model can choose where to search.
- Enabled custom API tools (description prefixed with `[自訂 API]`).
- Discovered tools of enabled MCP servers, named `mcp_<server>_<tool>` (description prefixed with `[MCP 工具]`).
- When an enabled MCP server has discovered resources or prompts, `read_mcp_resource` (parameters `server`, `uri`) and `get_mcp_prompt` (parameters `server`, `name`, `arguments`), whose descriptions list the available items (see [Server object](#server-object)).
- When at least one enabled Agent Skill that the caller can see has its files present, `activate_skill` and `read_skill_resource`, plus `run_skill_script` when one of them has `allow_scripts` turned on (see [7. Agent Skills](#7-agent-skills-apiskills)); otherwise none of them appears.

The conversation file tools (`list_conversation_files`, `read_conversation_file`, `create_conversation_file`, `edit_conversation_file`, `delete_conversation_file`) are offered only during the research of `POST /api/chat/send`, because they need a conversation id, so this endpoint's response does not include them (see [2.10](#210-get-apichatconversationsconversation_idfiles)).

```json
{
  "status": "success",
  "tools": [
    {
      "type": "function",
      "function": {
        "name": "search_knowledge_base",
        "description": "檢索內部知識庫。目前知識庫收錄以下各具不同主題之專屬文件庫……",
        "parameters": {
          "type": "object",
          "properties": {
            "query": {"type": "string"},
            "target_document": {"type": "string"},
            "top_k": {"type": "integer", "default": 3}
          },
          "required": ["query"]
        }
      }
    }
  ]
}
```

If loading skills, custom API tools, or MCP tools fails, the failure is only logged and the failed part is skipped; `status` stays `success`. `status` is `partial` only when getting the RAG system or its research pipeline fails; the response then carries `error`, `error_id`, and `request_id`, and `tools` comes from a freshly created tool registry that still includes skill, custom API, and MCP tools.

### 2.4 GET /api/chat/conversations

Your conversations, most recently updated first, at most **200**; `messages` is always an empty array, so read messages with [2.7](#27-get-apichatconversationsconversation_idmessages).

```json
[
  {
    "id": 42,
    "title": "特休假申請流程",
    "created_at": "2026-09-25T01:00:00",
    "updated_at": "2026-09-25T01:30:00",
    "messages": []
  }
]
```

### 2.5 POST /api/chat/conversations

Create an empty conversation; no request body is needed, and the title is `DEFAULT_CONVERSATION_TITLE` (新對話, "new conversation", by default). Returns the conversation object with an empty `messages` array.

### 2.6 GET /api/chat/conversations/{conversation_id}

One conversation; `messages` is always an empty array, so read messages with [2.7](#27-get-apichatconversationsconversation_idmessages). Returns `404` `找不到該對話` (conversation not found) when it does not exist or is not yours.

### 2.7 GET /api/chat/conversations/{conversation_id}/messages

Paged messages.

| Query parameter | Default | Description |
|---|---|---|
| `limit` | `100` | Number of messages to return, at most 500 |
| `offset` | `0` | Number of newest messages to skip |

Returns the newest `limit` messages in chronological order; page back with `offset`. An unknown conversation, or one that is not yours, returns an empty array.

```json
[
  {
    "id": 108,
    "content": "特休假需先在系統填寫假單……[1]。",
    "is_user": false,
    "created_at": "2026-09-25T01:30:00",
    "context_used": null,
    "model_name": "gpt-6-sol",
    "reasoning_effort": null,
    "attachments": [],
    "sources": ["員工手冊.pdf"],
    "sources_detail": [...],
    "research_trace": [...]
  }
]
```

A message's `sources`, `sources_detail`, `research_trace`, `plan`, `files`, and `attachments` are parsed from the `context_used` database column; `context_used` in the response is always `null` (the raw value may hold image attachments' base64 and is not repeated). A user message's `attachments` keep the fields sent with it, and `content` holds the text extracted from the attachment (at most 50,000 characters each); attachments saved as conversation files carry `file_id` instead of `data_url`, while images and attachments of messages from earlier versions still carry `data_url`. An assistant message's `files` holds that answer's `file` events (`null` when there are none); the events stay even after a file is deleted, so the list in [2.10](#210-get-apichatconversationsconversation_idfiles) is authoritative. `reasoning_effort` is not stored and is always `null`.

### 2.8 DELETE /api/chat/conversations/{conversation_id}

Delete one of your conversations with all its messages and conversation files.

**Response**: `200 OK` `{"message": "對話已刪除"}`; `404` when not found.

### 2.9 POST /api/chat/approvals/{approval_id}

Approve or deny a tool call the agent is waiting on. Custom API tools and MCP servers carry a `requires_approval` flag (see [Tool object](#tool-object) and [Server object](#server-object)); when the agent wants to call such a tool, the `POST /api/chat/send` stream first sends an `approval_required` event and pauses until the user answers through this endpoint, then sends `approval_resolved`. See [ADR-0006](adr/0006-tool-call-approval_en.md) for the rationale.

**Request body**: `{"approved": true, "remember": false}` (`approved` `false` denies; `remember` is optional, and `true` with an approval means the same tool is not asked about again during this question)

**Response**: `200 OK` `{"approval_id": "…", "approved": true, "remember": false}`

| Status | When |
|---|---|
| `404` | `找不到待核准的工具呼叫，可能已逾時或已處理` ("no pending tool call; it may have timed out or been handled"): the `approval_id` is unknown, already handled, timed out, or was not created by a stream the signed-in user started |

- Only the asking user can answer their own items; admins cannot approve on their behalf.
- No answer within 300 seconds counts as a denial; when the user interrupts the stream, the pending item is cancelled with it.
- On a denial or timeout the tool does not run, and the agent receives a "not approved by the user" tool result and answers from what it already has.
- When no user can approve (a non-interactive run), tools that need approval never run.
- `delete_conversation_file` always needs approval, and a skill's `allowed-tools` cannot waive it; on a denial the file is not deleted.
- `run_skill_script` needs approval by default (`target` is `本機指令 <interpreter>`, "local command"); when a skill's `allowed-tools` lists `run_skill_script`, that skill's scripts no longer ask for approval for the rest of the question once the skill is activated. `read_mcp_resource` and `get_mcp_prompt` follow that MCP server's `requires_approval`.
- After a skill is activated, the tool names in its `allowed-tools` no longer ask for approval for the rest of that question (except `delete_conversation_file`; see [Skill object](#skill-object)).
- `remember` lasts only for the same question (the same stream); the next question asks again. `run_skill_script` is remembered per skill, and `delete_conversation_file` is never remembered and always needs approval.
- Pending items live in the backend process's memory and are lost when the backend restarts.

### 2.10 GET /api/chat/conversations/{conversation_id}/files

The files in a conversation: document attachments the user uploaded and files the research assistant created or edited with the file tools, in order of creation. Returns `404` `找不到該對話` (conversation not found) when the conversation does not exist or is not yours.

```json
{
  "files": [
    {"id": 5, "filename": "採購合約.docx", "media_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "size_bytes": 36768, "origin": "user", "version": 1, "parent_id": null, "created_at": "2026-11-08T14:45:09.716075"},
    {"id": 6, "filename": "採購合約 v2.docx", "media_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "size_bytes": 36768, "origin": "assistant", "version": 2, "parent_id": 5, "created_at": "2026-11-08T14:45:51.204117"}
  ]
}
```

| Field | Description |
|---|---|
| `origin` | `user` for an attachment the user uploaded, `assistant` for a file the research assistant created or edited |
| `version`, `parent_id` | The research assistant always saves an edit as a new version: `parent_id` is the file it was edited from, `version` increases within the same series, and ` v<n>` is added to the file name; the original file is unchanged |

The research assistant can create `.md`, `.txt`, `.csv`, `.json`, `.html`, `.docx`, `.xlsx`, `.pptx`, and `.pdf` files and edit them by replacing text (text files, `.docx`, `.pptx`), changing cells (`.xlsx`), or rewriting the whole file; a PDF can only be rewritten whole. See [Architecture: conversation files](architecture_en.md#conversation-files) for how each format is handled and its limits. A file is at most 15 MiB, a conversation holds at most 100 files, and they share each user's 200 MiB of storage with attachments.

### 2.11 GET /api/chat/files/{file_id}

Download one of your conversation files. The response body is the file content, with these headers:

| Header | Value |
|---|---|
| `Content-Type` | Chosen from an allowlist by extension; `.html`, `.htm`, `.css`, `.js`, `.ts`, and `.py` are always `text/plain; charset=utf-8`, and extensions not on the list get `application/octet-stream` |
| `Content-Disposition` | `attachment`, with non-ASCII file names encoded as `filename*=UTF-8''…` |
| `Cache-Control` | `private, no-store` |
| `X-Content-Type-Options` | `nosniff` |

Returns `404` `找不到這個檔案` (file not found) when the file does not exist or is not yours.

### 2.12 DELETE /api/chat/files/{file_id}

Delete one of your conversation files; other versions in the same series are not affected. The research assistant must get approval to delete a file (see [2.9](#29-post-apichatapprovalsapproval_id)); users deleting their own files through this endpoint need none.

**Response**: `200 OK` `{"file": {…}}` (the deleted file object); `404` `找不到這個檔案` (file not found) when the file does not exist or is not yours.

### 2.13 GET /api/chat/files/{file_id}/preview

Get the preview content of one of your conversation files. The backend converts the file into structured JSON and the frontend lays it out by `type`, never inserting file content into the page as HTML; returns `404` `找不到這個檔案` (file not found) when the file does not exist or is not yours.

| `type` | Formats | Other fields |
|---|---|---|
| `pages` | `.pdf` | `page_count`; each page's image is fetched with [2.14](#214-get-apichatfilesfile_idpagespage) |
| `document` | `.docx` | `blocks`: `heading` (`level`, `runs`), `paragraph` (`runs`), `list_item` (`ordered`, `level`, `runs`), `table` (`rows`, `truncated`), where `runs` are `{text, bold, italic}`; `truncated` |
| `sheets` | `.xlsx`, `.csv` | `sheets`: `{name, rows, truncated}`, with every cell converted to text (formulas show their computed result, or a blank when there is no cached result) |
| `slides` | `.pptx` | `slides`: `{number, title, items, notes, images}`, where `items` are `{type: "text", level, text}` or tables and `images` is the number of images on the slide (the preview does not include images); `truncated` |
| `markdown`, `text` | `.md`, text files, and other files that can be decoded as text | `text`, `truncated` |
| `html` | `.html`, `.htm` | `text` (the source, read as UTF-8, with undecodable bytes shown as `�`) and `truncated`; for the rendered page, get the URL of the isolated preview with [2.15](#215-post-apichatfilesfile_idview-token) |
| `unsupported` | Other binary files, and damaged or password-protected files | `reason` |

Text is limited to 200,000 characters, tables to 500 rows and 50 columns, and documents and presentations to 5,000 blocks; beyond these, `truncated` is `true`. Office files use the same decompression and XML budget as chat attachments, and parsing shares the limit of 2 files parsed at once across the whole process with chat attachments and the conversation file tools.

### 2.14 GET /api/chat/files/{file_id}/pages/{page}

Render page `page` (counting from 1) of one of your PDF conversation files as a PNG, with `Cache-Control: private, no-store`. Pages are rendered at 120 dpi with the longest side at most 2,000 pixels. Returns `404` when the file is not a PDF, the page number is out of range, or the file does not exist or is not yours.

### 2.15 POST /api/chat/files/{file_id}/view-token

Get a short-lived preview token for one of your web page files (`.html`, `.htm`); the response is `{"token": "…", "expires_in": 300}`. Other formats return `400` `只有網頁檔（.html）可以預覽成網頁` ("only web page files (.html) can be previewed as web pages"). The token is encrypted with `TOOL_SECRETS_KEY`, is valid only for this file and this user, and expires after 5 minutes.

### 2.16 GET /api/chat/files/{file_id}/view

Open a web page file with `?token=`, for the frontend's `<iframe sandbox="allow-scripts">`; no `Authorization` header is needed. A token that is invalid, expired, or for another file, or a deactivated account, returns `403` `預覽連結無效或已過期，請重新開啟預覽` ("the preview link is invalid or has expired; open the preview again"). The response is `text/html` with these headers:

| Header | Value |
|---|---|
| `Content-Security-Policy` | `sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:; base-uri 'none'; form-action 'none'; frame-ancestors 'self' <ALLOWED_ORIGINS>` |
| `Cache-Control` | `private, no-store` |
| `Referrer-Policy` | `no-referrer` |

The page runs in its own opaque origin: scripts work, but they cannot read AskMiao's cookies or `localStorage`, make network requests, submit forms, or load external resources. This response carries `frame-ancestors`, so it is sent without `X-Frame-Options: DENY`; all other responses still carry it.

### 2.17 POST /api/chat/questions/{question_id}

Answer a question the research assistant asked in agent mode. When the model calls `ask_user` in agent mode, the `POST /api/chat/send` stream first sends a `question` event and pauses until the user answers through this endpoint, then sends `question_resolved`; see [Architecture: Agent mode](architecture_en.md#agent-mode).

**Request body**: `{"answer": "國外出差"}`, at most 2,000 characters; surrounding whitespace is trimmed first

**Response**: `200 OK` `{"question_id": "…", "answered": true}`

| Status | When |
|---|---|
| `404` | `找不到等待回答的問題，可能已逾時或已回答` ("no question waiting for an answer; it may have timed out or been answered"): the `question_id` is unknown, already answered, timed out, belongs to an approval item, or was not created by a stream the signed-in user started |
| `422` | The answer is blank or longer than 2,000 characters |

- Only the asking user can answer; admins cannot answer on their behalf, and question and approval IDs are not interchangeable.
- With no answer within 300 seconds, the research assistant gets a "the user did not answer" result, carries on with what it has, and states its assumptions in the report; when the user interrupts the stream, the pending question is cancelled with it.
- The answer reaches the model as the user's own words, not wrapped as untrusted data; whole URLs in it may be read with `web_fetch`.
- Pending questions live in the backend process's memory and are lost when the backend restarts.

### 2.18 GET, PUT /api/chat/instructions

Read or set your own personal instructions. They apply only to your own questions and follow the system prompt in both modes; where they conflict with the organization instructions (see [8.7](#87-organization-instructions)), the organization instructions win. See [Architecture: Long-term instructions](architecture_en.md#long-term-instructions).

- `GET`: `200 OK` `{"content": "…"}`, an empty string when nothing is set.
- `PUT`: body `{"content": "…"}`, at most 4,000 characters (longer returns `422`); surrounding whitespace is trimmed, and empty content clears them. Returns the stored `{"content": "…"}`.
- Personal instructions are deleted with the account.

---

## 3. API connections `/api/llm-connections`

The account's own personal connections (sign-in required). Connection object:

| Field | Description |
|---|---|
| `id`, `name`, `provider`, `api_base`, `models` | Connection ID, name, provider (`openai`, `anthropic`, `gemini`, `foundry`, `ollama`, `vllm`), API address, model list |
| `max_output_tokens` | Output token limit (used by Claude and vLLM), `null` when unset |
| `has_api_key` | Whether a key is stored; the key itself is never returned |
| `scope` | `personal` or `shared` |
| `created_at`, `updated_at` | When the connection was created and last updated |
| `allowed_user_ids` | Only in [8.5](#85-shared-api-connections) responses; `null` means all accounts |

- `GET /api/llm-connections/providers`: `{"providers": [{provider, label, api_base, models, requires_api_key, uses_max_output_tokens}]}`, used by the frontend to prefill new connections.
- `GET /api/llm-connections`: `{"personal": [connection objects], "shared": [same shape as 2.2]}`.
- `POST /api/llm-connections`: body with `name`, `provider`, `api_base`, `api_key` (optional), `models`, `max_output_tokens` (optional); returns `201` with the connection object.
- `PUT /api/llm-connections/{connection_id}`: updates only the fields sent; setting `name`, `provider`, `api_base`, or `models` to `null` returns `400` `這些欄位不可設為空值：<fields>` ("these fields cannot be null"). A missing (or `null`) `api_key` keeps the stored key, and an empty string returns `422`; but changing `provider` or `api_base` without a new key clears the stored key, so providers that need a key then return `400` `這個供應商需要 API 金鑰；變更供應商或 API 位址後不會沿用原本的金鑰，請重新輸入` ("this provider needs an API key; the old key is not kept after the provider or API address changes, enter it again"). Someone else's connection returns `404`.
- `DELETE /api/llm-connections/{connection_id}`: deletes the connection and its key.
- `POST /api/llm-connections/{connection_id}/test`: body `{"model_name": "gpt-6-sol"}`; sends one short message with that model and returns `{"ok": true, "reply": "OK"}`, or `{"ok": false, "error": "reason"}` (still status `200`) when it fails. A connection that does not exist or that the caller may not test returns `404` `找不到這個 API 連線` ("connection not found"), and a `model_name` missing from the connection's model list returns `400` `這個 API 連線沒有提供此模型` ("model not offered by this connection"). A vLLM connection also sends one test tool to check that the server has tool calling turned on.
- `POST /api/llm-connections/discover-models`: body with `provider` and `api_base`, plus `api_key` or `connection_id` (reuses that connection's stored key only when both `provider` and `api_base` match the connection, and otherwise queries without a key; owner only for personal connections, admins only for shared ones, and a connection that does not exist or is not permitted returns `404` `找不到這個 API 連線`, "connection not found"). Returns `{"models": [...]}` (sorted, at most 500) or `400` with the reason. It queries the OpenAI-compatible `{api_base}/models`, Gemini's `/v1beta/openai/models`, Claude's Models API, or Ollama's `/api/tags`; Foundry cannot list deployments and returns `400`. A member's query can likewise only reach public addresses; the timeout is `LLM_TAGS_TIMEOUT`.

Saving checks that Anthropic, Gemini, and Foundry have a key; that Claude deployments on Foundry have `max_output_tokens` and use a `*.services.ai.azure.com` endpoint; and that a member's `api_base` resolves to a public address. Failures return `400` with the reason; malformed fields return `422`.

---

## 4. Knowledge-base documents `/api/documents`

> Every endpoint in this module requires **admin** access.

### 4.1 POST /api/documents/upload

Upload documents to the knowledge base. Each file goes through: name and extension checks → size check → text extraction (blank or garbled PDF pages are OCR'd by a vision model) → duplicate check → AI summary → saved to `documents` → chunked into `rag_chunks`, FAISS, and BM25.

**Request**: `multipart/form-data` with the field name `file`, repeatable, up to 10 files per request.

- Supported extensions: `.txt`, `.md`, `.markdown`, `.pdf`, `.docx`, `.pptx`, `.xlsx`, `.csv`, `.json`, `.jsonl`, `.yaml`, `.yml`, `.xml`, `.html`, `.htm`, `.log`, `.py`, `.js`, `.ts`, `.tsx`, `.jsx`, `.java`, `.cpp`, `.c`, `.sql`, `.sh`, `.ini`, `.env`, `.png`, `.jpg`, `.jpeg`, `.webp`. Images are turned into text by the OCR system model.
- Per-file limit: `MAX_FILE_SIZE_MB` (10 MB in the template). The whole request body may be 10 × `MAX_FILE_SIZE_MB` MiB + 1 MiB, but only with a valid access token whose `is_admin` claim is `true` (1 MiB otherwise); larger bodies get `413`. The limit is chosen from the token's claims before the request is parsed; admin status itself still comes from the database, so an account that has lost admin rights gets `403`.
- A `.docx`, `.pptx`, or `.xlsx` whose total uncompressed size exceeds 200 MiB, that contains more than 10,000 files, or that compresses more than 100:1 (checked for each member and for the whole file once they exceed 10 MiB uncompressed) is rejected before parsing; scanned PDF pages are rasterized at no more than 25 MP each.
- Spaces in file names become underscores; a name already used by a file in the upload directory or by an existing document (including one whose original file is missing) gets a `_1`, `_2`, … suffix; names containing `/`, `\`, `..`, `<`, `>`, `:`, `"`, `|`, `?`, or `*`, or longer than 255 bytes in UTF-8, are rejected.
- A file whose extracted text (with surrounding whitespace removed) is identical to an existing document's is a duplicate and is not stored again.
- A file that cannot be stored gets `400` with the reason in `detail` (in Chinese), such as exceeding an extraction limit, an invalid Office file, no extractable text (including a PDF whose every page is an image while OCR is not configured or fails), an image uploaded while no OCR system model is set, or a broken image or failed OCR, or a password-protected PDF; a file whose header does not match its declared type only gets `安全驗證失敗: 上傳的檔案未通過安全檢查` (security check failed).
- A file hit by an unexpected error gets `http_status: 500` with `detail` `檔案處理錯誤: 內部錯誤，請聯絡系統管理員` (during text extraction) or `內部錯誤，處理失敗。請聯絡系統管理員。` (in any other step), both meaning "internal error, contact the administrator", and no error code.
- Chunking: JSON, JSONL, YAML, CSV, XLSX, and JS declarations are parsed into structured records that become one chunk each, with long records split into parts; Q&A in other formats becomes one chunk per pair; everything else is split recursively by `CHUNK_SIZE` / `CHUNK_OVERLAP`. The record format is described in [Architecture](architecture_en.md#structured-data).

**Response**: `200 OK` with one result per file; `http_status` reports each file's outcome. In a successful item, `qa_pairs` is the number of Q&A pairs, `record_count` the number of structured records, and `warning` explains when a structured format failed to parse or exceeded the parse limit and was handled as plain text, and is `null` otherwise:

```json
{
  "results": [
    {
      "filename": "員工手冊.pdf",
      "status": "success",
      "document_id": 101,
      "content_length": 28460,
      "content_type": "application/pdf",
      "qa_detected": false,
      "qa_pairs": 0,
      "record_count": 0,
      "warning": null,
      "http_status": 201
    },
    {
      "filename": "posts.json",
      "status": "success",
      "document_id": 102,
      "content_length": 5120,
      "content_type": "application/json",
      "qa_detected": false,
      "qa_pairs": 0,
      "record_count": 42,
      "warning": null,
      "http_status": 201
    },
    {
      "filename": "重複文件.txt",
      "status": "duplicate",
      "detail": "內容已存在",
      "existing_document_id": 88,
      "http_status": 409
    },
    {
      "filename": "setup.exe",
      "status": "failed",
      "detail": "檔名驗證失敗: 無效的檔名或不允許的副檔名",
      "http_status": 400
    }
  ]
}
```

A request without a `file` field returns `422` as a whole (field validation failed), and one with more than 10 files returns `400` `單次最多只能上傳 10 個檔案` ("at most 10 files per upload").

### 4.2 GET /api/documents/

List every document (`id`, `filename`, `file_type`, `description`, `uploaded_by`, `created_at`, `is_processed`). The full extracted text is not included, and no summaries are generated during this request; give a document without a summary one with 4.3, or let an index rebuild fill it in.

### 4.3 POST /api/documents/{document_id}/regenerate-summary

Regenerate the AI outline and summary.

```json
{
  "message": "文件大綱與摘要重新生成成功",
  "document_id": 101,
  "description": "本文件說明差勤與請假制度……"
}
```

### 4.4 PUT /api/documents/{document_id}/summary

Edit the summary. **Request body**: `{"description": "Custom summary"}`; **response**: `{"message": "文件大綱更新成功", "document_id": 101, "description": "Custom summary"}`.

### 4.5 DELETE /api/documents/{document_id}

Delete a document: delete the database record first, then remove its chunks, vectors, and BM25 entries, and finally delete the uploaded file. An index write in progress checks, while holding the lock, that the document still exists, so chunks of a deleted document are never written back.

**Response**: `200 OK` `{"message": "文件刪除成功"}`; `404` `文件不存在` (document not found). If the database record is deleted but removing it from the indexes fails, it returns `500`, and the leftover chunks are removed by the reconciliation at the next startup.

### 4.6 POST /api/documents/rebuild-index

Rebuild the index from the documents in the database: every document is re-extracted (from the uploaded file when it still exists, overwriting `documents.content`) and re-chunked and re-embedded with the current settings; documents without a summary get an AI summary, and the new chunks then replace that document's old ones; existing summaries, including hand-edited ones, are kept. Other documents stay searchable during the rebuild; only the document whose chunks are being replaced is briefly missing. A document that fails is listed in `failed_documents` (`document_id`, `filename`), and `message` mentions how many failed: a document that fails before its old chunks are removed (text extraction, summary, chunking) keeps them, while one that fails while writing the new chunks after they are removed cannot be found until it is rebuilt again; a second call while one is running returns `409` `索引重建正在進行中，請等待完成後再試` (a rebuild is already running). A document whose uploaded file is gone is chunked from the stored content as plain text and listed in `missing_source_files`; re-upload it. Run it once after upgrading from 2.x; it takes longer the more documents you have.

```json
{
  "message": "索引重建成功（已用新設定重新切塊，並替缺少摘要的文件生成 AI 智慧大綱）",
  "document_count": 6,
  "chunk_count": 214,
  "qa_pairs_detected": 0,
  "records_detected": 42,
  "missing_source_files": [],
  "failed_documents": [],
  "chunk_size": 300,
  "chunk_overlap": 100,
  "timestamp": "2026-09-25T10:00:00.000000"
}
```

With no documents in the database it returns `{"message": "索引重建完成（沒有文件）", "document_count": 0, "chunk_count": 0, "qa_pairs_detected": 0, "records_detected": 0, "missing_source_files": [], "failed_documents": [], "timestamp": "..."}`.

### 4.7 GET /api/documents/{document_id}/preview

Requires admin access. Preview a knowledge-base document's original file in the same format as [2.13](#213-get-apichatfilesfile_idpreview), except that web page files are shown as source code (`text`) with no isolated preview. When the original file is not in `UPLOAD_DIR`, the text extracted into the database is returned instead: `{"type": "text", "text": "…", "truncated": false, "notice": "伺服器上找不到原始檔，以下是擷取出的文字"}` (`notice`: "the original file is not on the server; below is the extracted text"). Office files use the same parsing budget as admin uploads. Returns `404` `找不到這份文件` (document not found) when the document does not exist.

### 4.8 GET /api/documents/{document_id}/pages/{page}

Requires admin access. Render page `page` of a PDF document as a PNG, following the same rules as [2.14](#214-get-apichatfilesfile_idpagespage); returns `404` `伺服器上找不到原始檔` (original file not found on the server) when the original file is missing.

### 4.9 GET /api/documents/upload-limits

Requires admin access. Returns the per-file upload limit as `{"max_file_size_mb": 25}`, taken from `MAX_FILE_SIZE_MB`. The frontend shows it and rejects files that are too large when they are picked; the server still checks in [4.1](#41-post-apidocumentsupload).

---

## 5. Custom API tools `/api/api-tools`

Register external HTTP APIs as tools the agent can call. Enabled tools are loaded whenever tool definitions are assembled, so changes need no restart.

> Every endpoint in this module, including reads, requires **admin** access: tools are shared by every user's agent and call external APIs with the configured credentials (stored encrypted and shown as `••••••••` in responses). See [ADR-0004](adr/0004-tool-admin-permissions-and-subprocess-isolation_en.md).

### Tool object

| Field | Type | Description |
|---|---|---|
| `id` | integer | Tool ID |
| `name` | string | Unique name the model calls (letters, digits, and underscores, up to 64 characters) |
| `display_name` | string | Display name |
| `description` | string | Purpose; it affects whether the model calls the tool |
| `category` | string | Category, `custom_api` by default |
| `method` | string | HTTP method; any HTTP token works (for example OpenAPI 3.2's `QUERY` or a `PURGE` from `additionalOperations`); Arazzo workflow tools use `WORKFLOW` |
| `url` | string | Full request URL, with path parameters written as `{name}` |
| `base_url` / `path` | string | Base URL and path, combined when `url` is empty |
| `headers` | object | Fixed request headers; responses show every header value as `••••••••` except `Accept`, `Accept-Encoding`, `Accept-Language`, `Cache-Control`, `Content-Type`, and `User-Agent` |
| `auth_type` | string | `none`, `bearer`, `api_key`, `basic`, or `oauth2_client_credentials`; other values return `422` |
| `auth_config` | object | Auth settings; see the table below. `token`, `key_value`, `password`, and `client_secret` are shown as `••••••••` in responses |
| `body_content_type` | string | Media type of the request body, such as `application/json` (default), `application/merge-patch+json`, `application/x-www-form-urlencoded`, `multipart/form-data`, `application/xml`, or `text/plain`; anything not in `type/subtype` form returns `422` |
| `parameters_schema` | object | JSON Schema of the parameters, used as the `parameters` the model sees; calls accept only the parameters declared in its `properties` |
| `request_body_schema` | object | Request body structure; when it has `properties`, it is also used to check the fields of `request_body` |
| `param_locations` | object | Where each parameter goes: `path`, `query`, `querystring`, `header`, `cookie`, or `body` |
| `param_styles` | object | How each parameter is serialized (generated on import): `name` (the name actually sent, used when the argument was renamed to avoid a clash), `in`, `style`, `explode`, `allow_reserved`, `content_type` (parameters or body fields serialized as a media type), and `whole` (a `request_body` that replaces the whole body); the `$body` key can carry the XML root element name `xml_root`. Without it, OpenAPI defaults apply per location |
| `workflow_definition` | object | Arazzo workflow tools only: the workflows, steps, and resolved operations parsed on import; see [5.10](#510-arazzo-workflow-tools) |
| `response_mapping` | string | Reserved, currently unused |
| `is_enabled` | boolean | Whether the tool is enabled |
| `requires_approval` | boolean | Whether the asking user must approve in the chat before the agent calls it (see [2.9](#29-post-apichatapprovalsapproval_id)). When omitted on create or import it follows the method: `false` for `GET`, `HEAD`, and `OPTIONS`, `true` for everything else |
| `timeout` | integer | Timeout in seconds, 15 by default |
| `spec_version` | string | Source spec version: `swagger_2.0`, `openapi_3.0`, `openapi_3.1`, `openapi_3.2`, `arazzo_1.0`, `arazzo_1.1`, or `manual` for hand-made tools |
| `created_at` / `updated_at` | string | Timestamps |
| `credentials_unreadable` | boolean | Responses only: `true` when `headers` or `auth_config` cannot be decrypted with the current `TOOL_SECRETS_KEY`; the unreadable field is returned as `null` and must be entered again |

| `auth_type` | `auth_config` fields |
|---|---|
| `bearer` | `token` |
| `api_key` | `key_name` (default `X-API-Key`), `key_value`, `key_in` (`header`, `query`, or `cookie`) |
| `basic` | `username`, `password` |
| `oauth2_client_credentials` | `token_url`, `client_id`, `client_secret`, `scope`, `client_auth` (`basic` sends the client credentials with HTTP Basic, `post` puts them in the form body) |

**OAuth2 client credentials**: before the call, the backend POSTs a form with `grant_type=client_credentials` (and `scope`) to `token_url` and sends the access token as `Authorization: Bearer`. The token is cached in the backend process until 30 seconds before `expires_in` (300 seconds when there is no `expires_in`); a `401` from the API drops the cached token, fetches a new one, and retries once. Token endpoint requests are SSRF-validated too, follow only same-origin redirects, and have a 15-second timeout and a 256 KiB response limit; if no token can be obtained the API is not called, `status_code` is `502`, and `error` carries only an error code. The access token and `client_secret` are replaced with `[已遮蔽]` wherever they appear in the result.

**Credential encryption and masking**: `headers` and `auth_config` are encrypted with `TOOL_SECRETS_KEY` (Fernet) before they reach the database, and at startup the backend encrypts rows that earlier versions stored in plaintext. Admin API responses show `••••••••` in place of secret values (empty values are not masked), so a credential cannot be read back through the API once saved. On update, a `headers` or `auth_config` you send replaces the whole field, and keys whose value is still `••••••••` keep their stored value; if such a key has no stored value (including when the stored credentials cannot be decrypted), the API returns `400` `欄位 <name> 沒有已儲存的值，請輸入實際內容` ("field <name> has no stored value; enter the actual value"). After `TOOL_SECRETS_KEY` changes, stored credentials can no longer be decrypted (`credentials_unreadable` is `true`), and the tool cannot run until they are entered again: an agent call returns an error with an error ID, and the [test endpoint](#59-post-apiapi-toolstool_idtest) returns `400` `無法以目前的 TOOL_SECRETS_KEY 解密工具憑證，請重新輸入` ("stored tool credentials cannot be decrypted with the current TOOL_SECRETS_KEY; enter them again"); see [configuration reference: tool credential encryption](configuration_en.md#tool-credential-encryption) for the key and what it covers.

**Parameter assembly**: each parameter goes where `param_styles` (or, without it, `param_locations`) says, serialized by OpenAPI `style`/`explode`:

| Location | Default style | Supported styles and results (for `color`) |
|---|---|---|
| `path` | `simple` | `simple`: `blue,black`, objects `R,100,G,200` (`R=100,G=200` when exploded); `label`: `.blue`; `matrix`: `;color=blue`. Every value is percent-encoded (`/`, `?`, `#`, and `%` included), and `.` or `..` is always rejected |
| `query` | `form`, `explode: true` | `form`: arrays `color=blue&color=black` (`color=blue,black` unexploded), objects `R=100&G=200`; `spaceDelimited` (`%20`), `pipeDelimited` (`%7C`), `deepObject` (`color[R]=100`); `allow_reserved` keeps `:/?@!$'()*,;[]` unencoded; Swagger 2.0 `collectionFormat` maps `csv` to unexploded `form`, `ssv` to `spaceDelimited`, `pipes` to `pipeDelimited`, `tsv` to tab-separated, and `multi` to exploded `form` |
| `querystring` | — (OpenAPI 3.2) | The value is the whole query string: with `application/x-www-form-urlencoded` an object is expanded field by field, other media types are encoded as one piece; it cannot be combined with fixed query parameters in the tool URL |
| `header` | `simple` | Arrays `a,b`, objects `k,v` (`k=v` when exploded); parameters cannot set `Authorization`, `Content-Type`, `Accept`, `Cookie`, `Host`, `Content-Length`, or an admin-configured header, which returns `400` |
| `cookie` | `form`, `explode: true` | Merged with an admin-configured `Cookie` header and a `key_in: cookie` API key into one `Cookie` header (`name=value; …`); 3.2's `style: cookie` skips percent-encoding |
| `body` | — | Encoded by `body_content_type` |

Parameters described with `content` (a JSON-family `content_type`) are turned into compact JSON before encoding. Booleans are always sent as `true` / `false`, and `null` query parameters are left out.

The request body is encoded by `body_content_type`: the JSON family (`application/json`, `*/*+json`, and so on) is sent as compact JSON with the declared media type; `application/x-www-form-urlencoded` expands arrays and objects per the OpenAPI Encoding defaults (`form`, `explode: true`), sending a field as a JSON string when its `content_type` is JSON; `multipart/form-data` sends arrays as repeated parts with the same name and objects as `application/json` parts; XML media types turn objects into XML rooted at `xml_root` and send strings as is; `text/*` and other media types send the text. `GET`, `HEAD`, `OPTIONS`, and `TRACE` never send a body; other methods, `QUERY` and custom methods included, send one when there is a body. Parameters without a location go into the body for `POST`, `PUT`, and `PATCH` and into the query string for other methods. When `request_body` is marked `whole` (or is located in `body` with no `param_styles`), the `request_body` the model passes replaces the entire body, whether it is an object, array, string, or number.

**Only declared parameters**: every parameter the caller (the agent or the [5.9](#59-post-apiapi-toolstool_idtest) test) passes must be listed in `parameters_schema.properties`; otherwise no request is sent and the result's `status_code` is `400` (`工具參數無效：未宣告的參數 …`, "invalid tool parameters: undeclared parameter …"). A tool that declares no parameters accepts none. `request_body` must be declared as well, and when `request_body_schema` has `properties` and `additionalProperties` is not `true`, the fields of the `request_body` object must be listed there too; undeclared fields are reported as `request_body.<field>`.

**Fixed query parameters**: query parameters in the tool URL are fixed by the admin and cannot be overridden: if a parameter that would go into the query string has the same name as a fixed one, no request is sent and `status_code` is `400` (`工具參數無效：不可覆寫工具網址中固定的查詢參數 …`, "cannot override a fixed query parameter of the tool URL"). Because these values may be keys written into the URL, the `url` in the result shows the values of fixed query parameters and of a query-string API key as `[已遮蔽]`, and some failures return the URL without its query string.

**Path parameters and host**: after path parameters are substituted, the URL must keep the scheme, host, and port of the configured URL, or the request is not sent.

### 5.1 POST /api/api-tools/parse-spec

Parses an API description, passed as JSON / YAML text or a document URL. Supported formats:

| Format | Versions | Imported as |
|---|---|---|
| Swagger / OpenAPI | 2.0 | One tool per operation |
| OpenAPI | 3.0.0–3.0.4, 3.1.0–3.1.2, 3.2.0–3.2.1 | One tool per operation (including `trace` from 3.0 and 3.2's `query` and `additionalOperations`) |
| Overlay | 1.0, 1.1, 1.2 | Applied to the spec before importing (see `overlays` below) |
| Arazzo | 1.0, 1.1 | One tool per workflow; see [5.10](#510-arazzo-workflow-tools) |

Swagger 1.x, documents without a version, and OpenAPI 3.3 or later (including 4.x) return `400` with the supported versions.

| Field | Type | Required | Description |
|---|---|---|---|
| `spec_content_or_url` | string | Yes | The document text, or a URL starting with `http://` or `https://`. An Overlay with `extends` fetches the spec it points to and applies itself |
| `default_base_url` | string | No | Replaces the spec's top-level server; path- and operation-level `servers` still win |
| `overlays` | array | No | Overlay documents (text or URL, at most 10), applied in order before parsing; anything that is not an Overlay returns `400` |

**Fetching and references**: document URLs and external reference documents are SSRF-validated (every hop is pinned to the validated IP), with a 10 MB limit per download, 30 MB in total, a 15-second timeout, and at most 5 redirects. When imported by URL, external `$ref`s (such as `schemas/pet.yaml#/Pet` or a path item `$ref`) are resolved against the document location (3.2's `$self`) and downloaded, at most 20 documents; pasted text cannot resolve relative references, which are listed in `warnings`. JSON Schema `$id`, `$anchor`, and `$defs` references from 3.1 on are resolved. YAML documents must not use aliases (`*alias`), or the request returns `400`: aliases are expanded one by one in later processing, so a spec of a few KB can grow to hundreds of MB.

**Server URL**: the first entry of the operation-level, then path-level, then top-level `servers` (variables substituted with their `default`); relative URLs are completed from the document URL. A Swagger 2.0 spec without `host` takes the document URL's host, and without `schemes` its scheme (`https` preferred when listed). A URL that is still relative is listed in `warnings`.

**Response**: `200 OK` with the parsed endpoints only, never the raw spec

```json
{
  "status": "success",
  "data": {
    "kind": "openapi",
    "version": "openapi_3.2",
    "spec_version": "3.2.0",
    "title": "Pet Store",
    "description": "",
    "base_url": "https://api.example.com",
    "endpoints_count": 4,
    "warnings": ["webhooks（1 個）是 API 主動呼叫外部的回呼，不會匯入成工具"],
    "endpoints": [
      {
        "name": "get_pet_by_id",
        "display_name": "Find pet",
        "description": "Find pet",
        "long_description": "",
        "method": "GET",
        "path": "/pets/{petId}",
        "base_url": "https://api.example.com",
        "full_url": "https://api.example.com/pets/{petId}",
        "has_body": false,
        "body_content_type": "application/json",
        "auth_type": "api_key",
        "auth_config": {"key_name": "X-API-Key", "key_in": "header", "key_value": ""},
        "headers": {},
        "param_locations": {"petId": "path"},
        "param_styles": {"petId": {"name": "petId", "in": "path", "style": "simple", "explode": false, "allow_reserved": false}},
        "parameters_schema": {"type": "object", "properties": {"petId": {"type": "integer"}}, "required": ["petId"]},
        "function_definition": {"type": "function", "function": {"name": "get_pet_by_id", "...": "..."}},
        "operation_id": "getPetById",
        "tags": ["pets"],
        "deprecated": false,
        "spec_version": "openapi_3.2",
        "warnings": []
      }
    ]
  }
}
```

The tool name comes from `operationId` (lowercased, with non-alphanumerics turned into underscores); without one it is built from the method and path, such as `get_pets_petid`. Duplicate names within one spec get `_2`, `_3`, and so on.

**Parameters**: path-level and operation-level parameters are merged by name plus location, with the operation level overriding the path level (`required` included). Same-named parameters in different locations are all kept; later ones are renamed `<name>_<location>`, and `name` in `param_styles` records the name actually sent. Header parameters named `Accept`, `Content-Type`, or `Authorization` are ignored, as the spec requires. Parameters described with `content` use the schema of the first media type and record `content_type`. Deprecated parameters and endpoints are marked in their descriptions.

**Request body**: the media type is picked in this order: the JSON family (including `*/*` and `application/*`), `application/x-www-form-urlencoded`, `multipart/form-data`, `text/*`, XML, then anything else, and `body_content_type` keeps the actual media type (such as `application/merge-patch+json`). An object body with `properties` turns each field into a `body` parameter (renamed `<field>_body` when it clashes with another parameter), with the Encoding Object's `contentType`, `style`, and `explode` recorded in `param_styles`; any other body becomes one `request_body` parameter. 3.2's `components.mediaTypes` references and the `itemSchema` of sequential media types are resolved. Swagger 2.0 `in: body` takes its media type from `consumes`; `in: formData` uses `multipart/form-data` when there is a `type: file` parameter and `consumes` otherwise.

**Schema normalization**: schemas are turned into parameter schemas every provider accepts: `allOf` merges fields and required lists; a `oneOf`/`anyOf` of objects merges all fields, keeps only the fields every option requires, and names the options in the description, and a `discriminator` field becomes a required enum; a `type` array takes its first non-`null` type; `const` becomes a one-value `enum`; `prefixItems` becomes `items` by element type; `format`, numeric and length limits, `default`, `enum`, and `additionalProperties` are kept; `readOnly` fields are dropped from requests. From 3.1 on, keywords next to a `$ref` are merged in; 3.0 and 2.0 only keep a sibling `description`. Cycles on the same reference path, more than 200 references (`MAX_OPENAPI_SCHEMA_REFS`), or structures deeper than 32 levels are replaced with a description-only object.

**Auth**: taken from the endpoint's `security` (or the top-level `security`) and `securitySchemes` (2.0's `securityDefinitions`), filling in settings only and leaving credentials empty. When several requirements are allowed, a scheme that needs no manual step is preferred; `{}` (no auth) is used when nothing else works.

| Auth in the spec | `auth_type` | Notes |
|---|---|---|
| `apiKey` (`in` is `header`, `query`, or `cookie`) | `api_key` | `key_name`, `key_in` |
| `http` `basic`, 2.0 `basic` | `basic` | — |
| `http` `bearer` | `bearer` | — |
| `oauth2` `clientCredentials` flow, 2.0 `application` flow | `oauth2_client_credentials` | `token_url`, `scope` (the requirement's scopes), `client_auth` set to `basic` |
| `oauth2` `authorizationCode`, `implicit`, `password`, `deviceAuthorization` (2.0 `accessCode`), `openIdConnect` | `bearer` | These need user authorization, which AskMiao does not perform; `warnings` asks you to obtain an access token and enter it |
| A requirement that needs several schemes at once | The first scheme | Other API key headers or cookies go into `headers` with empty values to fill in after import; other combinations cannot be applied together and are listed in `warnings` |
| `mutualTLS`, other `http` schemes (such as `digest`) | `none` | Not supported; listed in `warnings` |

`warnings` (for the document and for each endpoint) lists what could not be imported fully, such as unresolvable references, relative server URLs, binary bodies that can only be sent as text, `webhooks`, and the auth cases above.

| Status | When |
|---|---|
| `400` | Invalid document (including YAML aliases), an unsupported version, an invalid Overlay action, or an unreachable URL (the message can be shown to users); an SSRF rejection only states that it was blocked plus an error code, with the full reason in the server log |
| `500` | Any other unexpected exception, with an error code only |

**Overlay**: `actions` run in order, with `target` as an RFC 9535 JSONPath (filters and the `length`, `count`, `match`, `search`, and `value` functions included). `update` merges into objects (same-named fields merged recursively, arrays concatenated, primitives replaced), appends to arrays, or replaces primitives; `remove: true` deletes the selected nodes and wins over `update`; 1.1's `copy` merges the single selected source node into the targets; `components.actions` can be reused with `$ref`. Selecting nothing succeeds; mismatched kinds, mixed node kinds, or removing the whole document return `400`.

### 5.2 POST /api/api-tools/import

Bulk-import the endpoints selected from a parsed spec. Tools with the same name get the new URL, parameters, and body settings and keep their enabled state (a disabled tool is not re-enabled).

| Field | Type | Required | Description |
|---|---|---|---|
| `tools` | array | Yes | Endpoints with the parsed fields: `name`, `display_name`, `description`, `method`, `path`, `full_url` (required), plus optional `base_url`, `headers`, `auth_type`, `auth_config`, `body_content_type`, `parameters_schema`, `request_body_schema`, `param_locations`, `param_styles`, `workflow_definition`, `requires_approval` (workflows only), and `spec_version` |
| `global_base_url` | string | No | Used when an endpoint has no `base_url` |
| `global_headers` | object | No | Shared headers; an endpoint's own header of the same name wins |
| `global_auth_type` | string | No | Used when an endpoint's `auth_type` is empty or `none` |
| `global_auth_config` | object | No | Used as a whole when an endpoint's `auth_type` is empty or `none`; when the endpoint's `auth_type` equals `global_auth_type`, its non-empty values override the endpoint's `auth_config` |

An endpoint's declared auth wins: the Bearer token in the frontend import dialog only goes into endpoints that declare no auth or declare Bearer, and credentials for other auth types are entered by editing the tool with 5.6 after import. An `auth_type` or `body_content_type` outside the allowed values returns `422`.

Newly imported tools get `requires_approval` from their method (`true` for anything other than `GET`, `HEAD`, and `OPTIONS`); Arazzo workflows use the parsed `requires_approval` (`true` when any step uses a method other than `GET`, `HEAD`, or `OPTIONS`). When an existing tool is overwritten, a tool that required approval keeps requiring it, stored `headers` are kept and only headers this import sends with a value are added or overridden (including `global_headers`); with the same auth type, `auth_config` is overridden only by fields this import sends with a value, and with a different auth type the new settings apply only if the tool had no auth or this import sends a credential such as a key, otherwise the stored auth is kept. Empty keys never overwrite stored credentials. Change tools afterwards with 5.6.

```json
{
  "status": "success",
  "message": "成功匯入 4 個新工具，更新 1 個既有工具。",
  "imported": 4,
  "updated": 1
}
```

### 5.3 GET /api/api-tools

| Query parameter | Description |
|---|---|
| `category` | Filter by category |
| `is_enabled` | Filter by enabled state |
| `search` | Fuzzy match on `name`, `display_name`, `description`, and `url` |

**Response**: `{"status": "success", "total": 5, "tools": [tool object, ...]}`, newest ID first.

### 5.4 POST /api/api-tools

Create a tool manually. `name`, `display_name`, `description`, and `url` are required; the other fields follow the [tool object](#tool-object). `name` is normalized to letters, digits, and underscores.

**Response**: `{"status": "success", "message": "自訂 API 工具建立成功", "tool": {...}}`; a duplicate name returns `400` `已存在同名工具: <name>`.

### 5.5 GET /api/api-tools/{tool_id}

**Response**: `{"status": "success", "tool": {...}}`; `404` `找不到該自訂 API 工具` (tool not found).

### 5.6 PUT /api/api-tools/{tool_id}

Send only the fields you change (`name` cannot be changed). Changing `method` to anything other than `GET`, `HEAD`, or `OPTIONS` without also sending `requires_approval` sets `requires_approval` to `true`. A `headers` or `auth_config` you send replaces the whole field; keys whose value is `••••••••` keep their stored value, and a masked key with no stored value returns `400` (see [Tool object](#tool-object)). **Response**: `{"status": "success", "message": "自訂 API 工具更新成功", "tool": {...}}`.

### 5.7 PATCH /api/api-tools/{tool_id}/toggle

**Response**: `{"status": "success", "is_enabled": false, "message": "工具已停用"}`

### 5.8 DELETE /api/api-tools/{tool_id}

**Response**: `{"status": "success", "message": "自訂 API 工具已成功刪除"}`

### 5.9 POST /api/api-tools/{tool_id}/test

Send one real request with the given arguments.

**Request body**: `{"arguments": {"petId": 3}}`

```json
{
  "status": "success",
  "tool_name": "get_pet_by_id",
  "result": {
    "status_code": 200,
    "is_success": true,
    "duration_seconds": 0.42,
    "url": "https://api.example.com/pets/3",
    "data": {"id": 3, "name": "Miao"}
  }
}
```

- `data` is the parsed object for JSON responses and the first 4000 characters of text otherwise. If the upstream body exceeds 1 MiB, reading stops and `status_code` is `502`.
- Credentials injected into this request (header values, Bearer token, API key, Basic auth) are replaced with `[已遮蔽]` ("redacted") wherever they appear in `data` or `url`; in `url`, the values of a query-string API key and of the tool URL's fixed query parameters are masked too.
- The backend follows redirects itself, at most 5, and never reads the body of a redirect response. For `GET`, `HEAD`, and `OPTIONS`, a redirect to another origin (different scheme, host, or port) does not carry the admin-configured headers or the auth header; other methods follow only same-origin redirects and stop at a redirect to another origin, so the request body never goes to another domain; like exceeding the redirect limit, this returns `status_code: 400` with an `error` explaining why (`上游轉址未跟隨：…`).
- The whole call, including redirects and reading the response, has an overall deadline of the tool's `timeout` seconds; past it the call is aborted and `status_code` is `504` (`上游在 <timeout> 秒內沒有完成回應`, "the upstream did not finish responding within <timeout> seconds").
- The first request and every redirect are SSRF-validated again, with the connection pinned to the validated IP; a rejection reports `status_code` `403`, `is_success` `false`, an `error` that only states the SSRF rejection with an error code, and `error_id`; the full reason goes to the server log.
- An undeclared parameter, an invalid path parameter, a host mismatch after substitution, or an attempt to override a fixed query parameter of the tool URL stops the request before it is sent and reports `status_code` `400` with the reason in `error` (see [Tool object](#tool-object)).
- Other failures report `status_code` `500` with only `error` (including an error code) and `error_id`.
- Custom API tools, the MCP HTTP transport, and `web_fetch`'s direct fetches ignore the `HTTP_PROXY` and `HTTPS_PROXY` environment variables and always connect directly.
- Agent calls run the same code; when `requires_approval` is `true` they need the user's approval first, while this admin test endpoint does not.
- For an Arazzo workflow tool, `result` is `{"status_code": 200 or 502, "is_success", "duration_seconds", "workflow", "outputs", "steps": [{"workflow", "step", "status_code", "success", "url", "error"}], "error"}`; see 5.10. Undeclared parameters stop the workflow before any step runs, and `result` then has only `status_code` (`400`), `is_success`, `duration_seconds`, and `error`.

### 5.10 Arazzo workflow tools

Importing an Arazzo 1.0/1.1 document turns each workflow into one tool (named `workflow_<workflowId>`) whose parameters are the workflow `inputs` (JSON Schema 2020-12). Sources in `sourceDescriptions` with `type: openapi` are downloaded and parsed by the rules in 5.1 (relative URLs resolve against the Arazzo document URL); `asyncapi` and `arazzo` sources and AsyncAPI message steps are not supported, are listed in `warnings`, and make the steps that use them fail at run time.

Steps run in order, each through the same SSRF validation, redirect rules, response limits, and credential redaction as a plain tool, using the tool's `headers`, `auth_type`, and `auth_config` (taken from the first step's operation; steps with different auth are listed in `warnings`):

- **Step targets**: `operationId` (optionally prefixed with `$sourceDescriptions.<source>.`), `operationPath` (`{$sourceDescriptions.<source>.url}#/paths/~1…/<method>`), or a `workflowId` in the same document (a nested workflow, at most 5 levels deep).
- **Parameters and body**: workflow and step `parameters` are merged (the step wins, and `$components.parameters` can be reused with an overriding `value`), matched to the operation's parameters by name and location, and serialized with their style; runtime expressions and `{$…}` embeds in `requestBody.payload` are substituted, `replacements` (JSON Pointer or JSONPath) are applied, and the payload is sent as the whole body.
- **Runtime expressions**: `$url`, `$method`, `$statusCode`, `$self`, `$request.header|query|path|body`, `$response.header|body` (with an optional `#/JSON Pointer`), `$inputs`, `$outputs`, `$steps.<id>.outputs`, `$workflows.<id>.inputs|outputs`, `$sourceDescriptions.<source>.url`, and `$components.<kind>.<name>`; Selector Objects support `jsonpath` and `jsonpointer`.
- **Success criteria**: a step succeeds when every `successCriteria` entry holds, or on a 2xx status when there are none. `simple` conditions support `== != < <= > >= ! && || ()` plus `[n]` and `.field`, with case-insensitive string comparison; `regex` matches the first 20,000 characters of the context; `jsonpath` queries the context with RFC 9535 and holds when the result is non-empty; `xpath` is not supported and never holds.
- **Next actions**: `onSuccess`/`onFailure` (falling back to the workflow's `successActions`/`failureActions`) use the first action whose criteria hold: `end` stops, `goto` jumps to a step or runs another workflow, and `retry` waits `retryAfter` seconds (a numeric `Retry-After` response header wins, capped at 30 seconds) and retries, at most `retryLimit` times (default 1), after which the next action is considered. A failure with no usable action fails the workflow.
- **Limits**: at most 50 step runs per execution (retries and `goto` included, which stops loops) and 300 seconds in total; a step's `timeout` (milliseconds) replaces the tool timeout.
- **Output**: a successful run returns the workflow `outputs`; `steps` lists every step call in order, and `dependsOn` workflows run first.

The approval card lists every step's method and host, for example `Arazzo 工作流程：GET api.example.com、POST api.example.com`.

---

## 6. MCP servers `/api/mcp`

Manage Model Context Protocol servers. The client speaks MCP `2026-07-28` first: every JSON-RPC request carries `io.modelcontextprotocol/protocolVersion`, `io.modelcontextprotocol/clientInfo` (`AskMiao-MCP-Client` with the backend version), and `io.modelcontextprotocol/clientCapabilities` (an empty object; elicitation, sampling, and roots are not supported) in `_meta`, `server/discover` returns the server's supported versions and capabilities, and then `tools/list` (all pages are read by following `nextCursor`, at most 50) and `tools/call` follow; when the server declares `resources` or `prompts`, `resources/list` and `prompts/list` are read with the same paging, and `resources/read` and `prompts/get` use them. Servers that only support the `initialize` handshake (`2025-11-25`, `2025-06-18`, `2025-03-26`, `2024-11-05`) are handled with the handshake automatically (see "Protocol era detection" below). A response whose `resultType` is `input_required` counts as a failed call.

> Every endpoint in this module except the OAuth callback ([6.11](#611-get-apimcpoauthcallback)) and the Client ID Metadata Document ([6.13](#613-get-apimcpoauthclient-metadatajson)), including reads, requires **admin** access: `stdio` servers run the configured command on the host, and server settings include credentials such as environment variables and headers (stored encrypted and shown as `••••••••` in responses).

### Server object

| Field | Type | Description |
|---|---|---|
| `id` | integer | Server ID |
| `name` | string | Unique name (lowercased on creation), used in tool names `mcp_<name>_<tool>` |
| `display_name` / `description` | string | Display name and description |
| `transport_type` | string | `stdio`, or `http` / `sse` (both try Streamable HTTP first: JSON-RPC over POST with `Accept: application/json, text/event-stream`, accepting a JSON or SSE response; modern servers use no session, and sessions with legacy servers and the legacy HTTP+SSE transport are covered under "Protocol era detection" below) |
| `command` / `args` | string / array | Command and arguments for `stdio` |
| `env_vars` | object | Extra environment variables for the `stdio` subprocess; all are treated as credentials, so every value is shown as `••••••••` in responses |
| `url` / `headers` | string / object | Server URL and request headers for HTTP; `headers` are masked like a custom API tool's |
| `is_enabled` | boolean | Whether it is enabled; disabled servers do not provide tools to the agent |
| `requires_approval` | boolean | Whether the asking user must approve in the chat before the agent calls this server's tools (see [2.9](#29-post-apichatapprovalsapproval_id)); `true` when omitted on create, and admins can turn it off per server |
| `status` | string | `connected`, `disconnected`, or `error` |
| `last_error` | string | Why the latest discovery failed |
| `discovered_tools` | array | Cached tools from the latest discovery (the full definitions the server returned, including `title`, `inputSchema`, `outputSchema`, and `annotations`); tools whose names do not match `[A-Za-z0-9_.-]{1,128}`, whose `inputSchema` has a `$ref` outside the tool definition, or (HTTP transport) whose `x-mcp-header` breaks the rules are skipped |
| `discovered_resources` | array | Resources from the latest discovery (`uri`, `name`, `description`, `mimeType`), at most 200; items without a `uri` or with a `uri` longer than 2,048 characters are skipped |
| `discovered_prompts` | array | Prompts from the latest discovery (`name`, `description`, `arguments`), at most 200; prompts and arguments whose names do not match `[A-Za-z0-9_.-]{1,128}` are skipped |
| `protocol_version` | string | The MCP protocol version negotiated by the latest discovery (such as `2026-07-28`, or a legacy `2025-06-18`); tool calls reuse it and renegotiate automatically when it no longer works. Cleared when the transport, command, arguments, or URL change |
| `oauth_authorized` | boolean | Responses only: whether OAuth tokens are stored (see [6.10](#610-post-apimcpserversserver_idoauthstart)) |
| `oauth_client` | object | The admin-entered OAuth client (`client_id`, `client_secret`, `scope`), with `client_secret` shown as `••••••••`; `null` when none was entered (or dynamic registration is used) |
| `timeout` | integer | Connect and call timeout in seconds, 30 by default |
| `created_at` / `updated_at` | string | Timestamps |
| `credentials_unreadable` | boolean | Responses only: `true` when `env_vars`, `headers`, or the OAuth settings cannot be decrypted with the current `TOOL_SECRETS_KEY`; the unreadable field is returned as `null` and must be entered again |

Resource and prompt descriptions are truncated to 500 characters; the lists are empty when the server does not declare the capability or listing fails (only the server log records it). The agent uses them through `read_mcp_resource` and `get_mcp_prompt` (see [2.3](#23-get-apichattools)): the tool descriptions list each server's items, at most 8,000 characters in total (`MAX_MCP_CATALOG_CHARS`), and servers that do not fit are left out with a warning in the log; only listed `uri` values and prompt names are accepted, and anything else is refused without contacting the server. Results are wrapped as untrusted like MCP tool results, and approval follows the server's `requires_approval`.

`env_vars` and `headers` are encrypted, masked, and updated like [custom API tool credentials](#tool-object): on update, keys whose value is still `••••••••` keep their stored value, and a masked key with no stored value returns `400`. While the credentials cannot be decrypted, the server cannot be connected to and its tools cannot be called until they are entered again; the discover and tool test endpoints return `400` `無法以目前的 TOOL_SECRETS_KEY 解密工具憑證，請重新輸入`.

**The `stdio` subprocess environment** inherits only essential system variables, plus `env_vars`: `APPDATA`, `HOMEDRIVE`, `HOMEPATH`, `LOCALAPPDATA`, `PATH`, `PATHEXT`, `PROCESSOR_ARCHITECTURE`, `SYSTEMDRIVE`, `SYSTEMROOT`, `TEMP`, `USERNAME`, and `USERPROFILE` on Windows; `HOME`, `LOGNAME`, `PATH`, `SHELL`, `TERM`, and `USER` elsewhere. Settings from the backend `.env` are never passed on.

**`stdio` subprocess lifetime**: each subprocess runs in its own process group (a new process group on Windows, a new session elsewhere), and closing it terminates the whole tree, including grandchildren started by `npx` or `uvx` (`taskkill /T /F` on Windows; `SIGTERM`, then `SIGKILL`, to the group elsewhere). Every discovery or tool call starts a subprocess; at most 4 run at once and the rest wait, failing once they have waited the server's `timeout` seconds. Each subprocess runs in a fresh, empty temporary directory that is deleted afterwards, so relative paths do not reach `.env` or `keys/` in the backend directory; it still runs under the backend's system account and can read any file that account can. stderr is drained continuously and goes only to the server log, and a single JSON-RPC message line may be at most 4 MiB.

**HTTP servers** are SSRF-validated on every request and redirect, with the connection pinned to the validated IP, so servers on loopback or intranet addresses are rejected; use `stdio` for local MCP servers. The backend follows redirects itself, only within the same origin (same scheme, host, and port), at most 5, and never reads the body of a redirect response; a redirect to another origin aborts the request, so admin-configured headers and the JSON-RPC body never go to another domain. Each JSON-RPC request, redirects included, has an overall deadline of the server's `timeout` seconds. One response may be at most 4 MiB, and error messages no longer include the peer's response body.

**Protocol era detection**: `stdio` probes with `server/discover` first; a `DiscoverResult` selects `2026-07-28`, an `UnsupportedProtocolVersionError` (`-32022`) selects a version from the server's list that AskMiao also supports, and any other error or no reply within 5 seconds falls back to the `initialize` handshake. HTTP first POSTs a modern `server/discover`; every request carries `MCP-Protocol-Version` and `Mcp-Method`, `tools/call`, `resources/read`, and `prompts/get` also carry `Mcp-Name` (encoded as `=?base64?…?=` when it has non-ASCII or control characters or leading or trailing whitespace), parameters marked `x-mcp-header` in the tool's `inputSchema` are mirrored as `Mcp-Param-{name}`, and a `HeaderMismatch` (`-32020`) reply re-reads the tool list and retries once; a `400`, `404`, or `405` whose body is not a modern JSON-RPC error falls back to `initialize` (with an `Mcp-Session-Id` session, re-initialized once on `404`, and ended with `DELETE`). When `initialize` also returns `400`, `404`, or `405`, the client opens a legacy HTTP+SSE stream with GET (`Accept: text/event-stream`), waits for the server's `endpoint` event, then POSTs JSON-RPC to that address and reads the responses from the SSE stream. The `endpoint` must be on the same origin as the SSE URL, or the connection is rejected; at most 4 MiB is read from the whole stream.

**OAuth tokens**: for an authorized server (see [6.10](#610-post-apimcpserversserver_idoauthstart)), HTTP requests carry `Authorization: Bearer <access token>`; within 60 seconds of expiry, or once when connecting gets `401`, the token is refreshed with the refresh token (sending `resource`). When discovery gets `401`, `last_error` says the server requires OAuth authorization; a `403` whose `WWW-Authenticate` says `error="insufficient_scope"` records its `scope`, `last_error` asks for re-authorization to get the extra permissions, and the next authorization requests them as well.

### 6.1 GET /api/mcp/presets

The built-in presets: `mcp_time` (time and time zones, an inline Python script) and `mcp_filesystem` (`npx -y @modelcontextprotocol/server-filesystem@2026.8.31 <absolute path of backend/mcp_filesystem_sandbox>`). The filesystem preset pins the package version and exposes only its dedicated sandbox directory (kept apart from `DATA_DIR`, which holds index metadata); calling this endpoint creates the directory. There is no web-fetch preset: outbound connections from a `stdio` subprocess are not bound by `web_fetch`'s SSRF checks, domain allowlist, or URL provenance rule.

**Response**: `{"status": "success", "presets": [...]}`

### 6.2 GET /api/mcp/servers

**Query parameter**: `is_enabled` (optional). **Response**: `{"status": "success", "total": 2, "servers": [server object, ...]}`, newest ID first.

### 6.3 POST /api/mcp/servers

Add a server; it connects and discovers tools right away.

| Field | Type | Required | Default |
|---|---|---|---|
| `name` | string | Yes | — |
| `display_name` | string | Yes | — |
| `description` | string | No | `null` |
| `transport_type` | string | No | `stdio` |
| `command` / `args` / `env_vars` | string / array / object | `command` for `stdio` | `null` |
| `url` / `headers` | string / object | `url` for HTTP | `null` |
| `is_enabled` | boolean | No | `true` |
| `requires_approval` | boolean | No | `true` |
| `timeout` | integer | No | `30` |
| `oauth_client` | object | No (used for HTTP) | `null`; `client_id`, `client_secret`, `scope`. `client_id` is required when the authorization server does not support dynamic registration |

**Response**: `{"status": "success", "message": "MCP 伺服器建立成功", "server": {...}}`. If discovery fails, the server is still created with `status` `error`, and `last_error` records only an error code; an SSRF rejection also says the SSRF guard rejected it, and its full reason likewise goes only to the server log. A duplicate name returns `400` `已存在同名 MCP 伺服器: <name>`.

### 6.4 GET /api/mcp/servers/{server_id}

**Response**: `{"status": "success", "server": {...}}`; `404` `找不到該 MCP 伺服器` (server not found).

### 6.5 PUT /api/mcp/servers/{server_id}

Send only the fields you change (`name` cannot be changed). An `env_vars` or `headers` you send replaces the whole field; keys whose value is `••••••••` keep their stored value, and a masked key with no stored value returns `400`. The `client_secret` in `oauth_client` can likewise stay `••••••••`; changing `url` or the admin-entered client clears the stored OAuth tokens, sending the same client keeps them, and an empty `client_id` removes the admin-entered client. Updating does not rediscover tools; call 6.7 afterwards. **Response**: `{"status": "success", "message": "MCP 伺服器設定更新成功", "server": {...}}`.

### 6.6 DELETE /api/mcp/servers/{server_id}

**Response**: `{"status": "success", "message": "MCP 伺服器已成功刪除"}`

### 6.7 POST /api/mcp/servers/{server_id}/discover

Reconnect and rediscover tools, resources, and prompts; the results are written to `discovered_tools`, `discovered_resources`, and `discovered_prompts`, and the negotiated protocol version to `protocol_version`. Tools whose names do not match `[A-Za-z0-9_.-]{1,128}`, whose `inputSchema` has a `$ref` outside the tool definition (schemas are never downloaded from the network), or whose `x-mcp-header` breaks the rules on the HTTP transport are skipped (only the server log records them): they appear neither in `tools` nor among the tools offered to the agent.

```json
{
  "status": "success",
  "message": "成功連線並探索到 1 項 MCP 工具、0 項 resource、0 項 prompt",
  "tools_count": 1,
  "tools": [{"name": "get_current_time", "title": "查詢目前時間", "description": "查詢指定時區或城市的目前精確時間", "inputSchema": {"type": "object", "properties": {"timezone": {"type": "string"}}, "additionalProperties": false}, "annotations": {"readOnlyHint": true, "destructiveHint": false, "idempotentHint": true, "openWorldHint": false}}],
  "resources": [],
  "prompts": [],
  "init_info": {"protocolVersion": "2026-07-28", "capabilities": {"tools": {}}, "serverInfo": {"name": "mcp-time-server", "version": "1.1"}, "supportedVersions": ["2026-07-28", "2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]},
  "server": {...}
}
```

Failures return `400` with only an error code in `detail` (an SSRF rejection also says the SSRF guard rejected it); the server's `status` becomes `error`.

### 6.8 PATCH /api/mcp/servers/{server_id}/toggle

**Response**: `{"status": "success", "is_enabled": false, "message": "MCP 伺服器已停用"}`

### 6.9 POST /api/mcp/servers/{server_id}/tools/{tool_name}/test

Call a tool once (`tools/call`). `tool_name` is the tool's original name on the MCP server.

**Request body**: `{"arguments": {"timezone": "Asia/Taipei"}}`

```json
{
  "status": "success",
  "server_name": "mcp_time",
  "tool_name": "get_current_time",
  "result": {
    "is_success": true,
    "duration_seconds": 0.35,
    "content": [{"type": "text", "text": "目前時間: 2026-09-25 10:00:00 CST"}]
  }
}
```

A failed call returns `result` as `{"is_success": false, "duration_seconds": ..., "error": "伺服器內部錯誤，請聯絡系統管理員並提供錯誤代碼（錯誤代碼：…）", "error_id": "…"}` ("internal server error; contact the administrator with the error code"); the full reason (such as the subprocess's stderr, a JSON-RPC error, or an SSRF rejection reason) goes only to the server log. The agent gets the same result when an MCP tool call fails.

Before `content` reaches the model, binary data in images, audio, and embedded resources is replaced with `"omitted": "二進位內容不提供給模型"` ("binary content is not given to the model"), and a `resource_link` keeps only `uri`, `name`, `title`, `description`, and `mimeType`. A tool's `structuredContent` also appears in `result`, and a JSON text block identical to it is dropped from `content`; `outputSchema` is not validated.

### 6.10 POST /api/mcp/servers/{server_id}/oauth/start

Starts the authorization code flow of the MCP authorization specification (`2026-07-28`) for an HTTP / SSE server; no request body. `stdio` servers or servers without a `url` return `400`. The redirect address must be HTTPS or localhost, or the request returns `400`.

1. Sends `server/discover` without a token and reads `resource_metadata` and `scope` from the `WWW-Authenticate` header of the `401` response; without `resource_metadata`, tries `/.well-known/oauth-protected-resource<path>` and then `/.well-known/oauth-protected-resource`.
2. Reads the authorization server metadata (RFC 8414 `/.well-known/oauth-authorization-server`, falling back to the OpenID Connect locations); without protected resource metadata, the MCP server's origin is treated as the authorization server. The metadata's `issuer` must be identical to the issuer used to build the URL, `code_challenge_methods_supported` must exist and include `S256`, and the authorization, token, and registration endpoints must be HTTPS (loopback excepted); otherwise the metadata is rejected.
3. Uses the admin-entered client in `oauth_client` first; when the authorization server declares `client_id_metadata_document_supported` and AskMiao is served over HTTPS, the URL of the Client ID Metadata Document ([6.13](#613-get-apimcpoauthclient-metadatajson)) becomes the `client_id`; only then dynamic registration (RFC 7591, a public client with `token_endpoint_auth_method` `none`, and `application_type` `native` when the redirect address is localhost or `web` otherwise). A registered client is bound to the authorization server (`issuer`) that issued it, so a changed authorization server registers again and clears the stored tokens; an admin-entered client returns `400` instead so the admin can update it.
4. Creates PKCE (S256) and a single-use `state`, records the expected `issuer`, and returns the authorization URL, which carries `resource` (RFC 8707) and `scope`: the admin-entered scope, else the scope of the previous authorization, else the `scope` from step 1's `WWW-Authenticate`, and last `scopes_supported`; scopes recorded from an `insufficient_scope` reply are added.

**Response**: `{"status": "success", "authorization_url": "https://auth.example.com/authorize?..."}`, which the admin opens in the browser.

| Status | When |
|---|---|
| `400` | The redirect address is neither HTTPS nor localhost; the authorization server supports neither Client ID Metadata Documents nor dynamic registration and no `client_id` was entered: `授權伺服器不支援 Client ID Metadata Document 或動態註冊，請在 MCP 伺服器設定中填入 OAuth client_id` ("the authorization server supports neither Client ID Metadata Documents nor dynamic registration; enter an OAuth client_id in the MCP server settings"); the admin-entered client belongs to the previous authorization server; metadata that fails the checks above, a URL rejected by the SSRF guard, or any other discovery failure (error code only) |
| `404` | `找不到該 MCP 伺服器` (server not found) |

The `redirect_uri` the authorization server sends the browser back to is `/api/mcp/oauth/callback`, built by the backend from this request's URL; behind a reverse proxy, the proxy must pass the scheme and host the client sees to the backend, or the redirect address will be wrong. OAuth endpoint requests are SSRF-validated, follow only same-origin redirects, and have a 15-second timeout and a 256 KiB response limit.

### 6.11 GET /api/mcp/oauth/callback

**Public**: where the authorization server sends the browser back. It needs no access token; the single-use `state` from 6.10 identifies the admin who started the authorization and the server. `state` is valid for 10 minutes and only once; it lives in the backend process's memory and is lost on restart, and with multiple workers the callback must reach the same process that handled 6.10 (for example with sticky routing).

**Query parameters**: `state` and `code` (or the `error` returned by the authorization server), plus `iss`. The backend first checks `iss` per RFC 9207: when the authorization server declares `authorization_response_iss_parameter_supported`, `iss` is required, and a present `iss` is always compared character for character with the recorded `issuer`; a mismatch returns an HTML page with `400`, exchanges nothing, and shows none of the authorization server's error details. It then exchanges `code` for tokens with `code_verifier`, `redirect_uri`, and `resource`, stores them encrypted, writes the security event `ADMIN_MCP_OAUTH_AUTHORIZED`, and returns a short HTML page (`200`). An invalid or expired `state`, a missing `code`, or a failed exchange returns an HTML page with `400` (a failed exchange shows only an error code), and a deleted server returns `404`. Call 6.7 afterwards to rediscover.

### 6.12 DELETE /api/mcp/servers/{server_id}/oauth

Clears the stored OAuth tokens and keeps the OAuth client settings. **Response**: `{"status": "success", "message": "已清除 OAuth 授權", "server": {...}}`

### 6.13 GET /api/mcp/oauth/client-metadata.json

**Public**: AskMiao's OAuth Client ID Metadata Document. Its URL is the `client_id` itself, and authorization servers fetch it for the client details: `client_id`, `client_name` (`AskMiao`), `redirect_uris` (`/api/mcp/oauth/callback` built from this request), `grant_types` (`authorization_code`, `refresh_token`), `response_types` (`code`), `token_endpoint_auth_method` (`none`), and `application_type`. It is used only when AskMiao is served over HTTPS and the authorization server declares support; behind a reverse proxy, the proxy must pass the scheme and host the client sees to the backend so the URL matches the `client_id`.

---

## 7. Agent Skills `/api/skills`

Manages skills in the [Agent Skills](https://agentskills.io/specification) format. Skill files live in `SKILLS_DIR/<name>/`; the `agent_skills` table only keeps the parsed metadata and the enabled flag. Every endpoint except 7.1 requires **admin** permission.

The agent uses skills through progressive disclosure: when at least one enabled skill has its files present, [`GET /api/chat/tools`](#23-get-apichattools) gains two built-in tools, `activate_skill` (its description lists each skill's name and description) and `read_skill_resource`. Only when the model calls `activate_skill` does it receive the `SKILL.md` body (frontmatter stripped, wrapped in `<skill_content>`) and the list of files in the skill; it then reads single UTF-8 text files with `read_skill_resource` as needed. Skill content is admin-installed instructions and is not wrapped in `<untrusted_tool_result>`, but it cannot override the system prompt's data-safety and citation rules. Neither skill tool requires approval.

**Running scripts**: scripts in a skill are not executed by default. After an admin turns on the skill's `allow_scripts` with [7.8](#78-patch-apiskillsskill_idsettings), the agent gets `run_skill_script` (parameters `skill`, `path`, `args`, `stdin`), and by default every run needs the asking user's approval (see [2.9](#29-post-apichatapprovalsapproval_id)); when the skill's `allowed-tools` lists `run_skill_script`, its scripts no longer ask for approval for the rest of a question once the skill is activated in it. Only `.py` (the backend's Python, run with `-I`), `.sh` (`bash`), and `.js` and `.mjs` (`node`) are run; other extensions, or a missing interpreter on the host, are refused. Scripts run in a temporary copy of the skill directory (so the installed skill cannot be modified), with the same environment as `stdio` MCP subprocesses (backend settings and keys are not passed), and the whole process group is killed on timeout. The result has `exit_code`, `timed_out`, `duration_seconds`, `stdout`, `stderr`, and `output_truncated`, and is wrapped as untrusted like external tool results; see [configuration reference: resource limits](configuration_en.md#resource-limits) for the time, output, and argument limits. This is **not a sandbox**: scripts run as the backend's OS account, can read any file that account can read, and can reach the network, so enable it only for trusted skills.

### Skill object

| Field | Type | Description |
|---|---|---|
| `id` | integer | Skill ID |
| `name` | string | Skill name (from `name` in `SKILL.md`); also the directory name and the `/skill-name` command |
| `description` | string | When to use the skill; listed in the `activate_skill` tool description |
| `license` / `compatibility` / `allowed_tools` | string | Optional `SKILL.md` fields; once the skill is activated in a question (the model calls `activate_skill` or the message starts with `/skill-name`), each space-separated tool name in `allowed_tools` (the part before any `(`) no longer asks for approval for the rest of that question (for `run_skill_script`, only this skill's scripts) |
| `allow_scripts` | boolean | Whether `run_skill_script` may run this skill's scripts; `false` by default |
| `allowed_user_ids` | array \| null | Account ids that may use this skill; `null` means every user, and an empty array means nobody (for example when every listed account was deleted) |
| `metadata` | object | `metadata` from `SKILL.md`, values converted to strings |
| `warnings` | array | Problems found while parsing that did not prevent loading |
| `is_enabled` | boolean | Whether the skill is offered to the agent |
| `files_present` | boolean | Whether `SKILLS_DIR/<name>/SKILL.md` exists; skills without it are not offered to the agent |
| `created_at` / `updated_at` | string | Timestamps |

### 7.1 GET /api/skills/enabled

Sign-in required. Lists enabled skills whose files exist and that the caller may use (`allowed_user_ids` is `null` or contains the caller), for the `/` skill suggestions in the chat input. Skills restricted to other accounts are also missing from the caller's agent tools, and activating, reading, or running them is refused.

**Response**: `{"status": "success", "skills": [{"name": "meeting-minutes", "description": "…"}]}`

### 7.2 GET /api/skills

**Response**: `{"status": "success", "total": 1, "skills": [skill object, ...]}`, sorted by name.

### 7.3 GET /api/skills/{skill_id}

**Response**: `{"status": "success", "skill": {...}}`: the skill object plus `body` (the `SKILL.md` body, or `null` with `load_error` when it cannot be read; `load_error` is a fixed message with an error code, and the full reason goes only to the server log), `resources` (relative paths of the files other than `SKILL.md`, at most 100), and `resources_truncated`. Returns `404` `找不到該技能` when not found.

### 7.4 POST /api/skills/upload

`multipart/form-data` with a `file` field: a `.zip` of the skill directory (`SKILL.md` at the root or inside the single top-level directory; the `.skill` extension is treated as zip) or a single `SKILL.md`, at most 10 MiB. **Query parameter**: `replace` (default `false`); when `true`, the whole directory of a skill with the same name is replaced. To upload a folder without zipping it, see [7.5](#75-post-apiskillsupload-folder).

`name` must follow the specification (lowercase letters, digits and hyphens, at most 64 characters, no leading, trailing or consecutive hyphens) and `description` is required. The archive may not contain absolute paths, `..`, path segments with a colon (drive letters, NTFS alternate data streams) or symbolic links, and may hold at most 500 files and 50 MiB uncompressed; `SKILL.md` is at most 256 KiB. A `name` that differs from the top-level directory, fields longer than the specification allows, unknown frontmatter fields and similar problems go into `warnings` and the skill is installed anyway.

**Response**: `{"status": "success", "message": "已安裝技能「meeting-minutes」", "skill": skill object}` ("installed skill"; when `replace` is `true` and an existing skill with that name was replaced, `message` is `已更新技能「…」`, "updated skill"). Invalid skills return `400` with the reason; when a skill with the same name exists and `replace` is `false`, it returns `409` `已存在同名技能：<name>`.

### 7.5 POST /api/skills/upload-folder

`multipart/form-data` with one `files` field per file, whose filename is the file's path relative to the selected folder, including the folder's own name (for example `skills/pdf/SKILL.md`; the browser's `webkitRelativePath`). **Query parameter**: `replace`, as in [7.4](#74-post-apiskillsupload).

Every directory that contains a `SKILL.md` is installed as one skill, so the folder can be a single skill or a folder holding several skills (for example `~/.agents/skills`). Other `SKILL.md` files inside a skill directory are that skill's files and are not installed separately; files outside every skill directory are not installed. Files with a `.git`, `__MACOSX`, or `.DS_Store` path segment are skipped. An absolute path, `..`, or a path segment with a colon rejects the whole request with `400`; the whole folder, skipped files included, may hold at most 1000 files and 50 MiB, beyond which the response is `400` `無法讀取上傳的資料夾，一次最多 1000 個檔案` ("cannot read the uploaded folder, at most 1000 files at a time") or `資料夾超過 50 MiB` ("folder exceeds 50 MiB"); each skill may have at most 500 files, and the other rules are those of 7.4.

Skills are installed one by one: a skill that is invalid, has the same name as another skill in the folder, or has the name of an existing skill while `replace` is `false` is skipped, and the others are still installed.

**Response**: `{"status": "success", "message": "已安裝 20 個技能，略過 2 個", "skills": [skill object, ...], "skipped": [{"path": "skills/ui-styling", "reason": "已存在同名技能：ui-styling", "conflict": true}]}`; with a single skill that succeeds, `message` is the same as in 7.4. When no skill is installed, the response is `409` if every skill was skipped because a skill with that name exists, otherwise `400`; `detail` is that skill's reason when there is one skill, and `沒有安裝任何技能：<path>：<reason>；…` ("no skill installed") when there are several. A folder without any `SKILL.md` returns `400` `資料夾中找不到 SKILL.md` ("no SKILL.md in the folder"). Each installed skill writes one security event `ADMIN_SKILL_INSTALLED`.

### 7.6 PATCH /api/skills/{skill_id}/toggle

**Response**: `{"status": "success", "is_enabled": false, "message": "技能已停用"}`

### 7.7 DELETE /api/skills/{skill_id}

Deletes the database row and the skill directory. **Response**: `{"status": "success", "message": "已刪除技能「meeting-minutes」"}`

### 7.8 PATCH /api/skills/{skill_id}/settings

Sets script execution and which accounts may use the skill; send only the fields you change.

| Field | Type | Description |
|---|---|---|
| `allow_scripts` | boolean | Whether scripts may run (see "Running scripts" above) |
| `allowed_user_ids` | array | Account ids that may use the skill; an empty array means every user (stored as `null`) |

**Response**: `{"status": "success", "message": "技能設定已更新", "skill": skill object}`; ids of accounts that do not exist return `400` `找不到使用者：<id>` ("user not found"). Success writes the security event `ADMIN_SKILL_SETTINGS_UPDATED`. Deleting an account removes it from every skill's `allowed_user_ids`; a skill whose list becomes empty this way is usable by nobody, not by everyone.

---

## 8. Admin `/api/admin`

> Every endpoint in this module requires **admin** access.

### 8.1 User management

| Method | Path | Description |
|---|---|---|
| GET | `/api/admin/users` | All users, each as a `UserProfile` (`id`, `username`, `email`, `role`, `is_active`, `is_admin`, `created_at`, `last_login`) without `hashed_password` |
| PUT | `/api/admin/users/{user_id}` | Update `username`, `email`, `is_active`, or `is_admin` (send only what changes); duplicate names or emails return `400` (`使用者名稱已存在`, `電子郵件已存在`) |
| POST | `/api/admin/users` | Add a user: body `username`, `email`, `password`, `is_admin`, with the same rules as self-registration; invalid or duplicate values return `400` with the reason, values over the length limits (`username` 50, `email` 254, `password` 256 characters) return `422`, and success returns `201` with the `UserProfile` |
| PUT | `/api/admin/users/{user_id}/password` | Reset a password: body `{"new_password": "..."}`, which must meet the password rules; every token already issued to that account stops working. It cannot change your own password (`400`; use [1.6](#16-post-apiauthchange-password)) |
| GET | `/api/admin/users/{user_id}/llm-connections` | `{"personal": [...], "shared": [...]}`: the account's personal connections, and every shared connection with `all_users` (granted to all accounts) and `allowed` (whether this account may use it) |
| PUT | `/api/admin/users/{user_id}/llm-connections` | Body `{"shared_connection_ids": [...]}`: adds the account to the listed restricted shared connections and removes it from the other restricted ones; connections granted to all accounts are unaffected, and unknown connection IDs return `400`. Returns the same shape as GET |
| DELETE | `/api/admin/users/{user_id}` | Delete a user with all their conversations and personal API connections; documents they uploaded and tools they created stay, with the creator field set to null; the account is removed from skills' `allowed_user_ids` and from shared connection lists (see [7.8](#78-patch-apiskillsskill_idsettings)) |

Admins cannot deactivate or delete their own account or remove their own admin rights; such requests return `400`. In `PUT`, `username` must be 3–50 characters of Chinese characters, ASCII letters, digits, underscores, and hyphens (as in registration) and `email` must be a valid address, otherwise `422`; toggling `is_admin` sets `role` to `admin` or `user` accordingly.

`PUT` returns `{"message": "使用者更新成功", "user": {...}}`, where `user` is the updated `UserProfile`, and `DELETE` returns `{"message": "使用者刪除成功"}`. Both return `404` `使用者不存在` (user not found) for an unknown user and clear the statistics cache on success. Deactivation, deletion, and removal of admin rights apply from the next request: tokens already issued to a deactivated or deleted account stop working and the account can no longer sign in, and an account that lost admin rights gets `403` from admin endpoints.

Account changes and deletions are written to the security log along with the acting admin: `PUT` writes `ADMIN_USER_UPDATED` when something actually changed (the target account id and the before and after values of `username`, `email`, `is_active`, and `is_admin`), and `DELETE` writes `ADMIN_USER_DELETED` (the target account id, the username, and whether it was an admin); adding an account, resetting a password, and setting shared connections write `ADMIN_USER_CREATED`, `ADMIN_PASSWORD_RESET`, and `ADMIN_USER_LLM_ACCESS_UPDATED`.

### 8.2 Statistics

`GET /api/admin/statistics`, cached for 180 seconds:

```json
{
  "users": {"total": 12, "active": 11, "admins": 2},
  "conversations": {"total": 340},
  "messages": {"total": 2870, "recent_7_days": 412},
  "documents": {"total": 58, "processed": 57},
  "daily_stats": [{"date": "2026-09-25", "messages": 63}]
}
```

`daily_stats` covers the last 7 days (from today backwards, by UTC date).

### 8.3 Conversations and documents

| Method | Path | Description |
|---|---|---|
| GET | `/api/admin/conversations` | The 50 most recently updated conversations system-wide |
| GET | `/api/admin/conversations/{conversation_id}/messages` | All messages of any conversation, oldest first; the table is serialized directly, including the raw `context_used` |
| DELETE | `/api/admin/conversations/{conversation_id}` | Delete any conversation and its messages |
| GET | `/api/admin/documents` | All documents, newest first, with the same fields as `GET /api/documents/` and no full text |
| DELETE | `/api/admin/documents/{document_id}` | Same as `DELETE /api/documents/{document_id}`: deletes the record, its chunks and indexes, and the uploaded file |

### 8.4 Retrieval and index maintenance

| Method | Path | Description |
|---|---|---|
| GET | `/api/admin/rag-config` | Current retrieval parameters |
| GET | `/api/admin/vector-store/info` | Basic index information |
| GET | `/api/admin/vector-store/statistics` | Index statistics |
| POST | `/api/admin/vector-store/reindex` | Recompute every vector from the existing chunks and rebuild BM25, without re-chunking |
| DELETE | `/api/admin/vector-store/clear` | Clear `rag_chunks`, FAISS, and BM25; document records remain, so call `POST /api/documents/rebuild-index` to rebuild when needed |

`GET /api/admin/rag-config`:

```json
{
  "chunk_size": 300,
  "chunk_overlap": 100,
  "top_k": 30,
  "similarity_threshold": 0.3,
  "rrf_k": 60,
  "rerank_top_k": 20,
  "final_k": 8,
  "rerank_weight": 0.85,
  "rerank_relevance_threshold": 0.02,
  "batch_size": 32,
  "embedding_dimension": 512,
  "device": "cpu",
  "use_faiss_gpu": false
}
```

`GET /api/admin/vector-store/info`:

```json
{
  "total_vectors": 214,
  "total_documents": 214,
  "embedding_dimension": 512,
  "index_type": "FAISS IndexIDMap2(IndexFlatIP) + Whoosh BM25",
  "vector_index_exists": true,
  "bm25_index_exists": true,
  "last_reindex": "2026-09-25T10:00:00.000000"
}
```

`total_documents` counts chunks. `GET /api/admin/vector-store/statistics` returns `total_documents` (also a chunk count), `total_vectors`, `embedding_dimension`, `bm25_status` (`Available` or `Not Available`), `similarity_threshold`, `chunk_size`, `chunk_overlap`, and `last_reindex`; it has no `index_type`, `vector_index_exists`, or `bm25_index_exists`.

`POST /api/admin/vector-store/reindex` returns `{"message": "索引重建已觸發", "ok": true, "info": {...}}`; `DELETE /api/admin/vector-store/clear` returns `{"message": "向量庫已清空"}`.

### 8.5 Shared API connections

Connections created by admins and granted to accounts; the fields match the [connection object in section 3](#3-api-connections-apillm-connections), plus `allowed_user_ids`.

- `GET /api/admin/llm-connections`: `{"connections": [connection objects]}`.
- `POST /api/admin/llm-connections`: same body as creating in section 3, plus the required `allowed_user_ids`: `[]` means all accounts (returned as `null`), a list of IDs limits it to those accounts; unknown account IDs return `400`.
- `PUT /api/admin/llm-connections/{connection_id}`: updates only the fields sent, with the same rules as `PUT` in section 3 (fields cannot be set to `null`, `api_key` cannot be an empty string, and changing `provider` or `api_base` clears the stored key); `allowed_user_ids` follows the same rule as above.
- `DELETE /api/admin/llm-connections/{connection_id}`: deletes the connection for every account.

The API address of a shared connection is not limited to public addresses and may point at the internal network (for example a local Ollama or vLLM). Creating, updating, and deleting one writes `ADMIN_LLM_CONNECTION_*` to the security log. When an update drops the model a system model uses, or the connection is deleted, that purpose is cleared as well (see 8.6).

### 8.6 System models

Document summaries and OCR of scanned PDFs call a model on the system's behalf; each purpose names one shared connection and one of its models (see [Configuration: system models](configuration_en.md#system-models)).

- `GET /api/admin/system-models`: `{"document_summary": choice, "pdf_ocr": choice}`, where a choice is `{"connection_id": 1, "model_name": "gemma3:12b", "reasoning_effort": "none"}` or `null` (not chosen).
- `PUT /api/admin/system-models`: the body has the same shape as the response, and both keys are required (`422` when one is missing); `null` clears that purpose. All three fields of a choice are required, and `reasoning_effort` must be one of `none`, `minimal`, `low`, `medium`, `high`, `xhigh`, `max` (`422` otherwise). If a connection does not exist, is not a shared connection, or does not offer the model, the request returns `400` and neither purpose changes. On success it returns the new choices and writes `ADMIN_SYSTEM_MODELS_UPDATED` to the security log.

```json
{"document_summary": {"connection_id": 3, "model_name": "qwen3:8b", "reasoning_effort": "none"}, "pdf_ocr": null}
```

### 8.7 Organization instructions

- `GET /api/admin/agent-instructions`: `{"content": "…"}`, an empty string when nothing is set.
- `PUT /api/admin/agent-instructions`: body `{"content": "…"}` with the same rules as [2.18](#218-get-put-apichatinstructions); on success it writes `ADMIN_AGENT_INSTRUCTIONS_UPDATED` to the security log (character count only).

Organization instructions apply to every account's questions and come before personal instructions.

---

## 9. Health checks

| Method | Path | Response |
|---|---|---|
| GET | `/` | `{"message": "ChatBot API is running"}` |
| GET | `/health` | `{"status": "healthy"}` |

The interactive docs `/docs` and `/redoc` and the OpenAPI document `/openapi.json` are served only with `ENABLE_API_DOCS=true` (no sign-in needed); with `false` all three return `404`.

---

## 10. Error handling

### Response format

Most error responses are JSON with the message in the `detail` field:

```json
{"detail": "找不到該自訂 API 工具"}
```

The exceptions are the rate limit's `429` (plain text `Rate limit exceeded. Please try again later.`) and the `500` for an uncaught exception (plain text `Internal Server Error`; see "Error codes" below), neither of which has `detail`.

For field validation failures (`422`), `detail` is FastAPI's error array (when sending a chat message, the frontend shows each item's `msg`, for example an oversized attachment):

```json
{"detail": [{"type": "missing", "loc": ["body", "content"], "msg": "Field required", "input": {}}]}
```

### Error codes

Unexpected server exceptions **never** return exception messages or stack traces (CWE-209 / CWE-497). Depending on how the endpoint handles them, the client gets one of three responses:

1. **With an error code**: most endpoints catch the exception and generate a random 12-character error code, and the full exception goes to the server log under that code. HTTP error responses have no separate `error_id` field; the code is embedded in the `detail` string, and the status depends on the endpoint (for example `500` for [5.1](#51-post-apiapi-toolsparse-spec) and `400` for [6.7](#67-post-apimcpserversserver_iddiscover)):

   ```json
   {"detail": "伺服器內部錯誤，請聯絡系統管理員並提供錯誤代碼（錯誤代碼：9f2c71a4b8de）"}
   ```

2. **A fixed message without a code**: some `500`s return only a fixed message, such as `註冊失敗: 內部錯誤，請聯絡系統管理員` from registration, `索引重建失敗: 內部錯誤，請聯絡系統管理員` from [4.6](#46-post-apidocumentsrebuild-index), and `重建失敗: 內部錯誤，請聯絡系統管理員` from `POST /api/admin/vector-store/reindex` ("registration / index rebuild / rebuild failed: internal error, contact the administrator"); the full exception is still logged, but there is no code to look it up by.
3. **Plain text `Internal Server Error`**: the backend has no global exception handler, so an exception the endpoint does not catch makes Starlette return `500` with the plain text `Internal Server Error` (for example when removing a deleted document from the indexes fails in [4.5](#45-delete-apidocumentsdocument_id)).

The `error_id` field appears only in the chat stream's `error` event (see [2.1](#21-post-apichatsend)), the `partial` response of [2.3](#23-get-apichattools), and tool results (the `result` of [5.9](#59-post-apiapi-toolstool_idtest) and [6.9](#69-post-apimcpserversserver_idtoolstool_nametest), and the tool results the agent receives), with the same value as the code in the message.

Responses carry an `X-Request-ID` header, and the chat stream's `error` event and the tool list's `partial` response also include the same `request_id`. Only the `500` for an uncaught exception has no `X-Request-ID`: Starlette's outermost `ServerErrorMiddleware` produces it without passing through the middleware that adds the header. Once the error code leads you to a log line, search for the request ID in that line's brackets to see the request's access entry and its model and tool calls (see [Architecture: logging](architecture_en.md#logging-and-request-tracing)).

Validation errors that only describe the user's own input (such as an invalid OpenAPI spec) return an actionable message instead. SSRF rejection reasons can contain intranet IPs resolved on the server or redirect targets, so `parse-spec`, custom API tools, and `web_fetch` only report "SSRF 防護拒絕連線" (connection rejected by the SSRF guard) with an error code, and the full reason goes to the server log.

### Common status codes

| Status | Meaning |
|---|---|
| `400` | Bad request content: duplicate names, spec parsing failures (including YAML aliases), URLs rejected by SSRF validation, password rules not met, unsupported model, or `••••••••` sent back with no stored value when updating a tool or MCP server |
| `401` | Missing or invalid access token (`Not authenticated`, `認證權杖無效：驗證失敗` "token verification failed", `權杖已被撤銷` "token revoked"; a deleted or deactivated account, or a token issued before a password change, also gets `認證權杖無效：驗證失敗`) or a failed sign-in |
| `403` | Insufficient permission (`需要管理員權限`), or a registration request with `ALLOW_REGISTRATION=false` (`目前不開放註冊，請聯絡管理員建立帳號`) |
| `404` | The resource (conversation, document, tool, MCP server, user, pending tool call) does not exist, or `/docs`, `/redoc`, and `/openapi.json` with `ENABLE_API_DOCS=false` |
| `413` | The request body exceeds its limit, or the user's attachment storage is full |
| `422` | Field validation failed (including length, count, and size limits) |
| `429` | Rate limit exceeded (the response is the plain text `Rate limit exceeded. Please try again later.` with `Retry-After: 60`), logins paused for a login identifier or source IP after too many failures (`登入失敗次數過多，請稍後再試`, with `Retry-After` set to the remaining seconds; this applies during the pause even with the right password), or the same user has more than 2 answers streaming |
| `500` | Unexpected exception: an error code in `detail`, a fixed message, or the plain text `Internal Server Error` (see "Error codes") |

Custom API tool results (from the [5.9](#59-post-apiapi-toolstool_idtest) test endpoint and the agent's tool results) carry their own `status_code` field: once the request is sent, it is the upstream status; when the backend stops the call itself, `error` is included and the status is `400` (invalid parameters), `403` (SSRF rejection), `500` (unexpected exception), `502` (upstream response over 1 MiB, or no OAuth2 access token could be obtained), or `504` (the tool's overall deadline passed). These are not HTTP statuses of the API itself; the test endpoint still returns `200`.

### Security response headers

Responses carry `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `X-XSS-Protection: 1; mode=block`, `Referrer-Policy: strict-origin-when-cross-origin`, and `Permissions-Policy: geolocation=(), microphone=(), camera=()`, and the `Server` header is removed.

The middleware runs from outside in as AccessLog (adds `X-Request-ID`) → BodyLimit → CORS → RateLimit → SecurityHeaders, so responses sent before SecurityHeaders lack the headers above: the rate limit's `429`, the `413` decided from `Content-Length`, and CORS preflight (`OPTIONS`) responses. The `500` for an uncaught exception comes from Starlette's `ServerErrorMiddleware`, further out still, and has neither these headers nor `X-Request-ID`.

---

## 11. Known limitations

The current state, worth knowing when integrating:

- `expires_in` in token responses is always `1800`, regardless of `ACCESS_TOKEN_EXPIRE_MINUTES`.
- The token revocation list, rate limit counters, login throttling counts and pauses, per-user concurrent streams, and pending tool approvals live in one backend process's memory; they are not shared across processes or hosts and are cleared on restart (which also lifts any login pause). Rate limiting tracks at most 10,000 source IPs and evicts the least recently active first; login throttling likewise tracks at most 10,000 login identifiers and 10,000 source IPs and evicts those that have gone longest without a new failure first.
- Rate limiting and login throttling both work per source IP: without `FORWARDED_ALLOW_IPS`, every user who connects through the Vite dev proxy or a reverse proxy shares one source IP, so they share the rate limit and their failed logins add up toward the per-address threshold; once it is reached, every login through that proxy is paused.
- Attachment and conversation file storage is never purged automatically: once a user reaches the 200 MiB limit, they must delete conversation files or conversations with attachments before they can send attachments again or have the research assistant create files.
- Attachments sent with 8.3.0 or earlier are still stored as base64 in their messages; they display and carry into the history as usual, but they are not in the conversation file list and the research assistant cannot edit them.