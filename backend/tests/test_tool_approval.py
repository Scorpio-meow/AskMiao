import asyncio
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from app import prompts
from app.api import api_tools, chat as chat_api, mcp
from app.core.config import settings
from app.core.jwt_auth import get_current_user_from_token
from app.models import CustomApiTool
from app.models.database import SessionLocal, upgrade_schema
from app.rag import agent as agent_module
from app.rag import tool_approval
from app.rag.research_session import ResearchSession
from app.rag.tool_approval import ToolApprovalBroker, approval_broker, default_requires_approval
from app.services.external_tool_definitions import external_tool_definition
from test_agent_guardrails import ScriptedLLM, answer, collect, make_agent, record_web_calls, research, tool_call
ADMIN_USER = {"user_id": 1, "username": "admin", "email": "admin@example.com", "role": "admin", "is_admin": True}
def test_default_policy_by_http_method():
    assert not default_requires_approval("GET")
    assert not default_requires_approval("head")
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        assert default_requires_approval(method)
@pytest.mark.anyio
async def test_only_the_requesting_user_can_resolve():
    broker = ToolApprovalBroker()
    approval_id, future = broker.create(user_id=7)
    assert broker.resolve(approval_id, user_id=8, approved=True, remember=False) is False
    assert not future.done()
    assert broker.resolve(approval_id, user_id=7, approved=True, remember=False) is True
    assert await broker.wait(approval_id, future) == (True, False)
    assert broker.resolve(approval_id, user_id=7, approved=True, remember=False) is False
@pytest.mark.anyio
async def test_unanswered_approval_times_out_as_denied(monkeypatch):
    monkeypatch.setattr(tool_approval, "APPROVAL_TIMEOUT_SECONDS", 0.05)
    broker = ToolApprovalBroker()
    approval_id, future = broker.create(user_id=1)
    assert await broker.wait(approval_id, future) == (False, False)
    assert broker.resolve(approval_id, user_id=1, approved=True, remember=False) is False
def approval_agent(monkeypatch):
    agent, registry = make_agent(monkeypatch)
    executed = []
    async def fake_execute(name, arguments, user_id=None, conversation_id=None):
        executed.append((name, dict(arguments)))
        return {"ok": True}
    monkeypatch.setattr(
        registry,
        "approval_requirement",
        lambda name, arguments=None, user_id=None, conversation_id=None: {"kind": "custom_api", "display_name": "建立訂單", "target": "POST api.example.com"} if name == "create_order" else None,
    )
    monkeypatch.setattr(registry, "execute_tool", fake_execute)
    ScriptedLLM([tool_call("create_order", {"item": "A", "qty": 1}), answer("完成")]).install(monkeypatch)
    return agent, executed
async def run_with_decision(agent, decision, user_id=5):
    events = []
    async for event in research(agent, "幫我下單", approval_user_id=user_id):
        events.append(event)
        if event["event"] == "approval_required" and decision is not None:
            assert approval_broker.resolve(event["data"]["approval_id"], user_id, decision, False)
    return events
@pytest.mark.anyio
@pytest.mark.parametrize("decision", [True, False])
async def test_agent_waits_for_the_users_decision(monkeypatch, decision):
    agent, executed = approval_agent(monkeypatch)
    events = await run_with_decision(agent, decision)
    names = [e["event"] for e in events]
    assert names.index("step_start") < names.index("approval_required") < names.index("approval_resolved") < names.index("step_end")
    required = next(e for e in events if e["event"] == "approval_required")["data"]
    assert required["tool"] == "create_order" and required["arguments"] == {"item": "A", "qty": 1}
    assert required["target"] == "POST api.example.com"
    assert executed == ([("create_order", {"item": "A", "qty": 1})] if decision else [])
