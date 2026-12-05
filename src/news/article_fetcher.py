"""Article fetching with DNS/IP security validation."""

from __future__ import annotations

import ipaddress
import os
import re
import time
from collections.abc import MutableMapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from src.news.article_extractor import (
    article_method_label as _article_method_label,
    decode_html_payload as _decode_html_payload,
    decompress_transport_payload as _decompress_transport_payload,
)
from src.news.domain_policy import article_priority_adjustment, should_fetch_article
from src.news import raw_content
from src.news.readers.firecrawl_reader import firecrawl_enabled, read_with_firecrawl
from src.news.readers.jina_reader import read_with_jina_reader
from src.news.readers.local_reader import read_html_locally
from src.news.url_normalizer import is_probable_article_page_url
from src.web.concurrency import BoundedTask, run_bounded
from src.web.safe_http import (
    MAX_BYTES_HTML,
    MAX_DECOMPRESSED,
    SafeFetchError,
    SafeFetchRefusal,
    safe_fetch_result,
)


@dataclass(frozen=True)
class ArticleReadResult:
    """Structured result for article content fetching."""

    ok: bool
    text: str = ""
    method: str = ""
    requested_url: str = ""
    final_url: str = ""
    content_type: str = ""
    reason: str = ""
    author: str = ""
    links: tuple[dict[str, Any], ...] = ()
    truncated: bool = False
    page_count: int = 0
    pages_with_text: int = 0


# ── Cache ─────────────────────────────────────────────────────────────

_ARTICLE_CACHE: dict[str, tuple[float, str, str, str, str, tuple[dict[str, Any], ...], dict[str, Any]]] = {}
_ARTICLE_CACHE_TTL = 1800
_ARTICLE_CACHE_MAX_SIZE = 32


def _prune_cache(
    cache: MutableMapping[str, Any],
    ttl: float,
    max_size: int,
    now: float,
) -> None:
    expired = [
        key for key, (created_at, *_) in cache.items() if now - created_at >= ttl
    ]
    for key in expired:
        cache.pop(key, None)

    while len(cache) >= max_size:
        oldest_key = min(cache, key=lambda k: cache[k][0])
        cache.pop(oldest_key, None)


def _prune_article_cache(now: float) -> None:
    _prune_cache(_ARTICLE_CACHE, _ARTICLE_CACHE_TTL, _ARTICLE_CACHE_MAX_SIZE, now)


# ── Reader backend settings ────────────────────────────────────────────


