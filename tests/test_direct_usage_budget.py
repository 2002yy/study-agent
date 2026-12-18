"""No-network transport-to-ledger regression tests for direct DeepSeek usage."""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from src import llm_client as client
from src import llm_spend_guard as guard
from src.infrastructure.sqlite.database import RuntimeDatabase
from src.infrastructure.sqlite.spend_ledger import SpendCapExceeded, SpendLedger
from src.infrastructure.sqlite.spend_settlement import (
    SettlementIdentityRejected, SettlementUnavailable, SpendSettlementRepository,
)
from tests.support.spend import clean_spend_environment, configure_spend_environment

MODEL = "deepseek-flash"
MESSAGES = [{"role": "user", "content": "x" * 1200}]
USAGE = dict(prompt_tokens=100, prompt_cache_hit_tokens=80, prompt_cache_miss_tokens=20,
             completion_tokens=10, total_tokens=110)
# ceil(80 * .04 + 20 * 2 + 10 * 8)
COST = 124


def response(**updates):
    data = {**USAGE, **updates}
    choice = SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content="ok", tool_calls=[]),
                             delta=SimpleNamespace(content="ok"))
    return SimpleNamespace(model=MODEL, usage=data, choices=[choice])


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    yield from clean_spend_environment(monkeypatch, extra_names=("STUDY_AGENT_SETTLEMENT_ADMISSION",))


@pytest.fixture
def sdk(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "offline")
    monkeypatch.setenv("DEEPSEEK_MODEL_FLASH_NAME", MODEL)
    monkeypatch.setenv("DEEPSEEK_MODEL_PRO_NAME", "deepseek-v4-pro")
    database = tmp_path / "test.db"
    RuntimeDatabase(database).initialize()
    configure_spend_environment(monkeypatch, database, experiment="study", cap="0.005")
    monkeypatch.setenv("LLM_SPEND_CAP_CNY", "0.005")
    monkeypatch.setenv("LLM_SPEND_INPUT_CNY_PER_MTOK", "2")
    monkeypatch.setenv("LLM_SPEND_OUTPUT_CNY_PER_MTOK", "8")
    sdk = SimpleNamespace(base_url="https://api.deepseek.com/v1/", max_retries=0,
                          chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **kw: response())))
    sdk.with_options = lambda **kw: sdk
    monkeypatch.setattr(client, "get_model_name", lambda *a, **kw: MODEL)
    monkeypatch.setattr(client, "get_client", lambda **kw: sdk)
    monkeypatch.setattr(client, "get_async_client", lambda **kw: sdk)
    with guard.spend_scope(run_id="run", experiment="study"):
        yield sdk, database


def chat(key="a", **opts):
    return client.chat(MESSAGES, max_tokens=100, request_key=key, request_max_retries=0, **opts)


def test_reconcile_both_limits_without_reusing_request_or_authorization(sdk):
    _, database = sdk
    assert chat() == "ok"
    totals = guard.experiment_spend()
    assert totals["gross_reserved_micros"] > 2500
    assert totals["reserved_micros"] == COST
    assert totals["remaining_micros"] == 5000 - COST
    assert guard.spent_cny() == pytest.approx(COST / 1e6)
    with pytest.raises(guard.SpendLedgerConflict):
        chat()
    with pytest.raises(guard.SpendAuthorizationError):
        guard.authorize_send(experiment_id="study", request_key="a", model=MODEL,
                             prompt_chars=1, max_tokens=1, attempts=1)
    assert chat("b") == "ok"
    other = SpendLedger(database)
    assert other.experiment_spend("study")["reserved_micros"] == COST * 2
    assert guard.spent_cny() == pytest.approx(2 * COST / 1e6)
    guard.reset_spend()
    assert guard.remaining_budget_cny() == pytest.approx((5000 - 2 * COST) / 1e6)


@pytest.mark.parametrize("changes", [
    {"total_tokens": None}, {"total_tokens": 111}, {"prompt_cache_hit_tokens": -1},
    {"completion_tokens": 10.0}, {"prompt_cache_miss_tokens": True},
    {"prompt_cache_hit_tokens": 81}, {"prompt_cache_miss_tokens": None},
    {"prompt_tokens_details": {"cached_tokens": 99}},
])
def test_incomplete_and_inconsistent_receipts_keep_the_hold(sdk, changes):
    sdk[0].chat.completions.create = lambda **kw: response(**changes)
    assert chat() == "ok"
    totals = guard.experiment_spend()
    assert totals["reserved_micros"] > 2500
    with pytest.raises(guard.SpendLimitExceeded):
        chat("b")


