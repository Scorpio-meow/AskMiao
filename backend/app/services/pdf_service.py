import concurrent.futures
import io
import math
import os
import logging
import re
import tempfile
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Callable, Optional, List, Dict, Set, Tuple, Union
import pymupdf as fitz
from fontTools.ttLib import TTFont
from pypdf import PdfReader
from app.core.limits import MAX_OCR_PIXELS, OCR_IMAGE_COVERAGE_RATIO, OCR_SPARSE_PAGE_MAX_CHARS, ExtractionLimits
from app.services.parse_sandbox import DocumentRejected, InputFile, OutputDirectory, run_isolated
logger = logging.getLogger(__name__)
PAGE_MARKER = "--- 第 {page} 頁 ---"
OCR_PAGE_MARKER = "--- 第 {page} 頁 (OCR 辨識) ---"
PAGE_MARKER_PATTERN = re.compile(r"^--- 第 (\d+) 頁(?: \(OCR 辨識\))? ---$", re.M)
PAGE_PLACEHOLDER_PATTERN = re.compile(r"^\[(?:本頁|第 \d+ 頁為)[^\]]*\]$")
PAGE_NOT_OCRED = "[本頁未進行 OCR：超過每份文件的 OCR 頁數上限]"
PAGE_WITHOUT_TEXT = "[本頁為圖檔或無可提取純文字]"
OCR_FAILED_PAGE = "[第 {page} 頁為掃描圖片或複雜版面，已記錄]"
def pdf_pages(text: str) -> List[Tuple[int, str]]:
    markers = list(PAGE_MARKER_PATTERN.finditer(text))
    pages: List[Tuple[int, str]] = []
    for marker, following in zip(markers, markers[1:] + [None]):
        body = text[marker.end():following.start() if following else len(text)].strip()
        if body and not PAGE_PLACEHOLDER_PATTERN.match(body):
            pages.append((int(marker.group(1)), body))
    return pages
TOUNICODE_SECTION_PATTERN = re.compile(rb"begin(bfchar|bfrange)(.*?)end\1", re.S)
TOUNICODE_TOKEN_PATTERN = re.compile(rb"<([0-9A-Fa-f]+)>|\[[^\]]*\]")
OBJECT_REFERENCE_PATTERN = re.compile(r"(\d+) 0 R")
REPLACEMENT_CHARACTER = 0xFFFD
PageOcr = Callable[[bytes], str]
@dataclass(frozen=True)
class PdfPages:
    bodies: List[Optional[str]]
    placeholders: Dict[int, str]
    images: List[int]
