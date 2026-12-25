# 自訂 API 工具 `/api/api-tools`

[繁體中文](api-tools.md) | [English](api-tools_en.md)

> 通用約定、權限層級與錯誤格式見 [API 參考](../api.md)。

## 目錄

- [工具物件](#工具物件)
- [POST /api/api-tools/parse-spec](#post-apiapi-toolsparse-spec)
- [POST /api/api-tools/import](#post-apiapi-toolsimport)
- [GET /api/api-tools](#get-apiapi-tools)
- [POST /api/api-tools](#post-apiapi-tools)
- [GET /api/api-tools/{tool_id}](#get-apiapi-toolstool_id)
- [PUT /api/api-tools/{tool_id}](#put-apiapi-toolstool_id)
- [PATCH /api/api-tools/{tool_id}/toggle](#patch-apiapi-toolstool_idtoggle)
- [DELETE /api/api-tools/{tool_id}](#delete-apiapi-toolstool_id)
- [POST /api/api-tools/{tool_id}/test](#post-apiapi-toolstool_idtest)
- [Arazzo 工作流程工具](#arazzo-工作流程工具)

把外部 HTTP API 註冊成 Agent 可呼叫的工具。啟用中的工具會在每次組裝工具定義時載入，變更後不需重啟。

> 所有端點（含查詢）都需要**管理員**權限：工具由所有使用者的 Agent 共用，並以設定中的憑證呼叫外部 API。憑證加密存放，回應中以 `••••••••` 遮蔽。詳見 [ADR-0004](../adr/0004-tool-admin-permissions-and-subprocess-isolation.md)。

**安全日誌**：下列操作寫入事件並記錄操作的管理員：

| 事件 | 操作 | 額外內容 |
|---|---|---|
| `ADMIN_API_TOOL_CREATED` | 新增 | — |
| `ADMIN_API_TOOL_UPDATED` | 修改、啟用或停用 | `changed`：實際變更的欄位名稱。`PUT` 沒有實際變更時不寫入事件 |
| `ADMIN_API_TOOL_DELETED` | 刪除 | — |
| `ADMIN_API_TOOLS_IMPORTED` | 匯入 | 新增與更新的數量、工具名稱；有清除憑證時另有 `credentials_cleared` |
| `ADMIN_API_TOOL_TESTED` | 測試 | 參數的名稱，最多 50 個，不記參數內容 |

除此之外，事件只記工具 id、名稱、HTTP 方法、`is_enabled` 與 `requires_approval`，不記網址、標頭與驗證設定。

**技能的免核准**：新增（含匯入）或刪除工具，或變更（含重新匯入）既有工具的方法、網址或工作流程時，`allowed-tools` 列出這個工具的技能會關閉免核准（見 [技能物件](skills.md#技能物件)）。回應的 `message` 結尾列出這些技能：`下列技能的免核准已關閉，確認後請重新開啟：…`。

## 工具物件

| 欄位 | 型態 | 說明 |
|---|---|---|
| `id` | integer | 工具 ID |
| `name` | string | 供模型呼叫的唯一名稱（英數與底線，最長 64 字元）；不能使用保留的名稱，見下方「工具名稱」 |
| `display_name` | string | 顯示名稱 |
| `description` | string | 用途描述，會影響模型是否呼叫 |
| `category` | string | 分類，預設 `custom_api` |
| `method` | string | HTTP 方法，可為任何 HTTP token（例如 OpenAPI 3.2 的 `QUERY` 或 `additionalOperations` 的 `PURGE`）；Arazzo 工作流程工具為 `WORKFLOW` |
| `url` | string | 完整請求網址，路徑參數以 `{名稱}` 表示 |
| `base_url` / `path` | string | 基底位址與路徑；`url` 為空時以兩者組合 |
| `headers` | object | 固定的請求標頭。回應中每個標頭的值都以 `••••••••` 遮蔽，`Accept`、`Accept-Encoding`、`Accept-Language`、`Cache-Control`、`Content-Type`、`User-Agent` 除外 |
| `auth_type` | string | `none`、`bearer`、`api_key`、`basic`、`oauth2_client_credentials`；其他值回傳 `422` |
| `auth_config` | object | 認證設定，見下表；`token`、`key_value`、`password`、`client_secret` 在回應中以 `••••••••` 遮蔽 |
| `body_content_type` | string | 請求主體的媒體型別，例如 `application/json`（預設）、`application/merge-patch+json`、`application/x-www-form-urlencoded`、`multipart/form-data`、`application/xml`、`text/plain`；不是 `type/subtype` 格式時回傳 `422` |
| `parameters_schema` | object | 參數的 JSON Schema，直接作為模型看到的 `parameters`；呼叫時只接受其中 `properties` 宣告的參數 |
| `request_body_schema` | object | 請求主體結構；有 `properties` 時也用來檢查 `request_body` 的欄位 |
| `param_locations` | object | 每個參數的位置：`path`、`query`、`querystring`、`header`、`cookie`、`body` |
| `param_styles` | object | 每個參數的序列化方式，匯入時依規格產生，內容見下方「`param_styles`」。沒有設定時依位置採 OpenAPI 預設值 |
| `workflow_definition` | object | 只出現在 Arazzo 工作流程工具：匯入時解析好的工作流程、步驟與對應的操作，見 [Arazzo 工作流程工具](#arazzo-工作流程工具) |
| `response_mapping` | string | 保留欄位，目前未使用 |
| `is_enabled` | boolean | 是否啟用 |
| `requires_approval` | boolean | Agent 呼叫前是否需要發問的使用者在對話中核准（見 [`POST /api/chat/approvals/{approval_id}`](chat.md#post-apichatapprovalsapproval_id)）。建立或匯入時未指定則依方法決定：`GET`、`HEAD`、`OPTIONS` 為 `false`，其他方法為 `true`；Arazzo 工作流程依步驟決定，見 [Arazzo 工作流程工具](#arazzo-工作流程工具) |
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

**`param_styles`**：以參數名為鍵，每個參數有下列欄位：

- `name`：實際送出的名稱；參數為了避開同名衝突而改名時，和參數名不同。
- `in`、`style`、`explode`、`allow_reserved`：參數的位置與 OpenAPI 的序列化設定。
- `content_type`：參數或本文欄位以這個媒體型別序列化。
- `whole`：這個 `request_body` 整個取代請求主體。

另有 `$body` 鍵：`xml_root` 是 XML 根元素名稱；請求主體的 schema 允許其他欄位時有 `additional_properties: true`。

**工具名稱**：`mcp_` 開頭的名稱與下列內建工具的名稱保留，自訂 API 工具不能使用：`search_knowledge_base`、`filter_and_count_records`、`web_search`、`web_fetch`、`activate_skill`、`read_skill_resource`、`run_skill_script`、`list_conversation_files`、`read_conversation_file`、`create_conversation_file`、`edit_conversation_file`、`delete_conversation_file`、`read_mcp_resource`、`get_mcp_prompt`、`update_plan`、`ask_user`、`delegate_research`。

- 解析規格與手動建立時，保留的名稱自動加上 `api_` 前綴。
- 直接匯入保留的名稱時回傳 `400`（見 [`POST /api/api-tools/import`](#post-apiapi-toolsimport)）。
- 資料庫中已有使用保留名稱的工具時，不提供給模型，請重新匯入或重新建立。

**OAuth2 client credentials**：呼叫前以 `grant_type=client_credentials`（與 `scope`）向 `token_url` POST 表單取得存取權杖，以 `Authorization: Bearer` 送出。

- **快取**：權杖快取在後端行程中，到 `expires_in` 前 30 秒為止（沒有 `expires_in` 時以 300 秒計）。API 回傳 `401` 時捨棄快取、重新取得權杖並重試一次。
- **權杖端點**：經 SSRF 驗證，只跟隨同一來源的轉址，逾時 15 秒、回應最多 256 KiB。
- **取不到權杖**：不呼叫 API，`status_code` 為 `502`，`error` 只附錯誤代碼。
- **遮蔽**：存取權杖與 `client_secret` 出現在結果中時換成 `[已遮蔽]`。

**憑證的加密與遮蔽**：`headers` 與 `auth_config` 以 `TOOL_SECRETS_KEY`（Fernet）加密後才寫入資料庫，後端啟動時也會加密舊版的明文資料。金鑰與加密範圍見 [設定參考：工具憑證加密](../configuration.md#工具憑證加密)。

- **讀取**：回應以 `••••••••` 取代秘密值（空值不遮蔽），憑證寫入後無法再從 API 讀出。
- **更新**：送出的 `headers` 或 `auth_config` 整個取代原值，其中值仍為 `••••••••` 的鍵沿用已儲存的值。該鍵沒有已儲存的值（包括已儲存的憑證無法解密）時回傳 `400` `欄位 <名稱> 沒有已儲存的值，請輸入實際內容`。
- **位址改變**：已儲存的憑證只用在原本的位址。工具網址的來源（scheme、主機或埠號）或 OAuth2 的 `token_url` 改變時必須重新輸入，見 [更新工具](#put-apiapi-toolstool_id)。
- **更換 `TOOL_SECRETS_KEY`**：已儲存的憑證都無法解密（`credentials_unreadable` 為 `true`），重新輸入之前該工具無法執行。Agent 呼叫時回傳附錯誤代碼的錯誤，[測試端點](#post-apiapi-toolstool_idtest) 回傳 `400` `無法以目前的 TOOL_SECRETS_KEY 解密工具憑證，請重新輸入`。

**參數組裝規則**：每個參數依 `param_styles`（沒有時依 `param_locations`）放到對應位置，並依 OpenAPI 的 `style`／`explode` 序列化：

| 位置 | 預設 style | 支援的 style 與結果（以 `color` 為例） |
|---|---|---|
| `path` | `simple` | `simple`：`blue,black`、物件 `R,100,G,200`（`explode` 時 `R=100,G=200`）；`label`：`.blue`；`matrix`：`;color=blue`。每個值都百分比編碼（`/`、`?`、`#`、`%` 都會被編碼）；會拒絕的值見下方「路徑參數」 |
| `query` | `form`，`explode: true` | `form`：陣列 `color=blue&color=black`（不展開時 `color=blue,black`）、物件 `R=100&G=200`；`spaceDelimited`（`%20`）、`pipeDelimited`（`%7C`）、`deepObject`（`color[R]=100`）；`allow_reserved` 時保留 `:/?@!$'()*,;[]` 不編碼 |
| `querystring` | —（OpenAPI 3.2） | 參數值是整段查詢字串：`application/x-www-form-urlencoded` 時物件逐欄展開，其他媒體型別整段編碼；不能與工具網址中的固定查詢參數並用 |
| `header` | `simple` | 陣列 `a,b`、物件 `k,v`（`explode` 時 `k=v`）；`Authorization`、`Content-Type`、`Accept`、`Cookie`、`Host`、`Content-Length` 與管理員設定的標頭不能由參數設定，否則回傳 `400` |
| `cookie` | `form`，`explode: true` | 與管理員設定的 `Cookie` 標頭、`key_in: cookie` 的 API Key 合併成一個 `Cookie` 標頭（`name=value; …`）；3.2 的 `style: cookie` 不做百分比編碼，值不可含 `;`、`,`、`"`、`\` 與控制字元。名稱必須是有效的 Cookie 名稱，而且不能和管理員設定的 Cookie 或 API Key 的 Cookie 同名 |
| `body` | — | 依 `body_content_type` 編碼 |

- **路徑參數**：空的值，或只有 `/`、`\` 與空白的值一律拒絕（`路徑參數 … 不可為空`）；以 `/` 或 `\` 分段後有 `.` 或 `..` 的值也拒絕（`路徑參數 … 不可含 . 或 .. 路徑段`）。寫在工具網址 `?` 之後的佔位符只做百分比編碼，不套用這兩項檢查。
- **路徑參數與主機**：代入路徑參數後的網址必須與工具設定的網址同一個 scheme、主機與埠號，否則不送出請求。
- **Swagger 2.0 的 `collectionFormat`**：對應為 `csv`→`form` 不展開、`ssv`→`spaceDelimited`、`pipes`→`pipeDelimited`、`tsv`→以 tab 分隔、`multi`→`form` 展開。
- **以 `content` 描述的參數**：`content_type` 為 JSON 家族時先轉成精簡 JSON 再編碼。
- **布林值與 `null`**：布林值一律送 `true` / `false`，`null` 的查詢參數不送出。
- **未指定位置的參數**：`POST`、`PUT`、`PATCH` 放進主體，其他方法放進查詢字串。

**請求主體**：`GET`、`HEAD`、`OPTIONS`、`TRACE` 不送主體，其他方法（含 `QUERY` 與自訂方法）有主體時才送出。編碼依 `body_content_type`：

| `body_content_type` | 編碼 |
|---|---|
| JSON 家族（`application/json`、`*/*+json` 等） | 精簡 JSON，保留宣告的媒體型別 |
| `application/x-www-form-urlencoded` | 依 OpenAPI Encoding 預設值（`form`、`explode: true`）展開陣列與物件；欄位的 `content_type` 為 JSON 時改送該欄位的 JSON 字串 |
| `multipart/form-data` | 陣列送成同名的多個部分，物件送成 `application/json` 部分 |
| `application/xml` 等 XML 媒體型別 | 物件轉成以 `xml_root` 為根的 XML，字串原樣送出 |
| `text/*` 與其他媒體型別 | 文字內容 |

`request_body` 標為 `whole`（或位置為 `body` 且沒有 `param_styles`）時，模型傳入的 `request_body` 不論是物件、陣列、字串或數字都整個取代主體。

**只接受宣告的參數**：Agent 或 [測試端點](#post-apiapi-toolstool_idtest) 傳入的每個參數都必須列在 `parameters_schema.properties` 中，否則不送出請求，`status_code` 為 `400`（`工具參數無效：未宣告的參數 …`）。

- 沒有宣告任何參數的工具不接受任何參數。
- `request_body` 同樣必須宣告。`request_body_schema` 有 `properties` 且 `additionalProperties` 不是 `true` 時，`request_body` 物件中的欄位也必須列在其中，未宣告的欄位以 `request_body.<欄位>` 列出。

**物件的欄位**：物件值展開成路徑、查詢字串、Cookie 或表單欄位時也依宣告檢查：

- 欄位必須列在該參數的 schema 中（包含 `allOf`、`anyOf`、`oneOf`、`then`、`else`、`dependentSchemas` 裡的欄位），除非 schema 允許其他欄位（`additionalProperties`、`patternProperties`）或沒有列出任何欄位（`工具參數無效：參數 … 有未宣告的欄位 …`）。
- 欄位會展開成獨立名稱時，宣告為非物件的參數不接受物件（`工具參數無效：參數 … 不接受物件`）。
- `deepObject` 與 `explode: false` 只檢查欄位名稱，標頭與以媒體型別序列化的參數不檢查。
- 以表單（`application/x-www-form-urlencoded`、`multipart/form-data`）送出的整個 `request_body` 與表單格式的整段查詢字串，最外層也只檢查欄位名稱。

**固定的查詢參數**：工具網址中的查詢參數由管理員固定，呼叫端不可覆寫。

- 放進查詢字串的參數，宣告或展開後的名稱和固定查詢參數或查詢字串型 API Key 相同時不送出請求，`status_code` 為 `400`（`工具參數無效：不可覆寫工具網址中固定的查詢參數 …`）。
- 這些值可能是寫在網址裡的金鑰，因此結果的 `url` 中，固定查詢參數與查詢字串型 API Key 的值一律換成 `[已遮蔽]`；部分失敗情況只回傳不含查詢字串的網址。

## POST /api/api-tools/parse-spec

解析 API 描述文件（JSON / YAML 全文或文件網址）。支援的格式：

| 格式 | 版本 | 匯入結果 |
|---|---|---|
| Swagger / OpenAPI | 2.0 | 每個操作一個工具 |
| OpenAPI | 3.0.0～3.0.4、3.1.0～3.1.2、3.2.0～3.2.1 | 每個操作一個工具（含 3.0 起的 `trace` 與 3.2 的 `query`、`additionalOperations`） |
| Overlay | 1.0、1.1、1.2 | 匯入前先套用到規格（見下方 `overlays`） |
| Arazzo | 1.0、1.1 | 每個工作流程一個工具，見 [Arazzo 工作流程工具](#arazzo-工作流程工具) |

Swagger 1.x、未標示版本、OpenAPI 3.3 以上或 4.x 的文件回傳 `400` 並說明支援的版本。

| 欄位 | 型態 | 必填 | 說明 |
|---|---|---|---|
| `spec_content_or_url` | string | 是 | 文件全文，或以 `http://`、`https://` 開頭的網址。內容是有 `extends` 的 Overlay 時，先取得 `extends` 指向的規格再套用 |
| `default_base_url` | string | 否 | 取代規格中所有的伺服器位址，包括路徑與操作層級的 `servers` |
| `overlays` | array | 否 | Overlay 文件全文或網址（最多 10 份），依序套用到規格後再解析；內容不是 Overlay 時回傳 `400` |

**取得與參照**：

- 文件網址與外部參照文件都先經 SSRF 驗證，每一跳都把連線固定在驗證過的 IP。每份上限 10 MB、合計 30 MB、逾時 15 秒、最多 5 次轉址。
- 以網址匯入時，外部 `$ref`（例如 `schemas/pet.yaml#/Pet`、路徑項目的 `$ref`）依文件位置（3.2 為 `$self`）解析並下載，最多 20 份。貼上全文時無法解析相對參照，列在 `warnings`。
- 3.1 起的 JSON Schema `$id`、`$anchor` 與 `$defs` 內部參照都會解析。
- 網址、`$id`、`$self` 與 `$ref` 最多 2,048 個字元。

**YAML**：不可使用 `%TAG` 宣告與別名（`*alias`），否則回傳 `400`；使用別名的規格請先展開再匯入。`1:30` 這類值讀成文字，`<<` 是一般的鍵、不合併內容，日期讀成 ISO 8601 文字。

**解析上限**：超過時回傳 `400` 並說明原因。

- 規格在獨立的行程中解析，每一步最多 120 秒、1 GiB 記憶體，結果最多 128 MiB。
- 一份規格最多 5,000 個 API，展開參照後的內容合計最多約 1.34 億字元。

**伺服器位址**：

- 有 `default_base_url` 時使用它，否則依序取操作層級、路徑層級、頂層的 `servers` 第一個項目（以變數的 `default` 代入）。
- 相對位址依 `$self` 或文件網址補成完整網址，仍是相對位址時列在 `warnings`。
- Swagger 2.0 沒有 `host` 時取文件網址的主機；`schemes` 有 `https` 時優先使用，沒有 `schemes` 時取文件網址的 scheme。
- 端點的 `base_url` 是它實際使用的位址，來源和整份規格的 `base_url` 不同時，該端點的 `warnings` 會說明（`這個 API 會呼叫 …，和整份規格的位址 … 不同`）。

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

**名稱**：取自 `operationId`（轉為小寫並把非英數字元換成底線）；沒有 `operationId` 時由方法與路徑組成，例如 `get_pets_petid`。同一份規格中重複的名稱依序加上 `_2`、`_3`。保留的名稱加上 `api_` 前綴（見 [工具物件](#工具物件)），超過 64 個字元時截短。

**參數**：

- 路徑層級與操作層級的參數以「名稱＋位置」合併，操作層級覆寫路徑層級（包括 `required`）。
- 不同位置的同名參數各自保留，後出現的改名為 `<名稱>_<位置>`，`param_styles` 的 `name` 記錄實際送出的名稱。
- 名為 `Accept`、`Content-Type`、`Authorization` 的標頭參數依規格忽略。
- 以 `content` 描述的參數取第一個媒體型別的 schema，並記錄 `content_type`。
- 已棄用的參數與端點在說明中標示「已棄用」。
- 參數名稱只能用文字、數字與 `_`、`.`、`$`、`@`、`:`、`/`、`[`、`]`、`-`，最多 64 個字元。不符合的參數改以位置命名（`path`、`query`、`header`、`cookie`、`body`，重複時再加上後綴），說明中附上 `原始名稱：…`，呼叫時仍以原本的名稱送出。
- 物件中名稱不符合的欄位略過，列在該端點的 `warnings`（`有 N 個欄位的名稱含空白、標點或過長，已略過：…`）。

**請求主體**：

- **媒體型別**：依序挑選 JSON 家族（含 `*/*`、`application/*`）、`application/x-www-form-urlencoded`、`multipart/form-data`、`text/*`、XML、其他媒體型別，`body_content_type` 保留實際的媒體型別（例如 `application/merge-patch+json`）。
- **有 `properties` 的物件**：每個欄位成為位置為 `body` 的參數（與其他參數同名時改名為 `<欄位>_body`），Encoding Object 的 `contentType`、`style`、`explode` 記錄在 `param_styles`。
- **其他型別**：成為一個 `request_body` 參數。
- **OpenAPI 3.2**：`components.mediaTypes` 參照與串流媒體型別的 `itemSchema` 都會解析。
- **Swagger 2.0**：`in: body` 依 `consumes` 決定媒體型別；`in: formData` 有 `type: file` 時用 `multipart/form-data`，否則依 `consumes`。

**Schema 正規化**：轉成各家模型都接受的參數 schema：

| 規格中的內容 | 轉換結果 |
|---|---|
| `allOf` | 合併欄位與必填；任一部分的 `additionalProperties` 為 `false` 就為 `false` |
| `oneOf`／`anyOf` | 先去掉 `null` 選項，只剩一個選項時直接採用；物件選項的合併見下方 |
| `patternProperties`、`then`、`else`、`dependentSchemas` | 其中宣告的欄位不列出，改將 `additionalProperties` 設為 `true`；後三者在 schema 已寫明 `additionalProperties: false` 時維持 `false` |
| `type` 陣列 | 取第一個非 `null` 型別 |
| `const` | 單一值的 `enum` |
| `prefixItems` | 依元素型別轉為 `items` |
| `format`、數值與長度限制、`default`、`enum`、`additionalProperties` | 保留 |
| `readOnly` 欄位 | 從請求中排除 |
| `$ref` 相鄰的關鍵字 | 3.1 起一併合併；3.0 與 2.0 只沿用 `description` |
| 同一條參照路徑上的循環參照、超過 200 個參照（`MAX_OPENAPI_SCHEMA_REFS`）或超過 32 層的結構 | 改以只含說明的物件取代 |

`oneOf`／`anyOf` 的選項都是物件，或第一個選項是物件而且有兩個以上的物件選項時，合併所有物件選項的欄位：

- 只有每個物件選項都必填的欄位才必填，說明中列出選項。
- 有 `discriminator` 時該欄位改為列舉並設為必填。
- 任一物件選項允許其他欄位，或參照超過上限而沒有展開時，合併後的 `additionalProperties` 為 `true`。

**認證**：取自端點的 `security`（沒有時用頂層的 `security`）與 `securitySchemes`（2.0 為 `securityDefinitions`），只填入設定欄位，憑證留空。有多個可選的需求時，優先採用不需人工處理的方案；沒有其他可用方案時才採用 `{}`（可不驗證）。

| 規格中的認證 | `auth_type` | 說明 |
|---|---|---|
| `apiKey`（`in` 為 `header`、`query` 或 `cookie`） | `api_key` | `key_name`、`key_in` |
| `http` 的 `basic`、2.0 的 `basic` | `basic` | — |
| `http` 的 `bearer` | `bearer` | — |
| `oauth2` 的 `clientCredentials` flow、2.0 的 `application` flow | `oauth2_client_credentials` | `token_url`、`scope`（需求列出的 scopes）、`client_auth` 為 `basic` |
| `oauth2` 的 `authorizationCode`、`implicit`、`password`、`deviceAuthorization`（2.0 的 `accessCode`）、`openIdConnect` | `bearer` | 需要使用者授權，AskMiao 不代為執行；`warnings` 提醒自行取得存取權杖後填入 |
| 同一需求同時要求多個方案 | 第一個方案 | 其他 API Key 標頭或 Cookie 放進 `headers`（值留空，匯入後填入）；其他類型無法同時套用，列在 `warnings` |
| `mutualTLS`、其他 `http` scheme（例如 `digest`） | `none` | 不支援，列在 `warnings` |

`warnings`（文件層級與每個端點）列出無法完整匯入的部分，例如無法解析的參照、相對的伺服器位址、只能以文字送出的二進位主體、`webhooks` 與上述認證。每個清單最多列出 100 則，其餘只列出數量。

| 狀態碼 | 情況 |
|---|---|
| `400` | `OpenAPI 規格解析失敗: …`：文件格式不合法（含使用 YAML 別名，或 JSON 無法表示的數值，例如 `NaN`）、不支援的版本、超過解析上限、Overlay 動作無效或網址無法取得（訊息可直接顯示給使用者）；網址被 SSRF 防護拒絕時只說明遭拒並附錯誤代碼，完整原因只寫入伺服器日誌 |
| `500` | 其他未預期例外，只回傳錯誤代碼 |

**Overlay**：依序執行 `actions`，`target` 為 RFC 9535 JSONPath（含篩選式與 `length`、`count`、`match`、`search`、`value` 函式）。

- `update`：合併到物件（同名欄位遞迴合併、陣列串接、純量取代）、附加到陣列或取代純量。
- `remove: true`：刪除選到的節點，優先於 `update`。
- `copy`（1.1 起）：把唯一選到的來源節點合併到目標。
- `components.actions` 可以 `$ref` 重用。
- 選不到節點時視為成功；型別不符、選到的節點型別不一致或移除整份文件時回傳 `400`。
- 上限：每份 Overlay 最多 500 個 `actions`；所有 Overlay 加入的內容合計最多約 3,146 萬字元；JSONPath 的長度（2,000 個字元）、選取的節點數與運算量也有上限。超過時回傳 `400`（例如 `Overlay 加入的內容超過上限`、`Overlay 的 JSONPath 運算量超過上限`）。

## POST /api/api-tools/import

批次匯入解析後勾選的端點。同名工具會更新網址、參數與主體設定，啟用狀態維持不變（停用的工具不會重新啟用）。

| 欄位 | 型態 | 必填 | 說明 |
|---|---|---|---|
| `tools` | array | 是 | 端點清單，欄位同解析結果：`name`、`display_name`、`description`、`method`、`path`、`full_url`（必填），以及選填的 `base_url`、`headers`、`auth_type`、`auth_config`、`body_content_type`、`parameters_schema`、`request_body_schema`、`param_locations`、`param_styles`、`workflow_definition`、`requires_approval`（只用於工作流程）、`spec_version` |
| `global_base_url` | string | 否 | 端點沒有 `base_url` 時使用；共用的標頭與認證只套用到來源和它相同的端點，見下方說明 |
| `global_headers` | object | 否 | 共用標頭，端點的同名標頭優先 |
| `global_auth_type` | string | 否 | 端點的 `auth_type` 為空或 `none` 時使用 |
| `global_auth_config` | object | 否 | 端點的 `auth_type` 為空或 `none` 時整個使用；端點的 `auth_type` 與 `global_auth_type` 相同時，其中非空的值覆蓋端點的 `auth_config` |

**共用的標頭與認證**：`global_headers`、`global_auth_type` 與 `global_auth_config` 只套用到網址的來源（scheme、主機與埠號）和 `global_base_url` 相同的工具。端點自己的 `headers` 與 `auth_config` 一律套用，端點宣告的認證優先。

- 沒有 `global_base_url` 時，只有這次匯入的工具都屬於同一個來源才套用。
- `global_auth_config` 沒有 `token_url`、沿用規格中的 `token_url` 時，它也必須屬於同一個來源。

**前端匯入對話框的 Bearer Token**：只填進沒有宣告認證或宣告 Bearer、而且主機已勾選的端點，存成各工具自己的 `auth_config`。預設只勾選整份規格的伺服器；工作流程要所有會連到的主機都勾選。其他認證方式的憑證請在匯入後 [更新工具](#put-apiapi-toolstool_id) 填入。

新匯入的工具依方法決定 `requires_approval`，Arazzo 工作流程依解析結果的 `requires_approval`（見 [工具物件](#工具物件)）。覆寫既有工具時：

- **`requires_approval`**：原本需要核准的維持需要核准；原本不需要、但這次的方法或工作流程需要時改為需要核准。
- **網址的來源沒有改變，`headers`**：保留已儲存的標頭，只以這次匯入帶有值的標頭新增或覆寫。
- **網址的來源沒有改變，`auth_config`**：這次帶了金鑰等憑證、工具原本沒有設定認證，或認證方式相同而工具還沒有儲存憑證時，採用這次的設定；否則整組保留原本的認證。認證方式相同時只覆寫帶有值的欄位，空白的金鑰不會蓋掉已儲存的憑證。
- **網址的來源改變**：已儲存的標頭與認證不會送到新的位址，整組換成這次匯入的內容，需要的憑證請重新輸入。

```json
{
  "status": "success",
  "message": "成功匯入 4 個新工具，更新 1 個既有工具。",
  "imported": 4,
  "updated": 1,
  "credentials_cleared": [],
  "credentials_not_applied": [],
  "credentials_kept": []
}
```

| 欄位 | 說明 |
|---|---|
| `credentials_cleared` | 網址的來源改變、原本儲存的憑證已清除的工具名稱，需要重新輸入 |
| `credentials_not_applied` | 來源或 `token_url` 不同，沒有套用共用標頭與認證的工具名稱 |
| `credentials_kept` | 保留原本的認證設定，和這次匯入的不同的工具名稱 |

清單不是空的時，`message` 後面也列出這些工具；前端把它們顯示在工具清單上方，直到關閉為止。

| 狀態碼 | 情況 |
|---|---|
| `400` | `工具名稱保留給內建工具或 MCP 工具（mcp_ 開頭），請改用其他名稱：…`：有工具使用保留的名稱，整批都不匯入 |
| `400` | `工具名稱最多 64 個字元：…`，整批都不匯入 |
| `422` | `auth_type` 或 `body_content_type` 不在允許的值中 |

## GET /api/api-tools

| 查詢參數 | 說明 |
|---|---|
| `category` | 依分類篩選 |
| `is_enabled` | 依啟用狀態篩選 |
| `search` | 模糊比對 `name`、`display_name`、`description` 與 `url` |

**回應**：`{"status": "success", "total": 5, "tools": [工具物件, ...]}`，依 ID 由新到舊。

## POST /api/api-tools

手動建立工具。必填 `name`、`display_name`、`description`、`url`，其餘欄位同[工具物件](#工具物件)。`name` 會正規化為英數與底線組成的名稱，保留的名稱加上 `api_` 前綴。

**回應**：`{"status": "success", "message": "自訂 API 工具建立成功", "tool": {...}}`

| 狀態碼 | 情況 |
|---|---|
| `400` | `已存在同名工具: <名稱>` |
| `400` | `工具名稱最多 64 個字元`：`name` 超過 64 個字元 |

## GET /api/api-tools/{tool_id}

**回應**：`{"status": "success", "tool": {...}}`；找不到時回傳 `404` `找不到該自訂 API 工具`。

## PUT /api/api-tools/{tool_id}

只需帶入要變更的欄位（`name` 無法修改）。

- 把 `method` 改成 `GET`、`HEAD`、`OPTIONS` 以外的方法而未同時指定 `requires_approval` 時，`requires_approval` 自動改為 `true`。
- 送出的 `headers` 或 `auth_config` 整個取代原值，`••••••••` 的處理見 [工具物件](#工具物件)。

工具網址的來源（scheme、主機或埠號）改變時，已儲存的憑證不會送到新的位址：

- 送出的 `headers` 或 `auth_config` 含有 `••••••••` 時回傳 `400` `工具的主機或 token URL 已變更，既有憑證不會送到新的位址，請重新輸入憑證`，工具不變更。`auth_config` 的 `token_url` 改變時也一樣。
- 沒有送出的 `headers` 與 `auth_config` 會清除其中的憑證，其餘設定保留；`message` 加上 `；主機已變更，原本的憑證已清除，請重新輸入`，`credentials_cleared` 列出這個工具的名稱。

**回應**：`{"status": "success", "message": "自訂 API 工具更新成功", "credentials_cleared": [], "tool": {...}}`。

## PATCH /api/api-tools/{tool_id}/toggle

**回應**：`{"status": "success", "is_enabled": false, "message": "工具已停用"}`

## DELETE /api/api-tools/{tool_id}

**回應**：`{"status": "success", "message": "自訂 API 工具已成功刪除"}`

## POST /api/api-tools/{tool_id}/test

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

- **`data`**：回應為 JSON 時是解析後的物件，否則是前 4000 字的文字。無法辨識的文字編碼以 UTF-8 讀取。
- **遮蔽**：本次請求注入的憑證（標頭值、Bearer 權杖、API Key、Basic 認證）出現在 `data` 或 `url` 中時換成 `[已遮蔽]`；`url` 中固定查詢參數的遮蔽見 [工具物件](#工具物件)。
- **壓縮**：請求的 `Accept-Encoding` 一律為 `gzip, deflate`（工具的標頭設為 `identity` 時照送）；上游以其他方式壓縮回應時視為失敗。
- **SSRF**：第一個請求與每次轉址都重新驗證，並把連線固定在驗證過的 IP。
- **轉址**：最多跟隨 5 次，不讀取轉址回應的本文。`GET`、`HEAD`、`OPTIONS` 轉址到其他來源（scheme、主機或埠號不同）時，不轉送管理員設定的標頭與認證標頭；其他方法只跟隨同一來源的轉址，請求主體不會送往其他網域。
- **代理**：自訂 API 工具、MCP HTTP 傳輸與 `web_fetch` 的直接抓取不使用 `HTTP_PROXY`、`HTTPS_PROXY` 環境變數，一律直接連線。
- **核准**：本端點不需要核准。Agent 呼叫工具時執行邏輯相同，但 `requires_approval` 為 `true` 時先經使用者核准。

後端自行中止時，`result` 附 `error` 說明原因，`is_success` 為 `false`：

| `status_code` | 情況 |
|---|---|
| `400` | 參數或物件欄位未宣告、路徑參數或 Cookie 無效、代入後的主機不符，或覆寫工具網址中固定的查詢參數；請求不送出（見 [工具物件](#工具物件)） |
| `400` | `上游轉址未跟隨：…`：轉址超過 5 次，或 `GET`、`HEAD`、`OPTIONS` 以外的方法轉址到其他來源 |
| `403` | SSRF 防護拒絕；`error` 只說明遭拒並附錯誤代碼，另附 `error_id`，完整原因只寫入伺服器日誌 |
| `500` | 其他失敗；只回傳 `error`（含錯誤代碼）與 `error_id` |
| `502` | 上游回應本文（解壓縮後）超過 1 MiB，中止讀取；或無法取得 OAuth2 存取權杖 |
| `504` | `上游在 <timeout> 秒內沒有完成回應`：整個呼叫（含轉址與逐段讀取回應）超過工具的 `timeout` 秒 |

Arazzo 工作流程工具的 `result` 改為 `{"status_code": 200 或 502, "is_success", "duration_seconds", "workflow", "outputs", "steps": [{"workflow", "step", "status_code", "success", "url", "error", "note"}], "error"}`，見 [Arazzo 工作流程工具](#arazzo-工作流程工具)。

- `note` 只在該步驟沒有送出憑證時出現。
- 傳入未宣告的參數或不符合宣告的物件時不執行任何步驟，`result` 只有 `status_code`（`400`）、`is_success`、`duration_seconds` 與 `error`。

## Arazzo 工作流程工具

匯入 Arazzo 1.0／1.1 文件時，每個工作流程成為一個工具（名稱為 `workflow_<workflowId>`），參數是工作流程的 `inputs`（JSON Schema 2020-12）。

- **來源**：`sourceDescriptions` 中 `type: openapi` 的來源以 [`POST /api/api-tools/parse-spec`](#post-apiapi-toolsparse-spec) 的規則下載並解析（相對位址依 Arazzo 文件網址解析）。
- **不支援**：`asyncapi`、`arazzo` 類型的來源與 AsyncAPI 訊息步驟，列在 `warnings`，引用它們的步驟執行時失敗。
- **上限**：一份文件最多 20 個 `sourceDescriptions`、200 個工作流程、合計 1,000 個步驟，超過時回傳 `400`。

**核准**：下列任一情況成立時 `requires_approval` 為 `true`，否則為 `false`：

- 會執行到的步驟有 `GET`、`HEAD`、`OPTIONS` 以外的方法（包括子工作流程、`dependsOn` 與成功、失敗動作指向的工作流程）。
- 沒有任何步驟。
- 有工作流程或動作無法解析。

核准卡片的目標列出所有步驟的方法與來源，例如 `Arazzo 工作流程：GET https://api.example.com、POST https://api.example.com`。目標沒有記錄來源的舊工作流程工具一律需要核准，重新匯入後才依步驟判定。

**憑證**：工具的網址與認證取自第一個需要認證的步驟（都不需要時取第一個步驟）。

- `headers`、`auth_type`、`auth_config` 只送到和工具網址同一個來源的步驟。其他步驟不帶憑證，結果的 `steps` 以 `note` 註明 `這個步驟的主機和工具的憑證主機不同，未送出憑證`。
- 步驟會呼叫多個主機或使用不同認證時，匯入時列在 `warnings`。

**執行**：依序呼叫步驟，每一步的 SSRF 驗證、轉址規則、回應上限與憑證遮蔽都與一般工具相同。每個步驟開始前都確認工具仍啟用而且沒有修改，否則停止（`這個工具在執行途中被停用、修改或刪除，已停止執行`）。

- **步驟目標**：`operationId`（可加 `$sourceDescriptions.<來源>.` 前綴）、`operationPath`（`{$sourceDescriptions.<來源>.url}#/paths/~1…/<方法>`），或同一份文件中的 `workflowId`（子工作流程，最多 5 層）。
- **參數**：工作流程與步驟的 `parameters` 合併（步驟優先，`$components.parameters` 可重用並覆寫 `value`），依名稱與位置對應到操作的參數並套用該參數的 style。
- **主體**：`requestBody.payload` 中的執行期運算式與 `{$…}` 嵌入先代入，再套用 `replacements`（JSON Pointer 或 JSONPath），整份送出。
- **執行期運算式**：`$url`、`$method`、`$statusCode`、`$self`、`$request.header|query|path|body`、`$response.header|body`（可加 `#/JSON Pointer`）、`$inputs`、`$outputs`、`$steps.<id>.outputs`、`$workflows.<id>.inputs|outputs`、`$sourceDescriptions.<來源>.url`、`$components.<類別>.<名稱>`；Selector Object 支援 `jsonpath` 與 `jsonpointer`。
- **執行上限**：一次執行最多 50 個步驟（含重試與 `goto`，避免迴圈）、總時長 300 秒；步驟的 `timeout`（毫秒）取代工具的逾時。處理的資料量（約 3,350 萬字元）與條件、選擇器的運算量也有上限，超過時工作流程失敗（`工作流程處理的資料量超過上限`、`工作流程的條件與選擇器運算量超過上限`）。
- **輸出**：成功時回傳工作流程的 `outputs`；`steps` 依序列出每一次步驟呼叫的結果，`dependsOn` 的工作流程先執行。

**取自運算式的物件**：步驟參數與表單主體中取自運算式的物件，依 API 的宣告檢查，不符合時該步驟的 `status_code` 為 `400`：

- 不能含未宣告的欄位；整個表單主體取自運算式時也一樣。
- 欄位會展開成獨立名稱時，參數或欄位沒有宣告為物件，或 API 根本沒有宣告，就不接受物件。
- `deepObject`、`explode: false`、標頭與以媒體型別序列化的參數，規則同 [工具物件](#工具物件)。
- 不受限制的情況：API 沒有宣告欄位或開放 `additionalProperties` 的表單，以及 `contentType` 和匯入時採用的主體不同類的步驟。
- 只檢查取自資料的欄位名稱。寫在文件裡的名稱照原樣送出：`payload`、參數的 `value`、`replacements` 的 `value`、JSON Pointer `target` 指到的欄位，以及用 `$components` 取得的內容；`in: querystring` 的參數也一樣。
- 值為 `null` 的欄位不送出，因此不檢查。
- 需要送出物件時，把欄位名稱寫在文件裡，例如 `{"customer": {"id": "$inputs.c#/id"}}`。

**成功條件**：`successCriteria` 全部成立才算成功；沒有條件時以 2xx 判定。

- `simple`：支援 `== != < <= > >= ! && || ()` 與 `[n]`、`.欄位`，字串比較不分大小寫。
- `regex`：比對上下文的前 20,000 字，條件中的 `{$…}` 以純文字代入。最多 1,000 個字元，超過或展開後過大時工作流程失敗。不支援回溯參照、環視、原子群組與獨占量詞（條件不成立，匯入時列在 `warnings`）。
- `jsonpath`：以 RFC 9535 查詢上下文，結果非空即成立。運算式超過 2,000 個字元或選取的節點過多時工作流程失敗。
- `xpath`：不支援，一律不成立。

**後續動作**：依序取第一個條件成立的動作，先看步驟的 `onSuccess`／`onFailure`，再看工作流程的 `successActions`／`failureActions`。失敗且沒有可用動作時工作流程失敗。

- `end`：結束。
- `goto`：跳到步驟，或執行另一個工作流程。
- `retry`：等待 `retryAfter` 秒（回應有數字的 `Retry-After` 時優先，最多 30 秒）後重試，最多 `retryLimit` 次（預設 1），用完後改看下一個動作。