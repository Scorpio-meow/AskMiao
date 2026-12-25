import asyncio
import base64
import json
import threading
import time
from datetime import datetime, timedelta
import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI, HTTPException
from sqlalchemy import create_engine
from starlette.middleware.base import BaseHTTPMiddleware
from sqlalchemy.orm import sessionmaker
from app import prompts
from app.api import chat as chat_api
from app.core.request_context import begin_request, end_request
from app.core.user_context import get_current_user_id
from app.models import Conversation, FileAttachment, LlmConnection, Message, MessageCreate, User
from app.models.database import Base, get_db
from app.rag import agent as agent_module
from app.rag.agent import ModelCallFailed, ResearchAgent
from app.rag.tool_approval import approval_broker
from app.rag.tools import ResearchToolRegistry
from app.services.chat_service import ChatService
from test_agent_guardrails import answer, tool_call
MODEL = "qwen3:8b"
NO_GENERATION = "這個對話目前沒有正在產生的回答"
@pytest.fixture
def session_factory(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'guard.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory() as db:
        for owner_id in (1, 2):
            db.add(User(id=owner_id, username=f"u{owner_id}", email=f"u{owner_id}@example.com", hashed_password="x",
                        is_active=True, tokens_valid_after=datetime(2026, 1, 1)))
            db.add(LlmConnection(name=f"連線{owner_id}", provider="ollama", api_base="https://ollama.example.com",
                                 models=json.dumps([MODEL]), owner_id=owner_id))
        db.commit()
    yield factory
    engine.dispose()
@pytest_asyncio.fixture(autouse=True)
async def stop_leftover_generations():
    yield
    await chat_api.generations.stop_all()
def add_conversation(session_factory, turns, user_id=1, title="測試"):
    with session_factory() as db:
        conversation = Conversation(user_id=user_id, title=title)
        db.add(conversation)
        db.commit()
        for is_user, content in turns:
            db.add(Message(conversation_id=conversation.id, content=content, is_user=is_user))
        db.commit()
        return conversation.id
def add_message(session_factory, conversation_id, is_user, content, **context):
    with session_factory() as db:
        message = Message(conversation_id=conversation_id, content=content, is_user=is_user,
                          context_used=json.dumps(context, ensure_ascii=False) if context else None)
        db.add(message)
        db.commit()
        return message.id
def messages_of(session_factory, conversation_id):
    with session_factory() as db:
        return [(m.is_user, m.content) for m in db.query(Message).filter(Message.conversation_id == conversation_id).order_by(Message.id)]
def request(content="問題", user_id=1, **fields):
    return MessageCreate(content=content, connection_id=user_id, model_name=MODEL, **fields)
async def send(session_factory, message, user_id=1):
    return await chat_api.send_message(message, db=session_factory(), user_id=user_id)
async def body_of(response):
    return "".join([chunk async for chunk in response.body_iterator])
async def rest_of(stream):
    return "".join([chunk async for chunk in stream])
async def read_until(stream, name):
    seen = ""
    async for chunk in stream:
        seen += chunk
        if f"event: {name}\n" in chunk:
            return seen
    raise AssertionError(f"串流結束前沒有收到 {name}：{seen}")
def events_of(body):
    events = []
    for block in filter(None, body.split("\n\n")):
        name, data = block.split("\n", 1)
        events.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return events
def names_of(body):
    return [name for name, _ in events_of(body)]
def event_data(body, name):
    return json.loads(body.split(f"event: {name}\ndata: ", 1)[1].split("\n", 1)[0])
def running(conversation_id, user_id=1):
    return chat_api.generations.find(conversation_id, user_id)
def nothing_held():
    return (chat_api._busy_conversations, chat_api._active_streams, chat_api.generations._active) == ({}, {}, {})
class HeldRag:
    def __init__(self):
        self.release = asyncio.Event()
    async def generate_response_stream(self, query, conversation_history, **kwargs):
        yield {"event": "token", "data": {"content": "半"}}
        await self.release.wait()
        yield {"event": "done", "data": {"answer": "完整回答", "sources": []}}
class AnsweringRag:
    def __init__(self, **done):
        self.calls = []
        self.done = done
    async def generate_response_stream(self, query, conversation_history, **kwargs):
        self.calls.append({"query": query, "history": conversation_history, **kwargs})
        yield {"event": "token", "data": {"content": "回答"}}
        yield {"event": "done", "data": {"answer": "回答", "sources": [], **self.done}}
class ScriptedRag:
    def __init__(self):
        self.script = asyncio.Queue()
    def play(self, event, **data):
        self.script.put_nowait({"event": event, "data": data})
    async def generate_response_stream(self, query, conversation_history, **kwargs):
        while True:
            event = await self.script.get()
            yield event
            if event["event"] == "done":
                return
def scripted_agent(monkeypatch, replies, stream):
    registry = ResearchToolRegistry()
    monkeypatch.setattr(registry, "get_tool_definitions", lambda user_id=None, conversation_id=None, requested_skill=None: [])
    monkeypatch.setattr(registry, "approval_requirement", lambda name, arguments=None, user_id=None, conversation_id=None: None)
    executed = []
    async def fake_execute(name, arguments, user_id=None, conversation_id=None):
        executed.append(name)
        return {"ok": True}
    monkeypatch.setattr(registry, "execute_tool", fake_execute)
    agent = ResearchAgent(tool_registry=registry)
    replies = list(replies)
    async def fake_chat_completion(messages, **kwargs):
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply
    class AgentRag:
        def generate_response_stream(self, query, conversation_history, **kwargs):
            return agent.stream_research(query, conversation_history=conversation_history, **kwargs)
    monkeypatch.setattr(agent_module, "chat_completion", fake_chat_completion)
    monkeypatch.setattr(agent_module, "stream_completion", stream)
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: AgentRag())
    return registry, executed
async def broken_stream(messages, **kwargs):
    raise RuntimeError("串流中斷")
    yield
def numbered_error_ids(monkeypatch):
    ids = iter(f"e{number}" for number in range(1, 10))
    monkeypatch.setattr(agent_module, "log_and_get_error_id", lambda *args: next(ids))
