# AskMiao 系統架構與設計

[繁體中文](architecture.md) | [English](architecture_en.md)

> AskMiao 的整體架構：分層與模組、專案結構、啟動流程、資料模型、前端架構、部署與維運。子系統的細節見 [文件處理與檢索](retrieval.md)、[研究 Agent 與工具](agent.md)、[認證與安全設計](security-design.md)，設計取捨見 [架構決策紀錄（ADR）](adr/README.md)。

## 系統總覽

AskMiao 採前後端分離架構：

- **前端**：React 19、TypeScript 7 與 Vite 8，以 Bun 管理套件。
- **後端**：FastAPI 提供 REST API 與 SSE 串流，SQLAlchemy 連接 SQLite 或 PostgreSQL。
- **資料庫**：片段的權威資料與權杖撤銷名單。
- **本機檔案**：向量索引（FAISS）與關鍵字索引（Whoosh BM25）。
- **後端行程的記憶體**：速率限制與登入失敗計數、同時串流數、待核准的工具呼叫與統計快取，沒有 Redis 等外部依賴。

```mermaid
flowchart TB
    subgraph Client ["前端 · React 19 + TypeScript 7 + Vite 8"]
        ChatUI["聊天頁（SSE 串流、研究歷程、引用來源）"]
        DocsUI["知識庫（管理員）"]
        ToolsUI["AI 工具（管理員）"]
        AdminUI["管理後台（管理員）"]
    end

    subgraph Gateway ["中介軟體（由外而內）"]
        SecHeaders["SecurityHeadersMiddleware<br/>安全回應標頭"]
        CORS["CORSMiddleware<br/>來源白名單"]
        RateLimit["RateLimitMiddleware<br/>依 IP 速率限制（RATE_LIMIT_ENABLED 時）"]
        AccessLog["AccessLogMiddleware<br/>請求 ID 與存取日誌"]
        ErrLayer["UnhandledErrorMiddleware<br/>未攔截例外的 500"]
        BodyLimit["RequestBodyLimitMiddleware<br/>請求本文上限"]
    end

    subgraph Backend ["FastAPI 路由與服務"]
        AuthAPI["/api/auth<br/>jwt_auth.py"]
        ChatAPI["/api/chat<br/>SSE 串流"]
        DocAPI["/api/documents<br/>document_processor.py"]
        ToolAPI["/api/api-tools、/api/mcp<br/>openapi_parser.py、arazzo.py、mcp_service.py、mcp_oauth.py"]
        AdminAPI["/api/admin"]
        LlmConnAPI["/api/llm-connections、/api/admin/llm-connections、/api/admin/system-models<br/>llm_connections.py、system_models.py"]
        SkillAPI["/api/skills<br/>agent_skills.py"]
        RAG["HybridContextualRAG<br/>索引校正、寫入與檢索"]
        Agent["ResearchAgent + ResearchSession"]
        Approval["ToolApprovalBroker<br/>工具呼叫核准"]
        Registry["ResearchToolRegistry"]
        LLM["llm_client.py"]
        SSRF["ssrf_protection.py"]
        Err["error_response.py"]
    end

    subgraph Storage ["儲存"]
        DB[("SQLite / PostgreSQL")]
        FAISS["FAISS IndexIDMap2"]
        BM25["Whoosh BM25"]
        Files["data/uploads"]
        Skills["SKILLS_DIR<br/>技能檔案"]
        Mem[("行程記憶體<br/>速率與登入失敗計數、待核准項目、快取")]
    end

    Client --> SecHeaders --> CORS --> RateLimit --> AccessLog --> ErrLayer --> BodyLimit
    BodyLimit --> AuthAPI & ChatAPI & DocAPI & ToolAPI & AdminAPI & LlmConnAPI & SkillAPI
    ChatAPI --> Agent --> Registry
    Agent --> Approval
    ChatAPI --> Approval
    Agent --> LLM
    DocAPI --> LLM
    LLM --> SSRF
    Registry --> RAG
    Registry --> SSRF
    Registry --> Skills
    ToolAPI --> SSRF
    LlmConnAPI --> SSRF
    DocAPI --> RAG
    AdminAPI --> RAG
    RAG --> FAISS & BM25
    RAG --> DB
    DocAPI --> Files
    AuthAPI --> DB
    AuthAPI --> Mem
    ToolAPI --> DB
    LlmConnAPI --> DB
    SkillAPI --> DB
    SkillAPI --> Skills
    ChatAPI -.-> Err
    ToolAPI -.-> Err
```

| 層 | 主要模組 | 職責 |
|---|---|---|
| 路由 | `app/api/*.py` | 請求驗證、權限檢查、回應格式 |
| 核心 | `app/core/*.py` | 設定、認證與登入節流、LLM 呼叫、SSRF、工具憑證加密、錯誤代碼、日誌遮蔽 |
| RAG | `app/rag/` | 片段儲存、索引、混合檢索、研究 Agent 與工具 |
| 服務 | `app/services/` | 對話持久化、文件擷取與摘要、OpenAPI 與 Arazzo 解析、MCP 用戶端與遠端 OAuth、LLM API 連線與系統模型（`llm_connections.py`、`system_models.py`）、Agent Skills（`agent_skills.py`） |
| 背景任務 | `app/tasks/uploads_watcher.py` | 定期檢查上傳檔是否遺失（只記警告） |

## 專案結構