def _env_flag(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def jina_fallback_enabled() -> bool:
    """Return whether hosted Jina Reader fallback is explicitly enabled."""
    return _env_flag("NEWS_ENABLE_JINA_READER", default=False)


# ── DNS / IP security helpers ─────────────────────────────────────────


def _check_dns_target_safe(hostname: str) -> bool:
    """Resolve hostname and reject if it points to a private/internal address.

    Delegates to the shared resolver so that, when ``SAFE_HTTP_DOH_URL`` is set, the
    Reader validates the SAME real public IPs the transport will connect to (no
    fake-IP bypass, fail closed on DNS failure).
    """
    try:
        from src.web.safe_http import host_resolves_public

        return host_resolves_public(hostname)
    except Exception:  # noqa: BLE001
        return False


def _is_fetchable_article_url(url: str) -> bool:
    try:
        parsed = urlparse((url or "").strip())
    except Exception:
        return False

    if parsed.scheme not in {"http", "https"}:
        return False

    host = parsed.hostname or ""
    if not host:
        return False

    lowered = host.lower()
    if lowered in {"localhost"}:
        return False

    try:
        ip = ipaddress.ip_address(lowered)
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            return False
    except ValueError:
        # Hostname is not an IP literal — resolve via DNS
        if not _check_dns_target_safe(host):
            return False

    return True


# ── Article fetching ──────────────────────────────────────────────────


def _fetch_html_payload(
    url: str,
    timeout: float,
    max_bytes: int,
) -> tuple[str, str, str, str]:
    """Return (html_text, final_url, content_type, reason).

    reason is empty on success, otherwise a diagnostic key like
    "non_html_resource", "empty_response", etc. A security refusal propagates
    (``SafeFetchRefusal``) so callers never route it into a weaker fallback.
    """
    try:
        deadline = time.monotonic() + float(timeout)
        result = safe_fetch_result(url, timeout=float(timeout), max_bytes=max_bytes, deadline=deadline)
    except SafeFetchRefusal:
        raise
    except SafeFetchError as exc:
        # Preserve the stable transport reason (site_challenge, http_403,
        # decompress_failed, deadline_exhausted, ...) instead of flattening every
        # ordinary failure into "fetch_failed". Still fail-closed: no weaker
        # fallback is entered.
        return "", url, "", exc.reason or "fetch_failed"
    except Exception:  # noqa: BLE001 - ordinary network/status failure
        return "", url, "", "fetch_failed"

    final_url = result["final_url"]
    if final_url and not _is_fetchable_article_url(final_url):
        return "", final_url or url, "", "unsafe_redirect_target"

    content_type = result["content_type"]
    if "html" not in content_type.lower() and "text" not in content_type.lower():
        return "", final_url or url, content_type, "non_html_resource"

    payload = _decompress_transport_payload(result["raw"], result["content_encoding"])
    if len(payload) > MAX_DECOMPRESSED:  # decompression-bomb guard, NOT the wire cap
        return "", final_url or url, content_type, "response_too_large"
    return _decode_html_payload(payload, content_type), final_url or url, content_type, ""


def _fetch_text_payload(
    url: str,
    timeout: int,
    max_bytes: int,
) -> tuple[str, str, str, str]:
    """Return (text, final_url, content_type, reason) for any textual resource.

    Unlike :func:`_fetch_html_payload` this accepts XML/JSON inventories (e.g.
    ``/sitemap.xml``). Uses the shared safe transport; a security refusal
    propagates.
    """
    try:
        deadline = time.monotonic() + float(timeout)
        result = safe_fetch_result(url, timeout=float(timeout), max_bytes=max_bytes, deadline=deadline)
    except SafeFetchRefusal:
        raise
    except SafeFetchError as exc:
        # Preserve the stable transport reason (site_challenge, http_403,
        # decompress_failed, deadline_exhausted, ...) instead of flattening every
        # ordinary failure into "fetch_failed". Still fail-closed: no weaker
        # fallback is entered.
        return "", url, "", exc.reason or "fetch_failed"
    except Exception:  # noqa: BLE001 - ordinary network/status failure
        return "", url, "", "fetch_failed"

    final_url = result["final_url"]
    if final_url and not _is_fetchable_article_url(final_url):
        return "", final_url or url, "", "unsafe_redirect_target"

    content_type = result["content_type"]
    lowered = content_type.lower()
    if not any(token in lowered for token in ("html", "text", "xml", "json", "javascript")):
        return "", final_url or url, content_type, "non_text_resource"

    payload = _decompress_transport_payload(result["raw"], result["content_encoding"])
    if len(payload) > MAX_DECOMPRESSED:  # decompression-bomb guard, NOT the wire cap
        return "", final_url or url, content_type, "response_too_large"
    return _decode_html_payload(payload, content_type), final_url or url, content_type, ""


def _fetch_binary_payload(
    url: str,
    timeout: int,
    max_bytes: int,
) -> tuple[bytes, str, str, str]:
    """Return (bytes, final_url, content_type, reason) for a binary resource."""

    try:
        deadline = time.monotonic() + float(timeout)
        result = safe_fetch_result(url, timeout=float(timeout), max_bytes=max_bytes, deadline=deadline)
    except SafeFetchRefusal:
        raise
    except SafeFetchError as exc:
        return b"", url, "", exc.reason or "fetch_failed"
    except Exception:  # noqa: BLE001 - ordinary network/status failure
        return b"", url, "", "fetch_failed"
    final_url = result["final_url"]
    if final_url and not _is_fetchable_article_url(final_url):
        return b"", final_url or url, "", "unsafe_redirect_target"
    payload = _decompress_transport_payload(result["raw"], result["content_encoding"])
    if len(payload) > max(max_bytes, MAX_DECOMPRESSED):
        return b"", final_url or url, result["content_type"], "response_too_large"
    return payload, final_url or url, result["content_type"], ""


def _try_firecrawl(url: str, timeout: int, max_chars: int) -> tuple[str, str]:
    if not firecrawl_enabled():
        return "", ""
    result = read_with_firecrawl(url, timeout=timeout, max_chars=max_chars)
    if result.ok:
        return result.text, result.method
    return "", ""


def _try_jina(url: str, timeout: int, max_chars: int) -> tuple[str, str]:
    if not jina_fallback_enabled():
        return "", ""
    result = read_with_jina_reader(url, timeout=timeout, max_chars=max_chars)
    if result.ok:
        return result.text, result.method
    return "", ""


def _looks_like_pdf_url(url: str) -> bool:
    """A PDF endpoint is not always spelled `.pdf`.

    Publishers expose the same document as `/paper/pdf`, `/pdf/123` or
    `/download?format=pdf`. The path, not the query, decides: a `/pdf` suffix
    is the document, while `/pdfs/` is a different segment and must not match.
    """

    path = str(url or "").split("?", 1)[0].split("#", 1)[0].lower()
    return path.endswith(".pdf") or path.endswith("/pdf") or "/pdf/" in path


def fetch_article_read_result(
    url: str,
    timeout: int = 8,
    max_bytes: int = MAX_BYTES_HTML,
    max_chars: int = 5000,
    deadline: float | None = None,
) -> ArticleReadResult:
    """Fetch article and return a structured result with failure diagnostics.

    `deadline` is a `time.monotonic()` instant shared with the caller's
    read budget. The network timeout bounds the download; the deadline also
    bounds PDF text extraction, which is CPU work the socket timeout cannot
    interrupt.
    """

    read_deadline = (
        float(deadline)
        if deadline is not None
        else time.monotonic() + max(1, int(timeout))
    )
    requested = (url or "").strip()
    fragment = urlparse(requested).fragment
    # A section read and a full-page read are different bodies; sharing one
    # cache slot made the second read return the other one's text.
    cache_key = requested
    url = requested.split("#", 1)[0]
    if not url or not _is_fetchable_article_url(url):
        return ArticleReadResult(ok=False, requested_url=url, reason="unsafe_or_empty_url")

    now = time.time()
    _prune_article_cache(now)

    cached = _ARTICLE_CACHE.get(cache_key)
    if cached and cached[1] and now - cached[0] < _ARTICLE_CACHE_TTL:
        cached_meta = cached[6] if len(cached) > 6 else {}
        return ArticleReadResult(
            ok=True,
            text=cached[1],
            method=cached[2],
            author=cached[3],
            requested_url=url,
            final_url=cached[4] if len(cached) > 4 else "",
            links=cached[5] if len(cached) > 5 else (),
            truncated=bool(cached_meta.get("truncated")),
            page_count=int(cached_meta.get("pages") or 0),
            pages_with_text=int(cached_meta.get("pages_with_text") or 0),
        )

    try:
        pdf_url = _looks_like_pdf_url(url)
        if pdf_url:
            data, final_url, content_type, reason = _fetch_binary_payload(
                url, timeout=timeout, max_bytes=max(max_bytes, 12_000_000)
            )
            if reason:
                return ArticleReadResult(
                    ok=False,
                    requested_url=url,
                    final_url=final_url,
                    content_type=content_type,
                    reason=reason,
                )
            parsed = raw_content.extract_pdf_text(
                data, max_chars=max_chars, deadline=read_deadline
            )
            if parsed.text:
                _ARTICLE_CACHE[cache_key] = (
                    now, parsed.text, "pdf_text", "", final_url or url, (),
                    {
                        "truncated": parsed.truncated,
                        "pages": parsed.total_pages,
                        "pages_with_text": parsed.pages_with_text,
                    },
                )
                return ArticleReadResult(
                    ok=True,
                    text=parsed.text,
                    method="pdf_text",
                    requested_url=url,
                    final_url=final_url,
                    content_type=content_type,
                    truncated=parsed.truncated,
                    page_count=parsed.total_pages,
                    pages_with_text=parsed.pages_with_text,
                )
            return ArticleReadResult(
                ok=False,
                requested_url=url,
                final_url=final_url,
                content_type=content_type,
                reason=parsed.reason or "pdf_unreadable",
            )

        payload, final_url, content_type, reason = _fetch_html_payload(
            url, timeout=timeout, max_bytes=max_bytes
        )
        if reason == "non_html_resource":
            lowered = (content_type or "").lower()
            looks_pdf = "pdf" in lowered or _looks_like_pdf_url(final_url or url)
            if looks_pdf:
                # The HTML probe already paid for the first response; a PDF
                # served from a non-`.pdf` endpoint is still a PDF and gets the
                # binary cap. Reusing the 2 MiB HTML cap refused 3-10 MB papers.
                data, final_url, content_type, reason = _fetch_binary_payload(
                    url, timeout=timeout, max_bytes=max(max_bytes, 12_000_000)
                )
                if not reason:
                    parsed = raw_content.extract_pdf_text(
                        data, max_chars=max_chars, deadline=read_deadline
                    )
                    if parsed.text:
                        _ARTICLE_CACHE[cache_key] = (
                            now, parsed.text, "pdf_text", "", final_url or url, (),
                            {
                                "truncated": parsed.truncated,
                                "pages": parsed.total_pages,
                                "pages_with_text": parsed.pages_with_text,
                            },
                        )
                        return ArticleReadResult(
                            ok=True,
                            text=parsed.text,
                            method="pdf_text",
                            requested_url=url,
                            final_url=final_url,
                            content_type=content_type,
                            truncated=parsed.truncated,
                            page_count=parsed.total_pages,
                            pages_with_text=parsed.pages_with_text,
                        )
                    return ArticleReadResult(
                        ok=False,
                        requested_url=url,
                        final_url=final_url,
                        content_type=content_type,
                        reason=parsed.reason or "pdf_unreadable",
                    )
            else:
                # JSON and other non-HTML text still arrives through the same
                # safe transport; binary payloads keep failing closed below.
                payload, final_url, content_type, reason = _fetch_text_payload(
                    url, timeout=timeout, max_bytes=max_bytes
                )
        if reason:
            return ArticleReadResult(
                ok=False,
                requested_url=url,
                final_url=final_url,
                content_type=content_type,
                reason=reason,
            )

        kind = raw_content.kind_for(content_type, final_url or url, payload)
        if kind != "html" and not (
            kind == "unknown" and raw_content.looks_like_html(payload)
        ):
            if kind == "xml":
                feed = raw_content.feed_summary(payload, max_chars)
                if feed:
                    text, method = feed, "feed_text"
                else:
                    text, method = raw_content.clamp(payload, max_chars), "raw_xml"
            else:
                text, method = raw_content.render_raw(kind, payload, max_chars)
            if text:
                _ARTICLE_CACHE[cache_key] = (now, text, method, "", final_url or url, (), {})
                return ArticleReadResult(
                    ok=True,
                    text=text,
                    method=method,
                    requested_url=url,
                    final_url=final_url,
                    content_type=content_type,
                )
            if kind not in {"unknown", "html"}:
                return ArticleReadResult(
                    ok=False,
                    requested_url=url,
                    final_url=final_url,
                    content_type=content_type,
                    reason="empty_text_resource",
                )
            if kind == "unknown":
                return ArticleReadResult(
                    ok=False,
                    requested_url=url,
                    final_url=final_url,
                    content_type=content_type,
                    reason="non_html_resource",
                )
        html = payload

        if html:
            if fragment:
                section = raw_content.section_text(html, fragment, max_chars)
                if section:
                    _ARTICLE_CACHE[cache_key] = (
                        now, section, "section_text", "", final_url or url, (), {}
                    )
                    return ArticleReadResult(
                        ok=True,
                        text=section,
                        method="section_text",
                        requested_url=url,
                        final_url=final_url,
                        content_type=content_type,
                    )
            local_result = read_html_locally(
                html,
                url=final_url or url,
                max_chars=max_chars,
            )
            if local_result.ok:
                text = local_result.text
                tables = raw_content.tables_to_markdown(html, max_chars=max_chars)
                metadata = raw_content.page_metadata(html)
                toc = raw_content.page_toc(html, final_url or url)
                links = raw_content.citation_links(
                    html, final_url or url, max_chars=max_chars
                )
                link_items = tuple(raw_content.citation_link_items(
                    html, final_url or url
                ))
                extras = []
                if fragment:
                    extras.append(
                        f"[section #{fragment} not found; returned the whole page]"
                    )
                if metadata:
                    extras.append(metadata)
                if toc:
                    extras.append(toc)
                if tables:
                    extras.append(f"[tables]\n{tables}")
                if links:
                    extras.append(links)
                if extras:
                    text = raw_content.clamp(
                        text + "\n\n" + "\n\n".join(extras), max_chars
                    )
                _ARTICLE_CACHE[cache_key] = (
                    now, text, local_result.method, local_result.author,
                    final_url or url, link_items, {},
                )
                return ArticleReadResult(
                    ok=True,
                    text=text,
                    method=local_result.method,
                    author=local_result.author,
                    requested_url=url,
                    final_url=final_url,
                    content_type=content_type,
                    links=link_items,
                )

        fallback_url = final_url or url
        text, method = _try_firecrawl(fallback_url, timeout=timeout, max_chars=max_chars)
        if text:
            _ARTICLE_CACHE[cache_key] = (now, text, method, "", fallback_url, (), {})
            return ArticleReadResult(
                ok=True,
                text=text,
                method=method,
                requested_url=url,
                final_url=fallback_url,
            )

        text, method = _try_jina(fallback_url, timeout=timeout, max_chars=max_chars)
        if text:
            _ARTICLE_CACHE[cache_key] = (now, text, method, "", fallback_url, (), {})
            return ArticleReadResult(
                ok=True,
                text=text,
                method=method,
                requested_url=url,
                final_url=fallback_url,
            )

        return ArticleReadResult(
            ok=False,
            requested_url=url,
            final_url=final_url or url,
            reason=("rendered_body_unavailable"
                    if html and any(marker in html for marker in ("__NUXT__", "__NEXT_DATA__"))
                    else "all_backends_failed"),
        )
    except SafeFetchRefusal as refusal:
        # Security refusals are fail-closed: never fall back to a weaker reader.
        return ArticleReadResult(
            ok=False, requested_url=url, reason=f"security_refused:{refusal.reason}"
        )
    except Exception as exc:
        text, method = _try_firecrawl(url, timeout=timeout, max_chars=max_chars)
        if text:
            _ARTICLE_CACHE[cache_key] = (now, text, method, "", url, (), {})
            return ArticleReadResult(
                ok=True,
                text=text,
                method=method,
                requested_url=url,
            )

        text, method = _try_jina(url, timeout=timeout, max_chars=max_chars)
        if text:
            _ARTICLE_CACHE[cache_key] = (now, text, method, "", url, (), {})
            return ArticleReadResult(
                ok=True,
                text=text,
                method=method,
                requested_url=url,
            )

        return ArticleReadResult(
            ok=False,
            requested_url=url,
            reason=f"exception:{type(exc).__name__}:{exc}",
        )


# ── Article priority & enrichment ─────────────────────────────────────


def _article_fetch_priority(item: dict, query_text: str = "") -> int:
    source = (item.get("source") or "").lower()
    title = (item.get("title") or "").lower()
    link = (item.get("resolved_link") or item.get("link") or "").lower()
    published_at = (item.get("published_at") or "").lower()

    score = 100 + article_priority_adjustment(item, query_text)

    transit_domains = ["news.google.com", "bing.com/news"]
    if any(d in link for d in transit_domains):
        score += 60

    trusted_sources = [
        "infoq",
        "51cto",
        "36kr",
        "cnbeta",
        "sina",
        "新浪",
        "中国科技网",
        "huggingface",
        "medium.com",
        "dev.to",
    ]
    if any(src.lower() in source or src.lower() in link for src in trusted_sources):
        score -= 10

    if query_text:
        query_lower = query_text.lower()
        query_words = [w for w in query_lower.split() if len(w) >= 2]
        match_count = sum(1 for w in query_words if w in title)
        score -= min(match_count * 8, 24)

    if published_at:
        if re.search(r"202[4-6]", published_at):
            score -= 5

    return score


def _apply_article_read_result(item: dict, result: ArticleReadResult) -> None:
    item["article_url"] = result.requested_url
    item["article_content_type"] = result.content_type
    item["article_author"] = result.author

    if result.ok and result.text:
        item["article_excerpt"] = result.text
        method_label = _article_method_label(result.method)
        item["article_status"] = f"正文已读｜{method_label}"
        item["article_failure_reason"] = ""
    elif result.reason == "non_html_resource":
        item["article_excerpt"] = ""
        item["article_status"] = (
            "链接指向图片或静态资源，未读取正文"
            + (f" ({result.content_type})" if result.content_type else "")
        )
        item["article_failure_reason"] = "non_html_resource"
    elif result.reason:
        item["article_excerpt"] = ""
        item["article_status"] = f"正文不可用（{result.reason}），使用标题与来源"
        item["article_failure_reason"] = result.reason
    else:
        item["article_excerpt"] = ""
        item["article_status"] = "正文不可用，使用标题与来源"
        item["article_failure_reason"] = "unknown"


def enrich_news_items_with_article_text(
    news_items: list[dict],
    max_articles: int = 5,
    max_chars_per_article: int = 5000,
    query_text: str = "",
) -> list[dict]:
    enriched = [dict(item) for item in news_items]

    ranked_indices = sorted(
        range(len(enriched)),
        key=lambda idx: (_article_fetch_priority(enriched[idx], query_text), idx),
    )
    selected_indices = set(ranked_indices[:max_articles])
    pending_reads: list[tuple[int, str]] = []

    for idx, item in enumerate(enriched):
        if idx not in selected_indices:
            item["article_excerpt"] = ""
            item["article_status"] = "未进入正文读取候选，仅使用标题与来源"
            item["article_failure_reason"] = "not_selected"
            continue

        if not should_fetch_article(item, query_text):
            item["article_excerpt"] = ""
            item["article_status"] = "域名策略过滤，未读取正文"
            item["article_failure_reason"] = "domain_policy_blocked"
            continue

        # Second defence: prefer article-specific URL fields over raw link
        article_url = (
            item.get("canonical_url")
            or item.get("resolved_link")
            or item.get("link")
            or ""
        ).strip()

        if "news.google.com" in article_url:
            item["article_excerpt"] = ""
            item["article_status"] = "未解析到原文链接，使用标题与来源"
            item["article_failure_reason"] = "google_news_transit_link"
            continue

        # Second gate: validate URL is likely an article page before requesting
        if article_url and not is_probable_article_page_url(article_url):
            item["article_excerpt"] = ""
            item["article_status"] = "链接指向图片或静态资源，未读取正文"
            item["article_failure_reason"] = "non_article_url"
            continue

        pending_reads.append((idx, article_url))

    if pending_reads:
        worker_count = min(6, len(pending_reads))
        try:
            deadline = max(
                0.1,
                min(float(os.getenv("NEWS_ARTICLE_DEADLINE_SECONDS", "20")), 120.0),
            )
        except ValueError:
            deadline = 20.0
        outcomes = run_bounded(
            [
                BoundedTask(
                    name=str(idx),
                    call=lambda article_url=article_url: fetch_article_read_result(
                        article_url,
                        max_chars=max_chars_per_article,
                    ),
                )
                for idx, article_url in pending_reads
            ],
            concurrency=worker_count,
            total_timeout=deadline,
        )
        for (idx, article_url), outcome in zip(
            pending_reads,
            outcomes,
            strict=True,
        ):
            if isinstance(outcome.value, ArticleReadResult):
                result = outcome.value
            elif outcome.timed_out:
                result = ArticleReadResult(
                    ok=False,
                    requested_url=article_url,
                    reason="deadline_exceeded",
                )
            else:
                result = ArticleReadResult(
                    ok=False,
                    requested_url=article_url,
                    reason=f"exception:{type(outcome.error).__name__}",
                )
            _apply_article_read_result(enriched[idx], result)

    return enriched
