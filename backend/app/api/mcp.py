import asyncio
import json
import logging
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple
import html
import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session
from app.models.database import get_db
from app.models import (
    McpServer,
    McpServerCreate,
    McpServerUpdate,
    McpToolTestRequest,
    User,
)
from app.core.audit import changed_columns, column_values
from app.core.jwt_auth import get_current_admin_user
from app.core.limits import MAX_LOGGED_ARGUMENT_NAMES
from app.core.ssrf_protection import SSRFProtectionError
from app.services import mcp_oauth
from app.services.agent_skills import revoke_tool_preapprovals, revoked_preapproval_notice
from app.services.openapi_documents import url_origin
from app.services.mcp_service import McpHttpStatusError, McpInsufficientScopeError, McpManager, mcp_tool_definitions, possible_function_names
from app.core.security_logging import log_security_event
from app.core.error_response import SafeClientError, log_and_get_error_id, format_client_error
from app.core.tool_secrets import (
    SECRET_MASK,
    decrypt_for_display,
    decrypt_json,
    encrypt_json,
    is_any_key,
    is_secret_header,
    mask,
    merge_masked,
)
logger = logging.getLogger(__name__)
router = APIRouter()
MCP_SERVER_SECRET_COLUMNS = frozenset({"env_vars", "headers", "oauth_config", "oauth_tokens"})
def _log_server_updated(request: Request, current_user: dict, server: McpServer, changed: List[str]) -> None:
    log_security_event("ADMIN_MCP_SERVER_UPDATED", request=request, user_id=current_user["user_id"], details={
        "server_id": server.id, "server": server.name, "changed": changed,
        "is_enabled": bool(server.is_enabled), "requires_approval": bool(server.requires_approval),
    })
oauth_callback_router = APIRouter()
OAUTH_CLIENT_KEYS = ("client_id", "client_secret", "scope", "client_issuer")
CATALOG_COLUMNS = ("discovered_tools", "discovered_resources", "discovered_prompts")
DISCOVERY_COLUMNS = frozenset({*CATALOG_COLUMNS, "status", "last_error"})
COMPARED_TOOL_FIELDS = ("title", "description", "inputSchema")
COMPARED_RESOURCE_FIELDS = ("name", "description")
COMPARED_PROMPT_FIELDS = ("description", "arguments")
CATALOG_LABELS = {"tools": "工具", "resources": "resource ", "prompts": "prompt "}
LISTED_LABELS = {"resources": "resource", "prompts": "prompt"}
SERVER_CHANGED_MESSAGE = "MCP 伺服器的設定在處理期間已被變更或刪除，這次的結果沒有儲存，請重新整理清單後再試"
def _connection(server: McpServer) -> Tuple[Any, ...]:
    return server.transport_type, server.command or "", server.args or "[]", server.url or ""
def _updated_headers(server: McpServer, incoming: Optional[Dict[str, str]], moved: bool) -> Tuple[Dict[str, Any], List[str]]:
    stored, unreadable = decrypt_for_display(server.headers)
    if incoming is not None:
        if moved and SECRET_MASK in incoming.values():
            raise SafeClientError("伺服器的主機已變更，已儲存的標頭憑證不會送到新的主機，請重新輸入")
        return merge_masked(incoming, stored), []
    cleared = [name for name in stored or {} if moved and is_secret_header(name)]
    return {name: value for name, value in (stored or {}).items() if name not in cleared}, cleared + ["無法解密的標頭"] * (unreadable and moved)
def _reload_server(db: Session, server_id: int) -> Optional[McpServer]:
    return db.query(McpServer).filter(McpServer.id == server_id).populate_existing().first()
def _serialize_mcp_server(server: McpServer) -> Dict[str, Any]:
    fields = _server_fields(server, decrypt_json(server.env_vars), decrypt_json(server.headers))
    fields["oauth_authorized"] = bool(server.oauth_tokens)
    return fields
