# Troubleshooting

[繁體中文](troubleshooting.md) | [English](troubleshooting_en.md)

> Common error messages during installation, startup, and everyday use, and how to fix them. For problems specific to a Docker Compose deployment see the [deployment guide](deployment_en.md); for issues after upgrading from an older release see the troubleshooting part of each release in the [upgrade guide](upgrading_en.md).

- [Backend startup](#backend-startup)
- [Accounts, sign-in, and rate limits](#accounts-sign-in-and-rate-limits)
- [Frontend](#frontend)
- [Retrieval and tools](#retrieval-and-tools)

## Backend startup

<details><summary><b>The backend fails to start with <code>Field required</code></b></summary>

A required setting is missing from `.env`; the error names the fields. Add them as listed under [configuration reference: required settings](configuration_en.md#required-settings). When upgrading from an older release, the [upgrade guide](upgrading_en.md) lists the required settings each release added, such as `SKILLS_DIR` in 6.0.0 and `LOG_DIR` in 8.0.0.

If the field is `EMAIL_ENABLED`, add `EMAIL_ENABLED=false` when you do not need email; to use it, see [configuration reference: sending email](configuration_en.md#sending-email).

</details>

<details><summary><b>The backend fails to start with a message about <code>EMAIL_ENABLED=true</code>, <code>PUBLIC_URL</code>, <code>SMTP_</code>, or <code>EMAIL_FROM</code></b></summary>

The email settings are incomplete or malformed. Fix them as the message says:

- 「EMAIL_ENABLED=true 時必須設定 …」 (EMAIL_ENABLED=true requires …): add the settings it lists. If you do not need email, set `EMAIL_ENABLED` to `false`.
- 「PUBLIC_URL 必須是使用者開啟網站的完整 http 或 https 網址…」 (PUBLIC_URL must be the full http or https address users open the site at): enter one full address, for example `https://askmiao.example.com`, without a user name or password, `?`, or `#`.
- 「SMTP_USERNAME 與 SMTP_PASSWORD 要一起設定，或都不設定」 (set both SMTP_USERNAME and SMTP_PASSWORD, or neither): add the missing one, or leave both empty.
- 「SMTP_SECURITY=none 時不可設定 SMTP_USERNAME 與 SMTP_PASSWORD…」 (no user name and password with SMTP_SECURITY=none): if the mail server needs a sign-in, use `starttls` or `tls`.
- `SMTP_PORT`, `SMTP_SECURITY`, or `EMAIL_FROM` followed by an explanation in English: the value is malformed. `SMTP_SECURITY` can only be `starttls`, `tls`, or `none`, and `EMAIL_FROM` must be a complete email address whose domain does not end in `.local` or `.test`.

Each setting is described in [configuration reference: sending email](configuration_en.md#sending-email).

</details>

<details><summary><b>The backend fails to start with <code>TOOL_SECRETS_KEY 必須是 Fernet 金鑰</code> (TOOL_SECRETS_KEY must be a Fernet key)</b></summary>

`TOOL_SECRETS_KEY` is still the template placeholder or is not a valid Fernet key. Generate one with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` and put it in `backend/.env`. Keep this key safe: after switching to a new key, the stored credentials of custom API tools and MCP servers and the keys of API connections can no longer be decrypted: enter the tool credentials again on the AI tools page, and the connection keys under Profile or "Admin → Shared API connections". If the key was only entered wrongly, restore the original key before editing any tool: saving with the fields left empty clears tool credentials that cannot be decrypted.

</details>

<details><summary><b>The backend fails to start with an error about the RSA keys or <code>backend/keys</code></b></summary>

JWTs are always signed with the RSA keys, and the backend refuses to start when it cannot load or generate them instead of falling back to a shared secret. Make sure `jwt_private.pem` and `jwt_public.pem` in `backend/keys/` are intact and readable; on the first start the backend account must be able to write to that directory.

</details>

<details><summary><b>The backend fails to start because the reranker cannot load</b></summary>

The reranker is required. The first start downloads it from Hugging Face, so check the network and make sure `HF_HUB_OFFLINE` is not `true`; if the models were downloaded before, point `HF_HOME` at that cache.

</details>

<details><summary><b><code>python init_db.py</code> fails with <code>near "EXISTS": syntax error</code></b></summary>

SQLite does not need `init_db.py`; the backend creates the tables at startup. The script only adds missing columns and indexes to older PostgreSQL databases.

</details>

<details><summary><b><code>docker compose</code> refuses to start with a message containing <code>is required</code></b></summary>

The variable named in the message is missing from `deploy/.env`. Variables added by a new release are not put into an existing file automatically; add them as listed in the variable table of [deployment guide: generate `deploy/.env`](deployment_en.md#2-generate-deployenv). `FRONT_PROXY_IP` may be empty when there is no reverse proxy in front, but the line `FRONT_PROXY_IP=` must be there.

</details>

<details><summary><b>The backend log says 「<code>users.username</code> 有 N 個帳號只差大小寫」 (N accounts differ only in upper and lower case)</b></summary>

User names and emails must be unique regardless of case, which a unique index in the database enforces. When existing accounts already differ only in case, the backend skips that index and logs this warning (for emails it says `users.email`); everything else keeps working. On the Admin page, give the accounts whose ids the message lists different names or emails, then restart the backend.

</details>

<details><summary><b>After the backend starts, some documents show 「處理中」 (processing) and cannot be found by searches</b></summary>

Documents whose indexing did not finish last time are indexed again one by one in the background after the backend starts, and can be searched once that is done. Pressing "重建索引" (rebuild index) meanwhile returns 「索引重建或補建正在進行中，請等待完成後再試」 (indexing is still in progress, try again when it finishes). A document that fails stays at 「處理中」 and is tried again at the next start; one whose rebuild is cut off by a backend stop 3 times in a row is no longer retried automatically. The backend log gives the file name in both cases: press "重建索引" on the knowledge base page, and if that fails too, delete the document and upload it again.

</details>

## Accounts, sign-in, and rate limits

<details><summary><b>The knowledge base, AI tools, and admin pages are missing after signing in</b></summary>

Those pages are admin-only. Follow [Create the first admin](../README_en.md#4-create-the-first-admin) and sign in again.

</details>

<details><summary><b>Signing in returns <code>429</code> with 「登入失敗次數過多，請稍後再試」 (too many failed logins, try again later)</b></summary>

When the failures within `LOGIN_FAILURE_WINDOW_SECONDS` seconds reach any of these thresholds, logins pause for `LOGIN_LOCKOUT_SECONDS` seconds, and even the right password is refused meanwhile; the `Retry-After` header gives the seconds left.

| Where the failures come from | Threshold | What is paused |
|---|---|---|
| One source address signing in to one account | `LOGIN_MAX_FAILURES_PER_ACCOUNT` | Logins to that account from that address |
| All source addresses signing in to one account | 5 times `LOGIN_MAX_FAILURES_PER_ACCOUNT` | All logins to that account |
| One source address signing in to any account | `LOGIN_MAX_FAILURES_PER_ADDRESS` | All logins from that address |

- The user name and the email of the same account share one count. A wrong current password when changing the password or the email counts as well; past the threshold the message is 「密碼錯誤次數過多，請稍後再試」 (too many wrong passwords, try again later).
- The pause lifts on its own. The counts live only in the backend process's memory, so restarting the backend also clears them.
- Behind the Vite dev proxy or a reverse proxy, every user's failures add up on the same source address, and reaching `LOGIN_MAX_FAILURES_PER_ADDRESS` pauses logins for everyone. Keep the per-address threshold looser than the per-account one, and let the backend see the real client addresses: with `deploy/`, set `FRONT_PROXY_IP` (see [deployment guide: serving over HTTPS](deployment_en.md#serving-over-https)); in other setups, set `FORWARDED_ALLOW_IPS` if the reverse proxy in front overwrites `X-Forwarded-For`.

</details>

<details><summary><b>The API returns <code>429 Too Many Requests</code></b></summary>

Check the message in the response first:

- `Rate limit exceeded. Please try again later.`: the rate limit, counted per connecting IP, 300 requests per 60 seconds by default. Behind the Vite dev proxy or a reverse proxy every user shares one IP, so raise `RATE_LIMIT_PER_MINUTE` if needed, or count real client IPs instead: with `deploy/`, set `FRONT_PROXY_IP`; in other setups, set the proxy's address as `FORWARDED_ALLOW_IPS` if the reverse proxy in front overwrites `X-Forwarded-For`.
- 「每位使用者最多同時進行 2 個對話回應」 (at most 2 answers at a time per user): wait for one of the answers to finish, or stop it.
- 「同時傳送的大型內容過多」 (too much large content is being sent at once): the attachments of questions still being answered have reached the limit (64 MiB per user, 512 MiB for the whole site; attachments are about one third larger while being sent than the original files); send again after the earlier questions have been answered.
- 「目前處理檔案的人較多」 (many people are processing files) or 「每位使用者最多同時有 8 個檔案等待處理」 (at most 8 files waiting per user): the slots shared by previews and file reading are taken; try again later.
- 「這個回答已經在太多分頁中開啟」 (this answer is open in too many tabs): at most 10 tabs can receive the same answer at once; close other tabs and reload.
- 「每位使用者最多同時進行 2 個連線測試或模型查詢」 (at most 2 connection tests or model queries at a time per user): wait for the current API connection test or model list query to finish.
- 「嘗試次數過多，請稍後再試」 (too many attempts, try again later): one source address can register at most 100 times an hour, and one account can change its email at most 20 times an hour. With email turned on, one source address can ask for at most 100 verification letters an hour, and one email address gets at most 20 attempts to complete a registration an hour.

</details>

<details><summary><b>No verification letter arrives after turning on email</b></summary>

When the page says the letter was sent, only the request has succeeded; the letter itself is sent in the background. Check in this order:

1. Look in the spam folder, and make sure the address was typed correctly.
2. Run `python scripts/send_test_email.py you@example.com` in `backend/` (with `deploy/`, `docker compose exec backend python scripts/send_test_email.py you@example.com`). If it fails, it prints the reason: when it cannot connect, check `SMTP_HOST`, `SMTP_PORT`, and the firewall; when the sign-in fails, check the user name and password; when the certificate is rejected, make sure `SMTP_HOST` matches the name on the certificate.
3. If the test letter goes out, look at `app.log` or `docker compose logs backend`:
   - 「信件寄送失敗」 (sending failed): `error` is the kind of error and `smtp_code` is the mail server's reply code. Common causes are that the server refused the recipient or does not allow sending as `EMAIL_FROM`.
   - 「收件位址在一小時內的信件已達上限，沒有寄出」 (the recipient has reached the hourly limit): one address gets at most 5 letters of the same kind an hour; ask again an hour later.
   - 「等待寄出的信件已達 100 封，丟棄一封」 (100 letters are waiting, one was dropped): ask again after the earlier letters have been sent.
4. If the log has none of these, the mail server has accepted the letter; check its delivery records. If the backend was restarted before the letter was sent, the waiting letter is lost; ask for a new one.

When an address that already has an account is used to register, the letter has no registration link and says that the account exists. If opening a link shows 「連結無效或已過期，請重新申請」 (the link is invalid or has expired), it is older than 60 minutes, was already used, or the password or email changed after the request; ask for a new one.

</details>

<details><summary><b>Sending a question shows 「儲存空間已達上限，請刪除部分對話或對話檔案後再試」 (storage is full, delete some conversations or conversation files)</b></summary>

Each user's conversation data may take at most 200 MiB in total: every question, answer, research trace, attachment, and conversation file. Delete conversations or conversation files you no longer need, then send again; deleting a conversation also deletes its attachments and files.

</details>

<details><summary><b>Uploading an attachment or document shows 「上傳時間過長，請檢查網路後再試」 (the upload took too long, check the network)</b></summary>

An upload must finish within 60 seconds plus 1 second per 32 KiB, for example about 12 minutes for 20 MiB; chat attachments are about one third larger while being sent than the original files. On a slow network, upload in smaller batches or use smaller files.

</details>

## Frontend

<details><summary><b>The frontend shows network or CORS errors</b></summary>

- Without `frontend/.env`, the frontend reaches `http://127.0.0.1:8001` through the Vite proxy, so make sure the backend is running on that port.
- With an absolute `VITE_API_BASE`, the browser calls the backend directly, and the backend's `ALLOWED_ORIGINS` must include the frontend origin (for example `http://localhost:3001`).
- With a `bun run build` output, the CSP's `connect-src` allows only the `VITE_API_BASE`/`VITE_API_URL` origin from build time; rebuild after changing the API address.

</details>

<details><summary><b>Other devices on the LAN cannot reach the frontend started with <code>bun run dev</code></b></summary>

The Vite dev and preview servers listen on `localhost` only, on purpose (dev-server endpoints such as `/__open-in-editor` must not be exposed). Build with `bun run build` and serve `frontend/build/` from a real web server such as nginx that reverse-proxies `/api` to the backend.

</details>

<details><summary><b><code>bun install</code> fails with <code>lockfile had changes, but lockfile is frozen</code></b></summary>

`frontend/bunfig.toml` sets `frozenLockfile = true`, so the install fails whenever `package.json` and `bun.lock` disagree instead of rewriting the pinned versions. Make sure both files come from the same revision; to add or upgrade a package on purpose, update `bun.lock` as described under [Dependencies](../.github/CONTRIBUTING_en.md#dependencies) and commit both.

</details>

## Retrieval and tools

<details><summary><b>Every question reports that the knowledge base has nothing relevant</b></summary>

Make sure documents were uploaded and that `total_vectors` in `GET /api/admin/vector-store/info` (admin only) is above 0. If the index is fine, the relevance threshold may be too high; calibrate it with a real golden set as described in [calibrating the relevance threshold](configuration_en.md#calibrating-the-relevance-threshold).

</details>

<details><summary><b>Clicking the approval card shows 「無法送出決定，可能已逾時」 (could not send the decision, it may have timed out)</b></summary>

A pending approval lasts only 300 seconds; after that the agent treats it as a denial and carries on, and each approval can be answered only once. Replies from any account other than the asking user fail the same way. Ask again and approve within 5 minutes.

</details>

<details><summary><b>A read-only tool asks for approval every time</b></summary>

MCP servers require approval by default, and custom API tools follow their HTTP method. Once you are sure the tool does not change external systems, an admin can edit the tool on the AI tools page and untick 「AI 呼叫前需使用者在對話中確認」 ("ask the user in the chat before the AI calls it"); for an MCP server, untick 「AI 呼叫此伺服器的工具前需使用者在對話中確認」.

A card that says 「AI 想開啟內文中找到的網址」 ("the AI wants to open a URL found in content") is a fixed rule once internal data has been read and cannot be turned off. Choose 「這次提問都允許」 (allow for this question) for that site, or paste the URL into the question yourself, and it is not asked about.

If approval comes back after you unticked it, one of these may be the reason:

- Discovering an MCP server again found new or changed tools, resources, or prompts, which makes the server require approval again; so does the first discovery after changing the transport, command, arguments, or URL. The note shown after discovery lists the changes; untick the option again once they look right.
- Arazzo workflows imported with 2026.12.0 or an earlier release always need approval; import them again, and the tool's own setting applies.
- Approval was skipped through "技能列出的工具免核准" (tools the skill lists skip approval). That option is switched off when an API tool the skill lists is added, deleted, or given another method, URL, or workflow, or when an MCP tool it lists is added or changed. An admin can check the change and turn it on again for the skill on the AI tools page.

</details>

<details><summary><b>「OAuth 授權」 (OAuth authorization) of an MCP server fails with 「OAuth 回呼網址必須使用 HTTPS 或 localhost」 (the callback URL must use HTTPS or localhost)</b></summary>

The backend sees the user as connected over HTTP. Serve AskMiao over HTTPS. If a reverse proxy in front already terminates TLS, it must send `X-Forwarded-Proto: https`, and `FRONT_PROXY_IP` must be set; see [deployment guide: serving over HTTPS](deployment_en.md#serving-over-https).

</details>

<details><summary><b>「OAuth 授權」 of an MCP server fails with 「MCP 伺服器指定的授權伺服器與設定中確認過的不同，或尚未確認」 (the authorization server differs from the confirmed one, or is not confirmed yet)</b></summary>

For a server whose OAuth client_id was entered by an admin, the authorization server that issued that client_id must be entered too. The parentheses in the message show the issuer, authorization endpoint, and token endpoint the MCP server currently points to. Check that this is the service that issued the client_id, then edit the MCP server, put the issuer in 「授權伺服器（發行者）」 (authorization server, issuer), save, and authorize again. If it is not the service you expect, leave the field alone and ask the provider of the MCP server first.

</details>