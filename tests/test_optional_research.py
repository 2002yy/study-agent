"""Production chat and research dispatch with offline provider responses."""
import asyncio
from dataclasses import replace
import json
from threading import Event
from types import SimpleNamespace as N

from fastapi.testclient import TestClient
import pytest

from src import llm_client as llm
from src.api import app
from src.application.policy_chat_service import ExternalDataPolicyChatService
from src.application.runtime_repository import get_chat_service
from src.task_contract import (
    TaskAwarePedagogyEngine, TaskAwarePedagogyEvaluationService, route_request_with_task_contract,
)
from src.tools.persistent_web_agent import PersistentWebToolAgent
from tests.support.autonomous import FakeService
from tests.test_llm_tool_loop_continuation import _Client, _install, _text_only, _tool_call

QUESTION = "所以，目前 Linux 下用企业微信的最佳实践是？"
URL = "https://docs.example.org/platforms"
BODY = "本版仅列出了移动客户端。"


@pytest.fixture
def dispatch(monkeypatch, runtime_test_context):
    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "offline")
    monkeypatch.setenv("WEB_AUTONOMOUS_RESEARCH", "1")
    model = _Client([])
    _install(monkeypatch, model)
    web = FakeService()
    reads = []

    class Gateway:
        def read(self, url, **kwargs):
            reads.append(url)
            return dict(ok=True, url=url, content=BODY)

    agent = PersistentWebToolAgent(gateway=Gateway(), research_service=web, run_loop=llm.run_tool_loop)
    deps = replace(
        app.dependency_overrides[get_chat_service]().dependencies,
        pedagogy_engine=TaskAwarePedagogyEngine(),
        pedagogy_evaluation=TaskAwarePedagogyEvaluationService(None),
        route_request=route_request_with_task_contract, resolve_web_tools=agent.resolve,
        chat=llm.chat, async_stream_chat=llm.async_stream_chat,
    )
    service = ExternalDataPolicyChatService(runtime_test_context.repository, deps)
    monkeypatch.setitem(app.dependency_overrides, get_chat_service, lambda: service)
    return N(model=model, web=web, reads=reads, service=service, client=TestClient(app))


def test_auto_question_can_request_research_with_the_original_turn(dispatch):
    d = dispatch
    d.model.responses.extend([
        _tool_call("request_research", "{}"),
        _tool_call("web_read", json.dumps({"url": URL})),
        _text_only("只报告已列出的平台。 " + URL),
        _text_only(BODY + " " + URL),
    ])
    r = d.client.post("/chat", json=dict(
        user_input=QUESTION, web_policy="auto", cloud_context_policy="question_only",
        chat_history=[dict(role="user", content="SYNTHETIC_PRIVATE_CONTEXT")],
    ))
    assert r.status_code == 200
    assert d.model.requests[0].get("tools") and d.model.requests[0]["tool_choice"] == "auto"
    assert d.reads == [URL] and len(d.web.created) == 1
    data = r.json()
    assert "SYNTHETIC_PRIVATE_CONTEXT" not in str(d.model.requests)
    assert data["route"]["task_contract"]["task_intent"] == "quick_answer"
    assert data["rag"]["web_tools"]["policy_reason"] == "model_requested_research"
    calls = data["rag"]["external_data_policy"]["external_calls"]
    assert [c["purpose"] for c in calls if c["purpose"] in {"answer_generation", "research_choice"}] == [
        "research_choice", "answer_generation",
    ]
    assert "web_results" not in calls[0]["data_categories"]
    assert "web_results" in calls[-1]["data_categories"]
    assert data["route"]["answer_generation_calls"] == 2
    assert data["rag"]["web_tools"]["read_usable"] == 1
    assert BODY in str(d.model.requests[-1]["messages"]) and "tools" not in d.model.requests[-1]
    assert URL in data["reply"] and d.model.calls == 4
    assert d.service.repository.get_chat_turn(data["turn_id"]).assistant_message == data["reply"]


