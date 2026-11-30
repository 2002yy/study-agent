from __future__ import annotations

from concurrent.futures import TimeoutError as FutureTimeout
from types import SimpleNamespace

import src.tools.persistent_web_agent as persistent_web_agent
from src.tools.persistent_web_agent import PersistentWebToolAgent
from src.tools.web_agent import research_completion_gap


class FakeGateway:
    def search_exact(self, query: str, *, max_results: int) -> dict:
        self.query = query
        return {
            "status": "ok",
            "reason": "results_found",
            "query": query,
            "results": [
                {
                    "title": f"{query} reference",
                    "url": "https://example.test/source",
                    "snippet": "source summary",
                }
            ][:max_results],
            "provider_errors": [],
            "providers_attempted": ["test"],
        }

    def github_pr_review_context(self, repo_url: str, number: int, **kwargs) -> dict:
        return {
            "ok": True,
            "repository": repo_url,
            "number": number,
            "kwargs": kwargs,
            "verdict": {"status": "not_generated"},
        }

    def read(self, url: str, *, max_chars: int, timeout: float | None = None) -> dict:
        return {
            "ok": True,
            "url": url,
            "content": f"Reference body: {self.query}"[:max_chars],
            "method": "test_read",
        }


def test_persistent_agent_exposes_and_executes_pr_review_context_tool():
    captured: dict = {}

    def run_loop(_messages, *, tools, execute_tool, **_kwargs):
        names = [tool["function"]["name"] for tool in tools]
        captured["names"] = names
        result = execute_tool(
            "github_pr_review_context",
            {
                "repo_url": "https://github.com/openai/example",
                "number": 7,
                "max_files": 10,
                "max_symbols": 20,
            },
        )
        return [
            {
                "name": "github_pr_review_context",
                "arguments": {"number": 7},
                "result": result,
            }
        ]

    agent = PersistentWebToolAgent(
        gateway=FakeGateway(),  # type: ignore[arg-type]
        run_loop=run_loop,
    )
    trace = agent.resolve("Review PR 7 with evidence")

    assert "github_pr_review_context" in captured["names"]
    assert trace.used is True
    result = trace.calls[0]["result"]
    assert result["ok"] is True
    assert result["number"] == 7
    assert result["kwargs"]["max_files"] == 10
    assert result["kwargs"]["max_symbols"] == 20
    assert result["verdict"]["status"] == "not_generated"


def test_persistent_agent_owns_and_records_chat_research_run():
    captured: dict = {}

    class FakeResearchService:
        def create(self, query: str, **kwargs):
            captured["create"] = {"query": query, **kwargs}
            return SimpleNamespace(id="web_lookup_chat_1")

        def record_tool_trace(self, run_id: str, **kwargs):
            captured["record"] = {"run_id": run_id, **kwargs}

        def begin_tool_trace(self, run_id: str):
            captured["begin"] = run_id
            return "operation-1"

        def tool_trace_cancel_requested(self, _run_id: str, _operation_id: str):
            return False

    def run_loop(_messages, **_kwargs):
        return [
            {
                "name": "web_search",
                "arguments": {"query": "durable research"},
                "result": {"status": "ok"},
            }
        ]

    agent = PersistentWebToolAgent(
        gateway=FakeGateway(),  # type: ignore[arg-type]
        run_loop=run_loop,
        research_service=FakeResearchService(),  # type: ignore[arg-type]
    )
    trace = agent.resolve(
        "Research durable runs",
        owner_thread_id="thread-1",
        owner_turn_id="turn-1",
    )

    assert trace.run_id == "web_lookup_chat_1"
    assert trace.to_dict()["run_id"] == "web_lookup_chat_1"
    assert captured["create"] == {
        "query": "Research durable runs",
        "owner_thread_id": "thread-1",
        "owner_turn_id": "turn-1",
        "run_kind": "chat_tool_loop",
    }
    assert captured["record"]["run_id"] == "web_lookup_chat_1"
    assert captured["record"]["calls"] == list(trace.calls)
    assert captured["record"]["operation_id"] == "operation-1"


