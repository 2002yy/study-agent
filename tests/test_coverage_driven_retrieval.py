from __future__ import annotations

from typing import Any

from src.web.research_recovery import recover_public_research, recovery_summary
from src.web.tool_evidence import evidence_tool_calls

ORIGINAL = "SQLite WAL concurrent writes and backup limits"
PLAN = [
    {"rq_id": "rq-writes", "query": "SQLite WAL concurrent write limits",
     "question": "concurrent write limits"},
    {"rq_id": "rq-backup", "query": "SQLite WAL backup restore",
     "question": "backup and restore procedure"},
]
WAL_BODY = (
    "SQLite WAL writes can proceed while readers hold snapshots. "
    "Use the backup API to restore a copy."
)
INDEX_BODY = "SQLite documentation index: lists every page on the site."
WRITES_BODY = "SQLite WAL concurrent writes are serialized by the single write lock; limits apply per database."


def row(url: str, title: str = "") -> dict[str, str]:
    return {"title": title or url.rsplit("/", 1)[-1], "url": url, "snippet": "candidate"}


class ScriptedGateway:
    """Search answers keyed by the exact query the recovery loop sends."""

    def __init__(self, answers: dict[str, list[dict[str, str]]], bodies: dict[str, Any]):
        self.answers = answers
        self.bodies = bodies
        self.queries: list[str] = []
        self.reads: list[str] = []

    def search_exact(self, query: str, *, max_results: int) -> dict[str, Any]:
        self.queries.append(query)
        rows = self.answers.get(query, [])
        if isinstance(rows, Exception):
            raise rows
        return {"status": "ok" if rows else "empty", "results": rows}

    def read(self, url: str, *, max_chars: int, timeout: float) -> dict[str, Any]:
        self.reads.append(url)
        body = self.bodies.get(url, "")
        if isinstance(body, Exception):
            raise body
        return {"ok": True, "url": url, "content": body}


def run(gateway: ScriptedGateway):
    return recover_public_research(gateway, ORIGINAL, query_plan=PLAN)


def test_a_covered_planned_question_does_not_get_its_own_search_again():
    gateway = ScriptedGateway(
        {
            "SQLite WAL concurrent write limits": [row("https://sqlite.org/wal.html")],
            "site:sqlite.org Sqlite WAL concurrent": [row("https://sqlite.org/docs.html")],
            "concurrent write limits": [row("https://sqlite.org/wal.html")],
        },
        {
            "https://sqlite.org/wal.html": WAL_BODY,
            "https://sqlite.org/docs.html": INDEX_BODY,
        },
    )

    calls = run(gateway)
    summary = recovery_summary(calls)

    # The second planned question (backup) was already addressed by the first
    # page, so its slot went to the question that was still missing.
    assert gateway.queries[2] == "concurrent write limits"
    assert [step["reason"] for step in summary["gap_steps"]] == ["uncovered_facet"]
    assert summary["gap_steps"][0]["facet_id"] == "rq-writes"


def test_an_uncovered_planned_question_gets_the_spare_search_slot():
    gateway = ScriptedGateway(
        {
            "SQLite WAL concurrent write limits": [row("https://sqlite.org/wal.html")],
            "site:sqlite.org Sqlite WAL concurrent": [row("https://sqlite.org/docs.html")],
            "SQLite WAL backup restore": [row("https://sqlite.org/wal.html")],
            "backup and restore procedure": [row("https://sqlite.org/backup.html")],
        },
        {
            "https://sqlite.org/wal.html": WRITES_BODY,
            "https://sqlite.org/docs.html": INDEX_BODY,
            "https://sqlite.org/backup.html": "SQLite WAL backup and restore procedure and limits for a live database.",
        },
    )

    calls = run(gateway)
    summary = recovery_summary(calls)

    assert len(gateway.queries) == 4
    assert gateway.queries[3] == "backup and restore procedure"
    assert summary["gap_steps"][-1]["reason"] == "uncovered_facet"
    assert summary["gap_steps"][-1]["facet_id"] == "rq-backup"
    # The gap search found the missing page, so the report now shows the once
    # uncovered question as covered by the body it found.
    assert summary["facet_coverage"]["missing_official_source"] is False
    assert summary["facet_coverage"]["uncovered_facets"] == []
    assert "https://sqlite.org/backup.html" in gateway.reads
    assert any(call["arguments"]["url"] == "https://sqlite.org/backup.html"
               for call in evidence_tool_calls(calls))


def test_coverage_satisfied_stops_before_the_remaining_searches(monkeypatch):
    monkeypatch.setenv("WEB_RESEARCH_COVERAGE_STOP", "on")
    gateway = ScriptedGateway(
        {"SQLite WAL concurrent write limits": [row("https://sqlite.org/wal.html", "SQLite WAL concurrent write limits")]},
        {"https://sqlite.org/wal.html": "SQLite WAL concurrent write limits apply. The backup API can restore a copy."},
    )

    calls = recover_public_research(gateway, ORIGINAL, query_plan=PLAN)
    summary = recovery_summary(calls)

    assert len(gateway.queries) == 1
    assert summary["coverage_stop"] is True
    assert summary["facet_coverage"]["complete"] is True


