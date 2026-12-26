# Upgrade Guide

[繁體中文](upgrading.md) | [English](upgrading_en.md)

> Steps for upgrading an existing deployment and rolling it back, with troubleshooting. The [CHANGELOG](../CHANGELOG_en.md) lists every change in each version. Older upgrade paths (2.x to 7.0.0) are in [Upgrading from Older Releases](upgrading-legacy_en.md).

## Contents

- [Upgrading from 2026.12.2 to 2026.12.3](#upgrading-from-2026122-to-2026123)
- [Upgrading from 2026.12.1 to 2026.12.2](#upgrading-from-2026121-to-2026122)
- [Upgrading from 2026.12.0 to 2026.12.1](#upgrading-from-2026120-to-2026121)
  - [New required variable (every environment)](#new-required-variable-every-environment)
  - [New required variable (`deploy/`)](#new-required-variable-deploy)
  - [Checks before upgrading](#checks-before-upgrading)
  - [Deployment host](#deployment-host)
  - [Database](#database)
  - [Settings to handle after upgrading](#settings-to-handle-after-upgrading)
  - [Programs that call the API themselves](#programs-that-call-the-api-themselves)
  - [Changes users will notice](#changes-users-will-notice)
  - [Rolling back to 2026.12.0](#rolling-back-to-2026120)
- [Upgrading from 12.0.0 to 2026.12.0](#upgrading-from-1200-to-2026120)
- [Upgrading from 11.1.0 to 12.0.0](#upgrading-from-1110-to-1200)
- [Upgrading from 11.0.2 to 11.1.0](#upgrading-from-1102-to-1110)
- [Upgrading from 11.0.1 to 11.0.2](#upgrading-from-1101-to-1102)
- [Upgrading from 11.0.0 to 11.0.1](#upgrading-from-1100-to-1101)
- [Upgrading from 10.0.1 to 11.0.0](#upgrading-from-1001-to-1100)
  - [Incompatible chat API changes](#incompatible-chat-api-changes)
  - [Deployment and operations](#deployment-and-operations)
  - [Rolling back to 10.0.1](#rolling-back-to-1001)
- [Upgrading from 10.0.0 to 10.0.1](#upgrading-from-1000-to-1001)
- [Upgrading from 9.1.1 to 10.0.0](#upgrading-from-911-to-1000)
  - [New required settings and defaults](#new-required-settings-and-defaults)
  - [API version of Claude connections](#api-version-of-claude-connections)
  - [Image versions (`deploy/`)](#image-versions-deploy)
  - [Rolling back to 9.1.1](#rolling-back-to-911)
- [Upgrading from 9.1.0 to 9.1.1](#upgrading-from-910-to-911)
- [Upgrading from 9.0.1 to 9.1.0](#upgrading-from-901-to-910)
  - [Steps](#steps)
  - [Behavior changes after upgrading](#behavior-changes-after-upgrading)
  - [Rolling back to 9.0.1](#rolling-back-to-901)
- [Upgrading from 9.0.0 to 9.0.1](#upgrading-from-900-to-901)
- [Upgrading from 8.14.3 to 9.0.0](#upgrading-from-8143-to-900)
  - [`.env` changes](#env-changes)
  - [With `deploy/`](#with-deploy)
  - [Without Docker](#without-docker)
  - [Behavior changes](#behavior-changes)
  - [Rolling back to 8.14.3](#rolling-back-to-8143)
  - [Troubleshooting after upgrading to 9.0.0](#troubleshooting-after-upgrading-to-900)
- [Upgrading from 8.14.2 to 8.14.3](#upgrading-from-8142-to-8143)
- [Upgrading from 8.14.1 to 8.14.2](#upgrading-from-8141-to-8142)
- [Upgrading from 8.14.0 to 8.14.1](#upgrading-from-8140-to-8141)
- [Upgrading from 8.13.0 to 8.14.0](#upgrading-from-8130-to-8140)
- [Upgrading from 8.12.2 to 8.13.0](#upgrading-from-8122-to-8130)
- [Upgrading from 8.12.1 to 8.12.2](#upgrading-from-8121-to-8122)
- [Upgrading from 8.12.0 to 8.12.1](#upgrading-from-8120-to-8121)
- [Upgrading from 8.11.0 to 8.12.0](#upgrading-from-8110-to-8120)
- [Upgrading from 8.10.0 to 8.11.0](#upgrading-from-8100-to-8110)
- [Upgrading from 8.9.1 to 8.10.0](#upgrading-from-891-to-8100)
- [Upgrading from 8.9.0 to 8.9.1](#upgrading-from-890-to-891)
- [Upgrading from 8.8.0 to 8.9.0](#upgrading-from-880-to-890)
- [Upgrading from 8.7.0 to 8.8.0](#upgrading-from-870-to-880)
- [Upgrading from 8.6.0 to 8.7.0](#upgrading-from-860-to-870)
- [Upgrading from 8.5.1 to 8.6.0](#upgrading-from-851-to-860)
- [Upgrading from 8.5.0 to 8.5.1](#upgrading-from-850-to-851)
- [Upgrading from 8.4.0 to 8.5.0](#upgrading-from-840-to-850)
- [Upgrading from 8.3.0 to 8.4.0](#upgrading-from-830-to-840)
- [Upgrading from 8.2.2 to 8.3.0](#upgrading-from-822-to-830)
- [Upgrading from 8.2.1 to 8.2.2](#upgrading-from-821-to-822)
- [Upgrading from 8.2.0 to 8.2.1](#upgrading-from-820-to-821)
- [Upgrading from 8.1.0 to 8.2.0](#upgrading-from-810-to-820)
- [Upgrading from 8.0.x to 8.1.0](#upgrading-from-80x-to-810)
- [Upgrading from 7.0.0 to 8.0.0](#upgrading-from-700-to-800)
  - [New required `.env` settings](#new-required-env-settings)

## Upgrading from 2026.12.2 to 2026.12.3

Released 2026-12-27; see the [CHANGELOG](../CHANGELOG_en.md#2026123---2026-12-27). API connections have four new providers, and connections to compatible APIs can leave out the reasoning effort.

- **What to do**: update the frontend and the backend together; with `deploy/`, rebuild the images as usual. Then ask users to reload pages they already have open.
- **No action needed**: `.env` and `deploy/.env` do not change. On startup, the backend adds an `omit_reasoning_effort` column to the `llm_connections` table; existing connections behave as before.
- **Programs that call the API themselves**: responses for API connections and chat models have a new `omit_reasoning_effort` field, and the provider list has a new `can_omit_reasoning_effort` field; both can be ignored.
- **Rolling back to 2026.12.2**: delete `cloudflare`, `openrouter`, `perplexity`, and `groq` connections first, then switch back to the older code. The new column can stay; connections set to leave out the reasoning effort send it again.

## Upgrading from 2026.12.1 to 2026.12.2

Released 2026-12-25; see the [CHANGELOG](../CHANGELOG_en.md#2026122---2026-12-25). This release improves the web page files that the research assistant makes and the web page preview.

- **What to do**: update the frontend and the backend together; with `deploy/`, rebuild the images as usual. Then ask users to reload pages they already have open.
- **No action needed**: `.env`, `deploy/.env`, and the database do not change.
- **Web page files made before the upgrade**: they do not change; the preview lists the sites it did not load from. To have one display properly in the preview, ask the research assistant to make it again or to edit it.
- **Programs that call the file preview endpoint themselves**: the JSON of web page files has a new `outside_hosts` field, which can be ignored.
- **When vLLM serves the model**: the output limit of the model server can cut off very long web pages; raise `max_new_tokens` on the model server, see [Connecting vLLM](configuration_en.md#connecting-vllm).
- **Rolling back to 2026.12.1**: switch back to the older code.

## Upgrading from 2026.12.0 to 2026.12.1

Released 2026-12-25; see the [CHANGELOG](../CHANGELOG_en.md#2026121---2026-12-25).

- **Every environment**: add `EMAIL_ENABLED` to `.env`.
- **With `deploy/`**: also add `FRONT_PROXY_IP` to `deploy/.env`.
- **Frontend and backend**: update them together, then ask users to reload pages they already have open.
- **Database**: the backend updates it when it starts.

### New required variable (every environment)

`EMAIL_ENABLED` decides whether letters are sent to verify users' email addresses. Add it to `backend/.env` when you run the backend directly, and to `deploy/.env` with `deploy/`. Without it the backend does not start and reports `Field required`.

1. If you do not need email, run this in the directory that contains `.env`; registration then works as before:

   ```bash
   printf '\nEMAIL_ENABLED=false\n' >> .env
   ```

2. If you need email, set `EMAIL_ENABLED=true` instead and fill in the variables below; see [configuration reference: sending email](configuration_en.md#sending-email). You can also start with `false` and turn it on later.
   - `PUBLIC_URL`: the address users open the site at; with `deploy/` it is the same as `PUBLIC_ORIGIN`.
   - `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY`, and `EMAIL_FROM`.
   - `SMTP_USERNAME` and `SMTP_PASSWORD`: only if the mail server needs a sign-in.

   After the upgrade, send a test letter with `scripts/send_test_email.py`.

### New required variable (`deploy/`)

Without the `FRONT_PROXY_IP` line, `docker compose` refuses to start.

1. Without a reverse proxy in front, add the variable with an empty value, in the `deploy/` directory:

   ```bash
   printf '\nFRONT_PROXY_IP=\n' >> .env
   ```

2. With a reverse proxy in front (for example to serve AskMiao over HTTPS), set it to the source address the proxy uses when it connects to the `web` container. The value differs between a proxy on the same host and one on another host; see [deployment guide: serving over HTTPS](deployment_en.md#serving-over-https). When the proxy runs on the same host, also write `WEB_PORT` so that only the host itself can connect, for example `127.0.0.1:8080`.
3. Check the reverse proxy's settings against the same section:
   - It fills in `X-Forwarded-For` and `X-Forwarded-Proto` itself.
   - It accepts 120 MiB request bodies only on the four upload paths, with request buffering turned off there.

Leaving it empty while a reverse proxy is in front still works, but all users then share the rate limit, per-address login throttling, and the registration limit; when AskMiao is served over HTTPS, OAuth for MCP cannot be completed either.

### Checks before upgrading

1. Back up the database and files as described in [deployment guide: data and backups](deployment_en.md#data-and-backups).
2. Count the documents whose indexing has not finished:

   ```bash
   docker compose exec postgres psql -U postgres chatbot -c "SELECT count(*) FROM documents WHERE is_processed IS NOT TRUE"
   ```

   If the result is not 0, the chunks of these documents are deleted on the first start and created again in the background, and searches cannot find the documents until that is done. If there are many, upgrade outside busy hours or delete the documents you no longer need first.

   Run the query again after upgrading; the number should drop to 0. If it does not go down, see [troubleshooting](troubleshooting_en.md#backend-startup).
3. If you want to keep the current container logs, export them first with `docker compose logs > filename`: all four containers are created again, which removes the logs of the old ones.

### Deployment host

- **Memory limit**: where `BACKEND_MEMORY_LIMIT` was set by the earlier estimate, raise the value in `deploy/.env` by 1 GiB before you run the command below. Document parsing keeps up to 4 idle processes and 1 spare one, which adds about 0.7 GiB to the backend's usual memory use, so the estimate is now the usual use before the upgrade plus 5 GiB (4 GiB before). The [deployment guide](deployment_en.md#2-generate-deployenv) lists the cases that need more.
- **Updating the containers**: while no answer is being generated, update the code and run `docker compose up -d --build` as usual; answers that are not finished when the backend stops are not saved. The logging settings change, so all four containers are created again, including `postgres`; the data is in volumes and is not affected.
- **Container logs**: each container keeps only its latest five 10 MB log files. `deploy/docker-compose.yml` now names the `json-file` logging driver, so a driver set in the host's `daemon.json` no longer applies to these four containers; edit `x-logging` if you collect logs centrally.
- **Security records**: admin operations are now recorded in `security-admin.log` instead of `security.log`. Adjust any program that reads these files.
- **Health check**: `GET /health` has a new `security_log` field with the value `ok` or `failing`; the status code and `status` stay the same.

### Database

The backend makes these changes when it starts; no migration needs to be run by hand:

- **New columns**: `revoked_tokens.revoked_at`, `documents.index_attempts`, and `users.email_verified_at`. `email_verified_at` is empty for existing accounts, which means that the email address is unverified; they can sign in and work as before.
- **Case-insensitive unique indexes**: created on user names and emails. If existing accounts differ only in case, the backend skips that index and lists the column and the account ids in the log. On the Admin page, change the item the log names (the user name or the email address) to a different value and restart, and the index is created.
- **Approval settings of tools**: tools whose `requires_approval` has no value get the default. Custom API tools using `GET`, `HEAD`, or `OPTIONS` need no approval; API tools using other methods and MCP servers do, and start asking the user after the upgrade. Tools and servers that already have a value do not change.
- **Personal API connections**: those whose owner's account no longer exists are deleted, and the log says how many. Only old SQLite databases can contain them.

### Settings to handle after upgrading

1. **OAuth for MCP**: for each server whose client_id was entered by an admin, edit the server, put the authorization server that issued that client_id in 「授權伺服器（發行者）」 (authorization server, issuer), then authorize again. Saving the issuer clears the current authorization, so do this when you can authorize again right away; until then, tokens already issued keep working and are still refreshed. Servers that obtain their client automatically are not affected.
2. **Arazzo workflows**: import all of them again.
   - Until then, they ask before they run even if they are set not to require approval, and their credentials are sent only to the host of the first step, so steps on other hosts that need authentication fail.
   - Once imported again, a workflow's credentials go to the host of the first step that needs authentication, and workflows that can reach a writing method require approval by default.
3. **Imported API tools**: existing tools run without being imported again. Act only in these cases:
   - The result is 「工具參數無效」 (invalid tool parameters): import the tool again, or add the declaration to `parameters_schema` for a tool you created yourself. Object parameters in the path, query string, cookies, and forms are now checked against their declaration, and the request is not sent when an object has undeclared fields or the parameter is declared as another type (for example, the older release stored some nullable objects as text).
   - The model should see updated parameter descriptions: import the tool again.
   - The spec uses YAML aliases (`*name`): it cannot be imported; expand them into full content first.
   - A custom tool's name starts with `mcp_` or matches a built-in tool: it is no longer offered to the model, and the backend log lists the name. Import or create it again, then delete the old one.
4. **Entering credentials again**: the note shown after an import lists these two kinds of tools separately.
   - Importing again or editing gave the tool another scheme, host, or port: the stored credentials are cleared and must be entered again. The same applies when editing changes the OAuth2 token URL.
   - The tool was imported again for the same host without new credentials: all of its stored authentication settings are kept, and a new token URL or scope in the spec is not applied; change them by hand if needed.
5. **Skills that skip approval**: finish the items above first, then look at the skills. When a tool that a skill lists changes in one of these ways, "技能列出的工具免核准" (tools the skill lists skip approval) is switched off for that skill. The note on the page names the skills, and an admin turns it on again after checking.
   - An API tool is added, deleted, or given another method, URL, or workflow. An Arazzo workflow always counts as changed the first time it is imported again after the upgrade.
   - Discovering an MCP server again finds new or changed tools.
6. **`SKILL.md` of skills**
   - The frontmatter may not use YAML aliases (`*name`) and may be at most 16,384 characters long. Skills that break these rules cannot be loaded; rewrite them and upload them again.
   - Updating a skill with changed scripts or resource files switches off "允許執行技能內的腳本" (allow running the skill's scripts), until an admin has checked them and turns it on again.
7. **Names and number of MCP tools**
   - MCP tools that end up with the same name get an 8-character suffix. If a skill's `allowed-tools` lists the old name, change it.
   - Each server can have at most 128 tools; the rest are skipped, and the note shown after discovery says how many.
   - The tool definitions of all enabled servers together can have at most 120,000 characters, which applies right after the upgrade. Tools that do not fit are not offered to the model, and the backend log names some of them; if this happens, turn off servers you do not need.

### Programs that call the API themselves

**All requests**

- Each item of a `422` response has only `type`, `loc`, and `msg`, without `input` and `ctx`, and there are at most 20 items.
- `multipart/form-data` with a `charset` other than utf-8 gets `400`.
- Without a valid login, `/api/chat/send`, `/api/documents/upload`, `/api/skills/upload`, and `/api/skills/upload-folder` return `401` before reading the body; the last three likewise return `403` to users who are not admins. Uploads that are too slow get `408`.

**Sign-in and accounts**

- `POST /api/auth/refresh` returns `503` instead of `401` for an internal server error; only `401` means the user has to sign in again.
- Sending an old refresh token more than 30 seconds after it was exchanged, or calling `POST /api/auth/logout`, ends the whole session: every token from that login stops working (`401`). Have each program sign in separately instead of sharing tokens.
- `PUT /api/auth/me` needs `current_password` to change the email address; without it, or with a wrong password, it returns `400`. The response has a new `verification_sent` field.
- User profiles have a new `email_verified` field, and `GET /api/auth/registration` has a new `email_verification` field.
- With `EMAIL_ENABLED=true`, `POST /api/auth/register` returns `400`; use `POST /api/auth/register/email` and `POST /api/auth/register/complete` instead. `PUT /api/auth/me` only sends a verification letter, and the address changes once it is confirmed with `POST /api/auth/me/email/confirm`.

**API tools and MCP**

- When an edit gives a custom API tool a new scheme, host, port, or OAuth2 token URL, or gives an MCP server's URL a new scheme, host, or port, send the complete credentials (`headers` for MCP servers). Sending `••••••••` back gets `400`; stored credentials that are not sent are cleared.
- After `PUT /api/mcp/servers/{server_id}` changes `transport_type`, `command`, `args`, or `url`, call `POST /api/mcp/servers/{server_id}/discover` before the model can use the server's tools. Discovery sets `requires_approval` back to `true`, so switch approval off after discovery if you need to.
- When filling in `oauth_client` for an MCP server, send `client_issuer` as well; without it, OAuth authorization cannot be started (`400`).
- `POST /api/api-tools/import` applies the shared credentials (`global_headers`, `global_auth_type`, `global_auth_config`) only to tools with the same scheme, host, and port as `global_base_url`; without `global_base_url`, only when all tools are on one host.
  - Other tools are still imported with `200` and are named in `credentials_not_applied`; put their credentials in each tool's `headers` and `auth_config`.
  - If any tool name starts with `mcp_` or matches a built-in tool, the whole import gets `400`.

**Chats and files**

- The `arguments` of `step_start`, `step_end`, and `research_trace` are shortened when they exceed 8,000 characters; those of `approval_required` stay complete.
- The `approval_required` event has a new `kind`, `web_link`: opening a URL found in content, with the site's host as `target`. Treat a `kind` you do not know like any other approval.
- The preview link of a web page file (`/api/chat/files/{file_id}/view`) needs the cookie that was set when the link was obtained, so it works only in the same browser; when the browser connects over HTTPS or to localhost, the link must also be opened in an iframe. Anything else gets `403`.

**New limits**

- `POST /api/auth/register` allows at most 100 requests per hour from one source address, and changing the email (`PUT /api/auth/me`) at most 20 per hour for one account; more get `429`.
- These cases also get `429`:
  - Too many wrong current passwords (`POST /api/auth/change-password`, `PUT /api/auth/me`).
  - More than 2 connection tests or model queries at once.
  - More than 10 connections following one answer.
  - Attachments of questions still being answered that add up to too much on `/api/chat/send`.
  - Previews of conversation files or knowledge base documents when the user already has 8 files being processed or waiting, or when the wait for a processing slot exceeds 120 seconds.
- More than 20 personal API connections get `400`.
- When storage is full, `POST /api/chat/send` returns `413`, now also without attachments.

See the [API reference](api_en.md) for the format of each endpoint.

### Changes users will notice

- **Signing in**
  - Users who are signed in stay signed in.
  - Failed logins now first pause only logins to the same account from the same source address, see [troubleshooting](troubleshooting_en.md#accounts-sign-in-and-rate-limits); a wrong current password when changing the password or the email address counts as well.
  - Signing out, switching accounts, or changing the password in one tab takes the other tabs of the same browser back to the sign-in page, and drafts that were not sent are lost.
- **Email address**: users can change it on the profile page, with their current password. With `EMAIL_ENABLED=true`, registering and changing the address both need the link in a letter; existing accounts show 「未驗證」 (unverified) until the user completes verification with 「寄驗證信」 (send verification letter).
- **Storage**: the limit of 200 MiB per user now covers every question, answer, research trace, attachment, and conversation file. Users close to the limit may have to delete conversations or files before they can ask again.
- **Answers**: when an account is disabled, its password changes, or access to the API connection is withdrawn, an answer in progress stops within about 3 seconds and is not saved.
- **Web access**
  - With `BLOCK_WEB_TOOLS_AFTER_KB=true`, the web tools are no longer used after a custom API, MCP, or a skill script was used, or conversation files were listed or edited, within the same question. Searching the knowledge base, reading file contents, and attachments block them as before.
  - URLs that appear only in page or document text can be read at most 20 times per question.
  - Once the question has read the knowledge base, an attachment (those of earlier questions included), or an external tool's result, a confirmation card is shown before such a URL is opened; after a denial, the same site is not asked about again in that question.
- **Approval**: 「這次提問都允許」 (allow for this question) covers only the same script for skill scripts, and only the same item for MCP resources and prompts. The approval card marks invisible characters.
- **Files**: one file per user is processed at a time and the others wait; the PDF preview shows 50 pages at a time. Very long answers appear as plain text first and get their formatting once parsed.
- **Personal API connections**: at most 20 per user. Users who already have more can keep using them but cannot add any. Each user can run at most 2 connection tests or model queries at once.
- **Admins**
  - When a Bearer token is entered for an OpenAPI import, tick the hosts it may be sent to.
  - OAuth for MCP first shows the authorization server, and the authorization page opens after you press 「前往授權」 (go to authorization).
  - When discovering an MCP server again finds new or changed items, the server requires approval again.
  - After an MCP server's transport, command, arguments, or URL is changed, its tool list is emptied and it must be discovered again before use.
  - When the scheme, host, or port of an MCP server's URL changes, its stored header credentials are cleared and must be entered again.
- **Knowledge base documents**: files whose extracted text is longer than `MAX_FILE_SIZE_MB` × 1,048,576 characters cannot be uploaded, except data files that are split into records. Such documents already in the knowledge base can still be searched, but rebuilding the index reports them as failed and keeps their existing chunks.

See [configuration reference: resource limits](configuration_en.md#resource-limits) for every limit.

### Rolling back to 2026.12.0

1. Before rolling back, delete every Arazzo workflow that calls several hosts and was imported, or imported again, after the upgrade: the older release sends the same credentials to every host in the workflow. If you still need it after rolling back, import it and enter its credentials again, and first make sure that every host may receive them.
2. Before rolling back, look for `REFRESH_TOKEN_REUSED` events in `security.log`, and change or reset the password of accounts whose `session_ended` is `true`: the older release does not recognize tokens that were revoked by session, so they work again until they expire (7 days by default).
3. Switch back to the 2026.12.0 code and run `docker compose up -d --build` in `deploy/`; roll back the frontend and the backend together. The four containers are created again once more.
   - `EMAIL_ENABLED`, `PUBLIC_URL`, `SMTP_*`, and `EMAIL_FROM` in `.env` and `FRONT_PROXY_IP` in `deploy/.env` are ignored, and `WEB_PORT` does not need to change back.
   - The new columns, including `users.email_verified_at`, are ignored; the approval settings that were filled in and the approval waivers that were switched off stay as they are.
   - The older release sends no letters: links already sent cannot be used, and registration no longer verifies email addresses.
   - Records written to `security-admin.log` in the meantime stay there; the older release writes admin operations to `security.log` again.
4. The case-insensitive unique indexes stay, and the older release returns `500` when it creates an account that differs from another only in case. Drop the indexes only if you need such accounts:

   ```bash
   docker compose exec postgres psql -U postgres chatbot -c "DROP INDEX IF EXISTS uq_users_username_lower, uq_users_email_lower"
   ```

5. If email was turned on, the older release does not update the verification state when an address changes. Before upgrading again later, clear it so that users verify their address again:

   ```bash
   docker compose exec postgres psql -U postgres chatbot -c "UPDATE users SET email_verified_at = NULL"
   ```

## Upgrading from 12.0.0 to 2026.12.0

Released 2026-12-23; see the [CHANGELOG](../CHANGELOG_en.md#2026120---2026-12-23). Versions are year.month.number from this release on, and 2026.12.0 is the release right after 12.0.0.

- **What to do**: update the frontend and the backend together; with `deploy/`, rebuild the images as usual. Then go through the items below.
- **No action needed**: `.env` and `deploy/.env`.

### Changes to handle

1. **Programs that call the preview token endpoint themselves**: the body of `POST /api/chat/files/{file_id}/view-token` must include `run_scripts`; see the [chat API](api/chat_en.md). Deployments that only use the built-in chat page need no changes.
2. **Skills that skip approval**: `allowed-tools` in `SKILL.md` no longer skips approval on its own, and this is off for every existing skill. For a skill you trust, an admin turns on "技能列出的工具免核准" (tools the skill lists skip approval) under "AI Tools → Skills", in that skill's "權限與相容性" (permissions and compatibility).
3. **Parameter names of MCP tools**: a tool whose parameter names contain spaces or punctuation is skipped, and the backend log says which one.

### Deployment host

- **Landlock**: keeping the document parsing processes away from other files needs a kernel with Landlock enabled. Run `cat /sys/kernel/security/lsm`; the output contains `landlock` when it is. AskMiao runs without it, but the backend log shows a warning.
- **Container privileges**: all four containers are barred from gaining new privileges, and the backend drops every Linux capability. If you changed `deploy/docker-compose.yml` yourself, check that what you added does not need them.
- **Access log**: the access log in `deploy/nginx.conf` no longer contains query strings, which takes effect once the web image is rebuilt. You can configure your own reverse proxy the same way.

### Database

The backend adds the `preapprove_tools` column to `agent_skills` at startup; nothing needs to be done by hand.

### Rolling back to 12.0.0

Switch back to the 12.0.0 code. `.env` needs no changes, and the extra `preapprove_tools` column is ignored. After rolling back, `allowed-tools` in a skill skips approval on its own again.

## Upgrading from 11.1.0 to 12.0.0

Released 2026-12-22; see the [CHANGELOG](../CHANGELOG_en.md#1200---2026-12-22). This release moves document parsing into separate processes and gives the backend container a memory limit.

- **What to do**: with `deploy/`, add `BACKEND_MEMORY_LIMIT` to `deploy/.env`.
- **No action needed**: the database schema and the API format do not change. Environments that run the backend directly, without `deploy/`, need no `.env` changes.

### New required variable (`deploy/`)

1. Before upgrading, check the backend's usual memory use from the `deploy/` directory:

   ```bash
   docker stats --no-stream $(docker compose ps -q backend)
   ```

2. Add 4 GiB for document parsing to that figure, and put the result in `deploy/.env` as `BACKEND_MEMORY_LIMIT`. For example, use `6g` when the backend normally takes 1.5 GiB:

   ```bash
   printf '\nBACKEND_MEMORY_LIMIT=6g\n' >> .env
   ```

3. After updating the code, run `docker compose up -d --build` as usual. Without `BACKEND_MEMORY_LIMIT`, `docker compose` refuses to start.

### Limits on parsing documents

Documents already in the knowledge base are not affected and need no new upload or index rebuild. A file that goes past these limits is reported as one that could not be processed; see [resource limits](configuration_en.md#resource-limits) for every limit:

- Chat attachments, previews, and the file tools: at most 60 seconds and 1 GiB per file.
- Admin uploads: at most 600 seconds and 2 GiB per file.

### Rolling back to 11.1.0

Switch back to the 11.1.0 code. The extra `BACKEND_MEMORY_LIMIT` in `deploy/.env` is ignored, and the database needs no attention.

## Upgrading from 11.0.2 to 11.1.0

Released 2026-12-21; see the [CHANGELOG](../CHANGELOG_en.md#1110---2026-12-21).

- **What to do**: with `deploy/`, rebuild the images as usual.
- **No action needed**: `.env` and the API format do not change. The new password rules apply only to passwords set from now on, and existing passwords keep working.
- **Tokens logged out before the upgrade**: the old revocation list lived in memory, and the restart during the upgrade empties it one last time, so these tokens work again until their original expiry. To invalidate an account's tokens right away, change or reset that account's password.
- **Database**: at startup the backend creates the `revoked_tokens` table, which holds the hashes of revoked tokens.
- **Rolling back to 11.0.2**: switch back to the older code; the `revoked_tokens` table stays but is no longer used.

## Upgrading from 11.0.1 to 11.0.2

Released 2026-12-16; see the [CHANGELOG](../CHANGELOG_en.md#1102---2026-12-16). This release fixes attachments that could not be added to a chat when AskMiao was opened over HTTP, and only the frontend changes.

- **What to do**: with `deploy/`, rebuild the images as usual.
- **No action needed**: `.env`, the database, and the API do not change. The intro site and its video watch page are published through GitHub Pages and do not affect existing deployments.
- **Rolling back to 11.0.1**: switch back to the older code.

## Upgrading from 11.0.0 to 11.0.1

Released 2026-12-05; see the [CHANGELOG](../CHANGELOG_en.md#1101---2026-12-05). This release fixes `web_fetch` and search results missing the body text of some pages, and reports PDFs and HTTP errors separately.

- **What to do**: with `deploy/`, rebuild the images as usual.
- **No action needed**: `.env`, the database, and the API do not change.
- **HTML files in the knowledge base**: uploads use the same conversion as `web_fetch` (HTML comments skipped, `<title>` on a line of its own). Rebuild the index once if existing HTML documents should pick it up; they keep working without it.
- **Rolling back to 11.0.0**: switch back to the older code.

## Upgrading from 10.0.1 to 11.0.0

Released 2026-12-05; see the [CHANGELOG](../CHANGELOG_en.md#1100---2026-12-05).

- **What to do**: with `deploy/`, rebuild the images as usual. Clients that call [`POST /api/chat/send`](api/chat_en.md#post-apichatsend) themselves must be updated as described in the next section.
- **No action needed**: `.env` and the database schema do not change. Deployments that only use the built-in chat page need no changes.

### Incompatible chat API changes

1. **Closing the connection no longer stops the answer**: the answer is generated by a background task in the backend and saved as usual.
   - To stop it, call [`POST /api/chat/conversations/{conversation_id}/generation/stop`](api/chat_en.md#post-apichatconversationsconversation_idgenerationstop).
   - Each user's 2 concurrent answers are freed only when an answer ends. A client that cancels by closing the connection keeps holding a slot and gets `429` on its next message.
2. **How a stream ends**: every stream ends with exactly one of `done`, `error`, or `stopped`. A stopped answer sends the new `stopped` event, and no assistant message is saved.
3. **Dropped model connections**
   - When no answer text was produced, the stream now sends `error` and saves no assistant message; it used to save the error sentence as the answer and end with `done`.
   - When some answer text exists, the stream still ends with `done`, with `incomplete` set to `true` and an `error_id`, and the answer no longer ends with a bracketed error note.
4. **One answer at a time per conversation**: a message sent while the conversation is generating gets `409` and is not saved.
5. **Regenerating**: the question of a stopped or failed answer is already saved; send `retry_message_id` so that it is not saved again.

`scripts/evaluate_answers.py` and `scripts/evaluate_agent.py` record a dropped model connection as an error instead of a wrong answer; keep that in mind when comparing pass rates with older releases.

### Deployment and operations

- **Single process**: answers in progress, the per-conversation claim, and each user's slots live in the memory of the backend process, so the backend must stay a single process. `deploy/` and `python main.py` already run one process and need no changes.
- **Backend restarts**: upgrade while no answer is being generated if you can. A restart ends answers in progress without saving them; the user's question is already saved. An open chat page that cannot follow the answer shows 「重新連線」 (reconnect); once the backend is back, pressing it or reloading the page marks the question as unanswered and offers 「重新傳送」 (send again).
- **Reverse proxy**: `deploy/nginx.conf` needs no changes. [`GET /api/chat/conversations/{conversation_id}/generation`](api/chat_en.md#get-apichatconversationsconversation_idgeneration), which follows an answer in progress, is an SSE stream too and uses the existing `/api/` settings (buffering off, 900-second read timeout). With your own reverse proxy, give this endpoint the same settings as `POST /api/chat/send`.

### Rolling back to 10.0.1

Switch back to the 10.0.1 code; neither `.env` nor the database needs attention. Answers saved by 11.0.0 carry `truncated`, `incomplete`, and `error_id` in `context_used`, which the older release ignores: an answer flagged incomplete shows only the text that was produced, without the note.

## Upgrading from 10.0.0 to 10.0.1

Released 2026-12-05; see the [CHANGELOG](../CHANGELOG_en.md#1001---2026-12-05). This release only fixes the top navigation bar shifting when switching pages.

- **What to do**: with `deploy/`, rebuild the images as usual.
- **No action needed**: `.env`, the database, the API, and the backend do not change.
- **Rolling back to 10.0.0**: switch back to the older code.

## Upgrading from 9.1.1 to 10.0.0

Released 2026-12-04; see the [CHANGELOG](../CHANGELOG_en.md#1000---2026-12-04). This release adds 7 required settings, and the backend does not start until `.env` has all of them; the database schema does not change.

### New required settings and defaults

1. Add the no-data floor `RERANK_BEST_RELEVANCE_THRESHOLD=0.065`. Setting it equal to `RERANK_RELEVANCE_THRESHOLD` turns it off; see [ADR-0009](adr/0009-section-headers-production-rerank-and-extraction-fixes_en.md#follow-up-the-no-data-floor) for the reasoning and the cost.
2. The following six retrieval settings are now required. A `.env` made from `backend/.env.example` or by `deploy/gen-env.sh` already has them; add the template values for any that are missing:

   ```
   TOP_K=30
   RERANK_TOP_K=20
   FINAL_K=8
   RERANK_WEIGHT=0.85
   CHUNK_SIZE=300
   CHUNK_OVERLAP=100
   ```

   - Deployments that left out `CHUNK_SIZE` and `CHUNK_OVERLAP` used the code defaults of 800 and 150. After adding the template values, run `POST /api/documents/rebuild-index` once as an admin so existing documents are chunked at the new length; to keep the old chunks, set 800 and 150 explicitly.
   - Deployments that left out `RERANK_TOP_K` reranked 50 candidates per search; searches get much faster at 20.

   See [ADR-0009](adr/0009-section-headers-production-rerank-and-extraction-fixes_en.md#follow-up-retrieval-settings-become-required) for the measurements.
3. These code defaults now match the template. Only deployments whose `.env` leaves them out are affected; to keep the old behavior, set the old value in `.env`:
   - `RATE_LIMIT_PER_MINUTE`: 60 → 300.
   - `MAX_FILE_SIZE_MB`: 50 → 10, so uploads over 10 MB are rejected.
   - `CPU_BATCH_SIZE`: 64 → 32, which only affects indexing speed.
   - `ALLOWED_ORIGINS`: no longer includes `http://127.0.0.1:3001` and `https://127.0.0.1:3001`.
4. The template value of `RATE_LIMIT_PER_MINUTE` is now 300. Deployments with 60 in `.env` keep it; each page load calls 6 to 10 APIs, so change it to 300 if normal browsing often returns `429`.
5. `SIMILARITY_THRESHOLD`, unused since 9.1.0, can be deleted; it is ignored if left in.

### API version of Claude connections

Connections to Foundry or to your own gateway need no configuration change, and the API key is still sent in `X-Api-Key`. The `anthropic` package moves to 2.17.0, and Claude connections send API version 2026-10-21 instead of 2023-06-01; that version's breaking changes do not affect the requests AskMiao sends.

### Image versions (`deploy/`)

- **Frontend**: now uses `nginx:1.30-alpine` (1.27 is out of support); rebuilding `web` is enough.
- **SearXNG**: now `2026.12.3-44427d4a8`; it is replaced when the services are recreated, and its settings file does not change.
- **Database**: now `postgres:17.12`. Minor upgrades within a major version need no dump and restore, and the existing volume is kept. Recreating only `searxng backend web`, as usual, leaves the database container as it is; to switch to the new image, also run `docker compose -p askmiao up -d --no-deps postgres`, which restarts the database briefly.

### Rolling back to 9.1.1

Switch back to the 9.1.1 code; it ignores the extra settings in `.env`.

- If the index was rebuilt during the upgrade because template values were added, the chunks keep the new length, and nothing else needs doing.
- The database image can stay at 17.12 or go back to 17.9; minor versions of the same major version can be swapped directly.

## Upgrading from 9.1.0 to 9.1.1

Released 2026-12-02; see the [CHANGELOG](../CHANGELOG_en.md#911---2026-12-02). This release gives the OCR and document summary model calls an overall deadline and changes the rebuild-index confirmation.

- **What to do**: if a 9.1.0 index rebuild hit an OCR page that kept repeating itself, the repeated text is in the index (one document on the knowledge base page has far more chunks than it should). After upgrading, run `POST /api/documents/rebuild-index` once more as an admin ("重建索引" on the knowledge base page) so those documents are extracted again; a stuck page now waits at most `OCR_PAGE_TIMEOUT_SECONDS` (120 seconds) before keeping its text layer.
- **No action needed**: `.env`, the database schema, and the API do not change.
- **Rolling back to 9.1.0**: switch back to the older code; the index and the database need nothing.

## Upgrading from 9.0.1 to 9.1.0

Released 2026-12-02; see the [CHANGELOG](../CHANGELOG_en.md#910---2026-12-02). The retrieval pipeline changes what goes into chunks and indexes, so rebuild the index once after upgrading; the database schema does not change.

### Steps

1. Switch to the new code and restart. The tokenizer rules version goes from 3 to 4, so BM25 is rebuilt from the database chunks on startup; BM25 then carries the file name but no section paths yet, and the vectors are still the old ones.
2. Run `POST /api/documents/rebuild-index` once as an admin. Every document is re-extracted, re-chunked, and re-embedded, after which chunks have:
   - their section path (`section`), with vectors and BM25 using "file name > section path" plus the chunk;
   - the page number of PDF chunks (`page`), shown as 「第 N 頁」 on citation cards;
   - chunk numbers that run across the whole document;
   - OCR text for scanned pages with a text stamp, and DOCX headings.

   The rebuild goes one document at a time, and other documents stay searchable. PDFs whose original file is still present are re-extracted, and scanned pages with a text stamp are sent to the OCR system model this time (so are slides with a full-page background picture and little text), so the rebuild takes longer and costs more than the original upload.
3. Check `.env`:
   - `SIMILARITY_THRESHOLD` has been removed and can be deleted; it is ignored if left in place.
   - The template values of `RERANK_TOP_K` and `CHUNK_OVERLAP` are unchanged (20 and 100), and 20 is recommended where the reranker runs on a CPU: 30 does not improve the answer evaluation and takes about 60% longer to rerank. An overlap of 50 gives lower document hit@1 and candidate recall than 100. See [ADR-0009](adr/0009-section-headers-production-rerank-and-extraction-fixes_en.md) for the measurements.

### Behavior changes after upgrading

- `search_knowledge_base` returns 5 chunks by default (previously 3), so each search sends a little more text to the model.
- When a query contains a date, chunks with that date no longer always rank first; they are sorted by reranker score and subject to the relevance threshold.
- `filter_and_count_records` counts only structured records and Q&A; counting over rules, handbooks, or laws returns an error and the model switches to `search_knowledge_base`.
- DOCX headings and OCR text for scanned pages with a text stamp change the extracted text, so re-uploading such a file uploaded before the upgrade is not flagged as a duplicate.
- `GET /api/admin/rag-config` and `GET /api/admin/vector-store/statistics` no longer return `similarity_threshold`; knowledge-base entries in `sources_detail` gain `page` (PDFs only).

### Rolling back to 9.0.1

1. Switch back to the 9.0.1 code. BM25 is rebuilt automatically because the tokenizer signature differs, and 9.0.1 ignores the extra `section` and `page` in chunk metadata.
2. We recommend running `POST /api/admin/vector-store/reindex` once to recompute the vectors from the chunk text: the current ones were computed from "file name > section" plus the chunk, and 9.0.1 queries without that line.

## Upgrading from 9.0.0 to 9.0.1

Released 2026-12-01; see the [CHANGELOG](../CHANGELOG_en.md#901---2026-12-01). This release only fixes the built-in tool information on the AI Tools page.

- **What to do**: with `deploy/`, rebuild the images as usual.
- **No action needed**: `.env`, the database, the API, and the backend logic do not change.
- **Rolling back to 9.0.0**: switch back to the older code.

## Upgrading from 8.14.3 to 9.0.0

Released 2026-11-30; see the [CHANGELOG](../CHANGELOG_en.md#900---2026-11-30). Web search now uses a self-hosted SearXNG, so `.env` needs changes; the database does not change, and the API only gains the SSE event `answer_reset`.

### `.env` changes

| Setting | 8.14.3 | 9.0.0 | Action needed |
|---|---|---|---|
| `WEB_SEARCH_ENDPOINT` | none | The SearXNG `/search` URL, required when `ENABLE_WEB_SEARCH=true` | Add it, or the backend does not start; if you do not need web access, set `ENABLE_WEB_SEARCH=false` instead |
| `OLLAMA_API_KEY`, `OLLAMA_SEARCH_ENDPOINT`, `OLLAMA_FETCH_ENDPOINT`, `DUCKDUCKGO_SEARCH_ENDPOINT` | optional | removed | Delete them from `.env` (if left, they are ignored). `OLLAMA_API_KEY` was only used by the web tools; model calls are not affected |

### With `deploy/`

1. Add two lines to `deploy/.env` (`gen-env.sh` does not overwrite an existing file):

   ```bash
   printf '\nWEB_SEARCH_ENDPOINT=http://searxng:8080/search\nSEARXNG_SECRET=%s\n' "$(openssl rand -hex 32)" >> .env
   ```

2. After updating the code, run `docker compose up -d --build` as usual. Without `SEARXNG_SECRET`, `docker compose` refuses to start. Compose now has a `searxng` container whose image is downloaded the first time; its settings file is `deploy/searxng/settings.yml`, and no port is published to the host.
3. Check that search works: `docker compose exec backend curl -s "http://searxng:8080/search?q=test&format=json" | head -c 200` should print JSON.

### Without Docker

Start SearXNG locally as described in [configuration reference: SearXNG](configuration_en.md#searxng), and point `WEB_SEARCH_ENDPOINT` in `.env` at it (the template uses `http://127.0.0.1:18888/search`).

### Behavior changes

- **`web_search`**: reads the pages of the first 3 results inside the `WEB_FETCH_ALLOWED_DOMAINS` allowlist at the same time and attaches relevant passages, which adds about 1 to 3 seconds per search (5 seconds at most).
- **`web_fetch`**: returns an error for PDFs and other non-text content, instead of returning binary content as text.
- **Research mode**: searches the web at most 4 times and calls the model at most 12 times per question, then answers from what it has; a repeated search returns the earlier results but still counts.
- **`BLOCK_WEB_TOOLS_AFTER_KB=true`**: an attachment with extractable text or an image on the question, or a conversation file that has been read, also disables the web tools. When a question with attachments needs the web, set it to `false` or ask in a separate question without the attachment.
- **SSE event `answer_reset`**: in the research loop, a longer answer is streamed as `token` events while it is generated, and `answer_reset` withdraws it when the turn ends with a tool call instead. Clients that call `POST /api/chat/send` themselves must clear the text received so far for this assistant message when they get it, and treat `answer` in `done` as final.
- **`scripts/evaluate_answers.py`**: `--allow-web` and `--block-web-after-kb` are new and required; existing commands need `--allow-web false --block-web-after-kb true` added to run as before.

### Rolling back to 8.14.3

Switch back to the older code. The two extra lines in `deploy/.env` are ignored, and the `searxng` container can be stopped with `docker compose stop searxng`. Search in 8.14.3 depends on Ollama Web Search (which needs paid usage credits) or DuckDuckGo (which is often blocked).

### Troubleshooting after upgrading to 9.0.0

<details>
<summary><b>The backend does not start and the log says "ENABLE_WEB_SEARCH=true 時必須設定 WEB_SEARCH_ENDPOINT"</b></summary>

`.env` is missing `WEB_SEARCH_ENDPOINT`. Add it as described above, or set `ENABLE_WEB_SEARCH=false`.

</details>

<details>
<summary><b><code>web_search</code> reports 「搜尋服務暫時無法使用」 (search service unavailable)</b></summary>

The backend cannot reach SearXNG. Check with `docker compose ps` that `searxng` is running and look at `docker compose logs searxng`; without Docker, check the URL and port in `WEB_SEARCH_ENDPOINT`.

</details>

<details>
<summary><b><code>web_search</code> often reports 「搜尋引擎沒有回傳結果」 (no results) and the log has 「SearXNG 有搜尋引擎沒有回應」 at WARNING level</b></summary>

The search engines are blocking the host's public IP; the log names each engine and the reason, such as `CAPTCHA` or `access denied`. Results are empty only when all four engines are blocked at once. Try other keywords first; if it keeps happening, adjust the `keep_only` engine list in `deploy/searxng/settings.yml` or update the SearXNG image version.

</details>

## Upgrading from 8.14.2 to 8.14.3

Released 2026-11-30; see the [CHANGELOG](../CHANGELOG_en.md#8143---2026-11-30).

- **What to do**: with `deploy/`, rebuild the images as usual.
- **No action needed**: `.env`, the database, the API, and the dependencies do not change.
- **When `RERANKER_OPENVINO_DEVICE` is set**:
  - `RERANKER_OPENVINO_MAX_LENGTH` changes from "every pair is padded to this length" to a maximum length; the existing value needs no change.
  - The first start after upgrading compiles once more. Old compiled results can be removed by deleting the `*.blob` files in `DATA_DIR/openvino_cache`; keep the `*.xml` and `*.bin` files, which are the converted model.
  - Before converting and compiling, a consent file declining OpenVINO usage reporting is written in the home directory of the account running the backend (`~/intel/openvino_telemetry` on Linux).
- **Rolling back to 8.14.2**: switch back to the older code. The consent file stays; to turn usage reporting back on, delete it or change its content to `1`.

## Upgrading from 8.14.1 to 8.14.2

Released 2026-11-14; see the [CHANGELOG](../CHANGELOG_en.md#8142---2026-11-14). This release only upgrades the backend dependency dnspython to 2.9.2.

- **What to do**: without Docker, run `pip install -r requirements.txt` in `backend/` to reinstall the backend packages; with `deploy/`, rebuild the images as usual.
- **No action needed**: `.env`, the database, and the API do not change.
- **Rolling back to 8.14.1**: switch back to the older code.

## Upgrading from 8.14.0 to 8.14.1

Released 2026-11-14; see the [CHANGELOG](../CHANGELOG_en.md#8141---2026-11-14). This release only upgrades the backend dependency opentelemetry-api to 1.45.2.

- **What to do**: without Docker, run `pip install -r requirements.txt` in `backend/` to reinstall the backend packages; with `deploy/`, rebuild the images as usual.
- **No action needed**: `.env`, the database, and the API do not change.
- **Rolling back to 8.14.0**: switch back to the older code.

## Upgrading from 8.13.0 to 8.14.0

Released 2026-11-14; see the [CHANGELOG](../CHANGELOG_en.md#8140---2026-11-14). Only the frontend changes in this release.

- **What to do**: with `deploy/`, rebuild the images as usual.
- **No action needed**: `.env`, the backend, the database, and the API do not change, and the index needs no rebuild.

| Item | 8.13.0 | 8.14.0 | What to do |
|---|---|---|---|
| Chat mode switch | Drop-down at the top of the chat page | 「查證」 / 「代理」 switch below the input box | Tell users where it moved |
| Browsers | Any current browser | Needs Chrome and Edge 111, Safari 16.2, or Firefox 113 or later (colours are written with OKLCH and `color-mix()`); older browsers show wrong colours. Opening animations and page transitions need newer versions, and without support the elements simply appear with nothing lost | Check the browser versions your users run |
| Fonts | System fonts | Latin text uses the bundled Geist, and Chinese text keeps the system fonts | Nothing; the fonts ship with the frontend and need no outside connection |

To roll back to 8.13.0, switch back to the older frontend; the backend and data are unaffected.

## Upgrading from 8.12.2 to 8.13.0

Released 2026-11-13; see the [CHANGELOG](../CHANGELOG_en.md#8130---2026-11-13) for every change and [ADR-0008](adr/0008-answer-level-evaluation-and-search-guards_en.md) for the design and measurements.

- **What to do**: with `deploy/`, rebuild the images as usual.
- **No action needed**: `.env`, the database, and the API do not change, and the index needs no rebuild.

| Item | 8.12.2 | 8.13.0 | What to do |
|---|---|---|---|
| Knowledge-base searches in research mode | Unlimited | At most 6 per question (`MAX_RESEARCH_KNOWLEDGE_SEARCHES`), and a search with the same arguments is not run again but still counts; blocked searches show as failed steps in the research trace | Nothing; use agent mode for work that needs many searches, as agent mode has no limit |
| `search_knowledge_base` results | Only the matched chunk | Chunks of text documents also carry `context_before` and `context_after` (the neighbouring text) | Nothing; with very large `top_k` and `CHUNK_SIZE`, a tool result may exceed `MAX_TOOL_RESULT_CHARS` and be truncated |
| `query` of `search_knowledge_base` | A blank query searched for an empty string | A blank query returns an error | Nothing |
| Answer evaluation | Retrieval evaluation only | New `scripts/evaluate_answers.py` and question set `backend/eval/answer_golden.jsonl` | Optional; see [Configuration: evaluating the final answers](configuration_en.md#calibrating-the-relevance-threshold) |

To roll back to 8.12.2, switch back to the older code; no index rebuild is needed.

## Upgrading from 8.12.1 to 8.12.2

Released 2026-11-11; see the [CHANGELOG](../CHANGELOG_en.md#8122---2026-11-11). This release changes only the system prompts and the knowledge base tool description sent to the model.

- **What to do**: restart the backend to apply the change (the knowledge base catalog is cached, so a restart applies it immediately). With `deploy/`, rebuild the images as usual.
- **No action needed**: `.env`, the database, and the API do not change.
- **Rolling back to 8.12.1**: switch back to the older code.

## Upgrading from 8.12.0 to 8.12.1

Released 2026-11-11; see the [CHANGELOG](../CHANGELOG_en.md#8121---2026-11-11). This release changes only frontend styles.

- **What to do**: with `deploy/`, rebuild the images as usual.
- **No action needed**: `.env`, the database, and the API do not change.
- **Rolling back to 8.12.0**: switch back to the older code; the conversation column returns to a fixed 48rem width.

## Upgrading from 8.11.0 to 8.12.0

Released 2026-11-10; see the [CHANGELOG](../CHANGELOG_en.md#8120---2026-11-10).

- **What to do**: update the frontend and the backend together; with `deploy/`, rebuild the images as usual.
- **No action needed**: `.env` and the database do not change.

| Item | 8.11.0 | 8.12.0 | What to do |
|---|---|---|---|
| Response of `GET /api/chat/files/{file_id}/preview` for web page files | `{"type": "html"}` | `{"type": "html", "text": "…", "truncated": false}` | Code that calls this endpoint can use `text` directly; code that only looks at `type` is unaffected |
| Web page preview | Padding and a border, laid out at the panel width | Fills the panel, with a desktop layout switch, a source tab, reload, and "back to the page" | Nothing |
| `CREATE_FILE` tool description | Requires CSS, JavaScript, and images in the same file | Also requires multiple pages in one file and no `localStorage`, `sessionStorage`, or cookies | Nothing |

To roll back to 8.11.0, switch back to the older code. Roll the frontend and the backend back together: with only the backend rolled back, the newer frontend's source tab is empty.

## Upgrading from 8.10.0 to 8.11.0

Released 2026-11-10; see the [CHANGELOG](../CHANGELOG_en.md#8110---2026-11-10). This release changes only the frontend.

- **What to do**: with `deploy/`, rebuild the images as usual.
- **No action needed**: `.env`, the database, and the API do not change.
- **Rolling back to 8.10.0**: switch back to the older code; the `[n]` marks in answers become plain text again.

## Upgrading from 8.9.1 to 8.10.0

Released 2026-11-10; see the [CHANGELOG](../CHANGELOG_en.md#8100---2026-11-10).

- **What to do**: with `deploy/`, rebuild the images as usual.
- **No action needed**: `.env` and the database do not change.

| Item | 8.9.1 | 8.10.0 | Action |
|---|---|---|---|
| Web access | With `ENABLE_WEB_SEARCH` on, the web tools are always offered | Users can turn them off with the 「上網」 switch beside the input box, on by default; `POST /api/chat/send` takes an optional `allow_web` (default `true`), and `GET /api/chat/models` also returns `web_search_enabled` | None; API clients that do not send `allow_web` behave as before |
| Knowledge-base miss | Reported as not found, asking the user whether to search the web | With the web allowed, followed by a web search; reported as not found only when the web has nothing either | None; to keep the research assistant offline, set `ENABLE_WEB_SEARCH=false` or ask users to turn the switch off |

To roll back to 8.9.1, switch back to the older code; the switch state remembered in browsers and `allow_web` are ignored.

## Upgrading from 8.9.0 to 8.9.1

Released 2026-11-10; see the [CHANGELOG](../CHANGELOG_en.md#891---2026-11-10).

- **What to do**: switch to the new code; with `deploy/`, rebuild the images as usual.
- **No action needed**: `.env`, the database, and the API do not change.

| Item | 8.9.0 | 8.9.1 | Action |
|---|---|---|---|
| Model calls | Each research round calls the model without streaming, and `LLM_TIMEOUT` limits the whole answer | Every call is read as a stream, and `LLM_TIMEOUT` is the longest wait to connect or between two pieces of data | None; deployments that raised `LLM_TIMEOUT` for long answers can lower it again. A self-hosted OpenAI-compatible server must support streaming (vLLM and Ollama do) |
| No answer | A failed model call after the research trace had steps only went to the log, and the answer could be empty | The answer ends with the error code; with no text at all it says 「模型沒有產生回答內容」 ("the model produced no answer") | None |
| `/skill-name` | With the skill catalog past `MAX_SKILL_CATALOG_CHARS`, a skill that did not fit was not loaded even when named | The named skill goes first in the catalog and is always loaded | None |

To roll back to 8.9.0, switch back to the older code.

## Upgrading from 8.8.0 to 8.9.0

Released 2026-11-09; see the [CHANGELOG](../CHANGELOG_en.md#890---2026-11-09).

- **What to do**: with `deploy/`, rebuild the images as usual.
- **No action needed**: `.env` needs no changes. The backend creates the new `agent_instructions` table at startup, so no manual migration is needed.

| Item | 8.8.0 | 8.9.0 | Action |
|---|---|---|---|
| Long-term instructions | None | 「組織指示」 on the admin page and 「個人指示」 on the profile page, appended after the system prompt of every question | None; admins fill in the organization instructions when the research assistant should follow house rules |
| Tool approval | Every call needs approval | The approval card gains 「這次提問都允許」 ("allow for this question"); `POST /api/chat/approvals/{approval_id}` takes an optional `remember` | None; deleting conversation files still needs approval every time |
| Subagents | None | Agent mode can hand up to 3 sub-tasks to subagents researching in parallel; research steps gain an `agent` field | Subagents can triple the requests hitting the model at once, so check the load first when sharing a local GPU |

To roll back to 8.8.0, switch back to the older code. The `agent_instructions` table is ignored, so long-term instructions are no longer applied; the `agent` field on research steps is ignored too, and nothing else is affected.

## Upgrading from 8.7.0 to 8.8.0

Released 2026-11-09; see the [CHANGELOG](../CHANGELOG_en.md#880---2026-11-09).

- **What to do**: switch to the new code; with `deploy/`, rebuild the images as usual. If a reverse proxy sits in front, raise its idle connection timeout to 300 seconds or more: a question can hold the stream for up to 300 seconds while it waits for an answer, as tool approvals already do, and a shorter timeout cuts the waiting stream off.
- **No action needed**: `.env` and the database schema do not change.

| Item | 8.7.0 | 8.8.0 | Action |
|---|---|---|---|
| Questions in agent mode | None | The research assistant can ask with `ask_user` and pause until the user answers on a question card | None; answers go to the new `POST /api/chat/questions/{question_id}`, which a reverse proxy forwarding `/api/` already covers |
| SSE | — | New `question` and `question_resolved` events; `step_start` and `step_end` may carry a `note` | SSE clients only need to skip events and fields they do not know |
| File tool results | — | `create_conversation_file` and `edit_conversation_file` results gain a `check` | None |

To roll back to 8.7.0, switch back to the older code. The `note` on research steps stored in messages is ignored and nothing else is affected; 8.7.0 has no `ask_user`, so agent mode no longer asks questions.

## Upgrading from 8.6.0 to 8.7.0

Released 2026-11-09; see the [CHANGELOG](../CHANGELOG_en.md#870---2026-11-09).

- **What to do**: switch to the new code; with `deploy/`, rebuild the images as usual. Agent mode lets the model call tools over many turns (at most 30), and small local models may not follow the plan; try it with the models you actually use before offering it to users.
- **No action needed**: `.env` and the database schema do not change.

| Item | 8.6.0 | 8.7.0 | Action |
|---|---|---|---|
| Chat mode | Research only | The top of the chat page switches between 「查證」 (research) and 「代理」 (agent); research is the default | None; research mode is unchanged |
| `POST /api/chat/send` | No `mode` | A new optional `mode` (`research` or `agent`, `research` when omitted) | None for your own API clients |
| SSE and messages | No plan | Agent mode sends `plan` events, and `done` and message objects gain a `plan` field | SSE clients only need to skip events they do not know |

To roll back to 8.6.0, switch back to the older code. Plans stored in messages are ignored and nothing else is affected; 8.6.0 has no agent mode, so it ignores `mode` in a request and answers in research mode.

## Upgrading from 8.5.1 to 8.6.0

Released 2026-11-09; see the [CHANGELOG](../CHANGELOG_en.md#860---2026-11-09).

- **What to do**: switch to the new code.
- **No action needed**: `.env`, the database, and the API fields do not change.

| Item | 8.5.1 | 8.6.0 | Action |
|---|---|---|---|
| Output token limit for Claude through Anthropic | Required | Optional; when empty, the model's output limit from the Models API is used | None; limits already set keep working |
| Output token limit for Claude deployments on Foundry | Required | Still required | None |
| vLLM output token limit | Sent as `max_completion_tokens` as is; vLLM returns `400` when it exceeds the model's `max_model_len` | `max_model_len` is read from `{API address}/models` first (cached for 5 minutes), and a limit at or above it is not sent; a request carrying the limit that gets `400` is sent once more without it | The backend must reach vLLM's `/models` ("Fetch models from API" already uses it); if it cannot, the limit is sent as set |

Before rolling back to 8.5.1, set an output token limit on the Claude connections that were created, or had the limit cleared, after the upgrade; otherwise 8.5.1 reports 「使用 Claude 模型前需設定輸出 token 上限」 ("set an output token limit before using Claude"). Then switch back to the older code.

## Upgrading from 8.5.0 to 8.5.1

Released 2026-11-09; see the [CHANGELOG](../CHANGELOG_en.md#851---2026-11-09). This release only fixes `deploy/gen-env.sh`.

- **What to do**: switch to the new code. Existing deployments do not run `gen-env.sh` again; if `deploy/.env` has a glued line such as `UPLOADS_WATCHER_INTERVAL=30HOST=0.0.0.0`, split it into two lines and restart.
- **No action needed**: `.env`, the database, and the API do not change.
- **Rolling back to 8.5.0**: switch back to the older code.

## Upgrading from 8.4.0 to 8.5.0

Released 2026-11-09; see the [CHANGELOG](../CHANGELOG_en.md#850---2026-11-09).

- **What to do**: with `deploy/`, rebuild the images (`docker compose build`) so the `web` image picks up the new `deploy/nginx.conf`.
- **No action needed**: `.env`, the database, and the backend dependencies do not change.

| Item | 8.4.0 | 8.5.0 | Action |
|---|---|---|---|
| File preview | Download only | Conversation files and knowledge base documents can be previewed in the interface; adds `GET /api/chat/files/{file_id}/preview`, `GET /api/chat/files/{file_id}/pages/{page}`, `GET /api/documents/{document_id}/preview`, and `GET /api/documents/{document_id}/pages/{page}` | None |
| Web pages made by the research assistant | `.html` cannot be created | `.html` can be created and previewed in an isolated iframe; adds `POST /api/chat/files/{file_id}/view-token` and `GET /api/chat/files/{file_id}/view` | None; if a reverse proxy sits in front, do not add `X-Frame-Options: DENY` to every `/api/` response, or web page previews are blocked |
| Web sources in answers | Clicking opens a new tab directly | A preview card opens first, and the page opens from the card | None |
| `X-Frame-Options` | The backend and nginx add `DENY` to every response | The backend adds it only to responses without a CSP `frame-ancestors`; nginx adds it only to frontend pages | Deployments with a customized `deploy/nginx.conf` should move `X-Frame-Options` into `location /` |
| Build-time CSP | No `frame-src` (falls back to `default-src 'self'`) | `frame-src 'self'` plus the origins of `VITE_API_BASE`/`VITE_API_URL` | Rebuild the frontend |

To roll back to 8.4.0, switch back to the older code. `.html` files the research assistant created with 8.5.0 stay in the conversation files and can be downloaded while rolled back, but they cannot be previewed, and no new `.html` files can be created.

## Upgrading from 8.3.0 to 8.4.0

Released 2026-11-08; see the [CHANGELOG](../CHANGELOG_en.md#840---2026-11-08).

- **What to do**: reinstall the backend dependencies as usual; `requirements.txt` adds no packages.
- **No action needed**: `.env` needs no changes. The backend creates the new `conversation_files` table when it starts (new Docker Compose deployments create it from `backend/init.sql`), so no manual migration is needed.

| Item | 8.3.0 | 8.4.0 | Action |
|---|---|---|---|
| Conversation files | Not available | The research assistant can create, read, edit (saved as a new version), and delete files in a conversation; adds `GET /api/chat/conversations/{conversation_id}/files`, `GET /api/chat/files/{file_id}`, and `DELETE /api/chat/files/{file_id}` | None |
| Storage of non-image attachments | base64 in the user message's `context_used` | Saved as conversation files; the message keeps only the `file_id` | None; attachments from 8.3.0 and earlier are not migrated and still display and carry into the history as usual, but they are not in the conversation file list |
| `POST /api/chat/send` stream | — | `start` gains `attachment_file_ids`, `approval_required` gains `kind`, a new `file` event is added, and `done` gains `files` | Clients that strictly validate event fields need to accept the new fields and event |
| Attachment marker | `[附件：file name]` | `[附件 #<file id>：file name]` for attachments saved as conversation files | None; it only affects the text sent to the model |
| Per-user 200 MiB storage | Attachments only | Attachments and conversation files combined | None; users close to the limit can delete conversation files to free space |
| Current time | The model does not know the current date and time | The latest user message carries the date, time, and time zone of the backend host's local time | Without Docker Compose, make sure the host's time zone is your users' time zone; with `deploy/`, rebuild the image (`docker compose build`); the backend runs in `Asia/Taipei`, so change `TZ` in `deploy/docker-compose.yml` if your users are elsewhere |

To roll back to 8.3.0, switch back to the older code; the `conversation_files` table is ignored.

- Messages sent while rolled back work as usual.
- Document attachments sent with 8.4.0 still show their file name card in 8.3.0, and their extracted text is still carried into the history.
- Files the research assistant created cannot be downloaded while rolled back and become available again after you upgrade again.

## Upgrading from 8.2.2 to 8.3.0

Released 2026-11-08; see the [CHANGELOG](../CHANGELOG_en.md#830---2026-11-08). `.env` and the database do not change.

| Item | 8.2.2 | 8.3.0 | Action |
|---|---|---|---|
| API connection providers | `openai`, `anthropic`, `gemini`, `foundry`, `ollama` | `vllm` as well | None; to connect vLLM, see [configuration reference: Connecting vLLM](configuration_en.md#connecting-vllm). Clients that validate API responses against the provider list need to add `vllm` |
| Description prefixes in `GET /api/chat/tools` | `[外部自訂 API]`, `[MCP 協定工具]server -> tool`, `[MCP 協定]` | `[自訂 API] `, `[MCP 工具] server／tool`; no prefix on `read_mcp_resource` and `get_mcp_prompt` | Clients that match these descriptions by text need updating |
| Attachment marker | `[附加檔案: file name]` | `[附件：file name]` | None; it only affects the text sent to the model |
| Prompts sent to the model | Spread across modules | Collected in `backend/app/prompts.py` and rewritten | Deployments that changed prompts must move those changes into `prompts.py`; with the new wording the model may answer a little differently, so check a few common questions |
| Document summary length | 70–150 characters | Two or three sentences | None; existing summaries are not regenerated |

Before rolling back to 8.2.2, delete any `vllm` connections you created, or change them to `openai` (OpenAI or a compatible API) with the same API address: the 8.2.2 connection form does not know `vllm` and cannot edit them. Then switch back to the older code.

## Upgrading from 8.2.1 to 8.2.2

Released 2026-11-07; see the [CHANGELOG](../CHANGELOG_en.md#822---2026-11-07). This release has no user-visible change.

- **What to do**: switch to the new code.
- **No action needed**: `.env`, the database, and the API do not change.
- **Rolling back to 8.2.1**: switch back to the older code.

## Upgrading from 8.2.0 to 8.2.1

Released 2026-11-07; see the [CHANGELOG](../CHANGELOG_en.md#821---2026-11-07). This release only fixes the Claude output token limit error messages and reorganizes the documentation.

- **What to do**: switch to the new code.
- **No action needed**: `.env`, the database, and the API do not change.
- **Rolling back to 8.2.0**: switch back to the older code.

## Upgrading from 8.1.0 to 8.2.0

Released 2026-11-07; see the [CHANGELOG](../CHANGELOG_en.md#820---2026-11-07). `.env` and the database do not change.

| Item | 8.1.0 | 8.2.0 | Action |
|---|---|---|---|
| Uploading skills | Only a `.zip` or a single `SKILL.md` | A folder can also be selected, installing every skill in it | None; after rebuilding the frontend, the "Upload skill" dialog selects a folder by default |
| Colons in skill zip paths | Only a leading drive letter is blocked | Any path segment containing a colon returns `400` | Rename such files and zip the skill again |
| Reverse proxy body limit | — | A folder upload body is up to about 51 MiB | Nothing to do with `deploy/nginx.conf` (120 MiB); a reverse proxy of your own must allow at least 51 MiB for `/api/skills/upload-folder` |

To roll back to 8.1.0, switch back to the older code.

## Upgrading from 8.0.x to 8.1.0

Released 2026-11-03, for upgrades from 8.0.0, 8.0.1, or 8.0.2; see the [CHANGELOG](../CHANGELOG_en.md#810---2026-11-03). `.env` needs no changes; the backend adds the `mcp_servers.protocol_version` column when it starts.

| Item | 8.0.x | 8.1.0 | Action |
|---|---|---|---|
| MCP protocol | `2025-06-18` handshake | `2026-07-28` first, with the handshake used automatically for servers that only support it | None; press "Rediscover tools" on the admin page to see the negotiated version |
| MCP OAuth redirect address | Any address | Must be HTTPS or localhost | When AskMiao is served over plain HTTP on a non-localhost address, switch to HTTPS before pressing "OAuth authorization" |
| MCP authorization server metadata | Allowed without `code_challenge_methods_supported`; `issuer` not compared | Must declare `S256`, `issuer` must match, and the callback checks `iss` | None; when an authorization server does not comply, "OAuth authorization" returns `400`, so check its metadata with that service |
| Stored MCP OAuth tokens | — | Keep working | None |

To roll back to 8.0.x, switch back to the older code; the extra `protocol_version` column does not affect it.

## Upgrading from 7.0.0 to 8.0.0

Released 2026-11-02; see the [CHANGELOG](../CHANGELOG_en.md#800---2026-11-02) for every change, and for the migration steps now that `.env` no longer configures model providers.

### New required `.env` settings

| Setting | 7.0.0 | 8.0.0 | Action |
|---|---|---|---|
| `LOG_DIR` | None; `app.log` goes to `backend/logs/` and `security.log` to `logs/` under the startup directory | Required; the directory of `app.log` and `security.log`, with a relative path resolving against `backend/` | Add `LOG_DIR=logs` to `.env`, or the backend will not start |

For Docker deployments, add the same line to `deploy/.env`: inside the container it points to `/app/logs`, the same place as the `backend_logs` volume in `deploy/docker-compose.yml`.