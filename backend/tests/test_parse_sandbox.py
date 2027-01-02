import io
import os
import pickle
import shutil
import socket
import struct
import subprocess
import sys
import time
import zipfile
from collections import deque
from dataclasses import replace
from pathlib import Path
from PIL import Image
import pymupdf
import pytest
from app.core.config import Settings, settings
from app.core.landlock import landlock_version
from app.core.limits import ADMIN_UPLOAD_EXTRACTION_LIMITS, CHAT_ATTACHMENT_EXTRACTION_LIMITS, MIB
from app.core.seccomp import ALLOW, REFUSE, SYSTEMS, X32_CALLS, refusing_program
from app.core.request_context import begin_request, bind_request_user, end_request
from app.services import document_processor, file_builders, file_preview, parse_sandbox
from app.services.conversation_files import ConversationFileError
from app.services.document_processor import DocumentLimitExceeded, DocumentProcessor, DocumentRejected
from app.services.parse_sandbox import InputFile, OutputDirectory, run_isolated
LIMITS = CHAT_ATTACHMENT_EXTRACTION_LIMITS
@pytest.fixture(autouse=True)
def isolated_parsing(inline_parsing, monkeypatch):
    monkeypatch.setattr(parse_sandbox, "inline", False)
    token = begin_request("parse-test")
    bind_request_user(1)
    yield
    end_request(token)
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
def test_work_runs_in_another_process_that_only_the_same_user_reuses():
    first = run_isolated(os.getpid, LIMITS)
    assert first != os.getpid()
    assert run_isolated(os.getpid, LIMITS) == first
    bind_request_user(2)
    second = run_isolated(os.getpid, LIMITS)
    assert second not in (os.getpid(), first)
    bind_request_user(1)
    assert run_isolated(os.getpid, LIMITS) == first
def test_the_worker_does_not_receive_the_servers_secrets(monkeypatch):
    monkeypatch.setenv("SOME_SERVICE_TOKEN", "server-only-value")
    monkeypatch.setenv("EMAIL_ENABLED", "true")
    smtp_settings = {name: "" for name in Settings.model_fields if name.startswith("SMTP_")}
    for name in smtp_settings:
        monkeypatch.setenv(name, "server-only-value")
    environment = parse_sandbox.worker_environment("work")
    assert "SOME_SERVICE_TOKEN" not in environment
    assert "SMTP_PASSWORD" in smtp_settings and environment.items() >= {**smtp_settings, "EMAIL_ENABLED": "false"}.items()
    assert run_isolated(eval, LIMITS, "__import__('app.core.config').core.config.settings.SMTP_PASSWORD") is None
    for name in ("DATABASE_URL", "TOOL_SECRETS_KEY"):
        assert run_isolated(eval, LIMITS, f"__import__('app.core.config').core.config.settings.{name}") != getattr(settings, name)
    assert run_isolated(eval, LIMITS, "__import__('app.core.config').core.config.settings.UPLOAD_DIR") == settings.UPLOAD_DIR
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
def test_errors_of_other_libraries_arrive_as_the_closest_built_in_error():
    with pytest.raises(ValueError, match="JSONDecodeError: Expecting value"):
        run_isolated(eval, LIMITS, "__import__('json').loads('x')")
    with pytest.raises(Exception, match="BadZipFile: File is not a zip file"):
        run_isolated(eval, LIMITS, "__import__('zipfile').ZipFile(__import__('io').BytesIO(b'x'))")
@pytest.mark.parametrize("reply", [
    pickle.dumps((True, os.system, "")),
    pickle.dumps((True, DocumentRejected, "")),
    pickle.dumps((True, DocumentRejected("reason"), "")),
])
def test_replies_cannot_name_classes_or_functions(reply):
    with pytest.raises(pickle.UnpicklingError, match="不可回傳"):
        parse_sandbox._unpacked(reply)
@pytest.mark.parametrize("reference", [
    ("data", "DocumentRejected", ("reason",)),
    ("error", "SystemExit", (1,)),
    ("error", "eval", ("1",)),
    ("error", "ExtractionResult", ()),
])
def test_replies_can_only_build_the_listed_results_and_errors(reference):
    class Forged(pickle.Pickler):
        def persistent_id(self, obj):
            return reference if obj == "forged" else None
    buffer = io.BytesIO()
    Forged(buffer).dump((True, "forged", ""))
    with pytest.raises(pickle.UnpicklingError, match="不可回傳"):
        parse_sandbox._unpacked(buffer.getvalue())
def archive_of(*names):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name in names:
            archive.writestr(name, "content")
    return buffer.getvalue()
