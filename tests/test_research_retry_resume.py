"""Retry/continue an autonomous run on its own identity, not a forked one."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.routes.web_lookup_routes import router
from src.application.chat_service import ChatDependencies, ChatService
from src.application.runtime_repository import get_chat_service, get_web_lookup_service
from src.domain.runtime_entities import WebLookupRun
from src.tools.persistent_web_agent import DEEP_RESEARCH_PREFIX, PersistentWebToolAgent
from tests.support.autonomous import FakeRunLoop


class _ResumableService:
    def __init__(self, run: WebLookupRun) -> None:
        self.run = run
        self.created: list[str] = []
        self.begun: list[str] = []
        self.retried: list[str] = []
        self.resumed: list[str] = []

    def get(self, run_id: str) -> WebLookupRun:
        if run_id != self.run.id:
            raise ValueError(f"unknown run {run_id}")
        return self.run

    def create(self, query: str, **_kwargs) -> WebLookupRun:
        self.created.append(query)
        return self.run

    def begin_tool_trace(self, run_id: str) -> str:
        self.begun.append(run_id)
        return "op-retry"

    def retry(self, run_id: str) -> WebLookupRun:
        self.retried.append(run_id)
        return self.run

    def resume(self, run_id: str) -> WebLookupRun:
        self.resumed.append(run_id)
        return self.run

    def record_tool_trace(self, *_args, **_kwargs) -> None:
        return None

    def tool_trace_cancel_requested(self, *_args) -> bool:
        return False

    def latest_owned_by_turn(self, _turn_id: str):
        return None


def _run(*, kind: str = "autonomous_research") -> WebLookupRun:
    return WebLookupRun(
        id="web_lookup_retry",
        query="OMEGA protocol latency comparison",
        status="failed",
        research_context={
            "run_kind": kind,
            "owner": {"turn_id": "turn-1"},
            "continuity": {"tasks": [{"id": "t1", "status": "pending"}]},
        },
        owner_thread_id="thread-1",
    )


def test_agent_resume_attaches_to_the_same_run():
    run = _run()
    service = _ResumableService(run)
    agent = PersistentWebToolAgent(
        gateway=SimpleNamespace(),
        research_service=service,
        run_loop=FakeRunLoop(),
    )

    trace = agent.resolve(
        f"{DEEP_RESEARCH_PREFIX}OMEGA protocol latency comparison",
        research_intent=True,
        deep_requested=True,
        resume_trace={"run_id": run.id, "query": run.query},
        resume_requested=True,
    )

    assert trace.run_id == run.id
    assert service.begun == [run.id]
    assert service.created == [], "a retry must not fork a second run"


def test_reconnect_observes_lease_without_resuming(runtime_test_context):
    service = runtime_test_context.web_lookup_service
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_web_lookup_service] = lambda: service
    client = TestClient(app)
    run = service.create("OMEGA", run_kind="autonomous_research")
    path = f"/research-runs/{run.id}"
    assert client.get(path).json()["can_resume"]
    operation = service.begin_tool_trace(run.id)
    live = client.get(path).json()
    assert not live["can_resume"]
    assert live["active_operation_id"] == operation
    assert service.get(run.id).version == live["version"]


def test_reconnect_cannot_resume_retired_task():
    service = _ResumableService(replace(_run(kind="deep_research"), status="pending"))
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_web_lookup_service] = lambda: service
    assert not TestClient(app).get(f"/research-runs/{service.run.id}").json()["can_resume"]


def test_resume_and_retry_refuse_a_live_owner_before_any_model_call(runtime_test_context):
    service = runtime_test_context.web_lookup_service
    loop = FakeRunLoop()
    agent = PersistentWebToolAgent(gateway=SimpleNamespace(), research_service=service, run_loop=loop)
    chat = ChatService(runtime_test_context, ChatDependencies(resolve_web_tools=agent.resolve))
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_web_lookup_service] = lambda: service
    app.dependency_overrides[get_chat_service] = lambda: chat
    client = TestClient(app)
    run = service.create("OMEGA", run_kind="autonomous_research")
    owner = service.begin_tool_trace(run.id)
    assert service.repository.renew_operation(run.id, operation_id=owner)
    for action in ("retry", "resume"):
        response = client.post(f"/research-runs/{run.id}/{action}")
        assert response.status_code == 409
        assert "无法接手" in response.json()["detail"]
    assert not loop.messages
    assert service.get(run.id).active_operation_id == owner


def test_route_retries_an_autonomous_run_through_agent_resume():
    run = _run()
    service = _ResumableService(run)
    resumed: list[str] = []

    class _Chat:
        def resume_research_run(self, target) -> None:
            resumed.append(target.id)

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_web_lookup_service] = lambda: service
    app.dependency_overrides[get_chat_service] = lambda: _Chat()

    response = TestClient(app).post(f"/research-runs/{run.id}/retry")

    assert response.status_code == 200
    assert resumed == [run.id]
    assert service.retried == []


def test_route_refuses_to_resume_a_retired_run():
    run = _run(kind="deep_research")
    service = _ResumableService(run)
    resumed: list[str] = []

    class _Chat:
        def resume_research_run(self, target) -> None:
            resumed.append(target.id)

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_web_lookup_service] = lambda: service
    app.dependency_overrides[get_chat_service] = lambda: _Chat()

    response = TestClient(app).post(f"/research-runs/{run.id}/retry")

    # The old executors are gone: an old run is refused with the action that
    # actually works instead of re-running a different pipeline silently.
    assert response.status_code == 409
    assert "不能续跑" in response.json()["detail"]
    assert service.retried == []
    assert resumed == []


def test_unknown_run_is_a_conflict_not_a_crash():
    service = _ResumableService(_run())

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_web_lookup_service] = lambda: service
    app.dependency_overrides[get_chat_service] = lambda: object()

    response = TestClient(app).post("/research-runs/missing/retry")

    assert response.status_code == 409
