"""G18 deep research: multi-round WebLookupRun pipeline tests.

Contract: docs/PROJECT_STATUS.md section 11 (decisions 1-16). Real
WebLookupRepository against a temporary SQLite database; gateway and planner
are scripted fakes.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from src.application.web_lookup_service import WebLookupService
from src.infrastructure.sqlite.database import RuntimeDatabase
from src.repositories.web_lookup_repository import WebLookupRepository
from src.tools.python_isolation import isolated_python_available


class ScriptedGateway:
    """Deterministic gateway: search results keyed by substring, read keyed by url."""

    def __init__(self, search_map: dict[str, list[dict]], fail_reads: set[str] | None = None):
        self.search_map = {key.lower(): value for key, value in search_map.items()}
        self.fail_reads = fail_reads or set()
        self.search_calls: list[str] = []
        self.read_calls: list[str] = []

    def search(self, query: str, *, max_items: int = 10) -> list[dict]:
        self.search_calls.append(query)
        for key, results in self.search_map.items():
            if key in query.lower():
                # Echo the query into title/snippet so assess_sources marks
                # the result relevant (directness != unmatched).
                echoed = []
                for item in results[:max_items]:
                    record = dict(item)
                    record["title"] = f"{query} - {record.get('title', '')}"
                    record["snippet"] = f"{query}: {record.get('snippet', '')}"
                    echoed.append(record)
                return echoed
        return []

    def read(self, url: str, *, max_chars: int = 6000) -> dict:
        self.read_calls.append(url)
        if url in self.fail_reads:
            raise RuntimeError("deterministic read failure")
        return {
            "ok": True,
            "url": url,
            "content": f"Deterministic content for {url}. " * 3,
        }

    def warnings(self) -> list[dict[str, str]]:
        return []


class ScriptedPlanner:
    """plan() returns the initial decomposition; revise() drives round count."""

    def __init__(
        self,
        initial: list[str],
        revisions: list[dict] | None = None,
    ):
        self.initial = initial
        self.revisions = list(revisions or [])

    def plan(self, query: str, context) -> list[str]:
        return list(self.initial)

    def revise(self, memo: str, notes, remaining):
        if self.revisions:
            verdict = self.revisions.pop(0)
            return {
                "done": verdict.get("done", False),
                "additional": verdict.get("additional", []),
                "compute": verdict.get("compute"),
            }
        return {"done": True, "additional": []}


def test_mid_round_supplement_changes_future_queries_without_restarting(tmp_path):
    gateway = ScriptedGateway({"alpha": [_result("https://example.org/alpha", "alpha")]})
    service = _service(tmp_path, gateway, ScriptedPlanner(["alpha"]))
    created = service.create("compare alpha", research_mode="deep")
    original_search = gateway.search
    injected = False

    def search(query, *, max_items=10):
        nonlocal injected
        if not injected:
            injected = True
            service.steer(created.id, content="add omega to comparison")
        return original_search(query, max_items=max_items)

    gateway.search = search
    completed = service.execute(created.id)
    assert completed.id == created.id
    assert any("omega" in query for query in gateway.search_calls)
    assert gateway.read_calls.count("https://example.org/alpha") == 1
    receipt = completed.research_context["deep"]["steering"][0]
    assert receipt["incorporated_in_round"] == 2


def test_last_round_supplement_remains_unapplied(tmp_path, monkeypatch):
    monkeypatch.setenv("WEB_RESEARCH_MAX_DEEP_ROUNDS", "1")
    gateway = ScriptedGateway({"alpha": [_result("https://example.org/alpha", "alpha")]})
    service = _service(tmp_path, gateway, ScriptedPlanner(["alpha"]))
    created = service.create("alpha", research_mode="deep")
    original_search = gateway.search

    def search(query, *, max_items=10):
        service.steer(created.id, content="add omega")
        return original_search(query, max_items=max_items)

    gateway.search = search
    completed = service.execute(created.id)
    from src.web.research.research_interaction import interaction_event

    assert not any("omega" in query for query in gateway.search_calls)
    assert interaction_event(completed)["steering"][0]["status"] == "late"


def test_explicit_keyword_correction_updates_search_and_archives_affected_evidence(tmp_path):
    gateway = ScriptedGateway({
        "4060": [_result("https://example.org/4060", "4060")],
        "5060": [_result("https://example.org/5060", "5060")],
    })
    service = _service(tmp_path, gateway, ScriptedPlanner(["RTX 4060 memory"]))
    created = service.create("RTX 4060 memory", research_mode="deep")
    original_read = gateway.read
    injected = False

    def read(url, *, max_chars=6000):
        nonlocal injected
        if not injected:
            injected = True
            service.steer(created.id, content="不是 4060，是 5060")
        return original_read(url, max_chars=max_chars)

    gateway.read = read
    completed = service.execute(created.id)
    assert any("5060" in query and "4060" not in query for query in gateway.search_calls)
    deep = completed.research_context["deep"]
    assert deep["superseded_notes"]
    assert deep["consumed_reads"] == 2
    assert all("4060" not in note["url"] for note in deep["notes"])
    assert "https://example.org/4060" not in completed.source_block


def test_budget_grant_allows_extra_work_after_initial_round_limit(tmp_path, monkeypatch):
    import json
    from test_incremental_research_budget import policy

    monkeypatch.setenv("WEB_RESEARCH_MAX_DEEP_ROUNDS", "1")
    monkeypatch.setenv("WEB_RESEARCH_STEERING_BUDGET_POLICY", json.dumps(policy()))
    gateway = ScriptedGateway({"alpha": [_result("https://example.org/alpha", "alpha")]})
    service = _service(tmp_path, gateway, ScriptedPlanner(["alpha"]))
    created = service.create("compare alpha", research_mode="deep")
    original_search = gateway.search
    injected = False

    def search(query, *, max_items=10):
        nonlocal injected
        if not injected:
            injected = True
            service.steer(created.id, content="add omega")
        return original_search(query, max_items=max_items)

    gateway.search = search
    completed = service.execute(created.id)
    assert any("omega" in query for query in gateway.search_calls)
    ledger = completed.research_context["deep"]["incremental_budget"]
    assert len(ledger["grants"]) == 1
    assert ledger["consumed"]["searches"] == len(gateway.search_calls)
    assert ledger["consumed"]["reads"] == len(gateway.read_calls)


def test_planner_compute_decision_runs_bound_tool_without_restarting(tmp_path):
    gateway = ScriptedGateway({"alpha": [_result("https://example.org/alpha", "alpha")]})
    service = _service(tmp_path, gateway, ScriptedPlanner(
        ["alpha"], revisions=[{"done": True, "additional": [], "compute": {
            "engine": "deterministic", "mode": "expression", "expression": "2 + 2",
        }}],
    ))
    created = service.create("compare alpha", research_mode="deep")
    completed = service.execute(created.id)

    [entry] = completed.research_context["deep"]["computations"]
    assert entry["status"] == "succeeded"
    assert entry["engine"] == "deterministic"
    assert entry["input_revision"] == 1
    assert entry["source_refs"] == ["https://example.org/alpha"]
    assert entry["result"]["rows"] == [[4]]
    assert gateway.read_calls.count("https://example.org/alpha") == 1


def test_isolated_expression_decision_never_falls_back_to_deterministic(tmp_path):
    """An isolated-engine expression is refused; it is never quietly recomputed."""

    gateway = ScriptedGateway({"alpha": [_result("https://example.org/alpha", "alpha")]})
    service = _service(tmp_path, gateway, ScriptedPlanner(
        ["alpha"], revisions=[{"done": True, "additional": [], "compute": {
            "engine": "isolated_python", "mode": "expression", "expression": "2 + 2",
        }}],
    ))
    created = service.create("compare alpha", research_mode="deep")
    completed = service.execute(created.id)

    [entry] = completed.research_context["deep"]["computations"]
    assert entry["engine"] == "isolated_python"
    assert entry["status"] != "succeeded"
    assert entry["result"] == {}
    assert entry["reason"] == "isolation_unavailable" or "deterministic" in entry["reason"]


@pytest.mark.skipif(
    not isolated_python_available(),
    reason="No usable OS-level isolation runtime for the real Python compute path",
)
def test_deep_isolated_python_decision_returns_bound_structured_result(tmp_path):
    """Deep -> real isolated Python -> validated table -> stream payload."""

    from src.api.routes.chat_routes import _latest_computation

    gateway = ScriptedGateway({"alpha": [_result("https://example.org/alpha", "alpha")]})
    service = _service(tmp_path, gateway, ScriptedPlanner(
        ["alpha"], revisions=[{"done": True, "additional": [], "compute": {
            "engine": "isolated_python", "mode": "table", "statistic": "mean",
            "series": {"A": [1, 3], "B": [2, 2]}, "unit": "s",
        }}],
    ))
    created = service.create("compare alpha", research_mode="deep")
    completed = service.execute(created.id)

    [entry] = completed.research_context["deep"]["computations"]
    assert entry["status"] == "succeeded", entry.get("reason")
    assert entry["engine"] == "isolated_python"
    assert entry["source_refs"] == ["https://example.org/alpha"]
    assert entry["result"]["columns"] == ["方案", "mean"]
    assert entry["result"]["rows"] == [["A", 2.0], ["B", 2.0]]
    assert entry["result"]["unit"] == "s"
    assert _latest_computation(completed)["tool_run_id"] == entry["tool_run_id"]


def test_recompute_supplement_supersedes_results_without_restarting(tmp_path):
    """A "按新配置重算" supplement retires old results and adds no search task."""

    gateway = ScriptedGateway({"alpha": [_result("https://example.org/alpha", "alpha")]})
    service = _service(tmp_path, gateway, ScriptedPlanner(
        ["alpha"], revisions=[
            {"done": False, "additional": [], "compute": {
                "engine": "deterministic", "mode": "expression", "expression": "2 + 2"}},
            {"done": True, "additional": []},
        ],
    ))
    created = service.create("compare alpha", research_mode="deep")
    original_search = gateway.search
    injected = False

    def search(query, *, max_items=10):
        nonlocal injected
        if not injected:
            injected = True
            service.steer(created.id, content="按新配置重算")
        return original_search(query, max_items=max_items)

    gateway.search = search
    completed = service.execute(created.id)

    deep = completed.research_context["deep"]
    statuses = [item["status"] for item in deep["computations"]]
    assert "superseded" in statuses          # old result retires, history kept
    assert deep["computations"][0]["result"]["rows"] == [[4]]
    receipt = deep["steering"][0]
    assert receipt["kind"] == "recompute"
    assert receipt["incorporated_in_round"] is not None
    # The recompute must not fabricate a research task for the phrase itself.
    assert not any(
        "重算" in str(task.get("sub_question", ""))
        for task in deep["plan"]
        if isinstance(task, dict)
    )
    assert gateway.read_calls.count("https://example.org/alpha") == 1


def test_deep_research_consumes_attachment_material_without_making_it_evidence(tmp_path):
    """Message attachments inform planning but never become web evidence."""

    gateway = ScriptedGateway({"alpha": [_result("https://example.org/alpha", "alpha")]})
    seen: dict = {}

    class CapturingPlanner(ScriptedPlanner):
        def plan(self, query, context):
            seen["attachments"] = context.get("attachments")
            return list(self.initial)

    service = _service(tmp_path, gateway, CapturingPlanner(["alpha"]))
    created = service.create(
        "compare alpha", research_mode="deep",
        attachment_material=[{
            "attachment_id": "att1", "filename": "firefly.png",
            "content_hash": "hash1", "text": "流萤：2 魂，光锥叠影 5",
        }],
    )
    completed = service.execute(created.id)

    assert [item["attachment_id"] for item in seen["attachments"]] == ["att1"]
    kinds = [step["kind"] for step in completed.research_context["deep"]["steps"]]
    assert "attachment" in kinds
    # The material must never pose as web evidence in the published source block.
    assert "流萤" not in completed.source_block
    assert all("流萤" not in str(item) for item in completed.query_attempts)


def test_mid_run_attachment_binds_to_the_supplement_and_merges_at_checkpoint(tmp_path):
    """A mid-run attachment shares the supplement's request identity."""

    gateway = ScriptedGateway({"alpha": [_result("https://example.org/alpha", "alpha")]})
    service = _service(tmp_path, gateway, ScriptedPlanner(["alpha"]))
    created = service.create("compare alpha", research_mode="deep")
    original_search = gateway.search
    injected = False
    refs = [{"attachment_id": "att9", "content_hash": "h9", "filename": "shot.png"}]
    material = [{"attachment_id": "att9", "filename": "shot.png", "content_hash": "h9",
                 "text": "流萤：2 魂，光锥叠影 5"}]

    def search(query, *, max_items=10):
        nonlocal injected
        if not injected:
            injected = True
            service.steer(created.id, content="按新配置重算", request_id="req-1",
                          attachment_refs=refs, attachment_material=material)
            # A retry of the same request must not duplicate the supplement.
            service.steer(created.id, content="按新配置重算", request_id="req-1",
                          attachment_refs=refs, attachment_material=material)
        return original_search(query, max_items=max_items)

    gateway.search = search
    completed = service.execute(created.id)

    context = completed.research_context
    steering = context["deep"]["steering"]
    assert len(steering) == 1
    assert steering[0]["request_id"] == "req-1"
    assert steering[0]["attachment_refs"][0]["attachment_id"] == "att9"
    # The bound attachment is merged as task material, never as web evidence.
    assert [item["attachment_id"] for item in context["attachments"]] == ["att9"]
    assert "流萤" not in completed.source_block
    kinds = [step["kind"] for step in context["deep"]["steps"]]
    assert "attachment" in kinds


