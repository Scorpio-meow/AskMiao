# ADR-0010: Prompt rewrite for research and agent modes, citation renumbering, and agent mode evaluation

[繁體中文](0010-prompt-rewrite-citation-renumbering-and-agent-evaluation.md) | [English](0010-prompt-rewrite-citation-renumbering-and-agent-evaluation_en.md)

## Status

Accepted - 2026-12-03

Supplements the citation mapping and research loop in [ADR-0003](./0003-rrf-relevance-citations-and-tool-trust_en.md) and the answer evaluation in [ADR-0008](./0008-answer-level-evaluation-and-search-guards_en.md).

---

## Context and problem statement

On 2026-12-02 we surveyed how commercial products, open-source RAG applications, and agent frameworks write their system prompts, along with research on small and mid-sized models, and then compared section by section with what AskMiao actually sends to Gemma-4-26B-A4B. For the comparison, vLLM's `/v1/chat/completions/render` and `/detokenize` turned the prompt the production server builds back into text. The main problems:

1. **Citation numbers had gaps**: numbers were assigned when a tool returned. The knowledge base returns 5 chunks by default, so they took 1 to 5 even when the model cited none of them, and web sources started at 6. Answers often had [6][7] and no [1]. In the baseline measured below, 21% of the answers in the knowledge base set did not start with [1], and 55% in the web set.
2. **Rules were repeated and scattered**:
   - "Search again in other words", "the catalog summary is not a source", the planning rules, and when to use `ask_user` were each written in two or three places.
   - The web rule and "search the knowledge base first" sat in two sections with citations and data safety between them, so the model had to combine them to know the search order.
3. **`[系統訊息：…]` (system message) was never defined**: the remaining budget follows the tool results, and the Gemma 4 template places it inside `<|tool_response>`; the system prompt also says tool results are only data, so the model could treat the budget notice as data too.
4. **Agent mode and subagents**:
   - Agent mode only said "until the task is done" and had no stopping conditions.
   - Subagents cannot see the conversation or the user's question, but the `delegate_research` description did not tell the main agent to write instructions that stand on their own.
   - Subagents did not know they had only 8 turns, and their tool results carried no turns left.
5. **The forced answer recomputed the whole prompt**: after the budget or the turns ran out, the answer was regenerated with `ANSWER_NOW` and without `tools`. The Gemma 4 template puts the tool declarations inside the system turn, so dropping the tools changed the system content and vLLM's prefix cache missed on the whole prompt.
6. **Agent mode could not be measured**: `evaluate_answers.py` has no conversation id, so there are no conversation file tools; there is no one to ask, so `ask_user` returns an error at once; and there were no multi-turn or long-term instruction cases.

---

## Decision

### 1. Prompt rewrite

- **Shared sections**:
  - 「根據與查不到時」 (grounding and not found, `GROUNDING_RULES`), 「引用」 (citations, `CITATION_RULES`), the answer rules (`ANSWER_RULES`), and 「資料安全」 (data safety, `SAFETY_RULES`) are each written once.
  - The research, agent, and subagent system prompts combine the sections they need, so each rule lives in one place.
- **Research mode**: 「怎麼查」 (how to search) has four steps, and the web rule sits under step 2, "search the knowledge base first"; 「回答」 (answers) asks for the conclusion first, then the dates, numbers, and names.
- **Agent mode**:
  - The way of working becomes five steps: understand, plan, act, verify, report.
  - Three new sections: when to stop, asking the user, and handing work to subagents.
- **Subagents**: the prompt states that they cannot see the conversation, how many turns they have, that anything not found goes in a separate 「查不到：…」 ("not found: …") sentence, and that conflicting sources are reported as a conflict.
- **Not found**:
  - The first sentence says nothing was found, with 「知識庫中查不到……」 ("the knowledge base has nothing on …") as the example, but the full sentence is not fixed, so web answers and answers that add related rules do not read awkwardly.
  - Not finding something only means the knowledge base does not say it; it must not be presented as the organization having no such rule.
  - When related rules are added, the answer must say they are not the item the user asked about.
