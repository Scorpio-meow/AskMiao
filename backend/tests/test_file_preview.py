import asyncio
import io
import json
import threading
import time
from datetime import datetime
import pymupdf
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pptx import Presentation
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.api import chat as chat_api
from app.api import documents as documents_api
from app.core.config import settings
from app.core.jwt_auth import get_current_user_from_token
from app.core.limits import CHAT_ATTACHMENT_EXTRACTION_LIMITS, FILE_PREVIEW_PAGE_MAX_PIXELS
from app.core.security import SecurityHeadersMiddleware
from app.core.user_context import get_current_user_id
from app.models import Conversation, User
from app.models import Document as DbDocument
from app.models.database import Base, get_db
from app.services import conversation_files as files
from app.services import file_builders, file_preview
from app.services.web_page_check import blocked_in_preview
from test_conversation_files import add, session_factory
MARKDOWN = "# 出差規定\n\n住宿上限每晚 **5,500 元**。\n\n- 出發前申請\n\n| 項目 | 上限 |\n|---|---|\n| 住宿 | 5,500 元 |"
def preview(filename, data, allow_html=True):
    return file_preview.build_preview(filename, data, CHAT_ATTACHMENT_EXTRACTION_LIMITS, allow_html)
def test_office_files_become_structured_previews():
    document = preview("a.docx", file_builders.build_file(".docx", {"content": MARKDOWN}))
    assert [block["type"] for block in document["blocks"]] == ["heading", "paragraph", "list_item", "table"]
    assert document["blocks"][1]["runs"][1] == {"text": "5,500 元", "bold": True, "italic": False}
    assert document["blocks"][3]["rows"] == [["項目", "上限"], ["住宿", "5,500 元"]]
    sheets = preview("a.xlsx", file_builders.build_file(".xlsx", {"sheets": [{"name": "表", "rows": [["項目", 1.0, None], ["=SUM(A1)", 2.5]]}]}))
    assert sheets["sheets"] == [{"name": "表", "rows": [["項目", "1"], ["=SUM(A1)", "2.5"]], "truncated": False}]
    slides = preview("a.pptx", file_builders.build_file(".pptx", {"slides": [{"title": "重點", "bullets": ["一", "二"], "notes": "備忘"}]}))
    assert slides["slides"][0] == {"number": 1, "title": "重點", "notes": "備忘", "items": [{"type": "text", "level": 0, "text": "一"}, {"type": "text", "level": 0, "text": "二"}], "images": 0}
def test_large_tables_are_cut_and_marked(monkeypatch):
    monkeypatch.setattr(file_preview, "FILE_PREVIEW_SHEET_ROWS", 2)
    monkeypatch.setattr(file_preview, "FILE_PREVIEW_SHEET_COLUMNS", 2)
    sheets = preview("a.csv", "a,b,c\n1,2\n3,4\n5,6".encode())
    assert sheets["sheets"][0] == {"name": "a.csv", "rows": [["a", "b"], ["1", "2"]], "truncated": True}
def test_text_markdown_html_and_binary_files():
    assert preview("a.md", MARKDOWN.encode())["type"] == "markdown"
    assert preview("LICENSE", b"MIT License") == {"type": "text", "text": "MIT License", "truncated": False}
    assert preview("a.html", b"<h1>x</h1>") == {"type": "html", "outside_hosts": [], "text": "<h1>x</h1>", "truncated": False}
    assert preview("a.html", b"caf\xe9 <b>x</b>") == {"type": "html", "outside_hosts": [], "text": "caf� <b>x</b>", "truncated": False}
    assert preview("a.html", b"<h1>x</h1>", allow_html=False)["text"] == "<h1>x</h1>"
    assert preview("a.bin", bytes(range(256)))["type"] == "unsupported"
    assert preview("a.pdf", b"not a pdf") == {"type": "unsupported", "reason": "PDF 檔案損毀，無法預覽"}
