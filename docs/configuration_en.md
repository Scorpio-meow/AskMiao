# AskMiao Configuration Reference

[繁體中文](configuration.md) | [English](configuration_en.md)

> The default and actual effect of every setting in the backend `backend/.env` and the frontend `frontend/.env`. The source of truth is `Settings` in `backend/app/core/config.py`; the template is [`backend/.env.example`](../backend/.env.example).

## How settings are read

- **Source**: the backend reads `backend/.env` regardless of the startup directory, and process environment variables take precedence over `.env`. Unknown keys are ignored, so removed settings left in `.env` cause no errors.
- **Required settings have no defaults**: if any is missing, the backend stops at startup with a `Field required` error that names the missing fields.
- **Value ranges and formats**: the limits are given in the sections below (such as `≥ 1` or `0 to 1`); out-of-range or malformed values also stop startup.
- **Booleans**: `true` / `false`, `1` / `0`, and `yes` / `no` all work.
- **Relative paths**: relative values of `DATA_DIR`, `UPLOAD_DIR`, `FAISS_INDEX_PATH`, `BM25_INDEX_DIR`, `METADATA_PATH`, `HF_HOME`, `HF_HUB_CACHE`, `SENTENCE_TRANSFORMERS_HOME`, `DOMAIN_PROFILE_PATH`, `JIEBA_DICTIONARY`, `SKILLS_DIR`, and `LOG_DIR` resolve against `backend/`. `DATABASE_URL` is not one of them: a relative SQLite path depends on the startup directory.
- **Code default versus template value**: "Code default" applies when `.env` does not set the key, and "Template" is the value suggested by `backend/.env.example`; your `.env` wins whenever they differ.

## Required settings

These 28 settings have no default; the backend does not start if any is missing. `ENABLE_WEB_SEARCH=true` also requires `WEB_SEARCH_ENDPOINT`, and `EMAIL_ENABLED=true` also requires the mail server settings. Limits and details are in the section each setting belongs to.

