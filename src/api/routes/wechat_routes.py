"""Group chat endpoints backed by GroupChatService and SQLite."""

from __future__ import annotations

import asyncio
from contextlib import suppress
from threading import Event
import time
from typing import Annotated, AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from src.api.models.wechat import (
    WechatMessageRequest,
    WechatMessageResponse,
    WechatOpeningRequest,
    WechatSearchRequest,
    WechatSearchResponse,
    WechatStateResponse,
)
from src.application.group_chat_service import GroupChatService
from src.application.helpers import (
    request_model_profile,
    request_performance_mode,
    runtime_modes_for_request,
    sse_event,
    validate_choice,
)
from src.application.runtime_repository import get_group_service
from src.constants import ATMOS_OPTIONS, MODEL_OPTIONS, ROLE_OPTIONS

router = APIRouter(tags=["wechat"])
GroupServiceDependency = Annotated[GroupChatService, Depends(get_group_service)]


class _ClientDisconnected(Exception):
    pass


@router.get("/wechat", response_model=WechatStateResponse)
def get_wechat_state(
    service: GroupServiceDependency,
    group_thread_id: str | None = None,
) -> WechatStateResponse:
    try:
        return WechatStateResponse(**service.get_state(group_thread_id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/wechat/threads", response_model=WechatStateResponse)
@router.post("/wechat/reset", response_model=WechatStateResponse, deprecated=True)
def reset_wechat_state_endpoint(
    service: GroupServiceDependency,
    group_thread_id: str | None = None,
) -> WechatStateResponse:
    try:
        created = service.reset(group_thread_id)
        return WechatStateResponse(**service.get_state(created.id))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.patch("/wechat/threads/{group_thread_id}", response_model=WechatStateResponse)
def mark_wechat_thread_read_endpoint(
    group_thread_id: str,
    service: GroupServiceDependency,
) -> WechatStateResponse:
    try:
        thread = service.mark_read(group_thread_id)
        return WechatStateResponse(**service.get_state(thread.id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/wechat/mark-read", response_model=WechatStateResponse, deprecated=True)
def mark_wechat_read_endpoint(
    service: GroupServiceDependency,
    group_thread_id: str | None = None,
    session_id: str | None = None,
) -> WechatStateResponse:
    target = group_thread_id or session_id
    try:
        thread = service.mark_read(target)
        return WechatStateResponse(**service.get_state(thread.id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/wechat/opening", response_model=WechatStateResponse)
def create_wechat_opening(
    request: WechatOpeningRequest,
    service: GroupServiceDependency,
) -> WechatStateResponse:
    validate_choice(request.selected_role, ROLE_OPTIONS, "selected_role")
    validate_choice(request.selected_model, MODEL_OPTIONS, "selected_model")
    validate_choice(request.relationship_mode, ATMOS_OPTIONS, "relationship_mode")
    try:
        thread = service.create_opening(
            thread_id=request.group_thread_id,
            # The group still has its four original speakers.
            role_hint="auto" if request.selected_role == "dafeiyu" else request.selected_role,
            relationship_mode=request.relationship_mode,
            performance_mode=request_performance_mode(request.performance_mode),
            selected_model=request.selected_model,
        )
        return WechatStateResponse(**service.get_state(thread.id))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/wechat/message", response_model=WechatMessageResponse)
def send_wechat_message(
    request: WechatMessageRequest,
    service: GroupServiceDependency,
) -> WechatMessageResponse:
    prepared = _prepare(request, service)
    reply = service.generate(prepared)
    state = service.get_state(prepared.thread.id)
    stored = service.repository.get_message(prepared.message.id)
    return WechatMessageResponse(
        reply=reply,
        content=state["content"],
        messages=state.get("messages", []),
        reasoning=stored.reasoning if stored is not None else "",
        reasoning_ms=stored.reasoning_ms if stored is not None else 0,
        state=state["state"],
        session_id=prepared.thread.id,
        group_thread_id=prepared.thread.id,
        rag=prepared.rag,
        message_count=state["message_count"],
        unread_count=state["unread_count"],
        has_unread=state["has_unread"],
    )


@router.post("/wechat/message/stream")
async def send_wechat_message_stream(
    request: WechatMessageRequest,
    http_request: Request,
    service: GroupServiceDependency,
) -> StreamingResponse:
    prepared = _prepare(request, service)

    async def events() -> AsyncIterator[str]:
        reply_parts: list[str] = []
        reasoning_parts: list[str] = []
        reasoning_started_at: float | None = None
        reasoning_ms = 0
        cancel_event = Event()
        reasoning_queue: asyncio.Queue[str] = asyncio.Queue()
        stream = service.stream_async(
            prepared,
            cancel_event=cancel_event,
            on_reasoning=reasoning_queue.put_nowait,
        )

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
                service.interrupt(
                    prepared, partial, reasoning=text, reasoning_ms=duration
                )
            else:
                service.interrupt(prepared, partial)

        def settle_failed(error: str) -> None:
            text, duration = reasoning_snapshot()
            if text:
                service.fail(
                    prepared, error, reasoning=text, reasoning_ms=duration
                )
            else:
                service.fail(prepared, error)

        try:
            yield sse_event(
                "session",
                {
                    "group_thread_id": prepared.thread.id,
                    "message_id": prepared.message.id,
                    "operation_id": prepared.operation_id,
                },
            )
            yield sse_event("rag", prepared.rag)
            async for kind, payload in _stream_events_until_disconnected(
                stream,
                http_request,
                reasoning_queue=reasoning_queue,
            ):
                if kind == "reasoning":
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
                yield sse_event("token", {"text": payload})
            reasoning_text, reasoning_duration = reasoning_snapshot()
            reply = service.complete(
                prepared,
                "".join(reply_parts),
                reasoning=reasoning_text,
                reasoning_ms=reasoning_duration,
            )
            state = service.get_state(prepared.thread.id)
            yield sse_event(
                "done",
                {
                    "reply": reply,
                    "content": state["content"],
                    "messages": state.get("messages", []),
                    "reasoning": reasoning_text,
                    "reasoning_ms": reasoning_duration,
                    "state": state["state"],
                    "session_id": prepared.thread.id,
                    "group_thread_id": prepared.thread.id,
                    "rag": prepared.rag,
                    "message_count": state["message_count"],
                    "unread_count": state["unread_count"],
                    "has_unread": state["has_unread"],
                },
            )
        except _ClientDisconnected:
            cancel_event.set()
            with suppress(ValueError):
                settle_interrupted("".join(reply_parts))
            return
        except asyncio.CancelledError:
            cancel_event.set()
            with suppress(ValueError):
                settle_interrupted("".join(reply_parts))
            raise
        except Exception as exc:
            with suppress(ValueError):
                if reply_parts or reasoning_parts:
                    settle_interrupted("".join(reply_parts))
                else:
                    settle_failed(str(exc))
            yield sse_event(
                "error", {"message": str(exc), "error_type": type(exc).__name__}
            )
        finally:
            cancel_event.set()
            with suppress(RuntimeError):
                await stream.aclose()
            current = service.repository.get_message(prepared.message.id)
            if current is not None and current.status == "streaming":
                with suppress(ValueError):
                    settle_interrupted("".join(reply_parts))

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _stream_events_until_disconnected(
    stream: AsyncIterator[str],
    request: Request,
    *,
    reasoning_queue: asyncio.Queue[str] | None = None,
    poll_interval: float = 0.05,
) -> AsyncIterator[tuple[str, str]]:
    """Poll disconnect state even while a synchronous provider awaits its first token."""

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
            _next_wechat_stream_token(stream)
        )
        try:
            while not next_token.done():
                done, _ = await asyncio.wait({next_token}, timeout=poll_interval)
                if done:
                    break
                for text in pending_reasoning():
                    yield ("reasoning", text)
                if await request.is_disconnected():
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


async def _next_wechat_stream_token(stream: AsyncIterator[str]) -> str:
    return await anext(stream)


def _search_wechat(
    service: GroupChatService,
    *,
    keyword: str,
    max_results: int,
    group_thread_id: str | None,
) -> WechatSearchResponse:
    try:
        results = service.search(group_thread_id, keyword, max_results)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return WechatSearchResponse(keyword=keyword, results=results)


@router.get("/wechat/messages", response_model=WechatSearchResponse)
def list_wechat_messages_endpoint(
    service: GroupServiceDependency,
    keyword: str = Query(min_length=1),
    max_results: int = Query(default=10, ge=1, le=50),
    group_thread_id: str | None = None,
) -> WechatSearchResponse:
    return _search_wechat(
        service,
        keyword=keyword,
        max_results=max_results,
        group_thread_id=group_thread_id,
    )


@router.post("/wechat/search", response_model=WechatSearchResponse, deprecated=True)
def search_wechat_endpoint(
    request: WechatSearchRequest,
    service: GroupServiceDependency,
) -> WechatSearchResponse:
    return _search_wechat(
        service,
        keyword=request.keyword,
        max_results=request.max_results,
        group_thread_id=request.group_thread_id,
    )


def _prepare(request: WechatMessageRequest, service: GroupChatService):
    validate_choice(request.selected_model, MODEL_OPTIONS, "selected_model")
    validate_choice(request.relationship_mode, ATMOS_OPTIONS, "relationship_mode")
    runtime_modes = runtime_modes_for_request(request.performance_mode)
    model_profile = request_model_profile(
        request.selected_model, runtime_modes.performance_mode
    )
    try:
        return service.prepare_message(
            request.message,
            thread_id=request.group_thread_id or request.session_id,
            model_profile=model_profile,
            relationship_mode=request.relationship_mode,
            performance_mode=runtime_modes.performance_mode,
            rag_enabled=request.rag_enabled,
            rag_top_k=request.rag_chat_top_k or request.rag_top_k,
            rag_retrieval_mode=request.rag_retrieval_mode,
            rag_min_score=request.rag_min_score,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