def test_files_are_handed_over_and_collected_as_copies(tmp_path):
    source, collected = InputFile(saved(tmp_path, "pages.zip", archive_of("0.png", "1.png"))), tmp_path / "collected"
    collected.mkdir()
    run_isolated(shutil.unpack_archive, LIMITS, source, OutputDirectory(str(collected)))
    assert sorted(path.name for path in collected.iterdir()) == ["0.png", "1.png"]
    assert run_isolated(os.path.getsize, LIMITS, source) == os.path.getsize(source.path)
    assert run_isolated(eval, LIMITS, "[__import__('os').listdir(path) for path in __import__('sys').argv[1:3]]") == [[], []]
def test_only_regular_files_are_collected(tmp_path):
    collected = tmp_path / "collected"
    collected.mkdir()
    with pytest.raises(RuntimeError, match="不是檔案"):
        run_isolated(shutil.unpack_archive, LIMITS, InputFile(saved(tmp_path, "pages.zip", archive_of("nested/0.png"))), OutputDirectory(str(collected)))
@pytest.mark.skipif(landlock_version() == 0, reason="需要 Linux 核心的 Landlock")
def test_the_worker_cannot_reach_the_servers_files_processes_or_network(tmp_path):
    secret = saved(tmp_path, "secret.txt", b"secret")
    attempts = [
        (open, secret),
        (open, str(tmp_path / "new.txt"), "w"),
        (open, f"/proc/{os.getpid()}/environ"),
        (os.listdir, str(tmp_path)),
        (os.unlink, secret),
        (os.symlink, secret, "/tmp/askmiao-link"),
        (subprocess.check_output, ["/bin/true"]),
    ]
    if landlock_version() >= 6:
        attempts.append((os.kill, os.getpid(), 0))
    for function, *args in attempts:
        with pytest.raises(PermissionError):
            run_isolated(function, LIMITS, *args)
@pytest.mark.skipif(sys.platform != "linux", reason="系統呼叫限制只在 Linux 有效")
@pytest.mark.parametrize("family", [socket.AF_INET, socket.AF_INET6, socket.AF_UNIX] if sys.platform == "linux" else [None])
def test_the_worker_cannot_open_any_socket(family):
    for kind in (socket.SOCK_STREAM, socket.SOCK_DGRAM):
        with pytest.raises(PermissionError):
            run_isolated(socket.socket, LIMITS, family, kind)
def answer(program, number, architecture):
    data = struct.pack("=iI", number, architecture)
    position = value = 0
    while True:
        code, if_true, if_false, operand = struct.unpack_from("=HBBI", program, position * 8)
        if code == 0x06:
            return operand
        if code == 0x20:
            value = struct.unpack_from("=I", data, operand)[0]
        position += 1 + (0 if code == 0x20 else if_true if (value == operand if code == 0x15 else value >= operand) else if_false)
@pytest.mark.parametrize("name", SYSTEMS)
def test_only_the_listed_calls_are_refused(name):
    architecture, calls = SYSTEMS[name]["architecture"], SYSTEMS[name]["refused"]
    assert set(calls) == {"socket", "io_uring_setup", "ptrace", "process_vm_readv", "process_vm_writev", "request_key"}
    program = refusing_program(architecture, calls.values())
    assert {number for number in range(600) if answer(program, number, architecture) == REFUSE} == set(calls.values())
    assert answer(program, 0, architecture) == ALLOW
    assert answer(program, X32_CALLS + calls["socket"], architecture) == REFUSE
    assert answer(program, 0, 0x40000003) == REFUSE
@pytest.mark.skipif(sys.platform != "linux", reason="系統呼叫限制只在 Linux 有效")
def test_linux_refuses_every_listed_call():
    script = """
import ctypes, platform
from app.core.seccomp import SYSTEMS, refuse_network
libc = ctypes.CDLL(None, use_errno=True)
def errors():
    found = {}
    for name, number in SYSTEMS[platform.machine()]["refused"].items():
        ctypes.set_errno(0)
        libc.syscall(number, *(ctypes.c_long(0),) * 6)
        found[name] = ctypes.get_errno()
    return found
before = errors()
refuse_network()
print(sorted(name for name, code in errors().items() if code != 13), sorted(name for name, code in before.items() if code == 13))
"""
    done = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, cwd=Path(__file__).parents[1])
    assert done.stdout.strip() == "[] []", done.stderr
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
def test_images_are_decoded_outside_the_server_process(monkeypatch, tmp_path):
    def decoded_in_the_server(*args):
        raise AssertionError("圖片在後端行程中解碼")
    monkeypatch.setattr(document_processor, "png_bytes", decoded_in_the_server)
    buffer = io.BytesIO()
    Image.new("RGB", (40, 20), "white").save(buffer, "PNG")
    path = saved(tmp_path, "leave.png", buffer.getvalue())
    assert DocumentProcessor.extract_document(path, "", LIMITS, lambda png: str(png[:4])).text == str(b"\x89PNG")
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