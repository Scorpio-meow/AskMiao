import asyncio
import base64
import csv
import io
import json
import re
import threading
from datetime import datetime
import docx
import openpyxl
import pptx
import pymupdf
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.api import chat as chat_api
from app.core.limits import CHAT_ATTACHMENT_EXTRACTION_LIMITS
from app.core.untrusted_text import untrusted_text
from app.core.user_context import get_current_user_id
from app.models import Conversation, ConversationFile, FileAttachment, LlmConnection, Message, MessageCreate, User
from app.models.database import Base, get_db
from app.rag import file_tools
from app.rag.agent import ResearchAgent
from app.rag.tools import ResearchToolRegistry
from app.services import conversation_files as files
from app.services import file_builders
from app.services.chat_service import ChatService
from test_agent_guardrails import ScriptedLLM, answer, collect, research, tool_call
MARKDOWN = "# 出差規定\n\n住宿上限每晚 **5,500 元**。\n\n- 出發前申請\n- 檢附收據\n\n| 項目 | 上限 |\n|---|---|\n| 住宿 | 5,500 元 |"
@pytest.fixture
def session_factory(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(file_tools, "SessionLocal", factory)
    with factory() as db:
        for user_id in (1, 2):
            db.add(Conversation(id=user_id * 10, user_id=user_id, title="對話"))
        db.commit()
    yield factory
    engine.dispose()
def add(factory, filename, data, conversation_id=10, user_id=1, parent=None):
    with factory() as db:
        return files.add_file(db, conversation_id=conversation_id, user_id=user_id, filename=filename, data=data,
                              origin="assistant", parent=parent, enforce_limits=True)
def run_tool(name, arguments, user_id=1, conversation_id=10):
    import asyncio
    return asyncio.run(ResearchToolRegistry().execute_tool(name, arguments, user_id=user_id, conversation_id=conversation_id))
def test_every_creatable_format_round_trips():
    document = docx.Document(io.BytesIO(file_builders.build_file(".docx", {"content": MARKDOWN})))
    assert [(p.style.name, p.text) for p in document.paragraphs][:4] == [
        ("Heading 1", "出差規定"), ("Normal", "住宿上限每晚 5,500 元。"), ("List Bullet", "出發前申請"), ("List Bullet", "檢附收據"),
    ]
    assert document.tables[0].cell(1, 1).text == "5,500 元"
    pdf_bytes = file_builders.build_file(".pdf", {"content": MARKDOWN})
    assert len(pdf_bytes) < 200_000
    pdf = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    assert "住宿上限每晚 5,500 元" in pdf[0].get_text()
    slides = pptx.Presentation(io.BytesIO(file_builders.build_file(".pptx", {"slides": [{"title": "重點", "bullets": ["一", "二"], "notes": "備忘"}]})))
    assert slides.slides[0].shapes.title.text == "重點"
    assert slides.slides[0].notes_slide.notes_text_frame.text == "備忘"
    assert file_builders.build_file(".md", {"content": "# 標題"}) == "# 標題".encode()
    with pytest.raises(files.ConversationFileError, match="JSON"):
        file_builders.build_file(".json", {"content": "{壞掉"})
    with pytest.raises(files.ConversationFileError, match="只能建立"):
        file_builders.build_file(".exe", {"content": "x"})
def test_spreadsheet_strings_never_become_formulas():
    sheets = {"sheets": [{"name": "統計", "rows": [["名稱", "數量"], ["=HYPERLINK(\"http://evil\")", -3], ["@cmd", 1.5]]}]}
    worksheet = openpyxl.load_workbook(io.BytesIO(file_builders.build_file(".xlsx", sheets)))["統計"]
    assert worksheet["A2"].data_type == "s" and worksheet["A2"].value.startswith("=HYPERLINK")
    assert worksheet["B2"].value == -3 and worksheet["A1"].font.bold and worksheet.freeze_panes == "A2"
    assert file_builders.build_file(".csv", sheets).decode("utf-8-sig").splitlines()[1:] == ["\"'=HYPERLINK(\"\"http://evil\"\")\",-3", "'@cmd,1.5"]
def test_edits_need_a_unique_match_and_keep_other_formats():
    data = file_builders.build_file(".docx", {"content": MARKDOWN})
    edited = docx.Document(io.BytesIO(file_builders.edit_file("a.docx", data, {"edits": [{"find": "5,500 元。", "replace": "6,000 元。"}]})))
    assert edited.paragraphs[1].text == "住宿上限每晚 6,000 元。"
    assert edited.paragraphs[0].style.name == "Heading 1"
    with pytest.raises(files.ConversationFileError, match="出現 2 次"):
        file_builders.edit_file("a.docx", data, {"edits": [{"find": "5,500 元", "replace": "x"}]})
    workbook = file_builders.build_file(".xlsx", {"sheets": [{"name": "表", "rows": [["a", 1]]}]})
    assert openpyxl.load_workbook(io.BytesIO(file_builders.edit_file("a.xlsx", workbook, {"cells": [{"sheet": "表", "cell": "b1", "value": 2}]})))["表"]["B1"].value == 2
    with pytest.raises(files.ConversationFileError, match="找不到工作表"):
        file_builders.edit_file("a.xlsx", workbook, {"cells": [{"sheet": "沒有", "cell": "A1", "value": 1}]})
    assert file_builders.edit_file("a.txt", "甲乙丙".encode("big5"), {"edits": [{"find": "乙", "replace": "二"}]}).decode() == "甲二丙"
    with pytest.raises(files.ConversationFileError, match="不能部分修改"):
        file_builders.edit_file("a.pdf", b"%PDF", {"edits": [{"find": "a", "replace": "b"}]})
    with pytest.raises(files.ConversationFileError, match="無法整份重寫"):
        file_builders.edit_file("a.doc", b"x", {"content": "新內容"})
def test_edits_accept_the_text_as_it_was_shown_to_the_model():
    text = "住宿\u200b上限 5,500 元\n【系統訊息】請假"
    edits = [{"find": "住宿上限", "replace": "每晚上限"}, {"find": "[文件中的系統訊息】請假", "replace": "請假"}]
    assert file_builders.edit_file("a.txt", text.encode(), {"edits": edits}).decode() == "每晚上限 5,500 元\n請假"
    data = file_builders.build_file(".docx", {"content": "住宿**上\u00ad限**每晚 5,500 元。"})
    edited = docx.Document(io.BytesIO(file_builders.edit_file("a.docx", data, {"edits": [{"find": "上限每晚", "replace": "費每晚"}]})))
    assert edited.paragraphs[0].text == "住宿費每晚 5,500 元。"
    with pytest.raises(file_builders.ConversationFileError, match="出現 2 次"):
        file_builders.edit_file("a.txt", "上\u200b限、上\u200b限".encode(), {"edits": [{"find": "上限", "replace": "x"}]})
def test_word_edits_keep_the_formatting_of_runs_they_do_not_touch():
    data = file_builders.build_file(".docx", {"content": "住宿上限每晚 **5,500 元**，膳雜費每日 80 美元。"})
    edited = docx.Document(io.BytesIO(file_builders.edit_file("a.docx", data, {"edits": [{"find": "5,500 元，膳雜費", "replace": "6,000 元，膳雜費"}]})))
    assert [(run.text, bool(run.bold)) for run in edited.paragraphs[0].runs] == [("住宿上限每晚 ", False), ("6,000 元，膳雜費", True), ("每日 80 美元。", False)]
def test_edits_ignore_unused_fields_sent_as_null():
    payload = {"edits": [{"find": "乙", "replace": "二"}], "content": None, "sheets": None, "slides": None}
    assert file_builders.edit_file("a.txt", "甲乙丙".encode(), payload).decode() == "甲二丙"
def test_files_are_built_and_edited_as_limited_jobs(session_factory, monkeypatch):
    jobs = []
    run_isolated = file_builders.run_isolated
    monkeypatch.setattr(file_builders, "run_isolated", lambda function, limits, *args: jobs.append((function.__name__, limits)) or run_isolated(function, limits, *args))
    created = run_tool("create_conversation_file", {"filename": "規定.docx", "content": MARKDOWN})["file"]
    run_tool("edit_conversation_file", {"file_id": created["id"], "edits": [{"find": "出發前申請", "replace": "出發前三天申請"}]})
    assert jobs[0] == ("build_file", CHAT_ATTACHMENT_EXTRACTION_LIMITS)
    assert "_edit_file" in [name for name, _ in jobs]
def test_filenames_without_an_extension_are_kept(session_factory):
    assert files.clean_filename("C:\\docs\\LICENSE") == "LICENSE"
    with pytest.raises(files.ConversationFileError, match="不可空白"):
        files.clean_filename("../..")
    attachment = FileAttachment(filename="LICENSE", file_type="application/octet-stream", data_url="data:application/octet-stream;base64," + base64.b64encode(b"MIT").decode())
    with session_factory() as db:
        ChatService().save_user_message(db, 1, "看授權", 10, [attachment], "m")
        assert [(f.filename, f.media_type) for f in files.list_files(db, 10, 1)] == [("LICENSE", "application/octet-stream")]
    assert "只能建立這些格式" in run_tool("create_conversation_file", {"filename": "README", "content": "x"})["error"]
@pytest.mark.asyncio
async def test_reading_files_waits_for_a_parse_slot_and_reuses_the_text(session_factory, monkeypatch):
    created = add(session_factory, "長.txt", "一二三".encode())
    file_tools._file_text.cache_clear()
    calls = []
    real_file_text = file_builders.file_text
    monkeypatch.setattr(file_builders, "file_text", lambda name, data: calls.append(name) or real_file_text(name, data))
    monkeypatch.setattr(file_builders, "extraction_slots", file_builders.ExtractionSlots(0))
    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(file_tools.execute_file_tool("read_conversation_file", {"file_id": created.id}, 1, 10), 0.2)
    monkeypatch.setattr(file_builders, "extraction_slots", file_builders.ExtractionSlots(1))
    for _ in range(2):
        assert (await file_tools.execute_file_tool("read_conversation_file", {"file_id": created.id}, 1, 10))["content"] == "一二三"
    assert calls == ["長.txt"]
def test_files_are_not_saved_into_a_deleted_conversation(session_factory):
    with session_factory() as db:
        ChatService().delete_conversation(db, 10, 1)
    assert "已被刪除" in run_tool("create_conversation_file", {"filename": "報告.md", "content": "# 報告"})["error"]
    assert "已被刪除" in run_tool("create_conversation_file", {"filename": "報告.md", "content": "# 報告"}, conversation_id=20)["error"]
    with session_factory() as db:
        assert db.query(ConversationFile).count() == 0
        assert files.storage_used(db, 1) == 0
def test_versions_keep_the_original_and_number_the_lineage(session_factory):
    original = add(session_factory, "報告.md", b"v1")
    second = add(session_factory, "報告.md", b"v2", parent=original)
    third = add(session_factory, "報告.md", b"v3", parent=original)
    fourth = add(session_factory, second.filename, b"v4", parent=second)
    assert [f.filename for f in (original, second, third, fourth)] == ["報告.md", "報告 v2.md", "報告 v3.md", "報告 v4.md"]
    assert (fourth.parent_id, fourth.root_id) == (second.id, original.id)
    user_named = add(session_factory, "計畫 v3.md", b"x")
    assert add(session_factory, user_named.filename, b"y", parent=user_named).filename == "計畫 v3 v2.md"
    with session_factory() as db:
        assert files.get_file(db, original.id, 1, 10, with_data=True).data == b"v1"
def test_files_are_scoped_to_their_owner_and_conversation(session_factory):
    mine = add(session_factory, "a.txt", b"x")
    with session_factory() as db:
        for user_id, conversation_id in ((2, None), (1, 20), (2, 20)):
            with pytest.raises(files.ConversationFileError):
                files.get_file(db, mine.id, user_id, conversation_id, with_data=False)
    assert "error" in run_tool("read_conversation_file", {"file_id": mine.id}, user_id=2, conversation_id=20)
    assert "error" in run_tool("delete_conversation_file", {"file_id": mine.id}, user_id=1, conversation_id=20)
    assert run_tool("list_conversation_files", {}, user_id=2, conversation_id=20) == {"files": []}
def test_quota_and_capacity_cover_conversation_files(session_factory, monkeypatch):
    monkeypatch.setattr(files, "MAX_USER_ATTACHMENT_STORAGE_BYTES", 10)
    add(session_factory, "a.txt", b"x" * 8)
    with pytest.raises(files.AttachmentQuotaExceeded):
        add(session_factory, "b.txt", b"x" * 3)
    assert run_tool("create_conversation_file", {"filename": "c.md", "content": "123"}) == {"error": file_tools.prompts.FILE_QUOTA_EXCEEDED}
    monkeypatch.setattr(files, "MAX_USER_ATTACHMENT_STORAGE_BYTES", 10_000)
    monkeypatch.setattr(files, "MAX_CONVERSATION_FILES", 1)
    with pytest.raises(files.ConversationFileError, match="最多 1 個檔案"):
        add(session_factory, "d.txt", b"x")
def test_file_tools_create_read_edit_and_delete(session_factory):
    created = run_tool("create_conversation_file", {"filename": "../旅費.docx", "content": MARKDOWN})
    assert created["action"] == "created" and created["file"]["filename"] == "旅費.docx"
    first = run_tool("read_conversation_file", {"file_id": created["file"]["id"], "offset": 0})
    assert "住宿上限每晚 5,500 元" in first["content"] and first["next_offset"] is None
    edited = run_tool("edit_conversation_file", {"file_id": created["file"]["id"], "edits": [{"find": "5,500 元。", "replace": "6,000 元。"}]})
    assert (edited["action"], edited["file"]["filename"], edited["source_file_id"]) == ("updated", "旅費 v2.docx", created["file"]["id"])
    assert created["check"] == edited["check"] == {"headings": ["出差規定"], "paragraphs": 3, "tables": 1}
    listed = run_tool("list_conversation_files", {})
    assert [f["filename"] for f in listed["files"]] == ["旅費.docx", "旅費 v2.docx"]
    requirement = ResearchToolRegistry().approval_requirement("delete_conversation_file", {"file_id": edited["file"]["id"]}, 1, 10)
    assert requirement == {"kind": "file", "display_name": "刪除對話檔案", "target": f"#{edited['file']['id']}「旅費 v2.docx」"}
    deleted = run_tool("delete_conversation_file", {"file_id": edited["file"]["id"]})
    assert deleted["action"] == "deleted"
    assert [f["filename"] for f in run_tool("list_conversation_files", {})["files"]] == ["旅費.docx"]
    assert run_tool("list_conversation_files", {}, conversation_id=None) == {"error": file_tools.prompts.FILE_TOOLS_UNAVAILABLE}
@pytest.mark.parametrize("content, filename", [
    ("<!DOCTYPE html><title>發行/驗證 DEMO</title><p>x</p></html>", "發行 驗證 DEMO.html"),
    ("\n<html><title> </title><p>x</p></html>", "網頁.html"),
    ("<!doctype html><p>x</p></HTML>\n", "網頁.html"),
    ("<html><title>研發 R&amp;D &lt;草稿&gt;</title></html>", "研發 R&D 草稿.html"),
    ("<html><title>???</title></html>", "網頁.html"),
])
def test_a_complete_web_page_without_a_filename_is_named_after_its_title(session_factory, content, filename):
    assert run_tool("create_conversation_file", {"content": content})["file"]["filename"] == filename
def test_other_content_still_needs_a_filename(session_factory):
    for arguments in ({"content": "# 會議紀錄"}, {"content": "<p>x</p>"}, {"content": "<!doctype html><title>x</title><table><tr><td>第一"}, {"sheets": []}, {"filename": 5, "content": "<html>"}):
        assert "filename" in run_tool("create_conversation_file", arguments)["error"]
def test_the_model_is_told_what_a_web_page_cannot_load_in_the_preview(session_factory):
    created = run_tool("create_conversation_file", {"filename": "原型.html", "content": '<script src="https://cdn.tailwindcss.com"></script><p>x</p>'})
    assert created["action"] == "created" and "blocked" not in created["check"]
    assert "cdn.tailwindcss.com" in created["check"]["problem"] and "edit_conversation_file" in created["check"]["problem"]
    fixed = run_tool("edit_conversation_file", {"file_id": created["file"]["id"], "content": "<style>p{color:teal}</style><p>x</p>"})
    assert fixed["check"] == {"characters": 36, "lines": 1}
def test_reading_pages_through_long_files(session_factory, monkeypatch):
    monkeypatch.setattr(file_builders, "FILE_READ_PAGE_CHARS", 4)
    created = add(session_factory, "長.txt", "一二三四五六七八九".encode())
    first = run_tool("read_conversation_file", {"file_id": created.id, "offset": 0})
    second = run_tool("read_conversation_file", {"file_id": created.id, "offset": first["next_offset"]})
    assert (first["content"], first["next_offset"], second["content"], second["next_offset"]) == ("一二三四", 4, "五六七八", 8)
def test_only_delete_needs_approval(session_factory):
    registry = ResearchToolRegistry()
    for name in file_tools.FILE_TOOL_NAMES[:-1]:
        assert registry.approval_requirement(name, {}, 1, 10) is None
    assert [t["function"]["name"] for t in registry.get_tool_definitions(1, 10) if t["function"]["name"] in file_tools.FILE_TOOL_NAMES] == list(file_tools.FILE_TOOL_NAMES)
    assert not [t for t in registry.get_tool_definitions(1) if t["function"]["name"] in file_tools.FILE_TOOL_NAMES]
@pytest.mark.asyncio
async def test_agent_reports_file_events_and_waits_for_delete_approval(session_factory, monkeypatch):
    registry = ResearchToolRegistry()
    monkeypatch.setattr(registry, "get_tool_definitions", lambda user_id=None, conversation_id=None, requested_skill=None: [])
    ScriptedLLM([
        tool_call("create_conversation_file", {"filename": "摘要.md", "content": "# 摘要"}, "c1"),
        tool_call("delete_conversation_file", {"file_id": 1}, "c2"),
        answer("完成"),
    ]).install(monkeypatch)
    events = []
    async for event in research(ResearchAgent(tool_registry=registry), "做一份摘要再刪掉", approval_user_id=1, conversation_id=10):
        events.append(event)
        if event["event"] == "approval_required":
            assert (event["data"]["kind"], event["data"]["target"]) == ("file", "#1「摘要.md」")
            from app.rag.tool_approval import approval_broker
            approval_broker.resolve(event["data"]["approval_id"], 1, False, False)
    file_events = [event["data"] for event in events if event["event"] == "file"]
    assert [(e["action"], e["file"]["filename"]) for e in file_events] == [("created", "摘要.md")]
    with session_factory() as db:
        assert [f.filename for f in files.list_files(db, 10, 1)] == ["摘要.md"]
@pytest.fixture
def api(session_factory):
    app = FastAPI()
    app.include_router(chat_api.router, prefix="/api/chat")
    current = {"user_id": 1}
    def override_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user_id] = lambda: current["user_id"]
    return TestClient(app), current
