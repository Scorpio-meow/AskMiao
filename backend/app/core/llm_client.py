import io
import json
import re
import time
import uuid
import logging
import asyncio
from contextlib import aclosing, asynccontextmanager
from dataclasses import dataclass
import httpx
import httpx2
from urllib.parse import urlparse
from typing import Any, AsyncIterator, Awaitable, Callable, Dict, Hashable, List, Optional, Tuple, Union
from app.core.config import settings
from app.core.limits import (
    CLAUDE_KEPT_TOOL_USES,
    CLAUDE_TOOL_CLEARING_TRIGGER_TOKENS,
    MAX_CACHED_MODEL_LIMITS,
    MAX_DISCOVERED_MODELS,
    MAX_REPLY_EXTRA_CHARS,
    MAX_REPLY_EXTRA_FIELDS,
    MAX_REPLY_TEXT_CHARS,
    MAX_TOOL_CALLS_PER_REPLY,
    VLLM_MODEL_LENGTH_CACHE_SECONDS,
)
from app.core.personal_llm_transport import PersonalLlmHttpx2Transport, PersonalLlmTransport
from app.core.security_logging import log_fields
from app.core.ssrf_protection import DnsPool
from app.core.untrusted_text import map_strings, tool_definitions_as_text, without_role_tokens
logger = logging.getLogger(__name__)
_http_client: Optional[httpx.AsyncClient] = None
_public_http_client: Optional[httpx.AsyncClient] = None
_client_lock = asyncio.Lock()
_anthropic_http_clients: Dict[bool, Any] = {}
_anthropic_output_limits: Dict[Tuple[str, str], Optional[int]] = {}
_vllm_model_lengths: Dict[Tuple[str, str], Tuple[float, Optional[int]]] = {}
_rejected_efforts: Dict[Tuple[str, str, str], bool] = {}
@dataclass(frozen=True)
class LlmEndpoint:
    provider: str
    api_base: str
    api_key: Optional[str]
    max_output_tokens: Optional[int]
    public_only: bool
    omit_reasoning_effort: bool = False
FOUNDRY_ANTHROPIC_HOST_SUFFIX = ".services.ai.azure.com"
REASONING_EFFORT_VALUES = ("none", "minimal", "low", "medium", "high", "xhigh", "max")
OPENAI_MODEL_PREFIXES = ("gpt-", "o1", "o3", "o4")
ANTHROPIC_CONTENT_KEY = "_anthropic_content"
ANTHROPIC_PROGRESS_KEY = "_anthropic_progress"
OLLAMA_HEADERS = {
    "Content-Type": "application/json",
    "ngrok-skip-browser-warning": "true"
}
LLM_POOL_ACQUIRE_TIMEOUT_SECONDS = 15.0
LLM_KEEPALIVE_EXPIRY_SECONDS = 2.0
OLLAMA_CLOUD_HOST = "ollama.com"
OLLAMA_THINKING_KEY = "_ollama_thinking"
OLLAMA_THINK_BY_REASONING = {"minimal": "low", "low": "low", "medium": "medium", "high": "high", "xhigh": "high", "max": "high"}
VLLM_AUTO_TOOL_CHOICE_FLAG = "--enable-auto-tool-choice"
VLLM_TOOLS_DISABLED_MESSAGE = "vLLM 伺服器沒有開啟工具呼叫：啟動 vLLM 時請加上 --enable-auto-tool-choice 與符合模型的 --tool-call-parser"
STREAM_USAGE_PROVIDERS = ("vllm", "openai", "cloudflare", "perplexity", "groq")
MAX_TOKENS_PROVIDERS = ("cloudflare", "openrouter", "perplexity", "groq")
EFFORT_FALLBACK_PROVIDERS = ("openrouter", "perplexity", "groq")
EFFORT_FALLBACK = {"none": "low", "minimal": "low", "max": "xhigh", "xhigh": "high"}
GROQ_MESSAGE_FIELDS = ("role", "content", "reasoning", "tool_calls", "tool_call_id")
REJECTED_EFFORT_PATTERN = re.compile(r"reasoning|effort", re.IGNORECASE)
TOOLS_IN_FINAL_ANSWER_PROVIDERS = ("vllm", "openrouter", "perplexity")
CLOUDFLARE_API_BASE_EXAMPLE = "https://api.cloudflare.com/client/v4/accounts/<帳號 ID>/ai/v1"
CLOUDFLARE_API_BASE_MESSAGE = f"Cloudflare Workers AI 的 API 位址要填 {CLOUDFLARE_API_BASE_EXAMPLE}，<帳號 ID> 換成 32 個字元的 Cloudflare 帳號 ID"
CLOUDFLARE_API_BASE_PATTERN = re.compile(r"https://api\.cloudflare\.com/client/v4/accounts/[0-9a-f]{32}/ai/v1/?")
CLOUDFLARE_THINKING_SWITCH_PREFIXES = ("@cf/google/gemma-4", "@cf/zai-org/glm-4.7", "@cf/qwen/qwen3.8")
CLOUDFLARE_EFFORT_BY_REASONING = {
    "@cf/openai/gpt-oss": {"none": "low", "minimal": "low", "low": "low", "medium": "medium", "high": "high", "xhigh": "high", "max": "high"},
    "@cf/qwen/qwen3.8": {"minimal": "low", "low": "low", "medium": "medium", "high": "xhigh", "xhigh": "xhigh", "max": "xhigh"},
    "@cf/deepseek-ai/deepseek-v4": {"none": "none", "minimal": "low", "low": "low", "medium": "high", "high": "high", "xhigh": "max", "max": "max"},
    "@cf/zai-org/glm-5": {"none": "low", "minimal": "low", "low": "low", "medium": "high", "high": "high", "xhigh": "max", "max": "max"},
    "@cf/thinkingmachines/inkling": {"none": "none", "minimal": "minimal", "low": "low", "medium": "medium", "high": "high", "xhigh": "max", "max": "max"},
}
MODEL_LIST_FIELDS = {"ollama": ("models", "name"), "cloudflare": ("result", "name")}
OPENAI_MODEL_LIST_FIELDS = ("data", "id")
OPENROUTER_BATCH_SUFFIX = ":batch"
STREAMED_TEXT_FIELDS = ("content", "reasoning", "reasoning_content", "refusal", "arguments")
REASONING_DETAIL_TEXT_FIELDS = ("text", "summary", "data")
RESPONSES_FINAL_EVENTS = ("response.completed", "response.failed", "response.incomplete")
RESPONSES_OUTPUT_LIMIT_REASON = "max_output_tokens"
OUTPUT_LIMIT_STOP_REASONS = ("length", "max_tokens", RESPONSES_OUTPUT_LIMIT_REASON)
StatsCallback = Callable[[Dict[str, Any]], None]
def hit_output_limit(stats: Dict[str, Any]) -> bool:
    return stats.get("stop_reason") in OUTPUT_LIMIT_STOP_REASONS
def _new_llm_http_client(transport: Optional[httpx.AsyncBaseTransport]) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=httpx.Timeout(settings.LLM_TIMEOUT, pool=LLM_POOL_ACQUIRE_TIMEOUT_SECONDS),
        limits=httpx.Limits(max_keepalive_connections=10, max_connections=20, keepalive_expiry=LLM_KEEPALIVE_EXPIRY_SECONDS),
        transport=transport
    )
@asynccontextmanager
async def _post_stream(client: httpx.AsyncClient, url: str, **request: Any) -> AsyncIterator[httpx.Response]:
    built = client.build_request("POST", url, **request)
    try:
        response = await client.send(built, stream=True)
    except httpx.RemoteProtocolError as exc:
        logger.warning("LLM 伺服器沒有回應就關閉連線，重送一次 %s", log_fields(host=urlparse(url).hostname, detail=str(exc) or None))
        response = await client.send(built, stream=True)
    try:
        yield response
    finally:
        await response.aclose()
async def _reply_lines(response: Any) -> AsyncIterator[str]:
    unfinished: List[bytes] = []
    async for chunk in response.aiter_bytes():
        *lines, rest = chunk.split(b"\n")
        if lines:
            lines[0] = b"".join([*unfinished, lines[0]])
            unfinished = []
        for line in lines:
            yield line.decode("utf-8", "replace").removesuffix("\r")
        unfinished.append(rest)
    if any(unfinished):
        yield b"".join(unfinished).decode("utf-8", "replace")
async def _sse_events(response: Any) -> AsyncIterator[Tuple[str, str]]:
    kind = ""
    data: List[str] = []
    async for line in _reply_lines(response):
        field, _, value = line.partition(":")
        if not line:
            if kind:
                yield kind, "\n".join(data)
            kind = ""
            data = []
        elif field == "event":
            kind = value.removeprefix(" ")
        elif field == "data":
            data.append(value.removeprefix(" "))
async def get_llm_http_client(public_only: bool) -> httpx.AsyncClient:
    global _http_client, _public_http_client
    async with _client_lock:
        if public_only:
            if _public_http_client is None or _public_http_client.is_closed:
                _public_http_client = _new_llm_http_client(PersonalLlmTransport(DnsPool.PERSONAL_LLM))
            return _public_http_client
        if _http_client is None or _http_client.is_closed:
            _http_client = _new_llm_http_client(None)
        return _http_client
async def close_llm_http_client():
    global _http_client, _public_http_client
    for client in (_http_client, _public_http_client, *_anthropic_http_clients.values()):
        if client is not None and not client.is_closed:
            await client.aclose()
    _http_client = None
    _public_http_client = None
    _anthropic_http_clients.clear()
