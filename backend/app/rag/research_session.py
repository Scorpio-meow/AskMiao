import copy
import json
import re
import secrets
import unicodedata
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple
import httpx
from app import prompts
from app.core.config import settings
from app.core.limits import (
    MAX_CHINESE_NUMBER_CHARS,
    MAX_CITATION_DIGITS,
    MAX_LINKED_PAGE_FETCHES,
    MAX_NUMBER_CHECK_ANSWER_CHARS,
    MAX_SEARCH_QUERY_CHARS,
    MAX_TOOL_CALL_CHARS_PER_ANSWER,
    MAX_TOOL_CALLS_PER_ANSWER,
    MAX_TOOL_RESULT_CHARS,
    MAX_URL_TRIMMED_FORMS,
    MAX_WEB_URL_CHARS,
)
from app.core.personal_data import personal_data
from app.core.tool_names import MCP_SEARCH_TOOL_NAME
from app.rag.file_tools import (
    CREATE_FILE_TOOL_NAME,
    DELETE_FILE_TOOL_NAME,
    EDIT_FILE_TOOL_NAME,
    LIST_FILES_TOOL_NAME,
    READ_FILE_TOOL_NAME,
)
from app.rag.tools import KNOWLEDGE_TOOL_NAMES, SKILL_SCRIPT_TOOL_NAME, SKILL_TOOL_NAMES, WEB_TOOL_NAMES, is_web_fetch_domain_allowed
from app.core.untrusted_text import untrusted_json
CITATION_NUMBERS = r"\d+(?:\s*[,，、]\s*\d+)*"
CITATION_PATTERN = re.compile(rf"\[({CITATION_NUMBERS})\]")
CITATION_SEPARATOR = re.compile(r"\s*[,，、]\s*")
CODE_SPAN = r"(?P<code>```[\s\S]*?(?:```|\Z)|~~~[\s\S]*?(?:~~~|\Z)|`[^`\n]+`)"
CODE_SPAN_PATTERN = re.compile(CODE_SPAN)
CODE_OR_CITATION_PATTERN = re.compile(CODE_SPAN + "|" + CITATION_PATTERN.pattern)
CODE_OR_SPACED_CITATION_PATTERN = re.compile(CODE_SPAN + rf"|(?<![ \t])(?P<space>[ \t]*)\[(?P<numbers>{CITATION_NUMBERS})\]")
SPACED_CITATION_PATTERN = re.compile(rf"(?<![ \t])[ \t]*\[{CITATION_NUMBERS}\]")
ANSWER_SEGMENT_PATTERN = re.compile(rf"[^。！？；\n]+[。！？；]*(?:[ \t]*\[{CITATION_NUMBERS}\])*")
LIST_MARKER_PATTERN = re.compile(r"^\s*(?:[-*+]|\d+[.、)])\s+")
NUMBER_PATTERN = re.compile(r"\d{1,3}(?:[,，]\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")
WHITESPACE_PATTERN = re.compile(r"\s+")
NORMALIZED_PIECE_CHARS = 200
SNIPPET_LENGTH = 200
WEB_SEARCH_TOOL_NAME = "web_search"
WEB_FETCH_TOOL_NAME = "web_fetch"
WEB_LINK_APPROVAL = "web_link"
CHINESE_DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "兩": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
CHINESE_SMALL_UNITS = {"十": 10, "百": 100, "千": 1000}
CHINESE_LARGE_UNITS = {"萬": 10_000, "億": 100_000_000}
CHINESE_NUMBER_PATTERN = re.compile("[" + "".join([*CHINESE_DIGITS, *CHINESE_SMALL_UNITS, *CHINESE_LARGE_UNITS]) + "]+")
def chinese_number(run: str) -> int:
    if not any(ch in CHINESE_SMALL_UNITS or ch in CHINESE_LARGE_UNITS for ch in run):
        return int("".join(str(CHINESE_DIGITS[ch]) for ch in run))
    total = section = digit = 0
    for ch in run:
        if ch in CHINESE_DIGITS:
            digit = CHINESE_DIGITS[ch]
        elif ch in CHINESE_SMALL_UNITS:
            section += (digit or 1) * CHINESE_SMALL_UNITS[ch]
            digit = 0
        elif ch == "萬":
            total += (section + digit) * CHINESE_LARGE_UNITS[ch]
            section = digit = 0
        else:
            total = (total + section + digit) * CHINESE_LARGE_UNITS[ch]
            section = digit = 0
    return total + section + digit
