import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VERSION_FILE = ROOT / "backend" / "app" / "__init__.py"
CHANGELOGS = (ROOT / "CHANGELOG.md", ROOT / "CHANGELOG_en.md")
TAG = re.compile(r"v(\d+\.\d+\.\d+)")
VERSION_LINE = re.compile(r'^__version__ = "([^"]+)"$', re.M)
ANY_HEADING = re.compile(r"^## \[", re.M)


def fail(message):
    sys.exit(f"release_notes: {message}")


def section(path, version):
    text = path.read_text(encoding="utf-8")
    heading = re.search(rf"^## \[{re.escape(version)}\] - (\d{{4}}-\d{{2}}-\d{{2}})$", text, re.M)
    if not heading:
        fail(f"{path.name} 找不到「## [{version}] - YYYY-MM-DD」段落")
    following = ANY_HEADING.search(text, heading.end())
    body = text[heading.end():following.start() if following else len(text)].strip()
    if not body:
        fail(f"{path.name} 的 {version} 段落是空的")
    return heading.group(1), body


def main():
    parser = argparse.ArgumentParser(description="依版本標籤從 CHANGELOG 取出該版內容，印出 GitHub Release 的說明")
    parser.add_argument("tag")
    args = parser.parse_args()

    tag = TAG.fullmatch(args.tag)
    if not tag:
        fail(f"標籤要是 v年.月.序號 格式（例如 v2026.12.0）：{args.tag}")
    version = tag.group(1)
    declared = VERSION_LINE.search(VERSION_FILE.read_text(encoding="utf-8"))
    if not declared:
        fail("backend/app/__init__.py 找不到 __version__")
    if declared.group(1) != version:
        fail(f"版本不一致：標籤是 {version}，backend/app/__init__.py 是 {declared.group(1)}")

    (date, zh), (date_en, en) = (section(path, version) for path in CHANGELOGS)
    if date != date_en:
        fail(f"{version} 的發行日期在 CHANGELOG.md 是 {date}，在 CHANGELOG_en.md 是 {date_en}")
    sys.stdout.write(f"{zh}\n\n---\n\n## English\n\n{en}\n")


if __name__ == "__main__":
    main()