"""Durable, recoverable ResearchRun HTTP API."""

from __future__ import annotations

import asyncio
from dataclasses import asdict
import json
from typing import Annotated, AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response, StreamingResponse

from src.api.models.news import (
    ResearchQueueRequest,
    ResearchQueueCompleteRequest,
    ResearchFollowUpCandidateResponse,
    ResearchRunCreateRequest,
    ResearchSteerRequest,
    WebLookupRunListResponse,
    WebLookupRunResponse,
)
from src.application.runtime_repository import (
    get_chat_service,
    get_web_lookup_service,
)
from src.application.chat_service import ChatService
from src.web.research.read_preview import unverified_read_previews
from src.application.web_lookup_service import WebLookupService
from src.domain.runtime_entities import WebLookupRun

router = APIRouter(tags=["web-lookup"])
WebLookupServiceDependency = Annotated[
    WebLookupService,
    Depends(get_web_lookup_service),
]
ChatServiceDependency = Annotated[ChatService, Depends(get_chat_service)]

# The stage feed reads what the run already persisted; it never advances or
# mutates the run. A reconnect costs no research and starts no send.
TERMINAL_RUN_STATUSES = frozenset(
    {"completed", "partial", "failed", "cancelled"}
)
STEP_POLL_SECONDS = 0.05
STEP_IDLE_TIMEOUT_SECONDS = 300.0
STEP_HEARTBEAT_SECONDS = 10.0


def _responses(
    service: WebLookupService, runs: list[WebLookupRun], *, can_resume: bool = False,
) -> list[WebLookupRunResponse]:
    responses = [
        WebLookupRunResponse(
            **asdict(run),
            can_resume=can_resume,
            unverified_read_excerpts=unverified_read_previews(run.selected_sources),
        )
        for run in runs
    ]
    # Resolve a whole page together, on response copies only. The research
    # worker and the live step feed continue to read the original checkpoint.
    queue = [
        (item.owner_thread_id, entry)
        for item in responses if item.owner_thread_id
        for entry in item.research_context.get("conversation_queue", [])
        if isinstance(entry, dict)
    ]
    if queue:
        service.repository.project_followups(queue)
    return responses


def _response(service: WebLookupService, run: WebLookupRun, *, can_resume: bool = False) -> WebLookupRunResponse:
    return _responses(service, [run], can_resume=can_resume)[0]


def _not_found_or_conflict(exc: ValueError) -> HTTPException:
    message = str(exc)
    status = 404 if "not found" in message.lower() else 409
    return HTTPException(status_code=status, detail=message)


@router.post("/research-runs", response_model=WebLookupRunResponse)
def create_research_run(
    request: ResearchRunCreateRequest,
    service: WebLookupServiceDependency,
) -> WebLookupRunResponse:
    try:
        return _response(
            service, service.create(
                request.query,
                max_items=request.max_items,
                owner_thread_id=request.owner_thread_id,
                parent_run_id=request.parent_run_id,
                create_request_id=request.create_request_id,
                suggestion_status=request.suggestion_status,
            )
        )
    except ValueError as exc:
        if request.parent_run_id:
            raise _not_found_or_conflict(exc) from exc
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get(
    "/sessions/{thread_id}/research-runs/follow-up-candidate",
    response_model=ResearchFollowUpCandidateResponse,
)
def get_research_follow_up_candidate(
    thread_id: str,
    query: str,
    service: WebLookupServiceDependency,
) -> ResearchFollowUpCandidateResponse:
    try:
        return ResearchFollowUpCandidateResponse(
            **service.follow_up_candidate(thread_id=thread_id, query=query)
        )
    except ValueError as exc:
        raise _not_found_or_conflict(exc) from exc


@router.get("/research-runs", response_model=WebLookupRunListResponse)
def list_research_runs(
    service: WebLookupServiceDependency,
    limit: int = 20,
) -> WebLookupRunListResponse:
    return WebLookupRunListResponse(
        runs=_responses(service, service.list(limit=limit))
    )


@router.get("/sessions/{thread_id}/research-queue")
def pending_research_followups(thread_id: str, service: WebLookupServiceDependency) -> dict:
    from src.api.routes.chat_routes import _research_progress

    progress = []
    for run in service.repository.list_by_owner_thread(thread_id, limit=100, include_lineage=False):
        owner = run.research_context.get("owner") or {}
        turn_id = owner.get("turn_id") if isinstance(owner, dict) else None
        if turn_id:
            progress.append({**_research_progress(run), "turn_id": turn_id})
    return {"messages": service.repository.pending_followups(thread_id), "progress": progress}


