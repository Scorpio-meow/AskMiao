import asyncio
import base64
import itertools
import json
import logging
import os
import re
import tempfile
import threading
import time
from datetime import datetime
from typing import Any, AsyncGenerator, Callable, Dict, List, Optional, Tuple, Union
from app.core.limits import (
    AGENT_TOOL_RESULT_BUDGET_CHARS,
    CHAT_ATTACHMENT_EXTRACTION_LIMITS,
    MAX_AGENT_KNOWLEDGE_MISSES,
    MAX_AGENT_KNOWLEDGE_SEARCHES,
    MAX_AGENT_TURNS,
    MAX_EMPTY_CUT_OFF_REPLIES,
    MAX_ATTACHMENT_TEXT_CHARS,
    MAX_RESEARCH_KNOWLEDGE_SEARCHES,
    MAX_RESEARCH_TURNS,
    MAX_RESEARCH_WEB_SEARCHES,
    MAX_STEP_ARGUMENT_CHARS,
    MAX_STEP_ARGUMENTS,
    MAX_STEP_NOTE_CHARS,
    MAX_SUBAGENT_TURNS,
)
from app.models import AGENT_MODE, RESEARCH_MODE
from app.rag.agent_mode import (
    ASK_USER_TOOL,
    ASK_USER_TOOL_NAME,
    DELEGATE_TOOL,
    DELEGATE_TOOL_NAME,
    KEPT_TOOL_RESULTS,
    SUBAGENT_TOOL_NAMES,
    UPDATE_PLAN_TOOL,
    UPDATE_PLAN_TOOL_NAME,
    clear_old_tool_results,
    parse_plan,
    parse_question,
    parse_tasks,
    relay,
    turn_note,
)
from app import prompts
from app.core.llm_client import (
    ANTHROPIC_PROGRESS_KEY,
    LlmEndpoint,
    chat_completion,
    clears_tool_results_on_server,
    hit_output_limit,
    stream_completion,
)
from app.core.tool_names import IMAGE_ZOOM_TOOL_NAME, MCP_CALL_TOOL_NAME, MCP_TOOL_PREFIX
from app.rag.file_tools import FILE_TOOL_NAMES
from app.rag.image_zoom import IMAGE_ZOOM_TOOL, ImageZoom
from app.services.file_builders import ExtractionBusy, extraction_slots, ocr_slots
from app.rag.tools import KNOWLEDGE_TOOL_NAMES, WEB_TOOL_NAMES, ResearchToolRegistry
from app.services.agent_skills import SKILL_NAME_PATTERN
from app.services.external_tool_definitions import split_option_values, with_original_options
from app.rag.research_session import ResearchSession, ToolResultFilter, strip_citations, strip_tool_result_blocks
from app.rag.tool_approval import approval_broker
from app.core.untrusted_text import untrusted_text
from app.core.error_response import log_and_get_error_id
from app.core.security_logging import log_fields, log_security_event, truncate_log_value
logger = logging.getLogger(__name__)
SUBAGENT_RESULTS = "subagent_results"
OUTPUT_PREVIEW_CHARS = 300
class ModelCallFailed(Exception):
    def __init__(self, error_id: str, steps_ran: bool):
        detail = prompts.MODEL_CALL_FAILED_AFTER_TOOLS if steps_ran else prompts.MODEL_CALL_FAILED_NO_ANSWER
        super().__init__(detail.format(error_id=error_id))
        self.error_id = error_id
        self.steps_ran = steps_ran
def cut_off_tool_call(calls: List[Dict[str, Any]], stats: Dict[str, Any], endpoint: LlmEndpoint) -> Optional[Dict[str, Any]]:
    if not hit_output_limit(stats) or endpoint.provider == "ollama":
        return None
    function = calls[-1].get("function", {})
    if isinstance(function.get("arguments"), str):
        try:
            json.loads(function["arguments"])
        except ValueError:
            function["arguments"] = "{}"
    return calls[-1]
def parse_arguments(raw_args: Any) -> Dict[str, Any]:
    if isinstance(raw_args, str):
        try:
            args = json.loads(raw_args)
        except Exception:
            args = {"query": raw_args}
    else:
        args = raw_args or {}
    return args if isinstance(args, dict) else {}