OPENAI_RESPONSES_MODEL_PREFIXES = ("gpt-6",)
FOUNDRY_RESPONSES_MODEL_PREFIXES = ("gpt-", "o3", "o4")
CHAT_COMPLETIONS_ONLY_PREFIXES = ("gpt-oss", "o3-mini")
OPENAI_RESPONSES_NONE_EFFORT_MARKER = "luna"
GPT5_MODEL_MARKER = "gpt-5"
GPT5_NONE_EFFORT_MARKER = "gpt-5."
ORIGINAL_GPT5_EFFORT_BY_REASONING = {"none": "minimal", "xhigh": "high", "max": "high"}
OPENAI_OUTPUT_KEY = "_openai_output"
DEFAULT_OPENAI_MODELS = ["gpt-6.1-sol", "gpt-6-sol", "gpt-6-luna", "gpt-6-astra", "gpt-5.6-sol", "gpt-5.6-luna", "gpt-5.6-terra", "gpt-5.4", "gpt-5.4-mini"]
DEFAULT_CLOUDFLARE_MODELS = ["@cf/google/gemma-4-26b-a4b-it", "@cf/openai/gpt-oss-120b", "@cf/openai/gpt-oss-20b", "@cf/qwen/qwen3.8-27b", "@cf/zai-org/glm-4.7-flash"]
DEFAULT_OPENROUTER_MODELS = ["anthropic/claude-sonnet-5.6", "openai/gpt-6.2-sol", "openai/gpt-6-luna", "google/gemini-3.8-flash", "x-ai/grok-4.7", "qwen/qwen4-max", "mistralai/mistral-large-4-0", "google/gemma-4-26b-a4b-it"]
DEFAULT_PERPLEXITY_MODELS = ["anthropic/claude-sonnet-5-6", "openai/gpt-6.2-sol", "openai/gpt-6-luna", "google/gemini-3.8-flash", "xai/grok-4.7", "perplexity/glm-5.3-flash", "perplexity/kimi-k3"]
DEFAULT_GROQ_MODELS = ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"]
DEFAULT_CLAUDE_MODELS = ["claude-opus-5-6", "claude-fable-5-2", "claude-sonnet-5-6", "claude-haiku-5-5", "claude-opus-5-5", "claude-fable-5-1", "claude-sonnet-5-5", "claude-opus-5", "claude-sonnet-5", "claude-opus-4-8", "claude-haiku-4-5"]
ANTHROPIC_CACHE_CONTROL = {"type": "ephemeral"}
BEARER_PREFIX = "Bearer "
ANTHROPIC_EFFORT_BY_REASONING = {"none": "low", "minimal": "low", "low": "low", "medium": "medium", "high": "high", "xhigh": "xhigh", "max": "max"}
ANTHROPIC_MODELS_WITHOUT_EFFORT = "claude-haiku-4-5"
ANTHROPIC_MODELS_WITH_OPT_IN_THINKING = ("claude-opus-4-8", "claude-opus-4-7", "claude-opus-4-6", "claude-sonnet-4-6")
ANTHROPIC_FALLBACK_MODELS = ("claude-opus-5-6", "claude-opus-5-5", "claude-opus-5", "claude-fable-5-2", "claude-fable-5-1", "claude-fable-5", "claude-sonnet-5-6", "claude-sonnet-5-5")
ANTHROPIC_FALLBACK_BETA = "server-side-fallback-2026-07-01"
ANTHROPIC_PROGRESS_MODELS = ("claude-opus-5-6", "claude-opus-5-5", "claude-fable-5-2", "claude-fable-5-1", "claude-fable-5", "claude-sonnet-5-6", "claude-sonnet-5-5")
ANTHROPIC_PROGRESS_BETA = "thinking-display-updates-2026-08-18"
ANTHROPIC_TOOL_CLEARING_BETA = "context-management-2025-06-27"
ANTHROPIC_TEXT_DELTAS = {
    "text_delta": ("text", "text"),
    "thinking_delta": ("thinking", "thinking"),
    "input_json_delta": ("partial_json", "input"),
}
ANTHROPIC_INCOMPLETE_STOP_REASONS = {
    "pause_turn": "Claude 回合被暫停（pause_turn），回應不完整",
    "model_context_window_exceeded": "對話超出 Claude 的 context window，請縮短內容"
}
DEFAULT_GEMINI_MODELS = ["gemini-4-argon", "gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
GEMINI_EFFORT_BY_REASONING = {"none": "minimal", "minimal": "minimal", "low": "low", "medium": "medium", "high": "high", "xhigh": "high", "max": "high"}
OLLAMA_DURATION_FIELDS = (
    ("load_duration", "load_ms"),
    ("prompt_eval_duration", "prompt_eval_ms"),
    ("eval_duration", "eval_ms"),
    ("total_duration", "total_ms"),
)
NANOSECONDS_PER_MILLISECOND = 1_000_000
@dataclass(frozen=True)
class LlmStreamStats:
    fields: Dict[str, Any]
def _int_fields(**fields: Any) -> Dict[str, int]:
    return {key: value for key, value in fields.items() if isinstance(value, int) and not isinstance(value, bool)}
def _chat_completions_stats(data: Dict[str, Any]) -> Dict[str, Any]:
    usage = data.get("usage") or {}
    return _int_fields(
        input_tokens=usage.get("prompt_tokens"),
        output_tokens=usage.get("completion_tokens"),
        cached_tokens=(usage.get("prompt_tokens_details") or {}).get("cached_tokens"),
        reasoning_tokens=(usage.get("completion_tokens_details") or {}).get("reasoning_tokens"),
    )
def _responses_incomplete_reason(data: Dict[str, Any]) -> Optional[str]:
    return (data.get("incomplete_details") or {}).get("reason")
def _responses_stats(data: Dict[str, Any]) -> Dict[str, Any]:
    usage = data.get("usage") or {}
    stats: Dict[str, Any] = _int_fields(
        input_tokens=usage.get("input_tokens"),
        output_tokens=usage.get("output_tokens"),
        cached_tokens=(usage.get("input_tokens_details") or {}).get("cached_tokens"),
        reasoning_tokens=(usage.get("output_tokens_details") or {}).get("reasoning_tokens"),
    )
    stop_reason = _responses_incomplete_reason(data) if data.get("status") == "incomplete" else data.get("status")
    if stop_reason:
        stats["stop_reason"] = stop_reason
    return stats
def _ollama_stats(data: Dict[str, Any]) -> Dict[str, Any]:
    stats: Dict[str, Any] = _int_fields(input_tokens=data.get("prompt_eval_count"), output_tokens=data.get("eval_count"))
    for source, name in OLLAMA_DURATION_FIELDS:
        if isinstance(data.get(source), int):
            stats[name] = data[source] // NANOSECONDS_PER_MILLISECOND
    if data.get("done_reason"):
        stats["stop_reason"] = data["done_reason"]
    return stats
def _anthropic_stats(reply: Dict[str, Any], model: str) -> Dict[str, Any]:
    usage = reply.get("usage") or {}
    stats: Dict[str, Any] = _int_fields(
        input_tokens=usage.get("input_tokens"),
        output_tokens=usage.get("output_tokens"),
        cache_read_tokens=usage.get("cache_read_input_tokens"),
        cache_creation_tokens=usage.get("cache_creation_input_tokens"),
    )
    if reply.get("stop_reason"):
        stats["stop_reason"] = reply["stop_reason"]
    served_model = reply.get("model")
    if served_model and served_model != model:
        stats["served_model"] = served_model
    return stats
def _prompt_size(messages: List[Dict[str, Any]]) -> Tuple[int, int]:
    chars = 0
    images = 0
    for message in messages:
        content = message.get("content")
        if isinstance(content, str):
            chars += len(content)
            continue
        for part in content or []:
            if part.get("type") == "text":
                chars += len(part.get("text") or "")
            elif part.get("type") == "image_url":
                images += 1
    return chars, images
class _LlmCallLog:
    def __init__(
        self,
        mode: str,
        endpoint: LlmEndpoint,
        model: str,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]],
        reasoning_effort: Optional[str],
        timeout: float
    ):
        self.fields: Dict[str, Any] = {"mode": mode, "provider": endpoint.provider, "model": model}
        self.timeout = timeout
        self.streaming = mode == "stream"
        self.first_chunk_ms: Optional[int] = None
        self.chunks = 0
        self.output_chars = 0
        self.stats: Dict[str, Any] = {}
        prompt_chars, images = _prompt_size(messages)
        logger.info("LLM 呼叫開始 %s", log_fields(
            **self.fields,
            host=urlparse(endpoint.api_base).hostname,
            messages=len(messages),
            prompt_chars=prompt_chars,
            images=images,
            tools=len(tools or []),
            reasoning=reasoning_effort,
            timeout_s=timeout
        ))
        self.started = time.perf_counter()
    def _elapsed_ms(self) -> int:
        return round((time.perf_counter() - self.started) * 1000)
    def chunk(self, text: str) -> None:
        if self.first_chunk_ms is None:
            self.first_chunk_ms = self._elapsed_ms()
        self.chunks += 1
        self.output_chars += len(text)
    def _stream_fields(self) -> Dict[str, Any]:
        if not self.streaming:
            return {}
        return {"first_chunk_ms": self.first_chunk_ms, "chunks": self.chunks, "output_chars": self.output_chars}
    def _log(self, level: int, event: str, status: str, **fields: Any) -> None:
        logger.log(level, "%s %s", event, log_fields(**{
            **self.fields, "status": status, "duration_ms": self._elapsed_ms(), **self._stream_fields(), **fields
        }))
    def finished(self, **fields: Any) -> None:
        self._log(logging.INFO, "LLM 呼叫完成", "ok", **{**fields, **self.stats})
    def failed(self, exc: BaseException) -> None:
        self._log(logging.WARNING, "LLM 呼叫失敗", "error", timeout_s=self.timeout, error=type(exc).__name__, detail=str(exc) or None)
    def cancelled(self) -> None:
        self._log(logging.INFO, "LLM 呼叫中止", "cancelled")
