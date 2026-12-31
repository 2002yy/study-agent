"""Offline, isolated, single-attempt Flash receipt and budget checks."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import sqlite3
from types import SimpleNamespace as NS

import pytest

from src import llm_client, llm_spend_guard as guard
from src.infrastructure.sqlite.database import RuntimeDatabase
from src.infrastructure.sqlite.spend_ledger import FLASH_BUDGET, SpendLedger, SpendCapExceeded
from src.infrastructure.sqlite.spend_settlement import SpendSettlementRepository, SettlementIdentityRejected
from src.llm_flash_receipt import FlashReceipt
from tests.support.spend import clean_spend_environment

MODEL = "deepseek-flash"
EXP = "new-budget"
CLIENT = NS(base_url="https://api.deepseek.com/v1/", max_retries=0)
USAGE = dict(prompt_tokens=100, completion_tokens=10, total_tokens=110,
             prompt_cache_hit_tokens=81, prompt_cache_miss_tokens=19)


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    yield from clean_spend_environment(monkeypatch)


@pytest.fixture
def db(monkeypatch, tmp_path):
    path = tmp_path / "experiment.sqlite"
    RuntimeDatabase(path).initialize()
    for name, value in {
        "LEDGER_DB": str(path), "CAP_CNY": "0.01", "EXPERIMENT_CAP_CNY": "0.01",
        "EXPERIMENT_ID": EXP, "INPUT_CNY_PER_MTOK": "2", "OUTPUT_CNY_PER_MTOK": "8",
    }.items():
        monkeypatch.setenv("LLM_SPEND_" + name, value)
    with guard.spend_scope(run_id="run", experiment=EXP):
        yield path


def hold(key="one", attempts=1):
    receipt = FlashReceipt()
    guard.reserve_call(prompt_chars=1000, max_tokens=500, attempts=attempts,
                       model=MODEL, request_key=key, receipt=receipt)
    return receipt


def result(ident="resp1", **changes):
    row = dict(model=MODEL, id=ident, usage=USAGE,
               choices=[NS(finish_reason="stop", message=NS(content="ok"))])
    return NS(**{**row, **changes})


def test_real_sdk_boundary_pricing_rounds_up_per_send(db, monkeypatch):
    from src.api.routes.settings_routes import _budget_snapshot

    def create(**kw):
        assert "receipt" not in kw
        assert guard.experiment_spend()["reserved_micros"] > 122
        return result()

    client = NS(**vars(CLIENT), chat=NS(completions=NS(create=create)))
    client.with_options = lambda **_: client
    monkeypatch.setattr(llm_client, "get_client", lambda **_: client)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "unused")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", CLIENT.base_url)
    text = llm_client.chat([{"role": "user", "content": "hi"}], model_profile="flash",
                           provider_profile="deepseek", request_max_retries=0, max_tokens=500)
    assert text == "ok"
    budget = _budget_snapshot()
    assert budget["gross_reserved_micros"] > 122
    assert budget["reserved_micros"] == 122  # ceil(81 * .04) + 19 * 2 + 10 * 8
    assert budget["remaining_micros"] == 9878
    assert guard.spent_cny() == pytest.approx(.000122)


def test_completed_hold_can_be_reused_once_and_survives_restart(db):
    receipt = hold()
    with pytest.raises(guard.SpendLimitExceeded):
        hold("early")
    receipt.observe(result())
    receipt.complete(CLIENT)
    receipt.complete(CLIENT)
    assert receipt.observed_micros == 122
    hold("next")
    assert guard.experiment_spend() == dict(
        gross_reserved_micros=12000, reserved_micros=6122, remaining_micros=3878,
        calls=2, cap_micros=10000,
    )
    guard.reset_spend()
    with pytest.raises(guard.SpendLimitExceeded):
        hold("late")
    assert guard.remaining_budget_cny() == pytest.approx(.003878)
    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute("SELECT amount_micros FROM llm_spend_reservations").fetchall() == [(6000,)] * 2


@pytest.mark.parametrize("changes", [
    {"usage": None}, {"id": ""}, {"model": "another"}, {"choices": []},
    {"usage": {**USAGE, "total_tokens": 109}},
    {"usage": {**USAGE, "completion_tokens": True}},
    {"usage": {**USAGE, "prompt_cache_hit_tokens": -1}},
    {"usage": {**USAGE, "prompt_cache_miss_tokens": None}},
    {"usage": {**USAGE, "prompt_tokens_details": {"cached_tokens": 99}}},
])
def test_no_credit_with_incomplete_or_inconsistent_response(db, changes):
    receipt = hold()
    receipt.observe(result(**changes))
    receipt.complete(CLIENT)
    assert receipt.observed_micros is None
    assert guard.experiment_spend()["reserved_micros"] == 6000


@pytest.mark.parametrize("client", [NS(base_url="https://example.org", max_retries=0),
                                    NS(base_url=CLIENT.base_url, max_retries=2)])
def test_unverified_client_keeps_hold(db, client):
    receipt = hold()
    receipt.observe(result())
    receipt.complete(client)
    assert receipt.observed_micros is None
    assert guard.experiment_spend()["reserved_micros"] == 6000


def test_stream_usage_requires_consistent_completion_and_unique_response(db):
    receipt = hold()
    receipt.observe(result(usage=None))
    receipt.observe(result(choices=[]))
    receipt.complete(CLIENT)
    duplicate = hold("dup")
    duplicate.observe(result())
    duplicate.complete(CLIENT)
    assert guard.experiment_spend()["reserved_micros"] == 6122
    assert guard.spent_cny() == pytest.approx(.006122)


@pytest.mark.parametrize("mode", ["stream", "async", "interrupted", "mixed_ids"])
def test_stream_only_credits_a_completed_matching_response(db, monkeypatch, mode):
    chunks = [
        result(choices=[NS(finish_reason="stop", delta=NS(content="answer"))], usage=None),
        result("different" if mode == "mixed_ids" else "resp1", choices=[]),
    ]

    async def stream():
        for chunk in chunks:
            yield chunk

    async def create_async(**kw):
        return stream()

    client = NS(**vars(CLIENT))
    client.with_options = lambda **_: client
    client.chat = NS(completions=NS(create=create_async if mode == "async" else lambda **_: iter(chunks)))
    monkeypatch.setattr(llm_client, "get_client", lambda **_: client)
    monkeypatch.setattr(llm_client, "get_async_client", lambda **_: client)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "unused")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", CLIENT.base_url)
    kwargs = dict(messages=[{"role": "user", "content": "hi"}], provider_profile="deepseek",
                  model_profile="flash", request_max_retries=0, max_tokens=500)

    async def collect():
        return [part async for part in llm_client.async_stream_chat(**kwargs)]

    if mode == "async":
        assert asyncio.run(collect()) == ["answer"]
    else:
        iterator = llm_client.stream_chat(**kwargs)
        assert next(iterator) == "answer"
        if mode == "interrupted":
            iterator.close()
        else:
            assert list(iterator) == []
    totals = guard.experiment_spend()
    assert (totals["reserved_micros"] == 122) == (mode in {"stream", "async"})


def test_failed_observation_write_keeps_full_hold(db, monkeypatch):
    def unavailable(*args, **kw):
        raise sqlite3.OperationalError("busy")

    receipt = hold()
    monkeypatch.setattr(SpendSettlementRepository, "_settle_once", unavailable)
    receipt.observe(result())
    receipt.complete(CLIENT)
    assert receipt.observed_micros is None
    assert guard.experiment_spend()["reserved_micros"] == 6000
    assert guard.spent_cny() == pytest.approx(.006)


def test_retry_allowance_keeps_the_whole_reservation(db):
    receipt = FlashReceipt()
    guard.reserve_call(prompt_chars=100, max_tokens=100, attempts=2,
                       model=MODEL, request_key="retry", receipt=receipt)
    receipt.observe(result())
    receipt.complete(CLIENT)
    assert guard.experiment_spend()["reserved_micros"] == 2000


def test_old_budget_never_changes_even_with_identical_flash_prices(db):
    ledger = SpendLedger(db)
    legacy = guard._pricing_fingerprint().removeprefix(FLASH_BUDGET)
    ledger.ensure_experiment(EXP, cap_micros=10000, pricing_fingerprint=legacy, now="start")
    receipt = hold()
    receipt.observe(result())
    receipt.complete(CLIENT)
    assert ledger.experiment_budget(EXP).pricing_fingerprint == legacy
    assert ledger.experiment_spend(EXP)["reserved_micros"] == 6000


def test_audit_only_observations_cannot_buy_budget(db):
    hold()
    repo = SpendSettlementRepository(db)
    kwargs = dict(outcome="settled", cost_basis="measured_usage", cost_micros=1, observed_at=guard._utc_now())
    with pytest.raises(SettlementIdentityRejected):
        repo.settle(EXP, "one", evidence_ref="provider_result:one#" + FLASH_BUDGET + "a"*64, **kwargs)
    repo.settle(EXP, "one", evidence_ref="provider_result:one#other", **kwargs)
    assert guard.experiment_spend()["reserved_micros"] == 6000


def test_overrun_blocks_later_admission_even_after_restart(db):
    receipt = hold()
    receipt.observe(result(usage={**USAGE, "completion_tokens": 1000, "total_tokens": 1100}))
    receipt.complete(CLIENT)
    guard.reset_spend()
    with pytest.raises(guard.SpendAdmissionRefused, match="cost_upper_bound_invalidated"):
        hold("second")


def test_concurrent_connections_cannot_double_use_same_headroom(db):
    receipt = hold()
    receipt.observe(result())
    receipt.complete(CLIENT)

    def try_reserve(n):
        try:
            SpendLedger(db).reserve(EXP, request_key=str(n), amount_micros=5000, model=MODEL,
                                    purpose="test", identity="other", now="later")
            return True
        except SpendCapExceeded:
            return False

    with ThreadPoolExecutor(max_workers=5) as pool:
        assert sum(pool.map(try_reserve, range(5))) == 1
    assert guard.experiment_spend()["remaining_micros"] == 4878


@pytest.fixture
def process_budget(monkeypatch):
    monkeypatch.setenv("LLM_SPEND_CAP_CNY", "4")
    monkeypatch.setenv("LLM_SPEND_INPUT_CNY_PER_MTOK", "2")
    monkeypatch.setenv("LLM_SPEND_OUTPUT_CNY_PER_MTOK", "8")
    assert not guard.experiment_id()


def test_process_flash_reuses_unused_window_only_after_verified_completion(process_budget):
    for index in range(4):
        receipt = FlashReceipt()
        guard.reserve_call(prompt_chars=1000, max_tokens=393216, attempts=1,
                           model=MODEL, receipt=receipt)
        with pytest.raises(guard.SpendLimitExceeded):
            guard.reserve_call(prompt_chars=1000, max_tokens=393216, attempts=1, model=MODEL)
        receipt.observe(result(ident=f"response-{index}"))
        receipt.complete(CLIENT)
        assert guard.spent_cny() == pytest.approx((index + 1) * .000122)


def test_process_flash_does_not_credit_replayed_or_obsolete_receipts(process_budget):
    first, replay = hold(), hold()
    for receipt in (first, replay):
        receipt.observe(result())
        receipt.complete(CLIENT)
    assert guard.spent_cny() == pytest.approx(.006122)
    stale = hold()
    guard.reset_spend()
    hold()
    stale.observe(result(ident="stale"))
    stale.complete(CLIENT)
    assert guard.spent_cny() == pytest.approx(.006)


def test_unverified_process_usage_retries_and_other_prices_keep_hold(process_budget, monkeypatch):
    for receipt, response in [(hold(), result(usage=None)), (hold(attempts=2), result())]:
        receipt.observe(response)
        receipt.complete(CLIENT)
    assert guard.spent_cny() == pytest.approx(.018)
    monkeypatch.setenv("LLM_SPEND_OUTPUT_CNY_PER_MTOK", "10")
    other = hold()
    other.observe(result(ident="another"))
    other.complete(CLIENT)
    assert guard.spent_cny() == pytest.approx(.025)


def test_process_receipt_overrun_prevents_further_sends(process_budget):
    receipt = hold()
    receipt.observe(result(usage={**USAGE, "completion_tokens": 1000, "total_tokens": 1100}))
    receipt.complete(CLIENT)
    with pytest.raises(guard.SpendAdmissionRefused, match="cost_upper_bound_invalidated"):
        hold("second")


def test_concurrent_process_receipts_do_not_release_unfinished_holds(process_budget):
    pending = [hold() for _ in range(12)]

    def settle(item):
        index, receipt = item
        receipt.observe(result(ident=f"response-{index}"))
        receipt.complete(CLIENT)

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(settle, enumerate(pending[:10])))
    assert guard.spent_cny() == pytest.approx(.006 * 2 + .000122 * 10)
