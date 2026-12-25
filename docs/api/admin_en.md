# Admin `/api/admin`

[繁體中文](admin.md) | [English](admin_en.md)

> Conventions, permission levels and the error format are in the [API reference](../api_en.md).

## Contents

- [User management](#user-management)
- [Statistics](#statistics)
- [Conversations and documents](#conversations-and-documents)
- [Retrieval and index maintenance](#retrieval-and-index-maintenance)
- [Shared API connections](#shared-api-connections)
- [System models](#system-models)
- [Organization instructions](#organization-instructions)

> Every endpoint in this module requires **admin** access.

Security events for admin actions (names starting with `ADMIN_`) go to `LOG_DIR/security-admin.log`; `ADMIN_ACCESS_DENIED` and all other security events go to `LOG_DIR/security.log`.

## User management

| Method | Path | Description |
|---|---|---|
| GET | `/api/admin/users` | All users, each as a `UserProfile` |
| PUT | `/api/admin/users/{user_id}` | Update `username`, `email`, `is_active`, or `is_admin`; send only what changes |
| POST | `/api/admin/users` | Add a user: body `username`, `email`, `password`, `is_admin` |
| PUT | `/api/admin/users/{user_id}/password` | Reset a password: body `{"new_password": "..."}` |
| GET | `/api/admin/users/{user_id}/llm-connections` | The account's personal connections and the shared connections: `{"personal": [...], "shared": [...]}` |
| PUT | `/api/admin/users/{user_id}/llm-connections` | Set which restricted shared connections the account may use: body `{"shared_connection_ids": [...]}` |
| DELETE | `/api/admin/users/{user_id}` | Delete a user with all their conversations and personal API connections |

**`UserProfile`**: `id`, `username`, `email`, `role`, `is_active`, `is_admin`, `created_at`, `last_login`, `email_verified`, without `hashed_password`. `email_verified` tells whether the email address was verified, and is `null` with `EMAIL_ENABLED=false`.

**Updating a user**

- Returns `{"message": "使用者更新成功", "user": {...}}`, where `user` is the updated `UserProfile`.
- `username` must be 3–50 characters of Chinese characters, ASCII letters, digits, underscores, and hyphens (as in registration) and `email` must be a valid address, otherwise `422`.
- Duplicate names or emails (compared case-insensitively) return `400`: `使用者名稱已存在` (username taken) or `電子郵件已存在` (email taken), or `使用者名稱或電子郵件已被使用` (username or email in use) when another request took the same value at the same time.
- A changed `email` applies at once without a verification letter, and the account becomes unverified.
- Toggling `is_admin` sets `role` to `admin` or `user` accordingly.

**Adding a user**

- The rules are the same as for self-registration; invalid or duplicate values return `400` with the reason, and values over the length limits (`username` 50, `email` 254, `password` 256 characters) return `422`.
- Success returns `201` with the `UserProfile`. The new account's email address is unverified; the account works as usual, and its user can send a verification letter from the profile page.

**Resetting a password**

- The new password must meet the registration rules (at least 8 characters, not a common password); on success every token already issued to that account stops working.
- It cannot change your own password (`400`; use [`POST /api/auth/change-password`](auth_en.md#post-apiauthchange-password)).

**An account's API connections**

- `shared` lists every shared connection, with `all_users` (granted to all accounts) and `allowed` (whether this account may use it).
- `PUT` adds the account to the listed restricted shared connections and removes it from the other restricted ones; connections granted to all accounts are unaffected, and unknown connection IDs return `400`. It returns the same shape as `GET`.

**Deleting a user**

- Returns `{"message": "使用者刪除成功"}`.
- Documents they uploaded and tools they created stay, with the creator field set to null.
- The account is removed from skills' `allowed_user_ids` and from shared connection lists (see [`PATCH /api/skills/{skill_id}/settings`](skills_en.md#patch-apiskillsskill_idsettings)).

**Common rules**

- **Your own account**: admins cannot deactivate or delete their own account or remove their own admin rights; such requests return `400`.
- **Unknown user**: endpoints with `{user_id}` return `404` `使用者不存在` (user not found).
- **Statistics cache**: cleared when an update or deletion succeeds.
- **When changes apply**: deactivation, deletion, and removal of admin rights apply from the next request. Tokens already issued to a deactivated or deleted account stop working and the account can no longer sign in; an account that lost admin rights gets `403` from admin endpoints.

These actions write to the security log, with the admin who performed them:

| Event | When | Content |
|---|---|---|
| `ADMIN_USER_UPDATED` | A user was updated and something actually changed | Target account id, and the before and after values of `username`, `email`, `is_active`, and `is_admin` |
| `ADMIN_USER_DELETED` | A user was deleted | Target account id, username, and whether it was an admin |
| `ADMIN_USER_CREATED` | A user was added | Target account id, username, and whether it is an admin |
| `ADMIN_PASSWORD_RESET` | A password was reset | Target account id |
| `ADMIN_USER_LLM_ACCESS_UPDATED` | An account's shared connections were set | Target account id and the IDs of the shared connections it may use |

A non-admin calling any admin endpoint gets `403`, recorded as `ADMIN_ACCESS_DENIED`.

## Statistics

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

## Conversations and documents

| Method | Path | Description |
|---|---|---|
| GET | `/api/admin/conversations` | The 50 most recently updated conversations system-wide |
| GET | `/api/admin/conversations/{conversation_id}/messages` | All messages of any conversation, oldest first; the table is serialized directly, including the raw `context_used` |
| DELETE | `/api/admin/conversations/{conversation_id}` | Delete any conversation with its messages and files; `404` `對話不存在` (conversation not found) when it does not exist |
| GET | `/api/admin/documents` | All documents, newest first, with the same fields as `GET /api/documents/` and no full text |
| DELETE | `/api/admin/documents/{document_id}` | Same as [`DELETE /api/documents/{document_id}`](documents_en.md#delete-apidocumentsdocument_id): deletes the record, its chunks and indexes, and the uploaded file |

When an admin views or deletes other users' conversations, a security event records the admin, but not titles or content:

- `ADMIN_CONVERSATIONS_LISTED`: how many were listed.
- `ADMIN_CONVERSATION_READ`, `ADMIN_CONVERSATION_DELETED`: the conversation id, its owner, and the message count.

## Retrieval and index maintenance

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
  "rrf_k": 60,
  "rerank_top_k": 20,
  "final_k": 8,
  "rerank_weight": 0.85,
  "rerank_relevance_threshold": 0.02,
  "rerank_best_relevance_threshold": 0.065,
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

`total_documents` counts chunks. `GET /api/admin/vector-store/statistics` returns `total_documents` (also a chunk count), `total_vectors`, `embedding_dimension`, `bm25_status` (`Available` or `Not Available`), `chunk_size`, `chunk_overlap`, and `last_reindex`; it has no `index_type`, `vector_index_exists`, or `bm25_index_exists`.

Responses and the events written to the security log:

- `POST /api/admin/vector-store/reindex`: `{"message": "索引重建已觸發", "ok": true, "info": {...}}`; `ADMIN_VECTOR_STORE_REINDEXED`, or `ADMIN_VECTOR_STORE_REINDEX_FAILED` on failure.
- `DELETE /api/admin/vector-store/clear`: `{"message": "向量庫已清空"}`; `ADMIN_VECTOR_STORE_CLEARED`.

## Shared API connections

Connections created by admins and granted to accounts; the fields match the [connection object of API connections](llm-connections_en.md), plus `allowed_user_ids`.

- `GET /api/admin/llm-connections`: `{"connections": [connection objects]}`.
- `POST /api/admin/llm-connections`: same body as creating in [API connections](llm-connections_en.md), plus the required `allowed_user_ids`: `[]` means all accounts (returned as `null`), a list of IDs limits it to those accounts; unknown account IDs return `400`.
- `PUT /api/admin/llm-connections/{connection_id}`: updates only the fields sent, with the same rules as `PUT` in [API connections](llm-connections_en.md) (fields cannot be set to `null`, `api_key` cannot be an empty string, and changing `provider` or `api_base` clears the stored key); `allowed_user_ids` follows the same rule as above.
- `DELETE /api/admin/llm-connections/{connection_id}`: deletes the connection for every account.

- **API address**: not limited to public addresses; it may point at the internal network (for example a local Ollama or vLLM).
- **Security log**: creating, updating, and deleting write `ADMIN_LLM_CONNECTION_*`. Creations and updates record the API address (`api_base`), updates also list the names of the changed fields (`changed`), and none of them contain the key.
- **System models**: when an update drops the model a system model uses, or the connection is deleted, that purpose is cleared as well (see [System models](#system-models)).

## System models

Document summaries and OCR of scanned PDFs call a model on the system's behalf; each purpose names one shared connection and one of its models (see [Configuration: system models](../configuration_en.md#system-models)).

- `GET /api/admin/system-models`: `{"document_summary": choice, "pdf_ocr": choice}`, where a choice is `{"connection_id": 1, "model_name": "gemma3:12b", "reasoning_effort": "none"}` or `null` (not chosen).
- `PUT /api/admin/system-models`: the body has the same shape as the response, and `null` clears that purpose; on success it returns the new choices and writes `ADMIN_SYSTEM_MODELS_UPDATED` to the security log.
  - `422`: either key is missing, a choice lacks any of its three fields, or `reasoning_effort` is not one of `none`, `minimal`, `low`, `medium`, `high`, `xhigh`, `max`.
  - `400`: a connection does not exist, is not a shared connection, or does not offer the model; neither purpose changes.

```json
{"document_summary": {"connection_id": 3, "model_name": "qwen3:8b", "reasoning_effort": "none"}, "pdf_ocr": null}
```

## Organization instructions

- `GET /api/admin/agent-instructions`: `{"content": "…"}`, an empty string when nothing is set.
- `PUT /api/admin/agent-instructions`: body `{"content": "…"}` with the same rules as [`GET, PUT /api/chat/instructions`](chat_en.md#get-put-apichatinstructions); on success it writes `ADMIN_AGENT_INSTRUCTIONS_UPDATED` to the security log (character count only).

Organization instructions apply to every account's questions and come before personal instructions.