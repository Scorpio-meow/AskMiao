from dataclasses import replace
import datetime
import io
from types import SimpleNamespace
import openpyxl
import pytest
from docx import Document as DocxDocument
from PIL import Image
import pymupdf
from app import prompts
from app.api.documents import process_document_for_rag
from app.core.domain_profile import domain_profile
from app.rag.dates import date_pattern, forms_for
from app.rag.indices.bm25_store import BM25StoreManager
from app.rag.pipeline import RAGPipeline
from app.rag.tokenizers import configure_tokenizer
from app.rag.tools import ResearchToolRegistry
from app.rag.types import Document, search_text
from app.services.document_processor import DocumentProcessor
from app.services.pdf_service import PDFService, pdf_pages
from app.services.structured_data.models import plain_result
from app.core.limits import ADMIN_UPLOAD_EXTRACTION_LIMITS
def record(chunk_id, content, document_id=5, source="費用明細.csv"):
    return SimpleNamespace(page_content=content, metadata={
        "chunk_id": chunk_id, "document_id": document_id, "chunk_index": chunk_id, "record_index": chunk_id,
        "preserve_whole": True, "source": source,
    })
def passage(chunk_id, content, document_id=9, source="大眾捷運法.txt"):
    return SimpleNamespace(page_content=content, metadata={
        "chunk_id": chunk_id, "document_id": document_id, "chunk_index": chunk_id, "source": source,
    })
def registry(documents):
    return ResearchToolRegistry(retriever=SimpleNamespace(vector_store=SimpleNamespace(documents=documents)))
def test_unpadded_and_roc_date_forms_do_not_match_neighbouring_dates():
    january = date_pattern(forms_for([(2025, 1, None)]))
    assert january.search("日期: 2025/1/05") and january.search("日期: 114/01/05")
    assert not january.search("日期: 2025/10/03") and not january.search("日期: 2025-10-03")
    first = date_pattern(forms_for([(2025, 10, 1)]))
    assert first.search("2025/10/1 公告") and not first.search("2025/10/15 公告") and not first.search("2114/10/1")
@pytest.mark.anyio
async def test_slash_dates_are_counted_by_month_and_day():
    rows = [record(1, "日期: 2025/10/03\n類別: 差旅"), record(2, "日期: 2025/10/15\n類別: 文具"),
            record(3, "日期: 114/10/28\n類別: 差旅"), record(4, "日期: 2025/11/02\n類別: 文具")]
    tools = registry(rows)
    assert (await tools.filter_and_count_records(date_range="2025-10"))["total_count"] == 3
    assert (await tools.filter_and_count_records(date_range="2025-10-15"))["total_count"] == 1
    assert (await tools.filter_and_count_records(date_range="2025-01"))["total_count"] == 0
@pytest.mark.anyio
async def test_xlsx_date_cells_and_slash_text_dates_are_counted(tmp_path):
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.append(["報修日期", "設備"])
    sheet.append([datetime.datetime(2026, 3, 5), "印表機"])
    sheet.append(["2026/3/18", "投影機"])
    sheet.append([datetime.datetime(2026, 4, 1), "冷氣"])
    path = tmp_path / "報修.xlsx"
    workbook.save(path)
    extraction = DocumentProcessor.extract_document(str(path), "", ADMIN_UPLOAD_EXTRACTION_LIMITS, None)
    docs, _, _ = process_document_for_rag(extraction, {"source": "報修.xlsx", "document_id": 4}, SimpleNamespace(chunk_size=300))
    for chunk_id, doc in enumerate(docs, start=1):
        doc.metadata["chunk_id"] = chunk_id
    tools = registry(docs)
    assert (await tools.filter_and_count_records(date_range="2026-03"))["total_count"] == 2
    assert (await tools.filter_and_count_records(date_range="2026-04-01"))["total_count"] == 1