@pytest.fixture
def stored_research(dispatch, monkeypatch):
    """Run automatic selection and reading against a real local research store."""
    from src.application.web_lookup_service import WebLookupService
    from src.repositories.web_lookup_repository import WebLookupRepository

    d = dispatch
    lookup = WebLookupService(WebLookupRepository(d.service.repository.database), object())
    monkeypatch.setattr(d.service.dependencies.resolve_web_tools.__self__, "research_service", lookup)
    return lookup


@pytest.fixture
def failed_writer(dispatch, monkeypatch, stored_research):
    d, lookup = dispatch, stored_research
    d.model.responses.extend([
        _tool_call("request_research", "{}"),
        _tool_call("web_read", json.dumps({"url": URL})),
        _text_only("核实支持范围。 " + URL),
    ])
    # Simulate a provider failure on the writer after the research has committed.
    create = d.model.chat.completions.create

    def fail_writer(**kwargs):
        if not d.model.responses:
            raise RuntimeError("offline writer error")
        return create(**kwargs)

    monkeypatch.setattr(d.model.chat.completions, "create", fail_writer)
    response = d.client.post("/chat", json=dict(
        user_input=QUESTION, web_policy="auto", turn_id="selected", session_id="session",
    ))
    assert response.status_code == 502 and d.reads == [URL]
    turn = d.service.repository.get_chat_turn("selected")
    assert turn.status == "failed" and turn.route_snapshot["research_requested_by_model"]
    run = lookup.latest_owned_by_turn("selected")
    assert run.status == "completed" and run.provider_status == "found"
    assert run.id == turn.rag_snapshot["web_tools"]["run_id"]
    return lookup


@pytest.mark.parametrize("retry_twice", [False, True])
def test_retry_uses_selected_read_without_researching_again(dispatch, failed_writer, retry_twice):
    d = dispatch
    if retry_twice:
        failed = d.client.post("/chat", json=dict(
            retry_of_turn_id="selected", user_input=QUESTION, session_id="session", web_policy="auto",
            turn_id="retry",
        ))
        assert failed.status_code == 502
    d.model.responses.append(_text_only(BODY + " " + URL))
    r = d.client.post("/chat", json=dict(
        retry_of_turn_id="retry" if retry_twice else "selected", user_input="替换的问题",
        session_id="session", web_policy="auto",
    ))
    assert r.status_code == 200
    data = r.json()
    assert data["route"].get("research_requested_by_model") is True
    assert data["route"]["task_contract"]["task_intent"] == "quick_answer"
    assert data["rag"]["web_tools"]["run_id"] == failed_writer.latest_owned_by_turn("selected").id
    assert not failed_writer.latest_owned_by_turn(data["turn_id"])
    assert d.reads == [URL] and d.model.calls == 4 and "tools" not in d.model.requests[-1]
    assert BODY in str(d.model.requests[-1]["messages"]) and URL in data["reply"]
    assert "替换的问题" not in str(d.model.requests[-1]["messages"])


@pytest.mark.parametrize("change", ["owner", "thread", "question", "partial", "cross_task", "candidate"])
def test_retry_rejects_unrelated_or_unread_material(monkeypatch, dispatch, failed_writer, change):
    run = failed_writer.latest_owned_by_turn("selected")
    context = run.research_context
    if change == "owner":
        context["owner"]["turn_id"] = "someone-else"
    elif change == "thread":
        run = replace(run, owner_thread_id="different")
    elif change == "question":
        run = replace(run, query="different")
    elif change == "partial":
        run = replace(run, status="partial")
    elif change == "cross_task":
        context["tool_trace"]["evidence_calls"][0]["cross_task"] = True
    else:
        context["tool_trace"]["evidence_status"] = "candidate_only"
    monkeypatch.setattr(failed_writer, "get", lambda run_id: run)
    r = dispatch.client.post("/chat", json=dict(
        retry_of_turn_id="selected", user_input=QUESTION, session_id="session", web_policy="auto",
    ))
    assert r.status_code == 409
    assert dispatch.reads == [URL] and dispatch.model.calls == 3


