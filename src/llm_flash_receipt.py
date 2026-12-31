"""Per-send Flash metering. Only complete official single-attempt responses qualify."""
from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from src.llm_vision import official_deepseek_endpoint


def _field(obj: Any, name: str) -> Any:
    return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)


def peak_micros(usage: Any) -> int | None:
    """Flash v1 peak CNY/M tokens: 0.04 hit, 2 miss, 8 output. Round up per send."""
    prompt = _field(usage, "prompt_tokens")
    output = _field(usage, "completion_tokens")
    total = _field(usage, "total_tokens")
    hit = _field(usage, "prompt_cache_hit_tokens")
    miss = _field(usage, "prompt_cache_miss_tokens")
    detail = _field(_field(usage, "prompt_tokens_details"), "cached_tokens")
    if any(type(n) is not int or n < 0 for n in (prompt, output, total, hit, miss)):
        return None
    if not prompt or prompt + output != total or hit + miss != prompt:
        return None
    if detail is not None and (type(detail) is not int or detail != hit):
        return None
    return (hit + 24) // 25 + 2 * miss + 8 * output


class FlashReceipt:
    """Bound inside reserve_call, consumed only after successful SDK completion."""

    def __init__(self) -> None:
        self.commit: Callable[[str, int], None] | None = None
        self.observed_micros: int | None = None
        self._response_id = ""
        self._usage: Any = None
        self._finished = False

    def observe(self, response: Any) -> None:
        if self.commit is None:
            return
        ident = _field(response, "id")
        if (
            not isinstance(ident, str) or not ident.strip()
            or (self._response_id and self._response_id != ident)
            or _field(response, "model") != "deepseek-flash"
            or self._usage is not None
        ):
            self.commit = None
            return
        self._response_id = ident
        self._usage = _field(response, "usage")
        for choice in _field(response, "choices") or ():
            if _field(choice, "finish_reason") in ("stop", "tool_calls", "length"):
                self._finished = True

    def complete(self, client: Any) -> None:
        commit, self.commit = self.commit, None
        if commit is None or not self._finished:
            return
        if not official_deepseek_endpoint(str(getattr(client, "base_url", ""))):
            return
        retries = getattr(client, "max_retries", None)
        if type(retries) is not int or retries != 0:
            return
        cost = peak_micros(self._usage)
        if cost is None:
            return
        try:
            commit(self._response_id, cost)
            self.observed_micros = cost
        except Exception:
            # A lost observation leaves its full hold. Do not discard a valid
            # answer, or issue a second paid request to recover usage.
            logging.getLogger(__name__).warning("Flash receipt not recorded; keeping reservation")