def test_pdf_pages_render_as_bounded_images():
    data = file_builders.build_file(".pdf", {"content": MARKDOWN})
    assert preview("a.pdf", data) == {"type": "pages", "page_count": 1}
    assert file_preview.render_pdf_page(data, 1).startswith(b"\x89PNG")
    with pytest.raises(files.ConversationFileError, match="頁碼超出範圍"):
        file_preview.render_pdf_page(data, 2)
    with pymupdf.open() as huge:
        huge.new_page(width=10_000, height=4_000)
        big = huge.tobytes()
    with pymupdf.open(stream=file_preview.render_pdf_page(big, 1), filetype="png") as image:
        assert max(image[0].rect.width, image[0].rect.height) <= FILE_PREVIEW_PAGE_MAX_PIXELS
@pytest.fixture
def client(session_factory):
    with session_factory() as db:
        for user_id in (1, 2):
            db.add(User(id=user_id, username=f"u{user_id}", email=f"u{user_id}@example.com", hashed_password="x", tokens_valid_after=datetime.utcnow()))
        db.commit()
    app = FastAPI()
    app.add_middleware(SecurityHeadersMiddleware)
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
def test_preview_and_pages_are_limited_to_the_owner(client, session_factory):
    http, current = client
    pdf = add(session_factory, "報告.pdf", file_builders.build_file(".pdf", {"content": MARKDOWN}))
    assert http.get(f"/api/chat/files/{pdf.id}/preview").json() == {"type": "pages", "page_count": 1}
    page = http.get(f"/api/chat/files/{pdf.id}/pages/1")
    assert page.status_code == 200 and page.headers["content-type"] == "image/png"
    assert http.get(f"/api/chat/files/{pdf.id}/pages/2").status_code == 404
    current["user_id"] = 2
    assert http.get(f"/api/chat/files/{pdf.id}/preview").status_code == 404
    assert http.get(f"/api/chat/files/{pdf.id}/pages/1").status_code == 404
def test_recent_files_keep_only_the_newest_entries():
    loads = []
    cache = file_preview.RecentFiles(2)
    def loader(value):
        return lambda: loads.append(value) or value
    assert [cache.get(key, loader(key.encode())) for key in ("a", "b", "a", "c", "b")] == [b"a", b"b", b"a", b"c", b"b"]
    assert loads == [b"a", b"b", b"c", b"b"]
def test_previews_read_files_only_while_holding_a_parse_slot(client, session_factory, tmp_path, monkeypatch):
    http, _ = client
    held = []
    slots = file_builders.ExtractionSlots(1)
    monkeypatch.setattr(chat_api, "extraction_slots", slots)
    monkeypatch.setattr(documents_api, "extraction_slots", slots)
    real_preview_bytes = chat_api._preview_bytes
    real_read_file = documents_api._read_file
    monkeypatch.setattr(chat_api, "_preview_bytes", lambda bind, file: held.append(slots.locked()) or real_preview_bytes(bind, file))
    monkeypatch.setattr(documents_api, "_read_file", lambda path: held.append(slots.locked()) or real_read_file(path))
    pdf_data = file_builders.build_file(".pdf", {"content": MARKDOWN})
    pdf = add(session_factory, "報告.pdf", pdf_data)
    assert http.get(f"/api/chat/files/{pdf.id}/preview").status_code == 200
    assert http.get(f"/api/chat/files/{pdf.id}/pages/1").status_code == 200
    monkeypatch.setattr(documents_api, "UPLOAD_DIR", str(tmp_path))
    (tmp_path / "規章.pdf").write_bytes(pdf_data)
    with session_factory() as db:
        db.add(DbDocument(id=1, filename="規章.pdf", content="規章"))
        db.commit()
    app = FastAPI()
    app.include_router(documents_api.router, prefix="/api/documents")
    app.dependency_overrides[get_db] = lambda: session_factory()
    app.dependency_overrides[get_current_user_from_token] = lambda: {"user_id": 1, "is_admin": True}
    admin = TestClient(app)
    assert admin.get("/api/documents/1/preview").status_code == 200
    assert admin.get("/api/documents/1/pages/1").status_code == 200
    assert held == [True, True, True, True]
