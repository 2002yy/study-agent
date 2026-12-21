from __future__ import annotations

import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from src.api import app
from src.api.routes.web_lookup_routes import pending_research_followups
from src.application.runtime_repository import get_web_lookup_service
from src.application.web_lookup_service import WebLookupService
from src.domain.runtime_entities import ChatThread, WebLookupRun
from src.infrastructure.sqlite.database import (
    MIGRATIONS,
    RuntimeDatabase,
    _migration_statements,
    apply_migrations,
)
from src.repositories.runtime_repository import RuntimeRepository
from src.repositories.web_lookup_repository import WebLookupRepository


class FollowUpGateway:
    def __init__(self, *, read_ok: bool = True):
        self.read_ok = read_ok
        self.search_calls = 0
        self.read_calls = 0

    def search(self, query: str, *, max_items: int):
        self.search_calls += 1
        return [
            {
                "title": "Python annotation guide",
                "url": "https://example.com/python?utm_source=old",
                "search_excerpt": query,
            },
            {
                "title": "New Python typing reference",
                "url": "https://docs.example.com/typing",
                "search_excerpt": query,
            },
        ][:max_items]

    def read(self, url: str, *, max_chars: int, timeout: float | None = None):
        self.read_calls += 1
        if not self.read_ok and "example.com/python" in url:
            return {"ok": False, "url": url, "error": "gone"}
        return {"ok": True, "url": url, "content": f"fresh content for {url}"}

    def warnings(self):
        return []


def _parent(repository: WebLookupRepository, *, thread_id: str) -> WebLookupRun:
    notes = [
        {
            "url": "https://example.com/python",
            "title": f"note {index}",
            "facts": (f"old structured fact {index} " * 100)[:1400],
        }
        for index in range(10)
    ]
    return repository.create(
        WebLookupRun(
            id="web_lookup_parent",
            query="Python annotations guide",
            stage="completed",
            status="completed",
            owner_thread_id=thread_id,
            research_context={
                "owner": {"thread_id": thread_id, "turn_id": "turn-parent"},
                "deep": {"notes": notes},
                "read_summary": {"attempted": 1},
            },
            selected_sources=[
                {
                    "item": {
                        "title": "Python annotation guide",
                        "url": "https://example.com/python",
                    },
                    "assessment": {
                        "title": "Python annotation guide",
                        "url": "https://example.com/python",
                        "worth_reading": True,
                        "selected": True,
                    },
                    "read": {
                        "ok": True,
                        "status": "read",
                        "content": "raw parent body must not be copied",
                    },
                }
            ],
            items=[
                {
                    "title": "Python annotation guide",
                    "url": "https://example.com/python",
                }
            ],
            source_block="raw parent source block must not be copied",
            provider_status="found",
            stop_reason="sources_read",
            completed_at="2026-08-25T00:00:01+00:00",
        )
    )


def _service(tmp_path, *, read_ok: bool = True):
    database = RuntimeDatabase(tmp_path / "runtime.db")
    runtime = RuntimeRepository(database)
    runtime.create_chat_thread(ChatThread(id="thread-1"))
    repository = WebLookupRepository(database)
    gateway = FollowUpGateway(read_ok=read_ok)
    return runtime, repository, gateway, WebLookupService(repository, gateway)


@pytest.fixture
def traced_history(tmp_path, monkeypatch):
    _, repository, _, service = _service(tmp_path)
    # The root and one sibling are outside the first three results.
    for index, (name, parent, end) in enumerate([
        ("root", None, "2026-01-01T08:00:01.250+08:00"),
        ("older", "root", "2026-01-01T00:00:00Z"),  # negative duration
        ("child", "root", "2026-01-01T00:00:04"),
        ("separate", None, "invalid"),
        ("grandchild", "child", None),
    ]):
        repository.create(WebLookupRun(
            id=name, query="topic", owner_thread_id="thread-1",
            root_run_id="root" if parent else name, parent_run_id=parent,
            created_at=f"2026-01-01T00:00:0{index}Z",
            updated_at=f"2026-01-01T00:00:0{index}Z", completed_at=end,
            query_attempts=[{"query": "topic"}] * index,
            research_context={"owner": {"turn_id": name}, "read_summary": {"attempted": str(index + 1)}},
        ))
    selects = []
    connect = repository.database.connect

    def traced_connect():
        connection = connect()
        connection.execute("PRAGMA query_only = ON")
        connection.set_trace_callback(
            lambda sql: selects.append(sql) if sql.lstrip().upper().startswith(("SELECT", "WITH")) else None
        )
        return connection

    monkeypatch.setattr(repository.database, "connect", traced_connect)
    return repository, service, selects


