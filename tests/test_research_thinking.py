"""Offline wire, billing and isolation controls for DeepSeek tool turns."""
import json

import httpx
from openai import OpenAI
import pytest

from src import llm_client as llm, llm_spend_guard as guard
from src.llm_context import transcript_chars
from tests.test_llm_tool_loop_continuation import _Client, _install, _text_only, _tool_call
from tests.test_optional_research import (
    QUESTION, URL, dispatch as dispatch, stored_research as stored_research,
)

PRIVATE = "synthetic-private-field-测试\n  "
TOOLS = [{"type": "function", "function": {"name": "web_search"}}]


def reply(response, value=PRIVATE, *, extra=False):
    message = response.choices[0].message
    if extra:
        message.model_extra = {"reasoning_content": value, "unrelated": "discard-me"}
    else:
        message.reasoning_content = value
    return response


def history(request):
    return [m.get("reasoning_content") for m in request["messages"] if m["role"] == "assistant"]


def run(client, monkeypatch, **kwargs):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "offline")
    _install(monkeypatch, client)
    return llm.run_tool_loop(
        [{"role": "user", "content": "question"}], tools=TOOLS,
        execute_tool=lambda *_: {"ok": True, "content": "page" * 2000},
        provider_profile="deepseek", task_name="autonomous_research", **kwargs,
    )


def test_parallel_batch_and_text_continuation_keep_exact_private_fields_during_compaction(monkeypatch):
    batch = reply(_tool_call())
    other = _tool_call().choices[0].message.tool_calls[0]
    other.id = "second"
    batch.choices[0].message.tool_calls.append(other)
    client = _Client([
        batch, reply(_text_only("continue"), "second field", extra=True),
        reply(_tool_call(), "third field"), reply(_text_only("done"), "last field"),
    ])
    observed, stop = [], {}
    evidence = run(
        client, monkeypatch, max_rounds=5, context_budget=1200, context_keep_rounds=1,
        completion_check=lambda _, text, __: "continue" if text == "continue" else None,
        max_parallel_tools=2, parallel_safe=lambda *_: True, stop_state=stop,
        on_round=lambda calls: observed.append(str(calls)),
    )
    assert [history(r) for r in client.requests] == [
        [], [PRIVATE], [PRIVATE, "second field"], [PRIVATE, "second field", "third field"],
    ]
    assert all(r["extra_body"] == {"thinking": {"type": "enabled"}} for r in client.requests)
    assert "discard-me" not in str(client.requests)
    assert len(evidence) == 3 and stop["working_context"]["compressed"]
    assert stop["reason"] == "completed" and observed
    assert "synthetic-private" not in str((observed, evidence, stop))
    assert transcript_chars([{"role": "assistant", "content": "a", "reasoning_content": PRIVATE}]) == 1 + len(PRIVATE)


def test_incomplete_batch_never_dispatches_but_preserves_reasoning_for_continuation(monkeypatch):
    truncated = reply(_tool_call())
    truncated.choices[0].finish_reason = "length"
    client = _Client([truncated, _text_only("enough")])
    sent = run(client, monkeypatch, completion_check=lambda _, text, finish: "retry" if finish == "length" else None)
    assert not sent and history(client.requests[1]) == [PRIVATE]
    assert not any(m.get("tool_calls") for m in client.requests[1]["messages"])


def test_private_input_is_priced_and_never_silently_dropped_to_buy_another_turn(monkeypatch):
    available = 0.45
    monkeypatch.setattr(guard, "remaining_budget_cny", lambda: available)
    monkeypatch.setattr(guard, "reservation_cny", lambda *, prompt_chars, max_tokens, attempts:
                        (prompt_chars * 2 + max_tokens * 8) * attempts / 1_000_000)
    holds = []
    monkeypatch.setattr(guard, "reserve_call", lambda **kw: holds.append(kw["prompt_chars"]))
    client = _Client([reply(_tool_call()), reply(_tool_call(), "长" * 50000), _text_only("must not run")])
    stop = {}
    run(client, monkeypatch, context_budget=4000, spend_reserve_cny=0.1,
        request_max_retries=0, stop_state=stop)
    assert len(holds) == client.calls == 2 and stop["reason"] == "spend_reserve"
    assert history(client.requests[1]) == [PRIVATE]
    assert holds[1] == llm._request_prompt_upper(client.requests[1], provider_profile="deepseek")


@pytest.mark.parametrize("partial", [True, False])
def test_exception_echo_of_private_request_is_not_saved_or_raised(monkeypatch, partial):
    client = _Client([reply(_tool_call())])

    def create(**kwargs):
        if client.calls:
            raise ValueError("bad input " + PRIVATE)
        return client._create(**kwargs)

    client.chat.completions.create = create
    stop = {}
    if partial:
        run(client, monkeypatch, return_partial_on_error=True, stop_state=stop)
        assert stop["reason"] == "provider_error" and "ValueError" in stop["error"]
    else:
        with pytest.raises(RuntimeError) as error:
            run(client, monkeypatch, stop_state=stop)
        assert "synthetic-private" not in str(error.value)
    assert "synthetic-private" not in str(stop)


