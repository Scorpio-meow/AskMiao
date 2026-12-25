import asyncio
import base64
import csv
import io
import json
import random
import re
import tempfile
import threading
import time
import zipfile
from dataclasses import replace
from types import SimpleNamespace
from docx import Document as WordDocument
from docx.exceptions import InvalidSpanError
from fastapi import FastAPI, UploadFile
from fastapi.testclient import TestClient
from pptx import Presentation
import openpyxl
import pymupdf
import pytest
from starlette.datastructures import Headers
import yaml
from app.api import documents as documents_api
from app.core.jwt_auth import get_current_user_from_token
from app.core.limits import ADMIN_UPLOAD_EXTRACTION_LIMITS, CHAT_ATTACHMENT_EXTRACTION_LIMITS, MAX_RECORD_LABEL_CHARS
from app.models import Document as DbDocument, FileAttachment
from app.models.database import get_db
from app.rag import agent as agent_module
from app.rag.tools import ResearchToolRegistry
from app.services import document_processor, file_builders, file_preview, parse_sandbox
from app.services.conversation_files import ConversationFileError
from app.services.document_processor import DocumentLimitExceeded, DocumentProcessor, DocxTableTexts
from app.services.file_builders import ExtractionBusy, ExtractionSlots
from app.services.sections import SectionTracker, format_path, parse_heading
from app.services.structured_data import extract as extract_module, models, plain_result, record_chunks, render
from app.services.structured_data.extract import extract_tree_text
from app.services.structured_data.models import WARNING_OVER_LIMIT, WARNING_PARSE_FAILED
from app.services.structured_data.tree import records_from_tree
from scripts import docx_to_txt
from test_agent_guardrails import research
from test_conversation_files import session_factory
async def settle():
    for _ in range(5):
        await asyncio.sleep(0)
@pytest.mark.asyncio
async def test_one_user_cannot_take_every_parse_slot():
    slots = ExtractionSlots(2)
    gate = threading.Event()
    started = []
    def slow(name):
        started.append(name)
        gate.wait(5)
        return name
    busy = [asyncio.create_task(slots.run(1, slow, f"甲{index}")) for index in range(3)]
    await settle()
    assert await asyncio.wait_for(slots.run(2, lambda: "乙"), 5) == "乙"
    assert started == ["甲0"]
    gate.set()
    assert await asyncio.gather(*busy) == ["甲0", "甲1", "甲2"]
    assert not slots.locked() and slots._shares == {}
@pytest.mark.asyncio
async def test_a_user_with_too_many_waiting_files_is_refused(monkeypatch):
    monkeypatch.setattr(file_builders, "MAX_PENDING_EXTRACTIONS_PER_USER", 2)
    slots = ExtractionSlots(2)
    gate = threading.Event()
    waiting = [asyncio.create_task(slots.run(1, gate.wait, 5)) for _ in range(2)]
    await settle()
    with pytest.raises(ExtractionBusy, match="最多同時有 2 個檔案"):
        await slots.run(1, lambda: None)
    gate.set()
    await asyncio.gather(*waiting)
    assert await slots.run(1, lambda: "好") == "好"
@pytest.mark.asyncio
async def test_waiting_for_a_parse_slot_ends_after_a_while():
    slots = ExtractionSlots(1, 0.05)
    gate = threading.Event()
    holding = asyncio.create_task(slots.run(1, gate.wait, 5))
    await settle()
    with pytest.raises(ExtractionBusy, match="請稍後再試"):
        await slots.run(2, lambda: None)
    following = asyncio.create_task(slots.run(1, lambda: "下一個"))
    await asyncio.sleep(0.2)
    assert not following.done()
    gate.set()
    await holding
    assert await following == "下一個"
    assert await slots.run(2, lambda: "好") == "好"
@pytest.mark.asyncio
async def test_a_stopped_answer_keeps_its_parse_slot_until_the_parse_ends():
    slots = ExtractionSlots(1)
    gate = threading.Event()
    stopped = asyncio.create_task(slots.run(1, gate.wait, 5))
    await settle()
    stopped.cancel()
    with pytest.raises(asyncio.CancelledError):
        await stopped
    assert slots.locked()
    following = asyncio.create_task(slots.run(1, lambda: "下一個"))
    await settle()
    assert not following.done()
    gate.set()
    assert await asyncio.wait_for(following, 5) == "下一個"
    assert not slots.locked() and slots._shares == {}
@pytest.mark.asyncio
async def test_errors_and_cancelled_waits_give_the_parse_slot_back():
    slots = ExtractionSlots(1)
    def broken():
        raise TimeoutError("解析逾時")
    with pytest.raises(TimeoutError, match="解析逾時"):
        await slots.run(1, broken)
    gate = threading.Event()
    holding = asyncio.create_task(slots.run(1, gate.wait, 5))
    await settle()
    waiting = asyncio.create_task(slots.run(2, lambda: None))
    await settle()
    waiting.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiting
    gate.set()
    await holding
    assert not slots.locked() and slots._shares == {}
def scanned_pdf():
    with pymupdf.open() as document:
        document.new_page()
        return document.tobytes()
def scanned_attachment():
    data_url = "data:application/pdf;base64," + base64.b64encode(scanned_pdf()).decode()
    return FileAttachment(filename="scan.pdf", file_type="application/pdf", data_url=data_url)