```text
AskMiao/
├── backend/                            # FastAPI 後端
│   ├── main.py                         # 進入點（python main.py）
│   ├── app/
│   │   ├── __init__.py                 # 後端版本號 __version__
│   │   ├── middleware.py               # 依序掛上中介軟體
│   │   ├── prompts.py                  # 送給模型的提示詞與工具說明
│   │   ├── api/                        # 路由：auth、chat、documents、api_tools、mcp、skills、llm_connections、admin
│   │   ├── core/                       # 設定、認證、安全與 LLM 呼叫層
│   │   │   ├── config.py               # Settings：所有環境變數與驗證規則
│   │   │   ├── lifespan.py             # 啟動與關閉流程：建表、初始化 RAG、背景工作
│   │   │   ├── rag_manager.py          # 持有 RAG 系統的單一實例
│   │   │   ├── llm_client.py           # 十家供應商的統一呼叫層（工具呼叫、串流）
│   │   │   ├── jwt_auth.py             # RSA JWT、Argon2 密碼雜湊、密碼規則、撤銷名單檢查
│   │   │   ├── common_passwords.txt    # 註冊與改密碼時拒絕的常見密碼（來源見 common_passwords_NOTICE.md）
│   │   │   ├── rsa_keys.py             # JWT 用 RSA 金鑰的產生與載入
│   │   │   ├── token_revocation.py     # 權杖與工作階段的撤銷名單（revoked_tokens 資料表）
│   │   │   ├── user_context.py         # FastAPI 相依項：回傳目前登入使用者的 ID
│   │   │   ├── login_throttle.py       # 登入失敗節流（依帳號與來源位址）與註冊、改電子郵件、寄信的次數上限
│   │   │   ├── email_links.py          # 驗證電子郵件的連結：簽章與驗證
│   │   │   ├── security.py             # 安全回應標頭與依 IP 的速率限制
│   │   │   ├── body_limit.py           # 請求本文的大小、占用記憶體與傳送時間上限
│   │   │   ├── access_log.py           # 請求 ID 與存取日誌
│   │   │   ├── request_context.py      # 目前請求的 ID 與使用者，供日誌、錯誤代碼與選用解析行程使用
│   │   │   ├── ssrf_protection.py      # 出站網址驗證、逐跳 SSRF 檢查與連線 IP 固定
│   │   │   ├── tool_secrets.py         # 工具憑證加密與管理 API 遮蔽
│   │   │   ├── tool_names.py           # 內建工具的名稱與自訂 API 工具不能使用的保留名稱
│   │   │   ├── limits.py               # 資源上限常數
│   │   │   ├── personal_data.py        # 找出搜尋字串裡的身分證字號、電話、信箱與卡號
│   │   │   ├── landlock.py             # 以 Linux Landlock 限制行程能存取的檔案與網路
│   │   │   ├── seccomp.py              # 以 seccomp 禁止行程建立 socket 或存取其他行程
│   │   │   ├── script_sandbox.py       # 限制技能腳本能存取的檔案與網路後再執行
│   │   │   ├── error_response.py       # 對外錯誤代碼
│   │   │   ├── security_logging.py     # 日誌雙層遮蔽、控制字元跳脫與堆疊前綴
│   │   │   ├── untrusted_text.py       # 交給模型前處理不可信內容：隱藏字元、偽造標記與角色符號
│   │   │   ├── personal_llm_transport.py # 使用者個人 LLM 連線的回應大小與時間上限
│   │   │   ├── audit.py                # 安全事件比對實際變更的欄位（憑證欄位解密後比較）
│   │   │   ├── cache.py                # 行程內快取
│   │   │   ├── html_text.py            # HTML 轉純文字與標題擷取
│   │   │   ├── safe_yaml.py            # 嚴格的 YAML 載入器（不接受別名）
│   │   │   └── domain_profile.py       # 領域設定檔載入與驗證
│   │   ├── models/                     # SQLAlchemy 資料表與 Pydantic 請求模型
│   │   ├── schemas/、crud/             # 認證的請求模型與帳號的資料庫操作
│   │   ├── rag/                        # 檢索與 Agentic RAG 核心
│   │   │   ├── contextual_rag.py       # HybridContextualRAG：索引校正、寫入與檢索的門面
│   │   │   ├── agent.py                # ResearchAgent：ReAct 工具迴圈與串流事件
│   │   │   ├── agent_mode.py           # 代理模式：計畫、提問與子代理
│   │   │   ├── research_session.py     # 單次提問的引用編號、網址來源限制與不可信資料包裝
│   │   │   ├── tools.py                # 內建工具與自訂 API、MCP 工具的註冊與執行
│   │   │   ├── file_tools.py           # 對話檔案工具：建立、讀取、修改與刪除
│   │   │   ├── web_pages.py            # 網頁讀取與相關段落
│   │   │   ├── image_zoom.py           # 放大使用者附上的圖片
│   │   │   ├── tool_approval.py        # 有副作用工具的對話內核准
│   │   │   ├── pipeline.py             # 切塊與 Agent 串流管線
│   │   │   ├── types.py                # 片段的型別與檢索文字（檔名、章節與內容）
│   │   │   ├── dates.py                # 比對同一天的西元與民國年寫法
│   │   │   ├── tokenizers.py           # jieba 斷詞與斷詞簽章
│   │   │   ├── evaluator.py            # 檢索評估（hit@k、MRR、反例拒絕率）
│   │   │   ├── answer_evaluator.py     # 答案層級評估
│   │   │   ├── question_generator.py   # 從知識庫片段出檢索評估的題目
│   │   │   ├── agent_evaluator.py      # 代理模式評估：題組、檢查與評分
│   │   │   ├── indices/                # chunk_store（rag_chunks）、vector_store（FAISS）、bm25_store
│   │   │   └── retrievers/hybrid.py    # RRF 融合、精確比對、重排與相關性門檻
│   │   ├── services/
│   │   │   ├── chat_service.py         # 對話與訊息的儲存
│   │   │   ├── chat_generations.py     # 正在產生的回答：事件紀錄、接回串流與停止
│   │   │   ├── agent_instructions.py   # 組織與個人的長期指示
│   │   │   ├── document_processor.py   # 文件擷取與 AI 摘要（PDF 擷取在 pdf_service.py）
│   │   │   ├── parse_sandbox.py        # 在限時、限記憶體、限制檔案存取的獨立行程中解析文件與 OpenAPI 規格，處理過檔案的行程不給其他使用者用
│   │   │   ├── sections.py             # Markdown 標題與法規編、章、節、條的章節路徑
│   │   │   ├── structured_data/        # JSON、YAML、CSV、XLSX 解析成結構化記錄
│   │   │   ├── image_files.py          # 圖片格式與尺寸檢查、轉 PNG（OCR 與預覽共用）
│   │   │   ├── document_removal.py     # 刪除文件的資料列、上傳檔、片段與向量
│   │   │   ├── conversation_files.py   # 對話檔案的儲存與配額
│   │   │   ├── file_builders.py        # 建立與修改 Word、Excel、PowerPoint、PDF 等檔案
│   │   │   ├── file_preview.py         # 檔案預覽與結構檢查
│   │   │   ├── web_page_check.py       # 找出網頁檔中預覽擋下的功能
│   │   │   ├── slide_text.py           # 投影片的字級與文字是否放得下
│   │   │   ├── openapi_*.py、jsonpath.py、arazzo.py  # OpenAPI、Overlay、Arazzo 解析
│   │   │   ├── spec_budget.py、linear_regex.py  # 解析規格時的工作量上限、線性時間的正規表示式比對
│   │   │   ├── api_tool_request.py     # 自訂 API 工具的參數序列化
│   │   │   ├── oauth_client.py         # OAuth2 client credentials
│   │   │   ├── mcp_service.py、mcp_tools.py、mcp_oauth.py  # MCP 用戶端、工具轉換與 OAuth
│   │   │   ├── external_tool_definitions.py  # 外部工具交給模型的定義與選項代號
│   │   │   ├── mcp_tool_search.py      # 搜尋沒有直接列給模型的 MCP 工具
│   │   │   ├── agent_skills.py         # Agent Skills 的安裝、載入與腳本執行
│   │   │   ├── mailer.py               # 寄信：信件內容、等待佇列與 SMTP 寄送
│   │   │   └── llm_connections.py、system_models.py  # API 連線與系統模型
│   │   └── tasks/uploads_watcher.py    # 上傳檔遺失監看（只記警告）
│   ├── config/domain_profile.json      # 領域設定檔
│   ├── eval/                           # 檢索、答案與代理評估的題組、內建基準語料（corpus/）
│   ├── scripts/                        # 維運腳本，見下方「維運腳本」
│   ├── tests/                          # pytest 測試
│   ├── docker-compose.yml              # 選用的 PostgreSQL 17（本機 127.0.0.1:7690）
│   ├── init.sql                        # PostgreSQL 初始化結構
│   ├── init-app-role.sh                # PostgreSQL 後端連線帳號（非超級使用者）
│   ├── init_db.py                      # 舊版 PostgreSQL 資料庫的相容補丁
│   ├── requirements.in                 # 直接依賴；新增或升級套件時修改這個檔案
│   ├── requirements.txt                # 由 requirements.in 產生，鎖定版本與雜湊
│   └── .env.example                    # 後端設定範本
├── frontend/                           # React 19 + TypeScript + Vite 8
│   ├── src/
│   │   ├── pages/                      # Chat/、AiTools/、Admin/、Documents、AdminDashboard、登入、註冊、確認電子郵件、個人資料
│   │   ├── components/                 # Layout、路由守衛、FilePreviewPanel、InstructionsCard/、LlmConnections/ 與 ui/ 元件庫
│   │   ├── hooks/                      # useChat（串流與停止）、useAuth、useDocuments、useLlmProviders 等
│   │   ├── services/                   # api.ts（Axios 與權杖更新）、authService.ts、sse.ts（SSE 解析器）
│   │   ├── utils/                      # 推理程度、網路狀態、下載、剪貼簿等工具函式
│   │   ├── contexts/ThemeContext.tsx   # 淺色／深色／跟隨系統
│   │   ├── config/brand.ts             # 產品名稱與品牌設定
│   │   └── styles/                     # 設計 token 與 reset
│   ├── vite.config.js                  # 開發伺服器代理與建置時寫入的 CSP
│   ├── package.json                    # 前端版本號與指令
│   ├── bun.lock、bunfig.toml           # 鎖定的前端相依套件（frozenLockfile）
│   └── .env.example
├── deploy/
│   ├── docker-compose.yml              # PostgreSQL、後端、nginx 前端與 SearXNG
│   ├── Dockerfile.backend、Dockerfile.frontend  # 兩個映像
│   ├── nginx.conf                      # 提供前端並反向代理 /api
│   ├── nginx-front-proxy.sh            # nginx 啟動時依 FRONT_PROXY_IP 決定信任哪個前方代理
│   ├── searxng/settings.yml            # SearXNG 設定（只回 JSON、限定搜尋引擎）
│   ├── gen-env.sh                      # 產生 deploy/.env 與隨機密碼
│   └── filter_requirements.py          # 建置映像時移除只有 GPU 或測試才需要的套件
├── site/                               # GitHub Pages 介紹頁（純靜態）
├── examples/skills/                    # 可以直接上傳的技能範例
├── docs/
│   ├── api.md、api/                    # API 參考與各路徑的端點文件
│   ├── architecture.md                 # 系統架構（本文件）
│   ├── retrieval.md                    # 文件處理與檢索
│   ├── agent.md                        # 研究 Agent 與工具
│   ├── security-design.md              # 認證與安全設計
│   ├── configuration.md                # 設定參考
│   ├── deployment.md                   # 部署指南（Docker Compose）
│   ├── troubleshooting.md              # 疑難排解
│   ├── upgrading.md、upgrading-legacy.md  # 升級指南（8.0.0 以後、更早的版本）
│   └── adr/                            # 架構決策紀錄
├── .github/
│   ├── workflows/ci.yml                # 後端測試、前端檢查與建置、Docker 映像建置與容器檢查
│   ├── workflows/release.yml           # 推送 vX.Y.Z 標籤後先跑 CI，通過才建立 GitHub Release
│   ├── workflows/deploy-pages.yml      # 把 site/ 部署到 GitHub Pages
│   ├── scripts/                        # release_notes.py（從 CHANGELOG 取發行說明）、stamp_site.py（介紹頁蓋上版本資訊，影片觀看頁產生影片結構化資料）、check_containers.sh 與 check_parsing.py（CI 檢查容器權限與解析隔離）
│   └── ISSUE_TEMPLATE/ 等              # Issue 範本、PR 範本、貢獻指南、安全政策、行為準則、無障礙聲明
├── llms.txt                            # 給 AI Agent 的專案導覽
├── CHANGELOG.md                        # 版本變更紀錄
├── README.md
└── LICENSE
```

