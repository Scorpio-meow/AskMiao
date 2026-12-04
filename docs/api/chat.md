# 對話與自主研究 `/api/chat`

[繁體中文](chat.md) | [English](chat_en.md)

> 通用約定、權限層級與錯誤格式見 [API 參考](../api.md)。

## 目錄

- [POST /api/chat/send](#post-apichatsend)
- [GET /api/chat/models](#get-apichatmodels)
- [GET /api/chat/tools](#get-apichattools)
- [GET /api/chat/conversations](#get-apichatconversations)
- [POST /api/chat/conversations](#post-apichatconversations)
- [GET /api/chat/conversations/{conversation_id}](#get-apichatconversationsconversation_id)
- [GET /api/chat/conversations/{conversation_id}/messages](#get-apichatconversationsconversation_idmessages)
- [DELETE /api/chat/conversations/{conversation_id}](#delete-apichatconversationsconversation_id)
- [POST /api/chat/approvals/{approval_id}](#post-apichatapprovalsapproval_id)
- [GET /api/chat/conversations/{conversation_id}/files](#get-apichatconversationsconversation_idfiles)
- [GET /api/chat/files/{file_id}](#get-apichatfilesfile_id)
- [DELETE /api/chat/files/{file_id}](#delete-apichatfilesfile_id)
- [GET /api/chat/files/{file_id}/preview](#get-apichatfilesfile_idpreview)
- [GET /api/chat/files/{file_id}/pages/{page}](#get-apichatfilesfile_idpagespage)
- [POST /api/chat/files/{file_id}/view-token](#post-apichatfilesfile_idview-token)
- [GET /api/chat/files/{file_id}/view](#get-apichatfilesfile_idview)
- [POST /api/chat/questions/{question_id}](#post-apichatquestionsquestion_id)
- [GET、PUT /api/chat/instructions](#getput-apichatinstructions)

## POST /api/chat/send

送出訊息並啟動 `ResearchAgent`。回應為 **Server-Sent Events** 串流（`Content-Type: text/event-stream`，附 `Cache-Control: no-cache` 與 `X-Accel-Buffering: no`）。

**請求主體**

| 欄位 | 型態 | 必填 | 預設 | 說明 |
|---|---|---|---|---|
| `content` | string | 是 | — | 使用者的問題，最多 20,000 字元；以 `/技能名稱` 開頭且該技能已啟用時，先載入該技能並去掉前綴，研究過程記錄 `activate_skill` 步驟 |
| `conversation_id` | integer | 否 | `null` | 對話 ID；留空、不存在或不屬於自己時會建立新對話 |
| `connection_id` | integer | 是 | — | 要使用的 API 連線，必須是自己的個人連線或開放給自己的共用連線（見 [`GET /api/chat/models`](#get-apichatmodels)），否則回傳 `400` `找不到這個 API 連線，或你沒有使用權限` |
| `model_name` | string | 是 | — | 要使用的模型，必須在該連線的模型清單內，否則回傳 `400` `這個 API 連線沒有提供此模型`；不會改用其他連線或系統模型 |
| `reasoning_effort` | string | 否 | `medium` | 推理程度，依供應商對應後傳給模型，見下方說明 |
| `mode` | string | 否 | `research` | `research` 為查證模式；`agent` 為代理模式，改用代理的系統提示詞並多一個 `update_plan` 工具，見 [研究 Agent 與工具：代理模式](../agent.md#代理模式)；其他值回傳 `422` |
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

帶 `data_url` 的非圖片附件會解碼後存成這個對話的檔案（`origin` 為 `user`，見 [`GET /api/chat/conversations/{conversation_id}/files`](#get-apichatconversationsconversation_idfiles)），研究助理可以讀取、修改成新版本，使用者可以重新下載；使用者訊息只記下 `file_id`，不再保存 base64。檔名會去掉路徑與不允許的字元；沒有副檔名的檔案也會保存，但研究助理只能讀取支援的格式。圖片附件照舊以 `data_url` 存在訊息中。

每個附件放進模型脈絡的文字最多 50,000 字元，超過的部分截斷。由 `data_url` 擷取文字時套用比管理員上傳更嚴格的聊天附件解析預算（例如 `.docx`、`.pptx`、`.xlsx` 解壓總量最多 64 MiB，`.docx`、`.pptx` 會建成 DOM 的 XML 合計最多 8 MiB），整個後端行程同時最多解析 2 個附件，其餘排隊等候；超過預算的附件不會讓請求失敗，而是以「附件超過解析上限，未讀取內容」告知模型；無法讀取的附件（例如無效的 Office 文件、PDF 有密碼保護或沒有可擷取的文字）同樣不讓請求失敗，而是以「附件未讀取內容」與原因告知模型。擷取出的文字（每個最多 50,000 字元）存回該則使用者訊息附件的 `content`，[`GET /api/chat/conversations/{conversation_id}/messages`](#get-apichatconversationsconversation_idmessages) 的回應會帶出；之後在同一段對話提問時隨前文帶入，先前附件的文字從最新的訊息往前合計最多 50,000 字元。完整上限見 [設定參考：資源上限](../configuration.md#資源上限)。

| 狀態碼 | 情況 |
|---|---|
| `400` | `model_name` 不在可用模型清單內；附件檔名去掉不允許的字元後是空白，或這個對話的檔案將超過 100 個 |
| `413` | 請求本文超過上限（未帶有效存取權杖時為 1 MiB），或這位使用者存在資料庫的附件與對話檔案總量將超過 200 MiB（`附件儲存空間已達上限…`） |
| `422` | 欄位驗證失敗：訊息過長、附件過多或過大、`data_url` 不是 base64 `data:` URL 等 |
| `429` | 這位使用者已有 2 個回答正在串流 |

**`reasoning_effort` 的處理**：前端提供 `none`、`low`、`medium`、`high`、`xhigh`、`max` 六檔；後端接受 `none`、`minimal`、`low`、`medium`、`high`、`xhigh`、`max`，其他值不會傳給模型。各供應商的對應：OpenAI 與 Microsoft Foundry 的 GPT 模型直接傳送（`gpt-6*` 與 Foundry 上的 GPT 走 Responses API，`none` 只有 `luna` 系列接受，其餘改送 `low`；`minimal` 一律改送 `low`），Claude 送 `output_config.effort`（`none`、`minimal` 改送 `low`），Gemini 對應到 `minimal` 至 `high`（`none` 改 `minimal`，`xhigh`、`max` 改 `high`），Ollama 對應到 `think`（`none` 為 `false`，`xhigh`、`max` 改 `high`），vLLM 直接傳送（由 vLLM 依模型的對話範本套用，例如 `none` 會關閉 Qwen3 的思考）；Foundry 上非 OpenAI 的模型不送。使用 Chat Completions 的 OpenAI 模型中，`gpt-5.x`（名稱含 `gpt-5.`）在帶工具呼叫時一律改送 `none`；原始的 `gpt-5`、`gpt-5-mini`、`gpt-5-nano` 不接受 `none`、`xhigh`、`max`，選 `none` 時改送 `minimal`，選 `xhigh`、`max` 時改送 `high`，其他情況照使用者的選擇傳送。

### SSE 事件

每個事件的格式為 `event: <名稱>\ndata: <JSON>\n\n`，依序如下：

| 事件 | 時機 | `data` 欄位 |
|---|---|---|
| `start` | 使用者訊息已存入資料庫 | `conversation_id`、`user_message_id`、`attachment_file_ids`（依 `attachments` 的順序，存成對話檔案的附件為檔案編號，其餘為 `null`） |
| `step_start` | 每次工具呼叫開始 | `step`（從 1 起算）、`tool`、`arguments`；模型在這一輪呼叫工具時附帶說明文字時，該輪第一個步驟另有 `note`；子代理的步驟另有 `agent`（例如 `子任務 1：國內出差`） |
| `approval_required` | 工具需要核准，Agent 暫停等待（見 [`POST /api/chat/approvals/{approval_id}`](#post-apichatapprovalsapproval_id)） | `approval_id`、`step`、`tool`、`kind`、`tool_display_name`、`target`、`arguments` |
| `approval_resolved` | 使用者回覆或等待逾時 | `approval_id`、`approved`（逾時為 `false`）、`remember` |
| `question` | 代理模式中模型以正確格式呼叫 `ask_user`，Agent 暫停等待回答（見 [`POST /api/chat/questions/{question_id}`](#post-apichatquestionsquestion_id)） | `question_id`、`step`、`question`、`options`（可能是空陣列） |
| `question_resolved` | 使用者回答或等待逾時 | `question_id`、`answered`（逾時為 `false`） |
| `plan` | 代理模式中模型以正確格式呼叫 `update_plan` | `items`：整份計畫，每步為 `{step, status}`，`status` 為 `pending`、`in_progress` 或 `completed` |
| `step_end` | 每次工具呼叫結束 | `step`、`tool`、`arguments`、`output_preview`（結果 JSON 的前 300 字）、`duration_seconds`、`status`（`success` / `error`），以及 `step_start` 帶過的 `note` |
| `file` | 對話檔案工具成功，緊接在該次 `step_end` 之後 | `action`（`created`、`updated`、`deleted`）、`file`（檔案物件，見 [`GET /api/chat/conversations/{conversation_id}/files`](#get-apichatconversationsconversation_idfiles)） |
| `token` | 答案文字 | `content` |
| `answer_reset` | 先前以 `token` 送出的文字要換掉：那一輪模型最後仍要呼叫工具或模型呼叫失敗時清掉；答案完成後引用編號重新排過時，直接換成 `content`，之後才送 `sources` | `content`（選填）：改號後的整段答案；沒有這個欄位時清空 |
| `sources` | 答案完成後 | `sources`（來源名稱，去重）、`sources_detail`（見下表） |
| `done` | 助理訊息已存入資料庫；串流期間對話已被刪除時不儲存 | `message_id`（未儲存時為 `null`）、`conversation_id`、`answer`、`sources`、`sources_detail`、`research_trace`（所有 `step_end` 的內容）、`plan`（最後一次的計畫，沒有時為 `null`）、`files`（所有 `file` 事件的內容） |
| `error` | API 層發生未預期例外；或串流開始時已沒有可用的串流名額（這位使用者已有 2 個回答正在串流），此時在 `start` 之前送出並結束串流 | `detail`（含錯誤代碼的訊息）、`error_id`、`request_id`；沒有串流名額時只有 `detail` |

`sources_detail` 只列答案以 `[n]` 實際引用的條目，依第一次引用的順序排列；沒有任何引用時 `sources` 與 `sources_detail` 都是空陣列。每筆的欄位依來源而定：

| 來源工具 | 欄位 |
|---|---|
| `search_knowledge_base` | `citation`、`source`（檔名）、`chunk`（片段在整份文件中的序號，從 0 起算）、`page`（只有 PDF 有，片段所在的頁碼）、`score`、`snippet`（前 200 字） |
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

- 每一輪呼叫模型時，文字超過 300 字（`MAX_STEP_NOTE_CHARS`，比工具呼叫前的一句進度說明長）就開始以多個 `token` 事件邊生成邊送出；那一輪最後仍要呼叫工具或模型呼叫失敗時，送出 `answer_reset`，用戶端要清掉這次助理訊息已收到的文字。較短的答案在該輪結束時以**一個** `token` 事件整段送出；模型回傳空內容而改請它重新作答時，同樣以多個 `token` 事件逐段串流。`done` 的 `answer` 是移除未知引用編號、再依第一次出現的順序改成從 1 起連續編號後的最終答案，和 `sources_detail` 的 `citation` 一致，用戶端應以它取代串流累積的內容。
- 模型呼叫失敗或串流中斷時，錯誤會以 `token` 事件夾帶錯誤代碼送出（例如 `在執行自主研究時遇到連線異常（錯誤代碼：…）`），而不是 `error` 事件；伺服器日誌可依代碼查到完整例外。研究過程已有步驟時，改請模型根據已取得的資料回答，回答最後附上 `[模型呼叫失敗，回答可能不完整（錯誤代碼：…）]`；模型沒有產生任何文字時，回答為 `[模型沒有產生回答內容，請重新提問或改用其他模型]`。
- 助理訊息在串流完成後才寫入資料庫。用戶端中途中斷連線（例如按下「停止」）時，這次的回答不會儲存，使用者訊息則已存入。
- 新對話的標題是第一則訊息的前 50 字，超過 50 字時再加上 `...`。
- 助理訊息的 `sources`、`sources_detail`、`research_trace` 與 `plan` 會以 JSON 存入訊息的 `context_used` 資料庫欄位；附件資訊則存在使用者訊息的 `context_used`。API 回應只提供解析後的欄位，不再回傳原始的 `context_used`。
- 每次工具結果放進模型脈絡前最多 20,000 字元，超過的部分截斷。
- 串流期間後端會先把資料庫連線還給連線池，結束時再取得連線儲存回答。

## GET /api/chat/models

需要登入。回傳這個帳號可用的 API 連線與各自的模型：先列個人連線，再列開放給它的共用連線（見 [設定參考：API 連線](../configuration.md#api-連線)）。共用連線不回傳 API 位址。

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

## GET /api/chat/tools

取得 Agent 目前可用的工具定義（需登入），格式為 OpenAI Function Calling 的 `tools` 結構，包含：

- 內建工具 `search_knowledge_base`、`filter_and_count_records`、`web_search`、`web_fetch`（`ENABLE_WEB_SEARCH=false` 時不含後兩者）。`search_knowledge_base` 的說明會列出知識庫中每份文件的檔名與 AI 摘要，幫助模型判斷該查哪份文件。
- 啟用中的自訂 API 工具（說明前綴 `[自訂 API]`）。
- 啟用中 MCP 伺服器的已探索工具，名稱為 `mcp_<伺服器>_<工具>`（說明前綴 `[MCP 工具]`）。
- 啟用中的 MCP 伺服器有已探索的 resources 或 prompts 時，另有 `read_mcp_resource`（參數 `server`、`uri`）與 `get_mcp_prompt`（參數 `server`、`name`、`arguments`），說明中列出可用的項目（見 [伺服器物件](mcp.md#伺服器物件)）。
- 呼叫者看得到、啟用且檔案存在的 Agent Skills 時，另有 `activate_skill` 與 `read_skill_resource`；其中有開啟 `allow_scripts` 的技能時再加上 `run_skill_script`（見 [7. Agent Skills](skills.md)）。沒有時這些工具都不出現。

對話檔案工具（`list_conversation_files`、`read_conversation_file`、`create_conversation_file`、`edit_conversation_file`、`delete_conversation_file`）只在 `POST /api/chat/send` 的研究過程中提供，因為需要對話 id，這個端點的回應不含它們（見 [`GET /api/chat/conversations/{conversation_id}/files`](#get-apichatconversationsconversation_idfiles)）。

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

## GET /api/chat/conversations

取得自己的對話清單，依最後更新時間由新到舊排列，最多 **200** 段；`messages` 一律為空陣列，訊息請以 [`GET /api/chat/conversations/{conversation_id}/messages`](#get-apichatconversationsconversation_idmessages) 取得。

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

## POST /api/chat/conversations

建立空白對話，不需要請求主體，標題為 `DEFAULT_CONVERSATION_TITLE`（預設「新對話」）。回傳對話物件（`messages` 為空陣列）。

## GET /api/chat/conversations/{conversation_id}

取得單一對話，`messages` 一律為空陣列，訊息請以 [`GET /api/chat/conversations/{conversation_id}/messages`](#get-apichatconversationsconversation_idmessages) 取得。對話不存在或不屬於自己時回傳 `404` `找不到該對話`。

## GET /api/chat/conversations/{conversation_id}/messages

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

訊息物件的 `sources`、`sources_detail`、`research_trace`、`plan`、`files` 與 `attachments` 由資料庫的 `context_used` 欄位解析而來；回應中的 `context_used` 一律為 `null`（原始內容可能含圖片附件的 base64，不再重複輸出）。使用者訊息的 `attachments` 保留送出時的欄位，`content` 為附件抽出的文字（每個最多 50,000 字元）；存成對話檔案的附件改帶 `file_id`、沒有 `data_url`，圖片與舊版訊息的附件仍帶 `data_url`。助理訊息的 `files` 是這次回答的 `file` 事件（沒有時為 `null`）；檔案之後被刪除時，事件仍會保留，以 [`GET /api/chat/conversations/{conversation_id}/files`](#get-apichatconversationsconversation_idfiles) 的清單為準。`reasoning_effort` 不會儲存，一律為 `null`。

## DELETE /api/chat/conversations/{conversation_id}

刪除自己的對話、所有訊息與對話檔案。

**回應**：`200 OK` `{"message": "對話已刪除"}`；找不到時回傳 `404`。

## POST /api/chat/approvals/{approval_id}

核准或拒絕 Agent 暫停等待中的工具呼叫。自訂 API 工具與 MCP 伺服器設有 `requires_approval` 旗標（見 [工具物件](api-tools.md#工具物件) 與 [伺服器物件](mcp.md#伺服器物件)）；Agent 要呼叫這類工具時，`POST /api/chat/send` 的串流先送出 `approval_required` 事件並暫停，等使用者以此端點回覆，再送出 `approval_resolved` 事件。設計背景見 [ADR-0006](../adr/0006-tool-call-approval.md)。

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
- 技能啟用後，它的 `allowed-tools` 列出的工具名稱在同一次提問的其餘過程中不再要求核准（`delete_conversation_file` 除外，見 [技能物件](skills.md#技能物件)）。
- `remember` 只在同一次提問（同一個串流）中有效，下一次提問重新詢問；`run_skill_script` 以技能為單位記住；`delete_conversation_file` 一律不記住，每次都要核准。
- 待核准項目存在後端行程的記憶體中，後端重啟後失效。

## GET /api/chat/conversations/{conversation_id}/files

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

研究助理可以建立 `.md`、`.txt`、`.csv`、`.json`、`.html`、`.docx`、`.xlsx`、`.pptx`、`.pdf`，修改時用文字取代（文字檔、`.docx`、`.pptx`）、儲存格修改（`.xlsx`）或整份重寫，PDF 只能整份重寫；各格式的做法與上限見 [研究 Agent 與工具：對話檔案](../agent.md#對話檔案)。單一檔案最多 15 MiB，每個對話最多 100 個檔案，與附件共用每位使用者 200 MiB 的空間。

## GET /api/chat/files/{file_id}

下載自己的對話檔案。回應本文是檔案內容，標頭為：

| 標頭 | 值 |
|---|---|
| `Content-Type` | 依副檔名從允許清單決定；`.html`、`.htm`、`.css`、`.js`、`.ts`、`.py` 一律為 `text/plain; charset=utf-8`，不在清單中的為 `application/octet-stream` |
| `Content-Disposition` | `attachment`，非 ASCII 檔名以 `filename*=UTF-8''…` 編碼 |
| `Cache-Control` | `private, no-store` |
| `X-Content-Type-Options` | `nosniff` |

檔案不存在或不屬於自己時回傳 `404` `找不到這個檔案`。

## DELETE /api/chat/files/{file_id}

刪除自己的對話檔案，同一系列的其他版本不受影響。研究助理要刪除檔案時必須經過核准（見 [`POST /api/chat/approvals/{approval_id}`](#post-apichatapprovalsapproval_id)），使用者自己以此端點刪除則不需要。

**回應**：`200 OK` `{"file": {…}}`（被刪除的檔案物件）；檔案不存在或不屬於自己時回傳 `404` `找不到這個檔案`。

## GET /api/chat/files/{file_id}/preview

取得自己的對話檔案的預覽內容。後端把檔案轉成結構化的 JSON，前端依 `type` 排版，不會把檔案內容當成 HTML 插入頁面；檔案不存在或不屬於自己時回傳 `404` `找不到這個檔案`。

| `type` | 適用格式 | 其他欄位 |
|---|---|---|
| `pages` | `.pdf` | `page_count`；各頁圖片以 [`GET /api/chat/files/{file_id}/pages/{page}`](#get-apichatfilesfile_idpagespage) 取得 |
| `document` | `.docx` | `blocks`：`heading`（`level`、`runs`）、`paragraph`（`runs`）、`list_item`（`ordered`、`level`、`runs`）、`table`（`rows`、`truncated`），`runs` 為 `{text, bold, italic}`；`truncated` |
| `sheets` | `.xlsx`、`.csv` | `sheets`：`{name, rows, truncated}`，儲存格一律轉成文字（公式顯示計算結果；沒有快取結果時為空白） |
| `slides` | `.pptx` | `slides`：`{number, title, items, notes, images}`，`items` 為 `{type: "text", level, text}` 或表格；`images` 是這一頁的圖片數，預覽不含圖片；`truncated` |
| `markdown`、`text` | `.md`、文字檔與其他可以解碼成文字的檔案 | `text`、`truncated` |
| `html` | `.html`、`.htm` | `text`（原始碼，以 UTF-8 解讀，無法解讀的位元組顯示為 `�`）、`truncated`；網頁畫面以 [`POST /api/chat/files/{file_id}/view-token`](#post-apichatfilesfile_idview-token) 取得隔離預覽的網址 |
| `unsupported` | 其他二進位檔、損毀或有密碼的檔案 | `reason` |

文字最多 200,000 字元，表格最多 500 列、50 欄，文件與簡報最多 5,000 個區塊，超過時 `truncated` 為 `true`。Office 檔案的解壓與 XML 預算與聊天附件相同，解析與聊天附件、對話檔案工具共用「整個行程同時最多解析 2 個檔案」的上限。

## GET /api/chat/files/{file_id}/pages/{page}

把自己的 PDF 對話檔案的第 `page` 頁（從 1 起算）轉成 PNG 回傳，`Cache-Control: private, no-store`。解析度為 120 dpi，最長邊不超過 2,000 像素。不是 PDF、頁碼超出範圍、檔案不存在或不屬於自己時回傳 `404`。

## POST /api/chat/files/{file_id}/view-token

為自己的網頁檔（`.html`、`.htm`）取得預覽用的短效權杖，回應為 `{"token": "…", "expires_in": 300}`。其他格式回傳 `400` `只有網頁檔（.html）可以預覽成網頁`。權杖以 `TOOL_SECRETS_KEY` 加密，只對這個檔案與這位使用者有效，5 分鐘後失效。

## GET /api/chat/files/{file_id}/view

以 `?token=` 開啟網頁檔，給前端的 `<iframe sandbox="allow-scripts">` 使用，不需要 `Authorization` 標頭。權杖無效、過期、不是這個檔案或帳號已停用時回傳 `403` `預覽連結無效或已過期，請重新開啟預覽`。回應為 `text/html`，並帶：

| 標頭 | 值 |
|---|---|
| `Content-Security-Policy` | `sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:; base-uri 'none'; form-action 'none'; frame-ancestors 'self' <ALLOWED_ORIGINS>` |
| `Cache-Control` | `private, no-store` |
| `Referrer-Policy` | `no-referrer` |

網頁在獨立的 opaque origin 中執行：腳本可以運作，但讀不到 AskMiao 的 Cookie 與 `localStorage`，也不能連線、送出表單或載入外部資源。這個回應有 `frame-ancestors`，因此不帶 `X-Frame-Options: DENY`；其他回應照常帶。

## POST /api/chat/questions/{question_id}

回答代理模式中研究助理提出的問題。代理模式的模型呼叫 `ask_user` 時，`POST /api/chat/send` 的串流先送出 `question` 事件並暫停，等使用者以此端點回答，再送出 `question_resolved` 事件，見 [研究 Agent 與工具：代理模式](../agent.md#代理模式)。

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

## GET、PUT /api/chat/instructions

讀取或設定自己的個人指示。個人指示只對自己的提問生效，兩種模式都會接在系統提示詞之後；和組織指示（見 [組織指示](admin.md#組織指示)）衝突時以組織指示為準，見 [研究 Agent 與工具：長期指示](../agent.md#長期指示)。

- `GET`：`200 OK` `{"content": "…"}`，沒有設定時為空字串。
- `PUT`：主體 `{"content": "…"}`，最多 4,000 字元（超過回傳 `422`），前後空白會先去掉；空白內容表示清除。回傳儲存後的 `{"content": "…"}`。
- 刪除帳號時一併刪除個人指示。