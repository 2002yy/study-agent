"""Local, pageable inventory of research attempts and source identities.

A catalog is a navigation aid, never answer evidence. Bodies remain in the
existing read store. In particular, candidate snippets do not become facts.
The caller serializes access with the existing research gate lock.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any
from urllib.parse import urlsplit

from src.web.tool_evidence import _public_url
from src.news.url_normalizer import canonicalize_url
from src.tools.research_priorities import _LIMITED, publisher_lead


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
            "unread candidates and research_recall for stored bodies. For a shortened search "
            "preview use view=snippet, query=exact URL or candidate_id. Pages the latest stored "
            "snippet in characters. Continue with the returned candidate_id and next_offset "
            "to keep the same version. This is not a page read."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "view": {"type": "string", "enum": ["searches", "candidates", "reads", "platforms", "snippet"]},
                "query": {"type": "string", "description": (
                    "Metadata substring. Candidates also search saved previews and return snippet_match_offset "
                    "for view=snippet (query=exact candidate_id or URL, offset in characters)."
                )},
                "status": {"type": "string", "description": "Filter status, e.g. unread, usable, failed."},
                "offset": {"type": "integer", "minimum": 0},
                "limit": {
                    "type": "integer", "minimum": 1,
                    "description": "Default 12 rows or 800 snippet characters. Check next_offset for overflow.",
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

    def __init__(self, question: str = "") -> None:
        from src.tools.research_decisions import drive_away
        from src.web.link_discovery import question_terms

        self._terms: set[str] = set()
        if not _LIMITED.search(question):
            self._terms = question_terms(question)
            self._terms.update(re.findall(r"(?<![a-z0-9])[a-z]\d(?![a-z0-9])", question.lower()))
            if drive_away(question):
                self._terms.add("购置税")
        self.searches: list[dict[str, Any]] = []
        self.candidates: dict[str, dict[str, Any]] = {}
        self.read_attempts: dict[str, dict[str, Any]] = {}
        self._priority: dict[str, tuple[int, str]] = {}
        self._read_destinations: set[str] = set()
        self._snippets: dict[str, tuple[str, str]] = {}
        self._latest: dict[str, str] = {}

    def _candidate(self, item: dict[str, Any], origin: dict[str, str], *, current: bool = False) -> None:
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
        if current:
            snippet = item.get("snippet")
            # A canonical URL deduplicates navigation, but the exact URL and
            # snippet must agree across pages even if a later search changes it.
            if isinstance(snippet, str) and snippet:
                digest = hashlib.sha256((url + "\0" + snippet).encode("utf-8", "replace"))
                identity = "C" + digest.hexdigest()[:16]
                self._snippets[identity] = (url, snippet)
                self._latest[url] = identity
                # Move the catalog pointer as one unit. Exact-URL lookups and
                # already issued IDs still resolve to their own saved text.
                title = _text(item.get("title") or item.get("text"), 300)
                if title or candidate["url"] != url:
                    candidate["title"] = title
                candidate["url"] = url
            if candidate["url"] != url:
                return
            if url in self._latest:
                candidate["candidate_id"] = self._latest[url]
                snippet = self._snippets[self._latest[url]][1]
                candidate["snippet_chars"] = len(snippet)
            else:
                candidate["candidate_id"] = "C" + hashlib.sha256(url.encode("utf-8", "replace")).hexdigest()[:16]
            lead = publisher_lead(url, candidate["title"], snippet if isinstance(snippet, str) else "", self._terms)
            self._priority[key] = lead
            if lead[1]:
                candidate["publisher_hint"] = lead[1]
            else:
                candidate.pop("publisher_hint", None)

    def _attempted(self) -> set[str]:
        return self._read_destinations | {
            canonicalize_url(r["url"]) or r["url"]
            for r in self.read_attempts.values() if not r.get("cross_task")
        }

    def reading_hint(self) -> str:
        attempted = self._attempted()
        rows = []
        hosts = set()
        for key in sorted(self._priority, key=lambda k: self._priority[k][0], reverse=True):
            rank, label = self._priority[key]
            if not rank or key in attempted:
                continue
            item = self.candidates[key]
            host = urlsplit(item["url"]).hostname
            if host in hosts:
                continue
            hosts.add(host)
            rows.append(f"{item['candidate_id']} {host} ({label})")
            if len(rows) == 3:
                break
        if not rows:
            return ""
        return (
            "Unread leads, publisher unverified: " + ", ".join(rows)
            + ". For a material gap prefer web_read on a relevant original before another search. "
            "Find its URL by ID in research_catalog(view='candidates', query=ID). Check author, date and scope."
        )

    def record(
        self, name: str, arguments: dict[str, Any], result: dict[str, Any], *, current: bool = True,
    ) -> None:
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
                self._candidate(
                    item, {"kind": "search", "query": query, "site_key": site},
                    current=current and not result.get("cross_task") and not item.get("cross_task"),
                )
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
                # The request may have followed a redirect. A usable current
                # body also resolves the destination for navigation only.
                if current and not result.get("cross_task") and result.get("answer_eligible") is not False:
                    for field in ("url", "final_url"):
                        try:
                            destination = _public_url(result.get(field))
                        except ValueError:
                            continue
                        if destination:
                            self._read_destinations.add(canonicalize_url(destination) or destination)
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
        attempted = self._attempted()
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

    def _snippet(self, arguments: dict[str, Any], room: int | None) -> dict[str, Any]:
        from src.llm_spend_guard import serialized_request_chars

        selector = str(arguments.get("query") or "").strip()
        identity = self._latest.get(selector, selector)
        if identity not in self._snippets:
            return {"ok": False, "status": "snippet_unavailable"}
        url, text = self._snippets[identity]
        try:
            start, limit = int(arguments.get("offset", 0)), int(arguments.get("limit", 800))
        except (ValueError, TypeError, OverflowError):
            return {"ok": False, "error": "invalid offset or limit"}
        if not 0 <= start < len(text) or limit < 1:
            return {"ok": False, "error": "invalid offset or limit", "snippet_chars": len(text)}

        def page(end: int) -> dict[str, Any]:
            return {
                "ok": True, "kind": "candidate_snippet", "answer_eligible": False,
                "candidate_id": identity, "url": url, "offset": start,
                "snippet": text[start:end], "next_offset": end if end < len(text) else None,
            }

        low, high = start, min(len(text), start + min(limit, 8000))
        if room is None or serialized_request_chars(page(high)) <= room:
            return page(high)
        while low < high:
            mid = (low + high + 1) // 2
            if serialized_request_chars(page(mid)) <= room:
                low = mid
            else:
                high = mid - 1
        if low == start:
            return {"ok": False, "status": "budget_exhausted", "reason": "catalog_context"}
        return page(low)

    def inspect(self, arguments: dict[str, Any], *, room: int | None = None) -> dict[str, Any]:
        view = arguments.get("view")
        if view == "snippet":
            return self._snippet(arguments, room)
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
            statuses = dict.fromkeys(self._read_destinations, "usable")
            for read in self.read_attempts.values():
                if read.get("cross_task"):
                    continue
                key = canonicalize_url(read["url"]) or read["url"]
                if statuses.get(key) != "usable":
                    statuses[key] = read["status"]
            rows = [
                {**item, "status": statuses.get(key, "unread")}
                for key, item in self.candidates.items()
            ]
            if term := _text(arguments.get("query")):
                # Match only the current preview behind this exact ID. Return a
                # pointer, never a second copy of the snippet or a read.
                pattern = re.compile(re.escape(term), re.I)
                matches = []
                metadata = []
                for row in rows:
                    preview = self._snippets.get(row.get("candidate_id", ""))
                    if preview and (hit := pattern.search(preview[1])):
                        matches.append({**row, "snippet_match_offset": hit.start()})
                    elif pattern.search(row["title"]):
                        matches.append(row)
                    elif term.casefold() in str(row).casefold():
                        # Every result may carry the term in its originating
                        # query. Keep those navigable behind actual text hits.
                        metadata.append(row)
                return page_rows(matches + metadata, {**arguments, "query": ""}, room=room)
        else:
            return {"ok": False, "error": "view must be searches, candidates, reads, platforms or snippet"}
        return page_rows(rows, arguments, room=room)
