"""Shared harness for the autonomous research executor tests.

The executor only needs a small surface from ``research_service`` and from
``run_loop``; every suite used to re-declare it. This module is the one place
that describes the scenario, so a test declares only what it changes.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from src.tools.persistent_web_agent import PersistentWebToolAgent


class FakeService:
    """Records what the executor asked the durable layer to do."""

    def __init__(
        self,
        run: Any | None = None,
        *,
        cancel: bool = False,
        operation_id: str = "op-auto",
        latest: Any | None = None,
    ) -> None:
        self.run = run or SimpleNamespace(
            id="run-auto",
            version=1,
            research_context={"run_kind": "autonomous_research"},
        )
        self.cancel = cancel
        self.operation_id = operation_id
        self.latest = latest
        self.created: list[tuple[str, dict]] = []
        self.traces: list[tuple[str, dict]] = []
        self.begun: list[str] = []
        self.cancelled: list[tuple[str, str]] = []
        self.executed: list[str] = []

    def create(self, query: str, **kwargs):
        self.created.append((query, kwargs))
        return self.run

    def get(self, run_id: str):
        if run_id != self.run.id:
            raise ValueError(f"unknown run {run_id}")
        return self.run

    def begin_tool_trace(self, run_id: str) -> str:
        self.begun.append(run_id)
        return self.operation_id

    def record_tool_trace(self, run_id: str, **kwargs) -> None:
        self.traces.append((run_id, kwargs))

    def tool_trace_cancel_requested(self, *_args) -> bool:
        return self.cancel

    def latest_owned_by_turn(self, _turn_id: str, *, observed=None):
        return self.latest

    def finish_tool_trace_cancel(self, run_id: str, operation_id: str):
        self.cancelled.append((run_id, operation_id))
        return self.run

    def execute(self, run_id: str):
        self.executed.append(run_id)
        return SimpleNamespace(
            id=run_id,
            research_context={"deep": {}},
            query_attempts=[],
        )


class FakeRunLoop:
    """Captures the loop contract and returns the calls the test prepared."""

    def __init__(self, calls: list[dict] | None = None) -> None:
        self.calls = calls or []
        self.kwargs: list[dict] = []
        self.messages: list[list[dict]] = []

    def __call__(self, messages, **kwargs):
        self.messages.append(messages)
        self.kwargs.append(kwargs)
        return list(self.calls)


def autonomous_agent(run_loop, service=None) -> PersistentWebToolAgent:
    return PersistentWebToolAgent(
        gateway=SimpleNamespace(),
        research_service=service or FakeService(),
        run_loop=run_loop,
    )
