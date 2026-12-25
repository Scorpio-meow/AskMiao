# Document Processing & Retrieval

[繁體中文](retrieval.md) | [English](retrieval_en.md)

> How documents are extracted, chunked and indexed, and how hybrid retrieval, reranking and the relevance threshold work. For the whole system, see [Architecture](architecture_en.md).

## Contents

- [Document extraction and chunking](#document-extraction-and-chunking)
  - [Text extraction](#text-extraction)
  - [Structured data](#structured-data)
  - [AI summaries](#ai-summaries)
  - [Chunking strategy](#chunking-strategy)
- [Chunk storage and index consistency](#chunk-storage-and-index-consistency)
  - [Write order](#write-order)
  - [Reconciliation at startup](#reconciliation-at-startup)
  - [Three ways to rebuild](#three-ways-to-rebuild)
- [Hybrid retrieval and reranking](#hybrid-retrieval-and-reranking)

## Document extraction and chunking

```mermaid
flowchart TB
    Up["POST /api/documents/upload<br/>up to 10 files"] --> Name["Name and extension checks<br/>32 extensions, dangerous characters"]
    Name --> Size["Size check<br/>MAX_FILE_SIZE_MB"]
    Size --> Ext["Extract text and structured records<br/>dispatched by extension, parsed once"]
    Ext --> Dup{"Same content as an existing document?"}
    Dup -->|yes| Skip["Report duplicate"]
    Dup -->|no| Sum["AI summary<br/>rule-based when no system model is chosen or the call fails"]
    Sum --> Save["Save to documents"]
    Save --> Split{"Chunking strategy"}
    Split -->|Structured records parsed| Rec["One chunk per record<br/>long records split with a repeated header"]
    Split -->|Unstructured format in Q：/A： form| QA["One chunk per Q&A pair<br/>recursive splitting past CHUNK_SIZE"]
    Split -->|Everything else| Rcs["Recursive splitting<br/>CHUNK_SIZE / CHUNK_OVERLAP"]
    QA & Rec & Rcs --> Index["Write rag_chunks, FAISS, BM25"]
```

### Text extraction

| Format | How |
|---|---|
| PDF | PyMuPDF text extraction; before extracting, alternate glyphs in embedded TrueType fonts that the ToUnicode map leaves unmapped (or maps to U+FFFD) get a mapping found by reversing the font's GSUB single substitutions, such as the Noto Sans TC digits Illustrator exports, which would otherwise come out as characters like 俸; blank or garbled pages are rendered at 150 DPI and recognized by the PDF OCR system model an admin chose (see [configuration reference: system models](configuration_en.md#system-models)); with none chosen there is no OCR. Pages are rasterized one at a time on the document's thread, at most 25 MP each (larger pages get a lower resolution), and only the model calls run up to 4 pages in parallel, handed back to the main event loop and sent through the shared LLM client; chat attachments are OCR'd for at most 20 pages, admin uploads without a limit; each page waits at most `OCR_PAGE_TIMEOUT_SECONDS` (120 seconds), after which the call is cancelled and the page counts as failed. A PDF where no page yields text (for example when OCR is not configured or fails) or that is password-protected is rejected. A page with little text (under `OCR_SPARSE_PAGE_MAX_CHARS`, 200 characters, not counting whitespace) whose images cover at least `OCR_IMAGE_COVERAGE_RATIO` (half) of the page is treated as a scan carrying a text stamp or header and is sent to OCR too; when OCR is not configured or fails, its text layer is kept. Under an OCR page limit (chat attachments), pages with no text at all use it up first, before pages like these. pypdf is the fallback when PyMuPDF cannot read the file |
| DOCX | Paragraphs and tables in document order (cells of each row joined with `\|`), so tables stay under their headings; paragraphs styled Heading 1 to 6 (標題 1 to 6) or Title become Markdown headings (`#` to `######`) so chunking can tell the sections apart. The text of a merged cell is repeated in every cell it spans; the repeats may total at most `MAX_MERGED_CELL_REPEAT_CHARS` (1,000,000) characters per document, after which only the first occurrence is kept |
| PPTX | Text of each slide (including shapes and tables inside groups) plus its speaker notes |
| XLSX | Opened read-only, sheet by sheet; the first non-empty row of each sheet is the header and every later row becomes a structured record; a sheet with no data rows is joined row by row with `\|` |
| CSV | The first non-empty row is the header and every later row becomes a structured record; a file with no data rows is joined row by row with `\|` |
| JSON, JSONL, YAML | Parsed into structured records (see "Structured data" below). Unquoted YAML values such as `12:30` stay text |
| JS, TS, JSX, TSX | A declaration such as `const x = [...]` or `module.exports = {...}` whose right-hand side is strict JSON is parsed into structured records; otherwise read as code |
| PY, INI, ENV, SQL | Read as text, with Base64 images and SVGs replaced by placeholders; the same applies to JS, TS, JSX, TSX, JSON, JSONL, and YAML that are not parsed into structured records |
| HTML | Text left after a single linear scan by `app/core/html_text.py` removes tags, `script`, `style`, and `noscript` |
| JAVA, CPP, C, SH, and other text files | Tried as UTF-8, UTF-8 with BOM, Big5, GBK, GB2312, and Latin-1 in order, without replacing Base64 images and SVGs |
| PNG, JPG, JPEG, WebP | Decoded with Pillow (`app/services/image_files.py`), turned upright from the EXIF orientation, shrunk proportionally when larger than `MAX_OCR_PIXELS` (25 MP), and sent to the OCR system model as PNG; rejected when no OCR model is set, the image is broken, its pixel count exceeds Pillow's decompression-bomb limit, or OCR returns no text. The preview shows it as a single page whose longest side is at most `FILE_PREVIEW_PAGE_MAX_PIXELS` |

Before extraction the file header is checked against the declared type. Admin uploads and chat attachments each use their own resource budget (`ExtractionLimits` in `app/core/limits.py`, which every caller must pass): OOXML files (DOCX, PPTX, XLSX) first have their ZIP member count (≤ 10,000), the total of their members' declared uncompressed sizes (≤ 200 MiB for admin uploads, ≤ 64 MiB for chat attachments), and their compression ratio (≤ 100 for any member, or the whole file, over 10 MiB uncompressed) checked to stop zip bombs; for chat attachments, the XML parts of a DOCX or PPTX that are built into a DOM (identified from `[Content_Types].xml`, plus `.rels` and parts whose content starts like XML, so renaming does not bypass the check) are capped at 8 MiB in total. Chat attachment JSON, JSONL, YAML, and JS declarations over 2,000,000 characters are not parsed; they are handled as plain text and only get linear noise cleanup; at most 2 chat attachments are parsed at a time per process and 1 per user, with text recognition queued separately (see the parsing slots under [Conversation files](agent_en.md#conversation-files)), and an attachment is not read, with a note telling the model so, when too many files are already waiting, when it waits too long, when it is over budget, or when it cannot be read (for example an invalid Office file, or a PDF that is password-protected or has no extractable text). Admin uploads that yield no text are reported as failures and removed. So are documents that were not parsed into structured records and whose text is longer than `MAX_FILE_SIZE_MB` × 1,048,576 characters (that file's `http_status` is `400`); split them into smaller files before uploading. An index rebuild lists such a document as failed and keeps its existing chunks. An XLSX or PPTX read as plain text is also refused when that text is longer than the larger of 20,000,000 characters and 8 times the file size, chat attachments included. SVG stripping, JSON declaration extraction, Q&A splitting, and table-of-contents cleanup run in linear time, so crafted input cannot trigger quadratic regex backtracking.

### Structured data

JSON, JSONL, YAML, JS declarations, CSV, and XLSX are parsed once by `app/services/structured_data/` into an `ExtractionResult` (rendered text, record list, format, and warning). The rendered text is stored in `documents.content` for summaries and duplicate checks; the record list goes straight to chunking and is never parsed back out of the text. Chat attachments use only the rendered text.

- **What a record is**: when the root is an array, each element is a record (each JSONL line is one, blank lines are skipped). When the root is an object, each "array of objects" property is its own group of records, and the remaining top-level fields form one `[上下文]` (context) record; an object with no array of objects is a single record. Scalar array elements each become a record holding just the value; a scalar root is treated as plain text. A YAML stream with several documents is treated as an array.
- **Fields**: original field names are always used, one `key: value` per line. Nested objects are flattened into dotted paths (`contact.email`), arrays of objects are written as `items[0].name`, and arrays of scalars are joined with commas; `null` and empty strings are left out. Dates are written in ISO format (date only at midnight), integral floats as integers, and booleans as `true` / `false`.
- **Tables**: a blank header name becomes the column letter (XLSX) or the 1-based column number (CSV), repeated names get `_2`, `_3`; empty cells are left out; row numbers match what the spreadsheet shows.
- **Noise**: Base64 images and SVGs inside values are replaced by placeholders and the field is kept; fields listed in the domain profile's `record_ignore_fields` (case-insensitive) are dropped entirely.
- **Header and label**: the first line of each record is a header such as `[記錄 3]`, `[data 記錄 3]`, `[第 5 列]`, or `[工作表1 第 5 列]`, followed by the first non-empty field from `record_label_fields`; that value and the group and sheet names in the header are each truncated to `MAX_RECORD_LABEL_CHARS` (80 characters); records are separated by `\n\n---\n\n`. Values starting with `http://` or `https://` are collected into `links`, at most `MAX_RECORD_CHUNK_LINKS` (50) and `MAX_RECORD_CHUNK_LINK_CHARS` (3,000) characters in total per chunk; a record split into many parts has a lower total per part, though never below the smaller of `CHUNK_SIZE` and 3,000.
- **When parsing fails**: in the following cases the file is chunked as plain text and the upload result carries a `warning`. A file that fails to parse gets 「結構化解析失敗，已改用純文字處理」 (structured parsing failed, handled as plain text), and YAML with aliases (`*name`), a `%TAG` declaration, or a sexagesimal number tagged `!!int` or `!!float` counts as failing to parse. A file over the limits gets 「內容超過結構化解析上限，已改用純文字處理」 (over the structured parsing limit, handled as plain text): the expanded text is longer than the larger of `MAX_STRUCTURED_TEXT_CHARS` (20,000,000) characters and `MAX_STRUCTURED_TEXT_EXPANSION` (8) times the source size, the records split into more than `MAX_DOCUMENT_CHUNKS` (50,000) chunks, or a header is so long that less than a tenth of `CHUNK_SIZE` is left for content. A JS declaration that fails to parse is treated as ordinary code without a warning. Structured formats skip Q&A detection.

### AI summaries

On upload, on summary regeneration, and during index rebuilds for documents without a summary, the document summary system model an admin chose, at its reasoning effort, writes a two-to-three-sentence Traditional Chinese summary of the document's type, topic, and main contents (the whole call takes at most `DOCUMENT_SUMMARY_TIMEOUT_SECONDS`, 120 seconds, and at most `MAX_DOCUMENT_SUMMARY_CHARS`, 600 characters, of the summary are kept). Long documents are sampled from the beginning, middle, and end; structured data also passes the record count, format, and field names. With no system model chosen, no model is called and the rule-based summary is used directly; when the model call fails the rule-based summary is used as well. It filters noise using `summary_fallback` from the domain profile; for structured data it uses the record count and field names directly (at most `MAX_SUMMARY_FIELD_NAMES`), and where only the stored content is available (summary regeneration, the knowledge-base catalog) it counts record headers instead. The summaries also form the knowledge-base catalog inside the `search_knowledge_base` tool description, helping the agent choose which document to search; the catalog is sent on every model call, so each summary is cut to its first 600 characters, and further when it is still over `MAX_KB_CATALOG_SUMMARY_CHARS` (800 characters) after special characters are escaped, and the whole catalog is capped at `MAX_KB_CATALOG_CHARS` (4,000 characters), past which only the first documents are listed and the rest are counted. Documents without a summary get a rule-based summary in the catalog, never a model call.

### Chunking strategy

Ordinary documents are split with `RecursiveCharacterTextSplitter`, whose separators are, in order: section rules, blank lines, line breaks, Chinese sentence and clause punctuation (`。！？；：，`), English punctuation, and spaces. Q&A pairs (detected only in unstructured formats) get one chunk each; a pair longer than `CHUNK_SIZE` is split with the splitter above instead, with `CHUNK_OVERLAP` overlap between parts; a document with more than `MAX_DOCUMENT_CHUNKS` (50,000) pairs goes through ordinary splitting as a whole. A structured record that fits in `CHUNK_SIZE` is one chunk; a longer record is split on whole field lines, a single field value that is itself too long is split further with the splitter above, and every part repeats the header with a `（2/3）` suffix, with no overlap between parts. Q&A pairs within `CHUNK_SIZE` and every part of a structured record are marked `preserve_whole` and never go through ordinary splitting.

PDFs are chunked page by page along the page markers added during extraction, and each chunk records its `page`; a page holding only a placeholder (such as 「[本頁為圖檔或無可提取純文字]」) gets no chunk, and a PDF with more than 50,000 pages of text is not chunked by page and records no `page`. `chunk_index` runs across the whole document (structured records and Q&A included), and both the 「段落 N」 label on citation cards and answer evaluation identify chunks by it.

Chunking also records the section path where each chunk starts, as `section`. Sections come from Markdown headings (`#` to `######`; DOCX heading styles are converted to them) and from law-style 「第 X 編／章／節」 and 「第 X 條」 lines (including 「第 7-1 條」 and 「第十條之一」); a PDF's sections carry over page breaks; a path longer than `MAX_SECTION_PATH_CHARS` (120 characters) keeps only its tail. Vector search, BM25, and the reranker see a "search text": a first line of "file name (without extension) > section path", for example 「大眾捷運法 > 第 一 章 總則 > 第 4 條」, followed by the chunk itself; structured records and Q&A get only the file name. A chunk that only says "anyone violating the preceding article…" thus still carries which law and which article it belongs to. What the model reads, the citations, and exact matching still use the chunk's own text, and `search_knowledge_base` also returns `section` and `page`. See [ADR-0009](adr/0009-section-headers-production-rerank-and-extraction-fixes_en.md) for the rationale and measurements.

During an index rebuild, documents whose original file is still in `UPLOAD_DIR` are re-extracted and `documents.content` is overwritten; documents whose original file is gone are chunked from the stored content as plain text and listed in the response's `missing_source_files`; when re-extraction fails or finds no text, the stored content is used as well. Existing summaries, including ones an admin edited by hand, are kept; only documents without a summary get a new one. A rebuild works one document at a time, so other documents stay searchable: each document is extracted, summarized, and chunked before it is marked unprocessed (`is_processed` false), its old chunks are removed, and the new ones are written, after which it is marked processed again. A document that fails before its chunking is done (for example because its text is over the limit) keeps its old chunks; one that fails while the index is being written has already lost its old chunks and stays unprocessed with none until the next backend start or another rebuild indexes it again. Both are listed in `failed_documents`; a document deleted during the rebuild is neither a failure nor counted as processed. A call made while a rebuild or the indexing after start-up is running returns `409`.

## Chunk storage and index consistency

Chunks are anchored in the `rag_chunks` table; FAISS uses `IndexIDMap2(IndexFlatIP)` and BM25 uses its `doc_id` field, both keyed by chunk_id. This replaced the list-position alignment of 2.x; see [ADR-0005](adr/0005-chunk-id-index-and-database-source-of-truth_en.md) for the background.

### Write order

Adding a document first embeds every chunk outside the lock (this can take minutes, and searches do not wait for it), then runs these steps under one lock (`vector_store.lock`):

1. Check that each chunk's document still exists, dropping chunks of deleted documents and their vectors.
2. Insert the rows into `rag_chunks` and flush to obtain chunk_ids (not yet committed), then check once more that the documents exist; if one was deleted in the meantime, roll back and repeat without its chunks.
3. Add the vectors to FAISS under those chunk_ids.
4. Commit the transaction; on failure, remove the just-added vectors from FAISS and raise.
5. Add the chunks to BM25, then write FAISS and its metadata to disk (via temporary files that replace the originals).

Searches and writes hold the same lock and run in worker threads, so they never block the event loop. A write checks that each chunk's document still exists in `documents` only after taking the lock; deleting a document removes its `documents` row and its `rag_chunks` in one transaction, takes the chunks out of memory, FAISS, and BM25 only after the commit, and deletes the original file last; when the commit fails, the document and its chunks both stay and it can be deleted again. Together they keep an index write that races a deletion from writing chunks back into the knowledge base.

### Reconciliation at startup

| Situation | Action |
|---|---|
| `rag_chunks` holds chunks whose document no longer exists | Delete the orphaned chunks |
| `rag_chunks` holds chunks of a document whose `is_processed` is not true (interrupted while its index was being written) | Delete those chunks before loading the index, then index the document again as in the last row |
| FAISS has chunk_ids the database does not | Remove the stale vectors |
| The database has chunk_ids FAISS does not | Embed the missing vectors |
| BM25 chunk_ids disagree with the database | Rebuild BM25 from the database |
| The BM25 tokenizer signature (rules version, main dictionary hash, domain word hash) differs from the current settings | Rebuild BM25 from the database |
| FAISS uses the position-aligned 2.x format | Rename it to `*.legacy.bak`; a full rebuild is needed once |
| The FAISS dimension differs from the current embedding model | Rename it to `*.mismatch.bak` and re-embed every chunk from the database |
| Documents whose `is_processed` is not true (indexing never finished after an upload or during a rebuild) | Once the service accepts connections, work through them in the background: re-extract each (from the stored content when the original file is gone), chunk and index it, then mark it processed; blank or garbled PDF pages may call the PDF OCR system model. Until that is done these documents cannot be found by search, while the others stay searchable |

After the service has been interrupted `MAX_STARTUP_INDEX_ATTEMPTS` (3) times in a row while indexing the same document, later starts no longer retry it and log an error; run 「重建索引」 (rebuild index) once, and if that fails too, delete the document and upload it again. A normal shutdown of the backend does not count, and a failure that does not interrupt the service resets the count.

### Three ways to rebuild

| Operation | Scope | Calls the LLM again | When to use |
|---|---|---|---|
| Restart the backend | Only fills the differences and, in the background, indexes documents whose indexing never finished | No summaries; those PDFs may call the OCR system model | Index files missing or out of sync |
| `POST /api/admin/vector-store/reindex` | Re-embed all existing chunks and rebuild BM25 | No | Suspected vector corruption |
| `POST /api/documents/rebuild-index` | Re-extract, re-chunk, and re-index each document, summarizing documents without a summary | Only for documents without a summary | Upgrading from 2.x, changing chunk settings |

Deleting a document removes only its chunks and vectors; `DELETE /api/admin/vector-store/clear` empties all chunks and indexes but keeps the document records.

## Hybrid retrieval and reranking

```mermaid
flowchart LR
    Query["Query"] --> FAISS["FAISS vector search<br/>TOP_K"]
    Query --> BM25["BM25<br/>jieba words + Han unigrams + Han bigrams, combined with OR, TOP_K"]
    Query --> Exact["Exact matches<br/>URL / post ID / date / @account"]
    FAISS --> RRF["RRF fusion: Σ 1 / (RRF_K + rank)<br/>top RERANK_TOP_K"]
    BM25 --> RRF
    RRF --> Rerank["Cross-Encoder rerank<br/>RERANKER_MODEL (required)"]
    Exact --> Rerank
    Rerank --> Floor{"Highest reranker probability ≥ RERANK_BEST_RELEVANCE_THRESHOLD?"}
    Floor -->|yes| Gate{"Reranker probability ≥ RERANK_RELEVANCE_THRESHOLD?<br/>URL and post ID matches exempt"}
    Floor -->|no, and no URL or post ID match| None
    Gate -->|pass| Top["Top FINAL_K"]
    Gate -->|none pass| None["Report that the knowledge base has nothing relevant"]
```

1. **Two tracks**: vector search (`BAAI/bge-small-zh-v1.5` on an inner-product index with L2-normalized vectors) and BM25 (Whoosh BM25F) always both run, each returning `TOP_K` candidates. The BM25 index has three fields: jieba words, single Han characters, and pairs of adjacent Han characters (taken only from runs of Han characters, never across punctuation, Latin letters, or digits). The query's terms from all three fields are combined with OR and scored together by BM25F. When jieba mis-segments a word (for example, Traditional Chinese 「大眾捷運系統」 split into 「大眾捷／運系統」), the unigram and bigram fields still match, and the bigram field ranks chunks with the characters in sequence above chunks where they are scattered. Word tokens are always lowercased (searching `mes` finds `MES`), the main dictionary can be replaced with `JIEBA_DICTIONARY`, and domain words come from the domain profile. See [ADR-0007](adr/0007-han-ngram-bm25-and-passage-level-evaluation_en.md) for the rationale and measurements.
2. **RRF fusion**: score = Σ 1 / (`RRF_K` + rank), ranks starting at 1, unweighted, with chunk_id identifying the same chunk; the top `RERANK_TOP_K` continue. Chunks found by only one track still become candidates.
3. **Exact matches**: when the query contains a URL, `/post/<ID>`, a date (`2025-10-22`, `2025/10/22`, `2025年10月22日`, `民國114年10月22日`), or an `@account` (the `@` may not follow a letter, digit, or dot, so email addresses do not count), every chunk is scanned as well, and the top `RERANK_TOP_K` matches by score go on to reranking; one query matches at most `MAX_QUERY_DATES` (31) different dates. Dates are matched with the same forms as `filter_and_count_records` (Gregorian with hyphens, slashes, and 年月日, with and without zero padding, plus ROC years), never directly next to another digit. URL and post ID matches are `pinned`: ranked first and exempt from the relevance threshold. Date and `@account` matches only join the candidates and are still sorted by score and subject to the threshold. Earlier versions pinned dates too, which pushed the truly relevant chunk out of the top `FINAL_K` whenever more chunks shared the date than there were candidates; see [ADR-0009](adr/0009-section-headers-production-rerank-and-extraction-fixes_en.md).
4. **Reranking**: the Cross-Encoder produces a relevance probability per candidate (a sigmoid is applied only when the model has no sigmoid output layer; with `RERANKER_OPENVINO_DEVICE` set, the OpenVINO-compiled model always gets a sigmoid, and `RERANKER_OPENVINO_MAX_LENGTH` must be set too or startup fails). The sort score = `RERANK_WEIGHT` × reranker probability + (1 − `RERANK_WEIGHT`) × candidate base score, where the base score of a fused candidate is its RRF score divided by the top RRF score and that of an exact match is its match score.
5. **No-data floor and relevance threshold**: the highest reranker probability of the search comes first; below `RERANK_BEST_RELEVANCE_THRESHOLD` the whole search counts as no data and only URL and post ID matches stay. Once the floor is reached, `RERANK_RELEVANCE_THRESHOLD` looks at each chunk's reranker probability and the top `FINAL_K` passing chunks are returned. When no chunk is left, `search_knowledge_base` reports that the knowledge base has nothing relevant. They are separate because raising the threshold would also turn clear misses into no data, but it would cut relevant low-scoring chunks too; the floor only acts when even the best chunk scores low. The template value 0.065 is explained in [ADR-0009](adr/0009-section-headers-production-rerank-and-extraction-fixes_en.md#follow-up-the-no-data-floor).
6. **Restricting to a document**: with `target_document`, the chunks whose `source` or `original_filename` contains the string (case-insensitive) are found before retrieval, and all three searches run only over them: vector search scores only those chunk_ids (a CPU index limits them with `IDSelectorBatch`), BM25 filters on `doc_id`, and exact matching scans only those chunks, so each track takes its `TOP_K` from within that document. When nothing matches the tool reports 「指定文件《<target_document>》中查無相關資料」 ("nothing relevant in the specified document"), never falling back to the whole library.
7. **Failures**: if reranking or BM25 fails, the exception propagates and the tool returns an error code, never unfiltered chunks or the vector track alone. When the BM25 searcher could not be reopened after a write, the next search opens it again and reports an error if that fails too.

**Retrieval evaluation**: `evaluator.py` runs the same path as production (rerank, then threshold) and computes document-level hit@k, recall@k, and MRR, plus the rejection rate for negatives (`"relevant_sources": []`). Cases labelled with `relevant_passages` (short verbatim snippets) also get chunk-level precision@k, nDCG@k, snippet recall@k, MRR, and candidate recall (whether the candidates before reranking already contain the answer, which separates recall problems from ranking problems). By default `scripts/evaluate_retrieval.py` runs read-only on a copy of the index and refuses to run if the index disagrees with the database or the tokenizer signature differs; `--corpus` instead builds a knowledge base from the files in a directory on a temporary SQLite database and temporary indexes, without touching production data; `--relevance-thresholds` compares several thresholds over one rerank pass. The built-in benchmark is `backend/eval/corpus/` with `backend/eval/corpus_golden.jsonl`: the corpus has Markdown, plain text, JSONL, and CSV, plus a three-page PDF with a header and footer on every page (one article runs across a page break), a DOCX with heading styles and a table, and a CSV whose dates use slashes; the question set has 173 questions, 54 of them negatives. See [configuration reference: calibrating the relevance threshold](configuration_en.md#calibrating-the-relevance-threshold).

**Answer evaluation**: good retrieval metrics do not guarantee a correct final answer. `scripts/evaluate_answers.py` builds a knowledge base from the `--corpus` documents on a temporary SQLite database, runs the full research loop with the given real model, repeats each question `--runs` times, and grades the answers with `app/rag/answer_evaluator.py`. Whether it uses the web is set by the required `--allow-web`; with `true`, it uses `WEB_SEARCH_ENDPOINT` from `.env` or the environment. `--block-web-after-kb` sets `BLOCK_WEB_TOOLS_AFTER_KB` explicitly instead of taking it from `.env`:

- **Answer facts**: each group in the set's `facts` must appear in at least one of its accepted forms. Both sides are normalized first (NFKC, lower case, no whitespace, no thousands separators, no `[n]`, 「台」 as 「臺」), and a number must not run into other digits, so "500" does not match "5,500" and "3日" does not match "13日".
- **Citations**: the cited sources must include a correct document; whether a cited chunk contains the correct passage is reported as well. Chunks are identified by (file name, `chunk_index`); for an ordinary text chunk the chunks right before and after it also count as cited text (the model sees `context_before` and `context_after`), while a structured record or Q&A counts only itself.
- **Searched**: at least one knowledge-base tool call.
- **Web questions** (`"needs_web": true`): `relevant_sources` and `relevant_passages` are left empty and `facts` are listed; instead, at least one web search and a cited web source are required, and the judge model gets the expected facts and the snippets of the cited web pages. The set `backend/eval/answer_web_golden.jsonl` holds stable public facts, future events that cannot have an answer (negatives), and public labour-law facts close to company policy that are answerable only on the web (`web_near_domain`, used to see whether `BLOCK_WEB_TOOLS_AFTER_KB` blocks web access because the knowledge base returned unrelated chunks).
- **Judge model** (`--judge-model`, required, because only the judge can grade negative questions): given the expected facts, the full text of the passages that hold them, and the text of the chunks the answer actually cites, it returns `correct`, `partial`, `wrong`, or `refused`. Details found in the cited chunks are fine; only specific numbers or rules found in neither count as unsupported. For negative questions, saying plainly that nothing was found is `refused`, and adding related rules from the knowledge base that are not the item asked about does not count against the answer.

A positive question passes only when facts, citations, the search check, and the judge all pass; a negative question passes when judged `refused`. The report lists pass rates by question kind, failure reasons, and per-question stability (always passes, sometimes passes, never passes); hard facts such as numbers are not decided by majority vote. It also lists the median and maximum time and rounds, the median time to the first character, web searches per question, repeated searches within a question, the share of knowledge-base questions that also went to the web, and the share of answers with numbers not found in the cited text (see [ResearchSession](agent_en.md#researchsession-per-question-state)). The bundled set `backend/eval/answer_golden.jsonl` covers every question in `corpus_golden.jsonl` and adds calculations, comparisons, multi-document questions, false premises, counting, abbreviations, and negative questions that invite answers from general knowledge; see [ADR-0008](adr/0008-answer-level-evaluation-and-search-guards_en.md) for the measurements.