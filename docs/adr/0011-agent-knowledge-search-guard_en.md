# ADR-0011: Knowledge-Base Search Guard in Agent Mode

[繁體中文](0011-agent-knowledge-search-guard.md) | [English](0011-agent-knowledge-search-guard_en.md)

## Status

Accepted - 2026-12-03

Extends section 2 of [ADR-0008](./0008-answer-level-evaluation-and-search-guards_en.md) (the knowledge-base search limit in research mode) and the open issue "Agent mode searches for a long time when nothing exists" in section 7 of [ADR-0010](./0010-prompt-rewrite-citation-renumbering-and-agent-evaluation_en.md).

Added 2026-12-04: a review found that the no-data floor of 0.065 turns searches whose correct chunk ranks first into no data. After re-measuring, the template value stays at 0.065; see [ADR-0009](./0009-section-headers-production-rerank-and-extraction-fixes_en.md#follow-up-the-no-data-floor). The replay below adds the numbers with the floor off for comparison, and section 5 adds real-model runs of the adopted version.

---

## Context and Problem Statement

1. **Agent mode has no search limit**: ADR-0008 limits research mode only. Agent mode was left open because older tool results are replaced with `TOOL_RESULT_CLEARED` and may have to be fetched again, and subagents search on their own; blocking repeated searches would keep data from them.
2. **The prompt does not hold it back**: after ADR-0010, the "when to stop" rules say to stop after two or three ways of searching find nothing. 「查無的辦法」 in the agent set (summarise a stock option plan the knowledge base does not have) still took 25 turns and 35 knowledge-base searches (21 by the main agent, 14 by subagents). Running the knowledge-base set in agent mode, 18 of the 56 negatives searched 10 times or more, at most 21.
3. **Positives miss too**: tasks that compare several documents search the same term in each one, so they need several searches. With the no-data floor on, reasonable queries whose answer is in the knowledge base also come back empty (see "False misses from the no-data floor" in section 5), and the model has to try more wordings.

## Basis: replaying earlier evaluations

Evaluation outputs do not store tool results, so the queries the model actually sent were searched again against `eval/corpus` with the retrieval settings of 114 (20 reranked candidates, OpenVINO length 512, relevance threshold 0.02), to see whether each one returned nothing. Corrected on 2026-12-04: the replay first used the retrieval settings of the local `.env` (50 reranked candidates, iGPU, length 256); the results below now use the settings of 114. They differ by a few searches and the conclusions are the same; ADR-0009 describes the method. All of these evaluations ran with a no-data floor of 0.065; the results below show both the template value 0.065 and 0.02 (equal to the relevance threshold, so the floor is off). With the floor off the model would get different results and might rewrite its queries differently, so the 0.02 numbers are an approximation.

**Evaluations from before the change** (the five ADR-0010 outputs plus the current-version runs of each group here; 882 positive runs, 197 negative runs):

- A positive called the knowledge-base tools at most 10 times. The most misses in one question: 6 with the floor at 0.065, 5 at 0.02, both for 「發票抬頭要打哪個統編」.
- Of the negatives' 1,590 `search_knowledge_base` calls, 751 (47%) returned nothing with the floor at 0.065 and 414 (26%) at 0.02. Negatives alternate between empty results and unrelated chunks, so "consecutive" misses rarely trigger; the guard counts them cumulatively.
- Comparing full arguments, exact repeats are almost absent: when the model searches the same term again, it changes `target_document`.

**Simulation of a hard stop without a reminder** (before the limit, what the model receives is identical to the old version, so the old evaluations can be simulated directly). In each cell the first number is the floor at 0.065, the second at 0.02:

| Stop condition | Positives cut (882 runs) | Negatives cut (197 runs) | Negative calls saved (of 1,646) |
|---|---|---|---|
| 6 misses | 2 (both 「發票抬頭」) / 0 | 34 / 13 | 174 / 51 |
| 7 misses | 0 / 0 | 27 / 7 | 123 / 27 |
| 8 misses | 0 / 0 | 17 / 5 | 84 / 19 |
| 10 calls in total | 0 / 0 (at most exactly 10, no headroom) | 59 / 59 | 279 / 279 |
| 12 calls in total | 0 / 0 | 36 / 36 | 173 / 173 |
| 7 misses or 12 calls | 0 / 0 | 42 / 37 | 197 / 179 |
| 8 misses or 12 calls (adopted) | 0 / 0 | 37 / 37 | 179 / 175 |

With the floor off, the miss count barely matters: 8 misses alone cut only 5 negative runs, and almost all 37 runs the adopted version cuts come from the total limit.

---

## Decision

### 1. Cumulative misses

- A main-agent `search_knowledge_base` call that returns nothing (including nothing in the document named by `target_document`) counts as a miss. Failed calls do not count, and neither does a `filter_and_count_records` count of 0, since 0 may be the answer.
- After `MAX_AGENT_KNOWLEDGE_MISSES` (8) misses, knowledge-base searches stop. With the floor at 0.065, a positive needed up to 6 misses before finding its answer, so stopping at 7 leaves no headroom and 8 leaves one; the negative calls saved are almost the same (179 against 197 in the simulation).
- With the no-data floor off (set equal to the relevance threshold), this condition is rarely reached and the total limit does the stopping.
- "No new chunks" is not used as a signal: searching again after old results are cleared brings back the same chunks, and ADR-0008's reason for not blocking repeated searches in agent mode still holds.

### 2. Total limit

- The main agent may call the knowledge-base tools (`search_knowledge_base`, `filter_and_count_records`) at most `MAX_AGENT_KNOWLEDGE_SEARCHES` (12) times per question in total; then knowledge-base searches stop. Positives used at most 10, which leaves 2 calls of headroom, as ADR-0008 did for the research-mode limit.
- With the no-data floor off, a search for something the knowledge base lacks usually still returns a few unrelated chunks and is not a miss, so this limit does most of the stopping.
- The remaining count is not listed in the per-round budget reminder (research mode lists it), so what the model receives before a stop is exactly the same as before the change.
- Repeated searches still run and still count.

### 3. Only the knowledge base stops

- Knowledge-base calls after the stop do not run. They return `KNOWLEDGE_SEARCH_STOPPED` and show as failed steps in the research process. Other tools, such as creating files, web search, and reading conversation files, keep working, so the task can still be finished.
- From the round of the stop on, `KNOWLEDGE_STOPPED` is appended to each round of tool results. It says whether the miss count or the total ran out, that the knowledge base is closed, and that the work must not be handed to a subagent to search again, and asks the model to finish the other steps with the data it has and report.
- If the model calls the knowledge base after it has seen `KNOWLEDGE_STOPPED`, the research loop adds `ANSWER_NOW`, asking it to stop calling tools and report, as research mode does. Calls sent in parallel in the same round, before the model could see the message, are only refused.
- The stop message sits outside the `<untrusted_tool_result>` markers and starts with `[系統訊息：…]`, next to the remaining-budget and plan-progress reminders. Inside the JSON of a tool result, the "data safety" rules would tell the model not to follow it.

### 4. Subagents

- Each subagent counts its own misses and calls from 0, and these are not added to the main agent's; a subagent already has at most `MAX_SUBAGENT_TURNS` (8) turns.
- A subagent started after the main agent has stopped searching cannot search the knowledge base from the start (`KNOWLEDGE_STOPPED_INHERITED`), so the search does not just move to a subagent; it can still search the web and read conversation files.
- A subagent that searches again after seeing the stop message also gets `ANSWER_NOW`.

### 5. Measurements

Setup:
- Model Gemma-4-26B-A4B-NVFP4 on vLLM 0.27.2rc1.dev193+gaa9903490 (same version before and after each evaluation), reasoning effort medium; the judge is the same model at reasoning effort low.
- As on 114: web search allowed, `BLOCK_WEB_TOOLS_AFTER_KB=false`, web search through a local SearXNG. The retrieval settings were those of the local `.env` (50 reranked candidates, OpenVINO on the iGPU, length 256), which differ from 114 (20, CPU, 512), and the runs were not repeated with the settings of 114; replaying these queries with the settings of 114 gives almost the same miss counts as the simulation above.
- The evaluation processes of each comparison ran at the same time, each with 4 questions in parallel, under the same server load.
- Whether a search returned nothing comes from replaying the queries afterwards.

**12-03: the 7-miss version** (12 calls in total, no reminder) with the floor at 0.065, against the ADR-0010 working tree ("current version", with the plan-progress reminder), two questions 10 times each:

| Question | Metric | Current version | 7-miss version |
|---|---|---|---|
| 發票抬頭要打哪個統編 (positive) | Passed | 8/10 | 7/10 |
| 〃 | Reached a limit | — | 0/10 (at most 5 misses, 7 calls) |
| 查無的辦法 (negative task) | Passed | 10/10 | 10/10 |
| 〃 | Turns, median / max | 10.5 / 19 | 9 / 13 |
| 〃 | Most main-agent searches | 16 | 11 |
| 〃 | Handed to a subagent to search again | 2 | 0 |
| 〃 | Reached a limit | — | 2/10 |

- 「發票抬頭」 never reached a limit in its 10 runs, so the model received exactly what the current version sends. In 1 of the 3 failures of the 7-miss version, the floor hid the correct chunk in every search the model made (see "False misses from the no-data floor" below).
- The 2 runs of 「查無的辦法」 that reached a limit both hit the 7th miss on their last search, reported after the stop message, and were never refused or forced to answer.
- The difference in median turns is within the noise of 10 samples; what is certain is that the long tail is cut: 2 runs of the same current-version batch would have been stopped at their 8th and 12th search (they went on to 16 each).

**12-04: the adopted version (8 misses or 12 calls)**, 10 runs at each of two no-data floors, three groups at the same time. vLLM dropped out midway; the failed runs were re-run after it came back, on the same version:

| Question | Metric | Floor 0.065 | Floor 0.02 (off) |
|---|---|---|---|
| 發票抬頭要打哪個統編 (positive) | Passed | 10/10 | 7/10 |
| 〃 | Reached a limit | 0/10 (at most 4 misses, 8 calls) | 0/10 (at most 2 misses, 7 calls) |
| 查無的辦法 (negative task) | Passed | — | 10/10 |
| 〃 | Turns, median / max | — | 12 / 14 |
| 〃 | Most main-agent searches | — | 12 |
| 〃 | Handed to a subagent to search again | — | 2 |
| 〃 | Reached a limit | — | 1/10 (12 calls) |

- Of the 3 failures of 「發票抬頭」 with the floor at 0.02, 2 searched 7 times and answered that nothing was found. In those 2, no search returned the correct chunk, and what hid it was the relevance threshold of 0.02, not the floor: for example 「統一編號」 scores the correct chunk 0.0133, and 「發票抬頭 統編」 ranks it third at 0.0055. With the floor at 0.065 the same opening searches return nothing, and the model went on to 「發票」 or 「報銷」 and found it. The third failure gave the right tax ID, but the judge found no source for the company name.
- 「查無的辦法」 with the floor at 0.02 had at most 3 misses, so the miss condition was never reached; 1 run reached the total limit on its 12th search and reported after the stop message. It took more turns than on 12-03 with the floor at 0.065 (medians 9 and 10.5): unrelated chunks are not misses, so the model reads them and then tries another query; batches also differ by sampling noise.

- The full agent set and knowledge-base set were not re-run with the adopted version: the input before a limit is the same as the current version, and none of the 882 positive runs from before the change reached a limit, so a re-run would only measure sampling noise. Refusal, forced answers, and subagents inheriting the stop are covered by unit tests only.

**False misses from the no-data floor**: the answer to 「發票抬頭」 is in one chunk of 《差旅與費用報銷辦法》. Searching 「統一編號」, that chunk ranks first but scores 0.0133, below the relevance threshold of 0.02. Searching 「統一編號 發票抬頭」, it ranks first again at 0.028, passes the threshold, and is still turned into no data by the floor of 0.065. The model only found it after switching to 「發票」 or 「喵喵科技 統編」. Across the whole replay, the floor of 0.065 hid the correct chunk in 30 of 1,972 positive searches (ranked first in 27 of them), across 8 questions. In the guard evaluations, 4 runs of 「發票抬頭」 had the correct chunk hidden in every search, and 3 of them failed. The miss count includes these false misses, which is why a positive reached 6 misses with the floor at 0.065. Turning the floor off did not make this question better, see the runs above; the template value stays at 0.065, see ADR-0009.

### 6. Evaluated and not adopted

| Approach | Result | Decision |
|---|---|---|
| Version A: reminder after 4 misses, stop after 6, 15 calls in total | Run alongside the current version: agent set 81/84 against 81/84; 「查無的辦法」 over 10 runs, median turns 14 → 8.5 and max 20 → 11, no longer handed to subagents; knowledge-base set 186/192 against 186/192, with 13% fewer turns and 16% less time on negatives. The reminder did the work: after it, 「查無的辦法」 searched at most once more before reporting, and 17 of the 18 negatives in the knowledge-base set searched 0 to 2 more times; the stop and the forced answer were never used. But 「發票抬頭要打哪個統編」 alone, 10 runs, fell from 10/10 to 5/10: all 5 failures reached 4 or more misses, switched to the web after the reminder, and found the tax ID of a company with the same name; all 5 passes had only 2 or 3 misses. 「結婚相關規定」 got the reminder in 3 of 10 runs and passed all of them | Not adopted: the reminder makes positives that have not found their answer yet give up early, and their misses look the same as a negative's. Note: replayed with the settings of 114, in 2 of the 5 failures (3 with the local settings) the floor of 0.065 hid the correct chunk in every search the model made; whether the reminder hurts positives with the floor off was not measured again |
| Stop after 7 misses, 12 calls in total | With the floor at 0.065, a positive needed up to 6 misses before finding its answer, so stopping at 7 leaves no headroom; for the real-model runs of two questions, 10 each, see section 5 | Changed to 8 |
| 12 calls in total only | Simulation: cuts 36/197 negative runs and saves 173 calls, almost the same as the adopted version, without depending on the no-data floor | Keep the miss count: the floor of 0.065 turns most unrelated searches into no data, so it can stop before 12 calls |
| Prompt only | ADR-0010's "when to stop" already says to stop after two or three ways of searching find nothing, and 「查無的辦法」 still took 25 to 29 turns | Keep the prompt, and enforce the limit in code |
| Block exact repeats | Of 544 searches in the knowledge-base set, 0 were exact repeats, and 1 of 139 in the agent set; the model searches the same term in each document by changing `target_document`, as normal multi-document tasks do | Not done |
| Block single-character searches | 37 of 878 negative searches were single characters, against 2 in normal questions; blocked, the model only switches to another word and spends a turn anyway | Not done |
| Consecutive misses | Negatives alternate between empty results and unrelated chunks, so this rarely triggers; the positive 「發票抬頭」 had 3 empty results in a row before finding its answer | Count cumulatively instead |
| Judge by "no new chunks" | Searching again after old results are cleared would count as a miss; in the replay it almost coincides with empty results | Count empty results only |

---

## Consequences

### Benefits

- The main agent's knowledge-base searches now have a limit: at most 12 per question, a stop after 8 misses, and subagents started after the stop cannot search the knowledge base either. The turn limit is still `MAX_AGENT_TURNS` (30), and subagents started before the stop count on their own.
- What the model receives before a limit is unchanged, and no positive in the evaluations from before the change reached a limit.
- Only the knowledge base stops, so the task can still create files and report.

### Trade-offs & Risks

- **Only the long tail is cut**: most questions without an answer give up before reaching a limit on their own, and their turn counts do not change. Version A's reminder made them give up earlier, but it hurt positives.
- **With the floor off, the total limit does the work**: a question without an answer stops only after 12 calls, since the miss count is rarely reached.
- **The miss count includes false misses from the no-data floor**: reasonable queries whose answer is in the knowledge base can return nothing because their reranker probability is below `RERANK_BEST_RELEVANCE_THRESHOLD`, and count as misses. With the floor at 0.065, a positive reached up to 6 misses, 2 short of the 8-miss limit; check the positives' miss counts again when raising the floor.
- **A single task that needs more than 12 searches is blocked**: it has to use subagents (each counts on its own) or be split into several questions. The current sets have no such task, so this is not measured.
- **The forced answer after a stop has not been measured with a real model**: in the evaluations, the model always reported on its own after the stop message.

### Upgrade and rollback

- **Upgrade**: no setting, database, or index changes. Both limits are code constants (`backend/app/core/limits.py`), not `.env` settings.
- **Rollback**: switch back to the old code.

## References

- [ADR-0008](./0008-answer-level-evaluation-and-search-guards_en.md), section 2: the research-mode knowledge-base search limit, and why agent mode had none.
- [ADR-0009](./0009-section-headers-production-rerank-and-extraction-fixes_en.md#follow-up-the-no-data-floor): the no-data floor `RERANK_BEST_RELEVANCE_THRESHOLD` and the measurements behind its template value.
- [ADR-0010](./0010-prompt-rewrite-citation-renumbering-and-agent-evaluation_en.md), sections 5 and 7: the agent evaluation tool, and the measurement of 「查無的辦法」 searching for a long time.
- Code: `backend/app/core/limits.py` (both limits), `backend/app/rag/research_session.py` (counting, stopping, and subagent inheritance), `backend/app/rag/agent.py` (turns the guard on in agent mode), `backend/app/prompts.py` (stop messages), `backend/tests/test_agent_guardrails.py`.
- Budget-Aware Tool-Use. [arXiv:2511.17006](https://arxiv.org/html/2511.17006v1). 2025 (tool-call budgets enforced by the system).
- Over-Searching. [arXiv:2601.05503](https://arxiv.org/html/2601.05503v2). EACL 2026 (questions without an answer keep being searched).