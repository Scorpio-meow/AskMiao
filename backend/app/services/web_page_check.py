import re
from html import unescape
from itertools import chain, islice
from typing import Dict, Iterable, Iterator, List, Tuple
from app.core.limits import FILE_CHECK_ITEMS
HOST = r"""(?:(?:https?|wss?):)?//(?:[^\s"'`/\\?#<>)]{0,253}@)?+([\w.-]{1,253}+)"""
MARKUP = re.compile(r"<!--|<([a-z][a-z0-9:-]*+)", re.IGNORECASE)
TAG_REST = re.compile(r"""(?:[^"'>]++|"[^"]*+"|'[^']*+')*+>""")
ATTRIBUTE = re.compile(r"""(?<![^\s"'/])([^\s"'<>/=]++)\s*+=\s*+(?:"([^"]*+)"|'([^']*+)'|([^\s"'>]++))""")
RAW_TEXT_END = {tag: re.compile(rf"</{tag}(?=[\s/>])", re.IGNORECASE) for tag in ("script", "style", "title", "textarea")}
MARKUP_IN_STYLE = re.compile(r"</?(?:head|body|script|div)\b", re.IGNORECASE)
LOADING_ATTRIBUTES = {
    "script": ("src",), "link": ("href",), "img": ("src", "srcset"), "image": ("href", "xlink:href"), "source": ("src", "srcset"),
    "video": ("src", "poster"), "audio": ("src",), "iframe": ("src",), "embed": ("src",), "object": ("data",),
}
LOADED_LINK = re.compile(r"stylesheet|icon|preload", re.IGNORECASE)
SCRIPT_TYPES = ("", "module", "text/javascript", "application/javascript", "text/babel")
ADDRESS = re.compile(r"^\s*+" + HOST, re.IGNORECASE)
SOURCE_SET_ADDRESS = re.compile(r"(?:^|\s|[wx],)" + HOST, re.IGNORECASE)
LONG_CHARACTER_NUMBER = re.compile(r"&#\d{8,}+;?+")
QUOTED_ADDRESS = re.compile(r"""["']""" + HOST)
CSS_COMMENT = re.compile(r"/\*(?:[^*]++|\*(?!/))*+(?:\*/)?+")
CSS_ADDRESS = re.compile(r"""(?:\burl\(\s*+["']?+|@import\s++["'])""" + HOST, re.IGNORECASE)
SCRIPT_TOKEN = re.compile(
    r"""("(?:[^"\\\n]|\\.)*+"?+|'(?:[^'\\\n]|\\.)*+'?+|`(?:[^`\\]|\\.)*+`?+)|//[^\n]*+|/\*(?:[^*]++|\*(?!/))*+(?:\*/)?+"""
    r"""|(?<=[(,=:])\s{0,5}/(?![/*])(?:[^/\\\n\[]|\\.|\[(?:[^\]\\\n]|\\.){0,200}+\]){1,300}+/""", re.DOTALL
)
SCRIPT_ADDRESS = re.compile(
    r"""(?:\b(?:import|from)\s*+\(?+\s*+["'`]|\b(?:fetch|axios(?:\.\w++)?+)\(\s*+["'`]|\bsrc\s*+=\s*+\\?+["'`]?+|\burl\(\s*+["'`]?+)""" + HOST
)
SCRIPT_LOAD = re.compile(
    r"""(?:\.open\(\s{0,20}["'`]\w{1,10}["'`]\s{0,20},\s{0,20}|\bnew\s{1,20}(?:WebSocket|EventSource|(?:Shared)?Worker)\(\s{0,20}|\bimportScripts\(\s{0,20}"""
    r"""|\$\.(?:get|post|getJSON|getScript)\(\s{0,20}|\$\.ajax\([^()]{0,200}?\burl\s{0,20}:\s{0,20}|\bd3\.(?:csv|json|tsv|text|xml)\(\s{0,20}"""
    r"""|\bsetAttribute\(\s{0,20}["'`]src["'`]\s{0,20},\s{0,20}"""
    r"""|\b(?:src|image|img|avatar|photo|picture|thumb|thumbnail|cover|poster|banner)(?:_?(?:url|src))?["']?\s{0,20}(?:[:=]|\|\||\?\?)\s{0,20})["'`]""" + HOST,
    re.IGNORECASE,
)
SCRIPT_VARIABLE = re.compile(r"""\b(?:const|let|var)\s{1,20}([\w$]{1,100}+)\s{0,20}=\s{0,20}["'`]""" + HOST)
CONNECTION_ARGUMENT = re.compile(r"""(?:\b(?:fetch|axios(?:\.\w{1,20}+)?+|WebSocket|EventSource)|\.open|\$\.\w{1,20}+)\(([^()]{0,300}+)""")
SCRIPT_FILE = re.compile(
    r"""(?:\b(href|link|url)["']?\s{0,20}[:=]\s{0,20}\\?)?["'`]""" + HOST + r"""[^"'`\s<>]{0,500}\.(m?js|css|json|png|jpe?g|gif|webp|avif|svg|ico|woff2?|ttf|mp[34]|webm)\b""", re.IGNORECASE
)
DIALOG_CALL = re.compile(r"(?<![\w$.#])(?:(?:window|self|top|parent|globalThis)\.)?+(alert|confirm|prompt)\((?!(?:[^()]|\([^()]{0,100}\)){0,200}+\)\s{0,20}\{)")
OWN_DIALOG = re.compile(
    r"\bfunction\s{1,20}(alert|confirm|prompt)\b|(?<![\w$.-])(alert|confirm|prompt)\s{0,20}=\s{0,20}(?:async\b|function\b|\(|[\w$]{1,100}+\s{0,20}=>)"
    r"|\b(?:window|globalThis)\.(alert|confirm|prompt)\s{0,20}=(?!=)|\b(?:const|let|var)\s{0,20}\{[^{}]{0,200}?\b(alert|confirm|prompt)\b[^{}]{0,200}\}\s{0,20}="
)
STORAGE_USE = re.compile(
    r"\b(localStorage|sessionStorage|indexedDB)\s{0,20}(?:\?\.|[.\[])|=\s{0,20}(?:window\.)?(localStorage|sessionStorage|indexedDB)\s{0,20}[;,)\n]|\b(document\.cookie)\b"
)
PLAIN_STRING = re.compile(r"""`(?:[^`\\]|\\.)*+`?+|("(?:[^"\\\n]|\\.)*+"?+|'(?:[^'\\\n]|\\.)*+'?+)""", re.DOTALL)
INLINE_HANDLER = re.compile(r"\bon\w{1,30}\s{0,20}=", re.IGNORECASE)
IGNORED_SUBMIT = re.compile(
    r"""\baddEventListener\(\s{0,20}["'`]submit["'`]\s{0,20},\s{0,20}\(?([\w$]{1,100}+)\)?\s{0,20}=>\s{0,20}\{?\s{0,20}\1\.preventDefault\(\)\s{0,20};?\s{0,20}\}?\s{0,20}\)"""
)
NO_ACTION = re.compile(r"\s*+(?:(?:event|e)\.preventDefault\(\)\s*+;?+\s*+)?+(?:return\s++false\s*+;?+\s*+)?+")
SUBMIT_HANDLER = re.compile(r"""\baddEventListener\(\s*+["'`]submit["'`]|\bonsubmit\s{0,20}=""")
NAMESPACE_HOST = "www.w3.org"
def _elements(page: str) -> Iterator[Tuple[str, Dict[str, str], str, bool]]:
    position, never_closed, quotes_match = 0, set(), True
    while opened := MARKUP.search(page, position):
        if opened[1] is None:
            position = page.find("-->", opened.end() - 2) + 3
            if position < 3:
                yield "!--", {}, "", False
                return
            continue
        tag = opened[1].lower()
        rest = TAG_REST.match(page, opened.end()) if quotes_match else None
        quotes_match = rest is not None
        position = rest.end() if rest else page.find(">", opened.end()) + 1
        if not position:
            return
        attributes = {m[1].lower(): unescape(LONG_CHARACTER_NUMBER.sub("\ufffd", m[2] or m[3] or m[4] or "")) for m in ATTRIBUTE.finditer(page, opened.end(), position)}
        closing = RAW_TEXT_END[tag].search(page, position) if tag in RAW_TEXT_END and tag not in never_closed else None
        if closing:
            yield tag, attributes, page[position:closing.start()], True
            position = closing.end()
        elif tag in ("script", "style") or (tag in RAW_TEXT_END and tag not in never_closed and page[position - 2] != "/"):
            yield tag, attributes, page[position:], False
            return
        else:
            never_closed.add(tag)
            yield tag, attributes, "", True