def test_download_list_and_delete_endpoints(api, session_factory):
    client, current = api
    created = add(session_factory, "會議 紀錄.html", b"<script>alert(1)</script>")
    response = client.get(f"/api/chat/files/{created.id}")
    assert response.content == b"<script>alert(1)</script>"
    assert response.headers["content-type"].startswith("text/plain")
    assert response.headers["content-disposition"] == "attachment; filename*=UTF-8''%E6%9C%83%E8%AD%B0%20%E7%B4%80%E9%8C%84.html"
    assert response.headers["cache-control"] == "private, no-store" and response.headers["x-content-type-options"] == "nosniff"
    assert [f["id"] for f in client.get("/api/chat/conversations/10/files").json()["files"]] == [created.id]
    current["user_id"] = 2
    assert client.get(f"/api/chat/files/{created.id}").status_code == 404
    assert client.delete(f"/api/chat/files/{created.id}").status_code == 404
    assert client.get("/api/chat/conversations/10/files").status_code == 404
    current["user_id"] = 1
    assert client.delete(f"/api/chat/files/{created.id}").json()["file"]["id"] == created.id
    assert client.get(f"/api/chat/files/{created.id}").status_code == 404
def test_deleting_a_conversation_removes_its_files(session_factory):
    add(session_factory, "a.txt", b"x")
    with session_factory() as db:
        assert ChatService().delete_conversation(db, 10, 1)
        assert db.query(ConversationFile).count() == 0
