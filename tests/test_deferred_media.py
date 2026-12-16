"""Deferred media contract: bounded ownership, actual read evidence and cleanup."""
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from contextvars import ContextVar
from types import SimpleNamespace
from threading import Event, Lock
import time

from src.tools.research_budget import AutonomousBudget, AutonomousToolBudget
from src.tools.research_deferred_reads import DeferredReads, deferred_tools
from src.tools.web_agent import WEB_TOOLS
from src.web.tool_evidence import admit_tool_evidence


ARGS = {"url": "https://example.org/interview.mp3", "mode": "audio"}


def _gate(execute, *, reads=4, tools=20):
    return AutonomousToolBudget(
        execute, AutonomousBudget(20, 4, reads, 20, tools, 60),
        time.monotonic() + 60,
    )


def _manager(gate, cancelled=lambda: False, max_pending=1, *, allow_pages=False, host_limit=4, workers=1):
    return DeferredReads(
        gate, gate.admit_deferred_control, cancelled, time.monotonic() + 60, max_pending=max_pending,
        allow_pages=allow_pages, host_limit=host_limit, workers=workers,
    )


def test_ticket_allows_other_work_and_collects_original_read_only_once():
    started, release = Event(), Event()
    scope = ContextVar("scope", default="")
    executed = []

    def execute(name, args):
        executed.append((name, args))
        assert scope.get() == "research-scope"
        if name == "web_read":
            started.set()
            assert release.wait(5)
            return {"ok": True, "url": args["url"], "content": "Spoken evidence. " * 60}
        return {"status": "ok", "results": []}

    gate = _gate(execute)
    manager = _manager(gate)
    token = scope.set("research-scope")
    try:
        pending = manager("research_read_submit", ARGS)
        assert pending["status"] == "pending" and pending["ok"] is False
        assert started.wait(5)
        ticket = pending["async_ticket"]
        assert not admit_tool_evidence(
            [{"name": "web_read", "arguments": ARGS, "result": pending}],
            require_discovery=False,
        )[0]
        assert manager("web_search", {"query": "independent"})["status"] == "ok"
        assert manager("research_read_submit", ARGS)["async_ticket"] == ticket
        assert manager("video_frames", {})["status"] == "pending"
        assert manager("web_read", {**ARGS, "async_ticket": ticket, "start_seconds": 1})["ok"] is False
        release.set()
        collected = manager("web_read", {**ARGS, "async_ticket": ticket})
        assert collected["ok"] is True and collected["read_id"]
        assert admit_tool_evidence(
            [{"name": "web_read", "arguments": ARGS, "result": collected}],
            require_discovery=False,
        )[0]
        assert manager("web_read", {**ARGS, "async_ticket": ticket})["ok"] is False
        assert gate.snapshot()["reads"] == 1
        assert sum(name == "web_read" for name, _ in executed) == 1
        assert not manager.pending()
    finally:
        release.set()
        manager.close()
        scope.reset(token)


def test_close_drains_uncollected_read_and_preserves_its_arguments():
    gate = _gate(lambda name, args: {
        "ok": True, "url": args["url"], "content": "Actual source body. " * 80,
    })
    manager = _manager(gate)
    assert manager("research_read_submit", ARGS)["status"] == "pending"
    # Await the fixture future so cancellation of a not-yet-started job
    # is not a race with this test's intended completed-result case.
    assert next(iter(manager._jobs.values())).future is not None
    next(iter(manager._jobs.values())).future.result(timeout=5)
    rows = manager.close()
    assert len(rows) == 1 and rows[0]["arguments"] == ARGS
    assert rows[0]["name"] == "web_read" and rows[0]["result"]["ok"]
    assert not manager.pending()


