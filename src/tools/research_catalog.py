"""Local, pageable inventory of research attempts and source identities.

A catalog is a navigation aid, never answer evidence. Bodies remain in the
existing read store. In particular, candidate snippets do not become facts.
The caller serializes access with the existing research gate lock.
"""
from __future__ import annotations

from typing import Any

from src.web.tool_evidence import _public_url
from src.news.url_normalizer import canonicalize_url


RESEARCH_CATALOG_TOOL = {
    "type": "function",
    "function": {
        "name": "research_catalog",
        "description": (
            "Inspect platform directions, attempted search routes, candidate URLs, "
            "and stored read identities, including records omitted from the "
            "short progress summary. Filter by keyword or status; use offset "
            "and next_offset to page. This is local, not another network search. "
            "Candidates and failed attempts are NOT evidence. Use web_read for "
            "unread candidates and research_recall for stored bodies."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "view": {"type": "string", "enum": ["searches", "candidates", "reads", "platforms"]},
                "query": {"type": "string", "description": "Filter metadata by substring."},
                "status": {"type": "string", "description": "Filter status, e.g. unread, usable, failed."},
                "offset": {"type": "integer", "minimum": 0},
                "limit": {
                    "type": "integer", "minimum": 1,
                    "description": "Default 12. Request more rows if useful; check next_offset for overflow.",
                },
            },
            "required": ["view"],
            "additionalProperties": False,
        },
    },
}


def _text(value: Any, limit: int = 500) -> str:
    return " ".join(str(value or "").split())[:limit]


def page_rows(
    rows: list[dict[str, Any]], arguments: dict[str, Any], *, room: int | None = None
) -> dict[str, Any]:
    """Page stable metadata, never silently substitute a different view."""
    query = _text(arguments.get("query")).casefold()
    status = _text(arguments.get("status")).casefold()
    filtered = [
        row for row in rows
        if (not query or query in str(row).casefold())
        and (not status or status == str(row.get("status") or "").casefold())
    ]
    try:
        offset = max(0, int(arguments.get("offset", 0)))
        limit = max(1, int(arguments.get("limit", 12)))
    except (TypeError, ValueError, OverflowError):
        return {"ok": False, "error": "invalid offset or limit"}
    total = len(filtered)

    def response(size: int) -> dict[str, Any]:
        end = offset + size
        return {
            "ok": True, "kind": "research_catalog", "total": total,
            "offset": offset, "items": filtered[offset:end],
            "next_offset": end if end < total else None,
        }

    if room is None:
        return response(min(limit, 30))
    from src.llm_spend_guard import serialized_request_chars

    # Charge the entire envelope and only emit whole rows. A cursor must advance.
    size = min(limit, max(0, total - offset))
    page = response(size)
    if not size or serialized_request_chars(page) <= room:
        return page
    low, high = 0, size - 1
    while low < high:
        mid = (low + high + 1) // 2
        if serialized_request_chars(response(mid)) <= room:
            low = mid
        else:
            high = mid - 1
    if not low:
        return {"ok": False, "status": "budget_exhausted", "reason": "catalog_context"}
    return response(low)


