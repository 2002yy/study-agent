from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
import time
from typing import Any

import pytest

from src.web import tool_gateway
from src.web.search_router import DUAL, FAST, route_search
from src.web.tool_gateway import GeneralWebGateway


@pytest.fixture(autouse=True)
def _isolated_browser_lane_slot(monkeypatch):
    monkeypatch.setattr(tool_gateway, "_BROWSER_LANE_SLOT", Lock())


def _outcome(results: list[dict[str, str]]) -> dict[str, Any]:
    return {
        "results": results,
        "provider_errors": [],
        "providers_attempted": ["searxng"],
        "provider_outcomes": [
            {"provider": "searxng", "status": "ok", "reason": "results_found",
             "result_count": len(results)},
        ],
    }


def _row(title: str, url: str) -> dict[str, str]:
    return {"title": title, "url": url, "snippet": title}


def test_multi_constraint_cjk_queries_route_to_both_channels() -> None:
    assert route_search("劳动合同 试用期 最长 规定") == DUAL
    assert route_search("法国大革命 起因 三级会议") == DUAL
    assert route_search("PostgreSQL MVCC 多版本并发控制") == DUAL
    assert route_search("Notion Obsidian 对比 笔记软件") == DUAL


def test_english_or_domain_constrained_queries_stay_on_the_fast_path() -> None:
    assert route_search("FastAPI background task best practice") == FAST
    assert route_search("site:sqlite.org Sqlite WAL") == FAST
    assert route_search("SQLite 为什么快") == FAST
    assert route_search("") == FAST


def test_browser_rows_lead_and_duplicate_urls_are_dropped(monkeypatch) -> None:
    monkeypatch.setenv("WEB_SEARCH_DUAL_CHANNEL", "on")
    monkeypatch.setattr(
        tool_gateway,
        "_browser_search",
        lambda query, limit, timeout, engine: (
            [_row("试用期规定", "https://example.gov/a"),
             _row("劳动合同法", "https://example.com/b")],
            "",
        ),
    )
    gateway = GeneralWebGateway(search_strategy="fallback")
    monkeypatch.setattr(
        GeneralWebGateway,
        "_search_single",
        lambda self, query, limit: _outcome(
            [_row("旧结果", "https://example.com/b"),
             _row("劳动百科", "https://baike.example/c")]
        ),
    )

    outcome = gateway.search_exact("劳动合同 试用期 最长 规定", max_results=5)

    assert [row["url"] for row in outcome["results"]] == [
        "https://example.com/b",
        "https://baike.example/c",
        "https://example.gov/a",
    ]
    assert outcome["results"][2]["source"] == "browser_bing"
    browser = [
        row for row in outcome["provider_outcomes"]
        if row["provider"] == "browser_bing"
    ]
    assert browser and browser[0]["status"] == "ok"
    assert browser[0]["result_count"] == 2
    assert "browser_bing" in outcome["providers_attempted"]
    assert outcome["dual_channel"]["route"] == DUAL


def test_a_failed_browser_lane_is_diagnostic_not_fatal(monkeypatch) -> None:
    monkeypatch.setenv("WEB_SEARCH_DUAL_CHANNEL", "on")
    monkeypatch.setattr(
        tool_gateway,
        "_browser_search",
        lambda query, limit, timeout, engine: ([], "browse:browser_timeout"),
    )
    gateway = GeneralWebGateway(search_strategy="fallback")
    monkeypatch.setattr(
        GeneralWebGateway,
        "_search_single",
        lambda self, query, limit: _outcome([_row("旧结果", "https://example.com/a")]),
    )

    outcome = gateway.search_exact("劳动合同 试用期 最长 规定", max_results=5)

    assert [row["url"] for row in outcome["results"]] == ["https://example.com/a"]
    browser = [
        row for row in outcome["provider_outcomes"]
        if row["provider"] == "browser_bing"
    ]
    assert browser and browser[0]["status"] == "failed"
    assert browser[0]["reason"] == "timeout"
    assert any("browser_bing:browse:browser_timeout" == error
               for error in outcome["provider_errors"])


