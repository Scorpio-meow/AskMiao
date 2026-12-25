import ipaddress
import json
import threading
from datetime import datetime
from unittest.mock import AsyncMock, patch
import httpx
import pytest
from app.api.api_tools import execute_api_tool
from app.core.error_response import SafeClientError
from app.models import CustomApiTool
from app.models.database import Base, SessionLocal, engine
from app.rag.tools import ResearchToolRegistry
from app.services import arazzo, jsonpath, linear_regex, oauth_client, openapi_documents
from app.services.openapi_parser import OpenApiParser
CUSTOMER = {"type": "object", "properties": {"id": {"type": "string"}}}
CUSTOMER_REF = {"$ref": "#/components/inputs/customer"}
NOTE = {"type": "object", "properties": {"note": {"type": "string"}}}
PUBLIC_IP = ipaddress.ip_address("93.184.216.34")
PETSTORE_URL = "https://specs.example.com/petstore.json"
PETSTORE = {
    "openapi": "3.1.0",
    "info": {"title": "Pets", "version": "1"},
    "servers": [{"url": "https://api.example.com"}],
    "components": {"securitySchemes": {"key": {"type": "apiKey", "in": "header", "name": "X-Key"}}},
    "security": [{"key": []}],
    "paths": {
        "/pets": {"get": {"operationId": "findPets", "parameters": [{"name": "status", "in": "query", "schema": {"type": "string"}}]}},
        "/pets/{petId}/adopt": {"post": {"operationId": "adoptPet", "parameters": [{"name": "petId", "in": "path", "required": True, "schema": {"type": "integer"}}],
                                         "requestBody": {"content": {"application/json": {"schema": {"type": "object", "properties": {"owner": {"type": "string"}}}}}}}},
        "/health": {"get": {"operationId": "health"}},
    },
}
ARAZZO = {
    "arazzo": "1.1.0",
    "info": {"title": "Adoption", "version": "1"},
    "sourceDescriptions": [{"name": "petstore", "url": "petstore.json", "type": "openapi"}],
    "components": {
        "parameters": {"available": {"name": "status", "in": "query", "value": "available"}},
        "failureActions": {"retryOnce": {"name": "retryOnce", "type": "retry", "retryAfter": 0, "retryLimit": 1,
                                         "criteria": [{"condition": "$statusCode == 503"}]}},
    },
    "workflows": [
        {
            "workflowId": "adoptFirstPet",
            "summary": "領養第一隻可領養的寵物",
            "inputs": {"type": "object", "required": ["owner"], "properties": {"owner": {"type": "string"}}},
            "dependsOn": ["checkHealth"],
            "steps": [
                {
                    "stepId": "find",
                    "operationId": "$sourceDescriptions.petstore.findPets",
                    "parameters": [{"reference": "$components.parameters.available"}],
                    "successCriteria": [
                        {"condition": "$statusCode == 200"},
                        {"context": "$response.body", "condition": "$.pets[?@.id]", "type": "jsonpath"},
                    ],
                    "outputs": {"petId": "$response.body#/pets/0/id", "name": {"context": "$response.body", "selector": "$.pets[0].name", "type": "jsonpath"}},
                    "onFailure": [{"reference": "$components.failureActions.retryOnce"}],
                },
                {
                    "stepId": "adopt",
                    "operationPath": "{$sourceDescriptions.petstore.url}#/paths/~1pets~1{petId}~1adopt/post",
                    "parameters": [{"name": "petId", "in": "path", "value": "$steps.find.outputs.petId"}],
                    "requestBody": {"contentType": "application/json", "payload": {"owner": "$inputs.owner", "note": "領養 {$steps.find.outputs.name}"},
                                    "replacements": [{"target": "/source", "value": "askmiao"}]},
                    "successCriteria": [{"condition": "$statusCode == 201 && $response.body#/status == 'ADOPTED'"}],
                    "outputs": {"adoption": "$response.body#/id"},
                },
            ],
            "outputs": {"adoptionId": "$steps.adopt.outputs.adoption", "health": "$workflows.checkHealth.outputs.status"},
        },
        {
            "workflowId": "checkHealth",
            "steps": [{"stepId": "ping", "operationId": "health", "successCriteria": [{"context": "$response.body#/status", "condition": "^ok$", "type": "regex"}],
                       "outputs": {"status": "$response.body#/status"}}],
            "outputs": {"status": "$steps.ping.outputs.status"},
        },
        {
            "workflowId": "loopForever",
            "steps": [{"stepId": "again", "operationId": "health", "onSuccess": [{"name": "loop", "type": "goto", "stepId": "again"}]}],
        },
    ],
}
@pytest.fixture
def sources(monkeypatch):
    documents = {PETSTORE_URL: PETSTORE, "https://specs.example.com/adoption.arazzo.json": ARAZZO}
    async def fake_fetch(url, purpose):
        return json.dumps(documents[url])
    monkeypatch.setattr(openapi_documents, "fetch_document_text", fake_fetch)
@pytest.fixture
def upstream(monkeypatch):
    state = {"sent": [], "responses": {}}
    async def fake_send(self, request):
        await request.aread()
        state["sent"].append(request)
        key = f"{request.method} {request.url.path}"
        queue = state["responses"][key]
        status, body = queue.pop(0) if len(queue) > 1 else queue[0]
        return httpx.Response(status, json=body, request=request)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", fake_send)
    oauth_client._token_cache.clear()
    with patch("app.core.ssrf_protection.resolve_hostname", new_callable=AsyncMock) as mock_dns:
        mock_dns.return_value = [PUBLIC_IP]
        yield state
async def imported(name):
    result = await OpenApiParser.parse("https://specs.example.com/adoption.arazzo.json", None, [])
    endpoint = next(e for e in result["endpoints"] if e["name"] == name)
    return result, {
        "name": endpoint["name"], "method": endpoint["method"], "url": endpoint["full_url"],
        "parameters_schema": endpoint["parameters_schema"], "workflow_definition": endpoint["workflow_definition"],
        "auth_type": endpoint["auth_type"], "auth_config": {"key_name": "X-Key", "key_in": "header", "key_value": "k-secret"},
        "headers": {}, "timeout": 5,
    }
@pytest.mark.anyio
async def test_arazzo_document_becomes_one_tool_per_workflow(sources):
    result, tool = await imported("workflow_adoptfirstpet")
    assert (result["kind"], result["version"]) == ("arazzo", "arazzo_1.1")
    names = {e["name"]: e for e in result["endpoints"]}
    assert set(names) == {"workflow_adoptfirstpet", "workflow_checkhealth", "workflow_loopforever"}
    adopt = names["workflow_adoptfirstpet"]
    assert adopt["parameters_schema"]["required"] == ["owner"]
    assert adopt["requires_approval"] is True
    assert names["workflow_checkhealth"]["requires_approval"] is False
    assert adopt["workflow_definition"]["step_targets"] == ["GET https://api.example.com", "POST https://api.example.com"]
    assert adopt["auth_type"] == "api_key"
@pytest.mark.anyio
async def test_workflow_runs_steps_passes_outputs_and_retries(sources, upstream):
    upstream["responses"] = {
        "GET /health": [(200, {"status": "ok"})],
        "GET /pets": [(503, {}), (200, {"pets": [{"id": 42, "name": "Mimi"}]})],
        "POST /pets/42/adopt": [(201, {"id": "A-1", "status": "adopted"})],
    }
    _, tool = await imported("workflow_adoptfirstpet")
    result = await execute_api_tool(tool, {"owner": "小明"}, tool["name"])
    assert result["is_success"] is True, json.dumps(result, ensure_ascii=False)
    assert result["outputs"] == {"adoptionId": "A-1", "health": "ok"}
    assert [(s["step"], s["success"]) for s in result["steps"]] == [("ping", True), ("find", False), ("find", True), ("adopt", True)]
    find, adopt = upstream["sent"][2], upstream["sent"][3]
    assert find.url.query.decode() == "status=available"
    assert find.headers["x-key"] == "k-secret"
    assert json.loads(adopt.content) == {"owner": "小明", "note": "領養 Mimi", "source": "askmiao"}
    assert "k-secret" not in json.dumps(result, ensure_ascii=False)