def _hosts(matches: Iterable["re.Match[str]"]) -> Iterator[str]:
    return (match[1].lower() for match in matches if match[1].lower() != NAMESPACE_HOST)
def _script_hosts(code: str) -> Iterator[str]:
    used = " ".join(match[1] for match in CONNECTION_ARGUMENT.finditer(code))
    names = set(re.findall(r"[\w$]+", used))
    return chain(
        _hosts(SCRIPT_ADDRESS.finditer(code)),
        _hosts(SCRIPT_LOAD.finditer(code)),
        (match[2].lower() for match in SCRIPT_VARIABLE.finditer(code) if match[1] in names),
        (match[2].lower() for match in SCRIPT_FILE.finditer(code)
         if match[2].lower() != NAMESPACE_HOST and "{z}" not in match[0] and not (match[1] and match[3].lower() in ("js", "mjs", "json"))),
    )
def _without_plain_text(code: str) -> str:
    return PLAIN_STRING.sub(lambda text: text[0] if text[1] is None or INLINE_HANDLER.search(text[1]) else '""', code)
def blocked_in_preview(page: str) -> Dict[str, List[str]]:
    hosts: Dict[str, None] = {}
    unclosed: Dict[str, None] = {}
    scripts: List[str] = []
    for tag, attributes, body, closed in _elements(page):
        css = CSS_COMMENT.sub(" ", body) if tag == "style" else ""
        if not closed or MARKUP_IN_STYLE.search(css):
            unclosed[tag] = None
        if tag != "link" or LOADED_LINK.search(attributes.get("rel", "")):
            for name in LOADING_ATTRIBUTES.get(tag, ()):
                hosts.update(dict.fromkeys(_hosts((SOURCE_SET_ADDRESS if name == "srcset" else ADDRESS).finditer(attributes.get(name, "")))))
        styles = attributes.get("style", "") + css
        hosts.update(dict.fromkeys(_hosts(CSS_ADDRESS.finditer(styles))))
        handlers = [f"{name}={value}" if name == "onsubmit" else value for name, value in attributes.items() if name.startswith("on") and not NO_ACTION.fullmatch(value)]
        script_type = attributes.get("type", "").strip().lower()
        if tag == "script" and script_type in SCRIPT_TYPES:
            handlers.append(body)
        elif tag == "script" and script_type == "importmap":
            hosts.update(dict.fromkeys(_hosts(QUOTED_ADDRESS.finditer(body))))
        for code in handlers:
            code = SCRIPT_TOKEN.sub(lambda token: token[1] or " ", code)
            hosts.update(dict.fromkeys(_script_hosts(code)))
            scripts.append(code)
    code = "\n".join(scripts)
    plain = _without_plain_text(code)
    own_dialogs = {name for match in OWN_DIALOG.finditer(plain) for name in match.groups() if name}
    found = {
        "unclosed_tags": list(unclosed),
        "outside_hosts": list(islice(hosts, FILE_CHECK_ITEMS)),
        "browser_dialogs": sorted(set(DIALOG_CALL.findall(plain)) - own_dialogs),
        "browser_storage": sorted({match[1] or match[2] or match[3] for match in STORAGE_USE.finditer(plain)}),
        "form_submit": ["submit"] if SUBMIT_HANDLER.search(IGNORED_SUBMIT.sub(" ", code)) else [],
    }
    return {name: items for name, items in found.items() if items}