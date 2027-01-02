# 升級指南

[繁體中文](upgrading.md) | [English](upgrading_en.md)

> 既有部署的升級步驟、回退步驟與常見問題。每個版本的完整變更見 [CHANGELOG](../CHANGELOG.md)；更早的升級步驟（2.x 到 7.0.0）見 [舊版升級指南](upgrading-legacy.md)。

**沒有列在這裡的版本，照常更新就好**：以 `deploy/` 部署時重新建置映像，不用 Docker 時重新安裝前後端套件，前端與後端一起換成新版。要回退時，把兩者一起換回舊版。

## 從 2026.12.3 升級到 2027.1.0

2027-01-03 發行，完整變更見 [CHANGELOG](../CHANGELOG.md#202710---2027-01-03)。研究助理依問題選擇查知識庫或上網，技能腳本改在隔離環境執行。

- **要做什麼**：前端與後端一起更新，以 `deploy/` 部署時照常重新建置映像。升級後請使用者重新整理已經開啟的頁面。資料庫與必填設定沒有變更。
- **開啟了技能腳本時**：在 Linux 上，腳本不能再使用網路，也只能寫入自己的暫存目錄。升級前逐一確認，需要連線或讀寫主機檔案的功能改用自訂 API 工具或 MCP。腳本能使用的範圍見 [安全設計](security-design.md#工具輸出信任邊界與聯網限制)。
- **查過知識庫後要不要能上網**：既有的 `BLOCK_WEB_TOOLS_AFTER_KB=true` 照舊有效。要和新版範本一樣，查過知識庫仍能上網時，升級前在 `.env` 改成 `false`（以 `deploy/` 部署時是 `deploy/.env`）。知識庫有不能外流的資料時請保留 `true`。
- **製作網頁的技能**：要使用時，由管理員在「AI 工具」上傳 `examples/skills/web-page` 資料夾。
- **回退到 2026.12.3**：換回舊版程式。技能腳本會恢復能使用網路與讀取檔案。

## 從 2026.12.2 升級到 2026.12.3

2026-12-27 發行，完整變更見 [CHANGELOG](../CHANGELOG.md#2026123---2026-12-27)。API 連線新增四家供應商，相容 API 連線新增「不送推理程度」。

- **要做什麼**：前端與後端一起更新，以 `deploy/` 部署時照常重新建置映像。升級後請使用者重新整理已經開啟的頁面。
- **不用處理**：`.env` 與 `deploy/.env` 沒有變更。後端啟動時會在 `llm_connections` 資料表加上 `omit_reasoning_effort` 欄位，既有連線的行為不變。
- **自行呼叫 API 的程式**：API 連線與聊天模型的回應多了 `omit_reasoning_effort`，供應商清單多了 `can_omit_reasoning_effort`，不需要時可以忽略。
- **回退到 2026.12.2**：先刪除 `cloudflare`、`openrouter`、`perplexity`、`groq` 連線，再換回舊版程式。新增的欄位可以留著；勾選「不送推理程度」的連線會恢復送出推理程度。

## 從 2026.12.1 升級到 2026.12.2

2026-12-25 發行，完整變更見 [CHANGELOG](../CHANGELOG.md#2026122---2026-12-25)。改善研究助理製作的網頁檔與網頁預覽。

- **要做什麼**：前端與後端一起更新，以 `deploy/` 部署時照常重新建置映像。升級後請使用者重新整理已經開啟的頁面。
- **不用處理**：`.env`、`deploy/.env` 與資料庫都沒有變更。
- **升級前做好的網頁檔**：內容不變，預覽上方會列出沒有載入的網站。要在預覽中正常顯示，請研究助理重新製作或修改。
- **自行呼叫檔案預覽端點的程式**：網頁檔的 JSON 多了 `outside_hosts`，不需要時可以忽略。
- **模型由 vLLM 提供時**：很長的網頁可能受模型伺服器的輸出上限限制，要在模型伺服器調高 `max_new_tokens`，見 [連接 vLLM](configuration.md#連接-vllm)。
- **回退到 2026.12.1**：換回舊版程式。

## 從 2026.12.0 升級到 2026.12.1

2026-12-25 發行，完整變更見 [CHANGELOG](../CHANGELOG.md#2026121---2026-12-25)。

- **所有環境**：`.env` 要加上 `EMAIL_ENABLED`。
- **以 `deploy/` 部署**：`deploy/.env` 還要加上 `FRONT_PROXY_IP`。
- **前端與後端**：要一起更新，升級後請使用者重新整理已經開啟的頁面。
- **資料庫**：由後端啟動時自動更新。

### 新增的必填變數（所有環境）

`EMAIL_ENABLED` 決定是否寄信驗證使用者的電子郵件。直接執行後端時加在 `backend/.env`，以 `deploy/` 部署時加在 `deploy/.env`；缺少時後端無法啟動，錯誤訊息為 `Field required`。

1. 不需要寄信時，在 `.env` 所在的目錄執行下列指令，註冊方式和以前相同：

   ```bash
   printf '\nEMAIL_ENABLED=false\n' >> .env
   ```

2. 需要寄信時改填 `EMAIL_ENABLED=true` 與下列變數，見 [設定參考：寄信](configuration.md#寄信)。也可以先填 `false`，之後再啟用。
   - `PUBLIC_URL`：使用者開啟網站的網址，以 `deploy/` 部署時和 `PUBLIC_ORIGIN` 相同。
   - `SMTP_HOST`、`SMTP_PORT`、`SMTP_SECURITY`、`EMAIL_FROM`。
   - `SMTP_USERNAME` 與 `SMTP_PASSWORD`：郵件伺服器需要登入時才加。

   升級完成後，以 `scripts/send_test_email.py` 寄一封測試信確認。

### 新增的必填變數（`deploy/`）

缺少 `FRONT_PROXY_IP` 這一行時，`docker compose` 會拒絕啟動。

1. 前方沒有反向代理時，在 `deploy/` 目錄加上空值：

   ```bash
   printf '\nFRONT_PROXY_IP=\n' >> .env
   ```

2. 前方有反向代理時（例如以 HTTPS 對外提供），改填代理連到 `web` 容器時使用的來源位址。代理在同一台主機與另一台主機的填法不同，見 [部署指南：以 HTTPS 對外提供](deployment.md#以-https-對外提供)。代理在同一台主機上時，`WEB_PORT` 也要改成只讓主機本身連線的寫法，例如 `127.0.0.1:8080`。
3. 依同一節檢查反向代理的設定：
   - 自己填入 `X-Forwarded-For` 與 `X-Forwarded-Proto`。
   - 只在四個上傳路徑允許 120 MiB 的請求本文，並關閉請求緩衝。

前方有反向代理卻留空時仍可使用，但速率限制、依位址的登入節流與註冊次數由所有使用者共用；以 HTTPS 對外提供時，MCP 的 OAuth 授權也無法完成。

### 升級前的檢查

1. 依 [部署指南：資料保存與備份](deployment.md#資料保存與備份) 備份資料庫與檔案。
2. 查看還沒有完成索引的文件數：

   ```bash
   docker compose exec postgres psql -U postgres chatbot -c "SELECT count(*) FROM documents WHERE is_processed IS NOT TRUE"
   ```

   結果不是 0 時，這些文件的片段會在第一次啟動時刪除，再於背景重新建立，完成前搜尋不到。數量多時請在離峰時間升級，或先刪除不需要的文件。

   升級後再查一次，應該會降到 0；一直沒有減少時見 [疑難排解](troubleshooting.md#後端啟動)。
3. 要保留目前的容器日誌時，先以 `docker compose logs > 檔名` 匯出：四個容器都會重新建立，舊容器的日誌會一起清掉。

### 部署主機

- **記憶體上限**：照原本方式估算 `BACKEND_MEMORY_LIMIT` 的環境，建議在執行下面的指令之前，先把 `deploy/.env` 的這個值提高 1 GiB。文件解析會留著最多 4 個閒置行程與 1 個備用行程，後端平時多用約 0.7 GiB，估算改為升級前的平時用量加上 5 GiB（原本 4 GiB）。其他要再往上加的情況見 [部署指南](deployment.md#2-產生-deployenv)。
- **更新容器**：在沒有回答正在產生時，更新程式並照常執行 `docker compose up -d --build`；停止後端時還沒完成的回答不會儲存。日誌設定改變，四個容器都會重新建立，包括 `postgres`；資料存放在 volume，不受影響。
- **容器日誌**：每個容器只保留最近 5 個 10 MB 的檔案。`deploy/docker-compose.yml` 指定了 `json-file` 日誌驅動程式，主機 `daemon.json` 設定的驅動程式對這四個容器不再生效；要集中收集日誌時，請修改 `x-logging`。
- **安全紀錄**：管理操作改寫到 `security-admin.log`，不再寫入 `security.log`。讀取這些檔案的程式要跟著調整。
- **健康檢查**：`GET /health` 多了 `security_log` 欄位，值是 `ok` 或 `failing`；狀態碼與 `status` 不變。

### 資料庫

後端啟動時自動處理下列變更，不需要手動執行遷移：

- **新增的欄位**：`revoked_tokens.revoked_at`、`documents.index_attempts` 與 `users.email_verified_at`。現有帳號的 `email_verified_at` 是空值，代表電子郵件未驗證，照常可以登入與使用。
- **不分大小寫的唯一索引**：建立在使用者名稱與電子郵件上。既有帳號只差大小寫時會略過該索引，並在日誌列出欄位與帳號編號。到「管理後台」把日誌列出的那一項（使用者名稱或電子郵件）改成不同的值後重新啟動，就會建立。
- **工具的核准設定**：`requires_approval` 沒有值的工具補上預設值。方法是 `GET`、`HEAD`、`OPTIONS` 的自訂 API 工具不需要核准；其他方法的 API 工具與 MCP 伺服器需要核准，升級後會開始詢問使用者。已經有值的工具與伺服器不變。
- **個人 API 連線**：刪除擁有者帳號已經不存在的連線，並在日誌記下筆數。只有舊的 SQLite 資料庫可能有這種資料。

### 升級後需要處理的設定

1. **MCP 的 OAuth**：管理員自行填入 client_id 的伺服器，要編輯伺服器，在「授權伺服器（發行者）」填入核發這組 client_id 的授權伺服器，再重新授權。儲存發行者會清除目前的授權，請安排在可以立刻重新授權的時候處理；在這之前，已核發的權杖照常使用與更新。自動取得 client 的伺服器不受影響。
2. **Arazzo 工作流程**：全部重新匯入。
   - 沒有重新匯入時，即使設定為不需要核准，執行前也會詢問；憑證只會送到第一個步驟所在的主機，需要驗證的步驟在其他主機時會失敗。
   - 重新匯入後，憑證改為送到第一個需要驗證的步驟所在的主機；可能走到寫入方法的工作流程預設需要核准。
3. **匯入的 API 工具**：原本的工具不必重新匯入就能執行，遇到下列情況才要處理。
   - 結果是「工具參數無效」：匯入的工具請重新匯入，自行建立的工具在 `parameters_schema` 補上宣告。路徑、查詢字串、Cookie 與表單中的物件參數現在依宣告檢查，含有未宣告的欄位，或參數宣告為其他型別（例如舊版把可為空的物件存成文字）時，不會送出請求。
   - 要更新模型看到的參數說明：重新匯入。
   - 規格使用 YAML 別名（`*名稱`）：無法匯入，要先展開成完整內容。
   - 名稱以 `mcp_` 開頭或和內建工具相同的自訂工具：不再提供給模型，後端日誌會列出名稱。請重新匯入或重新建立，再刪除舊的那一筆。
4. **重新輸入憑證**：匯入結果的說明會分別列出下列兩種工具。
   - 重新匯入或編輯後，協定、主機或連接埠和原本不同：已儲存的憑證會清除，要重新輸入。編輯時改變 OAuth2 的權杖網址也一樣。
   - 重新匯入到同一台主機而沒有填新的憑證：整組沿用原本的驗證設定，規格中新的權杖網址或權限範圍不會套用，需要時請手動修改。
5. **技能的免核准**：先處理完前面幾項，再檢查技能。技能列出的工具有下列變更時，會關閉該技能的「技能列出的工具免核准」；畫面上的說明會列出技能名稱，確認後由管理員重新開啟。
   - API 工具新增、刪除，或方法、網址、流程有變更。Arazzo 工作流程升級後第一次重新匯入時一定算有變更。
   - 重新探索 MCP 伺服器時發現工具有新增或變更。
6. **技能的 `SKILL.md`**
   - 開頭的 frontmatter 不可使用 YAML 別名（`*名稱`），長度最多 16,384 字元。不符合的技能無法載入，要改寫後重新上傳。
   - 更新技能時腳本或資源檔有變動，會關閉「允許執行技能內的腳本」，由管理員檢查後重新開啟。
7. **MCP 工具的名稱與數量**
   - 換算後同名的 MCP 工具，名稱後面會多 8 個字元的後綴。技能的 `allowed-tools` 列出原本的名稱時要跟著修改。
   - 每台伺服器最多 128 個工具，超過的略過，探索後的說明會寫出略過的數量。
   - 所有已啟用伺服器的工具定義合計最多 120,000 字元，升級後立即生效。放不下的工具不會提供給模型，後端日誌會列出其中幾項；遇到時請停用不需要的伺服器。

### 自行呼叫 API 的程式

**所有請求**

- `422` 回應的每一項只有 `type`、`loc` 與 `msg`，不再有 `input` 與 `ctx`，最多 20 項。
- `multipart/form-data` 帶有 utf-8 以外的 `charset` 時回傳 `400`。
- `/api/chat/send`、`/api/documents/upload`、`/api/skills/upload` 與 `/api/skills/upload-folder` 沒有有效登入時，在讀取本文前就回傳 `401`；後三個路徑對非管理員同樣先回傳 `403`。上傳太慢時回傳 `408`。

**登入與帳號**

- `POST /api/auth/refresh` 遇到伺服器內部錯誤時回傳 `503`，不再是 `401`；只有 `401` 代表需要重新登入。
- 重新整理權杖換發超過 30 秒後再送出舊的權杖，或呼叫 `POST /api/auth/logout`，都會結束整個工作階段，同一次登入取得的權杖全部失效（`401`）。多個程式請各自登入，不要共用權杖。
- `PUT /api/auth/me` 變更電子郵件時要附上 `current_password`，沒有附上或密碼錯誤時回傳 `400`。回應多了 `verification_sent`。
- 使用者資料多了 `email_verified`，`GET /api/auth/registration` 多了 `email_verification`。
- `EMAIL_ENABLED=true` 時，`POST /api/auth/register` 回傳 `400`，要改用 `POST /api/auth/register/email` 與 `POST /api/auth/register/complete`；`PUT /api/auth/me` 只寄出驗證信，以 `POST /api/auth/me/email/confirm` 確認後才變更。

**API 工具與 MCP**

- 編輯自訂 API 工具時改變協定、主機、連接埠或 OAuth2 的權杖網址，或編輯 MCP 伺服器時改變網址的協定、主機或連接埠，要送出完整的憑證（MCP 伺服器是 `headers`）。送回 `••••••••` 會回傳 `400`；沒有送出時，已儲存的憑證會清除。
- `PUT /api/mcp/servers/{server_id}` 改變 `transport_type`、`command`、`args` 或 `url` 後，要再呼叫 `POST /api/mcp/servers/{server_id}/discover`，模型才能使用這台伺服器的工具。探索後 `requires_approval` 會改回 `true`，需要關閉核准時請在探索後再設定。
- 替 MCP 伺服器填入 `oauth_client` 時要一併送出 `client_issuer`，沒有填寫時無法開始 OAuth 授權（`400`）。
- `POST /api/api-tools/import` 的共用憑證（`global_headers`、`global_auth_type`、`global_auth_config`）只套用到協定、主機與連接埠和 `global_base_url` 相同的工具；沒有 `global_base_url` 時，所有工具都在同一台主機才套用。
  - 其他工具照樣匯入並回傳 `200`，名稱列在回應的 `credentials_not_applied`，憑證要填在各工具的 `headers` 與 `auth_config`。
  - 有工具名稱以 `mcp_` 開頭或和內建工具相同時，整批回傳 `400`。

**對話與檔案**

- `step_start`、`step_end` 與 `research_trace` 的 `arguments` 超過 8,000 字元時會縮短；`approval_required` 的仍是完整內容。
- `approval_required` 事件多了一種 `kind`：`web_link`，代表要開啟內文中的網址，`target` 是網站的主機。不認得的 `kind` 請照一般核准處理。
- 網頁檔的預覽連結（`/api/chat/files/{file_id}/view`）要帶著取得連結時設定的 Cookie，只能在同一個瀏覽器中開啟；瀏覽器經 HTTPS 或 localhost 連線時，還必須以 iframe 開啟。不符合時回傳 `403`。

**新增的上限**

- `POST /api/auth/register` 每個來源位址每小時最多 100 次，更改電子郵件（`PUT /api/auth/me`）每個帳號每小時最多 20 次，超過時回傳 `429`。
- 下列情況也回傳 `429`：
  - 目前密碼錯誤次數過多（`POST /api/auth/change-password`、`PUT /api/auth/me`）。
  - 同時進行的連線測試或模型查詢超過 2 個。
  - 接續同一個回答的連線超過 10 個。
  - `/api/chat/send` 還沒回答完的附件合計過多。
  - 預覽對話檔案或知識庫文件時，同一位使用者已有 8 個檔案處理中或等待中，或等待處理名額超過 120 秒。
- 個人 API 連線超過 20 個時回傳 `400`。
- 儲存空間不足時，沒有附件的 `POST /api/chat/send` 也回傳 `413`。

各端點的格式見 [API 參考](api.md)。

### 使用者會注意到的變更

- **登入**
  - 已經登入的使用者不用重新登入。
  - 登入失敗改為先只暫停同一個來源位址對同一個帳號的登入，見 [疑難排解](troubleshooting.md#帳號登入與速率限制)；變更密碼或電子郵件時輸入錯誤的目前密碼也計入。
  - 在一個分頁登出、換帳號或變更密碼時，同一個瀏覽器的其他分頁也回到登入頁，還沒送出的草稿會消失。
- **電子郵件**：使用者可以在「個人資料」變更，要輸入目前的密碼。`EMAIL_ENABLED=true` 時，註冊與變更都要開啟信中的連結確認；現有帳號顯示「未驗證」，可以按「寄驗證信」完成驗證。
- **儲存空間**：每位使用者 200 MiB 的上限改為合計所有問題、回答、研究過程、附件與對話檔案。接近上限的使用者可能要先刪除對話或檔案，才能繼續提問。
- **回答**：帳號停用、變更密碼，或 API 連線的使用權限被收回時，正在產生的回答約 3 秒內停止，不會儲存。
- **上網**
  - `BLOCK_WEB_TOOLS_AFTER_KB=true` 時，同一次提問中用過自訂 API、MCP、技能腳本，或列出、修改過對話檔案後，也不再使用聯網工具。查過知識庫、讀過檔案內容或帶有附件時照舊停用。
  - 只在網頁或文件內文中出現的網址，每次提問最多讀 20 次。
  - 這次提問讀過知識庫、附件（包括前面提問的附件）或外部工具的內容後，開啟這種網址前會先顯示確認卡片；拒絕後，這次提問不再詢問同一個網站。
- **核准**：「這次提問都允許」對技能腳本只適用同一支腳本，對 MCP 的資源與提示詞只適用同一項。確認卡片會標示看不見的字元。
- **檔案**：每位使用者同時處理一個檔案，其餘排隊；PDF 預覽一次顯示 50 頁。很長的回答先顯示純文字，解析完再顯示格式。
- **個人 API 連線**：每位使用者最多 20 個，已經超過的可以繼續使用，但不能新增；每位使用者同時最多進行 2 個連線測試或模型查詢。
- **管理員**
  - 匯入 OpenAPI 規格時填了 Bearer 權杖，要勾選送往哪些主機。
  - MCP 的 OAuth 授權先顯示授權伺服器，按「前往授權」才開啟授權頁面。
  - 重新探索 MCP 伺服器時發現新增或變更的項目，伺服器會恢復成需要核准。
  - 修改 MCP 伺服器的傳輸方式、指令、參數或網址後，工具清單會清空，要重新探索才能使用。
  - MCP 伺服器網址的協定、主機或連接埠改變時，已儲存的標頭憑證會清除，要重新輸入。
- **知識庫文件**：擷取出的文字超過 `MAX_FILE_SIZE_MB` × 1,048,576 字的檔案無法上傳，切成記錄的資料檔除外。已經在知識庫裡的這種文件照常可以查詢，但重建索引時會回報失敗，並保留原本的片段。

所有上限見 [設定參考：資源上限](configuration.md#資源上限)。

### 回退到 2026.12.0

1. 回退前，先刪除升級後匯入或重新匯入過、會呼叫多個主機的 Arazzo 工作流程：舊版會把同一組憑證送到流程中的每一台主機。回退後仍要使用時再匯入並輸入憑證，並先確認每一台主機都可以收到這組憑證。
2. 回退前，查看 `security.log` 的 `REFRESH_TOKEN_REUSED` 事件，變更或重設 `session_ended` 是 `true` 的帳號的密碼：舊版不認得以工作階段撤銷的權杖，這些權杖在到期前（預設 7 天）又可以使用。
3. 換回 2026.12.0 的程式，在 `deploy/` 執行 `docker compose up -d --build`；前端與後端一起回退，四個容器會再重新建立一次。
   - `.env` 的 `EMAIL_ENABLED`、`PUBLIC_URL`、`SMTP_*`、`EMAIL_FROM` 與 `deploy/.env` 的 `FRONT_PROXY_IP` 會被忽略，`WEB_PORT` 不用改回來。
   - 新增的欄位（包括 `users.email_verified_at`）會被忽略，補上的核准設定與關閉的免核准維持原樣。
   - 舊版不寄信，已寄出的連結無法使用，註冊不再驗證電子郵件。
   - 升級期間寫入 `security-admin.log` 的紀錄會留著，舊版之後的管理操作又寫入 `security.log`。
4. 不分大小寫的唯一索引會留著，舊版建立只差大小寫的帳號時會回傳 `500`。需要這種帳號時才刪除索引：

   ```bash
   docker compose exec postgres psql -U postgres chatbot -c "DROP INDEX IF EXISTS uq_users_username_lower, uq_users_email_lower"
   ```

5. 啟用過寄信時，舊版變更電子郵件不會更新驗證狀態。之後再次升級前，請清除驗證狀態，讓使用者重新驗證：

   ```bash
   docker compose exec postgres psql -U postgres chatbot -c "UPDATE users SET email_verified_at = NULL"
   ```

## 從 12.0.0 升級到 2026.12.0

2026-12-23 發行，完整變更見 [CHANGELOG](../CHANGELOG.md#2026120---2026-12-23)。版本號從這一版起改用年.月.序號，2026.12.0 就是 12.0.0 的下一版。

- **要做什麼**：前端與後端一起更新，以 `deploy/` 部署時照常重新建置映像，再檢查下列各項。
- **不用處理**：`.env` 與 `deploy/.env`。

### 需要處理的變更

1. **自行呼叫預覽權杖端點的程式**：`POST /api/chat/files/{file_id}/view-token` 的主體必須帶 `run_scripts`，見 [對話 API](api/chat.md)。只使用內建聊天頁的部署不用調整。
2. **技能的免核准**：`SKILL.md` 的 `allowed-tools` 不再自動略過核准，既有技能都是關閉。信任的技能由管理員到「AI 工具 → 技能」展開該技能的「權限與相容性」，開啟「技能列出的工具免核准」。
3. **MCP 工具的參數名稱**：參數名稱含空白或標點的工具會略過，後端日誌會寫明是哪一個。

### 部署主機

- **Landlock**：文件解析行程的檔案隔離需要核心啟用 Landlock。執行 `cat /sys/kernel/security/lsm`，輸出含 `landlock` 就有；沒有時照常運作，但後端日誌會出現警告。
- **容器權限**：四個容器都禁止取得新權限，後端也移除所有 Linux capabilities。自行修改過 `deploy/docker-compose.yml` 的部署，要確認加入的功能不需要這些權限。
- **存取紀錄**：`deploy/nginx.conf` 的存取紀錄不再包含查詢字串，重新建置網頁映像後生效。自備反向代理時可以比照設定。

### 資料庫

後端啟動時自動在 `agent_skills` 加上 `preapprove_tools` 欄位，不需要手動處理。

### 回退到 12.0.0

換回 12.0.0 的程式即可，`.env` 不用處理，多出的 `preapprove_tools` 欄位會被忽略。回退後，技能的 `allowed-tools` 又會自動略過核准。

## 從 11.1.0 升級到 12.0.0

2026-12-22 發行，完整變更見 [CHANGELOG](../CHANGELOG.md#1200---2026-12-22)。把文件解析移到獨立行程，並為後端容器加上記憶體上限。

- **要做什麼**：以 `deploy/` 部署時，`deploy/.env` 要加上 `BACKEND_MEMORY_LIMIT`。
- **不用處理**：資料庫結構與 API 格式沒有變更。不使用 `deploy/`、直接執行後端的環境不需要修改 `.env`。

### 新增的必填變數（`deploy/`）

1. 升級前，在 `deploy/` 目錄查看後端平時的記憶體用量：

   ```bash
   docker stats --no-stream $(docker compose ps -q backend)
   ```

2. 以平時用量加上 4 GiB 的文件解析空間，決定 `BACKEND_MEMORY_LIMIT` 並加進 `deploy/.env`。例如平時用 1.5 GiB 時設為 `6g`：

   ```bash
   printf '\nBACKEND_MEMORY_LIMIT=6g\n' >> .env
   ```

3. 更新原始碼後照常執行 `docker compose up -d --build`。缺少 `BACKEND_MEMORY_LIMIT` 時 `docker compose` 會拒絕啟動。

### 解析文件的上限

已經在知識庫裡的文件不受影響，不用重新上傳或重建索引。處理一個檔案超過下列上限時，該檔案會回報無法處理，各項上限見 [資源上限](configuration.md#資源上限)：

- 聊天附件、預覽與檔案工具：最多 60 秒、1 GiB。
- 管理員上傳：最多 600 秒、2 GiB。

### 回退到 11.1.0

換回 11.1.0 的程式即可，`deploy/.env` 多出的 `BACKEND_MEMORY_LIMIT` 會被忽略，資料庫不用處理。

## 從 11.0.2 升級到 11.1.0

2026-12-21 發行，完整變更見 [CHANGELOG](../CHANGELOG.md#1110---2026-12-21)。

- **要做什麼**：以 `deploy/` 部署時照常重新建置映像。
- **不用處理**：`.env` 與 API 格式都沒有變更。新的密碼規則只檢查之後設定的密碼，既有密碼照常可以登入。
- **升級前登出的權杖**：舊版的撤銷名單存在記憶體，升級時的重啟會最後一次清空它，這些權杖在原本的到期時間前仍可使用。要立刻讓某個帳號的權杖失效，請變更或重設該帳號的密碼。
- **資料庫**：後端啟動時自動建立 `revoked_tokens` 資料表，存放已撤銷權杖的雜湊。
- **回退到 11.0.2**：換回舊版程式，`revoked_tokens` 資料表會留著但不再使用。

## 從 11.0.0 升級到 11.0.1

2026-12-05 發行，完整變更見 [CHANGELOG](../CHANGELOG.md#1101---2026-12-05)。修正 `web_fetch` 與搜尋結果讀網頁時漏掉內文，並把 PDF 與 HTTP 錯誤分開說明。

- **要做什麼**：以 `deploy/` 部署時照常重新建置映像。
- **不用處理**：`.env`、資料庫與 API 都沒有變更。
- **知識庫的 HTML 檔**：上傳時改用和 `web_fetch` 同樣的轉換（略過 HTML 註解，`<title>` 自成一行）。想讓既有的 HTML 文件也套用時，重建一次索引；不重建也能照常使用。
- **回退到 11.0.0**：換回舊版程式。

## 從 10.0.1 升級到 11.0.0

2026-12-05 發行，完整變更見 [CHANGELOG](../CHANGELOG.md#1100---2026-12-05)。

- **要做什麼**：以 `deploy/` 部署時照常重新建置映像。自行串接 [`POST /api/chat/send`](api/chat.md#post-apichatsend) 的用戶端要依下一節修改。
- **不用處理**：`.env` 與資料庫結構都沒有變更。只使用內建聊天頁的部署不用調整。

### 聊天 API 的不相容變更

1. **關閉連線不再停止回答**：回答在後端的背景工作中產生並照常存檔。
   - 要停止請呼叫 [`POST /api/chat/conversations/{conversation_id}/generation/stop`](api/chat.md#post-apichatconversationsconversation_idgenerationstop)。
   - 每位使用者同時 2 個回答的名額在回答結束時才釋放。只靠關閉連線來取消的用戶端會繼續佔著名額，再送訊息時收到 `429`。
2. **串流的結束事件**：每個串流以 `done`、`error` 或 `stopped` 其中一個事件結束。被停止的回答送出新的 `stopped` 事件，不儲存助理訊息。
3. **模型連線中斷**
   - 沒有留下任何回答文字時改送 `error` 事件，不儲存助理訊息；以前是把錯誤句子當成回答，以 `done` 結束。
   - 已經有回答文字時仍以 `done` 結束，`incomplete` 為 `true` 並帶 `error_id`，回答結尾不再附上方括號的錯誤說明。
4. **同一段對話一次只產生一個回答**：對話正在產生回答時再送訊息會回 `409`，這則訊息不會存下。
5. **重新產生**：被停止或失敗的問題已經存入，帶 `retry_message_id` 送出就不會重複存下問題。

`scripts/evaluate_answers.py` 與 `scripts/evaluate_agent.py` 會把模型連線失敗記成錯誤，不再算成答錯，和舊版的通過率比較時要留意。

### 部署與維運

- **單一行程**：正在產生的回答、對話的佔用與使用者名額都記在後端行程的記憶體中，後端要維持單一行程。`deploy/` 與 `python main.py` 本來就是單一行程，不用調整。
- **後端重新啟動**：建議在沒有回答正在產生時升級。重新啟動時，正在產生的回答會結束而且不存檔；使用者的問題已經存入。開著的聊天頁接不回回答時顯示「重新連線」；後端恢復後按下去或重新整理頁面，這個問題會標示沒有回答，可以按「重新傳送」。
- **反向代理**：`deploy/nginx.conf` 不用修改。接回回答的 [`GET /api/chat/conversations/{conversation_id}/generation`](api/chat.md#get-apichatconversationsconversation_idgeneration) 同樣是 SSE 串流，適用 `/api/` 既有的設定（關閉緩衝、讀取逾時 900 秒）。自備反向代理時，這支端點要和 `POST /api/chat/send` 套用相同的設定。

### 回退到 10.0.1

換回 10.0.1 的程式即可，`.env` 與資料庫都不用處理。11.0.0 存下的回答在 `context_used` 多了 `truncated`、`incomplete` 與 `error_id`，舊版會忽略：標成不完整的回答在舊版只顯示已經產生的文字，沒有標示。

## 從 9.1.1 升級到 10.0.0

2026-12-04 發行，完整變更見 [CHANGELOG](../CHANGELOG.md#1000---2026-12-04)。新增 7 個必填設定，`.env` 沒有補齊時後端無法啟動；資料庫結構沒有變更。

### 新增的必填設定與預設值

1. 加上查無下限 `RERANK_BEST_RELEVANCE_THRESHOLD=0.065`。設成與 `RERANK_RELEVANCE_THRESHOLD` 相同就等於關閉，依據與代價見 [ADR-0009](adr/0009-section-headers-production-rerank-and-extraction-fixes.md#後續查無下限)。
2. 下列六個檢索設定改為必填。以 `backend/.env.example` 或 `deploy/gen-env.sh` 產生的 `.env` 都已經有這幾行，缺少時補上範本值：

   ```
   TOP_K=30
   RERANK_TOP_K=20
   FINAL_K=8
   RERANK_WEIGHT=0.85
   CHUNK_SIZE=300
   CHUNK_OVERLAP=100
   ```

   - 之前沒寫 `CHUNK_SIZE`、`CHUNK_OVERLAP` 的部署：用的是程式預設值 800 與 150。補上範本值後，以管理員身分執行一次 `POST /api/documents/rebuild-index`，既有文件才會照新的長度切塊；想維持原本的切塊，就明確寫上 800 與 150。
   - 之前沒寫 `RERANK_TOP_K` 的部署：每次重排 50 筆，改成 20 筆後查詢快很多。

   量測見 [ADR-0009](adr/0009-section-headers-production-rerank-and-extraction-fixes.md#後續檢索參數改為必填)。
3. 下列程式預設值改成和範本一致，只影響 `.env` 沒寫這些設定的部署。要維持原本的行為，請在 `.env` 明確寫上舊值：
   - `RATE_LIMIT_PER_MINUTE`：60 → 300。
   - `MAX_FILE_SIZE_MB`：50 → 10，超過 10 MB 的上傳會被拒絕。
   - `CPU_BATCH_SIZE`：64 → 32，只影響建索引的速度。
   - `ALLOWED_ORIGINS`：不再包含 `http://127.0.0.1:3001` 與 `https://127.0.0.1:3001`。
4. `RATE_LIMIT_PER_MINUTE` 的範本值改為 300。`.env` 已寫 60 的部署不會變；每頁載入會呼叫 6～10 個 API，正常瀏覽常收到 `429` 時改為 300。
5. 9.1.0 起不再使用的 `SIMILARITY_THRESHOLD` 可以刪掉，留著會被忽略。

### Claude 連線的 API 版本

連到 Foundry 或自架閘道的連線不用改設定，API 金鑰照舊放在 `X-Api-Key`。`anthropic` 套件升到 2.17.0，Claude 連線送出的 API 版本由 2023-06-01 改為 2026-10-21；AskMiao 送出的請求不受這個版本的不相容變更影響。

### 映像版本（`deploy/`）

- **前端**：改用 `nginx:1.30-alpine`（1.27 已停止支援），重新建置 `web` 即可。
- **SearXNG**：改為 `2026.12.3-44427d4a8`，重建時會一起換新，設定檔不變。
- **資料庫**：改為 `postgres:17.12`。同一主版本的小版本更新不用匯出匯入資料，沿用原本的 volume。平常只重建 `searxng backend web` 時資料庫容器不會換新，要套用新映像時另外執行 `docker compose -p askmiao up -d --no-deps postgres`，資料庫會短暫重新啟動。

### 回退到 9.1.1

換回 9.1.1 的程式即可，`.env` 多出的設定會被舊版忽略。

- 升級時因為補上範本值而重建了索引：片段維持新的長度，不需要再處理。
- 資料庫映像：可以留在 17.12，或換回 17.9，同一主版本的小版本之間可以直接切換。

## 從 9.1.0 升級到 9.1.1

2026-12-02 發行，完整變更見 [CHANGELOG](../CHANGELOG.md#911---2026-12-02)。替 OCR 與文件摘要的模型呼叫加上總時限，並改了重建索引的確認畫面。

- **要做什麼**：9.1.0 的重建索引如果有頁面的 OCR 不停重複輸出，重複文字已經寫進索引（知識庫頁上某份文件的片段數異常地多）。升級後以管理員身分再執行一次 `POST /api/documents/rebuild-index`（知識庫頁的「重建索引」），這些文件會重新擷取；卡住的頁面最多等 `OCR_PAGE_TIMEOUT_SECONDS`（120 秒）就改用原本的文字層。
- **不用處理**：`.env`、資料庫結構與 API 都沒有變更。
- **回退到 9.1.0**：換回舊版程式，索引與資料庫不用處理。

## 從 9.0.1 升級到 9.1.0

2026-12-02 發行，完整變更見 [CHANGELOG](../CHANGELOG.md#910---2026-12-02)。檢索管線改了切塊與索引的內容，升級後要重建一次索引；資料庫結構沒有變更。

### 升級步驟

1. 換上新版程式並重新啟動。BM25 的斷詞規則版本由 3 升為 4，啟動時會依資料庫片段自動重建 BM25；這時 BM25 已經帶上檔名，但還沒有章節路徑，向量也還是舊的。
2. 以管理員身分執行一次 `POST /api/documents/rebuild-index`。每份文件會重新擷取、切塊並計算向量，完成後片段才有：
   - 章節路徑（`section`），向量與 BM25 改用「檔名 > 章節路徑」加片段內容；
   - PDF 的頁碼（`page`），引用卡片顯示「第 N 頁」；
   - 整份文件連續的片段編號；
   - 蓋章掃描頁的 OCR 結果，以及 DOCX 的標題。

   重建逐份進行，其他文件照常可查。原始檔還在的 PDF 會重新擷取，蓋了文字章的掃描頁這次會送 OCR 系統模型（每頁有整頁背景圖、字又少的簡報頁也會當成這類頁面），花的時間與費用比上傳時多。
3. 檢查 `.env`：
   - `SIMILARITY_THRESHOLD` 已移除，可以刪掉；留著會被忽略。
   - `RERANK_TOP_K` 與 `CHUNK_OVERLAP` 的範本值不變（20、100），在 CPU 上重排的部署建議用 20：改成 30，答案評估沒有變好，重排時間卻多約六成。重疊改 50 時，文件 hit@1 與候選召回都比 100 差。量測見 [ADR-0009](adr/0009-section-headers-production-rerank-and-extraction-fixes.md)。

### 升級後的行為變更

- `search_knowledge_base` 預設回傳 5 筆（原本 3 筆），每次查詢送進模型的內容變多一些。
- 問句帶日期時，含該日期的片段不再固定排在最前面，改依重排分數排序並受相關性門檻限制。
- `filter_and_count_records` 只計算結構化記錄與 Q&A；對規章、手冊、法規這類文件計數會回傳錯誤，模型會改用 `search_knowledge_base`。
- DOCX 的標題與蓋章掃描頁的 OCR 結果改變了擷取出的文字，所以升級前上傳過的這類檔案重新上傳時，不會被判為重複。
- `GET /api/admin/rag-config` 與 `GET /api/admin/vector-store/statistics` 不再回傳 `similarity_threshold`；`sources_detail` 中知識庫的條目多了 `page`（只有 PDF）。

### 回退到 9.0.1

1. 換回 9.0.1 的程式。BM25 會因斷詞簽章不符自動重建；片段資料中多出的 `section`、`page` 會被舊版忽略。
2. 建議執行一次 `POST /api/admin/vector-store/reindex`，依片段原文重算向量：現有的向量是以「檔名 > 章節」加片段內容算的，舊版查詢不加這一行。

## 從 8.14.3 升級到 9.0.0

2026-11-30 發行，完整變更見 [CHANGELOG](../CHANGELOG.md#900---2026-11-30)。聯網搜尋改用自架的 SearXNG，`.env` 要調整；資料庫沒有變更，API 只多了 SSE 事件 `answer_reset`。

### `.env` 的變更

| 設定 | 8.14.3 | 9.0.0 | 需要的動作 |
|---|---|---|---|
| `WEB_SEARCH_ENDPOINT` | 無 | SearXNG 的 `/search` 網址，`ENABLE_WEB_SEARCH=true` 時必填 | 加上這一行，否則後端無法啟動；不需要上網時改設 `ENABLE_WEB_SEARCH=false` |
| `OLLAMA_API_KEY`、`OLLAMA_SEARCH_ENDPOINT`、`OLLAMA_FETCH_ENDPOINT`、`DUCKDUCKGO_SEARCH_ENDPOINT` | 選填 | 移除 | 從 `.env` 刪除（留著也只會被忽略）。`OLLAMA_API_KEY` 原本只給聯網工具用，模型呼叫不受影響 |

### 以 `deploy/` 部署

1. 在 `deploy/.env` 加上兩行（`gen-env.sh` 不會覆寫既有檔案）：

   ```bash
   printf '\nWEB_SEARCH_ENDPOINT=http://searxng:8080/search\nSEARXNG_SECRET=%s\n' "$(openssl rand -hex 32)" >> .env
   ```

2. 更新原始碼後照常執行 `docker compose up -d --build`。缺少 `SEARXNG_SECRET` 時 `docker compose` 會拒絕啟動。compose 多了 `searxng` 容器，映像第一次會下載，設定檔是 `deploy/searxng/settings.yml`，不對主機開放連接埠。
3. 確認搜尋可用：`docker compose exec backend curl -s "http://searxng:8080/search?q=test&format=json" | head -c 200` 應回傳 JSON。

### 不用 Docker 時

依 [設定參考：SearXNG](configuration.md#searxng) 在本機啟動 SearXNG，`.env` 的 `WEB_SEARCH_ENDPOINT` 指向它（範本是 `http://127.0.0.1:18888/search`）。

### 行為變更

- **`web_search`**：同時讀取前 3 筆在 `WEB_FETCH_ALLOWED_DOMAINS` 白名單內的結果網頁，附上相關段落，每次搜尋多花約 1 到 3 秒（最多等 5 秒）。
- **`web_fetch`**：讀到 PDF 等不是文字的內容時回傳錯誤，不再把二進位內容當文字回傳。
- **查證模式**：每次提問最多搜尋網路 4 次、呼叫模型 12 輪，用完就以已取得的資料作答；重複的搜尋回傳先前的結果，但仍計入次數。
- **`BLOCK_WEB_TOOLS_AFTER_KB=true`**：這次提問帶有抽得出文字的附件或附上圖片，或讀過對話檔案，也會停用聯網工具。附件題需要上網時，請改設 `false` 或另開一題不帶附件。
- **SSE 事件 `answer_reset`**：研究迴圈中，較長的答案會邊生成邊以 `token` 送出，這一輪最後改為呼叫工具時以 `answer_reset` 撤回。自行串接 `POST /api/chat/send` 的用戶端收到它時要清掉這次助理訊息已收到的文字，並以 `done` 的 `answer` 為準。
- **`scripts/evaluate_answers.py`**：新增必填的 `--allow-web` 與 `--block-web-after-kb`，原本的指令要補上 `--allow-web false --block-web-after-kb true` 才能照舊執行。

### 回退到 8.14.3

換回舊版程式。`deploy/.env` 多出的兩行會被忽略，`searxng` 容器可以用 `docker compose stop searxng` 停掉。8.14.3 的搜尋依賴 Ollama Web Search（需要加值點數）或 DuckDuckGo（容易被擋）。

### 升級到 9.0.0 後的常見狀況

<details>
<summary><b>後端無法啟動，日誌出現「ENABLE_WEB_SEARCH=true 時必須設定 WEB_SEARCH_ENDPOINT」</b></summary>

`.env` 少了 `WEB_SEARCH_ENDPOINT`。依上面的步驟加上，或改設 `ENABLE_WEB_SEARCH=false`。

</details>

<details>
<summary><b><code>web_search</code> 回報「搜尋服務暫時無法使用」</b></summary>

後端連不到 SearXNG。以 `docker compose ps` 確認 `searxng` 正在執行，以 `docker compose logs searxng` 查看錯誤；不用 Docker 時確認 `WEB_SEARCH_ENDPOINT` 的網址與連接埠。

</details>

<details>
<summary><b><code>web_search</code> 常回報「搜尋引擎沒有回傳結果」，日誌出現 WARNING 等級的「SearXNG 有搜尋引擎沒有回應」</b></summary>

主機的對外 IP 被搜尋引擎擋下，日誌會列出引擎名稱與原因，例如 `CAPTCHA`、`access denied`。四個引擎同時被擋才會沒有結果。先換關鍵字再試；持續發生時，在 `deploy/searxng/settings.yml` 調整 `keep_only` 的引擎清單，或更新 SearXNG 映像版本。

</details>

## 從 8.14.2 升級到 8.14.3

2026-11-30 發行，完整變更見 [CHANGELOG](../CHANGELOG.md#8143---2026-11-30)。

- **要做什麼**：以 `deploy/` 部署時照常重新建置映像。
- **不用處理**：`.env`、資料庫、API 與相依套件都沒有變更。
- **有設定 `RERANKER_OPENVINO_DEVICE` 時**：
  - `RERANKER_OPENVINO_MAX_LENGTH` 從「每組都補到這個長度」改成長度上限，原本的值不用改。
  - 升級後第一次啟動會重新編譯一次。舊的編譯結果可以刪除 `DATA_DIR/openvino_cache` 裡的 `*.blob`；`*.xml`、`*.bin` 是轉換好的模型，要保留。
  - 轉換與編譯前，會在執行後端的帳號家目錄寫入拒絕 OpenVINO 用量回報的同意檔（Linux 為 `~/intel/openvino_telemetry`）。
- **回退到 8.14.2**：換回舊版程式。同意檔會留著，要恢復用量回報就刪掉它，或把內容改成 `1`。

## 從 8.13.0 升級到 8.14.0

2026-11-14 發行，完整變更見 [CHANGELOG](../CHANGELOG.md#8140---2026-11-14)。只有前端改版。

- **要做什麼**：以 `deploy/` 部署時照常重新建置映像。
- **不用處理**：`.env`、後端、資料庫與 API 都沒有變更，也不需要重建索引。

| 項目 | 8.13.0 | 8.14.0 | 需要做什麼 |
|---|---|---|---|
| 對話模式切換 | 聊天頁頂部的下拉選單 | 輸入框下方的「查證」「代理」切換鈕 | 告知使用者新的位置 |
| 瀏覽器 | 一般的現代瀏覽器 | 需要 Chrome 與 Edge 111、Safari 16.2、Firefox 113 以上（顏色以 OKLCH 與 `color-mix()` 撰寫），較舊的瀏覽器顏色會顯示錯誤。開啟動畫與頁面轉場需要更新的版本，沒有支援時元件直接出現，功能不受影響 | 確認使用者的瀏覽器版本 |
| 字型 | 系統字型 | 拉丁文字使用隨附的 Geist，中文仍用系統字型 | 無；字型隨前端一起打包，不需要對外連線 |

回退到 8.13.0 時換回舊版前端即可，後端與資料都不受影響。

## 從 8.9.1 升級到 8.10.0

2026-11-10 發行，完整變更見 [CHANGELOG](../CHANGELOG.md#8100---2026-11-10)。

- **要做什麼**：以 `deploy/` 部署時照常重新建置映像。
- **不用處理**：`.env` 與資料庫都沒有變更。

| 項目 | 8.9.1 | 8.10.0 | 需要的動作 |
|---|---|---|---|
| 上網 | 伺服器開啟 `ENABLE_WEB_SEARCH` 時，一律提供聯網工具 | 使用者可以用輸入框旁的「上網」開關關掉，預設開啟；`POST /api/chat/send` 新增選填的 `allow_web`（預設 `true`），`GET /api/chat/models` 多回傳 `web_search_enabled` | 不需要；自行呼叫 API 的程式不送 `allow_web` 時，行為和以前一樣 |
| 知識庫查不到時 | 照實說明查不到，問使用者要不要上網 | 允許上網時接著上網查，網路也查不到才說查不到 | 不需要；不希望研究助理自動上網時，設定 `ENABLE_WEB_SEARCH=false`，或請使用者關掉開關 |

回退到 8.9.1 時換回舊版程式即可，瀏覽器記住的開關狀態與 `allow_web` 都會被忽略。

## 從 8.9.0 升級到 8.9.1

2026-11-10 發行，完整變更見 [CHANGELOG](../CHANGELOG.md#891---2026-11-10)。

- **要做什麼**：換成新版程式，以 `deploy/` 部署時照常重新建置映像。
- **不用處理**：`.env`、資料庫與 API 都沒有變更。

| 項目 | 8.9.0 | 8.9.1 | 需要的動作 |
|---|---|---|---|
| 模型呼叫 | 研究迴圈每一輪以非串流呼叫，`LLM_TIMEOUT` 是整段回答的時限 | 所有呼叫都以串流接收，`LLM_TIMEOUT` 是建立連線或兩段資料之間最多等待的秒數 | 不需要；先前為了長回答調高 `LLM_TIMEOUT` 的環境可以調回。自架的 OpenAI 相容伺服器必須支援串流（vLLM、Ollama 都支援） |
| 沒有回答時 | 模型呼叫失敗而研究過程已有步驟時只寫日誌，回答可能是空的 | 回答最後附上錯誤代碼；沒有任何文字時顯示「模型沒有產生回答內容」 | 不需要 |
| `/技能名稱` | 技能目錄超過 `MAX_SKILL_CATALOG_CHARS` 時，放不下的技能指定了也不會載入 | 指定的技能排在目錄第一個，一定載入 | 不需要 |

回退到 8.9.0 時換回舊版程式即可。

## 從 8.8.0 升級到 8.9.0

2026-11-09 發行，完整變更見 [CHANGELOG](../CHANGELOG.md#890---2026-11-09)。

- **要做什麼**：以 `deploy/` 部署時照常重新建置映像。
- **不用處理**：不需要修改 `.env`。資料庫新增的 `agent_instructions` 資料表由後端啟動時自動建立，不需要手動遷移。

| 項目 | 8.8.0 | 8.9.0 | 需要的動作 |
|---|---|---|---|
| 長期指示 | 無 | 管理後台的「組織指示」與個人資料頁的「個人指示」，接在每次提問的系統提示詞之後 | 不需要；想讓研究助理遵守組織規範時，管理員到管理後台填寫 |
| 工具核准 | 每次呼叫都要核准 | 核准卡片多一個「這次提問都允許」；`POST /api/chat/approvals/{approval_id}` 新增選填的 `remember` | 不需要；刪除對話檔案仍然每次都要核准 |
| 子代理 | 無 | 代理模式可以把最多 3 個子任務交給子代理平行研究；研究步驟多一個 `agent` 欄位 | 子代理會讓同時打到模型的請求最多變成 3 倍，共用本機 GPU 時先確認負載 |

回退到 8.8.0 時換回舊版程式即可。`agent_instructions` 資料表會被忽略，長期指示不再帶入；研究步驟裡的 `agent` 也會被忽略，不影響其他內容。

## 從 8.7.0 升級到 8.8.0

2026-11-09 發行，完整變更見 [CHANGELOG](../CHANGELOG.md#880---2026-11-09)。

- **要做什麼**：換成新版程式，以 `deploy/` 部署時照常重新建置映像。前方有反向代理時，把閒置連線的逾時調到 300 秒以上：提問會讓串流最多停住 300 秒等待回答（和工具核准相同），逾時較短時等待中的串流會被切斷。
- **不用處理**：`.env` 與資料庫結構都沒有變更。

| 項目 | 8.7.0 | 8.8.0 | 需要的動作 |
|---|---|---|---|
| 代理模式提問 | 無 | 研究助理可以用 `ask_user` 提問並暫停，使用者在提問卡片回答 | 不需要；回答走新的 `POST /api/chat/questions/{question_id}`，前方反向代理照常轉送 `/api/` 即可 |
| SSE | — | 新增 `question`、`question_resolved` 事件；`step_start`、`step_end` 可能多一個 `note` | 解析 SSE 的程式略過不認得的事件與欄位即可 |
| 檔案工具結果 | — | `create_conversation_file`、`edit_conversation_file` 的結果多一個 `check` | 不需要 |

回退到 8.7.0 時換回舊版程式即可。訊息中研究步驟的 `note` 會被忽略，不影響其他內容；8.7.0 沒有 `ask_user`，代理模式不會再提問。

## 從 8.6.0 升級到 8.7.0

2026-11-09 發行，完整變更見 [CHANGELOG](../CHANGELOG.md#870---2026-11-09)。

- **要做什麼**：換成新版程式，以 `deploy/` 部署時照常重新建置映像。代理模式會讓模型多輪呼叫工具（最多 30 輪），本地小模型可能不會照計畫進行，先用實際使用的模型試過再推廣給使用者。
- **不用處理**：`.env` 與資料庫結構都沒有變更。

| 項目 | 8.6.0 | 8.7.0 | 需要的動作 |
|---|---|---|---|
| 對話模式 | 只有查證 | 聊天頁頂部可切換「查證」與「代理」，預設為查證 | 不需要；查證模式的行為不變 |
| `POST /api/chat/send` | 沒有 `mode` | 新增選填的 `mode`（`research` 或 `agent`，省略時為 `research`） | 自行呼叫 API 的程式不需要修改 |
| SSE 與訊息 | 沒有計畫 | 代理模式送出 `plan` 事件，`done` 與訊息物件多一個 `plan` 欄位 | 解析 SSE 的程式略過不認得的事件即可 |

回退到 8.6.0 時換回舊版程式即可。訊息中存的計畫會被忽略，不影響其他內容；8.6.0 沒有代理模式，請求帶的 `mode` 會被忽略，以查證模式回答。

## 從 8.5.1 升級到 8.6.0

2026-11-09 發行，完整變更見 [CHANGELOG](../CHANGELOG.md#860---2026-11-09)。

- **要做什麼**：換成新版程式。
- **不用處理**：`.env`、資料庫與 API 欄位都沒有變更。

| 項目 | 8.5.1 | 8.6.0 | 需要的動作 |
|---|---|---|---|
| Claude（直接連 Anthropic）的輸出 token 上限 | 必填 | 選填，留空時使用 Models API 查到的模型輸出上限 | 不需要；已填的上限照舊生效 |
| Foundry 上的 Claude 部署的輸出 token 上限 | 必填 | 仍然必填 | 不需要 |
| vLLM 的輸出 token 上限 | 原樣以 `max_completion_tokens` 送出，超過模型的 `max_model_len` 時 vLLM 回傳 `400` | 先從 `{API 位址}/models` 讀取 `max_model_len`（快取 5 分鐘），上限大於或等於它時不送出；帶著上限的請求收到 `400` 時拿掉上限重送一次 | 後端要能連到 vLLM 的 `/models`（「從 API 取得模型」本來就用這個端點）；讀不到時照設定值送出 |

回退到 8.5.1 前，先替升級後新建或清空輸出 token 上限的 Claude 連線填上上限，否則 8.5.1 會回報「使用 Claude 模型前需設定輸出 token 上限」；再換回舊版程式即可。

## 從 8.5.0 升級到 8.5.1

2026-11-09 發行，完整變更見 [CHANGELOG](../CHANGELOG.md#851---2026-11-09)。只修正 `deploy/gen-env.sh`。

- **要做什麼**：換成新版程式。已經部署的環境不會再執行 `gen-env.sh`；若 `deploy/.env` 有 `UPLOADS_WATCHER_INTERVAL=30HOST=0.0.0.0` 這樣黏在一起的一行，把它拆成兩行再重新啟動。
- **不用處理**：`.env`、資料庫與 API 都沒有變更。
- **回退到 8.5.0**：換回舊版程式。

## 從 8.4.0 升級到 8.5.0

2026-11-09 發行，完整變更見 [CHANGELOG](../CHANGELOG.md#850---2026-11-09)。

- **要做什麼**：以 `deploy/` 部署時要重新建置映像（`docker compose build`），`web` 映像會帶入新的 `deploy/nginx.conf`。
- **不用處理**：`.env`、資料庫與後端相依套件都沒有變更。

| 項目 | 8.4.0 | 8.5.0 | 需要的動作 |
|---|---|---|---|
| 檔案預覽 | 只能下載 | 對話檔案與知識庫文件可以在介面上預覽；新增 `GET /api/chat/files/{file_id}/preview`、`GET /api/chat/files/{file_id}/pages/{page}`、`GET /api/documents/{document_id}/preview`、`GET /api/documents/{document_id}/pages/{page}` | 無 |
| 研究助理做的網頁 | 不能建立 `.html` | 可以建立 `.html` 並在隔離的 iframe 中預覽；新增 `POST /api/chat/files/{file_id}/view-token` 與 `GET /api/chat/files/{file_id}/view` | 無；前方另有反向代理時，不要對 `/api/` 的回應一律加上 `X-Frame-Options: DENY`，否則網頁預覽會被擋 |
| 回答中的網頁來源 | 按一下直接開新分頁 | 先顯示預覽卡，再從卡片開啟網頁 | 無 |
| `X-Frame-Options` | 後端與 nginx 對所有回應加上 `DENY` | 後端只加在沒有 CSP `frame-ancestors` 的回應；nginx 只加在前端頁面 | 自行改過 `deploy/nginx.conf` 的部署，要把 `X-Frame-Options` 移到 `location /` |
| 建置產物的 CSP | 沒有 `frame-src`（沿用 `default-src 'self'`） | `frame-src 'self'` 加上 `VITE_API_BASE`／`VITE_API_URL` 的來源 | 重新建置前端 |

回退到 8.4.0 時換回舊版程式即可。研究助理在 8.5.0 建立的 `.html` 檔仍保留在對話檔案中，回退期間可以下載，但不能預覽，也不能再建立新的 `.html` 檔。

## 從 8.3.0 升級到 8.4.0

2026-11-08 發行，完整變更見 [CHANGELOG](../CHANGELOG.md#840---2026-11-08)。

- **要做什麼**：照常重新安裝後端相依套件，`requirements.txt` 沒有新增套件。
- **不用處理**：不需要修改 `.env`。資料庫新增的 `conversation_files` 資料表由後端啟動時自動建立（全新的 Docker Compose 部署由 `backend/init.sql` 建立），不需要手動遷移。

| 項目 | 8.3.0 | 8.4.0 | 需要的動作 |
|---|---|---|---|
| 對話檔案 | 沒有 | 研究助理可以在對話中建立、讀取、修改（另存新版本）與刪除檔案；新增 `GET /api/chat/conversations/{conversation_id}/files`、`GET /api/chat/files/{file_id}`、`DELETE /api/chat/files/{file_id}` | 無 |
| 非圖片附件的儲存 | base64 存在使用者訊息的 `context_used` | 存成對話檔案，訊息只留 `file_id` | 無；8.3.0 以前的附件不搬移，照常顯示與帶入前文，但不在對話檔案清單中 |
| `POST /api/chat/send` 的串流 | — | `start` 多了 `attachment_file_ids`，`approval_required` 多了 `kind`，新增 `file` 事件，`done` 多了 `files` | 嚴格驗證事件欄位的用戶端要接受新欄位與新事件 |
| 附件標記 | `[附件：檔名]` | 存成對話檔案的附件為 `[附件 #<檔案編號>：檔名]` | 無；只影響送給模型的文字 |
| 每位使用者 200 MiB 的空間 | 只計算附件 | 附件與對話檔案合計 | 無；空間快滿的使用者可以刪除對話檔案釋放 |
| 現在時間 | 模型不知道現在的日期與時間 | 最新一則使用者訊息附上後端主機本地時間的日期、時刻與時區 | 不是用 Docker Compose 部署時，確認主機的時區是使用者所在的時區；以 `deploy/` 部署時重新建置映像（`docker compose build`），後端時區為 `Asia/Taipei`，使用者在其他時區時修改 `deploy/docker-compose.yml` 的 `TZ` |

回退到 8.3.0 時換回舊版程式即可，`conversation_files` 資料表會被忽略。

- 回退期間送出的訊息照常運作。
- 8.4.0 送出的文件類附件在 8.3.0 中照常顯示檔名卡片，擷取出的文字仍會帶入前文。
- 研究助理建立的檔案在回退期間無法下載，再次升級後恢復。

## 從 8.2.2 升級到 8.3.0

2026-11-08 發行，完整變更見 [CHANGELOG](../CHANGELOG.md#830---2026-11-08)。`.env` 與資料庫都沒有變更。

| 項目 | 8.2.2 | 8.3.0 | 需要的動作 |
|---|---|---|---|
| API 連線的供應商 | `openai`、`anthropic`、`gemini`、`foundry`、`ollama` | 另有 `vllm` | 無；要連接 vLLM 見 [設定參考：連接 vLLM](configuration.md#連接-vllm)。依供應商清單驗證 API 回應的用戶端要加上 `vllm` |
| `GET /api/chat/tools` 的說明前綴 | `[外部自訂 API]`、`[MCP 協定工具]伺服器 -> 工具`、`[MCP 協定]` | `[自訂 API] `、`[MCP 工具] 伺服器／工具`；`read_mcp_resource` 與 `get_mcp_prompt` 沒有前綴 | 以文字比對這些說明的用戶端要調整 |
| 附件標記 | `[附加檔案: 檔名]` | `[附件：檔名]` | 無；只影響送給模型的文字 |
| 送給模型的提示詞 | 散在各模組 | 集中在 `backend/app/prompts.py` 並改寫 | 自行修改過提示詞的部署，要把修改搬到 `prompts.py`；措辭改變後模型的回答方式可能略有不同，建議用幾個常見問題確認 |
| 文件摘要的長度 | 70～150 字 | 兩三句 | 無；已存在的摘要不會重新生成 |

回退到 8.2.2 前，先刪除已經建立的 `vllm` 連線，或改成 `openai`（OpenAI 或相容的 API）並保留相同的 API 位址：8.2.2 的連線表單不認得 `vllm`，無法編輯這些連線。再換回舊版程式即可。

## 從 8.1.0 升級到 8.2.0

2026-11-07 發行，完整變更見 [CHANGELOG](../CHANGELOG.md#820---2026-11-07)。`.env` 與資料庫都沒有變更。

| 項目 | 8.1.0 | 8.2.0 | 需要的動作 |
|---|---|---|---|
| 上傳技能 | 只收 `.zip` 或單一 `SKILL.md` | 另外可以選資料夾，一次安裝其中所有技能 | 無；重新建置前端後，「上傳技能」對話框預設為選擇資料夾 |
| 技能 zip 中含冒號的路徑 | 只擋開頭的磁碟代號 | 任何一段路徑含冒號都回傳 `400` | 有這種檔名的技能要先改名再重新壓縮 |
| 反向代理的請求本文上限 | — | 資料夾上傳的本文最多約 51 MiB | 使用 `deploy/nginx.conf`（120 MiB）時不必處理；自行架設的反向代理要讓 `/api/skills/upload-folder` 至少允許 51 MiB |

回退到 8.1.0 時換回舊版程式即可。

## 從 8.0.x 升級到 8.1.0

2026-11-03 發行，適用於 8.0.0、8.0.1 與 8.0.2，完整變更見 [CHANGELOG](../CHANGELOG.md#810---2026-11-03)。不需要修改 `.env`；`mcp_servers.protocol_version` 欄位在後端啟動時自動補上。

| 項目 | 8.0.x | 8.1.0 | 需要的動作 |
|---|---|---|---|
| MCP 協定 | 以 `2025-06-18` 交握 | 以 `2026-07-28` 為主，只支援交握的舊版伺服器自動改用交握 | 無；在管理頁按「重新探索工具」後可看到協商到的版本 |
| MCP OAuth 回呼網址 | 任何網址 | 必須是 HTTPS 或 localhost | 以純 HTTP、非 localhost 網址提供 AskMiao 時，改用 HTTPS 後再按「OAuth 授權」 |
| MCP 授權伺服器中繼資料 | 沒有 `code_challenge_methods_supported` 時照常進行，`issuer` 不比對 | 必須宣告 `S256`，`issuer` 必須相符，回呼比對 `iss` | 無；授權伺服器不符合時「OAuth 授權」會回傳 `400`，請向該服務確認中繼資料 |
| 已保存的 MCP OAuth 權杖 | — | 照常使用 | 無 |

回退到 8.0.x 時換回舊版程式即可，多出的 `protocol_version` 欄位不影響舊版。

## 從 7.0.0 升級到 8.0.0

2026-11-02 發行，完整變更，以及 `.env` 不再設定模型供應商後的遷移步驟，見 [CHANGELOG](../CHANGELOG.md#800---2026-11-02)。

### `.env` 的新必填設定

| 設定 | 7.0.0 | 8.0.0 | 需要的動作 |
|---|---|---|---|
| `LOG_DIR` | 無；`app.log` 寫在 `backend/logs/`，`security.log` 寫在啟動目錄下的 `logs/` | 必填，`app.log` 與 `security.log` 的目錄，相對路徑以 `backend/` 為基準 | 在 `.env` 加上 `LOG_DIR=logs`，否則後端無法啟動 |

以 Docker 部署時，在 `deploy/.env` 加上同一行：容器內的位置是 `/app/logs`，與 `deploy/docker-compose.yml` 的 `backend_logs` volume 相同。