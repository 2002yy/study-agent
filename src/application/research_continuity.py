"""Same-task research continuity helpers.

A continuation of an interrupted chat turn already reuses the turn row and the
partial answer. This module adds the missing part: the prior research trace, so
the next attempt can rebuild the read table and the task ledger instead of
re-searching from zero.
"""

from __future__ import annotations

import inspect
from typing import Any


def _call_key(call: dict[str, Any]) -> tuple[str, str]:
    raw_result = call.get("result")
    result: dict[str, Any] = raw_result if isinstance(raw_result, dict) else {}
    read_id = str(result.get("read_id") or "")
    if read_id:
        return ("read", read_id)
    raw_arguments = call.get("arguments")
    arguments: dict[str, Any] = (
        raw_arguments if isinstance(raw_arguments, dict) else {}
    )
    return (
        str(call.get("name") or ""),
        str(result.get("url") or arguments.get("url") or ""),
    )


def merge_calls(
    older: list[Any], newer: list[Any]
) -> list[dict[str, Any]]:
    """Older resume layers first, newer calls last, one entry per identity."""

    seen: set[tuple[str, str]] = set()
    merged: list[dict[str, Any]] = []
    for call in [*older, *newer]:
        if not isinstance(call, dict):
            continue
        key = _call_key(call)
        if key in seen:
            continue
        seen.add(key)
        merged.append(call)
    return merged[:80]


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
        "calls": calls,
        "research_tasks": tasks if isinstance(tasks, list) else [],
        "stop_reason": str(tools.get("stop_reason") or ""),
    }


def resume_kwargs(resolve: Any, trace: dict[str, Any] | None) -> dict[str, Any]:
    """Pass ``resume_trace`` only to a resolver that declares it."""

    if not trace:
        return {}
    try:
        parameters = dict(inspect.signature(resolve).parameters)
    except (TypeError, ValueError):
        return {}
    if "resume_trace" in parameters or any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in parameters.values()
    ):
        return {"resume_trace": trace}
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
