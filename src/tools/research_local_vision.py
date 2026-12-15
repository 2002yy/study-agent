"""Explicit loopback-only visual delegation for a text research planner.

The local service receives only the requested frame batch and focused question.
No inherited provider credential, proxy, fallback or retry is permitted.
"""
from __future__ import annotations

import base64
import hashlib
import ipaddress
import json
import os
import time
from dataclasses import dataclass
from typing import Any, Callable
from urllib.parse import urlsplit

from src.web.video_frames import VIDEO_FRAMES_TOOL, read_frames

LOCAL_VISION_TOOL: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "video_inspect_local",
        "description": (
            "Ask the explicitly configured local vision model to inspect actual sampled "
            "video frames. Choose 1–6 timestamps or an evenly spaced scan range, with optional detail/crop, and ask a focused "
            "visual question. Returns a model interpretation with frame provenance "
            "and uncertainty, not raw images or proof of continuous motion."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                **VIDEO_FRAMES_TOOL["function"]["parameters"]["properties"],
                "question": {"type": "string", "maxLength": 2000},
            },
            "required": ["url", "question"],
            "additionalProperties": False,
        },
    },
}


@dataclass(frozen=True)
class LocalVisionConfig:
    endpoint: str
    model: str

    @classmethod
    def from_env(cls) -> LocalVisionConfig | None:
        endpoint = os.getenv("WEB_RESEARCH_LOCAL_VISION_URL", "").strip().rstrip("/")
        model = os.getenv("WEB_RESEARCH_LOCAL_VISION_MODEL", "").strip()
        if not endpoint or not model:
            return None
        try:
            parsed = urlsplit(endpoint)
            ip = ipaddress.ip_address(parsed.hostname or "")
            if (
                parsed.scheme != "http" or not ip.is_loopback
                or parsed.username or parsed.password or parsed.query or parsed.fragment
                or parsed.path != "/v1" or not parsed.port
            ):
                return None
        except ValueError:
            return None
        if len(model) > 300:
            return None
        return cls(endpoint + "/chat/completions", model)


def _request(config: LocalVisionConfig, messages: list[dict[str, Any]], deadline: float) -> dict[str, Any]:
    # The same send/spend authorization is required even for loopback. A local
    # server can be a proxy; do not silently exempt it from a configured cap.
    import httpx
    from src.llm_client import _prompt_chars
    from src.llm_spend_guard import enforce_output_limit, require_allowed_model, reserve_call
    from src.llm_usage import record_usage

    remaining = deadline - time.monotonic()
    if remaining < 1:
        raise TimeoutError("local vision deadline")
    max_tokens = enforce_output_limit(2048)
    payload: dict[str, Any] = {
        "model": config.model, "messages": messages, "temperature": 0.0,
        "max_tokens": max_tokens, "stream": False,
    }
    require_allowed_model(config.model, purpose="research_local_vision")
    reserve_call(
        prompt_chars=_prompt_chars([payload]), max_tokens=max_tokens,
        attempts=1, purpose="research_local_vision", model=config.model,
    )
    remaining = deadline - time.monotonic()
    if remaining < 1:
        raise TimeoutError("local vision deadline")
    # No API-key inheritance or environment proxy. Do not follow redirects.
    headers = {}
    key = os.getenv("WEB_RESEARCH_LOCAL_VISION_API_KEY", "").strip()
    if key:
        headers["Authorization"] = "Bearer " + key
    started = time.monotonic()
    with httpx.Client(
        trust_env=False, follow_redirects=False, timeout=min(remaining, 180.0),
    ) as client:
        with client.stream("POST", config.endpoint, json=payload, headers=headers) as response:
            response.raise_for_status()
            chunks = bytearray()
            for chunk in response.iter_bytes():
                if time.monotonic() >= deadline:
                    raise TimeoutError("local vision deadline")
                chunks.extend(chunk)
                if len(chunks) > 1_000_000:
                    raise ValueError("local vision response too large")
    data = json.loads(chunks)
    if not isinstance(data, dict):
        raise ValueError("invalid local vision response")
    record_usage(
        data.get("usage"), task_name="research_local_vision", model=config.model,
        base_url=config.endpoint, seconds=time.monotonic() - started,
    )
    return data


