import argparse
import ast
import json
import math
import re
import sys
import textwrap
from html import escape
from pathlib import Path
from urllib.parse import urljoin

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "site" / "index.html"
CHANGELOG = ROOT / "CHANGELOG.md"
VERSION_FILE = ROOT / "backend" / "app" / "__init__.py"
ENV_EXAMPLE = ROOT / "backend" / ".env.example"
SPLITTER_SOURCE = ROOT / "backend" / "app" / "rag" / "pipeline.py"
BM25_SOURCE = ROOT / "backend" / "app" / "rag" / "indices" / "bm25_store.py"
TOKENIZER_SOURCE = ROOT / "backend" / "app" / "rag" / "tokenizers.py"
RAG_SETTINGS_SLOT = '<script type="application/json" data-rag-settings></script>'
RELEASE_HEADING = re.compile(r"^## \[(\d+\.\d+\.\d+)\] - (\d{4}-\d{2}-\d{2})$", re.M)
RELEASE_ROW = re.compile(r"^\| \[(\d+\.\d+\.\d+)\]\(#[^)]*\) \| (\d{4}-\d{2}-\d{2}) \| (.+) \|$", re.M)
TOP_LEVEL_ITEM = re.compile(r"^- ", re.M)
TRACK_LINES_SLOT = '<svg class="startrack__lines" viewBox="0 0 1000 300" preserveAspectRatio="none" aria-hidden="true"></svg>'
TRACK_STARS_SLOT = '<fieldset class="startrack__stars"><legend class="sr-only">選一個版本，看它的重點</legend></fieldset>'
TRACK_LIST_SLOT = '<ol class="startrack__list" reversed data-startrack-list></ol>'
VERSION_LINE = re.compile(r'^__version__ = "([^"]+)"$', re.M)
ABSOLUTE_TAG = re.compile(r"<(?:link|meta)\b[^>]*\sdata-absolute\b[^>]*>")
URL_ATTRIBUTE = re.compile(r'\s(?:href|content)="([^"]*)"')
JSON_LD_OPEN = '<script type="application/ld+json" data-stamp>'
SCRIPT_CLOSE = "</script>"


def fail(message):
    sys.exit(f"stamp_site: {message}")


def latest_release(changelog):
    match = RELEASE_HEADING.search(changelog)
    if not match:
        fail("CHANGELOG 找不到「## [x.y.z] - YYYY-MM-DD」格式的版本標題")
    return match.group(1), match.group(2)


def absolutize(base, html):
    def replace(match):
        tag = match.group(0)
        attribute = URL_ATTRIBUTE.search(tag)
        if not attribute:
            fail(f"標記了 data-absolute 卻沒有 href 或 content：{tag}")
        absolute = urljoin(base, attribute.group(1))
        tag = tag[:attribute.start(1)] + absolute + tag[attribute.end(1):]
        return re.sub(r"\sdata-absolute\b", "", tag)

    html, count = ABSOLUTE_TAG.subn(replace, html)
    if not count:
        fail("頁面沒有任何 data-absolute 標記")
    return html, count


def fill_release(html, values):
    count = 0
    for key, value in values.items():
        slot = f'<span data-release="{key}"></span>'
        count += html.count(slot)
        html = html.replace(slot, f"<span>{value}</span>")
    if not count:
        fail('頁面沒有任何 <span data-release="…"></span> 標記')
    return html, count


def stamp_structured_data(base, html, version, date):
    start = html.find(JSON_LD_OPEN)
    end = html.find(SCRIPT_CLOSE, start) if start >= 0 else -1
    if end < 0:
        fail(f"頁面沒有 {JSON_LD_OPEN}")
    data = json.loads(html[start + len(JSON_LD_OPEN):end])
    for key in ("url", "image"):
        if key not in data:
            fail(f"結構化資料缺少 {key}")
        data[key] = urljoin(base, data[key])
    data["version"] = version
    data["dateModified"] = date
    body = textwrap.indent(json.dumps(data, ensure_ascii=False, indent=2), "  ")
    block = '<script type="application/ld+json">\n' + body + "\n  </script>"
    return html[:start] + block + html[end + len(SCRIPT_CLOSE):]


