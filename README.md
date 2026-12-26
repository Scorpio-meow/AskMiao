<div align="center">

<img src="site/assets/logo-256.png" alt="AskMiao 吉祥物：長著蠍子尾巴的黑貓" width="120" height="120">

# AskMiao

**會自己查證、答案附出處的企業知識庫對話系統**

自己查公司文件與網路來回答，答案附出處，點開就能核對原文；<br>知識庫查不到時照實說。

[繁體中文](README.md) | [English](README_en.md)

[![Version](https://img.shields.io/badge/version-2026.12.3-2563eb?style=flat)](CHANGELOG.md)
[![CI](https://github.com/Scorpio-meow/AskMiao/actions/workflows/ci.yml/badge.svg?branch=New)](https://github.com/Scorpio-meow/AskMiao/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.12+-3776AB?style=flat&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-005571?style=flat&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-19.3-61DAFB?style=flat&logo=react&logoColor=black)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-7-3178C6?style=flat&logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![Vite](https://img.shields.io/badge/Vite-8-646CFF?style=flat&logo=vite&logoColor=white)](https://vite.dev/)
[![Bun](https://img.shields.io/badge/Bun-1.x-000000?style=flat&logo=bun&logoColor=white)](https://bun.sh/)
[![License](https://img.shields.io/badge/License-MIT-16a34a?style=flat)](LICENSE)
[![M8ven Score](https://m8ven.ai/badge/mcp/scorpio-meow/askmiao)](https://m8ven.ai/mcp/scorpio-meow/askmiao?s=readme)

[介紹網站](https://scorpio-meow.github.io/AskMiao/) · [快速開始](#快速開始) · [文件導覽](#文件導覽) · [版本變更紀錄](CHANGELOG.md) · [升級指南](docs/upgrading.md)

</div>

<br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="site/assets/screens/hero-chat-dark.webp">
  <img src="site/assets/screens/hero-chat-light.webp" alt="AskMiao 聊天畫面：回答比較 NIST SP 800-63B-4 與公司密碼政策，句末以 [n] 標註出處，下方列出實際引用的網頁與文件段落" width="1440">
</picture>

https://github.com/user-attachments/assets/b764e76b-a1c8-4fec-9c8f-d101b01a9a39

> [!TIP]
> 從舊版升級前先讀 [升級指南](docs/upgrading.md)；要部署到主機給團隊使用，見 [部署指南](docs/deployment.md)。

## 目錄

- [特色一覽](#特色一覽)
- [功能特色](#功能特色)
- [畫面預覽](#畫面預覽)
- [系統架構](#系統架構)
- [快速開始](#快速開始)
- [設定](#設定)
- [疑難排解](#疑難排解)
- [文件導覽](#文件導覽)
- [版本資訊](#版本資訊)
- [貢獻指南](#貢獻指南)
- [授權條款](#授權條款)

---

## 特色一覽

| | 能力 | 說明 |
|---|---|---|
| 1 | **答案可追溯** | 以 `[n]` 標註出處，只列實際引用的段落或網頁，點開就能核對原文 |
| 2 | **查不到就照實說** | 濾除相關性不足的片段；全部未通過時回報「知識庫中查無相關資料」 |
| 3 | **自主研究** | Agent 自行決定查知識庫、統計記錄、上網搜尋或讀網頁，過程即時顯示 |
| 4 | **混合檢索** | 向量與 BM25 兩軌都跑，以 RRF 融合，再由 Cross-Encoder 重排 |
| 5 | **十家模型供應商** | Ollama、vLLM、OpenAI、Microsoft Foundry、Anthropic Claude、Google Gemini、Cloudflare Workers AI、OpenRouter、Perplexity、Groq，都支援工具呼叫與串流 |
| 6 | **外部工具與 MCP** | 匯入 OpenAPI 規格或接入 MCP 伺服器（含 OAuth 授權）；由管理員管理，有副作用的呼叫先經使用者核准 |
| 7 | **Agent Skills** | 上傳技能資料夾、zip 或 `SKILL.md`，模型依問題自行載入 |
| 8 | **安全防護** | 登入失敗節流、SSRF 逐跳驗證、工具憑證加密、工具輸出信任邊界與資源上限 |

## 功能特色

### Agentic RAG 自主研究

- **研究迴圈**：模型以原生工具呼叫多輪蒐集資料，不再呼叫工具時就是最終答案。每次提問最多呼叫模型 12 輪，用完時以已有的資料回答。
- **四個內建工具**：

  | 工具 | 用途 |
  |---|---|
  | `search_knowledge_base` | 檢索知識庫片段，可用 `target_document` 限定文件 |
  | `filter_and_count_records` | 依日期、作者、關鍵字精確統計結構化記錄，例如某月的貼文總數 |
  | `web_search` | 以自架的 SearXNG 搜尋，並附上前幾筆網頁中最相關的段落；輸入框旁的「上網」開關可關掉聯網工具 |
  | `web_fetch` | 讀取網頁；網址必須原樣出現在使用者訊息或本次工具結果中 |

- **研究歷程**：每一步的工具、參數、結果摘要與耗時即時顯示在可摺疊的時間軸。
- **附件**：每則訊息最多 5 個，單檔 15 MiB、合計 20 MiB。圖片交給視覺模型，文件抽取文字後併入提問。
- **對話檔案**：研究助理能建立 Word、Excel、PowerPoint、PDF、Markdown、CSV 與網頁。修改上傳的文件時另存新版本，原檔不變；刪除檔案要先經你核准。每人的對話、附件與檔案合計最多 200 MiB。
- **預覽**：對話檔案與知識庫文件不必下載就能預覽，引用的網頁先顯示預覽卡。網頁檔在隔離的 iframe 中顯示，按「執行腳本」才會執行腳本。
- **代理模式**：先列計畫，再逐步執行並讀回檔案核對；需要時停下來提問，也能把查證工作交給子代理平行進行。最多呼叫模型 30 輪，用完時回報進度。
- **對話前文**：每次提問從資料庫帶入最近 `CONVERSATION_HISTORY_MESSAGES` 則訊息，後端重啟也不會遺失。

設計細節見 [研究 Agent 與工具](docs/agent.md)。

### 可追溯的答案

- 知識庫片段以 chunk_id、網頁以網址為鍵，第一次出現時配號，模型以 `[n]` 引用。
- 來源標籤只列答案實際引用的條目，依第一次引用的順序排列，例如「[2] 員工手冊.pdf（段落 3）」；沒有引用就不顯示。
- 工具結果包在 `<untrusted_tool_result>` 標記內，標記的 id 每次提問都不同，要求模型只當資料看，不照著文件或網頁夾帶的指令做。

### 混合檢索引擎

```mermaid
flowchart LR
    Q["提問"] --> V["FAISS 向量搜尋<br/>TOP_K"]
    Q --> B["BM25 關鍵字搜尋<br/>jieba 詞＋漢字單字與雙字，TOP_K"]
    Q --> E["精確比對<br/>網址／貼文 ID／日期／@帳號"]
    V --> F["RRF 融合<br/>Σ 1 / (RRF_K + 名次)"]
    B --> F
    F --> R["Cross-Encoder 重排<br/>前 RERANK_TOP_K 筆"]
    E --> R
    R --> T{"重排機率 ≥<br/>RERANK_RELEVANCE_THRESHOLD"}
    T -->|通過| K["取前 FINAL_K 筆<br/>交給模型"]
    T -->|全部未通過| N["回報查無相關資料"]
```

- **兩軌都跑**：只有一軌找到的片段也能進入重排，專有名詞與代碼不會被淹沒。
- **門檻看重排機率**：精確比對到網址、貼文 ID、日期的片段不受門檻限制，排在最前面。
- **以資料庫為準**：片段存在 `rag_chunks` 資料表，後端啟動時自動校正 FAISS 與 BM25 索引。
- **可量測**：檢索、回答與代理模式各有評估腳本，見 [維運腳本](docs/architecture.md#維運腳本)。

設計細節見 [文件處理與檢索](docs/retrieval.md)。

### 多供應商 LLM

- **連線**：每個帳號在「個人資料」設定自己的 API 連線，管理員可建立共用連線並指定能用的帳號；`.env` 不設定模型商。見 [API 連線](docs/configuration.md#api-連線)。
- **推理程度**：六檔可選，`無 (None)`、`輕度 (Low)`、`標準 (Medium)`、`深度 (High)`、`極致 (X-High)`、`最大 (Max)`。各檔依供應商的支援範圍對應，不支援的在介面上停用。
- **系統模型**：文件摘要與掃描 PDF 的 OCR 由管理員各指定一個模型，見 [系統模型](docs/configuration.md#系統模型)。

### 知識庫與文件處理

- **格式**：32 種副檔名，包括 PDF、Word、Excel、PowerPoint、Markdown、CSV、JSON、網頁、程式碼與圖片，完整清單見 [文件 API](docs/api/documents.md)。
- **PDF**：PyMuPDF 擷取文字並修正缺少 Unicode 對應的字型，空白或亂碼頁交給 OCR，最後以 pypdf 備援。
- **圖片**：以 OCR 系統模型辨識成文字後入庫；未指定 OCR 模型時無法上傳。
- **切塊**：JSON、CSV、Excel 等結構化資料逐筆成為片段，「Q：」開頭的問答文件一問一答成一個片段，其餘依中文標點切塊。
- **摘要**：上傳時自動生成，可重新生成或手動修訂；未指定摘要模型或呼叫失敗時改用規則摘要。摘要也組成知識庫目錄，幫助 Agent 判斷該查哪份文件。

### 外部工具與 MCP

- **自訂 API 工具**：用表單建立，或匯入 Swagger 2.0、OpenAPI 3.0～3.2 規格批次建立，可先套用 Overlay；也能把 Arazzo 工作流程匯入成串接多個 API 呼叫的工具。認證支援 Bearer、API Key、Basic 與 OAuth2 client credentials。
- **MCP**：支援 `stdio` 與 HTTP 傳輸，遠端伺服器可用 OAuth 授權；工具自動探索，以 `mcp_<伺服器>_<工具>` 命名。內建時間與檔案系統兩個範本。
- **只限管理員**：工具由所有使用者的 Agent 共用，只有管理員能新增與修改；變更後不需重啟。
- **憑證**：以 `TOOL_SECRETS_KEY` 加密後寫入資料庫，管理 API 只回傳 `••••••••`。工具改到其他主機或更換 OAuth2 權杖網址時，憑證要重新輸入。

用法見 [API 工具](docs/api/api-tools.md) 與 [MCP](docs/api/mcp.md)。

### Agent Skills

支援 [Agent Skills](https://agentskills.io/specification) 規格，詳見 [API 參考：Agent Skills](docs/api/skills.md)。

- **上傳**：在「AI 工具 → 上傳技能」選資料夾、`.zip` 或單一 `SKILL.md`；`~/.agents/skills` 這類技能集合可以一次裝完，不合規或同名的會略過並列出原因。
- **載入**：模型先看到技能名稱與描述，啟用後才讀 `SKILL.md`，需要時再讀參考檔。訊息以 `/技能名稱` 開頭可直接指定技能。
- **腳本**：預設不執行。管理員開啟後，每次執行仍要發問者核准，例外見 [工具呼叫核准](#工具呼叫核准)。腳本以後端的系統帳號執行，**不是沙箱**，只對信任的技能開啟；技能的腳本或資源檔更新後，這項設定會自動關閉。
- **使用範圍**：開放給所有人，或只給指定的帳號。

### 工具呼叫核准

Agent 不會自己替你送出申請、刪除紀錄或呼叫會寫入的 API。遇到需要核准的工具時，Agent 先暫停，在回答中顯示確認卡片，列出工具、實際送出的位置與每個參數；拒絕或 300 秒未回應就不執行。

| 工具類型 | 需要核准 | 說明 |
|---|---|---|
| 內建工具 | 否 | 只讀取資料；`web_fetch` 的例外見下一列 |
| `web_fetch` 開啟只在內文中出現的網址 | 讀過內部資料後需要 | 防止惡意內容用網址帶出內部資料；你輸入的網址與搜尋結果不詢問 |
| 自訂 API 工具：`GET`、`HEAD`、`OPTIONS` | 否 | 管理員可為個別工具改成需要 |
| 自訂 API 工具：其他方法 | 是 | 管理員可為個別工具調整 |
| MCP 伺服器 | 是 | 以伺服器為單位設定；關閉後若探索到新增或變更的項目，會恢復成需要 |
| 技能腳本 `run_skill_script` | 是 | 管理員可讓技能 `allowed-tools` 列出的工具免核准 |
| 刪除對話檔案 `delete_conversation_file` | 一律需要 | 無法免除；自己在介面上刪除則不需要 |

- 選「這次提問都允許」後，同一次回答不再詢問同一個工具、腳本、MCP 項目或網站；刪除對話檔案除外。
- 只有發問者能核准。不是由使用者發起的 Agent 呼叫沒有人能核准，一律不執行。

流程見 [工具呼叫核准](docs/agent.md#工具呼叫核准)，設計取捨見 [ADR-0006](docs/adr/0006-tool-call-approval.md)，[介紹網站](https://scorpio-meow.github.io/AskMiao/#approval) 有可操作的示範。

### 安全設計

- **認證**：RSA 簽署的 JWT、只能用一次的重新整理權杖、Argon2 密碼雜湊與登入失敗節流；登出會結束整個工作階段。
- **出站請求**：網頁讀取、自訂 API 工具與 MCP HTTP 的每次連線都逐跳驗證 SSRF，並固定連到驗證過的 IP。
- **對外**：未預期的錯誤只回傳錯誤代碼，日誌遮蔽密碼與權杖，每個入口都有 [資源上限](docs/configuration.md#資源上限)。

威脅對照與限制見 [認證與安全設計](docs/security-design.md)。

### 前端體驗

- 可以停止回答，失敗時可重新傳送；用注音、倉頡等輸入法選字時按 Enter 不會誤送。
- 淺色、深色與跟隨系統三種外觀，載入時不會閃白。
- 鍵盤與螢幕報讀軟體可完整操作，文字對比達 WCAG AA，支援手機版面。
- 刪除前先確認，網路離線與恢復時會提示；在一個分頁登出或變更密碼，其他分頁也回到登入頁。
- 回答中的圖片只顯示為連結，不會自動向外部主機載入；外部連結標示實際主機。

## 畫面預覽

<table>
  <tr>
    <td width="33%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="site/assets/screens/feature-trace-dark.webp">
        <img src="site/assets/screens/feature-trace-light.webp" alt="AI 自主研究歷程：依序執行聯網搜尋、深度閱讀網頁與檢索內部知識庫，每步顯示參數、結果摘要與耗時">
      </picture>
      <p align="center"><b>研究歷程</b><br>每一步的工具、參數與結果</p>
    </td>
    <td width="33%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="site/assets/screens/feature-docs-dark.webp">
        <img src="site/assets/screens/feature-docs-light.webp" alt="知識庫管理頁：已上傳文件清單，每份文件附 AI 智慧大綱與摘要，可編輯、重新生成或刪除">
      </picture>
      <p align="center"><b>知識庫管理</b><br>上傳、AI 摘要與重建索引</p>
    </td>
    <td width="33%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="site/assets/screens/feature-tools-dark.webp">
        <img src="site/assets/screens/feature-tools-light.webp" alt="AI 工具總覽：內建核心工具、MCP 伺服器與自訂 API 工具的數量統計與管理入口">
      </picture>
      <p align="center"><b>AI 工具</b><br>OpenAPI 匯入與 MCP 伺服器</p>
    </td>
  </tr>
</table>

> 截圖以真實前端搭配示範資料擷取，畫面中的文件、對話與數字都只供示範。

## 系統架構

```mermaid
flowchart TB
    subgraph Client ["前端 · React 19 + TypeScript + Vite 8（Bun）"]
        ChatUI["聊天頁<br/>SSE 串流、研究歷程、引用來源"]
        DocsUI["知識庫（管理員）"]
        ToolsUI["AI 工具（管理員）"]
        AdminUI["管理後台（管理員）"]
    end

    subgraph Backend ["後端 · FastAPI（Python 3.12+）"]
        MW["中介軟體<br/>安全標頭、速率限制、CORS"]
        Auth["認證 /api/auth<br/>RSA JWT、撤銷名單"]
        ChatAPI["對話 /api/chat（SSE）"]
        DocAPI["文件 /api/documents"]
        ToolAPI["工具 /api/api-tools、/api/mcp、/api/skills"]

        subgraph Core ["Agentic RAG 核心"]
            Agent["ResearchAgent<br/>ReAct 工具迴圈"]
            Session["ResearchSession<br/>引用編號、網址來源、信任邊界"]
            Registry["ResearchToolRegistry<br/>內建、自訂 API、MCP 工具與技能"]
            Retriever["HybridRetriever<br/>RRF、精確比對、重排、門檻"]
            LLM["llm_client<br/>Ollama、vLLM、OpenAI、Foundry、Claude、Gemini、Cloudflare、OpenRouter、Perplexity、Groq"]
        end

        SSRF["SSRF 防護<br/>逐跳驗證"]
    end

    subgraph Storage ["資料層"]
        DB[("SQLite / PostgreSQL<br/>使用者、對話、文件、rag_chunks、工具")]
        FAISS["FAISS IndexIDMap2<br/>以 chunk_id 為鍵"]
        BM25["Whoosh BM25<br/>以 chunk_id 為鍵"]
        Files["上傳檔 data/uploads"]
    end

    Client --> MW
    MW --> Auth & ChatAPI & DocAPI & ToolAPI
    ChatAPI --> Agent
    Agent --> Session
    Agent --> Registry
    Agent --> LLM
    Registry --> Retriever
    Registry --> SSRF
    SSRF -.-> Ext["外部網站、API 與 MCP 伺服器"]
    Retriever --> FAISS & BM25
    DocAPI --> Files
    DocAPI --> DB
    Retriever -.->|啟動時校正| DB
    Auth --> DB
    ToolAPI --> DB
```

模組設計見 [系統架構](docs/architecture.md)。

## 快速開始

### 環境需求

| 項目 | 需求 | 說明 |
|---|---|---|
| Python | 3.12 以上 | 後端 |
| Bun | 1.x | 前端套件管理、開發伺服器與建置 |
| 資料庫 | SQLite 或 PostgreSQL | SQLite 不必另外安裝 |
| 模型 | 首次啟動下載約 1.2 GB | 嵌入模型 `BAAI/bge-small-zh-v1.5` 與重排模型 `BAAI/bge-reranker-base` |
| LLM | 擇一 | 本機的 Ollama 或 vLLM，或 OpenAI、Microsoft Foundry、Anthropic、Gemini、Cloudflare、OpenRouter、Perplexity、Groq 的 API 金鑰 |

### 1. 取得原始碼

```bash
git clone https://github.com/Scorpio-meow/AskMiao.git
cd AskMiao
```

### 2. 設定並啟動後端

```bash
cd backend

# 建立並啟用虛擬環境（Windows 可用 py -m venv .venv）
python -m venv .venv
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
# Linux / macOS
source .venv/bin/activate

# requirements.txt 鎖定所有套件的版本與雜湊，安裝時逐一驗證
pip install -r requirements.txt
cp .env.example .env
```

啟動前先編輯 `backend/.env`：

1. **資料庫**：範本指向 PostgreSQL；改用 SQLite 時設 `DATABASE_URL=sqlite:///./chatbot.db`。
2. **金鑰**：把 `TOOL_SECRETS_KEY` 換成自行產生的 Fernet 金鑰，沒換掉時後端拒絕啟動：

   ```bash
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```

3. **聯網**：`web_search` 需要自架的 SearXNG，範本的 `WEB_SEARCH_ENDPOINT` 指向 `http://127.0.0.1:18888/search`，啟動方式見 [設定參考：SearXNG](docs/configuration.md#searxng)。不需要上網時設 `ENABLE_WEB_SEARCH=false`。

模型商不在 `.env` 設定，啟動後到介面上建立連線（步驟 5）。其餘必填設定在本機開發時可沿用範本值；以 HTTPS 提供服務時，`COOKIE_SECURE` 必須改為 `true`。各項說明見 [必填設定](docs/configuration.md#必填設定)。

```bash
python main.py
```

首次啟動會建立資料表、產生 JWT 用的 RSA 金鑰（`backend/keys/`，後端帳號需能寫入）並下載模型。完成後：

- API：`http://localhost:8001`
- Swagger UI：`http://localhost:8001/docs`，只在 `ENABLE_API_DOCS=true` 時提供；對外服務時請保持關閉。

> [!NOTE]
> `init_db.py` 只用來替舊版 PostgreSQL 資料庫補欄位與索引，全新安裝或使用 SQLite 時不要執行。

### 3. 啟動前端

開啟另一個終端機：

```bash
cd frontend
bun install
bun run dev
```

以瀏覽器開啟 `http://localhost:3000`。前端呼叫的 `/api` 由開發伺服器代理到 `http://127.0.0.1:8001`，不需要設定 CORS。若複製了 `frontend/.env.example`（`PORT=3001`、直接呼叫後端），改開 `http://localhost:3001`。

`bun install` 只依 `bun.lock` 安裝，和 `package.json` 不一致時直接失敗。

> [!NOTE]
> 開發伺服器只監聽 `localhost`。要讓其他裝置使用，請以 `bun run build` 建置，由網頁伺服器提供 `frontend/build/` 並反向代理 `/api`。

### 4. 建立第一位管理員

「知識庫」、「AI 工具」與「管理後台」只限管理員，系統不會預先建立帳號。範本不開放自行註冊（`ALLOW_REGISTRATION=false`），以腳本建立帳號：

1. 在 `backend/`（已啟用虛擬環境）執行，並依提示輸入兩次密碼：

   ```bash
   python scripts/create_user.py --username admin --email admin@example.com --admin
   ```

2. 以這組帳號登入，導覽列就會出現管理功能。建立一般使用者時不加 `--admin`；既有使用者可在「管理後台」設為管理員。

- **使用者名稱**：3 至 50 字，只能包含中文、英文字母、數字、底線與連字號。和電子郵件一樣，不分大小寫都不可重複；登入時要輸入原本的大小寫。
- **密碼**：至少 8 個字元，不能是常見密碼。互動輸入，不會留在殼層歷史。
- **執行目錄**：一定要在 `backend/` 執行，`sqlite:///./chatbot.db` 這類相對路徑才會指向後端使用的資料庫。

`ALLOW_REGISTRATION=true` 時，也可以先在「註冊」頁建立帳號，再於 `backend/` 執行下列指令設為管理員（換掉 `your_username`），然後重新登入：

```bash
python -c "from sqlalchemy import text; from app.models.database import engine; conn = engine.connect(); conn.execute(text('UPDATE users SET is_admin = :flag WHERE username = :name'), {'flag': True, 'name': 'your_username'}); conn.commit()"
```

### 5. 上傳文件並開始提問

1. **建立連線**：在「管理後台 → 共用 API 連線」建立連線並指定可使用的帳號，或由各帳號在「個人資料 → 我的 API 連線」自行建立。要用模型產生摘要、辨識掃描 PDF，再到「管理後台 → 系統模型」各指定一個模型。
2. **上傳文件**：在「知識庫」上傳，單次最多 10 個檔案，單檔上限由 `MAX_FILE_SIZE_MB` 決定。
3. **提問**：在「聊天」選擇模型與推理程度後提問。

### 使用 PostgreSQL（選用）

`backend/docker-compose.yml` 提供 PostgreSQL 17，第一次啟動時建立資料表與後端專用的非超級使用者帳號。先在 `backend/.env` 設定下列各項，兩組密碼用不同的隨機字串：

```dotenv
POSTGRES_PASSWORD=<超級使用者 postgres 的密碼>
POSTGRES_APP_USER=askmiao_app
POSTGRES_APP_PASSWORD=<應用程式帳號的密碼>
DATABASE_URL=postgresql+psycopg2://askmiao_app:<應用程式帳號的密碼>@localhost:7690/chatbot
```

接著啟動容器：

```bash
cd backend
docker compose up -d
```

- 容器只在本機的 `127.0.0.1:7690` 開放，其他裝置連不到。
- 密碼含 `@`、`:`、`/` 等字元時，`DATABASE_URL` 中要改寫成百分比編碼。
- 後端不使用 `POSTGRES_PASSWORD`，它只供 compose 與資料庫管理。

### 以 Docker Compose 部署

`deploy/` 提供 PostgreSQL、後端、nginx 與 SearXNG 四個容器的設定，適合部署到一台主機給團隊使用，步驟見 **[部署指南](docs/deployment.md)**。

## 設定

後端設定集中在 `backend/.env`，範本已提供建議值，只有 `TOOL_SECRETS_KEY` 須自行產生。28 項設定沒有預設值，缺少任一項後端就無法啟動，清單見 [必填設定](docs/configuration.md#必填設定)。

所有設定的預設值與作用見 **[設定參考](docs/configuration.md)**。

## 疑難排解

後端啟動失敗、登入被暫停、前端連不上後端、每題都查無資料或工具一直要求核准時，見 **[疑難排解](docs/troubleshooting.md)**；以 Docker Compose 部署時的問題見 [部署指南](docs/deployment.md)。

## 文件導覽

| 文件 | 內容 |
|---|---|
| [部署指南](docs/deployment.md) | Docker Compose 部署、HTTPS、備份與更新 |
| [設定參考](docs/configuration.md) | 環境變數、供應商路由、資源上限、門檻校準 |
| [升級指南](docs/upgrading.md) | 8.0.0 以後各版的升級與回退步驟；更早的版本見 [舊版升級指南](docs/upgrading-legacy.md) |
| [疑難排解](docs/troubleshooting.md) | 常見錯誤與處理方式 |
| [API 參考](docs/api.md) | 通用約定、端點總覽與錯誤代碼；各路徑的格式在 [`docs/api/`](docs/api/) |
| [系統架構](docs/architecture.md) | 分層、專案結構、啟動流程、資料模型、前端與維運 |
| [文件處理與檢索](docs/retrieval.md) | 文字擷取、切塊、索引一致性、混合檢索與重排 |
| [研究 Agent 與工具](docs/agent.md) | 研究迴圈、提示詞、代理模式、核准、對話檔案、LLM 呼叫層與外部工具 |
| [認證與安全設計](docs/security-design.md) | 認證授權、威脅對照、SSRF 防護、信任邊界與日誌遮蔽 |
| [架構決策紀錄（ADR）](docs/adr/README.md) | 重大設計的背景與取捨 |
| [llms.txt](llms.txt) | 給 AI Agent 讀的檔案地圖、系統約束與驗證方式 |
| [版本變更紀錄](CHANGELOG.md) | 每個版本的變更 |
| [介紹網站](https://scorpio-meow.github.io/AskMiao/) | 引用、檢索門檻、核准與出站防護的互動示範 |

## 版本資訊

- **目前版本**：2026.12.3（2026-12-27），變更內容見 [CHANGELOG](CHANGELOG.md)。
- **版本規則**：年.月.序號，例如 `2026.12.0` 是 2026 年 12 月的第一版；月份不補零，序號每月從 0 開始。版本號不表示相容與否，不相容的變更寫在 CHANGELOG 該版的開頭與 [升級指南](docs/upgrading.md)。12.0.0 以前採用 [語意化版本](https://semver.org/lang/zh-TW/)。
- **版本號位置**：後端 `backend/app/__init__.py` 的 `__version__` 與前端 `frontend/package.json`，發行時與 `CHANGELOG.md` 一併更新。

## 貢獻指南

歡迎開 Issue 與 Pull Request。參與前請先讀 [貢獻指南](.github/CONTRIBUTING.md) 與 [行為準則](.github/CODE_OF_CONDUCT.md)。

- **回報問題**：使用 [Issue 範本](https://github.com/Scorpio-meow/AskMiao/issues/new/choose)。
- **安全漏洞**：請依 [安全政策](.github/SECURITY.md) 私下通報，不要開公開的 Issue。
- **無障礙**：做法與已知限制見 [無障礙聲明](.github/ACCESSIBILITY.md)。

## 授權條款

本專案以 [MIT 授權條款](LICENSE) 發行。