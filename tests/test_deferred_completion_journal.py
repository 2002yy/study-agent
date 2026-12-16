"""Durable background completion is separate from planner-reviewed evidence."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event
import time

import pytest

from src.application.web_lookup_service import WebLookupService
from src.domain.runtime_entities import WebLookupRun
from src.infrastructure.sqlite.database import RuntimeDatabase
from src.repositories.web_lookup_repository import WebLookupRepository
from src.tools.research_deferred_reads import DeferredReads


PAGE = {"url": "https://example.org/report", "mode": "http"}
BODY = "Measured source content. " * 100


def _repository(tmp_path):
    repo = WebLookupRepository(RuntimeDatabase(tmp_path / "runtime.sqlite3"))
    run = repo.create(WebLookupRun(query="report", status="pending"))
    run = repo.begin_operation(run.id, operation_id="fixture-op", stage="searching")
    return repo, run


def _call(index):
    return {
        "name": "web_read",
        "arguments": {**PAGE, "url": f"https://example.org/report-{index}"},
        "result": {"ok": True, "content": BODY, "read_id": f"R{index:02d}", "read_usable": True},
    }


def test_completion_is_durable_before_collection_and_not_reviewed(tmp_path):
    repo, run = _repository(tmp_path)
    service = WebLookupService(repo, gateway=object())
    writes = Event()

    def completed(ticket, call):
        service.record_deferred_read_completion(
            run.id, operation_id="fixture-op", ticket=ticket, call=call,
        )
        writes.set()

    manager = DeferredReads(
        lambda name, args: {**_call(1)["result"], "url": args["url"]},
        lambda: "", lambda: False, time.monotonic() + 30,
        allow_pages=True, on_completed=completed,
    )
    try:
        ticket = manager("research_read_submit", PAGE)
        assert writes.wait(10)
        # Reopen the actual database via a separate repository instance.
        reopened = WebLookupRepository(RuntimeDatabase(tmp_path / "runtime.sqlite3"))
        saved = reopened.get(run.id)
        assert saved is not None
        event = saved.research_context["deferred_read_completions"][ticket["async_ticket"]]
        assert event["call"]["result"]["content"] == BODY
        assert saved.selected_sources == []
        assert saved.source_block == ""
        assert "tool_trace" not in saved.research_context
        assert manager.pending()
        assert manager("web_read", ticket["collect_arguments"])["ok"]
    finally:
        manager.close()


def test_parallel_completion_writes_survive_stale_planner_checkpoint(tmp_path):
    repo, run = _repository(tmp_path)
    stale = dict(run.research_context)

    def append(index):
        repo.record_deferred_read_completion(
            run.id, operation_id="fixture-op", ticket=f"ticket-{index}", call=_call(index),
        )

    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(append, range(1, 4)))
    append(1)  # idempotent retry
    saved = repo.checkpoint(
        run.id, operation_id="fixture-op",
        research_context={**stale, "tool_trace": {"calls": []}},
        query_attempts=[], selected_sources=[], rejected_sources=[], items=[], warnings=[],
    )
    journal = saved.research_context["deferred_read_completions"]
    assert set(journal) == {"ticket-1", "ticket-2", "ticket-3"}
    assert saved.research_context["tool_trace"]["calls"] == []
    assert saved.selected_sources == []
    with pytest.raises(ValueError, match="Conflicting"):
        repo.record_deferred_read_completion(
            run.id, operation_id="fixture-op", ticket="ticket-1", call=_call(2),
        )
    with pytest.raises(ValueError, match="lost ownership"):
        repo.record_deferred_read_completion(
            run.id, operation_id="stale-op", ticket="stale", call=_call(4),
        )


def test_service_rejects_pending_and_unusable_reads(tmp_path):
    repo, run = _repository(tmp_path)
    service = WebLookupService(repo, gateway=object())
    for index, result in enumerate([
        {"ok": False, "status": "pending"},
        {"ok": True, "read_id": "R01", "content": BODY, "read_usable": False},
        {"ok": True, "read_usable": True, "content": BODY},
    ]):
        service.record_deferred_read_completion(
            run.id, operation_id="fixture-op", ticket=str(index),
            call={"name": "web_read", "arguments": PAGE, "result": result},
        )
    saved = repo.get(run.id)
    assert saved is not None
    assert "deferred_read_completions" not in saved.research_context


def test_journal_failure_is_visible_and_does_not_destroy_body():
    def failed(ticket, call):
        raise RuntimeError("fixture persistence failure")

    manager = DeferredReads(
        lambda name, args: {"ok": True, "content": BODY},
        lambda: "", lambda: False, time.monotonic() + 10,
        allow_pages=True, on_completed=failed,
    )
    try:
        ticket = manager("research_read_submit", PAGE)
        result = manager("web_read", ticket["collect_arguments"])
        assert result["ok"] and result["content"] == BODY
        assert "fixture persistence failure" in result["deferred_checkpoint_error"]
        assert not manager.pending()
    finally:
        manager.close()