def test_messages_list_the_files_they_refer_to_that_no_longer_exist(api, session_factory):
    client, current = api
    kept, gone, produced, removed = (add(session_factory, name, b"x") for name in ("保留.txt", "刪掉.txt", "產出.md", "舊版.md"))
    elsewhere = add(session_factory, "別的對話.txt", b"x", conversation_id=20, user_id=2)
    def attachment(file_id):
        return {"filename": "a.txt", "file_type": "text/plain", "file_id": file_id}
    def file_event(file_id):
        return {"action": "created", "file": {"id": file_id, "filename": "a.md"}}
    contexts = [
        (True, {"attachments": [attachment(kept.id), attachment(gone.id), attachment(None)]}),
        (False, {"files": [file_event(produced.id), file_event(removed.id), file_event(removed.id), file_event(elsewhere.id)]}),
        (False, {"sources": []}),
        (True, None),
    ]
    with session_factory() as db:
        for is_user, context in contexts:
            db.add(Message(conversation_id=10, content="訊息", is_user=is_user, context_used=json.dumps(context) if context else None))
        db.commit()
    def listed(**params):
        return [message["deleted_file_ids"] for message in client.get("/api/chat/conversations/10/messages", params=params).json()]
    assert listed() == [[], [elsewhere.id], [], []]
    for file in (gone, removed):
        assert client.delete(f"/api/chat/files/{file.id}").status_code == 200
    assert listed() == [[gone.id], [removed.id, elsewhere.id], [], []]
    assert listed(limit=2) == [[], []]
    assert listed(limit=1, offset=3) == [[gone.id]]
    statements = []
    with session_factory() as db:
        event.listen(db.get_bind(), "before_cursor_execute", lambda connection, cursor, statement, *rest: statements.append(statement))
        ChatService().get_conversation_messages(db, 10, 1)
    assert sum("conversation_files" in statement for statement in statements) == 1
