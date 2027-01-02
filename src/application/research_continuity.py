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
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from src.domain.runtime_entities import WebLookupRun
    from src.tools.web_agent import WebToolTrace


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


def saved_answer_trace(
    run: WebLookupRun, *, question: str, thread_id: str | None, turn_id: str,
) -> WebToolTrace:
    """The explicit answer-only API remains restricted to deep research."""
    from src.web.research_contract import DEEP_RESEARCH_PREFIX

    if (run.research_context.get("research_mode") != "deep"
            or not question.lstrip().startswith(DEEP_RESEARCH_PREFIX)
            or question.lstrip().removeprefix(DEEP_RESEARCH_PREFIX).strip() != run.query):
        raise ValueError("该研究资料与中断的问题不匹配")
    return _read_saved_answer(run, question=question, thread_id=thread_id, turn_id=turn_id)


def selected_answer_trace(
    run: WebLookupRun, *, question: str, thread_id: str, turn_id: str,
) -> WebToolTrace:
    """Only called with an original server-selected run, never a client-supplied ID."""
    from src.web.query_normalizer import normalize_web_query

    if (run.research_context.get("research_mode") != "standard"
            or normalize_web_query(question.strip()).canonical_query != run.query):
        raise ValueError("该研究资料与中断的问题不匹配")
    return _read_saved_answer(run, question=question, thread_id=thread_id, turn_id=turn_id)


def _read_saved_answer(
    run: WebLookupRun, *, question: str, thread_id: str | None, turn_id: str,
) -> WebToolTrace:
    """Rehydrate only reads admitted by the original server-side research run."""
    from src.tools.web_agent import WebToolTrace
    from src.web.research.research_interaction import steering_answer_call
    from src.web.tool_evidence import admit_tool_evidence

    context = run.research_context
    trace = context.get("tool_trace") or {}
    owner = context.get("owner") or {}
    if (
        not thread_id or run.owner_thread_id != thread_id or owner.get("thread_id") != thread_id
        or owner.get("turn_id") != turn_id
        or run.status != "completed" or run.provider_status != "found"
        or context.get("run_kind") != "autonomous_research"
        or trace.get("evidence_status") != "read_backed"
    ):
        raise ValueError("该研究资料与中断的问题不匹配")
    # Discovery was verified before persistence. Never promote search results,
    # diagnostic previews, source summaries or an unfinished model draft.
    rows = trace.get("evidence_calls") or []
    reads, _ = admit_tool_evidence(
        [row for row in rows if isinstance(row, dict) and not row.get("cross_task")],
        require_discovery=False,
    )
    if not reads:
        raise ValueError("没有可恢复的已读资料")
    calls = list(reads)
    steering = (context.get("deep") or {}).get("steering")
    if steering and context.get("autonomous_supplements"):
        calls.append(steering_answer_call(run.query, steering))
    # Research and synthesis share a turn ceiling even across a restart.
    # Keep the original usage attribution, never restore a draft or deadline.
    continuity = context.get("continuity") or {}
    stop = continuity.get("research_stop") or {}
    usage = continuity.get("usage") or {}
    return WebToolTrace(
        query=question, run_id=run.id, calls=tuple(calls),
        evidence_calls=tuple(reads), require_discovery=False,
        structured_delivery=tuple(continuity.get("structured_delivery") or ()),
        stop_reason=str(stop.get("reason") or run.stop_reason or ""),
        model_calls=int(stop.get("model_calls") or 0),
        tool_calls=int((stop.get("usage") or {}).get("tool_calls") or 0),
        usage={**usage, "attribution": f"research_run:{run.id}"} if usage.get("calls") else {},
        continuity_gap=str(stop.get("gap") or "")[:1000],
    )
