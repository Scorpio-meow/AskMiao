# ADR-0009: Section paths in the search text, the production rerank candidate count, and extraction fixes

[繁體中文](0009-section-headers-production-rerank-and-extraction-fixes.md) | [English](0009-section-headers-production-rerank-and-extraction-fixes_en.md)

## Status

Accepted - 2026-12-01

Supplements the chunk index in [ADR-0005](./0005-chunk-id-index-and-database-source-of-truth_en.md), the retrieval evaluation in [ADR-0007](./0007-han-ngram-bm25-and-passage-level-evaluation_en.md), and the answer evaluation in [ADR-0008](./0008-answer-level-evaluation-and-search-guards_en.md).

---

## Context and problem statement

On 2026-12-01 the whole RAG pipeline (extraction, chunking, indexes, retrieval, knowledge-base tools, evaluation) was audited and compared with what commercial services and open-source projects do. The main problems:

1. **Chunks did not know where they came from**: a 300-character chunk of a law often only says "anyone violating the preceding article shall be fined…", with no sign of which law or article. Vector search, BM25, and the reranker saw only the chunk itself. BM25 stored the file name in a field that no query ever used.
2. **Extraction lost or polluted content**:
   - A page with more than 5 CJK characters counted as having a text layer. Once a document management system stamped scanned pages with text such as 「受控文件 第 1 頁／共 12 頁」, the whole PDF skipped OCR: the upload succeeded while the body never reached the knowledge base.
   - Headers and footers repeated on every PDF page ended up in every chunk.
   - DOCX heading styles were treated as ordinary paragraphs.
   - PDF chunks had no page number, so citations could only show 「段落 N」.
3. **Dates**:
   - Only `2025-10-15` and `2025年10月15日` were recognised. `2025/10/15`, common in CSVs exported from Excel, and the ROC-year `114/10/15` never matched, so counting questions came back as 0.
   - When a query contained a date, every chunk with that date was pinned first and exempt from the threshold. With 31 notices on the same day and 20 candidates, the relevant row ranked 21st and was not returned.
4. **Records and counting**:
   - Chunk numbers of structured records and Q&A restarted at 0 for every record. ADR-0008's answer evaluation therefore treated the whole CSV or JSONL as cited text, and the citation check could not fail for record questions.
   - `filter_and_count_records` counted ordinary document chunks as records, and the overlap between chunks counted one sentence twice: 「罰鍰」 in the Mass Rapid Transit Act was reported 7 times while the text has it 5 times.
5. **The production candidate count had never been measured**: `deploy/.env` on 114 sets `RERANK_TOP_K=20` (confirmed 2026-12-01), but the numbers in ADR-0007 and ADR-0008 were measured at 50. Measured again with 114's settings (OpenVINO CPU, length 512), candidate recall at 20 was only 0.956: about 4% of the gold passages never reached the reranker.
6. **Small bugs**: a BM25 error during search silently returned an empty list, leaving only the vector track; an email address in the query (`it-support@example.com`) counted as an `@account` and pulled every chunk with an address on that domain into reranking.

---

## Decision

### 1. Search text: file name and section path

- Chunking records the section path where each chunk starts, as `section` in the chunk metadata, using `SectionTracker` (`app/services/sections.py`):
  - Markdown headings `#` to `######`; DOCX `Title`, `Heading N`, and `標題 N` styles are converted to these during extraction.
  - Law-style 「第 X 編／章／節」 (levels in that order) and 「第 X 條」 (including 「第 7-1 條」 and 「第十條之一」), with the article as the innermost level.
  - The section is looked up from the chunk's position in the source text; when a PDF is chunked page by page, sections carry over page breaks.
  - A path longer than `MAX_SECTION_PATH_CHARS` (120 characters) keeps only its tail.
- Vector search, BM25, and the reranker see a "search text" (`search_text` in `app/rag/types.py`): a first line of "file name (without extension) > section path", followed by the chunk. Structured records and Q&A get only the file name.
- What the model reads, citations, exact matching, and `filter_and_count_records` still use the chunk's own text. `search_knowledge_base` also returns `section` and `page`.
- This is the LLM-free version of Anthropic's Contextual Retrieval and matches RAGFlow's law template and Onyx's `title_prefix`: it uses only the document's own structure and needs no extra model call per chunk.
- The BM25 index now stores only `doc_id`, the search text, and the Han fields, dropping the unused `title`, `source`, and `chunk_index` fields and the stored copy of the text; the tokenizer rules version goes from 3 to 4.

### 2. Extraction