@pytest.mark.anyio
async def test_record_counting_skips_ordinary_document_passages():
    law = [passage(10, "第 49 條\n處新臺幣一千五百元以上七千五百元以下罰鍰"), passage(11, "以下罰鍰。\n第 50 條")]
    only_law = await registry(law).filter_and_count_records(keyword="罰鍰", target_document="大眾捷運法.txt")
    assert only_law["total_count"] == 0 and only_law["error"] == prompts.FILTER_NOT_RECORDS.format(document="大眾捷運法.txt")
    assert (await registry(law).filter_and_count_records(keyword="罰鍰"))["error"] == prompts.FILTER_NO_RECORDS
    mixed = await registry(law + [record(1, "類別: 罰鍰繳納")]).filter_and_count_records(keyword="罰鍰")
    assert mixed["total_count"] == 1 and mixed["records"][0]["chunk_id"] == 1
def stamped_scan(tmp_path, pages):
    blank = io.BytesIO()
    Image.new("RGB", (620, 877), "white").save(blank, "PNG")
    pdf = pymupdf.open()
    for number in range(1, pages + 1):
        page = pdf.new_page(width=595, height=842)
        page.insert_image(page.rect, stream=blank.getvalue())
        page.insert_text((40, 30), f"受控文件 文件編號 QP-01 第 {number} 頁／共 {pages} 頁", fontname="china-t", fontsize=9)
    path = tmp_path / "stamped.pdf"
    pdf.save(str(path))
    return str(path)
def test_stamped_scan_pages_are_sent_to_ocr(tmp_path):
    bodies = ["出差住宿每晚上限 2,400 元", "國內出差每日膳雜費 600 元", "國外出差依外交部標準"]
    calls = []
    def ocr(image):
        calls.append(image)
        return f"受控文件 文件編號 QP-01 第 {len(calls)} 頁\n{bodies[len(calls) - 1]}"
    text = PDFService.extract_text_robust(stamped_scan(tmp_path, 3), ADMIN_UPLOAD_EXTRACTION_LIMITS, ocr)
    assert len(calls) == 3
    assert all(body in text for body in bodies) and text.count("(OCR 辨識)") == 3
def test_stamped_scan_keeps_its_text_layer_when_ocr_is_not_configured(tmp_path):
    text = PDFService.extract_text_robust(stamped_scan(tmp_path, 2), ADMIN_UPLOAD_EXTRACTION_LIMITS, None)
    assert "受控文件 文件編號 QP-01 第 1 頁" in text
def test_pages_without_text_get_the_ocr_budget_before_stamped_pages(tmp_path):
    pdf = pymupdf.open(stamped_scan(tmp_path, 2))
    blank = io.BytesIO()
    Image.new("RGB", (620, 877), "white").save(blank, "PNG")
    page = pdf.new_page(width=595, height=842)
    page.insert_image(page.rect, stream=blank.getvalue())
    path = tmp_path / "mixed.pdf"
    pdf.save(str(path))
    pdf.close()
    text = PDFService.extract_text_robust(str(path), replace(ADMIN_UPLOAD_EXTRACTION_LIMITS, max_ocr_pages=1), lambda image: "附件掃描內容")
    assert "--- 第 3 頁 (OCR 辨識) ---\n附件掃描內容" in text
    assert "受控文件 文件編號 QP-01 第 1 頁" in text and text.count("(OCR 辨識)") == 1
def test_lines_repeated_on_every_pdf_page_are_kept():
    bodies = [f"報修單號：R-202603{day:02d}-001\n報修日期：2026/03/{day:02d}\n設備：冷氣\n處理人：王小明" for day in range(1, 5)]
    text = PDFService._join_pages(bodies, set(), {})
    assert all(body in text for body in bodies)
