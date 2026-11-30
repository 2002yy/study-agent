"""Mid-run steering is a retired deep-engine action, so it must say so."""

from __future__ import annotations

import pytest

from src.application.web_lookup_service import WebLookupService
from src.infrastructure.sqlite.database import RuntimeDatabase
from src.repositories.web_lookup_repository import WebLookupRepository


def _service(tmp_path):
    repository = WebLookupRepository(RuntimeDatabase(tmp_path / "runtime.db"))
    return WebLookupService(repository, object()), repository


def test_an_autonomous_run_refuses_mid_run_steering(tmp_path):
    service, _repository = _service(tmp_path)
    run = service.create(
        "比较 Photoshop 和开源替代品",
        owner_thread_id="thread1",
        owner_turn_id="turn1",
        run_kind="autonomous_research",
        research_mode="deep",
    )

    with pytest.raises(ValueError, match="自主研究暂不支持"):
        service.steer(run.id, content="再考虑 Agent 自动编辑", request_id="req-1")

    # Nothing was stored: the refusal is not a silent no-op behind a receipt.
    current = service.get(run.id)
    steering = (current.research_context.get("deep") or {}).get("steering")
    assert steering in (None, [])


def test_an_old_deep_run_still_stores_its_steering(tmp_path):
    service, _repository = _service(tmp_path)
    run = service.create(
        "比较 Photoshop 和开源替代品",
        owner_thread_id="thread1",
        owner_turn_id="turn1",
        research_mode="deep",
    )

    steered = service.steer(
        run.id, content="再考虑 Agent 自动编辑", request_id="req-1"
    )

    assert steered.research_context["deep"]["steering"][0]["content"] == (
        "再考虑 Agent 自动编辑"
    )
