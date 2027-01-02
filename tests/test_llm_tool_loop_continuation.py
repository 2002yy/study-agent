from __future__ import annotations

from types import SimpleNamespace

import pytest

from src.llm_client import run_tool_loop


def _text_only(text: str = "summary") -> SimpleNamespace:
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                finish_reason="stop",
                message=SimpleNamespace(content=text, tool_calls=[]),
            )
        ]
    )


def _tool_call(name: str = "web_search", arguments: str = '{"query":"q"}') -> SimpleNamespace:
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                finish_reason="tool_calls",
                message=SimpleNamespace(
                    content="",
                    tool_calls=[
                        SimpleNamespace(
                            id="call-1",
                            function=SimpleNamespace(name=name, arguments=arguments),
                        )
                    ],
                ),
            )
        ]
    )


class _Client:
    def __init__(self, responses: list[SimpleNamespace]) -> None:
        self.responses = list(responses)
        self.calls = 0
        self.requests: list[dict] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls += 1
        self.requests.append(dict(kwargs))
        return self.responses.pop(0)

    def with_options(self, *, max_retries: int):
        return self

    def __call__(self, **_kwargs):
        return self


def _install(monkeypatch, client: _Client) -> None:
    monkeypatch.setattr("src.llm_client.get_client", lambda **_kwargs: client)
    monkeypatch.setattr(
        "src.llm_client.get_model_name",
        lambda *_args, **_kwargs: "test-model",
    )


def _tools() -> list[dict]:
    return [{"type": "function", "function": {"name": "web_search", "parameters": {}}}]


def test_a_text_only_reply_can_be_continued_without_losing_evidence(monkeypatch) -> None:
    client = _Client([_text_only("I could not find it."), _tool_call(), _text_only("Final")])
    _install(monkeypatch, client)
    executed: list[str] = []
    stop: dict = {}

    def check(evidence, _text, _finish):
        return "Read an unread candidate." if not evidence else None

    result = run_tool_loop(
        [{"role": "user", "content": "research"}],
        tools=_tools(),
        execute_tool=lambda name, _arguments: executed.append(name) or {"ok": True},
        completion_check=check,
        max_model_calls=6,
        stop_state=stop,
        timeout=1.0,
    )

    assert executed == ["web_search"]
    assert result and result[0]["name"] == "web_search"
    assert stop["continuations"] == 1
    assert stop["reason"] == "completed"
    assert stop["completion_gap"] == "Read an unread candidate."


def test_a_continuation_does_not_need_an_extra_reserved_call(monkeypatch) -> None:
    client = _Client([_text_only(), _text_only()])
    _install(monkeypatch, client)
    stop: dict = {}
    seen = {"calls": 0}

    def check(_evidence, _text, _finish):
        seen["calls"] += 1
        return "continue" if seen["calls"] == 1 else None

    run_tool_loop(
        [{"role": "user", "content": "research"}],
        tools=_tools(),
        execute_tool=lambda _name, _arguments: {"ok": True},
        completion_check=check,
        max_model_calls=2,
        stop_state=stop,
        timeout=1.0,
    )

    assert client.calls == 2
    assert stop["continuations"] == 1
    assert stop["reason"] == "completed"


def test_continuations_are_bounded_and_report_the_unresolved_gap(monkeypatch) -> None:
    client = _Client([_text_only(), _text_only(), _text_only(), _text_only()])
    _install(monkeypatch, client)
    stop: dict = {}

    run_tool_loop(
        [{"role": "user", "content": "research"}],
        tools=_tools(),
        execute_tool=lambda _name, _arguments: {"ok": True},
        completion_check=lambda *_args: "continue",
        max_model_calls=10,
        max_continuations=2,
        stop_state=stop,
        timeout=1.0,
    )

    assert client.calls == 3
    assert stop["continuations"] == 2
    assert stop["reason"] == "continuation_limit"
    assert stop["completion_gap"] == "continue"


def test_a_gap_blocked_by_the_model_call_budget_is_not_completed(monkeypatch) -> None:
    client = _Client([_text_only()])
    _install(monkeypatch, client)
    stop: dict = {}

    run_tool_loop(
        [{"role": "user", "content": "research"}],
        tools=_tools(),
        execute_tool=lambda _name, _arguments: {"ok": True},
        completion_check=lambda *_args: "read an unread candidate",
        max_model_calls=1,
        stop_state=stop,
        timeout=1.0,
    )

    assert stop["reason"] == "model_call_budget"
    assert stop["completion_gap"] == "read an unread candidate"


def test_a_broken_completion_check_preserves_partial_status(monkeypatch) -> None:
    client = _Client([_text_only()])
    _install(monkeypatch, client)
    stop: dict = {}

    run_tool_loop(
        [{"role": "user", "content": "research"}],
        tools=_tools(),
        execute_tool=lambda _name, _arguments: {"ok": True},
        completion_check=lambda *_args: (_ for _ in ()).throw(RuntimeError("boom")),
        max_model_calls=10,
        stop_state=stop,
        timeout=1.0,
    )

    assert stop["reason"] == "unfinished_gap"
    assert stop["completion_check_error"] == "RuntimeError: boom"
    assert stop["completion_gap"] == "Research completion validation failed."


