"""The retained bounded research-answer workers must inherit spend identity."""

from __future__ import annotations

import time

from src.application.research_deadline import bounded_model_call, bounded_stream
from src.llm_spend_guard import current_identity, spend_identity


def _identity():
    identity = current_identity()
    return identity.run_id, identity.operation_id, identity.experiment


def test_the_research_answer_thread_sees_the_callers_spend_identity():
    with spend_identity(
        run_id="run-1",
        operation_id="op-1",
        invocation="1",
        experiment="exp-1",
    ):
        assert bounded_model_call(time.monotonic() + 5.0, _identity) == (
            "run-1", "op-1", "exp-1",
        )


def test_the_research_stream_thread_keeps_spend_identity_through_close():
    seen = []

    def source():
        try:
            seen.append(_identity())
            yield "first"
            seen.append(_identity())
            yield "second"
        finally:
            seen.append(_identity())

    with spend_identity(
        run_id="run-1",
        operation_id="op-1",
        invocation="1",
        experiment="exp-1",
    ):
        assert list(bounded_stream(time.monotonic() + 5.0, source())) == [
            "first", "second",
        ]

    assert seen == [("run-1", "op-1", "exp-1")] * 3
