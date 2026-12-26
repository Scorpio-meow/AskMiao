# 文件處理與檢索

[繁體中文](retrieval.md) | [English](retrieval_en.md)

> 文件如何擷取文字、切塊並寫入索引，以及混合檢索、重排與相關性門檻的流程。系統全貌見 [系統架構](architecture.md)。

## 文件擷取與切塊

```mermaid
flowchart TB
    Up["POST /api/documents/upload<br/>單次最多 10 個檔案"] --> Name["檔名與副檔名檢查<br/>32 種副檔名、危險字元"]
    Name --> Size["大小檢查<br/>MAX_FILE_SIZE_MB"]
    Size --> Ext["擷取文字與結構化記錄<br/>依副檔名分派，只解析一次"]
    Ext --> Dup{"內容與既有文件相同？"}
    Dup -->|是| Skip["回報 duplicate"]
    Dup -->|否| Sum["AI 摘要<br/>未指定系統模型或呼叫失敗時改用規則摘要"]
    Sum --> Save["寫入 documents"]
    Save --> Split{"切塊策略"}
    Split -->|解析出結構化記錄| Rec["每筆記錄一個片段<br/>過長時切成多段並重複標頭"]
    Split -->|非結構化格式且為 Q：/A：| QA["一問一答一個片段<br/>超過 CHUNK_SIZE 時改用遞迴切塊"]
    Split -->|其他| Rcs["遞迴切塊<br/>CHUNK_SIZE / CHUNK_OVERLAP"]
    QA & Rec & Rcs --> Index["寫入 rag_chunks、FAISS、BM25"]
```

### 文字擷取

| 格式 | 擷取方式 |
|---|---|
| PDF | PyMuPDF 擷取文字，無法讀取時以 pypdf 備援；空白、亂碼與掃描頁送 OCR，細節見表後 |
| DOCX | 依文件中的順序輸出段落與表格（每列以 `\|` 串接），表格留在所屬標題下。套用「標題 1」至「標題 6」（Heading 1 到 6）或「標題」（Title）樣式的段落輸出成 Markdown 標題（`#` 到 `######`），供切塊時判斷章節。合併儲存格的文字在它橫跨的每一格重複輸出，整份文件重複的部分最多 `MAX_MERGED_CELL_REPEAT_CHARS`（1,000,000）字元，用完後只保留第一次出現的文字 |
| PPTX | 逐頁投影片文字（含群組內的圖形與表格），以及每頁的備忘稿 |
| XLSX | 以唯讀模式逐工作表讀取，每個工作表的第一個非空列為表頭，後面每列成為一筆結構化記錄；沒有資料列時逐列以 `\|` 串接 |
| CSV | 第一個非空列為表頭，後面每列成為一筆結構化記錄；沒有資料列時逐列以 `\|` 串接 |
| JSON、JSONL、YAML | 解析成結構化記錄（見下方「結構化資料」）。YAML 沒有加引號的 `12:30` 這類值保留為文字 |
| JS、TS、JSX、TSX | 含 `const x = [...]`、`module.exports = {...}` 這類宣告且右側是嚴格 JSON 時解析成結構化記錄；否則以程式碼文字讀取 |
| PY、INI、ENV、SQL | 以文字讀取，Base64 圖片與 SVG 以佔位字取代；JS、TS、JSX、TSX、JSON、JSONL、YAML 未解析成結構化記錄時也是如此 |
| HTML | 以 `app/core/html_text.py` 單次線性掃描去除標籤、`script`、`style` 與 `noscript` 後的文字 |
| JAVA、CPP、C、SH 與其他文字檔 | 依序嘗試 UTF-8、UTF-8 BOM、Big5、GBK、GB2312、Latin-1 編碼讀取，不取代 Base64 圖片與 SVG |
| PNG、JPG、JPEG、WebP | 以 Pillow 解碼（`app/services/image_files.py`），依 EXIF 轉正，超過 `MAX_OCR_PIXELS`（25 MP）時等比縮小，轉成 PNG 交給 OCR 系統模型。沒有指定 OCR 模型、圖片損毀、像素超過 Pillow 的解壓縮炸彈上限，或 OCR 沒有回傳文字時拒絕上傳。預覽以單頁顯示，最長邊不超過 `FILE_PREVIEW_PAGE_MAX_PIXELS` |

