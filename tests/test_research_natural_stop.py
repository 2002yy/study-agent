"""Exercise the autonomous model loop with local tool and model responses."""
from __future__ import annotations

import pytest

from src.llm_client import run_tool_loop
from src.tools.persistent_web_agent import PersistentWebToolAgent
from tests.support.autonomous import FakeService
from tests.test_llm_tool_loop_continuation import (
    _Client, _claim, _coverage_call, _install, _text_only, _tool_call,
)

URL = "https://example.org/report"
NOTE = "The benchmark reports 20 ms. " + URL


def run(monkeypatch, *responses, readable=True):
    class Gateway:
        def read(self, url, **kwargs):
            return {"ok": True, "url": url, "content": "Latency was 20 ms.", "answer_eligible": readable}

    client = _Client([_tool_call("web_read", f'{{"url":"{URL}"}}'), *responses])
    _install(monkeypatch, client)
    monkeypatch.setenv("WEB_AUTONOMOUS_MAX_MODEL_CALLS", str(len(client.responses)))
    service = FakeService()
    agent = PersistentWebToolAgent(gateway=Gateway(), research_service=service, run_loop=run_tool_loop)
    trace = agent.resolve("Research benchmark latency", research_intent=True)
    assert not trace.error and not client.responses and client.calls == len(responses) + 1
    prompt = client.requests[0]["messages"][0]["content"]
    assert "NO_TOOL_NEEDED" not in prompt and "TOOL_RESEARCH_COMPLETE" not in prompt
    stop = service.traces[-1][1]["continuity"]["research_stop"]
    return trace, stop


@pytest.mark.parametrize("prefix", ["", "RESEARCH_READY: ", "RESEARCH_READY\n\n", "RESEARCH_READY：\r\n"])
@pytest.mark.parametrize("review", [False, True])
def test_one_grounded_reply_needs_no_reformatting_turn(monkeypatch, prefix, review):
    steps = [_text_only("RESEARCH_COMPLETE: preliminary coverage")] if review else []
    trace, stop = run(monkeypatch, *steps, _text_only(prefix + NOTE))
    assert trace.stop_reason == "completed" and not trace.continuity_gap
    assert stop["model_declared_sufficient"] and stop["synthesis_ready"]
    assert trace.synthesis_review["draft"] == NOTE
    assert NOTE not in trace.context_block() and "Latency was 20 ms." in trace.context_block()


def test_recall_advice_does_not_block_a_targeted_recheck_or_force_another_turn(monkeypatch):
    from tests.support.autonomous import FakeRunLoop, autonomous_agent

    loop = FakeRunLoop()
    autonomous_agent(loop).resolve("Research benchmark latency", research_intent=True)
    state = loop.kwargs[0]["state_provider"]
    recall = dict(name="research_recall", result=dict(ok=True, read_id="R01", offset=0, end_offset=12))
    assert "No need to reload" not in state([recall], 2)
    assert "No need to reload" not in state([recall, dict(name="web_search", result={})], 3)
    trace, stop = run(
        monkeypatch,
        _tool_call("research_recall", '{"read_id":"R01","offset":0}'),
        _tool_call("research_recall", '{"read_id":"R01","offset":4}'),
        _text_only(NOTE),
    )
    assert trace.model_calls == 4 and stop["synthesis_ready"]
    assert [c["result"]["offset"] for c in trace.calls if c["name"] == "research_recall"] == [0, 4]


def test_complete_coverage_can_finish_in_the_current_turn(monkeypatch):
    trace, stop = run(monkeypatch, _coverage_call(_claim("latency", "supported", ["R01"])), _text_only(NOTE))
    assert stop["synthesis_ready"] and trace.model_calls == 3
    assert trace.research_coverage[0]["status"] == "supported"


