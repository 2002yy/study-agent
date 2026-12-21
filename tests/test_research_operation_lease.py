"""A blocked autonomous read is live. Only its executor can keep it live."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier, Event, current_thread
import time
from types import SimpleNamespace

import pytest

from src.application.web_lookup_service import WebLookupService
from src.infrastructure.sqlite.database import RuntimeDatabase
from src.llm_client import run_tool_loop
from src.repositories.web_lookup_repository import WebLookupRepository
from tests.support.autonomous import autonomous_agent


def _service(tmp_path):
    return WebLookupService(WebLookupRepository(RuntimeDatabase(tmp_path / "runtime.db")), object())


def _age(repo, run_id, *, heartbeat=False):
    past = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    with repo.database.connect() as connection:
        for field in ["active_operation_started_at"] + (["heartbeat_at"] if heartbeat else []):
            connection.execute(
                "UPDATE web_lookup_runs SET research_context = json_set(research_context, ?, ?) WHERE id = ?",
                ("$.operation." + field, past, run_id),
            )


def _run(service, loop):
    return autonomous_agent(loop, service).resolve(
        "请深度研究：benchmark", owner_thread_id="chat", owner_turn_id="turn",
        research_intent=True, deep_requested=True,
    )


def test_blocking_read_keeps_ownership_and_accepts_supplements(tmp_path, monkeypatch):
    service, observer = _service(tmp_path), _service(tmp_path)
    entered, release, beat = Event(), Event(), Event()
    monkeypatch.setattr("src.application.web_lookup_service.HEARTBEAT_SECONDS", 0.05)
    renew = service.repository.renew_operation
    workers_seen = set()

    def observed(*args, **kwargs):
        workers_seen.add(current_thread())
        result = renew(*args, **kwargs)
        if result:
            beat.set()
        return result

    monkeypatch.setattr(service.repository, "renew_operation", observed)

    def loop(messages, **kwargs):
        entered.set()
        release.wait(10)
        return []

    with ThreadPoolExecutor(max_workers=1) as workers:
        future = workers.submit(_run, service, loop)
        try:
            assert entered.wait(5)
            run = observer.latest_owned_by_turn("turn")
            assert beat.wait(2)
            _age(observer.repository, run.id)
            assert not observer.repository.operation_is_stale(run.id)
            assert observer.get(run.id).updated_at == run.updated_at
            with pytest.raises(ValueError, match="not resumable"):
                observer.begin_tool_trace(run.id)
            observer.steer(run.id, operation_id=run.active_operation_id, content="只看 Linux")
        finally:
            release.set()
        assert future.result(timeout=5).run_id == run.id
    assert observer.get(run.id).status != "running"
    assert len(workers_seen) == 1 and not next(iter(workers_seen)).is_alive()


def test_replaced_executor_stops_before_another_call_and_cannot_publish(tmp_path):
    service, observer = _service(tmp_path), _service(tmp_path)
    checks = []

    def loop(messages, **kwargs):
        run = observer.latest_owned_by_turn("turn")
        _age(observer.repository, run.id, heartbeat=True)
        observer.begin_tool_trace(run.id)
        checks.append(kwargs["should_cancel"]())
        kwargs["stop_state"]["final_text"] = "obsolete draft"
        return []

    with pytest.raises(ValueError, match="执行权"):
        _run(service, loop)
    assert checks == [True]
    assert observer.latest_owned_by_turn("turn").status == "running"


def test_takeover_during_model_wait_blocks_returned_tool_and_next_request(tmp_path, monkeypatch):
    service, observer = _service(tmp_path), _service(tmp_path)
    requests, searches = [], []

    def respond(**kwargs):
        requests.append(kwargs)
        run = observer.latest_owned_by_turn("turn")
        _age(observer.repository, run.id, heartbeat=True)
        observer.begin_tool_trace(run.id)
        call = SimpleNamespace(
            id="late", function=SimpleNamespace(name="web_search", arguments='{"query":"obsolete"}'),
        )
        message = SimpleNamespace(content=None, tool_calls=[call])
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=respond)))
    client.with_options = lambda **kwargs: client
    monkeypatch.setattr("src.llm_client.get_client", lambda **kwargs: client)
    monkeypatch.setattr("src.llm_client.get_model_name", lambda *a, **kw: "deepseek-flash")
    agent = autonomous_agent(run_tool_loop, service)
    monkeypatch.setattr(agent, "_search_tool", lambda *a, **kw: searches.append(a))
    with pytest.raises(ValueError, match="执行权"):
        agent.resolve("benchmark", owner_thread_id="chat", owner_turn_id="turn",
                      research_intent=True, deep_requested=True)
    assert len(requests) == 1
    assert not searches
    assert observer.latest_owned_by_turn("turn").status == "running"


def test_expired_owner_cannot_self_renew_and_only_one_resumer_wins(tmp_path):
    service, other = _service(tmp_path), _service(tmp_path)
    repo = service.repository
    run = service.create("task", run_kind="autonomous_research")
    old = service.begin_tool_trace(run.id)
    assert repo.renew_operation(run.id, operation_id=old)
    _age(repo, run.id, heartbeat=True)
    repo.queue_followup(run.id, operation_id=old, request_id="later", content="more")
    assert repo.operation_is_stale(run.id)
    assert not repo.renew_operation(run.id, operation_id=old)
    with pytest.raises(ValueError, match="expired"):
        service.tool_trace_cancel_requested(run.id, old)
    ready = Barrier(2, timeout=5)

    def take_over(candidate):
        ready.wait()
        try:
            return candidate.begin_tool_trace(run.id)
        except ValueError as exc:
            assert "not resumable" in str(exc)
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(take_over, [service, other]))
    current = service.get(run.id)
    assert results.count(None) == 1
    assert current.active_operation_id and current.active_operation_id in results
    assert current.research_context["operation"]["heartbeat_at"] is None
    assert current.research_context["conversation_queue"][0]["id"] == "later"
    assert not repo.renew_operation(run.id, operation_id=old)
    assert service.get(run.id).version == current.version


def test_cancel_racing_heartbeat_still_stops_owner(tmp_path, monkeypatch):
    service = _service(tmp_path)
    run = service.create("task", run_kind="autonomous_research")
    owner = service.begin_tool_trace(run.id)
    repo = service.repository
    original = repo._try_cancel
    attempts = []

    def race(snapshot, operation_id):
        attempts.append(snapshot.version)
        if len(attempts) == 1:
            assert repo.renew_operation(run.id, operation_id=owner)
        return original(snapshot, operation_id)

    monkeypatch.setattr(repo, "_try_cancel", race)
    assert service.cancel(run.id, operation_id=owner).cancel_requested_at
    assert len(attempts) == 2
    assert not repo.renew_operation(run.id, operation_id=owner)
    cancelled = service.finish_tool_trace_cancel(run.id, owner)
    assert cancelled.status == "cancelled"
    assert cancelled.research_context["operation"]["heartbeat_at"] is None


def test_heartbeat_respects_deadline_and_exception(tmp_path, monkeypatch):
    service = _service(tmp_path)
    run = service.create("task", run_kind="autonomous_research")
    owner = service.begin_tool_trace(run.id)
    monkeypatch.setattr("src.application.web_lookup_service.HEARTBEAT_SECONDS", 0.01)
    attempted = Event()
    monkeypatch.setattr(service.repository, "renew_operation", lambda *a, **kw: attempted.set())
    with pytest.raises(RuntimeError, match="read failed"):
        with service.keep_tool_trace_alive(run.id, owner, deadline=time.monotonic() - 1):
            assert not attempted.wait(0.1)
            raise RuntimeError("read failed")
