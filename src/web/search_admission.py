"""Process-local admission for outbound web search provider calls.

The general search gateway talks to providers with very different limits and
latency profiles: a self-hosted SearXNG service, the public Bing RSS endpoint,
DuckDuckGo's challenge-sensitive HTML endpoint, and the paid DeepSeek Search
API. Keep one bounded process-wide total while allowing each provider to be
configured independently instead of applying one slice to every service.
"""
from __future__ import annotations

from src.web.http_admission import HttpAdmission, _limit

# Initial bounded defaults; tune per deployment/provider after measuring limits.
SEARCH_PROVIDER_DEFAULTS: dict[str, int] = {
    "searxng": 6,
    "bing_rss": 3,
    "duckduckgo_html": 1,
    "deepseek": 4,
}
SEARCH_GLOBAL_DEFAULT = 12
SEARCH_PER_PROVIDER_FALLBACK = 4
_SEARCH_GLOBAL_MAX = 32
_SEARCH_PROVIDER_MAX = 16


def provider_search_limit(provider: str, default: int) -> int:
    return _limit(
        f"WEB_SEARCH_{provider.upper()}_MAX_CALLS", default, _SEARCH_PROVIDER_MAX
    )


def build_search_admission() -> HttpAdmission:
    total = _limit(
        "WEB_SEARCH_GLOBAL_MAX_CALLS", SEARCH_GLOBAL_DEFAULT, _SEARCH_GLOBAL_MAX
    )
    fallback = _limit(
        "WEB_SEARCH_GLOBAL_MAX_PER_PROVIDER",
        SEARCH_PER_PROVIDER_FALLBACK,
        _SEARCH_PROVIDER_MAX,
    )
    overrides = {
        provider: provider_search_limit(provider, default)
        for provider, default in SEARCH_PROVIDER_DEFAULTS.items()
    }
    return HttpAdmission(total, fallback, per_host_overrides=overrides)