@pytest.mark.parametrize("case", ["proxy", "model", "retries", "write_error", "override"])
def test_only_verified_single_send_releases_money(sdk, monkeypatch, case):
    transport, _ = sdk
    reply = response()
    transport.chat.completions.create = lambda **kw: reply
    if case == "proxy":
        transport.base_url = "https://proxy.example.com"
    if case == "model":
        reply.model = "deepseek-v4-pro"
    if case == "retries":
        transport.max_retries = 1
    if case == "write_error":
        def busy(*args, **kwargs):
            raise SettlementUnavailable("busy")
        monkeypatch.setattr(SpendSettlementRepository, "_settle_once", busy)
    assert chat(extra_body={"model": MODEL} if case == "override" else None) == "ok"
    assert guard.experiment_spend()["reserved_micros"] > 2500
    assert guard.spent_cny() > 0.0025


def test_audit_cannot_free_budget_by_copying_transport_receipt(sdk):
    transport, database = sdk
    transport.chat.completions.create = lambda **kw: response(total_tokens=None)
    chat()
    repo = SpendSettlementRepository(database)
    args = dict(outcome="settled", cost_basis="measured_usage", cost_micros=1, observed_at=guard._utc_now())
    with pytest.raises(SettlementIdentityRejected):
        repo.settle("study", "a", evidence_ref="provider_result:a#direct-v1.1.0.0", **args)
    with pytest.raises(SettlementIdentityRejected):
        repo.record_direct_usage("study", "a", nonce=b"forged", cost_micros=1,
                                 receipt="direct-v1.1.0.0", observed_at=guard._utc_now())
    repo.settle("study", "a", evidence_ref="provider_result:a#other", **args)
    assert guard.experiment_spend()["reserved_micros"] > 2500


def test_concurrent_receipt_delivery_releases_just_once(sdk):
    first = guard.DirectUsage()
    with guard.spend_scope(run_id="other", experiment="study"):
        guard.reserve_call(prompt_chars=1000, max_tokens=50, model=MODEL, direct_usage=first)
    with ThreadPoolExecutor(max_workers=6) as worker:
        list(worker.map(lambda _: first.complete(sdk[0], response()), range(16)))
    assert guard.experiment_spend()["reserved_micros"] == COST
    assert guard.spent_cny() == pytest.approx(COST / 1e6)


@pytest.mark.parametrize("broken", [True, False])
def test_stream_requires_normal_exit_with_terminal_usage(sdk, broken):
    def chunks():
        yield response()
        if broken:
            raise ConnectionError("disconnected")
    sdk[0].chat.completions.create = lambda **kw: chunks()
    stream = client.stream_chat(MESSAGES, max_tokens=100, request_max_retries=0)
    if broken:
        with pytest.raises(RuntimeError):
            list(stream)
        assert guard.experiment_spend()["reserved_micros"] > 2500
    else:
        assert list(stream) == ["ok"]
        assert guard.experiment_spend()["reserved_micros"] == COST


def test_async_stream_final_usage(sdk):
    async def chunks():
        yield response()
    async def create(**kw):
        return chunks()
    async def collect():
        return [t async for t in client.async_stream_chat(MESSAGES, max_tokens=100, request_max_retries=0)]
    sdk[0].chat.completions.create = create
    assert asyncio.run(collect()) == ["ok"]
    assert guard.experiment_spend()["reserved_micros"] == COST


def test_next_research_round_can_use_released_funds_without_spending_answer_reserve(sdk, monkeypatch):
    from tests.test_llm_tool_loop_continuation import _tool_call, _tools

    for name in ("LLM_SPEND_EXPERIMENT_CAP_CNY", "LLM_SPEND_CAP_CNY"):
        monkeypatch.setenv(name, "0.007")
    step = _tool_call()
    step.model = MODEL
    step.usage = USAGE
    results = iter([step, response()])
    sdk[0].chat.completions.create = lambda **kwargs: next(results)
    stop = {}
    calls = client.run_tool_loop(
        MESSAGES, tools=_tools(), execute_tool=lambda *_: {"ok": True},
        request_max_retries=0, max_model_calls=3, stop_state=stop,
        round_max_tokens=lambda: 100, spend_reserve_cny=0.001,
    )
    assert len(calls) == 1
    assert stop["reason"] == "completed" and stop["model_calls"] == 2
    totals = guard.experiment_spend()
    assert totals["gross_reserved_micros"] > 7000
    assert totals["reserved_micros"] == 2 * COST
    assert guard.remaining_budget_cny() > 0.001


