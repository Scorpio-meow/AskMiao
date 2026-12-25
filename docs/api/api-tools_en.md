# Custom API tools `/api/api-tools`

[繁體中文](api-tools.md) | [English](api-tools_en.md)

> Conventions, permission levels and the error format are in the [API reference](../api_en.md).

## Contents

- [Tool object](#tool-object)
- [POST /api/api-tools/parse-spec](#post-apiapi-toolsparse-spec)
- [POST /api/api-tools/import](#post-apiapi-toolsimport)
- [GET /api/api-tools](#get-apiapi-tools)
- [POST /api/api-tools](#post-apiapi-tools)
- [GET /api/api-tools/{tool_id}](#get-apiapi-toolstool_id)
- [PUT /api/api-tools/{tool_id}](#put-apiapi-toolstool_id)
- [PATCH /api/api-tools/{tool_id}/toggle](#patch-apiapi-toolstool_idtoggle)
- [DELETE /api/api-tools/{tool_id}](#delete-apiapi-toolstool_id)
- [POST /api/api-tools/{tool_id}/test](#post-apiapi-toolstool_idtest)
- [Arazzo workflow tools](#arazzo-workflow-tools)

Register external HTTP APIs as tools the agent can call. Enabled tools are loaded whenever tool definitions are assembled, so changes need no restart.

> Every endpoint, including reads, requires **admin** access: tools are shared by every user's agent and call external APIs with the configured credentials. Credentials are stored encrypted and shown as `••••••••` in responses. See [ADR-0004](../adr/0004-tool-admin-permissions-and-subprocess-isolation_en.md).

**Security events**: these actions write an event that records the admin:

| Event | Action | Extra content |
|---|---|---|
| `ADMIN_API_TOOL_CREATED` | Create | — |
| `ADMIN_API_TOOL_UPDATED` | Edit, enable, or disable | `changed`: names of the fields that actually changed. A `PUT` that changes nothing writes no event |
| `ADMIN_API_TOOL_DELETED` | Delete | — |
| `ADMIN_API_TOOLS_IMPORTED` | Import | Counts of new and updated tools, and their names; `credentials_cleared` when credentials were cleared |
| `ADMIN_API_TOOL_TESTED` | Test | Names of at most 50 arguments, never their values |

Beyond that, events record only the tool id, name, HTTP method, `is_enabled`, and `requires_approval`, never the URL, headers, or auth settings.

**Skill pre-approval**: when a tool is created (including by import) or deleted, or an existing tool's method, URL, or workflow changes (including by importing it again), skills whose `allowed-tools` lists that tool have their pre-approval turned off (see [Skill object](skills_en.md#skill-object)). The response's `message` ends with their names: `下列技能的免核准已關閉，確認後請重新開啟：…` ("pre-approval was turned off for these skills; check them and turn it on again").

## Tool object

| Field | Type | Description |
|---|---|---|
| `id` | integer | Tool ID |
| `name` | string | Unique name the model calls (letters, digits, and underscores, up to 64 characters); reserved names cannot be used, see "Tool names" below |
| `display_name` | string | Display name |
| `description` | string | Purpose; it affects whether the model calls the tool |
| `category` | string | Category, `custom_api` by default |
| `method` | string | HTTP method; any HTTP token works (for example OpenAPI 3.2's `QUERY` or a `PURGE` from `additionalOperations`); Arazzo workflow tools use `WORKFLOW` |
| `url` | string | Full request URL, with path parameters written as `{name}` |
| `base_url` / `path` | string | Base URL and path, combined when `url` is empty |
| `headers` | object | Fixed request headers. Responses show every header value as `••••••••` except `Accept`, `Accept-Encoding`, `Accept-Language`, `Cache-Control`, `Content-Type`, and `User-Agent` |
| `auth_type` | string | `none`, `bearer`, `api_key`, `basic`, or `oauth2_client_credentials`; other values return `422` |
| `auth_config` | object | Auth settings; see the table below. `token`, `key_value`, `password`, and `client_secret` are shown as `••••••••` in responses |
| `body_content_type` | string | Media type of the request body, such as `application/json` (default), `application/merge-patch+json`, `application/x-www-form-urlencoded`, `multipart/form-data`, `application/xml`, or `text/plain`; anything not in `type/subtype` form returns `422` |
| `parameters_schema` | object | JSON Schema of the parameters, used as the `parameters` the model sees; calls accept only the parameters declared in its `properties` |
| `request_body_schema` | object | Request body structure; when it has `properties`, it is also used to check the fields of `request_body` |
| `param_locations` | object | Where each parameter goes: `path`, `query`, `querystring`, `header`, `cookie`, or `body` |
| `param_styles` | object | How each parameter is serialized, generated from the spec on import; see "`param_styles`" below. Without it, OpenAPI defaults apply per location |
| `workflow_definition` | object | Arazzo workflow tools only: the workflows, steps, and resolved operations parsed on import; see [Arazzo workflow tools](#arazzo-workflow-tools) |
| `response_mapping` | string | Reserved, currently unused |
| `is_enabled` | boolean | Whether the tool is enabled |
| `requires_approval` | boolean | Whether the asking user must approve in the chat before the agent calls it (see [`POST /api/chat/approvals/{approval_id}`](chat_en.md#post-apichatapprovalsapproval_id)). When omitted on create or import it follows the method: `false` for `GET`, `HEAD`, and `OPTIONS`, `true` for everything else; for Arazzo workflows it depends on the steps, see [Arazzo workflow tools](#arazzo-workflow-tools) |
| `timeout` | integer | Timeout in seconds, 15 by default |
| `spec_version` | string | Source spec version: `swagger_2.0`, `openapi_3.0`, `openapi_3.1`, `openapi_3.2`, `arazzo_1.0`, `arazzo_1.1`, or `manual` for hand-made tools |
| `created_at` / `updated_at` | string | Timestamps |
| `credentials_unreadable` | boolean | Responses only: `true` when `headers` or `auth_config` cannot be decrypted with the current `TOOL_SECRETS_KEY`; the unreadable field is returned as `null` and must be entered again |

| `auth_type` | `auth_config` fields |
|---|---|
| `bearer` | `token` |
| `api_key` | `key_name` (default `X-API-Key`), `key_value`, `key_in` (`header`, `query`, or `cookie`) |
| `basic` | `username`, `password` |
| `oauth2_client_credentials` | `token_url`, `client_id`, `client_secret`, `scope`, `client_auth` (`basic` sends the client credentials with HTTP Basic, `post` puts them in the form body) |

**`param_styles`**: keyed by parameter name; each parameter has these fields:

- `name`: the name actually sent; it differs from the parameter name when the parameter was renamed to avoid a clash.
- `in`, `style`, `explode`, `allow_reserved`: the parameter's location and OpenAPI serialization settings.
- `content_type`: the parameter or body field is serialized as this media type.
- `whole`: this `request_body` replaces the whole request body.

There is also a `$body` key: `xml_root` is the XML root element name, and `additional_properties: true` is set when the request body schema allows other fields.

**Tool names**: names starting with `mcp_` and the names of these built-in tools are reserved and cannot be used by custom API tools: `search_knowledge_base`, `filter_and_count_records`, `web_search`, `web_fetch`, `activate_skill`, `read_skill_resource`, `run_skill_script`, `list_conversation_files`, `read_conversation_file`, `create_conversation_file`, `edit_conversation_file`, `delete_conversation_file`, `read_mcp_resource`, `get_mcp_prompt`, `update_plan`, `ask_user`, and `delegate_research`.

- When a spec is parsed or a tool is created manually, a reserved name gets the prefix `api_`.
- Importing a reserved name directly returns `400` (see [`POST /api/api-tools/import`](#post-apiapi-toolsimport)).
- A tool already in the database under a reserved name is not offered to the model; import or create it again.

**OAuth2 client credentials**: before the call, the backend POSTs a form with `grant_type=client_credentials` (and `scope`) to `token_url` and sends the access token as `Authorization: Bearer`.

- **Cache**: the token is cached in the backend process until 30 seconds before `expires_in` (300 seconds when there is no `expires_in`). A `401` from the API drops the cached token, fetches a new one, and retries once.
- **Token endpoint**: SSRF-validated, follows only same-origin redirects, with a 15-second timeout and a 256 KiB response limit.
- **No token obtained**: the API is not called, `status_code` is `502`, and `error` carries only an error code.
- **Redaction**: the access token and `client_secret` are replaced with `[已遮蔽]` wherever they appear in the result.

**Credential encryption and masking**: `headers` and `auth_config` are encrypted with `TOOL_SECRETS_KEY` (Fernet) before they reach the database, and at startup the backend also encrypts plaintext rows from earlier versions. For the key and what it covers, see [configuration reference: tool credential encryption](../configuration_en.md#tool-credential-encryption).

- **Reading**: responses show `••••••••` in place of secret values (empty values are not masked); a saved credential cannot be read back through the API.
- **Updating**: a `headers` or `auth_config` you send replaces the whole field, and keys whose value is still `••••••••` keep their stored value. If such a key has no stored value (including when the stored credentials cannot be decrypted), the API returns `400` `欄位 <name> 沒有已儲存的值，請輸入實際內容` ("field <name> has no stored value; enter the actual value").
- **Address changes**: stored credentials are used only for their original address. When the origin of the tool URL (scheme, host, or port) or the OAuth2 `token_url` changes, enter them again; see [updating a tool](#put-apiapi-toolstool_id).
- **Changing `TOOL_SECRETS_KEY`**: stored credentials can no longer be decrypted (`credentials_unreadable` is `true`), and the tool cannot run until they are entered again. An agent call returns an error with an error code, and the [test endpoint](#post-apiapi-toolstool_idtest) returns `400` `無法以目前的 TOOL_SECRETS_KEY 解密工具憑證，請重新輸入` ("stored tool credentials cannot be decrypted with the current TOOL_SECRETS_KEY; enter them again").

**Parameter assembly**: each parameter goes where `param_styles` (or, without it, `param_locations`) says, serialized by OpenAPI `style`/`explode`:

| Location | Default style | Supported styles and results (for `color`) |
|---|---|---|
| `path` | `simple` | `simple`: `blue,black`, objects `R,100,G,200` (`R=100,G=200` when exploded); `label`: `.blue`; `matrix`: `;color=blue`. Every value is percent-encoded (`/`, `?`, `#`, and `%` included); for rejected values see "Path parameters" below |
| `query` | `form`, `explode: true` | `form`: arrays `color=blue&color=black` (`color=blue,black` unexploded), objects `R=100&G=200`; `spaceDelimited` (`%20`), `pipeDelimited` (`%7C`), `deepObject` (`color[R]=100`); `allow_reserved` keeps `:/?@!$'()*,;[]` unencoded |
| `querystring` | — (OpenAPI 3.2) | The value is the whole query string: with `application/x-www-form-urlencoded` an object is expanded field by field, other media types are encoded as one piece; it cannot be combined with fixed query parameters in the tool URL |
| `header` | `simple` | Arrays `a,b`, objects `k,v` (`k=v` when exploded); parameters cannot set `Authorization`, `Content-Type`, `Accept`, `Cookie`, `Host`, `Content-Length`, or an admin-configured header, which returns `400` |
| `cookie` | `form`, `explode: true` | Merged with an admin-configured `Cookie` header and a `key_in: cookie` API key into one `Cookie` header (`name=value; …`); 3.2's `style: cookie` skips percent-encoding, and its values cannot contain `;`, `,`, `"`, `\`, or control characters. The name must be a valid cookie name and cannot be that of an admin-configured cookie or the API key cookie |
| `body` | — | Encoded by `body_content_type` |

- **Path parameters**: a value that is empty or has only `/`, `\`, and spaces is always rejected (`路徑參數 … 不可為空`, "path parameter … cannot be empty"), and so is one that contains `.` or `..` when split at `/` or `\` (`路徑參數 … 不可含 . 或 .. 路徑段`, "path parameter … cannot contain . or .. segments"). A placeholder after `?` in the tool URL is only percent-encoded; these two checks do not apply to it.
- **Path parameters and host**: after path parameters are substituted, the URL must keep the scheme, host, and port of the configured URL, or the request is not sent.
- **Swagger 2.0 `collectionFormat`**: `csv` maps to unexploded `form`, `ssv` to `spaceDelimited`, `pipes` to `pipeDelimited`, `tsv` to tab-separated, and `multi` to exploded `form`.
- **Parameters described with `content`**: a JSON-family `content_type` is turned into compact JSON before encoding.
- **Booleans and `null`**: booleans are always sent as `true` / `false`, and `null` query parameters are left out.
- **Parameters without a location**: they go into the body for `POST`, `PUT`, and `PATCH` and into the query string for other methods.

**Request body**: `GET`, `HEAD`, `OPTIONS`, and `TRACE` never send a body; other methods (`QUERY` and custom methods included) send one when there is a body. `body_content_type` decides the encoding:

| `body_content_type` | Encoding |
|---|---|
| JSON family (`application/json`, `*/*+json`, and so on) | Compact JSON with the declared media type |
| `application/x-www-form-urlencoded` | Arrays and objects expanded per the OpenAPI Encoding defaults (`form`, `explode: true`); a field whose `content_type` is JSON is sent as a JSON string |
| `multipart/form-data` | Arrays as repeated parts with the same name, objects as `application/json` parts |
| XML media types such as `application/xml` | Objects become XML rooted at `xml_root`; strings are sent as is |
| `text/*` and other media types | Text |

When `request_body` is marked `whole` (or is located in `body` with no `param_styles`), the `request_body` the model passes replaces the entire body, whether it is an object, array, string, or number.

**Only declared parameters**: every parameter passed by the agent or the [test endpoint](#post-apiapi-toolstool_idtest) must be listed in `parameters_schema.properties`; otherwise no request is sent and `status_code` is `400` (`工具參數無效：未宣告的參數 …`, "invalid tool parameters: undeclared parameter …").

- A tool that declares no parameters accepts none.
- `request_body` must be declared as well. When `request_body_schema` has `properties` and `additionalProperties` is not `true`, the fields of the `request_body` object must be listed there too; undeclared fields are reported as `request_body.<field>`.

**Object fields**: object values expanded into the path, query string, cookies, or form fields are checked against the declaration too:

- Fields must be listed in that parameter's schema (fields in `allOf`, `anyOf`, `oneOf`, `then`, `else`, and `dependentSchemas` included) unless the schema allows other fields (`additionalProperties`, `patternProperties`) or lists no fields at all (`工具參數無效：參數 … 有未宣告的欄位 …`, "parameter … has undeclared fields …").
- When the fields become separate names, a parameter declared as something other than an object does not accept an object (`工具參數無效：參數 … 不接受物件`, "parameter … does not accept an object").
- With `deepObject` and `explode: false` only the field names are checked; headers and parameters serialized with a media type are not checked.
- For a whole `request_body` sent as a form (`application/x-www-form-urlencoded`, `multipart/form-data`) and a whole query string in form format, the outermost level is checked by field name only as well.

**Fixed query parameters**: query parameters in the tool URL are fixed by the admin and cannot be overridden.

- When the declared or expanded name of a parameter that goes into the query string matches a fixed query parameter or a query-string API key, no request is sent and `status_code` is `400` (`工具參數無效：不可覆寫工具網址中固定的查詢參數 …`, "cannot override a fixed query parameter of the tool URL").
- These values may be keys written into the URL, so the `url` in the result always shows the values of fixed query parameters and of a query-string API key as `[已遮蔽]`; some failures return the URL without its query string.

## POST /api/api-tools/parse-spec

Parses an API description (JSON / YAML text or a document URL). Supported formats:

| Format | Versions | Imported as |
|---|---|---|
| Swagger / OpenAPI | 2.0 | One tool per operation |
| OpenAPI | 3.0.0–3.0.4, 3.1.0–3.1.2, 3.2.0–3.2.1 | One tool per operation (including `trace` from 3.0 and 3.2's `query` and `additionalOperations`) |
| Overlay | 1.0, 1.1, 1.2 | Applied to the spec before importing (see `overlays` below) |
| Arazzo | 1.0, 1.1 | One tool per workflow; see [Arazzo workflow tools](#arazzo-workflow-tools) |

Swagger 1.x, documents without a version, and OpenAPI 3.3 or later (including 4.x) return `400` with the supported versions.

| Field | Type | Required | Description |
|---|---|---|---|
| `spec_content_or_url` | string | Yes | The document text, or a URL starting with `http://` or `https://`. An Overlay with `extends` fetches the spec it points to and applies itself |
| `default_base_url` | string | No | Replaces every server URL in the spec, including path- and operation-level `servers` |
| `overlays` | array | No | Overlay documents (text or URL, at most 10), applied in order before parsing; anything that is not an Overlay returns `400` |

**Fetching and references**:

- Document URLs and external reference documents are SSRF-validated, with every hop pinned to the validated IP. Limits: 10 MB per document, 30 MB in total, a 15-second timeout, and at most 5 redirects.
- When imported by URL, external `$ref`s (such as `schemas/pet.yaml#/Pet` or a path item `$ref`) are resolved against the document location (3.2's `$self`) and downloaded, at most 20 documents. Pasted text cannot resolve relative references, which are listed in `warnings`.
- JSON Schema `$id`, `$anchor`, and `$defs` references from 3.1 on are resolved.
- URLs, `$id`, `$self`, and `$ref` are at most 2,048 characters.

**YAML**: `%TAG` declarations and aliases (`*alias`) are not allowed and return `400`; expand aliases before importing. Values such as `1:30` are read as text, `<<` is an ordinary key that merges nothing, and dates are read as ISO 8601 text.

**Parsing limits**: exceeding one returns `400` with the reason.

- Specs are parsed in a separate process, with at most 120 seconds and 1 GiB of memory per step and a result of at most 128 MiB.
- A spec may have at most 5,000 operations, and its content with references expanded is limited to about 134 million characters in total.

**Server URL**:

- `default_base_url` is used when given; otherwise the first entry of the operation-level, then path-level, then top-level `servers` (variables substituted with their `default`).
- Relative URLs are completed from `$self` or the document URL; a URL that is still relative is listed in `warnings`.
- A Swagger 2.0 spec without `host` takes the document URL's host; `https` is preferred when `schemes` lists it, and without `schemes` the document URL's scheme is used.
- An endpoint's `base_url` is the address it actually uses. When its origin differs from that of the spec's `base_url`, the endpoint's `warnings` say so (`這個 API 會呼叫 …，和整份規格的位址 … 不同`, "this API calls …, which differs from the spec's address …").

**Response**: `200 OK` with the parsed endpoints only, never the raw spec

```json
{
  "status": "success",
  "data": {
    "kind": "openapi",
    "version": "openapi_3.2",
    "spec_version": "3.2.0",
    "title": "Pet Store",
    "description": "",
    "base_url": "https://api.example.com",
    "endpoints_count": 4,
    "warnings": ["webhooks（1 個）是 API 主動呼叫外部的回呼，不會匯入成工具"],
    "endpoints": [
      {
        "name": "get_pet_by_id",
        "display_name": "Find pet",
        "description": "Find pet",
        "long_description": "",
        "method": "GET",
        "path": "/pets/{petId}",
        "base_url": "https://api.example.com",
        "full_url": "https://api.example.com/pets/{petId}",
        "has_body": false,
        "body_content_type": "application/json",
        "auth_type": "api_key",
        "auth_config": {"key_name": "X-API-Key", "key_in": "header", "key_value": ""},
        "headers": {},
        "param_locations": {"petId": "path"},
        "param_styles": {"petId": {"name": "petId", "in": "path", "style": "simple", "explode": false, "allow_reserved": false}},
        "parameters_schema": {"type": "object", "properties": {"petId": {"type": "integer"}}, "required": ["petId"]},
        "function_definition": {"type": "function", "function": {"name": "get_pet_by_id", "...": "..."}},
        "operation_id": "getPetById",
        "tags": ["pets"],
        "deprecated": false,
        "spec_version": "openapi_3.2",
        "warnings": []
      }
    ]
  }
}
```

**Names**: taken from `operationId` (lowercased, with non-alphanumerics turned into underscores); without one, built from the method and path, such as `get_pets_petid`. Duplicate names within one spec get `_2`, `_3`, and so on. A reserved name gets the prefix `api_` (see [Tool object](#tool-object)), and names longer than 64 characters are shortened.

**Parameters**:

- Path-level and operation-level parameters are merged by name plus location, with the operation level overriding the path level (`required` included).
- Same-named parameters in different locations are all kept; later ones are renamed `<name>_<location>`, and `name` in `param_styles` records the name actually sent.
- Header parameters named `Accept`, `Content-Type`, or `Authorization` are ignored, as the spec requires.
- Parameters described with `content` use the schema of the first media type and record `content_type`.
- Deprecated parameters and endpoints are marked in their descriptions.
- Parameter names may use only letters, digits, and `_`, `.`, `$`, `@`, `:`, `/`, `[`, `]`, `-`, up to 64 characters. A parameter that does not fit is named after its location instead (`path`, `query`, `header`, `cookie`, or `body`, with a suffix on duplicates), its description gets `原始名稱：…` ("original name"), and the call still sends the original name.
- Object fields whose names do not fit are left out and listed in the endpoint's `warnings` (`有 N 個欄位的名稱含空白、標點或過長，已略過：…`, "N fields were skipped because their names contain spaces or punctuation or are too long").

**Request body**:

- **Media type**: picked in this order: the JSON family (including `*/*` and `application/*`), `application/x-www-form-urlencoded`, `multipart/form-data`, `text/*`, XML, then anything else. `body_content_type` keeps the actual media type (such as `application/merge-patch+json`).
- **Objects with `properties`**: each field becomes a `body` parameter (renamed `<field>_body` when it clashes with another parameter), with the Encoding Object's `contentType`, `style`, and `explode` recorded in `param_styles`.
- **Other types**: become one `request_body` parameter.
- **OpenAPI 3.2**: `components.mediaTypes` references and the `itemSchema` of sequential media types are resolved.
- **Swagger 2.0**: `in: body` takes its media type from `consumes`; `in: formData` uses `multipart/form-data` when there is a `type: file` parameter and `consumes` otherwise.

**Schema normalization**: schemas are turned into parameter schemas every provider accepts:

| In the spec | Result |
|---|---|
| `allOf` | Fields and required lists are merged; `additionalProperties` is `false` when any part says `false` |
| `oneOf`/`anyOf` | `null` options are dropped first, and a single remaining option is used directly; for merging object options see below |
| `patternProperties`, `then`, `else`, `dependentSchemas` | Fields declared there are not listed and set `additionalProperties` to `true` instead; for the last three, an explicit `additionalProperties: false` in the schema stays `false` |
| `type` arrays | The first non-`null` type |
| `const` | A one-value `enum` |
| `prefixItems` | `items` by element type |
| `format`, numeric and length limits, `default`, `enum`, `additionalProperties` | Kept |
| `readOnly` fields | Dropped from requests |
| Keywords next to a `$ref` | Merged in from 3.1 on; 3.0 and 2.0 keep only `description` |
| Cycles on the same reference path, more than 200 references (`MAX_OPENAPI_SCHEMA_REFS`), or structures deeper than 32 levels | Replaced with a description-only object |

When all `oneOf`/`anyOf` options are objects, or the first is an object and at least two are, the fields of all object options are merged:

- Only fields that every object option requires stay required, and the description names the options.
- With a `discriminator`, that field becomes a required enum.
- The merged `additionalProperties` is `true` when any object option allows other fields or was not expanded because of the reference limit.

**Auth**: taken from the endpoint's `security` (or the top-level `security`) and `securitySchemes` (2.0's `securityDefinitions`), filling in settings only and leaving credentials empty. When several requirements are allowed, a scheme that needs no manual step is preferred; `{}` (no auth) is used only when nothing else works.

| Auth in the spec | `auth_type` | Notes |
|---|---|---|
| `apiKey` (`in` is `header`, `query`, or `cookie`) | `api_key` | `key_name`, `key_in` |
| `http` `basic`, 2.0 `basic` | `basic` | — |
| `http` `bearer` | `bearer` | — |
| `oauth2` `clientCredentials` flow, 2.0 `application` flow | `oauth2_client_credentials` | `token_url`, `scope` (the requirement's scopes), `client_auth` set to `basic` |
| `oauth2` `authorizationCode`, `implicit`, `password`, `deviceAuthorization` (2.0 `accessCode`), `openIdConnect` | `bearer` | These need user authorization, which AskMiao does not perform; `warnings` asks you to obtain an access token and enter it |
| A requirement that needs several schemes at once | The first scheme | Other API key headers or cookies go into `headers` with empty values to fill in after import; other combinations cannot be applied together and are listed in `warnings` |
| `mutualTLS`, other `http` schemes (such as `digest`) | `none` | Not supported; listed in `warnings` |

`warnings` (for the document and for each endpoint) lists what could not be imported fully, such as unresolvable references, relative server URLs, binary bodies that can only be sent as text, `webhooks`, and the auth cases above. Each list shows at most 100 entries and only counts the rest.

| Status | When |
|---|---|
| `400` | `OpenAPI 規格解析失敗: …` ("parsing the OpenAPI spec failed"): an invalid document (including YAML aliases and values JSON cannot represent, such as `NaN`), an unsupported version, a parsing limit exceeded, an invalid Overlay action, or an unreachable URL (the message can be shown to users); an SSRF rejection only states that it was blocked plus an error code, with the full reason in the server log |
| `500` | Any other unexpected exception, with an error code only |

**Overlay**: `actions` run in order, with `target` as an RFC 9535 JSONPath (filters and the `length`, `count`, `match`, `search`, and `value` functions included).

- `update`: merges into objects (same-named fields merged recursively, arrays concatenated, primitives replaced), appends to arrays, or replaces primitives.
- `remove: true`: deletes the selected nodes and wins over `update`.
- `copy` (from 1.1 on): merges the single selected source node into the targets.
- `components.actions` can be reused with `$ref`.
- Selecting nothing succeeds; mismatched kinds, mixed node kinds, or removing the whole document return `400`.
- Limits: at most 500 `actions` per Overlay; about 31.46 million characters added by all Overlays in total; the length of a JSONPath (2,000 characters), the nodes it selects, and its work are limited too. Exceeding a limit returns `400` (for example `Overlay 加入的內容超過上限`, "the content added by Overlays exceeds the limit"; `Overlay 的 JSONPath 運算量超過上限`, "the Overlays' JSONPath work exceeds the limit").

## POST /api/api-tools/import

Bulk-imports the endpoints selected from a parsed spec. Tools with the same name get the new URL, parameters, and body settings and keep their enabled state (a disabled tool is not re-enabled).

| Field | Type | Required | Description |
|---|---|---|---|
| `tools` | array | Yes | Endpoints with the parsed fields: `name`, `display_name`, `description`, `method`, `path`, `full_url` (required), plus optional `base_url`, `headers`, `auth_type`, `auth_config`, `body_content_type`, `parameters_schema`, `request_body_schema`, `param_locations`, `param_styles`, `workflow_definition`, `requires_approval` (workflows only), and `spec_version` |
| `global_base_url` | string | No | Used when an endpoint has no `base_url`; shared headers and auth apply only to endpoints with the same origin, see below |
| `global_headers` | object | No | Shared headers; an endpoint's own header of the same name wins |
| `global_auth_type` | string | No | Used when an endpoint's `auth_type` is empty or `none` |
| `global_auth_config` | object | No | Used as a whole when an endpoint's `auth_type` is empty or `none`; when the endpoint's `auth_type` equals `global_auth_type`, its non-empty values override the endpoint's `auth_config` |

**Shared headers and auth**: `global_headers`, `global_auth_type`, and `global_auth_config` apply only to tools whose URL has the same origin (scheme, host, and port) as `global_base_url`. An endpoint's own `headers` and `auth_config` always apply, and its declared auth wins.

- Without `global_base_url`, they apply only when all tools in the import share one origin.
- When `global_auth_config` has no `token_url` and the spec's `token_url` is used, it must belong to that origin too.

**Bearer token in the frontend import dialog**: it goes only into endpoints that declare no auth or declare Bearer and whose host is ticked, and is stored in each tool's own `auth_config`. By default only the spec's own server is ticked; for a workflow, every host it connects to must be ticked. For other auth types, enter credentials after import by [updating the tool](#put-apiapi-toolstool_id).

Newly imported tools get `requires_approval` from their method; Arazzo workflows use the parsed `requires_approval` (see [Tool object](#tool-object)). When an existing tool is overwritten:

- **`requires_approval`**: a tool that required approval keeps requiring it; one that did not starts requiring it when the new method or workflow needs it.
- **Same URL origin, `headers`**: stored headers are kept, and only headers this import sends with a value are added or overridden.
- **Same URL origin, `auth_config`**: the imported settings apply when this import sends a credential such as a key, the tool had no auth, or the auth type is the same and the tool has no stored credential yet; otherwise the stored auth is kept as a whole. With the same auth type, only fields with a value are overridden, and empty keys never overwrite stored credentials.
- **URL origin changes**: stored headers and auth are not sent to the new address and are replaced as a whole by what this import sends; enter the credentials it needs again.

```json
{
  "status": "success",
  "message": "成功匯入 4 個新工具，更新 1 個既有工具。",
  "imported": 4,
  "updated": 1,
  "credentials_cleared": [],
  "credentials_not_applied": [],
  "credentials_kept": []
}
```

| Field | Description |
|---|---|
| `credentials_cleared` | Names of tools whose URL origin changed and whose stored credentials were cleared; enter them again |
| `credentials_not_applied` | Names of tools the shared headers and auth were not applied to because the origin or `token_url` differs |
| `credentials_kept` | Names of tools that kept their stored auth settings, which differ from the imported ones |

When a list is not empty, `message` names those tools too, and the frontend shows them above the tool list until the notice is closed.

| Status | When |
|---|---|
| `400` | `工具名稱保留給內建工具或 MCP 工具（mcp_ 開頭），請改用其他名稱：…` ("tool name reserved for built-in or MCP tools (starting with mcp_); use another name"): a tool uses a reserved name; nothing is imported |
| `400` | `工具名稱最多 64 個字元：…` ("tool names are at most 64 characters"); nothing is imported |
| `422` | `auth_type` or `body_content_type` is not an allowed value |

## GET /api/api-tools

| Query parameter | Description |
|---|---|
| `category` | Filter by category |
| `is_enabled` | Filter by enabled state |
| `search` | Fuzzy match on `name`, `display_name`, `description`, and `url` |

**Response**: `{"status": "success", "total": 5, "tools": [tool object, ...]}`, newest ID first.

## POST /api/api-tools

Creates a tool manually. `name`, `display_name`, `description`, and `url` are required; the other fields follow the [tool object](#tool-object). `name` is normalized to letters, digits, and underscores, and a reserved name gets the prefix `api_`.

**Response**: `{"status": "success", "message": "自訂 API 工具建立成功", "tool": {...}}`

| Status | When |
|---|---|
| `400` | `已存在同名工具: <name>` ("a tool with this name already exists") |
| `400` | `工具名稱最多 64 個字元` ("tool names are at most 64 characters"): `name` is longer than 64 characters |

## GET /api/api-tools/{tool_id}

**Response**: `{"status": "success", "tool": {...}}`; `404` `找不到該自訂 API 工具` (tool not found).

## PUT /api/api-tools/{tool_id}

Send only the fields you change (`name` cannot be changed).

- Changing `method` to anything other than `GET`, `HEAD`, or `OPTIONS` without also sending `requires_approval` sets `requires_approval` to `true`.
- A `headers` or `auth_config` you send replaces the whole field; for how `••••••••` is handled, see [Tool object](#tool-object).

When the origin of the tool URL (scheme, host, or port) changes, stored credentials are not sent to the new address:

- A `headers` or `auth_config` you send that contains `••••••••` returns `400` `工具的主機或 token URL 已變更，既有憑證不會送到新的位址，請重新輸入憑證` ("the tool's host or token URL has changed; stored credentials are not sent to the new address; enter them again"), and the tool is not changed. The same applies when the `token_url` in `auth_config` changes.
- `headers` and `auth_config` that you do not send lose their credentials and keep their other settings; `message` gets `；主機已變更，原本的憑證已清除，請重新輸入` ("the host has changed and the stored credentials were cleared; enter them again"), and `credentials_cleared` lists the tool's name.

**Response**: `{"status": "success", "message": "自訂 API 工具更新成功", "credentials_cleared": [], "tool": {...}}`.

## PATCH /api/api-tools/{tool_id}/toggle

**Response**: `{"status": "success", "is_enabled": false, "message": "工具已停用"}`

## DELETE /api/api-tools/{tool_id}

**Response**: `{"status": "success", "message": "自訂 API 工具已成功刪除"}`

## POST /api/api-tools/{tool_id}/test

Send one real request with the given arguments.

**Request body**: `{"arguments": {"petId": 3}}`

```json
{
  "status": "success",
  "tool_name": "get_pet_by_id",
  "result": {
    "status_code": 200,
    "is_success": true,
    "duration_seconds": 0.42,
    "url": "https://api.example.com/pets/3",
    "data": {"id": 3, "name": "Miao"}
  }
}
```

- **`data`**: the parsed object for JSON responses, otherwise the first 4000 characters of text. Text in an unrecognized encoding is read as UTF-8.
- **Redaction**: credentials injected into this request (header values, Bearer token, API key, Basic auth) are replaced with `[已遮蔽]` ("redacted") wherever they appear in `data` or `url`; for fixed query parameters in `url`, see [Tool object](#tool-object).
- **Compression**: requests always send `Accept-Encoding: gzip, deflate` (or `identity` when the tool's headers set it); an upstream response compressed in any other way counts as a failure.
- **SSRF**: the first request and every redirect are validated again, with the connection pinned to the validated IP.
- **Redirects**: at most 5 are followed, and the body of a redirect response is never read. For `GET`, `HEAD`, and `OPTIONS`, a redirect to another origin (different scheme, host, or port) does not carry the admin-configured headers or the auth header; other methods follow only same-origin redirects, so the request body never goes to another domain.
- **Proxies**: custom API tools, the MCP HTTP transport, and `web_fetch`'s direct fetches ignore the `HTTP_PROXY` and `HTTPS_PROXY` environment variables and always connect directly.
- **Approval**: this endpoint needs none. Agent calls run the same code, but need the user's approval first when `requires_approval` is `true`.

When the backend stops the call itself, `result` has an `error` with the reason and `is_success` is `false`:

| `status_code` | When |
|---|---|
| `400` | An undeclared parameter or object field, an invalid path parameter or cookie, a host mismatch after substitution, or an attempt to override a fixed query parameter of the tool URL; the request is not sent (see [Tool object](#tool-object)) |
| `400` | `上游轉址未跟隨：…` ("the upstream redirect was not followed"): more than 5 redirects, or a redirect to another origin for a method other than `GET`, `HEAD`, and `OPTIONS` |
| `403` | Rejected by SSRF protection; `error` only states the rejection with an error code, plus `error_id`; the full reason goes to the server log only |
| `500` | Other failures, with only `error` (including an error code) and `error_id` |
| `502` | The upstream body (after decompression) exceeds 1 MiB and reading stops, or no OAuth2 access token can be obtained |
| `504` | `上游在 <timeout> 秒內沒有完成回應` ("the upstream did not finish responding within <timeout> seconds"): the whole call, including redirects and reading the response, took longer than the tool's `timeout` seconds |

For an Arazzo workflow tool, `result` is `{"status_code": 200 or 502, "is_success", "duration_seconds", "workflow", "outputs", "steps": [{"workflow", "step", "status_code", "success", "url", "error", "note"}], "error"}`; see [Arazzo workflow tools](#arazzo-workflow-tools).

- `note` appears only when the step was sent without credentials.
- With undeclared parameters or objects that do not match the declaration, no step runs, and `result` has only `status_code` (`400`), `is_success`, `duration_seconds`, and `error`.

## Arazzo workflow tools

Importing an Arazzo 1.0/1.1 document turns each workflow into one tool (named `workflow_<workflowId>`) whose parameters are the workflow `inputs` (JSON Schema 2020-12).

- **Sources**: sources in `sourceDescriptions` with `type: openapi` are downloaded and parsed by the rules of [`POST /api/api-tools/parse-spec`](#post-apiapi-toolsparse-spec) (relative URLs resolve against the Arazzo document URL).
- **Not supported**: `asyncapi` and `arazzo` sources and AsyncAPI message steps are listed in `warnings`, and steps that use them fail at run time.
- **Limits**: a document has at most 20 `sourceDescriptions`, 200 workflows, and 1,000 steps in total; more returns `400`.

**Approval**: `requires_approval` is `true` when any of these holds, and `false` otherwise:

- A step that can run uses a method other than `GET`, `HEAD`, or `OPTIONS` (nested workflows, `dependsOn`, and the workflows that success and failure actions point to included).
- There are no steps.
- A workflow or action cannot be resolved.

The approval card lists every step's method and origin, for example `Arazzo 工作流程：GET https://api.example.com、POST https://api.example.com`. Older workflow tools whose targets have no recorded origin always need approval; import them again to decide by the steps.

**Credentials**: the tool's URL and auth come from the first step that needs auth (or the first step when none does).

- `headers`, `auth_type`, and `auth_config` are sent only to steps with the same origin as the tool URL. Other steps carry no credentials, and their entries in `steps` have the `note` `這個步驟的主機和工具的憑證主機不同，未送出憑證` ("this step's host differs from the host of the tool's credentials; no credentials were sent").
- On import, `warnings` say when the steps call several hosts or use different auth.

**Execution**: steps run in order, each with the same SSRF validation, redirect rules, response limits, and credential redaction as a plain tool. Before each step the tool must still be enabled and unchanged, or the run stops (`這個工具在執行途中被停用、修改或刪除，已停止執行`, "this tool was disabled, edited, or deleted during the run; stopped").

- **Step targets**: `operationId` (optionally prefixed with `$sourceDescriptions.<source>.`), `operationPath` (`{$sourceDescriptions.<source>.url}#/paths/~1…/<method>`), or a `workflowId` in the same document (a nested workflow, at most 5 levels deep).
- **Parameters**: workflow and step `parameters` are merged (the step wins, and `$components.parameters` can be reused with an overriding `value`), matched to the operation's parameters by name and location, and serialized with their style.
- **Body**: runtime expressions and `{$…}` embeds in `requestBody.payload` are substituted, then `replacements` (JSON Pointer or JSONPath) are applied, and the payload is sent as the whole body.
- **Runtime expressions**: `$url`, `$method`, `$statusCode`, `$self`, `$request.header|query|path|body`, `$response.header|body` (with an optional `#/JSON Pointer`), `$inputs`, `$outputs`, `$steps.<id>.outputs`, `$workflows.<id>.inputs|outputs`, `$sourceDescriptions.<source>.url`, and `$components.<kind>.<name>`; Selector Objects support `jsonpath` and `jsonpointer`.
- **Run limits**: at most 50 step runs per execution (retries and `goto` included, which stops loops) and 300 seconds in total; a step's `timeout` (milliseconds) replaces the tool timeout. The data processed (about 33.5 million characters) and the work of criteria and selectors are limited too, and exceeding either fails the workflow (`工作流程處理的資料量超過上限`, "the workflow's data exceeds the limit"; `工作流程的條件與選擇器運算量超過上限`, "the work of the workflow's criteria and selectors exceeds the limit").
- **Output**: a successful run returns the workflow's `outputs`; `steps` lists the result of every step call in order, with `dependsOn` workflows run first.

**Objects from expressions**: objects that come from an expression in a step parameter or a form body are checked against the API's declaration, and a step that breaks these rules gets `status_code` `400`:

- They may not contain undeclared fields, also when a whole form body comes from an expression.
- When the fields become separate names, an object is refused if the parameter or field is not declared as an object or not declared at all.
- `deepObject`, `explode: false`, headers, and parameters serialized with a media type follow the rules in [Tool object](#tool-object).
- Not restricted: forms for which the API declares no fields or allows `additionalProperties`, and steps whose `contentType` is of another kind than the body used on import.
- Only field names that come from data are checked. Names written in the document are sent as written: in `payload`, a parameter `value`, a `replacements` `value`, the field that a JSON Pointer `target` points to, or content taken from `$components`; also for `in: querystring` parameters.
- Fields whose value is `null` are not sent and therefore not checked.
- To send an object, write its field names in the document, for example `{"customer": {"id": "$inputs.c#/id"}}`.

**Success criteria**: a step succeeds when every `successCriteria` entry holds, or on a 2xx status when there are none.

- `simple`: supports `== != < <= > >= ! && || ()` plus `[n]` and `.field`, with case-insensitive string comparison.
- `regex`: matches the first 20,000 characters of the context, with `{$…}` values inserted as plain text. At most 1,000 characters; a longer or too large expression fails the workflow. Backreferences, lookaround, atomic groups, and possessive quantifiers are not supported (the criterion does not hold, and `warnings` say so on import).
- `jsonpath`: queries the context with RFC 9535 and holds when the result is non-empty. An expression longer than 2,000 characters or one that selects too many nodes fails the workflow.
- `xpath`: not supported; never holds.

**Next actions**: the first action whose criteria hold is used, checking the step's `onSuccess`/`onFailure` first, then the workflow's `successActions`/`failureActions`. A failure with no usable action fails the workflow.

- `end`: stops.
- `goto`: jumps to a step or runs another workflow.
- `retry`: waits `retryAfter` seconds (a numeric `Retry-After` response header wins, capped at 30 seconds) and retries, at most `retryLimit` times (default 1), after which the next action is considered.