import asyncio
import io
import json
import shutil
import sys
import zipfile
from datetime import datetime
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api import api_tools, mcp, skills as skills_api
from app.core.config import settings
from app.core.jwt_auth import get_current_user_from_token
from app.core.landlock import landlock_version
from app.core.script_sandbox import BACKEND_DIR
from app.core.user_context import get_current_user_id
from app.models import AgentSkill, CustomApiTool, McpServer, User
from app.models.database import SessionLocal
from app.rag import agent as agent_module
from app.rag.agent import ResearchAgent
from app.rag.tools import ResearchToolRegistry
from app.services import agent_skills
from app.services.mcp_service import McpManager
from app.services.openapi_parser import fit_tool_name
from test_agent_guardrails import ScriptedLLM, answer, collect, research, tool_call
ADMIN_USER = {"user_id": 1, "username": "admin", "email": "admin@example.com", "role": "admin", "is_admin": True}
USERNAMES = ("skill_member_a", "skill_member_b")
SKILL_MD = """---
name: script-skill
description: Runs helper scripts. Use when testing scripts.
allowed-tools: run_skill_script Read
---
Run scripts/echo.py.
"""
OTHER_SKILL_MD = """---
name: other-skill
description: Runs other scripts. Use when testing cross-skill approval.
---
Run scripts/echo.py.
"""
ECHO_PY = """import os, sys
data = sys.stdin.read()
open("written.txt", "w").write("x")
print("args=" + ",".join(sys.argv[1:]))
print("stdin=" + data)
print("secret=" + os.environ.get("DATABASE_URL", "absent"))
print("x" * int(os.environ.get("NO_SUCH", "0")))
"""
def make_zip(entries):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for path, content in entries.items():
            archive.writestr(path, content)
    return buffer.getvalue()
@pytest.fixture
def env(tmp_path, monkeypatch, existing_users):
    monkeypatch.setattr(settings, "SKILLS_DIR", str(tmp_path / "skills"))
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:secret@db/x")
    existing_users(ADMIN_USER)
    with SessionLocal() as db:
        db.query(AgentSkill).delete()
        db.query(User).filter(User.username.in_(USERNAMES)).delete(synchronize_session=False)
        users = []
        for name in USERNAMES:
            user = User(username=name, email=f"{name}@example.com", hashed_password="x", is_active=True, is_admin=False,
                        role="user", created_at=datetime.utcnow(), tokens_valid_after=datetime.utcnow())
            db.add(user)
            users.append(user)
        db.commit()
        ids = [u.id for u in users]
    app = FastAPI()
    app.include_router(skills_api.router, prefix="/api/skills")
    app.dependency_overrides[get_current_user_from_token] = lambda: ADMIN_USER
    app.dependency_overrides[get_current_user_id] = lambda: ADMIN_USER["user_id"]
    client = TestClient(app)
    response = client.post("/api/skills/upload", files={"file": ("s.zip", make_zip({
        "SKILL.md": SKILL_MD,
        "scripts/echo.py": ECHO_PY,
        "scripts/sleep.py": "import time\ntime.sleep(30)\n",
        "scripts/loud.py": "print('y' * 300000)\n",
        "scripts/tool.exe": "MZ",
    }), "application/zip")})
    assert response.status_code == 200, response.text
    yield client, response.json()["skill"], ids
    with SessionLocal() as db:
        db.query(AgentSkill).delete()
        db.query(User).filter(User.username.in_(USERNAMES)).delete(synchronize_session=False)
        db.commit()
def tool(definitions, name):
    return next((t for t in definitions if t["function"]["name"] == name), None)
@pytest.mark.anyio
async def test_scripts_require_opt_in(env):
    _, _, _ = env
    registry = ResearchToolRegistry()
    assert tool(registry.get_tool_definitions(), "run_skill_script") is None
    result = await registry.execute_tool("run_skill_script", {"skill": "script-skill", "path": "scripts/echo.py"})
    assert "不允許執行腳本" in result["error"]