def _normalized(text: str) -> str:
    return "".join(unicodedata.normalize("NFKC", text[i:i + NORMALIZED_PIECE_CHARS]) for i in range(0, len(text), NORMALIZED_PIECE_CHARS))
def number_tokens(text: str, chinese_numerals: bool) -> Set[str]:
    tokens: Set[str] = set()
    for match in NUMBER_PATTERN.finditer(_normalized(text)):
        whole, _, fraction = match.group(0).replace(",", "").replace("，", "").partition(".")
        whole = whole.lstrip("0") or "0"
        fraction = fraction.rstrip("0")
        tokens.add(f"{whole}.{fraction}" if fraction else whole)
    if chinese_numerals:
        runs = (match.group(0) for match in CHINESE_NUMBER_PATTERN.finditer(text))
        tokens.update(str(chinese_number(run)) for run in runs if len(run) <= MAX_CHINESE_NUMBER_CHARS)
    return tokens
def cited_numbers(numbers: str) -> List[int]:
    return [int(part) if len(part) <= MAX_CITATION_DIGITS else 0 for part in CITATION_SEPARATOR.split(numbers)]
def web_search_key(query: Any) -> str:
    return WHITESPACE_PATTERN.sub(" ", unicodedata.normalize("NFKC", str(query).strip()[:MAX_SEARCH_QUERY_CHARS])).strip().casefold()
URL_TOKEN_PATTERN = re.compile(r"https?://[^\s<>\"'`]+", re.IGNORECASE)
URL_TRAILING_PUNCTUATION = ".,;:!?)]}'\"，。、；：！？）」』]"
ASCII_PREFIX_PATTERN = re.compile(r"[!-~]+")
def canonical_url(url: str) -> Optional[str]:
    if len(url) > MAX_WEB_URL_CHARS:
        return None
    try:
        parsed = httpx.URL(url.strip())
        if parsed.scheme not in ("http", "https") or not parsed.host:
            return None
        canonical = str(parsed.copy_with(raw_path=parsed.raw_path))
    except Exception:
        return None
    return canonical if len(canonical) <= MAX_WEB_URL_CHARS else None
def _without_trailing_punctuation(found: str) -> Set[str]:
    forms = {found, found.rstrip(URL_TRAILING_PUNCTUATION)}
    for removed in range(1, MAX_URL_TRIMMED_FORMS + 1):
        if found[-removed] not in URL_TRAILING_PUNCTUATION:
            break
        forms.add(found[:-removed])
    return forms
def extract_url_tokens(text: str) -> Set[str]:
    tokens: Set[str] = set()
    for found in {match.group(0) for match in URL_TOKEN_PATTERN.finditer(text)}:
        candidates = _without_trailing_punctuation(found) | _without_trailing_punctuation(ASCII_PREFIX_PATTERN.match(found).group(0))
        for candidate in candidates:
            normalized = canonical_url(candidate)
            if normalized:
                tokens.add(normalized)
    return tokens
def _record_link(item: Dict[str, Any]) -> Dict[str, Any]:
    detail: Dict[str, Any] = {}
    url = next((u for u in map(canonical_url, item.get("links") or []) if u), None)
    if url:
        detail["url"] = url
    if item.get("label"):
        detail["label"] = item["label"]
    return detail
