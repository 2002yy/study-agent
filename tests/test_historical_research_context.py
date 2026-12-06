"""Historical context stays readable without reviving a retired executor."""

from __future__ import annotations

import pytest

from src.domain.runtime_entities import WebLookupRun
from src.infrastructure.sqlite.database import RuntimeDatabase
from src.repositories.web_lookup_repository import WebLookupRepository


@pytest.mark.parametrize("schema", ["research-runtime-v1", "research-runtime-v2"])
def test_retired_runtime_context_is_preserved_by_repository_reads(tmp_path, schema):
    # Historical GET/list use the stored JSON, not an execution cursor.
    # Future/unknown historical fields must survive untouched as well.
    context = {
        "run_kind": "chat_tool_loop",
        "semantic_episode": {"task_id": "historical-task", "future_field": [1, 2]},
        "semantic_events": [{"stage": "historical", "outcome": "recorded"}],
        "semantic_episode_barrier": True,
        "claim_engine_runtime": {
            "schema_version": schema,
            "model_calls": [{"purpose": "research_claim_planning", "attempt": 1}],
            "failures": [{"code": "HistoricalProviderFailure", "phase": "reading"}],
            "future_field": {"original": ["do not rewrite"]},
        },
        "claim_engine_metrics": {
            "search_discovery": {
                "schema_version": "rq1c-search-discovery-v1",
                "outcome": "observability_only",
                "queries": [{"slot_index": 2, "results": [{"url": "https://example.test/"}]}],
            },
        },
        "deep": {
            "execution": {"schema_version": "deep-execution-v1"},
            "seed": {"schema_version": "deep-seed-v1"},
            "notes": [{"text": "historical note"}],
        },
    }
    repo = WebLookupRepository(RuntimeDatabase(tmp_path / "historical.db"))
    run = repo.create(WebLookupRun(query="historical", research_context=context))
    for restored in (repo.get(run.id), repo.list(limit=10)[0]):
        assert restored is not None
        assert restored.id == run.id
        for key, value in context.items():
            assert restored.research_context[key] == value
