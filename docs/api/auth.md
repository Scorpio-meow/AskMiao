# 身分認證 `/api/auth`

[繁體中文](auth.md) | [English](auth_en.md)

> 通用約定、權限層級與錯誤格式見 [API 參考](../api.md)。

## 目錄

- [權杖模型](#權杖模型)
- [POST /api/auth/register](#post-apiauthregister)
- [POST /api/auth/login](#post-apiauthlogin)
- [POST /api/auth/refresh](#post-apiauthrefresh)
- [GET /api/auth/me](#get-apiauthme)
- [PUT /api/auth/me](#put-apiauthme)
- [POST /api/auth/change-password](#post-apiauthchange-password)
- [POST /api/auth/logout](#post-apiauthlogout)
- [POST /api/auth/validate-token](#post-apiauthvalidate-token)
- [GET /api/auth/registration](#get-apiauthregistration)

## 權杖模型

| 權杖 | 存放位置 | 有效期 | 用途 |
|---|---|---|---|
| 存取權杖（access token） | 回應 JSON 的 `tokens.access_token`，由前端放在 `Authorization` 標頭 | `ACCESS_TOKEN_EXPIRE_MINUTES`（預設 30 分鐘） | 呼叫所有需要登入的端點；內含 `sub`、`username`、`email`、`role`、`is_admin`，但後端只用 `sub` 與 `iat` 對應資料庫帳號，身分與權限以資料庫為準 |
| 重新整理權杖（refresh token） | HttpOnly Cookie `refresh_token`，路徑 `/api/auth` | `REFRESH_TOKEN_EXPIRE_DAYS`（預設 7 天） | 只用於 `POST /api/auth/refresh`，只能使用一次；每次換發都會重設 Cookie |

權杖一律以 RSA-2048 私鑰簽署 RS256，後端無法載入 RSA 金鑰時拒絕啟動。回應 JSON 中的 `tokens.refresh_token` 一律是空字串，真正的重新整理權杖只存在 Cookie 中；`expires_in` 目前固定回傳 `1800`，實際到期時間以權杖內的 `exp` 為準。存取與重新整理權杖的 `iat` 是保留微秒小數的秒數（RFC 7519 的 NumericDate 允許小數，例如 `1791561600.640123`），`exp` 仍為整數秒；自行解析權杖的用戶端不要假設 `iat` 是整數。

**變更密碼會撤銷所有權杖**：`users.tokens_valid_after` 在建立帳號時等於建立時間，變更密碼（[`POST /api/auth/change-password`](#post-apiauthchange-password)）或管理員停用帳號時更新為當下，之後重新啟用也不會讓舊權杖恢復；簽發時間（`iat`）早於它的存取與重新整理權杖一律回傳 `401`，包括發出這次請求的存取權杖與其他裝置上的工作階段。兩者比對到微秒，與變更密碼同一秒內、但較早簽發的權杖也會失效；變更後才簽發的權杖（例如立刻重新登入）照常有效。變更成功的回應會同時清除重新整理權杖 Cookie，用戶端必須以新密碼重新登入（前端會清除登入狀態並導回登入頁）。

## POST /api/auth/register

註冊新帳號，成功後直接登入：回傳存取權杖，並把重新整理權杖寫入 Cookie。新帳號一律是一般使用者。

只有必填設定 `ALLOW_REGISTRATION` 為 `true` 時才開放註冊；設為 `false`（範本值）時回傳 `403` 並寫入安全日誌（`REGISTER_REJECTED`），帳號（含第一位管理員）改由管理員在 `backend/` 下執行 `python scripts/create_user.py --username <名稱> --email <電子郵件>` 建立：密碼以互動方式輸入兩次，套用與註冊相同的規則，加上 `--admin` 則建立管理員（見 [設定參考：註冊與建立帳號](../configuration.md#註冊與建立帳號)）。用戶端可先以 [`GET /api/auth/registration`](#get-apiauthregistration) 查詢是否開放註冊。

**請求主體**

| 欄位 | 型態 | 必填 | 規則 |
|---|---|---|---|
| `username` | string | 是 | 3–50 字元，只能包含中文、英文字母、數字、底線與連字號（其他語系文字與全形字母不接受） |
| `email` | string | 是 | 合法的電子郵件格式 |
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
    "last_login": null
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
| `400` | `使用者名稱已被使用`、`電子郵件已被使用`，或密碼太常見（`這個密碼太常見，容易被猜中，請換一個`） |
| `403` | `目前不開放註冊，請聯絡管理員建立帳號`（`ALLOW_REGISTRATION=false`） |
| `422` | 欄位格式錯誤（長度、字元、電子郵件格式） |

## POST /api/auth/login

以使用者名稱**或**電子郵件登入。

**請求主體**：`{"username": "miao_user", "password": "kumquat lantern river"}`（`username` 最多 254 字元，`password` 最多 256 字元）

**回應**：`200 OK`，結構同註冊（`message` 為 `登入成功`），並更新 `last_login`。以舊版 bcrypt 雜湊儲存的密碼會在登入成功時自動改存為 Argon2。

**登入失敗節流**：

- 失敗次數依登入識別與來源 IP 分別計算。登入識別是 `username` 欄位的值（去除前後空白、不分大小寫；使用者名稱與電子郵件各自計數），不存在的帳號同樣計數；來源 IP 的判定方式與速率限制相同（見 [0. 通用約定](../api.md#通用約定)）。
- 在 `LOGIN_FAILURE_WINDOW_SECONDS` 秒內，同一識別失敗達 `LOGIN_MAX_FAILURES_PER_ACCOUNT` 次，或同一來源 IP 失敗達 `LOGIN_MAX_FAILURES_PER_ADDRESS` 次時，該識別或 IP 的登入暫停 `LOGIN_LOCKOUT_SECONDS` 秒。達到門檻的那次請求仍回傳 `401`；暫停期間的登入請求一律回傳 `429`，`Retry-After` 為剩餘秒數（無條件進位），即使密碼正確也不驗證，回應不透露密碼是否正確。到期後自動解除並重新計數；暫停只影響登入，已簽發的權杖照常有效。
- 登入成功只清除該識別的失敗紀錄，同一 IP 對其他識別的失敗仍然計數。經由代理連線而所有使用者共用同一個來源 IP 時，依位址的門檻要設得比依帳號的寬。
- 這四個設定都是必填（最小值 1），`backend/.env.example` 的範本值依序為 `5`、`20`、`900`、`900`，詳見 [設定參考：登入失敗節流](../configuration.md#登入失敗節流)。

| 狀態碼 | 情況 |
|---|---|
| `401` | `使用者名稱或密碼錯誤`（帳號不存在、密碼錯誤或帳號停用時都回傳相同訊息） |
| `422` | 欄位超過長度上限 |
| `429` | `登入失敗次數過多，請稍後再試`：該識別或來源 IP 的登入暫停中，回應附 `Retry-After` 標頭 |

> [!NOTE]
> 失敗計數與暫停狀態存在後端行程的記憶體中，後端重啟後清空，多行程部署時各自計算；追蹤的登入識別與來源 IP 各最多 10,000 個，超過時最久沒有新失敗的先淘汰，它的失敗紀錄與暫停一併清除。

## POST /api/auth/refresh

從 Cookie 讀取重新整理權杖，換發新的存取權杖並重設 Cookie，不需要 `Authorization` 標頭。權杖同樣依 `sub` 對應資料庫帳號（帳號須存在且啟用，簽發時間不早於 `tokens_valid_after`），用過的重新整理權杖立即寫入撤銷名單，重複使用會回傳 `401`（同一個權杖同時送出兩次也只有一次成功），並以 `REFRESH_TOKEN_REUSED` 寫入安全日誌。這個事件可能代表權杖外洩，也可能只是兩個分頁同時換發。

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
| `401` | `找不到重新整理權杖`、`重新整理權杖類型無效`、`權杖已被撤銷`（含已用過的權杖），或 `認證權杖無效：驗證失敗`（簽章無效、已過期、帳號不存在或已停用，或簽發後變更過密碼）；其他錯誤為 `重新整理權杖失敗` |

## GET /api/auth/me

取得目前登入者的個人資料（`UserProfile`：`id`、`username`、`email`、`role`、`is_active`、`is_admin`、`created_at`、`last_login`）。

## PUT /api/auth/me

更新電子郵件；變更密碼改用 [`POST /api/auth/change-password`](#post-apiauthchange-password)。

| 欄位 | 型態 | 必填 | 說明 |
|---|---|---|---|
| `email` | string | 否 | 新的電子郵件，不可與他人重複 |

**回應**：`200 OK`，回傳更新後的 `UserProfile`。電子郵件已被使用時回傳 `400`：`該電子郵件已被使用`。變更電子郵件不影響權杖。

## POST /api/auth/change-password

| 欄位 | 型態 | 必填 | 說明 |
|---|---|---|---|
| `current_password` | string | 是 | 目前的密碼 |
| `new_password` | string | 是 | 新密碼，規則同註冊 |
| `confirm_password` | string | 是 | 須與 `new_password` 相同，否則回傳 `422` |

**回應**：`200 OK` `{"message": "密碼修改成功，所有裝置都需要以新密碼重新登入", "success": true}`；目前密碼錯誤時回傳 `400` `目前的密碼錯誤`；新密碼少於 8 字元或超過 256 字元時由欄位驗證回傳 `422`，新密碼是常見密碼時回傳 `400` `這個密碼太常見，容易被猜中，請換一個`。

變更成功後，該帳號所有已簽發的權杖（含這次請求使用的存取權杖與其他裝置上的工作階段）立即失效，回應同時清除重新整理權杖 Cookie，用戶端必須以新密碼重新登入（見 [權杖模型](#權杖模型)）。

## POST /api/auth/logout

把 `Authorization` 標頭中的存取權杖與 Cookie 中的重新整理權杖寫入撤銷名單（保留到各自到期為止），並刪除 Cookie。

存取權杖只驗簽章與類型，不檢查是否過期、是否已撤銷或帳號狀態，因此存取權杖過期後仍能登出：重新整理權杖照樣撤銷、Cookie 照樣清除（已過期的存取權杖本來就無效，不會再寫入撤銷名單）。`Authorization` 標頭仍為必要，跨站表單無法觸發登出。

**回應**：`200 OK` `{"message": "登出成功", "success": true}`

| 狀態碼 | 情況 |
|---|---|
| `401` | 缺少 `Authorization` 標頭（`Not authenticated`）、簽章無效（`認證權杖無效：驗證失敗`），或不是存取權杖（`權杖類型無效`） |

> [!NOTE]
> 撤銷名單存在資料庫的 `revoked_tokens` 資料表（只存權杖的 SHA-256 雜湊與到期時間，寫入新項目時刪除已到期的項目），後端重啟後仍有效，多個行程也共用同一份。變更密碼造成的失效則以 `tokens_valid_after` 判斷。

## POST /api/auth/validate-token

**回應**：`200 OK` `{"message": "權杖有效", "success": true}`；權杖無效時回傳 `401`。

## GET /api/auth/registration

回傳是否開放自行註冊，不需要登入，值即 `ALLOW_REGISTRATION`。前端據此決定登入頁是否顯示註冊入口；未開放或查詢失敗時，註冊頁改為顯示說明。

**回應**：`200 OK` `{"enabled": false}`