def test_browser_lane_rescues_an_empty_fast_channel(monkeypatch) -> None:
    """When the aggregate returns nothing, the browser rows still make a search."""

    monkeypatch.setenv("WEB_SEARCH_DUAL_CHANNEL", "on")
    monkeypatch.setattr(
        tool_gateway,
        "_browser_search",
        lambda query, limit, timeout, engine: (
            [_row("试用期最长", "https://example.gov/a")], ""
        ),
    )
    gateway = GeneralWebGateway(search_strategy="fallback")
    monkeypatch.setattr(
        GeneralWebGateway,
        "_search_single",
        lambda self, query, limit: _outcome([]),
    )

    outcome = gateway.search_exact("劳动合同 试用期 最长 规定", max_results=5)

    assert outcome["status"] == "ok"
    assert [row["url"] for row in outcome["results"]] == ["https://example.gov/a"]


def test_both_waits_share_one_deadline(monkeypatch) -> None:
    """The merge must not add a second, independent wait after the fast search."""

    monkeypatch.setenv("WEB_SEARCH_DUAL_CHANNEL", "on")
    monkeypatch.setenv("WEB_DUAL_CHANNEL_TOTAL_SECONDS", "1.0")

    release = Event()
    slot = tool_gateway._BROWSER_LANE_SLOT

    def slow(query: str, limit: int, timeout: float, engine: str):
        assert release.wait(5)
        return [_row("慢结果", "https://example.com/slow")], ""

    monkeypatch.setattr(tool_gateway, "_browser_search", slow)
    gateway = GeneralWebGateway(search_strategy="fallback")
    monkeypatch.setattr(
        GeneralWebGateway,
        "_search_single",
        lambda self, query, limit: _outcome([_row("快", "https://example.com/fast")]),
    )

    started = time.monotonic()
    outcome = gateway.search_exact("劳动合同 试用期 最长 规定", max_results=5)
    elapsed = time.monotonic() - started
    try:
        assert slot.locked()
        # A second optional lane must not start while the timed-out one runs.
        assert gateway._start_browser_lane("劳动合同 试用期 最长 规定", 5) is None
    finally:
        release.set()
    assert slot.acquire(timeout=5)
    slot.release()

    assert elapsed < 1.5
    assert [row["url"] for row in outcome["results"]] == ["https://example.com/fast"]
    browser = [
        row for row in outcome["provider_outcomes"]
        if row["provider"] == "browser_bing"
    ]
    assert browser and browser[0]["status"] == "failed"
    assert browser[0]["reason"] == "timeout"


def test_source_label_follows_the_configured_engine(monkeypatch) -> None:
    monkeypatch.setenv("WEB_SEARCH_DUAL_CHANNEL", "on")
    monkeypatch.setenv("WEB_DUAL_CHANNEL_ENGINE", "brave")
    seen: list[str] = []

    def engine_label(query: str, limit: int, timeout: float, engine: str):
        seen.append(engine)
        return [_row("示例", "https://example.org/x")], ""

    monkeypatch.setattr(tool_gateway, "_browser_search", engine_label)
    gateway = GeneralWebGateway(search_strategy="fallback")
    monkeypatch.setattr(
        GeneralWebGateway,
        "_search_single",
        lambda self, query, limit: _outcome([]),
    )

    outcome = gateway.search_exact("劳动合同 试用期 最长 规定", max_results=5)

    assert seen == ["brave"]
    assert outcome["results"][0]["source"] == "browser_brave"
    assert outcome["dual_channel"]["engine"] == "brave"
    assert "browser_brave" in outcome["providers_attempted"]
    assert any(row["provider"] == "browser_brave" for row in outcome["provider_outcomes"])