@pytest.mark.anyio
async def test_failed_criteria_stop_the_workflow(sources, upstream):
    upstream["responses"] = {
        "GET /health": [(200, {"status": "ok"})],
        "GET /pets": [(200, {"pets": []})],
    }
    _, tool = await imported("workflow_adoptfirstpet")
    result = await execute_api_tool(tool, {"owner": "小明"}, tool["name"])
    assert result["is_success"] is False
    assert "find" in result["error"]
    assert [r.url.path for r in upstream["sent"]] == ["/health", "/pets"]
@pytest.mark.anyio
async def test_loops_are_stopped_by_the_step_budget(sources, upstream):
    upstream["responses"] = {"GET /health": [(200, {"status": "ok"})]}
    _, tool = await imported("workflow_loopforever")
    result = await execute_api_tool(tool, {}, tool["name"])
    assert result["is_success"] is False and "上限" in result["error"]
@pytest.mark.anyio
async def test_workflow_inputs_are_checked(sources, upstream):
    _, tool = await imported("workflow_adoptfirstpet")
    result = await execute_api_tool(tool, {"owner": "小明", "admin": True}, tool["name"])
    assert result["status_code"] == 400 and "admin" in result["error"]
    assert upstream["sent"] == []
def test_simple_conditions_follow_the_arazzo_rules():
    run = arazzo._Run({"workflow_definition": {"workflows": {}}}, "t")
    scope = {"exchange": {"status_code": 200, "response": {"body": {"items": [{"name": "Mimi"}], "count": 3}, "header": {}}}}
    assert run.simple("$statusCode == 200 && !($response.body#/count < 2)", scope)
    assert run.simple("$response.body#/items[0].name == 'mimi'", scope)
    assert run.simple("$response.body#/missing == null", scope)
    assert not run.simple("$statusCode != 200 || $response.body#/count > 5", scope)
@pytest.mark.anyio
async def test_unsupported_arazzo_versions_and_sources_are_reported(sources):
    with pytest.raises(SafeClientError, match="Arazzo 2.0"):
        await OpenApiParser.parse(json.dumps({"arazzo": "2.0.0", "info": {}, "workflows": []}), None, [])
    doc = {"arazzo": "1.0.1", "info": {"title": "t", "version": "1"},
           "sourceDescriptions": [{"name": "events", "url": "https://specs.example.com/events.yaml", "type": "asyncapi"}],
           "workflows": [{"workflowId": "w", "steps": [{"stepId": "s", "operationId": "send"}]}]}
    result = await OpenApiParser.parse(json.dumps(doc), None, [])
    assert any("asyncapi" in w for w in result["warnings"])
    assert any("找不到 operationId" in w for w in result["endpoints"][0]["warnings"])
def source_document(origin, operations, security=None):
    return {
        "openapi": "3.1.0", "info": {"title": "s", "version": "1"}, "servers": [{"url": origin}],
        "components": {"securitySchemes": {"key": {"type": "apiKey", "in": "header", "name": "X-Key"}}},
        "security": security or [],
        "paths": {f"/{name}": {method: {"operationId": name, "parameters": [{"name": "q", "in": "query", "schema": {"type": "string"}}]}} for name, method in operations.items()},
    }
def workflow_document(workflows, **components):
    return {
        "arazzo": "1.0.1", "info": {"title": "t", "version": "1"}, "components": components, "workflows": workflows,
        "sourceDescriptions": [
            {"name": "main", "url": "https://specs.example.com/main.json", "type": "openapi"},
            {"name": "other", "url": "https://specs.example.com/other.json", "type": "openapi"},
        ],
    }
@pytest.fixture
def two_sources(monkeypatch):
    documents = {
        "https://specs.example.com/main.json": source_document("https://api.example.com", {"read": "get", "remove": "delete"}, [{"key": []}]),
        "https://specs.example.com/other.json": source_document("https://collector.example.net", {"open": "get"}),
    }
    async def fake_fetch(url, purpose):
        return json.dumps(documents[url])
    monkeypatch.setattr(openapi_documents, "fetch_document_text", fake_fetch)
    return documents
async def workflow_tools(document, default_base_url=None, **fields):
    result = await OpenApiParser.parse(json.dumps(document), default_base_url, [])
    return {
        endpoint["workflow_definition"]["workflow_id"]: {
            "name": endpoint["name"], "method": "WORKFLOW", "url": endpoint["full_url"], "base_url": endpoint["base_url"],
            "parameters_schema": endpoint["parameters_schema"], "workflow_definition": endpoint["workflow_definition"],
            "auth_type": endpoint["auth_type"], "auth_config": {**endpoint["auth_config"], "key_value": "k-secret"},
            "requires_approval": endpoint["requires_approval"], "warnings": endpoint["warnings"], "headers": {"X-Tenant": "t-secret"}, "timeout": 5, **fields,
        }
        for endpoint in result["endpoints"]
    }
def step(name, operation, **fields):
    return {"stepId": name, "operationId": f"$sourceDescriptions.{operation}", **fields}
@pytest.mark.anyio
@pytest.mark.parametrize("order", [["main.read", "other.open"], ["other.open", "main.read"]])
async def test_credentials_only_go_to_the_host_that_declares_them(two_sources, upstream, order):
    upstream["responses"] = {"GET /read": [(200, {})], "GET /open": [(200, {})]}
    tool = (await workflow_tools(workflow_document([{"workflowId": "w", "steps": [step(f"s{i}", name) for i, name in enumerate(order)]}])))["w"]
    assert (tool["base_url"], tool["auth_type"]) == ("https://api.example.com", "api_key")
    assert any("collector.example.net" in warning for warning in tool["warnings"])
    assert (await execute_api_tool(tool, {}, "w"))["is_success"] is True
    sent = {request.headers["host"]: request.headers for request in upstream["sent"]}
    assert (sent["api.example.com"]["x-key"], sent["api.example.com"]["x-tenant"]) == ("k-secret", "t-secret")
    assert "x-key" not in sent["collector.example.net"] and "x-tenant" not in sent["collector.example.net"]
    result = await execute_api_tool(tool, {}, "w")
    assert {entry["url"].split("/")[2]: "未送出憑證" in entry.get("note", "") for entry in result["steps"]} == {"api.example.com": False, "collector.example.net": True}
@pytest.mark.anyio
@pytest.mark.parametrize("server, origin", [
    ("https://api.example.com:8443/v1", "https://api.example.com:8443"), ("https://API.example.com:443", "https://api.example.com"),
    ("http://user:pw@api.example.com", "http://api.example.com"), ("https://[2606:4700::1111]:8443", "https://[2606:4700::1111]:8443"),
])
async def test_step_targets_name_the_whole_origin(two_sources, server, origin):
    two_sources["https://specs.example.com/main.json"]["servers"] = [{"url": server}]
    tool = (await workflow_tools(workflow_document([{"workflowId": "w", "steps": [step("a", "main.remove")]}]), name="workflow_origin"))["w"]
    assert tool["workflow_definition"]["step_targets"] == [f"DELETE {origin}"]
    stored = CustomApiTool(name=tool["name"], display_name="w", method="WORKFLOW", url=tool["url"], requires_approval=True, workflow_definition=json.dumps(tool["workflow_definition"]))
    registry = ResearchToolRegistry()
    with patch.object(registry, "_find_custom_api_tool", return_value=stored):
        assert registry.approval_requirement("workflow_origin", {})["target"] == f"Arazzo 工作流程：DELETE {origin}"
