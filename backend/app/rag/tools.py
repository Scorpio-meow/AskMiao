import asyncio
import json
import logging
import os
import re
import threading
import time
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Set, Tuple
from pathlib import PurePosixPath
from urllib.parse import urlparse
import httpx
from app import prompts
from app.core.config import settings
from app.core.domain_profile import domain_profile
from app.core.error_response import format_ssrf_rejection, log_and_get_error_id
from app.core.limits import (
    MAX_DOCUMENT_SUMMARY_CHARS,
    KNOWLEDGE_SEARCH_DEFAULT_RESULTS,
    MAX_FILENAME_BYTES,
    MAX_FILTER_KEYWORD_CHARS,
    MAX_FILTER_KEYWORDS,
    MAX_KB_CATALOG_CHARS,
    MAX_KB_CATALOG_SUMMARY_CHARS,
    MAX_MCP_CATALOG_CHARS,
    MAX_SEARCH_QUERY_CHARS,
    MAX_SKILL_CATALOG_CHARS,
    MAX_WEB_SEARCH_RESULTS,
    MAX_WEB_TITLE_CHARS,
    MAX_WEB_URL_CHARS,
    WEB_FETCH_MAX_CHARS,
    WEB_FETCH_TIMEOUT_SECONDS,
    WEB_SEARCH_PAGE_PASSAGE_CHARS,
    WEB_SEARCH_READ_DEADLINE_SECONDS,
    WEB_SEARCH_READ_PAGES,
    WEB_SEARCH_TIMEOUT_SECONDS,
)
from app.core.security_logging import log_fields
from app.core.tool_names import (
    BUILTIN_TOOL_NAMES,
    IMAGE_ZOOM_TOOL_NAME,
    KNOWLEDGE_TOOL_NAMES,
    MCP_CALL_TOOL_NAME,
    MCP_CATALOG_TOOL_NAMES,
    MCP_SEARCH_TOOL_NAME,
    MCP_TOOL_PREFIX,
    SKILL_SCRIPT_TOOL_NAME,
    SKILL_TOOL_NAMES,
    WEB_TOOL_NAMES,
    is_reserved_tool_name,
)
from app.rag.file_tools import FILE_TOOL_NAMES, execute_file_tool, file_tool_approval, file_tool_definitions
from app.rag.dates import DateValue, date_alternation, date_pattern, forms_for
from app.rag.retrievers.hybrid import is_text_chunk, matches_target_document
from app.core.untrusted_text import untrusted_json, untrusted_text
from app.rag.web_pages import is_text, is_web_page, read_page, relevant_passages, split_passages
from app.services import agent_skills
from app.services.structured_data import merge_record_parts
from app.services.structured_data.render import RENDERED_HEADER_PATTERN
logger = logging.getLogger(__name__)
TEXT_ARGUMENT_LIMITS = {
    "search_knowledge_base": {"target_document": MAX_FILENAME_BYTES},
    "filter_and_count_records": {
        "target_document": MAX_FILENAME_BYTES,
        "author": MAX_FILENAME_BYTES,
        "keyword": MAX_FILTER_KEYWORD_CHARS,
    },
    "web_fetch": {"url": MAX_WEB_URL_CHARS},
}
def _text_argument_error(tool_name: str, arguments: Dict[str, Any]) -> Optional[str]:
    for name, limit in TEXT_ARGUMENT_LIMITS.get(tool_name, {}).items():
        value = arguments.get(name)
        if value and not isinstance(value, str):
            return f"{name} 必須是文字"
        if value and len(value) > limit:
            return f"{name} 不可超過 {limit} 個字元"
    return None
def _tool_kind(name: str) -> str:
    if name in BUILTIN_TOOL_NAMES:
        return "builtin"
    if name == SKILL_SCRIPT_TOOL_NAME:
        return "skill_script"
    if name in FILE_TOOL_NAMES:
        return "file"
    if name in (*MCP_CATALOG_TOOL_NAMES, MCP_SEARCH_TOOL_NAME, MCP_CALL_TOOL_NAME) or name.startswith(MCP_TOOL_PREFIX):
        return "mcp"
    return "api"
def _elapsed_ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)
def is_web_fetch_domain_allowed(url: str) -> bool:
    allowed = settings.web_fetch_allowed_domains
    if allowed == ["*"]:
        return True
    host = (urlparse(url).hostname or "").rstrip(".")
    return any(host == domain or host.endswith(f".{domain}") for domain in allowed)
KB_DESCRIPTION_CACHE_SECONDS = 60.0
_kb_description_lock = threading.Lock()
_kb_description_cache: Optional[Tuple[float, Tuple[str, List[str]]]] = None
def _url_host(url: str) -> str:
    parsed = urlparse(url)
    if parsed.hostname is None:
        return ""
    return f"{parsed.hostname}:{parsed.port}" if parsed.port else parsed.hostname
def _without_label_and_link_fields(content: str, label: Optional[str], links: List[str]) -> str:
    duplicates = set(links) | ({label} if label else set())
    if not duplicates:
        return content
    lines = content.split("\n")
    if lines and RENDERED_HEADER_PATTERN.match(lines[0]):
        lines = lines[1:]
    return "\n".join(line for line in lines if line.partition(": ")[2].strip() not in duplicates)
def invalidate_knowledge_base_description() -> None:
    global _kb_description_cache
    with _kb_description_lock:
        _kb_description_cache = None
