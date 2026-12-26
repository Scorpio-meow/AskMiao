# API connections `/api/llm-connections`

[繁體中文](llm-connections.md) | [English](llm-connections_en.md)

> Conventions, permission levels and the error format are in the [API reference](../api_en.md).

The account's own personal connections (sign-in required). Connection object:

| Field | Description |
|---|---|
| `id`, `name`, `provider`, `api_base`, `models` | Connection ID, name, provider (`openai`, `anthropic`, `gemini`, `foundry`, `ollama`, `vllm`, `cloudflare`, `openrouter`, `perplexity`, `groq`), API address, model list |
| `max_output_tokens` | Output token limit (used by Claude, vLLM, Cloudflare, OpenRouter, Perplexity, and Groq), `null` when unset |
| `omit_reasoning_effort` | Whether the reasoning effort is left out; only `openai` can be `true`, other providers are always `false` |
| `has_api_key` | Whether a key is stored; the key itself is never returned |
| `scope` | `personal` or `shared` |
| `created_at`, `updated_at` | When the connection was created and last updated |
| `allowed_user_ids` | Only in [Shared API connections](admin_en.md#shared-api-connections) responses; `null` means all accounts |

- **`GET /api/llm-connections/providers`**: `{"providers": [{provider, label, api_base, models, requires_api_key, uses_max_output_tokens, can_omit_reasoning_effort}]}`, used by the frontend to prefill new connections.
- **`GET /api/llm-connections`**: `{"personal": [connection objects], "shared": [shared connection objects]}`; shared connections use the shape described in [`GET /api/chat/models`](chat_en.md#get-apichatmodels).
- **`POST /api/llm-connections`**: body with `name`, `provider`, `api_base`, `api_key` (optional), `models`, `max_output_tokens` (optional), `omit_reasoning_effort` (optional, default `false`); returns `201` with the connection object.
  - Each account may have at most 20 personal connections; beyond that it returns `400` `每位使用者最多 20 個個人 API 連線，請先刪除不用的連線` ("at most 20 personal API connections per user; delete the ones you do not use first").
  - If the account is deleted while the request is processed, it returns `401` `這個帳號已不存在` ("this account no longer exists").
- **`PUT /api/llm-connections/{connection_id}`**: updates only the fields sent.
  - Setting `name`, `provider`, `api_base`, `models`, or `omit_reasoning_effort` to `null` returns `400` `這些欄位不可設為空值：<fields>` ("these fields cannot be null").
  - A missing (or `null`) `api_key` keeps the stored key; an empty string returns `422`.
  - Changing `provider` or `api_base` without a new key clears the stored key, so providers that need a key then return `400` `這個供應商需要 API 金鑰；變更供應商或 API 位址後不會沿用原本的金鑰，請重新輸入` ("this provider needs an API key; the old key is not kept after the provider or API address changes, enter it again").
  - Someone else's connection, or one deleted while the request is processed, returns `404`.
- **`DELETE /api/llm-connections/{connection_id}`**: deletes the connection and its key.
- **`POST /api/llm-connections/{connection_id}/test`**: body `{"model_name": "gpt-6-sol"}`; sends one short message with that model.
  - Returns `{"ok": true, "reply": "OK"}`, or `{"ok": false, "error": "reason"}` (still status `200`) when it fails.
  - A connection that does not exist or that the caller may not test returns `404` `找不到這個 API 連線` ("connection not found"); a `model_name` missing from the connection's model list returns `400` `這個 API 連線沒有提供此模型` ("model not offered by this connection").
  - A vLLM connection also sends one test tool to check that the server has tool calling turned on; Cloudflare, OpenRouter, Perplexity, and Groq connections send the same tool.
- **`POST /api/llm-connections/discover-models`**: body with `provider` and `api_base`, plus `api_key` or `connection_id`. Returns `{"models": [...]}` (sorted, at most 500), or `400` with the reason.
  - `connection_id` reuses that connection's stored key only when both `provider` and `api_base` match the connection, and otherwise queries without a key. Owner only for personal connections, admins only for shared ones; a connection that does not exist or is not permitted returns `404` `找不到這個 API 連線`.
  - It queries the OpenAI-compatible `{api_base}/models` (for OpenRouter, only models with tool calling), Gemini's `/v1beta/openai/models`, Claude's Models API, Ollama's `/api/tags`, or Cloudflare's `/ai/models/search`; Foundry cannot list deployments and returns `400`.
  - A member's query can likewise only reach public addresses. The timeout is `LLM_TAGS_TIMEOUT`.

Each account may run at most 2 tests and model queries at once in total; beyond that the response is `429` `每位使用者最多同時進行 2 個連線測試或模型查詢，請等待目前的完成` ("at most 2 connection tests or model queries at a time per user; wait for the current ones to finish"). Each one takes at most `LLM_TIMEOUT` in total.

Saving checks the following and returns `400` with the reason when one fails; malformed fields return `422`:

- Providers other than `openai`, `ollama`, and `vllm` have a key.
- Claude deployments on Foundry have `max_output_tokens` and use a `*.services.ai.azure.com` endpoint.
- Cloudflare connections have `max_output_tokens`, and their `api_base` is `https://api.cloudflare.com/client/v4/accounts/<account ID>/ai/v1`.
- Groq connections have `max_output_tokens`.
- A member's `api_base` resolves to a public address.