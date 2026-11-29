"""Answering from a finished ResearchRun must not pay for the research again.

The 2026-11-29 T1 run finished its reading and lost only the final answer. A
retry used to re-run the whole turn, so the fix is an explicit answer-only mode
that consumes the stored run and never touches the search/read path.
"""

from __future__ import annotations

import pytest

from src.api.models.chat import ChatRequest
from src.api.routes.chat_routes import _chat_command
from src.external_data_policy import decide_web_use

from tests.test_chat_search_gating import EXPLICIT_RESEARCH, _policy_service


def test_answer_only_disables_the_web_agent_but_keeps_permission():
    decision = decide_web_use(
        contract={"task_intent": "research", "source_policy": "local_and_web"},
        user_input=EXPLICIT_RESEARCH,
        web_allowed=True,
        answer_only=True,
    )

    assert decision.run_tools is False
    assert decision.reason == "answer_from_existing_research"


def test_answer_only_turn_answers_from_the_supplied_evidence(tmp_path):
    harness = _policy_service(tmp_path)
    evidence = "ARCHIVE EVIDENCE: GPU flow-field details from the stored run"

    from src.application.policy_chat_service import PolicyChatCommand

    prepared = harness.service.start_turn(
        PolicyChatCommand(
            user_input=EXPLICIT_RESEARCH,
            answer_only=True,
            web_context=evidence,
            web_context_run_id="web_lookup_stored",
        )
    )

    # The research path was never entered, so no search or read was paid for.
    assert harness.captured["web_calls"] == 0
    assert prepared.rag["web_tools"]["used"] is False
    assert (
        prepared.rag["web_tools"]["policy_reason"]
        == "answer_from_existing_research"
    )
    # The stored evidence is what the answer is built from.
    assert evidence in prepared.messages[0]["content"]


def test_answer_only_requires_a_research_run_identity():
    with pytest.raises(ValueError, match="web_context_run_id"):
        _chat_command(
            ChatRequest(user_input=EXPLICIT_RESEARCH, answer_only=True),
        )


def test_missing_answer_only_leaves_research_untouched():
    decision = decide_web_use(
        contract={"task_intent": "research", "source_policy": "local_and_web"},
        user_input=EXPLICIT_RESEARCH,
        web_allowed=True,
    )

    assert decision.run_tools is True
