import asyncio
from typing import Callable, List, Sequence, Tuple
from app.core.html_text import extract_readable_text
from app.core.limits import (
    MAX_TEXT_CLEANUP_CHARS,
    MAX_WEB_PAGE_PASSAGE_CHARS,
    WEB_FETCH_MAX_BYTES,
    WEB_FETCH_MAX_REDIRECTS,
    WEB_PASSAGE_CHARS,
)
from app.core.ssrf_protection import DnsPool, safe_fetch_text
from app.rag.indices.bm25_store import rank_passages
WEB_PAGE_CONTENT_TYPES = ("text/html", "application/xhtml+xml", "text/plain")
TEXT_CONTENT_TYPES = ("application/json", "application/xml")
def is_web_page(content_type: str) -> bool:
    return content_type in WEB_PAGE_CONTENT_TYPES
def is_text(content_type: str) -> bool:
    return (
        not content_type
        or content_type.startswith("text/")
        or content_type in TEXT_CONTENT_TYPES
        or content_type.endswith(("+xml", "+json"))
    )
async def read_page(
    url: str, timeout: float, is_url_allowed: Callable[[str], bool], is_content_type_allowed: Callable[[str], bool]
) -> Tuple[str, str, List[str]]:
    raw_html = await safe_fetch_text(
        url=url,
        dns_pool=DnsPool.USER_URL,
        timeout=timeout,
        max_redirects=WEB_FETCH_MAX_REDIRECTS,
        max_size_bytes=WEB_FETCH_MAX_BYTES,
        is_url_allowed=is_url_allowed,
        is_content_type_allowed=is_content_type_allowed,
    )
    return await asyncio.to_thread(extract_readable_text, raw_html[:MAX_TEXT_CLEANUP_CHARS])
def split_passages(blocks: Sequence[str]) -> List[str]:
    pieces = (block[start:start + WEB_PASSAGE_CHARS] for block in blocks for start in range(0, len(block), WEB_PASSAGE_CHARS))
    passages: List[str] = []
    total = 0
    for piece in pieces:
        if total >= MAX_WEB_PAGE_PASSAGE_CHARS:
            break
        total += len(piece)
        if passages and len(passages[-1]) + 1 + len(piece) <= WEB_PASSAGE_CHARS:
            passages[-1] += " " + piece
        else:
            passages.append(piece)
    return passages
def relevant_passages(query: str, passages: Sequence[str], budget_chars: int) -> List[str]:
    chosen: List[int] = []
    used = 0
    for position in rank_passages(query, passages, len(passages)):
        if used + len(passages[position]) > budget_chars:
            break
        chosen.append(position)
        used += len(passages[position])
    return [passages[position] for position in sorted(chosen)]