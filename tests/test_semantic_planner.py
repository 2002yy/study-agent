"""Regression coverage for retained planning identity and explicit query plans."""

from __future__ import annotations

import pytest

from src.web.research_recovery import recover_public_research
from src.web.semantic_planner import PlanningIdentity


def test_identity_is_stable_and_rejects_nonsense():
    identity = PlanningIdentity("op-1", 2)
    assert identity.key == PlanningIdentity("op-1", 2).key
    assert identity.key != PlanningIdentity("op-1", 3).key
    with pytest.raises(ValueError):
        PlanningIdentity("", 0)
    with pytest.raises(ValueError):
        PlanningIdentity("op-1", -1)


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
