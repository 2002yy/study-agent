"""Regression coverage for retained semantic session, identity and query executor."""

from __future__ import annotations

import json
import time

import pytest

from src.web.research_recovery import recover_public_research
from src.web.semantic_planner import PlanningIdentity
from src.web.semantic_recovery import ResearchEpisode, ResearchSemanticSession


def make_episode(
    *,
    questions: list[dict[str, str]] | None = None,
    attempts: list[dict[str, str]] | None = None,
    leads: list[dict[str, str]] | None = None,
    original: str = "二分查找的边界条件怎么确定",
) -> ResearchEpisode:
    return ResearchEpisode(
        task_id="run-1",
        thread_id="thread-1",
        original_question=original,
        questions=questions or [{"id": "rq-1", "question": "边界条件怎么确定"}],
        attempts=attempts or [],
        source_leads=leads or [],
    )


def decision_payload(
    *,
    intent: str = "CONTINUE_ACTIVE_RESEARCH",
    questions: list[dict[str, str]] | None = None,
    queries: list[dict[str, str]] | None = None,
    constraints: dict[str, str] | None = None,
) -> dict:
    return {
        "task_id": "run-1",
        "intent": intent,
        "subject": "二分查找边界",
        "constraints_delta": constraints or {},
        "unresolved_questions": questions or [{"id": "rq-1", "question": "边界条件怎么确定"}],
        "suggested_next_action": "search official docs",
        "proposed_queries": queries
        if queries is not None
        else [{"rq_id": "rq-1", "query": "二分查找 边界 下界不变式"}],
    }


class Recorder:
    """Fake completion that returns a fixed decision and records the calls."""

    def __init__(self, payload: dict | None = None) -> None:
        self.payload = payload or decision_payload()
        self.calls: list[str] = []

    def __call__(self, *, messages, timeout, task_name) -> str:
        self.calls.append(task_name)
        return json.dumps(self.payload, ensure_ascii=False)


def now() -> float:
    return time.monotonic() + 5.0


def test_semantic_session_returns_model_generated_concept():
    recorder = Recorder(decision_payload(
        intent="NEW_RESEARCH",
        queries=[{"rq_id": "rq-1", "query": "二分查找 下界不变式"}],
    ))
    session = ResearchSemanticSession(
        recorder, deadline=now(), should_cancel=lambda: False,
    )
    decision = session.interpret(make_episode(), "讲讲二分查找", active_task_exists=False)
    assert decision.proposed_queries == [{"rq_id": "rq-1", "query": "二分查找 下界不变式"}]
    assert recorder.calls == ["research_turn_interpretation"]


def test_history_is_only_forwarded_when_the_policy_allows_it():
    seen: list[str] = []

    def completion(*, messages, timeout, task_name) -> str:
        seen.append(messages[1]["content"])
        return json.dumps(decision_payload(), ensure_ascii=False)

    session = ResearchSemanticSession(
        completion, deadline=now(), should_cancel=lambda: False, history_allowed=False,
    )
    session.interpret(make_episode(), "继续", history="用户之前说过：这是我的私人备注内容")
    assert "私人备注内容" not in seen[0]


def test_a_single_session_still_refuses_a_second_interpretation():
    """The reason a fresh session per round is mandatory, stated as a test."""

    recorder = Recorder()
    session = ResearchSemanticSession(
        recorder, deadline=now(), should_cancel=lambda: False
    )
    session.interpret(make_episode(), "讲讲二分查找")
    with pytest.raises(ValueError, match="semantic_call_limit"):
        session.interpret(make_episode(), "再讲讲")


def test_identity_is_stable_and_rejects_nonsense():
    identity = PlanningIdentity("op-1", 2)
    assert identity.key == PlanningIdentity("op-1", 2).key
    assert identity.key != PlanningIdentity("op-1", 3).key
    with pytest.raises(ValueError):
        PlanningIdentity("", 0)
    with pytest.raises(ValueError):
        PlanningIdentity("op-1", -1)


def _episode_with_full_observation() -> ResearchEpisode:
    """Fill every field to the cap ``ResearchEpisode.parse`` itself allows.

    The sizes matter: ``episode_context`` only degrades when the serialised payload exceeds
    ``CONTEXT_CAP``, so an episode that merely looks large proves nothing. These are the
    real ceilings (``original_question`` 4096, ``attempts.query`` 500 / ``outcome`` 100,
    ``source_lead`` ``reason``/``summary`` 300, five leads) paired with a 4096-char
    ``latest_message``; together they overshoot 16000 while leaving the post-degradation
    payload comfortably under it.
    """

    attempts = [{"query": "q" * 500, "outcome": "o" * 100} for _ in range(8)]
    leads = [
        {"url": "https://example.com/" + "a" * 200 + f"/{index}", "status": "o" * 100,
         "reason": "r" * 300, "summary": "s" * 300}
        for index in range(5)
    ]
    return make_episode(attempts=attempts, leads=leads, original="x" * 4096)


def test_oversized_observations_are_omitted_before_model_call():
    session = ResearchSemanticSession(
        Recorder(), deadline=now(), should_cancel=lambda: False,
    )
    session.interpret(_episode_with_full_observation(), "y" * 4096)
    assert session.last_context is not None
    assert "attempts" in session.last_context["omitted"]
    assert "source_leads" in session.last_context["omitted"]
    assert session.last_context["episode"]["attempts"] == []
    assert session.last_context["episode"]["source_leads"] == []


def test_an_expired_deadline_is_refused():
    session = ResearchSemanticSession(
        Recorder(), deadline=time.monotonic() - 1.0, should_cancel=lambda: False,
    )
    with pytest.raises(TimeoutError):
        session.interpret(make_episode(), "继续")


class RecordingGateway:
    """Executor gateway that records the queries it is actually asked to search."""

    def __init__(self) -> None:
        self.queries: list[str] = []

    def search_exact(self, query: str, **_kwargs) -> dict:
        self.queries.append(query)
        return {"status": "ok", "results": []}

    def read(self, url: str, **_kwargs) -> dict:
        return {"ok": False, "url": url, "error": "not needed"}


def test_the_executor_searches_the_supplied_concept():
    user_turn = "二分查找怎么写"
    concept = "下界不变式"
    assert concept not in user_turn
    gateway = RecordingGateway()
    recover_public_research(
        gateway, user_turn,
        query_plan=[{"rq_id": "rq-1", "query": f"二分查找 {concept} 循环终止"}],
    )
    assert gateway.queries, "the executor never searched"
    assert any(concept in query for query in gateway.queries), gateway.queries