def test_resume_between_research_commit_and_writer_start(dispatch, failed_writer):
    # Recreate the last durable chat snapshot before the writer-start CAS.
    # The research database already committed the original run independently.
    d = dispatch
    repo = d.service.repository
    original = repo.get_chat_turn("selected")
    repo.update_chat_turn(
        original.id, assistant_message="", status="interrupted",
        route_snapshot={**original.route_snapshot, "answer_generation_calls": 1},
        rag_snapshot={"web_tools": {"enabled": False}},
    )
    d.model.responses.append(_text_only(BODY + " " + URL))
    r = d.client.post("/chat", json=dict(
        continuation_of_turn_id="selected", user_input=QUESTION, session_id="session", web_policy="auto",
    ))
    assert r.status_code == 200
    assert len(failed_writer.repository.list_by_owner_turn("selected")) == 1
    assert d.model.calls == 4 and "tools" not in d.model.requests[-1]
    assert BODY in str(d.model.requests[-1]["messages"])


@pytest.mark.parametrize("options", [{"web_policy": "off"}, {"web_policy": "ask"},
                                     {"web_policy": "auto", "conversation_instruction": "不要联网"}])
def test_retry_does_not_inherit_research_consent(dispatch, failed_writer, options):
    d = dispatch
    d.model.responses.append(_text_only("本次只使用已有知识。"))
    r = d.client.post("/chat", json=dict(
        retry_of_turn_id="selected", user_input=QUESTION, session_id="session", **options,
    ))
    assert r.status_code == 200
    assert not r.json()["rag"]["web_tools"]["enabled"]
    assert d.reads == [URL] and d.model.calls == 4 and "tools" not in d.model.requests[-1]
    assert BODY not in str(d.model.requests[-1]["messages"])


@pytest.mark.parametrize("question,options,offer", [
    ("同步有时卡住，怎么查？", {}, True),
    ("Why does the second batch of smash burgers brown less than the first in the same skillet?", {}, True),
    (QUESTION, {"web_policy": "off"}, False),
    (QUESTION, {"web_policy": "ask"}, False),
    (QUESTION, {"web_policy": "invalid"}, False),
    (QUESTION, {"web_policy": "ask", "web_consent": True}, True),
    (QUESTION, {"task_intent": "quick_answer"}, False),
    ("不要联网，" + QUESTION, {}, False),
    ("Please don't browse. " + QUESTION, {}, False),
    (QUESTION, {"conversation_instruction": "本次不要联网"}, False),
])
def test_no_extra_call_for_direct_answers(dispatch, question, options, offer):
    dispatch.model.responses.append(_text_only("先看当前条件。"))
    result = dispatch.client.post("/chat", json={"user_input": question, "web_policy": "auto", **options})
    assert result.status_code == 200 and result.json()["reply"] == "先看当前条件。"
    assert bool(dispatch.model.requests[0].get("tools")) is offer
    assert dispatch.model.calls == 1 and not dispatch.web.created


def test_plain_text_cannot_invoke_the_tool(dispatch):
    dispatch.model.responses.append(_text_only("request_research({})"))
    r = dispatch.client.post("/chat", json=dict(user_input=QUESTION, web_policy="auto"))
    assert r.json()["reply"] == "request_research({})"
    assert not dispatch.web.created


def test_model_cannot_supply_a_replacement_query(dispatch):
    dispatch.model.responses.append(_tool_call("request_research", '{"query":"different"}'))
    r = dispatch.client.post("/chat", json=dict(user_input=QUESTION, web_policy="auto"))
    assert r.status_code == 502 and not dispatch.web.created


