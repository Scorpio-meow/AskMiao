import argparse
import ast
import json
import math
import re
import struct
import sys
import textwrap
from html import escape, unescape
from pathlib import Path
from urllib.parse import urljoin

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
PAGE = SITE / "index.html"
WATCH_PAGE = SITE / "film" / "index.html"
CHANGELOG = ROOT / "CHANGELOG.md"
VERSION_FILE = ROOT / "backend" / "app" / "__init__.py"
ENV_EXAMPLE = ROOT / "backend" / ".env.example"
SPLITTER_SOURCE = ROOT / "backend" / "app" / "rag" / "pipeline.py"
BM25_SOURCE = ROOT / "backend" / "app" / "rag" / "indices" / "bm25_store.py"
TOKENIZER_SOURCE = ROOT / "backend" / "app" / "rag" / "tokenizers.py"
RAG_SETTINGS_SLOT = '<script type="application/json" data-rag-settings></script>'
RELEASE_HEADING = re.compile(r"^## \[(\d+\.\d+\.\d+)\] - (\d{4}-\d{2}-\d{2})$", re.M)
TOP_LEVEL_ITEM = re.compile(r"^- ", re.M)
CATEGORY_HEADING = re.compile(r"^### .*\b(Added|Changed|Deprecated|Removed|Fixed|Security)\b.*$", re.M)
CATEGORY_LABELS = {"Added": "新增", "Changed": "變更", "Deprecated": "棄用", "Removed": "移除", "Fixed": "修正", "Security": "安全性"}
ITEM_TITLE = re.compile(r"^- \*\*(.+?)\*\*", re.M)
NOTE_TITLES = 3
TRACK_LINES_SLOT = '<svg class="startrack__lines" viewBox="0 0 1000 300" preserveAspectRatio="none" aria-hidden="true"></svg>'
TRACK_STARS_SLOT = '<fieldset class="startrack__stars"><legend class="sr-only">選一個版本，看它的重點</legend></fieldset>'
TRACK_LIST_SLOT = '<ol class="startrack__list" reversed data-startrack-list></ol>'
VERSION_LINE = re.compile(r'^__version__ = "([^"]+)"$', re.M)
ABSOLUTE_TAG = re.compile(r"<(?:link|meta)\b[^>]*\sdata-absolute\b[^>]*>")
URL_ATTRIBUTE = re.compile(r'\s(?:href|content)="([^"]*)"')
JSON_LD_OPEN = '<script type="application/ld+json" data-stamp>'
VIDEO_LD_OPEN = '<script type="application/ld+json" data-stamp-video>'
SCRIPT_CLOSE = "</script>"
VIDEO_TAG = re.compile(r"<video\b[^>]*>")
HOME_CHAPTER = re.compile(r'<button class="chapters__jump" type="button" data-chapter="(\d+)"><span class="mono">[^<]+</span>([^<]+)</button>')
WATCH_CHAPTER = re.compile(r'<a class="chapters__jump" href="\?t=(\d+)" data-chapter="\1"><span class="mono">[^<]+</span>([^<]+)</a>')
TRANSCRIPT_OPEN = '<details class="film__transcript"'
TRANSCRIPT_CLOSE = "</details>"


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


def rewrite_json_ld(html, opener, update):
    start = html.find(opener)
    end = html.find(SCRIPT_CLOSE, start) if start >= 0 else -1
    if end < 0:
        fail(f"頁面沒有 {opener}")
    data = update(json.loads(html[start + len(opener):end]))
    body = textwrap.indent(json.dumps(data, ensure_ascii=False, indent=2), "  ")
    block = '<script type="application/ld+json">\n' + body + "\n  </script>"
    return html[:start] + block + html[end + len(SCRIPT_CLOSE):]


def stamp_structured_data(base, html, version, date):
    def update(data):
        for key in ("url", "image"):
            if key not in data:
                fail(f"結構化資料缺少 {key}")
            data[key] = urljoin(base, data[key])
        data["version"] = version
        data["dateModified"] = date
        return data

    return rewrite_json_ld(html, JSON_LD_OPEN, update)