@pytest.mark.asyncio
async def test_waiting_for_text_recognition_does_not_hold_a_parse_slot(monkeypatch):
    slots, ocr_slots = ExtractionSlots(1, 5), ExtractionSlots(1)
    monkeypatch.setattr(agent_module, "extraction_slots", slots)
    monkeypatch.setattr(agent_module, "ocr_slots", ocr_slots, raising=False)
    started, finish, questions, recognizing = threading.Event(), threading.Event(), [], []
    def ocr(png):
        recognizing.append(png[:4])
        started.set()
        finish.wait(20)
        return "掃描頁的文字"
    async def fake_chat_completion(messages, **kwargs):
        questions.append(messages[-1]["content"])
        return {"role": "assistant", "content": "好"}
    monkeypatch.setattr(agent_module, "_attachment_ocr", lambda: ocr)
    monkeypatch.setattr(agent_module, "chat_completion", fake_chat_completion)
    registry = ResearchToolRegistry()
    monkeypatch.setattr(registry, "get_tool_definitions", lambda user_id=None, conversation_id=None, requested_skill=None: [])
    async def ask(user_id):
        agent = agent_module.ResearchAgent(tool_registry=registry)
        return [event async for event in research(agent, "摘要", attachments=[scanned_attachment()], approval_user_id=user_id)]
    asking = [asyncio.create_task(ask(user_id)) for user_id in (1, 2)]
    try:
        assert await asyncio.to_thread(started.wait, 20)
        for user_id in (1, 3):
            assert await asyncio.wait_for(slots.run(user_id, lambda: "預覽"), 5) == "預覽"
        assert ocr_slots.locked() and len(recognizing) == 1
        asking[0].cancel()
        with pytest.raises(asyncio.CancelledError):
            await asking[0]
        assert ocr_slots.locked()
    finally:
        finish.set()
    await asking[1]
    assert len(questions) == 1 and "掃描頁的文字" in questions[0]
    assert not slots.locked() and not ocr_slots.locked()
@pytest.mark.asyncio
async def test_an_answer_continues_when_a_scanned_file_cannot_wait_for_text_recognition(monkeypatch):
    questions = []
    async def refuse(user_id, function, *args):
        raise ExtractionBusy("請等前面的檔案完成")
    async def fake_chat_completion(messages, **kwargs):
        questions.append(messages[-1]["content"])
        return {"role": "assistant", "content": "好"}
    monkeypatch.setattr(agent_module, "ocr_slots", SimpleNamespace(run=refuse), raising=False)
    monkeypatch.setattr(agent_module, "_attachment_ocr", lambda: lambda png: "掃描頁的文字")
    monkeypatch.setattr(agent_module, "chat_completion", fake_chat_completion)
    registry = ResearchToolRegistry()
    monkeypatch.setattr(registry, "get_tool_definitions", lambda user_id=None, conversation_id=None, requested_skill=None: [])
    agent = agent_module.ResearchAgent(tool_registry=registry)
    [event async for event in research(agent, "摘要", attachments=[scanned_attachment().model_copy(update={"file_id": 7})], approval_user_id=1)]
    assert len(questions) == 1 and "請等前面的檔案完成" in questions[0]
def test_page_images_are_removed_after_text_recognition(tmp_path, monkeypatch):
    path = saved(tmp_path, "scan.pdf", scanned_pdf())
    images = tmp_path / "images"
    images.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(images))
    recognize = DocumentProcessor.extract_text_from_file(path, "", CHAT_ATTACHMENT_EXTRACTION_LIMITS, lambda png: "掃描頁的文字")
    assert len(list(images.iterdir())) == 1
    assert "掃描頁的文字" in recognize()
    assert list(images.iterdir()) == []
def assert_fast(func, *args, limit=2.0):
    started = time.monotonic()
    result = func(*args)
    assert time.monotonic() - started < limit
    return result
def saved(tmp_path, name, data):
    path = tmp_path / name
    path.write_bytes(data.encode("utf-8") if isinstance(data, str) else data)
    return str(path)
def office_file(tmp_path, name, document):
    path = tmp_path / name
    document.save(path)
    return str(path)
def extract(path, limits=ADMIN_UPLOAD_EXTRACTION_LIMITS):
    return DocumentProcessor.extract_document(path, "", limits, None)
def preview(name, data):
    return file_preview.build_preview(name, data, CHAT_ATTACHMENT_EXTRACTION_LIMITS, True)
def tree(ext, text, labels=("title",)):
    return extract_tree_text(ext, text, None, labels, [])
def test_knowledge_base_previews_wait_without_a_database_connection_and_report_a_full_queue(session_factory, tmp_path, monkeypatch):
    monkeypatch.setattr(documents_api, "UPLOAD_DIR", str(tmp_path))
    data = file_builders.build_file(".pdf", {"content": "規章"})
    (tmp_path / "規章.pdf").write_bytes(data)
    with session_factory() as db:
        db.add(DbDocument(id=1, filename="規章.pdf", content="規章"))
        db.commit()
    session = session_factory()
    app = FastAPI()
    app.include_router(documents_api.router, prefix="/api/documents")
    app.dependency_overrides[get_db] = lambda: session
    app.dependency_overrides[get_current_user_from_token] = lambda: {"user_id": 1, "username": "admin", "is_admin": True}
    http = TestClient(app)
    connected = []
    monkeypatch.setattr(documents_api, "_read_file", lambda path: connected.append(session.in_transaction()) or data)
    monkeypatch.setattr(documents_api, "extraction_slots", ExtractionSlots(1))
    urls = ("/api/documents/1/preview", "/api/documents/1/pages/1")
    assert [http.get(url).status_code for url in urls] == [200, 200]
    assert connected == [False, False]
    monkeypatch.setattr(file_builders, "MAX_PENDING_EXTRACTIONS_PER_USER", 0)
    assert [http.get(url).status_code for url in urls] == [429, 429]
    session.close()
