"""Offline cancellation checks, including a real local child process."""
from __future__ import annotations

import subprocess
import sys
import time
from threading import Event, Lock, Thread

import pytest

from src.web.media_cache import media_section
from src.web.media_interrupt import (
    MediaInterrupted,
    acquire_media_lock,
    check_media_interrupt,
    media_interrupt_scope,
    run_media_process,
)


def _run(command, timeout=15):
    return run_media_process(command, timeout=timeout, capture_output=True, text=True)


def test_scope_is_reset_and_does_not_leak_to_other_threads():
    cancelled = Event()
    observations = []

    def other():
        check_media_interrupt()
        observations.append("unaffected")

    with media_interrupt_scope(cancelled.is_set, time.monotonic() + 10):
        cancelled.set()
        thread = Thread(target=other)
        thread.start()
        thread.join(5)
        assert observations == ["unaffected"]
        with pytest.raises(MediaInterrupted, match="user_cancelled"):
            check_media_interrupt()
    check_media_interrupt()


def test_cancel_before_launch_does_not_start_process(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("cancelled process was launched")

    monkeypatch.setattr(subprocess, "Popen", forbidden)
    with media_interrupt_scope(lambda: True, time.monotonic() + 10):
        with pytest.raises(MediaInterrupted, match="user_cancelled"):
            _run([sys.executable, "-c", "pass"])


def test_normal_scoped_process_returns_output():
    with media_interrupt_scope(lambda: False, time.monotonic() + 10):
        result = _run([sys.executable, "-c", "print('ok')"])
    assert result.returncode == 0 and result.stdout.strip() == "ok"


def test_running_child_is_terminated_on_cancel(monkeypatch):
    real_popen = subprocess.Popen
    launched = Event()
    cancelled = Event()
    owned = []

    def tracking_popen(*args, **kwargs):
        child = real_popen(*args, **kwargs)
        if args and args[0][0] == sys.executable:
            owned.append(child)
            launched.set()
        return child

    def cancel_after_launch():
        if launched.wait(5):
            cancelled.set()

    monkeypatch.setattr(subprocess, "Popen", tracking_popen)
    thread = Thread(target=cancel_after_launch)
    thread.start()
    try:
        with media_interrupt_scope(cancelled.is_set, time.monotonic() + 10):
            with pytest.raises(MediaInterrupted, match="user_cancelled"):
                _run([sys.executable, "-c", "import time; time.sleep(30)"])
        assert len(owned) == 1 and owned[0].poll() is not None
    finally:
        thread.join(5)
        for child in owned:
            if child.poll() is None:
                child.kill()
                child.wait()


def test_deadline_and_operation_timeout_are_distinct():
    with media_interrupt_scope(lambda: False, time.monotonic() - 1):
        with pytest.raises(MediaInterrupted, match="wall_time"):
            _run([sys.executable, "-c", "pass"])
    with media_interrupt_scope(lambda: False, time.monotonic() + 10):
        with pytest.raises(subprocess.TimeoutExpired):
            _run([sys.executable, "-c", "import time; time.sleep(30)"], timeout=0.1)


def test_cancelled_lock_wait_does_not_release_another_owner():
    lock = Lock()
    lock.acquire()
    attempts = []

    def cancelled():
        attempts.append(1)
        return len(attempts) > 1

    try:
        with media_interrupt_scope(cancelled, time.monotonic() + 10):
            with pytest.raises(MediaInterrupted, match="user_cancelled"):
                acquire_media_lock(lock, timeout=5)
        assert lock.locked()
    finally:
        lock.release()
    assert lock.acquire(timeout=0.1)
    lock.release()


def test_cancelled_section_wait_does_not_leak_registry_or_owner(tmp_path):
    cache = tmp_path / "same.json"
    with media_section(cache, time.monotonic() + 5) as admitted:
        assert admitted
        with media_interrupt_scope(lambda: True, time.monotonic() + 5):
            with pytest.raises(MediaInterrupted, match="user_cancelled"):
                with media_section(cache, time.monotonic() + 5):
                    pytest.fail("cancelled waiter acquired section")
    with media_section(cache, time.monotonic() + 5) as admitted:
        assert admitted