def test_flash_research_runs_past_old_round_limit_then_finishes_on_model_stop(monkeypatch):
    import time

    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny", lambda: None)
    client = _Client([_tool_call(arguments='{"query":"source %d"}' % i)
                      for i in range(97)] + [_text_only("Done")])
    _install(monkeypatch, client)
    calls = run_tool_loop(
        [{"role": "user", "content": "research"}],
        tools=_tools(), execute_tool=lambda *_: {"ok": True},
        max_rounds=None, max_model_calls=None, max_continuations=None,
        task_name="autonomous_research", deadline=time.monotonic() + 60,
    )
    assert len(calls) == 97 and client.calls == 98
    assert all(req["max_tokens"] == 393216 for req in client.requests)


def test_flash_research_fits_the_ledger_and_preserves_final_answer_reserve(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    monkeypatch.setenv("LLM_SPEND_INPUT_CNY_PER_MTOK", "2")
    monkeypatch.setenv("LLM_SPEND_OUTPUT_CNY_PER_MTOK", "8")
    client = _Client([_text_only("Ready")])
    _install(monkeypatch, client)
    for remaining in (.50, .205):
        monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny", lambda: remaining)
        stop = {}
        run_tool_loop(
            [{"role": "user", "content": "research"}],
            tools=_tools(), execute_tool=lambda *_: {"ok": True},
            task_name="autonomous_research", spend_reserve_cny=.20, stop_state=stop, timeout=1.0,
        )
    assert client.calls == 1
    assert 16384 < client.requests[0]["max_tokens"] < 37500
    assert stop["reason"] == "spend_reserve"
    details = stop["spend_stop"]
    assert details["answer_reserve_cny"] == .20 and details["remaining_cny"] == .205
    assert details["next_request_cny"] > details["remaining_cny"] - details["answer_reserve_cny"]
    assert details["prompt_upper"] > 0 and details["max_tokens"] > 0


@pytest.mark.parametrize("remaining", [.50, .26, .22, .205])
def test_budget_is_enforced_without_adding_planner_messages(monkeypatch, remaining):
    from src.llm_client import _request_prompt_upper
    from src.llm_spend_guard import reservation_cny
    from src.web.semantic_admission import TRANSPORT_REQUEST_OVERHEAD_CHARS

    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    monkeypatch.setenv("LLM_SPEND_INPUT_CNY_PER_MTOK", "2")
    monkeypatch.setenv("LLM_SPEND_OUTPUT_CNY_PER_MTOK", "8")
    client = _Client([_tool_call(arguments='{"query":"source %d"}' % i) for i in range(3)]
                     + [_text_only("RESEARCH_COMPLETE: supported")])
    _install(monkeypatch, client)
    monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny", lambda: remaining if client.calls else .5)
    stop = {}
    question = "落地预算 25 万元，含税费和保险。"
    run_tool_loop(
        [{"role": "user", "content": question}],
        tools=_tools(), execute_tool=lambda *_: {"status": "ok", "results": []},
        task_name="autonomous_research", spend_reserve_cny=.20, stop_state=stop, timeout=1.0, max_rounds=5,
    )
    assert "budget is tight" not in str(client.requests[0])
    if remaining == .205:
        assert client.calls == 1 and stop["reason"] == "spend_reserve"
        return
    assert client.calls == 4
    for req in client.requests[1:]:
        assert req["messages"][-1]["role"] == "tool"
        assert [m["content"] for m in req["messages"] if m["role"] == "user"] == [question]
        shape = {key: req.get(key) for key in ("messages", "tools", "model", "extra_body")}
        size = _request_prompt_upper(shape, provider_profile=None) + TRANSPORT_REQUEST_OVERHEAD_CHARS
        assert reservation_cny(prompt_chars=size, max_tokens=req["max_tokens"], attempts=1) <= remaining - .20


def test_planner_request_uses_a_4096_output_ceiling(monkeypatch) -> None:
    client = _Client([_tool_call(), _text_only()])
    _install(monkeypatch, client)
    run_tool_loop(
        [{"role": "user", "content": "research"}],
        tools=_tools(),
        execute_tool=lambda _name, _arguments: {"ok": True},
        max_model_calls=5,
        timeout=1.0,
    )
    assert client.requests[0]["max_tokens"] == 4096


def test_spend_headroom_stops_before_it_eats_the_answer_reserve(monkeypatch) -> None:
    client = _Client([_tool_call()])
    _install(monkeypatch, client)
    monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny", lambda: 0.10)
    monkeypatch.setattr(
        "src.llm_spend_guard.reservation_cny", lambda **_kwargs: 0.05
    )
    stop: dict = {}
    result = run_tool_loop(
        [{"role": "user", "content": "research"}],
        tools=_tools(),
        execute_tool=lambda _name, _arguments: {"ok": True},
        max_model_calls=5,
        spend_reserve_cny=0.20,
        stop_state=stop,
        timeout=1.0,
    )
    assert result == []
    assert client.calls == 0
    assert stop["reason"] == "spend_reserve"


def test_turn_ceiling_is_configurable_and_not_six(monkeypatch) -> None:
    from src.application.chat_research_publication import _turn_model_call_ceiling

    monkeypatch.delenv("RESEARCH_TURN_MAX_MODEL_CALLS", raising=False)
    assert _turn_model_call_ceiling() is None
    monkeypatch.setenv("RESEARCH_TURN_MAX_MODEL_CALLS", "16")
    assert _turn_model_call_ceiling() == 16
    monkeypatch.setenv("RESEARCH_TURN_MAX_MODEL_CALLS", "1")
    assert _turn_model_call_ceiling() == 8


def test_autonomous_budget_leaves_a_wide_answer_window() -> None:
    from src.tools.persistent_web_agent import (
        ANSWER_GENERATION_RESERVE_SECONDS,
        _answer_spend_reserve_cny,
        autonomous_budget,
    )

    normal = autonomous_budget(deep=False)
    deep = autonomous_budget(deep=True)
    assert normal.max_model_calls == normal.max_rounds is None
    assert deep.max_model_calls == deep.max_rounds is None
    assert normal.max_seconds == 1200
    assert deep.max_seconds == 3600
    assert (normal.max_searches, normal.max_reads, normal.max_tool_calls) == (None, None, None)
    assert (deep.max_searches, deep.max_reads, deep.max_tool_calls) == (None, None, None)
    assert ANSWER_GENERATION_RESERVE_SECONDS >= 180
    assert _answer_spend_reserve_cny(deep=True) > _answer_spend_reserve_cny(deep=False)


def test_standard_research_read_budget_is_wider() -> None:
    from src.web.research_recovery import STANDARD_BUDGET

    assert STANDARD_BUDGET.hard_seconds == 300
    assert STANDARD_BUDGET.max_reads == 20
    assert STANDARD_BUDGET.max_queries == 12


@pytest.mark.parametrize("scenario", ["find_original", "model_quota", "search_quota", "qualified_stop"])
def test_model_decides_whether_to_follow_a_firsthand_gap(monkeypatch, scenario):
    from src.tools.persistent_web_agent import PersistentWebToolAgent
    from tests.support.autonomous import FakeService

    vendor = "https://example.org/product"
    original = "https://github.com/example/project/issues/42"
    first_stop = "官方文档只有功能介绍，我没有找到实测数据。不能判断性能瓶颈。" + vendor
    if scenario == "find_original":
        first_stop = "RESEARCH_NEXT: 找项目原帖里的实测记录"
    elif scenario == "search_quota":
        first_stop = "RESEARCH_BLOCKED: search_quota prevents locating an original report"
    responses = [
        _tool_call(arguments='{"query":"Godot Jolt 破碎掉帧"}'),
        _tool_call("web_read", f'{{"url":"{vendor}"}}'),
        _text_only(first_stop),
    ]
    if scenario == "find_original":
        responses.extend([
            _tool_call(arguments='{"query":"Godot Jolt fracture creation profiling","site_key":"github"}'),
            _tool_call("web_read", f'{{"url":"{original}"}}'),
            _text_only("这份原帖的实测指向碰撞体创建。"),
        ])
    elif scenario == "model_quota":
        monkeypatch.setenv("WEB_AUTONOMOUS_MAX_MODEL_CALLS", "3")
    elif scenario == "search_quota":
        monkeypatch.setenv("WEB_AUTONOMOUS_MAX_SEARCHES", "1")
    client = _Client(responses)
    _install(monkeypatch, client)

    class Gateway:
        def search_detailed(self, query, **kwargs):
            results = [{"title": "Documentation", "url": vendor}]
            if scenario == "qualified_stop":
                results.append({"title": "Overview", "url": "https://example.org/overview"})
            return {"status": "ok", "results": results}

        def search_site(self, query, *, site_key, **kwargs):
            assert site_key == "github"
            assert any(
                "找项目原帖里的实测记录" in msg["content"]
                for msg in client.requests[-1]["messages"]
                if msg["role"] == "user"
            )
            return {"status": "ok", "results": [{"title": "Profiler trace", "url": original}]}

        def read(self, url, **kwargs):
            return {"ok": True, "url": url, "title": "Source",
                    "content": "Godot Jolt sample: body creation dominates the fracture frame."
                    if url == original else "Godot Jolt documentation: physics engine options."}

    service = FakeService()
    agent = PersistentWebToolAgent(gateway=Gateway(), research_service=service, run_loop=run_tool_loop)
    trace = agent.resolve(
        "Godot Jolt 石墙碎裂当帧卡顿。找真实项目的证据，判断我该先测哪一项。",
        research_intent=True,
    )

    assert service.created[0][1]["research_mode"] == "standard"
    assert not client.responses and not trace.error
    if scenario == "find_original":
        assert client.calls == 6
        assert "碰撞体创建" in trace.final_text
        assert original in trace.context_block()
    else:
        assert client.calls == 3
        assert original not in trace.context_block()
        stop = service.traces[-1][1]["continuity"]["research_stop"]
        if scenario == "search_quota":
            assert trace.stop_reason == "search_quota"
            assert not stop["model_declared_sufficient"] and not stop["synthesis_ready"]
        else:
            assert trace.stop_reason == "completed" and not trace.continuity_gap
            assert stop["model_declared_sufficient"] and stop["synthesis_ready"]
            assert trace.synthesis_review["draft"] == first_stop


def test_research_can_follow_many_new_routes_after_unsuccessful_attempts(monkeypatch):
    """Negative results do not consume a fixed allowance of completion reminders."""
    from src.tools.persistent_web_agent import PersistentWebToolAgent
    from tests.support.autonomous import FakeService

    source = "https://example.org/original"
    responses = []
    for i in range(5):
        responses.extend([
            _text_only(f"RESEARCH_NEXT: missing benchmark, try independent route {i}"),
            _tool_call(arguments=f'{{"query":"benchmark route {i}"}}'),
        ])
    responses.extend([
        _tool_call("web_read", f'{{"url":"{source}"}}'),
        _text_only("The original benchmark reports 20 ms."),
    ])
    client = _Client(responses)
    _install(monkeypatch, client)
    searches = []

    class Gateway:
        def search_detailed(self, query, **kwargs):
            searches.append(query)
            return {
                "status": "ok" if len(searches) == 5 else "empty",
                "results": [{"title": "Original benchmark", "url": source}] if len(searches) == 5 else [],
            }

        def read(self, url, **kwargs):
            return {"ok": True, "url": url, "content": "Original measured latency: 20 ms."}

    service = FakeService()
    agent = PersistentWebToolAgent(gateway=Gateway(), research_service=service, run_loop=run_tool_loop)
    trace = agent.resolve("Research benchmark latency", research_intent=True)

    assert not client.responses and not trace.error
    assert len(searches) == 5
    assert client.calls == 12
    assert trace.stop_reason == "completed"
    assert source in trace.context_block()


@pytest.mark.parametrize("scenario", ["same_draft", "explicit_blocker", "quota_refusal"])
def test_research_reports_partial_stop_instead_of_completed(monkeypatch, scenario):
    from src.tools.persistent_web_agent import PersistentWebToolAgent
    from tests.support.autonomous import FakeService

    responses = [_tool_call(arguments='{"query":"first benchmark"}')]
    if scenario == "same_draft":
        responses += [
            _text_only("RESEARCH_NEXT: try an independent benchmark"),
            _text_only("RESEARCH_NEXT: try an independent benchmark"),
        ]
    elif scenario == "explicit_blocker":
        responses += [_text_only("RESEARCH_BLOCKED: all permitted sources require login")]
    else:
        monkeypatch.setenv("WEB_AUTONOMOUS_MAX_SEARCHES", "1")
        responses += [
            _tool_call(arguments='{"query":"independent benchmark"}'),
            _text_only("RESEARCH_BLOCKED: search quota prevented further investigation"),
        ]
    client = _Client(responses)
    _install(monkeypatch, client)

    class Gateway:
        def search_detailed(self, query, **kwargs):
            return {"status": "empty", "results": []}

    service = FakeService()
    agent = PersistentWebToolAgent(gateway=Gateway(), research_service=service, run_loop=run_tool_loop)
    trace = agent.resolve("Research benchmark latency", research_intent=True)

    assert not client.responses and not trace.error
    assert trace.stop_reason != "completed"
    final = service.traces[-1][1]
    assert final["stop_reason"] == "sources_partially_read"
    assert final["continuity"]["research_stop"]["reason"] == trace.stop_reason
    if scenario == "quota_refusal":
        assert final["continuity"]["research_stop"]["quota_refusals"] == ["search_quota"]


def test_turn_ceiling_reserves_generation_capacity(monkeypatch):
    from src.tools.research_budget import autonomous_budget

    monkeypatch.setenv("RESEARCH_TURN_MAX_MODEL_CALLS", "8")
    monkeypatch.setenv("WEB_AUTONOMOUS_MAX_MODEL_CALLS", "160")
    monkeypatch.setenv("WEB_AUTONOMOUS_MAX_ROUNDS", "160")
    budget = autonomous_budget(False)
    assert budget.max_model_calls == budget.max_rounds == 4


def test_route_signatures_ignore_duplicate_and_irrelevant_query_variations():
    from src.tools.research_budget import research_route_signatures

    def search(query, result, **kwargs):
        return {"name": "web_search", "arguments": {"query": query, **kwargs}, "result": result}

    empty = {"status": "empty", "results": []}
    first = search("benchmark latency", empty)
    duplicate = search("BENCHMARK   latency", {"status": "duplicate"})
    equivalent = search("BENCHMARK latency", empty, max_results=10)
    independent = search("benchmark latency", empty, site_key="github")
    found = search("benchmark latency", {"status": "ok", "results": [{"url": "https://example.org/report"}]})
    assert len(research_route_signatures([first, duplicate, equivalent])) == 1
    assert len(research_route_signatures([first, independent, found])) == 3


def test_repeated_requests_keep_deduplication_until_the_total_call_limit(monkeypatch):
    from src.tools.persistent_web_agent import PersistentWebToolAgent
    from tests.support.autonomous import FakeService

    monkeypatch.setenv("WEB_AUTONOMOUS_MAX_MODEL_CALLS", "9")
    sent = []
    client = _Client([_tool_call(arguments='{"query":"same route"}') for _ in range(12)])
    _install(monkeypatch, client)

    class Gateway:
        def search_detailed(self, query, **kwargs):
            sent.append(query)
            return {"status": "empty", "results": []}

    service = FakeService()
    agent = PersistentWebToolAgent(gateway=Gateway(), research_service=service, run_loop=run_tool_loop)
    trace = agent.resolve("Research benchmark latency", research_intent=True)

    assert trace.stop_reason == "max_rounds" and client.calls == 9
    assert sent == ["same route"]
    assert "Repeated effective retrieval routes" not in str(client.requests[-1]["messages"])
    assert service.traces[-1][1]["continuity"]["research_stop"]["repeated_rounds"] >= 6


def test_model_can_change_course_after_repeated_local_lookups(monkeypatch):
    from src.tools.persistent_web_agent import PersistentWebToolAgent
    from tests.support.autonomous import FakeService

    client = _Client([_tool_call("research_find", '{"query":"missing phrase"}') for _ in range(8)] + [
        _text_only("RESEARCH_BLOCKED: routes_exhausted no relevant discussion available"),
    ])
    _install(monkeypatch, client)
    service = FakeService()
    agent = PersistentWebToolAgent(gateway=object(), research_service=service, run_loop=run_tool_loop)
    trace = agent.resolve("Research a missing phrase", research_intent=True)

    assert trace.stop_reason == "routes_exhausted" and client.calls == 9
    assert "No new matches from local lookup" not in str(client.requests[2]["messages"])
    assert not service.traces[-1][1]["continuity"]["research_stop"]["model_declared_sufficient"]


def test_new_local_match_pages_and_changed_results_are_progress():
    from src.tools.research_budget import research_route_signatures
    from src.tools.research_find import find_passages

    reads = [{"read_id": "R01", "source_id": "S01", "content": "abc abc"}]

    def lookup(**args):
        return {"name": "research_find", "arguments": args, "result": find_passages(reads, args)}

    calls = [lookup(query="abc"), lookup(query=" ABC ", limit=12)]
    assert len(research_route_signatures(calls)) == 1
    calls.extend([lookup(query="abc", limit=1), lookup(query="abc", offset=1)])
    assert len(research_route_signatures(calls)) == 3
    reads.append({"read_id": "R02", "source_id": "S02", "content": "abc"})
    calls.append(lookup(query="abc"))
    assert len(research_route_signatures(calls)) == 4


def test_long_research_state_retains_latest_read_without_choosing_next_action():
    from src.tools.web_agent import build_research_state

    searches = [
        {"name": "web_search", "arguments": {"query": "old query " + str(i) + " x" * 60},
         "result": {"status": "empty", "results": []}}
        for i in range(48)
    ]
    evidence = searches + [
        {"name": "web_read", "arguments": {"url": "https://example.org/latest"},
         "result": {"ok": True, "content": "actual benchmark evidence " * 100,
                    "url": "https://example.org/latest", "source_id": "S99", "read_id": "R99"}}
    ]
    state = build_research_state(evidence, next_round=50, max_rounds=96)
    assert "S99 R99" in state
    assert "48 searches" in state
    assert "next:" not in state


def _coverage_call(*items):
    import json

    return _tool_call("research_coverage", json.dumps({"items": list(items)}))


def _claim(key, status, refs=(), next_route=""):
    return {
        "id": key,
        "question": f"Check {key}",
        "status": status,
        "assessment": f"Assessment for {key}",
        "evidence_refs": list(refs),
        "next_route": next_route,
    }


def test_draft_review_can_discover_new_gap_and_return_to_same_research_run(monkeypatch):
    from src.tools.persistent_web_agent import PersistentWebToolAgent
    from tests.support.autonomous import FakeService

    docs = "https://example.org/docs"
    report = "https://example.org/benchmark"
    client = _Client([
        _coverage_call(_claim("api", "open", next_route="read docs")),
        _tool_call("web_read", f'{{"url":"{docs}"}}'),
        _coverage_call(_claim("api", "supported", ["R01"])),
        _text_only("RESEARCH_COMPLETE: documented API is understood"),
        _coverage_call(_claim("performance", "open", next_route="find measured report")),
        _tool_call("web_read", f'{{"url":"{report}"}}'),
        _coverage_call(_claim("performance", "supported", ["R02"])),
        _text_only("RESEARCH_READY: API is documented; measured report says 20 ms."),
    ])
    _install(monkeypatch, client)

    class Gateway:
        def read(self, url, **kwargs):
            return {
                "ok": True, "url": url, "title": "Original source",
                "content": "Measured latency is 20 ms." if url == report else "The API supports the documented operation.",
            }

    service = FakeService()
    agent = PersistentWebToolAgent(gateway=Gateway(), research_service=service, run_loop=run_tool_loop)
    trace = agent.resolve("Research the API and benchmark latency", research_intent=True)

    assert not client.responses and not trace.error
    assert trace.stop_reason == "completed"
    assert client.calls == 8
    assert len(service.created) == 1
    assert len(service.begun) == 1
    assert trace.synthesis_review["started"] and trace.synthesis_review["ready"]
    assert "20 ms" in trace.synthesis_review["outline"]
    assert "20 ms" in trace.synthesis_review["draft"]
    assert client.requests[3]["max_tokens"] == 4096
    assert client.requests[4]["max_tokens"] == 8192
    assert client.requests[-1]["max_tokens"] == 8192
    first_draft = [
        message["content"] for message in client.requests[4]["messages"]
        if str(message.get("content") or "").startswith("DRAFT MODE")
    ]
    last_draft = [
        message["content"] for message in client.requests[-1]["messages"]
        if str(message.get("content") or "").startswith("DRAFT MODE")
    ]
    assert len(first_draft) == len(last_draft) == 1
    assert docs in first_draft[0] and report not in first_draft[0]
    assert docs in last_draft[0] and report in last_draft[0]
    assert "Measured latency is 20 ms." in last_draft[0]
    assert str(client.requests[-1]["messages"]).count("Measured latency is 20 ms.") == 1
    assert "Measured latency is 20 ms." in trace.context_block()
    assert "each part of the original request" in last_draft[0]
    assert "Keep conditional results conditional" in last_draft[0]
    assert {item["id"] for item in trace.research_coverage} == {"api", "performance"}
    assert report in trace.context_block()
    assert docs in trace.context_block()
    assert any(
        "Before publication, act as the answer writer" in message.get("content", "")
        for message in client.requests[-1]["messages"]
        if message["role"] == "user"
    )
    final = service.traces[-1][1]["continuity"]
    assert final["research_stop"]["synthesis_ready"]
    assert len(final["coverage"]) == 2


def test_unresolved_coverage_is_not_hidden_by_a_completion_marker(monkeypatch):
    from src.tools.persistent_web_agent import PersistentWebToolAgent
    from tests.support.autonomous import FakeService

    source = "https://example.org/docs"
    client = _Client([
        _tool_call("web_read", f'{{"url":"{source}"}}'),
        _coverage_call(_claim("benchmark", "supported", ["R99"])),
        _text_only("RESEARCH_COMPLETE: supposedly done"),
        _text_only("RESEARCH_BLOCKED: routes_exhausted benchmark source unavailable"),
    ])
    _install(monkeypatch, client)

    class Gateway:
        def read(self, url, **kwargs):
            return {"ok": True, "url": url, "content": "Documentation describes the API."}

    agent = PersistentWebToolAgent(gateway=Gateway(), research_service=FakeService(), run_loop=run_tool_loop)
    trace = agent.resolve("Research benchmark latency", research_intent=True)

    assert not client.responses and not trace.error
    assert trace.stop_reason == "routes_exhausted"
    assert not trace.synthesis_review["ready"]
    assert any(
        "invalid evidence references" in message.get("content", "")
        for message in client.requests[-1]["messages"] if message["role"] == "user"
    )


def test_draft_review_shares_existing_call_ceiling(monkeypatch):
    from src.tools.persistent_web_agent import PersistentWebToolAgent
    from tests.support.autonomous import FakeService

    monkeypatch.setenv("WEB_AUTONOMOUS_MAX_MODEL_CALLS", "2")
    source = "https://example.org/docs"
    client = _Client([
        _tool_call("web_read", f'{{"url":"{source}"}}'),
        _text_only("RESEARCH_COMPLETE: preliminary answer"),
    ])
    _install(monkeypatch, client)

    class Gateway:
        def read(self, url, **kwargs):
            return {"ok": True, "url": url, "content": "Read-backed material."}

    agent = PersistentWebToolAgent(gateway=Gateway(), research_service=FakeService(), run_loop=run_tool_loop)
    trace = agent.resolve("Research API details", research_intent=True)

    assert trace.stop_reason == "model_call_budget"
    assert trace.synthesis_review["started"] and not trace.synthesis_review["ready"]
    assert trace.model_calls == client.calls == 2
    assert source in trace.context_block()


def test_visual_batch_is_delivered_in_metered_request_and_not_persisted(monkeypatch):
    from src.tools.research_visual import VisualWorkspace, VISUAL_NOTE_TOOL
    from src.web.video_frames import VIDEO_FRAMES_TOOL
    from src.web.tool_evidence import admit_tool_evidence
    from tests.test_video_frames import FRAME, URL, fake_reader

    workspace = VisualWorkspace(enabled=True, reader=fake_reader)
    note_args = {"frame_ids": [FRAME], "observation": "Visible object.", "uncertainty": "Only one sampled frame."}
    import json
    import time

    client = _Client([
        _tool_call("video_frames", json.dumps({"url": URL, "timestamps": [5400.5]})),
        _tool_call("research_visual_note", json.dumps(note_args)),
        _text_only("Finished"),
    ])
    _install(monkeypatch, client)
    def execute(name, arguments):
        if name == "video_frames":
            return workspace.sample(arguments, time.monotonic() + 20)
        return workspace.note(arguments)

    calls = run_tool_loop(
        [{"role": "user", "content": "Look at the video"}],
        tools=[VIDEO_FRAMES_TOOL, VISUAL_NOTE_TOOL], execute_tool=execute,
        max_rounds=4, max_model_calls=4, timeout=1.0,
        request_media_provider=workspace.messages,
        on_media_delivered=workspace.acknowledge_delivery,
    )
    assert client.calls == 3
    assert "data:image/jpeg;base64," not in json.dumps(client.requests[0]["messages"])
    assert "data:image/jpeg;base64," in json.dumps(client.requests[1]["messages"])
    assert "data:image/jpeg;base64," not in json.dumps(client.requests[2]["messages"])
    assert "base64" not in json.dumps(calls)
    assert calls[0]["result"]["delivery"] == "model_received"
    assert calls[1]["result"]["ok"]
    wire = [json.loads(msg["content"]) for msg in client.requests[2]["messages"]
            if msg["role"] == "tool"]
    for message, call in zip(wire, calls, strict=True):
        assert message["frames"] == [{"frame_id": FRAME, "requested_seconds": 5400.5}]
        assert call["result"]["frames"][0]["sha256"]
    assert wire[1]["observation_id"] == calls[1]["result"]["observation_id"]
    assert wire[1]["uncertainty"] == note_args["uncertainty"]
    assert len(admit_tool_evidence(calls, require_discovery=False)[0]) == 1


def test_auxiliary_model_calls_share_planner_ceiling(monkeypatch):
    client = _Client([
        _tool_call("video_inspect_local", "{}"),
        _tool_call("web_search", '{"query":"check"}'),
    ])
    _install(monkeypatch, client)
    delegated = 0

    def execute(name, arguments):
        nonlocal delegated
        if name == "video_inspect_local":
            delegated += 1
        return {"ok": True}

    state = {}
    calls = run_tool_loop(
        [{"role": "user", "content": "Check the source"}],
        tools=_tools(), execute_tool=execute,
        max_rounds=5, max_model_calls=3, timeout=1.0,
        auxiliary_model_calls=lambda: delegated, stop_state=state,
    )
    assert len(calls) == 2
    assert client.calls == 2
    assert delegated == 1
    assert state["model_calls"] == 3
    assert state["planner_model_calls"] == 2
    assert state["reason"] == "model_call_budget"


def test_refused_visual_request_never_authorizes_frame_notes_or_retries(monkeypatch):
    from src.tools.research_visual import VisualWorkspace
    from src.web.video_frames import VIDEO_FRAMES_TOOL
    from tests.test_video_frames import FRAME, URL, fake_reader
    import json
    import time

    workspace = VisualWorkspace(enabled=True, reader=fake_reader)
    refused = _text_only("")
    refused.choices[0].finish_reason = "content_filter"
    refused.choices[0].message.refusal = "The images were blocked."
    client = _Client([
        _tool_call("video_frames", json.dumps({"url": URL, "timestamps": [5400.5]})),
        refused,
    ])
    _install(monkeypatch, client)
    state = {}
    calls = run_tool_loop(
        [{"role": "user", "content": "Inspect the video"}],
        tools=[VIDEO_FRAMES_TOOL],
        execute_tool=lambda name, args: workspace.sample(args, time.monotonic() + 20),
        max_rounds=5, timeout=1.0, stop_state=state,
        request_media_provider=workspace.messages,
        on_media_delivered=workspace.acknowledge_delivery,
    )
    assert client.calls == 2
    assert state["reason"] == "access_blocked"
    assert "refused" in state["completion_gap"]
    assert calls[0]["result"]["delivery"] != "model_received"
    assert not workspace.note({
        "frame_ids": [FRAME], "observation": "guess", "uncertainty": "unknown",
    })["ok"]


def test_price_conflict_survives_autonomous_loop_compression_for_the_next_decision(monkeypatch):
    from src.tools.persistent_web_agent import PersistentWebToolAgent
    from tests.support.autonomous import FakeService

    urls = ["https://example.org/old", "https://news.example.net/new"]
    pages = {
        urls[0]: "2025-03-01 X9 标准版定价 18.88万元。" + "旧版说明。" * 800,
        urls[1]: "2026-04-01 内容由AI生成 X9 后驱标准版 16.88万元。" + "新版说明。" * 800,
    }

    class Gateway:
        def search_detailed(self, query, **kwargs):
            return {"status": "ok", "results": [{"title": "X9", "url": url} for url in urls]}

        def read(self, url, **kwargs):
            return {"ok": True, "url": url, "content": pages[url]}

    monkeypatch.setenv("WEB_TOOL_WORKING_CONTEXT_CHARS", "8000")
    monkeypatch.setenv("WEB_AUTONOMOUS_MAX_MODEL_CALLS", "6")
    client = _Client([
        _tool_call(), *[_tool_call("web_read", '{"url":"' + url + '"}') for url in urls],
        _tool_call("research_catalog", '{"view":"reads"}'),
        _tool_call("research_catalog", '{"view":"candidates"}'),
        _tool_call("web_search", '{"query":"X9 manufacturer current price"}'),
    ])
    _install(monkeypatch, client)
    agent = PersistentWebToolAgent(gateway=Gateway(), research_service=FakeService(), run_loop=run_tool_loop)
    agent.resolve("X9 价格怎么选？", research_intent=True)
    assert len(client.requests) == 6
    messages = client.requests[-1]["messages"]
    state = next(m["content"] for m in messages if m["role"] == "user" and "Price checks" in m["content"])
    assert "AI-label" in state and "match editions" in state
    assert "旧版说明" not in state and "新版说明" not in state
    sent = [m["content"] for m in messages if m["role"] == "tool"]
    assert any("cached_passage" in item and "18.88" in item for item in sent)
    assert any("cached_passage" in item and "16.88" in item for item in sent)
    assert any(t["function"]["name"] == "web_search" for t in client.requests[-1]["tools"])


@pytest.mark.parametrize("room,expected_calls", [(0.001, 2), (0.027, 3), (0.30, 3)])
def test_prior_page_cannot_crowd_out_review_of_the_latest_counterexample(monkeypatch, room, expected_calls):
    import json

    from src.llm_client import _request_prompt_upper
    from src.llm_spend_guard import reservation_cny
    from src.web.semantic_admission import TRANSPORT_REQUEST_OVERHEAD_CHARS

    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    monkeypatch.setenv("LLM_SPEND_INPUT_CNY_PER_MTOK", "2")
    monkeypatch.setenv("LLM_SPEND_OUTPUT_CNY_PER_MTOK", "8")
    urls = ["https://lab.example.org/old", "https://lab.example.org/revision"]
    client = _Client([_tool_call("web_read", json.dumps({"url": url})) for url in urls]
                     + [_text_only("stop")])
    _install(monkeypatch, client)
    reserve = .20
    monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny",
                        lambda: .60 if client.calls < 2 else reserve + room)
    pages = ["上版报告" * 1500, "更正：" + "实验条件" * 30 + "原数据不适用于新版。"]

    def execute(name, args):
        i = urls.index(args["url"])
        return dict(ok=True, read_id=f"R0{i+1}", url=urls[i], content=pages[i])

    stop = {}
    evidence = run_tool_loop(
        [{"role": "user", "content": "比较两个版本的实测条件"}],
        tools=[{"type": "function", "function": {"name": "web_read", "parameters": {}}}],
        execute_tool=execute, context_budget=60000, task_name="autonomous_research",
        spend_reserve_cny=reserve, stop_state=stop, timeout=1.0,
    )
    assert [row["result"]["content"] for row in evidence] == pages
    assert client.calls == expected_calls
    if expected_calls == 2:
        assert stop["reason"] == "spend_reserve"
        return

    req = client.requests[-1]
    old, new = [json.loads(row["content"]) for row in req["messages"] if row["role"] == "tool"]
    assert old["read_id"] == "R01" and new["content"] == pages[1]
    if room < .1:
        assert old["excerpt"] == pages[0][:240] and "content" not in old
        assert "R01=0:240" in str(req["messages"])
    else:
        assert old["content"] == pages[0]
    shape = {key: req.get(key) for key in ("messages", "tools", "model", "extra_body")}
    size = _request_prompt_upper(shape, provider_profile=None) + TRANSPORT_REQUEST_OVERHEAD_CHARS
    assert reservation_cny(prompt_chars=size, max_tokens=req["max_tokens"], attempts=1) <= room