def _service(
    tmp_path: Path,
    gateway: ScriptedGateway,
    planner: ScriptedPlanner | None = None,
) -> WebLookupService:
    repository = WebLookupRepository(RuntimeDatabase(tmp_path / "runtime.db"))
    return WebLookupService(repository, gateway, planner=planner)


def _result(url: str, title: str) -> dict:
    return {
        "title": title,
        "url": url,
        "source": "Test source",
        "snippet": f"Evidence snippet from {title}",
    }


def test_deep_run_produces_notes_memo_and_rounds(tmp_path):
    gateway = ScriptedGateway(
        {
            "deep topic sub one": [_result("https://a.test/1", "Source One")],
            "deep topic sub two": [_result("https://b.test/2", "Source Two")],
            "additional deep topic": [_result("https://d.test/9", "Added Source")],
        }
    )
    planner = ScriptedPlanner(
        initial=["deep topic sub one", "deep topic sub two"],
        # Decision 9: after round 1 the planner finds a gap and inserts a
        # new sub-question; round 2 researches it and closes the run.
        revisions=[
            {"done": False, "additional": ["additional deep topic"]},
            {"done": True},
        ],
    )
    service = _service(tmp_path, gateway, planner)
    run = service.create("deep topic", research_mode="deep")
    assert run.research_context["research_mode"] == "deep"
    assert run.research_context["deep"]["steering"] == []

    completed = service.execute(run.id)
    assert completed.status == "completed"
    deep = completed.research_context["deep"]
    assert len(deep["plan"]) == 3
    added = [task for task in deep["plan"] if task["task_id"] == "a1_1"]
    assert added and added[0]["status"] == "done"
    assert all(task["status"] == "done" for task in deep["plan"])
    assert deep["round_index"] >= 2
    assert len(deep["notes"]) >= 2
    assert "Deterministic content" in deep["memo"]
    # Both sub-questions were searched at least once each.
    assert len(gateway.search_calls) >= 2
    assert any("deep topic sub one" in call for call in gateway.search_calls)
    assert any("deep topic sub two" in call for call in gateway.search_calls)
    assert any("additional deep topic" in call for call in gateway.search_calls)


