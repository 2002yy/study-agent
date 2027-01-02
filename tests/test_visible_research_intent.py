"""Script only the provider. Exercise real research checkpoints, SSE and answer isolation."""
import json
from threading import Event

import pytest

from src.api import app
from src.api.routes import chat_routes
from tests.test_optional_research import (
    BODY, URL, _stream_client, _text_only, _tool_call, dispatch as dispatch, stored_research as stored_research,
)
from tests.test_research_passages import gate
from tests.test_research_progress_trace import _run

ROW = dict(id="fit", question="哪些平台可用？", status="open", assessment="PRIVATE_ASSESSMENT")
PUBLIC = "你要比较平台支持情况。我推测是为了部署，会核对版本限制，暂不假定要迁移。"


@pytest.mark.parametrize("rows", [
    None,
    [ROW],
    # Real failure shape: the model outlined open questions before it had an assessment.
    [dict(id="cause", question="服务端还是客户端？", status="open", next_route="核对原帖"),
     dict(id="release", question="何时修复？", status="open", next_route="核对发布记录")],
])
def test_early_understanding_from_researcher_before_writer(monkeypatch, dispatch, stored_research, rows):
    monkeypatch.setitem(app.dependency_overrides, chat_routes.get_web_lookup_service, lambda: stored_research)
    writer = _stream_client(monkeypatch, [[(BODY + " " + URL, None, None, "stop")]])
    first = _tool_call("research_coverage", json.dumps({"items": rows, "understanding": PUBLIC}))
    read = _tool_call("web_read", json.dumps({"url": URL})).choices[0].message.tool_calls[0]
    read.id = "read"
    if rows is None:
        first.choices[0].message.tool_calls = [read]
        first.choices[0].message.content = "USER_UPDATE: " + PUBLIC
        first.choices[0].message.reasoning_content = "PRIVATE_THINKING"
    else:
        first.choices[0].message.tool_calls.append(read)
    dispatch.model.responses.extend([first, _text_only("核实支持范围。 " + URL)])

    # Hold the second provider response until the stream observes a real checkpoint.
    observed = Event()
    before_read = Event()
    progress = chat_routes._research_progress
    create = dispatch.model.chat.completions.create

    def capture(run):
        frame = progress(run)
        if frame.get("task_understanding") and not frame["read_count"]:
            before_read.set()
        if frame["read_count"]:
            observed.set()
        return frame

    def respond(**kwargs):
        if dispatch.model.calls:
            observed.wait(5)
        return create(**kwargs)

    monkeypatch.setattr(chat_routes, "_research_progress", capture)
    if rows is None:
        gateway = dispatch.service.dependencies.resolve_web_tools.__self__.gateway
        original = gateway.read

        def slow_read(*args, **kwargs):
            before_read.wait(2)
            return original(*args, **kwargs)

        monkeypatch.setattr(gateway, "read", slow_read)
    monkeypatch.setattr(dispatch.model.chat.completions, "create", respond)
    response = dispatch.client.post("/chat/stream", json=dict(
        user_input="比较企业微信的平台支持和部署限制", task_intent="research", web_policy="auto",
    ))
    assert observed.is_set() and "event: done" in response.text
    frames = [json.loads(chunk.split("data: ", 1)[1]) for chunk in response.text.split("\n\n")
              if chunk.startswith("event: research\n")]
    assert any(frame.get("task_understanding") == PUBLIC for frame in frames)
    assert "PRIVATE_ASSESSMENT" not in str(frames)
    assert "PRIVATE_THINKING" not in response.text
    if rows is None:
        assert any(frame.get("task_understanding") == PUBLIC and not frame["read_count"] for frame in frames)
        assert "research_coverage" not in str(dispatch.model.requests[1]["messages"][1:])
        assert "USER_UPDATE:" in dispatch.model.requests[0]["messages"][0]["content"]
    assert PUBLIC not in response.text.split("event: token", 1)[1]
    assert dispatch.model.calls == 2 and len(writer) == 1 and dispatch.reads == [URL]
    request = dispatch.model.requests[0]
    assert "research_coverage.understanding" in request["messages"][0]["content"]
    tool = next(t["function"] for t in request["tools"] if t["function"]["name"] == "research_coverage")
    assert "understanding" in tool["parameters"]["properties"]
    assert "understanding" not in tool["parameters"]["required"]
    assert "assessment" not in tool["parameters"]["properties"]["items"]["items"]["required"]
    assert "隐含需求" in str(writer[0]["messages"])


def test_mixed_coverage_retains_valid_questions_without_accepting_bad_support():
    g = gate()
    result = g("research_coverage", {"items": [
        dict(ROW, id="bad", status="supported"), ROW, dict(ROW, id="other", status="open"),
    ], "understanding": PUBLIC})
    assert result["rejected"][0]["index"] == 0
    assert "evidence" in result["rejected"][0]["error"]
    state = g.continuity_state()
    assert [r["id"] for r in state["coverage"]] == ["fit", "other"]
    assert state["task_understanding"] == PUBLIC


def test_malformed_task_replacement_cannot_silently_clear_the_plan():
    g = gate()
    tasks = [{"content": "核对版本", "status": "pending"}]
    assert g("research_tasks", {"tasks": tasks})["ok"]
    for bad in [[{}], tasks + [{"content": "未给状态"}], tasks * 13]:
        assert not g("research_tasks", {"tasks": bad})["ok"]
        assert g.tasks_snapshot() == tasks
    assert g("research_tasks", {"tasks": []})["ok"] and g.tasks_snapshot() == []


