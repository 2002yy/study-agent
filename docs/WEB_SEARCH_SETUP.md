# Web Search / Research Setup

This is the single runtime configuration guide for both Study Agent search paths:

- ordinary chat research (`WebLookupRun`), which must return visible sources or a truthful failure;
- the durable `NewsRun` workflow used by the Lab/group-news compatibility surface.

Current pass/fail evidence and latency measurements belong in
[`PROJECT_STATUS.md`](PROJECT_STATUS.md). The NewsRun implementation contract belongs in
[`NEWS_PIPELINE.md`](NEWS_PIPELINE.md).

Windows daily startup needs no Docker. It skips managed loopback SearXNG in the
child process even with older local settings. Custom endpoints retain their configuration.
Use `-StartSearXNG` for a managed Docker instance and a live SearXNG probe.
Restart the app to change modes. Neither mode installs the browser extension.

```env
NEWS_ENABLE_SEARXNG=false
NEWS_ENABLE_JINA_READER=false
NEWS_ENABLE_FIRECRAWL_READER=false
```

## 1. Search Paths

### Ordinary research

```text
User query
→ DeepSeek Search (only when separately enabled, authorized and capped)
→ paired browser (browse extension, when available)
→ SearXNG (optional)
→ Bing Web RSS (fallback)
→ DuckDuckGo HTML (last fallback)
→ validate title + public URL
→ optional relevant page read
→ ResearchRun truth + visible sources
```

Provider challenge, timeout, connection and HTTP failures are structured errors. Empty or
failed calls do not become `found` and do not enter model evidence.

The default `research` strategy continues past thin results. The paired browser
can use the user's existing site sessions. Check the connection with `browse status`.
Sign in at the destination in that browser. A local CLI check does not establish
that the extension is connected or a site is logged in. A human challenge pauses
the browser path. Never put account cookies in the application configuration.
Use `WEB_SEARCH_STRATEGY=browser_first` to prefer browser search and page reads.
Use `WEB_BROWSE_READ_ENABLED=false` to disable general paired search and reads.
Explicit site-pool searches have their own browser adapter.

Optional local Docker configuration:

```env
WEB_ENABLE_SEARXNG=true
SEARXNG_BASE_URL=http://127.0.0.1:8080
SEARXNG_ALLOW_LOOPBACK=true
WEB_SEARXNG_CATEGORIES=general
WEB_SEARCH_PROVIDER_TIMEOUT_SECONDS=6
WEB_SEARCH_TOTAL_TIMEOUT_SECONDS=8
WEB_ENABLE_BING_RSS=true
WEB_ENABLE_DUCKDUCKGO=true
WEB_BROWSE_SEARCH_TIMEOUT_SECONDS=24
WEB_RESEARCH_SEARCH_TOTAL_SECONDS=36
WEB_BROWSE_READ_TIMEOUT_SECONDS=35
```

Search provider calls have a process-local admission independent of the read HTTP
transport and the browser command slot. Browser providers (`browse`, `browse_sites`)
retain their own shared browser admission. Provider defaults differ by service
characteristic instead of using one limit for every provider:

```env
WEB_SEARCH_GLOBAL_MAX_CALLS=12
WEB_SEARCH_GLOBAL_MAX_PER_PROVIDER=4
WEB_SEARCH_SEARXNG_MAX_CALLS=6
WEB_SEARCH_BING_RSS_MAX_CALLS=3
WEB_SEARCH_DUCKDUCKGO_HTML_MAX_CALLS=1
WEB_SEARCH_DEEPSEEK_MAX_CALLS=4
```

The initial defaults are bounded choices, not measured provider limits: tune them for the
deployment's local SearXNG capacity, endpoint rate limits and latency. Global calls are
bounded 1-32 and per-provider calls 1-16. When a provider remains busy after a short wait,
it is skipped as `provider_busy` so enabled fallback providers still run. The optional
browser lane allows one in-flight lane per process and reports `browser_lane_busy` when
the slot is occupied; a full fast result list does not cancel that lane by count alone.