每份文件都有 `_en` 結尾的英文版。

## 啟動流程

```mermaid
sequenceDiagram
    autonumber
    participant Main as python main.py
    participant Cfg as Settings
    participant Imp as 模組匯入
    participant Life as lifespan
    participant RAG as HybridContextualRAG

    Main->>Cfg: 讀取 backend/.env 與環境變數
    Cfg->>Cfg: 驗證必填設定、數值範圍、寄信設定與 TOOL_SECRETS_KEY 格式，解析相對路徑
    Cfg->>Cfg: 寫出 HF_* 環境變數（載入模型前）
    Main->>Imp: 匯入路由
    Imp->>Imp: 驗證領域設定檔、載入或產生 RSA 金鑰
    Main->>Main: 設定日誌、註冊中介軟體與路由（ENABLE_API_DOCS=true 時才提供 /docs）
    Main->>Life: uvicorn 依 HOST、PORT、RELOAD 啟動
    Life->>Life: 建立資料表（create_all），補上缺少的欄位與索引並加密明文的工具憑證（upgrade_schema）
    Life->>Life: 刪除 SKILLS_DIR 中上次未完成的技能暫存目錄（cleanup_staging_directories）
    Life->>Life: 刪除未完成索引的文件留下的片段（remove_unfinished_chunks）
    Life->>RAG: 初始化
    RAG->>RAG: 設定 jieba 詞典並計算斷詞簽章
    RAG->>RAG: 載入嵌入模型與 FAISS（舊格式改名 .legacy.bak，維度不符改名 .mismatch.bak）
    RAG->>RAG: 載入 BM25 與重排模型（重排模型失敗即中止啟動）
    RAG->>RAG: 依 rag_chunks 校正 FAISS 與 BM25
    Life->>Life: 啟動上傳檔監看與安全事件彙總的背景工作
    Life->>RAG: 開始接受連線後，在背景補建未完成索引的文件（index_unprocessed_documents，PDF 可能呼叫 OCR 系統模型）
```