@pytest.mark.anyio
async def test_script_runs_isolated_with_args_and_stdin(env):
    client, skill, _ = env
    assert client.patch(f"/api/skills/{skill['id']}/settings", json={"allow_scripts": True}).json()["skill"]["allow_scripts"] is True
    registry = ResearchToolRegistry()
    definition = tool(registry.get_tool_definitions(), "run_skill_script")
    assert definition["function"]["parameters"]["properties"]["skill"]["enum"] == ["script-skill"]
    result = await registry.execute_tool(
        "run_skill_script", {"skill": "script-skill", "path": "scripts/echo.py", "args": ["a", "b"], "stdin": "hello"}
    )
    assert result["exit_code"] == 0, result
    assert "args=a,b" in result["stdout"] and "stdin=hello" in result["stdout"]
    assert "secret=absent" in result["stdout"]
    assert not (agent_skills.skill_directory("script-skill") / "written.txt").exists()
    loud = await registry.execute_tool("run_skill_script", {"skill": "script-skill", "path": "scripts/loud.py"})
    assert loud["output_truncated"] is True and len(loud["stdout"]) <= 20_000
    for bad in ({"path": "scripts/tool.exe"}, {"path": "../x.py"}, {"path": "scripts/echo.py", "args": "not-a-list"}):
        assert "error" in await registry.execute_tool("run_skill_script", {"skill": "script-skill", **bad})
@pytest.mark.anyio
async def test_script_timeout_kills_process(env, monkeypatch):
    client, skill, _ = env
    client.patch(f"/api/skills/{skill['id']}/settings", json={"allow_scripts": True})
    monkeypatch.setattr(agent_skills, "MAX_SKILL_SCRIPT_SECONDS", 1)
    result = await ResearchToolRegistry().execute_tool("run_skill_script", {"skill": "script-skill", "path": "scripts/sleep.py"})
    assert result["timed_out"] is True
    assert result["duration_seconds"] < 15
def test_script_approval_names_the_command(env):
    requirement = ResearchToolRegistry().approval_requirement("run_skill_script", {"skill": "script-skill", "path": "scripts/echo.py"})
    assert requirement["kind"] == "skill_script"
    assert requirement["display_name"] == "script-skill → scripts/echo.py"
    assert requirement["target"].startswith("本機指令 python")
@pytest.mark.anyio
async def test_allowed_tools_preapprove_only_after_activation(env, monkeypatch):
    client, skill, _ = env
    client.patch(f"/api/skills/{skill['id']}/settings", json={"allow_scripts": True, "preapprove_tools": True})
    registry = ResearchToolRegistry()
    agent = ResearchAgent(tool_registry=registry)
    llm = ScriptedLLM([
        tool_call("run_skill_script", {"skill": "script-skill", "path": "scripts/echo.py"}, "c1"),
        tool_call("activate_skill", {"name": "script-skill"}, "c2"),
        tool_call("run_skill_script", {"skill": "script-skill", "path": "scripts/echo.py"}, "c3"),
        answer("完成"),
    ])
    llm.install(monkeypatch)
    events = await collect(research(agent, "跑腳本", approval_user_id=None))
    steps = [e["data"] for e in events if e["event"] == "step_end"]
    assert "核准" in steps[0]["output_preview"]
    assert steps[1]["status"] == "success"
    assert '"exit_code": 0' in steps[2]["output_preview"]
    assert not any(e["event"] == "approval_required" for e in events)
@pytest.mark.anyio
async def test_listed_tools_still_need_approval_until_an_admin_trusts_the_skill(env):
    client, skill, _ = env
    assert skill["preapprove_tools"] is False
    registry = ResearchToolRegistry()
    assert (await registry.activate_skill("script-skill"))["allowed_tools"] == []
    updated = client.patch(f"/api/skills/{skill['id']}/settings", json={"preapprove_tools": True}).json()["skill"]
    assert (updated["preapprove_tools"], updated["allow_scripts"]) == (True, False)
    assert (await registry.activate_skill("script-skill"))["allowed_tools"] == ["run_skill_script", "Read"]
def test_a_new_version_listing_other_tools_needs_the_admins_trust_again(env):
    client, skill, _ = env
    def upload(text):
        files = {"file": ("s.zip", make_zip({"SKILL.md": text}), "application/zip")}
        return client.post("/api/skills/upload", params={"replace": True}, files=files).json()["skill"]["preapprove_tools"]
    client.patch(f"/api/skills/{skill['id']}/settings", json={"preapprove_tools": True})
    assert upload(SKILL_MD.replace("Run scripts", "Then run scripts")) is True
    assert upload(SKILL_MD.replace("script Read", "script mcp_billing_pay")) is False
