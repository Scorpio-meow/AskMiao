import asyncio
import copy
import json
import re
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
from app.core.error_response import SafeClientError
from app.core.limits import (
    MAX_ARAZZO_NESTED_WORKFLOWS,
    MAX_ARAZZO_RETRY_AFTER_SECONDS,
    MAX_ARAZZO_STEP_RUNS,
    MAX_ARAZZO_STEPS,
    MAX_ARAZZO_VALUE_CHARS,
    MAX_ARAZZO_WORK,
    MAX_ARAZZO_WORKFLOW_SECONDS,
    MAX_ARAZZO_WORKFLOWS,
    MAX_OPENAPI_EXPANDED_CHARS,
    MAX_OPENAPI_EXTERNAL_DOCUMENTS,
)
from app.models import CustomApiTool, database
from app.rag.tool_approval import SAFE_HTTP_METHODS
from app.services import jsonpath
from app.services.api_tool_request import WrittenObject, reject_undeclared_fields, reject_undeclared_names, scalar_text
from app.services.linear_regex import LinearRegex, RegexTooLarge, UnsupportedRegex
from app.services.openapi_documents import (
    SpecDocuments,
    decode_pointer,
    document_base,
    is_remote_uri,
    join_uri,
    json_document,
    load_source,
    run_in_parser_process,
    url_origin,
    walk_pointer,
)
from app.services.openapi_parser import media_family
from app.services.spec_budget import JSON_NODE_CHARS, Budget, json_chars
ARAZZO_VERSION_PATTERN = re.compile(r"^1\.[01](\.\d+)?$")
EXPRESSION_PATTERN = re.compile(r"^\$(url|method|statusCode|self|request|response|inputs|outputs|steps|workflows|sourceDescriptions|components)\b")
EMBEDDED_PATTERN = re.compile(r"\{(\$[^{}]+)\}")
MAX_REGEX_CONTEXT_CHARS = 20_000
TEXT_CHARS_PER_WORK_STEP = 100
UNDECLARED = {"type": "string"}
CREDENTIALS_WITHHELD = "這個步驟的主機和工具的憑證主機不同，未送出憑證"
def _tool_name(workflow_id: str) -> str:
    from app.services.openapi_parser import OpenApiParser
    return OpenApiParser._generate_tool_name("WORKFLOW", "", f"workflow_{workflow_id}")
def _operation_view(endpoint: Dict[str, Any]) -> Dict[str, Any]:
    keys = (
        "method", "full_url", "path", "base_url", "param_locations", "param_styles", "body_content_type",
        "auth_type", "auth_config", "headers", "operation_id", "parameters_schema",
    )
    return {key: copy.deepcopy(endpoint.get(key)) for key in keys}
async def _load_sources(root: Dict[str, Any], base: str, default_base_url: Optional[str], warnings: List[str]):
    from app.services.openapi_parser import OpenApiParser
    sources: Dict[str, Dict[str, Any]] = {}
    descriptions = root.get("sourceDescriptions") or []
    if len(descriptions) > MAX_OPENAPI_EXTERNAL_DOCUMENTS:
        raise SafeClientError(f"Arazzo 的 sourceDescriptions 超過 {MAX_OPENAPI_EXTERNAL_DOCUMENTS} 個")
    for source in descriptions:
        if not isinstance(source, dict) or not isinstance(source.get("name"), str) or not isinstance(source.get("url"), str):
            warnings.append("sourceDescriptions 有缺少 name 或 url 的項目，已略過")
            continue
        name, kind = source["name"], source.get("type", "openapi")
        url = join_uri(base, source["url"])
        entry = {"name": name, "type": kind, "url": url, "endpoints": [], "by_id": {}, "by_path": {}}
        sources[name] = entry
        if kind != "openapi":
            warnings.append(f"來源 {name} 的類型 {kind} 不支援（只支援 openapi），引用它的步驟會失敗")
            continue
        if not is_remote_uri(url):
            warnings.append(f"來源 {name} 的位址 {source['url']} 是相對位址，請改以 Arazzo 文件的網址匯入")
            continue
        try:
            document, fetched_url, size = await load_source(url, f"Arazzo 來源 {name}")
            parsed = await OpenApiParser.parse_document(
                document, fetched_url, size, default_base_url, MAX_OPENAPI_EXPANDED_CHARS // len(descriptions)
            )
        except SafeClientError as e:
            warnings.append(f"來源 {name} 無法載入：{e}")
            continue
        warnings.extend(f"來源 {name}：{w}" for w in parsed["warnings"])
        for endpoint in parsed["endpoints"]:
            entry["endpoints"].append(endpoint)
            if endpoint.get("operation_id"):
                entry["by_id"][endpoint["operation_id"]] = endpoint
            entry["by_path"][(endpoint["path"], endpoint["method"].lower())] = endpoint
    return sources
def _find_operation(step: Dict[str, Any], sources: Dict[str, Dict[str, Any]]) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    if isinstance(step.get("operationId"), str):
        ref = step["operationId"]
        match = re.match(r"^\$sourceDescriptions\.([^.]+)\.(.+)$", ref)
        candidates = [sources[match.group(1)]] if match and match.group(1) in sources else list(sources.values())
        operation_id = match.group(2) if match else ref
        found = [s["by_id"][operation_id] for s in candidates if operation_id in s["by_id"]]
        if len(found) == 1:
            return found[0], None
        return None, f"找不到 operationId {ref}" if not found else f"operationId {ref} 在多個來源中重複，請加上 $sourceDescriptions 前綴"
    if isinstance(step.get("operationPath"), str):
        ref = step["operationPath"]
        match = re.match(r"^\{\$sourceDescriptions\.([^.}]+)\.url\}#(.+)$", ref)
        if not match or match.group(1) not in sources:
            return None, f"operationPath {ref} 的格式不支援"
        parts = decode_pointer(match.group(2))
        if len(parts) != 3 or parts[0] != "paths":
            return None, f"operationPath {ref} 必須指向 /paths/<路徑>/<方法>"
        endpoint = sources[match.group(1)]["by_path"].get((parts[1], parts[2].lower()))
        return (endpoint, None) if endpoint else (None, f"找不到 operationPath {ref}")
    return None, "步驟沒有 operationId、operationPath 或 workflowId"
