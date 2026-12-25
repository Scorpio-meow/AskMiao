import asyncio
import json
import logging
import threading
from typing import Any, Dict, List, Tuple
from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile as FormFile
from starlette.exceptions import HTTPException as FormParseError
from app.core.error_response import log_and_get_error_id
from app.core.jwt_auth import get_current_admin_user
from app.core.limits import MAX_SKILL_ARCHIVE_BYTES, MAX_SKILL_FOLDER_FILES, MAX_SKILL_UNCOMPRESSED_BYTES, MIB
from app.core.security_logging import log_security_event
from app.core.user_context import get_current_user_id
from app.models import AgentSkill, AgentSkillSettingsUpdate, User
from app.models.database import get_db
from app.services.agent_skills import (
    FolderSkill,
    ParsedSkill,
    SkillError,
    bundled_files_changed,
    install_skill,
    list_skill_resources,
    load_skill,
    read_skill_folder,
    read_skill_upload,
    remove_skill_files,
    skill_files_present,
    skill_record_fields,
    skill_visible_to,
)
logger = logging.getLogger(__name__)
router = APIRouter()
_skill_write_lock = threading.Lock()
SCRIPTS_DISABLED_NOTE = "。技能附的檔案有變動，已關閉腳本執行，確認內容後請到技能設定重新開啟"
def _json_or_none(value):
    if not value:
        return None
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return None
def _skill_response(skill: AgentSkill) -> Dict[str, Any]:
    return {
        "id": skill.id,
        "name": skill.name,
        "description": skill.description,
        "license": skill.license,
        "compatibility": skill.compatibility,
        "metadata": _json_or_none(skill.skill_metadata),
        "allowed_tools": skill.allowed_tools,
        "warnings": _json_or_none(skill.warnings) or [],
        "is_enabled": bool(skill.is_enabled),
        "allow_scripts": bool(skill.allow_scripts),
        "preapprove_tools": bool(skill.preapprove_tools),
        "allowed_user_ids": None if skill.allowed_user_ids is None else (_json_or_none(skill.allowed_user_ids) or []),
        "files_present": skill_files_present(skill.name),
        "created_at": skill.created_at,
        "updated_at": skill.updated_at,
    }
def _get_skill(db: Session, skill_id: int) -> AgentSkill:
    skill = db.query(AgentSkill).filter(AgentSkill.id == skill_id).first()
    if not skill:
        raise HTTPException(status_code=404, detail="找不到該技能")
    return skill
@router.get("/enabled")
def get_enabled_skills(db: Session = Depends(get_db), user_id: int = Depends(get_current_user_id)):
    skills = db.query(AgentSkill).filter(AgentSkill.is_enabled == True).order_by(AgentSkill.name).all()
    return {
        "status": "success",
        "skills": [
            {"name": s.name, "description": s.description}
            for s in skills
            if skill_files_present(s.name) and skill_visible_to(s.allowed_user_ids, user_id)
        ],
    }
@router.get("")
def get_all_skills(db: Session = Depends(get_db), current_user: dict = Depends(get_current_admin_user)):
    skills = db.query(AgentSkill).order_by(AgentSkill.name).all()
    return {"status": "success", "total": len(skills), "skills": [_skill_response(s) for s in skills]}
@router.get("/{skill_id}")
def get_skill_detail(skill_id: int, db: Session = Depends(get_db), current_user: dict = Depends(get_current_admin_user)):
    skill = _get_skill(db, skill_id)
    detail = _skill_response(skill)
    try:
        detail["body"] = load_skill(skill.name).body
    except SkillError as e:
        error_id = log_and_get_error_id(logger, f"讀取技能 {skill.name} 失敗", e, logging.WARNING)
        detail["body"] = None
        detail["load_error"] = f"無法讀取 SKILL.md，請重新上傳技能（錯誤代碼：{error_id}）"
    detail["resources"], detail["resources_truncated"] = list_skill_resources(skill.name)
    return {"status": "success", "skill": detail}
