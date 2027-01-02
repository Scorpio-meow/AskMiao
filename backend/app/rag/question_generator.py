import asyncio
import json
import random
import re
from collections import Counter, defaultdict
from itertools import zip_longest
from typing import Any, Awaitable, Callable, Dict, Iterable, List, Sequence, Tuple
from langchain_core.documents import Document
from app import prompts
from app.core.untrusted_text import untrusted_text
from app.rag.answer_evaluator import JSON_OBJECT_PATTERN
MIN_CHUNK_CHARS = 60
MIN_PASSAGE_CHARS, MAX_PASSAGE_CHARS = 8, 40
MAX_QUERY_CHARS = 120
MAX_PASSAGE_SOURCES = 3
FAILED_CALL_PAUSE_SECONDS = 5
MAX_FAILED_CALLS_IN_A_ROW = 10
DROPPED_NO_QUESTION = "片段沒有值得問的內容"
DROPPED_BAD_REPLY = "模型沒有照格式回答"
DROPPED_PASSAGE = "引用的原文不在片段中，或長度不合"
DROPPED_COMMON = "引用的原文出現在太多文件"
DROPPED_COPIED = "問題照抄原文"
DROPPED_DUPLICATE = "問題或引用的原文重複"
DROPPED_UNCLEAR = "只看問題不知道在問什麼"
DROPPED_UNANSWERED = "原文沒有回答問題"
AskModel = Callable[[List[Dict[str, str]]], Awaitable[str]]
class Dropped(Exception):
    pass
def chunks_across_sources(chunks: Iterable[Document], seed: int) -> List[Document]:
    by_source: Dict[str, List[Document]] = defaultdict(list)
    for chunk in chunks:
        if chunk.metadata.get("source") and len(chunk.page_content.strip()) >= MIN_CHUNK_CHARS:
            by_source[chunk.metadata["source"]].append(chunk)
    shuffled = random.Random(seed)
    groups = [by_source[source] for source in sorted(by_source)]
    for group in groups:
        shuffled.shuffle(group)
    shuffled.shuffle(groups)
    return [chunk for row in zip_longest(*groups) for chunk in row if chunk is not None]
def _reply_json(text: str) -> Dict[str, Any]:
    match = JSON_OBJECT_PATTERN.search(text or "")
    try:
        data = json.loads(match.group(0)) if match else None
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise Dropped(DROPPED_BAD_REPLY)
    return data
def _compact(text: str) -> str:
    return re.sub(r"\W+", "", text)
async def question_for(chunk: Document, chunks: Sequence[Document], ask: AskModel) -> Dict[str, Any]:
    content, filename = chunk.page_content, chunk.metadata["source"]
    written = _reply_json(await ask([
        {"role": "system", "content": prompts.GOLDEN_QUESTION_SYSTEM.format(min_chars=MIN_PASSAGE_CHARS, max_chars=MAX_PASSAGE_CHARS)},
        {"role": "user", "content": prompts.GOLDEN_QUESTION_CHUNK.format(filename=untrusted_text(filename), content=untrusted_text(content))},
    ]))
    query, passage = written.get("query"), written.get("passage")
    if not query:
        raise Dropped(DROPPED_NO_QUESTION)
    if not isinstance(query, str) or not isinstance(passage, str) or len(query) > MAX_QUERY_CHARS or "\n" in query.strip():
        raise Dropped(DROPPED_BAD_REPLY)
    query, passage = query.strip(), passage.strip()
    if not MIN_PASSAGE_CHARS <= len(passage) <= MAX_PASSAGE_CHARS or "\n" in passage or passage not in content:
        raise Dropped(DROPPED_PASSAGE)
    if _compact(passage) in _compact(query) or _compact(query) in _compact(content):
        raise Dropped(DROPPED_COPIED)
    sources = sorted({other.metadata["source"] for other in chunks if other.metadata.get("source") and passage in other.page_content})
    if len(sources) > MAX_PASSAGE_SOURCES:
        raise Dropped(DROPPED_COMMON)
    checked = _reply_json(await ask([
        {"role": "system", "content": prompts.GOLDEN_CHECK_SYSTEM},
        {"role": "user", "content": prompts.GOLDEN_CHECK_CASE.format(query=untrusted_text(query), passage=untrusted_text(passage))},
    ]))
    if checked.get("clear") is not True:
        raise Dropped(DROPPED_UNCLEAR)
    if checked.get("answered") is not True:
        raise Dropped(DROPPED_UNANSWERED)
    return {"query": query, "relevant_sources": sources, "relevant_passages": [passage]}
async def generate_questions(
    chunks: Sequence[Document], count: int, concurrency: int, seed: int, ask: AskModel
) -> Tuple[List[Dict[str, Any]], Counter]:
    waiting = iter(enumerate(chunks_across_sources(chunks, seed)))
    written: Dict[int, Dict[str, Any]] = {}
    seen, used_passages, dropped = set(), set(), Counter()
    failed_in_a_row, most_failures = 0, max(MAX_FAILED_CALLS_IN_A_ROW, 2 * concurrency)
    async def work() -> None:
        nonlocal failed_in_a_row
        while len(written) < count and failed_in_a_row < most_failures:
            position, chunk = next(waiting, (None, None))
            if chunk is None:
                return
            try:
                case = await question_for(chunk, chunks, ask)
                query, passage = _compact(case["query"]), _compact(case["relevant_passages"][0])
                if query in seen or any(passage in other or other in passage for other in used_passages):
                    raise Dropped(DROPPED_DUPLICATE)
            except Dropped as reason:
                failed_in_a_row = 0
                dropped[str(reason)] += 1
                continue
            except Exception as error:
                failed_in_a_row += 1
                dropped[f"模型呼叫失敗（{type(error).__name__}）"] += 1
                await asyncio.sleep(FAILED_CALL_PAUSE_SECONDS)
                continue
            failed_in_a_row = 0
            seen.add(query)
            used_passages.add(passage)
            written[position] = case
    await asyncio.gather(*(work() for _ in range(concurrency)))
    return [written[position] for position in sorted(written)][:count], dropped