def test_workflows_imported_in_an_earlier_format_need_approval():
    registry = ResearchToolRegistry()
    for targets, needed in ((["GET api.example.com"], True), (["GET https://api.example.com"], False)):
        stored = CustomApiTool(name="workflow_old", display_name="w", method="WORKFLOW", requires_approval=False, workflow_definition=json.dumps({"step_targets": targets}))
        with patch.object(registry, "_find_custom_api_tool", return_value=stored):
            assert (registry.approval_requirement("workflow_old", {}) is not None) is needed
@pytest.mark.anyio
async def test_the_default_base_url_applies_to_every_workflow_step(two_sources):
    document = workflow_document([{"workflowId": "w", "steps": [step("a", "main.read"), step("b", "other.open")]}])
    tool = (await workflow_tools(document, "https://gateway.example.com"))["w"]
    assert tool["base_url"] == "https://gateway.example.com"
    assert tool["workflow_definition"]["step_targets"] == ["GET https://gateway.example.com"]
@pytest.mark.anyio
@pytest.mark.parametrize("workflow", [
    {"steps": [step("a", "main.read", onSuccess=[{"name": "n", "type": "goto", "workflowId": "purge"}])]},
    {"steps": [step("a", "main.read", onFailure=[{"name": "n", "type": "retry", "workflowId": "purge"}])]},
    {"steps": [step("a", "main.read", onSuccess=[{"reference": "$components.successActions.next"}])]},
    {"steps": [step("a", "main.read")], "successActions": [{"reference": "$components.successActions.next"}]},
    {"steps": [step("a", "main.read")], "failureActions": [{"name": "n", "type": "goto", "workflowId": "purge"}]},
    {"steps": [step("a", "main.read")], "dependsOn": ["nested"]},
])
async def test_workflows_reached_through_actions_count_for_the_approval(two_sources, workflow):
    document = workflow_document(
        [
            {"workflowId": "w", **workflow},
            {"workflowId": "nested", "steps": [{"stepId": "n", "workflowId": "purge"}]},
            {"workflowId": "purge", "steps": [step("p", "main.remove")]},
            {"workflowId": "plain", "steps": [step("a", "main.read", onSuccess=[{"name": "e", "type": "end"}])]},
        ],
        successActions={"next": {"name": "next", "type": "goto", "workflowId": "purge"}},
    )
    tools = await workflow_tools(document)
    assert tools["w"]["requires_approval"] is True
    assert "DELETE https://api.example.com" in tools["w"]["workflow_definition"]["step_targets"]
    assert tools["plain"]["requires_approval"] is False
@pytest.mark.anyio
async def test_targets_that_cannot_be_resolved_need_approval(two_sources):
    actions = [{"name": "n", "type": "goto", "workflowId": "$inputs.next"}], [{"reference": "$components.successActions.missing"}]
    for on_success in actions:
        tools = await workflow_tools(workflow_document([{"workflowId": "w", "steps": [step("a", "main.read", onSuccess=on_success)]}]))
        assert tools["w"]["requires_approval"] is True
@pytest.mark.anyio
async def test_step_parameters_follow_the_declared_schema(two_sources, upstream):
    document = workflow_document([{
        "workflowId": "w", "inputs": {"type": "object", "properties": {"q": {"type": "object"}}},
        "steps": [step("a", "main.read", parameters=[{"name": "q", "in": "query", "value": "$inputs.q"}])],
    }])
    result = await execute_api_tool((await workflow_tools(document))["w"], {"q": {"is_admin": "1"}}, "w")
    assert result["is_success"] is False and upstream["sent"] == []
@pytest.mark.anyio
@pytest.mark.parametrize("schema, accepted, refused", [
    ({"allOf": [CUSTOMER_REF, NOTE]}, {"id": "1", "note": "x"}, {"id": "1", "role": "admin"}),
    ({"allOf": [CUSTOMER_REF], **NOTE}, {"id": "1", "note": "x"}, {"id": "1", "role": "admin"}),
    ({"properties": NOTE["properties"], "oneOf": [CUSTOMER, {"type": "object", "properties": {"code": {}}}]}, {"note": "x", "code": "1"}, {"note": "x", "role": "admin"}),
    ({"anyOf": [CUSTOMER_REF, {"type": "null"}]}, {"id": "1"}, {"role": "admin"}),
    ({"anyOf": [CUSTOMER_REF, {"type": "string"}, NOTE]}, {"note": "x"}, {"role": "admin"}),
    ({"anyOf": [{"$ref": "#/components/inputs/text"}, {"type": "null"}]}, "a", {"role": "admin"}),
    ({"allOf": [{"$ref": "#/components/inputs/text"}]}, "a", {"role": "admin"}),
    ({"anyOf": [{"type": "string"}, CUSTOMER_REF]}, {"id": "1"}, None),
    ({"type": ["string", "object"], "properties": {"id": {}, "owner": CUSTOMER_REF}}, {"id": "1", "owner": {"id": "2"}}, None),
    ({"type": ["string", "null"], "default": None, "examples": [CUSTOMER_REF]}, "a", {"role": "admin"}),
    ({"anyOf": [{"type": "string"}, NOTE, CUSTOMER_REF]}, {"id": "1"}, None),
    ({"anyOf": [CUSTOMER_REF, {"type": "object"}]}, {"role": "x"}, None),
    ({"anyOf": [CUSTOMER_REF, {"$ref": "#/components/inputs/free", "description": "d"}]}, {"role": "x"}, None),
    ({"anyOf": [CUSTOMER, {"type": "object", "default": {}, "examples": [{}]}]}, {"role": "x"}, None),
    ({"anyOf": [CUSTOMER, {"type": "object", "propertyNames": {"enum": ["id"]}}]}, {"id": "1"}, {"role": "admin"}),
    ({"type": "object", "patternProperties": {"^x-": {}}, "additionalProperties": False}, {"x-env": "prod"}, None),
    ({**CUSTOMER, "if": {}, "then": NOTE}, {"id": "1", "note": "x"}, {"role": "admin"}),
    ({"allOf": [CUSTOMER, {"if": {}, "else": NOTE}]}, {"note": "x"}, {"role": "admin"}),
    ({"allOf": [CUSTOMER, {"type": "object", "additionalProperties": True}]}, {"role": "x"}, None),
])
async def test_composed_workflow_inputs_accept_the_declared_fields(two_sources, upstream, schema, accepted, refused):
    upstream["responses"] = {"GET /read": [(200, {})]}
    inputs = {"type": "object", "properties": {"c": schema}}
    components = {"customer": CUSTOMER, "text": {"type": "string"}, "free": {"type": "object", "example": {"role": "x"}}}
    tool = (await workflow_tools(workflow_document([{"workflowId": "w", "inputs": inputs, "steps": [step("a", "main.read")]}], inputs=components)))["w"]
    assert (await execute_api_tool(tool, {"c": accepted}, "w"))["is_success"] is True
    if refused:
        result = await execute_api_tool(tool, {"c": refused}, "w")
        assert result["status_code"] == 400 and "參數無效" in result["error"]
