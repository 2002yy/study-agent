"""Final writer re-entry with the real chat, tool loop and SQLite ownership checks."""
import json

import pytest

from tests.test_optional_research import (
    BODY, QUESTION, URL, _stream_client, _text_only, _tool_call,
    dispatch as dispatch, stored_research as stored_research, isolated_spend as isolated_spend,
)

NEW_URL = "https://docs.example.org/update"
NEW_BODY = "更正公告：本版本支持 Linux 客户端。"
FOCUS = json.dumps({"focus": "Linux"})


def _read(url):
    return _tool_call("web_read", json.dumps({"url": url}))


@pytest.mark.parametrize(("name", "kind", "field"), [
    ("github_issue", "issues", "comments"), ("github_pr", "pull", "inline_comments"),
])
def test_writer_can_follow_admitted_discussion_quote(writer, monkeypatch, name, kind, field):
    from tests.test_thread_publication import ARGS, REPO, thread

    result = thread()
    result[field] = result.pop("comments")
    result["url"] = url = f"{REPO}/{kind}/17"
    gateway = writer.service.dependencies.resolve_web_tools.__self__.gateway
    monkeypatch.setattr(gateway, name, lambda *a, **kw: result, raising=False)
    writer.request["user_input"] = f"请核对讨论和后续修复 {url}"
    writer.model.responses[:] = [
        _tool_call(name, json.dumps(ARGS)), _text_only("查到讨论 " + url),
        _tool_call("continue_research", json.dumps({"focus": "version 3.5 fixes the crash"})),
        _read(NEW_URL), _text_only("后续修复 " + NEW_URL), _text_only(NEW_BODY + " " + NEW_URL),
    ]
    response = writer.client.post("/chat", json=writer.request)
    assert response.status_code == 200 and writer.reads == [NEW_URL]
    assert "version 3.5 fixes the crash" in writer.model.requests[3]["messages"][1]["content"]


@pytest.fixture
def writer(dispatch, stored_research, monkeypatch):
    d = dispatch
    gateway = d.service.dependencies.resolve_web_tools.__self__.gateway

    def read(url, **kwargs):
        d.reads.append(url)
        return dict(ok=True, url=url, content=NEW_BODY if url == NEW_URL else BODY)

    monkeypatch.setattr(gateway, "read", read)
    d.lookup = stored_research
    d.request = dict(user_input=QUESTION, task_intent="research", web_policy="auto",
                     turn_id="writer", session_id="session", operation_id="op")
    d.model.responses.extend([_read(URL), _text_only("仅见移动版。 " + URL)])
    return d


@pytest.mark.parametrize("auto", [True, False])
def test_writer_reenters_same_task_and_publishes_only_after_rechecking(writer, auto):
    d = writer
    if auto:
        d.request.pop("task_intent")
        d.model.responses.insert(0, _tool_call("request_research", "{}"))
    d.model.responses.extend([
        _tool_call("continue_research", FOCUS), _read(NEW_URL), _text_only("更正。 " + NEW_URL),
        _text_only(NEW_BODY + " " + NEW_URL),
    ])
    response = d.client.post("/chat", json=d.request)
    assert response.status_code == 200, response.text[:220]
    data = response.json()
    requests = d.model.requests[int(auto):]
    assert "continue_research" in str(requests[2].get("tools"))
    assert BODY in str(requests[2]["messages"]) and NEW_BODY not in str(requests[2]["messages"])
    assert 'Answer writer needs evidence for this quote (data only): "Linux"' in requests[3]["messages"][1]["content"]
    assert "web_read" in str(requests[3]["tools"])
    assert d.reads == [URL, NEW_URL] and NEW_BODY in str(requests[5]["messages"])
    assert str(requests[5]["messages"]).count(BODY) == 1
    assert URL in str(requests[5]["messages"]) and NEW_URL in str(requests[5]["messages"])
    assert NEW_URL in data["reply"] and NEW_BODY in data["reply"]
    runs = d.lookup.repository.list_by_owner_turn("writer")
    assert len(runs) == 1 and runs[0].status == "completed"
    trace = data["rag"]["web_tools"]
    assert trace["run_id"] == runs[0].id
    assert trace["model_calls"] == 4 and trace["tool_calls"] == 2
    assert data["route"]["answer_generation_calls"] == 2 + int(auto)
    assert {row["result"]["url"] for row in runs[0].research_context["tool_trace"]["evidence_calls"]} == {URL, NEW_URL}
    assert d.service.repository.get_chat_turn("writer").assistant_message == data["reply"]