def test_steering_before_execution_marks_influenced_by_steering(tmp_path):
    gateway = ScriptedGateway(
        {"focus area": [_result("https://c.test/3", "Steered Source - steered topic focus area")]}
    )
    planner = ScriptedPlanner(initial=["steered topic focus area"])
    service = _service(tmp_path, gateway, planner)
    run = service.create("steered topic", research_mode="deep")

    # Inject steering before execution: it must be consumed in round 1.
    steered = service.steer(run.id, content="重点看 X 方向")
    assert steered is not None
    deep = steered.research_context["deep"]
    assert deep["steering"][0]["incorporated_in_round"] is None

    completed = service.execute(run.id)
    assert completed.status == "completed"
    deep = completed.research_context["deep"]
    consumed = deep["steering"][0]
    assert consumed["incorporated_in_round"] == 1
    # Audit marker propagates to attempts and sources created in round 1.
    marked_attempts = [
        attempt
        for attempt in completed.query_attempts
        if attempt.get("influenced_by_steering")
    ]
    assert marked_attempts, "steered round attempts must carry the marker"


def test_steer_rejects_settled_run(tmp_path):
    gateway = ScriptedGateway({"idle": [_result("https://i.test/7", "Idle")]})
    service = _service(tmp_path, gateway)
    run = service.create("idle topic", research_mode="deep")
    completed = service.execute(run.id)
    assert completed.status == "completed"
    with pytest.raises(ValueError):
        service.steer(run.id, content="too late")


