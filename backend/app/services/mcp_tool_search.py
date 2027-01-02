import math
import re
from collections import Counter
from typing import Any, Dict, List, Sequence, Set, Tuple
from app import prompts
from app.core.limits import MAX_MCP_SEARCH_NAMES, MAX_MCP_SEARCH_RESULT_CHARS, MAX_MCP_SEARCH_RESULTS
from app.core.tool_names import MCP_CALL_TOOL_NAME, MCP_SEARCH_TOOL_NAME
from app.core.untrusted_text import untrusted_json
from app.services.mcp_service import OmittedMcpTool
from app.services.mcp_tools import function_parameters
WORDS = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+|[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|[0-9]+")
NAME_WEIGHT = 3
def search_terms(text: str) -> Set[str]:
    terms: Set[str] = set()
    for word in WORDS.findall(text):
        if word[0] >= "\u3400":
            terms.update(word[i:i + 2] for i in range(max(1, len(word) - 1)))
            continue
        word = word.lower()
        terms.add(word[:-1] if len(word) > 3 and word.endswith("s") else word)
    return terms
def _indexed(item: OmittedMcpTool) -> Tuple[Set[str], Set[str]]:
    schema = item.tool.get("inputSchema")
    properties = schema.get("properties") if isinstance(schema, dict) else None
    title = item.tool.get("title") or ""
    about = [item.server.name, item.server.display_name or "", item.tool.get("description") or "", *(properties if isinstance(properties, dict) else ())]
    return search_terms(f"{item.tool['name']} {title}"), search_terms(" ".join(map(str, about)))
def _ranked(query: str, omitted: Sequence[OmittedMcpTool]) -> List[OmittedMcpTool]:
    wanted = search_terms(query)
    indexed = [_indexed(item) for item in omitted]
    seen = Counter(term for name, about in indexed for term in wanted & (name | about))
    weights = {term: math.log(1 + len(omitted) / count) for term, count in seen.items()}
    scores = [
        sum(weight * (NAME_WEIGHT if term in name else 1) for term, weight in weights.items() if term in name or term in about)
        for name, about in indexed
    ]
    order = sorted(range(len(omitted)), key=lambda i: -scores[i])
    return [omitted[i] for i in order if scores[i] > 0]
def _described(item: OmittedMcpTool) -> Dict[str, Any]:
    about = {key: item.tool[key] for key in ("title", "description") if isinstance(item.tool.get(key), str)}
    return {"name": item.function_name, "server": item.server.display_name, **about, "parameters": function_parameters(item.tool.get("inputSchema"))}
def _names_only(entry: Dict[str, Any]) -> Dict[str, Any]:
    parameters = entry["parameters"]
    return {
        "name": entry["name"],
        "server": entry["server"],
        "parameters": {
            "note": prompts.MCP_SEARCH_LONG_PARAMETERS,
            "properties": list(parameters.get("properties") or {})[:MAX_MCP_SEARCH_NAMES],
            "required": list(parameters.get("required") or [])[:MAX_MCP_SEARCH_NAMES],
        },
    }
def search_omitted_tools(query: str, omitted: Sequence[OmittedMcpTool]) -> Dict[str, Any]:
    found = _ranked(query, omitted)
    if not found:
        return {"tools": [], "available": [item.function_name for item in omitted[:MAX_MCP_SEARCH_NAMES]], "message": prompts.MCP_SEARCH_NO_MATCH}
    tools: List[Dict[str, Any]] = []
    room = MAX_MCP_SEARCH_RESULT_CHARS
    for item in found[:MAX_MCP_SEARCH_RESULTS]:
        entry = _described(item)
        if len(untrusted_json(entry)) > room:
            entry = _names_only(entry)
        size = len(untrusted_json(entry))
        if size > room:
            break
        room -= size
        tools.append(entry)
    return {"matched": len(found), "tools": tools, "message": prompts.MCP_SEARCH_FOUND}
def search_tool_definitions(omitted: Sequence[OmittedMcpTool]) -> List[Dict[str, Any]]:
    servers = Counter(item.server.display_name or item.server.name for item in omitted)
    listed = untrusted_json([{"server": name, "tools": count} for name, count in servers.most_common(MAX_MCP_SEARCH_NAMES)])
    return [
        {
            "type": "function",
            "function": {
                "name": MCP_SEARCH_TOOL_NAME,
                "description": prompts.MCP_SEARCH.format(count=len(omitted), servers=listed),
                "parameters": {
                    "type": "object",
                    "properties": {"query": {"type": "string", "description": prompts.MCP_SEARCH_QUERY}},
                    "required": ["query"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": MCP_CALL_TOOL_NAME,
                "description": prompts.MCP_CALL,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string", "description": prompts.MCP_CALL_NAME},
                        "arguments": {"type": "object", "description": prompts.MCP_CALL_ARGUMENTS},
                    },
                    "required": ["name"],
                },
            },
        },
    ]