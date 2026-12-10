"""Shared optional-reader admission and budget contracts, independent of transport."""

import pytest

from src.web.research.chain_executor import ChainStepResult
from src.web.research.read_escalation import (
    HTTP_MIN_HARD_SECONDS_ENV,
    HTTP_RUN_ENVELOPE_ENV,
    TIER_BROWSER,
    TIER_HTTP,
    charge_run_envelope,
    reset_run_envelope,
    run_envelope_spent_ms,
    wigolo_http_execution_plan,
)
from src.web.research.retrieval_backends import FORBIDDEN_AUTHORITY_FIELDS


@pytest.fixture(autouse=True)
def _fresh_budget(monkeypatch):
    monkeypatch.delenv(HTTP_MIN_HARD_SECONDS_ENV, raising=False)
    monkeypatch.delenv(HTTP_RUN_ENVELOPE_ENV, raising=False)
    reset_run_envelope(TIER_HTTP)
    reset_run_envelope(TIER_BROWSER)
    yield
    reset_run_envelope(TIER_HTTP)
    reset_run_envelope(TIER_BROWSER)


@pytest.mark.parametrize(
    "headroom,envelope,minimum,allowed,reason,layer,timeout",
    [
        (40.0, 3000.0, 3.0, True, "", "", 3.0),
        (1.0, 3000.0, 3.0, False, "hard_headroom_insufficient", "hard_headroom", 0.0),
        (1.0, 0.0, 3.0, False, "hard_headroom_insufficient", "hard_headroom", 0.0),
        (40.0, 0.0, 3.0, False, "run_envelope_exhausted", "envelope", 0.0),
        (40.0, 1500.0, 3.0, True, "", "", 1.5),
        (2.0, 3000.0, 1.0, True, "", "", 2.0),
        (40.0, 400.0, 3.0, False, "run_envelope_exhausted", "effective_timeout", 0.4),
        (0.5, 3000.0, 0.0, False, "hard_headroom_insufficient", "effective_timeout", 0.5),
        (3.0, 1000.0, 3.0, True, "", "", 1.0),
        (None, 3000.0, 3.0, True, "", "", 3.0),
    ],
)
def test_shared_budget_plan(headroom, envelope, minimum, allowed, reason, layer, timeout):
    plan = wigolo_http_execution_plan(
        hard_seconds_left=headroom,
        envelope_remaining_ms=envelope,
        min_hard_seconds=minimum,
    )
    assert plan.allowed is allowed
    assert plan.deny_reason == reason
    assert plan.deny_layer == layer
    assert plan.effective_timeout_seconds == timeout
    assert run_envelope_spent_ms(TIER_HTTP) == 0.0
    assert run_envelope_spent_ms(TIER_BROWSER) == 0.0


def test_default_plan_uses_live_envelope_and_does_not_debit():
    charge_run_envelope(1500.0, TIER_HTTP)
    charge_run_envelope(300.0, TIER_BROWSER)
    assert wigolo_http_execution_plan(hard_seconds_left=40.0).effective_timeout_seconds == 1.5
    assert run_envelope_spent_ms(TIER_HTTP) == 1500.0
    charge_run_envelope(1500.0, TIER_HTTP)
    plan = wigolo_http_execution_plan(hard_seconds_left=40.0)
    assert plan.allowed is False
    assert plan.deny_reason == "run_envelope_exhausted"
    assert run_envelope_spent_ms(TIER_HTTP) == 3000.0
    assert run_envelope_spent_ms(TIER_BROWSER) == 300.0


def test_explicit_browser_envelope_is_independent_of_http_debits():
    charge_run_envelope(3000.0, TIER_HTTP)
    plan = wigolo_http_execution_plan(hard_seconds_left=40.0, envelope_remaining_ms=2000.0)
    assert plan.allowed is True
    assert plan.effective_timeout_seconds == 2.0
    assert run_envelope_spent_ms(TIER_HTTP) == 3000.0
    assert run_envelope_spent_ms(TIER_BROWSER) == 0.0


def test_chain_step_projection_does_not_grant_authority():
    payload = ChainStepResult(backend="crawl4ai", retrieval_state="success").to_dict()
    assert "candidate_id" not in payload
    assert "chain_step" not in payload
    assert not set(payload).intersection(FORBIDDEN_AUTHORITY_FIELDS)
