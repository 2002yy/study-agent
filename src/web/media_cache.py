"""Media section ownership and atomic cache publication (one service process)."""
from __future__ import annotations

import json
import os
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import Lock
from typing import Any

from src.web.media_interrupt import acquire_media_lock

_REGISTRY_LOCK = Lock()
_SECTIONS: dict[str, tuple[Any, int]] = {}


@contextmanager
def media_section(cache: Path, deadline: float) -> Iterator[bool]:
    """Serialize writers for one cache identity; do not hold the registry while waiting."""
    key = os.path.normcase(str(cache.resolve()))
    with _REGISTRY_LOCK:
        slot, users = _SECTIONS.get(key, (None, 0))
        if slot is None:
            slot = Lock()
        _SECTIONS[key] = (slot, users + 1)
    acquired = False
    try:
        remaining = deadline - time.monotonic()
        if remaining > 0:
            acquired = acquire_media_lock(slot, timeout=remaining)
        yield acquired and time.monotonic() < deadline
    finally:
        if acquired:
            slot.release()
        with _REGISTRY_LOCK:
            _, users = _SECTIONS[key]
            if users == 1:
                del _SECTIONS[key]
            else:
                _SECTIONS[key] = (slot, users - 1)


def new_media_work(cache: Path) -> Path:
    cache.parent.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix=cache.stem + ".work-", dir=cache.parent))


def atomic_write_json(cache: Path, payload: dict[str, Any]) -> None:
    """Readers see an old or new complete document, not an in-progress write."""
    cache.parent.mkdir(parents=True, exist_ok=True)
    path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", prefix=cache.name + ".", suffix=".tmp",
            dir=cache.parent, delete=False,
        ) as handle:
            path = Path(handle.name)
            json.dump(payload, handle, ensure_ascii=False)
            handle.write("\n")
        # Close the file first for Windows; same directory keeps the same volume.
        os.replace(path, cache)
    finally:
        if path is not None:
            path.unlink(missing_ok=True)