def test_control_calls_and_worker_read_share_existing_quota():
    executed = []
    gate = _gate(lambda name, args: executed.append(name) or {"ok": True}, tools=1)
    manager = _manager(gate)
    try:
        assert manager("research_read_submit", ARGS)["status"] == "pending"
        assert next(iter(manager._jobs.values())).future is not None
        result = next(iter(manager._jobs.values())).future.result(timeout=5)
        assert result["reason"] == "tool_quota"
        assert not executed
        assert gate.snapshot()["tool_calls"] == 1
        assert gate.snapshot()["reads"] == 0
    finally:
        manager.close()


def test_schema_is_opt_in_and_does_not_mutate_default_tools():
    tools = deferred_tools(WEB_TOOLS)
    default_read = next(t["function"] for t in WEB_TOOLS if t["function"]["name"] == "web_read")
    read = next(t["function"] for t in tools if t["function"]["name"] == "web_read")
    submit = next(t["function"] for t in tools if t["function"]["name"] == "research_read_submit")
    assert "async_ticket" not in default_read["parameters"]["properties"]
    assert "async_ticket" in read["parameters"]["properties"]
    assert submit["parameters"]["properties"]["mode"]["enum"] == ["video", "audio"]


def test_ticket_cannot_cross_runs_and_closed_manager_cannot_reopen():
    first = _manager(_gate(lambda name, args: {"ok": True}))
    second = _manager(_gate(lambda name, args: {"ok": True}))
    try:
        old = first("research_read_submit", ARGS)
        new = second("research_read_submit", ARGS)
        assert old["async_ticket"] != new["async_ticket"]
        assert second("web_read", old["collect_arguments"])["ok"] is False
        assert new["async_ticket"] in second.state_line()
        assert second("web_read", new["collect_arguments"])["ok"] is True
    finally:
        first.close()
        second.close()
    assert first.close() == []
    assert first("research_read_submit", ARGS)["error"] == "deferred read run is closed"


def test_cancellation_refuses_collection_but_drains_started_actual_read():
    started, release, cancelled = Event(), Event(), Event()

    def execute(name, args):
        started.set()
        assert release.wait(5)
        return {"ok": True, "url": args["url"], "content": "Actual body. " * 80}

    gate = _gate(execute)
    manager = _manager(gate, cancelled.is_set)
    try:
        pending = manager("research_read_submit", ARGS)
        assert started.wait(5)
        cancelled.set()
        assert manager("web_read", pending["collect_arguments"])["status"] == "cancelled"
        release.set()
        rows = manager.close()
        assert len(rows) == 1 and rows[0]["result"]["ok"]
        assert gate.snapshot()["reads"] == 1
        assert not manager.pending()
    finally:
        release.set()
        manager.close()


def test_exhausted_control_quota_does_not_discard_completed_read():
    gate = _gate(lambda name, args: {
        "ok": True, "url": args["url"], "content": "Actual body. " * 80,
    }, tools=2)
    manager = _manager(gate)
    try:
        pending = manager("research_read_submit", ARGS)
        assert next(iter(manager._jobs.values())).future is not None
        assert next(iter(manager._jobs.values())).future.result(timeout=5)["ok"]
        assert manager("web_read", pending["collect_arguments"])["reason"] == "tool_quota"
        rows = manager.close()
        assert len(rows) == 1 and rows[0]["result"]["ok"]
        assert gate.snapshot()["tool_calls"] == 2
    finally:
        manager.close()


def test_collect_waits_internally_instead_of_consuming_another_control_round(monkeypatch):
    gate = _gate(lambda name, args: {"ok": True, "url": args["url"], "content": "Body"})
    manager = _manager(gate)
    try:
        pending = manager("research_read_submit", ARGS)
        assert next(iter(manager._jobs.values())).future is not None
        future = next(iter(manager._jobs.values())).future
        expected = future.result(timeout=5)
        waits = []

        def result(timeout=None):
            waits.append(timeout)
            if len(waits) <= 2:
                raise FutureTimeout()
            return expected

        monkeypatch.setattr(future, "result", result)
        collected = manager("web_read", pending["collect_arguments"])
        assert collected == expected
        assert len(waits) == 3 and all(0 < wait <= 0.25 for wait in waits)
        assert gate.snapshot()["tool_calls"] == 3  # submit, actual read, collect
        assert not manager.pending()
    finally:
        manager.close()


