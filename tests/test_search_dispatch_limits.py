"""Independent scheduler limits for search and same-host reads."""
from contextvars import ContextVar
from threading import Barrier, Event, Lock

from src.llm_client import _dispatch_prepared_tools
from src.tools.web_agent import _parallel_resource_key


def test_search_limit_is_independent_of_read_host_limit():
    entries = [
        {"name": "web_search", "arguments": {"query": str(i)}, "result": None}
        for i in range(4)
    ] + [
        {"name": "web_read", "arguments": {"url": "https://example.org/" + str(i)}, "result": None}
        for i in range(3)
    ]
    active = {"search": 0, "read:example.org": 0}
    peak = dict(active)
    lock = Lock()
    filled = Event()

    def execute(name, arguments):
        key = _parallel_resource_key(name, arguments)
        with lock:
            active[key] += 1
            peak[key] = max(peak[key], active[key])
            if active["search"] == 4 and active["read:example.org"] == 2:
                filled.set()
        try:
            assert filled.wait(5), "independent search/read capacities were not filled"
            return {"ok": True}
        finally:
            with lock:
                active[key] -= 1

    cancelled = _dispatch_prepared_tools(
        entries, execute_tool=execute, max_parallel=6,
        parallel_safe=lambda *args: True, should_cancel=None,
        mark_stop=lambda reason: None, parallel_key=_parallel_resource_key,
        max_parallel_per_key=2, parallel_key_limits={"search": 4},
    )
    assert not cancelled
    assert peak == {"search": 4, "read:example.org": 2}
    assert all(entry["result"] == {"ok": True} for entry in entries)


def test_wide_mixed_group_retains_context_and_fills_sixteen_slots():
    # Eight searches plus two independent hosts with four reads each.
    entries = [
        {"name": "web_search", "arguments": {"query": str(i)}, "result": None}
        for i in range(8)
    ] + [
        {"name": "web_read", "arguments": {"url": f"https://{host}/{i}"}, "result": None}
        for host in ("a.example.org", "b.example.org") for i in range(4)
    ]
    scope = ContextVar("test_scope", default="")
    barrier = Barrier(16)

    def execute(name, arguments):
        assert scope.get() == "research-budget"
        scope.set(str(arguments))
        barrier.wait(timeout=10)
        return {"ok": True}

    token = scope.set("research-budget")
    try:
        cancelled = _dispatch_prepared_tools(
            entries, execute_tool=execute, max_parallel=16,
            parallel_safe=lambda *args: True, should_cancel=None,
            mark_stop=lambda reason: None, parallel_key=_parallel_resource_key,
            max_parallel_per_key=4, parallel_key_limits={"search": 8},
        )
        assert not cancelled
        assert scope.get() == "research-budget"
        assert all(entry["result"] == {"ok": True} for entry in entries)
    finally:
        scope.reset(token)


def test_wide_autonomous_configuration_is_bounded(monkeypatch):
    from src.tools.web_agent import _parallel_host_limit, _parallel_read_limit

    monkeypatch.delenv("WEB_AUTONOMOUS_MAX_PARALLEL_READS", raising=False)
    monkeypatch.delenv("WEB_TOOL_MAX_PARALLEL_PER_HOST", raising=False)
    assert _parallel_read_limit("WEB_AUTONOMOUS_MAX_PARALLEL_READS") == 16
    assert _parallel_host_limit() == 4
    monkeypatch.setenv("WEB_AUTONOMOUS_MAX_PARALLEL_READS", "999")
    monkeypatch.setenv("WEB_TOOL_MAX_PARALLEL_PER_HOST", "999")
    assert _parallel_read_limit("WEB_AUTONOMOUS_MAX_PARALLEL_READS") == 32
    assert _parallel_host_limit() == 8