def test_concurrent_writers_cannot_use_released_money_twice(sdk):
    _, database = sdk
    chat()

    def attempt(n):
        try:
            SpendLedger(database).reserve(
                "study", request_key=f"other-{n}", amount_micros=4500,
                purpose="chat:test", model=MODEL, identity="other", now=guard._utc_now(),
            )
            return True
        except SpendCapExceeded:
            return False

    with ThreadPoolExecutor(max_workers=6) as pool:
        assert sum(pool.map(attempt, range(12))) == 1
    totals = guard.experiment_spend()
    assert totals["reserved_micros"] == 4500 + COST
    assert totals["reconciled_micros"] == COST


def test_cancelled_stream_keeps_entire_hold(sdk):
    sdk[0].chat.completions.create = lambda **kw: iter([response()])
    stream = client.stream_chat(MESSAGES, max_tokens=100, request_max_retries=0, should_cancel=lambda: True)
    assert list(stream) == []
    assert guard.experiment_spend()["reserved_micros"] > 2500


def test_prior_run_usage_cannot_release_new_process_holds(sdk):
    usage = guard.DirectUsage()
    guard.reserve_call(prompt_chars=1000, max_tokens=50, model=MODEL, direct_usage=usage)
    guard.reset_spend()
    guard.reserve_call(prompt_chars=1000, max_tokens=50, model=MODEL, request_key="new")
    before = guard.spent_cny()
    usage.complete(sdk[0], response())
    assert guard.spent_cny() == before
    assert guard.experiment_spend()["reserved_micros"] >= 4800


def test_bounded_peak_pricing_of_previous_motion_run(sdk, monkeypatch):
    # Aggregate usage only. This bounds the sum of per-send rounding,
    # without inventing a split of the 12 observed responses.
    for name in ("LLM_SPEND_EXPERIMENT_CAP_CNY", "LLM_SPEND_CAP_CNY"):
        monkeypatch.setenv(name, "3")
    usage = guard.DirectUsage()
    guard.reserve_call(prompt_chars=257111, max_tokens=2896, model=MODEL, direct_usage=usage)
    usage.complete(sdk[0], response(
        prompt_tokens=257111, prompt_cache_hit_tokens=217600, prompt_cache_miss_tokens=39511,
        completion_tokens=2896, total_tokens=260007,
    ))
    totals = guard.experiment_spend()
    assert totals["reconciled_micros"] == 110894
    assert 2283296 - (totals["reconciled_micros"] + 11) == 2172391


def test_sdk_parses_provider_usage_and_settings_expose_only_aggregates(sdk, monkeypatch):
    import httpx
    from openai import OpenAI

    from src.api.routes.settings_routes import _budget_snapshot

    def serve(request):
        assert request.url.host == "api.deepseek.com"
        assert b"direct_usage" not in request.content
        return httpx.Response(200, json={
            "id": "offline", "model": MODEL, "object": "chat.completion", "created": 1,
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": "ok"}}],
            "usage": {**USAGE, "prompt_tokens_details": {"cached_tokens": 80}},
        })

    with OpenAI(base_url="https://api.deepseek.com", api_key="offline",
                http_client=httpx.Client(transport=httpx.MockTransport(serve))) as transport:
        monkeypatch.setattr(client, "get_client", lambda **kw: transport)
        assert chat() == "ok"
    snapshot = _budget_snapshot()
    assert snapshot["reconciled_micros"] == COST
    assert snapshot["remaining_micros"] == 5000 - COST
    assert set(snapshot) == {"calls", "cap_micros", "scope", "reserved_micros",
                             "remaining_micros", "gross_reserved_micros", "reconciled_micros"}


def test_process_only_cap_still_accounts_for_success_and_unresolved_sends(sdk, monkeypatch):
    monkeypatch.delenv("LLM_SPEND_EXPERIMENT_ID")
    assert chat() == "ok"
    assert guard.spent_cny() == pytest.approx(COST / 1e6)
    sdk[0].chat.completions.create = lambda **kw: response(total_tokens=None)
    assert chat("b") == "ok"
    assert guard.spent_cny() > 0.0025
    with pytest.raises(guard.SpendLimitExceeded):
        chat("c")


def test_answer_headroom_uses_the_tighter_limit_even_after_reconciliation(sdk, monkeypatch):
    monkeypatch.setenv("LLM_SPEND_CAP_CNY", "0.004")
    assert chat() == "ok"
    assert guard.experiment_spend()["remaining_micros"] == 5000 - COST
    assert guard.remaining_budget_cny() == pytest.approx((4000 - COST) / 1e6)
