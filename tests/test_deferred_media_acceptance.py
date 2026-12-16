"""Scripted planner acceptance for deferred media; all external IO is mocked."""
from __future__ import annotations

import json
from threading import Event
from types import SimpleNamespace

from src.llm_client import run_tool_loop
from src.tools.persistent_web_agent import PersistentWebToolAgent
from src.tools.research_budget import AutonomousBudget
from tests.support.autonomous import FakeService
from tests.test_llm_tool_loop_continuation import _Client, _install, _text_only, _tool_call


URL = "https://example.org/interview.mp3"
ARGS = {"url": URL, "mode": "audio"}
TICKET = "Mfixture-run-0001"
BODY = "The speaker describes an independently measured result. " * 100


def _prepare(monkeypatch, responses, *, rounds=12, read_args=None):
    read_args = ARGS if read_args is None else read_args
    read_url = read_args['url']
    is_page = read_args['mode'] in {'http', 'browse'}
    monkeypatch.setenv("WEB_AUTONOMOUS_DEFERRED_PAGES", "1" if is_page else "0")
    monkeypatch.setenv("WEB_AUTONOMOUS_DEFERRED_MEDIA", "1")
    monkeypatch.setenv("WEB_AUTONOMOUS_MAX_PARALLEL_READS", "4")
    monkeypatch.setattr("src.tools.research_deferred_reads.uuid4",
                        lambda: SimpleNamespace(hex="fixture-run"))
    monkeypatch.setattr("src.tools.persistent_web_agent.visual_model_enabled", lambda _: False)
    monkeypatch.delenv("WEB_RESEARCH_LOCAL_VISION_URL", raising=False)
    monkeypatch.delenv("WEB_RESEARCH_LOCAL_VISION_MODEL", raising=False)
    monkeypatch.setattr("src.tools.persistent_web_agent.autonomous_budget",
                        lambda _: AutonomousBudget(rounds, 8, 8, rounds, 30, 60))
    started, release = Event(), Event()
    reads = []

    class Client(_Client):
        def _create(self, **kwargs):
            if self.calls == 1:
                assert started.wait(5), "media was not started before the next model round"
                assert not release.is_set(), "planner waited for the media"
                assert TICKET in json.dumps(kwargs["messages"])
                assert ("Deferred page is running" if is_page else "Deferred media is running") in json.dumps(kwargs["messages"])
                release.set()
            return super()._create(**kwargs)

    client = Client(responses)
    _install(monkeypatch, client)
    service = FakeService()
    agent = PersistentWebToolAgent(gateway=object(), research_service=service, run_loop=run_tool_loop)

    def read(arguments, *, timeout=None):
        reads.append(dict(arguments))
        started.set()
        assert release.wait(5), "media blocked the next model request"
        return {"ok": True, "url": read_url, "kind": "web_page" if is_page else "audio",
                "title": "Interview", "method": "http" if is_page else "fixture_transcript",
                "content": BODY, "chars": len(BODY)}

    monkeypatch.setattr(agent, "_read_tool", read)
    monkeypatch.setattr(agent, "_search_tool", lambda arguments, *, deadline=None: {
        "status": "ok", "results": [{"url": read_url, "title": "Interview", "snippet": "Candidate"}],
    })
    return agent, client, service, reads, release