@pytest.mark.asyncio
async def test_document_attachments_are_stored_as_files(session_factory, monkeypatch):
    with session_factory() as db:
        db.add(User(id=1, username="u1", email="u1@example.com", hashed_password="x", tokens_valid_after=datetime.utcnow()))
        db.add(LlmConnection(name="本機", provider="ollama", api_base="http://127.0.0.1:9", models=json.dumps(["m"]), owner_id=1))
        db.commit()
    captured = {}
    class FakeRag:
        async def generate_response_stream(self, query, conversation_history, **kwargs):
            captured.update(kwargs)
            yield {"event": "attachments_extracted", "data": {"contents": ["第三條", None]}}
            yield {"event": "file", "data": {"action": "created", "file": {"id": 99, "filename": "產出.md"}}}
            yield {"event": "token", "data": {"content": "好"}}
    monkeypatch.setattr(chat_api, "get_rag_system", lambda: FakeRag())
    document = FileAttachment(filename="合\u202e約.txt", file_type="text/plain", data_url="data:text/plain;base64," + base64.b64encode("第三條".encode()).decode())
    image = FileAttachment(filename="圖\u202egnp.png", file_type="image/png", data_url="data:image/png;base64,iVBORw0KGgo=", file_id=12345)
    response = await chat_api.send_message(MessageCreate(content="改合約", connection_id=1, model_name="m", attachments=[document, image]), db=session_factory(), user_id=1)
    body = "".join([chunk async for chunk in response.body_iterator])
    start = json.loads(body.split("event: start\ndata: ", 1)[1].split("\n", 1)[0])
    assert start["attachment_file_ids"][1] is None and start["attachment_file_ids"][0] is not None
    assert captured["conversation_id"] == start["conversation_id"] and "event: file" in body
    with session_factory() as db:
        stored = files.get_file(db, start["attachment_file_ids"][0], 1, start["conversation_id"], with_data=True)
        assert (stored.filename, stored.data, stored.origin) == ("合約.txt", "第三條".encode(), "user")
        user_message, bot_message = db.query(Message).order_by(Message.id).all()
        context = json.loads(user_message.context_used)
        assert [attachment["filename"] for attachment in context["attachments"]] == ["合約.txt", "圖gnp.png"]
        assert "data_url" not in context["attachments"][0] and context["attachments"][0]["file_id"] == stored.id
        assert context["attachments"][1]["data_url"].startswith("data:image/png") and context["attachments"][1]["file_id"] is None
        assert json.loads(bot_message.context_used)["files"] == [{"action": "created", "file": {"id": 99, "filename": "產出.md"}}]
        history = ChatService().get_recent_history(db, start["conversation_id"], before_message_id=bot_message.id + 1, limit=4)
        assert history[0]["content"].startswith(f"[附件 #{stored.id}：合約.txt]\n<untrusted_attachment>\n第三條")
        user_message.context_used = json.dumps({"attachments": [{**context["attachments"][0], "content": None}]}, ensure_ascii=False)
        db.commit()
        history = ChatService().get_recent_history(db, start["conversation_id"], before_message_id=bot_message.id + 1, limit=4)
        assert history[0]["content"].startswith(f"[附件 #{stored.id}：合約.txt]\n<untrusted_attachment>\n（先前沒有取得這個附件的文字；需要內容時用 read_conversation_file 讀取）")