def _criterion_kind(criterion: Any) -> Any:
    kind = criterion.get("type", "simple") if isinstance(criterion, dict) else None
    return kind.get("type") if isinstance(kind, dict) else kind
def _criteria_warnings(where: str, owners: List[Any], work: Budget) -> List[str]:
    warnings: List[str] = []
    for owner in owners:
        criteria = owner.get("successCriteria", owner.get("criteria")) if isinstance(owner, dict) else None
        for criterion in criteria if isinstance(criteria, list) else []:
            kind = _criterion_kind(criterion)
            if kind == "xpath":
                warnings.append(f"{where} 使用 XPath 條件，不支援，該條件一律視為失敗")
            elif kind == "regex":
                try:
                    LinearRegex(EMBEDDED_PATTERN.sub("x", str(criterion.get("condition"))), work.spend)
                except UnsupportedRegex as e:
                    outcome = "執行到這個條件時工作流程會失敗" if isinstance(e, RegexTooLarge) else "一律視為失敗"
                    warnings.append(f"{where} 的條件無法使用，{outcome}：{e}")
    return warnings
def _compile_workflows(
    root: Dict[str, Any], sources: Dict[str, Dict[str, Any]], warnings: List[str], budget: Budget
) -> Dict[str, Dict[str, Any]]:
    declared = [wf for wf in root.get("workflows") or [] if isinstance(wf, dict)]
    if len(declared) > MAX_ARAZZO_WORKFLOWS:
        raise SafeClientError(f"Arazzo 的工作流程超過 {MAX_ARAZZO_WORKFLOWS} 個")
    if sum(len(wf.get("steps") or []) for wf in declared) > MAX_ARAZZO_STEPS:
        raise SafeClientError(f"Arazzo 的步驟合計超過 {MAX_ARAZZO_STEPS} 個")
    work = Budget(MAX_ARAZZO_WORK, SafeClientError, "Arazzo 文件的條件過於複雜")
    workflows: Dict[str, Dict[str, Any]] = {}
    ids = {wf.get("workflowId") for wf in root.get("workflows") or [] if isinstance(wf, dict)}
    for wf in root.get("workflows") or []:
        if not isinstance(wf, dict) or not isinstance(wf.get("workflowId"), str):
            warnings.append("workflows 有缺少 workflowId 的項目，已略過")
            continue
        steps = []
        for step in wf.get("steps") or []:
            if not isinstance(step, dict) or not isinstance(step.get("stepId"), str):
                warnings.append(f"工作流程 {wf['workflowId']} 有缺少 stepId 的步驟，已略過")
                continue
            compiled = {k: copy.deepcopy(step.get(k)) for k in ("stepId", "description", "parameters", "requestBody", "successCriteria", "onSuccess", "onFailure", "outputs", "timeout")}
            if isinstance(step.get("workflowId"), str):
                target = step["workflowId"]
                if target not in ids:
                    warnings.append(f"步驟 {wf['workflowId']}.{step['stepId']} 引用的工作流程 {target} 不在本文件中，執行時會失敗")
                compiled["workflowId"] = target
            elif step.get("channelPath") or step.get("action"):
                warnings.append(f"步驟 {wf['workflowId']}.{step['stepId']} 是 AsyncAPI 訊息步驟，不支援")
                compiled["error"] = "AsyncAPI 步驟不支援"
            else:
                endpoint, error = _find_operation(step, sources)
                if error:
                    warnings.append(f"步驟 {wf['workflowId']}.{step['stepId']}：{error}")
                    compiled["error"] = error
                else:
                    budget.spend_value(endpoint)
                    compiled["operation"] = _operation_view(endpoint)
            warnings.extend(_criteria_warnings(
                f"步驟 {wf['workflowId']}.{step['stepId']}", [step, *(step.get("onSuccess") or []), *(step.get("onFailure") or [])], work
            ))
            steps.append(compiled)
        for key in ("successActions", "failureActions"):
            warnings.extend(_criteria_warnings(f"工作流程 {wf['workflowId']}.{key}", wf.get(key) or [], work))
        workflows[wf["workflowId"]] = {
            "workflowId": wf["workflowId"],
            "summary": wf.get("summary"),
            "description": wf.get("description"),
            "inputs": copy.deepcopy(wf.get("inputs") or {"type": "object", "properties": {}}),
            "dependsOn": [d for d in wf.get("dependsOn") or [] if isinstance(d, str)],
            "parameters": copy.deepcopy(wf.get("parameters") or []),
            "successActions": copy.deepcopy(wf.get("successActions") or []),
            "failureActions": copy.deepcopy(wf.get("failureActions") or []),
            "outputs": copy.deepcopy(wf.get("outputs") or {}),
            "steps": steps,
        }
    components = root.get("components") if isinstance(root.get("components"), dict) else {}
    for key in ("successActions", "failureActions"):
        if isinstance(components.get(key), dict):
            warnings.extend(_criteria_warnings(f"可重用的 {key}", list(components[key].values()), work))
    return workflows
def _resolved(raw: Any, kind: str, components: Dict[str, Any]) -> Any:
    if isinstance(raw, dict) and isinstance(raw.get("reference"), str):
        match = re.match(rf"^\$components\.{kind}\.(.+)$", raw["reference"])
        target = (components.get(kind) or {}).get(match.group(1)) if match else None
        if not isinstance(target, dict):
            raise WorkflowError(f"找不到可重用物件 {raw['reference']}")
        if kind == "parameters" and "value" in raw:
            return {**{key: target[key] for key in ("name", "in") if key in target}, "value": raw["value"]}
        return target
    return raw
