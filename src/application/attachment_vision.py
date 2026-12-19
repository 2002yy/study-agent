"""G14-c image description via DeepSeek's hosted vision model.

Contract (PROJECT_STATUS section 12, decisions 6 + acceptance gate 6):
image bytes leave the machine only through this module, only when the
independent attachment_vision_enabled setting is on, and every call is
audited as purpose="image_description". Image descriptions use the same pinned Flash model as chat.
"""

from __future__ import annotations

import base64
import mimetypes
import os
import time
from pathlib import Path
from typing import Any

from src.constants import FLASH_MODEL_ID
from src.llm_spend_guard import SpendConfigurationError, SpendLimitExceeded
from src.llm_usage import record_usage

#: ``deepseek-flash`` (DeepSeek-V4.1-Flash-1017) understands images natively.
#: The old ``deepseek-v4-flash-vision-exp`` id is retired: it is only forwarded
#: to V4.1-Flash, so a run must not depend on it.
DEFAULT_VISION_MODEL = FLASH_MODEL_ID
# Output cap for one image description; also the spend-reservation bound.
_VISION_MAX_TOKENS = 1200

_DESCRIPTION_PROMPT = (
    "请为学习资料索引生成这张图片的中文文字描述：提取图中全部可读文字、"
    "图表结构与关键信息，输出纯文本段落（不要寒暄、不要 markdown 标题）。"
    "描述将用于关键词与向量检索，请保留具体术语。"
)


class VisionDescriptionError(RuntimeError):
    """Raised when the vision API call fails."""


def vision_model_name() -> str:
    configured = os.getenv("DEEPSEEK_MODEL_VISION_NAME", "").strip()
    if configured and configured != DEFAULT_VISION_MODEL:
        raise SpendConfigurationError("Image descriptions require DeepSeek Flash.")
    return DEFAULT_VISION_MODEL


def _data_url(image_path: Path) -> str:
    mime_type = mimetypes.guess_type(str(image_path))[0] or "application/octet-stream"
    payload = base64.b64encode(image_path.read_bytes()).decode("ascii")
    return f"data:{mime_type};base64,{payload}"


def describe_image_with_deepseek(
    image_path: Path, *, request_key: str | None = None
) -> str:
    """Send one image to the vision model and return its text description.

    `request_key` identifies the experiment invocation this call belongs to.
    It must be stable for a retry of the same logical call and distinct for a new
    one: reusing it for a different request is refused by the spend ledger. When
    an experiment budget is enabled and neither this argument nor a bound
    :func:src.llm_spend_guard.spend_identity names the invocation, the call is
    refused before any request is sent.
    """
    from src.llm_client import _classify_error, get_provider_settings

    try:
        client = get_provider_settings("deepseek")
    except RuntimeError as exc:
        raise VisionDescriptionError(f"provider unavailable: {exc}") from exc

    try:
        from openai import OpenAI

        # Vision is a paid call too: reserve it under the same hard cap before
        # any request is sent (image payload charged as a conservative proxy).
        from src.llm_spend_guard import require_allowed_model, reserve_call

        model = vision_model_name()
        require_allowed_model(model, purpose="vision:image_description")
        reserve_call(
            # base64 expands by ~4/3; x2 is a deliberately conservative proxy.
            prompt_chars=len(_DESCRIPTION_PROMPT) + image_path.stat().st_size * 2,
            max_tokens=_VISION_MAX_TOKENS,
            attempts=max(1, client.max_retries + 1),
            purpose="vision:image_description",
            model=model,
            request_key=request_key,
        )

        api = OpenAI(
            api_key=client.api_key,
            base_url=client.base_url,
            timeout=max(client.timeout_seconds, 60.0),
            max_retries=client.max_retries,
        )
        # The multimodal content-block shape is valid on the wire but the
        # openai SDK's TypedDict union cannot infer it cleanly.
        messages: list[dict[str, Any]] = [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": _DESCRIPTION_PROMPT},
                    {
                        "type": "image_url",
                        "image_url": {"url": _data_url(image_path)},
                        "detail": "high",
                    },
                ],
            }
        ]
        started = time.monotonic()
        response = api.chat.completions.create(
            model=model,
            messages=messages,  # type: ignore[arg-type]
            max_tokens=_VISION_MAX_TOKENS,
            extra_body={"thinking": {"type": "disabled"}},
        )
        record_usage(
            getattr(response, "usage", None),
            task_name="image_description",
            model=model,
            base_url=str(getattr(api, "base_url", "")),
            seconds=time.monotonic() - started,
        )
        description = (response.choices[0].message.content or "").strip()
    except (SpendConfigurationError, SpendLimitExceeded):
        # A spend stop (cap reached, model not allowed) is not a provider
        # failure: keep it distinguishable instead of wrapping it.
        raise
    except Exception as exc:  # noqa: BLE001 - normalized into audit trail
        raise VisionDescriptionError(_classify_error(exc)) from exc

    if not description:
        raise VisionDescriptionError("vision model returned an empty description")
    return description
