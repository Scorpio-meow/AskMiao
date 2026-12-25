import re
from re import _compiler, _constants, _parser
from typing import Any, Callable, Dict, List, Optional, Tuple
from app.core.limits import MAX_REGEX_CHARS, MAX_REGEX_STATES
CHARACTER_ITEMS = (_constants.LITERAL, _constants.NOT_LITERAL, _constants.ANY, _constants.IN)
REPEATS = (_constants.MAX_REPEAT, _constants.MIN_REPEAT)
CHARACTER, POSITION, SPLIT, JUMP, MATCH = range(5)
ITEM_COMPILE_WORK = 50
SET_COMPILE_WORK = 500
RANGE_CHARS_PER_WORK_STEP = 4
MAX_COMPILED_RANGE_CHARS = 65_536
class UnsupportedRegex(ValueError):
    pass
class RegexTooLarge(UnsupportedRegex):
    pass
def _compile_work(item: Tuple[Any, Any]) -> int:
    if item[0] is not _constants.IN:
        return ITEM_COMPILE_WORK
    widths = [value[1] - value[0] for kind, value in item[1] if kind is _constants.RANGE]
    return SET_COMPILE_WORK + sum(min(width, MAX_COMPILED_RANGE_CHARS) // RANGE_CHARS_PER_WORK_STEP for width in widths)
def _item_matcher(item: Tuple[Any, Any], flags: int) -> re.Pattern:
    state = _parser.State()
    state.flags = flags
    return _compiler.compile(_parser.SubPattern(state, [item]), flags)
class LinearRegex:
    def __init__(self, pattern: str, spend: Callable[[int], None], whole: bool = False):
        if len(pattern) > MAX_REGEX_CHARS:
            raise RegexTooLarge(f"正規表示式超過 {MAX_REGEX_CHARS} 個字元")
        self._program: List[Tuple[int, Any, Any]] = []
        self._matchers: Dict[int, Tuple[re.Pattern, Dict[str, bool]]] = {}
        self._spend = spend
        self._whole = whole
        spend(len(pattern))
        try:
            tree = _parser.parse(pattern)
            self._emit(tree, tree.state.flags)
        except (re.error, RecursionError, OverflowError) as e:
            raise UnsupportedRegex("正規表示式的語法錯誤或過於複雜") from e
        self._add(MATCH)
    def _add(self, kind: int, first: Any = None, second: Any = None) -> int:
        if len(self._program) >= MAX_REGEX_STATES:
            raise RegexTooLarge("正規表示式展開後過大")
        self._program.append((kind, first, second))
        return len(self._program) - 1
    def _matcher(self, item: Tuple[Any, Any], flags: int) -> Tuple[re.Pattern, Dict[str, bool]]:
        if id(item) not in self._matchers:
            self._spend(_compile_work(item))
            self._matchers[id(item)] = (_item_matcher(item, flags), {})
        return self._matchers[id(item)]
    def _emit(self, items: Any, flags: int) -> None:
        for item in items:
            self._spend(1)
            kind, value = item
            if kind in CHARACTER_ITEMS:
                self._add(CHARACTER, *self._matcher(item, flags))
            elif kind is _constants.AT:
                self._add(POSITION, *self._matcher(item, flags))
            elif kind is _constants.SUBPATTERN:
                self._emit(value[3], _compiler._combine_flags(flags, value[1], value[2]))
            elif kind is _constants.BRANCH:
                self._emit_branch(value[1], flags)
            elif kind in REPEATS:
                self._emit_repeat(*value, flags)
            else:
                raise UnsupportedRegex("正規表示式不支援回溯參照、環視與原子群組")
    def _emit_branch(self, options: List[Any], flags: int) -> None:
        jumps = []
        for option in options[:-1]:
            split = self._add(SPLIT)
            self._emit(option, flags)
            jumps.append(self._add(JUMP))
            self._program[split] = (SPLIT, split + 1, len(self._program))
        self._emit(options[-1], flags)
        for jump in jumps:
            self._program[jump] = (JUMP, len(self._program), None)
    def _emit_repeat(self, least: int, most: int, body: Any, flags: int) -> None:
        for _ in range(least):
            start = len(self._program)
            self._emit(body, flags)
            if len(self._program) == start:
                return
        if most is _constants.MAXREPEAT:
            split = self._add(SPLIT)
            self._emit(body, flags)
            self._add(JUMP, split)
            self._program[split] = (SPLIT, split + 1, len(self._program))
            return
        splits = []
        for _ in range(most - least):
            splits.append(self._add(SPLIT))
            self._emit(body, flags)
        for split in splits:
            self._program[split] = (SPLIT, split + 1, len(self._program))
    def matches(self, text: str) -> bool:
        waiting: List[int] = [0]
        for position in range(len(text) + 1):
            waiting_for_character, matched = self._reachable(waiting, text, position)
            if matched:
                return True
            if position == len(text):
                return False
            waiting = [] if self._whole else [0]
            character = text[position]
            for index in waiting_for_character:
                _, matcher, known = self._program[index]
                accepted: Optional[bool] = known.get(character)
                if accepted is None:
                    accepted = known[character] = matcher.match(character) is not None
                if accepted:
                    waiting.append(index + 1)
            if not waiting:
                return False
        return False
    def _reachable(self, waiting: List[int], text: str, position: int) -> Tuple[List[int], bool]:
        seen: Dict[int, None] = {}
        found: List[int] = []
        while waiting:
            index = waiting.pop()
            if index in seen:
                continue
            seen[index] = None
            kind, first, second = self._program[index]
            if kind == CHARACTER:
                found.append(index)
            elif kind == SPLIT:
                waiting += (first, second)
            elif kind == JUMP:
                waiting.append(first)
            elif kind == POSITION:
                if first.match(text, position) is not None:
                    waiting.append(index + 1)
            elif not self._whole or position == len(text):
                self._spend(len(seen))
                return found, True
        self._spend(len(seen))
        return found, False