def test_pdf_chunks_carry_their_page_and_skip_placeholder_pages():
    content = "--- 第 1 頁 ---\n第一頁內容\n\n--- 第 2 頁 ---\n[本頁為圖檔或無可提取純文字]\n\n--- 第 3 頁 (OCR 辨識) ---\n第三頁內容"
    assert pdf_pages(content) == [(1, "第一頁內容"), (3, "第三頁內容")]
    rag = SimpleNamespace(chunk_size=300)
    docs, _, _ = process_document_for_rag(plain_result(content, False, None), {"source": "規章.pdf", "document_id": 3}, rag)
    assert [(d.metadata["page"], d.page_content) for d in docs] == [(1, "第一頁內容"), (3, "第三頁內容")]
def pipeline():
    splitter = RAGPipeline.__new__(RAGPipeline)
    splitter.chunk_size, splitter.chunk_overlap = 40, 0
    splitter.text_splitter = splitter._create_text_splitter()
    return splitter
def test_chunks_are_numbered_per_document_and_carry_their_section_path():
    law = "法規名稱：大眾捷運法\n   第 一 章 總則\n第 3 條\n" + "甲" * 30 + "\n第 4 條\n大眾捷運系統主管機關︰在中央為交通部。"
    rows = [Document(page_content=f"【第 {i} 列】 方案: P{i}", metadata={"document_id": 7, "record_index": i, "preserve_whole": True, "source": "價目表.csv"}) for i in (1, 2)]
    chunks = pipeline().split_documents([Document(page_content=law, metadata={"document_id": 1, "source": "大眾捷運法.txt"})] + rows)
    assert [c.metadata["chunk_index"] for c in chunks if c.metadata["document_id"] == 7] == [0, 1]
    article = next(c for c in chunks if "交通部" in c.page_content)
    assert article.metadata["section"] == "第 一 章 總則 > 第 4 條"
    assert search_text(article).startswith("大眾捷運法 > 第 一 章 總則 > 第 4 條\n")
    assert search_text(chunks[-1]) == "價目表\n【第 2 列】 方案: P2"
def test_section_path_continues_across_pdf_pages():
    pages = [
        Document(page_content="# 差旅辦法\n## 第二章 住宿\n住宿說明", metadata={"document_id": 2, "source": "差旅.pdf", "page": 1}),
        Document(page_content="每晚上限 2,400 元", metadata={"document_id": 2, "source": "差旅.pdf", "page": 2}),
    ]
    chunks = pipeline().split_documents(pages)
    assert chunks[-1].metadata["section"] == "差旅辦法 > 第二章 住宿" and chunks[-1].metadata["chunk_index"] == 1
def test_docx_heading_styles_become_markdown_headings(tmp_path):
    document = DocxDocument()
    document.add_heading("差勤管理辦法", level=1)
    document.add_heading("第二章 加班", level=2)
    document.add_paragraph("加班須事先申請。")
    path = tmp_path / "rules.docx"
    document.save(str(path))
    text = DocumentProcessor.extract_document(str(path), "", ADMIN_UPLOAD_EXTRACTION_LIMITS, None).text
    assert text.splitlines() == ["# 差勤管理辦法", "## 第二章 加班", "加班須事先申請。"]
def test_bm25_search_reports_a_broken_index_instead_of_returning_nothing(tmp_path, monkeypatch):
    configure_tokenizer(None, domain_profile.domain_words)
    store = BM25StoreManager(data_dir=str(tmp_path), bm25_index_dir=str(tmp_path / "bm25"))
    chunk = Document(page_content="加班須事先申請", metadata={"source": "差勤.md"})
    store.add_documents({1: chunk})
    store.bm25_searcher.close()
    store.bm25_searcher = None
    terms = store.query_terms("加班")
    assert [doc for doc, _ in store.search(terms, {1: chunk}, 5)] == [chunk]
    store.bm25_searcher.close()
    store.bm25_searcher = None
    def broken(**kwargs):
        raise OSError("index segment missing")
    monkeypatch.setattr(store.bm25_index, "searcher", broken)
    with pytest.raises(OSError):
        store.search(terms, {1: chunk}, 5)