@pytest.mark.parametrize("policy", ["off", "ask"])
def test_unsolicited_tool_choice_is_not_consent(dispatch, policy):
    dispatch.model.responses.append(_tool_call("request_research", "{}"))
    dispatch.client.post("/chat", json=dict(user_input=QUESTION, web_policy=policy))
    assert "tools" not in dispatch.model.requests[0]
    assert dispatch.model.calls == 1 and not dispatch.web.created


def test_cancel_wins_before_research(dispatch):
    def cancel(**kwargs):
        assert "tools" in kwargs
        dispatch.service.repository.request_turn_cancel("turn_choice", expected_operation_id="op_choice")
        return _tool_call("request_research", "{}")

    dispatch.model.chat.completions.create = cancel
    r = dispatch.client.post("/chat", json=dict(
        user_input=QUESTION, web_policy="auto", turn_id="turn_choice", operation_id="op_choice",
    ))
    assert r.status_code == 499 and not dispatch.web.created
    assert dispatch.service.repository.get_chat_turn("turn_choice").status == "cancelled"


def test_no_readable_body_no_unchecked_writer(dispatch):
    dispatch.model.responses.extend([
        _tool_call("request_research", "{}"),
        _text_only("RESEARCH_BLOCKED: routes_exhausted"),
        _text_only("unverified candidate"),
    ])
    r = dispatch.client.post("/chat", json=dict(user_input=QUESTION, web_policy="auto"))
    assert r.status_code == 200 and dispatch.web.created
    assert "unverified candidate" not in r.json()["reply"]
    assert dispatch.model.calls == 2


def _stream_client(monkeypatch, batches):
    requests = []

    async def create(**options):
        requests.append(options)

        async def chunks():
            for content, name, args, reason in batches.pop(0):
                call = N(index=0, function=N(name=name, arguments=args))
                yield N(choices=[N(finish_reason=reason, delta=N(
                    content=content, tool_calls=[call] if name or args else [],
                ))])

        return chunks()

    client = N(chat=N(completions=N(create=create)))
    client.with_options = lambda **kwargs: client
    monkeypatch.setattr(llm, "get_async_client", lambda **kwargs: client)
    return requests


def test_stream_promotes_before_prose_and_buffers_publication(monkeypatch, dispatch):
    requests = _stream_client(monkeypatch, [
        [(None, "request_research", "{", None), (None, None, "}", "tool_calls")],
        [(BODY, None, None, None), (" " + URL, None, None, "stop")],
    ])
    dispatch.model.responses.extend([
        _tool_call("web_read", json.dumps({"url": URL})), _text_only("核实支持范围。 " + URL),
    ])
    response = dispatch.client.post("/chat/stream", json=dict(user_input=QUESTION, web_policy="auto"))
    assert "event: done" in response.text, response.text[-550:]
    assert len(requests) == 2 and "tools" in requests[0] and "tools" not in requests[1]
    assert dispatch.reads == [URL] and BODY in str(requests[1]["messages"])
    assert response.text.count("event: token") == 1
    assert response.text.count("event: rag") == 2


def test_stream_continues_interrupted_writer_with_original_sources(monkeypatch, dispatch, stored_research):
    from tests.test_stream_disconnect_cancels_research import _consume

    d = dispatch
    requests = _stream_client(monkeypatch, [
        [(None, "request_research", "{}", "tool_calls")],
        [("unpublished", None, None, "stop")],
        [(BODY + " " + URL, None, None, "stop")],
    ])
    d.model.responses.extend([
        _tool_call("web_read", json.dumps({"url": URL})), _text_only("核实支持范围。 " + URL),
    ])

    class DisconnectDuringWriter:
        async def is_disconnected(self):
            return len(requests) == 2

    body = asyncio.run(_consume(
        d.service, stored_research, DisconnectDuringWriter(), "session", "selected", question=QUESTION,
    ))
    assert "event: token" not in body
    turn = d.service.repository.get_chat_turn("selected")
    assert turn.status == "interrupted" and not turn.assistant_message
    r = d.client.post("/chat/stream", json=dict(
        continuation_of_turn_id="selected", user_input=QUESTION, session_id="session", web_policy="auto",
    ))
    assert "event: done" in r.text and "unpublished" not in r.text
    assert len(requests) == 3 and "tools" not in requests[-1] and BODY in str(requests[-1]["messages"])
    assert d.reads == [URL] and len(stored_research.repository.list_by_owner_turn("selected")) == 1
    assert d.service.repository.get_chat_turn("selected").route_snapshot["answer_generation_calls"] == 3