def _oauth_client_display(server: McpServer) -> Tuple[Optional[Dict[str, Any]], bool]:
    config, unreadable = decrypt_for_display(server.oauth_config)
    client = _admin_client(config)
    if not client:
        return None, unreadable
    return mask({key: client.get(key, "") for key in OAUTH_CLIENT_KEYS}, lambda key: key == "client_secret"), unreadable
def _admin_client(config: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not config or config.get("client_source") != "admin":
        return {}
    return {**config, "client_issuer": mcp_oauth.confirmed_issuer(config) or ""}
def _apply_oauth_client(server: McpServer, incoming: Dict[str, str]) -> None:
    config, unreadable = decrypt_for_display(server.oauth_config)
    admin_existing = _admin_client(config)
    if incoming.get("client_id") == admin_existing.get("client_id"):
        incoming = {"client_issuer": admin_existing.get("client_issuer"), **incoming}
    client = merge_masked({key: str(incoming.get(key) or "") for key in OAUTH_CLIENT_KEYS}, admin_existing)
    client["client_issuer"] = client.get("client_issuer", "").strip()
    if not client.get("client_id"):
        if admin_existing or unreadable:
            server.oauth_config = None
            server.oauth_tokens = None
        return
    if all(client.get(key, "") == admin_existing.get(key, "") for key in OAUTH_CLIENT_KEYS):
        return
    _set_admin_client(server, client)
def _set_admin_client(server: McpServer, client: Dict[str, str]) -> None:
    server.oauth_config = encrypt_json({
        **{key: client.get(key, "") for key in OAUTH_CLIENT_KEYS}, "client_source": "admin", "issuer_confirmed": bool(client.get("client_issuer")),
    })
    server.oauth_tokens = None
def _server_response(server: McpServer) -> Dict[str, Any]:
    env_vars, env_unreadable = decrypt_for_display(server.env_vars)
    headers, headers_unreadable = decrypt_for_display(server.headers)
    fields = _server_fields(server, mask(env_vars, is_any_key), mask(headers, is_secret_header))
    oauth_client, oauth_unreadable = _oauth_client_display(server)
    fields["oauth_client"] = oauth_client
    fields["oauth_authorized"] = bool(server.oauth_tokens)
    fields["credentials_unreadable"] = env_unreadable or headers_unreadable or oauth_unreadable
    return fields
def _server_fields(server: McpServer, env_vars: Optional[Dict[str, Any]], headers: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    args = []
    if server.args:
        try:
            args = json.loads(server.args)
        except Exception:
            args = [server.args]
    discovered_tools = _json_list(server.discovered_tools)
    return {
        "id": server.id,
        "name": server.name,
        "display_name": server.display_name,
        "description": server.description,
        "transport_type": server.transport_type,
        "command": server.command,
        "args": args,
        "env_vars": env_vars,
        "url": server.url,
        "headers": headers,
        "is_enabled": bool(server.is_enabled),
        "requires_approval": bool(server.requires_approval),
        "status": server.status,
        "last_error": server.last_error,
        "discovered_tools": discovered_tools,
        "discovered_resources": _json_list(server.discovered_resources),
        "discovered_prompts": _json_list(server.discovered_prompts),
        "protocol_version": server.protocol_version,
        "timeout": server.timeout or 30,
        "created_at": server.created_at,
        "updated_at": server.updated_at,
    }
def _json_list(value: Optional[str]) -> List[Any]:
    if not value:
        return []
    try:
        parsed = json.loads(value)
    except Exception:
        return []
    return parsed if isinstance(parsed, list) else []
def _catalog_changes(stored: Optional[str], items: List[Dict[str, Any]], id_key: str, compared: Tuple[str, ...]) -> Dict[str, List[Any]]:
    after = {item[id_key]: item for item in items}
    before = after if stored is None else {item[id_key]: item for item in _json_list(stored) if isinstance(item, dict) and id_key in item}
    changed = []
    for name, item in after.items():
        fields = [key for key in compared if name in before and before[name].get(key) != item.get(key)]
        if fields:
            changed.append({
                id_key: name,
                "before": {key: before[name].get(key) for key in fields},
                "after": {key: item.get(key) for key in fields},
            })
    return {
        "added": [name for name in after if name not in before],
        "removed": [name for name in before if name not in after],
        "changed": changed,
    }
def _store_discovery(
    db: Session, server: McpServer, tools: List[Dict[str, Any]], init_info: Dict[str, Any], catalog: Dict[str, Any]
) -> Tuple[Dict[str, Dict[str, List[Any]]], bool, List[str]]:
    resources = _json_list(server.discovered_resources) if catalog["resources"] is None else catalog["resources"]
    prompts = _json_list(server.discovered_prompts) if catalog["prompts"] is None else catalog["prompts"]
    changes = {
        "tools": _catalog_changes(server.discovered_tools, tools, "name", COMPARED_TOOL_FIELDS),
        "resources": _catalog_changes(server.discovered_resources, resources, "uri", COMPARED_RESOURCE_FIELDS),
        "prompts": _catalog_changes(server.discovered_prompts, prompts, "name", COMPARED_PROMPT_FIELDS),
    }
    first_discovery = server.discovered_tools is None
    replaced = [tool["name"] for tool in tools] if first_discovery else changes["tools"]["added"] + [tool["name"] for tool in changes["tools"]["changed"]]
    revoked = revoke_tool_preapprovals(db, [name for tool_name in replaced for name in possible_function_names(server.name, tool_name)])
    approval_reset = not server.requires_approval and any(kind["added"] or kind["changed"] for kind in changes.values())
    if approval_reset:
        server.requires_approval = True
    server.protocol_version = init_info.get("protocolVersion")
    server.discovered_tools = json.dumps(tools, ensure_ascii=False)
    server.discovered_resources = json.dumps(resources, ensure_ascii=False)
    server.discovered_prompts = json.dumps(prompts, ensure_ascii=False)
    server.status = "connected"
    server.last_error = None
    return changes, approval_reset, revoked
def _forget_connection_state(server: McpServer) -> None:
    server.protocol_version = None
    for column in CATALOG_COLUMNS:
        if getattr(server, column) is not None:
            setattr(server, column, "[]")
    server.status = "disconnected"
    server.last_error = None
    McpManager.forget_negotiated_version(server.id)
def _require_same_connection(db: Session, server_id: int, connection: Tuple[Any, ...]) -> McpServer:
    server = _reload_server(db, server_id)
    if server is None or _connection(server) != connection:
        raise HTTPException(status_code=409, detail=SERVER_CHANGED_MESSAGE)
    return server
def _incomplete_notice(catalog: Dict[str, Any]) -> str:
    skipped = catalog.get("skipped_tools", 0)
    notice = f"；另有 {skipped} 項工具因超過上限或定義不合規則而略過" if skipped else ""
    missing = "、".join(label for kind, label in LISTED_LABELS.items() if catalog[kind] is None)
    return notice + (f"；這次沒有取得 {missing} 清單，這部分維持原樣" if missing else "")
async def _omitted_notice(db: Session) -> str:
    servers = db.query(McpServer).order_by(McpServer.id).all()
    _, omitted = await asyncio.to_thread(mcp_tool_definitions, servers)
    if not omitted:
        return ""
    counts = Counter(item.server.id for item in omitted)
    listed = "、".join(f"「{server.display_name}」{counts[server.id]} 項" for server in servers if server.id in counts)
    return f"；所有伺服器的工具定義合計超過上限，以下工具要由模型搜尋後才會使用：{listed}"
OAUTH_REQUIRED_MESSAGE = "MCP 伺服器要求 OAuth 授權，請按「OAuth 授權」完成登入後再重新探索"
OAUTH_SCOPE_MESSAGE = "MCP 伺服器要求額外的 OAuth 權限，請按「OAuth 授權」重新授權後再重新探索"
def _discovery_error_message(e: Exception, error_id: str) -> str:
    if isinstance(e, McpHttpStatusError) and e.status_code == 401:
        return f"{OAUTH_REQUIRED_MESSAGE}（錯誤代碼：{error_id}）"
    if isinstance(e, McpInsufficientScopeError):
        return f"{OAUTH_SCOPE_MESSAGE}（錯誤代碼：{error_id}）"
    return format_client_error(error_id)
def _format_ssrf_rejection(error_id: str) -> str:
    return (
        "SSRF 防護拒絕連線：網址或其轉址目標未通過安全檢查，完整原因記錄於伺服器日誌；"
        f"本機的 MCP 伺服器請改用 stdio 傳輸（錯誤代碼：{error_id}）"
    )
@router.get("/presets")
async def get_preset_servers(current_user: dict = Depends(get_current_admin_user)):
    return {
        "status": "success",
        "presets": McpManager.get_preset_servers()
    }
@router.get("/servers")
async def get_all_servers(
    is_enabled: Optional[bool] = Query(None),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    query = db.query(McpServer)
    if is_enabled is not None:
        query = query.filter(McpServer.is_enabled == is_enabled)
    servers = query.order_by(McpServer.id.desc()).all()
    return {
        "status": "success",
        "total": len(servers),
        "servers": [_server_response(s) for s in servers]
    }
@router.post("/servers")
async def create_server(
    server_data: McpServerCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    clean_name = server_data.name.strip().lower()
    existing = db.query(McpServer).filter(McpServer.name == clean_name).first()
    if existing:
        raise HTTPException(status_code=400, detail=f"已存在同名 MCP 伺服器: {clean_name}")
    new_server = McpServer(
        name=clean_name,
        display_name=server_data.display_name,
        description=server_data.description,
        transport_type=server_data.transport_type or "stdio",
        command=server_data.command,
        args=json.dumps(server_data.args, ensure_ascii=False) if server_data.args else None,
        env_vars=encrypt_json(server_data.env_vars),
        url=server_data.url,
        headers=encrypt_json(server_data.headers),
        is_enabled=server_data.is_enabled if server_data.is_enabled is not None else True,
        requires_approval=server_data.requires_approval if server_data.requires_approval is not None else True,
        timeout=server_data.timeout or 30,
        status="disconnected",
        created_by=current_user["user_id"]
    )
    if server_data.oauth_client:
        _apply_oauth_client(new_server, server_data.oauth_client)
    db.add(new_server)
    db.commit()
    db.refresh(new_server)
    log_security_event("ADMIN_MCP_SERVER_CREATED", request=request, user_id=current_user["user_id"], details={
        "server_id": new_server.id, "server": new_server.name, "transport_type": new_server.transport_type,
        "is_enabled": bool(new_server.is_enabled), "requires_approval": bool(new_server.requires_approval),
    })
    server_id, connection = new_server.id, _connection(new_server)
    discovered = None
    try:
        discovered = await McpManager.discover_server_tools(_serialize_mcp_server(new_server))
    except SSRFProtectionError as e:
        error_id = log_and_get_error_id(logger, "MCP 伺服器網址被 SSRF 防護拒絕", e, logging.WARNING)
        last_error = _format_ssrf_rejection(error_id)
    except Exception as e:
        error_id = log_and_get_error_id(logger, "初次探索 MCP 工具失敗", e, logging.WARNING)
        last_error = _discovery_error_message(e, error_id)
    new_server = _require_same_connection(db, server_id, connection)
    message = "MCP 伺服器建立成功"
    if discovered is not None:
        _, _, revoked = _store_discovery(db, new_server, *discovered)
    else:
        new_server.status = "error"
        new_server.last_error = last_error
    db.commit()
    if discovered is not None:
        message += _incomplete_notice(discovered[2]) + revoked_preapproval_notice(revoked) + await _omitted_notice(db)
    db.refresh(new_server)
    return {
        "status": "success",
        "message": message,
        "server": _server_response(new_server)
    }
@router.get("/servers/{server_id}")
async def get_server_detail(
    server_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    server = db.query(McpServer).filter(McpServer.id == server_id).first()
    if not server:
        raise HTTPException(status_code=404, detail="找不到該 MCP 伺服器")
    return {
        "status": "success",
        "server": _server_response(server)
    }
@router.put("/servers/{server_id}")
async def update_server(
    server_id: int,
    server_data: McpServerUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    server = db.query(McpServer).filter(McpServer.id == server_id).first()
    if not server:
        raise HTTPException(status_code=404, detail="找不到該 MCP 伺服器")
    before = column_values(server, MCP_SERVER_SECRET_COLUMNS)
    if server_data.display_name is not None:
        server.display_name = server_data.display_name
    if server_data.description is not None:
        server.description = server_data.description
    connection = _connection(server)
    authorization = (server.url, server.oauth_config)
    if server_data.transport_type is not None:
        server.transport_type = server_data.transport_type
    if server_data.command is not None:
        server.command = server_data.command
    if server_data.args is not None:
        server.args = json.dumps(server_data.args, ensure_ascii=False) if server_data.args else None
    try:
        if server_data.env_vars is not None:
            server.env_vars = encrypt_json(merge_masked(server_data.env_vars, decrypt_for_display(server.env_vars)[0]))
        moved = server_data.url is not None and url_origin(server_data.url) != url_origin(server.url)
        headers, cleared_headers = _updated_headers(server, server_data.headers, moved)
        if server_data.headers is not None or moved:
            server.headers = encrypt_json(headers)
    except SafeClientError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if server_data.url is not None and server_data.url != server.url:
        server.url = server_data.url
        stored_client = _admin_client(decrypt_for_display(server.oauth_config)[0])
        if stored_client:
            _set_admin_client(server, stored_client)
        else:
            server.oauth_config = None
            server.oauth_tokens = None
    try:
        if server_data.oauth_client is not None:
            _apply_oauth_client(server, server_data.oauth_client)
    except SafeClientError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if _connection(server) != connection:
        _forget_connection_state(server)
    if server_data.is_enabled is not None:
        server.is_enabled = server_data.is_enabled
    if server_data.requires_approval is not None:
        server.requires_approval = server_data.requires_approval
    if server_data.timeout is not None:
        server.timeout = server_data.timeout
    if (server.url, server.oauth_config) != authorization:
        mcp_oauth.drop_pending(server.id)
    db.commit()
    db.refresh(server)
    changed = [column for column in changed_columns(before, server, MCP_SERVER_SECRET_COLUMNS) if column not in DISCOVERY_COLUMNS]
    if changed:
        _log_server_updated(request, current_user, server, changed)
    return {
        "status": "success",
        "message": "MCP 伺服器設定更新成功" + (
            f"。主機已變更，下列標頭的憑證已清除，請重新輸入：{'、'.join(cleared_headers)}" if cleared_headers else ""
        ),
        "server": _server_response(server)
    }
@router.delete("/servers/{server_id}")
async def delete_server(
    server_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    server = db.query(McpServer).filter(McpServer.id == server_id).first()
    if not server:
        raise HTTPException(status_code=404, detail="找不到該 MCP 伺服器")
    name = server.name
    mcp_oauth.drop_pending(server_id)
    db.delete(server)
    db.commit()
    McpManager.forget_negotiated_version(server_id)
    log_security_event("ADMIN_MCP_SERVER_DELETED", request=request, user_id=current_user["user_id"], details={
        "server_id": server_id, "server": name,
    })
    return {
        "status": "success",
        "message": "MCP 伺服器已成功刪除"
    }
def _oauth_page(title: str, message: str, status_code: int) -> HTMLResponse:
    body = (
        "<!doctype html><html lang=\"zh-Hant\"><head><meta charset=\"utf-8\">"
        f"<title>{html.escape(title)}</title></head><body><h1>{html.escape(title)}</h1>"
        f"<p>{html.escape(message)}</p></body></html>"
    )
    return HTMLResponse(body, status_code=status_code)
@router.post("/servers/{server_id}/oauth/start")
async def start_oauth(
    server_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    server = db.query(McpServer).filter(McpServer.id == server_id).first()
    if not server:
        raise HTTPException(status_code=404, detail="找不到該 MCP 伺服器")
    if server.transport_type not in ("http", "sse") or not server.url:
        raise HTTPException(status_code=400, detail="只有 HTTP / SSE 傳輸的 MCP 伺服器可以使用 OAuth 授權")
    redirect_uri = str(request.url_for("mcp_oauth_callback"))
    redirect_url = httpx.URL(redirect_uri)
    if redirect_url.scheme != "https" and not mcp_oauth.is_loopback_host(redirect_url.host):
        raise HTTPException(status_code=400, detail="OAuth 回呼網址必須使用 HTTPS 或 localhost，請以 HTTPS 提供 AskMiao 後再授權")
    server_url, stored_config = server.url, server.oauth_config
    user_sessions_since = db.query(User.tokens_valid_after).filter(User.id == current_user["user_id"]).scalar()
    try:
        stored = decrypt_json(stored_config) or {}
        discovered = await mcp_oauth.discover(server_url, decrypt_json(server.headers) or {})
        config, needs_registration = mcp_oauth.prepare_client(
            stored, discovered, redirect_uri, str(request.url_for("mcp_oauth_client_metadata"))
        )
        if needs_registration:
            config.update(await mcp_oauth.register_client(discovered["registration_endpoint"], redirect_uri))
            config.update({"client_source": "registered", "client_issuer": discovered["issuer"]})
    except SafeClientError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except (mcp_oauth.OAuthIssuerChanged, mcp_oauth.OAuthResourceMismatch) as e:
        raise HTTPException(status_code=400, detail=str(e))
    except mcp_oauth.OAuthClientRequired:
        raise HTTPException(status_code=400, detail="授權伺服器不支援 Client ID Metadata Document 或動態註冊，請在 MCP 伺服器設定中填入 OAuth client_id")
    except SSRFProtectionError as e:
        error_id = log_and_get_error_id(logger, "MCP OAuth 網址被 SSRF 防護拒絕", e, logging.WARNING)
        raise HTTPException(status_code=400, detail=_format_ssrf_rejection(error_id))
    except Exception as e:
        error_id = log_and_get_error_id(logger, "MCP OAuth 探索失敗", e, logging.WARNING)
        raise HTTPException(status_code=400, detail=f"無法取得 MCP 伺服器的 OAuth 設定（錯誤代碼：{error_id}）")
    server = _reload_server(db, server_id)
    if server is None or (server.url, server.oauth_config) != (server_url, stored_config):
        raise HTTPException(status_code=409, detail=SERVER_CHANGED_MESSAGE)
    if not server.oauth_tokens:
        stored = config
        server.oauth_config = encrypt_json(config)
        db.commit()
    log_security_event("ADMIN_MCP_OAUTH_STARTED", request=request, user_id=current_user["user_id"], details={
        "server_id": server_id, "server": server.name, "issuer": discovered["issuer"],
    })
    return {
        "status": "success",
        "issuer": discovered["issuer"],
        "authorization_url": mcp_oauth.authorization_url(
            server_id, mcp_oauth.binding(server_url, stored), current_user["user_id"], user_sessions_since, config, redirect_uri
        ),
    }
@router.delete("/servers/{server_id}/oauth")
async def revoke_oauth(
    server_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    server = db.query(McpServer).filter(McpServer.id == server_id).first()
    if not server:
        raise HTTPException(status_code=404, detail="找不到該 MCP 伺服器")
    mcp_oauth.drop_pending(server_id)
    server.oauth_tokens = None
    config = decrypt_for_display(server.oauth_config)[0]
    if config and config.pop("step_up_scopes", None):
        server.oauth_config = encrypt_json(config)
    db.commit()
    log_security_event("ADMIN_MCP_OAUTH_REVOKED", request=request, user_id=current_user["user_id"], details={"server": server.name})
    return {"status": "success", "message": "已清除 OAuth 授權", "server": _server_response(server)}
@oauth_callback_router.get("/oauth/client-metadata.json", name="mcp_oauth_client_metadata")
async def oauth_client_metadata(request: Request):
    return mcp_oauth.client_metadata_document(
        str(request.url_for("mcp_oauth_client_metadata")), str(request.url_for("mcp_oauth_callback"))
    )
def _authorization_target(db: Session, pending: Dict[str, Any]) -> Optional[McpServer]:
    user = db.query(User).filter(User.id == pending["user_id"]).populate_existing().first()
    if user is None or not user.is_active or not user.is_admin or user.tokens_valid_after != pending["user_sessions_since"]:
        return None
    server = _reload_server(db, pending["server_id"])
    if server is None or mcp_oauth.binding(server.url, decrypt_json(server.oauth_config) or {}) != pending["binding"]:
        return None
    return server
@oauth_callback_router.get("/oauth/callback", name="mcp_oauth_callback", response_class=HTMLResponse)
async def oauth_callback(
    request: Request,
    state: str = Query(""),
    code: Optional[str] = Query(None),
    error: Optional[str] = Query(None),
    iss: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    pending = mcp_oauth.take_pending(state)
    if pending is None:
        return _oauth_page("授權失敗", "授權連結無效或已過期，請回到 AskMiao 重新按「OAuth 授權」。", 400)
    try:
        if not mcp_oauth.issuer_matches(pending, iss):
            return _oauth_page("授權失敗", "授權回應的發行者與預期的授權伺服器不符，已拒絕這次授權。", 400)
        if error or not code:
            return _oauth_page("授權未完成", "授權伺服器沒有核發授權碼，請回到 AskMiao 重新授權。", 400)
        server = _authorization_target(db, pending)
        if server is not None:
            tokens = await mcp_oauth.exchange_code(pending["config"], code, pending["verifier"], pending["redirect_uri"])
            server = _authorization_target(db, pending) if mcp_oauth.finish_pending(state) else None
        if server is None:
            return _oauth_page("授權失敗", "發起授權的管理員權限或 MCP 伺服器的設定已變更，已拒絕這次授權。請回到 AskMiao 重新按「OAuth 授權」。", 400)
    except Exception as e:
        error_id = log_and_get_error_id(logger, "MCP OAuth 換取權杖失敗", e, logging.WARNING)
        return _oauth_page("授權失敗", f"無法換取存取權杖（錯誤代碼：{error_id}）。", 400)
    finally:
        mcp_oauth.finish_pending(state)
    server.oauth_tokens = encrypt_json(tokens)
    server.oauth_config = encrypt_json({
        **{key: value for key, value in pending["config"].items() if key != "step_up_scopes"}, "granted_scope": pending["scope"],
    })
    db.commit()
    log_security_event(
        "ADMIN_MCP_OAUTH_AUTHORIZED", request=request, user_id=pending["user_id"], details={"server": server.name}
    )
    return _oauth_page("授權完成", f"已完成「{server.display_name}」的 OAuth 授權，可以關閉這個視窗，回到 AskMiao 重新探索工具。", 200)
@router.post("/servers/{server_id}/discover")
async def discover_server_tools(
    server_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    server = db.query(McpServer).filter(McpServer.id == server_id).first()
    if not server:
        raise HTTPException(status_code=404, detail="找不到該 MCP 伺服器")
    try:
        server_dict = _serialize_mcp_server(server)
    except SafeClientError as e:
        raise HTTPException(status_code=400, detail=str(e))
    connection = _connection(server)
    discovered = None
    try:
        discovered = await McpManager.discover_server_tools(server_dict)
    except SSRFProtectionError as e:
        error_id = log_and_get_error_id(logger, "MCP 伺服器網址被 SSRF 防護拒絕", e, logging.WARNING)
        detail = last_error = _format_ssrf_rejection(error_id)
    except Exception as e:
        error_id = log_and_get_error_id(logger, "探索 MCP 伺服器工具失敗", e)
        detail, last_error = format_client_error(error_id), _discovery_error_message(e, error_id)
    subject = {"server_id": server_id, "server": server_dict["name"], "is_success": discovered is not None}
    if discovered is None:
        log_security_event("ADMIN_MCP_TOOLS_DISCOVERED", request=request, user_id=current_user["user_id"], details=subject)
        server = _require_same_connection(db, server_id, connection)
        server.status = "error"
        server.last_error = last_error
        db.commit()
        raise HTTPException(status_code=400, detail=detail)
    server = _require_same_connection(db, server_id, connection)
    tools, init_info, catalog = discovered
    changes, approval_reset, revoked = _store_discovery(db, server, tools, init_info, catalog)
    db.commit()
    db.refresh(server)
    log_security_event("ADMIN_MCP_TOOLS_DISCOVERED", request=request, user_id=current_user["user_id"], details={
        **subject, "tools": len(tools), **changes["tools"], "changed": [tool["name"] for tool in changes["tools"]["changed"]],
        "catalog_changed": any(items for kind in ("resources", "prompts") for items in changes[kind].values()), "approval_reset": approval_reset,
    })
    found = [f"{len(tools)} 項 MCP 工具", *(f"{len(catalog[kind])} 項 {label}" for kind, label in LISTED_LABELS.items() if catalog[kind] is not None)]
    message = f"成功連線並探索到 {'、'.join(found)}{_incomplete_notice(catalog)}"
    differences = [
        f"{label}新增 {len(changes[kind]['added'])} 項、移除 {len(changes[kind]['removed'])} 項、修改 {len(changes[kind]['changed'])} 項"
        for kind, label in CATALOG_LABELS.items() if any(changes[kind].values())
    ]
    if differences:
        message += f"；與上次相比，{'；'.join(differences)}"
    if approval_reset:
        message += "，這台伺服器已恢復為呼叫前需要核准"
    message += revoked_preapproval_notice(revoked) + await _omitted_notice(db)
    return {
        "status": "success",
        "message": message,
        "tools_count": len(tools),
        "tools": tools,
        "resources": _json_list(server.discovered_resources),
        "prompts": _json_list(server.discovered_prompts),
        "init_info": init_info,
        "tool_changes": changes["tools"],
        "resource_changes": changes["resources"],
        "prompt_changes": changes["prompts"],
        "approval_reset": approval_reset,
        "server": _server_response(server)
    }
@router.patch("/servers/{server_id}/toggle")
async def toggle_server(
    server_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    server = db.query(McpServer).filter(McpServer.id == server_id).first()
    if not server:
        raise HTTPException(status_code=404, detail="找不到該 MCP 伺服器")
    server.is_enabled = not server.is_enabled
    db.commit()
    db.refresh(server)
    _log_server_updated(request, current_user, server, ["is_enabled"])
    return {
        "status": "success",
        "is_enabled": server.is_enabled,
        "message": f"MCP 伺服器已{'啟用' if server.is_enabled else '停用'}"
    }
@router.post("/servers/{server_id}/tools/{tool_name}/test")
async def test_mcp_tool(
    server_id: int,
    tool_name: str,
    test_data: McpToolTestRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_admin_user)
):
    server = db.query(McpServer).filter(McpServer.id == server_id).first()
    if not server:
        raise HTTPException(status_code=404, detail="找不到該 MCP 伺服器")
    try:
        server_dict = _serialize_mcp_server(server)
    except SafeClientError as e:
        raise HTTPException(status_code=400, detail=str(e))
    arguments = test_data.arguments or {}
    log_security_event("ADMIN_MCP_TOOL_TESTED", request=request, user_id=current_user["user_id"], details={
        "server_id": server_id, "server": server_dict["name"], "tool": tool_name, "arguments": sorted(arguments)[:MAX_LOGGED_ARGUMENT_NAMES],
    })
    result = await McpManager.execute_mcp_tool(server_dict, tool_name, arguments)
    return {
        "status": "success",
        "server_name": server_dict["name"],
        "tool_name": tool_name,
        "result": result
    }