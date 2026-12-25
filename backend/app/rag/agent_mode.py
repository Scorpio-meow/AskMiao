import asyncio
from typing import Any, AsyncGenerator, Dict, List, Optional, Tuple
from app import prompts
from app.core.limits import (
    MAX_PLAN_STEP_CHARS,
    MAX_PLAN_STEPS,
    MAX_QUESTION_CHARS,
    MAX_QUESTION_OPTION_CHARS,
    MAX_QUESTION_OPTIONS,
    MAX_STEP_NOTE_CHARS,
    MAX_SUBAGENT_TASK_CHARS,
    MAX_SUBAGENT_TASKS,
    MAX_SUBAGENT_TITLE_CHARS,
    MAX_SUBAGENT_TURNS,
)
from app.core.tool_names import ASK_USER_TOOL_NAME, DELEGATE_TOOL_NAME, UPDATE_PLAN_TOOL_NAME
from app.rag.research_session import strip_citations, strip_tool_result_blocks
THINK_OPEN = "<think>"
THINK_CLOSE = "</think>"
SUBAGENT_TOOL_NAMES = (
    "search_knowledge_base",
    "filter_and_count_records",
    "web_search",
    "web_fetch",
    "list_conversation_files",
    "read_conversation_file",
)
DELEGATE_TOOL = {
    "type": "function",
    "function": {
        "name": DELEGATE_TOOL_NAME,
        "description": prompts.DELEGATE_RESEARCH.format(max_tasks=MAX_SUBAGENT_TASKS, max_turns=MAX_SUBAGENT_TURNS),
        "parameters": {
            "type": "object",
            "properties": {
                "tasks": {
                    "type": "array",
                    "description": prompts.SUBAGENT_TASKS.format(max_tasks=MAX_SUBAGENT_TASKS),
                    "maxItems": MAX_SUBAGENT_TASKS,
                    "items": {
                        "type": "object",
                        "properties": {
                            "title": {"type": "string", "description": prompts.SUBAGENT_TASK_TITLE.format(max_chars=MAX_SUBAGENT_TITLE_CHARS)},
                            "instructions": {"type": "string", "description": prompts.SUBAGENT_TASK_INSTRUCTIONS.format(max_chars=MAX_SUBAGENT_TASK_CHARS)},
                        },
                        "required": ["title", "instructions"],
                    },
                },
            },
            "required": ["tasks"],
        },
    },
}
def _tasks_error(reason: str) -> str:
    return prompts.SUBAGENT_TASKS_INVALID.format(
        reason=reason, max_tasks=MAX_SUBAGENT_TASKS, max_title=MAX_SUBAGENT_TITLE_CHARS, max_chars=MAX_SUBAGENT_TASK_CHARS
    )
def parse_tasks(arguments: Dict[str, Any]) -> Tuple[Optional[List[Dict[str, str]]], Optional[str]]:
    tasks = arguments.get("tasks")
    if not isinstance(tasks, list) or not 1 <= len(tasks) <= MAX_SUBAGENT_TASKS:
        return None, _tasks_error("子任務數量不符")
    parsed = []
    for task in tasks:
        title = task.get("title") if isinstance(task, dict) else None
        instructions = task.get("instructions") if isinstance(task, dict) else None
        if not isinstance(title, str) or not title.strip() or len(title.strip()) > MAX_SUBAGENT_TITLE_CHARS:
            return None, _tasks_error("標題空白或過長")
        if not isinstance(instructions, str) or not instructions.strip() or len(instructions.strip()) > MAX_SUBAGENT_TASK_CHARS:
            return None, _tasks_error("說明空白或過長")
        parsed.append({"title": title.strip(), "instructions": instructions.strip()})
    return parsed, None
ASK_USER_TOOL = {
    "type": "function",
    "function": {
        "name": ASK_USER_TOOL_NAME,
        "description": prompts.ASK_USER,
        "parameters": {
            "type": "object",
            "properties": {
                "question": {"type": "string", "description": prompts.QUESTION_TEXT.format(max_chars=MAX_QUESTION_CHARS)},
                "options": {
                    "type": "array",
                    "maxItems": MAX_QUESTION_OPTIONS,
                    "items": {"type": "string"},
                    "description": prompts.QUESTION_OPTIONS.format(max_options=MAX_QUESTION_OPTIONS, max_chars=MAX_QUESTION_OPTION_CHARS),
                },
            },
            "required": ["question"],
        },
    },
}
def _question_error(reason: str) -> str:
    return prompts.QUESTION_INVALID.format(
        reason=reason, max_chars=MAX_QUESTION_CHARS, max_options=MAX_QUESTION_OPTIONS, max_option_chars=MAX_QUESTION_OPTION_CHARS
    )
