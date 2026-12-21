# MCP 伺服器 `/api/mcp`

[繁體中文](mcp.md) | [English](mcp_en.md)

> 通用約定、權限層級與錯誤格式見 [API 參考](../api.md)。

## 目錄

- [伺服器物件](#伺服器物件)
- [GET /api/mcp/presets](#get-apimcppresets)
- [GET /api/mcp/servers](#get-apimcpservers)
- [POST /api/mcp/servers](#post-apimcpservers)
- [GET /api/mcp/servers/{server_id}](#get-apimcpserversserver_id)
- [PUT /api/mcp/servers/{server_id}](#put-apimcpserversserver_id)
- [DELETE /api/mcp/servers/{server_id}](#delete-apimcpserversserver_id)
- [POST /api/mcp/servers/{server_id}/discover](#post-apimcpserversserver_iddiscover)
- [PATCH /api/mcp/servers/{server_id}/toggle](#patch-apimcpserversserver_idtoggle)
- [POST /api/mcp/servers/{server_id}/tools/{tool_name}/test](#post-apimcpserversserver_idtoolstool_nametest)
- [POST /api/mcp/servers/{server_id}/oauth/start](#post-apimcpserversserver_idoauthstart)
- [GET /api/mcp/oauth/callback](#get-apimcpoauthcallback)
- [DELETE /api/mcp/servers/{server_id}/oauth](#delete-apimcpserversserver_idoauth)
- [GET /api/mcp/oauth/client-metadata.json](#get-apimcpoauthclient-metadatajson)

管理 Model Context Protocol 伺服器。用戶端以 MCP `2026-07-28` 為主：每個 JSON-RPC 請求的 `_meta` 帶 `io.modelcontextprotocol/protocolVersion`、`io.modelcontextprotocol/clientInfo`（`AskMiao-MCP-Client` 與後端版本號）與 `io.modelcontextprotocol/clientCapabilities`（空物件，不支援 elicitation、sampling、roots），以 `server/discover` 取得伺服器支援的版本與 capabilities，再呼叫 `tools/list`（依 `nextCursor` 讀完所有分頁，最多 50 頁）與 `tools/call`；伺服器宣告 `resources`、`prompts` 時，另以同樣的分頁方式讀取 `resources/list`、`prompts/list`，並以 `resources/read`、`prompts/get` 取用。只支援 `initialize` 交握的舊版伺服器（`2025-11-25`、`2025-06-18`、`2025-03-26`、`2024-11-05`）自動改用交握（見下方「協定世代判斷」）。回應的 `resultType` 為 `input_required` 時視為呼叫失敗。

> 本模組除了 OAuth 回呼（[`GET /api/mcp/oauth/callback`](#get-apimcpoauthcallback)）與 Client ID Metadata Document（[`GET /api/mcp/oauth/client-metadata.json`](#get-apimcpoauthclient-metadatajson)）以外的所有端點（含查詢）都需要**管理員**權限：`stdio` 模式會在主機上執行指定的指令，伺服器設定也含環境變數與標頭等憑證（加密存放，回應中以 `••••••••` 遮蔽）。

新增、修改、啟用或停用、刪除伺服器與清除 OAuth 授權會寫入安全日誌並記錄操作的管理員：`ADMIN_MCP_SERVER_CREATED`、`ADMIN_MCP_SERVER_UPDATED`（`changed` 列出實際變更的欄位名稱，切換啟用狀態也寫入這個事件）、`ADMIN_MCP_SERVER_DELETED`、`ADMIN_MCP_OAUTH_REVOKED`；完成授權寫入 `ADMIN_MCP_OAUTH_AUTHORIZED`。事件只記伺服器 id、名稱、傳輸方式、`is_enabled` 與 `requires_approval`，不記指令參數、網址、環境變數、標頭與 OAuth 設定的內容；`PUT` 沒有實際變更時不寫入。

## 伺服器物件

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
| `requires_approval` | boolean | Agent 呼叫此伺服器的工具前是否需要發問的使用者在對話中核准（見 [`POST /api/chat/approvals/{approval_id}`](chat.md#post-apichatapprovalsapproval_id)）；建立時未指定為 `true`，管理員可逐台關閉 |
| `status` | string | `connected`、`disconnected` 或 `error` |
| `last_error` | string | 最近一次探索失敗的原因 |
| `discovered_tools` | array | 最近一次探索到的工具快取（伺服器回傳的完整定義，含 `title`、`inputSchema`、`outputSchema`、`annotations`）；名稱不符合 `[A-Za-z0-9_.-]{1,128}`、`inputSchema` 含工具定義以外的 `$ref`，或（HTTP 傳輸）`x-mcp-header` 不合規則的工具會被略過 |
| `discovered_resources` | array | 最近一次探索到的 resources（`uri`、`name`、`description`、`mimeType`），最多 200 項；沒有 `uri` 或 `uri` 超過 2,048 字元的項目會被略過 |
| `discovered_prompts` | array | 最近一次探索到的 prompts（`name`、`description`、`arguments`），最多 200 項；名稱不符合 `[A-Za-z0-9_.-]{1,128}` 的 prompt 與參數會被略過 |
| `protocol_version` | string | 最近一次探索協商到的 MCP 協定版本（例如 `2026-07-28` 或舊版的 `2025-06-18`）；呼叫工具時直接沿用，失效時自動重新協商。修改傳輸方式、指令、參數或網址時清除 |
| `oauth_authorized` | boolean | 只出現在回應中：是否已保存 OAuth 權杖（見 [`POST /api/mcp/servers/{server_id}/oauth/start`](#post-apimcpserversserver_idoauthstart)） |
| `oauth_client` | object | 管理員填入的 OAuth client（`client_id`、`client_secret`、`scope`），`client_secret` 以 `••••••••` 遮蔽；沒有填入（或使用動態註冊）時為 `null` |
| `timeout` | integer | 連線與呼叫逾時秒數，預設 30 |
| `created_at` / `updated_at` | string | 時間戳記 |
| `credentials_unreadable` | boolean | 只出現在回應中：`env_vars`、`headers` 或 OAuth 設定無法以目前的 `TOOL_SECRETS_KEY` 解密時為 `true`，無法解密的欄位回傳 `null`，需要重新輸入 |

resources 與 prompts 的說明截斷為 500 字元；伺服器沒有宣告對應的 capability，或讀取清單失敗（只寫入伺服器日誌）時為空陣列。Agent 以 `read_mcp_resource`、`get_mcp_prompt` 取用它們（見 [`GET /api/chat/tools`](chat.md#get-apichattools)）：工具說明列出各伺服器的項目，合計最多 8,000 字元（`MAX_MCP_CATALOG_CHARS`），放不下的伺服器不列出並寫入警告日誌；只接受清單中的 `uri` 與 prompt 名稱，其他值直接拒絕、不連線到伺服器。結果與 MCP 工具結果一樣包上不可信標記，是否需要核准依伺服器的 `requires_approval`。

`env_vars` 與 `headers` 的加密、遮蔽與更新規則同 [自訂 API 工具的憑證](api-tools.md#工具物件)：更新時值仍為 `••••••••` 的鍵沿用已儲存的值，沒有已儲存的值時回傳 `400`；憑證無法解密時，重新輸入之前無法連線或呼叫該伺服器的工具：探索與工具測試端點回傳 `400` `無法以目前的 TOOL_SECRETS_KEY 解密工具憑證，請重新輸入`。

**`stdio` 子行程的環境變數**只繼承系統必要變數，再加上 `env_vars`：Windows 為 `APPDATA`、`HOMEDRIVE`、`HOMEPATH`、`LOCALAPPDATA`、`PATH`、`PATHEXT`、`PROCESSOR_ARCHITECTURE`、`SYSTEMDRIVE`、`SYSTEMROOT`、`TEMP`、`USERNAME`、`USERPROFILE`；其他平台為 `HOME`、`LOGNAME`、`PATH`、`SHELL`、`TERM`、`USER`。後端 `.env` 中的設定不會傳給子行程。

**`stdio` 子行程的生命週期**：每個子行程自成一個行程群組（Windows 為新的 process group，其他平台為新的 session），關閉時連同 `npx`、`uvx` 啟動的孫行程整棵終止（Windows 以 `taskkill /T /F`，其他平台送 `SIGTERM` 再 `SIGKILL` 給整個群組）。每次探索或工具呼叫都會啟動一個子行程，同時最多 4 個，其餘排隊等候，等候超過該伺服器的 `timeout` 秒即失敗。子行程在每次新建的空暫存目錄中執行（結束後刪除），以相對路徑讀不到後端目錄下的 `.env` 與 `keys/`；子行程仍以後端的系統帳號執行，能讀取該帳號可讀的檔案。stderr 持續讀出且只寫入伺服器日誌，單行 JSON-RPC 訊息最多 4 MiB。

**HTTP 模式**的每個請求與轉址都經 SSRF 驗證並把連線固定在驗證過的 IP，指向本機或內網位址的伺服器會被拒絕；本機的 MCP 伺服器請改用 `stdio`。轉址由後端手動跟隨，只接受同一來源（scheme、主機與埠號相同）的轉址，最多 5 次，轉址回應的本文不讀取；轉址到其他來源時中止，管理員設定的標頭與 JSON-RPC 本文不會送往其他網域。每個 JSON-RPC 請求（含轉址）的總時限為該伺服器的 `timeout` 秒。單次回應最多 4 MiB，錯誤訊息不再夾帶對端的回應本文。

**協定世代判斷**：`stdio` 先送 `server/discover` 探測；收到 `DiscoverResult` 就用 `2026-07-28`，收到 `UnsupportedProtocolVersionError`（`-32022`）就改用對方列出、AskMiao 也支援的版本，其他錯誤或 5 秒內沒有回應時改用 `initialize` 交握。HTTP 先 POST 新版的 `server/discover`，每個請求帶 `MCP-Protocol-Version`、`Mcp-Method`，`tools/call`、`resources/read`、`prompts/get` 另帶 `Mcp-Name`（含非 ASCII、控制字元或前後空白時以 `=?base64?…?=` 編碼），工具 `inputSchema` 中標了 `x-mcp-header` 的參數另以 `Mcp-Param-{名稱}` 送出，伺服器回 `HeaderMismatch`（`-32020`）時重新讀取工具清單再試一次；收到 `400`、`404`、`405` 且本文不是新版 JSON-RPC 錯誤時改用 `initialize`（帶 `Mcp-Session-Id` 工作階段，收到 `404` 時重新交握一次，關閉時送 `DELETE`）。`initialize` 也收到 `400`、`404` 或 `405` 時，改以 GET（`Accept: text/event-stream`）開啟舊版 HTTP+SSE 串流，等待伺服器的 `endpoint` 事件，再把 JSON-RPC POST 到該位址、從 SSE 串流讀取回應。`endpoint` 必須與 SSE 網址同一來源，否則拒絕連線；整條串流最多讀取 4 MiB。

**OAuth 權杖**：已授權的伺服器（見 [`POST /api/mcp/servers/{server_id}/oauth/start`](#post-apimcpserversserver_idoauthstart)），HTTP 請求帶 `Authorization: Bearer <存取權杖>`；權杖在到期前 60 秒內，或連線時收到 `401`，以 refresh token 換新一次（帶 `resource`）。探索收到 `401` 時，`last_error` 說明伺服器要求 OAuth 授權；收到 `403` 且 `WWW-Authenticate` 為 `error="insufficient_scope"` 時，記下其中的 `scope`，`last_error` 說明需要重新授權以取得額外權限，下次授權時一併要求。

## GET /api/mcp/presets

取得內建範本：`mcp_time`（時間與時區，Python 內嵌腳本）與 `mcp_filesystem`（`npx -y @modelcontextprotocol/server-filesystem@2026.8.31 <backend/mcp_filesystem_sandbox 的絕對路徑>`）。檔案系統範本釘選套件版本，只開放專屬的沙箱目錄（與含索引中繼資料的 `DATA_DIR` 完全分開），呼叫本端點時自動建立該目錄。不提供網頁擷取類範本：`stdio` 子行程的出站連線不受 `web_fetch` 的 SSRF、網域白名單與網址來源限制約束。

**回應**：`{"status": "success", "presets": [...]}`

## GET /api/mcp/servers

**查詢參數**：`is_enabled`（選填）。**回應**：`{"status": "success", "total": 2, "servers": [伺服器物件, ...]}`，依 ID 由新到舊。

## POST /api/mcp/servers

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

## GET /api/mcp/servers/{server_id}

**回應**：`{"status": "success", "server": {...}}`；找不到時回傳 `404` `找不到該 MCP 伺服器`。

## PUT /api/mcp/servers/{server_id}

只需帶入要變更的欄位（`name` 無法修改）。送出 `env_vars` 或 `headers` 時整個取代原值，值為 `••••••••` 的鍵沿用已儲存的值，沒有已儲存的值時回傳 `400`。`oauth_client` 的 `client_secret` 同樣可以保留 `••••••••`；變更 `url` 或管理員填入的 client 時清除已保存的 OAuth 權杖，送出相同的 client 則保留；`client_id` 為空時移除管理員填入的 client。更新後不會自動重新探索，請呼叫 6.7。**回應**：`{"status": "success", "message": "MCP 伺服器設定更新成功", "server": {...}}`。

## DELETE /api/mcp/servers/{server_id}

**回應**：`{"status": "success", "message": "MCP 伺服器已成功刪除"}`

## POST /api/mcp/servers/{server_id}/discover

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

## PATCH /api/mcp/servers/{server_id}/toggle

**回應**：`{"status": "success", "is_enabled": false, "message": "MCP 伺服器已停用"}`

## POST /api/mcp/servers/{server_id}/tools/{tool_name}/test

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

## POST /api/mcp/servers/{server_id}/oauth/start

依 MCP 授權規格（`2026-07-28`）為 HTTP / SSE 伺服器開始授權碼流程，不需要請求主體；`stdio` 伺服器或沒有 `url` 時回傳 `400`。授權伺服器導回的網址必須是 HTTPS 或 localhost，否則回傳 `400`。

1. 對伺服器送出不帶權杖的 `server/discover`，從 `401` 回應的 `WWW-Authenticate` 讀取 `resource_metadata` 與 `scope`；沒有 `resource_metadata` 時依序嘗試 `/.well-known/oauth-protected-resource<路徑>` 與 `/.well-known/oauth-protected-resource`。
2. 讀取授權伺服器的中繼資料（RFC 8414 的 `/.well-known/oauth-authorization-server`，再退回 OpenID Connect 的位置）；找不到受保護資源的中繼資料時，以 MCP 伺服器的來源當作授權伺服器。中繼資料的 `issuer` 必須與用來組網址的 issuer 完全相同，`code_challenge_methods_supported` 必須存在且包含 `S256`，授權、權杖與註冊端點必須是 HTTPS（loopback 除外），否則拒絕。
3. 依序使用 `oauth_client` 中管理員填入的 client；授權伺服器宣告 `client_id_metadata_document_supported` 且 AskMiao 以 HTTPS 提供時，以 Client ID Metadata Document 的網址（[`GET /api/mcp/oauth/client-metadata.json`](#get-apimcpoauthclient-metadatajson)）當作 `client_id`；再來才是動態註冊（RFC 7591，公開 client，`token_endpoint_auth_method` 為 `none`，`application_type` 在回呼網址為 localhost 時為 `native`，否則為 `web`）。動態註冊得到的 client 綁定核發它的授權伺服器（`issuer`），授權伺服器變更時重新註冊並清除已保存的權杖；管理員填入的 client 遇到授權伺服器變更時回傳 `400`，請管理員更新。
4. 產生 PKCE（S256）與一次性的 `state`，記下預期的 `issuer`，回傳授權網址，其中帶 `resource`（RFC 8707）與 `scope`：管理員填入的 scope，沒有時用上次授權要求的 scope，再沒有時用第 1 步 `WWW-Authenticate` 的 `scope`，最後才是 `scopes_supported`；連線時記下的 `insufficient_scope` 會合併進去。

**回應**：`{"status": "success", "authorization_url": "https://auth.example.com/authorize?..."}`，由管理員在瀏覽器開啟。

| 狀態碼 | 情況 |
|---|---|
| `400` | 回呼網址不是 HTTPS 或 localhost；授權伺服器既不支援 Client ID Metadata Document、也沒有註冊端點，又沒有填入 `client_id`：`授權伺服器不支援 Client ID Metadata Document 或動態註冊，請在 MCP 伺服器設定中填入 OAuth client_id`；管理員填入的 client 屬於先前的授權伺服器；中繼資料不符上述條件、網址被 SSRF 防護拒絕，或其他探索失敗（只附錯誤代碼） |
| `404` | `找不到該 MCP 伺服器` |

授權伺服器導回的 `redirect_uri` 是後端依本次請求的網址組出的 `/api/mcp/oauth/callback`；經過反向代理時，代理必須把用戶端看到的 scheme 與主機傳給後端，否則導回的位址會錯誤。OAuth 端點的請求經 SSRF 驗證、只跟隨同一來源的轉址，逾時 15 秒、回應最多 256 KiB。

## GET /api/mcp/oauth/callback

**公開**：授權伺服器在瀏覽器中導回的位址，不需要存取權杖，以 6.10 產生的一次性 `state` 對應發起授權的管理員與伺服器。`state` 10 分鐘內有效、使用一次即失效；它存在後端行程的記憶體中，後端重啟後失效，執行多個 worker 時，回呼必須送到處理 6.10 的同一個行程（例如以 sticky routing）。

**查詢參數**：`state`、`code`（或授權伺服器回傳的 `error`），以及 `iss`。後端先依 RFC 9207 比對 `iss`：授權伺服器宣告 `authorization_response_iss_parameter_supported` 時必須有 `iss`，有 `iss` 時一律與記下的 `issuer` 逐字比對，不符時回傳 `400` 的 HTML 頁面，不換取權杖、也不顯示授權伺服器的錯誤內容。通過後以 `code`、`code_verifier`、`redirect_uri` 與 `resource` 換取權杖並加密保存，寫入安全事件 `ADMIN_MCP_OAUTH_AUTHORIZED`，回傳簡短的 HTML 頁面（`200`）。`state` 無效或過期、沒有 `code`、換取失敗時回傳 `400` 的 HTML 頁面（換取失敗只顯示錯誤代碼），伺服器已刪除時回傳 `404`。之後請呼叫 6.7 重新探索。

## DELETE /api/mcp/servers/{server_id}/oauth

清除已保存的 OAuth 權杖，保留 OAuth client 設定。**回應**：`{"status": "success", "message": "已清除 OAuth 授權", "server": {...}}`

## GET /api/mcp/oauth/client-metadata.json

**公開**：AskMiao 的 OAuth Client ID Metadata Document。網址本身就是 `client_id`，授權伺服器以它取得用戶端資料：`client_id`、`client_name`（`AskMiao`）、`redirect_uris`（本次請求組出的 `/api/mcp/oauth/callback`）、`grant_types`（`authorization_code`、`refresh_token`）、`response_types`（`code`）、`token_endpoint_auth_method`（`none`）與 `application_type`。只有 AskMiao 以 HTTPS 提供、且授權伺服器宣告支援時才會用到；經過反向代理時，代理必須把用戶端看到的 scheme 與主機傳給後端，網址才會與 `client_id` 一致。