@router.post("/upload")
async def upload_skill(
    request: Request,
    file: UploadFile = File(...),
    replace: bool = Query(False),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user),
):
    data = await file.read(MAX_SKILL_ARCHIVE_BYTES + 1)
    try:
        parsed, files = await asyncio.to_thread(read_skill_upload, file.filename or "", data)
    except SkillError as e:
        raise HTTPException(status_code=400, detail=str(e))
    skill, replaced, scripts_disabled = await asyncio.to_thread(_install_and_record, request, parsed, files, replace, db, current_user)
    action = "更新" if replaced else "安裝"
    message = f"已{action}技能「{parsed.name}」" + (SCRIPTS_DISABLED_NOTE if scripts_disabled else "")
    return {"status": "success", "message": message, "skill": _skill_response(skill)}
@router.post("/upload-folder")
async def upload_skill_folder(
    request: Request,
    replace: bool = Query(False),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user),
):
    try:
        form = await request.form(max_files=MAX_SKILL_FOLDER_FILES)
    except FormParseError:
        raise HTTPException(status_code=400, detail=f"無法讀取上傳的資料夾，一次最多 {MAX_SKILL_FOLDER_FILES} 個檔案")
    entries = []
    remaining = MAX_SKILL_UNCOMPRESSED_BYTES
    try:
        for upload in form.getlist("files"):
            if not isinstance(upload, FormFile):
                continue
            data = await upload.read(remaining + 1)
            remaining -= len(data)
            if remaining < 0:
                raise HTTPException(status_code=400, detail=f"資料夾超過 {MAX_SKILL_UNCOMPRESSED_BYTES // MIB} MiB")
            entries.append((upload.filename or "", data))
    finally:
        await form.close()
    try:
        found = await asyncio.to_thread(read_skill_folder, entries)
    except SkillError as e:
        raise HTTPException(status_code=400, detail=str(e))
    installed, updated, skipped, scripts_disabled = await asyncio.to_thread(_install_folder_skills, request, found, replace, db, current_user)
    if not installed and not updated:
        detail = skipped[0]["reason"] if len(skipped) == 1 else "沒有安裝任何技能：" + "；".join(
            f"{entry['path']}：{entry['reason']}" for entry in skipped
        )
        raise HTTPException(status_code=409 if all(entry["conflict"] for entry in skipped) else 400, detail=detail)
    return {
        "status": "success",
        "message": _folder_message(installed, updated, skipped) + (SCRIPTS_DISABLED_NOTE if scripts_disabled else ""),
        "skills": [_skill_response(skill) for skill in installed + updated],
        "skipped": skipped,
    }
def _install_folder_skills(
    request: Request,
    found: List[FolderSkill],
    replace: bool,
    db: Session,
    current_user: dict,
) -> Tuple[List[AgentSkill], List[AgentSkill], List[Dict[str, Any]], bool]:
    installed: List[AgentSkill] = []
    updated: List[AgentSkill] = []
    skipped: List[Dict[str, Any]] = []
    names = set()
    any_scripts_disabled = False
    for item in found:
        try:
            if item.error:
                raise HTTPException(status_code=400, detail=item.error)
            if item.skill.name in names:
                raise HTTPException(status_code=400, detail=f"與資料夾中其他技能同名：{item.skill.name}")
            names.add(item.skill.name)
            skill, replaced, scripts_disabled = _install_and_record(request, item.skill, item.files, replace, db, current_user)
        except HTTPException as e:
            skipped.append({"path": item.path, "reason": e.detail, "conflict": e.status_code == 409})
            continue
        (updated if replaced else installed).append(skill)
        any_scripts_disabled = any_scripts_disabled or scripts_disabled
    return installed, updated, skipped, any_scripts_disabled
def _folder_message(installed: List[AgentSkill], updated: List[AgentSkill], skipped: List[Dict[str, Any]]) -> str:
    if len(installed) + len(updated) == 1 and not skipped:
        action = "更新" if updated else "安裝"
        return f"已{action}技能「{(installed + updated)[0].name}」"
    counts = [text for text in (f"安裝 {len(installed)} 個" if installed else "", f"更新 {len(updated)} 個" if updated else "") if text]
    message = f"已{'、'.join(counts)}技能"
    return f"{message}，略過 {len(skipped)} 個" if skipped else message