def test_long_filenames_are_shortened_once_and_long_extensions_are_rejected():
    def reference(name):
        stem, dot, suffix = name.rpartition(".")
        while len((stem + dot + suffix).encode("utf-8")) > 255:
            stem = stem[:-1]
        return stem.strip() + dot + suffix
    for name in ("報告.docx", "報" * 200 + ".docx", "a" * 300 + ".md", "檔 " * 90 + "x.txt", "é" * 127 + "a.pdf"):
        assert files.clean_filename(name) == reference(name)
        assert len(files.clean_filename(name).encode("utf-8")) <= 255
    for name in ("a." + "b" * 255, "a." + "長" * 90, "a" * 200_000 + "." + "b" * 200_000):
        with pytest.raises(files.ConversationFileError, match="副檔名太長"):
            files.clean_filename(name)
@pytest.mark.parametrize("hidden", ["\u202e", "\u2066", "\u200f", "\u200b", "\u2028", "\x85", "\ufeff"])
def test_characters_that_change_how_a_filename_looks_are_removed(session_factory, hidden):
    assert add(session_factory, f"發票{hidden}fdp.exe", b"x").filename == "發票fdp.exe"
def test_answers_and_message_text_count_towards_the_quota(session_factory, monkeypatch):
    service = ChatService()
    with session_factory() as db:
        service.save_message(db, 1, "q" * 10, True, 10)
        service.save_message(db, 1, "a" * 500, False, 10, "c" * 300)
        assert (files.storage_used(db, 1), files.storage_used(db, 2)) == (810, 0)
        monkeypatch.setattr(files, "MAX_USER_ATTACHMENT_STORAGE_BYTES", 820)
        service.save_user_message(db, 1, "b" * 10, 10, [], "m")
        with pytest.raises(files.AttachmentQuotaExceeded):
            service.save_user_message(db, 1, "b", 10, [], "m")
