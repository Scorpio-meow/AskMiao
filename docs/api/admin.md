# 管理後台 `/api/admin`

[繁體中文](admin.md) | [English](admin_en.md)

> 通用約定、權限層級與錯誤格式見 [API 參考](../api.md)。

## 目錄

- [使用者管理](#使用者管理)
- [統計](#統計)
- [對話與文件](#對話與文件)
- [檢索與索引維運](#檢索與索引維運)
- [共用 API 連線](#共用-api-連線)
- [系統模型](#系統模型)
- [組織指示](#組織指示)

> 本模組所有端點都需要**管理員**權限。

管理操作的安全事件（名稱以 `ADMIN_` 開頭）寫入 `LOG_DIR/security-admin.log`；`ADMIN_ACCESS_DENIED` 與其他安全事件寫入 `LOG_DIR/security.log`。

## 使用者管理

| 方法 | 路徑 | 說明 |
|---|---|---|
| GET | `/api/admin/users` | 所有使用者，每筆為 `UserProfile` |
| PUT | `/api/admin/users/{user_id}` | 更新 `username`、`email`、`is_active`、`is_admin`，只需帶入要變更的欄位 |
| POST | `/api/admin/users` | 新增使用者：主體 `username`、`email`、`password`、`is_admin` |
| PUT | `/api/admin/users/{user_id}/password` | 重設密碼：主體 `{"new_password": "..."}` |
| GET | `/api/admin/users/{user_id}/llm-connections` | 帳號的個人連線與共用連線：`{"personal": [...], "shared": [...]}` |
| PUT | `/api/admin/users/{user_id}/llm-connections` | 設定帳號能用的限定帳號共用連線：主體 `{"shared_connection_ids": [...]}` |
| DELETE | `/api/admin/users/{user_id}` | 刪除使用者，連同所有對話與個人 API 連線 |

**`UserProfile`**：`id`、`username`、`email`、`role`、`is_active`、`is_admin`、`created_at`、`last_login`、`email_verified`，不含 `hashed_password`。`email_verified` 表示電子郵件是否驗證過，`EMAIL_ENABLED=false` 時是 `null`。

**更新使用者**

- 回傳 `{"message": "使用者更新成功", "user": {...}}`，`user` 是更新後的 `UserProfile`。
- `username` 須為 3–50 字元，只能包含中文、英文字母、數字、底線與連字號（同註冊），`email` 須為有效的電子郵件，否則回傳 `422`。
- 名稱或電子郵件重複（不分大小寫）時回傳 `400`：`使用者名稱已存在`、`電子郵件已存在`；同時有另一個請求用了相同的值時為 `使用者名稱或電子郵件已被使用`。
- 變更 `email` 立即生效，不寄驗證信，帳號隨即變成未驗證。
- 切換 `is_admin` 時 `role` 一併改為 `admin` 或 `user`。

**新增使用者**

- 套用與自行註冊相同的規則，不符或重複時回傳 `400` 與原因；超過長度上限（`username` 50、`email` 254、`password` 256 字元）時回傳 `422`。
- 成功回傳 `201` 與 `UserProfile`。新帳號的電子郵件是未驗證，照常使用，本人可以在個人資料寄驗證信。

**重設密碼**

- 新密碼須符合註冊時的規則（至少 8 字元、不能是常見密碼）；成功後該帳號已簽發的權杖全部失效。
- 不能用來變更自己的密碼（`400`，請改用 [`POST /api/auth/change-password`](auth.md#post-apiauthchange-password)）。

**帳號的 API 連線**

- `shared` 列出每個共用連線，另帶 `all_users`（開放給所有帳號）與 `allowed`（這個帳號能否使用）。
- `PUT` 把帳號加入列出的限定帳號共用連線，並從其餘限定帳號的共用連線移除；開放給所有帳號的連線不受影響，不存在的連線 ID 回傳 `400`。回傳與 `GET` 相同的格式。

**刪除使用者**

- 回傳 `{"message": "使用者刪除成功"}`。
- 該帳號上傳的文件與建立的工具保留，建立者欄位改為空值。
- 該帳號從技能的 `allowed_user_ids` 與共用連線的名單中移除（見 [`PATCH /api/skills/{skill_id}/settings`](skills.md#patch-apiskillsskill_idsettings)）。

**共同規則**

- **自己的帳號**：管理員不能停用或刪除自己的帳號，也不能移除自己的管理員權限，這些請求回傳 `400`。
- **找不到使用者**：帶 `{user_id}` 的端點回傳 `404` `使用者不存在`。
- **統計快取**：更新與刪除成功時清除。
- **生效時間**：停用、刪除帳號或取消管理員身分在下一個請求立即生效。停用或刪除的帳號已簽發的權杖隨即失效，也無法再登入；取消管理員身分後，管理端點回傳 `403`。

下列操作寫入安全日誌，並記錄操作的管理員：

| 事件 | 時機 | 內容 |
|---|---|---|
| `ADMIN_USER_UPDATED` | 更新使用者，且有實際變更 | 目標帳號 id，以及 `username`、`email`、`is_active`、`is_admin` 變更前後的值 |
| `ADMIN_USER_DELETED` | 刪除使用者 | 目標帳號 id、使用者名稱與是否為管理員 |
| `ADMIN_USER_CREATED` | 新增使用者 | 目標帳號 id、使用者名稱與是否為管理員 |
| `ADMIN_PASSWORD_RESET` | 重設密碼 | 目標帳號 id |
| `ADMIN_USER_LLM_ACCESS_UPDATED` | 設定帳號的共用連線 | 目標帳號 id 與能使用的共用連線 ID |

任何非管理員呼叫管理端點時回傳 `403`，並記錄 `ADMIN_ACCESS_DENIED`。

## 統計

`GET /api/admin/statistics`，結果快取 180 秒：

```json
{
  "users": {"total": 12, "active": 11, "admins": 2},
  "conversations": {"total": 340},
  "messages": {"total": 2870, "recent_7_days": 412},
  "documents": {"total": 58, "processed": 57},
  "daily_stats": [{"date": "2026-09-25", "messages": 63}]
}
```

`daily_stats` 列出最近 7 天（從今天往前，以 UTC 日期計）的訊息數。

## 對話與文件

| 方法 | 路徑 | 說明 |
|---|---|---|
| GET | `/api/admin/conversations` | 全系統最近更新的 50 段對話 |
| GET | `/api/admin/conversations/{conversation_id}/messages` | 任一對話的全部訊息（依時間先後）；直接序列化資料表，含原始 `context_used` |
| DELETE | `/api/admin/conversations/{conversation_id}` | 刪除任一對話、訊息與對話檔案；找不到時回傳 `404` `對話不存在` |
| GET | `/api/admin/documents` | 全部文件（新到舊），欄位與 `GET /api/documents/` 相同，不含完整文字 |
| DELETE | `/api/admin/documents/{document_id}` | 與 [`DELETE /api/documents/{document_id}`](documents.md#delete-apidocumentsdocument_id) 相同：刪除資料庫紀錄、片段與索引，以及上傳原檔 |

管理員查看或刪除他人的對話時寫入安全日誌，並記錄操作的管理員，不記標題與內容：

- `ADMIN_CONVERSATIONS_LISTED`：列出的對話數。
- `ADMIN_CONVERSATION_READ`、`ADMIN_CONVERSATION_DELETED`：對話 id、對話擁有者與訊息數。

## 檢索與索引維運

| 方法 | 路徑 | 說明 |
|---|---|---|
| GET | `/api/admin/rag-config` | 目前的檢索參數 |
| GET | `/api/admin/vector-store/info` | 索引基本資訊 |
| GET | `/api/admin/vector-store/statistics` | 索引統計 |
| POST | `/api/admin/vector-store/reindex` | 以現有片段重新計算全部向量並重建 BM25，不重新切塊 |
| DELETE | `/api/admin/vector-store/clear` | 清空 `rag_chunks`、FAISS 與 BM25；文件紀錄保留，需要時再呼叫 `POST /api/documents/rebuild-index` 重建 |

`GET /api/admin/rag-config`：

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

`GET /api/admin/vector-store/info`：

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

`total_documents` 是片段數。`GET /api/admin/vector-store/statistics` 回傳 `total_documents`（同樣是片段數）、`total_vectors`、`embedding_dimension`、`bm25_status`（`Available` 或 `Not Available`）、`chunk_size`、`chunk_overlap` 與 `last_reindex`，沒有 `index_type`、`vector_index_exists`、`bm25_index_exists`。

回應與寫入安全日誌的事件：

- `POST /api/admin/vector-store/reindex`：`{"message": "索引重建已觸發", "ok": true, "info": {...}}`；`ADMIN_VECTOR_STORE_REINDEXED`，失敗時為 `ADMIN_VECTOR_STORE_REINDEX_FAILED`。
- `DELETE /api/admin/vector-store/clear`：`{"message": "向量庫已清空"}`；`ADMIN_VECTOR_STORE_CLEARED`。

## 共用 API 連線

管理員建立、可指定給帳號使用的連線，欄位同 [API 連線的連線物件](llm-connections.md)，另有 `allowed_user_ids`。

- `GET /api/admin/llm-connections`：`{"connections": [連線物件]}`。
- `POST /api/admin/llm-connections`：主體同 [API 連線](llm-connections.md) 的新增，另加必填的 `allowed_user_ids`：`[]` 表示所有帳號（回應為 `null`），列出 ID 則只限這些帳號；不存在的帳號 ID 回傳 `400`。
- `PUT /api/admin/llm-connections/{connection_id}`：只更新有帶的欄位，規則同 [API 連線](llm-connections.md) 的 `PUT`（欄位不可設為 `null`、`api_key` 不可為空字串、變更 `provider` 或 `api_base` 時清除原本的金鑰）；`allowed_user_ids` 的規則同上。
- `DELETE /api/admin/llm-connections/{connection_id}`：刪除連線，所有帳號都無法再使用。

- **API 位址**：不受公開位址的限制，可以指向內部網路（例如本機的 Ollama 或 vLLM）。
- **安全日誌**：新增、更新與刪除寫入 `ADMIN_LLM_CONNECTION_*`。新增與更新記錄 API 位址（`api_base`），更新另列出改變的欄位名稱（`changed`），都不含金鑰。
- **系統模型**：更新後不再提供某個系統模型所用的模型，或刪除連線時，該用途的指定一併取消（見 [系統模型](#系統模型)）。

## 系統模型

文件摘要與掃描 PDF 的 OCR 由系統代為呼叫模型，各自指定一條共用連線與其中一個模型（見 [設定參考：系統模型](../configuration.md#系統模型)）。

- `GET /api/admin/system-models`：`{"document_summary": 指定, "pdf_ocr": 指定}`，指定為 `{"connection_id": 1, "model_name": "gemma3:12b", "reasoning_effort": "none"}` 或 `null`（未指定）。
- `PUT /api/admin/system-models`：主體同回應格式，`null` 表示取消指定；成功後回傳新的指定，並以 `ADMIN_SYSTEM_MODELS_UPDATED` 寫入安全日誌。
  - `422`：缺少任一個鍵、指定缺少三個欄位中的任一個，或 `reasoning_effort` 不是 `none`、`minimal`、`low`、`medium`、`high`、`xhigh`、`max` 之一。
  - `400`：連線不存在、不是共用連線，或模型不在該連線的模型清單內；兩個用途都不會變更。

```json
{"document_summary": {"connection_id": 3, "model_name": "qwen3:8b", "reasoning_effort": "none"}, "pdf_ocr": null}
```

## 組織指示

- `GET /api/admin/agent-instructions`：`{"content": "…"}`，沒有設定時為空字串。
- `PUT /api/admin/agent-instructions`：主體 `{"content": "…"}`，規則同 [`GET、PUT /api/chat/instructions`](chat.md#getput-apichatinstructions)；成功後以 `ADMIN_AGENT_INSTRUCTIONS_UPDATED` 寫入安全日誌（只記字數）。

組織指示對所有帳號的提問生效，排在個人指示之前。