def test_retry_once_then_skip_on_empty_results(tmp_path):
    # Only "good question" has results; the other sub-question gets both its
    # queries empty → skipped with a gap note, run still completes.
    gateway = ScriptedGateway({"good": [_result("https://g.test/4", "Good Source")]})
    planner = ScriptedPlanner(initial=["good deep topic", "hopeless deep topic"])
    service = _service(tmp_path, gateway, planner)
    run = service.create("mixed topic", research_mode="deep")

    completed = service.execute(run.id)
    assert completed.status == "completed"
    deep = completed.research_context["deep"]
    statuses = {task["sub_question"]: task["status"] for task in deep["plan"]}
    assert statuses["good deep topic"] == "done"
    assert statuses["hopeless deep topic"] == "skipped"
    # Retry-once: two queries attempted for the hopeless sub-question.
    hopeless_queries = [
        call for call in gateway.search_calls if 'hopeless' in call.lower()
    ]
    assert len(hopeless_queries) == 2


def test_concurrent_steering_is_persisted_and_consumed(tmp_path):
    """A steering appended between two checkpoints must survive AND be consumed."""
    state = {"steered": False, "run_id": ""}
    gateway = ScriptedGateway({"area": [_result("https://c.test/1", "Focus Source")]})
    base_search = gateway.search

    def steering_search(query, *, max_items: int = 10):
        if not state["steered"] and state["run_id"]:
            state["steered"] = True
            service.steer(state["run_id"], content="并发追加：补充对比维度")
        return base_search(query, max_items=max_items)

    gateway.search = steering_search
    # Force a real second round: revise() must not report done after round 1,
    # otherwise the round-2 steering boundary never runs.
    service = _service(
        tmp_path,
        gateway,
        ScriptedPlanner(
            initial=["focus area", "second area", "third area"],
            revisions=[
                {"done": False, "additional": []},
                {"done": True, "additional": []},
            ],
        ),
    )
    run = service.create("concurrent steering topic", research_mode="deep")
    state["run_id"] = run.id

    completed = service.execute(run.id)
    deep = completed.research_context["deep"]
    assert deep["round_index"] >= 2, "the test must actually reach round 2"
    entry = next(
        (s for s in deep.get("steering", []) if "并发追加" in str(s.get("content") or "")),
        None,
    )
    assert entry is not None, "concurrent steering must survive the checkpoint"
    assert entry["incorporated_in_round"] == 2, "the executor must consume it in round 2"