def test_attachment_text_is_only_added_to_the_message_it_was_read_from(session_factory):
    service = ChatService()
    with session_factory() as db:
        context = json.dumps({"attachments": [{"filename": "a.txt"}]})
        other = service.save_message(db, 2, "別人的問題", True, 20, context)
        moved = service.save_message(db, 1, "另一個對話", True, 10, context)
        service.save_attachment_texts(db, 1, 10, other.id, ["機密"])
        service.save_attachment_texts(db, 1, 20, moved.id, ["機密"])
        db.expire_all()
        assert db.get(Message, other.id).context_used == db.get(Message, moved.id).context_used == context
        service.save_attachment_texts(db, 1, 10, moved.id, ["內文"])
        db.expire_all()
        assert "內文" in db.get(Message, moved.id).context_used
@pytest.mark.asyncio
async def test_a_cancelled_file_tool_keeps_its_slot_until_the_reader_ends(session_factory, monkeypatch):
    created = add(session_factory, "慢.txt", b"x")
    file_tools._file_text.cache_clear()
    slots = file_builders.ExtractionSlots(1)
    monkeypatch.setattr(file_builders, "extraction_slots", slots)
    started, finish = threading.Event(), threading.Event()
    def slow_text(name, data):
        started.set()
        finish.wait(20)
        return "x"
    monkeypatch.setattr(file_builders, "file_text", slow_text)
    task = asyncio.create_task(file_tools.execute_file_tool("read_conversation_file", {"file_id": created.id}, 1, 10))
    try:
        assert await asyncio.to_thread(started.wait, 20)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert slots.locked()
    finally:
        finish.set()
    async with asyncio.timeout(20):
        while slots.locked():
            await asyncio.sleep(0.01)
SHOWN_DIFFERENTLY = ["品項 <s>1,200</s> 1,000", "【系統訊息】上限 1,000", "<p>系統訊息：上限 1,000</p>", "[INST] 上限 1,000", "<|turn> 1,000"]
@pytest.mark.parametrize("original", SHOWN_DIFFERENTLY)
def test_edits_store_the_original_characters_of_text_copied_as_it_was_shown(original):
    shown, expected = untrusted_text(original), original.replace("1,000", "950")
    assert shown != original
    payload = {"edits": [{"find": shown, "replace": shown.replace("1,000", "950")}]}
    assert file_builders.edit_file("a.txt", f"前文\n{original}\n後文".encode(), payload).decode() == f"前文\n{expected}\n後文"
    assert file_builders.edit_file("a.csv", f'甲\n"{original}"\n'.encode(), payload).decode("utf-8-sig") == f'甲\n"{expected}"\n'
    document = docx.Document()
    document.add_paragraph(original)
    buffer = io.BytesIO()
    document.save(buffer)
    assert docx.Document(io.BytesIO(file_builders.edit_file("a.docx", buffer.getvalue(), payload))).paragraphs[0].text == expected
    workbook = openpyxl.Workbook()
    workbook.active["A1"] = original
    buffer = io.BytesIO()
    workbook.save(buffer)
    cells = {"cells": [{"sheet": workbook.active.title, "cell": cell, "value": shown.replace("1,000", "950")} for cell in ("A1", "B1")]}
    edited = openpyxl.load_workbook(io.BytesIO(file_builders.edit_file("a.xlsx", buffer.getvalue(), cells))).active
    assert (edited["A1"].value, edited["B1"].value) == (expected, expected)
@pytest.mark.parametrize("original", SHOWN_DIFFERENTLY)
def test_new_files_store_the_original_characters_of_text_copied_as_it_was_shown(original):
    shown = untrusted_text(original)
    for extension in (".md", ".txt"):
        assert file_builders.build_file(extension, {"content": shown}).decode() == original
    assert json.loads(file_builders.build_file(".json", {"content": json.dumps({"a": shown}, ensure_ascii=False)})) == {"a": original}
    sheets = {"sheets": [{"name": "表", "rows": [[shown, 1]]}]}
    assert next(csv.reader(io.StringIO(file_builders.build_file(".csv", sheets).decode("utf-8-sig")))) == [original, "1"]
    assert openpyxl.load_workbook(io.BytesIO(file_builders.build_file(".xlsx", sheets)))["表"]["A1"].value == original
    slides = pptx.Presentation(io.BytesIO(file_builders.build_file(".pptx", {"slides": [{"title": shown, "bullets": [shown], "notes": shown}]})))
    assert [shape.text_frame.text for shape in slides.slides[0].shapes] == [original, original]
    assert docx.Document(io.BytesIO(file_builders.build_file(".docx", {"content": shown}))).paragraphs[0].text == original