def test_disconnect_during_model_selected_research_cancels_same_turn(monkeypatch, dispatch):
    from tests.test_stream_disconnect_cancels_research import CancelRecordingResearchService, _consume

    started, release = Event(), Event()
    research = CancelRecordingResearchService()

    def read(url, **kwargs):
        started.set()
        assert release.wait(4)
        return dict(ok=True, url=url, content=BODY)

    class Disconnect:
        async def is_disconnected(self):
            return started.is_set()

    def cancel(turn_id, **kwargs):
        research.cancelled.append(turn_id)
        release.set()

    monkeypatch.setattr(research, "cancel_owned_by_turn", cancel)
    monkeypatch.setattr(dispatch.service.dependencies.resolve_web_tools.__self__.gateway, "read", read)
    requests = _stream_client(monkeypatch, [[(None, "request_research", "{}", "tool_calls")]])
    dispatch.model.responses.extend([
        _tool_call("web_read", json.dumps({"url": URL})), _text_only("已读取。 " + URL),
    ])
    body = asyncio.run(_consume(
        dispatch.service, research, Disconnect(), "choice-session", "turn-switch", question=QUESTION,
    ))
    assert started.is_set() and research.cancelled == ["turn-switch"]
    assert len(requests) == 1 and "event: done" not in body and "event: token" not in body


@pytest.mark.parametrize("args,reason,prefix", [
    ('{"url":"https://invalid.example/"}', "tool_calls", ""),
    ("{}", "length", ""),
    ("{}", "tool_calls", "正文已开始"),
])
def test_invalid_or_late_stream_choice_never_opens_web(monkeypatch, dispatch, args, reason, prefix):
    requests = _stream_client(monkeypatch, [[(prefix, "request_research", args, reason)]])
    dispatch.client.post("/chat/stream", json=dict(user_input=QUESTION, web_policy="auto"))
    assert len(requests) == 1 and requests[0].get("tools")
    assert not dispatch.web.created and not dispatch.model.calls


def test_explicit_research_skips_optional_choice(dispatch):
    dispatch.model.responses.extend([
        _tool_call("web_read", json.dumps({"url": URL})), _text_only("已查证。 " + URL),
        _text_only(BODY + " " + URL),
    ])
    r = dispatch.client.post("/chat", json=dict(user_input=QUESTION, task_intent="research", web_policy="auto"))
    assert r.status_code == 200 and dispatch.reads == [URL]
    assert dispatch.model.calls == 3
    assert "web_search" in str(dispatch.model.requests[0]["tools"])
    assert "request_research" not in str(dispatch.model.requests[0]["tools"])


@pytest.mark.parametrize("setting", ["WEB_TOOL_ENABLED", "WEB_AUTONOMOUS_RESEARCH"])
def test_unavailable_tools_preserve_direct_answer(monkeypatch, dispatch, setting):
    monkeypatch.setenv(setting, "0")
    dispatch.model.responses.append(_text_only("无法联网核实。"))
    r = dispatch.client.post("/chat", json=dict(user_input=QUESTION, web_policy="auto"))
    assert r.status_code == 200 and not dispatch.web.created
    assert "tools" not in dispatch.model.requests[0]


