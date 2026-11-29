"""Every research path reports the provider usage it actually consumed.

The Deep, semantic and autonomous paths bind different spend scopes. A trace
that reports an empty usage dict while the provider did return usage is a
false "unavailable", so each path is checked here.
"""

from __future__ import annotations

from types import SimpleNamespace

from src.llm_usage import record_usage, reset

from tests.test_autonomous_research import FakeRunLoop, FakeService


class UsageRecordingService(FakeService):
    """Records usage under the run id, as the deep pipeline's scope does."""

    def __init__(self, tokens: dict[str, int] | None = None) -> None:
        super().__init__()
        self.tokens = tokens or {
            "prompt_tokens": 900,
            "completion_tokens": 120,
            "total_tokens": 1020,
            "prompt_cache_hit_tokens": 300,
        }

    def execute(self, run_id: str):
        record_usage(
            self.tokens,
            task_name="deep_research",
            seconds=12.0,
            run_id=run_id,
        )
        return super().execute(run_id)


def _agent(service=None):
    from src.tools.persistent_web_agent import PersistentWebToolAgent

    return PersistentWebToolAgent(
        gateway=SimpleNamespace(),
        research_service=service or FakeService(),
        run_loop=FakeRunLoop(),
    )


def test_deep_trace_reports_the_run_bucket_and_seconds(monkeypatch):
    monkeypatch.setenv("WEB_DEEP_BACKEND", "legacy")
    reset("run-auto")

    trace = _agent(UsageRecordingService()).resolve(
        "请深度研究：Godot Jolt 的已知限制"
    )

    assert trace.run_id == "run-auto"
    assert trace.usage["calls"] == 1
    assert trace.usage["prompt_tokens"] == 900
    assert trace.usage["cached_tokens"] == 300
    assert trace.usage["usage_source"] == "provider_response"
    assert trace.usage["attribution"] == "research_run:run-auto"
    assert trace.research_seconds >= 0.0


def test_semantic_trace_falls_back_to_the_turn_bucket_it_ran_inside():
    agent = _agent()
    reset("turn-1")

    record_usage(
        {"prompt_tokens": 400, "completion_tokens": 40, "total_tokens": 440},
        task_name="research_semantic",
        seconds=3.0,
        run_id="turn-1",
    )

    usage = agent._observed_usage("run-with-no-calls", "turn-1")

    assert usage["calls"] == 1
    assert usage["prompt_tokens"] == 400
    # The bucket is the turn's, and the label says so instead of claiming the
    # run id.
    assert usage["attribution"] == "turn:turn-1"


def test_missing_usage_stays_unavailable_instead_of_zero_cost():
    agent = _agent()
    reset("run-empty")

    usage = agent._observed_usage("run-empty", None)

    assert usage["calls"] == 0
    assert usage["usage_source"] == "unavailable"
    assert usage["cost_cny_upper"] is None