class ResearchCatalog:
    """Compact search and read navigation metadata, rebuilt from real calls."""

    def __init__(self) -> None:
        self.searches: list[dict[str, Any]] = []
        self.candidates: dict[str, dict[str, Any]] = {}
        self.read_attempts: dict[str, dict[str, Any]] = {}

    def _candidate(self, item: dict[str, Any], origin: dict[str, str]) -> None:
        try:
            url = _public_url(item.get("url") or item.get("link"))
        except ValueError:
            return
        if not url:
            return
        # Keep the actual discovered URL and its provenance, not a fabricated
        # canonical destination. Canonical keys are only for deduplication.
        key = canonicalize_url(url) or url
        candidate = self.candidates.setdefault(key, {
            "url": url, "title": _text(item.get("title") or item.get("text"), 300),
            "origins": [],
        })
        if not candidate["title"]:
            candidate["title"] = _text(item.get("title") or item.get("text"), 300)
        if origin not in candidate["origins"]:
            candidate["origins"].append(origin)

    def record(self, name: str, arguments: dict[str, Any], result: dict[str, Any]) -> None:
        if result.get("status") in {"duplicate", "budget_exhausted"} or (result.get("cached") and result.get("duplicate")):
            return
        if name == "web_search":
            query = _text(arguments.get("query"), 1000)
            site = _text(arguments.get("site_key"), 100)
            results = [item for item in result.get("results") or [] if isinstance(item, dict)]
            row = {
                "query": query, "site_key": site,
                "status": _text(result.get("status") or ("ok" if results else "empty")),
                "reason": _text(result.get("reason") or result.get("error"), 300),
                "candidate_count": len(results),
            }
            if row not in self.searches:
                self.searches.append(row)
            for item in results:
                self._candidate(item, {"kind": "search", "query": query, "site_key": site})
        elif name == "web_read":
            url = str(arguments.get("url") or result.get("url") or "").strip()
            if not url:
                return
            usable = result.get("ok") is True and result.get("read_usable") is True
            read_id = str(result.get("read_id") or "")
            status = "usable" if usable else "failed" if not result.get("ok") else "unusable"
            # A URL can have multiple actual reads; retain each stored read ID.
            identity = read_id or str((url, arguments, status))
            self.read_attempts[identity] = {
                "url": url, "title": _text(result.get("title"), 300),
                "source_id": str(result.get("source_id") or ""),
                "read_id": read_id, "status": status,
                **({"cross_task": True, "answer_eligible": False} if result.get("cross_task") else {}),
                "mode": _text(arguments.get("mode") or "auto"),
                "start_seconds": arguments.get("start_seconds"),
                "video_seconds": arguments.get("video_seconds"),
                "comment_page": arguments.get("comment_page"),
                "browser_view": result.get("browser_view") or arguments.get("browser_view"),
                "reason": _text(result.get("error_code") or result.get("error") or result.get("adequacy_reason"), 300),
            }
            # Follow only links actually extracted by the existing reader from
            # a usable body. A challenge page cannot seed new investigation.
            if usable:
                for item in result.get("links") or []:
                    if isinstance(item, dict):
                        self._candidate(item, {
                            "kind": "read_link", "url": str(result.get("url") or url),
                            "read_id": read_id,
                        })
                # Browser/community readers expose the next discussion page
                # separately from body links. Keep it explicitly as a lead.
                if result.get("next_url"):
                    self._candidate(
                        {"url": result["next_url"], "title": "Next discussion page"},
                        {"kind": "discussion_next", "url": str(result.get("url") or url),
                         "read_id": read_id},
                    )

    def unread_for_search(self, arguments: dict[str, Any]) -> list[str]:
        """Recover leads after compression without reissuing a completed search."""
        attempted = {canonicalize_url(row["url"]) for row in self.read_attempts.values()}
        query = _text(arguments.get("query"), 1000).casefold()
        site = _text(arguments.get("site_key"), 100).casefold()
        urls = []
        for key, item in self.candidates.items():
            if key in attempted or len(item["url"]) > 500:
                continue
            if any(
                origin["kind"] == "search" and origin["query"].casefold() == query
                and origin["site_key"].casefold() == site
                for origin in item["origins"]
            ):
                urls.append(item["url"])
                if len(urls) == 2:
                    break
        return urls

    def inspect(self, arguments: dict[str, Any], *, room: int | None = None) -> dict[str, Any]:
        view = arguments.get("view")
        if view == "platforms":
            from src.web.site_pool import platform_directions

            return page_rows([
                {"key": key, "label": label, "topic": topic, "capability": method}
                for key, label, topic, method in platform_directions()
            ], arguments, room=room)
        if view == "searches":
            rows = list(self.searches)
        elif view == "reads":
            rows = list(self.read_attempts.values())
        elif view == "candidates":
            # A usable read wins over any failed attempt, but the reads view
            # still retains the history and each section/window separately.
            statuses: dict[str, str] = {}
            for read in self.read_attempts.values():
                key = canonicalize_url(read["url"]) or read["url"]
                if statuses.get(key) != "usable":
                    statuses[key] = read["status"]
            rows = [
                {**item, "status": statuses.get(key, "unread")}
                for key, item in self.candidates.items()
            ]
        else:
            return {"ok": False, "error": "view must be searches, candidates, reads or platforms"}
        return page_rows(rows, arguments, room=room)