def http_api(session_factory, current):
    app = FastAPI()
    app.include_router(chat_api.router, prefix="/api/chat")
    def override_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user_id] = lambda: current["user_id"]
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")
@pytest.mark.asyncio
async def test_a_second_request_while_the_first_is_generating_is_rejected_without_saving(session_factory, monkeypatch):
    conversation_id = add_conversation(session_factory, [])
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: HeldRag())
    monkeypatch.setattr(chat_api, "CONVERSATION_BUSY_GRACE_SECONDS", 0.05)
    first = (await send(session_factory, request("第一問", conversation_id=conversation_id))).body_iterator
    assert "event: start" in await first.__anext__()
    assert "event: token" in await first.__anext__()
    await first.aclose()
    with pytest.raises(HTTPException) as raised:
        await send(session_factory, request("第二問", conversation_id=conversation_id))
    assert (raised.value.status_code, raised.value.detail) == (409, "這個對話正在產生回答，請等它完成或先停止")
    assert messages_of(session_factory, conversation_id) == [(True, "第一問")]
    assert await chat_api.stop_generation(conversation_id, db=session_factory(), user_id=1) == {"stopped": True}
    assert nothing_held()
@pytest.mark.asyncio
async def test_another_users_conversation_id_does_not_block_or_get_blocked(session_factory, monkeypatch):
    conversation_id = add_conversation(session_factory, [])
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: HeldRag())
    monkeypatch.setattr(chat_api, "CONVERSATION_BUSY_GRACE_SECONDS", 0.05)
    first = (await send(session_factory, request(conversation_id=conversation_id))).body_iterator
    await first.__anext__()
    other = await send(session_factory, request("別人的問題", user_id=2, conversation_id=conversation_id), user_id=2)
    other_start = event_data(await other.body_iterator.__anext__(), "start")
    assert other_start["conversation_id"] != conversation_id
    assert sorted(chat_api._busy_conversations) == sorted([conversation_id, other_start["conversation_id"]])
    await chat_api.generations.stop_all()
    assert nothing_held()
@pytest.mark.asyncio
async def test_the_guard_is_released_after_a_normal_end(session_factory, monkeypatch):
    conversation_id = add_conversation(session_factory, [])
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: AnsweringRag())
    assert "event: done" in await body_of(await send(session_factory, request("一", conversation_id=conversation_id)))
    assert nothing_held()
    assert "event: done" in await body_of(await send(session_factory, request("二", conversation_id=conversation_id)))
    assert messages_of(session_factory, conversation_id) == [(True, "一"), (False, "回答"), (True, "二"), (False, "回答")]
@pytest.mark.asyncio
@pytest.mark.parametrize("steps_ran, detail", [
    (False, "模型連線中斷，這次沒有產生回答。請稍後重新傳送，或改用其他模型（錯誤代碼：abc123）"),
    (True, "模型連線中斷，這次沒有產生回答。中斷前已經執行過工具，重新傳送會再執行一次；有建立或修改檔案時，請先到「對話檔案」確認（錯誤代碼：abc123）"),
])
async def test_a_model_failure_ends_with_an_error_and_saves_no_answer(session_factory, monkeypatch, steps_ran, detail):
    conversation_id = add_conversation(session_factory, [])
    class FailingRag:
        async def generate_response_stream(self, query, conversation_history, **kwargs):
            yield {"event": "token", "data": {"content": "部分"}}
            yield {"event": "answer_reset", "data": {}}
            raise ModelCallFailed("abc123", steps_ran=steps_ran)
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: FailingRag())
    body = await body_of(await send(session_factory, request(conversation_id=conversation_id)))
    assert names_of(body) == ["start", "token", "answer_reset", "error"]
    error = event_data(body, "error")
    assert error["detail"] == detail
    assert error["error_id"] == "abc123" and "request_id" in error
    assert messages_of(session_factory, conversation_id) == [(True, "問題")]
    assert nothing_held()
@pytest.mark.asyncio
async def test_the_answer_is_generated_and_saved_after_the_client_disconnects(session_factory, monkeypatch):
    conversation_id = add_conversation(session_factory, [])
    rag = HeldRag()
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: rag)
    stream = (await send(session_factory, request(conversation_id=conversation_id))).body_iterator
    await stream.__anext__()
    await stream.__anext__()
    await stream.aclose()
    await asyncio.sleep(0.05)
    generation = running(conversation_id)
    assert not generation.task.done()
    assert (list(chat_api._busy_conversations), chat_api._active_streams) == ([conversation_id], {1: 1})
    assert messages_of(session_factory, conversation_id) == [(True, "問題")]
    rag.release.set()
    await generation.task
    assert messages_of(session_factory, conversation_id) == [(True, "問題"), (False, "完整回答")]
    assert nothing_held()
@pytest.mark.asyncio
async def test_the_answer_is_generated_even_when_nobody_reads_the_response(session_factory, monkeypatch):
    conversation_id = add_conversation(session_factory, [])
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: AnsweringRag())
    response = await send(session_factory, request(conversation_id=conversation_id))
    assert response.background is None
    assert (list(chat_api._busy_conversations), chat_api._active_streams) == ([conversation_id], {1: 1})
    await running(conversation_id).task
    assert messages_of(session_factory, conversation_id) == [(True, "問題"), (False, "回答")]
    assert nothing_held()
    assert names_of(await body_of(response)) == ["start", "token", "done"]
@pytest.mark.asyncio
async def test_a_finished_generation_leaves_the_registry_and_its_subscribers_still_get_the_rest(session_factory, monkeypatch):
    conversation_id = add_conversation(session_factory, [])
    rag = HeldRag()
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: rag)
    stream = (await send(session_factory, request(conversation_id=conversation_id))).body_iterator
    assert "event: start" in await stream.__anext__()
    generation = running(conversation_id)
    rag.release.set()
    await generation.task
    assert running(conversation_id) is None
    with pytest.raises(HTTPException) as raised:
        await chat_api.follow_generation(conversation_id, db=session_factory(), user_id=1)
    assert (raised.value.status_code, raised.value.detail) == (404, NO_GENERATION)
    rest = await rest_of(stream)
    assert names_of(rest) == ["token", "done"]
    assert event_data(rest, "done")["answer"] == "完整回答"
@pytest.mark.asyncio
async def test_stopping_saves_nothing_and_frees_the_conversation_for_an_immediate_resend(session_factory, monkeypatch):
    conversation_id = add_conversation(session_factory, [])
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: HeldRag())
    monkeypatch.setattr(chat_api, "CONVERSATION_BUSY_GRACE_SECONDS", 0)
    stream = (await send(session_factory, request("舊問題", conversation_id=conversation_id))).body_iterator
    await stream.__anext__()
    await stream.__anext__()
    assert await chat_api.stop_generation(conversation_id, db=session_factory(), user_id=1) == {"stopped": True}
    assert nothing_held()
    assert events_of(await rest_of(stream)) == [("stopped", {"conversation_id": conversation_id})]
    assert messages_of(session_factory, conversation_id) == [(True, "舊問題")]
    with pytest.raises(HTTPException) as raised:
        await chat_api.stop_generation(conversation_id, db=session_factory(), user_id=1)
    assert (raised.value.status_code, raised.value.detail) == (404, NO_GENERATION)
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: AnsweringRag())
    assert "event: done" in await body_of(await send(session_factory, request("新問題", conversation_id=conversation_id)))
    assert messages_of(session_factory, conversation_id) == [(True, "舊問題"), (True, "新問題"), (False, "回答")]
