"""Offline /chat controls. The scripted choices test information flow, not model skill."""
import json
from threading import Barrier, BrokenBarrierError

import pytest

from src.tools.web_agent import build_research_state
from src.web.tool_gateway import GeneralWebGateway
from tests.test_optional_research import _text_only, _tool_call, dispatch as dispatch


def _call(name, **arguments):
    return _tool_call(name, json.dumps(arguments))


@pytest.mark.parametrize("finding", ["权限过期", "组件损坏"])
@pytest.mark.parametrize("constraint", ["不要清空本地文件。", "请保留本地文件。"])
def test_reconsider_means_after_first_read_without_a_coverage_call(dispatch, monkeypatch, finding, constraint):
    """Identical request, different evidence. Follow the first lead shown by the runtime."""
    d = dispatch
    agent = d.service.dependencies.resolve_web_tools.__self__
    gateway = GeneralWebGateway()
    monkeypatch.setattr(agent, "gateway", gateway)
    monkeypatch.delenv("WEB_AUTONOMOUS_PARALLEL_SEARCH", raising=False)
    question = "星云同步不了，怎么重装？" + constraint
    root = "https://docs.example.org/"
    diagnosis = root + "error"
    leads = {"权限过期": root + "access", "组件损坏": root + "repair"}
    queries = []
    overlap = []
    rendezvous = Barrier(2, timeout=2)

    def search(query, **kwargs):
        queries.append(query)
        if query in ("星云 重装", "星云 同步失败"):
            try:
                rendezvous.wait()
                overlap.append(query)
            except BrokenBarrierError:
                pass
            hits = ([dict(title="重装", url=root + "install")] if query == "星云 重装"
                    else [dict(title="诊断", url=diagnosis)])
        else:
            hits = [dict(title=key, url=url) for key, url in leads.items()]
        return dict(status="ok", results=hits)

    def read(url, **kwargs):
        d.reads.append(url)
        body = "同步报错对应" + finding if url == diagnosis else "操作前保留本地副本。"
        return dict(ok=True, url=url, content=body)

    monkeypatch.setattr(gateway, "search_detailed", search)
    monkeypatch.setattr(gateway, "read", read)
    first = _call("web_search", query="星云 重装")
    alternative = _call("web_search", query="星云 同步失败").choices[0].message.tool_calls[0]
    alternative.id = "alternative"
    first.choices[0].message.tool_calls.append(alternative)
    d.model.responses.extend([_call("request_research"), first, _call("web_read", url=diagnosis)])
    states = []

    def respond(**kwargs):
        messages = kwargs["messages"]
        if d.model.calls == 3:
            # The fake model is allowed to see only the returned tool messages.
            observed, = [key for key in leads if "同步报错对应" + key in str(messages)]
            d.model.responses.append(_call("web_search", query=observed))
        if d.model.calls == 4:
            state = next(m["content"] for m in messages if m["role"] == "user"
                         and "[research_state]" in m["content"])
            states.append(state)
            top = state.split("seen_unread: 3\n- ")[1].split(" (")[0]
            d.model.responses.append(_call("web_read", url=leads.get(top, root + "install")))
        if d.model.calls >= 5:
            d.model.responses.append(_text_only("操作前保留本地副本。 " + d.reads[-1]))
        return d.model._create(**kwargs)

    d.model.chat.completions.create = respond
    response = d.client.post("/chat", json=dict(user_input=question, web_policy="auto"))
    assert response.status_code == 200, response.text[:250]
    assert set(queries[:2]) == {"星云 重装", "星云 同步失败"} and queries[2:] == [finding]
    assert d.reads == [diagnosis, leads[finding]], states
    assert len(overlap) == 2
    assert not response.json()["rag"]["web_tools"]["research_coverage"]
    assert "mistaken premise" in str(d.model.requests[0]["tools"])
    assert "proposed method or diagnosis" in d.model.requests[1]["messages"][0]["content"]
    assert "next:" not in states[0] and "seen_unread:" in states[0]
    writer = str(d.model.requests[-1]["messages"])
    assert question in writer and "同步报错对应" + finding in writer and "保留本地副本" in writer
    assert "遵守用户最新明确限制" in writer
    assert "- 重装 (" in states[0]  # Alternative still available.


