import ipaddress
import json
from unittest.mock import AsyncMock, patch
import httpx
import pytest
from app.api.api_tools import execute_http_api_tool
from app.services.api_tool_request import serialize_cookie, serialize_header, serialize_path, serialize_query
from app.services import oauth_client
PUBLIC_IP = ipaddress.ip_address("93.184.216.34")
@pytest.fixture
def upstream(monkeypatch):
    state = {"sent": [], "handler": lambda request: httpx.Response(200, json={"ok": True}, request=request)}
    async def fake_send(self, request):
        await request.aread()
        state["sent"].append(request)
        return state["handler"](request)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", fake_send)
    oauth_client._token_cache.clear()
    with patch("app.core.ssrf_protection.resolve_hostname", new_callable=AsyncMock) as mock_dns:
        mock_dns.return_value = [PUBLIC_IP]
        yield state
@pytest.mark.parametrize("value, style, explode, expected", [
    ("blue", "simple", False, "blue"),
    (["blue", "black"], "simple", False, "blue,black"),
    ({"R": 100, "G": 200}, "simple", False, "R,100,G,200"),
    ({"R": 100, "G": 200}, "simple", True, "R=100,G=200"),
    ("blue", "label", False, ".blue"),
    (["blue", "black"], "label", True, ".blue.black"),
    ("blue", "matrix", False, ";color=blue"),
    (["blue", "black"], "matrix", True, ";color=blue;color=black"),
    ({"R": 100, "G": 200}, "matrix", False, ";color=R,100,G,200"),
    (True, "simple", False, "true"),
    ("a/b?c", "simple", False, "a%2Fb%3Fc"),
])
def test_path_styles_follow_the_openapi_examples(value, style, explode, expected):
    assert serialize_path("color", value, style, explode) == expected
@pytest.mark.parametrize("value", [".", "..", ["ok", ".."]])
def test_path_values_cannot_be_dot_segments(value):
    with pytest.raises(ValueError):
        serialize_path("id", value, "simple", False)
    with pytest.raises(ValueError):
        serialize_path("id", "." if value == "" else value, "label", False)
@pytest.mark.parametrize("value, spec, expected", [
    (["blue", "black"], {"style": "form", "explode": True}, [("color", "blue"), ("color", "black")]),
    (["blue", "black"], {"style": "form", "explode": False}, [("color", "blue,black")]),
    (["blue", "black"], {"style": "spaceDelimited", "explode": False}, [("color", "blue%20black")]),
    (["blue", "black"], {"style": "pipeDelimited", "explode": False}, [("color", "blue%7Cblack")]),
    ({"R": 100, "G": 200}, {"style": "form", "explode": True}, [("R", "100"), ("G", "200")]),
    ({"R": 100, "G": 200}, {"style": "form", "explode": False}, [("color", "R,100,G,200")]),
    ({"R": 100, "G": 200}, {"style": "deepObject", "explode": True}, [("color[R]", "100"), ("color[G]", "200")]),
    ("a/b c", {"style": "form", "allow_reserved": True}, [("color", "a/b%20c")]),
    ("a/b c", {"style": "form"}, [("color", "a%2Fb%20c")]),
    ({"lat": 1.5}, {"content_type": "application/json"}, [("color", "%7B%22lat%22%3A1.5%7D")]),
    (None, {}, []),
])
def test_query_styles_follow_the_openapi_examples(value, spec, expected):
    assert serialize_query("color", value, spec) == expected
def test_header_and_cookie_styles():
    assert serialize_header(["a", "b"], {}) == "a,b"
    assert serialize_header({"x": 1, "y": True}, {"explode": True}) == "x=1,y=true"
    assert serialize_header(False, {}) == "false"
    assert serialize_cookie("prefs", ["a b", "c"], {"explode": False}) == ["prefs=a%20b,c"]
    assert serialize_cookie("prefs", "a b", {"style": "cookie"}) == ["prefs=a b"]
