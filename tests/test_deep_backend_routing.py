"""New deep research defaults to the autonomous path; legacy stays resumable."""

from __future__ import annotations

from types import SimpleNamespace


from src.tools.persistent_web_agent import (
    DEEP_RESEARCH_PREFIX,
    PersistentWebToolAgent,
    WebToolTrace,
)
from tests.test_autonomous_research import FakeRunLoop


class _Service:
    def __init__(self, kinds: dict[str, str] | None = None) -> None:
        self.kinds = kinds or {}

    def get(self, run_id: str):
        kind = self.kinds.get(run_id)
        if kind is None:
            raise KeyError(run_id)
        return SimpleNamespace(
            id=run_id,
            query="q",
            research_context={"run_kind": kind},
            stop_reason="",
        )

    def latest_owned_by_turn(self, _turn_id: str):
        return None

    def begin_tool_trace(self, _run_id: str) -> str:
        return "op-test"


def _agent(service: _Service, *, run_loop=None, calls: list[str] | None = None):
    agent = PersistentWebToolAgent(
        gateway=SimpleNamespace(),
        research_service=service,
        run_loop=run_loop if run_loop is not None else FakeRunLoop(),
    )

    def autonomous(*_args, **_kwargs):
        (calls if calls is not None else []).append("autonomous")
        return WebToolTrace(query="q", run_id="run-auto")

    def legacy(*_args, **_kwargs):
        (calls if calls is not None else []).append("legacy")
        return WebToolTrace(query="q", run_id="run-deep")

    agent._resolve_autonomous = autonomous  # type: ignore[method-assign]
    agent._resolve_deep_research = legacy  # type: ignore[method-assign]
    return agent


def test_new_deep_request_defaults_to_autonomous(monkeypatch):
    monkeypatch.delenv("WEB_DEEP_BACKEND", raising=False)
    monkeypatch.delenv("WEB_AUTONOMOUS_DEEP_ENABLED", raising=False)
    calls: list[str] = []

    _agent(_Service(), calls=calls).resolve(
        f"{DEEP_RESEARCH_PREFIX}百万单位战争模拟器如何实现", research_intent=True
    )

    assert calls == ["autonomous"]


def test_legacy_backend_is_an_explicit_rollback(monkeypatch):
    monkeypatch.setenv("WEB_DEEP_BACKEND", "legacy")
    calls: list[str] = []

    _agent(_Service(), calls=calls).resolve(
        f"{DEEP_RESEARCH_PREFIX}问题", research_intent=True
    )

    assert calls == ["legacy"]


def test_resuming_a_legacy_run_stays_on_legacy(monkeypatch):
    monkeypatch.delenv("WEB_DEEP_BACKEND", raising=False)
    calls: list[str] = []

    _agent(
        _Service({"run-deep": "deep_research"}), calls=calls
    ).resolve(
        f"{DEEP_RESEARCH_PREFIX}问题",
        research_intent=True,
        resume_trace={"run_id": "run-deep"},
        resume_requested=True,
    )

    assert calls == ["legacy"]


def test_resuming_an_autonomous_run_stays_autonomous(monkeypatch):
    monkeypatch.delenv("WEB_DEEP_BACKEND", raising=False)
    calls: list[str] = []

    _agent(
        _Service({"run-auto": "autonomous_research"}), calls=calls
    ).resolve(
        f"{DEEP_RESEARCH_PREFIX}问题",
        research_intent=True,
        resume_trace={"run_id": "run-auto"},
        resume_requested=True,
    )

    assert calls == ["autonomous"]


def test_without_a_run_loop_the_frozen_path_still_works(monkeypatch):
    monkeypatch.delenv("WEB_DEEP_BACKEND", raising=False)
    calls: list[str] = []
    agent = _agent(_Service(), calls=calls)
    agent.run_loop = None  # type: ignore[assignment]

    agent.resolve(f"{DEEP_RESEARCH_PREFIX}问题", research_intent=True)

    assert calls == ["legacy"]


def test_autonomous_deep_can_be_disabled(monkeypatch):
    monkeypatch.delenv("WEB_DEEP_BACKEND", raising=False)
    monkeypatch.setenv("WEB_AUTONOMOUS_DEEP_ENABLED", "0")
    calls: list[str] = []

    _agent(_Service(), calls=calls).resolve(
        f"{DEEP_RESEARCH_PREFIX}问题", research_intent=True
    )

    assert calls == ["legacy"]