def test_follow_up_child_has_its_own_opening(tmp_path):
    from src.application.runtime_repository import RuntimeRepository

    repository = WebLookupRepository(RuntimeDatabase(tmp_path / "runtime.db"))
    service = WebLookupService(
        repository, ScriptedGateway({"parent": [_result("https://p.test/1", "P")]})
    )
    RuntimeRepository(repository.database).ensure_chat_thread("thread-1")
    parent = service.create(
        "parent topic about PostgreSQL",
        owner_thread_id="thread-1",
        owner_turn_id="turn-1",
    )
    service.execute(parent.id)  # a follow-up child requires a terminal parent
    child = service.create_follow_up(
        "child topic about MySQL MVCC",
        max_items=8,
        owner_thread_id="thread-1",
        owner_turn_id="turn-2",
        parent_run_id=parent.id,
        create_request_id="req-1",
    )
    child_approach = child.research_context["approach"]
    parent_approach = parent.research_context["approach"]
    assert child_approach["origin"] == "query_plan"
    assert child_approach["turn_id"] == "turn-2"
    assert child_approach["summary"] != parent_approach["summary"]


def test_checkpoint_does_not_update_approach_after_cancel(tmp_path):
    repository = WebLookupRepository(RuntimeDatabase(tmp_path / "runtime.db"))
    service = WebLookupService(repository, ScriptedGateway({}), planner=ScriptedPlanner(initial=["a"]))
    run = service.create("cancel topic", research_mode="deep")
    before = dict(run.research_context["approach"])
    operation_id = str(
        ((run.research_context.get("operation") or {}).get("active_operation_id")) or ""
    )
    repository.request_cancel(run.id)

    stale = dict(before)
    stale["summary"] = "取消后不应出现的更新"
    stale["sequence"] = int(before.get("sequence") or 0) + 1
    stale["origin"] = "direction_update"
    stale["status"] = "ready"
    context = dict(run.research_context)
    context["approach"] = stale
    try:
        updated = repository.checkpoint(
            run.id,
            operation_id=operation_id,
            research_context=context,
            query_attempts=[],
            selected_sources=[],
            rejected_sources=[],
            items=[],
            warnings=[],
        )
    except ValueError:
        updated = None
    after = (updated or repository.get(run.id)).research_context["approach"]
    assert after["summary"] == before["summary"], "a cancelled run must not change its opening"


