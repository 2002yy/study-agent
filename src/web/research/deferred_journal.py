"""Durable deferred read recovery; no planner review is inferred from a journal."""
from __future__ import annotations

from copy import deepcopy
from typing import Any


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _read_key(call: Any) -> tuple[str, str, str] | None:
    row = _dict(call)
    result = _dict(row.get("result"))
    body = result.get("content") or result.get("readme")
    read_id = result.get("read_id")
    url = result.get("url") or _dict(row.get("arguments")).get("url")
    if row.get("name") != "web_read" or not read_id or not body or not url:
        return None
    return str(read_id), str(url), str(body)


def merge_deferred_journal(
    pending: dict[str, Any], durable: dict[str, Any],
) -> dict[str, Any]:
    """Retain durable entries and prune only when the full body is committed."""
    merged = dict(pending)
    trace = _dict(merged.get("tool_trace"))
    calls = trace.get("calls")
    stored = {_read_key(call) for call in calls} if isinstance(calls, list) else set()
    stored.discard(None)
    completed = _dict(durable.get("deferred_read_completions"))
    requested = _dict(durable.get("deferred_read_requests"))
    dispositions = _dict(durable.get("deferred_read_dispositions"))
    # Pending checkpoint may be older than the durable journal, never union
    # old entries back into the new row.
    retained = {
        ticket: event for ticket, event in completed.items()
        if _read_key(_dict(event).get("call")) not in stored
    }
    settled = set(completed) | set(dispositions)
    for field, values in (
        ("deferred_read_completions", retained),
        ("deferred_read_requests", {k: v for k, v in requested.items() if k not in settled}),
        ("deferred_read_dispositions", {}),
    ):
        if field in durable or field in pending:
            merged[field] = values
    return merged


def recover_deferred_journal(
    context: dict[str, Any], prior_calls: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return separate unreconciled bodies and requests with no durable outcome."""
    seen = {_read_key(call) for call in prior_calls}
    seen.discard(None)
    recovered: list[dict[str, Any]] = []
    completed = _dict(context.get("deferred_read_completions"))
    dispositions = _dict(context.get("deferred_read_dispositions"))
    for event in completed.values():
        call = _dict(_dict(event).get("call"))
        key = _read_key(call)
        if key is None or key in seen:
            continue
        seen.add(key)
        copied = deepcopy(call)
        result = copied["result"]
        # Seed the saved body once even if its original execution was cached.
        result.pop("cached", None)
        result.pop("duplicate", None)
        copied["recovered_unreviewed"] = True
        recovered.append(copied)
    unresolved: list[dict[str, Any]] = []
    for ticket, event in _dict(context.get("deferred_read_requests")).items():
        if ticket in completed or ticket in dispositions:
            continue
        args = _dict(_dict(event).get("arguments"))
        if args and args not in unresolved:
            unresolved.append(deepcopy(args))
    return recovered, unresolved