@pytest.mark.parametrize("room", [0.00005, 0.008, 0.010])
def test_short_review_prices_complete_text_request_without_eating_reserve(monkeypatch, room):
    from src.llm_client import _request_prompt_upper
    from src.llm_spend_guard import reservation_cny

    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    monkeypatch.setenv("LLM_SPEND_INPUT_CNY_PER_MTOK", "2")
    monkeypatch.setenv("LLM_SPEND_OUTPUT_CNY_PER_MTOK", "8")
    client = _Client([_tool_call(), _text_only("done")])
    _install(monkeypatch, client)
    monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny",
                        lambda: .20 + room if client.calls else .80)
    stop = {}
    run_tool_loop(
        [{"role": "user", "content": "核实 Linux 版本的更正"}], tools=_tools(),
        execute_tool=lambda *_: {"status": "ok", "results": []},
        task_name="autonomous_research", spend_reserve_cny=.20, request_max_retries=0,
        stop_state=stop, timeout=1.0, max_rounds=2,
    )
    if room < .001:
        assert client.calls == 1 and stop["reason"] == "spend_reserve"
        return
    assert client.calls == 2
    sent = client.requests[-1]
    size = _request_prompt_upper(sent, provider_profile=None)
    cost = reservation_cny(prompt_chars=size, max_tokens=sent["max_tokens"], attempts=1)
    assert cost <= room and sent["max_tokens"] >= 512
    assert 0 <= room - cost < .00015


def test_failed_or_unaffordable_repricing_still_protects_the_writer(monkeypatch):
    from src import llm_client as lc
    from src.performance_budget import FLASH_MAX_OUTPUT_TOKENS

    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    monkeypatch.setattr("src.llm_spend_guard._pricing", lambda: (2, 8))
    client = _Client([_tool_call()])
    _install(monkeypatch, client)
    monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny", lambda: .208 if client.calls else .8)
    build = lc._request_payload
    priced = []

    def simulate_failure(**kwargs):
        if kwargs["max_tokens"] == FLASH_MAX_OUTPUT_TOKENS:
            priced.append(True)
            raise ValueError("cannot assemble preview")
        return build(**kwargs)

    monkeypatch.setattr(lc, "_request_payload", simulate_failure)
    stop = {}
    run_tool_loop(
        [{"role": "user", "content": "review"}], tools=_tools(), execute_tool=lambda *_: {"ok": True},
        task_name="autonomous_research", spend_reserve_cny=.2, request_max_retries=0, stop_state=stop, timeout=1.0,
    )
    assert priced and client.calls == 1 and stop["reason"] == "spend_reserve"
