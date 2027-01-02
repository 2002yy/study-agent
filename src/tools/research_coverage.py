"""Model-owned coverage ledger for one autonomous research task.

A ledger records questions and proposed next actions, not factual evidence.
Only the existing evidence admission pipeline can establish valid references.
The model may refine scope, but an omitted row never silently disappears.
"""

from __future__ import annotations

from typing import Any


MAX_UNDERSTANDING_CHARS = 500

RESEARCH_COVERAGE_TOOL = {
    "type": "function",
    "function": {
        "name": "research_coverage",
        "description": (
            "Upsert material questions/claims in the research coverage ledger. "
            "Use stable ids; omit unchanged rows. Supported means actual evidence "
            "addresses the claim, not just that a page was read. Link stored Rxx or G-prefixed archive "
            "read ids or exact admitted source URLs. For open/conflicting claims "
            "record what is missing and a concrete next route. Blocked requires "
            "an actual blocker. Use not_needed only with a scope justification. "
            "This tool is optional for simple questions and is not a source."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "understanding": {
                    "type": "string", "maxLength": MAX_UNDERSTANDING_CHARS,
                    "description": (
                        "Public plain text for the user with a nonempty items update. "
                        "State your understanding of the request and flag assumptions. "
                        "No private details, internal reasoning or source excerpts. "
                        "Omit if unchanged, or send an empty string to withdraw."
                    ),
                },
                "offset": {
                    "type": "integer", "minimum": 0,
                    "description": "Read-only paging with items=[]; start at this row index.",
                },
                "items": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string"},
                            "question": {"type": "string"},
                            "status": {
                                "type": "string",
                                "enum": ["open", "supported", "conflicting", "blocked", "not_needed"],
                            },
                            "evidence_refs": {"type": "array", "items": {"type": "string"}},
                            "assessment": {"type": "string", "description": (
                                "Optional for open questions, required for all other statuses. "
                                "How this affects the user's goal. Distinguish stated needs, assumptions "
                                "and unknowns. Revise or retire an assumption if the evidence contradicts it."
                            )},
                            "next_route": {"type": "string", "description": (
                                "Specific evidence to seek next. For open or conflicting rows, "
                                "these terms also help surface relevant unread pages locally."
                            )},
                        },
                        "required": ["id", "question", "status"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["items"],
            "additionalProperties": False,
        },
    },
}


def _text(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


class ResearchCoverage:
    """In-memory model assessments, serializable for crash recovery.

    The caller owns synchronization. Bounds are storage guards, not a minimum
    number of claims or a restriction on research rounds.
    """

    def __init__(self) -> None:
        self._items: dict[str, dict[str, Any]] = {}

    def update(self, raw: Any) -> dict[str, Any]:
        if not isinstance(raw, list):
            return {"ok": False, "error": "coverage items must be a list"}
        rejected = []
        for index, item in enumerate(raw):
            error = self._update_one(item)
            if error:
                rejected.append({"index": index, "error": error})
        if rejected and len(rejected) == len(raw):
            return {"ok": False, "error": rejected[0]["error"], "rejected": rejected[:8]}
        return {"ok": True, "kind": "research_coverage", "items": self.snapshot(),
                "rejected": rejected[:8]}

    def _update_one(self, item: Any) -> str:
        # Rows are independent upserts. A malformed sibling must not erase a
        # useful question or grant support to an unverified claim.
        if not isinstance(item, dict):
            return "invalid coverage row"
        key = _text(item.get("id"), 80)
        question = _text(item.get("question"), 500)
        status = _text(item.get("status"), 30)
        assessment = _text(item.get("assessment"), 1200)
        next_route = _text(item.get("next_route"), 800)
        raw_refs = item.get("evidence_refs", [])
        if not isinstance(raw_refs, list):
            return "evidence_refs must be a list"
        refs = list(dict.fromkeys(_text(ref, 1000) for ref in raw_refs if _text(ref, 1000)))
        if not key or not question or status not in {
            "open", "supported", "conflicting", "blocked", "not_needed",
        }:
            return "id, question and a valid status are required"
        if status != "open" and not assessment:
            return f"{key}: {status} requires an assessment"
        if status == "supported" and not refs:
            return f"{key}: supported requires evidence references"
        if key not in self._items and len(self._items) >= 128:
            return "coverage storage full; consolidate related questions"
        self._items[key] = {
            "id": key, "question": question, "status": status,
            "assessment": assessment, "next_route": next_route,
            "evidence_refs": refs[:32],
        }
        return ""

    def snapshot(self) -> list[dict[str, Any]]:
        return [
            {**item, "evidence_refs": list(item["evidence_refs"])}
            for item in self._items.values()
        ]

    def reviewed(self, known_refs: set[str]) -> list[dict[str, Any]]:
        items = self.snapshot()
        for item in items:
            if item["status"] == "supported":
                missing = [ref for ref in item["evidence_refs"] if ref not in known_refs]
                if missing:
                    item["invalid_refs"] = missing
                    item["status"] = "open"
        return items

    def unresolved(self, known_refs: set[str]) -> list[dict[str, Any]]:
        return [row for row in self.reviewed(known_refs) if row["status"] not in {"supported", "not_needed"}]


def admitted_reference_keys(calls: list[dict[str, Any]]) -> set[str]:
    """Accept only identities actually present in the admitted trace.

    Identity validation is not semantic claim binding. It cannot prove a
    conclusion; the model and existing answer evidence gate still do that work.
    """
    keys: set[str] = set()
    for call in calls:
        result = call.get("result") or {}
        arguments = call.get("arguments") or {}
        if not isinstance(result, dict) or not isinstance(arguments, dict):
            continue
        if call.get("cross_task"):
            continue
        for value in (
            result.get("read_id"), result.get("archive_id"), result.get("observation_id"),
            result.get("url"), arguments.get("url"),
            result.get("html_url"), result.get("repository"), arguments.get("repo_url"),
        ):
            if isinstance(value, str) and value:
                keys.add(value)
    return keys


def coverage_summary(items: list[dict[str, Any]], *, max_chars: int = 5000) -> str:
    """Keep open questions first and include reference identities, not bodies."""
    if not items:
        return ""
    rows = sorted(
        (row for row in items if isinstance(row, dict)),
        key=lambda row: row.get("status") in {"supported", "not_needed"},
    )
    counts: dict[str, int] = {}
    for row in rows:
        status = str(row.get("status") or "open")
        counts[status] = counts.get(status, 0) + 1
    header = "Coverage (model assessments, not evidence): " + ", ".join(
        f"{status}={count}" for status, count in counts.items()
    )
    lines = [header]
    remaining = max_chars - len(header)
    for row in rows:
        refs = ", ".join(str(ref)[:180] for ref in row.get("evidence_refs", [])[:6])
        line = (
            f"[{row.get('id')}] {row.get('status')}: {row.get('question')} | "
            f"{str(row.get('assessment') or '')[:240]} | refs: {refs}"
        )
        if row.get("next_route"):
            line += f" | next: {str(row['next_route'])[:240]}"
        if row.get("invalid_refs"):
            line += " | unresolved: invalid evidence references"
        if len(line) + 1 > remaining:
            lines.append("Additional rows retained; use research_coverage(items=[], offset=...) to inspect them.")
            break
        lines.append(line)
        remaining -= len(line) + 1
    return "\n".join(lines)[:max_chars]