@pytest.mark.parametrize("prefix", ["", "RESEARCH_READY：", "RESEARCH_READY\n"])
def test_supported_negative_and_explicit_unknown_are_not_requests_to_search(monkeypatch, prefix):
    draft = NOTE + " This exceeds the 10 ms target. No reliable source for the cause."
    trace, stop = run(monkeypatch, _text_only(prefix + draft))
    assert trace.stop_reason == "completed" and trace.model_calls == 2
    assert stop["model_declared_sufficient"] and stop["synthesis_ready"]
    assert trace.synthesis_review["draft"] == draft and not trace.continuity_gap


@pytest.mark.parametrize("status", ["open", "conflicting", "blocked"])
def test_unresolved_notes_do_not_veto_a_qualified_answer(monkeypatch, status):
    note = NOTE + " The cause remains unknown."
    trace, stop = run(
        monkeypatch,
        _coverage_call(_claim("cause", status, next_route="check original reports")),
        _text_only(note),
    )
    assert stop["synthesis_ready"] and trace.model_calls == 3
    assert trace.synthesis_review["draft"] == note
    assert trace.research_coverage[0]["status"] == status


def test_model_requests_more_evidence_and_finishes(monkeypatch):
    trace, stop = run(
        monkeypatch,
        _coverage_call(_claim("latency", "open", next_route="read benchmark")),
        _text_only("RESEARCH_NEXT: read the benchmark."),
        _tool_call("web_read", '{"url":"https://example.org/benchmark"}'),
        _coverage_call(_claim("latency", "supported", ["R02"])),
        _text_only("20 ms according to https://example.org/benchmark"),
    )
    assert stop["synthesis_ready"] and trace.model_calls == 6
    assert not trace.continuity_gap and trace.research_coverage[0]["evidence_refs"] == ["R02"]


@pytest.mark.parametrize("text,finish", [
    ("", "stop"), ("RESEARCH_READY", "stop"), ("RESEARCH_READY：  ", "stop"),
    ("RESEARCH_READYISH: incomplete", "stop"), ("RESEARCH_COMPLETE: summary only", "stop"),
    ("RESEARCH_READY: RESEARCH_BLOCKED: access_blocked", "stop"),
    ("RESEARCH_READY:\n" + NOTE, "length"), (NOTE, "content_filter"), (NOTE, "tool_calls"),
])
def test_empty_partial_or_control_reply_is_never_a_draft(monkeypatch, text, finish):
    response = _text_only(text)
    response.choices[0].finish_reason = finish
    trace, stop = run(monkeypatch, _text_only("RESEARCH_COMPLETE: coverage"), response)
    assert trace.stop_reason != "completed" and not stop["model_declared_sufficient"]
    assert not trace.synthesis_review["ready"] and not trace.synthesis_review["draft"]


def test_provider_refusal_with_text_is_not_a_research_note(monkeypatch):
    response = _text_only("I cannot answer.")
    response.choices[0].message.refusal = "refused"
    trace, stop = run(monkeypatch, response)
    assert trace.stop_reason == "access_blocked"
    assert not stop["synthesis_ready"] and not trace.synthesis_review["draft"]


@pytest.mark.parametrize("prefix", ["", "RESEARCH_READY\n"])
def test_no_admitted_read_or_invalid_reference_cannot_finish(monkeypatch, prefix):
    for readable in (False, True):
        steps = [_coverage_call(_claim("latency", "supported", ["R99"]))] if readable else []
        trace, stop = run(monkeypatch, *steps, _text_only(prefix + NOTE), readable=readable)
        assert trace.stop_reason == "model_call_budget"
        assert not stop["synthesis_ready"] and not stop["model_declared_sufficient"]
        assert ("invalid evidence references" if readable else "no usable body") in trace.continuity_gap


def test_an_explicit_gap_still_returns_to_tools_or_reports_the_blocker(monkeypatch):
    trace, stop = run(
        monkeypatch, _text_only("RESEARCH_NEXT\nCheck the original measurement"),
        _text_only("RESEARCH_BLOCKED：access_blocked login required"),
    )
    assert trace.stop_reason == "access_blocked" and "login required" in trace.continuity_gap
    assert not stop["synthesis_ready"] and not stop["model_declared_sufficient"]