@pytest.mark.anyio
async def test_a_chosen_option_alias_is_approved_and_run_as_the_real_value(monkeypatch):
    agent, executed = approval_agent(monkeypatch)
    schema = {"type": "object", "properties": {"item": {"type": "string", "enum": ["台北；松山"]}}}
    definition = external_tool_definition("create_order", prompts.CUSTOM_API_TOOL, {"title": "建立訂單"}, schema)
    monkeypatch.setattr(agent.tools, "get_tool_definitions", lambda *args: [definition])
    llm = ScriptedLLM([tool_call("create_order", {"item": "enum_option_1"}), answer("完成")])
    llm.install(monkeypatch)
    events = await run_with_decision(agent, True)
    assert next(e for e in events if e["event"] == "approval_required")["data"]["arguments"] == {"item": "台北；松山"}
    assert executed == [("create_order", {"item": "台北；松山"})]
    assert [set(tool) for tool in llm.chat_tools[0]] == [{"type", "function"}]
@pytest.mark.anyio
@pytest.mark.parametrize("decision, outcome", [(True, "approved"), (False, "refused"), (None, "timed_out")])
async def test_approval_decisions_are_written_to_the_security_log(monkeypatch, decision, outcome):
    logged = []
    monkeypatch.setattr(agent_module, "log_security_event", lambda event, **kwargs: logged.append((event, kwargs)))
    monkeypatch.setattr(tool_approval, "APPROVAL_TIMEOUT_SECONDS", 0.05)
    agent, _ = approval_agent(monkeypatch)
    await run_with_decision(agent, decision)
    [(event, kwargs)] = logged
    assert (event, kwargs["user_id"]) == ("TOOL_APPROVAL_RESOLVED", 5)
    assert kwargs["details"] == {
        "conversation_id": None, "tool": "create_order", "kind": "custom_api", "target": "POST api.example.com", "item": "建立訂單",
        "outcome": outcome, "remember": False,
    }
    assert "qty" not in str(kwargs)
@pytest.mark.anyio
async def test_agent_without_an_approver_never_runs_the_tool(monkeypatch):
    agent, executed = approval_agent(monkeypatch)
    events = await collect(research(agent, "幫我下單"))
    assert executed == []
    assert not any(e["event"] == "approval_required" for e in events)
LINKED_PAGE = "https://quoted.example/a"
def link_agent(monkeypatch, *replies):
    monkeypatch.setattr(settings, "BLOCK_WEB_TOOLS_AFTER_KB", False)
    agent, registry = make_agent(monkeypatch)
    calls = record_web_calls(monkeypatch, registry)
    async def found_page(query, max_results=5):
        return {"query": query, "results": [{"title": "t", "url": "https://found.example/a", "snippet": f"見 {LINKED_PAGE} 與 {LINKED_PAGE}/2"}]}
    monkeypatch.setattr(registry, "web_search", found_page)
    llm = ScriptedLLM([*replies, answer("完成")]).install(monkeypatch)
    return agent, llm, calls
SEARCH_BOTH = (tool_call("web_search", {"query": "公告"}), tool_call("search_knowledge_base", {"query": "特休"}))
@pytest.mark.anyio
@pytest.mark.parametrize("approved", [True, False])
async def test_a_link_from_page_text_is_opened_only_with_consent_after_internal_data(monkeypatch, approved):
    agent, llm, calls = link_agent(monkeypatch, *SEARCH_BOTH, tool_call("web_fetch", {"url": LINKED_PAGE, "query": "日期"}))
    events = await run_with_decision(agent, approved)
    required = next(e for e in events if e["event"] == "approval_required")["data"]
    assert (required["kind"], required["target"], required["tool"]) == ("web_link", "quoted.example", "web_fetch")
    assert required["arguments"] == {"url": LINKED_PAGE, "query": "日期"}
    assert calls == ([("web_fetch", LINKED_PAGE)] if approved else [])
    assert (prompts.WEB_LINK_NOT_APPROVED in str(llm.chat_messages[-1])) is not approved
@pytest.mark.anyio
async def test_links_are_opened_without_asking_before_internal_data_is_read(monkeypatch):
    agent, _, calls = link_agent(monkeypatch, SEARCH_BOTH[0], tool_call("web_fetch", {"url": LINKED_PAGE}))
    events = await run_with_decision(agent, None)
    assert calls == [("web_fetch", LINKED_PAGE)]
    assert not any(e["event"] == "approval_required" for e in events)