def test_collect_observes_cancel_during_wait_and_preserves_owned_result(monkeypatch):
    cancelled = Event()
    manager = _manager(_gate(lambda name, args: {"ok": True}), cancelled.is_set)
    try:
        pending = manager("research_read_submit", ARGS)
        assert next(iter(manager._jobs.values())).future is not None
        future = next(iter(manager._jobs.values())).future
        expected = future.result(timeout=5)

        def result(timeout=None):
            if timeout is None:
                return expected
            assert 0 < timeout <= 0.25
            cancelled.set()
            raise FutureTimeout()

        monkeypatch.setattr(future, "result", result)
        assert manager("web_read", pending["collect_arguments"]) == {
            "ok": False, "status": "cancelled", "reason": "user_cancelled",
        }
        assert manager.pending()
        assert manager.close()[0]["result"] == expected
    finally:
        manager.close()


def test_collect_respects_remaining_deadline_without_losing_ticket(monkeypatch):
    manager = _manager(_gate(lambda name, args: {"ok": True}))
    try:
        pending = manager("research_read_submit", ARGS)
        assert next(iter(manager._jobs.values())).future is not None
        future = next(iter(manager._jobs.values())).future
        expected = future.result(timeout=5)
        clock = [100.0]
        manager.deadline = 100.125
        monkeypatch.setattr(
            "src.tools.research_deferred_reads.time",
            SimpleNamespace(monotonic=lambda: clock[0]),
        )
        waits = []

        def result(timeout=None):
            if timeout is None:
                return expected
            waits.append(timeout)
            clock[0] += timeout
            raise FutureTimeout()

        monkeypatch.setattr(future, "result", result)
        assert manager("web_read", pending["collect_arguments"]) == {
            "ok": False, "status": "budget_exhausted", "reason": "wall_time",
        }
        assert waits == [0.125]
        assert manager.pending()
        assert manager.close()[0]["result"] == expected
    finally:
        manager.close()


def test_worker_propagates_media_cancel_scope_to_actual_read():
    from src.web.media_interrupt import check_media_interrupt

    entered, cancelled = Event(), Event()

    def execute(name, args):
        entered.set()
        assert cancelled.wait(5)
        check_media_interrupt()
        raise AssertionError("cancelled media work continued")

    gate = _gate(execute)
    manager = _manager(gate, cancelled.is_set)
    try:
        pending = manager("research_read_submit", ARGS)
        assert pending["status"] == "pending"
        assert entered.wait(5)
        cancelled.set()
        rows = manager.close()
        assert len(rows) == 1
        assert rows[0]["result"] == {
            "ok": False, "status": "cancelled", "reason": "user_cancelled",
        }
        assert gate.snapshot()["reads"] == 1
        assert not manager.pending()
    finally:
        cancelled.set()
        manager.close()


ARGS_B = {"url": "https://example.org/second.mp3", "mode": "audio"}
ARGS_C = {"url": "https://example.org/third.mp3", "mode": "audio"}


def test_multiple_tickets_share_one_worker_and_capacity():
    started, release, second_started = Event(), Event(), Event()
    executed = []

    def execute(name, args):
        executed.append(args["url"])
        if args == ARGS:
            started.set()
            assert release.wait(5)
        else:
            second_started.set()
        return {"ok": True, "url": args["url"], "content": "Actual body. " * 80}

    gate = _gate(execute)
    manager = _manager(gate, max_pending=2)
    try:
        first = manager("research_read_submit", ARGS)
        assert started.wait(5)
        second = manager("research_read_submit", ARGS_B)
        assert second["phase"] == "queued"
        assert not second_started.is_set()
        assert first["async_ticket"] != second["async_ticket"]
        assert manager("research_read_submit", ARGS_B)["async_ticket"] == second["async_ticket"]
        full = manager("research_read_submit", ARGS_C)
        assert full["reason"] == "read_tickets_full" and len(full["pending_tickets"]) == 2
        assert all(ticket["async_ticket"] in manager.state_line() for ticket in (first, second))
        assert not manager("web_read", {**ARGS, "async_ticket": second["async_ticket"]})["ok"]
        release.set()
        # Collect in reverse submission order; results retain their own identity.
        assert manager("web_read", second["collect_arguments"])["url"] == ARGS_B["url"]
        assert manager.pending()
        assert manager("web_read", first["collect_arguments"])["url"] == ARGS["url"]
        assert executed == [ARGS["url"], ARGS_B["url"]]
        assert gate.snapshot()["reads"] == 2
        assert not manager.pending()
    finally:
        release.set()
        manager.close()