| Variable | Template | Description |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg2://askmiao_app:your_app_db_password_here@localhost:5432/chatbot` | Database connection string; see [Database](#database) |
| `TOOL_SECRETS_KEY` | `your_tool_secrets_key_here` | Fernet key that encrypts credentials; the template value is not valid and must be replaced with a key you generate, with the command under [Tool credential encryption](#tool-credential-encryption) |
| `ALLOW_REGISTRATION` | `false` | Allow self-registration; see [Registration and account creation](#registration-and-account-creation) |
| `EMAIL_ENABLED` | `false` | Send letters that verify users' email addresses; see [Sending email](#sending-email) |
| `LOGIN_MAX_FAILURES_PER_ACCOUNT` | `5` | Threshold for login failures against one account from one source address; see [Login throttling](#login-throttling) |
| `LOGIN_MAX_FAILURES_PER_ADDRESS` | `20` | Login failure threshold per source address |
| `LOGIN_FAILURE_WINDOW_SECONDS` | `900` | Window in seconds for counting login failures |
| `LOGIN_LOCKOUT_SECONDS` | `900` | Seconds logins pause once a threshold is reached |
| `COOKIE_SECURE` | `false` | Whether cookies carry the `Secure` attribute; must be `true` when serving over HTTPS; see [Authentication and tokens](#authentication-and-tokens) |
| `HOST` | `127.0.0.1` | Bind address of `python main.py`; see [Server and runtime](#server-and-runtime) |
| `RELOAD` | `false` | Reload on code changes |
| `ENABLE_API_DOCS` | `false` | Serve the interactive API documentation |
| `LOG_DIR` | `logs` | Log directory |
| `ENABLE_WEB_SEARCH` | `true` | Offer the web tools; see [Agent and web tools](#agent-and-web-tools) |
| `WEB_SEARCH_ENDPOINT` | `http://127.0.0.1:18888/search` | SearXNG search URL, required when `ENABLE_WEB_SEARCH=true` |
| `CONVERSATION_HISTORY_MESSAGES` | `6` | Prior messages loaded as context |
| `WEB_FETCH_ALLOWED_DOMAINS` | `*` | Domain allowlist for reading pages |
| `BLOCK_WEB_TOOLS_AFTER_KB` | `false` | Whether to disable web tools after internal data was read |
| `RRF_K` | `60` | RRF fusion constant; see [Retrieval, reranking, and chunking](#retrieval-reranking-and-chunking) |
| `RERANK_RELEVANCE_THRESHOLD` | `0.02` | Reranker probability threshold |
| `RERANK_BEST_RELEVANCE_THRESHOLD` | `0.065` | No-data floor |
| `TOP_K` | `30` | Candidates fetched by vector search and by BM25 each |
| `RERANK_TOP_K` | `20` | Candidates sent to the reranker |
| `RERANK_WEIGHT` | `0.85` | Weight of the reranker probability when sorting |
| `FINAL_K` | `8` | Maximum chunks kept after the threshold |
| `CHUNK_SIZE` | `300` | Chunk length in characters |
| `CHUNK_OVERLAP` | `100` | Characters shared by neighboring chunks |
| `DOMAIN_PROFILE_PATH` | `config/domain_profile.json` | Domain profile path; see [Domain profile](#domain-profile) |
| `SKILLS_DIR` | `data/skills` | Agent Skills file directory; see [Storage paths and uploads](#storage-paths-and-uploads) |

## LLM providers and models

Chat only uses the [API connections](#api-connections) available to the account, and document summaries and OCR of scanned PDFs use the [system models](#system-models) chosen by an admin. `.env` holds no provider address or key, only settings that apply to every LLM call:

| Variable | Code default | Template | Description |
|---|---|---|---|
| `LLM_TIMEOUT` | `120` | `120` | Longest wait in seconds to connect or between two pieces of data, for chat, connection tests, document summaries, and PDF OCR. Every call reads its reply as a stream, so a model that keeps writing does not time out. It is also the limit on the total time of a connection test and of "Fetch models from API"; waiting for a connection-pool slot has a separate fixed 15-second limit (see [resource limits](#resource-limits)) |
| `LLM_TAGS_TIMEOUT` | `10` | — | Timeout in seconds for "Fetch models from API" |
| `OLLAMA_TEMPERATURE` | empty | `0.3` | `temperature` for every Ollama connection; the model default when unset |
| `OLLAMA_NUM_PREDICT` | empty | `2048` | `num_predict` for every Ollama connection; the model default when unset |
| `OLLAMA_NUM_CTX` | empty | commented example | `num_ctx` (context length, ≥ 1) for every Ollama connection; the model default when unset, which may be too short for long retrieved context |

### API connections

Each account can only chat through two kinds of connection, and the model menu groups models by connection:

- **Personal connections**: created by the account itself under "Profile → My API connections"; only the owner sees and uses them. Each account can have up to 20.
- **Shared connections**: created by an admin under "Admin → Shared API connections", granted to all accounts (including accounts that register later) or only to the checked accounts. Other accounts never see them in the model list.

| Field | Description |
|---|---|
| Provider | `openai` (OpenAI or a compatible API), `anthropic`, `gemini`, `foundry`, `ollama`, `vllm`, `cloudflare` (Workers AI), `openrouter`, `perplexity`, `groq`; see [provider routing](#provider-routing) for how each is called |
| API address | For example `https://api.openai.com/v1`, `https://api.anthropic.com`, `https://<resource>.services.ai.azure.com`, `https://ollama.com`, `http://<host>:8000/v1` (vLLM) |
| API key | Optional for OpenAI-compatible services, Ollama, and vLLM, required for the other providers. Encrypted with `TOOL_SECRETS_KEY` and never read back through the API. Leave it blank when editing to keep the stored key, but enter it again after changing the provider or API address |
| Models | The model names offered by this connection (deployment names for Foundry), up to 50 |
| Output token limit | Optional for Claude through Anthropic: when empty, the model's output limit from the Models API is used, and when set, the smaller of the two. Required for Claude deployments on Foundry, where the model limit cannot be looked up. Claude's thinking counts toward this limit too, so a limit set too low cuts answers off. Optional for vLLM; see [Connecting vLLM](#connecting-vllm). Required for Cloudflare; see [Connecting Cloudflare Workers AI](#connecting-cloudflare-workers-ai). Required for Groq and optional for OpenRouter and Perplexity; see [Connecting OpenRouter, Perplexity, or Groq](#connecting-openrouter-perplexity-or-groq) |
| Leave out the reasoning effort (「不送推理程度」) | Only for `openai`; off by default. Turn it on when the service refuses requests because of `reasoning_effort`, for example when a model accepts only some levels. Chat, the connection test, and system models then leave the parameter out, the service decides, and the reasoning menu on the chat page is disabled |

When a new connection is created, the form fills in the provider's official API address and the models below, which can be edited:

| Provider | Prefilled models |
|---|---|
| OpenAI | `gpt-6.1-sol`, `gpt-6-sol`, `gpt-6-luna`, `gpt-6-astra`, `gpt-5.6-sol`, `gpt-5.6-luna`, `gpt-5.6-terra`, `gpt-5.4`, `gpt-5.4-mini` |
| Anthropic | `claude-opus-5-6`, `claude-fable-5-2`, `claude-sonnet-5-6`, `claude-haiku-5-5`, `claude-opus-5-5`, `claude-fable-5-1`, `claude-sonnet-5-5`, `claude-opus-5`, `claude-sonnet-5`, `claude-opus-4-8`, `claude-haiku-4-5` |
| Gemini | `gemini-4-argon`, `gemini-3.8-flash`, `gemini-3.6-flash`, `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite` |
| Cloudflare Workers AI | `@cf/google/gemma-4-26b-a4b-it`, `@cf/openai/gpt-oss-120b`, `@cf/openai/gpt-oss-20b`, `@cf/qwen/qwen3.8-27b`, `@cf/zai-org/glm-4.7-flash` |
| OpenRouter | `anthropic/claude-sonnet-5.6`, `openai/gpt-6.2-sol`, `openai/gpt-6-luna`, `google/gemini-3.8-flash`, `x-ai/grok-4.7`, `qwen/qwen4-max`, `mistralai/mistral-large-4-0`, `google/gemma-4-26b-a4b-it` |
| Perplexity | `anthropic/claude-sonnet-5-6`, `openai/gpt-6.2-sol`, `openai/gpt-6-luna`, `google/gemini-3.8-flash`, `xai/grok-4.7`, `perplexity/glm-5.3-flash`, `perplexity/kimi-k3` |
| Groq | `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `qwen/qwen3.8-27b` |

Members' personal connections may only point at addresses that resolve to the public internet: this is checked when the connection is saved, and every call goes through the SSRF check and is pinned to the approved IP (the same as custom API tools; see [ADR-0002](adr/0002-external-tools-and-outbound-safety_en.md)). Admins' personal connections and shared connections are not restricted, so an admin should set up services on the internal network (such as a local Ollama or vLLM) as shared connections.

Deleting an account deletes its personal connections and removes it from shared connection lists.

### System models

Under "Admin → System models", an admin picks one shared connection, one of its models, and a reasoning effort for each of two purposes. The choice is stored in the `system_models` database table:

| Purpose | When it is called | When nothing is chosen |
|---|---|---|
| Document summary | On upload, on "regenerate summary", and when rebuilding the index for documents that have no summary yet | A rule-based summary is used and no model is called |
| Scanned PDF and image recognition (OCR) | Images (PNG, JPEG, WebP) in knowledge-base uploads and index rebuilds, plus PDF pages with no text layer, or whose text is judged garbled, in knowledge-base uploads, index rebuilds, and chat attachments; the model must accept image input | Scanned pages are marked as having no extractable text; a PDF with no text at all is rejected; images are rejected |

- Only shared connections can be chosen, and the cost goes to that connection. Chat attachments use the same OCR model, with at most `MAX_PDF_OCR_PAGES` pages per attachment (see [resource limits](#resource-limits)).
- The reasoning effort is required and has the same choices as chat (`none`, `minimal`, `low`, `medium`, `high`, `xhigh`, `max`); it is mapped per provider before it is sent, and the UI disables levels the model does not support. No choice is needed when the connection leaves out the reasoning effort. Choices made before this column existed become `none` on upgrade.
- Higher reasoning levels are slower: thinking models on Ollama (such as qwen3.5 or gemma4) can exceed `LLM_TIMEOUT` on a single summary when thinking stays on, so `none` is recommended for small local models (Ollama then gets `think: false`).
- When the shared connection is deleted, or edited so that it no longer offers the chosen model, that purpose is cleared automatically. If the connection's key cannot be decrypted (for example after `TOOL_SECRETS_KEY` changed), the purpose is treated as unset and a warning is logged.
- See [API reference: system models](api/admin_en.md#system-models) for the endpoints.

### Provider routing

Each API connection is called according to its provider and the model name:

| Provider | Model name | Endpoint |
|---|---|---|
| `foundry` | Starts with `claude-` | `{API address}/anthropic/v1/messages`, authenticated with `x-api-key`; the API address must be `*.services.ai.azure.com` |
| `foundry` | Starts with `gpt-`, `o3`, or `o4` (except `gpt-oss` and `o3-mini`) | `{API address}/openai/v1/responses` |
| `foundry` | Anything else (models starting with `o1`, `gpt-oss`, or `o3-mini`, plus chat-completion models such as Kimi, Mistral, Grok, DeepSeek, Llama) | `{API address}/openai/v1/chat/completions`; `reasoning_effort` is sent when the name starts with `gpt-`, `o1`, `o3`, or `o4`, and not otherwise |
| `anthropic` | Any | Official `anthropic` SDK (Messages API) |
| `gemini` | Any | `{API address}/v1beta/openai/chat/completions` |
| `openai` | Starts with `gpt-6` | `{API address}/responses` |
| `openai` | Anything else | `{API address}/chat/completions` |
| `ollama` | Any | `{API address}/api/chat` |
| `vllm` | Any | `{API address}/chat/completions`; see [Connecting vLLM](#connecting-vllm) |
| `cloudflare` | Any | `{API address}/chat/completions`; see [Connecting Cloudflare Workers AI](#connecting-cloudflare-workers-ai) |
| `openrouter`, `perplexity`, `groq` | Any | `{API address}/chat/completions`; see [Connecting OpenRouter, Perplexity, or Groq](#connecting-openrouter-perplexity-or-groq) |

> [!NOTE]
> `reasoning_effort` is mapped per provider before it is sent (see the [mapping table](api/chat_en.md#post-apichatsend)). The user's choice is sent except for these models:
> - `gpt-5.x` models on Chat Completions (names containing `gpt-5.`) always get `none` when tools are attached, to respect the compatibility limits between reasoning and tool calling.
> - The original `gpt-5`, `gpt-5-mini`, and `gpt-5-nano` do not accept `none`, `xhigh`, or `max`: `none` becomes `minimal`, and `xhigh` and `max` become `high`.

### Connecting vLLM

vLLM serves an OpenAI-compatible API with `vllm serve`; set the API address to its `/v1` path, for example `http://<host>:8000/v1`. Start it with:

- `--enable-auto-tool-choice` and a `--tool-call-parser` that matches the model: the research assistant sends tool definitions on every turn, and vLLM rejects them without these options; the connection test then reports 「vLLM 伺服器沒有開啟工具呼叫」 (tool calling is not enabled on the vLLM server).
- `--reasoning-parser`, only for models that think: it keeps the thinking apart from the answer, and the research assistant uses only the answer.

```bash
vllm serve Qwen/Qwen3-8B --enable-auto-tool-choice --tool-call-parser hermes --reasoning-parser qwen3
```

- **Version**: vLLM 0.23.0 or later is required. Before 0.18.0, `none` is rejected (so the connection test fails), and before 0.21.0, `minimal`, `xhigh`, and `max` are rejected with `400`; 0.21 and 0.22 accept every level, but `none` does not turn thinking off.
- **Reasoning level**: sent as `reasoning_effort` (`none` through `max`), and vLLM applies it through the model's chat template; with Qwen3, for example, `none` turns thinking off.
- **Output token limit**: optional. When set, it is sent as `max_completion_tokens` and thinking counts toward it; when empty, vLLM decides from the model's context length.
- **The server's output limit**: when the vLLM server's generation config sets `max_new_tokens`, it caps every reply and a larger value on the connection has no effect; to produce long files such as complete web pages, raise it on the model server.
- **A limit above the context length**: when the connection sets a limit, the backend reads the model's context length (`max_model_len`) from `{API address}/models` and reads it again every 5 minutes. A limit at or above the context length is not sent, so vLLM uses whatever length remains instead of returning `400`. If the context length cannot be read, the limit is sent as set.
- **Prompt plus limit above the context length**: vLLM 0.23 reserves the limit out of the context length for output, so this also returns `400`. When a request carrying the limit gets `400`, the backend sends it once more without the limit.
- **Key**: when vLLM is started with `--api-key`, enter the same key in the connection; otherwise leave the key empty.
- **Model names**: they match the model `vllm serve` loaded (or its `--served-model-name`), and "Fetch models from API" reads them from `/v1/models`.
- **Internal network**: vLLM usually runs on the internal network, so an admin should set it up as a shared connection (see [API connections](#api-connections)).

### Connecting Cloudflare Workers AI

The account ID and an API token are both on the **Workers AI** page of the Cloudflare dashboard, under **Use REST API**.

- **API address**: `https://api.cloudflare.com/client/v4/accounts/<account ID>/ai/v1`, with `<account ID>` replaced by the 32-character account ID.
- **Model names**: they start with `@cf/`. "Fetch models from API" lists every text generation model, including ones without tool calling; the prefilled models all support it.
- **Models to avoid**: tested in 2026-12, Mistral Small 3.1 on Cloudflare garbles some Chinese characters when tools are sent, and Llama streams lose line breaks before numbers.
- **Output token limit**: required (for example `16000`), sent as `max_tokens`, and thinking counts toward it. Without it, some models (Llama, for example) stop at 256 tokens and do not report that the reply was cut off.
- **Cost**: once the daily free allocation is used up, Cloudflare returns `429`; some models need the Workers Paid plan and return `403` without it. See [Workers AI pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/).

Models accept different reasoning levels, so the backend maps them by name:

| Model name starts with | Accepted levels | Other levels |
|---|---|---|
| `@cf/google/gemma-4`, `@cf/zai-org/glm-4.7` | On or off only (`chat_template_kwargs.enable_thinking`) | `none` is off, anything else is on |
| `@cf/openai/gpt-oss` | `low`, `medium`, `high` | `none` and `minimal` become `low`; `xhigh` and `max` become `high` |
| `@cf/qwen/qwen3.8` | `none` (thinking off), `low`, `medium`, `xhigh` | `minimal` becomes `low`; `high` and `max` become `xhigh` |
| `@cf/deepseek-ai/deepseek-v4` | `none`, `low`, `high`, `max` | `minimal` becomes `low`; `medium` becomes `high`; `xhigh` becomes `max` |
| `@cf/zai-org/glm-5` | `low`, `high`, `max` | `none` and `minimal` become `low`; `medium` becomes `high`; `xhigh` becomes `max` |
| `@cf/thinkingmachines/inkling` | `none`, `minimal`, `low`, `medium`, `high`, `max` | `xhigh` becomes `max` |
| Others | — | Nothing is sent |

### Connecting OpenRouter, Perplexity, or Groq

| | OpenRouter | Perplexity | Groq |
|---|---|---|---|
| API address | `https://openrouter.ai/api/v1` | `https://api.perplexity.ai/orchestrator/v1` | `https://api.groq.com/openai/v1` |
| Key | Create one at [openrouter.ai/keys](https://openrouter.ai/keys) | A Perplexity API key | Create one at [console.groq.com/keys](https://console.groq.com/keys) |
| Model names | `vendor/model` | `vendor/model` | Groq's own names, for example `openai/gpt-oss-120b` |
| Output token limit | Optional; when empty, each model's provider decides | Optional; when empty, Perplexity decides (32,000 for `perplexity/`, 64,000 for `anthropic/`) | Required; without it, replies stop at 1,024 tokens |

- **Reasoning level**: the user's choice is sent first. When the model refuses it with `400`, a nearby level is sent instead: `none` and `minimal` become `low`, `max` becomes `xhigh`, and `xhigh` becomes `high`. If that is refused too, nothing is sent and the model decides. Refused levels are remembered until the backend restarts.
- **Output token limit**: sent as `max_tokens`. Thinking counts toward it, and it must not exceed the model's own limit. On Groq that is 65,536 for `gpt-oss` and 16,384 for `qwen/qwen3.8-27b`.
- **Data handling on OpenRouter**: OpenRouter passes requests on to other providers. The backend always sends `provider.data_collection: "deny"`, so only providers that do not collect user data are used; when a model has none, the request fails and you need another model. To require zero data retention, also turn it on in OpenRouter's [privacy settings](https://openrouter.ai/settings/privacy).
- **"Fetch models from API"**: OpenRouter lists only models with tool calling, without the batch-only `:batch` variants. Perplexity's list includes image and video models, and Groq's includes speech and moderation models; those cannot be used for chat.
- **Perplexity**: this uses the Orchestrator API, not the Sonar or Agent API.

## Agent and web tools

| Variable | Code default | Template | Description |
|---|---|---|---|
| `ENABLE_WEB_SEARCH` | — (required) | `true` | Controls both `web_search` and `web_fetch`. With `false`, both are left out of the tool list, calls to them are refused, and the chat page hides the 「上網」 switch; with `true`, users decide per question with the 「上網」 switch beside the input box |
| `WEB_SEARCH_ENDPOINT` | none | `http://127.0.0.1:18888/search` | The `/search` URL of a self-hosted [SearXNG](https://docs.searxng.org/); `web_search` queries it with `format=json`. Required when `ENABLE_WEB_SEARCH=true`, and it must be a full `http` or `https` URL, otherwise the backend does not start; see [SearXNG](#searxng) |
| `CONVERSATION_HISTORY_MESSAGES` | — (required, ≥ 0) | `6` | Prior messages loaded from the database as context (user and assistant messages combined, starting with a user message); `0` disables history |
| `WEB_FETCH_ALLOWED_DOMAINS` | — (required) | `*` | Pages read by `web_fetch` and by `web_search` are limited to these domains, including subdomains, comma-separated; only an explicit `*` means unrestricted. Search results outside the allowlist still come back with their title, URL, and snippet; their pages are just not read |
| `BLOCK_WEB_TOOLS_AFTER_KB` | — (required) | `false` | When `true`, refuse `web_search` and `web_fetch` within one question once internal data has been read (defined below); when `false`, the web stays available after a knowledge-base search. When it blocks a call in research mode, the model is asked to answer right away; subagents in agent mode keep their own record, starting from the main agent's value at that moment |
| `DEFAULT_CONVERSATION_TITLE` | `新對話` | — | Placeholder title of a new conversation; replaced by the first 50 characters of the first user message, followed by `...` when the message is longer |

Format rules for `WEB_FETCH_ALLOWED_DOMAINS`:

- It cannot be empty; write `*` explicitly for no restriction, and `*` cannot be combined with other domains.
- List bare domains only (lowercase letters, digits, hyphens, and dots) without `https://` or paths, for example `gov.tw,example.com`.

Whatever the allowlist says, these limits also apply to reading pages:

- **Where URLs come from**: `web_fetch` only reads URLs that appeared as a whole URL in the user's messages (attachment text included) or in the results of this question's built-in tools; both sides are normalized to httpx's form and compared exactly.
- **SSRF validation**: every page read by `web_fetch`, or by `web_search` on its own, must pass it.
- **URLs in text**: URLs that appear only in the text of pages, knowledge-base passages, search snippets, skills, or attachments can be read 20 times in total per question. Once the question has read internal data, or when the history contains attachments, the user has to approve each of those reads.
- **Not counted and not asked about**: URLs the user typed (earlier messages in the history included), search results, and the links attached to knowledge-base records.

"Internal data has been read" means that, within this question, any of these is true:

- A knowledge-base tool has returned content.
- A custom API tool, an MCP tool, resource, or prompt, or a skill script has returned a result.
- `read_conversation_file` has read text, `edit_conversation_file` has been called (even if it failed), or `list_conversation_files` has listed files.
- The question carries an attachment with extractable text, or an image.

Attachments and answers from earlier questions in the history do not count, and neither do the file names and summaries in the knowledge-base catalog, which the model gets with every question.

### SearXNG

`web_search` queries a self-hosted SearXNG and no longer calls Ollama Web Search or DuckDuckGo. The settings file is [`deploy/searxng/settings.yml`](../deploy/searxng/settings.yml):

- Only four engines are on: google cse, yahoo, bing, and duckduckgo, with their results merged and ranked.
- When an engine is blocked, the others still return results, and the blocked engines and reasons are logged (`SearXNG 有搜尋引擎沒有回應`): at INFO while other engines still return results, at WARNING when there are no results.
- Only the JSON format is served, and the web interface returns `403`. The default language is `zh-TW`; English questions still find English results.
- It is only called by the backend and never exposed, so SearXNG's own rate limiter (`limiter`) and image proxy are off.
- The `secret_key` is not in the file; it comes from the `SEARXNG_SECRET` environment variable.

With the `deploy/` setup, compose starts a `searxng` container on the internal network only; `deploy/gen-env.sh` generates `SEARXNG_SECRET` and sets `WEB_SEARCH_ENDPOINT=http://searxng:8080/search`. For development without Docker, start SearXNG locally with the same settings file (the image version matches `deploy/docker-compose.yml`):

```powershell
docker run -d --name askmiao-searxng -p 127.0.0.1:18888:8080 -v "${PWD}/deploy/searxng/settings.yml:/etc/searxng/settings.yml:ro" -e SEARXNG_SECRET=<a value from openssl rand -hex 32> searxng/searxng:2026.12.3-44427d4a8
```

If you do not need web access, set `ENABLE_WEB_SEARCH=false` and skip SearXNG.

## Retrieval, reranking, and chunking

Each search runs: `TOP_K` candidates from vector search and from BM25 → RRF fusion keeps the top `RERANK_TOP_K` (plus exact matches on URLs, post IDs, dates, and @accounts) → Cross-Encoder reranking → no data at all when the highest reranker probability is below `RERANK_BEST_RELEVANCE_THRESHOLD`, otherwise `RERANK_RELEVANCE_THRESHOLD` → the top `FINAL_K`.

| Variable | Code default | Template | Description |
|---|---|---|---|
| `EMBEDDING_MODEL` | `BAAI/bge-small-zh-v1.5` | same | Embedding model; when a new model changes the vector dimension, the old index is renamed to `*.mismatch.bak` and vectors are recomputed from the database chunks |
| `RERANKER_MODEL` | `BAAI/bge-reranker-base` | same | Cross-Encoder reranker; the backend refuses to start if it cannot load. Document-centric deployments can evaluate `BAAI/bge-reranker-v2-m3`: far better negative rejection, but about 3 times slower reranking and weaker ranking of short posts, threshold around 0.01; see the comparison in [ADR-0007](adr/0007-han-ngram-bm25-and-passage-level-evaluation_en.md#5-reranker-comparison-keep-bge-reranker-base) |
| `TOP_K` | — (required, ≥ 1) | `30` | Candidates fetched by vector search and by BM25 each |
| `RRF_K` | — (required, ≥ 1) | `60` | RRF score = Σ 1 / (`RRF_K` + rank), ranks starting at 1 |
| `RERANK_TOP_K` | — (required, ≥ 1) | `20` | Fused candidates sent to the reranker; on CPU each pair costs about 0.2 s (300 characters) to 0.4 s (800 characters). The template value was chosen by measuring with production CPU reranking; 30 did not improve the answers, see [ADR-0009](adr/0009-section-headers-production-rerank-and-extraction-fixes_en.md) |
| `RERANK_WEIGHT` | — (required, 0 to 1) | `0.85` | Sort score = `RERANK_WEIGHT` × reranker probability + (1 − `RERANK_WEIGHT`) × candidate base score; it does not affect the threshold |
| `RERANK_RELEVANCE_THRESHOLD` | — (required, 0 to 1) | `0.02` | Chunks whose reranker probability falls below this are irrelevant; exact URL and post ID matches are exempt; when everything is filtered out the tool reports that the knowledge base has nothing relevant |
| `RERANK_BEST_RELEVANCE_THRESHOLD` | — (required, 0 to 1) | `0.065` | No-data floor: when the highest reranker probability of a search is below this, the whole search reports that the knowledge base has nothing relevant, keeping only exact URL and post ID matches; once the best chunk reaches the floor, the other chunks are filtered by `RERANK_RELEVANCE_THRESHOLD` as usual. Setting it equal to `RERANK_RELEVANCE_THRESHOLD` turns it off. It stops searches for something the knowledge base clearly lacks (such as an outside company) from handing unrelated chunks to the model; with `BLOCK_WEB_TOOLS_AFTER_KB=true`, such a search does not block the web afterwards either. The cost: any floor above the threshold hides some correct chunks that rank first. In the evaluations, the template value hid about 1.5% of the positive searches the model actually sent; see [ADR-0009](adr/0009-section-headers-production-rerank-and-extraction-fixes_en.md#follow-up-the-no-data-floor) |
| `FINAL_K` | — (required, ≥ 1) | `8` | Maximum chunks kept after the threshold; `search_knowledge_base` returns 5 by default, and this caps how many the model can ask for |
| `CHUNK_SIZE` | — (required, ≥ 1) | `300` | Chunk length in characters; rebuild the index to apply a change to existing documents. Lengths from 200 to 800 were measured: 300 scored best on retrieval, and at 800 some chunks exceed the reranker's length limit, see [ADR-0009](adr/0009-section-headers-production-rerank-and-extraction-fixes_en.md#follow-up-retrieval-settings-become-required) |
| `CHUNK_OVERLAP` | — (required, ≥ 0) | `100` | Characters shared by neighboring chunks; 50 was measured and gave lower document hit@1 and candidate recall than 100, see [ADR-0009](adr/0009-section-headers-production-rerank-and-extraction-fixes_en.md) |
| `DOMAIN_PROFILE_PATH` | — (required) | `config/domain_profile.json` | Domain profile; see [Domain profile](#domain-profile) |
| `JIEBA_DICTIONARY` | empty | commented example | Replacement jieba main dictionary, such as the Traditional-Chinese-friendly [`dict.txt.big`](https://raw.githubusercontent.com/fxsjy/jieba/master/extra_dict/dict.txt.big); a missing file stops startup, and changing it rebuilds BM25 automatically |

> [!TIP]
> - Ordinary Q&A documents (`Q：…` / `A：…`) become one chunk per question-answer pair; a pair longer than `CHUNK_SIZE` is split further.
> - Structured records from JSON, JSONL, YAML, CSV, XLSX, and JS declarations become one chunk per record; a record longer than `CHUNK_SIZE` is split on whole field lines into several parts that each repeat the record header.
> - `CHUNK_SIZE` must at least fit a record header, or the whole file is handled as plain text.

## Compute devices

| Variable | Code default | Template | Description |
|---|---|---|---|
| `FORCE_CPU` | `true` | `true` | Use the CPU even when CUDA is available; in CPU mode PyTorch uses min(16, CPU cores) threads |
| `USE_FP16_QUANTIZATION` | `false` | `false` | CUDA only: run the embedding and reranker models in FP16 |
| `RERANKER_OPENVINO_DEVICE` | empty | commented example | Device for running the reranker through OpenVINO (`GPU`, `CPU`; use `GPU` for Intel integrated graphics); empty uses PyTorch. `NPU` is not supported: compilation fails and the server does not start. See below for what happens when it is set |
| `RERANKER_OPENVINO_MAX_LENGTH` | empty | commented example | Required when `RERANKER_OPENVINO_DEVICE` is set (≥ 1): the maximum token length of each query + chunk pair; longer pairs are truncated. It must not exceed the reranker's limit (512 for `bge-reranker-base`), or startup fails. The commented template example is 512: a 300-character chunk with its file name and section path reaches about 255 tokens, so adding the query goes past 256 |
| `GPU_BATCH_SIZE` | `128` | `128` | Embedding batch size on GPU |
| `CPU_BATCH_SIZE` | `32` | `32` | Embedding batch size on CPU |
| `USE_FAISS_GPU` | `false` | `false` | Run FAISS on GPU (requires `faiss-gpu`; falls back to CPU if initialization fails) |
| `FAISS_GPU_DEVICE` | `0` | `0` | GPU index for FAISS |
| `FAISS_GPU_TEMP_MEMORY` | `2147483648` | same | FAISS GPU scratch memory in bytes (2 GiB by default) |

When `RERANKER_OPENVINO_DEVICE` is set:

- **Loading**: only the reranker's tokenizer is loaded, not the PyTorch model.
- **First start**: the model is converted to an OpenVINO IR in `DATA_DIR/openvino_cache`, which takes about 10–30 seconds, or several minutes on a busy machine. The IR file name includes a fingerprint of the model files, so an updated model is converted again automatically.
- **Each rerank**: sends 1–`RERANK_TOP_K` pairs, depending on the actual number of candidates, and pads each batch to its longest pair. The first time the GPU sees a new number of candidates it spends about 0.3 s more compiling; the compiled kernels are cached in the same folder, so later starts are faster.
- **Accuracy**: the GPU runs in FP16; probabilities are within 0.01 of PyTorch and the ranking is the same.
- **Speed**: measured on an Intel Core Ultra 7 155U, 50 pairs take about 1.5–2.8 s on the GPU (depending on temperature and load), about 7.6 s on the CPU, and about 13 s with PyTorch on the CPU. These were measured with every pair padded to 256; padding each batch to its longest pair makes the same machine about 20% faster on the CPU and about 15% faster on the GPU.
- **Usage reporting**: before converting and compiling, OpenVINO usage reporting is turned off by writing a declined consent file in the user's home directory (`~/intel/openvino_telemetry` on Linux), which also turns it off for other OpenVINO tools under the same account. If the file cannot be written, a warning is logged and startup continues.

## Hugging Face model cache

These settings are exported to the environment before any model loads (booleans as `1` / `0`); unset keys are not exported.

| Variable | Code default | Template | Description |
|---|---|---|---|
| `HF_HOME` | empty (library default `~/.cache/huggingface`) | `./data/hf_home` | Root of the model cache |
| `HF_HUB_CACHE` | empty (follows `HF_HOME`) | commented example | Set only to keep the Hub cache elsewhere |
| `SENTENCE_TRANSFORMERS_HOME` | empty (follows `HF_HOME`) | commented example | sentence-transformers cache location |
| `HF_HUB_OFFLINE` | empty | `false` | With `true`, models load from the cache only and startup makes no network checks; keep `false` until the models have been downloaded once |
| `HF_HUB_DISABLE_SYMLINKS_WARNING` | empty | `true` | Hides the warning when Windows cannot create symlinks; the cache then stores copies, so the reranker downloads about 1.1 GB but occupies about 2.2 GB |

## Storage paths and uploads

| Variable | Code default | Template | Description |
|---|---|---|---|
| `DATA_DIR` | `data` | `data` | Root directory for indexes and runtime data; the jieba dictionary cache also lives in its `jieba_cache/` subdirectory (no longer in the system temp directory) |
| `UPLOAD_DIR` | `data/uploads` | `data/uploads` | Original uploaded files; index rebuilds re-extract text from here first |
| `SKILLS_DIR` | — (required) | `data/skills` | Agent Skills uploaded by admins on the AI Tools page, one subdirectory `SKILLS_DIR/<name>/` per skill; `.tmp-*` and `.old-*` directories left by an interrupted install are removed at startup |
| `FAISS_INDEX_PATH` | `data/faiss_index.bin` | same | FAISS vector index (`IndexIDMap2`, ids are chunk_ids) |
| `BM25_INDEX_DIR` | `data/bm25_index` | same | Whoosh BM25 index directory (including `tokenizer_signature.json`) |
| `METADATA_PATH` | `data/index_metadata.json` | same | Index metadata (JSON) such as the last rebuild time |
| `MAX_FILE_SIZE_MB` | `10` | `10` | Per-file upload limit for the knowledge base (MB); also sets the upload request body limit, see [Resource limits](#resource-limits). It limits the text extracted from a document as well, counting 1 MB as 1,048,576 characters; a longer document gets `400` for that file, except data files split into records (JSON, CSV, and so on). With `deploy/` and a value above 11, the nginx limit applies as well; see [Docker Compose deployment (deploy/.env)](#docker-compose-deployment-deployenv) |
| `UPLOADS_WATCHER_INTERVAL` | `30` | `30` | Seconds between checks for missing uploads; a missing file is logged once and nothing is deleted |

## Database

| Variable | Code default | Template | Description |
|---|---|---|---|
| `DATABASE_URL` | — (required) | PostgreSQL example | SQLAlchemy connection string |
| `DB_POOL_SIZE` | `20` | `20` | Connection pool size (PostgreSQL and other non-SQLite databases; fixed at 5 for SQLite) |
| `DB_MAX_OVERFLOW` | `40` | `40` | Extra connections allowed once the pool is full (fixed at 10 for SQLite) |
| `DB_POOL_RECYCLE` | `3600` | — | Seconds before a connection is recycled |
| `DB_POOL_PRE_PING` | `true` | — | Check connections before use (non-SQLite only) |
| `SQLALCHEMY_ECHO` | `false` | — | Log SQL statements |

Common `DATABASE_URL` values:

| Scenario | Connection string |
|---|---|
| SQLite (zero dependencies) | `sqlite:///./chatbot.db` (relative to the startup directory, so starting in `backend/` gives `backend/chatbot.db`) |
| PostgreSQL 17 from `backend/docker-compose.yml` | `postgresql+psycopg2://<POSTGRES_APP_USER>:<POSTGRES_APP_PASSWORD>@localhost:7690/chatbot` (the container binds `127.0.0.1:7690` only) |
| Your own PostgreSQL | `postgresql+psycopg2://<user>:<password>@<host>:5432/<database>` (a non-superuser account is recommended; see the next section) |

At startup the backend automatically handles:

- **Tables and columns**: creates the tables, and adds and backfills missing new columns (such as `custom_api_tools.requires_approval`, `mcp_servers.requires_approval`, `users.tokens_valid_after`, and `documents.index_attempts`).
- **Tool approval**: tools whose `requires_approval` has no value get one: API tools with methods other than `GET`, `HEAD`, and `OPTIONS`, and every MCP server, require approval.
- **Tool credentials**: encrypts credentials that older versions stored in plaintext; see [Tool credential encryption](#tool-credential-encryption).
- **Account indexes**: user names and emails each get a case-insensitive unique index. When existing accounts differ only in case, the index for that column is not created and the log lists their ids; it is added at the next start after they are renamed.
- **API connections**: deletes personal connections whose owner no longer exists.

Depending on the database:

- New SQLite databases create `users`, `conversations`, `messages`, `conversation_files`, `documents`, `rag_chunks`, `llm_connections`, and `agent_instructions` with `AUTOINCREMENT`, so deleted ids are never reused; existing SQLite tables are not rewritten.
- `init_db.py` is a compatibility script that adds columns and indexes to older PostgreSQL databases. SQLite does not need it and does not support its `ADD COLUMN IF NOT EXISTS` statement.

### PostgreSQL non-superuser account

`backend/docker-compose.yml` ships no passwords: set the three variables below in `backend/.env` or the shell before starting, and `docker compose` refuses to start if any is missing. They are read by compose only; the backend ignores them.

| Variable | Template | Description |
|---|---|---|
| `POSTGRES_PASSWORD` | commented example | Password of the `postgres` superuser, for administration only; the backend never connects with this account |
| `POSTGRES_APP_USER` | commented example `askmiao_app` | Non-superuser account the backend connects with |
| `POSTGRES_APP_PASSWORD` | commented example | Password of that account; use a random string different from `POSTGRES_PASSWORD` |

`DATABASE_URL` uses `POSTGRES_APP_USER` and `POSTGRES_APP_PASSWORD` (percent-encode characters such as `@`, `:`, and `/`). The container port is published on the loopback address only, so neither the LAN nor the internet can reach it.

When a new data volume is created, the container runs two initialization scripts in file name order:

- `10-init.sql` (`backend/init.sql`): creates the tables.
- `20-app-role.sh` (`backend/init-app-role.sh`): creates `POSTGRES_APP_USER` (`NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`) and sets its password, grants `CONNECT` on the database and `USAGE` and `CREATE` on the `public` schema, and hands it ownership of the tables in `public`.

The backend creates and alters its own tables at startup, so these privileges are enough. Connected as a non-superuser, a SQL injection cannot run system commands with `COPY ... TO PROGRAM` or read server files.

Initialization scripts run only when the data volume is first created. For an existing volume, start the container with the new `docker-compose.yml`, run the command below once in `backend/`, and then switch `DATABASE_URL` to this account. The script is safe to rerun; each run sets the account's password to the container's `POSTGRES_APP_PASSWORD`.

```bash
docker compose exec postgres bash /docker-entrypoint-initdb.d/20-app-role.sh
```

For your own PostgreSQL, follow `backend/init-app-role.sh` as well and connect the backend as a non-superuser with only these privileges.

## Authentication and tokens

| Variable | Code default | Template | Description |
|---|---|---|---|
| `ALLOW_REGISTRATION` | — (required) | `false` | Allow self-registration; see [Registration and account creation](#registration-and-account-creation) |
| `EMAIL_ENABLED` | — (required) | `false` | Send letters that verify email addresses; see [Sending email](#sending-email) |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `30` | `30` | Access token lifetime in minutes |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `7` | `7` | Refresh token lifetime in days, also the cookie `max-age` |
| `LOGIN_MAX_FAILURES_PER_ACCOUNT` | — (required, ≥ 1) | `5` | Failure threshold for one source address against one account; the threshold for one account over all addresses is 5 times this value. See [Login throttling](#login-throttling) |
| `LOGIN_MAX_FAILURES_PER_ADDRESS` | — (required, ≥ 1) | `20` | Failure threshold for one source address, whatever accounts it tries |
| `LOGIN_FAILURE_WINDOW_SECONDS` | — (required, ≥ 1) | `900` | Sliding window in seconds for counting failures |
| `LOGIN_LOCKOUT_SECONDS` | — (required, ≥ 1) | `900` | How long logins pause, in seconds; the pause lifts automatically |
| `COOKIE_SECURE` | — (required) | `false` | `Secure` attribute of the refresh token cookie and of the web page preview cookie (`askmiao_file_viewer`); with `true` the browser sends these cookies over HTTPS only. Must be `true` when serving over HTTPS, and `false` is fine for local development on `http://localhost` |
| `COOKIE_SAMESITE` | `lax` | — | `SameSite` attribute of the refresh token cookie. The web page preview cookie always uses `Strict`, or `None` when this value is `none` |

- **Signing**: access and refresh tokens are always signed RS256; there is no other algorithm to choose.
- **RSA key pair**: it lives in `backend/keys/jwt_private.pem` and `jwt_public.pem` (2048-bit, ignored by git) and is generated on first start if missing, so the backend account must be able to write to `backend/keys/`. The private key is created with mode `0600`, and a newly created `backend/keys/` is `0700`. If the keys cannot be loaded or generated, the backend refuses to start in every `ENVIRONMENT`. When several backends serve the same users, give them the same key pair.
- **Every request**: the access token is mapped back to the account in the database. The account must exist and be active, `is_admin` and the role come from the database rather than the token, and tokens issued before the account's `tokens_valid_after` are rejected (see [Password changes and token revocation](#password-changes-and-token-revocation)).
- **Refreshing**: refresh tokens are single-use, and issuing a new pair revokes the old one immediately. If a token that has already been exchanged is used again more than 30 seconds later, the whole session of that sign-in ends and the user must sign in again.
- **Signing out**: every token of the same session becomes invalid.

Neither ending a session nor signing out affects sign-ins on other devices.

### Login throttling

Every failed `POST /api/auth/login` counts in the three counters below. Reaching the number of failures within `LOGIN_FAILURE_WINDOW_SECONDS` starts a pause of `LOGIN_LOCKOUT_SECONDS`:

| Counter | Failures | Logins that pause |
|---|---|---|
| One source address against one account | `LOGIN_MAX_FAILURES_PER_ACCOUNT` | To this account from this address; other addresses are not affected |
| One account, total over all source addresses | 5 times `LOGIN_MAX_FAILURES_PER_ACCOUNT` | To this account from every address |
| One source address, total over all accounts | `LOGIN_MAX_FAILURES_PER_ADDRESS` | To any account from this address |

- **Account**: signing in to one account by user name and by email shares the counters. Unknown accounts are counted by the text that was typed, separately when case or whitespace differs, with the same response as existing accounts.
- **Source address**: the connecting IP; with `FORWARDED_ALLOW_IPS` set, the client IP forwarded by the reverse proxy (see [Network access control](#network-access-control)).
- **Password and email changes**: a wrong current password in `POST /api/auth/change-password` or `PUT /api/auth/me` counts in the same counters.

During the pause and after it:

- Login, password change, and email change requests get `429` with `Retry-After` (the remaining seconds) without the password being checked, so even the right password is refused, and they are written to the security log as `LOGIN_THROTTLED`. Tokens already issued keep working.
- When the pause ends, counting starts over.
- A successful login clears only the failures of this address against this account; both totals go down only as the window passes.

When users connect through a reverse proxy or the Vite dev proxy and `FORWARDED_ALLOW_IPS` is not set, they all share the proxy's address, so set the per-address threshold higher than the per-account one (the template uses `20` and `5`).

The counters live in each backend process's memory: they reset on restart, and separate backend processes count independently. The number of tracked accounts and addresses is capped (see [Resource limits](#resource-limits)); at the cap only expired entries are removed, live counts and pauses are kept, and new accounts or addresses are tracked once there is room. The totals of existing accounts are not subject to the cap.

### Registration and account creation

Self-registered accounts can only use their own API connections and the shared connections granted to them (see [API connections](#api-connections)), but all accounts share the whole knowledge base and the enabled tools (custom API tools and MCP servers are called with the operator's credentials). On deployments reachable from the public internet, open registration only once anyone who registers may use them.

- `true`: anyone who can reach the API can register a regular account, within the limits under [Resource limits](#resource-limits). With `EMAIL_ENABLED=false`, `POST /api/auth/register` creates it directly, without checking that the email address belongs to the person. With `EMAIL_ENABLED=true`, the person first receives a verification letter and then sets the user name and password from the link in it (see [Sending email](#sending-email)).
- `false`: registration returns `403` and writes `REGISTER_REJECTED` to the security log. The frontend checks `GET /api/auth/registration` (no login required; `enabled` is `false`), hides the sign-up link on the login page, and shows an explanation on the sign-up page.

User names and emails must be unique regardless of case; signing in requires the same case as when the account was created.

Once the first admin exists, other accounts can be added, and their passwords reset, under "Admin → User management". The first admin (or any account when no admin can sign in) is created by running `scripts/create_user.py` in `backend/`:

```bash
python scripts/create_user.py --username alice --email alice@example.com
python scripts/create_user.py --username root --email root@example.com --admin
```

`--admin` creates an admin. The password is typed twice interactively and never passed as a command-line argument, so it stays out of the shell history and the process list; user names, emails, and passwords follow the same rules as self-registration. The script connects to the database with the same `backend/.env` and creates the tables first if they do not exist.

### Sending email

This feature is optional and off in the template. When it is on, AskMiao sends letters through your mail server (SMTP) to check that users receive mail at the address they entered:

- **Registration** (with `ALLOW_REGISTRATION=true`): the person enters an email address first, then sets the user name and password from the link in the letter. `POST /api/auth/register` returns `400` instead.
- **Changing the email address**: the user enters the new address and the current password on the profile page. The change applies only after the user opens the link sent to the new address and confirms it, and the previous address gets a notice.

Letters are plain text in Traditional Chinese. Links are valid for 60 minutes. A forgotten password cannot be reset by email; an admin still resets it under "Admin → User management".

| Variable | Code default | Template | Description |
|---|---|---|---|
| `EMAIL_ENABLED` | — (required) | `false` | Turn on email |
| `PUBLIC_URL` | empty | commented example `http://localhost:3001` | The full address users open the site at; links in letters start with it. It must be an `http` or `https` URL and may contain a path, but no user name or password, query string, fragment, or comma; a trailing `/` is removed |
| `SMTP_HOST` | empty | commented example `smtp.example.com` | Host name of the mail server |
| `SMTP_PORT` | empty | commented example `587` | Port of the mail server (1–65535) |
| `SMTP_SECURITY` | empty | commented example `starttls` | How to connect: `starttls` (connect, then encrypt; usually port 587), `tls` (encrypted from the start; usually port 465), or `none` (not encrypted) |
| `SMTP_USERNAME` | empty | commented example | Account for signing in to the mail server; leave it empty if the server needs no sign-in |
| `SMTP_PASSWORD` | empty | commented example | Password for signing in to the mail server; leave it empty if the server needs no sign-in |
| `EMAIL_FROM` | empty | commented example `askmiao@example.com` | The sender address; the mail server must allow this account to use it |

With `EMAIL_ENABLED=true`, `PUBLIC_URL`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY`, and `EMAIL_FROM` must all be set; the backend does not start if any is missing. It also refuses to start when:

- Only one of `SMTP_USERNAME` and `SMTP_PASSWORD` is set.
- `SMTP_SECURITY=none` is combined with a user name and password, because the password would be sent in clear text.
- `PUBLIC_URL`, `SMTP_PORT`, `SMTP_SECURITY`, or `EMAIL_FROM` is malformed. This is checked with `EMAIL_ENABLED=false` too; an empty value counts as not set.

`starttls` and `tls` both verify the mail server's certificate; nothing is sent when the certificate is invalid or the server does not support encryption. `none` sends letters and the links in them in clear text, so use it only when the mail server is on the same host or on a trusted internal network.

With `deploy/`, put values that contain `$` or `#` in single quotes in `deploy/.env`, for example `SMTP_PASSWORD='pa$s#word'`; otherwise Docker Compose changes them.

What to know before and after turning it on:

- **Existing accounts** are marked as unverified and keep working as before. Users can verify their address with "寄驗證信" (send verification letter) on the profile page. Accounts created by an admin or with `scripts/create_user.py` are unverified too; when an admin changes a user's address, the change applies at once and the account becomes unverified again.
- **Delivery**: letters are sent in the background and do not slow down requests, so a letter may not have reached the mail server yet when the page says it was sent. A failed letter is only written to the backend log and is not sent again automatically. Letters waiting to be sent are kept in memory and are lost when the backend restarts; users then have to ask for a new one.
- **Limits**: one address gets at most 5 letters of the same kind per hour, and letters that could not be sent count too. If letters still do not arrive after the mail server is back, wait an hour or restart the backend. The other limits are under [Resource limits](#resource-limits).
- **Turning it off**: after changing back to `false`, links that were already sent stop working at once, and registering or changing an address no longer needs verification.

When the settings are in place, run this command in `backend/` to send a test letter; it prints the reason if it fails:

```bash
python scripts/send_test_email.py you@example.com
```

For the steps with `deploy/`, see [deployment guide: turn on email](deployment_en.md#6-turn-on-email-optional); if no letter arrives, see [troubleshooting](troubleshooting_en.md#accounts-sign-in-and-rate-limits).

### Password changes and token revocation

Access and refresh tokens issued before the account's `users.tokens_valid_after` are rejected. The value of this column:

- **When an account is created**: equals the creation time, so old tokens do not carry over when a deleted account's id is reused.
- **When the password changes**: set to the current time. After a successful `POST /api/auth/change-password`, every token issued to the account before then, including the current one and those on other devices, stops working immediately, and a stolen refresh token can no longer be renewed. The response clears the refresh token cookie, and every session must sign in again with the new password.
- **Existing databases**: the column is added automatically at backend startup, backfilled from `created_at`.

## Tool credential encryption

| Variable | Code default | Template | Description |
|---|---|---|---|
| `TOOL_SECRETS_KEY` | — (required) | placeholder (not a valid key) | Fernet key that encrypts the credentials of custom API tools and MCP servers and the keys of API connections; generate one per deployment |

The key format is validated at startup: it must be a Fernet key (32 bytes, URL-safe base64-encoded, 44 characters). The template's placeholder fails validation, so the backend refuses to start until it is replaced. To generate a key, in an environment where the backend dependencies are installed:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

- **What is encrypted**: custom API tools' `headers` and `auth_config` and MCP servers' `env_vars`, `headers`, `oauth_config`, and `oauth_tokens` are encrypted with this key before they reach the database (stored with a `fernet:` prefix), so a leaked database or backup does not expose the credentials directly. Values stored in plaintext by older versions are encrypted automatically at backend startup; old values that are not JSON objects are cleared and must be entered again.
- **Masking in the admin API**: tool and MCP server responses show `••••••••` in place of secret values, so saved credentials can no longer be read back through the API. Settings such as `key_name`, `key_in`, and `username` are shown as they are, and OAuth tokens never appear in responses. Secret values are:
  - Headers other than `Accept`, `Accept-Encoding`, `Accept-Language`, `Cache-Control`, `Content-Type`, and `User-Agent`.
  - The `token`, `key_value`, `password`, and `client_secret` keys of `auth_config`.
  - Every MCP server environment variable and OAuth `client_secret`.
- **Updating credentials**: the submitted value replaces the whole field, and entries still set to `••••••••` keep their stored value, except when:
  - There is no stored value to keep: the update returns `400`.
  - A custom API tool moves to a different protocol, host, or port: entries still set to `••••••••` return `400`, secret values in fields that were not sent are cleared, and the credentials must be entered again.
  - Only the OAuth2 token URL changes: entries of `auth_config` still set to `••••••••` return `400`.
- **Changing or losing the key**: stored credentials cannot be decrypted with another key. The admin API marks the affected tools and MCP servers with `credentials_unreadable: true` and returns `null` for the fields it cannot decrypt; until those credentials are entered again, the agent's calls to those tools fail. If the key was only configured wrongly, restore the original key before editing, because credentials left empty are cleared.
- **Removing a credential**: when it is no longer needed, leave it empty in the edit form and save.
- **Backups**: keep `TOOL_SECRETS_KEY` safe together with your database backups. Restoring the database without the original key means re-entering every tool credential.

## Network access control

| Variable | Code default | Template | Description |
|---|---|---|---|
| `ALLOWED_ORIGINS` | `http://localhost:3001,https://localhost:3001` | same | Allowed CORS origins (comma-separated, credentials allowed) |
| `DEVTUNNEL_URL` | empty | empty | One extra origin added to the CORS allowlist, such as a Dev Tunnels URL |
| `RATE_LIMIT_ENABLED` | `true` | `true` | Enable rate limiting |
| `RATE_LIMIT_PER_MINUTE` | `300` | `300` | Requests allowed per client IP in 60 seconds; beyond that the backend returns `429` with `Retry-After`. Each page load calls 6 to 10 APIs, so a low value returns `429` during normal browsing |
| `FORWARDED_ALLOW_IPS` | empty | commented example `127.0.0.1` | Reverse proxy addresses whose `X-Forwarded-For` is trusted (passed to uvicorn's `forwarded_allow_ips`); when unset, uvicorn ignores proxy headers (`proxy_headers`). Takes effect only when the backend is started with `python main.py` |

> [!NOTE]
> Rate limiting and the per-address count of [login throttling](#login-throttling) both use the connecting IP. Without `FORWARDED_ALLOW_IPS`, a client-supplied `X-Forwarded-For` is never trusted, so behind the Vite dev proxy or a reverse proxy every user shares the proxy's IP and therefore one quota, one login failure count, and one registration count.
>
> How to set `FORWARDED_ALLOW_IPS`:
> - **Reverse proxy**: set it to the proxy's address only when the reverse proxy in front of the backend *overwrites* `X-Forwarded-For` (for example nginx with `proxy_set_header X-Forwarded-For $remote_addr;`); real client IPs are then counted.
> - **Vite dev proxy**: **never** set it for Vite, which forwards client-supplied headers unchanged, so anyone could forge their source IP to evade rate limiting and per-address login throttling.
> - **`deploy/` setup**: `gen-env.sh` sets it to the address of the nginx in the container; when there is another reverse proxy in front, set `FRONT_PROXY_IP` as well, see [Docker Compose deployment (deploy/.env)](#docker-compose-deployment-deployenv).

Rate limiting counts in each backend process's memory, and the number of tracked addresses is capped (see [Resource limits](#resource-limits)). Exceeding it always returns `429`, never a `403` that blocks the address (the IP blocklist of earlier versions, which was never populated, has been removed).

Within one window (60 seconds), a client IP gets a single warning (with the path) when it is first blocked, and another when the window ends with the number of blocked requests and the count per path; every blocked request still appears in the access log (`status=429`).

## Server and runtime

| Variable | Code default | Template | Description |
|---|---|---|---|
| `ENVIRONMENT` | `development` | `development` | Currently changes only the wording of a CORS line in the startup log (`backend/app/middleware.py`); the cookie `Secure` attribute is not derived from it but set by `COOKIE_SECURE` |
| `HOST` | — (required) | `127.0.0.1` | Bind address of `python main.py` (override with `--host`). Keep `127.0.0.1` when only local clients or a reverse proxy on the same host connect; use `0.0.0.0` only when a reverse proxy in a container or on another host must reach the backend |
| `PORT` | `8001` | `8001` | Default port (override with `--port`) |
| `RELOAD` | — (required) | `false` | Reload on code changes; set `true` only for development (override with `--reload` or `--no-reload`) |
| `ENABLE_API_DOCS` | — (required) | `false` | Serve the interactive documentation at `/docs`, `/redoc`, and `/openapi.json`. These pages list every endpoint and parameter, so keep `false` for public deployments; with `false`, none of the three paths is served |
| `LOG_LEVEL` | `INFO` | `INFO` | Log level of the console and `app.log`: `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL` (case-insensitive); any other value stops the backend from starting. `INFO` records an access entry for every `/api` request plus every model and tool call; `WARNING` keeps only warnings such as failures, timeouts, and rate limiting |
| `LOG_DIR` | — (required) | `logs` | Log directory, created if missing |

Logs (see [Architecture: logging and request tracing](architecture_en.md#logging-and-request-tracing) for the format and fields):

- **Files**: application logs go to `LOG_DIR/app.log`. Security events are not affected by `LOG_LEVEL`: admin operations go to `LOG_DIR/security-admin.log` and all others to `LOG_DIR/security.log`. The three files share one format, each rotates by size, and each is opened when its first entry is written.
- **Third-party packages**: packages that set their own logger to `DEBUG` (such as jieba) are limited by `LOG_LEVEL` too. `httpx`, `httpcore`, `httpx2`, and `httpcore2` are pinned to `WARNING`, so full request URLs (which may carry query-string API keys) are not logged.
- **When a security log cannot be written**: its events go to the console and `app.log` instead, and `security_log` in `GET /health` changes from `ok` to `failing` (the status code stays `200`).
- **Several backends at the same time** (such as a separate test backend): give each its own `LOG_DIR`. Windows cannot rename a file another process has open, so with a shared directory rotation fails once the size limit is reached and entries are lost.
- **Backend tests (pytest)**: security events always go to that test run's temporary directory, never to `LOG_DIR`.

`HOST`, `PORT`, `RELOAD`, and `FORWARDED_ALLOW_IPS` apply only when the backend is started with `python main.py`; started any other way (for example by running `uvicorn main:app` directly), they are not applied, although `HOST` and `RELOAD` are still required.

When the backend shuts down, requests in progress get at most 5 more seconds (`SHUTDOWN_GRACE_SECONDS`) before they are cancelled, and an answer that is not finished is not saved.

### Docker Compose deployment (deploy/.env)

With `deploy/docker-compose.yml`, both the compose variables and the backend container's environment (`env_file`) come from `deploy/.env`, and the backend container starts with `python main.py`. See the [deployment guide](deployment_en.md) for step-by-step instructions.

`deploy/docker-compose.yml` ships no passwords or network settings, and `docker compose` refuses to start if any of these variables is missing:

| Variable | Description |
|---|---|
| `POSTGRES_PASSWORD`, `POSTGRES_APP_USER`, `POSTGRES_APP_PASSWORD` | Same as in [PostgreSQL non-superuser account](#postgresql-non-superuser-account) |
| `WEB_PORT` | Host port mapped to port 80 of the `web` (nginx) container |
| `WEB_CONTAINER_IP` | Fixed IP of the `web` container on the compose network |
| `NETWORK_SUBNET` | Subnet of the compose network `askmiao-net`; pick a range that does not overlap the company network, a VPN, or other Docker networks on the host |
| `FRONT_PROXY_IP` | Source address the reverse proxy in front uses to connect to the `web` container. When set, nginx trusts the `X-Forwarded-For` and `X-Forwarded-Proto` headers from this address, so that proxy must overwrite both. Leave it empty when no reverse proxy is in front, but keep the line (`FRONT_PROXY_IP=`); see [Serving over HTTPS](deployment_en.md#serving-over-https) |
| `SEARXNG_SECRET` | Secret key of the `searxng` container; see [SearXNG](#searxng) |
| `BACKEND_MEMORY_LIMIT` | Memory limit of the backend container, for example `6g`; see the [deployment guide](deployment_en.md#2-generate-deployenv) for how to size it |

`deploy/gen-env.sh` generates the file: `PUBLIC_ORIGIN`, `WEB_PORT`, `NETWORK_SUBNET`, `WEB_CONTAINER_IP`, and `BACKEND_MEMORY_LIMIT` must be given as environment variables, plus `FRONT_PROXY_IP` when `PUBLIC_ORIGIN` starts with `https://`, and the script refuses to overwrite an existing `deploy/.env`. It copies `backend/.env.example` and appends these values at the end:

| Variable | Value written |
|---|---|
| `HOST` | `0.0.0.0`, so the nginx container can connect |
| `ENVIRONMENT` | `production` |
| `COOKIE_SECURE` | `true` when `PUBLIC_ORIGIN` starts with `https://`, otherwise `false` |
| `TOOL_SECRETS_KEY` | A randomly generated Fernet key |
| `POSTGRES_PASSWORD`, `POSTGRES_APP_USER`, `POSTGRES_APP_PASSWORD` | Two randomly generated passwords; the account is `askmiao_app` |
| `DATABASE_URL` | That account on the `chatbot` database at `postgres:5432` |
| `WEB_SEARCH_ENDPOINT` | `http://searxng:8080/search` |
| `SEARXNG_SECRET` | 64 randomly generated hexadecimal characters |
| `ALLOWED_ORIGINS` | `PUBLIC_ORIGIN` |
| `PUBLIC_URL` | `PUBLIC_ORIGIN`; used only with `EMAIL_ENABLED=true`, see [Sending email](#sending-email) |
| `FORWARDED_ALLOW_IPS` | `WEB_CONTAINER_IP`; the nginx in the container overwrites the header with `X-Forwarded-For: $remote_addr`, so rate limiting and login throttling count real client IPs (with another reverse proxy in front, this requires `FRONT_PROXY_IP`) |
| `FRONT_PROXY_IP` | The value given, or empty |
| `WEB_PORT`, `WEB_CONTAINER_IP`, `NETWORK_SUBNET`, `BACKEND_MEMORY_LIMIT` | The values given |

The nginx in the container (`deploy/nginx.conf`) accepts request bodies up to 120 MiB only on the four paths that send messages, upload documents, and upload skills, and passes them on to the backend as they arrive; every other path accepts 1 MiB, and larger bodies get the same `413` as from the backend. With `MAX_FILE_SIZE_MB` above 11, the backend's document upload body limit (see [Resource limits](#resource-limits)) exceeds 120 MiB, and uploads larger than 120 MiB are rejected by nginx with `413` first.

## Resource limits

These code constants protect a single backend process and the operator's paid usage; they are **not** `.env` settings. They live in [`backend/app/core/limits.py`](../backend/app/core/limits.py), except a few defined in a single module, whose file is noted in the tables. To change one, edit the source and update this section.

**Requests and chat**

| Constant | Value | Description |
|---|---|---|
| `MAX_REQUEST_BODY_BYTES` | 1 MiB | Body limit for general API requests; larger bodies get `413`. An oversized `Content-Length` is rejected up front, and chunked bodies are counted as they arrive. `POST /api/chat/send`, `/api/documents/upload`, `/api/skills/upload`, and `/api/skills/upload-folder` have larger limits of their own, and check the account's current state in the database before reading the body: without a valid sign-in they return `401`, and the last three return `403` to non-admins |
| `MAX_CHAT_REQUEST_BODY_BYTES` | about 27.7 MiB | Body limit of `POST /api/chat/send` (20 MiB of attachments inflated 4/3 by base64, plus 1 MiB) |
| Document upload body limit | `MAX_FILES_PER_UPLOAD` × `MAX_FILE_SIZE_MB` MiB + 1 MiB | Body limit of `POST /api/documents/upload` (101 MiB with the template's `MAX_FILE_SIZE_MB=10`). With `deploy/`, nginx also caps bodies at 120 MiB |
| `MAX_FILES_PER_UPLOAD` | 10 | Files per upload |
| `LARGE_BODY_GRACE_SECONDS`, `LARGE_BODY_MIN_BYTES_PER_SECOND` | 60 seconds, 32 KiB per second | Time allowed to send the whole body on the four paths above: 60 seconds plus 1 second for every 32 KiB of `Content-Length` (without `Content-Length`, of that path's body limit), for example about 16 minutes for 27.7 MiB; past it the request gets `408` |
| `MAX_HELD_CHAT_BODY_BYTES_PER_USER`, `MAX_HELD_CHAT_BODY_BYTES` | 64 MiB, 512 MiB | Memory held by the bodies of `POST /api/chat/send` requests in progress, in total per user and for the whole process, released when the response ends. Beyond it, requests get `429` with `Retry-After: 5`; a single request above 64 MiB gets `413`. A request is estimated as the body size plus 128 bytes (`JSON_ITEM_BYTES`) for every `,`, `[`, and `{`; below 1 MiB it is not subject to the process-wide limit. Allow for this in `BACKEND_MEMORY_LIMIT`: when the process-wide limit is used up, the bodies and the copies made while handling them take an estimated 0.7 GiB (all attachments are documents) to 1.7 GiB (all are images), parsing processes not included |
| `MAX_REPORTED_VALIDATION_ERRORS`, `MAX_VALIDATION_MESSAGE_CHARS` | 20 errors, 500 characters | Errors listed at most in a `422` response, and the length of the text in each `loc` and `msg`; the rest is cut |
| `MAX_FILENAME_BYTES` | 255 bytes | Length of a file name in UTF-8 (the Linux file-system limit). A longer name in a knowledge-base upload gets `400` for that file; names of chat attachments and conversation files are cut, keeping the extension. The tool parameters `target_document` and `author` also take at most 255 characters |
| `MAX_CHAT_MESSAGE_CHARS` | 20,000 characters | Length of one chat message; longer messages get `422` |
| `MAX_CHAT_ATTACHMENTS` | 5 | Attachments per message |
| `MAX_CHAT_ATTACHMENT_BYTES` | 15 MiB | Decoded size of one attachment; an attachment's `data_url` must be a base64 `data:` URL, and remote URLs are rejected |
| `MAX_CHAT_ATTACHMENTS_TOTAL_BYTES` | 20 MiB | Decoded size of all attachments in one message |
| `MAX_ATTACHMENT_TEXT_CHARS` | 50,000 characters | Text per attachment placed into the model context (the rest is truncated), and the length limit of an attachment's `content` field in the request and of the attachment text saved back to the database |
| `MAX_USER_ATTACHMENT_STORAGE_BYTES` | 200 MiB | Conversation data stored per user in the database: the content of all messages and answers, research steps, and attachment text, plus the size of the conversation files (PostgreSQL counts bytes; SQLite counts text in characters). Beyond it, sending a message returns `413` and the research assistant can no longer create files, but an answer already started is still saved. Nothing is purged automatically; deleting conversations or conversation files frees the space |
| `MAX_CONCURRENT_CHAT_STREAMS_PER_USER` | 2 | Answers one user may have being generated at once; more get `429`. A slot is freed when the answer ends or is stopped, not when the client disconnects |
| `MAX_GENERATION_FOLLOWERS` | 10 | Simultaneous connections that rejoin one answer being generated (`GET /api/chat/conversations/{conversation_id}/generation`); more get `429` |
| `ACCESS_RECHECK_SECONDS` | 3 seconds | How often the account and the API connection are checked again while an answer is being generated. If the account is disabled or deleted or its password changes, or the connection or model is no longer available to it, the answer stops and is not saved; when an admin becomes a regular user, their answers on a personal connection stop too |
| `MAX_LISTED_CONVERSATIONS` (`services/chat_service.py`) | 200 | `GET /api/chat/conversations` lists only the 200 most recently updated conversations |
| `MAX_CONVERSATION_MESSAGES` (`services/chat_service.py`) | 500 | Messages returned at most by one call to `GET /api/chat/conversations/{conversation_id}/messages` (the cap on `limit`) |
| `MAX_HISTORY_ATTACHMENT_CHARS` (`services/chat_service.py`) | 50,000 characters | Total attachment text from earlier user messages carried in the history, counted from the newest message back; equal to `MAX_ATTACHMENT_TEXT_CHARS` |

**Conversation files**

| Constant | Value | Description |
|---|---|---|
| `MAX_CONVERSATION_FILE_BYTES` | 15 MiB | Size of one conversation file, equal to `MAX_CHAT_ATTACHMENT_BYTES`; when a file the research assistant produces or edits is larger, the tool returns an error |
| `MAX_CONVERSATION_FILES` | 100 | Files per conversation (including attachments the user uploaded); past it, sending an attachment returns `400` and the file-creating tools return an error |
| `MAX_FILE_TOOL_CONTENT_CHARS` | 200,000 characters | Length of the `content` string when creating or editing a file, and the combined length of slide titles, bullets, and speaker notes; spreadsheets are limited by cell count instead |
| `MAX_SPREADSHEET_CELLS` | 200,000 | Total cells when creating an `.xlsx` or `.csv` |
| `MAX_PRESENTATION_SLIDES` | 100 | Slides when creating a `.pptx` |
| `MAX_FILE_EDITS` | 50 | Text replacements (`edits`) in one edit |
| `MAX_GENERATED_PDF_PAGES` | 500 | Pages in a generated PDF; past it, the file is not saved and an error is returned |
| `FILE_READ_PAGE_CHARS` | 15,000 characters | Text returned at most by each `read_conversation_file` call; the rest is read in parts with `next_offset` |
| `FILE_TEXT_CACHE_ENTRIES` | 8 | Files whose extracted text `read_conversation_file` keeps cached, so reading one file in parts does not parse it again |
| `FILE_PREVIEW_TEXT_CHARS` | 200,000 characters | Length of Markdown and text files shown in a file preview |
| `FILE_PREVIEW_ITEMS` | 5,000 | Blocks in a Word preview, and text and table items in a presentation preview |
| `FILE_PREVIEW_SHEET_ROWS`, `FILE_PREVIEW_SHEET_COLUMNS` | 500 rows, 50 columns | Size of previewed spreadsheets, CSV files, and tables inside documents |
| `FILE_PREVIEW_SHEETS`, `FILE_PREVIEW_CELLS`, `FILE_PREVIEW_TOTAL_CHARS` | 100 sheets, 100,000 cells, 5,000,000 characters | Sheets in a spreadsheet preview, and the total table cells and total text in one Word, presentation, spreadsheet, or CSV preview; anything beyond is not shown. Every sheet except the last uses at most half of what is left |
| `FILE_PREVIEW_PAGE_DPI`, `FILE_PREVIEW_PAGE_MAX_PIXELS` | 120 dpi, 2,000 pixels | Resolution at which each PDF page is rendered as an image for preview, and the cap on the image's longest side |
| `FILE_PREVIEW_PDF_CACHE_ENTRIES` | 2 | PDF conversation files kept in memory for preview, so rendering page by page does not reread the whole file from the database for every page (about 2 × 15 MiB at most) |
| `FILE_VIEW_TOKEN_SECONDS` | 300 seconds | Lifetime of the preview token for web page files. The token is also bound to the HttpOnly cookie `askmiao_file_viewer` set along with it, so it opens only in the same browser and, over HTTPS or on localhost, only in an iframe |

**Tools and outbound requests**

| Constant | Value | Description |
|---|---|---|
| `MAX_TOOL_RESULT_CHARS` | 20,000 characters | Each tool call's result is truncated to this length before it enters the model context |
| `MAX_TOOL_CALLS_PER_ANSWER`, `MAX_TOOL_CALL_CHARS_PER_ANSWER` | 1,000 calls, 4,000,000 characters | Tool calls the model may request per question, and the combined length of the model replies that contain tool calls, subagents included; past either, no more tools run and the model is asked to answer directly |
| `MAX_AGENT_TURNS` | 30 | Model calls allowed in agent mode before the model is asked to report its progress |
| `MAX_RESEARCH_KNOWLEDGE_SEARCHES`, `MAX_RESEARCH_WEB_SEARCHES`, `MAX_RESEARCH_TURNS` | 6 searches, 4 searches, 12 calls | Knowledge-base searches, web searches, and model calls allowed per question in research mode; once any of them is used up, the model is asked to answer from what it has. A repeated web search returns the earlier results but still counts |
| `MAX_AGENT_KNOWLEDGE_SEARCHES`, `MAX_AGENT_KNOWLEDGE_MISSES` | 12 calls, 8 misses | In agent mode, per question (the main agent and each subagent count separately): the most knowledge-base tool calls allowed, and after how many empty `search_knowledge_base` results the knowledge base is closed. Only knowledge-base searches stop; other tools keep working. See [Agent and tools](agent_en.md) |
| `AGENT_TOOL_RESULT_BUDGET_CHARS` | 40,000 characters | Combined tool results allowed in agent mode; above it the oldest are replaced with a one-line note. Claude uses the next two instead |
| `CLAUDE_TOOL_CLEARING_TRIGGER_TOKENS` | 100,000 tokens | In agent mode with Claude, the API clears older tool results once the input is longer than this |
| `CLAUDE_KEPT_TOOL_USES` | 6 calls | How many of the latest tool calls keep their results when clearing |
| `MAX_PLAN_STEPS` | 12 | Steps allowed in an agent mode plan |
| `MAX_PLAN_STEP_CHARS` | 120 characters | Length of each plan step |
| `MAX_QUESTION_CHARS` | 300 characters | Length of an `ask_user` question in agent mode |
| `MAX_QUESTION_OPTIONS` | 4 | Options allowed in an `ask_user` question |
| `MAX_QUESTION_OPTION_CHARS` | 60 characters | Length of each option |
| `MAX_QUESTION_ANSWER_CHARS` | 2,000 characters | Length of the user's answer |
| `MAX_STEP_NOTE_CHARS` | 300 characters | Length of a research step's progress note; longer notes are cut |
| `MAX_EMPTY_CUT_OFF_REPLIES` | 2 | How often per question the model is asked to try again when it reached the output limit while thinking and wrote nothing; counted separately for each subagent |
| `MAX_STEP_ARGUMENT_CHARS`, `MAX_STEP_ARGUMENTS` | 8,000 characters, 50 | Combined length of the tool arguments in a research step's record; beyond it only the first 50 arguments are listed, each shortened. The approval card and the tool still get the full arguments |
| `FILE_CHECK_ITEMS` | 20 | Headings, sheets, or slide titles listed in a file structure check, and outside sites listed for a web page file |
| `MAX_IMAGE_ZOOMS`, `IMAGE_ZOOM_SIDE` | 6 times, 1,024 pixels | How often one question can magnify an image with `zoom_image`, and the longest side of the result |
| `MAX_AGENT_INSTRUCTIONS_CHARS` | 4,000 characters | Length of the organization instructions and of each account's personal instructions |
| `MAX_SUBAGENT_TASKS` | 3 | Tasks per `delegate_research` call, which is also the number of subagents running at once |
| `MAX_SUBAGENT_TURNS` | 8 | Model calls per subagent before it is asked to report what it has |
| `MAX_SUBAGENT_TASK_CHARS` | 1,000 characters | Length of a sub-task's instructions |
| `MAX_SUBAGENT_TITLE_CHARS` | 60 characters | Length of a sub-task's title |
| `MAX_TOOL_NAME_CHARS` | 64 characters | Length of the tool function names given to the model (the limit of OpenAI and other providers); names generated from an OpenAPI operationId or an MCP tool are truncated with an 8-character hash appended, and longer names created by hand or sent to import return `400` |
| `MAX_OPENAPI_SCHEMA_REFS` | 200 | `$ref`s expanded at most per parameter or request body schema when an OpenAPI spec is parsed; references past this count and cyclic references are replaced by an object schema holding only a description |
| `MAX_OPENAPI_SCHEMA_DEPTH` | 32 | Nesting depth expanded per parameter or request body schema when an OpenAPI spec is parsed (each step into `$ref`, `properties`, `items`, `allOf`, and so on counts as one level); anything deeper is replaced by an object schema holding only a description |
| `MAX_OPENAPI_DOCUMENT_BYTES` | 10 MiB | Size of each document on import: the spec (including Arazzo), Overlays, the spec an Overlay points to, Arazzo `sourceDescriptions`, and external reference documents, whether pasted or fetched from a URL |
| `MAX_OPENAPI_EXTERNAL_DOCUMENTS`, `MAX_OPENAPI_TOTAL_BYTES` | 20 documents, 30 MiB | External reference documents downloaded at most while resolving external `$ref`s, and the combined size of the spec and its external documents; past either, the remaining documents are not loaded and are listed in the warnings. Arazzo `sourceDescriptions` are also limited to 20, and the content added by Overlays to 30 MiB in total; more return `400` |
| `OPENAPI_FETCH_TIMEOUT_SECONDS`, `OPENAPI_FETCH_MAX_REDIRECTS` | 15 seconds, 5 | Timeout and redirect count for fetching those documents from a URL; every hop passes SSRF validation again |
| `OPENAPI_PARSE_LIMITS` | 120 seconds, 1 GiB, 128 MiB | Time, memory, and result size for parsing each spec in a separate process; a spec past any of them cannot be imported |
| `MAX_OPENAPI_OPERATIONS`, `MAX_OPENAPI_EXPANDED_CHARS`, `MAX_OPENAPI_URI_CHARS` | 5,000 operations, 134,217,728 characters, 2,048 characters | Operations in one spec, its combined length once references are expanded (for each Arazzo source, this value divided by the number of `sourceDescriptions`), and the length of `$id`, `$self`, `$ref`, and server URLs; a spec past any of them cannot be imported, while an Arazzo source is not loaded and is listed in the warnings |
| `MAX_OPENAPI_WARNINGS` | 100 | Warnings listed at most in an import result; the rest are only counted |
| `MAX_OVERLAY_ACTIONS` (`services/openapi_overlay.py`), `MAX_OVERLAY_WORK` | 500, 20,000,000 steps | `actions` in one Overlay, and the JSONPath work of all Overlays in one import; more return `400` |
| `MAX_JSONPATH_CHARS`, `MAX_JSONPATH_NODES` (`services/jsonpath.py`) | 2,000 characters, 100,000 nodes | Length of a JSONPath expression in Overlays and Arazzo workflows, and nodes visited by one query; past either, the query fails |
| `MAX_ARAZZO_WORKFLOWS`, `MAX_ARAZZO_STEPS` | 200, 1,000 | Workflows in one Arazzo document and their steps in total; more return `400` on import |
| `MAX_ARAZZO_VALUE_CHARS`, `MAX_ARAZZO_WORK` | 33,554,432 characters, 10,000,000 steps | Combined length of the data processed in one call to an Arazzo workflow tool, and the work spent on its conditions and selectors; past either, the call fails. Checking the regex conditions of a document on import has the same step limit; more returns `400` |
| `MAX_ARAZZO_STEP_RUNS`, `MAX_ARAZZO_WORKFLOW_SECONDS` | 50 runs, 300 seconds | Total steps run (including `retry`, `goto`, and nested workflows) and total time for one call to an Arazzo workflow tool; past either the call fails, so `goto` or `retry` cannot loop forever |
| `MAX_ARAZZO_RETRY_AFTER_SECONDS` | 30 seconds | Longest wait per `retry` action (`retryAfter`, or a `Retry-After` in seconds from the response), also bounded by the time left |
| `MAX_ARAZZO_NESTED_WORKFLOWS` | 5 levels | Nesting depth of workflows calling other workflows through `dependsOn` or a step's or action's `workflowId` |
| `MAX_REGEX_CONTEXT_CHARS` (`services/arazzo.py`), `MAX_REGEX_CHARS`, `MAX_REGEX_STATES` | 20,000 characters, 1,000 characters, 2,000 | Arazzo `successCriteria` regex conditions match only the first 20,000 characters of the content; a pattern that is longer than 1,000 characters or expands to more than 2,000 states fails the workflow. The pattern limits also apply to `match()` and `search()` in JSONPath |
| `MAX_KB_CATALOG_CHARS`, `MAX_KB_CATALOG_SUMMARY_CHARS` | 4,000 characters, 800 characters | Length of the document catalog (file names and summaries) in the `search_knowledge_base` tool description, and of each summary in it after escaping; the catalog is sent on every model call, so past its length only the first documents are listed and the rest are counted |
| `MAX_SEARCH_QUERY_CHARS` | 500 characters | Length of `query` in `search_knowledge_base`, `web_search`, and `web_fetch`, with the rest cut |
| `MAX_QUERY_DATES` | 31 | Different dates one knowledge-base query matches at most, with the rest ignored |
| `MAX_FILTER_KEYWORD_CHARS`, `MAX_FILTER_KEYWORDS` | 1,000 characters, 50 | Length of `keyword` in `filter_and_count_records` and the number of keywords in it; past either, the tool returns an error |
| `MAX_WEB_URL_CHARS` | 8,192 characters | Length of `url` in `web_fetch`; past it, the tool returns an error |
| `MAX_MCP_CATALOG_CHARS` | 8,000 characters | Length of the MCP resource or prompt list in the `read_mcp_resource` and `get_mcp_prompt` tool descriptions (each tool separately); servers that do not fit are left out with a warning in the log |
| `MAX_TEXT_CLEANUP_CHARS` | 2,000,000 characters | HTML is truncated to this length before text is extracted from a page |
| `WEB_SEARCH_TIMEOUT_SECONDS`, `MAX_WEB_SEARCH_RESULTS` | 15 seconds, 10 results | Timeout for calls to SearXNG; a larger `max_results` on `web_search` is clamped to 10 |
| `WEB_SEARCH_READ_PAGES`, `WEB_SEARCH_READ_DEADLINE_SECONDS`, `WEB_SEARCH_PAGE_PASSAGE_CHARS` | 3 pages, 5 seconds, 1,000 characters | `web_search` reads the pages of the first 3 results inside the allowlist at the same time; pages not read within 5 seconds are skipped and the results come back anyway; the relevant passages attached to each page total at most 1,000 characters |
| `WEB_PASSAGE_CHARS` | 500 characters | Length of the passages a page's text is cut into (short neighboring blocks are joined, long blocks are split) |
| `MAX_WEB_PAGE_PASSAGE_CHARS` | 30,000 characters | How much of the start of each page's text is used to pick passages; tokenizing and ranking are not covered by `WEB_SEARCH_READ_DEADLINE_SECONDS`, and take about 0.3 seconds for 30,000 characters and 1.1 seconds for 100,000 |
| `WEB_FETCH_TIMEOUT_SECONDS` | 12 seconds | Timeout for reading a page |
| `WEB_FETCH_MAX_REDIRECTS` | 5 | Redirects followed when reading a page; every hop passes SSRF validation again and is checked against `WEB_FETCH_ALLOWED_DOMAINS` |
| `WEB_FETCH_MAX_BYTES` | 5 MiB | Response size when reading a page. Pages that `web_search` reads on its own must be `text/html`, `application/xhtml+xml`, or `text/plain`; `web_fetch` also accepts other `text/*`, JSON, XML, and responses without a content type. PDFs and other binary content return an error |
| `WEB_FETCH_MAX_CHARS` | 3,500 characters | Length of the text `web_fetch` returns |
| `MAX_LINKED_PAGE_FETCHES` | 20 times | How often per question `web_fetch` may read URLs that appear only in the text of pages, knowledge-base passages, search snippets, skills, or attachments, repeated reads included and the main agent and subagents counted together |
| `MAX_WEB_TITLE_CHARS` | 200 characters | Length of web page titles, with the rest cut |
| `MAX_OUTBOUND_FETCH_SECONDS` | 60 seconds | Total time for one URL, redirects included, when reading a page or fetching a spec |
| `MAX_INFLATED_CHUNK_BYTES` | 64 KiB | How much of a compressed response is decompressed at a time, with the decompressed content counting toward the size limits. Only gzip and deflate are accepted |
| `MAX_DATE_RANGE_CHARS` (`rag/tools.py`) | 200 characters | Length of `date_range` in `filter_and_count_records` |
| `MAX_TARGET_DATES` (`rag/tools.py`) | 31 | Dates or months `date_range` may expand to, each matched in several Gregorian and ROC-year spellings |
| `MAX_FILTER_RANGE_DAYS` (`rag/tools.py`) | 31 days | The most days a date range is expanded to one by one; use months for longer ranges |
| `MAX_FILTER_RECORDS` (`rag/tools.py`) | 50 records | Records `filter_and_count_records` returns; a larger `limit` is clamped to 50 |
| `MAX_API_TOOL_RESPONSE_BYTES` (`api/api_tools.py`) | 1 MiB | Response body limit of custom API tools; reading stops and the call returns `502` |
| `MAX_API_TOOL_TEXT_CHARS` (`api/api_tools.py`) | 4,000 characters | Text returned to the model when a custom API tool's response is not JSON (its `Content-Type` lacks `application/json`, or the content does not parse) |
| `MAX_API_TOOL_REDIRECTS` (`api/api_tools.py`), `MAX_MCP_HTTP_REDIRECTS` (`services/mcp_service.py`) | 5, 5 | Redirects that custom API tools and HTTP MCP follow, manually: redirect response bodies are never read, and every hop passes SSRF validation again. HTTP MCP, and custom API tools with methods other than `GET`, `HEAD`, and `OPTIONS`, follow only same-origin redirects; custom API tools with `GET`, `HEAD`, or `OPTIONS` drop credential headers on cross-origin redirects. The tool's or server's `timeout` setting limits the whole call, redirects included; a custom API tool that runs out of time returns `504` |
| `MAX_OAUTH_RESPONSE_BYTES`, `OAUTH_TIMEOUT_SECONDS`, `OAUTH_MAX_REDIRECTS` (`services/oauth_client.py`) | 256 KiB, 15 seconds, 3 | Response size, time limit for the whole request (redirects included), and same-origin-only redirects followed for OAuth requests (the OAuth2 client credentials token endpoint of custom API tools, and the metadata, client registration, and token endpoints of MCP OAuth); every connection passes SSRF validation |
| `MAX_CACHED_TOKENS` (`services/oauth_client.py`) | 1,000 | OAuth2 client credentials tokens cached in the process; when full, the whole cache is cleared |
| `MAX_MCP_HTTP_RESPONSE_BYTES` (`services/mcp_service.py`) | 4 MiB | Limit for one response from an HTTP MCP server |
| `MAX_MCP_STDIO_LINE_BYTES` (`services/mcp_service.py`) | 4 MiB | Limit for one JSON-RPC message line from a `stdio` MCP subprocess, the same as the HTTP response limit |
| `MCP_STDERR_TAIL_BYTES` (`services/mcp_service.py`) | 2,048 bytes | A `stdio` subprocess's stderr is drained continuously (so a full pipe cannot stall it) and only this many trailing bytes are kept, written to the server log if the subprocess exits abnormally |
| `MAX_CONCURRENT_STDIO_PROCESSES` (`services/mcp_service.py`) | 4 | `stdio` MCP subprocesses alive at once; waiting for a free slot is bounded by the server's `timeout` setting, after which the call fails |
| `MCP_DISCOVER_PROBE_TIMEOUT_SECONDS` (`services/mcp_service.py`) | 5 seconds | How long connecting waits for `server/discover` to negotiate the newer protocol (never longer than the server's `timeout`); on timeout the legacy `initialize` is used |
| `MAX_MCP_ERROR_BODY_BYTES` (`services/mcp_service.py`) | 64 KiB | When an HTTP MCP response is not `200`, the body is read up to this size to extract a JSON-RPC error; larger bodies are not parsed |
| `MAX_MCP_TOOL_PAGES` (`services/mcp_service.py`), `MAX_MCP_LIST_CHARS`, `MAX_MCP_LIST_SECONDS` | 50 pages, 4,194,304 characters, 300 seconds | Pages read through `nextCursor`, combined length, and total time for each of `tools/list`, `resources/list`, and `prompts/list`; past any of them the listing fails |
| `MAX_MCP_TOOLS`, `MAX_MCP_TOOL_CHARS`, `MAX_MCP_SERVER_TOOLS_CHARS` | 128 tools, 32,000 characters, 1,048,576 characters | Tools per MCP server, the length of one tool definition, and the combined length of a server's tool definitions; tools beyond them are not stored, and the discovery message gives the number skipped |
| `MAX_TOOL_SCHEMA_EXPANDED_CHARS`, `MAX_MCP_SERVER_EXPANDED_CHARS` | 1,048,576 characters, 8,388,608 characters | Length of MCP tool parameter definitions once `$ref`s are expanded, for one tool and for one server in total; tools beyond them are skipped as well |
| `MAX_MCP_TOOL_DEFINITIONS_CHARS` | 120,000 characters | Combined length of the tool definitions given to the model from all enabled MCP servers; the model has to search for the tools that do not fit, and a warning is logged. A single tool whose expanded parameter definition already exceeds this value is skipped at discovery |
| `MAX_MCP_SEARCH_RESULTS`, `MAX_MCP_SEARCH_RESULT_CHARS`, `MAX_MCP_SEARCH_NAMES` | 5 tools, 18,000 characters, 60 names | Tools and combined length returned by each `search_mcp_tools` call, and tool names listed when nothing matches; a definition that is too long is cut to its parameter names |
| `MAX_MCP_CATALOG_ITEMS` (`services/mcp_service.py`) | 200 items | Only the first 200 resources and the first 200 prompts of each server are kept |
| `MAX_MCP_URI_CHARS` (`services/mcp_service.py`) | 2,048 characters | Length of a resource's URI; resources with a longer one are skipped |
| `MAX_MCP_CATALOG_DESCRIPTION_CHARS` (`services/mcp_service.py`) | 500 characters | Length of the descriptions of resources, prompts, and prompt arguments, with the rest cut |
| `AUTHORIZATION_STATE_TTL_SECONDS`, `MAX_PENDING_AUTHORIZATIONS` (`services/mcp_oauth.py`) | 600 seconds, 1,000 | Time allowed between starting an MCP OAuth authorization and its callback, and pending authorizations kept in the process at once (when full, the oldest is evicted first) |
| `PROBE_TIMEOUT_SECONDS` (`services/mcp_oauth.py`) | 15 seconds | Timeout for probing the MCP server's `WWW-Authenticate` when an MCP OAuth authorization starts |
| `MAX_MCP_AUTH_CHALLENGE_CHARS` | 4,096 characters | Length of the `WWW-Authenticate` header; a longer one is ignored entirely |
| `APPROVAL_TIMEOUT_SECONDS` (`rag/tool_approval.py`) | 300 seconds | How long a tool call waits for the user's approval; a timeout counts as a denial |
| `DNS_RESOLVER_MAX_WORKERS` (`core/ssrf_protection.py`) | 32, 32, and 4 threads | SSRF validation resolves DNS in three dedicated thread pools that do not affect each other: 32 threads for URLs read by `web_fetch` and `web_search` (`DnsPool.USER_URL`), 32 for non-admins' personal API connections (`DnsPool.PERSONAL_LLM`), and 4 for endpoints configured by an admin (custom API tools, HTTP MCP, OAuth, and OpenAPI spec URLs; `DnsPool.CONFIGURED_ENDPOINT`) |
| `MAX_DNS_LOOKUPS_PER_USER` | 4 | Lookups one user can have at once in each of the first two pools |
| `DNS_RESOLVE_TIMEOUT_SECONDS` (`core/ssrf_protection.py`) | 5 seconds | Timeout for a DNS lookup, including the wait for a slot; a timeout counts as unresolvable |
| `LLM_POOL_ACQUIRE_TIMEOUT_SECONDS` (`core/llm_client.py`) | 15 seconds | Limit for waiting on an LLM connection pool slot, separate from `LLM_TIMEOUT`, so a saturated pool fails fast |
| `LLM_KEEPALIVE_EXPIRY_SECONDS` (`core/llm_client.py`) | 2 seconds | How long idle LLM connections stay in the pool; it must be shorter than the model server's keep-alive (5 seconds by default on uvicorn servers such as vLLM), or a request may go out on a connection the server is closing. Non-admins' personal connections are not reused; every call opens a new one |
| `MAX_DISCOVERED_MODELS` | 500 | Models returned by "Fetch models from API": the first 500 after sorting by name |
| `MAX_PERSONAL_LLM_CONNECTIONS` | 20 | Personal API connections per account, with `400` when creating more |
| `MAX_CONCURRENT_LLM_CONNECTION_CHECKS_PER_USER` | 2 | Connection tests and "Fetch models from API" requests one user may have running at once, with `429` for more |
| `VLLM_MODEL_LENGTH_CACHE_SECONDS` | 300 | Seconds a vLLM model's context length is cached before `/models` is read again |
| `MAX_REPLY_TEXT_CHARS`, `MAX_TOOL_CALLS_PER_REPLY` | 2,000,000 characters, 128 | Combined length of the text, thinking, and tool call arguments in one model reply, and its number of tool calls, for every connection; past either, the call fails |
| `MAX_REPLY_EXTRA_CHARS`, `MAX_REPLY_EXTRA_FIELDS` | 2,000,000 characters, 10,000 | Combined length of everything else in one reply, and how many such fields one streamed record in Chat Completions format may change, for every connection; past either, the call fails |
| `MAX_PERSONAL_LLM_RESPONSE_BYTES`, `MAX_PERSONAL_LLM_RESPONSE_SECONDS` | 32 MiB, 1,800 seconds | Total size and time of one reply on a non-admin's personal connection. These connections also refuse compressed replies |
| `MAX_PERSONAL_LLM_RECORD_BYTES`, `MAX_PERSONAL_LLM_RECORD_ITEMS`, `MAX_PERSONAL_LLM_ERROR_BYTES` | 4 MiB, 200,000, 4 KiB | Size of one record in the stream of a non-admin's personal connection, and the total number of `[`, `{`, and `,` in it; both also limit a model list as a whole. Only the first 4 KiB of an error response is read |

**Document parsing**

Admin uploads to the knowledge base and chat attachments each use their own `ExtractionLimits` (`ADMIN_UPLOAD_EXTRACTION_LIMITS` and `CHAT_ATTACHMENT_EXTRACTION_LIMITS`). Any signed-in user can send attachments, and only `MAX_ATTACHMENT_TEXT_CHARS` characters of an attachment's text are used anyway, so the attachment budget is much smaller:

| Item | Admin upload | Chat attachment |
|---|---|---|
| PDF pages sent to Vision OCR (`MAX_PDF_OCR_PAGES`) | unlimited | 20 pages |
| Total uncompressed size of a `.docx`, `.pptx`, or `.xlsx` | 200 MiB (`MAX_OOXML_UNCOMPRESSED_BYTES`) | 64 MiB (`MAX_ATTACHMENT_OOXML_UNCOMPRESSED_BYTES`) |
| OOXML members (`MAX_OOXML_MEMBERS`) | 10,000 | 10,000 |
| XML in a `.docx` or `.pptx` that is built into a DOM | 200 MiB (same as the uncompressed total) | 8 MiB (`MAX_ATTACHMENT_OOXML_XML_BYTES`) |
| Length of JSON, JSONL, YAML, and JS declarations parsed into structured records | unlimited | 2,000,000 characters (`MAX_ATTACHMENT_STRUCTURED_PARSE_CHARS`) |
| Time the parsing process may spend on one file, not counting the wait for the OCR model | 600 seconds (`MAX_UPLOAD_PARSE_SECONDS`) | 60 seconds (`MAX_ATTACHMENT_PARSE_SECONDS`) |
| Memory of the parsing process | 2 GiB (`MAX_UPLOAD_PARSE_MEMORY_BYTES`) | 1 GiB (`MAX_ATTACHMENT_PARSE_MEMORY_BYTES`) |
| Result sent back by the parsing process | 512 MiB (`MAX_UPLOAD_PARSE_RESULT_BYTES`) | 64 MiB (`MAX_ATTACHMENT_PARSE_RESULT_BYTES`) |

| Constant | Value | Description |
|---|---|---|
| `MAX_OCR_PIXELS` | 25,000,000 pixels | Pixel budget for rasterizing one page for OCR, and for image files; anything larger is reduced to a lower resolution. Images are decoded in the parsing process, and one with so many pixels that it passes that process's memory limit counts as over the parsing limit |
| `OCR_PAGE_TIMEOUT_SECONDS` | 120 seconds | How long OCR waits for one page; past it the model call is cancelled and the page counts as failed. `LLM_TIMEOUT` only counts time without new data, so it never fires while a model keeps generating |
| `DOCUMENT_SUMMARY_TIMEOUT_SECONDS` | 120 seconds | How long the document summary (AI outline) model call may take; past it the call is cancelled and the rule-based summary is used |
| `MAX_DOCUMENT_SUMMARY_CHARS` | 600 characters | Length of the model's summary, with the rest cut; the knowledge-base catalog given to the model uses only the first 600 characters of each summary too |
| `OCR_SPARSE_PAGE_MAX_CHARS`, `OCR_IMAGE_COVERAGE_RATIO` | 200 characters, 0.5 | A PDF page with under 200 characters of text (not counting whitespace) whose images cover at least half the page is treated as a scan with a text stamp and sent to OCR |
| `MAX_SECTION_PATH_CHARS` | 120 characters | Length of a chunk's section path (`section`); longer paths keep only their tail |
| `KNOWLEDGE_SEARCH_DEFAULT_RESULTS` | 5 | Chunks `search_knowledge_base` returns when no `top_k` is given (capped at `FINAL_K`) |
| `MAX_RECORD_LABEL_CHARS` | 80 characters | Length of the label value, the group name, and the sheet name in a structured record header, each; longer ones are cut and get "…", while the field value itself is never cut |
| `MAX_SUMMARY_FIELD_NAMES` | 8 | Most field names listed in the summary of structured data |
| `MAX_STRUCTURED_TEXT_CHARS`, `MAX_STRUCTURED_TEXT_EXPANSION` | 20,000,000 characters, 8 times | Length of structured data once expanded into records: 20,000,000 characters or 8 times the file size, whichever is larger; beyond it the file is handled as plain text. The plain text extracted from XLSX and PPTX files has the same limit, and beyond it counts as going over the parsing limit |
| `MAX_DOCUMENT_CHUNKS` | 50,000 | Record chunks one document may be split into; beyond it the file is handled as plain text. A document with more question-answer pairs or PDF pages than this is not split by pair or page but chunked as ordinary text |
| `MAX_RECORD_CHUNK_LINKS`, `MAX_RECORD_CHUNK_LINK_CHARS`, `MAX_RECORD_LINK_CHARS` | 50, 3,000 characters, 60,000 characters | Links attached to each record chunk and their combined length; when a record is split into many parts, the length per part drops to 60,000 characters divided by the number of parts, but not below `CHUNK_SIZE`. Links beyond them are not attached |
| `MAX_MERGED_CELL_REPEAT_CHARS` | 1,000,000 characters | Combined length of the text that merged cells repeat across rows and columns in one Word document; beyond it only the first occurrence is kept |
| `MAX_STARTUP_INDEX_ATTEMPTS` | 3 | After startup, the backend finishes incomplete document indexes in the background; a document is no longer retried automatically after the backend has ended abnormally (for example, killed for lack of memory) 3 times in a row while indexing it. Use "Rebuild index" to try again, or delete and upload it again. Normal stops and restarts do not count |
| `MAX_OOXML_COMPRESSION_RATIO` | 100 | Maximum compression ratio for a single member, or the whole file, larger than 10 MiB uncompressed (`OOXML_RATIO_CHECK_MIN_BYTES`); the same in both budgets |
| `MAX_CONCURRENT_ATTACHMENT_EXTRACTIONS` | 2 | Chat attachments (image decoding included), conversation files (creation, reads, edits, and previews), and knowledge-base document previews processed at once across the whole process, with one at a time per user; OCR is not included. The parsing process is limited to 1 GiB for chat attachments, conversation files, and PDF page images in previews, and to 2 GiB for other knowledge-base document previews |
| `MAX_PENDING_EXTRACTIONS_PER_USER`, `EXTRACTION_SLOT_WAIT_SECONDS` | 8, 120 seconds | Files one user may have being processed or waiting, and how long to wait for a process-wide slot (waiting for the user's own previous file does not count). Past either, a preview returns `429`, the model is told that a chat attachment was not read, and a file tool returns the reason to the model |
| `MAX_CONCURRENT_ATTACHMENT_OCR` | 2 | Chat attachments going through OCR at once across the whole process, with one at a time per user; the rest wait in line |
| `MAX_PARSE_ERROR_BYTES` | 1 MiB | Room a parsing process's reply has for an error message and stack trace on top of the result limit above; a larger reply counts as going over the parsing limit |
| `MAX_IDLE_PARSE_WORKERS`, `MAX_IDLE_PARSE_WORKER_BYTES` | 4, 256 MiB | A parsing process is kept once it finishes a file, but only for the same user's next file; at most 4 are kept, and the oldest is ended beyond that. One that uses more than 256 MiB of memory is ended instead. One more process that has not handled any file is prepared in the background and used when another user comes |
| `PARSE_WATCH_INTERVAL_SECONDS` | 0.1 seconds | How often a parsing process's time and memory are checked |

Documents are parsed, previewed, and edited in separate parsing processes (`app/services/parse_sandbox.py`). The backend watches them and is not affected itself:

- **Past a limit**: a process that exceeds its time or memory limit is killed. An admin upload of that file fails, the model is told that a chat attachment was not read, and a preview shows why the file cannot be previewed.
- **OpenAPI and Arazzo specs**: imports are parsed in the same kind of process, with `OPENAPI_PARSE_LIMITS` as the limits.
- **Access**: a parsing process receives only the environment variables for the system and for AskMiao settings, with `DATABASE_URL` and `TOOL_SECRETS_KEY` replaced by unusable values; on Linux kernels with Landlock it can also read only the program and the files handed to it (see [Security design: other protections](security-design_en.md#other-protections)).
- **Still done in the backend**: calling OCR models, decoding plain text files for `read_conversation_file`, and preparing web page files that open in an iframe.

OOXML files are checked before parsing, using the sizes the ZIP members declare:

- **XML total**: python-docx and python-pptx build whole XML parts into a DOM, about 15 to 30 times the XML size in memory. Which members count toward the total is decided from `[Content_Types].xml` (plus `.rels` files and `[Content_Types].xml` itself), so changing a part's file extension does not get around it. `.xlsx` files are read as a stream, so this item does not apply to them.
- **Past any OOXML budget**: an admin upload of that file fails; a chat attachment is not parsed, and the model is told that the attachment exceeded the parsing limits and was not read.

Structured data:

- **Past the length limit**: JSON, JSONL, YAML, and JS declaration attachments are not parsed into structured records and get only the linear noise cleanup. CSV and XLSX are not subject to this length limit.
- **YAML**: files with aliases (`*name`), a `%TAG` declaration, or a sexagesimal number tagged `!!int` or `!!float` are never parsed into records and are handled as plain text. Unquoted values such as `12:30` stay text and do not affect parsing.

**Agent Skills**

| Constant | Value | Description |
|---|---|---|
| `MAX_SKILL_ARCHIVE_BYTES` | 10 MiB | Size of an uploaded skill file (`.zip` or `SKILL.md`); the body limit of `POST /api/skills/upload` is this plus 1 MiB, and only admins are accepted, as for document uploads |
| `MAX_SKILL_UNCOMPRESSED_BYTES` | 50 MiB | Total uncompressed size of a skill zip, counted from the bytes actually decompressed; also the total size of an uploaded folder (`POST /api/skills/upload-folder`), whose body limit is this plus 1 MiB, again for admins only |
| `MAX_SKILL_FILES` | 500 | Files in one skill; applied to each skill when a folder is uploaded |
| `MAX_SKILL_FOLDER_FILES` | 1000 | Files in one folder upload (`POST /api/skills/upload-folder`), including skipped files such as `.git` |
| `MAX_SKILL_MD_BYTES`, `MAX_SKILL_FRONTMATTER_CHARS` | 256 KiB, 16,384 characters | Size of `SKILL.md`, and length of its YAML frontmatter; past either, the skill cannot be installed. A frontmatter that uses YAML aliases (`*name`) is refused as well |
| `MAX_SKILL_NAME_CHARS`, `MAX_SKILL_DESCRIPTION_CHARS`, `MAX_SKILL_COMPATIBILITY_CHARS` (`services/agent_skills.py`) | 64, 1,024, 500 characters | Length of `name`, `description`, and `compatibility` in `SKILL.md`; a longer `name` rejects the install, while the other two only add a warning |
| `MAX_SKILL_RESOURCE_LISTING` | 100 | Files listed to the model when a skill is activated |
| `MAX_SKILL_RESOURCE_CHARS` | 20,000 characters | The `SKILL.md` body returned on activation and each `read_skill_resource` result; the rest is truncated |
| `MAX_SKILL_CATALOG_CHARS` | 8,000 characters | Length of the skill catalog (names and descriptions) in the `activate_skill` tool description; skills that do not fit are left out with a warning in the log; a skill named with `/skill-name` in the message goes first and is always listed |
| `MAX_SKILL_SCRIPT_SECONDS` | 60 seconds | Time limit for each `run_skill_script` run; on timeout the whole process group is killed and the result's `timed_out` is `true` |
| `MAX_SKILL_SCRIPT_OUTPUT_CHARS` | 20,000 characters | How much of the script's `stdout` and of its `stderr` is kept, each; beyond it the output is truncated and `output_truncated` is set |
| `MAX_SKILL_SCRIPT_ARGS`, `MAX_SKILL_SCRIPT_ARG_CHARS` | 20 arguments, 1,000 characters | Number of command-line arguments and length of each; past either, the script does not run |
| `MAX_SKILL_SCRIPT_STDIN_CHARS` | 100,000 characters | Length of the text passed on the script's standard input; the rest is truncated |
| `MAX_CONCURRENT_SKILL_SCRIPTS` | 2 | Skill scripts running at once in the whole process; the rest wait in line |

**Accounts, logs, and rate limiting**

| Constant | Value | Description |
|---|---|---|
| `MIN_PASSWORD_CHARS` | 8 characters | Minimum password length for registration, password changes, and admin password resets |
| `MAX_PASSWORD_CHARS` | 256 characters | Password length limit for registration, login, and password changes (Argon2 cost grows with length) |
| `MAX_LOGIN_IDENTIFIER_CHARS` | 254 characters | Length limit of the user name or email used to log in |
| `MAX_CONCURRENT_PASSWORD_HASHES` | 4 | Argon2 hashes and verifications running at once, in worker threads |
| `LOGIN_ACCOUNT_TOTAL_MULTIPLIER` | 5 times | In [login throttling](#login-throttling), the threshold for one account over all source addresses, as a multiple of `LOGIN_MAX_FAILURES_PER_ACCOUNT` (25 failures with the template value) |
| `MAX_TRACKED_LOGIN_ACCOUNTS` | 10,000 | Counters for one source address on one account that login throttling keeps at once, 10,000 for existing accounts and 10,000 for unknown ones; the totals of unknown accounts are limited to 10,000 as well. At the limit only expired entries are removed |
| `MAX_REGISTRATIONS_PER_ADDRESS`, `MAX_EMAIL_CHANGES_PER_USER`, `IDENTITY_CLAIM_WINDOW_SECONDS` | 100, 20, 3,600 seconds | Registrations per source address and email changes per account; reaching the limit within this time pauses them for the same length of time with `429`. Failed attempts count too, except registrations whose password does not meet the rules. With [email turned on](#sending-email), requests for verification letters from one source address are counted separately, with the same limit |
| `MAX_REGISTRATION_ATTEMPTS_PER_EMAIL` | 20 | With email turned on, attempts per hour to complete a registration for one email address; more get `429` |
| `MAX_EMAILS_PER_RECIPIENT` | 5 | Letters one email address gets per hour, counted separately for registering, verifying the current address, and changing to a new address. Beyond that nothing is sent, the response to the request stays the same, and the log gets one line. The notice sent to the previous address after a change is not limited |
| `MAX_CONCURRENT_EMAILS`, `MAX_WAITING_EMAILS`, `SMTP_TIMEOUT_SECONDS` | 2, 100, 15 seconds | Letters sent at the same time, letters waiting to be sent, and how long to wait for the mail server to respond. When too many are waiting, new letters are dropped with a warning in the log; the notice to the previous address is still queued |
| `EMAIL_LINK_VALID_MINUTES`, `MAX_EMAIL_LINK_TOKEN_CHARS` | 60 minutes, 4,096 characters | How long a link in a letter is valid, and the longest token accepted from one |
| `MAX_USERNAME_CHARS_IN_LETTERS` | 20 characters | How much of a user name is shown in letters to an address that someone asked to use; the rest is replaced with `…` |
| `REFRESH_REUSE_GRACE_SECONDS` | 30 seconds | Using a refresh token again within this time after it was exchanged only returns `401`; using it again later ends the whole session |
| `MAX_LOG_FIELD_CHARS` | 200 characters | Length limit of one string field in the security log (such as the account name or User-Agent), and of one field in the access, model, tool, and rate-limit log lines (such as a path or error message) |
| `MAX_LOGGED_MESSAGE_CHARS` | 20,000 characters | Length limit of one log entry (time and module name included, stack trace excluded). For this and the next three limits, omitted characters are shown as `…(+N)` and omitted lines as `…(+N 行)` |
| `MAX_LOGGED_SECURITY_EVENT_CHARS` | 1,000,000 characters | Length limit of one security log entry |
| `MAX_LOGGED_TRACEBACK_LINES` | 200 lines | Stack trace lines; beyond it only the first and last 100 are kept |
| `MAX_LOGGED_TRACEBACK_LINE_CHARS` | 2,000 characters | Length limit of each stack trace line |
| `LOG_FILE_MAX_BYTES`, `LOG_FILE_BACKUP_COUNT` | 10 MiB, 5 files | Rotation size and retained backups of each of `app.log`, `security.log`, and `security-admin.log` |
| `REPEATED_EVENT_WINDOW_SECONDS`, `MAX_REPEATED_EVENT_TARGETS`, `REPEATED_EVENT_PROGRESS_COUNTS` | 60 seconds, 10 entries, 10 / 100 / 1,000 / 10,000 times | For security events that can be triggered over and over: within this time, how many entries with different content are written one by one for the same event from one account or source address; identical ones and the rest only count toward a summary, written when the time is up, with a progress entry when the count reaches 10, 100, 1,000, and 10,000 (see [Security design: two-layer log redaction](security-design_en.md#two-layer-log-redaction)) |
| `MAX_TRACKED_ADDRESSES` | 10,000 | Addresses tracked at once by each of rate limiting, login throttling, and the registration count, accounts tracked at once by the email change count, and email addresses tracked at once by each of the counts of completed registrations and of letters. Rate limiting evicts the least recently active first; the others remove only expired entries at the limit, and while the letter count has no room, new recipients get no letters |
| `MAX_RATE_LIMIT_LOGGED_PATHS` | 10 | Paths counted separately per client IP in the warning written when a rate-limit window ends; other paths only add to the total |
| `MALFORMED_REQUEST_LOG_INTERVAL_SECONDS` | 60 seconds | How often, at most, a line is logged for HTTP requests that cannot be parsed (such as oversized headers), without a stack trace |

## Removed settings

Ignored if left in `.env`; safe to delete:

| Variable | Removed in | Replacement |
|---|---|---|
| `SIMILARITY_THRESHOLD` | 9.1.0 | Used only by the removed standalone vector search; the hybrid retrieval path never applied it, and relevance is always judged by `RERANK_RELEVANCE_THRESHOLD` |
| `LLM_API_BASE`, `MODEL_NAME`, `AVAILABLE_MODELS`, `FOUNDRY_API_KEY`, `FOUNDRY_ENDPOINT`, `FOUNDRY_DEPLOYMENT` (and the old `AZURE_OPENAI_*` names), `OPENAI_API_KEY`, `OPENAI_API_BASE`, `OPENAI_VISION_MODEL`, `ANTHROPIC_API_KEY`, `ANTHROPIC_API_BASE`, `ANTHROPIC_MAX_TOKENS`, `GEMINI_API_KEY`, `GEMINI_API_BASE`, `GEMINI_VISION_MODEL`, `EXTERNAL_TAGS_URL`, `ADD_NGROK_HEADER` | 8.0.0 | Document summaries and OCR of scanned PDFs use the shared connections an admin chooses under "Admin → System models"; see [system models](#system-models). `GET /api/tags` is removed as well |
| `ADMIN_API_KEY` | 6.0.0 | No route ever used it; admin endpoints rely on the account's `is_admin` flag in the database |
| `ENABLE_BATCH_ACCUMULATION`, `BATCH_ACCUMULATOR_SIZE` | 6.0.0 | The embedding batch accumulator was never wired into the upload flow and has been deleted |
| `BASE_URL` | 6.0.0 | Used only by the deleted `healthcheck.py`; for health checks, request `GET /health` directly |
| `JWT_SECRET_KEY`, `JWT_ALGORITHM` | 4.0.0 | Tokens are always signed RS256 with the RSA keys in `backend/keys/`; the HS256 fallback is gone |
| `HYBRID_ALPHA`, `NORMALIZATION` | 3.0.0 | Standard RRF fusion with `RRF_K` |
| `FINAL_THRESHOLD` | 3.0.0 | `RERANK_RELEVANCE_THRESHOLD` |
| `DOCUMENTS_PATH` | 3.0.0 | Chunks live in the `rag_chunks` table |
| `ENABLE_AUTO_REINDEX`, `ENABLE_AUTO_REINDEX_TASK`, `REINDEX_HOURS` | 3.0.0 | Indexes are reconciled against the database at startup, so scheduled rebuilds are unnecessary |
| `TRANSFORMERS_CACHE`, `HUGGINGFACE_HUB_CACHE` | 3.0.0 | `HF_HOME` or `HF_HUB_CACHE` |
| `AZURE_OPENAI_API_VERSION` | 2.0.0 | The Azure OpenAI v1 endpoint |

## Domain profile

The JSON file at `DOMAIN_PROFILE_PATH` (the template value means `backend/config/domain_profile.json`) holds deployment-specific domain data and is validated strictly at startup: a missing field, an unknown field, or an empty string stops the backend.

```json
{
  "domain_words": ["補休", "育嬰留停", "免刷卡"],
  "record_date_fields": ["timestamp", "timestampTitle"],
  "record_label_fields": ["title", "name", "author", "id"],
  "record_ignore_fields": ["embedcode", "svg", "icon", "rawhtml", "path", "base64", "style", "imagedata", "svgdata"],
  "summary_fallback": {
    "chat_member_noise_words": ["All", "收到", "好的"],
    "chat_topic_keywords": ["Agent", "部署", "會議"],
    "boilerplate_line_prefixes": ["copyright", "all rights reserved", "www."]
  }
}
```

| Field | Purpose |
|---|---|
| `domain_words` | Domain terms added to the jieba dictionary so BM25 keeps them whole; changing them rebuilds BM25 automatically |
| `record_date_fields` | Field names that hold the publish date in structured records (content formatted as "field: date"); `filter_and_count_records` matches dates only in these fields, falling back to the full text for records without them |
| `record_label_fields` | Label fields for structured records: the first top-level field with a value is appended to the record header and stored as `label` in the chunk metadata; may be an empty array, in which case headers carry no label |
| `record_ignore_fields` | Field names (case-insensitive) dropped entirely when parsing structured records, such as embedded HTML, icons, or styles; Base64 images and SVGs inside values need not be listed, since they are always replaced by placeholders |
| `summary_fallback.chat_member_noise_words` | When the LLM summary fails and rule-based summaries take over, words in chat logs that are not member names |
| `summary_fallback.chat_topic_keywords` | Keywords the rule-based summary uses to detect chat log topics |
| `summary_fallback.boilerplate_line_prefixes` | Lines starting with these prefixes (case-insensitive) are treated as footer or copyright noise |

## Calibrating the relevance threshold

The template's `RERANK_RELEVANCE_THRESHOLD=0.02` was calibrated on short social posts, and the best threshold varies widely between datasets: on the built-in enterprise benchmark the positives' top rerank probabilities have a median of about 0.87, yet half of the near-domain negatives also score above 0.12, up to 0.74; on short social posts the positives' median is only 0.37 and a tenth fall below 0.12 (see [ADR-0007](adr/0007-han-ngram-bm25-and-passage-level-evaluation_en.md)). Once your real documents are uploaded, calibrate with your own golden set:

1. **Prepare a golden set**: JSONL with one question per line; `relevant_sources` lists the file names that should be found, and questions the knowledge base cannot answer use an empty list as negatives. See [`backend/eval/retrieval_golden.example.jsonl`](../backend/eval/retrieval_golden.example.jsonl) for the format.

   ```json
   {"query": "特休假的天數如何依年資計算？", "relevant_sources": ["員工手冊.pdf"]}
   {"query": "公司附近有推薦的午餐餐廳嗎？", "relevant_sources": []}
   ```

   To see chunk-level ranking quality, add the optional `relevant_passages`: short verbatim snippets that identify the answer (a distinctive 10 to 25 characters from one sentence, not spanning lines); any knowledge base chunk containing one of them counts as relevant:

   ```json
   {"query": "年資兩年半可以休幾天特休？", "relevant_sources": ["員工手冊.pdf"], "relevant_passages": ["滿 2 年未滿 3 年：10 日"]}
   ```

   **Generating questions**: `scripts/generate_questions.py` takes chunks from each knowledge base document in turn, has the model you name write one Traditional Chinese question per chunk with the passage that answers it, and then checks three things: the passage is in the document word for word, the question makes sense to someone who has not read the document, and the passage really answers it. Questions that fail are dropped. The model also puts the year or version from the file name into the question, which tells old and new editions apart.

   ```bash
   python scripts/generate_questions.py --output data/generated.jsonl --count 50 \
     --provider vllm --api-base http://<vLLM host>:8000/v1 --model <model name> \
     --reasoning-effort low --concurrency 6 --seed 1
   ```

   - **Content is sent out**: the chosen chunks go to the service at `--api-base`, so use a model you host yourself for internal documents. The output contains document text; keep it out of public repositories (`data/` is already ignored).
   - **Reading the scores**: on the built-in documents, batches of 60 generated questions reached hit@1 of 0.95 to 0.98, against 0.94 for the 119 questions written by hand, so the gap is small. Every generated question was found within the first 5 results, though, while 4% of the handwritten ones were not. Add short forms, English abbreviations, and very casual wording yourself, and negatives too.
   - **Check the questions that did not rank first**: when another document holds the same answer, finding that one counts as a miss, which was the case for 6 of 9 such questions in our test. Run the evaluation with `--output`, look in `per_query` for questions whose `first_hit_rank` is not 1, and add the documents that do hold the answer to `relevant_sources`.

2. **Compare thresholds**: run the command below in `backend/`. The evaluation runs read-only on a copy of the index and can run alongside the backend; it refuses to run when the index disagrees with the database or the tokenizer signature differs, so start the backend once to reconcile first.

   ```bash
   python scripts/evaluate_retrieval.py --golden eval/retrieval_golden.jsonl --k 1 3 5 --relevance-thresholds 0.1 0.2 0.3 0.4
   ```

3. **Read the report**: it lists MRR, hit@k, recall@k, and the negative rejection rate for the current threshold, then compares every candidate threshold over the same rerank pass; with labelled snippets it also lists chunk-level precision@k, nDCG@k, recall@k, MRR, and candidate recall. Higher thresholds reject more negatives but may miss positives; pick the value that balances the two. Low candidate recall means the answer never reached the reranker (check BM25 tokenization or raise `TOP_K`); high candidate recall with poor ranks is a reranker judgement problem.
4. **Apply it**: set the chosen value as `RERANK_RELEVANCE_THRESHOLD` in `.env` and restart the backend.
5. **No-data floor**: `RERANK_BEST_RELEVANCE_THRESHOLD` only acts when even the best chunk of a search scores low, so it costs positives less than raising the threshold does. To compare floors, override it with an environment variable in front of the command (process environment variables take precedence over `.env`), for example `RERANK_BEST_RELEVANCE_THRESHOLD=0.1 python scripts/evaluate_retrieval.py --golden eval/retrieval_golden.jsonl --k 1 3 5`, and compare the negative rejection rate and hit@k; the report prints the floor it used at the top.

Other options: `--min-mrr 0.6` or `--min-passage-ndcg 0.8` exits with code 1 when the metric falls short, which suits CI; `--output report.json` writes the full results.

**Comparing retrieval settings or models**: `--corpus` builds a knowledge base from the files in a directory the same way uploads do, on a temporary SQLite database and temporary indexes that are deleted afterwards, without connecting to the production database; retrieval parameters and models come from `.env`, and environment variables set before the command override them for comparison. The built-in benchmark has 15 fictional company documents (one of them a PDF and one a DOCX) and Taiwan's Mass Rapid Transit Act, with 119 positive and 54 negative cases:

```bash
python scripts/evaluate_retrieval.py --corpus eval/corpus --golden eval/corpus_golden.jsonl --k 1 3 5
```

**Evaluating the final answers**: `scripts/evaluate_answers.py` also builds a temporary knowledge base from `--corpus`, then runs the full research loop with the model you name, and grades each answer on its facts, citations, whether it searched the knowledge base, and a judge model; see [Document Processing & Retrieval: answer evaluation](retrieval_en.md#hybrid-retrieval-and-reranking) for how.

- **Model connection**: comes from the arguments, not from the API connections in the database; when a key is needed, put it in an environment variable and pass the variable's name with `--api-key-env`.
- **Must be given explicitly**: the number of runs per question, the number of questions asked at once, the judge model, whether the web may be used (`--allow-web`), and whether web tools are disabled after internal data is read (`--block-web-after-kb`); none of them is taken from `.env`.

```bash
python scripts/evaluate_answers.py --corpus eval/corpus --golden eval/answer_golden.jsonl \
  --provider vllm --api-base http://<vLLM host>:8000/v1 --model <model name> \
  --mode research --reasoning-effort medium --runs 3 --concurrency 6 \
  --allow-web false --block-web-after-kb true \
  --judge-model <model name> --judge-reasoning-effort low --output answers.json
```

To evaluate web behavior, `.env` or the environment must have `WEB_SEARCH_ENDPOINT` (the SearXNG `/search` URL); use the web question set `eval/answer_web_golden.jsonl`, and pass `--allow-web true`; to keep the web available after a knowledge-base search, set `--block-web-after-kb` to `false`. Web question results shift as the search engines change, so compare before and after a change within the same run.

`--only` runs just the questions containing the given text, which is handy for checking a few questions after a change; `--min-pass-rate 0.95` exits with code 1 when the overall pass rate falls short.

The report also lists the maximum time and rounds, the time to the first character, web searches and repeated searches, the share of knowledge-base questions that also went to the web, and the share of answers with numbers not found in the cited text. For the last it also lists the sentences, including sentences that use a calculation, so check them by hand. "Sometimes passes" means the same question gave different results across runs; for hard facts such as numbers and deadlines, run 10 times or more before drawing conclusions.

**Evaluating agent mode**: `scripts/evaluate_agent.py` builds the knowledge base the same way and runs the agent question set `eval/agent_golden.jsonl`. It covers:
- multi-step tasks that need a plan and a file, comparisons suited to subagents, and requests that lack information and call for a question;
- questions and small talk that should be answered directly, and tasks the knowledge base cannot support;
- multi-turn conversations where the second question builds on the first, and questions paired with organization or personal instructions.

Each case gets its own conversation in the temporary database, so the conversation file tools can be tested. When the model calls `ask_user`, it is answered with the case's `answers` in order, or with 「沒有其他補充，請依你的判斷繼續。」 ("nothing to add, use your judgment") when none is left; every tool that needs approval is approved.

A case passes only when:
- every check listed in its `expect` holds: facts in the answer or the files, the file format, no tools, no file, whether the instructions were followed, and whether the answer cites its sources;
- the judge model, reading the `rubric`, decides the task was done (for tasks the knowledge base cannot support, the judge must decide the answer says nothing was found). The judge also sees the text the assistant cited, and details outside the rubric that can be found there are not penalized.

The report also shows:
- whether planning and asking matched the expectation, and whether delegation cases delegated;
- whether the instructions handed to subagents stand on their own, judged one by one by the judge model;
- whether the second question of a multi-turn case searched the knowledge base and cited it, and the share of answers that end with their own list of sources;
- turns, tool calls, and repeated knowledge-base queries.

The arguments are the same as for `evaluate_answers.py`; `--mode` is usually `agent`, and `--only` matches case names:

```bash
python scripts/evaluate_agent.py --corpus eval/corpus --golden eval/agent_golden.jsonl \
  --provider vllm --api-base http://<vLLM host>:8000/v1 --model <model name> \
  --mode agent --reasoning-effort medium --runs 3 --concurrency 2 \
  --allow-web true --block-web-after-kb false \
  --judge-model <model name> --judge-reasoning-effort low --output agent.json
```

## Frontend environment variables

The frontend works without a `.env`: the API base defaults to the relative path `/api`, which the Vite dev server (port 3000) proxies to `http://127.0.0.1:8001`, so the browser never goes cross-origin and the backend needs no CORS setup.

| Variable | When unset | Description |
|---|---|---|
| `VITE_API_BASE` | `/api` | API base; `/api` is appended to the path automatically. With an absolute URL (such as `http://localhost:8001`) the browser calls the backend directly, so the backend's `ALLOWED_ORIGINS` must include the frontend origin; the value is also the target of the Vite `/api` proxy. Its origin is written into the [CSP](#build-time-csp) at build time, so changing it requires a rebuild. When the host name contains `devtunnels.ms`, the port is dropped from request URLs (`frontend/src/services/api.ts`) |
| `VITE_API_URL` | — | Used only when `VITE_API_BASE` is unset; same format. When it is an absolute URL, its origin is likewise written into the CSP at build time |
| `PORT` | `3000` | Vite dev server port (`bun run preview` always uses 3000) |
| `GENERATE_SOURCEMAP` | emitted | Emit source maps in builds; only `false` turns them off |

`frontend/.env.example` uses the direct mode: `VITE_API_BASE=http://localhost:8001` with `PORT=3001`, an origin already in the backend's default `ALLOWED_ORIGINS`.

The Vite dev and preview servers always listen on `localhost` only (set in `frontend/vite.config.js`, not by an environment variable) and send `X-Frame-Options: DENY` and `Content-Security-Policy: frame-ancestors 'none'; img-src 'self' data: blob:`; `/__open-in-editor` answers loopback clients only. To serve devices on the LAN, build with `bun run build`, serve the output from a real web server, and send the same anti-framing headers there.

### Build-time CSP

`bun run build` writes a CSP into `index.html` as a `<meta http-equiv="Content-Security-Policy">` tag (`frontend/vite.config.js`), so even when the web server sets no CSP, injected HTML cannot run scripts. The dev server needs inline HMR scripts, so this applies to builds only. It contains:

- **Defaults**: `default-src 'self'`, `object-src 'none'`, `base-uri 'none'`, and `form-action 'self'`.
- **Scripts and styles**: only same-origin files plus the SHA-256 hashes of the inline scripts and styles in `index.html` (the anti-framing guard and theme initialization).
- **Images**: only `'self'`, `data:`, and `blob:`.
- **`connect-src` and `frame-src` (the iframe of web page previews)**: `'self'` plus the origins of absolute URLs in `VITE_API_BASE` and `VITE_API_URL`, without the port when the host name contains `devtunnels.ms`.

A `<meta>` CSP cannot set `frame-ancestors`, so the web server that serves the build must still send an anti-framing header (`X-Frame-Options: DENY` or `Content-Security-Policy: frame-ancestors 'none'`).