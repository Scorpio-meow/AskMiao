# Troubleshooting

[繁體中文](troubleshooting.md) | [English](troubleshooting_en.md)

> Common error messages during installation, startup, and everyday use, and how to fix them. For Docker Compose deployments see also the [deployment guide](deployment_en.md); for issues after an upgrade see the troubleshooting part of each release in the [upgrade guide](upgrading_en.md).

- [Backend startup](#backend-startup)
- [Accounts, sign-in, and rate limits](#accounts-sign-in-and-rate-limits)
- [Frontend](#frontend)
- [Retrieval and tools](#retrieval-and-tools)

## Backend startup

<details><summary><b>The backend fails to start with <code>Field required</code></b></summary>

A required setting is missing from `.env`. Add the fields the error names, as listed under [configuration reference: required settings](configuration_en.md#required-settings). The [upgrade guide](upgrading_en.md) lists the required settings each release added, such as `SKILLS_DIR` in 6.0.0 and `LOG_DIR` in 8.0.0.

If the field is `EMAIL_ENABLED`, add `EMAIL_ENABLED=false` when you do not need email; to use it, see [configuration reference: sending email](configuration_en.md#sending-email).

</details>

<details><summary><b>The backend fails to start with a message about <code>EMAIL_ENABLED=true</code>, <code>PUBLIC_URL</code>, <code>SMTP_</code>, or <code>EMAIL_FROM</code></b></summary>

The email settings are incomplete or malformed. Fix them as the message says; each setting is described in [configuration reference: sending email](configuration_en.md#sending-email):

- 「EMAIL_ENABLED=true 時必須設定 …」 (EMAIL_ENABLED=true requires …): add the settings it lists. If you do not need email, set `EMAIL_ENABLED` to `false`.
- 「PUBLIC_URL 必須是使用者開啟網站的完整 http 或 https 網址…」 (PUBLIC_URL must be the full http or https address users open the site at): enter one full address, for example `https://askmiao.example.com`, without a user name or password, `?`, or `#`.
- 「SMTP_USERNAME 與 SMTP_PASSWORD 要一起設定，或都不設定」 (set both SMTP_USERNAME and SMTP_PASSWORD, or neither): add the missing one, or leave both empty.
- 「SMTP_SECURITY=none 時不可設定 SMTP_USERNAME 與 SMTP_PASSWORD…」 (no user name and password with SMTP_SECURITY=none): if the mail server needs a sign-in, use `starttls` or `tls`.
- `SMTP_PORT`, `SMTP_SECURITY`, or `EMAIL_FROM` followed by an explanation in English: the value is malformed. `SMTP_SECURITY` can only be `starttls`, `tls`, or `none`; `EMAIL_FROM` must be a complete email address whose domain does not end in `.local` or `.test`.

</details>

<details><summary><b>The backend fails to start with <code>TOOL_SECRETS_KEY 必須是 Fernet 金鑰</code> (TOOL_SECRETS_KEY must be a Fernet key)</b></summary>

- **First setup**: generate a key with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`, put it in `backend/.env`, and keep it safe.
- **The original key was entered wrongly**: restore it before editing any tool. Saving with the fields left empty clears tool credentials that cannot be decrypted.
- **Switching to a new key**: stored credentials and keys can no longer be decrypted. Enter the credentials of custom API tools and MCP servers again on the AI tools page, and the keys of API connections under Profile or "Admin → Shared API connections".

The cause is that `TOOL_SECRETS_KEY` is still the template placeholder or is not a valid Fernet key.

</details>

<details><summary><b>The backend fails to start with an error about the RSA keys or <code>backend/keys</code></b></summary>

Make sure `jwt_private.pem` and `jwt_public.pem` in `backend/keys/` are intact and readable; on the first start the backend account must be able to write to that directory.

JWTs are signed only with the RSA keys. When the backend cannot load or generate them, it refuses to start and does not fall back to a shared secret.

</details>

<details><summary><b>The backend fails to start because the reranker cannot load</b></summary>

- **First start**: make sure the host can download the model from Hugging Face and that `HF_HUB_OFFLINE` is not `true`.
- **Models downloaded before**: make sure `HF_HOME` points at that cache.

The reranker is required; the backend does not start without it.

</details>

<details><summary><b><code>python init_db.py</code> fails with <code>near "EXISTS": syntax error</code></b></summary>

SQLite does not need `init_db.py`; the backend creates the tables at startup. The script only adds missing columns and indexes to older PostgreSQL databases.

</details>

<details><summary><b><code>docker compose</code> refuses to start with a message containing <code>is required</code></b></summary>

Add the variable named in the message to `deploy/.env`, as listed in the variable table of [deployment guide: generate `deploy/.env`](deployment_en.md#2-generate-deployenv). `FRONT_PROXY_IP` may be empty when there is no reverse proxy in front, but the line `FRONT_PROXY_IP=` must be there.

Variables added by a new release are not put into an existing file automatically.

</details>

<details><summary><b>The backend log says 「<code>users.username</code> 有 N 個帳號只差大小寫」 (N accounts differ only in upper and lower case)</b></summary>

On the Admin page, give the accounts whose ids the message lists different names or emails, then restart the backend.

User names and emails must be unique regardless of case, which a unique index in the database enforces. When existing accounts already differ only in case, the backend skips that index and logs this warning (for emails it says `users.email`); everything else keeps working.

</details>

<details><summary><b>After the backend starts, some documents show 「處理中」 (processing) and cannot be found by searches</b></summary>

Wait for the background work first. After the backend starts, it indexes again, one by one, the documents whose indexing did not finish last time, and they can be searched once that is done. Pressing "重建索引" (rebuild index) meanwhile returns 「索引重建或補建正在進行中，請等待完成後再試」 (indexing is still in progress, try again when it finishes).

In these cases the backend log gives the file name. Press "重建索引" on the knowledge base page, and if that fails too, delete the document and upload it again:

- **The rebuild failed**: the document stays at 「處理中」 and is tried again at the next start.
- **A backend stop cut off the rebuild of the same document 3 times in a row**: it is no longer retried automatically.

</details>

## Accounts, sign-in, and rate limits

<details><summary><b>The knowledge base, AI tools, and admin pages are missing after signing in</b></summary>

Follow [Create the first admin](../README_en.md#4-create-the-first-admin) and sign in again. Those pages are admin-only.

</details>

<details><summary><b>Signing in returns <code>429</code> with 「登入失敗次數過多，請稍後再試」 (too many failed logins, try again later)</b></summary>

Wait for the seconds given in the `Retry-After` header and sign in again; until then even the right password is refused. The pause lifts on its own. The counts live only in the backend process's memory, so restarting the backend also clears them.

When the failures within `LOGIN_FAILURE_WINDOW_SECONDS` seconds reach any of these thresholds, logins pause for `LOGIN_LOCKOUT_SECONDS` seconds:

| Where the failures come from | Threshold | What is paused |
|---|---|---|
| One source address signing in to one account | `LOGIN_MAX_FAILURES_PER_ACCOUNT` | Logins to that account from that address |
| All source addresses signing in to one account | 5 times `LOGIN_MAX_FAILURES_PER_ACCOUNT` | All logins to that account |
| One source address signing in to any account | `LOGIN_MAX_FAILURES_PER_ADDRESS` | All logins from that address |

- **Shared counts**: the user name and the email of the same account share one count. A wrong current password when changing the password or the email counts as well; past the threshold the message is 「密碼錯誤次數過多，請稍後再試」 (too many wrong passwords, try again later).
- **Everyone is paused at once**: behind the Vite dev proxy or a reverse proxy, every user's failures add up on the same source address, and reaching `LOGIN_MAX_FAILURES_PER_ADDRESS` together pauses them all. Keep the per-address threshold looser than the per-account one, and let the backend see the real client addresses:
  - With `deploy/`: set `FRONT_PROXY_IP`, see [deployment guide: serving over HTTPS](deployment_en.md#serving-over-https).
  - Other setups: if the reverse proxy in front overwrites `X-Forwarded-For`, set its address as `FORWARDED_ALLOW_IPS`.

</details>

<details><summary><b>The API returns <code>429 Too Many Requests</code></b></summary>

Check the message in the response first:

- `Rate limit exceeded. Please try again later.`: the rate limit, counted per connecting IP, 300 requests per 60 seconds by default. Behind the Vite dev proxy or a reverse proxy every user shares one IP; raise `RATE_LIMIT_PER_MINUTE`, or let the backend see the real client addresses as described in the previous item.
- 「每位使用者最多同時進行 2 個對話回應」 (at most 2 answers at a time per user): wait for one of the answers to finish, or stop it.
- 「同時傳送的大型內容過多」 (too much large content is being sent at once): send again after the earlier questions have been answered. The attachments of questions still being answered have reached the limit (64 MiB per user, 512 MiB for the whole site; attachments are about one third larger while being sent than the original files).
- 「目前處理檔案的人較多」 (many people are processing files) or 「每位使用者最多同時有 8 個檔案等待處理」 (at most 8 files waiting per user): try again later. The slots shared by previews and file reading are taken.
- 「這個回答已經在太多分頁中開啟」 (this answer is open in too many tabs): close other tabs and reload. At most 10 tabs can receive the same answer at once.
- 「每位使用者最多同時進行 2 個連線測試或模型查詢」 (at most 2 connection tests or model queries at a time per user): wait for the current API connection test or model list query to finish.
- 「嘗試次數過多，請稍後再試」 (too many attempts, try again later): an hourly limit has been reached.
  - One source address can register at most 100 times, and one account can change its email at most 20 times.
  - With email turned on, one source address can ask for at most 100 verification letters, and one email address gets at most 20 attempts to complete a registration.

</details>

<details><summary><b>No verification letter arrives after turning on email</b></summary>

When the page says the letter was sent, only the request has succeeded; the letter itself is sent in the background. Check in this order:

1. Look in the spam folder, and make sure the address was typed correctly.
2. Run `python scripts/send_test_email.py you@example.com` in `backend/` (with `deploy/`, `docker compose exec backend python scripts/send_test_email.py you@example.com`). If it fails, it prints the reason:
   - It cannot connect: check `SMTP_HOST`, `SMTP_PORT`, and the firewall.
   - The sign-in fails: check the user name and password.
   - The certificate is rejected: make sure `SMTP_HOST` matches the name on the certificate.
3. If the test letter goes out, look at `app.log` or `docker compose logs backend`:
   - 「信件寄送失敗」 (sending failed): `error` is the kind of error and `smtp_code` is the mail server's reply code. Common causes are that the server refused the recipient or does not allow sending as `EMAIL_FROM`.
   - 「收件位址在一小時內的信件已達上限，沒有寄出」 (the recipient has reached the hourly limit): ask again an hour later. One address gets at most 5 letters of the same kind an hour.
   - 「等待寄出的信件已達 100 封，丟棄一封」 (100 letters are waiting, one was dropped): ask again after the earlier letters have been sent.
4. If the log has none of these, the mail server has accepted the letter; check its delivery records. If the backend was restarted before the letter was sent, the waiting letter is lost; ask for a new one.

Other cases:

- **The letter has no registration link**: the address already has an account, as the letter explains.
- **Opening a link shows 「連結無效或已過期，請重新申請」 (the link is invalid or has expired)**: ask for a new one. The link is older than 60 minutes, was already used, or the password or email changed after the request.

</details>

<details><summary><b>Sending a question shows 「儲存空間已達上限，請刪除部分對話或對話檔案後再試」 (storage is full, delete some conversations or conversation files)</b></summary>

Delete conversations or conversation files you no longer need, then send again. Deleting a conversation also deletes its attachments and files.

Each user's conversation data may take at most 200 MiB in total: every question, answer, research trace, attachment, and conversation file.

</details>

<details><summary><b>Uploading an attachment or document shows 「上傳時間過長，請檢查網路後再試」 (the upload took too long, check the network)</b></summary>

Upload in smaller batches or use smaller files.

An upload must finish within 60 seconds plus 1 second per 32 KiB, for example about 12 minutes for 20 MiB; chat attachments are about one third larger while being sent than the original files.

</details>

## Frontend

<details><summary><b>The frontend shows network or CORS errors</b></summary>

- **Without `frontend/.env`**: make sure the backend is running on port 8001. The frontend reaches `http://127.0.0.1:8001` through the Vite proxy.
- **With an absolute `VITE_API_BASE`**: add the frontend origin (for example `http://localhost:3001`) to the backend's `ALLOWED_ORIGINS`. The browser calls the backend directly.
- **With a `bun run build` output**: rebuild after changing the API address. The CSP's `connect-src` allows only the `VITE_API_BASE`/`VITE_API_URL` origin from build time.

</details>

<details><summary><b>Other devices on the LAN cannot reach the frontend started with <code>bun run dev</code></b></summary>

Build with `bun run build` and serve `frontend/build/` from a real web server such as nginx that reverse-proxies `/api` to the backend.

The Vite dev and preview servers listen on `localhost` only, on purpose: dev-server endpoints such as `/__open-in-editor` must not be exposed.

</details>

<details><summary><b><code>bun install</code> fails with <code>lockfile had changes, but lockfile is frozen</code></b></summary>

Make sure `package.json` and `bun.lock` come from the same revision. To add or upgrade a package on purpose, update `bun.lock` as described under [Dependencies](../.github/CONTRIBUTING_en.md#dependencies) and commit both.

`frontend/bunfig.toml` sets `frozenLockfile = true`, so the install fails when the two files disagree and does not rewrite the pinned versions.

</details>

## Retrieval and tools

<details><summary><b>Every question reports that the knowledge base has nothing relevant</b></summary>

1. Make sure documents were uploaded and that `total_vectors` in `GET /api/admin/vector-store/info` (admin only) is above 0.
2. If the index is fine, the relevance threshold may be too high; calibrate it with a real golden set as described in [calibrating the relevance threshold](configuration_en.md#calibrating-the-relevance-threshold).

</details>

<details><summary><b>Clicking the approval card shows 「無法送出決定，可能已逾時」 (could not send the decision, it may have timed out)</b></summary>

Ask again, and have the asking user approve within 5 minutes.

A pending approval lasts only 300 seconds; after that the agent treats it as a denial and carries on. Each approval can be answered only once, and replies from any account other than the asking user fail too.

</details>

<details><summary><b>A read-only tool asks for approval every time</b></summary>

Once you are sure the tool does not change external systems, an admin can edit it on the AI tools page and untick:

- **Custom API tools**: 「AI 呼叫前需使用者在對話中確認」 (ask the user in the chat before the AI calls it). The default follows the HTTP method.
- **MCP servers**: 「AI 呼叫此伺服器的工具前需使用者在對話中確認」 (ask before the AI calls this server's tools). Approval is required by default.

When a card says 「AI 想開啟內文中找到的網址」 (the AI wants to open a URL found in content), choose 「這次提問都允許」 (allow for this question) for that site, or paste the URL into the question yourself, and it is not asked about. This is a fixed rule once internal data has been read and cannot be turned off.

If approval comes back after you unticked it, one of these may be the reason:

- **The MCP server was discovered again**: new or changed tools, resources, or prompts make the server require approval again; so does the first discovery after changing the transport, command, arguments, or URL. The note shown after discovery lists the changes; untick the option again once they look right.
- **Arazzo workflows imported by an older release**: those imported with 2026.12.0 or earlier always need approval. Import them again, and the tool's own setting applies.
- **"技能列出的工具免核准" (tools the skill lists skip approval) was switched off**: this happens when an API tool the skill lists is added, deleted, or given another method, URL, or workflow, or when an MCP tool it lists is added or changed. An admin can check the change and turn it on again for the skill on the AI tools page.

</details>

<details><summary><b>「OAuth 授權」 (OAuth authorization) of an MCP server fails with 「OAuth 回呼網址必須使用 HTTPS 或 localhost」 (the callback URL must use HTTPS or localhost)</b></summary>

Serve AskMiao over HTTPS. If a reverse proxy in front already terminates TLS, it must send `X-Forwarded-Proto: https`, and `FRONT_PROXY_IP` must be set; see [deployment guide: serving over HTTPS](deployment_en.md#serving-over-https).

The cause is that the backend sees the user as connected over HTTP.

</details>

<details><summary><b>「OAuth 授權」 of an MCP server fails with 「MCP 伺服器指定的授權伺服器與設定中確認過的不同，或尚未確認」 (the authorization server differs from the confirmed one, or is not confirmed yet)</b></summary>

The parentheses in the message show the issuer, authorization endpoint, and token endpoint the MCP server currently points to. Check whether this is the service that issued the client_id:

- **It is**: edit the MCP server, put the issuer in 「授權伺服器（發行者）」 (authorization server, issuer), save, and authorize again.
- **It is not the service you expect**: leave the field alone and ask the provider of the MCP server first.

For a server whose OAuth client_id was entered by an admin, the authorization server that issued that client_id must be entered too.

</details>