# AskMiao 設定參考

[繁體中文](configuration.md) | [English](configuration_en.md)

> 後端 `backend/.env` 與前端 `frontend/.env` 每個設定的預設值與實際作用。設定以 `backend/app/core/config.py` 的 `Settings` 為準，範本見 [`backend/.env.example`](../backend/.env.example)。

## 讀取規則

- **來源**：後端讀取 `backend/.env`（與啟動目錄無關），行程環境變數優先於 `.env`。不認得的鍵會忽略，已移除的舊設定留在 `.env` 中不會出錯。
- **必填設定沒有預設值**：缺少任一項時，後端啟動時以 `Field required` 錯誤結束，並列出缺少的欄位。
- **數值範圍與格式**：限制寫在後面各節（例如 `≥ 1`、`0~1`），超出範圍或格式不符同樣無法啟動。
- **布林值**：`true` / `false`、`1` / `0`、`yes` / `no` 都可以。
- **相對路徑**：`DATA_DIR`、`UPLOAD_DIR`、`FAISS_INDEX_PATH`、`BM25_INDEX_DIR`、`METADATA_PATH`、`HF_HOME`、`HF_HUB_CACHE`、`SENTENCE_TRANSFORMERS_HOME`、`DOMAIN_PROFILE_PATH`、`JIEBA_DICTIONARY`、`SKILLS_DIR`、`LOG_DIR` 的相對路徑以 `backend/` 為基準。`DATABASE_URL` 不在此列，SQLite 的相對路徑依啟動目錄而定。
- **程式預設值與範本值**：「程式預設值」是 `.env` 未設定時的值，「範本值」是 `backend/.env.example` 建議的值；兩者不同時以你的 `.env` 為準。

## 必填設定

下列 28 個設定沒有預設值，缺少任一項後端就無法啟動；`ENABLE_WEB_SEARCH=true` 時另需 `WEB_SEARCH_ENDPOINT`，`EMAIL_ENABLED=true` 時另需郵件伺服器的設定。限制與細節見各設定所屬的章節。