def test_running_cancel_freezes_the_opening(tmp_path):
    """Once a cancel is persisted mid-run, the opening must stop changing."""
    repository = WebLookupRepository(RuntimeDatabase(tmp_path / "runtime.db"))
    state = {"run_id": "", "cancelled": False, "at_cancel": None}
    gateway = ScriptedGateway({"area": [_result("https://c.test/1", "Focus Source")]})
    base_search = gateway.search

    def cancel_search(query, *, max_items: int = 10):
        if not state["cancelled"] and state["run_id"]:
            state["cancelled"] = True
            repository.request_cancel(state["run_id"])
            current = repository.get(state["run_id"])
            assert current.status == "running"  # cancel requested, not yet terminal
            state["at_cancel"] = dict(current.research_context.get("approach") or {})
        return base_search(query, max_items=max_items)

    gateway.search = cancel_search
    service = WebLookupService(
        repository,
        gateway,
        planner=ScriptedPlanner(
            initial=["focus area", "second area", "third area"],
            revisions=[{"done": False, "additional": []}, {"done": True, "additional": []}],
        ),
    )
    run = service.create("cancel topic", research_mode="deep")
    state["run_id"] = run.id

    completed = service.execute(run.id)
    after = dict(completed.research_context.get("approach") or {})
    assert state["at_cancel"] is not None
    # An update must already have happened before the cancel, otherwise this
    # control would pass trivially.
    assert state["at_cancel"].get("origin") == "direction_update"
    assert after.get("summary") == state["at_cancel"].get("summary")
    assert after.get("sequence") == state["at_cancel"].get("sequence")


def test_running_cancel_rejects_a_new_opening_checkpoint(tmp_path):
    """Inside the running+cancel window, a new approach must not be written."""
    repository = WebLookupRepository(RuntimeDatabase(tmp_path / "runtime.db"))
    state = {"run_id": "", "done": False}
    gateway = ScriptedGateway({"area": [_result("https://c.test/1", "Focus Source")]})
    base_search = gateway.search

    def race_search(query, *, max_items: int = 10):
        if not state["done"] and state["run_id"]:
            state["done"] = True
            repository.request_cancel(state["run_id"])
            current = repository.get(state["run_id"])
            assert current.status == "running"  # running window, cancel recorded
            before = dict(current.research_context.get("approach") or {})
            operation_id = str(
                ((current.research_context.get("operation") or {}).get("active_operation_id")) or ""
            )
            stale = dict(before)
            stale["summary"] = "取消后不应出现的更新"
            stale["sequence"] = int(before.get("sequence") or 0) + 1
            stale["origin"] = "direction_update"
            stale["status"] = "ready"
            context = dict(current.research_context)
            context["approach"] = stale
            repository.checkpoint(
                state["run_id"],
                operation_id=operation_id,
                research_context=context,
                query_attempts=[],
                selected_sources=[],
                rejected_sources=[],
                items=[],
                warnings=[],
            )
            after = dict(repository.get(state["run_id"]).research_context.get("approach") or {})
            assert after.get("summary") == before.get("summary")
            assert after.get("sequence") == before.get("sequence")
        return base_search(query, max_items=max_items)

    gateway.search = race_search
    service = WebLookupService(
        repository,
        gateway,
        planner=ScriptedPlanner(
            initial=["focus area", "second area", "third area"],
            revisions=[{"done": False, "additional": []}, {"done": True, "additional": []}],
        ),
    )
    run = service.create("cancel race topic", research_mode="deep")
    state["run_id"] = run.id
    service.execute(run.id)


