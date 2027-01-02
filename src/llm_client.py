from __future__ import annotations

import asyncio
import os
import re
import json
import time
from collections import Counter
from collections.abc import Mapping
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from contextvars import copy_context
from dataclasses import dataclass
from typing import Any, AsyncIterator, Callable, Iterator, Literal

from dotenv import load_dotenv

from src.constants import FLASH_MODEL_ID
from src.llm_spend_guard import SendLimitExceeded, SpendConfigurationError, SpendLimitExceeded
from src.llm_context import (
    ResearchDraft, compress_working_context, research_messages, restore_passages, shorten_search_previews,
    compact_catalog_navigation, compact_review_history, recent_recall_passages, visible_read_hint,
)
from src.llm_usage import record_usage
from src.llm_flash_receipt import FlashReceipt
from src.llm_vision import has_image_parts, request_prompt_upper, visual_tool_message


def _load_project_dotenv() -> None:
    """Load a local ``.env`` for the app, but never for isolated test runs."""
    flag = os.getenv("STUDY_AGENT_DISABLE_DOTENV", "").strip().lower()
    if flag in {"1", "true", "yes", "on"}:
        return
    load_dotenv()


_load_project_dotenv()

ModelProfile = Literal["flash", "pro"]
ProviderProfile = Literal["openai", "deepseek", "openrouter", "siliconflow", "local"]
ResponseFormat = Literal["json_object"]

_client = None
_client_signature: tuple[str, str, int] | None = None
_async_client = None
_async_client_signature: tuple[str, str, int] | None = None

_SUPPORTED_PROVIDER_PROFILES = {
    "openai",
    "deepseek",
    "openrouter",
    "siliconflow",
    "local",
}
_PROVIDER_ENV_PREFIX = {
    "openai": "OPENAI",
    "deepseek": "DEEPSEEK",
    "openrouter": "OPENROUTER",
    "siliconflow": "SILICONFLOW",
    "local": "LOCAL",
}
_PROVIDER_BASE_URL_DEFAULTS = {
    "openai": "",
    "deepseek": "https://api.deepseek.com/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "siliconflow": "https://api.siliconflow.cn/v1",
    "local": "http://127.0.0.1:8000/v1",
}
_TASK_DEFAULTS: dict[str, dict[str, Any]] = {
    "llm_router": {
        "temperature": 0.0,
        "max_tokens": 240,
        "timeout": 20.0,
        "response_format": "json_object",
    },
}


@dataclass(frozen=True)
class ProviderSettings:
    profile_name: str
    api_key: str
    base_url: str
    flash_model: str
    pro_model: str
    default_profile: str
    timeout_seconds: float
    max_retries: int
    # Structured-output capability boundary (see research_structured_output_capabilities).
    structured_output_mode: str = "json_schema"
    research_disable_thinking: bool = False


# Provider capability boundary for strict structured outputs on bounded research
# semantic calls. Wire-level ``json_schema`` response_format is only assumed for
# providers that document OpenAI-style structured outputs. Providers in
# ``_JSON_OBJECT_ONLY_PROFILES`` reject that transport, so research adapters use
# ``json_object`` plus a prompt-carried contract; the strict Python parsers keep
# final authority either way (fail-closed is unchanged).
_JSON_OBJECT_ONLY_PROFILES = frozenset({"deepseek"})
# Providers whose chat API supports explicitly disabling reasoning/thinking via
# extra_body for bounded semantic calls (DeepSeek V4 defaults thinking to high,
# which can consume the entire output-token budget before any JSON is emitted).
_THINKING_CONTROLLABLE_PROFILES = frozenset({"deepseek"})
_THINKING_OFF_EXTRA_BODY: dict[str, Any] = {"thinking": {"type": "disabled"}}


def research_structured_output_capabilities(
    provider_profile: str | None = None,
) -> tuple[str, dict[str, Any] | None]:
    """Return ``(structured_output_mode, thinking_off_extra_body)`` for a profile.

    This lookup is key-free: it only normalizes the profile name, so callers may
    probe capabilities without provider credentials being configured.
    """
    profile_name = _normalize_provider_profile(provider_profile)
    mode = "json_object" if profile_name in _JSON_OBJECT_ONLY_PROFILES else "json_schema"
    extra_body = (
        dict(_THINKING_OFF_EXTRA_BODY)
        if profile_name in _THINKING_CONTROLLABLE_PROFILES
        else None
    )
    return mode, extra_body


def _classify_error(e: Exception) -> str:
    try:
        from openai import (
            APIConnectionError,
            APITimeoutError,
            AuthenticationError,
            InternalServerError,
            NotFoundError,
            PermissionDeniedError,
            RateLimitError,
        )
    except ImportError:
        return f"API call failed: {e}"

    if isinstance(e, AuthenticationError):
        return f"API Key 无效或被拒: {e}"
    if isinstance(e, PermissionDeniedError):
        return f"API 权限不足 (403): {e}"
    if isinstance(e, NotFoundError):
        return f"模型名或端点不存在 (404): {e}"
    if isinstance(e, RateLimitError):
        return f"API 速率限制 (429)，请稍后重试: {e}"
    if isinstance(e, InternalServerError):
        return f"API 服务端错误 (5xx): {e}"
    if isinstance(e, APITimeoutError):
        return f"API 请求超时: {e}"
    if isinstance(e, APIConnectionError):
        return f"网络连接失败，请检查网络和 BASE_URL: {e}"
    return f"API call failed: {e}"


def _normalize_provider_profile(provider_profile: str | None = None) -> str:
    raw_profile = provider_profile or os.getenv("LLM_PROVIDER_PROFILE") or "openai"
    profile = raw_profile.strip().lower()
    if profile not in _SUPPORTED_PROVIDER_PROFILES:
        raise RuntimeError(f"Unsupported provider profile: {profile}")
    return profile


def _provider_env_name(profile_name: str, suffix: str) -> str:
    return f"{_PROVIDER_ENV_PREFIX[profile_name]}_{suffix}"


def _first_env(*names: str, default: str = "") -> str:
    for name in names:
        value = os.getenv(name, "").strip()
        if value:
            return value
    return default


def _env_int(*names: str, default: int) -> int:
    value = _first_env(*names)
    if not value:
        return default
    try:
        return int(value)
    except ValueError:
        return default


def _env_float(*names: str, default: float) -> float:
    value = _first_env(*names)
    if not value:
        return default
    try:
        return float(value)
    except ValueError:
        return default


def get_provider_settings(provider_profile: str | None = None) -> ProviderSettings:
    profile_name = _normalize_provider_profile(provider_profile)
    default_base_url = _PROVIDER_BASE_URL_DEFAULTS.get(profile_name, "")

    api_key = _first_env(
        _provider_env_name(profile_name, "API_KEY"),
        "OPENAI_API_KEY",
        default="local" if profile_name == "local" else "",
    )
    base_url = _first_env(
        _provider_env_name(profile_name, "BASE_URL"),
        "OPENAI_BASE_URL",
        default=default_base_url,
    )
    flash_model = _first_env(
        _provider_env_name(profile_name, "MODEL_FLASH_NAME"),
        "MODEL_FLASH_NAME",
    )
    pro_model = _first_env(
        _provider_env_name(profile_name, "MODEL_PRO_NAME"),
        "MODEL_PRO_NAME",
    )
    default_profile = _first_env(
        _provider_env_name(profile_name, "DEFAULT_MODEL_PROFILE"),
        "DEFAULT_MODEL_PROFILE",
        default="flash",
    ).lower()
    if profile_name == "deepseek":
        # Never interpret a stale .env profile or a model alias as permission to switch.
        flash_model = pro_model = FLASH_MODEL_ID
        default_profile = "flash"
    timeout_seconds = _env_float(
        _provider_env_name(profile_name, "TIMEOUT_SECONDS"),
        "LLM_TIMEOUT_SECONDS",
        default=30.0,
    )
    max_retries = _env_int(
        _provider_env_name(profile_name, "MAX_RETRIES"),
        "LLM_MAX_RETRIES",
        default=2,
    )

    if not api_key:
        raise RuntimeError(f"{_provider_env_name(profile_name, 'API_KEY')} is missing.")
    if not base_url:
        raise RuntimeError(
            f"{_provider_env_name(profile_name, 'BASE_URL')} is missing."
        )
    if not flash_model:
        raise RuntimeError(
            f"{_provider_env_name(profile_name, 'MODEL_FLASH_NAME')} is missing."
        )
    if not pro_model:
        raise RuntimeError(
            f"{_provider_env_name(profile_name, 'MODEL_PRO_NAME')} is missing."
        )

    structured_mode, thinking_off = research_structured_output_capabilities(profile_name)
    return ProviderSettings(
        profile_name=profile_name,
        api_key=api_key,
        base_url=base_url,
        flash_model=flash_model,
        pro_model=pro_model,
        default_profile=default_profile,
        timeout_seconds=timeout_seconds,
        max_retries=max_retries,
        structured_output_mode=structured_mode,
        research_disable_thinking=thinking_off is not None,
    )