def _public_message(message: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in message.items() if not key.startswith("_")}
def _content_without_role_tokens(content: Any) -> Any:
    if isinstance(content, str):
        return without_role_tokens(content)
    if isinstance(content, list):
        return [{**part, "text": without_role_tokens(part["text"])} if isinstance(part.get("text"), str) else part for part in content]
    return content
def _messages_without_role_tokens(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    cleaned = []
    for message in messages:
        message = {**message, "content": _content_without_role_tokens(message.get("content"))}
        if message.get("tool_calls"):
            message["tool_calls"] = map_strings(message["tool_calls"], without_role_tokens)
        cleaned.append(message)
    return cleaned
def _parse_image_url(url: str) -> Tuple[str, str]:
    if url.startswith("data:") and "," in url:
        header, data = url.split(",", 1)
        return header[5:].split(";")[0], data
    raise ValueError("影像只接受 base64 data: URL")
def _as_arguments_dict(arguments: Any) -> Dict[str, Any]:
    if isinstance(arguments, dict):
        return arguments
    if not arguments:
        return {}
    return json.loads(arguments)
def _openai_endpoint(endpoint: LlmEndpoint) -> Tuple[str, Dict[str, str]]:
    headers = {"Content-Type": "application/json"}
    base = endpoint.api_base.rstrip("/")
    if endpoint.api_key:
        headers["Authorization"] = f"Bearer {endpoint.api_key}"
    if endpoint.provider == "foundry":
        headers["api-key"] = endpoint.api_key
        return f"{base}/openai/v1/chat/completions", headers
    if endpoint.provider == "gemini":
        return f"{base}/v1beta/openai/chat/completions", headers
    return f"{base}/chat/completions", headers
def _chat_completions_effort(model: str, tools: Optional[List[Dict[str, Any]]], reasoning_effort: Optional[str]) -> Optional[str]:
    name = model.lower()
    if GPT5_MODEL_MARKER not in name:
        return reasoning_effort
    accepts_none = GPT5_NONE_EFFORT_MARKER in name
    if tools and accepts_none:
        return "none"
    if not accepts_none:
        return ORIGINAL_GPT5_EFFORT_BY_REASONING.get(reasoning_effort, reasoning_effort)
    return reasoning_effort
def _openai_error(provider: str, kind: str, status_code: int, body: str) -> str:
    if provider == "vllm" and VLLM_AUTO_TOOL_CHOICE_FLAG in body:
        return VLLM_TOOLS_DISABLED_MESSAGE
    return f"{provider} {kind} ({status_code}): {body[:500]}"
def _set_effort(provider: str, payload: Dict[str, Any], effort: Optional[str]) -> None:
    payload.pop("reasoning", None)
    payload.pop("reasoning_effort", None)
    if effort not in REASONING_EFFORT_VALUES:
        return
    if provider == "openrouter":
        payload["reasoning"] = {"effort": effort}
    else:
        payload["reasoning_effort"] = effort
def _sent_effort(payload: Dict[str, Any]) -> Optional[str]:
    return payload["reasoning"]["effort"] if "reasoning" in payload else payload.get("reasoning_effort")
def _skip_rejected_efforts(endpoint: LlmEndpoint, payload: Dict[str, Any]) -> None:
    effort = _sent_effort(payload)
    while effort is not None and (endpoint.api_base, payload["model"], effort) in _rejected_efforts:
        effort = EFFORT_FALLBACK.get(effort)
    _set_effort(endpoint.provider, payload, effort)
def _replace_rejected_effort(endpoint: LlmEndpoint, payload: Dict[str, Any], body: str) -> Optional[str]:
    rejected = _sent_effort(payload)
    if rejected is None or not REJECTED_EFFORT_PATTERN.search(body):
        return None
    _set_effort(endpoint.provider, payload, EFFORT_FALLBACK.get(rejected))
    logger.info("模型不接受這個推理程度，換一個重送 %s", log_fields(
        provider=endpoint.provider, model=payload["model"], rejected=rejected, effort=_sent_effort(payload)
    ))
    return rejected
def _cloudflare_reasoning(model: str, reasoning_effort: Optional[str]) -> Dict[str, Any]:
    if reasoning_effort not in REASONING_EFFORT_VALUES:
        return {}
    options: Dict[str, Any] = {}
    if model.startswith(CLOUDFLARE_THINKING_SWITCH_PREFIXES):
        options["chat_template_kwargs"] = {"enable_thinking": reasoning_effort != "none"}
    efforts = next((levels for prefix, levels in CLOUDFLARE_EFFORT_BY_REASONING.items() if model.startswith(prefix)), {})
    if reasoning_effort in efforts:
        options["reasoning_effort"] = efforts[reasoning_effort]
    return options
def _openai_payload(
    provider: str,
    messages: List[Dict[str, Any]],
    model: str,
    tools: Optional[List[Dict[str, Any]]],
    reasoning_effort: Optional[str],
    max_output_tokens: Optional[int]
) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "model": model,
        "messages": [_public_message(m) for m in messages],
        "stream": True
    }
    if provider in STREAM_USAGE_PROVIDERS:
        payload["stream_options"] = {"include_usage": True}
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"
    if provider == "openai" or (provider == "foundry" and model.startswith(OPENAI_MODEL_PREFIXES)):
        effort = _chat_completions_effort(model, tools, reasoning_effort)
        if effort in REASONING_EFFORT_VALUES:
            payload["reasoning_effort"] = effort
    if provider == "gemini" and reasoning_effort in GEMINI_EFFORT_BY_REASONING:
        payload["reasoning_effort"] = GEMINI_EFFORT_BY_REASONING[reasoning_effort]
    if provider == "vllm":
        if reasoning_effort in REASONING_EFFORT_VALUES:
            payload["reasoning_effort"] = reasoning_effort
        if max_output_tokens is not None:
            payload["max_completion_tokens"] = max_output_tokens
    if provider == "cloudflare":
        payload["messages"] = [{**message, "content": ""} if message.get("content") is None else message for message in payload["messages"]]
        payload.update(_cloudflare_reasoning(model, reasoning_effort))
    if provider in EFFORT_FALLBACK_PROVIDERS:
        _set_effort(provider, payload, reasoning_effort)
    if provider == "groq":
        payload["messages"] = [{key: value for key, value in message.items() if key in GROQ_MESSAGE_FIELDS} for message in payload["messages"]]
    if provider == "openrouter":
        payload["provider"] = {"data_collection": "deny"}
    if provider in MAX_TOKENS_PROVIDERS and max_output_tokens is not None:
        payload["max_tokens"] = max_output_tokens
    return payload
def _remember_model_limit(cache: Dict[Any, Any], key: Tuple[str, ...], value: Any) -> None:
    cache.pop(key, None)
    while len(cache) >= MAX_CACHED_MODEL_LIMITS:
        del cache[next(iter(cache))]
    cache[key] = value
async def _vllm_model_length(endpoint: LlmEndpoint, model: str) -> Optional[int]:
    key = (endpoint.api_base, model)
    cached = _vllm_model_lengths.get(key)
    if cached is not None and cached[0] > time.monotonic():
        return cached[1]
    _, headers = _openai_endpoint(endpoint)
    try:
        entries = await _http_models(endpoint, f"{endpoint.api_base.rstrip('/')}/models", headers)
        length = next((entry.get("max_model_len") for entry in entries if entry.get("id") == model), None)
    except (httpx.HTTPError, RuntimeError, ValueError):
        logger.warning("讀取 vLLM 模型 %s 的上下文長度失敗，沿用連線設定的輸出 token 上限", model, exc_info=True)
        length = None
    length = length if isinstance(length, int) else None
    _remember_model_limit(_vllm_model_lengths, key, (time.monotonic() + VLLM_MODEL_LENGTH_CACHE_SECONDS, length))
    return length
async def _vllm_output_tokens(endpoint: LlmEndpoint, model: str) -> Optional[int]:
    limit = endpoint.max_output_tokens
    if limit is None:
        return None
    length = await _vllm_model_length(endpoint, model)
    return None if length is not None and limit >= length else limit
async def _chat_output_tokens(endpoint: LlmEndpoint, model: str) -> Optional[int]:
    if endpoint.provider == "vllm":
        return await _vllm_output_tokens(endpoint, model)
    return endpoint.max_output_tokens if endpoint.provider in MAX_TOKENS_PROVIDERS else None
def _drop_rejected_limit(payload: Dict[str, Any], status_code: int) -> bool:
    if status_code != 400 or "max_completion_tokens" not in payload:
        return False
    logger.warning("vLLM 拒絕帶有輸出 token 上限 %s 的請求，拿掉上限後重送", payload.pop("max_completion_tokens"))
    return True
