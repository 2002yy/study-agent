from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json

import pytest

from src.application.web_lookup_service import WebLookupService
from src.infrastructure.sqlite.database import RuntimeDatabase
from src.repositories.web_lookup_repository import WebLookupRepository


class FakeResearchGateway:
    def __init__(
        self,
        *,
        fail_search: bool = False,
        cancel_repository: WebLookupRepository | None = None,
        cancel_run_id: str = "",
    ) -> None:
        self.fail_search = fail_search
        self.cancel_repository = cancel_repository
        self.cancel_run_id = cancel_run_id
        self.search_calls: list[str] = []
        self.read_calls: list[str] = []

    def search(self, query: str, *, max_items: int = 10) -> list[dict]:
        self.search_calls.append(query)
        if self.fail_search:
            raise RuntimeError("provider unavailable")
        return [
            {
                "title": f"{query} official result",
                "url": "https://example.com/source",
                "link": "https://example.com/source",
                "source": "example.com",
                "snippet": f"Primary material about {query}",
                "search_excerpt": f"Primary material about {query}",
            }
        ][:max_items]

    def read(self, url: str, *, max_chars: int = 6000) -> dict:
        self.read_calls.append(url)
        if self.cancel_repository is not None and self.cancel_run_id:
            self.cancel_repository.request_cancel(self.cancel_run_id)
            self.cancel_repository = None
        return {
            "ok": True,
            "kind": "web_page",
            "url": url,
            "method": "fake_reader",
            "content": "verified source text"[:max_chars],
        }

    def warnings(self) -> list[dict[str, str]]:
        return []


def _stack(tmp_path, gateway: FakeResearchGateway):
    database = RuntimeDatabase(tmp_path / "runtime.db")
    repository = WebLookupRepository(database)
    return database, repository, WebLookupService(repository, gateway)


def test_create_persists_planned_run_before_provider_access(tmp_path):
    gateway = FakeResearchGateway()
    _, repository, service = _stack(tmp_path, gateway)

    run = service.create("resumable lookup", max_items=4)
    restored = repository.get(run.id)

    assert run.status == "pending"
    assert run.stage == "planned"
    assert run.max_items == 4
    assert gateway.search_calls == []
    assert restored == run


def test_stale_owner_cannot_write_after_new_operation_takes_over(tmp_path):
    database = RuntimeDatabase(tmp_path / "runtime.db")
    repository = WebLookupRepository(database)
    service = WebLookupService(repository, FakeResearchGateway())
    planned = service.create("ownership lookup", max_items=3)
    old = repository.begin_operation(
        planned.id,
        operation_id="op_old",
        stage="searching",
    )
    stale = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
    context = dict(old.research_context)
    operation = dict(context.get("operation") or {})
    operation["active_operation_started_at"] = stale
    context["operation"] = operation
    with database.connect() as connection:
        connection.execute(
            "UPDATE web_lookup_runs SET research_context = ? WHERE id = ?",
            (json.dumps(context), planned.id),
        )

    current = repository.begin_operation(
        planned.id,
        operation_id="op_new",
        stage="searching",
        stale_after_seconds=60,
    )

    assert current.active_operation_id == "op_new"
    with pytest.raises(ValueError, match="lost ownership"):
        repository.checkpoint(
            planned.id,
            operation_id="op_old",
            research_context=current.research_context,
            query_attempts=[],
            selected_sources=[],
            rejected_sources=[],
            items=[],
            warnings=[],
        )


