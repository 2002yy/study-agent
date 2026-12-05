"""Production fallback search contract retained from the retired research adapter."""

from __future__ import annotations

from typing import Any

import pytest

import src.web.tool_gateway as tool_gateway
from src.web.tool_gateway import GeneralWebGateway


def test_legacy_gateway_still_stops_after_first_nonempty_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(tool_gateway, "searxng_enabled", lambda: True)
    monkeypatch.setattr(
        tool_gateway,
        "search_searxng",
        lambda *args, **kwargs: [
            {"title": "first", "link": "https://example.test/first"}
        ],
    )
    monkeypatch.setenv("WEB_ENABLE_BING_RSS", "1")
    monkeypatch.setenv("WEB_ENABLE_DUCKDUCKGO", "1")

    def must_not_run(*args: Any, **kwargs: Any) -> tuple[list[dict[str, str]], str]:
        raise AssertionError("legacy fallback ran after a non-empty provider")

    monkeypatch.setattr(
        GeneralWebGateway, "_search_bing_rss", staticmethod(must_not_run)
    )
    monkeypatch.setattr(
        GeneralWebGateway, "_search_duckduckgo", staticmethod(must_not_run)
    )

    payload = GeneralWebGateway(search_strategy="fallback").search_exact("query")
    assert payload["status"] == "ok"
    assert payload["providers_attempted"] == ["searxng"]
