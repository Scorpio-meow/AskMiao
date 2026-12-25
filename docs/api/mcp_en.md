# MCP servers `/api/mcp`

[繁體中文](mcp.md) | [English](mcp_en.md)

> Conventions, permission levels and the error format are in the [API reference](../api_en.md).

## Contents

- [Server object](#server-object)
- [GET /api/mcp/presets](#get-apimcppresets)
- [GET /api/mcp/servers](#get-apimcpservers)
- [POST /api/mcp/servers](#post-apimcpservers)
- [GET /api/mcp/servers/{server_id}](#get-apimcpserversserver_id)
- [PUT /api/mcp/servers/{server_id}](#put-apimcpserversserver_id)
- [DELETE /api/mcp/servers/{server_id}](#delete-apimcpserversserver_id)
- [POST /api/mcp/servers/{server_id}/discover](#post-apimcpserversserver_iddiscover)
- [PATCH /api/mcp/servers/{server_id}/toggle](#patch-apimcpserversserver_idtoggle)
- [POST /api/mcp/servers/{server_id}/tools/{tool_name}/test](#post-apimcpserversserver_idtoolstool_nametest)
- [POST /api/mcp/servers/{server_id}/oauth/start](#post-apimcpserversserver_idoauthstart)
- [GET /api/mcp/oauth/callback](#get-apimcpoauthcallback)
- [DELETE /api/mcp/servers/{server_id}/oauth](#delete-apimcpserversserver_idoauth)
- [GET /api/mcp/oauth/client-metadata.json](#get-apimcpoauthclient-metadatajson)

Manage Model Context Protocol servers. The client speaks MCP `2026-07-28` first: every JSON-RPC request carries `io.modelcontextprotocol/protocolVersion`, `io.modelcontextprotocol/clientInfo` (`AskMiao-MCP-Client` with the backend version), and `io.modelcontextprotocol/clientCapabilities` (an empty object; elicitation, sampling, and roots are not supported) in `_meta`, `server/discover` returns the server's supported versions and capabilities, and then `tools/list` (all pages are read by following `nextCursor`, at most 50) and `tools/call` follow; when the server declares `resources` or `prompts`, `resources/list` and `prompts/list` are read with the same paging, and `resources/read` and `prompts/get` use them. Servers that only support the `initialize` handshake (`2025-11-25`, `2025-06-18`, `2025-03-26`, `2024-11-05`) are handled with the handshake automatically (see "Protocol era detection" below). A response whose `resultType` is `input_required` counts as a failed call.

> Every endpoint in this module except the OAuth callback ([`GET /api/mcp/oauth/callback`](#get-apimcpoauthcallback)) and the Client ID Metadata Document ([`GET /api/mcp/oauth/client-metadata.json`](#get-apimcpoauthclient-metadatajson)), including reads, requires **admin** access: `stdio` servers run the configured command on the host, and server settings include credentials such as environment variables and headers (stored encrypted and shown as `••••••••` in responses).

Creating, editing, enabling or disabling and deleting servers, and clearing OAuth authorization, write a security event that records the admin: `ADMIN_MCP_SERVER_CREATED`, `ADMIN_MCP_SERVER_UPDATED` (`changed` lists the names of the fields that actually changed; toggling also writes this event), `ADMIN_MCP_SERVER_DELETED` and `ADMIN_MCP_OAUTH_REVOKED`. Rediscovering writes `ADMIN_MCP_TOOLS_DISCOVERED` (whether it succeeded, the number of tools, the names of added, removed and changed tools, whether resources or prompts changed, and whether approval was turned back on); the first discovery when a server is added is not written separately. Testing a tool writes `ADMIN_MCP_TOOL_TESTED` (the names of the tool and of at most 50 arguments), starting authorization writes `ADMIN_MCP_OAUTH_STARTED` (the authorization server's issuer), and completing it writes `ADMIN_MCP_OAUTH_AUTHORIZED`. Apart from these, events record only the server id, name, transport, `is_enabled` and `requires_approval`, never the command arguments, URL, environment variables, headers, tool arguments or OAuth settings; a `PUT` that changes nothing writes no event.

## Server object

| Field | Type | Description |
|---|---|---|
| `id` | integer | Server ID |
| `name` | string | Unique name (lowercased on creation), used in tool names `mcp_<name>_<tool>` (see [`GET /api/chat/tools`](chat_en.md#get-apichattools) for the naming rules) |
| `display_name` / `description` | string | Display name and description |
| `transport_type` | string | `stdio`, or `http` / `sse` (both try Streamable HTTP first: JSON-RPC over POST with `Accept: application/json, text/event-stream`, accepting a JSON or SSE response; modern servers use no session, and sessions with legacy servers and the legacy HTTP+SSE transport are covered under "Protocol era detection" below) |
| `command` / `args` | string / array | Command and arguments for `stdio` |
| `env_vars` | object | Extra environment variables for the `stdio` subprocess; all are treated as credentials, so every value is shown as `••••••••` in responses |
| `url` / `headers` | string / object | Server URL and request headers for HTTP; `headers` are masked like a custom API tool's |
| `is_enabled` | boolean | Whether it is enabled; disabled servers do not provide tools to the agent |
| `requires_approval` | boolean | Whether the asking user must approve in the chat before the agent calls this server's tools (see [`POST /api/chat/approvals/{approval_id}`](chat_en.md#post-apichatapprovalsapproval_id)); `true` when omitted on create, and admins can turn it off per server; it goes back to `true` when a rediscovery finds added or changed items (see [`POST /api/mcp/servers/{server_id}/discover`](#post-apimcpserversserver_iddiscover)) |
| `status` | string | `connected`, `disconnected`, or `error` |
| `last_error` | string | Why the latest discovery failed |
| `discovered_tools` | array | Cached tools from the latest discovery (the full definitions the server returned, including `title`, `inputSchema`, `outputSchema`, and `annotations`); tools that break the rules or exceed the limits are skipped, see [`POST /api/mcp/servers/{server_id}/discover`](#post-apimcpserversserver_iddiscover) |
| `discovered_resources` | array | Resources from the latest discovery (`uri`, `name`, `description`, `mimeType`), at most 200; items without a `uri` or with a `uri` longer than 2,048 characters are skipped |
| `discovered_prompts` | array | Prompts from the latest discovery (`name`, `description`, `arguments`), at most 200; prompts and arguments whose names do not match `[A-Za-z0-9_.-]{1,128}` are skipped |
| `protocol_version` | string | The MCP protocol version negotiated by the latest discovery (such as `2026-07-28`, or a legacy `2025-06-18`); tool calls reuse it and renegotiate automatically when it no longer works. Cleared when the transport, command, arguments, or URL change |
| `oauth_authorized` | boolean | Responses only: whether OAuth tokens are stored (see [`POST /api/mcp/servers/{server_id}/oauth/start`](#post-apimcpserversserver_idoauthstart)) |
| `oauth_client` | object | The admin-entered OAuth client (`client_id`, `client_secret`, `scope`, `client_issuer`), with `client_secret` shown as `••••••••`; `null` when none was entered (or dynamic registration is used). `client_issuer` is the issuer URL of the authorization server that issued this client, entered by an admin who has checked it; an empty string means it is not confirmed yet, and authorization cannot start |
| `timeout` | integer | Connect and call timeout in seconds, 30 by default |
| `created_at` / `updated_at` | string | Timestamps |
| `credentials_unreadable` | boolean | Responses only: `true` when `env_vars`, `headers`, or the OAuth settings cannot be decrypted with the current `TOOL_SECRETS_KEY`; the unreadable field is returned as `null` and must be entered again |

Resource and prompt descriptions are truncated to 500 characters; the lists are empty when the server does not declare the capability or reports that it does not support the list method (`-32601`), and keep their previous content when listing fails for any other reason. The agent uses them through `read_mcp_resource` and `get_mcp_prompt` (see [`GET /api/chat/tools`](chat_en.md#get-apichattools)): the tool descriptions list each server's items, at most 8,000 characters in total (`MAX_MCP_CATALOG_CHARS`), and servers that do not fit are left out with a warning in the log; only listed `uri` values and prompt names are accepted, and anything else is refused without contacting the server. Results are wrapped as untrusted like MCP tool results, and approval follows the server's `requires_approval`.

`env_vars` and `headers` are encrypted, masked, and updated like [custom API tool credentials](api-tools_en.md#tool-object): on update, keys whose value is still `••••••••` keep their stored value, and a masked key with no stored value returns `400`. While the credentials cannot be decrypted, the server cannot be connected to and its tools cannot be called until they are entered again; the discover and tool test endpoints return `400` `無法以目前的 TOOL_SECRETS_KEY 解密工具憑證，請重新輸入`.

**The `stdio` subprocess environment** inherits only essential system variables, plus `env_vars`: `APPDATA`, `HOMEDRIVE`, `HOMEPATH`, `LOCALAPPDATA`, `PATH`, `PATHEXT`, `PROCESSOR_ARCHITECTURE`, `SYSTEMDRIVE`, `SYSTEMROOT`, `TEMP`, `USERNAME`, and `USERPROFILE` on Windows; `HOME`, `LOGNAME`, `PATH`, `SHELL`, `TERM`, and `USER` elsewhere. Settings from the backend `.env` are never passed on.

**`stdio` subprocess lifetime**: each subprocess runs in its own process group (a new process group on Windows, a new session elsewhere), and closing it terminates the whole tree, including grandchildren started by `npx` or `uvx` (`taskkill /T /F` on Windows; `SIGTERM`, then `SIGKILL`, to the group elsewhere). Every discovery or tool call starts a subprocess; at most 4 run at once and the rest wait, failing once they have waited the server's `timeout` seconds. Each subprocess runs in a fresh, empty temporary directory that is deleted afterwards, so relative paths do not reach `.env` or `keys/` in the backend directory; it still runs under the backend's system account and can read any file that account can. stderr is drained continuously and goes only to the server log, and a single JSON-RPC message line may be at most 4 MiB.

**HTTP servers** are SSRF-validated on every request and redirect, with the connection pinned to the validated IP, so servers on loopback or intranet addresses are rejected; use `stdio` for local MCP servers. The backend follows redirects itself, only within the same origin (same scheme, host, and port), at most 5, and never reads the body of a redirect response; a redirect to another origin aborts the request, so admin-configured headers and the JSON-RPC body never go to another domain. Each JSON-RPC request, redirects included, has an overall deadline of the server's `timeout` seconds. One response may be at most 4 MiB, and error messages no longer include the peer's response body.

**Protocol era detection**: `stdio` probes with `server/discover` first; a `DiscoverResult` selects `2026-07-28`, an `UnsupportedProtocolVersionError` (`-32022`) selects a version from the server's list that AskMiao also supports, and any other error or no reply within 5 seconds falls back to the `initialize` handshake. HTTP first POSTs a modern `server/discover`; every request carries `MCP-Protocol-Version` and `Mcp-Method`, `tools/call`, `resources/read`, and `prompts/get` also carry `Mcp-Name` (encoded as `=?base64?…?=` when it has non-ASCII or control characters or leading or trailing whitespace), parameters marked `x-mcp-header` in the tool's `inputSchema` are mirrored as `Mcp-Param-{name}`, and a `HeaderMismatch` (`-32020`) reply re-reads the tool list and retries once; a `400`, `404`, or `405` whose body is not a modern JSON-RPC error falls back to `initialize` (with an `Mcp-Session-Id` session, re-initialized once on `404`, and ended with `DELETE`). When `initialize` also returns `400`, `404`, or `405`, the client opens a legacy HTTP+SSE stream with GET (`Accept: text/event-stream`), waits for the server's `endpoint` event, then POSTs JSON-RPC to that address and reads the responses from the SSE stream. The `endpoint` must be on the same origin as the SSE URL, or the connection is rejected; at most 4 MiB is read from the whole stream. The `protocolVersion` a server reports must be 1 to 32 letters, digits, `.`, or `-`; anything else counts as incompatible and ends the connection.

**OAuth tokens**: for an authorized server (see [`POST /api/mcp/servers/{server_id}/oauth/start`](#post-apimcpserversserver_idoauthstart)), HTTP requests carry `Authorization: Bearer <access token>`; within 60 seconds of expiry, or once when connecting gets `401`, the token is refreshed with the refresh token (sending `resource`). When discovery gets `401`, `last_error` says the server requires OAuth authorization; a `403` whose `WWW-Authenticate` says `error="insufficient_scope"` records its `scope`, `last_error` asks for re-authorization to get the extra permissions, and the next authorization requests them as well. A `WWW-Authenticate` header longer than 4,096 characters is not read.

## GET /api/mcp/presets

The built-in presets: `mcp_time` (time and time zones, an inline Python script) and `mcp_filesystem` (`npx -y @modelcontextprotocol/server-filesystem@2026.8.31 <absolute path of backend/mcp_filesystem_sandbox>`). The filesystem preset pins the package version and exposes only its dedicated sandbox directory (kept apart from `DATA_DIR`, which holds index metadata); calling this endpoint creates the directory. There is no web-fetch preset: outbound connections from a `stdio` subprocess are not bound by `web_fetch`'s SSRF checks, domain allowlist, or URL provenance rule.

**Response**: `{"status": "success", "presets": [...]}`

## GET /api/mcp/servers

**Query parameter**: `is_enabled` (optional). **Response**: `{"status": "success", "total": 2, "servers": [server object, ...]}`, newest ID first.

## POST /api/mcp/servers

Add a server; it connects and discovers tools right away.

| Field | Type | Required | Default |
|---|---|---|---|
| `name` | string | Yes | — |
| `display_name` | string | Yes | — |
| `description` | string | No | `null` |
| `transport_type` | string | No | `stdio` |
| `command` / `args` / `env_vars` | string / array / object | `command` for `stdio` | `null` |
| `url` / `headers` | string / object | `url` for HTTP | `null` |
| `is_enabled` | boolean | No | `true` |
| `requires_approval` | boolean | No | `true` |
| `timeout` | integer | No | `30` |
| `oauth_client` | object | No (used for HTTP) | `null`; `client_id`, `client_secret`, `scope`, `client_issuer`. `client_id` is required when the authorization server does not support dynamic registration, and with a `client_id`, `client_issuer` is required before authorization can start |

**Response**: `{"status": "success", "message": "MCP 伺服器建立成功", "server": {...}}`. If discovery fails, the server is still created with `status` `error`, and `last_error` records only an error code; an SSRF rejection also says the SSRF guard rejected it, and its full reason likewise goes only to the server log. When discovery succeeds but tools were skipped, a list could not be read, a skill's pre-approval was turned off, or the tool definitions exceed their total limit, `message` says so at the end (see [`POST /api/mcp/servers/{server_id}/discover`](#post-apimcpserversserver_iddiscover) for the texts), and the frontend shows it above the server list.

| Status | When |
|---|---|
| `400` | `已存在同名 MCP 伺服器: <name>` ("an MCP server with this name already exists") |
| `409` | `MCP 伺服器的設定在處理期間已被變更或刪除，這次的結果沒有儲存，請重新整理清單後再試` ("the MCP server's settings were changed or it was deleted during processing; this result was not saved; refresh the list and try again"): the server was created, but its connection settings changed or it was deleted during discovery, so the discovery result was not saved |

## GET /api/mcp/servers/{server_id}

**Response**: `{"status": "success", "server": {...}}`; `404` `找不到該 MCP 伺服器` (server not found).

## PUT /api/mcp/servers/{server_id}

Send only the fields you change (`name` cannot be changed). An `env_vars` or `headers` you send replaces the whole field; keys whose value is `••••••••` keep their stored value, and a masked key with no stored value returns `400`. Updating does not rediscover tools; call [`POST /api/mcp/servers/{server_id}/discover`](#post-apimcpserversserver_iddiscover) afterwards.

- Changing `transport_type`, `command`, `args`, or `url` empties `discovered_tools`, `discovered_resources`, `discovered_prompts`, `protocol_version`, and `last_error` and sets `status` to `disconnected`; until the server is rediscovered, its tools are not offered to the agent.
- When the protocol, host, or port of `url` changes, stored `headers` credentials are not sent to the new host: without `headers` in the request, the credentials among them are cleared and `message` lists the cleared headers; `headers` that contain `••••••••` return `400` and must be entered again.
- The `client_secret` in `oauth_client` can likewise stay `••••••••`. When `client_issuer` is not sent, it keeps its value if `client_id` is unchanged and is emptied if `client_id` changes, so it must be entered again. An empty `client_id` removes the admin-entered client; when the stored OAuth settings cannot be decrypted, it also clears them and the authorization.
- Changing `url` or any field of `oauth_client` clears the stored OAuth tokens and invalidates authorizations in progress; sending the same client keeps them.

**Response**: `{"status": "success", "message": "MCP 伺服器設定更新成功", "server": {...}}`; when headers were cleared, their names follow in `message`.

## DELETE /api/mcp/servers/{server_id}

**Response**: `{"status": "success", "message": "MCP 伺服器已成功刪除"}`. OAuth authorizations in progress for this server are invalidated too.

## POST /api/mcp/servers/{server_id}/discover

Reconnect and rediscover tools, resources, and prompts; the results are written to `discovered_tools`, `discovered_resources`, and `discovered_prompts`, and the negotiated protocol version to `protocol_version`.

These tools are skipped: they appear neither in `tools` nor among the tools offered to the agent; `message` gives the number skipped, and the server log lists the reasons for the first 5:

- The name does not match `[A-Za-z0-9_.-]{1,128}` or is the same as an earlier tool's (resources by `uri` and prompts by `name` likewise keep only the first).
- `inputSchema` has a `$ref` outside the tool definition (schemas are never downloaded from the network), or `x-mcp-header` breaks the rules on the HTTP transport.
- A parameter name uses characters other than letters, digits, and `_`, `.`, `$`, `@`, `:`, `/`, `[`, `]`, `-`, or is longer than 64 characters.
- The tool definition is longer than 32,000 characters, or its parameters exceed 120,000 characters once `$ref`s are expanded.
- Tools beyond 128 per server or beyond about 1.05 million characters of definitions in total (about 8.39 million once `$ref`s are expanded).

Each list is read up to 50 pages, about 4.2 million characters, and 300 seconds; a tool list that exceeds any of these limits fails the discovery, while resource and prompt lists keep their previous content.

```json
{
  "status": "success",
  "message": "成功連線並探索到 1 項 MCP 工具、0 項 resource、0 項 prompt",
  "tools_count": 1,
  "tools": [{"name": "get_current_time", "title": "查詢目前時間", "description": "查詢指定時區或城市的目前精確時間", "inputSchema": {"type": "object", "properties": {"timezone": {"type": "string"}}, "additionalProperties": false}, "annotations": {"readOnlyHint": true, "destructiveHint": false, "idempotentHint": true, "openWorldHint": false}}],
  "resources": [],
  "prompts": [],
  "init_info": {"protocolVersion": "2026-07-28", "capabilities": {"tools": {}}, "serverInfo": {"name": "mcp-time-server", "version": "1.1"}, "supportedVersions": ["2026-07-28", "2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]},
  "tool_changes": {"added": [], "removed": [], "changed": []},
  "resource_changes": {"added": [], "removed": [], "changed": []},
  "prompt_changes": {"added": [], "removed": [], "changed": []},
  "approval_reset": false,
  "server": {...}
}
```

**Differences from the previous discovery**: in `tool_changes`, `resource_changes`, and `prompt_changes`, `added` and `removed` are lists of names (`uri` for resources), and each item of `changed` is `{name, before, after}` (`uri` for resources), where `before` and `after` hold only the fields that changed. The compared fields are `title`, `description`, and `inputSchema` for tools, `name` and `description` for resources, and `description` and `arguments` for prompts. The first discovery lists no differences; after a change of the connection settings has emptied the lists, the next discovery lists every item as added.

**Approval**: when a server with `requires_approval` `false` has any added or changed item, `requires_approval` goes back to `true` and `approval_reset` is `true`; after checking the changes, turn it off again with [`PUT /api/mcp/servers/{server_id}`](#put-apimcpserversserver_id). Skills whose `allowed-tools` lists an added or changed tool have their pre-approval turned off (see [Skill object](skills_en.md#skill-object)). The frontend lists the differences item by item above the server list.

`message` gets these additions when they apply:

| Addition | When |
|---|---|
| `；另有 N 項工具因超過上限或定義不合規則而略過` ("N more tools were skipped because they exceed the limits or their definitions break the rules") | Tools were skipped |
| `；這次沒有取得 resource、prompt 清單，這部分維持原樣` ("the resource and prompt lists could not be read this time and stay as they were") | Reading a list failed; only the failed kinds are named |
| `；與上次相比，工具新增 A 項、移除 B 項、修改 C 項` ("compared with last time, A tools added, B removed, C changed") | The content differs from last time; resources and prompts are listed in the same form |
| `，這台伺服器已恢復為呼叫前需要核准` ("this server needs approval before calls again") | `approval_reset` is `true` |
| `；下列技能的免核准已關閉，確認後請重新開啟：…` ("pre-approval was turned off for these skills; check them and turn it on again") | A skill's pre-approval was turned off |
| `；所有伺服器的工具定義合計超過上限，以下工具不會提供給模型：「…」N 項` ("the tool definitions of all servers exceed the total limit; these tools are not offered to the model") | The definitions of enabled MCP tools exceed 120,000 characters in total |

| Status | When |
|---|---|
| `400` | Connecting or discovery failed, with only an error code in `detail` (it also says so when the SSRF guard rejected the connection); the server's `status` becomes `error`, and `last_error` records the same text, or explains how to authorize when OAuth authorization or extra OAuth permissions are needed |
| `409` | `MCP 伺服器的設定在處理期間已被變更或刪除，這次的結果沒有儲存，請重新整理清單後再試` ("the MCP server's settings were changed or it was deleted during processing; this result was not saved; refresh the list and try again") |

## PATCH /api/mcp/servers/{server_id}/toggle

**Response**: `{"status": "success", "is_enabled": false, "message": "MCP 伺服器已停用"}`

## POST /api/mcp/servers/{server_id}/tools/{tool_name}/test

Call a tool once (`tools/call`). `tool_name` is the tool's original name on the MCP server.

**Request body**: `{"arguments": {"timezone": "Asia/Taipei"}}`

```json
{
  "status": "success",
  "server_name": "mcp_time",
  "tool_name": "get_current_time",
  "result": {
    "is_success": true,
    "duration_seconds": 0.35,
    "content": [{"type": "text", "text": "目前時間: 2026-09-25 10:00:00 CST"}]
  }
}
```

A failed call returns `result` as `{"is_success": false, "duration_seconds": ..., "error": "伺服器內部錯誤，請聯絡系統管理員並提供錯誤代碼（錯誤代碼：…）", "error_id": "…"}` ("internal server error; contact the administrator with the error code"); the full reason (such as the subprocess's stderr, a JSON-RPC error, or an SSRF rejection reason) goes only to the server log. The agent gets the same result when an MCP tool call fails.

Before `content` reaches the model, binary data in images, audio, and embedded resources is replaced with `"omitted": "二進位內容不提供給模型"` ("binary content is not given to the model"), and a `resource_link` keeps only `uri`, `name`, `title`, `description`, and `mimeType`. A tool's `structuredContent` also appears in `result`, and a JSON text block identical to it is dropped from `content`; `outputSchema` is not validated.

## POST /api/mcp/servers/{server_id}/oauth/start

Starts the authorization code flow of the MCP authorization specification (`2026-07-28`) for an HTTP / SSE server; no request body. `stdio` servers or servers without a `url` return `400`. The redirect address must be HTTPS or localhost, or the request returns `400`.

1. Sends `server/discover` without a token and reads `resource_metadata` and `scope` from the `WWW-Authenticate` header of the `401` response; without `resource_metadata`, tries `/.well-known/oauth-protected-resource<path>` and then `/.well-known/oauth-protected-resource`.
2. Reads the authorization server metadata (RFC 8414 `/.well-known/oauth-authorization-server`, falling back to the OpenID Connect locations); without protected resource metadata, the MCP server's origin is treated as the authorization server. The protected resource's `resource` must have the same origin as the MCP server's URL and cover its path. The authorization server metadata's `issuer` must be identical to the issuer used to build the URL, `code_challenge_methods_supported` must exist and include `S256`, and the authorization, token, and registration endpoints must be HTTPS (loopback excepted); otherwise the metadata is rejected.
3. Uses the admin-entered client in `oauth_client` first, but only when the `issuer` found in step 2 is identical to `client_issuer`, and returns `400` otherwise; when the authorization server declares `client_id_metadata_document_supported` and AskMiao is served over HTTPS, the URL of the Client ID Metadata Document ([`GET /api/mcp/oauth/client-metadata.json`](#get-apimcpoauthclient-metadatajson)) becomes the `client_id`; only then dynamic registration (RFC 7591, a public client with `token_endpoint_auth_method` `none`, and `application_type` `native` when the redirect address is localhost or `web` otherwise). A registered client is bound to the authorization server (`issuer`) that issued it, so a changed authorization server registers again.
4. Creates PKCE (S256) and a single-use `state`, records the expected `issuer`, and returns the authorization URL, which carries `resource` (RFC 8707) and `scope`: the admin-entered scope, else the scope last requested from the same authorization server, else the `scope` from step 1's `WWW-Authenticate`, and last `scopes_supported`; scopes recorded from an `insufficient_scope` reply are added.

**Response**: `{"status": "success", "issuer": "https://auth.example.com", "authorization_url": "https://auth.example.com/authorize?..."}`; the admin opens the URL in the browser. The frontend first shows `issuer` and the host of the authorization page, and opens it only after the admin clicks 「前往授權」 ("go to authorization"). With dynamic registration or a Client ID Metadata Document there is no issuer confirmed in advance, so check that it is an authorization service you know before giving consent. Stored tokens stay valid until this authorization completes.

| Status | When |
|---|---|
| `400` | `只有 HTTP / SSE 傳輸的 MCP 伺服器可以使用 OAuth 授權` ("only MCP servers on the HTTP / SSE transports can use OAuth authorization") |
| `400` | `MCP 伺服器的 OAuth 中繼資料屬於另一個資源，已拒絕（resource：…）` ("the MCP server's OAuth metadata belongs to another resource; rejected") |
| `400` | `MCP 伺服器指定的授權伺服器與設定中確認過的不同，或尚未確認（發行者 …、授權端點 …、權杖端點 …）。請先確認它就是核發這組 OAuth client_id 的服務，再把發行者填入 MCP 伺服器設定的 OAuth 授權伺服器欄位` ("the authorization server the MCP server names differs from the one confirmed in the settings, or is not confirmed yet; check that it issued this OAuth client_id, then enter its issuer in the OAuth authorization server field of the MCP server settings"): `client_issuer` is empty or differs from the `issuer` that was found |
| `400` | The redirect address is neither HTTPS nor localhost; the authorization server supports neither Client ID Metadata Documents nor dynamic registration and no `client_id` was entered: `授權伺服器不支援 Client ID Metadata Document 或動態註冊，請在 MCP 伺服器設定中填入 OAuth client_id` ("the authorization server supports neither Client ID Metadata Documents nor dynamic registration; enter an OAuth client_id in the MCP server settings"); metadata that fails the checks above, a URL rejected by the SSRF guard, or any other discovery failure (error code only) |
| `404` | `找不到該 MCP 伺服器` (server not found) |
| `409` | `MCP 伺服器的設定在處理期間已被變更或刪除，這次的結果沒有儲存，請重新整理清單後再試` ("the MCP server's settings were changed or it was deleted during processing; this result was not saved; refresh the list and try again") |

The `redirect_uri` the authorization server sends the browser back to is `/api/mcp/oauth/callback`, built by the backend from this request's URL; behind a reverse proxy, the proxy must pass the scheme and host the client sees to the backend, or the redirect address will be wrong (deployments that use `deploy/` set `FRONT_PROXY_IP`; see the [deployment guide](../deployment_en.md)). OAuth endpoint requests are SSRF-validated, follow only same-origin redirects, and have a 15-second timeout and a 256 KiB response limit.

## GET /api/mcp/oauth/callback

**Public**: where the authorization server sends the browser back. It needs no access token; the single-use `state` from [`POST /api/mcp/servers/{server_id}/oauth/start`](#post-apimcpserversserver_idoauthstart) identifies the admin who started the authorization and the server. `state` is valid for 10 minutes and only once; it lives in the backend process's memory and is lost on restart, and with multiple workers the callback must reach the same process that created the `state` (for example with sticky routing).

**Query parameters**: `state` and `code` (or the `error` returned by the authorization server), plus `iss`. The backend first checks `iss` per RFC 9207: when the authorization server declares `authorization_response_iss_parameter_supported`, `iss` is required, and a present `iss` is always compared character for character with the recorded `issuer`; a mismatch returns an HTML page with `400`, exchanges nothing, and shows none of the authorization server's error details. It then exchanges `code` for tokens with `code_verifier`, `redirect_uri`, and `resource`, stores them encrypted, writes the security event `ADMIN_MCP_OAUTH_AUTHORIZED`, and returns a short HTML page (`200`). Call [`POST /api/mcp/servers/{server_id}/discover`](#post-apimcpserversserver_iddiscover) afterwards to rediscover.

These cases return an HTML page with `400` and store no tokens:

| Page text | When |
|---|---|
| `授權連結無效或已過期，請回到 AskMiao 重新按「OAuth 授權」。` ("the authorization link is invalid or has expired; go back to AskMiao and click OAuth authorization again") | `state` is invalid, expired, or already used; it is also invalidated when the server's URL or OAuth settings change, the authorization is cleared, or the server is deleted |
| `授權回應的發行者與預期的授權伺服器不符，已拒絕這次授權。` ("the issuer of the authorization response is not the expected authorization server; rejected") | `iss` does not match |
| `授權伺服器沒有核發授權碼，請回到 AskMiao 重新授權。` ("the authorization server issued no authorization code; authorize again from AskMiao") | There is no `code`, or the authorization server returned `error` |
| `發起授權的管理員權限或 MCP 伺服器的設定已變更，已拒絕這次授權。請回到 AskMiao 重新按「OAuth 授權」。` ("the admin rights of the user who started this authorization or the MCP server's settings have changed; rejected") | The account that started the authorization was deleted, deactivated, is no longer an admin, or changed its password, or the server's URL or OAuth settings changed |
| `無法換取存取權杖（錯誤代碼：…）。` ("the access token could not be obtained") | Exchanging the code with the authorization server failed |

## DELETE /api/mcp/servers/{server_id}/oauth

Clears the stored OAuth tokens and the extra scopes recorded while connecting, and keeps the OAuth client settings; authorizations in progress are invalidated too. **Response**: `{"status": "success", "message": "已清除 OAuth 授權", "server": {...}}`

## GET /api/mcp/oauth/client-metadata.json

**Public**: AskMiao's OAuth Client ID Metadata Document. Its URL is the `client_id` itself, and authorization servers fetch it for the client details: `client_id`, `client_name` (`AskMiao`), `redirect_uris` (`/api/mcp/oauth/callback` built from this request), `grant_types` (`authorization_code`, `refresh_token`), `response_types` (`code`), `token_endpoint_auth_method` (`none`), and `application_type`. It is used only when AskMiao is served over HTTPS and the authorization server declares support; behind a reverse proxy, the proxy must pass the scheme and host the client sees to the backend so the URL matches the `client_id`.