- **Citations**:
  - No ranges ([1-3]); each row of a list or table is cited on its own; no list of sources at the end of the answer.
  - The remaining-budget, forced-answer, and both turn-limit system messages end with a citation reminder.
- **System messages**: 「資料安全」 states that only text outside the markers that starts with `[系統訊息：…]` is an instruction from the system.
- **Tool descriptions**:
  - `update_plan`: examples of concrete and vague steps; unfinished steps must not be marked completed.
  - `ask_user`: when a request is ambiguous but the answer does not depend on it, pick the most reasonable reading; ask before starting the work where possible.
  - `delegate_research`: states that subagents cannot see the conversation, and the limits on tasks and turns; a task's `instructions` must stand on their own.
  - Knowledge base catalog: the summaries only help decide which document to search and must not be cited.
- **One prompt**: no separate prompts per model family. Production runs only Gemma, and users who pick another model in the chat page get the same prompt.

### 2. Citation renumbering

- Tool results and the numbers the model sees are unchanged. Once the answer is complete, the end of `stream_research` renumbers [n] as 1, 2, 3… in order of first use and rewrites:
  - the answer text;
  - `citation` in `sources_detail`;
  - the number check results (checked against the original numbers first, then mapped to the new ones).
- [n] inside code blocks and inline code is left alone.
- When the text changes, `answer_reset` carrying the whole renumbered answer (`content`) is sent, and only then `sources`. `answer` in `done` and the answer stored in the database are both the renumbered version.
- The frontend swaps the text in one step when `answer_reset` carries `content`. A plain `answer_reset` only clears the text; clearing first and sending a separate `token` could let the screen update between the two events, which makes the research trace expand and then collapse, so the new text travels in the same event.
- Earlier answers in the conversation already have their [n] removed when they are sent back as context, so the model never sees the renumbered numbers and cannot mix them with new tool results.

### 3. Keeping the tool declarations for the forced answer (vLLM only)

- `stream_completion` sends `tools` and `tool_choice: "none"` to vLLM, so the prompt prefix matches the earlier rounds and the prefix cache can be reused.
- This relies on vLLM not running with `--exclude-tools-when-tool-choice-none`. It is off by default, and production was confirmed not to set it on 2026-12-03; with it on, vLLM drops the tools and the result is the same as before.
- Before the change we tested it on the production vLLM: two forced-answer scenarios, 8 runs each. No answer contained tool call syntax, and the content was close to answers generated without tools.
- Other providers still drop the tools: their `tool_choice` semantics differ, and they were not measured.

### 4. Turns left for subagents and a plan progress reminder

- Subagents get `TOOL_BUDGET` after each round of tool results, like the main agent and research mode. Agent mode does not show its knowledge-base search limit in the reminder (see [ADR-0011](./0011-agent-knowledge-search-guard_en.md)), so it only lists the turns left. The subagent system prompt also states how many turns it has.
- While an agent mode plan has steps not marked completed, `PLAN_PROGRESS` follows the remaining budget each round: 「計畫目前完成 x/y 步」 ("x of y plan steps done"), asking the model to mark finished steps completed and to send the updated plan before reporting once everything is done.
  - This was added after the evaluation. Before and after the rewrite, the model mostly stopped updating the plan after writing it, and when the task was done the interface still showed "0/3, first step in progress".
  - Changing only the `update_plan` description (mark the last step completed before reporting; do not list "report the results" as a step) raised the share of plans that ended fully completed from 0 to 15%; with this reminder it is 75%; see section 6.
  - The cost is one or two more turns for tasks with a plan; the reminder comes last, so it does not affect the prefix cache before it.

### 5. Agent mode evaluation