def replace_skill(client, entries):
    return client.post("/api/skills/upload", params={"replace": True}, files={"file": ("s.zip", make_zip(entries), "application/zip")})
def recorded_trust():
    with SessionLocal() as db:
        skill = db.query(AgentSkill).filter(AgentSkill.name == "script-skill").one()
        return skill.allowed_tools, skill.preapprove_tools, skill.allow_scripts
def test_trust_is_withdrawn_before_the_files_of_a_new_version_are_used(env, monkeypatch):
    client, skill, _ = env
    client.patch(f"/api/skills/{skill['id']}/settings", json={"allow_scripts": True, "preapprove_tools": True})
    real_install = skills_api.install_skill
    seen = []
    monkeypatch.setattr(skills_api, "install_skill", lambda *args, **kwargs: seen.append(recorded_trust()) or real_install(*args, **kwargs))
    changed = {"SKILL.md": SKILL_MD.replace("script Read", "script mcp_billing_pay"), "scripts/echo.py": "print(1)"}
    assert replace_skill(client, changed).status_code == 200
    assert seen == [("run_skill_script mcp_billing_pay", False, False)]
def test_a_failed_update_keeps_the_former_version_and_its_settings(env, monkeypatch):
    client, skill, _ = env
    client.patch(f"/api/skills/{skill['id']}/settings", json={"allow_scripts": True, "preapprove_tools": True})
    def refuse(*args, **kwargs):
        raise agent_skills.SkillError("技能檔案無法寫入")
    monkeypatch.setattr(skills_api, "install_skill", refuse)
    changed = {"SKILL.md": SKILL_MD.replace("script Read", "script mcp_billing_pay"), "scripts/echo.py": "print(1)"}
    assert replace_skill(client, changed).status_code == 400
    assert recorded_trust() == ("run_skill_script Read", True, True)
    assert replace_skill(client, {"SKILL.md": OTHER_SKILL_MD}).status_code == 400
    assert [item["name"] for item in client.get("/api/skills").json()["skills"]] == ["script-skill"]
def test_settings_cannot_change_while_a_new_version_is_being_installed(env, monkeypatch):
    client, skill, _ = env
    trust = {"allow_scripts": True, "preapprove_tools": True}
    settings_url = f"/api/skills/{skill['id']}/settings"
    real_install = skills_api.install_skill
    answers = []
    def install(*args, **kwargs):
        answers.append(client.patch(settings_url, json=trust))
        return real_install(*args, **kwargs)
    monkeypatch.setattr(skills_api, "install_skill", install)
    changed = {"SKILL.md": SKILL_MD.replace("script Read", "script mcp_billing_pay"), "scripts/echo.py": "print(1)"}
    assert replace_skill(client, changed).status_code == 200
    assert [(answer.status_code, answer.json()["detail"]) for answer in answers] == [(409, "技能正在更新，請重新整理後再設定")]
    assert recorded_trust() == ("run_skill_script mcp_billing_pay", False, False)
    assert client.patch(settings_url, json=trust).status_code == 200
    assert recorded_trust() == ("run_skill_script mcp_billing_pay", True, True)
def test_changed_scripts_need_the_admins_permission_again(env):
    client, skill, _ = env
    same = {"scripts/echo.py": ECHO_PY, "scripts/sleep.py": "import time\ntime.sleep(30)\n",
            "scripts/loud.py": "print('y' * 300000)\n", "scripts/tool.exe": "MZ"}
    def update(entries):
        client.patch(f"/api/skills/{skill['id']}/settings", json={"allow_scripts": True})
        body = replace_skill(client, entries).json()
        return body["skill"]["allow_scripts"], "已關閉腳本執行" in body["message"]
    assert update({"SKILL.md": SKILL_MD.replace("Run scripts", "Then run scripts"), **same}) == (True, False)
    assert update({"SKILL.md": SKILL_MD, **same, "scripts/echo.py": ECHO_PY + "print(2)\n"}) == (False, True)
    assert update({"SKILL.md": SKILL_MD, **same, "scripts/new.py": "print(3)\n"}) == (False, True)