def test_persistent_agent_fails_soft_when_total_budget_expires(monkeypatch):
    captured: dict = {}

    class FakeResearchService:
        def create(self, _query: str, **_kwargs):
            return SimpleNamespace(id="web_lookup_timeout")

        def begin_tool_trace(self, _run_id: str):
            return "operation-timeout"

        def tool_trace_cancel_requested(self, _run_id: str, _operation_id: str):
            return False

        def record_tool_trace(self, run_id: str, **kwargs):
            captured["record"] = {"run_id": run_id, **kwargs}

    class TimedOutFuture:
        def result(self, *, timeout: float):
            captured["timeout"] = timeout
            raise FutureTimeout

        def cancel(self):
            captured["cancelled"] = True
            return True

    def submit(_function, _messages, **_kwargs):
        captured["request_max_retries"] = _kwargs["request_max_retries"]
        return TimedOutFuture()

    monkeypatch.setenv("WEB_TOOL_TOTAL_BUDGET_SECONDS", "7")
    agent = PersistentWebToolAgent(
        gateway=FakeGateway(),  # type: ignore[arg-type]
        research_service=FakeResearchService(),  # type: ignore[arg-type]
        submit_tool_loop=submit,
    )

    trace = agent.resolve("Review GitHub PR 42 within a bounded time")

    assert captured["timeout"] == 7.0
    assert captured["request_max_retries"] == 0
    assert captured["cancelled"] is True
    assert trace.run_id == "web_lookup_timeout"
    assert "TimeoutError" in trace.error
    assert "7 秒总预算" in trace.error
    assert captured["record"]["operation_id"] == "operation-timeout"
    assert captured["record"]["calls"] == []
    assert "7 秒总预算" in captured["record"]["error"]


def test_six_consecutive_timeouts_each_settle_without_shared_pool_starvation(
    monkeypatch,
):
    executors: list[object] = []

    class FakeResearchService:
        next_id = 0

        def create(self, _query: str, **_kwargs):
            self.next_id += 1
            return SimpleNamespace(id=f"web_lookup_timeout_{self.next_id}")

        def begin_tool_trace(self, _run_id: str):
            return "operation-timeout"

        def tool_trace_cancel_requested(self, _run_id: str, _operation_id: str):
            return False

        def record_tool_trace(self, _run_id: str, **_kwargs):
            return None

    class TimedOutFuture:
        def result(self, *, timeout: float):
            raise FutureTimeout

        def cancel(self):
            return True

    class PerRequestExecutor:
        def __init__(self, **_kwargs):
            self.shutdown_called = False
            executors.append(self)

        def submit(self, *_args, **_kwargs):
            return TimedOutFuture()

        def shutdown(self, *, wait: bool, cancel_futures: bool):
            assert wait is False
            assert cancel_futures is True
            self.shutdown_called = True

    monkeypatch.setenv("WEB_TOOL_TOTAL_BUDGET_SECONDS", "5")
    monkeypatch.setattr(persistent_web_agent, "ThreadPoolExecutor", PerRequestExecutor)
    agent = PersistentWebToolAgent(
        gateway=FakeGateway(),  # type: ignore[arg-type]
        research_service=FakeResearchService(),  # type: ignore[arg-type]
    )

    traces = [agent.resolve(f"Review GitHub PR {index + 1}") for index in range(6)]

    assert len(traces) == 6
    assert len(executors) == 6
    assert all(executor.shutdown_called for executor in executors)
    assert all("5 秒总预算" in trace.error for trace in traces)
    assert traces[-1].run_id == "web_lookup_timeout_6"


