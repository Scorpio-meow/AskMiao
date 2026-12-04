# AskMiao Architecture Decision Records (ADR)

[繁體中文](README.md) | [English](README_en.md)

This directory records the major architectural decisions behind AskMiao: the problems at the time, the chosen solutions, and the trade-offs accepted. Code shows *how* the system works; ADRs explain *why*, so a deliberate design is not "fixed" later as if it were a bug.

---

## ADR Index

| ADR | Title | Status | Date | Versions | Summary |
|---|---|---|---|---|---|
| [ADR-0001](./0001-hybrid-rag-and-security_en.md) | Contextual Hybrid RAG & Dual-Token Security Architecture | Accepted | 2026-08-01 | 1.0.0 | Adopts FAISS + Whoosh + Cross-Encoder RAG and RSA-2048 JWT dual-token defense; its score normalization fusion was superseded by ADR-0003 |
| [ADR-0002](./0002-external-tools-and-outbound-safety_en.md) | External Tool Extensibility & Outbound Request Safety | Accepted | 2026-09-01 | 2.1.0–2.2.1 | Database-driven custom API / MCP tool registration with a centralized SSRF guard and error code mechanism |
| [ADR-0003](./0003-rrf-relevance-citations-and-tool-trust_en.md) | RRF Fusion, Relevance Threshold, Citations & Tool-Output Trust Boundary | Accepted | 2026-09-24 | 3.0.0 | Standard RRF with both tracks always running, a relevance threshold on the reranker probability, answer citations mapped to sources, and a trust boundary plus web restrictions for tool output; supersedes ADR-0001's score normalization fusion |
| [ADR-0004](./0004-tool-admin-permissions-and-subprocess-isolation_en.md) | Tool Management Permissions, MCP Subprocess Isolation & Per-Hop SSRF Validation | Accepted | 2026-09-25 | 3.0.0 | MCP servers and custom API tools are managed by admins only, stdio subprocesses no longer inherit backend secrets, and every redirect of an outbound request is SSRF-validated again; extends ADR-0002 |
| [ADR-0005](./0005-chunk-id-index-and-database-source-of-truth_en.md) | Chunk Index Keyed by Database chunk_id | Accepted | 2026-09-24 | 3.0.0 | Chunks live in the `rag_chunks` table, FAISS (`IndexIDMap2`) and BM25 are keyed by chunk_id and reconciled against the database at startup, replacing list-position alignment and daily rebuilds; extends ADR-0001 |
| [ADR-0006](./0006-tool-call-approval_en.md) | In-Chat Approval for Tools with Side Effects | Accepted | 2026-09-27 | 4.0.0 | Custom API tools and MCP servers gain a `requires_approval` flag; the agent pauses before calling them until the asking user approves in the chat, and nothing runs on a timeout or without an approver; extends ADR-0003 and ADR-0004 |
| [ADR-0007](./0007-han-ngram-bm25-and-passage-level-evaluation_en.md) | Han Unigram and Bigram Fields in BM25, Evaluated with a Chunk-Level Benchmark | Accepted | 2026-11-01 | 8.0.0 | BM25 indexes single Han characters and Han bigrams alongside jieba words, so chunks are still retrieved when jieba mis-segments; evaluation gains chunk-level metrics labelled with verbatim snippets and a built-in benchmark corpus, and records the tweaks that were tried and rejected; extends ADR-0003 |
| [ADR-0008](./0008-answer-level-evaluation-and-search-guards_en.md) | Answer-Level Evaluation, a Knowledge-Base Search Limit in Research Mode, and Neighbouring Text | Accepted | 2026-11-13 | 8.13.0 | Grades the final answers by running the full research loop with a real model; research mode allows at most 6 knowledge-base searches per question and blocks repeated ones; knowledge-base results carry the neighbouring text; extends ADR-0003 and ADR-0007 |
| [ADR-0009](./0009-section-headers-production-rerank-and-extraction-fixes_en.md) | Section Paths in the Search Text, the Production Rerank Candidate Count, and Extraction Fixes | Accepted | 2026-12-01 | 9.1.0 | Vector search, BM25, and the reranker see "file name > section path" plus the chunk; PDFs are chunked page by page with page numbers, and stamped scanned pages are OCR'd; dates share slash and ROC-year forms and are no longer pinned; measured with 114's settings, `RERANK_TOP_K=20` and an overlap of 100 stay; follow-ups add a no-data floor of 0.065 and make six retrieval settings required; extends ADR-0005, ADR-0007, and ADR-0008 |
| [ADR-0010](./0010-prompt-rewrite-citation-renumbering-and-agent-evaluation_en.md) | Prompt Rewrite for Research and Agent Modes, Citation Renumbering, and Agent Mode Evaluation | Accepted | 2026-12-03 | 10.0.0 | The research, agent, and subagent prompts are rewritten into shared sections where each rule is written once; citation numbers are renumbered from 1 in order of first use once the answer is complete; forced answers on vLLM keep the tool declarations; agent mode adds a plan progress reminder; adds an agent mode evaluation tool and question set; supplements ADR-0003 and ADR-0008 |
| [ADR-0011](./0011-agent-knowledge-search-guard_en.md) | Knowledge-Base Search Guard in Agent Mode | Accepted | 2026-12-03 | 10.0.0 | After 8 knowledge-base searches that return nothing, or 12 knowledge-base tool calls in total, agent mode stops searching the knowledge base; only the searches stop, not the task; subagents count on their own; supplements ADR-0008 and ADR-0010 |