def test_cancel_queued_ticket_without_running_or_cancelling_peer():
    started, release = Event(), Event()
    executed = []

    def execute(name, args):
        executed.append(args["url"])
        started.set()
        assert release.wait(5)
        return {"ok": True, "url": args["url"], "content": "Actual body. " * 80}

    gate = _gate(execute)
    manager = _manager(gate, max_pending=2)
    try:
        first = manager("research_read_submit", ARGS)
        assert started.wait(5)
        second = manager("research_read_submit", ARGS_B)
        assert manager("research_read_cancel", {"async_ticket": second["async_ticket"]})["status"] == "pending"
        assert manager("web_read", second["collect_arguments"]) == {
            "ok": False, "status": "cancelled", "reason": "read_ticket_cancelled",
        }
        assert manager.pending()
        release.set()
        assert manager("web_read", first["collect_arguments"])["ok"]
        assert executed == [ARGS["url"]]
        assert gate.snapshot()["reads"] == 1
    finally:
        release.set()
        manager.close()


def test_cancel_running_ticket_preserves_other_ticket_and_completed_result():
    from src.web.media_interrupt import check_media_interrupt

    started, check = Event(), Event()

    def execute(name, args):
        if args == ARGS:
            started.set()
            assert check.wait(5)
            check_media_interrupt()
            raise AssertionError("cancelled media work continued")
        return {"ok": True, "url": args["url"], "content": "Actual body. " * 80}

    gate = _gate(execute)
    manager = _manager(gate, max_pending=2)
    try:
        first = manager("research_read_submit", ARGS)
        assert started.wait(5)
        second = manager("research_read_submit", ARGS_B)
        manager("research_read_cancel", {"async_ticket": first["async_ticket"]})
        check.set()
        assert manager("web_read", first["collect_arguments"])["reason"] == "read_ticket_cancelled"
        manager._jobs[second["async_ticket"]].future.result(timeout=5)
        manager("research_read_cancel", {"async_ticket": second["async_ticket"]})
        assert manager("web_read", second["collect_arguments"])["url"] == ARGS_B["url"]
        assert gate.snapshot()["reads"] == 2
    finally:
        check.set()
        manager.close()


def test_close_cancels_all_queued_before_draining_started_work():
    started, release = Event(), Event()
    executed = []

    def execute(name, args):
        executed.append(args["url"])
        started.set()
        assert release.wait(5)
        return {"ok": True, "url": args["url"], "content": "Actual body. " * 80}

    gate = _gate(execute)
    manager = _manager(gate, max_pending=3)
    try:
        manager("research_read_submit", ARGS)
        assert started.wait(5)
        manager("research_read_submit", ARGS_B)
        third = manager("research_read_submit", ARGS_C)
        manager._jobs[third["async_ticket"]].future.add_done_callback(lambda _: release.set())
        rows = manager.close()
        assert len(rows) == 1 and rows[0]["arguments"] == ARGS and rows[0]["result"]["ok"]
        assert executed == [ARGS["url"]]
        assert not manager.pending()
    finally:
        release.set()
        manager.close()


PAGE = {"url": "https://example.org/article", "mode": "http"}
BROWSE = {"url": "https://example.net/discussion", "mode": "browse"}