@pytest.mark.asyncio
async def test_a_request_during_the_grace_period_after_a_stop_succeeds(session_factory, monkeypatch):
    conversation_id = add_conversation(session_factory, [])
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: HeldRag())
    stream = (await send(session_factory, request("舊問題", conversation_id=conversation_id))).body_iterator
    await stream.__anext__()
    await stream.__anext__()
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: AnsweringRag())
    waiting = asyncio.ensure_future(send(session_factory, request("新問題", conversation_id=conversation_id)))
    await asyncio.sleep(0.05)
    assert not waiting.done()
    await chat_api.stop_generation(conversation_id, db=session_factory(), user_id=1)
    assert "event: done" in await body_of(await waiting)
    assert messages_of(session_factory, conversation_id) == [(True, "舊問題"), (True, "新問題"), (False, "回答")]
@pytest.mark.asyncio
async def test_a_stop_that_arrives_while_the_answer_is_being_saved_lets_it_finish(session_factory, monkeypatch):
    conversation_id = add_conversation(session_factory, [])
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: AnsweringRag())
    real_save = chat_api._save_answer
    saving = threading.Event()
    def slow_save(*args):
        saving.set()
        time.sleep(0.1)
        return real_save(*args)
    monkeypatch.setattr(chat_api, "_save_answer", slow_save)
    response = await send(session_factory, request(conversation_id=conversation_id))
    await asyncio.to_thread(saving.wait)
    assert await chat_api.stop_generation(conversation_id, db=session_factory(), user_id=1) == {"stopped": True}
    assert nothing_held()
    body = await body_of(response)
    assert names_of(body) == ["start", "token", "done"]
    assert messages_of(session_factory, conversation_id) == [(True, "問題"), (False, "回答")]
@pytest.mark.asyncio
async def test_shutdown_stops_every_generation(session_factory, monkeypatch):
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: HeldRag())
    streams = []
    for user_id in (1, 2):
        conversation_id = add_conversation(session_factory, [], user_id=user_id)
        stream = (await send(session_factory, request(user_id=user_id, conversation_id=conversation_id), user_id=user_id)).body_iterator
        await stream.__anext__()
        streams.append((conversation_id, stream))
    tasks = [generation.task for generation in chat_api.generations._active.values()]
    await chat_api.generations.stop_all()
    assert [task.done() for task in tasks] == [True, True]
    assert nothing_held()
    for conversation_id, stream in streams:
        assert names_of(await rest_of(stream)) == ["token", "stopped"]
        assert messages_of(session_factory, conversation_id) == [(True, "問題")]
@pytest.mark.asyncio
async def test_the_guard_is_released_on_errors_after_it_was_taken(session_factory, monkeypatch):
    conversation_id = add_conversation(session_factory, [])
    monkeypatch.setattr(chat_api, "_has_stream_slot", lambda user_id: False)
    with pytest.raises(HTTPException) as raised:
        await send(session_factory, request(conversation_id=conversation_id))
    assert raised.value.status_code == 429
    assert nothing_held()
@pytest.mark.asyncio
async def test_losing_the_last_stream_slot_after_the_question_was_saved_ends_with_one_error(session_factory, monkeypatch):
    conversation_id = add_conversation(session_factory, [(True, "舊問題")])
    with session_factory() as db:
        question_id = db.query(Message).one().id
    add_message(session_factory, conversation_id, False, "半個回答", incomplete=True, error_id="e1")
    monkeypatch.setattr(chat_api, "_acquire_stream_slot", lambda user_id: False)
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: AnsweringRag())
    for message in (request(retry_message_id=question_id), request("新問題", conversation_id=conversation_id)):
        body = await body_of(await send(session_factory, message))
        assert events_of(body) == [("error", {"detail": "每位使用者最多同時進行 2 個對話回應，請等待目前的回應完成"})]
        assert nothing_held()
        assert messages_of(session_factory, conversation_id)[:2] == [(True, "舊問題"), (False, "半個回答")]
@pytest.mark.asyncio
async def test_a_disconnect_while_the_agent_waits_only_ends_the_response(session_factory, monkeypatch):
    conversation_id = add_conversation(session_factory, [])
    waiting_on_tool = asyncio.Event()
    class ToolWaitRag:
        async def generate_response_stream(self, query, conversation_history, **kwargs):
            yield {"event": "step_start", "data": {"step": 1, "tool": "web_search"}}
            waiting_on_tool.set()
            await asyncio.Event().wait()
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: ToolWaitRag())
    response = await send(session_factory, request(conversation_id=conversation_id))
    async def receive():
        await waiting_on_tool.wait()
        return {"type": "http.disconnect"}
    sent = []
    async def send_message(message):
        sent.append(message)
    scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}}
    await asyncio.wait_for(response(scope, receive, send_message), timeout=5)
    assert any(b"event: step_start" in m.get("body", b"") for m in sent)
    assert not running(conversation_id).task.done()
    assert (list(chat_api._busy_conversations), chat_api._active_streams) == ([conversation_id], {1: 1})
    await chat_api.stop_generation(conversation_id, db=session_factory(), user_id=1)
    assert nothing_held()
@pytest.mark.asyncio
async def test_a_disconnect_behind_base_http_middleware_only_ends_the_response(session_factory, monkeypatch):
    conversation_id = add_conversation(session_factory, [])
    waiting_on_tool = asyncio.Event()
    class ToolWaitRag:
        async def generate_response_stream(self, query, conversation_history, **kwargs):
            yield {"event": "step_start", "data": {"step": 1, "tool": "web_search"}}
            waiting_on_tool.set()
            await asyncio.Event().wait()
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: ToolWaitRag())
    app = FastAPI()
    @app.post("/send")
    async def send_route():
        return await send(session_factory, request(conversation_id=conversation_id))
    class Passthrough(BaseHTTPMiddleware):
        async def dispatch(self, incoming, call_next):
            return await call_next(incoming)
    app.add_middleware(Passthrough)
    app.add_middleware(Passthrough)
    messages = [{"type": "http.request", "body": b"", "more_body": False}]
    async def receive():
        if messages:
            return messages.pop(0)
        await waiting_on_tool.wait()
        return {"type": "http.disconnect"}
    sent = []
    async def send_message(message):
        sent.append(message)
    scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}, "http_version": "1.1", "method": "POST",
             "scheme": "http", "path": "/send", "raw_path": b"/send", "root_path": "", "query_string": b"", "headers": [],
             "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 80)}
    await asyncio.wait_for(app(scope, receive, send_message), timeout=5)
    assert any(b"event: step_start" in m.get("body", b"") for m in sent)
    assert not running(conversation_id).task.done()
    assert (list(chat_api._busy_conversations), chat_api._active_streams) == ([conversation_id], {1: 1})
    await chat_api.stop_generation(conversation_id, db=session_factory(), user_id=1)
    assert nothing_held()
