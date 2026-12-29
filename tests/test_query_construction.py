"""Historical bad-query fixtures at the live planner input boundary.

The autonomous planner is model-directed. These offline tests verify the
original requests, relevant context and construction instructions reach it;
they do not establish the quality of generated queries.
"""

from __future__ import annotations

import pytest

from src.tools.persistent_web_agent import AUTONOMOUS_RESEARCH_FLAG
from tests.support.autonomous import FakeRunLoop, autonomous_agent

# (label, original question, bad historical claim surface).
AUDIT_FIXTURES = (
    (
        "docker-pull-rate",
        "According to Docker's current official documentation, what pull-rate limits "
        "apply to unauthenticated users and authenticated Personal users on Docker Hub?",
        "pull-rate limits apply unauthenticated users authenticated Personal users on Docker Hub",
    ),
    (
        "postgresql-oldest-version",
        "What is the oldest supported major version of PostgreSQL that has not reached "
        "end of life as of 2026?",
        "oldest supported major version reach end life 2026",
    ),
    (
        "bank-rate-mpc",
        "What is the current Bank Rate set at the most recent Bank of England Monetary "
        "Policy Committee decision?",
        "Bank Rate was set at recent Bank England Monetary Policy Committee decision",
    ),
    (
        "fragment-date",
        "On what date was that decision announced?",
        "on date was that decision announced",
    ),
    (
        "fragment-month",
        "What period does it cover by month?",
        "month it cover",
    ),
)


@pytest.mark.parametrize(("label", "question", "claim_text"), AUDIT_FIXTURES)
def test_historical_bad_query_cases_reach_live_planner(
    monkeypatch, label: str, question: str, claim_text: str
) -> None:
    monkeypatch.setenv(AUTONOMOUS_RESEARCH_FLAG, "1")
    loop = FakeRunLoop()
    autonomous_agent(loop).resolve(question, research_intent=True)
    system, user = loop.messages[0]
    assert question in user["content"], label
    assert "entity anchors" in system["content"]
    assert "standalone expression, not a grammar fragment" in system["content"]
    assert "stack of generic source suffixes" in system["content"]
    assert "if the subject is unknown, state the missing anchor" in system["content"]
    # Old internal claim fragments are audit data, not injected search plans.
    assert claim_text not in user["content"]


def test_reference_only_request_receives_authorized_context(monkeypatch):
    monkeypatch.setenv(AUTONOMOUS_RESEARCH_FLAG, "1")
    loop = FakeRunLoop()
    question = AUDIT_FIXTURES[3][1]
    context = "user: " + AUDIT_FIXTURES[2][1]
    autonomous_agent(loop).resolve(
        question, research_intent=True, conversation_context=context,
        history_allowed=True,
    )
    system, user = loop.messages[0]
    # The authorized context has one budgeted copy. Repeating an unbudgeted
    # tail in the user message would undo context fitting on long threads.
    assert system["content"].count(context) == 1
    assert context not in user["content"]
    assert question in user["content"]
    assert "Resolve references using the user's" in system["content"]
    assert "authorized context" in system["content"]