def test_page_schema_and_submit_are_separately_opt_in():
    default = deferred_tools(WEB_TOOLS)
    enabled = deferred_tools(WEB_TOOLS, allow_pages=True)
    default_submit = next(tool["function"] for tool in default if tool["function"]["name"] == "research_read_submit")
    assert default_submit["parameters"]["properties"]["mode"]["enum"] == ["video", "audio"]
    schema = next(tool["function"] for tool in enabled if tool["function"]["name"] == "research_read_submit")
    assert schema["parameters"]["properties"]["mode"]["enum"] == ["video", "audio", "http", "browse"]
    assert len([tool for tool in enabled if tool["function"]["name"].endswith("_submit")]) == 1
    assert "browser_view" not in schema["parameters"]["properties"]
    gate = _gate(lambda name, args: {"ok": True})
    manager = _manager(gate)
    try:
        assert not manager("research_read_submit", PAGE)["ok"]
        assert not manager.pending()
        assert gate.snapshot()["reads"] == 0
    finally:
        manager.close()


def test_page_submit_rejects_ambiguous_and_stateful_modes():
    executed = []
    gate = _gate(lambda name, args: executed.append(args) or {"ok": True})
    manager = _manager(gate, allow_pages=True)
    try:
        for args in (
            {**PAGE, "mode": "auto"},
            {**PAGE, "mode": "comments"},
            {**BROWSE, "browser_view": {}},
            {**ARGS, "browser_view": {}},
            {"url": ARGS["url"], "mode": "http"},
            {**PAGE, "async_ticket": "forged"},
            {"url": "http://127.0.0.1/private", "mode": "http"},
        ):
            assert not manager("research_read_submit", args)["ok"]
            assert not manager.pending()
        assert not executed
    finally:
        manager.close()


def test_deferred_http_at_host_limit_one_blocks_same_host_but_overlaps_other_hosts():
    started, release = Event(), Event()
    executed = []

    def execute(name, args):
        executed.append((name, args))
        if args == PAGE:
            started.set()
            assert release.wait(5)
        return {"ok": True, "url": args.get("url"), "content": "Actual source body. " * 80}

    gate = _gate(execute)
    manager = _manager(gate, allow_pages=True, host_limit=1)
    try:
        ticket = manager("research_read_submit", PAGE)
        assert ticket["status"] == "pending"
        assert started.wait(5)
        same_host = {"url": "https://example.org/second-article", "mode": "http"}
        blocked = manager("web_read", same_host)
        assert blocked["reason"] == "deferred_resource_busy"
        assert blocked["pending_tickets"][0]["async_ticket"] == ticket["async_ticket"]
        other = {"url": "https://example.net/article", "mode": "http"}
        assert manager("web_read", other)["ok"]
        assert manager("web_search", {"query": "independent"})["ok"]
        assert "Deferred page is running" in manager.state_line()
        assert not admit_tool_evidence(
            [{"name": "web_read", "arguments": PAGE, "result": ticket}],
            require_discovery=False,
        )[0]
        release.set()
        result = manager("web_read", ticket["collect_arguments"])
        assert result["ok"] and result["url"] == PAGE["url"]
        assert admit_tool_evidence(
            [{"name": "web_read", "arguments": PAGE, "result": result}],
            require_discovery=False,
        )[0]
        assert manager("web_read", same_host)["ok"]
        assert gate.snapshot()["reads"] == 3
    finally:
        release.set()
        manager.close()


