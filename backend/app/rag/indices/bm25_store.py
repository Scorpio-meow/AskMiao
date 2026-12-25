from typing import Callable, Dict, List, Sequence, Tuple, Optional
import os
import json
import time
import shutil
import logging
from ..types import Document, search_text
from ..tokenizers import get_chinese_analyzer, get_han_ngram_analyzer, tokenizer_signature, HAS_WHOOSH
logger = logging.getLogger(__name__)
SIGNATURE_FILENAME = "tokenizer_signature.json"
WRITE_ATTEMPTS = 3
HAN_NGRAM_FIELDS = {"han_unigrams": 1, "han_bigrams": 2}
QUERY_FIELDS = ("content",) + tuple(HAN_NGRAM_FIELDS)
PASSAGE_QUERY_FIELDS = ("content", "han_bigrams")
if HAS_WHOOSH:
    from whoosh import fields, scoring
    from whoosh.filedb.filestore import FileStorage, RamStorage
    from whoosh.query import Or, Term
    from whoosh.writing import AsyncWriter
else:
    fields = None
    scoring = None
    FileStorage = None
    RamStorage = None
    Or = None
    Term = None
    AsyncWriter = None
def query_terms(schema, query: str, field_names: Sequence[str]) -> List["Term"]:
    return [
        Term(field_name, term)
        for field_name in field_names
        for term in dict.fromkeys(schema[field_name].process_text(query, mode="query"))
    ]
def rank_passages(query: str, passages: Sequence[str], top_k: int) -> List[int]:
    schema = fields.Schema(
        position=fields.NUMERIC(stored=True),
        content=fields.TEXT(analyzer=get_chinese_analyzer()),
        han_bigrams=fields.TEXT(analyzer=get_han_ngram_analyzer(HAN_NGRAM_FIELDS["han_bigrams"])),
    )
    terms = query_terms(schema, query, PASSAGE_QUERY_FIELDS)
    if not passages or not terms:
        return []
    index = RamStorage().create_index(schema)
    with index.writer() as writer:
        for position, passage in enumerate(passages):
            writer.add_document(position=position, content=passage, han_bigrams=passage)
    with index.searcher() as searcher:
        return [hit["position"] for hit in searcher.search(Or(terms), limit=top_k)]