@router.post(
    "/research-runs/owners/turns/{turn_id}/cancel",
    response_model=WebLookupRunListResponse,
)
def cancel_research_runs_for_turn(
    turn_id: str,
    service: WebLookupServiceDependency,
) -> WebLookupRunListResponse:
    try:
        return WebLookupRunListResponse(
            runs=_responses(service, service.cancel_owned_by_turn(turn_id, wait_seconds=5.0))
        )
    except ValueError as exc:
        raise _not_found_or_conflict(exc) from exc


@router.get(
    "/research-runs/{run_id}", response_model=WebLookupRunResponse,
    responses={204: {"description": "Active operation unchanged since observed_version"}},
)
def get_research_run(
    run_id: str,
    service: WebLookupServiceDependency,
    observed_version: int | None = None,
) -> WebLookupRunResponse | Response:
    try:
        if observed_version is not None and service.repository.unchanged_active_run(run_id, observed_version):
            return Response(status_code=204, headers={"Cache-Control": "no-store"})
        run = service.get(run_id)
        # Only an explicit resume can acquire the lease. A reconnect just reads it.
        can_resume = run.research_context.get("run_kind") == "autonomous_research" and (
            run.status == "pending"
            or (run.status == "running" and service.repository.operation_is_stale(run))
        )
        return _response(service, run, can_resume=can_resume)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def _run_steps(steps: list[dict]) -> list[tuple[int, dict]]:
    indexed: list[tuple[int, dict]] = []
    for position, step in enumerate(steps):
        if not isinstance(step, dict):
            continue
        try:
            seq = int(step.get("seq") or 0)
        except (TypeError, ValueError):
            seq = 0
        indexed.append((seq or position + 1, step))
    return indexed