def test_chat_never_shares_research_reasoning_with_writer_reentry_or_store(dispatch, stored_research):
    d = dispatch
    other = "https://docs.example.org/detail"
    d.model.responses.extend([
        reply(_tool_call("web_read", json.dumps({"url": URL}))),
        reply(_text_only("查到平台说明。 " + URL)),
        _tool_call("continue_research", json.dumps({"focus": "Linux"})),
        reply(_tool_call("web_read", json.dumps({"url": other})), "private-reentry"),
        reply(_text_only("查到补充说明。 " + other)), _text_only("平台说明 " + other),
    ])
    response = d.client.post("/chat", json=dict(
        user_input=QUESTION, task_intent="research", web_policy="auto",
        turn_id="private", session_id="session", operation_id="op",
    ))
    assert response.status_code == 200 and d.model.calls == 6
    assert history(d.model.requests[1]) == [PRIVATE]
    assert history(d.model.requests[4]) == ["private-reentry"]
    assert d.reads == [URL, other] and other in response.json()["reply"]
    runs = stored_research.repository.list_by_owner_turn("private")
    assert len(runs) == 1 and runs[0].status == "completed"
    for marker in ("synthetic-private", "private-reentry"):
        assert marker not in response.text and marker not in str(runs[0].research_context)
        assert marker not in str(d.service.repository.get_chat_turn("private"))
        assert all(marker not in str(d.model.requests[i]) for i in (0, 2, 3, 5))


def test_real_sdk_wire_through_chat_with_offline_transport(dispatch, monkeypatch):
    """Exercise SDK response parsing and JSON transport, including a text-only continuation."""
    sent = []
    public = "平台资料见 " + URL

    def respond(request):
        sent.append(json.loads(request.read()))
        step = len(sent)
        message = dict(role="assistant", content=public, reasoning_content=PRIVATE + str(step))
        if step == 1:
            message.update(content=None, tool_calls=[dict(
                id="read", type="function",
                function=dict(name="web_read", arguments=json.dumps({"url": URL})),
            )])
        elif step == 2:
            message.update(content="RESEARCH_NEXT: 核实适用版本")
        elif step == 4:
            # The existing writer has a separate user-facing field of its own.
            message.update(reasoning_content="writer-only-field")
        finish = "tool_calls" if step == 1 else "stop"
        return httpx.Response(200, json=dict(
            id=f"offline-{step}", object="chat.completion", created=0, model="deepseek-flash",
            choices=[dict(index=0, message=message, finish_reason=finish)],
        ))

    with httpx.Client(transport=httpx.MockTransport(respond)) as http:
        sdk = OpenAI(api_key="offline", base_url="https://offline.invalid/v1", http_client=http, max_retries=0)
        monkeypatch.setattr(llm, "get_client", lambda **kw: sdk)
        monkeypatch.setattr(llm, "get_model_name", lambda *a, **kw: "deepseek-flash")
        response = dispatch.client.post("/chat", json=dict(
            user_input=QUESTION, task_intent="research", web_policy="auto",
        ))
    assert response.status_code == 200 and response.json()["reply"] == public
    assert len(sent) == 4 and dispatch.reads == [URL]
    assert all(req["model"] == "deepseek-flash" for req in sent)
    assert all(req["thinking"] == {"type": "enabled"} and req["tool_choice"] == "auto" for req in sent[:3])
    assert history(sent[2]) == [PRIVATE + "1", PRIVATE + "2"]
    assert "synthetic-private" not in str(sent[-1]) and "synthetic-private" not in response.text
    assert response.json()["reasoning"] == "writer-only-field"


@pytest.mark.parametrize("provider", ["deepseek", "openai"])
def test_fresh_tool_loop_cannot_inherit_private_fields(monkeypatch, provider):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "offline")
    monkeypatch.setenv("OPENAI_API_KEY", "offline")
    client = _Client([reply(_tool_call()), _text_only("done")])
    _install(monkeypatch, client)
    prior = {"role": "assistant", "content": "prior answer", "reasoning_content": "old-secret"}
    llm.run_tool_loop([prior, {"role": "user", "content": "new question"}], tools=TOOLS,
                      execute_tool=lambda *_: {}, provider_profile=provider, task_name="web_tool_planner", timeout=10)
    assert prior["reasoning_content"] == "old-secret" and "old-secret" not in str(client.requests)
    assert history(client.requests[1]) == [None, PRIVATE if provider == "deepseek" else None]
