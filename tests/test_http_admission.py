"""Shared transport admission, including actual redirect host identity."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event
import time

import pytest

from src.web import http_admission, safe_http


def test_saturated_host_does_not_reserve_global_capacity(monkeypatch):
    admission = http_admission.HttpAdmission(2, 1)
    monkeypatch.setattr(safe_http, "HTTP_ADMISSION", admission)
    entered, release, other = Event(), Event(), Event()
    waiting = Event()
    original_wait = admission._condition.wait

    def wait(timeout=None):
        waiting.set()
        return original_wait(timeout)

    monkeypatch.setattr(admission._condition, "wait", wait)

    def transport(url, host, ip, *, timeout, max_bytes):
        if url.endswith("/first"):
            entered.set()
            assert release.wait(5)
        elif host == "b.example":
            other.set()
        return 200, {}, b"body", False

    monkeypatch.setattr(safe_http, "_http_get_raw_admitted", transport)

    def read(host, path):
        return safe_http.http_get_raw(
            f"https://{host}/{path}", host, "1.1.1.1", timeout=10
        )

    with ThreadPoolExecutor(max_workers=3) as pool:
        first = pool.submit(read, "A.example.", "first")
        try:
            assert entered.wait(5)
            second = pool.submit(read, "a.example", "second")
            assert waiting.wait(5)
            third = pool.submit(read, "b.example", "third")
            assert other.wait(5)
            assert third.result(timeout=5)[0] == 200
            assert not second.done()
        finally:
            release.set()
        assert first.result(timeout=5)[0] == 200
        assert second.result(timeout=5)[0] == 200
    assert admission._active == 0
    assert not admission._hosts


def test_global_limit_and_expired_waiter_never_start_transport(monkeypatch):
    admission = http_admission.HttpAdmission(1, 4)
    monkeypatch.setattr(safe_http, "HTTP_ADMISSION", admission)

    def forbidden(*args, **kwargs):
        raise AssertionError("transport must not start")

    monkeypatch.setattr(safe_http, "_http_get_raw_admitted", forbidden)
    with admission.acquire("a.example", time.monotonic() + 10) as owner:
        assert owner > 0
        with pytest.raises(safe_http.SafeFetchRefusal, match="deadline_exhausted"):
            safe_http.http_get_raw(
                "https://b.example/", "b.example", "1.1.1.1", timeout=.02
            )
        assert admission._active == 1
    assert admission._active == 0


def test_transport_exception_releases_both_limits(monkeypatch):
    admission = http_admission.HttpAdmission(1, 1)
    monkeypatch.setattr(safe_http, "HTTP_ADMISSION", admission)

    def broken(*args, **kwargs):
        raise OSError("connection failed")

    monkeypatch.setattr(safe_http, "_http_get_raw_admitted", broken)
    with pytest.raises(OSError):
        safe_http.http_get_raw("https://a.example/", "a.example", "1.1.1.1", timeout=5)
    assert admission._active == 0
    assert not admission._hosts


def test_redirect_releases_old_host_and_admits_actual_destination(monkeypatch):
    admission = http_admission.HttpAdmission(1, 1)
    monkeypatch.setattr(safe_http, "HTTP_ADMISSION", admission)
    monkeypatch.setattr(safe_http, "resolve_public_ips", lambda host, **kw: ["1.1.1.1"])
    seen = []

    def transport(url, host, ip, *, timeout, max_bytes):
        assert dict(admission._hosts) == {host: 1}
        assert admission._active == 1
        seen.append(host)
        if host == "a.example":
            return 302, {"location": "https://b.example/next"}, b"", False
        return 200, {}, b"body", False

    monkeypatch.setattr(safe_http, "_http_get_raw_admitted", transport)
    result = safe_http.safe_fetch_result("https://a.example/", timeout=5)
    assert result["text"] == "body"
    assert seen == ["a.example", "b.example"]
    assert admission._active == 0


def test_queue_wait_reduces_socket_timeout(monkeypatch):
    admission = http_admission.HttpAdmission(1, 1)
    monkeypatch.setattr(safe_http, "HTTP_ADMISSION", admission)
    clock = [100.0]
    monkeypatch.setattr(http_admission.time, "monotonic", lambda: clock[0])
    captured = []

    def transport(url, host, ip, *, timeout, max_bytes):
        captured.append(timeout)
        return 200, {}, b"", False

    def wait(timeout=None):
        clock[0] += 2
        admission._active -= 1
        admission._hosts.clear()

    monkeypatch.setattr(admission._condition, "wait", wait)
    admission._active = 1
    admission._hosts["held.example"] = 1
    monkeypatch.setattr(safe_http, "_http_get_raw_admitted", transport)
    safe_http.http_get_raw("https://a.example/", "a.example", "1.1.1.1", timeout=5)
    assert captured == [3.0]
    assert admission._active == 0


def test_configuration_is_bounded(monkeypatch):
    monkeypatch.setenv("HTTP_TEST", "invalid")
    assert http_admission._limit("HTTP_TEST", 16, 64) == 16
    monkeypatch.setenv("HTTP_TEST", "999")
    assert http_admission._limit("HTTP_TEST", 16, 64) == 64
    monkeypatch.setenv("HTTP_TEST", "0")
    assert http_admission._limit("HTTP_TEST", 16, 64) == 1
    assert http_admission.HttpAdmission(2, 4).per_host == 2


def test_per_host_override_allows_independent_provider_limits():
    admission = http_admission.HttpAdmission(4, 1, per_host_overrides={"fast": 2})
    deadline = time.monotonic() + 5
    with admission.acquire("fast", deadline) as first, admission.acquire(
        "fast", deadline
    ) as second:
        assert first > 0 and second > 0
        with admission.acquire("fast", time.monotonic() + 0.05) as third:
            assert third == 0
        with admission.acquire("other", time.monotonic() + 0.05) as other:
            assert other > 0
    assert admission._active == 0
