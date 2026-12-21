"""Only an execution with a live supplement consumer may acknowledge new work."""

from __future__ import annotations

import pytest

from src.application.web_lookup_service import WebLookupService
from src.infrastructure.sqlite.database import RuntimeDatabase
from src.repositories.web_lookup_repository import WebLookupRepository
from src.web.research.research_interaction import interaction_event, steering_answer_instruction
from tests.support.autonomous import autonomous_agent


def _service(tmp_path):
    repository = WebLookupRepository(RuntimeDatabase(tmp_path / "runtime.db"))
    return WebLookupService(repository, object()), repository


def test_legacy_autonomous_run_refuses_mid_run_steering(tmp_path):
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


def test_stale_tab_cannot_stop_queue_or_steer_replacement(tmp_path, monkeypatch):
    service, repo = _service(tmp_path)
    run = service.create("test", research_mode="deep", run_kind="autonomous_research",
                         accept_supplements=True, owner_thread_id="chat", owner_turn_id="turn")
    old = service.begin_tool_trace(run.id)
    with pytest.raises(ValueError, match="not resumable"):
        service.begin_tool_trace(run.id)
    with monkeypatch.context() as patch:
        patch.setattr("src.repositories.web_lookup_repository._operation_is_stale", lambda *_: True)
        with pytest.raises(ValueError, match="暂停"):
            service.steer(run.id, operation_id=old, content="too late")
        new = service.begin_tool_trace(run.id)
    version = service.get(run.id).version
    with pytest.raises(ValueError, match="重新启动"):
        service.steer(run.id, operation_id=old, content="old")
    with pytest.raises(ValueError, match="刷新"):
        repo.queue_followup(run.id, operation_id=old, content="old", request_id="queue_x")
    with pytest.raises(ValueError, match="刷新"):
        service.cancel(run.id, operation_id=old)
    with pytest.raises(ValueError, match="附件"):
        service.steer(run.id, operation_id=new, content="image", attachment_refs=[{"attachment_id": "a"}])
    assert service.get(run.id).version == version
    first = service.cancel(run.id, operation_id=new)
    assert service.cancel(run.id, operation_id=new).version == first.version


def test_short_corrections_share_a_text_budget_without_a_turn_limit(tmp_path):
    service, _ = _service(tmp_path)
    run = service.create("test", research_mode="deep", run_kind="autonomous_research",
                         accept_supplements=True, owner_thread_id="chat", owner_turn_id="turn")
    service.begin_tool_trace(run.id)
    for index in range(12):
        service.steer(run.id, content=f"还要考虑条件 {index}", request_id=f"req_{index}")
    for index in range(7):
        service.steer(run.id, content="x" * 2000, request_id=f"long_{index}")
    with pytest.raises(ValueError, match="过长"):
        service.steer(run.id, content="x" * 2000, request_id="over_budget")
    assert len(service.get(run.id).research_context["deep"]["steering"]) == 19


@pytest.mark.parametrize("timing", ["before", "after", "not_sent"])
def test_only_delivered_supplements_reach_the_next_round_and_never_become_sources(tmp_path, timing):
    service, _ = _service(tmp_path)
    text = "改为只查高负载 LATENCY-95"
    calls = [{"name": "web_read", "arguments": {"url": "https://example.org/a"},
              "result": {"url": "https://example.org/a", "content": "benchmark results", "ok": True}}]

    def loop(messages, **kwargs):
        run = service.latest_owned_by_turn("turn")
        assert run is not None
        context = kwargs["request_context_provider"]
        assert text not in context([])
        if timing == "after":
            kwargs["on_round"](calls)
        receipt = service.steer(run.id, content=text, request_id="req")
        assert service.steer(run.id, content=text, request_id="req").version == receipt.version
        assert interaction_event(receipt)["steering"][0]["status"] == "pending"
        if timing != "after":
            assert text in context([])
        if timing == "before":
            kwargs["on_round"](calls)
        return calls

    trace = autonomous_agent(loop, service).resolve(
        "请深度研究：benchmark", owner_thread_id="chat", owner_turn_id="turn",
        research_intent=True, deep_requested=True,
    )
    assert not trace.error
    saved = service.get(trace.run_id)
    assert len(saved.research_context["deep"]["steering"]) == 1
    status = interaction_event(saved)["steering"][0]["status"]
    instruction = steering_answer_instruction(trace.calls, "")
    assert text in instruction
    assert text not in str(trace.evidence_calls)
    assert text not in saved.source_block
    assert text not in str(saved.research_context["tool_trace"]["calls"])
    if timing == "before":
        assert status == "delivered"
        assert "已交给研究器" in instruction
    else:
        assert status == "late"
        assert saved.status == "partial"
        assert "本轮未执行" in instruction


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