@pytest.mark.asyncio
async def test_the_generation_keeps_the_request_id_of_the_request_that_started_it(session_factory, monkeypatch):
    conversation_id = add_conversation(session_factory, [])
    released = asyncio.Event()
    class LateFailingRag:
        async def generate_response_stream(self, query, conversation_history, **kwargs):
            await released.wait()
            raise RuntimeError("工具壞了")
            yield
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: LateFailingRag())
    token = begin_request("req-12345678")
    try:
        response = await send(session_factory, request(conversation_id=conversation_id))
    finally:
        end_request(token)
    released.set()
    body = await body_of(response)
    assert names_of(body) == ["start", "error"]
    assert event_data(body, "error")["request_id"] == "req-12345678"
    assert messages_of(session_factory, conversation_id) == [(True, "問題")]
    assert nothing_held()
@pytest.mark.asyncio
async def test_the_guard_follows_the_conversation_the_question_was_saved_in(session_factory, monkeypatch):
    gone_id = add_conversation(session_factory, [])
    monkeypatch.setattr(chat_api.chat_service, "owns_conversation", lambda db, conversation_id, user_id: True)
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: HeldRag())
    stream = (await send(session_factory, request(conversation_id=gone_id + 100))).body_iterator
    saved_in = event_data(await stream.__anext__(), "start")["conversation_id"]
    assert saved_in != gone_id + 100
    assert list(chat_api._busy_conversations) == [saved_in]
    await chat_api.stop_generation(saved_in, db=session_factory(), user_id=1)
    assert nothing_held()
@pytest.mark.asyncio
async def test_following_replays_from_the_start_with_merged_tokens_and_continues_to_the_end(session_factory, monkeypatch):
    conversation_id = add_conversation(session_factory, [])
    rag = ScriptedRag()
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: rag)
    sender = (await send(session_factory, request(conversation_id=conversation_id))).body_iterator
    start = event_data(await sender.__anext__(), "start")
    rag.play("token", content="一")
    rag.play("token", content="二")
    rag.play("answer_reset")
    rag.play("token", content="三")
    rag.play("token", content="四")
    rag.play("step_start", step=1, tool="web_search", arguments={})
    await read_until(sender, "step_start")
    response = await chat_api.follow_generation(conversation_id, db=session_factory(), user_id=1)
    assert response.media_type == "text/event-stream"
    assert (response.headers["cache-control"], response.headers["connection"], response.headers["x-accel-buffering"]) == ("no-store", "keep-alive", "no")
    follower = response.body_iterator
    replayed = [events_of(await follower.__anext__())[0] for _ in range(5)]
    assert replayed == [
        ("start", start),
        ("token", {"content": "一二"}),
        ("answer_reset", {}),
        ("token", {"content": "三四"}),
        ("step_start", {"step": 1, "tool": "web_search", "arguments": {}}),
    ]
    rag.play("step_end", step=1, tool="web_search", arguments={}, status="success")
    rag.play("token", content="五")
    rag.play("done", answer="三四五", sources=[])
    live = events_of(await rest_of(follower))
    assert [name for name, _ in live] == ["step_end", "token", "done"]
    assert live[1] == ("token", {"content": "五"})
    assert live[2][1]["answer"] == "三四五" and live[2][1]["message_id"] is not None
    assert events_of(await rest_of(sender)) == live
    assert nothing_held()
@pytest.mark.asyncio
async def test_two_subscribers_follow_one_generation_each_at_its_own_pace(session_factory, monkeypatch):
    conversation_id = add_conversation(session_factory, [])
    rag = ScriptedRag()
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: rag)
    first = (await send(session_factory, request(conversation_id=conversation_id))).body_iterator
    assert "event: start" in await first.__anext__()
    seen = []
    for text in ("一", "二"):
        rag.play("token", content=text)
        seen.append(events_of(await first.__anext__())[0])
    assert seen == [("token", {"content": "一"}), ("token", {"content": "二"})]
    second = (await chat_api.follow_generation(conversation_id, db=session_factory(), user_id=1)).body_iterator
    assert "event: start" in await second.__anext__()
    assert events_of(await second.__anext__()) == [("token", {"content": "一二"})]
    rag.play("token", content="三")
    assert events_of(await first.__anext__()) == events_of(await second.__anext__()) == [("token", {"content": "三"})]
    await second.aclose()
    rag.play("done", answer="一二三", sources=[])
    assert names_of(await rest_of(first)) == ["done"]
    assert messages_of(session_factory, conversation_id) == [(True, "問題"), (False, "一二三")]
@pytest.mark.asyncio
async def test_generation_endpoints_reject_unknown_conversations_and_other_users(session_factory, monkeypatch):
    conversation_id = add_conversation(session_factory, [])
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: HeldRag())
    stream = (await send(session_factory, request(conversation_id=conversation_id))).body_iterator
    await stream.__anext__()
    current = {"user_id": 2}
    async with http_api(session_factory, current) as client:
        for target in (conversation_id, conversation_id + 100):
            followed = await client.get(f"/api/chat/conversations/{target}/generation")
            stopped = await client.post(f"/api/chat/conversations/{target}/generation/stop")
            assert (followed.status_code, followed.json()) == (404, {"detail": NO_GENERATION})
            assert (stopped.status_code, stopped.json()) == (404, {"detail": NO_GENERATION})
            current["user_id"] = 1 if target == conversation_id else current["user_id"]
        assert (await client.get("/api/chat/generations")).json()["generations"][0]["conversation_id"] == conversation_id
        current["user_id"] = 2
        assert (await client.get("/api/chat/generations")).json() == {"generations": []}
        assert (await client.delete(f"/api/chat/conversations/{conversation_id}")).status_code == 404
        assert not running(conversation_id).task.done()
        current["user_id"] = 1
        stopped = await client.post(f"/api/chat/conversations/{conversation_id}/generation/stop")
        assert (stopped.status_code, stopped.json()) == (200, {"stopped": True})
        assert (await client.get(f"/api/chat/conversations/{conversation_id}/generation")).status_code == 404
        assert (await client.get("/api/chat/generations")).json() == {"generations": []}
    assert names_of(await rest_of(stream)) == ["token", "stopped"]
    assert nothing_held()
