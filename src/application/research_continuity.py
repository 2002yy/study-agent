"""Same-task research continuity helpers.

A continuation of an interrupted chat turn already reuses the turn row and the
partial answer. This module adds the missing part: the prior research trace, so
the next attempt can rebuild the read table and the task ledger instead of
re-searching from zero.
"""

from __future__ import annotations

import inspect
from typing import Any


def prior_web_trace(turn: Any) -> dict[str, Any] | None:
    """Return the resumable part of a turn's persisted web-tool trace.

    ``None`` when the turn never produced a read: there is nothing to recall,
    so the caller must start a normal research attempt.
    """

    snapshot = getattr(turn, "rag_snapshot", None)
    if not isinstance(snapshot, dict):
        return None
    tools = snapshot.get("web_tools")
    if not isinstance(tools, dict):
        return None
    calls = tools.get("calls")
    if not isinstance(calls, list) or not calls:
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


__all__ = ["prior_web_trace", "resume_kwargs", "resume_trace_for_turn"]