MAX_DATE_RANGE_CHARS = 200
MAX_TARGET_DATES = 31
MAX_FILTER_RANGE_DAYS = 31
MAX_FILTER_RECORDS = 50
DATE_TOKEN_PATTERN = re.compile(
    r"(\d{4})[-/](\d{1,2})(?:[-/](\d{1,2}))?"
    r"|(?:(\d{4})年\s*)?(\d{1,2})月(?:\s*(\d{1,2})日)?"
    r"|(\d{1,2})日"
)
DATE_RANGE_SEPARATOR = re.compile(r"\s*(?:到|至|~|～|－|–|—|-)\s*")
def _date_tokens(date_range: str) -> List[Tuple[int, int, DateValue]]:
    tokens: List[Tuple[int, int, DateValue]] = []
    year: Optional[int] = None
    month: Optional[int] = None
    for m in DATE_TOKEN_PATTERN.finditer(date_range):
        if m.group(1):
            year, month, day = int(m.group(1)), int(m.group(2)), int(m.group(3)) if m.group(3) else None
        elif m.group(5):
            if m.group(4):
                year = int(m.group(4))
            month, day = int(m.group(5)), int(m.group(6)) if m.group(6) else None
        else:
            day = int(m.group(7))
        if year is None or month is None:
            continue
        tokens.append((m.start(), m.end(), (year, month, day)))
    return tokens
