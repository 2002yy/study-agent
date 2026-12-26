"""Verified native image capability and conservative input-token reservation.

DeepSeek Vision docs (checked 2026-12-16):
https://api-docs.deepseek.com/guides/vision/
The official Flash endpoint bills at most 1024 tokens per image. The
base64 transport bytes are not text tokens. Unknown providers retain the
existing conservative JSON-character proxy.
"""
from __future__ import annotations

import json
import re
from typing import Any

DEEPSEEK_IMAGE_TOKEN_UPPER = 1024
_DEEPSEEK_FLASH_MODELS = frozenset({
    "deepseek-flash", "deepseek-v4-flash", "deepseek-v4-flash-vision-exp",
})
_OFFICIAL_ENDPOINTS = frozenset({
    "https://api.deepseek.com", "https://api.deepseek.com/v1",
})
_INLINE_IMAGE = re.compile(r"data:image/(?:jpeg|png|gif|webp);base64,[A-Za-z0-9+/]+={0,2}\Z")


def visual_tool_message(name: str, result: dict[str, Any]) -> dict[str, Any]:
    """Project only the planner's wire copy. Admission still needs the full frames."""
    if name not in {"video_frames", "research_visual_note"} or result.get("ok") is not True:
        return result
    frames = result.get("frames")
    if not isinstance(frames, list) or not all(isinstance(frame, dict) for frame in frames):
        return result
    # Each note repeats the clip scope, source and verification hash for every
    # image. Preserve the time, view, crop and citation for each one.
    fields = ("frame_id", "requested_seconds", "view", "crop")
    return {
        **result,
        "frames": [
            {key: frame[key] for key in fields if key in frame}
            for frame in frames
        ],
    }


def official_deepseek_endpoint(base_url: str) -> bool:
    return str(base_url or "").rstrip("/") in _OFFICIAL_ENDPOINTS


def deepseek_native_vision(model: str, base_url: str) -> bool:
    return official_deepseek_endpoint(base_url) and model in _DEEPSEEK_FLASH_MODELS


def has_image_parts(messages: Any) -> bool:
    return isinstance(messages, list) and any(
        isinstance(message, dict)
        and isinstance(message.get("content"), list)
        and any(isinstance(part, dict) and part.get("type") == "image_url"
                for part in message["content"])
        for message in messages
    )


def request_prompt_upper(
    payload: dict[str, Any], *, model: str = "", base_url: str = "",
) -> int:
    """Use the documented image-token upper bound only for recognized wire parts.

    Count every image occurrence, even repeated images. Preserve text, schemas,
    and all other request fields; never mutate the actual outbound payload.
    Unrecognized payload forms are not discounted. Do not use this path if
    extra_body may override the effective model or messages.
    """
    def raw(value: Any) -> int:
        return len(json.dumps([value], ensure_ascii=True, sort_keys=True, default=str))

    extra = payload.get("extra_body")
    if (
        not deepseek_native_vision(model, base_url)
        or (isinstance(extra, dict) and ("messages" in extra or "model" in extra))
        or not has_image_parts(payload.get("messages"))
    ):
        return raw(payload)
    messages = []
    images = 0
    for message in payload["messages"]:
        if (
            not isinstance(message, dict)
            or message.get("role") not in {"user", "system", "tool"}
            or not isinstance(message.get("content"), list)
        ):
            messages.append(message)
            continue
        parts = []
        for part in message["content"]:
            if not isinstance(part, dict) or part.get("type") != "image_url":
                parts.append(part)
                continue
            source = part.get("image_url")
            if not isinstance(source, dict) or not isinstance(source.get("url"), str):
                parts.append(part)
                continue
            url = source["url"]
            if _INLINE_IMAGE.fullmatch(url):
                # Only the actual image transport field is replaced. Base64
                # embedded in ordinary text must still be counted as text.
                parts.append({**part, "image_url": {**source, "url": "<inline image>"}})
                images += 1
            else:
                # External URLs / unrecognized encodings retain their full
                # character count plus the possible image token cost.
                parts.append(part)
                images += 1
        messages.append({**message, "content": parts})
    return raw({**payload, "messages": messages}) + images * DEEPSEEK_IMAGE_TOKEN_UPPER