def test_ordinary_research_bypasses_slow_model_tool_planner():
    agent = PersistentWebToolAgent(
        gateway=FakeGateway(),  # type: ignore[arg-type]
        run_loop=lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("ordinary research must not invoke the model tool planner")
        ),
    )

    trace = agent.resolve("Search the official Python documentation")

    assert trace.used is True
    network_calls = [
        row for row in trace.calls if row["name"] in {"web_search", "web_read"}
    ]
    assert [row["name"] for row in network_calls] == ["web_search", "web_read"]
    assert network_calls[0]["result"]["results"][0]["url"] == (
        "https://example.test/source"
    )


def test_explicit_research_searches_first_and_cannot_adopt_search_only_output():
    captured: dict = {}

    def run_loop(*_args, **_kwargs):
        raise AssertionError(
            "A public research query must search before model planning"
        )

    class FailedReadGateway(FakeGateway):
        def read(self, url, **kwargs):
            captured["attempted"] = True
            return {"ok": False, "url": url, "error": "offline_fixture"}

    trace = PersistentWebToolAgent(
        gateway=FailedReadGateway(),  # type: ignore[arg-type]
        run_loop=run_loop,
    ).resolve("请联网研究：opus5", research_intent=True)

    assert captured["attempted"] is True
    assert trace.used is False
    assert trace.to_dict()["evidence_status"] == "candidate_only"
    assert trace.context_block() == ""


def test_multi_aspect_explicit_research_uses_standard_recovery_not_legacy_deep():
    created_queries = []

    class ResearchService:
        def create(self, query, **_kwargs):
            created_queries.append(query)
            return SimpleNamespace(id="research-ordinary")

        def execute(self, *_args):
            raise AssertionError("Standard research must not enter legacy Deep")

        def begin_tool_trace(self, _run_id):
            return "operation-test"

        def tool_trace_cancel_requested(self, *_args):
            return False

        def record_tool_trace(self, *_args, **_kwargs):
            pass

    agent = PersistentWebToolAgent(
        gateway=FakeGateway(), research_service=ResearchService(),
    )
    topic = "opus5.5是什么？性能如何？对比？"
    initial = "联网研究：" + topic
    history = "Research query lead: " + topic
    traces = [agent.resolve(initial, research_intent=True)]
    traces.extend(agent.resolve(control, conversation_context=history) for control in [
        "直接去。不要一次失败就返回", "再查查",
    ])
    assert created_queries == [topic] * 3
    for trace in traces:
        summary = trace.to_dict()["recovery"]
        assert summary["mode"] == "standard"
        assert summary["query"] == topic
        assert summary["limits"]["hard_seconds"] == 300
        assert all("opus5.5" in call["arguments"]["query"] or "opus 5.5" in call["arguments"]["query"].casefold()
                   for call in trace.calls if call["name"] == "web_search")


def test_auto_deep_without_the_autonomous_engine_reports_retirement(monkeypatch):
    queries = []

    class ResearchService:
        def create(self, query, **_kwargs):
            queries.append(query)
            return SimpleNamespace(id="auto-deep")

        def execute(self, _run_id):
            return SimpleNamespace(id="auto-deep", research_context={}, query_attempts=[])

    monkeypatch.setattr(persistent_web_agent, "_requires_deep_research", lambda _text: True)
    trace = PersistentWebToolAgent(research_service=ResearchService()).resolve(
        "opus5.5 performance comparison"
    )
    # No silent fallback: without the autonomous engine the request is refused
    # and nothing is created or sliced.
    assert "旧深度研究引擎已退役" in trace.error
    assert queries == []
    assert trace.run_id == ""


def test_web_tool_loop_total_budget_is_not_the_page_read_cap(monkeypatch):
    from src.tools.persistent_web_agent import _web_tool_total_budget

    monkeypatch.delenv("WEB_TOOL_TOTAL_BUDGET_SECONDS", raising=False)
    assert _web_tool_total_budget() >= 30
    monkeypatch.setenv("WEB_TOOL_TOTAL_BUDGET_SECONDS", "20")
    assert _web_tool_total_budget() == 20

