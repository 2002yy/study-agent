"""Shared environment parsing; callers retain their own defaults and bounds."""

from __future__ import annotations

import os


def env_int(name: str, default: int, *, minimum: int, maximum: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(value, maximum))


def env_flag(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def optional_limit(name: str, *, minimum: int = 1) -> int | None:
    """Only an explicitly configured quota limits the number of operations."""
    raw = os.getenv(name, "").strip()
    if not raw:
        return None
    try:
        return max(minimum, int(raw))
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc


def research_turn_model_call_ceiling() -> int | None:
    return optional_limit("RESEARCH_TURN_MAX_MODEL_CALLS", minimum=8)