def styled_tool(**overrides):
    tool = {
        "name": "pets",
        "method": "GET",
        "url": "https://api.example.com/pets/{petId}?fixed=1",
        "auth_type": "api_key",
        "auth_config": {"key_name": "session", "key_in": "cookie", "key_value": "secret-session"},
        "headers": {"Cookie": "region=tw"},
        "parameters_schema": {"type": "object", "properties": {
            "petId": {}, "filter": {}, "fields": {}, "lang": {}, "X-Trace": {}, "petId_query": {},
        }},
        "param_locations": {"petId": "path", "filter": "query", "fields": "query", "lang": "cookie", "X-Trace": "header"},
        "param_styles": {
            "petId": {"name": "petId", "in": "path", "style": "label", "explode": False},
            "filter": {"name": "filter", "in": "query", "style": "deepObject", "explode": True},
            "fields": {"name": "fields", "in": "query", "style": "form", "explode": False},
            "lang": {"name": "lang", "in": "cookie", "style": "form", "explode": True},
            "X-Trace": {"name": "X-Trace", "in": "header", "style": "simple", "explode": False},
            "petId_query": {"name": "petId", "in": "query", "style": "form", "explode": True},
        },
    }
    tool.update(overrides)
    return tool
@pytest.mark.anyio
async def test_executor_serializes_every_location_by_its_style(upstream):
    result = await execute_http_api_tool(styled_tool(), {
        "petId": 7, "filter": {"color": "red"}, "fields": ["name", "kind"], "lang": "zh-TW",
        "X-Trace": ["a", "b"], "petId_query": 8,
    }, "pets")
    assert result["is_success"] is True
    request = upstream["sent"][0]
    assert request.url.path == "/pets/.7"
    assert request.url.query.decode() == "fixed=1&filter[color]=red&fields=name,kind&petId=8"
    assert request.headers["x-trace"] == "a,b"
    assert request.headers["cookie"] == "region=tw; session=secret-session; lang=zh-TW"
    assert "secret-session" not in json.dumps(result, ensure_ascii=False)
@pytest.mark.anyio
async def test_header_parameters_cannot_override_credentials(upstream):
    tool = styled_tool(
        auth_type="bearer", auth_config={"token": "t-123456"},
        param_locations={"Authorization": "header"},
        param_styles={"Authorization": {"name": "Authorization", "in": "header"}},
        parameters_schema={"type": "object", "properties": {"Authorization": {}}},
        url="https://api.example.com/pets",
    )
    result = await execute_http_api_tool(tool, {"Authorization": "Bearer stolen"}, "pets")
    assert result["status_code"] == 400 and "Authorization" in result["error"]
    assert upstream["sent"] == []
@pytest.mark.anyio
async def test_querystring_parameter_becomes_the_whole_query(upstream):
    tool = {
        "name": "search", "method": "GET", "url": "https://api.example.com/search",
        "parameters_schema": {"type": "object", "properties": {"params": {}}},
        "param_styles": {"params": {"name": "params", "in": "querystring", "content_type": "application/x-www-form-urlencoded"}},
    }
    await execute_http_api_tool(tool, {"params": {"q": "貓 咪", "page": 2, "tags": ["a", "b"]}}, "search")
    assert upstream["sent"][0].url.query.decode() == "q=%E8%B2%93%20%E5%92%AA&page=2&tags=a&tags=b"
@pytest.mark.anyio
@pytest.mark.parametrize("content_type, body, expected_body", [
    ("application/merge-patch+json", {"name": "Rex"}, b'{"name":"Rex"}'),
    ("application/xml", {"name": "Rex", "tags": ["a", "b"]}, b"<Pet><name>Rex</name><tags>a</tags><tags>b</tags></Pet>"),
    ("text/plain", "hello", b"hello"),
])
async def test_bodies_use_the_declared_media_type(upstream, content_type, body, expected_body):
    tool = {
        "name": "put", "method": "PUT", "url": "https://api.example.com/pets/1", "body_content_type": content_type,
        "parameters_schema": {"type": "object", "properties": {"request_body": {}}},
        "param_styles": {"request_body": {"name": "request_body", "in": "body", "whole": True}, "$body": {"xml_root": "Pet"}},
    }
    await execute_http_api_tool(tool, {"request_body": body}, "put")
    request = upstream["sent"][0]
    assert request.headers["content-type"] == content_type
    assert request.content == expected_body