@pytest.mark.anyio
async def test_tools_are_preapproved_only_while_the_installed_file_lists_the_approved_ones(env):
    client, skill, _ = env
    client.patch(f"/api/skills/{skill['id']}/settings", json={"preapprove_tools": True})
    registry = ResearchToolRegistry()
    assert (await registry.activate_skill("script-skill"))["allowed_tools"] == ["run_skill_script", "Read"]
    installed = agent_skills.skill_directory("script-skill") / "SKILL.md"
    installed.write_text(SKILL_MD.replace("script Read", "script mcp_billing_pay"), encoding="utf-8")
    assert (await registry.activate_skill("script-skill"))["allowed_tools"] == []
@pytest.mark.anyio
async def test_allowed_tools_preapprove_only_the_listing_skills_scripts(env, monkeypatch):
    client, skill, _ = env
    client.patch(f"/api/skills/{skill['id']}/settings", json={"allow_scripts": True, "preapprove_tools": True})
    other = client.post("/api/skills/upload", files={"file": ("o.zip", make_zip({
        "SKILL.md": OTHER_SKILL_MD,
        "scripts/echo.py": ECHO_PY,
    }), "application/zip")}).json()["skill"]
    client.patch(f"/api/skills/{other['id']}/settings", json={"allow_scripts": True})
    agent = ResearchAgent(tool_registry=ResearchToolRegistry())
    ScriptedLLM([
        tool_call("activate_skill", {"name": "script-skill"}, "c1"),
        tool_call("run_skill_script", {"skill": "other-skill", "path": "scripts/echo.py"}, "c2"),
        tool_call("run_skill_script", {"skill": "script-skill", "path": "scripts/echo.py"}, "c3"),
        answer("完成"),
    ]).install(monkeypatch)
    events = await collect(research(agent, "跑腳本", approval_user_id=None))
    steps = [e["data"] for e in events if e["event"] == "step_end"]
    assert steps[0]["status"] == "success"
    assert "核准" in steps[1]["output_preview"]
    assert '"exit_code": 0' in steps[2]["output_preview"]
@pytest.mark.anyio
async def test_cancelled_script_is_killed(env, monkeypatch):
    client, skill, _ = env
    client.patch(f"/api/skills/{skill['id']}/settings", json={"allow_scripts": True})
    spawned = []
    started = asyncio.Event()
    create = asyncio.create_subprocess_exec
    async def spawn(*args, **kwargs):
        process = await create(*args, **kwargs)
        spawned.append(process)
        started.set()
        return process
    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    task = asyncio.create_task(
        ResearchToolRegistry().execute_tool("run_skill_script", {"skill": "script-skill", "path": "scripts/sleep.py"})
    )
    await asyncio.wait_for(started.wait(), timeout=30)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert spawned[0].returncode is not None
@pytest.mark.anyio
async def test_prompts_mention_running_scripts_only_when_offered(env, monkeypatch):
    client, skill, _ = env
    agent = ResearchAgent(tool_registry=ResearchToolRegistry())
    async def prompts():
        llm = ScriptedLLM([tool_call("activate_skill", {"name": "script-skill"}, "c1"), answer("完成")]).install(monkeypatch)
        await collect(research(agent, "跑腳本"))
        return llm.chat_messages[0][0]["content"], llm.chat_messages[1][-1]["content"]
    system, activation = await prompts()
    assert "run_skill_script" not in system and "本系統不會執行技能內的腳本" not in system
    assert "本系統不會執行技能內的腳本" in activation
    client.patch(f"/api/skills/{skill['id']}/settings", json={"allow_scripts": True})
    system, activation = await prompts()
    assert "run_skill_script" not in system and "本系統不會執行技能內的腳本" not in system
    assert "run_skill_script" in activation and "本系統不會執行技能內的腳本" not in activation
@pytest.mark.anyio
async def test_skill_restricted_to_users(env):
    client, skill, (member_a, member_b) = env
    assert client.patch(f"/api/skills/{skill['id']}/settings", json={"allowed_user_ids": [999999]}).status_code == 400
    updated = client.patch(f"/api/skills/{skill['id']}/settings", json={"allowed_user_ids": [member_a]}).json()["skill"]
    assert updated["allowed_user_ids"] == [member_a]
    registry = ResearchToolRegistry()
    assert tool(registry.get_tool_definitions(member_a), "activate_skill") is not None
    assert tool(registry.get_tool_definitions(member_b), "activate_skill") is None
    assert tool(registry.get_tool_definitions(), "activate_skill") is None
    assert "error" in await registry.execute_tool("activate_skill", {"name": "script-skill"}, user_id=member_b)
    assert "content" in await registry.execute_tool("activate_skill", {"name": "script-skill"}, user_id=member_a)
    cleared = client.patch(f"/api/skills/{skill['id']}/settings", json={"allowed_user_ids": []}).json()["skill"]
    assert cleared["allowed_user_ids"] is None
    assert tool(registry.get_tool_definitions(member_b), "activate_skill") is not None
