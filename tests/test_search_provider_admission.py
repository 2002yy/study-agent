"""Search provider admission retains fallback order and reports busy providers."""
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from src.web import tool_gateway
from src.web.http_admission import HttpAdmission
from src.web.tool_gateway import GeneralWebGateway


@pytest.fixture
def gateway(monkeypatch):
    monkeypatch.setattr(tool_gateway, "_SEARCH_ADMISSION", HttpAdmission(4, 1))
    monkeypatch.setattr(tool_gateway, "searxng_enabled", lambda: True)
    monkeypatch.setenv("WEB_ENABLE_BING_RSS", "true")
    monkeypatch.setenv("WEB_ENABLE_DUCKDUCKGO", "false")
    monkeypatch.setenv("WEB_SEARCH_DUAL_CHANNEL", "false")
    return GeneralWebGateway(search_strategy="fallback")


def test_busy_search_provider_skips_to_available_fallback(gateway, monkeypatch):
    started, release = Event(), Event()
    calls = []

    def searxng(query, limit, timeout):
        calls.append(("searxng", query))
        started.set()
        assert release.wait(5)
        return [{"title": "first", "url": "https://example.org/a"}], ""

    def bing(query, limit, timeout):
        calls.append(("bing_rss", query))
        return [{"title": "second", "url": "https://example.org/b"}], ""

    monkeypatch.setattr(gateway, "_search_searxng", searxng)
    monkeypatch.setattr(gateway, "_search_bing_rss", bing)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(gateway.search_exact, "first")
        try:
            assert started.wait(5)
            second = pool.submit(gateway.search_exact, "second").result(timeout=4)
            assert second["status"] == "ok"
            assert second["providers_attempted"] == ["bing_rss"]
            assert "searxng:provider_busy" in second["provider_errors"]
            assert any(row["provider"] == "searxng" and row["status"] == "skipped"
                       and row["reason"] == "provider_busy" for row in second["provider_outcomes"])
        finally:
            release.set()
        assert first.result(timeout=5)["status"] == "ok"
    assert calls == [("searxng", "first"), ("bing_rss", "second")]
    assert tool_gateway._SEARCH_ADMISSION._active == 0


def test_all_enabled_providers_busy_is_not_reported_as_disabled(gateway, monkeypatch):
    monkeypatch.setenv("WEB_ENABLE_BING_RSS", "false")
    admission = tool_gateway._SEARCH_ADMISSION

    def forbidden(*args):
        raise AssertionError("busy provider must not start")

    monkeypatch.setattr(gateway, "_search_searxng", forbidden)
    with admission.acquire("searxng", time.monotonic() + 5) as held:
        assert held > 0
        result = gateway.search_exact("test")
        assert result["status"] == "unavailable"
        assert result["reason"] == "providers_busy"
        assert result["providers_attempted"] == []
    assert admission._active == 0


def test_provider_exception_releases_admission(gateway, monkeypatch):
    def broken(*args):
        raise RuntimeError("provider failed")
    monkeypatch.setattr(gateway, "_search_searxng", broken)
    with pytest.raises(RuntimeError, match="provider failed"):
        gateway.search_exact("test")
    assert tool_gateway._SEARCH_ADMISSION._active == 0


def test_skipped_provider_does_not_turn_actual_empty_into_failure(gateway, monkeypatch):
    admission = tool_gateway._SEARCH_ADMISSION
    monkeypatch.setattr(gateway, "_search_bing_rss", lambda *args: ([], ""))
    with admission.acquire("searxng", time.monotonic() + 5) as held:
        assert held > 0
        result = gateway.search_exact("test")
        assert result["status"] == "empty"
        assert result["providers_attempted"] == ["bing_rss"]
        assert "searxng:provider_busy" in result["provider_errors"]


def test_busy_reason_survives_query_variant_wrapper(gateway, monkeypatch):
    monkeypatch.setenv("WEB_ENABLE_BING_RSS", "false")
    admission = tool_gateway._SEARCH_ADMISSION
    with admission.acquire("searxng", time.monotonic() + 5) as held:
        assert held > 0
        result = gateway.search_detailed("test")
        assert result["status"] == "unavailable"
        assert result["reason"] == "providers_busy"


def test_expired_search_budget_is_not_reported_as_disabled(gateway):
    result = gateway.search_exact("test", deadline=time.monotonic() - 1)
    assert result["status"] == "unavailable"
    assert result["reason"] == "search_budget_exhausted"
