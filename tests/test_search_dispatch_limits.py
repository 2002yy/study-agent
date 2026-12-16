"""Independent scheduler limits for search and same-host reads."""
from threading import Event, Lock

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
