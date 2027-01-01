"""Tool-loop lifecycle: hard deadline, partial evidence, model-call cap."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from tests.support.tool_loop import patch_client as _patch_client
from src.llm_client import run_tool_loop


def _tool_call(call_id: str = "c1", name: str = "web_search") -> SimpleNamespace:
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(
            name=name, arguments=json.dumps({"query": "q"})
        ),
    )


def _message(calls=None) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=None, tool_calls=calls or [])
            )
        ]
    )


class FakeCompletions:
    def __init__(self, responses) -> None:
        self.responses = iter(responses)
        self.requests: list[dict] = []

    def create(self, **kwargs):
        self.requests.append(kwargs)
        item = next(self.responses)
        if isinstance(item, Exception):
            raise item
        return item


def _run(monkeypatch, completions, execute, **kwargs):
    _patch_client(monkeypatch, completions)
    kwargs.setdefault("timeout", 5.0)
    return run_tool_loop(
        [{"role": "user", "content": "research"}],
        tools=[{"type": "function", "function": {"name": "web_search"}}],
        execute_tool=execute,
        max_rounds=4,
        **kwargs,
    )


def test_deadline_prevents_any_model_call(monkeypatch):
    completions = FakeCompletions([])
    stop: dict = {}

    evidence = _run(
        monkeypatch,
        completions,
        lambda _name, _args: {"ok": True},
        deadline=10.0,
        clock=lambda: 10.0,
        stop_state=stop,
    )

    assert evidence == []
    assert completions.requests == []
    assert stop["reason"] == "deadline"


def test_deadline_after_a_round_keeps_that_round(monkeypatch):
    clock = [0.0]
    completions = FakeCompletions([_message([_tool_call()])])
    stop: dict = {}

    evidence = _run(
        monkeypatch,
        completions,
        lambda _name, _args: (clock.__setitem__(0, 200.0), {"ok": True})[1],
        deadline=100.0,
        clock=lambda: clock[0],
        stop_state=stop,
    )

    assert len(evidence) == 1
    assert evidence[0]["result"] == {"ok": True}
    assert len(completions.requests) == 1
    assert stop["reason"] == "deadline"
    assert stop["model_calls"] == 1


def test_provider_error_returns_partial_evidence_when_asked(monkeypatch):
    completions = FakeCompletions(
        [_message([_tool_call()]), RuntimeError("provider down")]
    )
    stop: dict = {}

    evidence = _run(
        monkeypatch,
        completions,
        lambda _name, _args: {"ok": True},
        return_partial_on_error=True,
        stop_state=stop,
    )

    assert len(evidence) == 1
    assert stop["reason"] == "provider_error"
    assert "provider down" in stop["error"]


def test_provider_error_still_raises_by_default(monkeypatch):
    completions = FakeCompletions(
        [_message([_tool_call()]), RuntimeError("provider down")]
    )

    with pytest.raises(RuntimeError, match="provider"):
        _run(monkeypatch, completions, lambda _name, _args: {"ok": True})


def test_cancel_during_a_round_keeps_that_round(monkeypatch):
    cancelled = [False]
    completions = FakeCompletions([_message([_tool_call()])])
    stop: dict = {}

    def execute(_name, _args):
        cancelled[0] = True
        return {"ok": True}

    evidence = _run(
        monkeypatch,
        completions,
        execute,
        should_cancel=lambda: cancelled[0],
        return_partial_on_cancel=True,
        stop_state=stop,
    )

    assert len(evidence) == 1
    assert stop["reason"] == "cancelled"


def test_model_call_cap_stops_before_another_request(monkeypatch):
    completions = FakeCompletions([_message([_tool_call()])])
    stop: dict = {}

    evidence = _run(
        monkeypatch,
        completions,
        lambda _name, _args: {"ok": True},
        max_model_calls=1,
        stop_state=stop,
    )

    assert len(evidence) == 1
    assert len(completions.requests) == 1
    assert stop["reason"] == "model_call_budget"


def test_round_checkpoint_callback_receives_evidence(monkeypatch):
    completions = FakeCompletions([
        _message([_tool_call("c1")]),
        _message(),
    ])
    seen: list[list[dict]] = []

    evidence = _run(
        monkeypatch,
        completions,
        lambda _name, _args: {"ok": True},
        on_round=lambda rows: seen.append(rows),
    )

    assert len(evidence) == 1
    assert len(seen) == 1
    assert seen[0][0]["result"] == {"ok": True}


def test_request_timeout_is_clamped_to_the_deadline(monkeypatch):
    clock = [0.0]
    completions = FakeCompletions([_message()])

    _run(
        monkeypatch,
        completions,
        lambda _name, _args: {"ok": True},
        timeout=30.0,
        deadline=5.0,
        clock=lambda: clock[0],
    )

    assert completions.requests[0]["timeout"] == 5.0


def test_cancel_between_tool_groups_keeps_completed_calls(monkeypatch):
    cancelled = [False]
    completions = FakeCompletions([_message([_tool_call("c1"), _tool_call("c2")])])
    stop: dict = {}

    def execute(_name, _args):
        cancelled[0] = True
        return {"ok": True}

    evidence = _run(
        monkeypatch,
        completions,
        execute,
        should_cancel=lambda: cancelled[0],
        return_partial_on_cancel=True,
        stop_state=stop,
    )

    assert [row["result"] for row in evidence] == [{"ok": True}]
    assert stop["reason"] == "cancelled"


def test_cancel_between_tool_groups_still_raises_without_partial(monkeypatch):
    cancelled = [False]
    completions = FakeCompletions([_message([_tool_call("c1"), _tool_call("c2")])])

    def execute(_name, _args):
        cancelled[0] = True
        return {"ok": True}

    with pytest.raises(RuntimeError, match="tool_loop_cancelled"):
        _run(
            monkeypatch,
            completions,
            execute,
            should_cancel=lambda: cancelled[0],
        )


def test_a_text_only_reply_records_what_the_model_said(monkeypatch):
    response = SimpleNamespace(
        choices=[
            SimpleNamespace(
                finish_reason="stop",
                message=SimpleNamespace(content="我先列出子问题，不调用工具。", tool_calls=[]),
            )
        ]
    )
    completions = FakeCompletions([response])
    stop: dict = {}

    evidence = _run(
        monkeypatch,
        completions,
        lambda _name, _args: {"ok": True},
        stop_state=stop,
    )

    assert evidence == []
    assert stop["reason"] == "completed"
    assert stop["final_text"] == "我先列出子问题，不调用工具。"
    assert stop["finish_reason"] == "stop"


def test_an_empty_reply_keeps_its_finish_reason(monkeypatch):
    response = SimpleNamespace(
        choices=[
            SimpleNamespace(
                finish_reason="length",
                message=SimpleNamespace(content="", tool_calls=[]),
            )
        ]
    )
    completions = FakeCompletions([response])
    stop: dict = {}

    evidence = _run(
        monkeypatch,
        completions,
        lambda _name, _args: {"ok": True},
        stop_state=stop,
    )

    assert evidence == []
    assert stop["final_text"] == ""
    assert stop["finish_reason"] == "length"


def test_planner_disables_thinking_when_the_provider_supports_it(monkeypatch):
    completions = FakeCompletions([_message()])

    _run(
        monkeypatch,
        completions,
        lambda _name, _args: {"ok": True},
        provider_profile="deepseek",
    )

    assert completions.requests[0]["extra_body"] == {"thinking": {"type": "disabled"}}


def test_planner_keeps_the_default_transport_for_other_providers(monkeypatch):
    completions = FakeCompletions([_message()])

    _run(
        monkeypatch,
        completions,
        lambda _name, _args: {"ok": True},
        provider_profile="openai",
    )

    assert "extra_body" not in completions.requests[0]


@pytest.mark.parametrize("mode", ["normal", "partial_cancel", "raise_cancel"])
def test_round_tail_checkpoints_once_even_when_checkpoint_fails(monkeypatch, mode):
    cancelled = False
    seen = []
    stop = {}
    completions = FakeCompletions([_message([_tool_call("c1"), _tool_call("c2")])])

    def execute(_name, _args):
        nonlocal cancelled
        cancelled = mode != "normal"
        return {"ok": True}

    def state_provider(rows, next_round):
        seen.append(("state", len(rows), next_round))
        return "next round state"

    def checkpoint(rows):
        seen.append(("checkpoint", len(rows)))
        raise ValueError("checkpoint unavailable")

    def run():
        return _run(
            monkeypatch, completions, execute,
            should_cancel=lambda: cancelled,
            return_partial_on_cancel=mode == "partial_cancel",
            max_model_calls=1,
            state_provider=state_provider,
            on_round=checkpoint,
            stop_state=stop,
        )

    if mode == "raise_cancel":
        with pytest.raises(RuntimeError, match="tool_loop_cancelled"):
            run()
    else:
        evidence = run()
        assert len(evidence) == (2 if mode == "normal" else 1)
    assert seen == (
        [("state", 2, 2), ("checkpoint", 2)]
        if mode == "normal" else [("checkpoint", 1)]
    )
    assert stop["checkpoint_error"] == "ValueError: checkpoint unavailable"
    assert stop["reason"] == ("model_call_budget" if mode == "normal" else "cancelled")
    assert stop["model_calls"] == len(completions.requests) == 1


def test_tool_call_preparation_preserves_wire_arguments_and_result_order(monkeypatch):
    raw = ' { "query": "q" } '
    calls = [
        SimpleNamespace(function=SimpleNamespace(name="web_search", arguments=raw)),
        SimpleNamespace(id="bad-json", function=SimpleNamespace(name="web_search", arguments="{")),
        SimpleNamespace(id="array", function=SimpleNamespace(name="web_search", arguments="[]")),
        SimpleNamespace(id="null", function=SimpleNamespace(name="web_search", arguments="null")),
        SimpleNamespace(id="", function=SimpleNamespace(name="web_search", arguments=None)),
        SimpleNamespace(),
    ]
    completions = FakeCompletions([_message(calls), _message()])
    executed = []

    def execute(name, arguments):
        executed.append((name, arguments))
        return {"ok": True}

    evidence = _run(monkeypatch, completions, execute)
    assert executed == [("web_search", {"query": "q"}), ("web_search", {}), ("", {})]
    assert len(evidence) == len(calls)
    assert evidence[0]["arguments"] == {"query": "q"}
    for row in evidence[1:4]:
        assert row["arguments"] == {}
        assert row["result"]["error"].startswith("invalid_tool_arguments:")
    assert evidence[2]["result"] == evidence[3]["result"] == {
        "error": "invalid_tool_arguments:tool arguments must be an object",
    }
    assert [row["result"] for row in (evidence[0], *evidence[4:])] == [{"ok": True}] * 3
    transcript = completions.requests[1]["messages"]
    assistant = next(message for message in transcript if message["role"] == "assistant")
    expected_ids = ["tool_call_0", "bad-json", "array", "null", "tool_call_4", "tool_call_5"]
    assert [call["id"] for call in assistant["tool_calls"]] == expected_ids
    assert [call["function"]["arguments"] for call in assistant["tool_calls"]] == [
        raw, "{", "[]", "null", "{}", "{}",
    ]
    results = [message for message in transcript if message["role"] == "tool"]
    assert [message["tool_call_id"] for message in results] == expected_ids
    assert [json.loads(message["content"]) for message in results] == [
        row["result"] for row in evidence
    ]


def test_tool_result_projection_keeps_resolved_entries_and_prior_history():
    from src.llm_client import _append_tool_results, _prepare_tool_calls

    calls = [_tool_call("completed"), _tool_call("undispatched"), _tool_call("invalid")]
    calls[2].function.arguments = "[]"
    prepared = _prepare_tool_calls(calls)
    prepared[0]["result"] = {}
    previous = {"name": "prior", "arguments": {}, "result": {"ok": True}}
    evidence = [previous]
    original = {"role": "user", "content": "question"}
    transcript = [original]

    _append_tool_results(
        prepared, SimpleNamespace(content="说明"),
        evidence=evidence, transcript=transcript,
    )

    assert evidence[0] is previous
    assert len(evidence) == 3
    assert evidence[1]["result"] is prepared[0]["result"]
    assert evidence[2]["result"] is prepared[2]["result"]
    assert prepared[1]["result"] is None
    assert transcript[0] is original
    assert [row["role"] for row in transcript] == ["user", "assistant", "tool", "tool"]
    assert transcript[1]["content"] == "说明"
    assert [row["id"] for row in transcript[1]["tool_calls"]] == ["completed", "invalid"]
    assert [row["tool_call_id"] for row in transcript[2:]] == ["completed", "invalid"]
    assert [json.loads(row["content"]) for row in transcript[2:]] == [
        item["result"] for item in evidence[1:]
    ]
    assert transcript[1]["tool_calls"][1]["function"]["arguments"] == "[]"


@pytest.mark.parametrize("finish", ["length", "content_filter"])
def test_incomplete_batch_does_not_dispatch_valid_prefix_or_default_arguments(monkeypatch, finish):
    incomplete = _tool_call("c2", "web_read")
    incomplete.function.arguments = ""
    response = _message([_tool_call(), incomplete])
    response.choices[0].finish_reason = finish
    completions = FakeCompletions([response])
    stop = {}
    result = _run(monkeypatch, completions, lambda *_: pytest.fail("unexpected send"),
                  task_name="autonomous_research", stop_state=stop)
    assert result == [] and len(completions.requests) == 1
    assert stop["finish_reason"] == finish
    assert stop["reason"] == ("access_blocked" if finish == "content_filter" else "unfinished_gap")


def test_incomplete_batch_does_not_overrun_decision_limit(monkeypatch):
    response = _message([_tool_call()])
    response.choices[0].finish_reason = "length"
    completions = FakeCompletions([response])
    stop = {}
    result = _run(monkeypatch, completions, lambda *_: pytest.fail("partial call"),
                  task_name="autonomous_research", stop_state=stop, max_model_calls=1,
                  completion_check=lambda *_: "retry")
    assert not result and len(completions.requests) == 1
    assert stop["reason"] == "model_call_budget" and "No tool" in stop["completion_gap"]
