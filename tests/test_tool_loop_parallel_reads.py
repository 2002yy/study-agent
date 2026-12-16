"""Independent page reads may share a turn; everything else keeps its order."""

from __future__ import annotations

import json
import threading
from concurrent.futures import Future
from types import SimpleNamespace

import pytest

from src.llm_client import run_tool_loop
from src.web.tool_gateway import GeneralWebGateway


def _call(index: int, name: str, arguments: dict) -> SimpleNamespace:
    return SimpleNamespace(
        id=f"call_{index}",
        function=SimpleNamespace(name=name, arguments=json.dumps(arguments)),
    )


def _run(monkeypatch, calls, execute_tool, **kwargs):
    responses = iter(
        [
            SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content=None, tool_calls=calls)
                    )
                ]
            ),
            SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content="done", tool_calls=[])
                    )
                ]
            ),
        ]
    )

    class Completions:
        def create(self, **_kwargs):
            return next(responses)

    monkeypatch.setattr(
        "src.llm_client.get_client",
        lambda **_kwargs: SimpleNamespace(
            chat=SimpleNamespace(completions=Completions())
        ),
    )
    monkeypatch.setattr(
        "src.llm_client.get_model_name",
        lambda *_args, **_kwargs: "test-model",
    )
    return run_tool_loop(
        [{"role": "user", "content": "read three pages"}],
        tools=[{"type": "function", "function": {"name": "web_read"}}],
        execute_tool=execute_tool,
        max_rounds=2,
        timeout=5.0,
        **kwargs,
    )


@pytest.mark.parametrize("parallelism", [3, 8, 16])
def test_consecutive_page_reads_really_overlap(monkeypatch, parallelism):
    urls = [f"https://{index}.example/doc" for index in range(parallelism)]
    calls = [
        _call(index, "web_read", {"url": url})
        for index, url in enumerate(urls)
    ]
    barrier = threading.Barrier(parallelism, timeout=5)

    def execute(name, arguments):
        # Block until all readers are in flight. A sequential loop would
        # break the barrier and turn this into an explicit failure.
        barrier.wait()
        return {"ok": True, "url": arguments["url"]}

    evidence = _run(
        monkeypatch,
        calls,
        execute,
        max_parallel_tools=parallelism,
        parallel_safe=lambda name, _arguments: name == "web_read",
    )

    assert [item["arguments"]["url"] for item in evidence] == urls
    assert all(item["result"]["ok"] for item in evidence)


def test_one_failing_read_does_not_cancel_its_neighbours(monkeypatch):
    calls = [
        _call(1, "web_read", {"url": "https://a.example/doc"}),
        _call(2, "web_read", {"url": "https://b.example/doc"}),
        _call(3, "web_read", {"url": "https://c.example/doc"}),
    ]

    def execute(_name, arguments):
        if arguments["url"].startswith("https://b."):
            raise RuntimeError("backend exploded")
        return {"ok": True, "url": arguments["url"]}

    evidence = _run(
        monkeypatch,
        calls,
        execute,
        max_parallel_tools=3,
        parallel_safe=lambda name, _arguments: name == "web_read",
    )

    assert evidence[0]["result"]["ok"] is True
    assert evidence[1]["result"] == {"error": "RuntimeError: backend exploded"}
    assert evidence[2]["result"]["ok"] is True


def test_without_the_predicate_reads_stay_sequential(monkeypatch):
    calls = [
        _call(1, "web_read", {"url": "https://a.example/doc"}),
        _call(2, "web_read", {"url": "https://b.example/doc"}),
    ]
    active = 0
    peak = 0
    lock = threading.Lock()

    def execute(_name, arguments):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        threading.Event().wait(0.05)
        with lock:
            active -= 1
        return {"ok": True, "url": arguments["url"]}

    _run(monkeypatch, calls, execute, max_parallel_tools=3)

    assert peak == 1


