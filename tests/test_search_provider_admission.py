"""Search provider admission retains fallback order and reports busy providers."""
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from src.web import tool_gateway
from src.web.http_admission import HttpAdmission
from src.web.search_admission import (
    SEARCH_GLOBAL_DEFAULT,
    SEARCH_PROVIDER_DEFAULTS,
    build_search_admission,
)
from src.web.tool_gateway import GeneralWebGateway


@pytest.fixture
def gateway(monkeypatch):
    monkeypatch.setattr(tool_gateway, "_SEARCH_ADMISSION", HttpAdmission(4, 1))
    monkeypatch.setattr(tool_gateway, "searxng_enabled", lambda: True)
    monkeypatch.setenv("WEB_ENABLE_BING_RSS", "true")
    monkeypatch.setenv("WEB_ENABLE_DUCKDUCKGO", "false")
    monkeypatch.setenv("WEB_SEARCH_DUAL_CHANNEL", "false")
    monkeypatch.setenv("WEB_BROWSE_READ_ENABLED", "0")
    monkeypatch.setenv("WEB_DEEPSEEK_SEARCH_ENABLED", "false")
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
            assert any(
                row["provider"] == "searxng" and row["status"] == "skipped"
                and row["reason"] == "provider_busy"
                for row in second["provider_outcomes"]
            )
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
        assert result["recoverable"] is True
        assert "retry" in result["recovery_hint"]
        assert "not empty" in result["recovery_hint"]
    assert admission._active == 0


def test_provider_exception_releases_admission(gateway, monkeypatch):
    def broken(*args):
        raise RuntimeError("provider failed")

    monkeypatch.setattr(gateway, "_search_searxng", broken)
    with pytest.raises(RuntimeError, match="provider failed"):
        gateway.search_exact("test")
    assert tool_gateway._SEARCH_ADMISSION._active == 0


def test_skipped_provider_does_not_turn_actual_empty_into_failure(
    gateway, monkeypatch
):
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
        assert result["recoverable"] is True
        assert "recovery_hint" in result


def test_expired_search_budget_is_not_reported_as_disabled(gateway):
    result = gateway.search_exact("test", deadline=time.monotonic() - 1)
    assert result["status"] == "unavailable"
    assert result["reason"] == "search_budget_exhausted"


def test_browse_provider_bypasses_search_admission(monkeypatch):
    monkeypatch.setattr(tool_gateway, "_SEARCH_ADMISSION", HttpAdmission(1, 1))
    monkeypatch.setattr(tool_gateway, "_browse_read_available", lambda: True)
    monkeypatch.setattr(
        GeneralWebGateway,
        "_search_browse",
        staticmethod(
            lambda query, limit, timeout: (
                [{"title": "browse", "url": "https://example.org/b"}],
                "",
            )
        ),
    )
    browser_gateway = GeneralWebGateway(search_strategy="browser_first")
    with tool_gateway._SEARCH_ADMISSION.acquire(
        "searxng", time.monotonic() + 5
    ) as held:
        assert held > 0
        result = browser_gateway.search_exact("question")
    assert result["status"] == "ok"
    assert result["providers_attempted"] == ["browse"]
    assert tool_gateway._SEARCH_ADMISSION._active == 0


@pytest.mark.parametrize("browser", ["ok", "offline", "missing", "challenge"])
def test_daily_research_without_docker_keeps_browser_and_public_fallback(monkeypatch, browser):
    for flag in ("WEB_DEEPSEEK_SEARCH_ENABLED", "WEB_ENABLE_SEARXNG", "NEWS_ENABLE_SEARXNG"):
        monkeypatch.setenv(flag, "false")
    monkeypatch.setenv("WEB_ENABLE_BING_RSS", "true")
    monkeypatch.setenv("WEB_SEARCH_STRATEGY", "research")
    monkeypatch.setattr(tool_gateway, "_browse_read_available", lambda: browser != "missing")
    row = {"title": "Example", "url": "https://example.org/guide"}
    outcome = {
        "ok": ([row], ""),
        "offline": ([], "browse:execution_failed"),
        "challenge": ([], "browse:human_action_required"),
    }
    monkeypatch.setattr(GeneralWebGateway, "_search_browse", lambda *args: outcome[browser])
    monkeypatch.setattr(GeneralWebGateway, "_search_bing_rss", lambda *args: ([row], ""))
    monkeypatch.setattr(GeneralWebGateway, "_search_searxng", lambda *args: pytest.fail("SearXNG"))
    result = GeneralWebGateway().search_exact("question", max_results=1)
    assert result["providers_attempted"] == {
        "ok": ["browse"],
        "offline": ["browse", "bing_rss"],
        "missing": ["bing_rss"],
        "challenge": ["browse"],
    }[browser]
    assert bool(result["results"]) == (browser != "challenge")


def test_search_admission_defaults_are_provider_specific(monkeypatch):
    names = [
        "WEB_SEARCH_GLOBAL_MAX_CALLS",
        "WEB_SEARCH_GLOBAL_MAX_PER_PROVIDER",
        *(f"WEB_SEARCH_{provider.upper()}_MAX_CALLS" for provider in SEARCH_PROVIDER_DEFAULTS),
    ]
    for name in names:
        monkeypatch.delenv(name, raising=False)
    admission = build_search_admission()
    assert admission.total == SEARCH_GLOBAL_DEFAULT
    assert admission._per_host_overrides == SEARCH_PROVIDER_DEFAULTS
    assert len(set(SEARCH_PROVIDER_DEFAULTS.values())) > 1


def test_search_admission_env_overrides_are_bounded(monkeypatch):
    monkeypatch.setenv("WEB_SEARCH_GLOBAL_MAX_CALLS", "6")
    monkeypatch.setenv("WEB_SEARCH_SEARXNG_MAX_CALLS", "5")
    monkeypatch.setenv("WEB_SEARCH_DUCKDUCKGO_HTML_MAX_CALLS", "99")
    admission = build_search_admission()
    assert admission.total == 6
    assert admission._per_host_overrides["searxng"] == 5
    assert admission._per_host_overrides["duckduckgo_html"] == 6
