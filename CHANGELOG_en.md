# Changelog

[繁體中文](CHANGELOG.md) | [English](CHANGELOG_en.md)

All notable changes to AskMiao are documented in this file. The format is based on [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/), and versions are year.month.number: `2026.12.0` is the first release of December 2026, the month has no leading zero, and the number starts at 0 each month. The version does not say whether a release is compatible; changes to handle before upgrading are stated at the top of each release. Releases up to 12.0.0 followed [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html).

| Version | Release date | Highlights |
|---|---|---|
| [2026.12.3](#2026123---2026-12-27) | 2026-12-27 | API connections can use Cloudflare Workers AI, OpenRouter, Perplexity, and Groq directly; connections to compatible APIs can leave out the reasoning effort; tool calls from some models no longer break the answer |
| [2026.12.2](#2026122---2026-12-25) | 2026-12-25 | Web pages made by the research assistant display and work in the preview, and anything the preview blocks is fixed before the model reports; the preview lists the outside sites it did not load from; long files are no longer rewritten over and over because of a missing filename or a cut-off reply |
| [2026.12.1](#2026121---2026-12-25) | 2026-12-25 | Hardening based on the full security audit: untrusted content has processing limits everywhere, parsing processes cannot use the network and are not shared between users, and opening a URL found in content needs approval once internal data has been read; an optional email service verifies addresses on registration and on changes; `.env` must gain `EMAIL_ENABLED`, and with `deploy/`, `deploy/.env` also needs `FRONT_PROXY_IP` |
| [2026.12.0](#2026120---2026-12-23) | 2026-12-23 | Web page previews no longer run scripts by default, and tools listed by a skill need approval by default; attachments, web pages, and tool descriptions are less able to pass for the system, and document parsing, logs, and container permissions are tightened further; versions are now year.month.number |
| [12.0.0](#1200---2026-12-22) | 2026-12-22 | Documents are parsed in separate processes that are killed past a time or memory limit; deployments that use `deploy/` must add `BACKEND_MEMORY_LIMIT` to `deploy/.env` |
| [11.1.0](#1110---2026-12-21) | 2026-12-21 | The security log covers knowledge-base, API tool and MCP changes; passwords reject common ones instead of requiring upper- and lowercase letters and a digit; the token revocation list is stored in the database and survives restarts |
| [11.0.2](#1102---2026-12-16) | 2026-12-16 | Attachments can be added to a chat when AskMiao is opened over HTTP; the intro video is replaced by an 88-second cut with its own watch page, chapters and transcript |
| [11.0.1](#1101---2026-12-05) | 2026-12-05 | Reading a web page no longer yields only breadcrumbs or contact details, and HTML comments no longer leave 「-->」 behind; a PDF that cannot be read and HTTP errors from the site are each explained |
| [11.0.0](#1100---2026-12-05) | 2026-12-05 | Answers keep being generated on the server through a reload, a closed tab, or a dropped connection; closing the connection no longer stops an answer, which now takes a dedicated API; a dropped model connection no longer saves an error sentence as the answer; every conversation has its own URL, status markers, and draft |
| [10.0.1](#1001---2026-12-05) | 2026-12-05 | The top navigation bar no longer shifts sideways when switching pages, and the current-page marker no longer grows taller while it slides |
| [10.0.0](#1000---2026-12-04) | 2026-12-04 | A no-data floor reports clear misses as no data; agent mode stops searching when nothing turns up; citation numbers start at [1]; six retrieval settings are required; every package is updated, and Claude connections use API version 2026-10-21 |
| [9.1.1](#911---2026-12-02) | 2026-12-02 | OCR and document summary calls get an overall deadline, so they no longer hang for minutes or store repeated text; the rebuild-index confirmation sits next to its button, and a long wait no longer shows as a failure |
| [9.1.0](#910---2026-12-02) | 2026-12-02 | Search text carries the file name and section path, and PDF citations show the page; scanned PDFs with a text stamp are OCR'd; slash and ROC-year dates match, and the counting tool no longer double-counts |
| [9.0.1](#901---2026-12-01) | 2026-12-01 | Built-in tool parameters on the AI Tools page now come from the backend and match the real limits; a failed tool list load shows an error with retry |
| [9.0.0](#900---2026-11-30) | 2026-11-30 | Web search uses a self-hosted SearXNG, and search results come with relevant passages from the first pages; `web_fetch` can return only the relevant passages; CI and release workflows on GitHub Actions |
| [8.14.3](#8143---2026-11-30) | 2026-11-30 | No more occasional illegal-instruction crashes on CPUs that expose only AVX; OpenVINO reranking pads each batch to its longest pair, and OpenVINO usage reporting is turned off |
| [8.14.2](#8142---2026-11-14) | 2026-11-14 | dnspython upgraded to 2.9.2, fixing malicious zone files that could use a lot of memory and CPU |
| [8.14.1](#8141---2026-11-14) | 2026-11-14 | opentelemetry-api upgraded to 1.45.2, fixing `traceparent` header parsing that could be used for denial of service |
| [8.14.0](#8140---2026-11-14) | 2026-11-14 | Frontend redesign: one design and motion system across every page, and the chat mode switch moves into the input box; an Enter that some Chinese input methods send right after choosing a character no longer sends the message |
| [8.13.0](#8130---2026-11-13) | 2026-11-13 | Answer-level evaluation; research mode searches the knowledge base at most 6 times per question, so questions with no answer no longer take minutes; knowledge-base results carry the neighbouring text, so the model can read articles and tables that chunking cut apart |
| [8.12.2](#8122---2026-11-11) | 2026-11-11 | The research assistant always searches the knowledge base before answering, instead of relying only on AI document outlines and summaries or on attached images |
| [8.12.1](#8121---2026-11-11) | 2026-11-11 | The conversation column widens with the window on wide screens (48rem to 72rem); the input box and the no-model notice match its width |
| [8.12.0](#8120---2026-11-10) | 2026-11-10 | Web page previews fill the panel and gain a desktop layout, a source tab, and reload; when a link cannot open, one click returns to the page |
| [8.11.0](#8110---2026-11-10) | 2026-11-10 | The `[n]` marks in the answer text can be clicked to open the same preview card as the source list |
| [8.10.0](#8100---2026-11-10) | 2026-11-10 | A 「上網」 (web) switch beside the input box lets users decide per question whether the assistant may go online; with it on, a knowledge-base miss is followed by a web search |
| [8.9.1](#891---2026-11-10) | 2026-11-10 | Model calls are read as streams, so long answers and long tool calls no longer time out; a failed model call or an empty answer is reported to the user; `/skill-name` is no longer affected by the skill catalog length limit |
| [8.9.0](#890---2026-11-09) | 2026-11-09 | Organization and personal long-term instructions; approvals can cover the rest of a question; agent mode can hand sub-tasks to parallel subagents |
| [8.8.0](#880---2026-11-09) | 2026-11-09 | Agent mode can ask the user and wait for the answer; the research trace shows a progress note for each step; file create and edit results carry a structure check |
| [8.7.0](#870---2026-11-09) | 2026-11-09 | Agent mode: the chat page switches between research and agent mode; agent mode lists a plan, works through it, and reads its files back, with the plan shown as a checklist; at most 30 model calls, and old tool results are cleared once they exceed a budget |
| [8.6.0](#860---2026-11-09) | 2026-11-09 | Model output limits looked up automatically: Claude connections to Anthropic may leave the output token limit empty, and a vLLM output token limit above the model's context length no longer stops research |
| [8.5.1](#851---2026-11-09) | 2026-11-09 | `deploy/gen-env.sh` adds the missing line break to `deploy/.env`, so the backend of a new deployment starts |
| [8.5.0](#850---2026-11-09) | 2026-11-09 | File preview: conversation files and knowledge base documents can be previewed without downloading (PDF pages as images; Word, Excel, and PowerPoint as web pages); the research assistant can build web pages that are previewed in an isolated iframe; cited web pages first show a preview card |
| [8.4.0](#840---2026-11-08) | 2026-11-08 | Conversation files: the research assistant creates, reads, edits (as new versions), and deletes Word, Excel, PowerPoint, PDF, and other files in a conversation, with user approval before any deletion; document attachments are stored as conversation files and can be downloaded again; the research assistant knows the current date and time |
| [8.3.0](#830---2026-11-08) | 2026-11-08 | vLLM provider, prompts sent to the model collected in `prompts.py` and rewritten after an audit, tool descriptions matched to the code, fixed tool list order |
| [8.2.2](#822---2026-11-07) | 2026-11-07 | How document upload rejection reasons are returned; no user-visible change |
| [8.2.1](#821---2026-11-07) | 2026-11-07 | Claude output token limit error messages point to the API connection; documentation checked against the code and reorganized, with a new deployment guide and troubleshooting page |
| [8.2.0](#820---2026-11-07) | 2026-11-07 | Agent Skills uploaded straight from a folder, several skills at once; skill uploads reject paths with a colon; installing skills no longer blocks other requests |
| [8.1.0](#810---2026-11-03) | 2026-11-03 | MCP 2026-07-28 (stateless requests, `server/discover`, standard and `x-mcp-header` headers) with legacy servers still supported, MCP OAuth hardened to the new authorization specification (`iss` checks, required PKCE, Client ID Metadata Documents, step-up authorization), and binary content in MCP tool results kept from the model |
| [8.0.2](#802---2026-11-02) | 2026-11-02 | How tests strip HTML tags; no user-visible change |
| [8.0.1](#801---2026-11-02) | 2026-11-02 | pypdf upgraded to 6.21.4, fixing infinite loops and heavy memory use from malicious PDFs |
| [8.0.0](#800---2026-11-02) | 2026-11-02 | Admin-chosen system models replace the provider settings in `.env`, OpenAPI 3.2 with Arazzo workflows and Overlay, Han unigram and bigram BM25 fields with a chunk-level retrieval benchmark, OpenVINO reranking sized to the actual candidates, request IDs and detailed logs, redesigned AI tools and chat pages, web search and web reading fixes |
| [7.0.0](#700---2026-10-31) | 2026-10-31 | Per-account API connections and admin-granted shared connections, user management, token revocation on deactivation, per-hop redirect checks for tools and the web allowlist, Docker Compose deployment for a VM, FAQ and PDF extraction fixes, and index rebuilds that no longer empty the knowledge base |
| [6.0.0](#600---2026-10-26) | 2026-10-26 | Agent Skills, MCP Streamable HTTP and OAuth, re-parsed structured data, the Responses API, Microsoft Foundry (including Claude), reasoning effort mapped across five providers, and Ollama and Gemini integration fixes |
| [5.0.0](#500---2026-10-10) | 2026-10-10 | Second security audit fixes: login failure throttling, token revocation on password change, optional self-registration, encrypted tool credentials, PyJWT in place of python-jose, hash-pinned dependencies, a non-superuser PostgreSQL account |
| [4.0.0](#400---2026-09-27) | 2026-09-27 | Security audit fixes: tokens bound to database accounts, user approval for tool calls, IP-pinned outbound connections, resource limits |
| [3.0.0](#300---2026-09-25) | 2026-09-25 | chunk_id index, RRF with a relevance threshold, answer citations, tool trust boundary and admin-only tool management, frontend UI/UX overhaul |
| [2.2.1](#221---2026-09-19) | 2026-09-19 | Error responses use error codes |
| [2.2.0](#220---2026-09-01) | 2026-09-01 | Centralized SSRF protection |
| [2.1.0](#210---2026-08-27) | 2026-08-27 | Custom API tools, OpenAPI import, and MCP integration |
| [2.0.1](#201---2026-08-26) | 2026-08-26 | Multimodal chat and AI document summaries |
| [2.0.0](#200---2026-08-24) | 2026-08-24 | Agentic RAG autonomous research |
| [1.0.0](#100---2026-08-01) | 2026-08-01 | Hybrid RAG and security foundations |

> [!TIP]
> When upgrading, follow each release's steps in the [upgrade guide](docs/upgrading_en.md) in order. The releases that need manual work, and what it is:
>
> - [2026.12.0 → 2026.12.1](docs/upgrading_en.md#upgrading-from-2026120-to-2026121): every environment needs `EMAIL_ENABLED` in `.env` (`false` if you do not need email), or the backend does not start; with `deploy/`, `deploy/.env` also needs `FRONT_PROXY_IP` (empty when no reverse proxy is in front); MCP servers whose OAuth client an admin entered need their issuer filled in, and Arazzo workflows must be imported again; programs that call the API themselves need several changes.
> - [12.0.0 → 2026.12.0](docs/upgrading_en.md#upgrading-from-1200-to-2026120): `.env` and `deploy/.env` need no changes; programs that call `POST /api/chat/files/{file_id}/view-token` themselves must send `run_scripts`; tools listed in a skill's `allowed-tools` no longer skip approval on their own, so an admin has to turn that back on for skills you trust.
> - [11.1.0 → 12.0.0](docs/upgrading_en.md#upgrading-from-1110-to-1200): with `deploy/`, `deploy/.env` must gain `BACKEND_MEMORY_LIMIT` (the memory limit of the backend container), or `docker compose` refuses to start.
> - [10.0.1 → 11.0.0](docs/upgrading_en.md#upgrading-from-1001-to-1100): `.env` and the database need no changes; clients that call `POST /api/chat/send` themselves must change: closing the connection no longer stops the answer (call the stop API instead), streams gain the `stopped` terminal event, a dropped model connection with no answer text sends `error`, and a message sent while the conversation is generating gets `409`.
> - [9.1.1 → 10.0.0](docs/upgrading_en.md#upgrading-from-911-to-1000): `.env` gains 7 required settings (the no-data floor `RERANK_BEST_RELEVANCE_THRESHOLD` and 6 retrieval settings), and the backend does not start without them; deployments that left out `CHUNK_SIZE` and `CHUNK_OVERLAP` need one index rebuild after adding the template values.
> - [8.14.3 → 9.0.0](docs/upgrading_en.md#upgrading-from-8143-to-900): with `ENABLE_WEB_SEARCH=true`, `.env` must set `WEB_SEARCH_ENDPOINT`; with `deploy/`, `deploy/.env` also needs `SEARXNG_SECRET`; `OLLAMA_API_KEY` and the other web settings are removed.
> - [7.0.0 → 8.0.0](docs/upgrading_en.md#upgrading-from-700-to-800): `.env` gains the required `LOG_DIR`; the provider settings are removed from `.env`, and document summaries and OCR of scanned PDFs use the shared connections chosen under "Admin → System models" (both are "not set" after upgrading); `GET /api/tags` is replaced by `GET /api/chat/models`.
> - [6.0.0 → 7.0.0](docs/upgrading-legacy_en.md#upgrading-from-600-to-700): chat uses each account's API connections, so every account (admins included) needs a personal connection or a shared connection opened to it; `POST /api/chat/send` must include `connection_id` and `model_name`; `PUT /api/auth/me` no longer changes passwords.
> - [5.0.0 → 6.0.0](docs/upgrading-legacy_en.md#upgrading-from-500-to-600): `.env` gains the required `SKILLS_DIR`, the domain profile gains two required fields, and the Azure OpenAI settings are renamed to Microsoft Foundry.
> - [4.0.0 → 5.0.0](docs/upgrading-legacy_en.md#upgrading-from-400-to-500): `.env` gains 10 required settings (including `TOOL_SECRETS_KEY`, which each deployment generates), the compose PostgreSQL is accessed through a non-superuser account, and the backend packages are reinstalled from the new `requirements.txt`.
> - Earlier releases: [3.0.0 → 4.0.0](docs/upgrading-legacy_en.md#upgrading-from-300-to-400) (RSA keys become mandatory, compose needs `POSTGRES_PASSWORD`) and [2.x → 3.0.0](docs/upgrading-legacy_en.md#upgrading-from-2x-to-300).

---

## [Unreleased]

## [2026.12.3] - 2026-12-27

### Added

- **Cloudflare Workers AI support**: API connections have a new provider, `cloudflare`. Models can be fetched from the API, and the reasoning effort is mapped per model. For setup, see [Connecting Cloudflare Workers AI](docs/configuration_en.md#connecting-cloudflare-workers-ai).
- **OpenRouter, Perplexity, and Groq support**: API connections have three new providers, `openrouter`, `perplexity`, and `groq`. When a model refuses the chosen reasoning effort, a nearby one is sent instead, and OpenRouter uses only providers that do not collect user data. For setup, see [Connecting OpenRouter, Perplexity, or Groq](docs/configuration_en.md#connecting-openrouter-perplexity-or-groq).
- **Connections to compatible APIs can leave out the reasoning effort**: for services that refuse requests because of `reasoning_effort`, such as models that accept only some levels. It is off by default, and existing connections do not change. See [API connections](docs/configuration_en.md#api-connections).

### Fixed

- **Tool calls that are not numbered from 0, or that have no arguments, no longer break the answer**: streamed tool calls are put back together by the number the model gives them, and a call without arguments goes back to the model as `{}`.
- **The reason is always visible when saving an API connection fails**: when you save from the lower part of the form, the error message now scrolls into view.

## [2026.12.2] - 2026-12-25

### Changed

- **Web pages made by the research assistant display and work in the preview**: the tool description now asks for all styles and scripts in one file, without a CDN unless the user asks for one, and without `alert`, `confirm`, `prompt`, or a form's `submit` event; prototypes with several roles show them side by side, interface text defaults to Traditional Chinese, and the main flow is walked through before saving. When a page still uses something the preview blocks, or is blank because `<style>` was not closed, `check.problem` in the tool result lists each one and tells the model to fix it before reporting; what a page uploaded by the user already had is left alone.
- **The web page preview names the sites it did not load from**: when a page loads styles, images, scripts, or data from other sites, the preview lists them above the page instead of only showing an unstyled page. The preview JSON of web page files has a new `outside_hosts` field.

### Fixed

- **Long files are no longer rewritten over and over because of a small model slip**: when the model creates a web page without a filename, the file is named after the page title; a tool call whose arguments are incomplete because the reply reached the output token limit is no longer run, and the model is told to write a shorter version first and add the rest in steps (Claude and models on the Responses API still report an error).

## [2026.12.1] - 2026-12-25

> [!IMPORTANT]
> Every installation needs `EMAIL_ENABLED` in `.env` before upgrading (`false` if you do not need email); without it, the backend does not start. With `deploy/`, also add `FRONT_PROXY_IP` to `deploy/.env` (leave it empty when no reverse proxy is in front); without it, `docker compose` refuses to start. Update the frontend and the backend together. All four containers are created again, and database columns and indexes are added automatically. MCP servers whose OAuth client an admin entered need their issuer filled in, and imported Arazzo workflows must be imported again. See the [upgrade guide](docs/upgrading_en.md#upgrading-from-2026120-to-2026121) for the steps.

### Added

- **Claude Opus 5.6, Fable 5.2, and Sonnet 5.6**: included in the models filled in for a new Claude connection, with the highest reasoning efforts available; on the official API, Anthropic retries a declined request on the model it recommends.
- **`FRONT_PROXY_IP`**: when a reverse proxy is in front, enter the address it connects from. The backend then knows each user's real address and whether HTTPS is used, so rate limits and login throttling are no longer shared by everyone, and HTTPS deployments can complete MCP OAuth authorization.
- **Optional email service**: with `EMAIL_ENABLED=true` and a mail server, users verify their email address first when registering, then set the user name and password from the link in the letter. A changed address is confirmed from the new mailbox, and the previous one gets a notice. Existing accounts are marked as unverified and keep working, and their users can send a verification letter from the profile page. `scripts/send_test_email.py` sends a test letter to check the settings; see [Sending email](docs/configuration_en.md#sending-email).
- **A separate log for admin operations**: admin operations are now written to `security-admin.log`, apart from the other security events; programs that read `security.log` need a change. `GET /health` gains `security_log`, which reads `failing` when the log cannot be written.
- **Differences after MCP rediscovery**: added, changed, and removed tools, resources, and prompts are listed in the MCP section. When something was added or changed, a server that had approval turned off goes back to asking for approval.
- **Previews can be retried**: a failed file preview has a "Retry" button, and a single failed PDF page can be reloaded on its own. When a page breaks, a message appears in its place instead of a blank screen.
- **More security events**: MCP discovery and the start of an authorization, tests of API and MCP tools, tool calls that were not asked about because of "Allow for this question" or a skill's pre-approval (`TOOL_APPROVAL_SKIPPED`), and skill pre-approval that switched off by itself (`SKILL_PREAPPROVAL_REVOKED`) are written to the security log, and approval records now name the item.

### Changed

- **`EMAIL_ENABLED` is a new required setting**: add it to `.env` in every installation. With `false`, registration works as before.
- **Changing the email address on the profile page**: users can change it themselves and enter their current password to do so. Wrong passwords share the failure counts of logins.
- **Sign-in state**: signing out ends every token of that session and sends the other tabs of the same browser back to the login page. A network interruption or a busy server while a token is refreshed no longer signs the user out. When an account is disabled, its password is changed, or an API connection is withdrawn, an answer in progress stops within about 3 seconds and is not saved.
- **Login throttling and registrations**: when failures from one address for one account reach the threshold, only that address is paused for that account; the whole account is paused only after five times as many failures across all addresses, and the threshold for one address across all accounts stays the same. A wrong current password when changing the password counts too. Each address can register at most 100 times per hour, and each account can change its email at most 20 times per hour.
- **Usernames and emails are unique regardless of case**: accounts that differ only in case can no longer be created, and signing in still needs the original spelling. Existing accounts of this kind can still sign in; the backend lists them in the log when it starts, so that an admin can give them different usernames or emails.
- **Edits send only the fields that changed**: two admins who change different fields of a user, API connection, MCP server, or API tool no longer overwrite each other. If someone else changed an access list in the meantime, you are asked to open it again.
- **Choose which hosts receive the token when importing OpenAPI**: only the specification's own host is ticked by default. When a tool's host, protocol, or port changes, its stored credentials are cleared and must be entered again. Specifications cannot use YAML aliases (`*name`).
- **Arazzo workflows and tool names**: workflows imported earlier ask before they run, even if they are set not to require approval, until they are imported again. A custom tool's name cannot match a built-in tool or start with `mcp_`; existing tools with such names are no longer offered to the model and must be imported or created again.
- **MCP OAuth shows the issuer and the host of the authorization page first**, and goes there only after you confirm. The existing authorization stays valid until the new one is complete, but changing the URL or the OAuth settings, including filling in the issuer, clears it at once. After a server's transport, command, arguments, or URL changes, it must be discovered again before use; when the scheme, host, or port of its URL changes, its stored header credentials are cleared and must be entered again.
- **Number and names of MCP tools**: each server can have at most 128 tools, and the rest are skipped. The tool definitions of all enabled servers together can have at most 120,000 characters, and tools that do not fit are not offered to the model. Tools that end up with the same name get an 8-character suffix.
- **Skill pre-approval switches off by itself**: it is turned off when an API or MCP tool that the skill lists changes, until an admin turns it on again. Updating a skill whose bundled files changed also turns off script execution. The YAML at the top of `SKILL.md` cannot use aliases and is limited to 16,384 characters; skills that break these rules must be rewritten and uploaded again.
- **"Allow for this question" covers less**: for skill scripts, MCP resources, and MCP prompts it applies to that one item only; another item asks again.
- **`BLOCK_WEB_TOOLS_AFTER_KB` covers more content**: when it is on, the web tools are also no longer used after a custom API, MCP, or a skill script was used, or conversation files were listed or edited, within the same question.
- **Storage now counts all messages, answers, and research steps**: the 200 MiB per user used to count only attachments and conversation files. Users close to the limit need to delete conversations or files first.
- **Text in knowledge base documents is limited**: files whose extracted text is longer than `MAX_FILE_SIZE_MB` × 1,048,576 characters cannot be uploaded, except data files that are split into records. Such documents already in the knowledge base can still be searched, but cannot be reindexed.
- **Long answers are formatted in the background**, so the page does not freeze. External links in answers show their actual host name, and approval cards mark invisible characters.
- **Creating and editing CSV files follow one rule to keep text from becoming a formula**: content such as `-3°C`, `+8 hours`, and phone numbers stays as it is.
- **Programs that call the API need to be adjusted**: `PUT /api/auth/me` needs `current_password` to change the email address. Each item of a `422` contains only `type`, `loc`, and `msg`, without the submitted content, and at most 20 items are listed. `POST /api/auth/refresh` returns `503` for an internal server error; only `401` means the user has to sign in again. When filling in `oauth_client` for an MCP server, send `client_issuer` as well. The [upgrade guide](docs/upgrading_en.md#programs-that-call-the-api-themselves) lists the rest.
- **Stopping the service waits at most 5 more seconds**: unfinished answers are not saved. Documents whose indexing was not finished are indexed in the background after the next start.

### Fixed

- **Claude Haiku 4.5 works under its dated name**: choosing `claude-haiku-4-5-20251001` from the model list no longer fails because of an unsupported reasoning effort.
- **Unquoted times in YAML stay as written**: `12:30` no longer becomes 750.
- **Deleting a document while the index is being rebuilt**: the other documents finish as usual, and the deleted one is no longer listed as failed.
- **Answers with unusual line separators (U+2028, U+2029, U+0085) no longer lose text**.
- **Tags in a file stay as they are when the research assistant edits it**, instead of turning into escaped text such as `&lt;`.
- **Nullable OpenAPI and MCP parameters have the right type**: a parameter that lists `null` first is no longer treated as text.
- **Editing shared connections and access lists starts from the latest content** instead of overwriting it with old data.

### Security

This release strengthens AskMiao based on the full security audit of 2026-12-24. Updating soon is recommended.

- **Untrusted content has processing limits everywhere**: uploaded files, web pages, API specifications, and responses from MCP servers and model endpoints are limited in size, count, nesting depth, and time. Going over a limit fails only that operation. The limits are listed under [Resource limits](docs/configuration_en.md#resource-limits).
- **Shared resources have limits per user**: this covers file parsing, text recognition, attachments in progress, reconnections, connection tests, and address lookups. Requests over a limit wait or are asked to try again later. Each user can have at most 20 personal API connections; users who already have more can keep using them.
- **Document parsing processes cannot use the network at all**: on Linux, UDP and DNS lookups are now blocked in addition to TCP, and the kernel does not need Landlock support for this.
- **Parsing processes are no longer shared between users**: a process that has handled a file is used only for the same user's later files, and another user gets a new one prepared in the background.
- **Opening a URL found in content needs approval once internal data has been read**: after a question has read the knowledge base, an attachment (those of earlier questions included), or an external tool's result, the research assistant shows an approval card before it opens a URL that appears only in the text of a web page or document; after a denial, the same site is not asked about again in that question. URLs you typed, search results, and links attached to knowledge base records are not asked about. Clients that handle `approval_required` themselves will see a new `kind`: `web_link`.
- **Sign-in is checked before an upload is read**: the paths for sending messages and for uploading documents and skills return `401` without reading the body when there is no valid sign-in. Uploads that are too slow are cut off with `408`, and too many large messages sent at the same time get `429`.
- **Token revocation works per session**: using a refresh token again more than 30 seconds after it was exchanged ends the session on that device; other devices are not affected.
- **Credentials go only to the intended hosts**: imported API tools send credentials only to confirmed hosts, and workflows send them only to the host of the first step that needs authentication.
- **API tool parameters are checked against their declaration**: path values that break the rules and undeclared fields and objects are rejected instead of being sent.
- **MCP OAuth authorization is bound to the admin, the server, and the issuer**: if any of them changes during authorization, it is no longer valid, and tokens are used only for the server they were issued for.
- **Harder to impersonate the system**: more of the role markers used by models are neutralized, and URLs that appear only in the text of web pages or documents are read at most 20 times per question.
- **Web page preview links open only in the browser that requested them**: they do not work when sent to someone else.
- **Database errors no longer put stored data in the logs**: the backend and the `postgres` container record only the error code and a summary.
- **Logs take up a limited amount of space**: the four containers in `deploy/docker-compose.yml` now name the `json-file` logging driver and each keep about the last 50 MB. Exception messages, paths, and user agents are shortened, and repeated events within a short time are counted together.

## [2026.12.0] - 2026-12-23

> [!IMPORTANT]
> Update the frontend and the backend together: getting a web page preview token now requires the new `run_scripts` field. After the upgrade, letting the tools a skill lists skip approval is off for every existing skill. `.env` and `deploy/.env` need no changes, and the database column is added automatically; see the [upgrade guide](docs/upgrading_en.md#upgrading-from-1200-to-2026120) for the steps.

### Added

- **The security log now covers conversations, the vector store, and approvals**: an admin listing, viewing, or deleting other users' conversations writes `ADMIN_CONVERSATIONS_LISTED`, `ADMIN_CONVERSATION_READ`, and `ADMIN_CONVERSATION_DELETED` (without titles or content), and clearing or reindexing the vector store writes `ADMIN_VECTOR_STORE_CLEARED` and `ADMIN_VECTOR_STORE_REINDEXED`; a non-admin calling an admin endpoint writes `ADMIN_ACCESS_DENIED`, reusing a refresh token writes `REFRESH_TOKEN_REUSED`, and the outcome of a tool call approval writes `TOOL_APPROVAL_RESOLVED`.

### Changed

- **Versions are now year.month.number**: this release is `2026.12.0` and follows 12.0.0. The month has no leading zero, and the number starts at 0 each month; earlier version numbers and tags stay as they are.
- **Web page previews no longer run scripts by default**: when a page has scripts, the preview says so and offers "執行腳本" (run scripts), to be clicked only for pages you trust. The body of `POST /api/chat/files/{file_id}/view-token` gains the required field `run_scripts`, so programs that call this endpoint themselves need to change too.
- **Tools listed by a skill now need approval by default**: `allowed-tools` in `SKILL.md` no longer skips approval on its own. For a skill you trust, an admin can turn on "技能列出的工具免核准" (tools the skill lists skip approval) on the AI Tools page (`preapprove_tools` in `PATCH /api/skills/{skill_id}/settings`); it is off for every existing skill after the upgrade.

### Security

- **Attachments, web pages, and knowledge-base content can pass for system or user messages less easily**: attachments and the knowledge-base catalog now have untrusted-data markers too, and hidden characters, forged markers and system messages, and model role tokens in the content are neutralized before it reaches the model; the descriptions of custom API tools, MCP tools, and skills get the same treatment, MCP tools whose parameter names contain spaces or punctuation are skipped, and parameter options that have unusual punctuation or are too long are shown under an alias and turned back into the original before the tool runs; picking one of the research assistant's own options no longer makes a URL in it count as supplied by the user.
- **Web page previews are isolated more completely**: with scripts off, the page does not connect to any external site.
- **Replies on personal API connections have size and time limits**: on connections that non-admins set up themselves, one reply is limited to 32 MiB and 30 minutes, and compressed replies are refused; on every connection one reply is limited to 2,000,000 characters and 128 tool calls, and receiving stops as soon as it goes over. See [resource limits](docs/configuration_en.md#resource-limits) for every limit.
- **Log entries cannot be forged and are harder to flush out**: control characters in messages are always escaped and every line of a stack trace is prefixed; an invalid access token writes a single line, requests blocked by the rate limit no longer write one access log line each, and HTTP requests that cannot be parsed write at most one line a minute; login throttling, failed registrations, token refreshes, and denied admin calls repeated within a short time are merged into a summary.
- **Logs leave out content that does not belong there**: a failed login records only the names of existing accounts, database errors leave out parameter values, and model request URLs and the nginx access log leave out query strings; logout events now have the user id, and a logout that revokes no token is no longer recorded.
- **Document parsing is further separated from the backend**: parsing processes get only the environment variables they need, without the database connection or the encryption key; on Linux kernels with Landlock they can read only the program and the files handed to them, and cannot run other programs or open TCP connections; the backend reads what they return as data only.
- **Every response carries the security headers**: errors, rate-limit responses, and CORS preflight responses now have them too, along with `Cache-Control: no-store`; an exception that an endpoint does not catch now returns JSON with an error code instead of plain text.
- **Image decoding and creating conversation files moved to separate processes**: they share the time and memory limits of document parsing, and an image with too many pixels is reported as over the limit.
- **Claude-compatible connections do not follow redirects**: the key is never sent on to another host, as with the other providers.
- **Container permissions are tighter**: all four containers in `deploy/docker-compose.yml` are barred from gaining new privileges, and the backend drops every Linux capability and no longer receives the database admin password or the SearXNG secret, which it does not need. `deploy/.env` needs no change.

## [12.0.0] - 2026-12-22

> [!IMPORTANT]
> With `deploy/`, add `BACKEND_MEMORY_LIMIT` to `deploy/.env` before upgrading, or `docker compose` refuses to start; see the [upgrade guide](docs/upgrading_en.md#upgrading-from-1110-to-1200) for the steps. The database schema and the API format do not change.

### Security

- **Documents are now parsed in separate processes that are killed past a time or memory limit**: this covers chat attachments, knowledge-base uploads, file previews, and the file tools. A chat attachment gets at most 60 seconds and 1 GiB, and an admin upload 600 seconds and 2 GiB. Past a limit only that file goes unread, and the backend keeps running. See [resource limits](docs/configuration_en.md#resource-limits) for every limit.
- **The backend container now has a memory limit**: `deploy/docker-compose.yml` adds the required variable `BACKEND_MEMORY_LIMIT`. Before upgrading an existing deployment, add it to `deploy/.env`, for example `BACKEND_MEMORY_LIMIT=6g`; without it `docker compose` refuses to start. See the [deployment guide](docs/deployment_en.md#2-generate-deployenv) for how to size it.

## [11.1.0] - 2026-12-21

### Added

- **The security log now covers knowledge-base, API tool and MCP changes**: uploading documents, editing or regenerating summaries, deleting documents and rebuilding the index write `ADMIN_DOCUMENT_UPLOADED`, `ADMIN_DOCUMENT_SUMMARY_UPDATED`, `ADMIN_DOCUMENT_DELETED` and `ADMIN_INDEX_REBUILT`, with `ADMIN_DOCUMENT_DELETE_FAILED` and `ADMIN_INDEX_REBUILD_FAILED` when a deletion or rebuild fails; creating, editing, enabling or disabling, deleting and importing custom API tools and MCP servers write `ADMIN_API_TOOL_*`, `ADMIN_API_TOOLS_IMPORTED` and `ADMIN_MCP_SERVER_*`; clearing MCP OAuth authorization writes `ADMIN_MCP_OAUTH_REVOKED`, and enabling or disabling a skill writes `ADMIN_SKILL_SETTINGS_UPDATED`. Edit events list only the names of the fields that changed, never URLs, headers, environment variables or credentials. Before, these actions left only the request path in `app.log`, and a deleted document did not show who deleted it.

### Security

- **Passwords no longer need upper- and lowercase letters and a digit; common passwords are rejected instead**: registration, password changes, and admin account creation and password resets accept any 8 to 256 characters (leading and trailing spaces do not count toward the minimum) unless the password is in the UK NCSC list of the 100,000 most used passwords (only its 46,483 entries of 8 or more characters, compared case-insensitively), meeting OWASP ASVS 5.0 requirements 6.2.4 and 6.2.5 (L1). Existing passwords are not affected.
- **The token revocation list is stored in the database and survives restarts**: logged-out tokens and used refresh tokens are recorded in a new `revoked_tokens` table (SHA-256 hashes and expiry times only), created automatically at startup. The list used to live in process memory, so a backend restart such as a deployment emptied it and logged-out tokens worked again until they expired (ASVS requirement 7.4.1, L1). `MAX_REVOKED_TOKENS` is removed and `MIN_PASSWORD_CHARS` is added.

## [11.0.2] - 2026-12-16

### Added

- **The intro video has its own watch page at `film/`**: the player is on the page from the start, with chapters and the full transcript, and chapter links of the form `?t=seconds` start playback at that point. The video section on the intro page links to it, and the sitemap lists it. Deployment generates a `VideoObject` with a `Clip` per chapter for the watch page and reads the duration from the MP4 file; it fails if the watch page and the intro page disagree on the video, chapters, or transcript.

### Changed

- **The intro site's video is replaced by a new 88-second cut**: the product footage was captured from a running 11.0.1 demo instance and shows cited answers, two-track retrieval, honest no-result answers, agent mode, answers that keep generating after the tab is closed, and tool approval; the chapters and transcript match the new cut. The previous 75-second video moves to the Traditional Chinese README.
- **The intro page preloads the Geist Mono font**: like Geist, it starts downloading before the first paint, so the page no longer swaps fonts and re-lays out text after loading. In Lighthouse mobile runs with real 4x CPU throttling, four runs each, total blocking time drops from 629–669 ms to 409–468 ms; Lighthouse's default simulated measurement shows no clear difference. The intro page's video poster also has a 960-pixel-wide version that loads when a phone screen does not need the full size.

### Fixed

- **Attachments could not be added to a chat when AskMiao was opened over HTTP**: choosing, dropping or pasting a file did nothing, and the browser console showed `crypto.randomUUID is not a function`. Browsers only provide `crypto.randomUUID` over HTTPS or on localhost, so it is missing when AskMiao is opened over HTTP at a LAN address. Attachment ids now come from an incrementing counter, so attachments work over HTTP too.
- **The intro video lost its left and right edges in fullscreen**: the video kept the page's `object-fit: cover`, so on screens taller than 16:9 (such as 16:10) it was scaled to fill the height and cropped at the sides. In fullscreen it now shows the whole frame with bars above and below.
- **The README hero screenshot was squashed horizontally on GitHub**: the image set both width and height, so in layouts narrower than 1440px the width shrank while the height stayed at 900px. The height is removed and the screenshot keeps its aspect ratio.

## [11.0.1] - 2026-12-05

### Fixed

- **`web_fetch` got only breadcrumbs or contact details from some sites, not the body text**: some site templates (for example WordPress Enfold) put only breadcrumbs in the first `<main>`, or only contact details in `<main>`, with the body text outside it. Before, any `<main>` with text was taken on its own, so the model concluded the page had no content. Now `<main>`, `role="main"`, or `<article>` is taken on its own only when it holds the page's longest block of text or at least half of the page's text (not counting `<title>`); otherwise the whole page is read with the navigation, sidebars, header, and footer skipped. The passages attached to search results work the same way. On 8 ordinary pages, including Wikipedia, the Python docs, GitHub, and BBC, the text read is the same as before.
- **Page text was full of 「-->」**: tags commented out inside HTML comments were not skipped, leaving 「-->」 in the text. Whole comments are now skipped, and `<title>` gets a line of its own instead of running into the text next to it. Knowledge-base HTML uploads use the same conversion, so their text changes at the next reindex.
- **`web_fetch` said 「遭安全防護拒絕」 (blocked by security checks) for PDFs and sites that refuse the request**: PDFs, other binary files, and HTTP errors from the site (such as 403) shared one message, 「該網址遭安全防護拒絕、不是網頁或格式無效」, so the model told the user a PDF was refused. They are now reported separately as 「這個網址是 PDF 檔，不是網頁，無法讀取 PDF」 (a PDF, which cannot be read), 「這個網址是二進位檔案，不是網頁或文字，無法讀取」 (a binary file), and 「網站回傳 HTTP 403，沒有提供頁面內容」 (the site returned HTTP 403), and they are logged at WARNING instead of ERROR. Other causes, such as redirects or an SSRF rejection, keep the old message.

## [11.0.0] - 2026-12-05

> [!IMPORTANT]
> The behavior of [`POST /api/chat/send`](docs/api/chat_en.md#post-apichatsend) changes incompatibly. `.env` and the database need no changes, and deployments that only use the built-in chat page upgrade as usual. Clients that call this API themselves should follow the [upgrade guide](docs/upgrading_en.md#upgrading-from-1001-to-1100):
>
> 1. Closing the connection no longer stops the answer; to stop it, call `POST /api/chat/conversations/{conversation_id}/generation/stop`.
> 2. Streams gain the `stopped` terminal event; when the model connection drops and no answer text was produced, the stream sends `error` instead of ending with `done` and an error sentence.
> 3. A message sent while the conversation is generating gets `409`.

### Added

- **Every conversation has its own URL**: an open conversation lives at `/chat/<conversation id>`, so reload, back and forward, and bookmarks return to the same conversation. An id that does not exist or belongs to someone else shows 「找不到該對話」 and returns to a new conversation.
- **The sidebar shows the state of each conversation**: a spinner on the conversation that is generating, an attention dot on one that waits for your answer or approval, and a 「有新的回答」 dot on an answer that finished while you were elsewhere, cleared when you open it. A new conversation appears at the top of the sidebar as soon as its first question is sent, instead of when the answer ends.
- **While you are in another conversation, the line under the input box names the one still generating**: it offers 「回到該對話」 and 「停止產生」, and says so when that conversation waits for your answer or approval.
- **An answer keeps generating on the server after the tab is reloaded or closed**: a background task on the server now generates the answer, and the connection only receives it. Opening the page again follows the answer that is still generating: it replays what was generated so far and then continues, and the cards that wait for your approval or your answer come back. When the network drops, the chat page reconnects by itself (after 1, 2, and 4 seconds), shows 「重新連線」 when it cannot, and tries once more when the browser is back online. Three endpoints are new: [`GET /api/chat/generations`](docs/api/chat_en.md#get-apichatgenerations) lists your answers that are generating, [`GET /api/chat/conversations/{conversation_id}/generation`](docs/api/chat_en.md#get-apichatconversationsconversation_idgeneration) follows one and replays it, and [`POST /api/chat/conversations/{conversation_id}/generation/stop`](docs/api/chat_en.md#post-apichatconversationsconversation_idgenerationstop) stops it. Answers in progress live in the backend process's memory; a backend restart ends them without storing anything.
- **Outside the chat page, the 「聊天」 item in the navigation bar shows the state**: a spinner while an answer is generating, an attention dot while it waits for your answer or approval, and a 「有新的回答」 dot when an answer finished elsewhere. The spinner and the attention dot survive a reload.
- **When the model connection drops halfway through an answer, the text so far is kept and marked**: 「產生途中模型連線中斷，這則回答可能不完整（錯誤代碼：…）。」 appears under the answer with 「重新產生」, and stays after a reload. The `done` event and message objects gain `incomplete` and `error_id`. Before, a bracketed error note was appended to the answer text.
- **A question without an answer can be regenerated in place**: after an answer was stopped or the model connection failed, a notice with 「重新傳送」 appears under the question, and a stopped answer offers 「重新產生」. Regenerating does not store the question a second time: [`POST /api/chat/send`](docs/api/chat_en.md#post-apichatsend) gains `retry_message_id`, which accepts only the newest user message in one of your own conversations and otherwise returns `404` or `409`. It is also accepted when only answers marked incomplete follow the message; the new answer replaces them.
- **An answer that stops at the model's output length limit is marked**: 「這則回答達到模型的輸出長度上限，內容可能不完整。」 appears under the answer and stays after a reload. The `done` event and message objects gain `truncated`. Before, this was only written to the server log.
- **Each conversation keeps its own draft**: text and attachments typed halfway are still there when you come back from another conversation. Before, all conversations shared one draft.

### Changed

- **Dropping the connection no longer stops the answer**: before, the backend stopped generating when the client closed the `POST /api/chat/send` connection. The answer now keeps generating and is stored; to stop it, call `POST /api/chat/conversations/{conversation_id}/generation/stop`. A stopped answer is not stored, and the stream ends with the new `stopped` event. The stream now always ends with exactly one of `done`, `error`, or `stopped`. The limit of 2 concurrent answers per user is released when the answer ends, not when the connection closes. Clients that call this API themselves and cancel by closing the connection must call the stop endpoint instead.
- **When the model connection drops and no answer text was produced, the error sentence is no longer stored as an answer**: `POST /api/chat/send` sends an `error` event and ends, no assistant message is stored, and the page shows the error with 「重新傳送」. Before any tool ran, the message is `模型連線中斷，這次沒有產生回答。請稍後重新傳送，或改用其他模型（錯誤代碼：…）`; after tools ran (including messages that start with `/skill`), it is `模型連線中斷，這次沒有產生回答。中斷前已經執行過工具，重新傳送會再執行一次；有建立或修改檔案時，請先到「對話檔案」確認（錯誤代碼：…）`. Before, an error sentence (for example `在執行自主研究時遇到連線異常（錯誤代碼：…）`) was stored as the answer and the stream ended with `done`. Clients that call this API themselves must handle `error` for this case; `scripts/evaluate_answers.py` and `scripts/evaluate_agent.py` record such a failure as an error instead of a wrong answer, which matters when comparing pass rates across versions.
- **An OpenAI Responses API response that stops at the output length limit keeps its text and is marked as truncated**: before, the whole call counted as failed. This applies only when `incomplete_details.reason` is `max_output_tokens`, there is text, and there is no tool call; other incomplete responses still fail.
- **One answer at a time per conversation**: sending a message to a conversation that is generating returns `409` (`這個對話正在產生回答，請等它完成或先停止`), and the message is not stored. The backend first waits up to 2 seconds (`CONVERSATION_BUSY_GRACE_SECONDS`) for the previous answer to release, so resending right after a stop or a reload is not rejected. Before, two tabs could generate in the same conversation at once and their messages interleaved. On a `409` the chat page keeps the draft and reloads the conversation, and follows the answer if that conversation is still generating. The limit lives in the backend process's memory and is not shared across processes.
- **The delete-conversation and delete-file confirmations and the conversation files list are popovers anchored to their buttons**: they no longer use a centered dialog that dims the whole page, and the result notice after deleting a file is no longer hidden under a backdrop.
- **Result notices appear at the top of the page**: on phones they no longer cover the row with the send button.
- **Attachments are checked the same way everywhere**: picking, pasting, and dropping files all use one extension list, and a file that is unsupported, too large, or unreadable is named in the message.
- **Wording on the chat page is consistent**: 「你」 for the user, 「傳送」 for sending a message, and 「AI」 for the assistant.
- **The system prompts no longer open by stressing 「組織內部」 (internal to the organization)**: in verification mode the role changes from 「組織內部的研究助理」 to 「研究助理」 and 「查組織的知識庫」 to 「查知識庫」; agent mode's 「查組織的知識庫」 also becomes 「查知識庫」. The other rules (search the knowledge base first, how to reword a search that found nothing, do not fill gaps with general knowledge presented as the organization's rules) are unchanged. The answer evaluation was not rerun for this change.

### Fixed

- **Switching to another conversation mid-answer and back lost the partial answer**: only the question remained, the hint still said an answer was generating, and there was no stop button; approval and question cards disappeared too, so the answer hung until the timeout. The answer now continues on screen, the cards remain, and stopping works.
- **Leaving for another page mid-answer and coming back lost the generating state**: a second message could then be sent, and the two exchanges interleaved. Returning to the chat page now opens the conversation that is generating.
- **A follow-up sent right after the first answer of a new conversation was split into a second conversation**: until the conversation list reloaded, the follow-up counted as another new conversation. The conversation id is now known when the answer starts.
- **After deleting the conversation that was generating, messages still could not be sent**: deleting now stops the answer first.
- **After a reload, the card of a deleted conversation file still offered preview, download, and delete**: only a click revealed 「可能已被刪除」. The card now shows the file as deleted. Each message from `GET /api/chat/conversations/{conversation_id}/messages` gains `deleted_file_ids`.
- **In a short window, the bottom edge of the input box and its hint were cut off in a new conversation**: at about 600px of window height the welcome area did not shrink and pushed the input box out of view. The welcome area now shrinks and scrolls, the logo is hidden below 680px of window height, and a new conversation always starts at its title.
- **At phone width, the reasoning effort menu squeezed the model name**: at 375px the menu took half the row and the model name was cut. The narrow layout now shows a short label such as 「標準」; the options in the open menu are unchanged.
- **Clicks were ignored until a page or conversation transition finished**: buttons and links clicked during the animation (about 0.3 to 0.5 seconds) did nothing. A press now ends the animation at once and the click takes effect. This needs `document.activeViewTransition` (Chrome and Edge 142, Firefox 147, Safari 26.2 and later); older browsers keep the previous behaviour.
- **Double-clicking the send button sent the message and stopped it at once**: the send button turns into the stop button in place, and the second click landed on it.
- **Pasting from Excel or Word attached an image and dropped the text**: when the clipboard holds both text and an image, the text is pasted.
- **Dropping a file outside the input box made the browser open the file and leave the chat page**: files can now be dropped anywhere on the page.
- **The whole message was rebuilt at the moment the answer finished**: the message had different identities while streaming and afterwards, so expanded sections inside it could collapse.
- **When the model produced nothing, 「AI 正在分析」 stayed forever**: the message now shows 「這次沒有產生回答。」 with 「重新傳送」. A working indicator also shows between two tool calls.
- **A failed model list load looked like no model was configured**: it now shows the failure with 「重新載入」.
- **After 「開啟新對話」 keyboard focus stayed on the button**: it now moves to the input box. The sidebar order also updates as soon as a message is sent.
- **Stopping an answer or a client disconnect logged `Task was destroyed but it is pending` on the backend**: when the wait for the model was cancelled, the task that relays its text was not cancelled with it.
- **The marker that slides to the current page covered the text when switching pages**: when moving left (for example, from the rightmost item to the leftmost one), the icons and labels of the items the marker passed over, and of the destination item, were hidden until the animation ended; the same happened to the destination item when coming from the profile page. Moving right was not affected. During the transition, layers stack in the order they were painted before the switch, which sometimes put the marker above the text. The icons and labels of the navigation items now always stack above the marker during the transition (`view-transition-class` with `z-index`). Browsers without `view-transition-class` (Chrome and Edge 124, Safari 18.1 and earlier) keep the previous behaviour.

## [10.0.1] - 2026-12-05

### Fixed

- **The top navigation bar shifted sideways when switching pages**: the chat page has no page scrollbar while the other pages do, so at desktop widths the right-aligned navigation buttons and avatar moved about 10px as the scrollbar appeared or disappeared. Every page now reserves room for the scrollbar (`scrollbar-gutter: stable`), so the navigation stays in the same place on every page; the chat page gets an empty strip about 10px wide on the right, in the background colour. While a dialog or the chat drawer is open, the room is not reserved, because the backdrop cannot cover it and would leave a bright strip on the right; the page behind the backdrop then moves about 10px right, as it already did on scrolling pages before this fix. The marker that slides to the current page also no longer grows taller and shrinks back: the items differ in width, so the 36px marker reached about 43px during the animation.

## [10.0.0] - 2026-12-04

> [!IMPORTANT]
> This release adds 7 required settings, and the backend does not start until `.env` has them. Follow the [upgrade guide](docs/upgrading_en.md#upgrading-from-911-to-1000):
>
> 1. Add the no-data floor `RERANK_BEST_RELEVANCE_THRESHOLD=0.065`.
> 2. Make sure `.env` has `TOP_K`, `RERANK_TOP_K`, `FINAL_K`, `RERANK_WEIGHT`, `CHUNK_SIZE`, and `CHUNK_OVERLAP`; a `.env` made from the template or by `deploy/gen-env.sh` already does. Deployments that left out `CHUNK_SIZE` and `CHUNK_OVERLAP` need one index rebuild after adding the template values.
> 3. The code defaults of `RATE_LIMIT_PER_MINUTE`, `MAX_FILE_SIZE_MB`, `CPU_BATCH_SIZE`, and `ALLOWED_ORIGINS` change; deployments that leave them out of `.env` and want the old behavior should set the old values.

### Added

- **No-data floor `RERANK_BEST_RELEVANCE_THRESHOLD` (required)**: when the highest reranker probability of a knowledge base search is below this, the whole search reports that the knowledge base has nothing relevant, instead of handing low-scoring chunks to the model. With `BLOCK_WEB_TOOLS_AFTER_KB` on, a search for something the knowledge base clearly lacks (such as an outside company) then no longer blocks the web afterwards; if the model searches again in other words and the best chunk reaches the floor, the block still applies. Exact URL and post ID matches are unaffected; once the best chunk reaches the floor, the other chunks are filtered by `RERANK_RELEVANCE_THRESHOLD` as usual. The template value is 0.065. Any floor above the threshold hides some correct chunks that rank first: measured on the queries the model actually sent in the evaluations, 0.065 hid about 1.5% of the positive searches; see [ADR-0009](docs/adr/0009-section-headers-production-rerank-and-extraction-fixes_en.md#follow-up-the-no-data-floor). Near-domain questions whose answers are on the web (such as labour law) are still blocked; this floor does not address them. Add the line to `.env` when upgrading, or the backend does not start; setting it equal to `RERANK_RELEVANCE_THRESHOLD` turns it off.
- `GET /api/admin/rag-config` also returns `rerank_best_relevance_threshold`; the `scripts/evaluate_retrieval.py` report prints the floor it used.
- **Agent mode evaluation**: `scripts/evaluate_agent.py` and the 28-case `eval/agent_golden.jsonl`, covering multi-step tasks that need a plan and a file, subagents, follow-up questions, multi-turn conversations, and organization or personal instructions. Each case gets a conversation in a temporary database and `ask_user` is answered by a simulated user; the report grades task completion and agent behavior (planning, asking, delegating, whether subagent instructions stand on their own, turns). See [Configuration](docs/configuration_en.md#calibrating-the-relevance-threshold).
- The evaluation scripts (`evaluate_retrieval.py`, `evaluate_answers.py`, `evaluate_agent.py`) print the retrieval settings in effect when they start and write them to `retrieval_settings` in the output file. The evaluations read the local `.env`, and the output used to give no way to tell how many rerank candidates or what rerank length limit a run used.

### Changed

- **Rewritten prompts for research mode, agent mode, and subagents**: each rule is written once, and the three share 「根據與查不到時」 (grounding and not found), 「引用」 (citations), and 「資料安全」 (data safety); the web rule is part of the search steps; when nothing is found, the first sentence says so; agent mode gains when to stop, when to ask the user, and how to hand work to subagents; subagents know they cannot see the conversation and how many turns they have. The remaining-budget and forced-answer system messages end with a citation reminder. In research mode, numbers in answers that are not in the cited text dropped from 16 to between 7 and 11 of 384 runs; in agent mode, answers to knowledge base questions passed 188 of 192 instead of 178 (one run each). Reasons and measurements are in [ADR-0010](docs/adr/0010-prompt-rewrite-citation-renumbering-and-agent-evaluation_en.md).
- **Citation numbers start at [1] and run in order**: once the answer is complete, [n] are renumbered in order of first use, and the answer text, `citation` in `sources_detail`, and the stored answer agree; answers no longer start at [6] with no [1]. When the numbers change, `answer_reset` carries the whole renumbered answer (`content`), and the frontend swaps the text on screen in one step.
- **Agent mode finishes its plan**: the `update_plan` description says not to plan requests that take one step, and to mark the last step completed before reporting; while the plan is unfinished, 「計畫目前完成 x/y 步」 ("x of y plan steps done") follows the remaining budget each round. The plan no longer tends to stay at "0/3, first step in progress" after the task is done.
- **Agent mode no longer keeps searching when nothing is found**: after 8 knowledge-base searches that return nothing, or 12 knowledge-base tool calls in total, the knowledge base is closed for the rest of the question (`MAX_AGENT_KNOWLEDGE_MISSES`, `MAX_AGENT_KNOWLEDGE_SEARCHES`). Only knowledge-base searches stop, so the task can still create files and report; the model is asked to report right away only if it searches again after being told to stop. Subagents count on their own, and a subagent started after the main agent has stopped cannot search the knowledge base either. Nothing sent to the model changes before a limit is reached; replaying the evaluations from before the change, no question with an answer reached one. With the 7-miss version, 10 runs of 「查無的辦法」 in the agent set took at most 13 turns instead of 19; with the adopted version, 10 runs of 「發票抬頭要打哪個統編」 never reached a limit and all passed; see [ADR-0011](docs/adr/0011-agent-knowledge-search-guard_en.md).
- Subagents also see how many turns they have left after each round of tool results.
- With vLLM, the forced answer after the budget runs out keeps the tool declarations and sends `tool_choice: "none"`, so the prompt prefix matches the earlier rounds and the prefix cache can be reused.
- **Six retrieval settings are now required**: `TOP_K`, `RERANK_TOP_K`, `FINAL_K`, `RERANK_WEIGHT`, `CHUNK_SIZE`, and `CHUNK_OVERLAP` no longer have code defaults, and their ranges are checked. Three code defaults differed from the template (`CHUNK_SIZE` 800, `CHUNK_OVERLAP` 150, `RERANK_TOP_K` 50) and applied silently when `.env` left them out: on the evaluation corpus, 800-character chunks give an MRR of 0.898 against 0.950 for 300. The template values stay; see [ADR-0009](docs/adr/0009-section-headers-production-rerank-and-extraction-fixes_en.md#follow-up-retrieval-settings-become-required) for the measurements. When upgrading, make sure `.env` has these six lines, or the backend does not start.
- The other code defaults now match the template: `CPU_BATCH_SIZE` 32, `MAX_FILE_SIZE_MB` 10, and `ALLOWED_ORIGINS` with only the two `localhost` origins. `RATE_LIMIT_PER_MINUTE` goes from 60 to 300 in both the template and the code: each page load calls 6 to 10 APIs, so 60 returned `429` to an admin browsing normally.
- The commented OpenVINO reranker examples in `.env.example` are now `CPU` and a length of 512: with the file name and section path added, a 300-character chunk reaches about 255 tokens, so adding the query goes past 256.
- The frontend image uses `nginx:1.30-alpine` (1.27 reached end of life in 2025-06), the database image is `postgres:17.12`, and CI uses Bun 1.4.5.
- Dependency updates: every backend package moves to its newest stable release, for example fastapi 0.165.1, starlette 1.10.0, cryptography 51.0.1, pypdf 7.2.0, sqlalchemy 2.1.9, and langchain-core 1.9.0, plus torch 2.15.0, transformers 5.26.0, sentence-transformers 6.3.0, OpenVINO 2026.5.0, faiss-cpu 1.16.0, and PyMuPDF 2.2. Compared before and after on the evaluation corpus, the chunk and query embeddings and the reranker probabilities and order of 173 questions are the same (OpenVINO checked with both the existing and a freshly converted model, PyTorch reranking on 60 questions), and neither threshold decides differently; PDF text extracted by PyMuPDF 2.2 and pypdf 7.2.0 matches the old versions character for character. PyMuPDF 2.x installs onnxruntime and 5 other packages, but importing PyMuPDF does not load them. mpmath and uuid-utils stay at 1.3.0 and 0.20.0 because sympy and langchain cap them. Every frontend package moves to its newest release, including vitest 5; the build now writes the gzip files with Node's built-in zlib, removing `vite-plugin-compression`, which has not been updated since 2022, with the same output; the `cosmiconfig` override, which no package used any more, is removed. The SearXNG image is now `2026.12.3-44427d4a8`. `pytest.ini` sets the pytest-asyncio fixture loop scope explicitly.
- **Claude connections use API version 2026-10-21**: the `anthropic` package moves to 2.17.0, which sends `anthropic-version: 2026-10-21` instead of 2023-06-01. That version rejects `temperature`, `top_p`, and `top_k`, `document` blocks in assistant messages, and `citations` on user text; AskMiao sends none of them. The new SDK sends the API key as `Authorization: Bearer`; the backend moves it back to `X-Api-Key` before sending, so Foundry and any gateway in front of Anthropic need no configuration change.

### Fixed

- The retrieval flowchart no longer says date matches skip the relevance threshold; since 9.1.0 only URL and post ID matches do.

### Security

- `react-router` 7.18.4 → 7.18.7, fixing GHSA-2rq8-3rm6-2w8f and GHSA-qhgm-jj2j-75wj. Both affect server-side rendering and turbo-stream deserialization; AskMiao is a single-page app that runs only in the browser, so it was most likely not affected.
- Development tools: `cross-spawn` 7.0.6 → 7.1.0 (GHSA-ghv9-86vm-4v8m, GHSA-m6qr-m48x-3xhh, command and argument injection when running batch files on Windows), and `minimatch` updated with eslint (GHSA-g3hv-75wg-m249, GHSA-c859-jr93-m5j4). Neither reaches the production images.
- Claude connections and model discovery fail with an error when no API key is given. Before, the Anthropic SDK fell back to credentials on the backend host (such as the `ANTHROPIC_API_KEY` environment variable or an `ant auth login` profile) and sent them to the API address the user entered, so any signed-in account could obtain the host's key.

## [9.1.1] - 2026-12-02

> [!IMPORTANT]
> If a 9.1.0 index rebuild stored repeated OCR output, run `POST /api/documents/rebuild-index` once after upgrading; see the [upgrade guide](docs/upgrading_en.md#upgrading-from-910-to-911).

### Changed

- **The rebuild-index confirmation sits next to its button**: no more centered dialog that dims the page; after "開始重建" only the button shows progress, and the knowledge base page stays usable during the rebuild.

### Fixed

- **A rebuild still running was reported as failed**: the rebuild-index request answers only when everything is done, so past nginx's 900-second limit it got a 504 and the page said the rebuild failed while the backend kept going (after deploying 9.1.0 on 114, the page showed a failure at 10:40 and the rebuild finished successfully at 11:07); pressing the button again then said a rebuild was already running. A 504 or a 409 now shows a notice that the rebuild is still running and that reloading the page after it finishes shows the result.
- **One page of OCR could hang for over ten minutes and store repeated text as content**: the OCR model call had no overall deadline, and `LLM_TIMEOUT` only counts time without new data, so a model stuck repeating itself kept writing up to its context limit. In the index rebuild after deploying 9.1.0, one page ran for 18 minutes and produced 65,214 tokens, and about 110,000 characters of repeated text were stored, leaving that document with 623 chunks. Each page now waits at most `OCR_PAGE_TIMEOUT_SECONDS` (120 seconds); past that the call is cancelled and the page keeps its text layer, or is marked as failed when it has none. The document summary (AI outline) call had the same problem and now waits at most `DOCUMENT_SUMMARY_TIMEOUT_SECONDS` (120 seconds) before falling back to the rule-based summary.

## [9.1.0] - 2026-12-02

> [!IMPORTANT]
> After upgrading, run `POST /api/documents/rebuild-index` once so chunks get their section paths and PDF page numbers, along with the new numbering and the new PDF and DOCX extraction; see the [upgrade guide](docs/upgrading_en.md#upgrading-from-901-to-910).

### Added

- **Chunks carry their file name and section path**: chunking records the section each chunk belongs to (Markdown headings, DOCX heading styles, law-style 「第 X 章」 and 「第 X 條」, with a PDF's sections carrying over page breaks), and vector search, BM25, and the reranker see "file name > section path" followed by the chunk; what the model reads and the citations are still the chunk's own text, and `search_knowledge_base` also returns `section`. An article chunk that only says "anyone violating the preceding article…" now still carries which law and which article it belongs to. See [ADR-0009](docs/adr/0009-section-headers-production-rerank-and-extraction-fixes_en.md) for the design, the measurements, and why `RERANK_TOP_K=20` and a chunk overlap of 100 stay.
- **PDF chunks record their page**: PDFs are chunked page by page, `search_knowledge_base` and `sources_detail` gain `page`, and citation cards show 「第 N 頁」.
- **The evaluation corpus covers PDF, DOCX, and slash dates**: the built-in corpus adds a three-page PDF with a header and footer on every page and an article running across a page break, a DOCX with heading styles and a table, and an equipment-repair CSV with dates like `2026/03/05`; the retrieval set's negatives grow from 15 to 54 and the answer set's from 17 to 56; the web set gains 4 public labour-law questions close to company policy but answerable only on the web (`web_near_domain`).

### Changed

- **`search_knowledge_base` returns 5 chunks by default** (previously 3), still capped at `FINAL_K`.
- **Date matches are no longer pinned**: when a query contains a date, chunks with that date only join the rerank candidates, sorted by score and subject to the relevance threshold; URL and post ID matches stay pinned.
- **`filter_and_count_records` counts only structured records and Q&A**: passages of ordinary documents such as rules, handbooks, and laws are no longer counted as records, a named document made only of such passages returns an error asking the model to use `search_knowledge_base`, and the parts of one Q&A pair count once.
- **DOCX heading styles become Markdown headings**, which changes `documents.content`, so re-uploading a DOCX uploaded before the upgrade is not flagged as a duplicate.
- **The BM25 index is built from "file name > section path" plus the chunk**, dropping the unused `title`, `source`, and `chunk_index` fields and the stored copy of `content`; the tokenizer rules version goes from 3 to 4, so BM25 is rebuilt from the database chunks on startup.

### Fixed

- **Scanned PDFs with a text stamp were never OCR'd**: a page with more than 5 CJK characters counted as having a text layer, so a 「受控文件 第 1 頁／共 12 頁」 stamp that a document management system puts on scanned pages made the whole page skip OCR; the upload succeeded while the body never reached the knowledge base. A page with under 200 characters of text whose images cover at least half of it is now sent to OCR too, keeping its text layer when OCR is not configured or fails. Under an OCR page limit (chat attachments), pages with no text at all use it up first.
- **Slash and ROC-year dates were never matched**: date matching in `filter_and_count_records` and in queries knew only `2025-10-15` and `2025年10月15日`, so `2025/10/15` (common in CSVs exported from Excel) and the ROC-year `114/10/15` never matched and counting questions came back as "exactly 0". Both now share one set of forms (Gregorian with hyphens, slashes, and 年月日, with and without zero padding, plus ROC years), never directly next to another digit, so `2025/1` does not match `2025/10`.
- **A date in the query pushed out the relevant chunk**: every chunk with that date was pinned first and exempt from the threshold; when more chunks shared the date than there were candidates, only the earliest loaded ones were kept and filled every slot. With 31 same-day notices and 20 candidates, the relevant row ranked 21st and was not returned.
- **Structured records and Q&A all had chunk number 0**: numbering restarted at 0 for each record, so answer evaluation treated every record of a CSV or JSONL as cited text and the citation check could not fail for record questions, and every record's citation card showed 「段落 0」. Numbering now runs across the whole document, and answer evaluation adds neighbouring chunks only for ordinary text chunks.
- **The counting tool double-counted**: passages of ordinary documents were counted as records, and the 100-character overlap between them counted one sentence twice; 「罰鍰」 in the Mass Rapid Transit Act was reported 7 times while the text has it 5 times.
- **BM25 errors silently left only the vector track**: exceptions during search were swallowed and returned an empty list, and a searcher that failed to reopen after a write only logged a warning, after which every search lost the keyword track. The next search now reopens it and, if that fails, returns an error code just like a reranking failure.
- **Email addresses in the query counted as `@account` handles**: `it-support@example.com` added every chunk with an address on that domain to the rerank candidates, roughly doubling reranking time; an `@` that follows a letter, digit, or dot is no longer an account.

### Removed

- `SIMILARITY_THRESHOLD`: it applied only to the standalone vector search, which the hybrid retrieval path never used, yet the admin pages showed it; `GET /api/admin/rag-config` and `GET /api/admin/vector-store/statistics` no longer return `similarity_threshold`. It is ignored if left in `.env`.
- `HybridContextualRAG.vector_search` and `bm25_search`, used only by tests; the `local_embeddings`, `cross_encoder`, `bm25_index`, and `bm25_searcher` properties nobody read; the duplicate `original_doc_id` and `added_timestamp` in chunk metadata; and the upload file hash that was computed only to be logged.

## [9.0.1] - 2026-12-01

### Fixed

- **Built-in tool parameters on the AI Tools page did not match the backend**: the parameter tables were hard-coded in the frontend. For example, `limit` of `filter_and_count_records` said "max 200" while the real cap is 50, and `top_k` of `search_knowledge_base` said "max 5" while it follows `FINAL_K`. The parameters now come from the tool definitions returned by `GET /api/chat/tools`, the same text the model sees, and built-in tools the server does not offer (such as the web tools with `ENABLE_WEB_SEARCH=false`) are no longer listed. While the tool list loads, the built-in section shows a skeleton like the other sections, and if loading fails it shows an error with 「重試」 (retry) instead of listing all four tools as online; backticked examples in the descriptions are shown as code.

## [9.0.0] - 2026-11-30

> [!IMPORTANT]
> Web search now uses a self-hosted SearXNG, and `.env` must change or the backend does not start. Follow the [upgrade guide](docs/upgrading_en.md#upgrading-from-8143-to-900):
>
> 1. With `ENABLE_WEB_SEARCH=true`, add `WEB_SEARCH_ENDPOINT` (`http://searxng:8080/search` with `deploy/`); if you do not need web access, set `ENABLE_WEB_SEARCH=false` instead.
> 2. With `deploy/`, also add `SEARXNG_SECRET` (`openssl rand -hex 32`) to `deploy/.env`; compose starts an extra `searxng` container.
> 3. Delete `OLLAMA_API_KEY`, `OLLAMA_SEARCH_ENDPOINT`, `OLLAMA_FETCH_ENDPOINT`, and `DUCKDUCKGO_SEARCH_ENDPOINT` from `.env` (if left, they are ignored).
> 4. `scripts/evaluate_answers.py` gains the required `--allow-web` and `--block-web-after-kb`; add both arguments to automation scripts.

### Added

- **Search results come with relevant passages**: `web_search` reads the pages of the first 3 results inside the `WEB_FETCH_ALLOWED_DOMAINS` allowlist at the same time, cuts them into passages of about 500 characters, and uses BM25 over jieba words and Han bigrams to pick the passages most relevant to the query. They go into that result's `passages`, 1,000 characters per page at most.
  - Reading the pages passes the same SSRF and allowlist checks as `web_fetch`, and only `text/html`, `application/xhtml+xml`, and `text/plain` are read; pages not read within 5 seconds are skipped and the results come back anyway (one government site in testing did not answer within 12 seconds).
  - The reranker is not used: on a CPU-only host it takes 5 to 13 seconds per 20 pairs. Single Han characters are not compared, so passages that only share scattered characters are not picked.
  - URLs in the passages become sources `web_fetch` may read, and the citation preview card shows the first passage as its snippet.
  - With Gemma-4-26B on vLLM and 6 questions that need the web, each search took about 1 to 3 seconds longer, and up to 5 seconds longer when a site does not answer. With or without passages the model never searched twice for one question, so this set does not yet show how many rounds the passages save.
- **Images in the knowledge base**: PNG, JPEG, and WebP can be uploaded; the OCR model set under "Admin → System models" (scanned PDF and image recognition) turns them into text before they are stored, and the preview shows them as a single page.
  - Phone photos are turned upright from their EXIF orientation, and images over 25 MP are shrunk proportionally before OCR. The upload is rejected when no OCR model is set, the image is broken, or OCR returns no text.
  - With Gemma-4-26B on vLLM, a 1280×926 leave-type table took about 21 seconds; the table structure came through intact, but some small text was misread. When the same content exists as a text document, prefer the text version.
- **`web_fetch` can return only the relevant passages**: the new optional `query`, when given, returns the most relevant passages of the page (3,500 characters at most, in page order); without it, or when no passage matches, the first 3,500 characters come back as before.
- **Web search and turn limits in research mode**: research mode used to limit only knowledge-base searches (6); web searches, refused calls, custom API tools, and MCP were not counted, and old tool results were never cleared. When a small model got stuck, one question searched the web 17 times and took 141 seconds, and the piling-up results could also exceed the model's context length, leaving only an error code.
  - `web_search` may run at most 4 times per question (`MAX_RESEARCH_WEB_SEARCHES`), and the model may be called at most 12 times (`MAX_RESEARCH_TURNS`); once either is used up, the model is asked to answer from what it has. Agent mode keeps its 30 turns.
  - Each round of tool results ends with the remaining budget (how many more rounds of tool calls are left, plus the knowledge-base and web searches left in research mode), so the model knows when to wrap up.
- **Repeated web searches return the earlier results**: within one question, a `web_search` query that is the same after normalization (full-width and half-width forms, whitespace, case) no longer goes to the web; it returns the earlier results and reminds the model to try another direction or answer. It still counts as a search. Agent mode and subagents share this cache.
- **The final answer streams as it is generated**: once the model's text in a round passes 300 characters (longer than the progress note written before a tool call), it is sent as `token` events without waiting for the whole answer. If the round still ends with a tool call, or the model call fails, the new SSE event `answer_reset` tells the frontend to clear the text already shown; shorter answers are still sent in one piece when the round ends.
- **Numbers in the answer are checked against the cited text**: once the answer is complete, it is checked sentence by sentence: numbers in a sentence with [n] must appear in the text it cites (the source name, knowledge-base chunks with the neighbouring text before and after them, and the title, snippet, and passages of web pages) or in the user's question; Chinese numerals in the source (such as 一千五百元 in statutes) count too. Numbers not found are logged and listed in `unsupported_numbers` of the research loop's `done`; they are only for evaluation and troubleshooting and do not change the answer.
- **Answer evaluation can use the web**: `scripts/evaluate_answers.py` gains the required `--allow-web` and `--block-web-after-kb` (not taken from `.env`); with `true`, it uses `WEB_SEARCH_ENDPOINT` from `.env` or the environment. A new web question set, `backend/eval/answer_web_golden.jsonl`, has 11 questions on stable public facts and 2 on future events that cannot have an answer; its `needs_web` questions must search the web and cite a web page. The report also lists the maximum time and rounds, the time to the first character, web searches and repeated searches, the share of knowledge-base questions that also went to the web, and the share of answers with numbers not in the cited text.
- **CI and release workflows on GitHub Actions**:
  - Pushes to `New` and pull requests against `New` run the [CI](.github/workflows/ci.yml): backend tests (on a throwaway SQLite database), frontend lint, unit tests, type check, and build, plus builds of both Docker images.
  - Pushing a `vX.Y.Z` tag runs the [release workflow](.github/workflows/release.yml), which runs the same CI, checks that the tag matches the version in `backend/app/__init__.py`, and creates a GitHub Release from that version's entries in both changelogs.
  - The README shows a CI status badge.

### Changed

- **Web search uses a self-hosted SearXNG**: `web_search` queries `WEB_SEARCH_ENDPOINT` with `format=json`. Ollama Web Search moved to prepaid usage credits and returns `402` without them, so in practice only DuckDuckGo was left, and direct DuckDuckGo requests are often blocked: from the deployment host's public IP, all 20 Traditional Chinese test questions got `202`. Through SearXNG on the same IP, all 20 returned results.
  - [`deploy/searxng/settings.yml`](deploy/searxng/settings.yml) turns on only four engines (google cse, yahoo, bing, and duckduckgo), so the others still answer when one is blocked; blocked engines and the reasons are logged at INFO while other engines still return results, and at WARNING only when there are no results.
  - It serves JSON only with `zh-TW` as the default language, and the rate limiter and image proxy are off; the secret key comes from `SEARXNG_SECRET` and is not in the file.
  - `deploy/docker-compose.yml` adds a `searxng` container (`searxng/searxng:2026.11.30-ac80ddb03`) on the internal network only; `deploy/gen-env.sh` generates `SEARXNG_SECRET` and sets `WEB_SEARCH_ENDPOINT`.
  - `max_results` is capped at 10.
- **`web_fetch` no longer reads binary content**: PDFs and other non-text content return an error instead of reaching the model as text; web pages, other `text/*`, JSON, XML, and responses without a content type are read as before.
- **`BLOCK_WEB_TOOLS_AFTER_KB` also covers attachments and conversation files**: web tools used to be disabled only after the knowledge base returned content, so internal data in attachments or conversation files could still be spliced into queries sent to an outside search engine. Now an attachment with extractable text or an image on this question, or text read by `read_conversation_file`, also counts as having read internal data. Attachments and answers from earlier questions in the history do not count, so a follow-up question can still go online with them in context; this is a known limit. When this setting blocks a call in research mode, the model is asked to answer right away instead of retrying again and again.
- **Pages read automatically come from three different sites**: `web_search` reads the first 3 results whose host names all differ, one page per site.
- **`web_search` queries are written as keywords**: the tool description asks for 2 to 6 keywords separated by spaces, not a whole sentence.
- **Plan updates in agent mode no longer take a turn of their own**: the system prompt asks the model to update the plan in the same response as the tool call for its next step.
- **Forged markers are removed before tool results are wrapped**: `<untrusted_tool_result>` start and end tags in the content are deleted first, so a web page cannot insert a forged end tag that turns the text after it into instructions outside the wrapper.
- **Uploading documents opens inside the page instead of a dialog**: on the knowledge-base page, 「上傳文件」 now opens the upload area above the document list instead of covering the screen, so you can keep scrolling and previewing documents while files upload, and errors from picking files stay visible. It closes by itself when every file succeeds and stays open with the reasons when any file fails. Leaving the page while files are uploading asks first and cancels the files not yet sent only if you confirm (a file already sent and being processed still finishes), so failed files are not missed.

### Fixed

- **Agent mode cleared skill instructions, user answers, and subagent summaries along with old tool results**: clearing did not look at the tool. Once the full skill text from `activate_skill` was cleared, the skill could not be loaded again in the same question, so its instructions were lost; a long user answer that was cleared had to be asked for again; a cleared subagent summary meant rerunning the whole batch. These three results are no longer cleared; other tools are cleared as before.
- **Parallel subagents could lose the web because another subagent read the knowledge base first**: with `BLOCK_WEB_TOOLS_AFTER_KB` on, "has read the knowledge base" was shared across the whole question, so whether a web subagent was blocked depended on whether the knowledge-base subagent finished first. Each subagent now keeps its own record, starting from the main agent's value at that moment and merging back into the main agent when its summary returns.
- **`filter_and_count_records` date ranges only matched the first and last day**: `2026-08-01 到 2026-08-15` only matched 8/1 and 8/15, and `2026年8月1日至8月15日` only matched 8/1, yet the result said 「精確統計」 ("exact count"). Now two dates joined by 「到」, 「至」, 「~」, or a hyphen are expanded day by day (at most 31 days, `MAX_FILTER_RANGE_DAYS`), and two months joined that way are expanded month by month; a date written with only the month and day, or only the day, takes the year and month of the date before it; a range over 31 days, in reverse order, or with an invalid date returns an error asking the model to use months instead.
- **Model calls sometimes failed with "Server disconnected without sending a response"**: the LLM connection pool kept idle connections for 5 seconds, and vLLM (uvicorn) also closes connections after 5 idle seconds, so when both expired at the same moment a request went out on a connection that was being closed. It happened 12 times in a 136-question answer evaluation on Gemma-4-26B, where the research loop could only ask the model to answer with what it already had; 30 calls spaced 4.7 to 5.2 seconds apart reproduced it twice. Idle connections are now kept for 2 seconds (`LLM_KEEPALIVE_EXPIRY_SECONDS`), and a request is sent once more when the server closes the connection without responding; the same 30 calls no longer fail.
- **The knowledge-base page hard-coded a 50 MB file limit**: the hint and the check when picking files both said 50 MB, while the server rejects files by `MAX_FILE_SIZE_MB` (10 in the template). The new `GET /api/documents/upload-limits` returns the server's limit and the page uses it; if it cannot be read, the page shows no number, skips its own check, and leaves it to the server.

### Removed

- The `OLLAMA_API_KEY`, `OLLAMA_SEARCH_ENDPOINT`, `OLLAMA_FETCH_ENDPOINT`, and `DUCKDUCKGO_SEARCH_ENDPOINT` settings, along with the Ollama Web Search / Web Fetch and DuckDuckGo results-page code. A failed search no longer falls back to another service.

## [8.14.3] - 2026-11-30

### Fixed

- **Occasional illegal-instruction crashes on CPUs that expose only AVX**: the first time the oneMKL bundled with PyTorch computes tanh or a similar math function, it writes the raw CPU type into its dispatch cache and only then replaces it with the correct index. Another thread that reads the cache in between picks the AVX-512 kernel, which raises SIGILL (exit 132) on a CPU without AVX-512; the whole backend restarts and an upload in progress returns 502. PyTorch calls it from several threads at once when it computes in parallel, so the first embedding or rerank after a backend start could hit it.
  - It happened twice on a VMware VM (Xeon E5-2660 v4) that exposes only AVX, both times in `mkl_vml_kernel_sTanh_Z0HAynn`.
  - Forcing the cache to the raw value reproduces it every time; `MKL_ENABLE_INSTRUCTIONS=SSE4_2` does not prevent it.
  - The backend now computes tanh of a single element on one thread before loading the embedding model, so the cache is settled before any other thread uses it. Embeddings and retrieval results do not change.

### Changed

- **OpenVINO reranking pads each batch to its longest pair**: every pair used to be padded to `RERANKER_OPENVINO_MAX_LENGTH`, which wasted work on padding. `RERANKER_OPENVINO_MAX_LENGTH` is now the maximum length, and longer pairs are truncated. The top 5 match PyTorch.
  - Intel Core Ultra 7 155U, limit 256, four queries with 20, 13, and 7 candidates each, two rounds: CPU 53.9 → 42.1 s, integrated GPU 21.8 → 18.7 s. The integrated GPU spent no extra compile time on new lengths.
  - Xeon E5-2660 v4 VM exposing only AVX, 20 pairs per batch: fixed length 256 took 5.59 s at best and 10.15 s median; padding to the longest pair took 4.67 s at best and 4.82 s median; PyTorch in the same round took 6.89 s at best and 8.83 s median.
  - Converted models are reused as they are; the first start after upgrading compiles once more. Old compiled results are not deleted automatically: the `*.blob` files in `DATA_DIR/openvino_cache` (about 0.5 GB each) can be deleted and are recompiled at the next start. Keep the `*.xml` and `*.bin` files, which are the converted model.
- **OpenVINO usage reporting is turned off**: without a consent file, openvino-telemetry sends anonymous usage statistics to Google Analytics by default (for example when converting a model), and no environment variable turns it off. When `RERANKER_OPENVINO_DEVICE` is set, the backend writes a declined consent file in the user's home directory (`~/intel/openvino_telemetry` on Linux) before converting and compiling the model. An existing decline is left as it is, and if the file cannot be written, a warning is logged and startup continues. The consent file is shared by the whole account, so it also turns off reporting for other OpenVINO tools under the same account.

## [8.14.2] - 2026-11-14

### Security

- **dnspython upgraded to 2.9.2**: fixes zone-file parsing that did not check the service number of WKS records, so malicious content could use a lot of memory and CPU (GHSA-vvf4-9x63-8xvv). The package comes in through email-validator, which checks email addresses; AskMiao never parses zone files and is not affected today. The upgrade keeps future uses safe.

## [8.14.1] - 2026-11-14

### Security

- **opentelemetry-api upgraded to 1.45.2**: fixes `traceparent` header parsing whose time grows with the square of the header length, which could be used for denial of service (GHSA-mf5v-w3w3-f6cg). The package comes in through anthropic and FastAPI; AskMiao does not configure OpenTelemetry, so FastAPI never parses the `traceparent` of incoming requests and the app is not affected today. The upgrade keeps it safe if tracing is turned on later.

## [8.14.0] - 2026-11-14

### Changed

- **Frontend redesign**: every page now uses one design. Light mode sits on a warm paper tone and dark mode on a deep night-sky tone, primary buttons are ink black, and blue is the only accent colour. Colours are defined in OKLCH in `frontend/src/styles/tokens.css`, and components no longer hard-code colours or font sizes. Latin text uses the bundled Geist and Geist Mono fonts (SIL OFL licence, in `frontend/src/assets/fonts/`, never loaded from outside), and Chinese text keeps the system fonts. The top bar and the chat page use the AskMiao cat mark. Panels are separated by hairline borders, and only floating elements such as menus, dialogs, and notifications cast shadows.
- **Chat mode switch moves into the input box**: 「查證」 (research) and 「代理」 (agent) move from the drop-down at the top of the chat page to a switch below the input box, which the arrow keys can also toggle.
- **Motion**:
  - Menus, dialogs, notifications, and the mobile conversation list animate when they open and close, and are removed only after the closing animation ends.
  - In an empty conversation the input box sits in the middle; when the first message is sent or a conversation is opened, it slides to the bottom.
  - Switching pages or switching between light and dark modes cross-fades.
  - New messages, research steps, plan progress, and upload progress have matching animations.
  - Animations only change position, size, and opacity, so they never push the layout around. With the system setting "reduce motion", movement and scaling are turned off and only the fades remain.
- **Chat page details**:
  - A streaming answer shows a caret at its end, and bouncing dots show while waiting for an answer.
  - The research trace title animates when it moves to the next step, and the steps are joined by a timeline.
  - The citation preview card shows a bar next to the relevance.
  - The suggested questions in an empty conversation are cards.
- **Other pages**: the knowledge base, AI tools, admin dashboard, profile, login, and registration pages use the new layout. Admin dashboard counts have thousands separators, and knowledge-base documents show their type as an extension label.

### Fixed

- **Enter after choosing a character in a Chinese input method**: some input methods send an Enter right after the character is chosen, which used to send the message; an Enter within 150 ms after composition ends no longer sends it.

## [8.13.0] - 2026-11-13

### Added

- **Answer-level evaluation**: `scripts/evaluate_answers.py` and `app/rag/answer_evaluator.py` run the full research loop with a given real model and grade the final answers rather than only the retrieval results. Each answer is graded on four things: answer facts (a number must not run into other digits, so "500" does not match "5,500"), whether the citations include a correct document, whether the knowledge base was searched, and a judge model (required, because only the judge can grade negative questions). The judge gets the full text of the correct passages and of the chunks the answer cites. Each question can be repeated, and the report lists pass rates by question kind, failure reasons, and per-question stability. The bundled set `backend/eval/answer_golden.jsonl` has 136 questions: all 118 retrieval benchmark questions, plus calculations, comparisons, multi-document questions, false premises, counting, abbreviations, and negative questions that invite answers from general knowledge. See [ADR-0008](docs/adr/0008-answer-level-evaluation-and-search-guards_en.md) for the design and measurements.

### Changed

- **Neighbouring text in knowledge-base results**: chunks of text documents returned by `search_knowledge_base` also carry `context_before` and `context_after`, the text right before and after them in the same document with the overlap removed. The model can now connect a fine stated at the start of an article with an offence listed in the next chunk, or the halves of a table that the split cut apart; citation numbers still point at the matched chunk. Structured records and Q&A chunks kept whole do not get them.
- **Knowledge-base search limit in research mode**: each question may call the knowledge-base tools at most 6 times (`MAX_RESEARCH_KNOWLEDGE_SEARCHES`), and a call with the same arguments as an earlier one is not run again but still counts; the code blocks these calls, and once the budget is spent the loop has the model answer from what it has without calling more tools. A search that fails to run may be retried with the same arguments. Questions the knowledge base cannot answer used to be re-queried with single characters, up to 31 searches and 5 minutes; questions it can answer never needed more than 4 searches and are unaffected. Agent mode has no limit.
- **Prompts**: when nothing is found, search again once or twice with wording the documents may use (full names, formal terms, Chinese) and then say plainly that nothing was found; this rule is in both the system prompt and the tool description. When the knowledge base has nothing on the item asked about, say so first, and related rules may be added but not presented as that item. Answers no longer end with a self-made list of sources. The keyword description of `filter_and_count_records` reminds the model to write the full "field: value" when counting by a field, because the value alone also counts records where another field happens to contain it.
- **`query` is required for `search_knowledge_base`**: a blank query returns an error instead of searching for an empty string.

## [8.12.2] - 2026-11-11

### Fixed

- **Search the source before answering**: the AI outlines and summaries in the knowledge base catalog are now marked as only for choosing which document to search, not as an answer source; the system prompts for both research and agent modes require retrieving source passages before answering, so the assistant no longer answers from catalog summaries without citations.
- **Attachments do not replace the knowledge base**: when an attached image or file names a case, project, department, or document, the assistant searches the knowledge base with those names and treats the knowledge base as the primary source and the attachment as secondary.

## [8.12.1] - 2026-11-11

### Changed

- **Conversation width follows the window**: the maximum width of the conversation, the input box, and the "no model configured" notice changes from a fixed 48rem to 85% of the chat area width, between 48rem and 72rem, so wide screens fit more text per line.

### Fixed

- **Attachment name clamping**: the two-line clamp of attachment names in the input box adds the standard `line-clamp` property instead of relying only on `-webkit-line-clamp`.

## [8.12.0] - 2026-11-10

### Added

- **Desktop layout for web page previews**: when previewing a web page file (`.html`), the "電腦版面" (desktop layout) switch in the toolbar lays the page out 1,280 pixels wide and shrinks it to the panel width, so a narrow panel still shows the layout a desktop browser would. It grows as the panel is dragged wider or expanded; panels wider than 1,280 pixels are not scaled.
- **Source tab for web page previews**: the preview has two tabs, "預覽" (preview) and "原始碼" (source); switching does not reload the page. `GET /api/chat/files/{file_id}/preview` now also returns `text` (up to 200,000 characters) and `truncated` for web page files; the source is read as UTF-8, the same bytes the preview frame receives.
- **Reload and back to the page**: the toolbar has a "重新載入" (reload) button. When a page links to another file or an external site, the preview cannot show the target; it now shows a notice with a "回到網頁" (back to the page) button, so there is no need to close and reopen the preview.

### Changed

- **Web page previews fill the panel**: the page no longer has padding and a border around it and takes the whole preview panel; while loading it shows "載入網頁…".
- **Tool description for creating web pages**: `CREATE_FILE` tells the research assistant to keep multiple pages in one file (switching with in-page anchors or JavaScript) and not to use `localStorage`, `sessionStorage`, or cookies, because in the isolated preview links to other files do not open and reading or writing that storage throws.

## [8.11.0] - 2026-11-10

### Added

- **Previews for inline citations**: the `[n]` marks in the answer text become small numbered buttons that open the same preview card as the source list: web sources show the title, site name, snippet, and "Open web page", and knowledge-base sources show the paragraph, relevance, and snippet; Esc closes the card. Adjacent marks such as `[2][5]` are separate buttons. `[n]` inside code or link text, numbers missing from the source list, and marks shown while the answer is still streaming and the sources have not arrived stay as plain text.

## [8.10.0] - 2026-11-10

### Added

- **「上網」 (web) switch**: the chat input box gains a 「上網」 switch to the right of the upload button, so users decide per question whether the research assistant may search the web and read web pages. It is on by default and the choice is remembered in the browser; when it is off, the web tools are not offered to the model, calls to them are refused anyway (subagents included), and the system prompt tells the model the user turned the web off and should be asked to turn it on when web data is needed. The switch is hidden when the server has `ENABLE_WEB_SEARCH=false`. `POST /api/chat/send` takes an optional `allow_web` (default `true`), and `GET /api/chat/models` also returns `web_search_enabled`.

### Changed

- **A knowledge-base miss is followed by a web search**: the answer rules used to say that a 「查無相關資料」 ("no relevant data") result from the knowledge base must be reported as not found, so the research assistant stopped after the knowledge base and asked whether to search the web. Now, with the web allowed, when the knowledge base has nothing and the question may be about public information (external products, open-source projects, technical terms, current events), it searches the web next and says it found nothing only when the web has nothing either.

## [8.9.1] - 2026-11-10

### Fixed

- **Long answers and long tool calls no longer time out**: each research round used to call the model without streaming, so `LLM_TIMEOUT` (120 seconds by default) limited the whole answer; when agent mode wrote a whole web page in one tool call, the call timed out while the model was still writing and the answer stopped after its first step. Model calls to every provider are now read as streams, and the full message is rebuilt from the text, reasoning, and tool-call arguments as they arrive in pieces, so `LLM_TIMEOUT` is now the longest wait to connect or between two pieces of data. OpenAI streams also report token usage, and an error received in the middle of a stream is raised instead of becoming an empty answer.
- **Research no longer ends without a word**: when a model call failed after the research trace already had steps, the error only went to the log, and if the regenerated answer was empty the page just showed 「AI 已完成回答」 ("the AI has finished answering"). The model is now told to stop calling tools and answer from what it has gathered, and the answer ends with the error code; when the model returns empty content it is asked the same way, and if there is still no text the answer says 「模型沒有產生回答內容」 ("the model produced no answer").
- **A skill named with `/skill-name` pushed out of the skill catalog**: with enough enabled skills to pass `MAX_SKILL_CATALOG_CHARS` (8,000 characters), a skill that did not fit was ignored even when named with `/skill-name`. The named skill now goes first in the catalog and is always loaded, and reading its files and running its scripts work too.

## [8.9.0] - 2026-11-09

### Added

- **Long-term instructions**: the admin page gains 「組織指示」 (organization instructions) and the profile page 「個人指示」 (personal instructions), much like CLAUDE.md in Claude Code or AGENTS.md in Codex. They are appended after the system prompt of every question in both research and agent mode, for things like company terms, answer formats, or personal preferences; they cannot override the citation and data safety rules, and the organization instructions win where the two conflict. They live in a new `agent_instructions` table created at startup. Adds `GET`/`PUT /api/chat/instructions` and `GET`/`PUT /api/admin/agent-instructions`; see [API reference 2.18 and 8.7](docs/api/chat_en.md#get-put-apichatinstructions).
- **Allow for this question**: the tool approval card gains an option after which the same tool is not asked about again during the same answer; the next question asks again, and deleting conversation files still needs approval every time. `POST /api/chat/approvals/{approval_id}` takes an optional `remember`.
- **Parallel research with subagents**: agent mode gains `delegate_research`, which hands up to 3 independent sub-tasks to subagents that research in parallel. Each subagent has its own context, can only search the knowledge base and the web and read conversation files, and makes at most 8 model calls; the research trace shows each subagent's steps as they happen, labelled with their sub-task, and citation numbers are shared with the main agent. When the user stops the answer, running subagents are cancelled.

## [8.8.0] - 2026-11-09

### Added

- **Agent mode can ask questions**: when a request can be read several ways, or it needs something only the user knows, the research assistant asks with a new `ask_user` tool and pauses. The answer shows a question card where the user picks a suggested option or types an answer; the answer reaches the model as the user's own words, and URLs in it can be read. With no answer within 5 minutes, the research assistant carries on with what it has and states its assumptions. Adds `POST /api/chat/questions/{question_id}` and the SSE events `question` and `question_resolved`; see [API reference 2.17](docs/api/chat_en.md#post-apichatquestionsquestion_id).
- **Progress notes in the research trace**: text the model writes alongside its tool calls (for example 「先確認要整理的範圍」, "first confirm the scope") appears above the first research step of that turn, titles a running step, and is saved with the message. The agent system prompt asks the model to say what it is doing in one sentence when calling tools.
- **Structure check after creating files**: create and edit results for conversation files carry a `check` with the page count, headings, paragraph and table counts, sheet rows, or slide titles read back from the file, so the research assistant can spot an empty sheet or a missing table without reading the file back.

## [8.7.0] - 2026-11-09

### Added

- **Agent mode**: the top of the chat page switches between 「查證」 (research) and 「代理」 (agent). Following Claude Code and Codex, agent mode works toward finishing a task: understand → plan → act → verify → report, reading files back after creating or editing them and reporting what is unfinished or unverified. The research assistant lists its plan with a new `update_plan` tool; the interface shows the checklist and the completed count above the research trace, and the plan is saved with the message. For long tasks, agent mode makes at most 30 model calls and then asks the model to report its progress, and when tool results together exceed 40,000 characters the oldest are replaced with a one-line note. Research mode is unchanged. `POST /api/chat/send` takes a new `mode`, SSE adds a `plan` event, and messages gain a `plan` field; see [Architecture: Agent mode](docs/agent_en.md#agent-mode).

## [8.6.0] - 2026-11-09

### Changed

- **The Claude output token limit is optional**: for Claude through Anthropic, the connection's "output token limit" can be left empty, and the model's output limit from the Models API is used instead; when it is set, the smaller of the two is used as before. Claude deployments on Foundry cannot look up the model limit and still need one.

### Fixed

- **A vLLM output token limit above the model's context length no longer stops research**: when a vLLM connection sets an output token limit, the backend reads the model's context length (`max_model_len`) from `/models` and caches it for 5 minutes; a limit at or above it is not sent as `max_completion_tokens`, so vLLM uses whatever length remains. Before, vLLM returned `400` and the research assistant stopped on its first turn with 在執行自主研究時遇到連線異常 ("a connection error occurred during research"). If the context length cannot be read, the limit is sent as set. vLLM 0.23 also reserves the limit out of the context length for output, so once research piles up tool results the prompt plus the limit no longer fits and the final answer failed with `400`; a request carrying the limit that gets `400` is now sent once more without it.

## [8.5.1] - 2026-11-09

### Fixed

- **`deploy/gen-env.sh` wrote `deploy/.env` with a missing line break**: `backend/.env.example` does not end with a newline, so the script glued its last line to the first deployment setting as `UPLOADS_WATCHER_INTERVAL=30HOST=0.0.0.0`; the backend refused to start because of the invalid value, and `HOST=0.0.0.0` never took effect. The script now adds a line break before the deployment settings. If an existing `deploy/.env` has that line, split it into two lines.

## [8.5.0] - 2026-11-09

### Added

- **File preview**: conversation files (attachments and files the research assistant created) and knowledge-base documents can be previewed right in the interface without downloading them first. The preview opens in a side panel: in chat it sits to the right of the conversation, can be resized by dragging or expanded, and leaves the conversation readable and usable. The backend turns files into web content and images: PDFs are rendered page by page as images, each loaded only when scrolled to; Word keeps headings, lists, tables, bold, and italics; Excel and CSV are shown as tables (at most 500 rows and 50 columns); PowerPoint shows each slide's title, text, tables, and speaker notes; Markdown and text files are shown as usual. When a knowledge-base document's original file is not on the server, the extracted text is shown instead. New `GET /api/chat/files/{file_id}/preview`, `GET /api/chat/files/{file_id}/pages/{page}`, `GET /api/documents/{document_id}/preview`, and `GET /api/documents/{document_id}/pages/{page}`; see [API reference 2.13, 2.14, 4.7, and 4.8](docs/api/chat_en.md#get-apichatfilesfile_idpreview).
- **Web pages made by the research assistant**: the research assistant can create `.html` web pages (with CSS and JavaScript in the same file) that are previewed right in the conversation. The page runs in an isolated iframe: it is interactive, but cannot read AskMiao's sign-in state, make network requests, or load external resources; the preview URL uses a token that expires after 5 minutes (`POST /api/chat/files/{file_id}/view-token`, `GET /api/chat/files/{file_id}/view`). When the user asks for a file or a website, the system prompt and the tool description tell the research assistant to create a conversation file rather than only pasting code into the answer, and not to leave placeholders such as "this is an example" in the content. See [architecture: file and web page preview](docs/agent_en.md#file-and-web-page-preview) for the design.
- **URL preview cards**: clicking a web page among an answer's sources first shows a preview card with the title, site name, and summary, and the page opens from the card; the preview uses only data the answer already has and never connects to the site separately.

### Changed

- **Web sources no longer open a new tab directly**: clicking a web page in the sources used to open it in a new tab; now the preview card shows first, and the page opens from "Open web page" on the card.
- **`X-Frame-Options` is added only to responses without `frame-ancestors`**: the backend used to add `X-Frame-Options: DENY` to every response, and now leaves it out when the response carries its own CSP `frame-ancestors` (currently only the isolated preview of web page files); `deploy/nginx.conf` now adds `X-Frame-Options` only to the frontend pages and leaves `/api/` to the backend; the build-time CSP adds `frame-src`. If a reverse proxy you run yourself adds `X-Frame-Options: DENY` to every `/api/` response, remove it so web page files can be previewed.

## [8.4.0] - 2026-11-08

### Added

- **Conversation files**: the research assistant can create, read, edit, and delete files in a conversation, and users download them from the file cards under that answer or from the "Conversation files" list in the header. It can create Markdown, plain text, CSV, JSON, Word (`.docx`), Excel (`.xlsx`), PowerPoint (`.pptx`), and PDF; Word and PDF files are produced from Markdown with support for headings, lists, tables, bold, and italics, and PDFs use built-in CJK fonts. Edits are always saved as a new version (for example `報告 v2.docx`) and the original stays unchanged: text files, Word, and PowerPoint are edited by replacing text (keeping the original paragraph styles), Excel by changing cells, and any file can also be rewritten whole. Every deletion by the research assistant needs the user's approval in the conversation, and a skill's `allowed-tools` cannot waive it; users can delete files themselves in the interface. See [architecture: conversation files](docs/agent_en.md#conversation-files) for the design.
- **Conversation file API**: `GET /api/chat/conversations/{conversation_id}/files` lists files, `GET /api/chat/files/{file_id}` downloads one (always as an attachment, with `.html`, `.js`, and the like returned as plain text), and `DELETE /api/chat/files/{file_id}` deletes one, all limited to the file's owner; see [API reference 2.10–2.12](docs/api/chat_en.md#get-apichatconversationsconversation_idfiles).
- **Streaming events**: a new `file` event (`action` is `created`, `updated`, or `deleted`), and `done` and message history gain `files`; `start` gains `attachment_file_ids`; `approval_required` gains the tool category `kind`, and the approval card for deleting a conversation file states that the file will be permanently deleted instead of reusing the explanation for external tools.
- **The research assistant knows the current date and time**: the latest user message starts with `[現在時間：…]` (the backend host's local time, to the minute), and the system prompt says to rely on it for relative times such as "today", "now", or "last month" and when filling in the current date or time, instead of searching the web for the time. Before, the model did not know the date and either guessed it or copied another time zone's time from web search results. In the Docker Compose deployment the backend's time zone is set to `Asia/Taipei` (the same as the database), and the image installs `tzdata`.

### Changed

- **Document attachments are saved as conversation files**: non-image attachments with a `data_url` in `POST /api/chat/send` are decoded and saved as files of that conversation, and the user message records only the `file_id` instead of keeping the base64; the research assistant can read them and edit them into new versions, and users can download them again. The attachment marker sent to the model becomes `[附件 #<file id>：<file name>]`, and it is included even when no text was extracted. Image attachments and attachments from 8.3.0 and earlier stay as they were.
- **The 200 MiB per user covers attachments and conversation files together**: past it, sending an attachment returns `413` and the research assistant can no longer create files; deleting conversation files frees space. Deleting a conversation (including when an admin deletes the conversation or the user) deletes its files too.

## [8.3.0] - 2026-11-08

### Added

- **vLLM provider**: API connections gain `vllm`, called through vLLM's OpenAI-compatible API (`{API address}/chat/completions`, with the model list read from `/models`) with tool calling and streaming. The reasoning level is sent as `reasoning_effort`; an optional output token limit is sent as `max_completion_tokens`; streams report token usage. The connection test sends one test tool and reports a clear error when vLLM was not started with `--enable-auto-tool-choice` and `--tool-call-parser`. Requires vLLM 0.23.0 or later; see [configuration reference: Connecting vLLM](docs/configuration_en.md#connecting-vllm).

### Changed

- **Text sent to the model lives in `backend/app/prompts.py`**: the system prompt, skill rules, tool and parameter descriptions, tool result and attachment wrapping, and the prompts for document summaries, OCR of scanned PDFs, and connection tests were spread across 8 modules and are now in one file that the other modules reference. See [architecture: prompts and tool descriptions](docs/agent_en.md#prompts-and-tool-descriptions) for what each prompt is for and when it is sent.
- **System prompt rewritten after an audit**: split into sections with Markdown headings, with added context that the knowledge base holds the organization's internal documents and a rule that questions which may concern internal documents go to the knowledge base first instead of being answered from general knowledge. The system prompt no longer names tools: when to use each tool and what it returns moved into the tool descriptions, so disabling the web tools no longer leaves rules about `web_search` and `web_fetch` behind, and the rules for reading skill files and running skill scripts stay only in the skill content and tool descriptions instead of being repeated in the system prompt. "Do not make things up" and "say plainly when nothing was found" are merged into one rule, as are the rules for tools refused by the user or by the system. The old rule that URLs in tool results are never followed contradicted `web_fetch` being allowed to read URLs from tool results; it now says that anything a tool result asks you to do is never done.
- **Document summary and OCR prompts**: the document summary prompt drops embellishments such as 頂級專家 (top expert) and 嚴禁 (strictly forbidden) and instead explains what the summary is for (it is listed in the knowledge-base catalog so the research assistant can choose which document to search), and its length changes from 70–150 characters to two or three sentences; the OCR prompt keeps the page's original language instead of naming only Traditional Chinese and English.
- **Tool descriptions reworded and matched to the code**: the knowledge-base, counting, and web tool descriptions now say what they return (`citation` numbers, `total_count`, page titles and snippets) and when to use them, and the limits on the `web_search` query and the `web_fetch` URL are in the parameter descriptions. The `limit` of `filter_and_count_records` said up to 200 records while the actual limit is 50, and the `top_k` of `search_knowledge_base` said up to 5 while the actual limit is `FINAL_K` (8 by default); both descriptions now come from the limits in the code. The `keyword` description adds that several keywords are separated by commas or 、 and any one of them matches, and the `run_skill_script` description no longer says every run needs the user's approval, since none is needed when the skill's `allowed-tools` lists it.
- **Fixed tool list order**: the knowledge-base catalog, custom API tools, and MCP servers are sorted by id. They had no defined order, so updating a row could reorder them and invalidate the model provider's prompt cache.
- **Description prefixes in `GET /api/chat/tools` and the attachment marker change**: custom API tools are prefixed with `[自訂 API] ` instead of `[外部自訂 API]`, MCP tools with `[MCP 工具] server／tool` instead of `[MCP 協定工具]server -> tool`, and `read_mcp_resource` and `get_mcp_prompt` lose the `[MCP 協定]` prefix; attachment text starts with `[附件：file name]` instead of `[附加檔案: file name]`. Clients that match these descriptions by text need updating.

## [8.2.2] - 2026-11-07

### Changed

- **Document upload rejection reasons come from the exception's `reason` field**: `POST /api/documents/upload` no longer builds its response by calling `str()` on the exception (CodeQL `py/stack-trace-exposure`); the rejection reasons and other error messages are unchanged. No user-visible change.

## [8.2.1] - 2026-11-07

### Changed

- **Documentation checked against the current code and reorganized**:
  - The API reference, architecture, and configuration reference are corrected against the 8.2.0 code where they were wrong or outdated, for example the actual format of error responses and `error_id`, the approval exception for skill scripts, the middleware order, the LLM connection and Agent Skills subsystems, and resource limits that were not listed.
  - The API reference sections are reordered: API connections become section 3 and the former sections 3–6 move to 4–7; the Agent Skills folder upload follows the regular upload; removed endpoints are listed in section 0.
  - New [deployment guide](docs/deployment_en.md) (deploying with the Docker Compose setup in `deploy/`, HTTPS, backups, and updates) and [troubleshooting](docs/troubleshooting_en.md) page (moved out of the README and grouped by topic).
  - The README drops the 4.0.0 and 5.0.0 highlight sections and covers Agent Skills; the four upgrade tips at the top of this file are merged into one.
  - Every Chinese document is copy-edited line by line into Taiwan terminology with redundant wording removed (for example 用戶端, 金鑰, volume, 行程群組, 螢幕報讀軟體); older ADRs and early changelog entries are rewritten in plain language without changing the recorded facts.
- **UI text, API messages, and logs use Taiwan terminology**: for example 配置 → 設定, 調用 → 呼叫, 令牌 → 權杖, 聯繫 → 聯絡, 提取 → 擷取, and 分塊 → 切塊, and the Simplified character 内 in an error message is fixed. Some API response messages change as a result (for example `MCP 伺服器設定更新成功` and `目前不開放註冊，請聯絡管理員建立帳號`), so clients that match these messages by text need updating; the `[本頁為圖檔或無可提取純文字]` marker in PDF text and content already in the knowledge base are unchanged.
- **No more code comments or docstrings**: code comments in the backend and frontend, Python docstrings, and the comments in CSS and `index.html` are removed; tool directives such as `# noqa` and shebangs stay. With `ENABLE_API_DOCS=true`, endpoints in `/docs` no longer show the descriptions that came from docstrings; see the [API reference](docs/api_en.md) for each endpoint.

### Fixed

- **Claude output token limit error messages**: when no limit is set or tool call arguments are cut off, the message no longer asks you to set `ANTHROPIC_MAX_TOKENS` in `.env` (removed in 8.0.0) and points to the API connection's "output token limit" instead; for system models, adjust the shared connection they use.

## [8.2.0] - 2026-11-07

### Security

- **Skill uploads reject paths with a colon**: only a leading drive letter used to be blocked, so a zip entry with a colon in the middle of its path, such as `skill/D:/evil.py` or `notes.md:stream`, was written outside the skill directory on a Windows host, to another drive or an NTFS alternate data stream. Now any path segment containing a colon rejects the whole upload with `400`, for both zip and folder uploads. Docker (Linux) deployments were not affected.

### Added

- **Upload Agent Skills from a folder**: "AI Tools → Upload skill" now selects a folder by default, so there is no need to zip it first. When the folder holds several skills (for example `~/.agents/skills`), every directory containing a `SKILL.md` is installed as one skill; other `SKILL.md` files inside a skill directory are that skill's files, and `.git`, `__MACOSX`, and `.DS_Store` are not uploaded. A skill that is invalid, shares its name with another skill in the folder, or has the name of an existing skill (without "replace") is skipped and listed with its reason in the dialog while the others are installed; name conflicts can be resolved with "Replace existing skills with the same name". The new endpoint is `POST /api/skills/upload-folder`, with at most 1000 files (`MAX_SKILL_FOLDER_FILES`) and 50 MiB (`MAX_SKILL_UNCOMPRESSED_BYTES`) per folder and 500 files per skill; see [API reference 7.5](docs/api/skills_en.md#post-apiskillsupload-folder).

### Changed

- **Skills are installed on a worker thread**: writing skill files and database records during an upload no longer holds the main thread that serves every request, so other users' streamed answers do not pause during an upload; installs and deletions run one at a time, keeping database records and skill files in sync when the same skill is uploaded concurrently.

## [8.1.0] - 2026-11-03

### Security

- **Remote MCP OAuth hardened to the 2026-07-28 authorization specification**: the authorization callback checks `iss` per RFC 9207 against mix-up attacks between authorization servers; the authorization server metadata's `issuer` must be identical to the issuer used to fetch it; authorization servers that do not declare `code_challenge_methods_supported` with `S256` are refused (previously a missing field was allowed); authorization server endpoints must be HTTPS (loopback excepted), and so must the redirect address unless it is localhost; a dynamically registered client is bound to the authorization server that issued it, so a changed authorization server registers again and clears the tokens. Stored tokens keep working, and the rules apply the next time "OAuth authorization" is pressed; deployments serving AskMiao over plain HTTP on a non-localhost address need HTTPS to authorize.

### Added

- **MCP 2026-07-28**: the MCP client now speaks the latest stateless protocol first: every request carries the protocol version, `clientInfo`, and `clientCapabilities` in `_meta`, and `server/discover` returns the server's supported versions and capabilities; HTTP requests carry `MCP-Protocol-Version`, `Mcp-Method`, and `Mcp-Name`, mirror tool parameters marked `x-mcp-header` into `Mcp-Param-*` headers (encoded as `=?base64?…?=` when needed), and re-read the tool list and retry once on `HeaderMismatch`. Servers that only support the `initialize` handshake (`2025-11-25` through `2024-11-05`) keep working: stdio probes with `server/discover` and falls back to the handshake on an error or no reply within 5 seconds, HTTP decides from the body of a `400`/`404`/`405`, falling back further to the legacy HTTP+SSE transport when needed. The negotiated version is stored in the new `protocol_version` column (added automatically on startup), reused for tool calls, and renegotiated automatically when it stops working. A response asking for more input (`input_required`) is reported as a failure. See [API reference 6](docs/api/mcp_en.md).
- **Client ID Metadata Documents and step-up authorization for MCP OAuth**: when the authorization server supports Client ID Metadata Documents and AskMiao is served over HTTPS, the public `GET /api/mcp/oauth/client-metadata.json` URL becomes the `client_id` and no dynamic registration is needed; dynamic registration sends `application_type`. Scopes listed in the `401` `WWW-Authenticate` header now come first; a `403 insufficient_scope` while connecting records the required scopes, the admin page asks for re-authorization, and the next authorization adds them to the previous scopes.

### Changed

- **The built-in time MCP preset answers both protocol eras and declares tool annotations**: `mcp_time` answers both `server/discover` (`2026-07-28`) and `initialize` (legacy), `get_current_time` is marked `readOnlyHint: true`, `destructiveHint: false`, `idempotentHint: true`, and `openWorldHint: false`, and unknown methods get `Method not found` (previously no reply, so the client could only wait for its timeout).
- **MCP tool definitions and results**: a tool's `inputSchema` is normalized into a parameter schema every provider accepts before it reaches the model, resolving only `$ref`s inside the tool definition; a `$ref` to the network or another document (never downloaded) or, on the HTTP transport, an `x-mcp-header` that breaks the rules makes discovery skip the tool. Binary content in images, audio, and embedded resources in tool results no longer reaches the model (previously it was serialized as is and used up the 20,000-character result limit), `structuredContent` is passed along, and a JSON text block identical to it is dropped. The admin page shows each MCP server's negotiated protocol version, and the tool list shows `title` and the server-declared "read-only", "may change data", and "reaches outside" labels (annotations are untrusted per the specification and do not affect call approval).

## [8.0.2] - 2026-11-02

### Changed

- **Tests strip HTML tags with a character scan**: `rows.test.jsx` and `chatComponents.test.tsx` no longer strip tags with a single `replace(/<[^>]+>/g, '')` (CodeQL `js/incomplete-multi-character-sanitization`). No user-visible change.

## [8.0.1] - 2026-11-02

### Security

- **pypdf upgraded to 6.21.4**: fixes possible infinite loops, long runtimes, and large memory use on malicious PDFs, covering the trailer search in xref tables, page tree and cross-reference stream parsing, dictionary cloning, page labels, and encrypted files and strict-mode exceptions (GHSA-5849-834g-hvw5, GHSA-cggf-277g-3q54, GHSA-mfr5-77xh-9j7h, GHSA-42gh-23hr-vphw, GHSA-4vqv-7265-gm2w, GHSA-62m5-6wh8-28x7, GHSA-x3rh-gjgm-fmqc). Uploaded PDFs fall back to pypdf when PyMuPDF cannot read them, so before this upgrade a malicious file could use that path to stall background processing.

## [8.0.0] - 2026-11-02

> [!IMPORTANT]
> `.env` no longer configures any model provider. Document summaries and OCR of scanned PDFs use the shared connections an admin chooses under "Admin → System models"; after upgrading both are unset, so summaries are rule-based and scanned pages get no OCR. Deployments that set `FOUNDRY_*`, `OPENAI_*`, `ANTHROPIC_*`, `GEMINI_*`, or `LLM_API_BASE` in `.env` should:
>
> 1. Under "Admin → Shared API connections", create a shared connection for the same provider (copy the key, address, and models; if only the system models need it, grant it to yourself alone).
> 2. Under "Admin → System models", pick a model and a reasoning effort for "Document summary" and for "Scanned PDF recognition (OCR)"; the OCR model must accept image input, and `none` is recommended for small local models so they do not time out.
> 3. Delete the removed settings from `.env` (if left in place they are ignored).
>
> External programs calling `GET /api/tags` should use `GET /api/chat/models` instead (sign-in required; lists the models of the account's API connections).

### Added

- **System models**: the admin page gains a "System models" card that picks one shared connection, one of its models, and a reasoning effort (the same choices as chat, with levels the model does not support disabled) for document summaries and for OCR of scanned PDFs, stored in the new `system_models` table, which is created on startup. New `GET/PUT /api/admin/system-models` (admins only; changes are written to the security log as `ADMIN_SYSTEM_MODELS_UPDATED`). When the shared connection is deleted, or edited so that it no longer offers the chosen model, that purpose is cleared automatically.
- **Retrieval benchmark and chunk-level metrics**: golden sets can label short verbatim snippets in `relevant_passages`, and evaluation then also reports chunk-level precision@k, nDCG@k, snippet recall@k, MRR, and candidate recall (whether the candidates before reranking already contain the answer); a snippet missing from the knowledge base fails the evaluation. `scripts/evaluate_retrieval.py` gains `--corpus` (builds the knowledge base the way uploads do, on a temporary SQLite database and temporary indexes, without touching production data) and `--min-passage-ndcg`. Built-in benchmark: `backend/eval/corpus/` (12 fictional company documents and Taiwan's Mass Rapid Transit Act, 119 chunks) with `backend/eval/corpus_golden.jsonl` (103 positive and 15 negative cases); see [ADR-0007](docs/adr/0007-han-ngram-bm25-and-passage-level-evaluation_en.md).
- **OpenAPI 3.2, Arazzo, and Overlay**: custom API tools can import OpenAPI 3.2 (the `query` method, `additionalOperations`, `in: querystring`, `components.mediaTypes`, `$self`); each Arazzo 1.0/1.1 workflow becomes one tool that runs its steps in order and passes outputs through runtime expressions, with simple, regex, and JSONPath success criteria and end, goto, and retry actions (at most 50 steps and 300 seconds per run); Overlay 1.0–1.2 can be applied before importing (backed by a new RFC 9535 JSONPath implementation), and `POST /api/api-tools/parse-spec` gains an `overlays` field. See [API reference 5.1 and 5.10](docs/api/api-tools_en.md#post-apiapi-toolsparse-spec).
- **External `$ref` and JSON Schema 2020-12**: importing by URL downloads external reference documents through SSRF validation (at most 20, 30 MB in total), and `$id`, `$anchor`, `$defs`, and path item `$ref`s are resolved; `allOf`, `oneOf`/`anyOf` (with `discriminator`), `type` arrays, `const`, and `prefixItems` become parameter schemas every provider accepts. Parse results gain `warnings` listing what could not be imported fully.
- **Request IDs and more detailed logs**: every request gets an ID (a well-formed `X-Request-ID` is reused, otherwise one is generated) that appears in the `X-Request-ID` response header, on every log line written during the request, in the `request_id` field of `security.log`, and in the `request_id` of the chat stream's `error` event, so one ID finds everything a request logged. The new entries below contain no passwords, keys, tokens, cookies, or query parameter values, and no prompts or conversation content.
  - Every `/api` request writes one access line when it ends: method, path, status code, duration, response size, client IP, and user id.
  - Model calls record the duration, success or failure, the timeout in seconds and the exception class, and the token usage the provider returned (Ollama adds the time spent loading, reading the prompt, and generating); streams also record when the first text arrived.
  - Tool calls record the name, kind, duration, result status, and result size; calls that never ran because a research rule refused them, the user did not approve them, or no one could approve them get a line each too. The research loop's `調用工具` entry now records only parameter names, not their values, and the retriever's `Retrieval` entry records only the query length (`query_chars`), not the query itself.
  - Rate limiting no longer writes a line for every blocked request: an IP gets one line (with the path) when it is first blocked within a window, and another when the window ends with the number of blocked requests and the count per path.
  - `LOG_LEVEL` accepts only `DEBUG`, `INFO`, `WARNING`, `ERROR`, and `CRITICAL` and applies to all output, so `DEBUG` messages from third-party packages such as jieba no longer reach `app.log`; `security.log` now uses the same format as `app.log`. Programs that parse the logs should note the new `[request ID]` field after the level on every line.

### Changed

- **Document summaries use the chosen system model**: uploads, summary regeneration, and index rebuilds summarize with the "Document summary" system model and its reasoning effort, with `LLM_TIMEOUT` as the timeout; with none chosen no model is called and the rule-based summary is used directly, and uploads no longer query the model list at `LLM_API_BASE`.
- **OCR of scanned PDFs works with all five providers**: PDF pages with no text layer in knowledge-base uploads, index rebuilds, and chat attachments go to the "Scanned PDF recognition" system model through the same calling layer as chat, so vision models from OpenAI, Anthropic, Gemini, Microsoft Foundry, and Ollama all work (previously only Chat Completions on Foundry, OpenAI, and Gemini).
- **The official API addresses prefilled for new connections are fixed values**: `OPENAI_API_BASE`, `ANTHROPIC_API_BASE`, and `GEMINI_API_BASE` are no longer read.
- **Han unigram and bigram fields in BM25**: jieba's built-in dictionary leans Simplified and often mis-segments Traditional words (「大眾捷運系統」 → 「大眾捷／運系統」), so BM25 missed entirely when the query and the document were segmented differently. BM25 now also has `han_unigrams` and `han_bigrams` fields, and the query combines the terms of all three fields with OR. On the built-in benchmark candidate recall went from 0.971 to 1.000 and nDCG@5 from 0.898 to 0.907; on a 2,437-post corpus nDCG@5 went from 0.893 to 0.901. The BM25 index is about 70% larger and the median query time went from 1.0 to 2.6 ms. The tokenizer rules version becomes 3, so BM25 is rebuilt from the database chunks on the first start without recomputing vectors; there are no new settings.
- **Custom API tools send parameters by their OpenAPI style**: imported tools record each parameter's `style`, `explode`, `allowReserved`, and media type (the new `param_styles` column, added to the table automatically on startup). Paths support `label` and `matrix`, query strings support `deepObject`, `spaceDelimited`, `pipeDelimited`, and Swagger 2.0 `collectionFormat`, and cookie parameters and `in: cookie` API keys go into the `Cookie` header (they used to be sent as query parameters or body fields). Object query parameters no longer send a Python repr, booleans are always `true`/`false`, and arrays in `application/x-www-form-urlencoded` and `multipart/form-data` bodies are sent as repeated fields (previously a JSON string), matching the OpenAPI Encoding defaults.
- **Request bodies keep their declared media type**: `body_content_type` accepts any media type, and JSON-family types such as `application/merge-patch+json`, XML, plain text, and other types are sent as declared (previously everything fell back to `application/json`).
- **Stricter, more complete spec imports**: Swagger 1.x, OpenAPI 3.3 and later, and documents without a version are rejected (they used to be guessed as 3.0); path- and operation-level `servers`, relative server URLs, and Swagger 2.0 specs without `host` or `schemes` are completed from the document URL; parameters merge by name plus location, so same-named parameters in different locations no longer overwrite each other; duplicate tool names within one spec get numbered. Header parameters cannot set `Authorization`, `Content-Type`, `Cookie`, or admin-configured headers. OAuth flows that need user authorization and OpenID Connect map to Bearer with a reminder to enter a token.
- **Redesigned "AI tools" page**: the page header keeps only go to chat, refresh, and an "Add tool" menu; custom API tools, MCP servers, Agent Skills, and built-in tools each get a section whose title shows counts and how many are enabled or connected, and each item becomes one row (name, identifier, endpoint, status switch, and common actions), with parameters, trigger timing, the MCP tool list, and skill script settings behind "Details". Items with connection errors, credentials that cannot be decrypted, or missing skill files are listed together at the top of the page; sections show placeholder rows while loading and, when loading fails, say so inside the section with a retry button. The API spec import dialog is split into two steps, "Provide spec" and "Pick endpoints and import", Overlay moves into an optional expandable area, and the endpoint list uses a select-all checkbox that can be partly checked; the add and edit forms are split into basic info, request, authentication, and parameters. The page no longer scrolls sideways at phone width, and light and dark themes use the existing design tokens. API calls, fields, and submitted data are unchanged.
- **Redesigned "Chat" page**: the conversation is now a centered reading column, AI answers are no longer wrapped in cards, and your own messages sit on the right in a light bubble; the research trace, thinking process, tool approval, and sources share one style, and each source is numbered to match the [n] markers in the answer and opens to show the passage, relevance, and excerpt. Sidebar history is grouped into today, yesterday, the past 7 days, and earlier, with placeholder rows while it loads; a blank conversation lists suggested questions, and placeholder messages show while a conversation loads. On desktop the input box splits into a text row and a button row, dragging a file shows a drop hint, and skill suggestions float above the input instead of pushing the layout. While an answer streams, only that answer re-renders and older messages defer layout, so long conversations scroll more smoothly; screen readers announce when the AI asks to approve an external tool. The page no longer scrolls sideways at phone width, and light and dark themes use the existing design tokens. API calls, submitted data, and existing behavior such as Enter not sending while an input method is composing are unchanged.
- **OpenVINO reranking sends only the actual candidates and no longer loads the PyTorch model**: with `RERANKER_OPENVINO_DEVICE` set, the batch size varies from 1 to `RERANK_TOP_K` with the number of candidates instead of being padded to full. Interleaved in one process on an Intel Core Ultra 7 155U iGPU, 10 candidates went from 2.83 to 0.51 s, and the median of the built-in benchmark's 118 reranks (30–50 candidates each) went from 2.73 to 2.46 s. The first time a new number of candidates appears, compilation adds about 0.3 s. The top result and the relevance-threshold decisions match PyTorch exactly.
  - Only the tokenizer is loaded, which uses about 0.8 GB less resident memory.
  - The IR is now a single dynamic-shape file whose name includes a fingerprint of the model files: an updated model is converted again automatically, and changing `RERANK_TOP_K` or the length needs no new conversion. Conversion writes to a temporary file and then renames it, so an interruption cannot leave a broken IR.
  - A `RERANKER_OPENVINO_MAX_LENGTH` above the model's limit fails at startup.
  - The first start after upgrading converts the model once; the old `*_50x256.xml` and `*_50x256.bin` files in `DATA_DIR/openvino_cache` can be deleted.
- **The log directory comes from the required `LOG_DIR`, and backend tests no longer write to the real logs**: `app.log` and `security.log` both go to `LOG_DIR` (a relative path resolves against `backend/`; `security.log` used to go to `logs/` under the startup directory). `security.log` is opened when the first security event is written, and the whole pytest session writes to a temporary directory, so fake events from the Starlette TestClient (`client_ip` of `testclient`) no longer mix into the audit log. When upgrading, add `LOG_DIR=logs` to `.env` to keep the logs in `backend/logs/`; without it the backend does not start; see the [upgrade guide](docs/upgrading_en.md#upgrading-from-700-to-800).

### Fixed

- **Web search works again**: without `OLLAMA_API_KEY`, the DuckDuckGo fallback always returned 0 results and no error, because DuckDuckGo result links now put `rel` before `class` and the old pattern no longer matched. Results are now parsed one by one for title, URL, and snippet, a result without a snippet no longer shifts the others, and ads are skipped; a results page with nothing parsable returns an error, so the model knows the search failed and uses other data instead of treating it as no matches.
- **Web reading keeps the main content**: `web_fetch` used to turn navigation bars, sidebars, headers, and footers into text too, and since only the first 3500 characters are kept, documentation sites often came back as nothing but the sidebar (the OpenVINO docs page only reached its content at character 128,338). Pages with `<main>`, `role="main"`, or `<article>` now keep only that content, minus its `nav`, `aside`, and navigation or complementary roles; pages without one skip `nav`, `aside`, `header`, `footer`, and the matching ARIA roles across the page. The scan stays linear.
- **Answers no longer keep `[n]` markers that point to no source**: when the model writes citation numbers without looking anything up (for example a small local model with reasoning turned off), or uses a number that no tool result in this request carries, those markers are removed before the answer is sent and saved; numbers that match a source stay, and code blocks and inline code are left alone. Previously such numbers were only left out of the source list while the text still showed [1]. Messages already saved are not rewritten.
- **`app.log` no longer stops being written on Windows once it reaches the rotation size**: the backend loads `main.py` twice at startup, and the extra copy and the `RELOAD=true` watcher process both kept `app.log` open, so at 10 MiB it could not be renamed for rotation and every later entry was lost. Log files are now opened when the first entry is written, and the watcher process no longer keeps one open.

### Removed

- **Provider settings in `.env`**: `LLM_API_BASE`, `MODEL_NAME`, `AVAILABLE_MODELS`, `FOUNDRY_API_KEY`, `FOUNDRY_ENDPOINT`, `FOUNDRY_DEPLOYMENT` (and the old `AZURE_OPENAI_*` names), `OPENAI_API_KEY`, `OPENAI_API_BASE`, `OPENAI_VISION_MODEL`, `ANTHROPIC_API_KEY`, `ANTHROPIC_API_BASE`, `ANTHROPIC_MAX_TOKENS`, `GEMINI_API_KEY`, `GEMINI_API_BASE`, `GEMINI_VISION_MODEL`, `EXTERNAL_TAGS_URL`, and `ADD_NGROK_HEADER`. `LLM_TIMEOUT`, `LLM_TAGS_TIMEOUT`, `OLLAMA_TEMPERATURE`, `OLLAMA_NUM_PREDICT`, and `OLLAMA_NUM_CTX` stay and apply to every connection.
- **`GET /api/tags`**: it only returned the system model list from `.env`, and the frontend never used it.
- **`scripts/test_llm_clients.py`**: it only checked the `.env` model list and provider routing, which no longer exist.

---

## [7.0.0] - 2026-10-31

> [!IMPORTANT]
> Chat no longer uses the models and keys in `.env`. After upgrading, every account (admins included) needs an API connection to chat: an admin recreates the `.env` providers as shared connections under "Admin → Shared API connections" and picks the accounts that may use them, or each account adds its own key under "Profile → My API connections". `POST /api/chat/send` now requires `connection_id` and `model_name`.
>
> API clients need two more changes: `PUT /api/auth/me` only updates the email, so change passwords with `POST /api/auth/change-password`; `messages` in `GET /api/chat/conversations` and `GET /api/chat/conversations/{conversation_id}` is always an empty array, so read messages from `GET /api/chat/conversations/{conversation_id}/messages`. The backend and frontend dependencies are the same as in 6.0.0; see the [upgrade guide](docs/upgrading-legacy_en.md#upgrading-from-600-to-700).

### Security

- **Members' personal connections can only reach public addresses**: the API address is checked when a connection is saved, and every model call goes through the SSRF check and is pinned to the approved IP (the httpx2 client used by the Anthropic SDK included), so nobody can use their own connection to make the backend reach the internal network or cloud metadata services. Error messages never reveal the internal address a name resolved to. Admins' personal connections and shared connections may point at the internal network (for example a local Ollama).
- **Deactivating an account revokes its tokens**: deactivating an account sets `users.tokens_valid_after` to the current time. Its tokens already stopped working while it was deactivated; now the access and refresh tokens issued before deactivation do not come back when it is reactivated, and the account must sign in again.
- **Changing a connection's provider or API address drops the stored key**: an update to a personal or shared connection that changes `provider` or `api_base` without sending a new key clears the stored key, and providers that need a key return `400` asking for it again; `POST /api/llm-connections/discover-models` uses a stored connection's key only when both the provider and the API address match it. A stored key is never sent to another provider or address.
- **Usernames accept only Chinese characters, ASCII letters, digits, `_`, and `-`**: registration, admin account creation and editing, and `scripts/create_user.py` all apply the same rule. The previous `\w` rule also accepted look-alike letters such as Cyrillic, full-width letters, and a trailing newline, so a name could look identical to an existing account; existing accounts are unaffected and sign in as before.
- **A skill whose `allowed-tools` lists `run_skill_script` pre-approves only its own scripts**: previously, once such a skill was activated, scripts of other skills ran without approval for the rest of that question too.
- **Skill scripts stop when the chat is cancelled**: when the user stops an answer or the connection drops, a running `run_skill_script` script and its child processes are terminated instead of continuing in the background.
- **The `web_fetch` domain allowlist is checked on every redirect**: when `WEB_FETCH_ALLOWED_DOMAINS` is not `*`, each redirect target must be on the allowlist too (previously only the initial URL was checked, so an allowed site could redirect the request to any domain), and Ollama Web Fetch is no longer used (Ollama follows redirects on its side, so they cannot be checked hop by hop).
- **State-changing custom API tools no longer follow cross-origin redirects**: methods other than `GET`, `HEAD`, and `OPTIONS` follow only same-origin redirects, so the request body never goes to another domain; a refused redirect or more than 5 redirects gives `status_code` `400` with an `error` starting with 「上游轉址未跟隨：…」 (upstream redirect not followed) that says why, while SSRF rejections are still `403`.
- **A new `.dockerignore` at the repository root**: images built from the repository root leave out `.env` at any level, `backend/keys`, `backend/data`, `backend/logs`, `node_modules`, `.git`, `.venv`, and similar, so keys, data, and local settings are not packed into images.
- **`deploy/gen-env.sh` sets `COOKIE_SECURE` from `PUBLIC_ORIGIN`**: when `PUBLIC_ORIGIN` starts with `https://`, it writes `COOKIE_SECURE=true`, so the refresh token cookie is sent over HTTPS only.
- **The production image installs no test packages**: `deploy/Dockerfile.backend` skips `pytest`, `pytest-asyncio`, `psutil`, `iniconfig`, and `pluggy` from `requirements.txt`.
- **General logs can no longer be forged with extra lines**: `app.log` and console logs escape line breaks in messages as `\n`, so user-supplied text (such as a model name, tool name, or URL) cannot fake a normal-looking log line; exception tracebacks stay multi-line. Found by a CodeQL scan (`py/log-injection`).

### Added

- **Per-account API connections**: "Profile → My API connections" adds connections to OpenAI (or a compatible API), Anthropic Claude, Google Gemini, Microsoft Foundry, or Ollama, with an API address, key, model list, and the Claude output token limit. Only the owner sees and uses them. Keys are encrypted with `TOOL_SECRETS_KEY`; responses only say whether one is set (`has_api_key`). New endpoints: `GET/POST /api/llm-connections`, `PUT/DELETE /api/llm-connections/{id}`, `GET /api/llm-connections/providers`.
- **Shared connections granted by admins**: "Admin → Shared API connections" creates shared connections and picks which accounts may use them (all accounts, or only the checked ones); other accounts never see them in the model list. New endpoints: `GET/POST /api/admin/llm-connections`, `PUT/DELETE /api/admin/llm-connections/{id}`. Deleting an account deletes its personal connections and removes it from shared connection lists.
- **Connection test**: `POST /api/llm-connections/{id}/test` sends one short message with the chosen model and returns the reply or the reason it failed; owners test personal connections, admins test shared ones.
- The chat model menu groups models by connection (personal / shared) and tells accounts without any model to add one in their profile.
- **Fetch models from the API**: when adding or editing a connection, one click lists the models the provider reports (OpenAI-compatible `/models`, Gemini, Claude's Models API, Ollama's `/api/tags`) to check off; editing reuses the stored key. New endpoint: `POST /api/llm-connections/discover-models`. Foundry cannot list deployments, so those are still typed in.
- The account list of a shared connection is searchable, with select all / clear for the search results; deactivated accounts are labelled.
- **User management**:
  - Admins can add accounts in the admin dashboard (`POST /api/admin/users`, with the same rules as self-registration).
  - Admins can reset other accounts' passwords (`PUT /api/admin/users/{id}/password`), which signs that account out everywhere.
  - Editing an account lets admins check the shared connections it may use (`GET/PUT /api/admin/users/{id}/llm-connections`) and see its personal connections.
  - The user list is searchable and shows the last sign-in time.
- **Docker Compose deployment for a VM** (`deploy/`): `docker-compose.yml` runs PostgreSQL 17, the backend, and an nginx frontend, with the database and the backend's `data`, `keys`, and `logs` on named volumes. The backend image installs the CPU build of torch and skips the `nvidia-`, `triton`, and `cuda-` packages; nginx serves the frontend build and reverse-proxies `/api`, resolving the backend address through Docker's built-in DNS so a recreated backend container does not cause `502`; the frontend build converts `index.html` to LF first. `deploy/gen-env.sh` generates `deploy/.env` on the target host (the PostgreSQL and application account passwords, `TOOL_SECRETS_KEY`, and so on) from `PUBLIC_ORIGIN`, `WEB_PORT`, `NETWORK_SUBNET`, and `WEB_CONTAINER_IP`, so no secrets go into the repository.

### Changed

- **Chat only uses the connections an account may use**: `GET /api/chat/models` now requires sign-in and returns `{"connections": [{id, name, provider, scope, models}]}`; `connection_id` and `model_name` are required in `POST /api/chat/send`, which returns `400` when the connection is not the caller's own or granted to them, or the model is not in its list. It no longer falls back to `MODEL_NAME` or the keys in `.env`.
- The LLM settings in `.env` (`MODEL_NAME`, `AVAILABLE_MODELS`, the provider keys, and `LLM_API_BASE`) only serve background system work: AI summaries of uploaded documents and `GET /api/tags`.
- Self-registered accounts never use the operator's LLM keys; with `ALLOW_REGISTRATION=true`, remember that all accounts still share the knowledge base and the enabled tools.
- Admins cannot deactivate or delete their own account or remove their own admin rights (`400`), so the system always keeps someone who can manage it; `PUT /api/admin/users/{id}` validates the username and email format (`422` otherwise), and toggling admin rights sets `role` to `admin` or `user` accordingly.
- **`PUT /api/auth/me` only updates the email**: it no longer accepts `current_password` and `new_password` (they are ignored if sent, and the password does not change); change passwords with `POST /api/auth/change-password`.
- **Conversation endpoints no longer include messages**: `messages` in `GET /api/chat/conversations` (previously the 5 most recent per conversation) and `GET /api/chat/conversations/{conversation_id}` (previously the newest 500) is always an empty array; read messages page by page from `GET /api/chat/conversations/{conversation_id}/messages`. The `LIST_PREVIEW_MESSAGES` constant is removed.
- The `POST /api/documents/rebuild-index` response gains `failed_documents` (each with `document_id` and `filename`); when documents fail, `message` says how many, and the knowledge base page lists the failed file names.
- `scripts/reprocess_existing_docs.py` runs the same flow as the rebuild-index endpoint: it no longer clears every index first or regenerates every document's summary (hand-edited summaries are kept), and it lists the documents that failed.
- A BM25 index write that still fails after 3 attempts now fails the operation (uploading a file, deleting or rebuilding a document, or the BM25 rebuild at startup) instead of writing one error log line and leaving BM25 out of step with the vector index.
- **Claude caching, reasoning effort, and refusal fallback**: the last user message gets a cache breakpoint, so multi-turn chats and tool loops can read from the cache, and the log records `cache_read` and `cache_creation` token counts; reasoning effort `none` now sends effort `low` (previously nothing was sent, so the model used its higher default); `claude-opus-4-8`, `claude-opus-4-7`, `claude-opus-4-6`, and `claude-sonnet-4-6` explicitly enable adaptive thinking unless the effort is `none`; `claude-opus-5-5`, `claude-opus-5`, `claude-fable-5-1`, and `claude-sonnet-5-5` on the Claude API directly enable the server-side refusal fallback (`fallbacks: "default"`); tool loops use streaming, so long responses are no longer bound by a single request timeout.

### Fixed

#### Knowledge base and document extraction

- A document is split into Q&A pairs as an FAQ only when nothing but whitespace comes before its first 「Q：」 line: a manual with an FAQ section in the middle is now indexed in full, where previously everything before the first 「Q：」 line was left out of the index; Q&A pairs longer than `CHUNK_SIZE` are split further instead of becoming one chunk each.
- `search_knowledge_base` with `target_document` searches only that document's chunks: previously it took the top results from the whole knowledge base and then filtered them, so in a large knowledge base the document's chunks often did not make the cut and nothing was reported found.
- Documents left without any chunks by an interrupted upload (for example a backend crash) are indexed at startup, with the same extraction as a rebuild.
- Deleting a document returns `500` when removing it from the indexes fails, instead of reporting success; leftover chunks are removed by the reconciliation at the next startup.
- Rebuilding the index no longer clears the whole index first: each document's old chunks are replaced by its new ones, other documents stay searchable during the rebuild, and a document whose re-extraction or chunking fails keeps its old chunks and is listed in `failed_documents`.
- Query embeddings are computed outside the index lock, so other searches and document writes no longer queue behind them.
- PDF: before extraction, alternate glyphs in embedded TrueType fonts that the ToUnicode map leaves unmapped or maps to U+FFFD are mapped back to their source character through the font's GSUB single substitutions, so digits in Noto Sans TC exported by Illustrator, for example, are no longer extracted as 「俸」 or 「俻」; the font repair code that did not work is removed.
- A PDF with no extractable text on any page (for example a scan with OCR not configured or failing) is rejected with `400` and the reason, instead of being stored as the placeholder 「[本頁為圖檔或無可提取純文字]」 (page is an image or has no extractable text); different scans are no longer treated as duplicates because of identical placeholder text.
- An upload whose name matches an existing document (including one whose original file is missing) also gets a `_1`, `_2`, … suffix, and the suffixed name stays within `MAX_FILENAME_BYTES` (255 bytes in UTF-8).
- Failed uploads show the actual reason (an extraction limit, an invalid Office file, no extractable text, a password-protected PDF, and so on) instead of always 「安全驗證失敗」 (security check failed); password-protected PDFs and Chinese file names over 255 bytes now return `400` instead of `500`.
- When one file of a batch upload fails its database commit, the transaction is rolled back and the other files in the batch are processed as usual.
- PPTX extraction includes shapes and tables inside groups and each slide's speaker notes; DOCX extraction outputs paragraphs and tables in document order, so tables stay under their headings instead of all coming at the end.
- New SQLite databases create `rag_chunks` with `AUTOINCREMENT`, so deleted chunk ids are never reused; existing tables are unchanged.

#### Custom API tools, OpenAPI, and MCP

- Tool names given to the model are at most 64 characters (`MAX_TOOL_NAME_CHARS`): names generated from an OpenAPI `operationId` or an MCP tool, and overlong names already in the database, are truncated with an 8-character hash appended; creating a tool by hand or importing one with a name over 64 characters returns `400`. Previously an overlong name made the provider reject the whole request.
- Re-importing an OpenAPI spec keeps the stored headers and credentials (only fields this import sends with a value override them) and the tool's enabled state, so disabled tools are not re-enabled.
- When the request body is an array, string, number, or object without `properties`, the `request_body` from the model is sent as the whole body and keeps its full schema (such as an array's `items`); a non-object body with a form or `multipart/form-data` body type returns `400` with the reason.
- A `$ref` used in several places is expanded in full at each one (previously only a description remained from the second use on); at most 200 references (`MAX_OPENAPI_SCHEMA_REFS`) are expanded per parameter or body schema.
- Swagger 2.0 `in: formData` parameters become body fields and are sent as a form according to the endpoint's or the spec's top-level `consumes`.
- Parameters, request bodies, and security schemes given as a `$ref` import correctly: previously resolving them lost fields such as `name`, `in`, and `content`.
- Changing an MCP server's URL clears an OAuth client obtained through dynamic registration (a client entered by an admin is kept), so the old server's client is not carried to a new authorization server.
- The page title returned by `web_fetch` is the first `<title>`; pages with several `<title>` elements (for example inline SVG) no longer get the last one.

#### Chat and models

- When `run_skill_script` is offered, the system prompt and skill content no longer tell the model that 「本系統不會執行技能內的腳本」 (this system never runs scripts in skills); they explain that scripts run through `run_skill_script` and only scripts of the skills it lists can run.
- `PUT /api/auth/me` no longer saves a new email before a failing password check (the password fields are removed; see Changed).
- The conversation list and single-conversation endpoints no longer read messages and attachment content from the database.
- Follow-up questions include the text of earlier attachments: the text extracted from an attachment (at most `MAX_ATTACHMENT_TEXT_CHARS`, 50,000 characters, each) is saved back to its user message and carried in the history of later questions in the same conversation, at most 50,000 characters in total counted from the newest message back; the saved text counts against the attachment quota and is not saved once the quota is reached. Previously the model could not see earlier attachments in follow-up questions.
- "Load older messages" no longer shows duplicates after sending a message.
- The original `gpt-5`, `gpt-5-mini`, and `gpt-5-nano` get `minimal` for `none` and `high` for `xhigh` and `max`; always sending `none` with tools now applies only to `gpt-5.x` (these three models do not accept `none`).
- Looking up a Claude model's output limit no longer holds a global lock, so one slow connection does not make other Claude requests wait.
- `claude-haiku-4-5` no longer gets an effort it does not support (which returned `400`); `max_tokens` sent to Claude is the smaller of the configured output token limit (the API connection's setting, or `ANTHROPIC_MAX_TOKENS` for the system model) and the model's output limit from the Models API (not queried on Foundry), so models with a lower output limit no longer return `400`.
- Only PNG, JPEG, GIF, and WebP chat attachments go to the model as images, and SVG is read as text; other image formats (such as BMP or TIFF) and unreadable attachments (an invalid Office file, or a PDF that is password-protected or has no text) are not read, and the model is told why.
- Deleting a conversation while an answer is streaming no longer writes the assistant message into a newly created orphan conversation; the `done` event's `message_id` is then `null`.
- Removing the `[n]` citation markers of earlier answers from the history no longer touches code blocks and inline code (such as `arr[1]`).
- Setting `name`, `provider`, `api_base`, or `models` to `null` in a connection update returns `400` instead of causing a server error or storing an invalid model list.

#### Frontend

- The profile is read again on load and on every page change, so granting or removing admin rights takes effect without signing in again, and the admin pages check rights against the latest profile.
- Attachments over 15 MiB are rejected with a message as soon as they are selected.
- When an answer stream is interrupted, tool steps still running are marked 「結果不明」 (result unknown) instead of failed, with a reminder to check the result before resending so tools with side effects do not run twice.
- The knowledge base page no longer crashes when a document's `created_at` is null.
- The key hint in the connection form reflects whether the stored key will be kept: after the provider or API address changes, it asks for the key again, and the key becomes required for providers that need one.

#### Deployment and scripts

- A new `.gitattributes` keeps `*.sh` and `frontend/index.html` on LF line endings: Windows working copies with `core.autocrlf=true` converted them to CRLF, so `init-app-role.sh` failed inside the container and the CSP hash of the inline script in `index.html` no longer matched, leaving a blank page.
- `scripts/reset_faiss.py` deletes the indexes at `FAISS_INDEX_PATH`, `METADATA_PATH`, and `BM25_INDEX_DIR` from `.env` instead of hard-coded file names under `backend/data/`.

### Removed

- `scripts/migrate_sqlite_to_postgres.py`, which imported the long-removed `app.models.custom_agent` and could not run.
- Frontend code with no callers: `utils/logger.js`, `utils/offlineCache.jsx`, `utils/motion.js`, the unused exports of `utils/secureLogger.ts`, and `authService.updateProfile`, `authService.isAdmin`, `chatService.getConversations`, and `chatService.getConversation`.
- Backend code with no callers: `get_users`, `deactivate_user`, `activate_user`, `delete_user`, `update_user_role`, and `count_users` in `crud_user`; `TokenRefresh`, `PasswordReset`, and `UserCreate` in `schemas/auth.py`; `RSAKeyManager.load_private_key` and `load_public_key`; `jwt_auth.sanitize_username`; `ChunkStore.delete_ids`; `DocumentProcessor.get_file_info`; and the unused `allow_private_ips` and `allowed_schemes` parameters of the SSRF validation.

---

## [6.0.0] - 2026-10-26

### Security

- **Index metadata is stored as JSON**: the index metadata at `METADATA_PATH` (the last rebuild time and similar) is read and written as JSON, the default file name is now `data/index_metadata.json`, and the backend no longer reads this file with `pickle.load`, so tampering with it cannot run code in the backend (CWE-502). An existing `index_metadata.pkl` is no longer read; the last rebuild time shows as empty until the next index write. The BM25 index directory is still pickled by Whoosh, so `DATA_DIR` must still be writable only by the backend account.
- **Concurrent login requests no longer bypass the failure lockout**: the lockout is checked again after a password-hashing slot is acquired, and failures are recorded before the slot is released. Previously 40 wrong passwords sent at once were all verified, making the threshold useless; now, once locked, at most the 4 requests already being verified complete.
- **Login response time no longer reveals whether an account exists**: unknown and deactivated accounts verify the password against a dummy hash. Previously an existing account took about 76 ms and an unknown one 0.3 ms, so accounts could be listed even with registration closed.
- **The attachment quota can no longer be bypassed with concurrent sends**: messages with attachments check the quota and are written one at a time. Previously concurrent requests all saw the same old usage, so any signed-in account could exceed the 200 MiB limit.
- **Agent Skills trust boundary**: skills are installed by admins and their content reaches the model as instructions, not wrapped in `<untrusted_tool_result>`, but the system prompt says skills cannot override the data-safety and citation rules. Scripts inside skills are not executed by default; the model can only read them. Uploaded zips with absolute paths, `..`, drive letters, or symlinks are rejected, and the limit counts the bytes actually decompressed (`MAX_SKILL_UNCOMPRESSED_BYTES`, 50 MiB); `read_skill_resource` accepts only relative paths to UTF-8 text files inside the skill directory.
- **Skill scripts run only after an admin enables them and the user approves, and they are not sandboxed**: a skill's `allow_scripts` is off by default; once on, every `run_skill_script` call needs approval from the asking user in the chat (unless the skill's `allowed-tools` lists the tool). Scripts run in a temporary copy of the skill directory, inherit only the same minimal environment as `stdio` MCP (backend settings and keys are not passed), and the whole process group is killed on timeout; but they still run as the backend's OS account, can read any file that account can read, and can reach the network, so enable this only for trusted skills.
- **MCP OAuth state and tokens**: `state` is single-use and valid for 10 minutes, and tokens are obtained with PKCE (S256); an MCP server's OAuth settings and tokens are encrypted with `TOOL_SECRETS_KEY` like other tool credentials, and `client_secret` is masked in responses. The OAuth2 `client_secret` of custom API tools is masked too, and the access token and `client_secret` are replaced with `[已遮蔽]` ("redacted") when they appear in tool results.

### Added

- **Responses API**: `gpt-6*` (OpenAI) and Foundry deployments whose names start with `gpt-`, `o3`, or `o4` now use the Responses API, so tool calling works together with reasoning effort and reasoning items are sent back with tool results; other Foundry models (Kimi, Mistral, Grok, DeepSeek, Llama, `gpt-oss`) stay on Chat Completions and get no `reasoning_effort`.
- **Claude on Foundry**: deployments in `FOUNDRY_DEPLOYMENT` starting with `claude-` use `{FOUNDRY_ENDPOINT}/anthropic` (authenticated with `x-api-key`); a `FOUNDRY_ENDPOINT` that is not `*.services.ai.azure.com` fails with a clear error.
- The frontend reasoning levels gain `max`; levels a provider does not support are disabled and downgraded when sent (`xhigh` and `max` become `high` for Claude and Gemini, and `none` becomes `low` for Gemini 3 and later).
- Claude uses prompt caching (the system prompt and the last tool definition) and supports `output_config.effort`.
- Ollama: optional `OLLAMA_NUM_CTX`; when `LLM_API_BASE` points at `ollama.com`, `OLLAMA_API_KEY` is sent as `Authorization: Bearer` (including the model list query).
- Community files: [Contributing](.github/CONTRIBUTING_en.md), [Code of Conduct](.github/CODE_OF_CONDUCT_en.md), [Security Policy](.github/SECURITY_en.md), and [Accessibility Statement](.github/ACCESSIBILITY_en.md), each with a Traditional Chinese version. Security vulnerabilities are reported through GitHub private vulnerability reporting or email, with a first reply within 14 days and public disclosure no later than 90 days after the report; only the latest major version receives security fixes.
- Issue forms in `.github/ISSUE_TEMPLATE/` for bug reports, feature requests, documentation issues, and accessibility barriers, plus links to private security reporting and troubleshooting; a pull request template in `.github/pull_request_template.md` that lists the verification steps and the checks for documentation, the changelog, and intro site sync.
- Structured data is now parsed once by the new `app/services/structured_data/` into rendered text plus a record list; chunking uses the records directly instead of parsing them back out of the text with regular expressions.
  - `.jsonl` uploads are supported (one record per line); YAML is actually parsed with `yaml.safe_load`; CSV and XLSX use the first non-empty row as the header and turn every later row into a record, with row numbers matching the spreadsheet.
  - When the root is an object, each array-of-objects property becomes its own group of records, and the remaining top-level fields form one `【上下文】` (context) record.
  - Records longer than `CHUNK_SIZE` are split on whole field lines into parts that each repeat the record header with a `（2/3）` suffix, with `part` and `part_count` in the metadata.
- The domain profile has two new required fields: `record_label_fields` (label fields for record headers and `label`) and `record_ignore_fields` (fields dropped while parsing).
- Upload results gain `record_count` and `warning` (explaining when a structured format failed to parse or exceeded the limit and was handled as plain text); the rebuild-index response gains `records_detected` and `missing_source_files` (documents whose uploaded file is gone and that were rebuilt from the stored content). The frontend upload dialog and rebuild message show them.
- `MAX_KB_CATALOG_CHARS` (4,000 characters): caps the document catalog (file names and summaries) in the `search_knowledge_base` tool description; past it, only the first documents are listed and the rest are counted.
- `POST /api/documents/rebuild-index` returns `409` when called while a rebuild is running.
- [Agent Skills](https://agentskills.io) support: admins upload skills on the AI Tools page, and the model loads a skill's instructions and reference files on its own when a question calls for it.
  - Upload a `.zip` of the skill directory (`SKILL.md` at the root or inside a single top-level directory; the `.skill` extension is treated as zip) or a single `SKILL.md`. Installs are written to a staging directory and then renamed, and leftover staging directories are removed at startup. A `name` that breaks the spec or a missing `description` is rejected (`400`); other problems (a `name` that differs from the directory name, overlong fields, unknown frontmatter fields, an empty body, and so on) become warnings shown on the card, and the skill still loads.
  - With at least one enabled skill, the model gets two built-in tools, `activate_skill` and `read_skill_resource`: the tool description lists only skill names and descriptions (`MAX_SKILL_CATALOG_CHARS`, 8,000 characters), the `SKILL.md` body and file list arrive only after the model activates a skill, and text files inside the skill are read one at a time when needed; the system prompt also gains a 【技能規則】 (skill rules) section. With no enabled skills, neither the tools nor the rules appear.
  - A message starting with `/skill-name` loads that skill before sending and drops the prefix, and the research trace records an `activate_skill` step; typing `/` in the input lists matching skills (↑/↓ to choose, Enter or Tab to insert, Esc to dismiss).
  - New `/api/skills` endpoints: list enabled skills (any signed-in user), and list, view, upload, enable or disable, and delete skills (admins only); `GET /api/chat/tools` includes the two skill tools when skills are enabled.
  - New required setting `SKILLS_DIR` (the skill file directory, one subdirectory per skill) and table `agent_skills` (created automatically at startup).
  - Admins can turn on `allow_scripts` for a skill: such skills add a `run_skill_script` tool that runs `.py` (the backend's Python, with `-I`), `.sh` (bash), and `.js`/`.mjs` (node, when the interpreter is installed) files inside the skill, returning `exit_code`, `timed_out`, `duration_seconds`, `stdout`, `stderr`, and `output_truncated`; limits on run time, output, arguments, and concurrency are the `MAX_SKILL_SCRIPT_*` constants in the configuration reference.
  - After a skill is activated (by the model or `/skill-name`), the tool names in its `allowed-tools` (the part before any `(`) no longer ask for approval for the rest of that question.
  - Admins can restrict a skill to specific users (`allowed_user_ids`): other users do not see it in their tool list, `/` suggestions, `GET /api/skills/enabled`, or `GET /api/chat/tools`, and cannot activate, read, or run it. New `PATCH /api/skills/{id}/settings` sets both options, and skill objects gain `allow_scripts` and `allowed_user_ids`; `agent_skills` gains matching columns (added automatically at startup).
- Remote MCP servers support OAuth authorization (MCP authorization specification `2025-06-18`): click “OAuth 授權” (OAuth authorize) on an HTTP / SSE server card, and the backend finds the authorization server through `WWW-Authenticate` or `/.well-known/oauth-protected-resource`, uses the admin-entered client or obtains one through dynamic registration (RFC 7591), and gets tokens with the authorization code flow and PKCE, sending `resource` (RFC 8707); later requests carry the Bearer token, which is refreshed with the refresh token when it is about to expire or a connection gets `401`. New `POST /api/mcp/servers/{id}/oauth/start`, `DELETE /api/mcp/servers/{id}/oauth`, and the public callback `GET /api/mcp/oauth/callback`; `mcp_servers` gains `oauth_config` and `oauth_tokens` (added automatically at startup).
- MCP resources and prompts: discovery also reads `resources/list` and `prompts/list` when the server declares the capability, stores them in the new columns `discovered_resources` and `discovered_prompts` (added automatically at startup), and lists them on the server card; the agent gains `read_mcp_resource` and `get_mcp_prompt`, which accept only listed URIs and prompt names and follow the server's `requires_approval`. The lists in the tool descriptions are capped by `MAX_MCP_CATALOG_CHARS` (8,000 characters).
- When `initialize` on an HTTP MCP server returns `400`, `404`, or `405`, the client falls back to the legacy HTTP+SSE transport (a GET opens the SSE stream and waits for the `endpoint` event, whose endpoint must be on the same origin as the SSE URL); when the server ends a Streamable HTTP session with `404`, the client re-initializes once and retries, and closing the connection ends the session with `DELETE`.
- Custom API tools support OAuth2 client credentials (`auth_type` `oauth2_client_credentials`): the access token is fetched from `token_url` and cached until 30 seconds before it expires, and a `401` from the API fetches a new token and retries once; if no token can be obtained, the result is `502` with an error code.
- OpenAPI import reads the spec's `securitySchemes` (3.x) or `securityDefinitions` (2.0) and `security`, and fills each endpoint's `auth_type` and `auth_config` fields (API key name and location, Basic, Bearer, OAuth2 client credentials `token_url` and scopes); the actual credentials are entered by editing the tool after import.
- Custom API tools gain `body_content_type`: the request body can be sent as `application/json`, `application/x-www-form-urlencoded`, or `multipart/form-data` (without files), and OpenAPI import picks it from the spec; `custom_api_tools` gains the column (added automatically at startup, `application/json` for existing tools).
- The intro site gains a 75-second intro video (`site/assets/film/`) with a transcript. Product footage comes from a running AskMiao instance, and the answers on screen were generated by a local Ollama model; background music ducks while the video plays.
- The intro site gains background music and interaction sounds. The sound toggle in the navigation bar is on by default and remembers the choice in `localStorage`; because browsers block autoplay, playback starts after the first click or key press, and pauses while the tab is in the background. The music and sounds are original arrangements made from CC0 samples, shipped as Opus and AAC (`site/assets/audio/`).
- The intro site gains a "Coming next" section covering Agent Skills, MCP updated to the 2025-06-18 spec, OpenAPI import with authentication, the structured data rework, and four security fixes, with a reminder of the settings to add before upgrading.

### Changed

- **The minimum Python version moves from 3.10 to 3.12**: the code already uses 3.12-only syntax, and `requirements.txt` is regenerated with `--python-version 3.12` (dropping the 3.10 and 3.11 specific package versions and markers); an existing 3.10 or 3.11 environment must be replaced with 3.12 before reinstalling the packages.
- **Azure OpenAI is renamed Microsoft Foundry**: the settings become `FOUNDRY_API_KEY`, `FOUNDRY_ENDPOINT`, and `FOUNDRY_DEPLOYMENT`; the old `AZURE_OPENAI_*` names are still read (the new names win when both are set); the internal provider id changes from `azure` to `foundry`.
- Built-in model lists updated: OpenAI adds `gpt-6.1-sol`, Claude adds `claude-sonnet-5-5` and `claude-haiku-5-5`, and Gemini becomes `gemini-4-argon`, `gemini-3.8-flash`, `gemini-3.6-flash`, `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite` (the retired `gemini-3-pro` and the unlisted `gemini-3.5-flash` are removed); `GEMINI_VISION_MODEL` now defaults to `gemini-3.8-flash`.
- `reasoning_effort` is now also sent to Claude (`output_config.effort`), Gemini (mapped to `minimal` through `high`), and Ollama (mapped to `think`), not only to OpenAI and Foundry.
- The README's Contributing section is now a summary; the full rules, including the intro site sync list, moved to `.github/CONTRIBUTING_en.md`.
- Structured record text always uses the original field names, one `key: value` per line, with nested objects flattened into dotted paths (`contact.email`, `items[0].name`) instead of translating fields into Chinese labels for author, content, link, and tags; dates are written in ISO format. Headers read `【記錄 3】`, `【data 記錄 3】`, `【第 5 列】`, or `【工作表1 第 5 列】` depending on the source, followed by the label value.
- Structured formats (JSON, JSONL, YAML, CSV, XLSX) no longer go through Q&A detection; `qa_pairs` and `qa_pairs_detected` count only real Q&A pairs.
- `filter_and_count_records` merges the parts of each record by `(document_id, record_index)` before filtering, so every record counts once; the result fields `author` and `link` became `label` and `links`, and every URL in `links` may be read with `web_fetch`.
- AI summaries of structured data include the record count, format, and field names; rule-based summaries no longer depend on Chinese field labels.
- Base64 images and SVGs inside values are replaced by placeholders while the field is kept; the list of noise fields dropped by name moved from the code to `record_ignore_fields`.
- Rebuilding the index summarizes only documents without a summary and keeps existing summaries, including hand-edited ones; the confirmation dialog now says the knowledge base returns nothing during a rebuild.
- `GET /api/documents/` and `GET /api/admin/documents` return only the fields the lists need (no `content`), run as sync routes in the thread pool, and no longer call the model for documents without a summary during the request.
- Adding documents and `POST /api/admin/vector-store/reindex` compute embeddings outside the index lock, so other people's searches no longer wait while a large file is uploaded or vectors are recomputed.
- `/api/tags` and `/api/chat/models` share one model list and default model rule (`MODEL_NAME`, then the first Azure deployment, then the remote list's default); the remote list is fetched with httpx.
- Deleting an account keeps the documents it uploaded and the tools it created, setting `uploaded_by` and `created_by` to null.
- Password hashing uses `argon2-cffi`'s `PasswordHasher`; the hash format and parameters are unchanged.
- The frontend sends only one access token refresh at a time, shared by axios and chat sends; an expired token is refreshed directly instead of the sign-in state being cleared first.
- The AI Tools page is split into `frontend/src/pages/AiTools/`: the tool lists stay in `index.jsx`, and the five dialogs (OpenAPI import, custom API tool form and test, MCP server form, MCP tool test) are each their own component, mounted only while open; converting between form fields and API data moved to `forms.js`, now with tests. The UI and behavior are unchanged.
- The intro site hero gains a Scorpius constellation (stars light up in turn and carry [1]–[3]; Antares echoes the mascot's red tail) and a clickable mascot. Motion respects `prefers-reduced-motion` and pauses while off screen. The supported upload format count is updated to 28.

### Fixed

- Fixed `gpt-6` and `gpt-5.6` style models being rejected on Chat Completions when tools and reasoning are combined (they now use the Responses API).
- Fixed Claude not seeing failed tool calls as errors (`is_error` is now set), and `pause_turn` and `model_context_window_exceeded` being treated as normal replies.
- Fixed Ollama answers being silently cut off when an error arrives mid-stream, and `think` receiving effort names it does not accept; multi-turn tool calls now send `thinking` back.
- **HTTP MCP servers use Streamable HTTP**: requests send `Accept: application/json, text/event-stream`, SSE responses are accepted, later requests carry the server-issued `Mcp-Session-Id` and `MCP-Protocol-Version`, and `notifications/initialized` is sent after the handshake; the protocol version is now `2025-06-18`. Previously only a JSON POST was sent, so most remote servers built to the current specification could not connect.
- `tools/list` follows `nextCursor` through every page (at most 50), so servers with many tools no longer return only the first page.
- The MCP handshake no longer declares the unimplemented `sampling` and `roots` capabilities; stdio skips server-initiated requests whose id happens to match while waiting for a response.
- OpenAPI endpoints whose spec declares a form body no longer always send the body as JSON.
- The tool form on the AI Tools page saved the API key as `token`, so API key auth set up in the UI never sent the key; the form now shows the fields for each auth type and a body format selector.
- The skill detail `load_error` no longer includes the exception message; it is a fixed message with an error code (CodeQL `py/stack-trace-exposure`).
- Nested objects and arrays in structured data are no longer dropped; JSON objects no longer keep only top-level strings, numbers, and booleans.
- Uploads store the content with surrounding whitespace removed, matching the value the duplicate check compares.
- When cleanup of an admin-uploaded JSON file failed, the second parse no longer bypasses the parse limit.
- The `--uploads` and `--out` defaults of `scripts/docx_to_txt.py` use `/` separators, so on Linux and macOS they are no longer read as a single file name that reports a missing directory.
- The first message sent after staying idle past the access token lifetime no longer fails: chat sends use `fetch`, which never refreshed the token, so they got `401` (or `413` with attachments over 1 MiB) until the page was reloaded.
- Times of conversations, accounts, and documents are no longer 8 hours early: the backend returns times without a time zone, and the frontend now parses them as UTC (`utils/serverDate.ts`).
- A wrong tool argument from the model (such as a `null` or text `top_k`, or arguments that are not an object) no longer ends the whole answer; the model gets an error code instead.
- Rebuilding the index no longer overwrites hand-edited summaries, and two tabs rebuilding at once no longer write every chunk twice.
- With many documents, the knowledge-base catalog no longer adds tens of thousands of characters to every model call or exceeds the model's context window.
- The tool list at the start of a chat is assembled in a worker thread, and the sync document summary no longer calls the model while holding a lock, which could stall the whole backend waiting for it.
- `created_by` of custom API tools and MCP servers was always null; it now records the admin who created them, and deleting an account that created tools or uploaded documents no longer fails on PostgreSQL foreign keys.
- Per-request timeouts on model calls no longer stretch the wait for a connection pool slot from 15 seconds to 18 to 120 seconds.
- `requirements.txt` is regenerated with the command in CONTRIBUTING: Dependabot updates had stripped the platform and Python version markers, so Windows and macOS tried to install Linux-only nvidia packages and Python 3.10 and 3.11 could not install the locked numpy.
- The API reference for `DELETE /api/admin/documents/{document_id}` now matches the behavior: the uploaded file is deleted too.

### Removed

- `DocumentProcessor.split_structured_records`, `_clean_structured_data`, and `_extract_from_code_or_data`, along with the `【設定模組: key】` chunks and the `json_key` and `tags` metadata.
- Code with no callers: `security_monitor.py`, `audit_logger.py`, `batch_processor.py`, `models/payloads.py`, `healthcheck.py` (which checked a nonexistent `/api/admin/stats`), `intrusion_detection.py` (rate-limit `429` responses now just log a warning), `input_validator.py` (its file name check duplicated `documents.py`, and its SSRF check was used only by tests), `ResearchAgent.run_research`, `RAGManager.reset_instance`, the compatibility functions in `redis_client`, unused `security_logging` helpers, and in the frontend `pages/Chat.jsx` (empty), `authService.refreshAccessToken`, `validateToken`, `chatService.sendMessage`, and `networkMonitor.pingServer`.
- The settings `ADMIN_API_KEY` (required, yet no route used it), `ENABLE_BATCH_ACCUMULATION`, `BATCH_ACCUMULATOR_SIZE`, and `BASE_URL`; they are ignored if left in `.env`.
- The agent's tool-turn limit and the `AGENT_MAX_TURNS` setting: the research loop now runs until the model stops calling tools, and the setting is ignored if left in `.env`. If the model keeps calling tools, that question does not end on its own.
- The direct backend dependencies `passlib`, `websockets`, and `requests` (the last two remain indirect dependencies of other packages).
- `raw_result` in MCP tool results, which duplicated `content`.
- The `custom_agents` table, which no feature used, from `init.sql` and the migration script (an existing table in your database is not dropped).

> [!IMPORTANT]
> Before upgrading, add `record_label_fields` and `record_ignore_fields` to the domain profile and `SKILLS_DIR` to `.env`, or the backend will not start, and reinstall the backend packages from the new `requirements.txt`; after upgrading, have an admin run "Rebuild index" once so existing documents switch to the new record format. See the [upgrade guide](docs/upgrading-legacy_en.md#upgrading-from-500-to-600).

---

## [5.0.0] - 2026-10-10

This release addresses the findings of a second security audit: chat attachment parsing has a memory budget, failed logins pause the account or source address, a password change revokes every token, self-registration can be turned off, tool credentials are encrypted at rest and no longer readable through the admin API, custom API tools accept only declared parameters, dependencies are pinned by hash, and PostgreSQL is accessed as a non-superuser.

> [!WARNING]
> **This release requires manual changes.** Before upgrading, work through the [upgrade guide](docs/upgrading-legacy_en.md#upgrading-from-400-to-500):
>
> - `.env` has 10 new required settings: `ALLOW_REGISTRATION`, `LOGIN_MAX_FAILURES_PER_ACCOUNT`, `LOGIN_MAX_FAILURES_PER_ADDRESS`, `LOGIN_FAILURE_WINDOW_SECONDS`, `LOGIN_LOCKOUT_SECONDS`, `TOOL_SECRETS_KEY`, `HOST`, `RELOAD`, `COOKIE_SECURE`, and `ENABLE_API_DOCS`. The backend does not start if any is missing, and `TOOL_SECRETS_KEY` must be a Fernet key generated for each deployment.
> - `HOST` and `RELOAD` no longer default to `0.0.0.0` and `true`, and `COOKIE_SECURE` is no longer derived from `ENVIRONMENT`; `/docs`, `/redoc`, and `/openapi.json` are served only with `ENABLE_API_DOCS=true`.
> - With `backend/docker-compose.yml`, `POSTGRES_APP_USER` and `POSTGRES_APP_PASSWORD` are required and `DATABASE_URL` must use that non-superuser account; for an existing data volume, recreate the container with the new settings and then run `20-app-role.sh` once.
> - stdio MCP subprocesses now run in a fresh empty temporary directory, so paths in `command` and `args` that were relative to the backend's working directory must become absolute.
> - Tool parameters not declared in `parameters_schema` return `400`; `GET /api/external-tags` and the WebSocket `/api/chat/ws/{user_id}` are removed; the `POST /api/api-tools/parse-spec` response no longer includes `raw_spec`.
> - To add or upgrade a backend package, edit `requirements.in` and regenerate `requirements.txt`; JWT handling moved from python-jose to PyJWT, so reinstall the backend packages from the new `requirements.txt`; `bun install` fails when `bun.lock` and `package.json` disagree.
> - After a password change, every session, including the current one, must sign in again with the new password.

### Security

#### Authentication and accounts

- **Login failure throttling**: once one login identifier (case-insensitive) or one source address reaches its failure threshold within `LOGIN_FAILURE_WINDOW_SECONDS`, logins for that identifier or address pause for `LOGIN_LOCKOUT_SECONDS` with `429` and `Retry-After`. Unknown accounts are counted too, the right password is not accepted during a lockout, and the response does not reveal whether the password was correct (CWE-307).
- **A password change revokes every token**: `users` gains `tokens_valid_after`, which is set to the current time on a password change; access and refresh tokens issued before it are rejected. Token `iat` values keep microseconds, so tokens issued earlier in the same second are rejected too, and a stolen refresh token cannot keep renewing after the victim changes their password. `POST /api/auth/change-password` and a `PUT /api/auth/me` that sets a new password clear the refresh token cookie; accounts created while an older version was running, which have no value in this column, are backfilled with `created_at` on every start (CWE-613).
- **Self-registration can be turned off**: with the new required `ALLOW_REGISTRATION` set to false, `POST /api/auth/register` returns `403` and writes a security log entry, and accounts (including the first admin) are created with `scripts/create_user.py`. Previously anyone who could reach the API could register, query the whole knowledge base, and call the enabled tools with the operator's credentials (CWE-284).
- **The admin user API no longer returns password hashes**: `GET /api/admin/users` and `PUT /api/admin/users/{user_id}` filter fields through `UserProfile`, so responses no longer contain `hashed_password` (CWE-200).
- **PyJWT replaces python-jose**: python-jose up to 3.5.0 accepts a DER-encoded public key without PEM armor as an HMAC key, so a verifier that does not restrict algorithms accepts HS256 tokens forged with the server's public key (an incomplete fix for CVE-2024-33663); its dependency ecdsa is subject to the Minerva timing attack on P-256 (CVE-2024-23342). Neither has a patched release. This project already accepts only RS256 when decoding and does not use ECDSA, so neither was exploitable, but both packages came with the install. With PyJWT, python-jose, ecdsa, and rsa, pyasn1, and six (used only by them) are no longer installed, and HS256 tokens signed by hand with a shared string or the PEM or DER public key are all rejected. PyJWT also rejects tokens whose issue time is in the future (CWE-347, CWE-208).
- **Revoked tokens stay revoked until they would have expired**: `revoke_token` computed how long to keep a revoked token as `exp - datetime.utcnow().timestamp()`, and `timestamp()` treats a naive datetime as local time: on a server in a negative UTC offset (for example in the Americas) the result was 0, so the revocation lasted 1 second and a logged-out or rotated access token became usable again; at UTC+8 tokens were kept 8 hours longer than needed. It now uses `time.time()` (CWE-613).
- **Logout works with an expired access token**: `POST /api/auth/logout` verifies only the access token's signature, so it still revokes the refresh token and clears the cookie after the access token expires; the `Authorization` header is still required, so a cross-site form cannot trigger a logout (CWE-613).
- Admin changes to an account's role or status and account deletions are written to the security log (`ADMIN_USER_UPDATED`, `ADMIN_USER_DELETED`) with the acting admin and the changes (CWE-778).
- The JWT private key is created with mode `0600` from the start instead of being written with default permissions and changed afterwards; a newly created `backend/keys/` is `0700` (CWE-276).

#### Deployment and dependencies

- **PostgreSQL is accessed as a non-superuser**: `docker-compose.yml` requires `POSTGRES_APP_USER` and `POSTGRES_APP_PASSWORD`, and `backend/init-app-role.sh` runs after `init.sql` to create the account, grant `USAGE` and `CREATE` on the `public` schema, and hand it ownership of existing tables. A SQL injection can no longer run system commands with `COPY ... TO PROGRAM` or read server files (CWE-250).
- **Insecure defaults are now required settings**: `HOST`, `RELOAD`, and `COOKIE_SECURE` no longer default to listening on all interfaces, auto-reloading, or deriving Secure from `ENVIRONMENT`; the new required `ENABLE_API_DOCS` turns off the interactive documentation that lists every endpoint and parameter (CWE-1188).
- **Dependencies are pinned by hash**: `backend/requirements.in` lists only direct dependencies, and `requirements.txt` is generated with `uv pip compile --universal --generate-hashes` and verified on install; `frontend/bun.lock` is committed and `frozenLockfile = true`. Previously neither side pinned versions, so every install took the newest release available at the time (CWE-1357, CWE-494).
- Removed `GET /api/external-tags`, which needed no login, was not cached, and relayed upstream JSON as is, and the WebSocket `/api/chat/ws/{user_id}`, which needed no authentication and bypassed rate limiting; the frontend used neither (CWE-306).
- The larger upload body limit applies only to requests whose token carries `is_admin`, so regular users cannot make the backend parse a multipart body of about 500 MiB; the rate limiter tracks a bounded number of addresses and evicts the least recently active first (CWE-770).

#### Tool credentials and outbound requests

- **Tool credentials are encrypted at rest**: custom API tools' `headers` and `auth_config` and MCP servers' `env_vars` and `headers` are encrypted with `TOOL_SECRETS_KEY` (Fernet) before they reach the database, and existing plaintext rows are encrypted at startup. Admin API responses show `••••••••` in place of secret values, and fields sent back masked keep their stored value on update. They used to be stored in plaintext and returned as is (CWE-312, CWE-522).
- **Custom API tools accept only declared parameters**: parameters must be declared in `parameters_schema`, and body fields are checked too when `request_body` has a schema with declared properties. Query parameters in the tool URL are fixed by the admin, and a call that supplies a parameter with the same name is rejected. Previously every key from the model was sent, and on httpx 0.28 any query parameter replaced the fixed parameters in the URL entirely (CWE-20, CWE-915).
- **Redirects are followed manually**: custom API tools and HTTP MCP never read the body of a redirect response, and the whole call has a deadline (custom API tools return `504` when it passes, HTTP MCP returns a tool error with an error ID); HTTP MCP follows only same-origin redirects, so admin-configured headers and the JSON-RPC body are never sent to another domain (CWE-200, CWE-400).
- **MCP subprocesses and errors**: stdio subprocesses run in a fresh empty temporary directory, waiting for a free slot has a timeout, stderr is drained continuously, and a single message line is capped at 4 MiB; only tools whose names match `[A-Za-z0-9_.-]{1,128}` are kept; tool failures return only an error ID, and startup failures no longer include the command's arguments (CWE-400, CWE-209).
- User-supplied URLs (`web_fetch`) and admin-configured endpoints use separate DNS thread pools, so a slow domain cannot stall the SSRF checks for tools and spec imports; the SSRF deny list explicitly covers 6to4 (`2002::/16`) and NAT64 local-use (`64:ff9b:1::/48`) (CWE-400, CWE-918).
- Fixed query parameter values in a tool URL (which may be keys written into the URL) no longer appear in URLs returned to the model and the user; the `approval_required` event gains `target`, which names where the request is actually sent (CWE-200).
- OpenAPI specs with YAML aliases are rejected: the event stream is checked first (syntax only, no objects are built), and only a spec without aliases is loaded with `yaml.safe_load`; the parse result no longer carries the whole raw spec (CWE-776, CWE-502).

#### Resource limits

- **A parsing budget for chat attachments**: admin uploads and chat attachments each use their own `ExtractionLimits`. For chat attachments, the XML parts of a docx or pptx that are built into a DOM, counted from `[Content_Types].xml` so renaming does not bypass the check, are capped at 8 MiB; the total uncompressed size is capped at 64 MiB and the member count at 10,000, and the compression ratio is checked for the whole file as well as for each member. JSON and code over 2,000,000 characters are not passed to `json.loads`. At most 2 attachments are parsed at a time per process, and an attachment over budget is reported to the model as unread (CWE-409, CWE-400).
- The separator pattern in `split_structured_records` now runs in linear time (CWE-1333).

#### Frontend

- **The build ships a CSP**: `bun run build` writes a CSP `<meta>` tag into `index.html` that allows only the built scripts and the hashes of the inline scripts in `index.html`, adds the API origin from `VITE_API_BASE`/`VITE_API_URL` to `connect-src`, and allows images only from the same origin, `data:`, and `blob:`. Even when the web server sets no CSP, injected HTML cannot run scripts (CWE-79).
- **The tool approval card shows everything**: it lists where the request is sent and every parameter, no longer inside a scrolling box, and marks control and format characters (bidirectional controls, zero-width characters, Unicode tag characters, and so on) as `⟦U+…⟧` (CWE-451).
- **External links show the real site**: whether a link is external is decided from the resolved URL; external links open in a new tab and name the actual host, a Markdown `title` cannot replace the URL hint, and external links no longer get the in-app action button style (CWE-451).
- Failed requests log only the status code and error message to the console, not the axios error object with passwords, API keys, and access tokens (CWE-532).
- When the logout request fails, the login page says so: the server did not revoke the refresh token, and the httpOnly cookie holding it can still obtain access tokens until it expires (CWE-613).
- **Markdown autolinks no longer freeze the chat page**: remark-gfm's autolink transform (mdast-util-gfm-autolink-literal 2.0.1, the latest release) takes time quadratic in length on a long run of dots, hyphens, underscores, or plus signs, or on repeated `www.`; 50,000 characters took about 2.6 seconds, during which the chat page stopped responding, and it happened again every time the conversation was opened. Answers now use `remarkGfmSafe`, which reuses remark-gfm but estimates each text node's scan cost in linear time before the transform and skips autolinking in nodes over the limit; everything else renders exactly as with remark-gfm, and the same input takes about 0.03 seconds (CWE-1333).
- Research trace arguments and output previews are always rendered as text, so an object from the model no longer crashes the conversation page (the trace is stored in the database, so the page used to crash every time the conversation was opened); the post author field no longer uses a pattern that backtracks in quadratic time on a long run of dots (CWE-1333).

### Added

- Required settings `ALLOW_REGISTRATION`, `LOGIN_MAX_FAILURES_PER_ACCOUNT`, `LOGIN_MAX_FAILURES_PER_ADDRESS`, `LOGIN_FAILURE_WINDOW_SECONDS`, `LOGIN_LOCKOUT_SECONDS`, `TOOL_SECRETS_KEY`, `HOST`, `RELOAD`, `COOKIE_SECURE`, and `ENABLE_API_DOCS`; `POSTGRES_APP_USER` and `POSTGRES_APP_PASSWORD` in `docker-compose.yml`.
- `GET /api/auth/registration` reports whether self-registration is open; the frontend uses it to hide the sign-up link on the login page and shows an explanation on the sign-up page.
- `backend/scripts/create_user.py` creates an account with an interactively entered password, applying the same rules as registration; `--admin` creates an admin.
- `backend/init-app-role.sh` (the PostgreSQL application account, safe to rerun), `backend/requirements.in`, and `frontend/bun.lock`.
- Tool and MCP server responses from the admin API gain `credentials_unreadable`, so credentials that cannot be decrypted with the current key can be re-entered instead of breaking the page; meanwhile the tool test and MCP discover endpoints return `400` saying the credentials must be entered again, and the AI tools page shows a notice on the card and in the edit dialog.
- The quick starts in the README and on the website now generate `TOOL_SECRETS_KEY`, create the first admin with `scripts/create_user.py`, and list all 20 required settings; the [upgrade guide](docs/upgrading-legacy_en.md#upgrading-from-400-to-500) covers this release.
- New backend tests `test_admin_user_api.py`, `test_login_throttle.py`, `test_registration.py`, and `test_tool_secrets.py`, and the frontend test `remarkGfmSafe.test.tsx`.
- **"Tool approval" section on the website**: an interactive approval card (approve, deny, simulate a timeout) that shows the resulting SSE events such as `approval_required` and `approval_resolved`, plus a switch between HTTP methods that shows a custom API tool's default approval rule, matching `tool_approval.py`.
- The website gains a 4.0.0 release pill and stats row, a "Every entry point has a limit" resource-limit table in the security section, and ADR-0006 in the documentation list.
- The README gains "What's new in 4.0.0", "Tool call approval", "Threat coverage", and "Key resource limits" sections, and two troubleshooting entries on approval timeouts and read-only tools asking for approval.
- **"5.0.0" release section on the website**: an interactive login-throttling demo (wrong passwords, an identifier in different case, a nonexistent account, and many accounts tried in turn, with counting, lockout, and `429`/`Retry-After` responses matching `login_throttle.py`), a password-change demo that compares each token's `iat` with `tokens_valid_after` (including a token issued earlier in the same second), and one set of tool credentials as stored in the database, returned by the admin API, and sent in the real request; plus the other fixes and the six steps for upgrading from 4.0.0. The navigation bar, the hero release pill, and the version timeline all point to 5.0.0.
- The README gains a "What's new in 5.0.0" section.

### Changed

- Visual refresh of the website: the hero gains a slowly drifting brand-blue glow and, on desktop, a screenshot that tilts slightly with the pointer; the navigation bar shows scroll progress; cards in the features, defenses, and release sections get a border glow that follows the pointer. All motion respects `prefers-reduced-motion`, and browsers without scroll-driven animations show the static page. The dark palette in `site/styles.css` is now defined once as `--night-*` and shared by the dark theme and the release panel, which is dark in both themes.
- A password change also signs out the current session; the frontend clears the sign-in state and returns to the login page.
- The `iat` of access and refresh tokens is now a fractional number with microseconds (RFC 7519 NumericDate allows fractions); clients that decode tokens themselves should not assume it is an integer.
- Custom API tools that declare no parameters no longer accept any; the `POST /api/api-tools/parse-spec` response no longer includes `raw_spec`.
- Tool and MCP credentials in admin API responses are shown as `••••••••`; ordinary headers such as `Accept` and `Content-Type` and settings such as `key_name` and `username` are shown as before. After changing `TOOL_SECRETS_KEY`, stored credentials must be entered again.
- Intrusion detection now only raises alerts; `RateLimitMiddleware` no longer has a blocking branch that returns `403`.
- stdio MCP subprocesses no longer run in the backend's working directory, so relative paths must become absolute; HTTP MCP follows only same-origin redirects.
- To add or upgrade a frontend package, temporarily set `frozenLockfile` to `false` in `frontend/bunfig.toml`, update with `bun add`/`bun remove`, set it back to `true`, and commit `package.json` and `bun.lock` together.
- `backend/.env.example` adds the required settings above and its `DATABASE_URL` example uses `askmiao_app`; `frontend/.env.example` notes that `VITE_API_BASE` is written into the CSP `connect-src`.

### Removed

- `GET /api/external-tags` and the WebSocket `/api/chat/ws/{user_id}`.
- The intrusion detection IP blocklist, which was never populated.
- The unused `app/core/secret_manager.py`, which silently fell back to a random key when its key was missing, and the unused `reject_unsafe_request`, which did not pin the connection IP.
- Backend packages no code used: FlagEmbedding, waitress, docxtpl, XlsxWriter, langchain, and langchain-community.
- python-jose (replaced by PyJWT), and ecdsa, rsa, pyasn1, and six, which only it used.

### Fixed

- Installing from `requirements.txt` paired an old datasets release pulled in by FlagEmbedding with a new pyarrow, so sentence-transformers failed to import; pydantic-settings, PyYAML, and lxml, previously installed only as transitive dependencies, are now direct dependencies.
- `cache = "~/.bun/install/cache"` in `bunfig.toml` did not expand `~` and created a cache directory literally named `~` under `frontend/`, whose third-party tests vitest then picked up.
- The website's web_fetch inspector now matches URL provenance on the full normalized URL, as `research_session.py` does; it used to match a decoded substring, which counted fragments of a URL as having appeared.
- The website no longer mentions the removed `JWT_SECRET_KEY` (quick start, required settings, and the subprocess environment table) and explains RSA keys, `POSTGRES_PASSWORD`, and the local-only dev server instead; the security notes now cover IP pinning and tokens resolved to database accounts.

---

## [4.0.0] - 2026-09-27

This release addresses the 52 leads from a security audit: tokens are mapped to the database account on every request, tool calls with side effects need the user's approval, outbound connections are pinned to the SSRF-validated IP, and request bodies, attachments, tool results, concurrent streams, and other resources are capped.

> [!WARNING]
> **This release needs manual steps**; go through the [upgrade guide](docs/upgrading-legacy_en.md#upgrading-from-300-to-400) before upgrading:
>
> - `JWT_SECRET_KEY` and `JWT_ALGORITHM` are gone; the RSA keys in `backend/keys/` are required in every environment, and the backend refuses to start if they cannot be loaded or generated.
> - `backend/docker-compose.yml` requires `POSTGRES_PASSWORD` and binds `127.0.0.1:7690` only; the password of an existing data volume must be changed separately.
> - The Vite dev and preview servers listen on `localhost` only; LAN devices need a production build behind a real web server.
> - `/api/chat` message responses no longer include the raw `context_used` (always `null`); `GET /api/chat/tools` requires sign-in; `model_name` must be in the available model list.
> - Custom API tools and MCP servers gain `requires_approval` (added and backfilled at startup), so calls to existing MCP servers' tools now ask the user for approval first.

### Security

#### Authentication

- **HS256 fallback removed**: development setups no longer sign tokens with the shared secret from `.env` when the RSA keys cannot load; the keys must be usable in every environment, or the backend refuses to start (CWE-1188).
- **Tokens bound to the database account**: every request loads the account by `sub`; it must exist and be active, `is_admin` and the role come from the database rather than the token, and tokens issued before the account was created (a deleted account's id reused) are rejected, so deactivation, deletion, and demotion apply immediately (CWE-613, CWE-285). New SQLite databases create `users` and `documents` with `AUTOINCREMENT`, so ids are never reused.
- **Single-use refresh tokens**: the old token is revoked as soon as a new pair is issued (CWE-294).
- Passwords are capped at 256 characters and login identifiers at 254; Argon2 hashing and verification run in worker threads, at most 4 at once; the revocation list holds at most 100,000 entries (CWE-400).

#### Deployment

- **No built-in PostgreSQL password**: `POSTGRES_PASSWORD` is required, and the port binds `127.0.0.1:7690` only (CWE-798, CWE-1327).
- **Client-supplied `X-Forwarded-For` is not trusted**: `python main.py` turns uvicorn's `proxy_headers` off by default, so rate limiting and the block list use the direct peer; only reverse proxies named in the new `FORWARDED_ALLOW_IPS` setting are trusted (CWE-348).
- **Vite dev server for this machine only**: the dev and preview servers listen on `localhost` only, and `/__open-in-editor` answers loopback clients only (CWE-1327); both send `X-Frame-Options: DENY` and `Content-Security-Policy: frame-ancestors 'none'; img-src 'self' data: blob:`, and `index.html` adds an anti-framing style guard (CWE-1021).

#### Tools and outbound requests

- **Approval before calls**: custom API and MCP tools with side effects run only after the asking user approves in the chat; see Added below (CWE-862).
- **SSRF validation pins the connection IP**: custom API tools, the MCP HTTP transport, and `safe_fetch_text` pin every hop to the approved IP after validation, so DNS rebinding cannot change the target between validation and connection; DNS lookups run in a dedicated 4-thread pool with a 5-second timeout (CWE-918, CWE-367).
- **Custom API tools**: path parameters are percent-encoded and the host after substitution must match the configured one; cross-origin redirects drop the admin-configured headers and auth header; credential values in results and URLs are masked as `[已遮蔽]`; response bodies are capped at 1 MiB (CWE-918, CWE-522, CWE-200, CWE-400).
- **SSRF rejections return only an error code**: custom API tools, `web_fetch`, and `POST /api/api-tools/parse-spec` no longer return reasons that may contain intranet IPs; MCP HTTP errors no longer include the peer's response body, and one response is capped at 4 MiB (CWE-209, CWE-400).
- **Stricter `web_fetch` URL provenance**: only URLs that appeared as a whole URL count, both sides are normalized by httpx and compared exactly, and the matched URL is what gets fetched (CWE-918).
- **MCP presets**: `mcp_fetch`, which bypassed `web_fetch`'s outbound protections, is removed; `mcp_filesystem` is rooted at the dedicated `backend/mcp_filesystem_sandbox` (instead of `./data`, which holds pickled index metadata) and pins `@modelcontextprotocol/server-filesystem@2026.8.31` (CWE-918, CWE-552, CWE-829).
- **MCP subprocesses**: each runs in its own process group, closing it terminates the whole tree, and at most 4 run at once (CWE-404, CWE-400).
- **Chat attachments accept base64 `data:` URLs only**, so remote URLs are no longer handed to model providers to fetch (CWE-918); Markdown images in answers become links that open only when clicked instead of loading from external hosts automatically (CWE-201).
- The `httpx` and `httpcore` loggers are pinned to `WARNING`, so full URLs with query-string keys are no longer logged (CWE-532).

#### Resource limits

- New `RequestBodyLimitMiddleware`: request bodies are capped at 1 MiB, raised for chat sends and document uploads only with a valid access token; larger bodies get `413` (CWE-770).
- Chat messages are capped at 20,000 characters and 5 attachments (15 MiB each, 20 MiB in total), and attachment text and tool results are truncated before reaching the model; each user may store 200 MiB of attachments (`413`) and run 2 answer streams at once (`429`); PDF chat attachments are OCR'd for at most 20 pages at no more than 25 MP per page; waiting for the LLM connection pool is capped at 15 seconds (CWE-400, CWE-770).
- OOXML files have their uncompressed size and compression ratio checked before parsing (CWE-409); HTML extraction, SVG stripping, JSON declaration extraction, Q&A splitting, and table-of-contents cleanup run in linear time, and `filter_and_count_records` limits its date range and result count (CWE-1333).
- The conversation list returns at most 200 conversations with 5 preview messages each and no attachment bodies; one conversation returns at most its latest 500 messages; the remote model list is cached for 30 seconds and queried in a worker thread (CWE-400).
- Security log fields are capped at 200 characters, `app.log` and `security.log` rotate at 10 MiB × 5 files, and security events are no longer duplicated into `app.log`; the intrusion detector bounds its events and tracked addresses (CWE-779, CWE-400).

#### Other

- **`send` only accepts listed models**, so nobody can call an unlisted model with the operator's keys (CWE-770); `GET /api/chat/tools` now requires sign-in (CWE-200).
- The jieba dictionary cache moved to `DATA_DIR/jieba_cache` (mode `0700`) instead of a predictable file name in the system temp directory (CWE-377).
- **MCP SSRF rejections no longer echo resolution results**: when the SSRF guard rejects the URL while creating or discovering an MCP server, `last_error` and the 400 response now say it was rejected and carry an error code; the full reason, which can include private IPs from server-side DNS resolution or redirect targets, goes only to the server log (CWE-209).
- **Intro page RRF demo escapes chunk IDs**: `site/main.js` now passes chunk IDs and reranker probabilities from the embedded JSON through `escapeHtml` before inserting them into HTML, so quotes or angle brackets in the data are no longer parsed as markup (CWE-79).

### Added

- **Tool call approval**: custom API tools and MCP servers gain `requires_approval` (API tools default by HTTP method, `true` for anything other than `GET`, `HEAD`, and `OPTIONS`; MCP servers default to `true`). When the agent calls such a tool it sends the SSE event `approval_required` and pauses; once the user answers through `POST /api/chat/approvals/{approval_id}`, it sends `approval_resolved`. Only the asking user can answer, and nothing runs after a 300-second timeout or without an approver. The frontend shows a confirmation card in the answer, and the AI tools page forms gain a matching checkbox. See [ADR-0006](docs/adr/0006-tool-call-approval_en.md).
- `FORWARDED_ALLOW_IPS` setting: names reverse proxies that overwrite `X-Forwarded-For`, so rate limiting counts real client IPs.
- `backend/app/core/limits.py` defines the resource limits in one place, documented in a new "Resource limits" section of the [configuration reference](docs/configuration_en.md#resource-limits).
- `upgrade_schema()`: adds new columns to existing tables and backfills them at startup (and in `init_db.py`).
- When sending a message fails with a `422` validation error, the frontend shows each reason (for example an oversized attachment).
- New [ADR-0006](docs/adr/0006-tool-call-approval_en.md) and follow-up amendments to ADR-0004; the [upgrade guide](docs/upgrading-legacy_en.md#upgrading-from-300-to-400) covers this release.
- New backend tests `test_auth_token_binding.py`, `test_outbound_tool_security.py`, `test_process_hardening.py`, `test_resource_limits.py`, and `test_tool_approval.py`.

### Changed

- `/api/chat` message responses no longer include the raw `context_used` (always `null`); the parsed `sources`, `sources_detail`, `research_trace`, and `attachments` carry the data, and attachments in the conversation list have no `data_url`.
- During a chat stream the database connection goes back to the pool, and database access plus attachment decoding and parsing run in worker threads; conversation read routes are now sync functions run in the thread pool.
- Custom API tools, the MCP HTTP transport, and `web_fetch`'s direct fetches no longer use the `HTTP_PROXY` and `HTTPS_PROXY` environment variables.
- PDF OCR rasterizes pages one at a time on the document's thread, with only the vision calls in parallel; XLSX files are opened read-only.
- Deleting a document removes its database record before its index chunks, and index writes skip chunks whose document was deleted after taking the lock.
- `backend/.env.example`: `JWT_SECRET_KEY` and `JWT_ALGORITHM` removed; `POSTGRES_PASSWORD` and `FORWARDED_ALLOW_IPS` examples added.

### Removed

- The `JWT_SECRET_KEY` and `JWT_ALGORITHM` settings and the HS256 signing path (ignored if left in `.env`).
- The `mcp_fetch` MCP preset (`uvx mcp-server-fetch`).

### Fixed

- `POST /api/auth/refresh` read a `user_id` claim that does not exist, so every exchange failed; it now maps the account by `sub`.
- A document deletion racing an index write could write the deleted document's chunks back into the knowledge base (CWE-362).
- SQLite reused the ids of deleted users and documents, so old tokens or chunks could map to new rows.

---

## [3.0.0] - 2026-09-25

This release turns "where did this answer come from" into a verifiable chain: chunks are keyed by a database chunk_id, retrieval fuses tracks with RRF and judges relevance by the reranker probability, and answers cite the sources they actually used as `[n]`. It also adds a trust boundary for tool output, restricts tool management to admins, and overhauls the frontend experience.

> [!WARNING]
> **This release contains breaking changes.** Follow the [upgrade guide](docs/upgrading_en.md) before upgrading:
>
> - `.env` gains 8 required settings: `ENABLE_WEB_SEARCH`, `AGENT_MAX_TURNS`, `CONVERSATION_HISTORY_MESSAGES`, `RRF_K`, `RERANK_RELEVANCE_THRESHOLD`, `WEB_FETCH_ALLOWED_DOMAINS`, `BLOCK_WEB_TOOLS_AFTER_KB`, and `DOMAIN_PROFILE_PATH`. The backend refuses to start if any is missing; Claude models also need `ANTHROPIC_MAX_TOKENS`.
> - Indexes are keyed by chunk_id: the old FAISS index is renamed to `faiss_index.bin.legacy.bak` on first startup, and the index must be rebuilt once before existing documents are searchable again.
> - The reranker is a required component; the backend refuses to start if the model cannot load.
> - The AI tools page and every endpoint under `/api/api-tools` and `/api/mcp` are admin-only; MCP `stdio` subprocesses no longer inherit the backend environment; MCP HTTP servers on loopback or private addresses are rejected.
> - Several settings were removed, `HF_HOME` no longer has a default, the default models changed, and the `/api/admin/rag-config` response fields changed (see the sections below).

### Added

#### Retrieval and indexing

- **Database-backed chunk index**: a new `rag_chunks` table is the single source of truth for chunks; FAISS now uses `IndexIDMap2(IndexFlatIP)`, and both FAISS and BM25 are keyed by chunk_id. At startup the backend reconciles the indexes against the database: it deletes orphaned chunks, removes stale vectors, embeds missing ones, and rebuilds BM25 when it disagrees with the database. See [ADR-0005](docs/adr/0005-chunk-id-index-and-database-source-of-truth_en.md).
- **RRF fusion and relevance threshold**: vector search and BM25 always both run and are merged by rank with standard RRF (`RRF_K`); `RERANK_RELEVANCE_THRESHOLD` applies directly to the reranker probability, exact URL, post ID, and date matches are exempt, and when nothing passes the tool reports that the knowledge base has nothing relevant. See [ADR-0003](docs/adr/0003-rrf-relevance-citations-and-tool-trust_en.md).
- **Domain profile**: new `backend/config/domain_profile.json` and `DOMAIN_PROFILE_PATH` hold domain words, record date fields, and summary fallback rules, validated at startup; the optional `JIEBA_DICTIONARY` replaces the jieba main dictionary.
- **Retrieval evaluation CLI**: `scripts/evaluate_retrieval.py` computes hit@k, recall@k, and MRR read-only on a copy of the index, and `--min-mrr` works as a CI gate; golden sets accept negatives with `"relevant_sources": []`, and `--relevance-thresholds` compares several thresholds over one rerank pass (positive hit rate and negative rejection rate).

#### Agent and models

- **Citations mapped to sources**: each question builds a citation table (`app/rag/research_session.py`), answers cite evidence as `[n]`, and `sources_detail` lists only the cited entries with a `citation` number; frontend badges now read like "[2] 員工手冊.pdf（段落 3）".
- **Tool calling on all five providers**: `llm_client.py` unifies OpenAI, Azure OpenAI, Anthropic Claude (official `anthropic` SDK), Google Gemini (OpenAI-compatible endpoint), and Ollama, with consistent tool calling and streaming behavior.
- Ollama generation options `OLLAMA_TEMPERATURE` and `OLLAMA_NUM_PREDICT` (optional; model defaults apply when unset).

#### Frontend

- **Stop and retry**: answers can be stopped while streaming (a stopped answer is not saved) and the input stays usable during streaming; failed answers show the reason and a retry button, and a message that fails before streaming starts puts its text and attachments back into the input.
- **Appearance switch**: the account menu offers light, dark, and follow-system themes, defaulting to the system setting and applied before first paint, so dark mode no longer flashes white.
- **Confirm before deleting**: deleting conversations, users, documents, custom API tools, and MCP servers, clearing the upload list, and overwriting an edited summary now ask for confirmation (`ConfirmDialog`).
- The chat page adds a jump-to-latest button and announces completed, failed, or stopped answers to screen readers; new offline and back-online notices, a skip link, and a "no permission" page for non-admins on admin pages instead of a native `alert()`.
- `frontend/src/services/sse.ts`: a spec-compliant SSE parser with 8 Vitest tests (events split across reads, CRLF, multi-line data, and more).

#### Documentation and tests

- New [configuration reference](docs/configuration_en.md) (every environment variable explained) and [upgrade guide](docs/upgrading_en.md); new [ADR-0003](docs/adr/0003-rrf-relevance-citations-and-tool-trust_en.md), [ADR-0004](docs/adr/0004-tool-admin-permissions-and-subprocess-isolation_en.md), and [ADR-0005](docs/adr/0005-chunk-id-index-and-database-source-of-truth_en.md).
- 13 new backend test files covering index consistency, RRF and the relevance threshold, citation numbering, agent guardrails, tool calling per provider, conversation history, settings validation, the uploads watcher, and tool management permissions.

### Changed

#### Retrieval and indexing

- Deleting a document removes only that document's chunks and vectors instead of re-embedding everything.
- Retrieval and index writes run in worker threads and no longer block the event loop; reads and writes of chunks, FAISS, and BM25 share one lock.
- The reranker is a required component: the backend refuses to start if it cannot load, and a reranking failure at query time returns an error code instead of unfiltered chunks.
- `search_knowledge_base` with `target_document` restricts candidates before reranking and no longer falls back to the whole library.
- BM25 queries are built from analyzer tokens combined with OR; tokens are always lowercased; the index directory records a tokenizer signature, BM25 is rebuilt automatically on a mismatch (vectors are not recomputed), and read-only evaluation refuses to run.
- Relative path settings (`DATA_DIR`, `UPLOAD_DIR`, index paths, `HF_*`, `DOMAIN_PROFILE_PATH`, `JIEBA_DICTIONARY`) are always resolved against `backend/`.
- Hugging Face settings (`HF_HOME`, `HF_HUB_CACHE`, `SENTENCE_TRANSFORMERS_HOME`, `HF_HUB_OFFLINE`, `HF_HUB_DISABLE_SYMLINKS_WARNING`) are exported to the environment before any model loads; `HF_HOME` no longer defaults to `./data/hf_home` and falls back to the library default `~/.cache/huggingface`.
- The `RERANK_TOP_K` example value in `.env.example` changed from 50 to 20.
- `/api/admin/rag-config` now returns `rrf_k` and `rerank_relevance_threshold` and drops `hybrid_alpha`, `final_threshold`, and `normalization`.

#### Agent and models

- When the model stops calling tools, its answer is used as is instead of being regenerated, and fake streaming is removed; the answer is streamed from a fresh call only when the turn limit is reached or the model returns empty content.
- Conversation history is loaded from the database (the latest `CONVERSATION_HISTORY_MESSAGES` messages), so restarts no longer lose context; `[n]` markers from earlier answers are stripped first so old numbers are not reused.
- `ENABLE_WEB_SEARCH` and `AGENT_MAX_TURNS` are required; with `ENABLE_WEB_SEARCH=false`, `web_search` and `web_fetch` are left out of the tool list.
- Default models updated: `OPENAI_VISION_MODEL` changes from `gpt-4o` to `gpt-6-sol` and `GEMINI_VISION_MODEL` from `gemini-2.5-flash` to `gemini-3.5-flash`; Azure without `AZURE_OPENAI_DEPLOYMENT` now lists `gpt-6-sol`; the built-in model lists now cover GPT-6 / GPT-5.6, Claude Opus 5.5 / Fable 5.1 / Sonnet 5, and Gemini 3.x.

#### Frontend and interface

- Dialogs, the mobile conversation list, and the image viewer use the native `<dialog>`: Esc closes them, the background is inert, and focus returns to the button that opened them; the account menu supports arrow keys.
- The mobile top bar is a single 64px row and the chat page fits one viewport height; buttons and inputs are larger on touch devices, and inputs use 16px text so iPhones no longer zoom in on focus.
- Secondary text, status colors, and dark-mode primary buttons were recolored to meet WCAG AA contrast.
- The brand reads AskMiao everywhere, each page has its own title, and the navigation uses links that mark the current page.
- Message times include the date when not sent today; source relevance is shown as a percentage.
- Frontend text and backend messages use Taiwan Mandarin terms (for example 使用者名稱, 電子郵件, 字元, 權杖), and accessibility labels no longer mix in English.
- The favicon now uses 32px and 64px versions, so visitors no longer download the 4.5 MB 2048px original (which stays as the source of the `site/assets` icons).

#### Versioning and documentation

- The version is 3.0.0 everywhere: the backend reads it from `__version__` in `backend/app/__init__.py`, which both the OpenAPI document and the MCP handshake `clientInfo` use; the frontend `package.json` matches; the OpenAPI title is now "AskMiao API".
- The README, API reference, architecture document, and `llms.txt` were rewritten for 3.0.0 in both languages, fixing statements that did not match the code, such as `init_db.py` creating an admin account (it does not), the list of supported knowledge-base file extensions, and the environment variables the frontend actually reads.
- `frontend/.env.example` keeps only the variables the frontend reads, dropping the removed workflow WebSocket URL and backend-only settings.
- The intro site (`site/`) was redesigned around the current implementation: its interactive demos reproduce citation numbering, RRF with the relevance threshold, URL provenance, the SSRF check order, and MCP environment inheritance in the browser, and the screenshots show the new brand.

### Removed

- The `HYBRID_ALPHA`, `NORMALIZATION`, and `FINAL_THRESHOLD` settings and `auto_tune_alpha` (ignored if left in `.env`); query-type routing and the hard-coded FAQ keyword check.
- The daily automatic reindex task (`tasks/index_rebuilder.py`) and the `ENABLE_AUTO_REINDEX`, `ENABLE_AUTO_REINDEX_TASK`, and `REINDEX_HOURS` settings.
- The `DOCUMENTS_PATH` (`documents.pkl`), `TRANSFORMERS_CACHE`, and `HUGGINGFACE_HUB_CACHE` settings; use `HF_HOME` or `HF_HUB_CACHE` for the Hugging Face cache.
- `gpt-5.5`, `gpt-5.2`, `gpt-4o`, `gpt-4o-mini`, `o1`, `o3`, `o3-mini`, and `gemini-2.5-flash` from the built-in model lists; list them in `AVAILABLE_MODELS` to keep using them.
- The hidden auto-loading of `data/jieba_dict.txt`; custom words now always live in the domain profile.
- The `documents_update` WebSocket notification sent by the uploads watcher, which the frontend never received.
- The frontend `dompurify` dependency: react-markdown already refuses to render raw HTML, and the extra pass rewrote answer content.

### Fixed

#### Retrieval and agent

- FAISS, `documents.pkl`, and BM25 were aligned by list position, so deleting documents, rebuilding, load failures, and concurrent writes shifted chunks out of alignment.
- The `AGENT_MAX_TURNS` and `ENABLE_WEB_SEARCH` settings had no effect.
- Reranker scores went through sigmoid twice, squeezing probabilities into the 0.5 to 0.73 range where they could not judge relevance.
- BM25 parsed the whole question with the Whoosh query syntax (AND by default), so multi-word queries often found nothing and punctuation was read as query syntax.
- The relevance threshold applied to the mixed score, so the top candidate always scored 0.15 and passed, and at least one irrelevant chunk always reached the model.
- Chunks found only by BM25 never reached the rerank candidates after weighted fusion.
- The uploads watcher deleted index and database records when an uploaded file went missing, and starting from another directory marked every document as missing; it now logs a single warning instead.
- Claude model IDs used the wrong format (2.2.1 listed them as `claude-4-8-opus`).
- The PostgreSQL init script `init.sql` was missing the `documents.description` column.

#### Frontend

- Pressing Enter to pick a character in Zhuyin, Cangjie, and other input methods sent the message.
- Answers were rewritten: blockquotes broke, `<Button>` in code became lowercase, `<script>` lines disappeared, and paragraphs containing `|` were turned into social post cards.
- SSE events split across network reads were lost, so new conversations did not appear in the sidebar and the next message started yet another conversation.
- A streaming error left the page stuck on "researching" with no message, and a failed conversation list load only showed "no conversations yet".
- Switching conversations mid-stream wrote the answer into the other conversation, and the title jumped back afterwards.
- A wrong password showed "未找到刷新令牌" (refresh token not found) on the login page: 401 responses from login, register, and token refresh no longer trigger a token refresh.
- Keyboard focus was invisible; field labels were not bound to inputs, so screen readers could not name them; suggested prompts, citations, and the upload drop zone were not keyboard-operable.
- On phones the conversation list button was covered by the top bar and answer bubbles were wider than the screen; the desktop chat page had an extra page scrollbar.
- Loading older messages jumped back to the bottom, and scrolling up while streaming was pulled back down.
- A failed knowledge-base delete still reported success and its error could not be dismissed; reloading replaced the page with a spinner; upload failure reasons were dropped; "cancel all uploads" kept uploading the remaining files.
- Errors in the change-password and admin edit-user dialogs appeared on the page behind the dialog.
- AI tools page notifications had no styles, search did not filter MCP servers, forms overflowed on phones, and the OpenAPI import prefilled an example spec.
- Button loading spinners did not spin; the knowledge-base "clear list" button used a nonexistent variant, and two icon names did not exist.
- Copying failed silently where the Clipboard API is unavailable (for example over http on a LAN).
- The admin tables pushed the actions column off screen at 1024px.
- `bun run lint` could not run: the missing `@eslint/js` and `globals` dev dependencies were added.

### Security

- Every tool result is wrapped in an `<untrusted_tool_result>` marker whose id changes per question, and the system prompt treats it as data only.
- `web_fetch` may only read URLs that appear verbatim in the user's message or in this question's built-in tool results (query arguments echoed by tools do not count); new `WEB_FETCH_ALLOWED_DOMAINS` domain allowlist and `BLOCK_WEB_TOOLS_AFTER_KB` (web tools disabled once knowledge-base content has been read).
- **Tool management is admin-only**: any registered user could create a `stdio` MCP server and run arbitrary commands on the host (RCE), and could read tool credentials configured by others. Every endpoint under `/api/api-tools` and `/api/mcp`, including reads, now requires an admin, and the frontend AI tools page is shown to admins only. See [ADR-0004](docs/adr/0004-tool-admin-permissions-and-subprocess-isolation_en.md).
- MCP `stdio` subprocesses inherit only essential system variables such as `PATH` and no longer receive the backend's JWT key, database URL, or model API keys.
- The MCP HTTP transport gains the SSRF validation it was missing, and custom API tools and the MCP HTTP transport validate every redirect again, so an external API can no longer redirect into the internal network or cloud metadata.

---

## [2.2.1] - 2026-09-19

### Fixed

- **Error responses now use error codes**:
  - Added `app/core/error_response.py`: unexpected exceptions and stack traces stay in server logs while clients receive only a random error code and `error_id` (CWE-209 / CWE-497).
  - Applied across `api_tools.py`, `mcp.py`, `chat.py`, and `openapi_parser.py`; input validation errors are marked with `SafeClientError` and returned verbatim so users keep an actionable message.
- **Removed exception text leaking through the RAG stream**: streaming output in `rag/agent.py`, `rag/pipeline.py`, and `rag/tools.py` no longer carries exception details.

---

## [2.2.0] - 2026-09-01

### Fixed

- **SSRF vulnerability in OpenAPI parsing and outbound requests (#25)**:
  - Added `app/core/ssrf_protection.py`, validating user-supplied URLs by scheme, port, hostname, and post-DNS IP ranges, blocking private ranges, loopback and link-local addresses, cloud metadata endpoints, and dangerous ports.
  - `openapi_parser.py`, `rag/tools.py` (`web_fetch`), and `api_tools.py` now route through the SSRF guard.
  - Added `backend/tests/test_ssrf_protection.py` covering both blocked and allowed cases.

---

## [2.1.0] - 2026-08-27

### Added

- **Custom API tools**:
  - New `custom_api_tools` table and `/api/api-tools` endpoints for tool CRUD, enable/disable toggling, and live connectivity tests.
  - A generic HTTP executor handling path variable substitution, query assembly, header and auth injection (Bearer / API Key / Basic), JSON and form body serialization, and timeout isolation.
- **OpenAPI / Swagger import**:
  - New `services/openapi_parser.py` parsing OAS 2.0, 3.0, and 3.1 specs from raw content or a URL, with bulk import of selected endpoints as AI tools (existing names are updated in place).
- **MCP server integration**:
  - New `mcp_servers` table and `/api/mcp` endpoints for server CRUD, preset catalog, tool discovery (`initialize` + `tools/list`), and single-tool invocation tests.
  - New `services/mcp_service.py` providing JSON-RPC clients over `stdio` subprocesses and HTTP.
- **Dynamic tool registration**: `ResearchToolRegistry` loads enabled custom API tools and MCP tools (named `mcp_<server>_<tool>`) whenever tool definitions are assembled — no backend restart required.
- **Frontend AI tools page**: new `/tools` route and `AiTools` page with a tool overview, OpenAPI import wizard, and MCP server management.

### Changed

- Simplified `.gitignore` rules and removed local database files from version control.

---

## [2.0.1] - 2026-08-26

### Added

- **Multimodal chat pipeline**: image and file attachments in chat; images are sent to vision models as `image_url` content parts while text attachments are extracted into the prompt context.
- **Dynamic knowledge base descriptions**: uploads receive an AI-generated outline and summary, with endpoints to regenerate or edit it manually.

### Changed

- Modernized the frontend interface and component library.

---

## [2.0.0] - 2026-08-24

### Added

- **Agentic RAG Autonomous Research Pipeline**:
  - Implemented ReAct research agent (`ResearchAgent`) supporting multi-turn reasoning and Native Tool Calling.
  - Provided native toolset in `ResearchToolRegistry`: internal knowledge base search (`search_knowledge_base`), live web search (`web_search` with Ollama & DuckDuckGo dual fallback), and deep web fetch (`web_fetch`).
- **Reasoning Effort Multi-Tier Selection**:
  - Added 5 reasoning depth levels in the top navigation: `None`, `Low`, `Medium`, `High`, and `X-High`.
  - Fully compatible with Azure OpenAI v1 and OpenAI reasoning models, with tool-call compatibility handled automatically according to the Microsoft Foundry specification.
- **Frontend Research Visualization**:
  - Added `ResearchTraceBlock`: Collapsible step-by-step research trace timeline with tool execution logs.
  - Added `SourceBadges`: Clickable external source reference badges that open in new tabs.
- **Modular RAG Engine Architecture**:
  - Refactored RAG subsystem into decoupled modules: index managers (`indices/`), hybrid retrievers (`retrievers/`), pipeline orchestrator (`pipeline.py`), evaluator (`evaluator.py`), and unified facade (`contextual_rag.py`).

### Changed

- **Zero-Dependency Lightweight Core**:
  - Defaulted to the built-in SQLite database and in-memory caching, eliminating mandatory Docker/PostgreSQL/Redis setups for local development.
  - Retired the legacy discussion board and custom agent modules to focus on knowledge-base Q&A and deep research.
  - Removed cache hits to ensure all queries reflect grounded knowledge and live web data.
- **Frontend Experience & Layout**:
  - Unified sidebar into a single adaptive instance (docked on desktop, drawer on mobile).
  - Adopted Bun as the preferred toolchain for package management and building.

### Fixed

- **Azure OpenAI v1 API Compatibility**:
  - Removed legacy `AZURE_OPENAI_API_VERSION` dependency in favor of standard v1 endpoints.
  - Removed unsupported `max_tokens` and `temperature` parameters for reasoning models in favor of a compatible payload structure.
- **Stability & Bug Fixes**:
  - Fixed `NameError` caused by missing `Dict, Any` imports in `MessageResponse`.
  - Fixed `TypeError` in `HybridContextualRAG.generate_response()` missing `reasoning_effort` argument.
  - Fixed 500 error in `/api/chat/models` caused by missing `settings` import and added comma-separated deployment name normalization.
  - Fixed duplicate sidebar rendering on desktop viewports.

---

## [1.0.0] - 2026-08-01

### Added

- Contextual Hybrid RAG retrieval pipeline (FAISS + Whoosh BM25 + Cross-Encoder Reranker).
- RSA-2048 JWT authentication with token revocation blacklist.
- Sensitive data two-layer redaction (`security_logging.py`).
- Document upload, chunking, embedding, and background reindexing tasks.