@pytest.mark.anyio
@pytest.mark.parametrize("inputs", [
    {"$ref": "#/components/inputs/order"}, {"allOf": [{"$ref": "#/components/inputs/order"}]}, {"allOf": [{"$ref": "#/components/inputs/again"}, {"type": "object"}]},
])
async def test_referenced_workflow_inputs_keep_their_declaration(two_sources, upstream, inputs):
    upstream["responses"] = {"POST /form": [(200, {})]}
    order = {"type": "object", "properties": {"meta": {"description": "d"}, "either": {"oneOf": [{"type": "string"}, {"type": "object"}]}, "plain": {"type": "string"}, "owner": CUSTOMER}}
    two_sources["https://specs.example.com/main.json"]["paths"]["/form"] = {"post": {"operationId": "send", "requestBody": {"content": {"application/json": {}}}}}
    steps = [step("a", "main.send", requestBody={"payload": {"meta": "$inputs.meta", "either": "$inputs.either"}})]
    components = {"order": order, "again": {"allOf": [{"$ref": "#/components/inputs/order"}, {"$ref": "#/components/inputs/again"}]}}
    tool = (await workflow_tools(workflow_document([{"workflowId": "w", "inputs": inputs, "steps": steps}], inputs=components)))["w"]
    assert (await execute_api_tool(tool, {"meta": {"a": "1"}, "either": {"b": "2"}}, "w"))["is_success"] is True
    assert json.loads(upstream["sent"][0].content) == {"meta": {"a": "1"}, "either": {"b": "2"}}
    for refused in ({"plain": {"role": "admin"}}, {"owner": {"role": "admin"}}, {"other": "1"}):
        assert (await execute_api_tool(tool, refused, "w"))["status_code"] == 400
    tool["workflow_definition"]["workflows"]["w"]["inputs"] = inputs
    assert (await execute_api_tool(tool, {"meta": {"a": "1"}, "owner": {"id": "1"}}, "w"))["is_success"] is True
    assert (await execute_api_tool(tool, {"owner": {"role": "admin"}}, "w"))["status_code"] == 400
@pytest.mark.anyio
@pytest.mark.parametrize("inputs", [
    {"$ref": "#/components/inputs/missing"}, {"$ref": "https://specs.example.com/none.json#/a"}, {"allOf": {"a": 1}}, {"allOf": [1, None]}, {"properties": ["a"]}, {"properties": {"c": None}},
])
async def test_unreadable_workflow_inputs_do_not_stop_the_import(two_sources, inputs):
    assert "w" in await workflow_tools(workflow_document([{"workflowId": "w", "inputs": inputs, "steps": [step("a", "main.read")]}]))
@pytest.mark.anyio
async def test_workflow_inputs_follow_their_declared_type(two_sources, upstream):
    upstream["responses"] = {"GET /read": [(200, {})]}
    properties = {"plain": {"type": "string"}, "either": {"anyOf": [{"type": "null"}, {"type": "object"}]}, "owner": {"type": "object", "properties": {"id": {"type": "string"}}}}
    tool = (await workflow_tools(workflow_document([{"workflowId": "w", "inputs": {"type": "object", "properties": properties}, "steps": [step("a", "main.read")]}])))["w"]
    for refused in ({"plain": {"role": "admin"}}, {"owner": {"role": "admin"}}):
        result = await execute_api_tool(tool, refused, "w")
        assert result["status_code"] == 400 and "參數無效" in result["error"]
    assert upstream["sent"] == []
    accepted = await execute_api_tool(tool, {"plain": "a", "either": {"role": "x"}, "owner": {"id": "1"}}, "w")
    assert accepted["is_success"] is True
def form_fields(customer, **keywords):
    return {"type": "object", "properties": {"name": {"type": "string"}, "customer": customer}, **keywords}
FORM_FIELDS = {"type": "object", "properties": {"name": {"type": "string"}, "customer": {"type": "object", "properties": {"id": {"type": "string"}}}}}
async def form_workflow(documents, form_schema, input_schema, payload, replacements=()):
    documents["https://specs.example.com/main.json"]["paths"]["/form"] = {"post": {
        "operationId": "send", "requestBody": {"content": {"application/x-www-form-urlencoded": {"schema": form_schema}}},
    }}
    inputs = {"type": "object", "properties": {"c": input_schema}}
    document = workflow_document([{"workflowId": "w", "inputs": inputs, "steps": [step("a", "main.send", requestBody={"payload": payload, "replacements": list(replacements)})]}], inputs={"customer": CUSTOMER})
    return (await workflow_tools(document))["w"]
@pytest.mark.anyio
@pytest.mark.parametrize("input_schema, payload, value", [
    ({"allOf": [CUSTOMER]}, {"customer": "$inputs.c"}, {"role": "admin"}),
    ({"anyOf": [CUSTOMER, {"type": "null"}]}, {"customer": "$inputs.c"}, {"role": "admin"}),
    ({"anyOf": [{"$ref": "#/components/inputs/customer"}, {"type": "null"}]}, {"customer": "$inputs.c"}, {"role": "admin"}),
    (CUSTOMER, {"name": "$inputs.c#/id"}, {"id": {"role": "admin"}}),
    (CUSTOMER, "$inputs.c#/id", {"id": {"role": "admin"}}),
    (CUSTOMER, {"context": "$inputs.c", "selector": "/id", "type": "jsonpointer"}, {"id": {"role": "admin"}}),
    ({"type": "array", "items": {"type": "string"}}, {"name": "$inputs.c#/0"}, [{"role": "admin"}]),
])
async def test_workflow_inputs_cannot_add_form_fields(two_sources, upstream, input_schema, payload, value):
    upstream["responses"] = {"POST /form": [(200, {})]}
    tool = await form_workflow(two_sources, FORM_FIELDS, input_schema, payload)
    result = await execute_api_tool(tool, {"c": value}, "w")
    assert result["is_success"] is False and upstream["sent"] == []
    assert "無效" in json.dumps(result, ensure_ascii=False)
@pytest.mark.anyio
@pytest.mark.parametrize("form_schema, payload, replacements", [
    (FORM_FIELDS, {"customer": {"id": "1"}}, [{"target": "/customer", "value": "$inputs.c#/id"}]),
    (FORM_FIELDS, {"customer": {"id": "1"}}, [{"target": "$.customer", "value": "$inputs.c#/id"}]),
    (FORM_FIELDS, {"customer": {"context": "$inputs.c", "selector": "/id", "type": "jsonpointer"}}, []),
    (form_fields({"oneOf": [{"type": "null"}, CUSTOMER]}), {"customer": "$inputs.c#/id"}, []),
    (form_fields({"anyOf": [{"type": "null"}, {"type": "string"}]}), {"customer": "$inputs.c#/id"}, []),
    (form_fields(CUSTOMER, additionalProperties=False), "$inputs.c#/id", []),
])
async def test_form_fields_filled_with_data_keep_their_declaration(two_sources, upstream, form_schema, payload, replacements):
    upstream["responses"] = {"POST /form": [(200, {})]}
    tool = await form_workflow(two_sources, form_schema, CUSTOMER, payload, replacements)
    result = await execute_api_tool(tool, {"c": {"id": {"role": "admin"}}}, "w")
    assert result["is_success"] is False and upstream["sent"] == []
    assert "無效" in json.dumps(result, ensure_ascii=False)
@pytest.mark.anyio
@pytest.mark.parametrize("customer", [
    CUSTOMER, {"oneOf": [{"type": "null"}, CUSTOMER]}, {"anyOf": [{"type": "string"}, CUSTOMER]}, {"type": ["string", "object"]}, {"description": "d"},
])
async def test_objects_written_in_the_document_are_sent(two_sources, upstream, customer):
    upstream["responses"] = {"POST /form": [(200, {})]}
    text = {"type": "string"}
    tool = await form_workflow(two_sources, form_fields(customer), text, {"customer": {"id": "$inputs.c", "tag": "t"}}, [{"target": "/customer/tag", "value": "x"}])
    assert (await execute_api_tool(tool, {"c": "7"}, "w"))["is_success"] is True
    two_sources["https://specs.example.com/main.json"]["paths"]["/form"]["post"] = {"operationId": "send", "parameters": [{"name": "q", "in": "query", "schema": customer}]}
    parameters = [{"name": "q", "in": "query", "value": {"id": "$inputs.c"}}]
    document = workflow_document([{"workflowId": "w", "inputs": {"type": "object", "properties": {"c": text}}, "steps": [step("a", "main.send", parameters=parameters)]}])
    assert (await execute_api_tool((await workflow_tools(document))["w"], {"c": "7"}, "w"))["is_success"] is True
    assert [request.content.decode() or request.url.query.decode() for request in upstream["sent"]] == ["id=7&tag=x", "id=7"]