def test_web_pages_open_only_through_a_short_lived_sandboxed_link(client, session_factory, monkeypatch):
    http, current = client
    monkeypatch.setattr(settings, "COOKIE_SECURE", False)
    page = add(session_factory, "首頁.html", "<h1>首頁</h1><script>1</script>".encode())
    notes = add(session_factory, "筆記.md", b"# x")
    def open_page(run_scripts):
        token = http.post(f"/api/chat/files/{page.id}/view-token", json={"run_scripts": run_scripts}).json()["token"]
        return token, http.get(f"/api/chat/files/{page.id}/view", params={"token": token})
    assert http.post(f"/api/chat/files/{notes.id}/view-token", json={"run_scripts": False}).status_code == 400
    token, view = open_page(False)
    assert view.status_code == 200 and view.text == "<h1>首頁</h1><script>1</script>"
    policy = view.headers["content-security-policy"]
    assert (view.headers["referrer-policy"], view.headers["x-dns-prefetch-control"]) == ("no-referrer", "off")
    assert policy.startswith("sandbox; script-src 'none'; default-src 'none'") and "frame-ancestors 'self'" in policy
    assert open_page(True)[1].headers["content-security-policy"].startswith("sandbox allow-scripts; script-src 'unsafe-inline'; default-src 'none'")
    assert "x-frame-options" not in view.headers
    assert http.get(f"/api/chat/files/{page.id}").headers["x-frame-options"] == "DENY"
    assert http.get(f"/api/chat/files/{notes.id}/view", params={"token": token}).status_code == 403
    assert http.get(f"/api/chat/files/{page.id}/view", params={"token": "forged"}).status_code == 403
    assert http.get(f"/api/chat/files/{page.id}/view", params={"token": files.view_token(2, page.id, False, http.cookies[chat_api.FILE_VIEWER_COOKIE])}).status_code == 404
    monkeypatch.setattr(files, "FILE_VIEW_TOKEN_SECONDS", -1)
    assert http.get(f"/api/chat/files/{page.id}/view", params={"token": token}).status_code == 403
def test_web_page_previews_drop_the_tags_that_open_outside_connections():
    page = (
        b'<head><LINK\trel="preconnect" href="https://a.example"><link/rel=dns-prefetch href=//b.example><title>t</title></head>'
        b'<iframe srcdoc="&lt;link rel=preconnect href=https://c.example&gt;"></iframe><IFrame src=https://d.example></IFRAME><frame src=//e.example>'
    )
    cleaned = file_preview.without_outside_connections(page).lower()
    assert not any(tag in cleaned for tag in (b"<link", b"<iframe", b"</iframe", b"<frame"))
    kept = b"<style>a{}</style><linked-list></linked-list><p>link iframe</p><frameset></frameset>"
    assert file_preview.without_outside_connections(kept) == kept
    assert file_preview.without_outside_connections("<p>中文</p>".encode("big5")) == "<p>中文</p>".encode("utf-8")
    for encoding in ("utf-16", "cp1252"):
        shown = file_preview.without_outside_connections('<p>café</p><link rel="preconnect" href="https://a.example">'.encode(encoding)).decode()
        assert shown.startswith("<p>café</p><meta ")
def test_knowledge_base_preview_is_admin_only_and_falls_back_to_stored_text(session_factory, tmp_path, monkeypatch):
    monkeypatch.setattr(documents_api, "UPLOAD_DIR", str(tmp_path))
    (tmp_path / "規章.pdf").write_bytes(file_builders.build_file(".pdf", {"content": MARKDOWN}))
    with session_factory() as db:
        db.add_all([DbDocument(id=1, filename="規章.pdf", content="規章"), DbDocument(id=2, filename="遺失.docx", content="擷取出的文字")])
        db.commit()
    app = FastAPI()
    app.include_router(documents_api.router, prefix="/api/documents")
    def override_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()
    user = {"user_id": 1, "username": "admin", "is_admin": True}
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user_from_token] = lambda: user
    http = TestClient(app)
    assert http.get("/api/documents/1/preview").json() == {"type": "pages", "page_count": 1}
    assert http.get("/api/documents/1/pages/1").headers["content-type"] == "image/png"
    assert http.get("/api/documents/2/preview").json() == {"type": "text", "text": "擷取出的文字", "truncated": False, "notice": "伺服器上找不到原始檔，以下是擷取出的文字"}
    assert http.get("/api/documents/2/pages/1").status_code == 404
    user["is_admin"] = False
    assert http.get("/api/documents/1/preview").status_code == 403