def _reachable_operations(workflows: Dict[str, Dict[str, Any]], components: Dict[str, Any], workflow_id: str) -> Tuple[List[Dict[str, Any]], bool]:
    operations: List[Dict[str, Any]] = []
    seen = set()
    complete = True
    def visit_actions(raw_actions: Any, kind: str) -> None:
        nonlocal complete
        for raw in raw_actions or []:
            try:
                action = _resolved(raw, kind, components)
            except WorkflowError:
                complete = False
                continue
            if isinstance(action, dict) and action.get("workflowId"):
                visit(action["workflowId"])
    def visit(current: Any) -> None:
        nonlocal complete
        if not isinstance(current, str) or current not in workflows:
            complete = False
            return
        if current in seen:
            return
        seen.add(current)
        workflow = workflows[current]
        for dependency in workflow["dependsOn"]:
            visit(dependency)
        for step in workflow["steps"]:
            if step.get("operation"):
                operations.append(step["operation"])
            elif step.get("workflowId"):
                visit(step["workflowId"])
            visit_actions(step.get("onSuccess"), "successActions")
            visit_actions(step.get("onFailure"), "failureActions")
        visit_actions(workflow["successActions"], "successActions")
        visit_actions(workflow["failureActions"], "failureActions")
    visit(workflow_id)
    return operations, complete
def has_outdated_targets(workflow_definition: Optional[str]) -> bool:
    if not workflow_definition:
        return False
    try:
        return any("://" not in target for target in json.loads(workflow_definition)["step_targets"])
    except (ValueError, KeyError, TypeError):
        return True
def _needs_credentials(operation: Dict[str, Any]) -> bool:
    return operation.get("auth_type") not in (None, "none") or bool(operation.get("headers"))
def _input_declarations(inputs: Any, base: str, docs: SpecDocuments) -> Dict[str, Any]:
    found: Dict[str, List[Any]] = {}
    seen = set()
    pending = [(inputs, base)]
    while pending:
        node, base = pending.pop()
        if not isinstance(node, dict):
            continue
        if isinstance(node.get("$ref"), str) and join_uri(base, node["$ref"]) not in seen:
            seen.add(join_uri(base, node["$ref"]))
            try:
                pending.append(docs.resolve(node["$ref"], base))
            except (KeyError, IndexError, ValueError, TypeError):
                pass
        if isinstance(node.get("allOf"), list):
            pending.extend((part, base) for part in node["allOf"])
        if isinstance(node.get("properties"), dict):
            for name, declaration in node["properties"].items():
                found.setdefault(name, []).append(declaration)
    return {name: items[0] if len(items) == 1 else {"allOf": items} for name, items in found.items()}
async def parse_arazzo(root: Dict[str, Any], url: Optional[str], default_base_url: Optional[str]) -> bytes:
    version = str(root.get("arazzo", "")).strip()
    if not ARAZZO_VERSION_PATTERN.match(version):
        raise SafeClientError(f"不支援 Arazzo {version or '（未標示版本）'}，目前支援 1.0、1.1")
    base = document_base(root, url)
    warnings: List[str] = []
    sources = await _load_sources(root, base, default_base_url, warnings)
    return await run_in_parser_process(json_document, _document_result, root, url, version, base, sources, warnings)
def _document_result(
    root: Dict[str, Any], url: Optional[str], version: str, base: str, sources: Dict[str, Dict[str, Any]], warnings: List[str]
) -> Dict[str, Any]:
    from app.services.openapi_parser import drop_unusable_names, listed_warnings
    from app.services.openapi_schema import SchemaNormalizer
    docs = SpecDocuments(root=root, root_uri=base, retrieval_url=url, expanded_chars=MAX_OPENAPI_EXPANDED_CHARS)
    docs.register(base, root)
    workflows = _compile_workflows(root, sources, warnings, docs.budget)
    components = root.get("components") or {}
    raw_inputs = {workflow_id: wf["inputs"] for workflow_id, wf in workflows.items()}
    for wf in workflows.values():
        wf["inputs"] = {"type": "object", "properties": _input_declarations(wf["inputs"], base, docs)}
    definition_chars = json_chars([workflows, components], docs.budget.left)
    label = f"arazzo_{'.'.join(version.split('.')[:2])}"
    endpoints = []
    for workflow_id, wf in workflows.items():
        normalizer = SchemaNormalizer(docs, True, True)
        inputs_schema = normalizer.normalize(raw_inputs[workflow_id], base)
        if inputs_schema.get("type") != "object":
            inputs_schema = {"type": "object", "properties": {}}
        inputs_schema.setdefault("properties", {})
        inputs_schema.setdefault("required", [])
        docs.budget.spend(definition_chars)
        operations, complete = _reachable_operations(workflows, components, workflow_id)
        auth_types = {(op["auth_type"], json.dumps(op["auth_config"], sort_keys=True)) for op in operations}
        wf_warnings = [w for w in warnings if f"{workflow_id}." in w] + drop_unusable_names(inputs_schema)
        if len(auth_types) > 1:
            wf_warnings.append("步驟使用不同的驗證方式，工作流程只能套用一組憑證（第一個需要驗證的步驟的驗證方式）")
        own_operations = [s["operation"] for s in wf["steps"] if s.get("operation")] or operations
        first = next(filter(_needs_credentials, own_operations + operations), own_operations[0] if own_operations else None)
        origins = {url_origin(op["full_url"]) or op["full_url"]: None for op in operations}
        if len(origins) > 1:
            wf_warnings.append(f"步驟會呼叫多個主機（{'、'.join(origins)}），工具的標頭與驗證只會送到 {url_origin(first['full_url']) or first['full_url']}")
        targets = list(dict.fromkeys(f"{op['method']} {url_origin(op['full_url']) or op['full_url']}" for op in operations))
        summary = wf.get("summary") or workflow_id
        description = f"{wf.get('description') or summary}（Arazzo 工作流程，{len(wf['steps'])} 個步驟）"
        name = _tool_name(workflow_id)
        methods = {t.split(" ", 1)[0] for t in targets}
        definition = {
            "arazzo_version": version,
            "self": base,
            "workflow_id": workflow_id,
            "workflows": workflows,
            "components": components,
            "source_urls": {n: s["url"] for n, s in sources.items()},
            "step_targets": targets,
        }
        endpoints.append({
            "kind": "workflow",
            "name": name,
            "display_name": str(summary).split("\n")[0][:60],
            "description": description,
            "long_description": description,
            "method": "WORKFLOW",
            "path": "",
            "base_url": first["base_url"] if first else "",
            "full_url": first["full_url"] if first else (url or ""),
            "has_body": False,
            "body_content_type": "application/json",
            "auth_type": first["auth_type"] if first else "none",
            "auth_config": first["auth_config"] if first else {},
            "headers": first["headers"] if first else {},
            "param_locations": {},
            "param_styles": {},
            "parameters_schema": inputs_schema,
            "function_definition": {"type": "function", "function": {"name": name, "description": description, "parameters": inputs_schema}},
            "workflow_definition": definition,
            "requires_approval": any(m not in SAFE_HTTP_METHODS for m in methods) or not methods or not complete,
            "steps_count": len(wf["steps"]),
            "step_targets": targets,
            "tags": [],
            "deprecated": False,
            "spec_version": label,
            "warnings": listed_warnings(wf_warnings),
        })
    info = root.get("info") if isinstance(root.get("info"), dict) else {}
    return {
        "kind": "arazzo",
        "version": label,
        "spec_version": version,
        "title": info.get("title", "未命名工作流程"),
        "description": info.get("description") or info.get("summary") or "",
        "base_url": "",
        "endpoints_count": len(endpoints),
        "endpoints": endpoints,
        "warnings": listed_warnings([w for w in warnings if not any(f"{wid}." in w for wid in workflows)]),
    }