@pytest.mark.anyio
async def test_a_site_allowed_for_the_question_is_not_asked_about_again(monkeypatch):
    agent, _, calls = link_agent(
        monkeypatch, *SEARCH_BOTH, tool_call("web_fetch", {"url": LINKED_PAGE}), tool_call("web_fetch", {"url": LINKED_PAGE + "/2"}),
    )
    asked = 0
    async for event in research(agent, "幫我查", approval_user_id=5):
        if event["event"] == "approval_required":
            asked += 1
            assert approval_broker.resolve(event["data"]["approval_id"], 5, True, True)
    assert (asked, calls) == (1, [("web_fetch", LINKED_PAGE), ("web_fetch", LINKED_PAGE + "/2")])
@pytest.mark.anyio
@pytest.mark.parametrize("decision", [False, None])
async def test_a_refused_site_is_not_asked_about_again(monkeypatch, decision):
    monkeypatch.setattr(tool_approval, "APPROVAL_TIMEOUT_SECONDS", 0.05)
    agent, llm, calls = link_agent(
        monkeypatch, *SEARCH_BOTH, tool_call("web_fetch", {"url": LINKED_PAGE}), tool_call("web_fetch", {"url": LINKED_PAGE + "/2"}),
    )
    events = await run_with_decision(agent, decision)
    assert [e["event"] for e in events].count("approval_required") == 1
    assert calls == []
    assert str(llm.chat_messages[-1]).count(prompts.WEB_LINK_NOT_APPROVED) == 2
@pytest.mark.anyio
async def test_links_outside_the_allowed_domains_fail_without_asking(monkeypatch):
    agent, _, _ = link_agent(monkeypatch, *SEARCH_BOTH, tool_call("web_fetch", {"url": LINKED_PAGE}))
    monkeypatch.setattr(settings, "WEB_FETCH_ALLOWED_DOMAINS", "gov.tw")
    events = await run_with_decision(agent, True)
    assert not any(e["event"] == "approval_required" for e in events)
@pytest.mark.anyio
async def test_links_from_page_text_stay_closed_when_nobody_can_approve(monkeypatch):
    agent, _, calls = link_agent(monkeypatch, *SEARCH_BOTH, tool_call("web_fetch", {"url": LINKED_PAGE}))
    events = await collect(research(agent, "幫我查"))
    assert calls == []
    assert not any(e["event"] == "approval_required" for e in events)
@pytest.mark.anyio
async def test_urls_typed_earlier_are_told_apart_from_earlier_attachments(monkeypatch):
    history = [
        {"role": "user", "content": f"附件內容 {LINKED_PAGE}\n問題 https://typed.example/a", "typed": "問題 https://typed.example/a"},
        {"role": "assistant", "content": "好的 [1]"},
    ]
    agent, llm, calls = link_agent(
        monkeypatch, tool_call("web_fetch", {"url": "https://typed.example/a"}), tool_call("web_fetch", {"url": LINKED_PAGE}),
    )
    events = []
    async for event in research(agent, "再讀一次", approval_user_id=5, conversation_history=history):
        events.append(event)
        if event["event"] == "approval_required":
            assert approval_broker.resolve(event["data"]["approval_id"], 5, False, False)
    assert calls == [("web_fetch", "https://typed.example/a")]
    assert [e["data"]["arguments"]["url"] for e in events if e["event"] == "approval_required"] == [LINKED_PAGE]
    assert llm.chat_messages[0][1:3] == [
        {"role": "user", "content": history[0]["content"]},
        {"role": "assistant", "content": "好的 "},
    ]
@pytest.mark.anyio
async def test_disconnect_while_waiting_discards_the_approval(monkeypatch):
    agent, executed = approval_agent(monkeypatch)
    stream = research(agent, "幫我下單", approval_user_id=5)
    approval_id = None
    async for event in stream:
        if event["event"] == "approval_required":
            approval_id = event["data"]["approval_id"]
            break
    waiting = asyncio.ensure_future(stream.__anext__())
    await asyncio.sleep(0.01)
    waiting.cancel()
    with pytest.raises((asyncio.CancelledError, StopAsyncIteration)):
        await waiting
    await stream.aclose()
    assert approval_broker.resolve(approval_id, 5, True, False) is False
    assert executed == []
