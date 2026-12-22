import json
import re
from typing import Any, Dict, List, Tuple
from app.core.untrusted_text import untrusted_json, untrusted_schema, untrusted_text
PLAIN_OPTION = re.compile(r"[\w .,:+*/%&@#<>=!-]{0,40}")
OPTION_ALIAS_PREFIX = "enum_option_"
OPTION_VALUES_KEY = "option_values"
class _OptionAliases:
    def __init__(self) -> None:
        self.originals: Dict[str, Any] = {}
        self._names: Dict[str, str] = {}
    @staticmethod
    def _is_plain(value: Any) -> bool:
        if not isinstance(value, str):
            return not isinstance(value, (dict, list))
        return bool(PLAIN_OPTION.fullmatch(value)) and not value.startswith(OPTION_ALIAS_PREFIX) and untrusted_text(value) == value
    def name_for(self, value: Any) -> Any:
        if self._is_plain(value):
            return value
        name = self._names.setdefault(json.dumps(value, ensure_ascii=False, sort_keys=True), f"{OPTION_ALIAS_PREFIX}{len(self._names) + 1}")
        self.originals[name] = value
        return name
    def replace_in(self, node: Any) -> Any:
        if isinstance(node, list):
            return [self.replace_in(item) for item in node]
        if not isinstance(node, dict):
            return node
        replaced = {}
        for key, item in node.items():
            if key == "enum" and isinstance(item, list):
                replaced[key] = [self.name_for(value) for value in item]
                if any(isinstance(value, (dict, list)) for value in item):
                    replaced.pop("type", None)
            elif key in ("const", "default") and isinstance(item, str):
                replaced[key] = self.name_for(item)
            else:
                replaced[key] = self.replace_in(item)
        return replaced
def external_tool_definition(name: str, prompt: str, about: Dict[str, Any], schema: Any) -> Dict[str, Any]:
    aliases = _OptionAliases()
    parameters = aliases.replace_in(schema)
    described = {**about, "choices": aliases.originals} if aliases.originals else about
    definition = {
        "type": "function",
        "function": {
            "name": name,
            "description": prompt.format(definition=untrusted_json(described)),
            "parameters": untrusted_schema(parameters),
        },
    }
    return {**definition, OPTION_VALUES_KEY: aliases.originals} if aliases.originals else definition
def split_option_values(definitions: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    published = [{key: value for key, value in definition.items() if key != OPTION_VALUES_KEY} for definition in definitions]
    return published, {definition["function"]["name"]: definition[OPTION_VALUES_KEY] for definition in definitions if OPTION_VALUES_KEY in definition}
def with_original_options(arguments: Any, originals: Dict[str, Any]) -> Any:
    if isinstance(arguments, str):
        return originals.get(arguments, arguments)
    if isinstance(arguments, dict):
        return {key: with_original_options(value, originals) for key, value in arguments.items()}
    if isinstance(arguments, list):
        return [with_original_options(item, originals) for item in arguments]
    return arguments