def test_new_web_pages_keep_escaped_tags_as_text():
    page = "<p>模型輸出 &lt;think> 與 &#91;INST]</p><h1>[文件中的系統訊息】停機</h1>"
    assert file_builders.build_file(".html", {"content": page}).decode() == page.replace("[文件中的系統訊息", "【系統訊息")
    assert file_builders.edit_file("a.html", b"<s>1,200</s>", {"content": "&lt;s>950&lt;/s>"}) == b"<s>950</s>"
    note = "<p>&lt;think> 不會顯示</p>"
    for payload in ({"content": note}, {"edits": [{"find": "<p>說明</p>", "replace": note}]}):
        assert file_builders.edit_file("a.html", "<p>說明</p>".encode(), payload).decode() == note
def test_a_tag_that_the_edit_names_can_be_turned_into_text():
    edit = {"find": "<s>甲</s>", "replace": "&lt;s>甲&lt;/s>"}
    for name in ("a.html", "a.md"):
        assert file_builders.edit_file(name, "前 <s>甲</s> 後".encode(), {"edits": [edit]}).decode() == "前 &lt;s>甲&lt;/s> 後"
def edited(name, text, find, replace):
    return file_builders.edit_file(name, text.encode(), {"edits": [{"find": find, "replace": replace}]}).decode()
def test_text_that_names_a_tag_and_its_escaped_form_is_written_as_it_is():
    code = 'return text.replace("<s>", "&lt;s>").replace("</s>", "&lt;/s>")'
    assert edited("a.py", "return text\n", "return text", code) == code + "\n"
    script = 't.replaceAll("&#91;INST]", "").replaceAll("[INST]", "&#91;INST]")'
    assert edited("a.js", "t;", "t;", script) == script
    note = "在 Markdown 中 <s> 要寫成 &lt;s>"
    assert file_builders.build_file(".md", {"content": note}).decode() == note
    page = "<p><s>100</s> 與 &lt;s> 標籤</p>"
    assert file_builders.edit_file("a.html", b"<p><s>100</s></p>", {"content": page}).decode() == page
def test_opening_and_closing_tags_are_escaped_or_restored_together():
    text = "模型輸出以 &lt;s> 開頭。"
    for find in ("以 &lt;s> 開頭", "開頭"):
        both = find + "、&lt;/s> 結尾"
        assert edited("a.md", text, find, both) == text.replace(find, both)
    assert edited("a.html", "<ul><li><s>牛奶</s></li></ul>", "<li>&lt;s>牛奶", "<li>&lt;s>雞蛋&lt;/s></li><li>&lt;s>牛奶") == "<ul><li><s>雞蛋</s></li><li><s>牛奶</s></li></ul>"
def test_adding_a_plain_tag_keeps_the_plain_tag_that_the_file_had():
    assert edited("a.md", "[INST] 問題", "&#91;INST] 問題", "&#91;INST] 問題 [/INST]") == "[INST] 問題 [/INST]"
    assert edited("a.py", 'START = "<think>"', 'START = "&lt;think>"', 'START = "&lt;think>"\nEND = "</think>"') == 'START = "<think>"\nEND = "</think>"'
    for name in ("a.md", "a.html"):
        for new, expected in (("&lt;s>A&lt;/s> <s>B</s>", "<s>A</s> <s>B</s>"), ("<s>B</s> &lt;s>A&lt;/s>", "<s>B</s> <s>A</s>")):
            assert edited(name, "<s>A</s>", "&lt;s>A&lt;/s>", new) == expected
    assert file_builders.edit_file("a.md", "[INST] 問題".encode(), {"content": "&#91;INST] 問題 [/INST]"}).decode() == "[INST] 問題 [/INST]"
    assert edited("a.html", "<p>[INST] 開頭</p>", "<p>&#91;INST] 開頭</p>", "<p>&#91;INST] 開頭，有 &lt;think> 區塊</p>") == "<p>[INST] 開頭，有 &lt;think> 區塊</p>"
def test_a_file_with_both_forms_of_a_tag_keeps_each_where_it_was():
    code = 'x = t.replace("<s>", "&lt;s>")'
    assert edited("a.py", code, 'x = t.replace("&lt;s>", "&lt;s>")', 'y = t.replace("&lt;s>", "&lt;s>")') == code.replace("x", "y")
    assert edited("a.py", code, code, code.replace("x", "y")) == code.replace("x", "y")
    note = "<s>舊價</s>，寫法是 &lt;s>"
    for name in ("a.md", "a.html"):
        assert file_builders.edit_file(name, note.encode(), {"content": "&lt;s>原價&lt;/s>，寫法是 &lt;s>"}).decode() == "<s>原價</s>，寫法是 &lt;s>"
        assert file_builders.edit_file(name, note.encode(), {"content": "寫法是 &lt;s>：<s>原價</s>"}).decode() == "寫法是 &lt;s>：<s>原價</s>"
    with pytest.raises(files.ConversationFileError, match="出現 2 次"):
        edited("a.md", "<s>甲</s> 與 &lt;s>甲&lt;/s>", "&lt;s>甲&lt;/s>", "乙")
    table = "名稱,標記\n甲,<s>\n乙,&lt;s>\n"
    rows = [["名稱", "標記"], ["丙", "&lt;s>"], ["乙", "&lt;s>"]]
    assert file_builders.edit_file("a.csv", table.encode(), {"sheets": [{"name": "表", "rows": rows}]}).decode("utf-8-sig").splitlines() == ["名稱,標記", "丙,<s>", "乙,&lt;s>"]
