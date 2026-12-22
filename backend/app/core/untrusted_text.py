import json
import re
from typing import Any, Callable, List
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
NOTICE_OPENING = re.compile(
    r"[\[［【〔]\s*(?=系統\s?訊息|使用者\s?問題|現在時間|以上是附件內容|附件\s?#)|(?:(?<=[>＞])|(?<=&gt;))\s*(?=(?:系統\s?訊息|使用者\s?問題)\s?[:：])"
)
QUOTED_NOTICE_OPENING = "[文件中的"
SCHEMA_PROSE_KEYS = ("title", "description")
ROLE_TOKEN_OPENING = re.compile(r"<(?=[|｜][^\s<>|｜]{1,40}[|｜]?>|[^\s<>|｜]{1,40}[|｜]>|(?:start|end)_of_turn>|[be]os>)")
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
    return NOTICE_OPENING.sub(QUOTED_NOTICE_OPENING, BOUNDARY_MARKER.sub(" ", text))
def originals_shown_as(shown: str, text: str) -> List[str]:
    cleaned, positions = text, list(range(len(text) + 1))
    for pattern, replacement in ((HIDDEN_RUN, _visible_part), (BOUNDARY_MARKER, lambda _: " "), (NOTICE_OPENING, lambda _: QUOTED_NOTICE_OPENING)):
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
    found: List[str] = []
    start = cleaned.find(shown) if shown else -1
    while start >= 0:
        end = start + len(shown)
        found.append(text[positions[start]:positions[end]])
        start = cleaned.find(shown, end)
    return found
def untrusted_text(text: str) -> str:
    return without_control_markers(without_role_tokens(without_hidden_characters(text)))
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