def test_early_completion_is_opt_in(monkeypatch):
    """Without the switch the run keeps its old, bounded phase count."""

    monkeypatch.delenv("WEB_RESEARCH_COVERAGE_STOP", raising=False)
    gateway = ScriptedGateway(
        {"SQLite WAL concurrent write limits": [row("https://sqlite.org/wal.html", "SQLite WAL concurrent write limits")]},
        {"https://sqlite.org/wal.html": "SQLite WAL concurrent write limits apply. The backup API can restore a copy."},
    )

    calls = recover_public_research(gateway, ORIGINAL, query_plan=PLAN)
    summary = recovery_summary(calls)

    assert len(gateway.queries) > 1
    assert summary["coverage_stop"] is False
    assert summary["facet_coverage"]["complete"] is True


def test_a_missing_community_thread_is_searched_before_the_facet(monkeypatch):
    monkeypatch.delenv("WEB_RESEARCH_COVERAGE_STOP", raising=False)
    question = "Notion vs Obsidian long term notes recommendation"
    plan = [
        {"rq_id": "rq-notes", "query": "Notion Obsidian long term notes"},
        {"rq_id": "rq-experience", "query": "Notion Obsidian real user experience"},
    ]
    gateway = ScriptedGateway(
        {
            "Notion Obsidian long term notes": [row("https://www.notion.so/product")],
            "site:notion.so Notion": [row("https://www.notion.so/product")],
            "Notion vs Obsidian long term notes recommendation site:reddit.com": [
                row("https://www.reddit.com/r/Notion/comments/x/y", "Notion vs Obsidian long term notes recommendation")
            ],
        },
        {
            "https://www.notion.so/product": "Notion and Obsidian long term notes: the vendor claims a good real user experience.",
            "https://www.reddit.com/r/Notion/comments/x/y": "Notion vs Obsidian long term notes recommendation: my real user experience favors offline files.",
        },
    )

    calls = recover_public_research(
        gateway,
        question,
        query_plan=plan,
    )
    summary = recovery_summary(calls)

    assert summary["gap_steps"][0]["reason"] == "missing_community_source"
    assert summary["gap_steps"][0]["host"] == "reddit.com"
    assert any("site:reddit.com" in query for query in gateway.queries)
    assert any(call["arguments"]["url"] == "https://www.reddit.com/r/Notion/comments/x/y"
               for call in evidence_tool_calls(calls))


def test_chinese_community_gap_uses_browser_and_only_read_body_becomes_evidence(monkeypatch):
    monkeypatch.delenv("WEB_RESEARCH_COVERAGE_STOP", raising=False)
    question = "Notion 和 Obsidian 对比，哪个更适合长期笔记？求真实使用体验"
    plan = [
        {"rq_id": "rq-notes", "query": "Notion Obsidian long term notes"},
        {"rq_id": "rq-experience", "query": "Notion Obsidian real user experience"},
    ]
    thread_url = "https://www.v2ex.com/t/123456"

    class CommunityGateway(ScriptedGateway):
        def __init__(self):
            super().__init__(
                {"Notion Obsidian long term notes": [row("https://www.notion.so/product")]},
                {"https://www.notion.so/product": "Notion 和 Obsidian 对比：长期笔记的功能介绍，真实使用体验。 Notion Obsidian long term notes; real user experience.",
                 thread_url: "Notion 和 Obsidian 对比：真实使用体验表明长期笔记更适合本地保存，迁移成本和离线功能有差异。"},
            )
            self.browser_calls = []

        def search_community_site(self, query, *, host, max_results):
            self.browser_calls.append((query, host))
            return {
                "status": "ok", "reason": "results_found",
                "results": [row(thread_url, "Notion Obsidian 长期笔记真实用户体验")],
                "provider_outcomes": [{"provider": "community_browser", "status": "ok"}],
            }

    gateway = CommunityGateway()
    calls = recover_public_research(
        gateway, question, query_plan=plan
    )
    summary = recovery_summary(calls)

    assert summary["gap_steps"][0]["reason"] == "missing_community_source"
    assert gateway.browser_calls and gateway.browser_calls[0][1] == "v2ex.com"
    assert thread_url in gateway.reads
    assert any(call["arguments"]["url"] == thread_url for call in evidence_tool_calls(calls))
    assert all(call["name"] != "web_read" or call["arguments"]["url"] in gateway.reads
               for call in calls)


