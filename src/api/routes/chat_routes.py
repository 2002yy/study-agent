"""Thin HTTP/SSE adapters for the SQLite-backed chat application service."""

from __future__ import annotations

import asyncio
from contextlib import suppress
import time
from typing import Annotated, Any, AsyncIterator
import uuid

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from src.api.models.chat import (
    AbandonTurnResponse,
    CancelTurnRequest,
    CancelTurnResponse,
    ChatRequest,
    ChatResponse,
    CommitTurnRequest,
    CommitTurnResponse,
    DraftCompletionRequest,
    DraftCompletionResponse,
    TurnStatusResponse,
)
from src.api.errors import bad_gateway, bad_request, client_closed, conflict, not_found, upstream_timeout
from src import llm_spend_guard as spend
from src.application import draft_completion
from src.infrastructure.sqlite.spend_ledger import SpendLedgerConflict
from src.application.chat_service import (
    ChatService,
    ResearchRequested,
    TurnCancelled,
    answer_validation_active,
)
from src.application.helpers import sse_event, stream_usage_payload
from src.application.generation_outcome import error_outcome
from src.application.policy_chat_service import PolicyChatCommand
from src.application.research_evidence import (
    research_binding_rows,
    research_run_provenance,
    research_sources_snapshot,
)
from src.web.research.research_approach import approach_event
from src.web.research.research_interaction import interaction_event
from src.web.research.steering_replies import reply_projection
from src.application.runtime_repository import (
    get_chat_service,
    get_session_attachment_service,
    get_session_service,
    get_web_lookup_service,
)
from src.application.session_service import SessionService
from src.application.web_lookup_service import WebLookupService
from src.web.research_contract import DEEP_RESEARCH_PREFIX
from src.turn_context import unpack_scene_turn_context

router = APIRouter(tags=["chat"])
ChatServiceDependency = Annotated[ChatService, Depends(get_chat_service)]
WebLookupServiceDependency = Annotated[
    WebLookupService,
    Depends(get_web_lookup_service),
]
SessionServiceDependency = Annotated[SessionService, Depends(get_session_service)]


def _drain_queued_archive(
    session_service: SessionService | None, thread_id: str | None
) -> None:
    """Best-effort execution of a persisted "archive after cancel" intent."""
    if session_service is None or not thread_id:
        return
    with suppress(Exception):
        session_service.execute_queued_archive_if_due(thread_id)


class _ClientDisconnected(Exception):
    pass


class _TurnCancelled(Exception):
    """Signals that a turn cancellation was observed during streaming."""

    def __init__(self, turn_id: str, operation_id: str) -> None:
        super().__init__(f"Turn cancelled during streaming: {turn_id}")
        self.turn_id = turn_id
        self.operation_id = operation_id


def pedagogy_summary_from_plan(plan: Any) -> dict[str, Any]:
    """Compact pedagogy snapshot for the chat response (decision point a)."""
    raw_ids = getattr(plan, "evidence_ids", ()) or ()
    return {
        "mode": str(getattr(plan, "mode", "") or ""),
        "phase": str(getattr(plan, "phase", "") or ""),
        "move": str(getattr(plan, "move", "") or ""),
        "disclosure_level": int(getattr(plan, "disclosure_level", 0) or 0),
        "evidence_ids": [str(eid) for eid in raw_ids],
    }


@router.post("/chat", response_model=ChatResponse)
def chat_endpoint(
    request: ChatRequest,
    service: ChatServiceDependency,
    research_service: WebLookupServiceDependency,
) -> ChatResponse:
    try:
        prepared = service.start_turn(_chat_command(request, research_service))
        reply = service.generate(prepared)
    except TurnCancelled as exc:
        raise client_closed(
            {
                "message": "Chat turn cancelled",
                "generation": {"status": "cancelled", "finish_reason": "unknown"},
                "turn_id": exc.turn_id,
                "operation_id": exc.operation_id,
                "stage": exc.stage,
            }
        ) from exc
    except ValueError as exc:
        raise conflict(str(exc)) from exc
    except (RuntimeError, TimeoutError) as exc:
        outcome = error_outcome(exc)
        detail = {"message": "生成请求未能完成", "generation": outcome}
        if outcome["status"] == "timeout":
            raise upstream_timeout(detail) from exc
        raise bad_gateway(detail) from exc
    completed = service.repository.get_chat_turn(prepared.turn.id)
    return ChatResponse(
        reply=reply,
        session_id=prepared.thread.id,
        turn_id=prepared.turn.id,
        route=prepared.route,
        rag=prepared.rag,
        pedagogy=pedagogy_summary_from_plan(prepared.pedagogy_plan),
        reasoning=completed.reasoning if completed is not None else "",
        reasoning_ms=completed.reasoning_ms if completed is not None else 0,
    )


_research_writers: set[asyncio.Task[None]] = set()


async def _observe_research_writer(source: AsyncIterator[str]) -> AsyncIterator[str]:
    """One writer owns preparation, validation and commit. SSE only observes it."""
    frames: asyncio.Queue[str | None] = asyncio.Queue(maxsize=16)
    detached = False

    async def write() -> None:
        try:
            async for frame in source:
                if not detached:
                    await frames.put(frame)
        finally:
            if not detached:
                await frames.put(None)

    # Keep a strong reference after ASGI cancels or closes its body iterator.
    # No replay of start_turn or the provider stream occurs on disconnect.
    task = asyncio.create_task(write(), name="deep-research-answer")
    _research_writers.add(task)
    task.add_done_callback(_research_writers.discard)
    try:
        while (frame := await frames.get()) is not None:
            yield frame
        await asyncio.shield(task)
    finally:
        detached = True
        # Unblock a writer suspended in put() when the reader went away.
        while not frames.empty():
            frames.get_nowait()