def _install_and_record(
    request: Request,
    parsed: ParsedSkill,
    files: Dict[Tuple[str, ...], bytes],
    replace: bool,
    db: Session,
    current_user: dict,
) -> Tuple[AgentSkill, bool, bool]:
    with _skill_write_lock:
        existing = db.query(AgentSkill).filter(AgentSkill.name == parsed.name).first()
        if existing and not replace:
            raise HTTPException(status_code=409, detail=f"已存在同名技能：{parsed.name}")
        fields = skill_record_fields(parsed)
        previous = {}
        scripts_disabled = False
        if existing:
            if existing.allowed_tools != fields["allowed_tools"]:
                fields["preapprove_tools"] = False
            if existing.allow_scripts and bundled_files_changed(parsed.name, files):
                fields["allow_scripts"] = False
                scripts_disabled = True
            previous = {key: getattr(existing, key) for key in fields}
            for key, value in fields.items():
                setattr(existing, key, value)
            skill = existing
        else:
            skill = AgentSkill(name=parsed.name, is_enabled=True, allow_scripts=False, preapprove_tools=False, created_by=current_user["user_id"], **fields)
            db.add(skill)
        db.commit()
        try:
            install_skill(parsed, files, replace=replace)
        except Exception as e:
            if existing:
                for key, value in previous.items():
                    setattr(existing, key, value)
            else:
                db.delete(skill)
            db.commit()
            if isinstance(e, SkillError):
                raise HTTPException(status_code=400, detail=str(e)) from e
            raise
        db.refresh(skill)
        log_security_event(
            "ADMIN_SKILL_INSTALLED",
            request=request,
            user_id=current_user["user_id"],
            details={"skill": parsed.name, "replaced": existing is not None, "files": len(files), "scripts_disabled": scripts_disabled},
        )
        return skill, existing is not None, scripts_disabled
@router.patch("/{skill_id}/toggle")
def toggle_skill(
    skill_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user),
):
    skill = _get_skill(db, skill_id)
    skill.is_enabled = not skill.is_enabled
    db.commit()
    db.refresh(skill)
    log_security_event(
        "ADMIN_SKILL_SETTINGS_UPDATED",
        request=request,
        user_id=current_user["user_id"],
        details={"skill": skill.name, "is_enabled": bool(skill.is_enabled)},
    )
    return {
        "status": "success",
        "is_enabled": skill.is_enabled,
        "message": f"技能已{'啟用' if skill.is_enabled else '停用'}",
    }
def _apply_skill_settings(db: Session, skill_id: int, settings_data: AgentSkillSettingsUpdate) -> AgentSkill:
    skill = _get_skill(db, skill_id)
    if settings_data.allow_scripts is not None:
        skill.allow_scripts = settings_data.allow_scripts
    if settings_data.preapprove_tools is not None:
        skill.preapprove_tools = settings_data.preapprove_tools
    if settings_data.allowed_user_ids is not None:
        user_ids = sorted(set(settings_data.allowed_user_ids))
        existing = {row.id for row in db.query(User.id).filter(User.id.in_(user_ids)).all()} if user_ids else set()
        missing = [user_id for user_id in user_ids if user_id not in existing]
        if missing:
            raise HTTPException(status_code=400, detail=f"找不到使用者：{', '.join(map(str, missing))}")
        skill.allowed_user_ids = json.dumps(user_ids) if user_ids else None
    db.commit()
    db.refresh(skill)
    return skill
@router.patch("/{skill_id}/settings")
def update_skill_settings(
    skill_id: int,
    settings_data: AgentSkillSettingsUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user),
):
    if not _skill_write_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="技能正在更新，請重新整理後再設定")
    try:
        skill = _apply_skill_settings(db, skill_id, settings_data)
    finally:
        _skill_write_lock.release()
    log_security_event(
        "ADMIN_SKILL_SETTINGS_UPDATED",
        request=request,
        user_id=current_user["user_id"],
        details={
            "skill": skill.name,
            "allow_scripts": bool(skill.allow_scripts),
            "preapprove_tools": bool(skill.preapprove_tools),
            "allowed_tools": skill.allowed_tools,
            "allowed_user_ids": _json_or_none(skill.allowed_user_ids),
        },
    )
    return {"status": "success", "message": "技能設定已更新", "skill": _skill_response(skill)}
@router.delete("/{skill_id}")
def delete_skill(
    skill_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user),
):
    with _skill_write_lock:
        skill = _get_skill(db, skill_id)
        name = skill.name
        db.delete(skill)
        db.commit()
        remove_skill_files(name)
    log_security_event("ADMIN_SKILL_DELETED", request=request, user_id=current_user["user_id"], details={"skill": name})
    return {"status": "success", "message": f"已刪除技能「{name}」"}