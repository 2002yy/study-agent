"""Opt-in DeepSeek Search/Fetch transports (no model requests).

The two independent tool APIs are billable. A call leaves the process only when
the feature flag, API key, explicit authorization id and positive per-process
request cap are all present, and the append-only paid-tool audit log records
the attempt before the network request. The cap remains a local safety guard,
*not* a durable multi-worker billing ledger.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlparse
from urllib.request import Request, urlopen

from src.news.url_normalizer import is_public_http_url
from src.web import paid_tool_guard

_SEARCH_URL = "https://api.deepseek.com/v1/tools/search"
_FETCH_URL = "https://api.deepseek.com/v1/tools/fetch"
_MAX_RESPONSE_BYTES = 1_500_000
_SECRET_QUERY_PARAMS = frozenset({
    "access_token", "api_key", "auth", "authorization", "key", "jwt",
    "sig", "signature", "token", "code", "password", "passwd",
    "session", "sessionid", "session_id", "client_secret", "credential",
    "access_key", "x-amz-signature", "x-goog-signature",
})
_SECRET_QUERY_MARKERS = (
    "token", "secret", "signature", "credential", "session", "password", "passwd",
)
_used_requests = {"search": 0, "fetch": 0}
_request_lock = threading.Lock()


def _enabled(kind: str) -> bool:
    # Both independent tool APIs are paid. Search has a first-class place in the
    # order, but still requires an explicit switch and a positive request cap.
    default = "false"
    return os.getenv(f"WEB_DEEPSEEK_{kind.upper()}_ENABLED", default).lower() in {
        "1", "true", "yes", "on",
    }


def _reserve_request(
    kind: str, payload: dict[str, Any]
) -> tuple[str, str, str]:
    """Return ``(refusal, call_id, authorization_id)`` for one paid attempt."""

    if not _enabled(kind):
        return "disabled", "", ""
    key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if not key or key == "your_api_key_here":
        return "missing_api_key", "", ""
    try:
        cap = int(os.getenv(f"WEB_DEEPSEEK_{kind.upper()}_MAX_REQUESTS", "0"))
    except ValueError:
        return "invalid_request_cap", "", ""
    if cap <= 0:
        return "request_cap_disabled", "", ""
    authorization_id, authorization_refusal = paid_tool_guard.authorization(kind)
    if authorization_refusal:
        return authorization_refusal, "", ""
    with _request_lock:
        if _used_requests[kind] >= cap:
            return "request_cap_exhausted", "", ""
        call_id = paid_tool_guard.new_call_id()
        digest = paid_tool_guard.request_digest(payload)
        try:
            paid_tool_guard.record_admitted(
                call_id=call_id,
                kind=kind,
                authorization_id=authorization_id,
                request_digest=digest,
                max_requests=cap,
                used_after=_used_requests[kind] + 1,
            )
        except OSError:
            return "audit_log_unavailable", "", ""
        _used_requests[kind] += 1
    return "", call_id, authorization_id


def _request_json(
    kind: str, payload: dict[str, Any], timeout: float
) -> tuple[dict[str, Any], str]:
    refusal, call_id, authorization_id = _reserve_request(kind, payload)
    if refusal:
        return {}, refusal
    started = time.monotonic()
    request = Request(
        _SEARCH_URL if kind == "search" else _FETCH_URL,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {os.environ['DEEPSEEK_API_KEY'].strip()}",
            "Content-Type": "application/json",
            "User-Agent": "StudyAgent/1.0",
        },
        method="POST",
    )
    data: dict[str, Any] = {}
    error = "provider_error"
    try:
        try:
            with urlopen(request, timeout=max(0.25, timeout)) as response:
                raw = response.read(_MAX_RESPONSE_BYTES + 1)
        except HTTPError as exc:
            # Never emit exception strings, response bodies or the credential.
            error = f"http_status:{exc.code}"
        except (URLError, TimeoutError, OSError):
            error = "transport_failed"
        else:
            if len(raw) > _MAX_RESPONSE_BYTES:
                error = "response_too_large"
            else:
                try:
                    decoded = json.loads(raw)
                except (UnicodeError, ValueError):
                    error = "invalid_json"
                else:
                    if not isinstance(decoded, dict):
                        error = "invalid_response_shape"
                    elif "error" in decoded:
                        error = "provider_error"
                    else:
                        data = decoded
                        error = ""
    finally:
        elapsed_ms = int((time.monotonic() - started) * 1000)
        try:
            paid_tool_guard.record_completed(
                call_id=call_id,
                kind=kind,
                authorization_id=authorization_id,
                outcome=error or "ok",
                duration_ms=elapsed_ms,
            )
        except OSError:
            if not error:
                data = {}
                error = "audit_log_unavailable"
    return data, error


def search_deepseek(
    query: str, limit: int, timeout: float, *, original_question: str = ""
) -> tuple[list[dict[str, str]], str]:
    """Return candidates only; an ordinary web_read is still required."""

    focused = " ".join(query.split())
    if not focused or len(focused) > 128:
        return [], "deepseek_search:invalid_query"
    payload: dict[str, Any] = {
        "query": focused,
        "count": max(1, min(int(limit), 50)),
        "need_content": False,
    }
    if original_question and len(original_question) <= 128:
        payload["ori_question"] = original_question
    data, error = _request_json("search", payload, timeout)
    if error:
        return [], f"deepseek_search:{error}"
    raw_results = data.get("results")
    if not isinstance(raw_results, list):
        return [], "deepseek_search:invalid_response_shape"
    results: list[dict[str, str]] = []
    for item in raw_results[: payload["count"]]:
        if not isinstance(item, dict):
            continue
        url = item.get("url")
        title = item.get("title")
        if not isinstance(url, str) or len(url) > 8192 or not is_public_http_url(url):
            continue
        if not isinstance(title, str) or not title.strip():
            continue
        snippet = item.get("summary") or item.get("snippet") or ""
        results.append({
            "title": title.strip()[:350],
            "url": url,
            "snippet": str(snippet)[:2000],
            "source": "DeepSeek Search",
            "published_at": str(item.get("date") or "")[:50],
        })
    return (
        results,
        "" if results or not raw_results else "deepseek_search:no_usable_results",
    )


def fetch_deepseek(
    url: str, *, max_chars: int, timeout: float
) -> tuple[dict[str, str] | None, str]:
    """Fetch a public page as Markdown, preserving the requested source URL."""

    try:
        parsed = urlparse(url)
    except ValueError:
        return None, "deepseek_fetch:unsafe_url"
    # A failed ordinary read may include a signed or authenticated URL. Never
    # forward those credentials to a separate vendor, including URL fragments.
    parameters = parse_qsl(parsed.query, keep_blank_values=True)
    parameters.extend(parse_qsl(parsed.fragment, keep_blank_values=True))
    has_secret = any(
        name.casefold() in _SECRET_QUERY_PARAMS
        or any(marker in re.sub(r"[^a-z0-9]", "", name.casefold())
               for marker in _SECRET_QUERY_MARKERS)
        for name, _value in parameters
    )
    if (
        not is_public_http_url(url)
        or len(url) > 8192
        or has_secret
    ):
        return None, "deepseek_fetch:unsafe_url"
    data, error = _request_json("fetch", {"url": url}, timeout)
    if error:
        return None, f"deepseek_fetch:{error}"
    content = data.get("content")
    if not isinstance(content, str) or not content.strip():
        return None, "deepseek_fetch:empty_content"
    return {
        "title": str(data.get("title") or "")[:350],
        "content": content[:max(1, min(int(max_chars), 20_000))],
    }, ""
