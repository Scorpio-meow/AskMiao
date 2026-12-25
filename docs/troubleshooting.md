# 疑難排解

[繁體中文](troubleshooting.md) | [English](troubleshooting_en.md)

> 安裝、啟動與日常使用時常見的錯誤訊息與處理方式。Docker Compose 部署的問題另見 [部署指南](deployment.md)，升級後的狀況見 [升級指南](upgrading.md) 各版本的「常見狀況」。

- [後端啟動](#後端啟動)
- [帳號、登入與速率限制](#帳號登入與速率限制)
- [前端](#前端)
- [檢索與工具](#檢索與工具)

## 後端啟動

<details><summary><b>後端啟動失敗，出現 <code>Field required</code></b></summary>

`.env` 缺少必填設定。對照 [設定參考：必填設定](configuration.md#必填設定)，補上錯誤訊息列出的欄位。每一版新增的必填設定列在 [升級指南](upgrading.md)，例如 6.0.0 的 `SKILLS_DIR` 與 8.0.0 的 `LOG_DIR`。

欄位是 `EMAIL_ENABLED` 時，不需要寄信就加上 `EMAIL_ENABLED=false`；要寄信時見 [設定參考：寄信](configuration.md#寄信)。

</details>

<details><summary><b>後端啟動失敗，訊息提到 <code>EMAIL_ENABLED=true</code>、<code>PUBLIC_URL</code>、<code>SMTP_</code> 或 <code>EMAIL_FROM</code></b></summary>

寄信的設定不完整或格式不符。依訊息修正，各項設定見 [設定參考：寄信](configuration.md#寄信)：

- 「EMAIL_ENABLED=true 時必須設定 …」：補上列出的設定。不需要寄信時，把 `EMAIL_ENABLED` 改為 `false`。
- 「PUBLIC_URL 必須是使用者開啟網站的完整 http 或 https 網址…」：填入一個完整網址，例如 `https://askmiao.example.com`，不可含帳號密碼、`?` 或 `#`。
- 「SMTP_USERNAME 與 SMTP_PASSWORD 要一起設定，或都不設定」：補上另一個，或兩個都留空。
- 「SMTP_SECURITY=none 時不可設定 SMTP_USERNAME 與 SMTP_PASSWORD…」：郵件伺服器需要登入時，改用 `starttls` 或 `tls`。
- `SMTP_PORT`、`SMTP_SECURITY` 或 `EMAIL_FROM` 後面接著英文說明：值的格式不符。`SMTP_SECURITY` 只能是 `starttls`、`tls` 或 `none`；`EMAIL_FROM` 必須是完整的電子郵件，網域不可以是 `.local` 或 `.test` 結尾。

</details>

<details><summary><b>後端啟動失敗，訊息為 <code>TOOL_SECRETS_KEY 必須是 Fernet 金鑰</code></b></summary>

- **第一次設定**：以 `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` 產生一組填入 `backend/.env`，並妥善保存。
- **原本的金鑰填錯**：先改回原本的金鑰再編輯工具。無法解密的工具憑證，編輯時留空儲存就會清除。
- **換成新金鑰**：原本儲存的憑證與金鑰都無法解密。自訂 API 工具與 MCP 伺服器的憑證要在「AI 工具」頁重新輸入，API 連線的金鑰要在「個人資料」或「管理後台 → 共用 API 連線」重新輸入。

原因是 `TOOL_SECRETS_KEY` 仍是範本的佔位字串，或不是有效的 Fernet 金鑰。

</details>

<details><summary><b>後端啟動失敗，錯誤與 RSA 金鑰或 <code>backend/keys</code> 有關</b></summary>

確認 `backend/keys/` 內的 `jwt_private.pem`、`jwt_public.pem` 完整可讀；首次啟動時，後端帳號要能寫入該目錄。

JWT 只以 RSA 金鑰簽署，金鑰無法載入或產生時後端拒絕啟動，不會退回共用金鑰。

</details>

<details><summary><b>後端啟動失敗，訊息為「無法載入重排模型」</b></summary>

- **首次啟動**：確認能連上 Hugging Face 下載模型，且 `HF_HUB_OFFLINE` 不是 `true`。
- **已下載過模型**：確認 `HF_HOME` 指向原本的快取目錄。

重排模型是必要元件，無法載入時後端不會啟動。

</details>

<details><summary><b>執行 <code>python init_db.py</code> 出現 <code>near "EXISTS": syntax error</code></b></summary>

使用 SQLite 時不需要執行 `init_db.py`，後端啟動時會自動建立資料表。這個腳本只用來替舊版 PostgreSQL 資料庫補欄位與索引。

</details>

<details><summary><b><code>docker compose</code> 拒絕啟動，訊息含 <code>is required</code></b></summary>

依 [部署指南：產生 `deploy/.env`](deployment.md#2-產生-deployenv) 的變數表，把訊息中的變數補進 `deploy/.env`。`FRONT_PROXY_IP` 在前方沒有反向代理時可以是空值，但要有 `FRONT_PROXY_IP=` 這一行。

新版本新增的變數不會自動加進既有的檔案。

</details>

<details><summary><b>後端日誌出現「<code>users.username</code> 有 N 個帳號只差大小寫」</b></summary>

到「管理後台」把訊息列出編號的帳號改成不同的名稱或電子郵件，再重新啟動後端。

使用者名稱與電子郵件不分大小寫都不可重複，由資料庫的唯一索引確保。既有帳號已經只差大小寫時，後端會略過這個索引並記錄警告（電子郵件是 `users.email`），其他功能照常使用。

</details>

<details><summary><b>後端啟動後，有些文件顯示「處理中」且搜尋不到</b></summary>

先等背景重建完成。後端啟動後會逐一重建上次沒有完成索引的文件，完成後就能搜尋；期間按「重建索引」會收到「索引重建或補建正在進行中，請等待完成後再試」。

下列情況後端日誌會列出檔名。在「知識庫」頁按「重建索引」，仍然失敗時刪除後重新上傳：

- **重建失敗**：文件維持「處理中」，下次啟動時再試一次。
- **連續 3 次在重建同一份文件時遇到後端中斷**：不再自動重試。

</details>

## 帳號、登入與速率限制

<details><summary><b>登入後看不到「知識庫」、「AI 工具」與「管理後台」</b></summary>

依 [建立第一位管理員](../README.md#4-建立第一位管理員) 設定後重新登入。這些頁面只限管理員。

</details>

<details><summary><b>登入時回傳 <code>429</code>，訊息為「登入失敗次數過多，請稍後再試」</b></summary>

等回應的 `Retry-After` 標頭所列的秒數過後再登入，期間即使密碼正確也不接受。到期後自動解除；計數只存在後端行程的記憶體中，重新啟動後端也會清除。

`LOGIN_FAILURE_WINDOW_SECONDS` 秒內的失敗次數達到下列任一門檻時，登入暫停 `LOGIN_LOCKOUT_SECONDS` 秒：

| 失敗的來源 | 門檻 | 暫停的範圍 |
|---|---|---|
| 同一個來源位址登入同一個帳號 | `LOGIN_MAX_FAILURES_PER_ACCOUNT` | 這個位址登入這個帳號 |
| 所有來源位址登入同一個帳號 | `LOGIN_MAX_FAILURES_PER_ACCOUNT` 的 5 倍 | 這個帳號的所有登入 |
| 同一個來源位址登入任何帳號 | `LOGIN_MAX_FAILURES_PER_ADDRESS` | 這個位址的所有登入 |

- **合併計數**：使用者名稱與電子郵件屬於同一個帳號時合併計數。變更密碼或電子郵件時輸入錯誤的目前密碼也會計入，達到門檻後的訊息是「密碼錯誤次數過多，請稍後再試」。
- **所有人同時暫停登入**：經由 Vite 開發代理或反向代理連線時，所有使用者的失敗次數都累計在同一個來源位址上，合計達到 `LOGIN_MAX_FAILURES_PER_ADDRESS` 就全部暫停。請讓依位址的門檻比依帳號的寬，並讓後端看到真實的用戶端位址：
  - 以 `deploy/` 部署：設定 `FRONT_PROXY_IP`，見 [部署指南：以 HTTPS 對外提供](deployment.md#以-https-對外提供)。
  - 其他部署方式：前方的反向代理會覆寫 `X-Forwarded-For` 時，把代理位址設為 `FORWARDED_ALLOW_IPS`。

</details>

<details><summary><b>API 回傳 <code>429 Too Many Requests</code></b></summary>

先看回應的訊息：

- `Rate limit exceeded. Please try again later.`：速率限制，依實際連線的來源 IP 計算，預設每 60 秒 300 次。經由 Vite 開發代理或反向代理時所有使用者共用同一個 IP，可調高 `RATE_LIMIT_PER_MINUTE`，或依上一項的方式讓後端看到真實的用戶端位址。
- 「每位使用者最多同時進行 2 個對話回應」：等其中一個回答完成，或按停止。
- 「同時傳送的大型內容過多」：等前面的問題回答完再送。還沒回答完的問題所帶的附件合計達到上限（每位使用者 64 MiB，全站 512 MiB；附件傳送時約比原檔大三分之一）。
- 「目前處理檔案的人較多」或「每位使用者最多同時有 8 個檔案等待處理」：稍後再試。預覽與讀取檔案共用的處理名額已滿。
- 「這個回答已經在太多分頁中開啟」：關閉其他分頁後重新整理。同一個回答最多同時有 10 個分頁接收。
- 「每位使用者最多同時進行 2 個連線測試或模型查詢」：等目前的 API 連線測試或模型清單查詢完成。
- 「嘗試次數過多，請稍後再試」：達到每小時的次數上限。
  - 同一個來源位址最多註冊 100 次，同一個帳號最多變更電子郵件 20 次。
  - 啟用寄信時，同一個來源位址最多申請驗證信 100 次，同一個電子郵件最多嘗試完成註冊 20 次。

</details>

<details><summary><b>啟用寄信後，收不到驗證信</b></summary>

頁面顯示已寄出只代表申請成功，信會在背景寄出。依序檢查：

1. 看垃圾郵件匣，並確認電子郵件沒有填錯。
2. 在 `backend/` 執行 `python scripts/send_test_email.py you@example.com`（以 `deploy/` 部署時是 `docker compose exec backend python scripts/send_test_email.py you@example.com`）。失敗時會印出原因：
   - 無法連線：檢查 `SMTP_HOST`、`SMTP_PORT` 與防火牆。
   - 登入失敗：檢查帳號密碼。
   - 憑證錯誤：確認 `SMTP_HOST` 和憑證上的名稱相同。
3. 測試信寄得出去時，查看 `app.log` 或 `docker compose logs backend`：
   - 「信件寄送失敗」：`error` 是錯誤種類，`smtp_code` 是郵件伺服器的回應代碼。常見原因是伺服器拒絕收件人，或不允許以 `EMAIL_FROM` 寄信。
   - 「收件位址在一小時內的信件已達上限，沒有寄出」：1 小時後再申請。同一個電子郵件的同一種信每小時最多 5 封。
   - 「等待寄出的信件已達 100 封，丟棄一封」：等前面的信寄出後再申請。
4. 日誌沒有這些訊息時，郵件伺服器已經接受了信，請查看它的寄送紀錄。後端在寄出前重新啟動過時，等待中的信會遺失，請重新申請。

其他情況：

- **信中沒有註冊連結**：這個電子郵件已有帳號，信的內容會說明。
- **開啟連結後顯示「連結無效或已過期，請重新申請」**：重新申請。連結已超過 60 分鐘、已經用過，或申請後變更過密碼或電子郵件。

</details>

<details><summary><b>送出問題時顯示「儲存空間已達上限，請刪除部分對話或對話檔案後再試」</b></summary>

刪除不需要的對話或對話檔案後再送出。刪除對話會一併刪除其中的附件與檔案。

每位使用者的對話資料合計最多 200 MiB，包含所有問題、回答、研究過程、附件與對話檔案。

</details>

<details><summary><b>上傳附件或文件時顯示「上傳時間過長，請檢查網路後再試」</b></summary>

分批上傳，或改用較小的檔案。

上傳要在 60 秒加上每 32 KiB 1 秒的時間內傳完，例如 20 MiB 約 12 分鐘；聊天附件傳送時約比原檔大三分之一。

</details>

## 前端

<details><summary><b>前端出現網路錯誤或 CORS 錯誤</b></summary>

- **沒有 `frontend/.env`**：確認後端已在 8001 埠啟動。前端經 Vite 代理連到 `http://127.0.0.1:8001`。
- **設定了 `VITE_API_BASE` 等絕對網址**：把前端的來源（例如 `http://localhost:3001`）加入後端的 `ALLOWED_ORIGINS`。瀏覽器會直接呼叫後端。
- **使用 `bun run build` 的建置產物**：變更 API 位址後重新建置。CSP 的 `connect-src` 只允許建置當時 `VITE_API_BASE`／`VITE_API_URL` 的來源。

</details>

<details><summary><b>區網內的其他裝置連不上 <code>bun run dev</code> 的前端</b></summary>

以 `bun run build` 建置，再由 nginx 等正式網頁伺服器提供 `frontend/build/`，並把 `/api` 反向代理到後端。

Vite 開發與預覽伺服器刻意只監聽 `localhost`，因為開發伺服器的 `/__open-in-editor` 等端點不應對外開放。

</details>

<details><summary><b><code>bun install</code> 失敗，訊息為 <code>lockfile had changes, but lockfile is frozen</code></b></summary>

確認 `package.json` 與 `bun.lock` 來自同一個版本。有意新增或升級套件時，依 [相依套件](../.github/CONTRIBUTING.md#相依套件) 更新 `bun.lock` 並一起提交。

`frontend/bunfig.toml` 設定 `frozenLockfile = true`，兩個檔案不一致時安裝直接失敗，不會改寫鎖定的版本。

</details>

## 檢索與工具

<details><summary><b>每個問題都回報「知識庫中查無相關資料」</b></summary>

1. 確認已上傳文件，且管理員呼叫 `GET /api/admin/vector-store/info` 時 `total_vectors` 大於 0。
2. 索引正常時，可能是相關性門檻太高，依 [校準相關性門檻](configuration.md#校準相關性門檻) 以實際問答集調整。

</details>

<details><summary><b>核准卡片按下後顯示「無法送出決定，可能已逾時」</b></summary>

重新提問，並由發問者在 5 分鐘內按下核准。

待核准項目只保留 300 秒，逾時後 Agent 視為拒絕並繼續回答。同一項目只能回覆一次，以發問者以外的帳號回覆也會失敗。

</details>

<details><summary><b>只會讀取資料的工具，每次都要求核准</b></summary>

確認工具不會改動外部系統後，管理員可在「AI 工具」頁編輯，取消勾選下列選項：

- **自訂 API 工具**：「AI 呼叫前需使用者在對話中確認」。預設值依 HTTP 方法決定。
- **MCP 伺服器**：「AI 呼叫此伺服器的工具前需使用者在對話中確認」。預設需要核准。

卡片寫「AI 想開啟內文中找到的網址」時，同一個網站可以選「這次提問都允許」，或直接把網址貼在問題裡，就不會詢問。這是讀過內部資料後的固定規則，不能關閉。

取消勾選後又開始要求核准時，可能是下列原因：

- **重新探索 MCP 伺服器**：發現新增或變更的工具、資源或提示詞時，伺服器會恢復成需要核准；修改傳輸方式、指令、參數或網址後的第一次探索也一樣。探索後的說明會列出變更，確認沒有問題再取消勾選。
- **舊版匯入的 Arazzo 工作流程**：以 2026.12.0 或更早的版本匯入的都需要核准，重新匯入後才依工具的設定。
- **「技能列出的工具免核准」已關閉**：技能列出的 API 工具新增、改了方法、網址或流程，或被刪除，以及列出的 MCP 工具新增或變更，都會關閉這項設定。管理員確認後，到「AI 工具」頁的技能重新開啟。

</details>

<details><summary><b>MCP 伺服器的「OAuth 授權」失敗，訊息為「OAuth 回呼網址必須使用 HTTPS 或 localhost」</b></summary>

以 HTTPS 提供 AskMiao。已經在前方的反向代理終結 TLS 時，代理要送出 `X-Forwarded-Proto: https`，並設定 `FRONT_PROXY_IP`，見 [部署指南：以 HTTPS 對外提供](deployment.md#以-https-對外提供)。

原因是後端認為使用者以 HTTP 連線。

</details>

<details><summary><b>MCP 伺服器的「OAuth 授權」失敗，訊息為「MCP 伺服器指定的授權伺服器與設定中確認過的不同，或尚未確認」</b></summary>

訊息括號中是 MCP 伺服器目前指定的發行者、授權端點與權杖端點。先確認這就是核發 client_id 的服務：

- **是**：編輯 MCP 伺服器，把發行者填入「授權伺服器（發行者）」，儲存後重新授權。
- **不是預期的服務**：不要填入，先向 MCP 伺服器的提供者確認。

管理員自行填入 OAuth client_id 的伺服器，要另外填寫核發這組 client_id 的授權伺服器。

</details>