class WorkflowError(Exception):
    pass
class WorkflowLimit(Exception):
    pass
class _Tokens:
    PATTERN = re.compile(
        r"\s*(?:(?P<expr>\$[A-Za-z][\w.\-]*(?:#[^\s()\[\]=!<>&|]*)?)|(?P<num>-?\d+(?:\.\d+)?)|(?P<str>'(?:[^']|'')*')"
        r"|(?P<op>==|!=|<=|>=|&&|\|\||[<>!()\[\].])|(?P<word>[A-Za-z_][\w-]*))"
    )
    def __init__(self, text: str):
        self.items: List[Tuple[str, str]] = []
        pos = 0
        text = text.strip()
        while pos < len(text):
            m = self.PATTERN.match(text, pos)
            if not m or m.end() == pos:
                raise WorkflowError(f"條件語法錯誤：{text}")
            kind = m.lastgroup
            self.items.append((kind, m.group(kind)))
            pos = m.end()
        self.i = 0
    def peek(self) -> Tuple[str, str]:
        return self.items[self.i] if self.i < len(self.items) else ("end", "")
    def take(self) -> Tuple[str, str]:
        tok = self.peek()
        self.i += 1
        return tok
def _tool_state(tool_id: int) -> Optional[Tuple[bool, Any]]:
    with database.SessionLocal() as db:
        row = db.query(CustomApiTool.is_enabled, CustomApiTool.updated_at).filter(CustomApiTool.id == tool_id).first()
    return (bool(row.is_enabled), row.updated_at) if row else None