def test_upload_limit_comes_from_settings_and_is_admin_only(monkeypatch):
    monkeypatch.setattr(documents_api, "MAX_FILE_SIZE_MB", 25)
    app = FastAPI()
    app.include_router(documents_api.router, prefix="/api/documents")
    user = {"user_id": 1, "username": "admin", "is_admin": True}
    app.dependency_overrides[get_current_user_from_token] = lambda: user
    http = TestClient(app)
    assert http.get("/api/documents/upload-limits").json() == {"max_file_size_mb": 25}
    user["is_admin"] = False
    assert http.get("/api/documents/upload-limits").status_code == 403
def test_assistant_can_create_web_pages():
    assert ".html" in file_builders.CREATABLE_EXTENSIONS
    assert file_builders.build_file(".html", {"content": "<p>hi</p>"}) == b"<p>hi</p>"
@pytest.mark.parametrize("page, hosts", [
    ('<script src="https://cdn.tailwindcss.com"></script><link rel="stylesheet" href="https://fonts.googleapis.com/css2">', ["cdn.tailwindcss.com", "fonts.googleapis.com"]),
    ("<style>@import url('//a.example/x'); b{background:url(https://b.example/y.png)}</style><img alt='a>b' src='HTTPS://C.example/z'>", ["a.example", "b.example", "c.example"]),
    ("<script>s.src = 'https://unpkg.com/x'; fetch(`https://api.example/v1`); const items = [{img: 'https://my_cdn.example/a.png'}]</script>", ["unpkg.com", "api.example", "my_cdn.example"]),
    ('<script type="importmap">{"imports": {"react": "https://esm.sh/react"}}</script>', ["esm.sh"]),
    ("<div style=\"background:url('https://a.example/x.png')\"></div><img srcset='/a.png 1x, https://b.example/b.png 2x'>", ["a.example", "b.example"]),
    ('<a href="https://github.com/mrdoob/three.js">連結</a><link rel="canonical" href="https://b.example"><svg xmlns="http://www.w3.org/2000/svg"></svg><p>src=https://c.example</p>', []),
    ('<!-- <script src="https://cdn.example/x.js"></script> --><pre>&lt;script src="https://unpkg.com/react.js"&gt;</pre>', []),
    ('<script src="app.js"></script><img src="data:image/png;base64,AA//BB"><script>/* fetch("https://d.example") */ const u = new URL("https://e.example/maps") // from "https://f.example"\n</script>', []),
    ('<script src="https://www.gov.example@a.example/x.js"></script><img src="https://user:pw@b.example/x.png"><img src="https://c.example/npm/@babel/x.js">', ["a.example", "b.example", "c.example"]),
    ('<audio src="data:audio/mp3;base64,//uQxAAAAA"></audio><img srcset="data:image/png;base64,//uQxAAAAA 1x">', []),
    ("<script>const p = [{image: 'https://a.example/photo-1?w=4'}]; i.src = p.image || 'https://b.example/6'; i.setAttribute('src', 'https://c.example/2')</script>", ["a.example", "b.example", "c.example"]),
    ("<script>const API = 'https://a.example/v1', x = 1; fetch(`${API}/orders`); const HOME = 'https://home.example'; q.open('GET', 'https://b.example/d'); new WebSocket('wss://c.example/'); $.ajax({url: 'https://d.example/x'})</script>", ["b.example", "c.example", "d.example", "a.example"]),
    ("<script>const l = [{url: 'https://github.example/three.js'}]; e.innerHTML = `<a href=\"https://github.example/next.js\">x</a>`; const t = 'https://tile.example/{z}/{x}/{y}.png'</script>", []),
    ("<script>const l = document.createElement('link'); l.href = 'https://a.example/x.css'</script>", ["a.example"]),
])
def test_web_page_previews_name_the_sites_they_do_not_load_from(page, hosts):
    assert preview("a.html", page.encode())["outside_hosts"] == hosts
    assert preview("a.html", page.encode("utf-16"))["outside_hosts"] == hosts