PDF 的字形修正與 OCR：

- **替代字形**：擷取前先替內嵌 TrueType 字型中 ToUnicode 沒有對應（或對到 U+FFFD）的替代字形補上對應，依字型 GSUB 的單一替換反查原本的字元。例如 Illustrator 輸出的 Noto Sans TC 數字，否則會擷取成「俸」這類字。
- **送 OCR 的頁面**：
  - 空白或判定為亂碼的頁面。
  - 蓋了文字章或頁首的掃描頁：文字去掉空白後少於 `OCR_SPARSE_PAGE_MAX_CHARS`（200 字），而且圖片蓋住至少 `OCR_IMAGE_COVERAGE_RATIO`（一半）版面。OCR 未設定或辨識失敗時改用原本的文字層。
- **模型**：頁面以 150 DPI 轉成圖片，交給管理員指定的 PDF OCR 系統模型辨識（見 [設定參考：系統模型](configuration.md#系統模型)），未指定時不做 OCR。
- **點陣化與平行**：在解析行程中逐頁點陣化，每頁最多 25 MP，超過時降低解析度。只有模型呼叫最多 4 頁平行，並交回主事件迴圈經共用的 LLM 用戶端送出。
- **頁數上限**：聊天附件最多 OCR 20 頁，完全沒有文字的頁先用掉額度，再輪到上述的掃描頁；管理員上傳不限。
- **逾時**：每頁最多等 `OCR_PAGE_TIMEOUT_SECONDS`（120 秒），超過時取消呼叫，當作辨識失敗。
- **拒絕**：沒有任何一頁擷取到文字（例如 OCR 未設定或辨識失敗），或有密碼保護。

擷取前的檢查與上限：

- **檔頭**：依宣告的類型檢查檔頭特徵。
- **資源預算**：管理員上傳與聊天附件各用一組（`app/core/limits.py` 的 `ExtractionLimits`，呼叫端必須指定），聊天附件的小得多，數值見 [設定參考：資源上限](configuration.md#資源上限)。
- **壓縮炸彈**：OOXML（DOCX、PPTX、XLSX）先檢查 ZIP 的成員數、成員宣告的解壓大小合計與壓縮比。聊天附件的 DOCX、PPTX 另外加總會建成 DOM 的 XML 部件（依 `[Content_Types].xml` 判斷，另含 `.rels` 與內容開頭就是 XML 的部件），改副檔名無法繞過。
- **聊天附件**：
  - JSON、JSONL、YAML 與 JS 宣告超過 2,000,000 字時不解析，改以純文字處理並只做線性的雜訊清除。
  - 解析與文字辨識各有名額，超過時排隊，見 [對話檔案的解析名額](agent.md#對話檔案)。
  - 等待的檔案太多或等太久、超過預算，或無法讀取（例如無效的 Office 文件、PDF 有密碼保護或沒有可擷取的文字）時不讀取內容，改以一段說明告知模型。
- **管理員上傳**：擷取不出文字時回報失敗並刪除暫存檔。
- **文字長度**：
  - 沒有解析成結構化記錄的文件，文字超過 `MAX_FILE_SIZE_MB` × 1,048,576 字元時同樣回報失敗（該檔案的 `http_status` 為 `400`），需要拆成較小的檔案再上傳；重建索引時遇到這種文件則列為失敗，並保留原本的片段。
  - XLSX 與 PPTX 輸出成純文字時，超過 20,000,000 字元與檔案大小 8 倍中較大的值也會拒絕，聊天附件同樣適用。
- **線性時間**：SVG 去除、JSON 宣告抽取、Q&A 切分與目錄行清理都以線性時間實作，惡意構造的輸入不會觸發二次時間的正規式回溯。

### 結構化資料

JSON、JSONL、YAML、JS 宣告、CSV 與 XLSX 由 `app/services/structured_data/` 解析一次，產生 `ExtractionResult`（渲染後的文字、記錄清單、格式與警告）。渲染後的文字存入 `documents.content`，供摘要與重複檢查；記錄清單直接交給切塊。聊天附件只使用渲染後的文字。

- **記錄的界定**：
  - 根層級是陣列時每個元素一筆（JSONL 每行一筆，空白行略過）。YAML 有多份文件時視為陣列。
  - 根層級是物件時，每個「物件陣列」屬性各自是一組記錄，其餘頂層欄位合成一筆 `[上下文]` 記錄；沒有物件陣列時整個物件是一筆。
  - 陣列中的純量元素各自成為一筆只有值的記錄；根層級就是純量時當作一般文字。
- **欄位**：使用原始欄位名，以 `key: 值` 逐行輸出。巢狀物件攤平成點路徑（`contact.email`），物件陣列寫成 `items[0].name`，純量陣列以逗號串接；`null` 與空字串不輸出。日期輸出為 ISO 格式（午夜時只輸出日期），整數值的浮點數輸出為整數，布林值輸出為 `true` / `false`。
- **表格**：表頭的空白名稱，XLSX 以欄位字母、CSV 以從 1 起算的欄序號代替，重複名稱加上 `_2`、`_3`；空白儲存格不輸出；列號與試算表上看到的一致。
- **雜訊**：值中的 Base64 圖片與 SVG 換成佔位字但保留欄位；領域設定檔 `record_ignore_fields` 列出的欄位（不分大小寫）整個略過。
- **標頭與識別欄位**：每筆記錄的第一行是標頭，例如 `[記錄 3]`、`[data 記錄 3]`、`[第 5 列]`、`[工作表1 第 5 列]`，後面接上 `record_label_fields` 中第一個有值的欄位。這個值與標頭中的組名、工作表名稱都依 `MAX_RECORD_LABEL_CHARS`（80 字）截斷。記錄之間以 `\n\n---\n\n` 分隔。
- **連結**：以 `http://`、`https://` 開頭的值收進 `links`，每個片段最多 `MAX_RECORD_CHUNK_LINKS`（50）個、合計最多 `MAX_RECORD_CHUNK_LINK_CHARS`（3,000）字元。切成很多段的記錄，每段的合計上限更低，但不低於 `CHUNK_SIZE` 與 3,000 中較小的值。
- **解析失敗**：下列情況改以純文字切塊，並在上傳結果附上 `warning`。JS 宣告解析失敗時視為一般程式碼，不提示。
  - 「結構化解析失敗，已改用純文字處理」：解析失敗，或 YAML 含有別名（`*名稱`）、`%TAG` 宣告，或以 `!!int`、`!!float` 標記的 60 進位數字。
  - 「內容超過結構化解析上限，已改用純文字處理」：展開後的文字超過 `MAX_STRUCTURED_TEXT_CHARS`（20,000,000）字元與原始大小 `MAX_STRUCTURED_TEXT_EXPANSION`（8）倍中較大的值；切出超過 `MAX_DOCUMENT_CHUNKS`（50,000）個片段；或標頭太長，留給內容的空間不到 `CHUNK_SIZE` 的十分之一。

### AI 摘要

上傳、重新生成摘要，以及重建索引遇到沒有摘要的文件時，以管理員指定的文件摘要系統模型與思考程度生成兩三句的繁體中文摘要，說明文件類型、主題與涵蓋的重點。

- **上限**：整次呼叫最多 `DOCUMENT_SUMMARY_TIMEOUT_SECONDS`（120 秒），摘要最多保留 `MAX_DOCUMENT_SUMMARY_CHARS`（600 字）。
- **樣本**：長文件取開頭、中段與結尾各一段；結構化資料另附上記錄數、格式與欄位名稱。
- **規則摘要**：未指定系統模型時不呼叫模型，直接使用規則摘要；模型呼叫失敗時也改用它。規則摘要依領域設定檔的 `summary_fallback` 過濾雜訊。結構化資料直接使用記錄數與欄位名稱（最多 `MAX_SUMMARY_FIELD_NAMES` 個），只有資料庫內容可用時（重新生成摘要、知識庫目錄）改為計數記錄標頭。
- **知識庫目錄**：摘要也組成 `search_knowledge_base` 工具說明中的知識庫目錄，幫助 Agent 判斷該查哪份文件，每次呼叫模型都會送出。沒有摘要的文件在目錄中只用規則摘要，不呼叫模型。
  - 每份摘要取前 600 字，跳脫特殊字元後仍超過 `MAX_KB_CATALOG_SUMMARY_CHARS`（800 字）時再縮短。
  - 整份目錄以 `MAX_KB_CATALOG_CHARS`（4,000 字）為上限，超過時只列出前面的文件並告知其餘份數。

### 切塊策略

依內容種類切塊：

- **一般文件**：以 `RecursiveCharacterTextSplitter` 切塊，分隔符號依序為段落分隔線、空行、換行、中文句末與句中標點（`。！？；：，`）、英文標點與空白。
- **Q&A**（只在非結構化格式中偵測）：一問一答一個片段。整組問答超過 `CHUNK_SIZE` 時改以上述切塊器切開，段落之間有 `CHUNK_OVERLAP` 的重疊；超過 `MAX_DOCUMENT_CHUNKS`（50,000）組問答時，整份文件改用一般切塊。
- **結構化記錄**：不超過 `CHUNK_SIZE` 時整筆一個片段。過長時以整行欄位為單位切成多段，單一欄位的值本身過長時再以上述切塊器切開；每段都重複標頭並加上 `（2/3）`，段落之間不重疊。
- **PDF**：依擷取時加上的頁碼標記逐頁切塊，每個片段記下 `page`。只有佔位文字（例如「[本頁為圖檔或無可提取純文字]」）的頁面不建片段；有文字的頁面超過 50,000 頁時不逐頁切塊，也不記 `page`。

不超過 `CHUNK_SIZE` 的 Q&A 與結構化記錄的每一段都標記為 `preserve_whole`，不再交給一般切塊。`chunk_index` 在整份文件中連續編號（結構化記錄與 Q&A 也是），引用卡片的「段落 N」與答案評估都以它辨識片段。

每個片段同時記下開頭所在的章節路徑 `section`，依據與量測見 [ADR-0009](adr/0009-section-headers-production-rerank-and-extraction-fixes.md)：

- **章節來源**：Markdown 標題（`#` 到 `######`，DOCX 的標題樣式也會轉成這種寫法）與法規的「第 X 編／章／節」「第 X 條」（含「第 7-1 條」「第十條之一」）。PDF 的章節會跨頁延續；路徑超過 `MAX_SECTION_PATH_CHARS`（120 字）時只留後段。
- **檢索文字**：向量、BM25 與重排看到的內容。第一行是「檔名（不含副檔名） > 章節路徑」，例如「大眾捷運法 > 第 一 章 總則 > 第 4 條」，接著是片段內容，所以只寫著「違反前條規定者……」的片段也帶得到是哪部法規、哪一條。結構化記錄與 Q&A 只加檔名。
- **片段原文**：交給模型的內容、引用與精確比對仍用片段原文，`search_knowledge_base` 另回傳 `section` 與 `page`。

重建索引時逐份處理，其他文件照常可查：

- **文字**：原始檔還在 `UPLOAD_DIR` 的文件重新擷取並覆寫 `documents.content`。原始檔已遺失的文件改以資料庫內容當一般文字切塊，並列在回應的 `missing_source_files`；重新擷取失敗或擷取不出文字時，同樣改用資料庫內容。
- **摘要**：保留既有摘要（含管理員手動修訂的），只替沒有摘要的文件生成。
- **順序**：每份文件完成擷取、摘要與切塊後，才標成未處理（`is_processed` 為 false）、移除舊片段並寫入新片段，寫完再標成已處理。
- **失敗**：列在 `failed_documents`。切塊完成前就失敗的文件（例如文字超過上限）保留舊片段；在寫入索引時失敗的文件，舊片段已移除，維持未處理而且沒有任何片段，下次啟動後端或再執行一次重建時重新建立。重建期間被刪除的文件不算失敗，也不計入處理的份數。
- **重複呼叫**：重建或啟動後的補建進行中時，再次呼叫回傳 `409`。

## 片段儲存與索引一致性

片段以資料庫 `rag_chunks` 為準，FAISS 使用 `IndexIDMap2(IndexFlatIP)`、BM25 使用 `doc_id` 欄位，兩者都以 chunk_id 對應。這取代了 2.x 依清單位置對齊的做法，背景見 [ADR-0005](adr/0005-chunk-id-index-and-database-source-of-truth.md)。

### 寫入順序

新增文件時先在鎖外計算所有片段的向量（可能需要數分鐘，期間檢索不必等待），接著在同一把鎖（`vector_store.lock`）內依序：

1. 確認片段所屬的文件仍存在，略過已刪除文件的片段與向量。
2. 寫入 `rag_chunks` 並 flush 取得 chunk_id（尚未 commit），再確認一次文件仍存在；這段期間有文件被刪除時復原，略過它的片段後重做。
3. 以 chunk_id 加入 FAISS。
4. commit 資料庫交易；失敗時從 FAISS 移除剛加入的向量並拋出例外。
5. 加入 BM25，最後把 FAISS 與中繼資料寫回檔案（先寫暫存檔再取代）。

檢索與寫入都持有同一把鎖，並在背景執行緒中執行，不阻塞事件迴圈。下列順序確保與刪除同時進行的索引寫入不會把片段寫回知識庫：

- **寫入**：持鎖後才確認片段所屬的文件仍在 `documents` 中。
- **刪除**：在同一個交易中刪除 `documents` 紀錄與 `rag_chunks`，commit 成功後才從記憶體、FAISS 與 BM25 移除片段，最後刪除原始檔。commit 失敗時文件與片段都保留，可以再刪除一次。

### 啟動時校正

| 狀況 | 處理 |
|---|---|
| `rag_chunks` 中有所屬文件已不存在的片段 | 刪除孤立片段 |
| `rag_chunks` 中有 `is_processed` 不為 true 的文件的片段（寫入索引時中斷） | 載入索引前刪除這些片段，再依最後一列重新建立 |
| FAISS 有資料庫沒有的 chunk_id | 移除多餘向量 |
| 資料庫有 FAISS 沒有的 chunk_id | 補算缺少的向量 |
| BM25 的 chunk_id 與資料庫不一致 | 依資料庫重建 BM25 |
| BM25 的斷詞簽章（規則版本、主詞典雜湊、領域詞雜湊）與目前設定不同 | 依資料庫重建 BM25 |
| FAISS 是 2.x 依位置對齊的舊格式 | 改名為 `*.legacy.bak`，需執行一次完整重建 |
| FAISS 維度與目前嵌入模型不同 | 改名為 `*.mismatch.bak`，依資料庫補算全部向量 |
| `documents` 中 `is_processed` 不為 true 的文件（上傳或重建時未完成索引） | 服務開始接受連線後，在背景逐份重新擷取（原始檔已遺失時改用資料庫內容）、切塊並建立索引，完成後標記為已處理；PDF 的空白或亂碼頁可能呼叫 PDF OCR 系統模型。完成前這些文件搜尋不到，其他文件照常可查 |

補建同一份文件時服務連續中斷 `MAX_STARTUP_INDEX_ATTEMPTS`（3）次後，下次啟動不再自動重試，並寫入錯誤日誌。這時執行一次「重建索引」，仍然失敗就刪除文件後重新上傳。正常關閉後端不計入次數，補建失敗但服務沒有中斷時次數歸零。

### 三種重建方式

| 操作 | 範圍 | 會重新呼叫 LLM | 適用情境 |
|---|---|---|---|
| 重新啟動後端 | 只補齊差異，並在背景補建未完成索引的文件 | 不生成摘要；補建的 PDF 可能呼叫 OCR 系統模型 | 索引檔遺失或與資料庫不一致 |
| `POST /api/admin/vector-store/reindex` | 以現有片段重算全部向量、重建 BM25 | 否 | 懷疑向量損毀 |
| `POST /api/documents/rebuild-index` | 逐份重新擷取、切塊與建立索引，並替沒有摘要的文件生成摘要 | 只對沒有摘要的文件 | 從 2.x 升級、修改切塊設定 |

刪除文件時只移除該文件的片段與向量；`DELETE /api/admin/vector-store/clear` 會清空全部片段與索引，但保留文件紀錄。

## 混合檢索與重排

```mermaid
flowchart LR
    Query["查詢"] --> FAISS["FAISS 向量搜尋<br/>TOP_K 筆"]
    Query --> BM25["BM25<br/>jieba 詞＋漢字單字＋漢字雙字，以 OR 組合，TOP_K 筆"]
    Query --> Exact["精確比對<br/>網址／貼文 ID／日期／@帳號"]
    FAISS --> RRF["RRF 融合：Σ 1 / (RRF_K + 名次)<br/>取前 RERANK_TOP_K 筆"]
    BM25 --> RRF
    RRF --> Rerank["Cross-Encoder 重排<br/>RERANKER_MODEL（必要元件）"]
    Exact --> Rerank
    Rerank --> Floor{"最高的重排機率 ≥ RERANK_BEST_RELEVANCE_THRESHOLD？"}
    Floor -->|是| Gate{"重排機率 ≥ RERANK_RELEVANCE_THRESHOLD？<br/>網址、貼文 ID 精確比對者免檢"}
    Floor -->|否，也沒有網址或貼文 ID 比對結果| None
    Gate -->|通過| Top["取前 FINAL_K 筆"]
    Gate -->|全部未通過| None["回報「知識庫中查無相關資料」"]
```

1. **兩軌檢索**：向量（`BAAI/bge-small-zh-v1.5`，內積索引、向量經 L2 正規化）與 BM25（Whoosh BM25F）每次必跑，各取 `TOP_K` 筆。依據與量測見 [ADR-0007](adr/0007-han-ngram-bm25-and-passage-level-evaluation.md)。
   - **BM25 的三個欄位**：jieba 詞、漢字單字與相鄰兩個漢字（只取漢字連續區段，不跨標點與英數字）。查詢在三個欄位產生的詞項以 OR 組合、BM25F 合併計分。
   - **切錯詞時**：例如繁體的「大眾捷運系統」被切成「大眾捷／運系統」，仍可由單字與雙字對上；雙字欄位讓字序相連的片段排在字散落的片段前面。
   - **詞欄位**：轉小寫（查 `mes` 對得到 `MES`），主詞典可用 `JIEBA_DICTIONARY` 替換，領域詞來自領域設定檔。
2. **RRF 融合**：分數 = Σ 1 / (`RRF_K` + 名次)，名次從 1 起算，不加權，以 chunk_id 辨識同一片段，取前 `RERANK_TOP_K` 筆。只有單一軌道找到的片段也能進入候選。
3. **精確比對**：查詢含下列內容時，另外掃描所有片段，比對結果依分數取前 `RERANK_TOP_K` 筆進入重排。
   - **網址與 `/post/<ID>`**：比對結果標記為 `pinned`，排在最前面，且不受相關性門檻限制。
   - **日期**（`2025-10-22`、`2025/10/22`、`2025年10月22日`、`民國114年10月22日`）：和 `filter_and_count_records` 用同一套寫法比對（西元的連字號、斜線與年月日，補零與不補零，以及民國年），前後不能緊接數字。一次查詢最多比對其中 `MAX_QUERY_DATES`（31）個不同的日期。
   - **`@帳號`**：`@` 前面不能接英數字或點，所以 email 不算。
   - 日期與 `@帳號` 的比對結果只加入候選，仍依分數排序並受門檻限制。以前的版本連日期也釘選，同一天的片段多於候選數時，會把真正相關的片段擠出前 `FINAL_K` 名，見 [ADR-0009](adr/0009-section-headers-production-rerank-and-extraction-fixes.md)。
4. **重排**：Cross-Encoder 為每個候選輸出相關機率。
   - **sigmoid**：模型本身沒有 sigmoid 輸出層時才補上。設定 `RERANKER_OPENVINO_DEVICE` 改用 OpenVINO 編譯的模型時固定補上，且必須同時設定 `RERANKER_OPENVINO_MAX_LENGTH`，否則啟動失敗。
   - **混合分數**：排序用的分數 = `RERANK_WEIGHT` × 重排機率 + (1 − `RERANK_WEIGHT`) × 候選原分數。融合結果的原分數是 RRF 分數除以最高分，精確比對的原分數是比對分數。
5. **查無下限與相關性門檻**：兩者都只看重排機率。
   - **下限**：這次檢索最高的重排機率低於 `RERANK_BEST_RELEVANCE_THRESHOLD` 時，整次視為查無資料，只留網址與貼文 ID 的比對結果。
   - **門檻**：達到下限時，再以 `RERANK_RELEVANCE_THRESHOLD` 逐片段檢查，通過者取前 `FINAL_K` 筆。
   - **查無**：沒有任何片段留下時，`search_knowledge_base` 回傳「知識庫中查無相關資料」。
   - **分開的原因**：調高門檻雖然也能讓明顯沒有的問題查無資料，卻會一併截掉相關但分數低的片段；下限只在最高分也很低時才作用。範本值 0.065 的依據見 [ADR-0009](adr/0009-section-headers-production-rerank-and-extraction-fixes.md#後續查無下限)。
6. **限定文件**：指定 `target_document` 時，檢索前先找出 `source` 或 `original_filename` 包含該字串（不分大小寫）的片段，三種檢索都只在這些片段中進行，兩軌各在指定文件內取 `TOP_K` 筆。
   - 向量搜尋只對這些 chunk_id 計分（CPU 索引以 `IDSelectorBatch` 限定），BM25 以 `doc_id` 篩選，精確比對只掃描這些片段。
   - 查不到時回報「指定文件《<target_document>》中查無相關資料」，不會改用全庫結果。
7. **失敗處理**：重排或 BM25 失敗時直接拋出例外，工具回傳錯誤代碼，不會把未過濾、或只剩向量一軌的結果交給模型。寫入後 BM25 的 searcher 沒能重新開啟時，下一次查詢再開一次，仍失敗就回報錯誤。

**檢索評估**：`evaluator.py` 以與線上相同的流程（重排後套用門檻）計算指標，操作步驟見 [設定參考：校準相關性門檻](configuration.md#校準相關性門檻)。

- **文件層級**：hit@k、recall@k 與 MRR；反例（`"relevant_sources": []`）計算拒絕率。
- **片段層級**：題目標註 `relevant_passages`（短原文片段）時，另計 precision@k、nDCG@k、原文片段 recall@k、MRR 與候選召回（重排前的候選是否已包含正解，用來分辨召回與排序問題）。
- **執行方式**：`scripts/evaluate_retrieval.py` 預設在索引副本上以唯讀模式執行，索引與資料庫不一致或斷詞簽章不符時拒絕執行。`--corpus` 改以指定目錄的文件在暫存 SQLite 與暫存索引上建立知識庫，不碰正式資料；`--relevance-thresholds` 對同一次重排結果比較多個門檻。
- **內建基準**：`backend/eval/corpus/` 與 `backend/eval/corpus_golden.jsonl`，題組 173 題，其中 54 題是反例。語料有 Markdown、純文字、JSONL 與 CSV，另有一份每頁都有頁首頁尾的三頁 PDF（有一條條文跨頁）、一份有標題樣式與表格的 DOCX、一份日期寫成斜線的 CSV。

**答案評估**：檢索指標好，不代表最後的回答對。`scripts/evaluate_answers.py` 在暫存 SQLite 上以 `--corpus` 的文件建立知識庫，用指定的真實模型跑完整的研究迴圈，每題重跑 `--runs` 次，再由 `app/rag/answer_evaluator.py` 判分。必填的 `--allow-web` 決定是否上網，`true` 時使用 `.env` 或環境變數的 `WEB_SEARCH_ENDPOINT`；`--block-web-after-kb` 明確指定 `BLOCK_WEB_TOOLS_AFTER_KB`，不沿用 `.env`。判分項目：

- **答案事實**：題組的 `facts` 每一組至少要出現一種寫法。比對前先正規化（NFKC、小寫、去空白、去千分位逗號、去 `[n]`、「台」改「臺」），數字前後不能接著其他數字，「500」不會命中「5,500」、「3日」不會命中「13日」。
- **引用**：引用的來源要包含正解文件；另外統計引用的片段是否包含正解原文。片段以（檔名, `chunk_index`）辨識；一般文字片段連同前後各一段算作引用的原文（模型看得到 `context_before`／`context_after`），結構化記錄與 Q&A 只算引用的那一筆。
- **有沒有查**：至少呼叫一次知識庫工具。
- **網路題**（`"needs_web": true`）：`relevant_sources` 與 `relevant_passages` 留空並列出 `facts`；改為要求至少搜尋一次網路、引用網頁來源，評分模型拿到的是正解事實與引用網頁的摘要。題組 `backend/eval/answer_web_golden.jsonl` 收錄三類題目：
  - 穩定的公開事實。
  - 不可能有答案的未來事件（反例）。
  - 和公司制度相近、但答案只在網路上的公開法規（`web_near_domain`），用來看 `BLOCK_WEB_TOOLS_AFTER_KB` 會不會因為知識庫回傳了不相關的片段而擋掉聯網。
- **評分模型**（`--judge-model`，必填，反例只能靠它判定）：交給它正解事實、包含正解的段落全文，以及回答實際引用的片段原文，判定 `correct`、`partial`、`wrong` 或 `refused`。
  - 回答中的細節能在引用片段中找到就不扣分，兩邊都找不到的具體數字或規定才算沒有根據。
  - 反例題只要明說查不到就判 `refused`，補充知識庫中相關、但不是使用者所問項目的規定也不扣分。

通過條件與報表：

- **通過**：正例要事實、引用、有查與評分都通過才算過；反例要判為 `refused`。
- **報表**：列出各題型通過率、失敗原因，以及每題「全過、時過時不過、全不過」的穩定度，數字類的硬事實不用多數決。另外列出耗時與輪數的中位數和最大值、第一個字出現的中位數時間、每題網路搜尋次數、同一題重複的搜尋次數、知識庫題也上網的比例，以及回答中有數字不在引用原文的比例（見 [ResearchSession](agent.md#researchsession單次提問的狀態)）。
- **內建題組**：`backend/eval/answer_golden.jsonl` 涵蓋 `corpus_golden.jsonl` 的全部題目，另加計算、比較、跨文件、錯誤前提、計數、縮寫與容易被一般知識補答的反例；量測結果見 [ADR-0008](adr/0008-answer-level-evaluation-and-search-guards.md)。