def test_parallel_search_respects_gateway_and_operator(dispatch, monkeypatch):
    agent = dispatch.service.dependencies.resolve_web_tools.__self__
    monkeypatch.delenv("WEB_AUTONOMOUS_PARALLEL_SEARCH", raising=False)
    assert not agent._autonomous_parallel_safe("web_search", {})
    monkeypatch.setattr(agent, "gateway", GeneralWebGateway())
    assert agent._autonomous_parallel_safe("web_search", {})
    monkeypatch.setenv("WEB_AUTONOMOUS_PARALLEL_SEARCH", "0")
    assert not agent._autonomous_parallel_safe("web_search", {})


@pytest.mark.parametrize(("limit", "second"), [(1, "替代解释"), (3, "原始假设")])
def test_parallel_batch_keeps_quota_and_deduplication(dispatch, monkeypatch, limit, second):
    gateway = GeneralWebGateway()
    monkeypatch.setattr(dispatch.service.dependencies.resolve_web_tools.__self__, "gateway", gateway)
    monkeypatch.setenv("WEB_AUTONOMOUS_MAX_SEARCHES", str(limit))
    monkeypatch.delenv("WEB_AUTONOMOUS_PARALLEL_SEARCH", raising=False)
    sent = []

    def search(query, **kwargs):
        sent.append(query)
        return dict(status="empty", results=[])

    monkeypatch.setattr(gateway, "search_detailed", search)
    first = _call("web_search", query="原始假设")
    other = _call("web_search", query=second).choices[0].message.tool_calls[0]
    other.id = "second"
    first.choices[0].message.tool_calls.append(other)
    dispatch.model.responses.extend([first, _text_only("RESEARCH_BLOCKED: routes_exhausted 无可用材料")])
    response = dispatch.client.post("/chat", json=dict(
        user_input="帮我查找故障原因。", web_policy="auto", task_intent="research",
    ))
    assert response.status_code == 200
    assert len(sent) == 1


def test_new_direction_never_promotes_another_host_under_source_restrictions():
    hits = [dict(title="重装", url="https://docs.example.org/start"),
            dict(title="权限过期", url="https://other.example.org/access")]
    calls = [dict(name="web_search", arguments={"query": "权限过期"}, result={"results": hits})]
    for question in ("只看官方文档", "不要参考 other.example.org", "Only use approved reports"):
        state = build_research_state(calls, question=question, focus="权限过期", next_round=2, max_rounds=None)
        assert state.index("- 重装") < state.index("- 权限过期")


def test_long_price_query_cannot_displace_shorter_investigations():
    # All three topics were mentioned, none of those mentions resolved the issue.
    questions = ("空调异味", "镜头起雾", "后驱 标准版 价格 免息 落地 保险 优惠")
    titles = ["后驱 标准版 价格 免息 落地 保险 优惠 " + str(i) for i in range(6)]
    titles.extend(["镜头起雾", "空调异味", "电芯来源"])
    hits = [dict(url=f"https://cars.example.org/{i}", title=t) for i, t in enumerate(titles)]
    calls = [
        dict(name="web_read", arguments={}, result=dict(
            url="https://example.org/review", ok=True, content=" ".join(questions),
        )),
        dict(name="web_search", arguments={"query": "选车"}, result={"results": hits}),
    ]

    def shortlist(**options):
        state = build_research_state(calls, question="选哪辆车？", next_round=3, max_rounds=None,
                                     followups=questions, **options)
        return [line.split(" (")[0][2:] for line in state.splitlines() if line.startswith("- ")]

    assert shortlist()[:3] == ["空调异味", "镜头起雾", titles[0]]
    assert shortlist(focus="电芯来源")[0] == "电芯来源"
    assert shortlist(allow_read=False)[0] == titles[0]
    calls[0]["result"]["cross_task"] = True
    assert shortlist()[0] == titles[0]