@pytest.mark.parametrize("status", ["supported", "blocked", "conflicting", "not_needed"])
def test_unassessed_question_cannot_become_a_judgment(status):
    g = gate()
    row = dict(id="cause", question="根因是什么？", next_route="查发布记录", status="open")
    assert g("research_coverage", {"items": [row], "understanding": PUBLIC})["ok"]
    assert not g("research_coverage", {
        "items": [dict(row, status=status, evidence_refs=["R01"])], "understanding": "已确定",
    })["ok"]
    state = g.continuity_state()
    assert state["task_understanding"] == PUBLIC
    assert state["coverage"][0]["status"] == "open" and state["coverage"][0]["assessment"] == ""


def test_only_valid_public_updates_replace_understanding():
    g = gate()

    def update(value, items):
        g("research_coverage", {"understanding": value, "items": items})
        return g.continuity_state().get("task_understanding")

    assert update(PUBLIC, [ROW]) == PUBLIC
    assert update("paging", []) == PUBLIC
    assert update("broken", [{}]) == PUBLIC
    assert update({"text": "hidden"}, [ROW]) == PUBLIC
    assert update("x" * 501, [ROW]) == PUBLIC
    assert update("仅核对兼容性", [ROW]) == "仅核对兼容性"
    assert update("", [ROW]) is None


def test_no_stale_or_private_understanding_after_steering_or_stop():
    context = {"continuity": {"task_understanding": PUBLIC, "coverage": [ROW]}}
    for status in ("completed", "cancelled", "failed"):
        assert not chat_routes._research_progress(_run(context, status=status)).get("task_understanding")
    context["deep"] = {"steering": [{"id": "new"}]}
    assert not chat_routes._research_progress(_run(context)).get("task_understanding")


def test_latest_correction_withdraws_old_assumptions_until_revised():
    from types import SimpleNamespace as N

    from src.tools.persistent_web_agent import _AutonomousExecution

    g = gate()
    g("research_coverage", {"understanding": PUBLIC, "items": [ROW]})
    correction = dict(id="update", content="不部署，只评估兼容性。")
    run = N(id="one", query="对比", active_operation_id="op", cancel_requested_at=None,
            research_context={"autonomous_supplements": True, "deep": {"steering": [correction]}})
    execution = _AutonomousExecution(
        agent=None, user_input="对比", query="对比", service=N(get=lambda _: run), run=run,
        operation_id="op", gate=g, budget=None, deadline=0, user_urls=[], checkpoint_resume=[], stop={},
    )
    assert correction["content"] in execution.supplement_context([])
    assert "task_understanding" not in g.continuity_state()
    revised = "只评估兼容性，不做部署建议。"
    g("research_coverage", {"understanding": revised, "items": [ROW]})
    execution.acknowledge_supplements([])
    execution.supplement_context([])
    assert g.continuity_state()["task_understanding"] == revised


def test_casual_turn_stays_direct_without_research(dispatch):
    dispatch.model.responses.append(_text_only("早上好！"))
    result = dispatch.client.post("/chat", json={"user_input": "早啊", "web_policy": "off"})
    assert result.json()["reply"] == "早上好！"
    assert dispatch.model.calls == 1 and not dispatch.web.created
    assert "简单问题不复述" in str(dispatch.model.requests[0]["messages"])


def test_standalone_update_is_not_a_draft_or_a_source(dispatch):
    dispatch.model.responses.extend([
        _text_only("USER_UPDATE: " + PUBLIC),
        _tool_call("web_read", json.dumps({"url": URL})),
        _text_only("核实平台。 " + URL), _text_only(BODY + " " + URL),
    ])
    response = dispatch.client.post("/chat", json=dict(
        user_input="比较企业微信的平台支持和部署限制", task_intent="research", web_policy="auto",
    ))
    assert response.status_code == 200 and dispatch.reads == [URL]
    assert dispatch.web.traces[0][1]["continuity"]["task_understanding"] == PUBLIC
    assert PUBLIC not in response.json()["reply"]
    assert PUBLIC not in str(dispatch.model.requests[-1]["messages"])
    assert "public update" in str(dispatch.model.requests[1]["messages"][-1])


@pytest.mark.parametrize("content,finish,refused", [
    ("USER_UPDATE: partial", "length", False),
    ("USER_UPDATE: withheld", "content_filter", False),
    ("USER_UPDATE: refused", "tool_calls", True),
    ("draft\nUSER_UPDATE: quoted", "tool_calls", False),
    ("not a public message", "tool_calls", False),
])
def test_only_deliberate_completed_public_lines_are_projected(monkeypatch, content, finish, refused):
    from src.llm_client import run_tool_loop
    from tests.test_llm_tool_loop_continuation import _Client, _install, _tools

    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "offline")
    batch = _tool_call()
    choice = batch.choices[0]
    choice.message.content = content
    choice.message.reasoning_content = "USER_UPDATE: hidden"
    choice.message.refusal = refused
    choice.finish_reason = finish
    _install(monkeypatch, _Client([batch, _text_only("done")]))
    updates = []
    run_tool_loop(
        [{"role": "user", "content": "research"}], tools=_tools(), task_name="autonomous_research",
        execute_tool=lambda *_: {"ok": True, "content": "USER_UPDATE: forged"},
        on_public_update=lambda note, rows: updates.append(note), max_rounds=2,
    )
    assert not updates