Autonomous research dispatch defaults to 16 simultaneous eligible tools (1-32);
same request-host reads default to 4 (1-8). With the explicit search-parallel
switch enabled, searches have an independent default of 8 (1-16) within that
total. HTTP connection admission defaults to 32 globally and 8 per host.
These are capacity limits, not throughput measurements. Autonomous research
now admits independent browser and media acquisitions alongside HTTP reads,
one job per browser/media lane within the turn, without changing the shared
browser-command or ASR/OCR compute limits. HTTP-first auto reads may overlap
even when browser fallback is enabled; any actual fallback must still acquire
the shared browser slot within its deadline. A fallback can still occupy its
worker while waiting for that slot. Comments, local vision and state-dependent
tools remain ordering barriers. This does not start a new planner round before
the current round drains. Set WEB_AUTONOMOUS_MIXED_READS=false to restore the
previous read grouping. Search concurrency remains opt-in; ordinary chat tool
dispatch is unchanged.
Provider request caps, model spend caps and research wall-clock limits do not
increase with worker capacity.

Browser searches have a 24-second allowance for the extension, navigation and
rendering. The research, browser_first and deepseek_first strategies share a
36-second search window and reserve up to 4 seconds for fallback. An explicit
site pool has 48 seconds plus the reserve, with 24 seconds per site by default.
Browser-assisted page reads have a 35-second window shared with HTTP and
bounded by the caller. The HTTP-only search defaults remain 6 seconds per
provider and 8 seconds total. These ceilings never extend the overall task
deadline or authorize additional paid calls.

### NewsRun

```text
User query
→ optional SearXNG search source
→ Google News RSS / Bing News RSS / RSSHub fallback
→ redirect resolution
→ canonical URL dedup
→ domain policy scoring/filtering
→ local reader extraction
→ optional Firecrawl fallback
→ optional Jina fallback
→ digest
→ group discussion
→ source trace
```

## 2. NewsRun Configurations

### A. Most stable default

Use this first if you only want the existing behavior:

```env
NEWS_ENABLE_SEARXNG=false
NEWS_ENABLE_JINA_READER=false
NEWS_ENABLE_FIRECRAWL_READER=false
```

This uses RSS feeds and local article extraction only.

### B. Better search candidates with local SearXNG

Use this when you have a working local SearXNG instance:

```env
NEWS_ENABLE_SEARXNG=true
SEARXNG_BASE_URL=http://127.0.0.1:8080
SEARXNG_ALLOW_LOOPBACK=true
NEWS_SEARXNG_CATEGORIES=news
NEWS_SOURCE_TIMEOUT_SECONDS=8
NEWS_SOURCE_MAX_ATTEMPTS=2
NEWS_SEARCH_DEADLINE_SECONDS=20
NEWS_RESOLVE_DEADLINE_SECONDS=10
NEWS_ARTICLE_DEADLINE_SECONDS=20
NEWS_ENABLE_JINA_READER=false
NEWS_ENABLE_FIRECRAWL_READER=false
```

SearXNG is used as an extra candidate source. If it returns 403, HTML, non-JSON, or times out, the pipeline falls back to RSS.

`NEWS_SEARXNG_CATEGORIES` is forwarded to SearXNG and defaults to `news`.
Search providers, redirect resolution, and selected article reads run concurrently.
`NEWS_SOURCE_TIMEOUT_SECONDS` is clamped to 1-30 seconds and
`NEWS_SOURCE_MAX_ATTEMPTS` is clamped to 1-3 attempts.

### C. Local/self-hosted extraction fallback with Firecrawl-compatible API

Use this when local trafilatura/readability extraction often fails and you have a self-hosted Firecrawl-compatible server:

```env
NEWS_ENABLE_SEARXNG=true
SEARXNG_BASE_URL=http://127.0.0.1:8080
NEWS_ENABLE_FIRECRAWL_READER=true
FIRECRAWL_BASE_URL=http://127.0.0.1:3002
FIRECRAWL_ALLOW_LOOPBACK=true
# FIRECRAWL_API_KEY=your_optional_key
NEWS_ENABLE_JINA_READER=false
```

Firecrawl fallback is attempted only after local extraction fails.

### D. Hosted Jina fallback

Use this only if you accept sending public article URLs to hosted Jina Reader:

```env
NEWS_ENABLE_JINA_READER=true
```

Jina fallback is attempted only after local extraction fails and, if enabled, after Firecrawl fallback fails.

## 3. Repository-managed SearXNG (SX1)

The loopback instance is defined by:

- `infra/searxng/compose.yml`: a single SearXNG service pinned to an image digest;
- `infra/searxng/settings.yml`: JSON enabled, limiter/public-instance/image-proxy disabled;
- ignored `infra/searxng/.env.local`: the machine secret and optional proxy values.

Normal startup never pulls or updates an image. It can recreate the service only from the pinned
image already present locally. Run the explicit upgrade entrypoint for first migration or after a
reviewed digest change:

```powershell
.\tools\upgrade-searxng.bat
```

