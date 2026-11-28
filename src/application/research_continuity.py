"""Same-task research continuity helpers.

A continuation of an interrupted chat turn already reuses the turn row and the
partial answer. This module adds the missing part: the prior research trace, so
the next attempt can rebuild the read table and the task ledger instead of
re-searching from zero.
"""

from __future__ import annotations

import inspect
import json
from typing import Any


_KEY_FIELDS = (
    "url",
    "query",
    "site_key",
    "mode",
    "start_seconds",
    "video_seconds",
    "include_ocr",
    "comment_page",
    "include_discussion",
    "max_comments",
    "audio_seconds",
    "max_chars",
)


def _call_key(call: dict[str, Any]) -> str:
    """A stable identity for one stored call.

    A persisted read id is authoritative. Legacy calls have none, so the
    effective request (URL, section, mode, video window, OCR, comment page and
    read depth) is the key; a shallow and a deep read of one document must not
    collapse into one entry.
    """

    raw_result = call.get("result")
    result: dict[str, Any] = raw_result if isinstance(raw_result, dict) else {}
    read_id = str(result.get("read_id") or "")
    if read_id:
        return f"read:{read_id}"
    raw_arguments = call.get("arguments")
    arguments: dict[str, Any] = (
        raw_arguments if isinstance(raw_arguments, dict) else {}
    )
    important = {name: arguments.get(name) for name in _KEY_FIELDS}
    return (
        f"{str(call.get('name') or '')}:"
        + json.dumps(important, sort_keys=True, ensure_ascii=False, default=str)
    )


def merge_calls(
    older: list[Any], newer: list[Any]
) -> list[dict[str, Any]]:
    """Older resume layers first, newer calls last, one entry per identity.

    There is deliberately no count cap: every accumulated read is part of the
    task's evidence. Deduplication by read id keeps repeated resumes from
    growing the list; a second attempt's new reads append after the restored
    ones.
    """

    seen: set[str] = set()
    merged: list[dict[str, Any]] = []
    for call in [*older, *newer]:
        if not isinstance(call, dict):
            continue
        key = _call_key(call)
        if key in seen:
            continue
        seen.add(key)
        merged.append(call)
    return merged


def prior_web_trace(turn: Any) -> dict[str, Any] | None:
    """Return the resumable part of a turn's persisted web-tool trace.

    ``None`` when the turn never produced a read: there is nothing to recall,
    so the caller must start a normal research attempt. ``resume_calls`` is the
    previous layer of restored reads, so a second resume still sees them.
    """

    snapshot = getattr(turn, "rag_snapshot", None)
    if not isinstance(snapshot, dict):
        return None
    tools = snapshot.get("web_tools")
    if not isinstance(tools, dict):
        return None
    raw_resume = tools.get("resume_calls")
    raw_calls = tools.get("calls")
    resume_layer: list[Any] = raw_resume if isinstance(raw_resume, list) else []
    current_layer: list[Any] = raw_calls if isinstance(raw_calls, list) else []
    calls = merge_calls(resume_layer, current_layer)
    if not calls:
        return None
    tasks = tools.get("research_tasks")
    return {
        "run_id": str(tools.get("run_id") or ""),
        "query": str(tools.get("query") or ""),
        "calls": calls,
        "research_tasks": tasks if isinstance(tasks, list) else [],
        "stop_reason": str(tools.get("stop_reason") or ""),
        "last_gap": str(tools.get("continuity_gap") or ""),
    }


def resume_kwargs(
    resolve: Any,
    trace: dict[str, Any] | None,
    *,
    requested: bool = False,
) -> dict[str, Any]:
    """Pass the resume signal to a resolver that declares it.

    A resume can be requested before the first attempt ever committed a chat
    snapshot. In that case there is no trace yet, but the resolver must still
    be told to look for the crashed attempt's run checkpoint.
    """

    value = trace
    if not value and requested:
        value = {
            "calls": [],
            "resume_calls": [],
            "research_tasks": [],
            "stop_reason": "",
        }
    if not value:
        return {}
    try:
        parameters = dict(inspect.signature(resolve).parameters)
    except (TypeError, ValueError):
        return {}
    if "resume_trace" in parameters or any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in parameters.values()
    ):
        return {"resume_trace": value}
    if "resume_requested" in parameters or any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in parameters.values()
    ):
        return {"resume_requested": True}
    return {}


def resume_trace_for_turn(
    turn: Any,
    *,
    repository: Any = None,
    thread_id: str = "",
    resume_requested: bool = False,
) -> dict[str, Any] | None:
    """Prior trace for a continuation or an explicit "keep researching" turn.

    A continuation targets the interrupted turn itself. A new turn that only
    says "继续" has no turn identity to reuse, so the latest turn in the same
    thread with a readable trace becomes the starting point. Both stay inside
    the same conversation; cross-conversation reuse is deliberately excluded.
    """

    trace = prior_web_trace(turn) if turn is not None else None
    if trace is not None or not resume_requested or repository is None:
        return trace
    if not thread_id:
        return None
    try:
        turns = repository.list_chat_turns(thread_id)
    except Exception:
        return None
    for candidate in reversed(turns):
        trace = prior_web_trace(candidate)
        if trace is not None:
            return trace
    return None


__all__ = ["merge_calls", "prior_web_trace", "resume_kwargs", "resume_trace_for_turn"]
