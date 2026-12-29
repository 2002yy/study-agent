"""Offline checks for the common Flash answer allowance across all transports."""

from types import SimpleNamespace

import pytest

from src import llm_client, llm_spend_guard
from src.application import chat_service
from src.application.admitted_chat import _estimate_cost
from src.application.conversation_decision_admission import SqliteDecisionAdmission
from src.interactive_history import INTERACTIVE_CAPABILITY_MARKER


@pytest.fixture
def sizing(monkeypatch):
    monkeypatch.setenv("LLM_SPEND_INPUT_CNY_PER_MTOK", "2")
    monkeypatch.setenv("LLM_SPEND_OUTPUT_CNY_PER_MTOK", "8")
    monkeypatch.setattr(chat_service, "_configured_llm_provider", lambda: "deepseek")
    settings = SimpleNamespace(flash_model="deepseek-v4-flash", base_url="https://api.deepseek.com")
    monkeypatch.setattr(llm_client, "get_provider_settings", lambda *args: settings)
    service = object.__new__(chat_service.ChatService)
    service.dependencies = SimpleNamespace(chat_max_tokens=lambda _: 8192)
    prepared = SimpleNamespace(
        turn=SimpleNamespace(user_message="hi"), route={"model_profile": "flash"},
        runtime_modes=SimpleNamespace(performance_mode="standard"), answer_validation={},
        messages=[{"role": "user", "content": "hi"}],
    )
    return service, prepared


def test_native_image_cost_does_not_count_the_base64_as_text(sizing, monkeypatch):
    service, prepared = sizing
    monkeypatch.setattr(service, "_chat_settlement_admission", lambda _: None)
    monkeypatch.setattr(llm_spend_guard, "remaining_budget_cny", lambda: 0.5)
    prepared.messages[0]["content"] = [
        {"type": "text", "text": "hi"},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64," + "A" * 1000000}},
    ]
    assert 60000 < service._answer_max_tokens(prepared) < 62500


def test_strict_answer_keeps_quota_for_the_binder(sizing, monkeypatch, tmp_path):
    service, prepared = sizing
    logical = SqliteDecisionAdmission(
        tmp_path / "quota.db", max_calls=6, max_prompt_chars=120000, max_output_tokens=12000,
    )
    admission = SimpleNamespace(logical=logical, attempts=1, model="deepseek-v4-flash")
    monkeypatch.setattr(service, "_chat_settlement_admission", lambda _: admission)
    monkeypatch.setattr(llm_spend_guard, "remaining_budget_cny", lambda: 1.0)
    monkeypatch.setenv("RESEARCH_PUBLICATION_MODE", "strict")
    prepared.answer_validation = {"evidence_rows": [{"evidence_id": "read1"}]}
    tokens = service._answer_max_tokens(prepared)
    assert tokens == 8400
    assert logical.reserve("answer", 100, tokens) == "reserved"
    assert logical.reserve("binding", 100, 3600) == "reserved"


@pytest.mark.parametrize("attempts,balance", [(1, 1.0), (1, 0.05), (3, 0.05)])
def test_answer_fits_active_admission_and_existing_usage(sizing, monkeypatch, tmp_path, attempts, balance):
    service, prepared = sizing
    logical = SqliteDecisionAdmission(
        tmp_path / "quota.db", max_calls=6, max_prompt_chars=120000, max_output_tokens=12000,
    )
    logical.reserve("prior", 100, 1000)
    admission = SimpleNamespace(logical=logical, attempts=attempts, model="deepseek-v4-flash")
    monkeypatch.setattr(service, "_chat_settlement_admission", lambda _: admission)
    monkeypatch.setattr(llm_spend_guard, "remaining_budget_cny", lambda: balance)
    prepared.messages.insert(0, {"role": "system", "content": INTERACTIVE_CAPABILITY_MARKER})
    tokens = service._answer_max_tokens(prepared)
    assert logical.remaining_output_tokens() == 11000
    assert 1 < tokens <= 11000
    cost = _estimate_cost(admission, prepared.messages, tokens, admission.model)[2]
    assert cost(tokens) <= round(balance * 1_000_000)
    if balance == 1.0:
        assert tokens == 11000
    else:
        assert cost(tokens + 2) > round(balance * 1_000_000)
