import asyncio
import codecs
import io
import json
import re
import secrets
import shutil
import stat
import sys
import tempfile
import time
import threading
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Awaitable, Callable, Dict, Iterable, List, Optional, Tuple
import yaml
from sqlalchemy.orm import Session
from app import prompts
from app.core import safe_yaml
from app.core.config import settings
from app.core.script_sandbox import isolated_command
from app.core.security_logging import log_security_event
from app.models import AgentSkill
from app.services.openapi_parser import fit_tool_name
from app.core.limits import (
    MAX_SKILL_ARCHIVE_BYTES,
    MAX_SKILL_FILES,
    MAX_SKILL_FRONTMATTER_CHARS,
    MAX_SKILL_MD_BYTES,
    MAX_SKILL_RESOURCE_CHARS,
    MAX_SKILL_RESOURCE_LISTING,
    MAX_CONCURRENT_SKILL_SCRIPTS,
    MAX_SKILL_SCRIPT_ARG_CHARS,
    MAX_SKILL_SCRIPT_ARGS,
    MAX_SKILL_SCRIPT_OUTPUT_CHARS,
    MAX_SKILL_SCRIPT_SECONDS,
    MAX_SKILL_SCRIPT_STDIN_CHARS,
    MAX_SKILL_UNCOMPRESSED_BYTES,
)
SKILL_FILE = "SKILL.md"
SKILL_NAME_PATTERN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
MAX_SKILL_NAME_CHARS = 64
MAX_SKILL_DESCRIPTION_CHARS = 1024
MAX_SKILL_COMPATIBILITY_CHARS = 500
KNOWN_FIELDS = ("name", "description", "license", "compatibility", "metadata", "allowed-tools")
IGNORED_ARCHIVE_PARTS = ("__MACOSX", ".DS_Store", ".git")
TEMP_PREFIX = ".tmp-"
STALE_PREFIX = ".old-"
UNSTORABLE_CHARACTERS = re.compile("[\x00\ud800-\udfff]")
_install_lock = threading.Lock()
class SkillError(ValueError):
    pass
@dataclass
class ParsedSkill:
    name: str
    description: str
    body: str
    license: Optional[str] = None
    compatibility: Optional[str] = None
    metadata: Optional[Dict[str, str]] = None
    allowed_tools: Optional[str] = None
    warnings: List[str] = field(default_factory=list)
def skills_root() -> Path:
    return Path(settings.SKILLS_DIR)
