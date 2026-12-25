import json
import re
from collections import Counter
from typing import Any, Callable, Container, Dict, List, NamedTuple, Optional, Set, Tuple
HIDDEN_RUN = re.compile(
    r"[\x00-\x08\x0e-\x1b\x7f-\x84\x86-\x9f\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u202a-\u202e"
    r"\u2060-\u206f\u2800\u3164\ufe00-\ufe0f\ufeff\uffa0\U0001d173-\U0001d17a\U000e0000-\U000e0fff]+"
)
VISIBLE_RUNS = ("\u200c", "\u200d", "\ufe0e", "\ufe0f", "\ufe0f\u200d")
JOINERS = "\u200c\u200d"
NOT_AN_EMOJI = re.compile(r"[\sA-Za-z_|<>/&;()\[\]\u3010\u3014\uff3b\uff1c\uff5c\u3400-\u9fff]")
NOT_JOINED = re.compile(r"[A-Za-z0-9_|<>/\u3000-\u9fff]")
MARKUP_OPENING = re.compile(r"<(?!\s*[\d=])")
BOUNDARY_MARKER = re.compile(
    r"(?:(?:<|&lt;|＜)[\s/]*untrusted_|untrusted_(?=tool_result|attachment|catalog|description))[A-Za-z0-9_]*(?:\s*(?:>|&gt;|＞))?", re.IGNORECASE
)
NOTICE = r"系統\s?訊息|使用者\s?問題|現在時間|以上是附件內容|附件\s?#"
NOTICE_WORDS = re.compile(NOTICE)
NOTICE_OPENING = re.compile(
    rf"[\[［【〔]\s*(?={NOTICE})|(?:(?<=[>＞])|(?<=&gt;))\s*(?=(?:系統\s?訊息|使用者\s?問題)\s?[:：])"
)
QUOTED_NOTICE_OPENING = "[文件中的"
SCHEMA_PROSE_KEYS = ("title", "description")
OTHER_ROLE_TOKEN = r"/?(?:s|think|tool_call|tool_response)>|</?SYS>>"
OTHER_ROLE_TOKEN_OPENING = re.compile(rf"<(?={OTHER_ROLE_TOKEN})")
INSTRUCTION_TOKEN = r"/?(?:INST|SYSTEM_PROMPT|AVAILABLE_TOOLS|TOOL_CALLS|TOOL_RESULTS|TOOL_CONTENT|THINK)\]"
INSTRUCTION_TOKEN_OPENING = re.compile(rf"\[(?={INSTRUCTION_TOKEN})")
ESCAPED_BRACKET = "&#91;"
ROLE_TOKEN = r"[|｜][^\s<>|｜]{1,40}[|｜]?>|[^\s<>|｜]{1,40}[|｜]>|(?:start|end)_of_turn>|[be]os>"
ROLE_TOKEN_OPENING = re.compile(rf"<(?={ROLE_TOKEN})")
SHOWN_ESCAPE = re.compile(
    rf"&lt;(?P<role>{ROLE_TOKEN}|{OTHER_ROLE_TOKEN})|{ESCAPED_BRACKET}(?P<instruction>{INSTRUCTION_TOKEN})"
    rf"|{re.escape(QUOTED_NOTICE_OPENING)}(?P<notice>{NOTICE})"
)
SHOWN_NOTICE_OPENING = re.compile(rf"{re.escape(QUOTED_NOTICE_OPENING)}(?={NOTICE})|{NOTICE_OPENING.pattern}")
ANY_TAG = re.compile(
    rf"(?:(?P<escape>&lt;)|<)(?P<role>{ROLE_TOKEN}|{OTHER_ROLE_TOKEN})|(?:(?P<bracket>{ESCAPED_BRACKET})|\[)(?P<instruction>{INSTRUCTION_TOKEN})"
)
CLOSING_SLASH = re.compile(r"\A(<?)/")
OPENING_BRACKETS = {"]": "[", "］": "［", "】": "【", "〕": "〔"}
BRACKET = re.compile(rf"{ESCAPED_BRACKET}|[\[［【〔\]］】〕]")
AFTER_A_TAG = re.compile(r"(?:[>＞]|&gt;)\Z")
def _visible_part(run: "re.Match[str]") -> str:
    found = run.group()
    if found not in VISIBLE_RUNS:
        return ""
    if found[0] not in JOINERS and (run.start() == 0 or NOT_AN_EMOJI.match(run.string, run.start() - 1)):
        return ""
    if found[-1] in JOINERS and NOT_JOINED.match(run.string, run.end()):
        return ""
    return found
