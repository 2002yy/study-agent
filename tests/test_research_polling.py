"""Durable progress observation must not reload full evidence on every idle tick."""

import asyncio
import json
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from src.api.routes import web_lookup_routes as routes
from src.api.routes.chat_routes import turn_status_endpoint
from src.application.web_lookup_service import WebLookupService
from src.domain.runtime_entities import ChatThread, ChatTurn, WebLookupRun
from src.infrastructure.sqlite.database import RuntimeDatabase
from src.repositories.runtime_repository import RuntimeRepository
from src.repositories.web_lookup_repository import WebLookupRepository


@pytest.fixture
def history(tmp_path, monkeypatch):
    db = RuntimeDatabase(tmp_path / "poll.db")
    runtime = RuntimeRepository(db)
    lookup = WebLookupService(WebLookupRepository(db), object())
    runtime.create_chat_thread(ChatThread(id="thread"))
    runtime.acquire_chat_operation("thread", "op")
    runtime.add_chat_turn(ChatTurn(
        id="turn", thread_id="thread", status="streaming", operation_id="op",
        assistant_message="partial", rag_snapshot={"evidence": "x" * 40_000},
    ))
    lookup.repository.create(WebLookupRun(
        id="run", query="question", owner_thread_id="thread", source_block="x" * 40_000,
        research_context={"owner": {"turn_id": "turn"}, "deep": {"steps": [
            {"seq": 1, "text": "old"}, {"seq": 2, "text": "new"},
        ]}},
    ))
    lookup.repository.create(WebLookupRun(
        id="older", query="previous attempt", owner_thread_id="thread", created_at="2000-01-01",
        research_context={"owner": {"turn_id": "turn"}},
    ))
    selects = []
    connect = db.connect

    def reader():
        conn = connect()
        conn.execute("PRAGMA query_only = ON")
        conn.set_trace_callback(
            lambda sql: selects.append(sql) if sql.lstrip().upper().startswith(("SELECT", "WITH")) else None
        )
        return conn

    monkeypatch.setattr(db, "connect", reader)
    return runtime, lookup, selects, connect


class Client:
    headers = {"last-event-id": "1"}

    def __init__(self):
        self.checks = 0

    async def is_disconnected(self):
        self.checks += 1
        return False


async def _read(lookup, client, run="run"):
    response = await routes.stream_research_run_events(run, client, lookup, after=0)
    return "".join([chunk async for chunk in response.body_iterator])


def test_idle_stream_keeps_cursor_heartbeat_and_disconnect_checks_without_full_reads(history, monkeypatch):
    _, lookup, selects, _ = history
    client = Client()
    monkeypatch.setattr(routes, "STEP_IDLE_TIMEOUT_SECONDS", 2.0)
    monkeypatch.setattr(routes, "STEP_HEARTBEAT_SECONDS", 0.5)

    async def tick(_delay):
        pass

    monkeypatch.setattr(routes.asyncio, "sleep", tick)
    body = asyncio.run(_read(lookup, client))
    assert "old" not in body and body.count("event: research_step") == 1
    assert "id: 2" in body and "new" in body
    assert body.count("event: heartbeat") >= 3 and "event: research_idle" in body
    assert client.checks >= 39
    assert len(selects) <= 9
    assert all("SELECT *" not in sql and "root_run_id" not in sql for sql in selects)


def test_step_feed_delivers_final_step_and_handles_missing_runs(history, monkeypatch):
    _, lookup, _, connect = history
    with pytest.raises(HTTPException) as error:
        asyncio.run(_read(lookup, Client(), "missing"))
    assert error.value.status_code == 404

    async def finish(_delay):
        with connect() as writer:
            writer.execute(
                """UPDATE web_lookup_runs SET version=version+1, status='completed',
                   research_context=json_set(research_context, '$.deep.steps', json(?)) WHERE id='run'""",
                (json.dumps([{"seq": 2, "text": "new"}, {"seq": 3, "text": "final"}]),),
            )

    monkeypatch.setattr(routes.asyncio, "sleep", finish)
    body = asyncio.run(_read(lookup, Client()))
    assert body.count("id: 2") == body.count("id: 3") == 1
    assert body.index("final") < body.index("event: research_idle")
    assert '"status": "completed"' in body


def test_status_reads_only_public_fields_and_checks_archive_marker(history):
    runtime, _, selects, connect = history
    drained = []
    sessions = SimpleNamespace(execute_queued_archive_if_due=drained.append)
    status = turn_status_endpoint("turn", SimpleNamespace(repository=runtime), sessions)
    assert (status.operation_id, status.status, status.assistant_message) == ("op", "streaming", "partial")
    assert len(selects) == 1 and "*" not in selects[0] and "rag_snapshot" not in selects[0]
    assert not drained

    with connect() as writer:
        writer.execute("UPDATE chat_threads SET archive_after_cancel_operation_id = 'op' WHERE id='thread'")
    turn_status_endpoint("turn", SimpleNamespace(repository=runtime), sessions)
    assert drained == ["thread"]


def test_observed_run_does_not_fall_back_to_older_attempt_or_hide_replacement(history):
    _, lookup, _, connect = history
    first = lookup.latest_owned_by_turn("turn")
    observed = first.id, first.version
    assert lookup.latest_owned_by_turn("turn", observed=observed) is None
    with connect() as writer:
        writer.execute("UPDATE web_lookup_runs SET created_at='2099-01-01' WHERE id='older'")
    replacement = lookup.latest_owned_by_turn("turn", observed=observed)
    assert replacement.id == "older" and replacement.version == first.version
    assert lookup.latest_owned_by_turn("other", observed=observed) is None


def test_unchanged_step_log_skips_payload_and_terminal_cursor_does_not_replay(history):
    _, lookup, _, connect = history
    status, version, steps = lookup.repository.step_log("run")
    assert len(steps) == 2
    assert lookup.repository.step_log("run", version) == (status, version, [])
    with connect() as writer:
        writer.execute("UPDATE web_lookup_runs SET version=version+1, status='cancelled' WHERE id='run'")
    client = Client()
    client.headers = {"last-event-id": "2"}
    body = asyncio.run(_read(lookup, client))
    assert "research_step" not in body and '"status": "cancelled"' in body
