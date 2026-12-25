# Agent Skills `/api/skills`

[繁體中文](skills.md) | [English](skills_en.md)

> Conventions, permission levels and the error format are in the [API reference](../api_en.md).

## Contents

- [Skill object](#skill-object)
- [GET /api/skills/enabled](#get-apiskillsenabled)
- [GET /api/skills](#get-apiskills)
- [GET /api/skills/{skill_id}](#get-apiskillsskill_id)
- [POST /api/skills/upload](#post-apiskillsupload)
- [POST /api/skills/upload-folder](#post-apiskillsupload-folder)
- [PATCH /api/skills/{skill_id}/toggle](#patch-apiskillsskill_idtoggle)
- [DELETE /api/skills/{skill_id}](#delete-apiskillsskill_id)
- [PATCH /api/skills/{skill_id}/settings](#patch-apiskillsskill_idsettings)

Manages skills in the [Agent Skills](https://agentskills.io/specification) format. Skill files live in `SKILLS_DIR/<name>/`; the `agent_skills` table only keeps the parsed metadata and the enabled flag. Every endpoint except [`GET /api/skills/enabled`](#get-apiskillsenabled) (sign-in only) requires **admin** permission.

**Progressive disclosure**: when at least one enabled skill has its files present, [`GET /api/chat/tools`](chat_en.md#get-apichattools) gains two built-in tools, neither of which requires approval:

- `activate_skill`: its description lists each skill's name and description. Only when the model calls it does it receive the `SKILL.md` body (frontmatter stripped, wrapped in `<skill_content>`) and the list of files in the skill.
- `read_skill_resource`: reads a single UTF-8 text file from the skill as needed.

Skill content is admin-installed instructions and is not wrapped in `<untrusted_tool_result>`, but it cannot override the system prompt's data-safety and citation rules.

**Running scripts**: off by default. After an admin turns on the skill's `allow_scripts` with [`PATCH /api/skills/{skill_id}/settings`](#patch-apiskillsskill_idsettings), the agent gets `run_skill_script` (parameters `skill`, `path`, `args`, `stdin`).

> This is **not a sandbox**: scripts run as the backend's OS account, can read any file that account can read, and can reach the network, so enable it only for trusted skills.

- **Approval**: by default every run needs the asking user's approval (see [`POST /api/chat/approvals/{approval_id}`](chat_en.md#post-apichatapprovalsapproval_id)). The exception is a skill with `preapprove_tools` on whose `allowed-tools` lists `run_skill_script`; see "Tool pre-approval" below.
- **Changing settings**: when an admin disables the skill or turns off its scripts or pre-approval, questions in progress follow the new setting from the next call.
- **Interpreters**: only `.py` (the backend's Python, run with `-I`), `.sh` (`bash`), and `.js` and `.mjs` (`node`) are run; other extensions, or a missing interpreter on the host, are refused.
- **Environment**: scripts run in a temporary copy of the skill directory, so the installed skill cannot be modified; environment variables are the same as for [`stdio` MCP subprocesses](mcp_en.md#server-object), and backend settings and keys are not passed.
- **Limits**: the whole process group is killed on timeout; for the time, output, and argument limits see [configuration reference: resource limits](../configuration_en.md#resource-limits).
- **Result**: `exit_code`, `timed_out`, `duration_seconds`, `stdout`, `stderr`, and `output_truncated`, wrapped as untrusted like external tool results.

## Skill object

| Field | Type | Description |
|---|---|---|
| `id` | integer | Skill ID |
| `name` | string | Skill name (from `name` in `SKILL.md`); also the directory name and the `/skill-name` command |
| `description` | string | When to use the skill; listed in the `activate_skill` tool description |
| `license` / `compatibility` / `allowed_tools` | string | Optional `SKILL.md` fields; `allowed_tools` is a space-separated list of tool names (only the part before any `(` counts) and takes effect only while `preapprove_tools` is `true` |
| `allow_scripts` | boolean | Whether `run_skill_script` may run this skill's scripts; `false` by default, and reset to `false` when an uploaded new version changes the bundled files (anything other than `SKILL.md`) |
| `preapprove_tools` | boolean | Whether the tools in `allowed_tools` stop asking for approval in a question once the skill is activated in it; `false` by default, see "Tool pre-approval" below |
| `allowed_user_ids` | array \| null | Account ids that may use this skill; `null` means every user, and an empty array means nobody (for example when every listed account was deleted) |
| `metadata` | object | `metadata` from `SKILL.md`, values converted to strings |
| `warnings` | array | Problems found while parsing that did not prevent loading |
| `is_enabled` | boolean | Whether the skill is offered to the agent |
| `files_present` | boolean | Whether `SKILLS_DIR/<name>/SKILL.md` exists; skills without it are not offered to the agent |
| `created_at` / `updated_at` | string | Timestamps |

**Tool pre-approval**: when `preapprove_tools` is `true` and the skill is activated in a question (the model calls `activate_skill` or the message starts with `/skill-name`), the tools in `allowed_tools` stop asking for approval for the rest of that question.

- **`run_skill_script`**: only this skill's scripts.
- **Still needs approval**: `delete_conversation_file`, and opening a URL found in content with `web_fetch` after internal data has been read.
- **No effect**: when the `SKILL.md` on the server was edited directly so that its tools differ from `allowed_tools`.

It is reset to `false` automatically when:

- An uploaded new version lists different tools.
- An API tool listed in `allowed_tools` is added, calls a different target (method, URL, or workflow), or is deleted, or a discovery adds or changes a listed MCP tool; this also writes the security event `SKILL_PREAPPROVAL_REVOKED`.

## GET /api/skills/enabled

Sign-in required. Lists enabled skills whose files exist and that the caller may use (`allowed_user_ids` is `null` or contains the caller), for the `/` skill suggestions in the chat input. Skills restricted to other accounts are also missing from the caller's agent tools, and activating, reading, or running them is refused.

**Response**: `{"status": "success", "skills": [{"name": "meeting-minutes", "description": "…"}]}`

## GET /api/skills

**Response**: `{"status": "success", "total": 1, "skills": [skill object, ...]}`, sorted by name.

## GET /api/skills/{skill_id}

**Response**: `{"status": "success", "skill": {...}}`; `404` `找不到該技能` ("skill not found") when there is no such skill. Besides the skill object, `skill` has:

- `body`: the `SKILL.md` body. When it cannot be read, it is `null` with `load_error`, a fixed message with an error code; the full reason goes only to the server log.
- `resources`: relative paths of the files other than `SKILL.md`, at most 100.
- `resources_truncated`: whether the list was cut off.

## POST /api/skills/upload

`multipart/form-data`, at most 10 MiB. To upload a folder without zipping it, see [`POST /api/skills/upload-folder`](#post-apiskillsupload-folder).

- Field `file`: a `.zip` of the skill directory (`SKILL.md` at the root or inside the single top-level directory; the `.skill` extension is treated as zip), or a single `SKILL.md`.
- Query parameter `replace` (default `false`): when `true`, the whole directory of a skill with the same name is replaced.

A skill that breaks any of these rules is not installed:

- **`name`**: lowercase letters, digits, and hyphens, at most 64 characters, no leading, trailing, or consecutive hyphens.
- **`description`**: required.
- **Frontmatter**: at most 16,384 characters, no YAML aliases (`*name`).
- **Archive paths**: no absolute paths, `..`, path segments with a colon (drive letters, NTFS alternate data streams), or symbolic links.
- **Size**: at most 500 files and 50 MiB uncompressed; `SKILL.md` at most 256 KiB.
- **Letter case**: files whose names differ only in letter case cannot be installed on case-insensitive file systems (Windows, macOS).

A `name` that differs from the top-level directory, fields longer than the specification allows, unknown frontmatter fields, and similar problems go into `warnings`, and the skill is installed anyway.

**Response**: `{"status": "success", "message": "已安裝技能「meeting-minutes」", "skill": skill object}` ("installed skill")

- When an existing skill with the same name was replaced, `message` is `已更新技能「…」` ("updated skill").
- When script execution was turned off because the bundled files changed, `message` ends with `。技能附的檔案有變動，已關閉腳本執行，確認內容後請到技能設定重新開啟` ("the skill's bundled files changed and script execution was turned off; review them and turn it on again in the skill settings").

| Status | When |
|---|---|
| `400` | The skill breaks a rule; the reason is included |
| `409` | `已存在同名技能：<name>` ("a skill with this name already exists"): `replace` is `false` |
| `401`, `403`, `408`, `413` | Both upload endpoints check the account before they read the body; see [Large request bodies](../api_en.md#large-request-bodies) |

## POST /api/skills/upload-folder

`multipart/form-data` with one `files` field per file, whose filename is the file's path relative to the selected folder, including the folder's own name (for example `skills/pdf/SKILL.md`; the browser's `webkitRelativePath`). **Query parameter**: `replace`, as in [`POST /api/skills/upload`](#post-apiskillsupload).

Every directory that contains a `SKILL.md` is installed as one skill, so the folder can be a single skill or hold several skills (for example `~/.agents/skills`).

- **Other `SKILL.md` files**: those inside a skill directory are that skill's files and are not installed separately.
- **Files not installed**: files outside every skill directory, and files with a `.git`, `__MACOSX`, or `.DS_Store` path segment.
- **Limits**: at most 1000 files and 50 MiB for the whole folder, skipped files included; at most 500 files per skill.
- **Other rules**: the same as [`POST /api/skills/upload`](#post-apiskillsupload).

Skills are installed one by one: a skill that is invalid, has the same name as another skill in the folder, or has the name of an existing skill while `replace` is `false` is skipped, and the others are still installed.

**Response**: `{"status": "success", "message": "已安裝 20 個技能，略過 2 個", "skills": [skill object, ...], "skipped": [{"path": "skills/ui-styling", "reason": "已存在同名技能：ui-styling", "conflict": true}]}`

- With a single skill that succeeds, `message` is the same as in [`POST /api/skills/upload`](#post-apiskillsupload); when script execution was turned off for a skill because its bundled files changed, the same note is added.
- Each installed skill writes one security event `ADMIN_SKILL_INSTALLED`, whose `scripts_disabled` records whether script execution was turned off for this reason.

| Status | When |
|---|---|
| `400` | A path is absolute or has `..` or a segment with a colon; the whole request is rejected |
| `400` | `無法讀取上傳的資料夾，一次最多 1000 個檔案` ("cannot read the uploaded folder, at most 1000 files at a time") |
| `400` | `資料夾超過 50 MiB` ("folder exceeds 50 MiB") |
| `400` | `資料夾中找不到 SKILL.md` ("no SKILL.md in the folder") |
| `409` | No skill was installed, and every skill was skipped because a skill with that name exists |
| `400` | No skill was installed for any other reason |

When no skill is installed, `detail` is that skill's reason if there is one skill, and `沒有安裝任何技能：<path>：<reason>；…` ("no skill installed") if there are several.

## PATCH /api/skills/{skill_id}/toggle

**Response**: `{"status": "success", "is_enabled": false, "message": "技能已停用"}`. Success writes the security event `ADMIN_SKILL_SETTINGS_UPDATED` (skill name and enabled state).

## DELETE /api/skills/{skill_id}

Deletes the database row and the skill directory. **Response**: `{"status": "success", "message": "已刪除技能「meeting-minutes」"}`. Success writes the security event `ADMIN_SKILL_DELETED` (skill name).

## PATCH /api/skills/{skill_id}/settings

Sets script execution, approval-free tools, and which accounts may use the skill; send only the fields you change.

| Field | Type | Description |
|---|---|---|
| `allow_scripts` | boolean | Whether scripts may run (see "Running scripts" above) |
| `preapprove_tools` | boolean | Whether the tools in `allowed_tools` skip approval (see [Skill object](#skill-object)) |
| `allowed_user_ids` | array | Account ids that may use the skill; an empty array means every user (stored as `null`) |

**Response**: `{"status": "success", "message": "技能設定已更新", "skill": skill object}`. Success writes the security event `ADMIN_SKILL_SETTINGS_UPDATED`.

| Status | When |
|---|---|
| `400` | `找不到使用者：<id>` ("user not found"): `allowed_user_ids` contains an account that does not exist |
| `409` | `技能正在更新，請重新整理後再設定` ("the skill is being updated; refresh and try again"): a skill is being installed, updated, or deleted |

Deleting an account removes it from every skill's `allowed_user_ids`; a skill whose list becomes empty this way is usable by nobody, not by everyone.