def test_deferred_browse_preserves_browser_lane_and_shares_media_queue():
    started, release = Event(), Event()
    executed = []

    def execute(name, args):
        executed.append(args)
        if args == BROWSE:
            started.set()
            assert release.wait(5)
        return {"ok": True, "url": args.get("url"), "content": "Actual source body. " * 80}

    gate = _gate(execute)
    manager = _manager(gate, max_pending=2, allow_pages=True)
    try:
        page = manager("research_read_submit", BROWSE)
        assert started.wait(5)
        media = manager("research_read_submit", ARGS)
        assert media["phase"] == "queued"
        assert manager("web_read", {**PAGE, "mode": "browse"})["reason"] == "deferred_resource_busy"
        assert manager("web_read", {**PAGE, "mode": "auto"})["reason"] == "deferred_resource_busy"
        assert manager("web_read", PAGE)["ok"]
        assert manager("research_read_submit", PAGE)["reason"] == "read_tickets_full"
        release.set()
        assert manager("web_read", page["collect_arguments"])["url"] == BROWSE["url"]
        assert manager("web_read", media["collect_arguments"])["url"] == ARGS["url"]
        assert executed == [BROWSE, PAGE, ARGS]
    finally:
        release.set()
        manager.close()


def test_running_page_cancel_preserves_actual_completed_result():
    started, release = Event(), Event()

    def execute(name, args):
        started.set()
        assert release.wait(5)
        return {"ok": True, "url": args["url"], "content": "Actual source body. " * 80}

    gate = _gate(execute)
    manager = _manager(gate, allow_pages=True)
    try:
        ticket = manager("research_read_submit", PAGE)
        assert started.wait(5)
        manager("research_read_cancel", {"async_ticket": ticket["async_ticket"]})
        release.set()
        result = manager("web_read", ticket["collect_arguments"])
        assert result["ok"] and result["url"] == PAGE["url"]
    finally:
        release.set()
        manager.close()


def test_shared_host_capacity_counts_actual_background_and_foreground_reads():
    background_started, foreground_started, release = Event(), Event(), Event()
    lock = Lock()
    active = 0
    peak = 0
    calls = []

    def execute(name, args):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
            calls.append(args["url"])
            if args == PAGE:
                background_started.set()
            if active == 4:
                foreground_started.set()
        try:
            assert release.wait(5)
            return {"ok": True, "url": args["url"], "content": "Actual body. " * 80}
        finally:
            with lock:
                active -= 1

    gate = _gate(execute, reads=8)
    manager = _manager(gate, allow_pages=True, host_limit=4)
    try:
        ticket = manager("research_read_submit", PAGE)
        assert background_started.wait(5)
        args = [{"url": f"https://example.org/foreground-{i}", "mode": "http"} for i in range(4)]
        with ThreadPoolExecutor(max_workers=3) as workers:
            futures = [workers.submit(manager, "web_read", item) for item in args[:3]]
            try:
                assert foreground_started.wait(5)
                assert manager("web_read", args[3])["reason"] == "deferred_resource_busy"
                assert gate.snapshot()["reads"] == 4
            finally:
                release.set()
            assert all(f.result(timeout=5)["ok"] for f in futures)
        # Completed but uncollected tickets no longer hold a resource slot.
        manager._jobs[ticket["async_ticket"]].future.result(timeout=5)
        assert manager.pending()
        assert manager("web_read", args[3])["ok"]
        assert manager("web_read", ticket["collect_arguments"])["ok"]
        assert peak == 4 and len(calls) == 5
        assert gate.snapshot()["reads"] == 5
    finally:
        release.set()
        manager.close()


def test_shared_admission_atomic_multi_key_and_exception_release():
    from src.tools.research_read_admission import ReadAdmission
    import pytest

    admission = ReadAdmission(1)
    opts = {"deadline": time.monotonic() + 5, "cancelled": lambda: False, "wait": False}
    with admission.acquire(("browser",), **opts) as reason:
        assert not reason
        with admission.acquire(("read:example.org", "browser"), **opts) as busy:
            assert busy == "deferred_resource_busy"
        # Failed multi-key admission did not reserve the available host.
        with admission.acquire(("read:example.org",), **opts) as available:
            assert not available
    with pytest.raises(ValueError):
        with admission.acquire(("browser", "read:example.org"), **opts) as reason:
            assert not reason
            raise ValueError("fixture")
    with admission.acquire(("browser", "read:example.org"), **opts) as reason:
        assert not reason