def test_persistent_agent_passes_the_completion_gap_check(monkeypatch):
    monkeypatch.setenv("WEB_AUTONOMOUS_RESEARCH", "1")
    captured: dict = {}

    class FakeResearchService:
        def create(self, _query, **_kwargs):
            return SimpleNamespace(id="web_lookup_autonomous_1")

        def begin_tool_trace(self, _run_id):
            return "operation-1"

        def record_tool_trace(self, _run_id, **_kwargs):
            return None

        def tool_trace_cancel_requested(self, _run_id, _operation_id):
            return False

    def run_loop(_messages, **kwargs):
        captured.update(kwargs)
        return []

    agent = PersistentWebToolAgent(
        gateway=FakeGateway(),  # type: ignore[arg-type]
        run_loop=run_loop,
        research_service=FakeResearchService(),  # type: ignore[arg-type]
    )
    agent.resolve("Research durable runs", research_intent=True)

    assert captured["completion_check"] is research_completion_gap
    assert captured["max_continuations"] == 2
    assert any(
        tool["function"]["name"] == "research_recall"
        for tool in captured["tools"]
    )


def test_autonomous_task_ledger_is_a_local_whole_list_update(monkeypatch):
    monkeypatch.setenv("WEB_AUTONOMOUS_RESEARCH", "1")
    captured: dict = {}

    class FakeResearchService:
        def create(self, _query, **_kwargs):
            return SimpleNamespace(id="web_lookup_tasks_1")

        def begin_tool_trace(self, _run_id):
            return "operation-tasks"

        def record_tool_trace(self, _run_id, **kwargs):
            captured["record"] = kwargs

        def tool_trace_cancel_requested(self, _run_id, _operation_id):
            return False

    def run_loop(_messages, *, execute_tool, **_kwargs):
        first = execute_tool("research_tasks", {"tasks": [
            {"content": "read official docs", "status": "in_progress"},
            {"content": "compare versions", "status": "pending"},
        ]})
        second = execute_tool("research_tasks", {"tasks": [
            {"content": "read official docs", "status": "completed"},
        ]})
        captured["first"] = first
        captured["second"] = second
        return []

    agent = PersistentWebToolAgent(
        gateway=FakeGateway(),  # type: ignore[arg-type]
        run_loop=run_loop,
        research_service=FakeResearchService(),  # type: ignore[arg-type]
    )
    trace = agent.resolve("Research durable runs", research_intent=True)

    assert captured["first"]["ok"] is True
    assert captured["first"]["summary"].startswith("Tasks updated: 0/2 completed")
    assert captured["second"]["tasks"] == [
        {"content": "read official docs", "status": "completed"}
    ]
    assert trace.to_dict()["research_tasks"] == [
        {"content": "read official docs", "status": "completed"}
    ]
    assert captured["record"]["continuity"]["tasks"] == [
        {"content": "read official docs", "status": "completed"}
    ]


def _prior_read_call(content: str = "stored body " * 120) -> dict:
    return {
        "name": "web_read",
        "arguments": {"url": "https://docs.example/guide#install"},
        "result": {
            "ok": True,
            "url": "https://docs.example/guide#install",
            "title": "Official guide",
            "content": content,
            "source_id": "S01",
            "read_id": "R01",
        },
    }