@pytest.mark.asyncio
async def test_listing_shows_the_callers_generations_newest_first_with_what_they_wait_for(session_factory, monkeypatch):
    asking, approving = ScriptedRag(), ScriptedRag()
    started = {}
    for title, rag, user_id in (("問我", asking, 1), ("等核准", approving, 1), ("別人的", HeldRag(), 2)):
        conversation_id = add_conversation(session_factory, [], user_id=user_id, title=title)
        monkeypatch.setattr(chat_api, "get_rag_system", lambda rag=rag: rag)
        stream = (await send(session_factory, request(user_id=user_id, conversation_id=conversation_id), user_id=user_id)).body_iterator
        started[title] = (event_data(await stream.__anext__(), "start"), stream)
    async def listed(user_id):
        return (await chat_api.list_generations(user_id=user_id))["generations"]
    def entry(title, waiting_for):
        start = started[title][0]
        return {"conversation_id": start["conversation_id"], "user_message_id": start["user_message_id"], "title": title, "waiting_for": waiting_for}
    def without_time(entries):
        return [{key: value for key, value in item.items() if key != "started_at"} for item in entries]
    mine = await listed(1)
    assert without_time(mine) == [entry("等核准", None), entry("問我", None)]
    assert [datetime.fromisoformat(item["started_at"]).utcoffset() for item in mine] == [timedelta(0), timedelta(0)]
    assert without_time(await listed(2)) == [entry("別人的", None)]
    asking.play("question", question_id="q1", step=1, question="哪一年？", options=[])
    approving.play("approval_required", approval_id="a1", step=1, tool="create_order")
    await read_until(started["問我"][1], "question")
    await read_until(started["等核准"][1], "approval_required")
    assert without_time(await listed(1)) == [entry("等核准", "approval"), entry("問我", "question")]
    asking.play("question_resolved", question_id="q1", answered=True)
    approving.play("approval_resolved", approval_id="a1", approved=True, remember=False)
    await read_until(started["問我"][1], "question_resolved")
    await read_until(started["等核准"][1], "approval_resolved")
    assert without_time(await listed(1)) == [entry("等核准", None), entry("問我", None)]
    asking.play("done", answer="好", sources=[])
    await rest_of(started["問我"][1])
    assert without_time(await listed(1)) == [entry("等核准", None)]
@pytest.mark.asyncio
async def test_deleting_a_conversation_stops_its_generation_first(session_factory, monkeypatch):
    conversation_id = add_conversation(session_factory, [])
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: HeldRag())
    stream = (await send(session_factory, request(conversation_id=conversation_id))).body_iterator
    await stream.__anext__()
    generation = running(conversation_id)
    with pytest.raises(HTTPException) as raised:
        await chat_api.delete_conversation(conversation_id, db=session_factory(), user_id=2)
    assert raised.value.status_code == 404 and not generation.task.done()
    assert await chat_api.delete_conversation(conversation_id, db=session_factory(), user_id=1) == {"message": "對話已刪除"}
    assert generation.task.done() and nothing_held()
    assert names_of(await rest_of(stream)) == ["token", "stopped"]
    with session_factory() as db:
        assert (db.query(Conversation).count(), db.query(Message).count()) == (0, 0)
@pytest.mark.asyncio
@pytest.mark.parametrize("mode, call, event, waiting_for", [
    ("research", tool_call("create_order", {"item": "A"}), "approval_required", "approval"),
    ("agent", tool_call("ask_user", {"question": "要查哪一年？"}), "question", "question"),
])
async def test_stopping_while_the_agent_waits_for_the_user_discards_what_it_waits_for(session_factory, monkeypatch, mode, call, event, waiting_for):
    conversation_id = add_conversation(session_factory, [])
    registry, executed = scripted_agent(monkeypatch, [call, answer("完成")], broken_stream)
    monkeypatch.setattr(
        registry, "approval_requirement",
        lambda name, arguments=None, user_id=None, conversation_id=None: {"kind": "custom_api", "display_name": "建立訂單", "target": "POST api.example.com"},
    )
    pending_before = set(approval_broker._pending)
    stream = (await send(session_factory, request(conversation_id=conversation_id, mode=mode))).body_iterator
    await read_until(stream, event)
    assert len(set(approval_broker._pending) - pending_before) == 1
    assert running(conversation_id).summary()["waiting_for"] == waiting_for
    assert await chat_api.stop_generation(conversation_id, db=session_factory(), user_id=1) == {"stopped": True}
    assert set(approval_broker._pending) == pending_before
    assert names_of(await rest_of(stream)) == ["stopped"]
    assert executed == [] and messages_of(session_factory, conversation_id) == [(True, "問題")]
    assert nothing_held()
@pytest.mark.asyncio
@pytest.mark.parametrize("skill", [False, True])
async def test_a_model_failure_after_tools_ran_warns_about_the_tools_and_saves_nothing(session_factory, monkeypatch, skill):
    conversation_id = add_conversation(session_factory, [])
    numbered_error_ids(monkeypatch)
    replies = [RuntimeError("模型連線中斷")] if skill else [tool_call("lookup", {"id": 1}), RuntimeError("模型連線中斷")]
    registry, executed = scripted_agent(monkeypatch, replies, broken_stream)
    if skill:
        activate = {"type": "function", "function": {"name": "activate_skill", "parameters": {"type": "object", "properties": {"name": {"type": "string", "enum": ["report"]}}}}}
        async def activate_skill(name, user_id=None):
            return {"skill": name, "content": f'<skill_content name="{name}">先列重點</skill_content>'}
        monkeypatch.setattr(registry, "get_tool_definitions", lambda user_id=None, conversation_id=None, requested_skill=None: [activate])
        monkeypatch.setattr(registry, "activate_skill", activate_skill)
    question = "/report 整理規定" if skill else "整理規定"
    body = await body_of(await send(session_factory, request(question, conversation_id=conversation_id)))
    assert names_of(body) == ["start", "step_start", "step_end", "error"]
    assert event_data(body, "step_end")["tool"] == ("activate_skill" if skill else "lookup")
    assert event_data(body, "error") == {
        "detail": "模型連線中斷，這次沒有產生回答。中斷前已經執行過工具，重新傳送會再執行一次；有建立或修改檔案時，請先到「對話檔案」確認（錯誤代碼：e2）",
        "error_id": "e2",
        "request_id": "-",
    }
    assert executed == ([] if skill else ["lookup"])
    assert messages_of(session_factory, conversation_id) == [(True, question)]
    assert nothing_held()