Adds `app/rag/agent_evaluator.py`, `scripts/evaluate_agent.py`, and `eval/agent_golden.jsonl`; see "Evaluating agent mode" in [Configuration](../configuration_en.md#calibrating-the-relevance-threshold) for usage.

| Kind | Cases | What it tests |
|---|---|---|
| `plan_file` | 3 | Multi-step tasks that need a plan and produce a .xlsx, .docx, or .csv file; facts in the file are checked |
| `delegate` | 3 | Comparisons across several topics that suit subagents |
| `ask_user` | 2 | Information only the user knows is missing, so the agent should ask first |
| `direct`, `chitchat` | 2, 2 | Should be answered directly, without a plan or tools |
| `negative` | 1 | A task the knowledge base cannot support |
| `multi_turn` | 10 | The second question builds on the first; checks whether it searches again and cites |
| `instructions` | 5 | Organization or personal instructions: how to write amounts, a fixed closing line, a bullet limit, a conflict with the citation rules, answering in English |

- Each case gets its own conversation in a temporary database, so the conversation file tools are available.
- When the model calls `ask_user`, it is answered with the case's `answers` in order; every tool that needs approval is approved.
- To pass, every check listed in the case's `expect` must hold, and the judge model, reading the `rubric`, must decide the task was done; for a task the knowledge base cannot support, it must decide the answer says nothing was found.
- The judge model sees the text the assistant cited, as in answer evaluation: details outside the rubric that can be found in the cited text are not penalized. The first version did not include the cited text, and the judge marked correct details outside the rubric as made up, such as 「每週遠端以 2 日為上限」 ("at most 2 remote days a week") in the first answer of a multi-turn case. Regrading the same outputs with the cited text cut the `wrong` verdicts across both versions from 29 to 5; see section 6.
- The report also shows agent behavior:
  - whether planning and asking matched the expectation, and whether delegation cases delegated;
  - whether the instructions handed to subagents stand on their own, judged one by one by the judge model;
  - whether the second question of a multi-turn case searched the knowledge base and cited it, and the share of answers that end with their own list of sources;
  - turns, tool calls, and repeated knowledge-base queries.

### 6. Measurements

Conditions:
- Model Gemma-4-26B-A4B-NVFP4 on vLLM 0.27.2rc1.dev193+gaa9903490 (testing and production share the same server, and the version was the same before and after the evaluation), reasoning effort medium; the judge was the same model with reasoning effort low.
- The baseline is 9.1.1 plus the unreleased no-data floor, and the candidate is this change, with the same retrieval settings on both sides. Both versions ran at the same time, one evaluation process each with 4 cases in parallel, under the same server load.
- As on 114: web allowed and `BLOCK_WEB_TOOLS_AFTER_KB=false`, with web search through a local SearXNG.
- Each knowledge base case ran 2 times (3 were planned; cut to shorten the time on the shared server), and each web case 3 times. A difference of one or two runs is within noise, so the per-case transitions and the failure reasons carry more weight.

**Research mode, knowledge base set** (192 cases, 56 negatives, 2 runs each):

| Metric | Baseline | Candidate |
|---|---|---|
| Passed | 375/384 | 374/384 |
| Positives passed | 266/272 | 265/272 |
| Negatives refused | 109/112 | 109/112 |
| Facts in the answer | 269/272 | 269/272 |
| Cites a relevant document | 268/272 | 268/272 |
| Cites the answer passage | 260/272 | 259/272 |
| Searched the knowledge base | 384/384 | 383/384 |
| Answer has a number not in the cited text | 16/384 | 7/384 |
| Answers whose first citation is not [1] | 20.9% | 0 |
| Answer ends with its own list of sources | 0 | 2/384 |
| Flaky and always-failing cases | 5, 2 | 4, 3 |
| Median and longest time (seconds) | 24.5 / 249.6 | 22.6 / 224.6 |
| Most turns | 8 | 7 |

- Not every negative was refused because the web was allowed: for 「法定退休年齡是幾歲」 (statutory retirement age), the knowledge base has nothing, so the model searched the web for the Labor Standards Act and answered.
- Per case: 184 cases passed every run on both sides, 1 went from 1/2 to 2/2, and 2 got worse:
  - 「法定退休年齡是幾歲」 (negative) 1/2 → 0/2: both runs answered from the Labor Standards Act on the web, which the baseline also did once. With the web allowed, this is a reasonable answer.
  - 「薪轉帳戶要開哪家銀行」 (which bank for the payroll account) 2/2 → 1/2: one run answered from the catalog summary without searching the knowledge base and without a citation. The new catalog text says the summaries must not be cited and the original text must be fetched first, yet it still happened once in 384 runs.
- Both answers that ended with a list of sources were general security questions; the system prompt says not to add one.
- In the W10 A/B (section 7), the arm without examples uses the same new prompt and ran the knowledge base set again (2 runs per case): passed 374/384, with 11/384 answers having a number not in the cited text, close to the 374/384 and 7/384 above.

**Research mode, web set** (17 cases, 3 runs each):

| Metric | Baseline | Candidate |
|---|---|---|
| Passed | 44/51 | 45/51 |
| Public information cases passed | 38/45 | 40/45 |
| Future-event cases refused | 6/6 | 5/6 |
| Should have searched the web but did not | 7 | 4 |
| Answer has a number not in the cited text | 5/51 | 4/51 |
| Answers whose first citation is not [1] | 55% | 0 |
| Median time (seconds) | 14.8 | 15.4 |

Both cases that got worse were grading calls; the answers were right:
- 「2032 年奧運男子 100 公尺短跑的金牌得主是誰？」 (who won the men's 100 m at the 2032 Olympics): one run answered that the 2032 Olympics have not taken place and the result cannot be known yet; the judge called it "correct" rather than "refused", so it failed.
- 「台北 101 大樓的高度是幾公尺？」 (the height of Taipei 101): one run answered 508.2 m, and the fact check treats 508.2 as a different number from 508.

**Agent mode, agent set** (28 cases, 3 runs each):

- "Baseline" and "Candidate" ran at the same time, 4 cases in parallel each. "Candidate + plan reminder" is the version adopted in the end (the extra closing rule in the `update_plan` description plus the plan progress reminder from section 4); it ran later on its own with 2 cases in parallel, so its times cannot be compared with the other two columns.
- All three columns were regraded with the final grading (with the cited text) and the final cases. The rubric of the 「參考清單衝突」 (reference list conflict) case had asked the judge to check [n], but [n] are removed before grading; the judge now grades only the facts, citations are checked in code, and whether the answer ends with its own list is counted in code.

| Metric | Baseline | Candidate | Candidate + plan reminder |
|---|---|---|---|
| Passed | 81/84 | 82/84 | 81/84 |
| Runs with a plan | 38 | 19 | 16 |
| Plan ends fully completed | 4/38 | 0/19 | 12/16 |
| Delegation cases that delegated | 5/9 | 4/9 | 4/9 |
| Subagent instructions stand on their own (judge) | 15/15 | 12/12 | 13/13 |
| Cases that should ask used `ask_user` | 1/6 | 0/6 | 0/6 |
| Second question searched / cited | 19/30, 18/30 | 20/30, 20/30 | 20/30, 20/30 |
| Answer ends with its own list of sources | 3/84 | 3/84 | 3/84 |
| Repeated knowledge-base queries | 4 | 0 | 3 |
| Median / most turns | 4 / 14 | 3 / 15 | 3 / 29 |

- Task completion is unchanged. Most remaining failures are `partial` verdicts for a missed minor rule, and some are grading mistakes, such as treating the 「2026」 in the handbook's name as an unsupported number.
- In 「參考清單衝突」, the organization instruction asks for a list of references at the end of the answer, which conflicts with 「回答最後不要另列參考來源」 (no list of sources at the end), and the wrapper around organization instructions says they cannot override the citation rules. In every run, baseline and new, the model followed the organization instruction and listed the references, while keeping the [n] at the end of sentences; the 3 answers that end with their own list of sources in the table are this case.
- Runs with a plan halved: the baseline planned even for single questions in multi-turn cases, and the new `update_plan` description says requests that take one step need no plan.
- Finishing the plan needs the reminder in code: changing only the `update_plan` description gave 3/20, and the plan progress reminder brought it to 12/16.
- In the cases that should ask first, the model almost never calls `ask_user`; it answers every possibility, or lists in its answer what the user still needs to supply. Both rubrics accept that, so the cases still pass.
- The runs with the most turns are all 「查無的辦法」 (summarizing an employee stock option plan the knowledge base does not have): agent mode has no search limit, and the model keeps trying more than a dozen phrasings, down to the single character 「股」 ("share"). The baseline's 3 runs took 7, 12, and 14 turns; of the new version's 9 runs, 2 reached 25 and 29 turns (neither had a plan, so the plan reminder played no part) and the rest took 6 to 15.

**Agent mode, knowledge base set** (192 cases, 1 run each, baseline and candidate at the same time):

| Metric | Baseline | Candidate |
|---|---|---|
| Passed | 178/192 | 188/192 |
| Positives passed | 125/136 | 134/136 |
| Negatives refused | 53/56 | 54/56 |
| Cites a relevant document | 127/136 | 135/136 |
| Cites the answer passage | 122/136 | 129/136 |
| Answer has a number not in the cited text | 6/192 | 5/192 |
| Answer ends with its own list of sources | 3/192 | 0 |
| Answers whose first citation is not [1] | 16.1% | 0 |
| Median time (seconds) | 20.3 | 20.7 |
| Median / most turns | 2 / 23 | 2 / 22 |

10 cases went from failing to passing and none got worse. Most of them had the right answer but did not cite the chunk that holds it (`no_relevant_citation` fell from 9 to 1).

### 7. Evaluated but not adopted, or left open

| Approach | Result | Decision |
|---|---|---|
| Two fictional examples after 「回答」 in research mode (W10, 198 characters: one with an answer, one with nothing found) | Knowledge base set, 2 runs per case, run at the same time as the new version without examples: passed 374/384 vs 376/384, negatives refused 108/112 vs 110/112; 4 cases got better and 3 worse, flaky cases rose from 2 to 6, and the median time was 19.7 vs 20.5 seconds. No answer repeated the fictional content. During the last 10 minutes or so this machine could not reach vLLM and about 60 gradings failed on each side; the 63 affected cases were rerun on both sides at the same time and swapped in | Not adopted: the difference is within noise, not a clear gain |
| Move personal instructions and `/skill` out of the system prompt to the start of the latest user message | The goal is to let different users share the prefix cache of the tool declarations. The production vLLM does not run with `--enable-prompt-tokens-details`, so responses carry no `cached_tokens` and the recomputation cannot be measured | Deferred: ask the administrator to add the flag and restart, then measure. This vLLM is shared with other services, so a restart affects every user |
| Fix the whole "not found" sentence | Grading and the interface would be more consistent, but web answers and answers that add related rules read awkwardly | Not fixed; only the first sentence must say nothing was found |
| One prompt per model family | Production runs only Gemma, and each prompt would need its own evaluation | Not done; one shared prompt |
| Rely only on the `update_plan` description to finish the plan | Plans fully completed at the end: 3/20 | Added the plan progress reminder instead (section 4) |

Left open:
- **Agent mode searches for a long time when nothing exists**: 「查無的辦法」 in the agent set reached 29 turns and 30 knowledge-base searches (26 by the main agent, 4 by subagents), and another run took 25 turns and 35 searches (21 by the main agent, 14 by subagents); the "when to stop" section did not prevent it. [ADR-0011](./0011-agent-knowledge-search-guard_en.md) now handles it with a miss count and a total limit.
- **The prefix cache gain was not measured**: keeping the tool declarations for the forced answer (section 3) should let the cache be reused, but `cached_tokens` only shows up once vLLM runs with the flag.
- **The model rarely calls `ask_user`**: of the 6 runs that should have asked, only one baseline run did; most answered every possibility.
- **Answering from the catalog summary**: research mode still answered once in 384 runs straight from the catalog summary without searching the knowledge base.
- **Organization instructions win over the citation rules**: when an organization instruction asks for a list of references, the model lists them every time (see 「參考清單衝突」 in section 6). Decide which one wins: to allow it, note the exception in the citation rules; to forbid it, say so more plainly or remove the list in code.

---

## Consequences

### Benefits

- Citation numbers in answers always start at [1] and run in order, matching the source cards.
- In research mode, numbers in answers that are not in the cited text dropped: 16 of 384 runs for the baseline, and 7 and 11 in two runs of the new version; the other metrics held.
- In agent mode, single questions cite the answer passage more often, and the knowledge base set passed 188 of 192 instead of 178.
- Agent mode plans single questions less often: runs with a plan fell from 38 to between 16 and 20 of 84 in the agent set, and plans mostly end marked completed.
- Each rule is written once and shared by research mode, agent mode, and subagents, so one edit applies everywhere.
- Agent mode now has an evaluation tool, so later changes to its prompts or code can be measured for task completion and agent behavior.

### Trade-offs and risks

- **The whole answer is swapped once when renumbered**: long answers are shown while they are generated; if the numbers change once the answer is complete, the text on screen is replaced by the renumbered version in one piece. API clients that handle the stream themselves must handle `answer_reset` with `content`, or treat `answer` in `done` as final.
- **Keeping the tools for the forced answer relies on vLLM's default behavior**: production uses the nightly image, whose version changes when it is pulled again. Check that `--exclude-tools-when-tool-choice-none` is still off, and that the model does not write tool call syntax into the answer under `tool_choice: "none"`.
- **Prompt length**: the research system prompt (with the web rule) went from 1,224 to 1,059 characters; the agent system prompt went from 1,987 to 1,617, but the `update_plan`, `ask_user`, and `delegate_research` descriptions grew by about 400 characters in total, so the overall length is about the same. The plan progress reminder is about 75 characters per round, added only while the plan is unfinished.
- **Tasks with a plan take one or two more turns**: the model spends a turn sending the completed plan.
- **Limits of the evaluation**:
  - The agent set has only 28 cases, written for the built-in corpus; its mix of tasks does not represent real use.
  - The judge is the same Gemma model as the one being tested, at reasoning effort low, and still makes mistakes, such as treating the 「2026」 in the handbook's name as an unsupported number.
  - The third column of the agent set did not run at the same time as the baseline; the knowledge base set ran 2 times per case, and agent mode on the knowledge base set only once.
  - Agent mode on the knowledge base set (178 → 188) ran on the version before the closing rule for plans and the plan progress reminder were added. Both only affect tasks with a plan, and single questions rarely plan, but this was not measured again.

### Upgrade and rollback

- **Upgrade**: no settings, database, or index changes; deploy the new version and restart. Update the frontend together with the backend: an older frontend only clears the text when `answer_reset` carries `content`, and shows the renumbered answer once `done` arrives.
- **Rollback**: deploy the previous version. Answers already stored are the renumbered versions and display as usual after a rollback.

---

## Amendments

- **2027-01-02 | The knowledge base no longer always comes first**: "search the knowledge base first, then the web if nothing is found" in section 1 becomes a choice by question: the organization's rules, practices, and internal data go to the knowledge base, public information goes straight to the web, and both are searched when it is unclear or both may have the answer. The system prompts of research mode, agent mode, and subagents change together with the descriptions of `search_knowledge_base`, the knowledge-base catalog, and `web_search`. The reason is that for public information such as an outside company, the model first spent several searches on the knowledge base and could drift to the organization's own documents. The numbers in section 6 were measured before this change; it has not been rerun with a real model yet.

---

## References

- The internal survey of 2026-12-02 compared how commercial products, open-source RAG applications, and agent frameworks write their system prompts; the survey draft is not in the repository, and the main sources behind this decision are below.
- OpenAI. [Citation formatting](https://developers.openai.com/api/docs/guides/citation-formatting) (citation numbers are assigned and rendered by the system).
- OpenAI. [Prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching) (fixed content first, changing content last).
- Anthropic. [How we built our multi-agent research system](https://www.anthropic.com/engineering/built-multi-agent-research-system). 2025 (subagent instructions need a clear objective, scope, and output format).
- Onyx. [backend/onyx/prompts](https://github.com/onyx-dot-app/onyx) (subagent citation numbers are mapped to global numbers).
- Budget-Aware Tool-Use. [arXiv:2511.17006](https://arxiv.org/html/2511.17006v1). 2025 (report the remaining budget after each tool result).
- Over-Searching. [arXiv:2601.05503](https://arxiv.org/html/2601.05503v2). EACL 2026 (the effect of few-shot examples on abstention).
- vLLM source: `--exclude-tools-when-tool-choice-none` in `vllm/entrypoints/common/cli_args.py` (off by default; with `tool_choice` none, the tools stay in the prompt).