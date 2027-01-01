"""Fixture-free checks for chat's read-backed publication boundary."""

from __future__ import annotations

from types import SimpleNamespace

from src.application import chat_service
from src.application.chat_research_publication import (
    THINKING_DISABLED_EXTRA_BODY,
    _answer_attempt_budget,
    _answer_generation_extra_body,
    _question_excerpts,
    _research_intent,
    _route_generation_calls,
    answer_validation_active,
    inline_research_validation_plan,
)


def test_legacy_imports_still_point_to_extracted_policy_functions():
    assert chat_service._answer_attempt_budget is _answer_attempt_budget
    assert chat_service._question_excerpts is _question_excerpts
    assert chat_service.inline_research_validation_plan is inline_research_validation_plan


def test_blocked_generation_has_zero_hidden_reasoning_and_no_extra_attempt():
    prepared = SimpleNamespace(
        answer_validation={"allowed_attempts": 0, "evidence_rows": [{"id": "e"}]},
        rag={}, route={},
    )
    assert _answer_attempt_budget(prepared) == 0
    assert _answer_generation_extra_body(prepared) == THINKING_DISABLED_EXTRA_BODY


def test_pass_generation_preserves_default_policy_and_wide_turn_ceiling(monkeypatch):
    prepared = SimpleNamespace(
        answer_validation={"allowed_attempts": 2, "evidence_rows": [{"id": "e"}]},
        rag={"web_tools": {"semantics": {"model_calls": 4}}},
        route={"answer_generation_calls": 1},
    )
    assert _answer_attempt_budget(prepared) == 2
    monkeypatch.setenv("RESEARCH_ANSWER_BOUNDED_POLICY", "off")
    assert _answer_generation_extra_body(prepared) is None
    monkeypatch.setenv("RESEARCH_ANSWER_BOUNDED_POLICY", "on")
    assert _answer_generation_extra_body(prepared) == THINKING_DISABLED_EXTRA_BODY


def test_reserve_default_is_specific_to_flash_research_and_preserves_operator_choice(monkeypatch):
    prepared = SimpleNamespace(
        answer_validation={"evidence_rows": [{"id": "e"}]},
        rag={"web_tools": {"stop_reason": "spend_reserve"}},
        route={"model_profile": "flash"},
    )
    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    monkeypatch.delenv("RESEARCH_ANSWER_BOUNDED_POLICY", raising=False)
    assert _answer_generation_extra_body(prepared) == {"thinking": {"type": "enabled"}}
    monkeypatch.setenv("RESEARCH_ANSWER_BOUNDED_POLICY", "off")
    assert _answer_generation_extra_body(prepared) == {"thinking": {"type": "enabled"}}
    monkeypatch.setenv("RESEARCH_ANSWER_BOUNDED_POLICY", "on")
    assert _answer_generation_extra_body(prepared) == THINKING_DISABLED_EXTRA_BODY
    monkeypatch.delenv("RESEARCH_ANSWER_BOUNDED_POLICY")
    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "openai")
    assert _answer_generation_extra_body(prepared) is None
    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    prepared.rag["web_tools"]["stop_reason"] = "completed"
    assert _answer_generation_extra_body(prepared) is None
    prepared.rag["web_tools"]["stop_reason"] = "spend_reserve"
    prepared.answer_validation = None
    assert _answer_generation_extra_body(prepared) is None


def test_page_excerpts_find_relevant_body_without_claiming_it_is_verified():
    body = "INTRODUCTION " * 40 + "The verified release date is 2026-11-17."
    spans = _question_excerpts(body, "verified release date")
    assert any("verified release date" in excerpt for excerpt in spans)
    assert len(spans) <= 3
    assert _research_intent({"task_contract": {"task_intent": "research"}})
    assert not _research_intent({"task_contract": {"task_intent": "chat"}})
    assert _route_generation_calls({"answer_generation_calls": "1200"}) == 1000
    assert _route_generation_calls({"answer_generation_calls": "broken"}) == 0


def test_user_denied_web_policy_bypasses_publication_gate():
    prepared = SimpleNamespace(
        route={"external_data_policy": {"web_allowed": False}},
        answer_validation={"evidence_rows": [{"id": "e"}]},
    )
    assert not answer_validation_active(prepared)


def test_unvalidated_chat_uses_provider_thinking_default_even_with_research_override(monkeypatch):
    monkeypatch.setenv("RESEARCH_ANSWER_BOUNDED_POLICY", "on")
    prepared = SimpleNamespace(answer_validation=None, rag={}, route={})
    assert _answer_generation_extra_body(prepared) is None


def test_deep_research_notes_preserve_late_conditions():
    trace = SimpleNamespace(research_coverage=(), continuity_gap="gap",
                            synthesis_review={"draft": "x" * 35000 + "CAVEAT_AT_END"})
    block = chat_service.ChatService._research_work_record(trace)
    assert "CAVEAT_AT_END" in block and "gap" in block


def test_long_continuation_includes_the_actual_stopping_point(monkeypatch):
    command = chat_service.ChatCommand(
        user_input="continue", continuation_of_turn_id="t", partial_reply="HEAD" + "a" * 9000 + "STOPPED HERE",
    )
    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny", lambda: None)
    assert command.partial_reply in chat_service._continuation_instruction(command)
    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "openai")
    assert chat_service._continuation_instruction(command).endswith("STOPPED HERE")


def test_empty_review_is_not_a_writer_record_and_exact_gap_is_not_repeated():
    from src.tools.research_coverage import coverage_summary

    review = {"started": False, "ready": False, "draft": "", "outline": ""}
    trace = SimpleNamespace(research_coverage=(), continuity_gap="", synthesis_review=review)
    assert chat_service.ChatService._research_work_record(trace) == ""
    rows = [{"id": "a", "status": "blocked", "question": "missing_version", "reason": "login"}]
    trace.research_coverage = rows
    trace.continuity_gap = coverage_summary(rows)
    block = chat_service.ChatService._research_work_record(trace)
    assert block.count("Coverage (model assessments") == 1 and "blocked" in block
    trace.continuity_gap = "independent_gap"
    assert "independent_gap" in chat_service.ChatService._research_work_record(trace)