@pytest.mark.asyncio
async def test_an_answer_written_after_a_model_failure_is_flagged_and_can_be_regenerated_in_place(session_factory, monkeypatch):
    conversation_id = add_conversation(session_factory, [])
    numbered_error_ids(monkeypatch)
    async def stream(messages, **kwargs):
        yield "依年資"
        yield "計算"
    scripted_agent(monkeypatch, [tool_call("lookup", {"id": 1}), RuntimeError("模型連線中斷"), answer("滿一年七天")], stream)
    body = await body_of(await send(session_factory, request("特休怎麼算", conversation_id=conversation_id)))
    start, done = event_data(body, "start"), event_data(body, "done")
    assert (done["answer"], done["incomplete"], done["error_id"], done["truncated"]) == ("依年資計算", True, "e1", False)
    with session_factory() as db:
        listed = ChatService().get_conversation_messages(db, conversation_id, 1)
        stored = json.loads(db.get(Message, done["message_id"]).context_used)
    assert [(m.content, m.incomplete, m.error_id) for m in listed] == [("特休怎麼算", False, None), ("依年資計算", True, "e1")]
    assert (stored["incomplete"], stored["error_id"]) == (True, "e1")
    body = await body_of(await send(session_factory, request("", retry_message_id=start["user_message_id"])))
    assert event_data(body, "start") == start
    done = event_data(body, "done")
    assert (done["answer"], done["incomplete"], done["error_id"]) == ("滿一年七天", False, None)
    assert messages_of(session_factory, conversation_id) == [(True, "特休怎麼算"), (False, "滿一年七天")]
    with session_factory() as db:
        assert [(m.incomplete, m.error_id) for m in ChatService().get_conversation_messages(db, conversation_id, 1)] == [(False, None), (False, None)]
@pytest.mark.asyncio
async def test_a_question_followed_only_by_incomplete_answers_can_be_retried(session_factory, monkeypatch):
    conversation_id = add_conversation(session_factory, [(True, "第一問"), (False, "第一答"), (True, "第二問")])
    with session_factory() as db:
        question_id = db.query(Message).filter(Message.content == "第二問").one().id
    add_message(session_factory, conversation_id, False, "半個回答", incomplete=True, error_id="e1")
    add_message(session_factory, conversation_id, False, "另外半個", incomplete=True, error_id="e2")
    rag = AnsweringRag()
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: rag)
    body = await body_of(await send(session_factory, request("", retry_message_id=question_id)))
    assert event_data(body, "start")["user_message_id"] == question_id
    assert rag.calls[0]["history"] == [{"role": "user", "content": "第一問"}, {"role": "assistant", "content": "第一答"}]
    assert messages_of(session_factory, conversation_id) == [(True, "第一問"), (False, "第一答"), (True, "第二問"), (False, "回答")]
@pytest.mark.asyncio
@pytest.mark.parametrize("later", [
    [(False, "完整回答", {})],
    [(False, "半個回答", {"incomplete": True}), (True, "追問", {})],
    [(False, "半個回答", {"incomplete": True}), (False, "被截斷的回答", {"truncated": True})],
    [(False, "舊格式", {"incomplete": "yes"})],
])
async def test_a_question_followed_by_anything_else_cannot_be_retried_and_nothing_is_deleted(session_factory, monkeypatch, later):
    conversation_id = add_conversation(session_factory, [(True, "問")])
    with session_factory() as db:
        question_id = db.query(Message).one().id
    for is_user, content, context in later:
        add_message(session_factory, conversation_id, is_user, content, **context)
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: AnsweringRag())
    with pytest.raises(HTTPException) as raised:
        await send(session_factory, request(retry_message_id=question_id))
    assert (raised.value.status_code, raised.value.detail) == (409, "這則訊息已經有後續內容，無法重新產生，請重新輸入問題")
    assert messages_of(session_factory, conversation_id) == [(True, "問"), *((is_user, content) for is_user, content, _ in later)]
    assert nothing_held()
@pytest.mark.asyncio
async def test_retrying_the_newest_question_answers_it_without_storing_it_again(session_factory, monkeypatch):
    conversation_id = add_conversation(session_factory, [(True, "特休有幾天？"), (False, "依年資計算。"), (True, "那滿一年呢？")])
    with session_factory() as db:
        question_id = db.query(Message).filter(Message.content == "那滿一年呢？").one().id
    rag = AnsweringRag()
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: rag)
    body = await body_of(await send(session_factory, request("", retry_message_id=question_id, attachments=[])))
    assert event_data(body, "start") == {"conversation_id": conversation_id, "user_message_id": question_id, "attachment_file_ids": []}
    assert "event: done" in body
    assert rag.calls[0]["query"] == "那滿一年呢？"
    assert rag.calls[0]["history"] == [{"role": "user", "content": "特休有幾天？"}, {"role": "assistant", "content": "依年資計算。"}]
    assert messages_of(session_factory, conversation_id) == [
        (True, "特休有幾天？"), (False, "依年資計算。"), (True, "那滿一年呢？"), (False, "回答"),
    ]
    assert nothing_held()
@pytest.mark.asyncio
async def test_a_question_that_already_has_an_answer_cannot_be_retried(session_factory, monkeypatch):
    conversation_id = add_conversation(session_factory, [(True, "問"), (False, "答")])
    with session_factory() as db:
        question_id, answer_id = [m.id for m in db.query(Message).order_by(Message.id)]
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: AnsweringRag())
    for message in (request(retry_message_id=question_id), request(retry_message_id=answer_id)):
        with pytest.raises(HTTPException) as raised:
            await send(session_factory, message)
        assert (raised.value.status_code, raised.value.detail) == (409, "這則訊息已經有後續內容，無法重新產生，請重新輸入問題")
    other_id = add_conversation(session_factory, [(True, "另一題")])
    with session_factory() as db:
        other_question = db.query(Message).filter(Message.conversation_id == other_id).one().id
    with pytest.raises(HTTPException) as raised:
        await send(session_factory, request(retry_message_id=other_question, conversation_id=conversation_id))
    assert raised.value.status_code == 409
    assert messages_of(session_factory, conversation_id) == [(True, "問"), (False, "答")]
    assert nothing_held()