def test_shared_admission_cancelled_wait_and_expired_deadline():
    from src.tools.research_read_admission import ReadAdmission

    admission = ReadAdmission(1)
    cancelled = Event()
    opts = {"deadline": time.monotonic() + 5, "cancelled": cancelled.is_set, "wait": True}
    with admission.acquire(("media",), **opts) as owner:
        assert not owner
        cancelled.set()
        with admission.acquire(("media",), **opts) as reason:
            assert reason == "user_cancelled"
    cancelled.clear()
    with admission.acquire(("media",), **{**opts, "deadline": time.monotonic() - 1}) as reason:
        assert reason == "wall_time"
    with admission.acquire(("media",), **opts) as reason:
        assert not reason


def test_queued_media_does_not_reserve_media_slot_behind_page():
    started, release = Event(), Event()

    def execute(name, args):
        if args == PAGE:
            started.set()
            assert release.wait(5)
        return {"ok": True, "url": args.get("url"), "content": "Actual body. " * 80}

    gate = _gate(execute)
    manager = _manager(gate, allow_pages=True, max_pending=2)
    try:
        page = manager("research_read_submit", PAGE)
        assert started.wait(5)
        media = manager("research_read_submit", ARGS)
        assert media["phase"] == "queued"
        assert manager("web_read", ARGS_B)["ok"]
        release.set()
        assert manager("web_read", page["collect_arguments"])["ok"]
        assert manager("web_read", media["collect_arguments"])["ok"]
    finally:
        release.set()
        manager.close()


def test_resource_dispatch_skips_blocked_media_and_refills_without_model_call():
    media_started, page_started, browse_started, second_started = (Event() for _ in range(4))
    release_media, release_page, release_browse = (Event() for _ in range(3))
    lock = Lock()
    active = 0
    peak = 0
    scope = ContextVar("dispatch-test-scope", default="")
    contexts = {}

    def execute(name, args):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
            contexts[args["url"]] = scope.get()
        try:
            if args == ARGS:
                media_started.set()
                assert release_media.wait(5)
            elif args == ARGS_B:
                second_started.set()
            elif args == PAGE:
                page_started.set()
                assert release_page.wait(5)
            elif args == BROWSE:
                browse_started.set()
                assert release_browse.wait(5)
            return {"ok": True, "url": args["url"], "content": "Actual body. " * 80}
        finally:
            with lock:
                active -= 1

    gate = _gate(execute, reads=8)
    manager = _manager(gate, allow_pages=True, max_pending=4, workers=3)
    try:
        scope.set("first")
        first = manager("research_read_submit", ARGS)
        assert media_started.wait(5)
        scope.set("second")
        second = manager("research_read_submit", ARGS_B)
        assert second["phase"] == "queued"
        scope.set("page")
        page = manager("research_read_submit", PAGE)
        scope.set("browse")
        browse = manager("research_read_submit", BROWSE)
        assert page_started.wait(5) and browse_started.wait(5)
        assert not second_started.is_set()
        assert gate.snapshot()["reads"] == 3
        release_media.set()
        # No model call, submit, collect or foreground activity triggers this refill.
        assert second_started.wait(5)
        release_page.set()
        release_browse.set()
        for ticket in (first, second, page, browse):
            assert manager("web_read", ticket["collect_arguments"])["ok"]
        assert peak == 3
        assert contexts == {ARGS["url"]: "first", ARGS_B["url"]: "second",
                            PAGE["url"]: "page", BROWSE["url"]: "browse"}
        assert gate.snapshot()["reads"] == 4
    finally:
        release_media.set()
        release_page.set()
        release_browse.set()
        manager.close()