@pytest.mark.anyio
async def test_custom_methods_from_oas32_can_send_bodies(upstream):
    tool = {
        "name": "q", "method": "QUERY", "url": "https://api.example.com/search",
        "parameters_schema": {"type": "object", "properties": {"q": {}}},
        "param_styles": {"q": {"name": "q", "in": "body"}},
    }
    await execute_http_api_tool(tool, {"q": "cats"}, "q")
    request = upstream["sent"][0]
    assert request.method == "QUERY" and request.content == b'{"q":"cats"}'
@pytest.mark.anyio
async def test_tools_without_styles_keep_working_and_objects_are_not_python_repr(upstream):
    tool = {
        "name": "legacy", "method": "GET", "url": "https://api.example.com/items",
        "parameters_schema": {"type": "object", "properties": {"tags": {}, "filter": {}, "active": {}}},
        "param_locations": {"tags": "query", "filter": "query", "active": "query"},
    }
    await execute_http_api_tool(tool, {"tags": ["a", "b"], "filter": {"color": "red"}, "active": True}, "legacy")
    assert upstream["sent"][0].url.query.decode() == "tags=a&tags=b&color=red&active=true"
@pytest.mark.parametrize("value, message", [
    ("../../admin", "路徑段"), ("a/../b", "路徑段"), ("a\\..\\b", "路徑段"), ("./x", "路徑段"), (["ok", "x/.."], "路徑段"), ({"a": ".."}, "路徑段"), ({"..": "a"}, "路徑段"),
    ("", "不可為空"), (None, "不可為空"), ([], "不可為空"), (["a", ""], "不可為空"), ({"a": ""}, "不可為空"),
    ({}, "不可為空"), ({"a": None}, "不可為空"), ("/", "不可為空"), ("\\ ", "不可為空"),
])
@pytest.mark.parametrize("style", ["simple", "label", "matrix"])
def test_path_values_with_dot_segments_or_no_text_are_refused(value, message, style):
    with pytest.raises(ValueError, match=message):
        serialize_path("id", value, style, True)
@pytest.mark.parametrize("value", ["v1.2", "a..b", "...", "日期", "a/b", 0, False])
def test_ordinary_path_values_are_still_sent(value):
    assert serialize_path("id", value, "simple", False)
def declared_tool(schema, style, **fields):
    return {
        "name": "t", "method": "GET", "url": "https://api.example.com/items",
        "parameters_schema": {"type": "object", "properties": {"q": schema, "page": {"type": "integer"}}},
        "param_styles": {"q": {"name": "q", **style}, "page": {"name": "page", "in": "query"}}, **fields,
    }