def page_attribute(html, name):
    values = re.findall(rf'\s{name}="([^"]+)"', html)
    if len(values) != 1:
        fail(f"頁面要剛好有一個 {name}，找到 {len(values)} 個")
    return values[0]


def mp4_boxes(data, start, end):
    while start + 8 <= end:
        size, kind = struct.unpack_from(">I4s", data, start)
        header = 8
        if size == 1:
            size = struct.unpack_from(">Q", data, start + 8)[0]
            header = 16
        elif size == 0:
            size = end - start
        if size < header:
            fail(f"MP4 的 {kind!r} 區塊大小不合理：{size}")
        yield kind, start + header, start + size
        start += size


def film_seconds(path):
    data = path.read_bytes()
    for kind, body, end in mp4_boxes(data, 0, len(data)):
        if kind != b"moov":
            continue
        for child, payload, _ in mp4_boxes(data, body, end):
            if child != b"mvhd":
                continue
            if data[payload] == 1:
                timescale, duration = struct.unpack_from(">IQ", data, payload + 20)
            else:
                timescale, duration = struct.unpack_from(">II", data, payload + 12)
            return duration / timescale
    fail(f"{path.name} 找不到 moov/mvhd，讀不到片長")


def page_base(base, page):
    folder = page.parent.relative_to(SITE).as_posix()
    return base if folder == "." else urljoin(base, folder + "/")


def site_file(page, relative):
    path = (page.parent / relative).resolve()
    if not path.is_relative_to(SITE.resolve()) or not path.is_file():
        fail(f"{page.relative_to(SITE)} 指向的 {relative} 不在 site/ 裡或不存在")
    return path


def chapter_marks(pattern, html, source):
    marks = [(int(seconds), unescape(label)) for seconds, label in pattern.findall(html)]
    if not marks or len(marks) != html.count('class="chapters__jump"'):
        fail(f"{source}的影片章節格式不對")
    return marks


def transcript(html, source):
    count = html.count(TRANSCRIPT_OPEN)
    if count != 1:
        fail(f"{source}要剛好有一份影片文字稿，找到 {count} 份")
    start = html.find(">", html.find(TRANSCRIPT_OPEN)) + 1
    end = html.find(TRANSCRIPT_CLOSE, start) if start else -1
    if end < 0:
        fail(f"{source}的影片文字稿沒有結尾的 {TRANSCRIPT_CLOSE}")
    return re.sub(r">\s+<", "><", html[start:end]).strip()


def iso_duration(total):
    return f"PT{total // 60}M{total % 60}S"


def stamp_watch_page(base, home):
    html = WATCH_PAGE.read_text(encoding="utf-8")
    watch_base = page_base(base, WATCH_PAGE)
    html, _ = absolutize(watch_base, html)
    videos = VIDEO_TAG.findall(html)
    if len(videos) != 1:
        fail(f"觀看頁要剛好有一個 <video>，找到 {len(videos)} 個")
    src = urljoin(watch_base, page_attribute(videos[0], "src"))
    poster = urljoin(watch_base, page_attribute(videos[0], "poster"))
    if (src, poster) != (urljoin(base, page_attribute(home, "data-film-src")), urljoin(base, page_attribute(home, "data-film-poster"))):
        fail("觀看頁與介紹頁的影片或封面不同")
    marks = chapter_marks(WATCH_CHAPTER, html, "觀看頁")
    if marks != chapter_marks(HOME_CHAPTER, home, "介紹頁"):
        fail("觀看頁與介紹頁的影片章節不一致")
    if transcript(html, "觀看頁") != transcript(home, "介紹頁"):
        fail("觀看頁與介紹頁的影片文字稿不一致")
    length = round(film_seconds(site_file(WATCH_PAGE, page_attribute(videos[0], "src"))))
    starts = [start for start, _ in marks]
    if starts != sorted(set(starts)) or starts[-1] >= length:
        fail(f"影片章節的時間要遞增、不重複，且在片長 {length} 秒之內：{starts}")
    clips = [
        {"@type": "Clip", "name": label, "startOffset": start, "endOffset": end, "url": f"{watch_base}?t={start}"}
        for (start, label), end in zip(marks, starts[1:] + [length])
    ]

    def update(data):
        for key in ("name", "description", "uploadDate"):
            if key not in data:
                fail(f"影片結構化資料缺少 {key}")
        data["contentUrl"] = src
        data["thumbnailUrl"] = poster
        data["duration"] = iso_duration(length)
        data["hasPart"] = clips
        return data

    WATCH_PAGE.write_text(rewrite_json_ld(html, VIDEO_LD_OPEN, update), encoding="utf-8", newline="")
    return len(clips)