@router.get("/research-runs/{run_id}/events")
async def stream_research_run_events(
    run_id: str,
    request: Request,
    service: WebLookupServiceDependency,
    after: int = Query(default=0, ge=0),
):
    """Follow one run's durable stage log, read-only.

    ``id`` on each frame is the step sequence. A client that reconnects sends
    that id back as ``Last-Event-ID`` and receives only later steps: the
    database is the cursor authority, so a dropped connection neither replays
    research nor starts a new send.
    """

    first = await asyncio.to_thread(service.repository.step_log, run_id)
    if first is None:
        raise HTTPException(status_code=404, detail=f"WebLookupRun not found: {run_id}")
    header_cursor = request.headers.get("last-event-id", "").strip()

    async def frames() -> AsyncIterator[str]:
        cursor = int(header_cursor) if header_cursor.isdigit() else after
        idle = since_heartbeat = 0.0
        ticks = 1
        snapshot: tuple[str, int, list[dict]] | None = first

        def idle_frame(status: str) -> str:
            return (
                "event: research_idle\ndata: "
                + json.dumps({"run_id": run_id, "status": status}, ensure_ascii=False)
                + "\n\n"
            )

        while snapshot is not None:
            status, version, steps = snapshot
            wrote = False
            for seq, step in _run_steps(steps):
                if seq <= cursor:
                    continue
                cursor = seq
                payload = {
                    "run_id": run_id,
                    "seq": seq,
                    "kind": str(step.get("kind") or ""),
                    "text": str(step.get("text") or ""),
                    "at": str(step.get("at") or ""),
                }
                yield (
                    f"id: {seq}\nevent: research_step\ndata: "
                    f"{json.dumps(payload, ensure_ascii=False)}\n\n"
                )
                wrote = True
                idle = 0.0
                since_heartbeat = 0.0
            if status in TERMINAL_RUN_STATUSES or idle >= STEP_IDLE_TIMEOUT_SECONDS:
                yield idle_frame(status)
                return
            # Back off database reads only. Disconnect, heartbeat and idle
            # checks keep their original cadence even on a quiet stream.
            ticks = 1 if wrote else min(ticks * 2, 8)
            for _ in range(ticks):
                if await request.is_disconnected():
                    return
                since_heartbeat += STEP_POLL_SECONDS
                if since_heartbeat >= STEP_HEARTBEAT_SECONDS:
                    yield "event: heartbeat\ndata: {}\n\n"
                    since_heartbeat = 0.0
                idle += STEP_POLL_SECONDS
                if idle >= STEP_IDLE_TIMEOUT_SECONDS:
                    # Check once at the deadline before declaring the stream idle.
                    break
                await asyncio.sleep(STEP_POLL_SECONDS)
            snapshot = await asyncio.to_thread(service.repository.step_log, run_id, version)
        yield idle_frame("unknown")

    return StreamingResponse(
        frames(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _retry_or_resume_autonomous(
    run_id: str,
    service: WebLookupService,
    chat_service: ChatService | None,
) -> WebLookupRunResponse:
    """Only an autonomous run can be resumed; its old executors are gone."""

    run = service.get(run_id)
    context = getattr(run, "research_context", None)
    kind = str(context.get("run_kind") or "") if isinstance(context, dict) else ""
    if kind == "autonomous_research" and chat_service is not None:
        chat_service.resume_research_run(run)
        return _response(service, service.get(run_id))
    raise ValueError(
        "旧研究任务不能续跑：请新建研究，或在聊天中用“继续研究”继承已读资料。"
    )


@router.post("/research-runs/{run_id}/retry", response_model=WebLookupRunResponse)
def retry_research_run(
    run_id: str,
    service: WebLookupServiceDependency,
    chat_service: ChatServiceDependency,
) -> WebLookupRunResponse:
    try:
        return _retry_or_resume_autonomous(run_id, service, chat_service)
    except ValueError as exc:
        raise _not_found_or_conflict(exc) from exc


@router.post("/research-runs/{run_id}/resume", response_model=WebLookupRunResponse)
def resume_research_run(
    run_id: str,
    service: WebLookupServiceDependency,
    chat_service: ChatServiceDependency,
) -> WebLookupRunResponse:
    try:
        return _retry_or_resume_autonomous(run_id, service, chat_service)
    except ValueError as exc:
        raise _not_found_or_conflict(exc) from exc


@router.post("/research-runs/{run_id}/cancel", response_model=WebLookupRunResponse)
def cancel_research_run(
    run_id: str,
    service: WebLookupServiceDependency,
    operation_id: str | None = None,
) -> WebLookupRunResponse:
    try:
        return _response(service, service.cancel(run_id, operation_id=operation_id) if operation_id else service.cancel(run_id))
    except ValueError as exc:
        raise _not_found_or_conflict(exc) from exc


@router.post("/research-runs/{run_id}/steer", response_model=WebLookupRunResponse)
def steer_research_run(
    run_id: str,
    request: ResearchSteerRequest,
    service: WebLookupServiceDependency,
) -> WebLookupRunResponse:
    """G18 decision 12: inject mid-run steering into an active deep-research run."""
    try:
        attachment_refs: list[dict] = []
        attachment_material: list[dict] = []
        if request.attachment_ids:
            run = service.get(run_id)
            from src.application.runtime_repository import get_session_attachment_service

            attachment_service = get_session_attachment_service()
            thread_id = run.owner_thread_id or ""
            selected_ids, problems = attachment_service.validate_selection(thread_id, request.attachment_ids)
            if problems:
                raise ValueError("附件不可用：" + "、".join(problems[:3]))
            attachment_refs = attachment_service.selection_refs(thread_id, request.attachment_ids)
            if {ref["attachment_id"] for ref in attachment_refs} != set(selected_ids):
                raise ValueError("附件状态已变化，请重新选择")
            attachment_material = attachment_service.attachment_material(thread_id, request.attachment_ids)
            if {item["attachment_id"] for item in attachment_material} != set(selected_ids):
                raise ValueError("附件正文已失效，请重新选择")
        return _response(service, service.steer(
            run_id,
            operation_id=request.operation_id,
            content=request.content,
            request_id=request.request_id,
            attachment_refs=attachment_refs,
            attachment_material=attachment_material,
        ))
    except ValueError as exc:
        raise _not_found_or_conflict(exc) from exc


@router.post("/research-runs/{run_id}/queue", response_model=WebLookupRunResponse)
def queue_research_followup(run_id: str, request: ResearchQueueRequest, service: WebLookupServiceDependency) -> WebLookupRunResponse:
    try:
        attachment_refs: list[dict] = []
        if request.attachment_ids:
            from src.application.runtime_repository import get_session_attachment_service

            run = service.get(run_id)
            attachment_service = get_session_attachment_service()
            thread_id = run.owner_thread_id or ""
            selected_ids, problems = attachment_service.validate_selection(thread_id, request.attachment_ids)
            if problems:
                raise ValueError("附件不可用：" + "、".join(problems[:3]))
            attachment_refs = sorted(
                attachment_service.selection_refs(thread_id, request.attachment_ids),
                key=lambda item: item["attachment_id"],
            )
            if {ref["attachment_id"] for ref in attachment_refs} != set(selected_ids):
                raise ValueError("附件状态已变化，请重新选择")
        return _response(service, service.repository.queue_followup(
            run_id, content=request.content, request_id=request.request_id,
            operation_id=request.operation_id,
            attachment_refs=attachment_refs,
        ))
    except ValueError as exc:
        raise _not_found_or_conflict(exc) from exc


@router.post("/research-runs/{run_id}/queue/{request_id}/complete", response_model=WebLookupRunResponse)
def complete_research_followup(run_id: str, request_id: str, request: ResearchQueueCompleteRequest, service: WebLookupServiceDependency) -> WebLookupRunResponse:
    try:
        return _response(service, service.repository.complete_followup(run_id, request_id=request_id, turn_id=request.turn_id))
    except ValueError as exc:
        raise _not_found_or_conflict(exc) from exc