def test_resume_rebuilds_sources_and_continues_read_ids(monkeypatch):
    monkeypatch.setenv("WEB_AUTONOMOUS_RESEARCH", "1")
    captured: dict = {}

    class FakeResearchService:
        def create(self, _query, **_kwargs):
            return SimpleNamespace(id="web_lookup_resume_1")

        def begin_tool_trace(self, _run_id):
            return "operation-resume"

        def record_tool_trace(self, _run_id, **kwargs):
            captured["record"] = kwargs

        def tool_trace_cancel_requested(self, _run_id, _operation_id):
            return False

    class LongReadGateway(FakeGateway):
        def read(self, url, **kwargs):
            return {
                "ok": True,
                "url": url,
                "content": "new section body " * 100,
                "method": "test_read",
            }

    def run_loop(messages, *, execute_tool, **_kwargs):
        captured["prompt"] = messages[1]["content"]
        recalled = execute_tool("research_recall", {"source_id": "S01"})
        later = execute_tool(
            "web_read", {"url": "https://docs.example/guide#upgrade"}
        )
        captured["recalled"] = recalled
        captured["later"] = later
        return [
            {
                "name": "web_read",
                "arguments": {"url": "https://docs.example/guide#upgrade"},
                "result": later,
            }
        ]

    agent = PersistentWebToolAgent(
        gateway=LongReadGateway(),  # type: ignore[arg-type]
        run_loop=run_loop,
        research_service=FakeResearchService(),  # type: ignore[arg-type]
    )
    trace = agent.resolve(
        "Research durable runs",
        research_intent=True,
        resume_trace={
            "calls": [_prior_read_call()],
            "research_tasks": [
                {"content": "read official docs", "status": "in_progress"}
            ],
            "stop_reason": "deadline",
            "last_gap": "the upgrade section is still unread",
        },
    )

    assert "[Continue the interrupted research task]" in captured["prompt"]
    assert "Previous attempt stopped: deadline" in captured["prompt"]
    assert "S01 Official guide (R01)" in captured["prompt"]
    assert "the upgrade section is still unread" in captured["prompt"]
    assert captured["recalled"]["ok"] is True
    assert "stored body" in captured["recalled"]["content"]
    assert captured["recalled"]["read_id"] == "R01"
    assert captured["later"]["source_id"] == "S01"
    assert captured["later"]["read_id"] == "R02"
    assert captured["record"]["continuity"]["sources"][0]["source_id"] == "S01"
    assert captured["record"]["continuity"]["question"] == "Research durable runs"
    assert trace.to_dict()["research_tasks"][0]["status"] == "in_progress"
    assert trace.to_dict()["resume_calls"][0]["result"]["read_id"] == "R01"
    # The earlier read still supports the answer, but it is not counted as a
    # new read of this attempt.
    assert trace.used is True
    assert trace.to_dict()["read_count"] == 1
    assert any(
        item["url"] == "https://docs.example/guide#install"
        for item in trace.to_dict()["used_sources"]
    )

    def second_loop(_messages, *, execute_tool, **_kwargs):
        captured["second_recalled"] = execute_tool(
            "research_recall", {"read_id": "R01"}
        )
        return []

    second_agent = PersistentWebToolAgent(
        gateway=LongReadGateway(),  # type: ignore[arg-type]
        run_loop=second_loop,
        research_service=FakeResearchService(),  # type: ignore[arg-type]
    )
    second_agent.resolve(
        "Research durable runs",
        research_intent=True,
        resume_trace={
            "calls": list(trace.to_dict()["calls"]),
            "resume_calls": list(trace.to_dict()["resume_calls"]),
            "research_tasks": list(trace.to_dict()["research_tasks"]),
            "stop_reason": "deadline",
        },
    )
    assert "stored body" in captured["second_recalled"]["content"]


def test_a_legacy_deep_run_resume_is_refused_with_a_reason():
    class ResearchService:
        def __init__(self):
            self.created: list[tuple] = []
            self.executed: list[str] = []
            self.traces: list[tuple] = []

        def create(self, *args, **kwargs):
            self.created.append((args, kwargs))
            return SimpleNamespace(id="web_lookup_new", research_context={})

        def begin_tool_trace(self, _run_id):
            return "op-new"

        def record_tool_trace(self, run_id, **kwargs):
            self.traces.append((run_id, kwargs))

        def tool_trace_cancel_requested(self, *_args):
            return False

        def execute(self, run_id):
            self.executed.append(run_id)
            return SimpleNamespace(
                id=run_id, research_context={"deep": {"notes": []}}, query_attempts=[]
            )

    service = ResearchService()
    agent = PersistentWebToolAgent(
        gateway=FakeGateway(),  # type: ignore[arg-type]
        research_service=service,  # type: ignore[arg-type]
    )

    trace = agent.resolve(
        "请深度研究：FastAPI",
        resume_trace={
            "run_id": "web_lookup_old",
            "calls": [],
            "research_tasks": [],
            "stop_reason": "deadline",
        },
    )

    # An RQCE/G18 run cannot be replayed by the autonomous loop and the retired
    # executor is gone: refuse it explicitly instead of forking a new run.
    assert "旧深度研究引擎已退役" in trace.error
    assert service.created == []
    assert service.executed == []
    assert trace.run_id == ""


