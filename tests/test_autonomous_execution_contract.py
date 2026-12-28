"""Frozen contract for one autonomous research execution.

Recovery state, checkpoint ordering and budget settlement are pinned in
``docs/research_quality/AUTONOMOUS_EXECUTION_CONTRACT.md``. These tests cover
the parts the older suites did not: resume annotations, the body-free
continuity snapshot, the single terminal write, the spend-scope identity and
the separate answer-writing deadline.
"""

from __future__ import annotations

import time
from types import SimpleNamespace

from src.tools.persistent_web_agent import (
    ANSWER_GENERATION_RESERVE_SECONDS,
    AUTONOMOUS_RESEARCH_FLAG,
    AutonomousToolBudget,
    DEEP_RESEARCH_PREFIX,
    autonomous_budget,
)
from src.tools.web_agent import WebToolTrace
from src.web.tool_evidence import admit_tool_evidence
from tests.support.autonomous import FakeRunLoop, FakeService, autonomous_agent


def _service(*, cancel: bool = False) -> FakeService:
    return FakeService(
        run=SimpleNamespace(
            id="run-contract",
            research_context={"run_kind": "autonomous_research"},
        ),
        cancel=cancel,
        operation_id="op-contract",
    )


def _read_call(url: str, body: str, read_id: str) -> dict:
    return {
        "name": "web_read",
        "arguments": {"url": url},
        "result": {"ok": True, "url": url, "content": body, "read_id": read_id},
    }


def test_a_resumed_attempt_marks_restored_reads_and_a_changed_question(monkeypatch):
    monkeypatch.setenv(AUTONOMOUS_RESEARCH_FLAG, "1")
    service = _service()
    loop = FakeRunLoop()
    resume_trace = {
        "run_id": service.run.id,
        "query": "old question about OMEGA",
        "calls": [_read_call("https://docs.example/a", "previous body", "R01")],
        "stop_reason": "deadline",
    }

    trace = autonomous_agent(loop, service).resolve(
        f"{DEEP_RESEARCH_PREFIX}a different question about DELTA",
        research_intent=True,
        resume_trace=resume_trace,
        resume_requested=True,
    )

    assert trace.run_id == service.run.id
    assert service.created == [], "a resume continues the same run"
    [restored] = trace.resume_calls
    assert restored["resumed"] is True
    assert restored["cross_task"] is True
    assert restored["result"]["resumed"] is True

    prompt = loop.messages[0][1]["content"]
    assert "[Continue the interrupted research task]" in prompt
    assert "from a different question are leads only" in prompt


def test_the_same_question_keeps_restored_reads_inside_the_task(monkeypatch):
    monkeypatch.setenv(AUTONOMOUS_RESEARCH_FLAG, "1")
    service = _service()
    loop = FakeRunLoop()
    resume_trace = {
        "run_id": service.run.id,
        "query": "same question",
        "calls": [_read_call("https://docs.example/a", "previous body", "R01")],
    }

    trace = autonomous_agent(loop, service).resolve(
        f"{DEEP_RESEARCH_PREFIX}same question",
        research_intent=True,
        resume_trace=resume_trace,
        resume_requested=True,
    )

    [restored] = trace.resume_calls
    assert restored["cross_task"] is False
    prompt = loop.messages[0][1]["content"]
    assert "Stored reads belong to this task" in prompt


def test_the_continuity_snapshot_has_no_page_bodies():
    gate = AutonomousToolBudget(
        lambda name, arguments: {
            "ok": True,
            "url": arguments["url"],
            "content": "full body " * 200,
            "title": "Page",
        },
        autonomous_budget(deep=False),
        time.monotonic() + 60.0,
    )
    result = gate("web_read", {"url": "https://docs.example/a"})

    continuity = gate.continuity_state()

    assert "content" not in str(continuity)
    assert continuity["sources"][0]["reads"][0]["read_id"] == result["read_id"]
    hydrated = gate.hydrate_calls(
        [
            {
                "name": "web_read",
                "arguments": {"url": "https://docs.example/a"},
                "result": {"read_id": result["read_id"], "content": "preview"},
            }
        ]
    )
    assert hydrated[0]["result"]["content"] == "full body " * 200


