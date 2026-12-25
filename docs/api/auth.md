# 身分認證 `/api/auth`

[繁體中文](auth.md) | [English](auth_en.md)

> 通用約定、權限層級與錯誤格式見 [API 參考](../api.md)。

## 目錄

- [權杖模型](#權杖模型)
- [POST /api/auth/register](#post-apiauthregister)
- [POST /api/auth/register/email](#post-apiauthregisteremail)
- [POST /api/auth/register/complete](#post-apiauthregistercomplete)
- [POST /api/auth/login](#post-apiauthlogin)
- [POST /api/auth/refresh](#post-apiauthrefresh)
- [GET /api/auth/me](#get-apiauthme)
- [PUT /api/auth/me](#put-apiauthme)
- [POST /api/auth/me/email/confirm](#post-apiauthmeemailconfirm)
- [POST /api/auth/change-password](#post-apiauthchange-password)
- [POST /api/auth/logout](#post-apiauthlogout)
- [POST /api/auth/validate-token](#post-apiauthvalidate-token)
- [GET /api/auth/registration](#get-apiauthregistration)

## 權杖模型

| 權杖 | 存放位置 | 有效期 | 用途 |
|---|---|---|---|
| 存取權杖（access token） | 回應 JSON 的 `tokens.access_token`，由前端放在 `Authorization` 標頭 | `ACCESS_TOKEN_EXPIRE_MINUTES`（預設 30 分鐘） | 呼叫所有需要登入的端點。內含 `sub`、`sid`、`epoch`、`username`、`email`、`role`、`is_admin`；後端只用 `sub`、`sid`、`epoch` 與 `iat` 確認資料庫帳號與工作階段，身分與權限以資料庫為準 |
| 重新整理權杖（refresh token） | HttpOnly Cookie `refresh_token`，路徑 `/api/auth` | `REFRESH_TOKEN_EXPIRE_DAYS`（預設 7 天） | 只用於 `POST /api/auth/refresh`，只能使用一次，每次換發都會重設 Cookie。內含 `sub`、`sid`、`epoch` |

- 權杖以 RSA-2048 私鑰簽署 RS256，後端無法載入 RSA 金鑰時拒絕啟動。
- 回應 JSON 的 `tokens.refresh_token` 固定是空字串，重新整理權杖只存在 Cookie 中。
- `expires_in` 目前固定為 `1800`，實際到期時間以權杖內的 `exp`（整數秒）為準。
- `iat` 是保留微秒小數的秒數（RFC 7519 的 NumericDate 允許小數，例如 `1791561600.640123`），自行解析權杖的用戶端不要假設它是整數。

**工作階段**：`sid` 是一次登入（或註冊）的識別碼，之後換發的權杖都沿用同一個值。登出，或再次使用已換發的重新整理權杖時（見 [`POST /api/auth/refresh`](#post-apiauthrefresh)），以 `sid` 結束整個工作階段，它簽發的權杖全部失效。其他裝置的登入有各自的 `sid`，不受影響。

**變更密碼會撤銷所有權杖**：

- `users.tokens_valid_after` 在建立帳號時等於建立時間，變更密碼（[`POST /api/auth/change-password`](#post-apiauthchange-password)）、管理員重設密碼或停用帳號時更新為當下，之後重新啟用也不會讓舊權杖恢復。
- 簽發時間（`iat`）早於它的存取與重新整理權杖都回傳 `401`，包括發出變更密碼請求的存取權杖與其他裝置上的工作階段。比對到微秒：與變更密碼同一秒內、但較早簽發的權杖也會失效，變更後才簽發的權杖（例如立刻重新登入）照常有效。
- `epoch` 是簽發當時的 `tokens_valid_after`，必須等於帳號目前的值，否則回傳 `401`。
- 變更成功的回應同時清除重新整理權杖 Cookie，用戶端必須以新密碼重新登入。前端會清除登入狀態並導回登入頁，同一個瀏覽器的其他分頁也一樣。

## POST /api/auth/register

註冊新帳號，成功後直接登入：回傳存取權杖，並把重新整理權杖寫入 Cookie。新帳號都是一般使用者。

- 只有必填設定 `ALLOW_REGISTRATION` 為 `true` 時才開放註冊；設為 `false`（範本值）時回傳 `403` 並寫入安全日誌（`REGISTER_REJECTED`）。用戶端可先以 [`GET /api/auth/registration`](#get-apiauthregistration) 查詢。
- 不開放註冊時，帳號（含第一位管理員）由管理員以 `scripts/create_user.py` 建立，見 [設定參考：註冊與建立帳號](../configuration.md#註冊與建立帳號)。
- 這個端點只在 `EMAIL_ENABLED=false` 時使用。[啟用寄信](../configuration.md#寄信) 時回傳 `400`，要改用 [`POST /api/auth/register/email`](#post-apiauthregisteremail) 與 [`POST /api/auth/register/complete`](#post-apiauthregistercomplete)。

**請求主體**

| 欄位 | 型態 | 必填 | 規則 |
|---|---|---|---|
| `username` | string | 是 | 3–50 字元，只能包含中文、英文字母、數字、底線與連字號（其他語系文字與全形字母不接受）；不可與其他帳號重複，只差大小寫也視為重複 |
| `email` | string | 是 | 合法的電子郵件格式，不可包含 `=?`；不可與其他帳號重複，只差大小寫也視為重複 |
| `password` | string | 是 | 8–256 字元（前後的空白不計入下限），不能是常見密碼（不分大小寫比對） |

**回應**：`201 Created`

```json
{
  "user": {
    "id": 1,
    "username": "miao_user",
    "email": "user@example.com",
    "role": "user",
    "is_active": true,
    "is_admin": false,
    "created_at": "2026-09-25T02:30:00",
    "last_login": null,
    "email_verified": null
  },
  "tokens": {
    "access_token": "eyJhbGciOiJSUzI1NiIs...",
    "refresh_token": "",
    "token_type": "bearer",
    "expires_in": 1800
  },
  "message": "註冊成功"
}
```

| 狀態碼 | 情況 |
|---|---|
| `400` | `使用者名稱已被使用`、`電子郵件已被使用`，或 `使用者名稱或電子郵件已被使用`（同時有另一個請求用了相同的名稱或電子郵件） |
| `400` | 密碼不符規則：`密碼長度至少需要 8 個字元，前後的空白不算`、`這個密碼太常見，容易被猜中，請換一個` |
| `400` | `請先驗證電子郵件，再建立帳號`：`EMAIL_ENABLED=true` 時都回傳這個訊息 |
| `403` | `目前不開放註冊，請聯絡管理員建立帳號`（`ALLOW_REGISTRATION=false`） |
| `422` | 欄位格式錯誤（長度、字元、電子郵件格式） |
| `429` | `嘗試次數過多，請稍後再試`：同一來源 IP 在 1 小時內註冊達 100 次後暫停 1 小時，回應附 `Retry-After`。名稱或電子郵件重複而失敗的也計入，欄位格式錯誤與密碼不符規則的不計入 |

## POST /api/auth/register/email

寄出註冊用的驗證信，不需要登入。只在 `ALLOW_REGISTRATION=true` 且 `EMAIL_ENABLED=true` 時可用。

**請求主體**：`{"email": "user@example.com"}`，格式規則同註冊。

**回應**：`202 Accepted` `{"message": "驗證信已寄出，請開啟信中的連結完成註冊", "success": true}`

信件在背景寄出，回應不代表信已送達。不論這個電子郵件有沒有帳號，回應都相同，信的內容不同：

- 還沒有帳號：註冊的連結（`<PUBLIC_URL>/register#token=<權杖>`），60 分鐘內有效。
- 已有帳號：說明帳號的名稱，請對方直接登入。

同一個電子郵件 1 小時內最多寄 5 封，超過時回應不變，但不會寄出。

| 狀態碼 | 情況 |
|---|---|
| `400` | `目前沒有啟用寄信，請直接註冊`（`EMAIL_ENABLED=false`） |
| `403` | `目前不開放註冊，請聯絡管理員建立帳號`（`ALLOW_REGISTRATION=false`） |
| `422` | 電子郵件格式錯誤 |
| `429` | `嘗試次數過多，請稍後再試`：同一來源 IP 在 1 小時內申請達 100 次後暫停 1 小時，回應附 `Retry-After` |

## POST /api/auth/register/complete

以信中連結的權杖建立帳號，成功後直接登入，不需要先登入。帳號的電子郵件取自權杖，建立後就是已驗證。

| 欄位 | 型態 | 必填 | 規則 |
|---|---|---|---|
| `token` | string | 是 | 連結中 `#token=` 後面的內容，最多 4,096 字元 |
| `username` | string | 是 | 規則同 [註冊](#post-apiauthregister) |
| `password` | string | 是 | 規則同 [註冊](#post-apiauthregister) |

**回應**：`201 Created`，結構同註冊，`email_verified` 為 `true`。使用者名稱重複或密碼不符規則時，可以用同一個連結再試一次。

| 狀態碼 | 情況 |
|---|---|
| `400` | `連結無效或已過期，請重新申請`（包括 `EMAIL_ENABLED=false` 時） |
| `400` | `使用者名稱已被使用`、`電子郵件已被使用`（例如這個連結已經用來建立帳號）或 `使用者名稱或電子郵件已被使用` |
| `400` | 密碼不符規則，訊息同註冊 |
| `403` | `目前不開放註冊，請聯絡管理員建立帳號`（`ALLOW_REGISTRATION=false`） |
| `422` | 欄位格式錯誤，或權杖超過長度上限 |
| `429` | `嘗試次數過多，請稍後再試`：1 小時內，同一來源 IP 嘗試達 100 次或同一個電子郵件達 20 次後暫停 1 小時，回應附 `Retry-After`。連結無效、欄位格式錯誤與密碼不符規則的不計入 |

## POST /api/auth/login

以使用者名稱**或**電子郵件登入，大小寫須與帳號資料相同。

**請求主體**：`{"username": "miao_user", "password": "kumquat lantern river"}`（`username` 最多 254 字元，`password` 最多 256 字元）

**回應**：`200 OK`，結構同註冊（`message` 為 `登入成功`），並更新 `last_login`。以舊版 bcrypt 雜湊儲存的密碼會在登入成功時自動改存為 Argon2。

**登入失敗節流**：失敗次數有三種計數，都以 `LOGIN_FAILURE_WINDOW_SECONDS` 秒為時間視窗，任一種達到門檻就暫停 `LOGIN_LOCKOUT_SECONDS` 秒：

| 計數 | 門檻 | 暫停的範圍 |
|---|---|---|
| 同一來源 IP 對同一帳號 | `LOGIN_MAX_FAILURES_PER_ACCOUNT` 次 | 這個 IP 登入這個帳號，其他 IP 照常 |
| 同一帳號在所有來源 IP 的合計 | `LOGIN_MAX_FAILURES_PER_ACCOUNT` 的 5 倍 | 所有 IP 登入這個帳號 |
| 同一來源 IP 對所有帳號的合計 | `LOGIN_MAX_FAILURES_PER_ADDRESS` 次 | 這個 IP 登入任何帳號 |

- **帳號**：使用者名稱與電子郵件對應到同一個帳號時共用計數。不存在的帳號同樣計數，依 `username` 欄位的內容逐字區分。
- **來源 IP**：判定方式與速率限制相同（見 [通用約定](../api.md#通用約定)）。經由代理連線而所有使用者共用同一個來源 IP 時，依位址的門檻要設得比依帳號的寬。
- **其他計入的失敗**：[變更密碼](#post-apiauthchange-password) 或 [電子郵件](#put-apiauthme) 時輸入錯誤的目前密碼。
- **暫停期間**：達到門檻的那次請求仍回傳 `401`，之後的登入請求都回傳 `429`，`Retry-After` 為剩餘秒數（無條件進位）。即使密碼正確也不驗證，回應不透露密碼是否正確。到期後自動解除並重新計數。
- **影響範圍**：暫停只影響登入、變更密碼與變更電子郵件，已簽發的權杖照常有效。
- **登入成功**：只清除這個 IP 對這個帳號的計數，帳號與 IP 的合計要等時間視窗過去。
- **設定**：四個設定都是必填（最小值 1）。`backend/.env.example` 的範本值是每個帳號 `5` 次、每個位址 `20` 次，時間視窗與暫停都是 `900` 秒，詳見 [設定參考：登入失敗節流](../configuration.md#登入失敗節流)。

| 狀態碼 | 情況 |
|---|---|
| `401` | `使用者名稱或密碼錯誤`（帳號不存在、密碼錯誤或帳號停用時都回傳相同訊息） |
| `422` | 欄位超過長度上限 |
| `429` | `登入失敗次數過多，請稍後再試`：該帳號或來源 IP 的登入暫停中，回應附 `Retry-After` 標頭 |

> [!NOTE]
> 失敗計數與暫停狀態存在後端行程的記憶體中，後端重啟後清空，多行程部署時各自計算。來源 IP 與帳號的組合、不存在的帳號、來源 IP 各最多追蹤 10,000 筆，存在的帳號的合計不受此限；額滿時只移除已過期的紀錄，仍有效的計數與暫停保留，新的識別或位址不再記錄。

## POST /api/auth/refresh

從 Cookie 讀取重新整理權杖，換發新的存取權杖並重設 Cookie，不需要 `Authorization` 標頭。權杖同樣依 `sub` 對應資料庫帳號：帳號須存在且啟用，簽發時間不早於 `tokens_valid_after`。

用過的重新整理權杖立即寫入撤銷名單，重複使用回傳 `401`（同一個權杖同時送出兩次也只有一次成功），並以 `REFRESH_TOKEN_REUSED` 寫入安全日誌，其中 `session_ended` 記錄工作階段是否因此結束：

- 換發後 30 秒內：可能只是兩個分頁同時換發，工作階段維持有效。
- 超過 30 秒：視為權杖可能外洩，整個工作階段隨即結束。該裝置要重新登入，其他裝置不受影響。

前端只在收到 `401` 時登出；`429`、`5xx` 與網路錯誤都保留登入狀態，之後再試。同時換發而收到 `401` 的分頁會先等待另一個分頁取得的新權杖。

**回應**：`200 OK`

```json
{
  "access_token": "eyJhbGciOiJSUzI1NiIs...",
  "refresh_token": "",
  "token_type": "bearer",
  "expires_in": 1800
}
```

| 狀態碼 | 情況 |
|---|---|
| `401` | `找不到重新整理權杖`、`重新整理權杖類型無效`、`權杖已被撤銷`（含已用過的權杖），或 `認證權杖無效：驗證失敗`（簽章無效、已過期、帳號不存在或已停用，或簽發後變更過密碼） |
| `503` | `伺服器暫時無法更新登入狀態，請稍後再試`：伺服器端的問題（例如資料庫暫時無法使用），Cookie 不變，可以重試 |

## GET /api/auth/me

取得目前登入者的個人資料（`UserProfile`：`id`、`username`、`email`、`role`、`is_active`、`is_admin`、`created_at`、`last_login`、`email_verified`）。`email_verified` 表示電子郵件是否驗證過，`EMAIL_ENABLED=false` 時是 `null`。

## PUT /api/auth/me

變更電子郵件，或替目前的電子郵件寄驗證信；變更密碼改用 [`POST /api/auth/change-password`](#post-apiauthchange-password)。

| 欄位 | 型態 | 必填 | 說明 |
|---|---|---|---|
| `email` | string | 否 | 新的電子郵件，格式規則同註冊，不可與他人重複（不分大小寫）；要驗證目前的電子郵件時填目前的 |
| `current_password` | string | 變更或驗證時必填 | 目前的密碼，最多 256 字元 |

**回應**：`200 OK`，回傳 `UserProfile` 加上 `verification_sent`（是否寄出驗證信）。變更電子郵件不影響權杖。

- `EMAIL_ENABLED=false`：立即變更，`verification_sent` 為 `false`。
- `EMAIL_ENABLED=true`：電子郵件先維持不變，驗證信寄到 `email`，`verification_sent` 為 `true`。在 60 分鐘內以 [`POST /api/auth/me/email/confirm`](#post-apiauthmeemailconfirm) 確認後才生效。`email` 已屬於另一個帳號時回應相同，該信箱收到的信會說明沒有變更。信件的寄送上限和 [註冊的驗證信](#post-apiauthregisteremail) 相同，分開計算。
- 沒有提供 `email`，或 `email` 和目前的相同而且不需要驗證（已驗證，或沒有啟用寄信）：不做任何事，不需要密碼，`verification_sent` 為 `false`。

| 狀態碼 | 情況 |
|---|---|
| `400` | `請輸入目前的密碼`、`目前的密碼錯誤` |
| `400` | 只在 `EMAIL_ENABLED=false` 時：`該電子郵件已被使用`，或 `帳號資料已在其他地方變更，請重新整理後再試`（處理期間電子郵件或密碼已被另一個請求變更） |
| `401` | `密碼已在其他地方變更，請重新登入`：驗證密碼期間密碼已被另一個請求變更或由管理員重設 |
| `404` | `使用者不存在`：處理期間帳號已被刪除 |
| `422` | 電子郵件格式錯誤，或密碼超過長度上限 |
| `429` | `密碼錯誤次數過多，請稍後再試`：目前密碼的錯誤次數與 [登入失敗節流](#post-apiauthlogin) 共用計數與門檻，回應附 `Retry-After` |
| `429` | `嘗試次數過多，請稍後再試`：同一帳號在 1 小時內送出達 20 次後暫停 1 小時（密碼正確才計入，之後失敗的也算），回應附 `Retry-After` |

## POST /api/auth/me/email/confirm

以信中連結的權杖確認電子郵件，必須登入申請時的帳號。

**請求主體**：`{"token": "<連結中 #token= 後面的內容>"}`，最多 4,096 字元。

**回應**：`200 OK`，回傳更新後的 `UserProfile`，`email_verified` 為 `true`。電子郵件有變更時，會寄通知到原本的信箱。不影響權杖。

| 狀態碼 | 情況 |
|---|---|
| `400` | `連結無效或已過期，請重新申請`：超過 60 分鐘、已經用過、申請後變更過密碼或電子郵件，或 `EMAIL_ENABLED=false` |
| `400` | `該電子郵件已被使用`，或 `帳號資料已在其他地方變更，請重新整理後再試` |
| `403` | `這個連結屬於另一個帳號，請用申請的帳號登入後再開啟` |
| `422` | 權杖超過長度上限 |

## POST /api/auth/change-password

| 欄位 | 型態 | 必填 | 說明 |
|---|---|---|---|
| `current_password` | string | 是 | 目前的密碼 |
| `new_password` | string | 是 | 新密碼，規則同註冊 |
| `confirm_password` | string | 是 | 須與 `new_password` 相同，否則回傳 `422` |

**回應**：`200 OK` `{"message": "密碼修改成功，所有裝置都需要以新密碼重新登入", "success": true}`

| 狀態碼 | 情況 |
|---|---|
| `400` | `目前的密碼錯誤`，或新密碼不符規則（`密碼長度至少需要 8 個字元，前後的空白不算`、`這個密碼太常見，容易被猜中，請換一個`） |
| `401` | `密碼已在其他地方變更，請重新登入`：處理期間密碼已被另一個請求變更或由管理員重設 |
| `404` | `使用者不存在`：處理期間帳號已被刪除 |
| `422` | 新密碼少於 8 字元、任一欄超過 256 字元，或兩次輸入不一致 |
| `429` | `密碼錯誤次數過多，請稍後再試`：目前密碼的錯誤次數與 [登入失敗節流](#post-apiauthlogin) 共用計數與門檻，暫停期間不驗證密碼，回應附 `Retry-After` |

變更成功後，該帳號所有已簽發的權杖立即失效，必須以新密碼重新登入（見 [權杖模型](#權杖模型)）。

## POST /api/auth/logout

結束 `Authorization` 標頭中的存取權杖與 Cookie 中的重新整理權杖所屬的工作階段（兩者不同時都結束），並刪除 Cookie。工作階段簽發的所有權杖一起失效，包括先前換發的，以及登出時正在換發的。其他裝置的登入不受影響。

存取權杖只驗簽章與類型，不檢查是否過期、是否已撤銷或帳號狀態，因此過期後仍能登出：工作階段照樣結束，Cookie 照樣清除（已過期的存取權杖不會再寫入撤銷名單）。`Authorization` 標頭仍為必要，跨站表單無法觸發登出。

**回應**：`200 OK` `{"message": "登出成功", "success": true}`

| 狀態碼 | 情況 |
|---|---|
| `401` | 缺少 `Authorization` 標頭（`Not authenticated`）、簽章無效（`認證權杖無效：驗證失敗`），或不是存取權杖（`權杖類型無效`） |

> [!NOTE]
> 撤銷名單存在資料庫的 `revoked_tokens` 資料表（只存權杖或工作階段識別碼的 SHA-256 雜湊、撤銷時間與到期時間，寫入新項目時刪除已到期的項目），後端重啟後仍有效，多個行程也共用同一份。變更密碼造成的失效則以 `tokens_valid_after` 判斷。

## POST /api/auth/validate-token

**回應**：`200 OK` `{"message": "權杖有效", "success": true}`；權杖無效時回傳 `401`。

## GET /api/auth/registration

回傳是否開放自行註冊，不需要登入：

- `enabled`：即 `ALLOW_REGISTRATION`。
- `email_verification`：即 `EMAIL_ENABLED`，為 `true` 時註冊前要先驗證電子郵件。

前端據此決定登入頁是否顯示註冊入口，以及註冊頁先填電子郵件還是直接填寫所有資料。未開放或查詢失敗時，註冊頁改為顯示說明。

**回應**：`200 OK` `{"enabled": false, "email_verification": false}`