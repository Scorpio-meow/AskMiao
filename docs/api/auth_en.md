# Authentication `/api/auth`

[繁體中文](auth.md) | [English](auth_en.md)

> Conventions, permission levels and the error format are in the [API reference](../api_en.md).

## Contents

- [Token model](#token-model)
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

## Token model

| Token | Where it lives | Lifetime | Purpose |
|---|---|---|---|
| Access token | `tokens.access_token` in the JSON response; the frontend sends it in the `Authorization` header | `ACCESS_TOKEN_EXPIRE_MINUTES` (30 minutes by default) | Calls every signed-in endpoint; carries `sub`, `sid`, `epoch`, `username`, `email`, `role`, and `is_admin`, but the backend uses only `sub`, `sid`, `epoch`, and `iat` to check the database account and the session; the identity and permissions in the database are authoritative |
| Refresh token | HttpOnly cookie `refresh_token`, path `/api/auth` | `REFRESH_TOKEN_EXPIRE_DAYS` (7 days by default) | Used only by `POST /api/auth/refresh`, and only once; every exchange resets the cookie; carries `sub`, `sid`, and `epoch` |

Tokens are always signed RS256 with an RSA-2048 private key; the backend refuses to start if the RSA keys cannot be loaded. `tokens.refresh_token` in the JSON response is always an empty string because the real refresh token only lives in the cookie, and `expires_in` is currently always `1800`; the `exp` claim inside the token is authoritative. The `iat` of access and refresh tokens is in seconds with a microsecond fraction (RFC 7519 NumericDate allows fractions, for example `1791561600.640123`), while `exp` stays in whole seconds; clients that decode tokens themselves should not assume `iat` is an integer.

**Sessions**: `sid` identifies one sign-in (or registration), and every token refreshed from it keeps the same value. Signing out, or using a refresh token again after it was exchanged (see [`POST /api/auth/refresh`](#post-apiauthrefresh)), ends the whole session by its `sid`, and every token issued to it stops working; sign-ins on other devices have their own `sid` and are not affected. `epoch` is the account's `tokens_valid_after` when the token was issued; it must equal the account's current value, otherwise the request gets `401`.

**A password change revokes every token**: `users.tokens_valid_after` equals the creation time when an account is created and is set to the current time on a password change ([`POST /api/auth/change-password`](#post-apiauthchange-password)) or when an admin deactivates the account, so reactivating it later does not bring old tokens back; access and refresh tokens issued (`iat`) before it get `401`, including the access token that made the request and sessions on other devices. The comparison is to the microsecond, so tokens issued earlier in the same second as the password change are rejected too, while tokens issued after the change (for example by signing in again right away) work as usual. A successful change also clears the refresh token cookie, so the client must sign in again with the new password (the frontend clears its sign-in state and returns to the login page, and so do the other tabs of the same browser).

## POST /api/auth/register

Create an account and sign in: the access token is returned and the refresh token is set as a cookie. New accounts are always regular users.

Registration is open only when the required setting `ALLOW_REGISTRATION` is `true`. With `false` (the template value) registration requests get `403` and a security log entry (`REGISTER_REJECTED`), and accounts, including the first admin, are created by an administrator running `python scripts/create_user.py --username <name> --email <email>` in `backend/`: the password is entered interactively twice and follows the same rules as registration, and `--admin` creates an admin (see [configuration reference: registration and account creation](../configuration_en.md#registration-and-account-creation)). Clients can check whether registration is open with [`GET /api/auth/registration`](#get-apiauthregistration) first.

This endpoint is for `EMAIL_ENABLED=false` only. With [email turned on](../configuration_en.md#sending-email) it returns `400`; use [`POST /api/auth/register/email`](#post-apiauthregisteremail) and [`POST /api/auth/register/complete`](#post-apiauthregistercomplete) instead.

**Request body**

| Field | Type | Required | Rules |
|---|---|---|---|
| `username` | string | Yes | 3–50 characters: Chinese characters, ASCII letters, digits, underscores, and hyphens only (other scripts and full-width letters are rejected); unique across accounts, and names that differ only in letter case count as duplicates |
| `email` | string | Yes | A valid email address that does not contain `=?`; unique across accounts, and addresses that differ only in letter case count as duplicates |
| `password` | string | Yes | 8–256 characters (leading and trailing spaces do not count toward the minimum), not a common password (compared case-insensitively) |

**Response**: `201 Created`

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

| Status | When |
|---|---|
| `400` | The username or email is taken (`使用者名稱已被使用`, `電子郵件已被使用`, or `使用者名稱或電子郵件已被使用` when another request took the same name or email at the same time), or the password breaks the rules (`密碼長度至少需要 8 個字元，前後的空白不算`, "the password needs at least 8 characters, not counting leading and trailing spaces", or `這個密碼太常見，容易被猜中，請換一個`, "this password is too common and easy to guess; choose another"); with `EMAIL_ENABLED=true`, always `請先驗證電子郵件，再建立帳號` ("verify the email address before creating an account") |
| `403` | `目前不開放註冊，請聯絡管理員建立帳號` ("registration is closed; ask an administrator for an account"), when `ALLOW_REGISTRATION=false` |
| `422` | Field format errors (length, characters, email format) |
| `429` | `嘗試次數過多，請稍後再試` ("too many attempts; try again later"): after 100 registrations from one source IP within an hour, further ones pause for an hour; the response includes `Retry-After`. Attempts that fail because the name or email is taken count too; field format errors and passwords that break the rules do not |

## POST /api/auth/register/email

Send the verification letter for a registration; no sign-in is needed. Available only with `ALLOW_REGISTRATION=true` and `EMAIL_ENABLED=true`.

**Request body**: `{"email": "user@example.com"}`, with the same format rules as registration.

**Response**: `202 Accepted` `{"message": "驗證信已寄出，請開啟信中的連結完成註冊", "success": true}` ("the verification letter was sent; open the link in it to complete the registration")

The response is the same whether or not the address has an account. If it has none, the letter contains the registration link (`<PUBLIC_URL>/register#token=<token>`), valid for 60 minutes; if it has one, the letter names the account and asks the reader to sign in. Letters are sent in the background, so the response does not mean the letter has arrived. One address gets at most 5 letters within an hour; beyond that the response stays the same but nothing is sent.

| Status | When |
|---|---|
| `400` | `目前沒有啟用寄信，請直接註冊` ("email is not turned on; register directly"), when `EMAIL_ENABLED=false` |
| `403` | `目前不開放註冊，請聯絡管理員建立帳號`, when `ALLOW_REGISTRATION=false` |
| `422` | The email address is malformed |
| `429` | `嘗試次數過多，請稍後再試`: after 100 requests from one source IP within an hour, further ones pause for an hour; the response includes `Retry-After` |

## POST /api/auth/register/complete

Create the account with the token from the link in the letter and sign in; no sign-in is needed first. The account's email address comes from the token and is verified from the start.

| Field | Type | Required | Rules |
|---|---|---|---|
| `token` | string | Yes | The part of the link after `#token=`, at most 4,096 characters |
| `username` | string | Yes | Same rules as [registration](#post-apiauthregister) |
| `password` | string | Yes | Same rules as [registration](#post-apiauthregister) |

**Response**: `201 Created` with the same shape as registration, and `email_verified` is `true`. If the username is taken or the password breaks the rules, the same link can be used to try again.

| Status | When |
|---|---|
| `400` | `連結無效或已過期，請重新申請` ("the link is invalid or has expired; request a new one"), also with `EMAIL_ENABLED=false`; `使用者名稱已被使用` (username taken); `電子郵件已被使用` (email taken, for example because this link has already created an account); `使用者名稱或電子郵件已被使用`; or a password that breaks the rules, with the same messages as registration |
| `403` | `目前不開放註冊，請聯絡管理員建立帳號`, when `ALLOW_REGISTRATION=false` |
| `422` | Field format errors, or a token over the length limit |
| `429` | `嘗試次數過多，請稍後再試`: within an hour, after 100 attempts from one source IP or 20 for one email address, further ones pause for an hour; the response includes `Retry-After`. Invalid links, field format errors, and passwords that break the rules are not counted |

## POST /api/auth/login

Sign in with a username **or** an email address; letter case must match the account's.

**Request body**: `{"username": "miao_user", "password": "kumquat lantern river"}` (`username` at most 254 characters, `password` at most 256)

**Response**: `200 OK` with the same shape as registration (`message` is `登入成功`), and `last_login` is updated. Passwords stored as legacy bcrypt hashes are re-hashed with Argon2 on a successful sign-in.

**Login throttling**:

- Failures are counted in three ways, each within a window of `LOGIN_FAILURE_WINDOW_SECONDS` seconds; when any of them reaches its threshold, logins pause for `LOGIN_LOCKOUT_SECONDS` seconds:

  | Count | Threshold | What pauses |
  |---|---|---|
  | One source IP against one account | `LOGIN_MAX_FAILURES_PER_ACCOUNT` | Logins to this account from this IP; other IPs are not affected |
  | One account, total over all source IPs | 5 times `LOGIN_MAX_FAILURES_PER_ACCOUNT` | Logins to this account from every IP |
  | One source IP, total over all accounts | `LOGIN_MAX_FAILURES_PER_ADDRESS` | Logins to any account from this IP |

- A username and an email address of the same account share their counts; unknown accounts are counted too, distinguished by the exact content of the `username` field. A wrong current password when [changing the password](#post-apiauthchange-password) or the [email address](#put-apiauthme) counts as well. The source IP is determined the same way as for rate limiting (see [0. Conventions](../api_en.md#conventions)).
- The attempt that reaches the threshold still gets `401`; during the pause every login request gets `429` with `Retry-After` set to the remaining seconds (rounded up), the password is not checked even when it is correct, and the response does not reveal whether it was. The pause lifts on its own and counting starts over; it affects only sign-ins, password changes, and email changes, and tokens already issued keep working.
- A successful sign-in clears only this IP's count for this account; the account and IP totals last until the window passes. When users reach the backend through a proxy and share one source IP, set the per-address threshold higher than the per-account one.
- All four settings are required (minimum 1); `backend/.env.example` uses `5`, `20`, `900`, and `900`. See [configuration reference: login throttling](../configuration_en.md#login-throttling).

| Status | When |
|---|---|
| `401` | `使用者名稱或密碼錯誤` (wrong username or password); unknown accounts, wrong passwords, and deactivated accounts all get the same response |
| `422` | A field exceeds its length limit |
| `429` | `登入失敗次數過多，請稍後再試` ("too many failed sign-ins; try again later"): logins for the account or source IP are paused; the response includes `Retry-After` |

> [!NOTE]
> Failure counts and pauses live in the backend process's memory: they are cleared on restart and counted separately by each process. At most 10,000 records each are tracked for source IP and account pairs, unknown accounts, and source IPs; the totals of existing accounts have no such limit. When a limit is reached, only expired records are removed, counts and pauses still in effect are kept, and new identifiers or addresses are not recorded.

## POST /api/auth/refresh

Read the refresh token from the cookie, issue a new access token, and reset the cookie; no `Authorization` header is needed. The token is likewise mapped to the database account by `sub` (the account must exist and be active, and the token must not be older than `tokens_valid_after`), and the used refresh token is revoked immediately, so reusing it returns `401` (if the same token is sent twice at once, only one request succeeds) and writes `REFRESH_TOKEN_REUSED` to the security log.

Reuse within 30 seconds of the exchange can be just two tabs refreshing at the same time, so the session stays active; after 30 seconds the token is treated as possibly leaked and the whole session ends, so that device must sign in again while other devices are not affected. `session_ended` in the security log records whether the session ended for this reason.

The frontend signs out only on a `401`; it keeps the sign-in state on `429`, `5xx`, and network errors and tries again later. A tab that gets a `401` because another tab refreshed at the same time first waits for that tab's new token.

**Response**: `200 OK`

```json
{
  "access_token": "eyJhbGciOiJSUzI1NiIs...",
  "refresh_token": "",
  "token_type": "bearer",
  "expires_in": 1800
}
```

| Status | When |
|---|---|
| `401` | Refresh token missing (`找不到重新整理權杖`), of the wrong type (`重新整理權杖類型無效`), or revoked (`權杖已被撤銷`, including an already used token), or `認證權杖無效：驗證失敗` ("token verification failed": invalid signature, expired, account missing or deactivated, or the password changed after it was issued) |
| `503` | `伺服器暫時無法更新登入狀態，請稍後再試` ("the server cannot refresh the sign-in right now; try again later"): a problem on the server, such as a database that is temporarily unavailable; the cookie is unchanged and the request can be retried |

## GET /api/auth/me

Get the signed-in user's profile (`UserProfile`: `id`, `username`, `email`, `role`, `is_active`, `is_admin`, `created_at`, `last_login`, `email_verified`). `email_verified` tells whether the email address was verified, and is `null` with `EMAIL_ENABLED=false`.

## PUT /api/auth/me

Change the email address, or send a verification letter for the current one; change the password with [`POST /api/auth/change-password`](#post-apiauthchange-password).

| Field | Type | Required | Description |
|---|---|---|---|
| `email` | string | No | New email address, with the same format rules as registration, unique across users (case-insensitive); to verify the current address, send the current one |
| `current_password` | string | When changing or verifying | Current password, at most 256 characters |

**Response**: `200 OK` with the `UserProfile` plus `verification_sent` (whether a verification letter was sent). Changing the email leaves tokens alone.

- `EMAIL_ENABLED=false`: the address changes at once, and `verification_sent` is `false`.
- `EMAIL_ENABLED=true`: the address stays the same for now, a verification letter goes to `email`, and `verification_sent` is `true`. The change applies once it is confirmed with [`POST /api/auth/me/email/confirm`](#post-apiauthmeemailconfirm) within 60 minutes. If `email` belongs to another account, the response is the same, and the letter to that address says that nothing was changed. Letters have the same limit as [the letters for registration](#post-apiauthregisteremail), counted separately.
- Without `email`, or with the current address when it needs no verification (already verified, or email is not turned on): nothing happens, no password is needed, and `verification_sent` is `false`.

| Status | When |
|---|---|
| `400` | `請輸入目前的密碼` ("enter the current password") or `目前的密碼錯誤` ("the current password is wrong"); with `EMAIL_ENABLED=false` also `該電子郵件已被使用` ("this email is already in use"), and `帳號資料已在其他地方變更，請重新整理後再試` ("the account was changed elsewhere; reload and try again") when another request changed the address or password in the meantime |
| `401` | `密碼已在其他地方變更，請重新登入` ("the password was changed elsewhere; sign in again"): another request changed the password, or an admin reset it, while it was being checked |
| `404` | `使用者不存在` ("the user does not exist"): the account was deleted in the meantime |
| `422` | The email address is malformed, or the password exceeds its length limit |
| `429` | `密碼錯誤次數過多，請稍後再試` ("too many wrong passwords; try again later"): wrong current passwords share their counts and thresholds with [login throttling](#post-apiauthlogin); or `嘗試次數過多，請稍後再試` ("too many attempts; try again later"): after 20 requests for one account within an hour, further ones pause for an hour (counted only when the password is correct, including those that fail afterwards). Both include `Retry-After` |

## POST /api/auth/me/email/confirm

Confirm an email address with the token from the link in the letter; you must be signed in to the account that asked for it.

**Request body**: `{"token": "<the part of the link after #token=>"}`, at most 4,096 characters.

**Response**: `200 OK` with the updated `UserProfile`, and `email_verified` is `true`. If the address changed, a notice goes to the previous one. Tokens are not affected.

| Status | When |
|---|---|
| `400` | `連結無效或已過期，請重新申請` ("the link is invalid or has expired; request a new one": older than 60 minutes, already used, the password or email address changed since the request, or `EMAIL_ENABLED=false`); `該電子郵件已被使用`; `帳號資料已在其他地方變更，請重新整理後再試` |
| `403` | `這個連結屬於另一個帳號，請用申請的帳號登入後再開啟` ("this link belongs to another account; sign in to the account that asked for it and open it again") |
| `422` | The token exceeds its length limit |

## POST /api/auth/change-password

| Field | Type | Required | Description |
|---|---|---|---|
| `current_password` | string | Yes | Current password |
| `new_password` | string | Yes | New password, same rules as registration |
| `confirm_password` | string | Yes | Must equal `new_password`, otherwise `422` |

**Response**: `200 OK` `{"message": "密碼修改成功，所有裝置都需要以新密碼重新登入", "success": true}` ("password changed; every device must sign in again with the new password")

| Status | When |
|---|---|
| `400` | `目前的密碼錯誤` ("the current password is wrong"), or the new password breaks the rules (`密碼長度至少需要 8 個字元，前後的空白不算` or `這個密碼太常見，容易被猜中，請換一個`) |
| `401` | `密碼已在其他地方變更，請重新登入` ("the password was changed elsewhere; sign in again"): another request changed the password, or an admin reset it, while this one was processed |
| `422` | The new password is shorter than 8 or longer than 256 characters, or the two entries differ |
| `429` | `密碼錯誤次數過多，請稍後再試` ("too many wrong passwords; try again later"): wrong current passwords share their counts and thresholds with [login throttling](#post-apiauthlogin); the password is not checked during the pause, and the response includes `Retry-After` |

After a successful change, every token issued to the account, including the access token used for this request and sessions on other devices, stops working at once; the response also clears the refresh token cookie, and the client must sign in again with the new password (see [Token model](#token-model)).

## POST /api/auth/logout

End the sessions of the access token in the `Authorization` header and of the refresh token in the cookie, and delete the cookie. Every token issued to the session stops working, including earlier refreshed ones and one being refreshed while signing out; when the two tokens belong to different sessions, both end. Sign-ins on other devices are not affected.

Only the access token's signature and type are verified; its expiry, revocation, and the account's status are not checked, so you can still sign out after the access token expires: the session still ends and the cookie is still cleared (an expired access token is already invalid and is not added to the revocation list). The `Authorization` header is still required, so a cross-site form cannot trigger a logout.

**Response**: `200 OK` `{"message": "登出成功", "success": true}`

| Status | When |
|---|---|
| `401` | No `Authorization` header (`Not authenticated`), an invalid signature (`認證權杖無效：驗證失敗`), or not an access token (`權杖類型無效`, "invalid token type") |

> [!NOTE]
> The revocation list is stored in the database's `revoked_tokens` table (only the SHA-256 hash of each token or session identifier, the time of revocation, and the expiry; expired rows are deleted whenever a new one is written), so it survives restarts and every backend process shares it. Invalidation caused by a password change is checked against `tokens_valid_after`.

## POST /api/auth/validate-token

**Response**: `200 OK` `{"message": "權杖有效", "success": true}`; an invalid token returns `401`.

## GET /api/auth/registration

Whether self-registration is open; no sign-in is needed. `enabled` is `ALLOW_REGISTRATION`, and `email_verification` is `EMAIL_ENABLED`: when it is `true`, the email address must be verified before registering. The frontend uses it to decide whether the login page shows the sign-up link, and whether the sign-up page asks for the email address first or for everything at once; when registration is closed or the query fails, the sign-up page shows an explanation instead.

**Response**: `200 OK` `{"enabled": false, "email_verification": false}`