"""Process-local browser admission at the shared search/read execution boundary."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
from types import SimpleNamespace

import pytest

from src.web import browse_search, tool_gateway
from src.web.browse_read import read_browse
from src.web.tool_gateway import GeneralWebGateway
from tests.browse_mcp_fixture import execute_request, execute_response


class ObservedSlot:
    def __init__(self):
        self.lock = Lock()
        self.waiting = Event()

    def acquire(self, *, timeout):
        if self.lock.locked():
            self.waiting.set()
        return self.lock.acquire(timeout=timeout)

    def release(self):
        self.lock.release()


def test_browser_search_and_auto_fallback_share_slot(monkeypatch):
    slot = ObservedSlot()
    monkeypatch.setattr(browse_search, "_BROWSER_SLOT", slot)
    monkeypatch.setattr(browse_search.shutil, "which", lambda _: "browse")
    monkeypatch.setattr(tool_gateway, "_browse_read_available", lambda: True)
    monkeypatch.setattr(tool_gateway, "fetch_article_read_result", lambda url, **kw:
        SimpleNamespace(ok=False, reason="page_read_failed", requested_url=url))
    entered = Event()
    release = Event()
    reader_entered = Event()

    def run(command, **kwargs):
        script = execute_request(kwargs["input"])["code"]
        assert slot.lock.locked()
        if "sqlite" in script:
            entered.set()
            assert release.wait(5)
            return execute_response({"results": [
                {"title": "SQLite", "url": "https://sqlite.org/wal.html"},
            ]})
        reader_entered.set()
        return execute_response({"url": "https://example.com/story",
                                 "title": "Story", "text": "正文" * 200})

    monkeypatch.setattr(browse_search, "_run_mcp", run)
    with ThreadPoolExecutor(max_workers=3) as pool:
        search = pool.submit(browse_search.search_browse, "sqlite", 5, 10)
        try:
            assert entered.wait(5)
            reading = pool.submit(GeneralWebGateway(search_strategy="fallback").read,
                                  "https://example.com/story", timeout=10)
            assert slot.waiting.wait(5)
            assert not reader_entered.is_set()
            # Explicit HTTP work must not wait for a browser slot.
            http = pool.submit(GeneralWebGateway(search_strategy="fallback").read,
                               "https://example.com/other", mode="http", timeout=5)
            assert not http.result(timeout=3)["ok"]
        finally:
            release.set()
        assert search.result(timeout=5)[1] == ""
        assert reading.result(timeout=5)["method"] == "browse"
    assert reader_entered.is_set()
    assert not slot.lock.locked()


@pytest.mark.parametrize("elapsed, acquired, expected", [
    (2.0, True, 3.0),
    (5.0, False, None),
    (4.5, True, None),
])
def test_browser_queue_wait_consumes_original_budget(monkeypatch, elapsed, acquired, expected):
    clock = [100.0]
    released = []

    class Slot:
        def acquire(self, *, timeout):
            assert timeout == 5.0
            clock[0] += elapsed
            return acquired

        def release(self):
            released.append(True)

    monkeypatch.setattr(browse_search, "_BROWSER_SLOT", Slot())
    monkeypatch.setattr(browse_search, "time",
                        SimpleNamespace(monotonic=lambda: clock[0]))
    calls = []

    def execute(script, url, timeout, **kwargs):
        calls.append((timeout, kwargs["deadline"]))
        return {"value": {}}, ""

    monkeypatch.setattr(browse_search, "_execute_admitted", execute)
    result = browse_search._execute("script", "", 10, deadline=105)
    if expected is None:
        assert result == (None, "browse:timeout")
        assert calls == []
    else:
        assert result == ({"value": {}}, "")
        assert calls == [(expected, 105)]
    assert released == ([True] if acquired else [])


def test_browser_slot_released_after_unexpected_exception(monkeypatch):
    slot = Lock()
    monkeypatch.setattr(browse_search, "_BROWSER_SLOT", slot)
    monkeypatch.setattr(browse_search.shutil, "which", lambda _: "browse")

    def broken(*args, **kwargs):
        assert slot.locked()
        raise RuntimeError("unexpected failure")

    monkeypatch.setattr(browse_search, "_run_mcp", broken)
    with pytest.raises(RuntimeError, match="unexpected failure"):
        browse_search.search_browse("sqlite", 5, 5)
    assert not slot.locked()
    monkeypatch.setattr(browse_search, "_run_mcp", lambda *a, **kw:
        execute_response({"url": "https://example.com/story",
                          "title": "Story", "text": "正文" * 200}))
    assert read_browse("https://example.com/story", timeout=5)["ok"]
    assert not slot.locked()
