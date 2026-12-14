"""Process-local LLM usage observation.

The provider's response is the only authority for prompt/completion/cached
tokens. This module records what the provider actually returned for one
research run; it never estimates a cache hit, and it reports "unavailable"
when the provider omitted usage instead of inventing zeroes.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from src.deepseek_cost import estimate_units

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
    priced_calls: int = 0
    cost_units: int = 0
    by_task: dict[str, dict[str, Any]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "calls": self.calls,
            "usage_calls": self.usage_calls,
            "priced_calls": self.priced_calls,
            "estimated_cost_cny": self.cost_units / 100_000_000 if self.priced_calls else None,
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


_PROCESS = UsageTotals()


def process_usage() -> dict[str, int | float | None]:
    """Only aggregate response counters, never task, run, or provider identifiers."""
    with _LOCK:
        data = _PROCESS.to_dict()
        return {k: data[k] for k in (
            "calls", "usage_calls", "priced_calls", "estimated_cost_cny",
            "prompt_tokens", "completion_tokens", "cached_tokens",
        )}


def _value(source: Any, name: str) -> Any:
    if isinstance(source, dict):
        return source.get(name)
    return getattr(source, name, None)


def _integer(value: Any) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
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
    raw_miss = _value(usage, "prompt_cache_miss_tokens")
    if (type(raw_miss) is int and 0 <= raw_miss <= prompt
            and _value(usage, "prompt_cache_hit_tokens") is None
            and _value(details, "cached_tokens") is None):
        cached = prompt - raw_miss
    miss = _integer(raw_miss) if raw_miss is not None else max(0, prompt - cached)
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


def _estimate(usage: Any, model: str, base_url: str, seconds: float) -> int | None:
    # A compatible proxy or local server can use the same model identifier.
    if base_url.rstrip("/") not in {"https://api.deepseek.com", "https://api.deepseek.com/v1"}:
        return None
    prompt = _value(usage, "prompt_tokens")
    output = _value(usage, "completion_tokens")
    hit = _value(usage, "prompt_cache_hit_tokens")
    if hit is None:
        hit = _value(_value(usage, "prompt_tokens_details"), "cached_tokens")
    miss = _value(usage, "prompt_cache_miss_tokens")
    if type(prompt) is not int or type(output) is not int or prompt + output <= 0:
        return None
    if hit is None and type(miss) is int:
        hit = prompt - miss
    if type(hit) is not int:
        return None
    if miss is None:
        miss = prompt - hit
    if type(miss) is not int or hit + miss != prompt:
        return None
    started = datetime.now(timezone.utc) - timedelta(seconds=seconds)
    return estimate_units(model, started, hit, miss, output)


def record_usage(
    usage: Any,
    *,
    task_name: str = "",
    model: str = "",
    base_url: str = "",
    seconds: float = 0.0,
    run_id: str | None = None,
) -> None:
    """Accumulate one provider response under the current spend scope."""

    fields = extract_usage(usage)
    cost = _estimate(usage, model, base_url, seconds)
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
        for bucket in (totals, _PROCESS):
            bucket.calls += 1
            if fields:
                bucket.usage_calls += 1
            if cost is not None:
                bucket.cost_units += cost
                bucket.priced_calls += 1
            bucket.seconds += max(0.0, float(seconds or 0.0))
            for name, value in fields.items():
                setattr(bucket, name, getattr(bucket, name) + value)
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
    """Totals for one run, or unattributed responses when omitted."""

    key = str(run_id or "").strip() or "global"
    with _LOCK:
        totals = _BY_RUN.get(key)
        payload = (totals or UsageTotals()).to_dict()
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
        "cost_cny_upper uses configured full rates. estimated_cost_cny covers only "
        "priced_calls with DeepSeek cache counts and time-of-day pricing"
    )
    return payload


def reset(run_id: str | None = None) -> None:
    global _PROCESS
    key = str(run_id or "").strip()
    with _LOCK:
        if key:
            _BY_RUN.pop(key, None)
        else:
            _PROCESS = UsageTotals()
            _BY_RUN.clear()
            _RECENT.clear()


def recent(limit: int = 20) -> list[dict[str, Any]]:
    with _LOCK:
        return [dict(item) for item in _RECENT[-max(1, int(limit)):]]


__all__ = [
    "UsageTotals",
    "extract_usage",
    "record_usage",
    "process_usage",
    "snapshot",
    "reset",
    "recent",
]