| 變數 | 範本值 | 說明 |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg2://askmiao_app:your_app_db_password_here@localhost:5432/chatbot` | 資料庫連線字串，見 [資料庫](#資料庫) |
| `TOOL_SECRETS_KEY` | `your_tool_secrets_key_here` | 加密憑證的 Fernet 金鑰；範本值無效，必須換成自行產生的金鑰，指令見 [工具憑證加密](#工具憑證加密) |
| `ALLOW_REGISTRATION` | `false` | 是否開放自行註冊，見 [註冊與建立帳號](#註冊與建立帳號) |
| `EMAIL_ENABLED` | `false` | 是否寄信驗證使用者的電子郵件，見 [寄信](#寄信) |
| `LOGIN_MAX_FAILURES_PER_ACCOUNT` | `5` | 同一來源位址對同一帳號的登入失敗門檻，見 [登入失敗節流](#登入失敗節流) |
| `LOGIN_MAX_FAILURES_PER_ADDRESS` | `20` | 同一來源位址的登入失敗門檻 |
| `LOGIN_FAILURE_WINDOW_SECONDS` | `900` | 計算登入失敗次數的視窗秒數 |
| `LOGIN_LOCKOUT_SECONDS` | `900` | 達到門檻後暫停登入的秒數 |
| `COOKIE_SECURE` | `false` | Cookie 是否帶 `Secure` 屬性；以 HTTPS 提供服務時必須為 `true`，見 [認證與權杖](#認證與權杖) |
| `HOST` | `127.0.0.1` | `python main.py` 的監聽位址，見 [伺服器與執行環境](#伺服器與執行環境) |
| `RELOAD` | `false` | 程式碼變更時是否自動重新載入 |
| `ENABLE_API_DOCS` | `false` | 是否提供互動式 API 文件 |
| `LOG_DIR` | `logs` | 日誌目錄 |
| `ENABLE_WEB_SEARCH` | `true` | 是否提供聯網工具，見 [Agent 與聯網工具](#agent-與聯網工具) |
| `WEB_SEARCH_ENDPOINT` | `http://127.0.0.1:18888/search` | SearXNG 的搜尋網址，`ENABLE_WEB_SEARCH=true` 時必填 |
| `CONVERSATION_HISTORY_MESSAGES` | `6` | 帶入的前文訊息數 |
| `WEB_FETCH_ALLOWED_DOMAINS` | `*` | 讀取網頁的網域白名單 |
| `BLOCK_WEB_TOOLS_AFTER_KB` | `false` | 讀過內部資料後是否停用聯網工具 |
| `RRF_K` | `60` | RRF 融合常數，見 [檢索、重排與切塊](#檢索重排與切塊) |
| `RERANK_RELEVANCE_THRESHOLD` | `0.02` | 重排機率門檻 |
| `RERANK_BEST_RELEVANCE_THRESHOLD` | `0.065` | 查無下限 |
| `TOP_K` | `30` | 向量與 BM25 各自取回的候選數 |
| `RERANK_TOP_K` | `20` | 送進重排的候選數 |
| `RERANK_WEIGHT` | `0.85` | 排序時重排機率的權重 |
| `FINAL_K` | `8` | 通過門檻後最多保留的片段數 |
| `CHUNK_SIZE` | `300` | 切塊長度（字元） |
| `CHUNK_OVERLAP` | `100` | 相鄰片段的重疊字元數 |
| `DOMAIN_PROFILE_PATH` | `config/domain_profile.json` | 領域設定檔路徑，見 [領域設定檔](#領域設定檔) |
| `SKILLS_DIR` | `data/skills` | Agent Skills 的技能檔案目錄，見 [儲存路徑與上傳](#儲存路徑與上傳) |

## LLM 供應商與模型

聊天只使用帳號可用的 [API 連線](#api-連線)，文件摘要與掃描 PDF 的 OCR 使用管理員指定的 [系統模型](#系統模型)。`.env` 不放任何模型商的位址或金鑰，只有套用到所有 LLM 呼叫的設定：

| 變數 | 程式預設值 | 範本值 | 說明 |
|---|---|---|---|
| `LLM_TIMEOUT` | `120` | `120` | 建立連線或兩段資料之間最多等待的秒數，套用到聊天、連線測試、文件摘要與 PDF OCR。所有呼叫都以串流接收，模型持續有輸出就不會逾時。連線測試與「從 API 取得模型」的總時間也以此值為限；等待連線池名額另有固定的 15 秒上限（見 [資源上限](#資源上限)） |
| `LLM_TAGS_TIMEOUT` | `10` | — | 「從 API 取得模型」查詢模型清單的逾時秒數 |
| `OLLAMA_TEMPERATURE` | 空 | `0.3` | 所有 Ollama 連線的 `temperature`，未設定時使用模型預設值 |
| `OLLAMA_NUM_PREDICT` | 空 | `2048` | 所有 Ollama 連線的 `num_predict`，未設定時使用模型預設值 |
| `OLLAMA_NUM_CTX` | 空 | 註解範例 | 所有 Ollama 連線的 `num_ctx`（上下文長度，≥ 1），未設定時使用模型預設值；檢索內容較長時預設值可能不夠 |

### API 連線

每個帳號對話時只能使用兩種連線，模型選單依連線分組：

- **個人連線**：帳號在「個人資料 → 我的 API 連線」自己建立，只有本人看得到、用得到，每個帳號最多 20 個。
- **共用連線**：管理員在「管理後台 → 共用 API 連線」建立，並指定可使用的帳號：所有帳號（包含之後自行註冊的帳號），或只限勾選的帳號。沒被指定的帳號在模型清單裡看不到它。

| 欄位 | 說明 |
|---|---|
| 供應商 | `openai`（OpenAI 或相容的 API）、`anthropic`、`gemini`、`foundry`、`ollama`、`vllm`、`cloudflare`（Workers AI）、`openrouter`、`perplexity`、`groq`；呼叫方式見 [供應商路由](#供應商路由) |
| API 位址 | 例如 `https://api.openai.com/v1`、`https://api.anthropic.com`、`https://<資源名稱>.services.ai.azure.com`、`https://ollama.com`、`http://<主機>:8000/v1`（vLLM） |
| API 金鑰 | OpenAI 相容服務、Ollama 與 vLLM 選填，其他供應商必填。以 `TOOL_SECRETS_KEY` 加密存放，儲存後不會再從 API 讀出。編輯時留空即沿用原值，但變更供應商或 API 位址時要重新輸入 |
| 模型 | 這個連線可選的模型名稱（Foundry 為部署名稱），最多 50 個 |
| 輸出 token 上限 | Claude 直接連 Anthropic 時選填：留空時使用 Models API 查到的模型輸出上限，有填時與它取較小值；Foundry 上的 Claude 部署查不到模型上限，必填。Claude 的思考也計入這個上限，設得太小時回答會被截斷。vLLM 選填，見 [連接 vLLM](#連接-vllm)；Cloudflare 必填，見 [連接 Cloudflare Workers AI](#連接-cloudflare-workers-ai)；Groq 必填，OpenRouter 與 Perplexity 選填，見 [連接 OpenRouter、Perplexity 或 Groq](#連接-openrouterperplexity-或-groq) |
| 不送推理程度 | 只有 `openai` 有這個選項，預設不勾選。服務因為 `reasoning_effort` 拒絕請求時勾選，例如模型只接受部分程度；勾選後對話、連線測試與系統模型都不送這個參數，由服務決定，聊天頁的推理程度選單也會停用 |

新增連線時，表單依供應商預先帶入官方 API 位址與下列模型清單，可以再增刪：

| 供應商 | 預先帶入的模型 |
|---|---|
| OpenAI | `gpt-6.1-sol`、`gpt-6-sol`、`gpt-6-luna`、`gpt-6-astra`、`gpt-5.6-sol`、`gpt-5.6-luna`、`gpt-5.6-terra`、`gpt-5.4`、`gpt-5.4-mini` |
| Anthropic | `claude-opus-5-6`、`claude-fable-5-2`、`claude-sonnet-5-6`、`claude-haiku-5-5`、`claude-opus-5-5`、`claude-fable-5-1`、`claude-sonnet-5-5`、`claude-opus-5`、`claude-sonnet-5`、`claude-opus-4-8`、`claude-haiku-4-5` |
| Gemini | `gemini-4-argon`、`gemini-3.8-flash`、`gemini-3.6-flash`、`gemini-3.5-flash-lite`、`gemini-3.1-flash-lite` |
| Cloudflare Workers AI | `@cf/google/gemma-4-26b-a4b-it`、`@cf/openai/gpt-oss-120b`、`@cf/openai/gpt-oss-20b`、`@cf/qwen/qwen3.8-27b`、`@cf/zai-org/glm-4.7-flash` |
| OpenRouter | `anthropic/claude-sonnet-5.6`、`openai/gpt-6.2-sol`、`openai/gpt-6-luna`、`google/gemini-3.8-flash`、`x-ai/grok-4.7`、`qwen/qwen4-max`、`mistralai/mistral-large-4-0`、`google/gemma-4-26b-a4b-it` |
| Perplexity | `anthropic/claude-sonnet-5-6`、`openai/gpt-6.2-sol`、`openai/gpt-6-luna`、`google/gemini-3.8-flash`、`xai/grok-4.7`、`perplexity/glm-5.3-flash`、`perplexity/kimi-k3` |
| Groq | `openai/gpt-oss-120b`、`openai/gpt-oss-20b`、`qwen/qwen3.8-27b` |

一般帳號的個人連線只能指向可從網際網路解析的公開位址：建立與修改時檢查，每次呼叫也經 SSRF 檢查並固定到核可的 IP（與自訂 API 工具相同，見 [ADR-0002](adr/0002-external-tools-and-outbound-safety.md)）。管理員的個人連線與共用連線不受此限制，內部網路的服務（例如本機的 Ollama 或 vLLM）請由管理員設為共用連線。

刪除帳號時，該帳號的個人連線一併刪除，並從共用連線的名單移除。

### 系統模型

管理員在「管理後台 → 系統模型」替兩個用途各指定一條共用連線、其中一個模型與思考程度，存放在資料庫的 `system_models` 資料表：

| 用途 | 何時呼叫 | 未指定時 |
|---|---|---|
| 文件摘要 | 上傳文件、重新產生摘要，以及重建索引時替還沒有摘要的文件產生摘要 | 改用規則產生摘要，不呼叫模型 |
| 掃描 PDF 與圖片辨識（OCR） | 知識庫上傳與重建索引的圖片（PNG、JPEG、WebP），以及知識庫上傳、重建索引與聊天附件中，沒有文字層或文字判定為亂碼的 PDF 頁面；模型須支援圖片輸入 | 掃描頁標示為無可提取的文字；整份 PDF 都沒有文字時拒絕上傳；圖片拒絕上傳 |

- 只能指定共用連線，費用算在該連線上。聊天附件的 OCR 也用這裡的模型，每份附件最多送 `MAX_PDF_OCR_PAGES` 頁（見 [資源上限](#資源上限)）。
- 思考程度必填，選項與聊天相同（`none`、`minimal`、`low`、`medium`、`high`、`xhigh`、`max`），依供應商對應後傳給模型，介面上停用該模型不支援的檔位；連線勾選「不送推理程度」時不必選。加入這個欄位前已有的指定，升級後為 `none`。
- 思考程度越高越慢：Ollama 上的思考模型（例如 qwen3.5、gemma4）不關閉思考時，產生一份摘要可能超過 `LLM_TIMEOUT`，小型本機模型建議選 `none`（Ollama 會送 `think: false`）。
- 共用連線被刪除，或編輯後不再提供指定的模型時，該用途自動取消指定；連線的金鑰無法解密（例如更換了 `TOOL_SECRETS_KEY`）時視同未指定，並記錄警告。
- 端點見 [API 參考：系統模型](api/admin.md#系統模型)。

### 供應商路由

每條 API 連線依它的供應商與模型名稱決定呼叫方式：

| 供應商 | 模型名稱 | 端點 |
|---|---|---|
| `foundry` | 以 `claude-` 開頭 | `{API 位址}/anthropic/v1/messages`，以 `x-api-key` 驗證；API 位址必須是 `*.services.ai.azure.com` |
| `foundry` | 以 `gpt-`、`o3`、`o4` 開頭（`gpt-oss`、`o3-mini` 除外） | `{API 位址}/openai/v1/responses` |
| `foundry` | 其他（以 `o1`、`gpt-oss`、`o3-mini` 開頭的模型，以及 Kimi、Mistral、Grok、DeepSeek、Llama 等 chat-completion 模型） | `{API 位址}/openai/v1/chat/completions`；名稱以 `gpt-`、`o1`、`o3`、`o4` 開頭時送 `reasoning_effort`，其他不送 |
| `anthropic` | 任何 | 官方 `anthropic` SDK（Messages API） |
| `gemini` | 任何 | `{API 位址}/v1beta/openai/chat/completions` |
| `openai` | 以 `gpt-6` 開頭 | `{API 位址}/responses` |
| `openai` | 其他 | `{API 位址}/chat/completions` |
| `ollama` | 任何 | `{API 位址}/api/chat` |
| `vllm` | 任何 | `{API 位址}/chat/completions`，見 [連接 vLLM](#連接-vllm) |
| `cloudflare` | 任何 | `{API 位址}/chat/completions`，見 [連接 Cloudflare Workers AI](#連接-cloudflare-workers-ai) |
| `openrouter`、`perplexity`、`groq` | 任何 | `{API 位址}/chat/completions`，見 [連接 OpenRouter、Perplexity 或 Groq](#連接-openrouterperplexity-或-groq) |

> [!NOTE]
> `reasoning_effort` 依供應商對應後傳給模型（規則見 [對應表](api/chat.md#post-apichatsend)）。下列模型例外，其他情況送使用者選擇的程度：
> - 走 Chat Completions 的 `gpt-5.x` 模型（名稱含 `gpt-5.`）：帶工具呼叫時一律改送 `none`，以符合推理模型與工具呼叫的相容性限制。
> - 原始的 `gpt-5`、`gpt-5-mini`、`gpt-5-nano`：不接受 `none`、`xhigh`、`max`，選 `none` 時改送 `minimal`，選 `xhigh`、`max` 時改送 `high`。

### 連接 vLLM

vLLM 以 `vllm serve` 提供 OpenAI 相容的 API，API 位址填到 `/v1`，例如 `http://<主機>:8000/v1`。啟動時要加上：

- `--enable-auto-tool-choice` 與符合模型的 `--tool-call-parser`：研究助理每一輪都帶工具定義，沒有加時 vLLM 不接受，連線測試會回報「vLLM 伺服器沒有開啟工具呼叫」。
- `--reasoning-parser`：會思考的模型才需要，思考內容才會和回答分開，研究助理只採用回答。

```bash
vllm serve Qwen/Qwen3-8B --enable-auto-tool-choice --tool-call-parser hermes --reasoning-parser qwen3
```

- **版本**：需要 vLLM 0.23.0 以上。0.18.0 之前不接受 `none`（連線測試會失敗），0.21.0 之前不接受 `minimal`、`xhigh`、`max`，選到時回傳 `400`；0.21、0.22 雖然都接受，但 `none` 不會關閉思考。
- **思考程度**：直接以 `reasoning_effort` 送出（`none` 至 `max`），由 vLLM 依模型的對話範本套用，例如 Qwen3 選 `none` 時關閉思考。
- **輸出 token 上限**：選填，設定時以 `max_completion_tokens` 送出，思考內容也計入；留空時由 vLLM 依模型的上下文長度決定。
- **伺服器的輸出上限**：vLLM 伺服器的 generation config 有設定 `max_new_tokens` 時，每次輸出都以它為上限，連線設定更大的值也沒有作用；要產生長檔案（例如完整的網頁）時，請在模型伺服器調高。
- **上限超過上下文長度**：連線有設定上限時，後端從 `{API 位址}/models` 讀取模型的上下文長度（`max_model_len`，每 5 分鐘重新讀取）。上限大於或等於上下文長度時不送出，改由 vLLM 依剩餘長度決定，避免 vLLM 回傳 `400`；讀不到上下文長度時照設定值送出。
- **提示詞加上限超過上下文長度**：vLLM 0.23 把這個上限從上下文長度預留給輸出，此時同樣回傳 `400`。帶著上限的請求收到 `400` 時，後端拿掉上限再送一次。
- **金鑰**：vLLM 以 `--api-key` 啟動時，在連線填入同一把金鑰；沒有設定時留空。
- **模型名稱**：與 `vllm serve` 載入的模型（或 `--served-model-name`）相同，可以按「從 API 取得模型」讀取 `/v1/models`。
- **內部網路**：vLLM 通常架在內部網路，請由管理員設為共用連線（見 [API 連線](#api-連線)）。

### 連接 Cloudflare Workers AI

帳號 ID 與 API token 都在 Cloudflare 控制台的 **Workers AI** 頁，按 **Use REST API** 取得。

- **API 位址**：`https://api.cloudflare.com/client/v4/accounts/<帳號 ID>/ai/v1`，把 `<帳號 ID>` 換成 32 個字元的帳號 ID。
- **模型名稱**：以 `@cf/` 開頭。「從 API 取得模型」列出所有文字生成模型，包括不支援工具呼叫的；預先帶入的模型都支援。
- **不建議的模型**：2026-12 實測，Cloudflare 上的 Mistral Small 3.1 帶工具時，部分中文字會變成亂碼；Llama 的串流會掉數字前的換行。
- **輸出 token 上限**：必填（例如 `16000`），以 `max_tokens` 送出，思考也計入。部分模型（例如 Llama）沒有收到時，回到 256 個 token 就停，而且不會回報被截斷。
- **費用**：每天的免費額度用完後，Cloudflare 回傳 `429`；部分模型需要 Workers Paid 方案，沒有時回傳 `403`。見 [Workers AI 計價](https://developers.cloudflare.com/workers-ai/platform/pricing/)。

各模型接受的思考程度不同，後端依名稱對應：

| 模型名稱開頭 | 接受的程度 | 其他程度改送 |
|---|---|---|
| `@cf/google/gemma-4`、`@cf/zai-org/glm-4.7` | 只能開或關（`chat_template_kwargs.enable_thinking`） | `none` 為關，其他為開 |
| `@cf/openai/gpt-oss` | `low`、`medium`、`high` | `none`、`minimal` 改 `low`；`xhigh`、`max` 改 `high` |
| `@cf/qwen/qwen3.8` | `none`（關閉思考）、`low`、`medium`、`xhigh` | `minimal` 改 `low`；`high`、`max` 改 `xhigh` |
| `@cf/deepseek-ai/deepseek-v4` | `none`、`low`、`high`、`max` | `minimal` 改 `low`；`medium` 改 `high`；`xhigh` 改 `max` |
| `@cf/zai-org/glm-5` | `low`、`high`、`max` | `none`、`minimal` 改 `low`；`medium` 改 `high`；`xhigh` 改 `max` |
| `@cf/thinkingmachines/inkling` | `none`、`minimal`、`low`、`medium`、`high`、`max` | `xhigh` 改 `max` |
| 其他 | — | 不送 |

### 連接 OpenRouter、Perplexity 或 Groq

| | OpenRouter | Perplexity | Groq |
|---|---|---|---|
| API 位址 | `https://openrouter.ai/api/v1` | `https://api.perplexity.ai/orchestrator/v1` | `https://api.groq.com/openai/v1` |
| 金鑰 | 在 [openrouter.ai/keys](https://openrouter.ai/keys) 建立 | Perplexity 的 API 金鑰 | 在 [console.groq.com/keys](https://console.groq.com/keys) 建立 |
| 模型名稱 | `廠商/模型` | `廠商/模型` | 照 Groq 的名稱，例如 `openai/gpt-oss-120b` |
| 輸出 token 上限 | 選填，留空時由各模型的供應商決定 | 選填，留空時由 Perplexity 決定（`perplexity/` 為 32,000，`anthropic/` 為 64,000） | 必填，沒有設定時最多只回 1,024 個 token |

- **推理程度**：先送使用者選的程度。模型以 `400` 拒絕時換成較接近的再送：`none`、`minimal` 改 `low`，`max` 改 `xhigh`，`xhigh` 改 `high`；仍被拒絕就不送，由模型決定。被拒絕的程度會記住，到後端重新啟動為止。
- **輸出 token 上限**：以 `max_tokens` 送出，思考也計入，不可超過模型的上限。Groq 的 `gpt-oss` 上限是 65,536，`qwen/qwen3.8-27b` 是 16,384。
- **OpenRouter 的資料處理**：OpenRouter 會把請求轉給各家供應商。後端每次都帶 `provider.data_collection: "deny"`，只用不收集使用者資料的供應商；沒有符合的供應商時，請求會失敗，請換模型。要求完全不保留資料時，另外在 OpenRouter 的 [隱私設定](https://openrouter.ai/settings/privacy) 開啟。
- **「從 API 取得模型」**：OpenRouter 只列出支援工具呼叫的模型，不含批次專用的 `:batch`。Perplexity 的清單包含圖片與影片模型，Groq 的清單包含語音與內容審查模型，這些不能用來對話。
- **Perplexity**：使用 Orchestrator API，不是 Sonar 或 Agent API。

## Agent 與聯網工具

| 變數 | 程式預設值 | 範本值 | 說明 |
|---|---|---|---|
| `ENABLE_WEB_SEARCH` | —（必填） | `true` | 同時控制 `web_search` 與 `web_fetch`。`false` 時工具清單不列出兩者，呼叫會被拒絕，聊天頁也不顯示「上網」開關；`true` 時使用者以輸入框旁的「上網」開關決定每次提問能不能上網 |
| `WEB_SEARCH_ENDPOINT` | 無 | `http://127.0.0.1:18888/search` | 自架 [SearXNG](https://docs.searxng.org/) 的 `/search` 網址，`web_search` 以 `format=json` 查詢。`ENABLE_WEB_SEARCH=true` 時必填，必須是完整的 `http` 或 `https` 網址，否則後端無法啟動；見 [SearXNG](#searxng) |
| `CONVERSATION_HISTORY_MESSAGES` | —（必填，≥ 0） | `6` | 提問時從資料庫帶入的前文訊息數（使用者與助理訊息合計，從使用者訊息開始）；`0` 表示不帶前文 |
| `WEB_FETCH_ALLOWED_DOMAINS` | —（必填） | `*` | `web_fetch` 與 `web_search` 自動讀取的網頁限定在這些網域，含子網域，逗號分隔；明確寫 `*` 才表示不限制。不在白名單的搜尋結果照常回傳標題、網址與摘要，只是不讀取網頁 |
| `BLOCK_WEB_TOOLS_AFTER_KB` | —（必填） | `false` | 設為 `true` 時，同一次提問中讀過內部資料後（定義見下方），拒絕之後的 `web_search` 與 `web_fetch`；`false` 時查過知識庫仍能上網。查證模式被擋下時直接請模型作答；代理模式的子代理各自記錄，開始時沿用主代理當下的值 |
| `DEFAULT_CONVERSATION_TITLE` | `新對話` | — | 新對話的暫時標題；第一則使用者訊息送出後改為該訊息的前 50 字，超過 50 字時再加上 `...` |

`WEB_FETCH_ALLOWED_DOMAINS` 的格式規則：

- 不可為空；不限制時請明確寫 `*`，且 `*` 不能與其他網域並列。
- 只填網域（小寫英數、連字號與點），不含 `https://` 與路徑，例如 `gov.tw,example.com`。

不論白名單如何設定，讀取網頁另有這些限制：

- **網址來源**：`web_fetch` 只能讀取使用者訊息（含附件文字）或本次內建工具結果中以完整網址出現過的網址，兩邊都正規化成 httpx 的形式後逐字比對。
- **SSRF 驗證**：`web_fetch` 與 `web_search` 自動讀取的網頁都要通過。
- **文字中的網址**：只在網頁內容、知識庫片段、搜尋摘要、技能內容或附件的文字中出現的網址，每次提問合計最多讀取 20 次；這次提問讀過內部資料，或前文中有附件時，每次讀取前都要使用者核准。
- **不計入也不詢問**：使用者自己輸入的網址（含前文的訊息）、搜尋結果與知識庫記錄附的連結。

「讀過內部資料」是指這次提問中有下列任一項：

- 知識庫工具回傳過內容。
- 自訂 API 工具、MCP 的工具、resource 或 prompt，或技能腳本回傳過結果。
- `read_conversation_file` 讀到文字、呼叫過 `edit_conversation_file`（失敗也算），或 `list_conversation_files` 列出過檔案。
- 這次提問帶有抽得出文字的附件，或附上圖片。

前文中先前提問的附件與回答不算；知識庫目錄中的檔名與摘要每次提問都會給模型，也不算。

### SearXNG

`web_search` 查詢自架的 SearXNG，不再呼叫 Ollama Web Search 或 DuckDuckGo。設定檔是 [`deploy/searxng/settings.yml`](../deploy/searxng/settings.yml)：

- 只開 google cse、yahoo、bing、duckduckgo 四個搜尋引擎，結果合併排序。
- 其中一個引擎被擋時，其他引擎照常回傳，被擋的引擎與原因寫入日誌（`SearXNG 有搜尋引擎沒有回應`）：還有其他引擎回傳結果時記為 INFO，完全沒有結果時記為 WARNING。
- 只提供 JSON 格式，網頁介面回 `403`；預設語言是 `zh-TW`，英文問題照常找到英文結果。
- 只給後端呼叫，不對外開放，所以關閉 SearXNG 自己的流量限制（`limiter`）與圖片代理。
- 加密用的 `secret_key` 不寫在檔案裡，由環境變數 `SEARXNG_SECRET` 提供。

以 `deploy/` 部署時，compose 一起啟動 `searxng` 容器，只接在內部網路；`deploy/gen-env.sh` 產生 `SEARXNG_SECRET` 並設定 `WEB_SEARCH_ENDPOINT=http://searxng:8080/search`。不用 Docker 開發時，用同一份設定檔在本機啟動 SearXNG（映像版本與 `deploy/docker-compose.yml` 相同）：

```powershell
docker run -d --name askmiao-searxng -p 127.0.0.1:18888:8080 -v "${PWD}/deploy/searxng/settings.yml:/etc/searxng/settings.yml:ro" -e SEARXNG_SECRET=<openssl rand -hex 32 產生的值> searxng/searxng:2026.12.3-44427d4a8
```

不需要聯網時改設 `ENABLE_WEB_SEARCH=false`，不必啟動 SearXNG。

## 檢索、重排與切塊

每次檢索的流程：向量與 BM25 各取 `TOP_K` 筆 → RRF 融合取前 `RERANK_TOP_K` 筆（加上網址、貼文 ID、日期與 @帳號的精確比對結果）→ Cross-Encoder 重排 → 最高的重排機率低於 `RERANK_BEST_RELEVANCE_THRESHOLD` 時整次查無資料，否則套用 `RERANK_RELEVANCE_THRESHOLD` → 取前 `FINAL_K` 筆。

| 變數 | 程式預設值 | 範本值 | 說明 |
|---|---|---|---|
| `EMBEDDING_MODEL` | `BAAI/bge-small-zh-v1.5` | 同左 | 嵌入模型；更換後向量維度不同時，舊索引改名為 `*.mismatch.bak` 並依資料庫片段重新計算 |
| `RERANKER_MODEL` | `BAAI/bge-reranker-base` | 同左 | Cross-Encoder 重排模型，載入失敗時後端無法啟動。以文件為主的部署可評估 `BAAI/bge-reranker-v2-m3`：反例拒絕好得多，但重排慢約 3 倍、短貼文排序較差，門檻約 0.01，比較見 [ADR-0007](adr/0007-han-ngram-bm25-and-passage-level-evaluation.md#5-重排模型比較維持-bge-reranker-base) |
| `TOP_K` | —（必填，≥ 1） | `30` | 向量與 BM25 各自取回的候選數 |
| `RRF_K` | —（必填，≥ 1） | `60` | RRF 分數 = Σ 1 / (`RRF_K` + 名次)，名次從 1 起算 |
| `RERANK_TOP_K` | —（必填，≥ 1） | `20` | 融合後送進重排的候選數；CPU 上每對約 0.2（300 字）至 0.4 秒（800 字）。範本值依正式機的 CPU 重排量測選定，30 沒有讓答案變好，見 [ADR-0009](adr/0009-section-headers-production-rerank-and-extraction-fixes.md) |
| `RERANK_WEIGHT` | —（必填，0~1） | `0.85` | 排序用混合分數 = `RERANK_WEIGHT` × 重排機率 + (1 − `RERANK_WEIGHT`) × 候選原分數；不影響門檻判斷 |
| `RERANK_RELEVANCE_THRESHOLD` | —（必填，0~1） | `0.02` | 重排機率低於此值的片段視為無關；精確比對到網址或貼文 ID 者不受限制；全部被濾掉時回報「知識庫中查無相關資料」 |
| `RERANK_BEST_RELEVANCE_THRESHOLD` | —（必填，0~1） | `0.065` | 查無下限：一次檢索中最高的重排機率低於此值時，整次回報「知識庫中查無相關資料」，只留精確比對到網址或貼文 ID 的片段；最高分達到下限時，其餘片段照常依 `RERANK_RELEVANCE_THRESHOLD` 篩選。設成與 `RERANK_RELEVANCE_THRESHOLD` 相同就等於關閉。用途是攔下知識庫明顯沒有的查詢（例如一家外部公司），不把不相關的片段交給模型；`BLOCK_WEB_TOOLS_AFTER_KB=true` 時，這次搜尋也不會擋掉後續的聯網。代價是任何高於門檻的下限都會擋掉一些排第 1 的正解：評估中模型實際送出的正例查詢，範本值擋掉約 1.5%，見 [ADR-0009](adr/0009-section-headers-production-rerank-and-extraction-fixes.md#後續查無下限) |
| `FINAL_K` | —（必填，≥ 1） | `8` | 通過門檻後最多保留的片段數；`search_knowledge_base` 預設回傳 5 筆，模型指定更多時以此為上限 |
| `CHUNK_SIZE` | —（必填，≥ 1） | `300` | 切塊長度（字元）；修改後需重建索引才會套用到既有文件。量過 200 到 800 字，300 字的檢索指標最好，800 字時有些片段超過重排長度上限，見 [ADR-0009](adr/0009-section-headers-production-rerank-and-extraction-fixes.md#後續檢索參數改為必填) |
| `CHUNK_OVERLAP` | —（必填，≥ 0） | `100` | 相鄰片段的重疊字元數；量過 50，文件 hit@1 與候選召回都比 100 差，見 [ADR-0009](adr/0009-section-headers-production-rerank-and-extraction-fixes.md) |
| `DOMAIN_PROFILE_PATH` | —（必填） | `config/domain_profile.json` | 領域設定檔，格式見 [領域設定檔](#領域設定檔) |
| `JIEBA_DICTIONARY` | 空 | 註解範例 | 替換 jieba 主詞典，例如繁體較友善的 [`dict.txt.big`](https://raw.githubusercontent.com/fxsjy/jieba/master/extra_dict/dict.txt.big)；檔案不存在時無法啟動，變更後 BM25 索引自動重建 |

> [!TIP]
> - Q&A 格式（`Q：…` / `A：…`）的一般文件一問一答各成一個片段，超過 `CHUNK_SIZE` 的問答再切開。
> - JSON、JSONL、YAML、CSV、XLSX 與 JS 宣告的結構化記錄逐筆成為獨立片段；超過 `CHUNK_SIZE` 的記錄以整行欄位為單位切成多段，每段重複記錄標頭。
> - `CHUNK_SIZE` 至少要容納記錄標頭，否則整份檔案改用純文字處理。

## 運算裝置

| 變數 | 程式預設值 | 範本值 | 說明 |
|---|---|---|---|
| `FORCE_CPU` | `true` | `true` | 即使有 CUDA 也使用 CPU；CPU 模式的 PyTorch 執行緒數為 min(16, CPU 核心數) |
| `USE_FP16_QUANTIZATION` | `false` | `false` | 只在 CUDA 上生效：嵌入與重排模型改用 FP16 |
| `RERANKER_OPENVINO_DEVICE` | 空 | 註解範例 | 重排改用 OpenVINO 執行的裝置（`GPU`、`CPU`，Intel 內顯填 `GPU`）；留空使用 PyTorch。不支援 `NPU`（編譯失敗、無法啟動）。啟用後的行為見下方 |
| `RERANKER_OPENVINO_MAX_LENGTH` | 空 | 註解範例 | 設定 `RERANKER_OPENVINO_DEVICE` 時必填（≥ 1）：每組「查詢 + 片段」的 token 長度上限，超過時截斷。不得大於重排模型的上限（`bge-reranker-base` 為 512），否則啟動失敗。範本的註解範例是 512：300 字的片段加上檔名與章節路徑，檢索文字最長約 255 個 token，加上查詢就會超過 256 |
| `GPU_BATCH_SIZE` | `128` | `128` | GPU 嵌入批次大小 |
| `CPU_BATCH_SIZE` | `32` | `32` | CPU 嵌入批次大小 |
| `USE_FAISS_GPU` | `false` | `false` | FAISS 使用 GPU（需安裝 `faiss-gpu`，初始化失敗時退回 CPU） |
| `FAISS_GPU_DEVICE` | `0` | `0` | FAISS 使用的 GPU 編號 |
| `FAISS_GPU_TEMP_MEMORY` | `2147483648` | 同左 | FAISS GPU 暫存記憶體（位元組，預設 2 GiB） |

設定 `RERANKER_OPENVINO_DEVICE` 後：

- **載入**：只載入重排模型的 tokenizer，不載入 PyTorch 模型。
- **首次啟動**：把模型轉成 OpenVINO IR，存在 `DATA_DIR/openvino_cache`，約需 10～30 秒，機器忙碌時可能要數分鐘。IR 檔名含模型檔案的指紋，模型更新後自動重新轉換。
- **每次重排**：依實際候選數送出 1～`RERANK_TOP_K` 組，每批補齊到該批最長的一組。GPU 每遇到一種新的候選數，第一次多花約 0.3 秒編譯；編譯結果快取在同一個資料夾，重新啟動後比較快。
- **準確度**：GPU 以 FP16 推論，機率與 PyTorch 相差 0.01 以內、排名相同。
- **速度**：Intel Core Ultra 7 155U 實測每 50 組，GPU 約 1.5～2.8 秒（視機器溫度與負載），CPU 約 7.6 秒，PyTorch CPU 約 13 秒。這是每組都補到 256 時量的；改成每批補齊到最長的一組後，同一台的 CPU 約快兩成、GPU 約快一成五。
- **用量回報**：轉換與編譯前關閉 OpenVINO 的用量回報，方法是在使用者家目錄寫入拒絕的同意檔（Linux 為 `~/intel/openvino_telemetry`），同一帳號下其他 OpenVINO 工具的回報也會一起關掉。寫不進去時記警告、照常啟動。

## Hugging Face 模型快取

這些設定在載入任何模型前寫入環境變數（布林值寫成 `1` / `0`），未設定的鍵不寫入。

| 變數 | 程式預設值 | 範本值 | 說明 |
|---|---|---|---|
| `HF_HOME` | 空（函式庫預設 `~/.cache/huggingface`） | `./data/hf_home` | 模型快取根目錄 |
| `HF_HUB_CACHE` | 空（跟隨 `HF_HOME`） | 註解範例 | 只想把 Hub 快取放在別處時設定 |
| `SENTENCE_TRANSFORMERS_HOME` | 空（跟隨 `HF_HOME`） | 註解範例 | sentence-transformers 的快取位置 |
| `HF_HUB_OFFLINE` | 空 | `false` | `true` 時只從快取載入、啟動時不連線檢查；首次下載模型前請保持 `false` |
| `HF_HUB_DISABLE_SYMLINKS_WARNING` | 空 | `true` | Windows 無法建立符號連結時隱藏警告；此時快取改以複製檔案保存，重排模型下載約 1.1 GB、佔用約 2.2 GB |

## 儲存路徑與上傳

| 變數 | 程式預設值 | 範本值 | 說明 |
|---|---|---|---|
| `DATA_DIR` | `data` | `data` | 索引與執行資料的根目錄；jieba 的詞典快取也放在這個目錄下的 `jieba_cache/`（不再使用系統暫存目錄） |
| `UPLOAD_DIR` | `data/uploads` | `data/uploads` | 上傳原始檔；重建索引時會優先從這裡重新擷取文字 |
| `SKILLS_DIR` | —（必填） | `data/skills` | 管理員在「AI 工具」頁上傳的 Agent Skills，每個技能一個子目錄 `SKILLS_DIR/<name>/`；啟動時清除安裝中斷留下的 `.tmp-*`、`.old-*` 目錄 |
| `FAISS_INDEX_PATH` | `data/faiss_index.bin` | 同左 | FAISS 向量索引（`IndexIDMap2`，以 chunk_id 為 id） |
| `BM25_INDEX_DIR` | `data/bm25_index` | 同左 | Whoosh BM25 索引目錄（含 `tokenizer_signature.json`） |
| `METADATA_PATH` | `data/index_metadata.json` | 同左 | 索引中繼資料（JSON），例如最後重建時間 |
| `MAX_FILE_SIZE_MB` | `10` | `10` | 知識庫單一上傳檔大小上限（MB），也決定上傳請求的本文上限，見 [資源上限](#資源上限)。文件擷取出的文字也以此值為限，1 MB 算 1,048,576 字，超過時該檔回報 `400`；切成記錄的資料檔（JSON、CSV 等）不受文字長度限制。以 `deploy/` 部署且此值大於 11 時，另受 nginx 的上限限制，見 [Docker Compose 部署（deploy/.env）](#docker-compose-部署deployenv) |
| `UPLOADS_WATCHER_INTERVAL` | `30` | `30` | 背景檢查上傳檔是否遺失的間隔秒數；檔案遺失只記一次警告，不會刪除任何資料 |

## 資料庫

| 變數 | 程式預設值 | 範本值 | 說明 |
|---|---|---|---|
| `DATABASE_URL` | —（必填） | PostgreSQL 範例 | SQLAlchemy 連線字串 |
| `DB_POOL_SIZE` | `20` | `20` | 連線池大小（PostgreSQL 等非 SQLite 資料庫；SQLite 固定為 5） |
| `DB_MAX_OVERFLOW` | `40` | `40` | 連線池額滿時可再額外建立的連線數（SQLite 固定為 10） |
| `DB_POOL_RECYCLE` | `3600` | — | 連線回收秒數 |
| `DB_POOL_PRE_PING` | `true` | — | 取用連線前先檢查（只用於非 SQLite） |
| `SQLALCHEMY_ECHO` | `false` | — | 在日誌輸出 SQL |

常見的 `DATABASE_URL`：

| 情境 | 連線字串 |
|---|---|
| SQLite（零依賴） | `sqlite:///./chatbot.db`（相對路徑依啟動目錄而定，在 `backend/` 啟動即為 `backend/chatbot.db`） |
| `backend/docker-compose.yml` 啟動的 PostgreSQL 17 | `postgresql+psycopg2://<POSTGRES_APP_USER>:<POSTGRES_APP_PASSWORD>@localhost:7690/chatbot`（容器只綁定 `127.0.0.1:7690`） |
| 自行架設的 PostgreSQL | `postgresql+psycopg2://<使用者>:<密碼>@<主機>:5432/<資料庫>`（建議使用非超級使用者，見下節） |

後端啟動時自動處理：

- **資料表與欄位**：建立資料表，補上並回填缺少的新欄位（例如 `custom_api_tools.requires_approval`、`mcp_servers.requires_approval`、`users.tokens_valid_after`、`documents.index_attempts`）。
- **工具核准**：替 `requires_approval` 沒有值的工具補上：`GET`、`HEAD`、`OPTIONS` 以外的 API 工具與所有 MCP 伺服器都需要核准。
- **工具憑證**：把以明文存放的舊憑證改為加密，見 [工具憑證加密](#工具憑證加密)。
- **帳號索引**：使用者名稱與電子郵件各建立一個不分大小寫的唯一索引。已有只差大小寫的帳號時不建立該欄的索引，日誌列出這些帳號的 id，改名後重新啟動即可補上。
- **API 連線**：刪除擁有者帳號已不存在的個人連線。

依資料庫而異：

- 新建立的 SQLite 資料庫中，`users`、`conversations`、`messages`、`conversation_files`、`documents`、`rag_chunks`、`llm_connections` 與 `agent_instructions` 以 `AUTOINCREMENT` 建立，刪除後的 id 不會重用；既有 SQLite 資料表不會改寫。
- `init_db.py` 是為舊版 PostgreSQL 資料庫補欄位與索引的相容腳本。SQLite 不需要執行，也不支援其中的 `ADD COLUMN IF NOT EXISTS` 語法。

### PostgreSQL 非超級使用者帳號

`backend/docker-compose.yml` 不內建任何密碼，啟動前必須在 `backend/.env` 或殼層環境設定下列三項，缺少任一項時 `docker compose` 拒絕啟動。這些變數只供 compose 使用，後端不讀取。

| 變數 | 範本值 | 說明 |
|---|---|---|
| `POSTGRES_PASSWORD` | 註解範例 | 超級使用者 `postgres` 的密碼，只供管理用途，後端不以此帳號連線 |
| `POSTGRES_APP_USER` | 註解範例 `askmiao_app` | 後端連線用的非超級使用者帳號 |
| `POSTGRES_APP_PASSWORD` | 註解範例 | 該帳號的密碼，請與 `POSTGRES_PASSWORD` 使用不同的隨機字串 |

`DATABASE_URL` 使用 `POSTGRES_APP_USER` 與 `POSTGRES_APP_PASSWORD`（`@`、`:`、`/` 等字元需百分比編碼）。容器埠只對本機回送位址開放，區網與公網都連不到。

建立新的 volume 時，容器依檔名順序執行兩個初始化腳本：

- `10-init.sql`（`backend/init.sql`）：建立資料表。
- `20-app-role.sh`（`backend/init-app-role.sh`）：建立 `POSTGRES_APP_USER`（`NOSUPERUSER`、`NOCREATEDB`、`NOCREATEROLE`）並設定密碼，授予資料庫的 `CONNECT` 與 `public` schema 的 `USAGE`、`CREATE`，再把 `public` 中的資料表交給它擁有。

後端啟動時自行建立與修改資料表，這些權限就足夠。以非超級使用者連線時，SQL 注入無法以 `COPY ... TO PROGRAM` 執行系統指令或讀取伺服器檔案。

初始化腳本只在 volume 第一次建立時執行。使用既有 volume 時，以新的 `docker-compose.yml` 啟動容器後，在 `backend/` 執行一次下列指令，再把 `DATABASE_URL` 改為這組帳號。腳本可以重複執行，每次都把該帳號的密碼設為容器中的 `POSTGRES_APP_PASSWORD`。

```bash
docker compose exec postgres bash /docker-entrypoint-initdb.d/20-app-role.sh
```

自行架設的 PostgreSQL 也建議比照 `backend/init-app-role.sh`，讓後端以只有上述權限的非超級使用者連線。

## 認證與權杖

| 變數 | 程式預設值 | 範本值 | 說明 |
|---|---|---|---|
| `ALLOW_REGISTRATION` | —（必填） | `false` | 是否開放自行註冊，見 [註冊與建立帳號](#註冊與建立帳號) |
| `EMAIL_ENABLED` | —（必填） | `false` | 是否寄信驗證電子郵件，見 [寄信](#寄信) |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `30` | `30` | 存取權杖有效分鐘數 |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `7` | `7` | 重新整理權杖有效天數，也是 Cookie 的 `max-age` |
| `LOGIN_MAX_FAILURES_PER_ACCOUNT` | —（必填，≥ 1） | `5` | 同一來源位址對同一帳號的失敗門檻；同一帳號在所有位址合計的門檻是此值的 5 倍，見 [登入失敗節流](#登入失敗節流) |
| `LOGIN_MAX_FAILURES_PER_ADDRESS` | —（必填，≥ 1） | `20` | 同一來源位址的失敗門檻，不論嘗試哪些帳號 |
| `LOGIN_FAILURE_WINDOW_SECONDS` | —（必填，≥ 1） | `900` | 計算失敗次數的滑動視窗秒數 |
| `LOGIN_LOCKOUT_SECONDS` | —（必填，≥ 1） | `900` | 暫停登入的秒數，到期自動解除 |
| `COOKIE_SECURE` | —（必填） | `false` | 重新整理權杖 Cookie 與網頁檔預覽 Cookie（`askmiao_file_viewer`）的 `Secure` 屬性，`true` 時瀏覽器只經 HTTPS 送出這些 Cookie。以 HTTPS 提供服務時必須設為 `true`，本機以 `http://localhost` 開發時可設為 `false` |
| `COOKIE_SAMESITE` | `lax` | — | 重新整理權杖 Cookie 的 `SameSite` 屬性。網頁檔預覽 Cookie 固定為 `Strict`，此值為 `none` 時改為 `None` |

- **簽署**：存取與重新整理權杖都以 RS256 簽署，沒有其他演算法可選。
- **RSA 金鑰對**：存放在 `backend/keys/jwt_private.pem` 與 `jwt_public.pem`（2048 位元，已列入 `.gitignore`），首次啟動時若不存在會自動產生，因此後端帳號需能寫入 `backend/keys/`。私鑰建立當下即為 `0600`，新建立的 `backend/keys/` 為 `0700`。金鑰無法載入或產生時，後端在任何 `ENVIRONMENT` 下都拒絕啟動。多台後端共用同一組使用者時，請讓它們使用同一組金鑰。
- **每次請求**：把存取權杖對應回資料庫中的帳號。帳號必須存在且啟用，`is_admin` 與角色取自資料庫而非權杖內容，簽發時間早於帳號 `tokens_valid_after` 的權杖無效（見 [變更密碼與權杖撤銷](#變更密碼與權杖撤銷)）。
- **換發**：重新整理權杖只能使用一次，換發新權杖時舊的立即撤銷。已換發的權杖在 30 秒後又被使用時，該次登入的整個工作階段結束，需要重新登入。
- **登出**：同一個工作階段的所有權杖一併失效。

工作階段結束與登出都不影響其他裝置上的登入。

### 登入失敗節流

`POST /api/auth/login` 的每次失敗同時計入下列三個計數。在 `LOGIN_FAILURE_WINDOW_SECONDS` 秒內達到次數時，暫停 `LOGIN_LOCKOUT_SECONDS` 秒：

| 計數 | 次數 | 暫停的登入 |
|---|---|---|
| 同一來源位址對同一帳號 | `LOGIN_MAX_FAILURES_PER_ACCOUNT` | 這個位址登入這個帳號，其他位址照常 |
| 同一帳號在所有來源位址的合計 | `LOGIN_MAX_FAILURES_PER_ACCOUNT` 的 5 倍 | 所有位址登入這個帳號 |
| 同一來源位址對所有帳號的合計 | `LOGIN_MAX_FAILURES_PER_ADDRESS` | 這個位址登入任何帳號 |

- **帳號**：以使用者名稱或電子郵件登入同一個帳號時共用計數。不存在的帳號依輸入的文字計數，大小寫或空白不同時分開計算，回應與存在的帳號相同。
- **來源位址**：連線的來源 IP；設定 `FORWARDED_ALLOW_IPS` 時為反向代理轉送的用戶端 IP，見 [網路存取控制](#網路存取控制)。
- **變更密碼與電子郵件**：`POST /api/auth/change-password` 與 `PUT /api/auth/me` 輸入錯誤的目前密碼，也計入同樣的計數。

暫停期間與之後：

- 登入、變更密碼與變更電子郵件請求不檢查密碼，直接回傳 `429` 與 `Retry-After`（剩餘秒數），正確的密碼也不接受，並以 `LOGIN_THROTTLED` 寫入安全日誌。已簽發的權杖不受影響。
- 到期後自動解除並重新計數。
- 登入成功只清除這個位址對這個帳號的失敗紀錄，兩種合計要等時間視窗過去才減少。

經由反向代理或 Vite 開發代理連線、又沒有設定 `FORWARDED_ALLOW_IPS` 時，所有使用者共用代理的位址，因此依位址的門檻要設得比依帳號的寬（範本為 `20` 與 `5`）。

計數保存在每個後端行程的記憶體中：重新啟動後歸零，多個後端行程各自計數。追蹤的帳號數與位址數有上限（見 [資源上限](#資源上限)）；達到上限時只清除已過期的紀錄，仍有效的計數與暫停都保留，有空位後才開始追蹤新的帳號或位址。存在的帳號的合計次數不受筆數限制。

### 註冊與建立帳號

自行註冊的帳號只能使用自己設定的 API 連線與管理員開放給它的共用連線（見 [API 連線](#api-連線)），但所有帳號共用整個知識庫與已啟用的工具（自訂 API 工具與 MCP 以營運者的憑證呼叫）。部署在可公開連線的環境時，請確認這些內容可以讓任何註冊者使用後再開放。

- `true`：任何能連到 API 的人都能註冊一般使用者帳號，次數上限見 [資源上限](#資源上限)。`EMAIL_ENABLED=false` 時以 `POST /api/auth/register` 直接建立，不確認電子郵件是否屬於本人；`EMAIL_ENABLED=true` 時先收驗證信，再從信中的連結設定使用者名稱與密碼（見 [寄信](#寄信)）。
- `false`：註冊回傳 `403`，並以 `REGISTER_REJECTED` 寫入安全日誌。前端依 `GET /api/auth/registration`（不需登入，`enabled` 為 `false`）隱藏登入頁的註冊入口，註冊頁改為顯示說明。

使用者名稱與電子郵件不分大小寫都不能和其他帳號重複；登入時要輸入建立帳號時的大小寫。

有了第一位管理員之後，其他帳號可以在「管理後台 → 使用者管理」新增與重設密碼。第一位管理員（或沒有登入介面時）在 `backend/` 執行 `scripts/create_user.py` 建立：

```bash
python scripts/create_user.py --username alice --email alice@example.com
python scripts/create_user.py --username root --email root@example.com --admin
```

`--admin` 建立管理員。密碼以互動方式輸入兩次，不經命令列參數，因此不會留在殼層歷史與行程清單中；使用者名稱、電子郵件與密碼的規則與自行註冊相同。腳本以同一份 `backend/.env` 連線資料庫，資料表不存在時會先建立。

### 寄信

選用功能，範本預設關閉。啟用後，AskMiao 透過你的郵件伺服器（SMTP）寄信，確認使用者收得到自己填的電子郵件：

- **註冊**（`ALLOW_REGISTRATION=true` 時）：先填電子郵件，再從信中的連結設定使用者名稱與密碼。`POST /api/auth/register` 改為回傳 `400`。
- **變更電子郵件**：使用者在「個人資料」輸入新的電子郵件與目前的密碼，開啟新信箱收到的連結並確認後才會變更，原本的信箱會收到通知。

信件是繁體中文的純文字。連結在 60 分鐘內有效。忘記密碼不能以信件重設，仍由管理員在「管理後台 → 使用者管理」重設。

| 變數 | 程式預設值 | 範本值 | 說明 |
|---|---|---|---|
| `EMAIL_ENABLED` | —（必填） | `false` | 是否啟用寄信 |
| `PUBLIC_URL` | 空 | 註解範例 `http://localhost:3001` | 使用者開啟網站的完整網址，信中的連結以它開頭。必須是 `http` 或 `https` 網址，可以含路徑，不可含帳號密碼、查詢字串、片段或逗號；結尾的 `/` 會去掉 |
| `SMTP_HOST` | 空 | 註解範例 `smtp.example.com` | 郵件伺服器的主機名稱 |
| `SMTP_PORT` | 空 | 註解範例 `587` | 郵件伺服器的連接埠（1–65535） |
| `SMTP_SECURITY` | 空 | 註解範例 `starttls` | 連線方式：`starttls`（先連線再加密，通常是 587 埠）、`tls`（一開始就加密，通常是 465 埠）或 `none`（不加密） |
| `SMTP_USERNAME` | 空 | 註解範例 | 登入郵件伺服器的帳號；伺服器不需要登入時留空 |
| `SMTP_PASSWORD` | 空 | 註解範例 | 登入郵件伺服器的密碼；伺服器不需要登入時留空 |
| `EMAIL_FROM` | 空 | 註解範例 `askmiao@example.com` | 寄件位址，必須是郵件伺服器允許這個帳號使用的位址 |

`EMAIL_ENABLED=true` 時，`PUBLIC_URL`、`SMTP_HOST`、`SMTP_PORT`、`SMTP_SECURITY` 與 `EMAIL_FROM` 都要填，缺少任一項後端就無法啟動。下列情況同樣無法啟動：

- `SMTP_USERNAME` 與 `SMTP_PASSWORD` 只填了其中一個。
- `SMTP_SECURITY=none` 卻填了帳號密碼，因為密碼會以明文送出。
- `PUBLIC_URL`、`SMTP_PORT`、`SMTP_SECURITY` 或 `EMAIL_FROM` 的格式不符。這一項在 `EMAIL_ENABLED=false` 時也會檢查，留空則視為沒有設定。

`starttls` 與 `tls` 都會驗證郵件伺服器的憑證，憑證無效或伺服器不支援加密時不會寄出。`none` 會以明文傳送信件與其中的連結，只適合郵件伺服器在同一台主機或可信任的內部網路時使用。

以 `deploy/` 部署時，`deploy/.env` 中含有 `$` 或 `#` 的值要用單引號包住，例如 `SMTP_PASSWORD='pa$s#word'`，否則 Docker Compose 會改變內容。

啟用前後要知道的事：

- **現有帳號**：標示為未驗證，照常可以登入與使用。使用者可以在「個人資料」按「寄驗證信」完成驗證。管理員或 `scripts/create_user.py` 建立的帳號也是未驗證；管理員變更使用者的電子郵件時，會立即生效並變回未驗證。
- **寄送方式**：信件在背景寄出，不會拖慢請求，因此頁面顯示已寄出時，信可能還沒送到郵件伺服器。寄送失敗時只寫入後端日誌，不會自動重寄。等待寄出的信存在記憶體中，後端重新啟動時會遺失，使用者要重新申請。
- **次數上限**：同一個電子郵件的同一種信每小時最多 5 封，寄送失敗的信也計入；郵件伺服器恢復後仍收不到信時，請等一小時或重新啟動後端。其他上限見 [資源上限](#資源上限)。
- **關閉寄信**：改回 `false` 後，已寄出的連結立即失效，註冊與變更電子郵件不再需要驗證。

設定完成後，在 `backend/` 執行下列指令寄一封測試信，失敗時會印出原因：

```bash
python scripts/send_test_email.py you@example.com
```

以 `deploy/` 部署時的步驟見 [部署指南：啟用寄信](deployment.md#6-啟用寄信選用)，收不到信時見 [疑難排解](troubleshooting.md#帳號登入與速率限制)。

### 變更密碼與權杖撤銷

簽發時間早於帳號 `users.tokens_valid_after` 的存取與重新整理權杖都無效。這個欄位的值：

- **建立帳號時**：等於建立時間，帳號刪除後 id 被重用時，舊權杖不能沿用。
- **變更密碼時**：更新為當下。`POST /api/auth/change-password` 成功後，該帳號先前簽發的所有權杖（含目前這一個與其他裝置上的）立即失效，被盜的重新整理權杖也無法再換發。回應會清除重新整理權杖 Cookie，所有工作階段都要以新密碼重新登入。
- **既有資料庫**：後端啟動時自動補上此欄位，並以 `created_at` 回填。

## 工具憑證加密

| 變數 | 程式預設值 | 範本值 | 說明 |
|---|---|---|---|
| `TOOL_SECRETS_KEY` | —（必填） | 佔位字串（不是有效的金鑰） | 加密自訂 API 工具與 MCP 伺服器憑證，以及 API 連線金鑰的 Fernet 金鑰，每個部署各自產生 |

啟動時驗證金鑰格式：必須是 Fernet 金鑰（以 URL-safe base64 編碼的 32 位元組，共 44 個字元）。範本的佔位字串無法通過驗證，沒換掉時後端拒絕啟動。在已安裝後端相依套件的環境產生金鑰：

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

- **加密範圍**：自訂 API 工具的 `headers`、`auth_config` 與 MCP 伺服器的 `env_vars`、`headers`、`oauth_config`、`oauth_tokens` 寫入資料庫前以此金鑰加密（存成 `fernet:` 開頭的內容），資料庫或備份外流時不會直接暴露憑證。舊版以明文存放的值在後端啟動時自動改為加密，不是 JSON 物件的舊值會被清空，需要重新輸入。
- **管理 API 的遮蔽**：工具與 MCP 伺服器的回應以 `••••••••` 取代秘密值，憑證寫入後不會再從 API 讀出。`key_name`、`key_in`、`username` 等設定照常顯示，OAuth 權杖不會出現在回應中。秘密值包括：
  - `Accept`、`Accept-Encoding`、`Accept-Language`、`Cache-Control`、`Content-Type`、`User-Agent` 以外的標頭。
  - `auth_config` 中的 `token`、`key_value`、`password`、`client_secret`。
  - MCP 伺服器的所有環境變數與 OAuth `client_secret`。
- **更新憑證**：送出的內容取代整個欄位，其中仍為 `••••••••` 的項目沿用已儲存的值。下列情況不沿用：
  - 沒有已儲存的值可沿用：回傳 `400`。
  - 自訂 API 工具改到不同的協定、主機或連接埠：仍為 `••••••••` 的項目回傳 `400`，沒有送出的欄位則清除其中的秘密值，都要重新輸入。
  - 只改變 OAuth2 的 token URL：`auth_config` 中仍為 `••••••••` 的項目回傳 `400`。
- **更換或遺失金鑰**：已儲存的憑證無法以其他金鑰解密。管理 API 對這些工具與 MCP 伺服器回傳 `credentials_unreadable: true`，無法解密的欄位為 `null`；重新輸入憑證前，Agent 呼叫這些工具會失敗。如果只是金鑰設定錯誤，請先改回原本的金鑰再編輯，否則留空的憑證會被清除。
- **清除憑證**：不再需要的憑證，在編輯畫面留空並儲存即可清除。
- **備份**：請把 `TOOL_SECRETS_KEY` 與資料庫備份一起妥善保存。只還原資料庫而沒有原本的金鑰時，所有工具憑證都要重新輸入。

## 網路存取控制

| 變數 | 程式預設值 | 範本值 | 說明 |
|---|---|---|---|
| `ALLOWED_ORIGINS` | `http://localhost:3001,https://localhost:3001` | 同左 | CORS 允許的來源（逗號分隔，允許攜帶 Cookie） |
| `DEVTUNNEL_URL` | 空 | 空 | 額外加入 CORS 白名單的一個來源，例如 Dev Tunnels 網址 |
| `RATE_LIMIT_ENABLED` | `true` | `true` | 是否啟用速率限制 |
| `RATE_LIMIT_PER_MINUTE` | `300` | `300` | 每個來源 IP 在 60 秒內的請求上限，超過回傳 `429` 與 `Retry-After`；每頁載入會呼叫 6～10 個 API，設得太低時正常瀏覽也會收到 `429` |
| `FORWARDED_ALLOW_IPS` | 空 | 註解範例 `127.0.0.1` | 反向代理的位址，後端信任這些位址送來的 `X-Forwarded-For`（交給 uvicorn 的 `forwarded_allow_ips`）；未設定時 uvicorn 不處理代理標頭（`proxy_headers`）。只在以 `python main.py` 啟動時生效 |

> [!NOTE]
> 速率限制與 [登入失敗節流](#登入失敗節流) 的依位址計數都以連線的來源 IP 計算。未設定 `FORWARDED_ALLOW_IPS` 時，用戶端送來的 `X-Forwarded-For` 一律不採信，經由 Vite 開發代理或反向代理連線的所有使用者來源 IP 相同，會共用同一個額度、同一個登入失敗計數與同一個註冊次數。
>
> `FORWARDED_ALLOW_IPS` 的設定方式：
> - **反向代理**：只有在後端前方的反向代理會「覆寫」`X-Forwarded-For`（例如 nginx 的 `proxy_set_header X-Forwarded-For $remote_addr;`）時，才設為該代理的位址，之後以真實用戶端 IP 計算。
> - **Vite 開發代理**：**不可**為它設定此值。它原樣轉送用戶端送來的標頭，任何人都能偽造來源 IP 繞過速率限制與依位址的登入失敗節流。
> - **`deploy/` 部署**：`gen-env.sh` 設為容器內 nginx 的位址；前方還有反向代理時另外設定 `FRONT_PROXY_IP`，見 [Docker Compose 部署（deploy/.env）](#docker-compose-部署deployenv)。

速率限制在每個後端行程的記憶體中計數，追蹤的位址數有上限（見 [資源上限](#資源上限)）。超過時一律回傳 `429`，不會以 `403` 拒絕位址（舊版從未被填入的 IP 封鎖名單已移除）。

同一個來源 IP 在一個視窗（60 秒）內只在第一次被擋時寫一筆警告（含路徑），視窗結束時再寫一筆被擋次數與各路徑的次數；每個被擋的請求仍會出現在存取日誌（`status=429`）。

## 伺服器與執行環境

| 變數 | 程式預設值 | 範本值 | 說明 |
|---|---|---|---|
| `ENVIRONMENT` | `development` | `development` | 目前只改變啟動日誌中 CORS 模式的說明文字（`backend/app/middleware.py`）；Cookie 的 `Secure` 不依此推導，由 `COOKIE_SECURE` 設定 |
| `HOST` | —（必填） | `127.0.0.1` | `python main.py` 的監聽位址（可用 `--host` 覆寫）。只有本機或同一台主機上的反向代理連入時保持 `127.0.0.1`；容器或其他主機上的反向代理需要連入時才改為 `0.0.0.0` |
| `PORT` | `8001` | `8001` | 預設埠號（可用 `--port` 覆寫） |
| `RELOAD` | —（必填） | `false` | 程式碼變更時自動重新載入，只在開發時設為 `true`（可用 `--reload` 或 `--no-reload` 覆寫） |
| `ENABLE_API_DOCS` | —（必填） | `false` | 是否提供 `/docs`、`/redoc` 與 `/openapi.json` 互動式文件；這些頁面列出所有端點與參數，對外服務時請保持 `false`，此時三個路徑都不提供 |
| `LOG_LEVEL` | `INFO` | `INFO` | 主控台與 `app.log` 的日誌層級，可填 `DEBUG`、`INFO`、`WARNING`、`ERROR`、`CRITICAL`（不分大小寫），其他值會讓後端拒絕啟動。`INFO` 記錄每個 `/api` 請求的存取紀錄、模型呼叫與工具呼叫；`WARNING` 只剩失敗、逾時與速率限制等警告 |
| `LOG_DIR` | —（必填） | `logs` | 日誌目錄，不存在時自動建立 |

日誌（格式與欄位見 [架構說明：日誌與請求追蹤](architecture.md#日誌與請求追蹤)）：

- **檔案**：應用程式日誌寫入 `LOG_DIR/app.log`；安全事件不受 `LOG_LEVEL` 影響，管理操作寫入 `LOG_DIR/security-admin.log`，其他寫入 `LOG_DIR/security.log`。三者格式相同、各自依大小輪替，都在第一筆紀錄寫入時才開啟。
- **第三方套件**：自行把層級設成 `DEBUG` 的套件（例如 jieba）同樣受 `LOG_LEVEL` 限制。`httpx`、`httpcore`、`httpx2` 與 `httpcore2` 固定為 `WARNING`，完整請求網址（可能含查詢字串型 API 金鑰）不會寫進日誌。
- **安全日誌寫入失敗**：事件改寫到主控台與 `app.log`，`GET /health` 的 `security_log` 由 `ok` 變成 `failing`（狀態碼仍為 `200`）。
- **同時執行多個後端**（例如另一組測試用的後端）：請各自設定不同的 `LOG_DIR`。Windows 上正在開啟的檔案無法改名，共用時到達輪替大小就無法輪替，紀錄會遺失。
- **後端測試（pytest）**：安全事件一律寫到該次測試的暫存目錄，不會寫進 `LOG_DIR`。

`HOST`、`PORT`、`RELOAD` 與 `FORWARDED_ALLOW_IPS` 只在以 `python main.py` 啟動時套用；以其他方式啟動（例如直接執行 `uvicorn main:app`）時不會套用，但 `HOST` 與 `RELOAD` 仍是必填。

停止服務時，進行中的請求最多再等 5 秒（`SHUTDOWN_GRACE_SECONDS`）就取消，還沒產生完的回答不會保存。

### Docker Compose 部署（deploy/.env）

以 `deploy/docker-compose.yml` 部署時，compose 的變數與後端容器的環境變數（`env_file`）都來自 `deploy/.env`，後端容器以 `python main.py` 啟動。逐步說明見 [部署指南](deployment.md)。

`deploy/docker-compose.yml` 不內建任何密碼與網路設定，下列變數缺少任一項時 `docker compose` 拒絕啟動：

| 變數 | 說明 |
|---|---|
| `POSTGRES_PASSWORD`、`POSTGRES_APP_USER`、`POSTGRES_APP_PASSWORD` | 同 [PostgreSQL 非超級使用者帳號](#postgresql-非超級使用者帳號) |
| `WEB_PORT` | 主機上對應到 `web`（nginx）容器 80 埠的連接埠 |
| `WEB_CONTAINER_IP` | `web` 容器在 compose 網路中的固定 IP |
| `NETWORK_SUBNET` | compose 網路 `askmiao-net` 的子網路；請選不與公司內網、VPN 或主機上其他 Docker 網路重疊的網段 |
| `FRONT_PROXY_IP` | 前方反向代理連到 `web` 容器時的來源位址。設定後，nginx 採信這個位址送來的 `X-Forwarded-For` 與 `X-Forwarded-Proto`，所以該代理必須覆寫這兩個標頭。前方沒有反向代理時留空，但這一行（`FRONT_PROXY_IP=`）仍要保留；見 [以 HTTPS 對外提供](deployment.md#以-https-對外提供) |
| `SEARXNG_SECRET` | `searxng` 容器的加密金鑰，見 [SearXNG](#searxng) |
| `BACKEND_MEMORY_LIMIT` | 後端容器的記憶體上限，例如 `6g`；估算方式見 [部署指南](deployment.md#2-產生-deployenv) |

`deploy/gen-env.sh` 產生這份檔案：必須以環境變數提供 `PUBLIC_ORIGIN`、`WEB_PORT`、`NETWORK_SUBNET`、`WEB_CONTAINER_IP`、`BACKEND_MEMORY_LIMIT`，`PUBLIC_ORIGIN` 以 `https://` 開頭時還要提供 `FRONT_PROXY_IP`；`deploy/.env` 已存在時拒絕覆寫。腳本複製 `backend/.env.example`，再在檔尾附加下列值：

| 變數 | 寫入的值 |
|---|---|
| `HOST` | `0.0.0.0`，讓 nginx 容器連入 |
| `ENVIRONMENT` | `production` |
| `COOKIE_SECURE` | `PUBLIC_ORIGIN` 以 `https://` 開頭時為 `true`，否則為 `false` |
| `TOOL_SECRETS_KEY` | 隨機產生的 Fernet 金鑰 |
| `POSTGRES_PASSWORD`、`POSTGRES_APP_USER`、`POSTGRES_APP_PASSWORD` | 隨機產生的兩組密碼；帳號為 `askmiao_app` |
| `DATABASE_URL` | 以上述帳號連到 `postgres:5432` 的 `chatbot` 資料庫 |
| `WEB_SEARCH_ENDPOINT` | `http://searxng:8080/search` |
| `SEARXNG_SECRET` | 隨機產生的 64 個十六進位字元 |
| `ALLOWED_ORIGINS` | `PUBLIC_ORIGIN` |
| `PUBLIC_URL` | `PUBLIC_ORIGIN`；`EMAIL_ENABLED=true` 時才會用到，見 [寄信](#寄信) |
| `FORWARDED_ALLOW_IPS` | `WEB_CONTAINER_IP`；容器內的 nginx 以 `X-Forwarded-For: $remote_addr` 覆寫該標頭，速率限制與登入失敗節流因此以真實用戶端 IP 計算（前方還有反向代理時，需要設定 `FRONT_PROXY_IP`） |
| `FRONT_PROXY_IP` | 輸入的值，沒有提供時為空 |
| `WEB_PORT`、`WEB_CONTAINER_IP`、`NETWORK_SUBNET`、`BACKEND_MEMORY_LIMIT` | 輸入的值 |

容器內的 nginx（`deploy/nginx.conf`）只在送出訊息、上傳文件與上傳技能的四個路徑接受 120 MiB 以內的請求本文，並且邊收邊轉送給後端；其他路徑只接受 1 MiB，超過時回傳與後端相同的 `413`。`MAX_FILE_SIZE_MB` 大於 11 時，後端的文件上傳本文上限（見 [資源上限](#資源上限)）會超過 120 MiB，超過 120 MiB 的上傳先被 nginx 以 `413` 拒絕。

## 資源上限

這些程式常數保護單一後端行程的可用性與操作者的付費用量，**不是** `.env` 設定。集中定義在 [`backend/app/core/limits.py`](../backend/app/core/limits.py)，少數定義在單一模組中，表中註明檔案。調整時請修改原始碼並同步更新本節。

**請求與聊天**

| 常數 | 值 | 說明 |
|---|---|---|
| `MAX_REQUEST_BODY_BYTES` | 1 MiB | 一般 API 請求的本文上限，超過回傳 `413`；`Content-Length` 超過時直接拒絕，分塊傳輸邊讀邊計數。`POST /api/chat/send`、`/api/documents/upload`、`/api/skills/upload`、`/api/skills/upload-folder` 另有較大的上限，讀取本文前先依資料庫中帳號的現況檢查：沒有有效的登入回傳 `401`，後三個路徑的非管理員回傳 `403` |
| `MAX_CHAT_REQUEST_BODY_BYTES` | 約 27.7 MiB | `POST /api/chat/send` 的本文上限（附件總量 20 MiB 經 base64 膨脹 4/3 後再加 1 MiB） |
| 文件上傳本文上限 | `MAX_FILES_PER_UPLOAD` × `MAX_FILE_SIZE_MB` MiB + 1 MiB | `POST /api/documents/upload` 的本文上限（範本值 `MAX_FILE_SIZE_MB=10` 時為 101 MiB）。以 `deploy/` 部署時另受 nginx 的 120 MiB 限制 |
| `MAX_FILES_PER_UPLOAD` | 10 | 單次上傳的檔案數 |
| `LARGE_BODY_GRACE_SECONDS`、`LARGE_BODY_MIN_BYTES_PER_SECOND` | 60 秒、每秒 32 KiB | 上述四個路徑傳完本文的時限：60 秒，再依 `Content-Length` 每 32 KiB 加 1 秒（沒有 `Content-Length` 時以該路徑的本文上限計算），例如 27.7 MiB 約 16 分鐘；超過回傳 `408` |
| `MAX_HELD_CHAT_BODY_BYTES_PER_USER`、`MAX_HELD_CHAT_BODY_BYTES` | 64 MiB、512 MiB | 處理中的 `POST /api/chat/send` 本文占用的記憶體，每位使用者合計與整個行程合計，回應結束才釋放。超過回傳 `429` 與 `Retry-After: 5`；單一請求就超過 64 MiB 時回傳 `413`。以本文大小加上每個 `,`、`[`、`{` 各 128 位元組（`JSON_ITEM_BYTES`）估算，不到 1 MiB 的請求不受整個行程的上限限制。設定 `BACKEND_MEMORY_LIMIT` 時請計入：整個行程用滿時，連同處理時的副本估計約 0.7 GiB（附件都是文件）至 1.7 GiB（附件都是圖片），不含解析行程 |
| `MAX_REPORTED_VALIDATION_ERRORS`、`MAX_VALIDATION_MESSAGE_CHARS` | 20 項、500 字元 | `422` 回應最多列出的錯誤數，以及每項 `loc` 與 `msg` 中文字的長度，超過的部分截斷 |
| `MAX_FILENAME_BYTES` | 255 位元組 | 檔名以 UTF-8 計算的長度（Linux 檔案系統的檔名上限）。知識庫上傳超過時該檔回報 `400`；聊天附件與對話檔案的檔名超過時截斷並保留副檔名。工具參數 `target_document`、`author` 也最多 255 字元 |
| `MAX_CHAT_MESSAGE_CHARS` | 20,000 字元 | 單則聊天訊息長度，超過回傳 `422` |
| `MAX_CHAT_ATTACHMENTS` | 5 | 單則訊息的附件數 |
| `MAX_CHAT_ATTACHMENT_BYTES` | 15 MiB | 單一附件解碼後的大小；附件的 `data_url` 必須是 base64 編碼的 `data:` URL，遠端網址會被拒絕 |
| `MAX_CHAT_ATTACHMENTS_TOTAL_BYTES` | 20 MiB | 單則訊息所有附件解碼後的合計大小 |
| `MAX_ATTACHMENT_TEXT_CHARS` | 50,000 字元 | 每個附件放進模型脈絡的文字上限（超過的部分截斷），也是請求中附件 `content` 欄位與存回資料庫的附件文字的長度上限 |
| `MAX_USER_ATTACHMENT_STORAGE_BYTES` | 200 MiB | 每位使用者存在資料庫的對話資料總量：所有訊息與回答的內容、研究過程與附件文字，加上對話檔案的大小（PostgreSQL 以位元組計算，SQLite 的文字以字元計算）。超過時送出訊息回傳 `413`，研究助理也無法再建立檔案，但已開始的回答仍會保存；系統不會自動清除，刪除對話或對話檔案即可釋放 |
| `MAX_CONCURRENT_CHAT_STREAMS_PER_USER` | 2 | 每位使用者同時產生中的回答數，超過回傳 `429`；名額在回答結束或被停止時釋放，用戶端中斷連線不會釋放 |
| `MAX_GENERATION_FOLLOWERS` | 10 | 重新連上同一個產生中回答（`GET /api/chat/conversations/{conversation_id}/generation`）的同時連線數，超過回傳 `429` |
| `ACCESS_RECHECK_SECONDS` | 3 秒 | 產生回答時，每隔多久重新確認帳號與 API 連線。帳號被停用、刪除或變更密碼，或連線、模型不再開放給這個帳號時，回答停止且不會保存；管理員改為一般使用者時，他在個人連線上的回答也會停止 |
| `MAX_LISTED_CONVERSATIONS`（`services/chat_service.py`） | 200 | `GET /api/chat/conversations` 只列最近更新的 200 段對話 |
| `MAX_CONVERSATION_MESSAGES`（`services/chat_service.py`） | 500 | `GET /api/chat/conversations/{conversation_id}/messages` 單次最多回傳的訊息數（`limit` 的上限） |
| `MAX_HISTORY_ATTACHMENT_CHARS`（`services/chat_service.py`） | 50,000 字元 | 前文帶入的先前使用者訊息附件文字合計上限，從最新的訊息往前計算；等於 `MAX_ATTACHMENT_TEXT_CHARS` |

**對話檔案**

| 常數 | 值 | 說明 |
|---|---|---|
| `MAX_CONVERSATION_FILE_BYTES` | 15 MiB | 單一對話檔案的大小，等於 `MAX_CHAT_ATTACHMENT_BYTES`；研究助理產生或修改的檔案超過時工具回傳錯誤 |
| `MAX_CONVERSATION_FILES` | 100 | 每個對話的檔案數（含使用者上傳的附件），超過時送出附件回傳 `400`、建立檔案的工具回傳錯誤 |
| `MAX_FILE_TOOL_CONTENT_CHARS` | 200,000 字元 | 建立或修改檔案時，`content` 字串的長度，以及簡報標題、項目與備忘稿的合計長度；試算表另以儲存格數限制 |
| `MAX_SPREADSHEET_CELLS` | 200,000 | 建立 `.xlsx`、`.csv` 時的儲存格總數 |
| `MAX_PRESENTATION_SLIDES` | 100 | 建立 `.pptx` 時的投影片數 |
| `MAX_FILE_EDITS` | 50 | 單次修改的文字取代（`edits`）數 |
| `MAX_GENERATED_PDF_PAGES` | 500 | 產生的 PDF 頁數，超過時不存檔並回傳錯誤 |
| `FILE_READ_PAGE_CHARS` | 15,000 字元 | `read_conversation_file` 每次回傳的文字上限，其餘以 `next_offset` 分段讀取 |
| `FILE_TEXT_CACHE_ENTRIES` | 8 | `read_conversation_file` 快取擷取文字的檔案數，同一個檔案分段讀取時不重新解析 |
| `FILE_PREVIEW_TEXT_CHARS` | 200,000 字元 | 檔案預覽中 Markdown 與文字檔顯示的長度 |
| `FILE_PREVIEW_ITEMS` | 5,000 | Word 預覽的區塊數，以及簡報預覽的文字與表格項目數 |
| `FILE_PREVIEW_SHEET_ROWS`、`FILE_PREVIEW_SHEET_COLUMNS` | 500 列、50 欄 | 試算表、CSV 與文件內表格預覽的大小 |
| `FILE_PREVIEW_SHEETS`、`FILE_PREVIEW_CELLS`、`FILE_PREVIEW_TOTAL_CHARS` | 100 張、100,000 格、5,000,000 字元 | 試算表預覽的工作表數，以及一份 Word、簡報、試算表或 CSV 預覽中表格的儲存格總數與文字總長度，超過的部分不顯示。除了最後一張，每張工作表最多使用剩餘額度的一半 |
| `FILE_PREVIEW_PAGE_DPI`、`FILE_PREVIEW_PAGE_MAX_PIXELS` | 120 dpi、2,000 像素 | PDF 預覽每一頁轉成圖片的解析度，以及圖片最長邊的上限 |
| `FILE_PREVIEW_PDF_CACHE_ENTRIES` | 2 | 預覽時留在記憶體中的 PDF 對話檔案數，逐頁轉圖時不必每頁都從資料庫重讀整個檔案（最多約 2 × 15 MiB） |
| `FILE_VIEW_TOKEN_SECONDS` | 300 秒 | 網頁檔預覽權杖的有效時間。權杖另外綁定同時設定的 HttpOnly Cookie `askmiao_file_viewer`，只能在同一個瀏覽器中開啟，經 HTTPS 或 localhost 使用時還必須以 iframe 開啟 |

**工具與出站請求**

| 常數 | 值 | 說明 |
|---|---|---|
| `MAX_TOOL_RESULT_CHARS` | 20,000 字元 | 每次工具呼叫的結果放進模型脈絡前的上限，超過的部分截斷 |
| `MAX_TOOL_CALLS_PER_ANSWER`、`MAX_TOOL_CALL_CHARS_PER_ANSWER` | 1,000 次、4,000,000 字元 | 一次提問中模型要求的工具呼叫數，以及含有工具呼叫的模型回覆合計長度，子代理一起計算；超過任一項後不再執行工具，請模型直接作答 |
| `MAX_AGENT_TURNS` | 30 | 代理模式最多呼叫模型幾輪，用完後請模型回報進度 |
| `MAX_RESEARCH_KNOWLEDGE_SEARCHES`、`MAX_RESEARCH_WEB_SEARCHES`、`MAX_RESEARCH_TURNS` | 6 次、4 次、12 輪 | 查證模式每次提問最多查幾次知識庫、搜尋幾次網路、呼叫模型幾輪；任一項用完就請模型以已取得的資料作答。重複的網路搜尋回傳先前的結果，但仍計入次數 |
| `MAX_AGENT_KNOWLEDGE_SEARCHES`、`MAX_AGENT_KNOWLEDGE_MISSES` | 12 次、8 次 | 代理模式每次提問（主代理與每個子代理各自計算）最多呼叫知識庫工具幾次，以及 `search_knowledge_base` 累計幾次查無資料後停止查知識庫。停止只停知識庫，其他工具照常，見 [Agent 與工具](agent.md) |
| `AGENT_TOOL_RESULT_BUDGET_CHARS` | 40,000 字元 | 代理模式中所有工具結果合計的上限，超過時從最舊的換成一行說明；Claude 改用下面兩項 |
| `CLAUDE_TOOL_CLEARING_TRIGGER_TOKENS` | 100,000 token | 代理模式使用 Claude 時，輸入超過這個長度就由 API 清除較早的工具結果 |
| `CLAUDE_KEPT_TOOL_USES` | 6 次 | 清除時保留最近幾次工具呼叫的結果 |
| `MAX_PLAN_STEPS` | 12 | 代理模式計畫最多幾步 |
| `MAX_PLAN_STEP_CHARS` | 120 字元 | 計畫每一步的長度上限 |
| `MAX_QUESTION_CHARS` | 300 字元 | 代理模式中 `ask_user` 問題的長度上限 |
| `MAX_QUESTION_OPTIONS` | 4 | `ask_user` 最多幾個選項 |
| `MAX_QUESTION_OPTION_CHARS` | 60 字元 | 每個選項的長度上限 |
| `MAX_QUESTION_ANSWER_CHARS` | 2,000 字元 | 使用者回答的長度上限 |
| `MAX_STEP_NOTE_CHARS` | 300 字元 | 研究步驟進度說明的長度上限，超過的部分截斷 |
| `MAX_EMPTY_CUT_OFF_REPLIES` | 2 | 整次輸出都用在思考、到達輸出上限仍沒有內容時，每次提問最多請模型再試幾次；每個子代理分開計算 |
| `MAX_STEP_ARGUMENT_CHARS`、`MAX_STEP_ARGUMENTS` | 8,000 字元、50 個 | 研究步驟紀錄中工具參數的合計長度，超過時只列出前 50 個參數並縮短各自的內容；核准卡片與工具收到的仍是完整參數 |
| `FILE_CHECK_ITEMS` | 20 | 建檔結構檢查最多列出幾個標題、工作表或投影片標題，以及網頁檔最多列出幾個外部網站 |
| `MAX_IMAGE_ZOOMS`、`IMAGE_ZOOM_SIDE` | 6 次、1,024 像素 | 每次提問可以用 `zoom_image` 放大圖片的次數，以及放大後最長邊的像素 |
| `MAX_AGENT_INSTRUCTIONS_CHARS` | 4,000 字元 | 組織指示與個人指示各自的長度上限 |
| `MAX_SUBAGENT_TASKS` | 3 | `delegate_research` 一次最多幾個子任務，也就是同時執行的子代理數 |
| `MAX_SUBAGENT_TURNS` | 8 | 每個子代理最多呼叫模型幾輪，用完時請它依現有資料回報 |
| `MAX_SUBAGENT_TASK_CHARS` | 1,000 字元 | 子任務說明的長度上限 |
| `MAX_SUBAGENT_TITLE_CHARS` | 60 字元 | 子任務標題的長度上限 |
| `MAX_TOOL_NAME_CHARS` | 64 字元 | 交給模型的工具函式名稱長度（OpenAI 等供應商的上限）；由 OpenAPI operationId 或 MCP 產生的名稱超過時截斷並加上 8 碼雜湊，手動建立或匯入的名稱超過時回傳 `400` |
| `MAX_OPENAPI_SCHEMA_REFS` | 200 | 解析 OpenAPI 規格時，每個參數或請求主體 schema 最多展開的 `$ref` 數；超過的參照與循環參照改以只含說明的物件 schema 取代 |
| `MAX_OPENAPI_SCHEMA_DEPTH` | 32 | 解析 OpenAPI 規格時，參數或請求主體 schema 展開的巢狀層數（`$ref`、`properties`、`items`、`allOf` 等每進一層計一次）；更深的部分改以只含說明的物件 schema 取代 |
| `MAX_OPENAPI_DOCUMENT_BYTES` | 10 MiB | 匯入時每份文件的大小：規格（含 Arazzo）、Overlay、Overlay 指向的規格、Arazzo 的 `sourceDescriptions` 與外部參照文件，貼上的內容與從網址取得的都適用 |
| `MAX_OPENAPI_EXTERNAL_DOCUMENTS`、`MAX_OPENAPI_TOTAL_BYTES` | 20 份、30 MiB | 解析外部 `$ref` 時最多下載的外部參照文件數，以及規格與外部參照文件的合計大小；超過時其餘文件不載入，改列在警告中。Arazzo 的 `sourceDescriptions` 同樣最多 20 個，Overlay 加入的內容合計也以 30 MiB 為限，超過回傳 `400` |
| `OPENAPI_FETCH_TIMEOUT_SECONDS`、`OPENAPI_FETCH_MAX_REDIRECTS` | 15 秒、5 次 | 從網址取得上述文件的逾時與轉址次數，每一跳都重新做 SSRF 檢查 |
| `OPENAPI_PARSE_LIMITS` | 120 秒、1 GiB、128 MiB | 在獨立行程中解析每份規格的時間、記憶體與結果大小，超過時這份規格無法匯入 |
| `MAX_OPENAPI_OPERATIONS`、`MAX_OPENAPI_EXPANDED_CHARS`、`MAX_OPENAPI_URI_CHARS` | 5,000 個、134,217,728 字元、2,048 字元 | 一份規格的操作數、展開參照後的合計長度（Arazzo 的每個來源是此值除以 `sourceDescriptions` 的數量），以及 `$id`、`$self`、`$ref` 與伺服器網址的長度；超過時這份規格無法匯入，Arazzo 的來源則不載入，改列在警告中 |
| `MAX_OPENAPI_WARNINGS` | 100 則 | 匯入結果最多列出的警告數，其餘只告知則數 |
| `MAX_OVERLAY_ACTIONS`（`services/openapi_overlay.py`）、`MAX_OVERLAY_WORK` | 500、20,000,000 步 | 單份 Overlay 的 `actions` 數，以及一次匯入中所有 Overlay 的 JSONPath 運算量，超過回傳 `400` |
| `MAX_JSONPATH_CHARS`、`MAX_JSONPATH_NODES`（`services/jsonpath.py`） | 2,000 字元、100,000 個 | Overlay 與 Arazzo 工作流程中 JSONPath 運算式的長度，以及單次查詢走訪的節點數，超過即失敗 |
| `MAX_ARAZZO_WORKFLOWS`、`MAX_ARAZZO_STEPS` | 200 個、1,000 個 | 一份 Arazzo 文件的工作流程數與步驟合計，超過時匯入回傳 `400` |
| `MAX_ARAZZO_VALUE_CHARS`、`MAX_ARAZZO_WORK` | 33,554,432 字元、10,000,000 步 | 一次 Arazzo 工作流程工具呼叫處理的資料合計長度，以及條件與選擇器的運算量，超過即失敗；匯入時檢查文件中的 regex 條件也以同樣的步數為限，超過回傳 `400` |
| `MAX_ARAZZO_STEP_RUNS`、`MAX_ARAZZO_WORKFLOW_SECONDS` | 50 次、300 秒 | 一次 Arazzo 工作流程工具呼叫執行的步驟總數（含 `retry`、`goto` 與巢狀工作流程）與總時限，超過即失敗，避免 `goto` 或 `retry` 形成迴圈 |
| `MAX_ARAZZO_RETRY_AFTER_SECONDS` | 30 秒 | `retry` 動作每次等待的上限（`retryAfter`，或回應中以秒數表示的 `Retry-After`），也不超過剩餘時限 |
| `MAX_ARAZZO_NESTED_WORKFLOWS` | 5 層 | 工作流程以 `dependsOn`、步驟或動作的 `workflowId` 呼叫其他工作流程的巢狀層數 |
| `MAX_REGEX_CONTEXT_CHARS`（`services/arazzo.py`）、`MAX_REGEX_CHARS`、`MAX_REGEX_STATES` | 20,000 字元、1,000 字元、2,000 個 | Arazzo `successCriteria` 的 regex 條件只比對內容的前 20,000 字元；樣式的長度與展開後的狀態數超過時工作流程失敗，JSONPath 的 `match()`、`search()` 也適用這兩項上限 |
| `MAX_KB_CATALOG_CHARS`、`MAX_KB_CATALOG_SUMMARY_CHARS` | 4,000 字元、800 字元 | `search_knowledge_base` 工具說明中文件目錄（檔名與摘要）的長度，以及其中每份摘要轉義後的長度；目錄每次呼叫模型都會送出，超過時只列出前面的文件並告知其餘份數 |
| `MAX_SEARCH_QUERY_CHARS` | 500 字元 | `search_knowledge_base`、`web_search` 與 `web_fetch` 的 `query` 長度，超過的部分截斷 |
| `MAX_QUERY_DATES` | 31 個 | 一次知識庫查詢最多比對的不同日期數，其餘忽略 |
| `MAX_FILTER_KEYWORD_CHARS`、`MAX_FILTER_KEYWORDS` | 1,000 字元、50 個 | `filter_and_count_records` 的 `keyword` 長度與其中的關鍵字數，超過時工具回傳錯誤 |
| `MAX_WEB_URL_CHARS` | 8,192 字元 | `web_fetch` 的 `url` 長度，超過時工具回傳錯誤 |
| `MAX_MCP_CATALOG_CHARS` | 8,000 字元 | `read_mcp_resource`、`get_mcp_prompt` 工具說明中各自列出的 MCP resources 或 prompts 清單長度；放不下的伺服器不列出並寫入警告日誌 |
| `MAX_TEXT_CLEANUP_CHARS` | 2,000,000 字元 | 讀取網頁時，抽取文字前先截斷 HTML 的長度 |
| `WEB_SEARCH_TIMEOUT_SECONDS`、`MAX_WEB_SEARCH_RESULTS` | 15 秒、10 筆 | 呼叫 SearXNG 的逾時；`web_search` 的 `max_results` 超過時夾到 10 筆 |
| `WEB_SEARCH_READ_PAGES`、`WEB_SEARCH_READ_DEADLINE_SECONDS`、`WEB_SEARCH_PAGE_PASSAGE_CHARS` | 3 頁、5 秒、1,000 字元 | `web_search` 同時讀取前 3 筆在白名單內的結果網頁；5 秒內沒讀完的頁面略過，照常回傳結果；每頁附上的相關段落合計不超過 1,000 字元 |
| `WEB_PASSAGE_CHARS` | 500 字元 | 網頁內文切成段落的長度（相鄰的短區塊合併，過長的區塊切開） |
| `MAX_WEB_PAGE_PASSAGE_CHARS` | 30,000 字元 | 每頁最多拿前多少字元的內文來挑段落；斷詞與排名不受 `WEB_SEARCH_READ_DEADLINE_SECONDS` 限制，30,000 字元約 0.3 秒，100,000 字元約 1.1 秒 |
| `WEB_FETCH_TIMEOUT_SECONDS` | 12 秒 | 讀取網頁的逾時 |
| `WEB_FETCH_MAX_REDIRECTS` | 5 次 | 讀取網頁的轉址次數，每一跳都重新做 SSRF 檢查並比對 `WEB_FETCH_ALLOWED_DOMAINS` |
| `WEB_FETCH_MAX_BYTES` | 5 MiB | 讀取網頁的回應大小。`web_search` 自動讀取時只接受 `text/html`、`application/xhtml+xml`、`text/plain`；`web_fetch` 另外接受其他 `text/*`、JSON、XML 與沒有標示類型的回應。PDF 等二進位內容都回傳錯誤 |
| `WEB_FETCH_MAX_CHARS` | 3,500 字元 | `web_fetch` 回傳的內文長度 |
| `MAX_LINKED_PAGE_FETCHES` | 20 次 | 每次提問中，`web_fetch` 讀取「只在網頁內容、知識庫片段、搜尋摘要、技能內容或附件的文字中出現的網址」的次數，重複讀取也計入，主代理與子代理合計 |
| `MAX_WEB_TITLE_CHARS` | 200 字元 | 網頁標題的長度，超過的部分截斷 |
| `MAX_OUTBOUND_FETCH_SECONDS` | 60 秒 | 讀取網頁或從網址取得規格時，每個網址（含轉址）的總時間 |
| `MAX_INFLATED_CHUNK_BYTES` | 64 KiB | 壓縮的回應每次解壓縮的大小，解壓後的內容同樣計入各項大小上限。壓縮格式只接受 gzip 與 deflate |
| `MAX_DATE_RANGE_CHARS`（`rag/tools.py`） | 200 字元 | `filter_and_count_records` 的 `date_range` 長度 |
| `MAX_TARGET_DATES`（`rag/tools.py`） | 31 個 | `date_range` 展開後的日期或月份數，每個都比對西元與民國年的多種寫法 |
| `MAX_FILTER_RANGE_DAYS`（`rag/tools.py`） | 31 天 | 日期區間最多逐日展開幾天，更長的區間請改用月份 |
| `MAX_FILTER_RECORDS`（`rag/tools.py`） | 50 筆 | `filter_and_count_records` 的回傳筆數，`limit` 超過時夾到 50 |
| `MAX_API_TOOL_RESPONSE_BYTES`（`api/api_tools.py`） | 1 MiB | 自訂 API 工具的回應本文上限，超過即中止讀取並回傳 `502` |
| `MAX_API_TOOL_TEXT_CHARS`（`api/api_tools.py`） | 4,000 字元 | 自訂 API 工具的回應不是 JSON（`Content-Type` 不含 `application/json`，或內容無法解析）時，回傳給模型的文字長度 |
| `MAX_API_TOOL_REDIRECTS`（`api/api_tools.py`）、`MAX_MCP_HTTP_REDIRECTS`（`services/mcp_service.py`） | 5 次、5 次 | 自訂 API 工具與 HTTP MCP 手動跟隨轉址的次數上限：轉址回應的本文不讀取，每一跳都重新做 SSRF 檢查。HTTP MCP 與自訂 API 工具的 `GET`、`HEAD`、`OPTIONS` 以外的方法只跟隨同一來源的轉址；自訂 API 工具的 `GET`、`HEAD`、`OPTIONS` 轉址到其他來源時不轉送憑證標頭。整個呼叫（含轉址）的總時限是該工具或伺服器的 `timeout` 設定，自訂 API 工具逾時回傳 `504` |
| `MAX_OAUTH_RESPONSE_BYTES`、`OAUTH_TIMEOUT_SECONDS`、`OAUTH_MAX_REDIRECTS`（`services/oauth_client.py`） | 256 KiB、15 秒、3 次 | OAuth 請求（自訂 API 工具的 OAuth2 client credentials 權杖端點，MCP OAuth 的中繼資料、用戶端註冊與權杖端點）的回應大小、整個請求（含轉址）的時限，以及只跟隨同一來源轉址的次數；連線一律經 SSRF 驗證 |
| `MAX_CACHED_TOKENS`（`services/oauth_client.py`） | 1,000 | 行程內快取的 OAuth2 client credentials 權杖數，滿了以後整個清空 |
| `MAX_MCP_HTTP_RESPONSE_BYTES`（`services/mcp_service.py`） | 4 MiB | HTTP 傳輸 MCP 伺服器的單次回應上限 |
| `MAX_MCP_STDIO_LINE_BYTES`（`services/mcp_service.py`） | 4 MiB | `stdio` MCP 子行程單行 JSON-RPC 訊息的上限，與 HTTP 回應上限相同 |
| `MCP_STDERR_TAIL_BYTES`（`services/mcp_service.py`） | 2,048 位元組 | `stdio` 子行程的 stderr 持續讀出（避免管線寫滿而卡住），只保留最後這麼多位元組，子行程異常結束時寫入伺服器日誌 |
| `MAX_CONCURRENT_STDIO_PROCESSES`（`services/mcp_service.py`） | 4 | 同時存在的 `stdio` MCP 子行程數；等待空位最多到該伺服器的 `timeout` 設定，逾時即失敗 |
| `MCP_DISCOVER_PROBE_TIMEOUT_SECONDS`（`services/mcp_service.py`） | 5 秒 | 連線時以 `server/discover` 協商新版協定的等待時間（不超過伺服器的 `timeout`），逾時改用舊版的 `initialize` |
| `MAX_MCP_ERROR_BODY_BYTES`（`services/mcp_service.py`） | 64 KiB | HTTP MCP 回應不是 `200` 時，讀取本文以取出 JSON-RPC 錯誤的上限，超過時不解析 |
| `MAX_MCP_TOOL_PAGES`（`services/mcp_service.py`）、`MAX_MCP_LIST_CHARS`、`MAX_MCP_LIST_SECONDS` | 50 頁、4,194,304 字元、300 秒 | `tools/list`、`resources/list`、`prompts/list` 各自依 `nextCursor` 分頁讀取的頁數、合計長度與總時間，超過即失敗 |
| `MAX_MCP_TOOLS`、`MAX_MCP_TOOL_CHARS`、`MAX_MCP_SERVER_TOOLS_CHARS` | 128 項、32,000 字元、1,048,576 字元 | 每台 MCP 伺服器的工具數、單項工具定義的長度與所有工具定義的合計長度；超過的工具不儲存，探索結果的訊息會列出略過的項數 |
| `MAX_TOOL_SCHEMA_EXPANDED_CHARS`、`MAX_MCP_SERVER_EXPANDED_CHARS` | 1,048,576 字元、8,388,608 字元 | MCP 工具的參數定義展開 `$ref` 後的長度，分別是單項工具與同一台伺服器合計；超過的工具同樣略過 |
| `MAX_MCP_TOOL_DEFINITIONS_CHARS` | 120,000 字元 | 所有已啟用的 MCP 伺服器交給模型的工具定義合計長度；放不下的工具要由模型搜尋後才能使用，並寫入警告日誌。單項工具的參數定義展開後就超過此值時，探索時直接略過 |
| `MAX_MCP_SEARCH_RESULTS`、`MAX_MCP_SEARCH_RESULT_CHARS`、`MAX_MCP_SEARCH_NAMES` | 5 項、18,000 字元、60 個 | `search_mcp_tools` 每次回傳的工具數與合計長度，以及沒有符合時列出的工具名稱數；單項定義太長時只列出參數名稱 |
| `MAX_MCP_CATALOG_ITEMS`（`services/mcp_service.py`） | 200 個 | 每個伺服器的 resources 與 prompts 各只取前 200 個 |
| `MAX_MCP_URI_CHARS`（`services/mcp_service.py`） | 2,048 字元 | resource 的 URI 長度，超過的 resource 略過 |
| `MAX_MCP_CATALOG_DESCRIPTION_CHARS`（`services/mcp_service.py`） | 500 字元 | resource、prompt 與 prompt 參數的說明長度，超過的部分截斷 |
| `AUTHORIZATION_STATE_TTL_SECONDS`、`MAX_PENDING_AUTHORIZATIONS`（`services/mcp_oauth.py`） | 600 秒、1,000 個 | MCP OAuth 授權從開始到回呼的時限，以及行程內同時保留的待完成授權數（滿了以後先淘汰最早開始的） |
| `PROBE_TIMEOUT_SECONDS`（`services/mcp_oauth.py`） | 15 秒 | 開始 MCP OAuth 授權時，向 MCP 伺服器探測 `WWW-Authenticate` 的逾時 |
| `MAX_MCP_AUTH_CHALLENGE_CHARS` | 4,096 字元 | `WWW-Authenticate` 標頭的長度，超過時忽略整個標頭 |
| `APPROVAL_TIMEOUT_SECONDS`（`rag/tool_approval.py`） | 300 秒 | 等待使用者核准工具呼叫的時間，逾時視為拒絕 |
| `DNS_RESOLVER_MAX_WORKERS`（`core/ssrf_protection.py`） | 32、32 與 4 條執行緒 | SSRF 驗證在三個專用執行緒池中查詢 DNS，彼此不影響：`web_fetch` 與 `web_search` 讀取的網址用 32 條（`DnsPool.USER_URL`），非管理員的個人 API 連線用 32 條（`DnsPool.PERSONAL_LLM`），管理員設定的端點（自訂 API 工具、HTTP MCP、OAuth 與 OpenAPI 規格網址）用 4 條（`DnsPool.CONFIGURED_ENDPOINT`） |
| `MAX_DNS_LOOKUPS_PER_USER` | 4 個 | 前兩個執行緒池中，每位使用者各最多同時幾個查詢 |
| `DNS_RESOLVE_TIMEOUT_SECONDS`（`core/ssrf_protection.py`） | 5 秒 | DNS 查詢的逾時，等待名額的時間也算在內；逾時視為無法解析 |
| `LLM_POOL_ACQUIRE_TIMEOUT_SECONDS`（`core/llm_client.py`） | 15 秒 | 等待 LLM 連線池名額的上限，與 `LLM_TIMEOUT` 分開，池被占滿時很快失敗 |
| `LLM_KEEPALIVE_EXPIRY_SECONDS`（`core/llm_client.py`） | 2 秒 | LLM 連線池的閒置連線保留多久；要比模型伺服器的 keep-alive（vLLM 等 uvicorn 伺服器預設 5 秒）短，否則請求可能送到伺服器正在關閉的連線。非管理員的個人連線不重用連線，每次呼叫都重新建立 |
| `MAX_DISCOVERED_MODELS` | 500 | 「從 API 取得模型」回傳的模型數，依名稱排序後取前 500 個 |
| `MAX_PERSONAL_LLM_CONNECTIONS` | 20 個 | 每個帳號的個人 API 連線數，超過時新增回傳 `400` |
| `MAX_CONCURRENT_LLM_CONNECTION_CHECKS_PER_USER` | 2 個 | 每位使用者同時進行的連線測試與「從 API 取得模型」數，超過回傳 `429` |
| `VLLM_MODEL_LENGTH_CACHE_SECONDS` | 300 | vLLM 模型上下文長度的快取秒數，過期後重新讀取 `/models` |
| `MAX_REPLY_TEXT_CHARS`、`MAX_TOOL_CALLS_PER_REPLY` | 2,000,000 字元、128 個 | 模型一次回覆的文字、思考內容與工具呼叫參數合計長度，以及工具呼叫數，所有連線都適用，超過時這次呼叫失敗 |
| `MAX_REPLY_EXTRA_CHARS`、`MAX_REPLY_EXTRA_FIELDS` | 2,000,000 字元、10,000 個 | 一次回覆中上述文字以外的資料合計長度，以及 Chat Completions 格式的一筆串流資料最多能改變幾個這類欄位，所有連線都適用，超過時這次呼叫失敗 |
| `MAX_PERSONAL_LLM_RESPONSE_BYTES`、`MAX_PERSONAL_LLM_RESPONSE_SECONDS` | 32 MiB、1,800 秒 | 非管理員的個人連線一次回應的總大小與總時間。這類連線也不接受壓縮的回應 |
| `MAX_PERSONAL_LLM_RECORD_BYTES`、`MAX_PERSONAL_LLM_RECORD_ITEMS`、`MAX_PERSONAL_LLM_ERROR_BYTES` | 4 MiB、200,000 個、4 KiB | 非管理員的個人連線串流中單筆資料的大小，以及其中 `[`、`{`、`,` 的總數，模型清單的整份內容也以這兩項為限；錯誤回應只讀取前 4 KiB |

**文件解析**

管理員上傳的知識庫文件與聊天附件各用一組 `ExtractionLimits`（`ADMIN_UPLOAD_EXTRACTION_LIMITS`、`CHAT_ATTACHMENT_EXTRACTION_LIMITS`）。任何登入的使用者都能送出附件，而附件文字最後只取 `MAX_ATTACHMENT_TEXT_CHARS` 字，因此附件的預算小得多：

| 項目 | 管理員上傳 | 聊天附件 |
|---|---|---|
| 送 Vision OCR 的 PDF 頁數（`MAX_PDF_OCR_PAGES`） | 不限 | 20 頁 |
| `.docx`、`.pptx`、`.xlsx` 解壓後的總大小 | 200 MiB（`MAX_OOXML_UNCOMPRESSED_BYTES`） | 64 MiB（`MAX_ATTACHMENT_OOXML_UNCOMPRESSED_BYTES`） |
| OOXML 的成員數（`MAX_OOXML_MEMBERS`） | 10,000 | 10,000 |
| `.docx`、`.pptx` 會被建成 DOM 的 XML 總量 | 200 MiB（同解壓總大小） | 8 MiB（`MAX_ATTACHMENT_OOXML_XML_BYTES`） |
| 解析成結構化記錄的 JSON、JSONL、YAML 與 JS 宣告長度 | 不限 | 2,000,000 字元（`MAX_ATTACHMENT_STRUCTURED_PARSE_CHARS`） |
| 解析行程處理一個檔案的時間，不含等 OCR 模型回應 | 600 秒（`MAX_UPLOAD_PARSE_SECONDS`） | 60 秒（`MAX_ATTACHMENT_PARSE_SECONDS`） |
| 解析行程的記憶體 | 2 GiB（`MAX_UPLOAD_PARSE_MEMORY_BYTES`） | 1 GiB（`MAX_ATTACHMENT_PARSE_MEMORY_BYTES`） |
| 解析行程傳回的結果 | 512 MiB（`MAX_UPLOAD_PARSE_RESULT_BYTES`） | 64 MiB（`MAX_ATTACHMENT_PARSE_RESULT_BYTES`） |

| 常數 | 值 | 說明 |
|---|---|---|
| `MAX_OCR_PIXELS` | 25,000,000 像素 | OCR 時單頁點陣化的像素上限，圖片檔也一樣，超過時降低解析度。圖片在解析行程中解碼，像素太多而超過該行程的記憶體上限時，當作解析超過上限 |
| `OCR_PAGE_TIMEOUT_SECONDS` | 120 秒 | 每頁 OCR 最多等多久；超過時取消這次模型呼叫，當作辨識失敗。`LLM_TIMEOUT` 只算多久沒收到資料，模型不停輸出時不會觸發 |
| `DOCUMENT_SUMMARY_TIMEOUT_SECONDS` | 120 秒 | 文件摘要（AI 智慧大綱）的模型呼叫最多等多久，超過時取消呼叫，改用規則產生的摘要 |
| `MAX_DOCUMENT_SUMMARY_CHARS` | 600 字元 | 模型摘要的長度，超過的部分截斷；提供給模型的知識庫目錄中，每份摘要也只取前 600 字元 |
| `OCR_SPARSE_PAGE_MAX_CHARS`、`OCR_IMAGE_COVERAGE_RATIO` | 200 字元、0.5 | PDF 頁面的文字（不含空白）少於 200 字、圖片又蓋住至少一半版面時，視為蓋了文字章的掃描頁，送 OCR |
| `MAX_SECTION_PATH_CHARS` | 120 字元 | 片段章節路徑（`section`）的長度，超過時只留後段 |
| `KNOWLEDGE_SEARCH_DEFAULT_RESULTS` | 5 筆 | `search_knowledge_base` 沒指定 `top_k` 時回傳的片段數（上限是 `FINAL_K`） |
| `MAX_RECORD_LABEL_CHARS` | 80 字元 | 結構化記錄標頭中識別欄位值、群組名稱與工作表名稱各自的長度，超過時截斷並加上「…」；欄位本身的值不截斷 |
| `MAX_SUMMARY_FIELD_NAMES` | 8 個 | 結構化資料的摘要最多列出的欄位名稱數 |
| `MAX_STRUCTURED_TEXT_CHARS`、`MAX_STRUCTURED_TEXT_EXPANSION` | 20,000,000 字元、8 倍 | 結構化資料展開成記錄後的文字長度，取 20,000,000 字元與檔案大小的 8 倍中較大者，超過時改用純文字處理。XLSX 與 PPTX 擷取出的純文字也以此為限，超過時當作解析超過上限 |
| `MAX_DOCUMENT_CHUNKS` | 50,000 個 | 一份文件切成的記錄片段數，超過時改用純文字處理；問答組數或 PDF 頁數超過時不逐組、逐頁切塊，整份改依一般文字切塊 |
| `MAX_RECORD_CHUNK_LINKS`、`MAX_RECORD_CHUNK_LINK_CHARS`、`MAX_RECORD_LINK_CHARS` | 50 個、3,000 字元、60,000 字元 | 每個記錄片段附上的連結數與連結合計長度；記錄切成很多段時，每段的長度再減為 60,000 字元除以段數，最少為 `CHUNK_SIZE`。超過的連結不附上 |
| `MAX_MERGED_CELL_REPEAT_CHARS` | 1,000,000 字元 | 每份 Word 文件中，合併儲存格在各列各欄重複帶入的文字合計長度，超過後只保留第一次出現的內容 |
| `MAX_STARTUP_INDEX_ATTEMPTS` | 3 次 | 後端啟動後會在背景補建未完成的文件索引；同一份文件連續 3 次在補建途中遇到後端異常中止（例如記憶體不足而被強制結束）後不再自動重試，可以按「重建索引」再試，或刪除後重新上傳。正常停止或重新啟動不計入 |
| `MAX_OOXML_COMPRESSION_RATIO` | 100 | 解壓後超過 10 MiB（`OOXML_RATIO_CHECK_MIN_BYTES`）的單一成員或整個檔案，壓縮比不可超過此值；兩組預算相同 |
| `MAX_CONCURRENT_ATTACHMENT_EXTRACTIONS` | 2 | 整個行程同時處理的聊天附件（含圖片解碼）、對話檔案（建立、讀取、修改與預覽）與知識庫文件預覽數，每位使用者同時 1 個，不含 OCR。聊天附件、對話檔案與預覽的 PDF 頁面圖片，解析行程以 1 GiB 為限，知識庫文件的其他預覽以 2 GiB 為限 |
| `MAX_PENDING_EXTRACTIONS_PER_USER`、`EXTRACTION_SLOT_WAIT_SECONDS` | 8 個、120 秒 | 每位使用者處理中與等待中的檔案數，以及等待整個行程名額的時間（等自己前一個檔案的時間不計）。超過時預覽回傳 `429`，聊天附件改告知模型未讀取內容，檔案工具把原因回傳給模型 |
| `MAX_CONCURRENT_ATTACHMENT_OCR` | 2 | 整個行程同時進行 OCR 的聊天附件數，每位使用者同時 1 個，其餘排隊等候 |
| `MAX_PARSE_ERROR_BYTES` | 1 MiB | 解析行程的回覆在上述結果上限之外，另留給錯誤訊息與堆疊的空間；超過時當作解析超過上限 |
| `MAX_IDLE_PARSE_WORKERS`、`MAX_IDLE_PARSE_WORKER_BYTES` | 4 個、256 MiB | 解析行程做完一個檔案後會留著，只給同一位使用者的下一個檔案用，最多留 4 個，超過時結束最舊的；記憶體超過 256 MiB 的改為結束。另外在背景備好 1 個沒有處理過檔案的行程，換人時直接使用 |
| `PARSE_WATCH_INTERVAL_SECONDS` | 0.1 秒 | 每隔多久檢查一次解析行程的時間與記憶體 |

文件的解析、預覽與修改都在獨立的解析行程中進行（`app/services/parse_sandbox.py`），由後端監看，後端本身不受影響：

- **超過上限**：超過時間或記憶體上限就強制結束行程。管理員上傳的該檔案上傳失敗，聊天附件改告知模型未讀取內容，預覽顯示無法預覽的原因。
- **OpenAPI 與 Arazzo 規格**：匯入時也在這種行程中解析，上限是 `OPENAPI_PARSE_LIMITS`。
- **權限**：解析行程只拿到系統與 AskMiao 設定用的環境變數，其中 `DATABASE_URL` 與 `TOOL_SECRETS_KEY` 換成無效的值；在支援 Landlock 的 Linux 核心上，它也只讀得到程式與交給它的檔案（見 [安全設計：其他防護](security-design.md#其他防護)）。
- **仍在後端進行**：OCR 的模型呼叫、`read_conversation_file` 讀取純文字檔時的解碼，以及網頁檔以 iframe 開啟時的處理。

OOXML 在解析前檢查，依 ZIP 成員宣告的大小計算：

- **XML 總量**：python-docx 與 python-pptx 把 XML 部件整份建成 DOM，記憶體約為 XML 大小的 15 至 30 倍。哪些成員算進總量依 `[Content_Types].xml` 判定（另含 `.rels` 與該檔本身），改副檔名無法繞過。`.xlsx` 以串流讀取，不套用此項。
- **超過任一項 OOXML 預算**：管理員上傳的該檔案上傳失敗；聊天附件則不解析，改告知模型附件超過解析上限、未讀取內容。

結構化資料：

- **超過長度**：JSON、JSONL、YAML 與 JS 宣告附件不解析成結構化記錄，只做線性的雜訊清除。CSV 與 XLSX 不套用這個長度上限。
- **YAML**：含有別名（`*名稱`）、`%TAG` 宣告，或以 `!!int`、`!!float` 標記 60 進位數字時，一律不解析成記錄，改以純文字處理。沒有加引號的 `12:30` 這類值保留為文字，不影響解析。

**Agent Skills**

| 常數 | 值 | 說明 |
|---|---|---|
| `MAX_SKILL_ARCHIVE_BYTES` | 10 MiB | 上傳的技能檔（`.zip` 或 `SKILL.md`）大小；`POST /api/skills/upload` 的本文上限為此值加 1 MiB，與文件上傳相同只接受管理員 |
| `MAX_SKILL_UNCOMPRESSED_BYTES` | 50 MiB | 技能 zip 解壓後的總大小，以實際解壓的位元組數計算；也是上傳資料夾（`POST /api/skills/upload-folder`）的總大小，該端點的本文上限為此值加 1 MiB，同樣只接受管理員 |
| `MAX_SKILL_FILES` | 500 | 單一技能的檔案數；上傳資料夾時逐一套用在每個技能 |
| `MAX_SKILL_FOLDER_FILES` | 1000 | 一次上傳資料夾（`POST /api/skills/upload-folder`）的檔案數，含會被略過的 `.git` 等檔案 |
| `MAX_SKILL_MD_BYTES`、`MAX_SKILL_FRONTMATTER_CHARS` | 256 KiB、16,384 字元 | `SKILL.md` 的大小，以及其中 YAML frontmatter 的長度，超過時無法安裝；frontmatter 使用 YAML 別名（`*名稱`）時也無法安裝 |
| `MAX_SKILL_NAME_CHARS`、`MAX_SKILL_DESCRIPTION_CHARS`、`MAX_SKILL_COMPATIBILITY_CHARS`（`services/agent_skills.py`） | 64、1,024、500 字元 | `SKILL.md` 的 `name`、`description`、`compatibility` 長度；`name` 超過時拒絕安裝，其他兩項超過時只加上警告 |
| `MAX_SKILL_RESOURCE_LISTING` | 100 | 啟用技能時列給模型的檔案數 |
| `MAX_SKILL_RESOURCE_CHARS` | 20,000 字元 | 啟用技能時回傳的 `SKILL.md` 內文與每次 `read_skill_resource` 的結果，超過的部分截斷 |
| `MAX_SKILL_CATALOG_CHARS` | 8,000 字元 | `activate_skill` 工具說明中技能目錄（名稱與描述）的長度；放不下的技能不列出並寫入警告日誌；訊息以 `/技能名稱` 指定的技能排在第一個，一定列入 |
| `MAX_SKILL_SCRIPT_SECONDS` | 60 秒 | `run_skill_script` 每次執行的時限，逾時終止整個行程群組，結果的 `timed_out` 為 `true` |
| `MAX_SKILL_SCRIPT_OUTPUT_CHARS` | 20,000 字元 | 腳本的 `stdout` 與 `stderr` 各自保留的長度，超過時截斷並設 `output_truncated` |
| `MAX_SKILL_SCRIPT_ARGS`、`MAX_SKILL_SCRIPT_ARG_CHARS` | 20 個、1,000 字元 | 腳本命令列參數的個數與每個參數的長度，超過時不執行 |
| `MAX_SKILL_SCRIPT_STDIN_CHARS` | 100,000 字元 | 傳給腳本標準輸入的長度，超過的部分截斷 |
| `MAX_CONCURRENT_SKILL_SCRIPTS` | 2 | 整個行程同時執行的技能腳本數，其餘排隊等候 |

**帳號、日誌與速率限制**

| 常數 | 值 | 說明 |
|---|---|---|
| `MIN_PASSWORD_CHARS` | 8 字元 | 註冊、修改密碼與管理員重設密碼時的密碼長度下限 |
| `MAX_PASSWORD_CHARS` | 256 字元 | 註冊、登入與修改密碼時的密碼長度上限（Argon2 成本隨長度成長） |
| `MAX_LOGIN_IDENTIFIER_CHARS` | 254 字元 | 登入時使用者名稱或電子郵件的長度上限 |
| `MAX_CONCURRENT_PASSWORD_HASHES` | 4 | 同時進行的 Argon2 雜湊與驗證數，在執行緒中執行 |
| `LOGIN_ACCOUNT_TOTAL_MULTIPLIER` | 5 倍 | [登入失敗節流](#登入失敗節流) 中，同一帳號在所有來源位址的合計門檻是 `LOGIN_MAX_FAILURES_PER_ACCOUNT` 的幾倍（範本值為 25 次） |
| `MAX_TRACKED_LOGIN_ACCOUNTS` | 10,000 | 登入失敗節流同時追蹤的「同一來源位址對同一帳號」計數筆數，存在與不存在的帳號各有 10,000 筆；不存在的帳號的合計計數也以 10,000 筆為限。達到上限時只清除已過期的紀錄 |
| `MAX_REGISTRATIONS_PER_ADDRESS`、`MAX_EMAIL_CHANGES_PER_USER`、`IDENTITY_CLAIM_WINDOW_SECONDS` | 100 次、20 次、3,600 秒 | 每個來源位址的註冊次數與每個帳號修改電子郵件的次數，在這段時間內達到上限後暫停同樣長的時間，回傳 `429`；失敗的嘗試也計入，密碼不符合規則的註冊不計入。[啟用寄信](#寄信) 時，每個來源位址申請驗證信的次數另外計算，上限相同 |
| `MAX_REGISTRATION_ATTEMPTS_PER_EMAIL` | 20 次 | 啟用寄信時，同一個電子郵件每小時嘗試完成註冊的次數，超過回傳 `429` |
| `MAX_EMAILS_PER_RECIPIENT` | 5 封 | 同一個電子郵件每小時收到的信，註冊、驗證目前的電子郵件與改用新的電子郵件三種各自計算。超過時不寄出，請求的回應不變，日誌記一行。變更後寄給原本信箱的通知不受限制 |
| `MAX_CONCURRENT_EMAILS`、`MAX_WAITING_EMAILS`、`SMTP_TIMEOUT_SECONDS` | 2 封、100 封、15 秒 | 同時寄出的信與等待寄出的信，以及等待郵件伺服器回應的時間。等待的信達到上限時，新的信會捨棄並寫入警告；變更後寄給原本信箱的通知仍會排入 |
| `EMAIL_LINK_VALID_MINUTES`、`MAX_EMAIL_LINK_TOKEN_CHARS` | 60 分鐘、4,096 字元 | 信中連結的有效時間，以及連結中權杖的長度上限 |
| `MAX_USERNAME_CHARS_IN_LETTERS` | 20 字元 | 申請使用某個電子郵件時，寄到該信箱的信中使用者名稱最多顯示的長度，超過的部分以 `…` 表示 |
| `REFRESH_REUSE_GRACE_SECONDS` | 30 秒 | 重新整理權杖換發後，在這段時間內再次使用只回傳 `401`；超過後再次使用時，整個工作階段結束 |
| `MAX_LOG_FIELD_CHARS` | 200 字元 | 安全日誌中單一字串欄位（例如帳號名稱、User-Agent），以及存取、模型、工具與速率限制日誌中單一欄位（例如路徑、錯誤訊息）的長度上限 |
| `MAX_LOGGED_MESSAGE_CHARS` | 20,000 字元 | 一筆日誌的長度上限（含時間與模組名稱，不含例外堆疊）。這一項與下面三項省略的字數以 `…(+N)`、行數以 `…(+N 行)` 註明 |
| `MAX_LOGGED_SECURITY_EVENT_CHARS` | 1,000,000 字元 | 一筆安全日誌的長度上限 |
| `MAX_LOGGED_TRACEBACK_LINES` | 200 行 | 例外堆疊的行數上限，超過時只留開頭與結尾各 100 行 |
| `MAX_LOGGED_TRACEBACK_LINE_CHARS` | 2,000 字元 | 例外堆疊每一行的長度上限 |
| `LOG_FILE_MAX_BYTES`、`LOG_FILE_BACKUP_COUNT` | 10 MiB、5 份 | `app.log`、`security.log` 與 `security-admin.log` 各自的輪替大小與保留份數 |
| `REPEATED_EVENT_WINDOW_SECONDS`、`MAX_REPEATED_EVENT_TARGETS`、`REPEATED_EVENT_PROGRESS_COUNTS` | 60 秒、10 筆、10／100／1,000／10,000 次 | 可以反覆觸發的安全事件在這段時間內，每個帳號或來源位址的同一種事件最多逐筆寫入幾筆不同的內容；內容相同的與其餘的只計入彙總，時間到時寫出一筆，次數到達 10、100、1,000、10,000 時另寫一筆進度（見 [安全設計：日誌雙層遮蔽](security-design.md#日誌雙層遮蔽)） |
| `MAX_TRACKED_ADDRESSES` | 10,000 | 速率限制、登入失敗節流與註冊次數各自同時追蹤的位址數、修改電子郵件次數同時追蹤的帳號數，以及完成註冊與寄信次數各自同時追蹤的電子郵件數。速率限制超過時最久未活動的先淘汰，其他各項達到上限時只清除已過期的紀錄；寄信次數沒有空位時，不寄信給新的收件人 |
| `MAX_RATE_LIMIT_LOGGED_PATHS` | 10 | 速率限制視窗結束的警告中，每個來源 IP 分別計數的路徑數；其餘路徑只計入總次數 |
| `MALFORMED_REQUEST_LOG_INTERVAL_SECONDS` | 60 秒 | 無法解析的 HTTP 請求（例如標頭過大）每隔多久最多寫一行日誌，不附例外堆疊 |

## 已移除的設定

留在 `.env` 中會忽略，可以直接刪除：

| 變數 | 移除版本 | 替代方式 |
|---|---|---|
| `SIMILARITY_THRESHOLD` | 9.1.0 | 只用於已刪除的單獨向量搜尋，正式的混合檢索從未套用；相關性一律看 `RERANK_RELEVANCE_THRESHOLD` |
| `LLM_API_BASE`、`MODEL_NAME`、`AVAILABLE_MODELS`、`FOUNDRY_API_KEY`、`FOUNDRY_ENDPOINT`、`FOUNDRY_DEPLOYMENT`（含舊名稱 `AZURE_OPENAI_*`）、`OPENAI_API_KEY`、`OPENAI_API_BASE`、`OPENAI_VISION_MODEL`、`ANTHROPIC_API_KEY`、`ANTHROPIC_API_BASE`、`ANTHROPIC_MAX_TOKENS`、`GEMINI_API_KEY`、`GEMINI_API_BASE`、`GEMINI_VISION_MODEL`、`EXTERNAL_TAGS_URL`、`ADD_NGROK_HEADER` | 8.0.0 | 文件摘要與掃描 PDF 的 OCR 改用管理員在「管理後台 → 系統模型」指定的共用連線，見 [系統模型](#系統模型)；`GET /api/tags` 一併移除 |
| `ADMIN_API_KEY` | 6.0.0 | 沒有任何路由使用；管理端點一律依資料庫中該帳號的 `is_admin` 判斷 |
| `ENABLE_BATCH_ACCUMULATION`、`BATCH_ACCUMULATOR_SIZE` | 6.0.0 | 嵌入批次累積器從未接上上傳流程，已刪除 |
| `BASE_URL` | 6.0.0 | 只有已刪除的 `healthcheck.py` 使用；健康檢查請直接請求 `GET /health` |
| `JWT_SECRET_KEY`、`JWT_ALGORITHM` | 4.0.0 | 權杖一律以 `backend/keys/` 的 RSA 金鑰簽署 RS256，不再有 HS256 退路 |
| `HYBRID_ALPHA`、`NORMALIZATION` | 3.0.0 | 改用 `RRF_K` 的標準 RRF 融合 |
| `FINAL_THRESHOLD` | 3.0.0 | 改用 `RERANK_RELEVANCE_THRESHOLD` |
| `DOCUMENTS_PATH` | 3.0.0 | 片段改存資料庫 `rag_chunks` 表 |
| `ENABLE_AUTO_REINDEX`、`ENABLE_AUTO_REINDEX_TASK`、`REINDEX_HOURS` | 3.0.0 | 啟動時自動依資料庫校正索引，不再需要定時重建 |
| `TRANSFORMERS_CACHE`、`HUGGINGFACE_HUB_CACHE` | 3.0.0 | 改用 `HF_HOME` 或 `HF_HUB_CACHE` |
| `AZURE_OPENAI_API_VERSION` | 2.0.0 | 改用 Azure OpenAI v1 端點 |

## 領域設定檔

`DOMAIN_PROFILE_PATH` 指向的 JSON 檔（範本值即 `backend/config/domain_profile.json`）收納部署領域專屬的資料，啟動時以嚴格格式驗證：缺少欄位、多出未知欄位或出現空字串都會讓後端無法啟動。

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

| 欄位 | 用途 |
|---|---|
| `domain_words` | 加入 jieba 詞典的領域詞，讓 BM25 不會把專有名詞切碎；變更後 BM25 索引自動重建 |
| `record_date_fields` | 結構化記錄中代表發布日期的欄位名稱（內容格式為「欄位: 日期」）；`filter_and_count_records` 依日期篩選時只比對這些欄位，記錄沒有這些欄位時才比對全文 |
| `record_label_fields` | 結構化記錄的識別欄位，依序取第一個有值的頂層欄位接在記錄標頭後，並寫入片段 metadata 的 `label`；可以是空陣列，此時標頭不帶識別值 |
| `record_ignore_fields` | 解析結構化記錄時整個略過的欄位名稱（不分大小寫），例如內嵌 HTML、圖示或樣式；值中的 Base64 圖片與 SVG 不必列在這裡，一律換成佔位字 |
| `summary_fallback.chat_member_noise_words` | LLM 摘要失敗、改用規則摘要時，通訊紀錄中不應當成成員名稱的雜訊詞 |
| `summary_fallback.chat_topic_keywords` | 規則摘要偵測通訊紀錄主題時使用的關鍵字 |
| `summary_fallback.boilerplate_line_prefixes` | 以這些字首開頭（不分大小寫）的行視為頁尾、版權等雜訊 |

## 校準相關性門檻

範本的 `RERANK_RELEVANCE_THRESHOLD=0.02` 是依短貼文資料校準的值，不同資料的最佳門檻差距很大：內建企業文件基準的正例最高重排機率中位數約 0.87，但領域相近的反例也有一半高於 0.12、最高到 0.74；社群短貼文的正例中位數只有 0.37，十分之一低於 0.12（詳見 [ADR-0007](adr/0007-han-ngram-bm25-and-passage-level-evaluation.md)）。上傳實際文件後，請用自己的問答集校準：

1. **準備問答集**：JSONL 格式，每行一題，`relevant_sources` 填應該命中的文件檔名；知識庫本來就沒有答案的題目填空陣列當作反例。格式見 [`backend/eval/retrieval_golden.example.jsonl`](../backend/eval/retrieval_golden.example.jsonl)。

   ```json
   {"query": "特休假的天數如何依年資計算？", "relevant_sources": ["員工手冊.pdf"]}
   {"query": "公司附近有推薦的午餐餐廳嗎？", "relevant_sources": []}
   ```

   想看片段層級的排序品質時，再加上選填的 `relevant_passages`，列出能代表正解的短原文片段（取一句中有辨識度的 10 到 25 字，不要跨行），內容包含任一片段的知識庫片段即視為相關：

   ```json
   {"query": "年資兩年半可以休幾天特休？", "relevant_sources": ["員工手冊.pdf"], "relevant_passages": ["滿 2 年未滿 3 年：10 日"]}
   ```

   **自動出題**：`scripts/generate_questions.py` 從知識庫的每份文件輪流抽片段，請你指定的模型各寫一題並標出原文，再檢查：原文必須逐字在文件中、沒看過文件也看得懂問題、原文真的回答了問題，不合格的捨棄。模型也會把檔名的年份或版本寫進問題，分得出新舊版。

   ```bash
   python scripts/generate_questions.py --output data/generated.jsonl --count 50 \
     --provider vllm --api-base http://<vLLM 主機>:8000/v1 --model <模型名稱> \
     --reasoning-effort low --concurrency 6 --seed 1
   ```

   - **資料會送出**：抽到的片段會送到 `--api-base` 的服務，內部文件請用自己架設的模型。產生的檔案含有文件原文，不要放進公開的 repo（`data/` 已經排除）。
   - **分數怎麼看**：以內建文件實測，自動出的 60 題 hit@1 是 0.95 到 0.98，119 題人工題目是 0.94，差距不大；但每一題都能在前 5 名找到，人工題目則有 4% 找不到。簡稱、英文縮寫與很口語的問法仍要自己加，反例也是。
   - **沒排在第一名的題目先看一遍**：同樣的答案也寫在別份文件時，找到那一份會算成錯，實測 9 題中有 6 題是這樣。評估時加上 `--output`，在 `per_query` 找出 `first_hit_rank` 不是 1 的題目，把確實有答案的文件補進 `relevant_sources`。

2. **比較多個門檻**：在 `backend/` 執行下列指令。評估在索引副本上唯讀執行，可以與後端同時運作；索引與資料庫不一致或斷詞簽章不符時會拒絕執行，請先啟動一次後端完成校正。

   ```bash
   python scripts/evaluate_retrieval.py --golden eval/retrieval_golden.jsonl --k 1 3 5 --relevance-thresholds 0.1 0.2 0.3 0.4
   ```

3. **判讀結果**：報表列出目前門檻的 MRR、hit@k、recall@k 與反例拒絕率，並以同一次重排結果比較每個候選門檻；有標註原文片段時另列片段層級的 precision@k、nDCG@k、recall@k、MRR 與候選召回。門檻越高，反例拒絕率越高，但正例命中率可能下降；選擇在兩者間取得平衡的值。候選召回低代表正解沒有進入重排（檢查 BM25 斷詞或調高 `TOP_K`），候選召回高但排名差則是重排模型的判斷問題。
4. **套用**：把選定的值寫進 `.env` 的 `RERANK_RELEVANCE_THRESHOLD`，重新啟動後端。
5. **查無下限**：`RERANK_BEST_RELEVANCE_THRESHOLD` 只在一次檢索的最高分也很低時才作用，所以正例受到的影響比調高門檻小。要比較不同的下限，在命令前以環境變數覆寫（行程環境變數優先於 `.env`），例如 `RERANK_BEST_RELEVANCE_THRESHOLD=0.1 python scripts/evaluate_retrieval.py --golden eval/retrieval_golden.jsonl --k 1 3 5`，比較反例拒絕率與 hit@k；報表開頭會列出這次用的下限。

其他選項：`--min-mrr 0.6` 或 `--min-passage-ndcg 0.8` 在指標未達標時以結束碼 1 結束，適合放進 CI；`--output report.json` 輸出完整結果。

**比較檢索設定或模型**：`--corpus` 以指定目錄的文件、依上傳時相同的流程在暫存 SQLite 與暫存索引上建立知識庫，不連線正式資料庫，結束後刪除；檢索參數與模型沿用 `.env`，可在命令前以環境變數覆寫來比較。內建基準有 15 份虛構企業文件（含一份 PDF、一份 DOCX）與《大眾捷運法》，共 119 個正例、54 個反例：

```bash
python scripts/evaluate_retrieval.py --corpus eval/corpus --golden eval/corpus_golden.jsonl --k 1 3 5
```

**評估最後的回答**：`scripts/evaluate_answers.py` 同樣以 `--corpus` 在暫存環境建立知識庫，再用你指定的模型跑完整的研究迴圈，依答案事實、引用、有沒有查知識庫與評分模型判分，判分方式見 [文件處理與檢索：答案評估](retrieval.md#混合檢索與重排)。

- **模型連線**：由參數指定，不讀資料庫中的 API 連線；需要金鑰時，把金鑰放在環境變數，再以 `--api-key-env` 傳入變數名稱。
- **必須明確指定**：每題重跑幾次、同時問幾題、評分用哪個模型、可不可以上網（`--allow-web`）與讀過內部資料後是否停用聯網（`--block-web-after-kb`），都不沿用 `.env`。

```bash
python scripts/evaluate_answers.py --corpus eval/corpus --golden eval/answer_golden.jsonl \
  --provider vllm --api-base http://<vLLM 主機>:8000/v1 --model <模型名稱> \
  --mode research --reasoning-effort medium --runs 3 --concurrency 6 \
  --allow-web false --block-web-after-kb true \
  --judge-model <模型名稱> --judge-reasoning-effort low --output answers.json
```

評估上網的行為時，`.env` 或環境變數要有 `WEB_SEARCH_ENDPOINT`（SearXNG 的 `/search` 網址），改用網路題組 `eval/answer_web_golden.jsonl` 並設 `--allow-web true`；要讓模型查過知識庫後仍能上網，`--block-web-after-kb` 設為 `false`。網路題的結果會隨搜尋引擎變動，請在同一次執行中比較改動前後。

`--only` 只跑問題含有指定文字的題目，適合修改後先驗證少數題目；`--min-pass-rate 0.95` 在整體通過率未達標時以結束碼 1 結束。

報表另外列出耗時與輪數的最大值、第一個字出現的時間、網路搜尋與重複搜尋的次數、知識庫題也上網的比例，以及回答中有數字不在引用原文的比例。最後一項也列出句子，用到計算的句子同樣會列出，請人工判斷。「時過時不過」代表同一題重跑結果不一致，數字、期限這類硬事實建議跑 10 次以上再下結論。

**評估代理模式**：`scripts/evaluate_agent.py` 用同樣的方式建立知識庫，跑 `eval/agent_golden.jsonl` 的代理題組。題型有：
- 需要計畫與建檔的多步任務、適合交給子代理的比較、資訊不足要追問的請求；
- 應該直接回答的問題與閒聊、知識庫沒有的任務；
- 多輪對話（第二問接著第一問），以及搭配組織或個人指示的題目。

每題在暫存資料庫建立一個對話，所以能測對話檔案工具。模型呼叫 `ask_user` 時，依題目的 `answers` 依序回答，沒有寫就回答「沒有其他補充，請依你的判斷繼續。」；需要核准的工具一律核准。

一題要通過，必須：
- 題目 `expect` 列出的檢查都符合：答案或檔案中的事實、檔案格式、不該用工具、不該建檔、指示有沒有照做、有沒有引用；
- 評分模型依 `rubric` 判定完成任務（知識庫沒有的任務要判定為查不到）。評分模型也看得到助理引用的原文，評分重點以外的細節能在其中找到就不扣分。

報表另外列出：
- 計畫與提問是否符合預期、委派題有沒有委派；
- 交給子代理的任務說明是否自足，由評分模型逐一判斷；
- 多輪第二問有沒有查知識庫與引用、回答結尾自列參考來源的比例；
- 輪數、工具呼叫與重複的知識庫查詢。

參數與 `evaluate_answers.py` 相同，`--mode` 通常用 `agent`，`--only` 比對題目的名稱：

```bash
python scripts/evaluate_agent.py --corpus eval/corpus --golden eval/agent_golden.jsonl \
  --provider vllm --api-base http://<vLLM 主機>:8000/v1 --model <模型名稱> \
  --mode agent --reasoning-effort medium --runs 3 --concurrency 2 \
  --allow-web true --block-web-after-kb false \
  --judge-model <模型名稱> --judge-reasoning-effort low --output agent.json
```

## 前端環境變數

前端不建立 `.env` 也能運作：API 位址預設為相對路徑 `/api`，由 Vite 開發伺服器（埠號 3000）代理到 `http://127.0.0.1:8001`，瀏覽器不會跨來源，後端也不必設定 CORS。

| 變數 | 未設定時 | 說明 |
|---|---|---|
| `VITE_API_BASE` | `/api` | API 位址，路徑結尾自動補上 `/api`。設為絕對網址（例如 `http://localhost:8001`）時，瀏覽器直接呼叫後端，後端的 `ALLOWED_ORIGINS` 必須包含前端來源；此值同時是 Vite `/api` 代理的目標。它的來源在建置時寫入 [CSP](#建置時的-csp)，變更後需要重新建置。主機名稱含 `devtunnels.ms` 時，請求網址去掉連接埠（`frontend/src/services/api.ts`） |
| `VITE_API_URL` | — | `VITE_API_BASE` 未設定時才使用，格式相同；為絕對網址時，它的來源同樣在建置時寫入 CSP |
| `PORT` | `3000` | Vite 開發伺服器埠號（`bun run preview` 固定為 3000） |
| `GENERATE_SOURCEMAP` | 輸出 | 建置時是否輸出 source map，設為 `false` 才關閉 |

`frontend/.env.example` 採用「直接呼叫」模式：`VITE_API_BASE=http://localhost:8001` 搭配 `PORT=3001`，這個來源正好在後端 `ALLOWED_ORIGINS` 的預設清單中。

Vite 開發與預覽伺服器固定只監聽 `localhost`（`frontend/vite.config.js`，不是環境變數），並送出 `X-Frame-Options: DENY` 與 `Content-Security-Policy: frame-ancestors 'none'; img-src 'self' data: blob:`；`/__open-in-editor` 只回應本機回送位址。區網裝置需要使用時，請以 `bun run build` 建置後由正式的網頁伺服器提供，並在該伺服器送出相同的反框架標頭。

### 建置時的 CSP

`bun run build` 把 CSP 以 `<meta http-equiv="Content-Security-Policy">` 寫入 `index.html`（`frontend/vite.config.js`），網頁伺服器沒有設定 CSP 時，被注入的 HTML 也無法執行腳本。開發伺服器需要內嵌的 HMR 腳本，因此只在建置時套用。內容：

- **預設**：`default-src 'self'`、`object-src 'none'`、`base-uri 'none'` 與 `form-action 'self'`。
- **腳本與樣式**：只允許同源檔案，以及 `index.html` 內嵌腳本與樣式（反框架守衛、主題初始化）的 SHA-256 雜湊。
- **圖片**：只允許 `'self'`、`data:` 與 `blob:`。
- **`connect-src` 與 `frame-src`（網頁檔預覽的 iframe）**：`'self'` 加上 `VITE_API_BASE`、`VITE_API_URL` 中絕對網址的來源，主機名稱含 `devtunnels.ms` 時去掉連接埠。

`<meta>` 無法設定 `frame-ancestors`，因此提供建置產物的網頁伺服器仍要送出反框架標頭（`X-Frame-Options: DENY` 或 `Content-Security-Policy: frame-ancestors 'none'`）。