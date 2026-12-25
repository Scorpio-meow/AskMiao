import re
from typing import Dict, Iterable, List, Optional, Pattern, Tuple
from app.core.limits import MAX_QUERY_DATES
ROC_YEAR_OFFSET = 1911
DateValue = Tuple[int, int, Optional[int]]
DATE_START = r"(?<!\d)(?=\d{1,4}[-/年]\d)"
QUERY_DATE_PATTERNS = (
    (re.compile(r"(?<!\d)(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?!\d)"), 0),
    (re.compile(r"(?<!\d)(\d{4})年\s*(\d{1,2})月\s*(\d{1,2})日"), 0),
    (re.compile(r"民國\s*(\d{2,3})\s*年\s*(\d{1,2})月\s*(\d{1,2})日"), ROC_YEAR_OFFSET),
)
def date_forms(year: int, month: int, day: Optional[int]) -> List[str]:
    roc = year - ROC_YEAR_OFFSET
    if day is None:
        forms = [f"{year}-{month:02d}", f"{year}-{month}", f"{year}年{month}月", f"{year}年{month:02d}月", f"{year}/{month:02d}", f"{year}/{month}"]
        if roc > 0:
            forms += [f"{roc}年{month}月", f"{roc}年{month:02d}月", f"{roc}/{month:02d}", f"{roc}/{month}"]
    else:
        forms = [
            f"{year}-{month:02d}-{day:02d}", f"{year}-{month}-{day}", f"{year}年{month}月{day}日", f"{year}年{month:02d}月{day:02d}日",
            f"{year}/{month:02d}/{day:02d}", f"{year}/{month}/{day}",
        ]
        if roc > 0:
            forms += [f"{roc}年{month}月{day}日", f"{roc}年{month:02d}月{day:02d}日", f"{roc}/{month:02d}/{day:02d}", f"{roc}/{month}/{day}"]
    return list(dict.fromkeys(forms))
def forms_for(values: Iterable[DateValue]) -> List[str]:
    return list(dict.fromkeys(form for value in values for form in date_forms(*value)))
def date_alternation(forms: Iterable[str]) -> str:
    return "|".join(
        ("(?<!\\d)" if form[0].isdigit() else "") + re.escape(form) + ("(?!\\d)" if form[-1].isdigit() else "")
        for form in forms
    )
def date_pattern(forms: Iterable[str]) -> Pattern[str]:
    return re.compile(f"{DATE_START}(?:{date_alternation(forms)})")
def query_dates(query: str) -> List[DateValue]:
    values: Dict[DateValue, None] = {}
    for pattern, year_offset in QUERY_DATE_PATTERNS:
        for m in pattern.finditer(query):
            values[(int(m.group(1)) + year_offset, int(m.group(2)), int(m.group(3)))] = None
            if len(values) == MAX_QUERY_DATES:
                return list(values)
    return list(values)