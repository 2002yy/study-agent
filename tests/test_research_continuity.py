from types import SimpleNamespace

from src.application.research_continuity import prior_web_trace, resume_kwargs


def test_prior_web_trace_extracts_only_a_readable_continuation():
    turn = SimpleNamespace(
        rag_snapshot={
            "web_tools": {
                "calls": [{"name": "web_read", "result": {"ok": True}}],
                "research_tasks": [
                    {"content": "finish", "status": "in_progress"}
                ],
                "stop_reason": "deadline",
            }
        }
    )

    trace = prior_web_trace(turn)

    assert trace is not None
    assert trace["stop_reason"] == "deadline"
    assert trace["research_tasks"][0]["status"] == "in_progress"
    assert len(trace["calls"]) == 1


def test_prior_web_trace_ignores_a_turn_without_reads():
    assert prior_web_trace(SimpleNamespace(rag_snapshot={})) is None
    assert prior_web_trace(
        SimpleNamespace(rag_snapshot={"web_tools": {"calls": []}})
    ) is None


def test_resume_kwargs_respects_the_resolver_signature():
    def legacy(resolve, *, query):
        return None

    def with_resume(resolve, *, query, resume_trace=None):
        return None

    trace = {"calls": [{"name": "web_read"}]}
    assert resume_kwargs(legacy, trace) == {}
    assert resume_kwargs(with_resume, trace) == {"resume_trace": trace}
    assert resume_kwargs(with_resume, None) == {}