@pytest.mark.parametrize("page, blocked", [
    ("<style>a{}</script><body><p>x</p><script>go()</script>", {"unclosed_tags": ["style"]}),
    ("<style>a{}</styles><body><p>x</p><style>b{}</style>", {"unclosed_tags": ["style"]}),
    ("<style>a{}</style><script>draw()<p>x</p>", {"unclosed_tags": ["script"]}),
    ("<title>x</title><STYLE>a{}</Style ><script>let a = '<style>'</script><!-- <script> --><svg><title /></svg>", {}),
    ("<button onclick=\"if (confirm(&quot;刪除?&quot;)) { go() }\">刪除</button><script>window.alert(1)</script>", {"browser_dialogs": ["alert", "confirm"]}),
    ("<script>function confirm(m) { show(m) } confirm('x'); ui.prompt(); class A { alert(m) { show(m) } } // alert(1)\n</script><p>用 alert() 顯示</p>", {}),
    ("<script>try { localStorage.a = 1 } catch {} // sessionStorage.b\n document.cookie</script>", {"browser_storage": ["document.cookie", "localStorage"]}),
    ("<p>本網站用 localStorage.theme 儲存偏好</p><script type='application/ld+json'>{\"a\": \"localStorage.x\"}</script>", {}),
    ("<style>/* <div> 分成三欄，<body> 撐滿 */ a{}</style><p>x</p>", {}),
    ("<title>訂單<style>a{}</style><body><p>x</p>", {"unclosed_tags": ["title"]}),
    ("<body><!-- 頁首 <h1>x</h1>", {"unclosed_tags": ["!--"]}),
    ("<script>const alert = document.createElement('div'); i.alert = 1; function f() { window.prompt('x') }; confirm('y')</script>", {"browser_dialogs": ["confirm", "prompt"]}),
    ("<script>class D { confirm(m, ok = () => {}) { show(m) } } this.#alert('a')</script><script>const { prompt } = dialogs(); prompt('x')</script>", {}),
    ("<script>const quiz = ['alert()', \"localStorage.setItem('k')\"]; const m = t.replace(/`([^`]+)`/g, 'x')\n// alert() localStorage.a\n</script>", {}),
    ("<script>e.innerHTML = '<button onclick=\"alert(1)\">x</button>'; const s = window.localStorage; s.getItem('a')</script>", {"browser_dialogs": ["alert"], "browser_storage": ["localStorage"]}),
    ("<form onsubmit='return false'></form><form onsubmit='event.preventDefault(); return false;'></form><script>f.addEventListener('submit', e => e.preventDefault())</script>", {}),
    ("<a title='&#" + "9" * 5000 + ";'>x</a>", {}),
    ("<form onsubmit='add(event)'><button>送出</button></form>", {"form_submit": ["submit"]}),
    ("<form><button type=button onclick='add()'>送出</button></form><script>f.addEventListener('submit', add)</script>", {"form_submit": ["submit"]}),
])
def test_what_the_preview_blocks_is_found_in_code_and_not_in_text(page, blocked):
    assert blocked_in_preview(page) == blocked