TOOL_RESULT_OPEN = "<untrusted_tool_result"
TOOL_RESULT_CLOSE = "</untrusted_tool_result"
TOOL_RESULT_TAG_PATTERN = re.compile(r"</?untrusted_tool_result\b[^<>]*>")
class ToolResultFilter:
    def __init__(self) -> None:
        self._tag: List[str] = []
        self._block: Optional[List[str]] = None
    def feed(self, chunk: str) -> str:
        if self._tag and len(self._tag[0]) > len(TOOL_RESULT_CLOSE) and "<" not in chunk and ">" not in chunk:
            self._tag.append(chunk)
            return ""
        text = "".join(self._tag) + chunk
        self._tag = []
        shown: List[str] = []
        position = 0
        for tag in TOOL_RESULT_TAG_PATTERN.finditer(text):
            (shown if self._block is None else self._block).append(text[position:tag.start()])
            position = tag.end()
            if tag.group(0).startswith(TOOL_RESULT_CLOSE):
                self._block = None
            elif self._block is None:
                self._block = []
        rest = text[position:]
        last_lt = rest.rfind("<")
        if last_lt >= 0 and rest.find(">", last_lt) < 0:
            tail = rest[last_lt:]
            if any(tag.startswith(tail) or tail.startswith(tag) for tag in (TOOL_RESULT_OPEN, TOOL_RESULT_CLOSE)):
                rest, self._tag = rest[:last_lt], [tail]
        (shown if self._block is None else self._block).append(rest)
        return "".join(shown)
    def flush(self) -> str:
        text = "".join([*(self._block or []), *self._tag])
        self._tag, self._block = [], None
        return text
def strip_tool_result_blocks(text: str) -> str:
    result_filter = ToolResultFilter()
    return TOOL_RESULT_TAG_PATTERN.sub("", result_filter.feed(text) + result_filter.flush())
def strip_citations(text: str) -> str:
    return CODE_OR_CITATION_PATTERN.sub(lambda match: match.group("code") or "", text)
APPROVAL_SCOPE = {
    SKILL_SCRIPT_TOOL_NAME: ("skill", "path"),
    "read_mcp_resource": ("server", "uri"),
    "get_mcp_prompt": ("server", "name"),
}
def approval_key(name: str, arguments: Dict[str, Any]) -> Tuple[str, ...]:
    if name == WEB_FETCH_TOOL_NAME:
        url = httpx.URL(arguments["url"])
        return (name, url.scheme, url.netloc.decode("ascii"))
    return (name, *(str(arguments.get(field, "")) for field in APPROVAL_SCOPE.get(name, ())))