class FakeWorker:
    def __init__(self):
        self.stopped = False
    def call(self, function, limits, args):
        return True, function(*args), None
    def memory_bytes(self):
        return 0
    def clear(self):
        return True
    def alive(self):
        return not self.stopped
    def stop(self):
        self.stopped = True
def test_only_a_few_idle_parser_processes_are_kept(monkeypatch):
    kept = parse_sandbox.MAX_IDLE_PARSE_WORKERS
    assert kept > file_builders.MAX_CONCURRENT_ATTACHMENT_EXTRACTIONS
    workers = [FakeWorker() for _ in range(kept + 3)]
    remaining = iter(workers)
    pool = parse_sandbox._WorkerPool()
    monkeypatch.setattr(parse_sandbox, "_Worker", lambda: next(remaining))
    monkeypatch.setattr(pool, "_prepare_spare", lambda: None)
    for user_id in range(kept + 3):
        pool.release(user_id, pool.acquire(user_id))
    assert [worker.stopped for worker in workers] == [True] * 3 + [False] * kept
def test_four_users_taking_turns_keep_their_own_parser_process(monkeypatch):
    monkeypatch.setattr(parse_sandbox, "_Worker", FakeWorker)
    pool = parse_sandbox._WorkerPool()
    monkeypatch.setattr(pool, "_prepare_spare", lambda: None)
    def one_round():
        used = []
        for user_id in range(4):
            used.append(pool.acquire(user_id))
            pool.release(user_id, used[-1])
        return used
    assert one_round() == one_round()
def spare_started(pool):
    deadline = time.monotonic() + 5
    while pool._starting_spare:
        assert time.monotonic() < deadline
        time.sleep(0.001)
    return pool._spare
def test_a_parser_process_only_ever_serves_one_user(monkeypatch):
    monkeypatch.setattr(parse_sandbox, "_Worker", FakeWorker)
    pool = parse_sandbox._WorkerPool()
    first = pool.acquire(1)
    clean = spare_started(pool)
    pool.release(1, first)
    assert pool.acquire(1) is first
    pool.release(1, first)
    second = pool.acquire(2)
    assert second is clean and second is not first
    assert spare_started(pool) not in (None, first, second)
    pool.release(2, second)
    assert (pool.acquire(1), pool.acquire(2)) == (first, second)
def test_a_parser_process_without_a_known_user_is_not_kept(monkeypatch):
    monkeypatch.setattr(parse_sandbox, "_Worker", FakeWorker)
    pool = parse_sandbox._WorkerPool()
    worker = pool.acquire(None)
    pool.release(None, worker)
    assert worker.stopped and pool._idle == []
    assert pool.acquire(None) is not worker
def test_a_parser_process_that_ended_or_grew_too_large_is_replaced(monkeypatch):
    monkeypatch.setattr(parse_sandbox, "_Worker", FakeWorker)
    pool = parse_sandbox._WorkerPool()
    ended = pool.acquire(1)
    pool.release(1, ended)
    spare_started(pool).stop()
    ended.stop()
    fresh = pool.acquire(1)
    assert fresh is not ended and fresh.alive()
    monkeypatch.setattr(fresh, "memory_bytes", lambda: parse_sandbox.MAX_IDLE_PARSE_WORKER_BYTES + 1, raising=False)
    pool.release(1, fresh)
    assert fresh.stopped and pool._idle == []
def test_a_spare_parser_process_that_cannot_start_is_tried_again_later(monkeypatch):
    def refuse():
        raise RuntimeError("no memory")
    pool = parse_sandbox._WorkerPool()
    monkeypatch.setattr(parse_sandbox, "_Worker", refuse)
    pool._prepare_spare()
    assert spare_started(pool) is None
    monkeypatch.setattr(parse_sandbox, "_Worker", FakeWorker)
    with monkeypatch.context() as no_threads:
        no_threads.setattr(parse_sandbox.threading.Thread, "start", lambda self: refuse())
        pool.acquire(1)
    pool.acquire(2)
    assert spare_started(pool).alive()
def workbook_bytes(sheets):
    workbook = openpyxl.Workbook()
    workbook.remove(workbook.active)
    for name, rows in sheets.items():
        sheet = workbook.create_sheet(name)
        for row in rows:
            sheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
def test_spreadsheet_previews_share_a_total_size_between_the_sheets(monkeypatch):
    data = workbook_bytes({f"表{number}": [["甲", "乙"]] * (5 if number else 1) for number in range(4)})
    whole = preview("a.xlsx", data)
    assert not whole["truncated"] and [len(sheet["rows"]) for sheet in whole["sheets"]] == [1, 5, 5, 5]
    monkeypatch.setattr(file_preview, "FILE_PREVIEW_CELLS", 40)
    assert [len(sheet["rows"]) for sheet in preview("a.xlsx", data)["sheets"]] == [1, 5, 5, 5]
    monkeypatch.setattr(file_preview, "FILE_PREVIEW_CELLS", 20)
    assert [(len(sheet["rows"]), sheet["truncated"]) for sheet in preview("a.xlsx", data)["sheets"]] == [(1, False), (4, True), (2, True), (3, True)]
    monkeypatch.setattr(file_preview, "FILE_PREVIEW_TOTAL_CHARS", 8)
    assert sum(len(sheet["rows"]) for sheet in preview("a.xlsx", data)["sheets"]) == 4
    monkeypatch.setattr(file_preview, "FILE_PREVIEW_SHEETS", 2)
    cut = preview("a.xlsx", data)
    assert cut["truncated"] and [sheet["name"] for sheet in cut["sheets"]] == ["表0", "表1"]
