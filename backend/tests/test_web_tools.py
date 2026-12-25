import asyncio
import logging
import random
import time
import httpx
import pytest
from app.core.config import settings
from app.core import html_text
from app.core.html_text import extract_readable_text, extract_text_and_title
from app.core.limits import MAX_UNBALANCED_PAGE_ELEMENTS
from app.rag import tools as tools_module
from app.rag import web_pages
from app.rag.indices.bm25_store import rank_passages
from app.rag.research_session import ResearchSession
from app.rag.tokenizers import configure_tokenizer
from app.rag.tools import ResearchToolRegistry
from app.rag.web_pages import split_passages
SEARCH_HOST = "searxng.internal:8080"
OVERTIME_PAGE = (
    "<html><head><title>加班費規定</title></head><body><main>"
    "<p>本局提供各項勞動法令的說明與申辦服務。</p>"
    f"<p>{'交通資訊與停車說明。' * 60}</p>"
    "<p>休息日加班費的計算方式：前 2 小時按平日每小時工資額另再加給 1 又 1/3 以上。</p>"
    "</main></body></html>"
)
PAGES = {
    "news.example.com/overtime": (OVERTIME_PAGE, "text/html; charset=utf-8"),
    "docs.example.com/about": ("<html><body><p>公司簡介與聯絡方式。</p></body></html>", "text/html"),
    "files.example.com/rules.pdf": ("%PDF-1.7 加班費", "application/pdf"),
    "more.example.com/x": ("<p>加班費</p>", "text/html"),
}
def assert_fast(func, *args):
    started = time.monotonic()
    result = func(*args)
    assert time.monotonic() - started < 2.0
    return result
@pytest.fixture(autouse=True)
def web_settings(monkeypatch):
    configure_tokenizer(None, [])
    monkeypatch.setattr(settings, "WEB_SEARCH_ENDPOINT", f"http://{SEARCH_HOST}/search")
    monkeypatch.setattr(settings, "WEB_FETCH_ALLOWED_DOMAINS", "*")
def search_result(url, snippet="摘要"):
    return {"url": url, "title": f"標題 {url}", "content": snippet, "engines": ["google cse"]}
def route(search_payload, pages=PAGES):
    def handler(request):
        if request.headers["host"] == SEARCH_HOST:
            return httpx.Response(200, json=search_payload, request=request)
        body, content_type = pages[request.headers["host"] + request.url.path]
        return httpx.Response(200, content=body.encode(), headers={"Content-Type": content_type}, request=request)
    return handler
def page_hosts(upstream):
    return [request.headers["host"] for request in upstream["sent"] if request.headers["host"] != SEARCH_HOST]
@pytest.mark.asyncio
async def test_web_search_reads_top_allowed_pages_and_keeps_only_relevant_passages(monkeypatch, public_dns, upstream):
    monkeypatch.setattr(settings, "WEB_FETCH_ALLOWED_DOMAINS", "example.com")
    urls = [
        "https://other.net/a",
        "https://news.example.com/overtime",
        "https://docs.example.com/about",
        "https://files.example.com/rules.pdf",
        "https://more.example.com/x",
    ]
    payload = {"results": [search_result(url) for url in urls] + [search_result("javascript:alert(1)")], "unresponsive_engines": []}
    upstream["handler"] = route(payload)
    result = await ResearchToolRegistry().web_search("休息日 加班費 計算", 10)
    search_request = upstream["sent"][0]
    assert dict(search_request.url.params) == {"q": "休息日 加班費 計算", "format": "json"}
    assert [item["url"] for item in result["results"]] == urls
    assert all(item["snippet"] == "摘要" for item in result["results"])
    assert sorted(page_hosts(upstream)) == ["docs.example.com", "files.example.com", "news.example.com"]
    passages = {item["url"]: item.get("passages") for item in result["results"]}
    assert len(passages["https://news.example.com/overtime"]) == 1
    assert "休息日加班費的計算方式" in passages["https://news.example.com/overtime"][0]
    assert [url for url, found in passages.items() if found] == ["https://news.example.com/overtime"]
@pytest.mark.asyncio
async def test_a_result_page_without_text_does_not_fail_the_search(public_dns, upstream):
    pages = {**PAGES, "spa.example.com/": ('<html><body><div id="root"></div><script>app()</script></body></html>', "text/html")}
    urls = ["https://spa.example.com/", "https://news.example.com/overtime"]
    upstream["handler"] = route({"results": [search_result(url) for url in urls], "unresponsive_engines": []}, pages)
    registry = ResearchToolRegistry()
    result = await registry.web_search("休息日 加班費", 5)
    assert [item["url"] for item in result["results"]] == urls
    assert "passages" not in result["results"][0]
    assert "休息日加班費的計算方式" in result["results"][1]["passages"][0]
    fetched = await registry.web_fetch("https://spa.example.com/", "加班費")
    assert "error" not in fetched and fetched["content"] == ""