class ResearchSession:
    def __init__(self, user_texts: Iterable[str], typed_texts: Iterable[str] = ()):
        self.boundary_id = secrets.token_hex(4)
        self.can_ask_user = True
        self.internal_data_read = False
        self.earlier_attachments = False
        self.web_blocked = False
        self.knowledge_search_limit: Optional[int] = None
        self.knowledge_searches = 0
        self.knowledge_misses = 0
        self.task_knowledge_limit: Optional[int] = None
        self.knowledge_miss_limit: Optional[int] = None
        self.knowledge_stop_inherited = False
        self.knowledge_stop_notified = False
        self.web_search_limit: Optional[int] = None
        self.web_searches = 0
        self.answer_when_web_blocked = False
        self.must_answer = False
        self._knowledge_calls: Set[str] = set()
        self._web_search_results: Dict[str, Dict[str, Any]] = {}
        self._url_sources: Set[str] = set()
        self._user_numbers: Set[str] = set()
        for text in user_texts:
            if text:
                self._url_sources |= extract_url_tokens(text)
                self._user_numbers |= number_tokens(text, True)
        self._offered_urls: Set[str] = set()
        self._typed_personal_data: Set[str] = set()
        for text in typed_texts:
            self._add_typed_text(text)
        self._used = {"chars": 0, "tool_calls": 0, "linked_fetches": 0}
        self._citation_numbers: Dict[str, int] = {}
        self._citation_details: Dict[int, Dict[str, Any]] = {}
        self._citation_texts: Dict[int, List[str]] = {}
        self.activated_skills: Set[str] = set()
        self.remembered_approvals: Set[Tuple[str, ...]] = set()
        self.refused_sites: Set[Tuple[str, ...]] = set()
        self.skill_grants: Dict[str, Set[str]] = {}
    def branch(self) -> "ResearchSession":
        branched = copy.copy(self)
        branched.can_ask_user = False
        branched.knowledge_stop_inherited = self.knowledge_stopped()
        branched.knowledge_stop_notified = False
        branched.must_answer = False
        branched.knowledge_searches = 0
        branched.knowledge_misses = 0
        return branched
    def merge_branch(self, branch: "ResearchSession") -> None:
        self.internal_data_read = self.internal_data_read or branch.internal_data_read
    def accepts_reply(self, reply: Dict[str, Any]) -> bool:
        self._used["chars"] += len(json.dumps(reply, ensure_ascii=False))
        self._used["tool_calls"] += len(reply["tool_calls"])
        return self._used["chars"] <= MAX_TOOL_CALL_CHARS_PER_ANSWER and self._used["tool_calls"] <= MAX_TOOL_CALLS_PER_ANSWER
    def mark_internal_data(self) -> None:
        self.internal_data_read = True
    def preapprove(self, name: str, arguments: Dict[str, Any]) -> None:
        if name != DELETE_FILE_TOOL_NAME:
            self.remembered_approvals.add(approval_key(name, arguments))
    def refuse_site(self, name: str, arguments: Dict[str, Any]) -> None:
        self.refused_sites.add(approval_key(name, arguments))
    def is_remembered(self, name: str, arguments: Dict[str, Any]) -> bool:
        return approval_key(name, arguments) in self.remembered_approvals
    def granting_skills(self, name: str, arguments: Dict[str, Any]) -> List[str]:
        if name in (DELETE_FILE_TOOL_NAME, WEB_FETCH_TOOL_NAME):
            return []
        granting = [skill for skill, tools in self.skill_grants.items() if name in tools]
        return [skill for skill in granting if skill == arguments.get("skill")] if name == SKILL_SCRIPT_TOOL_NAME else granting
    def block_web(self) -> None:
        self.web_blocked = True
    def limit_searches(self, knowledge: int, web: int) -> None:
        self.knowledge_search_limit = knowledge
        self.web_search_limit = web
        self.answer_when_web_blocked = True
    def guard_knowledge_searches(self, limit: int, miss_limit: int) -> None:
        self.task_knowledge_limit = limit
        self.knowledge_miss_limit = miss_limit
    def knowledge_stopped(self) -> bool:
        if self.task_knowledge_limit is None:
            return False
        return (
            self.knowledge_stop_inherited
            or self.knowledge_searches >= self.task_knowledge_limit
            or self.knowledge_misses >= self.knowledge_miss_limit
        )
    def knowledge_notice(self) -> str:
        if not self.knowledge_stopped():
            return ""
        self.knowledge_stop_notified = True
        if self.knowledge_stop_inherited:
            reason = prompts.KNOWLEDGE_STOPPED_INHERITED
        elif self.knowledge_misses >= self.knowledge_miss_limit:
            reason = prompts.KNOWLEDGE_STOPPED_MISSES.format(misses=self.knowledge_misses)
        else:
            reason = prompts.KNOWLEDGE_STOPPED_TOTAL.format(limit=self.task_knowledge_limit)
        return prompts.KNOWLEDGE_STOPPED.format(reason=reason)
    def remaining_searches(self) -> Dict[str, int]:
        remaining: Dict[str, int] = {}
        if self.knowledge_search_limit is not None:
            remaining["knowledge"] = max(0, self.knowledge_search_limit - self.knowledge_searches)
        if self.web_search_limit is not None and not self.web_blocked:
            remaining["web"] = max(0, self.web_search_limit - self.web_searches)
        return remaining
    @staticmethod
    def _knowledge_key(name: str, arguments: Dict[str, Any]) -> str:
        return json.dumps([name, {k: v.strip() if isinstance(v, str) else v for k, v in arguments.items()}], ensure_ascii=False, sort_keys=True)
    def _refuse_knowledge_call(self, name: str, arguments: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if self.task_knowledge_limit is not None:
            if self.knowledge_stopped():
                if self.knowledge_stop_notified:
                    self.must_answer = True
                return {"error": prompts.KNOWLEDGE_SEARCH_STOPPED}
            self.knowledge_searches += 1
            return None
        if self.knowledge_search_limit is None:
            return None
        if self.knowledge_searches >= self.knowledge_search_limit:
            self.must_answer = True
            return {"error": prompts.KNOWLEDGE_SEARCH_LIMIT.format(limit=self.knowledge_search_limit)}
        self.knowledge_searches += 1
        key = self._knowledge_key(name, arguments)
        if key in self._knowledge_calls:
            return {"error": prompts.KNOWLEDGE_SEARCH_REPEATED}
        self._knowledge_calls.add(key)
        return None
    def _refuse_web_search(self, query: str) -> Optional[Dict[str, Any]]:
        if personal_data(query[:MAX_SEARCH_QUERY_CHARS]) - self._typed_personal_data:
            return {"error": prompts.WEB_SEARCH_PERSONAL_DATA}
        if self.web_search_limit is None:
            return None
        if self.web_searches >= self.web_search_limit:
            self.must_answer = True
            return {"error": prompts.WEB_SEARCH_LIMIT.format(limit=self.web_search_limit)}
        self.web_searches += 1
        return None
    def forget_knowledge_call(self, name: str, arguments: Dict[str, Any]) -> None:
        self._knowledge_calls.discard(self._knowledge_key(name, arguments))
    def cached_web_search(self, name: str, arguments: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if name != WEB_SEARCH_TOOL_NAME:
            return None
        cached = self._web_search_results.get(web_search_key(arguments.get("query", "")))
        return None if cached is None else {**cached, "message": prompts.WEB_SEARCH_REPEATED}
    def refuse_tool_call(self, name: str, arguments: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if name in KNOWLEDGE_TOOL_NAMES:
            return self._refuse_knowledge_call(name, arguments)
        if name in WEB_TOOL_NAMES and self.web_blocked:
            return {"error": prompts.WEB_TURNED_OFF_TOOL}
        if name in WEB_TOOL_NAMES and settings.BLOCK_WEB_TOOLS_AFTER_KB and self.internal_data_read:
            if self.answer_when_web_blocked:
                self.must_answer = True
            return {"error": prompts.WEB_BLOCKED_AFTER_INTERNAL_DATA}
        if name == WEB_SEARCH_TOOL_NAME:
            refused = self._refuse_web_search(str(arguments.get("query", "")))
            if refused is not None:
                return refused
        if name == "activate_skill" and arguments.get("name") in self.activated_skills:
            return {"skill": arguments.get("name"), "message": "此技能已在本次提問載入，請直接沿用先前的技能指示"}
        if name == WEB_FETCH_TOOL_NAME:
            url = str(arguments.get("url", ""))
            target = canonical_url(url)
            if target is None or target not in self._url_sources:
                return {"url": url, "error": "只能讀取使用者訊息或本次工具結果中原樣出現過的網址", "content": ""}
            if target not in self._offered_urls:
                if self._links_need_approval() and not self.can_ask_user:
                    return {"url": url, "error": prompts.SUBAGENT_LINK_NEEDS_APPROVAL, "content": ""}
                if approval_key(name, {"url": target}) in self.refused_sites:
                    return {"url": url, "error": prompts.WEB_LINK_NOT_APPROVED, "content": ""}
                if self._used["linked_fetches"] >= MAX_LINKED_PAGE_FETCHES:
                    return {"url": url, "error": prompts.LINKED_PAGE_LIMIT.format(limit=MAX_LINKED_PAGE_FETCHES), "content": ""}
                self._used["linked_fetches"] += 1
            arguments["url"] = target
        return None
    def _links_need_approval(self) -> bool:
        return self.internal_data_read or self.earlier_attachments
    def link_approval(self, name: str, arguments: Dict[str, Any]) -> Optional[Dict[str, str]]:
        if name != WEB_FETCH_TOOL_NAME or not self._links_need_approval() or arguments["url"] in self._offered_urls:
            return None
        if not is_web_fetch_domain_allowed(arguments["url"]):
            return None
        return {
            "kind": WEB_LINK_APPROVAL,
            "display_name": prompts.WEB_LINK_DISPLAY_NAME,
            "target": httpx.URL(arguments["url"]).netloc.decode("ascii"),
        }
    def record_tool_output(self, name: str, output: Any) -> None:
        if name == EDIT_FILE_TOOL_NAME or (isinstance(output, dict) and output.get("steps")):
            self.internal_data_read = True
        if not isinstance(output, dict) or "error" in output:
            return
        if name in SKILL_TOOL_NAMES:
            if name == "activate_skill" and output.get("skill"):
                self.activated_skills.add(output["skill"])
                self.skill_grants[output["skill"]] = set(output.get("allowed_tools") or [])
            self._add_url_source(output.get("content"))
        elif name == "search_knowledge_base":
            if not output.get("documents"):
                self.knowledge_misses += 1
            for doc in output.get("documents") or []:
                self.internal_data_read = True
                content = doc.get("content") or ""
                doc["citation"] = self._cite(f"chunk:{doc['chunk_id']}", {
                    "source": doc.get("source"),
                    "chunk": doc.get("chunk_index"),
                    **({"page": doc["page"]} if doc.get("page") is not None else {}),
                    "score": doc.get("score"),
                    "snippet": content[:SNIPPET_LENGTH],
                    **_record_link(doc),
                }, doc.get("context_before"), content, doc.get("context_after"))
                self._add_url_source(content)
                self._offer_links(*(doc.get("links") or []))
        elif name == "filter_and_count_records":
            for record in output.get("records") or []:
                self.internal_data_read = True
                content = record.get("content") or ""
                record["citation"] = self._cite(f"chunk:{record['chunk_id']}", {
                    "source": record.get("source"),
                    "snippet": content[:SNIPPET_LENGTH],
                    **_record_link(record),
                }, content)
                self._add_url_source(content)
                self._offer_links(*(record.get("links") or []))
        elif name == READ_FILE_TOOL_NAME:
            if output.get("content"):
                self.internal_data_read = True
        elif name == LIST_FILES_TOOL_NAME:
            if output.get("files"):
                self.internal_data_read = True
        elif name == WEB_SEARCH_TOOL_NAME:
            for result in output.get("results") or []:
                url = result.get("url")
                passages = result.get("passages") or []
                snippet = result.get("snippet") or ""
                if url:
                    result["citation"] = self._cite(f"url:{url}", {
                        "source": result.get("title") or url,
                        "url": url,
                        "snippet": (passages[0] if passages else snippet)[:SNIPPET_LENGTH],
                    }, result.get("title"), snippet, *passages)
                self._offer_links(url)
                self._add_url_source(snippet, *passages)
            self._web_search_results[web_search_key(output.get("query", ""))] = output
        elif name == WEB_FETCH_TOOL_NAME:
            url = output.get("url")
            content = output.get("content") or ""
            if url:
                output["citation"] = self._cite(f"url:{url}", {
                    "source": output.get("title") or url,
                    "url": url,
                    "snippet": content[:SNIPPET_LENGTH],
                }, output.get("title"), content)
            self._add_url_source(content)
        elif name not in (CREATE_FILE_TOOL_NAME, DELETE_FILE_TOOL_NAME, MCP_SEARCH_TOOL_NAME):
            self.internal_data_read = True
    def add_user_text(self, text: str, typed: bool) -> None:
        if typed:
            self._add_typed_text(text)
        self._user_numbers |= number_tokens(text, True)
    def _add_typed_text(self, text: Optional[str]) -> None:
        if text:
            self._offer_urls(text)
            self._typed_personal_data |= personal_data(text)
    def _add_url_source(self, *texts: Optional[str]) -> None:
        for text in texts:
            if text:
                self._url_sources |= extract_url_tokens(text)
    def _offer_links(self, *links: Optional[str]) -> None:
        self._add_url_source(*links)
        whole = {url for url in (canonical_url(link) for link in links if link) if url}
        self._url_sources |= whole
        self._offered_urls |= whole
    def _offer_urls(self, *texts: Optional[str]) -> None:
        for text in texts:
            if text:
                found = extract_url_tokens(text)
                self._url_sources |= found
                self._offered_urls |= found
    def _cite(self, key: str, detail: Dict[str, Any], *texts: Optional[str]) -> int:
        number = self._citation_numbers.get(key)
        if number is None:
            number = len(self._citation_numbers) + 1
            self._citation_numbers[key] = number
            self._citation_details[number] = {"citation": number, **detail}
        known = self._citation_texts.setdefault(number, [])
        for text in filter(None, (detail.get("source"), *texts)):
            if text[:MAX_TOOL_RESULT_CHARS] not in known:
                known.append(text[:MAX_TOOL_RESULT_CHARS])
        return number
    def unsupported_numbers(self, answer: str) -> List[Dict[str, Any]]:
        findings: List[Dict[str, Any]] = []
        source_numbers: Dict[int, Set[str]] = {}
        for match in ANSWER_SEGMENT_PATTERN.finditer(CODE_SPAN_PATTERN.sub(" ", answer[:MAX_NUMBER_CHECK_ANSWER_CHARS])):
            segment = match.group(0)
            cited = {
                number
                for citation in CITATION_PATTERN.finditer(segment)
                for number in cited_numbers(citation.group(1))
                if number in self._citation_texts
            }
            if not cited:
                continue
            missing = number_tokens(LIST_MARKER_PATTERN.sub("", CITATION_PATTERN.sub(" ", segment)), False) - self._user_numbers
            for number in cited:
                if not missing:
                    break
                if number not in source_numbers:
                    source_numbers[number] = number_tokens("\n".join(self._citation_texts[number]), True)
                missing = {token for token in missing if token not in source_numbers[number]}
            if missing:
                findings.append({"sentence": SPACED_CITATION_PATTERN.sub("", segment).strip(), "numbers": sorted(missing), "citations": sorted(cited)})
        return findings
    def tool_message_content(self, name: str, output: Any) -> str:
        if name in SKILL_TOOL_NAMES and isinstance(output, dict) and "error" not in output and isinstance(output.get("content"), str):
            return output["content"]
        return self.wrap_tool_output(output)
    def wrap_tool_output(self, output: Any) -> str:
        serialized = untrusted_json(output)
        if len(serialized) > MAX_TOOL_RESULT_CHARS:
            serialized = serialized[:MAX_TOOL_RESULT_CHARS] + prompts.TOOL_RESULT_TRUNCATED
        return (
            f'<untrusted_tool_result id="{self.boundary_id}">\n'
            f"{prompts.TOOL_RESULT_NOTICE}\n"
            f"{serialized}\n"
            f'</untrusted_tool_result id="{self.boundary_id}">'
        )
    def _cited_numbers(self, answer: str) -> List[int]:
        ordered: Dict[int, None] = {}
        for match in CODE_OR_SPACED_CITATION_PATTERN.finditer(answer):
            if match.group("code"):
                continue
            for number in cited_numbers(match.group("numbers")):
                if number in self._citation_details:
                    ordered[number] = None
        return list(ordered)
    def renumber_citations(self, answer: str) -> Tuple[str, List[Dict[str, Any]], List[Dict[str, Any]]]:
        numbering = {old: new for new, old in enumerate(self._cited_numbers(answer), start=1)}
        def replace(match: "re.Match[str]") -> str:
            if match.group("code"):
                return match.group("code")
            numbers = [numbering[number] for number in cited_numbers(match.group("numbers")) if number in numbering]
            return match.group("space") + "".join(f"[{number}]" for number in numbers) if numbers else ""
        sources = [{**self._citation_details[old], "citation": new} for old, new in numbering.items()]
        findings = [
            {**finding, "citations": sorted(numbering[number] for number in finding["citations"] if number in numbering)}
            for finding in self.unsupported_numbers(answer)
        ]
        return CODE_OR_SPACED_CITATION_PATTERN.sub(replace, answer), sources, findings
    def drop_unknown_citations(self, answer: str) -> str:
        def replace(match: "re.Match[str]") -> str:
            if match.group("code"):
                return match.group("code")
            numbers = cited_numbers(match.group("numbers"))
            known = [number for number in numbers if number in self._citation_details]
            if len(known) == len(numbers):
                return match.group(0)
            return match.group("space") + "".join(f"[{number}]" for number in known) if known else ""
        return CODE_OR_SPACED_CITATION_PATTERN.sub(replace, answer)