@pytest.mark.parametrize("partial", [False, True])
def test_parallel_refill_checks_cancellation_before_new_submissions(monkeypatch, partial):
    calls = [
        _call(index, "web_read", {"url": f"https://{index}.example/doc"})
        for index in range(1, 6)
    ]
    executed: list[str] = []
    lock = threading.Lock()
    initial = threading.Barrier(3, timeout=5)

    def execute(_name, arguments):
        with lock:
            executed.append(arguments["url"])
        initial.wait()
        return {"ok": True, "url": arguments["url"]}

    def cancelled() -> bool:
        with lock:
            return len(executed) >= 3

    checkpoints = []
    stop = {}

    def run():
        return _run(
            monkeypatch,
            calls,
            execute,
            max_parallel_tools=3,
            parallel_safe=lambda name, _arguments: name == "web_read",
            should_cancel=cancelled,
            return_partial_on_cancel=partial,
            stop_state=stop,
            on_round=checkpoints.append,
        )

    if partial:
        assert run() == checkpoints[0]
    else:
        with pytest.raises(RuntimeError, match="tool_loop_cancelled"):
            run()

    assert len(executed) == 3
    assert len(checkpoints) == 1
    assert [row["arguments"]["url"] for row in checkpoints[0]] == [
        json.loads(call.function.arguments)["url"]
        for call in calls[:3]
    ]
    assert stop["reason"] == "cancelled"
    assert stop["model_calls"] == 1


@pytest.fixture
def browse_off(monkeypatch):
    monkeypatch.setattr(
        "src.web.tool_gateway._browse_read_available", lambda: False
    )
    monkeypatch.delenv("WEB_BROWSE_READ_ENABLED", raising=False)


def test_http_reads_are_parallel_safe(browse_off):
    gateway = GeneralWebGateway(search_strategy="research")

    assert gateway.can_read_in_parallel("http", "https://example.org/a") is True
    assert gateway.can_read_in_parallel("auto", "https://example.org/a") is True


def test_browser_or_media_reads_never_join_a_parallel_group(monkeypatch):
    gateway = GeneralWebGateway(search_strategy="research")
    monkeypatch.setenv("WEB_BROWSE_READ_ENABLED", "1")

    assert gateway.can_read_in_parallel("auto", "https://example.org/a") is False
    assert gateway.can_read_in_parallel("browse", "https://example.org/a") is False
    assert gateway.can_read_in_parallel("video", "https://example.org/a") is False
    assert gateway.can_read_in_parallel("audio", "https://example.org/a") is False
    # Discussion reads take the browse path under "auto" (see gateway.read).
    assert gateway.can_read_in_parallel(
        "auto", "https://example.org/a", include_discussion=True
    ) is False
    assert gateway.can_read_in_parallel(
        "http", "https://example.org/a", include_discussion=True
    ) is True

    monkeypatch.delenv("WEB_BROWSE_READ_ENABLED", raising=False)
    assert gateway.can_read_in_parallel("auto", "https://example.org/ep.mp3") is False


def test_browser_first_strategy_keeps_reads_sequential(monkeypatch):
    monkeypatch.setattr(
        "src.web.tool_gateway._browse_read_available", lambda: True
    )
    monkeypatch.delenv("WEB_BROWSE_READ_ENABLED", raising=False)
    gateway = GeneralWebGateway(search_strategy="browser_first")

    assert gateway.can_read_in_parallel("auto", "https://example.org/a") is False
    assert gateway.can_read_in_parallel("http", "https://example.org/a") is True


def test_invalid_and_unsafe_calls_split_parallel_groups(monkeypatch):
    calls = [_call(i, "web_read", {"i": i}) for i in range(8)]
    calls[2].function.arguments = "[]"
    calls[5].function.name = "web_search"
    pools = []
    executed = []

    class RecordingPool:
        def __init__(self, *, max_workers, thread_name_prefix):
            assert max_workers == 2 and thread_name_prefix == "tool-read"
            self.ids = []
            pools.append(self.ids)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def submit(self, fn, run_one, entry):
            self.ids.append(entry["arguments"]["i"])
            future = Future()
            future.set_result(fn(run_one, entry))
            return future

    def execute(_name, arguments):
        executed.append(arguments["i"])
        return {"i": arguments["i"]}

    monkeypatch.setattr("src.llm_client.ThreadPoolExecutor", RecordingPool)
    evidence = _run(
        monkeypatch, calls, execute,
        max_parallel_tools=2,
        parallel_safe=lambda name, _args: name == "web_read",
    )
    assert pools == [[0, 1], [3, 4], [6, 7]]
    assert executed == [0, 1, 3, 4, 5, 6, 7]
    assert evidence[2]["result"]["error"].startswith("invalid_tool_arguments:")
    assert [row["result"]["i"] for row in evidence if "i" in row["result"]] == executed


