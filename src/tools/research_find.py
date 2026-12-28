"""Search actual stored read bodies without another network request.

Literal matches are a navigation aid, not a claim-support verdict. Character
offsets refer to the exact stored read, not to the original remote document.
"""
from __future__ import annotations

import re
from typing import Any


RESEARCH_FIND_TOOL = {
    "type": "function",
    "function": {
        "name": "research_find",
        "description": (
            "Find literal text across all stored read bodies, including old "
            "sources and repeated occurrences. Returns read IDs, exact "
            "character offsets and surrounding original text. Use read_id "
            "with research_recall(offset=...) for a wider contiguous passage. "
            "No network call. A hit is not proof that a claim is supported."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Literal phrase, case insensitive."},
                "source_id": {"type": "string"},
                "read_id": {"type": "string"},
                "offset": {"type": "integer", "minimum": 0, "description": "Result page offset, not body offset."},
                "limit": {"type": "integer", "minimum": 1, "maximum": 20},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
}


def find_passages(reads: list[dict[str, Any]], arguments: dict[str, Any]) -> dict[str, Any]:
    query = str(arguments.get("query") or "").strip()
    if not query or len(query) > 500:
        return {"ok": False, "error": "query must contain 1–500 characters"}
    try:
        offset = max(0, int(arguments.get("offset", 0)))
        limit = max(1, min(20, int(arguments.get("limit", 8))))
    except (TypeError, ValueError):
        return {"ok": False, "error": "invalid result page"}
    source_id = str(arguments.get("source_id") or "").strip().upper()
    read_id = str(arguments.get("read_id") or "").strip().upper()
    pattern = re.compile(re.escape(query), re.IGNORECASE)
    items: list[dict[str, Any]] = []
    total = 0
    for read in reads:
        if source_id and read.get("source_id") != source_id:
            continue
        if read_id and read.get("read_id") != read_id:
            continue
        body = str(read.get("content") or "")
        for match in pattern.finditer(body):
            if offset <= total < offset + limit:
                start = max(0, match.start() - 180)
                end = min(len(body), match.end() + 240)
                items.append({
                    "source_id": read.get("source_id"),
                    "read_id": read.get("read_id"),
                    **({"cross_task": True, "answer_eligible": False} if read.get("cross_task") else {}),
                    "url": read.get("url"),
                    "mode": read.get("mode"),
                    "start_seconds": read.get("start_seconds"),
                    "video_seconds": read.get("video_seconds"),
                    "comment_page": read.get("comment_page"),
                    "match_offset": match.start(),
                    "match_end": match.end(),
                    "excerpt_offset": start,
                    "excerpt": body[start:end],
                })
            total += 1
    return {
        "ok": True, "kind": "research_find", "query": query,
        "total": total, "items": items,
        "next_offset": offset + len(items) if offset + len(items) < total else None,
    }
