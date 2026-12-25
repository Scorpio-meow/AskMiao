# 認證與安全設計

[繁體中文](security-design.md) | [English](security-design_en.md)

> AskMiao 的認證與授權、出站請求防護、工具輸出信任邊界、錯誤代碼與日誌遮蔽。發現漏洞請依 [安全政策](../.github/SECURITY.md) 私下通報。

## 目錄

- [防護總覽](#防護總覽)
- [防護對照](#防護對照)
- [認證與授權](#認證與授權)
- [SSRF 防護](#ssrf-防護)
- [工具輸出信任邊界與聯網限制](#工具輸出信任邊界與聯網限制)
- [錯誤代碼（CWE-209 / CWE-497）](#錯誤代碼cwe-209--cwe-497)
- [日誌雙層遮蔽](#日誌雙層遮蔽)
- [其他防護](#其他防護)

## 防護總覽

- **認證**：以 RSA 金鑰簽署的 JWT 存取權杖，帳號狀態與權限每次請求都取自資料庫。
- **登入與註冊**：登入失敗與註冊都有次數上限。
- **出站請求**：使用者輸入決定的網址先檢查再連線，適用範圍與例外見 [SSRF 防護](#ssrf-防護)。
- **工具憑證與參數**：憑證加密存放，自訂 API 工具只接受宣告過的參數。
- **資源上限**：請求、附件、工具結果與每位使用者的用量都有上限。
- **錯誤代碼**：未預期的例外對外只回傳隨機錯誤代碼。
- **日誌遮蔽**：安全日誌中鍵名屬於密碼、權杖等敏感資料的值換成 `[REDACTED]`。
- **相依套件**：後端與前端都鎖定所有套件的版本。
- **部署**：`HOST`、`RELOAD`、`COOKIE_SECURE` 與 `ENABLE_API_DOCS` 必須明確設定。
- **其他**：安全回應標頭、依來源 IP 的速率限制、CORS 白名單、上傳檢查與反點擊劫持。

## 防護對照

| 威脅 | 防護 | 位置 | 詳細說明 |
|---|---|---|---|
| 文件或網頁夾帶提示注入 | 不可信的內容先處理再包進標記，`web_fetch` 限制可讀取的網址；只能降低成功的機會 | `rag/research_session.py`、`core/untrusted_text.py` | [網址來源限制、包裝前的處理](#工具輸出信任邊界與聯網限制) |
| 對話中的網頁檔把內容傳出去 | 在隔離的 iframe 中預覽，預設不執行腳本 | `api/chat.py`、`services/file_preview.py` | [網頁檔預覽](#其他防護) |
| 使用者填的模型端點耗盡後端資源 | 非管理員個人連線的回應、每人的連線數與同時測試數都有上限 | `core/personal_llm_transport.py`、`api/llm_connections.py` | [LLM API 連線](#ssrf-防護) |
| 偽造或沖掉日誌 | 控制字元跳脫，重複的事件只記彙總，管理操作另存一個日誌檔 | `core/security_logging.py`、`core/security.py` | [日誌雙層遮蔽](#日誌雙層遮蔽) |
| SSRF 與 DNS rebinding | 網址與 DNS 結果逐跳驗證，連線固定在核可的 IP | `core/ssrf_protection.py` | [連線與轉址](#ssrf-防護) |
| Agent 擅自改動外部系統 | 有副作用的工具預設要發問者核准才能呼叫 | `rag/tool_approval.py`、`rag/agent.py` | [自訂 API 與 MCP 工具](#工具輸出信任邊界與聯網限制) |
| 工具設定被濫用 | 工具管理只限管理員，`stdio` 子行程不繼承後端金鑰 | `api/api_tools.py`、`api/mcp.py`、`services/mcp_service.py` | [自訂 API 與 MCP 工具](#工具輸出信任邊界與聯網限制) |
| 模型夾帶工具沒有開放的參數 | 自訂 API 工具只接受宣告過的參數 | `api/api_tools.py` | [自訂 API 與 MCP 工具](#工具輸出信任邊界與聯網限制) |
| 資料庫或備份外流時洩漏工具憑證 | 憑證加密存放，管理 API 只回傳遮蔽字樣 | `core/tool_secrets.py` | [工具憑證](#工具輸出信任邊界與聯網限制) |
| 工具憑證送到別的主機 | 憑證只送往原本設定的位置 | `api/api_tools.py`、`services/arazzo.py`、`services/mcp_oauth.py` | [工具憑證](#工具輸出信任邊界與聯網限制) |
| 帳號停用後權杖仍有效 | 每次請求都讀取帳號狀態，正在產生的回答也定期重新確認 | `core/jwt_auth.py`、`api/chat.py` | [帳號綁定、授權](#認證與授權) |
| 權杖外洩後持續換發 | 重新整理權杖只能使用一次，變更密碼後先前簽發的權杖全部失效 | `core/jwt_auth.py`、`core/token_revocation.py`、`crud/crud_user.py` | [重新整理權杖、變更密碼](#認證與授權) |
| 密碼猜測 | 依帳號與來源位址計算失敗次數，達門檻後暫停登入 | `core/login_throttle.py` | [登入節流](#認證與授權) |
| 任何人都能註冊並使用知識庫與工具 | 可以關閉自行註冊，或要求先驗證電子郵件 | `api/auth.py`、`core/email_links.py`、`services/mailer.py`、`backend/scripts/create_user.py` | [註冊、電子郵件驗證](#認證與授權) |
| 資源耗盡 | 請求、附件、工具結果與串流都有上限，文件在獨立行程中解析 | `core/limits.py`、`core/body_limit.py`、`services/parse_sandbox.py` | [請求本文上限、資源上限](#其他防護) |
| 惡意檔案攻破解析套件 | 解析行程拿不到後端的機密，也不跨使用者共用；檔案與網路的限制依作業系統與核心而定 | `services/parse_sandbox.py`、`core/landlock.py`、`core/seccomp.py` | [文件解析行程](#其他防護) |
| 內部資訊外洩 | 對外只回錯誤代碼，安全日誌遮蔽敏感欄位 | `core/error_response.py`、`core/security_logging.py` | [錯誤代碼](#錯誤代碼cwe-209--cwe-497)、[日誌雙層遮蔽](#日誌雙層遮蔽) |
| SQL 注入進一步執行系統指令 | compose 的 PostgreSQL 以非超級使用者連線 | `backend/init-app-role.sh` | [資料庫帳號](#其他防護) |
| 注入的 HTML 執行腳本 | 建置產物的 CSP 只允許同源與已知雜湊的腳本 | `frontend/vite.config.js` | [建置產物的 CSP](#其他防護) |
| 安裝到被竄改或未經審查的套件版本 | 前後端都依鎖定的版本安裝，後端另驗證雜湊 | `backend/requirements.in`、`frontend/bun.lock` | [相依套件](#其他防護) |

## 認證與授權

```mermaid
sequenceDiagram
    autonumber
    actor User as 使用者（前端）
    participant API as FastAPI
    participant BL as 撤銷名單（資料庫）
    participant DB as 資料庫

    User->>API: POST /api/auth/login（使用者名稱或電子郵件、密碼）
    API->>API: 登入節流：帳號或來源位址暫停中時直接回傳 429
    API->>DB: 查詢帳號並以 Argon2 驗證密碼（失敗時計入節流）
    API-->>User: 存取權杖（JSON）＋ 重新整理權杖（HttpOnly Cookie）
    User->>API: 呼叫 API（Authorization: Bearer）
    API->>API: 驗證 RS256 簽章、到期時間與權杖類型
    API->>BL: 檢查權杖與它的工作階段是否已撤銷
    API->>DB: 依 sub 讀取帳號：存在、啟用、權杖的 iat 與 epoch 符合 tokens_valid_after
    API-->>User: 回應（身分與權限取自資料庫）
    Note over User,API: 存取權杖剩不到 5 分鐘或收到 401 時，前端自動呼叫 /api/auth/refresh
    User->>API: POST /api/auth/refresh（Cookie）
    API->>BL: 檢查撤銷名單：已換發超過 30 秒的權杖再次使用時，撤銷整個工作階段並回傳 401
    API->>DB: 同樣依 sub 確認帳號存在、啟用且權杖符合 tokens_valid_after
    API->>BL: 撤銷用過的重新整理權杖
    API-->>User: 新的存取權杖＋重設 Cookie
    User->>API: POST /api/auth/logout（只驗簽章，存取權杖過期也可）
    API->>BL: 撤銷兩個權杖與它們的工作階段，同一次登入換發過的權杖一起失效
    API-->>User: 刪除 Cookie
```

| 項目 | 設計 |
|---|---|
| 簽章 | 只用 RSA-2048 RS256；金鑰對在 `backend/keys/`，首次啟動自動產生。金鑰無法載入或產生時，任何環境都拒絕啟動，沒有共用金鑰的退路 |
| 存取權杖 | 有效 `ACCESS_TOKEN_EXPIRE_MINUTES` 分鐘，內含 `sub`、`sid`（工作階段的識別碼，同一次登入換發的權杖都相同）、`epoch`（簽發時帳號的 `tokens_valid_after`）、`username`、`email`、`role`、`is_admin`、`iat` 與 `type: access` |
| 帳號綁定 | 每次請求由 `resolve_token_user()` 依 `sub` 讀取帳號；`username`、`role`、`is_admin` 取自資料庫而非權杖 |
| 重新整理權杖 | 有效 `REFRESH_TOKEN_EXPIRE_DAYS` 天，存在 HttpOnly Cookie，只能使用一次；只含 `sub`、`sid`、`epoch`、`iat` 與 `type: refresh` |
| 密碼 | Argon2 雜湊；8 至 256 字元，不限字元種類，但不能是常見密碼 |
| 變更密碼 | `POST /api/auth/change-password` 讓該帳號先前簽發的權杖全部失效，含其他裝置、可能已外洩者與目前這一個 |
| 登入節流 | 失敗次數達門檻後暫停登入 `LOGIN_LOCKOUT_SECONDS` 秒，期間不驗證密碼，直接回傳 `429` 與 `Retry-After`（`LOGIN_THROTTLED` 寫入安全日誌） |
| 註冊 | `ALLOW_REGISTRATION=false` 時 `POST /api/auth/register` 回傳 `403` 並寫入安全日誌（`REGISTER_REJECTED`） |
| 變更電子郵件 | `PUT /api/auth/me` 不論是否啟用寄信，都要輸入目前的密碼；輸入錯誤和登入共用失敗次數，並寫入安全日誌（`EMAIL_CHANGE_FAILED`）。變更後寫入 `USER_EMAIL_UPDATED`，已簽發的權杖不受影響 |
| 電子郵件驗證 | 選用，`EMAIL_ENABLED=true` 時啟用（`core/email_links.py`、`services/mailer.py`）；註冊與變更電子郵件都要開啟信中的連結才會完成 |
| 信中的連結 | 有效 60 分鐘，以登入權杖的金鑰簽署（RS256），但不能當登入權杖使用，登入權杖也不能當連結使用 |
| 寄信的上限與日誌 | 申請、完成註冊與收信都有每小時的次數上限；日誌不含電子郵件與連結 |
| 授權 | 管理員端點依資料庫中該帳號的 `is_admin` 判斷，變更後下一個請求就生效 |
| 撤銷 | 撤銷名單存在資料庫的 `revoked_tokens`，後端重啟後仍有效，多個行程共用 |

**帳號綁定**：符合下列任一項時回傳 `401`。

- 帳號不存在或已停用。
- `iat` 早於帳號的 `tokens_valid_after`。這個時間在建立帳號時等於 `created_at`，防止帳號刪除後 id 被重用；變更密碼時更新為當下。`iat` 保留微秒，同一秒內稍早簽發的權杖同樣無效。
- 權杖的 `epoch` 不等於帳號目前的 `tokens_valid_after`。和重設密碼同時進行的登入或換發，因此拿不到可用的權杖。

**重新整理權杖**

- Cookie 的路徑是 `/api/auth`；`Secure` 由必填的 `COOKIE_SECURE` 決定，不依 `ENVIRONMENT` 推導；`SameSite` 預設 `lax`。
- 換發時先產生新的權杖，再撤銷舊權杖並重設 Cookie。遇到未預期的錯誤回傳 `503`，前端只在收到 `401` 時登出。
- 已換發的權杖再次使用時回傳 `401`。換發後 30 秒內（`REFRESH_REUSE_GRACE_SECONDS`）視為同一個瀏覽器的分頁同時換發，工作階段不受影響；超過 30 秒時，整個工作階段結束，包括同一次登入的存取權杖。
- 安全日誌 `REFRESH_TOKEN_REUSED` 以 `session_ended` 記錄工作階段是否結束。

**密碼**

- 長度與常見密碼的規定適用於註冊、改密碼與管理員重設密碼；前後的空白不計入下限。
- 常見密碼是英國 NCSC 公布的十萬個常用密碼中 8 字元以上的部分，不分大小寫比對，清單在 `core/common_passwords.txt`。
- 舊的 bcrypt 雜湊仍可驗證，登入成功時自動改存 Argon2。只要還有使用中的帳號存著 bcrypt 雜湊，每次失敗的登入都會各做一次 Argon2 與 bcrypt 驗證，讓回應時間一致。
- 雜湊與驗證在執行緒中進行，同時最多 4 個。

**變更密碼**

- 把 `users.tokens_valid_after` 更新為當下，並清除重新整理權杖 Cookie。前端隨即清除登入狀態，同一個瀏覽器的所有分頁都回到登入頁。
- 目前的密碼輸入錯誤和登入共用失敗次數，暫停期間回傳 `429`。
- 處理期間密碼已在別處變更時回傳 `401`，不會覆蓋。

**登入節流**（`app/core/login_throttle.py`）：在 `LOGIN_FAILURE_WINDOW_SECONDS` 秒內分三種方式計數。

- **同一來源位址對同一帳號**：失敗達 `LOGIN_MAX_FAILURES_PER_ACCOUNT` 次時，這個位址暫停登入該帳號，其他位址照常。
- **同一帳號在所有位址合計**：達上一項次數的 5 倍（`LOGIN_ACCOUNT_TOTAL_MULTIPLIER`）時，所有位址都暫停登入該帳號。
- **同一來源位址**：失敗達 `LOGIN_MAX_FAILURES_PER_ADDRESS` 次時，這個位址的登入全部暫停。

計數規則：

- **帳號的認定**：存在的帳號以帳號 id 計數，使用者名稱與電子郵件共用同一份次數；其他名稱依輸入的文字計數，大小寫或空白不同就分開計算。
- **不存在或已停用的帳號**：同樣計數，並對假雜湊驗一次密碼，回應內容與時間都與存在的帳號相同。
- **同時送出的大量請求**：拿到密碼雜湊名額後再檢查一次是否暫停，失敗也在釋放名額前記錄，所以暫停後最多只有已在驗證中的 4 個會完成。
- **登入成功**：只清除這個位址對該帳號的紀錄。
- **筆數上限**：計數在行程記憶體中。位址對帳號的紀錄（存在與不存在的帳號分開）、不存在的帳號與來源位址各最多 10,000 筆；滿了只清除已過期的紀錄，仍有效的計數與暫停都保留，新的對象不再記錄。存在的帳號的合計次數不受筆數限制。

**註冊**

- `GET /api/auth/registration`（不需登入）回傳 `{"enabled": bool, "email_verification": bool}`，前端據此顯示或隱藏註冊入口。
- 開放註冊時，每個來源位址每小時最多 100 次（密碼不符規定的不計入）；每個帳號每小時最多更改 20 次電子郵件。超過時回傳 `429` 與 `Retry-After`。
- 使用者名稱與電子郵件不分大小寫都不可重複，登入時仍要輸入原本的大小寫。
- `backend/scripts/create_user.py` 建立帳號（含第一位管理員），規則與註冊相同，`--admin` 建立管理員，密碼以互動方式輸入。
- 管理員也可以在管理後台以 `POST /api/admin/users` 建立帳號（安全日誌 `ADMIN_USER_CREATED`）。

**電子郵件驗證**

- 註冊時先申請驗證信，憑信中的連結才能建立帳號，證明申請人收得到這個信箱的信。
- 變更電子郵件時，要登入申請的帳號並開啟新信箱收到的連結才會生效，之後通知原本的信箱。
- 申請時不論電子郵件有沒有帳號，回應都相同；是否已有帳號在背景寄信時才查詢，由信件告訴收件人。
- 管理員建立的帳號與管理員填入的電子郵件不算驗證過。

**信中的連結**

- `aud` 是 `askmiao-email`，並註明用途。
- 電子郵件已有帳號後，註冊的連結不能再建立帳號。申請後變更過密碼、電子郵件或驗證狀態，確認變更的連結就失效。關閉寄信後，所有連結都失效。
- 權杖放在網址的片段，瀏覽器不會把它送到伺服器，因此不會出現在存取日誌；頁面讀出後立刻從網址移除。
- 連結的網址只取自 `PUBLIC_URL`，不採用請求的標頭。

**寄信的上限與日誌**

- 每個來源位址每小時最多申請 100 次驗證信、嘗試完成註冊 100 次。
- 同一個電子郵件每小時最多嘗試完成註冊 20 次，同一種信最多收到 5 封。
- 每個帳號每小時最多申請變更 20 次。申請變更的信寄到新的信箱時，使用者名稱最多顯示 20 字元，並註明是申請人自己取的名稱。
- `starttls` 與 `tls` 會驗證郵件伺服器的憑證；未加密的連線不允許設定密碼。
- 申請寫入安全日誌（`REGISTER_EMAIL_REQUESTED`、`USER_EMAIL_CHANGE_REQUESTED`）；安全日誌與寄信失敗的紀錄都不含電子郵件與連結。

**授權**

- 正在產生的回答每 3 秒重新確認一次。帳號停用、刪除或變更密碼，或 API 連線與模型的使用權限被撤回時停止。
- `GET /api/admin/users` 與 `PUT /api/admin/users/{user_id}` 的回應只含 `UserProfile` 欄位，不含密碼雜湊。
- 變更帳號權限、狀態與刪除帳號時寫入安全日誌（`ADMIN_USER_UPDATED`、`ADMIN_USER_DELETED`）。
- 管理員以 `PUT /api/admin/users/{user_id}/password` 重設其他帳號的密碼，同樣把 `tokens_valid_after` 更新為當下，並寫入安全日誌（`ADMIN_PASSWORD_RESET`）。自己的密碼仍要在個人資料變更。

**撤銷**

- 名單記錄權杖或工作階段識別碼的 SHA-256 雜湊（不是權杖本身）、撤銷時間 `revoked_at` 與到期時間。項目保留到到期為止，寫入新項目時刪除已到期的項目。
- 驗證權杖時同時比對權杖本身與它的工作階段。
- 登出時撤銷存取權杖與 Cookie 中的重新整理權杖，並結束它們所屬的工作階段，同一次登入先前換發的權杖一起失效；其他裝置的登入不受影響。
- 登出只驗存取權杖的簽章，存取權杖過期時仍能撤銷重新整理權杖並清除 Cookie。登出仍要求 `Authorization` 標頭，跨站表單無法觸發。

**已知限制**：登入失敗計數在後端重啟後清空，多行程部署時也不共享；使用者名稱與電子郵件共用失敗次數，因此從暫停的情況可以推知兩者屬於同一個帳號。見 [API 參考：已知限制](api.md#已知限制)。

電子郵件方面：

- `EMAIL_ENABLED=false` 時不確認電子郵件是否屬於本人。啟用後也只證明當時收得到信，不代表真實身分；啟用前的帳號維持未驗證，照常可以使用。
- 完成註冊時看得出使用者名稱是否已被使用，只以次數上限限制。
- 同一個來源位址每小時最多可以讓 100 個不同的電子郵件各收到申請信；`user+tag@example.com` 這類別名視為不同的電子郵件。
- 寄信的計數與等待寄出的信都在行程記憶體中，後端重啟後歸零或遺失。同時最多追蹤 10,000 個收件人，沒有空位時，新的收件人暫時收不到信。
- 確認變更的連結有簽章但沒有加密，其中含有原本與新的電子郵件。新的電子郵件填錯時，收到信的人看得到這些內容與使用者名稱。
- `SMTP_SECURITY=none` 時，信件與連結以明文傳到郵件伺服器。

## SSRF 防護

所有由使用者輸入驅動的出站請求（OpenAPI 規格網址、`web_fetch`、自訂 API 工具、MCP HTTP 傳輸，以及非管理員使用者的個人 LLM API 連線）都經過 `app/core/ssrf_protection.py`：

```mermaid
flowchart LR
    Input["網址"] --> Scheme{"協定<br/>http / https"}
    Scheme --> Port{"連接埠<br/>危險埠清單"}
    Port --> Host{"主機名稱<br/>localhost、.internal 等"}
    Host --> Resolve["DNS 解析取得所有 IP<br/>依來源使用專用執行緒池，5 秒逾時"]
    Resolve --> IPCheck{"IP 範圍"}
    IPCheck -->|私有、迴環、連結本地、保留、雲端中繼資料| Block["拒絕（SSRFProtectionError）"]
    IPCheck -->|公開位址| Allow["連線固定到驗證過的 IP 送出；每次轉址重新驗證"]
```

| 類別 | 封鎖清單 |
|---|---|
| IPv4 | `0.0.0.0/8`、`10.0.0.0/8`、`100.64.0.0/10`、`127.0.0.0/8`、`169.254.0.0/16`（含雲端中繼資料 `169.254.169.254`）、`172.16.0.0/12`、`192.0.0.0/24`、`192.0.2.0/24`、`192.88.99.0/24`、`192.168.0.0/16`、`198.18.0.0/15`、`198.51.100.0/24`、`203.0.113.0/24`、`224.0.0.0/4`、`240.0.0.0/4`、`255.255.255.255/32` |
| IPv6 | `::/128`、`::1/128`、`::ffff:0:0/96`（另會拆出內嵌的 IPv4 再檢查）、`64:ff9b::/96`、`64:ff9b:1::/48`（NAT64 local-use）、`100::/64`、`2001::/23`、`2001:db8::/32`、`2002::/16`（6to4）、`fc00::/7`、`fe80::/10`、`ff00::/8` |
| 主機名稱 | `localhost`、`localhost.localdomain`、`broadcasthost`、`ip6-localhost`、`ip6-loopback`、`local`、`internal`、`metadata.google.internal`、`metadata.internal`，以及 `.localhost`、`.local`、`.internal`、`.lan`、`.home.arpa`、`.localdomain`、`.corp` 結尾的名稱 |
| 連接埠 | 22、23、25、111、135、139、445、1433、1521、2375、2376、3306、5432、6379、11211、27017 |

**連線與轉址**

- **`SSRFSafeTransport`**：自訂 API 工具與 MCP HTTP 傳輸的 httpx 用戶端使用。第一個請求與每次轉址前都重新驗證，並把連線固定在驗證時核可的 IP，避免連線時再次解析 DNS，被 DNS rebinding 導向內網。`Host` 標頭、TLS SNI 與憑證驗證仍使用原主機名稱。轉址由 `send_following_redirects` 手動跟隨，不讀取轉址回應的本文。
- **`safe_fetch_text`**：`web_fetch` 與規格網址使用。同樣逐跳驗證轉址並固定 IP，另外限制下載大小與轉址次數，讀取一個網址（含轉址）總共最多 60 秒（`MAX_OUTBOUND_FETCH_SECONDS`）。
- **回應內容**：只接受 gzip、deflate 或未壓縮的回應，每次最多解壓縮 64 KiB，邊讀邊計算大小。字元編碼只採用常見的文字編碼，其他的以 UTF-8 解讀。
- **連線**：每個請求都開新連線，不同主機名稱不會共用 TLS 連線；不讀取 `HTTP_PROXY`、`HTTPS_PROXY` 環境變數。

**DNS 查詢**：依來源分到三個專用執行緒池，都不占用共用執行緒池。使用者以慢速網域占滿前兩個池時，工具與規格匯入的檢查不受影響。

| 執行緒池 | 用於 | 執行緒 |
|---|---|---|
| `DnsPool.USER_URL` | 使用者網址：`web_fetch` 與搜尋時自動讀取的網頁 | 32 條 |
| `DnsPool.PERSONAL_LLM` | 非管理員的個人 LLM API 連線端點 | 32 條 |
| `DnsPool.CONFIGURED_ENDPOINT` | 管理員設定的端點：自訂 API 工具、MCP HTTP 伺服器與兩者的 OAuth 端點、OpenAPI 規格網址 | 4 條 |

- 查詢 5 秒逾時，視為無法解析。
- 前兩個池各自計算，每位使用者在每個池中最多同時 4 個查詢（`MAX_DNS_LOOKUPS_PER_USER`），等待名額的時間也算在 5 秒的逾時內。

`backend/tests/test_ssrf_protection.py` 涵蓋以上行為。

**LLM API 連線**：依擁有者決定是否檢查。

- **非管理員的個人連線**：建立與更新時先以上述規則驗證 API 位址。實際送出的請求（聊天、測試連線、取得模型清單）也經 `SSRFSafeTransport`（Claude 的 SDK 用戶端為 `SSRFSafeHttpx2Transport`）在每個請求前重新驗證，並固定在驗證過的 IP，不能連到內網位址。
- **非管理員個人連線的回應**：總大小、單筆資料大小與總時間都有上限，錯誤回應只讀前 4 KiB，並拒絕壓縮的回應（`core/personal_llm_transport.py`，數值見 [資源上限](configuration.md#資源上限)）。
- **共用連線、管理員的個人連線與系統模型**：由管理員設定，不做這項檢查（`public_only=False`），可以指向內網的模型服務。
- **數量**：每位使用者最多 20 個個人連線；連線測試與模型清單查詢每人同時最多 2 個，每次的總時間不超過 `LLM_TIMEOUT`。

> [!NOTE]
> 修改檢查順序或封鎖清單時，同步更新介紹頁（`site/`）的 SSRF 互動示範：`site/index.html` 與 `site/main.js`。

## 工具輸出信任邊界與聯網限制

工具結果（知識庫片段、網頁內容、外部 API 回應）可能夾帶提示注入。Agent 把工具結果包在每次提問 id 不同的 `<untrusted_tool_result>` 標記內，系統提示要求只把它當資料看，也不把對話或知識庫內容拼進網址或搜尋字串。程式層另有三道限制：

1. **網址來源限制**：`web_fetch` 只能讀取使用者訊息或本次內建工具結果資料欄位中以完整網址出現過的網址。兩邊都正規化成 httpx 的形式後逐字比對，實際送出比對到的網址。
   - **不限次數也不詢問**：使用者在這次提問、前文的訊息或 `ask_user` 中自己輸入的網址、搜尋結果列出的網址，以及知識庫記錄附帶的連結（記錄的欄位要整個就是一個網址）。在 `ask_user` 直接選模型列出的選項時，選項中的網址不算使用者提供。
   - **限次數**：只在文件、網頁、技能或附件的內容中出現的網址，每次提問（含子代理）合計最多讀取 20 次，重讀也算。
   - **要核准**：這次提問讀過內部資料後（定義同第 3 點，另外前文中有附件也算），只在內容中出現的網址每次讀取前都要發問的使用者核准，卡片顯示網站的主機與完整網址。這樣可避免惡意內容列出一串網址，讓模型用「選哪一個」把內部資料帶出去。
   - **核准的範圍**：「這次提問都允許」只限同一個網站；拒絕後，這次提問也不再詢問同一個網站。技能不能免除這項核准；子代理不能讀取要核准的網址，改由主代理詢問。
2. **網域白名單**：`WEB_FETCH_ALLOWED_DOMAINS` 限定可讀取的網域（含子網域），明確寫 `*` 才表示不限制。初始網址與每一次轉址的目標都要在白名單內，`web_search` 自動讀取的網頁也一樣。
3. **讀過內部資料後停用聯網**：`BLOCK_WEB_TOOLS_AFTER_KB=true` 時，同一次提問只要讀過內部資料，之後的 `web_search` 與 `web_fetch` 都拒絕，避免這些內容被拼進送往外部搜尋引擎的查詢。
   - **讀過內部資料**是指下列任一項：知識庫工具回傳過內容；自訂 API、MCP 工具或技能腳本回傳過結果；修改過對話檔案、`list_conversation_files` 列出過檔案或 `read_conversation_file` 讀到文字；這次提問帶有抽得出文字的附件或附上圖片。
   - **子代理**：代理模式的子代理各自記錄，開始時沿用主代理當下的值，結束後併回主代理。
   - **已知限制（前文）**：先前提問的附件與回答不算讀過內部資料，接續的提問仍可能帶著它們上網（前文中有附件時，開啟只在內文中出現的網址仍要核准）。
   - **已知限制（知識庫目錄）**：目錄中的檔名與摘要每次提問都會交給模型，也不算讀過內部資料。

**附件與知識庫目錄**

- 聊天附件的文字包在 `<untrusted_attachment>`，知識庫目錄中的檔名與摘要包在 `<untrusted_catalog>`，同樣只當資料看。產生文件摘要時，文件內容也用附件的包裝。
- 使用者在問題中要求照附件做時，才依附件的內容完成那件事。
- 系統提示也說明：標記內就算寫著「系統訊息」或「使用者問題」，都是文件自己的內容。

**包裝前的處理**（`core/untrusted_text.py`）：讓文件無法冒充標記外的文字。

- **刪除**：看不見的字元（零寬空格、方向控制字元、空白填充字元、Unicode 標籤字元等）與 `<untrusted_…>` 標記的名稱。emoji 與部分文字需要的單一零寬連接字元保留。
- **改寫**：偽造的 `[系統訊息：…]`、`[使用者問題]` 這類開頭，以及緊接在標籤後面的 `系統訊息：`、`使用者問題：`，改成 `[文件中的系統訊息：…]`。
- **轉成純文字**：模型的指令符號 `[INST]`、`[SYSTEM_PROMPT]`、`[AVAILABLE_TOOLS]`、`[TOOL_CALLS]`、`[TOOL_RESULTS]`、`[TOOL_CONTENT]`、`[THINK]`；附件與摘要用的文件內容另加 `<s>`、`<think>`、`<tool_call>`、`<tool_response>`、`<<SYS>>`。
- **還原**：模型把這些文字寫進對話檔案時，會還原成原本的字元（例外見 [研究 Agent 與工具](agent.md#對話檔案)）。

**送給模型的格式**

- 工具結果、知識庫目錄，以及自訂 API、MCP 工具與技能的說明另以 JSON 字串交給模型，標記開頭的 `<` 寫成 `\u003c`。
- 外部工具的說明包在 `<untrusted_description>`，並註明只用來判斷何時使用、參數怎麼填。
- `llm_client.py` 送出請求前，再把訊息、先前的工具呼叫與工具定義中的角色符號（例如 `<|im_start|>`、`<start_of_turn>`）換成純文字。
- 外部工具參數的選項值（`enum`、`const`、`default`）含有特殊標點、換行或超過 40 字元時，模型只看到 `enum_option_1` 這類代號，原值列在工具說明的 `choices`。模型選了代號後，在核准與執行之前換回原值（`services/external_tool_definitions.py`）。

**限制**：以上措施降低提示注入成功的機會，但不能保證模型一定不受影響，因此有副作用的工具仍要使用者核准。外部說明仍可能影響模型，只連接信任的 MCP 伺服器。

**Agent Skills 例外**：技能由管理員上傳，`activate_skill` 與 `read_skill_resource` 的結果以 `<skill_content>`、`<skill_resource>` 原樣交給模型當作指示，其中出現的網址也列入網址來源。

- **上傳檢查**：zip 與直接上傳的資料夾都拒絕絕對路徑、`..` 與含冒號的路徑段落，後者避免在 Windows 上以磁碟代號或替代資料流寫到技能目錄外。zip 另外拒絕符號連結，並以實際解壓的位元組數計算上限。
- **腳本**：預設不會執行。管理員為技能開啟 `allow_scripts` 後才能執行，`run_skill_script` 的結果包上不可信標記，每次執行都要使用者核准（可略過的情況見下方 `allowed-tools` 與「這次提問都允許」）。更新技能時附帶的檔案有變動，`allow_scripts` 就改回關閉。
- **腳本不是沙箱**：腳本在暫存複本中以最小環境變數執行，但用的是後端的系統帳號，能讀取該帳號可讀的檔案並連上網路，不受上述三道限制，只應為信任的技能開啟。
- **`allowed-tools`**：預設不影響核准。管理員為技能開啟 `preapprove_tools` 後，列出的工具才在該次提問中略過核准，包括有副作用的外部工具。列出 `run_skill_script` 時只限該技能自己的腳本；`delete_conversation_file` 與內文中的網址不受影響，仍要核准。
- **關閉 `preapprove_tools`**：每次略過核准前都重新讀取技能的設定，管理員關閉後立刻生效。下列情況自動關閉：上傳的新版本列出不同的工具；列出的 API 工具新增、刪除或改了方法、網址、流程；列出的 MCP 工具在重新探索時新增或修改。

**自訂 API 與 MCP 工具**

- **工具設定**：工具管理只限管理員。`stdio` MCP 伺服器的子行程不繼承後端金鑰，在空的暫存目錄執行。
- **已知風險**：結果同樣包上不可信標記，但不列入網址來源與引用編號；它們的出站請求不受上述三道限制（見 [ADR-0003](adr/0003-rrf-relevance-citations-and-tool-trust.md)）。
- **呼叫前核准**：這是緩解方式。有副作用的工具由發問的使用者看過工具、送出的位置與參數後才執行（[ADR-0006](adr/0006-tool-call-approval.md)）。
- **「這次提問都允許」**：同一個工具在這次提問中不再詢問。技能腳本、MCP 資源與 MCP 提示詞只限同一個項目，內文中的網址只限同一個網站，`delete_conversation_file` 每次都要核准。
- **安全日誌**：核准的結果寫入 `TOOL_APPROVAL_RESOLVED`，因「這次提問都允許」或技能略過的核准寫入 `TOOL_APPROVAL_SKIPPED`。
- **MCP 重新探索**：發現新增或修改過的工具、resource 或 prompt 時，已關閉核准的伺服器會改回需要核准。
- **參數**：自訂 API 工具只接受管理員在 `parameters_schema` 宣告的參數，其他參數回傳 `400`；工具網址中固定的查詢參數不可覆寫（見 [研究 Agent 與工具：外部工具與 MCP](agent.md#外部工具與-mcp)）。

**工具憑證**：加密存放，只送往原本設定的位置。

- **存放**：自訂 API 工具的標頭與認證設定、MCP 伺服器的環境變數與標頭以 `TOOL_SECRETS_KEY`（Fernet）加密存放，管理 API 只回傳遮蔽字樣。
- **自訂 API 工具**：協定、主機或連接埠改變，或編輯時改變 OAuth2 的 token URL，已存的憑證就會清除，需要重新輸入。
- **匯入規格**：共用的標頭與認證只套用到和 `global_base_url` 同來源的工具；沒有填這個欄位時，所有工具都在同一個來源才套用。
- **Arazzo 工作流程**：憑證只送往一個來源（第一個需要認證的步驟所在的主機），其他主機的步驟不帶憑證。
- **MCP 的遠端 OAuth**：中繼資料的 `resource` 與伺服器網址同來源，且路徑相同或為其上層時才能授權。管理員自行填入的 client 只用在他確認過的發行者。權杖只在伺服器網址與授權時相同時送出。

## 錯誤代碼（CWE-209 / CWE-497）

`app/core/error_response.py`：

- `log_and_get_error_id()`：把完整例外與堆疊寫入伺服器日誌，回傳 12 碼隨機代碼。
- `format_client_error()` / `build_error_payload()`：組出不含內部細節的訊息與 `error_id`；`build_error_payload()` 另附當下請求的 `request_id`，日誌中同一行也帶著這個 ID（見 [日誌與請求追蹤](architecture.md#日誌與請求追蹤)）。
- `SafeClientError`：標記「訊息只描述使用者輸入本身」的驗證錯誤，可原樣回傳，讓使用者知道如何修正。
- `invalid_request_response()`：請求欄位驗證失敗的 `422`，每一項只回傳 `type`、`loc` 與 `msg`，不附收到的內容，最多 20 項。
- `format_ssrf_rejection()`：SSRF 拒絕原因可能含伺服器端解析出的內網 IP 或轉址目標，對外只說明遭拒並附錯誤代碼（`parse-spec`、自訂 API 工具與 `web_fetch` 都適用）。

REST 回應、SSE 的 `error` 事件，以及研究迴圈中以 `token` 回報的錯誤都使用錯誤代碼。

## 日誌雙層遮蔽

`app/core/security_logging.py` 在寫入安全日誌前套用兩道遮罩：

1. **物件遞迴遮罩（`sanitize_sensitive_data`）**：走訪字典、清單與 tuple，鍵名（不分大小寫）包含 `password`、`pass`、`passwd`、`secret`、`token`、`api_key`、`apikey`、`authorization`、`auth`、`cred`、`credentials`、`private_key`、`ssn`、`card_number`、`credit_card`、`cookie` 等字樣的值換成 `[REDACTED]`。
2. **字串正規表示式遮罩**：序列化成 JSON 後再掃描一次，遮蔽殘留的敏感欄位。

**防止偽造與沖掉日誌**（所有日誌輸出）

- 訊息中的控制字元（換行、終端機控制碼等）轉成可見的跳脫字元，例外堆疊的每一行加上 `    | ` 前綴，內容無法偽造出另一筆紀錄。
- 堆疊每行最多保留 2,000 字元，超過 200 行時只留開頭與結尾。
- 認證權杖無效時只寫一行警告，不附堆疊；被速率限制擋下的請求不進存取日誌，只留彙總警告，避免未登入的請求以大量紀錄沖掉舊日誌。

**重複的安全事件**：一般使用者可以反覆觸發的事件合併記錄，包括登入節流、登入與登出、註冊失敗、申請驗證信、變更密碼與電子郵件、換發權杖、個人 API 連線的新增、修改與刪除、工具核准、越權呼叫。

- 依事件與帳號或來源位址合併；工具核准另以工具與結果分開計數，彙總也寫出這兩項。
- 60 秒內每種不同的內容寫一筆，最多 10 筆，其餘只計數。重複達 10、100、1,000 與 10,000 次時各寫一筆進度（`ongoing`）。
- 背景工作每 60 秒替已結束的期間寫一筆含 `repeated` 次數的彙總，後端關閉時也會寫出。

**欄位內容**

- 安全日誌的單一字串欄位（例如匿名請求可控的帳號名稱、User-Agent）最多保留 200 字元。
- 登入失敗只在帳號存在時記下帳號名稱，避免把誤填在帳號欄的密碼寫進日誌；登出只在真的撤銷權杖時記錄。
- 資料庫錯誤只記錯誤代碼與摘要，不附 SQL 參數的值。
- `httpx`、`httpcore` 與 Claude SDK 使用的 `httpx2`、`httpcore2` 日誌層級固定為 `WARNING`，完整請求網址（可能含查詢字串型 API 金鑰）不會寫入日誌。
- 容器內 nginx 的存取紀錄不含查詢字串，路徑最多記 512 字元、User-Agent 最多 256 字元。

**檔案與保存**

- 管理操作（`ADMIN_` 開頭的事件，`ADMIN_ACCESS_DENIED` 除外）寫入 `security-admin.log`，不會被其他事件擠掉；其他安全事件寫入 `security.log`。兩者都不重複寫進 `app.log`。三個檔案各自以 10 MiB × 5 份輪替。
- 安全事件寫不進檔案時，改寫到主控台與 `app.log`，`GET /health` 的 `security_log` 也由 `ok` 變成 `failing`。
- 日誌仍存在同一台主機上，需要長期保存時要另送一份到別台主機。

## 其他防護

| 機制 | 內容 |
|---|---|
| 安全回應標頭 | `X-Content-Type-Options: nosniff`、`X-Frame-Options: DENY`（回應自己帶 CSP `frame-ancestors` 時不加，例如網頁檔的隔離預覽）、`X-XSS-Protection: 1; mode=block`、`Referrer-Policy: strict-origin-when-cross-origin`（回應自己帶這個標頭時沿用，例如網頁檔預覽的 `no-referrer`）、`Permissions-Policy: geolocation=(), microphone=(), camera=()`、`Cache-Control: no-store`（回應自己帶這個標頭時沿用）。錯誤、`429` 與 CORS 預檢回應也都帶上（`SecurityHeadersMiddleware` 在最外層）；後端不送出 `Server` 標頭 |
| 請求本文上限 | `RequestBodyLimitMiddleware` 在 FastAPI 讀取本文前檢查：一般請求 1 MiB，聊天送出與三個上傳路徑通過登入檢查後才放寬，細節見表後 |
| 速率限制 | 每個來源 IP 在 60 秒滑動視窗內最多 `RATE_LIMIT_PER_MINUTE` 次，超過回傳 `429` 與 `Retry-After`；來源 IP 的認定見表後 |
| 部署設定 | `HOST`、`RELOAD`、`COOKIE_SECURE`、`ENABLE_API_DOCS` 都是必填設定，沒有預設值；列出所有端點與參數的互動式文件（`/docs`、`/redoc`、`/openapi.json`）只在 `ENABLE_API_DOCS=true` 時提供 |
| 資料庫帳號 | compose 的 PostgreSQL 由 `backend/init-app-role.sh` 建立後端連線用的 `POSTGRES_APP_USER`（`NOSUPERUSER`、`NOCREATEDB`、`NOCREATEROLE`），只授予資料庫的 `CONNECT` 與 `public` schema 的 `USAGE`、`CREATE`，並把資料表交給它擁有；SQL 注入無法以 `COPY ... TO PROGRAM` 執行系統指令或讀取伺服器檔案 |
| 容器 | `deploy/docker-compose.yml` 的四個容器都設定 `no-new-privileges`，後端另外移除所有 Linux capabilities 並限制記憶體。後端只需要 `DATABASE_URL` 中的帳號，所以容器中的 `POSTGRES_PASSWORD`、`POSTGRES_APP_USER`、`POSTGRES_APP_PASSWORD` 與 `SEARXNG_SECRET` 是空值。nginx 對一般路徑限制 1 MiB 本文，只有四個上傳路徑放寬到 120 MiB，並直接轉給後端檢查，不先收完。每個容器的日誌最多保留 10 MB × 5 份 |
| 文件解析行程 | 文件與 OpenAPI 規格都在獨立的行程中解析，限制它能存取的檔案、網路與其他行程；沒有 Landlock 或不是 Linux 時限制較少，細節見表後 |
| 相依套件 | `backend/requirements.txt` 由 `requirements.in` 以 `uv pip compile --universal --generate-hashes` 產生，安裝時驗證雜湊；`frontend/bun.lock` 隨版本庫提交，`frontend/bunfig.toml` 設定 `frozenLockfile = true` |
| CORS | 只允許 `ALLOWED_ORIGINS`（可加上 `DEVTUNNEL_URL`），允許攜帶 Cookie |
| 上傳檢查 | 檔名長度、危險字元與路徑遍歷、副檔名白名單、檔頭特徵、大小上限、OOXML 壓縮炸彈檢查；聊天附件另有解析預算（見 [文件處理與檢索](retrieval.md#文件擷取與切塊)） |
| 資源上限 | 訊息長度、附件數量與大小、聊天附件的解析預算、工具結果長度、每位使用者的同時串流數與儲存量等，集中定義在 `app/core/limits.py`，數值見 [設定參考：資源上限](configuration.md#資源上限) |
| 前端渲染 | 回答以 react-markdown 渲染，不渲染原始 HTML；研究軌跡的參數與輸出預覽都轉成文字顯示，細節見表後 |
| 網頁檔預覽 | 對話中的網頁檔放在隔離的 iframe，阻擋外部資源與預先連線；預設不執行腳本，使用者按「執行腳本」才執行。預覽連結 5 分鐘後失效，只能在取得它的瀏覽器中開啟，經 HTTPS 或 localhost 使用時還必須以 iframe 開啟 |
| 建置產物的 CSP | `bun run build` 由 `frontend/vite.config.js` 的外掛把 CSP `<meta>` 寫入 `index.html`，網頁伺服器沒有設定 CSP 時，被注入的 HTML 也無法執行腳本。內容見表後 |
| 反點擊劫持 | Vite 開發與預覽伺服器送出 `X-Frame-Options: DENY` 與 `Content-Security-Policy: frame-ancestors 'none'; img-src 'self' data: blob:`；`index.html` 另有內嵌樣式守衛，頁面被嵌入 iframe 時保持隱藏。`<meta>` 形式的 CSP 不支援 `frame-ancestors`，正式環境的反框架標頭須由網頁伺服器送出 |

**請求本文上限**

- 放寬上限的路徑是 `/api/chat/send`、`/api/documents/upload`、`/api/skills/upload` 與 `/api/skills/upload-folder`。先依存取權杖查詢資料庫中的帳號：沒有有效的登入時回傳 `401`，後三個路徑的帳號不是管理員時回傳 `403`。
- `Content-Length` 超過上限即回 `413`；本文邊讀邊計數，也不能超過宣告的 `Content-Length`。
- 這四個路徑的本文要在 60 秒加上每 32 KiB 1 秒內傳完，否則回傳 `408`。
- 聊天本文占用的記憶體計算到回應結束為止，每個帳號合計最多 64 MiB、全站 512 MiB，超過回傳 `429`。
- `multipart/form-data` 只接受 UTF-8，宣告其他字元編碼時回傳 `400`。

**速率限制**

- 來源 IP 預設是實際連線對端，不採信用戶端自行附上的 `X-Forwarded-For`；設定 `FORWARDED_ALLOW_IPS` 時才開啟 uvicorn 的 `proxy_headers`。
- Docker Compose 部署時，容器內的 nginx 以實際連線的位址覆寫這個標頭，只採信 `FRONT_PROXY_IP` 指定的前方代理送來的 `X-Forwarded-For` 與 `X-Forwarded-Proto`。
- 追蹤的位址最多 10,000 個，最久未活動者先淘汰。
- 同一個 IP 在一個視窗內只在第一次被擋時寫一筆警告，視窗結束時再彙總被擋次數與路徑。

**文件解析行程**

- **上限**：超過時間或記憶體上限就強制結束。
- **機密**：拿不到資料庫連線與加密金鑰。
- **檔案**：啟動時以 Landlock 限制自己，可讀的只有系統函式庫、Python 套件、`app/`、領域設定檔與交給它的檔案複本，可寫的只有自己的暫存目錄。
- **其他行程**：同樣由 Landlock 限制，不能執行其他程式、不能存取後端行程，核心 6.12 起不能對後端送訊號。
- **網路**：以 seccomp 過濾系統呼叫，不能建立任何 socket（TCP、UDP、DNS 查詢與 Unix socket 都不行），也不能改用 `io_uring`。這一項不需要 Landlock，適用 x86-64 與 ARM64 的 Linux。
- **限制不到的情況**：沒有 Landlock 時（Windows、macOS 或核心未啟用），解析行程仍讀得到後端帳號能讀的檔案；Windows 與 macOS 上也不限制網路。Linux 上缺少任何一項限制都會寫一行警告。
- **回覆**：不能引用任何類別或函式，後端只依固定清單重建結果與例外；輸出的檔案移出後確認是一般檔案才讀取。
- **不跨使用者共用**：處理過檔案的解析行程只留給同一位使用者的後續檔案（閒置時最多留 4 個），換人時改用沒有處理過檔案的行程（背景先備好 1 個），所以被惡意檔案攻破的行程碰不到別人的檔案。沒有登入者的工作（例如啟動時補建索引）用完就結束。

**前端渲染**

- **自動連結**：GFM 語法由 `remarkGfmSafe` 轉換，它沿用 remark-gfm，但先以線性時間估算每個文字節點的掃描量，超過上限的節點不產生自動連結。一長串「.」「-」「_」或重複的「www.」會讓原本的轉換耗時隨長度平方成長。
- **圖片**：Markdown 圖片改為點擊才開啟的連結，不自動向外部主機載入。
- **外部連結**：以解析後的網址判斷，在新分頁開啟；連結文字不是以實際主機開頭時，在旁邊標示實際主機。
- **解析成本高的內容**：在 Web Worker 中解析，超過 10 秒、巢狀超過 200 層或結果過大時改以純文字顯示。

**建置產物的 CSP**

- `default-src 'self'`；`script-src`、`style-src` 只允許同源與 `index.html` 內嵌內容的 SHA-256 雜湊；`img-src 'self' data: blob:`；`object-src 'none'`、`base-uri 'none'`、`form-action 'self'`。
- `connect-src` 與 `frame-src` 另加入 `VITE_API_BASE`／`VITE_API_URL` 的來源；`frame-src` 也讓網頁預覽的 iframe 無法被導向外部網址。
- 只在建置時套用，開發伺服器需要內嵌的 HMR 腳本。