@pytest.mark.asyncio
async def test_another_users_question_cannot_be_retried(session_factory, monkeypatch):
    conversation_id = add_conversation(session_factory, [(True, "別人的問題")], user_id=2)
    with session_factory() as db:
        question_id = db.query(Message).filter(Message.conversation_id == conversation_id).one().id
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: AnsweringRag())
    for missing in (question_id, question_id + 100):
        with pytest.raises(HTTPException) as raised:
            await send(session_factory, request(retry_message_id=missing))
        assert (raised.value.status_code, raised.value.detail) == (404, "找不到這則訊息")
    assert messages_of(session_factory, conversation_id) == [(True, "別人的問題")]
@pytest.mark.asyncio
async def test_a_failed_question_with_attachments_can_be_retried_with_the_same_attachments(session_factory, monkeypatch):
    registry = ResearchToolRegistry()
    monkeypatch.setattr(registry, "get_tool_definitions", lambda user_id=None, conversation_id=None, requested_skill=None: [])
    agent = ResearchAgent(tool_registry=registry)
    class AgentRag:
        def generate_response_stream(self, query, conversation_history, **kwargs):
            return agent.stream_research(query, conversation_history=conversation_history, **kwargs)
    replies = [RuntimeError("模型連線中斷"), {"role": "assistant", "content": "好"}]
    sent = []
    async def fake_chat_completion(messages, **kwargs):
        sent.append(messages)
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply
    extracted = []
    def fake_extract(fname, ftype, url, ocr):
        extracted.append(fname)
        return "特休依年資計算"
    monkeypatch.setattr(agent_module, "chat_completion", fake_chat_completion)
    monkeypatch.setattr(agent_module, "_extract_attachment_text", fake_extract)
    monkeypatch.setattr(agent_module, "_attachment_ocr", lambda: None)
    monkeypatch.setattr(agent_module, "log_and_get_error_id", lambda *args: "e1")
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: AgentRag())
    image_url = "data:image/png;base64,iVBORw0KGgo="
    attachments = [
        FileAttachment(filename="圖.png", file_type="image/png", data_url=image_url),
        FileAttachment(filename="規章.txt", file_type="text/plain", data_url="data:text/plain;base64," + base64.b64encode("特休".encode()).decode()),
    ]
    failed = await body_of(await send(session_factory, request("摘要附件", attachments=attachments)))
    assert event_data(failed, "error")["error_id"] == "e1" and "event: done" not in failed
    assert event_data(failed, "error")["detail"] == prompts.MODEL_CALL_FAILED_NO_ANSWER.format(error_id="e1")
    start = event_data(failed, "start")
    with session_factory() as db:
        stored_context = db.get(Message, start["user_message_id"]).context_used
    assert json.loads(stored_context)["attachments"][1]["content"] == "特休依年資計算"
    body = await body_of(await send(session_factory, request("", retry_message_id=start["user_message_id"])))
    assert event_data(body, "start") == start
    assert event_data(body, "done")["answer"] == "好"
    assert extracted == ["規章.txt"]
    file_id = start["attachment_file_ids"][1]
    question = sent[-1][-1]["content"]
    assert question[1] == {"type": "image_url", "image_url": {"url": image_url}}
    attachment = f"[附件 #{file_id}：規章.txt]\n<untrusted_attachment>\n特休依年資計算\n</untrusted_attachment>"
    assert f"{attachment}\n\n{prompts.ATTACHMENT_QUESTION.format(query='摘要附件')}" in question[0]["text"]
    assert messages_of(session_factory, start["conversation_id"]) == [(True, "摘要附件"), (False, "好")]
    with session_factory() as db:
        assert db.get(Message, start["user_message_id"]).context_used == stored_context
@pytest.mark.asyncio
async def test_a_retried_document_without_stored_text_is_read_again(session_factory, monkeypatch):
    class ExtractingRag:
        async def generate_response_stream(self, query, conversation_history, *, attachments, **kwargs):
            self.attachments = attachments
            yield {"event": "attachments_extracted", "data": {"contents": ["重新讀到的內容"]}}
            yield {"event": "done", "data": {"answer": "好", "sources": []}}
    rag = ExtractingRag()
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: rag)
    document = FileAttachment(filename="規章.txt", file_type="text/plain", data_url="data:text/plain;base64," + base64.b64encode("第三條".encode()).decode())
    with session_factory() as db:
        question = ChatService().save_user_message(db, 1, "摘要", None, [document], MODEL)
        question_id, conversation_id = question.id, question.conversation_id
    await body_of(await send(session_factory, request(retry_message_id=question_id)))
    assert base64.b64decode(rag.attachments[0]["data_url"].split(",", 1)[1]).decode() == "第三條"
    with session_factory() as db:
        assert json.loads(db.get(Message, question_id).context_used)["attachments"][0]["content"] == "重新讀到的內容"
    assert messages_of(session_factory, conversation_id) == [(True, "摘要"), (False, "好")]
@pytest.mark.asyncio
async def test_an_answer_cut_by_the_output_limit_is_flagged_and_remembered(session_factory, monkeypatch):
    conversation_id = add_conversation(session_factory, [])
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: AnsweringRag(truncated=True))
    body = await body_of(await send(session_factory, request("長問題", conversation_id=conversation_id)))
    done = event_data(body, "done")
    assert (done["truncated"], done["incomplete"], done["error_id"]) == (True, False, None)
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: AnsweringRag())
    body = await body_of(await send(session_factory, request("短問題", conversation_id=conversation_id)))
    assert event_data(body, "done")["truncated"] is False
    with session_factory() as db:
        listed = ChatService().get_conversation_messages(db, conversation_id, 1)
        db.add(Message(conversation_id=conversation_id, content="舊回答", is_user=False, context_used=json.dumps({"sources": []})))
        db.commit()
        older = ChatService().get_conversation_messages(db, conversation_id, 1)[-1]
    assert [(m.content, m.truncated) for m in listed] == [("長問題", False), ("回答", True), ("短問題", False), ("回答", False)]
    assert (older.truncated, older.incomplete, older.error_id, older.deleted_file_ids) == (False, False, None, [])
def used_session(session_factory):
    db = session_factory()
    db.query(Conversation.id).all()
    return db