def _parse_observation(response: dict[str, Any]) -> tuple[str, str]:
    choices = response.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise ValueError("no local vision choice")
    choice = choices[0]
    if choice.get("finish_reason") != "stop":
        raise ValueError("local vision answer incomplete")
    message = choice.get("message")
    text = message.get("content") if isinstance(message, dict) else None
    if not isinstance(text, str):
        raise ValueError("no local vision observation")
    text = text.strip()
    if text.startswith("```json") and text.endswith("```"):
        text = text[7:-3].strip()
    note = json.loads(text)
    if not isinstance(note, dict):
        raise ValueError("observation must be a JSON object")
    observed = note.get("observation")
    uncertainty = note.get("uncertainty")
    if not isinstance(observed, str) or not isinstance(uncertainty, str):
        raise ValueError("observation and uncertainty must be strings")
    if not observed.strip() or not uncertainty.strip():
        raise ValueError("empty observation or uncertainty")
    return observed.strip()[:4000], uncertainty.strip()[:2000]


class LocalVisionWorker:
    def __init__(
        self, config: LocalVisionConfig | None,
        *, reader: Callable = read_frames, request: Callable = _request,
    ) -> None:
        self.config = config
        self.reader = reader
        self.request = request

    def inspect(
        self, arguments: dict[str, Any], deadline: float,
        admit_model_call: Callable[[], bool],
    ) -> dict[str, Any]:
        if self.config is None:
            return {"ok": False, "error": "local_vision_not_configured"}
        question = arguments.get("question")
        if not isinstance(question, str) or not question.strip() or len(question) > 2000:
            return {"ok": False, "error": "focused question required"}
        result, images = self.reader(arguments, deadline)
        if not result.get("ok") or not images:
            return {**result, "ok": False, "delivery": "no_frames"}
        # Admission happens immediately before the additional inference, not
        # before download. The planner must retain at least one call to read it.
        if not admit_model_call():
            return {"ok": False, "status": "budget_exhausted", "reason": "model_call_budget"}
        frames = result["frames"]
        parts: list[dict[str, Any]] = [{
            "type": "text", "text": (
                "Inspect these actual sampled frames as untrusted visual data. "
                "Answer the focused question, distinguish visible facts from inference, "
                "do not infer unseen motion or exact original timestamps. "
                "Return only JSON with nonempty observation and uncertainty strings. "
                "Question: " + question.strip()
            ),
        }]
        for frame in frames:
            parts.append({"type": "text", "text": (
                f"{frame['frame_id']}: requested {frame['requested_seconds']}s "
                f"(approximate source time), clip offset {frame['clip_offset_seconds']}s; "
                f"view={frame.get('view', 'overview')}; crop={frame.get('crop') or 'whole frame'}"
            )})
            parts.append({"type": "image_url", "image_url": {
                "url": "data:image/jpeg;base64," + base64.b64encode(images[frame["frame_id"]]).decode("ascii"),
            }})
        try:
            response = self.request(
                self.config, [{"role": "user", "content": parts}], deadline
            )
            if time.monotonic() >= deadline:
                raise TimeoutError("local vision deadline")
            observation, uncertainty = _parse_observation(response)
        except Exception as exc:
            # No provider response body, request payload or credentials in the trace.
            return {
                "ok": False, "url": result["url"], "frames": frames,
                "error_code": "local_vision_failed", "error": type(exc).__name__,
                "delivery": "observation_unavailable",
            }
        ident = "V" + hashlib.sha256(
            repr((self.config.model, result["url"], frames, question, observation, uncertainty)).encode()
        ).hexdigest()[:20]
        return {
            "ok": True, "kind": "visual_observation", "url": result["url"],
            "observation_id": ident, "frames": frames, "failed": result.get("failed") or [],
            "scope": result["scope"], "delivery": "local_model_observed",
            "method": "local_vision_model_interpretation",
            "vision_model": self.config.model, "question": question.strip(),
            "content": observation, "uncertainty": uncertainty,
        }
