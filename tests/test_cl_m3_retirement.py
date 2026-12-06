"""The retired CL-M3 runtime has no routes; its historical migrations remain."""

import sqlite3

from src.api.app import app
from src.infrastructure.sqlite import database as schema


def test_retired_routes_are_absent_and_autonomous_routes_remain():
    paths = {route.path for route in app.routes}
    assert {
        "/sessions/{thread_id}/research",
        "/sessions/{thread_id}/research/events",
        "/research/{research_id}",
    }.isdisjoint(paths)
    assert {
        "/research-runs",
        "/research-runs/{run_id}",
        "/research-runs/{run_id}/events",
        "/research-runs/{run_id}/resume",
        "/research-runs/{run_id}/cancel",
    } <= paths


def test_historical_research_rows_survive_upgrade(tmp_path, monkeypatch):
    path = tmp_path / "historical.sqlite"
    with monkeypatch.context() as patch:
        patch.setattr(schema, "MIGRATIONS", tuple(
            item for item in schema.MIGRATIONS if item[0] <= 29
        ))
        patch.setattr(schema, "SCHEMA_VERSION", 29)
        schema.RuntimeDatabase(path).initialize()

    tables = (
        "research_states", "research_rounds", "research_events",
        "research_tier_upgrade_requests", "research_tier_authorizations",
    )
    with sqlite3.connect(path) as connection:
        assert schema.schema_version(connection) == 29
        connection.executescript("""
            INSERT INTO research_states
                (research_id, thread_id, operation_id, original_question, question,
                 tier, status, created_at, updated_at)
                VALUES ('old', 'thread', 'op', 'q', 'q', 'standard', 'stopped', 't', 't');
            INSERT INTO research_rounds (research_id, round_index, question, created_at)
                VALUES ('old', 0, 'q', 't');
            INSERT INTO research_events (research_id, kind, created_at)
                VALUES ('old', 'round_completed', 't');
            INSERT INTO research_tier_upgrade_requests
                (request_id, research_id, operation_id, from_tier, to_tier, requested_at)
                VALUES ('grant', 'old', 'op', 'standard', 'deep', 't');
            INSERT INTO research_tier_authorizations
                (request_id, research_id, operation_id, status)
                VALUES ('grant', 'old', 'op', 'approved');
        """)
        before = {name: connection.execute(f"SELECT * FROM {name}").fetchall()
                  for name in tables}

    schema.RuntimeDatabase(path).initialize()

    with sqlite3.connect(path) as connection:
        assert schema.schema_version(connection) == schema.SCHEMA_VERSION
        for name, rows in before.items():
            assert len(rows) == 1
            assert connection.execute(f"SELECT * FROM {name}").fetchall() == rows