def _read_call(read_id, url, content, *, max_chars=8000, source_id="S01"):
    return {
        "name": "web_read",
        "arguments": {"url": url, "max_chars": max_chars},
        "result": {
            "ok": True,
            "url": url,
            "title": "Stored source",
            "content": content,
            "read_id": read_id,
            "source_id": source_id,
        },
    }


class _ResumeService:
    def __init__(self, *, latest=None):
        self.created: list[str] = []
        self.records: list[dict] = []
        self.latest = latest

    def create(self, _query, **_kwargs):
        run_id = f"web_lookup_resume_{len(self.created) + 1}"
        self.created.append(run_id)
        return SimpleNamespace(id=run_id)

    def get(self, run_id):
        # The durable run still exists when a retry resumes it; the ids the
        # fake hands out are all valid.
        return SimpleNamespace(id=run_id)

    def begin_tool_trace(self, _run_id):
        return "operation-resume"

    def record_tool_trace(self, _run_id, **kwargs):
        self.records.append(kwargs)

    def tool_trace_cancel_requested(self, _run_id, _operation_id):
        return False

    def latest_owned_by_turn(self, _turn_id):
        return self.latest


def test_resume_preserves_read_ids_and_distinct_depths(monkeypatch):
    monkeypatch.setenv("WEB_AUTONOMOUS_RESEARCH", "1")
    captured: dict = {}

    def run_loop(_messages, *, execute_tool, **_kwargs):
        captured["r01"] = execute_tool("research_recall", {"read_id": "R01"})
        captured["r02"] = execute_tool("research_recall", {"read_id": "R02"})
        captured["r03"] = execute_tool("research_recall", {"read_id": "R03"})
        captured["next"] = execute_tool(
            "web_read", {"url": "https://docs.example/guide#extra"}
        )
        return []

    class Gateway(FakeGateway):
        def read(self, url, **kwargs):
            return {
                "ok": True,
                "url": url,
                "content": "extra section body " * 100,
                "method": "test_read",
            }

    agent = PersistentWebToolAgent(
        gateway=Gateway(),  # type: ignore[arg-type]
        run_loop=run_loop,
        research_service=_ResumeService(),  # type: ignore[arg-type]
    )
    agent.resolve(
        "Research durable runs",
        research_intent=True,
        resume_trace={
            "query": "Research durable runs",
            "calls": [
                _read_call("R01", "https://docs.example/guide#install", "shallow " * 200),
                _read_call(
                    "R02",
                    "https://docs.example/guide#install",
                    "deeper " * 800,
                    max_chars=20000,
                ),
                _read_call("R03", "https://docs.example/other", "other " * 200),
            ],
            "research_tasks": [],
            "stop_reason": "deadline",
        },
    )

    assert captured["r01"]["read_id"] == "R01"
    assert "shallow" in captured["r01"]["content"]
    assert captured["r02"]["read_id"] == "R02"
    assert "deeper" in captured["r02"]["content"]
    assert captured["r03"]["read_id"] == "R03"
    # A new read continues the original numbering instead of colliding.
    assert captured["next"]["read_id"] == "R04"