@pytest.mark.asyncio
async def test_web_search_does_not_wait_for_slow_pages(monkeypatch, public_dns, upstream):
    monkeypatch.setattr(tools_module, "WEB_SEARCH_READ_DEADLINE_SECONDS", 0.2)
    payload = {"results": [search_result("https://news.example.com/overtime")], "unresponsive_engines": []}
    fast = route(payload)
    async def slow_pages(request):
        if request.headers["host"] != SEARCH_HOST:
            await asyncio.sleep(60)
        return fast(request)
    upstream["handler"] = slow_pages
    started = time.monotonic()
    result = await ResearchToolRegistry().web_search("加班費", 5)
    assert time.monotonic() - started < 30.0
    assert result["count"] == 1 and "passages" not in result["results"][0]
@pytest.mark.asyncio
async def test_web_search_reports_no_results_and_logs_blocked_engines(upstream, caplog):
    upstream["handler"] = route({"results": [], "unresponsive_engines": [["duckduckgo", "CAPTCHA"]]})
    with caplog.at_level(logging.WARNING, logger="app.rag.tools"):
        result = await ResearchToolRegistry().web_search("颱風假", 5)
    assert result["results"] == [] and "沒有回傳結果" in result["error"]
    assert "duckduckgo（CAPTCHA）" in caplog.text
@pytest.mark.asyncio
async def test_blocked_engines_are_not_a_warning_when_others_still_answer(public_dns, upstream, caplog):
    payload = {"results": [search_result("https://news.example.com/overtime")], "unresponsive_engines": [["duckduckgo", "CAPTCHA"]]}
    upstream["handler"] = route(payload)
    with caplog.at_level(logging.INFO, logger="app.rag.tools"):
        result = await ResearchToolRegistry().web_search("加班費", 5)
    assert result["count"] == 1
    blocked = [record for record in caplog.records if "duckduckgo（CAPTCHA）" in record.getMessage()]
    assert [record.levelno for record in blocked] == [logging.INFO]
@pytest.mark.asyncio
async def test_web_search_reports_an_unreachable_search_service(upstream):
    def refuse(request):
        raise httpx.ConnectError("connection refused", request=request)
    upstream["handler"] = refuse
    result = await ResearchToolRegistry().web_search("颱風假", 5)
    assert result["results"] == [] and "錯誤代碼" in result["error"]
@pytest.mark.asyncio
async def test_web_fetch_returns_matching_passages_for_a_query_and_the_beginning_without_one(public_dns, upstream):
    upstream["handler"] = route({"results": [], "unresponsive_engines": []})
    registry = ResearchToolRegistry()
    focused = await registry.web_fetch("https://news.example.com/overtime", "休息日加班費怎麼算")
    whole = await registry.web_fetch("https://news.example.com/overtime")
    assert "休息日加班費的計算方式" in focused["content"]
    assert not focused["content"].startswith("本局提供")
    assert whole["title"] == "加班費規定"
    assert whole["content"].startswith("本局提供各項勞動法令的說明與申辦服務。")
@pytest.mark.asyncio
async def test_web_fetch_reads_text_content_but_rejects_binary_content(public_dns, upstream):
    pages = {
        **PAGES,
        "api.example.com/data.json": ('{"rule": "休息日加班費"}', "application/json"),
        "feeds.example.com/rss": ("<rss><item><title>加班費新制</title></item></rss>", "application/rss+xml"),
        "plain.example.com/notes": ("加班費筆記", ""),
    }
    upstream["handler"] = route({"results": [], "unresponsive_engines": []}, pages)
    registry = ResearchToolRegistry()
    pdf = await registry.web_fetch("https://files.example.com/rules.pdf")
    assert pdf["content"] == "" and "不是網頁" in pdf["error"]
    for url, expected in [
        ("https://api.example.com/data.json", "休息日加班費"),
        ("https://feeds.example.com/rss", "加班費新制"),
        ("https://plain.example.com/notes", "加班費筆記"),
    ]:
        assert expected in (await registry.web_fetch(url))["content"]