class _Run:
    def __init__(self, tool_dict: Dict[str, Any], tool_name: str):
        self.tool = tool_dict
        self.tool_name = tool_name
        self.definition = tool_dict["workflow_definition"]
        self.workflows = self.definition.get("workflows") or {}
        self.components = self.definition.get("components") or {}
        self.deadline = time.monotonic() + MAX_ARAZZO_WORKFLOW_SECONDS
        self.step_runs = 0
        self.produced = Budget(MAX_ARAZZO_VALUE_CHARS, WorkflowLimit, "工作流程處理的資料量超過上限")
        self.work = Budget(MAX_ARAZZO_WORK, WorkflowLimit, "工作流程的條件與選擇器運算量超過上限")
        self.trace: List[Dict[str, Any]] = []
        self.results: Dict[str, Dict[str, Any]] = {}
    def check_budget(self) -> None:
        self.step_runs += 1
        if self.step_runs > MAX_ARAZZO_STEP_RUNS:
            raise WorkflowError(f"執行步驟數超過 {MAX_ARAZZO_STEP_RUNS} 次上限，可能是 goto 或 retry 形成迴圈")
        if time.monotonic() > self.deadline:
            raise WorkflowError(f"工作流程超過 {int(MAX_ARAZZO_WORKFLOW_SECONDS)} 秒上限")
    async def require_unchanged_tool(self) -> None:
        if self.tool.get("id") is None:
            return
        if await asyncio.to_thread(_tool_state, self.tool["id"]) != (bool(self.tool["is_enabled"]), self.tool["updated_at"]):
            raise WorkflowError("這個工具在執行途中被停用、修改或刪除，已停止執行")
    def expression(self, expr: str, scope: Dict[str, Any]) -> Any:
        head, _, pointer = expr.partition("#")
        parts = head[1:].split(".")
        exchange = scope.get("exchange") or {}
        root = parts[0]
        if root == "url":
            value = exchange.get("url")
        elif root == "method":
            value = exchange.get("method")
        elif root == "statusCode":
            value = exchange.get("status_code")
        elif root == "self":
            value = self.definition.get("self")
        elif root in ("request", "response") and len(parts) >= 2:
            side = exchange.get(root) or {}
            if parts[1] == "header" and len(parts) >= 3:
                value = (side.get("header") or {}).get(".".join(parts[2:]).lower())
            elif parts[1] in ("query", "path") and len(parts) >= 3:
                value = (side.get(parts[1]) or {}).get(".".join(parts[2:]))
            elif parts[1] in ("body", "payload"):
                value = side.get("body")
            else:
                value = None
        elif root == "inputs" and len(parts) >= 2:
            value = (scope.get("inputs") or {}).get(".".join(parts[1:]))
        elif root == "outputs" and len(parts) >= 2:
            value = (scope.get("outputs") or {}).get(".".join(parts[1:]))
        elif root == "steps" and len(parts) >= 4 and parts[2] == "outputs":
            value = ((scope.get("steps") or {}).get(parts[1]) or {}).get(".".join(parts[3:]))
        elif root == "workflows" and len(parts) >= 4 and parts[2] in ("inputs", "outputs"):
            value = (self.results.get(parts[1]) or {}).get(parts[2], {}).get(".".join(parts[3:]))
        elif root == "sourceDescriptions" and len(parts) >= 3:
            value = (self.definition.get("source_urls") or {}).get(parts[1]) if parts[2] == "url" else None
        elif root == "components" and len(parts) >= 3:
            value = (self.components.get(parts[1]) or {}).get(".".join(parts[2:]))
        else:
            raise WorkflowError(f"不支援的執行期運算式 {expr}")
        if pointer:
            if isinstance(value, str) and root in ("request", "response"):
                self.produced.spend(len(value))
                try:
                    value = json.loads(value)
                except ValueError:
                    return None
            try:
                value = walk_pointer(value, pointer)
            except (KeyError, IndexError, ValueError, TypeError):
                return None
        return value
    def counted(self, value: Any) -> Any:
        self.produced.spend_value(value)
        return value
    def embedded(self, raw: str, scope: Dict[str, Any], escape: Callable[[str], str]) -> str:
        return EMBEDDED_PATTERN.sub(lambda m: escape(scalar_text(self.counted(self.expression(m.group(1).strip(), scope)))), raw)
    def value(self, raw: Any, scope: Dict[str, Any]) -> Any:
        if isinstance(raw, str):
            if raw.startswith("$") and EXPRESSION_PATTERN.match(raw) and " " not in raw.strip():
                found = self.counted(self.expression(raw.strip(), scope))
                return _as_written(found) if raw.startswith("$components.") else found
            return self.embedded(raw, scope, str)
        if isinstance(raw, dict):
            if set(raw) >= {"context", "selector"}:
                return self.counted(self.select(raw, scope))
            return WrittenObject({k: self.value(v, scope) for k, v in raw.items()}, raw)
        if isinstance(raw, list):
            return [self.value(v, scope) for v in raw]
        return raw
    def select(self, selector: Dict[str, Any], scope: Dict[str, Any]) -> Any:
        context = self.value(selector["context"], scope)
        kind = selector.get("type", "jsonpath")
        kind = kind.get("type") if isinstance(kind, dict) else kind
        expression = str(selector["selector"])
        if kind == "jsonpointer":
            try:
                return walk_pointer(context, expression.lstrip("#"))
            except (KeyError, IndexError, ValueError, TypeError):
                return None
        if kind == "jsonpath":
            found = jsonpath.values(context, expression, self.work)
            return found[0] if len(found) == 1 else (found or None)
        raise WorkflowError(f"不支援 {kind} 選擇器")
    def criterion(self, criterion: Any, scope: Dict[str, Any]) -> bool:
        if not isinstance(criterion, dict) or not isinstance(criterion.get("condition"), str):
            return False
        kind = _criterion_kind(criterion)
        condition = criterion["condition"]
        try:
            if kind == "simple":
                return self.simple(condition, scope)
            context = self.value(criterion.get("context"), scope) if criterion.get("context") else None
            if context is None:
                return False
            condition = self.embedded(condition, scope, re.escape if kind == "regex" else str)
            if kind == "regex":
                text = scalar_text(context)[:MAX_REGEX_CONTEXT_CHARS]
                return LinearRegex(condition, self.work.spend).matches(text)
            if kind == "jsonpath":
                if isinstance(context, str):
                    context = json.loads(context)
                return len(jsonpath.query(context, condition, self.work)) > 0
            return False
        except (jsonpath.JsonPathLimit, RegexTooLarge) as e:
            raise WorkflowLimit(f"條件無法判斷：{e}") from e
        except (WorkflowError, SafeClientError, ValueError):
            return False
    def all_met(self, criteria: Any, scope: Dict[str, Any]) -> bool:
        return all(self.criterion(criterion, scope) for criterion in criteria or [])
    def outputs(self, expressions: Any, scope: Dict[str, Any]) -> Dict[str, Any]:
        return {name: self.value(expression, scope) for name, expression in (expressions or {}).items()}
    def simple(self, condition: str, scope: Dict[str, Any]) -> bool:
        tokens = _Tokens(condition)
        result = self._or(tokens, scope)
        if tokens.peek()[0] != "end":
            raise WorkflowError(f"條件語法錯誤：{condition}")
        return result is True
    def _or(self, t: _Tokens, scope) -> Any:
        left = self._and(t, scope)
        while t.peek() == ("op", "||"):
            t.take()
            right = self._and(t, scope)
            left = left is True or right is True
        return left
    def _and(self, t: _Tokens, scope) -> Any:
        left = self._not(t, scope)
        while t.peek() == ("op", "&&"):
            t.take()
            right = self._not(t, scope)
            left = left is True and right is True
        return left
    def _not(self, t: _Tokens, scope) -> Any:
        if t.peek() == ("op", "!"):
            t.take()
            return not (self._not(t, scope) is True)
        return self._compare(t, scope)
    def _compare(self, t: _Tokens, scope) -> Any:
        left = self._operand(t, scope)
        kind, text = t.peek()
        if kind == "op" and text in ("==", "!=", "<", "<=", ">", ">="):
            t.take()
            right = self._operand(t, scope)
            if isinstance(left, (dict, list)) and isinstance(right, (dict, list)) and (text not in ("==", "!=") or len(left) == len(right)):
                self.work.spend(json_chars(left, self.work.left * JSON_NODE_CHARS) // JSON_NODE_CHARS)
            return self._apply(text, left, right)
        return left
    @staticmethod
    def _apply(op: str, a: Any, b: Any) -> bool:
        if isinstance(a, str) and isinstance(b, (int, float)) and not isinstance(b, bool):
            try:
                a = float(a)
            except ValueError:
                return op == "!="
        if isinstance(b, str) and isinstance(a, (int, float)) and not isinstance(a, bool):
            try:
                b = float(b)
            except ValueError:
                return op == "!="
        if isinstance(a, str) and isinstance(b, str):
            a, b = a.lower(), b.lower()
        if op == "==":
            return a == b
        if op == "!=":
            return a != b
        if a is None or b is None or type(a) is bool or type(b) is bool:
            return False
        try:
            return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]
        except TypeError:
            return False
    def _operand(self, t: _Tokens, scope) -> Any:
        kind, text = t.take()
        if kind == "op" and text == "(":
            value = self._or(t, scope)
            if t.take() != ("op", ")"):
                raise WorkflowError("條件缺少右括號")
        elif kind == "expr":
            value = self.expression(text, scope)
        elif kind == "num":
            value = float(text) if "." in text else int(text)
        elif kind == "str":
            value = text[1:-1].replace("''", "'")
        elif kind == "word" and text in ("true", "false", "null"):
            value = {"true": True, "false": False, "null": None}[text]
        else:
            raise WorkflowError(f"條件語法錯誤，無法辨識 {text}")
        while t.peek() in (("op", "["), ("op", ".")):
            _, accessor = t.take()
            if accessor == "[":
                index_kind, index_text = t.take()
                if t.take() != ("op", "]"):
                    raise WorkflowError("條件的索引缺少右中括號")
                key: Any = int(index_text) if index_kind == "num" else index_text.strip("'")
            else:
                key = t.take()[1]
            try:
                value = value[key] if isinstance(value, (list, dict)) else None
            except (KeyError, IndexError, TypeError):
                value = None
        self.work.spend(1 + (len(value) // TEXT_CHARS_PER_WORK_STEP if isinstance(value, str) else 0))
        return value
    def parameters(self, workflow: Dict[str, Any], step: Dict[str, Any]) -> List[Dict[str, Any]]:
        merged: Dict[Tuple[str, str], Dict[str, Any]] = {}
        for raw in list(workflow.get("parameters") or []) + list(step.get("parameters") or []):
            param = self.reusable(raw, "parameters")
            if isinstance(param, dict) and isinstance(param.get("name"), str):
                merged[(param["name"], param.get("in", ""))] = param
        return list(merged.values())
    def reusable(self, raw: Any, kind: str) -> Any:
        return _resolved(raw, kind, self.components)
    def actions(self, workflow: Dict[str, Any], step: Dict[str, Any], success: bool) -> List[Dict[str, Any]]:
        step_actions = [self.reusable(a, "successActions" if success else "failureActions") for a in step.get("onSuccess" if success else "onFailure") or []]
        names = {a.get("name") for a in step_actions if isinstance(a, dict)}
        workflow_actions = [
            self.reusable(a, "successActions" if success else "failureActions")
            for a in workflow.get("successActions" if success else "failureActions") or []
        ]
        return [a for a in step_actions if isinstance(a, dict)] + [a for a in workflow_actions if isinstance(a, dict) and a.get("name") not in names]
    def named_values(self, parameters: List[Any], scope: Dict[str, Any]) -> Dict[str, Any]:
        return {p["name"]: self.value(p.get("value"), scope) for p in parameters if isinstance(p, dict) and p.get("name")}
    def step_request(self, step: Dict[str, Any], workflow: Dict[str, Any], scope: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        op = step["operation"]
        styles = copy.deepcopy(op.get("param_styles") or {})
        locations = copy.deepcopy(op.get("param_locations") or {})
        declared = dict((op.get("parameters_schema") or {}).get("properties") or {})
        arguments: Dict[str, Any] = {}
        by_name = {(spec.get("name"), spec.get("in")): arg for arg, spec in styles.items() if isinstance(spec, dict)}
        for param in self.parameters(workflow, step):
            location = param.get("in")
            value = self.value(param.get("value"), scope)
            arg = by_name.get((param["name"], location))
            if arg is None:
                arg = f"{location}:{param['name']}"
                styles[arg] = {"name": param["name"], "in": location}
                locations[arg] = location
                declared[arg] = {"type": "object", "properties": {}, "additionalProperties": False} if location == "querystring" else UNDECLARED
            if location == "querystring":
                declared[arg] = _with_written_fields(declared[arg], value)
            arguments[arg] = value
        content_type = op.get("body_content_type") or "application/json"
        body = step.get("requestBody")
        if isinstance(body, dict) and "payload" in body:
            payload = self.value(body["payload"], scope)
            replacements = body.get("replacements") or []
            if replacements:
                payload = copy.deepcopy(payload)
            for replacement in replacements:
                if isinstance(replacement, dict) and isinstance(replacement.get("target"), str):
                    payload = self.replace(payload, replacement, scope)
            content_type = body.get("contentType") or content_type
            body_schema: Dict[str, Any] = {"type": "object", "properties": {}}
            if (styles.get("$body") or {}).get("additional_properties"):
                body_schema["additionalProperties"] = True
            for arg in [a for a, spec in styles.items() if isinstance(spec, dict) and spec.get("in") == "body"]:
                spec = styles.pop(arg)
                locations.pop(arg, None)
                if spec.get("whole"):
                    body_schema = declared.get(arg, {})
                else:
                    body_schema["properties"][spec.get("name", arg)] = declared.get(arg, {})
            if media_family(content_type) != media_family(op.get("body_content_type") or "application/json"):
                body_schema = {}
            declared["request_body"] = _with_written_fields(body_schema, payload)
            styles["request_body"] = {"name": "request_body", "in": "body", "whole": True}
            locations["request_body"] = "body"
            arguments["request_body"] = payload
        return arguments, {
            "param_locations": locations,
            "param_styles": styles,
            "body_content_type": content_type,
            "parameters_schema": {"type": "object", "properties": {arg: declared.get(arg, {}) for arg in arguments}},
        }
    async def http_step(self, step: Dict[str, Any], workflow: Dict[str, Any], scope: Dict[str, Any]) -> Dict[str, Any]:
        from app.api.api_tools import execute_http_request
        op = step["operation"]
        arguments, request = await asyncio.to_thread(self.step_request, step, workflow, scope)
        timeout = self.tool.get("timeout") or 15
        if isinstance(step.get("timeout"), (int, float)) and step["timeout"] > 0:
            timeout = max(1, int(step["timeout"] / 1000))
        origin = url_origin(op["full_url"])
        trusted = origin is not None and origin == url_origin(self.tool.get("url"))
        step_tool = {
            **{key: self.tool.get(key) if trusted else None for key in ("headers", "auth_type", "auth_config")},
            "name": f"{self.tool_name}.{step['stepId']}",
            "method": op["method"],
            "url": op["full_url"],
            "base_url": "",
            "path": "",
            "timeout": timeout,
            **request,
        }
        result = await execute_http_request(step_tool, arguments, step_tool["name"], keep_exchange=True)
        exchange = result.get("exchange") or {}
        return {
            "status_code": result.get("status_code"),
            "is_success": result.get("is_success"),
            "url": result.get("url"),
            "method": op["method"],
            "error": result.get("error"),
            "note": CREDENTIALS_WITHHELD if not trusted and _needs_credentials(self.tool) else None,
            "request": {
                "header": exchange.get("request_headers") or {},
                "query": exchange.get("request_query") or {},
                "path": exchange.get("request_path") or {},
                "body": exchange.get("request_body"),
            },
            "response": {"header": exchange.get("response_headers") or {}, "body": result.get("data")},
        }
    def replace(self, payload: Any, replacement: Dict[str, Any], scope: Dict[str, Any]) -> Any:
        target = replacement["target"]
        value = copy.deepcopy(self.value(replacement.get("value"), scope))
        selector_type = replacement.get("targetSelectorType")
        selector_type = selector_type.get("type") if isinstance(selector_type, dict) else selector_type
        if selector_type == "jsonpath" or (selector_type is None and target.startswith("$")):
            nodes = jsonpath.query(payload, target, self.work)
            for node in nodes:
                if not node.location:
                    payload = value
                    continue
                parent = payload
                for key in node.location[:-1]:
                    parent = parent[key]
                parent[node.location[-1]] = copy.deepcopy(self.counted(value))
            return payload
        parts = decode_pointer(target.lstrip("#"))
        if not parts:
            return value
        payload = parent = _writable(payload)
        for key in parts[:-1]:
            child = _writable(parent[int(key)] if isinstance(parent, list) else parent.get(key, {}))
            _write(parent, key, child)
            parent = child
        _write(parent, parts[-1], value)
        return payload
    async def run_workflow(self, workflow_id: str, inputs: Dict[str, Any], depth: int) -> Dict[str, Any]:
        if depth > MAX_ARAZZO_NESTED_WORKFLOWS:
            raise WorkflowError(f"巢狀工作流程超過 {MAX_ARAZZO_NESTED_WORKFLOWS} 層")
        workflow = self.workflows.get(workflow_id)
        if workflow is None:
            raise WorkflowError(f"找不到工作流程 {workflow_id}")
        for dependency in workflow.get("dependsOn") or []:
            if dependency not in self.results:
                await self.run_workflow(dependency, {}, depth + 1)
        scope: Dict[str, Any] = {"inputs": inputs, "steps": {}, "outputs": {}}
        steps = workflow.get("steps") or []
        index_of = {s["stepId"]: i for i, s in enumerate(steps)}
        retries: Dict[str, int] = {}
        index = 0
        succeeded = True
        failure: Optional[str] = None
        while index < len(steps):
            step = steps[index]
            exchange, success, step_scope = await self.run_step(step, workflow, workflow_id, scope, depth)
            chosen = None
            for action in self.actions(workflow, step, success):
                if not await asyncio.to_thread(self.all_met, action.get("criteria"), step_scope):
                    continue
                if action.get("type") == "retry":
                    limit = action.get("retryLimit", 1)
                    if retries.get(step["stepId"], 0) >= (limit if isinstance(limit, int) else 1):
                        continue
                chosen = action
                break
            if success:
                if chosen and chosen.get("type") == "end":
                    break
                if chosen and chosen.get("type") == "goto":
                    index = await self.goto(chosen, index_of, scope, depth)
                    if index < 0:
                        break
                    continue
                index += 1
                continue
            if chosen is None or chosen.get("type") == "end":
                succeeded = False
                failure = f"步驟 {step['stepId']} 失敗（狀態碼 {exchange.get('status_code')}）"
                break
            if chosen.get("type") == "retry":
                retries[step["stepId"]] = retries.get(step["stepId"], 0) + 1
                wait = chosen.get("retryAfter", 0)
                header = (exchange.get("response") or {}).get("header", {}).get("retry-after")
                if isinstance(header, str) and header.strip().isdigit():
                    wait = int(header.strip())
                wait = min(max(float(wait or 0), 0.0), MAX_ARAZZO_RETRY_AFTER_SECONDS, max(self.deadline - time.monotonic(), 0.0))
                if wait:
                    await asyncio.sleep(wait)
                if chosen.get("stepId"):
                    if chosen["stepId"] not in index_of:
                        raise WorkflowError(f"retry 的步驟 {chosen['stepId']} 不存在")
                    await self.run_step(steps[index_of[chosen["stepId"]]], workflow, workflow_id, scope, depth)
                elif chosen.get("workflowId"):
                    await self.goto(chosen, index_of, scope, depth)
                continue
            index = await self.goto(chosen, index_of, scope, depth)
            if index < 0:
                break
        outputs = {}
        if succeeded:
            outputs = await asyncio.to_thread(self.outputs, workflow.get("outputs"), scope)
        self.results[workflow_id] = {"inputs": inputs, "outputs": outputs, "success": succeeded}
        return {"success": succeeded, "outputs": outputs, "error": failure}
    async def run_step(self, step: Dict[str, Any], workflow: Dict[str, Any], workflow_id: str, scope: Dict[str, Any], depth: int):
        self.check_budget()
        await self.require_unchanged_tool()
        if step.get("error"):
            raise WorkflowError(f"步驟 {step['stepId']} 無法執行：{step['error']}")
        if step.get("workflowId"):
            sub_inputs = await asyncio.to_thread(lambda: self.named_values(self.parameters({}, step), scope))
            sub = await self.run_workflow(step["workflowId"], sub_inputs, depth + 1)
            exchange = {"status_code": None, "response": {"body": sub.get("outputs")}, "request": {}, "is_success": sub["success"]}
        else:
            exchange = await self.http_step(step, workflow, scope)
        step_scope = {**scope, "exchange": exchange}
        criteria = step.get("successCriteria")
        success = await asyncio.to_thread(self.all_met, criteria, step_scope) if criteria else bool(exchange.get("is_success"))
        self.trace.append({
            "workflow": workflow_id, "step": step["stepId"], "status_code": exchange.get("status_code"),
            "success": success, "url": exchange.get("url"), "error": exchange.get("error"),
            **({"note": exchange["note"]} if exchange.get("note") else {}),
        })
        if success:
            scope["steps"][step["stepId"]] = await asyncio.to_thread(self.outputs, step.get("outputs"), step_scope)
        return exchange, success, step_scope
    async def goto(self, action: Dict[str, Any], index_of: Dict[str, int], scope: Dict[str, Any], depth: int) -> int:
        if action.get("stepId"):
            if action["stepId"] not in index_of:
                raise WorkflowError(f"goto 的步驟 {action['stepId']} 不存在")
            return index_of[action["stepId"]]
        if action.get("workflowId"):
            sub_inputs = await asyncio.to_thread(self.named_values, action.get("parameters") or [], scope)
            await self.run_workflow(action["workflowId"], sub_inputs, depth + 1)
            return -1
        raise WorkflowError("goto 動作缺少 stepId 或 workflowId")
def _as_written(value: Any) -> Any:
    if isinstance(value, dict):
        return WrittenObject({k: _as_written(v) for k, v in value.items()}, value)
    return [_as_written(v) for v in value] if isinstance(value, list) else value
def _writable(value: Any) -> Any:
    return WrittenObject(value, ()) if isinstance(value, dict) and not isinstance(value, WrittenObject) else value
def _write(parent: Any, key: str, value: Any) -> None:
    if isinstance(parent, list):
        parent[int(key)] = value
    elif isinstance(parent, dict):
        parent.write(key, value)
def _with_written_fields(schema: Dict[str, Any], value: Any) -> Dict[str, Any]:
    fields = schema.get("properties") or {}
    is_closed = schema.get("additionalProperties") is False or (fields and not schema.get("additionalProperties"))
    if not is_closed or not isinstance(value, WrittenObject):
        return schema
    return {**schema, "properties": {**dict.fromkeys(value.written, UNDECLARED), **fields}}
def _input_schema(raw: Any, declared: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(raw, dict) or "$ref" in raw:
        return declared
    options = [option for option in raw.get("anyOf") or raw.get("oneOf") or [] if option != {"type": "null"}]
    normalized_is_exact = declared.get("type") == "object" or (len(options) < 2 and not isinstance(raw.get("type"), list))
    return declared if normalized_is_exact and '"$ref"' in json.dumps(raw) else raw
def _check_inputs(declared: Dict[str, Any], original: Dict[str, Any], arguments: Dict[str, Any]) -> None:
    undeclared = [name for name in arguments if name not in declared]
    if undeclared:
        raise ValueError(f"未宣告的參數 {', '.join(undeclared)}")
    for name, value in arguments.items():
        if name in original:
            reject_undeclared_fields(name, value, _input_schema(original[name], declared[name]), {})
        else:
            reject_undeclared_names(name, value, declared[name])
async def run_workflow(tool_dict: Dict[str, Any], arguments: Dict[str, Any], tool_name: str) -> Dict[str, Any]:
    started = time.time()
    run = _Run(tool_dict, tool_name)
    workflow_id = run.definition.get("workflow_id")
    declared = (tool_dict.get("parameters_schema") or {}).get("properties") or {}
    original = ((run.workflows.get(workflow_id) or {}).get("inputs") or {}).get("properties") or {}
    try:
        _check_inputs(declared, original, arguments or {})
    except ValueError as e:
        return {"status_code": 400, "is_success": False, "duration_seconds": 0.0, "error": f"工具參數無效：{e}"}
    try:
        result = await asyncio.wait_for(run.run_workflow(workflow_id, dict(arguments or {}), 0), timeout=MAX_ARAZZO_WORKFLOW_SECONDS + 5)
    except asyncio.TimeoutError:
        result = {"success": False, "outputs": {}, "error": f"工作流程超過 {int(MAX_ARAZZO_WORKFLOW_SECONDS)} 秒上限"}
    except (WorkflowError, WorkflowLimit, SafeClientError) as e:
        result = {"success": False, "outputs": {}, "error": str(e)}
    except RecursionError:
        result = {"success": False, "outputs": {}, "error": "工作流程的資料巢狀層數過深"}
    response: Dict[str, Any] = {
        "status_code": 200 if result["success"] else 502,
        "is_success": result["success"],
        "duration_seconds": round(time.time() - started, 3),
        "workflow": workflow_id,
        "outputs": result["outputs"],
        "steps": run.trace,
    }
    if result.get("error"):
        response["error"] = result["error"]
    return response