def release_note(section):
    parts = CATEGORY_HEADING.split(section)
    groups = [(CATEGORY_LABELS[name], ITEM_TITLE.findall(body)) for name, body in zip(parts[1::2], parts[2::2])]
    ranked = sorted((rank, group) for group, (_, titles) in enumerate(groups) for rank in range(len(titles)))
    kept = [group for _, group in ranked[:NOTE_TITLES]]
    return "".join(f"{label}：{'；'.join(titles[:kept.count(group)])}。" for group, (label, titles) in enumerate(groups) if group in kept)


def releases(changelog):
    headings = list(RELEASE_HEADING.finditer(changelog))
    entries = []
    for index, heading in enumerate(headings):
        version, date = heading.groups()
        section = changelog[heading.end():headings[index + 1].start() if index + 1 < len(headings) else len(changelog)]
        items = len(TOP_LEVEL_ITEM.findall(section))
        note = release_note(section)
        if not note:
            fail(f"{version} 的變更紀錄沒有「- **標題**」格式的項目")
        entries.append({"version": version, "date": date, "note": note, "items": items})
    if len(entries) < 2:
        fail("版本星軌至少要有兩個版本")
    return entries[::-1]


def note_html(text):
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", escape(text, quote=False))


def release_track(entries):
    last = len(entries) - 1
    majors = [entry["version"].split(".")[0] for entry in entries]
    levels = {name: level for level, name in enumerate(dict.fromkeys(majors))}
    span = len(levels) - 1
    if not span:
        fail("版本星軌至少要跨兩個主版本或年份")
    points, stars, infos = [], [], []
    for index, entry in enumerate(entries):
        version = entry["version"]
        x = 3 + index * 94 / last
        y = 82 - levels[majors[index]] * 60 / span + math.sin(index * 1.7) * 5
        r = 4 + math.sqrt(entry["items"]) * 1.55
        points.append((x, y))
        rid = "rel-" + version.replace(".", "-")
        latest = index == last
        is_major = majors[index] not in majors[:index]
        is_year = len(majors[index]) == 4
        major_label = f'<span class="star__major" aria-hidden="true">{majors[index] if is_year else f"{majors[index]}.0"}</span>' if is_major else ""
        stars.append(
            f'<label class="star{" star--major" if is_major else ""}{" star--year" if is_major and is_year else ""}" style="--x: {x:.2f}%; --y: {y:.2f}%; --r: {r:.1f}px; --i: {index}; --p: {index / last:.4f}">'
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

    home = PAGE.read_text(encoding="utf-8")
    clip_count = stamp_watch_page(base, home)
    html, absolute_count = absolutize(base, home)
    html, release_count = fill_release(html, {"version": version, "date": date})
    html = stamp_structured_data(base, html, version, date)
    html = stamp_rag_settings(html)
    html = stamp_release_track(html, changelog)
    PAGE.write_text(html, encoding="utf-8", newline="")

    print(f"version={version}")
    print(f"release_date={date}")
    print(f"{version}（{date}）：絕對網址 {absolute_count} 處、版本欄位 {release_count} 處、結構化資料 1 處、檢索設定 1 處、版本星軌 {len(releases(changelog))} 個版本；觀看頁影片章節 {clip_count} 段", file=sys.stderr)


if __name__ == "__main__":
    main()