def test_round_checkpoint_keeps_inherited_and_new_reads(monkeypatch):
    monkeypatch.setenv("WEB_AUTONOMOUS_RESEARCH", "1")
    inherited = _read_call(
        "R01", "https://docs.example/guide#install", "inherited body " * 120
    )
    new = _read_call("R02", "https://docs.example/guide#upgrade", "new body " * 120)

    def run_loop(_messages, *, on_round, **_kwargs):
        on_round([new])
        raise RuntimeError("simulated crash")

    service = _ResumeService()
    agent = PersistentWebToolAgent(
        gateway=FakeGateway(),  # type: ignore[arg-type]
        run_loop=run_loop,
        research_service=service,  # type: ignore[arg-type]
    )
    agent.resolve(
        "Research durable runs",
        research_intent=True,
        resume_trace={
            "query": "Research durable runs",
            "calls": [inherited],
            "research_tasks": [],
            "stop_reason": "deadline",
        },
    )

    ids = [
        call["result"]["read_id"]
        for call in service.records[0]["calls"]
        if call.get("name") == "web_read"
    ]
    assert "R01" in ids
    assert "R02" in ids


def test_a_crashed_attempt_can_be_recovered_from_its_run_checkpoint(monkeypatch):
    monkeypatch.setenv("WEB_AUTONOMOUS_RESEARCH", "1")
    inherited = _read_call(
        "R01", "https://docs.example/guide#install", "inherited body " * 120
    )
    recovered = _read_call(
        "R02", "https://docs.example/guide#upgrade", "recovered body " * 120
    )
    captured: dict = {}

    class CrashedRun:
        id = "web_lookup_crashed"
        research_context = {
            "tool_trace": {"calls": [inherited, recovered]},
        }

    def run_loop(_messages, *, execute_tool, **_kwargs):
        captured["r02"] = execute_tool("research_recall", {"read_id": "R02"})
        return []

    service = _ResumeService(latest=CrashedRun())
    agent = PersistentWebToolAgent(
        gateway=FakeGateway(),  # type: ignore[arg-type]
        run_loop=run_loop,
        research_service=service,  # type: ignore[arg-type]
    )
    agent.resolve(
        "Research durable runs",
        research_intent=True,
        owner_turn_id="turn-crashed",
        resume_trace={
            "query": "Research durable runs",
            "calls": [inherited],
            "research_tasks": [],
            "stop_reason": "interrupted",
        },
    )

    assert captured["r02"]["read_id"] == "R02"
    assert "recovered body" in captured["r02"]["content"]


def test_a_different_question_keeps_old_reads_as_recall_only(monkeypatch):
    monkeypatch.setenv("WEB_AUTONOMOUS_RESEARCH", "1")
    captured: dict = {}

    def run_loop(_messages, *, execute_tool, **_kwargs):
        captured["recalled"] = execute_tool("research_recall", {"read_id": "R01"})
        return []

    agent = PersistentWebToolAgent(
        gateway=FakeGateway(),  # type: ignore[arg-type]
        run_loop=run_loop,
        research_service=_ResumeService(),  # type: ignore[arg-type]
    )
    trace = agent.resolve(
        "A different question",
        research_intent=True,
        resume_trace={
            "query": "The old question",
            "calls": [
                _read_call(
                    "R01", "https://docs.example/old", "old task body " * 120
                )
            ],
            "research_tasks": [],
            "stop_reason": "deadline",
        },
    )

    assert captured["recalled"]["read_id"] == "R01"
    assert trace.used is False
    assert trace.to_dict()["research_tasks"] == []


def test_three_consecutive_resumes_keep_every_read_id(monkeypatch):
    monkeypatch.setenv("WEB_AUTONOMOUS_RESEARCH", "1")
    calls = [
        _read_call(
            f"R{index:02d}",
            f"https://docs.example/{index}",
            f"body-{index} " * 200,
        )
        for index in range(1, 5)
    ]
    current: dict = {
        "query": "Research durable runs",
        "calls": [calls[0]],
        "research_tasks": [],
        "stop_reason": "deadline",
    }
    seen: dict = {}

    for step in range(1, 4):
        def run_loop(_messages, *, execute_tool, _step=step, **_kwargs):
            for index in range(_step):
                read_id = f"R{index + 1:02d}"
                seen[(step, read_id)] = execute_tool(
                    "research_recall", {"read_id": read_id}
                )
            return [calls[_step]]

        agent = PersistentWebToolAgent(
            gateway=FakeGateway(),  # type: ignore[arg-type]
            run_loop=run_loop,
            research_service=_ResumeService(),  # type: ignore[arg-type]
        )
        trace = agent.resolve(
            "Research durable runs",
            research_intent=True,
            resume_trace=current,
        )
        current = trace.to_dict()

    for step in range(1, 4):
        for index in range(step):
            read_id = f"R{index + 1:02d}"
            result = seen[(step, read_id)]
            assert result["ok"] is True
            assert result["read_id"] == read_id
            assert f"body-{index + 1}" in result["content"]


