import math
import re
import unicodedata
from typing import Iterable, List, Sequence, Tuple
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.util import Pt
TITLE_SIZES = (44, 36, 32)
BODY_SIZES = (32, 28, 24)
LINE_HEIGHT = 1.2
PARAGRAPH_GAP = 0.24
SIDE_ROOM = Pt(42)
END_ROOM = Pt(8)
LINE_BREAK = re.compile(r"[\n\v]")
def _char_width(char: str) -> float:
    if unicodedata.east_asian_width(char) in "FW":
        return 1.0
    return 0.6 if char.isupper() or char.isdigit() else 0.45
def fits(shape, paragraphs: Iterable[Tuple[str, float]]) -> bool:
    width, height = (shape.width - SIDE_ROOM) / Pt(1), (shape.height - END_ROOM) / Pt(1)
    if width <= 0:
        return False
    needed = 0.0
    for text, size in paragraphs:
        lines = sum(max(1, math.ceil(sum(map(_char_width, line)) * size / width)) for line in LINE_BREAK.split(text))
        needed += size * (lines * LINE_HEIGHT + (PARAGRAPH_GAP if needed else 0))
    return needed <= height
def set_fitting_size(shape, sizes: Sequence[int]) -> None:
    paragraphs = shape.text_frame.paragraphs
    chosen = next((size for size in sizes if fits(shape, [(paragraph.text, size) for paragraph in paragraphs])), sizes[-1])
    for paragraph in paragraphs:
        for run in paragraph.runs:
            run.font.size = Pt(chosen)
def overflows(shape) -> bool:
    if not shape.has_text_frame or not shape.width or not shape.height:
        return False
    if shape.text_frame.auto_size in (MSO_AUTO_SIZE.SHAPE_TO_FIT_TEXT, MSO_AUTO_SIZE.TEXT_TO_FIT_SHAPE):
        return False
    paragraphs: List[Tuple[str, float]] = []
    for paragraph in shape.text_frame.paragraphs:
        if not paragraph.text.strip():
            continue
        sizes = [run.font.size.pt for run in paragraph.runs if run.font.size is not None]
        if not sizes:
            return False
        paragraphs.append((paragraph.text, max(sizes)))
    return bool(paragraphs) and not fits(shape, paragraphs)