import os
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from app.services.sections import SECTION_SEPARATOR
def search_text(doc: Document) -> str:
    title = os.path.splitext(doc.metadata.get("source") or "")[0]
    header = SECTION_SEPARATOR.join(part for part in (title, doc.metadata.get("section")) if part)
    return f"{header}\n{doc.page_content}" if header else doc.page_content
__all__ = ["Document", "RecursiveCharacterTextSplitter", "search_text"]