OWNER = {"type": "object", "properties": {"color": {"type": "string"}}}
@pytest.mark.anyio
@pytest.mark.parametrize("schema, style, value", [
    ({"type": "string"}, {"in": "query", "style": "form", "explode": True}, {"is_admin": "1"}),
    ({"type": "integer"}, {"in": "cookie", "explode": True}, {"role": "admin"}),
    (OWNER, {"in": "query", "style": "form", "explode": True}, {"color": "red", "is_admin": "1"}),
    (OWNER, {"in": "querystring"}, {"color": "red", "is_admin": "1"}),
    ({**OWNER, "additionalProperties": False}, {"in": "query", "style": "deepObject"}, {"is_admin": "1"}),
    ({"type": "object", "properties": {}, "additionalProperties": False}, {"in": "query", "style": "deepObject"}, {"is_admin": "1"}),
    (OWNER, {"in": "querystring"}, {"color": {"is_admin": "1"}}),
    ({"type": "object", "allOf": [OWNER]}, {"in": "querystring"}, {"color": {"is_admin": "1"}}),
    ({"anyOf": [OWNER, {"type": "object", "properties": {"size": {"type": "string"}}}]}, {"in": "querystring"}, {"size": {"is_admin": "1"}}),
    ({**OWNER, "if": {"required": ["color"]}, "then": {"properties": {"size": {}}}}, {"in": "query"}, {"is_admin": "1"}),
    ({"anyOf": [{"type": "string"}, {"type": "null"}]}, {"in": "query"}, {"is_admin": "1"}),
    ({"anyOf": [OWNER, {"type": "null"}]}, {"in": "query"}, {"color": "red", "is_admin": "1"}),
    ({"type": "object", "oneOf": [OWNER, {"type": "object", "properties": {"size": {}}}]}, {"in": "query", "style": "deepObject"}, {"color": "red", "is_admin": "1"}),
    ({"allOf": [OWNER, {"description": "d"}]}, {"in": "query"}, {"color": "red", "is_admin": "1"}),
    ({"allOf": [{"type": "string"}]}, {"in": "query"}, {"is_admin": "1"}),
    ({**OWNER, "anyOf": [{"required": ["color"]}, {"type": "object", "required": ["size"]}]}, {"in": "query"}, {"color": "red", "is_admin": "1"}),
    ({**OWNER, "oneOf": [{"type": "object", "properties": {"size": {}}}]}, {"in": "query"}, {"color": "red", "is_admin": "1"}),
    ({"anyOf": [{"type": "object", "additionalProperties": False}, {"type": "null"}]}, {"in": "query"}, {"is_admin": "1"}),
    ({"allOf": [{**OWNER, "additionalProperties": False}, {"type": "object", "additionalProperties": True}]}, {"in": "query"}, {"color": "red", "is_admin": "1"}),
])
async def test_object_values_cannot_add_undeclared_names(upstream, schema, style, value):
    result = await execute_http_api_tool(declared_tool(schema, style), {"q": value}, "t")
    assert result["status_code"] == 400 and "參數無效" in result["error"]
    assert upstream["sent"] == []
@pytest.mark.anyio
async def test_undeclared_names_are_checked_without_a_location_and_in_form_bodies(upstream):
    tool = declared_tool({"type": "string"}, {})
    del tool["param_styles"]
    assert (await execute_http_api_tool(tool, {"q": {"is_admin": "1"}}, "t"))["status_code"] == 400
    form = declared_tool({"type": "string"}, {"in": "body"}, method="POST", body_content_type="application/x-www-form-urlencoded")
    assert (await execute_http_api_tool(form, {"q": {"is_admin": "1"}}, "t"))["status_code"] == 400
    assert upstream["sent"] == []
    assert (await execute_http_api_tool(form, {"q": "a"}, "t"))["is_success"] is True
@pytest.mark.anyio
@pytest.mark.parametrize("schema, value, expected", [
    (OWNER, {"color": "red"}, "color=red"),
    ({**OWNER, "additionalProperties": True}, {"size": "L"}, "size=L"),
    ({"type": "object"}, {"size": "L"}, "size=L"),
    ({"type": ["string", "object"]}, {"size": "L"}, "size=L"),
    ({"allOf": [OWNER, {"type": "object", "properties": {"size": {}}}]}, {"color": "red", "size": "L"}, "color=red&size=L"),
    ({"anyOf": [OWNER, {"type": "object"}]}, {"size": "L"}, "size=L"),
    ({"anyOf": [OWNER, {"type": "object", "additionalProperties": {"type": "string"}}]}, {"size": "L"}, "size=L"),
    ({"allOf": [{"description": "d"}]}, {"size": "L"}, "size=L"),
    ({**OWNER, "allOf": [{"type": "object", "properties": {"size": {}}}]}, {"color": "red", "size": "L"}, "color=red&size=L"),
    ({**OWNER, "oneOf": [{"type": "object", "properties": {"size": {}}}, {"type": "null"}]}, {"color": "red", "size": "L"}, "color=red&size=L"),
    ({"allOf": [OWNER, {"type": "object", "additionalProperties": True}]}, {"size": "L"}, "size=L"),
    ({"type": "string"}, "red", "q=red"),
    ({"type": "object", "patternProperties": {"^x-": {}}, "additionalProperties": False}, {"x-env": "prod"}, "x-env=prod"),
    ({**OWNER, "if": {"required": ["color"]}, "then": {"properties": {"size": {}}}}, {"color": "red", "size": "L"}, "color=red&size=L"),
    ({**OWNER, "if": {"required": ["color"]}, "else": {"properties": {"size": {}}}}, {"size": "L"}, "size=L"),
    ({**OWNER, "dependentSchemas": {"color": {"properties": {"size": {}}}}}, {"color": "red", "size": "L"}, "color=red&size=L"),
    ({"allOf": [OWNER, {"$ref": "#/$defs/size"}]}, {"size": "L"}, "size=L"),
])
async def test_declared_object_values_are_still_sent(upstream, schema, value, expected):
    await execute_http_api_tool(declared_tool(schema, {"in": "query", "style": "form", "explode": True}), {"q": value}, "t")
    assert upstream["sent"][0].url.query.decode() == expected
