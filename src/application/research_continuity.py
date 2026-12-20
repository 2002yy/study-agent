"""Same-task research continuity helpers.

A continuation of an interrupted chat turn already reuses the turn row and the
partial answer. This module adds the missing part: the prior research trace, so
the next attempt can rebuild the read table and the task ledger instead of
re-searching from zero.
"""

from __future__ import annotations

import hashlib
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
    "browser_view",
    "max_comments",
    "audio_seconds",
    "max_chars",
)


def _digest(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    ).hexdigest()


def _call_key(call: dict[str, Any]) -> str:
    """Identity of an observed attempt, not just the intended request.

    Stored read ids identify one immutable read. Search retries and legacy
    reads can have different results for the same request; keep each distinct
    outcome. A recall is not a read, even when it carries the same read id.
    """
    name = str(call.get("name") or "")
    raw_result = call.get("result")
    result: dict[str, Any] = raw_result if isinstance(raw_result, dict) else {}
    read_id = str(result.get("read_id") or "")
    if name == "web_read" and read_id:
        return f"read:{read_id}"
    raw_arguments = call.get("arguments")
    arguments: dict[str, Any] = raw_arguments if isinstance(raw_arguments, dict) else {}
    if name in {"web_search", "web_read"}:
        important = {key: arguments.get(key) for key in _KEY_FIELDS}
        outcome: Any = (
            result.get("status"), result.get("ok"), result.get("reason"),
            result.get("error_code"), result.get("error"),
            result.get("results") if name == "web_search" else
            result.get("content") or result.get("readme"),
        )
    else:
        # GitHub operations distinguish repo/ref/number/path/symbol, not just
        # the web URL fields. Local task/coverage updates are distinct too.
        important = arguments
        outcome = {
            key: value for key, value in result.items()
            if key not in {"seconds", "duration_ms", "elapsed_seconds", "usage", "cached", "resumed"}
        }
    return f"{name}:{_digest((important, outcome))}"


def _read_quality(call: dict[str, Any]) -> tuple[int, int, int]:
    result = call.get("result") or {}
    if not isinstance(result, dict):
        return (0, 0, 0)
    body = str(result.get("content") or result.get("readme") or "")
    return (
        int(bool(result.get("ok") and not result.get("error"))),
        int(not result.get("cached") and not result.get("preview")),
        len(body),
    )


def merge_calls(
    older: list[Any], newer: list[Any]
) -> list[dict[str, Any]]:
    """Merge observed attempts without dropping a later successful retry.

    Identical checkpoints deduplicate. For one immutable read id, keep the
    best available representation rather than letting a preview or recall
    overwrite the body. No count cap removes accumulated source evidence.
    """
    positions: dict[tuple[bool, str], int] = {}
    merged: list[dict[str, Any]] = []
    for call in [*older, *newer]:
        if not isinstance(call, dict):
            continue
        key = _call_key(call)
        # A previous task's lead cannot displace a fresh read with the same identity.
        scoped_key = (bool(call.get("cross_task")), key)
        if scoped_key in positions:
            index = positions[scoped_key]
            if key.startswith("read:") and _read_quality(call) > _read_quality(merged[index]):
                merged[index] = call
            continue
        positions[scoped_key] = len(merged)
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
        "research_coverage": list(tools.get("research_coverage") or []),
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
    if "resume_requested" in parameters:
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
