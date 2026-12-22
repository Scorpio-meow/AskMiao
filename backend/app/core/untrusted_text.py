import json
import re
from typing import Any
HIDDEN_CHARACTERS = re.compile(
    r"[\u00ad\u180e\u200b\u200e\u200f\u202a-\u202e\u2060-\u206f\ufe00-\ufe0d\ufeff\U000e0000-\U000e0fff]"
)
MARKUP_OPENING = re.compile(r"<(?!\s*[\d=])")
MARKER_OPENING = re.compile(r"<(?=\s*/?\s*untrusted_)", re.IGNORECASE)
ROLE_TOKEN_OPENING = re.compile(r"<(?=[|｜][^\s<>|｜]{1,40}[|｜]?>|[^\s<>|｜]{1,40}[|｜]>|(?:start|end)_of_turn>|[be]os>)")
def without_hidden_characters(text: str) -> str:
    return HIDDEN_CHARACTERS.sub("", text)
def without_role_tokens(text: str) -> str:
    return ROLE_TOKEN_OPENING.sub("&lt;", text)
def untrusted_json(value: Any) -> str:
    return MARKUP_OPENING.sub(r"\\u003c", without_hidden_characters(json.dumps(value, ensure_ascii=False)))
def untrusted_text(text: str) -> str:
    return MARKER_OPENING.sub("&lt;", without_role_tokens(without_hidden_characters(text)))