@pytest.mark.anyio
@pytest.mark.parametrize("schema", [
    {"type": "integer"}, {"type": "object", "properties": {}}, {"anyOf": [{"type": "integer"}, {"type": "object"}]},
])
async def test_objects_that_stay_under_the_parameter_name_do_not_need_an_object_type(upstream, schema):
    await execute_http_api_tool(declared_tool(schema, {"in": "query", "style": "deepObject"}), {"q": {"gte": 1}}, "t")
    await execute_http_api_tool(declared_tool(schema, {"in": "query", "style": "form", "explode": False}), {"q": {"gte": 1}}, "t")
    assert [request.url.query.decode() for request in upstream["sent"]] == ["q[gte]=1", "q=gte,1"]
@pytest.mark.anyio
@pytest.mark.parametrize("schema, value, expected", [
    ({**OWNER, "additionalProperties": False}, {"color": "red", "is_admin": "1"}, None),
    ({"allOf": [OWNER]}, {"color": "red", "is_admin": "1"}, None),
    ({"allOf": [{"properties": {"color": {"type": "string"}}}]}, {"color": {"is_admin": "1"}}, None),
    (OWNER, {"color": "red"}, "color=red"),
    ({**OWNER, "additionalProperties": False}, {"color": "red", "deleted_at": None}, "color=red"),
    ({"type": "object", "properties": {"color": {"type": "string"}, "size": {"type": "string"}}}, {"color": "red", "size": {"next": None}}, "color=red"),
    ({**OWNER, "additionalProperties": True}, {"size": "L"}, "size=L"),
    ({"type": "object"}, {"size": "L"}, "size=L"),
    ({"type": "string", "description": "d"}, {"size": "L"}, "size=L"),
])
async def test_a_whole_form_cannot_add_undeclared_names(upstream, schema, value, expected):
    tool = {"name": "t", "method": "POST", "url": "https://api.example.com/items", "parameters_schema": {"type": "object", "properties": {"request_body": schema}}}
    form = {**tool, "body_content_type": "application/x-www-form-urlencoded"}
    result = await execute_http_api_tool(form, {"request_body": value}, "t")
    assert (result["is_success"], [request.content.decode() for request in upstream["sent"]]) == ((True, [expected]) if expected else (False, []))
    multipart = await execute_http_api_tool({**tool, "body_content_type": "multipart/form-data"}, {"request_body": value}, "t")
    assert multipart["is_success"] is not ("is_admin" in value)
    assert (await execute_http_api_tool({**tool, "body_content_type": "application/json"}, {"request_body": value}, "t"))["is_success"] is True
@pytest.mark.anyio
async def test_placeholders_in_the_query_accept_empty_and_dotted_text(upstream):
    tool = {
        "name": "t", "method": "GET", "url": "https://api.example.com/{area}/search?q={q}&category={category}&area={area}",
        "parameters_schema": {"type": "object", "properties": {"area": {}, "q": {}, "category": {}}},
    }
    assert (await execute_http_api_tool(tool, {"area": "north", "q": "a/../b&role=admin", "category": ""}, "t"))["is_success"] is True
    assert upstream["sent"][0].url.raw_path.decode() == "/north/search?q=a%2F..%2Fb%26role%3Dadmin&category=&area=north"
    for area in ("", ".."):
        result = await execute_http_api_tool(tool, {"area": area, "q": "a", "category": "b"}, "t")
        assert result["status_code"] == 400 and "路徑參數" in result["error"]
    assert len(upstream["sent"]) == 1
