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
        _text_only("RESEARCH_NEXT: 核对破盾时机。"),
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
    assert "核对破盾时机" in str(client.requests[4]["messages"])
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
        _text_only("RESEARCH_NEXT: 首字延迟与吞吐量不同，查实测。"),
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


def test_chat_follows_late_query_match_without_a_coverage_plan(monkeypatch, runtime_test_context):
    """The scripted reader follows the first suggestion, not a predetermined second URL."""
    from dataclasses import replace

    from fastapi.testclient import TestClient

    from src.api import app
    from src.application.policy_chat_service import ExternalDataPolicyChatService
    from src.application.runtime_repository import get_chat_service
    from src.task_contract import (
        TaskAwarePedagogyEngine, TaskAwarePedagogyEvaluationService, route_request_with_task_contract,
    )

    hits = [dict(url=f"https://lab.example.org/{i}", title=f"Report {i}") for i in range(8)]
    hits[-1]["snippet"] = "methodology " * 40 + "首字延迟 PREVIEW_ONLY"
    reads, writer = [], []

    class Gateway:
        def search(self, query, **kwargs):
            return hits

        def read(self, url, **kwargs):
            reads.append(url)
            version = "新版实测为 180 ms。" if url == hits[-1]["url"] else "旧版吞吐量不适用于新版。"
            return {"ok": True, "url": url, "content": version}

    class Reader(_Client):
        def _create(self, **kwargs):
            if self.calls == 2:
                state = next(m["content"] for m in kwargs["messages"]
                             if m["role"] == "user" and "[research_state]" in m["content"])
                first = state.split("seen_unread: 7\n- ")[1].split(" (")[0]
                url = next(row["url"] for row in hits if row["title"] == first)
                self.responses.append(_tool_call("web_read", json.dumps({"url": url})))
            elif self.calls == 3:
                self.responses.append(_text_only("仅报告该次实测。 " + reads[-1]))
            return super()._create(**kwargs)

    client = Reader([
        _tool_call("web_search", json.dumps({"query": "首字延迟"})),
        _tool_call("web_read", json.dumps({"url": hits[0]["url"]})),
    ])
    _install(monkeypatch, client)
    agent = PersistentWebToolAgent(gateway=Gateway(), research_service=FakeService(), run_loop=run_tool_loop)

    def answer(messages, **kwargs):
        writer.append(str(messages))
        return "该次新版实测为 180 ms。 " + reads[-1]

    dependencies = replace(
        app.dependency_overrides[get_chat_service]().dependencies,
        pedagogy_engine=TaskAwarePedagogyEngine(),
        pedagogy_evaluation=TaskAwarePedagogyEvaluationService(None),
        route_request=route_request_with_task_contract, resolve_web_tools=agent.resolve, chat=answer,
    )
    service = ExternalDataPolicyChatService(runtime_test_context.repository, dependencies)
    monkeypatch.setitem(app.dependency_overrides, get_chat_service, lambda: service)
    response = TestClient(app).post("/chat", json={
        "user_input": "同名模型新版的交互性能实测如何？", "task_intent": "research", "web_policy": "auto",
    })
    assert response.status_code == 200, response.text[:240]
    tools = response.json()["rag"]["web_tools"]
    assert tools["policy_reason"] == "task_requires_web" and not tools["research_coverage"]
    assert reads == [hits[0]["url"], hits[-1]["url"]]
    assert len(writer) == 1 and "180 ms" in writer[0] and "PREVIEW_ONLY" not in writer[0]
    assert "180 ms" in response.json()["reply"] and reads[-1] in response.json()["reply"]


def test_new_preview_supersedes_stale_lead_without_mixing_titles_or_emitting_text():
    hits = [dict(url=f"https://lab.example.org/{i}", title=f"Report {i}") for i in range(8)]
    hits[-1]["snippet"] = "legacy"
    calls = []
    for rows in [hits, [dict(hits[-1], title="Revision", snippet="notes " * 70 + "锁等待 PRIVATE")],
                 [dict(hits[-1], title="Empty", snippet="")]]:
        calls.append(dict(name="web_search", arguments={"query": "诊断"}, result={"results": rows}))

    def state(focus):
        return build_research_state(calls, question="同步卡住了", focus=focus, next_round=4, max_rounds=None)

    assert state("锁等待").split("seen_unread: 8\n")[1].startswith("- Revision")
    assert "PRIVATE" not in state("锁等待")
    assert "Revision" not in state("legacy")