def test_large_read_returns_a_preview_while_trace_and_recall_keep_the_body(
    monkeypatch,
):
    monkeypatch.setenv("WEB_AUTONOMOUS_RESEARCH", "1")
    monkeypatch.setenv("WEB_TOOL_PREVIEW_CHARS", "2000")
    full = "full-body " * 1000
    captured: dict = {}

    class Gateway(FakeGateway):
        def read(self, url, **kwargs):
            return {"ok": True, "url": url, "content": full, "method": "test_read"}

    def run_loop(_messages, *, execute_tool, **_kwargs):
        read = execute_tool("web_read", {"url": "https://docs.example/big"})
        captured["read"] = read
        captured["recall"] = execute_tool(
            "research_recall",
            {"read_id": read["read_id"], "max_chars": 30000},
        )
        return [
            {
                "name": "web_read",
                "arguments": {"url": "https://docs.example/big"},
                "result": read,
            }
        ]

    service = _ResumeService()
    agent = PersistentWebToolAgent(
        gateway=Gateway(),  # type: ignore[arg-type]
        run_loop=run_loop,
        research_service=service,  # type: ignore[arg-type]
    )
    trace = agent.resolve("Research a big document", research_intent=True)

    assert captured["read"]["preview"] is True
    assert len(captured["read"]["content"]) == 2000
    assert captured["read"]["full_chars"] == len(full)
    assert "research_recall" in captured["read"]["recall_hint"]
    assert len(captured["recall"]["content"]) == len(full)

    # The durable checkpoint and the final answer trace keep the full body.
    assert len(service.records[0]["calls"][0]["result"]["content"]) == len(full)
    assert len(trace.calls[0]["result"]["content"]) == len(full)


def test_resume_without_a_turn_snapshot_uses_the_latest_run(monkeypatch):
    monkeypatch.setenv("WEB_AUTONOMOUS_RESEARCH", "1")
    captured: dict = {}

    class CrashedRun:
        id = "web_lookup_first_attempt"
        query = "Research durable runs"
        stop_reason = "sources_partially_read"
        status = "failed"
        research_context = {
            "tool_trace": {
                "calls": [
                    _read_call(
                        "R01",
                        "https://docs.example/guide",
                        "first attempt body " * 120,
                    )
                ]
            },
            "continuity": {
                "question": "Research durable runs",
                "tasks": [
                    {"content": "read the official guide", "status": "in_progress"}
                ],
            },
        }

    def run_loop(_messages, *, execute_tool, **_kwargs):
        captured["recall"] = execute_tool("research_recall", {"read_id": "R01"})
        return []

    agent = PersistentWebToolAgent(
        gateway=FakeGateway(),  # type: ignore[arg-type]
        run_loop=run_loop,
        research_service=_ResumeService(latest=CrashedRun()),  # type: ignore[arg-type]
    )
    trace = agent.resolve(
        "Research durable runs",
        research_intent=True,
        owner_turn_id="turn-crashed-before-snapshot",
        resume_requested=True,
    )

    assert captured["recall"]["ok"] is True
    assert "first attempt body" in captured["recall"]["content"]
    assert captured["recall"]["read_id"] == "R01"
    assert trace.to_dict()["research_tasks"] == [
        {"content": "read the official guide", "status": "in_progress"}
    ]