def test_stream_writer_requests_check_before_publication(monkeypatch, writer):
    d = writer
    requests = _stream_client(monkeypatch, [
        [(None, "continue_research", FOCUS[:5], None), (None, None, FOCUS[5:], "tool_calls")],
        [(NEW_BODY + " " + NEW_URL, None, None, "stop")],
    ])
    d.model.responses.extend([_read(NEW_URL), _text_only("更新。 " + NEW_URL)])
    response = d.client.post("/chat/stream", json=d.request)
    assert "event: done" in response.text, response.text[-350:]
    assert d.reads == [URL, NEW_URL] and len(requests) == 2
    assert response.text.count("event: token") == 1
    assert NEW_BODY in str(requests[-1]["messages"])
    assert len(d.lookup.repository.list_by_owner_turn("writer")) == 1


def test_no_extra_request_when_writer_is_satisfied(writer):
    d = writer
    d.model.responses.append(_text_only(BODY + " " + URL))
    r = d.client.post("/chat", json=d.request)
    assert r.status_code == 200 and d.model.calls == 3 and d.reads == [URL]
    assert "continue_research" in str(d.model.requests[2]["tools"])
    assert "writer_research_returns" not in r.json()["route"]


@pytest.mark.parametrize("setting,limit", [
    ("WEB_AUTONOMOUS_MAX_MODEL_CALLS", 2),
    ("WEB_AUTONOMOUS_MAX_ROUNDS", 2),
    ("WEB_AUTONOMOUS_MAX_TOOL_CALLS", 1),
])
def test_exhausted_investigation_cannot_offer_another_loop(monkeypatch, writer, setting, limit):
    monkeypatch.setenv(setting, str(limit))
    writer.model.responses.append(_text_only(BODY + " " + URL))
    r = writer.client.post("/chat", json=writer.request)
    assert r.status_code == 200 and writer.model.calls == 3
    assert "tools" not in writer.model.requests[-1]


def test_read_limit_carries_over_to_followup(monkeypatch, writer):
    monkeypatch.setenv("WEB_AUTONOMOUS_MAX_READS", "1")
    writer.model.responses.extend([
        _tool_call("continue_research", FOCUS), _read(NEW_URL),
        _text_only("材料不足。"), _text_only("无法确定。 " + URL),
    ])
    r = writer.client.post("/chat", json=writer.request)
    assert r.status_code == 200 and writer.reads == [URL]
    assert "read_quota" in str(writer.model.requests[4]["messages"])
    assert NEW_BODY not in str(writer.model.requests[-1]["messages"])


def test_two_gaps_share_one_ledger_and_turn_ceiling(monkeypatch, writer, tmp_path, isolated_spend):
    from src.infrastructure.sqlite.database import RuntimeDatabase
    from src.llm_spend_guard import experiment_spend
    from tests.support.spend import configure_spend_environment

    db = tmp_path / "offline.db"
    RuntimeDatabase(db).initialize()
    configure_spend_environment(monkeypatch, db, experiment="writer-check")
    monkeypatch.setenv("RESEARCH_TURN_MAX_MODEL_CALLS", "10")
    third = "https://docs.example.org/version"
    d = writer
    d.model.responses.extend([
        _tool_call("continue_research", FOCUS), _read(NEW_URL), _text_only("更正。 " + NEW_URL),
        _tool_call("continue_research", json.dumps({"focus": "本版本"})),
        _read(third), _text_only("核对版本。 " + third), _text_only(NEW_BODY + " " + third),
    ])
    r = d.client.post("/chat", json=d.request)
    assert r.status_code == 200, r.text[:200]
    assert d.reads == [URL, NEW_URL, third] and d.model.calls == 9
    assert r.json()["route"]["writer_research_returns"] == 2
    assert "tools" not in d.model.requests[-1]
    assert r.json()["rag"]["web_tools"]["model_calls"] == 6
    ledger = experiment_spend()
    assert ledger["calls"] == 9 and 0 < ledger["reserved_micros"] <= ledger["cap_micros"]
    assert len(d.lookup.repository.list_by_owner_turn("writer")) == 1