def _restore_cloudflare_text(event: Dict[str, Any]) -> None:
    delta = (_first_choice(event) or {}).get("delta")
    if isinstance(delta, dict) and not isinstance(delta.get("content"), (str, type(None))):
        delta["content"] = json.dumps(delta["content"], ensure_ascii=False)
async def _openai_events(endpoint: LlmEndpoint, payload: Dict[str, Any], timeout: float) -> AsyncIterator[Dict[str, Any]]:
    provider = endpoint.provider
    rejected_efforts: List[str] = []
    if endpoint.omit_reasoning_effort:
        payload.pop("reasoning_effort", None)
    if provider in EFFORT_FALLBACK_PROVIDERS:
        _skip_rejected_efforts(endpoint, payload)
    url, headers = _openai_endpoint(endpoint)
    client = await get_llm_http_client(endpoint.public_only)
    request_timeout = httpx.Timeout(timeout, pool=LLM_POOL_ACQUIRE_TIMEOUT_SECONDS)
    while True:
        async with _post_stream(client, url, json=payload, headers=headers, timeout=request_timeout) as response:
            if response.status_code != 200:
                body = (await response.aread()).decode("utf-8", "replace")
                if _drop_rejected_limit(payload, response.status_code):
                    continue
                if provider in EFFORT_FALLBACK_PROVIDERS and response.status_code == 400:
                    rejected = _replace_rejected_effort(endpoint, payload, body)
                    if rejected is not None:
                        rejected_efforts.append(rejected)
                        continue
                raise RuntimeError(_openai_error(provider, "API 錯誤", response.status_code, body))
            for effort in rejected_efforts:
                _remember_model_limit(_rejected_efforts, (endpoint.api_base, payload["model"], effort), True)
            async for line in _reply_lines(response):
                if not line.startswith("data: "):
                    continue
                try:
                    event = json.loads(line[6:])
                except ValueError:
                    continue
                if not isinstance(event, dict):
                    continue
                if event.get("error"):
                    raise RuntimeError(f"{provider} 串流中斷: {json.dumps(event['error'], ensure_ascii=False)[:500]}")
                if provider == "cloudflare":
                    _restore_cloudflare_text(event)
                yield event
            return