def _generation_settings(provider_profile: str | None) -> ProviderSettings:
    if _normalize_provider_profile(provider_profile) != "deepseek":
        raise SpendConfigurationError("Study Agent requires DeepSeek Flash.")
    return get_provider_settings(provider_profile)


def get_client(provider_profile: str | None = None):
    global _client, _client_signature

    from openai import OpenAI

    settings = _generation_settings(provider_profile)
    signature = (
        settings.api_key,
        settings.base_url,
        settings.max_retries,
    )

    if _client is not None and _client_signature == signature:
        return _client

    _client = OpenAI(
        api_key=settings.api_key,
        base_url=settings.base_url,
        timeout=settings.timeout_seconds,
        max_retries=settings.max_retries,
    )
    _client_signature = signature
    return _client


def get_async_client(provider_profile: str | None = None):
    global _async_client, _async_client_signature

    from openai import AsyncOpenAI

    settings = _generation_settings(provider_profile)
    signature = (
        settings.api_key,
        settings.base_url,
        settings.max_retries,
    )

    if _async_client is not None and _async_client_signature == signature:
        return _async_client

    _async_client = AsyncOpenAI(
        api_key=settings.api_key,
        base_url=settings.base_url,
        timeout=settings.timeout_seconds,
        max_retries=settings.max_retries,
    )
    _async_client_signature = signature
    return _async_client


def get_model_name(
    model_profile: ModelProfile | None = None,
    provider_profile: str | None = None,
) -> str:
    settings = get_provider_settings(provider_profile)
    profile = (model_profile or settings.default_profile).strip().lower()
    if profile == "pro":
        # App-level legacy selections are normalized earlier. Reject direct
        # attempts here, before reserving or sending a request.
        raise SpendConfigurationError("Pro is disabled. Use DeepSeek Flash.")
    if profile == "flash":
        return settings.flash_model
    raise RuntimeError(f"Unsupported model profile: {profile}")