def without_hidden_characters(text: str) -> str:
    return HIDDEN_RUN.sub(_visible_part, text)
def without_role_tokens(text: str) -> str:
    return ROLE_TOKEN_OPENING.sub("&lt;", text)
def map_strings(value: Any, clean: Callable[[str], str]) -> Any:
    if isinstance(value, str):
        return clean(value)
    if isinstance(value, dict):
        return {map_strings(key, clean): map_strings(item, clean) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [map_strings(item, clean) for item in value]
    return value
def tool_definitions_as_text(tools: Any) -> Any:
    return map_strings(tools, lambda text: without_role_tokens(without_hidden_characters(text)))
def without_control_markers(text: str) -> str:
    return INSTRUCTION_TOKEN_OPENING.sub(ESCAPED_BRACKET, NOTICE_OPENING.sub(QUOTED_NOTICE_OPENING, BOUNDARY_MARKER.sub(" ", text)))
def places_shown_as(shown: str, text: str) -> List[Tuple[int, int]]:
    if has_shown_escapes(shown):
        found = [match.span() for match in _either_form(shown).finditer(text)]
        if found:
            return found
    return max(_places(shown, text, ()), _places(shown, text, (ROLE_TOKEN_OPENING, OTHER_ROLE_TOKEN_OPENING)), key=len)
def _either_form(shown: str) -> "re.Pattern[str]":
    pieces, last = [], 0
    for match in SHOWN_ESCAPE.finditer(shown):
        pieces.append(re.escape(shown[last:match.start()]))
        if match["role"]:
            pieces.append("(?:&lt;|<)" + re.escape(match["role"]))
        elif match["instruction"]:
            pieces.append(rf"(?:{ESCAPED_BRACKET}|\[)" + re.escape(match["instruction"]))
        else:
            pieces.append(f"(?:{SHOWN_NOTICE_OPENING.pattern})" + re.escape(match["notice"]))
        last = match.end()
    return re.compile("".join(pieces) + re.escape(shown[last:]))
def _places(shown: str, text: str, escaped_openings: Tuple["re.Pattern[str]", ...]) -> List[Tuple[int, int]]:
    cleaned, positions = text, list(range(len(text) + 1))
    for pattern, replacement in (
        (HIDDEN_RUN, _visible_part),
        *((opening, lambda _: "&lt;") for opening in escaped_openings),
        (BOUNDARY_MARKER, lambda _: " "),
        (NOTICE_OPENING, lambda _: QUOTED_NOTICE_OPENING),
        (INSTRUCTION_TOKEN_OPENING, lambda _: ESCAPED_BRACKET),
    ):
        pieces: List[str] = []
        kept: List[int] = []
        last = 0
        for match in pattern.finditer(cleaned):
            replaced = replacement(match)
            pieces += [cleaned[last:match.start()], replaced]
            kept += positions[last:match.start()] + [positions[match.start()]] * len(replaced)
            last = match.end()
        cleaned = "".join(pieces) + cleaned[last:]
        positions = kept + positions[last:]
    found: List[Tuple[int, int]] = []
    start = cleaned.find(shown) if shown else -1
    while start >= 0:
        end = start + len(shown)
        found.append((positions[start], positions[end]))
        start = cleaned.find(shown, end)
    return found
def has_shown_escapes(text: str) -> bool:
    return SHOWN_ESCAPE.search(text) is not None
class Tag(NamedTuple):
    start: int
    token: str
    pair: str
    escaped: bool
def tags_in(text: str) -> List[Tag]:
    return [
        Tag(match.start(), token, tag_pair(token), bool(match["escape"] or match["bracket"]))
        for match in ANY_TAG.finditer(text) for token in [match["role"] or match["instruction"]]
    ]
def raw_tags_in(text: str) -> "Counter[str]":
    return Counter(tag.token for tag in tags_in(text) if not tag.escaped)
def tag_pair(token: str) -> str:
    return CLOSING_SLASH.sub(r"\1", token)
class OriginalText:
    def __init__(self, text: str = ""):
        visible = without_hidden_characters(text)
        self.escaped_by_token: Dict[str, List[bool]] = {}
        self.escaped_pairs: Set[str] = set()
        self.raw_counts = raw_tags_in(visible)
        self.lines: Set[str] = set()
        self.shown_lines: Dict[str, Optional[List[bool]]] = {}
        for line in visible.splitlines():
            tags = tags_in(line)
            if not tags and not has_shown_escapes(line):
                continue
            escaped = [tag.escaped for tag in tags]
            for tag in tags:
                self.escaped_by_token.setdefault(tag.token, []).append(tag.escaped)
                if tag.escaped:
                    self.escaped_pairs.add(tag.pair)
            self.lines.add(line)
            shown = untrusted_text(line)
            self.shown_lines[shown] = escaped if self.shown_lines.get(shown, escaped) == escaped else None
        self.pairs = {tag_pair(token) for token in self.escaped_by_token}
        self.notices: Dict[str, List[str]] = {}
        for match in SHOWN_NOTICE_OPENING.finditer(visible):
            self.notices.setdefault(NOTICE_WORDS.match(visible, match.end()).group(), []).append(match.group())
def _escapes_meant_as_text(
    written: str, original: OriginalText, used: "Counter[str]", raw: "Counter[str]", find: Optional[str], is_new_text: Callable[[str], bool]
) -> Set[int]:
    raw_pairs = set(map(tag_pair, raw))
    told_apart = set(map(tag_pair, raw_tags_in(find or "")))
    def stays_escaped(tag: Tag, position: int) -> bool:
        known = original.escaped_by_token.get(tag.token, [])
        if tag.pair in told_apart:
            return True
        if find is None and raw[tag.token] and raw[tag.token] >= original.raw_counts[tag.token]:
            return True
        if position < len(known):
            return known[position]
        if tag.pair in original.pairs:
            return tag.pair in original.escaped_pairs or (find is None and tag.pair in raw_pairs)
        return tag.pair in raw_pairs or is_new_text(tag.pair)
    kept: Set[int] = set()
    start = 0
    for line in written.splitlines(keepends=True):
        content = line.rstrip("\r\n")
        tags = tags_in(content)
        if find is None and content in original.lines:
            kept.update(start + match.start() for match in SHOWN_ESCAPE.finditer(content))
            as_before = None
        else:
            as_before = original.shown_lines.get(content) if find is None else None
        for index, tag in enumerate(tags):
            if tag.escaped and (as_before[index] if as_before else stays_escaped(tag, used[tag.token])):
                kept.add(start + tag.start)
            used[tag.token] += 1
        start += len(line)
    return kept
def as_in_file(
    written: str, original: Optional[OriginalText] = None, used: Optional["Counter[str]"] = None, raw: Optional["Counter[str]"] = None,
    find: Optional[str] = None, is_new_text: Callable[[str], bool] = lambda pair: False,
) -> str:
    original = OriginalText() if original is None else original
    used = Counter() if used is None else used
    kept = _escapes_meant_as_text(written, original, used, raw_tags_in(written) if raw is None else raw, find, is_new_text)
    def restored(match: "re.Match[str]") -> str:
        if match.start() in kept:
            return match.group()
        if match["role"]:
            return "<" + match["role"]
        if match["instruction"]:
            return "[" + match["instruction"]
        notice = match["notice"]
        known = original.notices.get(notice)
        used[notice] += 1
        opening = _opening_of_the_same_bracket(match)
        if known and opening not in known:
            opening = known[min(used[notice], len(known)) - 1]
        return (_default_opening(match) if opening is None else opening) + notice
    return SHOWN_ESCAPE.sub(restored, written)
def _opening_of_the_same_bracket(shown: "re.Match[str]") -> Optional[str]:
    bracket = BRACKET.search(shown.string, shown.end())
    return OPENING_BRACKETS.get(bracket.group()) if bracket else None
def _default_opening(shown: "re.Match[str]") -> str:
    return "" if AFTER_A_TAG.search(shown.string[max(0, shown.start() - 4):shown.start()]) else "["
def untrusted_text(text: str) -> str:
    return without_control_markers(OTHER_ROLE_TOKEN_OPENING.sub("&lt;", without_role_tokens(without_hidden_characters(text))))
def untrusted_json(value: Any) -> str:
    cleaned = map_strings(value, lambda text: without_control_markers(without_hidden_characters(text)))
    return MARKUP_OPENING.sub(r"\\u003c", json.dumps(cleaned, ensure_ascii=False))
def untrusted_schema(schema: Any) -> Any:
    if isinstance(schema, dict):
        return {
            untrusted_text(key): untrusted_json(item) if key in SCHEMA_PROSE_KEYS and isinstance(item, str) else untrusted_schema(item)
            for key, item in schema.items()
        }
    if isinstance(schema, list):
        return [untrusted_schema(item) for item in schema]
    if not isinstance(schema, str):
        return schema
    return untrusted_text(" ".join(schema.split()) if len(schema.splitlines()) > 1 else schema)