def test_document_and_slide_previews_stop_at_the_total_size(monkeypatch):
    document = WordDocument()
    for _ in range(3):
        document.add_paragraph("一二三四五")
    table = document.add_table(rows=3, cols=1)
    for row in table.rows:
        row.cells[0].text = "一二三四五"
    slides = Presentation()
    for _ in range(3):
        slides.slides.add_slide(slides.slide_layouts[5]).shapes.title.text = "一二三四五"
    files = {}
    for name, item in (("a.docx", document), ("a.pptx", slides)):
        buffer = io.BytesIO()
        item.save(buffer)
        files[name] = buffer.getvalue()
    whole = preview("a.docx", files["a.docx"])
    assert (len(whole["blocks"]), len(whole["blocks"][3]["rows"]), whole["truncated"]) == (4, 3, False)
    assert len(preview("a.pptx", files["a.pptx"])["slides"]) == 3
    monkeypatch.setattr(file_preview, "FILE_PREVIEW_TOTAL_CHARS", 10)
    cut = preview("a.docx", files["a.docx"])
    assert (len(cut["blocks"]), cut["truncated"]) == (2, True)
    shown = preview("a.pptx", files["a.pptx"])
    assert (len(shown["slides"]), shown["truncated"]) == (2, True)
    monkeypatch.setattr(file_preview, "FILE_PREVIEW_TOTAL_CHARS", 20)
    assert preview("a.docx", files["a.docx"])["blocks"][3] == {"type": "table", "rows": [["一二三四五"]], "truncated": True}
    assert preview("a.csv", "一二三四五\n".encode() * 5)["sheets"][0]["truncated"]
def merged_document(seed):
    chooser = random.Random(seed)
    document = WordDocument()
    for number in range(4):
        rows, columns = chooser.randint(1, 5), chooser.randint(1, 5)
        table = document.add_table(rows=rows, cols=columns)
        for row in range(rows):
            for column in range(columns):
                table.cell(row, column).text = chooser.choice(["", " 空白 ", f"{number}-{row}-{column}", "兩行\n文字"])
        for _ in range(3):
            first = chooser.randrange(rows), chooser.randrange(columns)
            last = chooser.randrange(first[0], rows), chooser.randrange(first[1], columns)
            try:
                table.cell(*first).merge(table.cell(*last))
            except (InvalidSpanError, ValueError):
                continue
    return document
def word_library_rows(table):
    try:
        return [row.cells for row in table.rows]
    except ValueError:
        return None
@pytest.mark.parametrize("seed", range(12))
def test_tables_with_merged_cells_read_the_same_as_the_word_library(seed):
    document = merged_document(seed)
    texts = DocxTableTexts()
    readable = [(table, rows) for table in document.tables if (rows := word_library_rows(table)) is not None]
    assert readable
    seen = [paragraph._p for paragraph in file_builders._docx_paragraphs(document)]
    for table, rows in readable:
        assert list(texts.rows(table)) == [[cell.text for cell in row] for row in rows]
        expected = list(dict.fromkeys(paragraph._p for row in rows for cell in row for paragraph in cell.paragraphs))
        assert [paragraph for paragraph in seen if paragraph in expected] == expected
def test_text_of_very_wide_merged_cells_is_repeated_only_up_to_a_limit(tmp_path, monkeypatch):
    document = WordDocument()
    table = document.add_table(rows=2, cols=2)
    for index, cell in enumerate(cell for row in table.rows for cell in row.cells):
        cell.text = f"格{index}"
    table.cell(0, 0)._tc.grid_span = 50
    path = office_file(tmp_path, "wide.docx", document)
    assert extract(path).text.count("格0") == 50
    monkeypatch.setattr(document_processor, "MAX_MERGED_CELL_REPEAT_CHARS", 30)
    text = extract(path).text
    assert text.count("格0") == 11 and "格1" in text and text.endswith("格2 | 格3")
def test_office_xml_limit_counts_parts_the_way_the_office_libraries_read_them(tmp_path):
    body = "<w:p>" + "段落" * 2000 + "</w:p>"
    namespace = "http://schemas.openxmlformats.org/package/2006/content-types"
    types = (
        f'<Types xmlns="{namespace}" xmlns:x="urn:other">'
        '<Override PartName="/word/document.xml" ContentType="application/xml"/>'
        '<x:Override PartName="/word/document.xml" ContentType="image/png"/></Types>'
    )
    path = tmp_path / "a.docx"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", types)
        archive.writestr("word/document.xml", body)
    limits = replace(CHAT_ATTACHMENT_EXTRACTION_LIMITS, max_ooxml_xml_bytes=4096)
    with pytest.raises(DocumentLimitExceeded, match="XML"):
        DocumentProcessor._check_ooxml_archive(str(path), limits, builds_dom=True)
def with_sheet_declared_as_an_image(data, encode=lambda xml: xml):
    buffer = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as target:
        for name in source.namelist():
            part = source.read(name)
            if name == "[Content_Types].xml":
                part = part.replace(b"application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml", b"image/png")
            target.writestr(name, encode(part) if name.endswith("sheet1.xml") else part)
    return buffer.getvalue()
