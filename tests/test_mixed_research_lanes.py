"""Offline mixed-resource admission; no provider or media process is contacted."""
from threading import Barrier, Event, Lock
import time

from src.llm_client import _dispatch_prepared_tools
from src.tools.persistent_web_agent import PersistentWebToolAgent
from src.tools.research_budget import AutonomousBudget, AutonomousToolBudget
from src.web.tool_gateway import GeneralWebGateway
from tests.support.autonomous import FakeRunLoop, FakeService


def _agent(monkeypatch, strategy="research"):
    monkeypatch.setenv("WEB_AUTONOMOUS_MIXED_READS", "1")
    monkeypatch.setenv("WEB_AUTONOMOUS_PARALLEL_SEARCH", "1")
    monkeypatch.setattr("src.web.tool_gateway._browse_read_available", lambda: True)
    return PersistentWebToolAgent(
        gateway=GeneralWebGateway(search_strategy=strategy),
        research_service=FakeService(), run_loop=FakeRunLoop(),
    )


def _entry(name, **arguments):
    return {"name": name, "arguments": arguments, "result": None}


def _dispatch(agent, entries, execute, *, cancel=None, stop=None, limit=16):
    return _dispatch_prepared_tools(
        entries, execute_tool=execute, max_parallel=limit,
        parallel_safe=agent._autonomous_parallel_safe,
        parallel_key=agent._autonomous_parallel_key,
        max_parallel_per_key=4,
        parallel_key_limits={"search": 8, "media": 1, "browser": 1},
        should_cancel=cancel,
        mark_stop=stop or (lambda reason: None),
    )


def test_lane_classification_preserves_unknown_and_state_barriers(monkeypatch):
    agent = _agent(monkeypatch)
    key = agent._autonomous_parallel_key
    url = "https://example.org/article"
    assert key("web_read", {"url": url}) == "read:example.org"
    assert key("web_read", {"url": url, "mode": "browse"}) == "browser"
    assert key("web_read", {"url": url, "include_discussion": True}) == "browser"
    assert key("web_read", {"url": url, "mode": "video"}) == "media"
    assert key("web_read", {"url": "https://example.org/podcast.mp3"}) == "media"
    assert key("web_read", {"url": url, "mode": "audio"}) == "media"
    assert key("video_frames", {}) == "media"
    assert key("web_search", {"query": "x"}) == "search"
    for name in ("research_visual_note", "video_inspect_local", "research_catalog",
                 "research_coverage", "research_tasks", "github_snapshot"):
        assert not agent._autonomous_parallel_safe(name, {})
    for mode in ("comments", "unknown"):
        assert not agent._autonomous_parallel_safe("web_read", {"url": url, "mode": mode})
    assert _agent(monkeypatch, "browser_first")._autonomous_parallel_key(
        "web_read", {"url": url}
    ) == "browser"
    monkeypatch.setenv("WEB_AUTONOMOUS_MIXED_READS", "0")
    assert not agent._autonomous_parallel_safe("video_frames", {})
    assert not agent._autonomous_parallel_safe("web_read", {"url": url, "mode": "browse"})
    monkeypatch.setenv("WEB_AUTONOMOUS_PARALLEL_SEARCH", "0")
    assert not agent._autonomous_parallel_safe("web_search", {"query": "x"})


def test_media_browser_http_search_overlap_without_crossing_state_barrier(monkeypatch):
    agent = _agent(monkeypatch)
    entries = [
        _entry("web_read", url="https://example.org/video", mode="video", index=0),
        _entry("video_frames", index=1),
        _entry("web_read", url="https://example.org/a", mode="browse", index=2),
        _entry("web_read", url="https://example.org/b", mode="browse", index=3),
        _entry("web_read", url="https://example.org/c", index=4),
        _entry("web_search", query="evidence", index=5),
        _entry("research_catalog", index=6),
        _entry("web_read", url="https://example.org/d", index=7),
    ]
    first = Barrier(4, timeout=5)
    lock = Lock()
    active = set()
    completed = set()
    peak = [0]

    def execute(name, args):
        i = args["index"]
        key = agent._autonomous_parallel_key(name, args)
        with lock:
            assert key not in active
            if i == 6:
                assert completed == set(range(6))
            if i == 7:
                assert 6 in completed
            active.add(key)
            peak[0] = max(peak[0], len(active))
        try:
            if i in {0, 2, 4, 5}:
                first.wait()
            if i == 0:
                raise RuntimeError("media fixture failure")
            return {"index": i}
        finally:
            with lock:
                active.remove(key)
                completed.add(i)

    assert not _dispatch(agent, entries, execute, limit=4)
    assert peak == [4]
    assert entries[0]["result"]["error"] == "RuntimeError: media fixture failure"
    assert [entry["result"]["index"] for entry in entries[1:]] == list(range(1, 8))
    assert completed == set(range(8))


def test_mixed_read_quota_counts_media_browser_and_http_together(monkeypatch):
    agent = _agent(monkeypatch)
    entries = [
        _entry("web_read", url="https://example.org/v", mode="video"),
        _entry("web_read", url="https://example.org/b", mode="browse"),
        _entry("web_read", url="https://other.example/a", mode="http"),
    ]
    gate = AutonomousToolBudget(
        lambda name, args: {"ok": True, "url": args["url"], "content": "body " * 100},
        AutonomousBudget(10, 2, 2, 10, 10, 60), time.monotonic() + 60,
    )
    assert not _dispatch(agent, entries, gate)
    assert sum(row["result"].get("ok") is True for row in entries) == 2
    assert sum(row["result"].get("reason") == "read_quota" for row in entries) == 1
    assert gate.snapshot()["reads"] == 2


def test_cancel_mixed_group_stops_refill_and_drains_started_lanes(monkeypatch):
    agent = _agent(monkeypatch)
    entries = [
        _entry("web_read", url="https://example.org/v", mode="video", index=0),
        _entry("web_read", url="https://example.org/b", mode="browse", index=1),
        _entry("web_read", url="https://example.org/w", mode="video", index=2),
        _entry("web_read", url="https://example.org/a", index=3),
    ]
    both = Barrier(2, timeout=5)
    cancelled, release = Event(), Event()
    reasons = []

    def execute(name, args):
        i = args["index"]
        assert i < 2
        both.wait()
        if i == 0:
            assert release.wait(5)
        else:
            cancelled.set()
        return {"index": i}

    def should_cancel():
        if cancelled.is_set():
            release.set()
            return True
        return False

    assert _dispatch(agent, entries, execute, cancel=should_cancel, stop=reasons.append, limit=2)
    assert reasons == ["cancelled"]
    assert [entry["result"] for entry in entries] == [{"index": 0}, {"index": 1}, None, None]
