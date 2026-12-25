import asyncio
import hashlib
import threading
import unicodedata
from types import SimpleNamespace
import httpx
import pytest
import torch
from app import prompts
from app.core import ssrf_protection
from app.core.config import settings
from app.core.domain_profile import domain_profile
from app.core.limits import MAX_FILTER_KEYWORDS, MAX_SEARCH_QUERY_CHARS, MAX_WEB_TITLE_CHARS
from app.rag import research_session as research_session_module
from app.rag import tools as tools_module
from app.rag.indices import bm25_store as bm25_store_module
from app.rag.research_session import ResearchSession
from app.rag.retrievers import hybrid as hybrid_module
from app.rag.tokenizers import configure_tokenizer
from app.rag.tools import ResearchToolRegistry
from app.rag.types import Document
from test_rag_index_consistency import add_db_document, index_dir, make_rag, rag, session_factory
from test_web_tools import SEARCH_HOST, search_result
def record(chunk_id, content, source="posts.json"):
    return Document(page_content=content, metadata={
        "chunk_id": chunk_id, "document_id": 1, "chunk_index": chunk_id, "record_index": chunk_id, "preserve_whole": True, "source": source,
    })
class RecordingRetriever:
    def __init__(self, documents=()):
        self.calls = []
        self.vector_store = SimpleNamespace(documents=list(documents))
    def smart_search(self, query, target_document=None):
        self.calls.append((query, target_document))
        return []
@pytest.fixture
def web_enabled(monkeypatch):
    configure_tokenizer(None, [])
    monkeypatch.setattr(settings, "ENABLE_WEB_SEARCH", True)
    monkeypatch.setattr(settings, "WEB_SEARCH_ENDPOINT", f"http://{SEARCH_HOST}/search")
    monkeypatch.setattr(settings, "WEB_FETCH_ALLOWED_DOMAINS", "*")