def test_an_unusable_read_is_exploration_not_answer_evidence():
    gate = AutonomousToolBudget(
        lambda name, arguments: {
            "ok": True,
            "url": arguments["url"],
            "title": "Challenge",
            "content": "Please enable JavaScript to continue.",
        },
        autonomous_budget(deep=False),
        time.monotonic() + 60.0,
    )
    result = gate("web_read", {"url": "https://docs.example/challenge"})

    assert result["read_usable"] is False
    assert result["answer_eligible"] is False
    call = {
        "name": "web_read",
        "arguments": {"url": "https://docs.example/challenge"},
        "result": result,
    }
    admitted, rejected = admit_tool_evidence([call], require_discovery=False)

    assert admitted == []
    assert rejected == [
        {"url": "https://docs.example/challenge", "reason": "not_answer_eligible"}
    ]
    trace = WebToolTrace(
        calls=(call,), evidence_calls=tuple(admitted), require_discovery=False
    )
    assert trace.used is False


def test_a_short_but_normal_read_remains_answer_evidence():
    body = "Dependency injection keeps construction outside the caller."
    gate = AutonomousToolBudget(
        lambda name, arguments: {
            "ok": True,
            "url": arguments["url"],
            "title": "Short note",
            "content": body,
        },
        autonomous_budget(deep=False),
        time.monotonic() + 60.0,
    )
    result = gate("web_read", {"url": "https://docs.example/note"})

    assert result["read_usable"] is True
    assert "answer_eligible" not in result
    call = {
        "name": "web_read",
        "arguments": {"url": "https://docs.example/note"},
        "result": result,
    }
    admitted, rejected = admit_tool_evidence([call], require_discovery=False)

    assert [row["result"]["content"] for row in admitted] == [body]
    assert rejected == []
    trace = WebToolTrace(
        calls=(call,), evidence_calls=tuple(admitted), require_discovery=False
    )
    assert trace.used is True


def test_a_cancelled_run_ends_with_one_terminal_write(monkeypatch):
    monkeypatch.setenv(AUTONOMOUS_RESEARCH_FLAG, "1")
    service = _service(cancel=True)

    class CancellingLoop(FakeRunLoop):
        def __call__(self, messages, **kwargs):
            kwargs["on_round"]([_read_call("https://docs.example/a", "body", "R01")])
            kwargs["stop_state"]["reason"] = "cancelled"
            return [_read_call("https://docs.example/a", "body", "R01")]

    trace = autonomous_agent(CancellingLoop(), service).resolve(
        "research topic", research_intent=True
    )

    flags = [row[1]["final"] for row in service.traces]
    assert flags == [False, True]
    assert service.traces[-1][1]["stop_reason"] == "user_cancelled"
    assert trace.error.startswith("ResearchCancelled")
    assert service.cancelled == []


def test_a_raising_loop_still_writes_one_terminal_trace(monkeypatch):
    monkeypatch.setenv(AUTONOMOUS_RESEARCH_FLAG, "1")
    service = _service()

    class BrokenLoop(FakeRunLoop):
        def __call__(self, messages, **kwargs):
            raise RuntimeError("provider exploded")

    trace = autonomous_agent(BrokenLoop(), service).resolve(
        "research topic", research_intent=True
    )

    flags = [row[1]["final"] for row in service.traces]
    assert flags == [True]
    assert service.traces[0][1]["stop_reason"] == ""
    assert "provider exploded" in trace.error


def test_the_spend_scope_binds_the_run_and_the_operation(monkeypatch):
    monkeypatch.setenv(AUTONOMOUS_RESEARCH_FLAG, "1")
    monkeypatch.setenv("LLM_SPEND_EXPERIMENT_ID", "contract-test")
    service = _service()
    seen: dict[str, str] = {}

    class ScopeLoop(FakeRunLoop):
        def __call__(self, messages, **kwargs):
            from src.llm_spend_guard import current_scope

            scope = current_scope()
            seen.update(
                run_id=scope.run_id if scope else "",
                operation_id=scope.operation_id if scope else "",
                purpose=scope.purpose if scope else "",
                experiment=scope.experiment if scope else "",
            )
            return []

    autonomous_agent(ScopeLoop(), service).resolve("research topic", research_intent=True)

    assert seen == {
        "run_id": "run-contract",
        "operation_id": "op-contract",
        "purpose": "autonomous_research",
        "experiment": "contract-test",
    }


def test_the_answer_window_is_separate_from_the_retrieval_window(monkeypatch):
    monkeypatch.setenv(AUTONOMOUS_RESEARCH_FLAG, "1")
    before = time.monotonic()

    trace = autonomous_agent(FakeRunLoop(), _service()).resolve(
        "research topic", research_intent=True
    )

    retrieval = autonomous_budget(deep=False).max_seconds
    expected = before + retrieval + ANSWER_GENERATION_RESERVE_SECONDS
    assert trace.answer_deadline is not None
    assert abs(trace.answer_deadline - expected) < 10.0
