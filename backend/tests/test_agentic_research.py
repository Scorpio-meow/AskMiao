import pytest
from app.core.config import settings
from app.core.llm_client import LlmEndpoint
from app.rag.retrievers.hybrid import RetrievedChunk
from app.rag.types import Document
from app.rag.tools import ResearchToolRegistry
from app.rag.agent import ModelCallFailed, ResearchAgent
class MockRetriever:
    def smart_search(self, query: str, target_document=None):
        doc1 = Document(
            page_content="員工特休假每年依年資計算，滿半年享3天，滿一年享7天特休。",
            metadata={"source": "勞工休假辦法.pdf", "chunk_index": 1, "chunk_id": 11}
        )
        doc2 = Document(
            page_content="加班應事先於系統填寫加班申請單，經主管核准後生效。",
            metadata={"source": "加班管理辦法.pdf", "chunk_index": 0, "chunk_id": 12}
        )
        return [
            RetrievedChunk(document=doc1, score=0.95, relevance=0.95, pinned=False),
            RetrievedChunk(document=doc2, score=0.82, relevance=0.82, pinned=False),
        ]
    def adjacent_texts(self, documents):
        return [("", "") for _ in documents]
@pytest.mark.asyncio
async def test_research_tool_registry(monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_WEB_SEARCH", True)
    retriever = MockRetriever()
    registry = ResearchToolRegistry(retriever=retriever)
    
    tools_def = registry.get_tool_definitions()
    assert len(tools_def) == 4
    tool_names = [t["function"]["name"] for t in tools_def]
    assert "search_knowledge_base" in tool_names
    assert "filter_and_count_records" in tool_names
    assert "web_search" in tool_names
    assert "web_fetch" in tool_names
    res = await registry.execute_tool("search_knowledge_base", {"query": "特休規定", "top_k": 2})
    assert res["total_found"] == 2
    assert len(res["documents"]) == 2
    assert res["documents"][0]["source"] == "勞工休假辦法.pdf"
    assert res["documents"][0]["score"] == 0.95
async def final_result(events):
    return [event async for event in events if event["event"] == "done"][-1]["data"]
@pytest.mark.asyncio
async def test_research_agent_run_with_an_unreachable_model_reports_the_failure():
    retriever = MockRetriever()
    registry = ResearchToolRegistry(retriever=retriever)
    agent = ResearchAgent(tool_registry=registry)
    with pytest.raises(ModelCallFailed) as raised:
        await final_result(agent.stream_research(
            query="請幫我查詢特休規定",
            endpoint=LlmEndpoint("openai", "http://127.0.0.1:9", None, None, False),
            model_name="gpt-5.6-luna",
            allow_web=True
        ))
    assert raised.value.error_id in str(raised.value)
def test_page_title_is_the_first_title():
    from app.core.html_text import extract_text_and_title
    title, text, _ = extract_text_and_title(
        "<html><head><title>年度報告</title></head><body><svg><title>Close</title></svg><p>內文</p></body></html>"
    )
    assert title == "年度報告"
    assert "Close" in text and "內文" in text