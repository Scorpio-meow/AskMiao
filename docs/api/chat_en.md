# Chat and research `/api/chat`

[繁體中文](chat.md) | [English](chat_en.md)

> Conventions, permission levels and the error format are in the [API reference](../api_en.md).

## Contents

- [POST /api/chat/send](#post-apichatsend)
- [GET /api/chat/generations](#get-apichatgenerations)
- [GET /api/chat/conversations/{conversation_id}/generation](#get-apichatconversationsconversation_idgeneration)
- [POST /api/chat/conversations/{conversation_id}/generation/stop](#post-apichatconversationsconversation_idgenerationstop)
- [GET /api/chat/models](#get-apichatmodels)
- [GET /api/chat/tools](#get-apichattools)
- [GET /api/chat/conversations](#get-apichatconversations)
- [POST /api/chat/conversations](#post-apichatconversations)
- [GET /api/chat/conversations/{conversation_id}](#get-apichatconversationsconversation_id)
- [GET /api/chat/conversations/{conversation_id}/messages](#get-apichatconversationsconversation_idmessages)
- [DELETE /api/chat/conversations/{conversation_id}](#delete-apichatconversationsconversation_id)
- [POST /api/chat/approvals/{approval_id}](#post-apichatapprovalsapproval_id)
- [GET /api/chat/conversations/{conversation_id}/files](#get-apichatconversationsconversation_idfiles)
- [GET /api/chat/files/{file_id}](#get-apichatfilesfile_id)
- [DELETE /api/chat/files/{file_id}](#delete-apichatfilesfile_id)
- [GET /api/chat/files/{file_id}/preview](#get-apichatfilesfile_idpreview)
- [GET /api/chat/files/{file_id}/pages/{page}](#get-apichatfilesfile_idpagespage)
- [POST /api/chat/files/{file_id}/view-token](#post-apichatfilesfile_idview-token)
- [GET /api/chat/files/{file_id}/view](#get-apichatfilesfile_idview)
- [POST /api/chat/questions/{question_id}](#post-apichatquestionsquestion_id)
- [GET, PUT /api/chat/instructions](#get-put-apichatinstructions)

## POST /api/chat/send

Send a message and start the `ResearchAgent`. The response is a **Server-Sent Events** stream (`Content-Type: text/event-stream`, with `Cache-Control: no-store` and `X-Accel-Buffering: no`).

A background task in the backend generates the answer, and this response subscribes to it from the first event. A client that disconnects (closing or reloading the page, a network drop) only ends this streaming response; the answer keeps being generated and is saved as usual once complete:

- **Attach again**: [`GET /api/chat/conversations/{conversation_id}/generation`](#get-apichatconversationsconversation_idgeneration)
- **Stop**: [`POST /api/chat/conversations/{conversation_id}/generation/stop`](#post-apichatconversationsconversation_idgenerationstop)

**Request body**

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| `content` | string | Yes | — | The user's question, at most 20,000 characters; when it starts with `/skill-name` for an enabled skill, that skill is loaded first, the prefix is removed, and an `activate_skill` step is recorded in the research trace |
| `conversation_id` | integer | No | `null` | Conversation ID; a new conversation is created when it is empty, unknown, or not yours |
| `connection_id` | integer | Yes | — | API connection to use; it must be the caller's personal connection or a shared connection granted to them (see [`GET /api/chat/models`](#get-apichatmodels)), otherwise `400` `找不到這個 API 連線，或你沒有使用權限` ("connection not found or not allowed") |
| `model_name` | string | Yes | — | Model to use; it must be in that connection's model list, otherwise `400` `這個 API 連線沒有提供此模型` ("model not offered by this connection"); never falls back to another connection or a system model |
| `reasoning_effort` | string | No | `medium` | Reasoning level, at most 20 characters, mapped per provider before it is sent; see the mapping table below. Not sent when the connection's `omit_reasoning_effort` is `true` |
| `mode` | string | No | `research` | `research` is research mode; `agent` is agent mode, which uses the agent system prompt and adds three tools, `update_plan`, `ask_user`, and `delegate_research`; see [Research Agent & Tools: agent mode](../agent_en.md#agent-mode). Other values return `422` |
| `allow_web` | boolean | No | `true` | Whether this question may go online; see below |
| `attachments` | array | No | `[]` | Attachments, at most 5; see below |
| `retry_message_id` | integer | No | `null` | ID of the user message to regenerate an answer for; see below |

**`allow_web`** (the 「上網」 switch beside the chat input box)

- `true`: `web_search` and `web_fetch` are offered; the system prompt asks the model to search the web when the knowledge base has nothing and the question may be about public information.
- `false`: the two tools are not offered and calls to them are refused; the system prompt tells the model the user turned the web off.
- With `ENABLE_WEB_SEARCH=false` on the server, neither is offered and no web rule is added.

**`retry_message_id`**: regenerate the answer to a question that has no complete answer yet, for example after the answer was stopped, the model connection failed, or it dropped partway through the answer.

- It must be a user message in one of your conversations, followed by no messages or only by assistant messages flagged `incomplete`. Those unfinished answers are deleted when the request is accepted, before the new answer is generated.
- `conversation_id`, when given, must be the conversation of that message.
- No new user message is saved. The stored content and attachments of that message are used: images' `data_url`, documents' `file_id` and extracted text; a document without stored text is read again from the conversation file. The request's `content` and `attachments` are ignored.
- The history is everything before that message.

**`attachments[]`**

| Field | Type | Description |
|---|---|---|
| `filename` | string | File name, at most 255 characters |
| `file_type` | string | MIME type, at most 255 characters; decides how the attachment is read, see below |
| `file_size` | integer | Optional file size |
| `data_url` | string | Optional, required for images; a base64 `data:` URL, see below for the format and limits |
| `content` | string | Optional pre-extracted plain text, at most 50,000 characters; when absent, text is extracted from the decoded `data_url` (at most 20 PDF pages are OCR'd) |
| `file_id` | integer | Responses only: the id of the conversation file the attachment was saved as; any value sent in a request is ignored |

How each `file_type` is read:

- `image/png`, `image/jpeg`, `image/gif`, `image/webp`: sent to the vision model.
- `image/svg+xml` and non-image types: extracted as text.
- Other image types (for example BMP or TIFF): not read; the model is told to ask the user for PNG, JPEG, GIF, or WebP instead.

`data_url` format and limits:

- The form is `data:<type>/<subtype>;base64,<content>`, with optional `;<name>=<value>` parameters before `;base64`. The type, names, and values may use only letters, digits, `_`, `.`, `+`, and `-`.
- Remote URLs such as `http(s)://` are rejected.
- At most 15 MiB decoded per attachment and 20 MiB in total per message.

How attachments are stored:

- **Non-image attachments**: those with a `data_url` are decoded and saved as a file of this conversation (`origin` is `user`; see [`GET /api/chat/conversations/{conversation_id}/files`](#get-apichatconversationsconversation_idfiles)). The research assistant can read them and edit them into new versions, and the user can download them again. The user message records only the `file_id`, not the base64.
- **Image attachments**: stored in the message as a `data_url`.
- **File names** (image attachments too): stripped of any path, disallowed characters, and invisible characters. Files without an extension are saved too, but the research assistant can only read supported formats.

Extracting text from attachments (all limits are in [configuration reference: resource limits](../configuration_en.md#resource-limits)):

- **Length**: at most 50,000 characters of each attachment's text go into the model context; the rest is truncated.
- **Parsing budget**: stricter than for admin uploads when text comes from a `data_url`, for example at most 64 MiB uncompressed for a `.docx`, `.pptx`, or `.xlsx`, and at most 8 MiB in total of the XML that `.docx` and `.pptx` parsing builds into a DOM.
- **Parsing slots**: each backend process parses at most 2 files at a time, one per user, while the rest wait. A user can have at most 8 files being parsed or waiting, and once it is their turn a file waits at most another 120 seconds; beyond either limit the attachment is not read and the model is told why.
- **OCR slots**: OCR of scanned PDFs uses separate slots, 2 per backend process and 1 per user. Once the answer is stopped, the remaining pages are not recognized.
- **Failures**: the request does not fail; only the model is told. Over budget, it gets 附件超過解析上限，未讀取內容 ("the attachment exceeds the parsing limit; content not read"); for an unreadable file (for example an invalid Office file, or a PDF that is password-protected or has no extractable text), 附件未讀取內容 ("attachment content not read") with the reason.
- **Saved back**: the extracted text (at most 50,000 characters each) is saved to the `content` of that user message's attachment and returned by [`GET /api/chat/conversations/{conversation_id}/messages`](#get-apichatconversationsconversation_idmessages), unless that would exceed the 200 MiB storage limit.
- **Later questions**: later questions in the same conversation carry earlier attachments' text in the history, at most 50,000 characters in total, counted from the newest message back.

**Status codes**

| Status | When |
|---|---|
| `400` | `connection_id` or `model_name` cannot be used; the messages are in the field table above |
| `400` | An attachment's file name is empty once disallowed characters are removed (`檔名不可空白：…`, "the file name cannot be blank") or its extension is too long (`檔名的副檔名太長：…`, "the file extension is too long") |
| `400` | This conversation would exceed 100 files |
| `400` | The client disconnected before the message was fully sent (`訊息沒有傳送完成，請重新送出`, "the message was not fully sent; send it again") |
| `401` | No valid sign-in (`需要有效的登入`, "a valid sign-in is required"; see [Large request bodies](../api_en.md#large-request-bodies)), or the account was just deactivated or deleted (`認證權杖無效：驗證失敗`, "invalid token") |
| `404` | `retry_message_id` does not exist or is not your message (`找不到這則訊息`, "message not found"); or the conversation was deleted while this request was being handled (`找不到該對話`, "conversation not found") |
| `408` | The body was not received in time; see [Large request bodies](../api_en.md#large-request-bodies) |
| `409` | This conversation is already generating an answer (`這個對話正在產生回答，請等它完成或先停止`, "this conversation is generating an answer; wait for it or stop it first"). The backend waits up to 2 seconds (`CONVERSATION_BUSY_GRACE_SECONDS`) for the previous answer to end before rejecting; a rejected request saves no user message |
| `409` | The message named by `retry_message_id` is followed by a user message or by an assistant message that is not flagged `incomplete`, is not a user message itself, or is not in the requested `conversation_id` (`這則訊息已經有後續內容，無法重新產生，請重新輸入問題`, "this message already has later content and cannot be regenerated; type the question again") |
| `413` | The request body exceeds its limit |
| `413` | This user's conversation content would exceed 200 MiB in total (`儲存空間已達上限，請刪除部分對話或對話檔案後再試`, "storage is full; delete some conversations or conversation files and try again"). Conversation content covers the messages, answers, research traces, attachments, and conversation files of all conversations; an answer that has already started is not subject to this limit and is always saved |
| `422` | Field validation failed: message too long, too many or too large attachments, a `data_url` that is not a base64 `data:` URL, and so on. The body is always read as JSON, whatever its `Content-Type`; invalid JSON also returns `422` |
| `429` | This user already has 2 answers being generated (`每位使用者最多同時進行 2 個對話回應，請等待目前的回應完成`, "each user can have at most 2 answers at a time; wait for the current ones to finish") |
| `429` | `同時傳送的大型內容過多，請稍後再試` ("too much large content is being sent at once; try again later"); see [Large request bodies](../api_en.md#large-request-bodies) |

**Answers generated at the same time**

- A conversation generates one answer at a time, and a user at most 2. Both slots are released only when the answer ends (`done`, `error`, or `stopped`); an answer the backend is still generating after its client disconnected counts too.
- The slots and the running answers live in the backend process's memory and are not shared across processes. A backend restart loses the answers being generated; the user message is already saved and can be regenerated with `retry_message_id`.
- A `conversation_id` that is not yours starts a new conversation; it never takes or waits for someone else's.

**How `reasoning_effort` is mapped**

The frontend offers `none`, `low`, `medium`, `high`, `xhigh`, and `max`; the backend also accepts `minimal` and drops any other value.

| Provider and model | What is sent |
|---|---|
| `gpt-6*` on OpenAI and GPT models on Microsoft Foundry (Responses API) | Only `luna` models accept `none`, the rest get `low`; `minimal` always becomes `low`; other values are sent as is |
| `gpt-5.x` on OpenAI (names containing `gpt-5.`, Chat Completions) | Always `none` when tools are attached, otherwise as is |
| `gpt-5`, `gpt-5-mini`, `gpt-5-nano` on OpenAI (Chat Completions) | `none` becomes `minimal`, `xhigh` and `max` become `high`; other values are sent as is |
| Other OpenAI models | As is |
| Claude (on Foundry too) | Sent as `output_config.effort`; `none` and `minimal` become `low`. Not sent to `claude-haiku-4-5`, which does not support it |
| Other models on Foundry (neither OpenAI nor Claude) | Nothing |
| Gemini | Mapped to `minimal` through `high`: `none` becomes `minimal`, `xhigh` and `max` become `high` |
| Ollama | Mapped to `think`: `none` is `false`, `xhigh` and `max` become `high` |
| vLLM | As is; vLLM applies it through the model's chat template (`none`, for example, turns Qwen3's thinking off) |
| Cloudflare Workers AI | Mapped per model; see [Connecting Cloudflare Workers AI](../configuration_en.md#connecting-cloudflare-workers-ai) |
| OpenRouter, Perplexity, Groq | As is; replaced and sent again when the model refuses it. See [Connecting OpenRouter, Perplexity, or Groq](../configuration_en.md#connecting-openrouter-perplexity-or-groq) |

### SSE events

Each event is formatted as `event: <name>\ndata: <JSON>\n\n`, in this order. Every stream ends with exactly one of `done`, `error`, or `stopped`:

| Event | When | `data` fields |
|---|---|---|
| `start` | The user message has been saved; with `retry_message_id`, the original message | `conversation_id`, `user_message_id`, `attachment_file_ids` (in the order of `attachments`: the file id for attachments saved as conversation files, otherwise `null`; when regenerating, from the attachments stored with the original message) |
| `step_start` | A tool call starts | `step` (from 1), `tool`, `arguments`; the first step of a turn also has `note` when the model wrote text alongside its tool calls, and subagent steps have `agent` (for example `子任務 1：國內出差`, "sub-task 1: domestic trips") |
| `approval_required` | The tool needs approval and the agent pauses (see [`POST /api/chat/approvals/{approval_id}`](#post-apichatapprovalsapproval_id)) | `approval_id`, `step`, `tool`, `kind`, `tool_display_name`, `target`, `arguments` |
| `approval_resolved` | The user answered or the wait timed out | `approval_id`, `approved` (`false` on timeout), `remember` |
| `question` | In agent mode, the model called `ask_user` with a valid question and the agent waits for the answer (see [`POST /api/chat/questions/{question_id}`](#post-apichatquestionsquestion_id)) | `question_id`, `step`, `question`, `options` (may be empty) |
| `question_resolved` | The user answered or the wait timed out | `question_id`, `answered` (`false` on timeout) |
| `plan` | In agent mode, the model called `update_plan` with a valid plan | `items`: the whole plan, each step `{step, status}` with `status` `pending`, `in_progress`, or `completed` |
| `step_end` | A tool call ends | `step`, `tool`, `arguments`, `output_preview` (first 300 characters of the result JSON), `duration_seconds`, `status` (`success` / `error`), and the `note` from `step_start` |
| `file` | A conversation file tool succeeded, right after that call's `step_end` | `action` (`created`, `updated`, `deleted`), `file` (the file object; see [`GET /api/chat/conversations/{conversation_id}/files`](#get-apichatconversationsconversation_idfiles)) |
| `token` | Answer text | `content` |
| `answer_reset` | Text already sent as `token` events must be replaced: cleared when the model still called tools at the end of that turn or the model call failed; replaced with `content` when the citation numbers were renumbered once the answer was complete, before `sources` is sent | `content` (optional): the whole renumbered answer; without it, clear the text |
| `sources` | After the answer | `sources` (deduplicated source names), `sources_detail` (see "Arguments and sources" below) |
| `done` | The assistant message has been saved; it is not saved when the conversation no longer exists at that point | See "Fields of `done`" below |
| `error` | The answer failed or was cut off. No `done` follows and no assistant message is saved | `detail`, `error_id`, `request_id`; see "Cases of `error`" below |
| `stopped` | The answer was stopped: [`POST /api/chat/conversations/{conversation_id}/generation/stop`](#post-apichatconversationsconversation_idgenerationstop) was called, the conversation was deleted, or the backend is shutting down. No `done` follows and no assistant message is saved | `conversation_id` |

**Fields of `done`**

| Field | Description |
|---|---|
| `message_id` | The assistant message's ID, `null` when not saved |
| `conversation_id` | The conversation ID |
| `answer` | The final answer; see Behavior details below |
| `sources`, `sources_detail` | Same as in the `sources` event |
| `research_trace` | Every `step_end` payload |
| `plan` | The last plan, `null` when there is none |
| `files` | Every `file` event payload |
| `truncated` | `true` when the final answer stopped at the model's output length limit and may be incomplete |
| `incomplete` | `true` when the model connection dropped partway through the answer: `answer` is the text produced so far, with no note appended |
| `error_id` | The code the server log recorded when `incomplete` is `true`, otherwise `null` |

**Cases of `error`**

| Case | `detail` | Other fields |
|---|---|---|
| A model call failed and left no answer text, before the research trace has any tool step (an agent-mode run that only called `update_plan` counts) | `模型連線中斷，這次沒有產生回答。請稍後重新傳送，或改用其他模型（錯誤代碼：…）` ("the model connection dropped and no answer was produced; send again later or switch models") | `error_id`, `request_id` |
| A model call failed and left no answer text, after tools have run | `模型連線中斷，這次沒有產生回答。中斷前已經執行過工具，重新傳送會再執行一次；有建立或修改檔案時，請先到「對話檔案」確認（錯誤代碼：…）` ("the model connection dropped and no answer was produced; tools already ran before that and sending again runs them once more; if files were created or edited, check the conversation files first") | `error_id`, `request_id` |
| An unexpected exception in the API layer | A message with an error code | `error_id`, `request_id` |
| No slot is free once the user message has been saved (this user already has 2 answers being generated) | `每位使用者最多同時進行 2 個對話回應，請等待目前的回應完成` | None |
| The account's or this API connection's access changed during the answer (see Behavior details below) | `你的帳號或這個 API 連線的使用權限已變更，回答已停止` ("access to your account or this API connection has changed; the answer was stopped") | `request_id` |

- A model call failure means that a turn's model call failed or the stream of the final answer broke off, so `error` can follow `step_end`, `plan`, or `answer_reset`.
- When no slot is free, no `start` is sent and `error` is the only event of the stream.
- `error_id` is the code the server log recorded and leads to the full exception; `request_id` is the id of the request that sent the message.

**Arguments and sources**

The `arguments` in `step_start`, `step_end`, and `research_trace` are shortened when they exceed 8,000 characters as JSON: at most the first 50 arguments are kept, and long values are cut and end with `…`. The `arguments` in `approval_required` are always complete.

`sources_detail` lists only the entries the answer cites as `[n]`, in order of first citation; with no citations, `sources` and `sources_detail` are both empty. Fields depend on the source:

| Source tool | Fields |
|---|---|
| `search_knowledge_base` | `citation`, `source` (file name), `chunk` (the chunk's position in the whole document, from 0), `page` (PDFs only: the page the chunk is on), `score`, `snippet` (first 200 characters) |
| `filter_and_count_records` | `citation`, `source`, `snippet` |
| `web_search`, `web_fetch` | `citation`, `source` (page title or URL), `url`, `snippet` |

**Fields of `approval_required`**

- `tool_display_name`: the tool's display name. MCP tools use `<server display name> → <tool name>`, MCP resources and prompts have the URI or prompt name as the second part, and skill scripts use `<skill name> → <script path>`.
- `kind` is the tool category, and `target` is where this call actually goes:

| Tool | `kind` | `target` format | Example |
|---|---|---|---|
| Custom API tool | `custom_api` | HTTP method and the host of the tool's configured URL (with the port when one is given; no path or query string) | `POST api.example.com` |
| Custom API tool (Arazzo workflow) | `custom_api` | `Arazzo 工作流程：` ("Arazzo workflow") followed by the HTTP method and origin (scheme, host, and port) of each step, or `（沒有可執行的步驟）` ("no runnable steps") when there are none | `Arazzo 工作流程：GET https://api.example.com、POST https://api.example.com` |
| MCP server (`http` / `sse`) | `mcp` | Upper-case transport and the host of the server URL | `HTTP mcp.example.com:8443` |
| MCP server (`stdio`) | `mcp` | `本機指令` ("local command") followed by the command's file name (no path or arguments) | `本機指令 npx` |
| `run_skill_script` | `skill_script` | `本機指令` ("local command") followed by the interpreter | `本機指令 python` |
| `delete_conversation_file` | `file` | The file id and file name, with a note when this conversation has no such file | `#5「採購合約.docx」` |
| `web_fetch` (URL found in content) | `web_link` | The site's host (with the port unless it is the default one; internationalized domain names in their `xn--` form) | `news.example.com` |

**Stream example**

```text
event: start
data: {"conversation_id": 42, "user_message_id": 107}

event: step_start
data: {"step": 1, "tool": "search_knowledge_base", "arguments": {"query": "特休假 申請流程"}}

event: step_end
data: {"step": 1, "tool": "search_knowledge_base", "arguments": {"query": "特休假 申請流程"}, "output_preview": "{\"query\": \"特休假 申請流程\", \"target_document\": null, \"total_found\": 2, ...", "duration_seconds": 4.21, "status": "success"}

event: token
data: {"content": "特休假需先在系統填寫假單，經直屬主管核准後生效 [1]。"}

event: sources
data: {"sources": ["員工手冊.pdf"], "sources_detail": [{"citation": 1, "source": "員工手冊.pdf", "chunk": 3, "score": 0.9412, "snippet": "特休假申請需於系統填寫假單……"}]}

event: done
data: {"message_id": 108, "conversation_id": 42, "answer": "特休假需先在系統填寫假單，經直屬主管核准後生效 [1]。", "sources": ["員工手冊.pdf"], "sources_detail": [...], "research_trace": [...]}
```

**Behavior details**

- **Streaming**: on each model call, once the text passes 300 characters (`MAX_STEP_NOTE_CHARS`), it is streamed over several `token` events as it is generated; a shorter answer arrives in **one** `token` event when the turn ends. When the model returns empty content and is asked to answer again, the answer is likewise streamed over several `token` events.
- **Final answer**: `answer` in `done` has unknown citation numbers removed and the rest renumbered from 1 in order of first use, matching `citation` in `sources_detail`. Clients should replace the streamed text with it.
- **Failed model calls**: before the research trace has any tool step (`step_end`), the model is not asked again; once there are steps, it is asked to answer from what it has gathered. The outcome depends on whether any answer text is left:
  - No text: `error` is sent and the stream ends without saving an assistant message. The user message is already saved and can be regenerated with `retry_message_id` without storing the question twice.
  - Some text: the text produced so far is kept and saved as usual with no note appended; `incomplete` (`true`) and `error_id` on `done` and on the message object say so instead. Such an answer can be replaced with `retry_message_id`.
- **No text from the model**: when nothing failed, the answer is `[模型沒有產生回答內容，請重新提問或改用其他模型]` ("the model produced no answer; ask again or switch models"), sent as a `token` event and saved as usual.
- **Output length limit**: when the final answer stops at the model's output length limit (`length` from OpenAI-compatible APIs and Ollama, `max_tokens` from Claude, `max_output_tokens` from the OpenAI Responses API), `truncated` is `true` in `done` and on the message object; the answer text is unchanged.
- **`incomplete` status from the Responses API**: it counts as reaching the output length limit only when the reason (`incomplete_details.reason`) is `max_output_tokens`, there is answer text, and there is no tool call. Any other reason (for example `content_filter`), a reply without text, or one cut off in the middle of a tool call still counts as a failed model call.
- **Access checks**: while an answer is generated, the account and its API connection are checked every 3 seconds. When the account is deactivated or deleted, its password is changed, the connection is deleted or no longer shared with this user, the model is removed from the connection, or an admin using a personal connection loses the admin role, the answer ends with an `error` event and no assistant message is saved. Signing out does not stop an answer being generated.
- **Tool results**: each one is truncated to 20,000 characters before it enters the model context.
- **Tool call limits**: one answer makes at most 1,000 tool calls, and the model's tool call content is limited to 4,000,000 characters in total, subagents included. Past either limit no more tools run and the model is asked to answer from what it has gathered.
- **URLs found in content**: URLs that appear only in the text of web pages, attachments, or tool results can be read with `web_fetch` at most 20 times per question; reading the same URL again counts. Once the question has read internal data, or when the history contains an attachment, `approval_required` (`kind` is `web_link`) is sent before one is read.
- **URLs without this limit**: URLs the user typed in this question, in earlier messages of the history, or in an `ask_user` answer, those listed in search results, and the links attached to knowledge base chunks or records are neither limited nor asked about.
- **Conversation title**: a new conversation takes the first 50 characters of its first message as its title, followed by `...` when the message is longer.
- **Database connections**: none is held while an answer is generated; one is taken again each time attachment text or the answer is saved.
- **Answers from earlier versions**: they may still end with `[模型呼叫失敗，回答可能不完整（錯誤代碼：…）]` ("the model call failed, the answer may be incomplete") or `[回答生成中斷（錯誤代碼：…）]` ("answer generation interrupted"); those messages are not rewritten and carry no `incomplete`.

## GET /api/chat/generations

List the answers being generated for you, newest first; a client can use it after a reload to find the conversations still in progress. An answer is no longer listed as soon as it ends (`done`, `error`, or `stopped`).

```json
{
  "generations": [
    {"conversation_id": 42, "user_message_id": 107, "title": "特休假申請流程", "started_at": "2026-12-05T09:30:00.123456+00:00", "waiting_for": null}
  ]
}
```

| Field | Description |
|---|---|
| `conversation_id`, `user_message_id` | The conversation and the user message this answer is for, as in the `start` event |
| `title` | The conversation title |
| `started_at` | When generation started, an ISO 8601 time in UTC (with `+00:00`) |
| `waiting_for` | `question` (waiting for the answer to an `ask_user` question) or `approval` (waiting for a tool approval) while the answer waits for the user, otherwise `null` |

## GET /api/chat/conversations/{conversation_id}/generation

Attach to the answer this conversation is generating. The response is the same SSE stream as [`POST /api/chat/send`](#post-apichatsend), with the same headers.

- **Replay**: it first replays every event so far from `start`, then carries on with the events that follow until `done`, `error`, or `stopped`. Consecutive `token` events are merged into one, and an `answer_reset` or any other event in between keeps them apart, so clients handle the stream as usual.
- **Several subscribers**: one answer can have several subscribers at once, each receiving it from the start; dropping this connection does not stop the answer either.

| Status | When |
|---|---|
| `404` | `這個對話目前沒有正在產生的回答` ("this conversation has no answer being generated"): the answer has ended, the conversation does not exist, or the answer belongs to another user. Once the answer has ended, read the saved messages with [`GET /api/chat/conversations/{conversation_id}/messages`](#get-apichatconversationsconversation_idmessages) |
| `429` | `這個回答已經在太多分頁中開啟，請先關閉其他分頁` ("this answer is open in too many tabs; close some first"): 10 connections are already attached to this answer through this endpoint |

## POST /api/chat/conversations/{conversation_id}/generation/stop

Stop the answer this conversation is generating; no request body. The backend responds only after the answer has ended completely and the conversation and the slot are released, so the next question can be sent as soon as the response arrives.

**Response**: `200 OK` `{"stopped": true}`

| Status | When |
|---|---|
| `404` | `這個對話目前沒有正在產生的回答` ("this conversation has no answer being generated"): the answer has ended, the conversation does not exist, or the answer belongs to another user |

- No assistant message is saved, and every stream subscribed to the answer receives a `stopped` event and ends. The user message stays and can be regenerated with `retry_message_id`.
- Pending tool approvals and `ask_user` questions are cancelled with it, and a tool waiting for approval does not run; tools that have already run (for example a conversation file that was created) are not undone.
- A stop that arrives while the answer is being written to the database waits for the save: the response is still `{"stopped": true}`, but the stream ends with `done` and the answer is saved.

## GET /api/chat/models

Requires sign-in. Returns the API connections the account may use with their models: personal connections first, then the shared connections granted to it (see [configuration reference: API connections](../configuration_en.md#api-connections)). Shared connections do not include their API address.

```json
{
  "connections": [
    {"id": 3, "name": "My OpenAI", "provider": "openai", "scope": "personal", "models": ["gpt-6-sol"], "omit_reasoning_effort": false},
    {"id": 1, "name": "Company Ollama", "provider": "ollama", "scope": "shared", "models": ["qwen3:8b"], "omit_reasoning_effort": false}
  ],
  "web_search_enabled": true
}
```

`web_search_enabled` is the server's `ENABLE_WEB_SEARCH`; the frontend shows the 「上網」 switch beside the input box only when it is `true`.

## GET /api/chat/tools

The tool definitions currently available to the agent (sign-in required), in the OpenAI Function Calling `tools` format:

- Built-in tools `search_knowledge_base`, `filter_and_count_records`, `web_search`, and `web_fetch` (the last two are omitted when `ENABLE_WEB_SEARCH=false`). The `search_knowledge_base` description lists every document's file name and AI summary so the model can choose where to search.
- Enabled custom API tools (description prefixed with `[自訂 API]`). Tools named like a built-in tool or starting with `mcp_` are not offered; see [Tool names](api-tools_en.md#tool-object).
- Discovered tools of enabled MCP servers, named `mcp_<server>_<tool>` (description prefixed with `[MCP 工具]`):
  - Names are always lower case, with characters other than letters, digits, and underscores replaced by `_`, at most 64 characters. When two or more tools across all servers (disabled ones included) get the same name, each of them ends with its own 8-character identifier instead.
  - The tool definitions are limited to 120,000 characters in total, and tools beyond that are not offered.
- When an enabled MCP server has discovered resources or prompts, `read_mcp_resource` (parameters `server`, `uri`) and `get_mcp_prompt` (parameters `server`, `name`, `arguments`), whose descriptions list the available items (see [Server object](mcp_en.md#server-object)).
- When at least one enabled Agent Skill that the caller can see has its files present, `activate_skill` and `read_skill_resource`, plus `run_skill_script` when one of them has `allow_scripts` turned on (see [Agent Skills](skills_en.md)); otherwise none of them appears.

The conversation file tools (`list_conversation_files`, `read_conversation_file`, `create_conversation_file`, `edit_conversation_file`, `delete_conversation_file`) need a conversation id, so they are offered only during the research of `POST /api/chat/send` and not included in this endpoint's response (see [`GET /api/chat/conversations/{conversation_id}/files`](#get-apichatconversationsconversation_idfiles)).

```json
{
  "status": "success",
  "tools": [
    {
      "type": "function",
      "function": {
        "name": "search_knowledge_base",
        "description": "檢索內部知識庫。目前知識庫收錄以下各具不同主題之專屬文件庫……",
        "parameters": {
          "type": "object",
          "properties": {
            "query": {"type": "string"},
            "target_document": {"type": "string"},
            "top_k": {"type": "integer", "default": 5}
          },
          "required": ["query"]
        }
      }
    }
  ]
}
```

If loading skills, custom API tools, or MCP tools fails, the failure is only logged and the failed part is skipped; `status` stays `success`. `status` is `partial` only when getting the RAG system or its research pipeline fails; the response then carries `error`, `error_id`, and `request_id`, and `tools` comes from a freshly created tool registry that still includes skill, custom API, and MCP tools.

## GET /api/chat/conversations

Your conversations, most recently updated first, at most **200**; `messages` is always an empty array, so read messages with [`GET /api/chat/conversations/{conversation_id}/messages`](#get-apichatconversationsconversation_idmessages).

```json
[
  {
    "id": 42,
    "title": "特休假申請流程",
    "created_at": "2026-09-25T01:00:00",
    "updated_at": "2026-09-25T01:30:00",
    "messages": []
  }
]
```

## POST /api/chat/conversations

Create an empty conversation; no request body is needed, and the title is `DEFAULT_CONVERSATION_TITLE` (新對話, "new conversation", by default). Returns the conversation object with an empty `messages` array.

## GET /api/chat/conversations/{conversation_id}

One conversation; `messages` is always an empty array, so read messages with [`GET /api/chat/conversations/{conversation_id}/messages`](#get-apichatconversationsconversation_idmessages). Returns `404` `找不到該對話` (conversation not found) when it does not exist or is not yours.

## GET /api/chat/conversations/{conversation_id}/messages

Paged messages.

| Query parameter | Default | Description |
|---|---|---|
| `limit` | `100` | Number of messages to return, at most 500 |
| `offset` | `0` | Number of newest messages to skip |

Returns the newest `limit` messages in chronological order; page back with `offset`. An unknown conversation, or one that is not yours, returns an empty array.

```json
[
  {
    "id": 108,
    "content": "特休假需先在系統填寫假單……[1]。",
    "is_user": false,
    "created_at": "2026-09-25T01:30:00",
    "context_used": null,
    "model_name": "gpt-6-sol",
    "reasoning_effort": null,
    "attachments": [],
    "sources": ["員工手冊.pdf"],
    "sources_detail": [...],
    "research_trace": [...],
    "truncated": false,
    "incomplete": false,
    "error_id": null,
    "deleted_file_ids": []
  }
]
```

| Field | Description |
|---|---|
| `sources`, `sources_detail`, `research_trace`, `plan`, `error_id` | Same as in the [`done` event](#sse-events) |
| `truncated`, `incomplete` | Same as in the `done` event; always `false` for user messages and messages from earlier versions |
| `files` | Assistant messages: that answer's `file` events, `null` when there are none; the events stay even after a file is deleted |
| `attachments` | User messages: the fields sent with the message, with `content` holding the text extracted from the attachment (at most 50,000 characters each). Attachments saved as conversation files carry `file_id` instead of `data_url`; images and attachments of messages from earlier versions still carry `data_url` |
| `deleted_file_ids` | Ids of the files the message refers to that are no longer among this conversation's files (`attachments[].file_id` for user messages, `files[].file.id` for assistant messages); an empty array when there are none |
| `context_used` | Always `null`. All the fields above except `deleted_file_ids` are parsed from the `context_used` database column (JSON); the raw value may hold image attachments' base64 and is not returned |
| `reasoning_effort` | Not stored, always `null` |

For the files the conversation has now, the list in [`GET /api/chat/conversations/{conversation_id}/files`](#get-apichatconversationsconversation_idfiles) is authoritative.

## DELETE /api/chat/conversations/{conversation_id}

Delete one of your conversations with all its messages and conversation files. When the conversation is generating an answer, that answer is stopped first (as with [`POST /api/chat/conversations/{conversation_id}/generation/stop`](#post-apichatconversationsconversation_idgenerationstop); subscribed streams receive `stopped`), and the conversation is deleted once it has ended.

**Response**: `200 OK` `{"message": "對話已刪除"}`; `404` when not found.

## POST /api/chat/approvals/{approval_id}

Approve or deny a tool call the agent is waiting on. When a call needs approval, the `POST /api/chat/send` stream first sends an `approval_required` event and pauses until the user answers through this endpoint, then sends `approval_resolved`. See [ADR-0006](../adr/0006-tool-call-approval_en.md) for the rationale.

**Request body**: `{"approved": true, "remember": false}`

- `approved`: `false` denies.
- `remember`: optional; `true` with an approval means the same tool is not asked about again during this question, for some tools only for the same item. See the table below.

**Response**: `200 OK` `{"approval_id": "…", "approved": true, "remember": false}`

| Status | When |
|---|---|
| `404` | `找不到待核准的工具呼叫，可能已逾時或已處理` ("no pending tool call; it may have timed out or been handled"): the `approval_id` is unknown, already handled, timed out, or was not created by a stream the signed-in user started |

**Which calls need approval**

| Tool call | When it needs approval | Can a skill waive it | What `remember` covers |
|---|---|---|---|
| Custom API tools, MCP tools | The tool or MCP server has `requires_approval` on (see [Tool object](api-tools_en.md#tool-object) and [Server object](mcp_en.md#server-object)) | Yes | The tool |
| `read_mcp_resource` | That MCP server has `requires_approval` on | Yes | The server and URI |
| `get_mcp_prompt` | That MCP server has `requires_approval` on | Yes | The server and prompt name |
| `run_skill_script` | By default | Only for that skill's own scripts | The skill and script path |
| `delete_conversation_file` | Always | No | Nothing; it asks every time |
| `web_fetch` (`kind` is `web_link`) | Reading a URL that appears only in content, once internal data has been read or when the history contains an attachment | No | The site (scheme, host, and port) |

- **Waiving by a skill**: a skill's `allowed-tools` has no effect on approval by default. Once an admin has turned on the skill's `preapprove_tools` and the skill is activated, the tools listed in `allowed-tools` no longer ask for approval for the rest of that question; see [Skill object](skills_en.md#skill-object).
- **Checked again on every call**: once the skill is disabled, its content is updated, or `preapprove_tools` or `allow_scripts` is turned off, the next call needs approval or no longer runs.
- **Scope of `remember`**: it lasts only for the same question (the same stream), and the next question asks again; another item still asks.
- **Who can answer**: only the asking user can answer their own items; admins cannot approve on their behalf. When no user can approve (a non-interactive run), tools that need approval never run.
- **Timeout and cancellation**: no answer within 300 seconds counts as a denial. When the answer is stopped or the conversation is deleted, the pending item is cancelled with it.
- **Disconnecting**: when the client merely disconnects, the item keeps waiting, and the client can attach again with [`GET /api/chat/conversations/{conversation_id}/generation`](#get-apichatconversationsconversation_idgeneration) and then answer.
- **Denial or timeout**: the tool does not run, and the agent receives a "not approved by the user" tool result and answers from what it already has. For a `web_link` item, the site is not contacted and is not asked about again in this question.
- **What the approval card shows**: invisible characters in a tool name, target, or argument (for example a zero-width space) appear as `⟦U+200B⟧`; integers outside JavaScript's safe range are shown with all their digits, in quotes inside objects and arrays.
- **What the event carries**: `approval_required` has the original content, where such integers are still JSON numbers, so clients must parse them without losing precision.
- **Backend restarts**: pending items live in the backend process's memory and are lost on a restart.

## GET /api/chat/conversations/{conversation_id}/files

The files in a conversation: document attachments the user uploaded and files the research assistant created or edited with the file tools, in order of creation. Returns `404` `找不到該對話` (conversation not found) when the conversation does not exist or is not yours.

```json
{
  "files": [
    {"id": 5, "filename": "採購合約.docx", "media_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "size_bytes": 36768, "origin": "user", "version": 1, "parent_id": null, "created_at": "2026-11-08T14:45:09.716075"},
    {"id": 6, "filename": "採購合約 v2.docx", "media_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "size_bytes": 36768, "origin": "assistant", "version": 2, "parent_id": 5, "created_at": "2026-11-08T14:45:51.204117"}
  ]
}
```

| Field | Description |
|---|---|
| `origin` | `user` for an attachment the user uploaded, `assistant` for a file the research assistant created or edited |
| `version`, `parent_id` | The research assistant always saves an edit as a new version: `parent_id` is the file it was edited from, `version` increases within the same series, and ` v<n>` is added to the file name; the original file is unchanged |

- **Creating**: the research assistant can create `.md`, `.txt`, `.csv`, `.json`, `.html`, `.docx`, `.xlsx`, `.pptx`, and `.pdf` files.
- **Editing**: by replacing text (text files, `.docx`, `.pptx`), changing cells (`.xlsx`), or rewriting the whole file; a PDF can only be rewritten whole. See [Research Agent & Tools: conversation files](../agent_en.md#conversation-files) for how each format is handled and its limits.
- **Limits**: a file is at most 15 MiB, a conversation holds at most 100 files, and they count toward each user's 200 MiB of storage, together with messages, answers, and attachments.

## GET /api/chat/files/{file_id}

Download one of your conversation files. The response body is the file content, with these headers:

| Header | Value |
|---|---|
| `Content-Type` | Chosen from an allowlist by extension; `.html`, `.htm`, `.css`, `.js`, `.ts`, and `.py` are always `text/plain; charset=utf-8`, and extensions not on the list get `application/octet-stream` |
| `Content-Disposition` | `attachment`, with non-ASCII file names encoded as `filename*=UTF-8''…` |
| `Cache-Control` | `private, no-store` |
| `X-Content-Type-Options` | `nosniff` |

Returns `404` `找不到這個檔案` (file not found) when the file does not exist or is not yours.

## DELETE /api/chat/files/{file_id}

Delete one of your conversation files; other versions in the same series are not affected. The research assistant must get approval to delete a file (see [`POST /api/chat/approvals/{approval_id}`](#post-apichatapprovalsapproval_id)); users deleting their own files through this endpoint need none.

**Response**: `200 OK` `{"file": {…}}` (the deleted file object); `404` `找不到這個檔案` (file not found) when the file does not exist or is not yours.

## GET /api/chat/files/{file_id}/preview

Get the preview content of one of your conversation files. The backend converts the file into structured JSON and the frontend lays it out by `type`, never inserting file content into the page as HTML.

| `type` | Formats | Other fields |
|---|---|---|
| `pages` | `.pdf` | `page_count`; each page's image is fetched with [`GET /api/chat/files/{file_id}/pages/{page}`](#get-apichatfilesfile_idpagespage) |
| `document` | `.docx` | `blocks`: `heading` (`level`, `runs`), `paragraph` (`runs`), `list_item` (`ordered`, `level`, `runs`), `table` (`rows`, `truncated`), where `runs` are `{text, bold, italic}`; `truncated` |
| `sheets` | `.xlsx`, `.csv` | `sheets`: `{name, rows, truncated}`, with every cell converted to text (formulas show their computed result, or a blank when there is no cached result); `truncated` (`true` when there are more than 100 sheets, the rest of which are not listed) |
| `slides` | `.pptx` | `slides`: `{number, title, items, notes, images}`, where `items` are `{type: "text", level, text}` or tables and `images` is the number of images on the slide (the preview does not include images); `truncated` |
| `markdown`, `text` | `.md`, text files, and other files that can be decoded as text | `text`, `truncated` |
| `html` | `.html`, `.htm` | `text` (the source, read as UTF-8, with undecodable bytes shown as `�`), `truncated`, `outside_hosts` |
| `unsupported` | Other binary files, and damaged or password-protected files | `reason` |

- **`outside_hosts`**: the sites the page loads styles, images, scripts, or data from, at most 20. They are found in the source, so addresses that code puts together may be missing; the preview does not load any of it.
- **Rendered page**: get the token for the isolated preview with [`POST /api/chat/files/{file_id}/view-token`](#post-apichatfilesfile_idview-token).

Beyond these limits, the matching `truncated` is `true`:

- **Text**: at most 200,000 characters.
- **Tables**: at most 500 rows and 50 columns.
- **Documents and presentations**: at most 5,000 blocks.
- **Whole file** (documents, spreadsheets, and presentations): at most 100,000 cells (runs of text count too) and 5,000,000 characters in total. Each sheet of a spreadsheet may use at most half of what is left, and the last sheet may use all of it.

Office files use the same decompression and XML budget as chat attachments. Parsing shares its slots with chat attachments and the conversation file tools: each backend process parses at most 2 files at a time, one per user, while the rest wait.

| Status | When |
|---|---|
| `404` | `找不到這個檔案` ("file not found"): the file does not exist or is not yours |
| `429` | `每位使用者最多同時有 8 個檔案等待處理，請等前面的檔案完成` ("each user can have at most 8 files waiting; wait for the earlier ones to finish"): 8 files are already being parsed or waiting |
| `429` | `目前處理檔案的人較多，請稍後再試` ("many people are processing files; try again later"): the wait for a slot exceeded 120 seconds |

## GET /api/chat/files/{file_id}/pages/{page}

Render page `page` (counting from 1) of one of your PDF conversation files as a PNG, with `Cache-Control: private, no-store`. Pages are rendered at 120 dpi with the longest side at most 2,000 pixels.

| Status | When |
|---|---|
| `404` | `找不到這一頁` ("page not found"): the file is not a PDF, or the page number is out of range |
| `404` | `找不到這個檔案` ("file not found"): the file does not exist or is not yours |
| `429` | The slots and cases are the same as for [`GET /api/chat/files/{file_id}/preview`](#get-apichatfilesfile_idpreview) |

## POST /api/chat/files/{file_id}/view-token

Get a short-lived preview token for one of your web page files (`.html`, `.htm`).

**Request body**: `{"run_scripts": false}`, required; with `true`, a page opened with this token may run scripts, and a missing field returns `422`

The response is `{"token": "…", "expires_in": 300}`. Other formats return `400` `只有網頁檔（.html）可以預覽成網頁` ("only web page files (.html) can be previewed as web pages"). The token is encrypted with `TOOL_SECRETS_KEY`, is valid only for this file, this user, and the browser that requested it, and expires after 5 minutes.

The response also sets the HttpOnly cookie `askmiao_file_viewer` (path `/api/chat/files`, 5 minutes), which the browser must send when it opens the web page file. `SameSite` is `Strict`, or `None` when `COOKIE_SAMESITE=none`; `Secure` follows `COOKIE_SECURE`.

## GET /api/chat/files/{file_id}/view

Open a web page file with `?token=`, for the frontend's `<iframe>` (its `sandbox` attribute is empty, or `allow-scripts` once scripts are allowed); no `Authorization` header is needed.

These cases return `403` `預覽連結無效或已過期，請重新開啟預覽` ("the preview link is invalid or has expired; open the preview again"):

- The token is invalid, expired, or for another file, or the account is deactivated.
- The matching cookie is missing: the token works only in the browser that requested it.
- The request has a `Sec-Fetch-Dest` header other than `iframe`, for example when opened directly in a tab. Browsers send this header only over HTTPS or on localhost; without it, how the link is opened is not checked, and the link works anywhere in the browser that requested it.

A deleted file, or one that is not a web page file, returns `404` `找不到這個檔案` (file not found).

The response is `text/html`, always converted to UTF-8; a file whose text encoding cannot be recognized is read as Windows-1252. `<link>`, `<iframe>`, and `<frame>` are replaced by inert tags. The headers are:

| Header | Value |
|---|---|
| `Content-Security-Policy` | `sandbox; script-src 'none'; default-src 'none'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:; base-uri 'none'; form-action 'none'; frame-ancestors 'self' <ALLOWED_ORIGINS>`; when the token allows scripts, it starts with `sandbox allow-scripts; script-src 'unsafe-inline'` instead |
| `Cache-Control` | `private, no-store` |
| `Referrer-Policy` | `no-referrer` |
| `X-DNS-Prefetch-Control` | `off` |

- The page is shown in its own opaque origin and cannot read AskMiao's cookies or `localStorage`, submit forms, or load external resources.
- When scripts are allowed, the CSP blocks connections such as `fetch` but not WebRTC, so the page may still send its own content out.
- This response carries `frame-ancestors`, so it is sent without `X-Frame-Options: DENY`; all other responses still carry it.

## POST /api/chat/questions/{question_id}

Answer a question the research assistant asked in agent mode. When the model calls `ask_user` in agent mode, the `POST /api/chat/send` stream first sends a `question` event and pauses until the user answers through this endpoint, then sends `question_resolved`; see [Research Agent & Tools: agent mode](../agent_en.md#agent-mode).

**Request body**: `{"answer": "國外出差"}`, at most 2,000 characters; surrounding whitespace is trimmed first

**Response**: `200 OK` `{"question_id": "…", "answered": true}`

| Status | When |
|---|---|
| `404` | `找不到等待回答的問題，可能已逾時或已回答` ("no question waiting for an answer; it may have timed out or been answered"): the `question_id` is unknown, already answered, timed out, belongs to an approval item, or was not created by a stream the signed-in user started |
| `422` | The answer is blank or longer than 2,000 characters |

- **Who can answer**: only the asking user can answer; admins cannot answer on their behalf. Question and approval IDs are not interchangeable.
- **Timeout**: with no answer within 300 seconds, the research assistant gets a "the user did not answer" result, carries on with what it has, and states its assumptions in the report.
- **Cancellation**: when the answer is stopped or the conversation is deleted, the pending question is cancelled with it; when the client merely disconnects, the question keeps waiting.
- **What the answer counts as**: it reaches the model as the user's own words, not wrapped as untrusted data. Whole URLs the user typed may be read with `web_fetch`, while those in an option the model offered do not count.
- **Backend restarts**: pending questions live in the backend process's memory and are lost on a restart.

## GET, PUT /api/chat/instructions

Read or set your own personal instructions. They apply only to your own questions and follow the system prompt in both modes; where they conflict with the [organization instructions](admin_en.md#organization-instructions), the organization instructions win. See [Research Agent & Tools: long-term instructions](../agent_en.md#long-term-instructions).

- `GET`: `200 OK` `{"content": "…"}`, an empty string when nothing is set.
- `PUT`: body `{"content": "…"}`, at most 4,000 characters (longer returns `422`); surrounding whitespace is trimmed, and empty content clears them. Returns the stored `{"content": "…"}`, or `404` `這個帳號已不存在，沒有儲存個人指示` ("this account no longer exists; the personal instructions were not saved") when the account was deleted before they were saved.
- Personal instructions are deleted with the account.