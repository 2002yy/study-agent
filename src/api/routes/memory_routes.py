"""Durable memory-run preview and commit endpoints."""

from __future__ import annotations

from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response

from src.api.errors import bad_request, conflict, forbidden, unavailable
from src.api.models.common import MemoryAvailabilityResponse
from src.api.models.memory import (
    PersonalNote, PersonalNoteChange, PersonalNotes,
    MemoryRunCreateRequest,
    MemoryStatusResponse,
    MemoryRunListResponse,
    MemoryRunResponse,
)
from src.application.memory_service import MemoryService
from src.application.runtime_repository import get_memory_service
from src.mode_manager import is_memory_write_allowed, load_runtime_modes
from src.memory import read_memory_file
from src.application.helpers import (
    extract_latest_section,
    memory_file_row,
)

router = APIRouter(tags=["memory"])
MemoryServiceDependency = Annotated[MemoryService, Depends(get_memory_service)]


def _run_response(run) -> MemoryRunResponse:
    return MemoryRunResponse(**asdict(run))


@router.get("/memory", response_model=MemoryStatusResponse)
def get_memory_status(context_mode: str | None = None) -> MemoryStatusResponse:
    from src.memory import CONTEXT_FILE_GROUPS

    modes = load_runtime_modes()
    from src.application.helpers import resolve_context_mode

    if context_mode and context_mode not in CONTEXT_FILE_GROUPS:
        raise HTTPException(status_code=400, detail=f"Invalid context_mode: {context_mode}")
    resolved_context_mode = resolve_context_mode(context_mode, modes.context_mode)
    if resolved_context_mode not in CONTEXT_FILE_GROUPS:
        raise HTTPException(status_code=400, detail=f"Invalid context_mode: {resolved_context_mode}")
    writable = is_memory_write_allowed(modes)
    file_names = list(dict.fromkeys(CONTEXT_FILE_GROUPS["archive"]))
    files = [memory_file_row(name) for name in file_names]
    return MemoryStatusResponse(
        writable=writable,
        memory_mode=modes.memory_mode,
        safe_mode=modes.safe_mode,
        reason=modes.profile.memory_write_reason,
        context_mode=resolved_context_mode,
        groups=CONTEXT_FILE_GROUPS,
        files=files,
        latest_section=extract_latest_section(read_memory_file("current_focus.md")),
        latest_updated_at="",
    )


@router.post("/memory-runs", response_model=MemoryRunResponse)
def create_memory_run(
    request: MemoryRunCreateRequest,
    service: MemoryServiceDependency,
) -> MemoryRunResponse:
    try:
        return _run_response(
            service.create([update.model_dump() for update in request.updates])
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/memory-runs", response_model=MemoryRunListResponse)
def list_memory_runs(
    service: MemoryServiceDependency,
    limit: int = 20,
) -> MemoryRunListResponse:
    return MemoryRunListResponse(
        runs=[_run_response(run) for run in service.list(limit=limit)]
    )


@router.get("/memory-runs/{run_id}", response_model=MemoryRunResponse)
def get_memory_run(
    run_id: str,
    service: MemoryServiceDependency,
) -> MemoryRunResponse:
    try:
        return _run_response(service.get(run_id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/memory-runs/{run_id}/commit", response_model=MemoryRunResponse)
def commit_memory_run(
    run_id: str,
    service: MemoryServiceDependency,
) -> MemoryRunResponse:
    try:
        return _run_response(service.commit(run_id))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/memory/availability", response_model=MemoryAvailabilityResponse)
def memory_availability(response: Response, context_mode: str | None = None) -> MemoryAvailabilityResponse:
    """Only check file metadata before consent. Never fetch note text for this prompt."""
    from src import memory
    from src.application.helpers import resolve_context_mode
    from src.personal_memory import note_path

    response.headers["Cache-Control"] = "no-store"
    scope = resolve_context_mode(context_mode, load_runtime_modes().context_mode)
    files = [memory.MEMORY_DIR / name for name in memory.CONTEXT_FILE_GROUPS.get(scope, [])]
    if scope in {"light", "deep", "archive"}:
        files.append(note_path())
    available = any(not path.is_symlink() and path.is_file() and path.stat().st_size > 0 for path in files)
    return MemoryAvailabilityResponse(available=available)


@router.get("/memory/personal", response_model=PersonalNotes)
def personal_notes(response: Response) -> PersonalNotes:
    from src.application.helpers import load_frontend_settings
    from src.personal_memory import read_notes

    response.headers["Cache-Control"] = "no-store"
    try:
        revision, notes = read_notes()
    except (ValueError, OSError) as exc:
        raise conflict("无法读取共同记忆，原文件已保留。") from exc
    modes = load_runtime_modes()
    return PersonalNotes(
        association_enabled=load_frontend_settings().get("memory_association") is True,
        preview_only=modes.memory_mode == "preview" and not modes.safe_mode,
        revision=revision, writable=is_memory_write_allowed(modes),
        notes=[PersonalNote(topic=k, text=v) for k, v in notes.items()],
    )


@router.patch("/memory/personal", response_model=PersonalNotes)
@router.post("/memory/personal", response_model=PersonalNotes, deprecated=True)
def update_personal_note(
    change: PersonalNoteChange, response: Response, service: MemoryServiceDependency,
) -> PersonalNotes:
    from src.memory_writer import change_personal_note

    note = change.replacement
    try:
        # Reuse the workspace's existing writer lock. No new tables or session fields.
        with service.repository.database.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            change_personal_note(
                change.revision, change.original, (note.topic, note.text) if note else None,
            )
            return personal_notes(response)
    except PermissionError as exc:
        raise forbidden("当前记忆只读。") from exc
    except FileExistsError as exc:
        raise conflict("记忆已变化，请重新打开。") from exc
    except ValueError as exc:
        raise bad_request("请检查话题、内容及重复项。") from exc
    except OSError as exc:
        raise unavailable("未能写入共同记忆。") from exc
