from types import SimpleNamespace

from src.llm_usage import extract_usage, record_usage, reset, snapshot


def test_extracts_openai_and_deepseek_usage_fields():
    openai_usage = SimpleNamespace(
        prompt_tokens=1200,
        completion_tokens=300,
        total_tokens=1500,
        prompt_tokens_details=SimpleNamespace(cached_tokens=400),
        completion_tokens_details=SimpleNamespace(reasoning_tokens=80),
    )
    fields = extract_usage(openai_usage)
    assert fields["prompt_tokens"] == 1200
    assert fields["completion_tokens"] == 300
    assert fields["cached_tokens"] == 400
    assert fields["cache_miss_tokens"] == 800
    assert fields["reasoning_tokens"] == 80
    assert fields["total_tokens"] == 1500

    deepseek = {
        "prompt_tokens": 1000,
        "prompt_cache_hit_tokens": 600,
        "prompt_cache_miss_tokens": 400,
        "completion_tokens": 100,
    }
    dsh = extract_usage(deepseek)
    assert dsh["cached_tokens"] == 600
    assert dsh["cache_miss_tokens"] == 400


def test_usage_snapshot_is_per_run_and_marks_missing_usage():
    reset()
    record_usage(
        {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
        task_name="research",
        seconds=1.5,
        run_id="run-1",
    )
    record_usage(None, task_name="final", seconds=0.5, run_id="run-1")

    first = snapshot("run-1")
    second = snapshot("run-2")

    assert first["calls"] == 2
    assert first["prompt_tokens"] == 100
    assert first["completion_tokens"] == 20
    assert first["seconds"] == 2.0
    assert first["by_task"]["research"]["prompt_tokens"] == 100
    assert first["usage_source"] == "provider_response"
    assert "cost_cny_upper" in first
    assert second["calls"] == 0
    assert second["usage_source"] == "unavailable"


def test_chat_records_provider_usage(monkeypatch):
    from src.llm_client import chat

    response = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content="ok"),
                finish_reason="stop",
            )
        ],
        usage=SimpleNamespace(
            prompt_tokens=100,
            completion_tokens=20,
            total_tokens=120,
        ),
    )

    class Completions:
        def create(self, **_kwargs):
            return response

    # The transport's provider settings read the environment; the usage hookup
    # is what this test proves, so the request is built without them.
    monkeypatch.setattr(
        "src.llm_client.research_structured_output_capabilities",
        lambda *_args, **_kwargs: ("", False),
    )
    monkeypatch.setattr(
        "src.llm_client.get_client",
        lambda **_kwargs: SimpleNamespace(
            chat=SimpleNamespace(completions=Completions())
        ),
    )
    monkeypatch.setattr(
        "src.llm_client._build_request_kwargs",
        lambda **kwargs: {
            "model": "test-model",
            "messages": kwargs["messages"],
            "stream": False,
        },
    )
    reset()

    assert chat([{"role": "user", "content": "x"}], task_name="probe") == "ok"

    snap = snapshot()
    assert snap["calls"] == 1
    assert snap["prompt_tokens"] == 100
    assert snap["completion_tokens"] == 20
    assert snap["by_task"]["probe"]["prompt_tokens"] == 100


def test_a_call_without_usage_is_not_reported_as_observed_usage():
    reset()
    record_usage(None, task_name="probe", seconds=0.2, run_id="run-none")

    snap = snapshot("run-none")

    assert snap["calls"] == 1
    assert snap["usage_calls"] == 0
    assert snap["usage_source"] == "unavailable"
    assert snap["cost_cny_upper"] is None


def test_pricing_tracks_beijing_hours_holidays_and_models():
    from datetime import datetime

    from src.deepseek_cost import estimate_units, is_peak

    def instant(time):
        return datetime.fromisoformat("2026-12-14T" + time + "+08:00")

    for hour in ("09:00", "11:59", "14:00", "17:59"):
        assert is_peak(instant(hour))
    for hour in ("08:59", "12:00", "13:59", "18:00"):
        assert not is_peak(instant(hour))
    assert is_peak(datetime.fromisoformat("2026-12-14T01:00+00:00"))
    for day in ("2026-12-13", "2027-01-01", "2027-02-10"):
        assert not is_peak(datetime.fromisoformat(day + "T10:00+08:00"))
    assert estimate_units("deepseek-flash", instant("19:32"), 263808, 144299, 17781) == 22069916
    assert estimate_units("deepseek-v4-pro", instant("09:00"), 100, 10, 2) == 17400
    assert estimate_units("unlisted", instant("09:00"), 100, 10, 2) is None


def test_process_estimate_does_not_treat_reservations_or_partial_data_as_charges(monkeypatch):
    from src import llm_usage

    reset()
    monkeypatch.setattr("src.deepseek_cost.is_peak", lambda _: False)
    kwargs = {"model": "deepseek-flash", "base_url": "https://api.deepseek.com/v1/"}
    tokens = {"prompt_tokens": 1000, "completion_tokens": 10}
    record_usage({**tokens, "prompt_cache_hit_tokens": 900}, run_id="a", **kwargs)
    assert snapshot("a")["estimated_cost_cny"] == 0.000158
    monkeypatch.setattr("src.deepseek_cost.is_peak", lambda _: True)
    record_usage({**tokens, "prompt_cache_miss_tokens": 100}, run_id="b", **kwargs)
    assert snapshot("b")["estimated_cost_cny"] == 0.000316
    record_usage(tokens, **kwargs)
    record_usage(None, **kwargs)
    record_usage({**tokens, "prompt_cache_hit_tokens": 1001}, **kwargs)
    record_usage({**tokens, "prompt_cache_hit_tokens": 5, "prompt_cache_miss_tokens": 6}, **kwargs)
    record_usage({**tokens, "prompt_cache_hit_tokens": 900}, model="deepseek-flash", base_url="http://localhost")
    data = llm_usage.process_usage()
    assert data["estimated_cost_cny"] == 0.000474
    assert (data["calls"], data["priced_calls"]) == (7, 2)
    assert snapshot()["estimated_cost_cny"] is None
    reset()
    assert llm_usage.process_usage()["estimated_cost_cny"] is None