def releases(changelog):
    headings = list(RELEASE_HEADING.finditer(changelog))
    rows = RELEASE_ROW.findall(changelog)
    if [version for version, _, _ in rows] != [heading.group(1) for heading in headings]:
        fail("CHANGELOG 開頭總表的版本與「## [x.y.z] - YYYY-MM-DD」標題不一致")
    entries = []
    for index, (heading, (version, date, note)) in enumerate(zip(headings, rows)):
        if heading.group(2) != date:
            fail(f"{version} 的發行日期在總表是 {date}，標題是 {heading.group(2)}")
        end = headings[index + 1].start() if index + 1 < len(headings) else len(changelog)
        items = len(TOP_LEVEL_ITEM.findall(changelog, heading.end(), end))
        if not items:
            fail(f"{version} 的變更紀錄沒有任何項目")
        entries.append({"version": version, "date": date, "note": note, "items": items})
    if len(entries) < 2:
        fail("版本星軌至少要有兩個版本")
    return entries[::-1]


def note_html(text):
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", escape(text, quote=False))


def release_track(entries):
    last = len(entries) - 1
    majors = [int(entry["version"].split(".")[0]) for entry in entries]
    lowest, span = min(majors), max(majors) - min(majors)
    if not span:
        fail("版本星軌至少要跨兩個主版本")
    points, stars, infos = [], [], []
    for index, entry in enumerate(entries):
        version = entry["version"]
        x = 3 + index * 94 / last
        y = 82 - (majors[index] - lowest) * 60 / span + math.sin(index * 1.7) * 5
        r = 4 + math.sqrt(entry["items"]) * 1.55
        points.append((x, y))
        rid = "rel-" + version.replace(".", "-")
        latest = index == last
        is_major = version.endswith(".0.0")
        major_label = f'<span class="star__major" aria-hidden="true">{version.rsplit(".", 1)[0]}</span>' if is_major else ""
        stars.append(
            f'<label class="star{" star--major" if is_major else ""}" style="--x: {x:.2f}%; --y: {y:.2f}%; --r: {r:.1f}px; --i: {index}; --p: {index / last:.4f}">'
            f'<input type="radio" name="release" value="{rid}" aria-describedby="{rid}"{" checked" if latest else ""}>'
            f'<span class="star__dot" aria-hidden="true"></span><span class="sr-only">{version}</span>{major_label}</label>'
        )
        tag = '<span class="relinfo__tag">最新</span>' if latest else ""
        infos.append(
            f'<li class="relinfo" id="{rid}"><p class="relinfo__v"><span class="mono">{version}</span>{tag}</p>'
            f'<time datetime="{entry["date"]}">{entry["date"]}</time><p class="relinfo__note">{note_html(entry["note"])}</p>'
            f'<p class="relinfo__n">變更紀錄列了 {entry["items"]} 項</p></li>'
        )
    lines = [
        f'<line x1="{x1 * 10:.1f}" y1="{y1 * 3:.1f}" x2="{x2 * 10:.1f}" y2="{y2 * 3:.1f}" style="--p: {index / last:.4f}; transform-origin: {x1 * 10:.1f}px {y1 * 3:.1f}px" />'
        for index, ((x1, y1), (x2, y2)) in enumerate(zip(points, points[1:]))
    ]
    return "".join(lines), "".join(stars), "".join(reversed(infos))


def stamp_release_track(html, changelog):
    lines, stars, infos = release_track(releases(changelog))
    fills = {
        TRACK_LINES_SLOT: TRACK_LINES_SLOT.replace("</svg>", lines + "</svg>"),
        TRACK_STARS_SLOT: TRACK_STARS_SLOT.replace("</fieldset>", stars + "</fieldset>"),
        TRACK_LIST_SLOT: TRACK_LIST_SLOT.replace("</ol>", infos + "</ol>"),
    }
    for slot, filled in fills.items():
        if html.count(slot) != 1:
            fail(f"頁面要剛好有一個 {slot}")
        html = html.replace(slot, filled)
    return html