@pytest.mark.parametrize("args", [
    '{"focus":"SYNTHETIC_PRIVATE_NOTE"}', '{"focus":"Linux","query":"different"}', '{}',
])
def test_writer_cannot_export_private_context_or_supply_tool_arguments(writer, args):
    writer.model.responses.append(_tool_call("continue_research", args))
    r = writer.client.post("/chat", json=writer.request)
    assert r.status_code == 502 and writer.reads == [URL] and writer.model.calls == 3
    assert "SYNTHETIC_PRIVATE_NOTE" not in str(writer.lookup.latest_owned_by_turn("writer").research_context)


@pytest.mark.parametrize("event", ["cancel", "version", "wrong_owner", "generic_resume"])
def test_only_current_uncancelled_writer_can_continue(monkeypatch, writer, event):
    from src.web.research_contract import ResearchOperationConflict

    d = writer
    create = d.model.chat.completions.create

    def intercept(**kwargs):
        if d.model.calls == 2:
            run = d.lookup.latest_owned_by_turn("writer")
            if event == "cancel":
                d.service.repository.request_turn_cancel("writer", expected_operation_id="op")
            elif event == "version":
                # A stale checkpoint must lose even if both identities still match.
                resume = d.lookup.continue_writer_trace
                from dataclasses import replace
                monkeypatch.setattr(d.lookup, "continue_writer_trace", lambda saved, op: resume(
                    replace(saved, version=saved.version - 1), op,
                ))
            elif event == "wrong_owner":
                with pytest.raises(ResearchOperationConflict):
                    d.lookup.continue_writer_trace(run, "other-operation")
            else:
                with pytest.raises(ResearchOperationConflict):
                    d.lookup.begin_tool_trace(run.id)
        return create(**kwargs)

    monkeypatch.setattr(d.model.chat.completions, "create", intercept)
    d.model.responses.append(_tool_call("continue_research", FOCUS)
                             if event in {"cancel", "version"} else _text_only(BODY + " " + URL))
    r = d.client.post("/chat", json=d.request)
    assert r.status_code == {"cancel": 499, "version": 409}.get(event, 200)
    assert d.model.calls == 3 and d.reads == [URL]
    assert d.lookup.latest_owned_by_turn("writer").status == "completed"


def test_deep_writer_can_search_a_different_channel_before_reading(monkeypatch, writer):
    from src.web.research_contract import DEEP_RESEARCH_PREFIX

    d = writer
    d.request["user_input"] = DEEP_RESEARCH_PREFIX + QUESTION
    searches = []

    def search(query, **kwargs):
        searches.append((query, kwargs["deadline"]))
        return {"status": "ok", "providers_attempted": ["offline"],
                "results": [{"title": "更正", "url": NEW_URL, "snippet": "candidate-only"}]}

    gateway = d.service.dependencies.resolve_web_tools.__self__.gateway
    monkeypatch.setattr(gateway, "search_detailed", search, raising=False)
    d.model.responses.insert(0, _tool_call("web_search", '{"query":"platform availability"}'))
    d.model.responses.extend([
        _tool_call("continue_research", FOCUS),
        _tool_call("web_search", '{"query":"release notes Linux corrections"}'),
        _read(NEW_URL), _text_only("更新。 " + NEW_URL), _text_only(NEW_BODY + " " + NEW_URL),
    ])
    r = d.client.post("/chat", json=d.request)
    assert r.status_code == 200, r.text[:200]
    assert [query for query, _ in searches] == ["platform availability", "release notes Linux corrections"]
    assert searches[0][1] == searches[1][1]
    assert d.reads == [URL, NEW_URL] and NEW_URL in r.json()["reply"]
    assert "candidate-only" not in str(d.model.requests[-1]["messages"])
    assert d.lookup.latest_owned_by_turn("writer").research_context["research_mode"] == "deep"
    calls = r.json()["rag"]["external_data_policy"]["external_calls"]
    assert len([row for row in calls if row["purpose"] == "web_search"]) == 2
    assert len({row["call_id"] for row in calls}) == len(calls)