@pytest.mark.parametrize("key,default,maximum", [
    ("WEB_TOOL_MAX_PARALLEL_READS", 8, 16),
    ("WEB_AUTONOMOUS_MAX_PARALLEL_READS", 16, 32),
])
@pytest.mark.parametrize("raw,expected", [(None, None), ("bad", None), ("0", 1), ("3", 3), ("12", 12), ("99", -1)])
def test_parallel_read_limit_is_configurable(monkeypatch, key, default, maximum, raw, expected):
    from src.tools.web_agent import _parallel_read_limit

    if raw is None:
        monkeypatch.delenv(key, raising=False)
    else:
        monkeypatch.setenv(key, raw)
    assert _parallel_read_limit(key) == (default if expected is None else maximum if expected == -1 else expected)


def test_dynamic_refill_does_not_wait_for_the_slowest_call(monkeypatch):
    calls = [_call(i, "web_read", {"i": i}) for i in range(4)]
    initial = threading.Barrier(2, timeout=5)
    third_started = threading.Event()
    lock = threading.Lock()
    active = 0
    peak = 0
    completed = []

    def execute(_name, arguments):
        nonlocal active, peak
        i = arguments["i"]
        with lock:
            active += 1
            peak = max(peak, active)
        try:
            if i in (0, 1):
                initial.wait()
            if i == 0:
                assert third_started.wait(5), "fixed batch would block the third read"
            if i == 2:
                third_started.set()
            with lock:
                completed.append(i)
            return {"i": i}
        finally:
            with lock:
                active -= 1

    evidence = _run(
        monkeypatch, calls, execute,
        max_parallel_tools=2,
        parallel_safe=lambda name, _args: name == "web_read",
    )
    assert peak == 2
    assert completed.index(1) < completed.index(0)
    assert [row["result"] for row in evidence] == [{"i": i} for i in range(4)]


def test_cancelled_refill_drains_slow_inflight_result(monkeypatch):
    calls = [_call(i, "web_read", {"i": i}) for i in range(4)]
    initial = threading.Barrier(2, timeout=5)
    cancelled = threading.Event()
    release = threading.Event()
    checkpoints = []
    stop = {}

    def execute(_name, arguments):
        i = arguments["i"]
        initial.wait()
        if i == 0:
            assert release.wait(5)
        else:
            cancelled.set()
        return {"i": i}

    def should_cancel():
        if cancelled.is_set():
            release.set()
            return True
        return False

    evidence = _run(
        monkeypatch, calls, execute,
        max_parallel_tools=2,
        parallel_safe=lambda name, _args: name == "web_read",
        should_cancel=should_cancel,
        return_partial_on_cancel=True,
        stop_state=stop,
        on_round=checkpoints.append,
    )
    assert [row["result"] for row in evidence] == [{"i": 0}, {"i": 1}]
    assert checkpoints == [evidence]
    assert stop["reason"] == "cancelled"


