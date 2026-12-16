"""Cancellation scope for opted-in deferred media work only."""
from __future__ import annotations

import os
import signal
import subprocess
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

_SCOPE: ContextVar[tuple[Callable[[], bool], float] | None] = ContextVar(
    "deferred_media_scope", default=None,
)
_POLL_SECONDS = 0.25


class MediaInterrupted(RuntimeError):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@contextmanager
def media_interrupt_scope(cancelled: Callable[[], bool], deadline: float) -> Iterator[None]:
    token = _SCOPE.set((cancelled, deadline))
    try:
        yield
    finally:
        _SCOPE.reset(token)


def check_media_interrupt() -> None:
    scope = _SCOPE.get()
    if scope is not None:
        cancelled, deadline = scope
        if cancelled():
            raise MediaInterrupted("user_cancelled")
        if time.monotonic() >= deadline:
            raise MediaInterrupted("wall_time")


def acquire_media_lock(slot: Any, *, timeout: float) -> bool:
    """Keep normal synchronous acquisition unchanged; poll only in a scope."""
    if _SCOPE.get() is None:
        return bool(slot.acquire(timeout=timeout))
    until = time.monotonic() + timeout
    while True:
        check_media_interrupt()
        remaining = until - time.monotonic()
        if remaining <= 0:
            return False
        if slot.acquire(timeout=min(_POLL_SECONDS, remaining)):
            return True


def _terminate_tree(process: subprocess.Popen[str]) -> None:
    """Best-effort tree termination; always reap the owned direct child."""
    try:
        if os.name == "nt":
            # The Windows Python launcher can have a child Python process,
            # which in turn runs ffmpeg/yt-dlp. Killing only the launcher
            # would leave those workers behind.
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, timeout=3, check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        else:
            os.killpg(process.pid, signal.SIGKILL)
    except (OSError, subprocess.TimeoutExpired):
        pass
    finally:
        if process.poll() is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
        # Drain captured pipes after termination; an escaped descendant
        # can retain handles, so pipe draining itself must remain bounded.
        try:
            process.communicate(timeout=2)
        except subprocess.TimeoutExpired:
            process.wait()


def run_media_process(
    command: list[str], *, timeout: float, input: str | None = None, **kwargs: Any,
) -> subprocess.CompletedProcess[str]:
    """Run a Skill command, with scoped cancellation and a bounded deadline."""
    scope = _SCOPE.get()
    if scope is None:
        if input is not None:
            kwargs["input"] = input
        return subprocess.run(command, timeout=timeout, **kwargs)
    check_media_interrupt()
    deadline = min(scope[1], time.monotonic() + timeout)
    options = dict(kwargs)
    if options.pop("capture_output", False):
        options.update(stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if input is not None:
        options["stdin"] = subprocess.PIPE
    if os.name != "nt":
        options["start_new_session"] = True
    process = subprocess.Popen(command, **options)
    first = True
    try:
        while True:
            check_media_interrupt()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise subprocess.TimeoutExpired(command, timeout)
            try:
                stdout, stderr = process.communicate(
                    input=input if first else None, timeout=min(_POLL_SECONDS, remaining),
                )
            except subprocess.TimeoutExpired:
                first = False
                continue
            return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
    except BaseException:
        _terminate_tree(process)
        raise