@router.post("/chat/stream")
async def chat_stream_endpoint(
    chat_request: ChatRequest,
    http_request: Request,
    service: ChatServiceDependency,
    research_service: WebLookupServiceDependency,
    session_service: SessionServiceDependency,
) -> StreamingResponse:
    # Establish the turn identity *before* preparation starts so a brand-new
    # session (no session_id) can still have its opening streamed during
    # research.  A continuation reuses its existing turn identity; only a
    # genuinely new turn gets a pre-generated id, and retries still create a new
    # turn because they carry neither a turn_id nor a continuation id.
    effective_turn_id = chat_request.turn_id or chat_request.continuation_of_turn_id
    command_request = chat_request
    if effective_turn_id is None:
        # Brand-new turn: pre-generate the identity so its research opening can be
        # streamed during preparation. Use the same identity for cancellation.
        effective_turn_id = f"turn_{uuid.uuid4().hex}"
        command_request = chat_request.model_copy(update={"turn_id": effective_turn_id})
    try:
        command = _chat_command(command_request, research_service)
    except ValueError as exc:
        raise conflict(str(exc)) from exc

    finish_on_disconnect = (
        chat_request.finish_on_disconnect
        and unpack_scene_turn_context(chat_request.scene)[0] == "single"
        and (not chat_request.answer_only or command.saved_research is not None)
        and chat_request.user_input.lstrip().startswith(DEEP_RESEARCH_PREFIX)
    )

    async def events() -> AsyncIterator[str]:
        prepare_task = asyncio.create_task(
            asyncio.to_thread(service.start_turn, command)
        )
        observed_research_version: tuple[str, int] | None = None
        observed_computation: str | None = None

        async def progress(turn_id: str) -> list[str]:
            nonlocal observed_research_version, observed_computation
            run = await asyncio.to_thread(
                research_service.latest_owned_by_turn, turn_id, observed=observed_research_version,
            )
            if run is None or observed_research_version == (run.id, run.version):
                return []
            observed_research_version = (run.id, run.version)
            frames = [sse_event("research", _research_progress(run))]
            computation = _latest_computation(run)
            if computation and computation["tool_run_id"] != observed_computation:
                observed_computation = str(computation["tool_run_id"])
                frames.append(sse_event("computation", computation))
            return frames

        try:
            ticks = 1
            remaining = 0
            while not prepare_task.done():
                if not finish_on_disconnect and chat_request.turn_id and await http_request.is_disconnected():
                    raise _ClientDisconnected
                if not remaining:
                    frames = await progress(effective_turn_id)
                    for frame in frames:
                        yield frame
                    ticks = 1 if frames else min(ticks * 2, 8)
                    remaining = ticks
                remaining -= 1
                await asyncio.wait({prepare_task}, timeout=0.05)

            try:
                prepared = prepare_task.result()
            except TurnCancelled as exc:
                yield sse_event(
                    "cancelled",
                    {
                        "turn_id": exc.turn_id,
                        "operation_id": exc.operation_id,
                        "stage": exc.stage,
                    },
                )
                return
            except Exception as exc:
                yield sse_event(
                    "error",
                    {"message": str(exc), "error_type": type(exc).__name__},
                )
                return

            # Never wait for the next polling tick to flush the last checkpoint.
            for frame in await progress(prepared.turn.id):
                yield frame
        except (_ClientDisconnected, asyncio.CancelledError, GeneratorExit) as disconnect:
            # ASGI can close the stream between polls. The worker thread still
            # owns the turn, so settle it when preparation finishes.
            _settle_disconnected_preparation(prepare_task, service)
            await asyncio.to_thread(
                research_service.cancel_owned_by_turn, effective_turn_id, wait_seconds=0.0,
            )
            if isinstance(disconnect, _ClientDisconnected):
                return
            raise

        reply_parts: list[str] = []
        reasoning_parts: list[str] = []
        reasoning_started_at: float | None = None
        reasoning_ms = 0
        reasoning_queue: asyncio.Queue[str] = asyncio.Queue()
        stream = service.stream_async(
            prepared, on_reasoning=reasoning_queue.put_nowait
        )
        buffered_validation = answer_validation_active(prepared)

        def reasoning_snapshot() -> tuple[str, int]:
            nonlocal reasoning_ms
            text = "".join(reasoning_parts)
            if text and reasoning_ms == 0 and reasoning_started_at is not None:
                reasoning_ms = max(
                    1, int((time.monotonic() - reasoning_started_at) * 1000)
                )
            return text, reasoning_ms

        def settle_interrupted(partial: str) -> None:
            text, duration = reasoning_snapshot()
            if text:
                service.interrupt_turn(
                    prepared, partial, reasoning=text, reasoning_ms=duration
                )
            else:
                service.interrupt_turn(prepared, partial)

        def settle_failed(partial: str = "") -> None:
            text, duration = reasoning_snapshot()
            if text:
                service.fail_turn(
                    prepared, partial, reasoning=text, reasoning_ms=duration
                )
            elif partial:
                service.fail_turn(prepared, partial)
            else:
                service.fail_turn(prepared)
        cancel_poll = (
            _make_cancel_poll(
                service,
                prepared.turn.id,
                prepared.turn.operation_id or "",
            )
            if prepared.turn.operation_id
            else None
        )

        try:
            yield sse_event(
                "session",
                {
                    "session_id": prepared.thread.id,
                    "turn_id": prepared.turn.id,
                    "operation_id": prepared.turn.operation_id,
                },
            )
            yield sse_event("route", prepared.route)
            yield sse_event("rag", prepared.rag)
            # RQ1-C answer batch: research-backed turns buffer the whole
            # candidate until the publication gate passes; nothing is flushed
            # before complete_turn returns the verified text.  Binding failure
            # therefore emits zero candidate tokens.  The predicate is the
            # same one the gate itself uses, so policy-denied turns stream
            # token-by-token like ordinary chat.
            web_tools = prepared.rag.get("web_tools")
            if (
                isinstance(web_tools, dict)
                and web_tools.get("error")
                and web_tools.get("used") is not True
            ):
                notice = _web_failure_notice(web_tools)
                # For a research-validation turn, this route-owned UI notice is
                # not part of the model candidate and must not enter the binder
                # or its answer hash.  The underlying web-tools truth remains
                # available in route/RAG metadata.  Ordinary chat keeps the
                # historical learner-facing notice behavior.
                if not buffered_validation:
                    reply_parts.append(notice)
                    yield sse_event("token", {"text": notice})
            elif isinstance(web_tools, dict) and web_tools.get("used") is True:
                preview = _web_source_preview(web_tools)
                if preview and not buffered_validation:
                    reply_parts.append(preview)
                    yield sse_event("token", {"text": preview})
            while True:
                try:
                    async for kind, payload in _stream_events_until_disconnected(
                        stream,
                        None if finish_on_disconnect else http_request,
                        reasoning_queue=reasoning_queue,
                        cancel_poll=cancel_poll,
                    ):
                        if kind == "reasoning":
                            # Display-only stream stored beside the turn for reload; it
                            # never enters the candidate answer, citations or gate.
                            if reasoning_started_at is None:
                                reasoning_started_at = time.monotonic()
                            reasoning_parts.append(payload)
                            yield sse_event("reasoning", {"text": payload})
                            continue
                        if reasoning_started_at is not None and reasoning_ms == 0:
                            reasoning_ms = max(
                                1, int((time.monotonic() - reasoning_started_at) * 1000)
                            )
                        reply_parts.append(payload)
                        if not buffered_validation:
                            yield sse_event("token", {"text": payload})

                    break
                except ResearchRequested as request:
                    # A return to research must precede any answer text.
                    if reply_parts or not prepared.request_research:
                        raise
                    switch = asyncio.create_task(asyncio.to_thread(prepared.request_research, prepared, request.focus))
                    try:
                        while not switch.done():
                            if cancel_poll and cancel_poll():
                                raise _TurnCancelled(cancel_poll.turn_id, cancel_poll.operation_id)
                            if not finish_on_disconnect and await http_request.is_disconnected():
                                raise _ClientDisconnected
                            for frame in await progress(effective_turn_id):
                                yield frame
                            await asyncio.wait({switch}, timeout=0.3)
                        prepared = switch.result()
                        for frame in await progress(effective_turn_id):
                            yield frame
                    except TurnCancelled as exc:
                        raise _TurnCancelled(exc.turn_id, exc.operation_id) from None
                    except (_ClientDisconnected, _TurnCancelled, asyncio.CancelledError, GeneratorExit):
                        _settle_disconnected_preparation(switch, service)
                        await asyncio.to_thread(
                            research_service.cancel_owned_by_turn, effective_turn_id, wait_seconds=1.0,
                        )
                        raise
                    buffered_validation = answer_validation_active(prepared)
                    yield sse_event("route", prepared.route)
                    yield sse_event("rag", prepared.rag)
                    stream = service.stream_async(prepared, on_reasoning=reasoning_queue.put_nowait)

            # A provider stream may end without yielding when cancellation won
            # the generation-start CAS. Durable cancellation outranks the
            # transient transport signal so its terminal state can always be
            # settled through finish_cancelled_turn rather than a fenced
            # interrupt write.
            if cancel_poll is not None and cancel_poll():
                raise _TurnCancelled(
                    cancel_poll.turn_id,
                    cancel_poll.operation_id,
                )
            if not finish_on_disconnect and await http_request.is_disconnected():
                raise _ClientDisconnected

            suffix = "".join(reply_parts)
            reasoning_text, reasoning_duration = reasoning_snapshot()

            def complete_if_active() -> Any:
                # Second linearization check in the worker immediately before
                # complete_turn begins. The application service performs the
                # final checkpoint again immediately before each physical
                # binder provider attempt.
                if cancel_poll is not None and cancel_poll():
                    raise _TurnCancelled(
                        cancel_poll.turn_id,
                        cancel_poll.operation_id,
                    )
                if reasoning_text:
                    return service.complete_turn(
                        prepared,
                        suffix,
                        reasoning=reasoning_text,
                        reasoning_ms=reasoning_duration,
                    )
                return service.complete_turn(prepared, suffix)

            try:
                completed = await asyncio.to_thread(complete_if_active)
            except TurnCancelled as exc:
                # Application-level binder checkpoints use TurnCancelled so the
                # signal cannot be mistaken for a provider failure/retry. Route
                # it back through the existing streaming cancellation state
                # machine, which owns durable terminal settlement below.
                raise _TurnCancelled(exc.turn_id, exc.operation_id) from None
            except ValueError:
                # A cancel request can arrive after the binder provider call
                # started but before its completion write. The repository then
                # rejects the completion write; preserve cancellation semantics
                # instead of surfacing a generic stream error.
                if cancel_poll is not None and cancel_poll():
                    raise _TurnCancelled(
                        cancel_poll.turn_id,
                        cancel_poll.operation_id,
                    ) from None
                raise
            if buffered_validation:
                yield sse_event("token", {"text": completed.assistant_message})
            yield sse_event("usage", stream_usage_payload(completed.assistant_message))
            yield sse_event(
                "done",
                {
                    "session_id": prepared.thread.id,
                    "turn_id": prepared.turn.id,
                    "reply": completed.assistant_message,
                    "reasoning": completed.reasoning,
                    "reasoning_ms": completed.reasoning_ms,
                    "generation": prepared.route.get("generation"),
                    "pedagogy": pedagogy_summary_from_plan(prepared.pedagogy_plan),
                },
            )
        except _ClientDisconnected:
            prepared.route["generation"] = {"status": "disconnected", "finish_reason": "unknown"}
            with suppress(ValueError):
                settle_interrupted(
                    _publishable_partial(reply_parts, buffered_validation)
                )
            return
        except _TurnCancelled as exc:
            prepared.route["generation"] = {"status": "cancelled", "finish_reason": "unknown"}
            partial = _publishable_partial(reply_parts, buffered_validation)
            with suppress(ValueError):
                text, duration = reasoning_snapshot()
                if text:
                    service.finish_cancelled_turn(
                        prepared, partial, reasoning=text, reasoning_ms=duration
                    )
                else:
                    service.finish_cancelled_turn(prepared, partial)
            yield sse_event(
                "cancelled",
                {
                    "turn_id": exc.turn_id,
                    "operation_id": exc.operation_id,
                    "stage": "generation",
                    "partial": partial,
                    "generation": prepared.route["generation"],
                },
            )
            return
        except asyncio.CancelledError:
            prepared.route["generation"] = {"status": "cancelled", "finish_reason": "unknown"}
            with suppress(ValueError):
                settle_interrupted(
                    _publishable_partial(reply_parts, buffered_validation)
                )
            raise
        except Exception as exc:
            prepared.route["generation"] = error_outcome(exc)
            partial = _publishable_partial(reply_parts, buffered_validation)
            with suppress(ValueError):
                if partial:
                    settle_interrupted(partial)
                else:
                    settle_failed()
            yield sse_event(
                "error",
                {"message": str(exc), "error_type": type(exc).__name__, "generation": prepared.route["generation"]},
            )
        finally:
            with suppress(RuntimeError):
                await stream.aclose()
            current = service.repository.get_chat_turn(prepared.turn.id)
            if current is not None and current.status == "streaming":
                partial = _publishable_partial(reply_parts, buffered_validation)
                with suppress(ValueError):
                    if partial:
                        settle_interrupted(partial)
                    else:
                        settle_failed()
            # G12 decision 15: run a queued archive once the operation settled.
            _drain_queued_archive(session_service, prepared.thread.id)

    return StreamingResponse(
        _observe_research_writer(events()) if finish_on_disconnect else events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _trace_progress(context: dict[str, Any]) -> dict[str, Any]:
    """Live progress from the autonomous trace, not from legacy deep steps.

    Every round checkpoints `context["tool_trace"]["calls"]` before the run
    finishes, so these numbers move while research is still running. Nothing
    here invents a phase: a stage is reported only for work that happened.
    """

    trace = context.get("tool_trace") if isinstance(context, dict) else None
    calls = trace.get("calls") if isinstance(trace, dict) else None
    rows = [call for call in calls or () if isinstance(call, dict)]
    searches = [row for row in rows if str(row.get("name") or "") == "web_search"]
    reads = [row for row in rows if str(row.get("name") or "") == "web_read"]
    ok_reads: list[dict[str, Any]] = []
    failed_reads: list[dict[str, Any]] = []
    for row in reads:
        raw_result = row.get("result")
        result: dict[str, Any] = raw_result if isinstance(raw_result, dict) else {}
        body = str(result.get("content") or result.get("readme") or "")
        (ok_reads if result.get("ok") is True and body.strip() else failed_reads).append(row)

    findings: list[dict[str, Any]] = []
    for index, row in enumerate(ok_reads[-5:]):
        raw_result = row.get("result")
        result = raw_result if isinstance(raw_result, dict) else {}
        raw_arguments = row.get("arguments")
        arguments = raw_arguments if isinstance(raw_arguments, dict) else {}
        url = str(result.get("url") or arguments.get("url") or "")
        body = str(result.get("content") or result.get("readme") or "").strip()
        findings.append(
            {
                "id": str(result.get("read_id") or row.get("read_id") or f"read-{index}"),
                "kind": "source_excerpt",
                "title": str(result.get("title") or url or "已读页面")[:200],
                "url": url,
                "text": body[:240],
            }
        )

    gaps = [
        str((row.get("result") or {}).get("error") or "read_failed")[:160]
        for row in failed_reads[-3:]
        if isinstance(row.get("result"), dict)
    ]
    last = rows[-1] if rows else None
    last_kind = str(last.get("name") or "") if last else None
    if last_kind == "web_read" and last is not None:
        raw_result = last.get("result")
        result = raw_result if isinstance(raw_result, dict) else {}
        raw_arguments = last.get("arguments")
        arguments = raw_arguments if isinstance(raw_arguments, dict) else {}
        last_text = "已阅读：" + str(result.get("title") or arguments.get("url") or "")
    elif last_kind == "web_search" and last is not None:
        raw_arguments = last.get("arguments")
        arguments = raw_arguments if isinstance(raw_arguments, dict) else {}
        last_text = "搜索：" + str(arguments.get("query") or "")
    else:
        last_text = None
    return {
        "search_count": len(searches),
        "read_ok": len(ok_reads),
        "read_failed": len(failed_reads),
        "findings": findings,
        "gaps": gaps,
        "last_kind": last_kind,
        "last_text": last_text,
        "urls": [
            str((row.get("result") or {}).get("url") or (row.get("arguments") or {}).get("url") or "")
            for row in ok_reads
        ],
    }


def _research_progress(run: Any) -> dict[str, Any]:
    from src.tools.research_coverage import MAX_UNDERSTANDING_CHARS

    deep = {}
    active_metrics = {}
    active_brief = {}
    context = getattr(run, "research_context", None)
    if isinstance(context, dict):
        candidate = context.get("deep")
        if isinstance(candidate, dict):
            deep = candidate
        candidate = context.get("claim_engine_metrics")
        if isinstance(candidate, dict):
            active_metrics = candidate
        candidate = context.get("claim_engine_evidence_brief")
        if isinstance(candidate, dict):
            active_brief = candidate

    def count(name: str, fallback: Any = 0) -> int:
        try:
            return max(0, int(active_metrics.get(name, fallback) or 0))
        except (TypeError, ValueError):
            return 0

    steps = [
        step for step in deep.get("steps", []) if isinstance(step, dict)
    ]
    notes = [note for note in deep.get("notes", []) if isinstance(note, dict)]
    read_summary = context.get("read_summary") if isinstance(context, dict) else None
    successful_reads = read_summary.get("successful", 0) if isinstance(read_summary, dict) else 0
    last_step = steps[-1] if steps else None
    owner = context.get("owner") if isinstance(context, dict) else None
    turn_id = str(owner.get("turn_id") or "") if isinstance(owner, dict) else ""
    lineage = context.get("lineage") if isinstance(context, dict) else None
    # Bind the true lineage root for a child run; isolation still keys on the
    # current run identity client-side.
    root_run_id = (
        str(lineage.get("root_run_id") or "") if isinstance(lineage, dict) else ""
    ) or run.id
    approach = approach_event(
        context.get("approach") if isinstance(context, dict) else None,
        root_run_id=root_run_id,
        turn_id=turn_id,
    )
    trace = _trace_progress(context if isinstance(context, dict) else {})
    stage = run.stage
    understanding = None
    if run.status in {"pending", "running"}:
        # Only the public note, never the coverage ledger or private reasoning.
        state = context.get("continuity") if isinstance(context, dict) else None
        public = state.get("task_understanding") if isinstance(state, dict) else None
        steering = deep.get("steering") or []
        if (
            isinstance(public, str) and 0 < len(public) <= MAX_UNDERSTANDING_CHARS
            and isinstance(steering, list)
            and all(isinstance(row, dict) and row.get("delivered_in_round") for row in steering)
        ):
            understanding = public
        if trace["read_ok"] or trace["read_failed"]:
            stage = "reading"
        elif trace["search_count"]:
            stage = "searching"
    progress = {
        "run_id": run.id,
        # Preparation may outlive the connection, before the session event.
        "owner_thread_id": getattr(run, "owner_thread_id", None),
        "status": run.status,
        "stage": stage,
        "provider_status": run.provider_status,
        "stop_reason": run.stop_reason,
        "error": run.error,
        "query_attempt_count": max(len(run.query_attempts), trace["search_count"]),
        "selected_source_count": max(
            len(run.selected_sources), len({url for url in trace["urls"] if url})
        ),
        "candidate_count": count("candidate_count"),
        "read_count": max(count("read_count", successful_reads), trace["read_ok"]),
        "cluster_count": count("cluster_count"),
        "open_critical_gap_count": count("open_critical_gap_count"),
        "active_phase": str(active_metrics.get("phase") or "") or None,
        "gate_status": str(active_brief.get("gate_status") or "") or None,
        "version": run.version,
        # Research opening ("研究开场"): optional; legacy clients ignore it.
        "approach": approach,
        "task_understanding": understanding,
        # G18 deep-research journey fields.
        "round": int(deep.get("round_index") or 0) or None,
        "notes_count": max(len(notes), trace["read_ok"]),
        "last_step_kind": (last_step or {}).get("kind") or trace["last_kind"],
        "last_step_text": (last_step or {}).get("text") or trace["last_text"],
        "findings": trace["findings"],
        "reading_gaps": trace["gaps"],
        # Provisional assistant replies (task understanding and sourced
        # judgments). Display-only: they are never the turn's answer.
        "replies": reply_projection(
            context if isinstance(context, dict) else {},
            run_id=run.id,
            turn_id=turn_id,
            active=run.status in {"pending", "running"},
        ),
        **interaction_event(run),
    }
    # The trace is the live source for the autonomous engine; an interaction
    # snapshot may carry an empty findings list, so the real reads win.
    if trace["findings"]:
        progress["findings"] = trace["findings"]
    if trace["gaps"]:
        progress["reading_gaps"] = trace["gaps"]
    return progress


def _latest_computation(run: Any) -> dict[str, Any] | None:
    """The newest authoritative computation on a run, if it is bound/valid."""

    context = getattr(run, "research_context", None)
    deep = context.get("deep") if isinstance(context, dict) else None
    entries = deep.get("computations") if isinstance(deep, dict) else None
    if not isinstance(entries, list) or not entries:
        return None
    latest = entries[-1]
    if not isinstance(latest, dict) or not latest.get("schema_version"):
        return None
    return {
        key: latest[key]
        for key in (
            "schema_version", "run_id", "tool_run_id", "status",
            "input_revision", "source_refs", "engine", "reason", "result",
        )
        if key in latest
    }


def _web_failure_notice(web_tools: dict[str, Any]) -> str:
    if web_tools.get("evidence_status") != "candidate_only":
        return "联网搜索失败，本回答未使用联网来源。\n\n"
    attempted_read = any(
        isinstance(call, dict) and call.get("name") == "web_read"
        for key in ("calls", "diagnostic_calls")
        for call in (web_tools.get(key) or [])
    )
    if attempted_read:
        return (
            "联网搜索获得了候选链接，已尝试读取，但未获得可用于回答的相关正文；"
            "本回答不将这些候选作为结论来源。\n\n"
        )
    return (
        "联网搜索获得了候选链接，但尚未读取正文；"
        "本回答不将这些候选作为结论来源。\n\n"
    )


def _web_source_preview(web_tools: dict[str, Any]) -> str:
    """Render only sources whose page/API payload entered answer context."""

    sources: list[tuple[str, str]] = []
    seen: set[str] = set()
    used_sources = web_tools.get("used_sources")
    if not isinstance(used_sources, list):
        return ""
    for item in used_sources:
        if not isinstance(item, dict):
            continue
        title = " ".join(str(item.get("title") or "").split())
        url = str(item.get("url") or "").strip()
        if not title or not url.startswith(("https://", "http://")):
            continue
        key = url.rstrip("/").casefold()
        if key in seen:
            continue
        seen.add(key)
        sources.append((title, url))
    if not sources:
        return ""
    total = len(sources)
    preview = sources[:3]
    lines = [f"联网正文读取已完成，本次使用的来源（预览 {len(preview)}/{total}）："]
    lines.extend(f"- [{title}]({url})" for title, url in preview)
    return "\n".join(lines) + "\n\n"


def _publishable_partial(
    reply_parts: list[str], buffered_validation: bool
) -> str:
    """Return only text that was already eligible for learner publication."""

    if buffered_validation:
        return ""
    return "".join(reply_parts)


def _settle_disconnected_preparation(
    prepare_task: asyncio.Task[Any],
    service: ChatService,
) -> None:
    async def settle() -> None:
        try:
            prepared = await prepare_task
        except Exception:
            return
        with suppress(ValueError):
            service.interrupt_turn(prepared, "")

    asyncio.create_task(settle())


async def _stream_events_until_disconnected(
    stream: AsyncIterator[str],
    request: Request | None,
    *,
    reasoning_queue: asyncio.Queue[str] | None = None,
    poll_interval: float = 0.05,
    cancel_poll: Any = None,
) -> AsyncIterator[tuple[str, str]]:
    """Yield live reasoning and answer events while disconnects/cancel stay observable.

    ``reasoning_queue`` receives provider reasoning deltas through the
    ``on_reasoning`` callback. Reasoning is drained between waits so it can be
    shown during a long thinking phase before any answer token arrives.
    """

    def pending_reasoning() -> list[str]:
        if reasoning_queue is None:
            return []
        items: list[str] = []
        while True:
            try:
                items.append(reasoning_queue.get_nowait())
            except asyncio.QueueEmpty:
                return items

    while True:
        for text in pending_reasoning():
            yield ("reasoning", text)
        next_token: asyncio.Task[str] = asyncio.create_task(
            _next_stream_token(stream)
        )
        try:
            while not next_token.done():
                done, _ = await asyncio.wait({next_token}, timeout=poll_interval)
                if done:
                    break
                for text in pending_reasoning():
                    yield ("reasoning", text)
                if cancel_poll is not None and cancel_poll():
                    next_token.cancel()
                    with suppress(asyncio.CancelledError):
                        await next_token
                    raise _TurnCancelled(cancel_poll.turn_id, cancel_poll.operation_id)
                if request is not None and await request.is_disconnected():
                    next_token.cancel()
                    with suppress(asyncio.CancelledError):
                        await next_token
                    raise _ClientDisconnected
            try:
                token = next_token.result()
            except StopAsyncIteration:
                for text in pending_reasoning():
                    yield ("reasoning", text)
                return
            for text in pending_reasoning():
                yield ("reasoning", text)
            yield ("token", token)
        finally:
            if not next_token.done():
                next_token.cancel()
                with suppress(asyncio.CancelledError):
                    await next_token


def _make_cancel_poll(
    service: ChatService, turn_id: str, operation_id: str
) -> Any:
    """Build a cooperative cancel poll callable for the streaming loop."""

    def poll() -> bool:
        return service.repository.turn_cancel_requested(turn_id, operation_id)

    poll.turn_id = turn_id  # type: ignore[attr-defined]
    poll.operation_id = operation_id  # type: ignore[attr-defined]
    return poll


async def _next_stream_token(stream: AsyncIterator[str]) -> str:
    return await anext(stream)


@router.post("/chat/turns/{turn_id}/cancel", response_model=CancelTurnResponse)
def cancel_turn_endpoint(
    turn_id: str,
    request: CancelTurnRequest,
    service: ChatServiceDependency,
) -> CancelTurnResponse:
    """Register a cooperative cancellation request for an active turn.

    G12 decision 20: the POST only confirms the request was registered; the
    client polls the turn-status endpoint for the durable terminal state.
    Pre-reservation cancellations (turn row not yet persisted) wait briefly
    for the row to appear, mirroring the WebLookup ``cancel_owned_by_turn``
    bounded-wait precedent.
    """
    import time

    deadline = time.monotonic() + 2.0
    outcome = "not_found"
    turn = None
    while True:
        outcome, turn = service.repository.request_turn_cancel(
            turn_id,
            expected_operation_id=request.expected_operation_id,
            reason=request.reason,
        )
        if outcome != "not_found" or time.monotonic() >= deadline:
            break
        time.sleep(0.05)
    if outcome == "not_found":
        raise not_found("Chat turn not found")
    if outcome == "operation_mismatch":
        raise conflict("Chat turn operation mismatch")
    status = turn.status if turn is not None else None
    cancel_at = turn.cancel_requested_at if turn is not None else None
    return CancelTurnResponse(
        turn_id=turn_id,
        outcome=outcome,
        status=status,
        cancel_requested_at=cancel_at,
    )


@router.post("/chat/turns/{turn_id}/draft-completions", response_model=DraftCompletionResponse)
def draft_completion_endpoint(
    turn_id: str, body: DraftCompletionRequest, service: ChatServiceDependency,
) -> DraftCompletionResponse:
    """Two single-use slots per completed turn, enforced by the shared spend ledger."""
    rows = service.repository.draft_context(body.session_id)
    if not rows or turn_id not in {row["id"] for row in rows}:
        raise not_found("Chat turn not found")
    latest = rows[0]
    if latest["id"] != turn_id or latest["status"] != "completed":
        raise conflict("Chat turn changed")
    try:
        if not draft_completion.configured():
            return DraftCompletionResponse(available=False)
        key = f"draft:{turn_id}:{body.request_id}"
        with spend.spend_scope(run_id=turn_id, operation_id=key, purpose="draft_completion",
                               experiment=spend.experiment_id()):
            history = [row["prompt"] for row in reversed(rows) if row["status"] == "completed"]
            answer = latest["answer"] or ""
            if body.zero_prefix:
                return DraftCompletionResponse(candidates=draft_completion.predict(history, answer, key))
            suffix = draft_completion.complete(body.draft, history, answer, key)
    except SpendLedgerConflict as exc:
        raise conflict("Draft request already used") from exc
    except (ValueError, RuntimeError) as exc:
        if "超时" in str(exc):
            raise upstream_timeout("Draft completion timeout") from exc
        return DraftCompletionResponse(available=False)
    return DraftCompletionResponse(suffix=suffix)


@router.get("/chat/turns/{turn_id}/status", response_model=TurnStatusResponse)
def turn_status_endpoint(
    turn_id: str,
    service: ChatServiceDependency,
    session_service: SessionServiceDependency,
) -> TurnStatusResponse:
    """Poll the durable terminal state of a turn (G12 decision 20)."""
    turn = service.repository.turn_status(turn_id)
    if turn is None:
        raise not_found("Chat turn not found")
    thread_id = turn.pop("thread_id")
    # The archive service still owns the atomic due check and execution.
    if turn.pop("archive_pending"):
        _drain_queued_archive(session_service, thread_id)
    if turn["status"] in {"superseded", "failed", "cancelled", "interrupted"}:
        turn["completed_retry_turn_id"] = service.repository.completed_answer_id(thread_id, turn_id)
    return TurnStatusResponse(turn_id=turn_id, **turn)


@router.post(
    "/sessions/{session_id}/commit-turn",
    response_model=CommitTurnResponse,
)
def commit_turn_endpoint(
    session_id: str,
    request: CommitTurnRequest,
    service: ChatServiceDependency,
) -> CommitTurnResponse:
    if not request.turn_id:
        raise bad_request("turn_id is required")
    try:
        _, changed = service.commit_partial_turn(
            thread_id=session_id,
            turn_id=request.turn_id,
            operation_id=request.operation_id,
            user_input=request.user_input,
            assistant_message=request.agent_reply,
            role=request.role,
            mode=request.mode,
            model=request.model,
            route_snapshot=request.route_info,
            rag_snapshot=request.rag_info,
            conversation_instruction=request.conversation_instruction,
        )
    except ValueError as exc:
        raise conflict(str(exc)) from exc
    return CommitTurnResponse(
        session_id=session_id,
        committed=changed,
        message="ok" if changed else "already committed",
    )


@router.post(
    "/sessions/{session_id}/turns/{turn_id}/abandon",
    response_model=AbandonTurnResponse,
)
def abandon_interrupted_turn_endpoint(
    session_id: str,
    turn_id: str,
    service: ChatServiceDependency,
) -> dict[str, Any]:
    thread = service.repository.get_chat_thread(session_id)
    if thread is None:
        raise not_found("Session not found")
    turn = service.repository.get_chat_turn(turn_id)
    if turn is None or turn.thread_id != session_id:
        raise not_found("Chat turn not found")
    if turn.status == "abandoned":
        return {
            "session_id": session_id,
            "turn_id": turn_id,
            "status": "abandoned",
            "changed": False,
        }
    if turn.status not in {"interrupted", "failed"}:
        raise conflict(f"Chat turn cannot be abandoned from status {turn.status}")
    updated = service.repository.update_chat_turn(
        turn_id,
        assistant_message=turn.assistant_message,
        status="abandoned",
        expected_status=turn.status,
    )
    if updated is None:
        raise conflict("Chat turn state changed")
    return {
        "session_id": session_id,
        "turn_id": turn_id,
        "status": updated.status,
        "changed": True,
    }


def _chat_command(
    request: ChatRequest,
    research_service: WebLookupService | None = None,
    attachment_service: Any = None,
) -> PolicyChatCommand:
    # Message-level attachment identity: validated against *this* session and
    # bound before any research starts, so an invalid selection can never spawn
    # a research task or leak another thread's material.
    attachment_refs: list[dict[str, Any]] = []
    if request.attachment_ids:
        if attachment_service is None:
            # Resolved lazily from the same DI factory the attachment routes use,
            # so the endpoint signature stays stable for existing callers.
            attachment_service = get_session_attachment_service()
        if not request.session_id:
            raise ValueError("附件需要先有会话：请先在会话中发送，再添加附件")
        selected_ids, problems = attachment_service.validate_selection(
            request.session_id, request.attachment_ids
        )
        if problems:
            raise ValueError("附件不可用：" + "、".join(problems[:3]))
        attachment_refs = attachment_service.selection_refs(
            request.session_id, request.attachment_ids
        )
        if {ref["attachment_id"] for ref in attachment_refs} != set(selected_ids):
            raise ValueError("附件状态已变化，请重新选择")
    web_context = request.web_context
    web_context_run_id = request.web_context_run_id
    research_sources: dict[str, Any] | None = None
    answer_validation: dict[str, Any] | None = None
    saved_research = None
    if web_context_run_id:
        if research_service is None:
            raise ValueError("ResearchRun validation service is required")
        if request.answer_only and request.continuation_of_turn_id and not web_context.strip():
            from src.application.research_continuity import saved_answer_trace

            run = research_service.latest_owned_by_turn(request.continuation_of_turn_id)
            if run is None or run.id != web_context_run_id:
                raise ValueError("未找到原问题最新的研究资料")
            if (
                request.partial_reply or request.attachment_ids or request.interactive_restore
                or request.interactive_repair or request.retry_of_turn_id or request.review_prompt_turn_id
            ):
                raise ValueError("恢复回答时不能添加草稿、附件或修改任务")
            saved_research = saved_answer_trace(
                run, question=request.user_input, thread_id=request.session_id,
                turn_id=request.continuation_of_turn_id,
            )
        else:
            run = research_service.get(web_context_run_id)
            if run.status not in {"completed", "partial"} or not run.source_block.strip():
                raise ValueError(f"ResearchRun is not usable as chat evidence: {run.id}")
            if web_context.strip() != run.source_block.strip():
                raise ValueError(f"ResearchRun source block does not match: {run.id}")
            web_context = run.source_block
            web_context_run_id = run.id
            research_sources = research_sources_snapshot(run)
            # An empty server-side claim plan still gates publication.
            if research_run_provenance(run):
                answer_validation = {
                    "evidence_rows": research_binding_rows(run),
                    "allowed_attempts": 1,
                }
    answer_only = bool(request.answer_only)
    if answer_only and not web_context_run_id:
        raise ValueError("answer_only requires web_context_run_id")
    return PolicyChatCommand(
        user_input=request.user_input,
        review_prompt_turn_id=request.review_prompt_turn_id,
        selected_role=request.selected_role,
        selected_mode=request.selected_mode,
        selected_model=request.selected_model,
        relationship_mode=request.relationship_mode,
        scene=request.scene,
        conversation_instruction=request.conversation_instruction,
        performance_mode=request.performance_mode,
        selected_skill_ids=request.selected_skill_ids,
        context_mode=request.context_mode,
        previous_mode=request.previous_mode,
        chat_history=[message.model_dump() for message in request.chat_history],
        keep_current_role=request.keep_current_role,
        thread_id=request.session_id,
        rag_enabled=request.rag_enabled,
        rag_top_k=request.rag_top_k,
        rag_search_top_k=request.rag_search_top_k,
        rag_chat_top_k=request.rag_chat_top_k,
        rag_retrieval_mode=request.rag_retrieval_mode,
        rag_min_score=request.rag_min_score,
        web_context=web_context,
        web_context_run_id=web_context_run_id,
        answer_only=answer_only,
        saved_research=saved_research,
        web_policy=request.web_policy,
        web_consent=request.web_consent,
        memory_consent=request.memory_consent,
        cloud_context_policy=request.cloud_context_policy,
        task_intent=request.task_intent,
        research_sources=research_sources,
        answer_validation=answer_validation,
        continuation_of_turn_id=request.continuation_of_turn_id,
        retry_of_turn_id=request.retry_of_turn_id,
        partial_reply=request.partial_reply,
        turn_id=request.turn_id,
        operation_id=request.operation_id,
        attachment_refs=attachment_refs,
        interactive_repair=(
            request.interactive_repair.model_dump()
            if request.interactive_repair
            else None
        ),
        interactive_restore=(
            request.interactive_restore.model_dump()
            if request.interactive_restore
            else None
        ),
    )
