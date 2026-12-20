from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from src.application.web_lookup_service import WebLookupService
from src.infrastructure.sqlite.database import RuntimeDatabase
from src.repositories.web_lookup_repository import WebLookupRepository
from src.tools.persistent_web_agent import PersistentWebToolAgent

ROOT = Path(__file__).resolve().parents[1]


class _Gateway:
    def search(self, _query: str, *, max_items: int = 10):
        return []

    def read(self, url: str, **_kwargs):
        return {
            "ok": True,
            "url": url,
            "content": "recovered body " * 200,
            "method": "test_read",
        }

    def warnings(self):
        return []


def test_a_killed_first_attempt_is_recovered_from_its_run_checkpoint(tmp_path, monkeypatch):
    monkeypatch.setenv("WEB_AUTONOMOUS_RESEARCH", "1")
    database_path = tmp_path / "crash.db"
    script = tmp_path / "crash_child.py"
    script.write_text(
        textwrap.dedent(
            f'''
            import os
            import sys
            sys.path.insert(0, {str(ROOT)!r})

            from src.application.web_lookup_service import WebLookupService
            from src.infrastructure.sqlite.database import RuntimeDatabase
            from src.repositories.web_lookup_repository import WebLookupRepository

            class Gateway:
                def search(self, _query, *, max_items=10):
                    return []

                def read(self, url, **_kwargs):
                    return {{
                        "ok": True,
                        "url": url,
                        "content": "crash body " * 200,
                        "method": "test_read",
                    }}

                def warnings(self):
                    return []

            db = RuntimeDatabase({str(database_path)!r})
            db.initialize()
            service = WebLookupService(WebLookupRepository(db), Gateway())
            run = service.create(
                "Research crash task",
                owner_thread_id="thread-crash",
                owner_turn_id="turn-crash",
                run_kind="autonomous_research",
                research_mode="standard",
            )
            operation_id = service.begin_tool_trace(run.id)
            service.record_tool_trace(
                run.id,
                calls=[
                    {{
                        "name": "web_read",
                        "arguments": {{
                            "url": "https://docs.example/crash",
                            "max_chars": 8000,
                        }},
                        "result": {{
                            "ok": True,
                            "url": "https://docs.example/crash",
                            "title": "Crash source",
                            "content": "crash body " * 200,
                            "source_id": "S01",
                            "read_id": "R01",
                        }},
                    }}
                ],
                source_block="Crash source",
                operation_id=operation_id,
                final=False,
                stop_reason="sources_partially_read",
                require_discovery=False,
                continuity={{
                    "question": "Research crash task",
                    "tasks": [
                        {{
                            "content": "finish the crash task",
                            "status": "in_progress",
                        }}
                    ],
                }},
            )
            os._exit(9)
            '''
        ),
        encoding="utf-8",
    )

    killed = subprocess.run(
        [sys.executable, str(script)],
        cwd=str(ROOT),
        timeout=90,
        capture_output=True,
        text=True,
    )
    assert killed.returncode == 9, killed.stderr

    database = RuntimeDatabase(database_path)
    database.initialize()
    service = WebLookupService(WebLookupRepository(database), _Gateway())
    crashed = service.latest_owned_by_turn("turn-crash")
    assert crashed is not None
    assert crashed.research_context["tool_trace"]["calls"]

    captured: dict = {}

    def run_loop(_messages, *, execute_tool, **_kwargs):
        captured["recall"] = execute_tool("research_recall", {"read_id": "R01"})
        return []

    agent = PersistentWebToolAgent(
        gateway=_Gateway(),  # type: ignore[arg-type]
        run_loop=run_loop,
        research_service=service,
    )
    def resume():
        return agent.resolve(
            "Research crash task",
            research_intent=True,
            owner_turn_id="turn-crash",
            resume_requested=True,
        )

    # Even after an abrupt exit, a different process must respect the grace
    # period. A turn-only retry must not evade it by creating a new run.
    with pytest.raises(ValueError, match="无法接手"):
        resume()
    assert not captured
    with database.connect() as connection:
        connection.execute(
            """UPDATE web_lookup_runs SET research_context = json_set(
                   research_context, '$.operation.active_operation_started_at', '2000-01-01T00:00:00Z')
               WHERE id = ?""", (crashed.id,),
        )
    trace = resume()
    assert trace.run_id == crashed.id
    assert len(service.repository.list_by_owner_turn("turn-crash")) == 1

    assert captured["recall"]["ok"] is True
    assert captured["recall"]["read_id"] == "R01"
    assert "crash body" in captured["recall"]["content"]
    assert trace.to_dict()["research_tasks"] == [
        {"content": "finish the crash task", "status": "in_progress"}
    ]