- **When to OCR**: a page with fewer than `OCR_SPARSE_PAGE_MAX_CHARS` (200) characters of text whose images cover at least `OCR_IMAGE_COVERAGE_RATIO` (half) of it is sent to OCR too. When OCR is not configured or fails, its text layer is kept. The page marker in the extracted text notes that the page was OCR'd. Under an OCR page limit (chat attachments), pages with no text at all use it up first.
- **Headers and footers**: not removed. The first version looked at the first and last two lines of each page and kept a line (after normalising digits) only once when it appeared on half or more of the pages; review found that in a PDF with one form per page this also removed each page's form number, date, and handler, and a PDF with only a few lines per page lost whole pages, so it was taken out. Any future header and footer removal should go by where the text sits in the page margins, not by whether the text repeats. After taking it out, the retrieval evaluation on the built-in corpus (20 candidates, overlap 100) kept hit@1 0.958, MRR 0.966, and candidate recall 0.983; chunk nDCG@3 went from 0.908 to 0.909, and the negative rejection rate at a 0.05 threshold from 0.444 to 0.481. Every other figure in this record was measured before it was taken out.
- **PDFs are chunked page by page**: one document per page, carrying `page`; citation cards show 「第 N 頁」.
- **DOCX headings**: heading styles become Markdown headings, which feed the section path.

### 3. Dates and exact matches

- The new `app/rag/dates.py` gives date matching in queries and `filter_and_count_records` one shared set of forms: Gregorian with hyphens, slashes, and 年月日, with and without zero padding, plus ROC years. A form may not sit directly next to another digit, so `2025/1` does not match `2025/10`.
- Date matches are no longer pinned; they only join the rerank candidates, sorted by score and subject to the threshold. URL and post ID matches stay pinned: a user who pastes a link or ID wants that post.
- The `@` of an `@account` may not follow a letter, digit, or dot, so email addresses are no longer accounts.

### 4. Chunk numbers, the counting tool, and answer evaluation

- Chunk numbers run across the whole document.
- `filter_and_count_records` skips ordinary text chunks and counts only structured records and Q&A; the parts of one Q&A pair count once. A named document made only of ordinary passages returns `FILTER_NOT_RECORDS`, asking the model to use `search_knowledge_base`.
- Answer evaluation maps (document, number) to exactly one chunk and adds neighbouring chunks only for ordinary text chunks.

### 5. Other changes

- `search_knowledge_base` returns `KNOWLEDGE_SEARCH_DEFAULT_RESULTS` (5) chunks by default instead of 3, still capped at `FINAL_K`. Reranking already scores the top 8, so the extra 2 cost no extra reranking. The answer evaluation shows no measurable change in pass rate, and the gold passage is cited more often; see section 7.
- BM25 no longer swallows search errors. If the searcher fails to reopen after a write, the next search tries again and returns an error code if that fails too.
- Removed `SIMILARITY_THRESHOLD`, which hybrid retrieval never applied, and the test-only `vector_search` and `bm25_search`, among others.

### 6. The production rerank candidate count and chunk overlap

- **`RERANK_TOP_K` stays at 20**, the value 114 runs today and the value in `.env.example`, so 114 needs no setting change.
  - The candidate recall of 0.956 that the audit worried about rises to 0.981 on the same 118 questions once the search text carries the section path.
  - 30 recovers candidate recall for one more question (「出去拜訪客戶要怎麼打卡」), which still does not reach the top 5; P@1 and chunk nDCG@3 drop slightly (0.891 → 0.882, 0.908 → 0.902).
  - Answer evaluation: 132/136 against 133/136 positives, with different questions failing on each side, a gap within the noise of a single run. The rule set before looking at the results was to move to 30 only if it passed more than 5 more questions than 20 (with three runs per question, ADR-0008 saw 1 to 5 questions that passed in some runs and failed in others).
  - Reranking time: on the local CPU, a median of 3.7 against 6.0 seconds per search and a p95 of 5.2 against 10.4 seconds. 20 pairs take about 5.2 seconds on 114, so 30 would take about 8 seconds; research mode allows up to 6 searches per question.
- **`CHUNK_OVERLAP` stays at 100 rather than 50** (audit recommendation 11 is not adopted).
  - 50 reduces the chunks from 136 to 126, but with 20 candidates:
    - document hit@1 drops from 0.958 to 0.933;
    - candidate recall drops from 0.983 to 0.966, as the gold chunks of 「最晚幾點要進公司」 and 「捷運的主管機關是誰」 fall out of the candidates;
    - questions without a gold passage in the top 5 go from 4 to 6.
  - 50 shows a higher chunk nDCG@3 (0.916 with 20 candidates, 0.924 with 30), but that comes from how it is measured: with less overlap a gold passage falls into fewer chunks, which changes the ideal ranking, so @k chunk metrics cannot be compared across overlaps. P@1 is the same (0.891) and precision@3 drops (0.370 → 0.353). With 30 candidates, document hit@1 also drops from 0.950 to 0.933.