@pytest.mark.parametrize("by_thread", [False, True])
def test_page_batches_complete_lineages_even_when_root_is_off_page(traced_history, by_thread):
    repository, _, selects = traced_history
    runs = repository.list_by_owner_thread("thread-1", limit=3) if by_thread else repository.list(limit=3)
    assert [r.id for r in runs] == ["grandchild", "separate", "child"]
    expected = {"search_count": 7, "read_count": 11, "elapsed_ms": 3250, "child_count": 3}
    assert runs[0].lineage_summary == runs[2].lineage_summary == expected
    assert runs[0].lineage_summary is not runs[2].lineage_summary
    assert runs[1].lineage_summary == {"search_count": 3, "read_count": 4, "elapsed_ms": 0, "child_count": 0}
    assert len(selects) == 2
    assert repository.get("child").lineage_summary == repository.lineage_summary("root") == expected
    assert repository.lineage_summary("missing") == dict.fromkeys(expected, 0)
    selects.clear()
    assert repository.list_by_owner_thread("absent") == []
    assert len(selects) == 1


def test_page_and_totals_share_one_snapshot_during_a_checkpoint(tmp_path, monkeypatch):
    _, repository, _, _ = _service(tmp_path)
    connect = repository.database.connect
    with closing(connect()) as writer:
        # Allow a second connection to commit between the page and totals reads.
        assert writer.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        repository.create(WebLookupRun(id="root", query="topic", query_attempts=[{}]))

        def checkpoint(sql):
            if "WHERE root_run_id" in sql:
                with writer:
                    writer.execute("""UPDATE web_lookup_runs SET query_attempts='[{}, {}]' WHERE id='root'""")

        def reader():
            connection = connect()
            connection.set_trace_callback(checkpoint)
            return connection

        monkeypatch.setattr(repository.database, "connect", reader)
        first = repository.list()[0]
        monkeypatch.setattr(repository.database, "connect", connect)
        refreshed = repository.list()[0]
    assert len(first.query_attempts) == first.lineage_summary["search_count"] == 1
    assert len(refreshed.query_attempts) == refreshed.lineage_summary["search_count"] == 2


def test_queue_recovery_skips_unused_lineage_statistics(traced_history):
    _, service, selects = traced_history
    restored = pending_research_followups("thread-1", service)
    assert [p["turn_id"] for p in restored["progress"]] == ["grandchild", "separate", "child", "older", "root"]
    assert [p["query_attempt_count"] for p in restored["progress"]] == [4, 3, 2, 1, 0]
    assert restored["messages"] == []
    assert len(selects) == 2  # progress and pending messages


def test_candidate_is_local_and_child_creation_is_server_owned_and_idempotent(tmp_path):
    _, repository, gateway, service = _service(tmp_path)
    parent = _parent(repository, thread_id="thread-1")

    candidate = service.follow_up_candidate(
        thread_id="thread-1",
        query="Python annotations best practices",
    )

    assert candidate["available"] is True
    assert candidate["parent_run_id"] == parent.id
    assert gateway.search_calls == 0
    child = service.create(
        "Python annotations best practices",
        max_items=8,
        owner_thread_id="thread-1",
        parent_run_id=parent.id,
        create_request_id="follow-up-request-1",
        suggestion_status="accepted",
    )
    duplicate = service.create(
        "Python annotations best practices",
        max_items=8,
        owner_thread_id="thread-1",
        parent_run_id=parent.id,
        create_request_id="follow-up-request-1",
        suggestion_status="accepted",
    )

    assert duplicate.id == child.id
    assert child.parent_run_id == parent.id
    assert child.root_run_id == parent.id
    assert child.lineage_depth == 1
    assert child.owner_thread_id == "thread-1"
    lineage = child.research_context["lineage"]
    assert "raw parent source block" not in str(lineage)
    assert "raw parent body" not in str(lineage)
    candidates = lineage["inherited_candidates"]
    notes = [item["inherited_note_seed"] for item in candidates if "inherited_note_seed" in item]
    assert len(notes) == 1
    assert len(notes[0]["facts"]) <= 1000


def test_follow_up_candidate_and_child_api_expose_server_lineage(tmp_path):
    _, repository, _, service = _service(tmp_path)
    parent = _parent(repository, thread_id="thread-1")
    app.dependency_overrides[get_web_lookup_service] = lambda: service
    client = TestClient(app)
    try:
        candidate = client.get(
            "/sessions/thread-1/research-runs/follow-up-candidate",
            params={"query": "Python annotations best practices"},
        )
        created = client.post(
            "/research-runs",
            json={
                "query": "Python annotations best practices",
                "max_items": 8,
                "owner_thread_id": "thread-1",
                "parent_run_id": parent.id,
                "create_request_id": "api-follow-up-request",
                "suggestion_status": "accepted",
            },
        )
    finally:
        app.dependency_overrides.pop(get_web_lookup_service, None)

    assert candidate.status_code == 200
    assert candidate.json()["parent_run_id"] == parent.id
    assert candidate.json()["steering_required"] is False
    assert created.status_code == 200
    assert created.json()["parent_run_id"] == parent.id
    assert created.json()["root_run_id"] == parent.id
    assert created.json()["lineage_depth"] == 1