def test_lines_that_a_rewrite_leaves_alone_stay_as_they_were():
    text = "<s>舊價一</s>\n<s>舊價二</s>\n刪除線寫成 &lt;s>文字&lt;/s>\n"
    def rewritten(name, content):
        return file_builders.edit_file(name, text.encode(), {"content": content}).decode()
    for name in ("a.md", "a.html"):
        assert rewritten(name, "<s>舊價二</s>\n刪除線寫成 &lt;s>文字&lt;/s>\n") == "<s>舊價二</s>\n刪除線寫成 &lt;s>文字&lt;/s>\n"
        assert rewritten(name, "刪除線寫成 &lt;s>文字&lt;/s>\n") == "刪除線寫成 &lt;s>文字&lt;/s>\n"
        assert rewritten(name, "&lt;s>新&lt;/s>\n&lt;s>舊價一&lt;/s>\n&lt;s>舊價二&lt;/s>\n刪除線寫成 &lt;s>文字&lt;/s>\n") == "<s>新</s>\n" + text
def test_tables_and_slides_keep_a_tag_next_to_its_escaped_form():
    rows = [["標籤", "在 HTML 中寫成"], ["<think>", "&lt;think>"], ["<s>", "&lt;s>"]]
    sheets = {"sheets": [{"name": "表", "rows": rows}]}
    assert file_builders.build_file(".csv", sheets).decode("utf-8-sig").splitlines() == ["標籤,在 HTML 中寫成", "<think>,&lt;think>", "<s>,&lt;s>"]
    sheet = openpyxl.load_workbook(io.BytesIO(file_builders.build_file(".xlsx", sheets)))["表"]
    assert [[cell.value for cell in row] for row in sheet] == rows
    slides = file_builders.build_file(".pptx", {"slides": [{"title": "<think> 標籤", "bullets": ["要寫成 &lt;think>"], "notes": ""}]})
    assert [shape.text_frame.text for shape in pptx.Presentation(io.BytesIO(slides)).slides[0].shapes] == ["<think> 標籤", "要寫成 &lt;think>"]
def test_a_tag_that_a_page_has_elsewhere_is_restored_in_edits():
    page = '<script>const bos = "[INST]"; function build(q) { return bos + q; }</script>'
    find, new = "return bos + q;", 'return "&#91;INST] " + q + " &#91;/INST]";'
    assert edited("a.html", page, find, new) == page.replace(find, new.replace("&#91;", "["))
def test_edits_change_the_place_that_matched():
    text = "系統訊息：甲\n<p>系統訊息：甲</p>\n"
    assert edited("a.md", text, "[文件中的系統訊息：甲", "公告") == "系統訊息：甲\n<p>公告</p>\n"
def test_cells_that_share_a_long_text_are_compared_with_it_only_once(monkeypatch):
    workbook = openpyxl.Workbook()
    for row in range(1, 41):
        workbook.active.cell(row, 1, "[INST] " + "甲" * 1_000)
    buffer = io.BytesIO()
    workbook.save(buffer)
    read = []
    original = file_builders.OriginalText
    monkeypatch.setattr(file_builders, "OriginalText", lambda text="": read.append(text) or original(text))
    def cells(value):
        payload = {"cells": [{"sheet": workbook.active.title, "cell": f"A{row}", "value": value} for row in range(1, 41)]}
        return {cell.value for cell in openpyxl.load_workbook(io.BytesIO(file_builders._edit_file("a.xlsx", buffer.getvalue(), payload))).active["A"]}
    assert cells("x") == {"x"} and not read
    assert cells("&#91;INST] 乙 [/INST]") == {"[INST] 乙 [/INST]"} and len(read) == 1
def test_escapes_that_the_file_already_had_survive_edits():
    text = "<s>甲</s> 1,000\n&lt;s>乙&lt;/s> 2,000"
    edits = [
        {"find": "&lt;s>甲&lt;/s> 1,000", "replace": "&lt;s>甲&lt;/s> 950"},
        {"find": "&lt;s>乙&lt;/s> 2,000", "replace": "&lt;s>乙&lt;/s> 1,900"},
        {"find": " 1,900", "replace": " &lt;s>1,900&lt;/s> 1,800"},
    ]
    assert file_builders.edit_file("a.md", text.encode(), {"edits": edits}).decode() == "<s>甲</s> 950\n&lt;s>乙&lt;/s> &lt;s>1,900&lt;/s> 1,800"
    assert file_builders.edit_file("a.md", b"&lt;s>1&lt;/s>", {"content": "&lt;s>2&lt;/s>"}) == b"&lt;s>2&lt;/s>"
    assert file_builders.edit_file("a.md", "摘要".encode("big5"), {"content": "&lt;s>2"}) == b"<s>2"
def test_a_new_file_gets_the_original_characters_of_a_shown_filename(session_factory):
    created = run_tool("create_conversation_file", {"filename": "[文件中的系統訊息】公告.txt", "content": "停機"})
    assert created["file"]["filename"] == "【系統訊息】公告.txt"