def called_tool(name: str, arguments: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    target = arguments.get("name") if name == MCP_CALL_TOOL_NAME else None
    if isinstance(target, str) and target.startswith(MCP_TOOL_PREFIX):
        return target, parse_arguments(arguments.get("arguments"))
    return name, arguments
def shown_arguments(arguments: Dict[str, Any]) -> Dict[str, Any]:
    if len(json.dumps(arguments, ensure_ascii=False)) <= MAX_STEP_ARGUMENT_CHARS:
        return arguments
    kept = list(arguments.items())[:MAX_STEP_ARGUMENTS]
    room = MAX_STEP_ARGUMENT_CHARS // len(kept)
    shown = {}
    for name, value in kept:
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        shown[name[:room]] = value if len(text) <= room else text[:room] + "…"
    return shown
def preview_output(output: Any) -> str:
    text = json.dumps(output, ensure_ascii=False)
    return text if len(text) <= OUTPUT_PREVIEW_CHARS else text[:OUTPUT_PREVIEW_CHARS] + "..."
EXPLICIT_SKILL_PATTERN = re.compile(rf"^/({SKILL_NAME_PATTERN.pattern})(?:\s+|$)")
MODEL_IMAGE_TYPES = ("image/png", "image/jpeg", "image/gif", "image/webp")
TEXT_IMAGE_TYPES = ("image/svg+xml",)
def _attachment_ocr() -> Optional[Callable[[bytes], str]]:
    from app.models.database import SessionLocal
    from app.services.system_models import page_ocr, system_model_target
    with SessionLocal() as db:
        return page_ocr(system_model_target(db, "pdf_ocr"))
def _until_stopped(ocr: Callable[[bytes], str], stopped: threading.Event) -> Callable[[bytes], str]:
    def recognize(png: bytes) -> str:
        if stopped.is_set():
            raise RuntimeError("回答已停止，其餘頁面不再辨識")
        return ocr(png)
    return recognize
def _attachment_text(fname: str, read: Callable[[], Any]) -> Any:
    from app.services.document_processor import DocumentLimitExceeded, DocumentRejected
    try:
        return read()
    except DocumentLimitExceeded as e:
        logger.warning(f"附件 {fname} 超過解析上限: {e}")
        return prompts.ATTACHMENT_OVER_LIMIT.format(reason=e.reason)
    except DocumentRejected as e:
        logger.warning(f"附件 {fname} 無法讀取: {e}")
        return prompts.ATTACHMENT_REJECTED.format(reason=e.reason)
def _extract_attachment_text(
    fname: str, ftype: str, data_url: str, ocr: Optional[Callable[[bytes], str]]
) -> Union[str, Callable[[], str], None]:
    from app.services.document_processor import DocumentProcessor
    _, b64_data = data_url.split(",", 1)
    file_bytes = base64.b64decode(b64_data)
    suffix = os.path.splitext(fname)[1] or ".txt"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(file_bytes)
        tmp_path = tmp.name
    try:
        text = _attachment_text(
            fname, lambda: DocumentProcessor.extract_text_from_file(tmp_path, ftype, CHAT_ATTACHMENT_EXTRACTION_LIMITS, ocr)
        )
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
    return (lambda: _attachment_text(fname, text)) if callable(text) else text
def attachment_context(filename: str, text: str, file_id: Optional[int]) -> str:
    filename, text = untrusted_text(" ".join(filename.split())), untrusted_text(text)
    if file_id is None:
        return prompts.ATTACHMENT.format(filename=filename, text=text)
    return prompts.ATTACHMENT_FILE.format(file_id=file_id, filename=filename, text=text)
def local_now() -> datetime:
    return datetime.now().astimezone()
def with_current_time(query: str, now: datetime) -> str:
    offset = now.strftime("%z")
    return prompts.CURRENT_TIME.format(
        date=now.strftime("%Y-%m-%d"),
        weekday=prompts.WEEKDAYS[now.weekday()],
        time=now.strftime("%H:%M"),
        offset=f"{offset[:3]}:{offset[3:]}",
        query=query,
    )
def query_with_attachments(query: str, doc_contexts: List[str]) -> str:
    if not doc_contexts:
        return query
    return "\n\n".join([*doc_contexts, prompts.ATTACHMENT_QUESTION.format(query=query)])
def tool_result_clearing(messages: List[Dict[str, Any]], endpoint: LlmEndpoint, model_name: str) -> Dict[str, Any]:
    if clears_tool_results_on_server(endpoint, model_name):
        return {"kept_tool_results": KEPT_TOOL_RESULTS}
    clear_old_tool_results(messages, AGENT_TOOL_RESULT_BUDGET_CHARS)
    return {}
def reply_note(reply: Dict[str, Any]) -> Optional[str]:
    return turn_note(reply.get("content")) or turn_note(reply.get(ANTHROPIC_PROGRESS_KEY))
def tool_budget(turns_left: int, searches: Dict[str, int]) -> str:
    items = [prompts.TOOL_BUDGET_TURNS.format(count=turns_left)]
    if "knowledge" in searches:
        items.append(prompts.TOOL_BUDGET_KNOWLEDGE.format(count=searches["knowledge"]))
    if "web" in searches:
        items.append(prompts.TOOL_BUDGET_WEB.format(count=searches["web"]))
    return prompts.TOOL_BUDGET.format(items=prompts.TOOL_BUDGET_SEPARATOR.join(items))
class DraftAnswer:
    def __init__(self, hold_chars: int):
        self._filter = ToolResultFilter()
        self._held = ""
        self._hold_chars = hold_chars
        self.shown = False
    def feed(self, chunk: str) -> str:
        text = self._filter.feed(chunk)
        if self.shown:
            return text
        self._held += text
        if len(self._held) <= self._hold_chars:
            return ""
        self.shown = True
        held, self._held = self._held, ""
        return held
    def flush(self) -> str:
        return self._filter.flush() if self.shown else ""
class ResearchAgent:
    def __init__(self, tool_registry: ResearchToolRegistry):
        self.tools = tool_registry
    async def _approval_waived_by(self, session: ResearchSession, name: str, arguments: Dict[str, Any], user_id: Optional[int]) -> Optional[str]:
        if session.is_remembered(name, arguments):
            return "remembered"
        for skill in session.granting_skills(name, arguments):
            current = await self.tools.activate_skill(skill, user_id)
            if name in (current.get("allowed_tools") or []):
                return f"skill:{skill}"
            session.skill_grants.pop(skill)
        return None
    async def _delegate(
        self,
        tasks: List[Dict[str, str]],
        tools_def: List[Dict[str, Any]],
        session: ResearchSession,
        next_step: Callable[[], int],
        **call: Any,
    ) -> AsyncGenerator[Dict[str, Any], None]:
        events: asyncio.Queue = asyncio.Queue()
        tools = [tool for tool in tools_def if tool["function"]["name"] in SUBAGENT_TOOL_NAMES]
        branches = [session.branch() for _ in tasks]
        async def run(index: int, task: Dict[str, str], branch: ResearchSession) -> str:
            label = f"子任務 {index}：{task['title']}"
            try:
                return await self._subagent(task, label, tools, branch, next_step, events, **call)
            except Exception as e:
                return prompts.SUBAGENT_FAILED.format(error_id=log_and_get_error_id(logger, f"{label} 執行失敗", e))
        runner = asyncio.ensure_future(asyncio.gather(*(
            run(index, task, branch) for index, (task, branch) in enumerate(zip(tasks, branches), start=1)
        )))
        relayed = relay(runner, events)
        try:
            async for event in relayed:
                yield event
        finally:
            await relayed.aclose()
        summaries = runner.result()
        for branch in branches:
            session.merge_branch(branch)
        yield {"event": SUBAGENT_RESULTS, "data": [{"task": task["title"], "summary": summary} for task, summary in zip(tasks, summaries)]}
    async def _subagent(
        self,
        task: Dict[str, str],
        label: str,
        tools: List[Dict[str, Any]],
        session: ResearchSession,
        next_step: Callable[[], int],
        events: asyncio.Queue,
        *,
        endpoint: LlmEndpoint,
        model_name: str,
        reasoning_effort: Optional[str],
        approval_user_id: Optional[int],
        conversation_id: Optional[int],
    ) -> str:
        messages: List[Dict[str, Any]] = [
            {"role": "system", "content": prompts.SUBAGENT_SYSTEM_PROMPT.format(max_turns=MAX_SUBAGENT_TURNS)},
            {"role": "user", "content": with_current_time(prompts.SUBAGENT_TASK.format(**task), local_now())},
        ]
        empty_replies = 0
        for turns_used in range(1, MAX_SUBAGENT_TURNS + 1):
            stats: Dict[str, Any] = {}
            reply = await chat_completion(
                messages, endpoint=endpoint, model_name=model_name, tools=tools, reasoning_effort=reasoning_effort, on_stats=stats.update,
                **tool_result_clearing(messages, endpoint, model_name)
            )
            calls = reply.get("tool_calls")
            if not calls:
                content = await asyncio.to_thread(session.drop_unknown_citations, strip_tool_result_blocks(reply.get("content") or ""))
                if not content.strip() and hit_output_limit(stats) and empty_replies < MAX_EMPTY_CUT_OFF_REPLIES:
                    empty_replies += 1
                    messages.append({"role": "user", "content": prompts.REPLY_CUT_OFF})
                    continue
                return content.strip() or prompts.SUBAGENT_EMPTY
            if not session.accepts_reply(reply):
                messages.append({"role": "user", "content": prompts.ANSWER_NOW})
                break
            messages.append(reply)
            cut_off_call = cut_off_tool_call(calls, stats, endpoint)
            note = reply_note(reply)
            for call in calls:
                await asyncio.sleep(0)
                name = call.get("function", {}).get("name", "")
                args = parse_arguments(call.get("function", {}).get("arguments", {}))
                shown_args = shown_arguments(args)
                step = next_step()
                labelled = {"agent": label, **({"note": note} if note else {})}
                note = None
                await events.put({"event": "step_start", "data": {"step": step, "tool": name, "arguments": shown_args, **labelled}})
                started = time.time()
                output = {"error": prompts.TOOL_CALL_CUT_OFF} if call is cut_off_call else session.refuse_tool_call(name, args)
                if output is None and name not in SUBAGENT_TOOL_NAMES:
                    output = {"error": prompts.SUBAGENT_TOOL_UNAVAILABLE}
                if output is None:
                    output = session.cached_web_search(name, args)
                if output is None:
                    try:
                        output = await self.tools.execute_tool(name, args, user_id=approval_user_id, conversation_id=conversation_id)
                    except Exception as e:
                        output = {"error": f"工具執行失敗，請檢查參數格式後再試（錯誤代碼：{log_and_get_error_id(logger, f'{label} 的工具 {name} 執行失敗', e)}）"}
                    session.record_tool_output(name, output)
                await events.put({"event": "step_end", "data": {
                    "step": step,
                    "tool": name,
                    "arguments": shown_args,
                    "output_preview": preview_output(output),
                    "duration_seconds": round(time.time() - started, 2),
                    "status": "error" if "error" in output else "success",
                    **labelled,
                }})
                messages.append({
                    "role": "tool",
                    "tool_call_id": call.get("id") or f"call_{step}",
                    "name": name,
                    "_is_error": "error" in output,
                    "content": session.tool_message_content(name, output),
                })
            if session.must_answer:
                messages.append({"role": "user", "content": prompts.ANSWER_NOW})
                break
            messages[-1]["content"] += "\n" + tool_budget(MAX_SUBAGENT_TURNS - turns_used, session.remaining_searches()) + session.knowledge_notice()
        else:
            messages.append({"role": "user", "content": prompts.SUBAGENT_TURN_LIMIT.format(limit=MAX_SUBAGENT_TURNS)})
        result_filter = ToolResultFilter()
        text = "".join([
            result_filter.feed(chunk)
            async for chunk in stream_completion(
                messages, endpoint=endpoint, model_name=model_name, tools=tools, reasoning_effort=reasoning_effort,
                **tool_result_clearing(messages, endpoint, model_name)
            )
        ]) + result_filter.flush()
        return (await asyncio.to_thread(session.drop_unknown_citations, text)).strip() or prompts.SUBAGENT_EMPTY
    async def stream_research(
        self,
        query: str,
        *,
        endpoint: LlmEndpoint,
        model_name: str,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        reasoning_effort: Optional[str] = "medium",
        attachments: Optional[List[Any]] = None,
        approval_user_id: Optional[int] = None,
        conversation_id: Optional[int] = None,
        mode: str = RESEARCH_MODE,
        instructions: str = "",
        allow_web: bool
    ) -> AsyncGenerator[Dict[str, Any], None]:
        start_time = time.time()
        agent_mode = mode == AGENT_MODE
        explicit_match = EXPLICIT_SKILL_PATTERN.match(query)
        requested_skill = explicit_match.group(1) if explicit_match else None
        tools_def, option_values = split_option_values(
            await asyncio.to_thread(self.tools.get_tool_definitions, approval_user_id, conversation_id, requested_skill)
        )
        skill_names = next(
            (t["function"]["parameters"]["properties"]["name"]["enum"] for t in tools_def if t["function"]["name"] == "activate_skill"),
            [],
        )
        web_rule = ""
        if any(t["function"]["name"] in WEB_TOOL_NAMES for t in tools_def):
            web_rule = prompts.WEB_ALLOWED if allow_web else prompts.WEB_TURNED_OFF
        if not allow_web:
            tools_def = [t for t in tools_def if t["function"]["name"] not in WEB_TOOL_NAMES]
        offers_web = any(t["function"]["name"] in WEB_TOOL_NAMES for t in tools_def)
        if agent_mode:
            tools_def = [*tools_def, UPDATE_PLAN_TOOL, ASK_USER_TOOL, DELEGATE_TOOL]
        base_prompt = prompts.AGENT_SYSTEM_PROMPT if agent_mode else prompts.SYSTEM_PROMPT
        system_prompt = base_prompt.format(web_rule=web_rule) + (prompts.SKILL_RULES if skill_names else "") + instructions
        plan: Optional[List[Dict[str, str]]] = None
        research_trace: List[Dict[str, Any]] = []
        explicit_skill = None
        if explicit_match and requested_skill in skill_names:
            explicit_skill = requested_skill
            query = query[explicit_match.end():].strip() or query
            yield {"event": "step_start", "data": {"step": 1, "tool": "activate_skill", "arguments": {"name": explicit_skill}}}
            skill_start = time.time()
            skill_output = await self.tools.activate_skill(explicit_skill, approval_user_id)
            if "error" not in skill_output:
                system_prompt += prompts.EXPLICIT_SKILL.format(content=skill_output["content"])
            step_info = {
                "step": 1,
                "tool": "activate_skill",
                "arguments": {"name": explicit_skill},
                "output_preview": skill_output.get("error") or f"已載入技能 {explicit_skill}",
                "duration_seconds": round(time.time() - skill_start, 2),
                "status": "error" if "error" in skill_output else "success",
            }
            research_trace.append(step_info)
            yield {"event": "step_end", "data": step_info}
        messages: List[Dict[str, Any]] = [
            {"role": "system", "content": system_prompt}
        ]
        history = conversation_history or []
        for turn_msg in history:
            content = turn_msg["content"]
            messages.append({"role": turn_msg["role"], "content": strip_citations(content) if turn_msg["role"] == "assistant" else content})
        doc_contexts = []
        image_data_urls = []
        attachment_texts: List[Optional[str]] = []
        if attachments:
            attachment_ocr, stopped = _attachment_ocr(), threading.Event()
            if attachment_ocr is not None:
                attachment_ocr = _until_stopped(attachment_ocr, stopped)
            for att in attachments:
                fname = getattr(att, "filename", None) or (att.get("filename") if isinstance(att, dict) else "未知檔案")
                ftype = getattr(att, "file_type", None) or (att.get("file_type") if isinstance(att, dict) else "")
                data_url = getattr(att, "data_url", None) or (att.get("data_url") if isinstance(att, dict) else None)
                content = getattr(att, "content", None) or (att.get("content") if isinstance(att, dict) else None)
                file_id = getattr(att, "file_id", None) if not isinstance(att, dict) else att.get("file_id")
                stored_text = None
                unread_text = prompts.ATTACHMENT_NO_TEXT
                if data_url and not data_url.startswith("data:"):
                    logger.warning(f"略過非 data: URL 的附件 {fname}")
                    data_url = None
                if ftype in MODEL_IMAGE_TYPES:
                    if data_url:
                        image_data_urls.append(data_url)
                elif ftype.startswith("image/") and ftype not in TEXT_IMAGE_TYPES:
                    doc_contexts.append(attachment_context(fname, prompts.ATTACHMENT_UNSUPPORTED_IMAGE.format(file_type=ftype), file_id))
                else:
                    extracted_text = content
                    if not extracted_text and data_url and "," in data_url:
                        try:
                            parsed = await extraction_slots.run(
                                approval_user_id, _extract_attachment_text, fname, ftype, data_url, attachment_ocr
                            )
                            extracted_text = await ocr_slots.run(approval_user_id, parsed) if callable(parsed) else parsed
                        except asyncio.CancelledError:
                            stopped.set()
                            raise
                        except ExtractionBusy as e:
                            unread_text = prompts.ATTACHMENT_REJECTED.format(reason=e)
                        except Exception as e:
                            logger.warning(f"即時解析附件 {fname} 失敗: {e}")
                    if extracted_text and extracted_text.strip():
                        text = extracted_text.strip()
                        stored_text = text[:MAX_ATTACHMENT_TEXT_CHARS]
                        if len(text) > MAX_ATTACHMENT_TEXT_CHARS:
                            text = stored_text + prompts.ATTACHMENT_TRUNCATED
                        doc_contexts.append(attachment_context(fname, text, file_id))
                    elif file_id is not None:
                        doc_contexts.append(attachment_context(fname, unread_text, file_id))
                attachment_texts.append(stored_text)
        if any(attachment_texts):
            yield {"event": "attachments_extracted", "data": {"contents": attachment_texts}}
        effective_query = query_with_attachments(query, doc_contexts)
        timed_query = with_current_time(effective_query, local_now())
        image_zoom = ImageZoom(image_data_urls)
        if image_data_urls:
            tools_def = [*tools_def, IMAGE_ZOOM_TOOL]
            user_content = [{"type": "text", "text": timed_query}]
            for img_url in image_data_urls:
                user_content.append({"type": "image_url", "image_url": {"url": img_url}})
            messages.append({"role": "user", "content": user_content})
        else:
            messages.append({"role": "user", "content": timed_query})
        asked_before = [turn_msg for turn_msg in history if turn_msg["role"] == "user"]
        session = await asyncio.to_thread(
            ResearchSession,
            [effective_query, *(turn_msg["content"] for turn_msg in asked_before)],
            [query, *(turn_msg.get("typed", turn_msg["content"]) for turn_msg in asked_before)],
        )
        if not allow_web:
            session.block_web()
        if agent_mode:
            session.guard_knowledge_searches(MAX_AGENT_KNOWLEDGE_SEARCHES, MAX_AGENT_KNOWLEDGE_MISSES)
        else:
            session.limit_searches(MAX_RESEARCH_KNOWLEDGE_SEARCHES, MAX_RESEARCH_WEB_SEARCHES)
        session.earlier_attachments = any("typed" in turn_msg for turn_msg in asked_before)
        if any(attachment_texts) or image_data_urls:
            session.mark_internal_data()
        if explicit_skill and research_trace[0]["status"] == "success":
            session.record_tool_output("activate_skill", skill_output)
        final_answer = ""
        truncated = False
        failure_id: Optional[str] = None
        turns_used = 0
        turn_limit = MAX_AGENT_TURNS if agent_mode else MAX_RESEARCH_TURNS
        next_step = itertools.count(len(research_trace) + 1).__next__
        empty_replies = 0
        while True:
            if turns_used >= turn_limit:
                messages.append({"role": "user", "content": prompts.AGENT_TURN_LIMIT.format(limit=turn_limit) if agent_mode else prompts.ANSWER_NOW})
                break
            clearing = tool_result_clearing(messages, endpoint, model_name) if agent_mode else {}
            turns_used += 1
            drafts: asyncio.Queue = asyncio.Queue()
            draft = DraftAnswer(MAX_STEP_NOTE_CHARS)
            turn_stats: Dict[str, Any] = {}
            model_call = asyncio.ensure_future(chat_completion(
                messages, endpoint=endpoint, model_name=model_name, tools=tools_def, reasoning_effort=reasoning_effort,
                on_text=drafts.put_nowait, on_stats=turn_stats.update, **clearing
            ))
            relayed = relay(model_call, drafts)
            try:
                async for chunk in relayed:
                    shown = draft.feed(chunk)
                    if shown:
                        yield {"event": "token", "data": {"content": shown}}
            finally:
                await relayed.aclose()
            try:
                assistant_msg = model_call.result()
            except Exception as e:
                if draft.shown:
                    yield {"event": "answer_reset", "data": {}}
                error_id = log_and_get_error_id(logger, f"模型呼叫失敗 (第 {turns_used} 輪)", e)
                if not research_trace:
                    raise ModelCallFailed(error_id, steps_ran=False) from e
                failure_id = error_id
                messages.append({"role": "user", "content": prompts.ANSWER_NOW})
                break
            tool_calls = assistant_msg.get("tool_calls")
            if tool_calls and draft.shown:
                yield {"event": "answer_reset", "data": {}}
            if not tool_calls:
                content = await asyncio.to_thread(
                    session.drop_unknown_citations, strip_tool_result_blocks(assistant_msg.get("content") or "")
                )
                if content.strip():
                    final_answer = content
                    truncated = hit_output_limit(turn_stats)
                    rest = draft.flush() if draft.shown else content
                    if rest:
                        yield {"event": "token", "data": {"content": rest}}
                else:
                    if draft.shown:
                        yield {"event": "answer_reset", "data": {}}
                    if hit_output_limit(turn_stats) and empty_replies < MAX_EMPTY_CUT_OFF_REPLIES:
                        empty_replies += 1
                        messages.append({"role": "user", "content": prompts.REPLY_CUT_OFF})
                        continue
                    messages.append({"role": "user", "content": prompts.ANSWER_NOW})
                break
            if not session.accepts_reply(assistant_msg):
                logger.warning("工具呼叫的內容超過單次提問上限，改為直接回答")
                messages.append({"role": "user", "content": prompts.ANSWER_NOW})
                break
            messages.append(assistant_msg)
            cut_off_call = cut_off_tool_call(tool_calls, turn_stats, endpoint)
            note = reply_note(assistant_msg)
            for tc in tool_calls:
                await asyncio.sleep(0)
                fn = tc.get("function", {})
                requested_name = fn.get("name", "")
                fn_name, args = called_tool(
                    requested_name, with_original_options(parse_arguments(fn.get("arguments", {})), option_values.get(requested_name, {}))
                )
                if agent_mode and fn_name == UPDATE_PLAN_TOOL_NAME:
                    new_plan, plan_error = (None, prompts.TOOL_CALL_CUT_OFF) if tc is cut_off_call else parse_plan(args)
                    if new_plan is None:
                        plan_output: Dict[str, Any] = {"error": plan_error}
                    else:
                        plan = new_plan
                        plan_output = {"message": prompts.PLAN_UPDATED}
                        yield {"event": "plan", "data": {"items": plan}}
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tc.get("id") or f"call_plan_{turns_used}",
                        "name": fn_name,
                        "_is_error": new_plan is None,
                        "content": session.tool_message_content(fn_name, plan_output)
                    })
                    continue
                shown_args = shown_arguments(args)
                step_num = next_step()
                step_note, note = note, None
                noted = {"note": step_note} if step_note else {}
                logger.info("🔍 [Agent Step %s] 呼叫工具 %s", step_num, log_fields(tool=fn_name, arg_keys=",".join(map(str, args)) or None))
 
                yield {
                    "event": "step_start",
                    "data": {
                        "step": step_num,
                        "tool": fn_name,
                        "arguments": shown_args,
                        **noted
                    }
                }
                tool_start = time.time()
                tool_output = {"error": prompts.TOOL_CALL_CUT_OFF} if tc is cut_off_call else session.refuse_tool_call(fn_name, args)
                skipped_status = "refused" if tool_output is not None else None
                user_answer: Optional[str] = None
                if tool_output is None and agent_mode and fn_name == ASK_USER_TOOL_NAME:
                    question, question_error = parse_question(args)
                    if question is None:
                        tool_output = {"error": question_error}
                    elif approval_user_id is None:
                        tool_output = {"error": prompts.ASK_USER_UNAVAILABLE}
                    else:
                        question_id, pending = approval_broker.create_question(approval_user_id)
                        yield {"event": "question", "data": {"question_id": question_id, "step": step_num, **question}}
                        user_answer = await approval_broker.wait_answer(question_id, pending)
                        yield {"event": "question_resolved", "data": {"question_id": question_id, "answered": user_answer is not None}}
                        if user_answer is None:
                            tool_output = {"error": prompts.ASK_USER_NO_ANSWER}
                        else:
                            tool_output = {"answer": user_answer}
                            session.add_user_text(user_answer, typed=user_answer not in question["options"])
                if tool_output is None and agent_mode and fn_name == DELEGATE_TOOL_NAME:
                    tasks, tasks_error = parse_tasks(args)
                    if tasks is None:
                        tool_output = {"error": tasks_error}
                    else:
                        delegation = self._delegate(
                            tasks, tools_def, session, next_step,
                            endpoint=endpoint, model_name=model_name, reasoning_effort=reasoning_effort,
                            approval_user_id=approval_user_id, conversation_id=conversation_id,
                        )
                        try:
                            async for event in delegation:
                                if event["event"] == SUBAGENT_RESULTS:
                                    tool_output = {"results": event["data"]}
                                    continue
                                if event["event"] == "step_end":
                                    research_trace.append(event["data"])
                                yield event
                        finally:
                            await delegation.aclose()
                if tool_output is None:
                    link_approval = session.link_approval(fn_name, args)
                    approval = link_approval or await asyncio.to_thread(
                        self.tools.approval_requirement, fn_name, args, approval_user_id, conversation_id
                    )
                    waived_by = await self._approval_waived_by(session, fn_name, args, approval_user_id) if approval is not None else None
                    if waived_by is not None:
                        log_security_event("TOOL_APPROVAL_SKIPPED", user_id=approval_user_id, details={
                            "conversation_id": conversation_id,
                            "tool": fn_name,
                            "kind": approval["kind"],
                            "target": approval["target"],
                            "item": truncate_log_value(approval["display_name"]),
                            "waived_by": waived_by,
                        })
                        approval = None
                    if approval is not None:
                        if approval_user_id is None:
                            tool_output = {"error": "此工具需要使用者在對話中核准後才能執行，本次無法取得核准，請改以已取得的資料回答"}
                            skipped_status = "approval_unavailable"
                        else:
                            approval_id, decision = approval_broker.create(approval_user_id)
                            yield {
                                "event": "approval_required",
                                "data": {
                                    "approval_id": approval_id,
                                    "step": step_num,
                                    "tool": fn_name,
                                    "kind": approval["kind"],
                                    "tool_display_name": approval["display_name"],
                                    "target": approval["target"],
                                    "arguments": args,
                                },
                            }
                            approved, remember = await approval_broker.wait(approval_id, decision)
                            log_security_event("TOOL_APPROVAL_RESOLVED", user_id=approval_user_id, details={
                                "conversation_id": conversation_id,
                                "tool": fn_name,
                                "kind": approval["kind"],
                                "target": approval["target"],
                                "item": truncate_log_value(approval["display_name"]),
                                "outcome": "approved" if approved else "timed_out" if decision.cancelled() else "refused",
                                "remember": remember,
                            })
                            yield {"event": "approval_resolved", "data": {"approval_id": approval_id, "approved": approved, "remember": remember}}
                            if remember:
                                session.preapprove(fn_name, args)
                            if not approved:
                                if link_approval:
                                    session.refuse_site(fn_name, args)
                                tool_output = {"error": prompts.WEB_LINK_NOT_APPROVED if link_approval else prompts.TOOL_NOT_APPROVED}
                                skipped_status = "not_approved"
                if tool_output is None:
                    tool_output = session.cached_web_search(fn_name, args)
                    skipped_status = "cached" if tool_output is not None else skipped_status
                if tool_output is None:
                    try:
                        if fn_name == IMAGE_ZOOM_TOOL_NAME:
                            tool_output = await image_zoom.zoom(approval_user_id, args)
                        else:
                            tool_output = await self.tools.execute_tool(fn_name, args, user_id=approval_user_id, conversation_id=conversation_id)
                    except Exception as e:
                        error_id = log_and_get_error_id(logger, f"工具 {fn_name} 執行失敗", e)
                        tool_output = {"error": f"工具執行失敗，請檢查參數格式後再試（錯誤代碼：{error_id}）"}
                    session.record_tool_output(fn_name, tool_output)
                    if fn_name in KNOWLEDGE_TOOL_NAMES and "error" in tool_output:
                        session.forget_knowledge_call(fn_name, args)
                tool_duration = round(time.time() - tool_start, 2)
                if skipped_status:
                    logger.info("工具呼叫未執行 %s", log_fields(tool=fn_name, status=skipped_status, duration_ms=round(tool_duration * 1000)))
                step_info = {
                    "step": step_num,
                    "tool": fn_name,
                    "arguments": shown_args,
                    "output_preview": preview_output(tool_output),
                    "duration_seconds": tool_duration,
                    "status": "error" if "error" in tool_output else "success",
                    **noted
                }
                research_trace.append(step_info)
 
                yield {
                    "event": "step_end",
                    "data": step_info
                }
                if fn_name in FILE_TOOL_NAMES and "action" in tool_output:
                    yield {"event": "file", "data": {"action": tool_output["action"], "file": tool_output["file"]}}
                tool_call_id = tc.get("id") or f"call_{step_num}"
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call_id,
                    "name": requested_name,
                    "_is_error": "error" in tool_output,
                    "content": prompts.ASK_USER_ANSWER.format(answer=user_answer) if user_answer is not None
                    else session.tool_message_content(fn_name, tool_output)
                })
            if session.must_answer:
                messages += [*image_zoom.pending_messages(), {"role": "user", "content": prompts.ANSWER_NOW}]
                break
            searches = session.remaining_searches()
            if not offers_web:
                searches.pop("web", None)
            reminder = tool_budget(turn_limit - turns_used, searches) + session.knowledge_notice()
            if plan and any(item["status"] != "completed" for item in plan):
                reminder += prompts.PLAN_PROGRESS.format(done=sum(item["status"] == "completed" for item in plan), total=len(plan))
            messages[-1]["content"] += "\n" + reminder
            messages += image_zoom.pending_messages()
        if not final_answer:
            clearing = tool_result_clearing(messages, endpoint, model_name) if agent_mode else {}
            tool_result_filter = ToolResultFilter()
            final_stats: Dict[str, Any] = {}
            try:
                async for chunk in stream_completion(
                    messages, endpoint=endpoint, model_name=model_name, tools=tools_def, reasoning_effort=reasoning_effort,
                    on_stats=final_stats.update, **clearing
                ):
                    text = tool_result_filter.feed(chunk)
                    if text:
                        final_answer += text
                        yield {"event": "token", "data": {"content": text}}
            except Exception as e:
                failure_id = log_and_get_error_id(logger, "串流生成最終答案失敗", e)
            truncated = hit_output_limit(final_stats)
            tail = tool_result_filter.flush()
            if not (final_answer + tail).strip():
                if failure_id:
                    if final_answer:
                        yield {"event": "answer_reset", "data": {}}
                    raise ModelCallFailed(failure_id, steps_ran=bool(research_trace))
                tail = prompts.NO_ANSWER
            if tail:
                final_answer += tail
                yield {"event": "token", "data": {"content": tail}}
        total_time = round(time.time() - start_time, 2)
        streamed_answer = final_answer
        final_answer, sources_detail, unsupported_numbers = await asyncio.to_thread(
            lambda: session.renumber_citations(session.drop_unknown_citations(streamed_answer))
        )
        if final_answer != streamed_answer:
            yield {"event": "answer_reset", "data": {"content": final_answer}}
        sources = list(dict.fromkeys(detail["source"] for detail in sources_detail))
        if unsupported_numbers:
            logger.info("回答中有數字不在引用原文 %s", log_fields(sentences=len(unsupported_numbers), numbers=sum(len(f["numbers"]) for f in unsupported_numbers)))
        yield {
            "event": "sources",
            "data": {
                "sources": sources,
                "sources_detail": sources_detail
            }
        }
        yield {
            "event": "done",
            "data": {
                "answer": final_answer,
                "sources": sources,
                "sources_detail": sources_detail,
                "research_trace": research_trace,
                "plan": plan,
                "turns_used": turns_used,
                "total_time": total_time,
                "unsupported_numbers": unsupported_numbers,
                "truncated": truncated,
                "incomplete": failure_id is not None,
                "error_id": failure_id,
                "retrieval_strategy": "agentic_react"
            }
        }