def test_search_passages_are_cited_and_unlock_the_links_they_contain():
    session = ResearchSession([])
    output = {"results": [{
        "title": "加班費規定",
        "url": "https://news.example.com/overtime",
        "snippet": "搜尋摘要",
        "passages": ["細節請見 https://law.example.com/article/24 的條文"],
    }]}
    session.record_tool_output("web_search", output)
    assert output["results"][0]["citation"] == 1
    assert session.renumber_citations("答案 [1]")[1][0]["snippet"].startswith("細節請見")
    assert session.refuse_tool_call("web_fetch", {"url": "https://law.example.com/article/24"}) is None
    assert session.refuse_tool_call("web_fetch", {"url": "https://law.example.com/article/25"}) is not None
def test_passages_pack_short_blocks_split_long_ones_and_stop_at_the_page_cap(monkeypatch):
    assert [len(passage) for passage in split_passages(["甲" * 1200, "乙" * 10])] == [500, 500, 211]
    monkeypatch.setattr(web_pages, "MAX_WEB_PAGE_PASSAGE_CHARS", 600)
    assert [len(passage) for passage in split_passages(["甲" * 1200, "乙" * 10])] == [500, 500]
def test_passage_ranking_ignores_single_character_overlap():
    assert rank_passages("加班費", ["加油站營業時間", "加班費計算方式"], 2) == [1]
def test_page_text_prefers_main_and_skips_navigation_inside_it():
    page = """
    <html><head><title>發行說明 &amp; 更新</title></head><body>
      <header><nav><a>首頁</a><a>文件</a></nav></header>
      <div class="sidebar"><nav><ul><li>目錄一</li><li>目錄二</li></ul></nav></div>
      <main id="content">
        <header><h1>2026.1 發行說明</h1></header>
        <nav class="toc"><nav><a>本頁目錄</a></nav><a>章節</a></nav>
        <p>新增 GPU 支援。</p>
        <aside>相關連結</aside>
        <div role="navigation">上一頁 下一頁</div>
        <p>修正記憶體問題。</p>
      </main>
      <footer>版權所有</footer>
    </body></html>
    """
    title, text, blocks = extract_readable_text(page)
    assert title == "發行說明 & 更新"
    assert text == "2026.1 發行說明 新增 GPU 支援。 修正記憶體問題。"
    assert blocks == ["2026.1 發行說明", "新增 GPU 支援。", "修正記憶體問題。"]
def test_page_text_uses_role_main_or_articles_when_there_is_no_main_element():
    role_main = '<div class="related" role="navigation">上一頁</div><div class="body" role="main"><div><p>正文</p></div></div><div>頁尾</div>'
    articles = "<div>選單</div><article><p>第一篇</p></article><div>廣告</div><article><p>第二篇</p></article><div>頁尾</div>"
    assert extract_readable_text(role_main)[1] == "正文"
    assert extract_readable_text(articles)[1] == "第一篇 廣告 第二篇"
def test_page_text_without_main_skips_page_chrome():
    page = '<header>網站名稱</header><nav>選單</nav><div role="banner">橫幅</div><p>內文</p><aside>側欄</aside><footer>頁尾</footer>'
    assert extract_readable_text(page)[1] == "內文"
def test_page_text_keeps_content_of_unclosed_chrome_elements():
    assert extract_readable_text("<nav><p>選單</p><p>內文</p>")[1] == "選單 內文"
def test_page_text_reads_the_whole_page_when_main_misses_the_longest_block():
    body = "神通資訊科技股份有限公司成立於2010年10月，傳承神通電腦的系統整合經驗。"
    two_mains = (
        "<header>網站名稱</header><main><div>首頁 ＞ 關於神通</div></main>"
        f"<section><p>{body}</p></section><main><p>經營團隊</p></main><footer>版權所有</footer>"
    )
    contact_main = f"<nav>選單</nav><div class='slider'><p>{body}</p></div><main><p>地址 電話</p></main>"
    assert extract_readable_text(two_mains)[1] == f"首頁 ＞ 關於神通 {body} 經營團隊"
    assert extract_readable_text(contact_main)[1] == f"{body} 地址 電話"
def test_page_text_keeps_main_when_only_the_title_is_longer():
    page = (
        "<html><head><title>神通資訊科技股份有限公司 - 關於神通 - 經營團隊與企業精神</title></head><body>"
        "<main><ul><li>第一項說明</li><li>第二項說明</li></ul></main><div>頁尾</div></body></html>"
    )
    assert extract_readable_text(page)[1] == "第一項說明 第二項說明"