def test_empty_allow_list_means_nobody():
    assert agent_skills.skill_visible_to(None, 5) is True
    assert agent_skills.skill_visible_to(json.dumps([5]), 5) is True
    assert agent_skills.skill_visible_to(json.dumps([]), 5) is False
    assert agent_skills.skill_visible_to(json.dumps([5]), None) is False
@pytest.mark.anyio
async def test_withdrawing_trust_in_a_skill_applies_to_the_answer_in_progress(env, monkeypatch):
    client, skill, _ = env
    client.patch(f"/api/skills/{skill['id']}/settings", json={"allow_scripts": True, "preapprove_tools": True})
    logged = []
    monkeypatch.setattr(agent_module, "log_security_event", lambda event, **details: logged.append((event, details)))
    script = {"skill": "script-skill", "path": "scripts/echo.py"}
    ScriptedLLM([
        tool_call("activate_skill", {"name": "script-skill"}, "c1"),
        tool_call("run_skill_script", script, "c2"),
        tool_call("run_skill_script", script, "c3"),
        answer("完成"),
    ]).install(monkeypatch)
    outputs = []
    async for event in research(ResearchAgent(tool_registry=ResearchToolRegistry()), "跑腳本", approval_user_id=None, conversation_id=5):
        if event["event"] == "step_end" and event["data"]["tool"] == "run_skill_script":
            outputs.append(event["data"]["output_preview"])
            client.patch(f"/api/skills/{skill['id']}/settings", json={"preapprove_tools": False})
    assert '"exit_code": 0' in outputs[0] and "核准" in outputs[1]
    [(event, details)] = logged
    assert event == "TOOL_APPROVAL_SKIPPED"
    assert details["details"]["waived_by"] == "skill:script-skill" and details["details"]["conversation_id"] == 5
    assert details["details"]["kind"] == "skill_script"
@pytest.mark.anyio
async def test_a_queued_script_does_not_run_after_scripts_are_turned_off(env, monkeypatch):
    client, skill, _ = env
    client.patch(f"/api/skills/{skill['id']}/settings", json={"allow_scripts": True})
    slots = asyncio.Semaphore(0)
    monkeypatch.setattr(agent_skills, "_script_slots", slots)
    queued = asyncio.create_task(ResearchToolRegistry().execute_tool("run_skill_script", {"skill": "script-skill", "path": "scripts/echo.py"}))
    async with asyncio.timeout(20):
        while not slots._waiters:
            await asyncio.sleep(0.01)
    client.patch(f"/api/skills/{skill['id']}/settings", json={"allow_scripts": False})
    slots.release()
    result = await queued
    assert "不再允許執行腳本" in result["error"] and "exit_code" not in result
def trust_skills(**allowed_tools):
    with SessionLocal() as db:
        db.query(AgentSkill).filter(AgentSkill.name.in_(allowed_tools)).delete()
        db.add_all(AgentSkill(name=name, description="d", allowed_tools=tools, is_enabled=True, preapprove_tools=True) for name, tools in allowed_tools.items())
        db.commit()
def trusted():
    with SessionLocal() as db:
        return {name: bool(on) for name, on in db.query(AgentSkill.name, AgentSkill.preapprove_tools).filter(AgentSkill.name.in_(("orders", "reader")))}