def test_child_creation_fails_closed_for_cross_thread_or_archived_thread(tmp_path):
    runtime, repository, _, service = _service(tmp_path)
    runtime.create_chat_thread(ChatThread(id="thread-2"))
    parent = _parent(repository, thread_id="thread-1")

    with pytest.raises(ValueError, match="another thread"):
        service.create(
            "Python annotations follow up",
            max_items=8,
            owner_thread_id="thread-2",
            parent_run_id=parent.id,
            create_request_id="cross-thread",
        )

    with repository.database.connect() as connection:
        connection.execute(
            "UPDATE chat_threads SET status = 'archived' WHERE id = 'thread-1'"
        )
    with pytest.raises(ValueError, match="not active"):
        service.create(
            "Python annotations follow up",
            max_items=8,
            owner_thread_id="thread-1",
            parent_run_id=parent.id,
            create_request_id="archived-thread",
        )


def test_active_parent_and_unconfirmed_failed_parent_cannot_spawn_child(tmp_path):
    _, repository, _, service = _service(tmp_path)
    active = repository.create(
        WebLookupRun(
            id="web_lookup_active",
            query="Python annotations active",
            status="running",
            stage="reading",
            owner_thread_id="thread-1",
            selected_sources=[
                {
                    "item": {"url": "https://example.com/python"},
                    "assessment": {
                        "url": "https://example.com/python",
                        "worth_reading": True,
                    },
                }
            ],
        )
    )
    active_candidate = service.follow_up_candidate(
        thread_id="thread-1",
        query="Python annotations follow up",
    )
    assert active_candidate["steering_required"] is True
    assert active_candidate["parent_run_id"] == active.id
    with pytest.raises(ValueError, match="not terminal"):
        service.create(
            "Python annotations follow up",
            max_items=8,
            owner_thread_id="thread-1",
            parent_run_id=active.id,
            create_request_id="active-parent",
        )

    failed = repository.create(
        WebLookupRun(
            id="web_lookup_failed_parent",
            query="Python annotations failed",
            status="failed",
            stage="failed",
            owner_thread_id="thread-1",
            selected_sources=active.selected_sources,
        )
    )
    with pytest.raises(ValueError, match="explicit confirmation"):
        service.create(
            "Python annotations follow up",
            max_items=8,
            owner_thread_id="thread-1",
            parent_run_id=failed.id,
            create_request_id="failed-parent",
        )


def test_twenty_descendant_safety_limit_requires_a_new_root(tmp_path):
    _, repository, _, service = _service(tmp_path)
    parent = _parent(repository, thread_id="thread-1")
    for index in range(20):
        service.create(
            f"Python annotations follow up {index}",
            max_items=1,
            owner_thread_id="thread-1",
            parent_run_id=parent.id,
            create_request_id=f"descendant-{index}",
        )

    with pytest.raises(ValueError, match="descendant limit"):
        service.create(
            "Python annotations one more",
            max_items=1,
            owner_thread_id="thread-1",
            parent_run_id=parent.id,
            create_request_id="descendant-overflow",
        )


def test_v23_migration_preserves_legacy_runs_as_roots_without_inventing_owner(tmp_path):
    connection = sqlite3.connect(tmp_path / "legacy.db")
    for version, sql in MIGRATIONS:
        if version >= 23:
            break
        for statement in _migration_statements(sql):
            connection.execute(statement)
        connection.execute(
            "INSERT OR REPLACE INTO runtime_meta(key, value) VALUES('schema_version', ?)",
            (str(version),),
        )
    connection.execute(
        """
        INSERT INTO chat_threads(id, status, settings_snapshot, created_at, updated_at)
        VALUES ('thread-existing', 'active', '{}', '2026-08-25', '2026-08-25')
        """
    )
    base_values = (
        "completed",
        "[]",
        "",
        "[]",
        "",
        1,
        "2026-08-25",
        "2026-08-25",
        "2026-08-25",
        "completed",
        "[]",
        "[]",
        "[]",
        "found",
        "sources_read",
        "medium",
    )
    connection.execute(
        """
        INSERT INTO web_lookup_runs(
            id, query, status, items, source_block, warnings, error, version,
            created_at, updated_at, completed_at, stage, research_context,
            query_attempts, selected_sources, rejected_sources, provider_status,
            stop_reason, answer_confidence
        ) VALUES ('legacy-unowned', 'legacy', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '{}', ?, ?, ?, ?, ?, ?)
        """,
        base_values,
    )
    owned_values = list(base_values)
    connection.execute(
        """
        INSERT INTO web_lookup_runs(
            id, query, status, items, source_block, warnings, error, version,
            created_at, updated_at, completed_at, stage, research_context,
            query_attempts, selected_sources, rejected_sources, provider_status,
            stop_reason, answer_confidence
        ) VALUES (
            'legacy-owned', 'legacy', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
            '{"owner":{"thread_id":"thread-existing"}}', ?, ?, ?, ?, ?, ?
        )
        """,
        owned_values,
    )
    connection.commit()

    apply_migrations(connection)

    rows = connection.execute(
        """
        SELECT id, owner_thread_id, parent_run_id, root_run_id, lineage_depth
        FROM web_lookup_runs ORDER BY id
        """
    ).fetchall()
    assert rows == [
        ("legacy-owned", "thread-existing", None, "legacy-owned", 0),
        ("legacy-unowned", None, None, "legacy-unowned", 0),
    ]
    connection.close()