def test_answer_reserve_never_funds_optional_research(monkeypatch, dispatch):
    monkeypatch.setenv("WEB_AUTONOMOUS_ANSWER_RESERVE_CNY", ".2")
    monkeypatch.setenv("LLM_SPEND_INPUT_CNY_PER_MTOK", "2")
    monkeypatch.setenv("LLM_SPEND_OUTPUT_CNY_PER_MTOK", "8")
    monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny", lambda: .2)
    dispatch.model.responses.append(_text_only("先按现有资料回答。"))
    r = dispatch.client.post("/chat", json=dict(user_input=QUESTION, web_policy="auto"))
    assert r.status_code == 200 and "tools" not in dispatch.model.requests[0]
    assert not dispatch.web.created


def test_recheck_budget_when_choice_completes(monkeypatch, dispatch):
    def request(**kwargs):
        assert "tools" in kwargs
        monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny", lambda: 0)
        return _tool_call("request_research", "{}")

    dispatch.model.chat.completions.create = request
    r = dispatch.client.post("/chat", json=dict(user_input=QUESTION, web_policy="auto"))
    assert r.status_code == 502 and not dispatch.web.created


@pytest.fixture
def isolated_spend(monkeypatch):
    from tests.support.spend import clean_spend_environment

    yield from clean_spend_environment(monkeypatch)


def test_same_turn_reserves_choice_research_and_writer_separately(
    isolated_spend, tmp_path, monkeypatch, dispatch,
):
    from src.infrastructure.sqlite.database import RuntimeDatabase
    from src.llm_spend_guard import experiment_spend
    from tests.support.spend import configure_spend_environment

    db = tmp_path / "offline.db"
    RuntimeDatabase(db).initialize()
    configure_spend_environment(monkeypatch, db, experiment="offline-choice")
    dispatch.model.responses.extend([
        _tool_call("request_research", "{}"),
        _tool_call("web_read", json.dumps({"url": URL})),
        _text_only("核实支持范围。 " + URL),
        _text_only(BODY + " " + URL),
    ])
    r = dispatch.client.post("/chat", json=dict(user_input=QUESTION, web_policy="auto"))
    assert r.status_code == 200
    ledger = experiment_spend()
    assert ledger["calls"] == dispatch.model.calls == 4
    assert 0 < ledger["reserved_micros"] <= ledger["cap_micros"]


def test_chat_repository_search_leaves_checks_to_the_model(dispatch, monkeypatch, tmp_path):
    from src.web.persistent_tool_gateway import PersistentGeneralWebGateway
    from tests.test_github_snapshot_source_evidence_integration import (
        COMMIT_SHA, FakeChecksService, _service,
    )

    checks = FakeChecksService()
    service = _service(tmp_path, checks)
    service._auto_include_ci = True
    gateway = PersistentGeneralWebGateway(service, work_item_service=checks)
    agent = dispatch.service.dependencies.resolve_web_tools.__self__
    monkeypatch.setattr(agent, "gateway", gateway)
    repo = "https://github.com/openai/example"
    message = "已核查指定提交。"
    dispatch.model.responses.extend([
        _tool_call("github_search", json.dumps({"repo_url": repo, "query": "prepare chat turn"})),
        _tool_call("github_checks", json.dumps({"repo_url": repo, "ref": COMMIT_SHA})),
        _text_only(message), _text_only(message),
    ])
    response = dispatch.client.post("/chat", json=dict(
        user_input=f"查一下 {repo} 的 prepare_chat_turn 和对应的 CI", task_intent="research",
        web_policy="auto",
    ))
    assert response.status_code == 200
    assert len(checks.calls) == 1 and checks.calls[0]["ref"] == COMMIT_SHA
    sent = [m for m in dispatch.model.requests[1]["messages"] if m["role"] == "tool"]
    search = json.loads(sent[-1]["content"])
    assert search["commit_sha"] == COMMIT_SHA and search["ci_association"]["association"] == "not_requested"