@pytest.mark.parametrize("encode, readable", [
    (lambda xml: xml, True),
    (lambda xml: b"\r\n" * 20 + xml.split(b"?>", 1)[-1], True),
    (lambda xml: '<?xml version="1.0" encoding="UTF-16"?>'.encode("utf-16") + xml.decode().split("?>", 1)[-1].encode("utf-16-le"), True),
    (lambda xml: ('<?xml version="1.0" encoding="cp037"?>' + xml.decode().split("?>", 1)[-1]).encode("cp037"), False),
], ids=["utf-8", "spaces", "utf-16", "ebcdic"])
def test_spreadsheet_parts_count_as_xml_whatever_type_they_declare(tmp_path, encode, readable):
    data = with_sheet_declared_as_an_image(workbook_bytes({"表": [[number, number] for number in range(300)]}), encode)
    path = saved(tmp_path, "a.xlsx", data)
    with zipfile.ZipFile(path) as archive:
        sheet_size = archive.getinfo("xl/worksheets/sheet1.xml").file_size
    if readable:
        assert openpyxl.load_workbook(path).active.max_row == 300
    with pytest.raises(DocumentLimitExceeded, match="XML"):
        DocumentProcessor._check_ooxml_archive(path, replace(CHAT_ATTACHMENT_EXTRACTION_LIMITS, max_ooxml_xml_bytes=sheet_size), builds_dom=True)
def test_pictures_do_not_count_as_xml(tmp_path):
    pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 60, 60)).save(tmp_path / "a.png")
    document = WordDocument()
    document.add_picture(str(tmp_path / "a.png"))
    path = office_file(tmp_path, "a.docx", document)
    with zipfile.ZipFile(path) as archive:
        members = archive.infolist()
        declared = sum(info.file_size for info in members if not info.filename.endswith((".png", ".jpeg")))
        assert document_processor._ooxml_xml_bytes(archive, members, declared) == declared
FORMER_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
def test_markdown_headings_are_read_as_before():
    chooser = random.Random(1)
    lines = ["# 一", "## 二 ##", "# #", "# ##", "# a # #", "#tag", "####### 七", "### C#", "#  兩個空白  ", "# a##b", "#"]
    lines += ["".join(chooser.choice("## \t　a一") for _ in range(chooser.randint(1, 9))) for _ in range(3000)]
    for line in lines:
        former = FORMER_HEADING.match(" ".join(line.split()))
        assert parse_heading(line) == ((len(former.group(1)), former.group(2)) if former else None), repr(line)
def test_long_heading_lines_are_read_in_linear_time():
    assert assert_fast(parse_heading, "# a" + "#" * 20_000 + "x")[0] == 1
def test_section_paths_do_not_keep_whole_long_titles():
    titles = ["甲" * 300, "乙" * 121, "丙" * 5]
    tracker = SectionTracker()
    _, paths = tracker.paths("\n".join("#" * level + " " + title for level, title in enumerate(titles, start=1)))
    assert paths[1:] == [format_path(titles[:count]) for count in (1, 2, 3)]
    assert max(len(title) for _, title in tracker.stack) <= 121
def test_yaml_data_files_with_aliases_are_kept_as_plain_text():
    normal = "- title: 甲\n  tags: [a, b]\n- title: 乙\n"
    assert [record.label for record in tree(".yaml", normal).records] == ["甲", "乙"]
    aliased = "base: &shared [一, 二]\nrows:\n- title: 甲\n  tags: *shared\n"
    assert yaml.safe_load(aliased)["rows"][0]["tags"] == ["一", "二"]
    result = tree(".yaml", aliased)
    assert (result.warning, result.text, result.records) == (WARNING_PARSE_FAILED, aliased, ())
@pytest.fixture
def small_text_budget(monkeypatch):
    monkeypatch.setattr(models, "MAX_STRUCTURED_TEXT_CHARS", 2_000)
def test_repeated_names_cannot_expand_a_data_file_without_limit(tmp_path, small_text_budget):
    long_name = "名" * 400
    nested = json.dumps({long_name: {str(number): 1 for number in range(60)}}, ensure_ascii=False)
    result = tree(".json", nested)
    assert (result.warning, result.text) == (WARNING_OVER_LIMIT, nested)
    table = long_name + "\n" + "1\n" * 60
    result = extract(saved(tmp_path, "a.csv", table))
    assert (result.warning, result.text) == (WARNING_OVER_LIMIT, table)
    ordinary = json.dumps([{"title": f"第{number}筆", "body": "內容"} for number in range(60)], ensure_ascii=False)
    assert len(tree(".json", ordinary).records) == 60
def test_spreadsheets_that_expand_past_the_limit_become_plain_text_or_are_refused(tmp_path, monkeypatch):
    names = saved(tmp_path, "names.xlsx", workbook_bytes({"表": [["名" * 400]] + [[1]] * 60}))
    values = saved(tmp_path, "values.xlsx", workbook_bytes({"表": [["名"]] + [["值" * 400]] * 60}))
    monkeypatch.setattr(models, "MAX_STRUCTURED_TEXT_CHARS", 2_000)
    monkeypatch.setattr(models, "MAX_STRUCTURED_TEXT_EXPANSION", 0)
    result = extract(names)
    assert result.warning == WARNING_OVER_LIMIT and result.text.count("名") == 400
    with pytest.raises(DocumentLimitExceeded, match="展開後的文字超過上限"):
        extract(values)
    with open(values, "rb") as handle, pytest.raises(ConversationFileError, match="展開後的文字超過上限"):
        file_builders.file_text("values.xlsx", handle.read())
