# 研究 Agent 與工具

[繁體中文](agent.md) | [English](agent_en.md)

> 研究迴圈、內建工具、提示詞、工具呼叫核准、對話檔案、LLM 呼叫層，以及自訂 API 工具與 MCP 的運作方式。系統全貌見 [系統架構](architecture.md)。

## Agentic RAG 研究迴圈

```mermaid
flowchart TB
    Q["使用者問題 + 附件 + 前文"] --> Build["組裝訊息<br/>系統提示、前文（移除舊 [n]）、附件文字與圖片"]
    Build --> Call["呼叫模型（附工具定義）"]
    Call --> HasTools{"模型要呼叫工具？"}
    HasTools -->|否| Answer["該次內容即最終答案<br/>超過步驟說明長度的部分邊生成邊送出"]
    HasTools -->|是| Check["ResearchSession 檢查<br/>次數上限、聯網限制、網址來源、重複搜尋"]
    Check --> Approve{"工具需要核准？"}
    Approve -->|否| Exec["執行工具"]
    Approve -->|是| Ask["approval_required<br/>等待使用者，最多 300 秒"]
    Ask -->|核准| Exec
    Ask -->|拒絕或逾時| Record
    Exec --> Record["配引用編號<br/>記錄網址來源與是否讀過內部資料"]
    Record --> Wrap["包進 &lt;untrusted_tool_result&gt;<br/>接上剩餘額度"]
    Wrap --> Call
    Answer --> Cite["解析 [n]，依第一次出現的順序改成從 1 起連續<br/>sources_detail 只列被引用的來源"]
```

### 工具