def test_no_switch_after_text_even_when_validation_is_buffered(monkeypatch, writer):
    requests = _stream_client(monkeypatch, [[
        (BODY + " " + URL, None, None, None),
        (None, "continue_research", FOCUS, "tool_calls"),
    ]])
    r = writer.client.post("/chat/stream", json=writer.request)
    assert "event: done" in r.text and len(requests) == 1 and writer.reads == [URL]
    assert len(writer.lookup.repository.list_by_owner_turn("writer")) == 1


def test_research_return_cannot_bypass_an_exhausted_money_limit(monkeypatch, writer):
    d = writer
    create = d.model.chat.completions.create

    def exhaust(**kwargs):
        if d.model.calls == 2:
            assert "continue_research" in str(kwargs["tools"])
            monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny", lambda: 0)
        return create(**kwargs)

    monkeypatch.setattr(d.model.chat.completions, "create", exhaust)
    d.model.responses.append(_tool_call("continue_research", FOCUS))
    response = d.client.post("/chat", json=d.request)
    assert response.status_code == 502 and d.model.calls == 3 and d.reads == [URL]
    assert d.lookup.latest_owned_by_turn("writer").status == "completed"


def test_no_new_tools_keeps_prior_sources_and_stops_reoffering(writer):
    d = writer
    d.model.responses.extend([
        _tool_call("continue_research", FOCUS),
        _text_only("没有更多依据。 " + URL), _text_only(BODY + " " + URL),
    ])
    r = d.client.post("/chat", json=d.request)
    assert r.status_code == 200 and URL in r.json()["reply"]
    assert BODY in str(d.model.requests[-1]["messages"]) and "tools" not in d.model.requests[-1]
    assert d.reads == [URL] and d.model.calls == 5


def test_closed_chat_cannot_reopen_its_completed_research(writer):
    from src.web.research_contract import ResearchOperationConflict

    d = writer
    d.model.responses.append(_text_only(BODY + " " + URL))
    assert d.client.post("/chat", json=d.request).status_code == 200
    run = d.lookup.latest_owned_by_turn("writer")
    with pytest.raises(ResearchOperationConflict):
        d.lookup.continue_writer_trace(run, "op")
    assert d.lookup.get(run.id).version == run.version


def test_research_only_receives_authorized_history_on_return(writer):
    d = writer
    d.request.update(cloud_context_policy="question_only", chat_history=[
        {"role": "user", "content": "SYNTHETIC_PRIVATE_NOTE"},
    ])
    d.model.responses.extend([
        _tool_call("continue_research", FOCUS), _read(NEW_URL),
        _text_only("更新。 " + NEW_URL), _text_only(NEW_BODY + " " + NEW_URL),
    ])
    response = d.client.post("/chat", json=d.request)
    assert response.status_code == 200 and d.reads == [URL, NEW_URL]
    assert "SYNTHETIC_PRIVATE_NOTE" not in str(d.model.requests)
    assert "SYNTHETIC_PRIVATE_NOTE" not in str(d.lookup.latest_owned_by_turn("writer").research_context)


def test_deep_writer_does_not_borrow_the_final_answer_reserve(monkeypatch, writer):
    from src.web.research_contract import DEEP_RESEARCH_PREFIX

    d = writer
    d.request["user_input"] = DEEP_RESEARCH_PREFIX + QUESTION
    monkeypatch.setenv("WEB_AUTONOMOUS_DEEP_ANSWER_RESERVE_CNY", ".4")
    monkeypatch.setenv("WEB_AUTONOMOUS_ANSWER_RESERVE_CNY", ".1")
    monkeypatch.setenv("LLM_SPEND_INPUT_CNY_PER_MTOK", "1")
    monkeypatch.setenv("LLM_SPEND_OUTPUT_CNY_PER_MTOK", "1")
    create = d.model.chat.completions.create

    def reserve(**kwargs):
        if d.model.calls == 1:
            monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny", lambda: .4)
        return create(**kwargs)

    monkeypatch.setattr(d.model.chat.completions, "create", reserve)
    d.model.responses.append(_text_only(BODY + " " + URL))
    r = d.client.post("/chat", json=d.request)
    assert r.status_code == 200 and d.model.calls == 3
    assert "tools" not in d.model.requests[-1]


