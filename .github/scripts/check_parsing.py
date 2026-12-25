import os
import socket
import tempfile
from pathlib import Path
from app.core.landlock import landlock_version
from app.core.limits import ADMIN_UPLOAD_EXTRACTION_LIMITS as LIMITS
from app.services import file_builders, file_preview
from app.services.document_processor import DocumentProcessor
from app.services.parse_sandbox import run_isolated
TEXT = "住宿上限 5,500 元"
FILES = {
    "a.docx": {"content": TEXT},
    "a.pdf": {"content": TEXT},
    "a.xlsx": {"sheets": [{"name": "規定", "rows": [["項目", "說明"], ["出差", TEXT]]}]},
    "a.pptx": {"slides": [{"title": "規定", "bullets": [TEXT]}]},
}
PRIVATE = ("/app/keys", "/app/data", "/app/logs", f"/proc/{os.getpid()}")
def denied(function, *args) -> bool:
    try:
        run_isolated(function, LIMITS, *args)
    except PermissionError:
        return True
    return False
with tempfile.TemporaryDirectory() as directory:
    for name, payload in FILES.items():
        data = file_builders.build_file(Path(name).suffix, payload)
        path = Path(directory, name)
        path.write_bytes(data)
        if TEXT not in DocumentProcessor.extract_document(str(path), "", LIMITS, None).text:
            raise SystemExit(f"FAILED: {name} is not read")
        if file_preview.build_preview(name, data, LIMITS, True)["type"] == "unsupported":
            raise SystemExit(f"FAILED: {name} has no preview")
readable = [path for path in PRIVATE if not denied(os.listdir, path)]
if readable:
    raise SystemExit(f"FAILED: the parser can read {readable} (Landlock version {landlock_version()})")
if not all(denied(socket.socket, family, socket.SOCK_DGRAM) for family in (socket.AF_INET, socket.AF_INET6, socket.AF_UNIX)):
    raise SystemExit("FAILED: the parser can open a socket")
print(f"ok: documents are parsed without access to the server's files or the network (Landlock version {landlock_version()})")