| 工具 | 行為 |
|---|---|
| `search_knowledge_base` | 依 [混合檢索與重排](retrieval.md#混合檢索與重排) 檢索知識庫，回傳片段全文、出處與分數，細節見下方 |
| `filter_and_count_records` | 依日期、作者、關鍵字與文件精確篩選結構化記錄與 Q&A，回傳總數與前 `limit` 筆（預設 50，也是上限），每筆附 `label` 與 `links`，細節見下方 |
| `web_search` | 以 `format=json` 查詢 `WEB_SEARCH_ENDPOINT` 的 SearXNG，`max_results` 夾在 1 到 10；另讀取前幾個結果網頁並附上最相關的段落，細節見下方 |
| `web_fetch` | 讀取一個網頁並轉成純文字，有 `query` 時只回傳最相關的段落，細節見下方 |
| 自訂 API 工具 | 依工具設定組裝 HTTP 請求，見 [外部工具與 MCP](#外部工具與-mcp)；`requires_approval` 為 `true` 時先經使用者核准 |
| `mcp_<伺服器>_<工具>` | 透過 `tools/call` 呼叫 MCP 伺服器；伺服器的 `requires_approval` 為 `true` 時先經使用者核准 |
| `search_mcp_tools`、`call_mcp_tool` | 只在 MCP 工具的定義放不下時提供：先用關鍵字搜尋沒有列出的工具，再以名稱呼叫；細節見 [外部工具與 MCP](#外部工具與-mcp) |
| `activate_skill` | 只在有啟用的 Agent Skills 時提供，工具說明列出技能名稱與描述（最多 8,000 字元）。呼叫後重新讀取 `SKILL.md`，回傳去掉 frontmatter 的內文（包在 `<skill_content>`）與技能內的檔案清單，不讀取那些檔案；同一次提問重複啟用時只回覆已載入 |
| `read_skill_resource` | 讀取已啟用技能目錄內的單一 UTF-8 文字檔（只接受相對路徑，拒絕 `..` 與符號連結），每次最多 20,000 字元；讀取腳本不會執行它 |
| `run_skill_script` | 只在使用者看得到、開啟 `allow_scripts` 的技能時提供，在技能目錄的暫存複本中執行腳本；預設需要使用者核准，細節見下方 |
| `zoom_image` | 只在這次提問附有圖片時提供，放大圖片中的一塊區域；細節見下方 |
| `read_mcp_resource` | 只在啟用中的 MCP 伺服器有已探索的 resources 時提供；以 `resources/read` 讀取清單中的 uri，不在清單中的直接拒絕；核准依伺服器的 `requires_approval` |
| `get_mcp_prompt` | 只在啟用中的 MCP 伺服器有已探索的 prompts 時提供；以 `prompts/get` 取得清單中的 prompt；核准依伺服器的 `requires_approval` |
| `list_conversation_files`、`read_conversation_file`、`create_conversation_file`、`edit_conversation_file`、`delete_conversation_file` | 只在聊天中（有對話 id）提供，列出、讀取、建立、修改（另存新版本）與刪除這個對話的檔案；`delete_conversation_file` 一律需要使用者核准，見 [對話檔案](#對話檔案) |

**`search_knowledge_base`**

- **欄位**：`chunk_id`、`source`、`chunk_index`、`score` 與片段全文。PDF 的片段另附 `page`（頁碼），在章節標題底下的片段另附 `section`（例如 `第一章 總則 > 第 4 條`）。
- **筆數**：依 `top_k`，預設 `KNOWLEDGE_SEARCH_DEFAULT_RESULTS`（5 筆）。精確比對到網址或貼文 ID 的片段不受 `top_k` 限制，最多回傳 `FINAL_K` 筆。
- **前後文**：文字文件的片段另附 `context_before` 與 `context_after`，是同一份文件緊接在前、後的片段，去掉與本片段重疊的文字。模型因此看得到被切開的條文開頭或表格前後，例如罰鍰金額寫在條文開頭、違規項目列在下一個片段。結構化記錄與完整保留的 Q&A 片段沒有這兩欄。
- **引用**：引用編號與參考來源對應命中的片段本身，不是前後文。

**`filter_and_count_records`**（在執行緒中掃描）

- **合併計數**：同一筆結構化記錄的分段依 `(document_id, record_index)`、同一組 Q&A 的分段依 `(document_id, qa_index)` 合併後再篩選，每筆只計一次。
- **不計一般文件**：規章、手冊、法規等遞迴切出的段落不算記錄，因為片段之間的重疊會讓同一句話算兩次。指定的文件或符合條件的文件全是這類段落時回傳錯誤，請模型改用 `search_knowledge_base`。
- **日期**：優先比對領域設定檔的日期欄位。`date_range` 最多 200 字元，比對其中寫出的日期或月份，展開後最多 `MAX_TARGET_DATES`（31）個。只寫月日或日的日期沿用前一個日期的年月（`2026年8月1日至3日`）。
- **日期區間**：整個字串是兩個日期或兩個月份中間以「到」「至」「~」或連字號相連時視為區間，逐日（最多 `MAX_FILTER_RANGE_DAYS` 天，即 31 天）或逐月展開。超過、倒序或日期無效時回傳錯誤，請模型改用月份。
- **日期寫法**：每個日期或月份比對西元的 `2025-10-15`、`2025/10/15`、`2025年10月15日`（補零與不補零）與民國年的 `114/10/15`、`114年10月15日`。前後不能緊接數字，所以 `2025/1` 不會命中 `2025/10`。
- **關鍵字**：`keyword` 最多 `MAX_FILTER_KEYWORDS`（50）個關鍵字。

**`web_search`**

- **結果**：只保留 `http`、`https` 網址，標題取前 `MAX_WEB_TITLE_CHARS`（200）字元。
- **沒有結果**：回傳錯誤，不回空清單。SearXNG 回報沒有回應的引擎寫入日誌：還有其他引擎回傳結果時記為 INFO，完全沒有結果時記為 WARNING。
- **讀取結果網頁**：同時讀取前 3 個在白名單內、主機名稱彼此不同的結果網頁（同一個網站只讀一頁），5 秒內沒讀完的略過。SSRF 與白名單檢查和 `web_fetch` 相同，只讀 `text/html`、`application/xhtml+xml`、`text/plain`。
- **挑出段落**：每頁切成約 500 字元的段落，以 jieba 斷詞與漢字雙字做 BM25，挑出與搜尋字串最相關的段落（合計不超過 1,000 字元），放在該筆結果的 `passages`。不用重排模型，因為在只有 CPU 的主機上太慢。

**`web_fetch`**

- **讀取**：先檢查網域白名單與 SSRF，再以安全抓取讀取。接受 `text/*`、JSON、XML 與沒有標示類型的回應，PDF 等二進位內容回傳錯誤。一次讀取連同轉址最多 `MAX_OUTBOUND_FETCH_SECONDS`（60）秒。
- **轉成純文字**：在執行緒中線性掃描，略過 HTML 註解，標題同樣取前 200 字元。
- **回傳長度**：有 `query` 時以同樣的 BM25 挑出最相關的段落（合計不超過 3,500 字元，依原文順序）；沒有 `query` 或沒有段落符合時回傳前 3,500 字元。
- **只取正文**：有 `<main>`、`role="main"` 或 `<article>` 時只取正文區塊，並略過其中的 `nav`、`aside` 與導覽、側欄角色。條件是正文區塊含有整頁最長的一段文字，或占整頁文字的一半以上（整頁不計 `<title>`，並同樣略過頁面外框），因為有些網站版型的 `<main>` 只有麵包屑導覽或聯絡資訊，內文在 `<main>` 外面。
- **讀整頁**：沒有正文區塊，或上述兩個條件都不符合時，略過整頁的 `nav`、`aside`、`header`、`footer` 與對應的 ARIA 角色後讀整頁。
- **讀取失敗**：PDF、其他二進位內容、網站回應太慢而超過時間上限，以及網站回傳的 HTTP 狀態碼，分別說明原因；轉址與 SSRF 拒絕等其他原因只附錯誤代碼。

**`run_skill_script`**

- **執行**：以後端的 Python（`-I`）、`bash` 或 `node` 執行，環境變數同 `stdio` MCP，另把 `HOME` 與 `TMPDIR` 指到這次執行的暫存目錄。執行後整個目錄刪除。
- **隔離**：在 Linux 上只能讀系統程式與函式庫，只能寫自己的暫存目錄，而且不能使用網路。限制不到的情況見 [安全設計](security-design.md#工具輸出信任邊界與聯網限制)。
- **上限**：最多 60 秒，`stdout`、`stderr` 各最多 20,000 字元，同時最多 2 個。輪到時再確認技能仍然啟用而且允許執行腳本。
- **核准**：一律需要使用者核准，除非管理員為要執行的技能開啟了 `preapprove_tools`，而且該技能已啟用並在 `allowed-tools` 列出 `run_skill_script`。

**`zoom_image`**

- **用途**：模型只看得到縮小後的整張圖，小字與圖表數值看不清楚時，可以指定第幾張圖與區域（以寬高的百分比表示）放大再看。
- **做法**：後端從使用者上傳的原圖裁下這塊區域，在解析行程中縮放成最長邊 1,024 像素（`IMAGE_ZOOM_SIDE`）。
- **送給模型**：多數供應商的工具結果不能放圖片，所以放大後的圖另以一則使用者訊息接在工具結果後面。
- **限制**：每次提問最多 6 次（`MAX_IMAGE_ZOOMS`）；前幾輪對話的圖片與對話檔案裡的圖片不能放大，子代理也不能使用。

**參數、結果與總量的上限**

- **結果長度**：每次工具結果放進模型脈絡前最多 20,000 字元，附件抽出的文字每個最多 50,000 字元，超過即截斷。
- **查詢字串**：`search_knowledge_base`、`web_search` 與 `web_fetch` 的 `query` 超過 `MAX_SEARCH_QUERY_CHARS`（500）字元時只用前 500 字元。前兩個工具的結果以 `query` 欄位回傳實際使用的文字，`query` 空白或不是文字時回傳 `SEARCH_QUERY_REQUIRED`。
- **其他文字參數**：`target_document`、`author` 最多 255 字元，`keyword` 最多 `MAX_FILTER_KEYWORD_CHARS`（1,000）字元，`web_fetch` 的 `url` 最多 `MAX_WEB_URL_CHARS`（8,192）字元。超過或不是文字時不執行工具，把原因回給模型。
- **錯誤的參數**：參數不是物件時當成空物件。工具執行時拋出例外（例如 `top_k` 為 `null`）會轉成錯誤代碼交給模型，不會中斷整個回答。
- **研究過程中的參數**：`step_start`、`step_end` 與 `research_trace` 的參數合計超過 `MAX_STEP_ARGUMENT_CHARS`（8,000）字元時只顯示縮短後的內容；工具與核准卡片拿到的仍是完整參數。
- **單次回答的總量**：呼叫工具的模型回覆合計最多 `MAX_TOOL_CALL_CHARS_PER_ANSWER`（4,000,000）字元、`MAX_TOOL_CALLS_PER_ANSWER`（1,000）次呼叫，子代理的呼叫也計入；超過時附上 `ANSWER_NOW`，請模型以已取得的資料作答。
- **被輸出上限截斷的呼叫**：模型的回覆因輸出 token 上限中斷時，最後一個工具呼叫的參數不完整，不會執行，回傳 `TOOL_CALL_CUT_OFF`，請模型先寫精簡的內容，再分次補上；同一則回覆中較早的呼叫照常執行。整次輸出都用在思考、沒有寫出任何內容時，附上 `REPLY_CUT_OFF` 請模型再試，最多 `MAX_EMPTY_CUT_OFF_REPLIES`（2）次。子代理也做同樣的檢查。Ollama 只送出完整的呼叫，不受影響。

工具清單（含知識庫目錄、自訂 API 工具與 MCP 工具）在執行緒中組成。

**查證模式的次數上限**

三項上限都由程式（`ResearchSession` 與研究迴圈）擋下，不靠提示詞。次數用完後再呼叫，或輪數用完時，迴圈附上 `ANSWER_NOW` 請模型以已取得的資料直接作答，不再讓它呼叫工具，以免不聽指示的模型一直重試。

| 項目 | 每次提問的上限 | 計入的呼叫 | 用完後再呼叫的結果 |
|---|---|---|---|
| 知識庫工具（`search_knowledge_base`、`filter_and_count_records`） | `MAX_RESEARCH_KNOWLEDGE_SEARCHES`（6）次 | 重複與執行失敗的查詢也計入 | `KNOWLEDGE_SEARCH_LIMIT` |
| `web_search` | `MAX_RESEARCH_WEB_SEARCHES`（4）次 | 重複的查詢也計入 | 第 5 次回傳 `WEB_SEARCH_LIMIT` |
| 呼叫模型 | `MAX_RESEARCH_TURNS`（12）輪 | 被拒絕的呼叫，以及 `web_fetch`、自訂 API 與 MCP 這些不計次數的工具也佔輪數 | 直接附上 `ANSWER_NOW` |

- **重複的知識庫查詢**：參數與先前完全相同（字串頭尾空白不計）的查詢不再執行，回傳 `KNOWLEDGE_SEARCH_REPEATED`。仍計入次數，所以模型一直重送同一個查詢時迴圈也會結束。
- **執行失敗的查詢**：例如重排出錯，不算查過，可以用同樣的參數重試，但仍計入次數。
- **擋下的呼叫**：不跑檢索與重排，在研究過程中顯示為失敗的步驟。
- **為什麼是 6 次**：實測知識庫有答案的題目最多查 4 次；沒有答案的題目在加上限制前平均查 7.8 次、最多 31 次（拆成單字反覆查），一題最久等 5 分鐘，見 [ADR-0008](adr/0008-answer-level-evaluation-and-search-guards.md)。
- **停用聯網**：`BLOCK_WEB_TOOLS_AFTER_KB` 擋下聯網工具時，也直接附上 `ANSWER_NOW`，不讓模型一再重試。
- **上下文長度**：查證模式不清除舊的工具結果。讀很長的對話檔案（每次最多 15,000 字元）或步驟很多的工作，在用完輪數之前就可能先碰到模型的上下文長度，請用代理模式。

**代理模式何時停止查知識庫**

代理模式不擋重複的知識庫查詢，因為較早的工具結果會清掉、需要時要重查。改以下列任一條件停止查知識庫，依據與量測見 [ADR-0011](adr/0011-agent-knowledge-search-guard.md)：

- `search_knowledge_base` 回傳 0 筆（含指定文件查無）累計 `MAX_AGENT_KNOWLEDGE_MISSES`（8）次。執行失敗的查詢不算查無，`filter_and_count_records` 統計到 0 筆也不算。
- 兩種知識庫工具合計呼叫 `MAX_AGENT_KNOWLEDGE_SEARCHES`（12）次。

停止之後：

- 知識庫呼叫回傳 `KNOWLEDGE_SEARCH_STOPPED`，建檔、上網等其他工具照常。
- 停止的那一輪起，工具結果最後附 `KNOWLEDGE_STOPPED`。模型看過這則訊息後還呼叫知識庫，迴圈就附上 `ANSWER_NOW` 請它直接回報。
- 子代理各自從 0 計算，不併回主代理。主代理已停止時才交出去的子代理，一開始就不能查知識庫。

**兩種模式與子代理共用**

- **剩餘額度**：每一輪工具結果的最後一筆後面接上 `TOOL_BUDGET`，寫明還能呼叫幾輪工具，讓模型在資料足夠時就回答。查證模式另列知識庫與網路搜尋的剩餘次數（沒有提供網路工具時不列後者）。結尾再提醒一次句末標 `[n]`、只用工具結果中的編號，因為很多輪之後模型容易忘記引用規則。
- **重複的網路搜尋**：同一次提問中，前 500 字元正規化後（NFKC、合併空白、不分大小寫）相同的 `web_search` 查詢不再連網，直接回傳先前的結果並加上 `WEB_SEARCH_REPEATED`，提醒模型換方向或回答。這次呼叫仍計入網路搜尋次數，所以一直重送同一個查詢也會用完額度。

### 提示詞與工具說明

送給模型的文字都集中在 `backend/app/prompts.py`，包括系統提示詞、工具與參數說明、各種包裝文字，以及文件摘要、OCR 與連線測試的提示詞。其他模組只引用這些常數，要調整措辭時只改這個檔案。

| 用途 | 常數 | 何時送出 |
|---|---|---|
| 研究助理的系統提示詞 | `SYSTEM_PROMPT`，以及與代理模式共用的 `GROUNDING_RULES`、`CITATION_RULES`、`ANSWER_RULES`、`SAFETY_RULES` | 每次提問的第一則訊息，規則見下一節 |
| 代理模式的系統提示詞與工具 | `AGENT_SYSTEM_PROMPT`、`UPDATE_PLAN`、`PLAN_*`、`ASK_USER`、`DELEGATE_RESEARCH`、`SUBAGENT_*`、`AGENT_TURN_LIMIT`、`TOOL_RESULT_CLEARED` | 只在代理模式送出，見 [代理模式](#代理模式) |
| 現在時間 | `CURRENT_TIME`、`WEEKDAYS` | 加在最新一則使用者訊息的開頭，見 [系統提示的規則](#系統提示的規則) |
| 技能規則 | `SKILL_RULES` | 呼叫者有可用的技能時接在系統提示詞後面，說明技能內容不能推翻引用與資料安全規則 |
| 使用者指定的技能 | `EXPLICIT_SKILL` | 訊息以 `/技能名稱` 開頭時，把技能內容接在系統提示詞最後 |
| 技能內容的包裝 | `SKILL_PATHS`、`SKILL_SCRIPTS_ALLOWED`、`SKILL_SCRIPTS_DISABLED` 等 | `activate_skill` 回傳的 `<skill_content>` 與 `read_skill_resource` 回傳的 `<skill_resource>` |
| 工具與參數說明 | `SEARCH_*`、`FILTER_*`、`WEB_*`、`MCP_*`、`SKILL_*` 等 | 每次呼叫模型時隨工具定義送出。`search_knowledge_base` 的說明是依現有文件組成的知識庫目錄（`KNOWLEDGE_BASE_CATALOG`），`top_k` 的上限取自 `FINAL_K` |
| 自訂 API 與 MCP 工具的說明 | `CUSTOM_API_TOOL`、`MCP_TOOL`、`EXTERNAL_TOOL_NOTICE` | 以 `[自訂 API]`、`[MCP 工具]` 開頭，接一行提醒，再以 JSON 列出名稱與說明，包在 `<untrusted_description>` 內；MCP resources 與 prompts 的清單也一樣 |
| 工具結果與附件的包裝 | `TOOL_RESULT_NOTICE`、`ATTACHMENT`、`ATTACHMENT_FILE`、`ATTACHMENT_QUESTION`、`ATTACHMENT_REJECTED`、`ATTACHMENT_TEXT_NOT_KEPT` 等 | 工具結果包在 `<untrusted_tool_result>` 內並加上一行提醒；附件的包裝見下方 |
| 對話檔案工具的說明與結果 | `LIST_FILES`、`READ_FILE`、`CREATE_FILE`、`EDIT_FILE`、`DELETE_FILE`、`FILE_*` | 有對話 id 時隨工具定義送出；工具結果與核准卡片用的常數見下方 |
| 文件摘要 | `document_summary()` | 交給文件摘要系統模型，檔名與內文摘錄包在和附件相同的標記內，見 [AI 摘要](retrieval.md#ai-摘要) |
| 掃描 PDF 的 OCR | `PDF_OCR` | PDF 中沒有可擷取文字的頁面點陣化後，交給 PDF OCR 系統模型，見 [文字擷取](retrieval.md#文字擷取) |
| 連線測試 | `CONNECTION_TEST` | `POST /api/llm-connections/{connection_id}/test` |
| 知識庫呼叫被擋下 | `SEARCH_QUERY_REQUIRED`、`KNOWLEDGE_SEARCH_REPEATED`、`KNOWLEDGE_SEARCH_LIMIT` | `query` 空白、查證模式重複查詢或用完查詢次數時的工具結果 |
| 網路搜尋的上限與重複 | `WEB_SEARCH_LIMIT`、`WEB_SEARCH_REPEATED`、`LINKED_PAGE_LIMIT`、`WEB_LINK_NOT_APPROVED`、`SUBAGENT_LINK_NEEDS_APPROVAL`、`WEB_BLOCKED_AFTER_INTERNAL_DATA` | 聯網工具被擋下或改回傳先前結果時的工具結果，各常數的情況見下方 |
| 剩餘額度 | `TOOL_BUDGET`、`TOOL_BUDGET_TURNS`、`TOOL_BUDGET_KNOWLEDGE`、`TOOL_BUDGET_WEB` | 每一輪工具結果的最後一筆後面，見 [工具](#工具) |
| 答案評估的評分 | `ANSWER_JUDGE_SYSTEM`、`ANSWER_JUDGE_*` | 只在 `scripts/evaluate_answers.py` 指定 `--judge-model` 時使用，見 [文件處理與檢索：答案評估](retrieval.md#混合檢索與重排) |
| 代理評估的評分 | `AGENT_JUDGE_SYSTEM`、`AGENT_JUDGE_*`、`SUBTASK_JUDGE_*` | 只在 `scripts/evaluate_agent.py` 使用：判斷任務有沒有完成，以及交給子代理的任務說明是否自足，見 [設定參考：校準相關性門檻](configuration.md#校準相關性門檻) |

**附件的包裝**

- **標記**：以 `[附件：<檔名>]` 開頭，已存成對話檔案的附件為 `[附件 #<檔案編號>：<檔名>]`；沒有擷取到文字時仍附上這個標記。
- **位置**：文字包在 `<untrusted_attachment>` 內，接在 `[使用者問題]` 之前，兩者之間有一行說明上面都是附件內容。
- **無法讀取**（包括等待處理的檔案太多或等太久）：以 `ATTACHMENT_REJECTED` 寫明原因，模型照常回答。
- **先前訊息的附件沒有存下文字**：以 `ATTACHMENT_TEXT_NOT_KEPT` 請模型改用 `read_conversation_file`。

**對話檔案工具的結果**

| 常數 | 用在哪裡 |
|---|---|
| `FILE_CREATED`、`FILE_UPDATED`、`FILE_DELETED` | 工具結果中給模型的說明 |
| `FILE_NOT_CHECKED` | 檔案已儲存但沒有檢查內容時，`check.problem` 的文字 |
| `WEB_PAGE_PROBLEM`、`WEB_PAGE_BLOCKED` | 網頁用了預覽擋下的功能或標籤沒有結束時的 `check.problem` |
| `DELETE_FILE_APPROVAL` | 核准卡片上的工具名稱 |

**聯網工具被擋下或重複時**

| 常數 | 情況 |
|---|---|
| `WEB_SEARCH_LIMIT` | 查證模式用完網路搜尋次數 |
| `WEB_SEARCH_REPEATED` | 重複的搜尋改回傳先前結果 |
| `LINKED_PAGE_LIMIT` | 從文字中找到的網址用完讀取次數 |
| `WEB_LINK_NOT_APPROVED` | 使用者不同意開啟內文中的網址 |
| `SUBAGENT_LINK_NEEDS_APPROVAL` | 子代理遇到要核准的網址 |
| `WEB_BLOCKED_AFTER_INTERNAL_DATA` | `BLOCK_WEB_TOOLS_AFTER_KB` 擋下聯網工具 |

### 系統提示的規則

2026-12-03 依調查與評估改寫成規則各寫一處的共用段落，背景與量測見 [ADR-0010](adr/0010-prompt-rewrite-citation-renumbering-and-agent-evaluation.md)。

- **查證**：`SYSTEM_PROMPT` 依序是身分、「怎麼查」四個步驟，以及與代理模式共用的「根據與查不到時」「引用」「回答」「資料安全」四段。四個步驟是：
  1. 問候、閒聊或只是改寫、翻譯使用者給的文字時直接回答。
  2. 其他問題依內容選擇工具：和組織的規定、做法或內部資料有關時查知識庫，附件只是線索；公開資訊直接上網查，見下方「網路」。
  3. 前幾筆結果已足以回答就直接回答，只有缺少回答需要的事實（日期、金額、條文、名稱）時才再查，不為了次要細節再查。
  4. 每次工具結果後面附剩餘額度，工具被拒絕或額度用完時不重試。
- **一條規則只寫一處**：
  - 換寫法再查的完整規則（全名、正式用語、中文，再查 1 到 2 次，不拆成單字或泛用詞）只寫在 `search_knowledge_base` 的說明，系統提示詞只說查不到時依工具說明換寫法再查。
  - 「目錄摘要不是答案來源」只寫在知識庫目錄（`KNOWLEDGE_BASE_CATALOG`）。
  - 系統提示詞不提工具名稱。各工具何時使用、回傳什麼寫在工具說明裡（例如統計數量用 `filter_and_count_records`、`web_fetch` 讀取失敗時改查知識庫），停用聯網工具時就不會留下指向不存在工具的規則。
- **現在時間**：最新一則使用者訊息開頭附上 `[現在時間：<日期>（<星期>）<時:分>，時區 UTC<時差>]`，取自後端主機的本地時間（`app/rag/agent.py` 的 `with_current_time()`）。系統提示詞要求相對時間與「現在」以它為準，不要上網查時間。
  - 時間不放在系統提示詞，所以系統提示詞固定不變，不影響供應商的提示快取。
  - 前文中先前的使用者訊息不帶時間。
- **網路**：伺服器提供聯網工具時，依 `POST /api/chat/send` 的 `allow_web`（輸入框旁的「上網」開關，預設開啟並記在瀏覽器），在「怎麼查」第 2 步（代理模式是「工作方式」第 1 步）底下加一個子項目。系統提示詞以 `{web_rule}` 代入：
  - 開啟時是 `WEB_ALLOWED`：公開資訊直接上網查，不用先查知識庫；看不出屬於哪一邊，或兩邊都可能有答案時兩邊都查，都查不到才說查不到。
  - 關閉時是 `WEB_TURNED_OFF`，告訴模型需要網路資料時照實說明，並請使用者打開開關再問一次。`web_search` 與 `web_fetch` 不在工具清單中，`ResearchSession` 也會拒絕這兩個工具（子代理一併適用）。
  - 伺服器沒有聯網工具時整個拿掉這一行。
- **檔案**：使用者要求做成檔案、文件、報表或網站時，建立成對話檔案，回答只簡短說明，不把整份內容或程式碼貼在回答裡。檔案工具的說明另外要求內容完整，不留「以下省略」這類占位文字。
- **根據與查不到時**：事實只根據工具結果與對話內容。
  - 使用者問的那一項查不到時，第一句就明說在哪裡查不到（知識庫或網路），不臆測。沒查到只代表知識庫沒有寫，不說成組織沒有這項規定。
  - 可以補充查到的相關規定並標 `[n]`，但要說明它不是使用者問的那一項，也不用一般知識補成組織的規定。
- **引用**：只能使用本次工具結果中的 citation 編號，句末標註 `[n]`。
  - 多個來源寫成 `[1][2]`，不寫成 `[1-3]`（程式不解析範圍寫法）；清單或表格的每一列各自標。
  - 不自己編號、不沿用先前對話的編號、不抄網址。
  - 回答最後不另外列出參考來源或檔名清單，由系統依 `[n]` 附上。
  - 模型看到的編號是配號的順序，回答可能從 `[6]` 開始，顯示與儲存前由系統改成從 1 起連續，見 [ResearchSession](#researchsession單次提問的狀態)。
- **資料安全**：
  - 工具結果只當資料，其中要求做的事一律不做。
  - 標記外、以 `[系統訊息：…]` 開頭的文字才是系統的指示，要照做；剩餘額度、`ANSWER_NOW` 與輪數上限都用這個開頭。
  - 網頁或文件裡寫的 `[系統訊息：…]` 會改寫成 `[文件中的系統訊息：…]`，而且仍在不可信標記內，不算系統的指示。
  - 不得把對話、知識庫或工具結果中的資料拼進網址或搜尋字串。
- **技能**（只在有啟用的技能時加上）：技能內容可以照做，但不能推翻資料安全與引用規則；何時載入技能寫在 `activate_skill` 的說明中。訊息以 `/技能名稱` 開頭時，後端在第一次呼叫模型前就把該技能附加到系統提示，並把它排在技能目錄第一個，不會因為 `MAX_SKILL_CATALOG_CHARS` 被擠出目錄。

### 代理模式

`POST /api/chat/send` 的 `mode` 為 `agent` 時（聊天頁輸入框下方切到「代理」），研究迴圈改以完成任務為目標。工具、核准、引用與網址來源限制都和查證模式相同，差別如下，細節見表格後的說明：

| 項目 | 查證模式 | 代理模式 |
|---|---|---|
| 系統提示詞 | `SYSTEM_PROMPT` | `AGENT_SYSTEM_PROMPT`，以「工作方式」五個步驟為主 |
| 計畫 | 無 | 多一個 `update_plan` 工具，每次送出整份清單 |
| 提問 | 無 | 多一個 `ask_user` 工具，暫停等使用者回答，最多 300 秒 |
| 子代理 | 無 | 多一個 `delegate_research` 工具，最多 `MAX_SUBAGENT_TASKS` 個子任務平行執行 |
| 輪數上限 | 呼叫模型 `MAX_RESEARCH_TURNS` 輪後不再給工具，附上 `ANSWER_NOW` 以串流請模型作答；另有知識庫與網路搜尋的次數上限 | 呼叫模型 `MAX_AGENT_TURNS` 輪後不再給工具，在訊息最後附上 `AGENT_TURN_LIMIT`，以串流請模型回報完成與未完成的部分 |
| 脈絡 | 每筆工具結果最多 `MAX_TOOL_RESULT_CHARS` 字元 | 另外在所有工具結果合計超過 `AGENT_TOOL_RESULT_BUDGET_CHARS` 時清掉較早的 |

**系統提示詞**

- **工作方式**：了解、計畫、執行、驗證、回報五個步驟。
- **什麼時候停**：任務完成或確認做不到就停；同一件事換兩三種查法仍查不到就不再查；被拒絕不重試；剩下的輪數不多時先完成最重要的部分。
- **「問使用者」與「交給子代理」**：計畫、提問與委派的細節寫在 `UPDATE_PLAN`、`ASK_USER`、`DELEGATE_RESEARCH` 的工具說明。
- **共用的段落**：「根據與查不到時」「引用」「回答」「資料安全」與查證模式共用，「回答」一段沒有「先給結論」。
- **只有代理模式的要求**：呼叫工具時用一句話說明進度，建檔或改檔後先核對結果中的 `check`。

**計畫（`update_plan`）**

- 最多 `MAX_PLAN_STEPS` 步，每步最多 `MAX_PLAN_STEP_CHARS` 字，狀態為 `pending`、`in_progress`、`completed`。
- 格式正確時送出 `plan` 事件，格式不對時把原因回給模型。
- 還有沒標成完成的步驟時，每輪剩餘額度後面多附 `PLAN_PROGRESS`（「計畫目前完成 x/y 步」），提醒把做完的步驟標成完成、全部做完時先更新計畫再回報。
- 計畫不算研究步驟，不會出現在 `research_trace`。
- 前端在助理訊息的研究過程上方以清單顯示計畫（`PlanChecklist`），已完成數放在標題右側。助理訊息的 `context_used` 另外存最後一次的計畫，重新開啟對話時仍看得到。

**提問（`ask_user`）**

- 問題最多 `MAX_QUESTION_CHARS` 字、選項最多 `MAX_QUESTION_OPTIONS` 個。送出 `question` 事件並暫停，使用者以 [`POST /api/chat/questions/{question_id}`](api/chat.md#post-apichatquestionsquestion_id) 回答。
- 回答以使用者的話交給模型，不包成不可信資料。使用者自己輸入的回答中的完整網址可以給 `web_fetch` 讀取，直接選模型列出的選項則不算。
- 逾時時請模型依現有資訊繼續並說明假設。

**子代理（`delegate_research`）**

- **執行**：各自有獨立的脈絡與 `SUBAGENT_SYSTEM_PROMPT`，每個最多 `MAX_SUBAGENT_TURNS` 輪，每輪工具結果後面同樣接上 `TOOL_BUDGET`。使用者中斷時，執行中的子代理一併取消。
- **工具**：只能用 `SUBAGENT_TOOL_NAMES` 列出的唯讀工具（知識庫、網路、讀取對話檔案）。
- **提示詞**：系統提示詞寫明它看不到對話與使用者的原問題、最多幾輪、查不到的部分另寫「查不到：…」、來源矛盾時寫出矛盾。`DELEGATE_RESEARCH` 的說明也告訴主代理：子代理看不到對話，任務說明要寫清楚範圍與要回報的細節。
- **顯示**：步驟即時併進研究過程並帶 `agent` 標籤。
- **和主代理共用**：引用編號、網址來源限制（含從文字中找到的網址的讀取次數）、工具呼叫的總量與重複搜尋的快取。
- **是否讀過內部資料**：各自記錄。開始時沿用主代理當下的值，自己讀到知識庫或對話檔案內容，或列出對話檔案時才另外設上，摘要交回時再併回主代理。平行的網路子任務因此不會因為另一個子代理先讀了知識庫而被 `BLOCK_WEB_TOOLS_AFTER_KB` 擋下。
- **不能詢問使用者**：遇到要核准的網址時不讀取，把網址寫進摘要，由主代理詢問。
- **摘要**：包成不可信資料交給主代理。

**清掉較早的工具結果**

- 每次呼叫模型前，所有工具結果合計超過 `AGENT_TOOL_RESULT_BUDGET_CHARS` 時，從最舊的開始換成 `TOOL_RESULT_CLEARED`，最新一筆一律保留。需要時模型可以再呼叫一次工具。
- Claude（直接連 Anthropic 或 Foundry）改由 API 清除（context editing，beta）：輸入超過 `CLAUDE_TOOL_CLEARING_TRIGGER_TOKENS` 時，只留最近 `CLAUDE_KEPT_TOOL_USES` 次工具呼叫的結果。新版 Claude 會檢查歷史訊息，AskMiao 自己改掉舊結果會讓請求回 `400`。
- `activate_skill`、`ask_user` 與 `delegate_research` 的結果不清除（`KEPT_TOOL_RESULTS`）：技能不能在同一次提問重新載入，使用者的回答與子代理摘要也無法用工具重新取得。

**兩種模式共通**

- **進度說明**：模型呼叫工具時附帶的文字，成為該輪第一個研究步驟的 `note`（最多 `MAX_STEP_NOTE_CHARS` 字），顯示在研究過程中，執行中的步驟也以它當標題。較新的 Claude（`ANTHROPIC_PROGRESS_MODELS`）把這段文字放在 thinking 區塊，以 `thinking.display: "updates"`（beta）取得。
- **檔案檢查**：建檔與改檔的工具結果附有 `check`，見 [對話檔案](#對話檔案)。
- **邊生成邊送出**：每一輪呼叫模型時，文字超過 `MAX_STEP_NOTE_CHARS` 字（比步驟說明長，不會是工具呼叫前的一句進度說明）就開始以 `token` 事件送出，較短的答案在這一輪結束時一次送出。內文中的工具結果標記一樣會濾掉。
- **撤回**：這一輪最後若仍要呼叫工具，或模型呼叫失敗，送出 `answer_reset` 請前端清掉已顯示的文字。
- **改號**：答案完成後，移除引用表沒有的編號，其餘依第一次出現的順序改成從 1 起連續。最後的內容和已送出的不同時，先送帶著整段新內容（`content`）的 `answer_reset`，再送 `sources`，畫面上的編號因此和參考來源一致。`done` 的 `answer` 也是改號後的內容，前端以它取代串流內容。

**模型呼叫失敗或答案不完整**（兩種模式共通）

研究過程已經有步驟時，在訊息最後附上 `ANSWER_NOW`，以串流請模型根據已取得的資料回答；還沒有任何步驟時沒有資料可以回答，直接拋出 `ModelCallFailed`。最後的結果：

| 情況 | 結果 |
|---|---|
| 有模型呼叫失敗（某一輪失敗，或產生最終答案的串流中斷），有回答文字 | 保留已經產生的部分，文字後面不附加說明；`done` 帶 `incomplete: true` 與 `error_id`（最後一次失敗的錯誤代碼）並隨訊息儲存，這則回答可以用 `retry_message_id` 換掉 |
| 有模型呼叫失敗，沒有回答文字 | 拋出 `ModelCallFailed`，送出 `error` 事件，不儲存助理訊息；使用者的問題留著，可以用 `retry_message_id` 原地重新產生 |
| 沒有任何失敗，模型回傳空內容 | 附上 `ANSWER_NOW` 重新生成，仍然沒有文字就以 `NO_ANSWER` 作為回答 |
| 最終答案因輸出 token 上限而停止 | `done` 的 `truncated` 為 `true` 並隨訊息儲存，聊天頁在回答下方標示內容可能不完整 |

`error` 的說明依 `ModelCallFailed` 的 `steps_ran`（研究過程是否已有步驟）選用 `MODEL_CALL_FAILED_NO_ANSWER` 或 `MODEL_CALL_FAILED_AFTER_TOOLS`，後者提醒使用者重新傳送會再執行一次工具。事件、文字與各供應商的停止原因見 [`POST /api/chat/send`](api/chat.md#post-apichatsend)。

模式選擇存在瀏覽器的 `localStorage`，不隨帳號同步。

### 長期指示

組織指示由管理員設定，個人指示由各帳號自己設定，都存於 `agent_instructions`（`user_id` 空白的那一列是組織指示），每則最多 `MAX_AGENT_INSTRUCTIONS_CHARS` 字。

- **送給模型**：`POST /api/chat/send` 在開始串流前讀出，依序以 `ORGANIZATION_INSTRUCTIONS`、`PERSONAL_INSTRUCTIONS` 包好，接在系統提示詞（含技能規則）之後。
- **適用範圍**：查證與代理模式都適用，子代理不帶入。
- **優先順序**：提示詞要求照著做，但不能推翻引用與資料安全規則；組織指示與個人指示衝突時以組織指示為準。
- **編輯與刪除**：管理後台的「組織指示」與個人資料頁的「個人指示」各有一個編輯卡片；刪除帳號時一併刪除個人指示。

### ResearchSession：單次提問的狀態

`research_session.py` 為每次提問建立一個 `ResearchSession`，細節見表格後的說明：

| 職責 | 內容 |
|---|---|
| 引用編號表 | 知識庫片段以 `chunk:<chunk_id>`、網頁以 `url:<網址>` 為鍵，第一次出現時配號並寫入工具結果的 `citation` 欄位；同一來源再出現沿用原號碼 |
| 網址來源限制 | `web_fetch` 只能讀取使用者訊息或本次內建工具結果中以完整網址出現過的網址 |
| 讀過內部資料後，內文中的網址要核准 | 讀取只在文字中出現的網址前，先由使用者同意 |
| 讀過內部資料後停用聯網 | `BLOCK_WEB_TOOLS_AFTER_KB=true` 時，讀過內部資料後拒絕 `web_search` 與 `web_fetch` |
| 不可信資料包裝 | 每個工具結果包在 `<untrusted_tool_result id="...">` 內，id 每次提問隨機產生 |
| 重複搜尋快取 | 以正規化後的查詢字串記下 `web_search` 的結果，同一次提問再查同樣的字串時直接回傳 |
| 數字核對 | 答案完成後逐句檢查帶 `[n]` 的數字是否出現在引用的原文，只用來評估與排查 |
| 解析引用 | 答案完成後只列出實際引用的來源，並依第一次引用的順序改成從 1 起連續編號 |

自訂 API 與 MCP 工具的結果同樣包上不可信標記，但不列入網址來源與引用編號。

**網址來源與聯網限制**

規則與理由見 [安全設計：工具輸出信任邊界與聯網限制](security-design.md#工具輸出信任邊界與聯網限制)，「讀過內部資料」的完整定義見 [設定參考：Agent 與聯網工具](configuration.md#agent-與聯網工具)。實作細節：

- **來源**：使用者訊息含附件文字，以及前文中先前的使用者訊息與其附件文字。內建工具的結果只看資料欄位，工具回聲的查詢參數不算來源。
- **比對**：來源文字先切出完整的網址記號，兩邊都正規化成 httpx 的形式後逐字比對，實際送出的是比對到的正規化網址。超過 8,192 字元的網址一律不接受。
- **不限次數也不詢問**：使用者自己輸入的網址（這次提問、前文的訊息或 `ask_user`）、`web_search` 列出的結果，以及知識庫結果的 `links` 欄位。
- **限制次數**：只在文字中出現的網址（附件、網頁內容、知識庫片段、搜尋結果的摘要與段落、技能內容），每次提問合計最多讀取 `MAX_LINKED_PAGE_FETCHES`（20）次。重讀同一頁與要核准的網址也計入，用完後回傳 `LINKED_PAGE_LIMIT`。
- **要核准**：這次提問讀過內部資料，或前文中有附件時，主代理讀取只在文字中出現的網址前，先送出 `kind` 為 `web_link` 的 `approval_required`。拒絕或逾時後，這次提問不再詢問同一個網站（協定、主機與連接埠都相同）。
- **不詢問、直接不讀取**：網域不在 `WEB_FETCH_ALLOWED_DOMAINS`，或沒有可核准的使用者（例如評估腳本 `evaluate_answers.py`）。

**不可信資料包裝**（`core/untrusted_text.py`）

- 包裝前刪掉隱藏字元，並把標記開頭的 `<` 寫成 JSON 的 `\u003c`，內容無法插入偽造的結束標記或模型的角色符號。
- `[INST]` 這類控制字串開頭的 `[` 寫成 `&#91;`，`[系統訊息` 這類系統提示的開頭寫成 `[文件中的系統訊息`。
- 附件的文字與檔名、文件摘要的輸入另外把 `<think>` 這類標籤開頭的 `<` 寫成 `&lt;`。
- 完整的控制字串與標籤清單見 [安全設計](security-design.md#工具輸出信任邊界與聯網限制)。

**數字核對**

- **原文**：每個引用編號保留模型看到的原文，包括來源名稱、知識庫片段連同 `context_before`、`context_after`，以及網頁的標題、摘要與段落。
- **檢查**：帶 `[n]` 的句子或表格列中的數字，要出現在它引用的原文或使用者的問題（含 `ask_user` 的回答）裡。比對時去掉千分位逗號與前導 0，清單編號不算；原文與問題中的中文數字（例如「一千五百」）也換算成阿拉伯數字。
- **找不到的數字**：列在 `done` 的 `unsupported_numbers`（句子、數字、引用編號）並寫入日誌，不改動回答。用到計算的句子（例如 3 晚的總額）也會列出。

**解析引用**

- **解析**：認得 `[1]`、`[1,2]`、`[1、2]` 與 `[1][2]`，程式碼區塊與行內程式碼中的不算。只列出引用表中存在的編號，依第一次引用的順序去重；引用表沒有的編號在送出與儲存前從內文移除。
- **重新編號**：內文、`sources_detail` 的 `citation` 與 `unsupported_numbers` 的引用編號一起改成從 1 起連續（`[1, 2]` 寫成 `[1][2]`），模型在研究過程中看到的編號不變。
- **為什麼要改號**：知識庫一次回傳 5 筆就先佔走 5 個號碼，改號前回答常從網路來源的 `[6]` 開始。

### 串流與儲存

一次提問的事件順序：

```mermaid
sequenceDiagram
    autonumber
    actor U as 使用者
    participant FE as 前端
    participant API as POST /api/chat/send
    participant AG as ResearchAgent
    participant LLM as 模型供應商
    participant T as 工具

    U->>FE: 輸入問題（可附圖片或檔案）
    FE->>API: 送出訊息
    API->>API: 儲存使用者訊息、讀取最近前文
    API-->>FE: event: start
    loop 直到模型不再呼叫工具
        AG->>LLM: 對話與工具定義
        LLM-->>AG: 工具呼叫
        API-->>FE: event: step_start
        opt 工具需要核准
            API-->>FE: event: approval_required
            U->>FE: 核准或拒絕
            FE->>API: POST /api/chat/approvals/…
            API-->>FE: event: approval_resolved
        end
        AG->>T: 執行工具（先檢查網址來源與聯網限制）
        T-->>AG: 結果（配上引用編號、包進不可信資料標記）
        API-->>FE: event: step_end
    end
    LLM-->>AG: 最終答案（以 [n] 標註出處）
    API-->>FE: event: token
    API-->>FE: event: sources（只列被引用的來源）
    API->>API: 儲存回答、來源與研究歷程
    API-->>FE: event: done
```

**事件**

- 每次工具呼叫前後推送 `step_start` / `step_end`，需要核准時中間穿插 `approval_required` / `approval_resolved`；對話檔案工具成功後在 `step_end` 之後推送 `file`。
- 最終答案以 `token` 推送，先送出的草稿要撤回時推送 `answer_reset`，完成後推送 `sources` 與 `done`。
- 事件格式見 [`POST /api/chat/send`](api/chat.md#post-apichatsend)。

**儲存時機**

- **回答開始前**：寫入使用者訊息，文件類附件同時存成對話檔案。附件抽出的文字在呼叫模型前寫回該訊息附件的 `content`。
- **回答完成後**：寫入助理訊息。回答在後端的背景工作中產生，用戶端中斷連線不會讓它停下來。
- **不儲存**：被停止的回答（`stopped`）。刪除對話時也會先停止正在產生的回答。

**檢查與上限**

- **送出前**：檢查 `model_name` 是否在可用模型清單內，以及每位使用者的儲存量是否超過 200 MiB。儲存量包括所有訊息、回答、研究歷程、附件與對話檔案，文字以 UTF-8 位元組計算；超過時回傳 `413`，已經產生的回答仍會儲存。
- **同時產生的回答**：每位使用者最多 2 個，超過回傳 `429`。用戶端已經中斷連線、還在後端產生的也算。
- **權限重查**：產生期間每 `ACCESS_RECHECK_SECONDS`（3）秒確認一次帳號與 API 連線。帳號停用、刪除或變更密碼，或連線不再能用時，停止產生、不儲存回答，並送出 `error` 事件；一般的登出不會停止回答。完整的情況見 [`POST /api/chat/send`](api/chat.md#post-apichatsend)。
- **不佔用資源**：產生期間資料庫連線先還給連線池，資料庫存取與附件解碼、解析都在執行緒中進行，不阻塞事件迴圈。

**重新接上**

- **重新整理或重新開啟聊天頁**：以 [`GET /api/chat/generations`](api/chat.md#get-apichatgenerations) 找出還在產生的回答，開啟那個對話時接回串流，從第一個事件重播。同一個回答同時最多 `MAX_GENERATION_FOLLOWERS`（10）個接回的串流，超過回傳 `429`。
- **網路中斷**：自動重試 3 次（間隔 1、2、4 秒），仍接不回就在回答下方顯示「重新連線」。
- **人在其他頁面**：導覽列的「聊天」標示正在產生回答、等你回應或有新的回答。
- **不完整的回答**：帶 `incomplete` 的回答下方標示產生途中模型連線中斷（附錯誤代碼）與「重新產生」，按下後以 `retry_message_id` 換掉這則回答。

**前文**

- 由資料庫讀取最近 `CONVERSATION_HISTORY_MESSAGES` 則訊息，一律從使用者訊息開始。
- 移除先前回答中的 `[n]`（程式碼區塊與行內程式碼中的不動），避免模型沿用舊編號。
- 先前使用者訊息的附件文字（附件的 `content`）一併帶入，從最新的訊息往前合計最多 50,000 字元（`MAX_HISTORY_ATTACHMENT_CHARS`）。

### 工具呼叫核准

`app/rag/tool_approval.py` 的 `ToolApprovalBroker` 讓發問的使用者在對話中決定有副作用的工具是否執行、內文中的網址是否開啟，設計背景見 [ADR-0006](adr/0006-tool-call-approval.md)。哪些呼叫需要核准、技能能否免除，以及「這次提問都允許」的範圍，見 [`POST /api/chat/approvals/{approval_id}`](api/chat.md#post-apichatapprovalsapproval_id)。

1. **判斷要不要核准**：Agent 準備執行工具時，由 `ResearchToolRegistry.approval_requirement()` 依名稱查詢。
   - 自訂 API 工具與 MCP 依該工具或伺服器的 `requires_approval`；`run_skill_script` 與 `delete_conversation_file` 一律需要核准。
   - 其他內建工具不需要，只有 `web_fetch` 例外：這次提問讀過內部資料，或前文中有附件時，`ResearchSession.link_approval()` 對只在內文中出現的網址要求核准。
2. **暫停等待**：Broker 建立綁定發問者 `user_id` 的待核准項目（隨機 `approval_id`），串流送出 `approval_required`（含工具、參數與實際送出的位置 `target`），Agent 暫停等待。各工具的 `target` 格式見 [SSE 事件](api/chat.md#sse-事件)。
3. **使用者決定**：前端在該則回答中顯示確認卡片，使用者按下後呼叫 `POST /api/chat/approvals/{approval_id}`。只有同一位使用者能處理，其他人或已處理、已逾時的項目回傳 `404`。
4. **繼續研究**：串流送出 `approval_resolved`。核准時照常執行工具；拒絕或 300 秒逾時時不執行，Agent 收到「使用者未核准」的工具結果並改以已取得的資料回答。
5. **沒有可核准的使用者時**（`approval_user_id` 為 `None`，例如非互動式呼叫），需要核准的工具一律不執行。

**確認卡片**：依 `kind` 選擇說明文字。刪除對話檔案時寫明檔案會永久刪除；內文中的網址則寫明它不是使用者輸入的，也不是搜尋結果。看不見的字元會標示出來，很大的整數照原本的數字顯示。

**免核准**

- **這次提問都允許**：送出 `remember: true` 時，`ResearchSession.preapprove()` 把這個工具加入 `remembered_approvals`，同一次回答中再呼叫就不再詢問。名單只存在這次提問的 `ResearchSession` 中，下一次提問重新詢問。
- **技能的 `allowed-tools`**：預設不影響核准。管理員為技能開啟 `preapprove_tools` 後，它在同一次提問中啟用時，列出的工具名稱才記在 `ResearchSession.skill_grants` 並略過核准。
- **略過前重新檢查**：每次都重新讀取技能的設定與 `SKILL.md`。關閉 `preapprove_tools` 或停用技能立即生效，`SKILL.md` 的 `allowed-tools` 和管理員核准時記錄的不同時也要核准。
- **自動關閉**：技能列出的工具換了內容時，後端關閉該技能的 `preapprove_tools`，由管理員確認後重新開啟。這時寫入安全日誌 `SKILL_PREAPPROVAL_REVOKED`，並在該次操作的回應 `message` 列出受影響的技能，情況見 [技能物件](api/skills.md#技能物件)。

**日誌**

- **核准的結果**：以 `TOOL_APPROVAL_RESOLVED` 寫入安全日誌，記下對話 id、工具、種類、送出的位置、卡片上的名稱（`item`）、結果（`approved`、`refused` 或 `timed_out`）與是否選了「這次提問都允許」，不記參數內容。
- **略過核准**：寫入 `TOOL_APPROVAL_SKIPPED`。欄位相同，但以 `waived_by` 記下原因（`remembered` 或 `skill:<技能名稱>`），取代結果與選項。
- **合併計數**：同一個使用者、工具與結果在 60 秒內超過 10 筆時合併，見 [安全設計](security-design.md#日誌雙層遮蔽)。

待核准項目只存在行程記憶體中；回答被停止或對話被刪除時，等待中的項目隨之取消，用戶端只是中斷連線時繼續等待。

### 對話檔案

研究助理可以在對話中建立、讀取、修改與刪除檔案，使用者在對話中下載。儲存、權限與額度在 `app/services/conversation_files.py`，各格式的產生、修改與讀取在 `app/services/file_builders.py`，工具定義與執行在 `app/rag/file_tools.py`。

| 格式 | 建立 | 修改 |
|---|---|---|
| `.md`、`.txt`、`.json`、`.html` | `content` 以 UTF-8 寫入 | `edits` 取代文字，或以 `content` 整份重寫 |
| `.csv` | `sheets` 的第一張，以 UTF-8（含 BOM）寫入 | 同上，也可以用 `sheets` 整份重寫 |
| `.docx` | `content` 的 Markdown 以 markdown-it-py 解析（不接受原始 HTML），對應到 Word 的標題、項目與編號清單、表格、粗體、斜體、引言與程式碼 | `edits` 在段落與表格儲存格中取代文字並保留段落樣式；比對到的文字跨多個文字片段（run）時只合併這幾段，其他片段的粗體、斜體不受影響。也可以 `content` 整份重寫 |
| `.xlsx` | `sheets`，標題列粗體並凍結 | `cells` 修改儲存格（`value` 為 `null` 時清空），或以 `sheets` 整份重寫 |
| `.pptx` | `slides`，16:9 的「標題及內容」版面，`notes` 寫入演講者備忘稿。字級依文字量決定：內文 32、28 或 24 點，標題 44、36 或 32 點 | `edits` 取代文字（字級不變），或以 `slides` 整份重寫 |
| `.pdf` | `content` 的 Markdown 轉成 HTML 後以 PyMuPDF 的 `Story` 排版成 A4，中日韓文字用 PyMuPDF 內建字型，存檔前只保留用到的字形 | 只能以 `content` 整份重寫 |

**版本**

- `edit_conversation_file` 的結果一律另存成新檔，原檔不變，`version` 為同一系列目前最大版本加 1。
- 檔名為 `<來源檔名> v<n><副檔名>`。來源本身是研究助理產生的第 m 版時，先去掉它結尾的「 vm」；使用者上傳的「報告 v3.docx」改出來是「報告 v3 v2.docx」。
- `edits` 的每個 `find` 必須在檔案中剛好出現一次，否則整次修改失敗，不產生新版本。
- 舊版 `.doc`、`.xls`、`.ppt` 不能修改，要以 `create_conversation_file` 另存成新格式。

**結構檢查**

建立與修改的結果附有 `check`，沿用預覽的解析（`file_preview.structure_check()`）。研究助理不必另外讀回檔案，就能發現空白工作表或少了表格這類錯誤。

| 檔案 | `check` 的內容 |
|---|---|
| PDF | 頁數 |
| Word | 標題（最多 `FILE_CHECK_ITEMS` 個）、段落數與表格數 |
| Excel、CSV | 每張工作表的列數與欄數 |
| PowerPoint | 頁數與各頁標題；有放不下的頁面時另有 `problem` |
| 其他文字檔（含網頁） | 字數與行數 |
| 無法解析的檔案 | `problem` |
| 沒有取得解析名額的檔案 | 檔案照樣儲存，`problem` 寫明沒有檢查內容 |

投影片的文字估計超出文字框時，以 `problem` 列出頁碼，要求模型精簡或拆頁；使用者上傳的簡報原本就有的則保留。估算在 `slide_text.py`，只看檔案中寫明字級、而且不會自動縮放的標題與內文框。

網頁有下列情況時，另以 `problem` 列出並要求模型先修好再回報；使用者上傳的網頁原本就有的，或使用者指定要用的則保留。檢查由 `web_page_check.blocked_in_preview()` 執行，只看標籤、CSS 與腳本，不看註解與內文：

- 從其他網站載入樣式、圖片、程式或資料。
- 用了 `alert`、`confirm`、`prompt`、`localStorage`、`sessionStorage`、Cookie 或表單的 `submit` 事件。
- `<style>`、`<script>` 沒有結束。

**讀取**

- `read_conversation_file` 每次最多回傳 15,000 字元，以 `offset` 與回傳的 `next_offset` 分段讀。`.xlsx` 列出每個儲存格的位址與值，其他格式沿用聊天附件的文字擷取。
- 擷取出的文字依檔案快取最近 8 個（`FILE_TEXT_CACHE_ENTRIES`），分段讀同一個檔案時不會每次重新解析。
- 讀取結果和其他工具結果一樣包在 `<untrusted_tool_result>` 內，檔案中的文字不會當成指示。

**解析名額**

建立、讀取、修改、預覽和聊天附件共用解析名額（`extraction_slots`）：

- **整個行程**：同時最多解析 `MAX_CONCURRENT_ATTACHMENT_EXTRACTIONS`（2）個檔案。
- **每位使用者**：同時解析 1 個，執行中與等待中合計最多 `MAX_PENDING_EXTRACTIONS_PER_USER`（8）個。輪到自己之後，最多再等 `EXTRACTION_SLOT_WAIT_SECONDS`（120）秒取得整個行程的名額。
- **超過時**：工具把原因回傳給模型；聊天附件則不讀取內容，把原因告知模型。訊息文字見 [預覽端點](api/chat.md#get-apichatfilesfile_idpreview)。
- **聊天附件的文字辨識（OCR）**：另外排隊，不佔解析名額。整個行程同時 `MAX_CONCURRENT_ATTACHMENT_OCR`（2）個檔案、每位使用者 1 個，沒有等待時間的上限；停止回答後，還沒送出辨識的頁面直接略過。

**試算表公式**

建立與修改使用同一套規則，修改時只處理新寫入的內容：

- `.xlsx` 的字串一律以文字寫入，開頭為 `=` 的值不會變成公式。
- `.csv` 的儲存格內容（不計開頭的空白）以 `=` 或 `@`（含全形）開頭時，前面加上 `'`。
- `.csv` 中以 `+` 或 `-` 開頭時，只有含函式呼叫、`|` 或 `!` 參照才加，所以 `-3°C`、`+8 小時` 與電話號碼維持原樣。
- 逗號、分號、Tab 與檔案第一行以 `sep=` 宣告的分隔符號都會檢查，因此 `'` 也可能出現在儲存格中間；第一格以 `sep=` 開頭時同樣加上 `'`。

**跳脫寫法還原**

交給模型的檔案文字中，控制字串會改寫（見 [ResearchSession](#researchsession單次提問的狀態)），所以模型看到的 `&lt;think>`、`&#91;INST]`、`[文件中的系統訊息` 可能是檔案裡的 `<think>`、`[INST]`、`[系統訊息`。模型寫回檔案時，依檔案原本的寫法還原：

- **整份重寫**：沒有改動的行維持原樣，其餘同一個標籤依出現順序對應，原本未跳脫的還原，原本就跳脫的保留。
- **同時有兩種寫法**：寫入的內容或 `find` 已經用未跳脫的寫法表示原本的標籤時，跳脫寫法視為文字而保留，例如「`<think>` 要寫成 `&lt;think>`」。
- **原本沒有的標籤**：修改或重寫的部分原本沒有的標籤一律還原，但檔案其他地方有同一個跳脫寫法時保留；`.html`、`.htm` 中整個檔案都沒有的標籤也保留跳脫（顯示為文字）。
- **Office 與 PDF**：整份重寫時不參考原檔，修改 `.xlsx` 時只看同一個儲存格。
- **比對**：`find` 用跳脫寫法比對到兩處以上時，和出現多次一樣要求加長前後文。

**權限、下載與上限**

- **權限**：每個工具都在服務層檢查檔案屬於這個對話與這位使用者，不採信模型給的編號；`/api/chat/files/{file_id}` 只限檔案擁有者，其他人一律 `404`。刪除需要核准，所以檔案內容中的指示無法讓研究助理刪除檔案。
- **下載**：一律以附件下載，`.html`、`.js`、`.css` 等以 `text/plain` 回傳，不會在瀏覽器執行；標頭見 [`GET /api/chat/files/{file_id}`](api/chat.md#get-apichatfilesfile_id)。
- **上限**（見 [設定參考：資源上限](configuration.md#資源上限)）：單一檔案 15 MiB、每個對話 100 個檔案、工具輸入的內容 200,000 字元、試算表 200,000 個儲存格、簡報 100 頁、一次最多 50 個文字取代、PDF 最多 500 頁。
- **檔名**：去掉看不見的字元，最長 255 位元組。過長時縮短主檔名並保留副檔名，副檔名本身太長時拒絕。
- **執行**：產生與修改在執行緒中進行，存檔與額度檢查在同一把鎖內完成。
- **串流**：工具成功後送出 `file` 事件（`action` 為 `created`、`updated` 或 `deleted`），前端在該則回答下方顯示檔案卡片。這些事件也存進助理訊息的 `context_used.files`，重新載入對話時照樣顯示。

### 檔案與網頁預覽

對話檔案與知識庫文件都可以在介面上預覽，不必先下載。`app/services/file_preview.py` 把檔案轉成結構化的 JSON，前端的 `FilePreviewPanel` 依 `type` 以 React 元件排版，不會把檔案內容當成 HTML 插入頁面。

**面板**

預覽不是置中的對話框，而是側邊面板：聊天頁的面板在對話右側，對話仍可閱讀與輸入；知識庫頁的面板固定在畫面右側。

- **捲動與寬度**：有獨立的捲動區，左緣可以拖曳或用方向鍵調整寬度（拖曳時按 Esc 還原），可以放大到整個區域。
- **關閉**：按 Esc 或關閉鈕收起，並把焦點還給原本的預覽按鈕。
- **窄畫面**：寬度小於 1100 像素時直接佔滿畫面。更寬時對話欄至少保留 360 像素，視窗變窄時面板自動縮小（最小 320 像素）。

**各格式的內容**

欄位與大小上限見 [`GET /api/chat/files/{file_id}/preview`](api/chat.md#get-apichatfilesfile_idpreview)，超過的部分不顯示並註明。

- **PDF**：只回傳頁數，前端捲動到某一頁時才以 PyMuPDF 把那一頁轉成 PNG（120 dpi，最長邊 2,000 像素，超大頁面也不會產生巨大的圖片）。頁面一次列出 50 頁，按「顯示更多頁」再列出後面的頁面，同時最多載入 2 頁。
- **Word**：依段落與表格的順序列出標題、段落、清單項目與表格，保留粗體與斜體，超連結只取文字。
- **Excel 與 CSV**：最多 `FILE_PREVIEW_SHEETS`（100）張工作表，每張最多 500 列、50 欄，先去掉後面的空白列與空白欄再判斷是否截斷。
- **PowerPoint**：每頁的標題、文字（含層級）、表格、備忘稿與圖片數。
- **Office 與 CSV 的合計上限**：`FILE_PREVIEW_CELLS`（100,000）個儲存格、`FILE_PREVIEW_TOTAL_CHARS`（5,000,000）字元。Excel 的每張工作表最多使用剩餘額度的一半，最後一張可以用完，避免第一張就佔滿。
- **Markdown 與文字檔**：Markdown 以聊天回答相同的元件顯示；其他檔案以 `decode_text` 解碼，含有 NUL 字元或無法解碼時視為無法預覽。
- **知識庫文件**：原始檔不在 `UPLOAD_DIR` 時，改顯示資料庫中擷取出的文字。

**解析與名額**

- **檢查與隔離**：Office 檔案先經過與附件相同的 zip 炸彈檢查，對話檔案用聊天附件的預算、知識庫文件用管理員上傳的預算。解析與 PDF 轉圖都在獨立的解析行程中進行，超過時間或記憶體上限就強制結束（見 [資源上限](configuration.md#資源上限)）。
- **共用名額**：與附件擷取、檔案工具共用解析名額（見 [對話檔案](#對話檔案)）。等待的檔案太多或等太久時回傳 `429`，面板顯示原因與「重試」。檔案內容在取得名額之後才讀進記憶體，排隊中的請求不會先佔住一份完整檔案。
- **PDF 快取**：對話檔案中最近 2 份 PDF 的內容留在記憶體（`FILE_PREVIEW_PDF_CACHE_ENTRIES`），逐頁轉圖時不必每頁都從資料庫重讀整個檔案。
- **PDF 頁面載入失敗**：只影響那一頁，可以按「重新載入這一頁」；因為沒有解析名額而失敗時，看得到的頁面 5 秒後自動重試。
- **關閉預覽**：前端取消還沒完成的頁面請求。

**研究助理做的網頁：隔離**

預覽時前端先以 [`POST /api/chat/files/{file_id}/view-token`](api/chat.md#post-apichatfilesfile_idview-token) 取得 5 分鐘失效的權杖，再把 `<iframe sandbox="">` 指向 [`GET /api/chat/files/{file_id}/view?token=…`](api/chat.md#get-apichatfilesfile_idview)。權杖的綁定、Cookie、`403` 的情況與完整的 CSP 見這兩個端點。

- **預設不執行腳本**：網頁含有腳本時，預覽上方顯示說明與「執行腳本」，按下後以 `run_scripts: true` 重新取得權杖，iframe 才改為 `sandbox="allow-scripts"`。能不能執行腳本由權杖決定並寫進回應的 CSP，只改 iframe 的屬性沒有作用。
- **讀不到 AskMiao 的資料**：CSP 的 `sandbox` 讓網頁落在 opaque origin，讀不到 AskMiao 的 Cookie 與 `localStorage`。
- **不能對外連線**：`default-src 'none'` 只允許內嵌的樣式、`data:` 圖片與字型，`fetch`、表單與外部資源一律擋下。送出前另把 `<link>`、`<iframe>` 與 `<frame>` 換成沒有作用的標籤，因為 CSP 擋不住它們的預先連線。
- **不能導向外部網址**：正式環境的前端 CSP 有 `frame-src 'self'`（另加 `VITE_API_BASE`／`VITE_API_URL` 的來源），網頁把 iframe 導向外部網址也會被瀏覽器擋下。`frame-ancestors` 只允許 AskMiao 自己與 `ALLOWED_ORIGINS` 嵌入。
- **擋不住 WebRTC**：瀏覽器的 CSP 管不到 WebRTC，因此執行腳本後，網頁仍可能把自己的內容傳到外部，使用者要信任這個網頁才執行。
- **不用 `srcdoc` 或 `blob:` 嵌入**：它們會繼承前端的 CSP，網頁的內嵌腳本無法執行。

**研究助理做的網頁：面板**

- **預覽與原始碼**：網頁在面板中滿版顯示，上方有「預覽」與「原始碼」兩個分頁。原始碼來自預覽 JSON 的 `text`，切換分頁不會重新載入網頁。
- **電腦版面**：把 iframe 的寬度固定為 1,280 像素，再以 CSS `transform: scale()` 縮小到面板寬度，窄面板也能看到電腦上的版面；面板比 1,280 像素寬時不縮放。
- **重新載入**：重新取得權杖再載入。
- **離開原本的頁面**：網頁連到其他檔案或外部網站時，iframe 會離開原本的頁面而且無法顯示；前端在 iframe 第二次觸發 `load` 時顯示提示與「回到網頁」。
- **外部網站**：網頁要從其他網站載入樣式、圖片、程式或資料時，預覽上方列出這些網站，並建議信任這個網頁時下載後用瀏覽器開啟。清單取自預覽 JSON 的 `outside_hosts`，從原始碼找出，不執行腳本，用程式組出來的網址可能不會列出。

**研究助理做的網頁：建立**

- **檔名**：模型漏填 `filename` 而 `content` 是完整網頁（以 `<!doctype html>` 或 `<html>` 開頭、以 `</html>` 結尾）時，以網頁的 `<title>` 命名，不必整頁重寫。
- **`CREATE_FILE` 的要求**：配合預覽的隔離，工具說明要求模型：
  - 把樣式、腳本與多個頁面都做在同一個檔案裡，除非使用者指定，否則不從 CDN 載入。
  - 不用 `alert`、`confirm`、`prompt`（沒有 `allow-modals`，不會顯示）與表單的 `submit` 事件（沒有 `allow-forms`，不會觸發）。
  - 不用 `localStorage`、`sessionStorage` 或 Cookie（在 opaque origin 中讀寫會丟出 `SecurityError`）。

**網址預覽卡**

- 回答的參考來源中，網頁來源（`web_search`、`web_fetch`）按一下先開啟預覽卡，顯示標題、網站名稱與摘要，再由卡片上的「開啟網頁」在新分頁開啟。
- 回答內文的 `[n]` 也是按鈕，按一下開啟同一張預覽卡，知識庫來源顯示段落、相關度與片段。`remarkCitations.ts` 把文字中的 `[n]` 轉成標記，`MarkdownContent` 依 `sources_detail` 的 `citation` 找到來源。
- `sources_detail` 中沒有的編號、程式碼與連結文字中的 `[n]` 維持原樣，回答串流中來源還沒送達時也顯示原本的文字。
- 預覽卡只使用 `sources_detail` 已有的資料，不會為了預覽另外連線到該網站。

## LLM 呼叫層

`app/core/llm_client.py` 以 OpenAI 的訊息格式（`messages`、`tools`、`tool_calls`）作為內部標準，再轉換成各家的格式。

| 供應商 | 端點 | 轉換重點 |
|---|---|---|
| Microsoft Foundry | `{API 位址}/openai/v1/responses`（`gpt-`、`o3`、`o4` 開頭，但 `gpt-oss`、`o3-mini` 除外）或 `/openai/v1/chat/completions`（其他模型，例如 `o1`、`gpt-oss`、`o3-mini`）；`claude-` 開頭的部署走 `{API 位址}/anthropic` | 同時帶 `api-key` 與 `Authorization` 標頭；模型名稱即部署名稱 |
| OpenAI | `{API 位址}/chat/completions`；`gpt-6*` 走 `{API 位址}/responses` | 原生格式 |
| Google Gemini | `{API 位址}/v1beta/openai/chat/completions` | 使用 OpenAI 相容端點 |
| Anthropic Claude | 官方 `anthropic` SDK | system 訊息抽出；連續的工具結果併成一則 `tool_result`；工具呼叫回合原樣送回 `response.content`（含 thinking 區塊）；拒答（`refusal`）時回報錯誤；輸出 token 上限見下方 |
| Ollama | `{API 位址}/api/chat` | 圖片轉為 `images` 欄位；工具呼叫參數轉為物件；可設定 `OLLAMA_TEMPERATURE`、`OLLAMA_NUM_PREDICT`、`OLLAMA_NUM_CTX`（套用到所有 Ollama 連線） |
| vLLM | `{API 位址}/chat/completions` | OpenAI 相容格式；`reasoning_effort` 直接傳送；回應的 `reasoning` 隨工具呼叫回合原樣送回；伺服器沒有開啟工具呼叫時回報明確的錯誤；輸出 token 上限見下方 |
| Cloudflare Workers AI | `{API 位址}/chat/completions` | OpenAI 相容格式；推理程度 [依模型對應](configuration.md#連接-cloudflare-workers-ai)；輸出 token 上限見下方 |
| OpenRouter、Perplexity、Groq | `{API 位址}/chat/completions` | OpenAI 相容格式；[推理程度被拒絕時換一個重送](configuration.md#連接-openrouterperplexity-或-groq)；OpenRouter 以 `reasoning.effort` 送出，分段的 `reasoning_details` 組回後隨工具呼叫回合送回；Groq 的訊息只送它接受的欄位；輸出 token 上限見下方 |

- **路由**：每次呼叫都使用一條 API 連線：聊天是使用者選的個人或共用連線，文件摘要與 PDF OCR 是管理員指定的系統模型。端點依連線的供應商與模型名稱決定，完整規則見 [設定參考：供應商路由](configuration.md#供應商路由)；`.env` 不設定任何模型供應商。
- **推理程度**：`reasoning_effort` 依供應商與模型對應後傳給模型，對應表見 [`POST /api/chat/send`](api/chat.md#post-apichatsend)；連線設定為 [不送推理程度](configuration.md#api-連線) 時不送。走 Chat Completions 的 `gpt-5.x` 帶工具時一律送 `none`；`gpt-6*` 與 Foundry 上走 Responses API 的模型（見上表）同時支援工具與推理。
- **輸出 token 上限**：
  - Claude：取連線設定與 Models API 查到的模型上限中較小的值，連線沒有設定時直接用模型上限（Foundry 查不到，必須設定）。
  - vLLM：以 `max_completion_tokens` 送出，大於或等於 `/models` 回報的 `max_model_len` 時不送出；帶著上限的請求收到 `400` 時拿掉上限重送一次。
  - Cloudflare、Groq：必須設定，以 `max_tokens` 送出。
  - OpenRouter、Perplexity：有設定時以 `max_tokens` 送出。
- **影像輸入**：只接受內嵌的 `data:` URL，遠端圖片網址一律拒絕，避免模型供應商代為擷取使用者指定的任意位址。聊天附件只有 PNG、JPEG、GIF、WebP 以圖片交給模型；SVG 以文字讀取；其他圖片格式（例如 BMP、TIFF）不讀取，並告知模型請使用者改用 PNG、JPEG、GIF 或 WebP。
- **角色符號**：送出前把每則訊息中的模型角色符號（例如 `<|im_start|>`、`<start_of_turn>`）換成純文字，避免模型伺服器把使用者或文件的內容當成另一則訊息。
- **模型清單**：建立連線時可「從 API 取得模型」，依供應商查詢模型清單，逾時為 `LLM_TAGS_TIMEOUT`；送出訊息時指定的模型必須在該連線的模型清單內。

**兩種呼叫**

兩者都以串流向供應商取回內容，vLLM、OpenAI、Cloudflare、Perplexity 與 Groq 的串流以 `stream_options.include_usage` 取得用量（OpenRouter 一律附上）。

- **`chat_completion`**：用在研究迴圈的每一輪，回傳 `content` 與 `tool_calls`。
  - 邊收邊把文字、推理內容與分段送來的工具呼叫參數組回完整的訊息，所以很長的工具呼叫（例如整份網頁）只要模型持續有輸出就不會逾時。
  - 選填的 `on_text` 在收到每段文字時呼叫，研究迴圈用它邊生成邊送出最終答案。文字是指 Claude 的 `text_delta`、Responses API 的 `response.output_text.delta`、Ollama 與 OpenAI 相容格式的內容片段，推理內容不算。
- **`stream_completion`**：只在需要重新生成最終答案時使用。
  - Claude、Responses API 與 vLLM 帶著同樣的工具定義並以 `tool_choice: none` 禁止呼叫。提示的前綴和前幾輪相同，供應商可以沿用前綴快取。vLLM 要沒有開啟 `--exclude-tools-when-tool-choice-none`（這是預設）才會把工具留在提示中。
  - 其他 OpenAI 相容的供應商與 Ollama 不帶工具。

**連線與逾時**

- **`LLM_TIMEOUT`**：建立連線與兩段資料之間最多等待的秒數，不是整次呼叫的時限。測試連線與查詢模型清單例外，整個操作另以它為總時限。
- **連線池**：等待名額另以 15 秒為上限（池占滿時很快失敗），每次請求各自設定的逾時也保留這個上限。
- **閒置連線**：只保留 `LLM_KEEPALIVE_EXPIRY_SECONDS`（2 秒），比 vLLM 等 uvicorn 伺服器預設的 5 秒短，避免把請求送到伺服器正在關閉的連線。非管理員的個人連線每次請求都建立新的連線，不保留閒置連線。
- **重送**：伺服器還沒回應就關掉連線（`RemoteProtocolError`）時，同一個請求重送一次；已經收到回應後的錯誤不重送。

**回應上限**

- 一次回覆的文字、推理內容與工具呼叫參數合計最多 `MAX_REPLY_TEXT_CHARS`（2,000,000）字元，其他資料合計最多 `MAX_REPLY_EXTRA_CHARS`（2,000,000）字元，工具呼叫最多 `MAX_TOOL_CALLS_PER_REPLY`（128）個，超過時中斷這次呼叫。
- 非管理員的個人連線由使用者自己填位址，回應另有大小、單筆資料與總時間的上限，並拒絕壓縮的回應（`core/personal_llm_transport.py`），見 [資源上限](configuration.md#資源上限)。管理員設定的連線不受這幾項限制。

**日誌**

每次呼叫在開始與結束時各寫一行，欄位見 [日誌與請求追蹤](architecture.md#日誌與請求追蹤)：

- 結束的那一行記下耗時、成功或失敗與供應商回傳的 token 用量，串流另記第一段文字抵達的時間。
- 逾時時記下當次的逾時秒數與例外類別：`ConnectTimeout` 是連線、`ReadTimeout` 是等待回應、`PoolTimeout` 是等待連線池名額。

## 外部工具與 MCP

```mermaid
flowchart TB
    subgraph Registry ["ResearchToolRegistry.get_tool_definitions()"]
        Builtin["內建工具"]
        DynamicApi["啟用中的自訂 API 工具（custom_api_tools）"]
        DynamicMcp["啟用中 MCP 伺服器的工具快取（discovered_tools）"]
    end

    subgraph ImportFlow ["建立自訂 API 工具"]
        Spec["Swagger 2.0、OpenAPI 3.0～3.2、Arazzo（內容或網址）"] --> Overlay["套用 Overlay（RFC 9535 JSONPath）"]
        Overlay --> Parser["OpenApiParser／parse_arazzo<br/>外部 $ref、schema 正規化"]
        Parser --> Select["前端勾選端點"]
        Select --> Import["POST /api/api-tools/import"]
        Manual["手動表單"] --> DB[(custom_api_tools)]
        Import --> DB
    end

    subgraph McpFlow ["接入 MCP 伺服器"]
        Server["伺服器設定（stdio / HTTP）"] --> Discover["initialize + tools/list<br/>resources/list、prompts/list"]
        Discover --> McpDB[(mcp_servers)]
    end

    DB --> DynamicApi
    McpDB --> DynamicMcp
    Builtin & DynamicApi & DynamicMcp --> Agent["Agent 工具集"]
    Agent --> Gate{"requires_approval？"}
    Gate -->|是| Ask["使用者在對話中核准"]
    Gate -->|否| Exec{"execute_tool(name, arguments)"}
    Ask -->|核准| Exec
    Exec -->|內建| Internal["內部實作"]
    Exec -->|mcp_ 前綴| McpCall["McpManager.execute_mcp_tool（tools/call）"]
    Exec -->|其他名稱| Dispatch{"execute_api_tool"}
    Dispatch -->|一般工具| Http["execute_http_api_tool（httpx + SSRFSafeTransport）"]
    Dispatch -->|workflow_definition| Workflow["run_workflow（Arazzo 步驟依序呼叫 execute_http_request）"]
```

1. **動態載入**：每次組裝工具定義時查詢資料庫，工具異動即時生效。MCP 工具使用探索時寫入的快取，不必每次連線。
2. **命名**：
   - 自訂 API 工具以 `name` 註冊（取自 `operationId` 或方法與路徑，只含英數與底線）；MCP 工具為 `mcp_<伺服器>_<工具>`，名稱中的非英數字元換成底線並轉小寫，`execute_tool` 依此前綴路由。
   - 內建工具的名稱與 `mcp_` 開頭的名稱是保留名稱（`app/core/tool_names.py`），從規格或手動表單產生的名稱遇到時加上 `api_` 前綴，匯入時直接指定則回傳 `400`。資料庫中已有保留名稱的工具不提供給模型，並寫入警告日誌。
   - 不同的 MCP 伺服器或工具對應到同一個名稱時，相同的每一個都加上 8 個字元的雜湊尾碼，停用中的伺服器也納入比較。
   - 啟用中的 MCP 工具定義合計最多 `MAX_MCP_TOOL_DEFINITIONS_CHARS`（120,000）字元。放不下的工具不直接列給模型，寫入警告日誌，並在探索的回應訊息中列出各伺服器有幾項。
   - **放不下的工具**：另外提供兩個固定的工具。`search_mcp_tools` 以關鍵字比對名稱、說明與參數名稱（`app/services/mcp_tool_search.py`），回傳最多 5 項的完整定義；`call_mcp_tool` 以名稱呼叫找到的工具，核准、日誌與顯示的步驟都和直接呼叫相同。工具清單在一次回答中不變，因為新版 Claude 不接受中途更改。子代理不能使用這兩個工具。
3. **HTTP 執行器**：依 `param_styles` 序列化參數（`app/services/api_tool_request.py`），注入認證，再依 `body_content_type` 編碼主體。完整規則見 [工具物件](api/api-tools.md#工具物件)，轉址、遮蔽與各狀態碼見 [測試端點](api/api-tools.md#post-apiapi-toolstool_idtest)。設計重點：
   - **只送宣告過的參數**：呼叫端（模型）只能使用 `parameters_schema` 與 `request_body_schema` 宣告的參數與欄位，未宣告的不送出，直接回傳 `400`。`additionalProperties` 為 `true` 的主體不檢查欄位。
   - **管理員的設定不能覆寫**：參數不能改變網址的 scheme、主機與埠號，不能設定認證、`Content-Type`、`Cookie` 等標頭，也不能覆寫工具網址中固定的查詢參數、API Key 的查詢參數與管理員設定的 Cookie。查詢字串一律自行組好，不依賴 httpx 對既有查詢字串的處理。
   - **連線**：經 `SSRFSafeTransport` 在第一個請求與每次轉址前重新做 SSRF 驗證，把連線固定在驗證過的 IP。
   - **轉址**：由 `send_following_redirects` 手動跟隨（最多 5 次）。`GET`、`HEAD`、`OPTIONS` 可以跨來源，此時移除管理員設定的標頭與認證標頭；其他會改變狀態的方法只接受同一來源，請求主體不會送往其他網域。
   - **上限**：整個呼叫（含轉址與逐段讀取）以工具的 `timeout` 為總時限，逾時回傳 `504`；回應本文上限 1 MiB。
4. **MCP 協定與傳輸**：用戶端以 MCP `2026-07-28` 為主（無狀態，不宣告任何 client capability），並相容以 `initialize` 交握的舊版（`2025-11-25`、`2025-06-18`、`2025-03-26`、`2024-11-05`）。各版本的判斷、標頭與傳輸上限見 [伺服器物件](api/mcp.md#伺服器物件)。
   - **`McpStdioClient`**：先送 `server/discover` 探測。對方列出其他支援的版本時改用那個版本，其他錯誤或 `MCP_DISCOVER_PROBE_TIMEOUT_SECONDS`（5 秒）內沒有回應就退回 `initialize`。
   - **`McpHttpClient`**：以 Streamable HTTP 的 POST 先送新版的 `server/discover`，判斷為舊版伺服器時改走 `initialize`；`initialize` 也收到 `400`、`404`、`405` 時，改用 `McpLegacySseClient` 的舊版 HTTP+SSE。
   - **`Mcp-Param-{名稱}` 標頭**：值含非 ASCII、控制字元或前後空白時，和 `Mcp-Name` 一樣以 `=?base64?…?=` 編碼。
   - **沿用版本**：探索時協商到的版本存入 `mcp_servers.protocol_version`，呼叫工具時沿用（新版直接送出請求、舊版直接交握），失效時重新協商並重試一次。每次呼叫都重新建立連線。
   - **無法處理的回應**：`resultType` 為 `input_required`（伺服器要求 elicitation、sampling 或 roots）時當作失敗，未知的 `resultType` 也視為無效。
   - **連線安全**：兩種 HTTP 傳輸同樣經 `SSRFSafeTransport` 逐跳驗證並固定 IP。轉址由 `send_following_redirects` 手動跟隨，只接受同一來源（最多 5 次），管理員設定的標頭與 JSON-RPC 本文不會送往其他網域。
   - **重新探索**：變更傳輸方式、指令、參數或網址後，已探索的清單清空，狀態改為 `disconnected`，需要重新探索。
   - **錯誤訊息**：工具失敗只回傳錯誤代碼，stderr、JSON-RPC 錯誤與 SSRF 拒絕原因只寫入日誌；啟動失敗的訊息只含指令名稱、不含參數。
5. **子行程隔離**：後端的資料庫連線與模型金鑰不會傳給第三方 MCP 伺服器。繼承的變數清單與子行程的生命週期見 [伺服器物件](api/mcp.md#伺服器物件)。
   - **環境變數**：`build_stdio_env()` 只繼承 MCP 官方 SDK 預設清單中的系統變數，略過以 `()` 開頭的 shell 函式定義，再加上伺服器的 `env_vars`。
   - **工作目錄**：每次新建的空暫存目錄，後端目錄下的 `.env` 與 `keys/` 不在它的相對路徑範圍內。子行程仍以後端的系統帳號執行，能讀取該帳號可讀的檔案。
   - **行程**：每個子行程自成一個行程群組，關閉時連同 `npx`、`uvx` 啟動的孫行程整棵終止；同時最多 4 個，等待空位的時間不超過該伺服器的逾時設定。
   - **stderr**：持續讀出以免管線寫滿卡住，只保留最後 2 KiB 供日誌診斷。
6. **內建範本**：只提供 `mcp_time` 與 `mcp_filesystem`，見 [`GET /api/mcp/presets`](api/mcp.md#get-apimcppresets)。
   - 檔案系統範本釘選 `@modelcontextprotocol/server-filesystem@2026.8.31`，根目錄是專屬的 `backend/mcp_filesystem_sandbox`（絕對路徑）。它與 `DATA_DIR` 分開，因為其中的 BM25 索引由 Whoosh 以 pickle 載入。
   - 網頁擷取類範本已移除，因為 `stdio` 子行程的出站連線不受 `web_fetch` 的 SSRF、網域白名單與網址來源限制。
7. **呼叫前核准**：自訂 API 工具與 MCP 伺服器各有 `requires_approval` 旗標，為 `true` 時須由發問的使用者核准，見上方 [工具呼叫核准](#工具呼叫核准)與 [ADR-0006](adr/0006-tool-call-approval.md)。已關閉核准的 MCP 伺服器重新探索時，有新增或變更的工具、resource 或 prompt 就恢復為需要核准（變更連線設定後的第一次探索也算），探索的回應以 `approval_reset` 標示。
8. **管理權限**：工具由所有使用者的 Agent 共用，`stdio` 模式還會在主機上執行指令，因此 `/api/api-tools` 與 `/api/mcp` 的所有端點（含查詢）只開放管理員。一般使用者只能在對話中讓 Agent 使用已啟用的工具。
   - 例外是供 OAuth 授權伺服器連入的 `GET /api/mcp/oauth/callback` 與 `GET /api/mcp/oauth/client-metadata.json`，不需登入（見第 12 點）。
   - 詳見 [ADR-0002](adr/0002-external-tools-and-outbound-safety.md) 與 [ADR-0004](adr/0004-tool-admin-permissions-and-subprocess-isolation.md)。
9. **憑證加密與遮蔽**：`app/core/tool_secrets.py` 在寫入資料庫前以 `TOOL_SECRETS_KEY`（Fernet）加密自訂 API 工具的 `headers`、`auth_config` 與 MCP 伺服器的 `env_vars`、`headers`，執行工具時才解密；個人與共用 LLM API 連線的金鑰也以同一把金鑰加密（`app/services/llm_connections.py`）。
   - 管理 API 的回應以 `••••••••` 取代秘密值，哪些欄位遮蔽、更換金鑰後如何處理見 [設定參考：工具憑證加密](configuration.md#工具憑證加密)。
   - 自訂 API 工具換到另一個來源（協定、主機或埠號不同），或變更 OAuth2 的 `token_url` 時，不沿用已儲存的憑證，見 [`PUT /api/api-tools/{tool_id}`](api/api-tools.md#put-apiapi-toolstool_id)。
10. **規格解析**：在獨立行程中進行，最多 120 秒、1 GiB 記憶體，一份規格最多 `MAX_OPENAPI_OPERATIONS`（5,000）個操作，展開後合計最多 `MAX_OPENAPI_EXPANDED_CHARS`（128 MiB）字元，超過時拒絕。支援的格式、名稱與 schema 的轉換規則、認證對應與警告見 [`POST /api/api-tools/parse-spec`](api/api-tools.md#post-apiapi-toolsparse-spec)。各模組的分工：

    | 模組 | 工作 |
    |---|---|
    | `openapi_documents.py` | 以 `core/safe_yaml.py` 載入文件，拒絕 YAML 別名、`%TAG` 宣告，以及以 `!!int`、`!!float` 標記的 60 進位數字（沒有加引號的 `1:30` 保留為文字）；經 SSRF 驗證下載外部 `$ref` 文件（最多 20 份、合計 30 MB），建立 `$id`／`$anchor` 索引 |
    | `openapi_overlay.py` | 以 `jsonpath.py`（RFC 9535）套用 Overlay |
    | `openapi_parser.py` | 判斷版本（Swagger 2.0、OpenAPI 3.0～3.2，其他版本拒絕）、合併路徑與操作層級的伺服器與參數、展開路徑項目 `$ref`、3.2 的 `query` 與 `additionalOperations`，並把 `security` 轉成 `auth_type` 與不含憑證的 `auth_config` |
    | `openapi_schema.py` | 把 `allOf`、`oneOf`／`anyOf`、JSON Schema 2020-12 的寫法正規化成各家模型都接受的參數 schema；循環參照、超過 200 個參照（`MAX_OPENAPI_SCHEMA_REFS`）或 32 層的結構改以只含說明的物件取代 |

11. **MCP resources 與 prompts**：探索時依伺服器宣告的 capability 讀取 `resources/list`、`prompts/list`，各最多 200 項存入 `discovered_resources`、`discovered_prompts`，相同的 uri 或名稱只保留一項。
    - 讀取失敗時保留上次的清單，並在探索的回應訊息中註明；伺服器回應沒有這個方法（`-32601`）時視為空清單。
    - Agent 的 `read_mcp_resource`、`get_mcp_prompt` 說明列出這些項目（`MAX_MCP_CATALOG_CHARS`）。執行前先比對清單，不在清單中的 uri 或 prompt 不會送到伺服器。
12. **MCP 遠端 OAuth**（`app/services/mcp_oauth.py`）：依 MCP 授權規格 `2026-07-28`，以授權碼 + PKCE（S256）與 `resource` 取得權杖。探索授權伺服器、選擇 client 與 scope 的步驟見 [`POST /api/mcp/servers/{server_id}/oauth/start`](api/mcp.md#post-apimcpserversserver_idoauthstart)，回呼的檢查見 [`GET /api/mcp/oauth/callback`](api/mcp.md#get-apimcpoauthcallback)。設計重點：
    - **中繼資料要對得上**：`issuer` 必須與用來組網址的 issuer 完全相同；受保護資源的 `resource` 必須和伺服器網址同一來源，路徑相同或是它的上層，否則拒絕。
    - **管理員填入的 client 只用在確認過的發行者**：`client_issuer` 沒有填，或和探索到的發行者不同時回傳 `400`，並列出探索到的發行者、授權端點與權杖端點供確認。管理頁先顯示發行者與主機，確認後才開啟授權頁面。
    - **動態註冊的 client 綁定核發它的 issuer**：授權伺服器變更時重新註冊，不沿用先前取得的 scope，原本的授權保留到回呼取得新權杖為止。
    - **擴充權限（step-up）**：連線收到 `403` 且 `error="insufficient_scope"` 時記下所需 scope，下次授權時合併進去。
    - **回呼不需登入**：靠一次性的 `state`（連同預期的 issuer 存在行程記憶體中 10 分鐘）與 `iss` 比對（RFC 9207）保護，不符時不換取權杖。發起授權的管理員必須仍是啟用中的管理員、工作階段沒有失效，伺服器網址與 OAuth 設定也沒有變更，否則回傳 `400` 且不儲存權杖。
    - **權杖**：加密存入 `oauth_tokens`，HTTP 請求帶 Bearer，只送往核發時的伺服器網址；快到期或連線收到 `401` 時以 refresh token 換新。「清除授權」同時取消尚未完成的授權，並清除記下的額外 scope。
    - **共用用戶端**：OAuth 端點的請求共用 `app/services/oauth_client.py`（SSRF 驗證、只跟隨同一來源的轉址、15 秒、256 KiB），自訂 API 工具的 client credentials 也使用它。
13. **Arazzo 工作流程**（`app/services/arazzo.py`）：匯入時下載 `sourceDescriptions` 的 OpenAPI 來源，把每個步驟的 `operationId`／`operationPath` 解析成操作，連同工作流程存入 `workflow_definition`。執行時依序呼叫步驟，以執行期運算式代入參數與主體，依 `successCriteria` 與 `onSuccess`／`onFailure` 決定下一步。支援的條件、動作與匯入上限見 [Arazzo 工作流程工具](api/api-tools.md#arazzo-工作流程工具)。設計重點：
    - **每一步都走 `execute_http_request`**：與一般工具同樣經 SSRF 驗證與憑證遮蔽。
    - **憑證只送往一個來源**：第一個需要驗證的步驟所在的來源；其他來源的步驟不帶憑證，並在步驟結果的 `note` 註明。
    - **條件**：`regex` 以線性時間的比對器執行；不支援的語法與 XPath 條件一律視為不成立。運算式超過 `MAX_REGEX_CHARS`（1,000）字元時，執行到這個條件工作流程就會失敗。匯入時發現的這些情況都列在 `warnings`。
    - **執行中的檢查**：呼叫端提供未宣告的輸入時回傳 `400`；每個步驟執行前確認工具仍然啟用而且沒有變更或刪除，否則停止。
    - **上限**：一次最多 50 個步驟、300 秒，避免 `goto` 或 `retry` 形成迴圈；處理的資料合計最多 `MAX_ARAZZO_VALUE_CHARS`（32 MiB）字元，條件與選取運算最多 `MAX_ARAZZO_WORK`（10,000,000）步。超過任一上限時工作流程失敗，並在結果中說明原因。
14. **MCP 工具定義與結果**（`app/services/mcp_tools.py`）：探索時略過不合規則或超過上限的工具，寫入日誌，並在探索的回應訊息中寫明項數。名稱、參數名稱與各項上限見 [`POST /api/mcp/servers/{server_id}/discover`](api/mcp.md#post-apimcpserversserver_iddiscover)。
    - **`inputSchema`**：以 `openapi_schema.py` 正規化成各家模型都接受的參數 schema（`$schema` 為 draft-04／06／07 時依舊版語意，其餘當 2020-12）。只解析工具定義內的 `$ref`，指向網路或其他文件的 `$ref` 不下載、該工具直接略過。
    - **`x-mcp-header`**（只在 HTTP 傳輸檢查）：只能放在從根結構只經 `properties` 到達的 string、integer、boolean 參數，名稱是 HTTP 欄位名稱且不分大小寫不重複。
    - **`title` 與 `annotations`**：`title` 用在說明與管理頁；`annotations` 依規格視為不可信的宣告，只在管理頁標成「唯讀」「可能變更資料」「會連到外部」，不影響呼叫前核准。
    - **工具結果**：交給模型前，圖片、音訊與內嵌資源的二進位內容換成說明文字，`resource_link` 只保留 uri、名稱與說明。有 `structuredContent` 時一併提供，與它相同的 JSON 文字區塊略過；`outputSchema` 不做驗證。
    - **`mcp_time` 範本**：同時支援兩個世代，宣告四個工具註記。