def test_planner_continues_before_media_finishes_and_must_collect(monkeypatch):
    responses = [
        _tool_call("research_read_submit", json.dumps(ARGS)),
        _tool_call("web_search", json.dumps({"query": "interview context"})),
        _text_only("RESEARCH_COMPLETE: I have found the interview."),
        _tool_call("web_read", json.dumps({**ARGS, "async_ticket": TICKET})),
        _text_only("RESEARCH_COMPLETE: the interview transcript supports the result."),
        _text_only("RESEARCH_READY: The speaker describes a measured result. Source: " + URL),
    ]
    agent, client, service, reads, release = _prepare(monkeypatch, responses)
    try:
        trace = agent.resolve("Research the interview at " + URL, research_intent=True)
    finally:
        release.set()
    assert not trace.error and not client.responses
    assert trace.stop_reason == "completed"
    assert trace.synthesis_review["ready"]
    assert reads == [ARGS]
    assert "Collect the outstanding read ticket" in json.dumps(client.requests[3]["messages"])
    assert sum(row["name"] == "web_read" and row["result"].get("ok") is True
               for row in trace.evidence_calls) == 1
    assert "independently measured result" in trace.context_block()
    assert service.traces


def test_planner_budget_exit_drains_real_evidence_without_claiming_ready(monkeypatch):
    responses = [
        _tool_call("research_read_submit", json.dumps(ARGS)),
        _text_only("RESEARCH_READY: premature conclusion."),
    ]
    agent, client, service, reads, release = _prepare(monkeypatch, responses, rounds=2)
    try:
        trace = agent.resolve("Research the interview at " + URL, research_intent=True)
    finally:
        release.set()
    assert not client.responses
    assert trace.stop_reason == "model_call_budget"
    assert not trace.synthesis_review["ready"]
    assert "without planner review" in trace.continuity_gap
    assert reads == [ARGS]
    assert any(row["name"] == "web_read" and row["result"].get("ok") is True
               for row in trace.evidence_calls)
    assert "independently measured result" in trace.context_block()
    assert service.traces


def test_unified_page_protocol_collects_real_read_after_independent_search(monkeypatch):
    page = {"url": "https://example.org/report", "mode": "http"}
    responses = [
        _tool_call("research_read_submit", json.dumps(page)),
        _tool_call("web_search", json.dumps({"query": "independent context"})),
        _text_only("RESEARCH_COMPLETE: I have found the report."),
        _tool_call("web_read", json.dumps({**page, "async_ticket": TICKET})),
        _text_only("RESEARCH_COMPLETE: the report supports the result."),
        _text_only("RESEARCH_READY: The report describes a measured result. Source: " + page["url"]),
    ]
    agent, client, service, reads, release = _prepare(monkeypatch, responses, read_args=page)
    try:
        trace = agent.resolve("Research the report at " + page["url"], research_intent=True)
    finally:
        release.set()
    assert not trace.error and not client.responses
    assert trace.stop_reason == "completed"
    assert trace.synthesis_review["ready"]
    assert reads == [page]
    assert "Collect the outstanding read ticket" in json.dumps(client.requests[3]["messages"])
    successful = [row for row in trace.evidence_calls
                  if row["name"] == "web_read" and row["result"].get("ok") is True]
    assert len(successful) == 1 and successful[0]["result"]["url"] == page["url"]
    assert "independently measured result" in trace.context_block()
    assert service.traces


def test_ticket_control_rounds_are_not_retrieval_stalls(monkeypatch):
    # Repeated submit calls return the same pending/ready ticket. They are
    # control-only, and do not spend extra actual read quota.
    responses = [
        _tool_call("research_read_submit", json.dumps(ARGS)),
        *[_tool_call("research_read_submit", json.dumps(ARGS)) for _ in range(7)],
        _tool_call("web_read", json.dumps({**ARGS, "async_ticket": TICKET})),
        _text_only("RESEARCH_COMPLETE: the transcript supports the result."),
        _text_only("RESEARCH_READY: The speaker describes a measured result. Source: " + URL),
    ]
    agent, client, service, reads, release = _prepare(monkeypatch, responses, rounds=16)
    try:
        trace = agent.resolve("Research the interview at " + URL, research_intent=True)
    finally:
        release.set()
    assert not trace.error and not client.responses
    assert trace.stop_reason == "completed"
    assert trace.synthesis_review["ready"]
    assert reads == [ARGS]
    assert service.traces
    assert "independently measured result" in trace.context_block()
