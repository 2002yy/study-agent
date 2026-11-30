"""Live progress comes from the autonomous trace, not from legacy deep steps."""

from __future__ import annotations

from types import SimpleNamespace

from src.api.routes.chat_routes import _research_progress


def _call(name: str, **kwargs) -> dict:
    arguments = kwargs.pop("arguments", {})
    result = kwargs.pop("result", {})
    return {"name": name, "arguments": arguments, "result": result, **kwargs}


def _run(context: dict, *, status: str = "running") -> SimpleNamespace:
    return SimpleNamespace(
        id="web_lookup_live",
        status=status,
        stage="searching",
        provider_status="",
        stop_reason="",
        error="",
        version=3,
        query_attempts=[],
        selected_sources=[],
        rejected_sources=[],
        research_context=context,
    )


def test_autonomous_trace_drives_stage_counts_and_findings():
    context = {
        "tool_trace": {
            "calls": [
                _call("web_search", arguments={"query": "gpu crowd"}, result={"ok": True}),
                _call(
                    "web_read",
                    arguments={"url": "https://example.test/a"},
                    result={
                        "ok": True,
                        "url": "https://example.test/a",
                        "title": "Grid notes",
                        "content": "cell size limits neighbour work",
                        "read_id": "R01",
                    },
                ),
                _call(
                    "web_read",
                    arguments={"url": "https://example.test/b"},
                    result={"ok": False, "url": "https://example.test/b", "error": "http_403"},
                ),
            ]
        }
    }

    progress = _research_progress(_run(context))

    assert progress["stage"] == "reading"
    assert progress["query_attempt_count"] == 1
    assert progress["read_count"] == 1
    assert progress["notes_count"] == 1
    assert progress["selected_source_count"] == 1
    assert progress["last_step_text"].startswith("搜索：") or progress["last_step_text"].startswith("已阅读：")
    assert progress["findings"][0]["url"] == "https://example.test/a"
    assert progress["findings"][0]["id"] == "R01"
    assert progress["reading_gaps"] == ["http_403"]


def test_search_only_run_reports_the_searching_stage():
    context = {
        "tool_trace": {
            "calls": [
                _call("web_search", arguments={"query": "gpu crowd"}, result={"ok": True}),
            ]
        }
    }

    progress = _research_progress(_run(context))

    assert progress["stage"] == "searching"
    assert progress["read_count"] == 0
    assert progress["findings"] == []


def test_legacy_deep_steps_are_still_reported_when_present():
    context = {
        "deep": {
            "round_index": 2,
            "notes": [{"url": "https://example.test/a"}],
            "steps": [{"kind": "read", "text": "已阅读：旧引擎"}],
        }
    }

    progress = _research_progress(_run(context))

    assert progress["round"] == 2
    assert progress["last_step_text"] == "已阅读：旧引擎"
    assert progress["notes_count"] == 1
