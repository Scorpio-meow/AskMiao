# Authentication `/api/auth`

[繁體中文](auth.md) | [English](auth_en.md)

> Conventions, permission levels and the error format are in the [API reference](../api_en.md).

## Contents

- [Token model](#token-model)
- [POST /api/auth/register](#post-apiauthregister)
- [POST /api/auth/login](#post-apiauthlogin)
- [POST /api/auth/refresh](#post-apiauthrefresh)
- [GET /api/auth/me](#get-apiauthme)
- [PUT /api/auth/me](#put-apiauthme)
- [POST /api/auth/change-password](#post-apiauthchange-password)
- [POST /api/auth/logout](#post-apiauthlogout)
- [POST /api/auth/validate-token](#post-apiauthvalidate-token)
- [GET /api/auth/registration](#get-apiauthregistration)

## Token model

| Token | Where it lives | Lifetime | Purpose |
|---|---|---|---|
| Access token | `tokens.access_token` in the JSON response; the frontend sends it in the `Authorization` header | `ACCESS_TOKEN_EXPIRE_MINUTES` (30 minutes by default) | Calls every signed-in endpoint; carries `sub`, `username`, `email`, `role`, and `is_admin`, but the backend uses only `sub` and `iat` to find the database account, whose identity and permissions are authoritative |
| Refresh token | HttpOnly cookie `refresh_token`, path `/api/auth` | `REFRESH_TOKEN_EXPIRE_DAYS` (7 days by default) | Used only by `POST /api/auth/refresh`, and only once; every exchange resets the cookie |

Tokens are always signed RS256 with an RSA-2048 private key; the backend refuses to start if the RSA keys cannot be loaded. `tokens.refresh_token` in the JSON response is always an empty string because the real refresh token only lives in the cookie, and `expires_in` is currently always `1800`; the `exp` claim inside the token is authoritative. The `iat` of access and refresh tokens is in seconds with a microsecond fraction (RFC 7519 NumericDate allows fractions, for example `1791561600.640123`), while `exp` stays in whole seconds; clients that decode tokens themselves should not assume `iat` is an integer.

**A password change revokes every token**: `users.tokens_valid_after` equals the creation time when an account is created and is set to the current time on a password change ([`POST /api/auth/change-password`](#post-apiauthchange-password)) or when an admin deactivates the account, so reactivating it later does not bring old tokens back; access and refresh tokens issued (`iat`) before it get `401`, including the access token that made the request and sessions on other devices. The comparison is to the microsecond, so tokens issued earlier in the same second as the password change are rejected too, while tokens issued after the change (for example by signing in again right away) work as usual. A successful change also clears the refresh token cookie, so the client must sign in again with the new password (the frontend clears its sign-in state and returns to the login page).

## POST /api/auth/register

Create an account and sign in: the access token is returned and the refresh token is set as a cookie. New accounts are always regular users.

Registration is open only when the required setting `ALLOW_REGISTRATION` is `true`. With `false` (the template value) registration requests get `403` and a security log entry (`REGISTER_REJECTED`), and accounts, including the first admin, are created by an administrator running `python scripts/create_user.py --username <name> --email <email>` in `backend/`: the password is entered interactively twice and follows the same rules as registration, and `--admin` creates an admin (see [configuration reference: registration and account creation](../configuration_en.md#registration-and-account-creation)). Clients can check whether registration is open with [`GET /api/auth/registration`](#get-apiauthregistration) first.

**Request body**

| Field | Type | Required | Rules |
|---|---|---|---|
| `username` | string | Yes | 3–50 characters: Chinese characters, ASCII letters, digits, underscores, and hyphens only (other scripts and full-width letters are rejected) |
| `email` | string | Yes | A valid email address |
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

| Status | When |
|---|---|
| `400` | The username or email is taken (`使用者名稱已被使用`, `電子郵件已被使用`), or the password is too common (`這個密碼太常見，容易被猜中，請換一個`, "this password is too common and easy to guess; choose another") |
| `403` | `目前不開放註冊，請聯絡管理員建立帳號` ("registration is closed; ask an administrator for an account"), when `ALLOW_REGISTRATION=false` |
| `422` | Field format errors (length, characters, email format) |

## POST /api/auth/login

Sign in with a username **or** an email address.

**Request body**: `{"username": "miao_user", "password": "kumquat lantern river"}` (`username` at most 254 characters, `password` at most 256)

**Response**: `200 OK` with the same shape as registration (`message` is `登入成功`), and `last_login` is updated. Passwords stored as legacy bcrypt hashes are re-hashed with Argon2 on a successful sign-in.

**Login throttling**:

- Failures are counted separately per login identifier and per source IP. The login identifier is the value of the `username` field (trimmed and case-insensitive; a username and an email address are counted separately), and unknown accounts are counted too; the source IP is determined the same way as for rate limiting (see [0. Conventions](../api_en.md#conventions)).
- Once one identifier fails `LOGIN_MAX_FAILURES_PER_ACCOUNT` times, or one source IP fails `LOGIN_MAX_FAILURES_PER_ADDRESS` times, within `LOGIN_FAILURE_WINDOW_SECONDS` seconds, logins for that identifier or IP pause for `LOGIN_LOCKOUT_SECONDS` seconds. The attempt that reaches the threshold still gets `401`; during the pause every login request gets `429` with `Retry-After` set to the remaining seconds (rounded up), the password is not checked even when it is correct, and the response does not reveal whether it was. The pause lifts on its own and counting starts over; it affects only sign-ins, and tokens already issued keep working.
- A successful sign-in clears only that identifier's failures; failures from the same IP against other identifiers still count. When users reach the backend through a proxy and share one source IP, set the per-address threshold higher than the per-account one.
- All four settings are required (minimum 1); `backend/.env.example` uses `5`, `20`, `900`, and `900`. See [configuration reference: login throttling](../configuration_en.md#login-throttling).

| Status | When |
|---|---|
| `401` | `使用者名稱或密碼錯誤` (wrong username or password); unknown accounts, wrong passwords, and deactivated accounts all get the same response |
| `422` | A field exceeds its length limit |
| `429` | `登入失敗次數過多，請稍後再試` ("too many failed sign-ins; try again later"): logins for the identifier or source IP are paused; the response includes `Retry-After` |

> [!NOTE]
> Failure counts and pauses live in the backend process's memory: they are cleared on restart and counted separately by each process. At most 10,000 login identifiers and 10,000 source IPs are tracked; beyond that, those that have gone longest without a new failure are evicted first, along with their failures and any pause.

## POST /api/auth/refresh

Read the refresh token from the cookie, issue a new access token, and reset the cookie; no `Authorization` header is needed. The token is likewise mapped to the database account by `sub` (the account must exist and be active, and the token must not be older than `tokens_valid_after`), and the used refresh token is revoked immediately, so reusing it returns `401` (if the same token is sent twice at once, only one request succeeds) and writes `REFRESH_TOKEN_REUSED` to the security log. The event can mean a leaked token, or just two tabs refreshing at the same time.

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
| `401` | Refresh token missing (`找不到重新整理權杖`), of the wrong type (`重新整理權杖類型無效`), or revoked (`權杖已被撤銷`, including an already used token), or `認證權杖無效：驗證失敗` ("token verification failed": invalid signature, expired, account missing or deactivated, or the password changed after it was issued); other errors return `重新整理權杖失敗` ("refresh failed") |

## GET /api/auth/me

Get the signed-in user's profile (`UserProfile`: `id`, `username`, `email`, `role`, `is_active`, `is_admin`, `created_at`, `last_login`).

## PUT /api/auth/me

Update the email; change the password with [`POST /api/auth/change-password`](#post-apiauthchange-password).

| Field | Type | Required | Description |
|---|---|---|---|
| `email` | string | No | New email, unique across users |

**Response**: `200 OK` with the updated `UserProfile`. An email already in use returns `400` (`該電子郵件已被使用`). Changing the email leaves tokens alone.

## POST /api/auth/change-password

| Field | Type | Required | Description |
|---|---|---|---|
| `current_password` | string | Yes | Current password |
| `new_password` | string | Yes | New password, same rules as registration |
| `confirm_password` | string | Yes | Must equal `new_password`, otherwise `422` |

**Response**: `200 OK` `{"message": "密碼修改成功，所有裝置都需要以新密碼重新登入", "success": true}` ("password changed; every device must sign in again with the new password"); a wrong current password returns `400` `目前的密碼錯誤`; a new password shorter than 8 or longer than 256 characters fails field validation with `422`, and a common password returns `400` `這個密碼太常見，容易被猜中，請換一個`.

After a successful change, every token issued to the account, including the access token used for this request and sessions on other devices, stops working at once; the response also clears the refresh token cookie, and the client must sign in again with the new password (see [Token model](#token-model)).

## POST /api/auth/logout

Add the access token from the `Authorization` header and the refresh token from the cookie to the revocation list (each kept until it expires), and delete the cookie.

Only the access token's signature and type are verified; its expiry, revocation, and the account's status are not checked, so you can still sign out after the access token expires: the refresh token is still revoked and the cookie still cleared (an expired access token is already invalid and is not added to the revocation list). The `Authorization` header is still required, so a cross-site form cannot trigger a logout.

**Response**: `200 OK` `{"message": "登出成功", "success": true}`

| Status | When |
|---|---|
| `401` | No `Authorization` header (`Not authenticated`), an invalid signature (`認證權杖無效：驗證失敗`), or not an access token (`權杖類型無效`, "invalid token type") |

> [!NOTE]
> The revocation list is stored in the database's `revoked_tokens` table (only each token's SHA-256 hash and expiry; expired rows are deleted whenever a new one is written), so it survives restarts and every backend process shares it. Invalidation caused by a password change is checked against `tokens_valid_after`.

## POST /api/auth/validate-token

**Response**: `200 OK` `{"message": "權杖有效", "success": true}`; an invalid token returns `401`.

## GET /api/auth/registration

Whether self-registration is open; no sign-in is needed, and the value is `ALLOW_REGISTRATION`. The frontend uses it to decide whether the login page shows the sign-up link; when registration is closed or the query fails, the sign-up page shows an explanation instead.

**Response**: `200 OK` `{"enabled": false}`