def test_page_text_keeps_main_that_holds_most_of_the_text_even_without_the_longest_block():
    items = "".join(f"<li>第 {number} 節：事件迴圈與工作排程</li>" for number in range(1, 9))
    page = f"<main><ul>{items}</ul></main><div class='footer'>本頁內容以創用 CC 姓名標示 4.0 授權條款釋出，範例程式碼另以零條款 BSD 授權釋出，可自由使用。</div>"
    text = extract_readable_text(page)[1]
    assert text.startswith("第 1 節") and "授權" not in text
def test_page_text_skips_html_comments():
    page = "<head><!-- <link href='a.css'> --><!--[if IE]><p>舊版</p><![endif]--></head><p>內<!-- 註 -->文</p>"
    assert extract_readable_text(page)[1] == "內文"
    assert extract_text_and_title("<p>內文</p><!-- 沒有結尾 <p>不顯示</p>")[1] == "內文"
def test_page_text_extraction_is_linear():
    assert_fast(extract_readable_text, "<nav>" * 100_000)
    assert_fast(extract_readable_text, "<nav>" * 100_000 + "</nav>")
    assert_fast(extract_readable_text, '<div role="navigation">' * 50_000)
    assert_fast(extract_readable_text, "<main>" * 100_000 + "</main>" * 3)
    assert_fast(extract_readable_text, "<article>" * 100_000 + "</article>")
    assert_fast(extract_readable_text, "<!--" * 100_000)
    assert_fast(extract_readable_text, "<!-- x -->" * 100_000)
@pytest.mark.asyncio
async def test_web_fetch_says_why_a_page_could_not_be_read(public_dns, upstream):
    responses = {
        "files.example.com/report.pdf": (200, "application/pdf"),
        "files.example.com/data.zip": (200, "application/zip"),
        "blocked.example.com/company": (403, "text/html"),
    }
    def handler(request):
        status, content_type = responses[request.headers["host"] + request.url.path]
        return httpx.Response(status, content=b"x", headers={"Content-Type": content_type}, request=request)
    upstream["handler"] = handler
    registry = ResearchToolRegistry()
    pdf = await registry.web_fetch("https://files.example.com/report.pdf")
    binary = await registry.web_fetch("https://files.example.com/data.zip")
    forbidden = await registry.web_fetch("https://blocked.example.com/company")
    assert "PDF" in pdf["error"] and "不是網頁" in pdf["error"]
    assert "二進位檔案" in binary["error"] and "PDF" not in binary["error"]
    assert "HTTP 403" in forbidden["error"]
    assert all("安全防護" not in result["error"] and result["content"] == "" for result in (pdf, binary, forbidden))
def test_page_text_extraction_gives_up_on_pages_with_many_unclosed_elements(monkeypatch):
    searches = []
    original = html_text._element_end
    monkeypatch.setattr(html_text, "_element_end", lambda *args: searches.append(args[1]) or original(*args))
    page = "".join(f'<x{number} role="banner">第{number}段 ' for number in range(200))
    assert extract_readable_text(page)[1].endswith("第199段")
    assert len(searches) <= MAX_UNBALANCED_PAGE_ELEMENTS
def test_page_text_extraction_is_linear_for_many_different_elements():
    def seconds(count):
        page = "".join(f'<x{number} role="banner">a</x{number}>' for number in range(count))
        timings = []
        for _ in range(3):
            started = time.perf_counter()
            extract_readable_text(page)
            timings.append(time.perf_counter() - started)
        return min(timings)
    assert seconds(4_000) < 24 * seconds(500)
def test_element_ends_are_found_where_they_were_before():
    def previous_element_end(lowered, name, position):
        depth = 1
        next_open = html_text._find_tag(lowered, f"<{name}", position)
        while True:
            close = html_text._find_tag(lowered, f"</{name}", position)
            if close < 0:
                return -1
            while 0 <= next_open < close:
                depth += 1
                next_open = html_text._find_tag(lowered, f"<{name}", next_open + len(name) + 1)
            depth -= 1
            position = close + len(name) + 2
            if depth == 0:
                end = lowered.find(">", position)
                return -1 if end < 0 else end + 1
    choose = random.Random(0)
    parts = ["<nav>", "<nav class='a'>", "</nav>", "</nav >", "<nav", "</nav", "<navx>", "</nav-x>", "<p>", "內文", ">", " "]
    for _ in range(500):
        page = "".join(choose.choices(parts, k=12))
        assert html_text._element_end(page, "nav", 0) == previous_element_end(page, "nav", 0), page