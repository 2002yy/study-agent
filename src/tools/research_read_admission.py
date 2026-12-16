"""Run-local resource admission shared by foreground and deferred reads."""
from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from threading import Condition
from typing import Any
from urllib.parse import urlparse

from src.web.read_budget import looks_like_media_url


def read_resource_keys(name: str, arguments: dict[str, Any]) -> tuple[str, ...]:
    """Conservative acquisition footprint, not evidence type or network destination."""
    if name in {"video_frames", "video_inspect_local"}:
        return ("media",)
    if name != "web_read":
        return ()
    mode = str(arguments.get("mode") or "auto").strip().lower()
    url = str(arguments.get("url") or "")
    if mode in {"video", "audio"} or (
        mode in {"http", "auto"} and looks_like_media_url(url)
    ):
        return ("media",)
    if mode == "browse":
        return ("browser",)
    try:
        host = (urlparse(url).hostname or "").casefold().rstrip(".")
    except ValueError:
        host = ""
    key = "read:" + (host or "unknown")
    if mode == "auto":
        # Auto may upgrade to browser even when its first stage is HTTP.
        return (key, "browser")
    if mode in {"http", "comments"}:
        return (key,)
    return ()


class ReadAdmission:
    """Count only acquired execution slots, atomically across all required keys."""

    def __init__(self, host_limit: int) -> None:
        self.host_limit = max(1, host_limit)
        self._condition = Condition()
        self._active: dict[str, int] = {}

    def _limit(self, key: str) -> int:
        return self.host_limit if key.startswith("read:") else 1

    @contextmanager
    def acquire(
        self, keys: tuple[str, ...], *, deadline: float,
        cancelled: Callable[[], bool], wait: bool,
    ) -> Iterator[str]:
        """Yield an empty reason on admission; release exactly once on every exit."""
        keys = tuple(dict.fromkeys(keys))
        admitted = False
        reason = ""
        with self._condition:
            while True:
                if cancelled():
                    reason = "user_cancelled"
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    reason = "wall_time"
                    break
                if all(self._active.get(key, 0) < self._limit(key) for key in keys):
                    for key in keys:
                        self._active[key] = self._active.get(key, 0) + 1
                    admitted = True
                    break
                if not wait:
                    reason = "deferred_resource_busy"
                    break
                self._condition.wait(timeout=min(0.25, remaining))
        try:
            yield reason
        finally:
            if admitted:
                with self._condition:
                    for key in keys:
                        count = self._active[key] - 1
                        if count:
                            self._active[key] = count
                        else:
                            del self._active[key]
                    self._condition.notify_all()
