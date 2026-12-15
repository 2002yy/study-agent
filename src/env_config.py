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


def research_turn_model_call_ceiling() -> int:
    """Shared emergency guard; research must leave room for answer generation."""
    return env_int("RESEARCH_TURN_MAX_MODEL_CALLS", 192, minimum=8, maximum=256)
