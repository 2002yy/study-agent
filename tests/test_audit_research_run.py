"""The run audit counts what the export actually recorded, without a network."""

from __future__ import annotations

from tools.audit_research_run import (
    SHORT_READ_CHARS,
    audit_export,
    render_markdown,
)

EXPORT = {
    "run": {
        "id": "run-1",
        "status": "completed",
        "stop_reason": "sources_partially_read",
        "run_kind": "autonomous_research",
        "research_mode": "deep",
    },
    "research_seconds": 12.5,
    "trace_calls": [
        {
            "name": "web_search",
            "arguments": {"query": "q1", "site_key": "github"},
            "result": {"status": "ok", "results": []},
        },
        {
            "name": "web_search",
            "arguments": {"query": "q2"},
            "result": {"status": "ok", "results": []},
        },
        {
            "name": "web_read",
            "arguments": {"url": "https://docs.example/a"},
            "result": {"ok": True, "url": "https://docs.example/a", "content": "x" * 900},
        },
        {
            "name": "web_read",
            "arguments": {"url": "https://docs.example/b"},
            "result": {
                "ok": True,
                "url": "https://docs.example/b",
                "content": "short",
                "answer_eligible": False,
            },
        },
        {
            "name": "web_read",
            "arguments": {"url": "https://docs.example/c"},
            "result": {"ok": False, "url": "https://docs.example/c", "error": "http_403"},
        },
    ],
    "selected_sources": [
        {"read": {"status": "read", "ok": True}},
        {"read": {"status": "failed", "ok": False}},
    ],
    "rejected_sources": [{"url": "https://docs.example/rejected"}],
    "warnings": [
        "deep source read failed (https://docs.example/c): http_403",
        "deep source read failed (https://docs.example/d): pdf_unreadable",
    ],
    "usage": {"calls": 3, "total_tokens": 1000, "cost_cny_upper": 0.1},
    "plan": [{"status": "done"}, {"status": "pending"}],
}


def test_audit_counts_searches_reads_evidence_and_gaps():
    report = audit_export(EXPORT)

    assert report["run"]["id"] == "run-1"
    assert report["run"]["research_seconds"] == 12.5
    assert report["searches"]["count"] == 2
    assert report["searches"]["site_key_count"] == 1
    assert report["searches"]["queries"] == ["q1", "q2"]
    assert report["reads"]["attempts"] == 3
    assert report["reads"]["ok"] == 2
    assert report["reads"]["failed"] == 1
    assert report["reads"]["ineligible"] == 1
    assert report["reads"]["short"] == 1
    assert report["reads"]["body_chars"] == 905
    assert report["reads"]["distinct_urls"] == 3
    assert report["reads"]["hosts"] == {"docs.example": 3}
    assert report["sources"]["selected"] == 2
    assert report["sources"]["read_status"] == {"read": 1, "failed": 1}
    assert report["sources"]["read_ok"] == 1
    assert report["sources"]["read_failed"] == 1
    assert report["sources"]["rejected"] == 1
    assert report["warnings"]["count"] == 2
    assert report["warnings"]["reasons"] == {"http_403": 1, "pdf_unreadable": 1}
    assert report["usage"] == {"calls": 3, "total_tokens": 1000, "cost_cny_upper": 0.1}
    assert report["plan"] == {"tasks": 2, "open_tasks": 1}


def test_an_empty_body_is_not_counted_as_a_short_one():
    export = {
        "run": {},
        "trace_calls": [
            {
                "name": "web_read",
                "arguments": {"url": "https://docs.example/empty"},
                "result": {"ok": True, "url": "https://docs.example/empty", "content": ""},
            }
        ],
    }

    report = audit_export(export)

    assert report["reads"]["empty"] == 1
    assert report["reads"]["short"] == 0
    assert report["reads"]["failed"] == 0


def test_a_missing_export_still_renders_a_report():
    report = audit_export({})

    assert report["searches"]["count"] == 0
    assert report["reads"]["attempts"] == 0
    assert report["warnings"]["count"] == 0
    assert report["usage"]["calls"] == 0

    markdown = render_markdown(report)

    assert "# Research run audit" in markdown
    assert f"short (<{SHORT_READ_CHARS})" in markdown


def test_markdown_reports_the_same_numbers():
    markdown = render_markdown(audit_export(EXPORT))

    assert "2 searches, 1 with site_key" in markdown
    assert "attempts: 3 (ok 2, failed 1)" in markdown
    assert "http_403: 1" in markdown
    assert "¥0.1000" in markdown
    assert "selected read ok/failed: 1/1" in markdown
    assert "tasks: 2; open: 1" in markdown