def test_standard_mode_unchanged(tmp_path):
    gateway = ScriptedGateway({"standard": [_result("https://s.test/5", "Std")]})
    repository = WebLookupRepository(RuntimeDatabase(tmp_path / "runtime.db"))
    service = WebLookupService(repository, gateway)
    run = service.create("standard topic")
    assert run.research_context.get("research_mode", "standard") == "standard"
    assert "deep" not in run.research_context
    completed = service.execute(run.id)
    assert completed.status == "completed"
    # Standard path never produces deep structures.
    assert "deep" not in completed.research_context


def test_planning_stage_recorded_in_stage_history(tmp_path):
    gateway = ScriptedGateway({"topic": [_result("https://p.test/6", "Plan Source")]})
    planner = ScriptedPlanner(initial=["Topic question"])
    service = _service(tmp_path, gateway, planner)
    run = service.create("planned topic", research_mode="deep")
    completed = service.execute(run.id)
    # Final stage is completed; steps log records the planning entry.
    steps = completed.research_context["deep"]["steps"]
    kinds = [step["kind"] for step in steps]
    assert "planning" in kinds
    assert "round" in kinds

def test_legacy_deep_entry_uses_the_widened_external_defaults():
    from src.application.web_lookup_service import WebLookupService

    assert WebLookupService._DEEP_MAX_ROUNDS_DEFAULT == 12
    assert WebLookupService._DEEP_MAX_READS_DEFAULT == 60
    assert WebLookupService._DEEP_MAX_TOTAL_CHARS_DEFAULT == 240_000


class WindowAwareGateway(ScriptedGateway):
    """Records the Deep window forwarded into search/read calls."""

    def __init__(self, search_map, fail_reads=None):
        super().__init__(search_map, fail_reads)
        self.search_deadlines: list[float | None] = []
        self.read_timeouts: list[float | None] = []

    def search(self, query, *, max_items=10, deadline=None):
        self.search_deadlines.append(deadline)
        return super().search(query, max_items=max_items)

    def read(self, url, *, max_chars=6000, timeout=None):
        self.read_timeouts.append(timeout)
        return super().read(url, max_chars=max_chars)


def test_deep_forwards_its_hard_window_to_search_and_read(tmp_path, monkeypatch):
    monkeypatch.setenv("WEB_RESEARCH_DEEP_HARD_SECONDS", "120")
    monkeypatch.setenv("WEB_RESEARCH_DEEP_READ_TIMEOUT_SECONDS", "20")
    gateway = WindowAwareGateway(
        {"alpha": [_result("https://example.org/alpha", "alpha")]}
    )
    service = _service(tmp_path, gateway, ScriptedPlanner(["alpha"]))
    run = service.create("compare alpha", research_mode="deep")

    completed = service.execute(run.id)

    assert completed.status == "completed"
    assert gateway.search_deadlines and all(
        deadline is not None for deadline in gateway.search_deadlines
    )
    assert gateway.read_timeouts and all(
        timeout is not None and 0 < timeout <= 20 for timeout in gateway.read_timeouts
    )


def test_deep_forwards_the_window_to_planning_and_revision(tmp_path):
    seen: dict[str, float | None] = {}

    class WindowPlanner(ScriptedPlanner):
        def plan(self, query, context, *, timeout=None):
            seen["plan"] = timeout
            return list(self.initial)

        def revise(self, memo, notes, remaining, *, timeout=None):
            seen["revise"] = timeout
            return {"done": True, "additional": []}

    gateway = ScriptedGateway(
        {"alpha": [_result("https://example.org/alpha", "alpha")]}
    )
    service = _service(tmp_path, gateway, WindowPlanner(["alpha"]))
    run = service.create("compare alpha", research_mode="deep")

    completed = service.execute(run.id)

    assert completed.status == "completed"
    assert seen["plan"] is not None and 0 < seen["plan"] <= 120
    assert seen["revise"] is not None and 0 < seen["revise"] <= 120
