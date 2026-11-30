# AskMiao API 參考手冊

[繁體中文](api.md) | [English](api_en.md)

> 本文件說明 AskMiao 後端 **9.0.0** 的 REST 與 SSE 串流端點，內容依 `backend/app/api/` 的實際路由撰寫。設定 `ENABLE_API_DOCS=true` 時，後端另外在 `http://localhost:8001/docs`（Swagger UI）與 `http://localhost:8001/redoc` 提供互動測試，OpenAPI 規格位於 `/openapi.json`；這三個路徑不需要登入且會列出所有端點與參數，對外服務時請保持 `ENABLE_API_DOCS=false`（範本值），此時三者一律回傳 `404`。

## 目錄

- [0. 通用約定](#0-通用約定)
- [1. 身分認證 `/api/auth`](#1-身分認證-apiauth)
- [2. 對話與自主研究 `/api/chat`](#2-對話與自主研究-apichat)
- [3. API 連線 `/api/llm-connections`](#3-api-連線-apillm-connections)
- [4. 知識庫文件 `/api/documents`](#4-知識庫文件-apidocuments)
- [5. 自訂 API 工具 `/api/api-tools`](#5-自訂-api-工具-apiapi-tools)
- [6. MCP 伺服器 `/api/mcp`](#6-mcp-伺服器-apimcp)
- [7. Agent Skills `/api/skills`](#7-agent-skills-apiskills)
- [8. 管理後台 `/api/admin`](#8-管理後台-apiadmin)
- [9. 健康檢查](#9-健康檢查)
- [10. 錯誤處理](#10-錯誤處理)
- [11. 已知限制](#11-已知限制)

---

## 0. 通用約定

| 項目 | 說明 |
|---|---|
| 基礎位址 | `http://localhost:8001`（由 `HOST` / `PORT` 決定） |
| 認證方式 | 標頭帶 `Authorization: Bearer <access_token>`；重新整理權杖放在 HttpOnly Cookie `refresh_token`（路徑 `/api/auth`），由瀏覽器自動攜帶 |
| 內容型態 | 檔案上傳為 `multipart/form-data`，對話串流為 `text/event-stream`，下載對話檔案依檔案格式，其餘皆為 `application/json` |
| 時間格式 | ISO 8601，時間為 UTC 但不含時區標記（例如 `2026-09-25T02:30:00`） |
| 速率限制 | 每個來源 IP 每 60 秒 `RATE_LIMIT_PER_MINUTE` 次（預設 60），超過回傳 `429`；來源 IP 預設為實際連線對端，只有設定 `FORWARDED_ALLOW_IPS` 時才採信該代理送來的 `X-Forwarded-For` |
| 請求本文上限 | 一般請求 1 MiB；`POST /api/chat/send` 帶有效存取權杖時放寬，`POST /api/documents/upload`、`POST /api/skills/upload` 與 `POST /api/skills/upload-folder` 只在有效存取權杖的 `is_admin` 聲明為 `true` 時放寬；超過回傳 `413` `{"detail": "請求內容超過大小上限"}`，詳見 [設定參考：資源上限](configuration.md#資源上限) |

### 權限層級

| 層級 | 條件 | 未符合時 |
|---|---|---|
| 公開 | 不需要權杖 | — |
| 登入 | 有效且未撤銷的存取權杖，對應的帳號仍存在並為啟用狀態，且簽發時間不早於該帳號的 `tokens_valid_after` | `401` |
| 管理員 | 資料庫中該帳號的 `is_admin` 為 `true` | `403`（`{"detail": "需要管理員權限"}`） |

> [!NOTE]
> 每次請求都依權杖的 `sub` 從資料庫讀取帳號：帳號被刪除或停用後，已簽發的存取權杖立即失效；`is_admin` 與角色也取自資料庫，變更管理員身分後下一個請求就生效。簽發時間早於帳號 `tokens_valid_after` 的權杖一律回傳 `401`：建立帳號時它等於建立時間（帳號刪除後 id 被新帳號重用時，舊權杖不會對應到新帳號），變更密碼時更新為當下（見 [權杖模型](#權杖模型)）。

### 端點總覽

| 方法 | 路徑 | 權限 | 說明 |
|---|---|---|---|
| GET | `/api/auth/registration` | 公開 | 是否開放自行註冊 |
| POST | `/api/auth/register` | 公開 | 註冊並登入（只在 `ALLOW_REGISTRATION=true` 時開放） |
| POST | `/api/auth/login` | 公開 | 登入 |
| POST | `/api/auth/refresh` | 公開（需 Cookie） | 以重新整理權杖換發權杖 |
| GET | `/api/auth/me` | 登入 | 取得個人資料 |
| PUT | `/api/auth/me` | 登入 | 更新電子郵件 |
| POST | `/api/auth/change-password` | 登入 | 變更密碼 |
| POST | `/api/auth/logout` | 存取權杖（只驗簽章） | 登出並撤銷權杖 |
| POST | `/api/auth/validate-token` | 登入 | 檢查存取權杖是否有效 |
| POST | `/api/chat/send` | 登入 | 送出訊息，以 SSE 串流回應 |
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

> [!NOTE]
> 不需登入的 `GET /api/external-tags` 與示範用的 WebSocket `/api/chat/ws/{user_id}` 已移除（前端都沒有使用）：模型清單請改用 `GET /api/chat/models`，對話一律使用 [2.1 的 SSE 端點](#21-post-apichatsend)。

### 已移除的端點

`GET /api/tags` 已移除：它只回傳 `.env` 設定的系統模型清單，而 `.env` 不再設定任何模型商。帳號可用的模型見 [2.2](#22-get-apichatmodels)，文件摘要與 PDF OCR 使用的模型見 [8.6](#86-系統模型)。

---

## 1. 身分認證 `/api/auth`

### 權杖模型

| 權杖 | 存放位置 | 有效期 | 用途 |
|---|---|---|---|
| 存取權杖（access token） | 回應 JSON 的 `tokens.access_token`，由前端放在 `Authorization` 標頭 | `ACCESS_TOKEN_EXPIRE_MINUTES`（預設 30 分鐘） | 呼叫所有需要登入的端點；內含 `sub`、`username`、`email`、`role`、`is_admin`，但後端只用 `sub` 與 `iat` 對應資料庫帳號，身分與權限以資料庫為準 |
| 重新整理權杖（refresh token） | HttpOnly Cookie `refresh_token`，路徑 `/api/auth` | `REFRESH_TOKEN_EXPIRE_DAYS`（預設 7 天） | 只用於 `POST /api/auth/refresh`，只能使用一次；每次換發都會重設 Cookie |

權杖一律以 RSA-2048 私鑰簽署 RS256，後端無法載入 RSA 金鑰時拒絕啟動。回應 JSON 中的 `tokens.refresh_token` 一律是空字串，真正的重新整理權杖只存在 Cookie 中；`expires_in` 目前固定回傳 `1800`，實際到期時間以權杖內的 `exp` 為準。存取與重新整理權杖的 `iat` 是保留微秒小數的秒數（RFC 7519 的 NumericDate 允許小數，例如 `1791561600.640123`），`exp` 仍為整數秒；自行解析權杖的用戶端不要假設 `iat` 是整數。

**變更密碼會撤銷所有權杖**：`users.tokens_valid_after` 在建立帳號時等於建立時間，變更密碼（[1.6](#16-post-apiauthchange-password)）或管理員停用帳號時更新為當下，之後重新啟用也不會讓舊權杖恢復；簽發時間（`iat`）早於它的存取與重新整理權杖一律回傳 `401`，包括發出這次請求的存取權杖與其他裝置上的工作階段。兩者比對到微秒，與變更密碼同一秒內、但較早簽發的權杖也會失效；變更後才簽發的權杖（例如立刻重新登入）照常有效。變更成功的回應會同時清除重新整理權杖 Cookie，用戶端必須以新密碼重新登入（前端會清除登入狀態並導回登入頁）。

### 1.1 POST /api/auth/register

註冊新帳號，成功後直接登入：回傳存取權杖，並把重新整理權杖寫入 Cookie。新帳號一律是一般使用者。

只有必填設定 `ALLOW_REGISTRATION` 為 `true` 時才開放註冊；設為 `false`（範本值）時回傳 `403` 並寫入安全日誌（`REGISTER_REJECTED`），帳號（含第一位管理員）改由管理員在 `backend/` 下執行 `python scripts/create_user.py --username <名稱> --email <電子郵件>` 建立：密碼以互動方式輸入兩次，套用與註冊相同的規則，加上 `--admin` 則建立管理員（見 [設定參考：註冊與建立帳號](configuration.md#註冊與建立帳號)）。用戶端可先以 [1.9](#19-get-apiauthregistration) 查詢是否開放註冊。

**請求主體**

| 欄位 | 型態 | 必填 | 規則 |
|---|---|---|---|
| `username` | string | 是 | 3–50 字元，只能包含中文、英文字母、數字、底線與連字號（其他語系文字與全形字母不接受） |
| `email` | string | 是 | 合法的電子郵件格式 |
| `password` | string | 是 | 8–256 字元，且包含大寫字母、小寫字母與數字 |

**回應**：`201 Created`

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

| 狀態碼 | 情況 |
|---|---|
| `400` | `使用者名稱已被使用`、`電子郵件已被使用`，或密碼強度不足（例如 `密碼必須包含至少一個大寫字母`） |
| `403` | `目前不開放註冊，請聯絡管理員建立帳號`（`ALLOW_REGISTRATION=false`） |
| `422` | 欄位格式錯誤（長度、字元、電子郵件格式） |

### 1.2 POST /api/auth/login

以使用者名稱**或**電子郵件登入。

**請求主體**：`{"username": "miao_user", "password": "Secret123"}`（`username` 最多 254 字元，`password` 最多 256 字元）

**回應**：`200 OK`，結構同註冊（`message` 為 `登入成功`），並更新 `last_login`。以舊版 bcrypt 雜湊儲存的密碼會在登入成功時自動改存為 Argon2。

**登入失敗節流**：

- 失敗次數依登入識別與來源 IP 分別計算。登入識別是 `username` 欄位的值（去除前後空白、不分大小寫；使用者名稱與電子郵件各自計數），不存在的帳號同樣計數；來源 IP 的判定方式與速率限制相同（見 [0. 通用約定](#0-通用約定)）。
- 在 `LOGIN_FAILURE_WINDOW_SECONDS` 秒內，同一識別失敗達 `LOGIN_MAX_FAILURES_PER_ACCOUNT` 次，或同一來源 IP 失敗達 `LOGIN_MAX_FAILURES_PER_ADDRESS` 次時，該識別或 IP 的登入暫停 `LOGIN_LOCKOUT_SECONDS` 秒。達到門檻的那次請求仍回傳 `401`；暫停期間的登入請求一律回傳 `429`，`Retry-After` 為剩餘秒數（無條件進位），即使密碼正確也不驗證，回應不透露密碼是否正確。到期後自動解除並重新計數；暫停只影響登入，已簽發的權杖照常有效。
- 登入成功只清除該識別的失敗紀錄，同一 IP 對其他識別的失敗仍然計數。經由代理連線而所有使用者共用同一個來源 IP 時，依位址的門檻要設得比依帳號的寬。
- 這四個設定都是必填（最小值 1），`backend/.env.example` 的範本值依序為 `5`、`20`、`900`、`900`，詳見 [設定參考：登入失敗節流](configuration.md#登入失敗節流)。

| 狀態碼 | 情況 |
|---|---|
| `401` | `使用者名稱或密碼錯誤`（帳號不存在、密碼錯誤或帳號停用時都回傳相同訊息） |
| `422` | 欄位超過長度上限 |
| `429` | `登入失敗次數過多，請稍後再試`：該識別或來源 IP 的登入暫停中，回應附 `Retry-After` 標頭 |

> [!NOTE]
> 失敗計數與暫停狀態存在後端行程的記憶體中，後端重啟後清空，多行程部署時各自計算；追蹤的登入識別與來源 IP 各最多 10,000 個，超過時最久沒有新失敗的先淘汰，它的失敗紀錄與暫停一併清除。

### 1.3 POST /api/auth/refresh

從 Cookie 讀取重新整理權杖，換發新的存取權杖並重設 Cookie，不需要 `Authorization` 標頭。權杖同樣依 `sub` 對應資料庫帳號（帳號須存在且啟用，簽發時間不早於 `tokens_valid_after`），用過的重新整理權杖立即寫入撤銷名單，重複使用會回傳 `401`。

**回應**：`200 OK`

```json
{
  "access_token": "eyJhbGciOiJSUzI1NiIs...",
  "refresh_token": "",
  "token_type": "bearer",
  "expires_in": 1800
}
```

| 狀態碼 | 情況 |
|---|---|
| `401` | `找不到重新整理權杖`、`重新整理權杖類型無效`、`權杖已被撤銷`（含已用過的權杖），或 `認證權杖無效：驗證失敗`（簽章無效、已過期、帳號不存在或已停用，或簽發後變更過密碼）；其他錯誤為 `重新整理權杖失敗` |

### 1.4 GET /api/auth/me

取得目前登入者的個人資料（`UserProfile`：`id`、`username`、`email`、`role`、`is_active`、`is_admin`、`created_at`、`last_login`）。

### 1.5 PUT /api/auth/me

更新電子郵件；變更密碼改用 [1.6](#16-post-apiauthchange-password)。

| 欄位 | 型態 | 必填 | 說明 |
|---|---|---|---|
| `email` | string | 否 | 新的電子郵件，不可與他人重複 |

**回應**：`200 OK`，回傳更新後的 `UserProfile`。電子郵件已被使用時回傳 `400`：`該電子郵件已被使用`。變更電子郵件不影響權杖。

### 1.6 POST /api/auth/change-password

| 欄位 | 型態 | 必填 | 說明 |
|---|---|---|---|
| `current_password` | string | 是 | 目前的密碼 |
| `new_password` | string | 是 | 新密碼，規則同註冊 |
| `confirm_password` | string | 是 | 須與 `new_password` 相同，否則回傳 `422` |

**回應**：`200 OK` `{"message": "密碼修改成功，所有裝置都需要以新密碼重新登入", "success": true}`；目前密碼錯誤時回傳 `400` `目前的密碼錯誤`；新密碼少於 8 字元或超過 256 字元時由欄位驗證回傳 `422`，缺少大寫字母、小寫字母或數字時回傳 `400` 與密碼強度訊息。

變更成功後，該帳號所有已簽發的權杖（含這次請求使用的存取權杖與其他裝置上的工作階段）立即失效，回應同時清除重新整理權杖 Cookie，用戶端必須以新密碼重新登入（見 [權杖模型](#權杖模型)）。

### 1.7 POST /api/auth/logout

把 `Authorization` 標頭中的存取權杖與 Cookie 中的重新整理權杖寫入撤銷名單（保留到各自到期為止），並刪除 Cookie。

存取權杖只驗簽章與類型，不檢查是否過期、是否已撤銷或帳號狀態，因此存取權杖過期後仍能登出：重新整理權杖照樣撤銷、Cookie 照樣清除（已過期的存取權杖本來就無效，不會再寫入撤銷名單）。`Authorization` 標頭仍為必要，跨站表單無法觸發登出。

**回應**：`200 OK` `{"message": "登出成功", "success": true}`

| 狀態碼 | 情況 |
|---|---|
| `401` | 缺少 `Authorization` 標頭（`Not authenticated`）、簽章無效（`認證權杖無效：驗證失敗`），或不是存取權杖（`權杖類型無效`） |

> [!NOTE]
> 撤銷名單存在後端行程的記憶體中（最多 100,000 筆，滿了先淘汰最早到期者），後端重啟後會清空，尚未過期的舊權杖會重新有效。變更密碼造成的失效以資料庫中的 `tokens_valid_after` 判斷，不受重啟影響。

### 1.8 POST /api/auth/validate-token

**回應**：`200 OK` `{"message": "權杖有效", "success": true}`；權杖無效時回傳 `401`。

### 1.9 GET /api/auth/registration

回傳是否開放自行註冊，不需要登入，值即 `ALLOW_REGISTRATION`。前端據此決定登入頁是否顯示註冊入口；未開放或查詢失敗時，註冊頁改為顯示說明。

**回應**：`200 OK` `{"enabled": false}`

---

## 2. 對話與自主研究 `/api/chat`

### 2.1 POST /api/chat/send

送出訊息並啟動 `ResearchAgent`。回應為 **Server-Sent Events** 串流（`Content-Type: text/event-stream`，附 `Cache-Control: no-cache` 與 `X-Accel-Buffering: no`）。

**請求主體**

| 欄位 | 型態 | 必填 | 預設 | 說明 |
|---|---|---|---|---|
| `content` | string | 是 | — | 使用者的問題，最多 20,000 字元；以 `/技能名稱` 開頭且該技能已啟用時，先載入該技能並去掉前綴，研究過程記錄 `activate_skill` 步驟 |
| `conversation_id` | integer | 否 | `null` | 對話 ID；留空、不存在或不屬於自己時會建立新對話 |
| `connection_id` | integer | 是 | — | 要使用的 API 連線，必須是自己的個人連線或開放給自己的共用連線（見 [2.2](#22-get-apichatmodels)），否則回傳 `400` `找不到這個 API 連線，或你沒有使用權限` |
| `model_name` | string | 是 | — | 要使用的模型，必須在該連線的模型清單內，否則回傳 `400` `這個 API 連線沒有提供此模型`；不會改用其他連線或系統模型 |
| `reasoning_effort` | string | 否 | `medium` | 推理程度，依供應商對應後傳給模型，見下方說明 |
| `mode` | string | 否 | `research` | `research` 為查證模式；`agent` 為代理模式，改用代理的系統提示詞並多一個 `update_plan` 工具，見 [系統架構：代理模式](architecture.md#代理模式)；其他值回傳 `422` |
| `allow_web` | boolean | 否 | `true` | 這次提問能不能上網（聊天頁輸入框旁的「上網」開關）：`true` 時提供 `web_search` 與 `web_fetch`，系統提示詞要求知識庫查不到而問題可能是公開資訊時接著上網查；`false` 時不提供，呼叫也會被拒絕，系統提示詞告訴模型使用者關閉了上網。伺服器 `ENABLE_WEB_SEARCH=false` 時兩者都不提供，也不附上網路規則 |
| `attachments` | array | 否 | `[]` | 附件，最多 5 個，見下表 |

`attachments[]` 欄位：

| 欄位 | 型態 | 說明 |
|---|---|---|
| `filename` | string | 檔名，最多 255 字元 |
| `file_type` | string | MIME 類型，最多 255 字元；`image/png`、`image/jpeg`、`image/gif`、`image/webp` 交給視覺模型，`image/svg+xml` 與非圖片類型抽取文字；其他圖片類型（例如 BMP、TIFF）不讀取，改告知模型請使用者改用 PNG、JPEG、GIF 或 WebP |
| `file_size` | integer | 選填，檔案大小 |
| `data_url` | string | 選填，必須是 base64 編碼的 `data:` URL（`http(s)://` 等遠端網址一律拒絕），解碼後單一附件最多 15 MiB、同一則訊息合計最多 20 MiB；圖片必須提供 |
| `content` | string | 選填，已擷取好的純文字，最多 50,000 字元；未提供時由 `data_url` 解碼後擷取（PDF 最多 OCR 20 頁） |
| `file_id` | integer | 只出現在回應中：附件存成的對話檔案編號；請求中帶的值一律忽略 |

帶 `data_url` 的非圖片附件會解碼後存成這個對話的檔案（`origin` 為 `user`，見 [2.10](#210-get-apichatconversationsconversation_idfiles)），研究助理可以讀取、修改成新版本，使用者可以重新下載；使用者訊息只記下 `file_id`，不再保存 base64。檔名會去掉路徑與不允許的字元；沒有副檔名的檔案也會保存，但研究助理只能讀取支援的格式。圖片附件照舊以 `data_url` 存在訊息中。

每個附件放進模型脈絡的文字最多 50,000 字元，超過的部分截斷。由 `data_url` 擷取文字時套用比管理員上傳更嚴格的聊天附件解析預算（例如 `.docx`、`.pptx`、`.xlsx` 解壓總量最多 64 MiB，`.docx`、`.pptx` 會建成 DOM 的 XML 合計最多 8 MiB），整個後端行程同時最多解析 2 個附件，其餘排隊等候；超過預算的附件不會讓請求失敗，而是以「附件超過解析上限，未讀取內容」告知模型；無法讀取的附件（例如無效的 Office 文件、PDF 有密碼保護或沒有可擷取的文字）同樣不讓請求失敗，而是以「附件未讀取內容」與原因告知模型。擷取出的文字（每個最多 50,000 字元）存回該則使用者訊息附件的 `content`，[2.7](#27-get-apichatconversationsconversation_idmessages) 的回應會帶出；之後在同一段對話提問時隨前文帶入，先前附件的文字從最新的訊息往前合計最多 50,000 字元。完整上限見 [設定參考：資源上限](configuration.md#資源上限)。

| 狀態碼 | 情況 |
|---|---|
| `400` | `model_name` 不在可用模型清單內；附件檔名去掉不允許的字元後是空白，或這個對話的檔案將超過 100 個 |
| `413` | 請求本文超過上限（未帶有效存取權杖時為 1 MiB），或這位使用者存在資料庫的附件與對話檔案總量將超過 200 MiB（`附件儲存空間已達上限…`） |
| `422` | 欄位驗證失敗：訊息過長、附件過多或過大、`data_url` 不是 base64 `data:` URL 等 |
| `429` | 這位使用者已有 2 個回答正在串流 |

**`reasoning_effort` 的處理**：前端提供 `none`、`low`、`medium`、`high`、`xhigh`、`max` 六檔；後端接受 `none`、`minimal`、`low`、`medium`、`high`、`xhigh`、`max`，其他值不會傳給模型。各供應商的對應：OpenAI 與 Microsoft Foundry 的 GPT 模型直接傳送（`gpt-6*` 與 Foundry 上的 GPT 走 Responses API，`none` 只有 `luna` 系列接受，其餘改送 `low`；`minimal` 一律改送 `low`），Claude 送 `output_config.effort`（`none`、`minimal` 改送 `low`），Gemini 對應到 `minimal` 至 `high`（`none` 改 `minimal`，`xhigh`、`max` 改 `high`），Ollama 對應到 `think`（`none` 為 `false`，`xhigh`、`max` 改 `high`），vLLM 直接傳送（由 vLLM 依模型的對話範本套用，例如 `none` 會關閉 Qwen3 的思考）；Foundry 上非 OpenAI 的模型不送。使用 Chat Completions 的 OpenAI 模型中，`gpt-5.x`（名稱含 `gpt-5.`）在帶工具呼叫時一律改送 `none`；原始的 `gpt-5`、`gpt-5-mini`、`gpt-5-nano` 不接受 `none`、`xhigh`、`max`，選 `none` 時改送 `minimal`，選 `xhigh`、`max` 時改送 `high`，其他情況照使用者的選擇傳送。

#### SSE 事件

每個事件的格式為 `event: <名稱>\ndata: <JSON>\n\n`，依序如下：

| 事件 | 時機 | `data` 欄位 |
|---|---|---|
| `start` | 使用者訊息已存入資料庫 | `conversation_id`、`user_message_id`、`attachment_file_ids`（依 `attachments` 的順序，存成對話檔案的附件為檔案編號，其餘為 `null`） |
| `step_start` | 每次工具呼叫開始 | `step`（從 1 起算）、`tool`、`arguments`；模型在這一輪呼叫工具時附帶說明文字時，該輪第一個步驟另有 `note`；子代理的步驟另有 `agent`（例如 `子任務 1：國內出差`） |
| `approval_required` | 工具需要核准，Agent 暫停等待（見 [2.9](#29-post-apichatapprovalsapproval_id)） | `approval_id`、`step`、`tool`、`kind`、`tool_display_name`、`target`、`arguments` |
| `approval_resolved` | 使用者回覆或等待逾時 | `approval_id`、`approved`（逾時為 `false`）、`remember` |
| `question` | 代理模式中模型以正確格式呼叫 `ask_user`，Agent 暫停等待回答（見 [2.17](#217-post-apichatquestionsquestion_id)） | `question_id`、`step`、`question`、`options`（可能是空陣列） |
| `question_resolved` | 使用者回答或等待逾時 | `question_id`、`answered`（逾時為 `false`） |
| `plan` | 代理模式中模型以正確格式呼叫 `update_plan` | `items`：整份計畫，每步為 `{step, status}`，`status` 為 `pending`、`in_progress` 或 `completed` |
| `step_end` | 每次工具呼叫結束 | `step`、`tool`、`arguments`、`output_preview`（結果 JSON 的前 300 字）、`duration_seconds`、`status`（`success` / `error`），以及 `step_start` 帶過的 `note` |
| `file` | 對話檔案工具成功，緊接在該次 `step_end` 之後 | `action`（`created`、`updated`、`deleted`）、`file`（檔案物件，見 [2.10](#210-get-apichatconversationsconversation_idfiles)） |
| `token` | 答案文字 | `content` |
| `answer_reset` | 先前以 `token` 送出的文字是草稿，要清掉：那一輪模型最後仍要呼叫工具，或模型呼叫失敗 | 無（空物件） |
| `sources` | 答案完成後 | `sources`（來源名稱，去重）、`sources_detail`（見下表） |
| `done` | 助理訊息已存入資料庫；串流期間對話已被刪除時不儲存 | `message_id`（未儲存時為 `null`）、`conversation_id`、`answer`、`sources`、`sources_detail`、`research_trace`（所有 `step_end` 的內容）、`plan`（最後一次的計畫，沒有時為 `null`）、`files`（所有 `file` 事件的內容） |
| `error` | API 層發生未預期例外；或串流開始時已沒有可用的串流名額（這位使用者已有 2 個回答正在串流），此時在 `start` 之前送出並結束串流 | `detail`（含錯誤代碼的訊息）、`error_id`、`request_id`；沒有串流名額時只有 `detail` |

`sources_detail` 只列答案以 `[n]` 實際引用的條目，依第一次引用的順序排列；沒有任何引用時 `sources` 與 `sources_detail` 都是空陣列。每筆的欄位依來源而定：

| 來源工具 | 欄位 |
|---|---|
| `search_knowledge_base` | `citation`、`source`（檔名）、`chunk`（段落序號）、`score`、`snippet`（前 200 字） |
| `filter_and_count_records` | `citation`、`source`、`snippet` |
| `web_search`、`web_fetch` | `citation`、`source`（網頁標題或網址）、`url`、`snippet` |

`approval_required` 的 `tool_display_name` 是工具的顯示名稱（MCP 工具為 `<伺服器顯示名稱> → <工具名稱>`），`kind` 是工具類別，`target` 標出這次呼叫實際送往的位置：

| 工具 | `kind` | `target` 格式 | 範例 |
|---|---|---|---|
| 自訂 API 工具 | `custom_api` | HTTP 方法與工具設定網址的主機（有指定埠號時含埠號，不含路徑與查詢字串） | `POST api.example.com` |
| MCP 伺服器（`http` / `sse`） | `mcp` | 大寫的傳輸方式與伺服器網址的主機 | `HTTP mcp.example.com:8443` |
| MCP 伺服器（`stdio`） | `mcp` | `本機指令` 加上指令的檔名（不含路徑與參數） | `本機指令 npx` |
| `run_skill_script` | `skill_script` | `本機指令` 加上直譯器 | `本機指令 python` |
| `delete_conversation_file` | `file` | 檔案編號與檔名；這個對話沒有此檔案時註明 | `#5「採購合約.docx」` |

**串流範例**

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

**行為細節**

- 每一輪呼叫模型時，文字超過 300 字（`MAX_STEP_NOTE_CHARS`，比工具呼叫前的一句進度說明長）就開始以多個 `token` 事件邊生成邊送出；那一輪最後仍要呼叫工具或模型呼叫失敗時，送出 `answer_reset`，用戶端要清掉這次助理訊息已收到的文字。較短的答案在該輪結束時以**一個** `token` 事件整段送出；模型回傳空內容而改請它重新作答時，同樣以多個 `token` 事件逐段串流。`done` 的 `answer` 是移除未知引用編號後的最終答案，用戶端應以它取代串流累積的內容。
- 模型呼叫失敗或串流中斷時，錯誤會以 `token` 事件夾帶錯誤代碼送出（例如 `在執行自主研究時遇到連線異常（錯誤代碼：…）`），而不是 `error` 事件；伺服器日誌可依代碼查到完整例外。研究過程已有步驟時，改請模型根據已取得的資料回答，回答最後附上 `[模型呼叫失敗，回答可能不完整（錯誤代碼：…）]`；模型沒有產生任何文字時，回答為 `[模型沒有產生回答內容，請重新提問或改用其他模型]`。
- 助理訊息在串流完成後才寫入資料庫。用戶端中途中斷連線（例如按下「停止」）時，這次的回答不會儲存，使用者訊息則已存入。
- 新對話的標題是第一則訊息的前 50 字，超過 50 字時再加上 `...`。
- 助理訊息的 `sources`、`sources_detail`、`research_trace` 與 `plan` 會以 JSON 存入訊息的 `context_used` 資料庫欄位；附件資訊則存在使用者訊息的 `context_used`。API 回應只提供解析後的欄位，不再回傳原始的 `context_used`。
- 每次工具結果放進模型脈絡前最多 20,000 字元，超過的部分截斷。
- 串流期間後端會先把資料庫連線還給連線池，結束時再取得連線儲存回答。

### 2.2 GET /api/chat/models

需要登入。回傳這個帳號可用的 API 連線與各自的模型：先列個人連線，再列開放給它的共用連線（見 [設定參考：API 連線](configuration.md#api-連線)）。共用連線不回傳 API 位址。

```json
{
  "connections": [
    {"id": 3, "name": "我的 OpenAI", "provider": "openai", "scope": "personal", "models": ["gpt-6-sol"]},
    {"id": 1, "name": "公司 Ollama", "provider": "ollama", "scope": "shared", "models": ["qwen3:8b"]}
  ],
  "web_search_enabled": true
}
```

`web_search_enabled` 是伺服器的 `ENABLE_WEB_SEARCH`；前端在它為 `true` 時才在輸入框旁顯示「上網」開關。

### 2.3 GET /api/chat/tools

取得 Agent 目前可用的工具定義（需登入），格式為 OpenAI Function Calling 的 `tools` 結構，包含：

- 內建工具 `search_knowledge_base`、`filter_and_count_records`、`web_search`、`web_fetch`（`ENABLE_WEB_SEARCH=false` 時不含後兩者）。`search_knowledge_base` 的說明會列出知識庫中每份文件的檔名與 AI 摘要，幫助模型判斷該查哪份文件。
- 啟用中的自訂 API 工具（說明前綴 `[自訂 API]`）。
- 啟用中 MCP 伺服器的已探索工具，名稱為 `mcp_<伺服器>_<工具>`（說明前綴 `[MCP 工具]`）。
- 啟用中的 MCP 伺服器有已探索的 resources 或 prompts 時，另有 `read_mcp_resource`（參數 `server`、`uri`）與 `get_mcp_prompt`（參數 `server`、`name`、`arguments`），說明中列出可用的項目（見 [伺服器物件](#伺服器物件)）。
- 呼叫者看得到、啟用且檔案存在的 Agent Skills 時，另有 `activate_skill` 與 `read_skill_resource`；其中有開啟 `allow_scripts` 的技能時再加上 `run_skill_script`（見 [7. Agent Skills](#7-agent-skills-apiskills)）。沒有時這些工具都不出現。

對話檔案工具（`list_conversation_files`、`read_conversation_file`、`create_conversation_file`、`edit_conversation_file`、`delete_conversation_file`）只在 `POST /api/chat/send` 的研究過程中提供，因為需要對話 id，這個端點的回應不含它們（見 [2.10](#210-get-apichatconversationsconversation_idfiles)）。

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

載入技能、自訂 API 工具或 MCP 工具失敗時只寫入伺服器日誌並略過失敗的部分，`status` 仍為 `success`。只有取得 RAG 系統或它的研究流程失敗時，`status` 才是 `partial`，另附 `error`、`error_id` 與 `request_id`；此時 `tools` 改由新建的工具登錄產生，仍包含技能、自訂 API 與 MCP 工具。

### 2.4 GET /api/chat/conversations

取得自己的對話清單，依最後更新時間由新到舊排列，最多 **200** 段；`messages` 一律為空陣列，訊息請以 [2.7](#27-get-apichatconversationsconversation_idmessages) 取得。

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

建立空白對話，不需要請求主體，標題為 `DEFAULT_CONVERSATION_TITLE`（預設「新對話」）。回傳對話物件（`messages` 為空陣列）。

### 2.6 GET /api/chat/conversations/{conversation_id}

取得單一對話，`messages` 一律為空陣列，訊息請以 [2.7](#27-get-apichatconversationsconversation_idmessages) 取得。對話不存在或不屬於自己時回傳 `404` `找不到該對話`。

### 2.7 GET /api/chat/conversations/{conversation_id}/messages

分頁取得訊息。

| 查詢參數 | 預設 | 說明 |
|---|---|---|
| `limit` | `100` | 取回的訊息數，最多 500 |
| `offset` | `0` | 從最新一則往回略過的數量 |

回傳最新的 `limit` 則訊息（依時間先後排列），以 `offset` 往前翻頁。對話不存在或不屬於自己時回傳空陣列。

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

訊息物件的 `sources`、`sources_detail`、`research_trace`、`plan`、`files` 與 `attachments` 由資料庫的 `context_used` 欄位解析而來；回應中的 `context_used` 一律為 `null`（原始內容可能含圖片附件的 base64，不再重複輸出）。使用者訊息的 `attachments` 保留送出時的欄位，`content` 為附件抽出的文字（每個最多 50,000 字元）；存成對話檔案的附件改帶 `file_id`、沒有 `data_url`，圖片與舊版訊息的附件仍帶 `data_url`。助理訊息的 `files` 是這次回答的 `file` 事件（沒有時為 `null`）；檔案之後被刪除時，事件仍會保留，以 [2.10](#210-get-apichatconversationsconversation_idfiles) 的清單為準。`reasoning_effort` 不會儲存，一律為 `null`。

### 2.8 DELETE /api/chat/conversations/{conversation_id}

刪除自己的對話、所有訊息與對話檔案。

**回應**：`200 OK` `{"message": "對話已刪除"}`；找不到時回傳 `404`。

### 2.9 POST /api/chat/approvals/{approval_id}

核准或拒絕 Agent 暫停等待中的工具呼叫。自訂 API 工具與 MCP 伺服器設有 `requires_approval` 旗標（見 [工具物件](#工具物件) 與 [伺服器物件](#伺服器物件)）；Agent 要呼叫這類工具時，`POST /api/chat/send` 的串流先送出 `approval_required` 事件並暫停，等使用者以此端點回覆，再送出 `approval_resolved` 事件。設計背景見 [ADR-0006](adr/0006-tool-call-approval.md)。

**請求主體**：`{"approved": true, "remember": false}`（`approved` 為 `false` 表示拒絕；`remember` 選填，核准時設為 `true` 表示這次提問中再呼叫同一個工具不再詢問）

**回應**：`200 OK` `{"approval_id": "…", "approved": true, "remember": false}`

| 狀態碼 | 情況 |
|---|---|
| `404` | `找不到待核准的工具呼叫，可能已逾時或已處理`：`approval_id` 不存在、已處理、已逾時，或不是由目前登入者發問的串流所建立 |

- 只有發問的使用者能處理自己的項目，管理員也不能代為核准。
- 300 秒內沒有回覆視為拒絕；使用者中斷串流時，等待中的項目一併取消。
- 拒絕或逾時時工具不會執行，Agent 收到「使用者未核准」的工具結果後改以已取得的資料回答。
- 沒有可核准的使用者時（非互動式呼叫），需要核准的工具一律不執行。
- `delete_conversation_file` 一律需要核准，技能的 `allowed-tools` 也不能免除；拒絕時檔案不會刪除。
- `run_skill_script` 預設需要核准（`target` 為 `本機指令 <直譯器>`）；技能的 `allowed-tools` 列出 `run_skill_script` 時，該技能啟用後，它的腳本在同一次提問的其餘過程中不再要求核准。`read_mcp_resource`、`get_mcp_prompt` 依該 MCP 伺服器的 `requires_approval`。
- 技能啟用後，它的 `allowed-tools` 列出的工具名稱在同一次提問的其餘過程中不再要求核准（`delete_conversation_file` 除外，見 [技能物件](#技能物件)）。
- `remember` 只在同一次提問（同一個串流）中有效，下一次提問重新詢問；`run_skill_script` 以技能為單位記住；`delete_conversation_file` 一律不記住，每次都要核准。
- 待核准項目存在後端行程的記憶體中，後端重啟後失效。

### 2.10 GET /api/chat/conversations/{conversation_id}/files

列出對話中的檔案：使用者上傳的文件類附件，以及研究助理以檔案工具建立或修改的檔案，依建立順序排列。對話不存在或不屬於自己時回傳 `404` `找不到該對話`。

```json
{
  "files": [
    {"id": 5, "filename": "採購合約.docx", "media_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "size_bytes": 36768, "origin": "user", "version": 1, "parent_id": null, "created_at": "2026-11-08T14:45:09.716075"},
    {"id": 6, "filename": "採購合約 v2.docx", "media_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "size_bytes": 36768, "origin": "assistant", "version": 2, "parent_id": 5, "created_at": "2026-11-08T14:45:51.204117"}
  ]
}
```

| 欄位 | 說明 |
|---|---|
| `origin` | `user` 為使用者上傳的附件，`assistant` 為研究助理建立或修改 |
| `version`、`parent_id` | 研究助理修改檔案時一律另存新版本：`parent_id` 是修改來源，`version` 依同一系列遞增，檔名加上 ` v<n>`；原檔不變 |

研究助理可以建立 `.md`、`.txt`、`.csv`、`.json`、`.html`、`.docx`、`.xlsx`、`.pptx`、`.pdf`，修改時用文字取代（文字檔、`.docx`、`.pptx`）、儲存格修改（`.xlsx`）或整份重寫，PDF 只能整份重寫；各格式的做法與上限見 [系統架構：對話檔案](architecture.md#對話檔案)。單一檔案最多 15 MiB，每個對話最多 100 個檔案，與附件共用每位使用者 200 MiB 的空間。

### 2.11 GET /api/chat/files/{file_id}

下載自己的對話檔案。回應本文是檔案內容，標頭為：

| 標頭 | 值 |
|---|---|
| `Content-Type` | 依副檔名從允許清單決定；`.html`、`.htm`、`.css`、`.js`、`.ts`、`.py` 一律為 `text/plain; charset=utf-8`，不在清單中的為 `application/octet-stream` |
| `Content-Disposition` | `attachment`，非 ASCII 檔名以 `filename*=UTF-8''…` 編碼 |
| `Cache-Control` | `private, no-store` |
| `X-Content-Type-Options` | `nosniff` |

檔案不存在或不屬於自己時回傳 `404` `找不到這個檔案`。

### 2.12 DELETE /api/chat/files/{file_id}

刪除自己的對話檔案，同一系列的其他版本不受影響。研究助理要刪除檔案時必須經過核准（見 [2.9](#29-post-apichatapprovalsapproval_id)），使用者自己以此端點刪除則不需要。

**回應**：`200 OK` `{"file": {…}}`（被刪除的檔案物件）；檔案不存在或不屬於自己時回傳 `404` `找不到這個檔案`。

### 2.13 GET /api/chat/files/{file_id}/preview

取得自己的對話檔案的預覽內容。後端把檔案轉成結構化的 JSON，前端依 `type` 排版，不會把檔案內容當成 HTML 插入頁面；檔案不存在或不屬於自己時回傳 `404` `找不到這個檔案`。

| `type` | 適用格式 | 其他欄位 |
|---|---|---|
| `pages` | `.pdf` | `page_count`；各頁圖片以 [2.14](#214-get-apichatfilesfile_idpagespage) 取得 |
| `document` | `.docx` | `blocks`：`heading`（`level`、`runs`）、`paragraph`（`runs`）、`list_item`（`ordered`、`level`、`runs`）、`table`（`rows`、`truncated`），`runs` 為 `{text, bold, italic}`；`truncated` |
| `sheets` | `.xlsx`、`.csv` | `sheets`：`{name, rows, truncated}`，儲存格一律轉成文字（公式顯示計算結果；沒有快取結果時為空白） |
| `slides` | `.pptx` | `slides`：`{number, title, items, notes, images}`，`items` 為 `{type: "text", level, text}` 或表格；`images` 是這一頁的圖片數，預覽不含圖片；`truncated` |
| `markdown`、`text` | `.md`、文字檔與其他可以解碼成文字的檔案 | `text`、`truncated` |
| `html` | `.html`、`.htm` | `text`（原始碼，以 UTF-8 解讀，無法解讀的位元組顯示為 `�`）、`truncated`；網頁畫面以 [2.15](#215-post-apichatfilesfile_idview-token) 取得隔離預覽的網址 |
| `unsupported` | 其他二進位檔、損毀或有密碼的檔案 | `reason` |

文字最多 200,000 字元，表格最多 500 列、50 欄，文件與簡報最多 5,000 個區塊，超過時 `truncated` 為 `true`。Office 檔案的解壓與 XML 預算與聊天附件相同，解析與聊天附件、對話檔案工具共用「整個行程同時最多解析 2 個檔案」的上限。

### 2.14 GET /api/chat/files/{file_id}/pages/{page}

把自己的 PDF 對話檔案的第 `page` 頁（從 1 起算）轉成 PNG 回傳，`Cache-Control: private, no-store`。解析度為 120 dpi，最長邊不超過 2,000 像素。不是 PDF、頁碼超出範圍、檔案不存在或不屬於自己時回傳 `404`。

### 2.15 POST /api/chat/files/{file_id}/view-token

為自己的網頁檔（`.html`、`.htm`）取得預覽用的短效權杖，回應為 `{"token": "…", "expires_in": 300}`。其他格式回傳 `400` `只有網頁檔（.html）可以預覽成網頁`。權杖以 `TOOL_SECRETS_KEY` 加密，只對這個檔案與這位使用者有效，5 分鐘後失效。

### 2.16 GET /api/chat/files/{file_id}/view

以 `?token=` 開啟網頁檔，給前端的 `<iframe sandbox="allow-scripts">` 使用，不需要 `Authorization` 標頭。權杖無效、過期、不是這個檔案或帳號已停用時回傳 `403` `預覽連結無效或已過期，請重新開啟預覽`。回應為 `text/html`，並帶：

| 標頭 | 值 |
|---|---|
| `Content-Security-Policy` | `sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:; base-uri 'none'; form-action 'none'; frame-ancestors 'self' <ALLOWED_ORIGINS>` |
| `Cache-Control` | `private, no-store` |
| `Referrer-Policy` | `no-referrer` |

網頁在獨立的 opaque origin 中執行：腳本可以運作，但讀不到 AskMiao 的 Cookie 與 `localStorage`，也不能連線、送出表單或載入外部資源。這個回應有 `frame-ancestors`，因此不帶 `X-Frame-Options: DENY`；其他回應照常帶。

### 2.17 POST /api/chat/questions/{question_id}

回答代理模式中研究助理提出的問題。代理模式的模型呼叫 `ask_user` 時，`POST /api/chat/send` 的串流先送出 `question` 事件並暫停，等使用者以此端點回答，再送出 `question_resolved` 事件，見 [系統架構：代理模式](architecture.md#代理模式)。

**請求主體**：`{"answer": "國外出差"}`，最多 2,000 字元；前後空白會先去掉

**回應**：`200 OK` `{"question_id": "…", "answered": true}`

| 狀態碼 | 情況 |
|---|---|
| `404` | `找不到等待回答的問題，可能已逾時或已回答`：`question_id` 不存在、已回答、已逾時、是核准項目的編號，或不是由目前登入者發問的串流所建立 |
| `422` | 回答空白或超過 2,000 字元 |

- 只有發問的使用者能回答，管理員也不能代為回答；問題與核准項目的編號不能互用。
- 300 秒內沒有回答時，研究助理收到「使用者沒有回答」的結果，依現有資訊繼續並在回報中說明假設；使用者中斷串流時，等待中的問題一併取消。
- 回答以使用者的話交給模型，不包成不可信資料；回答中的完整網址可以給 `web_fetch` 讀取。
- 等待中的問題存在後端行程的記憶體中，後端重啟後失效。

### 2.18 GET、PUT /api/chat/instructions

讀取或設定自己的個人指示。個人指示只對自己的提問生效，兩種模式都會接在系統提示詞之後；和組織指示（見 [8.7](#87-組織指示)）衝突時以組織指示為準，見 [系統架構：長期指示](architecture.md#長期指示)。

- `GET`：`200 OK` `{"content": "…"}`，沒有設定時為空字串。
- `PUT`：主體 `{"content": "…"}`，最多 4,000 字元（超過回傳 `422`），前後空白會先去掉；空白內容表示清除。回傳儲存後的 `{"content": "…"}`。
- 刪除帳號時一併刪除個人指示。

---

## 3. API 連線 `/api/llm-connections`

帳號自己的個人連線（需要登入）。連線物件：

| 欄位 | 說明 |
|---|---|
| `id`、`name`、`provider`、`api_base`、`models` | 連線 ID、名稱、供應商（`openai`、`anthropic`、`gemini`、`foundry`、`ollama`、`vllm`）、API 位址、模型清單 |
| `max_output_tokens` | 輸出 token 上限（Claude 與 vLLM 使用），未設定為 `null` |
| `has_api_key` | 是否已設定金鑰；金鑰本身不會回傳 |
| `scope` | `personal` 或 `shared` |
| `created_at`、`updated_at` | 建立與最後更新的時間 |
| `allowed_user_ids` | 只出現在 [8.5](#85-共用-api-連線) 的回應：`null` 為所有帳號 |

- `GET /api/llm-connections/providers`：`{"providers": [{provider, label, api_base, models, requires_api_key, uses_max_output_tokens}]}`，前端新增連線時預先填入。
- `GET /api/llm-connections`：`{"personal": [連線物件], "shared": [與 2.2 相同格式]}`。
- `POST /api/llm-connections`：主體為 `name`、`provider`、`api_base`、`api_key`（選填）、`models`、`max_output_tokens`（選填），成功回傳 `201` 與連線物件。
- `PUT /api/llm-connections/{connection_id}`：只更新有帶的欄位；`name`、`provider`、`api_base`、`models` 不可設為 `null`，否則回傳 `400` `這些欄位不可設為空值：<欄位>`。不帶 `api_key`（或為 `null`）即沿用已儲存的金鑰，空字串回傳 `422`；但變更 `provider` 或 `api_base` 而沒有帶新金鑰時，已儲存的金鑰會被清除，需要金鑰的供應商因此回傳 `400` `這個供應商需要 API 金鑰；變更供應商或 API 位址後不會沿用原本的金鑰，請重新輸入`。不是本人的連線回傳 `404`。
- `DELETE /api/llm-connections/{connection_id}`：刪除連線與金鑰。
- `POST /api/llm-connections/{connection_id}/test`：主體 `{"model_name": "gpt-6-sol"}`，以該模型送出一則很短的訊息；成功回傳 `{"ok": true, "reply": "OK"}`，失敗回傳 `{"ok": false, "error": "原因"}`（狀態碼仍為 `200`）。連線不存在或無權測試時回傳 `404` `找不到這個 API 連線`，`model_name` 不在該連線的模型清單內時回傳 `400` `這個 API 連線沒有提供此模型`。vLLM 連線另外附上一個測試用工具，確認伺服器已開啟工具呼叫。
- `POST /api/llm-connections/discover-models`：主體 `provider`、`api_base`，加上 `api_key` 或 `connection_id`（只在 `provider` 與 `api_base` 都與該連線相同時沿用它已儲存的金鑰，否則不帶金鑰查詢；個人連線限本人，共用連線限管理員，連線不存在或無權使用時回傳 `404` `找不到這個 API 連線`）。回傳 `{"models": [...]}`（排序後最多 500 個），失敗時回傳 `400` 與原因。依供應商查詢 OpenAI 相容的 `{api_base}/models`、Gemini 的 `/v1beta/openai/models`、Claude 的 Models API 或 Ollama 的 `/api/tags`；Foundry 無法列出部署，回傳 `400`。一般帳號的查詢同樣只能連到公開位址，逾時為 `LLM_TAGS_TIMEOUT`。

儲存時檢查：Anthropic、Gemini、Foundry 必須有金鑰；Foundry 上的 Claude 部署必須設定 `max_output_tokens` 並使用 `*.services.ai.azure.com` 端點；一般帳號的 `api_base` 必須能解析到公開位址。不符合時回傳 `400` 與原因，欄位格式錯誤回傳 `422`。

---

## 4. 知識庫文件 `/api/documents`

> 本模組所有端點都需要**管理員**權限。

### 4.1 POST /api/documents/upload

上傳文件至知識庫。每個檔案依序經過：檔名與副檔名檢查 → 大小檢查 → 擷取文字（PDF 空白或亂碼頁以視覺模型 OCR）→ 重複內容檢查 → 生成 AI 摘要 → 存入 `documents` → 切塊並寫入 `rag_chunks`、FAISS 與 BM25。

**請求**：`multipart/form-data`，欄位名稱為 `file`，可重複帶入，單次最多 10 個檔案。

- 支援副檔名：`.txt`、`.md`、`.markdown`、`.pdf`、`.docx`、`.pptx`、`.xlsx`、`.csv`、`.json`、`.jsonl`、`.yaml`、`.yml`、`.xml`、`.html`、`.htm`、`.log`、`.py`、`.js`、`.ts`、`.tsx`、`.jsx`、`.java`、`.cpp`、`.c`、`.sql`、`.sh`、`.ini`、`.env`、`.png`、`.jpg`、`.jpeg`、`.webp`。圖片交給 OCR 系統模型辨識成文字。
- 單檔上限為 `MAX_FILE_SIZE_MB`（範本 10 MB）；整個請求本文上限為 10 × `MAX_FILE_SIZE_MB` MiB + 1 MiB，而且只有存取權杖有效且 `is_admin` 聲明為 `true` 時才適用（否則為 1 MiB），超過回傳 `413`。本文上限在解析請求前依權杖內的聲明決定；是否為管理員仍以資料庫為準，已被取消管理員身分的帳號會收到 `403`。
- `.docx`、`.pptx`、`.xlsx` 解壓後總大小超過 200 MiB、內含超過 10,000 個檔案，或壓縮比超過 100（解壓後超過 10 MiB 的單一成員與整個檔案都檢查）時拒絕解析；PDF 掃描頁點陣化時每頁最多 25 MP。
- 檔名中的空白會換成底線；與上傳目錄中的檔案或既有文件的檔名相同時（含原檔已遺失的文件）自動加上 `_1`、`_2` 等後綴；含 `/`、`\`、`..`、`<`、`>`、`:`、`"`、`|`、`?`、`*` 或超過 255 位元組（UTF-8）的檔名會被拒絕。
- 擷取出的文字（去除前後空白後）與既有文件完全相同時視為重複，不會重複建立。
- 無法收錄的檔案回傳 `400`，`detail` 說明原因，例如超過解析上限、無效的 Office 文件、沒有可擷取的文字（PDF 每一頁都是圖片且 OCR 未設定或辨識失敗時也是）、上傳圖片但沒有指定 OCR 系統模型、圖片損毀或 OCR 辨識失敗或 PDF 有密碼保護；檔案標頭與宣告的類型不符時只回傳 `安全驗證失敗: 上傳的檔案未通過安全檢查`。
- 處理過程發生未預期錯誤的檔案回傳 `http_status: 500`，`detail` 為 `檔案處理錯誤: 內部錯誤，請聯絡系統管理員`（擷取文字時）或 `內部錯誤，處理失敗。請聯絡系統管理員。`（其他步驟），不附錯誤代碼。
- 切塊方式：JSON、JSONL、YAML、CSV、XLSX 與 JS 宣告解析成結構化記錄，逐筆成為片段，過長的記錄切成多段；其他格式的 Q&A 一問一答成一個片段；其餘依 `CHUNK_SIZE` / `CHUNK_OVERLAP` 遞迴切塊。記錄的格式見 [系統架構](architecture.md#結構化資料)。

**回應**：`200 OK`，逐檔回報結果，每筆以 `http_status` 標示該檔的處理狀態。成功的項目中，`qa_pairs` 是 Q&A 對的數量，`record_count` 是結構化記錄數，`warning` 在結構化格式解析失敗或超過解析上限、改以純文字處理時提供說明，其他時候為 `null`：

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

沒有 `file` 欄位時整個請求回傳 `422`（欄位驗證失敗），超過 10 個檔案時回傳 `400` `單次最多只能上傳 10 個檔案`。

### 4.2 GET /api/documents/

列出所有文件（`id`、`filename`、`file_type`、`description`、`uploaded_by`、`created_at`、`is_processed`）。不含擷取出的完整文字，也不會在這次請求中補生成摘要；沒有摘要的文件可用 4.3 重新生成，或在重建索引時補上。

### 4.3 POST /api/documents/{document_id}/regenerate-summary

重新生成 AI 大綱與摘要。

```json
{
  "message": "文件大綱與摘要重新生成成功",
  "document_id": 101,
  "description": "本文件說明差勤與請假制度……"
}
```

### 4.4 PUT /api/documents/{document_id}/summary

手動修訂摘要。**請求主體**：`{"description": "自訂摘要內容"}`；**回應**：`{"message": "文件大綱更新成功", "document_id": 101, "description": "自訂摘要內容"}`。

### 4.5 DELETE /api/documents/{document_id}

刪除文件：先刪除資料庫紀錄，再移除該文件的片段、向量與 BM25 項目，最後刪除上傳原檔。進行中的索引寫入會在持鎖後確認文件仍存在，已刪除文件的片段不會被寫回知識庫。

**回應**：`200 OK` `{"message": "文件刪除成功"}`；找不到時回傳 `404` `文件不存在`。資料庫紀錄已刪除但移除索引失敗時回傳 `500`，殘留的片段在下次啟動校正時清除。

### 4.6 POST /api/documents/rebuild-index

以資料庫中的文件完整重建索引：逐份文件重新擷取文字（上傳原檔存在時優先使用，並覆寫 `documents.content`），依目前的切塊設定重新切塊與建立向量，並替沒有摘要的文件生成 AI 摘要，再以新的片段取代該文件原本的片段；既有摘要（含手動修訂的）保留。重建期間其他文件照常可查，只有正在取代片段的那份文件會短暫查不到。處理失敗的文件列在 `failed_documents`（`document_id`、`filename`），`message` 也會註明失敗份數：在移除舊片段之前失敗（擷取文字、生成摘要、切塊）的文件保留原本的片段；舊片段移除後寫入新片段才失敗的文件會查不到，需要再次重建；重建進行中再次呼叫回傳 `409` `索引重建正在進行中，請等待完成後再試`。原檔已遺失的文件改以資料庫內容當一般文字切塊，檔名列在 `missing_source_files`，建議重新上傳。從 2.x 升級後需要執行一次，文件越多耗時越久。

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

資料庫沒有文件時回傳 `{"message": "索引重建完成（沒有文件）", "document_count": 0, "chunk_count": 0, "qa_pairs_detected": 0, "records_detected": 0, "missing_source_files": [], "failed_documents": [], "timestamp": "..."}`。

### 4.7 GET /api/documents/{document_id}/preview

需要管理員權限。預覽知識庫文件的原始檔，格式與 [2.13](#213-get-apichatfilesfile_idpreview) 相同，但網頁檔以原始碼（`text`）顯示，不提供隔離預覽。`UPLOAD_DIR` 中找不到原始檔時，改回傳資料庫中擷取出的文字：`{"type": "text", "text": "…", "truncated": false, "notice": "伺服器上找不到原始檔，以下是擷取出的文字"}`。Office 檔案的解析預算與管理員上傳相同。文件不存在時回傳 `404` `找不到這份文件`。

### 4.8 GET /api/documents/{document_id}/pages/{page}

需要管理員權限。把 PDF 文件的第 `page` 頁轉成 PNG，規則同 [2.14](#214-get-apichatfilesfile_idpagespage)；找不到原始檔時回傳 `404` `伺服器上找不到原始檔`。

### 4.9 GET /api/documents/upload-limits

需要管理員權限。回傳單檔上傳上限 `{"max_file_size_mb": 25}`，數值來自 `MAX_FILE_SIZE_MB`。前端用它顯示上限，並在選檔時先擋下過大的檔案；伺服器在 [4.1](#41-post-apidocumentsupload) 仍會檢查。

---

## 5. 自訂 API 工具 `/api/api-tools`

把外部 HTTP API 註冊成 Agent 可呼叫的工具。啟用中的工具會在每次組裝工具定義時載入，變更後不需重啟。

> 本模組所有端點（含查詢）都需要**管理員**權限：工具由所有使用者的 Agent 共用，並以設定中的憑證呼叫外部 API（憑證加密存放，回應中以 `••••••••` 遮蔽）。詳見 [ADR-0004](adr/0004-tool-admin-permissions-and-subprocess-isolation.md)。

### 工具物件

| 欄位 | 型態 | 說明 |
|---|---|---|
| `id` | integer | 工具 ID |
| `name` | string | 供模型呼叫的唯一名稱（英數與底線，最長 64 字元） |
| `display_name` | string | 顯示名稱 |
| `description` | string | 用途描述，會影響模型是否呼叫 |
| `category` | string | 分類，預設 `custom_api` |
| `method` | string | HTTP 方法，可為任何 HTTP token（例如 OpenAPI 3.2 的 `QUERY` 或 `additionalOperations` 的 `PURGE`）；Arazzo 工作流程工具為 `WORKFLOW` |
| `url` | string | 完整請求網址，路徑參數以 `{名稱}` 表示 |
| `base_url` / `path` | string | 基底位址與路徑；`url` 為空時以兩者組合 |
| `headers` | object | 固定的請求標頭；回應中除了 `Accept`、`Accept-Encoding`、`Accept-Language`、`Cache-Control`、`Content-Type`、`User-Agent` 以外，每個標頭的值都以 `••••••••` 遮蔽 |
| `auth_type` | string | `none`、`bearer`、`api_key`、`basic`、`oauth2_client_credentials`；其他值回傳 `422` |
| `auth_config` | object | 認證設定，見下表；`token`、`key_value`、`password`、`client_secret` 在回應中以 `••••••••` 遮蔽 |
| `body_content_type` | string | 請求主體的媒體型別，例如 `application/json`（預設）、`application/merge-patch+json`、`application/x-www-form-urlencoded`、`multipart/form-data`、`application/xml`、`text/plain`；不是 `type/subtype` 格式時回傳 `422` |
| `parameters_schema` | object | 參數的 JSON Schema，直接作為模型看到的 `parameters`；呼叫時只接受其中 `properties` 宣告的參數 |
| `request_body_schema` | object | 請求主體結構；有 `properties` 時也用來檢查 `request_body` 的欄位 |
| `param_locations` | object | 每個參數的位置：`path`、`query`、`querystring`、`header`、`cookie`、`body` |
| `param_styles` | object | 每個參數的序列化方式（匯入時依規格產生）：`name`（實際送出的名稱，與參數名不同時用於避開同名衝突）、`in`、`style`、`explode`、`allow_reserved`、`content_type`（以媒體型別序列化的參數或本文欄位）、`whole`（整個取代請求主體的 `request_body`）；`$body` 鍵可帶 XML 根元素名稱 `xml_root`。沒有設定時依位置採 OpenAPI 預設值 |
| `workflow_definition` | object | 只出現在 Arazzo 工作流程工具：匯入時解析好的工作流程、步驟與對應的操作，見 [5.10](#510-arazzo-工作流程工具) |
| `response_mapping` | string | 保留欄位，目前未使用 |
| `is_enabled` | boolean | 是否啟用 |
| `requires_approval` | boolean | Agent 呼叫前是否需要發問的使用者在對話中核准（見 [2.9](#29-post-apichatapprovalsapproval_id)）。建立或匯入時未指定則依方法決定：`GET`、`HEAD`、`OPTIONS` 為 `false`，其他方法為 `true` |
| `timeout` | integer | 逾時秒數，預設 15 |
| `spec_version` | string | 來源規格版本：`swagger_2.0`、`openapi_3.0`、`openapi_3.1`、`openapi_3.2`、`arazzo_1.0`、`arazzo_1.1`，手動建立為 `manual` |
| `created_at` / `updated_at` | string | 時間戳記 |
| `credentials_unreadable` | boolean | 只出現在回應中：`headers` 或 `auth_config` 無法以目前的 `TOOL_SECRETS_KEY` 解密時為 `true`，無法解密的欄位回傳 `null`，需要重新輸入 |

| `auth_type` | `auth_config` 欄位 |
|---|---|
| `bearer` | `token` |
| `api_key` | `key_name`（預設 `X-API-Key`）、`key_value`、`key_in`（`header`、`query` 或 `cookie`） |
| `basic` | `username`、`password` |
| `oauth2_client_credentials` | `token_url`、`client_id`、`client_secret`、`scope`、`client_auth`（`basic` 以 HTTP Basic 送出 client 憑證，`post` 放在表單本文） |

**OAuth2 client credentials**：呼叫前以 `grant_type=client_credentials`（與 `scope`）向 `token_url` POST 表單取得存取權杖，以 `Authorization: Bearer` 送出。權杖快取在後端行程中，到 `expires_in` 前 30 秒為止（沒有 `expires_in` 時為 300 秒）；API 回傳 `401` 時捨棄快取、重新取得權杖並重試一次。權杖端點的請求同樣經 SSRF 驗證，只跟隨同一來源的轉址，逾時 15 秒、回應最多 256 KiB；取不到權杖時不呼叫 API，`status_code` 為 `502`，`error` 只附錯誤代碼。存取權杖與 `client_secret` 出現在結果中時換成 `[已遮蔽]`。

**憑證的加密與遮蔽**：`headers` 與 `auth_config` 以 `TOOL_SECRETS_KEY`（Fernet）加密後才寫入資料庫，後端啟動時也會把舊版以明文存放的資料改為加密。管理 API 的回應以 `••••••••` 取代秘密值（空值不遮蔽），憑證寫入後無法再從 API 讀出。更新時送出的 `headers` 或 `auth_config` 整個取代原值，其中值仍為 `••••••••` 的鍵沿用已儲存的值；該鍵沒有已儲存的值（包括已儲存的憑證無法解密）時回傳 `400` `欄位 <名稱> 沒有已儲存的值，請輸入實際內容`。更換 `TOOL_SECRETS_KEY` 後，已儲存的憑證都無法解密（`credentials_unreadable` 為 `true`），重新輸入之前該工具無法執行：Agent 呼叫時回傳附錯誤代碼的錯誤，[測試端點](#59-post-apiapi-toolstool_idtest) 回傳 `400` `無法以目前的 TOOL_SECRETS_KEY 解密工具憑證，請重新輸入`；金鑰與加密範圍見 [設定參考：工具憑證加密](configuration.md#工具憑證加密)。

**參數組裝規則**：每個參數依 `param_styles`（沒有時依 `param_locations`）放到對應位置，並依 OpenAPI 的 `style`／`explode` 序列化：

| 位置 | 預設 style | 支援的 style 與結果（以 `color` 為例） |
|---|---|---|
| `path` | `simple` | `simple`：`blue,black`、物件 `R,100,G,200`（`explode` 時 `R=100,G=200`）；`label`：`.blue`；`matrix`：`;color=blue`。每個值都百分比編碼（`/`、`?`、`#`、`%` 都會被編碼），`.` 或 `..` 一律拒絕 |
| `query` | `form`，`explode: true` | `form`：陣列 `color=blue&color=black`（不展開時 `color=blue,black`）、物件 `R=100&G=200`；`spaceDelimited`（`%20`）、`pipeDelimited`（`%7C`）、`deepObject`（`color[R]=100`）；`allow_reserved` 時保留 `:/?@!$'()*,;[]` 不編碼；Swagger 2.0 的 `collectionFormat` 對應為 `csv`→`form` 不展開、`ssv`→`spaceDelimited`、`pipes`→`pipeDelimited`、`tsv`→以 tab 分隔、`multi`→`form` 展開 |
| `querystring` | —（OpenAPI 3.2） | 參數值是整段查詢字串：`application/x-www-form-urlencoded` 時物件逐欄展開，其他媒體型別整段編碼；不能與工具網址中的固定查詢參數並用 |
| `header` | `simple` | 陣列 `a,b`、物件 `k,v`（`explode` 時 `k=v`）；`Authorization`、`Content-Type`、`Accept`、`Cookie`、`Host`、`Content-Length` 與管理員設定的標頭不能由參數設定，否則回傳 `400` |
| `cookie` | `form`，`explode: true` | 與管理員設定的 `Cookie` 標頭、`key_in: cookie` 的 API Key 合併成一個 `Cookie` 標頭（`name=value; …`）；3.2 的 `style: cookie` 不做百分比編碼 |
| `body` | — | 依 `body_content_type` 編碼 |

以 `content` 描述的參數（`content_type` 為 JSON 家族時）先轉成精簡 JSON 再編碼。布林值一律送 `true` / `false`，`null` 的查詢參數不送出。

請求主體依 `body_content_type` 編碼：JSON 家族（`application/json`、`*/*+json` 等）送精簡 JSON 並保留宣告的媒體型別；`application/x-www-form-urlencoded` 依 OpenAPI Encoding 預設值（`form`、`explode: true`）展開陣列與物件，欄位的 `content_type` 為 JSON 時改送該欄位的 JSON 字串；`multipart/form-data` 的陣列送成同名的多個部分、物件送成 `application/json` 部分；`application/xml` 等 XML 媒體型別的物件轉成以 `xml_root` 為根的 XML，字串原樣送出；`text/*` 與其他媒體型別送出文字內容。`GET`、`HEAD`、`OPTIONS`、`TRACE` 不送主體，其他方法（含 `QUERY` 與自訂方法）有主體時才送出。未指定位置的參數，`POST`、`PUT`、`PATCH` 放進主體，其他方法放進查詢字串。`request_body` 標為 `whole`（或位置為 `body` 且沒有 `param_styles`）時，模型傳入的 `request_body` 不論是物件、陣列、字串或數字都整個取代主體。

**只接受宣告的參數**：呼叫端（Agent 或 [5.9](#59-post-apiapi-toolstool_idtest) 的測試）傳入的每個參數都必須列在 `parameters_schema.properties` 中，否則不送出請求，結果的 `status_code` 為 `400`（`工具參數無效：未宣告的參數 …`）；沒有宣告任何參數的工具不接受任何參數。`request_body` 同樣必須宣告；`request_body_schema` 有 `properties` 且 `additionalProperties` 不是 `true` 時，`request_body` 物件中的欄位也必須列在其中，未宣告的欄位以 `request_body.<欄位>` 列出。

**固定的查詢參數**：工具網址中的查詢參數由管理員固定，呼叫端不可覆寫：要放進查詢字串的參數與固定查詢參數同名時不送出請求，`status_code` 為 `400`（`工具參數無效：不可覆寫工具網址中固定的查詢參數 …`）。這些值可能是寫在網址裡的金鑰，因此結果的 `url` 中，固定查詢參數與查詢字串型 API Key 的值一律換成 `[已遮蔽]`，部分失敗情況則只回傳不含查詢字串的網址。

**路徑參數與主機**：代入路徑參數後的網址必須與工具設定的網址同一個 scheme、主機與埠號，否則不送出請求。

### 5.1 POST /api/api-tools/parse-spec

解析 API 描述文件，可傳入 JSON / YAML 全文或文件網址。支援的格式：

| 格式 | 版本 | 匯入結果 |
|---|---|---|
| Swagger / OpenAPI | 2.0 | 每個操作一個工具 |
| OpenAPI | 3.0.0～3.0.4、3.1.0～3.1.2、3.2.0～3.2.1 | 每個操作一個工具（含 3.0 起的 `trace` 與 3.2 的 `query`、`additionalOperations`） |
| Overlay | 1.0、1.1、1.2 | 匯入前先套用到規格（見下方 `overlays`） |
| Arazzo | 1.0、1.1 | 每個工作流程一個工具，見 [5.10](#510-arazzo-工作流程工具) |

Swagger 1.x、未標示版本、OpenAPI 3.3 以上或 4.x 的文件回傳 `400` 並說明支援的版本。

| 欄位 | 型態 | 必填 | 說明 |
|---|---|---|---|
| `spec_content_or_url` | string | 是 | 文件全文，或以 `http://`、`https://` 開頭的網址。內容是有 `extends` 的 Overlay 時，先取得 `extends` 指向的規格再套用 |
| `default_base_url` | string | 否 | 取代規格頂層的伺服器位址；路徑與操作層級的 `servers` 仍優先 |
| `overlays` | array | 否 | Overlay 文件全文或網址（最多 10 份），依序套用到規格後再解析；內容不是 Overlay 時回傳 `400` |

**取得與參照**：文件網址與外部參照文件都先經 SSRF 驗證（每一跳都把連線固定在驗證過的 IP），每份下載上限 10 MB、合計 30 MB、逾時 15 秒、最多 5 次轉址。以網址匯入時，外部 `$ref`（例如 `schemas/pet.yaml#/Pet`、路徑項目的 `$ref`）依文件位置（3.2 為 `$self`）解析並下載，最多 20 份；貼上全文時無法解析相對參照，會列在 `warnings`。3.1 起的 JSON Schema `$id`、`$anchor` 與 `$defs` 內部參照都會解析。YAML 文件不可使用別名（`*alias`），否則回傳 `400`：別名會在後續處理時逐一展開，幾 KB 的規格就可能產生上百 MB 的資料。

**伺服器位址**：依序取操作層級、路徑層級、頂層的 `servers` 第一個項目（以變數的 `default` 代入）；相對位址依文件網址補成完整網址。Swagger 2.0 沒有 `host` 時取文件網址的主機，沒有 `schemes` 時取文件網址的 scheme（有 `https` 時優先）。仍是相對位址時列在 `warnings`。

**回應**：`200 OK`，只含解析出的端點，不含原始規格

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
        "display_name": "查詢寵物",
        "description": "查詢寵物",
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

工具名稱取自 `operationId`（轉為小寫並把非英數字元換成底線）；沒有 `operationId` 時由方法與路徑組成，例如 `get_pets_petid`；同一份規格中重複的名稱依序加上 `_2`、`_3`。

**參數**：路徑層級與操作層級的參數以「名稱＋位置」合併，操作層級覆寫路徑層級（包括 `required`）。不同位置的同名參數各自保留，後出現的改名為 `<名稱>_<位置>`，`param_styles` 的 `name` 記錄實際送出的名稱。名為 `Accept`、`Content-Type`、`Authorization` 的標頭參數依規格忽略。以 `content` 描述的參數取第一個媒體型別的 schema，並記錄 `content_type`。已棄用的參數與端點在說明中標示「已棄用」。

**請求主體**：依序挑選 JSON 家族（含 `*/*`、`application/*`）、`application/x-www-form-urlencoded`、`multipart/form-data`、`text/*`、XML、其他媒體型別，`body_content_type` 保留實際的媒體型別（例如 `application/merge-patch+json`）。主體是有 `properties` 的物件時，每個欄位成為位置為 `body` 的參數（與其他參數同名時改名為 `<欄位>_body`），Encoding Object 的 `contentType`、`style`、`explode` 記錄在 `param_styles`；其他型別成為一個 `request_body` 參數。3.2 的 `components.mediaTypes` 參照與串流媒體型別的 `itemSchema` 都會解析。Swagger 2.0 的 `in: body` 依 `consumes` 決定媒體型別，`in: formData` 有 `type: file` 時用 `multipart/form-data`，否則依 `consumes`。

**Schema 正規化**：轉成各家模型都接受的參數 schema：`allOf` 合併欄位與必填；`oneOf`／`anyOf` 由物件組成時合併所有欄位，只保留每個選項都必填的欄位，說明中列出選項，有 `discriminator` 時該欄位改為列舉並設為必填；`type` 陣列取第一個非 `null` 型別；`const` 轉為單一值的 `enum`；`prefixItems` 依元素型別轉為 `items`；保留 `format`、數值與長度限制、`default`、`enum`、`additionalProperties`；請求中排除 `readOnly` 欄位；3.1 起的 `$ref` 可帶相鄰的關鍵字（一併合併），3.0 與 2.0 只沿用相鄰的 `description`。同一條參照路徑上的循環參照、超過 200 個參照（`MAX_OPENAPI_SCHEMA_REFS`）或超過 32 層的結構，改以只含說明的物件取代。

**認證**：取自端點的 `security`（沒有時用頂層的 `security`）與 `securitySchemes`（2.0 為 `securityDefinitions`），只填入設定欄位，憑證留空。有多個可選的需求時，優先採用不需人工處理的方案；`{}`（可不驗證）在沒有其他可用方案時採用。

| 規格中的認證 | `auth_type` | 說明 |
|---|---|---|
| `apiKey`（`in` 為 `header`、`query` 或 `cookie`） | `api_key` | `key_name`、`key_in` |
| `http` 的 `basic`、2.0 的 `basic` | `basic` | — |
| `http` 的 `bearer` | `bearer` | — |
| `oauth2` 的 `clientCredentials` flow、2.0 的 `application` flow | `oauth2_client_credentials` | `token_url`、`scope`（需求列出的 scopes）、`client_auth` 為 `basic` |
| `oauth2` 的 `authorizationCode`、`implicit`、`password`、`deviceAuthorization`（2.0 的 `accessCode`）、`openIdConnect` | `bearer` | 需要使用者授權，AskMiao 不代為執行；`warnings` 提醒自行取得存取權杖後填入 |
| 同一需求同時要求多個方案 | 第一個方案 | 其他 API Key 標頭或 Cookie 放進 `headers`（值留空，匯入後填入）；其他類型無法同時套用，列在 `warnings` |
| `mutualTLS`、其他 `http` scheme（例如 `digest`） | `none` | 不支援，列在 `warnings` |

`warnings`（文件層級與每個端點）列出無法完整匯入的部分，例如無法解析的參照、相對的伺服器位址、只能以文字送出的二進位主體、`webhooks` 與上述認證。

| 狀態碼 | 情況 |
|---|---|
| `400` | 文件格式不合法（含使用 YAML 別名）、不支援的版本、Overlay 動作無效或網址無法取得（訊息可直接顯示給使用者）；網址被 SSRF 防護拒絕時只說明遭拒並附錯誤代碼，完整原因只寫入伺服器日誌 |
| `500` | 其他未預期例外，只回傳錯誤代碼 |

**Overlay**：依序執行 `actions`，`target` 為 RFC 9535 JSONPath（含篩選式與 `length`、`count`、`match`、`search`、`value` 函式）。`update` 合併到物件（同名欄位遞迴合併、陣列串接、純量取代）、附加到陣列或取代純量；`remove: true` 刪除選到的節點且優先於 `update`；1.1 起的 `copy` 把唯一選到的來源節點合併到目標；`components.actions` 可以 `$ref` 重用。選不到節點時視為成功；型別不符、選到的節點型別不一致或移除整份文件時回傳 `400`。

### 5.2 POST /api/api-tools/import

把解析後勾選的端點批次匯入。同名工具會更新網址、參數與主體設定，啟用狀態維持不變（停用的工具不會被重新啟用）。

| 欄位 | 型態 | 必填 | 說明 |
|---|---|---|---|
| `tools` | array | 是 | 端點清單，欄位同解析結果：`name`、`display_name`、`description`、`method`、`path`、`full_url`（必填），以及選填的 `base_url`、`headers`、`auth_type`、`auth_config`、`body_content_type`、`parameters_schema`、`request_body_schema`、`param_locations`、`param_styles`、`workflow_definition`、`requires_approval`（只用於工作流程）、`spec_version` |
| `global_base_url` | string | 否 | 端點沒有 `base_url` 時使用 |
| `global_headers` | object | 否 | 共用標頭，端點的同名標頭優先 |
| `global_auth_type` | string | 否 | 端點的 `auth_type` 為空或 `none` 時使用 |
| `global_auth_config` | object | 否 | 端點的 `auth_type` 為空或 `none` 時整個使用；端點的 `auth_type` 與 `global_auth_type` 相同時，其中非空的值覆蓋端點的 `auth_config` |

端點宣告的認證優先：前端匯入對話框的 Bearer Token 只會填進沒有宣告認證或宣告 Bearer 的端點，其他認證方式的憑證請在匯入後以 5.6 編輯工具填入。`auth_type` 或 `body_content_type` 不在允許的值中時回傳 `422`。

新匯入的工具依方法決定 `requires_approval`（`GET`、`HEAD`、`OPTIONS` 以外為 `true`）；Arazzo 工作流程依解析結果的 `requires_approval`（任一步驟的方法不是 `GET`、`HEAD`、`OPTIONS` 時為 `true`）。覆寫既有工具時，原本需要核准的仍維持需要核准；`headers` 保留已儲存的標頭，只以這次匯入帶有值的標頭新增或覆寫（含 `global_headers`）；`auth_config` 在認證方式相同時只以這次帶有值的欄位覆寫，認證方式不同時，只有原本未設定認證或這次帶了金鑰等憑證才會改用新的設定，否則保留原本的認證。空白的金鑰不會蓋掉已儲存的憑證。匯入後可以 5.6 修改。

```json
{
  "status": "success",
  "message": "成功匯入 4 個新工具，更新 1 個既有工具。",
  "imported": 4,
  "updated": 1
}
```

### 5.3 GET /api/api-tools

| 查詢參數 | 說明 |
|---|---|
| `category` | 依分類篩選 |
| `is_enabled` | 依啟用狀態篩選 |
| `search` | 模糊比對 `name`、`display_name`、`description` 與 `url` |

**回應**：`{"status": "success", "total": 5, "tools": [工具物件, ...]}`，依 ID 由新到舊。

### 5.4 POST /api/api-tools

手動建立工具。必填 `name`、`display_name`、`description`、`url`，其餘欄位同[工具物件](#工具物件)。`name` 會正規化為英數與底線組成的名稱。

**回應**：`{"status": "success", "message": "自訂 API 工具建立成功", "tool": {...}}`；同名時回傳 `400` `已存在同名工具: <名稱>`。

### 5.5 GET /api/api-tools/{tool_id}

**回應**：`{"status": "success", "tool": {...}}`；找不到時回傳 `404` `找不到該自訂 API 工具`。

### 5.6 PUT /api/api-tools/{tool_id}

只需帶入要變更的欄位（`name` 無法修改）。把 `method` 改成 `GET`、`HEAD`、`OPTIONS` 以外的方法而未同時指定 `requires_approval` 時，`requires_approval` 自動改為 `true`。送出 `headers` 或 `auth_config` 時整個取代原值，值為 `••••••••` 的鍵沿用已儲存的值，沒有已儲存的值時回傳 `400`（見 [工具物件](#工具物件)）。**回應**：`{"status": "success", "message": "自訂 API 工具更新成功", "tool": {...}}`。

### 5.7 PATCH /api/api-tools/{tool_id}/toggle

**回應**：`{"status": "success", "is_enabled": false, "message": "工具已停用"}`

### 5.8 DELETE /api/api-tools/{tool_id}

**回應**：`{"status": "success", "message": "自訂 API 工具已成功刪除"}`

### 5.9 POST /api/api-tools/{tool_id}/test

以指定參數實際送出一次請求。

**請求主體**：`{"arguments": {"petId": 3}}`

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

- 回應為 JSON 時 `data` 是解析後的物件，否則是前 4000 字的文字。上游回應本文超過 1 MiB 時中止讀取，`status_code` 為 `502`。
- 本次請求注入的憑證（標頭值、Bearer 權杖、API Key、Basic 認證）出現在 `data` 或 `url` 中時會換成 `[已遮蔽]`；`url` 中查詢字串型 API Key 與工具網址固定查詢參數的值同樣遮蔽。
- 轉址由後端手動跟隨，最多 5 次，轉址回應的本文一律不讀取。`GET`、`HEAD`、`OPTIONS` 轉址到其他來源（scheme、主機或埠號不同）時，不轉送管理員設定的標頭與認證標頭；其他方法只跟隨同一來源的轉址，轉址到其他來源時中止，請求主體不會送往其他網域；這時與轉址超過上限一樣，回傳 `status_code: 400` 與說明原因的 `error`（「上游轉址未跟隨：…」）。
- 整個呼叫（含轉址與逐段讀取回應）的總時限為工具的 `timeout` 秒，超過時中止，`status_code` 為 `504`（`上游在 <timeout> 秒內沒有完成回應`）。
- 第一個請求與每次轉址都會重新經過 SSRF 驗證，並把連線固定在驗證過的 IP；被拒絕時 `status_code` 為 `403`、`is_success` 為 `false`，`error` 只說明遭 SSRF 防護拒絕並附錯誤代碼，另附 `error_id`，完整原因只寫入伺服器日誌。
- 參數未宣告、路徑參數無效、代入後的主機不符，或覆寫工具網址中固定的查詢參數時不送出請求，`status_code` 為 `400`，`error` 說明原因（見 [工具物件](#工具物件)）。
- 其他失敗時 `status_code` 為 `500`，只回傳 `error`（含錯誤代碼）與 `error_id`。
- 自訂 API 工具、MCP HTTP 傳輸與 `web_fetch` 的直接抓取不使用 `HTTP_PROXY`、`HTTPS_PROXY` 環境變數，一律直接連線。
- Agent 呼叫工具時套用相同的執行邏輯；`requires_approval` 為 `true` 時先經使用者核准，本端點（管理員測試）則不需要核准。
- Arazzo 工作流程工具的 `result` 改為 `{"status_code": 200 或 502, "is_success", "duration_seconds", "workflow", "outputs", "steps": [{"workflow", "step", "status_code", "success", "url", "error"}], "error"}`，見 5.10；傳入未宣告的參數時不執行任何步驟，`result` 只有 `status_code`（`400`）、`is_success`、`duration_seconds` 與 `error`。

### 5.10 Arazzo 工作流程工具

匯入 Arazzo 1.0／1.1 文件時，每個工作流程成為一個工具（名稱為 `workflow_<workflowId>`），參數是工作流程的 `inputs`（JSON Schema 2020-12）。`sourceDescriptions` 中 `type: openapi` 的來源會以 5.1 的規則下載並解析（相對位址依 Arazzo 文件網址解析）；`asyncapi`、`arazzo` 類型的來源與 AsyncAPI 訊息步驟不支援，列在 `warnings`，引用它們的步驟執行時失敗。

執行時依序呼叫步驟，每一步都經過與一般工具相同的 SSRF 驗證、轉址規則、回應上限與憑證遮蔽，並使用工具設定的 `headers`、`auth_type`、`auth_config`（取自第一個步驟的操作；步驟使用不同認證時列在 `warnings`）：

- **步驟目標**：`operationId`（可加 `$sourceDescriptions.<來源>.` 前綴）、`operationPath`（`{$sourceDescriptions.<來源>.url}#/paths/~1…/<方法>`），或同一份文件中的 `workflowId`（子工作流程，最多 5 層）。
- **參數與主體**：工作流程與步驟的 `parameters` 合併（步驟優先，`$components.parameters` 可重用並覆寫 `value`），依名稱與位置對應到操作的參數並套用該參數的 style；`requestBody.payload` 中的執行期運算式與 `{$…}` 嵌入會先代入，再套用 `replacements`（JSON Pointer 或 JSONPath），整份送出。
- **執行期運算式**：`$url`、`$method`、`$statusCode`、`$self`、`$request.header|query|path|body`、`$response.header|body`（可加 `#/JSON Pointer`）、`$inputs`、`$outputs`、`$steps.<id>.outputs`、`$workflows.<id>.inputs|outputs`、`$sourceDescriptions.<來源>.url`、`$components.<類別>.<名稱>`；Selector Object 支援 `jsonpath` 與 `jsonpointer`。
- **成功條件**：`successCriteria` 全部成立才算成功；沒有條件時以 2xx 判定。`simple` 條件支援 `== != < <= > >= ! && || ()` 與 `[n]`、`.欄位`，字串比較不分大小寫；`regex` 比對上下文的前 20,000 字；`jsonpath` 以 RFC 9535 查詢上下文，結果非空即成立；`xpath` 不支援，一律不成立。
- **後續動作**：`onSuccess`／`onFailure`（找不到時用工作流程的 `successActions`／`failureActions`）依序取第一個條件成立的動作：`end` 結束、`goto` 跳到步驟或執行另一個工作流程、`retry` 等待 `retryAfter` 秒（回應有數字的 `Retry-After` 時優先，最多 30 秒）後重試，最多 `retryLimit` 次（預設 1），用完後改看下一個動作。失敗且沒有可用動作時工作流程失敗。
- **上限**：一次執行最多 50 個步驟（含重試與 `goto`，避免迴圈）、總時長 300 秒；步驟的 `timeout`（毫秒）取代工具的逾時。
- **輸出**：成功時回傳工作流程的 `outputs`；`steps` 依序列出每一次步驟呼叫的結果，`dependsOn` 的工作流程會先執行。

核准卡片的目標會列出所有步驟的方法與主機，例如 `Arazzo 工作流程：GET api.example.com、POST api.example.com`。

---

## 6. MCP 伺服器 `/api/mcp`

管理 Model Context Protocol 伺服器。用戶端以 MCP `2026-07-28` 為主：每個 JSON-RPC 請求的 `_meta` 帶 `io.modelcontextprotocol/protocolVersion`、`io.modelcontextprotocol/clientInfo`（`AskMiao-MCP-Client` 與後端版本號）與 `io.modelcontextprotocol/clientCapabilities`（空物件，不支援 elicitation、sampling、roots），以 `server/discover` 取得伺服器支援的版本與 capabilities，再呼叫 `tools/list`（依 `nextCursor` 讀完所有分頁，最多 50 頁）與 `tools/call`；伺服器宣告 `resources`、`prompts` 時，另以同樣的分頁方式讀取 `resources/list`、`prompts/list`，並以 `resources/read`、`prompts/get` 取用。只支援 `initialize` 交握的舊版伺服器（`2025-11-25`、`2025-06-18`、`2025-03-26`、`2024-11-05`）自動改用交握（見下方「協定世代判斷」）。回應的 `resultType` 為 `input_required` 時視為呼叫失敗。

> 本模組除了 OAuth 回呼（[6.11](#611-get-apimcpoauthcallback)）與 Client ID Metadata Document（[6.13](#613-get-apimcpoauthclient-metadatajson)）以外的所有端點（含查詢）都需要**管理員**權限：`stdio` 模式會在主機上執行指定的指令，伺服器設定也含環境變數與標頭等憑證（加密存放，回應中以 `••••••••` 遮蔽）。

### 伺服器物件

| 欄位 | 型態 | 說明 |
|---|---|---|
| `id` | integer | 伺服器 ID |
| `name` | string | 唯一名稱（建立時轉為小寫），用於工具名稱 `mcp_<name>_<tool>` |
| `display_name` / `description` | string | 顯示名稱與說明 |
| `transport_type` | string | `stdio`，或 `http` / `sse`（兩者都先使用 Streamable HTTP：以 POST 傳送 JSON-RPC，帶 `Accept: application/json, text/event-stream`，接受 JSON 或 SSE 回應；新版伺服器不使用工作階段，舊版伺服器的工作階段處理與舊版 HTTP+SSE 傳輸見下方「協定世代判斷」） |
| `command` / `args` | string / array | `stdio` 模式的執行指令與參數 |
| `env_vars` | object | `stdio` 子行程的額外環境變數；一律視為憑證，回應中每個值都以 `••••••••` 遮蔽 |
| `url` / `headers` | string / object | HTTP 模式的伺服器位址與請求標頭；`headers` 的遮蔽規則同自訂 API 工具 |
| `is_enabled` | boolean | 是否啟用；停用後它的工具不會提供給 Agent |
| `requires_approval` | boolean | Agent 呼叫此伺服器的工具前是否需要發問的使用者在對話中核准（見 [2.9](#29-post-apichatapprovalsapproval_id)）；建立時未指定為 `true`，管理員可逐台關閉 |
| `status` | string | `connected`、`disconnected` 或 `error` |
| `last_error` | string | 最近一次探索失敗的原因 |
| `discovered_tools` | array | 最近一次探索到的工具快取（伺服器回傳的完整定義，含 `title`、`inputSchema`、`outputSchema`、`annotations`）；名稱不符合 `[A-Za-z0-9_.-]{1,128}`、`inputSchema` 含工具定義以外的 `$ref`，或（HTTP 傳輸）`x-mcp-header` 不合規則的工具會被略過 |
| `discovered_resources` | array | 最近一次探索到的 resources（`uri`、`name`、`description`、`mimeType`），最多 200 項；沒有 `uri` 或 `uri` 超過 2,048 字元的項目會被略過 |
| `discovered_prompts` | array | 最近一次探索到的 prompts（`name`、`description`、`arguments`），最多 200 項；名稱不符合 `[A-Za-z0-9_.-]{1,128}` 的 prompt 與參數會被略過 |
| `protocol_version` | string | 最近一次探索協商到的 MCP 協定版本（例如 `2026-07-28` 或舊版的 `2025-06-18`）；呼叫工具時直接沿用，失效時自動重新協商。修改傳輸方式、指令、參數或網址時清除 |
| `oauth_authorized` | boolean | 只出現在回應中：是否已保存 OAuth 權杖（見 [6.10](#610-post-apimcpserversserver_idoauthstart)） |
| `oauth_client` | object | 管理員填入的 OAuth client（`client_id`、`client_secret`、`scope`），`client_secret` 以 `••••••••` 遮蔽；沒有填入（或使用動態註冊）時為 `null` |
| `timeout` | integer | 連線與呼叫逾時秒數，預設 30 |
| `created_at` / `updated_at` | string | 時間戳記 |
| `credentials_unreadable` | boolean | 只出現在回應中：`env_vars`、`headers` 或 OAuth 設定無法以目前的 `TOOL_SECRETS_KEY` 解密時為 `true`，無法解密的欄位回傳 `null`，需要重新輸入 |

resources 與 prompts 的說明截斷為 500 字元；伺服器沒有宣告對應的 capability，或讀取清單失敗（只寫入伺服器日誌）時為空陣列。Agent 以 `read_mcp_resource`、`get_mcp_prompt` 取用它們（見 [2.3](#23-get-apichattools)）：工具說明列出各伺服器的項目，合計最多 8,000 字元（`MAX_MCP_CATALOG_CHARS`），放不下的伺服器不列出並寫入警告日誌；只接受清單中的 `uri` 與 prompt 名稱，其他值直接拒絕、不連線到伺服器。結果與 MCP 工具結果一樣包上不可信標記，是否需要核准依伺服器的 `requires_approval`。

`env_vars` 與 `headers` 的加密、遮蔽與更新規則同 [自訂 API 工具的憑證](#工具物件)：更新時值仍為 `••••••••` 的鍵沿用已儲存的值，沒有已儲存的值時回傳 `400`；憑證無法解密時，重新輸入之前無法連線或呼叫該伺服器的工具：探索與工具測試端點回傳 `400` `無法以目前的 TOOL_SECRETS_KEY 解密工具憑證，請重新輸入`。

**`stdio` 子行程的環境變數**只繼承系統必要變數，再加上 `env_vars`：Windows 為 `APPDATA`、`HOMEDRIVE`、`HOMEPATH`、`LOCALAPPDATA`、`PATH`、`PATHEXT`、`PROCESSOR_ARCHITECTURE`、`SYSTEMDRIVE`、`SYSTEMROOT`、`TEMP`、`USERNAME`、`USERPROFILE`；其他平台為 `HOME`、`LOGNAME`、`PATH`、`SHELL`、`TERM`、`USER`。後端 `.env` 中的設定不會傳給子行程。

**`stdio` 子行程的生命週期**：每個子行程自成一個行程群組（Windows 為新的 process group，其他平台為新的 session），關閉時連同 `npx`、`uvx` 啟動的孫行程整棵終止（Windows 以 `taskkill /T /F`，其他平台送 `SIGTERM` 再 `SIGKILL` 給整個群組）。每次探索或工具呼叫都會啟動一個子行程，同時最多 4 個，其餘排隊等候，等候超過該伺服器的 `timeout` 秒即失敗。子行程在每次新建的空暫存目錄中執行（結束後刪除），以相對路徑讀不到後端目錄下的 `.env` 與 `keys/`；子行程仍以後端的系統帳號執行，能讀取該帳號可讀的檔案。stderr 持續讀出且只寫入伺服器日誌，單行 JSON-RPC 訊息最多 4 MiB。

**HTTP 模式**的每個請求與轉址都經 SSRF 驗證並把連線固定在驗證過的 IP，指向本機或內網位址的伺服器會被拒絕；本機的 MCP 伺服器請改用 `stdio`。轉址由後端手動跟隨，只接受同一來源（scheme、主機與埠號相同）的轉址，最多 5 次，轉址回應的本文不讀取；轉址到其他來源時中止，管理員設定的標頭與 JSON-RPC 本文不會送往其他網域。每個 JSON-RPC 請求（含轉址）的總時限為該伺服器的 `timeout` 秒。單次回應最多 4 MiB，錯誤訊息不再夾帶對端的回應本文。

**協定世代判斷**：`stdio` 先送 `server/discover` 探測；收到 `DiscoverResult` 就用 `2026-07-28`，收到 `UnsupportedProtocolVersionError`（`-32022`）就改用對方列出、AskMiao 也支援的版本，其他錯誤或 5 秒內沒有回應時改用 `initialize` 交握。HTTP 先 POST 新版的 `server/discover`，每個請求帶 `MCP-Protocol-Version`、`Mcp-Method`，`tools/call`、`resources/read`、`prompts/get` 另帶 `Mcp-Name`（含非 ASCII、控制字元或前後空白時以 `=?base64?…?=` 編碼），工具 `inputSchema` 中標了 `x-mcp-header` 的參數另以 `Mcp-Param-{名稱}` 送出，伺服器回 `HeaderMismatch`（`-32020`）時重新讀取工具清單再試一次；收到 `400`、`404`、`405` 且本文不是新版 JSON-RPC 錯誤時改用 `initialize`（帶 `Mcp-Session-Id` 工作階段，收到 `404` 時重新交握一次，關閉時送 `DELETE`）。`initialize` 也收到 `400`、`404` 或 `405` 時，改以 GET（`Accept: text/event-stream`）開啟舊版 HTTP+SSE 串流，等待伺服器的 `endpoint` 事件，再把 JSON-RPC POST 到該位址、從 SSE 串流讀取回應。`endpoint` 必須與 SSE 網址同一來源，否則拒絕連線；整條串流最多讀取 4 MiB。

**OAuth 權杖**：已授權的伺服器（見 [6.10](#610-post-apimcpserversserver_idoauthstart)），HTTP 請求帶 `Authorization: Bearer <存取權杖>`；權杖在到期前 60 秒內，或連線時收到 `401`，以 refresh token 換新一次（帶 `resource`）。探索收到 `401` 時，`last_error` 說明伺服器要求 OAuth 授權；收到 `403` 且 `WWW-Authenticate` 為 `error="insufficient_scope"` 時，記下其中的 `scope`，`last_error` 說明需要重新授權以取得額外權限，下次授權時一併要求。

### 6.1 GET /api/mcp/presets

取得內建範本：`mcp_time`（時間與時區，Python 內嵌腳本）與 `mcp_filesystem`（`npx -y @modelcontextprotocol/server-filesystem@2026.8.31 <backend/mcp_filesystem_sandbox 的絕對路徑>`）。檔案系統範本釘選套件版本，只開放專屬的沙箱目錄（與含索引中繼資料的 `DATA_DIR` 完全分開），呼叫本端點時自動建立該目錄。不提供網頁擷取類範本：`stdio` 子行程的出站連線不受 `web_fetch` 的 SSRF、網域白名單與網址來源限制約束。

**回應**：`{"status": "success", "presets": [...]}`

### 6.2 GET /api/mcp/servers

**查詢參數**：`is_enabled`（選填）。**回應**：`{"status": "success", "total": 2, "servers": [伺服器物件, ...]}`，依 ID 由新到舊。

### 6.3 POST /api/mcp/servers

新增伺服器，建立後立即連線並探索工具。

| 欄位 | 型態 | 必填 | 預設 |
|---|---|---|---|
| `name` | string | 是 | — |
| `display_name` | string | 是 | — |
| `description` | string | 否 | `null` |
| `transport_type` | string | 否 | `stdio` |
| `command` / `args` / `env_vars` | string / array / object | `stdio` 時 `command` 必填 | `null` |
| `url` / `headers` | string / object | HTTP 時 `url` 必填 | `null` |
| `is_enabled` | boolean | 否 | `true` |
| `requires_approval` | boolean | 否 | `true` |
| `timeout` | integer | 否 | `30` |
| `oauth_client` | object | 否（HTTP 時使用） | `null`；`client_id`、`client_secret`、`scope`，授權伺服器不支援動態註冊時必須填入 `client_id` |

**回應**：`{"status": "success", "message": "MCP 伺服器建立成功", "server": {...}}`。探索失敗時伺服器仍會建立，但 `status` 為 `error`，`last_error` 只記錄錯誤代碼；SSRF 拒絕時另註明遭 SSRF 防護拒絕，完整原因同樣只寫入伺服器日誌。同名時回傳 `400` `已存在同名 MCP 伺服器: <名稱>`。

### 6.4 GET /api/mcp/servers/{server_id}

**回應**：`{"status": "success", "server": {...}}`；找不到時回傳 `404` `找不到該 MCP 伺服器`。

### 6.5 PUT /api/mcp/servers/{server_id}

只需帶入要變更的欄位（`name` 無法修改）。送出 `env_vars` 或 `headers` 時整個取代原值，值為 `••••••••` 的鍵沿用已儲存的值，沒有已儲存的值時回傳 `400`。`oauth_client` 的 `client_secret` 同樣可以保留 `••••••••`；變更 `url` 或管理員填入的 client 時清除已保存的 OAuth 權杖，送出相同的 client 則保留；`client_id` 為空時移除管理員填入的 client。更新後不會自動重新探索，請呼叫 6.7。**回應**：`{"status": "success", "message": "MCP 伺服器設定更新成功", "server": {...}}`。

### 6.6 DELETE /api/mcp/servers/{server_id}

**回應**：`{"status": "success", "message": "MCP 伺服器已成功刪除"}`

### 6.7 POST /api/mcp/servers/{server_id}/discover

重新連線並探索工具、resources 與 prompts，結果寫入 `discovered_tools`、`discovered_resources`、`discovered_prompts`，協商到的協定版本寫入 `protocol_version`。名稱不符合 `[A-Za-z0-9_.-]{1,128}`、`inputSchema` 含工具定義以外的 `$ref`（不會下載網路上的 schema），或 HTTP 傳輸下 `x-mcp-header` 不合規則的工具會被略過（只寫入伺服器日誌），不會出現在 `tools` 中，也不會提供給 Agent。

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

失敗時回傳 `400`，`detail` 只含錯誤代碼（SSRF 拒絕時另註明遭 SSRF 防護拒絕）；伺服器的 `status` 同時改為 `error`。

### 6.8 PATCH /api/mcp/servers/{server_id}/toggle

**回應**：`{"status": "success", "is_enabled": false, "message": "MCP 伺服器已停用"}`

### 6.9 POST /api/mcp/servers/{server_id}/tools/{tool_name}/test

實際呼叫一次工具（`tools/call`）。`tool_name` 是 MCP 伺服器上的原始工具名稱。

**請求主體**：`{"arguments": {"timezone": "Asia/Taipei"}}`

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

呼叫失敗時 `result` 為 `{"is_success": false, "duration_seconds": ..., "error": "伺服器內部錯誤，請聯絡系統管理員並提供錯誤代碼（錯誤代碼：…）", "error_id": "…"}`；完整原因（例如子行程的 stderr、JSON-RPC 錯誤或 SSRF 拒絕原因）只寫入伺服器日誌。Agent 呼叫 MCP 工具失敗時收到相同的結果。

`content` 交給模型前，圖片、音訊與內嵌資源的二進位資料換成 `"omitted": "二進位內容不提供給模型"`，`resource_link` 只保留 `uri`、`name`、`title`、`description`、`mimeType`。工具回傳 `structuredContent` 時一併出現在 `result`，與它相同的 JSON 文字區塊從 `content` 略過；`outputSchema` 不做驗證。

### 6.10 POST /api/mcp/servers/{server_id}/oauth/start

依 MCP 授權規格（`2026-07-28`）為 HTTP / SSE 伺服器開始授權碼流程，不需要請求主體；`stdio` 伺服器或沒有 `url` 時回傳 `400`。授權伺服器導回的網址必須是 HTTPS 或 localhost，否則回傳 `400`。

1. 對伺服器送出不帶權杖的 `server/discover`，從 `401` 回應的 `WWW-Authenticate` 讀取 `resource_metadata` 與 `scope`；沒有 `resource_metadata` 時依序嘗試 `/.well-known/oauth-protected-resource<路徑>` 與 `/.well-known/oauth-protected-resource`。
2. 讀取授權伺服器的中繼資料（RFC 8414 的 `/.well-known/oauth-authorization-server`，再退回 OpenID Connect 的位置）；找不到受保護資源的中繼資料時，以 MCP 伺服器的來源當作授權伺服器。中繼資料的 `issuer` 必須與用來組網址的 issuer 完全相同，`code_challenge_methods_supported` 必須存在且包含 `S256`，授權、權杖與註冊端點必須是 HTTPS（loopback 除外），否則拒絕。
3. 依序使用 `oauth_client` 中管理員填入的 client；授權伺服器宣告 `client_id_metadata_document_supported` 且 AskMiao 以 HTTPS 提供時，以 Client ID Metadata Document 的網址（[6.13](#613-get-apimcpoauthclient-metadatajson)）當作 `client_id`；再來才是動態註冊（RFC 7591，公開 client，`token_endpoint_auth_method` 為 `none`，`application_type` 在回呼網址為 localhost 時為 `native`，否則為 `web`）。動態註冊得到的 client 綁定核發它的授權伺服器（`issuer`），授權伺服器變更時重新註冊並清除已保存的權杖；管理員填入的 client 遇到授權伺服器變更時回傳 `400`，請管理員更新。
4. 產生 PKCE（S256）與一次性的 `state`，記下預期的 `issuer`，回傳授權網址，其中帶 `resource`（RFC 8707）與 `scope`：管理員填入的 scope，沒有時用上次授權要求的 scope，再沒有時用第 1 步 `WWW-Authenticate` 的 `scope`，最後才是 `scopes_supported`；連線時記下的 `insufficient_scope` 會合併進去。

**回應**：`{"status": "success", "authorization_url": "https://auth.example.com/authorize?..."}`，由管理員在瀏覽器開啟。

| 狀態碼 | 情況 |
|---|---|
| `400` | 回呼網址不是 HTTPS 或 localhost；授權伺服器既不支援 Client ID Metadata Document、也沒有註冊端點，又沒有填入 `client_id`：`授權伺服器不支援 Client ID Metadata Document 或動態註冊，請在 MCP 伺服器設定中填入 OAuth client_id`；管理員填入的 client 屬於先前的授權伺服器；中繼資料不符上述條件、網址被 SSRF 防護拒絕，或其他探索失敗（只附錯誤代碼） |
| `404` | `找不到該 MCP 伺服器` |

授權伺服器導回的 `redirect_uri` 是後端依本次請求的網址組出的 `/api/mcp/oauth/callback`；經過反向代理時，代理必須把用戶端看到的 scheme 與主機傳給後端，否則導回的位址會錯誤。OAuth 端點的請求經 SSRF 驗證、只跟隨同一來源的轉址，逾時 15 秒、回應最多 256 KiB。

### 6.11 GET /api/mcp/oauth/callback

**公開**：授權伺服器在瀏覽器中導回的位址，不需要存取權杖，以 6.10 產生的一次性 `state` 對應發起授權的管理員與伺服器。`state` 10 分鐘內有效、使用一次即失效；它存在後端行程的記憶體中，後端重啟後失效，執行多個 worker 時，回呼必須送到處理 6.10 的同一個行程（例如以 sticky routing）。

**查詢參數**：`state`、`code`（或授權伺服器回傳的 `error`），以及 `iss`。後端先依 RFC 9207 比對 `iss`：授權伺服器宣告 `authorization_response_iss_parameter_supported` 時必須有 `iss`，有 `iss` 時一律與記下的 `issuer` 逐字比對，不符時回傳 `400` 的 HTML 頁面，不換取權杖、也不顯示授權伺服器的錯誤內容。通過後以 `code`、`code_verifier`、`redirect_uri` 與 `resource` 換取權杖並加密保存，寫入安全事件 `ADMIN_MCP_OAUTH_AUTHORIZED`，回傳簡短的 HTML 頁面（`200`）。`state` 無效或過期、沒有 `code`、換取失敗時回傳 `400` 的 HTML 頁面（換取失敗只顯示錯誤代碼），伺服器已刪除時回傳 `404`。之後請呼叫 6.7 重新探索。

### 6.12 DELETE /api/mcp/servers/{server_id}/oauth

清除已保存的 OAuth 權杖，保留 OAuth client 設定。**回應**：`{"status": "success", "message": "已清除 OAuth 授權", "server": {...}}`

### 6.13 GET /api/mcp/oauth/client-metadata.json

**公開**：AskMiao 的 OAuth Client ID Metadata Document。網址本身就是 `client_id`，授權伺服器以它取得用戶端資料：`client_id`、`client_name`（`AskMiao`）、`redirect_uris`（本次請求組出的 `/api/mcp/oauth/callback`）、`grant_types`（`authorization_code`、`refresh_token`）、`response_types`（`code`）、`token_endpoint_auth_method`（`none`）與 `application_type`。只有 AskMiao 以 HTTPS 提供、且授權伺服器宣告支援時才會用到；經過反向代理時，代理必須把用戶端看到的 scheme 與主機傳給後端，網址才會與 `client_id` 一致。

---

## 7. Agent Skills `/api/skills`

管理符合 [Agent Skills](https://agentskills.io/specification) 規格的技能。技能檔案存放在 `SKILLS_DIR/<name>/`，資料庫的 `agent_skills` 資料表只保存解析後的中繼資料與啟用狀態。除了 7.1，所有端點都需要**管理員**權限。

Agent 以漸進揭露使用技能：有啟用且檔案存在的技能時，[`GET /api/chat/tools`](#23-get-apichattools) 多出 `activate_skill`（說明中列出技能名稱與描述）與 `read_skill_resource` 兩個內建工具；模型呼叫 `activate_skill` 才取得 `SKILL.md` 內文（去掉 frontmatter，包在 `<skill_content>` 中）與技能內的檔案清單，需要時再以 `read_skill_resource` 讀取單一 UTF-8 文字檔。技能內容是管理員安裝的指示，不包上 `<untrusted_tool_result>`，但不能推翻系統提示詞的資料安全與引用規則。兩個技能工具都不需要核准。

**腳本執行**：技能中的腳本預設不會執行。管理員以 [7.8](#78-patch-apiskillsskill_idsettings) 開啟技能的 `allow_scripts` 後，Agent 多出 `run_skill_script`（參數 `skill`、`path`、`args`、`stdin`），預設每次執行都需要發問的使用者核准（見 [2.9](#29-post-apichatapprovalsapproval_id)）；技能的 `allowed-tools` 列出 `run_skill_script` 時，該技能在一次提問中啟用後，它的腳本在該次提問的其餘過程中不再要求核准。只執行 `.py`（後端的 Python，以 `-I` 執行）、`.sh`（`bash`）、`.js` 與 `.mjs`（`node`），主機上沒有對應的直譯器或其他副檔名時拒絕。腳本在技能目錄的暫存複本中執行（無法修改安裝的技能），環境變數與 `stdio` MCP 子行程相同（後端的設定與金鑰不會傳入），逾時時整個行程群組終止。結果為 `exit_code`、`timed_out`、`duration_seconds`、`stdout`、`stderr`、`output_truncated`，與外部工具一樣包上不可信標記；時間、輸出與參數上限見 [設定參考：資源上限](configuration.md#資源上限)。這**不是沙箱**：腳本以後端的系統帳號執行，能讀取該帳號可讀的檔案、也能連上網路，只對信任的技能開啟。

### 技能物件

| 欄位 | 型態 | 說明 |
|---|---|---|
| `id` | integer | 技能 ID |
| `name` | string | 技能名稱（取自 `SKILL.md` 的 `name`），同時是目錄名稱與 `/技能名稱` 指令 |
| `description` | string | 何時使用此技能，列在 `activate_skill` 的工具說明中 |
| `license` / `compatibility` / `allowed_tools` | string | `SKILL.md` 的選填欄位；技能在一次提問中啟用（模型呼叫 `activate_skill` 或訊息以 `/技能名稱` 開頭）後，`allowed_tools` 以空白分隔的每個工具名稱（`(` 之前的部分）在該次提問的其餘過程中不再要求核准（`run_skill_script` 只限這個技能的腳本） |
| `allow_scripts` | boolean | 是否允許 `run_skill_script` 執行此技能的腳本，預設 `false` |
| `allowed_user_ids` | array \| null | 可使用此技能的帳號 id；`null` 表示所有使用者，空陣列表示沒有人（例如清單中的帳號都已刪除） |
| `metadata` | object | `SKILL.md` 的 `metadata`，值一律轉成字串 |
| `warnings` | array | 解析時發現、但不影響載入的問題 |
| `is_enabled` | boolean | 是否提供給 Agent |
| `files_present` | boolean | `SKILLS_DIR/<name>/SKILL.md` 是否存在；不存在時技能不會提供給 Agent |
| `created_at` / `updated_at` | string | 時間戳記 |

### 7.1 GET /api/skills/enabled

需登入。列出啟用、檔案存在且呼叫者可使用（`allowed_user_ids` 為 `null` 或包含呼叫者）的技能，供輸入框的 `/` 技能提示使用。限定給其他帳號的技能也不會出現在呼叫者的 Agent 工具中，啟用、讀取或執行時一律拒絕。

**回應**：`{"status": "success", "skills": [{"name": "meeting-minutes", "description": "…"}]}`

### 7.2 GET /api/skills

**回應**：`{"status": "success", "total": 1, "skills": [技能物件, ...]}`，依名稱排序。

### 7.3 GET /api/skills/{skill_id}

**回應**：`{"status": "success", "skill": {...}}`，在技能物件之外另有 `body`（`SKILL.md` 內文，讀不到時為 `null` 並附 `load_error`，內容為固定的說明與錯誤代碼，完整原因只寫入伺服器日誌）、`resources`（`SKILL.md` 以外的檔案相對路徑，最多 100 個）與 `resources_truncated`。找不到時回傳 `404` `找不到該技能`。

### 7.4 POST /api/skills/upload

`multipart/form-data`，欄位 `file` 為技能目錄的 `.zip`（`SKILL.md` 在根目錄或唯一的頂層目錄中；副檔名 `.skill` 也視為 zip）或單一 `SKILL.md`，最多 10 MiB。**查詢參數**：`replace`（預設 `false`），為 `true` 時取代同名技能的整個目錄。不壓縮、直接上傳資料夾見 [7.5](#75-post-apiskillsupload-folder)。

`name` 必須符合規格（小寫英數與連字號、最多 64 字、不以連字號開頭或結尾、不含連續連字號），且必須有 `description`；壓縮檔不可含絕對路徑、`..`、含冒號的路徑段落（磁碟代號、NTFS 替代資料流）或符號連結，解壓後最多 500 個檔案、50 MiB，`SKILL.md` 最多 256 KiB。`name` 與頂層目錄名不同、欄位超過規格長度、未知的 frontmatter 欄位等問題列入 `warnings`，技能照常安裝。

**回應**：`{"status": "success", "message": "已安裝技能「meeting-minutes」", "skill": 技能物件}`（`replace` 為 `true` 且取代了既有的同名技能時，`message` 為 `已更新技能「…」`）；不合規時回傳 `400` 並說明原因，同名技能已存在且 `replace` 為 `false` 時回傳 `409` `已存在同名技能：<名稱>`。

### 7.5 POST /api/skills/upload-folder

`multipart/form-data`，每個檔案一個 `files` 欄位，檔名為檔案在所選資料夾中的相對路徑（含資料夾本身的名稱，例如 `skills/pdf/SKILL.md`，即瀏覽器的 `webkitRelativePath`）。**查詢參數**：`replace`，與 [7.4](#74-post-apiskillsupload) 相同。

每個含 `SKILL.md` 的目錄各安裝成一個技能，所以可以上傳單一技能的資料夾，也可以上傳內含多個技能的資料夾（例如 `~/.agents/skills`）。技能目錄內的其他 `SKILL.md` 視為該技能的檔案，不另外安裝；不在任何技能目錄內的檔案不會安裝。路徑段落為 `.git`、`__MACOSX`、`.DS_Store` 的檔案略過。路徑含絕對路徑、`..` 或含冒號的段落時整個請求回傳 `400`；整個資料夾（含略過的檔案）最多 1000 個檔案、50 MiB，超過時分別回傳 `400` `無法讀取上傳的資料夾，一次最多 1000 個檔案` 與 `資料夾超過 50 MiB`；每個技能最多 500 個檔案，其餘規則與 7.4 相同。

逐一安裝：不合規、與資料夾中其他技能同名、或同名技能已存在且 `replace` 為 `false` 的技能會略過，其他技能照常安裝。

**回應**：`{"status": "success", "message": "已安裝 20 個技能，略過 2 個", "skills": [技能物件, ...], "skipped": [{"path": "skills/ui-styling", "reason": "已存在同名技能：ui-styling", "conflict": true}]}`；只有一個技能且成功時 `message` 與 7.4 相同。沒有任何技能安裝成功時：全部因同名技能已存在而略過回傳 `409`，否則回傳 `400`；只有一個技能時 `detail` 為該技能的原因，多個時為 `沒有安裝任何技能：<路徑>：<原因>；…`。資料夾中沒有 `SKILL.md` 時回傳 `400` `資料夾中找不到 SKILL.md`。每個安裝的技能各寫入一筆安全事件 `ADMIN_SKILL_INSTALLED`。

### 7.6 PATCH /api/skills/{skill_id}/toggle

**回應**：`{"status": "success", "is_enabled": false, "message": "技能已停用"}`

### 7.7 DELETE /api/skills/{skill_id}

刪除資料庫紀錄與技能目錄。**回應**：`{"status": "success", "message": "已刪除技能「meeting-minutes」"}`

### 7.8 PATCH /api/skills/{skill_id}/settings

設定腳本執行與可使用的帳號，只需帶入要變更的欄位。

| 欄位 | 型態 | 說明 |
|---|---|---|
| `allow_scripts` | boolean | 是否允許執行腳本（見上方「腳本執行」） |
| `allowed_user_ids` | array | 可使用此技能的帳號 id；空陣列表示所有使用者（存為 `null`） |

**回應**：`{"status": "success", "message": "技能設定已更新", "skill": 技能物件}`；`allowed_user_ids` 含不存在的帳號時回傳 `400` `找不到使用者：<id>`。成功時寫入安全事件 `ADMIN_SKILL_SETTINGS_UPDATED`。刪除帳號時，該帳號會從每個技能的 `allowed_user_ids` 中移除；清單因此變成空的技能不會改為所有人可用，而是沒有人能使用。

---

## 8. 管理後台 `/api/admin`

> 本模組所有端點都需要**管理員**權限。

### 8.1 使用者管理

| 方法 | 路徑 | 說明 |
|---|---|---|
| GET | `/api/admin/users` | 所有使用者，每筆為 `UserProfile`（`id`、`username`、`email`、`role`、`is_active`、`is_admin`、`created_at`、`last_login`），不含 `hashed_password` |
| PUT | `/api/admin/users/{user_id}` | 更新 `username`、`email`、`is_active`、`is_admin`（只需帶入要變更的欄位）；名稱或電子郵件重複時回傳 `400`（`使用者名稱已存在`、`電子郵件已存在`） |
| POST | `/api/admin/users` | 新增使用者：主體 `username`、`email`、`password`、`is_admin`，套用與自行註冊相同的規則；不符或重複時回傳 `400` 與原因，超過長度上限（`username` 50、`email` 254、`password` 256 字元）時回傳 `422`，成功回傳 `201` 與 `UserProfile` |
| PUT | `/api/admin/users/{user_id}/password` | 重設密碼：主體 `{"new_password": "..."}`，須符合密碼強度規則；成功後該帳號已簽發的權杖全部失效。不能用來變更自己的密碼（`400`，請改用 [1.6](#16-post-apiauthchange-password)） |
| GET | `/api/admin/users/{user_id}/llm-connections` | `{"personal": [...], "shared": [...]}`：該帳號的個人連線，以及每個共用連線另帶 `all_users`（開放給所有帳號）與 `allowed`（這個帳號能否使用） |
| PUT | `/api/admin/users/{user_id}/llm-connections` | 主體 `{"shared_connection_ids": [...]}`：把帳號加入列出的限定帳號共用連線，並從其餘限定帳號的共用連線移除；開放給所有帳號的連線不受影響，不存在的連線 ID 回傳 `400`。回傳與 GET 相同的格式 |
| DELETE | `/api/admin/users/{user_id}` | 刪除使用者，連同所有對話與個人 API 連線；該帳號上傳的文件與建立的工具保留，建立者欄位改為空值；該帳號從技能的 `allowed_user_ids` 與共用連線的名單中移除（見 [7.8](#78-patch-apiskillsskill_idsettings)） |

管理員不能停用或刪除自己的帳號，也不能移除自己的管理員權限，這些請求回傳 `400`。`PUT` 的 `username` 須為 3–50 字元，只能包含中文、英文字母、數字、底線與連字號（同註冊），`email` 須為有效的電子郵件，否則回傳 `422`；切換 `is_admin` 時 `role` 一併改為 `admin` 或 `user`。

`PUT` 回傳 `{"message": "使用者更新成功", "user": {...}}`，`user` 是更新後的 `UserProfile`；`DELETE` 回傳 `{"message": "使用者刪除成功"}`。兩者找不到使用者時回傳 `404` `使用者不存在`，成功時都會清除統計快取。停用、刪除帳號或取消管理員身分在下一個請求立即生效：停用或刪除的帳號已簽發的權杖隨即失效，也無法再登入；取消管理員身分後，管理端點回傳 `403`。

變更與刪除帳號會寫入安全日誌並記錄操作的管理員：`PUT` 有實際變更時寫入 `ADMIN_USER_UPDATED`（目標帳號 id，以及 `username`、`email`、`is_active`、`is_admin` 變更前後的值），`DELETE` 寫入 `ADMIN_USER_DELETED`（目標帳號 id、使用者名稱與是否為管理員）；新增帳號、重設密碼與設定共用連線分別寫入 `ADMIN_USER_CREATED`、`ADMIN_PASSWORD_RESET`、`ADMIN_USER_LLM_ACCESS_UPDATED`。

### 8.2 統計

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

### 8.3 對話與文件

| 方法 | 路徑 | 說明 |
|---|---|---|
| GET | `/api/admin/conversations` | 全系統最近更新的 50 段對話 |
| GET | `/api/admin/conversations/{conversation_id}/messages` | 任一對話的全部訊息（依時間先後）；直接序列化資料表，含原始 `context_used` |
| DELETE | `/api/admin/conversations/{conversation_id}` | 刪除任一對話與訊息 |
| GET | `/api/admin/documents` | 全部文件（新到舊），欄位與 `GET /api/documents/` 相同，不含完整文字 |
| DELETE | `/api/admin/documents/{document_id}` | 與 `DELETE /api/documents/{document_id}` 相同：刪除資料庫紀錄、片段與索引，以及上傳原檔 |

### 8.4 檢索與索引維運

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

`total_documents` 是片段數。`GET /api/admin/vector-store/statistics` 回傳 `total_documents`（同樣是片段數）、`total_vectors`、`embedding_dimension`、`bm25_status`（`Available` 或 `Not Available`）、`similarity_threshold`、`chunk_size`、`chunk_overlap` 與 `last_reindex`，沒有 `index_type`、`vector_index_exists`、`bm25_index_exists`。

`POST /api/admin/vector-store/reindex` 回傳 `{"message": "索引重建已觸發", "ok": true, "info": {...}}`；`DELETE /api/admin/vector-store/clear` 回傳 `{"message": "向量庫已清空"}`。

### 8.5 共用 API 連線

管理員建立、可指定給帳號使用的連線，欄位同 [第 3 節的連線物件](#3-api-連線-apillm-connections)，另有 `allowed_user_ids`。

- `GET /api/admin/llm-connections`：`{"connections": [連線物件]}`。
- `POST /api/admin/llm-connections`：主體同第 3 節的新增，另加必填的 `allowed_user_ids`：`[]` 表示所有帳號（回應為 `null`），列出 ID 則只限這些帳號；不存在的帳號 ID 回傳 `400`。
- `PUT /api/admin/llm-connections/{connection_id}`：只更新有帶的欄位，規則同第 3 節的 `PUT`（欄位不可設為 `null`、`api_key` 不可為空字串、變更 `provider` 或 `api_base` 時清除原本的金鑰）；`allowed_user_ids` 的規則同上。
- `DELETE /api/admin/llm-connections/{connection_id}`：刪除連線，所有帳號都無法再使用。

共用連線的 API 位址不受公開位址的限制，可以指向內部網路（例如本機的 Ollama 或 vLLM）。新增、更新與刪除會以 `ADMIN_LLM_CONNECTION_*` 寫入安全日誌。更新後不再提供某個系統模型所用的模型，或刪除連線時，該用途的指定會一併取消（見 8.6）。

### 8.6 系統模型

文件摘要與掃描 PDF 的 OCR 由系統代為呼叫模型，各自指定一條共用連線與其中一個模型（見 [設定參考：系統模型](configuration.md#系統模型)）。

- `GET /api/admin/system-models`：`{"document_summary": 指定, "pdf_ocr": 指定}`，指定為 `{"connection_id": 1, "model_name": "gemma3:12b", "reasoning_effort": "none"}` 或 `null`（未指定）。
- `PUT /api/admin/system-models`：主體同回應格式，兩個鍵都必須帶（缺少時回傳 `422`），`null` 表示取消指定。指定的三個欄位都必填，`reasoning_effort` 為 `none`、`minimal`、`low`、`medium`、`high`、`xhigh`、`max` 之一，其他值回傳 `422`。連線不存在、不是共用連線，或模型不在該連線的模型清單內時回傳 `400`，兩個用途都不會變更。成功後回傳新的指定，並以 `ADMIN_SYSTEM_MODELS_UPDATED` 寫入安全日誌。

```json
{"document_summary": {"connection_id": 3, "model_name": "qwen3:8b", "reasoning_effort": "none"}, "pdf_ocr": null}
```

### 8.7 組織指示

- `GET /api/admin/agent-instructions`：`{"content": "…"}`，沒有設定時為空字串。
- `PUT /api/admin/agent-instructions`：主體 `{"content": "…"}`，規則同 [2.18](#218-getput-apichatinstructions)；成功後以 `ADMIN_AGENT_INSTRUCTIONS_UPDATED` 寫入安全日誌（只記字數）。

組織指示對所有帳號的提問生效，排在個人指示之前。

---

## 9. 健康檢查

| 方法 | 路徑 | 回應 |
|---|---|---|
| GET | `/` | `{"message": "ChatBot API is running"}` |
| GET | `/health` | `{"status": "healthy"}` |

互動式文件 `/docs`、`/redoc` 與 OpenAPI 規格 `/openapi.json` 只在 `ENABLE_API_DOCS=true` 時提供（不需要登入），設為 `false` 時這三個路徑回傳 `404`。

---

## 10. 錯誤處理

### 回應格式

錯誤回應大多是 JSON，訊息放在 `detail` 欄位：

```json
{"detail": "找不到該自訂 API 工具"}
```

例外是速率限制的 `429`（純文字 `Rate limit exceeded. Please try again later.`）與未攔截例外的 `500`（純文字 `Internal Server Error`，見下方「錯誤代碼機制」），兩者都沒有 `detail`。

欄位驗證失敗（`422`）時，`detail` 是 FastAPI 的錯誤陣列（前端送出聊天訊息時會把每一項的 `msg` 取出顯示，例如附件過大）：

```json
{"detail": [{"type": "missing", "loc": ["body", "content"], "msg": "Field required", "input": {}}]}
```

### 錯誤代碼機制

未預期的伺服器例外**不會**回傳例外訊息或堆疊（CWE-209 / CWE-497）。依端點的處理方式，用戶端收到下列三種回應之一：

1. **附錯誤代碼**：多數端點攔截例外後產生一組 12 碼的隨機錯誤代碼，完整例外寫入伺服器日誌，可依代碼查詢。HTTP 錯誤回應沒有獨立的 `error_id` 欄位，代碼包在 `detail` 字串中；狀態碼依端點而定（例如 [5.1](#51-post-apiapi-toolsparse-spec) 為 `500`，[6.7](#67-post-apimcpserversserver_iddiscover) 為 `400`）：

   ```json
   {"detail": "伺服器內部錯誤，請聯絡系統管理員並提供錯誤代碼（錯誤代碼：9f2c71a4b8de）"}
   ```

2. **固定訊息、沒有錯誤代碼**：部分 `500` 只回傳固定的說明，例如註冊的 `註冊失敗: 內部錯誤，請聯絡系統管理員`、[4.6](#46-post-apidocumentsrebuild-index) 的 `索引重建失敗: 內部錯誤，請聯絡系統管理員` 與 `POST /api/admin/vector-store/reindex` 的 `重建失敗: 內部錯誤，請聯絡系統管理員`；完整例外仍寫入伺服器日誌，但沒有代碼可查。
3. **純文字 `Internal Server Error`**：後端沒有全域的例外處理器，端點沒有攔截的例外由 Starlette 回傳 `500` 純文字 `Internal Server Error`（例如 [4.5](#45-delete-apidocumentsdocument_id) 刪除文件時移除索引失敗）。

`error_id` 欄位只出現在聊天串流的 `error` 事件（見 [2.1](#21-post-apichatsend)）、[2.3](#23-get-apichattools) 的 `partial` 回應與工具執行結果（[5.9](#59-post-apiapi-toolstool_idtest)、[6.9](#69-post-apimcpserversserver_idtoolstool_nametest) 的 `result` 與 Agent 收到的工具結果），值與訊息中的代碼相同。

回應帶 `X-Request-ID` 標頭，聊天串流的 `error` 事件與工具清單的 `partial` 回應另附同一個 `request_id`。只有未攔截例外的 `500` 沒有 `X-Request-ID`：它由 Starlette 最外層的 `ServerErrorMiddleware` 產生，不經過加上標頭的中介層。依錯誤代碼找到日誌行後，再以該行方括號中的請求 ID 搜尋，就能看到同一個請求的存取紀錄、模型與工具呼叫（見 [架構說明：日誌](architecture.md#日誌與請求追蹤)）。

只描述使用者輸入本身的驗證錯誤（例如 OpenAPI 規格格式不合法）則直接回傳可據以修正的訊息。SSRF 防護的拒絕原因可能含伺服器端解析出的內網 IP 或轉址目標，因此 `parse-spec`、自訂 API 工具與 `web_fetch` 遭拒時只說明「SSRF 防護拒絕連線」並附錯誤代碼，完整原因只寫入伺服器日誌。

### 常見狀態碼

| 狀態碼 | 說明 |
|---|---|
| `400` | 請求內容錯誤：名稱重複、規格解析失敗（含 YAML 別名）、網址未通過 SSRF 驗證、密碼規則不符、不支援的模型，或更新工具與 MCP 伺服器時送回 `••••••••` 但沒有已儲存的值 |
| `401` | 缺少或無效的存取權杖（`Not authenticated`、`認證權杖無效：驗證失敗`、`權杖已被撤銷`；帳號已刪除或停用，或權杖簽發後變更過密碼時也是 `認證權杖無效：驗證失敗`）、登入失敗 |
| `403` | 權限不足（`需要管理員權限`），或 `ALLOW_REGISTRATION=false` 時的註冊請求（`目前不開放註冊，請聯絡管理員建立帳號`） |
| `404` | 資源不存在（對話、文件、工具、MCP 伺服器、使用者、待核准的工具呼叫），或 `ENABLE_API_DOCS=false` 時的 `/docs`、`/redoc`、`/openapi.json` |
| `413` | 請求本文超過上限，或使用者的附件儲存量已達上限 |
| `422` | 欄位驗證失敗（含長度、數量與大小上限） |
| `429` | 超過速率限制（回應為純文字 `Rate limit exceeded. Please try again later.`，附 `Retry-After: 60`）、登入識別或來源 IP 因登入失敗次數過多而暫停登入（`登入失敗次數過多，請稍後再試`，`Retry-After` 為剩餘秒數；暫停期間即使密碼正確也一樣），或同一位使用者同時進行的回答串流超過 2 個 |
| `500` | 未預期例外：`detail` 中附錯誤代碼、固定的說明，或純文字 `Internal Server Error`（見「錯誤代碼機制」） |

自訂 API 工具的執行結果（[5.9](#59-post-apiapi-toolstool_idtest) 的測試端點與 Agent 的工具結果）另以 `status_code` 欄位回報：請求送出後為上游回傳的狀態碼；後端自行中止時附 `error`，狀態碼為 `400`（參數無效）、`403`（SSRF 防護拒絕）、`500`（未預期例外）、`502`（上游回應超過 1 MiB，或無法取得 OAuth2 存取權杖）或 `504`（超過工具的總時限）。這些不是 API 本身的 HTTP 狀態碼，測試端點仍回傳 `200`。

### 安全回應標頭

回應會加上 `X-Content-Type-Options: nosniff`、`X-Frame-Options: DENY`、`X-XSS-Protection: 1; mode=block`、`Referrer-Policy: strict-origin-when-cross-origin` 與 `Permissions-Policy: geolocation=(), microphone=(), camera=()`，並移除 `Server` 標頭。

中介層由外而內依序為 AccessLog（加上 `X-Request-ID`）→ BodyLimit → CORS → RateLimit → SecurityHeaders，在 SecurityHeaders 之前就回應的請求不會帶上述安全標頭：速率限制的 `429`、依 `Content-Length` 判定超過上限的 `413`，以及 CORS 預檢（`OPTIONS`）回應。未攔截例外的 `500` 由更外層的 Starlette `ServerErrorMiddleware` 產生，安全標頭與 `X-Request-ID` 都沒有。

---

## 11. 已知限制

以下是現況，整合時請留意：

- 存取權杖回應的 `expires_in` 固定為 `1800`，不隨 `ACCESS_TOKEN_EXPIRE_MINUTES` 變動。
- 權杖撤銷名單、速率限制計數、登入失敗節流的計數與暫停狀態、每位使用者的同時串流數與待核准的工具呼叫都存在單一後端行程的記憶體中；多行程或多台部署時彼此不共享，後端重啟後清空（暫停中的登入隨即解除）。速率限制追蹤的來源 IP 最多 10,000 個，最久未活動的先淘汰；登入節流追蹤的登入識別與來源 IP 也各最多 10,000 個，最久沒有新失敗的先淘汰。
- 速率限制與登入節流都依來源 IP 計算：未設定 `FORWARDED_ALLOW_IPS` 時，經由 Vite 開發代理或反向代理連線的所有使用者共用同一個來源 IP，除了共用速率限制的額度，依位址的登入失敗次數也一起累計，達到門檻時經由該代理的所有登入都會暫停。
- 附件與對話檔案的儲存量沒有自動清除機制：使用者達到 200 MiB 上限後，需刪除對話檔案或含附件的對話，才能再送出附件或讓研究助理建立檔案。
- 8.3.0 以前送出的附件仍以 base64 存在訊息中，可以照常顯示與帶入前文，但不在對話檔案清單中，研究助理也不能修改。