def test_host_cap_does_not_block_other_hosts_or_reorder_evidence(monkeypatch):
    from src.tools.web_agent import _parallel_resource_key

    urls = ["https://a.example/0", "https://a.example/1",
            "https://a.example/2", "https://b.example/3"]
    calls = [_call(i, "web_read", {"url": url}) for i, url in enumerate(urls)]
    initial = threading.Barrier(3, timeout=5)
    other_host = threading.Event()
    lock = threading.Lock()
    active = {}
    peak = {}
    completed = []

    def execute(_name, arguments):
        url = arguments["url"]
        i = int(url.rsplit("/", 1)[1])
        key = _parallel_resource_key("web_read", arguments)
        with lock:
            active[key] = active.get(key, 0) + 1
            peak[key] = max(peak.get(key, 0), active[key])
        try:
            if i in (0, 1, 3):
                initial.wait()
            if i in (0, 1):
                assert other_host.wait(5)
            with lock:
                completed.append(i)
            if i == 3:
                other_host.set()
            return {"i": i}
        finally:
            with lock:
                active[key] -= 1

    evidence = _run(
        monkeypatch, calls, execute,
        max_parallel_tools=3,
        parallel_safe=lambda name, _args: name == "web_read",
        parallel_key=_parallel_resource_key,
        max_parallel_per_key=2,
    )
    assert peak == {"read:a.example": 2, "read:b.example": 1}
    assert completed.index(3) < completed.index(2)
    assert [row["result"] for row in evidence] == [{"i": i} for i in range(4)]


def test_parallel_resource_key_and_host_limit(monkeypatch):
    from src.tools.web_agent import _parallel_host_limit, _parallel_resource_key

    assert _parallel_resource_key("web_read", {"url": "https://EXAMPLE.org.:443/a"}) == "read:example.org"
    assert _parallel_resource_key("web_read", {"url": "http://example.org/b"}) == "read:example.org"
    assert _parallel_resource_key("web_read", {"url": "https://[bad"}) == "read:unknown"
    assert _parallel_resource_key("web_search", {"query": "q"}) == "search"
    assert _parallel_resource_key("research_tasks", {}) == ""
    monkeypatch.delenv("WEB_TOOL_MAX_PARALLEL_PER_HOST", raising=False)
    assert _parallel_host_limit() == 4
    monkeypatch.setenv("WEB_TOOL_MAX_PARALLEL_PER_HOST", "99")
    assert _parallel_host_limit() == 8
    monkeypatch.setenv("WEB_TOOL_MAX_PARALLEL_PER_HOST", "0")
    assert _parallel_host_limit() == 1


def test_progress_checkpoint_saves_fast_peer_before_slow_peer_finishes(monkeypatch):
    calls = [_call(i, "web_read", {"i": i}) for i in range(2)]
    started = threading.Barrier(2, timeout=5)
    checkpointed = threading.Event()
    progress, rounds = [], []
    coordinator = threading.get_ident()

    def execute(_name, arguments):
        started.wait()
        if arguments["i"] == 0:
            assert checkpointed.wait(5), "slow peer blocked the partial checkpoint"
        return {"i": arguments["i"]}

    def checkpoint(rows):
        assert threading.get_ident() == coordinator
        progress.append(rows)
        assert [row["result"]["i"] for row in rows] == [1]
        checkpointed.set()

    evidence = _run(
        monkeypatch, calls, execute,
        max_parallel_tools=2,
        parallel_safe=lambda *args: True,
        on_tool_progress=checkpoint,
        on_round=rounds.append,
    )
    assert len(progress) == 1
    assert [row["result"] for row in evidence] == [{"i": 0}, {"i": 1}]
    assert rounds == [evidence]


def test_partial_checkpoint_error_does_not_discard_tool_results(monkeypatch):
    calls = [_call(i, "web_read", {"i": i}) for i in range(2)]
    started = threading.Barrier(2, timeout=5)
    released = threading.Event()
    stop, rounds = {}, []

    def execute(_name, arguments):
        started.wait()
        if arguments["i"] == 0:
            assert released.wait(5)
        return {"i": arguments["i"]}

    def checkpoint(rows):
        released.set()
        raise OSError("checkpoint fixture failure")

    evidence = _run(
        monkeypatch, calls, execute,
        max_parallel_tools=2,
        parallel_safe=lambda *args: True,
        on_tool_progress=checkpoint,
        on_round=rounds.append,
        stop_state=stop,
    )
    assert stop["checkpoint_error"] == "OSError: checkpoint fixture failure"
    assert stop["reason"] == "completed"
    assert [row["result"] for row in evidence] == [{"i": 0}, {"i": 1}]
    assert rounds == [evidence]
