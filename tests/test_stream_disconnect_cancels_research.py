"""A client disconnect during preparation must cancel the research run.

The acceptance harness times out after 300 s; a test timeout must also stop the
backend's later paid work, not merely stop waiting for the SSE body.  These
tests pin that behaviour (and the exact boundary) with the real endpoint.
"""

from __future__ import annotations

import asyncio
from threading import Event
import time

import pytest

from src.api.models.chat import ChatRequest
from src.api.routes.chat_routes import chat_stream_endpoint
from src.application.chat_service import ChatDependencies, ChatService
from src.context_builder import build_messages
from src.domain.runtime_entities import WebLookupRun
from src.mode_manager import RuntimeModes
from src.performance_budget import chat_max_tokens
from src.router import route_request
from src.tools.web_agent import WebToolTrace


class FakeRagResult:
    context = ""

    def to_dict(self):
        return {"status": "skipped", "context": "", "result_count": 0}


class DisconnectRequest:
    async def is_disconnected(self) -> bool:
        return True


class ConnectedRequest:
    async def is_disconnected(self) -> bool:
        return False


def _service(runtime_test_context) -> ChatService:
    def slow_resolve(*_args, **_kwargs):
        # Preparation outlives several 50 ms disconnect polls.
        time.sleep(0.4)
        return WebToolTrace(enabled=False)

    return runtime_test_context.override_chat(
        ChatDependencies(
            load_runtime_modes=lambda: RuntimeModes(performance_mode="fast"),
            read_memory_bundle=lambda context_mode: {},
            build_role_prompt=lambda role, **kwargs: f"role prompt for {role}",
            route_request=route_request,
            retrieve_local_knowledge=lambda *args, **kwargs: FakeRagResult(),
            build_messages=build_messages,
            chat=lambda *args, **kwargs: "unused",
            stream_chat=lambda *args, **kwargs: iter(()),
            async_stream_chat=lambda *args, **kwargs: _empty(),
            chat_max_tokens=chat_max_tokens,
            resolve_web_tools=slow_resolve,
        )
    )


async def _empty():
    if False:  # pragma: no cover - an empty async generator
        yield ""


class CancelRecordingResearchService:
    def __init__(self) -> None:
        self.cancelled: list[tuple[str, float]] = []

    def cancel_owned_by_turn(self, turn_id: str, *, wait_seconds: float = 0.0):
        self.cancelled.append((turn_id, wait_seconds))
        return None

    def latest_owned_by_turn(self, turn_id: str, *, observed=None):
        return None


async def _consume(service, research_service, request, session_id, turn_id, *, question="question", opt_in=False):
    response = await chat_stream_endpoint(
        ChatRequest(user_input=question, session_id=session_id, turn_id=turn_id, finish_on_disconnect=opt_in),
        request,
        service,
        research_service,
        None,
    )
    chunks: list[str] = []
    async for chunk in response.body_iterator:
        chunks.append(chunk.decode() if isinstance(chunk, bytes) else chunk)
    return "".join(chunks)


@pytest.mark.parametrize("question,opt_in", [
    ("question", False),
    ("question", True),
    ("请深度研究：OMEGA", False),
])
def test_disconnect_during_preparation_cancels_the_owned_research_run(runtime_test_context, question, opt_in):
    research = CancelRecordingResearchService()
    service = _service(runtime_test_context)

    body = asyncio.run(
        _consume(service, research, DisconnectRequest(), "dc-session", "turn-dc-1",
                 question=question, opt_in=opt_in)
    )

    # The run behind this turn is cancelled *before* waiting for preparation.
    assert research.cancelled and research.cancelled[0][0] == "turn-dc-1"
    assert "event: done" not in body


def test_connected_client_never_triggers_the_cancel_path(runtime_test_context):
    research = CancelRecordingResearchService()
    service = _service(runtime_test_context)

    asyncio.run(_consume(service, research, ConnectedRequest(), "keep-session", "turn-keep-1"))

    assert research.cancelled == []

def test_cancelled_stream_during_preparation_releases_session(runtime_test_context):
    async def scenario():
        service = _service(runtime_test_context)
        research = CancelRecordingResearchService()
        started = asyncio.Event()

        class Request(ConnectedRequest):
            async def is_disconnected(self):
                started.set()
                return False

        task = asyncio.create_task(_consume(service, research, Request(), "gone", "turn-gone"))
        await asyncio.wait_for(started.wait(), timeout=2)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        for _ in range(100):
            turn = service.repository.get_chat_turn("turn-gone")
            if turn and turn.status == "interrupted":
                break
            await asyncio.sleep(0.02)
        assert turn and turn.status == "interrupted"
        assert service.repository.get_chat_thread("gone").active_operation_id is None
        assert research.cancelled == [("turn-gone", 0.0)]

    asyncio.run(scenario())


def test_idle_preparation_reduces_reads_and_flushes_final_checkpoint(runtime_test_context, monkeypatch):
    service = _service(runtime_test_context)
    start_turn = service.start_turn
    release, finished = Event(), Event()
    checks, reads = [], []

    def gated_start(command):
        prepared = start_turn(command)
        assert release.wait(timeout=5)
        finished.set()
        return prepared

    class Request(ConnectedRequest):
        async def is_disconnected(self):
            checks.append(True)
            if len(checks) == 9:
                release.set()
            return False

    class Research(CancelRecordingResearchService):
        def latest_owned_by_turn(self, turn_id, *, observed=None):
            reads.append((turn_id, observed))
            version = 2 if finished.is_set() else 1
            if observed == ("research", version):
                return None
            return WebLookupRun(id="research", version=version, status="completed" if version == 2 else "running")

    monkeypatch.setattr(service, "start_turn", gated_start)
    body = asyncio.run(_consume(service, Research(), Request(), "thread-flush", "turn-flush"))
    assert len(reads) < len(checks)
    assert reads[0] == ("turn-flush", None)
    assert ("turn-flush", ("research", 1)) in reads[1:]
    assert all(turn_id == "turn-flush" for turn_id, _ in reads)
    assert body.count("event: research") == 2
    assert '"version": 2' in body
