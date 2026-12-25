# 知識庫文件 `/api/documents`

[繁體中文](documents.md) | [English](documents_en.md)

> 通用約定、權限層級與錯誤格式見 [API 參考](../api.md)。

## 目錄

- [POST /api/documents/upload](#post-apidocumentsupload)
- [GET /api/documents/](#get-apidocuments)
- [POST /api/documents/{document_id}/regenerate-summary](#post-apidocumentsdocument_idregenerate-summary)
- [PUT /api/documents/{document_id}/summary](#put-apidocumentsdocument_idsummary)
- [DELETE /api/documents/{document_id}](#delete-apidocumentsdocument_id)
- [POST /api/documents/rebuild-index](#post-apidocumentsrebuild-index)
- [GET /api/documents/{document_id}/preview](#get-apidocumentsdocument_idpreview)
- [GET /api/documents/{document_id}/pages/{page}](#get-apidocumentsdocument_idpagespage)
- [GET /api/documents/upload-limits](#get-apidocumentsupload-limits)

> 本模組所有端點都需要**管理員**權限。

下列操作寫入安全日誌，並記錄操作的管理員：

| 事件 | 時機 | 內容 |
|---|---|---|
| `ADMIN_DOCUMENT_UPLOADED` | 上傳成功，每份文件一筆 | 文件 id、檔名、類型與切塊數 |
| `ADMIN_DOCUMENT_SUMMARY_UPDATED` | 修訂或重新生成摘要 | 文件 id、檔名、是否為重新生成 |
| `ADMIN_DOCUMENT_DELETED` | 刪除文件，包括 `DELETE /api/admin/documents/{document_id}` | 文件 id、檔名與上傳者 |
| `ADMIN_DOCUMENT_DELETE_FAILED` | 刪除途中出錯，資料庫紀錄可能已經刪除；層級 `WARNING` | 同上，另附例外類別 |
| `ADMIN_INDEX_REBUILT` | 重建索引；有文件失敗時層級為 `WARNING` | 文件數、向量塊數、失敗的文件 id 與遺失原檔的份數 |
| `ADMIN_INDEX_REBUILD_FAILED` | 重建索引回傳 `500`；層級 `ERROR` | 無 |

## POST /api/documents/upload

上傳文件至知識庫。每個檔案依序經過：檔名與副檔名檢查 → 大小檢查 → 擷取文字（PDF 空白或亂碼頁以視覺模型 OCR）→ 重複內容檢查 → 生成 AI 摘要 → 存入 `documents` → 切塊並寫入 `rag_chunks`、FAISS 與 BM25。

**請求**：`multipart/form-data`，欄位名稱為 `file`，可重複帶入，單次最多 10 個檔案。

- **支援副檔名**：`.txt`、`.md`、`.markdown`、`.pdf`、`.docx`、`.pptx`、`.xlsx`、`.csv`、`.json`、`.jsonl`、`.yaml`、`.yml`、`.xml`、`.html`、`.htm`、`.log`、`.py`、`.js`、`.ts`、`.tsx`、`.jsx`、`.java`、`.cpp`、`.c`、`.sql`、`.sh`、`.ini`、`.env`、`.png`、`.jpg`、`.jpeg`、`.webp`。圖片交給 OCR 系統模型辨識成文字。
- **大小**：單檔上限為 `MAX_FILE_SIZE_MB`（範本 10 MB）；整個請求本文上限為 10 × `MAX_FILE_SIZE_MB` MiB + 1 MiB，超過回傳 `413`，沒有在時限內傳完回傳 `408`。
- **權限**：讀取本文之前先依資料庫檢查帳號，沒有有效的登入回傳 `401`，目前不是管理員回傳 `403`（見 [大型請求本文](../api.md#大型請求本文)）。
- **Office 檔案**：`.docx`、`.pptx`、`.xlsx` 解壓後總大小超過 200 MiB、內含超過 10,000 個檔案，或壓縮比超過 100（解壓後超過 10 MiB 的單一成員與整個檔案都檢查）時拒絕解析。
- **PDF 掃描頁**：點陣化時每頁最多 25 MP。
- **檔名**：空白換成底線；與上傳目錄中的檔案或既有文件的檔名相同時（含原檔已遺失的文件）自動加上 `_1`、`_2` 等後綴。含 `/`、`\`、`..`、`<`、`>`、`:`、`"`、`|`、`?`、`*` 或超過 255 位元組（UTF-8）時拒絕。
- **重複內容**：擷取出的文字（去除前後空白後）與既有文件完全相同時視為重複，不會重複建立。
- **切塊**：
  - JSON、JSONL、YAML、CSV、XLSX 與 JS 宣告解析成結構化記錄，逐筆成為片段，過長的記錄切成多段。格式見 [文件處理與檢索：結構化資料](../retrieval.md#結構化資料)。
  - 其他格式的 Q&A 一問一答成一個片段；其餘依 `CHUNK_SIZE` / `CHUNK_OVERLAP` 遞迴切塊。
  - 記錄切出的片段超過 50,000 個時，整份檔案改以純文字處理並附 `warning`；超過 50,000 組的 Q&A 也改為遞迴切塊。

**回應**：`200 OK`，逐檔回報結果。

- `http_status`：該檔的處理狀態。
- `qa_pairs`、`record_count`：Q&A 對與結構化記錄的數量。
- `warning`：結構化格式解析失敗或超過解析上限、改以純文字處理時的說明，其他時候為 `null`。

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

無法收錄的檔案，`http_status` 為 `400`，`detail` 說明原因，例如：

- 超過解析上限。
- 文字內容超過 `MAX_FILE_SIZE_MB` × 1,048,576 字（10 MB 時為 `文件的文字內容超過 10485760 字，請拆成較小的檔案`）；切成結構化記錄的資料檔不受此限。
- 無效的 Office 文件，或 PDF 有密碼保護。
- 沒有可擷取的文字，包括 PDF 每一頁都是圖片且 OCR 未設定或辨識失敗時。
- 上傳圖片但沒有指定 OCR 系統模型，或圖片損毀、OCR 辨識失敗。
- 檔案標頭與宣告的類型不符，這時只回傳 `安全驗證失敗: 上傳的檔案未通過安全檢查`。

發生未預期錯誤的檔案，`http_status` 為 `500`，不附錯誤代碼；`detail` 為 `檔案處理錯誤: 內部錯誤，請聯絡系統管理員`（擷取文字時）或 `內部錯誤，處理失敗。請聯絡系統管理員。`（其他步驟）。

整個請求失敗的情況：沒有 `file` 欄位時回傳 `422`（欄位驗證失敗），超過 10 個檔案時回傳 `400` `單次最多只能上傳 10 個檔案`。

## GET /api/documents/

列出所有文件（`id`、`filename`、`file_type`、`description`、`uploaded_by`、`created_at`、`is_processed`）。不含擷取出的完整文字，也不會補生成摘要；沒有摘要的文件可用 [`POST /api/documents/{document_id}/regenerate-summary`](#post-apidocumentsdocument_idregenerate-summary) 重新生成，或在重建索引時補上。

`is_processed` 為 `false` 表示這份文件的索引還沒完成，暫時搜尋不到，例如正在重建，或上次處理途中服務中斷。後端啟動後在背景補建這些文件的索引；補建時服務連續中斷 3 次的文件不再自動重試，可以重建索引，或刪除後重新上傳。

## POST /api/documents/{document_id}/regenerate-summary

重新生成 AI 大綱與摘要。

```json
{
  "message": "文件大綱與摘要重新生成成功",
  "document_id": 101,
  "description": "本文件說明差勤與請假制度……"
}
```

## PUT /api/documents/{document_id}/summary

手動修訂摘要。**請求主體**：`{"description": "自訂摘要內容"}`；**回應**：`{"message": "文件大綱更新成功", "document_id": 101, "description": "自訂摘要內容"}`。

## DELETE /api/documents/{document_id}

刪除文件：先在同一個交易中刪除資料庫紀錄與該文件的片段，再移除向量與 BM25 項目，最後刪除上傳原檔。進行中的索引寫入不會把已刪除文件的片段寫回知識庫。

**回應**：`200 OK` `{"message": "文件刪除成功"}`；找不到時回傳 `404` `文件不存在`。

- **刪除資料庫紀錄失敗**：文件與片段都保留，可以重試。
- **資料庫紀錄已刪除但移除索引失敗**：回傳 `500`。文件已經搜尋不到（再刪除一次會得到 `404`），殘留的向量與 BM25 項目在下次啟動校正時清除。

## POST /api/documents/rebuild-index

以資料庫中的文件完整重建索引。從 2.x 升級後需要執行一次，文件越多耗時越久。

逐份文件依序處理：

1. **擷取文字**：上傳原檔存在時重新擷取，並覆寫 `documents.content`；擷取失敗或沒有文字時改用資料庫內容。原檔已遺失的文件以資料庫內容當一般文字切塊，檔名列在 `missing_source_files`，建議重新上傳。
2. **補摘要**：替沒有摘要的文件生成 AI 摘要；既有摘要（含手動修訂的）保留。
3. **取代片段**：依目前的切塊設定重新切塊與建立向量，取代該文件原本的片段。

處理期間與失敗時：

- **查詢**：其他文件照常可查，只有正在取代片段的那份文件會短暫查不到。
- **失敗的文件**：列在 `failed_documents`（`document_id`、`filename`），`message` 也會註明失敗份數。
  - 移除舊片段之前失敗（文字內容超過 [上傳的上限](#post-apidocumentsupload)、生成摘要、切塊）：保留原本的片段。
  - 舊片段移除後寫入新片段才失敗：查不到，`is_processed` 維持 `false`，下次啟動時自動補建，也可以再次重建。
- **重建期間刪除的文件**：略過，不計入 `document_count` 與 `failed_documents`。
- **重複執行**：重建進行中，或啟動後的背景補建還沒完成時，回傳 `409` `索引重建或補建正在進行中，請等待完成後再試`。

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

## GET /api/documents/{document_id}/preview

預覽知識庫文件的原始檔，格式與 [`GET /api/chat/files/{file_id}/preview`](chat.md#get-apichatfilesfile_idpreview) 相同，差別如下：

- **網頁檔**：以原始碼（`text`）顯示，不提供隔離預覽。
- **圖片**：以 `pages` 類型回傳，只有 1 頁。
- **找不到原始檔**：`UPLOAD_DIR` 中沒有原始檔時，改回傳資料庫中擷取出的文字：`{"type": "text", "text": "…", "truncated": false, "notice": "伺服器上找不到原始檔，以下是擷取出的文字"}`。
- **Office 檔案**：解析預算與管理員上傳相同。
- **狀態碼**：文件不存在時回傳 `404` `找不到這份文件`；等待處理的檔案過多時同樣回傳 `429`。

## GET /api/documents/{document_id}/pages/{page}

把 PDF 文件的第 `page` 頁（圖片為第 1 頁）轉成 PNG，規則與 `429` 同 [`GET /api/chat/files/{file_id}/pages/{page}`](chat.md#get-apichatfilesfile_idpagespage)；找不到原始檔時回傳 `404` `伺服器上找不到原始檔`。

## GET /api/documents/upload-limits

回傳單檔上傳上限 `{"max_file_size_mb": 25}`，數值來自 `MAX_FILE_SIZE_MB`。前端用它顯示上限，並在選檔時先擋下過大的檔案；伺服器在 [`POST /api/documents/upload`](#post-apidocumentsupload) 仍會檢查。