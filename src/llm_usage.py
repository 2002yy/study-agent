"""Process-local LLM usage observation.

The provider's response is the only authority for prompt/completion/cached
tokens. This module records what the provider actually returned for one
research run; it never estimates a cache hit, and it reports "unavailable"
when the provider omitted usage instead of inventing zeroes.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any

_LOCK = threading.Lock()
_BY_RUN: dict[str, "UsageTotals"] = {}
_RECENT: list[dict[str, Any]] = []
_RECENT_LIMIT = 50


@dataclass
class UsageTotals:
    calls: int = 0
    usage_calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0
    cache_miss_tokens: int = 0
    reasoning_tokens: int = 0
    total_tokens: int = 0
    seconds: float = 0.0
    by_task: dict[str, dict[str, Any]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "calls": self.calls,
            "usage_calls": self.usage_calls,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "cached_tokens": self.cached_tokens,
            "cache_miss_tokens": self.cache_miss_tokens,
            "reasoning_tokens": self.reasoning_tokens,
            "total_tokens": self.total_tokens,
            "seconds": round(self.seconds, 3),
            "by_task": {
                name: dict(values) for name, values in self.by_task.items()
            },
            "usage_source": (
                "provider_response" if self.usage_calls else "unavailable"
            ),
        }


def _value(source: Any, name: str) -> Any:
    if isinstance(source, dict):
        return source.get(name)
    return getattr(source, name, None)


def _integer(value: Any) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def extract_usage(usage: Any) -> dict[str, int]:
    """Read the provider's usage fields without guessing missing ones."""

    if usage is None:
        return {}
    prompt = _integer(
        _value(usage, "prompt_tokens") or _value(usage, "input_tokens")
    )
    completion = _integer(
        _value(usage, "completion_tokens") or _value(usage, "output_tokens")
    )
    details = _value(usage, "prompt_tokens_details") or _value(
        usage, "input_tokens_details"
    )
    cached = _integer(
        _value(details, "cached_tokens")
        or _value(usage, "prompt_cache_hit_tokens")
        or _value(usage, "cache_read_input_tokens")
    )
    miss = _integer(
        _value(usage, "prompt_cache_miss_tokens")
    ) or max(0, prompt - cached)
    completion_details = _value(usage, "completion_tokens_details")
    reasoning = _integer(_value(completion_details, "reasoning_tokens"))
    total = _integer(_value(usage, "total_tokens")) or prompt + completion
    if not any((prompt, completion, cached, total)):
        return {}
    return {
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "cached_tokens": cached,
        "cache_miss_tokens": miss,
        "reasoning_tokens": reasoning,
        "total_tokens": total,
    }


def record_usage(
    usage: Any,
    *,
    task_name: str = "",
    model: str = "",
    seconds: float = 0.0,
    run_id: str | None = None,
) -> None:
    """Accumulate one provider response under the current spend scope."""

    fields = extract_usage(usage)
    if run_id is None:
        try:
            from src.llm_spend_guard import current_scope

            scope = current_scope()
            run_id = scope.run_id if scope is not None else ""
        except Exception:
            run_id = ""
    key = str(run_id or "").strip() or "global"
    task = str(task_name or "unknown")
    with _LOCK:
        totals = _BY_RUN.setdefault(key, UsageTotals())
        totals.calls += 1
        if fields:
            totals.usage_calls += 1
        totals.seconds += max(0.0, float(seconds or 0.0))
        for name, value in fields.items():
            setattr(totals, name, getattr(totals, name) + value)
        entry = totals.by_task.setdefault(
            task,
            {
                "calls": 0,
                "usage_calls": 0,
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "cached_tokens": 0,
                "seconds": 0.0,
            },
        )
        entry["calls"] += 1
        if fields:
            entry["usage_calls"] += 1
        entry["seconds"] = round(
            float(entry["seconds"]) + max(0.0, float(seconds or 0.0)), 3
        )
        for name in ("prompt_tokens", "completion_tokens", "cached_tokens"):
            entry[name] += fields.get(name, 0)
        _RECENT.append(
            {
                "run_id": key,
                "task": task,
                "model": str(model or ""),
                "seconds": round(max(0.0, float(seconds or 0.0)), 3),
                **fields,
            }
        )
        del _RECENT[:-_RECENT_LIMIT]


def snapshot(run_id: str | None = None) -> dict[str, Any]:
    """Totals for one run (or the whole process when omitted)."""

    key = str(run_id or "").strip() or "global"
    with _LOCK:
        totals = _BY_RUN.get(key)
        if totals is None:
            payload: dict[str, Any] = {
                "calls": 0,
                "usage_calls": 0,
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "cached_tokens": 0,
                "cache_miss_tokens": 0,
                "reasoning_tokens": 0,
                "total_tokens": 0,
                "seconds": 0.0,
                "by_task": {},
                "usage_source": "unavailable",
            }
        else:
            payload = totals.to_dict()
    if payload.get("usage_calls"):
        try:
            from src.llm_spend_guard import usage_cost_cny

            cost = usage_cost_cny(
                payload["prompt_tokens"], payload["completion_tokens"]
            )
        except Exception:
            cost = None
    else:
        # A call with no provider usage is not a zero-cost call.
        cost = None
    payload["cost_cny_upper"] = round(cost, 6) if cost is not None else None
    payload["cost_note"] = (
        "prompt tokens are priced at the normal input rate; cached-token "
        "discounts require a separate cached price and are not applied"
    )
    return payload


def reset(run_id: str | None = None) -> None:
    key = str(run_id or "").strip()
    with _LOCK:
        if key:
            _BY_RUN.pop(key, None)
        else:
            _BY_RUN.clear()
            _RECENT.clear()


def recent(limit: int = 20) -> list[dict[str, Any]]:
    with _LOCK:
        return [dict(item) for item in _RECENT[-max(1, int(limit)):]]


__all__ = [
    "UsageTotals",
    "extract_usage",
    "record_usage",
    "snapshot",
    "reset",
    "recent",
]