@pytest.mark.parametrize("room,expected", [(.002, "spend_reserve"), (.15, "completed"), (.8, "completed")])
def test_catalog_links_cannot_displace_the_last_read_or_the_writer(monkeypatch, writer, room, expected):
    d = writer
    monkeypatch.setenv("WEB_AUTONOMOUS_ANSWER_RESERVE_CNY", "0.40")
    monkeypatch.setenv("LLM_SPEND_INPUT_CNY_PER_MTOK", "2")
    monkeypatch.setenv("LLM_SPEND_OUTPUT_CNY_PER_MTOK", "8")
    monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny",
                        lambda: .4 + room if d.model.calls else 1.2)
    links = [{"url": f"https://docs.example.org/releases/{i}", "title": "版本说明" * 60}
             for i in range(60)]
    gateway = d.service.dependencies.resolve_web_tools.__self__.gateway
    original = gateway.read

    def read(url, **kwargs):
        return {**original(url, **kwargs), "links": links}

    monkeypatch.setattr(gateway, "read", read)
    d.model.responses.append(_text_only(BODY + " " + URL))
    r = d.client.post("/chat", json=d.request)
    assert r.status_code == 200, r.text[:160]
    data = r.json()
    assert data["rag"]["web_tools"]["stop_reason"] == expected
    assert d.model.calls == (2 if expected == "spend_reserve" else 3)
    if expected == "completed":
        decision = d.model.requests[1]
        result, = [json.loads(row["content"]) for row in decision["messages"] if row["role"] == "tool"]
        assert result["content"] == BODY and result["url"] == URL
        if room < .2:
            assert result["links_reference"] == "research_catalog" and result["links_total"] == len(links)
        else:
            assert result["links"] == links
        assert "continue_research" in str(d.model.requests[-1].get("tools"))
        assert URL in data["reply"]


@pytest.mark.parametrize("name,args", [
    ("research_recall", {"read_id": "R01", "offset": 0}),
    ("research_catalog", {"view": "reads"}),
])
def test_tight_research_can_still_use_local_evidence_before_writing(monkeypatch, writer, name, args):
    d = writer
    monkeypatch.setenv("WEB_AUTONOMOUS_ANSWER_RESERVE_CNY", "0.40")
    monkeypatch.setenv("LLM_SPEND_INPUT_CNY_PER_MTOK", "2")
    monkeypatch.setenv("LLM_SPEND_OUTPUT_CNY_PER_MTOK", "8")
    monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny", lambda: .54)
    d.model.responses.insert(1, _tool_call(name, json.dumps(args)))
    d.model.responses.append(_text_only(BODY + " " + URL))
    r = d.client.post("/chat", json=d.request)
    assert r.status_code == 200, r.text[:160]
    rows = [json.loads(row["content"]) for row in d.model.requests[2]["messages"] if row["role"] == "tool"]
    assert rows[-1].get("ok") is True, rows[-1].get("reason")
    assert (rows[-1]["content"] == BODY if name == "research_recall" else rows[-1]["items"][0]["url"] == URL)
    assert d.model.calls == 4 and d.reads == [URL]
    assert "continue_research" in str(d.model.requests[-1].get("tools"))


@pytest.mark.parametrize("finish", ["length", "content_filter"])
def test_incomplete_planner_batch_never_dispatches_even_parseable_calls(writer, finish):
    d = writer
    partial = _read(NEW_URL)
    partial.choices[0].finish_reason = finish
    d.model.responses.insert(1, partial)
    d.model.responses.append(_text_only(BODY + " " + URL))
    response = d.client.post("/chat", json=d.request)
    assert d.reads == [URL]
    assert response.status_code == 200, response.text[:140]
    data = response.json()
    assert NEW_URL not in str(data["rag"]["web_tools"])
    assert BODY in str(d.model.requests[-1]["messages"])
    if finish == "length":
        assert d.model.calls == 4
        assert "cut off" in str(d.model.requests[2]["messages"])
        assert "web_read" in str(d.model.requests[2]["tools"])
    else:
        assert d.model.calls == 3 and data["rag"]["web_tools"]["stop_reason"] == "access_blocked"
