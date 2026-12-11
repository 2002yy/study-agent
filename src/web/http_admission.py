"""Process-local admission for the shared IP-pinned HTTP transport."""
from __future__ import annotations

import os
import time
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from threading import Condition


def _limit(name: str, default: int, maximum: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        value = default
    return max(1, min(maximum, value))


class HttpAdmission:
    def __init__(self, total: int, per_host: int) -> None:
        self.total = max(1, total)
        self.per_host = max(1, min(self.total, per_host))
        self._condition = Condition()
        self._active = 0
        self._hosts: Counter[str] = Counter()

    @contextmanager
    def acquire(self, host: str, deadline: float) -> Iterator[float]:
        """Acquire both limits atomically, without reserving either while queued."""
        key = host.casefold().rstrip(".")
        admitted = False
        remaining = 0.0
        with self._condition:
            while True:
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                if self._active < self.total and self._hosts[key] < self.per_host:
                    self._active += 1
                    self._hosts[key] += 1
                    admitted = True
                    remaining = left
                    break
                self._condition.wait(timeout=left)
        try:
            yield remaining
        finally:
            if admitted:
                with self._condition:
                    self._active -= 1
                    self._hosts[key] -= 1
                    if self._hosts[key] == 0:
                        del self._hosts[key]
                    self._condition.notify_all()


# Read once: changes require a process restart, not a new competing limiter.
HTTP_ADMISSION = HttpAdmission(
    _limit("WEB_HTTP_GLOBAL_MAX_CONNECTIONS", 16, 64),
    _limit("WEB_HTTP_GLOBAL_MAX_PER_HOST", 4, 16),
)
