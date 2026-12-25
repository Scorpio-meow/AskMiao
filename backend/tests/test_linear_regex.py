import random
import re
import pytest
from app.services import linear_regex
from app.services.linear_regex import LinearRegex, UnsupportedRegex
ATOMS = ["a", "b", "1", ".", "[ab]", "[^a]", r"\d", r"\w", r"\s", "^", "$", r"\b", "(?i:A)"]
def ignore(steps):
    return None
def random_pattern(source, depth):
    choice = source.random()
    if depth == 0 or choice < 0.35:
        return source.choice(ATOMS)
    if choice < 0.6:
        return random_pattern(source, depth - 1) + random_pattern(source, depth - 1)
    if choice < 0.8:
        return f"(?:{random_pattern(source, depth - 1)}|{random_pattern(source, depth - 1)})"
    return f"(?:{random_pattern(source, depth - 1)}){source.choice(['*', '+', '?', '{2}', '{1,3}', '{2,}', '*?'])}"
def test_results_match_the_standard_library():
    source = random.Random(20261224)
    for _ in range(1500):
        pattern = source.choice(["", "(?i)", "(?m)", "(?s)"]) + random_pattern(source, 3)
        text = "".join(source.choice("abA1 \n") for _ in range(source.randint(0, 7)))
        assert LinearRegex(pattern, ignore).matches(text) == bool(re.search(pattern, text)), (pattern, text)
        assert LinearRegex(pattern, ignore, whole=True).matches(text) == bool(re.fullmatch(pattern, text)), (pattern, text)
@pytest.mark.parametrize("pattern", ["^(a+)+$", "^(a|aa)*$", "^a*a*a*$"])
def test_work_grows_linearly_with_the_text(pattern):
    def steps(length):
        counted = []
        assert not LinearRegex(pattern, counted.append).matches("a" * length + "!")
        return sum(counted)
    assert steps(400) < 3 * steps(200)
@pytest.mark.parametrize("pattern", [r"(a)\1", "(?=a)a", "(?<!a)b", "(?>a)", "a*+", "(", "a" * 1001, "(?:(?:a{50}){50}){50}"])
def test_unsupported_patterns_are_refused(pattern):
    with pytest.raises(UnsupportedRegex):
        LinearRegex(pattern, ignore)
def test_a_repeated_set_is_compiled_once(monkeypatch):
    compiled = []
    original = linear_regex._item_matcher
    monkeypatch.setattr(linear_regex, "_item_matcher", lambda *args: compiled.append(args) or original(*args))
    assert LinearRegex("[a-c]{1000}", ignore, whole=True).matches("abca" * 250)
    assert len(compiled) == 1
def test_wide_ranges_are_charged_before_they_are_compiled(monkeypatch):
    compiled = []
    monkeypatch.setattr(linear_regex, "_item_matcher", lambda *args: compiled.append(args))
    def cost(pattern):
        spent = []
        LinearRegex(pattern, spent.append)
        return sum(spent)
    assert cost("[a-z]") < 1_000 < cost("(?i)[Ā-\uffff]") < cost("(?i)[Ā-\uffffā-\uffff]")
    def refuse(amount):
        if amount > 1_000:
            raise LookupError
    compiled.clear()
    with pytest.raises(LookupError):
        LinearRegex("[Ā-\uffff]", refuse)
    assert compiled == []
def test_repeated_empty_groups_are_charged_each_time():
    def cost(pattern):
        spent = []
        LinearRegex(pattern, spent.append)
        return sum(spent)
    assert cost("(?:a" + "()" * 50 + "){100}") - cost("(?:a){100}") > 5_000