def _date_span(start: DateValue, end: DateValue) -> List[DateValue]:
    if start[2] is None:
        first, last = start[0] * 12 + start[1] - 1, end[0] * 12 + end[1] - 1
        if last < first:
            raise ValueError("date_range 的結束月份早於開始月份")
        return [(index // 12, index % 12 + 1, None) for index in range(first, last + 1)]
    try:
        first_day, last_day = date(start[0], start[1], start[2]), date(end[0], end[1], end[2])
    except ValueError as e:
        raise ValueError(f"date_range 含無效的日期：{e}") from e
    days = (last_day - first_day).days + 1
    if days < 1:
        raise ValueError("date_range 的結束日期早於開始日期")
    if days > MAX_FILTER_RANGE_DAYS:
        raise ValueError(f"date_range 的區間超過 {MAX_FILTER_RANGE_DAYS} 天，請改用月份（例如 2026-08 到 2026-10）")
    return [(d.year, d.month, d.day) for d in (first_day + timedelta(days=offset) for offset in range(days))]
def _expand_target_dates(date_range: str) -> List[DateValue]:
    tokens = _date_tokens(date_range)
    values = [value for _, _, value in tokens]
    if (
        len(tokens) == 2
        and (values[0][2] is None) == (values[1][2] is None)
        and DATE_RANGE_SEPARATOR.fullmatch(date_range[tokens[0][1]:tokens[1][0]])
    ):
        values = _date_span(values[0], values[1])
    return list(dict.fromkeys(values))
def _catalog_summary(description: str) -> str:
    summary = description[:MAX_DOCUMENT_SUMMARY_CHARS]
    while (shown := len(untrusted_json(summary))) > MAX_KB_CATALOG_SUMMARY_CHARS:
        summary = summary[:len(summary) * MAX_KB_CATALOG_SUMMARY_CHARS // shown]
    return summary
class ResearchToolRegistry:
    def __init__(self, retriever=None):
        self.retriever = retriever
    def set_retriever(self, retriever):
        self.retriever = retriever
    async def search_knowledge_base(
        self, query: str, top_k: int = KNOWLEDGE_SEARCH_DEFAULT_RESULTS, target_document: Optional[str] = None
    ) -> Dict[str, Any]:
        if not self.retriever:
            return {"error": "知識庫檢索器尚未初始化", "documents": []}
        try:
            results = await asyncio.to_thread(self.retriever.smart_search, query, target_document)
            if not results:
                message = f"指定文件《{target_document}》中查無相關資料" if target_document else "知識庫中查無相關資料"
                return {
                    "query": query,
                    "target_document": target_document,
                    "total_found": 0,
                    "returned": 0,
                    "documents": [],
                    "message": message
                }
            effective_k = max(top_k, sum(1 for r in results if r.pinned))
            selected = results[:effective_k]
            adjacent = await asyncio.to_thread(self.retriever.adjacent_texts, [r.document for r in selected])
            docs_info = []
            for result, (before, after) in zip(selected, adjacent):
                doc = result.document
                info = {
                    "chunk_id": doc.metadata["chunk_id"],
                    "source": doc.metadata.get("source", "未知文件"),
                    "chunk_index": doc.metadata.get("chunk_index", 0),
                    "score": round(result.score, 4),
                    "label": doc.metadata.get("label"),
                    "links": doc.metadata.get("links", []),
                }
                for field in ("page", "section"):
                    if doc.metadata.get(field) is not None:
                        info[field] = doc.metadata[field]
                if before.strip():
                    info["context_before"] = before.strip()
                info["content"] = doc.page_content.strip()
                if after.strip():
                    info["context_after"] = after.strip()
                docs_info.append(info)
            return {
                "query": query,
                "target_document": target_document,
                "total_found": len(results),
                "returned": len(docs_info),
                "documents": docs_info
            }
        except Exception as e:
            error_id = log_and_get_error_id(logger, "search_knowledge_base 執行失敗", e)
            return {"error": f"檢索知識庫時發生錯誤（錯誤代碼：{error_id}）", "documents": []}
    async def filter_and_count_records(
        self,
        date_range: Optional[str] = None,
        author: Optional[str] = None,
        keyword: Optional[str] = None,
        target_document: Optional[str] = None,
        limit: int = 50
    ) -> Dict[str, Any]:
        if not self.retriever or not hasattr(self.retriever, "vector_store") or not self.retriever.vector_store.documents:
            return {"error": "知識庫尚未載入", "total_count": 0, "records": []}
        if date_range and len(date_range) > MAX_DATE_RANGE_CHARS:
            return {"error": f"date_range 不可超過 {MAX_DATE_RANGE_CHARS} 個字元", "total_count": 0, "records": []}
        try:
            limit = max(1, min(int(limit), MAX_FILTER_RECORDS))
        except (TypeError, ValueError):
            limit = MAX_FILTER_RECORDS
        try:
            return await asyncio.to_thread(
                self._filter_records_sync, date_range, author, keyword, target_document, limit
            )
        except Exception as e:
            error_id = log_and_get_error_id(logger, "filter_and_count_records 執行失敗", e)
            return {"error": f"統計篩選時發生錯誤（錯誤代碼：{error_id}）", "total_count": 0, "records": []}
    def _filter_records_sync(
        self,
        date_range: Optional[str],
        author: Optional[str],
        keyword: Optional[str],
        target_document: Optional[str],
        limit: int
    ) -> Dict[str, Any]:
        docs = self.retriever.vector_store.documents
        try:
            target_dates = _expand_target_dates(date_range) if date_range else []
        except ValueError as e:
            return {"error": str(e), "total_count": 0, "records": []}
        keywords = [k.strip() for k in re.split(r"[,，、]", (keyword or "").lower()) if k.strip()]
        if len(target_dates) > MAX_TARGET_DATES:
            return {"error": "date_range 包含的日期過多，請縮小範圍或改用月份", "total_count": 0, "records": []}
        if len(keywords) > MAX_FILTER_KEYWORDS:
            return {"error": f"keyword 最多 {MAX_FILTER_KEYWORDS} 個關鍵字，請分次查詢", "total_count": 0, "records": []}
        target = target_document.strip().lower() if target_document else None
        auth_clean = author.lstrip("@").lower() if author else None
        forms = forms_for(target_dates)
        dates_alternation = date_alternation(forms)
        dates = date_pattern(forms) if target_dates else None
        field_patterns: Dict[str, "re.Pattern[str]"] = {}
        matched_records = []
        record_parts: Dict[Tuple[Any, ...], List[Any]] = {}
        skipped_passages = False
        for doc in docs:
            if target is not None and not matches_target_document(doc, target):
                continue
            if is_text_chunk(doc):
                skipped_passages = True
                continue
            record_index = doc.metadata.get("record_index")
            qa_index = doc.metadata.get("qa_index")
            if record_index is not None:
                key = ("record", doc.metadata.get("document_id"), record_index)
            elif qa_index is not None:
                key = ("qa", doc.metadata.get("document_id"), qa_index)
            else:
                key = ("chunk", doc.metadata["chunk_id"])
            record_parts.setdefault(key, []).append(doc)
        if not record_parts and skipped_passages:
            message = prompts.FILTER_NOT_RECORDS.format(document=target_document) if target_document else prompts.FILTER_NO_RECORDS
            return {"error": message, "total_count": 0, "records": []}
        for key, parts in record_parts.items():
            if key[0] == "record":
                parts.sort(key=lambda part: part.metadata.get("part", 1))
                content = parts[0].page_content if len(parts) == 1 else merge_record_parts([part.page_content for part in parts])
            else:
                parts.sort(key=lambda part: part.metadata.get("chunk_index", 0))
                content = "\n".join(part.page_content for part in parts)
            first = parts[0]
            c_lower = content.lower()
            if target_dates:
                date_fields = tuple(f for f in domain_profile.record_date_fields if f"{f}:" in content)
                if date_fields:
                    pattern = field_patterns.get(date_fields)
                    if pattern is None:
                        fields_alternation = "|".join(re.escape(field) for field in date_fields)
                        pattern = re.compile(rf'(?:{fields_alternation}):\s*(?:{dates_alternation})')
                        field_patterns[date_fields] = pattern
                    has_date = pattern.search(content) is not None
                else:
                    has_date = dates.search(content) is not None
                if not has_date:
                    continue
            if auth_clean is not None and auth_clean not in c_lower:
                continue
            if keywords and not any(k in c_lower for k in keywords):
                continue
            label = first.metadata.get("label")
            links = first.metadata.get("links", [])
            matched_records.append({
                "chunk_id": first.metadata["chunk_id"],
                "source": first.metadata.get("source", "未知文件"),
                "record_index": first.metadata.get("record_index"),
                "label": label,
                "links": links,
                "content": _without_label_and_link_fields(content, label, links).strip()
            })
        total_count = len(matched_records)
        returned_records = matched_records[:limit]
        return {
            "total_count": total_count,
            "filter_criteria": {
                "date_range": date_range,
                "author": author,
                "keyword": keyword,
                "target_document": target_document
            },
            "returned_count": len(returned_records),
            "summary": f"在知識庫中精確統計到 {total_count} 則符合條件的記錄/貼文（本次回傳前 {len(returned_records)} 則）。",
            "records": returned_records
        }
    async def web_search(self, query: str, max_results: int = 5) -> Dict[str, Any]:
        max_results = max(1, min(max_results, MAX_WEB_SEARCH_RESULTS))
        try:
            async with httpx.AsyncClient(timeout=WEB_SEARCH_TIMEOUT_SECONDS) as client:
                resp = await client.get(settings.WEB_SEARCH_ENDPOINT, params={"q": query, "format": "json"})
            resp.raise_for_status()
            data = resp.json()
            items = data["results"]
            unresponsive = data["unresponsive_engines"]
        except Exception as e:
            error_id = log_and_get_error_id(logger, "SearXNG 搜尋失敗", e)
            return {"query": query, "error": f"搜尋服務暫時無法使用（錯誤代碼：{error_id}）", "results": []}
        results = [
            {"title": (item.get("title") or item["url"])[:MAX_WEB_TITLE_CHARS], "url": item["url"], "snippet": item.get("content") or ""}
            for item in items
            if isinstance(item.get("url"), str) and urlparse(item["url"]).scheme in ("http", "https")
        ][:max_results]
        if unresponsive:
            logger.log(
                logging.INFO if results else logging.WARNING,
                "SearXNG 有搜尋引擎沒有回應：" + "、".join(f"{entry[0]}（{entry[1]}）" for entry in unresponsive),
            )
        if not results:
            return {"query": query, "error": "搜尋引擎沒有回傳結果（可能查無資料，或搜尋引擎暫時被阻擋），請換關鍵字或改用其他資料回答", "results": []}
        await self._attach_passages(query, results)
        return {"query": query, "count": len(results), "results": results}
    async def _attach_passages(self, query: str, results: List[Dict[str, Any]]) -> None:
        targets: List[Dict[str, Any]] = []
        hosts: Set[str] = set()
        for result in results:
            host = (urlparse(result["url"]).hostname or "").lower()
            if len(targets) == WEB_SEARCH_READ_PAGES:
                break
            if host in hosts or not is_web_fetch_domain_allowed(result["url"]):
                continue
            hosts.add(host)
            targets.append(result)
        reads = {
            asyncio.ensure_future(read_page(result["url"], WEB_FETCH_TIMEOUT_SECONDS, is_web_fetch_domain_allowed, is_web_page)): result
            for result in targets
        }
        if not reads:
            return
        try:
            done, pending = await asyncio.wait(reads, timeout=WEB_SEARCH_READ_DEADLINE_SECONDS)
        finally:
            for task in reads:
                task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        if pending:
            logger.info(f"搜尋結果的網頁有 {len(pending)} 頁超過 {WEB_SEARCH_READ_DEADLINE_SECONDS} 秒沒讀完，略過")
        for task in done:
            result = reads[task]
            if task.exception() is not None:
                logger.info(f"自動讀取搜尋結果網頁失敗 ({result['url']}): {task.exception()}")
                continue
            _, _, blocks = task.result()
            passages = await asyncio.to_thread(relevant_passages, query, split_passages(blocks), WEB_SEARCH_PAGE_PASSAGE_CHARS)
            if passages:
                result["passages"] = passages
    async def web_fetch(self, url: str, query: Optional[str] = None) -> Dict[str, Any]:
        from app.core.ssrf_protection import (
            DnsPool, FetchTimeoutError, RemoteStatusError, SSRFProtectionError, UnsupportedContentTypeError, validate_url_ssrf,
        )
        if not is_web_fetch_domain_allowed(url):
            return {"url": url, "error": "該網址的網域不在 WEB_FETCH_ALLOWED_DOMAINS 允許清單內", "content": ""}
        is_safe, error_msg, _ = await validate_url_ssrf(url, DnsPool.USER_URL)
        if not is_safe:
            error_id = log_and_get_error_id(
                logger, f"web_fetch 網址被 SSRF 防護拒絕: {error_msg}", SSRFProtectionError(error_msg), logging.WARNING
            )
            return {"url": url, "error": format_ssrf_rejection(error_id), "content": ""}
        try:
            title, text, blocks = await read_page(url, WEB_FETCH_TIMEOUT_SECONDS, is_web_fetch_domain_allowed, is_text)
        except RemoteStatusError as e:
            error_id = log_and_get_error_id(logger, f"web_fetch 網站回傳 HTTP {e.status_code} ({url})", e, logging.WARNING)
            return {"url": url, "error": f"網頁讀取失敗：網站回傳 HTTP {e.status_code}，沒有提供頁面內容（錯誤代碼：{error_id}）", "content": ""}
        except UnsupportedContentTypeError as e:
            error_id = log_and_get_error_id(logger, f"web_fetch 內容不是網頁或文字 ({url})", e, logging.WARNING)
            reason = "這個網址是 PDF 檔，不是網頁，無法讀取 PDF" if e.content_type == "application/pdf" else "這個網址是二進位檔案，不是網頁或文字，無法讀取"
            return {"url": url, "error": f"網頁讀取失敗：{reason}（錯誤代碼：{error_id}）", "content": ""}
        except FetchTimeoutError as e:
            error_id = log_and_get_error_id(logger, f"web_fetch 讀取逾時 ({url})", e, logging.WARNING)
            return {"url": url, "error": f"網頁讀取失敗：網站回應太慢，超過時間上限（錯誤代碼：{error_id}）", "content": ""}
        except (SSRFProtectionError, ValueError) as e:
            error_id = log_and_get_error_id(logger, f"web_fetch 遭安全防護或格式驗證拒絕 ({url})", e)
            return {"url": url, "error": f"網頁讀取失敗：該網址遭安全防護拒絕、不是網頁或格式無效（錯誤代碼：{error_id}）", "content": ""}
        except Exception as e:
            error_id = log_and_get_error_id(logger, f"web_fetch 失敗 ({url})", e)
            return {"url": url, "error": f"無法存取該網址（錯誤代碼：{error_id}）", "content": ""}
        passages = await asyncio.to_thread(relevant_passages, query, split_passages(blocks), WEB_FETCH_MAX_CHARS) if query else []
        return {"url": url, "title": (title or url)[:MAX_WEB_TITLE_CHARS], "content": "\n\n".join(passages) if passages else text[:WEB_FETCH_MAX_CHARS]}
    def _generate_knowledge_base_description(self) -> Tuple[str, List[str]]:
        global _kb_description_cache
        with _kb_description_lock:
            now = time.monotonic()
            if _kb_description_cache is not None and now - _kb_description_cache[0] < KB_DESCRIPTION_CACHE_SECONDS:
                return _kb_description_cache[1]
            description = self._build_knowledge_base_description()
            _kb_description_cache = (now, description)
            return description
    def _build_knowledge_base_description(self) -> Tuple[str, List[str]]:
        from app.services.document_processor import DocumentProcessor
        doc_items = []
        try:
            from app.models.database import SessionLocal
            from app.models import Document
            db = SessionLocal()
            try:
                rows = db.query(Document.id, Document.filename, Document.description, Document.file_type).order_by(Document.id).all()
                for row in rows:
                    desc = row.description
                    if not desc:
                        content = db.query(Document.content).filter(Document.id == row.id).scalar()
                        if content:
                            desc = DocumentProcessor.generate_document_summary(row.filename, content, row.file_type or "")
                    doc_items.append((row.filename, desc or prompts.DOCUMENT_PLACEHOLDER_SUMMARY.format(filename=row.filename)))
            finally:
                db.close()
        except Exception as e:
            logger.warning(f"從資料庫讀取文件描述失敗: {e}")
        if not doc_items and self.retriever and hasattr(self.retriever, "vector_store") and hasattr(self.retriever.vector_store, "documents"):
            seen = set()
            for d in self.retriever.vector_store.documents:
                src = d.metadata.get("source") or d.metadata.get("original_filename")
                if src and src not in seen:
                    seen.add(src)
                    desc = DocumentProcessor.generate_document_summary(src, d.page_content)
                    doc_items.append((src, desc))
        if not doc_items:
            return prompts.KNOWLEDGE_BASE_SEARCH, []
        doc_descriptions = []
        filenames: List[str] = []
        catalog_chars = 0
        for idx, (filename, desc) in enumerate(doc_items, start=1):
            line = f"{idx}. {untrusted_json(prompts.KNOWLEDGE_BASE_ENTRY.format(filename=filename, description=_catalog_summary(desc)))}"
            catalog_chars += len(line)
            if catalog_chars > MAX_KB_CATALOG_CHARS:
                doc_descriptions.append(prompts.KNOWLEDGE_BASE_UNLISTED.format(count=len(doc_items) - idx + 1))
                filenames = []
                break
            doc_descriptions.append(line)
            if untrusted_text(filename) == filename:
                filenames.append(filename)
        return prompts.KNOWLEDGE_BASE_SEARCH + prompts.KNOWLEDGE_BASE_CATALOG.format(catalog="\n".join(doc_descriptions)), filenames
    def get_tool_definitions(
        self, user_id: Optional[int] = None, conversation_id: Optional[int] = None, requested_skill: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        kb_desc, doc_names = self._generate_knowledge_base_description()
        target_document_schema: Dict[str, Any] = {
            "type": "string",
            "description": prompts.TARGET_DOCUMENT
        }
        if doc_names:
            target_document_schema["enum"] = doc_names
        base_tools = [
            {
                "type": "function",
                "function": {
                    "name": "search_knowledge_base",
                    "description": kb_desc,
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {
                                "type": "string",
                                "description": prompts.SEARCH_QUERY
                            },
                            "target_document": target_document_schema,
                            "top_k": {
                                "type": "integer",
                                "description": prompts.SEARCH_TOP_K.format(max_k=settings.FINAL_K),
                                "default": KNOWLEDGE_SEARCH_DEFAULT_RESULTS
                            }
                        },
                        "required": ["query"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "filter_and_count_records",
                    "description": prompts.FILTER_RECORDS,
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "date_range": {
                                "type": "string",
                                "description": prompts.FILTER_DATE_RANGE.format(max_days=MAX_FILTER_RANGE_DAYS)
                            },
                            "author": {
                                "type": "string",
                                "description": prompts.FILTER_AUTHOR
                            },
                            "keyword": {
                                "type": "string",
                                "description": prompts.FILTER_KEYWORD
                            },
                            "target_document": target_document_schema,
                            "limit": {
                                "type": "integer",
                                "description": prompts.FILTER_LIMIT.format(max_records=MAX_FILTER_RECORDS),
                                "default": 50
                            }
                        }
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "web_search",
                    "description": prompts.WEB_SEARCH,
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {
                                "type": "string",
                                "description": prompts.WEB_SEARCH_QUERY
                            },
                            "max_results": {
                                "type": "integer",
                                "description": prompts.WEB_SEARCH_MAX_RESULTS.format(max_results=MAX_WEB_SEARCH_RESULTS),
                                "default": 5
                            }
                        },
                        "required": ["query"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "web_fetch",
                    "description": prompts.WEB_FETCH,
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "url": {
                                "type": "string",
                                "description": prompts.WEB_FETCH_URL
                            },
                            "query": {
                                "type": "string",
                                "description": prompts.WEB_FETCH_QUERY
                            }
                        },
                        "required": ["url"]
                    }
                }
            }
        ]
        if not settings.ENABLE_WEB_SEARCH:
            base_tools = [t for t in base_tools if t["function"]["name"] not in WEB_TOOL_NAMES]
        if conversation_id is not None:
            base_tools.extend(file_tool_definitions())
        try:
            base_tools.extend(self._skill_tool_definitions(user_id, requested_skill))
        except Exception as e:
            logger.warning(f"載入 Agent Skills 失敗: {e}")
        try:
            from app.models.database import SessionLocal
            from app.models import CustomApiTool, McpServer
            from app.services.external_tool_definitions import external_tool_definition
            from app.services.mcp_service import mcp_tool_definitions
            from app.services.mcp_tool_search import search_tool_definitions
            from app.services.openapi_parser import fit_tool_name
            db = SessionLocal()
            custom_tools = db.query(CustomApiTool).filter(CustomApiTool.is_enabled == True).order_by(CustomApiTool.id).all()
            for ct in custom_tools:
                if is_reserved_tool_name(ct.name):
                    logger.warning("自訂 API 工具 %s 的名稱保留給內建工具或 MCP 工具，未提供給模型，請重新匯入或重新建立", ct.name)
                    continue
                p_schema = {"type": "object", "properties": {}}
                if ct.parameters_schema:
                    try:
                        p_schema = json.loads(ct.parameters_schema)
                    except Exception:
                        pass
                
                desc = ct.description or ct.display_name or ct.name
                about = {"title": ct.display_name, "description": desc}
                base_tools.append(external_tool_definition(fit_tool_name(ct.name), prompts.CUSTOM_API_TOOL, about, p_schema))
            all_servers = db.query(McpServer).order_by(McpServer.id).all()
            mcp_servers = [ms for ms in all_servers if ms.is_enabled]
            mcp_tools, omitted = mcp_tool_definitions(all_servers)
            base_tools.extend(mcp_tools)
            if omitted:
                base_tools.extend(search_tool_definitions(omitted))
            base_tools.extend(self._mcp_catalog_tool_definitions(mcp_servers))
            db.close()
        except Exception as e:
            logger.warning(f"動態載入外部工具或 MCP 失敗: {e}")
        return base_tools
    @staticmethod
    def _mcp_catalog(server, column: str) -> List[Dict[str, Any]]:
        try:
            items = json.loads(getattr(server, column) or "[]")
        except Exception:
            return []
        return items if isinstance(items, list) else []
    def _mcp_catalog_tool_definitions(self, servers: List[Any]) -> List[Dict[str, Any]]:
        definitions = []
        for tool_name, column, header, render, parameters in (
            (
                "read_mcp_resource",
                "discovered_resources",
                prompts.MCP_RESOURCE_CATALOG,
                lambda r: {key: r[key] for key in ("uri", "name", "description") if r.get(key)},
                {"uri": {"type": "string", "description": prompts.MCP_RESOURCE_URI}},
            ),
            (
                "get_mcp_prompt",
                "discovered_prompts",
                prompts.MCP_PROMPT_CATALOG,
                lambda p: {
                    **{key: p[key] for key in ("name", "description") if p.get(key)},
                    **({"arguments": [a["name"] + ("*" if a.get("required") else "") for a in p["arguments"]]} if p.get("arguments") else {}),
                },
                {"name": {"type": "string", "description": prompts.MCP_PROMPT_NAME}, "arguments": {"type": "object", "description": prompts.MCP_PROMPT_ARGUMENTS}},
            ),
        ):
            lines: List[str] = []
            servers_used: List[str] = []
            used = len(header.format(catalog=""))
            for server in servers:
                items = self._mcp_catalog(server, column)
                if not items:
                    continue
                section = [untrusted_json({"server": server.name, "title": server.display_name})] + [untrusted_json(render(item)) for item in items]
                text = "\n".join(section) + "\n"
                if used + len(text) > MAX_MCP_CATALOG_CHARS:
                    logger.warning(f"MCP {column} 目錄超過 {MAX_MCP_CATALOG_CHARS} 字，未列入伺服器：{server.name}")
                    continue
                used += len(text)
                lines.append(text)
                servers_used.append(server.name)
            if not servers_used:
                continue
            properties = {"server": {"type": "string", "enum": servers_used, "description": prompts.MCP_SERVER}, **parameters}
            required = ["server", "uri"] if tool_name == "read_mcp_resource" else ["server", "name"]
            definitions.append({
                "type": "function",
                "function": {
                    "name": tool_name,
                    "description": header.format(catalog="".join(lines)),
                    "parameters": {"type": "object", "properties": properties, "required": required},
                },
            })
        return definitions
    @staticmethod
    def _find_mcp_catalog_server(db, name: str, arguments: Dict[str, Any]):
        from app.models import McpServer
        server = db.query(McpServer).filter(McpServer.name == str(arguments.get("server", "")), McpServer.is_enabled == True).first()
        if server is None:
            return None, None
        if name == "read_mcp_resource":
            uri = str(arguments.get("uri", ""))
            listed = any(r.get("uri") == uri for r in ResearchToolRegistry._mcp_catalog(server, "discovered_resources"))
            return (server, uri) if listed else (None, None)
        prompt_name = str(arguments.get("name", ""))
        listed = any(p.get("name") == prompt_name for p in ResearchToolRegistry._mcp_catalog(server, "discovered_prompts"))
        return (server, prompt_name) if listed else (None, None)
    @staticmethod
    def _mcp_target(server) -> str:
        if server.transport_type == "stdio":
            return f"本機指令 {os.path.basename(server.command or '')}"
        return f"{(server.transport_type or '').upper()} {_url_host(server.url or '')}"
    @staticmethod
    def _enabled_skills(user_id: Optional[int]) -> List[Any]:
        from app.models.database import SessionLocal
        from app.models import AgentSkill
        db = SessionLocal()
        try:
            skills = db.query(AgentSkill).filter(AgentSkill.is_enabled == True).order_by(AgentSkill.name).all()
            return [
                s for s in skills
                if agent_skills.skill_files_present(s.name) and agent_skills.skill_visible_to(s.allowed_user_ids, user_id)
            ]
        finally:
            db.close()
    def _skill_tool_definitions(self, user_id: Optional[int], requested_skill: Optional[str]) -> List[Dict[str, Any]]:
        header = prompts.SKILL_CATALOG
        entries: List[str] = []
        names: List[str] = []
        script_names: List[str] = []
        used = len(header) + len("<available_skills>\n</available_skills>")
        for skill in sorted(self._enabled_skills(user_id), key=lambda skill: skill.name != requested_skill):
            entry = f"  <skill>\n    <name>{skill.name}</name>\n    <description>{untrusted_json(skill.description)}</description>\n  </skill>\n"
            if used + len(entry) > MAX_SKILL_CATALOG_CHARS:
                logger.warning(f"技能目錄超過 {MAX_SKILL_CATALOG_CHARS} 字，未列入技能：{skill.name}")
                continue
            used += len(entry)
            entries.append(entry)
            names.append(skill.name)
            if skill.allow_scripts:
                script_names.append(skill.name)
        if not names:
            return []
        catalog = header + "<available_skills>\n" + "".join(entries) + "</available_skills>"
        return [
            {
                "type": "function",
                "function": {
                    "name": "activate_skill",
                    "description": catalog,
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string", "enum": names, "description": prompts.ACTIVATE_SKILL_NAME}
                        },
                        "required": ["name"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "read_skill_resource",
                    "description": prompts.READ_SKILL_RESOURCE,
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "skill": {"type": "string", "enum": names, "description": prompts.SKILL_NAME},
                            "path": {"type": "string", "description": prompts.SKILL_RESOURCE_PATH}
                        },
                        "required": ["skill", "path"]
                    }
                }
            }
        ] + ([{
            "type": "function",
            "function": {
                "name": SKILL_SCRIPT_TOOL_NAME,
                "description": prompts.RUN_SKILL_SCRIPT,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "skill": {"type": "string", "enum": script_names, "description": prompts.SKILL_NAME},
                        "path": {"type": "string", "description": prompts.SKILL_SCRIPT_PATH},
                        "args": {"type": "array", "items": {"type": "string"}, "description": prompts.SKILL_SCRIPT_ARGS},
                        "stdin": {"type": "string", "description": prompts.SKILL_SCRIPT_STDIN}
                    },
                    "required": ["skill", "path"]
                }
            }
        }] if script_names else [])
    def _visible_skill(self, name: str, user_id: Optional[int]):
        return next((skill for skill in self._enabled_skills(user_id) if skill.name == name), None)
    async def activate_skill(self, name: str, user_id: Optional[int] = None) -> Dict[str, Any]:
        skill = await asyncio.to_thread(self._visible_skill, name, user_id)
        if skill is None:
            return {"error": f"沒有啟用中的技能：{name}"}
        return await asyncio.to_thread(agent_skills.activate_skill, name, bool(skill.allow_scripts), skill.allowed_tools if skill.preapprove_tools else None)
    async def read_skill_resource(self, skill: str, path: str, user_id: Optional[int] = None) -> Dict[str, Any]:
        if await asyncio.to_thread(self._visible_skill, skill, user_id) is None:
            return {"error": f"沒有啟用中的技能：{skill}"}
        return await asyncio.to_thread(agent_skills.read_skill_resource, skill, path)
    async def run_skill_script(self, arguments: Dict[str, Any], user_id: Optional[int] = None) -> Dict[str, Any]:
        name = str(arguments.get("skill", ""))
        async def allowed() -> bool:
            skill = await asyncio.to_thread(self._visible_skill, name, user_id)
            return skill is not None and bool(skill.allow_scripts)
        if not await allowed():
            return {"error": f"技能「{name}」沒有啟用或不允許執行腳本"}
        try:
            return await agent_skills.run_skill_script(
                name, str(arguments.get("path", "")), arguments.get("args"), arguments.get("stdin"), allowed
            )
        except Exception as e:
            error_id = log_and_get_error_id(logger, f"執行技能 {name} 的腳本失敗", e)
            return {"error": f"執行技能腳本失敗（錯誤代碼：{error_id}）"}
    @staticmethod
    def _find_mcp_tool(db, name: str):
        from app.models import McpServer
        from app.services.mcp_service import published_mcp_tools
        server, tool = published_mcp_tools(db.query(McpServer).order_by(McpServer.id).all()).get(name, (None, None))
        return (server, tool["name"]) if server is not None and server.is_enabled else (None, None)
    @staticmethod
    def _search_mcp_tools(query: str) -> Dict[str, Any]:
        from app.models.database import SessionLocal
        from app.models import McpServer
        from app.services.mcp_service import mcp_tool_definitions
        from app.services.mcp_tool_search import search_omitted_tools
        with SessionLocal() as db:
            _, omitted = mcp_tool_definitions(db.query(McpServer).order_by(McpServer.id).all())
            return search_omitted_tools(query, omitted)
    @staticmethod
    def _find_custom_api_tool(db, name: str):
        from app.models import CustomApiTool
        from app.services.openapi_parser import fit_tool_name
        for tool in db.query(CustomApiTool).filter(CustomApiTool.is_enabled == True).all():
            if fit_tool_name(tool.name) == name:
                return tool
        return None
    def approval_requirement(
        self,
        name: str,
        arguments: Optional[Dict[str, Any]] = None,
        user_id: Optional[int] = None,
        conversation_id: Optional[int] = None,
    ) -> Optional[Dict[str, str]]:
        if name in (*BUILTIN_TOOL_NAMES, IMAGE_ZOOM_TOOL_NAME, MCP_SEARCH_TOOL_NAME, MCP_CALL_TOOL_NAME):
            return None
        if name in FILE_TOOL_NAMES:
            return file_tool_approval(name, arguments or {}, user_id, conversation_id)
        if name == SKILL_SCRIPT_TOOL_NAME:
            arguments = arguments or {}
            path = str(arguments.get("path", ""))
            interpreter = agent_skills.script_interpreter(PurePosixPath(path.replace("\\", "/")))
            program = os.path.basename(interpreter[0]) if interpreter else "?"
            return {"kind": "skill_script", "display_name": f"{arguments.get('skill', '')} → {path}", "target": f"本機指令 {program}"}
        from app.models.database import SessionLocal
        from app.services.arazzo import has_outdated_targets
        db = SessionLocal()
        try:
            if name in MCP_CATALOG_TOOL_NAMES:
                server, item = self._find_mcp_catalog_server(db, name, arguments or {})
                if server is not None and server.requires_approval:
                    return {"kind": "mcp", "display_name": f"{server.display_name} → {item}", "target": self._mcp_target(server)}
                return None
            if name.startswith("mcp_"):
                server, tool_name = self._find_mcp_tool(db, name)
                if server is not None and server.requires_approval:
                    return {"kind": "mcp", "display_name": f"{server.display_name} → {tool_name}", "target": self._mcp_target(server)}
                return None
            tool = self._find_custom_api_tool(db, name)
            if tool is not None and (tool.requires_approval or has_outdated_targets(tool.workflow_definition)):
                configured_url = tool.url or f"{(tool.base_url or '').rstrip('/')}/{(tool.path or '').lstrip('/')}"
                target = f"{(tool.method or 'GET').upper()} {_url_host(configured_url)}"
                if tool.workflow_definition:
                    try:
                        steps = json.loads(tool.workflow_definition).get("step_targets") or []
                    except (ValueError, AttributeError):
                        steps = []
                    target = f"Arazzo 工作流程：{'、'.join(steps) or '（沒有可執行的步驟）'}"
                return {"kind": "custom_api", "display_name": tool.display_name or tool.name, "target": target}
            return None
        finally:
            db.close()
    async def _execute_mcp_catalog_tool(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        from app.models.database import SessionLocal
        from app.services.mcp_service import McpManager
        from app.api.mcp import _serialize_mcp_server
        try:
            db = SessionLocal()
            try:
                server, item = self._find_mcp_catalog_server(db, name, arguments)
                if server is None:
                    return {"error": "找不到啟用中的 MCP 伺服器，或 uri / prompt 不在該伺服器的清單中"}
                server_dict = _serialize_mcp_server(server)
            finally:
                db.close()
            if name == "read_mcp_resource":
                return await McpManager.read_mcp_resource(server_dict, item)
            prompt_arguments = arguments.get("arguments") or {}
            if not isinstance(prompt_arguments, dict):
                return {"error": "arguments 必須是物件"}
            return await McpManager.get_mcp_prompt(server_dict, item, {str(k): str(v) for k, v in prompt_arguments.items()})
        except Exception as e:
            error_id = log_and_get_error_id(logger, f"執行 {name} 時發生異常", e)
            return {"error": f"執行 MCP 請求失敗（錯誤代碼：{error_id}）"}
    async def execute_tool(
        self,
        name: str,
        arguments: Dict[str, Any],
        user_id: Optional[int] = None,
        conversation_id: Optional[int] = None,
    ) -> Any:
        fields = {"tool": name, "kind": _tool_kind(name), "user": user_id, "arg_keys": ",".join(map(str, arguments)) or None}
        started = time.perf_counter()
        try:
            result = await self._dispatch_tool(name, arguments, user_id, conversation_id)
        except asyncio.CancelledError:
            logger.info("工具呼叫中止 %s", log_fields(**fields, status="cancelled", duration_ms=_elapsed_ms(started)))
            raise
        except Exception as e:
            logger.warning("工具呼叫失敗 %s", log_fields(**fields, status="exception", duration_ms=_elapsed_ms(started), error=type(e).__name__))
            raise
        is_error = isinstance(result, dict) and "error" in result
        logger.log(
            logging.WARNING if is_error else logging.INFO,
            "工具呼叫完成 %s",
            log_fields(
                **fields,
                status="error" if is_error else "ok",
                duration_ms=_elapsed_ms(started),
                result_chars=len(json.dumps(result, ensure_ascii=False, default=str)),
                error=result["error"] if is_error else None,
            ),
        )
        return result
    async def _dispatch_tool(self, name: str, arguments: Dict[str, Any], user_id: Optional[int], conversation_id: Optional[int]) -> Any:
        if name in FILE_TOOL_NAMES:
            return await execute_file_tool(name, arguments, user_id, conversation_id)
        if name in WEB_TOOL_NAMES and not settings.ENABLE_WEB_SEARCH:
            return {"error": f"聯網工具已停用（ENABLE_WEB_SEARCH=false）: {name}"}
        argument_error = _text_argument_error(name, arguments)
        if argument_error is not None:
            return {"error": argument_error}
        query = arguments.get("query")
        if name in ("search_knowledge_base", "web_search", MCP_SEARCH_TOOL_NAME) and (not isinstance(query, str) or not query.strip()):
            return {"error": prompts.SEARCH_QUERY_REQUIRED}
        if isinstance(query, str) and len(query) > MAX_SEARCH_QUERY_CHARS:
            query = query.strip()[:MAX_SEARCH_QUERY_CHARS]
        if name == "search_knowledge_base":
            top_k = max(1, int(arguments.get("top_k", KNOWLEDGE_SEARCH_DEFAULT_RESULTS)))
            target_document = arguments.get("target_document")
            return await self.search_knowledge_base(query, top_k, target_document)
        elif name == "filter_and_count_records":
            date_range = arguments.get("date_range")
            author = arguments.get("author")
            keyword = arguments.get("keyword")
            target_document = arguments.get("target_document")
            limit = int(arguments.get("limit", 50))
            return await self.filter_and_count_records(date_range, author, keyword, target_document, limit)
        elif name == "web_search":
            max_results = int(arguments.get("max_results", 5))
            return await self.web_search(query, max_results)
        elif name == "web_fetch":
            url = arguments.get("url", "")
            return await self.web_fetch(url, query.strip() or None if isinstance(query, str) else None)
        elif name == "activate_skill":
            return await self.activate_skill(str(arguments.get("name", "")), user_id)
        elif name == "read_skill_resource":
            return await self.read_skill_resource(str(arguments.get("skill", "")), str(arguments.get("path", "")), user_id)
        elif name == SKILL_SCRIPT_TOOL_NAME:
            return await self.run_skill_script(arguments, user_id)
        elif name in MCP_CATALOG_TOOL_NAMES:
            return await self._execute_mcp_catalog_tool(name, arguments)
        elif name == MCP_SEARCH_TOOL_NAME:
            return await asyncio.to_thread(self._search_mcp_tools, query)
        elif name == MCP_CALL_TOOL_NAME:
            return {"error": prompts.MCP_CALL_NAME_INVALID}
        elif name.startswith(MCP_TOOL_PREFIX):
            try:
                from app.models.database import SessionLocal
                from app.models import McpServer
                from app.services.mcp_service import McpManager
                from app.api.mcp import _serialize_mcp_server
                db = SessionLocal()
                target_server, target_tool_name = self._find_mcp_tool(db, name)
                if target_server and target_tool_name:
                    s_dict = _serialize_mcp_server(target_server)
                    db.close()
                    res = await McpManager.execute_mcp_tool(s_dict, target_tool_name, arguments)
                    return res
                db.close()
                return {"error": f"找不到對應且啟用的 MCP 伺服器工具: {name}"}
            except Exception as e:
                error_id = log_and_get_error_id(logger, f"執行 MCP 工具 {name} 時發生異常", e)
                return {"error": f"執行 MCP 工具失敗（錯誤代碼：{error_id}）"}
        else:
            try:
                from app.models.database import SessionLocal
                from app.api.api_tools import execute_api_tool, _serialize_tool_model
                db = SessionLocal()
                custom_tool = self._find_custom_api_tool(db, name)
                if custom_tool:
                    tool_dict = _serialize_tool_model(custom_tool)
                    db.close()
                    return await execute_api_tool(tool_dict, arguments, name)
                db.close()
            except Exception as e:
                error_id = log_and_get_error_id(logger, f"執行自訂 API 工具 {name} 時發生異常", e)
                return {"error": f"執行自訂 API 工具失敗（錯誤代碼：{error_id}）"}
            return {"error": f"未知的工具名稱: {name}"}