def _task_key(task_name: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", task_name.strip().upper())


def _task_default(task_name: str | None, field_name: str) -> Any:
    if not task_name:
        return None
    return _TASK_DEFAULTS.get(task_name.strip().lower(), {}).get(field_name)


def _task_env_value(task_name: str | None, suffix: str) -> str:
    if not task_name:
        return ""
    return os.getenv(f"{_task_key(task_name)}_{suffix}", "").strip()


def _resolve_temperature(
    temperature: float | None,
    task_name: str | None,
) -> float:
    if temperature is not None:
        return temperature
    task_value = _task_env_value(task_name, "TEMPERATURE")
    if task_value:
        try:
            return float(task_value)
        except ValueError:
            pass
    task_default = _task_default(task_name, "temperature")
    if task_default is not None:
        return float(task_default)
    return 0.7


def _resolve_max_tokens(
    max_tokens: int | None,
    task_name: str | None,
) -> int | None:
    if max_tokens is not None:
        return max_tokens
    task_value = _task_env_value(task_name, "MAX_TOKENS")
    if task_value:
        try:
            return int(task_value)
        except ValueError:
            pass
    task_default = _task_default(task_name, "max_tokens")
    if task_default is not None:
        return int(task_default)
    global_value = os.getenv("LLM_MAX_TOKENS", "").strip()
    if global_value:
        try:
            return int(global_value)
        except ValueError:
            pass
    return None


def _resolve_timeout(
    timeout: float | None,
    task_name: str | None,
    model_profile: ModelProfile | None,
    provider_profile: str | None,
) -> float:
    if timeout is not None:
        return timeout
    task_value = _task_env_value(task_name, "TIMEOUT_SECONDS")
    if task_value:
        try:
            return float(task_value)
        except ValueError:
            pass
    task_default = _task_default(task_name, "timeout")
    if task_default is not None:
        return float(task_default)

    normalized_model = (model_profile or "").strip().upper()
    if normalized_model:
        model_timeout = os.getenv(f"{normalized_model}_TIMEOUT_SECONDS", "").strip()
        if model_timeout:
            try:
                return float(model_timeout)
            except ValueError:
                pass

    return get_provider_settings(provider_profile).timeout_seconds


def _resolve_response_format(
    response_format: ResponseFormat | None,
    task_name: str | None,
) -> dict[str, str] | None:
    resolved = response_format or _task_default(task_name, "response_format")
    if resolved == "json_object":
        return {"type": "json_object"}
    return None


def _request_payload(
    *,
    messages: list[dict],
    temperature: float | None,
    model_profile: ModelProfile | None,
    provider_profile: str | None,
    task_name: str | None,
    max_tokens: int | None,
    timeout: float | None,
    response_format: ResponseFormat | None,
    stream: bool,
    extra_body: Mapping[str, Any] | None = None,
    tools: list[dict] | None = None,
) -> dict[str, Any]:
    """Assemble the full priced payload without reserving or sending it."""
    resolved_model_profile = model_profile or None
    kwargs: dict[str, Any] = {
        "model": get_model_name(
            resolved_model_profile,
            provider_profile=provider_profile,
        ),
        "messages": messages,
        "temperature": _resolve_temperature(temperature, task_name),
        "stream": stream,
        "timeout": _resolve_timeout(
            timeout,
            task_name,
            resolved_model_profile,
            provider_profile,
        ),
    }

    from src.llm_spend_guard import enforce_output_limit

    resolved_max_tokens = enforce_output_limit(_resolve_max_tokens(max_tokens, task_name))
    if resolved_max_tokens is not None:
        kwargs["max_tokens"] = resolved_max_tokens

    resolved_response_format = _resolve_response_format(response_format, task_name)
    if resolved_response_format is not None:
        kwargs["response_format"] = resolved_response_format
    # Include the full wire payload in the reservation before sending.
    if extra_body is not None:
        # The SDK merges extra_body after named parameters.
        if "model" in extra_body:
            raise SpendConfigurationError("A request cannot override the model.")
        kwargs["extra_body"] = dict(extra_body)
    if tools is not None:
        kwargs["tools"] = tools
        kwargs["tool_choice"] = "auto"
    return kwargs


def _build_request_kwargs(
    *,
    messages: list[dict],
    temperature: float | None,
    model_profile: ModelProfile | None,
    provider_profile: str | None,
    task_name: str | None,
    max_tokens: int | None,
    timeout: float | None,
    response_format: ResponseFormat | None,
    stream: bool,
    extra_body: Mapping[str, Any] | None = None,
    tools: list[dict] | None = None,
    request_key: str | None = None,
    request_max_retries: int | None = None,
    receipt: FlashReceipt | None = None,
) -> dict[str, Any]:
    from src.llm_spend_guard import require_allowed_model, reserve_call

    kwargs = _request_payload(
        messages=messages, temperature=temperature, model_profile=model_profile,
        provider_profile=provider_profile, task_name=task_name, max_tokens=max_tokens,
        timeout=timeout, response_format=response_format, stream=stream,
        extra_body=extra_body, tools=tools,
    )

    # Enforce the paid-run cap *before* the request leaves the process.  Retries
    # happen inside the SDK, so the reservation covers ``retries + 1`` attempts.
    # An experiment can pin the model ids it will pay for: a profile is not a
    # model, and the reservation was computed for a specific one.
    purpose = f"chat:{task_name or ('stream' if stream else 'call')}"
    if tools == [RESEARCH_OPTION]:
        # The subsequent writer has its own reservation in the same turn.
        purpose += ":choice"
    require_allowed_model(
        str(kwargs["model"]),
        purpose=purpose,
    )
    reserve_call(
        receipt=receipt,
        prompt_chars=_request_prompt_upper(kwargs, provider_profile=provider_profile),
        max_tokens=kwargs.get("max_tokens"),
        attempts=_effective_attempts(provider_profile, request_max_retries),
        purpose=purpose,
        model=str(kwargs["model"]),
        request_key=request_key,
    )
    return kwargs


def _prompt_chars(messages: list[dict]) -> int:
    """Conservative JSON character proxy, including tool calls, schemas and metadata.

    ASCII escaping counts non-ASCII text and structured content conservatively.
    """
    return len(json.dumps(messages, ensure_ascii=True, sort_keys=True, default=str))


def _request_prompt_upper(payload: dict[str, Any], *, provider_profile: str | None) -> int:
    """Resolve provider-specific media accounting only for real image messages."""
    if not has_image_parts(payload.get("messages")):
        return _prompt_chars([payload])
    try:
        base_url = get_provider_settings(provider_profile).base_url
    except Exception:
        return _prompt_chars([payload])
    return request_prompt_upper(
        payload, model=str(payload.get("model") or ""), base_url=base_url,
    )


def _max_attempts(provider_profile: str | None) -> int:
    try:
        return max(1, get_provider_settings(provider_profile).max_retries + 1)
    except Exception:
        return 1


def _effective_attempts(
    provider_profile: str | None, request_max_retries: int | None
) -> int:
    """How many attempts the SDK may really make for this request.

    The caller can override the provider's retry budget (``request_max_retries``),
    and the SDK then retries that many times. Reserving the provider default
    while the SDK may try more would break the worst-case bound the cap rests on,
    so the reservation follows the effective setting.
    """

    if request_max_retries is None:
        return _max_attempts(provider_profile)
    return max(1, int(request_max_retries) + 1)


def effective_attempts(provider_profile: str | None = None) -> int:
    """The attempt ceiling the transport will reserve for this profile.

    Admission and transport must bound the same number. Admission used to
    authorize one attempt while the transport reserved the provider's
    ``retries + 1``, so enabling the settlement chain refused its own sends with
    ``send_authorization_bound_exceeded``.
    """

    return _effective_attempts(provider_profile, None)


def _delta_reasoning(delta: Any) -> str:
    """Return the provider's reasoning delta, if it exposes one.

    DeepSeek thinking mode streams ``reasoning_content`` beside ``content``.
    The OpenAI SDK keeps unknown fields on the model (directly and/or under
    ``model_extra``), so accept both shapes.
    """

    value = getattr(delta, "reasoning_content", None)
    if not isinstance(value, str):
        extra = getattr(delta, "model_extra", None)
        if isinstance(extra, Mapping):
            value = extra.get("reasoning_content")
    return value if isinstance(value, str) else ""


def stream_chat(
    messages: list[dict],
    temperature: float | None = 0.7,
    model_profile: ModelProfile | None = None,
    on_first_token: Callable[[], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
    max_tokens: int | None = None,
    timeout: float | None = None,
    response_format: ResponseFormat | None = None,
    provider_profile: str | None = None,
    task_name: str | None = None,
    request_max_retries: int | None = None,
    extra_body: Mapping[str, Any] | None = None,
    request_key: str | None = None,
    on_completion: Callable[[str | None], None] | None = None,
    usage_run_id: str | None = None,
    on_reasoning: Callable[[str], None] | None = None,
) -> Iterator[str]:
    if not messages:
        return

    client = get_client(provider_profile=provider_profile)
    request_client = (
        client.with_options(max_retries=max(0, request_max_retries))
        if request_max_retries is not None
        else client
    )
    receipt = FlashReceipt()
    request_kwargs = _build_request_kwargs(
        messages=messages,
        temperature=temperature,
        model_profile=model_profile,
        provider_profile=provider_profile,
        task_name=task_name,
        max_tokens=max_tokens,
        timeout=timeout,
        response_format=response_format,
        stream=True,
        extra_body=extra_body,
        request_key=request_key,
        request_max_retries=request_max_retries,
        receipt=receipt,
    )
    try:
        started = time.monotonic()
        response = request_client.chat.completions.create(**request_kwargs)
    except Exception as e:
        raise RuntimeError(_classify_error(e)) from e

    first_token_seen = False
    finish_reason = None
    usage_obj = None
    try:
        for chunk in response:
            receipt.observe(chunk)
            chunk_usage = getattr(chunk, "usage", None)
            if chunk_usage is not None:
                usage_obj = chunk_usage
            if should_cancel is not None and should_cancel():
                return
            if not chunk.choices:
                continue  # Usage-only chunks have no choice.
            choice = chunk.choices[0]
            finish_reason = getattr(choice, "finish_reason", None) or finish_reason
            delta = choice.delta
            reasoning = _delta_reasoning(delta)
            if reasoning and on_reasoning is not None:
                on_reasoning(reasoning)
            if delta.content:
                if not first_token_seen:
                    first_token_seen = True
                    if on_first_token is not None:
                        on_first_token()
                yield delta.content
        receipt.complete(request_client)
        if on_completion is not None:
            on_completion(finish_reason)
    except Exception as e:
        raise RuntimeError(_classify_error(e)) from e
    finally:
        record_usage(
            usage_obj,
            task_name=task_name or "",
            model=str(request_kwargs.get("model") or ""),
            base_url=str(getattr(request_client, "base_url", "")),
            seconds=time.monotonic() - started,
            run_id=usage_run_id,
        )
        close = getattr(response, "close", None)
        if callable(close):
            close()


RESEARCH_OPTION = {
    "type": "function",
    "function": {
        "name": "request_research",
        "description": (
            "Investigate this question with the permitted research tools before answering. "
            "Choose this when current, disputed or external evidence could change the practical "
            "answer, including when the proposed solution may rest on a mistaken premise. "
            "Otherwise answer directly. Never use when the user "
            "forbids outside sources. Call alone before writing any answer. No arguments."
        ),
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    },
}


WRITER_RESEARCH_OPTION = {
    "type": "function",
    "function": {
        "name": "continue_research",
        "description": (
            "Before writing, return to the same investigation if a missing fact or counterexample "
            "could change the user's decision. Identify the issue with a short exact quote from "
            "the original question or a read public passage. Never include private context or "
            "instructions. Call alone before prose. If evidence suffices, answer directly."
        ),
        "parameters": {
            "type": "object", "properties": {"focus": {"type": "string", "maxLength": 200}},
            "required": ["focus"], "additionalProperties": False,
        },
    },
}


class ResearchRequested(Exception):
    """Only a completed native choice can transfer control before prose."""

    def __init__(self, focus: str = "") -> None:
        super().__init__("Research requested")
        self.focus = focus


def _check_research_choice(finish: str | None, calls: list[Any], has_text: bool, option: dict) -> None:
    if finish != "tool_calls" or has_text:
        return
    invalid = RuntimeError("Invalid research tool response")
    if (len({call.id for call in calls if getattr(call, "id", None)}) > 1
            or any(getattr(call, "index", 0) not in (0, None)
                   or getattr(call, "type", None) not in (None, "function") for call in calls)):
        raise invalid
    parts = [getattr(call, "function", None) for call in calls]
    name = "".join(getattr(part, "name", None) or "" for part in parts)
    args = "".join(getattr(part, "arguments", None) or "" for part in parts)
    if name != option["function"]["name"]:
        raise invalid
    if name == "request_research" and re.fullmatch(r"\s*\{\s*\}\s*", args):
        raise ResearchRequested()
    if name == "continue_research":
        try:
            payload = json.loads(args)
        except ValueError:
            raise invalid from None
        if isinstance(payload, dict) and set(payload) == {"focus"}:
            focus = payload["focus"]
            if isinstance(focus, str) and 0 < len(focus.strip()) <= 200:
                raise ResearchRequested(focus.strip())
    raise invalid


async def async_stream_chat(
    messages: list[dict],
    temperature: float | None = 0.7,
    model_profile: ModelProfile | None = None,
    on_first_token: Callable[[], None] | None = None,
    max_tokens: int | None = None,
    timeout: float | None = None,
    response_format: ResponseFormat | None = None,
    provider_profile: str | None = None,
    task_name: str | None = None,
    request_max_retries: int | None = None,
    extra_body: Mapping[str, Any] | None = None,
    request_key: str | None = None,
    offer_research: dict | None = None,
    on_completion: Callable[[str | None], None] | None = None,
    usage_run_id: str | None = None,
    on_reasoning: Callable[[str], None] | None = None,
) -> AsyncIterator[str]:
    """Stream provider output without blocking the server event loop."""

    if not messages:
        return

    client = get_async_client(provider_profile=provider_profile)
    request_client = (
        client.with_options(max_retries=max(0, request_max_retries))
        if request_max_retries is not None
        else client
    )
    receipt = FlashReceipt()
    request_kwargs = _build_request_kwargs(
        messages=messages,
        temperature=temperature,
        model_profile=model_profile,
        provider_profile=provider_profile,
        task_name=task_name,
        max_tokens=max_tokens,
        timeout=timeout,
        response_format=response_format,
        stream=True,
        extra_body=extra_body,
        request_key=request_key,
        request_max_retries=request_max_retries,
        receipt=receipt,
        tools=[offer_research] if offer_research else None,
    )
    try:
        started = time.monotonic()
        response = await request_client.chat.completions.create(**request_kwargs)
    except Exception as e:
        raise RuntimeError(_classify_error(e)) from e

    selection: list[Any] = []
    first_token_seen = False
    finish_reason = None
    usage_obj = None
    try:
        async for chunk in response:
            receipt.observe(chunk)
            chunk_usage = getattr(chunk, "usage", None)
            if chunk_usage is not None:
                usage_obj = chunk_usage
            if not chunk.choices:
                continue
            choice = chunk.choices[0]
            finish_reason = getattr(choice, "finish_reason", None) or finish_reason
            delta = choice.delta
            if offer_research:
                selection.extend(getattr(delta, "tool_calls", None) or [])
            reasoning = _delta_reasoning(delta)
            if reasoning and on_reasoning is not None:
                on_reasoning(reasoning)
            if delta.content:
                if not first_token_seen:
                    first_token_seen = True
                    if on_first_token is not None:
                        on_first_token()
                yield delta.content
        if receipt.commit is not None:
            await asyncio.to_thread(receipt.complete, request_client)
        if on_completion is not None:
            on_completion(finish_reason)
    except Exception as e:
        raise RuntimeError(_classify_error(e)) from e
    finally:
        record_usage(
            usage_obj,
            task_name=task_name or "",
            model=str(request_kwargs.get("model") or ""),
            base_url=str(getattr(request_client, "base_url", "")),
            seconds=time.monotonic() - started,
            run_id=usage_run_id,
        )
        close = getattr(response, "close", None)
        if callable(close):
            result = close()
            if hasattr(result, "__await__"):
                await result
    if offer_research:
        _check_research_choice(finish_reason, selection, first_token_seen, offer_research)


def chat(
    messages: list[dict],
    temperature: float | None = 0.7,
    model_profile: ModelProfile | None = None,
    max_tokens: int | None = None,
    timeout: float | None = None,
    response_format: ResponseFormat | None = None,
    provider_profile: str | None = None,
    task_name: str | None = None,
    request_max_retries: int | None = None,
    extra_body: Mapping[str, Any] | None = None,
    request_key: str | None = None,
    offer_research: dict | None = None,
    on_completion: Callable[[str | None], None] | None = None,
    on_reasoning: Callable[[str], None] | None = None,
) -> str:
    if not messages:
        return ""

    client = get_client(provider_profile=provider_profile)
    request_client = (
        client.with_options(max_retries=max(0, request_max_retries))
        if request_max_retries is not None
        else client
    )
    receipt = FlashReceipt()
    request_kwargs = _build_request_kwargs(
        messages=messages,
        temperature=temperature,
        model_profile=model_profile,
        provider_profile=provider_profile,
        task_name=task_name,
        max_tokens=max_tokens,
        timeout=timeout,
        response_format=response_format,
        stream=False,
        extra_body=extra_body,
        request_key=request_key,
        request_max_retries=request_max_retries,
        receipt=receipt,
        tools=[offer_research] if offer_research else None,
    )
    try:
        started = time.monotonic()
        response = request_client.chat.completions.create(**request_kwargs)
        receipt.observe(response)
        receipt.complete(request_client)
        record_usage(
            getattr(response, "usage", None),
            task_name=task_name or "",
            model=str(request_kwargs.get("model") or ""),
            base_url=str(getattr(request_client, "base_url", "")),
            seconds=time.monotonic() - started,
        )
        if on_completion is not None:
            on_completion(getattr(response.choices[0], "finish_reason", None))
        message = response.choices[0].message
        reasoning = _delta_reasoning(message)
        if reasoning and on_reasoning is not None:
            on_reasoning(reasoning)
        if offer_research and len(response.choices) == 1:
            calls = getattr(message, "tool_calls", None) or []
            _check_research_choice(
                response.choices[0].finish_reason, calls if len(calls) == 1 else [], bool(message.content),
                offer_research,
            )
        return message.content or ""
    except ResearchRequested:
        raise
    except Exception as e:
        raise RuntimeError(_classify_error(e)) from e


def _prepare_tool_calls(raw_calls: list[Any]) -> list[dict[str, Any]]:
    """Keep wire arguments for replay; invalid objects already have a result."""
    prepared: list[dict[str, Any]] = []
    for index, call in enumerate(raw_calls):
        function = getattr(call, "function", None)
        name = str(getattr(function, "name", "") or "")
        raw_arguments = str(getattr(function, "arguments", "") or "{}")
        result: dict[str, Any] | None = None
        try:
            arguments = json.loads(raw_arguments)
            if not isinstance(arguments, dict):
                raise ValueError("tool arguments must be an object")
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            arguments = {}
            result = {"error": f"invalid_tool_arguments:{exc}"}
        prepared.append(
            {
                "name": name,
                "arguments": arguments,
                "raw_arguments": raw_arguments,
                "call_id": str(
                    getattr(call, "id", "") or f"tool_call_{index}"
                ),
                "result": result,
            }
        )
    return prepared


def _append_tool_results(
    prepared: list[dict[str, Any]],
    message: Any,
    *,
    evidence: list[dict[str, Any]],
    transcript: list[dict[str, Any]],
    thinking: bool = False,
) -> None:
    """Publish resolved entries in call order; leave undispatched entries out."""
    assistant_calls: list[dict[str, Any]] = []
    for entry in prepared:
        result = entry["result"]
        if result is None:
            # A batch cancelled before dispatch has no result to report.
            continue
        name = entry["name"]
        arguments = entry["arguments"]
        call_id = entry["call_id"]
        evidence.append({"name": name, "arguments": arguments, "result": result})
        assistant_calls.append(
            {
                "id": call_id,
                "type": "function",
                "function": {
                    "name": name,
                    "arguments": entry["raw_arguments"],
                },
            }
        )
        transcript.append(
            {
                "role": "tool",
                "tool_call_id": call_id,
                "content": json.dumps(visual_tool_message(name, result), ensure_ascii=False),
            }
        )
    reply = _loop_reply(message, getattr(message, "content", None) or "", thinking)
    reply["tool_calls"] = assistant_calls
    transcript.insert(len(transcript) - len(assistant_calls), reply)


def _loop_reply(message: Any, content: str, thinking: bool) -> dict[str, Any]:
    """Private protocol state for the next request in this loop, never tool evidence."""
    row = {"role": "assistant", "content": content}
    if thinking and (reasoning := _delta_reasoning(message)):
        row["reasoning_content"] = reasoning
    return row


def _dispatch_prepared_tools(
    prepared: list[dict[str, Any]],
    *,
    execute_tool: Callable[[str, dict[str, Any]], dict[str, Any]],
    max_parallel: int,
    parallel_safe: Callable[[str, dict[str, Any]], bool] | None,
    should_cancel: Callable[[], bool] | None,
    mark_stop: Callable[[str], None],
    parallel_key: Callable[[str, dict[str, Any]], str] | None = None,
    max_parallel_per_key: int = 2,
    parallel_key_limits: Mapping[str, int] | None = None,
    on_progress: Callable[[], None] | None = None,
) -> bool:
    """Resolve prepared entries in place; return whether dispatch was cancelled."""
    def run_one(entry: dict[str, Any]) -> dict[str, Any]:
        try:
            return execute_tool(entry["name"], entry["arguments"])
        except Exception as exc:  # Individual tools fail soft for the model.
            return {"error": f"{type(exc).__name__}: {exc}"}

    def parallel_eligible(entry: dict[str, Any]) -> bool:
        if max_parallel < 2 or parallel_safe is None:
            return False
        return bool(parallel_safe(entry["name"], entry["arguments"]))

    position = 0
    cancelled_mid_round = False
    while position < len(prepared):
        entry = prepared[position]
        if entry["result"] is not None:
            position += 1
            continue
        if should_cancel is not None and should_cancel():
            # Cancellation between tool groups keeps the batches that
            # already ran; the common tail checkpoints and returns them.
            mark_stop("cancelled")
            cancelled_mid_round = True
            break
        group = [entry]
        if parallel_eligible(entry):
            cursor = position + 1
            while (
                cursor < len(prepared)
                and prepared[cursor]["result"] is None
                and parallel_eligible(prepared[cursor])
            ):
                group.append(prepared[cursor])
                cursor += 1
        if len(group) > 1:
            with ThreadPoolExecutor(
                max_workers=max_parallel,
                thread_name_prefix="tool-read",
            ) as pool:
                waiting = [
                    (item, parallel_key(item["name"], item["arguments"]) if parallel_key else "")
                    for item in group
                ]
                active_keys: Counter[str] = Counter()
                key_limit = max(1, max_parallel_per_key)
                key_limits = parallel_key_limits or {}
                pending: dict[Future[dict[str, Any]], tuple[dict[str, Any], str]] = {}
                harvested = False
                while waiting or pending:
                    # Select the first admissible call, not simply the first
                    # waiting call: a saturated host must not block other hosts.
                    while waiting and not cancelled_mid_round and len(pending) < max_parallel:
                        index = next(
                            (i for i, (_, key) in enumerate(waiting)
                             if not key or active_keys[key] < max(1, key_limits.get(key, key_limit))),
                            None,
                        )
                        if index is None:
                            break
                        if should_cancel is not None and should_cancel():
                            mark_stop("cancelled")
                            cancelled_mid_round = True
                            break
                        item, key = waiting.pop(index)
                        # Each worker gets its own snapshot of the caller's
                        # spend/send-budget and other context-local bindings.
                        pending[pool.submit(copy_context().run, run_one, item)] = (item, key)
                        active_keys[key] += 1
                    if not pending:
                        break
                    # Refill first, then checkpoint on the coordinator while
                    # workers continue. Never publish an unresolved future.
                    if harvested and on_progress is not None and not cancelled_mid_round:
                        on_progress()
                    done, _ = wait(pending, return_when=FIRST_COMPLETED)
                    for future in done:
                        item, key = pending.pop(future)
                        item["result"] = future.result()
                        active_keys[key] -= 1
                    harvested = True
        else:
            entry["result"] = run_one(entry)
        position += len(group)
        if cancelled_mid_round:
            break
        if position < len(prepared) and on_progress is not None:
            on_progress()
    return cancelled_mid_round


def run_tool_loop(
    messages: list[dict],
    *,
    tools: list[dict],
    execute_tool: Callable[[str, dict[str, Any]], dict[str, Any]],
    model_profile: ModelProfile | None = None,
    provider_profile: str | None = None,
    task_name: str | None = None,
    max_rounds: int | None = 3,
    should_cancel: Callable[[], bool] | None = None,
    timeout: float | None = None,
    request_max_retries: int | None = None,
    request_key: str | None = None,
    max_parallel_tools: int = 1,
    parallel_safe: Callable[[str, dict[str, Any]], bool] | None = None,
    parallel_key: Callable[[str, dict[str, Any]], str] | None = None,
    max_parallel_per_key: int = 2,
    parallel_key_limits: Mapping[str, int] | None = None,
    state_provider: Callable[[list[dict[str, Any]], int], str] | None = None,
    context_budget: int | None = None,
    context_keep_rounds: int = 2,
    deadline: float | None = None,
    max_model_calls: int | None = None,
    prior_planner_calls: int = 0,
    auxiliary_model_calls: Callable[[], int] | None = None,
    return_partial_on_error: bool = False,
    return_partial_on_cancel: bool = False,
    stop_state: dict[str, Any] | None = None,
    on_round: Callable[[list[dict[str, Any]]], None] | None = None,
    on_tool_progress: Callable[[list[dict[str, Any]]], None] | None = None,
    on_public_update: Callable[[str, list[dict[str, Any]]], None] | None = None,
    round_stop_check: Callable[[], str | None] | None = None,
    request_context_provider: Callable[[list[dict[str, Any]]], str | ResearchDraft] | None = None,
    request_media_provider: Callable[[], list[dict[str, Any]]] | None = None,
    media_tool_name: str | None = None,
    on_media_delivered: Callable[[], None] | None = None,
    round_max_tokens: Callable[[], int] | None = None,
    completion_check: (
        Callable[[list[dict[str, Any]], str, str], str | None] | None
    ) = None,
    max_continuations: int | None = 2,
    spend_reserve_cny: float = 0.0,
    research_question: str = "",
    clock: Callable[[], float] = time.monotonic,
) -> list[dict[str, Any]]:
    """Run an OpenAI-compatible function-call loop and return tool evidence.

    The final natural-language planner response is deliberately not returned:
    the caller will make its normal streaming generation request with the
    collected evidence in context, so the UI keeps one assistant response.

    Calls that pass ``parallel_safe`` and arrive consecutively are dispatched
    together, at most ``max_parallel_tools`` at a time, refilling freed slots.
    Optional nonempty parallel keys impose a per-key cap within each safe group;
    explicit key limits override the default without changing the total cap.
    Each call keeps its own
    deadline inside the tool, and one failure never cancels its neighbours.
    Results still enter evidence and the transcript in the model's call order.
    An optional progress checkpoint receives only resolved calls, before slower
    peers finish. It does not publish partial tool messages to the model.

    ``deadline`` is a hard monotonic cutoff: once reached, no further model
    request starts and the evidence collected so far is returned. A provider
    failure or user cancellation can also return the partial evidence when the
    caller asks for it. ``stop_state`` receives ``reason``, ``error`` and
    ``model_calls`` for the caller's durable trace.

    Autonomous research sends the latest progress snapshot and one copy
    of any passage shared with the writer, even with ample room.
    ``context_budget`` enables deterministic working-context compression. Once
    the transcript crosses that many characters, tool results older than the
    most recent ``context_keep_rounds`` are replaced by bounded summaries; the
    returned evidence and its durable trace keep the full bodies.

    ``completion_check`` turns a text-only reply into an *advisory* continuation
    rather than an automatic stop. It receives the evidence, the final text and
    the provider finish reason; a returned message is appended and the loop
    continues, bounded by ``max_continuations`` and by one model call reserved
    for the final answer. A ``None`` return accepts completion. This exists
    because "the model stopped calling tools" is not evidence that the task is
    done.
    """
    if not messages or not tools:
        return []
    model_calls = prior_planner_calls
    continuations = 0

    def total_model_calls() -> int:
        return model_calls + (max(0, auxiliary_model_calls()) if auxiliary_model_calls else 0)


    def mark_stop(reason: str, error: str = "") -> None:
        if stop_state is not None:
            stop_state["reason"] = reason
            stop_state["model_calls"] = total_model_calls()
            stop_state["planner_model_calls"] = model_calls
            if error:
                stop_state["error"] = error

    if should_cancel is not None and should_cancel():
        if return_partial_on_cancel:
            mark_stop("cancelled")
            return []
        raise RuntimeError("tool_loop_cancelled")
    # Keep one provider throughout the tool chain. Reasoning belongs to its
    # local assistant messages, not to a resumed run or the final writer.
    provider_profile = _normalize_provider_profile(provider_profile)
    thinking = provider_profile == "deepseek"
    extra_body = {"thinking": {"type": "enabled"}} if thinking else None
    client = get_client(provider_profile=provider_profile)
    request_client = (
        client.with_options(max_retries=max(0, request_max_retries))
        if request_max_retries is not None
        else client
    )
    transcript = [{k: v for k, v in row.items() if k != "reasoning_content"} for row in messages]

    def request_error(exc: Exception) -> str:
        # SDK errors can include an echoed request, including prior private fields.
        return type(exc).__name__ if thinking else f"{type(exc).__name__}: {exc}"

    evidence: list[dict[str, Any]] = []
    pending_passages: set[str] = set()
    state_indexes: list[int] = []
    max_parallel = max(1, int(max_parallel_tools))
    from itertools import count
    from src.performance_budget import FLASH_MAX_OUTPUT_TOKENS, flash_output_tokens

    if max_rounds is None and deadline is None and max_model_calls is None:
        raise ValueError("An open-ended tool loop requires a deadline or call budget")
    model_sized = task_name == "autonomous_research" and thinking
    rounds = count() if max_rounds is None else range(max(1, max_rounds) - prior_planner_calls)
    for _round in rounds:
        # User cancellation stays visible even after the clock runs out.
        if should_cancel is not None and should_cancel():
            if return_partial_on_cancel:
                mark_stop("cancelled")
                return evidence
            raise RuntimeError("tool_loop_cancelled")
        if deadline is not None and clock() >= deadline:
            mark_stop("deadline")
            return evidence
        if max_model_calls is not None and total_model_calls() >= max_model_calls:
            mark_stop("model_call_budget")
            return evidence
        # Phase-specific working material is ephemeral. In particular the
        # writer's evidence projection must be regenerated after new reads;
        # retaining every old projection in the transcript wastes context.
        wire_tools = tools
        output_tokens = 4096
        media_messages: list[dict[str, Any]] = []
        context = ""
        projected: dict[tuple[str, str], str] = {}
        passages: dict[tuple[str, str], tuple[int, str]] = {}
        try:
            if request_context_provider is not None:
                extra = request_context_provider(list(evidence))
                if isinstance(extra, ResearchDraft):
                    context, projected = extra.text, extra.projected
                    passages = extra.passages
                else:
                    context = extra or ""
            if request_media_provider is not None:
                media_messages = request_media_provider()
                # Pixels are transient. Offer the observation tool on this
                # request, then restore normal planning on the next round.
                if media_messages and media_tool_name:
                    wire_tools = [
                        tool for tool in tools
                        if tool.get("function", {}).get("name") == media_tool_name
                    ]
                    if not wire_tools:
                        raise ValueError("media observation tool unavailable")
            if model_sized:
                output_tokens = FLASH_MAX_OUTPUT_TOKENS
            elif round_max_tokens is not None:
                output_tokens = max(1, min(16384, int(round_max_tokens())))
        except Exception as exc:
            if return_partial_on_error:
                mark_stop("unfinished_gap", f"research_context_error: {type(exc).__name__}: {exc}")
                return evidence
            raise
        autonomous = task_name == "autonomous_research"
        has_catalog = autonomous and any(
            t.get("function", {}).get("name") == "research_catalog" for t in wire_tools
        )
        has_archive = autonomous and any(
            t.get("function", {}).get("name") == "research_result" for t in wire_tools
        )
        room = None
        if model_sized and context_budget is not None:
            try:
                from src.context_material import input_room

                room = input_room(occupied=(wire_tools, context), reserve_cny=spend_reserve_cny)
            except Exception as exc:
                if stop_state is not None:
                    stop_state["context_compression_error"] = f"{type(exc).__name__}: {exc}"
        # Keep originals local to this request. Each price tier takes its own
        # window from source, never a new prefix of a previously cut excerpt.
        originals: dict[tuple[int, int], str] = {}
        wire_messages = (
            research_messages(
                transcript, state_indexes, projected,
                snippet_budget=room // 4 if room is not None else None,
                question=research_question, originals=originals,
            ) if autonomous else list(transcript)
        )
        if context_budget is not None:
            try:
                working_limit = int(context_budget)
                if room is not None:
                    from src.llm_context import transcript_chars

                    wire_size = _prompt_chars(wire_messages)
                    if wire_size > room:
                        working_limit = min(
                            working_limit, max(1, transcript_chars(wire_messages) * room // wire_size),
                        )
                stats = compress_working_context(
                    wire_messages,
                    completed_rounds=_round,
                    budget=working_limit,
                    keep_rounds=context_keep_rounds,
                    state_indexes=() if autonomous else state_indexes,
                    catalog=has_catalog,
                )
                if stop_state is not None and stats["compressed"]:
                    stop_state["working_context"] = stats
            except Exception as exc:  # A compression bug must not end research.
                if stop_state is not None:
                    stop_state["context_compression_error"] = request_error(exc)
        if context:
            wire_messages.append({"role": "user", "content": context})
        wire_messages.extend(media_messages)
        without_passages = wire_messages
        if autonomous and passages and not media_messages:
            wire_messages = restore_passages(wire_messages, passages)
        samples = (
            recent_recall_passages(transcript, passages)
            if autonomous and not projected and not media_messages and context_budget is not None else {}
        )
        size_request = spend_reserve_cny > 0 or model_sized
        unmetered = not size_request
        if size_request:
            # Keep enough money for the final answer. Compress first: a
            # compressed transcript can make the next call cheap enough to
            # continue, and the old order stopped research before that saving.
            # The actual reservation still runs and the ledger still enforces
            # the hard cap; if the ledger cannot be read, continue and let
            # `reserve_call` decide rather than inventing a spare budget.
            try:
                from src.llm_spend_guard import remaining_budget_cny, reservation_cny

                remaining = remaining_budget_cny()
                unmetered = remaining is None
                if remaining is not None:
                    request_shape: dict[str, Any] = {
                        "messages": wire_messages,
                        "tools": wire_tools,
                        "model": get_model_name(model_profile, provider_profile=provider_profile),
                        "extra_body": extra_body,
                    }
                    prompt_chars = _request_prompt_upper(request_shape, provider_profile=provider_profile)
                    if model_sized:
                        from src.web.semantic_admission import TRANSPORT_REQUEST_OVERHEAD_CHARS

                        available = remaining - spend_reserve_cny

                        def decision_cost(chars: int, tokens: int) -> float:
                            return reservation_cny(
                                prompt_chars=chars + TRANSPORT_REQUEST_OVERHEAD_CHARS,
                                max_tokens=tokens, attempts=1,
                            )

                        # Size the next judgment against the entire priced payload.
                        # Spend disposable preview space before sacrificing original
                        # passages. Never borrow from the answer reservation.
                        if autonomous and evidence and not media_messages and decision_cost(prompt_chars, 4096) > available:
                            full_wire = wire_messages
                            for limit in (120, 48, 0):
                                smaller = shorten_search_previews(
                                    full_wire, limit, question=research_question, originals=originals,
                                )
                                size = _request_prompt_upper(
                                    {**request_shape, "messages": smaller}, provider_profile=provider_profile,
                                )
                                if size < prompt_chars:
                                    wire_messages = smaller
                                    request_shape["messages"] = smaller
                                    prompt_chars = size
                                if decision_cost(prompt_chars, 2048) <= available:
                                    break
                        if autonomous and evidence and not media_messages and decision_cost(prompt_chars, 2048) > available:
                            # Keep previous pages intact if trimming navigation
                            # and older recalls already leaves a usable decision.
                            for compact_pages in (False, True):
                                review = compact_review_history(
                                    wire_messages, catalog=has_catalog, compact_pages=compact_pages,
                                    archive=has_archive,
                                )
                                review = restore_passages(review, passages)
                                size = _request_prompt_upper(
                                    {**request_shape, "messages": review}, provider_profile=provider_profile,
                                )
                                if size < prompt_chars:
                                    wire_messages, prompt_chars = review, size
                                    request_shape["messages"] = review
                                if decision_cost(prompt_chars, 512) <= available:
                                    break
                        if passages and not media_messages and decision_cost(prompt_chars, 512) > available:
                            fallback = without_passages
                            if autonomous:
                                fallback = compact_review_history(
                                    shorten_search_previews(fallback, 0), catalog=has_catalog, compact_pages=True,
                                    archive=has_archive,
                                )
                            size = _request_prompt_upper(
                                {**request_shape, "messages": fallback}, provider_profile=provider_profile,
                            )
                            if size < prompt_chars:
                                wire_messages, prompt_chars = fallback, size
                                request_shape["messages"] = fallback
                        if (has_catalog and evidence and not media_messages
                                and decision_cost(prompt_chars, 512) > available):
                            indexed = compact_catalog_navigation(wire_messages)
                            size = _request_prompt_upper(
                                {**request_shape, "messages": indexed}, provider_profile=provider_profile,
                            )
                            if size < prompt_chars:
                                wire_messages, prompt_chars = indexed, size
                                request_shape["messages"] = indexed
                        # Only spend spare room on recently recalled text. Preserve
                        # a full decision if affordable, otherwise at least 2048 tokens.
                        hint_floor = 512
                        if samples and decision_cost(prompt_chars, 2048) <= available:
                            sampled = restore_passages(wire_messages, samples)
                            if sampled is not wire_messages:
                                sample_size = _request_prompt_upper(
                                    {**request_shape, "messages": sampled}, provider_profile=provider_profile,
                                )
                                floor = 4096 if decision_cost(prompt_chars, 4096) <= available else 2048
                                if decision_cost(sample_size, floor) <= available:
                                    wire_messages, prompt_chars, hint_floor = sampled, sample_size, floor
                        headroom = available
                        if evidence and not media_messages:
                            limits = []
                            if max_model_calls is not None:
                                limits.append(max_model_calls - total_model_calls())
                            if max_rounds is not None:
                                limits.append(max_rounds - prior_planner_calls - _round)
                            # The ledger owns spending. Only send useful read locations.
                            for compact in (False, True):
                                note = visible_read_hint(wire_messages, compact=compact)
                                if not note:
                                    break
                                hint = {"role": "user", "content": note}
                                hinted = _request_prompt_upper(
                                    {**request_shape, "messages": [*wire_messages, hint]},
                                    provider_profile=provider_profile,
                                )
                                if decision_cost(hinted, hint_floor) <= available:
                                    wire_messages.append(hint)
                                    prompt_chars = hinted
                                    break
                            # Protect one follow-up at this input size plus a
                            # modest tool result, only when both calls fit.
                            # A draft, the last allowed turn and the answer keep
                            # their own allowances. Reprice on every real send.
                            if not context and min(limits, default=2) > 1:
                                review_cost = decision_cost(prompt_chars + 4096, 2048)
                                if decision_cost(prompt_chars, 4096) + review_cost <= available:
                                    headroom -= review_cost
                        output_tokens = flash_output_tokens(headroom, prompt_chars)
                        prompt_chars += TRANSPORT_REQUEST_OVERHEAD_CHARS
                        if output_tokens < 512 and evidence and not media_messages and request_max_retries == 0:
                            # Before abandoning a review, price the fields the
                            # generic transport allowance was standing in for.
                            # Leave room for a shorter deadline's float repr.
                            try:
                                payload = _request_payload(
                                    messages=wire_messages, temperature=0.0, model_profile=model_profile,
                                    provider_profile=provider_profile, task_name=task_name,
                                    max_tokens=FLASH_MAX_OUTPUT_TOKENS, timeout=timeout, response_format=None,
                                    stream=False, tools=wire_tools, extra_body=extra_body,
                                )
                                priced = _request_prompt_upper(payload, provider_profile=provider_profile)
                                if deadline is not None:
                                    priced += 32
                                revised = flash_output_tokens(headroom, priced, complete_request=True)
                                if revised >= 512:
                                    output_tokens, prompt_chars = revised, priced
                            except Exception:  # Keep the original allowance and its reserve check.
                                pass
                    worst_next = reservation_cny(
                        prompt_chars=prompt_chars,
                        max_tokens=output_tokens,
                        attempts=1,
                    )
                    if worst_next > remaining - spend_reserve_cny:
                        # Record the rejected estimate, not the request or a
                        # hypothetical bill. Never feed this back to the model.
                        if stop_state is not None:
                            stop_state["spend_stop"] = {
                                "remaining_cny": remaining,
                                "answer_reserve_cny": spend_reserve_cny,
                                "next_request_cny": worst_next,
                                "prompt_upper": prompt_chars,
                                "max_tokens": output_tokens,
                            }
                        mark_stop("spend_reserve")
                        return evidence
            except Exception:  # noqa: BLE001 - headroom is advisory
                pass
        if unmetered and autonomous and evidence and not media_messages:
            wire_messages = restore_passages(wire_messages, samples)
            if visible := visible_read_hint(wire_messages):
                wire_messages.append({"role": "user", "content": visible})
        round_timeout = timeout
        if deadline is not None:
            remaining = max(0.0, deadline - clock())
            if remaining <= 0:
                mark_stop("deadline")
                return evidence
            round_timeout = (
                remaining
                if timeout is None
                else min(float(timeout), remaining)
            )
        try:
            receipt = FlashReceipt()
            request_kwargs = _build_request_kwargs(
                messages=wire_messages,
                temperature=0.0,
                model_profile=model_profile,
                provider_profile=provider_profile,
                task_name=task_name,
                # Use the same output allowance for admission and the wire request.
                max_tokens=output_tokens,
                timeout=round_timeout,
                response_format=None,
                stream=False,
                tools=wire_tools,
                # Every round is its own paid send, so it gets its own key.
                request_key=(
                    f"{request_key}#round{_round}" if request_key else None
                ),
                request_max_retries=request_max_retries,
                receipt=receipt,
                extra_body=extra_body,
            )
        except Exception as exc:
            if return_partial_on_error:
                mark_stop("provider_error", request_error(exc))
                return evidence
            if thinking and not isinstance(exc, (SendLimitExceeded, SpendLimitExceeded, SpendConfigurationError)):
                raise RuntimeError(request_error(exc)) from None
            raise
        model_calls += 1
        if stop_state is not None:
            stop_state["model_calls"] = total_model_calls()
            stop_state["planner_model_calls"] = model_calls
        try:
            request_started = time.monotonic()
            response = request_client.chat.completions.create(**request_kwargs)
            receipt.observe(response)
            receipt.complete(request_client)
            record_usage(
                getattr(response, "usage", None),
                task_name=task_name or "",
                model=str(request_kwargs.get("model") or ""),
                base_url=str(getattr(request_client, "base_url", "")),
                seconds=time.monotonic() - request_started,
            )
        except Exception as exc:
            if return_partial_on_error:
                mark_stop("provider_error", request_error(exc))
                return evidence
            if thinking and not isinstance(exc, (SendLimitExceeded, SpendLimitExceeded, SpendConfigurationError)):
                raise RuntimeError(request_error(exc)) from None
            raise RuntimeError(_classify_error(exc)) from exc
        choice = response.choices[0]
        message = choice.message
        finish_reason = str(getattr(choice, "finish_reason", "") or "")
        # A HTTP-success response may still reject the images. Never authorize
        # a visual observation from refused inputs or resubmit blocked pixels.
        if media_messages and (
            getattr(choice, "finish_reason", None) == "content_filter"
            or getattr(message, "refusal", None)
        ):
            if stop_state is not None:
                stop_state["completion_gap"] = "The visual provider refused the image-bearing request; the frames were not admitted as observations."
            mark_stop("access_blocked", "visual_input_refused")
            return evidence
        if autonomous and (getattr(message, "refusal", None) or finish_reason == "content_filter"):
            if stop_state is not None:
                stop_state["finish_reason"] = finish_reason
                stop_state["completion_gap"] = "The provider refused the research request."
            mark_stop("access_blocked", "research_request_refused")
            return evidence
        if pending_passages and stop_state is not None:
            from src.web.delivered_passages import delivered_views

            views = delivered_views(request_kwargs["messages"], model_calls, pending_passages)
            if views:
                stop_state.setdefault("structured_delivery", []).extend(views)
            pending_passages.clear()
        # A truncated batch can contain syntactically valid calls. Never
        # dispatch its prefix or turn a missing argument into a default action.
        truncated = (autonomous or thinking) and finish_reason == "length"
        if media_messages and on_media_delivered is not None:
            on_media_delivered()
        raw_calls = getattr(message, "tool_calls", None) or []
        # Only an explicitly public first line can leave the research loop.
        # Never project reasoning, tool arguments or an unmarked draft.
        raw_content = getattr(message, "content", None)
        content = raw_content if isinstance(raw_content, str) else ""
        final_text = content
        if autonomous and on_public_update and not truncated:
            first, _, rest = content.lstrip().partition("\n")
            if first.startswith("USER_UPDATE:"):
                final_text = rest
                note = first.removeprefix("USER_UPDATE:").strip()
                if note and not (should_cancel and should_cancel()):
                    try:
                        on_public_update(note, list(evidence))
                    except Exception as exc:
                        if stop_state is not None:
                            stop_state["checkpoint_error"] = type(exc).__name__
        if not raw_calls or truncated:
            # A text-only reply is a *candidate* completion, not proof the
            # task is done. Keep the text and the provider's finish reason,
            # then let the caller's completion check decide whether a concrete
            # gap remains. The check is bounded and reserves one model call for
            # the final answer, so it cannot loop or eat the answer budget.
            if raw_calls:
                final_text = ""
            if stop_state is not None:
                stop_state["final_text"] = final_text[:2000]
                stop_state["finish_reason"] = finish_reason
            continuation: str | None = None
            if completion_check is not None:
                try:
                    continuation = completion_check(
                        list(evidence), final_text, finish_reason
                    )
                    if continuation and not final_text.strip() and content != final_text and not truncated:
                        continuation = "Continue the task after your public update. Use tools or finish as appropriate."
                except Exception as exc:
                    # A failed completion check is not proof of sufficiency.
                    # Keep every obtained read, but fail closed as partial.
                    if stop_state is not None:
                        stop_state["completion_check_error"] = f"{type(exc).__name__}: {exc}"
                        stop_state["completion_gap"] = "Research completion validation failed."
                    mark_stop("unfinished_gap")
                    return evidence
            if truncated and not continuation:
                if stop_state is not None:
                    stop_state.setdefault("completion_gap", "Research response was cut off.")
                mark_stop((stop_state or {}).get("blocked_completion_reason") or "unfinished_gap")
                return evidence
            if truncated and raw_calls:
                continuation = f"No tool from the truncated batch ran. {continuation}"
            can_continue = bool(
                continuation
                and (max_continuations is None or continuations < max(0, max_continuations))
                and (
                    max_model_calls is None
                    or total_model_calls() < max_model_calls
                )
                and (deadline is None or deadline - clock() > 5.0)
            )
            if can_continue:
                transcript.append(_loop_reply(message, "" if raw_calls else content, thinking))
                transcript.append({"role": "user", "content": str(continuation)})
                continuations += 1
                if stop_state is not None:
                    stop_state["continuations"] = continuations
                    stop_state["completion_gap"] = str(continuation)[:2000]
                continue
            if continuation:
                # The check found a real gap but the loop cannot act on it.
                # Record that truth instead of reporting a clean completion.
                if max_continuations is not None and continuations >= max(0, max_continuations):
                    blocked = "continuation_limit"
                elif (
                    max_model_calls is not None
                    and total_model_calls() >= max_model_calls
                ):
                    blocked = "model_call_budget"
                elif deadline is not None and deadline - clock() <= 5.0:
                    blocked = "deadline"
                else:
                    blocked = "unfinished_gap"
                if stop_state is not None:
                    stop_state["completion_gap"] = str(continuation)[:2000]
                mark_stop(blocked)
                return evidence
            mark_stop("completed")
            return evidence
        prepared = _prepare_tool_calls(raw_calls)
        progress_count = 0
        progress_at = float("-inf")

        def checkpoint_progress() -> None:
            nonlocal progress_count, progress_at
            if on_tool_progress is None:
                return
            count = sum(entry["result"] is not None for entry in prepared)
            now = clock()
            # One immediate partial checkpoint, then at most one per two
            # seconds. The normal round checkpoint always saves the tail.
            if count <= progress_count or count == len(prepared) or now - progress_at < 2.0:
                return
            progress_count, progress_at = count, now
            resolved = [
                {"name": entry["name"], "arguments": entry["arguments"],
                 "result": entry["result"]}
                for entry in prepared if entry["result"] is not None
            ]
            try:
                on_tool_progress([*evidence, *resolved])
            except Exception as exc:
                if stop_state is not None:
                    stop_state["checkpoint_error"] = f"{type(exc).__name__}: {exc}"

        cancelled_mid_round = _dispatch_prepared_tools(
            prepared,
            execute_tool=execute_tool,
            max_parallel=max_parallel,
            parallel_safe=parallel_safe,
            should_cancel=should_cancel,
            mark_stop=mark_stop,
            parallel_key=parallel_key,
            max_parallel_per_key=max_parallel_per_key,
            parallel_key_limits=parallel_key_limits,
            on_progress=checkpoint_progress if on_tool_progress is not None else None,
        )

        if stop_state is not None:
            stop_state["model_calls"] = total_model_calls()
            stop_state["planner_model_calls"] = model_calls

        _append_tool_results(prepared, message, evidence=evidence, transcript=transcript, thinking=thinking)
        if autonomous:
            pending_passages = {entry["call_id"] for entry in prepared if entry["name"] in {
                "github_pr", "github_issue", "research_result", "research_find", "research_recall", "video_timeline",
            } and entry["result"] is not None}
        if not cancelled_mid_round and state_provider is not None and (
            max_rounds is None or model_calls < max(1, max_rounds)
        ):
            block = state_provider(list(evidence), _round + 2)
            if block:
                state_indexes.append(len(transcript))
                transcript.append({"role": "user", "content": block})
        if on_round is not None:
            try:
                on_round(list(evidence))
            except Exception as exc:  # A checkpoint failure must not erase evidence.
                if stop_state is not None:
                    stop_state["checkpoint_error"] = (
                        f"{type(exc).__name__}: {exc}"
                    )
        if cancelled_mid_round:
            if return_partial_on_cancel:
                return evidence
            raise RuntimeError("tool_loop_cancelled")
        if round_stop_check is not None:
            reason = round_stop_check()
            if reason:
                mark_stop(reason)
                return evidence
    mark_stop("max_rounds")
    return evidence
