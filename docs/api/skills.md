# Agent Skills `/api/skills`

[繁體中文](skills.md) | [English](skills_en.md)

> 通用約定、權限層級與錯誤格式見 [API 參考](../api.md)。

## 目錄

- [技能物件](#技能物件)
- [GET /api/skills/enabled](#get-apiskillsenabled)
- [GET /api/skills](#get-apiskills)
- [GET /api/skills/{skill_id}](#get-apiskillsskill_id)
- [POST /api/skills/upload](#post-apiskillsupload)
- [POST /api/skills/upload-folder](#post-apiskillsupload-folder)
- [PATCH /api/skills/{skill_id}/toggle](#patch-apiskillsskill_idtoggle)
- [DELETE /api/skills/{skill_id}](#delete-apiskillsskill_id)
- [PATCH /api/skills/{skill_id}/settings](#patch-apiskillsskill_idsettings)

管理符合 [Agent Skills](https://agentskills.io/specification) 規格的技能。技能檔案存放在 `SKILLS_DIR/<name>/`，資料庫的 `agent_skills` 資料表只保存解析後的中繼資料與啟用狀態。除了 [`GET /api/skills/enabled`](#get-apiskillsenabled)（登入即可），所有端點都需要**管理員**權限。

**漸進揭露**：有啟用且檔案存在的技能時，[`GET /api/chat/tools`](chat.md#get-apichattools) 多出兩個內建工具，都不需要核准：

- `activate_skill`：說明中列出技能名稱與描述。模型呼叫後才取得 `SKILL.md` 內文（去掉 frontmatter，包在 `<skill_content>` 中）與技能內的檔案清單。
- `read_skill_resource`：需要時讀取技能中的單一 UTF-8 文字檔。

技能內容是管理員安裝的指示，不包上 `<untrusted_tool_result>`，但不能推翻系統提示詞的資料安全與引用規則。

**腳本執行**：預設不執行。管理員以 [`PATCH /api/skills/{skill_id}/settings`](#patch-apiskillsskill_idsettings) 開啟技能的 `allow_scripts` 後，Agent 多出 `run_skill_script`（參數 `skill`、`path`、`args`、`stdin`）。

> 這**不是沙箱**：腳本以後端的系統帳號執行，能讀取該帳號可讀的檔案、也能連上網路，只對信任的技能開啟。

- **核准**：預設每次執行都需要發問的使用者核准（見 [`POST /api/chat/approvals/{approval_id}`](chat.md#post-apichatapprovalsapproval_id)）。技能開啟 `preapprove_tools` 且 `allowed-tools` 列出 `run_skill_script` 時例外，見下方「工具免核准」。
- **變更設定**：管理員停用技能，或關閉腳本執行、免核准時，進行中的提問從下一次呼叫起就依新的設定。
- **直譯器**：只執行 `.py`（後端的 Python，以 `-I` 執行）、`.sh`（`bash`）、`.js` 與 `.mjs`（`node`），主機上沒有對應的直譯器或其他副檔名時拒絕。
- **執行環境**：在技能目錄的暫存複本中執行，無法修改安裝的技能；環境變數與 [`stdio` MCP 子行程](mcp.md#伺服器物件) 相同，後端的設定與金鑰不會傳入。
- **上限**：逾時時整個行程群組終止；時間、輸出與參數上限見 [設定參考：資源上限](../configuration.md#資源上限)。
- **結果**：`exit_code`、`timed_out`、`duration_seconds`、`stdout`、`stderr`、`output_truncated`，與外部工具一樣包上不可信標記。

## 技能物件

| 欄位 | 型態 | 說明 |
|---|---|---|
| `id` | integer | 技能 ID |
| `name` | string | 技能名稱（取自 `SKILL.md` 的 `name`），同時是目錄名稱與 `/技能名稱` 指令 |
| `description` | string | 何時使用此技能，列在 `activate_skill` 的工具說明中 |
| `license` / `compatibility` / `allowed_tools` | string | `SKILL.md` 的選填欄位；`allowed_tools` 是以空白分隔的工具名稱（只看 `(` 之前的部分），`preapprove_tools` 為 `true` 時才有作用 |
| `allow_scripts` | boolean | 是否允許 `run_skill_script` 執行此技能的腳本，預設 `false`。上傳的新版本附的檔案（`SKILL.md` 以外）有變動時改回 `false` |
| `preapprove_tools` | boolean | 技能啟用後，`allowed_tools` 列出的工具在該次提問中是否不再要求核准，預設 `false`，見下方「工具免核准」 |
| `allowed_user_ids` | array \| null | 可使用此技能的帳號 id；`null` 表示所有使用者，空陣列表示沒有人（例如清單中的帳號都已刪除） |
| `metadata` | object | `SKILL.md` 的 `metadata`，值一律轉成字串 |
| `warnings` | array | 解析時發現、但不影響載入的問題 |
| `is_enabled` | boolean | 是否提供給 Agent |
| `files_present` | boolean | `SKILLS_DIR/<name>/SKILL.md` 是否存在；不存在時技能不會提供給 Agent |
| `created_at` / `updated_at` | string | 時間戳記 |

**工具免核准**：`preapprove_tools` 為 `true` 時，技能在一次提問中啟用（模型呼叫 `activate_skill` 或訊息以 `/技能名稱` 開頭）後，`allowed_tools` 列出的工具在該次提問的其餘過程中不再要求核准。

- **`run_skill_script`**：只限這個技能的腳本。
- **仍要核准**：`delete_conversation_file`，以及讀過內部資料後以 `web_fetch` 開啟內文中的網址。
- **不生效**：伺服器上的 `SKILL.md` 被直接修改，列出的工具和 `allowed_tools` 不同時。

下列情況自動改回 `false`：

- 上傳的新版本列出不同的工具。
- `allowed_tools` 列出的 API 工具新增、改變呼叫的目標（方法、網址或工作流程）或刪除，或列出的 MCP 工具在探索後新增或修改；同時寫入安全事件 `SKILL_PREAPPROVAL_REVOKED`。

## GET /api/skills/enabled

需登入。列出啟用、檔案存在且呼叫者可使用（`allowed_user_ids` 為 `null` 或包含呼叫者）的技能，供輸入框的 `/` 技能提示使用。限定給其他帳號的技能也不會出現在呼叫者的 Agent 工具中，啟用、讀取或執行時一律拒絕。

**回應**：`{"status": "success", "skills": [{"name": "meeting-minutes", "description": "…"}]}`

## GET /api/skills

**回應**：`{"status": "success", "total": 1, "skills": [技能物件, ...]}`，依名稱排序。

## GET /api/skills/{skill_id}

**回應**：`{"status": "success", "skill": {...}}`；找不到時回傳 `404` `找不到該技能`。`skill` 在技能物件之外另有：

- `body`：`SKILL.md` 內文。讀不到時為 `null` 並附 `load_error`，內容為固定的說明與錯誤代碼，完整原因只寫入伺服器日誌。
- `resources`：`SKILL.md` 以外的檔案相對路徑，最多 100 個。
- `resources_truncated`：清單是否截斷。

## POST /api/skills/upload

`multipart/form-data`，最多 10 MiB。不壓縮、直接上傳資料夾見 [`POST /api/skills/upload-folder`](#post-apiskillsupload-folder)。

- 欄位 `file`：技能目錄的 `.zip`（`SKILL.md` 在根目錄或唯一的頂層目錄中；副檔名 `.skill` 也視為 zip），或單一 `SKILL.md`。
- 查詢參數 `replace`（預設 `false`）：為 `true` 時取代同名技能的整個目錄。

下列內容不合規，不會安裝：

- **`name`**：必須是小寫英數與連字號、最多 64 字、不以連字號開頭或結尾、不含連續連字號。
- **`description`**：必填。
- **frontmatter**：最多 16,384 字，不可使用 YAML 別名（`*名稱`）。
- **壓縮檔的路徑**：不可含絕對路徑、`..`、含冒號的路徑段落（磁碟代號、NTFS 替代資料流）或符號連結。
- **大小**：解壓後最多 500 個檔案、50 MiB，`SKILL.md` 最多 256 KiB。
- **檔名大小寫**：檔名只差大小寫的檔案，在不分大小寫的檔案系統（Windows、macOS）上無法安裝。

`name` 與頂層目錄名不同、欄位超過規格長度、未知的 frontmatter 欄位等問題列入 `warnings`，技能照常安裝。

**回應**：`{"status": "success", "message": "已安裝技能「meeting-minutes」", "skill": 技能物件}`

- 取代了既有的同名技能時，`message` 為 `已更新技能「…」`。
- 因為附的檔案有變動而關閉腳本執行時，`message` 後面接 `。技能附的檔案有變動，已關閉腳本執行，確認內容後請到技能設定重新開啟`。

| 狀態碼 | 情況 |
|---|---|
| `400` | 不合規，附上原因 |
| `409` | `已存在同名技能：<名稱>`：`replace` 為 `false` |
| `401`、`403`、`408`、`413` | 兩個上傳端點都在讀取本文前檢查帳號，見 [大型請求本文](../api.md#大型請求本文) |

## POST /api/skills/upload-folder

`multipart/form-data`，每個檔案一個 `files` 欄位，檔名為檔案在所選資料夾中的相對路徑（含資料夾本身的名稱，例如 `skills/pdf/SKILL.md`，即瀏覽器的 `webkitRelativePath`）。**查詢參數**：`replace`，與 [`POST /api/skills/upload`](#post-apiskillsupload) 相同。

每個含 `SKILL.md` 的目錄各安裝成一個技能，因此可上傳單一技能的資料夾，或內含多個技能的資料夾（例如 `~/.agents/skills`）。

- **其他 `SKILL.md`**：技能目錄內的視為該技能的檔案，不另外安裝。
- **不安裝的檔案**：不在任何技能目錄內的檔案，以及路徑段落為 `.git`、`__MACOSX`、`.DS_Store` 的檔案。
- **上限**：整個資料夾（含略過的檔案）最多 1000 個檔案、50 MiB；每個技能最多 500 個檔案。
- **其餘規則**：與 [`POST /api/skills/upload`](#post-apiskillsupload) 相同。

逐一安裝：不合規、與資料夾中其他技能同名、或同名技能已存在且 `replace` 為 `false` 的技能會略過，其他技能照常安裝。

**回應**：`{"status": "success", "message": "已安裝 20 個技能，略過 2 個", "skills": [技能物件, ...], "skipped": [{"path": "skills/ui-styling", "reason": "已存在同名技能：ui-styling", "conflict": true}]}`

- 只有一個技能且成功時，`message` 與 [`POST /api/skills/upload`](#post-apiskillsupload) 相同；有技能因為附的檔案變動而關閉腳本執行時，附上相同的說明。
- 每個安裝的技能各寫入一筆安全事件 `ADMIN_SKILL_INSTALLED`，`scripts_disabled` 記錄是否因此關閉腳本執行。

| 狀態碼 | 情況 |
|---|---|
| `400` | 路徑含絕對路徑、`..` 或含冒號的段落，整個請求不處理 |
| `400` | `無法讀取上傳的資料夾，一次最多 1000 個檔案` |
| `400` | `資料夾超過 50 MiB` |
| `400` | `資料夾中找不到 SKILL.md` |
| `409` | 沒有任何技能安裝成功，而且全部因同名技能已存在而略過 |
| `400` | 其他沒有任何技能安裝成功的情況 |

沒有任何技能安裝成功時，只有一個技能的 `detail` 為該技能的原因，多個時為 `沒有安裝任何技能：<路徑>：<原因>；…`。

## PATCH /api/skills/{skill_id}/toggle

**回應**：`{"status": "success", "is_enabled": false, "message": "技能已停用"}`。成功時寫入安全事件 `ADMIN_SKILL_SETTINGS_UPDATED`（技能名稱與啟用狀態）。

## DELETE /api/skills/{skill_id}

刪除資料庫紀錄與技能目錄。**回應**：`{"status": "success", "message": "已刪除技能「meeting-minutes」"}`。成功時寫入安全事件 `ADMIN_SKILL_DELETED`（技能名稱）。

## PATCH /api/skills/{skill_id}/settings

設定腳本執行、工具免核准與可使用的帳號，只需帶入要變更的欄位。

| 欄位 | 型態 | 說明 |
|---|---|---|
| `allow_scripts` | boolean | 是否允許執行腳本（見上方「腳本執行」） |
| `preapprove_tools` | boolean | `allowed_tools` 列出的工具是否免核准（見[技能物件](#技能物件)） |
| `allowed_user_ids` | array | 可使用此技能的帳號 id；空陣列表示所有使用者（存為 `null`） |

**回應**：`{"status": "success", "message": "技能設定已更新", "skill": 技能物件}`。成功時寫入安全事件 `ADMIN_SKILL_SETTINGS_UPDATED`。

| 狀態碼 | 情況 |
|---|---|
| `400` | `找不到使用者：<id>`：`allowed_user_ids` 含不存在的帳號 |
| `409` | `技能正在更新，請重新整理後再設定`：有技能正在安裝、更新或刪除 |

刪除帳號時，該帳號會從每個技能的 `allowed_user_ids` 中移除；清單因此變成空的技能不會改為所有人可用，而是沒有人能使用。