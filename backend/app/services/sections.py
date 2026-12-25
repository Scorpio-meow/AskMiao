import bisect
import re
from typing import List, Optional, Sequence, Tuple
from app.core.limits import MAX_SECTION_PATH_CHARS
CHINESE_NUMERAL = "一二三四五六七八九十百千零〇0-9"
MARKDOWN_HEADING_PATTERN = re.compile(r"^(#{1,6})\s+(?=\S)")
LAW_DIVISION_PATTERN = re.compile(rf"^第\s*[{CHINESE_NUMERAL}]+\s*([編章節])(?:\s+\S.*)?$")
LAW_ARTICLE_PATTERN = re.compile(
    rf"^第\s*[{CHINESE_NUMERAL}]+(?:\s*[-－]\s*[{CHINESE_NUMERAL}]+)?\s*條(?:之[{CHINESE_NUMERAL}]+)?(?=\s|$)"
)
LAW_DIVISION_LEVELS = {"編": 1, "章": 2, "節": 3}
LAW_ARTICLE_LEVEL = 7
SECTION_SEPARATOR = " > "
Heading = Tuple[int, str]
def parse_heading(line: str) -> Optional[Heading]:
    stripped = " ".join(line.split())
    if not stripped:
        return None
    markdown = MARKDOWN_HEADING_PATTERN.match(stripped)
    if markdown:
        title = stripped[markdown.end():]
        return len(markdown.group(1)), title.rstrip("#").rstrip() or title[0]
    division = LAW_DIVISION_PATTERN.match(stripped)
    if division:
        return LAW_DIVISION_LEVELS[division.group(1)], stripped
    article = LAW_ARTICLE_PATTERN.match(stripped)
    if article:
        return LAW_ARTICLE_LEVEL, article.group(0)
    return None
def format_path(titles: Sequence[str]) -> Optional[str]:
    if not titles:
        return None
    path = SECTION_SEPARATOR.join(titles)
    if len(path) > MAX_SECTION_PATH_CHARS:
        path = "…" + path[-(MAX_SECTION_PATH_CHARS - 1):]
    return path
class SectionTracker:
    def __init__(self):
        self.stack: List[Heading] = []
    def paths(self, text: str) -> Tuple[List[int], List[Optional[str]]]:
        offsets = [0]
        paths = [format_path([title for _, title in self.stack])]
        position = 0
        for line in text.splitlines(keepends=True):
            heading = parse_heading(line)
            if heading is not None:
                level = heading[0]
                while self.stack and self.stack[-1][0] >= level:
                    self.stack.pop()
                self.stack.append((level, heading[1][-(MAX_SECTION_PATH_CHARS + 1):]))
                offsets.append(position)
                paths.append(format_path([title for _, title in self.stack]))
            position += len(line)
        return offsets, paths
def path_at(offsets: List[int], paths: List[Optional[str]], offset: int) -> Optional[str]:
    return paths[bisect.bisect_right(offsets, offset) - 1]