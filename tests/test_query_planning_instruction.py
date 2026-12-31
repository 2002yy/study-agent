"""Planning constraints on the live autonomous path, not a retired parser."""

from __future__ import annotations

from dataclasses import replace

from src.application.chat_service import ChatCommand
from src.tools.persistent_web_agent import AUTONOMOUS_RESEARCH_FLAG
from src.tools.web_agent import WebToolTrace
from tests.support.autonomous import FakeRunLoop, autonomous_agent
from tests.test_chat_service import _service


def test_live_planner_receives_entity_focus_source_and_budget_constraints(monkeypatch):
    monkeypatch.setenv(AUTONOMOUS_RESEARCH_FLAG, "1")
    monkeypatch.setenv("WEB_AUTONOMOUS_MAX_MODEL_CALLS", "7")
    monkeypatch.setenv("WEB_AUTONOMOUS_MAX_SEARCHES", "5")
    loop = FakeRunLoop()
    question = "崩坏星穹铁道虚构叙事中黄泉与流萤队自动战斗对比"
    autonomous_agent(loop).resolve(question, research_intent=True)

    system = loop.messages[0][0]["content"]
    for term in ("entity anchors", "character", "version", "task focus",
                 "comparison", "auto-battle", "release notes"):
        assert term in system
    assert "official domain only for questions that publisher can answer" in system
    assert "community and independent sources" in system
    assert question in loop.messages[0][1]["content"]
    assert "Configured limits: 7 model calls" in system
    assert "5 searches" in system
    assert loop.kwargs[0]["max_model_calls"] == 7
    assert "Snippets are never evidence" in system


def test_unconfigured_limits_do_not_add_artificial_planner_targets(monkeypatch):
    monkeypatch.setenv(AUTONOMOUS_RESEARCH_FLAG, "1")
    for suffix in ("MODEL_CALLS", "SEARCHES", "TOOL_CALLS", "READS", "ROUNDS"):
        monkeypatch.delenv("WEB_AUTONOMOUS_MAX_" + suffix, raising=False)
    monkeypatch.delenv("RESEARCH_TURN_MAX_MODEL_CALLS", raising=False)
    loop = FakeRunLoop()
    autonomous_agent(loop).resolve("Compare release notes", research_intent=True)
    system = loop.messages[0][0]["content"]
    assert "Configured limits:" not in system
    assert "Research deadline:" not in system
    assert "Decide when the evidence is sufficient" in system
    assert loop.kwargs[0]["max_model_calls"] is None


def test_disallowed_history_is_filtered_before_the_research_resolver(tmp_path):
    service, _ = _service(tmp_path)
    captured = {}

    def resolve(_query, **kwargs):
        captured.update(kwargs)
        return WebToolTrace(enabled=False)

    service.dependencies = replace(service.dependencies, resolve_web_tools=resolve)
    command = ChatCommand(
        user_input="Research Godot performance",
        chat_history=[{"role": "user", "content": "private-history-marker"}],
        conversation_instruction="Godot only",
    )
    service._resolve_preparation_web(
        command, None, "thread-1", "turn-1",
        route={"model_profile": "flash"},
        attachment_material=[], run_tools=True, is_continuation=False,
        research_intent=True, history_allowed=False,
    )
    assert captured["history_allowed"] is False
    assert "private-history-marker" not in captured["conversation_context"]
    assert "Godot only" in captured["conversation_context"]