@pytest.mark.anyio
async def test_path_objects_cannot_add_undeclared_names(upstream):
    tool = declared_tool({"type": "string"}, {"in": "path", "style": "matrix", "explode": True}, url="https://api.example.com/items/{q}")
    assert (await execute_http_api_tool(tool, {"q": {"role": "admin"}}, "t"))["status_code"] == 400
    assert upstream["sent"] == []
    assert (await execute_http_api_tool(tool, {"q": "a"}, "t"))["is_success"] is True
@pytest.mark.anyio
async def test_a_parameter_cannot_extend_a_fixed_parameter_of_the_same_name(upstream):
    for style in ({"in": "query", "style": "deepObject"}, {"in": "query", "style": "form", "explode": True}):
        result = await execute_http_api_tool(declared_tool({"type": "object"}, style, url="https://api.example.com/items?q=own"), {"q": {"status": "x"}}, "t")
        assert result["status_code"] == 400 and "固定的查詢參數 q" in result["error"]
    assert upstream["sent"] == []
@pytest.mark.anyio
@pytest.mark.parametrize("style, fixed, error", [
    ({"in": "query", "style": "form", "explode": True}, "scope=public", "scope"),
    ({"in": "query", "style": "deepObject"}, "q%5Bscope%5D=public", "scope"),
    ({"in": "query", "style": "form", "explode": True}, "", "api_key"),
])
async def test_expanded_names_cannot_repeat_fixed_or_credential_parameters(upstream, style, fixed, error):
    tool = declared_tool({"type": "object"}, style, auth_type="api_key", auth_config={"key_name": "api_key", "key_in": "query", "key_value": "k-secret"})
    tool["url"] += f"?{fixed}" if fixed else ""
    result = await execute_http_api_tool(tool, {"q": {error: "all"}}, "t")
    assert result["status_code"] == 400 and error in result["error"]
    assert upstream["sent"] == []
@pytest.mark.anyio
@pytest.mark.parametrize("value, message", [
    ("a; session=x", "字元"), ("a,b", "字元"), ('a"b', "字元"), ("a\\b", "字元"), ("a\r\nX-Admin: 1", "字元"), ("a\x00b", "字元"),
])
async def test_raw_cookie_values_cannot_add_cookies(upstream, value, message):
    result = await execute_http_api_tool(declared_tool({"type": "string"}, {"in": "cookie", "style": "cookie"}), {"q": value}, "t")
    assert result["status_code"] == 400 and message in result["error"]
    assert upstream["sent"] == []
@pytest.mark.anyio
@pytest.mark.parametrize("name, value", [("session", "x"), ("region", "x"), ("q", {"session": "x"}), ("q", {"a=1; session": "x"})])
async def test_cookie_parameters_cannot_replace_configured_cookies(upstream, name, value):
    tool = declared_tool({}, {"in": "cookie", "explode": True, "name": name}, headers={"Cookie": "region=tw; lang=zh"},
                         auth_type="api_key", auth_config={"key_name": "session", "key_in": "cookie", "key_value": "secret-session"})
    result = await execute_http_api_tool(tool, {"q": value}, "t")
    assert result["status_code"] == 400 and "Cookie" in result["error"]
    assert upstream["sent"] == []
@pytest.mark.anyio
async def test_response_encodings_are_limited_for_api_tools(upstream):
    tool = {"name": "t", "method": "GET", "url": "https://api.example.com/items"}
    text = "請假規定"
    upstream["handler"] = lambda request: httpx.Response(200, content=text.encode(), headers={"Content-Type": "text/plain; charset=punycode"}, request=request)
    assert (await execute_http_api_tool(tool, {}, "t"))["data"] == text
    upstream["handler"] = lambda request: httpx.Response(200, stream=httpx.ByteStream(b"x"), headers={"Content-Encoding": "zstd"}, request=request)
    assert (await execute_http_api_tool(tool, {}, "t"))["is_success"] is False