def test_foreground_resource_release_automatically_dispatches_queued_read():
    foreground_started, foreground_release, page_started = Event(), Event(), Event()
    foreground = {"url": "https://example.org/foreground", "mode": "http"}

    def execute(name, args):
        if args == foreground:
            foreground_started.set()
            assert foreground_release.wait(5)
        elif args == PAGE:
            page_started.set()
        return {"ok": True, "url": args["url"], "content": "Actual body. " * 80}

    gate = _gate(execute)
    manager = _manager(gate, allow_pages=True, max_pending=3, host_limit=1, workers=2)
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            fg = pool.submit(manager, "web_read", foreground)
            try:
                assert foreground_started.wait(5)
                page = manager("research_read_submit", PAGE)
                assert page["phase"] == "queued"
                assert manager._running == 0
                browse = manager("research_read_submit", BROWSE)
                assert manager("web_read", browse["collect_arguments"])["ok"]
                assert not page_started.is_set()
            finally:
                foreground_release.set()
            assert fg.result(timeout=5)["ok"]
        assert page_started.wait(5)
        assert manager("web_read", page["collect_arguments"])["ok"]
        assert gate.snapshot()["reads"] == 3
    finally:
        foreground_release.set()
        manager.close()


def test_dispatch_cancel_queued_does_not_execute_or_hold_slot():
    started, release, page_started = Event(), Event(), Event()
    calls = []

    def execute(name, args):
        calls.append(args["url"])
        if args == ARGS:
            started.set()
            assert release.wait(5)
        elif args == PAGE:
            page_started.set()
        return {"ok": True, "url": args["url"], "content": "Actual body. " * 80}

    gate = _gate(execute)
    manager = _manager(gate, allow_pages=True, max_pending=3, workers=2)
    try:
        first = manager("research_read_submit", ARGS)
        assert started.wait(5)
        queued = manager("research_read_submit", ARGS_B)
        assert queued["phase"] == "queued"
        manager("research_read_cancel", {"async_ticket": queued["async_ticket"]})
        cancelled = manager("web_read", queued["collect_arguments"])
        assert cancelled["reason"] == "read_ticket_cancelled"
        page = manager("research_read_submit", PAGE)
        assert page_started.wait(5)
        release.set()
        assert manager("web_read", first["collect_arguments"])["ok"]
        assert manager("web_read", page["collect_arguments"])["ok"]
        assert ARGS_B["url"] not in calls
        assert gate.snapshot()["reads"] == 2
    finally:
        release.set()
        manager.close()


def test_dispatch_worker_exception_releases_slot_and_starts_next():
    from src.tools.research_read_admission import read_resource_keys

    first_started, release, next_started = Event(), Event(), Event()
    gate = _gate(lambda name, args: {"ok": True, "url": args["url"]})
    manager = _manager(gate, allow_pages=True, max_pending=3, workers=2)
    original = manager._run

    def fail_first(args, cancel):
        if args == ARGS:
            first_started.set()
            assert release.wait(5)
            raise RuntimeError("fixture worker exception")
        next_started.set()
        return original(args, cancel)

    manager._run = fail_first
    try:
        first = manager("research_read_submit", ARGS)
        assert first_started.wait(5)
        queued = manager("research_read_submit", ARGS_B)
        assert queued["phase"] == "queued"
        release.set()
        assert next_started.wait(5)
        import pytest
        with pytest.raises(RuntimeError, match="fixture worker exception"):
            manager("web_read", first["collect_arguments"])
        assert manager("web_read", queued["collect_arguments"])["ok"]
        # Collect failed future still raises, but its resource was released.
        with manager.admission.acquire(
            read_resource_keys("web_read", ARGS), deadline=time.monotonic() + 5,
            cancelled=lambda: False, wait=False,
        ) as reason:
            assert not reason
        # Remove the synthetic exception future to avoid raising again at teardown.
        del manager._jobs[first["async_ticket"]]
    finally:
        release.set()
        manager.close()


def test_dispatch_worker_count_is_bounded_by_tickets_and_media_only_mode():
    gate = _gate(lambda name, args: {"ok": True})
    media = _manager(gate, max_pending=4, workers=4)
    pages = _manager(gate, allow_pages=True, max_pending=2, workers=4)
    try:
        assert media.workers == 1
        assert pages.workers == 2
    finally:
        media.close()
        pages.close()
