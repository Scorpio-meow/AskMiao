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

管理 Model Context Protocol 伺服器。用戶端以 MCP `2026-07-28` 為主：

- **請求的 `_meta`**：每個 JSON-RPC 請求都帶 `io.modelcontextprotocol/protocolVersion`、`io.modelcontextprotocol/clientInfo`（`AskMiao-MCP-Client` 與後端版本號）與 `io.modelcontextprotocol/clientCapabilities`（空物件，不支援 elicitation、sampling、roots）。
- **工具**：以 `server/discover` 取得伺服器支援的版本與 capabilities，再呼叫 `tools/list`（依 `nextCursor` 讀完所有分頁，最多 50 頁）與 `tools/call`。
- **resources 與 prompts**：伺服器宣告 `resources`、`prompts` 時，以同樣的分頁方式讀取 `resources/list`、`prompts/list`，並以 `resources/read`、`prompts/get` 取用。
- **舊版伺服器**：只支援 `initialize` 交握的版本（`2025-11-25`、`2025-06-18`、`2025-03-26`、`2024-11-05`）自動改用交握，見下方「協定世代判斷」。
- **`input_required`**：回應的 `resultType` 為 `input_required` 時視為呼叫失敗。

> 除了 OAuth 回呼（[`GET /api/mcp/oauth/callback`](#get-apimcpoauthcallback)）與 Client ID Metadata Document（[`GET /api/mcp/oauth/client-metadata.json`](#get-apimcpoauthclient-metadatajson)），所有端點（含查詢）都需要**管理員**權限：`stdio` 模式會在主機上執行指定的指令，伺服器設定也含環境變數與標頭等憑證（加密存放，回應中以 `••••••••` 遮蔽）。

**安全日誌**：下列操作寫入事件並記錄操作的管理員：

| 事件 | 操作 | 額外內容 |
|---|---|---|
| `ADMIN_MCP_SERVER_CREATED` | 新增伺服器 | — |
| `ADMIN_MCP_SERVER_UPDATED` | 修改、啟用或停用 | `changed`：實際變更的欄位名稱。`PUT` 沒有實際變更時不寫入事件 |
| `ADMIN_MCP_SERVER_DELETED` | 刪除伺服器 | — |
| `ADMIN_MCP_TOOLS_DISCOVERED` | 重新探索（新增伺服器時的第一次探索不另外寫入） | 是否成功、工具數量、新增、移除與修改的工具名稱、resources 與 prompts 是否改變、是否恢復需要核准 |
| `ADMIN_MCP_TOOL_TESTED` | 測試工具 | 工具與參數的名稱，參數最多列 50 個 |
| `ADMIN_MCP_OAUTH_STARTED` | 開始 OAuth 授權 | 授權伺服器的發行者 |
| `ADMIN_MCP_OAUTH_AUTHORIZED` | 完成 OAuth 授權 | — |
| `ADMIN_MCP_OAUTH_REVOKED` | 清除 OAuth 授權 | — |

除此之外，事件只記伺服器 id、名稱、傳輸方式、`is_enabled` 與 `requires_approval`，不記指令參數、網址、環境變數、標頭、工具參數與 OAuth 設定的內容。

## 伺服器物件

| 欄位 | 型態 | 說明 |
|---|---|---|
| `id` | integer | 伺服器 ID |
| `name` | string | 唯一名稱（建立時轉為小寫），用於工具名稱 `mcp_<name>_<tool>`（命名規則見 [`GET /api/chat/tools`](chat.md#get-apichattools)） |
| `display_name` / `description` | string | 顯示名稱與說明 |
| `transport_type` | string | `stdio`，或 `http` / `sse`（兩者都先使用 Streamable HTTP，見下方「協定世代判斷」） |
| `command` / `args` | string / array | `stdio` 模式的執行指令與參數 |
| `env_vars` | object | `stdio` 子行程的額外環境變數；一律視為憑證，回應中每個值都以 `••••••••` 遮蔽 |
| `url` / `headers` | string / object | HTTP 模式的伺服器位址與請求標頭；`headers` 的遮蔽規則同自訂 API 工具 |
| `is_enabled` | boolean | 是否啟用；停用後它的工具不會提供給 Agent |
| `requires_approval` | boolean | Agent 呼叫此伺服器的工具前是否需要發問的使用者在對話中核准（見 [`POST /api/chat/approvals/{approval_id}`](chat.md#post-apichatapprovalsapproval_id)）；建立時未指定為 `true`，管理員可逐台關閉；重新探索到新增或修改的內容時恢復為 `true`（見 [`POST /api/mcp/servers/{server_id}/discover`](#post-apimcpserversserver_iddiscover)） |
| `status` | string | `connected`、`disconnected` 或 `error` |
| `last_error` | string | 最近一次探索失敗的原因 |
| `discovered_tools` | array | 最近一次探索到的工具快取（伺服器回傳的完整定義，含 `title`、`inputSchema`、`outputSchema`、`annotations`）；不合規則或超過上限的工具會被略過，見 [`POST /api/mcp/servers/{server_id}/discover`](#post-apimcpserversserver_iddiscover) |
| `discovered_resources` | array | 最近一次探索到的 resources（`uri`、`name`、`description`、`mimeType`），最多 200 項；沒有 `uri` 或 `uri` 超過 2,048 字元的項目會被略過 |
| `discovered_prompts` | array | 最近一次探索到的 prompts（`name`、`description`、`arguments`），最多 200 項；名稱不符合 `[A-Za-z0-9_.-]{1,128}` 的 prompt 與參數會被略過 |
| `protocol_version` | string | 最近一次探索協商到的 MCP 協定版本（例如 `2026-07-28` 或舊版的 `2025-06-18`）；呼叫工具時直接沿用，失效時自動重新協商。修改傳輸方式、指令、參數或網址時清除 |
| `oauth_authorized` | boolean | 只出現在回應中：是否已保存 OAuth 權杖（見 [`POST /api/mcp/servers/{server_id}/oauth/start`](#post-apimcpserversserver_idoauthstart)） |
| `oauth_client` | object | 管理員填入的 OAuth client（`client_id`、`client_secret`、`scope`、`client_issuer`），`client_secret` 以 `••••••••` 遮蔽；沒有填入（或使用動態註冊）時為 `null`。`client_issuer` 是核發這組 client 的授權伺服器的發行者網址，由管理員確認後填入；是空字串時表示尚未確認，不能開始授權 |
| `timeout` | integer | 連線與呼叫逾時秒數，預設 30 |
| `created_at` / `updated_at` | string | 時間戳記 |
| `credentials_unreadable` | boolean | 只出現在回應中：`env_vars`、`headers` 或 OAuth 設定無法以目前的 `TOOL_SECRETS_KEY` 解密時為 `true`，無法解密的欄位回傳 `null`，需要重新輸入 |

**resources 與 prompts**：

- 說明截斷為 500 字元。
- 伺服器沒有宣告對應的 capability，或回報不支援讀取清單的方法（`-32601`）時為空陣列，因其他原因讀取失敗時保留上次的清單。
- Agent 以 `read_mcp_resource`、`get_mcp_prompt` 取用（見 [`GET /api/chat/tools`](chat.md#get-apichattools)），只接受清單中的 `uri` 與 prompt 名稱，其他值直接拒絕、不連線到伺服器。
- 工具說明列出各伺服器的項目，合計最多 8,000 字元（`MAX_MCP_CATALOG_CHARS`），放不下的伺服器不列出並寫入警告日誌。
- 結果與 MCP 工具結果一樣包上不可信標記，是否需要核准依伺服器的 `requires_approval`。

**憑證**：`env_vars` 與 `headers` 的加密、遮蔽與更新規則同 [自訂 API 工具](api-tools.md#工具物件)。憑證無法解密時，重新輸入之前無法連線或呼叫該伺服器的工具，探索與工具測試端點回傳 `400` `無法以目前的 TOOL_SECRETS_KEY 解密工具憑證，請重新輸入`。

**`stdio` 子行程的環境變數**：只繼承下列系統必要變數，再加上 `env_vars`。後端 `.env` 中的設定不會傳給子行程。

- **Windows**：`APPDATA`、`HOMEDRIVE`、`HOMEPATH`、`LOCALAPPDATA`、`PATH`、`PATHEXT`、`PROCESSOR_ARCHITECTURE`、`SYSTEMDRIVE`、`SYSTEMROOT`、`TEMP`、`USERNAME`、`USERPROFILE`。
- **其他平台**：`HOME`、`LOGNAME`、`PATH`、`SHELL`、`TERM`、`USER`。

**`stdio` 子行程的生命週期**：每次探索或工具呼叫都啟動一個子行程。

- **數量**：同時最多 4 個，其餘排隊，等候超過該伺服器的 `timeout` 秒即失敗。
- **關閉**：每個子行程自成一個行程群組（Windows 為新的 process group，其他平台為新的 session），關閉時連同 `npx`、`uvx` 啟動的孫行程整棵終止（Windows 以 `taskkill /T /F`，其他平台送 `SIGTERM` 再 `SIGKILL` 給整個群組）。
- **工作目錄**：在每次新建的空暫存目錄中執行，結束後刪除，以相對路徑讀不到後端目錄下的 `.env` 與 `keys/`。子行程仍以後端的系統帳號執行，能讀取該帳號可讀的檔案。
- **輸出**：stderr 持續讀出且只寫入伺服器日誌，單行 JSON-RPC 訊息最多 4 MiB。

**HTTP 模式**：

- **SSRF**：每個請求與轉址都經 SSRF 驗證並把連線固定在驗證過的 IP，指向本機或內網位址的伺服器會被拒絕；本機的 MCP 伺服器請改用 `stdio`。
- **轉址**：只跟隨同一來源（scheme、主機與埠號相同）的轉址，最多 5 次，不讀取轉址回應的本文。轉址到其他來源時中止，管理員設定的標頭與 JSON-RPC 本文不會送往其他網域。
- **上限**：每個 JSON-RPC 請求（含轉址）的總時限為該伺服器的 `timeout` 秒，單次回應最多 4 MiB。
- **錯誤訊息**：不含對端的回應本文。

**協定世代判斷**：伺服器回報的 `protocolVersion` 必須是 1 到 32 個英數字、`.` 或 `-`，否則視為不相容，不繼續連線。

- **`stdio`**：先送 `server/discover` 探測。收到 `DiscoverResult` 就用 `2026-07-28`；收到 `UnsupportedProtocolVersionError`（`-32022`）就改用對方列出、AskMiao 也支援的版本；其他錯誤或 5 秒內沒有回應時改用 `initialize` 交握。
- **Streamable HTTP**：以 POST 傳送 JSON-RPC，帶 `Accept: application/json, text/event-stream`，接受 JSON 或 SSE 回應。先送新版的 `server/discover`；收到 `400`、`404`、`405` 且本文不是新版 JSON-RPC 錯誤時改用 `initialize`。
- **新版請求的標頭**：每個請求帶 `MCP-Protocol-Version`、`Mcp-Method`。`tools/call`、`resources/read`、`prompts/get` 另帶 `Mcp-Name`（含非 ASCII、控制字元或前後空白時以 `=?base64?…?=` 編碼），工具 `inputSchema` 中標了 `x-mcp-header` 的參數另以 `Mcp-Param-{名稱}` 送出。伺服器回 `HeaderMismatch`（`-32020`）時重新讀取工具清單再試一次。
- **工作階段**：新版伺服器不使用。舊版伺服器以 `Mcp-Session-Id` 帶工作階段，收到 `404` 時重新交握一次，關閉時送 `DELETE`。
- **舊版 HTTP+SSE**：`initialize` 也收到 `400`、`404` 或 `405` 時，改以 GET（`Accept: text/event-stream`）開啟串流，等待伺服器的 `endpoint` 事件，再把 JSON-RPC POST 到該位址、從 SSE 串流讀取回應。`endpoint` 必須與 SSE 網址同一來源，否則拒絕連線；整條串流最多讀取 4 MiB。

**OAuth 權杖**：已授權的伺服器（見 [`POST /api/mcp/servers/{server_id}/oauth/start`](#post-apimcpserversserver_idoauthstart)），HTTP 請求帶 `Authorization: Bearer <存取權杖>`。

- **更新**：權杖在到期前 60 秒內，或連線時收到 `401`，以 refresh token 換新一次（帶 `resource`）。
- **需要授權**：探索收到 `401` 時，`last_error` 說明伺服器要求 OAuth 授權。
- **權限不足**：收到 `403` 且 `WWW-Authenticate` 為 `error="insufficient_scope"` 時，記下其中的 `scope`，`last_error` 說明需要重新授權以取得額外權限，下次授權時一併要求。
- **標頭上限**：`WWW-Authenticate` 超過 4,096 個字元時不讀取其中的內容。

## GET /api/mcp/presets

取得內建範本：

- **`mcp_time`**：時間與時區，Python 內嵌腳本。
- **`mcp_filesystem`**：`npx -y @modelcontextprotocol/server-filesystem@2026.8.31 <backend/mcp_filesystem_sandbox 的絕對路徑>`。釘選套件版本，只開放專屬的沙箱目錄（與含索引中繼資料的 `DATA_DIR` 完全分開），呼叫本端點時自動建立該目錄。

不提供網頁擷取類範本：`stdio` 子行程的出站連線不受 `web_fetch` 的 SSRF、網域白名單與網址來源限制約束。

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
| `oauth_client` | object | 否（HTTP 時使用） | `null`；`client_id`、`client_secret`、`scope`、`client_issuer`，授權伺服器不支援動態註冊時必須填入 `client_id`，填入 `client_id` 時也要填入 `client_issuer` 才能授權 |

**回應**：`{"status": "success", "message": "MCP 伺服器建立成功", "server": {...}}`。

- **探索失敗**：伺服器仍會建立，但 `status` 為 `error`，`last_error` 只記錄錯誤代碼（SSRF 拒絕時另註明遭 SSRF 防護拒絕），完整原因只寫入伺服器日誌。
- **探索成功**：有工具被略過、清單沒有取得、技能的免核准被關閉，或工具定義的合計超過上限時，`message` 後面會說明（文字見 [`POST /api/mcp/servers/{server_id}/discover`](#post-apimcpserversserver_iddiscover)），前端顯示在伺服器清單上方。

| 狀態碼 | 情況 |
|---|---|
| `400` | `已存在同名 MCP 伺服器: <名稱>` |
| `409` | `MCP 伺服器的設定在處理期間已被變更或刪除，這次的結果沒有儲存，請重新整理清單後再試`：伺服器已建立，但探索期間它的連線設定被變更或伺服器被刪除，探索結果沒有儲存 |

## GET /api/mcp/servers/{server_id}

**回應**：`{"status": "success", "server": {...}}`；找不到時回傳 `404` `找不到該 MCP 伺服器`。

## PUT /api/mcp/servers/{server_id}

只需帶入要變更的欄位（`name` 無法修改）。送出 `env_vars` 或 `headers` 時整個取代原值，`••••••••` 的處理同 [自訂 API 工具](api-tools.md#工具物件)。更新後不會自動重新探索，請呼叫 [`POST /api/mcp/servers/{server_id}/discover`](#post-apimcpserversserver_iddiscover)。

- **連線設定**：變更 `transport_type`、`command`、`args` 或 `url` 時，清空 `discovered_tools`、`discovered_resources`、`discovered_prompts`、`protocol_version` 與 `last_error`，`status` 改為 `disconnected`；重新探索之前，這台伺服器的工具不提供給 Agent。
- **換主機**：`url` 的協定、主機或連接埠改變時，已儲存的 `headers` 憑證不會送到新的主機。沒有送出 `headers` 時清除其中的憑證，`message` 列出清除的標頭；送出的 `headers` 含有 `••••••••` 時回傳 `400`，要重新輸入。
- **`oauth_client`**：`client_secret` 同樣可以保留 `••••••••`。沒有送出 `client_issuer` 時，`client_id` 不變則保留原值，`client_id` 改變則清空，需要重新填入。`client_id` 為空時移除管理員填入的 client；已保存的 OAuth 設定無法解密時，也用這個方式清除設定與授權。
- **OAuth 權杖**：變更 `url` 或 `oauth_client` 的任何欄位時清除已保存的權杖，進行中的授權也失效；送出相同的 client 則保留。

**回應**：`{"status": "success", "message": "MCP 伺服器設定更新成功", "server": {...}}`；有標頭被清除時，`message` 後面附上標頭名稱。

## DELETE /api/mcp/servers/{server_id}

**回應**：`{"status": "success", "message": "MCP 伺服器已成功刪除"}`。這台伺服器進行中的 OAuth 授權一併失效。

## POST /api/mcp/servers/{server_id}/discover

重新連線並探索工具、resources 與 prompts，結果寫入 `discovered_tools`、`discovered_resources`、`discovered_prompts`，協商到的協定版本寫入 `protocol_version`。

下列工具會被略過，不會出現在 `tools` 中，也不會提供給 Agent；`message` 說明略過的數量，伺服器日誌列出前 5 項的原因：

- 名稱不符合 `[A-Za-z0-9_.-]{1,128}`，或和前面的工具同名（resources 依 `uri`、prompts 依 `name`，同樣只保留第一個）。
- `inputSchema` 含工具定義以外的 `$ref`（不會下載網路上的 schema），或 HTTP 傳輸下 `x-mcp-header` 不合規則。
- 參數名稱使用文字、數字與 `_`、`.`、`$`、`@`、`:`、`/`、`[`、`]`、`-` 以外的字元，或超過 64 個字元。
- 工具定義超過 32,000 字元，或參數定義展開 `$ref` 後超過 120,000 字元。
- 超過每台伺服器 128 項，或定義合計約 105 萬字元（展開 `$ref` 後約 839 萬字元）的部分。

每一種清單最多讀取 50 頁、約 420 萬字元、300 秒；工具清單超過其中任一上限時探索失敗，resources 與 prompts 的清單則保留上次的內容。

```json
{
  "status": "success",
  "message": "成功連線並探索到 1 項 MCP 工具、0 項 resource、0 項 prompt",
  "tools_count": 1,
  "tools": [{"name": "get_current_time", "title": "查詢目前時間", "description": "查詢指定時區或城市的目前精確時間", "inputSchema": {"type": "object", "properties": {"timezone": {"type": "string"}}, "additionalProperties": false}, "annotations": {"readOnlyHint": true, "destructiveHint": false, "idempotentHint": true, "openWorldHint": false}}],
  "resources": [],
  "prompts": [],
  "init_info": {"protocolVersion": "2026-07-28", "capabilities": {"tools": {}}, "serverInfo": {"name": "mcp-time-server", "version": "1.1"}, "supportedVersions": ["2026-07-28", "2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]},
  "tool_changes": {"added": [], "removed": [], "changed": []},
  "resource_changes": {"added": [], "removed": [], "changed": []},
  "prompt_changes": {"added": [], "removed": [], "changed": []},
  "approval_reset": false,
  "server": {...}
}
```

**和上次探索的差異**：列在 `tool_changes`、`resource_changes`、`prompt_changes`。

- `added` 與 `removed` 是名稱清單（resources 為 `uri`）。
- `changed` 的每一項為 `{name, before, after}`（resources 為 `uri`），`before` 與 `after` 只含改變的欄位。
- 比較的欄位：工具的 `title`、`description`、`inputSchema`，resource 的 `name`、`description`，prompt 的 `description`、`arguments`。
- 第一次探索不列出差異；變更連線設定而清空清單後，再次探索時所有項目都列為新增。

前端在伺服器清單上方逐項列出差異。

**核准**：有任何新增或修改的項目時：

- `requires_approval` 為 `false` 的伺服器改回 `true`，`approval_reset` 為 `true`；確認變更後可用 [`PUT /api/mcp/servers/{server_id}`](#put-apimcpserversserver_id) 再關閉。
- `allowed-tools` 列出新增或修改的工具的技能會關閉免核准（見 [技能物件](skills.md#技能物件)）。

`message` 依情況加上下列說明：

| 說明 | 情況 |
|---|---|
| `；另有 N 項工具因超過上限或定義不合規則而略過` | 有工具被略過 |
| `；這次沒有取得 resource、prompt 清單，這部分維持原樣` | 讀取清單失敗，只列出失敗的種類 |
| `；與上次相比，工具新增 A 項、移除 B 項、修改 C 項` | 內容和上次不同；resource、prompt 以相同格式列出 |
| `，這台伺服器已恢復為呼叫前需要核准` | `approval_reset` 為 `true` |
| `；下列技能的免核准已關閉，確認後請重新開啟：…` | 有技能的免核准被關閉 |
| `；所有伺服器的工具定義合計超過上限，以下工具不會提供給模型：「…」N 項` | 啟用中的 MCP 工具定義合計超過 120,000 字元 |

| 狀態碼 | 情況 |
|---|---|
| `400` | 連線或探索失敗，`detail` 只含錯誤代碼（SSRF 拒絕時另外註明）；伺服器的 `status` 同時改為 `error`，`last_error` 記錄相同的內容，需要 OAuth 授權或額外的 OAuth 權限時改為說明如何授權 |
| `409` | `MCP 伺服器的設定在處理期間已被變更或刪除，這次的結果沒有儲存，請重新整理清單後再試` |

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

**呼叫失敗**：`result` 為 `{"is_success": false, "duration_seconds": ..., "error": "伺服器內部錯誤，請聯絡系統管理員並提供錯誤代碼（錯誤代碼：…）", "error_id": "…"}`；完整原因（例如子行程的 stderr、JSON-RPC 錯誤或 SSRF 拒絕原因）只寫入伺服器日誌。Agent 呼叫 MCP 工具失敗時收到相同的結果。

**交給模型的 `content`**：

- 圖片、音訊與內嵌資源的二進位資料換成 `"omitted": "二進位內容不提供給模型"`。
- `resource_link` 只保留 `uri`、`name`、`title`、`description`、`mimeType`。
- 工具回傳 `structuredContent` 時一併出現在 `result`，與它相同的 JSON 文字區塊從 `content` 略過；`outputSchema` 不做驗證。

## POST /api/mcp/servers/{server_id}/oauth/start

依 MCP 授權規格（`2026-07-28`）為 HTTP / SSE 伺服器開始授權碼流程，不需要請求主體。OAuth 端點的請求經 SSRF 驗證、只跟隨同一來源的轉址，逾時 15 秒、回應最多 256 KiB。

1. **探測伺服器**：送出不帶權杖的 `server/discover`，從 `401` 回應的 `WWW-Authenticate` 讀取 `resource_metadata` 與 `scope`；沒有 `resource_metadata` 時依序嘗試 `/.well-known/oauth-protected-resource<路徑>` 與 `/.well-known/oauth-protected-resource`。
2. **讀取授權伺服器的中繼資料**：先取 RFC 8414 的 `/.well-known/oauth-authorization-server`，再退回 OpenID Connect 的位置；找不到受保護資源的中繼資料時，以 MCP 伺服器的來源當作授權伺服器。下列條件任一不符就拒絕：
   - 受保護資源的 `resource` 和 MCP 伺服器的網址同一個來源，而且涵蓋它的路徑。
   - 中繼資料的 `issuer` 與用來組網址的 issuer 完全相同。
   - `code_challenge_methods_supported` 存在且包含 `S256`。
   - 授權、權杖與註冊端點是 HTTPS（loopback 除外）。
3. **決定 client**，依序為：
   - `oauth_client` 中管理員填入的 client：第 2 步找到的 `issuer` 必須和 `client_issuer` 完全相同，否則回傳 `400`。
   - Client ID Metadata Document：授權伺服器宣告 `client_id_metadata_document_supported` 且 AskMiao 以 HTTPS 提供時，以 [`GET /api/mcp/oauth/client-metadata.json`](#get-apimcpoauthclient-metadatajson) 的網址當作 `client_id`。
   - 動態註冊：RFC 7591，公開 client，`token_endpoint_auth_method` 為 `none`，`application_type` 在回呼網址為 localhost 時為 `native`，否則為 `web`。得到的 client 綁定核發它的授權伺服器（`issuer`），授權伺服器變更時重新註冊。
4. **產生授權網址**：產生 PKCE（S256）與一次性的 `state`，記下預期的 `issuer`。網址帶 `resource`（RFC 8707）與 `scope`，`scope` 依序取第一個有值的來源，再加上連線時因 `insufficient_scope` 記下的 scope：
   - 管理員填入的 scope。
   - 上次向同一個授權伺服器要求的 scope。
   - 第 1 步 `WWW-Authenticate` 的 `scope`。
   - `scopes_supported`。

**回應**：`{"status": "success", "issuer": "https://auth.example.com", "authorization_url": "https://auth.example.com/authorize?..."}`，由管理員在瀏覽器開啟。前端先顯示 `issuer` 與授權頁面的主機，管理員按「前往授權」後才開啟。已保存的權杖在這次授權完成之前繼續有效。

> 使用動態註冊或 Client ID Metadata Document 時沒有事先確認過的發行者，同意授權前請先確認它是你認識的授權服務。

| 狀態碼 | 情況 |
|---|---|
| `400` | `只有 HTTP / SSE 傳輸的 MCP 伺服器可以使用 OAuth 授權`：`stdio` 伺服器，或沒有 `url` |
| `400` | `MCP 伺服器的 OAuth 中繼資料屬於另一個資源，已拒絕（resource：…）` |
| `400` | `MCP 伺服器指定的授權伺服器與設定中確認過的不同，或尚未確認（發行者 …、授權端點 …、權杖端點 …）。請先確認它就是核發這組 OAuth client_id 的服務，再把發行者填入 MCP 伺服器設定的 OAuth 授權伺服器欄位`：`client_issuer` 是空的，或和找到的 `issuer` 不同 |
| `400` | `授權伺服器不支援 Client ID Metadata Document 或動態註冊，請在 MCP 伺服器設定中填入 OAuth client_id`：授權伺服器既不支援 Client ID Metadata Document、也沒有註冊端點，又沒有填入 `client_id` |
| `400` | 導回的網址不是 HTTPS 或 localhost |
| `400` | 中繼資料不符上述條件、網址被 SSRF 防護拒絕，或其他探索失敗（只附錯誤代碼） |
| `404` | `找不到該 MCP 伺服器` |
| `409` | `MCP 伺服器的設定在處理期間已被變更或刪除，這次的結果沒有儲存，請重新整理清單後再試` |

**導回的網址**：`redirect_uri` 是後端依本次請求的網址組出的 `/api/mcp/oauth/callback`。經過反向代理時，代理必須把用戶端看到的 scheme 與主機傳給後端，否則導回的位址會錯誤（使用 `deploy/` 部署時要設定 `FRONT_PROXY_IP`，見 [部署指南](../deployment.md)）。

## GET /api/mcp/oauth/callback

**公開**：授權伺服器在瀏覽器中導回的位址，不需要存取權杖。以 [`POST /api/mcp/servers/{server_id}/oauth/start`](#post-apimcpserversserver_idoauthstart) 產生的一次性 `state` 對應發起授權的管理員與伺服器：

- `state` 10 分鐘內有效、使用一次即失效。
- `state` 存在後端行程的記憶體中，後端重啟後失效；執行多個 worker 時，回呼必須送到產生 `state` 的同一個行程（例如以 sticky routing）。

**查詢參數**：`state`、`code`（或授權伺服器回傳的 `error`），以及 `iss`。

1. 依 RFC 9207 比對 `iss`：授權伺服器宣告 `authorization_response_iss_parameter_supported` 時必須有 `iss`，有 `iss` 時一律與記下的 `issuer` 逐字比對。不符時不換取權杖，也不顯示授權伺服器的錯誤內容。
2. 以 `code`、`code_verifier`、`redirect_uri` 與 `resource` 換取權杖並加密保存，回傳簡短的 HTML 頁面（`200`）。

之後請呼叫 [`POST /api/mcp/servers/{server_id}/discover`](#post-apimcpserversserver_iddiscover) 重新探索。

下列情況回傳 `400` 的 HTML 頁面，不保存權杖：

| 頁面內容 | 情況 |
|---|---|
| `授權連結無效或已過期，請回到 AskMiao 重新按「OAuth 授權」。` | `state` 無效、過期或已使用；變更伺服器的網址或 OAuth 設定、清除授權、刪除伺服器後也會失效 |
| `授權回應的發行者與預期的授權伺服器不符，已拒絕這次授權。` | `iss` 不符 |
| `授權伺服器沒有核發授權碼，請回到 AskMiao 重新授權。` | 沒有 `code`，或授權伺服器回傳 `error` |
| `發起授權的管理員權限或 MCP 伺服器的設定已變更，已拒絕這次授權。請回到 AskMiao 重新按「OAuth 授權」。` | 發起授權的帳號已刪除、停用、不再是管理員或變更過密碼，或伺服器的網址、OAuth 設定已變更 |
| `無法換取存取權杖（錯誤代碼：…）。` | 向授權伺服器換取權杖失敗 |

## DELETE /api/mcp/servers/{server_id}/oauth

清除已保存的 OAuth 權杖與連線時記下的額外 scope，保留 OAuth client 設定；進行中的授權一併失效。**回應**：`{"status": "success", "message": "已清除 OAuth 授權", "server": {...}}`

## GET /api/mcp/oauth/client-metadata.json

**公開**：AskMiao 的 OAuth Client ID Metadata Document。網址本身就是 `client_id`，只有 AskMiao 以 HTTPS 提供、且授權伺服器宣告支援時才會用到。經過反向代理時，代理必須把用戶端看到的 scheme 與主機傳給後端，網址才會與 `client_id` 一致（設定見 [`POST /api/mcp/servers/{server_id}/oauth/start`](#post-apimcpserversserver_idoauthstart)）。

授權伺服器取得的用戶端資料：

| 欄位 | 值 |
|---|---|
| `client_id` | 本文件的網址 |
| `client_name` | `AskMiao` |
| `redirect_uris` | 本次請求組出的 `/api/mcp/oauth/callback` |
| `grant_types` | `authorization_code`、`refresh_token` |
| `response_types` | `code` |
| `token_endpoint_auth_method` | `none` |
| `application_type` | 回呼網址為 localhost 時為 `native`，否則為 `web` |