def parse_question(arguments: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    question = arguments.get("question")
    if not isinstance(question, str) or not question.strip() or len(question.strip()) > MAX_QUESTION_CHARS:
        return None, _question_error("問題空白或過長")
    options = arguments.get("options") or []
    if not isinstance(options, list) or len(options) > MAX_QUESTION_OPTIONS:
        return None, _question_error("選項數量不符")
    cleaned = []
    for option in options:
        if not isinstance(option, str) or not option.strip() or len(option.strip()) > MAX_QUESTION_OPTION_CHARS:
            return None, _question_error("選項空白或過長")
        cleaned.append(option.strip())
    return {"question": question.strip(), "options": list(dict.fromkeys(cleaned))}, None
def without_thinking(content: str) -> str:
    kept = []
    position = 0
    while (opened := content.find(THINK_OPEN, position)) >= 0:
        kept.append(content[position:opened])
        closed = content.find(THINK_CLOSE, opened)
        if closed < 0:
            return "".join(kept)
        position = closed + len(THINK_CLOSE)
    return "".join(kept) + content[position:]
def turn_note(content: Optional[str]) -> Optional[str]:
    note = strip_citations(strip_tool_result_blocks(without_thinking(content or ""))).strip()
    if not note:
        return None
    return note if len(note) <= MAX_STEP_NOTE_CHARS else note[:MAX_STEP_NOTE_CHARS - 1] + "…"
PLAN_STATUSES = ("pending", "in_progress", "completed")
UPDATE_PLAN_TOOL = {
    "type": "function",
    "function": {
        "name": UPDATE_PLAN_TOOL_NAME,
        "description": prompts.UPDATE_PLAN,
        "parameters": {
            "type": "object",
            "properties": {
                "items": {
                    "type": "array",
                    "description": prompts.PLAN_ITEMS.format(max_steps=MAX_PLAN_STEPS),
                    "maxItems": MAX_PLAN_STEPS,
                    "items": {
                        "type": "object",
                        "properties": {
                            "step": {"type": "string", "description": prompts.PLAN_STEP.format(max_chars=MAX_PLAN_STEP_CHARS)},
                            "status": {"type": "string", "enum": list(PLAN_STATUSES), "description": prompts.PLAN_STATUS},
                        },
                        "required": ["step", "status"],
                    },
                },
            },
            "required": ["items"],
        },
    },
}
def parse_plan(arguments: Dict[str, Any]) -> Tuple[Optional[List[Dict[str, str]]], Optional[str]]:
    items = arguments.get("items")
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_PLAN_STEPS:
        return None, prompts.PLAN_INVALID.format(reason="步驟數量不符", max_steps=MAX_PLAN_STEPS, max_chars=MAX_PLAN_STEP_CHARS)
    plan = []
    for item in items:
        step = item.get("step") if isinstance(item, dict) else None
        status = item.get("status") if isinstance(item, dict) else None
        if not isinstance(step, str) or not step.strip() or len(step.strip()) > MAX_PLAN_STEP_CHARS:
            return None, prompts.PLAN_INVALID.format(reason="步驟內容空白或過長", max_steps=MAX_PLAN_STEPS, max_chars=MAX_PLAN_STEP_CHARS)
        if status not in PLAN_STATUSES:
            return None, prompts.PLAN_INVALID.format(reason="狀態不是 pending、in_progress 或 completed", max_steps=MAX_PLAN_STEPS, max_chars=MAX_PLAN_STEP_CHARS)
        plan.append({"step": step.strip(), "status": status})
    return plan, None
KEPT_TOOL_RESULTS = ("activate_skill", ASK_USER_TOOL_NAME, DELEGATE_TOOL_NAME)
def clear_old_tool_results(messages: List[Dict[str, Any]], budget: int) -> None:
    results = [m for m in messages if m.get("role") == "tool"]
    total = sum(len(m.get("content") or "") for m in results)
    for message in results[:-1]:
        if total <= budget:
            return
        if message.get("name") in KEPT_TOOL_RESULTS:
            continue
        size = len(message.get("content") or "")
        if size > len(prompts.TOOL_RESULT_CLEARED):
            total -= size - len(prompts.TOOL_RESULT_CLEARED)
            message["content"] = prompts.TOOL_RESULT_CLEARED
async def relay(task: "asyncio.Future[Any]", queue: "asyncio.Queue[Any]") -> AsyncGenerator[Any, None]:
    getter: Optional["asyncio.Future[Any]"] = None
    try:
        while True:
            getter = asyncio.ensure_future(queue.get())
            done, _ = await asyncio.wait({getter, task}, return_when=asyncio.FIRST_COMPLETED)
            if getter in done:
                yield getter.result()
                continue
            getter.cancel()
            while not queue.empty():
                yield queue.get_nowait()
            return
    finally:
        if getter is not None:
            getter.cancel()
        if not task.done():
            task.cancel()