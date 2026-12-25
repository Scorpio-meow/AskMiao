# AskMiao API 參考手冊

[繁體中文](api.md) | [English](api_en.md)

> AskMiao 後端 **2026.12.2** 的 REST 與 SSE 串流端點，依 `backend/app/api/` 的實際路由撰寫。
>
> 設定 `ENABLE_API_DOCS=true` 時，後端另外提供互動式文件 `http://localhost:8001/docs`（Swagger UI）與 `http://localhost:8001/redoc`，以及 OpenAPI 規格 `/openapi.json`。這三個路徑不需要登入，而且列出所有端點與參數，對外服務時請保持 `ENABLE_API_DOCS=false`（範本值），此時三者都回傳 `404`。

## 目錄

- [端點文件](#端點文件)
- [通用約定](#通用約定)
- [健康檢查](#健康檢查)
- [錯誤處理](#錯誤處理)
- [已知限制](#已知限制)

## 端點文件

| 文件 | 路徑 | 內容 |
|---|---|---|
| [身分認證](api/auth.md) | `/api/auth` | 註冊、登入、權杖換發、個人資料、驗證電子郵件與變更密碼 |
| [對話與自主研究](api/chat.md) | `/api/chat` | 送出訊息與 SSE 串流、模型與工具清單、對話紀錄、工具核准、代理模式提問、對話檔案、長期指示 |
| [API 連線](api/llm-connections.md) | `/api/llm-connections` | 個人 API 連線的管理、測試與模型探索 |
| [知識庫文件](api/documents.md) | `/api/documents` | 上傳、摘要、刪除、預覽與重建索引 |
| [自訂 API 工具](api/api-tools.md) | `/api/api-tools` | 解析與匯入 OpenAPI、Arazzo 規格，工具管理與測試 |
| [MCP 伺服器](api/mcp.md) | `/api/mcp` | 伺服器管理、工具探索與測試、OAuth 授權 |
| [Agent Skills](api/skills.md) | `/api/skills` | 技能上傳、啟用與使用範圍 |
| [管理後台](api/admin.md) | `/api/admin` | 帳號、統計、對話與文件、索引維運、共用連線、系統模型、組織指示 |

## 通用約定

| 項目 | 說明 |
|---|---|
| 基礎位址 | `http://localhost:8001`（由 `HOST` / `PORT` 決定） |
| 認證方式 | 標頭帶 `Authorization: Bearer <access_token>`；重新整理權杖放在 HttpOnly Cookie `refresh_token`（路徑 `/api/auth`），由瀏覽器自動攜帶 |
| 內容型態 | 檔案上傳為 `multipart/form-data`，對話串流為 `text/event-stream`，下載對話檔案依檔案格式，其餘皆為 `application/json` |
| 時間格式 | ISO 8601，時間為 UTC 但不含時區標記（例如 `2026-09-25T02:30:00`） |
| 速率限制 | 每個來源 IP 每 60 秒 `RATE_LIMIT_PER_MINUTE` 次（預設 300），超過回傳 `429`。來源 IP 是實際連線對端，只有設定 `FORWARDED_ALLOW_IPS` 時才採信該代理送來的 `X-Forwarded-For` |
| 請求本文上限 | 一般請求 1 MiB，送出訊息與三個上傳端點較高，見 [大型請求本文](#大型請求本文)。超過回傳 `413` `{"detail": "請求內容超過大小上限"}` |

### 權限層級

| 層級 | 條件 | 未符合時 |
|---|---|---|
| 公開 | 不需要權杖 | — |
| 登入 | 存取權杖有效且未撤銷，工作階段仍有效，帳號仍存在並為啟用狀態，且權杖的簽發時間不早於帳號目前的 `tokens_valid_after` | `401` |
| 管理員 | 資料庫中該帳號的 `is_admin` 為 `true` | `403`（`{"detail": "需要管理員權限"}`） |

> [!NOTE]
> 每次請求都依權杖的 `sub` 從資料庫讀取帳號，`is_admin` 與角色也取自資料庫：
>
> - 帳號被刪除或停用後，已簽發的存取權杖立即失效。變更管理員身分後，下一個請求就生效。
> - `tokens_valid_after` 在建立帳號時等於建立時間，因此帳號刪除後 id 被新帳號重用時，舊權杖不會對應到新帳號。變更密碼時更新為當下，見 [權杖模型](api/auth.md#權杖模型)。

### 大型請求本文

`POST /api/chat/send`、`POST /api/documents/upload`、`POST /api/skills/upload` 與 `POST /api/skills/upload-folder` 的本文上限高於 1 MiB，各路徑的值見 [設定參考：資源上限](configuration.md#資源上限)。後端先從資料庫確認存取權杖對應的帳號與它目前的權限，通過後才讀取本文，沒有通過時直接回應。

| 狀態碼 | 情況 |
|---|---|
| `400` | `表單只接受 UTF-8 編碼`：`multipart/form-data` 的 `charset` 不是 utf-8（適用所有路徑） |
| `401` | `需要有效的登入`：沒有帶存取權杖，或權杖無效 |
| `403` | `需要管理員權限`：帳號目前不是管理員（三個上傳端點） |
| `408` | `上傳時間過長，請檢查網路後再試`：本文沒有在時限內傳完。時限為 60 秒，再依 `Content-Length` 每 32 KiB 加 1 秒；沒有 `Content-Length` 時依該路徑的上限計算 |
| `413` | `請求內容超過大小上限`：本文超過上限、實際送出的內容多於 `Content-Length`，或 `Content-Length` 不是有效的數字（適用所有路徑） |
| `429` | `同時傳送的大型內容過多，請稍後再試`，附 `Retry-After: 5`：處理中的訊息本文超過下列合計上限（只有 `POST /api/chat/send`） |

處理中的訊息本文，每個帳號合計最多 64 MiB、全站合計最多 512 MiB，回應結束才釋放：

- 大小以位元組數加上每個 `,`、`[`、`{` 128 位元組估算。
- 估算值不超過 1 MiB 的訊息不受全站上限限制。
- 單一訊息的估算值就超過 64 MiB 時回傳 `413`。

### 端點總覽

| 方法 | 路徑 | 權限 | 說明 |
|---|---|---|---|
| GET | `/api/auth/registration` | 公開 | 是否開放自行註冊，以及註冊前要不要先驗證電子郵件 |
| POST | `/api/auth/register` | 公開 | 註冊並登入（只在 `ALLOW_REGISTRATION=true` 且 `EMAIL_ENABLED=false` 時可用） |
| POST | `/api/auth/register/email` | 公開 | 寄出註冊用的驗證信（只在 `ALLOW_REGISTRATION=true` 且 `EMAIL_ENABLED=true` 時可用） |
| POST | `/api/auth/register/complete` | 公開 | 以信中連結的權杖完成註冊並登入 |
| POST | `/api/auth/login` | 公開 | 登入 |
| POST | `/api/auth/refresh` | 公開（需 Cookie） | 以重新整理權杖換發權杖 |
| GET | `/api/auth/me` | 登入 | 取得個人資料 |
| PUT | `/api/auth/me` | 登入 | 變更電子郵件（要附目前的密碼） |
| POST | `/api/auth/me/email/confirm` | 登入 | 以信中連結的權杖確認電子郵件 |
| POST | `/api/auth/change-password` | 登入 | 變更密碼 |
| POST | `/api/auth/logout` | 存取權杖（只驗簽章） | 登出並撤銷權杖 |
| POST | `/api/auth/validate-token` | 登入 | 檢查存取權杖是否有效 |
| POST | `/api/chat/send` | 登入 | 送出訊息，以 SSE 串流回應 |
| GET | `/api/chat/generations` | 登入 | 自己正在產生的回答 |
| GET | `/api/chat/conversations/{conversation_id}/generation` | 登入（限本人） | 接上正在產生的回答（SSE 串流） |
| POST | `/api/chat/conversations/{conversation_id}/generation/stop` | 登入（限本人） | 停止正在產生的回答 |
| GET | `/api/chat/models` | 登入 | 自己可用的 API 連線與模型 |
| GET | `/api/chat/tools` | 登入 | Agent 目前可用的工具定義 |
| POST | `/api/chat/approvals/{approval_id}` | 登入（限發問者） | 核准或拒絕等待中的工具呼叫 |
| POST | `/api/chat/questions/{question_id}` | 登入（限發問者） | 回答代理模式中研究助理提出的問題 |
| GET | `/api/chat/instructions` | 登入 | 自己的個人指示 |
| PUT | `/api/chat/instructions` | 登入 | 設定或清除自己的個人指示 |
| GET | `/api/chat/conversations` | 登入 | 自己的對話清單 |
| POST | `/api/chat/conversations` | 登入 | 建立對話 |
| GET | `/api/chat/conversations/{conversation_id}` | 登入 | 單一對話（不含訊息） |
| GET | `/api/chat/conversations/{conversation_id}/messages` | 登入 | 分頁取得訊息 |
| DELETE | `/api/chat/conversations/{conversation_id}` | 登入 | 刪除對話 |
| GET | `/api/chat/conversations/{conversation_id}/files` | 登入（限本人） | 對話檔案清單 |
| GET | `/api/chat/files/{file_id}` | 登入（限本人） | 下載對話檔案 |
| DELETE | `/api/chat/files/{file_id}` | 登入（限本人） | 刪除對話檔案 |
| GET | `/api/chat/files/{file_id}/preview` | 登入（限本人） | 對話檔案的預覽內容 |
| GET | `/api/chat/files/{file_id}/pages/{page}` | 登入（限本人） | PDF 對話檔案的一頁圖片 |
| POST | `/api/chat/files/{file_id}/view-token` | 登入（限本人） | 網頁檔預覽用的短效權杖 |
| GET | `/api/chat/files/{file_id}/view` | 預覽權杖 | 在隔離環境中開啟網頁檔 |
| GET | `/api/llm-connections/providers` | 登入 | 可選的供應商與預設 API 位址、模型 |
| GET | `/api/llm-connections` | 登入 | 自己的個人連線與開放給自己的共用連線 |
| POST | `/api/llm-connections` | 登入 | 新增個人連線 |
| PUT | `/api/llm-connections/{connection_id}` | 登入（限本人） | 更新個人連線 |
| DELETE | `/api/llm-connections/{connection_id}` | 登入（限本人） | 刪除個人連線 |
| POST | `/api/llm-connections/{connection_id}/test` | 登入（個人連線限本人，共用連線限管理員） | 以指定模型測試連線 |
| POST | `/api/llm-connections/discover-models` | 登入 | 向供應商查詢可用的模型名稱 |
| POST | `/api/documents/upload` | 管理員 | 上傳文件並建立索引 |
| GET | `/api/documents/` | 管理員 | 文件清單 |
| POST | `/api/documents/{document_id}/regenerate-summary` | 管理員 | 重新生成 AI 摘要 |
| PUT | `/api/documents/{document_id}/summary` | 管理員 | 手動修訂摘要 |
| DELETE | `/api/documents/{document_id}` | 管理員 | 刪除文件 |
| GET | `/api/documents/{document_id}/preview` | 管理員 | 知識庫文件的預覽內容 |
| GET | `/api/documents/{document_id}/pages/{page}` | 管理員 | PDF 文件的一頁圖片 |
| POST | `/api/documents/rebuild-index` | 管理員 | 從資料庫完整重建索引 |
| GET | `/api/documents/upload-limits` | 管理員 | 單檔上傳上限 |
| POST | `/api/api-tools/parse-spec` | 管理員 | 解析 Swagger 2.0、OpenAPI 3.0～3.2、Arazzo 文件（可先套用 Overlay） |
| POST | `/api/api-tools/import` | 管理員 | 批次匯入工具 |
| GET | `/api/api-tools` | 管理員 | 工具清單 |
| POST | `/api/api-tools` | 管理員 | 手動建立工具 |
| GET | `/api/api-tools/{tool_id}` | 管理員 | 單一工具 |
| PUT | `/api/api-tools/{tool_id}` | 管理員 | 更新工具 |
| PATCH | `/api/api-tools/{tool_id}/toggle` | 管理員 | 切換啟用狀態 |
| DELETE | `/api/api-tools/{tool_id}` | 管理員 | 刪除工具 |
| POST | `/api/api-tools/{tool_id}/test` | 管理員 | 實際呼叫一次工具 |
| GET | `/api/mcp/presets` | 管理員 | MCP 伺服器範本 |
| GET | `/api/mcp/servers` | 管理員 | MCP 伺服器清單 |
| POST | `/api/mcp/servers` | 管理員 | 新增伺服器並探索工具 |
| GET | `/api/mcp/servers/{server_id}` | 管理員 | 單一伺服器 |
| PUT | `/api/mcp/servers/{server_id}` | 管理員 | 更新伺服器 |
| DELETE | `/api/mcp/servers/{server_id}` | 管理員 | 刪除伺服器 |
| POST | `/api/mcp/servers/{server_id}/discover` | 管理員 | 重新探索工具 |
| PATCH | `/api/mcp/servers/{server_id}/toggle` | 管理員 | 切換啟用狀態 |
| POST | `/api/mcp/servers/{server_id}/tools/{tool_name}/test` | 管理員 | 實際呼叫一次 MCP 工具 |
| POST | `/api/mcp/servers/{server_id}/oauth/start` | 管理員 | 開始 OAuth 授權，取得授權網址 |
| GET | `/api/mcp/oauth/callback` | 公開 | OAuth 授權伺服器導回的位址 |
| DELETE | `/api/mcp/servers/{server_id}/oauth` | 管理員 | 清除已保存的 OAuth 權杖 |
| GET | `/api/mcp/oauth/client-metadata.json` | 公開 | AskMiao 的 OAuth Client ID Metadata Document |
| GET | `/api/skills/enabled` | 登入 | 自己可用的啟用中技能名稱與描述 |
| GET | `/api/skills` | 管理員 | 技能清單 |
| GET | `/api/skills/{skill_id}` | 管理員 | 單一技能與 `SKILL.md` 內文 |
| POST | `/api/skills/upload` | 管理員 | 上傳並安裝技能 |
| POST | `/api/skills/upload-folder` | 管理員 | 上傳資料夾，安裝其中的一個或多個技能 |
| PATCH | `/api/skills/{skill_id}/toggle` | 管理員 | 切換啟用狀態 |
| PATCH | `/api/skills/{skill_id}/settings` | 管理員 | 設定腳本執行與可使用的帳號 |
| DELETE | `/api/skills/{skill_id}` | 管理員 | 刪除技能與技能檔案 |
| GET | `/api/admin/users` | 管理員 | 使用者清單 |
| PUT | `/api/admin/users/{user_id}` | 管理員 | 更新使用者 |
| POST | `/api/admin/users` | 管理員 | 新增使用者 |
| PUT | `/api/admin/users/{user_id}/password` | 管理員 | 重設其他帳號的密碼 |
| GET | `/api/admin/users/{user_id}/llm-connections` | 管理員 | 帳號的個人連線與可使用的共用連線 |
| PUT | `/api/admin/users/{user_id}/llm-connections` | 管理員 | 設定帳號可使用的共用連線 |
| DELETE | `/api/admin/users/{user_id}` | 管理員 | 刪除使用者 |
| GET | `/api/admin/llm-connections` | 管理員 | 共用連線清單（含可使用的帳號） |
| POST | `/api/admin/llm-connections` | 管理員 | 新增共用連線 |
| PUT | `/api/admin/llm-connections/{connection_id}` | 管理員 | 更新共用連線或可使用的帳號 |
| DELETE | `/api/admin/llm-connections/{connection_id}` | 管理員 | 刪除共用連線 |
| GET | `/api/admin/system-models` | 管理員 | 文件摘要與 PDF OCR 指定的連線與模型 |
| PUT | `/api/admin/system-models` | 管理員 | 指定或取消文件摘要與 PDF OCR 的連線與模型 |
| GET | `/api/admin/agent-instructions` | 管理員 | 組織指示 |
| PUT | `/api/admin/agent-instructions` | 管理員 | 設定或清除組織指示 |
| GET | `/api/admin/statistics` | 管理員 | 系統統計（快取 180 秒） |
| GET | `/api/admin/conversations` | 管理員 | 最近 50 段對話 |
| GET | `/api/admin/conversations/{conversation_id}/messages` | 管理員 | 任一對話的訊息 |
| DELETE | `/api/admin/conversations/{conversation_id}` | 管理員 | 刪除任一對話 |
| GET | `/api/admin/documents` | 管理員 | 文件清單（新到舊） |
| DELETE | `/api/admin/documents/{document_id}` | 管理員 | 刪除文件 |
| GET | `/api/admin/rag-config` | 管理員 | 目前的檢索參數 |
| GET | `/api/admin/vector-store/info` | 管理員 | 索引基本資訊 |
| GET | `/api/admin/vector-store/statistics` | 管理員 | 索引統計 |
| POST | `/api/admin/vector-store/reindex` | 管理員 | 以現有片段重新計算向量 |
| DELETE | `/api/admin/vector-store/clear` | 管理員 | 清空片段與索引 |
| GET | `/` | 公開 | 存活訊息 |
| GET | `/health` | 公開 | 健康檢查 |

### 已移除的端點

- **`GET /api/tags`**：只回傳 `.env` 設定的系統模型清單，而 `.env` 不再設定任何模型商。帳號可用的模型見 [`GET /api/chat/models`](api/chat.md#get-apichatmodels)，文件摘要與 PDF OCR 使用的模型見 [系統模型](api/admin.md#系統模型)。
- **`GET /api/external-tags`**（不需登入，前端沒有使用）：模型清單改用 `GET /api/chat/models`。
- **WebSocket `/api/chat/ws/{user_id}`**（示範用，前端沒有使用）：對話改用 [`POST /api/chat/send` 的 SSE 串流](api/chat.md#post-apichatsend)。

## 健康檢查

| 方法 | 路徑 | 回應 |
|---|---|---|
| GET | `/` | `{"message": "ChatBot API is running"}` |
| GET | `/health` | `{"status": "healthy", "security_log": "ok"}` |

`security_log` 在安全日誌無法寫入時為 `failing`；狀態碼仍是 `200`，`status` 仍是 `healthy`。

## 錯誤處理

### 回應格式

錯誤回應大多是 JSON，訊息放在 `detail` 欄位：

```json
{"detail": "找不到該自訂 API 工具"}
```

例外是速率限制的 `429`：內容是純文字 `Rate limit exceeded. Please try again later.`，沒有 `detail`。

欄位驗證失敗（`422`）時，`detail` 是錯誤陣列，最多 20 項。每一項只有 `type`、`loc` 與 `msg`（最長 500 字元），不含送出的內容。前端送出聊天訊息失敗時顯示每一項的 `msg`，例如附件過大：

```json
{"detail": [{"type": "missing", "loc": ["body", "content"], "msg": "Field required"}]}
```

### 錯誤代碼機制

未預期的伺服器例外**不會**回傳例外訊息或堆疊（CWE-209 / CWE-497），完整例外只寫入伺服器日誌。用戶端依端點收到下列三種回應之一：

1. **附錯誤代碼**：多數端點回傳一組 12 碼的隨機錯誤代碼，可以用它查詢日誌。代碼包在 `detail` 字串中，沒有獨立的 `error_id` 欄位。狀態碼依端點而定，例如 [`POST /api/api-tools/parse-spec`](api/api-tools.md#post-apiapi-toolsparse-spec) 為 `500`，[`POST /api/mcp/servers/{server_id}/discover`](api/mcp.md#post-apimcpserversserver_iddiscover) 為 `400`：

   ```json
   {"detail": "伺服器內部錯誤，請聯絡系統管理員並提供錯誤代碼（錯誤代碼：9f2c71a4b8de）"}
   ```

2. **固定訊息、沒有錯誤代碼**：部分 `500` 只回傳固定的說明，日誌中沒有代碼可查，例如：
   - 註冊：`註冊失敗: 內部錯誤，請聯絡系統管理員`
   - [`POST /api/documents/rebuild-index`](api/documents.md#post-apidocumentsrebuild-index)：`索引重建失敗: 內部錯誤，請聯絡系統管理員`
   - `POST /api/admin/vector-store/reindex`：`重建失敗: 內部錯誤，請聯絡系統管理員`
3. **`UnhandledErrorMiddleware`**：端點沒有攔截的例外回傳 `500`，內容是 `detail`（含錯誤代碼）、`error_id` 與 `request_id`，例如 [`DELETE /api/documents/{document_id}`](api/documents.md#delete-apidocumentsdocument_id) 刪除文件時移除索引失敗。

`error_id` 欄位的值與訊息中的代碼相同，只出現在：

- 上述第 3 種回應
- 聊天串流的 `error` 事件（見 [`POST /api/chat/send`](api/chat.md#post-apichatsend)）
- [`GET /api/chat/tools`](api/chat.md#get-apichattools) 的 `partial` 回應
- 工具執行結果：[`POST /api/api-tools/{tool_id}/test`](api/api-tools.md#post-apiapi-toolstool_idtest) 與 [`POST /api/mcp/servers/{server_id}/tools/{tool_name}/test`](api/mcp.md#post-apimcpserversserver_idtoolstool_nametest) 的 `result`，以及 Agent 收到的工具結果

回應帶 `X-Request-ID` 標頭，聊天串流的 `error` 事件與工具清單的 `partial` 回應另附同一個 `request_id`。速率限制的 `429` 與 CORS 預檢回應由更外層的中介層產生，沒有這個標頭。依錯誤代碼找到日誌行後，再以該行方括號中的請求 ID 搜尋，就能看到同一個請求的存取紀錄、模型與工具呼叫（見 [架構說明：日誌](architecture.md#日誌與請求追蹤)）。

只描述使用者輸入本身的驗證錯誤（例如 OpenAPI 規格格式不合法）直接回傳可據以修正的訊息。SSRF 防護的拒絕原因可能含伺服器端解析出的內網 IP 或轉址目標，因此 `parse-spec`、自訂 API 工具與 `web_fetch` 遭拒時只說明「SSRF 防護拒絕連線」並附錯誤代碼，完整原因只寫入伺服器日誌。

### 常見狀態碼

| 狀態碼 | 說明 |
|---|---|
| `400` | 請求內容錯誤：名稱重複、規格解析失敗（含 YAML 別名）或超過上限、網址未通過 SSRF 驗證、密碼規則不符、不支援的模型，或個人 API 連線已達 20 個 |
| `400` | 更新工具與 MCP 伺服器時送回 `••••••••`，但沒有已儲存的值，或工具的目標主機已變更 |
| `401` | `Not authenticated`：缺少存取權杖 |
| `401` | `認證權杖無效：驗證失敗`：存取權杖無效、帳號已刪除或停用，或權杖簽發後變更過密碼 |
| `401` | `權杖已被撤銷`：權杖已撤銷，或工作階段已結束 |
| `401` | `需要有效的登入`：大型請求缺少存取權杖，或權杖無效 |
| `401` | `使用者名稱或密碼錯誤`：登入失敗 |
| `403` | 權限不足（`需要管理員權限`）、`ALLOW_REGISTRATION=false` 時的註冊請求（`目前不開放註冊，請聯絡管理員建立帳號`），或網頁檔的預覽連結無效 |
| `404` | 資源不存在（對話、文件、工具、MCP 伺服器、使用者、待核准的工具呼叫），或 `ENABLE_API_DOCS=false` 時的 `/docs`、`/redoc`、`/openapi.json` |
| `408` | 大型請求的本文沒有在時限內傳完（見 [大型請求本文](#大型請求本文)） |
| `409` | 和目前的狀態衝突：對話正在產生回答、要重試的訊息已有後續內容、已有同名技能、技能正在更新、索引正在重建或補建，或 MCP 伺服器的設定在處理期間被變更 |
| `413` | 請求本文超過上限，或使用者的儲存空間已達上限（`儲存空間已達上限，請刪除部分對話或對話檔案後再試`） |
| `422` | 欄位驗證失敗（含長度、數量與大小上限） |
| `429` | 超過速率限制：純文字 `Rate limit exceeded. Please try again later.`，附 `Retry-After: 60` |
| `429` | `登入失敗次數過多，請稍後再試`：密碼錯誤次數過多而暫停登入，`Retry-After` 為剩餘秒數；暫停期間即使密碼正確也一樣 |
| `429` | `密碼錯誤次數過多，請稍後再試`：因同樣原因暫停變更密碼與電子郵件 |
| `429` | `嘗試次數過多，請稍後再試`：註冊或變更電子郵件的次數過多 |
| `429` | 同時進行的數量達到上限：傳送中的大型訊息過多、同一位使用者已有 2 個回答正在產生、同一個回答已在 10 個分頁中接續、預覽時等待處理的檔案過多，或已有 2 個 API 連線測試或模型查詢正在進行 |
| `500` | 未預期例外：`detail` 中附錯誤代碼，或固定的說明（見 [錯誤代碼機制](#錯誤代碼機制)） |
| `503` | `POST /api/auth/refresh` 暫時無法換發權杖（`伺服器暫時無法更新登入狀態，請稍後再試`），登入狀態不變，可以重試 |

自訂 API 工具的執行結果（[`POST /api/api-tools/{tool_id}/test`](api/api-tools.md#post-apiapi-toolstool_idtest) 與 Agent 的工具結果）另有 `status_code` 欄位。它不是 API 本身的 HTTP 狀態碼，測試端點仍回傳 `200`。請求送出後，它是上游回傳的狀態碼；後端自行中止時附 `error`，狀態碼為：

- `400`：參數無效
- `403`：SSRF 防護拒絕
- `500`：未預期例外
- `502`：上游回應超過 1 MiB，或無法取得 OAuth2 存取權杖
- `504`：超過工具的總時限

### 安全回應標頭

回應帶下列標頭，且不帶 `Server` 標頭：

- `X-Content-Type-Options: nosniff`
- `X-Frame-Options: DENY`（回應的 CSP 含 `frame-ancestors` 時不加，目前只有 [網頁檔的隔離預覽](api/chat.md#get-apichatfilesfile_idview)）
- `X-XSS-Protection: 1; mode=block`
- `Referrer-Policy: strict-origin-when-cross-origin`（端點自己設定時沿用）
- `Permissions-Policy: geolocation=(), microphone=(), camera=()`
- `Cache-Control: no-store`（端點自己設定時沿用）

中介層由外而內依序為 SecurityHeaders → CORS → RateLimit → AccessLog（加上 `X-Request-ID`）→ UnhandledError → BodyLimit，因此速率限制的 `429`、超過上限的 `413`、CORS 預檢（`OPTIONS`）與未攔截例外的 `500` 也都帶安全標頭。

## 已知限制

- **`expires_in`**：存取權杖回應的 `expires_in` 固定為 `1800`，不隨 `ACCESS_TOKEN_EXPIRE_MINUTES` 變動。
- **存在記憶體中的狀態**：下列狀態存在單一後端行程的記憶體中，多行程或多台部署時不共享，後端重啟後清空（暫停中的登入隨即解除）：
  - 速率限制計數：最多追蹤 10,000 個來源 IP，最久未活動的先淘汰。
  - 登入失敗節流的計數與暫停狀態：追蹤筆數也有上限，額滿時的處理見 [登入失敗節流](api/auth.md#post-apiauthlogin)。
  - 註冊、變更電子郵件與寄信的次數，以及等待寄出的信。
  - 每位使用者的同時串流數與待核准的工具呼叫。
- **經代理連線時共用來源 IP**：速率限制、登入節流與註冊次數都依來源 IP 計算。未設定 `FORWARDED_ALLOW_IPS` 時，經由 Vite 開發代理或反向代理連線的所有使用者共用同一個來源 IP：
  - 共用速率限制與註冊次數的額度。
  - 依位址的登入失敗次數一起累計，達到門檻時，經由該代理的所有登入都會暫停。
- **儲存空間不會自動清除**：使用者的訊息、回答、研究過程、附件與對話檔案合計達到 200 MiB 後，需刪除對話或對話檔案，才能再送出問題或讓研究助理建立檔案。
- **8.3.0 以前送出的附件**：仍以 base64 存在訊息中，可以照常顯示與帶入前文，但不在對話檔案清單中，研究助理也不能修改。