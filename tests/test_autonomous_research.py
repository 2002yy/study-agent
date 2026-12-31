"""Autonomous research path: model chooses, the wrapper bounds."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from types import SimpleNamespace

import pytest

from src.tools.persistent_web_agent import (
    AUTONOMOUS_DEEP_FLAG,
    AUTONOMOUS_RESEARCH_FLAG,
    AutonomousBudget,
    AutonomousToolBudget,
    PersistentWebToolAgent,
    autonomous_budget,
)
from tests.support.autonomous import (
    FakeRunLoop,
    FakeService,
    autonomous_agent as _agent,
)


def test_autonomous_loop_runs_inside_the_experiment_spend_scope(monkeypatch):
    monkeypatch.setenv(AUTONOMOUS_RESEARCH_FLAG, "1")
    monkeypatch.setenv("LLM_SPEND_EXPERIMENT_ID", "rab-test")
    seen: dict[str, str] = {}

    class ScopeLoop(FakeRunLoop):
        def __call__(self, messages, **kwargs):
            from src.llm_spend_guard import current_scope

            scope = current_scope()
            seen["experiment"] = scope.experiment if scope else ""
            seen["purpose"] = scope.purpose if scope else ""
            seen["run_id"] = scope.run_id if scope else ""
            seen["operation_id"] = scope.operation_id if scope else ""
            return []

    agent = _agent(ScopeLoop(), FakeService())

    agent.resolve("Godot Jolt limitations", research_intent=True)

    assert seen == {
        "experiment": "rab-test",
        "purpose": "autonomous_research",
        "run_id": "run-auto",
        "operation_id": "op-auto",
    }


def test_autonomous_normal_research_uses_the_existing_loop(monkeypatch):
    monkeypatch.setenv(AUTONOMOUS_RESEARCH_FLAG, "1")
    monkeypatch.delenv(AUTONOMOUS_DEEP_FLAG, raising=False)
    service = FakeService()
    loop = FakeRunLoop()
    agent = _agent(loop, service)

    trace = agent.resolve(
        "Godot Jolt physics limitations for breakable structures",
        research_intent=True,
    )

    assert trace.run_id == "run-auto"
    assert trace.answer_deadline is not None
    assert service.created[0][1]["run_kind"] == "autonomous_research"
    assert service.created[0][1]["research_mode"] == "standard"
    assert loop.kwargs[0]["task_name"] == "autonomous_research"
    assert loop.kwargs[0]["max_rounds"] is None
    assert isinstance(loop.kwargs[0]["execute_tool"], AutonomousToolBudget)
    assert "You decide the next action" in loop.messages[0][0]["content"]
    assert "Decide when the evidence is sufficient" in loop.messages[0][0]["content"]
    assert "48 searches" not in loop.messages[0][0]["content"]
    assert service.traces and service.traces[0][0] == "run-auto"


def test_explicit_github_research_uses_autonomy_but_direct_lookup_keeps_shortcut(monkeypatch):
    monkeypatch.delenv(AUTONOMOUS_RESEARCH_FLAG, raising=False)
    loop = FakeRunLoop()
    agent = _agent(loop)
    agent.resolve("research a public topic", research_intent=True)
    assert loop.kwargs and loop.kwargs[0]["task_name"] == "autonomous_research"

    # A GitHub URL is not a reason to downgrade a real research task.
    loop2 = FakeRunLoop()
    agent2 = _agent(loop2)
    agent2.resolve("review https://github.com/o/r/pull/1", research_intent=True)
    assert loop2.kwargs and loop2.kwargs[0]["task_name"] == "autonomous_research"
    assert "github_pr_review_context" in {
        tool["function"]["name"] for tool in loop2.kwargs[0]["tools"]
    }
    loop3 = FakeRunLoop()
    _agent(loop3).resolve("review https://github.com/o/r/pull/1")
    assert loop3.kwargs and loop3.kwargs[0]["task_name"] != "autonomous_research"


def test_explicit_deep_defaults_to_autonomous_and_the_old_switch_is_inert(monkeypatch):
    monkeypatch.setenv(AUTONOMOUS_RESEARCH_FLAG, "1")
    monkeypatch.setenv("WEB_DEEP_BACKEND", "legacy")
    monkeypatch.delenv("WEB_AUTONOMOUS_DEEP_ENABLED", raising=False)
    service = FakeService()
    loop = FakeRunLoop()
    agent = _agent(loop, service)
    agent.resolve("deep topic", research_intent=True, deep_requested=True)
    # New deep requests run on the autonomous loop by default.
    assert loop.kwargs[0]["task_name"] == "autonomous_research"
    assert loop.kwargs[0]["max_rounds"] is None
    assert "Decide when the evidence is sufficient" in loop.messages[0][0]["content"]
    assert "96 searches" not in loop.messages[0][0]["content"]
    assert service.traces[0][0] == "run-auto"

    # The retired switch no longer selects an engine: the autonomous loop runs
    # and the deleted legacy executor is never invoked.
    service2 = FakeService()
    loop2 = FakeRunLoop()
    agent2 = _agent(loop2, service2)
    agent2.resolve("deep topic", research_intent=True, deep_requested=True)
    assert loop2.kwargs[0]["task_name"] == "autonomous_research"
    assert service2.executed == []


def test_ordinary_research_runs_autonomously_when_the_loop_is_wired(monkeypatch):
    monkeypatch.delenv(AUTONOMOUS_RESEARCH_FLAG, raising=False)
    service = FakeService()
    loop = FakeRunLoop()
    agent = _agent(loop, service)

    agent.resolve("compare two libraries", research_intent=True)

    assert loop.kwargs[0]["task_name"] == "autonomous_research"
    assert service.created[0][1]["research_mode"] == "standard"
    prompt = loop.messages[0][0]["content"]
    assert "providers_busy" in prompt
    assert "This is not an empty" in prompt


def test_no_wired_loop_uses_shared_web_tool_path(monkeypatch):
    monkeypatch.setenv(AUTONOMOUS_RESEARCH_FLAG, "1")
    service = FakeService()
    agent = PersistentWebToolAgent(
        gateway=SimpleNamespace(),
        research_service=service,
    )
    trace = agent.resolve("compare two libraries", research_intent=True)

    assert service.created[0][1]["run_kind"] == "chat_tool_loop"
    assert service.executed == []
    assert trace is not None


def test_budget_blocks_only_the_exhausted_kind():
    executed: list[str] = []

    def execute(name, arguments):
        executed.append(name)
        return {"ok": True, "name": name}

    budget = AutonomousBudget(
        max_rounds=4,
        max_searches=1,
        max_reads=2,
        max_model_calls=4,
        max_tool_calls=10,
        max_seconds=60,
    )
    gate = AutonomousToolBudget(
        execute, budget, deadline=time.monotonic() + 60
    )

    assert gate("web_search", {"query": "a"})["ok"] is True
    blocked_search = gate("web_search", {"query": "b"})
    assert blocked_search["status"] == "budget_exhausted"
    assert blocked_search["reason"] == "search_quota"

    assert gate("web_read", {"url": "https://a.example"})["ok"] is True
    assert gate("web_read", {"url": "https://b.example"})["ok"] is True
    assert gate("web_read", {"url": "https://c.example"})["reason"] == "read_quota"
    assert executed == ["web_search", "web_read", "web_read"]
    assert gate.snapshot()["searches"] == gate.snapshot()["max_searches"] == 1


def test_wall_clock_blocks_every_tool():
    budget = AutonomousBudget(
        max_rounds=4,
        max_searches=4,
        max_reads=4,
        max_model_calls=4,
        max_tool_calls=10,
        max_seconds=10,
    )
    gate = AutonomousToolBudget(
        lambda name, arguments: {"ok": True},
        budget,
        deadline=100.0,
        clock=lambda: 101.0,
    )

    assert gate("web_search", {"query": "a"})["reason"] == "wall_time"
    assert gate("web_read", {"url": "https://a.example"})["reason"] == "wall_time"


def test_state_provider_keeps_evidence_without_budget_countdowns(monkeypatch):
    monkeypatch.setenv(AUTONOMOUS_RESEARCH_FLAG, "1")
    loop = FakeRunLoop()
    _agent(loop).resolve("research topic", research_intent=True)

    state_provider = loop.kwargs[0]["state_provider"]
    block = state_provider(
        [
            {
                "name": "web_read",
                "arguments": {"url": "https://docs.example.org/a"},
                "result": {
                    "ok": True,
                    "url": "https://docs.example.org/a",
                    "content": "SECRET BODY",
                },
            }
        ],
        2,
    )

    assert "[research_state]" in block
    assert "read_ok: docs.example.org" in block
    for label in ("budget: tools", "remaining:", "model calls", "searches 0"):
        assert label not in block
    assert "SECRET BODY" not in block


def test_access_warning_allows_fresh_routes_and_clears_after_success(monkeypatch):
    monkeypatch.setenv(AUTONOMOUS_RESEARCH_FLAG, "1")
    loop = FakeRunLoop()
    _agent(loop).resolve("research topic", research_intent=True)
    callbacks = loop.kwargs[0]
    calls = []
    for i in range(8):
        calls.append({"name": "web_read", "arguments": {"url": f"https://example.org/{i}"},
                      "result": {"ok": False, "error": "unsafe_or_empty_url"}})
        state = callbacks["state_provider"](calls, i + 2)
        assert callbacks["round_stop_check"]() is None
    assert "8 consecutive page reads failed" in state
    calls.append({"name": "web_read", "arguments": {"url": "https://other.org/"},
                  "result": {"ok": True, "content": "Article body" * 30}})
    assert "consecutive page reads failed" not in callbacks["state_provider"](calls, 10)


def test_autonomous_budget_defaults_and_env_override(monkeypatch):
    normal = autonomous_budget(deep=False)
    deep = autonomous_budget(deep=True)
    assert (normal.max_rounds, normal.max_searches, normal.max_reads) == (None, None, None)
    assert (normal.max_model_calls, normal.max_tool_calls) == (None, None)
    assert normal.max_seconds == 1200
    assert (deep.max_rounds, deep.max_searches, deep.max_reads) == (None, None, None)
    assert (deep.max_model_calls, deep.max_tool_calls) == (None, None)
    assert deep.max_seconds == 3600

    monkeypatch.setenv("WEB_AUTONOMOUS_MAX_ROUNDS", "3")
    assert autonomous_budget(deep=False).max_rounds == 3


def test_cancel_requested_stops_the_loop(monkeypatch):
    monkeypatch.setenv(AUTONOMOUS_RESEARCH_FLAG, "1")
    service = FakeService()
    service.tool_trace_cancel_requested = lambda *_args: True
    class CancellingLoop(FakeRunLoop):
        def __call__(self, messages, **kwargs):
            self.kwargs.append(kwargs)
            if kwargs["should_cancel"]():
                raise RuntimeError("tool_loop_cancelled")
            return []

    agent = _agent(CancellingLoop(), service)
    trace = agent.resolve("research topic", research_intent=True)

    assert "tool_loop_cancelled" in trace.error
    assert service.traces and "tool_loop_cancelled" in service.traces[0][1]["error"]


def test_total_tool_quota_blocks_every_kind():
    budget = AutonomousBudget(
        max_rounds=4,
        max_searches=4,
        max_reads=4,
        max_model_calls=4,
        max_tool_calls=1,
        max_seconds=60,
    )
    gate = AutonomousToolBudget(
        lambda _name, _arguments: {"ok": True},
        budget,
        deadline=time.monotonic() + 60,
    )

    assert gate("web_search", {"query": "a"})["ok"] is True
    blocked = gate("web_read", {"url": "https://a.example"})
    assert blocked["reason"] == "tool_quota"


def test_read_receives_the_remaining_wall_time():
    captured: list[float] = []
    budget = AutonomousBudget(
        max_rounds=4,
        max_searches=4,
        max_reads=4,
        max_model_calls=4,
        max_tool_calls=10,
        max_seconds=60,
    )
    gate = AutonomousToolBudget(
        lambda _name, _arguments: {"ok": True},
        budget,
        deadline=100.0,
        clock=lambda: 90.0,
        read_execute=lambda arguments, remaining: (
            captured.append(remaining),
            {"ok": True, "url": arguments["url"]},
        )[1],
    )

    gate("web_read", {"url": "https://a.example"})
    assert captured == [10.0]


def test_partial_rounds_are_persisted_before_the_final_trace(monkeypatch):
    monkeypatch.setenv(AUTONOMOUS_RESEARCH_FLAG, "1")
    service = FakeService()
    partial_calls = [
        {
            "name": "web_read",
            "arguments": {"url": "https://docs.example.org/a"},
            "result": {"ok": True, "url": "https://docs.example.org/a", "content": "x"},
        }
    ]

    class OneRoundLoop(FakeRunLoop):
        def __call__(self, messages, **kwargs):
            kwargs["stop_state"]["reason"] = "deadline"
            kwargs["stop_state"]["model_calls"] = 2
            kwargs["on_round"](partial_calls)
            return partial_calls

    trace = _agent(OneRoundLoop(), service).resolve(
        "research topic", research_intent=True
    )

    assert trace.stop_reason == "deadline"
    assert trace.model_calls == 2
    assert trace.tool_calls == 0
    assert trace.error == ""
    flags = [row[1]["final"] for row in service.traces]
    assert flags == [False, True]
    assert service.traces[0][1]["stop_reason"] == "sources_partially_read"
    assert service.traces[1][1]["stop_reason"] == "sources_partially_read"


def test_provider_failure_keeps_partial_calls_and_reports_the_error(monkeypatch):
    monkeypatch.setenv(AUTONOMOUS_RESEARCH_FLAG, "1")
    service = FakeService()
    calls = [
        {
            "name": "web_read",
            "arguments": {"url": "https://docs.example.org/a"},
            "result": {"ok": True, "url": "https://docs.example.org/a", "content": "x"},
        }
    ]

    class FailingLoop(FakeRunLoop):
        def __call__(self, messages, **kwargs):
            kwargs["stop_state"]["reason"] = "provider_error"
            kwargs["stop_state"]["error"] = "RuntimeError: provider down"
            kwargs["on_round"](calls)
            return calls

    trace = _agent(FailingLoop(), service).resolve(
        "research topic", research_intent=True
    )

    assert "provider down" in trace.error
    assert trace.stop_reason == "provider_error"
    assert [row[1]["final"] for row in service.traces] == [False, True]
    assert service.traces[1][1]["stop_reason"] == "chat_tool_loop_failed"
    assert service.traces[1][1]["calls"] == calls


def test_turn_model_budget_counts_autonomous_calls(monkeypatch):
    monkeypatch.setenv("RESEARCH_TURN_MAX_MODEL_CALLS", "64")
    from types import SimpleNamespace

    import pytest

    from src.application.chat_service import ChatService

    failed: list[object] = []
    fake = SimpleNamespace(fail_turn=lambda prepared: failed.append(prepared))
    prepared = SimpleNamespace(
        rag={"web_tools": {"model_calls": 64, "semantics": None}}
    )

    with pytest.raises(TimeoutError, match="research_model_call_budget_exhausted"):
        ChatService._check_research_model_budget(fake, prepared, 1)
    assert failed


def _budget_for(execute):
    return AutonomousToolBudget(
        execute,
        AutonomousBudget(30, 10, 10, 30, 50, 600),
        time.monotonic() + 300,
        read_execute=lambda arguments, _remaining: execute("web_read", arguments),
        search_execute=lambda arguments, _deadline: execute("web_search", arguments),
    )


def test_duplicate_search_is_refused_without_spending_search_budget():
    executed: list[str] = []

    def execute(name, arguments):
        executed.append(str(arguments.get("query") or arguments.get("url")))
        return {"ok": True, "status": "ok", "results": []}

    budget = _budget_for(execute)
    first = budget("web_search", {"query": "Godot Jolt"})
    second = budget("web_search", {"query": "  Godot   Jolt "})
    changed = budget("web_search", {"query": "Godot Jolt limitations"})

    assert first["status"] == "ok"
    assert second["status"] == "duplicate"
    assert second["reason"] == "duplicate_query"
    assert changed["status"] == "ok"
    assert executed == ["Godot Jolt", "Godot Jolt limitations"]
    assert budget.snapshot()["searches"] == 2


def test_duplicate_search_returns_only_unattempted_leads_from_the_same_route():
    def execute(name, args):
        if name == "web_read":
            return {"ok": False, "error": "blocked"}
        site = args.get("site_key", "broad")
        return {"status": "ok", "results": [{"url": f"https://example.org/{site}/{i}"} for i in range(5)]}

    gate = _budget_for(execute)
    gate("web_search", {"query": "Release notes", "site_key": "github"})
    gate("web_search", {"query": "Release notes"})
    gate("web_read", {"url": "https://example.org/broad/0"})
    result = gate("web_search", {"query": "release   NOTES"})
    assert result["status"] == "duplicate" and not result["results"]
    assert result["unread_candidates"] == ["https://example.org/broad/1", "https://example.org/broad/2"]
    assert gate.snapshot()["searches"] == 2


def test_duplicate_successful_read_reuses_the_existing_body():
    executed: list[str] = []

    def execute(_name, arguments):
        executed.append(str(arguments.get("url")))
        return {"ok": True, "url": arguments.get("url"), "content": "body " * 300}

    budget = _budget_for(execute)
    first = budget("web_read", {"url": "https://example.org/a/"})
    second = budget("web_read", {"url": "https://example.org/a"})

    assert first["ok"] is True
    assert second["ok"] is True
    assert second["cached"] is True and second["duplicate"] is True
    assert second["content"] == "body " * 300
    assert executed == ["https://example.org/a/"]
    assert budget.snapshot()["reads"] == 1


def test_a_failed_read_can_be_retried_with_another_mode():
    executed: list[str] = []

    def execute(_name, arguments):
        executed.append(str(arguments.get("url")))
        return {"ok": False, "url": arguments.get("url"), "error": "js_shell"}

    budget = _budget_for(execute)
    first = budget("web_read", {"url": "https://example.org/a"})
    second = budget("web_read", {"url": "https://example.org/a"})

    assert first["ok"] is False
    assert second["ok"] is False
    assert len(executed) == 2
    assert budget.snapshot()["reads"] == 2

def test_a_short_shell_read_can_be_retried_once_with_browse():
    executed: list[str] = []

    def execute(_name, arguments):
        mode = str(arguments.get("mode") or "auto")
        executed.append(mode)
        if mode == "browse":
            return {"ok": True, "url": arguments.get("url"), "content": "full article " * 100}
        return {"ok": True, "url": arguments.get("url"), "content": "Please enable JavaScript"}

    budget = _budget_for(execute)
    auto = budget("web_read", {"url": "https://example.org/app"})
    browse = budget("web_read", {"url": "https://example.org/app", "mode": "browse"})
    again = budget("web_read", {"url": "https://example.org/app", "mode": "browse"})

    assert auto["ok"] is True
    assert browse["ok"] is True
    assert again["cached"] is True
    assert executed == ["auto", "browse"]

def test_a_section_anchor_is_a_different_read_identity():
    executed: list[str] = []

    def execute(_name, arguments):
        executed.append(str(arguments.get("url")))
        return {"ok": True, "url": arguments.get("url"), "content": "section body " * 100}

    budget = _budget_for(execute)
    budget("web_read", {"url": "https://docs.example/page#install"})
    budget("web_read", {"url": "https://docs.example/page#upgrade"})
    budget("web_read", {"url": "https://docs.example/page#install"})

    assert len(executed) == 2
    assert budget.snapshot()["reads"] == 2


def test_video_window_ocr_and_comment_page_are_different_reads():
    executed: list[dict] = []

    def execute(_name, arguments):
        executed.append(dict(arguments))
        return {"ok": True, "url": arguments.get("url"), "content": "body " * 300}

    budget = _budget_for(execute)
    url = "https://video.example/watch?v=1"
    budget("web_read", {"url": url, "start_seconds": 0})
    budget("web_read", {"url": url, "start_seconds": 120})
    budget("web_read", {"url": url, "start_seconds": 0, "include_ocr": True})
    budget("web_read", {"url": url, "mode": "comments", "comment_page": 1})
    budget("web_read", {"url": url, "mode": "comments", "comment_page": 2})

    assert len(executed) == 5
    assert budget.snapshot()["reads"] == 5


def test_a_deeper_max_chars_is_allowed_and_a_shallower_one_is_cached():
    executed: list[int] = []

    def execute(_name, arguments):
        executed.append(int(arguments.get("max_chars") or 8000))
        return {"ok": True, "url": arguments.get("url"), "content": "body " * 300}

    budget = _budget_for(execute)
    url = "https://example.org/article"
    first = budget("web_read", {"url": url, "max_chars": 4000})
    deeper = budget("web_read", {"url": url, "max_chars": 8000})
    shallower = budget("web_read", {"url": url, "max_chars": 2000})

    assert first.get("cached") is None
    assert deeper.get("cached") is None
    assert shallower["cached"] is True
    assert executed == [4000, 8000]

def test_a_cached_read_survives_an_exhausted_network_read_quota():
    executed: list[str] = []

    def execute(_name, arguments):
        executed.append(str(arguments.get("url")))
        return {"ok": True, "url": arguments.get("url"), "content": "body " * 300}

    budget = AutonomousToolBudget(
        execute,
        AutonomousBudget(30, 10, 1, 30, 50, 600),
        time.monotonic() + 300,
        read_execute=lambda arguments, _remaining: execute("web_read", arguments),
    )
    url = "https://example.org/a"
    first = budget("web_read", {"url": url})
    cached = budget("web_read", {"url": url})
    blocked = budget("web_read", {"url": "https://example.org/b"})

    assert first.get("cached") is None
    assert cached["cached"] is True
    assert blocked["reason"] == "read_quota"
    assert executed == [url]


def test_a_short_shell_read_is_not_cached_as_a_body():
    executed: list[str] = []

    def execute(_name, arguments):
        executed.append(str(arguments.get("url")))
        return {"ok": True, "url": arguments.get("url"), "content": "Please enable JavaScript"}

    budget = _budget_for(execute)
    url = "https://example.org/app"
    budget("web_read", {"url": url})
    budget("web_read", {"url": url})

    assert len(executed) == 2

def test_a_read_gets_a_stable_source_id_and_can_be_recalled_without_a_read():
    executed: list[str] = []

    def execute(_name, arguments):
        executed.append(str(arguments.get("url")))
        return {
            "ok": True,
            "url": arguments.get("url"),
            "title": "Official docs",
            "content": "release notes body " * 80,
        }

    budget = AutonomousBudget(30, 10, 1, 30, 50, 600)
    gate = AutonomousToolBudget(
        execute,
        budget,
        time.monotonic() + 300,
        read_execute=lambda arguments, _remaining: execute("web_read", arguments),
    )
    read = gate("web_read", {"url": "https://docs.example/release"})
    recalled = gate("research_recall", {"source_id": read["source_id"]})
    by_url = gate("research_recall", {"url": "https://docs.example/release"})
    by_query = gate("research_recall", {"query": "release notes"})

    assert read["source_id"] == "S01"
    assert recalled["cached"] is True
    assert "release notes body" in recalled["content"]
    assert by_url["source_id"] == "S01"
    assert by_query["source_id"] == "S01"
    assert executed == ["https://docs.example/release"]
    assert gate.snapshot()["reads"] == 1


def test_research_recall_survives_an_exhausted_read_quota():
    def execute(_name, arguments):
        return {
            "ok": True,
            "url": arguments.get("url"),
            "title": "T",
            "content": "body " * 300,
        }

    gate = AutonomousToolBudget(
        execute,
        AutonomousBudget(30, 10, 1, 30, 50, 600),
        time.monotonic() + 300,
        read_execute=lambda arguments, _remaining: execute("web_read", arguments),
    )
    read = gate("web_read", {"url": "https://example.org/a"})
    gate("web_read", {"url": "https://example.org/b"})
    recalled = gate("research_recall", {"source_id": read["source_id"]})

    assert recalled["ok"] is True
    assert recalled["cached"] is True


def test_resume_index_tracks_open_questions_and_keeps_prior_leads_out_of_live_cache():
    def execute(_name, arguments):
        return {"ok": True, "url": arguments["url"], "content": "fresh body " * 100}

    gate = _budget_for(execute)
    calls = []
    for i in range(1, 28):
        url = f"https://example.org/{i}"
        calls.append({
            "name": "web_read", "arguments": {"url": url},
            "result": {"read_id": f"R{i:02}", "source_id": f"S{i:02}", "ok": True,
                       "url": url, "title": "升级说明" if i == 4 else "Docs",
                       "content": "stored body " * 100},
        })
    calls[0]["cross_task"] = True
    old = {**calls[0], "result": {**calls[0]["result"], "read_id": "R02", "content": "old " * 100}}
    assert gate.seed_from_calls([old, *calls]) == 27
    gate.seed_coverage([{"id": "gap", "question": "pending", "assessment": "check references",
                         "status": "conflicting", "evidence_refs": ["R03"]}])
    line = gate.source_state_line(gap="怎么升级")
    assert "R03" in line and "R04" in line and "R27" in line
    assert gate("research_recall", {"read_id": "R02"})["content"].startswith("stored")
    assert gate.hydrate_calls([old])[0]["result"]["content"].startswith("old")
    assert gate("research_recall", {"read_id": "R01"})["answer_eligible"] is False
    found = gate("research_find", {"query": "stored", "read_id": "R01"})
    assert found["items"][0]["answer_eligible"] is False
    assert gate("web_read", calls[0]["arguments"])["content"].startswith("fresh")


def test_one_source_keeps_a_record_per_read_and_recalls_each_body():
    contents = {
        "https://docs.example/page#install": "install section: run the installer. " * 60,
        "https://docs.example/page#upgrade": "upgrade section: migrate the database. " * 60,
    }
    executed: list[str] = []

    def execute(_name, arguments):
        url = str(arguments.get("url"))
        executed.append(url)
        return {
            "ok": True,
            "url": url,
            "title": "Official docs",
            "content": contents[url],
        }

    gate = AutonomousToolBudget(
        execute,
        AutonomousBudget(30, 10, 10, 30, 50, 600),
        time.monotonic() + 300,
        read_execute=lambda arguments, _remaining: execute("web_read", arguments),
    )
    install = gate("web_read", {"url": "https://docs.example/page#install"})
    upgrade = gate("web_read", {"url": "https://docs.example/page#upgrade"})

    assert install["source_id"] == upgrade["source_id"] == "S01"
    assert install["read_id"] == "R01"
    assert upgrade["read_id"] == "R02"
    assert len(executed) == 2

    # The newest body must not hide the earlier section.
    by_query = gate("research_recall", {"source_id": "S01", "query": "installer"})
    assert by_query["read_id"] == "R01"
    assert "install section" in by_query["content"]

    exact = gate("research_recall", {"read_id": "R02"})
    assert exact["read_id"] == "R02"
    assert "upgrade section" in exact["content"]
    assert exact["url"].endswith("#upgrade")
    for args in ({"read_id": "R99", "source_id": "S01"}, {"read_id": "R02", "source_id": "S02"},
                 {"read_id": "R99", "query": "installer"}):
        missing = gate("research_recall", args)
        assert not missing["ok"] and "content" not in missing

    listed = gate("research_recall", {"source_id": "S01"})
    assert [read["read_id"] for read in listed["reads"]] == ["R01", "R02"]
    assert listed["read_id"] == "R02"


def test_a_short_normal_read_is_cached_seeded_and_recallable():
    executed: list[str] = []

    def execute(_name, arguments):
        executed.append(str(arguments.get("url")))
        return {
            "ok": True,
            "url": arguments.get("url"),
            "title": "Short note",
            "content": "Dependency injection keeps construction outside the caller.",
        }

    gate = _budget_for(execute)
    first = gate("web_read", {"url": "https://docs.example/note"})
    again = gate("web_read", {"url": "https://docs.example/note"})

    assert first["read_usable"] is True
    assert first["source_id"] == "S01"
    assert again["cached"] is True
    assert executed == ["https://docs.example/note"]

    seeded = _budget_for(lambda *_: {})
    restored = seeded.seed_from_calls([
        {
            "name": "web_read",
            "arguments": {"url": "https://docs.example/note"},
            "result": {
                "ok": True,
                "url": "https://docs.example/note",
                "title": "Short note",
                "content": "Dependency injection keeps construction outside the caller.",
                "read_id": "R01",
            },
        }
    ])
    recall = seeded("research_recall", {"read_id": "R01"})

    assert restored == 1
    assert recall["ok"] is True
    assert "Dependency injection" in recall["content"]


def test_a_short_shell_is_not_a_source_and_cannot_be_recalled():
    def execute(_name, arguments):
        if arguments.get("mode") == "browse":
            return {
                "ok": True,
                "url": arguments.get("url"),
                "title": "App",
                "content": "real rendered body " * 120,
            }
        return {
            "ok": True,
            "url": arguments.get("url"),
            "content": "Please enable JavaScript",
        }

    gate = AutonomousToolBudget(
        execute,
        AutonomousBudget(30, 10, 10, 30, 50, 600),
        time.monotonic() + 300,
        read_execute=lambda arguments, _remaining: execute("web_read", arguments),
    )
    shell = gate("web_read", {"url": "https://example.org/app"})

    assert shell["ok"] is True
    assert shell["read_usable"] is False
    assert "source_id" not in shell
    missing = gate("research_recall", {"source_id": "S01"})
    assert missing["ok"] is False
    assert missing["available"] == []
    assert missing["skipped"][0]["reason"] == "inadequate_content"
    assert gate.snapshot()["unusable_reads"] == 1

    adequate = gate("web_read", {"url": "https://example.org/app", "mode": "browse"})
    assert adequate["source_id"] == "S01"
    assert adequate["read_id"] == "R01"
    assert gate.snapshot()["reads"] == 2


@pytest.mark.parametrize("name,args,duplicate,reason", [
    ("web_search", {"query": "Godot Jolt"}, {"query": " godot  jolt "}, "search_in_flight"),
    ("web_read", {"url": "https://example.org/a/"}, {"url": "https://example.org/a"}, "read_in_flight"),
])
@pytest.mark.parametrize("failure", ["none", "returned", "raised"])
def test_in_flight_duplicates_do_not_spend_quota_and_release_on_exit(name, args, duplicate, reason, failure):
    entered, release = Event(), Event()
    executed = []

    def execute(_name, arguments):
        executed.append(arguments)
        entered.set()
        assert release.wait(5)
        if len(executed) == 1 and failure == "raised":
            raise RuntimeError("provider failed")
        if len(executed) == 1 and failure == "returned":
            return {"ok": False, "error": "provider failed", "provider_errors": ["failed"]}
        if name == "web_search":
            return {"ok": True, "status": "ok", "results": []}
        return {"ok": True, "url": arguments["url"], "content": "body " * 300}

    gate = _budget_for(execute)
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(gate, name, args)
        try:
            assert entered.wait(5)
            refused = gate(name, duplicate)
            assert refused["status"] == "duplicate" and refused["reason"] == reason
            assert refused["ok"] is False
            assert gate.snapshot()["tool_calls"] == 1
        finally:
            release.set()
        if failure == "raised":
            with pytest.raises(RuntimeError, match="provider failed"):
                first.result(timeout=5)
        else:
            assert first.result(timeout=5)["ok"] is (failure == "none")

    again = gate(name, duplicate)
    if failure != "none":
        assert again["ok"] is True and len(executed) == 2
    elif name == "web_search":
        assert again["reason"] == "duplicate_query" and len(executed) == 1
    else:
        assert again["cached"] is True and len(executed) == 1
    assert gate.snapshot()["searches" if name == "web_search" else "reads"] == len(executed)


def test_late_shallow_read_does_not_replace_deep_cache():
    entered, release = Event(), Event()

    def execute(_name, arguments):
        if arguments["max_chars"] == 2000:
            entered.set()
            assert release.wait(5)
        return {"ok": True, "url": arguments["url"], "content": "body " * 300}

    gate = _budget_for(execute)
    url = "https://example.org/a"
    with ThreadPoolExecutor(max_workers=1) as pool:
        shallow = pool.submit(gate, "web_read", {"url": url, "max_chars": 2000})
        try:
            assert entered.wait(5)
            deep = gate("web_read", {"url": url, "max_chars": 8000})
        finally:
            release.set()
        assert shallow.result(timeout=5)["read_id"] != deep["read_id"]
    cached = gate("web_read", {"url": url, "max_chars": 8000})
    assert cached["cached"] is True and cached["read_id"] == deep["read_id"]
    assert gate.snapshot()["reads"] == 2


@pytest.mark.parametrize("name,quota", [("web_read", "read_quota"), ("web_search", "search_quota")])
def test_parallel_admission_never_overspends_kind_quota(name, quota):
    barrier = Barrier(16, timeout=5)
    gate = AutonomousToolBudget(
        lambda _name, _args: {"ok": True, "status": "ok"},
        AutonomousBudget(30, 3, 3, 30, 50, 600),
        time.monotonic() + 300,
    )

    def invoke(index):
        barrier.wait()
        return gate(name, {"url": f"https://example.org/{index}", "query": f"query {index}"})

    with ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(invoke, range(16)))
    assert sum(row["ok"] is True for row in results) == 3
    assert sum(row.get("reason") == quota for row in results) == 13
    assert gate.snapshot()["tool_calls"] == 3
    assert gate.snapshot()["reads" if name == "web_read" else "searches"] == 3


def test_model_can_expand_catalog_within_remaining_room_and_continue_at_exact_boundary():
    from src.llm_spend_guard import serialized_request_chars

    gate = _budget_for(lambda *_: None)
    args = {"view": "platforms", "limit": 1000}
    gate.recall_room = lambda: 1_000_000
    full = gate("research_catalog", args)
    assert len(full["items"]) == full["total"] > 30 and full["next_offset"] is None
    assert len(gate("research_catalog", {"view": "platforms"})["items"]) == 12
    room = serialized_request_chars(gate("research_catalog", {**args, "limit": 37}))
    gate.recall_room = lambda: room
    first = gate("research_catalog", args)
    assert first["next_offset"] == 37 and serialized_request_chars(first) <= room
    second = gate("research_catalog", {**args, "offset": first["next_offset"]})
    assert first["items"] + second["items"] == full["items"][:second["next_offset"]]
    gate.recall_room = lambda: 1
    assert gate("research_catalog", args)["reason"] == "catalog_context"
    gate.recall_room = lambda: None
    assert gate("research_catalog", args)["next_offset"] == 30


def test_catalog_recovers_old_candidates_without_network_or_read_quota():
    executed = []

    def execute(name, arguments):
        executed.append((name, arguments))
        if name == "web_search":
            return {
                "status": "ok",
                "results": [
                    {"url": f"https://example.org/{i}", "title": f"candidate {i}", "snippet": "not evidence"}
                    for i in range(25)
                ],
            }
        return {"ok": True, "url": arguments["url"], "content": "actual measured body " * 80}

    gate = _budget_for(execute)
    gate("web_search", {"query": "benchmark", "site_key": "github"})
    gate("web_read", {"url": "https://example.org/0"})
    page = gate("research_catalog", {"view": "candidates", "status": "unread", "offset": 20})
    assert page["total"] == 24 and len(page["items"]) == 4
    assert page["items"][-1]["url"] == "https://example.org/24"
    assert "snippet" not in page["items"][-1]
    reads = gate("research_catalog", {"view": "reads"})
    assert reads["items"][0]["read_id"] == "R01"
    assert reads["items"][0]["status"] == "usable"
    assert gate.snapshot()["searches"] == 1 and gate.snapshot()["reads"] == 1
    assert len(executed) == 2


def test_catalog_and_duplicate_suppression_survive_same_question_resume():
    calls = [
        {"name": "web_search", "arguments": {"query": "old query"},
         "result": {"status": "ok", "results": [{"url": "https://example.org/old", "title": "Old"}]}},
        {"name": "web_search", "arguments": {"query": "retry query"},
         "result": {"status": "failed", "error": "timeout"}},
    ]
    gate = _budget_for(lambda name, arguments: {
        "status": "ok", "results": [{"url": "https://example.org/retry", "title": "Retry succeeded"}],
    })
    gate.seed_catalog(calls, same_question=True)
    cached = gate("web_search", {"query": "old query"})
    assert cached["status"] == "ok"
    assert cached["cached"] and cached["resumed"]
    assert cached["results"][0]["url"] == "https://example.org/old"
    assert not cached.get("error")
    assert gate.snapshot()["searches"] == 0
    assert gate("web_search", {"query": "retry query"})["status"] == "ok"
    assert gate("research_catalog", {"view": "candidates"})["total"] == 2
    assert gate("research_catalog", {"view": "searches"})["total"] == 3
    assert gate.snapshot()["searches"] == 1


def test_catalog_follows_usable_body_links_and_preserves_discovery_origin():
    first = "https://example.org/article"
    linked = "https://example.org/original-report"
    blocked = "https://example.org/challenge"
    hidden = "https://example.org/challenge-link"

    def execute(name, arguments):
        if name == "web_search":
            return {"status": "ok", "results": [{"url": first, "title": "Article"}]}
        if arguments["url"] == blocked:
            return {"ok": True, "url": blocked, "content": "Please enable JavaScript",
                    "links": [{"url": hidden, "title": "Challenge link"}]}
        return {"ok": True, "url": arguments["url"], "content": "actual report details " * 80,
                "links": [{"url": linked, "title": "Original report"},
                          {"url": "http://127.0.0.1/private", "title": "Invalid"}]}

    gate = _budget_for(execute)
    gate("web_search", {"query": "benchmark"})
    parent = gate("web_read", {"url": first})
    gate("web_read", {"url": blocked})
    unread = gate("research_catalog", {"view": "candidates", "status": "unread"})
    assert unread["total"] == 1
    assert unread["items"][0]["url"] == linked
    assert unread["items"][0]["origins"] == [
        {"kind": "read_link", "url": first, "read_id": parent["read_id"]}
    ]
    gate("web_read", {"url": linked})
    assert gate("research_catalog", {"view": "candidates", "status": "unread"})["total"] == 0


def test_find_searches_all_stored_bodies_and_recall_pages_exact_offsets():
    bodies = {
        "https://example.org/one": "background " * 180 + "Measured 20 ms. " + "detail " * 130 + "Measured 30 ms.",
        "https://example.org/two": "other background " * 100 + "Measured 40 ms.",
    }

    def execute(name, arguments):
        return {"ok": True, "url": arguments["url"], "content": bodies[arguments["url"]]}

    gate = _budget_for(execute)
    for url in bodies:
        gate("web_read", {"url": url})
    first = gate("research_find", {"query": "measured", "limit": 2})
    assert first["total"] == 3
    assert first["next_offset"] == 2
    second = gate("research_find", {"query": "measured", "offset": 2})
    assert second["items"][0]["url"] == "https://example.org/two"
    assert second["next_offset"] is None
    match = first["items"][0]
    recalled = gate("research_recall", {
        "read_id": match["read_id"], "offset": match["match_offset"], "max_chars": 500,
    })
    body = bodies[match["url"]]
    assert recalled["content"] == body[match["match_offset"]:match["match_offset"] + 500]
    assert recalled["content"].startswith("Measured 20 ms.")
    assert recalled["next_offset"] == match["match_offset"] + 500
    assert gate.snapshot()["reads"] == 2


def test_find_filters_by_read_and_handles_unicode_offsets():
    from src.tools.research_find import find_passages

    records = [
        {"read_id": "R01", "source_id": "S01", "url": "https://example.org/a", "content": "前缀 Straße：延迟20ms"},
        {"read_id": "R02", "source_id": "S02", "url": "https://example.org/b", "content": "延迟40ms"},
    ]
    found = find_passages(records, {"query": "延迟", "read_id": "R01"})
    assert found["total"] == 1
    item = found["items"][0]
    assert records[0]["content"][item["match_offset"]:item["match_end"]] == "延迟"
    assert find_passages(records, {"query": "missing"})["total"] == 0


def test_provider_media_cache_is_still_a_real_read_on_resume():
    url = "https://www.bilibili.com/video/BV1Va4y167wd"
    arguments = {"url": url, "mode": "video", "start_seconds": 5400}
    gate = _budget_for(lambda name, args: {
        "ok": True, "url": url, "kind": "video", "cached": True,
        "content": "Original cached transcript " * 80,
        "next_url": "https://example.org/next",
    })
    result = gate("web_read", arguments)
    assert result["read_id"] == "R01"
    assert gate("research_catalog", {"view": "reads"})["total"] == 1
    assert gate("research_catalog", {"view": "candidates"})["items"][0]["origins"][0]["kind"] == "discussion_next"
    calls = [{"name": "web_read", "arguments": arguments, "result": result}]
    resumed = _budget_for(lambda *_: (_ for _ in ()).throw(AssertionError("unexpected network call")))
    assert resumed.seed_from_calls(calls) == 1
    assert resumed("research_recall", {"read_id": "R01"})["ok"]


def test_structured_archive_preserves_full_payload_and_navigates_without_network():
    from src.tools.research_coverage import admitted_reference_keys
    from src.web.tool_evidence import admit_tool_evidence

    executed = []
    patch = "diff context\n" * 1600 + "CriticalChange: lock ordering fixed."
    raw = {"ok": True, "repository": "https://github.com/example/project",
           "head_sha": "a" * 40, "files": [{"path": "src/main.py", "patch": patch}]}

    def execute(name, arguments):
        executed.append(name)
        return raw

    gate = _budget_for(execute)
    args = {"repo_url": raw["repository"], "base": "old", "head": "new"}
    preview = gate("github_compare", args)
    ident = preview["archive_id"]
    assert preview["archive_preview"] and ident.startswith("G")
    assert "files" in preview["fields"]
    assert gate("research_result", {})["items"][0]["result_id"] == ident
    match = gate("research_result", {"result_id": ident, "query": "CriticalChange"})
    assert match["total"] == 1
    assert match["items"][0]["path"] == "/files/0/patch"
    offset = match["items"][0]["match_offset"]
    page = gate("research_result", {"result_id": ident, "path": "/files/0/patch", "offset": offset})
    assert page["text"] == "CriticalChange: lock ordering fixed."
    assert gate("research_result", {"result_id": ident, "path": "/files/99"})["ok"] is False
    full = gate.hydrate_calls([{"name": "github_compare", "arguments": args, "result": preview}])
    assert full[0]["result"]["files"][0]["patch"] == patch
    admitted, _ = admit_tool_evidence(full, require_discovery=False)
    assert ident in admitted_reference_keys(admitted)
    assert executed == ["github_compare"]
    resumed = _budget_for(lambda *_: (_ for _ in ()).throw(AssertionError("network call")))
    resumed.seed_catalog(full, same_question=True)
    assert resumed("research_result", {"result_id": ident, "path": "/head_sha"})["text"] == "a" * 40
    assert resumed.snapshot()["reads"] == resumed.snapshot()["searches"] == 0


def test_structured_archive_json_pointer_escaping_and_paging():
    from src.tools.research_structured import StructuredArchive

    archive = StructuredArchive()
    result = archive.record("github_structure", {}, {"ok": True, "a/b~c": ["first", "second", "third"]})
    key = result["archive_id"]
    page = archive.inspect({"result_id": key, "path": "/a~1b~0c", "limit": 2})
    assert page["next_offset"] == 2
    assert archive.inspect({"result_id": key, "path": "/a~1b~0c/2"})["text"] == "third"
    assert archive.inspect({"result_id": key, "path": "/a~1b~0c/-1"})["ok"] is False
    assert archive.record("github_structure", {}, {"ok": False, "error": "failed"}) == {"ok": False, "error": "failed"}
    assert len(archive.records) == 1


def test_browser_views_have_distinct_cached_read_identities():
    executed = []
    def execute(_name, arguments):
        executed.append(arguments.get("browser_view"))
        return {"ok": True, "url": arguments["url"], "content": "Rendered body " * 100}

    budget = _budget_for(execute)
    base = {"url": "https://example.org/article", "mode": "browse"}
    first = budget("web_read", {**base, "browser_view": {"scroll_steps": 1}})
    second = budget("web_read", {**base, "browser_view": {"scroll_steps": 2}})
    again = budget("web_read", {**base, "browser_view": {"scroll_steps": 1}})
    assert first["read_id"] != second["read_id"]
    assert again["cached"] is True
    assert executed == [{"scroll_steps": 1}, {"scroll_steps": 2}]
    assert budget.snapshot()["reads"] == 2

def test_repeated_failed_route_cools_down_without_blocking_new_reads():
    now = [0.0]
    sent = []

    def execute(name, args):
        sent.append(dict(args))
        return {"ok": False, "error": "timeout", "url": args["url"]}

    gate = AutonomousToolBudget(
        execute, AutonomousBudget(30, 10, 10, 30, 50, 600), 300,
        clock=lambda: now[0],
    )
    args = {"url": "https://example.org/docs"}
    for _ in range(2):
        assert gate("web_read", args)["error"] == "timeout"
    blocked = gate("web_read", args)
    assert blocked["status"] == "duplicate" and blocked["reason"] == "repeated_read_failure"
    assert "independent" in blocked["error"] and not blocked["ok"]
    assert gate.snapshot()["reads"] == len(sent) == 2
    for changed in ({"mode": "browse"}, {"url": args["url"] + "#section"}, {"url": "https://other.org/"}):
        assert gate("web_read", {**args, **changed})["error"] == "timeout"
    now[0] += 31
    assert gate("web_read", args)["error"] == "timeout"
    assert len(sent) == 6

def test_repeated_unusable_shell_does_not_block_reader_change_or_a_new_run():
    args = {"url": "https://docs.example/web"}
    sent = []

    def execute(_name, params):
        sent.append(params)
        return {"ok": True, "url": params["url"], "content": "JS shell", "answer_eligible": False}

    gate = _budget_for(execute)
    for _ in range(2):
        assert gate("web_read", args)["read_usable"] is False
    assert gate("web_read", {**args, "max_chars": 15000})["reason"] == "repeated_read_failure"
    assert gate("web_read", {**args, "mode": "browser"})["read_usable"] is False
    assert _budget_for(execute)("web_read", args)["read_usable"] is False
    assert len(sent) == 4

def test_long_diagnostics_explain_stall_without_adding_late_arguments_or_source_text():
    from src.web.tool_evidence import diagnostic_tool_calls

    calls = [{"name": "web_search", "arguments": {"query": "start"}} for _ in range(40)]
    calls[21] = {"name": "web_read", "arguments": {"url": "https://private.example"}}
    calls[-2] = {"name": "web_read", "result": {"cached": True, "duplicate": True, "reason": "sensitive"}}
    calls[-1] = {
        "name": "research_recall", "arguments": {"query": "sensitive"},
        "result": {"reason": "repeated_read_failure", "content": "sensitive",
                   "status": "duplicate", "error": "sensitive", "provider_errors": ["sensitive"]},
    }
    rows = diagnostic_tool_calls(calls)
    assert len(rows) == 20
    assert rows[0]["arguments"] == {"query": "start"}
    assert rows[9]["name"] == "web_read"
    assert rows[-2]["reason"] == "cached_replay"
    assert rows[-1]["reason"] == "repeated_read_failure"
    assert "sensitive" not in str(rows) and "private.example" not in str(rows)

def test_flash_recall_can_request_a_large_range_without_growing_default_preview(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny", lambda: None)
    monkeypatch.delenv("WEB_TOOL_PREVIEW_CHARS", raising=False)
    url = "https://example.org/long"
    body = "长" * 42000 + "last"
    gate = _budget_for(lambda *_: {"ok": True, "url": url, "content": body})
    first = gate("web_read", {"url": url})
    assert len(first["content"]) == 6000
    cached = gate("web_read", {"url": url})
    assert cached["cached"] and len(cached["content"]) == len(first["content"])
    assert cached["read_id"] == first["read_id"] and cached["full_chars"] == len(body)
    args = {"read_id": first["read_id"]}
    assert len(gate("research_recall", args)["content"]) == 8000
    full = gate("research_recall", {**args, "max_chars": 50000})
    assert full["content"] == body and full["next_offset"] is None
    assert gate.hydrate_calls([{"name": "web_read", "result": first}])[0]["result"]["content"] == body
    monkeypatch.setattr("src.context_material.input_room", lambda **_: 6600)
    part = gate("research_recall", {**args, "offset": 500, "max_chars": 50000})
    assert 0 < len(part["content"]) <= 1100
    assert part["content"] == body[500:part["next_offset"]]
    assert gate.snapshot()["reads"] == 1