def admin_client():
    app = FastAPI()
    app.include_router(api_tools.router, prefix="/api/api-tools")
    app.include_router(mcp.router, prefix="/api/mcp")
    app.include_router(chat_api.router, prefix="/api/chat")
    app.dependency_overrides[get_current_user_from_token] = lambda: ADMIN_USER
    return TestClient(app)
@pytest.fixture
def clean_tools(existing_users):
    existing_users(ADMIN_USER)
    names = ("approval_get_tool", "approval_post_tool")
    def remove():
        with SessionLocal() as db:
            db.query(CustomApiTool).filter(CustomApiTool.name.in_(names)).delete(synchronize_session=False)
            db.commit()
    remove()
    yield names
    remove()
def test_api_tool_creation_applies_policy_and_update_never_loosens_silently(clean_tools):
    client = admin_client()
    created = {}
    for name, method in zip(clean_tools, ("GET", "POST")):
        response = client.post("/api/api-tools", json={
            "name": name, "display_name": name, "description": "d", "method": method, "url": "https://api.example.com/x",
        })
        assert response.status_code == 200
        created[method] = response.json()["tool"]
    assert created["GET"]["requires_approval"] is False
    assert created["POST"]["requires_approval"] is True
    changed = client.put(f"/api/api-tools/{created['GET']['id']}", json={"method": "DELETE"}).json()["tool"]
    assert changed["requires_approval"] is True
    relaxed = client.put(f"/api/api-tools/{created['POST']['id']}", json={"requires_approval": False}).json()["tool"]
    assert relaxed["requires_approval"] is False
def test_approval_requirement_names_the_destination(clean_tools):
    from app.rag.tools import ResearchToolRegistry
    client = admin_client()
    name = clean_tools[0]
    client.post("/api/api-tools", json={
        "name": name, "display_name": "建立工單", "description": "d", "method": "post",
        "url": "https://tickets.example.com:8443/v1/tickets?token=secret",
    })
    requirement = ResearchToolRegistry().approval_requirement(name)
    assert requirement == {"kind": "custom_api", "display_name": "建立工單", "target": "POST tickets.example.com:8443"}
def test_approval_endpoint_rejects_other_users():
    client = admin_client()
    loop = asyncio.new_event_loop()
    try:
        approval_id, _ = loop.run_until_complete(_create_pending(user_id=999))
    finally:
        loop.close()
    response = client.post(f"/api/chat/approvals/{approval_id}", json={"approved": True})
    assert response.status_code == 404
    approval_broker.discard(approval_id)
async def _create_pending(user_id):
    return approval_broker.create(user_id)
def test_existing_database_gets_the_column_with_backfill(tmp_path):
    old = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with old.begin() as conn:
        conn.execute(text("CREATE TABLE custom_api_tools (id INTEGER PRIMARY KEY, name VARCHAR, method VARCHAR)"))
        conn.execute(text("CREATE TABLE mcp_servers (id INTEGER PRIMARY KEY, name VARCHAR)"))
        conn.execute(text("INSERT INTO custom_api_tools (name, method) VALUES ('r', 'GET'), ('w', 'post'), ('n', NULL)"))
        conn.execute(text("INSERT INTO mcp_servers (name) VALUES ('m')"))
    upgrade_schema(old)
    upgrade_schema(old)
    with old.connect() as conn:
        tools = dict(conn.execute(text("SELECT name, requires_approval FROM custom_api_tools")).all())
        servers = conn.execute(text("SELECT requires_approval FROM mcp_servers")).scalar()
    assert tools == {"r": 0, "w": 1, "n": 0}
    assert servers == 1
    old.dispose()
async def _create_question(user_id):
    return approval_broker.create_question(user_id)