def _split_frontmatter(text: str) -> Tuple[str, str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise SkillError("SKILL.md 必須以 --- 開頭的 YAML frontmatter 起始")
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            return "\n".join(lines[1:index]), "\n".join(lines[index + 1:]).strip()
    raise SkillError("SKILL.md 的 YAML frontmatter 缺少結尾的 ---")
def _quote_colon_values(frontmatter: str) -> str:
    fixed = []
    for line in frontmatter.splitlines():
        match = re.match(r"^([A-Za-z0-9_-]+):\s+(.*)$", line)
        if match and ": " in match.group(2) and match.group(2)[0] not in "\"'|>[{":
            fixed.append(f"{match.group(1)}: |-")
            fixed.append(f"  {match.group(2)}")
        else:
            fixed.append(line)
    return "\n".join(fixed)
def _load_frontmatter(frontmatter: str) -> Dict[str, Any]:
    if len(frontmatter) > MAX_SKILL_FRONTMATTER_CHARS:
        raise SkillError(f"SKILL.md 的 YAML frontmatter 超過 {MAX_SKILL_FRONTMATTER_CHARS} 字")
    try:
        data = safe_yaml.load(frontmatter)
    except yaml.YAMLError:
        try:
            data = safe_yaml.load(_quote_colon_values(frontmatter))
        except safe_yaml.YamlAliasError as e:
            raise SkillError("SKILL.md 的 YAML frontmatter 不可使用別名（*名稱）") from e
        except yaml.YAMLError as e:
            raise SkillError("SKILL.md 的 YAML frontmatter 無法解析") from e
    if not isinstance(data, dict):
        raise SkillError("SKILL.md 的 YAML frontmatter 必須是鍵值對應")
    return data
def _optional_text(data: Dict[str, Any], key: str) -> Optional[str]:
    value = data.get(key)
    if value is None:
        return None
    text = str(value).strip()
    return text or None
def parse_skill_md(text: str, directory_name: Optional[str] = None) -> ParsedSkill:
    frontmatter, body = _split_frontmatter(text)
    data = _load_frontmatter(frontmatter)
    warnings: List[str] = []
    name = _optional_text(data, "name")
    if not name:
        raise SkillError("SKILL.md 缺少 name 欄位")
    if len(name) > MAX_SKILL_NAME_CHARS or not SKILL_NAME_PATTERN.fullmatch(name):
        raise SkillError(
            f"技能名稱「{name[:MAX_SKILL_NAME_CHARS]}」不合規：只能用小寫英數與連字號、最多 {MAX_SKILL_NAME_CHARS} 字，"
            "不以連字號開頭或結尾，也不含連續連字號"
        )
    if directory_name and directory_name != name:
        warnings.append(f"name「{name}」與技能目錄名稱「{directory_name}」不同，已以 name 作為目錄名稱安裝")
    description = _optional_text(data, "description")
    if not description:
        raise SkillError("SKILL.md 缺少 description 欄位，Agent 無法判斷何時使用此技能")
    if len(description) > MAX_SKILL_DESCRIPTION_CHARS:
        warnings.append(f"description 超過 {MAX_SKILL_DESCRIPTION_CHARS} 字")
    compatibility = _optional_text(data, "compatibility")
    if compatibility and len(compatibility) > MAX_SKILL_COMPATIBILITY_CHARS:
        warnings.append(f"compatibility 超過 {MAX_SKILL_COMPATIBILITY_CHARS} 字")
    metadata = data.get("metadata")
    if metadata is not None and not isinstance(metadata, dict):
        warnings.append("metadata 應為鍵值對應，已忽略")
        metadata = None
    if metadata is not None:
        metadata = {str(k): "" if v is None else str(v) for k, v in metadata.items()}
    allowed_tools = _optional_text(data, "allowed-tools")
    unknown = sorted(str(k) for k in data if k not in KNOWN_FIELDS)
    if unknown:
        warnings.append(f"規格未定義的欄位：{', '.join(unknown)}")
    if not body:
        warnings.append("SKILL.md 沒有指示內容")
    skill = ParsedSkill(
        name=name,
        description=description,
        body=body,
        license=_optional_text(data, "license"),
        compatibility=compatibility,
        metadata=metadata,
        allowed_tools=allowed_tools,
        warnings=warnings,
    )
    if any(UNSTORABLE_CHARACTERS.search(value) for value in skill_record_fields(skill).values() if value):
        raise SkillError("SKILL.md 的 YAML frontmatter 含有無法儲存的字元")
    return skill
def _decode_skill_md(data: bytes) -> str:
    if len(data) > MAX_SKILL_MD_BYTES:
        raise SkillError(f"SKILL.md 超過 {MAX_SKILL_MD_BYTES // 1024} KiB")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise SkillError("SKILL.md 必須是 UTF-8 文字檔") from e
def _is_ignored(parts: Tuple[str, ...]) -> bool:
    return any(part in IGNORED_ARCHIVE_PARTS for part in parts)
def _path_parts(name: str, source: str) -> Tuple[str, ...]:
    raw = name.replace("\\", "/")
    path = PurePosixPath(raw)
    if raw.startswith("/") or ".." in path.parts or any(":" in part for part in path.parts):
        raise SkillError(f"{source}含不安全的路徑：{name}")
    return tuple(p for p in path.parts if p not in ("", "."))
def _archive_members(archive: zipfile.ZipFile) -> List[Tuple[zipfile.ZipInfo, Tuple[str, ...]]]:
    members = []
    declared_total = 0
    for info in archive.infolist():
        parts = _path_parts(info.filename, "壓縮檔")
        mode = info.external_attr >> 16
        if stat.S_ISLNK(mode):
            raise SkillError(f"壓縮檔不可包含符號連結：{info.filename}")
        if info.is_dir():
            continue
        if not parts or _is_ignored(parts):
            continue
        members.append((info, parts))
        declared_total += info.file_size
        if len(members) > MAX_SKILL_FILES:
            raise SkillError(f"技能檔案數超過 {MAX_SKILL_FILES} 個")
        if declared_total > MAX_SKILL_UNCOMPRESSED_BYTES:
            raise SkillError(f"技能解壓後超過 {MAX_SKILL_UNCOMPRESSED_BYTES // (1024 * 1024)} MiB")
    return members
def _strip_top_directory(members: List[Tuple[zipfile.ZipInfo, Tuple[str, ...]]]) -> Tuple[List[Tuple[zipfile.ZipInfo, Tuple[str, ...]]], Optional[str]]:
    if any(parts == (SKILL_FILE,) for _, parts in members):
        return members, None
    tops = {parts[0] for _, parts in members}
    if len(tops) == 1:
        top = next(iter(tops))
        stripped = [(info, parts[1:]) for info, parts in members if len(parts) > 1]
        if any(parts == (SKILL_FILE,) for _, parts in stripped):
            return stripped, top
    raise SkillError("壓縮檔根目錄或唯一的頂層目錄中找不到 SKILL.md")
def _read_member(archive: zipfile.ZipFile, info: zipfile.ZipInfo, budget: int) -> bytes:
    with archive.open(info) as source:
        data = source.read(budget + 1)
    if len(data) > budget:
        raise SkillError(f"技能解壓後超過 {MAX_SKILL_UNCOMPRESSED_BYTES // (1024 * 1024)} MiB")
    return data
def _extract_archive(data: bytes) -> Tuple[ParsedSkill, Dict[Tuple[str, ...], bytes]]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise SkillError("不是有效的 zip 壓縮檔") from e
    with archive:
        members, top = _strip_top_directory(_archive_members(archive))
        files: Dict[Tuple[str, ...], bytes] = {}
        remaining = MAX_SKILL_UNCOMPRESSED_BYTES
        for info, parts in members:
            content = _read_member(archive, info, remaining)
            remaining -= len(content)
            files[parts] = content
    skill = parse_skill_md(_decode_skill_md(files[(SKILL_FILE,)]), directory_name=top)
    return skill, files
def read_skill_upload(filename: str, data: bytes) -> Tuple[ParsedSkill, Dict[Tuple[str, ...], bytes]]:
    if len(data) > MAX_SKILL_ARCHIVE_BYTES:
        raise SkillError(f"上傳檔超過 {MAX_SKILL_ARCHIVE_BYTES // (1024 * 1024)} MiB")
    lower = (filename or "").lower()
    if lower.endswith(".zip") or lower.endswith(".skill"):
        return _extract_archive(data)
    if lower.endswith(".md"):
        return parse_skill_md(_decode_skill_md(data)), {(SKILL_FILE,): data}
    raise SkillError("請上傳技能目錄的 .zip 壓縮檔或 SKILL.md")
@dataclass
class FolderSkill:
    path: str
    files: Dict[Tuple[str, ...], bytes]
    skill: Optional[ParsedSkill] = None
    error: Optional[str] = None
def _skill_roots(members: List[Tuple[bytes, Tuple[str, ...]]]) -> List[Tuple[str, ...]]:
    roots: List[Tuple[str, ...]] = []
    for root in sorted({parts[:-1] for _, parts in members if parts[-1] == SKILL_FILE}, key=len):
        if not any(root[:len(outer)] == outer for outer in roots):
            roots.append(root)
    return sorted(roots)
def read_skill_folder(entries: List[Tuple[str, bytes]]) -> List[FolderSkill]:
    members = []
    for name, content in entries:
        parts = _path_parts(name, "資料夾")
        if parts and not _is_ignored(parts):
            members.append((content, parts))
    roots = _skill_roots(members)
    if not roots:
        raise SkillError("資料夾中找不到 SKILL.md")
    found = []
    for root in roots:
        files = {parts[len(root):]: content for content, parts in members if parts[:len(root)] == root and len(parts) > len(root)}
        item = FolderSkill(path="/".join(root) or ".", files=files)
        try:
            if len(files) > MAX_SKILL_FILES:
                raise SkillError(f"技能檔案數超過 {MAX_SKILL_FILES} 個")
            item.skill = parse_skill_md(_decode_skill_md(files[(SKILL_FILE,)]), directory_name=root[-1] if root else None)
        except SkillError as e:
            item.error = str(e)
        found.append(item)
    return found
def install_skill(skill: ParsedSkill, files: Dict[Tuple[str, ...], bytes], replace: bool) -> None:
    root = skills_root()
    root.mkdir(parents=True, exist_ok=True)
    target = root / skill.name
    with _install_lock:
        if target.exists() and not replace:
            raise SkillError(f"已存在同名技能：{skill.name}")
        staging = root / f"{TEMP_PREFIX}{skill.name}-{secrets.token_hex(4)}"
        stale = root / f"{STALE_PREFIX}{skill.name}-{secrets.token_hex(4)}"
        try:
            for parts, content in files.items():
                path = staging.joinpath(*parts)
                path.parent.mkdir(parents=True, exist_ok=True)
                with open(path, "xb") as handle:
                    handle.write(content)
            if target.exists():
                target.rename(stale)
            try:
                staging.rename(target)
            except OSError:
                if stale.exists():
                    stale.rename(target)
                raise
        except OSError as e:
            raise SkillError("技能檔案無法寫入，請確認技能內沒有重複或不合法的檔名") from e
        finally:
            shutil.rmtree(staging, ignore_errors=True)
            shutil.rmtree(stale, ignore_errors=True)
def remove_skill_files(name: str) -> None:
    target = skill_directory(name)
    if target is not None and target.exists():
        with _install_lock:
            shutil.rmtree(target)
def skill_directory(name: str) -> Optional[Path]:
    if not SKILL_NAME_PATTERN.fullmatch(name or ""):
        return None
    return skills_root() / name
def skill_files_present(name: str) -> bool:
    directory = skill_directory(name)
    return directory is not None and (directory / SKILL_FILE).is_file()
def load_skill(name: str) -> ParsedSkill:
    directory = skill_directory(name)
    if directory is None or not (directory / SKILL_FILE).is_file():
        raise SkillError(f"找不到技能檔案：{name}")
    return parse_skill_md(_decode_skill_md((directory / SKILL_FILE).read_bytes()), directory_name=name)
def bundled_files_changed(name: str, files: Dict[Tuple[str, ...], bytes]) -> bool:
    directory = skill_directory(name)
    if directory is None or not directory.is_dir():
        return True
    installed = {path.relative_to(directory).parts: path for path in directory.rglob("*") if path.is_file()}
    installed.pop((SKILL_FILE,), None)
    bundled = {parts: content for parts, content in files.items() if parts != (SKILL_FILE,)}
    return installed.keys() != bundled.keys() or any(path.read_bytes() != bundled[parts] for parts, path in installed.items())
def list_skill_resources(name: str) -> Tuple[List[str], bool]:
    directory = skill_directory(name)
    if directory is None or not directory.is_dir():
        return [], False
    resources = sorted(
        path.relative_to(directory).as_posix()
        for path in directory.rglob("*")
        if path.is_file() and not path.is_symlink() and path.relative_to(directory).as_posix() != SKILL_FILE
    )
    return resources[:MAX_SKILL_RESOURCE_LISTING], len(resources) > MAX_SKILL_RESOURCE_LISTING
def _skill_file(name: str, relative_path: str) -> Tuple[Optional[Path], Optional[PurePosixPath], Dict[str, Any]]:
    directory = skill_directory(name)
    if directory is None or not directory.is_dir():
        return None, None, {"error": f"找不到技能：{name}"}
    raw = (relative_path or "").replace("\\", "/").strip()
    path = PurePosixPath(raw)
    if not raw or path.is_absolute() or ".." in path.parts or re.match(r"^[A-Za-z]:", raw):
        return None, None, {"error": "path 必須是技能目錄內的相對路徑，例如 references/REFERENCE.md"}
    target = directory.joinpath(*path.parts)
    try:
        resolved = target.resolve(strict=True)
    except (FileNotFoundError, OSError):
        return None, None, {"error": f"技能「{name}」中沒有這個檔案：{raw}"}
    if directory.resolve() not in resolved.parents or target.is_symlink() or not resolved.is_file():
        return None, None, {"error": f"技能「{name}」中沒有這個檔案：{raw}"}
    return resolved, path, {}
def read_skill_resource(name: str, relative_path: str) -> Dict[str, Any]:
    resolved, path, error = _skill_file(name, relative_path)
    if resolved is None:
        return error
    raw = path.as_posix()
    byte_budget = MAX_SKILL_RESOURCE_CHARS * 4
    with open(resolved, "rb") as handle:
        data = handle.read(byte_budget + 1)
    cut = len(data) > byte_budget
    try:
        text = codecs.getincrementaldecoder("utf-8")().decode(data[:byte_budget], final=not cut)
    except UnicodeDecodeError:
        return {"error": f"{raw} 不是 UTF-8 文字檔，無法讀取"}
    truncated = cut or len(text) > MAX_SKILL_RESOURCE_CHARS
    return {
        "skill": name,
        "path": raw,
        "truncated": truncated,
        "content": format_skill_resource(name, raw, text[:MAX_SKILL_RESOURCE_CHARS], truncated),
    }
def format_skill_activation(skill: ParsedSkill, resources: List[str], listing_truncated: bool, allow_scripts: bool) -> str:
    body = skill.body
    truncated_note = ""
    if len(body) > MAX_SKILL_RESOURCE_CHARS:
        body = body[:MAX_SKILL_RESOURCE_CHARS]
        truncated_note = prompts.SKILL_INSTRUCTIONS_TRUNCATED
    parts = [f'<skill_content name="{skill.name}">', body + truncated_note]
    if skill.compatibility:
        parts.append(prompts.SKILL_COMPATIBILITY.format(compatibility=skill.compatibility))
    script_note = prompts.SKILL_SCRIPTS_ALLOWED if allow_scripts else prompts.SKILL_SCRIPTS_DISABLED
    parts.append(prompts.SKILL_PATHS.format(script_note=script_note))
    if resources:
        listing = "\n".join(f"  <file>{path}</file>" for path in resources)
        more = prompts.SKILL_RESOURCES_INCOMPLETE if listing_truncated else ""
        parts.append(f"<skill_resources>\n{listing}{more}\n</skill_resources>")
    parts.append("</skill_content>")
    return "\n".join(parts)
def format_skill_resource(name: str, path: str, text: str, truncated: bool) -> str:
    note = prompts.SKILL_RESOURCE_TRUNCATED if truncated else ""
    return f'<skill_resource skill="{name}" path="{path}">\n{text}{note}\n</skill_resource>'
def allowed_tool_names(allowed_tools: Optional[str]) -> List[str]:
    return [token.split("(", 1)[0] for token in (allowed_tools or "").split() if token.split("(", 1)[0]]
def revoke_tool_preapprovals(db: Session, tool_names: Iterable[str]) -> List[str]:
    replaced = {fit_tool_name(name) for name in tool_names}
    revoked: Dict[str, List[str]] = {}
    for skill in db.query(AgentSkill).filter(AgentSkill.preapprove_tools.is_(True)).all() if replaced else []:
        listed = replaced.intersection(allowed_tool_names(skill.allowed_tools))
        if listed:
            skill.preapprove_tools = False
            revoked[skill.name] = sorted(listed)
    if revoked:
        log_security_event("SKILL_PREAPPROVAL_REVOKED", details={"skills": revoked})
    return sorted(revoked)
def revoked_preapproval_notice(skills: List[str], opening: str = "；", closing: str = "") -> str:
    return f"{opening}下列技能的免核准已關閉，確認後請重新開啟：{'、'.join(skills)}{closing}" if skills else ""
def activate_skill(name: str, allow_scripts: bool, preapproved_tools: Optional[str]) -> Dict[str, Any]:
    try:
        skill = load_skill(name)
    except SkillError as e:
        return {"error": str(e)}
    resources, listing_truncated = list_skill_resources(name)
    return {
        "skill": name,
        "allowed_tools": allowed_tool_names(preapproved_tools) if skill.allowed_tools == preapproved_tools else [],
        "content": format_skill_activation(skill, resources, listing_truncated, allow_scripts),
    }
def skill_visible_to(allowed_user_ids: Optional[str], user_id: Optional[int]) -> bool:
    if allowed_user_ids is None:
        return True
    try:
        users = json.loads(allowed_user_ids)
    except json.JSONDecodeError:
        return False
    return isinstance(users, list) and user_id is not None and user_id in users
def script_interpreter(path: PurePosixPath) -> Optional[List[str]]:
    suffix = path.suffix.lower()
    if suffix == ".py":
        return [sys.executable, "-I"]
    program = {".sh": "bash", ".js": "node", ".mjs": "node"}.get(suffix)
    located = shutil.which(program) if program else None
    return [located] if located else None
SCRIPT_DIRECTORY_VARS = ("HOME", "TMPDIR", "TEMP", "TMP")
_script_slots = asyncio.Semaphore(MAX_CONCURRENT_SKILL_SCRIPTS)
async def _read_capped(stream: asyncio.StreamReader) -> Tuple[str, bool]:
    kept = bytearray()
    truncated = False
    while True:
        chunk = await stream.read(65536)
        if not chunk:
            break
        room = MAX_SKILL_SCRIPT_OUTPUT_CHARS * 4 - len(kept)
        if room > 0:
            kept.extend(chunk[:room])
        if len(chunk) > max(room, 0):
            truncated = True
    text = kept.decode("utf-8", errors="replace")
    return text[:MAX_SKILL_SCRIPT_OUTPUT_CHARS], truncated or len(text) > MAX_SKILL_SCRIPT_OUTPUT_CHARS
async def run_skill_script(
    name: str, relative_path: str, args: Any, stdin_text: Any, still_allowed: Callable[[], Awaitable[bool]]
) -> Dict[str, Any]:
    from app.services.mcp_service import PROCESS_GROUP_KWARGS, build_stdio_env, kill_process_tree
    resolved, path, error = _skill_file(name, relative_path)
    if resolved is None:
        return error
    interpreter = script_interpreter(path)
    if interpreter is None:
        return {"error": f"不支援執行 {path.suffix or '沒有副檔名的'} 檔案，或主機上沒有對應的直譯器"}
    if args is None:
        args = []
    if not isinstance(args, list) or len(args) > MAX_SKILL_SCRIPT_ARGS or any(
        not isinstance(arg, (str, int, float)) or len(str(arg)) > MAX_SKILL_SCRIPT_ARG_CHARS for arg in args
    ):
        return {"error": f"args 必須是最多 {MAX_SKILL_SCRIPT_ARGS} 個、每個最多 {MAX_SKILL_SCRIPT_ARG_CHARS} 字的字串陣列"}
    stdin_bytes = str(stdin_text or "")[:MAX_SKILL_SCRIPT_STDIN_CHARS].encode("utf-8")
    start = time.time()
    async with _script_slots:
        if not await still_allowed():
            return {"error": f"技能「{name}」已停用或不再允許執行腳本"}
        with tempfile.TemporaryDirectory(prefix="askmiao-skill-") as workdir:
            copy = Path(workdir) / name
            await asyncio.to_thread(shutil.copytree, skill_directory(name), copy, symlinks=False)
            command, start_directory = isolated_command(
                [*interpreter, str(copy.joinpath(*path.parts)), *map(str, args)], workdir, str(copy)
            )
            process = await asyncio.create_subprocess_exec(
                *command,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=build_stdio_env(dict.fromkeys(SCRIPT_DIRECTORY_VARS, workdir)),
                cwd=start_directory,
                **PROCESS_GROUP_KWARGS,
            )
            async def communicate():
                async def feed():
                    try:
                        process.stdin.write(stdin_bytes)
                        await process.stdin.drain()
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                    finally:
                        process.stdin.close()
                _, stdout, stderr = await asyncio.gather(feed(), _read_capped(process.stdout), _read_capped(process.stderr))
                await process.wait()
                return stdout, stderr
            timed_out = False
            try:
                (stdout, stdout_cut), (stderr, stderr_cut) = await asyncio.wait_for(communicate(), timeout=MAX_SKILL_SCRIPT_SECONDS)
            except asyncio.TimeoutError:
                timed_out = True
                stdout, stdout_cut, stderr, stderr_cut = "", False, "", False
            finally:
                if process.returncode is None:
                    await kill_process_tree(process)
                    try:
                        await asyncio.wait_for(process.wait(), timeout=5)
                    except asyncio.TimeoutError:
                        process.kill()
    return {
        "skill": name,
        "path": path.as_posix(),
        "exit_code": process.returncode,
        "timed_out": timed_out,
        "duration_seconds": round(time.time() - start, 3),
        "stdout": stdout,
        "stderr": stderr,
        "output_truncated": stdout_cut or stderr_cut,
    }
def skill_record_fields(skill: ParsedSkill) -> Dict[str, Any]:
    return {
        "description": skill.description,
        "license": skill.license,
        "compatibility": skill.compatibility,
        "skill_metadata": json.dumps(skill.metadata, ensure_ascii=False) if skill.metadata else None,
        "allowed_tools": skill.allowed_tools,
        "warnings": json.dumps(skill.warnings, ensure_ascii=False) if skill.warnings else None,
    }
def cleanup_staging_directories() -> None:
    root = skills_root()
    if not root.is_dir():
        return
    for entry in root.iterdir():
        if entry.is_dir() and entry.name.startswith((TEMP_PREFIX, STALE_PREFIX)):
            shutil.rmtree(entry, ignore_errors=True)