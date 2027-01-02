import re
import unicodedata
from typing import Set
ID_NUMBER = re.compile(r"(?<![A-Za-z0-9])[A-Za-z][1289A-Da-d]\d{8}(?!\d)")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63}){1,8}")
PHONE = re.compile(r"(?<![A-Za-z0-9.])(?:\(?\+?886\)?[ -]?\(?0?|\(?0)(?:9\d{2}|[2-8]\d{0,2})\)?[ -]?\d{3,4}[ -]?\d{3,4}(?![A-Za-z0-9]|[.-]\d)")
CARD_NUMBER = re.compile(r"(?<![A-Za-z0-9.])\d(?:[ -]?\d){14,15}(?![A-Za-z0-9]|[.-]\d)")
PHONE_DIGITS = re.compile(r"09\d{8}|0(?!80)[2-8]\d{7,8}")
def _passes_card_check(digits: str) -> bool:
    doubled = (int(digit) * (2 if index % 2 else 1) for index, digit in enumerate(reversed(digits)))
    return sum(number - 9 if number > 9 else number for number in doubled) % 10 == 0
def personal_data(text: str) -> Set[str]:
    text = unicodedata.normalize("NFKC", text)
    found = {match.group().upper() for match in ID_NUMBER.finditer(text)} | {match.group().lower() for match in EMAIL.finditer(text)}
    for match in PHONE.finditer(text):
        digits = re.sub(r"^8860?", "0", re.sub(r"\D", "", match.group()))
        if PHONE_DIGITS.fullmatch(digits):
            found.add(digits)
    for match in CARD_NUMBER.finditer(text):
        digits = re.sub(r"\D", "", match.group())
        if _passes_card_check(digits):
            found.add(digits)
    return found