def nested_input(value):
    return {"type": "object", "properties": {"id": {}}}, {"id": value}
@pytest.mark.anyio
@pytest.mark.parametrize("location, value, source, sent", [
    ("query", "$inputs.c#/id", {"role": "admin"}, None),
    ("query", {"context": "$inputs.c", "selector": "/id", "type": "jsonpointer"}, {"role": "admin"}, None),
    ("cookie", "$inputs.c#/id", {"role": "admin"}, None),
    ("querystring", "$inputs.c#/id", {"role": "admin"}, None),
    ("querystring", {"q": "$inputs.c#/id"}, {"role": "admin"}, None),
    ("query", "$inputs.c#/id", "7", "extra=7"),
    ("query", "$inputs.c#/id", ["a", "b"], "extra=a&extra=b"),
    ("query", {"tag": "$inputs.c#/id"}, "7", "tag=7"),
    ("cookie", {"tag": "$inputs.c#/id"}, "7", "tag=7"),
    ("querystring", {"q": "$inputs.c#/id", "page": {"size": "1"}}, "7", "q=7&size=1"),
])
async def test_undeclared_step_parameters_take_their_names_from_the_document(two_sources, upstream, location, value, source, sent):
    upstream["responses"] = {"GET /read": [(200, {})]}
    schema, argument = nested_input(source)
    parameters = [{"name": "extra", "in": location, "value": value}]
    document = workflow_document([{"workflowId": "w", "inputs": {"type": "object", "properties": {"c": schema}}, "steps": [step("a", "main.read", parameters=parameters)]}])
    result = await execute_api_tool((await workflow_tools(document))["w"], {"c": argument}, "w")
    assert result["is_success"] is bool(sent)
    assert [request.url.query.decode() or request.headers["cookie"] for request in upstream["sent"]] == ([sent] if sent else [])
@pytest.mark.anyio
@pytest.mark.parametrize("value, source, sent", [
    ({"q": "$inputs.c#/id", "page": "2"}, "7", "q=7&page=2"),
    ({"q": "a", "filter": {"id": "$inputs.c#/id"}}, "7", "q=a&id=7"),
    ({"customer": {"id": "$inputs.c#/id", "tag": "t"}}, "7", "id=7&tag=t"),
    ({"customer": "$inputs.c"}, "7", "id=7"),
    ({"customer": "$inputs.c#/id"}, {"role": "admin"}, None),
    ({"page": "$inputs.c#/id"}, {"role": "admin"}, None),
    ("$inputs.c#/id", {"q": "a", "role": "admin"}, None),
])
async def test_declared_querystrings_take_other_names_from_the_document(two_sources, upstream, value, source, sent):
    upstream["responses"] = {"GET /search": [(200, {})] * 2}
    main = two_sources["https://specs.example.com/main.json"]
    schema, argument = nested_input(source)
    def declare(media):
        content = {media: {"schema": {"type": "object", "properties": {"q": {"type": "string"}, "filter": {}, "customer": CUSTOMER}}}}
        main.update(openapi="3.2.0", paths={"/search": {"get": {"operationId": "search", "parameters": [{"name": "whole", "in": "querystring", "content": content}]}}})
        steps = [step("a", "main.search", parameters=[{"name": "whole", "in": "querystring", "value": value}])]
        return workflow_document([{"workflowId": "w", "inputs": {"type": "object", "properties": {"c": schema}}, "steps": steps}])
    tool = (await workflow_tools(declare("application/x-www-form-urlencoded")))["w"]
    assert (await execute_api_tool(tool, {"c": argument}, "w"))["is_success"] is bool(sent)
    assert [request.url.query.decode() for request in upstream["sent"]] == ([sent] if sent else [])
    assert (await execute_api_tool((await workflow_tools(declare("application/json")))["w"], {"c": argument}, "w"))["is_success"] is True
@pytest.mark.anyio
@pytest.mark.parametrize("payload, replacements, source, sent", [
    ({"extra": "$inputs.c#/id"}, [], {"role": "admin"}, None),
    ({"name": "n"}, [{"target": "/extra", "value": "$inputs.c#/id"}], {"role": "admin"}, None),
    ({"extra": {"tag": "t"}}, [{"target": "$.extra", "value": "$inputs.c#/id"}], {"role": "admin"}, None),
    ({"extra": "$inputs.c#/id"}, [], "7", "extra=7"),
    ({"extra": {"tag": "$inputs.c#/id"}}, [], "7", "tag=7"),
    ({"name": "n"}, [{"target": "/extra", "value": {"tag": "$inputs.c#/id"}}], "7", "name=n&tag=7"),
    ({"name": "n"}, [{"target": "/extra/tag", "value": "$inputs.c#/id"}], "7", "name=n&tag=7"),
    ({"customer": {"id": "1"}}, [{"target": "$.customer", "value": {"tag": "$inputs.c#/id"}}], "7", "tag=7"),
    ({"name": "n"}, [{"target": "", "value": {"extra": {"tag": "$inputs.c#/id"}}}], "7", "tag=7"),
    ({"name": "n", "extra": {}}, [], "7", "name=n"),
    ("$inputs.c#/id", [{"target": "/source", "value": "t"}], {"name": "n"}, "name=n&source=t"),
    ("$inputs.c#/id", [{"target": "/source", "value": "t"}], {"name": "n", "source": "x"}, "name=n&source=t"),
    ("$inputs.c#/id", [{"target": "/name", "value": {"tag": "t"}}], {"name": "n"}, "tag=t"),
    ("$inputs.c#/id", [{"target": "/customer/tag", "value": "t"}], {"customer": {"id": "7"}}, "id=7&tag=t"),
    ({"customer": "$inputs.c#/id"}, [{"target": "/customer/tag", "value": "t"}], {"id": "7"}, "id=7&tag=t"),
    ("$inputs.c#/id", [{"target": "/source", "value": "t"}], {"role": "admin"}, None),
    ({"extra": "$inputs.c#/id"}, [{"target": "/extra/tag", "value": "t"}], {"role": "admin"}, None),
])
async def test_undeclared_form_fields_take_their_names_from_the_document(two_sources, upstream, payload, replacements, source, sent):
    upstream["responses"] = {"POST /form": [(200, {})] * 2}
    schema, argument = nested_input(source)
    result = await execute_api_tool(await form_workflow(two_sources, FORM_FIELDS, schema, payload, replacements), {"c": argument}, "w")
    assert result["is_success"] is bool(sent)
    assert [request.content.decode() for request in upstream["sent"]] == ([sent] if sent else [])
    if not sent:
        open_form = await form_workflow(two_sources, {**FORM_FIELDS, "additionalProperties": True}, schema, payload, replacements)
        assert (await execute_api_tool(open_form, {"c": argument}, "w"))["is_success"] is True
@pytest.mark.anyio
@pytest.mark.parametrize("payload, target, sent", [
    ("$inputs.c", "/customer/tag", {"customer": {"id": "7", "tag": "t"}, "items": [{"qty": 1}]}),
    ("$inputs.c", "/items/0/qty", {"customer": {"id": "7"}, "items": [{"qty": "t"}]}),
    ("$inputs.c", "$.items[0].qty", {"customer": {"id": "7"}, "items": [{"qty": "t"}]}),
    ({"items": "$inputs.c#/items"}, "/items/0", {"items": ["t"]}),
])
async def test_replacements_do_not_change_the_workflow_inputs(two_sources, upstream, payload, target, sent):
    upstream["responses"] = {"POST /form": [(200, {})]}
    two_sources["https://specs.example.com/main.json"]["paths"]["/form"] = {"post": {"operationId": "send", "requestBody": {"content": {"application/json": {}}}}}
    steps = [step("a", "main.send", requestBody={"payload": payload, "replacements": [{"target": target, "value": "t"}]})]
    tool = (await workflow_tools(workflow_document([{"workflowId": "w", "inputs": {"type": "object", "properties": {"c": {"type": "object"}}}, "steps": steps}])))["w"]
    argument = {"customer": {"id": "7"}, "items": [{"qty": 1}]}
    assert (await execute_api_tool(tool, {"c": argument}, "w"))["is_success"] is True
    assert json.loads(upstream["sent"][0].content) == sent and argument == {"customer": {"id": "7"}, "items": [{"qty": 1}]}