class PDFService:
    OCR_RENDER_DPI = 150
    @staticmethod
    def _is_cjk_char(c: str) -> bool:
        if not c:
            return False
        cp = ord(c)
        return (
            0x4E00 <= cp <= 0x9FFF
            or 0x3400 <= cp <= 0x4DBF
            or 0x20000 <= cp <= 0x2A6DF
            or 0x2A700 <= cp <= 0x2B73F
            or 0xFF00 <= cp <= 0xFFEF
            or 0x3000 <= cp <= 0x303F
            or 0xFE30 <= cp <= 0xFE4F
            or 0x3100 <= cp <= 0x312F
            or 0x31A0 <= cp <= 0x31BF
        )
    @staticmethod
    def _is_valid_char(c: str) -> bool:
        return (
            PDFService._is_cjk_char(c)
            or "\u0020" <= c <= "\u007e"
            or c in "\n\r\t"
            or "\u2010" <= c <= "\u2e7f"
            or "\u2460" <= c <= "\u24ff"
        )
    @staticmethod
    def _is_garbled(text: str, threshold: float = 0.35) -> bool:
        if not text or len(text.strip()) < 10:
            return True
        cjk_count = sum(1 for c in text if PDFService._is_cjk_char(c))
        if cjk_count > 5:
            return False
        valid_count = sum(1 for c in text if PDFService._is_valid_char(c))
        valid_ratio = valid_count / len(text)
        return valid_ratio < (1 - threshold)
    @staticmethod
    def _alternate_glyph_unicodes(font_bytes: bytes) -> Dict[int, int]:
        font = TTFont(io.BytesIO(font_bytes))
        if "GSUB" not in font or font["GSUB"].table.LookupList is None:
            return {}
        unicode_of_glyph: Dict[str, int] = {}
        for code_point, glyph_name in sorted((font.getBestCmap() or {}).items()):
            unicode_of_glyph.setdefault(glyph_name, code_point)
        glyph_ids = {name: gid for gid, name in enumerate(font.getGlyphOrder())}
        alternates: Dict[int, int] = {}
        for lookup in font["GSUB"].table.LookupList.Lookup:
            for subtable in lookup.SubTable:
                mapping = getattr(getattr(subtable, "ExtSubTable", subtable), "mapping", None) or {}
                for source, target in mapping.items():
                    if target not in unicode_of_glyph and source in unicode_of_glyph:
                        alternates.setdefault(glyph_ids[target], unicode_of_glyph[source])
        return alternates
    @staticmethod
    def _mapped_codes(cmap_stream: bytes) -> Set[int]:
        codes: Set[int] = set()
        for kind, body in TOUNICODE_SECTION_PATTERN.findall(cmap_stream):
            tokens = [int(m.group(1), 16) if m.group(1) else None for m in TOUNICODE_TOKEN_PATTERN.finditer(body)]
            if kind == b"bfchar":
                codes.update(code for code, target in zip(tokens[0::2], tokens[1::2]) if target != REPLACEMENT_CHARACTER)
            else:
                for start, end, target in zip(tokens[0::3], tokens[1::3], tokens[2::3]):
                    if target != REPLACEMENT_CHARACTER:
                        codes.update(range(start, end + 1))
        return codes
    @classmethod
    def _map_unmapped_alternate_glyphs(cls, doc) -> int:
        added = 0
        seen = set()
        for page in doc:
            for xref, _, font_type, name, _, encoding, *_ in page.get_fonts(full=True):
                if xref in seen or font_type != "Type0" or not encoding.startswith("Identity"):
                    continue
                seen.add(xref)
                try:
                    kind, to_unicode = doc.xref_get_key(xref, "ToUnicode")
                    if kind != "xref":
                        continue
                    kind, descendants = doc.xref_get_key(xref, "DescendantFonts")
                    if kind == "xref":
                        descendants = doc.xref_object(int(descendants.split()[0]))
                    descendant = int(OBJECT_REFERENCE_PATTERN.search(descendants).group(1))
                    if (
                        doc.xref_get_key(descendant, "Subtype")[1] != "/CIDFontType2"
                        or doc.xref_get_key(descendant, "CIDToGIDMap")[1] not in ("null", "/Identity")
                    ):
                        continue
                    descriptor = int(doc.xref_get_key(descendant, "FontDescriptor")[1].split()[0])
                    font_file = int(doc.xref_get_key(descriptor, "FontFile2")[1].split()[0])
                    alternates = cls._alternate_glyph_unicodes(doc.xref_stream(font_file))
                    stream_xref = int(to_unicode.split()[0])
                    cmap_stream = doc.xref_stream(stream_xref)
                    mapped = cls._mapped_codes(cmap_stream)
                    missing = {gid: code_point for gid, code_point in alternates.items() if gid not in mapped}
                    end = cmap_stream.rfind(b"endcmap")
                    if not missing or end < 0:
                        continue
                    entries = "\n".join(
                        f"<{gid:04X}> <{chr(code_point).encode('utf-16-be').hex().upper()}>"
                        for gid, code_point in sorted(missing.items())
                    )
                    section = f"\n{len(missing)} beginbfchar\n{entries}\nendbfchar\n".encode("ascii")
                    doc.update_stream(stream_xref, cmap_stream[:end] + section + cmap_stream[end:])
                    added += len(missing)
                except Exception as e:
                    logger.debug(f"字型 {name} (xref={xref}) 的替代字形對應檢查失敗: {e}")
        return added
    @classmethod
    def _render_page_png(cls, page) -> bytes:
        zoom = cls.OCR_RENDER_DPI / 72.0
        width = max(page.rect.width, 1.0) * zoom
        height = max(page.rect.height, 1.0) * zoom
        if width * height > MAX_OCR_PIXELS:
            zoom *= math.sqrt(MAX_OCR_PIXELS / (width * height))
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        return pix.tobytes("png")
    @staticmethod
    def _image_coverage(page) -> float:
        area = page.rect.width * page.rect.height
        if area <= 0:
            return 0.0
        covered = 0.0
        for info in page.get_image_info():
            box = fitz.Rect(info["bbox"]) & page.rect
            if not box.is_empty:
                covered += box.width * box.height
        return min(1.0, covered / area)
    @classmethod
    def _is_scan_with_text_layer(cls, page, text: str) -> bool:
        return len("".join(text.split())) < OCR_SPARSE_PAGE_MAX_CHARS and cls._image_coverage(page) >= OCR_IMAGE_COVERAGE_RATIO
    @classmethod
    def _page_text(cls, page) -> str:
        text = page.get_text("text").strip()
        if text and not cls._is_garbled(text):
            return text
        blocks = page.get_text("blocks")
        joined = "\n".join(b[4].strip() for b in blocks if len(b) >= 5 and b[4].strip())
        return "" if cls._is_garbled(joined) else joined
    @classmethod
    def _ocr_page_sync(cls, ocr: PageOcr, img_bytes: bytes, page_num: int) -> Optional[str]:
        try:
            content = ocr(img_bytes).strip()
            if content:
                logger.info(f"第 {page_num} 頁 Vision OCR 辨識成功 ({len(content)} 字)")
                return content
            logger.warning(f"第 {page_num} 頁 Vision OCR 沒有回傳文字")
        except Exception as e:
            logger.warning(f"第 {page_num} 頁執行 Vision OCR 失敗: {type(e).__name__}: {e}")
        return None
    @classmethod
    def _ocr_images(cls, ocr: PageOcr, images: Dict[int, Path]) -> Dict[int, Optional[str]]:
        logger.info(f"正在對 {len(images)} 頁純圖檔/掃描頁面啟動 Vision OCR 並行辨識...")
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
            futures = {
                page_idx: executor.submit(lambda image, number: cls._ocr_page_sync(ocr, image.read_bytes(), number), image, page_idx + 1)
                for page_idx, image in images.items()
            }
            return {page_idx: future.result() for page_idx, future in futures.items()}
    @staticmethod
    def _page_image(directory: str, page_idx: int) -> Path:
        return Path(directory, f"{int(page_idx)}.png")
    @classmethod
    def extract_text_robust(cls, file_path: str, limits: ExtractionLimits, ocr: Optional[PageOcr]) -> str:
        text = cls.begin_extraction(file_path, limits, ocr)
        return text() if callable(text) else text
    @classmethod
    def begin_extraction(cls, file_path: str, limits: ExtractionLimits, ocr: Optional[PageOcr]) -> Union[str, Callable[[], str]]:
        image_dir = tempfile.TemporaryDirectory()
        try:
            pages = run_isolated(
                cls._read_pages, limits, InputFile(file_path), limits.max_ocr_pages, OutputDirectory(image_dir.name) if ocr is not None else None
            )
        except BaseException:
            image_dir.cleanup()
            raise
        if pages.images:
            return partial(cls._recognize_pages, pages, image_dir, ocr)
        image_dir.cleanup()
        return cls._document_text(pages, set())
    @classmethod
    def _recognize_pages(cls, pages: PdfPages, image_dir: tempfile.TemporaryDirectory, ocr: PageOcr) -> str:
        with image_dir:
            ocr_texts = cls._ocr_images(ocr, {page_idx: cls._page_image(image_dir.name, page_idx) for page_idx in pages.images})
        ocr_pages: Set[int] = set()
        for page_idx, ocr_text in ocr_texts.items():
            if ocr_text:
                pages.bodies[page_idx] = ocr_text
                ocr_pages.add(page_idx)
            elif pages.bodies[page_idx] is None:
                pages.placeholders[page_idx] = OCR_FAILED_PAGE.format(page=page_idx + 1)
        return cls._document_text(pages, ocr_pages)
    @classmethod
    def _document_text(cls, pages: PdfPages, ocr_pages: Set[int]) -> str:
        if not any(pages.bodies):
            raise DocumentRejected("PDF 文件中沒有可擷取的文字：每一頁都是圖片或無法辨識的文字，且 OCR 未設定或辨識失敗")
        full_text = cls._join_pages(pages.bodies, ocr_pages, pages.placeholders)
        logger.info(f"成功從 PDF 擷取 {len(pages.bodies)} 頁，共 {len(full_text)} 字元")
        return full_text
    @staticmethod
    def _join_pages(bodies: List[Optional[str]], ocr_pages: Set[int], placeholders: Dict[int, str]) -> str:
        parts = []
        for index, body in enumerate(bodies):
            marker = (OCR_PAGE_MARKER if index in ocr_pages else PAGE_MARKER).format(page=index + 1)
            if body:
                parts.append(f"{marker}\n{body}\n")
            elif index in placeholders:
                parts.append(f"{marker}\n{placeholders[index]}\n")
        return "\n".join(parts).strip()
    @classmethod
    def _read_pages(cls, file_path: str, max_ocr_pages: Optional[int], image_dir: Optional[str]) -> PdfPages:
        try:
            doc = fitz.open(file_path)
            if doc.is_encrypted and not doc.authenticate(""):
                doc.close()
                raise DocumentRejected("PDF 文件被密碼保護，無法讀取")
            mapped_glyphs = cls._map_unmapped_alternate_glyphs(doc)
            if mapped_glyphs > 0:
                logger.info(f"PDF 檔案 {os.path.basename(file_path)} 補上了 {mapped_glyphs} 個替代字形的 ToUnicode 對應")
            bodies: List[Optional[str]] = [None] * len(doc)
            placeholders: Dict[int, str] = {}
            images: List[int] = []
            ocr_jobs = []
            for page_idx in range(len(doc)):
                page = doc[page_idx]
                text = cls._page_text(page)
                if text and not cls._is_scan_with_text_layer(page, text):
                    bodies[page_idx] = text
                    continue
                if text:
                    bodies[page_idx] = text
                    logger.info(f"第 {page_idx + 1} 頁只有少量文字且大半是圖片，視為掃描頁加入 OCR 佇列")
                else:
                    placeholders[page_idx] = PAGE_WITHOUT_TEXT
                    logger.warning(f"第 {page_idx + 1} 頁文字為空或判定為亂碼，加入 OCR 佇列")
                ocr_jobs.append((page_idx, page))
            ocr_jobs.sort(key=lambda job: bodies[job[0]] is not None)
            if max_ocr_pages is not None and len(ocr_jobs) > max_ocr_pages:
                logger.warning(f"需要 OCR 的頁數 ({len(ocr_jobs)}) 超過上限 {max_ocr_pages}，其餘頁面略過")
                for page_idx, _ in ocr_jobs[max_ocr_pages:]:
                    if bodies[page_idx] is None:
                        placeholders[page_idx] = PAGE_NOT_OCRED
                ocr_jobs = ocr_jobs[:max_ocr_pages]
            if image_dir is not None:
                for page_idx, page in ocr_jobs:
                    try:
                        cls._page_image(image_dir, page_idx).write_bytes(cls._render_page_png(page))
                        images.append(page_idx)
                    except Exception as e:
                        logger.warning(f"第 {page_idx + 1} 頁點陣化失敗: {e}")
            doc.close()
            return PdfPages(bodies, placeholders, images)
        except DocumentRejected:
            raise
        except Exception as e:
            logger.warning(f"PyMuPDF 穩健讀取失敗 ({e})，啟動 pypdf 備援降級")
        with open(file_path, 'rb') as file:
            pdf_reader = PdfReader(file)
            if pdf_reader.is_encrypted:
                try:
                    decrypted = pdf_reader.decrypt("")
                except Exception:
                    decrypted = False
                if not decrypted:
                    raise DocumentRejected("PDF 文件被密碼保護，無法讀取")
            bodies = []
            for page in pdf_reader.pages:
                try:
                    bodies.append((page.extract_text() or "").strip() or None)
                except Exception:
                    bodies.append(None)
        if not any(bodies):
            raise DocumentRejected("PDF 文件中沒有可擷取的文字內容（可能是純圖檔掃描件）")
        return PdfPages(bodies, {}, [])