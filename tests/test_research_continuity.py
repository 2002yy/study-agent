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


def test_prior_web_trace_merges_a_prior_resume_layer():
    turn = SimpleNamespace(
        rag_snapshot={
            "web_tools": {
                "calls": [
                    {
                        "name": "web_read",
                        "arguments": {"url": "https://docs.example/b"},
                        "result": {"ok": True, "read_id": "R02"},
                    }
                ],
                "resume_calls": [
                    {
                        "name": "web_read",
                        "arguments": {"url": "https://docs.example/a"},
                        "result": {"ok": True, "read_id": "R01"},
                    }
                ],
                "research_tasks": [],
                "stop_reason": "deadline",
            }
        }
    )

    trace = prior_web_trace(turn)

    assert trace is not None
    assert [call["result"]["read_id"] for call in trace["calls"]] == ["R01", "R02"]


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


def test_merge_calls_keeps_every_unique_read_without_a_count_cap():
    from src.application.research_continuity import merge_calls

    calls = [
        {
            "name": "web_read",
            "arguments": {"url": f"https://docs.example/{index}"},
            "result": {"ok": True, "read_id": f"R{index:02d}"},
        }
        for index in range(1, 101)
    ]

    merged = merge_calls([], calls)

    assert len(merged) == 100
    assert merged[-1]["result"]["read_id"] == "R100"


def test_merge_calls_dedupes_by_read_id_but_not_by_depth():
    from src.application.research_continuity import merge_calls

    shallow = {
        "name": "web_read",
        "arguments": {"url": "https://docs.example/guide", "max_chars": 6000},
        "result": {"ok": True, "content": "shallow"},
    }
    deeper = {
        "name": "web_read",
        "arguments": {"url": "https://docs.example/guide", "max_chars": 20000},
        "result": {"ok": True, "content": "deeper"},
    }
    first = {
        "name": "web_read",
        "arguments": {"url": "https://docs.example/a"},
        "result": {"ok": True, "read_id": "R01"},
    }

    assert len(merge_calls([], [shallow, deeper])) == 2
    assert len(merge_calls([first], [dict(first)])) == 1


def test_prior_web_trace_carries_the_original_question():
    turn = SimpleNamespace(
        rag_snapshot={
            "web_tools": {
                "query": "the original question",
                "calls": [
                    {
                        "name": "web_read",
                        "arguments": {"url": "https://docs.example/a"},
                        "result": {"ok": True, "read_id": "R01"},
                    }
                ],
                "research_tasks": [],
                "stop_reason": "deadline",
            }
        }
    )

    trace = prior_web_trace(turn)

    assert trace is not None
    assert trace["query"] == "the original question"


def test_resume_kwargs_prefers_trace_over_flag_for_variadic_resolvers():
    def flag_only(*, resume_requested=False):
        return None

    def variadic(*, resume_requested=False, **kwargs):
        return None

    trace = {"calls": [{"name": "web_read"}]}
    assert resume_kwargs(flag_only, trace) == {"resume_requested": True}
    assert resume_kwargs(variadic, trace) == {"resume_trace": trace}


def test_merge_keeps_successful_retry_and_original_body_not_a_recall():
    from src.application.research_continuity import merge_calls

    search = {"name": "web_search", "arguments": {"query": "benchmark"}}
    failed = {**search, "result": {"status": "failed", "error": "timeout"}}
    success = {**search, "result": {"status": "ok", "results": [{"url": "https://example.org/a"}]}}
    read = {"name": "web_read", "arguments": {"url": "https://example.org/a"}}
    preview = {**read, "result": {"ok": True, "read_id": "R01", "content": "preview", "preview": True}}
    full = {**read, "result": {"ok": True, "read_id": "R01", "content": "complete body"}}
    recall = {"name": "research_recall", "arguments": {"read_id": "R01"},
              "result": {"ok": True, "read_id": "R01", "content": "recalled snippet"}}
    merged = merge_calls([failed, preview], [success, full, recall, success])
    assert len(merged) == 4
    assert merged[1]["result"]["content"] == "complete body"
    assert success in merged and recall in merged