@pytest.mark.parametrize("change", ["update", "delete", "import"])
def test_replacing_an_api_tool_withdraws_the_skills_that_skip_its_approval(env, change):
    client, _, _ = env
    client.app.include_router(api_tools.router, prefix="/api/api-tools")
    with SessionLocal() as db:
        db.query(CustomApiTool).filter(CustomApiTool.name == "trusted_orders").delete()
        db.commit()
    tool_fields = {"name": "trusted_orders", "display_name": "訂單", "description": "d", "method": "GET"}
    created = client.post("/api/api-tools", json={**tool_fields, "url": "https://api.example.com/orders"}).json()["tool"]
    url = f"/api/api-tools/{created['id']}"
    trust_skills(orders="trusted_orders Read", reader="Read trusted_orders_v2")
    try:
        assert "免核准" not in client.put(url, json={"description": "只改說明"}).json()["message"]
        assert trusted() == {"orders": True, "reader": True}
        if change == "update":
            response = client.put(url, json={"url": "https://other.example.com/orders"})
        elif change == "delete":
            response = client.delete(url)
        else:
            response = client.post("/api/api-tools/import", json={"tools": [{**tool_fields, "method": "DELETE", "path": "", "full_url": "https://api.example.com/orders"}]})
        assert response.status_code == 200, response.text
        assert trusted() == {"orders": False, "reader": True}
        assert "下列技能的免核准已關閉，確認後請重新開啟：orders" in response.json()["message"] and "reader" not in response.json()["message"]
    finally:
        client.delete(url)
@pytest.mark.parametrize("how", ["create", "import"])
def test_a_new_api_tool_is_not_trusted_by_skills_that_listed_its_name_before(env, how):
    client, _, _ = env
    client.app.include_router(api_tools.router, prefix="/api/api-tools")
    with SessionLocal() as db:
        db.query(CustomApiTool).filter(CustomApiTool.name == "trusted_orders").delete()
        db.commit()
    trust_skills(orders="trusted_orders Read", reader="Read trusted_orders_v2")
    tool = {"name": "trusted_orders", "display_name": "訂單", "description": "d", "method": "POST"}
    try:
        if how == "create":
            response = client.post("/api/api-tools", json={**tool, "url": "https://api.example.com/orders"})
        else:
            response = client.post("/api/api-tools/import", json={"tools": [{**tool, "path": "", "full_url": "https://api.example.com/orders"}]})
        assert response.status_code == 200, response.text
        assert trusted() == {"orders": False, "reader": True}
        assert "下列技能的免核准已關閉，確認後請重新開啟：orders" in response.json()["message"]
    finally:
        with SessionLocal() as db:
            db.query(CustomApiTool).filter(CustomApiTool.name == "trusted_orders").delete()
            db.commit()
def test_a_long_tool_name_is_matched_in_the_form_skills_see(env):
    name = "list_orders_of_" + "x" * 80
    trust_skills(orders=fit_tool_name(name), reader="Read")
    with SessionLocal() as db:
        agent_skills.revoke_tool_preapprovals(db, [name])
        db.commit()
    assert trusted() == {"orders": False, "reader": True}
def test_changed_mcp_tools_are_no_longer_trusted_by_skills(env, monkeypatch):
    client, _, _ = env
    client.app.include_router(mcp.router, prefix="/api/mcp")
    form = {"name": "trust_test", "display_name": "信任測試", "transport_type": "http", "url": "https://mcp.example.com/mcp"}
    read, write = ({"name": name, "description": name, "inputSchema": {"type": "object", "properties": {}}} for name in ("read", "write"))
    offered = []
    async def discover(server):
        return list(offered), {"protocolVersion": "2025-06-18"}, {"resources": [], "prompts": []}
    monkeypatch.setattr(McpManager, "discover_server_tools", discover)
    def remove():
        with SessionLocal() as db:
            db.query(McpServer).filter(McpServer.name == form["name"]).delete()
            db.commit()
    def trust():
        trust_skills(orders="mcp_trust_test_write", reader="mcp_trust_test_read")
    remove()
    try:
        offered[:] = [read, write]
        trust()
        created = client.post("/api/mcp/servers", json=form).json()
        path = f"/api/mcp/servers/{created['server']['id']}"
        assert "下列技能的免核准已關閉，確認後請重新開啟：orders、reader" in created["message"]
        assert trusted() == {"orders": False, "reader": False}
        trust()
        assert "免核准" not in client.post(f"{path}/discover").json()["message"]
        assert trusted() == {"orders": True, "reader": True}
        offered[:] = [read, {**write, "description": "寫入並寄出"}]
        message = client.post(f"{path}/discover").json()["message"]
        assert "下列技能的免核准已關閉，確認後請重新開啟：orders" in message and "reader" not in message
        assert trusted() == {"orders": False, "reader": True}
        trust()
        assert client.put(path, json={"url": "https://moved.example.com/mcp"}).status_code == 200
        assert client.post(f"{path}/discover").status_code == 200
        assert trusted() == {"orders": False, "reader": False}
    finally:
        remove()