def test_checking_a_web_page_takes_linear_time():
    parts = ("<img ", "<a \"'>", "<title>", "<!--", "<script>", "<style></style>", "src = ", "url(", "/*", "from  ", "\\'", "`", '"//a', '"//' + "." * 753, "alert(", "aaaa", '<a ">"', "(/[", "confirm((", "image:", "fetch(", "$.ajax(", "const a='//a", "//a@", "function ", "= ")
    started = time.perf_counter()
    for part in parts:
        repeated = part * (400_000 // len(part))
        for page in (repeated, "<img " + repeated, f"<script>{repeated}</script>", f"<script>'{repeated}", f"<style>{repeated}</style>"):
            blocked_in_preview(page)
    assert time.perf_counter() - started < 40
def test_created_files_report_their_structure_for_checking():
    check = lambda filename, data: file_preview.structure_check(filename, data, CHAT_ATTACHMENT_EXTRACTION_LIMITS)
    assert check("a.docx", file_builders.build_file(".docx", {"content": MARKDOWN})) == {"headings": ["出差規定"], "paragraphs": 2, "tables": 1}
    assert check("a.xlsx", file_builders.build_file(".xlsx", {"sheets": [{"name": "表", "rows": [["項目", "上限"], ["住宿", 5500], ["膳雜", 80]]}]})) == {
        "sheets": [{"name": "表", "rows": 3, "columns": 2, "truncated": False}]
    }
    assert check("a.pptx", file_builders.build_file(".pptx", {"slides": [{"title": "重點"}, {"title": "結論"}]})) == {"slides": 2, "titles": ["重點", "結論"], "crowded": []}
    assert check("a.pdf", file_builders.build_file(".pdf", {"content": MARKDOWN})) == {"pages": 1}
    assert check("a.md", "第一行\n第二行".encode()) == {"characters": 7, "lines": 2}
    assert check("a.docx", b"not a docx")["problem"]
    assert check("a.html", "<p>可以\n預覽</p>".encode()) == {"characters": 12, "lines": 2, "blocked": {}}
    assert check("a.html", "<script src='//x.example/a'></script>".encode())["blocked"] == {"outside_hosts": ["x.example"]}
def test_a_web_page_link_works_only_in_the_browser_and_frame_it_was_made_for(client, session_factory, monkeypatch):
    http, _ = client
    monkeypatch.setattr(settings, "COOKIE_SECURE", False)
    page = add(session_factory, "首頁.html", b"<h1>x</h1>")
    created = http.post(f"/api/chat/files/{page.id}/view-token", json={"run_scripts": True})
    cookie = created.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "path=/api/chat/files" in cookie
    link = {"url": f"/api/chat/files/{page.id}/view", "params": {"token": created.json()["token"]}}
    assert http.get(**link, headers={"Sec-Fetch-Dest": "iframe"}).status_code == 200
    assert http.get(**link, headers={"Sec-Fetch-Dest": "document"}).status_code == 403
    again = http.post(f"/api/chat/files/{page.id}/view-token", json={"run_scripts": False})
    assert again.status_code == 200 and http.get(**link).status_code == 200
    other_browser = TestClient(http.app)
    assert other_browser.get(**link).status_code == 403
    other_browser.cookies.set("askmiao_file_viewer", "x" * 43)
    assert other_browser.get(**link).status_code == 403
@pytest.mark.asyncio
async def test_waiting_previews_are_limited_per_user_and_hold_no_connection(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'preview.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory() as db:
        db.add_all([Conversation(id=user_id * 10, user_id=user_id, title="對話") for user_id in (1, 2)])
        db.commit()
    mine, theirs = add(factory, "a.md", b"# x"), add(factory, "b.md", b"# y", conversation_id=20, user_id=2)
    arrived = []
    class CountedSlots(file_builders.ExtractionSlots):
        async def run(self, user_id, *args):
            arrived.append(user_id)
            return await super().run(user_id, *args)
    async def until_arrived(count):
        async with asyncio.timeout(20):
            while len(arrived) < count:
                await asyncio.sleep(0.01)
    monkeypatch.setattr(chat_api, "extraction_slots", CountedSlots(1))
    started, finish = threading.Event(), threading.Event()
    real_preview = chat_api.preview_json
    def slow_preview(*args):
        started.set()
        finish.wait(60)
        return real_preview(*args)
    monkeypatch.setattr(chat_api, "preview_json", slow_preview)
    waiting = [asyncio.create_task(chat_api.preview_conversation_file(mine.id, db=factory(), user_id=1)) for _ in range(8)]
    try:
        await until_arrived(8)
        assert await asyncio.to_thread(started.wait, 20)
        with pytest.raises(HTTPException) as raised:
            await chat_api.preview_conversation_file(mine.id, db=factory(), user_id=1)
        assert raised.value.status_code == 429
        other = asyncio.create_task(chat_api.preview_conversation_file(theirs.id, db=factory(), user_id=2))
        await until_arrived(10)
        assert engine.pool.checkedout() == 0
    finally:
        finish.set()
    assert [json.loads(preview.body)["type"] for preview in await asyncio.gather(*waiting, other)] == ["markdown"] * 9
    engine.dispose()
def deck(*bullets, title="出差規定"):
    return file_builders.build_file(".pptx", {"slides": [{"title": title, "bullets": list(lines)} for lines in bullets]})
def body_sizes(data):
    return [{run.font.size.pt for paragraph in slide.placeholders[1].text_frame.paragraphs for run in paragraph.runs} for slide in Presentation(io.BytesIO(data)).slides]
def test_slides_use_the_whole_width_and_shrink_long_text():
    short, medium, long = ["住宿上限"] * 5, ["住宿上限"] * 8, ["每日膳雜費依出差地區與天數計算，超過上限時先取得主管同意"] * 9
    data = deck(short, medium, long)
    presentation = Presentation(io.BytesIO(data))
    for shape in presentation.slides[0].placeholders:
        assert abs(shape.left * 2 + shape.width - presentation.slide_width) < 10
        assert shape.width > presentation.slide_width * 0.85
    assert body_sizes(data) == [{32}, {28}, {24}]
    assert file_preview.structure_check("a.pptx", data, CHAT_ATTACHMENT_EXTRACTION_LIMITS)["crowded"] == []
@pytest.mark.parametrize("bullets,title", [
    (["一行"], "第三季倉儲系統換版進度與下一步需要主管決定的事項以及預算說明"),
    ([("Daily allowance depends on the region and the number of days travelled " * 3)[:150]] * 4, "Travel"),
    (["客服回覆時間從 6 小時縮短為 2 小時"] * 9, "重點")
])
def test_text_that_fits_in_powerpoint_is_not_reported(bullets, title):
    assert file_preview.structure_check("a.pptx", deck(bullets, title=title), CHAT_ATTACHMENT_EXTRACTION_LIMITS)["crowded"] == []
def test_slides_with_too_much_text_are_reported():
    wall = ["每日膳雜費依出差地區與天數計算，超過上限時必須先取得主管同意，並在回程後七天內附上收據辦理核銷"] * 8
    data = deck(["住宿上限"], wall, ["一行"] * 11, ["住宿上限"])
    assert file_preview.structure_check("a.pptx", data, CHAT_ATTACHMENT_EXTRACTION_LIMITS)["crowded"] == [2, 3]
    assert file_preview.structure_check("a.pptx", deck(["一"], title="很長的標題" * 20), CHAT_ATTACHMENT_EXTRACTION_LIMITS)["crowded"] == [1]
    edited = file_builders.edit_file("a.pptx", deck(["住宿上限"]), {"edits": [{"find": "住宿上限", "replace": "每日膳雜費依出差地區與天數計算" * 40}]})
    assert file_preview.structure_check("a.pptx", edited, CHAT_ATTACHMENT_EXTRACTION_LIMITS)["crowded"] == [1]
def test_slide_text_without_its_own_size_is_not_judged():
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[1])
    slide.placeholders[1].text_frame.text = "很長的內文" * 300
    buffer = io.BytesIO()
    presentation.save(buffer)
    assert file_preview.structure_check("a.pptx", buffer.getvalue(), CHAT_ATTACHMENT_EXTRACTION_LIMITS)["crowded"] == []
@pytest.mark.asyncio
async def test_the_model_is_told_which_slides_are_crowded():
    from app.rag.file_tools import _check
    check = await _check(1, "a.pptx", deck(["短"], ["一行"] * 15))
    assert "第 2 頁" in check["problem"] and "crowded" not in check
    assert "problem" not in await _check(1, "a.pptx", deck(["短"]))