def env_example_int(text, key):
    match = re.search(rf"^{key}=(\d+)$", text, re.M)
    if not match:
        fail(f"{ENV_EXAMPLE.name} 找不到 {key}")
    return int(match.group(1))


def module_tree(path):
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def assigned_value(tree, name, source):
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == name for target in node.targets):
            return node.value
    fail(f"{source.name} 找不到 {name}")


def rag_settings():
    env = ENV_EXAMPLE.read_text(encoding="utf-8")
    splitter = next((node for node in ast.walk(module_tree(SPLITTER_SOURCE)) if isinstance(node, ast.FunctionDef) and node.name == "_create_text_splitter"), None)
    if splitter is None:
        fail(f"{SPLITTER_SOURCE.name} 找不到 _create_text_splitter")
    separators = ast.literal_eval(assigned_value(splitter, "separators", SPLITTER_SOURCE))
    ngram_fields = ast.literal_eval(assigned_value(module_tree(BM25_SOURCE), "HAN_NGRAM_FIELDS", BM25_SOURCE))
    han_run = assigned_value(module_tree(TOKENIZER_SOURCE), "HAN_RUN", TOKENIZER_SOURCE)
    if not (isinstance(han_run, ast.Call) and han_run.args and isinstance(han_run.args[0], ast.Constant)):
        fail(f"{TOKENIZER_SOURCE.name} 的 HAN_RUN 不是 re.compile(字串)")
    return {
        "chunkSize": env_example_int(env, "CHUNK_SIZE"),
        "chunkOverlap": env_example_int(env, "CHUNK_OVERLAP"),
        "separators": separators,
        "hanRun": han_run.args[0].value,
        "hanNgramSizes": sorted(ngram_fields.values()),
    }


def stamp_rag_settings(html):
    if html.count(RAG_SETTINGS_SLOT) != 1:
        fail(f"頁面要剛好有一個 {RAG_SETTINGS_SLOT}")
    payload = json.dumps(rag_settings(), ensure_ascii=False).replace("</", "<\\/")
    return html.replace(RAG_SETTINGS_SLOT, f'<script type="application/json" data-rag-settings>{payload}</script>')


def main():
    parser = argparse.ArgumentParser(description="部署前把版本、發行日期與絕對網址寫進介紹網站，並在 stdout 印出 GitHub Actions 的步驟輸出")
    parser.add_argument("--base-url", required=True)
    args = parser.parse_args()

    if not args.base_url.startswith("https://"):
        fail(f"base URL 必須是 https：{args.base_url}")
    base = args.base_url.rstrip("/") + "/"

    changelog = CHANGELOG.read_text(encoding="utf-8")
    version, date = latest_release(changelog)
    declared = VERSION_LINE.search(VERSION_FILE.read_text(encoding="utf-8"))
    if not declared:
        fail("backend/app/__init__.py 找不到 __version__")
    if declared.group(1) != version:
        fail(f"版本不一致：CHANGELOG 是 {version}，backend/app/__init__.py 是 {declared.group(1)}")

    html = PAGE.read_text(encoding="utf-8")
    html, absolute_count = absolutize(base, html)
    html, release_count = fill_release(html, {"version": version, "date": date})
    html = stamp_structured_data(base, html, version, date)
    html = stamp_rag_settings(html)
    html = stamp_release_track(html, changelog)
    PAGE.write_text(html, encoding="utf-8", newline="")

    print(f"version={version}")
    print(f"release_date={date}")
    print(f"{version}（{date}）：絕對網址 {absolute_count} 處、版本欄位 {release_count} 處、結構化資料 1 處、檢索設定 1 處、版本星軌 {len(releases(changelog))} 個版本", file=sys.stderr)


if __name__ == "__main__":
    main()