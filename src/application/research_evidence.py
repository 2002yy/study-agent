"""Privacy-bounded projection of durable ResearchRun source assessments."""

from __future__ import annotations

from typing import Any, Iterable, Mapping

from src.web.research.evidence_gate import STRONG_EVIDENCE_THRESHOLD, parse_evidence_strength
from src.web.research.steering import is_active_claim_engine_context

_ITEM_FIELDS = (
    "title",
    "url",
    "link",
    "href",
    "published_at",
    "published",
    "date",
    "pubDate",
)
_ASSESSMENT_FIELDS = (
    "source_id",
    "title",
    "url",
    "domain",
    "source_type",
    "relevance",
    "directness",
    "freshness",
    "selected",
    "rejection_reason",
    "duplicate_of",
    "worth_reading",
    "selection_reason",
)
_READ_SUMMARY_FIELDS = (
    "attempted",
    "successful",
    "failed",
    "skipped",
    "used_chars",
)


def research_sources_snapshot(run: Any) -> dict[str, Any]:
    """Return only source identity/assessment fields needed by EvidenceSnapshot.

    Full snippets, extracted article content, query attempts, tokens, credentials
    and arbitrary provider payloads are intentionally excluded from ChatTurn truth.
    """
    context = getattr(run, "research_context", None)
    context = context if isinstance(context, dict) else {}
    read_summary = context.get("read_summary")
    read_summary = read_summary if isinstance(read_summary, dict) else {}
    return {
        "run_id": str(getattr(run, "id", "") or ""),
        "provider_status": str(getattr(run, "provider_status", "") or ""),
        "stop_reason": str(getattr(run, "stop_reason", "") or ""),
        "source_truth_version": _nonnegative_int(context.get("source_truth_version")),
        "read_summary": {
            key: read_summary[key]
            for key in _READ_SUMMARY_FIELDS
            if key in read_summary and _is_scalar(read_summary[key])
        },
        "selected_sources": _safe_records(
            getattr(run, "selected_sources", ()) or ()
        ),
        "rejected_sources": _safe_records(
            getattr(run, "rejected_sources", ()) or ()
        ),
    }


def _safe_records(records: Iterable[Any]) -> list[dict[str, Any]]:
    return [safe for record in records if (safe := _safe_record(record)) is not None]


def _safe_record(record: Any) -> dict[str, Any] | None:
    if not isinstance(record, dict):
        return None
    item = _object(record.get("item"))
    assessment = _object(record.get("assessment"))
    safe_item = {
        key: item[key]
        for key in _ITEM_FIELDS
        if key in item and _is_scalar(item[key])
    }
    safe_assessment = {
        key: assessment[key]
        for key in _ASSESSMENT_FIELDS
        if key in assessment and _is_scalar(assessment[key])
    }
    if not safe_item and not safe_assessment:
        return None
    safe: dict[str, Any] = {"item": safe_item, "assessment": safe_assessment}
    read = _object(record.get("read"))
    read_status = str(record.get("read_status") or read.get("status") or "").strip()
    if read_status in {"read", "failed", "skipped", "structured"}:
        safe["read_status"] = read_status
    evidence_state = record.get("evidence_state")
    if isinstance(evidence_state, str) and evidence_state in {
        "inherited_candidate",
        "revalidated",
        "new",
        "invalid_or_rejected",
    }:
        safe["evidence_state"] = evidence_state
    return safe


def _object(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _is_scalar(value: Any) -> bool:
    return value is None or isinstance(value, (str, int, float, bool))


def _nonnegative_int(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


_BINDING_ROW_FIELDS = (
    "evidence_id",
    "claim_id",
    "relation",
    "strength",
    "source_role",
    "source_cluster_id",
    "title",
    "url",
    "locator",
    "published_at",
)
_BINDING_SEQUENCE_FIELDS = ("anchored_spans", "caveats")
_MAX_BINDING_ROWS = 24
_MAX_BINDING_SEQUENCE_ITEMS = 6
_MAX_BINDING_ITEM_CHARS = 300
_BINDING_CONTEXT_KEY = "claim_engine_evidence_brief"
_BINDING_EVIDENCE_KEY = "eligible_evidence"
def research_run_provenance(run: Any) -> bool:
    """True when the server-side run object is a claim-engine ResearchRun."""
    context = getattr(run, "research_context", None)
    if not isinstance(context, dict):
        return False
    return is_active_claim_engine_context(context)


def research_binding_rows(run: Any) -> list[dict[str, Any]]:
    """Project claim-specific positive strong support from an Evidence Brief.

    The Evidence Brief is broader than the binder support surface: it may carry
    contradictions, qualifying evidence and partial/block gate state so the
    synthesis model can explain uncertainty. Publication validation must not
    convert those rows into support. This projection therefore requires an
    explicit fully-passed Evidence Gate and retains the claim_id on every row.

    Dedupe is by ``(claim_id, evidence_id)`` rather than evidence id alone: one
    physical source can participate differently in multiple research claims,
    and answer validation must never collapse those relations into one global
    support truth.
    """
    context = getattr(run, "research_context", None)
    context = context if isinstance(context, dict) else {}
    brief = context.get(_BINDING_CONTEXT_KEY)
    if not isinstance(brief, Mapping):
        return []
    if not _brief_allows_full_publication(brief):
        return []
    eligible = brief.get(_BINDING_EVIDENCE_KEY)
    if not isinstance(eligible, list):
        return []
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for raw_row in eligible:
        if not isinstance(raw_row, Mapping):
            continue
        if not _row_is_positive_strong_support(raw_row):
            continue
        evidence_id = _scalar_text(raw_row.get("evidence_id"))
        claim_id = _scalar_text(raw_row.get("claim_id"))
        if not evidence_id or not claim_id:
            continue
        key = (claim_id, evidence_id)
        if key in seen:
            continue
        seen.add(key)
        rows.append(
            {
                field: _scalar_text(raw_row.get(field))
                for field in _BINDING_ROW_FIELDS
            }
            | {
                field: tuple(
                    text
                    for item in _sequence(raw_row.get(field))[
                        : _MAX_BINDING_SEQUENCE_ITEMS
                    ]
                    if (text := _scalar_text(item)[:_MAX_BINDING_ITEM_CHARS])
                )
                for field in _BINDING_SEQUENCE_FIELDS
            }
        )
        if len(rows) >= _MAX_BINDING_ROWS:
            break
    return rows


def _brief_allows_full_publication(brief: Mapping[str, Any]) -> bool:
    if _scalar_text(brief.get("schema_version")) != "research-evidence-brief-v1":
        return False
    if _scalar_text(brief.get("gate_status")) != "pass":
        return False
    if brief.get("conditional_wording_required") is not False:
        return False
    for key in ("unresolved_conflicts", "open_critical_claim_ids", "open_gap_ids"):
        value = brief.get(key)
        if not isinstance(value, (list, tuple)) or value:
            return False
    return True


def _row_is_positive_strong_support(row: Mapping[str, Any]) -> bool:
    if _scalar_text(row.get("relation")) != "supports":
        return False
    strength = parse_evidence_strength(row.get("strength"))
    return strength is not None and strength >= STRONG_EVIDENCE_THRESHOLD


def _sequence(value: Any) -> tuple[Any, ...]:
    return tuple(value) if isinstance(value, (list, tuple)) else ()


def _scalar_text(value: Any) -> str:
    if isinstance(value, str):
        return " ".join(value.split())
    if isinstance(value, (int, float, bool)):
        return str(value)
    return ""