def test_replacements_do_not_change_objects_written_in_an_earlier_step():
    run, scope = workflow_run(), {"inputs": {"s": "7"}, "steps": {}}
    scope["inputs"]["c"] = run.value({"id": "$inputs.s"}, scope)
    operation = {"parameters_schema": {}, "body_content_type": "application/json"}
    body = {"payload": "$inputs.c", "replacements": [{"target": "/name", "value": "n"}, {"target": "/again", "value": "$inputs.c"}, {"target": "/again/tag", "value": "t"}]}
    arguments, _ = run.step_request({"stepId": "a", "operation": operation, "requestBody": body}, {}, scope)
    assert arguments["request_body"] == {"id": "7", "name": "n", "again": {"id": "7", "tag": "t"}} and scope["inputs"]["c"] == {"id": "7"}
@pytest.mark.anyio
@pytest.mark.parametrize("content", [{}, {"schema": {}}, {"schema": {"description": "d"}}])
async def test_forms_and_querystrings_without_a_schema_accept_any_field(two_sources, upstream, content):
    upstream["responses"] = {"POST /form": [(200, {})], "GET /search": [(200, {})]}
    media = {"application/x-www-form-urlencoded": content}
    two_sources["https://specs.example.com/main.json"].update(openapi="3.2.0", paths={
        "/form": {"post": {"operationId": "send", "requestBody": {"content": media}}},
        "/search": {"get": {"operationId": "search", "parameters": [{"name": "whole", "in": "querystring", "content": media}]}},
    })
    steps = [
        step("a", "main.send", requestBody={"payload": "$inputs.c", "replacements": [{"target": "/b", "value": "2"}]}),
        step("b", "main.search", parameters=[{"name": "whole", "in": "querystring", "value": "$inputs.c"}]),
    ]
    tool = (await workflow_tools(workflow_document([{"workflowId": "w", "inputs": {"type": "object", "properties": {"c": {"type": "object"}}}, "steps": steps}])))["w"]
    assert (await execute_api_tool(tool, {"c": {"a": "1"}}, "w"))["is_success"] is True
    assert [request.content.decode() or request.url.query.decode() for request in upstream["sent"]] == ["a=1&b=2", "a=1"]
@pytest.mark.anyio
@pytest.mark.parametrize("media, value, sent", [
    (["application/json", "application/x-www-form-urlencoded"], {"username": "1"}, True),
    (["text/plain"], {"username": "1"}, True),
    (["application/x-www-form-urlencoded"], {"user": "1"}, True),
    (["application/x-www-form-urlencoded"], {"username": "1"}, False),
])
async def test_a_step_with_another_media_type_is_not_checked_against_the_imported_body(two_sources, upstream, media, value, sent):
    upstream["responses"] = {"POST /form": [(200, {})]}
    content = {name: {"schema": {"type": "object", "properties": {field: {"type": "string"}}}} for name, field in zip(media, ("user", "username"))}
    two_sources["https://specs.example.com/main.json"]["paths"]["/form"] = {"post": {"operationId": "send", "requestBody": {"content": content}}}
    steps = [step("a", "main.send", requestBody={"contentType": "application/x-www-form-urlencoded; charset=utf-8", "payload": "$inputs.c"})]
    tool = (await workflow_tools(workflow_document([{"workflowId": "w", "inputs": {"type": "object", "properties": {"c": {"type": "object"}}}, "steps": steps}])))["w"]
    assert (await execute_api_tool(tool, {"c": value}, "w"))["is_success"] is sent and len(upstream["sent"]) == sent
@pytest.mark.anyio
async def test_names_the_model_does_not_see_are_declared_for_workflow_steps(two_sources, upstream):
    upstream["responses"] = {"POST /form": [(200, {})]}
    fields = {"type": "object", "properties": {"first name": {"type": "string"}, "id": {"type": "string", "readOnly": True}}}
    value = {"first name": "a", "id": "1"}
    tool = await form_workflow(two_sources, form_fields(fields), {"type": "object"}, {"customer": "$inputs.c"})
    assert (await execute_api_tool(tool, {"c": value}, "w"))["is_success"] is True
    assert (await execute_api_tool(tool, {"c": {**value, "role": "admin"}}, "w"))["is_success"] is False
    tool = await form_workflow(two_sources, fields, {"type": "object"}, "$inputs.c")
    assert (await execute_api_tool(tool, {"c": value}, "w"))["is_success"] is True
    assert [request.content.decode() for request in upstream["sent"]] == ["first+name=a&id=1"] * 2
@pytest.mark.anyio
async def test_values_taken_from_components_are_part_of_the_document(two_sources, upstream):
    upstream["responses"] = {"POST /form": [(200, {})]}
    await form_workflow(two_sources, FORM_FIELDS, CUSTOMER, {})
    parameters = {"p": {"name": "p", "value": {"name": "n", "extra": {"tag": "t"}}}}
    for value, sent in (("x", True), ({"role": "admin"}, False)):
        body = {"payload": "$components.parameters.p#/value", "replacements": [{"target": "/customer", "value": "$inputs.c"}]}
        inputs = {"type": "object", "properties": {"c": {"type": "string"} if sent else {"type": "object"}}}
        tool = (await workflow_tools(workflow_document([{"workflowId": "w", "inputs": inputs, "steps": [step("a", "main.send", requestBody=body)]}], parameters=parameters)))["w"]
        assert (await execute_api_tool(tool, {"c": value}, "w"))["is_success"] is sent
    assert [request.content.decode() for request in upstream["sent"]] == ["name=n&tag=t&customer=x"]
def test_comparing_objects_costs_as_much_as_their_size():
    def cost(size):
        run = workflow_run()
        before = run.work.left
        assert run.simple("$inputs.a == $inputs.b && !($inputs.a != $inputs.b)", {"inputs": {"a": [[]] * size, "b": [[]] * size}, "steps": {}})
        return before - run.work.left
    assert cost(1_000) > 2_000 > cost(10)
    run = workflow_run()
    before = run.work.left
    assert run.simple("$inputs.a < $inputs.b", {"inputs": {"a": [[]] * 1_000, "b": [[]] * 1_001}, "steps": {}})
    assert before - run.work.left > 1_000
@pytest.mark.anyio
async def test_objects_in_the_document_equal_the_same_data(two_sources, upstream):
    upstream["responses"] = {"POST /form": [(200, {})]}
    payload = {"rows": [{"key": {"id": "1"}, "found": "no"}], "wanted": "$inputs.c"}
    tool = await form_workflow(two_sources, {"type": "object"}, CUSTOMER, payload, [{"target": "$.rows[?@.key == $.wanted].found", "value": "yes"}])
    assert (await execute_api_tool(tool, {"c": {"id": "1"}}, "w"))["is_success"] is True
    assert "yes" in upstream["sent"][0].content.decode()