class BM25StoreManager:
    def __init__(self, data_dir: Optional[str] = None, bm25_index_dir: Optional[str] = None):
        from app.core.config import settings
        self.data_dir = data_dir or settings.DATA_DIR
        self.bm25_index_dir = bm25_index_dir or settings.BM25_INDEX_DIR
        self.bm25_index = None
        self.bm25_searcher = None
        if HAS_WHOOSH:
            self.load_index()
    def _create_bm25_schema(self):
        if not HAS_WHOOSH:
            return None
        analyzer = get_chinese_analyzer()
        return fields.Schema(
            doc_id=fields.ID(stored=True, unique=True),
            content=fields.TEXT(analyzer=analyzer),
            **{name: fields.TEXT(analyzer=get_han_ngram_analyzer(size)) for name, size in HAN_NGRAM_FIELDS.items()}
        )
    def load_index(self) -> None:
        if not HAS_WHOOSH or not os.path.exists(self.bm25_index_dir):
            if HAS_WHOOSH:
                logger.info("No BM25 index found, will create on first add")
            self.bm25_index = None
            self.bm25_searcher = None
            return
        try:
            storage = FileStorage(self.bm25_index_dir)
            self.bm25_index = storage.open_index()
            self.bm25_searcher = self.bm25_index.searcher(weighting=scoring.BM25F())
            logger.info("Loaded BM25 index")
        except Exception as e:
            logger.error(f"Failed to load BM25 index: {e}")
            self.bm25_index = None
            self.bm25_searcher = None
    def _close_searcher(self) -> None:
        if self.bm25_searcher:
            try:
                self.bm25_searcher.close()
            except Exception:
                pass
            self.bm25_searcher = None
    def _signature_path(self) -> str:
        return os.path.join(self.bm25_index_dir, SIGNATURE_FILENAME)
    def tokenizer_matches(self) -> bool:
        if self.bm25_index is None:
            return True
        try:
            with open(self._signature_path(), encoding="utf-8") as f:
                return json.load(f) == tokenizer_signature()
        except (FileNotFoundError, ValueError):
            return False
    def _write(self, apply: Callable, action: str) -> None:
        if self.bm25_index is None:
            os.makedirs(self.bm25_index_dir, exist_ok=True)
            storage = FileStorage(self.bm25_index_dir)
            self.bm25_index = storage.create_index(self._create_bm25_schema())
            with open(self._signature_path(), "w", encoding="utf-8") as f:
                json.dump(tokenizer_signature(), f, ensure_ascii=False)
        self._close_searcher()
        lock_path = os.path.join(self.bm25_index_dir, "bm25_write.lock")
        try:
            from filelock import FileLock
        except Exception:
            FileLock = None
        try:
            for attempt in range(1, WRITE_ATTEMPTS + 1):
                try:
                    if FileLock is not None:
                        with FileLock(lock_path, timeout=5):
                            with AsyncWriter(self.bm25_index) as writer:
                                apply(writer)
                    else:
                        with AsyncWriter(self.bm25_index) as writer:
                            apply(writer)
                    break
                except Exception as e:
                    logger.warning(f"BM25 {action} attempt {attempt} failed: {e}")
                    if attempt == WRITE_ATTEMPTS:
                        raise
                    time.sleep(0.3)
        finally:
            try:
                self.bm25_searcher = self.bm25_index.searcher(weighting=scoring.BM25F())
            except Exception as e:
                logger.warning(f"Failed to open BM25 searcher after {action}: {e}")
    def add_documents(self, chunks: Dict[int, Document]) -> None:
        if not HAS_WHOOSH or not chunks:
            return
        def apply(writer):
            for chunk_id, chunk in chunks.items():
                text = search_text(chunk)
                writer.add_document(doc_id=str(chunk_id), content=text, **{name: text for name in HAN_NGRAM_FIELDS})
        self._write(apply, "add")
    def delete_ids(self, chunk_ids: List[int]) -> None:
        if not HAS_WHOOSH or not chunk_ids or self.bm25_index is None:
            return
        def apply(writer):
            for chunk_id in chunk_ids:
                writer.delete_by_term("doc_id", str(chunk_id))
        self._write(apply, "delete")
    def query_terms(self, query: str) -> List["Term"]:
        return query_terms(self._create_bm25_schema(), query, QUERY_FIELDS) if HAS_WHOOSH else []
    def search(
        self, terms: List["Term"], chunks: Dict[int, Document], top_k: int = 50, chunk_ids: Optional[List[int]] = None
    ) -> List[Tuple[Document, float]]:
        if not terms or self.bm25_index is None or chunk_ids == []:
            return []
        if self.bm25_searcher is None:
            self.bm25_searcher = self.bm25_index.searcher(weighting=scoring.BM25F())
        id_filter = None if chunk_ids is None else Or([Term("doc_id", str(chunk_id)) for chunk_id in chunk_ids])
        results = self.bm25_searcher.search(Or(terms), limit=top_k, filter=id_filter)
        hits = ((chunks.get(int(hit["doc_id"])), float(hit.score)) for hit in results)
        return [(chunk, score) for chunk, score in hits if chunk is not None]
    def indexed_ids(self) -> List[str]:
        if self.bm25_index is None:
            return []
        with self.bm25_index.searcher() as searcher:
            return [stored.get("doc_id") for stored in searcher.all_stored_fields()]
    def rebuild(self, chunks: Dict[int, Document]) -> None:
        self.clear()
        if chunks and HAS_WHOOSH:
            self.add_documents(chunks)
    def ensure_aligned(self, chunks: Dict[int, Document]) -> None:
        if not HAS_WHOOSH:
            return
        if not self.tokenizer_matches():
            logger.warning("BM25 索引的斷詞簽章與目前設定不同（斷詞規則、主詞典或領域詞已變更），依資料庫片段重建 BM25 索引")
            self.rebuild(chunks)
            return
        indexed = self.indexed_ids()
        expected = {str(chunk_id) for chunk_id in chunks}
        if len(indexed) != len(expected) or set(indexed) != expected:
            logger.warning(
                f"BM25 索引 ({len(indexed)} 筆) 與資料庫片段 ({len(expected)} 筆) 的 chunk_id 不一致，依資料庫片段重建 BM25 索引"
            )
            self.rebuild(chunks)
    def clear(self) -> None:
        self._close_searcher()
        if os.path.exists(self.bm25_index_dir):
            try:
                shutil.rmtree(self.bm25_index_dir)
            except Exception as e:
                logger.warning(f"Failed to remove BM25 index dir: {e}")
        self.bm25_index = None
        logger.info("BM25 store cleared")