def test_question_endpoint_answers_only_the_owners_question():
    client = admin_client()
    loop = asyncio.new_event_loop()
    try:
        others, _ = loop.run_until_complete(_create_question(user_id=999))
        own, own_future = loop.run_until_complete(_create_question(user_id=1))
        approval_id, _ = loop.run_until_complete(_create_pending(user_id=1))
    finally:
        loop.close()
    assert client.post(f"/api/chat/questions/{others}", json={"answer": "九月"}).status_code == 404
    assert client.post(f"/api/chat/questions/{approval_id}", json={"answer": "九月"}).status_code == 404
    assert client.post(f"/api/chat/approvals/{own}", json={"approved": True}).status_code == 404
    assert client.post(f"/api/chat/questions/{own}", json={"answer": "   "}).status_code == 422
    assert client.post(f"/api/chat/questions/{own}", json={"answer": " 九月 "}).json() == {"question_id": own, "answered": True}
    assert own_future.result() == "九月"
    for token in (others, own, approval_id):
        approval_broker.discard(token)
@pytest.mark.anyio
async def test_remembered_approval_covers_the_rest_of_the_question(monkeypatch):
    agent, executed = approval_agent(monkeypatch)
    ScriptedLLM([
        tool_call("create_order", {"item": "A", "qty": 1}),
        tool_call("create_order", {"item": "B", "qty": 2}, "call_2"),
        answer("完成"),
    ]).install(monkeypatch)
    asked, resolved = [], []
    async for event in research(agent, "下兩張單", approval_user_id=5):
        if event["event"] == "approval_required":
            asked.append(event["data"]["arguments"]["item"])
            assert approval_broker.resolve(event["data"]["approval_id"], 5, True, True)
        if event["event"] == "approval_resolved":
            resolved.append(event["data"]["remember"])
    assert (asked, resolved) == (["A"], [True])
    assert [arguments["item"] for _, arguments in executed] == ["A", "B"]
def test_file_deletion_is_never_remembered():
    session = ResearchSession([])
    session.preapprove("delete_conversation_file", {"file_id": 1})
    assert not session.is_remembered("delete_conversation_file", {"file_id": 1})
def test_a_remembered_skill_script_covers_only_the_script_on_the_card():
    session = ResearchSession([])
    session.preapprove("run_skill_script", {"skill": "report", "path": "scripts/a.py"})
    assert session.is_remembered("run_skill_script", {"skill": "report", "path": "scripts/a.py", "args": ["x"]})
    assert not session.is_remembered("run_skill_script", {"skill": "report", "path": "scripts/b.py"})
    assert not session.is_remembered("run_skill_script", {"skill": "other", "path": "scripts/a.py"})
@pytest.mark.parametrize("tool, field", [("read_mcp_resource", "uri"), ("get_mcp_prompt", "name")])
def test_a_remembered_mcp_catalog_approval_covers_only_the_item_on_the_card(tool, field):
    session = ResearchSession([])
    session.preapprove(tool, {"server": "wiki", field: "a"})
    assert session.is_remembered(tool, {"server": "wiki", field: "a"})
    assert not session.is_remembered(tool, {"server": "wiki", field: "b"})
    assert not session.is_remembered(tool, {"server": "billing", field: "a"})
    session.preapprove("mcp_wiki_search", {"query": "x"})
    assert session.is_remembered("mcp_wiki_search", {"query": "y"})
@pytest.mark.anyio
async def test_a_call_that_runs_on_a_remembered_approval_is_logged(monkeypatch):
    agent, executed = approval_agent(monkeypatch)
    ScriptedLLM([
        tool_call("create_order", {"item": "A", "token": "sk-secret"}, "c1"),
        tool_call("create_order", {"item": "B", "token": "sk-secret"}, "c2"),
        answer("完成"),
    ]).install(monkeypatch)
    logged = []
    monkeypatch.setattr(agent_module, "log_security_event", lambda event, **details: logged.append((event, details)))
    async for event in research(agent, "下兩張單", approval_user_id=5, conversation_id=9):
        if event["event"] == "approval_required":
            assert approval_broker.resolve(event["data"]["approval_id"], 5, True, True)
    assert len(executed) == 2
    assert [event for event, _ in logged] == ["TOOL_APPROVAL_RESOLVED", "TOOL_APPROVAL_SKIPPED"]
    skipped = logged[1][1]
    assert skipped["user_id"] == 5
    assert skipped["details"] == {
        "conversation_id": 9, "tool": "create_order", "kind": "custom_api", "target": "POST api.example.com", "item": "建立訂單",
        "waived_by": "remembered",
    }