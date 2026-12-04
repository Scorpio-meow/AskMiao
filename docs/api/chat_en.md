# Chat and research `/api/chat`

[繁體中文](chat.md) | [English](chat_en.md)

> Conventions, permission levels and the error format are in the [API reference](../api_en.md).

## Contents

- [POST /api/chat/send](#post-apichatsend)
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

Send a message and start the `ResearchAgent`. The response is a **Server-Sent Events** stream (`Content-Type: text/event-stream`, with `Cache-Control: no-cache` and `X-Accel-Buffering: no`).

**Request body**

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| `content` | string | Yes | — | The user's question, at most 20,000 characters; when it starts with `/skill-name` for an enabled skill, that skill is loaded first, the prefix is removed, and an `activate_skill` step is recorded in the research trace |
| `conversation_id` | integer | No | `null` | Conversation ID; a new conversation is created when it is empty, unknown, or not yours |
| `connection_id` | integer | Yes | — | API connection to use; it must be the caller's personal connection or a shared connection granted to them (see [`GET /api/chat/models`](#get-apichatmodels)), otherwise `400` `找不到這個 API 連線，或你沒有使用權限` ("connection not found or not allowed") |
| `model_name` | string | Yes | — | Model to use; it must be in that connection's model list, otherwise `400` `這個 API 連線沒有提供此模型` ("model not offered by this connection"); never falls back to another connection or a system model |
| `reasoning_effort` | string | No | `medium` | Reasoning level, mapped per provider before it is sent; see below |
| `mode` | string | No | `research` | `research` is research mode; `agent` is agent mode, which uses the agent system prompt and adds an `update_plan` tool; see [Research Agent & Tools: agent mode](../agent_en.md#agent-mode). Other values return `422` |
| `allow_web` | boolean | No | `true` | Whether this question may go online (the 「上網」 switch beside the chat input box): with `true`, `web_search` and `web_fetch` are offered and the system prompt asks the model to search the web when the knowledge base has nothing and the question may be about public information; with `false` they are not offered, calls to them are refused, and the system prompt tells the model the user turned the web off. With `ENABLE_WEB_SEARCH=false` on the server neither is offered and no web rule is added |
| `attachments` | array | No | `[]` | Attachments, at most 5; see the table below |

`attachments[]` fields:

| Field | Type | Description |
|---|---|---|
| `filename` | string | File name, at most 255 characters |
| `file_type` | string | MIME type, at most 255 characters; `image/png`, `image/jpeg`, `image/gif`, and `image/webp` go to the vision model, `image/svg+xml` and non-image types are extracted as text; other image types (for example BMP or TIFF) are not read, and the model is told to ask the user for PNG, JPEG, GIF, or WebP instead |
| `file_size` | integer | Optional file size |
| `data_url` | string | Optional; must be a base64 `data:` URL (remote URLs such as `http(s)://` are rejected), at most 15 MiB decoded per attachment and 20 MiB in total per message; required for images |
| `content` | string | Optional pre-extracted plain text, at most 50,000 characters; when absent, text is extracted from the decoded `data_url` (at most 20 PDF pages are OCR'd) |
| `file_id` | integer | Responses only: the id of the conversation file the attachment was saved as; any value sent in a request is ignored |

A non-image attachment with a `data_url` is decoded and saved as a file of this conversation (`origin` is `user`; see [`GET /api/chat/conversations/{conversation_id}/files`](#get-apichatconversationsconversation_idfiles)), which the research assistant can read and edit into a new version and the user can download again; the user message records only the `file_id` and no longer keeps the base64. The file name is stripped of any path and disallowed characters; files without an extension are saved too, but the research assistant can only read supported formats. Image attachments are still stored in the message as a `data_url`.

At most 50,000 characters of each attachment's text go into the model context; the rest is truncated. Text extracted from a `data_url` is subject to a chat attachment parsing budget that is stricter than for admin uploads (for example, at most 64 MiB uncompressed for a `.docx`, `.pptx`, or `.xlsx`, and at most 8 MiB in total of the XML that `.docx` and `.pptx` parsing builds into a DOM), and each backend process parses at most 2 attachments at a time while the rest wait. An attachment over budget does not fail the request; the model is told that it was not read (附件超過解析上限，未讀取內容, "the attachment exceeds the parsing limit; content not read"). An attachment that cannot be read (for example an invalid Office file, or a PDF that is password-protected or has no extractable text) does not fail the request either; the model is told it was not read, with the reason (附件未讀取內容, "attachment content not read"). The extracted text (at most 50,000 characters per attachment) is saved back to the `content` of that user message's attachment and returned by [`GET /api/chat/conversations/{conversation_id}/messages`](#get-apichatconversationsconversation_idmessages); later questions in the same conversation carry it in the history, with earlier attachments' text capped at 50,000 characters in total, counted from the newest message back. See [configuration reference: resource limits](../configuration_en.md#resource-limits) for all limits.

| Status | When |
|---|---|
| `400` | `model_name` is not in the available model list; an attachment's file name is empty once disallowed characters are removed, or this conversation would exceed 100 files |
| `413` | The request body exceeds its limit (1 MiB without a valid access token), or this user's stored attachments and conversation files would exceed 200 MiB (`附件儲存空間已達上限…`, "attachment storage is full") |
| `422` | Field validation failed: message too long, too many or too large attachments, a `data_url` that is not a base64 `data:` URL, and so on |
| `429` | This user already has 2 answers streaming |

**How `reasoning_effort` is handled**: the frontend offers `none`, `low`, `medium`, `high`, `xhigh`, and `max`; the backend accepts `none`, `minimal`, `low`, `medium`, `high`, `xhigh`, and `max`, and drops any other value. Per-provider mapping: GPT models on OpenAI and Microsoft Foundry get it as is (`gpt-6*` and GPT models on Foundry use the Responses API, where only `luna` models accept `none` and the rest get `low`, and `minimal` always becomes `low`); Claude gets `output_config.effort` (`none` and `minimal` become `low`); Gemini maps to `minimal` through `high` (`none` becomes `minimal`, `xhigh` and `max` become `high`); Ollama maps to `think` (`none` is `false`, `xhigh` and `max` become `high`), and vLLM gets the value as is (vLLM applies it through the model's chat template; `none`, for example, turns Qwen3's thinking off); non-OpenAI models on Foundry get nothing. For OpenAI models on Chat Completions, `gpt-5.x` models (names containing `gpt-5.`) always get `none` when tools are attached; the original `gpt-5`, `gpt-5-mini`, and `gpt-5-nano` do not accept `none`, `xhigh`, or `max`: `none` becomes `minimal` and `xhigh` and `max` become `high`, and otherwise the user's choice is sent.

### SSE events

Each event is formatted as `event: <name>\ndata: <JSON>\n\n`, in this order:

| Event | When | `data` fields |
|---|---|---|
| `start` | The user message has been saved | `conversation_id`, `user_message_id`, `attachment_file_ids` (in the order of `attachments`: the file id for attachments saved as conversation files, otherwise `null`) |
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
| `sources` | After the answer | `sources` (deduplicated source names), `sources_detail` (see below) |
| `done` | The assistant message has been saved; it is not saved when the conversation was deleted during the stream | `message_id` (`null` when not saved), `conversation_id`, `answer`, `sources`, `sources_detail`, `research_trace` (every `step_end` payload), `plan` (the last plan, `null` when there is none), `files` (every `file` event payload) |
| `error` | An unexpected exception in the API layer; or no stream slot is free when the stream starts (this user already has 2 answers streaming), in which case it is sent before `start` and the stream ends | `detail` (a message with an error code), `error_id`, `request_id`; only `detail` when no stream slot is free |

`sources_detail` lists only the entries the answer cites as `[n]`, in order of first citation; with no citations, `sources` and `sources_detail` are both empty. Fields depend on the source:

| Source tool | Fields |
|---|---|
| `search_knowledge_base` | `citation`, `source` (file name), `chunk` (the chunk's position in the whole document, from 0), `page` (PDFs only: the page the chunk is on), `score`, `snippet` (first 200 characters) |
| `filter_and_count_records` | `citation`, `source`, `snippet` |
| `web_search`, `web_fetch` | `citation`, `source` (page title or URL), `url`, `snippet` |

In `approval_required`, `tool_display_name` is the tool's display name (`<server display name> → <tool name>` for MCP tools), `kind` is the tool category, and `target` names where this call actually goes:

| Tool | `kind` | `target` format | Example |
|---|---|---|---|
| Custom API tool | `custom_api` | HTTP method and the host of the tool's configured URL (with the port when one is given; no path or query string) | `POST api.example.com` |
| MCP server (`http` / `sse`) | `mcp` | Upper-case transport and the host of the server URL | `HTTP mcp.example.com:8443` |
| MCP server (`stdio`) | `mcp` | `本機指令` ("local command") followed by the command's file name (no path or arguments) | `本機指令 npx` |
| `run_skill_script` | `skill_script` | `本機指令` ("local command") followed by the interpreter | `本機指令 python` |
| `delete_conversation_file` | `file` | The file id and file name, with a note when this conversation has no such file | `#5「採購合約.docx」` |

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

- On each model call, once the text passes 300 characters (`MAX_STEP_NOTE_CHARS`, longer than the one-sentence progress note before a tool call), it is streamed over several `token` events as it is generated; when that turn still ends with a tool call or the model call fails, `answer_reset` is sent and the client must clear the text received so far for this assistant message. A shorter answer arrives in **one** `token` event when the turn ends; when the model returns empty content and is asked to answer again, the answer is likewise streamed over several `token` events. `answer` in `done` is the final answer with unknown citation numbers removed and the rest renumbered from 1 in order of first use, matching `citation` in `sources_detail`; clients should replace the streamed text with it.
- A failed model call or an interrupted stream is reported inside a `token` event with an error code (for example 在執行自主研究時遇到連線異常（錯誤代碼：…）, "a connection error occurred during research"), not as an `error` event; the code maps to the full exception in the server log. When the research trace already has steps, the model is asked to answer from what it has gathered and the answer ends with [模型呼叫失敗，回答可能不完整（錯誤代碼：…）] ("the model call failed, the answer may be incomplete"); when the model produces no text at all, the answer is [模型沒有產生回答內容，請重新提問或改用其他模型] ("the model produced no answer; ask again or switch models").
- The assistant message is saved only after the stream completes. If the client disconnects mid-stream (for example by pressing stop), that answer is not saved, while the user message already is.
- A new conversation takes the first 50 characters of its first message as its title, followed by `...` when the message is longer.
- The assistant message stores `sources`, `sources_detail`, `research_trace`, and `plan` as JSON in its `context_used` database column; attachment details are stored in the user message's `context_used`. API responses carry only the parsed fields and no longer return the raw `context_used`.
- Each tool result is truncated to 20,000 characters before it enters the model context.
- While streaming, the backend returns its database connection to the pool and takes one again at the end to save the answer.

## GET /api/chat/models

Requires sign-in. Returns the API connections the account may use with their models: personal connections first, then the shared connections granted to it (see [configuration reference: API connections](../configuration_en.md#api-connections)). Shared connections do not include their API address.

```json
{
  "connections": [
    {"id": 3, "name": "My OpenAI", "provider": "openai", "scope": "personal", "models": ["gpt-6-sol"]},
    {"id": 1, "name": "Company Ollama", "provider": "ollama", "scope": "shared", "models": ["qwen3:8b"]}
  ],
  "web_search_enabled": true
}
```

`web_search_enabled` is the server's `ENABLE_WEB_SEARCH`; the frontend shows the 「上網」 switch beside the input box only when it is `true`.

## GET /api/chat/tools

The tool definitions currently available to the agent (sign-in required), in the OpenAI Function Calling `tools` format:

- Built-in tools `search_knowledge_base`, `filter_and_count_records`, `web_search`, and `web_fetch` (the last two are omitted when `ENABLE_WEB_SEARCH=false`). The `search_knowledge_base` description lists every document's file name and AI summary so the model can choose where to search.
- Enabled custom API tools (description prefixed with `[自訂 API]`).
- Discovered tools of enabled MCP servers, named `mcp_<server>_<tool>` (description prefixed with `[MCP 工具]`).
- When an enabled MCP server has discovered resources or prompts, `read_mcp_resource` (parameters `server`, `uri`) and `get_mcp_prompt` (parameters `server`, `name`, `arguments`), whose descriptions list the available items (see [Server object](mcp_en.md#server-object)).
- When at least one enabled Agent Skill that the caller can see has its files present, `activate_skill` and `read_skill_resource`, plus `run_skill_script` when one of them has `allow_scripts` turned on (see [7. Agent Skills](skills_en.md)); otherwise none of them appears.

The conversation file tools (`list_conversation_files`, `read_conversation_file`, `create_conversation_file`, `edit_conversation_file`, `delete_conversation_file`) are offered only during the research of `POST /api/chat/send`, because they need a conversation id, so this endpoint's response does not include them (see [`GET /api/chat/conversations/{conversation_id}/files`](#get-apichatconversationsconversation_idfiles)).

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
            "top_k": {"type": "integer", "default": 3}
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
    "research_trace": [...]
  }
]
```

A message's `sources`, `sources_detail`, `research_trace`, `plan`, `files`, and `attachments` are parsed from the `context_used` database column; `context_used` in the response is always `null` (the raw value may hold image attachments' base64 and is not repeated). A user message's `attachments` keep the fields sent with it, and `content` holds the text extracted from the attachment (at most 50,000 characters each); attachments saved as conversation files carry `file_id` instead of `data_url`, while images and attachments of messages from earlier versions still carry `data_url`. An assistant message's `files` holds that answer's `file` events (`null` when there are none); the events stay even after a file is deleted, so the list in [`GET /api/chat/conversations/{conversation_id}/files`](#get-apichatconversationsconversation_idfiles) is authoritative. `reasoning_effort` is not stored and is always `null`.

## DELETE /api/chat/conversations/{conversation_id}

Delete one of your conversations with all its messages and conversation files.

**Response**: `200 OK` `{"message": "對話已刪除"}`; `404` when not found.

## POST /api/chat/approvals/{approval_id}

Approve or deny a tool call the agent is waiting on. Custom API tools and MCP servers carry a `requires_approval` flag (see [Tool object](api-tools_en.md#tool-object) and [Server object](mcp_en.md#server-object)); when the agent wants to call such a tool, the `POST /api/chat/send` stream first sends an `approval_required` event and pauses until the user answers through this endpoint, then sends `approval_resolved`. See [ADR-0006](../adr/0006-tool-call-approval_en.md) for the rationale.

**Request body**: `{"approved": true, "remember": false}` (`approved` `false` denies; `remember` is optional, and `true` with an approval means the same tool is not asked about again during this question)

**Response**: `200 OK` `{"approval_id": "…", "approved": true, "remember": false}`

| Status | When |
|---|---|
| `404` | `找不到待核准的工具呼叫，可能已逾時或已處理` ("no pending tool call; it may have timed out or been handled"): the `approval_id` is unknown, already handled, timed out, or was not created by a stream the signed-in user started |

- Only the asking user can answer their own items; admins cannot approve on their behalf.
- No answer within 300 seconds counts as a denial; when the user interrupts the stream, the pending item is cancelled with it.
- On a denial or timeout the tool does not run, and the agent receives a "not approved by the user" tool result and answers from what it already has.
- When no user can approve (a non-interactive run), tools that need approval never run.
- `delete_conversation_file` always needs approval, and a skill's `allowed-tools` cannot waive it; on a denial the file is not deleted.
- `run_skill_script` needs approval by default (`target` is `本機指令 <interpreter>`, "local command"); when a skill's `allowed-tools` lists `run_skill_script`, that skill's scripts no longer ask for approval for the rest of the question once the skill is activated. `read_mcp_resource` and `get_mcp_prompt` follow that MCP server's `requires_approval`.
- After a skill is activated, the tool names in its `allowed-tools` no longer ask for approval for the rest of that question (except `delete_conversation_file`; see [Skill object](skills_en.md#skill-object)).
- `remember` lasts only for the same question (the same stream); the next question asks again. `run_skill_script` is remembered per skill, and `delete_conversation_file` is never remembered and always needs approval.
- Pending items live in the backend process's memory and are lost when the backend restarts.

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

The research assistant can create `.md`, `.txt`, `.csv`, `.json`, `.html`, `.docx`, `.xlsx`, `.pptx`, and `.pdf` files and edit them by replacing text (text files, `.docx`, `.pptx`), changing cells (`.xlsx`), or rewriting the whole file; a PDF can only be rewritten whole. See [Research Agent & Tools: conversation files](../agent_en.md#conversation-files) for how each format is handled and its limits. A file is at most 15 MiB, a conversation holds at most 100 files, and they share each user's 200 MiB of storage with attachments.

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

Get the preview content of one of your conversation files. The backend converts the file into structured JSON and the frontend lays it out by `type`, never inserting file content into the page as HTML; returns `404` `找不到這個檔案` (file not found) when the file does not exist or is not yours.

| `type` | Formats | Other fields |
|---|---|---|
| `pages` | `.pdf` | `page_count`; each page's image is fetched with [`GET /api/chat/files/{file_id}/pages/{page}`](#get-apichatfilesfile_idpagespage) |
| `document` | `.docx` | `blocks`: `heading` (`level`, `runs`), `paragraph` (`runs`), `list_item` (`ordered`, `level`, `runs`), `table` (`rows`, `truncated`), where `runs` are `{text, bold, italic}`; `truncated` |
| `sheets` | `.xlsx`, `.csv` | `sheets`: `{name, rows, truncated}`, with every cell converted to text (formulas show their computed result, or a blank when there is no cached result) |
| `slides` | `.pptx` | `slides`: `{number, title, items, notes, images}`, where `items` are `{type: "text", level, text}` or tables and `images` is the number of images on the slide (the preview does not include images); `truncated` |
| `markdown`, `text` | `.md`, text files, and other files that can be decoded as text | `text`, `truncated` |
| `html` | `.html`, `.htm` | `text` (the source, read as UTF-8, with undecodable bytes shown as `�`) and `truncated`; for the rendered page, get the URL of the isolated preview with [`POST /api/chat/files/{file_id}/view-token`](#post-apichatfilesfile_idview-token) |
| `unsupported` | Other binary files, and damaged or password-protected files | `reason` |

Text is limited to 200,000 characters, tables to 500 rows and 50 columns, and documents and presentations to 5,000 blocks; beyond these, `truncated` is `true`. Office files use the same decompression and XML budget as chat attachments, and parsing shares the limit of 2 files parsed at once across the whole process with chat attachments and the conversation file tools.

## GET /api/chat/files/{file_id}/pages/{page}

Render page `page` (counting from 1) of one of your PDF conversation files as a PNG, with `Cache-Control: private, no-store`. Pages are rendered at 120 dpi with the longest side at most 2,000 pixels. Returns `404` when the file is not a PDF, the page number is out of range, or the file does not exist or is not yours.

## POST /api/chat/files/{file_id}/view-token

Get a short-lived preview token for one of your web page files (`.html`, `.htm`); the response is `{"token": "…", "expires_in": 300}`. Other formats return `400` `只有網頁檔（.html）可以預覽成網頁` ("only web page files (.html) can be previewed as web pages"). The token is encrypted with `TOOL_SECRETS_KEY`, is valid only for this file and this user, and expires after 5 minutes.

## GET /api/chat/files/{file_id}/view

Open a web page file with `?token=`, for the frontend's `<iframe sandbox="allow-scripts">`; no `Authorization` header is needed. A token that is invalid, expired, or for another file, or a deactivated account, returns `403` `預覽連結無效或已過期，請重新開啟預覽` ("the preview link is invalid or has expired; open the preview again"). The response is `text/html` with these headers:

| Header | Value |
|---|---|
| `Content-Security-Policy` | `sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:; base-uri 'none'; form-action 'none'; frame-ancestors 'self' <ALLOWED_ORIGINS>` |
| `Cache-Control` | `private, no-store` |
| `Referrer-Policy` | `no-referrer` |

The page runs in its own opaque origin: scripts work, but they cannot read AskMiao's cookies or `localStorage`, make network requests, submit forms, or load external resources. This response carries `frame-ancestors`, so it is sent without `X-Frame-Options: DENY`; all other responses still carry it.

## POST /api/chat/questions/{question_id}

Answer a question the research assistant asked in agent mode. When the model calls `ask_user` in agent mode, the `POST /api/chat/send` stream first sends a `question` event and pauses until the user answers through this endpoint, then sends `question_resolved`; see [Research Agent & Tools: agent mode](../agent_en.md#agent-mode).

**Request body**: `{"answer": "國外出差"}`, at most 2,000 characters; surrounding whitespace is trimmed first

**Response**: `200 OK` `{"question_id": "…", "answered": true}`

| Status | When |
|---|---|
| `404` | `找不到等待回答的問題，可能已逾時或已回答` ("no question waiting for an answer; it may have timed out or been answered"): the `question_id` is unknown, already answered, timed out, belongs to an approval item, or was not created by a stream the signed-in user started |
| `422` | The answer is blank or longer than 2,000 characters |

- Only the asking user can answer; admins cannot answer on their behalf, and question and approval IDs are not interchangeable.
- With no answer within 300 seconds, the research assistant gets a "the user did not answer" result, carries on with what it has, and states its assumptions in the report; when the user interrupts the stream, the pending question is cancelled with it.
- The answer reaches the model as the user's own words, not wrapped as untrusted data; whole URLs in it may be read with `web_fetch`.
- Pending questions live in the backend process's memory and are lost when the backend restarts.

## GET, PUT /api/chat/instructions

Read or set your own personal instructions. They apply only to your own questions and follow the system prompt in both modes; where they conflict with the organization instructions (see [Organization instructions](admin_en.md#organization-instructions)), the organization instructions win. See [Research Agent & Tools: long-term instructions](../agent_en.md#long-term-instructions).

- `GET`: `200 OK` `{"content": "…"}`, an empty string when nothing is set.
- `PUT`: body `{"content": "…"}`, at most 4,000 characters (longer returns `422`); surrounding whitespace is trimmed, and empty content clears them. Returns the stored `{"content": "…"}`.
- Personal instructions are deleted with the account.