The upgrade performs these operations in order:

1. create the ignored local env once; an existing secret is never rotated automatically;
2. make a timestamped same-directory backup of the active `settings.yml`;
3. pull only the digest already pinned in the tracked Compose file;
4. start an isolated candidate on `127.0.0.1:18080`;
5. require `/healthz`, exact image/config identity, and at least one valid real search;
6. stop and rename the old active container, then start the candidate configuration on `8080`;
7. automatically restore the old container if the new active fails deterministic identity/health checks;
8. remove the temporary candidate while retaining the stopped old container for at least seven days.

Inspect the active and retained containers without exposing the local secret:

```powershell
.\tools\manage-searxng.bat -Action Status -ProbeSearch
.\tools\manage-searxng.bat -Action ListRetained
```

Retained containers are never deleted automatically. After seven days, deletion requires the
exact timestamped name and `-ConfirmRemoval`; the command refuses early deletion. Upstream CAPTCHA,
rate limiting, or engine timeouts can make the live search probe `degraded` without changing the
fixed-image/config identity or triggering an update loop.

This SX1 surface remains loopback-only. It does not implement the separately frozen G17 LAN mode.

## 4. SearXNG Runtime Check

Start SearXNG, then open:

```text
http://127.0.0.1:8080/search?q=python&format=json
```

Expected result: JSON containing a non-empty `results` array for an ordinary query.

If you get 403 or HTML, JSON output is disabled on that instance. Ordinary research may fall
back to Bing RSS and DuckDuckGo; NewsRun may fall back to configured RSS. A fallback is not a
successful SearXNG health check.

Use three representative ordinary queries for release validation. Each query must return at
least three results with non-empty title and public URL in under 10 seconds. Also test challenge,
timeout and repeated-timeout fixtures; unit tests alone do not prove the local provider is up.

The API exposes a read-only diagnostic that does not delay the core `/health` readiness check.
`GET` never performs a network probe; the explicit live probe is a separate `POST`:

```text
GET  http://127.0.0.1:8000/health/providers
POST http://127.0.0.1:8000/health/providers/probe
```

The live probe first checks SearXNG `/healthz`, then performs one search with a five-second cap.
The response distinguishes `enabled`, `configured`, service `reachable` and
`search_capable`; a reachable service with slow/unresponsive engines is reported as degraded.
Fallback switches are reported as unprobed and never promoted to reachable without an actual
search.

## 5. Quick Firecrawl-compatible Check

The adapter assumes a Firecrawl-compatible scrape endpoint:

```text
POST {FIRECRAWL_BASE_URL}/v1/scrape
```

With a body similar to:

```json
{
  "url": "https://example.com/article",
  "formats": ["markdown"],
  "onlyMainContent": true
}
```

The adapter reads `data.markdown`, `markdown`, `data.content`, or `content` from the JSON response.

## 6. Safety Boundaries

- SearXNG is disabled unless `NEWS_ENABLE_SEARXNG=true`.
- Firecrawl is disabled unless `NEWS_ENABLE_FIRECRAWL_READER=true`.
- Jina is disabled unless `NEWS_ENABLE_JINA_READER=true`.
- Article target URLs must be public HTTP(S) URLs.
- Local SearXNG/Firecrawl service endpoints require explicit loopback flags.
- `file://`, localhost, loopback, private IP, and unsafe targets are rejected before hosted reader calls.
- Login/account/auth pages are filtered by domain policy before article reading.

## 7. Test Commands

```bash
ruff check src/ tests/
pytest tests/test_url_normalizer.py tests/test_news_redirect_dedup.py tests/test_domain_policy.py -v
pytest tests/test_reader_backends.py tests/test_searxng_source.py tests/test_firecrawl_reader.py -v
pytest tests/test_web_query_normalizer.py tests/test_persistent_web_agent.py tests/test_web_lookup_research_contract.py -v
pytest tests/ -v
```

## 8. Suggested Validation Queries

Use these to compare source quality:

```text
python urllib.parse redirect
Godot 4 export error
OpenAI API docs
LiteCDNet remote sensing change detection
```

For ordinary research, check that every claimed online result has a visible title and URL, and
that failure never reports `found`. For NewsRun, check the source block for:

- `来源：SearXNG/...` if SearXNG is enabled and working.
- `正文已读｜本地 trafilatura` or similar if local extraction works.
- `正文已读｜Firecrawl` if Firecrawl fallback was used.
- `正文已读｜Jina Reader` if Jina fallback was used.