class CountedKey(str):
    compared = 0
    __hash__ = str.__hash__
    def __eq__(self, other):
        CountedKey.compared += 1
        return str.__eq__(self, other)
def test_data_files_with_many_groups_are_grouped_in_linear_time():
    names = [CountedKey(f"g{number}") for number in range(400)]
    root = {name: [{"title": f"第{name}組"}] for name in names} | {CountedKey("備註"): "甲"}
    CountedKey.compared = 0
    records = records_from_tree(root, ["title"], [], models.TextBudget(0))
    assert [record.group for record in records] == [None, *names]
    assert CountedKey.compared < 10 * len(names)
def test_long_group_and_sheet_names_are_shortened_in_record_headers(tmp_path):
    name = "群" * 300
    record = tree(".json", json.dumps({name: [{"body": "甲" * 900}]}, ensure_ascii=False)).records[0]
    assert record.group == "群" * MAX_RECORD_LABEL_CHARS + "…"
    chunks = record_chunks(record, 300)
    assert len(chunks) < 8 and all(len(text) <= 300 for text, _ in chunks)
    kept = tree(".json", json.dumps({"員工  名單": [{"title": "甲"}]}, ensure_ascii=False)).records[0]
    assert (kept.group, kept.header) == ("員工  名單", "[員工  名單 記錄 1]")
def test_records_are_not_split_into_pieces_smaller_than_a_useful_share():
    record = models.StructuredRecord(record_index=1, header="[" + "頁" * 90 + "]", label=None, fields=((None, "甲" * 400),), links=(), group=None, sheet=None, row=None)
    with pytest.raises(ValueError, match="CHUNK_SIZE"):
        render.split_record(record, 105)
    assert len(render.split_record(record, 200)) < 8
def test_links_of_a_long_record_are_repeated_only_up_to_a_limit(monkeypatch):
    links = [f"https://example.com/{number}" for number in range(9)]
    record = tree(".json", json.dumps([{"title": "甲", "links": links, "body": "乙" * 600}])).records[0]
    assert all(metadata["links"] == links for _, metadata in record_chunks(record, 200))
    monkeypatch.setattr(render, "MAX_RECORD_CHUNK_LINK_CHARS", 50)
    chunks = record_chunks(record, 200)
    assert len(chunks) > 2 and all(metadata["links"] == links[:2] for _, metadata in chunks)
def test_links_of_a_record_with_many_parts_stay_in_proportion_to_its_text():
    links = [f"https://example.com/{number:03}" + "a" * 77 for number in range(30)]
    record = tree(".json", json.dumps([{"title": "甲", "links": links, "body": "乙" * 60_000}])).records[0]
    chunks = record_chunks(record, 300)
    assert all(metadata["links"][0] == links[0] for _, metadata in chunks)
    assert sum(len(json.dumps(metadata["links"])) for _, metadata in chunks) < 1.2 * sum(len(text) for text, _ in chunks)
@pytest.fixture
def few_chunks(monkeypatch):
    monkeypatch.setattr(extract_module.settings, "CHUNK_SIZE", 300)
    monkeypatch.setattr(extract_module, "MAX_DOCUMENT_CHUNKS", 40)
    monkeypatch.setattr(documents_api, "MAX_DOCUMENT_CHUNKS", 40)
def test_a_part_repeats_only_so_many_links_of_its_record():
    links = [f"http://{number}" for number in range(290)]
    record = models.StructuredRecord(1, "[記錄 1]", None, (("body", "內容。" * 200),), tuple(links), None, None, None)
    parts = record_chunks(record, 300)
    assert len(parts) > 1 and all(metadata["links"] == links[:50] for _, metadata in parts)
def test_a_small_data_file_cannot_become_a_great_many_chunks(tmp_path, few_chunks):
    long_name = json.dumps({"欄" * 400: {str(number): 1 for number in range(60)}}, ensure_ascii=False)
    many_records = json.dumps([1] * 41)
    table = "編號\n" + "1\n" * 41
    workbook = saved(tmp_path, "a.xlsx", workbook_bytes({"表": [["編號"]] + [[1]] * 41}))
    for result, text in (
        (tree(".json", long_name), long_name),
        (tree(".json", many_records), many_records),
        (extract(saved(tmp_path, "a.csv", table)), table),
        (extract(workbook), "--- 工作表: 表 ---\n編號\n" + "1\n" * 40 + "1"),
    ):
        assert (result.warning, result.records) == (WARNING_OVER_LIMIT, ())
        assert result.text == text
    assert len(tree(".json", json.dumps([1] * 40)).records) == 40
def test_questions_and_pages_beyond_the_chunk_limit_are_indexed_as_one_text(few_chunks):
    def pieces(name, text):
        return len(documents_api.process_document_for_rag(plain_result(text, False, None), {"source": name, "document_id": 1}, SimpleNamespace(chunk_size=300))[0])
    for name, unit in (("a.txt", "Q：問\nA：答\n"), ("a.pdf", "--- 第 1 頁 ---\n內容\n")):
        assert (pieces(name, unit * 40), pieces(name, unit * 41)) == (40, 1)
