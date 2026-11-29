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

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setattr(
        "src.llm_client.get_client",
        lambda **_kwargs: SimpleNamespace(
            chat=SimpleNamespace(completions=Completions())
        ),
    )
    monkeypatch.setattr(
        "src.llm_client.get_model_name",
        lambda *_args, **_kwargs: "test-model",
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