```mermaid
flowchart LR
    A1["ADR-0001<br/>Hybrid RAG and dual tokens"] -->|fusion superseded| A3["ADR-0003<br/>RRF, threshold, citations, trust boundary"]
    A1 -->|chunk storage extended| A5["ADR-0005<br/>chunk_id index"]
    A5 -->|stable key for citations| A3
    A2["ADR-0002<br/>External tools and outbound safety"] -->|permissions and isolation extended| A4["ADR-0004<br/>Tool permissions, subprocess isolation"]
    A4 -->|call time extended| A6["ADR-0006<br/>Tool call approval"]
    A3 -->|known risk mitigated| A6
    A3 -->|BM25 tokenization and evaluation extended| A7["ADR-0007<br/>Han n-gram BM25 and chunk-level evaluation"]
    A7 -->|answer-level evaluation extended| A8["ADR-0008<br/>Answer evaluation, search limit, neighbouring text"]
    A3 -->|research loop extended| A8
    A5 -->|chunks gain section paths| A9["ADR-0009<br/>Section paths, rerank candidates, extraction fixes"]
    A8 -->|evaluation fixes and new questions| A9
    A3 -->|citation numbers and research loop extended| A10["ADR-0010<br/>Prompt rewrite, citation renumbering, agent evaluation"]
    A8 -->|agent mode evaluation extended| A10
    A8 -->|limit for agent mode| A11["ADR-0011<br/>Agent mode search guard"]
    A10 -->|open issue| A11
```

---

## When to write an ADR

Add an ADR only when all three hold:

1. **Hard to reverse**: changing your mind later is expensive, as with data formats, index structures, or permission models.
2. **Surprising without context**: without the reasoning, a reader would take the design for a defect.
3. **A real trade-off**: other viable options existed and one was chosen for specific reasons.

Decisions that are easy to undo, or simply the obvious approach, belong in code comments or the changelog.

## Guidelines

- **File name**: `NNNN-short-english-slug.md`, numbered sequentially; every ADR has an `_en.md` English version with the same content.
- **Title**: `ADR-NNNN: Decision title`, followed by the language switch links.
- **Status**: `Proposed`, `Accepted`, `Deprecated`, or `Superseded`, with a date; when an ADR extends or supersedes another, say so below the status.
- **Sections**:
  1. **Context**: why a decision was needed and which concrete problems existed.
  2. **Decision**: the chosen solution and, where useful, the rejected options and why.
  3. **Consequences**: benefits, trade-offs, and risks; add "Upgrade & Rollback" when existing deployments are affected.
- **Amendments**: when a decision is partly reversed or extended, append an "Amendments" entry (date, summary, link to the new ADR) to the original ADR instead of rewriting its decision.
- **Retrospective records**: an ADR written after the fact states, in its status section, when it was written and which implementation it describes.