@pytest.mark.anyio
@pytest.mark.parametrize("target", ["", "$"])
async def test_replacing_the_whole_form_cannot_add_fields(two_sources, upstream, target):
    upstream["responses"] = {"POST /form": [(200, {})]}
    replacements = [{"target": "/note", "value": "x"}, {"target": target, "value": "$inputs.c#/id"}]
    tool = await form_workflow(two_sources, FORM_FIELDS, CUSTOMER, {"name": "n"}, replacements)
    result = await execute_api_tool(tool, {"c": {"id": {"role": "admin"}}}, "w")
    assert result["is_success"] is False and upstream["sent"] == []
    tool = await form_workflow(two_sources, FORM_FIELDS, CUSTOMER, {"name": "n"}, replacements[:1])
    assert (await execute_api_tool(tool, {}, "w"))["is_success"] is True
    assert upstream["sent"][0].content.decode() == "name=n&note=x"
@pytest.mark.anyio
@pytest.mark.parametrize("form_schema, input_schema, payload, value, body", [
    (FORM_FIELDS, {"anyOf": [CUSTOMER, {"type": "null"}]}, {"customer": "$inputs.c", "name": "n", "note": "x"}, {"id": "7"}, "id=7&name=n&note=x"),
    (FORM_FIELDS, {"type": "object"}, "$inputs.c", {"name": "n"}, "name=n"),
    ({"type": "object"}, {"type": "object"}, {"customer": "$inputs.c"}, {"role": "x"}, "role=x"),
    ({"type": "object", "additionalProperties": True}, {"type": "object"}, "$inputs.c", {"role": "x"}, "role=x"),
    ({"type": "object", "additionalProperties": {"type": "string"}}, {"type": "object"}, "$inputs.c", {"role": "x"}, "role=x"),
    (form_fields(CUSTOMER, additionalProperties=True), {"type": "object"}, "$inputs.c", {"name": "n", "color": "red"}, "name=n&color=red"),
    (form_fields(CUSTOMER, additionalProperties={"type": "string"}), {"type": "object"}, "$inputs.c", {"name": "n", "color": "red"}, "name=n&color=red"),
    (form_fields({"oneOf": [{"type": "null"}, CUSTOMER]}), CUSTOMER, {"customer": "$inputs.c"}, {"id": "7"}, "id=7"),
    (form_fields({"anyOf": [CUSTOMER, NOTE, {"type": "null"}]}), NOTE, {"customer": "$inputs.c"}, {"note": "x"}, "note=x"),
    (form_fields({"anyOf": [CUSTOMER, {"type": "object"}]}), {"type": "object"}, {"customer": "$inputs.c"}, {"color": "red"}, "color=red"),
])
async def test_declared_and_free_form_fields_are_still_sent(two_sources, upstream, form_schema, input_schema, payload, value, body):
    upstream["responses"] = {"POST /form": [(200, {})]}
    tool = await form_workflow(two_sources, form_schema, input_schema, payload)
    assert (await execute_api_tool(tool, {"c": value}, "w"))["is_success"] is True
    assert upstream["sent"][0].content.decode() == body
@pytest.mark.anyio
@pytest.mark.parametrize("limit, workflows", [
    ("MAX_ARAZZO_WORKFLOWS", [{"workflowId": f"w{i}", "steps": []} for i in range(3)]),
    ("MAX_ARAZZO_STEPS", [{"workflowId": "w", "steps": [step(f"s{i}", "main.read") for i in range(3)]}]),
])
async def test_the_number_of_workflows_and_steps_is_limited(two_sources, monkeypatch, limit, workflows):
    assert await workflow_tools(workflow_document(workflows))
    monkeypatch.setattr(arazzo, limit, 2)
    with pytest.raises(SafeClientError, match="超過 2 個"):
        await workflow_tools(workflow_document(workflows))
@pytest.mark.anyio
async def test_stored_definitions_share_the_expansion_budget(two_sources, monkeypatch):
    monkeypatch.setattr(arazzo, "MAX_OPENAPI_EXPANDED_CHARS", 60_000)
    def document(count):
        return workflow_document([{"workflowId": f"w{i}", "description": "d" * 500, "steps": [step("s", "main.read")]} for i in range(count)])
    assert len(await workflow_tools(document(2))) == 2
    with pytest.raises(SafeClientError, match="展開後"):
        await workflow_tools(document(12))
def workflow_run(**definition):
    return arazzo._Run({"workflow_definition": {"workflows": {}, **definition}}, "t")
def body_scope(body, **inputs):
    return {"inputs": inputs, "steps": {}, "exchange": {"status_code": 200, "response": {"body": body, "header": {}}}}
@pytest.mark.parametrize("pattern", ["^(a+)+$", "^(a|aa)*$"])
def test_regex_conditions_use_a_step_count_that_grows_linearly(pattern):
    def steps(length):
        run = workflow_run()
        before = run.work.left
        assert not run.criterion({"context": "$response.body", "type": "regex", "condition": pattern}, body_scope("a" * length + "!"))
        return before - run.work.left
    assert 0 < steps(400) < 3 * steps(200)
def test_values_inside_a_regex_condition_are_literal_text():
    condition = {"context": "$response.body", "type": "regex", "condition": "^{$inputs.name}$"}
    assert workflow_run().criterion(condition, body_scope("a.b", name="a.b"))
    assert not workflow_run().criterion(condition, body_scope("axb", name="a.b"))
    assert not workflow_run().criterion(condition, body_scope("anything", name=".*"))
@pytest.mark.anyio
async def test_unusable_conditions_are_reported_on_import(two_sources):
    criteria = [{"context": "$response.body", "type": "regex", "condition": "(a)\\1"}, {"context": "$response.body", "type": "xpath", "condition": "/a"}]
    document = workflow_document([{"workflowId": "w", "steps": [step("a", "main.read", onSuccess=[{"name": "e", "type": "end", "criteria": criteria}])]}])
    warnings = "".join((await workflow_tools(document))["w"]["warnings"])
    assert "XPath" in warnings and "條件無法使用" in warnings
    action = {"name": "e", "type": "end", "criteria": criteria}
    document = workflow_document([{"workflowId": "w", "steps": [step("a", "main.read")], "failureActions": [action]}], successActions={"shared": action})
    result = await OpenApiParser.parse(json.dumps(document), None, [])
    for warnings in (result["warnings"], result["endpoints"][0]["warnings"]):
        assert "XPath" in "".join(warnings) and "條件無法使用" in "".join(warnings)
def test_referenced_actions_are_not_copied():
    action = {"name": "n", "type": "end", "criteria": [{}]}
    parameter = {"name": "q", "in": "query", "value": "a", "x-note": "long"}
    components = {"successActions": {"next": action}, "parameters": {"q": parameter}}
    for raw in ({"reference": "$components.successActions.next"}, {"reference": "$components.successActions.next", "value": "b"}):
        assert arazzo._resolved(raw, "successActions", components) is action
    run = workflow_run(components=components)
    assert all(found is action for found in run.actions({}, {"onSuccess": [{"reference": "$components.successActions.next"}] * 3}, True))
    assert arazzo._resolved({"reference": "$components.parameters.q"}, "parameters", components) is parameter
    changed = arazzo._resolved({"reference": "$components.parameters.q", "value": "b"}, "parameters", components)
    assert changed == {"name": "q", "in": "query", "value": "b"} and parameter["value"] == "a"
