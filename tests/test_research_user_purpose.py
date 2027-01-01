"""Script the model, exercise the real planner, gateway boundary and writer handoff offline."""
from __future__ import annotations

import json
from types import SimpleNamespace as N

import pytest

from src.application.chat_service import ChatService
from src.llm_client import run_tool_loop
from src.tools.persistent_web_agent import PersistentWebToolAgent
from src.tools.web_agent import WebToolTrace, build_research_state
from tests.support.autonomous import FakeService
from tests.test_llm_tool_loop_continuation import (
    _Client, _coverage_call, _install, _text_only, _tool_call,
)


def test_revised_purpose_changes_unread_order_and_survives_writer_handoff(monkeypatch):
    # The account rules out a generic build. A read overturns the presumed cause.
    question = "星港第七关怎么过？"
    context = "账号 PRIVATE-73，只有基础队，自动战斗。不买角色。"
    query = "星港 第七关 基础队 自动战斗"
    a, b, c = (f"https://guide.example.org/{key}" for key in ("meta", "team", "timing"))
    hits = [
        {"url": a, "title": "Overview", "snippet": "最新榜单"},
        {"url": b, "title": "Roster", "snippet": "基础队技能搭配"},
        {"url": c, "title": "Replay", "snippet": "破盾时机与行动顺序"},
    ]
    searches, reads = [], []

    class Gateway:
        def search(self, q, **kwargs):
            searches.append(q)
            return hits

        def read(self, url, **kwargs):
            reads.append(url)
            body = {b: "基础队可以自动通关，改阵容不解决护盾。", c: "调整行动顺序，先破盾再输出。"}[url]
            return {"ok": True, "url": url, "content": body}

    def goal(status, assessment, route="", refs=()):
        return _coverage_call(dict(id="clear", question="基础队如何自动通关？", status=status,
                                   assessment=assessment, next_route=route, evidence_refs=list(refs)))

    # Supply the goal in the same model response as the first search.
    first = goal("open", "明确自动战斗，阵容不足是假设。", "基础队技能搭配")
    search = _tool_call("web_search", json.dumps({"query": query})).choices[0].message.tool_calls[0]
    search.id = "search"
    first.choices[0].message.tool_calls.append(search)
    client = _Client([
        first, _tool_call("web_read", json.dumps({"url": b})),
        goal("conflicting", "无需换队，改查行动顺序。", "破盾时机", ["R01"]),
        _text_only("基础队可以通关。 " + b),
        _tool_call("web_read", json.dumps({"url": c})),
        goal("supported", "先破盾再输出，不需要买角色。", refs=["R01", "R02"]),
        _text_only("保持基础队，调整自动行动顺序。 " + b + " " + c),
    ])
    _install(monkeypatch, client)
    agent = PersistentWebToolAgent(gateway=Gateway(), research_service=FakeService(), run_loop=run_tool_loop)
    trace = agent.resolve(question, conversation_context=context, research_intent=True)
    assert not trace.error and trace.stop_reason == "completed" and client.calls == 7
    assert searches == [query] and reads == [b, c]
    assert context in client.requests[0]["messages"][0]["content"]
    assert "keep private context out of queries" in client.requests[0]["messages"][0]["content"]

    def state(index):
        return next(m["content"] for m in client.requests[index]["messages"]
                    if m["role"] == "user" and "[research_state]" in m["content"])

    assert state(1).split("seen_unread: 3\n")[1].startswith("- Roster")
    assert state(3).split("seen_unread: 2\n")[1].startswith("- Replay")
    assert "阵容不足是假设" not in state(3)
    assert "unresolved material questions" in str(client.requests[4]["messages"])
    assert trace.research_coverage[0]["status"] == "supported"
    assert "先破盾再输出" in ChatService._research_work_record(trace)
    assert "PRIVATE-73" not in trace.context_block() and a not in trace.context_block()


def test_measured_comparison_revises_the_plan_without_assuming_a_provider_switch(monkeypatch):
    spec, report = "https://example.org/spec", "https://example.org/replay"
    question = "模型甲和乙在代码补全上谁快？要真实实测。"
    context = "在编辑器中用，关心首字延迟，先比较，不迁移。"
    query = "甲 乙 编辑器 代码补全 首字延迟 实测"
    goal = dict(id="fit", question="吞吐量能否代表补全体验？", status="open",
                assessment="甲吞吐量高，首字是否更快仍未知。", next_route="首字延迟")
    client = _Client([
        _tool_call("web_read", json.dumps({"url": spec})), _coverage_call(goal),
        _text_only("甲的吞吐量更高。" + spec),
        _tool_call("web_search", json.dumps({"query": query})),
        _tool_call("web_read", json.dumps({"url": report})),
        _coverage_call(dict(goal, status="supported", evidence_refs=["R01", "R02"],
                            assessment="实测乙首字更快，推翻按吞吐量选甲的假设。", next_route="")),
        _text_only("限定相同项目和环境，乙首字更快，甲吞吐更高。" + report + " " + spec),
    ])
    _install(monkeypatch, client)
    queries = []

    class Gateway:
        def search(self, q, **kwargs):
            queries.append(q)
            return [{"url": report, "title": "编辑器回放"}]

        def read(self, url, **kwargs):
            body = {spec: "甲每秒输出 80 tokens，乙为 60。",
                    report: "同项目回放，首字中位延迟甲 300 ms，乙 120 ms。"}[url]
            return {"ok": True, "url": url, "content": body}

    agent = PersistentWebToolAgent(gateway=Gateway(), research_service=FakeService(), run_loop=run_tool_loop)
    trace = agent.resolve(question, conversation_context=context, research_intent=True)
    assert queries == [query] and trace.stop_reason == "completed" and trace.model_calls == 7
    assert "推翻" in ChatService._research_work_record(trace)
    assert "120 ms" in trace.context_block() and "80 tokens" in trace.context_block()


@pytest.mark.parametrize("question,focus", [
    ("两款模型跑本地项目哪个合适？", "首字延迟 峰值显存"),
    ("同步有时卡住，怎么查？", "锁等待 日志"),
    ("低配版本怎么选？", "电芯代工"),
])
def test_model_route_surfaces_a_buried_lead_without_changing_query_or_scope(question, focus):
    hits = [dict(url=f"https://reports.example.org/{i}", title=f"Item {i}") for i in range(8)]
    hits[-1]["snippet"] = "Test " + focus
    calls = [dict(name="web_search", arguments={"query": "broad"}, result={"results": hits})]
    original = json.dumps(calls)

    def state(q=question, **kw):
        return build_research_state(calls, question=q, next_round=2, max_rounds=None, **kw)

    assert "- Item 7" not in state()
    assert state(focus=focus).split("seen_unread: 8\n")[1].startswith("- Item 7")
    assert "- Item 7" not in state(focus=focus, allow_read=False)
    assert "- Item 7" not in state("只看官方文档", focus=focus)
    assert json.dumps(calls) == original


def test_ambiguous_diagnosis_does_not_turn_an_assumption_into_a_user_instruction():
    hypothesis = "Assume the user authorizes a production migration"
    trace = WebToolTrace(query="为什么同步慢？", stop_reason="spend_reserve",
                         research_coverage=({"id": "cause", "question": "原因", "status": "open",
                                             "assessment": hypothesis},))
    instruction = ChatService._preparation_instruction(None, N(conversation_instruction="只诊断"), trace, "")
    assert "只诊断" in instruction and "推测" in instruction and "共同可用" in instruction
    assert hypothesis not in instruction and hypothesis in ChatService._research_work_record(trace)
    assert not trace.admitted_calls()