def test_failed_community_browser_falls_back_to_original_search_with_diagnostics(monkeypatch):
    monkeypatch.delenv("WEB_RESEARCH_COVERAGE_STOP", raising=False)
    question = "Notion vs Obsidian long term notes recommendation"
    plan = [
        {"rq_id": "rq-notes", "query": "Notion Obsidian long term notes"},
        {"rq_id": "rq-experience", "query": "Notion Obsidian real user experience"},
    ]
    thread_url = "https://www.reddit.com/r/Notion/comments/1/abc"

    class BlockedGateway(ScriptedGateway):
        def search_community_site(self, query, *, host, max_results):
            return {
                "status": "unavailable", "reason": "provider_error", "results": [],
                "provider_outcomes": [{"provider": "community_browser", "status": "failed",
                                       "reason": "login_required"}],
                "site_outcomes": [{"site": "reddit", "status": "browse:login_required"}],
            }

    gateway = BlockedGateway(
        {
            "Notion Obsidian long term notes": [row("https://www.notion.so/product")],
            "Notion vs Obsidian long term notes recommendation site:reddit.com": [row(thread_url)],
        },
        {
            "https://www.notion.so/product": "Notion and Obsidian long term notes: the vendor claims a good real user experience.",
            thread_url: "Notion vs Obsidian long term notes recommendation: my real user experience favors offline files.",
        },
    )
    calls = recover_public_research(
        gateway, question, query_plan=plan
    )
    gap_search = next(
        call for call in calls
        if call["name"] == "web_search"
        and call["arguments"].get("gap_reason") == "missing_community_source"
    )
    result = gap_search["result"]
    assert result["status"] == "ok"
    assert result["community_browser"] == {
        "status": "unavailable", "reason": "provider_error", "host": "reddit.com"
    }
    assert result["provider_outcomes"][0]["status"] == "failed"
    assert "Notion vs Obsidian long term notes recommendation site:reddit.com" in gateway.queries
    assert thread_url in gateway.reads
    assert any(call["arguments"]["url"] == thread_url for call in evidence_tool_calls(calls))


def test_an_irrelevant_homepage_does_not_count_as_facet_coverage():
    gateway = ScriptedGateway(
        {
            "SQLite WAL concurrent write limits": [row("https://example.org/")],
            "site:sqlite.org Sqlite WAL concurrent": [row("https://sqlite.org/docs.html")],
            "backup and restore procedure": [row("https://sqlite.org/backup.html")],
        },
        {
            "https://example.org/": "Welcome to our video app. Home blog pricing.",
            "https://sqlite.org/docs.html": INDEX_BODY,
            "https://sqlite.org/backup.html": "SQLite WAL backup and restore procedure and limits for a live database.",
        },
    )

    calls = run(gateway)
    summary = recovery_summary(calls)

    uncovered = summary["facet_coverage"]["uncovered_facets"]
    assert "rq-writes" in uncovered
    assert "https://example.org/" not in [
        call["arguments"]["url"] for call in evidence_tool_calls(calls)
    ]
    assert summary["gap_steps"][-1]["facet_id"] in {"rq-writes", "rq-backup"}


def test_a_search_outage_on_the_first_step_still_produces_a_gap_plan():
    gateway = ScriptedGateway(
        {
            "SQLite WAL concurrent write limits": TimeoutError("provider_outage"),
            "site:sqlite.org Sqlite WAL concurrent": [row("https://sqlite.org/wal.html")],
        },
        {"https://sqlite.org/wal.html": WRITES_BODY},
    )

    calls = run(gateway)
    summary = recovery_summary(calls)

    assert summary["provider_failures"] >= 1
    assert summary["facet_coverage"] is not None
    assert summary["facet_coverage"]["uncovered_facets"]
    assert summary["gap_steps"]


def test_an_identical_planned_query_is_not_searched_twice():
    plan = [
        {"rq_id": "rq-a", "query": "SQLite WAL concurrent write limits"},
        {"rq_id": "rq-b", "query": "SQLite WAL concurrent write limits"},
    ]
    gateway = ScriptedGateway(
        {
            "SQLite WAL concurrent write limits": [row("https://sqlite.org/wal.html")],
            "site:sqlite.org Sqlite WAL concurrent": [row("https://sqlite.org/docs.html")],
        },
        {
            "https://sqlite.org/wal.html": WRITES_BODY,
            "https://sqlite.org/docs.html": INDEX_BODY,
        },
    )

    calls = recover_public_research(
        gateway,
        ORIGINAL,
        query_plan=plan,
    )
    summary = recovery_summary(calls)

    assert gateway.queries.count("SQLite WAL concurrent write limits") == 1
    assert summary["duplicate_queries_skipped"] == 1


def test_a_failing_gap_search_keeps_the_earlier_evidence():
    gateway = ScriptedGateway(
        {
            "SQLite WAL concurrent write limits": [row("https://sqlite.org/wal.html")],
            "site:sqlite.org Sqlite WAL concurrent": [row("https://sqlite.org/docs.html")],
            "SQLite WAL backup restore": [],
            "backup and restore procedure": TimeoutError("provider_timeout"),
        },
        {
            "https://sqlite.org/wal.html": WRITES_BODY,
            "https://sqlite.org/docs.html": INDEX_BODY,
        },
    )

    calls = run(gateway)
    summary = recovery_summary(calls)

    assert summary["provider_failures"] >= 1
    assert summary["facet_coverage"]["uncovered_facets"] == ["rq-backup"]
    assert gateway.queries[-1] == "backup and restore procedure"
    urls = [call["arguments"]["url"] for call in evidence_tool_calls(calls)]
    assert "https://sqlite.org/wal.html" in urls