def _first_choice(event: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    choices = event.get("choices")
    if isinstance(choices, list) and choices and isinstance(choices[0], dict):
        return choices[0]
    return None
def _require_reply_text(text: Any) -> None:
    if not isinstance(text, str):
        raise RuntimeError("模型回覆的文字格式不正確，已中斷")
def _require_reply_length(chars: int) -> None:
    if chars > MAX_REPLY_TEXT_CHARS:
        raise RuntimeError(f"模型的回覆超過 {MAX_REPLY_TEXT_CHARS} 個字元，已中斷")
def _require_tool_call_count(count: int) -> None:
    if count > MAX_TOOL_CALLS_PER_REPLY:
        raise RuntimeError(f"模型一次要求的工具呼叫超過 {MAX_TOOL_CALLS_PER_REPLY} 個，已中斷")
class _ReplySize:
    def __init__(self) -> None:
        self.sizes: Dict[Hashable, int] = {}
        self.chars = 0
        self.text_chars = 0
    def append_text(self, buffer: io.StringIO, text: str) -> None:
        _require_reply_text(text)
        self.text_chars += len(text)
        _require_reply_length(self.text_chars)
        buffer.write(text)
    def keep(self, slot: Hashable, value: Any) -> None:
        size = len(json.dumps(value, ensure_ascii=False, default=str))
        self.chars += size - self.sizes.get(slot, 0)
        self.sizes[slot] = size
        if self.chars > MAX_REPLY_EXTRA_CHARS:
            raise RuntimeError(f"模型回覆中文字以外的資料超過 {MAX_REPLY_EXTRA_CHARS} 個字元，已中斷")
def _joined_text(value: Any) -> Any:
    if isinstance(value, io.StringIO):
        return value.getvalue()
    if isinstance(value, dict):
        return {key: _joined_text(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_joined_text(item) for item in value]
    return value
class _ChatCompletionReply:
    def __init__(self) -> None:
        self._message: Dict[str, Any] = {"role": "assistant", "content": None}
        self._size = _ReplySize()
        self._changed_fields = 0
        self._calls_by_index: Dict[int, Dict[str, Any]] = {}
        self._reasoning_details: Dict[Tuple[Any, int], Dict[str, Any]] = {}
    def add(self, delta: Dict[str, Any]) -> None:
        self._changed_fields = 0
        self._merge(self._message, delta)
    def message(self) -> Dict[str, Any]:
        message = _joined_text(self._message)
        for call in message.get("tool_calls") or []:
            if isinstance(call.get("function"), dict):
                call["function"].setdefault("arguments", "{}")
        return message
    def _merge(self, target: Dict[str, Any], delta: Dict[str, Any]) -> None:
        for key, value in delta.items():
            if value is None or value == "":
                continue
            if key == "tool_calls" and target is self._message:
                self._merge_tool_calls(target.setdefault("tool_calls", []), value)
            elif key == "reasoning_details" and target is self._message:
                self._merge_reasoning_details(target.setdefault("reasoning_details", []), value)
            elif isinstance(value, dict):
                if not isinstance(target.get(key), dict):
                    self._keep(target, key, {})
                self._merge(target[key], value)
            elif key in STREAMED_TEXT_FIELDS and isinstance(value, str):
                self._append(target, key, value)
            else:
                self._keep(target, key, value)
    def _append(self, target: Dict[str, Any], key: str, text: str) -> None:
        if not isinstance(target.get(key), io.StringIO):
            self._keep(target, key, io.StringIO())
        self._size.append_text(target[key], text)
    def _keep(self, target: Dict[str, Any], key: str, value: Any) -> None:
        self._changed_fields += 1
        if self._changed_fields > MAX_REPLY_EXTRA_FIELDS:
            raise RuntimeError(f"模型的一筆資料中，文字以外的欄位超過 {MAX_REPLY_EXTRA_FIELDS} 個，已中斷")
        self._size.keep((id(target), key), [key, None if isinstance(value, io.StringIO) else value])
        target[key] = value
    def _merge_reasoning_details(self, details: List[Dict[str, Any]], deltas: List[Dict[str, Any]]) -> None:
        for delta in deltas:
            index = delta.get("index")
            key = (delta.get("type"), index)
            detail = self._reasoning_details.get(key) if isinstance(index, int) else None
            if detail is None:
                detail = {}
                details.append(detail)
                if isinstance(index, int):
                    self._reasoning_details[key] = detail
            for field, value in delta.items():
                if field in REASONING_DETAIL_TEXT_FIELDS and isinstance(value, str):
                    self._append(detail, field, value)
                elif value is not None:
                    self._keep(detail, field, value)
    def _merge_tool_calls(self, calls: List[Dict[str, Any]], deltas: List[Dict[str, Any]]) -> None:
        for delta in deltas:
            index = delta.get("index")
            call = self._calls_by_index.get(index) if isinstance(index, int) else None
            if call is None or (delta.get("id") and delta["id"] != call.get("id")):
                _require_tool_call_count(len(calls) + 1)
                call = {}
                calls.append(call)
                if isinstance(index, int):
                    self._calls_by_index[index] = call
            self._merge(call, {key: value for key, value in delta.items() if key != "index"})
async def _openai_chat(
    endpoint: LlmEndpoint,
    messages: List[Dict[str, Any]],
    model: str,
    tools: Optional[List[Dict[str, Any]]],
    reasoning_effort: Optional[str],
    timeout: float,
    on_text: Callable[[str], None]
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    provider = endpoint.provider
    max_output_tokens = await _chat_output_tokens(endpoint, model)
    payload = _openai_payload(provider, messages, model, tools, reasoning_effort, max_output_tokens)
    reply = _ChatCompletionReply()
    stats: Dict[str, Any] = {}
    answered = False
    async for event in _openai_events(endpoint, payload, timeout):
        if event.get("usage"):
            stats.update(_chat_completions_stats(event))
        choice = _first_choice(event)
        if choice is None:
            continue
        answered = True
        delta = choice.get("delta") or {}
        if isinstance(delta.get("content"), str) and delta["content"]:
            on_text(delta["content"])
        reply.add(delta)
        if choice.get("finish_reason"):
            stats["stop_reason"] = choice["finish_reason"]
    if not answered:
        raise RuntimeError(f"{provider} API 回傳空的 choices")
    return reply.message(), stats
async def _openai_stream(
    endpoint: LlmEndpoint,
    messages: List[Dict[str, Any]],
    model: str,
    tools: Optional[List[Dict[str, Any]]],
    reasoning_effort: Optional[str]
) -> AsyncIterator[Union[str, LlmStreamStats]]:
    provider = endpoint.provider
    max_output_tokens = await _chat_output_tokens(endpoint, model)
    kept_tools = tools if provider in TOOLS_IN_FINAL_ANSWER_PROVIDERS else None
    payload = _openai_payload(provider, messages, model, kept_tools, reasoning_effort, max_output_tokens)
    if kept_tools:
        payload["tool_choice"] = "none"
    async for event in _openai_events(endpoint, payload, settings.LLM_TIMEOUT):
        if event.get("usage"):
            yield LlmStreamStats(_chat_completions_stats(event))
        choice = _first_choice(event)
        if choice is None:
            continue
        if choice.get("finish_reason"):
            yield LlmStreamStats({"stop_reason": choice["finish_reason"]})
        content = (choice.get("delta") or {}).get("content")
        if content:
            yield content
def uses_responses_api(provider: str, model: str) -> bool:
    if provider == "foundry":
        return model.startswith(FOUNDRY_RESPONSES_MODEL_PREFIXES) and not model.startswith(CHAT_COMPLETIONS_ONLY_PREFIXES)
    return provider == "openai" and model.startswith(OPENAI_RESPONSES_MODEL_PREFIXES)
def _responses_user_content(content: Any) -> Any:
    if isinstance(content, str):
        return content
    parts: List[Dict[str, Any]] = []
    for part in content:
        if part.get("type") == "text" and part.get("text"):
            parts.append({"type": "input_text", "text": part["text"]})
        elif part.get("type") == "image_url":
            media_type, data = _parse_image_url(part["image_url"]["url"])
            parts.append({"type": "input_image", "image_url": f"data:{media_type};base64,{data}"})
    return parts
def _responses_input(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for message in messages:
        role = message.get("role")
        if role == "tool":
            items.append({
                "type": "function_call_output",
                "call_id": message["tool_call_id"],
                "output": message.get("content") or ""
            })
        elif role == "assistant":
            raw_output = message.get(OPENAI_OUTPUT_KEY)
            if raw_output is not None:
                items.extend(raw_output)
                continue
            if message.get("content"):
                items.append({"role": "assistant", "content": message["content"]})
            for call in message.get("tool_calls") or []:
                items.append({
                    "type": "function_call",
                    "call_id": call["id"],
                    "name": call["function"]["name"],
                    "arguments": json.dumps(_as_arguments_dict(call["function"]["arguments"]), ensure_ascii=False)
                })
        elif role == "user":
            items.append({"role": "user", "content": _responses_user_content(message.get("content") or "")})
        else:
            items.append({"role": role, "content": _anthropic_system_text(message.get("content") or "")})
    return items
def _responses_effort(model: str, reasoning_effort: Optional[str]) -> Optional[str]:
    if reasoning_effort == "none":
        return "none" if OPENAI_RESPONSES_NONE_EFFORT_MARKER in model else "low"
    if reasoning_effort == "minimal":
        return "low"
    return reasoning_effort if reasoning_effort in REASONING_EFFORT_VALUES else None
def _responses_payload(
    messages: List[Dict[str, Any]],
    model: str,
    tools: Optional[List[Dict[str, Any]]],
    reasoning_effort: Optional[str],
    allow_tool_calls: bool
) -> Dict[str, Any]:
    payload: Dict[str, Any] = {"model": model, "input": _responses_input(messages), "stream": True}
    if tools:
        payload["tools"] = [
            {
                "type": "function",
                "name": tool["function"]["name"],
                "description": tool["function"].get("description", ""),
                "parameters": tool["function"].get("parameters") or {"type": "object", "properties": {}},
                "strict": False
            }
            for tool in tools
        ]
        payload["tool_choice"] = "auto" if allow_tool_calls else "none"
    effort = _responses_effort(model, reasoning_effort)
    if effort:
        payload["reasoning"] = {"effort": effort}
    return payload
def _responses_endpoint(endpoint: LlmEndpoint) -> Tuple[str, Dict[str, str]]:
    url, headers = _openai_endpoint(endpoint)
    return url.rsplit("/chat/completions", 1)[0] + "/responses", headers
def _responses_message(data: Dict[str, Any]) -> Dict[str, Any]:
    status = data.get("status")
    if status == "failed":
        raise RuntimeError(f"openai Responses 失敗: {((data.get('error') or {}).get('message') or '')[:500]}")
    cut_off = status == "incomplete"
    if cut_off and _responses_incomplete_reason(data) != RESPONSES_OUTPUT_LIMIT_REASON:
        raise RuntimeError(f"openai Responses 回應不完整（{str(_responses_incomplete_reason(data))[:500]}）")
    output = data.get("output") or []
    _ReplySize().keep("output", output)
    texts: List[str] = []
    tool_calls: List[Dict[str, Any]] = []
    for item in output:
        if item.get("type") == "message":
            for part in item.get("content") or []:
                if part.get("type") == "refusal":
                    raise RuntimeError(f"openai 拒絕回應此請求：{(part.get('refusal') or '')[:200]}")
                if part.get("type") == "output_text":
                    texts.append(part.get("text") or "")
        elif item.get("type") == "function_call":
            tool_calls.append({
                "id": item["call_id"],
                "type": "function",
                "function": {"name": item["name"], "arguments": item.get("arguments") or "{}"}
            })
    message: Dict[str, Any] = {"role": "assistant", "content": "".join(texts)}
    if not cut_off:
        message[OPENAI_OUTPUT_KEY] = output
    if tool_calls:
        message["tool_calls"] = tool_calls
    return message
async def _responses_events(endpoint: LlmEndpoint, payload: Dict[str, Any], timeout: float) -> AsyncIterator[Dict[str, Any]]:
    if endpoint.omit_reasoning_effort:
        payload.pop("reasoning", None)
    provider = endpoint.provider
    url, headers = _responses_endpoint(endpoint)
    client = await get_llm_http_client(endpoint.public_only)
    request_timeout = httpx.Timeout(timeout, pool=LLM_POOL_ACQUIRE_TIMEOUT_SECONDS)
    async with _post_stream(client, url, json=payload, headers=headers, timeout=request_timeout) as response:
        if response.status_code != 200:
            body = await response.aread()
            raise RuntimeError(f"{provider} Responses API 錯誤 ({response.status_code}): {body.decode('utf-8', 'replace')[:500]}")
        async for line in _reply_lines(response):
            if not line.startswith("data: "):
                continue
            try:
                event = json.loads(line[6:])
            except ValueError:
                continue
            if isinstance(event, dict):
                yield event
def _responses_interrupted(event: Dict[str, Any]) -> RuntimeError:
    return RuntimeError(f"openai Responses 串流中斷: {json.dumps(event, ensure_ascii=False)[:500]}")
async def _responses_chat(
    endpoint: LlmEndpoint,
    messages: List[Dict[str, Any]],
    model: str,
    tools: Optional[List[Dict[str, Any]]],
    reasoning_effort: Optional[str],
    timeout: float,
    on_text: Callable[[str], None]
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    payload = _responses_payload(messages, model, tools, reasoning_effort, allow_tool_calls=True)
    final: Optional[Dict[str, Any]] = None
    async for event in _responses_events(endpoint, payload, timeout):
        kind = event.get("type")
        if kind == "response.output_text.delta":
            if event.get("delta"):
                on_text(event["delta"])
        elif kind in RESPONSES_FINAL_EVENTS:
            final = event.get("response") or {}
        elif kind == "error":
            raise _responses_interrupted(event)
    if final is None:
        raise RuntimeError(f"{endpoint.provider} Responses 串流在回應完成前就結束")
    message, stats = _responses_message(final), _responses_stats(final)
    if not tools and hit_output_limit(stats) and not message["content"].strip():
        raise RuntimeError(f"openai Responses 回應不完整（{RESPONSES_OUTPUT_LIMIT_REASON}）")
    return message, stats
async def _responses_stream(
    endpoint: LlmEndpoint,
    messages: List[Dict[str, Any]],
    model: str,
    tools: Optional[List[Dict[str, Any]]],
    reasoning_effort: Optional[str]
) -> AsyncIterator[Union[str, LlmStreamStats]]:
    payload = _responses_payload(messages, model, tools, reasoning_effort, allow_tool_calls=False)
    has_text = False
    async for event in _responses_events(endpoint, payload, settings.LLM_TIMEOUT):
        kind = event.get("type")
        response = event.get("response") or {}
        if kind == "response.output_text.delta":
            if event.get("delta"):
                has_text = has_text or bool(event["delta"].strip())
                yield event["delta"]
        elif kind == "response.completed" or (
            kind == "response.incomplete" and has_text and _responses_incomplete_reason(response) == RESPONSES_OUTPUT_LIMIT_REASON
        ):
            yield LlmStreamStats(_responses_stats(response))
        elif kind in RESPONSES_FINAL_EVENTS or kind == "error":
            raise _responses_interrupted(event)
def _ollama_request_headers(endpoint: LlmEndpoint) -> Dict[str, str]:
    if endpoint.api_key:
        return {**OLLAMA_HEADERS, "Authorization": f"Bearer {endpoint.api_key}"}
    return dict(OLLAMA_HEADERS)
def _ollama_options() -> Dict[str, Any]:
    options: Dict[str, Any] = {}
    if settings.OLLAMA_TEMPERATURE is not None:
        options["temperature"] = settings.OLLAMA_TEMPERATURE
    if settings.OLLAMA_NUM_PREDICT is not None:
        options["num_predict"] = settings.OLLAMA_NUM_PREDICT
    if settings.OLLAMA_NUM_CTX is not None:
        options["num_ctx"] = settings.OLLAMA_NUM_CTX
    return options
def _ollama_messages(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    converted = []
    for message in messages:
        thinking = message.get(OLLAMA_THINKING_KEY)
        message = _public_message(message)
        role = message.get("role")
        content = message.get("content")
        if role == "user" and isinstance(content, list):
            message = {
                "role": "user",
                "content": "\n".join(part["text"] for part in content if part.get("type") == "text"),
                "images": [_parse_image_url(part["image_url"]["url"])[1] for part in content if part.get("type") == "image_url"]
            }
        elif role == "assistant" and message.get("tool_calls"):
            message = {
                "role": "assistant",
                "content": content or "",
                "tool_calls": [
                    {"function": {"name": call["function"]["name"], "arguments": _as_arguments_dict(call["function"]["arguments"])}}
                    for call in message["tool_calls"]
                ]
            }
            if thinking:
                message["thinking"] = thinking
        elif role == "tool":
            message = {"role": "tool", "content": content, "tool_name": message.get("name")}
        converted.append(message)
    return converted
def _ollama_payload(
    messages: List[Dict[str, Any]],
    model: str,
    tools: Optional[List[Dict[str, Any]]],
    reasoning_effort: Optional[str]
) -> Dict[str, Any]:
    payload: Dict[str, Any] = {"model": model, "messages": _ollama_messages(messages), "stream": True}
    if reasoning_effort == "none":
        payload["think"] = False
    elif reasoning_effort in OLLAMA_THINK_BY_REASONING:
        payload["think"] = OLLAMA_THINK_BY_REASONING[reasoning_effort]
    options = _ollama_options()
    if options:
        payload["options"] = options
    if tools:
        payload["tools"] = tools
    return payload
def _normalize_ollama_message(message: Dict[str, Any]) -> Dict[str, Any]:
    normalized: Dict[str, Any] = {"role": "assistant", "content": message.get("content") or ""}
    tool_calls = message.get("tool_calls") or []
    if tool_calls:
        if message.get("thinking"):
            normalized[OLLAMA_THINKING_KEY] = message["thinking"]
        normalized["tool_calls"] = [
            {
                "id": f"call_{uuid.uuid4().hex[:12]}",
                "type": "function",
                "function": {
                    "name": call.get("function", {}).get("name", ""),
                    "arguments": json.dumps(call.get("function", {}).get("arguments") or {}, ensure_ascii=False)
                }
            }
            for call in tool_calls
        ]
    return normalized
async def _ollama_chunks(endpoint: LlmEndpoint, payload: Dict[str, Any], timeout: float) -> AsyncIterator[Dict[str, Any]]:
    client = await get_llm_http_client(endpoint.public_only)
    async with _post_stream(
        client,
        f"{endpoint.api_base.rstrip('/')}/api/chat",
        json=payload,
        headers=_ollama_request_headers(endpoint),
        timeout=httpx.Timeout(timeout, pool=LLM_POOL_ACQUIRE_TIMEOUT_SECONDS),
    ) as response:
        if response.status_code != 200:
            body = await response.aread()
            raise RuntimeError(f"Ollama API 錯誤 ({response.status_code}): {body.decode('utf-8', 'replace')[:500]}")
        async for line in _reply_lines(response):
            if not line:
                continue
            try:
                chunk = json.loads(line)
            except ValueError:
                continue
            if not isinstance(chunk, dict):
                continue
            if chunk.get("error"):
                raise RuntimeError(f"Ollama 串流中斷: {str(chunk['error'])[:500]}")
            yield chunk
async def _ollama_chat(
    endpoint: LlmEndpoint,
    messages: List[Dict[str, Any]],
    model: str,
    tools: Optional[List[Dict[str, Any]]],
    reasoning_effort: Optional[str],
    timeout: float,
    on_text: Callable[[str], None]
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    content = io.StringIO()
    thinking = io.StringIO()
    tool_calls: List[Dict[str, Any]] = []
    size = _ReplySize()
    stats: Dict[str, Any] = {}
    async for chunk in _ollama_chunks(endpoint, _ollama_payload(messages, model, tools, reasoning_effort), timeout):
        message = chunk.get("message") or {}
        if message.get("content"):
            on_text(message["content"])
        size.append_text(content, message.get("content") or "")
        size.append_text(thinking, message.get("thinking") or "")
        for call in message.get("tool_calls") or []:
            _require_tool_call_count(len(tool_calls) + 1)
            size.keep(len(tool_calls), call)
            tool_calls.append(call)
        if chunk.get("done"):
            stats = _ollama_stats(chunk)
    return _normalize_ollama_message({"content": content.getvalue(), "thinking": thinking.getvalue(), "tool_calls": tool_calls}), stats
async def _ollama_stream(
    endpoint: LlmEndpoint,
    messages: List[Dict[str, Any]],
    model: str,
    reasoning_effort: Optional[str]
) -> AsyncIterator[Union[str, LlmStreamStats]]:
    async for chunk in _ollama_chunks(endpoint, _ollama_payload(messages, model, None, reasoning_effort), settings.LLM_TIMEOUT):
        content = (chunk.get("message") or {}).get("content")
        if content:
            yield content
        if chunk.get("done"):
            yield LlmStreamStats(_ollama_stats(chunk))
def _uses_anthropic_api(endpoint: LlmEndpoint, model: str) -> bool:
    return endpoint.provider == "anthropic" or (endpoint.provider == "foundry" and model.startswith("claude-"))
def clears_tool_results_on_server(endpoint: LlmEndpoint, model: str) -> bool:
    return _uses_anthropic_api(endpoint, model) and model.startswith("claude-")
def _send_api_key_header(request):
    authorization = request.headers.get("Authorization", "")
    if authorization.startswith(BEARER_PREFIX) and "X-Api-Key" not in request.headers:
        del request.headers["Authorization"]
        request.headers["X-Api-Key"] = authorization[len(BEARER_PREFIX):]
    return request
def _anthropic_http_client(public_only: bool):
    client = _anthropic_http_clients.get(public_only)
    if client is None or client.is_closed:
        import anthropic
        transport = PersonalLlmHttpx2Transport(DnsPool.PERSONAL_LLM) if public_only else None
        options = {"auth": _send_api_key_header, **({"transport": transport} if transport else {})}
        client = anthropic.DefaultAsyncHttpxClient(follow_redirects=False, **options)
        _anthropic_http_clients[public_only] = client
    return client
def _anthropic_base_url(endpoint: LlmEndpoint) -> str:
    if endpoint.provider != "foundry":
        return endpoint.api_base
    host = urlparse(endpoint.api_base).hostname or ""
    if not host.endswith(FOUNDRY_ANTHROPIC_HOST_SUFFIX):
        raise ValueError(
            f"Foundry 上的 Claude 需要 Foundry 資源端點（*{FOUNDRY_ANTHROPIC_HOST_SUFFIX}），"
            "目前的端點不是；Azure OpenAI 資源只提供 /openai/v1 端點"
        )
    return f"{endpoint.api_base.rstrip('/')}/anthropic"
def _anthropic_client(endpoint: LlmEndpoint):
    if not endpoint.api_key:
        raise ValueError("Claude 連線需要 API 金鑰")
    import anthropic
    return anthropic.AsyncAnthropic(
        api_key=endpoint.api_key,
        base_url=_anthropic_base_url(endpoint),
        timeout=settings.LLM_TIMEOUT,
        http_client=_anthropic_http_client(endpoint.public_only)
    )
async def _anthropic_json(call: Awaitable[Any]) -> Dict[str, Any]:
    payload = (await call).http_response.json()
    return payload if isinstance(payload, dict) else {}
async def _anthropic_model_output_limit(endpoint: LlmEndpoint, model: str) -> Optional[int]:
    if endpoint.provider == "foundry":
        return None
    key = (endpoint.api_base, model)
    if key not in _anthropic_output_limits:
        max_tokens = (await _anthropic_json(_anthropic_client(endpoint).models.with_raw_response.retrieve(model))).get("max_tokens")
        _remember_model_limit(_anthropic_output_limits, key, max_tokens if isinstance(max_tokens, int) else None)
    return _anthropic_output_limits[key]
async def _anthropic_max_tokens(endpoint: LlmEndpoint, model: str) -> int:
    limits = [value for value in (endpoint.max_output_tokens, await _anthropic_model_output_limit(endpoint, model)) if value is not None]
    if not limits:
        raise ValueError("查不到這個 Claude 模型的輸出上限：請在 API 連線填寫「輸出 token 上限」，系統模型則設定在所指定的共用連線")
    return min(limits)
def _anthropic_system_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(part.get("text", "") for part in content if part.get("type") == "text")
def _anthropic_user_content(content: Any) -> Any:
    if isinstance(content, str):
        return content
    blocks: List[Dict[str, Any]] = []
    for part in content:
        if part.get("type") == "text" and part.get("text"):
            blocks.append({"type": "text", "text": part["text"]})
        elif part.get("type") == "image_url":
            media_type, data = _parse_image_url(part["image_url"]["url"])
            blocks.append({"type": "image", "source": {"type": "base64", "media_type": media_type, "data": data}})
    return blocks
def _mark_history_cache_breakpoint(converted: List[Dict[str, Any]]) -> None:
    if not converted or converted[-1].get("role") != "user":
        return
    last = converted[-1]
    content = last["content"]
    if isinstance(content, str):
        if content:
            last["content"] = [{"type": "text", "text": content, "cache_control": ANTHROPIC_CACHE_CONTROL}]
        return
    if content and isinstance(content[-1], dict):
        last["content"] = [*content[:-1], {**content[-1], "cache_control": ANTHROPIC_CACHE_CONTROL}]
def _anthropic_request(
    messages: List[Dict[str, Any]],
    tools: Optional[List[Dict[str, Any]]]
) -> Dict[str, Any]:
    system_parts: List[str] = []
    converted: List[Dict[str, Any]] = []
    tool_results: List[Dict[str, Any]] = []
    for message in messages:
        role = message.get("role")
        if role == "system":
            system_parts.append(_anthropic_system_text(message.get("content") or ""))
            continue
        if role == "tool":
            tool_results.append({
                "type": "tool_result",
                "tool_use_id": message["tool_call_id"],
                "content": message.get("content") or "",
                **({"is_error": True} if message.get("_is_error") else {})
            })
            continue
        if tool_results:
            converted.append({"role": "user", "content": tool_results})
            tool_results = []
        if role == "assistant":
            content = message.get(ANTHROPIC_CONTENT_KEY)
            if content is None:
                content = []
                if message.get("content"):
                    content.append({"type": "text", "text": message["content"]})
                for call in message.get("tool_calls") or []:
                    content.append({
                        "type": "tool_use",
                        "id": call["id"],
                        "name": call["function"]["name"],
                        "input": _as_arguments_dict(call["function"]["arguments"])
                    })
            converted.append({"role": "assistant", "content": content})
        else:
            converted.append({"role": "user", "content": _anthropic_user_content(message.get("content") or "")})
    if tool_results:
        converted.append({"role": "user", "content": tool_results})
    _mark_history_cache_breakpoint(converted)
    request: Dict[str, Any] = {"messages": converted}
    if system_parts:
        request["system"] = [{"type": "text", "text": "\n\n".join(system_parts), "cache_control": ANTHROPIC_CACHE_CONTROL}]
    if tools:
        request["tools"] = [
            {
                "name": tool["function"]["name"],
                "description": tool["function"].get("description", ""),
                "input_schema": tool["function"].get("parameters") or {"type": "object", "properties": {}}
            }
            for tool in tools
        ]
        request["tools"][-1]["cache_control"] = ANTHROPIC_CACHE_CONTROL
    return request
def _anthropic_effort_options(reasoning_effort: Optional[str], model: str, provider: str) -> Dict[str, Any]:
    options: Dict[str, Any] = {}
    extra_body: Dict[str, Any] = {}
    effort = ANTHROPIC_EFFORT_BY_REASONING.get(reasoning_effort or "")
    if effort is not None and not model.startswith(ANTHROPIC_MODELS_WITHOUT_EFFORT):
        extra_body["output_config"] = {"effort": effort}
    if model in ANTHROPIC_MODELS_WITH_OPT_IN_THINKING and reasoning_effort != "none":
        options["thinking"] = {"type": "adaptive"}
    if model in ANTHROPIC_FALLBACK_MODELS and provider == "anthropic":
        extra_body["fallbacks"] = "default"
        options["extra_headers"] = {"anthropic-beta": ANTHROPIC_FALLBACK_BETA}
    if extra_body:
        options["extra_body"] = extra_body
    return options
def _anthropic_options(
    reasoning_effort: Optional[str],
    model: str,
    provider: str,
    tools: Optional[List[Dict[str, Any]]],
    kept_tool_results: Optional[Tuple[str, ...]]
) -> Dict[str, Any]:
    options = _anthropic_effort_options(reasoning_effort, model, provider)
    betas = list(options.pop("extra_headers", {}).values())
    if tools and model in ANTHROPIC_PROGRESS_MODELS:
        options["thinking"] = {"type": "adaptive", "display": "updates"}
        betas.append(ANTHROPIC_PROGRESS_BETA)
    if tools and kept_tool_results is not None:
        clearing: Dict[str, Any] = {
            "type": "clear_tool_uses_20250919",
            "trigger": {"type": "input_tokens", "value": CLAUDE_TOOL_CLEARING_TRIGGER_TOKENS},
            "keep": {"type": "tool_uses", "value": CLAUDE_KEPT_TOOL_USES},
        }
        offered = [tool["function"]["name"] for tool in tools if tool["function"]["name"] in kept_tool_results]
        if offered:
            clearing["exclude_tools"] = offered
        options.setdefault("extra_body", {})["context_management"] = {"edits": [clearing]}
        betas.append(ANTHROPIC_TOOL_CLEARING_BETA)
    if betas:
        options["extra_headers"] = {"anthropic-beta": ",".join(betas)}
    return options
def _raise_if_refused(reply: Dict[str, Any]) -> None:
    stop_reason = reply.get("stop_reason")
    if stop_reason == "refusal":
        category = str((reply.get("stop_details") or {}).get("category"))[:500]
        raise RuntimeError(f"Claude 拒絕回應此請求（refusal，類別：{category}）")
    incomplete = ANTHROPIC_INCOMPLETE_STOP_REASONS.get(stop_reason)
    if incomplete:
        raise RuntimeError(incomplete)
def _anthropic_message(reply: Dict[str, Any]) -> Dict[str, Any]:
    _raise_if_refused(reply)
    blocks = reply["content"]
    tool_uses = [block for block in blocks if block["type"] == "tool_use"]
    message: Dict[str, Any] = {
        "role": "assistant",
        "content": "".join(block["text"] for block in blocks if block["type"] == "text"),
        ANTHROPIC_CONTENT_KEY: blocks
    }
    if tool_uses:
        message["tool_calls"] = [
            {
                "id": block["id"],
                "type": "function",
                "function": {"name": block["name"], "arguments": json.dumps(block["input"], ensure_ascii=False)}
            }
            for block in tool_uses
        ]
    return message
ANTHROPIC_TOOL_BLOCKS = ("tool_use", "server_tool_use")
class _AnthropicReply:
    def __init__(self) -> None:
        self._message: Dict[str, Any] = {}
        self._blocks: List[Dict[str, Any]] = []
        self._texts: Dict[Tuple[int, str], io.StringIO] = {}
        self._size = _ReplySize()
        self._events = 0
    def add(self, event: Dict[str, Any]) -> str:
        kind = event.get("type")
        if not self._message and kind != "message_start":
            raise RuntimeError(f"Claude 的串流順序不正確，在 message_start 之前收到 {str(kind)[:100]}")
        delta = event["delta"] if kind == "content_block_delta" else {}
        delta_type = delta.get("type")
        if delta_type in ANTHROPIC_TEXT_DELTAS:
            source, field = ANTHROPIC_TEXT_DELTAS[delta_type]
            text = delta[source]
            block = self._blocks[event["index"]]
            if field in block or field == "input" and block.get("type") in ANTHROPIC_TOOL_BLOCKS:
                self._size.append_text(self._texts.setdefault((event["index"], field), io.StringIO()), text)
            return text if field == "text" else ""
        self._events += 1
        self._size.keep(self._events, event)
        if not self._message:
            self._message = event["message"]
            self._blocks = list(self._message.get("content") or [])
        elif kind == "content_block_start":
            self._blocks.append(event["content_block"])
        elif kind == "message_delta":
            self._message.update(event["delta"])
            usage = self._message.get("usage") or {}
            usage.update((key, value) for key, value in (event.get("usage") or {}).items() if value is not None)
            self._message["usage"] = usage
        elif delta_type == "signature_delta":
            self._blocks[event["index"]]["signature"] = delta["signature"]
        elif delta_type == "citations_delta":
            block = self._blocks[event["index"]]
            block["citations"] = block.get("citations") or []
            block["citations"].append(delta["citation"])
        return ""
    def message(self) -> Dict[str, Any]:
        if not self._message:
            raise RuntimeError("Claude 的串流沒有回傳任何內容")
        for (index, field), buffer in self._texts.items():
            block, text = self._blocks[index], buffer.getvalue()
            if field != "input":
                block[field] = (block[field] or "") + text
            elif text:
                block["input"] = self._tool_input(text)
        for block in self._blocks:
            if block.get("type") in ANTHROPIC_TOOL_BLOCKS:
                block.setdefault("input", {})
        return {**self._message, "content": self._blocks}
    def _tool_input(self, text: str) -> Any:
        try:
            return json.loads(text)
        except ValueError as exc:
            if self._message.get("stop_reason") in ("max_tokens", "refusal", *ANTHROPIC_INCOMPLETE_STOP_REASONS):
                return {}
            raise RuntimeError("Claude 的工具呼叫參數不是完整的 JSON") from exc
def _anthropic_stream_error(client: Any, response: Any, data: str) -> Exception:
    try:
        body = json.loads(data)
    except ValueError:
        body = data[:500]
    error = body.get("error") if isinstance(body, dict) else None
    if isinstance(error, dict):
        error.pop("details", None)
        if isinstance(error.get("message"), str):
            error["message"] = error["message"][:500]
    return client._make_status_error(data[:500], body=body, response=response)
async def _anthropic_events(client: Any, request: Dict[str, Any]) -> AsyncIterator[Dict[str, Any]]:
    response = (await client.messages.with_raw_response.create(stream=True, **request)).http_response
    try:
        async for kind, data in _sse_events(response):
            if kind == "error":
                raise _anthropic_stream_error(client, response, data)
            if kind == "ping" or not data:
                continue
            event = json.loads(data)
            if not isinstance(event, dict):
                raise RuntimeError("Claude 的串流內容格式不正確，已中斷")
            yield event
    except httpx2.TimeoutException as exc:
        raise client._make_timeout_error(response.request, exc) from exc
    except httpx2.HTTPError as exc:
        raise client._make_connection_error(response.request, exc) from exc
    finally:
        await response.aclose()
async def _anthropic_chat(
    endpoint: LlmEndpoint,
    messages: List[Dict[str, Any]],
    model: str,
    tools: Optional[List[Dict[str, Any]]],
    reasoning_effort: Optional[str],
    timeout: float,
    on_text: Callable[[str], None],
    kept_tool_results: Optional[Tuple[str, ...]] = None
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    client = _anthropic_client(endpoint).with_options(timeout=timeout)
    request = {
        "model": model,
        "max_tokens": await _anthropic_max_tokens(endpoint, model),
        **_anthropic_request(messages, tools),
        **_anthropic_options(reasoning_effort, model, endpoint.provider, tools, kept_tool_results)
    }
    reply = _AnthropicReply()
    async with aclosing(_anthropic_events(client, request)) as events:
        async for event in events:
            text = reply.add(event)
            if text:
                on_text(text)
    final_message = reply.message()
    message = _anthropic_message(final_message)
    if tools and model in ANTHROPIC_PROGRESS_MODELS:
        message[ANTHROPIC_PROGRESS_KEY] = "\n".join(
            block["thinking"] for block in final_message["content"] if block["type"] == "thinking" and block["thinking"]
        )
    return message, _anthropic_stats(final_message, model)
async def _anthropic_stream(
    endpoint: LlmEndpoint,
    messages: List[Dict[str, Any]],
    model: str,
    tools: Optional[List[Dict[str, Any]]],
    reasoning_effort: Optional[str],
    kept_tool_results: Optional[Tuple[str, ...]] = None
) -> AsyncIterator[Union[str, LlmStreamStats]]:
    client = _anthropic_client(endpoint)
    request = {
        "model": model,
        "max_tokens": await _anthropic_max_tokens(endpoint, model),
        **_anthropic_request(messages, tools),
        **_anthropic_options(reasoning_effort, model, endpoint.provider, tools, kept_tool_results)
    }
    if tools:
        request["tool_choice"] = {"type": "none"}
    reply = _AnthropicReply()
    async with aclosing(_anthropic_events(client, request)) as events:
        async for event in events:
            text = reply.add(event)
            if text:
                yield text
    final_message = reply.message()
    yield LlmStreamStats(_anthropic_stats(final_message, model))
    _raise_if_refused(final_message)
async def chat_completion(
    messages: List[Dict[str, Any]],
    *,
    endpoint: LlmEndpoint,
    model_name: str,
    tools: Optional[List[Dict[str, Any]]] = None,
    reasoning_effort: Optional[str] = None,
    timeout: Optional[float] = None,
    on_text: Optional[Callable[[str], None]] = None,
    on_stats: Optional[StatsCallback] = None,
    kept_tool_results: Optional[Tuple[str, ...]] = None
) -> Dict[str, Any]:
    messages = _messages_without_role_tokens(messages)
    tools = tool_definitions_as_text(tools)
    provider = endpoint.provider
    request_timeout = timeout if timeout is not None else settings.LLM_TIMEOUT
    call_log = _LlmCallLog("chat", endpoint, model_name, messages, tools, reasoning_effort, request_timeout)
    received_chars = 0
    def receive(text: str) -> None:
        nonlocal received_chars
        _require_reply_text(text)
        received_chars += len(text)
        _require_reply_length(received_chars)
        if on_text is not None:
            on_text(text)
    try:
        if _uses_anthropic_api(endpoint, model_name):
            message, stats = await _anthropic_chat(
                endpoint, messages, model_name, tools, reasoning_effort, request_timeout, receive, kept_tool_results
            )
        elif uses_responses_api(provider, model_name):
            message, stats = await _responses_chat(endpoint, messages, model_name, tools, reasoning_effort, request_timeout, receive)
        elif provider == "ollama":
            message, stats = await _ollama_chat(endpoint, messages, model_name, tools, reasoning_effort, request_timeout, receive)
        else:
            message, stats = await _openai_chat(endpoint, messages, model_name, tools, reasoning_effort, request_timeout, receive)
        _require_reply_length(len(message.get("content") or ""))
        _require_tool_call_count(len(message.get("tool_calls") or []))
    except asyncio.CancelledError:
        call_log.cancelled()
        raise
    except Exception as exc:
        call_log.failed(exc)
        raise
    call_log.stats.update(stats)
    call_log.finished(output_chars=len(message.get("content") or ""), tool_calls=len(message.get("tool_calls") or []))
    if on_stats is not None:
        on_stats(stats)
    return message
async def stream_completion(
    messages: List[Dict[str, Any]],
    *,
    endpoint: LlmEndpoint,
    model_name: str,
    tools: Optional[List[Dict[str, Any]]] = None,
    reasoning_effort: Optional[str] = None,
    on_stats: Optional[StatsCallback] = None,
    kept_tool_results: Optional[Tuple[str, ...]] = None
) -> AsyncIterator[str]:
    messages = _messages_without_role_tokens(messages)
    tools = tool_definitions_as_text(tools)
    provider = endpoint.provider
    call_log = _LlmCallLog("stream", endpoint, model_name, messages, tools, reasoning_effort, settings.LLM_TIMEOUT)
    if _uses_anthropic_api(endpoint, model_name):
        stream = _anthropic_stream(endpoint, messages, model_name, tools, reasoning_effort, kept_tool_results)
    elif uses_responses_api(provider, model_name):
        stream = _responses_stream(endpoint, messages, model_name, tools, reasoning_effort)
    elif provider == "ollama":
        stream = _ollama_stream(endpoint, messages, model_name, reasoning_effort)
    else:
        stream = _openai_stream(endpoint, messages, model_name, tools, reasoning_effort)
    try:
        async for chunk in stream:
            if isinstance(chunk, LlmStreamStats):
                call_log.stats.update(chunk.fields)
                if on_stats is not None:
                    on_stats(chunk.fields)
                continue
            _require_reply_text(chunk)
            call_log.chunk(chunk)
            _require_reply_length(call_log.output_chars)
            yield chunk
    except (asyncio.CancelledError, GeneratorExit):
        call_log.cancelled()
        raise
    except Exception as exc:
        call_log.failed(exc)
        raise
    call_log.finished()
async def _http_models(endpoint: LlmEndpoint, url: str, headers: Dict[str, str]) -> List[Dict[str, Any]]:
    client = await get_llm_http_client(endpoint.public_only)
    response = await client.get(url, headers=headers, timeout=httpx.Timeout(settings.LLM_TAGS_TIMEOUT, pool=LLM_POOL_ACQUIRE_TIMEOUT_SECONDS))
    if response.status_code != 200:
        raise RuntimeError(f"{endpoint.provider} 模型清單錯誤 ({response.status_code}): {response.content.decode('utf-8', 'replace')[:500]}")
    payload = response.json()
    items_field, _ = MODEL_LIST_FIELDS.get(endpoint.provider, OPENAI_MODEL_LIST_FIELDS)
    items = payload.get(items_field) if isinstance(payload, dict) else None
    return [item for item in items or [] if isinstance(item, dict)]
def _text_ids(items: List[Any], key: str) -> List[str]:
    return [item[key] for item in items if isinstance(item, dict) and isinstance(item.get(key), str) and item[key]]
async def _http_model_ids(endpoint: LlmEndpoint, url: str, headers: Dict[str, str]) -> List[str]:
    _, key = MODEL_LIST_FIELDS.get(endpoint.provider, OPENAI_MODEL_LIST_FIELDS)
    return _text_ids(await _http_models(endpoint, url, headers), key)
async def list_models(endpoint: LlmEndpoint) -> List[str]:
    base = endpoint.api_base.rstrip("/")
    if endpoint.provider == "foundry":
        raise ValueError("Foundry 無法從 API 列出部署，請手動填寫部署名稱")
    if endpoint.provider == "anthropic":
        client = _anthropic_client(endpoint).with_options(timeout=settings.LLM_TAGS_TIMEOUT)
        items = (await _anthropic_json(client.models.with_raw_response.list(limit=MAX_DISCOVERED_MODELS))).get("data")
        models = _text_ids(items or [], "id")
    elif endpoint.provider == "ollama":
        models = await _http_model_ids(endpoint, f"{base}/api/tags", _ollama_request_headers(endpoint))
    elif endpoint.provider == "gemini":
        _, headers = _openai_endpoint(endpoint)
        ids = await _http_model_ids(endpoint, f"{base}/v1beta/openai/models", headers)
        models = [model_id.removeprefix("models/") for model_id in ids]
    elif endpoint.provider == "cloudflare":
        if not CLOUDFLARE_API_BASE_PATTERN.fullmatch(endpoint.api_base):
            raise ValueError(CLOUDFLARE_API_BASE_MESSAGE)
        _, headers = _openai_endpoint(endpoint)
        models = await _http_model_ids(endpoint, f"{base.removesuffix('/v1')}/models/search?task=Text%20Generation", headers)
    elif endpoint.provider == "openrouter":
        _, headers = _openai_endpoint(endpoint)
        entries = await _http_models(endpoint, f"{base}/models?supported_parameters=tools", headers)
        models = [model_id for model_id in _text_ids(entries, "id") if not model_id.endswith(OPENROUTER_BATCH_SUFFIX)]
    else:
        _, headers = _openai_endpoint(endpoint)
        models = await _http_model_ids(endpoint, f"{base}/models", headers)
    return sorted(dict.fromkeys(models))[:MAX_DISCOVERED_MODELS]
async def call_llm(
    messages: List[Dict[str, str]],
    *,
    endpoint: LlmEndpoint,
    model_name: str,
    timeout: Optional[float] = None,
    reasoning_effort: Optional[str] = None,
    tools: Optional[List[Dict[str, Any]]] = None
) -> str:
    message = await chat_completion(
        messages,
        endpoint=endpoint,
        model_name=model_name,
        tools=tools,
        reasoning_effort=reasoning_effort,
        timeout=timeout
    )
    return (message.get("content") or "").strip()