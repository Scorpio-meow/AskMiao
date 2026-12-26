# 對話與自主研究 `/api/chat`

[繁體中文](chat.md) | [English](chat_en.md)

> 通用約定、權限層級與錯誤格式見 [API 參考](../api.md)。

## 目錄

- [POST /api/chat/send](#post-apichatsend)
- [GET /api/chat/generations](#get-apichatgenerations)
- [GET /api/chat/conversations/{conversation_id}/generation](#get-apichatconversationsconversation_idgeneration)
- [POST /api/chat/conversations/{conversation_id}/generation/stop](#post-apichatconversationsconversation_idgenerationstop)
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

送出訊息並啟動 `ResearchAgent`。回應為 **Server-Sent Events** 串流（`Content-Type: text/event-stream`，附 `Cache-Control: no-store` 與 `X-Accel-Buffering: no`）。

回答在後端的背景工作中產生，這個回應從第一個事件開始訂閱它。用戶端中斷連線（關閉或重新整理頁面、網路中斷）只結束這個串流回應，回答繼續產生，完成後照常儲存：

- **接回去**：[`GET /api/chat/conversations/{conversation_id}/generation`](#get-apichatconversationsconversation_idgeneration)
- **停止**：[`POST /api/chat/conversations/{conversation_id}/generation/stop`](#post-apichatconversationsconversation_idgenerationstop)

**請求主體**

| 欄位 | 型態 | 必填 | 預設 | 說明 |
|---|---|---|---|---|
| `content` | string | 是 | — | 使用者的問題，最多 20,000 字元；以 `/技能名稱` 開頭且該技能已啟用時，先載入該技能並去掉前綴，研究過程記錄 `activate_skill` 步驟 |
| `conversation_id` | integer | 否 | `null` | 對話 ID；留空、不存在或不屬於自己時建立新對話 |
| `connection_id` | integer | 是 | — | 要使用的 API 連線，必須是自己的個人連線或開放給自己的共用連線（見 [`GET /api/chat/models`](#get-apichatmodels)），否則回傳 `400` `找不到這個 API 連線，或你沒有使用權限` |
| `model_name` | string | 是 | — | 要使用的模型，必須在該連線的模型清單內，否則回傳 `400` `這個 API 連線沒有提供此模型`；不會改用其他連線或系統模型 |
| `reasoning_effort` | string | 否 | `medium` | 推理程度，最多 20 字元，依供應商對應後傳給模型，見下方對應表；連線的 `omit_reasoning_effort` 為 `true` 時不送 |
| `mode` | string | 否 | `research` | `research` 為查證模式；`agent` 為代理模式，改用代理的系統提示詞並多出 `update_plan`、`ask_user`、`delegate_research` 三個工具，見 [研究 Agent 與工具：代理模式](../agent.md#代理模式)；其他值回傳 `422` |
| `allow_web` | boolean | 否 | `true` | 這次提問能不能上網，見下方說明 |
| `attachments` | array | 否 | `[]` | 附件，最多 5 個，見下方說明 |
| `retry_message_id` | integer | 否 | `null` | 要重新產生回答的使用者訊息 ID，見下方說明 |

**`allow_web`**（聊天頁輸入框旁的「上網」開關）

- `true`：提供 `web_search` 與 `web_fetch`；系統提示詞要求知識庫查不到而問題可能是公開資訊時接著上網查。
- `false`：不提供這兩個工具，呼叫也會被拒絕；系統提示詞告訴模型使用者關閉了上網。
- 伺服器 `ENABLE_WEB_SEARCH=false` 時兩者都不提供，也不附上網路規則。

**`retry_message_id`**：重新產生還沒有完整回答的問題，例如回答被停止、模型連線失敗，或回答寫到一半模型連線中斷。

- 必須是自己對話中的使用者訊息，而且之後沒有其他訊息，或只有標記 `incomplete` 的助理訊息。這些未完成的回答在請求被接受時先刪除，再重新產生。
- `conversation_id` 有填時，必須是那則訊息所在的對話。
- 不另存使用者訊息，改用那則訊息存下的內容與附件：圖片的 `data_url`、文件的 `file_id` 與已擷取的文字；文件沒有存到文字時重新讀取對話檔案。請求的 `content` 與 `attachments` 一律忽略。
- 前文為那則訊息之前的內容。

**`attachments[]`**

| 欄位 | 型態 | 說明 |
|---|---|---|
| `filename` | string | 檔名，最多 255 字元 |
| `file_type` | string | MIME 類型，最多 255 字元，決定附件的讀取方式，見下方說明 |
| `file_size` | integer | 選填，檔案大小 |
| `data_url` | string | 選填，圖片必須提供；base64 編碼的 `data:` URL，格式與上限見下方說明 |
| `content` | string | 選填，已擷取好的純文字，最多 50,000 字元；未提供時由 `data_url` 解碼後擷取（PDF 最多 OCR 20 頁） |
| `file_id` | integer | 只出現在回應中：附件存成的對話檔案編號；請求中帶的值一律忽略 |

`file_type` 的讀取方式：

- `image/png`、`image/jpeg`、`image/gif`、`image/webp`：交給視覺模型。
- `image/svg+xml` 與非圖片類型：抽取文字。
- 其他圖片類型（例如 BMP、TIFF）：不讀取，改告知模型請使用者改用 PNG、JPEG、GIF 或 WebP。

`data_url` 的格式與上限：

- 格式為 `data:<類型>/<子類型>;base64,<內容>`，`;base64` 之前可以有 `;<名稱>=<值>` 參數。類型、名稱與值只能用英數字與 `_`、`.`、`+`、`-`。
- `http(s)://` 等遠端網址一律拒絕。
- 解碼後單一附件最多 15 MiB，同一則訊息合計最多 20 MiB。

附件的儲存：

- **非圖片附件**：帶 `data_url` 的解碼後存成這個對話的檔案（`origin` 為 `user`，見 [`GET /api/chat/conversations/{conversation_id}/files`](#get-apichatconversationsconversation_idfiles)）。研究助理可以讀取、修改成新版本，使用者可以重新下載。使用者訊息只記下 `file_id`，不保存 base64。
- **圖片附件**：以 `data_url` 存在訊息中。
- **檔名**（包括圖片附件）：去掉路徑、不允許的字元與看不見的字元。沒有副檔名的檔案也會保存，但研究助理只能讀取支援的格式。

附件的文字擷取（完整上限見 [設定參考：資源上限](../configuration.md#資源上限)）：

- **長度**：每個附件放進模型脈絡的文字最多 50,000 字元，超過的部分截斷。
- **解析預算**：由 `data_url` 擷取時比管理員上傳更嚴格，例如 `.docx`、`.pptx`、`.xlsx` 解壓總量最多 64 MiB，`.docx`、`.pptx` 會建成 DOM 的 XML 合計最多 8 MiB。
- **解析名額**：整個後端行程同時最多解析 2 個檔案，每位使用者一次一個，其餘排隊等候。同一位使用者處理中與等待中的檔案合計最多 8 個，輪到自己之後最多再等 120 秒；超過時不讀取該附件，並把原因告知模型。
- **OCR 名額**：掃描 PDF 的 OCR 使用另外的名額，整個後端行程 2 個、每位使用者 1 個。回答被停止時不再辨識其餘頁面。
- **讀取失敗**：不會讓請求失敗，只告知模型。超過預算時為「附件超過解析上限，未讀取內容」；無法讀取時（例如無效的 Office 文件、PDF 有密碼保護或沒有可擷取的文字）為「附件未讀取內容」與原因。
- **存回訊息**：擷取出的文字（每個最多 50,000 字元）存回該則使用者訊息附件的 `content`，由 [`GET /api/chat/conversations/{conversation_id}/messages`](#get-apichatconversationsconversation_idmessages) 帶出；會超過 200 MiB 的儲存上限時不存回。
- **後續提問**：同一段對話之後的提問隨前文帶入先前附件的文字，從最新的訊息往前合計最多 50,000 字元。

**狀態碼**

| 狀態碼 | 情況 |
|---|---|
| `400` | `connection_id` 或 `model_name` 無法使用，訊息見上方欄位說明 |
| `400` | 附件檔名去掉不允許的字元後是空白（`檔名不可空白：…`）或副檔名太長（`檔名的副檔名太長：…`） |
| `400` | 這個對話的檔案將超過 100 個 |
| `400` | 用戶端在訊息傳完之前中斷連線（`訊息沒有傳送完成，請重新送出`） |
| `401` | 沒有有效的登入（`需要有效的登入`，見 [大型請求本文](../api.md#大型請求本文)），或帳號剛被停用或刪除（`認證權杖無效：驗證失敗`） |
| `404` | `retry_message_id` 不存在或不是自己的訊息（`找不到這則訊息`）；或對話在這次請求處理期間被刪除（`找不到該對話`） |
| `408` | 本文沒有在時限內傳完，見 [大型請求本文](../api.md#大型請求本文) |
| `409` | 這個對話已有回答正在產生（`這個對話正在產生回答，請等它完成或先停止`）。後端先等前一個回答結束最多 2 秒（`CONVERSATION_BUSY_GRACE_SECONDS`）才拒絕；被拒絕的請求不會存下使用者訊息 |
| `409` | `retry_message_id` 指的訊息之後有使用者訊息或沒有標記 `incomplete` 的助理訊息、它本身不是使用者訊息，或和請求的 `conversation_id` 不在同一個對話（`這則訊息已經有後續內容，無法重新產生，請重新輸入問題`） |
| `413` | 請求本文超過上限 |
| `413` | 這位使用者的對話內容合計將超過 200 MiB（`儲存空間已達上限，請刪除部分對話或對話檔案後再試`）。對話內容包括所有對話的訊息、回答、研究過程、附件與對話檔案；已經開始產生的回答不受這個上限影響，一律儲存 |
| `422` | 欄位驗證失敗：訊息過長、附件過多或過大、`data_url` 不是 base64 `data:` URL 等。本文一律以 JSON 解讀，不看 `Content-Type`；不是有效的 JSON 也回傳 `422` |
| `429` | 這位使用者已有 2 個回答正在產生（`每位使用者最多同時進行 2 個對話回應，請等待目前的回應完成`） |
| `429` | `同時傳送的大型內容過多，請稍後再試`，見 [大型請求本文](../api.md#大型請求本文) |

**同時產生的回答**

- 同一個對話一次只產生一個回答，每位使用者同時最多 2 個。兩種名額都在回答結束（`done`、`error` 或 `stopped`）時才釋放；用戶端已經中斷連線、還在後端產生的回答也算。
- 名額與正在產生的回答記在後端行程的記憶體中，不跨行程。後端重啟時正在產生的回答會遺失；使用者訊息已存入，可以帶 `retry_message_id` 重新產生。
- `conversation_id` 不屬於自己時建立新對話，不會佔用或等待別人的對話。

**`reasoning_effort` 的對應**

前端提供 `none`、`low`、`medium`、`high`、`xhigh`、`max` 六檔；後端另接受 `minimal`，其他值不會傳給模型。

| 供應商與模型 | 傳送方式 |
|---|---|
| OpenAI 的 `gpt-6*` 與 Microsoft Foundry 上的 GPT（Responses API） | `none` 只有 `luna` 系列接受，其餘改送 `low`；`minimal` 一律改送 `low`；其他值直接傳送 |
| OpenAI 的 `gpt-5.x`（名稱含 `gpt-5.`，Chat Completions） | 帶工具呼叫時一律改送 `none`，否則直接傳送 |
| OpenAI 的 `gpt-5`、`gpt-5-mini`、`gpt-5-nano`（Chat Completions） | `none` 改送 `minimal`，`xhigh`、`max` 改送 `high`，其他值直接傳送 |
| 其他 OpenAI 模型 | 直接傳送 |
| Claude（包括 Foundry 上的） | 送 `output_config.effort`，`none`、`minimal` 改送 `low`；`claude-haiku-4-5` 不支援，不送 |
| Foundry 上的其他模型（非 OpenAI、非 Claude） | 不送 |
| Gemini | 對應到 `minimal` 至 `high`：`none` 改 `minimal`，`xhigh`、`max` 改 `high` |
| Ollama | 對應到 `think`：`none` 為 `false`，`xhigh`、`max` 改 `high` |
| vLLM | 直接傳送，由 vLLM 依模型的對話範本套用，例如 `none` 會關閉 Qwen3 的思考 |
| Cloudflare Workers AI | 依模型對應，見 [連接 Cloudflare Workers AI](../configuration.md#連接-cloudflare-workers-ai) |
| OpenRouter、Perplexity、Groq | 直接傳送，被模型拒絕時換一個重送，見 [連接 OpenRouter、Perplexity 或 Groq](../configuration.md#連接-openrouterperplexity-或-groq) |

### SSE 事件

每個事件的格式為 `event: <名稱>\ndata: <JSON>\n\n`，依序如下。每個串流都以 `done`、`error` 或 `stopped` 其中一個結束，而且只有一個：

| 事件 | 時機 | `data` 欄位 |
|---|---|---|
| `start` | 使用者訊息已存入資料庫；帶 `retry_message_id` 時為原本那則訊息 | `conversation_id`、`user_message_id`、`attachment_file_ids`（依 `attachments` 的順序，存成對話檔案的附件為檔案編號，其餘為 `null`；重新產生時依原本那則訊息存下的附件） |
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
| `sources` | 答案完成後 | `sources`（來源名稱，去重）、`sources_detail`（見下方「參數與來源」） |
| `done` | 助理訊息已存入資料庫；儲存時對話已經不存在則不儲存 | 見下方「`done` 的欄位」 |
| `error` | 回答失敗或中止。之後不會再送 `done`，也不儲存助理訊息 | `detail`、`error_id`、`request_id`，見下方「`error` 的情況」 |
| `stopped` | 回答被停止：呼叫了 [`POST /api/chat/conversations/{conversation_id}/generation/stop`](#post-apichatconversationsconversation_idgenerationstop)、對話被刪除，或後端正在關閉。之後不會再送 `done`，也不儲存助理訊息 | `conversation_id` |

**`done` 的欄位**

| 欄位 | 說明 |
|---|---|
| `message_id` | 助理訊息的 ID，未儲存時為 `null` |
| `conversation_id` | 對話 ID |
| `answer` | 最終答案，見下方行為細節 |
| `sources`、`sources_detail` | 和 `sources` 事件相同 |
| `research_trace` | 所有 `step_end` 的內容 |
| `plan` | 最後一次的計畫，沒有時為 `null` |
| `files` | 所有 `file` 事件的內容 |
| `truncated` | 最終回答停在模型的輸出長度上限時為 `true`，回答可能不完整 |
| `incomplete` | 回答寫到一半模型連線中斷時為 `true`：`answer` 是已經產生的文字，後面不附加說明 |
| `error_id` | `incomplete` 為 `true` 時是伺服器日誌記下的錯誤代碼，否則為 `null` |

**`error` 的情況**

| 情況 | `detail` | 其他欄位 |
|---|---|---|
| 模型呼叫失敗，沒有留下任何回答文字，研究過程還沒有工具步驟（代理模式只呼叫過 `update_plan` 也算） | `模型連線中斷，這次沒有產生回答。請稍後重新傳送，或改用其他模型（錯誤代碼：…）` | `error_id`、`request_id` |
| 模型呼叫失敗，沒有留下任何回答文字，已經執行過工具 | `模型連線中斷，這次沒有產生回答。中斷前已經執行過工具，重新傳送會再執行一次；有建立或修改檔案時，請先到「對話檔案」確認（錯誤代碼：…）` | `error_id`、`request_id` |
| API 層發生未預期例外 | 含錯誤代碼的訊息 | `error_id`、`request_id` |
| 使用者訊息存入後已沒有可用的名額（這位使用者已有 2 個回答正在產生） | `每位使用者最多同時進行 2 個對話回應，請等待目前的回應完成` | 無 |
| 回答期間帳號或這個 API 連線的使用權限變更（見下方行為細節） | `你的帳號或這個 API 連線的使用權限已變更，回答已停止` | `request_id` |

- 模型呼叫失敗是指某一輪呼叫模型失敗，或產生最終回答的串流中斷，所以 `error` 可能在 `step_end`、`plan` 或 `answer_reset` 之後送出。
- 沒有名額時不送 `start`，串流只有 `error` 這一個事件。
- `error_id` 是伺服器日誌記下的錯誤代碼，可以查到完整例外；`request_id` 是送出這則訊息那次請求的編號。

**參數與來源**

`step_start`、`step_end` 與 `research_trace` 的 `arguments` 以 JSON 計算超過 8,000 字元時縮短：最多留下前 50 個參數，過長的值截斷並以 `…` 結尾。`approval_required` 的 `arguments` 一律是完整內容。

`sources_detail` 只列答案以 `[n]` 實際引用的條目，依第一次引用的順序排列；沒有任何引用時 `sources` 與 `sources_detail` 都是空陣列。每筆的欄位依來源而定：

| 來源工具 | 欄位 |
|---|---|
| `search_knowledge_base` | `citation`、`source`（檔名）、`chunk`（片段在整份文件中的序號，從 0 起算）、`page`（只有 PDF 有，片段所在的頁碼）、`score`、`snippet`（前 200 字） |
| `filter_and_count_records` | `citation`、`source`、`snippet` |
| `web_search`、`web_fetch` | `citation`、`source`（網頁標題或網址）、`url`、`snippet` |

**`approval_required` 的欄位**

- `tool_display_name`：工具的顯示名稱。MCP 工具為 `<伺服器顯示名稱> → <工具名稱>`，MCP 資源與提示詞的後半為 URI 或提示詞名稱，技能腳本為 `<技能名稱> → <腳本路徑>`。
- `kind` 是工具類別，`target` 是這次呼叫實際送往的位置：

| 工具 | `kind` | `target` 格式 | 範例 |
|---|---|---|---|
| 自訂 API 工具 | `custom_api` | HTTP 方法與工具設定網址的主機（有指定埠號時含埠號，不含路徑與查詢字串） | `POST api.example.com` |
| 自訂 API 工具（Arazzo 工作流程） | `custom_api` | `Arazzo 工作流程：` 加上各步驟的 HTTP 方法與來源（scheme、主機與埠號）；沒有步驟時為 `（沒有可執行的步驟）` | `Arazzo 工作流程：GET https://api.example.com、POST https://api.example.com` |
| MCP 伺服器（`http` / `sse`） | `mcp` | 大寫的傳輸方式與伺服器網址的主機 | `HTTP mcp.example.com:8443` |
| MCP 伺服器（`stdio`） | `mcp` | `本機指令` 加上指令的檔名（不含路徑與參數） | `本機指令 npx` |
| `run_skill_script` | `skill_script` | `本機指令` 加上直譯器 | `本機指令 python` |
| `delete_conversation_file` | `file` | 檔案編號與檔名；這個對話沒有此檔案時註明 | `#5「採購合約.docx」` |
| `web_fetch`（內文中的網址） | `web_link` | 網站的主機（不是預設連接埠時含埠號，國際化網域名稱以 `xn--` 形式顯示） | `news.example.com` |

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

- **逐字串流**：每一輪呼叫模型時，文字超過 300 字（`MAX_STEP_NOTE_CHARS`）就開始以多個 `token` 事件邊生成邊送出；較短的答案在該輪結束時以**一個** `token` 事件整段送出。模型回傳空內容而改請它重新作答時，同樣以多個 `token` 事件逐段串流。
- **最終答案**：`done` 的 `answer` 已移除未知的引用編號，其餘依第一次出現的順序改成從 1 起連續編號，和 `sources_detail` 的 `citation` 一致。用戶端應以它取代串流累積的內容。
- **模型呼叫失敗**：研究過程還沒有任何工具步驟（`step_end`）時不再請模型作答；已有步驟時改請模型根據已取得的資料回答。結果看最後有沒有回答文字：
  - 沒有文字：送出 `error` 後結束，不儲存助理訊息。使用者訊息已存入，可以帶 `retry_message_id` 重新產生，不會重複存下問題。
  - 有文字：保留已經產生的文字並照常儲存，後面不附加說明，改由 `done` 與訊息物件的 `incomplete`（`true`）和 `error_id` 表示。這則回答可以帶 `retry_message_id` 換掉。
- **模型沒有產生文字**：沒有任何失敗時，回答為 `[模型沒有產生回答內容，請重新提問或改用其他模型]`，以 `token` 事件送出並照常儲存。
- **輸出長度上限**：最終回答因模型的輸出長度上限而停止時（OpenAI 相容 API 與 Ollama 的 `length`、Claude 的 `max_tokens`、OpenAI Responses API 的 `max_output_tokens`），`done` 與訊息物件的 `truncated` 為 `true`，回答文字不變。
- **Responses API 的 `incomplete` 狀態**：只有原因（`incomplete_details.reason`）是 `max_output_tokens`、已經有回答文字而且沒有工具呼叫，才算到達輸出長度上限。其他原因（例如 `content_filter`）、沒有文字，或停在工具呼叫中途，仍視為模型呼叫失敗。
- **權限檢查**：回答期間每 3 秒檢查一次帳號與所用的 API 連線。帳號被停用或刪除、密碼變更、連線被刪除或不再開放給這位使用者、模型從連線移除，或使用個人連線的管理員失去管理員身分時，回答以 `error` 事件結束，不儲存助理訊息。登出不會停止正在產生的回答。
- **工具結果**：每次放進模型脈絡前最多 20,000 字元，超過的部分截斷。
- **工具呼叫上限**：一次回答最多 1,000 次工具呼叫，模型呼叫工具的內容合計最多 4,000,000 字元，子代理的呼叫也計入。到達上限後不再執行工具，改請模型根據已取得的資料回答。
- **內文中的網址**：只在網頁、附件或工具結果的文字中出現的網址，一次提問最多以 `web_fetch` 讀取 20 次，重複讀取同一個網址也計入。這次提問讀過內部資料，或前文中有附件時，讀取前先送出 `approval_required`（`kind` 為 `web_link`）。
- **不受限的網址**：使用者在這次提問、前文的訊息或 `ask_user` 中自己輸入的網址、搜尋結果列出的網址，以及知識庫片段或記錄附帶的連結，不受上述次數限制，也不詢問。
- **對話標題**：新對話的標題是第一則訊息的前 50 字，超過 50 字時再加上 `...`。
- **資料庫連線**：產生回答期間不佔用資料庫連線，儲存附件文字與回答時各自再取得一次。
- **舊版的回答**：最後可能帶著 `[模型呼叫失敗，回答可能不完整（錯誤代碼：…）]` 或 `[回答生成中斷（錯誤代碼：…）]`，這些訊息不會改寫，也沒有 `incomplete`。

## GET /api/chat/generations

列出自己正在產生的回答，由新到舊排列，用戶端重新載入後用它找出還在進行的對話。回答一結束（`done`、`error` 或 `stopped`）就不再列出。

```json
{
  "generations": [
    {"conversation_id": 42, "user_message_id": 107, "title": "特休假申請流程", "started_at": "2026-12-05T09:30:00.123456+00:00", "waiting_for": null}
  ]
}
```

| 欄位 | 說明 |
|---|---|
| `conversation_id`、`user_message_id` | 對話與這次回答的使用者訊息，和 `start` 事件相同 |
| `title` | 對話標題 |
| `started_at` | 開始產生的時間，ISO 8601 格式的 UTC 時間（帶 `+00:00`） |
| `waiting_for` | 回答正在等使用者時為 `question`（等待回答 `ask_user` 的問題）或 `approval`（等待核准工具），否則為 `null` |

## GET /api/chat/conversations/{conversation_id}/generation

接上這個對話正在產生的回答。回應是和 [`POST /api/chat/send`](#post-apichatsend) 相同的 SSE 串流，標頭也相同。

- **重播**：先從 `start` 起重播已經發生的事件，再接著送出之後的事件，直到 `done`、`error` 或 `stopped`。連續的 `token` 事件合併成一個，中間有 `answer_reset` 或其他事件就分開，用戶端照一般的方式處理。
- **多個訂閱**：同一個回答可以同時有多個訂閱，各自從頭收起；中斷這個連線同樣不會停止回答。

| 狀態碼 | 情況 |
|---|---|
| `404` | `這個對話目前沒有正在產生的回答`：回答已經結束、對話不存在，或回答屬於其他使用者。回答結束後請改用 [`GET /api/chat/conversations/{conversation_id}/messages`](#get-apichatconversationsconversation_idmessages) 讀取儲存的訊息 |
| `429` | `這個回答已經在太多分頁中開啟，請先關閉其他分頁`：這個回答已有 10 個以此端點接上的連線 |

## POST /api/chat/conversations/{conversation_id}/generation/stop

停止這個對話正在產生的回答，不需要請求主體。後端等回答完全結束、對話與名額都已釋放後才回應，收到回應就可以立刻再送出問題。

**回應**：`200 OK` `{"stopped": true}`

| 狀態碼 | 情況 |
|---|---|
| `404` | `這個對話目前沒有正在產生的回答`：回答已經結束、對話不存在，或回答屬於其他使用者 |

- 不儲存助理訊息，訂閱這個回答的串流都收到 `stopped` 事件後結束。使用者訊息留著，可以帶 `retry_message_id` 重新產生。
- 等待中的工具核准與 `ask_user` 問題一併取消，等待核准的工具不會執行；已經執行完的工具（例如已建立的對話檔案）不會復原。
- 請求到達時回答正在寫入資料庫，就等它存完：回應仍是 `{"stopped": true}`，但串流以 `done` 結束，回答已經儲存。

## GET /api/chat/models

需要登入。回傳這個帳號可用的 API 連線與各自的模型：先列個人連線，再列開放給它的共用連線（見 [設定參考：API 連線](../configuration.md#api-連線)）。共用連線不回傳 API 位址。

```json
{
  "connections": [
    {"id": 3, "name": "我的 OpenAI", "provider": "openai", "scope": "personal", "models": ["gpt-6-sol"], "omit_reasoning_effort": false},
    {"id": 1, "name": "公司 Ollama", "provider": "ollama", "scope": "shared", "models": ["qwen3:8b"], "omit_reasoning_effort": false}
  ],
  "web_search_enabled": true
}
```

`web_search_enabled` 是伺服器的 `ENABLE_WEB_SEARCH`；前端在它為 `true` 時才在輸入框旁顯示「上網」開關。

## GET /api/chat/tools

取得 Agent 目前可用的工具定義（需登入），格式為 OpenAI Function Calling 的 `tools` 結構，包含：

- 內建工具 `search_knowledge_base`、`filter_and_count_records`、`web_search`、`web_fetch`（`ENABLE_WEB_SEARCH=false` 時不含後兩者）。`search_knowledge_base` 的說明會列出知識庫中每份文件的檔名與 AI 摘要，幫助模型判斷該查哪份文件。
- 啟用中的自訂 API 工具（說明前綴 `[自訂 API]`）。名稱和內建工具相同或以 `mcp_` 開頭的不提供，見 [工具名稱](api-tools.md#工具物件)。
- 啟用中 MCP 伺服器的已探索工具，名稱為 `mcp_<伺服器>_<工具>`（說明前綴 `[MCP 工具]`）：
  - 名稱一律小寫，英數字與底線以外的字元換成 `_`，最多 64 字元。所有伺服器（包括停用的）中有兩個以上的工具得到相同的名稱時，各自改以 8 個字元的識別碼結尾。
  - 工具定義合計最多 120,000 字元，超過的工具不提供。
- 啟用中的 MCP 伺服器有已探索的 resources 或 prompts 時，另有 `read_mcp_resource`（參數 `server`、`uri`）與 `get_mcp_prompt`（參數 `server`、`name`、`arguments`），說明中列出可用的項目（見 [伺服器物件](mcp.md#伺服器物件)）。
- 呼叫者看得到、啟用且檔案存在的 Agent Skills 時，另有 `activate_skill` 與 `read_skill_resource`；其中有開啟 `allow_scripts` 的技能時再加上 `run_skill_script`（見 [Agent Skills](skills.md)）。沒有時這些工具都不出現。

對話檔案工具（`list_conversation_files`、`read_conversation_file`、`create_conversation_file`、`edit_conversation_file`、`delete_conversation_file`）需要對話 id，只在 `POST /api/chat/send` 的研究過程中提供，這個端點的回應不含它們（見 [`GET /api/chat/conversations/{conversation_id}/files`](#get-apichatconversationsconversation_idfiles)）。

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
            "top_k": {"type": "integer", "default": 5}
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
    "research_trace": [...],
    "truncated": false,
    "incomplete": false,
    "error_id": null,
    "deleted_file_ids": []
  }
]
```

| 欄位 | 說明 |
|---|---|
| `sources`、`sources_detail`、`research_trace`、`plan`、`error_id` | 和 [`done` 事件](#sse-事件) 的欄位相同 |
| `truncated`、`incomplete` | 和 `done` 事件的欄位相同；使用者訊息與舊版訊息一律為 `false` |
| `files` | 助理訊息：這次回答的 `file` 事件，沒有時為 `null`；檔案之後被刪除時，事件仍會保留 |
| `attachments` | 使用者訊息：保留送出時的欄位，`content` 為附件抽出的文字（每個最多 50,000 字元）。存成對話檔案的附件改帶 `file_id`、沒有 `data_url`；圖片與舊版訊息的附件仍帶 `data_url` |
| `deleted_file_ids` | 這則訊息提到、但已經不在這個對話檔案中的檔案編號（使用者訊息看 `attachments[].file_id`，助理訊息看 `files[].file.id`），沒有時為空陣列 |
| `context_used` | 一律為 `null`。上列欄位除了 `deleted_file_ids`，都由資料庫的 `context_used` 欄位（JSON）解析而來；原始內容可能含圖片附件的 base64，不輸出 |
| `reasoning_effort` | 不會儲存，一律為 `null` |

對話目前有哪些檔案，以 [`GET /api/chat/conversations/{conversation_id}/files`](#get-apichatconversationsconversation_idfiles) 的清單為準。

## DELETE /api/chat/conversations/{conversation_id}

刪除自己的對話、所有訊息與對話檔案。對話有回答正在產生時先停止它（和 [`POST /api/chat/conversations/{conversation_id}/generation/stop`](#post-apichatconversationsconversation_idgenerationstop) 相同，訂閱中的串流收到 `stopped`），等它結束後才刪除。

**回應**：`200 OK` `{"message": "對話已刪除"}`；找不到時回傳 `404`。

## POST /api/chat/approvals/{approval_id}

核准或拒絕 Agent 暫停等待中的工具呼叫。呼叫需要核准時，`POST /api/chat/send` 的串流先送出 `approval_required` 事件並暫停，等使用者以此端點回覆，再送出 `approval_resolved` 事件。設計背景見 [ADR-0006](../adr/0006-tool-call-approval.md)。

**請求主體**：`{"approved": true, "remember": false}`

- `approved`：`false` 表示拒絕。
- `remember`：選填，核准時設為 `true` 表示這次提問中再呼叫同一個工具不再詢問，部分工具只限同一個項目，見下方表格。

**回應**：`200 OK` `{"approval_id": "…", "approved": true, "remember": false}`

| 狀態碼 | 情況 |
|---|---|
| `404` | `找不到待核准的工具呼叫，可能已逾時或已處理`：`approval_id` 不存在、已處理、已逾時，或不是由目前登入者發問的串流所建立 |

**哪些呼叫需要核准**

| 工具呼叫 | 何時需要核准 | 技能能否免除 | `remember` 記住的單位 |
|---|---|---|---|
| 自訂 API 工具、MCP 工具 | 工具或 MCP 伺服器開啟 `requires_approval`（見 [工具物件](api-tools.md#工具物件) 與 [伺服器物件](mcp.md#伺服器物件)） | 能 | 工具 |
| `read_mcp_resource` | 該 MCP 伺服器開啟 `requires_approval` | 能 | 伺服器與 URI |
| `get_mcp_prompt` | 該 MCP 伺服器開啟 `requires_approval` | 能 | 伺服器與提示詞名稱 |
| `run_skill_script` | 預設需要 | 只能免除該技能自己的腳本 | 技能與腳本路徑 |
| `delete_conversation_file` | 一律需要 | 不能 | 不記住，每次都要核准 |
| `web_fetch`（`kind` 為 `web_link`） | 讀過內部資料後，或前文中有附件時，讀取只在內文中出現的網址 | 不能 | 網站（協定、主機與連接埠） |

- **技能免除核准**：技能的 `allowed-tools` 預設不影響核准。管理員為技能開啟 `preapprove_tools` 後，該技能啟用時，`allowed-tools` 列出的工具在同一次提問的其餘過程中不再要求核准，見 [技能物件](skills.md#技能物件)。
- **每次呼叫都重新檢查**：技能被停用、內容更新，或 `preapprove_tools`、`allow_scripts` 被關閉後，下一次呼叫就需要核准或不再執行。
- **`remember` 的範圍**：只在同一次提問（同一個串流）中有效，下一次提問重新詢問；換成另一個項目時仍會詢問。
- **誰能處理**：只有發問的使用者能處理自己的項目，管理員也不能代為核准。沒有可核准的使用者時（非互動式呼叫），需要核准的工具一律不執行。
- **逾時與取消**：300 秒內沒有回覆視為拒絕。回答被停止或對話被刪除時，等待中的項目一併取消。
- **中斷連線**：用戶端只是中斷連線時項目繼續等待，可以用 [`GET /api/chat/conversations/{conversation_id}/generation`](#get-apichatconversationsconversation_idgeneration) 接回去後回覆。
- **拒絕或逾時**：工具不會執行，Agent 收到「使用者未核准」的工具結果後改以已取得的資料回答。項目是 `web_link` 時不會連線到那個網站，這次提問也不再詢問同一個網站。
- **核准卡片的顯示**：工具名稱、送往的位置與參數中有看不見的字元時（例如零寬字元），以 `⟦U+200B⟧` 的形式標示；超出 JavaScript 安全範圍的整數以完整的數字顯示，在物件或陣列中會加上引號。
- **事件的內容**：`approval_required` 送出的是原始內容，這類整數仍是 JSON 數字，用戶端解析時要避免失去精度。
- **後端重啟**：待核准項目存在後端行程的記憶體中，重啟後失效。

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

- **建立**：研究助理可以建立 `.md`、`.txt`、`.csv`、`.json`、`.html`、`.docx`、`.xlsx`、`.pptx`、`.pdf`。
- **修改**：文字取代（文字檔、`.docx`、`.pptx`）、儲存格修改（`.xlsx`）或整份重寫；PDF 只能整份重寫。各格式的做法與上限見 [研究 Agent 與工具：對話檔案](../agent.md#對話檔案)。
- **上限**：單一檔案最多 15 MiB，每個對話最多 100 個檔案，並計入每位使用者 200 MiB 的儲存空間（和訊息、回答與附件合計）。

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

取得自己的對話檔案的預覽內容。後端把檔案轉成結構化的 JSON，前端依 `type` 排版，不會把檔案內容當成 HTML 插入頁面。

| `type` | 適用格式 | 其他欄位 |
|---|---|---|
| `pages` | `.pdf` | `page_count`；各頁圖片以 [`GET /api/chat/files/{file_id}/pages/{page}`](#get-apichatfilesfile_idpagespage) 取得 |
| `document` | `.docx` | `blocks`：`heading`（`level`、`runs`）、`paragraph`（`runs`）、`list_item`（`ordered`、`level`、`runs`）、`table`（`rows`、`truncated`），`runs` 為 `{text, bold, italic}`；`truncated` |
| `sheets` | `.xlsx`、`.csv` | `sheets`：`{name, rows, truncated}`，儲存格一律轉成文字（公式顯示計算結果；沒有快取結果時為空白）；`truncated`（工作表超過 100 張時為 `true`，其餘不列出） |
| `slides` | `.pptx` | `slides`：`{number, title, items, notes, images}`，`items` 為 `{type: "text", level, text}` 或表格；`images` 是這一頁的圖片數，預覽不含圖片；`truncated` |
| `markdown`、`text` | `.md`、文字檔與其他可以解碼成文字的檔案 | `text`、`truncated` |
| `html` | `.html`、`.htm` | `text`（原始碼，以 UTF-8 解讀，無法解讀的位元組顯示為 `�`）、`truncated`、`outside_hosts` |
| `unsupported` | 其他二進位檔、損毀或有密碼的檔案 | `reason` |

- **`outside_hosts`**：網頁要從哪些網站載入樣式、圖片、程式或資料，最多 20 個。從原始碼找出，用程式組出來的網址可能不會列出；預覽不會載入這些內容。
- **網頁畫面**：以 [`POST /api/chat/files/{file_id}/view-token`](#post-apichatfilesfile_idview-token) 取得隔離預覽的權杖。

超過下列上限時，對應的 `truncated` 為 `true`：

- **文字**：最多 200,000 字元。
- **表格**：最多 500 列、50 欄。
- **文件與簡報**：最多 5,000 個區塊。
- **整份檔案**（文件、試算表與簡報）：合計最多 100,000 個儲存格（文字片段也計入）與 5,000,000 字元。試算表的每張工作表最多使用剩餘額度的一半，最後一張可以用完。

Office 檔案的解壓與 XML 預算與聊天附件相同。解析與聊天附件、對話檔案工具共用名額：整個後端行程同時最多解析 2 個檔案，每位使用者一次一個，其餘排隊等候。

| 狀態碼 | 情況 |
|---|---|
| `404` | `找不到這個檔案`：檔案不存在或不屬於自己 |
| `429` | `每位使用者最多同時有 8 個檔案等待處理，請等前面的檔案完成`：處理中與等待中的檔案合計已有 8 個 |
| `429` | `目前處理檔案的人較多，請稍後再試`：等待名額超過 120 秒 |

## GET /api/chat/files/{file_id}/pages/{page}

把自己的 PDF 對話檔案的第 `page` 頁（從 1 起算）轉成 PNG 回傳，`Cache-Control: private, no-store`。解析度為 120 dpi，最長邊不超過 2,000 像素。

| 狀態碼 | 情況 |
|---|---|
| `404` | `找不到這一頁`：不是 PDF，或頁碼超出範圍 |
| `404` | `找不到這個檔案`：檔案不存在或不屬於自己 |
| `429` | 名額與情況和 [`GET /api/chat/files/{file_id}/preview`](#get-apichatfilesfile_idpreview) 相同 |

## POST /api/chat/files/{file_id}/view-token

為自己的網頁檔（`.html`、`.htm`）取得預覽用的短效權杖。

**請求主體**：`{"run_scripts": false}`，必填；`true` 時以這個權杖開啟的網頁可以執行腳本，缺少時回傳 `422`

回應為 `{"token": "…", "expires_in": 300}`。其他格式回傳 `400` `只有網頁檔（.html）可以預覽成網頁`。權杖以 `TOOL_SECRETS_KEY` 加密，只對這個檔案、這位使用者與取得它的瀏覽器有效，5 分鐘後失效。

回應同時設定 HttpOnly Cookie `askmiao_file_viewer`（路徑 `/api/chat/files`，5 分鐘），開啟網頁檔時瀏覽器必須帶著它。`SameSite` 為 `Strict`，`COOKIE_SAMESITE=none` 時為 `None`；`Secure` 依 `COOKIE_SECURE`。

## GET /api/chat/files/{file_id}/view

以 `?token=` 開啟網頁檔，給前端的 `<iframe>` 使用（`sandbox` 屬性平時為空，允許腳本時為 `allow-scripts`），不需要 `Authorization` 標頭。

下列情況回傳 `403` `預覽連結無效或已過期，請重新開啟預覽`：

- 權杖無效、過期或屬於其他檔案，或帳號已停用。
- 缺少對應的 Cookie：權杖只在取得它的瀏覽器中有效。
- 請求的 `Sec-Fetch-Dest` 標頭是 `iframe` 以外的值，例如直接在分頁中開啟。瀏覽器只在經 HTTPS 或 localhost 使用時送出這個標頭；沒有這個標頭時不檢查開啟方式，連結在取得它的瀏覽器中都能開啟。

檔案已刪除或不是網頁檔時回傳 `404` `找不到這個檔案`。

回應為 `text/html`，一律轉成 UTF-8；無法辨識文字編碼時以 Windows-1252 解讀。其中的 `<link>`、`<iframe>` 與 `<frame>` 換成沒有作用的標籤。標頭為：

| 標頭 | 值 |
|---|---|
| `Content-Security-Policy` | `sandbox; script-src 'none'; default-src 'none'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:; base-uri 'none'; form-action 'none'; frame-ancestors 'self' <ALLOWED_ORIGINS>`；權杖允許腳本時，開頭改為 `sandbox allow-scripts; script-src 'unsafe-inline'` |
| `Cache-Control` | `private, no-store` |
| `Referrer-Policy` | `no-referrer` |
| `X-DNS-Prefetch-Control` | `off` |

- 網頁在獨立的 opaque origin 中顯示，讀不到 AskMiao 的 Cookie 與 `localStorage`，也不能送出表單或載入外部資源。
- 允許腳本時，CSP 擋得住 `fetch` 等連線，但擋不住 WebRTC，網頁仍可能把自己的內容傳到外部。
- 這個回應有 `frame-ancestors`，因此不帶 `X-Frame-Options: DENY`；其他回應照常帶。

## POST /api/chat/questions/{question_id}

回答代理模式中研究助理提出的問題。代理模式的模型呼叫 `ask_user` 時，`POST /api/chat/send` 的串流先送出 `question` 事件並暫停，等使用者以此端點回答，再送出 `question_resolved` 事件，見 [研究 Agent 與工具：代理模式](../agent.md#代理模式)。

**請求主體**：`{"answer": "國外出差"}`，最多 2,000 字元；前後空白會先去掉

**回應**：`200 OK` `{"question_id": "…", "answered": true}`

| 狀態碼 | 情況 |
|---|---|
| `404` | `找不到等待回答的問題，可能已逾時或已回答`：`question_id` 不存在、已回答、已逾時、是核准項目的編號，或不是由目前登入者發問的串流所建立 |
| `422` | 回答空白或超過 2,000 字元 |

- **誰能回答**：只有發問的使用者能回答，管理員也不能代為回答。問題與核准項目的編號不能互用。
- **逾時**：300 秒內沒有回答時，研究助理收到「使用者沒有回答」的結果，依現有資訊繼續並在回報中說明假設。
- **取消**：回答被停止或對話被刪除時，等待中的問題一併取消；用戶端只是中斷連線時問題繼續等待。
- **回答的內容**：以使用者的話交給模型，不包成不可信資料。使用者自己輸入的完整網址可以給 `web_fetch` 讀取，直接選模型列出的選項時則不算。
- **後端重啟**：等待中的問題存在後端行程的記憶體中，重啟後失效。

## GET、PUT /api/chat/instructions

讀取或設定自己的個人指示，只對自己的提問生效，兩種模式都接在系統提示詞之後。和 [組織指示](admin.md#組織指示) 衝突時以組織指示為準，見 [研究 Agent 與工具：長期指示](../agent.md#長期指示)。

- `GET`：`200 OK` `{"content": "…"}`，沒有設定時為空字串。
- `PUT`：主體 `{"content": "…"}`，最多 4,000 字元（超過回傳 `422`），前後空白會先去掉；空白內容表示清除。回傳儲存後的 `{"content": "…"}`；帳號在儲存前被刪除時回傳 `404` `這個帳號已不存在，沒有儲存個人指示`。
- 刪除帳號時一併刪除個人指示。