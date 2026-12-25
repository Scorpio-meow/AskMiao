import pytest
import yaml
from app.core import safe_yaml
PLAIN_DOCUMENT = """
name: 請假規定
count: 12
hex: 0x1F
octal: 0o17
legacy_octal: 017
negative: -3
grouped: 1_000
ratio: 1.5
exponent: 1.0e+3
infinite: .inf
enabled: yes
nothing: ~
day: 2026-12-24
moment: 2026-12-24T10:20:30Z
quoted: "1:30"
folded: >
  第一行
  第二行
items: [a, 2, {b: null}]
? complex key
: value
"""
def test_ordinary_documents_load_as_before():
    assert safe_yaml.load(PLAIN_DOCUMENT) == yaml.safe_load(PLAIN_DOCUMENT)
    assert safe_yaml.load_all("a: 1\n---\nb: 2\n") == [{"a": 1}, {"b": 2}]
@pytest.mark.parametrize("scalar", ["1:30", "12:30:45", "-1:1", "1:30.5", "1" + ":1" * 200])
def test_colon_separated_numbers_stay_text(scalar):
    assert safe_yaml.load(f"value: {scalar}") == {"value": scalar}
def test_aliases_are_refused_unless_allowed():
    text = "a: &shared {x: 1}\nb: *shared\n"
    with pytest.raises(safe_yaml.YamlAliasError):
        safe_yaml.load(text)
    with pytest.raises(safe_yaml.YamlAliasError):
        safe_yaml.load_all(text)
    assert safe_yaml.load(text, allow_aliases=True) == {"a": {"x": 1}, "b": {"x": 1}}
def test_merge_keys_are_ordinary_keys():
    assert safe_yaml.load("a:\n  <<: {x: 1}\n  y: 2\n") == {"a": {"<<": {"x": 1}, "y": 2}}
@pytest.mark.parametrize("text", [
    "a: !!int 1:1:1", "a: !!int ''", "a: !!bool zz", "a: !!timestamp zz", "a: !!python/tuple [1]", "%TAG ! tag:example.com,2026:\n---\na: 1", "[" * 3000, "a: 2026-13-45", "a: " + "9" * 5000,
])
def test_unsupported_content_is_a_yaml_error(text):
    with pytest.raises(yaml.YAMLError):
        safe_yaml.load(text)