後端不等背景補建完成就開始提供服務，補建中的文件在完成前查不到。補建時服務連續中斷 3 次（`MAX_STARTUP_INDEX_ATTEMPTS`）的文件不再自動重試，處理方式見 [文件處理與檢索：啟動時校正](retrieval.md#啟動時校正)。

關閉時，進行中的請求最多再等 5 秒（`SHUTDOWN_GRACE_SECONDS`），接著取消背景補建、停止正在產生的回答與上傳檔監看，並寫出尚未寫出的安全事件彙總。

啟動失敗的常見原因：

| 階段 | 失敗原因 | 訊息 |
|---|---|---|
| 設定驗證 | 缺少必填設定、數值超出範圍、`WEB_FETCH_ALLOWED_DOMAINS` 格式錯誤、`EMAIL_ENABLED=true` 但寄信設定不完整、`TOOL_SECRETS_KEY` 不是有效的 Fernet 金鑰（例如仍是範本值） | `Field required`、`Input should be ...`、網域格式說明、`EMAIL_ENABLED=true 時必須設定 ...` 或 `TOOL_SECRETS_KEY 必須是 Fernet 金鑰` |
| 領域設定檔 | 檔案不存在或格式不符 | `找不到 DOMAIN_PROFILE_PATH 指定的領域設定檔`、`領域設定檔 ... 格式錯誤` |
| RSA 金鑰 | `backend/keys/` 的金鑰無法載入或產生（任何 `ENVIRONMENT`） | 匯入 `jwt_auth.py` 時的金鑰讀取或寫入例外 |
| jieba 詞典 | `JIEBA_DICTIONARY` 指向不存在的檔案 | `找不到 JIEBA_DICTIONARY 指定的詞典檔` |
| 模型 | 嵌入或重排模型無法載入 | `無法載入嵌入模型`、`無法載入重排模型` |
| FAISS | 索引檔損毀或被占用 | `向量索引載入失敗`（原檔保留，移出後重啟即可依資料庫重建） |

## 資料模型

```mermaid
erDiagram
    users ||--o{ conversations : "擁有"
    conversations ||--o{ messages : "包含"
    conversations ||--o{ conversation_files : "存放"
    users ||--o{ documents : "上傳"
    documents ||--o{ rag_chunks : "切成"
    users ||--o{ llm_connections : "擁有（個人連線）"
    llm_connections ||--o{ system_models : "提供"
    users ||--o| agent_instructions : "個人指示"

    users {
        int id PK
        string username UK
        string email UK
        string hashed_password "Argon2"
        bool is_active
        bool is_admin
        string role
        datetime created_at
        datetime last_login
        datetime tokens_valid_after "早於此時刻簽發的權杖無效"
        datetime email_verified_at "驗證電子郵件的時間，空值為未驗證"
    }
    revoked_tokens {
        string token_hash PK "權杖或工作階段的 SHA-256"
        datetime revoked_at "撤銷時間"
        datetime expires_at "到期後刪除"
    }
    conversations {
        int id PK
        int user_id FK
        string title
        datetime created_at
        datetime updated_at
    }
    messages {
        int id PK
        int conversation_id FK
        text content
        bool is_user
        text context_used "JSON：來源與研究歷程或附件"
        string model_name
        datetime created_at
    }
    documents {
        int id PK
        string filename
        text content "擷取出的完整文字"
        string file_type
        text description "AI 摘要"
        int uploaded_by FK
        bool is_processed
        int index_attempts "啟動時補建連續中斷的次數"
        datetime created_at
    }
    rag_chunks {
        int id PK "chunk_id"
        int document_id FK
        int chunk_index
        text content
        text chunk_metadata "JSON"
        datetime created_at
    }
    custom_api_tools {
        int id PK
        string name UK
        string method
        string url
        text headers "加密 JSON"
        text auth_config "加密 JSON"
        text parameters_schema "JSON"
        text param_locations "JSON"
        string body_content_type
        bool is_enabled
        bool requires_approval
    }
    mcp_servers {
        int id PK
        string name UK
        string transport_type
        string command
        text env_vars "加密 JSON"
        string url
        text headers "加密 JSON"
        text discovered_tools "JSON 工具快取"
        text discovered_resources "JSON resources 快取"
        text discovered_prompts "JSON prompts 快取"
        string protocol_version "協商到的 MCP 版本"
        text oauth_config "加密 JSON"
        text oauth_tokens "加密 JSON"
        string status
        bool is_enabled
        bool requires_approval
    }
    agent_skills {
        int id PK
        string name UK
        text description
        text allowed_tools
        bool is_enabled
        bool allow_scripts
        bool preapprove_tools
        text allowed_user_ids "JSON，空值為所有人"
    }
    llm_connections {
        int id PK
        string name
        string provider
        string api_base
        text api_key "加密 JSON"
        text models "JSON"
        int max_output_tokens
        bool omit_reasoning_effort
        int owner_id FK "空值為共用連線"
        text allowed_user_ids "JSON，共用連線的使用者"
    }
    agent_instructions {
        int id PK
        int user_id FK "空白為組織指示"
        text content
    }
    system_models {
        string purpose PK "document_summary、pdf_ocr"
        int connection_id FK
        string model_name
        string reasoning_effort
    }
    conversation_files {
        int id PK
        int conversation_id FK
        int user_id FK
        string filename
        string media_type
        int size_bytes
        bytes data "延遲載入"
        string origin "user、assistant"
        int parent_id "修改來源"
        int root_id "同一系列的第一版"
        int version
        datetime created_at
    }
```

- **`rag_chunks` 是片段的權威來源**：`id` 就是 chunk_id，FAISS 與 BM25 都以它為鍵。
- **`rag_chunks.chunk_metadata`**：
  - 所有片段都有 `source`、`document_id`、`chunk_index`、`original_filename`、`content_type`；章節標題底下的片段另有 `section`，逐頁切塊的 PDF 另有 `page`，Q&A 片段另有 `question`。
  - 結構化記錄另有 `record_index`、`part`、`part_count`，以及視來源而定的 `label`、`links`、`group`、`sheet`、`row`，見 [文件處理與檢索：結構化資料](retrieval.md#結構化資料)。
- **`messages.context_used`**：`/api/chat` 的回應只提供解析後的欄位，`context_used` 固定為 `null`。
  - 助理訊息存 `sources`、`sources_detail`、`research_trace`、`plan`、`files`（這次回答建立、修改、刪除的對話檔案）、`truncated`、`incomplete` 與 `error_id`。
  - 使用者訊息存 `attachments`。圖片附件保留 base64 的 `data_url`；其他附件的原始檔存成對話檔案，這裡只留 `file_id`。附件抽出的文字最多 50,000 字元存入該附件的 `content`，供之後的提問帶入前文。
- **`conversation_files`**：對話中的檔案。使用者上傳的文件類附件為 `origin=user`，研究助理建立或修改的檔案為 `origin=assistant`。
  - 內容存在 `data` 欄位，只在下載或讀取時載入。
  - 修改時另存新版本：`parent_id` 指向修改來源，`root_id` 指向同一系列的第一版，`version` 依系列遞增。
  - 刪除對話（含管理員刪除對話或使用者）時一併刪除，格式與單檔上限見 [對話檔案](agent.md#對話檔案)。
  - 每位使用者的訊息（含 `context_used`）與對話檔案合計上限 200 MiB，見 [串流與儲存](agent.md#串流與儲存)。
- **`requires_approval`**：自訂 API 工具與 MCP 伺服器的呼叫前核准旗標，見 [研究 Agent 與工具：外部工具與 MCP](agent.md#外部工具與-mcp)。
- **`users.tokens_valid_after`**：簽發時間早於此時刻的存取與重新整理權杖無效。建立帳號時等於 `created_at`，變更密碼或管理員重設密碼時更新為當下。權杖中 `epoch` 的比對見 [認證與安全設計：認證與授權](security-design.md#認證與授權)。
- **工具憑證欄位**：`custom_api_tools` 的 `headers`、`auth_config` 與 `mcp_servers` 的 `env_vars`、`headers`、`oauth_config`、`oauth_tokens` 以 `TOOL_SECRETS_KEY`（Fernet）加密存放，內容以 `fernet:` 開頭；LLM API 連線的金鑰（`llm_connections.api_key`）用同一把金鑰加密。
- **`llm_connections`**：`owner_id` 有值時是該使用者的個人連線，空值時是管理員建立的共用連線。`allowed_user_ids` 限定可使用共用連線的帳號，空值為所有人。
- **`system_models`**：為文件摘要（`document_summary`）與 PDF OCR（`pdf_ocr`）各指定一條共用連線中的模型與思考程度。
- **`agent_skills`**：只存技能的中繼資料與設定，檔案在 `SKILLS_DIR`，資料庫沒有副本。

資料庫以外的檔案：

| 位置 | 內容 |
|---|---|
| `backend/data/` | `faiss_index.bin`、`index_metadata.json`、`bm25_index/`、`uploads/`、`jieba_cache/`；設定 `RERANKER_OPENVINO_DEVICE` 時另有重排模型的編譯快取 `openvino_cache/` |
| `SKILLS_DIR` | Agent Skills 的檔案，範本值 `data/skills` |
| `backend/keys/` | JWT 金鑰對 |
| `backend/mcp_filesystem_sandbox/` | 檔案系統 MCP 範本的根目錄 |
| `backend/logs/` | 日誌，位置由 `LOG_DIR` 決定 |

後端每次啟動時以 SQLAlchemy `create_all` 建立資料表，再由 `upgrade_schema()` 依序更新既有的資料庫：

1. **補欄位**：補上後來新增的欄位並回填，見下表。`users.tokens_valid_after` 與兩個 `requires_approval` 為空的資料列（例如回退到舊版期間建立的）每次啟動都依相同規則補值。
2. **不分大小寫的唯一索引**：建立 `uq_users_username_lower` 與 `uq_users_email_lower`。已有只差大小寫的帳號時略過該欄，並在警告中列出帳號 id，改名後重新啟動即可建立。
3. **清除連線**：刪除擁有者帳號已不存在的個人 LLM API 連線。
4. **加密憑證**：把仍以明文存放的工具憑證改為加密；無法解析為 JSON 的值會清空並記下警告。

| 後來新增的欄位 | 回填的值 |
|---|---|
| `custom_api_tools.requires_approval` | `GET`、`HEAD`、`OPTIONS` 為 `false`，其他方法為 `true` |
| `mcp_servers.requires_approval` | `true` |
| `custom_api_tools.body_content_type` | `application/json` |
| `agent_skills` 的 `allow_scripts`、`preapprove_tools` | `false` |
| `system_models.reasoning_effort` | `none` |
| `users.tokens_valid_after` | 該帳號的 `created_at` |
| `documents.index_attempts` | `0` |
| `custom_api_tools` 的 `param_styles`、`workflow_definition`，`mcp_servers` 的 `discovered_resources`、`discovered_prompts`、`protocol_version`、`oauth_config`、`oauth_tokens`，`agent_skills.allowed_user_ids`、`users.email_verified_at`、`revoked_tokens.revoked_at` | 留空 |

新建立的 SQLite 資料庫中，`users`、`conversations`、`messages`、`conversation_files`、`documents`、`rag_chunks`、`llm_connections` 與 `agent_instructions` 使用 `AUTOINCREMENT`，刪除後的 id 不會被新資料重用。

## 前端架構

| 路由 | 頁面 | 權限 |
|---|---|---|
| `/login` | 登入 | 未登入（已登入時導向原本要去的頁面，沒有時為首頁） |
| `/register` | 註冊；未開放自行註冊時只顯示說明，啟用寄信時先驗證電子郵件，再從信中的連結設定使用者名稱與密碼 | 未登入（已登入時導向首頁；從註冊連結開啟時先詢問是否登出） |
| `/verify-email` | 開啟信中的連結後，確認目前帳號要使用的電子郵件；沒登入時先到登入頁，登入後再回來 | 開啟不需登入，確認時需要 |
| `/` | 導向 `/chat` | — |
| `/chat` | 聊天 | 登入 |
| `/profile` | 個人資料、變更電子郵件與寄驗證信、改密碼與個人 API 連線（另列出可用的共用連線） | 登入 |
| `/documents` | 知識庫 | 管理員 |
| `/tools` | AI 工具：自訂 API 工具、MCP 伺服器與 Agent Skills | 管理員 |
| `/admin` | 管理後台：統計、使用者、共用 API 連線與系統模型 | 管理員 |

- **路由守衛**：`PrivateRoute` 未登入時導向登入頁；`AdminRoute` 對非管理員顯示「沒有權限」頁面；`PublicRoute` 讓已登入者離開登入頁；註冊頁與確認電子郵件的頁面自行判斷登入狀態。
- **頁面載入與錯誤**：頁面以 `React.lazy` 延遲載入。頁面發生錯誤時顯示可重新載入的說明（`PageError`）；檔案預覽與回答的內容出錯時只取代那一塊（`ErrorBoundary`）。
- **API 用戶端**（`services/api.ts`）：Axios 實例自動附上存取權杖，聊天送出的 `fetch` 共用同一套換發。
  - 權杖剩不到 5 分鐘或已過期時先換發；收到 `401` 時換發後重試一次。登入、註冊與換發端點本身的 `401` 不觸發換發。
  - 同一時間只送一個換發請求，因為重新整理權杖只能用一次；同一個瀏覽器的其他分頁已經換發時，直接改用新的權杖。
  - 換發收到 `401` 時才登出，`429`、`5xx` 與網路錯誤保留登入狀態。
  - 請求失敗時，主控台只記錄狀態碼與錯誤訊息（`utils/secureLogger.ts`），不記錄帶有密碼、API 金鑰與存取權杖的 axios 錯誤物件。
- **登入狀態**：
  - 登入頁依 `GET /api/auth/registration` 決定是否顯示註冊入口，查詢失敗時視為未開放。
  - 變更密碼成功後清除登入狀態並導回登入頁。任一分頁登出、改用其他帳號或變更密碼時，同一個瀏覽器的其他分頁也清除登入狀態並回到登入頁。
  - 換發遭拒而結束登入時，前端同樣呼叫登出端點撤銷工作階段；無法向伺服器確認登出時，登入頁提示登入憑證可能仍然有效。
- **信中的連結**（`hooks/useEmailLinkToken.ts`）：註冊與確認電子郵件的權杖放在網址的片段（`#token=…`）。頁面讀出後立刻從網址清掉，存在這個分頁的 `sessionStorage`，用完或失效時刪除。確認電子郵件要按下按鈕才送出，只開啟連結不會生效。
- **SSE**（`services/sse.ts`、`services/chatSession.ts`、`hooks/useChat.ts`）：以 `fetch` 讀取串流並依規格解析事件，能處理跨讀取切段、CRLF 與多行資料。
  - 進行中的回答狀態放在頁面之外的 `chatSession`，切換對話或換頁時串流不中斷。
  - 支援停止產生（呼叫停止 API，不是中斷連線）、原地重新產生，以及重新整理或斷線後接回還在後端產生的回答，見 [串流與儲存](agent.md#串流與儲存)。
  - 送出失敗且回應是 `422` 欄位驗證錯誤時，顯示每一項的說明（例如附件過大）。
- **工具核准卡片**（`pages/Chat/ToolApprovalCard`）：收到 `approval_required` 時在該則回答中顯示，收到 `approval_resolved` 或停止串流時收起。
  - 工具名稱、實際送出的位置（`target`）與每個參數都不放在需要捲動的區域，其中的控制字元與格式字元（雙向文字控制、零寬字元、Unicode 標籤字元等）以 `⟦U+…⟧` 標示。
  - 核准流程見 [工具呼叫核准](agent.md#工具呼叫核准)，「這次提問都允許」的範圍見 [核准 API](api/chat.md#post-apichatapprovalsapproval_id)。
- **核准設定**：「AI 工具」頁的自訂 API 工具表單有「AI 呼叫前需使用者在對話中確認」，依 HTTP 方法預設勾選；MCP 伺服器表單有「AI 呼叫此伺服器的工具前需使用者在對話中確認」。
- **Markdown 渲染**（`pages/Chat/MarkdownContent.tsx`、`markdownTree.ts`、`markdownBackground.ts`）：
  - 解析成本高的內容交給 Web Worker（`markdownWorker.ts`），畫面不會停住；完成前先顯示純文字或上一次的結果。
  - 超過 10 秒、巢狀超過 200 層或結果過大時以純文字顯示。
  - 背景解析的程式沒有載入時（例如系統剛更新過），提示使用者重新整理頁面。
- **管理表單**：編輯使用者、API 連線、MCP 伺服器與自訂 API 工具時只送出改過的欄位（`utils/changedFields.js`），兩位管理員同時改不同的欄位不會互相蓋掉。儲存共用連線、技能與使用者的使用名單前先讀取目前的名單，和開啟時不同就不儲存，請管理員重新開啟（`services/accessUpdates.ts`）。
- **外觀**：`ThemeContext` 提供淺色、深色與跟隨系統，設定存在 `localStorage` 的 `askmiao_theme_mode`；`index.html` 的內嵌腳本在第一次繪製前套用，避免閃白。
- **元件庫**（`components/ui/`）：Dialog、Menu、Tooltip、Snackbar 等以原生 `<dialog>` 與 ARIA 規範實作，支援鍵盤操作與焦點管理；設計 token 集中在 `styles/tokens.css`。
- **模型清單**：聊天頁每次載入時呼叫 `GET /api/chat/models` 取得可用的連線與模型，不做快取；`localStorage` 只記住選擇的連線與模型（`askmiao_selected_model`）與思考程度（`askmiao_reasoning_effort`）。
- **時間**：後端以 UTC 存放時間，回傳的字串不帶時區；前端經 `utils/serverDate.ts` 的 `parseServerDate()` 以 UTC 解讀，再依瀏覽器時區顯示。

## 部署與維運

- **單一行程**：速率限制與登入失敗計數、寄信的計數與等待寄出的信、正在產生的回答、對話的佔用與每位使用者的名額、待核准的工具呼叫與統計快取都存在後端行程的記憶體中。
  - 以多個 worker 或多台主機部署時不共享這些狀態，登入節流在每個行程各自計數。
  - 重啟後登入失敗計數清空，還沒寄出的信遺失。
- **對外提供**：以 `bun run build` 建置前端，由正式的網頁伺服器提供 `frontend/build/`、送出反框架標頭並反向代理 `/api`；Vite 開發與預覽伺服器只監聽 `localhost`。後端以 `python main.py` 啟動時監聽 `HOST`（範本為 `127.0.0.1`），只有容器或其他主機上的反向代理需要連入時才改為 `0.0.0.0`。以 HTTPS 提供服務時 `COOKIE_SECURE` 必須為 `true`。
- **反向代理後的用戶端 IP**：以 `FORWARDED_ALLOW_IPS` 指定後端信任的代理，Docker Compose 部署的前面另有代理時改用 `FRONT_PROXY_IP`。設定後，速率限制與依位址的登入節流才以真實用戶端 IP 計算；代理必須覆寫 `X-Forwarded-For`，見 [設定參考：網路存取控制](configuration.md#網路存取控制)。
- **Docker Compose 部署**：以 `deploy/` 的 Docker Compose 在一台主機上執行 PostgreSQL、後端與 nginx，見 [部署指南](deployment.md)。
- **PostgreSQL 容器**：`backend/docker-compose.yml` 只綁定 `127.0.0.1:7690`，後端以非超級使用者連線。必填的 `POSTGRES_*` 設定、初始化順序與既有 volume 要補跑的指令見 [設定參考：PostgreSQL 非超級使用者帳號](configuration.md#postgresql-非超級使用者帳號)。
- **資料與備份**：
  - 備份資料庫、`backend/data/`（索引、上傳檔、模型快取）與 `SKILLS_DIR`（技能檔案；範本值 `data/skills` 在 `backend/data/` 內）。索引可由資料庫重建，上傳原檔用來重新擷取文字。
  - `backend/keys/` 遺失時產生新金鑰，所有既有權杖失效；目錄無法寫入或金鑰損毀時後端無法啟動。
  - `TOOL_SECRETS_KEY` 遺失或更換時，資料庫中已加密的工具憑證與 LLM API 連線金鑰無法解密，需要重新輸入。
- **日誌**：應用程式日誌寫入 `LOG_DIR/app.log`，管理操作的安全事件寫入 `LOG_DIR/security-admin.log`，其他安全事件寫入 `LOG_DIR/security.log`，三個檔案各自以 10 MiB × 5 份輪替。範本值 `logs` 以 `backend/` 為基準，即 `backend/logs/`。寫入失敗時的處理見 [設定參考：伺服器與執行環境](configuration.md#伺服器與執行環境)，格式與欄位見下一節。

### 日誌與請求追蹤

主控台、`app.log`、`security.log` 與 `security-admin.log` 使用同一個格式，一筆一行。訊息中的換行與其他控制字元換成 `\n` 這類跳脫字元，例外堆疊的每一行以 `    | ` 開頭，都無法偽造出另一行。主控台與 `app.log` 的層級由 `LOG_LEVEL` 決定，安全事件不受影響；輪替見 [設定參考：資源上限](configuration.md#資源上限)。

```text
2026-11-02 03:10:12 - app.access - INFO - [4f9c2a7e1b3d5f60] method=POST path=/api/chat/send status=200 duration_ms=8123 bytes=5120 ip=127.0.0.1 user=1
```

方括號中是請求 ID：

- **產生**：`AccessLogMiddleware`（純 ASGI，在 CORS 與速率限制之內）替通過這兩層的每個 HTTP 請求產生 16 碼的 ID。CORS 預檢與被速率限制擋下的 `429` 沒有 ID，也不進存取紀錄。
- **沿用**：請求帶有格式正確的 `X-Request-ID`（英數字開頭，只含英數字與 `.`、`_`、`-`，8 到 64 字）時沿用，方便與反向代理的紀錄對照。對外服務時請讓反向代理覆寫這個標頭（例如 nginx 的 `proxy_set_header X-Request-ID $request_id;`），避免用戶端自行附上的值混進來。

這個 ID 出現在：

- 回應的 `X-Request-ID` 標頭（CORS 也允許前端讀取）；
- 該請求期間的每一行日誌，包括交給執行緒處理的部分（例如文件解析與建立索引）；請求以外的日誌（啟動、定期掃描）顯示 `[-]`；
- `security.log` 與 `security-admin.log` 中 JSON 的 `request_id` 欄位；
- `build_error_payload()` 回傳的錯誤內容（例如聊天串流的 `error` 事件）。

| 日誌 | 記錄器 | 層級 | 欄位 |
|---|---|---|---|
| 存取紀錄 | `app.access` | `INFO`；`5xx` 或例外為 `WARNING` | 每個 `/api` 請求結束時一行：`method`、`path`、`query_keys`（只有參數名稱）、`status`、`duration_ms`（串流回應算到最後一個位元組）、`bytes`、`ip`、`user`（權杖對應或剛登入的帳號 id，匿名為 `-`）、`error`（例外類別） |
| 模型呼叫開始 | `app.core.llm_client` | `INFO` | `mode`（`chat`／`stream`）、`provider`、`model`、`host`、`messages`、`prompt_chars`、`images`、`tools`、`reasoning`、`timeout_s` |
| 模型呼叫完成 | `app.core.llm_client` | `INFO` | `duration_ms`、`output_chars`、`tool_calls`、`stop_reason`，串流另記 `first_chunk_ms`、`chunks`。供應商有回傳的用量：`input_tokens`、`output_tokens`、`cached_tokens`、`reasoning_tokens`；Claude 為 `cache_read_tokens`、`cache_creation_tokens`，伺服器端改用其他模型時另記 `served_model`；Ollama 另記 `load_ms`、`prompt_eval_ms`、`eval_ms`、`total_ms` |
| 模型呼叫失敗、中止 | `app.core.llm_client` | 失敗為 `WARNING`，中止為 `INFO` | `duration_ms`，串流另記 `first_chunk_ms`、`chunks`；失敗另記 `error`（例外類別）、`detail`、`timeout_s` |
| 工具呼叫 | `app.rag.tools` | 成功為 `INFO`，結果含 `error` 或拋出例外為 `WARNING` | `tool`、`kind`（`builtin`、`skill_script`、`mcp`、`api`）、`user`（發問的帳號 id）、`status`（`ok`、`error`、`exception`、`cancelled`）、`duration_ms`、`arg_keys`（只有參數名稱）、`result_chars`、`error` |
| 未執行的工具呼叫 | `app.rag.agent` | `INFO` | 研究迴圈擋下或沒有執行的呼叫：`tool`、`status`（`refused` 為研究規則拒絕，或參數被模型的輸出上限截斷、`not_approved` 為使用者未核准或逾時、`approval_unavailable` 為沒有可核准的使用者）、`duration_ms`（含等待核准的時間） |
| 速率限制 | `app.core.security` | `WARNING` | 每個來源 IP 在一個視窗內兩行：第一次被擋時（`ip`、`path`、`limit`、`period_s`）與視窗結束時（`blocked`、各路徑次數，最多 `MAX_RATE_LIMIT_LOGGED_PATHS` 條） |

查問題時先以錯誤代碼或時間找到一行（錯誤代碼對應完整的例外），再以方括號中的請求 ID 搜尋同一個請求的所有紀錄。

模型逾時的例外類別指出卡在哪一段：

- `ConnectTimeout`：連不上。
- `PoolTimeout`：等不到連線池名額。
- `ReadTimeout`：請求已送出，但連續 `timeout_s` 秒沒收到任何資料。重新生成最終答案時，看 `first_chunk_ms` 是否已有值，可分辨是遲遲沒開始還是中途停住。

Ollama 成功時的 `load_ms`、`prompt_eval_ms`、`eval_ms` 分別是載入模型、讀入提示與產生回答的時間。

以上日誌不記錄密碼、API 金鑰、JWT、Cookie、`Authorization` 標頭與查詢參數的值，也不記錄提示、對話或文件內容，只記參數名稱、字數與用量。研究迴圈的 `[Agent Step n] 呼叫工具` 只記參數名稱，檢索器的 `Retrieval` 一行只記查詢字數（`query_chars`）與各階段的片段數。

### 維運腳本

在 `backend/` 以 `python scripts/<腳本>` 執行：

| 腳本 | 用途 |
|---|---|
| `create_user.py` | 建立帳號（含第一位管理員）：`--username`、`--email` 必填，`--admin` 建立管理員，密碼以互動方式輸入；見 [建立第一位管理員](../README.md#4-建立第一位管理員) |
| `send_test_email.py` | 用目前的設定寄一封測試信到指定的位址，並印出成功或失敗的原因；`EMAIL_ENABLED=false` 時不寄，見 [寄信](configuration.md#寄信) |
| `evaluate_retrieval.py` | 以問答集評估檢索品質並比較相關性門檻（唯讀，可與後端同時執行；`--corpus` 改在暫存環境以指定文件建立知識庫），見 [校準相關性門檻](configuration.md#校準相關性門檻) |
| `generate_questions.py` | 用指定的模型從知識庫的文件出檢索評估的題目（唯讀，可與後端同時執行；`--corpus` 改用指定的文件），見 [自動出題](configuration.md#校準相關性門檻) |
| `evaluate_answers.py` | 用指定的模型跑完整的研究迴圈，評估最後的回答（答案事實、引用、是否查過知識庫、評分模型），每題可重跑多次看穩定度；在暫存環境以 `--corpus` 的文件建立知識庫，見 [評估最後的回答](configuration.md#校準相關性門檻) |
| `evaluate_agent.py` | 用指定的模型跑代理題組：多步任務與建檔、子代理、追問、多輪對話與長期指示，評估任務完成度與代理行為（計畫、提問、委派、子任務說明是否自足）；在暫存環境建立知識庫與對話，見 [評估代理模式](configuration.md#校準相關性門檻) |
| `reprocess_existing_docs.py` | 離線執行與「重建索引」相同的重建：重新擷取文字、替沒有摘要的文件生成摘要（既有摘要保留）、切塊並寫入索引。請先停止後端 |
| `reset_faiss.py` | 刪除 `FAISS_INDEX_PATH`、`METADATA_PATH` 與 `BM25_INDEX_DIR` 指向的索引檔，再依 `rag_chunks` 重新計算（會先詢問確認） |
| `docx_to_txt.py` | 把上傳目錄中的 `.docx` 轉成 `.txt`，在解析行程中擷取，文字格式和知識庫相同 |