def test_full_fast_results_do_not_cancel_browser_lane_by_count(monkeypatch) -> None:
    monkeypatch.setenv("WEB_SEARCH_DUAL_CHANNEL", "on")
    started, release = Event(), Event()

    def slow(query: str, limit: int, timeout: float, engine: str):
        started.set()
        assert release.wait(5)
        return [_row("browser", "https://example.org/browser")], ""

    monkeypatch.setattr(tool_gateway, "_browser_search", slow)
    gateway = GeneralWebGateway(search_strategy="fallback")
    monkeypatch.setattr(
        GeneralWebGateway,
        "_search_single",
        lambda self, query, limit: _outcome(
            [_row("fast", "https://example.org/fast")]
        ),
    )

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(
            gateway.search_exact, "劳动合同 试用期 最长 规定", max_results=1
        )
        try:
            assert started.wait(5)
            time.sleep(0.05)
            assert not future.done()
        finally:
            release.set()
        result = future.result(timeout=5)

    assert [row["url"] for row in result["results"]] == ["https://example.org/fast"]
    assert result["dual_channel"]["browser_rows"] == 1
    browser = [
        row for row in result["provider_outcomes"]
        if row["provider"] == "browser_bing"
    ]
    assert browser and browser[0]["status"] == "ok"
    assert result["provider_errors"] == []


def test_busy_lane_is_visible_in_exact_and_detailed_search(monkeypatch) -> None:
    monkeypatch.setenv("WEB_SEARCH_DUAL_CHANNEL", "on")
    monkeypatch.setattr(
        GeneralWebGateway,
        "_search_single",
        lambda self, query, limit: _outcome(
            [_row("fast", "https://example.org/fast")]
        ),
    )
    gateway = GeneralWebGateway(search_strategy="fallback")
    with tool_gateway._BROWSER_LANE_SLOT:
        result = gateway.search_exact("劳动合同 试用期 最长 规定")
        assert result["dual_channel"]["reason"] == "browser_lane_busy"
        assert result["providers_attempted"] == ["searxng"]
        assert any(
            row["reason"] == "browser_lane_busy"
            for row in result["provider_outcomes"]
        )
        detailed = gateway.search_detailed("劳动合同 试用期 最长 规定")
        assert detailed["dual_channel"]["reason"] == "browser_lane_busy"
        assert detailed["dual_channel_traces"][0]["reason"] == "browser_lane_busy"


def test_the_lane_does_not_start_when_disabled_or_irrelevant(monkeypatch) -> None:
    calls: list[str] = []

    def fail(query: str, limit: int, timeout: float, engine: str):
        calls.append(query)
        raise AssertionError("browser lane must not start")

    monkeypatch.setattr(tool_gateway, "_browser_search", fail)
    gateway = GeneralWebGateway(search_strategy="fallback")
    monkeypatch.setattr(
        GeneralWebGateway,
        "_search_single",
        lambda self, query, limit: _outcome([]),
    )

    monkeypatch.delenv("WEB_SEARCH_DUAL_CHANNEL", raising=False)
    gateway.search_exact("劳动合同 试用期 最长 规定", max_results=5)
    monkeypatch.setenv("WEB_SEARCH_DUAL_CHANNEL", "on")
    gateway.search_exact("FastAPI background task best practice", max_results=5)
    gateway.search_exact("site:sqlite.org Sqlite WAL", max_results=5)

    assert calls == []


def test_full_fast_channel_preserves_distinct_browser_candidate(monkeypatch):
    monkeypatch.setenv("WEB_SEARCH_DUAL_CHANNEL", "on")
    monkeypatch.setattr(tool_gateway, "_browser_search", lambda *args: (
        [_row("duplicate", "https://example.org/one"),
         _row("independent", "https://example.org/browser")], "",
    ))
    monkeypatch.setattr(GeneralWebGateway, "_search_single", lambda self, query, limit: _outcome([
        _row("first", "https://example.org/one"),
        _row("second", "https://example.org/two"),
        _row("third", "https://example.org/three"),
    ]))
    result = GeneralWebGateway(search_strategy="fallback").search_exact(
        "劳动合同 试用期 最长 规定", max_results=3,
    )
    assert [row["url"] for row in result["results"]] == [
        "https://example.org/one", "https://example.org/two",
        "https://example.org/browser",
    ]
