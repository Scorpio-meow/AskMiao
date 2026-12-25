# 部署指南

[繁體中文](deployment.md) | [English](deployment_en.md)

> 以 `deploy/` 的 Docker Compose 在一台主機（例如 VM）上執行 AskMiao，共四個容器：PostgreSQL、後端、提供前端的 nginx 與聯網搜尋用的 SearXNG。在自己電腦上開發與試用見 [README：快速開始](../README.md#快速開始)；每個設定的作用見 [設定參考](configuration.md)。

## 目錄

- [架構](#架構)
- [需求](#需求)
- [部署步驟](#部署步驟)
- [以 HTTPS 對外提供](#以-https-對外提供)
- [資料保存與備份](#資料保存與備份)
- [更新到新版本](#更新到新版本)
- [常用指令](#常用指令)

## 架構

| 服務 | 映像 | 作用 |
|---|---|---|
| `postgres` | `postgres:17.12` | 資料庫 `chatbot`，不對主機開放連接埠。volume 第一次初始化時依序執行 `backend/init.sql`（建立資料表）與 `backend/init-app-role.sh`（建立後端連線用的非超級使用者 `POSTGRES_APP_USER`） |
| `backend` | `deploy/Dockerfile.backend`（`python:3.12-slim`，安裝 CPU 版 PyTorch 與 `tzdata`） | FastAPI 後端，以 uid 1000 的 `askmiao` 帳號執行，時區為 `Asia/Taipei`（研究助理以此判斷現在的日期與時間）。等 `postgres` 健康檢查通過才啟動；第一次啟動要下載嵌入與重排模型，健康檢查（`GET /health`）最多等待 180 秒再開始計算失敗 |
| `searxng` | `searxng/searxng:2026.12.3-44427d4a8` | 後端 `web_search` 使用的 SearXNG，只提供 JSON，不對主機開放連接埠，從主機的對外 IP 連到各搜尋引擎。設定檔 `deploy/searxng/settings.yml` 以唯讀方式掛載，金鑰來自 `SEARXNG_SECRET` |
| `web` | `deploy/Dockerfile.frontend`（以 `oven/bun:1` 建置，`nginx:1.30-alpine` 提供） | 提供前端建置產物，並把 `/api/` 反向代理到 `backend:8001`。唯一對主機開放的服務，連接埠為 `WEB_PORT` |

`postgres` 與 `backend` 的時區由 `deploy/docker-compose.yml` 的 `TZ` 決定，使用者在其他時區時兩處一起改成當地的 IANA 時區名稱。

四個容器都在 compose 的 `askmiao-net` 網路（子網路 `NETWORK_SUBNET`），`web` 固定使用 `WEB_CONTAINER_IP`。nginx 的行為由 `deploy/nginx.conf` 決定：

- **請求本文**：最多 1 MiB，超過時回傳 `413`。只有 `/api/chat/send`、`/api/documents/upload`、`/api/skills/upload` 與 `/api/skills/upload-folder` 放寬到 120 MiB，而且邊收邊轉給後端，不先存在容器裡。每個路徑實際的上限由後端決定，見 [設定參考：資源上限](configuration.md#資源上限)。
- **SSE 串流**：不經緩衝，讀寫逾時 900 秒。
- **存取紀錄**：不含查詢字串，因為預覽網址帶有短效權杖。路徑最多記錄 512 個字元，User-Agent 最多 256 個字元。
- **反框架標頭**：前端頁面由 nginx 加上 `X-Frame-Options: DENY`；`/api/` 由後端送出，因為 AskMiao 要以 iframe 嵌入網頁檔的隔離預覽（`/api/chat/files/{file_id}/view`）。

每個容器的日誌最多保留 5 個 10 MB 的檔案，超過時刪除最舊的。這項設定在 `deploy/docker-compose.yml` 的 `x-logging`（`json-file` 日誌驅動程式），主機 `daemon.json` 的日誌設定對這四個容器不生效。`postgres` 只記錄錯誤的摘要，不記錄出錯的 SQL，因為 SQL 裡帶有使用者的資料。

## 需求

- Docker Engine 與 Compose v2（`docker compose` 指令）。
- 執行 `deploy/gen-env.sh` 需要 bash 與 openssl。
- 建議使用啟用 Landlock 的 Linux 核心（`cat /sys/kernel/security/lsm` 的輸出含 `landlock`），文件解析行程才有檔案隔離；沒有時仍可執行，但後端日誌會出現警告。解析行程在 x86-64 與 ARM64 的 Linux 上都不能使用網路，不需要 Landlock。
- 第一次啟動會下載約 1.2 GB 的模型到 `backend_data` volume，主機要能連上 Hugging Face。
- 模型的位址與金鑰不寫在設定檔，啟動後在介面上設定成 API 連線（見 [部署步驟](#部署步驟) 第 5 步）。

## 部署步驟

### 1. 取得原始碼

```bash
git clone https://github.com/Scorpio-meow/AskMiao.git
cd AskMiao/deploy
```

### 2. 產生 `deploy/.env`

```bash
PUBLIC_ORIGIN=https://askmiao.example.com \
WEB_PORT=127.0.0.1:8080 \
NETWORK_SUBNET=172.31.240.0/24 \
WEB_CONTAINER_IP=172.31.240.10 \
FRONT_PROXY_IP=172.31.240.1 \
BACKEND_MEMORY_LIMIT=6g \
./gen-env.sh
```

這個例子是同一台主機上另有反向代理提供 HTTPS 的情況。前方沒有反向代理、直接以 HTTP 提供時：

- `PUBLIC_ORIGIN` 用 `http://` 網址，例如 `http://192.0.2.10:8080`。
- `WEB_PORT` 只寫連接埠，例如 `8080`。
- 省略 `FRONT_PROXY_IP` 那一行。

| 變數 | 說明 |
|---|---|
| `PUBLIC_ORIGIN` | 使用者在瀏覽器開啟 AskMiao 的來源（協定、主機與連接埠）。寫入 `ALLOWED_ORIGINS` 與 `PUBLIC_URL`（啟用寄信後，信中連結使用的網址）；以 `https://` 開頭時 `COOKIE_SECURE` 設為 `true` |
| `WEB_PORT` | 主機上對應到 `web` 容器 80 埠的連接埠，例如 `8080`。寫成 `127.0.0.1:8080` 時，只有主機本身連得到 |
| `NETWORK_SUBNET` | compose 內部網路的子網路。請選不會和公司內網、VPN 或主機上其他 Docker 網路重疊的網段 |
| `WEB_CONTAINER_IP` | `web` 容器在該子網路中的固定 IP。另外寫入 `FORWARDED_ALLOW_IPS`，讓後端採信 nginx 轉送的 `X-Forwarded-For` |
| `FRONT_PROXY_IP` | 前方的反向代理連到 `web` 容器時使用的來源位址，nginx 只採信這個位址送來的 `X-Forwarded-For` 與 `X-Forwarded-Proto`。`PUBLIC_ORIGIN` 是 `https://` 時必填，填法見 [以 HTTPS 對外提供](#以-https-對外提供)。前方沒有反向代理時是空值，但 `deploy/.env` 一定要有這一行，否則 `docker compose` 拒絕啟動 |
| `BACKEND_MEMORY_LIMIT` | 後端容器的記憶體上限，超過時系統會終止容器並重新啟動。估算方式見下方 |

`BACKEND_MEMORY_LIMIT` 以後端平時的用量加上 5 GiB 的文件解析空間估算：同時解析兩個聊天附件各 1 GiB、一個管理員上傳 2 GiB，以及閒置與備用的解析行程約 1 GiB。下列情況再往上加：

- **管理員同時上傳多個檔案**：每多一個加 2 GiB。
- **匯入 OpenAPI 規格和文件解析同時進行**：加 1 GiB，這是解析規格的用量上限。
- **很多人同時附上大檔案**：加上附件本身的用量。全站同時保留在記憶體中的附件請求最多 512 MiB，連同處理時的副本，全部是文件時估計約 0.7 GiB，全部是圖片且同時送給模型時約 1.7 GiB。

`gen-env.sh` 複製 `backend/.env.example`，再在檔尾加上部署用的設定：

- `HOST=0.0.0.0`、`ENVIRONMENT=production` 與 `COOKIE_SECURE`。
- 隨機產生的 `TOOL_SECRETS_KEY`、`POSTGRES_PASSWORD`、`POSTGRES_APP_PASSWORD` 與 `SEARXNG_SECRET`。
- `POSTGRES_APP_USER=askmiao_app`、指向 `postgres:5432` 的 `DATABASE_URL`，以及指向 `searxng` 容器的 `WEB_SEARCH_ENDPOINT`。
- 上表的六個值，其中 `PUBLIC_ORIGIN` 只以 `ALLOWED_ORIGINS` 與 `PUBLIC_URL` 的名稱寫入。

檔案權限只有擁有者可讀寫；`deploy/.env` 已存在時腳本拒絕覆寫。寄信預設關閉（`EMAIL_ENABLED=false`），需要時見 [啟用寄信](#6-啟用寄信選用)。

這份檔案同時是 compose 的變數來源與後端容器的環境變數；後端用不到的 `POSTGRES_PASSWORD`、`POSTGRES_APP_USER`、`POSTGRES_APP_PASSWORD` 與 `SEARXNG_SECRET` 在後端容器中是空值。其他設定（例如 `MAX_FILE_SIZE_MB`、`ALLOW_REGISTRATION`）直接編輯 `deploy/.env`，各項說明見 [設定參考](configuration.md)。

> [!IMPORTANT]
> 請把 `deploy/.env` 與資料庫備份分開、妥善保存。`TOOL_SECRETS_KEY` 遺失或更換後，已儲存的自訂 API 工具、MCP 伺服器憑證與 API 連線金鑰都無法解密，需要重新輸入。

### 3. 建置並啟動

```bash
docker compose up -d --build
```

`web` 等 `backend` 健康檢查通過才啟動。第一次啟動下載模型需要幾分鐘，可以用 `docker compose logs -f backend` 觀察進度。

### 4. 建立第一位管理員

```bash
docker compose exec backend python scripts/create_user.py --username admin --email admin@example.com --admin
```

依提示輸入兩次密碼。範本的 `ALLOW_REGISTRATION=false` 不開放自行註冊，其他帳號同樣以這個指令建立（不加 `--admin` 就是一般使用者），或由管理員在「管理後台」新增。

### 5. 設定模型並上傳文件

以瀏覽器開啟 `PUBLIC_ORIGIN`，用管理員登入，在「管理後台 → 共用 API 連線」建立連線，再到「知識庫」上傳文件，步驟與 [README：上傳文件並開始提問](../README.md#5-上傳文件並開始提問) 相同。

### 6. 啟用寄信（選用）

要在註冊與變更電子郵件時寄信驗證，需要一台可以寄信的郵件伺服器（SMTP）。不需要時跳過這一步。

1. 編輯 `deploy/.env`，把 `EMAIL_ENABLED` 改為 `true`，並填入郵件伺服器的設定。`PUBLIC_URL` 已由 `gen-env.sh` 設為 `PUBLIC_ORIGIN`；較早產生的檔案沒有這一行，要自己加上。含有 `$` 或 `#` 的值要用單引號包住：

   ```bash
   EMAIL_ENABLED=true
   PUBLIC_URL=https://askmiao.example.com
   SMTP_HOST=smtp.example.com
   SMTP_PORT=587
   SMTP_SECURITY=starttls
   SMTP_USERNAME=askmiao@example.com
   SMTP_PASSWORD='你的 SMTP 密碼'
   EMAIL_FROM=askmiao@example.com
   ```

2. 套用設定。設定不完整時後端無法啟動，`docker compose logs backend` 會寫出原因：

   ```bash
   docker compose up -d
   ```

3. 寄一封測試信，把位址換成自己的：

   ```bash
   docker compose exec backend python scripts/send_test_email.py you@example.com
   ```

後端容器必須連得到郵件伺服器的連接埠，請確認主機與公司的防火牆允許。`SMTP_HOST` 不可填 `localhost`，在容器中它指的是容器本身。各項設定、現有帳號的處理與次數上限見 [設定參考：寄信](configuration.md#寄信)。

## 以 HTTPS 對外提供

`web` 容器只提供 HTTP。對外以 HTTPS 提供時，在主機上或前方的反向代理終結 TLS，再轉送到 `WEB_PORT`：

- **`PUBLIC_ORIGIN`**：填使用者實際開啟的 `https://` 網址，重新整理權杖的 Cookie 才會設定 `Secure`。
- **`FRONT_PROXY_IP`**：填反向代理連到 `web` 容器時使用的來源位址：
  - 代理在同一台主機上：填 `NETWORK_SUBNET` 的閘道位址，也就是網段的第一個位址（例如 `172.31.240.1`）。這時 `WEB_PORT` 必須寫成 `127.0.0.1:8080`，只讓主機本身連線，因為從主機轉進容器的連線看起來都來自閘道。
  - 代理在另一台主機上：填那台主機的 IP，並以防火牆讓 `WEB_PORT` 只接受它的連線。
- **用戶端位址與協定**：反向代理要自己填入 `X-Forwarded-For`（實際的用戶端位址）與 `X-Forwarded-Proto`（`https`），不可以沿用用戶端送來的值。速率限制與登入節流依這個用戶端位址計算。
- **主機名稱**：反向代理要以 `Host` 轉送使用者開啟的主機名稱。MCP 的 OAuth 回呼網址由協定與主機名稱組成，不含連接埠，要用到 MCP 的 OAuth 時，對外請使用 443 埠。
- **請求本文**：只對 `/api/chat/send`、`/api/documents/upload`、`/api/skills/upload` 與 `/api/skills/upload-folder` 允許 120 MiB，並在這四個路徑關閉請求緩衝；其他路徑限制為 1 MiB。
- **SSE**：關閉回應的緩衝，並把讀取逾時設為 900 秒以上，否則長時間的研究會中斷。
- **反框架標頭**：不要對所有 `/api/` 回應加上 `X-Frame-Options: DENY`，否則研究助理做的網頁無法在對話中預覽。

以同一台主機上的 nginx 為例：

```nginx
server {
    listen 443 ssl;
    server_name askmiao.example.com;
    ssl_certificate /etc/nginx/certs/askmiao.crt;
    ssl_certificate_key /etc/nginx/certs/askmiao.key;

    client_max_body_size 1m;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_buffering off;
    proxy_read_timeout 900s;
    proxy_send_timeout 900s;

    location / {
        proxy_pass http://127.0.0.1:8080;
    }

    location ~ ^/api/(chat/send|documents/upload|skills/upload|skills/upload-folder)/?$ {
        client_max_body_size 120m;
        proxy_request_buffering off;
        proxy_pass http://127.0.0.1:8080;
    }
}
```

設定後從另一台電腦開啟 AskMiao，再執行 `docker compose logs web`。存取紀錄的每一行，服務名稱（`web-1  |`）後面應該是那台電腦的位址。

如果每個人都顯示同一個位址，那就是反向代理實際使用的來源位址，把它填進 `FRONT_PROXY_IP` 後執行 `docker compose up -d`。位址沒有設定正確時，所有使用者共用速率限制與依位址的登入節流，見 [設定參考：登入失敗節流](configuration.md#登入失敗節流)。

## 資料保存與備份

| Volume | 容器內位置 | 內容 |
|---|---|---|
| `postgres_data` | `/var/lib/postgresql/data` | 使用者、對話、文件與片段（`rag_chunks`）、工具、技能與 API 連線的資料 |
| `backend_data` | `/app/data` | 上傳的原始檔、FAISS 與 BM25 索引、Agent Skills 的技能檔案（`SKILLS_DIR`）、模型快取 |
| `backend_keys` | `/app/keys` | 簽署 JWT 的 RSA 金鑰。遺失後所有人都要重新登入 |
| `backend_logs` | `/app/logs` | `app.log`、`security.log`（登入與存取的安全事件）與 `security-admin.log`（管理操作） |

備份時一併保存：

1. 資料庫：`docker compose exec postgres pg_dump -U postgres chatbot > askmiao.sql`。
2. `deploy/.env`（含 `TOOL_SECRETS_KEY` 與資料庫密碼）。
3. `backend_data` 中的上傳檔與技能檔案。FAISS 與 BM25 索引不必備份，後端啟動時會依資料庫的 `rag_chunks` 補齊（見 [文件處理與檢索：啟動時校正](retrieval.md#啟動時校正)）；模型快取可以重新下載。

`docker compose down` 會保留 volume；`docker compose down -v` 會連同所有資料一起刪除。

## 更新到新版本

1. 先閱讀 [升級指南](upgrading.md) 中從目前版本到新版本的每一節，並備份資料。
2. 更新原始碼後，在 `deploy/` 重新建置並啟動。停止後端時最多再等 5 秒，還沒完成的回答會中止，不會儲存，請在沒有人使用時更新：

   ```bash
   docker compose up -d --build
   ```

3. 新版本新增的必填設定要手動加進 `deploy/.env`（`gen-env.sh` 不會覆寫既有檔案），例如 `EMAIL_ENABLED`、8.0.0 新增的 `LOG_DIR`、9.0.0 新增的 `WEB_SEARCH_ENDPOINT` 與 `SEARXNG_SECRET`：
   - 缺少後端的必填設定時，後端無法啟動，`docker compose logs backend` 會列出欄位名稱。
   - 缺少 `deploy/docker-compose.yml` 使用的變數（例如 `BACKEND_MEMORY_LIMIT` 與 `FRONT_PROXY_IP`）時，`docker compose` 拒絕啟動並指出名稱。

後端啟動時自動補上資料表的新欄位，不需要另外執行遷移。上次沒有完成索引的文件，啟動後在背景重建索引，完成前搜尋不到。

## 常用指令

在 `deploy/` 執行：

| 指令 | 用途 |
|---|---|
| `docker compose ps` | 查看四個服務的狀態與健康檢查結果 |
| `docker compose logs -f backend` | 追蹤後端日誌 |
| `docker compose logs web` | 查看 nginx 的存取紀錄，服務名稱後面是用戶端位址 |
| `docker compose exec backend curl -s http://127.0.0.1:8001/health` | 查看後端的健康狀態。`security_log` 是 `failing` 時，安全事件寫不進日誌檔，請檢查磁碟空間與 `backend_logs` 的權限 |
| `docker compose up -d` | 修改 `deploy/.env` 後套用：重建設定有變更的容器（`restart` 不會重新讀取 `deploy/.env`） |
| `docker compose exec backend python scripts/<腳本>` | 執行維運腳本，見 [系統架構：維運腳本](architecture.md#維運腳本) |
| `docker compose down` | 停止並移除容器，保留 volume |