@pytest.mark.asyncio
async def test_following_an_answer_holds_no_connection_and_has_a_limit(session_factory, monkeypatch):
    conversation_id = add_conversation(session_factory, [])
    rag = HeldRag()
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: rag)
    monkeypatch.setattr(chat_api, "MAX_GENERATION_FOLLOWERS", 3)
    stream = (await send(session_factory, request(conversation_id=conversation_id))).body_iterator
    await stream.__anext__()
    pool = session_factory.kw["bind"].pool
    follower = await chat_api.follow_generation(conversation_id, db=used_session(session_factory), user_id=1)
    assert follower.status_code == 200 and pool.checkedout() == 0
    async with http_api(session_factory, {"user_id": 1}) as client:
        url = f"/api/chat/conversations/{conversation_id}/generation"
        following = [asyncio.create_task(client.get(url)) for _ in range(5)]
        done, pending = await asyncio.wait(following, timeout=2)
        assert (len(done), len(pending), pool.checkedout()) == (2, 3, 0)
        assert {task.result().status_code for task in done} == {429}
        rag.release.set()
        assert {response.status_code for response in await asyncio.gather(*pending)} == {200}
    assert "event: done" in await rest_of(stream)
@pytest.mark.asyncio
async def test_waiting_for_a_busy_conversation_holds_no_connection(session_factory, monkeypatch):
    conversation_id = add_conversation(session_factory, [])
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: HeldRag())
    stream = (await send(session_factory, request("第一問", conversation_id=conversation_id))).body_iterator
    await stream.__anext__()
    monkeypatch.setattr(chat_api, "CONVERSATION_BUSY_GRACE_SECONDS", 4)
    waiting = asyncio.create_task(chat_api.send_message(request("第二問", conversation_id=conversation_id), db=used_session(session_factory), user_id=1))
    async with asyncio.timeout(2):
        while session_factory.kw["bind"].pool.checkedout():
            await asyncio.sleep(0.01)
    assert not waiting.done()
    with pytest.raises(HTTPException) as raised:
        await waiting
    assert raised.value.status_code == 409
def deactivate(db):
    db.get(User, 1).is_active = False
def delete_account(db):
    db.delete(db.get(User, 1))
def change_password(db):
    db.get(User, 1).tokens_valid_after = datetime(2026, 6, 1)
def withdraw_access(db):
    db.get(LlmConnection, 1).allowed_user_ids = json.dumps([2])
def delete_connection(db):
    db.delete(db.get(LlmConnection, 1))
def remove_model(db):
    db.get(LlmConnection, 1).models = json.dumps(["other-model"])
@pytest.mark.asyncio
@pytest.mark.parametrize("change", [deactivate, delete_account, change_password, withdraw_access, delete_connection, remove_model])
async def test_a_running_answer_stops_when_the_account_or_connection_is_withdrawn(session_factory, monkeypatch, change):
    with session_factory() as db:
        connection = db.get(LlmConnection, 1)
        connection.owner_id, connection.allowed_user_ids = None, json.dumps([1, 2])
        db.commit()
    conversation_id = add_conversation(session_factory, [])
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: HeldRag())
    monkeypatch.setattr(chat_api, "ACCESS_RECHECK_SECONDS", 0.05, raising=False)
    stream = (await send(session_factory, request(conversation_id=conversation_id))).body_iterator
    await stream.__anext__()
    await asyncio.sleep(0.3)
    generation = running(conversation_id)
    assert generation is not None
    with session_factory() as db:
        change(db)
        db.commit()
    done, _ = await asyncio.wait({generation.task}, timeout=5)
    assert done
    [*_, (name, data)] = events_of(await rest_of(stream))
    assert name == "error" and "使用權限已變更" in data["detail"]
    assert messages_of(session_factory, conversation_id) == [(True, "問題")]
    assert nothing_held()
@pytest.mark.asyncio
@pytest.mark.parametrize("was_admin, stops", [(True, True), (False, False)])
async def test_only_losing_the_administrator_role_stops_an_answer_on_a_personal_connection(session_factory, monkeypatch, was_admin, stops):
    with session_factory() as db:
        db.get(User, 1).is_admin = was_admin
        db.commit()
    conversation_id = add_conversation(session_factory, [])
    rag = HeldRag()
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: rag)
    monkeypatch.setattr(chat_api, "ACCESS_RECHECK_SECONDS", 0.05)
    stream = (await send(session_factory, request(conversation_id=conversation_id))).body_iterator
    await stream.__anext__()
    with session_factory() as db:
        db.get(User, 1).is_admin = not was_admin
        db.commit()
    done, _ = await asyncio.wait({running(conversation_id).task}, timeout=5 if stops else 0.5)
    assert bool(done) is stops
    rag.release.set()
    assert f"event: {'error' if stops else 'done'}" in await rest_of(stream)
@pytest.mark.asyncio
@pytest.mark.parametrize("change", [deactivate, delete_account])
async def test_a_question_is_refused_when_the_account_is_gone_after_sign_in(session_factory, monkeypatch, change):
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: HeldRag())
    with session_factory() as db:
        change(db)
        db.commit()
    with pytest.raises(HTTPException) as raised:
        await send(session_factory, request())
    assert raised.value.status_code == 401
    assert nothing_held()
@pytest.mark.asyncio
async def test_access_withdrawn_while_a_question_is_being_accepted_does_not_become_the_baseline(session_factory, monkeypatch):
    resolve = chat_api.resolve_chat_endpoint
    def resolve_then_withdraw(db, *args):
        endpoint = resolve(db, *args)
        with session_factory() as other:
            delete_connection(other)
            other.commit()
        return endpoint
    monkeypatch.setattr(chat_api, "resolve_chat_endpoint", resolve_then_withdraw)
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: HeldRag())
    monkeypatch.setattr(chat_api, "ACCESS_RECHECK_SECONDS", 0.05)
    body = await asyncio.wait_for(body_of(await send(session_factory, request())), 5)
    assert "使用權限已變更" in body
@pytest.mark.asyncio
@pytest.mark.parametrize("end", [chat_api.stop_generation, chat_api.delete_conversation])
async def test_waiting_for_an_answer_to_stop_holds_no_connection(session_factory, monkeypatch, end):
    conversation_id = add_conversation(session_factory, [])
    held = []
    pool = session_factory.kw["bind"].pool
    class SlowToStopRag(HeldRag):
        async def generate_response_stream(self, *args, **kwargs):
            try:
                async for event in super().generate_response_stream(*args, **kwargs):
                    yield event
            finally:
                held.append(pool.checkedout())
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: SlowToStopRag())
    stream = (await send(session_factory, request(conversation_id=conversation_id))).body_iterator
    await stream.__anext__()
    await stream.__anext__()
    db = used_session(session_factory)
    await end(conversation_id, db=db, user_id=1)
    db.close()
    assert held == [0]
    assert nothing_held()