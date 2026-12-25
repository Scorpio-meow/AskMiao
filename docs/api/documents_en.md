# Knowledge-base documents `/api/documents`

[繁體中文](documents.md) | [English](documents_en.md)

> Conventions, permission levels and the error format are in the [API reference](../api_en.md).

## Contents

- [POST /api/documents/upload](#post-apidocumentsupload)
- [GET /api/documents/](#get-apidocuments)
- [POST /api/documents/{document_id}/regenerate-summary](#post-apidocumentsdocument_idregenerate-summary)
- [PUT /api/documents/{document_id}/summary](#put-apidocumentsdocument_idsummary)
- [DELETE /api/documents/{document_id}](#delete-apidocumentsdocument_id)
- [POST /api/documents/rebuild-index](#post-apidocumentsrebuild-index)
- [GET /api/documents/{document_id}/preview](#get-apidocumentsdocument_idpreview)
- [GET /api/documents/{document_id}/pages/{page}](#get-apidocumentsdocument_idpagespage)
- [GET /api/documents/upload-limits](#get-apidocumentsupload-limits)

> Every endpoint in this module requires **admin** access.

These actions write to the security log, with the admin who performed them:

| Event | When | Content |
|---|---|---|
| `ADMIN_DOCUMENT_UPLOADED` | Successful upload, one per document | Document id, filename, type, and chunk count |
| `ADMIN_DOCUMENT_SUMMARY_UPDATED` | Summary edited or regenerated | Document id, filename, whether it was regenerated |
| `ADMIN_DOCUMENT_DELETED` | Document deleted, including with `DELETE /api/admin/documents/{document_id}` | Document id, filename, and uploader |
| `ADMIN_DOCUMENT_DELETE_FAILED` | Error partway through a deletion; the database row may already be gone; level `WARNING` | Same as above, plus the exception class |
| `ADMIN_INDEX_REBUILT` | Index rebuilt; level `WARNING` when a document failed | Document count, vector chunk count, ids of failed documents, and how many source files were missing |
| `ADMIN_INDEX_REBUILD_FAILED` | A rebuild returned `500`; level `ERROR` | None |

## POST /api/documents/upload

Upload documents to the knowledge base. Each file goes through: name and extension checks → size check → text extraction (blank or garbled PDF pages are OCR'd by a vision model) → duplicate check → AI summary → saved to `documents` → chunked into `rag_chunks`, FAISS, and BM25.

**Request**: `multipart/form-data` with the field name `file`, repeatable, up to 10 files per request.

- **Supported extensions**: `.txt`, `.md`, `.markdown`, `.pdf`, `.docx`, `.pptx`, `.xlsx`, `.csv`, `.json`, `.jsonl`, `.yaml`, `.yml`, `.xml`, `.html`, `.htm`, `.log`, `.py`, `.js`, `.ts`, `.tsx`, `.jsx`, `.java`, `.cpp`, `.c`, `.sql`, `.sh`, `.ini`, `.env`, `.png`, `.jpg`, `.jpeg`, `.webp`. Images are turned into text by the OCR system model.
- **Size**: the per-file limit is `MAX_FILE_SIZE_MB` (10 MB in the template). The whole request body may be 10 × `MAX_FILE_SIZE_MB` MiB + 1 MiB; larger bodies get `413`, and a body that does not arrive in time gets `408`.
- **Permission**: the account is checked against the database before the body is read. Without a valid sign-in the response is `401`, and an account that is not currently an admin gets `403` (see [Large request bodies](../api_en.md#large-request-bodies)).
- **Office files**: a `.docx`, `.pptx`, or `.xlsx` whose total uncompressed size exceeds 200 MiB, that contains more than 10,000 files, or that compresses more than 100:1 (checked for each member and for the whole file once they exceed 10 MiB uncompressed) is rejected before parsing.
- **Scanned PDF pages**: rasterized at no more than 25 MP each.
- **File names**: spaces become underscores; a name already used by a file in the upload directory or by an existing document (including one whose original file is missing) gets a `_1`, `_2`, … suffix. Names containing `/`, `\`, `..`, `<`, `>`, `:`, `"`, `|`, `?`, or `*`, or longer than 255 bytes in UTF-8, are rejected.
- **Duplicates**: a file whose extracted text (with surrounding whitespace removed) is identical to an existing document's is a duplicate and is not stored again.
- **Chunking**:
  - JSON, JSONL, YAML, CSV, XLSX, and JS declarations are parsed into structured records that become one chunk each, with long records split into parts. See [Document Processing & Retrieval: structured data](../retrieval_en.md#structured-data) for the format.
  - Q&A in other formats becomes one chunk per pair; everything else is split recursively by `CHUNK_SIZE` / `CHUNK_OVERLAP`.
  - When the records would become more than 50,000 chunks, the whole file is handled as plain text with a `warning`; Q&A with more than 50,000 pairs is split recursively as well.

**Response**: `200 OK` with one result per file.

- `http_status`: the file's outcome.
- `qa_pairs`, `record_count`: the number of Q&A pairs and of structured records.
- `warning`: explains when a structured format failed to parse or exceeded the parse limit and was handled as plain text; `null` otherwise.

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

A file that cannot be stored has `http_status` `400` and the reason in `detail` (in Chinese), for example:

- It exceeds a parsing limit.
- It has more than `MAX_FILE_SIZE_MB` × 1,048,576 characters of text (at 10 MB, `文件的文字內容超過 10485760 字，請拆成較小的檔案`, "the document has more than 10485760 characters of text; split it into smaller files"); data files split into structured records are exempt.
- It is an invalid Office file or a password-protected PDF.
- It has no extractable text, including a PDF whose every page is an image while OCR is not configured or fails.
- It is an image and no OCR system model is set, or the image is broken or OCR fails.
- Its header does not match its declared type; `detail` is then only `安全驗證失敗: 上傳的檔案未通過安全檢查` (security check failed).

A file hit by an unexpected error has `http_status` `500` and no error code; `detail` is `檔案處理錯誤: 內部錯誤，請聯絡系統管理員` (during text extraction) or `內部錯誤，處理失敗。請聯絡系統管理員。` (in any other step), both meaning "internal error, contact the administrator".

The whole request fails with `422` (field validation failed) when there is no `file` field, and with `400` `單次最多只能上傳 10 個檔案` ("at most 10 files per upload") when there are more than 10 files.

## GET /api/documents/

List every document (`id`, `filename`, `file_type`, `description`, `uploaded_by`, `created_at`, `is_processed`). The full extracted text is not included, and no missing summaries are generated; give a document without a summary one with [`POST /api/documents/{document_id}/regenerate-summary`](#post-apidocumentsdocument_idregenerate-summary), or let an index rebuild fill it in.

`is_processed` is `false` while a document's index is not complete, for example during a rebuild or after the service stopped partway through; the document cannot be found by search until then. After startup the backend indexes these documents in the background; one whose indexing was cut short by a service stop 3 times in a row is no longer retried automatically, so rebuild the index, or delete the document and upload it again.

## POST /api/documents/{document_id}/regenerate-summary

Regenerate the AI outline and summary.

```json
{
  "message": "文件大綱與摘要重新生成成功",
  "document_id": 101,
  "description": "本文件說明差勤與請假制度……"
}
```

## PUT /api/documents/{document_id}/summary

Edit the summary. **Request body**: `{"description": "Custom summary"}`; **response**: `{"message": "文件大綱更新成功", "document_id": 101, "description": "Custom summary"}`.

## DELETE /api/documents/{document_id}

Delete a document: delete the database record and its chunks in one transaction, then remove its vectors and BM25 entries, and finally delete the uploaded file. An index write in progress never writes a deleted document's chunks back.

**Response**: `200 OK` `{"message": "文件刪除成功"}`; `404` `文件不存在` (document not found).

- **Deleting the database record fails**: the document and its chunks are all kept, and the request can be retried.
- **The record is deleted but removing it from the indexes fails**: it returns `500`. The document can no longer be found by search (deleting it again returns `404`), and the leftover vectors and BM25 entries are removed by the reconciliation at the next startup.

## POST /api/documents/rebuild-index

Rebuild the index from the documents in the database. Run it once after upgrading from 2.x; it takes longer the more documents you have.

Each document in turn goes through:

1. **Text extraction**: the text is extracted again when the uploaded file still exists, overwriting `documents.content`; when that fails or finds no text, the stored content is used. A document whose uploaded file is gone is chunked from the stored content as plain text and listed in `missing_source_files`; re-upload it.
2. **Missing summary**: a document without a summary gets an AI summary; existing summaries, including hand-edited ones, are kept.
3. **Chunk replacement**: the document is re-chunked and re-embedded with the current settings, and the new chunks replace its old ones.

During the rebuild and on failure:

- **Searches**: other documents stay searchable; only the document whose chunks are being replaced is briefly missing.
- **Failed documents**: listed in `failed_documents` (`document_id`, `filename`), and `message` mentions how many failed.
  - Failure before the old chunks are removed (more text than the [upload limit](#post-apidocumentsupload), summary, chunking): the document keeps them.
  - Failure while writing the new chunks after that: the document cannot be found and keeps `is_processed` as `false`; it is indexed automatically at the next startup, or you can rebuild again.
- **Documents deleted during the rebuild**: skipped and not counted in `document_count` or `failed_documents`.
- **Running it twice**: while a rebuild is running, or while the background indexing after startup is not finished, the response is `409` `索引重建或補建正在進行中，請等待完成後再試` ("the index is being rebuilt or backfilled; wait until it finishes and try again").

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

With no documents in the database it returns `{"message": "索引重建完成（沒有文件）", "document_count": 0, "chunk_count": 0, "qa_pairs_detected": 0, "records_detected": 0, "missing_source_files": [], "failed_documents": [], "timestamp": "..."}`.

## GET /api/documents/{document_id}/preview

Preview a knowledge-base document's original file in the same format as [`GET /api/chat/files/{file_id}/preview`](chat_en.md#get-apichatfilesfile_idpreview), with these differences:

- **Web page files**: shown as source code (`text`), with no isolated preview.
- **Images**: returned as the `pages` type, with 1 page.
- **Original file missing**: when it is not in `UPLOAD_DIR`, the text extracted into the database is returned instead: `{"type": "text", "text": "…", "truncated": false, "notice": "伺服器上找不到原始檔，以下是擷取出的文字"}` (`notice`: "the original file is not on the server; below is the extracted text").
- **Office files**: the parsing budget is the same as for admin uploads.
- **Status codes**: `404` `找不到這份文件` (document not found) when the document does not exist; likewise `429` when too many files are waiting to be processed.

## GET /api/documents/{document_id}/pages/{page}

Render page `page` of a PDF document (page 1 for an image) as a PNG, with the same rules and `429` cases as [`GET /api/chat/files/{file_id}/pages/{page}`](chat_en.md#get-apichatfilesfile_idpagespage); returns `404` `伺服器上找不到原始檔` (original file not found on the server) when the original file is missing.

## GET /api/documents/upload-limits

Returns the per-file upload limit as `{"max_file_size_mb": 25}`, taken from `MAX_FILE_SIZE_MB`. The frontend shows it and rejects files that are too large when they are picked; the server still checks in [`POST /api/documents/upload`](#post-apidocumentsupload).