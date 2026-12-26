# API 連線 `/api/llm-connections`

[繁體中文](llm-connections.md) | [English](llm-connections_en.md)

> 通用約定、權限層級與錯誤格式見 [API 參考](../api.md)。

帳號自己的個人連線（需要登入）。連線物件：

| 欄位 | 說明 |
|---|---|
| `id`、`name`、`provider`、`api_base`、`models` | 連線 ID、名稱、供應商（`openai`、`anthropic`、`gemini`、`foundry`、`ollama`、`vllm`、`cloudflare`、`openrouter`、`perplexity`、`groq`）、API 位址、模型清單 |
| `max_output_tokens` | 輸出 token 上限（Claude、vLLM、Cloudflare、OpenRouter、Perplexity 與 Groq 使用），未設定為 `null` |
| `omit_reasoning_effort` | 是否不送推理程度；只有 `openai` 能為 `true`，其他供應商一律 `false` |
| `has_api_key` | 是否已設定金鑰；金鑰本身不會回傳 |
| `scope` | `personal` 或 `shared` |
| `created_at`、`updated_at` | 建立與最後更新的時間 |
| `allowed_user_ids` | 只出現在 [共用 API 連線](admin.md#共用-api-連線) 的回應：`null` 為所有帳號 |

- **`GET /api/llm-connections/providers`**：`{"providers": [{provider, label, api_base, models, requires_api_key, uses_max_output_tokens, can_omit_reasoning_effort}]}`，前端新增連線時預先填入。
- **`GET /api/llm-connections`**：`{"personal": [連線物件], "shared": [共用連線物件]}`，共用連線的格式見 [`GET /api/chat/models`](chat.md#get-apichatmodels)。
- **`POST /api/llm-connections`**：主體為 `name`、`provider`、`api_base`、`api_key`（選填）、`models`、`max_output_tokens`（選填）、`omit_reasoning_effort`（選填，預設 `false`），成功回傳 `201` 與連線物件。
  - 每個帳號最多 20 個個人連線，超過時回傳 `400` `每位使用者最多 20 個個人 API 連線，請先刪除不用的連線`。
  - 處理期間帳號被刪除時回傳 `401` `這個帳號已不存在`。
- **`PUT /api/llm-connections/{connection_id}`**：只更新有帶的欄位。
  - `name`、`provider`、`api_base`、`models`、`omit_reasoning_effort` 不可設為 `null`，否則回傳 `400` `這些欄位不可設為空值：<欄位>`。
  - 不帶 `api_key`（或為 `null`）即沿用已儲存的金鑰，空字串回傳 `422`。
  - 變更 `provider` 或 `api_base` 而沒有帶新金鑰時，已儲存的金鑰會清除，需要金鑰的供應商因此回傳 `400` `這個供應商需要 API 金鑰；變更供應商或 API 位址後不會沿用原本的金鑰，請重新輸入`。
  - 不是本人的連線，或處理期間已被刪除的連線，回傳 `404`。
- **`DELETE /api/llm-connections/{connection_id}`**：刪除連線與金鑰。
- **`POST /api/llm-connections/{connection_id}/test`**：主體 `{"model_name": "gpt-6-sol"}`，以該模型送出一則很短的訊息。
  - 成功回傳 `{"ok": true, "reply": "OK"}`，失敗回傳 `{"ok": false, "error": "原因"}`（狀態碼仍為 `200`）。
  - 連線不存在或無權測試時回傳 `404` `找不到這個 API 連線`；`model_name` 不在該連線的模型清單內時回傳 `400` `這個 API 連線沒有提供此模型`。
  - vLLM 連線另外附上一個測試用工具，確認伺服器已開啟工具呼叫；Cloudflare、OpenRouter、Perplexity 與 Groq 連線也附上這個工具。
- **`POST /api/llm-connections/discover-models`**：主體 `provider`、`api_base`，加上 `api_key` 或 `connection_id`。回傳 `{"models": [...]}`（排序後最多 500 個），失敗時回傳 `400` 與原因。
  - `connection_id` 只在 `provider` 與 `api_base` 都與該連線相同時沿用它已儲存的金鑰，否則不帶金鑰查詢。個人連線限本人，共用連線限管理員，連線不存在或無權使用時回傳 `404` `找不到這個 API 連線`。
  - 依供應商查詢 OpenAI 相容的 `{api_base}/models`（OpenRouter 只列出支援工具呼叫的模型）、Gemini 的 `/v1beta/openai/models`、Claude 的 Models API、Ollama 的 `/api/tags` 或 Cloudflare 的 `/ai/models/search`；Foundry 無法列出部署，回傳 `400`。
  - 一般帳號的查詢同樣只能連到公開位址。逾時為 `LLM_TAGS_TIMEOUT`。

測試與模型查詢合計每個帳號同時最多 2 個，超過時回傳 `429` `每位使用者最多同時進行 2 個連線測試或模型查詢，請等待目前的完成`。每次的總時間不超過 `LLM_TIMEOUT`。

儲存時檢查下列條件，不符合時回傳 `400` 與原因；欄位格式錯誤回傳 `422`：

- `openai`、`ollama`、`vllm` 以外的供應商必須有金鑰。
- Foundry 上的 Claude 部署必須設定 `max_output_tokens`，並使用 `*.services.ai.azure.com` 端點。
- Cloudflare 必須設定 `max_output_tokens`，`api_base` 必須是 `https://api.cloudflare.com/client/v4/accounts/<帳號 ID>/ai/v1`。
- Groq 必須設定 `max_output_tokens`。
- 一般帳號的 `api_base` 必須能解析到公開位址。