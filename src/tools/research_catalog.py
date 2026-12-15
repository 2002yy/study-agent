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
            "Inspect all attempted search routes, discovered candidate URLs, "
            "and stored read identities, including records omitted from the "
            "short progress summary. Filter by keyword or status; use offset "
            "and next_offset to page. This is local, not another network search. "
            "Candidates and failed attempts are NOT evidence. Use web_read for "
            "unread candidates and research_recall for stored bodies."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "view": {"type": "string", "enum": ["searches", "candidates", "reads"]},
                "query": {"type": "string", "description": "Filter metadata by substring."},
                "status": {"type": "string", "description": "Filter status, e.g. unread, usable, failed."},
                "offset": {"type": "integer", "minimum": 0},
                "limit": {"type": "integer", "minimum": 1, "maximum": 30},
            },
            "required": ["view"],
            "additionalProperties": False,
        },
    },
}


def _text(value: Any, limit: int = 500) -> str:
    return " ".join(str(value or "").split())[:limit]


def page_rows(rows: list[dict[str, Any]], arguments: dict[str, Any]) -> dict[str, Any]:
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
        limit = max(1, min(30, int(arguments.get("limit", 12))))
    except (TypeError, ValueError):
        return {"ok": False, "error": "invalid offset or limit"}
    page = filtered[offset:offset + limit]
    return {
        "ok": True, "kind": "research_catalog", "total": len(filtered),
        "offset": offset, "items": page,
        "next_offset": offset + len(page) if offset + len(page) < len(filtered) else None,
    }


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

    def inspect(self, arguments: dict[str, Any]) -> dict[str, Any]:
        view = arguments.get("view")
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
            return {"ok": False, "error": "view must be searches, candidates or reads"}
        return page_rows(rows, arguments)