### 7. Measurements

Setup: a local Intel Core Ultra 7 155U. Retrieval evaluation reranks with OpenVINO on the CPU at length 512, as 114 does; `RERANK_RELEVANCE_THRESHOLD=0.02` and `FINAL_K=8`. The knowledge base is built with `--corpus` on a throwaway SQLite database and throwaway indexes. Only compare seconds within one measurement: 114's CPU is slower, and seconds measured at different times depend on machine load.

**What the search text does** (the 118 questions from before the audit, 15 of them negatives, 20 candidates; the same new code, with the search text switched back to the chunk's own text for comparison):

| Metric | Chunk text | Search text |
|---|---|---|
| Chunk P@1 | 0.825 | 0.874 |
| Chunk nDCG@3 | 0.882 | 0.894 |
| Chunk nDCG@5 | 0.888 | 0.912 |
| Gold passage recall@3 | 0.927 | 0.922 |
| Gold passage recall@5 | 0.937 | 0.956 |
| Chunk MRR | 0.883 | 0.913 |
| Candidate recall | 0.956 | 0.981 |
| Document hit@1 | 0.932 | 0.951 |
| Document hit@5 | 0.981 | 0.971 |
| Negative rejection rate | 0.133 | 0.267 |
| Mean tokens of chunk text the reranker sees | 157.9 | 176.8 |

- The "chunk text" column is identical to what the audit measured with the old code (nDCG@3 0.882, P@1 0.825, candidate recall 0.956, negative rejection 0.133), so on this set the difference comes entirely from the search text; the other changes, such as no longer pinning dates and the BM25 field changes, have no effect on it.
- 13 questions got better, mostly a gold chunk moving from second to first. Worse:
  - 「訂了會議室沒去會怎樣」 went from first to having no chunk pass the threshold;
  - 「收據弄丟了還能報銷嗎」 went from first to second;
  - in 4 questions the gold chunk went from first to second while the same document still ranked first.
- Retrieval alone does not solve the two hard questions from ADR-0008:
  - 「捷運的主管機關是誰」: article 4 went from outside the top 20 candidates to fourth. When the model rewrites the query as 「捷運主管機關」, it is outside the top 20 candidates either way.
  - 「出去拜訪客戶要怎麼打卡」: no gold chunk among the candidates either way.
- Reranker input grows by about 19 tokens (12%) on average, and no chunk exceeds 512.

**Candidate count and chunk overlap** (the new corpus, 173 questions, 54 of them negatives):

| Metric | 20 / overlap 100 | 30 / overlap 100 | 20 / overlap 50 | 30 / overlap 50 |
|---|---|---|---|---|
| Chunks | 136 | 136 | 126 | 126 |
| Document hit@1 | 0.958 | 0.950 | 0.933 | 0.933 |
| Chunk P@1 | 0.891 | 0.882 | 0.891 | 0.891 |
| Chunk nDCG@3 | 0.908 | 0.902 | 0.916 | 0.924 |
| Chunk nDCG@5 | 0.925 | 0.920 | 0.918 | 0.926 |
| Gold passage recall@5 | 0.962 | 0.962 | 0.945 | 0.958 |
| Candidate recall | 0.983 | 0.992 | 0.966 | 0.992 |
| Questions without a gold passage in the top 5 | 4 | 4 | 6 | 4 |
| Negative rejection rate | 0.315 | 0.315 | 0.333 | 0.333 |
| Seconds per rerank (median / p95) | 3.7 / 5.2 | 6.0 / 10.4 | not measured | not measured |

**Answer evaluation** (`answer_golden.jsonl`, 192 questions: 136 positives and 56 negatives, one run each; Gemma-4-26B-A4B-NVFP4 with `reasoning_effort=medium`, graded by the same model at `low`). To finish in reasonable time the reranker ran with OpenVINO on the integrated GPU at length 512, unlike 114's CPU; all three runs used the same device, so they can be compared with each other:

| Metric | 20 candidates, 5 results | 30 candidates, 5 results | 20 candidates, 3 results |
|---|---|---|---|
| Overall pass rate | 0.979 | 0.984 | 0.990 |
| Positive pass rate | 0.971 (132/136) | 0.978 (133/136) | 0.985 (134/136) |
| Negative refusal rate | 1.000 | 1.000 | 1.000 |
| Answer facts found | 0.993 | 0.993 | 0.993 |
| Gold passage cited | 0.978 | 0.956 | 0.949 |
| Median time | 12.6 s | 12.8 s | 12.3 s |

- Treat the times as rough: other measurements and tests were running on the same machine during all three runs. Pass rates are unaffected.
- Of the 17 new PDF, DOCX, and CSV positives, all three runs pass 16. The one failure in all three is 「設備報修紀錄中，2026 年 3 月總共有幾筆報修？」: the answer of 7 is correct and the grader agrees, but the answer has no [n], so the citation check fails.
- The other failures differ between the 20- and 30-candidate runs: with 20 candidates, 「在捷運上吃東西會被罰多少錢」, 「在月台跨越黃線會被罰嗎」, and 「IT 服務台常見問題裡，帳號類的問題有幾題？」; with 30, 「大禮堂要怎麼借」 and 「捷運的主管機關是誰」.
- Returning 3 results (the default before this change) passes 2 more positives; its failures are 「出去拜訪客戶要怎麼打卡」 and the same counting question. The counting question goes through `filter_and_count_records`, which ignores the result count, so the gap the result count can explain is one question (lookups 122/124 against 123/124), within the noise. The gold passage is cited more often with 5 results (0.978 against 0.949, about four questions). Input tokens were not measured; the evaluation report does not record them. The default stays at 5; going back to 3 means changing `KNOWLEDGE_SEARCH_DEFAULT_RESULTS`.
- On ADR-0008's original 136 questions alone (119 positives, 17 negatives): 116/119 positives and 17/17 negatives with 20 candidates and 5 results, 117/119 with 30 candidates, and 118/119 with 3 results. ADR-0008's positive rate of 0.989 was measured with 50 candidates, reranking length 256, and three runs per question, so the numbers cannot be compared directly.

**The web set** (`answer_web_golden.jsonl`, 17 questions, web search on with `BLOCK_WEB_TOOLS_AFTER_KB=true`, 20 candidates, 5 results):

- 10 of the 11 ordinary web questions pass. The failure, 「Python 的 GIL 是什麼的縮寫？」, has a correct answer, but the model called no tool.
- Both web negatives pass.
- Only 1 of the 4 new labour-law questions, close to company policy but answerable only on the web, passes. In the other 3 the model searched the knowledge base first, got chunks, and the web search was then blocked, so it answered that it could not find the answer; 2 of them cite no chunk at all.
- At the retrieval level, chunks pass the threshold for all 4 of these questions (top scores 0.022, 0.121, 0.126, 0.589). Of the other 13, only 「臺灣 2031 年的基本工資月薪是多少？」 gets chunks (3, top 0.070).

**Two-stage reranking** (the new corpus, 173 questions; ranking still uses bge-reranker-base, the top 5 chunks past the threshold are also scored by bge-reranker-v2-m3, and the question counts as having no data when the best of those scores falls below the gate; OpenVINO on the CPU, length 512):

| v2-m3 gate | Positives turned into "no data" | Negative rejection rate | Labour-law questions no longer blocked from the web (question text / the model's actual queries) |
|---|---|---|---|
| None (today) | 0 | 0.315 | 0/4, 0/3 |
| 0.005 | 1 | 0.667 | 2/4, 1/3 |
| 0.01 | 1 | 0.759 | 3/4, 2/3 |
| 0.02 | 4 | 0.852 | 3/4, 2/3 |
| 0.05 | 10 | 0.944 | 4/4, 2/3 |

- For comparison, a floor on bge-reranker-base's own score gives a rejection rate of 0.444 with 3 positives out of the top 5 at 0.05, and 0.685 with 8 lost at 0.1. v2-m3 separates them far better.
- At 0.01 the only positive turned into "no data" is 「旅遊補助沒用完可以換現金嗎」 (0.0013). The highest-scoring negative is 「採購的供應商多久評鑑一次」 (0.258): the corpus's procurement rules cover vendor quotes, acceptance, and payment, but say nothing about reviewing vendors.
- The model's actual query 「勞動基準法 延長工作時間 加給」 scores up to 0.140, because the employee handbook does have overtime rules, so even a 0.05 gate does not unblock that question.
- Cost: 3.4 seconds more per search locally (median, p95 5.3 seconds), 2.2 seconds when only the top 3 are scored; on the same machine bge-reranker-base takes about 3.7 seconds for 20 candidates. Scaled to 114, about 4.5 seconds more. It also takes about 2.3 GB more memory and about 40 seconds to convert to OpenVINO on first start.

**The audit findings** (reproduced with the built-in corpus or a small corpus made for the purpose):

| Finding | Before | After |
|---|---|---|
| Scanned PDF with a text stamp | A two-page sample made 0 OCR calls | A three-page sample sends all three pages to OCR (test) |
| Slash and ROC-year dates | 0 rows in October | 4 rows in October (one written `114/10/20`), 1 on October 15; 7 rows in March 2026 in the repair CSV |
| Date pinning | 31 notices on one day: the relevant row ranked 21st and was not returned | The relevant row ranks first (0.999) |
| Record chunk numbers | All 11 and all 4 records were (file name, 0) | Unique per record (test) |
| Counting tool | 「罰鍰」 in the Mass Rapid Transit Act reported 7 times | Returns `FILTER_NOT_RECORDS`, asking the model to use `search_knowledge_base` |
| Email in the query | 2 chunks added to the candidates | 0 |

### 8. Evaluated but not adopted, or left open

| Approach | Result | Decision |
|---|---|---|
| `RERANK_TOP_K` of 30 | See section 6: one more question in candidate recall, a one-question difference in answers within the noise, 60% more reranking time | Keep 20 |
| Chunk overlap of 50 instead of 100 | See section 6: document hit@1 and candidate recall drop | Keep 100 |
| A retrieval score floor to decide "no data" | 54 negatives. At the 0.02 threshold the negative rejection rate is 0.315; at 0.05 it is 0.444 but 3 positives fall out of the top 5; at 0.1 it is 0.685 with 8 lost; at 0.2, 0.852 with 17 lost; at 0.3, 0.907 with 22 lost. To stop blocking the web for 3 of the 4 labour-law questions, the floor would have to be at least 0.13 (by the scores of the questions themselves), losing 8 or more positives | Not adopted: positive and negative scores overlap, and no single floor separates them |
| Two-stage reranking: keep ranking with bge-reranker-base and let bge-reranker-v2-m3 judge the top 5 for "no data" | See section 7: at a 0.01 gate the negative rejection rate goes from 0.315 to 0.759, only 1 positive turns into "no data", and 3 of the 4 labour-law questions are no longer blocked from the web; each search takes about 3.4 seconds more locally, about 90% more reranking time, and about 2.3 GB more memory | Not adopted: it separates them, but every knowledge-base search pays the cost to help a few questions when web search and blocking are both on; the gate was picked on the same questions, and there are only 4 near-domain ones |
| Let an LLM write a context prefix for every chunk (the original Contextual Retrieval) | One more LLM call per chunk, a heavy load on the shared vLLM when indexing; the LLM-free section path comes first | Not adopted |
| Citations in numeric answers | A counting question was answered correctly but without [n], failing the citation check | Left open: this is the model's citation behaviour, not retrieval |

Left open: with `BLOCK_WEB_TOOLS_AFTER_KB=true`, any chunk returned by the knowledge base blocks the web for the rest of the question. The audit suspected this would block questions that should go to the web, and the web set now confirms it: 3 of the 4 labour-law questions were blocked. A score floor cannot separate them; two-stage reranking can, but adds about 3.4 seconds per search (see the table above). Two cheaper options each need their own decision: run v2-m3 only on a question's first knowledge-base search with results, and only while web search is on and not yet blocked; or change when the block applies, for example only after the answer cites a knowledge-base chunk, which touches the data-leak protection of ADR-0003.

### Follow-up: the no-data floor

Added 2026-12-02. With `BLOCK_WEB_TOOLS_AFTER_KB=true`, questions the knowledge base clearly cannot answer are blocked too. On 114, a question about 「神通資科」 (an outside company) got 5 unrelated chunks back. The best reranker probability was only 0.059, the web was blocked afterwards, and research mode could not answer. The "retrieval score floor" in the table above was meant to separate the near-domain labour-law questions, and needs at least 0.13 for that. The goal here is much narrower: catch only clear misses, where even the best chunk scores low.

So `RERANK_BEST_RELEVANCE_THRESHOLD` is added. When the highest reranker probability of a search is below it, the whole search counts as no data, keeping only exact URL and post ID matches. Once the best chunk reaches the floor, the other chunks are still filtered by `RERANK_RELEVANCE_THRESHOLD`. Raising the threshold would also cut relevant low-scoring chunks; the floor does not.

Setup: the 9.1.1 code, the same retrieval settings as 114 (OpenVINO on the CPU, length 512, `RERANK_TOP_K=20`, `CHUNK_OVERLAP=100`), and the built-in benchmark. A "lost positive" is a question whose top 5 had a correct document before and that turns into no data with the floor.

| Floor | Lost positives (retrieval set, 116) | Negatives with no data (54) | Lost positives (answer set, 132) | Negatives with no data (answer set, 56) | Labour-law questions no longer blocked (4) |
|---|---|---|---|---|---|
| None (threshold 0.02 only) | 0 | 17 | 0 | 17 | 0 |
| 0.05 | 2 | 26 | 2 | 27 | 1 |
| 0.06 | 2 | 27 | 2 | 28 | 1 |
| 0.065 | 2 | 30 | 2 | 31 | 1 |
| 0.07 | 3 | 32 | 4 | 33 | 1 |
| 0.08 | 5 | 32 | 6 | 33 | 1 |
| 0.1 | 6 | 38 | 7 | 39 | 1 |

On 114's knowledge base (read-only):
- Outside questions: 神通資科 0.059, 神通資訊科技 地址 0.062, 今天台北天氣 0.0647.
- Internal policy questions: 0.957 to 0.999.
- 台積電 最新股價: 0.456, which no floor catches.

**Decision: the template value is 0.065.**
- Compared with 0.06, it loses the same positives, rejects 3 more negatives, and catches all three examples from 114.
- The two lost positives are both colloquial, with best scores of only 0.027 and 0.032: 「結婚公司有包紅包嗎」 and 「團隊版最多幾個人可以用」.
- 0.07 loses 1 or 2 more positives, such as 「個資保護課程要上幾小時？」 (0.069).
- The table queries with the question itself, but the model rewrites its queries. Reranking the queries the model actually sent in the 12-01 answer evaluation: of the 131 positives it answered correctly, only 1 had every search below 0.065, 「結婚可以請幾天假」, searching 「結婚」 at 0.0645. For the two positives the table loses, the model searched 「結婚 禮金 紅包」 and 「團隊版」, both above the floor. This is a reranking measurement only; the answer evaluation was not re-run. Corrected on 2026-12-04: this holds per question; per search, the floor still hides correct chunks that rank first, see below.

**Limits:**
- The floor does not address near-domain questions. Only 1 of the 4 labour-law questions is no longer blocked; the rest still need one of the two approaches above.
- 今天台北天氣 is only 0.0003 below the floor, so similar questions can land on either side.
- The social post corpus is not in the repository and was not re-measured. Positives on short posts get low reranker probabilities (see ADR-0007). Deployments that are mostly short posts should compare with their own golden set first, or turn the floor off by setting it equal to `RERANK_RELEVANCE_THRESHOLD`.

#### Re-measured on 2026-12-04: the cost per search

Reviewing the agent-mode search guard ([ADR-0011](./0011-agent-knowledge-search-guard_en.md)) found that when the model searched 「統一編號 發票抬頭」, the correct chunk ranked first at 0.028, passed the relevance threshold, and was still turned into no data by the floor of 0.065. "The model's queries are above the floor" above holds per question only.

Method: the queries the model actually sent in the ADR-0010 and ADR-0011 evaluations were reranked with the retrieval settings of 114 (`RERANK_TOP_K=20`, OpenVINO length 512, `CHUNK_SIZE=300`, `CHUNK_OVERLAP=100`), checking per search whether the floor hides the correct chunk. Everything was first reranked on the Intel iGPU (FP16); the 170 distinct searches whose best score is between 0.05 and 0.08, or whose correct chunk scores near a threshold, were reranked again on CPU (as on 114) and replaced. The best scores differ by a median of 0.0005 and at most 0.0024, so the rows below a floor of 0.05 come mostly from the iGPU and are approximate. Positives: 1,672 runs, 1,972 searches; negatives: 672 runs, 3,631 searches. All of these evaluations ran with the floor at 0.065, and with another floor the model might search differently, so this is an approximation.

| Floor | Searches with the correct chunk hidden (ranked first) | Positive questions affected | Runs with the correct chunk hidden in every search | Negative searches with no data | Negative runs with no data in every search |
|---|---|---|---|---|---|
| None (threshold 0.02 only) | 0 | 0 | 0 | 887 | 24 |
| 0.025 | 10 (10) | 3 | 2 | 1,036 | 25 |
| 0.03 | 12 (12) | 3 | 3 | 1,132 | 36 |
| 0.04 | 19 (17) | 4 | 3 | 1,290 | 39 |
| 0.05 | 25 (23) | 6 | 3 | 1,449 | 43 |
| 0.06 | 26 (24) | 6 | 3 | 1,564 | 55 |
| 0.065 | 30 (27) | 8 | 5 | 1,616 | 55 |

Corrected on 2026-12-04: this table was first measured with the retrieval settings of the local `.env` (50 reranked candidates, OpenVINO on the iGPU, length 256), giving 31 (29) searches, 7 questions, 4 runs and 1,561 negative searches at 0.065, and was wrongly described as using the same settings as the table above. It now uses the settings of 114; the numbers differ slightly and the conclusions are the same.

- Most hidden correct chunks rank first. The lowest score is 0.0209, for 「VPN」, so any floor above the relevance threshold hides some correct chunks.
- Of the 5 runs with the correct chunk hidden in every search, 4 are 「發票抬頭要打哪個統編」 in the ADR-0011 guard evaluations (3 answered wrong), and 1 is 「結婚可以請幾天假」, which only searched 「結婚」 (best score 0.0645) and still answered correctly.
- The floor exists so that, with `BLOCK_WEB_TOOLS_AFTER_KB=true`, a clear miss does not block the web. The three examples from 114 are all at 0.059 or above, so a lower floor catches none of them and values in between buy nothing: either 0.065 with the cost in the table, or off.
- 114 keeps `BLOCK_WEB_TOOLS_AFTER_KB=false`. Since ADR-0010 lists only the sources the answer cites and renumbers them, unused chunks no longer take up citation numbers either; with the block off, what the floor does is report a clear miss as no data instead of handing the model a few unrelated chunks.
- Compared with the real model (agent mode, the search guard adopted in ADR-0011, 10 runs each): 「發票抬頭要打哪個統編」 passed 10/10 with the floor at 0.065 and 7/10 at 0.02. Of the 3 failures at 0.02, 2 searched 7 times and answered that nothing was found, and no search returned the correct chunk: the relevance threshold of 0.02 hid it, not the floor. With the floor at 0.065 the same opening searches return nothing, and the model went on to 「發票」 or 「報銷」 and found it. 「查無的辦法」 in the agent set passed 10/10 at 0.02, with a median of 12 turns and at most 14, more than on 12-03 at 0.065. Turning the floor off did not make the affected question better. Like the ADR-0010 and ADR-0011 evaluations, this comparison used the retrieval settings of the local `.env` (50 reranked candidates, iGPU, length 256) and was not rerun with the settings of 114; the replay shows little difference between the two settings for this question (correct chunk hidden in 17 → 15 searches, 4 runs hidden in every search under both).

**Decision: the template value stays at 0.065.** The cost in the table is written into the configuration docs; setting it equal to `RERANK_RELEVANCE_THRESHOLD` turns it off. When changing the floor, check the agent-mode search guard as well, see ADR-0011.

### Follow-up: retrieval settings become required

2026-12-04. Reviewing the `.env` settings found three retrieval settings whose defaults in `config.py` differ from the template: `CHUNK_SIZE` 800 (template 300), `CHUNK_OVERLAP` 150 (template 100), and `RERANK_TOP_K` 50 (template 20). When `.env` leaves one out, the code default applies with no warning at startup. Chunk length and candidate counts, never measured before, were measured at the same time.

Method: with 114's retrieval settings (`RERANK_TOP_K=20`, OpenVINO length 512), on `eval/corpus` with the retrieval golden set (119 positives, 54 negatives); `TOP_K`, `RRF_K`, and `RERANK_WEIGHT` were also checked by replaying the model's actual queries from the previous section. Reranking ran on the iGPU (FP16), so only differences within the same measurement count. With 300-character chunks the corpus has only 136 chunks (114 has 642), so results about candidate counts are only indicative.

| `CHUNK_SIZE` / `CHUNK_OVERLAP` | Chunks | MRR | hit@1 | Negative rejection | Candidate recall |
|---|---|---|---|---|---|
| 200 / 67 | 193 | 0.945 | 0.933 | 0.574 | 0.962 |
| 300 / 100 (template) | 136 | 0.950 | 0.941 | 0.537 | 0.983 |
| 400 / 133 | 109 | 0.933 | 0.924 | 0.574 | 0.975 |
| 500 / 167 | 94 | 0.920 | 0.899 | 0.574 | 0.975 |
| 800 / 267 | 70 | 0.898 | 0.866 | 0.556 | 0.983 |

- 300 characters scores best on most metrics, and the answer golden set (136 positives) ranks them the same way. Longer chunks get steadily worse: by hit@1, 400 loses 2 questions, 500 loses 5, and 800 loses 9. At 800, the search text of 16 of the 70 chunks exceeds the reranker's length limit of 512 and is truncated. Negative rejection is lower at 300, by 2 questions.
- `TOP_K`: 20 is about the same as 30; 50 is worse, with the share of real searches whose correct chunk reaches the reranker falling from 92.4% to 88.5%.
- `RRF_K`: at 20 or 100 the candidates sent to the reranker are almost the same as at 60, so this corpus cannot tell them apart.
- `RERANK_WEIGHT`: neither 0.70 nor 1.0 beats 0.85, as in ADR-0007.
- `FINAL_K`: only 3 of 5,603 searches in the evaluations asked for more than the default 5 results.
- With the file name and section path added, the search text of a 300-character chunk reaches 255 tokens, so adding the query goes past 256; the commented template example for `RERANKER_OPENVINO_MAX_LENGTH` becomes 512, the same as on 114.

**Decision: `TOP_K`, `RERANK_TOP_K`, `FINAL_K`, `RERANK_WEIGHT`, `CHUNK_SIZE`, and `CHUNK_OVERLAP` become required.** The template values stay (30, 20, 8, 0.85, 300, 100). As with `RRF_K` and the two thresholds, the backend does not start without them, instead of quietly using different values. The other code defaults that differed from the template now match it: `CPU_BATCH_SIZE` 32, `MAX_FILE_SIZE_MB` 10, and `ALLOWED_ORIGINS` with only the two `localhost` origins. `RATE_LIMIT_PER_MINUTE` becomes 300 in both the template and the code: each page load calls 6 to 10 APIs, so 60 returns `429` during normal browsing; 114 was changed to 300 on 2026-11-30.

---

## Consequences

### Benefits

- Chunks of laws and of rule chapters carry where they come from, and vector search, BM25, and the reranker all see it.
- Scanned PDFs with a text stamp are no longer lost; PDF citations show the page.
- Slash and ROC-year dates can be counted, and dates no longer push the relevant chunk out of the returned results.
- The citation check in answer evaluation works again for record questions, and the counting tool no longer counts rule passages as records.
- The built-in evaluation corpus has a PDF, a DOCX, and slash dates, with 54 negatives, so future changes can be measured.

### Trade-offs and risks

- **The index must be rebuilt**: section paths, page numbers, the new numbering, and the new PDF and DOCX extraction take effect only after running `POST /api/documents/rebuild-index` once. PDFs whose original file is still present are re-extracted, and stamped scanned pages are sent to OCR this time, so it takes longer and costs more than the original upload.
- **Longer reranker input**: every candidate carries an extra line with the file name and section, 12% more tokens on average on the built-in corpus, and reranking time grows roughly in proportion.
- **Section detection is rule-based**: it knows Markdown headings, DOCX heading styles, and 「第 X 編／章／節／條」. PDFs carry no reliable heading information, so only lines written like law divisions become sections; other PDFs get only the file name.
- **Headers and footers stay in chunks**: headers and footers repeated on every PDF page still go into the chunks and take up some of the chunk length.
- **Slide-style PDFs are sent to OCR too**: a slide page with a full-page background picture and little text meets the stamped-scan rule, so admin uploads and index rebuilds send it to OCR, which takes more time and costs more.
- **Re-uploads are not flagged as duplicates**: the new PDF and DOCX extraction changes `documents.content`, so a file uploaded before the upgrade is treated as new when uploaded again.
- **Returning 5 chunks makes each search's prompt longer**, and with a large `CHUNK_SIZE` it is easier to hit `MAX_TOOL_RESULT_CHARS`.
- **Limits of the set**: the new PDF, DOCX, and CSV were made to cover these fixes. They measure the fixes themselves, not the mix of documents a real organization has.

### Upgrade and rollback

- **Upgrade**: switch to the new code and restart; BM25 is rebuilt automatically because the tokenizer rules version changed. Then run `POST /api/documents/rebuild-index` once as an admin. In `.env`, only `SIMILARITY_THRESHOLD` needs deleting; the template values of `RERANK_TOP_K` and `CHUNK_OVERLAP` are unchanged (20 and 100). See the [upgrade guide](../upgrading_en.md#upgrading-from-901-to-910) for the steps and behaviour changes.
- **Rollback**: switch back to the 9.0.1 code. BM25 is rebuilt automatically and the extra `section` and `page` are ignored; the vectors were computed from the search text, so run `POST /api/admin/vector-store/reindex` once after rolling back to recompute them from the chunk text.

---

## References

- Anthropic. [Introducing Contextual Retrieval](https://www.anthropic.com/news/contextual-retrieval). 2024 (a context prefix per chunk; the share of queries whose answer is missing from the top 20 drops 35% with embeddings alone, 49% with BM25 as well, and 67% with reranking on top).
- RAGFlow. [rag/app/laws.py](https://github.com/infiniflow/ragflow/blob/v0.27.3/rag/app/laws.py), v0.27.3 (the law template puts the heading path in every chunk).
- Onyx. [chunk_content_enrichment.py](https://github.com/onyx-dot-app/onyx/blob/74b57a5f501458733d2ef7a209343cd4e2ed787f/backend/onyx/document_index/chunk_content_enrichment.py) (a `title_prefix` on every chunk; both embeddings and the keyword index use the prefixed text).
- Microsoft. [Chunk large documents for vector search solutions in Azure AI Search](https://learn.microsoft.com/en-us/azure/search/vector-search-how-to-chunk-documents) (chunk size and overlap guidance).
- Cohere. [Rerank best practices](https://docs.cohere.com/docs/reranking-best-practices) (calibrating a rerank threshold with 30 to 50 borderline queries).