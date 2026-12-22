import os
import time
from collections import deque
from dataclasses import replace
import pymupdf
import pytest
from app.core.limits import ADMIN_UPLOAD_EXTRACTION_LIMITS, CHAT_ATTACHMENT_EXTRACTION_LIMITS, MIB
from app.services import file_builders, file_preview, parse_sandbox
from app.services.conversation_files import ConversationFileError
from app.services.document_processor import DocumentLimitExceeded, DocumentProcessor, DocumentRejected
from app.services.parse_sandbox import run_isolated
LIMITS = CHAT_ATTACHMENT_EXTRACTION_LIMITS
@pytest.fixture(autouse=True)
def isolated_parsing(inline_parsing, monkeypatch):
    monkeypatch.setattr(parse_sandbox, "inline", False)
def saved(tmp_path, name, data):
    path = tmp_path / name
    path.write_bytes(data)
    return str(path)
def scanned_pdf(pages):
    with pymupdf.open() as document:
        for _ in range(pages):
            document.new_page()
        return document.tobytes()
def large_pdf():
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((50, 72), "seed")
        document.update_stream(page.get_contents()[0], b"BT /helv 1 Tf (" + b"A" * 20_000_000 + b") Tj ET")
        return document.tobytes(deflate=True)
def test_work_runs_in_another_process_that_is_reused():
    first = run_isolated(os.getpid, LIMITS)
    assert first != os.getpid()
    assert run_isolated(os.getpid, LIMITS) == first
def test_work_over_the_time_limit_is_killed_and_the_next_job_still_runs():
    started = time.monotonic()
    with pytest.raises(DocumentLimitExceeded, match="時間或記憶體上限"):
        run_isolated(time.sleep, replace(LIMITS, max_parse_seconds=1), 60)
    assert time.monotonic() - started < 10
    assert run_isolated(len, LIMITS, "abc") == 3
def test_work_over_the_memory_limit_is_killed():
    with pytest.raises(DocumentLimitExceeded, match="時間或記憶體上限"):
        run_isolated(deque, replace(LIMITS, max_parse_memory_bytes=300 * MIB), range(10 ** 12))
def test_results_over_the_limit_are_not_sent_back():
    with pytest.raises(DocumentLimitExceeded, match="內容超過上限"):
        run_isolated(bytes, replace(LIMITS, max_parse_result_bytes=1000), 2000)
def test_a_crashed_worker_is_reported_and_replaced():
    with pytest.raises(DocumentLimitExceeded):
        run_isolated(os._exit, LIMITS, 1)
    assert run_isolated(len, LIMITS, "abc") == 3
def test_errors_keep_their_type_and_reason(tmp_path):
    path = saved(tmp_path, "broken.docx", b"PK\x03\x04 broken")
    with pytest.raises(DocumentRejected, match="無效的 Office 文件格式"):
        DocumentProcessor.extract_document(path, "", LIMITS, None)
    with pytest.raises(ZeroDivisionError):
        run_isolated(divmod, LIMITS, 1, 0)
def test_documents_are_parsed_outside_the_server_process(tmp_path):
    word = file_builders.build_file(".docx", {"content": "# 出差規定\n\n住宿上限 5,500 元"})
    assert DocumentProcessor.extract_document(saved(tmp_path, "a.docx", word), "", ADMIN_UPLOAD_EXTRACTION_LIMITS, None).text == "# 出差規定\n住宿上限 5,500 元"
    records = DocumentProcessor.extract_document(saved(tmp_path, "a.csv", "項目,上限\n住宿,5500".encode()), "", LIMITS, None).records
    assert records[0].fields == (("項目", "住宿"), ("上限", "5500"))
    pdf = file_builders.build_file(".pdf", {"content": "住宿上限 5,500 元"})
    assert "住宿上限 5,500 元" in DocumentProcessor.extract_document(saved(tmp_path, "a.pdf", pdf), "", LIMITS, None).text
    assert file_preview.build_preview("a.docx", word, LIMITS, True)["type"] == "document"
    assert file_preview.render_pdf_page(pdf, 1).startswith(b"\x89PNG")
    assert "住宿上限 5,500 元" in file_builders.file_text("a.docx", word)
    edited = file_builders.edit_file("a.docx", word, {"edits": [{"find": "5,500", "replace": "6,000"}]})
    assert "住宿上限 6,000 元" in file_builders.file_text("a.docx", edited)
def test_ocr_is_called_from_the_server_process(tmp_path):
    seen = []
    def ocr(png):
        seen.append((os.getpid(), png[:4]))
        return "掃描頁的文字"
    text = DocumentProcessor.extract_document(saved(tmp_path, "scan.pdf", scanned_pdf(3)), "", LIMITS, ocr).text
    assert seen == [(os.getpid(), b"\x89PNG")] * 3
    assert text.count("掃描頁的文字") == 3
def test_documents_over_the_time_limit_are_refused_by_every_entry_point(monkeypatch, tmp_path):
    data = large_pdf()
    limits = replace(LIMITS, max_parse_seconds=0)
    monkeypatch.setattr(parse_sandbox, "PARSE_WATCH_INTERVAL_SECONDS", 0.01)
    monkeypatch.setattr(file_builders, "CHAT_ATTACHMENT_EXTRACTION_LIMITS", limits)
    monkeypatch.setattr(file_preview, "CHAT_ATTACHMENT_EXTRACTION_LIMITS", limits)
    with pytest.raises(DocumentLimitExceeded, match="時間或記憶體上限"):
        DocumentProcessor.extract_document(saved(tmp_path, "large.pdf", data), "", limits, None)
    with pytest.raises(ConversationFileError, match="時間或記憶體上限"):
        file_builders.file_text("large.pdf", data)
    with pytest.raises(ConversationFileError, match="時間或記憶體上限"):
        file_preview.render_pdf_page(data, 1)