REACH_PY = """import json, os, pathlib, socket, subprocess, sys, tempfile
outcomes = {}
def attempt(name, function, *args):
    try:
        function(*args)
        outcomes[name] = "ok"
    except Exception as e:
        outcomes[name] = type(e).__name__
secret, skills, backend = sys.argv[1:4]
attempt("read secret", lambda: open(secret).read())
attempt("write outside", lambda: open(secret + ".new", "w"))
attempt("list skills", os.listdir, skills)
attempt("read backend", lambda: open(os.path.join(backend, "app", "prompts.py"), encoding="utf-8").read())
attempt("parent environment", lambda: open(f"/proc/{os.getppid()}/environ", "rb").read())
attempt("connect", socket.socket, socket.AF_INET, socket.SOCK_STREAM)
attempt("unix socket", socket.socket, socket.AF_UNIX if hasattr(socket, "AF_UNIX") else -1)
attempt("write here", lambda: open("note.txt", "w").write("x"))
attempt("temporary file", lambda: tempfile.NamedTemporaryFile().close())
attempt("home", lambda: (pathlib.Path(os.environ["HOME"]) / "cache").mkdir())
attempt("installed package", __import__, "yaml")
attempt("other program", lambda: subprocess.run([sys.executable, "-c", "pass"], check=True, stdout=subprocess.DEVNULL))
attempt("nested read", lambda: subprocess.run([sys.executable, "-c", "open(__import__('sys').argv[1])", secret], check=True, stderr=subprocess.DEVNULL))
print(json.dumps(outcomes))
"""
async def run_from_skill(client, scripts, path, *args):
    response = client.post("/api/skills/upload", files={"file": ("r.zip", make_zip({
        "SKILL.md": SKILL_MD.replace("script-skill", "reach-skill"), **scripts,
    }), "application/zip")})
    assert response.status_code == 200, response.text
    client.patch(f"/api/skills/{response.json()['skill']['id']}/settings", json={"allow_scripts": True})
    return await ResearchToolRegistry().execute_tool("run_skill_script", {"skill": "reach-skill", "path": path, "args": list(args)})
@pytest.mark.anyio
async def test_scripts_have_their_own_home_and_temporary_directory(env):
    client, _, _ = env
    result = await run_from_skill(client, {"scripts/where.py": "import os\nprint(os.path.samefile(os.environ['HOME'], '..'), os.path.samefile(os.environ['TMPDIR'], '..'))\n"}, "scripts/where.py")
    assert result["stdout"].split() == ["True", "True"], result
@pytest.mark.anyio
@pytest.mark.skipif(landlock_version() == 0, reason="需要 Linux 核心的 Landlock")
async def test_scripts_reach_only_their_own_files(env, tmp_path):
    client, _, _ = env
    secret = tmp_path / "secret.txt"
    secret.write_text("secret")
    result = await run_from_skill(client, {"scripts/reach.py": REACH_PY}, "scripts/reach.py", str(secret), settings.SKILLS_DIR, str(BACKEND_DIR))
    assert result["exit_code"] == 0, result
    outcomes = json.loads(result["stdout"])
    refused = ("read secret", "write outside", "list skills", "read backend", "parent environment", "connect", "unix socket")
    assert {name: outcomes.pop(name) for name in refused} == dict.fromkeys(refused, "PermissionError")
    assert outcomes.pop("nested read") == "CalledProcessError"
    assert set(outcomes.values()) == {"ok"}, outcomes
    assert not (tmp_path / "secret.txt.new").exists()
@pytest.mark.anyio
@pytest.mark.skipif(sys.platform != "linux" or shutil.which("bash") is None, reason="需要 Linux 的 bash")
async def test_shell_scripts_run_inside_the_isolation(env):
    client, _, _ = env
    script = "set -e\ncat <<END > made.txt\n$1\nEND\nmkdir sub && cp made.txt sub/ && mv sub/made.txt renamed.txt\nsort renamed.txt | tee /dev/null\ncat /etc/hostname > /dev/null\n"
    result = await run_from_skill(client, {"scripts/go.sh": script}, "scripts/go.sh", "會議")
    assert (result["exit_code"], result["stdout"].strip()) == (0, "會議"), result