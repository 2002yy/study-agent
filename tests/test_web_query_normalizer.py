from __future__ import annotations

from datetime import datetime, timezone

import pytest

from src.web.query_normalizer import normalize_web_query
from src.web.tool_gateway import GeneralWebGateway


def test_gpt56sol_is_normalized_without_claiming_product_existence():
    normalized = normalize_web_query(
        "联网看看gpt5.6sol",
        now=datetime(2026, 7, 13, 4, 0, tzinfo=timezone.utc),
    )

    assert normalized.canonical_query == "GPT-5.6 Sol"
    assert normalized.query_variants[0] == "GPT-5.6 Sol"
    assert "gpt5.6sol" in normalized.query_variants
    assert "联网看看gpt5.6sol" in normalized.query_variants
    assert "gpt5.6sol" in normalized.entity_aliases
    assert normalized.search_directive_removed is True
    assert normalized.as_of_date == "2026-07-13"


def test_english_search_directive_is_removed_from_focused_query():
    normalized = normalize_web_query(
        "Please search the web for GPT5.6Sol",
        now=datetime(2026, 7, 13, 4, 0, tzinfo=timezone.utc),
    )

    assert normalized.canonical_query == "GPT-5.6 Sol"
    assert normalized.search_directive_removed is True
    assert normalized.raw_query == "Please search the web for GPT5.6Sol"


def test_compact_model_pattern_does_not_partially_rewrite_larger_words():
    normalized = normalize_web_query(
        "gpt5.6solution design",
        now=datetime(2026, 7, 13, 4, 0, tzinfo=timezone.utc),
    )

    assert normalized.canonical_query == "gpt5.6solution design"
    assert normalized.entity_aliases == ()


def test_latest_query_records_freshness_window_and_current_month_variant():
    normalized = normalize_web_query(
        "GPT5.6Sol 最新进展",
        now=datetime(2026, 7, 13, 4, 0, tzinfo=timezone.utc),
    )

    assert normalized.freshness_requested is True
    assert normalized.freshness_days == 30
    assert any("July 2026" in variant for variant in normalized.query_variants)


def test_explicit_year_does_not_inject_current_month():
    normalized = normalize_web_query(
        "GPT5.6Sol 2025 发布",
        now=datetime(2026, 7, 13, 4, 0, tzinfo=timezone.utc),
    )

    assert all("July 2026" not in variant for variant in normalized.query_variants)


def test_detailed_search_reports_empty_without_inferring_nonexistence(monkeypatch):
    gateway = GeneralWebGateway(search_strategy="fallback")
    attempted: list[str] = []

    def empty_search(query: str, limit: int):
        attempted.append(query)
        return {
            "results": [],
            "provider_errors": [],
            "providers_attempted": ["test"],
        }

    monkeypatch.setattr(gateway, "_search_single", empty_search)
    monkeypatch.setattr("src.web.tool_gateway.searxng_enabled", lambda: True)

    payload = gateway.search_detailed(
        "gpt5.6sol",
        now=datetime(2026, 7, 13, 4, 0, tzinfo=timezone.utc),
    )

    assert payload["status"] == "empty"
    assert payload["reason"] == "providers_returned_no_results"
    assert payload["results"] == []
    assert payload["attempted_queries"] == attempted
    assert attempted[0] == "GPT-5.6 Sol"
    assert "nonexistent" not in str(payload).lower()


def test_detailed_search_prefers_canonical_variant_and_stops_after_results(monkeypatch):
    gateway = GeneralWebGateway(search_strategy="fallback")
    attempted: list[str] = []

    def search(query: str, limit: int):
        attempted.append(query)
        if query == "GPT-5.6 Sol":
            return {
                "results": [
                    {
                        "title": "Official model page",
                        "url": "https://example.test/model",
                        "snippet": "model details",
                        "source": "test",
                        "published_at": "2026-07-13",
                    }
                ],
                "provider_errors": [],
                "providers_attempted": ["test"],
            }
        return {
            "results": [],
            "provider_errors": [],
            "providers_attempted": ["test"],
        }

    monkeypatch.setattr(gateway, "_search_single", search)

    payload = gateway.search_detailed(
        "gpt5.6sol",
        now=datetime(2026, 7, 13, 4, 0, tzinfo=timezone.utc),
    )

    assert payload["status"] == "ok"
    assert payload["reason"] == "results_found"
    assert attempted == ["GPT-5.6 Sol"]
    assert payload["results"][0]["title"] == "Official model page"


def test_provider_fallbacks_share_one_bounded_search_budget(monkeypatch):
    gateway = GeneralWebGateway(search_strategy="fallback")
    clock = [0.0]
    captured: dict[str, float] = {}

    monkeypatch.setenv("WEB_ENABLE_SEARXNG", "true")
    monkeypatch.setenv("WEB_SEARCH_PROVIDER_TIMEOUT_SECONDS", "6")
    monkeypatch.setenv("WEB_SEARCH_TOTAL_TIMEOUT_SECONDS", "8")
    monkeypatch.setattr("src.web.tool_gateway.time.monotonic", lambda: clock[0])
    monkeypatch.setattr("src.web.tool_gateway.searxng_enabled", lambda: True)

    def slow_provider(_query, *, timeout, **_kwargs):
        captured["timeout"] = timeout
        # Model elapsed provider work, not the number of clock observations.
        clock[0] = 7.9
        return []

    monkeypatch.setattr("src.web.tool_gateway.search_searxng", slow_provider)
    monkeypatch.setattr(
        "src.web.tool_gateway.get_last_searxng_error", lambda: "provider_timeout"
    )
    monkeypatch.setattr(
        gateway,
        "_search_bing_rss",
        lambda *_args: pytest.fail("Bing must not start after the total budget"),
    )
    monkeypatch.setattr(
        gateway,
        "_search_duckduckgo",
        lambda *_args: pytest.fail("DuckDuckGo must not start after the total budget"),
    )

    payload = gateway.search_exact("bounded fallback")

    assert captured["timeout"] == 6.0
    assert payload["status"] == "unavailable"
    assert "bing_rss:search_budget_exhausted" in payload["provider_errors"]
    assert "duckduckgo_html:search_budget_exhausted" in payload["provider_errors"]