@pytest.mark.asyncio
async def test_only_overlong_search_queries_are_shortened():
    longest = "特休" * (MAX_SEARCH_QUERY_CHARS // 2)
    retriever = RecordingRetriever()
    registry = ResearchToolRegistry(retriever=retriever)
    for query in ("  特休 ", longest, longest + "年資", " " * MAX_SEARCH_QUERY_CHARS + "特休"):
        await registry.execute_tool("search_knowledge_base", {"query": query, "target_document": "手冊.txt"})
    assert retriever.calls == [(query, "手冊.txt") for query in ("  特休 ", longest, longest, "特休")]
@pytest.mark.asyncio
@pytest.mark.parametrize("name, arguments", [
    ("search_knowledge_base", {"query": "特休", "target_document": "檔" * 256}),
    ("search_knowledge_base", {"query": "特休", "target_document": ["手冊.txt"]}),
    ("filter_and_count_records", {"target_document": "檔" * 256}),
    ("filter_and_count_records", {"author": "a" * 256}),
    ("filter_and_count_records", {"keyword": "字" * 1_001}),
    ("filter_and_count_records", {"keyword": ["週末"]}),
    ("web_fetch", {"url": "https://news.example.com/" + "a" * 8_192}),
])
async def test_overlong_or_non_text_tool_arguments_are_refused_with_the_reason(name, arguments, web_enabled):
    retriever = RecordingRetriever([record(1, "週末")])
    result = await ResearchToolRegistry(retriever=retriever).execute_tool(name, arguments)
    field = [key for key in arguments if key != "query"][0]
    assert result["error"].startswith(field) and ("不可超過" in result["error"] or "必須是文字" in result["error"])
    assert retriever.calls == []
@pytest.mark.asyncio
async def test_arguments_a_tool_does_not_use_are_ignored(web_enabled, public_dns, upstream):
    def handler(request):
        if request.headers["host"] == SEARCH_HOST:
            return httpx.Response(200, json={"results": [search_result("https://news.example.com/a")], "unresponsive_engines": []}, request=request)
        return httpx.Response(200, content=b"<p>x</p>", headers={"Content-Type": "text/html"}, request=request)
    upstream["handler"] = handler
    retriever = RecordingRetriever([record(1, "週末")])
    registry = ResearchToolRegistry(retriever=retriever)
    unused = {"keyword": ["勞基法", "特休"], "author": ["人資"]}
    await registry.execute_tool("search_knowledge_base", {"query": "特休", "url": "a" * 8_193, **unused})
    assert retriever.calls == [("特休", None)]
    assert (await registry.execute_tool("web_search", {"query": "特休", "target_document": "檔" * 256, **unused}))["count"] == 1
    assert "error" not in await registry.execute_tool("web_fetch", {"url": "https://news.example.com/a", **unused})
    assert (await registry.execute_tool("filter_and_count_records", {"keyword": "週末", "url": ["a"]}))["total_count"] == 1
@pytest.mark.asyncio
async def test_record_filter_accepts_a_limited_number_of_keywords():
    registry = ResearchToolRegistry(retriever=RecordingRetriever([record(1, "內容: 週末活動")]))
    allowed = "、".join([f"詞{number}" for number in range(MAX_FILTER_KEYWORDS - 1)] + ["週末"])
    assert (await registry.execute_tool("filter_and_count_records", {"keyword": allowed}))["total_count"] == 1
    refused = await registry.execute_tool("filter_and_count_records", {"keyword": allowed + "、活動"})
    assert str(MAX_FILTER_KEYWORDS) in refused["error"] and refused["records"] == []
@pytest.mark.asyncio
async def test_web_tools_shorten_overlong_queries_and_require_text(web_enabled, public_dns, upstream, monkeypatch):
    def handler(request):
        if request.headers["host"] == SEARCH_HOST:
            return httpx.Response(200, json={"results": [search_result("https://news.example.com/a")], "unresponsive_engines": []}, request=request)
        return httpx.Response(200, content="<p>加班費</p>".encode(), headers={"Content-Type": "text/html; charset=utf-8"}, request=request)
    upstream["handler"] = handler
    ranked = []
    def recording_passages(query, passages, budget_chars):
        ranked.append(query)
        return []
    monkeypatch.setattr(tools_module, "relevant_passages", recording_passages)
    registry = ResearchToolRegistry()
    long_query = "加班費" * MAX_SEARCH_QUERY_CHARS
    await registry.execute_tool("web_search", {"query": long_query})
    await registry.execute_tool("web_fetch", {"url": "https://news.example.com/a", "query": long_query})
    await registry.execute_tool("web_fetch", {"url": "https://news.example.com/a", "query": " 加班費 "})
    shortened = long_query[:MAX_SEARCH_QUERY_CHARS]
    assert upstream["sent"][0].url.params["q"] == shortened
    assert ranked == [shortened, shortened, "加班費"]
    sent = len(upstream["sent"])
    assert await registry.execute_tool("web_search", {"query": ["加班費"]}) == {"error": prompts.SEARCH_QUERY_REQUIRED}
    assert len(upstream["sent"]) == sent
@pytest.mark.asyncio
async def test_repeating_an_overlong_web_search_reuses_the_first_result(web_enabled, public_dns, upstream, monkeypatch):
    def handler(request):
        if request.headers["host"] == SEARCH_HOST:
            return httpx.Response(200, json={"results": [search_result("https://news.example.com/a")], "unresponsive_engines": []}, request=request)
        return httpx.Response(200, content=b"<p>x</p>", headers={"Content-Type": "text/html"}, request=request)
    upstream["handler"] = handler
    normalized = []
    def recording_normalize(form, text):
        normalized.append(len(text))
        return unicodedata.normalize(form, text)
    monkeypatch.setattr(research_session_module, "unicodedata", SimpleNamespace(normalize=recording_normalize))
    registry = ResearchToolRegistry()
    session = ResearchSession([])
    for query in (" " * MAX_SEARCH_QUERY_CHARS + "ＭＥＳ 加班費 " * MAX_SEARCH_QUERY_CHARS, "a" * (MAX_SEARCH_QUERY_CHARS - 1) + " b", " ＭＥＳ  加班費 "):
        arguments = {"query": query}
        normalized.clear()
        assert session.cached_web_search("web_search", arguments) is None
        assert max(normalized) <= MAX_SEARCH_QUERY_CHARS
        output = await registry.execute_tool("web_search", arguments)
        session.record_tool_output("web_search", output)
        assert session.cached_web_search("web_search", arguments)["results"] == output["results"]
    assert session.cached_web_search("web_search", {"query": "mes 加班費"}) is not None
@pytest.mark.asyncio
async def test_page_titles_are_cut_to_a_fixed_length(web_enabled, public_dns, upstream):
    title = "長標題" * MAX_WEB_TITLE_CHARS
    def handler(request):
        if request.headers["host"] == SEARCH_HOST:
            result = {**search_result("https://news.example.com/a"), "title": title}
            return httpx.Response(200, json={"results": [result], "unresponsive_engines": []}, request=request)
        body = f"<html><head><title>{title}</title></head><body><p>內文</p></body></html>"
        return httpx.Response(200, content=body.encode(), headers={"Content-Type": "text/html; charset=utf-8"}, request=request)
    upstream["handler"] = handler
    registry = ResearchToolRegistry()
    fetched = await registry.web_fetch("https://news.example.com/a")
    found = await registry.web_search("加班費", 5)
    assert fetched["title"] == found["results"][0]["title"] == title[:MAX_WEB_TITLE_CHARS]
class SlowBody(httpx.AsyncByteStream):
    pieces = 100
    def __init__(self):
        self.sent = 0
    async def __aiter__(self):
        for _ in range(self.pieces):
            await asyncio.sleep(0.05)
            self.sent += 1
            yield b"<p>x</p>"
@pytest.mark.asyncio
async def test_web_fetch_gives_up_on_a_page_that_keeps_sending_slowly(web_enabled, public_dns, upstream, monkeypatch):
    monkeypatch.setattr(ssrf_protection, "MAX_OUTBOUND_FETCH_SECONDS", 0.3)
    body = SlowBody()
    upstream["handler"] = lambda request: httpx.Response(200, stream=body, headers={"Content-Type": "text/html"}, request=request)
    result = await ResearchToolRegistry().web_fetch("https://news.example.com/a")
    assert "網站回應太慢，超過時間上限" in result["error"] and result["content"] == ""
    assert body.sent < SlowBody.pieces
@pytest.mark.asyncio
async def test_web_fetch_reports_a_page_that_stops_answering_as_slow(web_enabled, public_dns, upstream):
    def handler(request):
        raise httpx.ReadTimeout("no data", request=request)
    upstream["handler"] = handler
    result = await ResearchToolRegistry().web_fetch("https://news.example.com/a")
    assert "網站回應太慢，超過時間上限" in result["error"] and result["content"] == ""
class CountedText(str):
    lowered = 0
    def strip(self, *args):
        return CountedText(super().strip(*args))
    def lstrip(self, *args):
        return CountedText(super().lstrip(*args))
    def lower(self):
        CountedText.lowered += 1
        return super().lower()
@pytest.mark.asyncio
async def test_filters_are_prepared_once_instead_of_once_per_chunk(rag, session_factory, monkeypatch):
    add_db_document(session_factory, 1, "posts.json", "x")
    rag.add_documents([
        Document(page_content=f"作者: @User_{number}", metadata={"source": "posts.json", "document_id": 1, "preserve_whole": True, "record_index": number})
        for number in range(1, 21)
    ])
    monkeypatch.setattr(CountedText, "lowered", 0)
    assert rag.smart_search("作者", CountedText(" POSTS.json "))
    assert CountedText.lowered == 1
    counted = await ResearchToolRegistry(retriever=rag.retriever).filter_and_count_records(
        author=CountedText("@USER_2"), target_document=CountedText("Posts")
    )
    assert counted["total_count"] == 2
    assert CountedText.lowered == 3
def test_query_is_split_into_words_and_date_forms_outside_the_index_lock(rag, session_factory, monkeypatch):
    add_db_document(session_factory, 1, "notice.txt", "x")
    rag.add_documents([Document(page_content="公告日期：2026/03/05 冷氣維修", metadata={"source": "notice.txt", "document_id": 1})])
    lock_free = []
    def recording(function):
        def call(*args):
            def try_lock():
                acquired = rag.vector_store.lock.acquire(timeout=1)
                lock_free.append(acquired)
                if acquired:
                    rag.vector_store.lock.release()
            worker = threading.Thread(target=try_lock)
            worker.start()
            worker.join()
            return function(*args)
        return call
    monkeypatch.setattr(bm25_store_module, "query_terms", recording(bm25_store_module.query_terms))
    monkeypatch.setattr(hybrid_module, "date_pattern", recording(hybrid_module.date_pattern))
    assert [r.document.metadata["source"] for r in rag.smart_search("2026-03-05 冷氣")] == ["notice.txt"]
    assert lock_free == [True, True]
class TextHashEncoder:
    activation_fn = torch.nn.Sigmoid()
    def __init__(self, model_name, device=None):
        pass
    def predict(self, pairs):
        return [int(hashlib.md5(f"{query}|{text}".encode()).hexdigest()[:4], 16) / 0xFFFF for query, text in pairs]
HANDBOOK = "特休依年資計算，滿一年給七日。加班需主管核准，加班費依勞動基準法計算。公告日期：2026/03/05"
POSTS = [
    "發布時間: 2026-03-05\n作者: @Miao_A\n連結: https://www.threads.net/@Miao_A/post/AbC1\n內容: 週末活動心得",
    "發布時間: 115/3/5\n作者: @Miao_B\n連結: https://www.threads.net/@Miao_B/post/AbC2\n內容: 特休怎麼請",
    "發布時間: 2026-03-15\n作者: @Miao_A\n連結: https://www.threads.net/@Miao_A/post/XyZ3\n內容: 加班費計算方式",
    "發布時間: 民國115年3月5日\n作者: @Miao_C\n連結: https://www.threads.net/@Miao_C/post/XyZ4\n內容: 停車場公告",
]
RANKINGS = [
    ["特休怎麼計算", None, [[4, 0.954421, False], [5, 0.803855, False], [1, 0.599935, False], [2, 0.572993, False], [3, 0.156628, False]]],
    ["加班費", "posts", [[4, 0.605175, False], [3, 0.333268, False], [2, 0.289808, False], [5, 0.281627, False]]],
    ["加班費", " HANDBOOK.txt ", [[1, 0.475824, False]]],
    ["2026-03-05 有哪些貼文", None, [[2, 0.937231, False], [5, 0.730798, False], [3, 0.566492, False], [1, 0.517205, False], [4, 0.31061, False]]],
    ["民國115年3月5日 公告", "POSTS.JSON", [[3, 0.924831, False], [2, 0.885545, False], [4, 0.196018, False], [5, 0.147464, False]]],
    ["@miao_a 發了什麼", None, [[5, 0.963944, False], [2, 0.600071, False], [3, 0.492166, False], [4, 0.447996, False], [1, 0.230777, False]]],
    ["https://www.threads.net/@Miao_B/post/AbC2/ 說什麼", None, [[3, 0.80856, True], [5, 0.644755, False], [4, 0.373339, False], [1, 0.220877, False], [2, 0.196239, False]]],
    ["/post/XyZ3", None, [[4, 0.98962, True], [1, 0.767001, False], [2, 0.734026, False], [5, 0.731788, False], [3, 0.488794, False]]],
    ["2026/3/15、2026年3月5日 停車場", None, [[5, 0.769968, False], [4, 0.474066, False], [2, 0.334377, False], [1, 0.25823, False], [3, 0.219371, False]]],
    ["停車場", "沒有這份.txt", []],
]
def test_ordinary_queries_keep_their_hits_order_and_scores(index_dir, make_rag, session_factory, monkeypatch):
    monkeypatch.setattr(hybrid_module, "CrossEncoder", TextHashEncoder)
    monkeypatch.setattr(domain_profile, "domain_words", [])
    monkeypatch.setattr(settings, "TOP_K", 30)
    monkeypatch.setattr(settings, "RERANK_WEIGHT", 0.85)
    rag = make_rag()
    add_db_document(session_factory, 1, "Handbook.txt", "x")
    add_db_document(session_factory, 2, "posts.json", "x")
    rag.add_documents([Document(page_content=HANDBOOK, metadata={"source": "Handbook.txt", "document_id": 1})])
    rag.add_documents([
        Document(page_content=text, metadata={"source": "posts.json", "document_id": 2, "preserve_whole": True, "record_index": number})
        for number, text in enumerate(POSTS, start=1)
    ])
    ranked = [
        [query, target, [[r.document.metadata["chunk_id"], round(r.score, 6), r.pinned] for r in rag.retriever.rank(query, target)]]
        for query, target, _ in RANKINGS
    ]
    assert ranked == RANKINGS