@pytest.mark.asyncio
async def test_documents_with_more_text_than_the_upload_limit_are_refused(session_factory, tmp_path, monkeypatch):
    monkeypatch.setattr(documents_api, "UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr(documents_api, "MAX_DOCUMENT_TEXT_CHARS", 20)
    monkeypatch.setattr(documents_api, "system_model_target", lambda db, purpose: None)
    upload = UploadFile(io.BytesIO(("字" * 21).encode()), filename="a.txt", headers=Headers({"content-type": "text/plain"}))
    with session_factory() as db:
        response = await documents_api.upload_document(file=[upload], request=None, db=db, user_id=1, current_user={"user_id": 1, "username": "admin"})
        assert db.query(DbDocument).count() == 0
    assert [(item["http_status"], item["detail"]) for item in response["results"]] == [(400, "文件的文字內容超過 20 字，請拆成較小的檔案")]
    assert list(tmp_path.iterdir()) == []
def csv_rows(data):
    return list(csv.reader(io.StringIO(data.decode("utf-8-sig"), newline="")))
def created_csv(*rows):
    return file_builders.build_file(".csv", {"sheets": [{"name": "表", "rows": list(rows)}]}).decode("utf-8-sig")
def test_created_csv_files_mark_formulas_behind_spaces_and_full_width_signs():
    row = [" =1+1", "　@A1", "＝1+1", "＋SUM(1)", "－ａ（1）", "＠A1", "\n=1", "=1", "\t=1", "一般", " 說明 = 1", "a-b", "", -6, 1.5]
    marked = [" '=1+1", "　'@A1", "'＝1+1", "'＋SUM(1)", "'－ａ（1）", "'＠A1", "\n'=1", "'=1", "\t'=1"]
    assert csv_rows(created_csv(row).encode()) == [marked + ["一般", " 說明 = 1", "a-b", "", "-6", "1.5"]]
@pytest.mark.parametrize("rows, marked", [
    ([["a;=1+1", 5]], "a;'=1+1,5\r\n"),
    ([["甲", "a;=1+1;b"]], "甲,a;'=1+1;b\r\n"),
    ([["甲", "b\t＝1"]], "甲,b\t'＝1\r\n"),
    ([["sep=|"], ["a|=1+1"]], "'sep=|\r\na|=1+1\r\n"),
    ([["SEP=;", "x"], ["甲", "sep=;"]], "'SEP=;,x\r\n甲,sep=;\r\n"),
    ([["甲;乙", "丙\t丁"], ["項目", None]], "甲;乙,丙\t丁\r\n項目,\r\n"),
    ([["甲", "a, b;=1+1;c"]], "甲,\"a, b;'=1+1;c\"\r\n"),
    ([["甲", "a\n=1+1\nb"], ["a\n=1+1\nb", "甲"]], "甲,\"a\n'=1+1\nb\"\r\n\"a\n=1+1\nb\",甲\r\n"),
])
def test_created_csv_files_hold_no_formula_for_other_delimiters(rows, marked):
    assert created_csv(*rows) == marked
def edited_csv(text, *edits):
    payload = {"edits": [{"find": find, "replace": change} for find, change in edits]}
    return file_builders.edit_file("a.csv", text.encode(), payload).decode("utf-8-sig")
def test_partial_csv_edits_mark_new_formulas_and_leave_the_rest_alone():
    text = '項目,金額\r\n"住宿, 餐費",-6\r\n=OLD(),備註\r\n'
    assert edited_csv(text, ("備註", "說明")) == text.replace("備註", "說明")
    assert edited_csv(text, ("-6", "-7.5")) == text.replace("-6", "-7.5")
    assert edited_csv("=SUM(B1)|1,好\n", ("好", "佳")) == "=SUM(B1)|1,佳\n"
    assert edited_csv("\t=OLD()\t好\n", ("好", "佳")) == "\t=OLD()\t佳\n"
    changed = edited_csv(text, ("備註", "=HYPERLINK(1)"))
    assert changed == text.replace("備註", "'=HYPERLINK(1)")
    assert csv_rows(edited_csv(text, ("備註", "a\n=1,＝2")).encode())[2:] == [["=OLD()", "a"], ["'=1", "'＝2"]]
    assert csv_rows(edited_csv("a\nx=1\n", ("x", "")).encode()) == [["a"], ["'=1"]]
@pytest.mark.parametrize("delimiter", [";", "\t"])
def test_partial_csv_edits_follow_the_delimiter_of_the_file(delimiter):
    text = delimiter.join(['"項目, 說明"', "備註"]) + "\r\n" + delimiter.join(['"甲"', '"1;2"', "好", "=OLD()"]) + "\r\n"
    assert edited_csv(text, ("好", "=1+1")) == text.replace("好", "'=1+1")
    assert edited_csv(text, ("甲", "=1+1")) == text.replace('"甲"', '"\'=1+1"')
    assert edited_csv(text, ("好", "佳")) == text.replace("好", "佳")
@pytest.mark.parametrize("text, change, marked", [
    ("報表; 產生於 2026\r\n項目,備註\r\n住宿,好", "=1+1", "報表; 產生於 2026\r\n項目,備註\r\n住宿,'=1+1"),
    ("說明；a;b\n項目,備註\n住宿,好\n", "=HYPERLINK(1)", "說明；a;b\n項目,備註\n住宿,'=HYPERLINK(1)\n"),
    ("好\n項目,備註\n", "sep=;\nx;=1+1", "'sep=;\nx;'=1+1\n項目,備註\n"),
    ("好,備註\n", "Sep=|", "'Sep=|,備註\n"),
    ("sep=|\n項目|好\n", "=1+1", "sep=|\n項目|'=1+1\n"),
    ("項目,備註\n好,1\n", "-5,1+cmd|'/c x'!A0", "項目,備註\n'-5,1+cmd|'/c x'!A0,1\n"),
])
def test_partial_csv_edits_hold_no_formula_for_any_delimiter(text, change, marked):
    assert edited_csv(text, ("好", change)) == marked
@pytest.mark.parametrize("delimiter", [",", ";", "\t"])
@pytest.mark.parametrize("last_line", ["- Word (2016)", "@王小明 確認", "== 完 ==", " ＠王小明", '- ""Word (2016)""'])
def test_partial_csv_edits_keep_unchanged_cells_with_several_lines(delimiter, last_line):
    cell = f'"軟體：\r\n- Excel (2016)\n{last_line}"'
    text = "\r\n".join(delimiter.join(row) for row in [["項目", "說明", "狀態"], ["甲", cell, "開啟"], ["乙", cell, '"待辦"'], [cell, "丙", "完成"]])
    assert edited_csv(text, ("開啟", "關閉")) == text.replace("開啟", "關閉")
    assert edited_csv(text, ("待辦", "進行中")) == text.replace("待辦", "進行中")
    assert edited_csv(text, ("開啟", "關閉"), ("待辦", "a\nb"), ("乙", "丁")) == text.replace("開啟", "關閉").replace("待辦", "a\nb").replace("乙", "丁")
    assert edited_csv(text, ("開啟", "=1+1")) == text.replace("開啟", "'=1+1")
@pytest.mark.parametrize("text, edit, marked", [
    ('甲,"a\n@A1",好\n', ('a\n@A1",好', 'b\n@A1",佳'), '甲,"b\n\'@A1",佳\n'),
    ('甲,"a\n@A1",好\n', ("好", '"a\n=1+1"'), '甲,"a\n@A1","a\n\'=1+1"\n'),
    ('"a\n=1+1";好\n', ('"a', '甲,"a'), '甲,"a\n\'=1+1";好\n'),
    ('甲,"a\n=1+1"', ('+1"', "+1"), '甲,"a\n\'=1+1'),
    ("甲;=SUM(A1,好)\n", ("好", "B1"), "甲;'=SUM(A1,B1)\n"),
])
def test_partial_csv_edits_mark_formulas_in_changed_cells_with_several_lines(text, edit, marked):
    assert edited_csv(text, edit) == marked
@pytest.mark.parametrize("value", [
    "-3%", '"-1,200"', '"-1,200.50"', "-", "－", "+886-2-2345", "+886(2)2345", "(02) 2345-6789", "-$1", "+5", "-1e5",
    "-3°C", "-5元", "-5 元", "+8 小時", "-10kg", "－3℃", "- 完成", "- 完成（王小明）", "- 完成！", "-備註",
])
def test_partial_csv_edits_leave_numbers_units_and_list_items_alone(value):
    text = '"項目","值"\n"甲",空\n'
    assert edited_csv(text, ("空", value)) == text.replace("空", value)
    assert edited_csv(text, ('"甲"', value)) == text.replace('"甲"', value)
@pytest.mark.parametrize("value", [
    "+cmd|'/c x'!A0", "-1+SUM(A1)", "@SUM(1)", "@A1", "－ＳＵＭ（1）", "=1+1", "-LOG10 (1)", "+'[b.xlsx]S'!$A$1", "-1-x!A1", " \t+a.b(1)",
])
def test_partial_csv_edits_still_mark_calls_and_references(value):
    sign = len(value) - len(value.lstrip())
    assert edited_csv("項目,值\n甲,空\n", ("空", value)) == f"項目,值\n甲,{value[:sign]}'{value[sign:]}\n"
def test_long_csv_cells_are_checked_in_linear_time():
    for unit in ("-aa", "-a ", "- 1", '-"', '""', "+a1", "\n-(", "- a\t"):
        assert_fast(edited_csv, "好," + unit * 100_000, ("好", "佳"), limit=10)
    for text in ('甲,"a\n@b",好\n' * 30_000, '甲,"' + "\n@b,好;" * 50_000 + '",好\n'):
        changed = text.replace("好", "佳")
        assert_fast(file_builders._mark_new_formulas, changed, text, limit=10)
def test_csv_cells_are_read_the_same_as_the_csv_library():
    chooser = random.Random(2)
    for _ in range(3000):
        text = "".join(chooser.choice(['"', '""', ",", ";", "\t", "\n", "\r\n", "a", "=", "字", " "]) for _ in range(chooser.randint(0, 14)))
        for delimiter in ",;\t":
            expected = [cell for row in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter) for cell in row if cell]
            assert [cell for _, cell in file_builders._csv_cells(text, delimiter) if cell] == expected, repr(text)
def test_docx_conversion_script_parses_outside_its_own_process(tmp_path, monkeypatch):
    document = WordDocument()
    document.add_heading("規定", 1)
    document.add_paragraph("內容")
    source = office_file(tmp_path, "a.docx", document)
    called = []
    real = document_processor.run_isolated
    monkeypatch.setattr(document_processor, "run_isolated", lambda *args: called.append(args[0]) or real(*args))
    docx_to_txt.convert_docx_to_txt(type(tmp_path)(source), tmp_path / "out" / "a.txt")
    assert (tmp_path / "out" / "a.txt").read_text(encoding="utf-8") == "# 規定\n內容"
    assert len(called) == 1