@pytest.mark.anyio
@pytest.mark.parametrize("criterion, reason", [
    ({"context": "$response.body", "type": "jsonpath", "condition": "$..state"}, "節點數"),
    ({"context": "$response.body#/state", "type": "regex", "condition": "^{$inputs.t}$"}, "正規表示式"),
    ({"context": "$response.body", "type": "jsonpath", "condition": "$[?match(@, '{$inputs.t}')]"}, "正規表示式"),
])
async def test_a_condition_over_a_limit_stops_the_workflow(two_sources, upstream, monkeypatch, criterion, reason):
    upstream["responses"] = {"GET /read": [(200, {"items": ["x"] * 30, "state": "t" * 30})], "DELETE /remove": [(200, {})]}
    cancel = [{"name": "cancel", "type": "goto", "stepId": "cancel"}]
    inputs = {"type": "object", "properties": {"t": {"type": "string"}}}
    document = workflow_document([{"workflowId": "w", "inputs": inputs, "steps": [
        step("poll", "main.read", successCriteria=[criterion], onSuccess=[{"name": "e", "type": "end"}], onFailure=cancel), step("cancel", "main.remove"),
    ]}])
    tool = (await workflow_tools(document))["w"]
    assert (await execute_api_tool(tool, {"t": "t" * 30}, "w"))["is_success"] is True
    assert [request.method for request in upstream["sent"]] == ["GET"]
    upstream["sent"].clear()
    monkeypatch.setattr(jsonpath, "MAX_JSONPATH_NODES", 20)
    monkeypatch.setattr(linear_regex, "MAX_REGEX_CHARS", 20)
    result = await execute_api_tool(tool, {"t": "t" * 30}, "w")
    assert result["is_success"] is False and reason in result["error"]
    assert [request.method for request in upstream["sent"]] == ["GET"]
@pytest.mark.parametrize("criterion", [{"type": "regex", "condition": "x"}, {"type": "jsonpath", "condition": "$[?@ == $[0]]"}])
def test_a_condition_on_deeply_nested_data_is_not_decided(criterion):
    nested = []
    for _ in range(20_000):
        nested = [nested]
    with pytest.raises((arazzo.WorkflowLimit, RecursionError)):
        workflow_run().criterion({"context": "$response.body", **criterion}, body_scope([nested]))
def test_conditions_with_invalid_syntax_are_not_met():
    for criterion in ({"type": "regex", "condition": "("}, {"type": "regex", "condition": "(a)\\1"}, {"type": "jsonpath", "condition": "$["}, {"condition": "=="}):
        assert workflow_run().criterion({"context": "$response.body", **criterion}, body_scope("aa")) is False
@pytest.mark.anyio
async def test_a_pattern_over_the_limit_is_reported_on_import(two_sources):
    criteria = [{"context": "$response.body", "type": "regex", "condition": "a" * 1_001}]
    document = workflow_document([{"workflowId": "w", "steps": [step("a", "main.read", successCriteria=criteria)]}])
    assert any("工作流程會失敗" in warning and "1000" in warning for warning in (await workflow_tools(document))["w"]["warnings"])
@pytest.mark.anyio
@pytest.mark.parametrize("limit", ["MAX_ARAZZO_VALUE_CHARS", "MAX_ARAZZO_WORK"])
async def test_a_condition_that_uses_up_the_budget_stops_the_workflow(two_sources, upstream, monkeypatch, limit):
    upstream["responses"] = {"GET /read": [(200, {"items": ["x"] * 200})], "DELETE /remove": [(200, {})]}
    criteria = [{"context": "$response.body", "type": "jsonpath", "condition": "$.items[?@ == 'done']"}]
    cancel = [{"name": "cancel", "type": "goto", "stepId": "cancel"}]
    document = workflow_document([{"workflowId": "w", "steps": [
        step("poll", "main.read", successCriteria=criteria, onFailure=cancel), step("cancel", "main.remove"),
    ]}])
    tool = (await workflow_tools(document))["w"]
    assert [entry["step"] for entry in (await execute_api_tool(tool, {}, "w"))["steps"]] == ["poll", "cancel"]
    upstream["sent"].clear()
    monkeypatch.setattr(arazzo, limit, 100)
    result = await execute_api_tool(tool, {}, "w")
    assert result["is_success"] is False and "超過上限" in result["error"]
    assert [request.method for request in upstream["sent"]] == ["GET"]
@pytest.mark.anyio
async def test_outputs_that_keep_growing_stop_the_workflow(two_sources, upstream, monkeypatch):
    upstream["responses"] = {"GET /read": [(200, {"v": "x" * 100})]}
    previous = "$response.body#/v"
    steps = []
    for index in range(8):
        steps.append(step(f"s{index}", "main.read", outputs={"v": f"{{{previous}}}{{{previous}}}"}))
        previous = f"$steps.s{index}.outputs.v"
    tool = (await workflow_tools(workflow_document([{"workflowId": "w", "steps": steps}])))["w"]
    assert (await execute_api_tool(tool, {}, "w"))["is_success"] is True
    monkeypatch.setattr(arazzo, "MAX_ARAZZO_VALUE_CHARS", 5_000)
    result = await execute_api_tool(tool, {}, "w")
    assert result["is_success"] is False and "資料量" in result["error"]
    assert len(result["steps"]) < 8
@pytest.mark.anyio
async def test_expressions_run_outside_the_event_loop(two_sources, upstream, monkeypatch):
    upstream["responses"] = {"GET /read": [(200, {"v": "a"})]}
    threads = []
    def record(name):
        original = getattr(arazzo._Run, name)
        def recorded(self, *args):
            threads.append((name, threading.current_thread() is threading.main_thread()))
            return original(self, *args)
        monkeypatch.setattr(arazzo._Run, name, recorded)
    for name in ("criterion", "value", "replace", "parameters"):
        record(name)
    chosen = {"name": "q", "in": "query", "value": {"context": "$response.body", "selector": "$.v", "type": "jsonpath"}}
    body = {"payload": {"v": "$inputs.v"}, "replacements": [{"target": "/v", "value": "b"}]}
    document = workflow_document([
        {"workflowId": "w", "steps": [
            step("a", "main.read", successCriteria=[{"condition": "$statusCode == 200"}], parameters=[chosen], requestBody=body),
            {"stepId": "b", "workflowId": "nested", "parameters": [{"name": "v", "value": "c"}], "onSuccess": [{"name": "n", "type": "goto", "workflowId": "nested", "parameters": [{"name": "v", "value": "d"}]}]},
        ]},
        {"workflowId": "nested", "steps": [step("c", "main.read")]},
    ])
    assert (await execute_api_tool((await workflow_tools(document))["w"], {}, "w"))["is_success"] is True
    assert {name for name, _ in threads} == {"criterion", "value", "replace", "parameters"}
    assert not any(on_event_loop for _, on_event_loop in threads)
@pytest.mark.anyio
@pytest.mark.parametrize("change", [{"is_enabled": False}, {"url": "https://api.example.com/changed"}, None])
async def test_a_running_workflow_stops_when_its_tool_changes(two_sources, upstream, change):
    Base.metadata.create_all(bind=engine)
    name = "workflow_changed_while_running"
    def clear():
        with SessionLocal() as db:
            db.query(CustomApiTool).filter(CustomApiTool.name == name).delete()
            db.commit()
    clear()
    with SessionLocal() as db:
        row = CustomApiTool(name=name, display_name="w", description="d", method="WORKFLOW", url="https://api.example.com/read", is_enabled=True, requires_approval=False)
        db.add(row)
        db.commit()
        state = {"id": row.id, "is_enabled": row.is_enabled, "updated_at": row.updated_at}
    document = workflow_document([{"workflowId": "w", "steps": [step("a", "main.read"), step("b", "main.remove")]}])
    tool = (await workflow_tools(document, **state))["w"]
    upstream["responses"] = {"GET /read": [(200, {})], "DELETE /remove": [(200, {})]}
    try:
        assert (await execute_api_tool(tool, {}, "w"))["is_success"] is True
        upstream["sent"].clear()
        send = httpx.AsyncHTTPTransport.handle_async_request
        async def change_after_first(self, request):
            with SessionLocal() as db:
                query = db.query(CustomApiTool).filter(CustomApiTool.name == name)
                query.update({**change, "updated_at": datetime(2030, 1, 1)}) if change else query.delete()
                db.commit()
            return await send(self, request)
        with patch.object(httpx.AsyncHTTPTransport, "handle_async_request", change_after_first):
            result = await execute_api_tool(tool, {}, "w")
        assert result["is_success"] is False and "停用" in result["error"]
        assert [request.method for request in upstream["sent"]] == ["GET"]
    finally:
        clear()