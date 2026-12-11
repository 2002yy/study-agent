from __future__ import annotations

import threading

import pytest

from src.application.web_lookup_service import WebLookupService
from src.application.chat_service import _tool_context
from src.infrastructure.sqlite.database import RuntimeDatabase
from src.repositories.web_lookup_repository import WebLookupRepository
from src.tools.persistent_web_agent import PersistentWebToolAgent
from src.tools.web_agent import WebToolTrace
from src.web.research_recovery import (
    STANDARD_BUDGET,
    _provider_call_seconds,
    model_targets,
    recover_public_research,
    recovery_budget,
    recovery_summary,
)
from src.web.tool_evidence import evidence_tool_calls


class _Gateway:
    def __init__(self, strategy: str) -> None:
        self.search_strategy = strategy


def test_a_site_pool_search_gets_more_than_the_single_provider_ceiling(monkeypatch):
    # One provider call is normally capped at 8s; a pool search visits several
    # sites and would always time out under that ceiling.
    monkeypatch.delenv("WEB_SITE_POOL_TOTAL_SECONDS", raising=False)
    monkeypatch.delenv("WEB_SEARCH_FALLBACK_RESERVE_SECONDS", raising=False)
    assert _provider_call_seconds(_Gateway("fallback")) == 8.0
    # The ceiling must cover the pool's whole allowance (20s + 4s reserve).
    assert _provider_call_seconds(_Gateway("browse_sites")) == 25.0

    monkeypatch.setenv("WEB_SITE_POOL_TOTAL_SECONDS", "10")
    monkeypatch.setenv("WEB_SEARCH_FALLBACK_RESERVE_SECONDS", "2")
    assert _provider_call_seconds(_Gateway("browse_sites")) == 13.0


def item(path, *, title="Claude Opus 5.5 reference"):
    return {
        "title": title,
        "url": f"https://www.anthropic.com/{path}",
        "snippet": "candidate only",
    }


class Gateway:
    def __init__(self, searches, bodies, clock=None):
        self.searches = iter(searches)
        self.bodies = bodies
        self.queries = []
        self.reads = []
        self.clock = clock

    def search_exact(self, query, *, max_results):
        self.queries.append(query)
        result = next(self.searches, [])
        if isinstance(result, Exception):
            raise result
        return (
            result
            if isinstance(result, dict)
            else {"status": "ok" if result else "empty", "results": result}
        )

    def read(self, url, *, max_chars, timeout):
        self.reads.append((url, max_chars, timeout))
        body = self.bodies[url.rsplit("/", 1)[-1]]
        if isinstance(body, Exception):
            raise body
        return (
            body
            if isinstance(body, dict)
            else {"ok": True, "url": url, "content": body}
        )


def test_first_read_timeout_recovers_with_alternate_without_replanning():
    gateway = Gateway(
        [[item("timeout"), item("release")]],
        {
            "timeout": TimeoutError("page_timeout"),
            "release": "Claude Opus 5.5 release details.",
        },
    )
    calls = recover_public_research(gateway, "opus5.5")
    assert len(gateway.queries) == 1
    assert len(gateway.reads) == 2
    assert recovery_summary(calls)["status"] == "read_backed"
    assert len(evidence_tool_calls(calls)) == 1


def test_regional_doc_mirrors_do_not_crowd_out_discovered_release_page():
    english = {
        "title": "Claude Opus 5.5",
        "url": "https://platform.claude.com/docs/en/overview",
    }
    chinese = {
        "title": "Claude Opus 5.5",
        "url": "https://platform.claude.com/docs/zh/overview",
    }
    gateway = Gateway(
        [[english, chinese, item("release")]],
        {
            "overview": {
                "ok": True,
                "url": "https://claude.com/app-unavailable-in-region",
                "content": "App unavailable in region",
            },
            "release": "Claude Opus 5.5 release documentation.",
        },
    )
    calls = recover_public_research(gateway, "opus5.5")
    assert [url for url, _, _ in gateway.reads] == [
        english["url"],
        item("release")["url"],
    ]
    assert recovery_summary(calls)["status"] == "read_backed"
    assert recovery_summary(calls)["reads"] == 2
    assert len(evidence_tool_calls(calls)) == 1
    scheduler = recovery_summary(calls)["candidate_scheduler"]
    assert scheduler["unique_canonical_docs"] == 2
    assert scheduler["unique_source_families"] == 2
    assert scheduler["host_state"]["platform.claude.com"]["cooldown"] is True


def test_homepage_and_unrelated_body_do_not_finalize_before_authority_refinement():
    gateway = Gateway(
        [[item(""), item("wrong")], [item("release")]],
        {
            "wrong": "Welcome to our video app",
            "release": "Claude Opus 5.5 release details.",
        },
    )
    calls = recover_public_research(gateway, "opus5.5")
    assert len(gateway.queries) == 2
    assert "site:anthropic.com" in gateway.queries[1]
    assert "site:platform.claude.com" in gateway.queries[1]
    assert not any(url.endswith(".com/") for url, _, _ in gateway.reads)
    assert [row["result"]["content"] for row in evidence_tool_calls(calls)] == [
        "Claude Opus 5.5 release details."
    ]
    assert "wrong" not in WebToolTrace(calls=tuple(calls)).context_block()


def test_multi_aspect_opus_golden_rejects_dictionary_and_reads_alternate_sources():
    gateway = Gateway(
        [[item("dictionary"), item("release")], [item("benchmark")]],
        {
            "dictionary": "Dictionary fixture: the meaning of retry.",
            "release": "Fixture: Claude Opus 5.5 release body.",
            "benchmark": "Fixture: Claude Opus 5.5 performance comparison body.",
        },
    )
    query = "opus5.5是什么？性能如何？对比？"
    trace = WebToolTrace(calls=tuple(recover_public_research(gateway, query)))
    data = trace.to_dict()
    assert data["recovery"]["query"] == query
    assert data["recovery"]["mode"] == "standard"
    assert data["recovery"]["reads"] == 3
    assert data["recovery"]["question_coverage"] == "not_semantically_evaluated"
    assert len(data["used_sources"]) == 2
    assert all(not row["url"].endswith("dictionary") for row in data["used_sources"])
    assert "Dictionary fixture" not in trace.context_block()
    assert gateway.queries[0] == query
    assert gateway.queries[1] == "Claude opus 5.5 official"


def test_model_query_rewrite_keeps_both_comparison_subjects():
    gateway = Gateway([[], [], [], []], {})
    query = "opus5.5对比Gemini3.1性能如何？"
    calls = recover_public_research(gateway, query)
    assert recovery_summary(calls)["query"] == query
    assert "opus 5.5" in gateway.queries[1]
    assert "Gemini 3.1" in gateway.queries[1]
    assert "性能如何" not in gateway.queries[1]


def test_short_chinese_topic_does_not_adopt_a_one_character_dictionary_entry():
    gateway = Gateway(
        [[item("dictionary", title="赵的意思")], [item("person", title="赵翠")]],
        {
            "dictionary": "赵：dictionary fixture for a surname.",
            "person": "赵翠：fixture entry containing the complete requested name.",
        },
    )
    trace = WebToolTrace(calls=tuple(recover_public_research(gateway, "赵翠")))
    assert len(gateway.reads) == 2
    assert [row["url"] for row in trace.to_dict()["used_sources"]] == [item("person")["url"]]
    assert "dictionary fixture" not in trace.context_block()
    rejected = next(call for call in trace.calls if call["name"] == "web_read")
    assert rejected["result"]["adequacy_reason"] == "literal_topic_absent"


def test_standard_budget_has_recovery_headroom_and_reads_candidates():
    searches = [[item("a"), item("b")], [item("c")], [item("d")], [item("e")]]
    bodies = {key: f"Unrelated unique body {key}" for key in "abcde"}
    gateway = Gateway(searches, bodies)
    calls = recover_public_research(gateway, "比较opus5.5和GPT6.1")
    final = recovery_summary(calls)
    assert final["mode"] == "standard"
    assert final["reads"] == 5
    assert final["recovery_reads"] == 0
    assert final["limits"]["reads"] == STANDARD_BUDGET.max_reads == 20
    assert final["authority_queries"] == 2
    assert final["query_rewrites"] == 2
    assert final["status"] == "budget_exhausted"
    assert evidence_tool_calls(calls) == []
    assert all(limit == 6000 for _, limit, _ in gateway.reads)


def test_comparison_does_not_stop_after_only_one_model_is_read():
    searches = [
        [item("one"), item("two")],
        [item("three", title="GPT 6.1 documentation")],
    ]
    gateway = Gateway(
        searches,
        {
            "one": "Opus 5.5 feature A",
            "two": "Opus 5.5 feature B",
            "three": "GPT 6.1 feature C",
        },
    )
    calls = recover_public_research(gateway, "比较Opus5.5与GPT6.1")
    final = recovery_summary(calls)
    assert final["reads"] == 3
    assert final["target_coverage"] == {"covered": 2, "required": 2}
    assert final["question_coverage"] == "not_semantically_evaluated"


def test_repeat_candidates_stop_as_bounded_saturation_not_nonexistence():
    gateway = Gateway([[item("old")], [item("old")]], {"old": "Claude Opus 4.5"})
    calls = recover_public_research(gateway, "opus5.5")
    assert len(gateway.reads) == 1
    assert recovery_summary(calls)["status"] == "candidate_exhausted"
    assert recovery_summary(calls)["stop_reason"] == "CANDIDATE_EXHAUSTED"
    assert evidence_tool_calls(calls) == []
    assert "已尝试读取" in WebToolTrace(calls=tuple(calls)).to_dict()["error"]


def test_character_budget_includes_rejected_bodies_and_enforces_last_read_limit():
    gateway = Gateway(
        [[item("a"), item("b")], [item("c")], [item("d")], [item("e")]],
        {key: key * 9000 for key in "abcde"},
    )
    calls = recover_public_research(gateway, "比较opus5.5", budget=STANDARD_BUDGET)
    assert recovery_summary(calls)["used_chars"] == 30000
    assert recovery_summary(calls)["status"] == "budget_exhausted"
    assert len(gateway.reads) == 5
    assert all(
        len(row["result"].get("content", "")) <= row["arguments"]["max_chars"]
        for row in calls
        if row["name"] == "web_read"
    )


def test_provider_failures_are_not_misreported_as_evidence_saturation():
    gateway = Gateway(
        [TimeoutError("search_timeout"), TimeoutError("search_timeout")], {}
    )
    calls = recover_public_research(gateway, "opus5.5")
    assert recovery_summary(calls)["status"] == "provider_exhausted"
    assert recovery_summary(calls)["stop_reason"] == "PROVIDER_EXHAUSTED"


def test_disabled_providers_are_a_hard_failure_without_retry():
    gateway = Gateway(
        [{"status": "unavailable", "reason": "no_search_provider_enabled"}], {}
    )
    calls = recover_public_research(gateway, "opus5.5")
    assert len(gateway.queries) == 1
    assert recovery_summary(calls)["status"] == "hard_tool_failure"


def test_deadline_preserves_finalization_reserve_and_rejects_late_search_body():
    clock = [0.0]

    class DelayedGateway(Gateway):
        def search_exact(self, query, **kwargs):
            result = super().search_exact(query, **kwargs)
            clock[0] = STANDARD_BUDGET.hard_seconds - 1
            return result

    gateway = DelayedGateway([[item("late")]], {})
    calls = recover_public_research(
        gateway, "比较opus5.5", budget=STANDARD_BUDGET, monotonic=lambda: clock[0]
    )
    assert recovery_summary(calls)["reason"] == "finalization_reserve_preserved"
    assert recovery_summary(calls)["stop_reason"] == "DEADLINE_EXHAUSTED"
    assert gateway.reads == []
    assert evidence_tool_calls(calls) == []


def test_cancel_during_blocked_network_returns_without_late_trace_mutation():
    entered, release, finished = threading.Event(), threading.Event(), threading.Event()

    class BlockedGateway:
        def search_exact(self, *_args, **_kwargs):
            entered.set()
            release.wait(timeout=2)
            finished.set()
            return {"status": "ok", "results": [item("late")]}

    try:
        calls = recover_public_research(
            BlockedGateway(), "opus5.5", should_cancel=entered.is_set
        )
        snapshot = repr(calls)
        assert recovery_summary(calls)["status"] == "cancelled"
    finally:
        release.set()
    assert finished.wait(timeout=2)
    assert repr(calls) == snapshot
    assert evidence_tool_calls(calls) == []


@pytest.mark.parametrize(
    "query,mode",
    [
        ("opus5.5", "lookup"),
        ("研究opus5.5", "lookup"),
        ("比较opus5.5和GPT6.1", "standard"),
    ],
)
def test_mode_follows_complexity_not_research_word(query, mode):
    assert recovery_budget(query).mode == mode
    assert model_targets(query)[0] == ("opus", "5.5")


def test_plan_with_several_questions_gets_the_standard_window():
    plan = [
        {"rq_id": "rq-sqlite", "query": "SQLite WAL concurrent writes"},
        {"rq_id": "rq-postgres", "query": "PostgreSQL concurrent writes"},
    ]
    # The wording alone is a lookup; the plan proves two unanswered questions.
    assert recovery_budget("继续用 WAL 还是迁移").mode == "lookup"
    assert recovery_budget("继续用 WAL 还是迁移", plan).mode == "standard"
    assert recovery_budget("继续用 WAL 还是迁移", plan[:1]).mode == "lookup"


def test_multi_facet_plan_searches_every_planned_question():
    gateway = Gateway(
        [[item("wal", title="SQLite WAL")], [item("pg", title="PostgreSQL MVCC")]],
        {
            "wal": "SQLite WAL allows one writer at a time.",
            "pg": "PostgreSQL uses MVCC for concurrent writers.",
        },
    )
    plan = [
        {"rq_id": "rq-sqlite", "query": "SQLite WAL concurrent writes"},
        {"rq_id": "rq-postgres", "query": "PostgreSQL concurrent writes"},
    ]
    calls = recover_public_research(
        gateway, "继续用 SQLite 还是迁移到 PostgreSQL", query_plan=plan
    )
    assert "PostgreSQL concurrent writes" in gateway.queries
    assert recovery_summary(calls)["limits"]["queries"] == STANDARD_BUDGET.max_queries


def test_multi_facet_reads_each_new_question_before_spending_budget_on_extra_pages(monkeypatch):
    """A second WAL article must not exhaust the source budget before backup.

    This is a deterministic q9-shaped fixture, not a replay of the paid run.
    The old first-phase cap (2) + inherited candidate backlog could consume
    24k chars on WAL/PRAGMA/MVCC before reaching the backup query.
    """

    monkeypatch.delenv("WEB_RESEARCH_COVERAGE_STOP", raising=False)

    def doc(path, title):
        return {"title": title, "url": f"https://sqlite.org/{path}", "snippet": title}

    gateway = Gateway(
        [
            [doc("wal.html", "SQLite WAL concurrent writes"),
             doc("wal-index.html", "SQLite WAL index")],
            [doc("pragma.html", "SQLite WAL PRAGMA reference")],
            [{"title": "PostgreSQL MVCC concurrent writers",
              "url": "https://postgresql.org/docs/current/mvcc.html",
              "snippet": "PostgreSQL MVCC concurrent writers"}],
            [doc("backup.html", "SQLite online backup API")],
        ],
        {
            # These are synthetic comparison articles, with the common
            # topic named explicitly so the live lexical evidence gate applies.
            "wal.html": "比较 SQLite WAL 与 PostgreSQL，并核实并发写入及备份。 " + "SQLite WAL permits one writer. " * 250,
            "wal-index.html": "SQLite WAL index " * 400,
            "pragma.html": "比较 SQLite WAL 与 PostgreSQL，并核实并发写入及备份。 " + "SQLite WAL PRAGMA reference. " * 250,
            "mvcc.html": "比较 SQLite WAL 与 PostgreSQL，并核实并发写入及备份。 " + "PostgreSQL MVCC concurrent writers. " * 200,
            "backup.html": "比较 SQLite WAL 与 PostgreSQL，并核实并发写入及备份。 " + "SQLite online backup API. " * 300,
        },
    )
    plan = [
        {"rq_id": "rq-wal", "query": "SQLite WAL concurrent writes"},
        {"rq_id": "rq-pg", "query": "PostgreSQL MVCC concurrent writers"},
        {"rq_id": "rq-backup", "query": "SQLite online backup API"},
    ]
    calls = recover_public_research(
        gateway,
        "比较 SQLite WAL 与 PostgreSQL，并核实并发写入及备份",
        query_plan=plan,
    )
    evidence_urls = {call["arguments"]["url"] for call in evidence_tool_calls(calls)}
    assert "https://sqlite.org/wal.html" in evidence_urls
    assert "https://postgresql.org/docs/current/mvcc.html" in evidence_urls
    assert "https://sqlite.org/backup.html" in evidence_urls
    read_urls = [url for url, _, _ in gateway.reads]
    assert "https://sqlite.org/wal.html" in read_urls
    assert "https://postgresql.org/docs/current/mvcc.html" in read_urls
    assert "https://sqlite.org/backup.html" in read_urls
    backup_index = read_urls.index("https://sqlite.org/backup.html")
    # An extra WAL page is still useful if space remains, but it must not
    # steal the 6k source-text allowance from the new backup question.
    if "https://sqlite.org/wal-index.html" in read_urls:
        assert backup_index < read_urls.index("https://sqlite.org/wal-index.html")
    assert gateway.reads[backup_index][1] == STANDARD_BUDGET.max_source_chars
    assert len(gateway.queries) == 4
    assert recovery_summary(calls)["limits"]["reads"] == 20


def test_success_does_not_use_reserved_reads_or_all_query_budget():
    gateway = Gateway([[item("release")]], {"release": "Claude Opus 5.5 details."})
    calls = recover_public_research(gateway, "opus5.5")
    assert recovery_summary(calls)["recovery_reads"] == 0
    assert recovery_summary(calls)["searches"] == 1


def test_discovery_binding_and_legacy_github_evidence_remain_fail_closed():
    calls = [
        {
            "name": "web_read",
            "arguments": {"url": "https://www.anthropic.com/missing"},
            "result": {
                "ok": True,
                "url": "https://www.anthropic.com/missing",
                "content": "Opus 5.5",
            },
        }
    ]
    assert evidence_tool_calls(calls) == []
    github = {
        "name": "github_pr",
        "arguments": {},
        "result": {"ok": True, "url": "https://github.com/a/b/pull/1"},
    }
    assert evidence_tool_calls([github]) == [github]


def test_recovery_diagnostics_and_evidence_survive_real_repository_restore(
    tmp_path, monkeypatch
):
    # This asserts the non-autonomous recovery chain; the autonomous engine has
    # its own coverage.
    monkeypatch.setenv("WEB_AUTONOMOUS_RESEARCH", "0")
    monkeypatch.setenv("WEB_DEEP_RESEARCH_ENABLED", "0")
    gateway = Gateway(
        [[item("wrong")], [item("release")]],
        {"wrong": "unrelated body", "release": "Claude Opus 5.5 release details"},
    )
    repository = WebLookupRepository(RuntimeDatabase(tmp_path / "recovery.db"))
    service = WebLookupService(repository, gateway)
    trace = PersistentWebToolAgent(
        gateway=gateway,
        research_service=service,
        run_loop=lambda *_a, **_k: pytest.fail("model planner must not run"),
    ).resolve(
        "请联网研究：opus5.5",
        research_intent=True,
        owner_thread_id="thread",
        owner_turn_id="turn",
    )
    restored = service.get(trace.run_id)
    assert (
        restored.research_context["tool_trace"]["recovery"]
        == trace.to_dict()["recovery"]
    )
    assert len(restored.selected_sources) == 1
    assert restored.selected_sources[0]["item"]["url"].endswith("/release")
    assert "unrelated body" not in restored.source_block
    assert trace.used is True


def test_opus_real_trajectory_is_replayed_through_agent_and_durable_runs(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("WEB_AUTONOMOUS_RESEARCH", "0")
    monkeypatch.setenv("WEB_DEEP_RESEARCH_ENABLED", "0")
    gateway = Gateway(
        [[item("")], [item("release")]] * 5,
        {"release": "Claude Opus 5.5 release documentation."},
    )
    service = WebLookupService(
        WebLookupRepository(RuntimeDatabase(tmp_path / "golden.db")), gateway
    )
    agent = PersistentWebToolAgent(
        gateway=gateway,
        research_service=service,
        run_loop=lambda *_a, **_k: pytest.fail("unnecessary model planner"),
    )
    history = []
    sequence = [
        "请联网研究：opus5.5",
        "是最新的a÷模型。你联网没有找到内容吗？不太可能吧",
        "claude啊？你不知道吗？",
        "？意思刚刚你没有搜？",
        "快去",
    ]
    for index, text in enumerate(sequence):
        trace = agent.resolve(
            text,
            conversation_context=_tool_context(history),
            research_intent=index == 0,
            owner_thread_id="golden",
            owner_turn_id=f"t{index}",
        )
        assert trace.used
        assert "opus5.5" in gateway.queries[-2].casefold()
        assert "site:anthropic.com" in gateway.queries[-1]
        assert (
            service.get(trace.run_id)
            .selected_sources[0]["item"]["url"]
            .endswith("/release")
        )
        assert trace.to_dict()["recovery"]["mode"] == "lookup"
        history.extend(
            [
                {"role": "user", "content": text},
                {
                    "role": "assistant",
                    "content": "Unable to confirm; should I search again?",
                },
            ]
        )
    assert all(query != "快去" and "快手" not in query for query in gateway.queries)

def test_a_mixed_language_question_gets_a_scoped_documentation_query():
    from src.web.research_recovery import ascii_topics, documentation_domains

    question = (
        "我有一个单用户聊天应用，FastAPI 后端，SQLite，4 个 worker，"
        "同时跑后台索引，应该继续用 SQLite WAL 还是迁移 PostgreSQL？"
    )
    assert documentation_domains(question) == ("sqlite.org", "postgresql.org")
    topics = ascii_topics(question)
    # The Chinese sentence must not be sent to an English documentation scope.
    assert topics == "FastAPI SQLite worker WAL PostgreSQL"
    assert not any("\u4e00" <= char <= "\u9fff" for char in topics)


def test_documentation_domains_ignore_unrelated_words():
    from src.web.research_recovery import documentation_domains

    assert documentation_domains("今天天气怎么样") == ()
    assert documentation_domains("sqlite3 命令行") == ()
    assert documentation_domains("SQLite 的 WAL 文档") == ("sqlite.org",)


def test_user_supplied_url_is_read_before_search_results():
    gateway = Gateway([[]], {"episode.mp3": "the episode transcript"})
    calls = recover_public_research(
        gateway, "读一下 https://example.com/episode.mp3 讲了什么"
    )

    assert gateway.reads
    assert gateway.reads[0][0] == "https://example.com/episode.mp3"
    summary = recovery_summary(calls)
    assert summary["reads"] == 1
    user_calls = [call for call in calls if call["name"] == "user_supplied_sources"]
    assert user_calls
    assert "user_supplied" in user_calls[0]["result"]["reason"]
    assert not any(call["name"] == "web_search" and "episode.mp3" in call["arguments"]["query"]
                   for call in calls)


def test_user_supplied_urls_are_bounded_public_and_deduplicated():
    from src.web.research_recovery import _user_supplied_urls

    urls = _user_supplied_urls(
        "看 https://example.com/a.mp3，还有 https://example.com/a.mp3、"
        "http://127.0.0.1/x.pdf https://b.example/b.pdf "
        "https://c.example/c.pdf https://d.example/d.pdf"
    )

    assert urls == (
        "https://example.com/a.mp3",
        "https://b.example/b.pdf",
        "https://c.example/c.pdf",
    )


def test_a_user_supplied_media_url_gets_a_media_read_budget():
    gateway = Gateway([[]], {"episode.mp3": "the episode transcript"})
    recover_public_research(
        gateway, "读一下 https://example.com/episode.mp3 讲了什么"
    )

    assert gateway.reads
    assert gateway.reads[0][2] > 8


def test_a_user_supplied_pdf_url_gets_a_pdf_read_budget():
    gateway = Gateway([[]], {"paper.pdf": "the paper text"})
    recover_public_research(
        gateway, "总结 https://example.com/paper.pdf 的结论"
    )

    assert gateway.reads
    assert gateway.reads[0][2] > 8


def test_a_typed_media_or_pdf_url_escalates_the_research_window():
    from src.web.research_recovery import LOOKUP_BUDGET

    assert recovery_budget("读 https://x.example/a.mp3") == STANDARD_BUDGET
    assert recovery_budget("读 https://x.example/a.pdf") == STANDARD_BUDGET
    assert recovery_budget("读 https://x.example/a.html") == LOOKUP_BUDGET


@pytest.mark.parametrize("mode,expected", [
    ("lookup", ["initial", "authoritative_domain"]),
    ("standard", ["initial", "query_rewrite", "authoritative_domain", "page_type_refinement"]),
])
def test_initial_plan_preserves_default_phase_order(mode, expected):
    from src.web.research_recovery import (
        LOOKUP_BUDGET, STANDARD_BUDGET, _build_initial_search_plan,
    )

    budget = LOOKUP_BUDGET if mode == "lookup" else STANDARD_BUDGET
    result = _build_initial_search_plan("SQLite backup", None, budget, multi_facet=False)
    assert [phase.kind for phase in result.phases] == expected
    assert [phase.cap for phase in result.phases] == [2] + [1] * (len(expected) - 1)
    assert not result.scoped and not result.allowed_sites


@pytest.mark.parametrize("second_site,allowed", [
    ("bilibili", ("miyoushe", "bilibili")),
    ("miyoushe", ("miyoushe",)),
    ("", ()),
])
def test_initial_plan_preserves_explicit_source_scope(second_site, allowed):
    from src.web.research_recovery import _build_initial_search_plan

    rows = [
        {"rq_id": "one", "query": "original first query", "site_key": "miyoushe"},
        {"rq_id": "two", "query": "original second query", "site_key": second_site},
    ]
    result = _build_initial_search_plan("topic", rows, STANDARD_BUDGET, multi_facet=True)
    assert result.scoped and result.allowed_sites == allowed
    assert [(p.kind, p.query, p.cap, p.facet_id, p.site_key) for p in result.phases] == [
        ("semantic_query", row["query"], 1, row["rq_id"], row["site_key"])
        for row in rows
    ]
    assert result.query_plan == rows


def test_initial_unscoped_plan_preserves_caller_rows_and_authority_order():
    from src.web.research_recovery import _build_initial_search_plan

    rows = [
        {"rq_id": "one", "query": "SQLite WAL"},
        {"rq_id": "two", "query": "SQLite backup"},
    ]
    original = [dict(row) for row in rows]
    result = _build_initial_search_plan("SQLite WAL backup", rows, STANDARD_BUDGET, multi_facet=True)
    assert rows == original
    assert result.query_plan is not rows
    assert [phase.kind for phase in result.phases] == [
        "semantic_query", "authoritative_domain", "semantic_query",
    ]
    assert [phase.cap for phase in result.phases] == [1, 1, 1]
    assert [phase.facet_id for phase in result.phases] == ["one", "", "two"]


@pytest.mark.parametrize("cancelled,now,expected", [
    (True, 10.0, "RecoveryCancelled"),
    (False, 10.0, "RecoveryDeadline"),
])
def test_bounded_call_refuses_before_worker_submission(monkeypatch, cancelled, now, expected):
    import src.web.research_recovery as recovery

    def unexpected_pool(**kwargs):
        pytest.fail("inactive run must not create a worker")

    monkeypatch.setattr(recovery, "ThreadPoolExecutor", unexpected_pool)
    boundary = recovery._BoundedRecoveryCalls(
        gateway=object(), should_cancel=lambda: cancelled,
        monotonic=lambda: now, deadline=10.0,
    )
    with pytest.raises(getattr(recovery, expected)):
        boundary.invoke(lambda: None)


@pytest.mark.parametrize("worker_error", [False, True])
def test_bounded_call_cleans_up_and_preserves_worker_result(monkeypatch, worker_error):
    import src.web.research_recovery as recovery

    events = []

    class Future:
        def result(self, *, timeout):
            events.append(("result", timeout))
            if worker_error:
                raise TimeoutError("worker timeout")
            return "body"

        def done(self):
            return True

        def cancel(self):
            events.append("cancel")

    class Pool:
        def __init__(self, **kwargs):
            assert kwargs["max_workers"] == 1

        def submit(self, fn):
            events.append("submit")
            return Future()

        def shutdown(self, **kwargs):
            events.append(("shutdown", kwargs))

    monkeypatch.setattr(recovery, "ThreadPoolExecutor", Pool)
    boundary = recovery._BoundedRecoveryCalls(
        gateway=object(), should_cancel=lambda: False,
        monotonic=lambda: 0.0, deadline=1.0,
    )
    if worker_error:
        with pytest.raises(TimeoutError, match="worker timeout"):
            boundary.invoke(lambda: None, cap_seconds=0.05)
    else:
        assert boundary.invoke(lambda: None, cap_seconds=0.05) == "body"
    assert events == [
        "submit", ("result", 0.05), "cancel",
        ("shutdown", {"wait": False, "cancel_futures": True}),
    ]


@pytest.mark.parametrize("available", [False, True])
def test_recovery_search_explicit_site_never_falls_back(available):
    from src.web.research_recovery import _Phase, _dispatch_recovery_search

    calls = []

    class Gateway:
        def search_exact(self, *args, **kwargs):
            pytest.fail("explicit site must not widen to broad search")

    gateway = Gateway()
    expected = {"status": "ok", "results": [{"url": "https://example.org"}]}
    if available:
        def search_site(query, *, site_key, max_results):
            calls.append((query, site_key, max_results))
            return expected
        gateway.search_site = search_site

    result = _dispatch_recovery_search(
        _Phase("semantic_query", "topic", 1, site_key="miyoushe"),
        gateway=gateway, invoke=lambda fn, **kwargs: fn(),
    )
    if available:
        assert result is expected
        assert calls == [("topic", "miyoushe", 5)]
    else:
        assert result == {"status": "unavailable", "reason": "site_search_unavailable", "results": []}
        assert calls == []


@pytest.mark.parametrize("community_status", ["ok", "login_required", "timeout"])
def test_recovery_community_search_keeps_fallback_provenance(community_status):
    from src.web.research_recovery import _Phase, _dispatch_recovery_search

    calls, caps = [], []
    community_rows = [{"url": "https://community.example.org/topic"}]
    broad_rows = [{"url": "https://example.org/result"}]

    class Gateway:
        def search_community_site(self, query, *, host, max_results):
            calls.append(("community", query, host, max_results))
            if community_status == "timeout":
                raise TimeoutError("timed out")
            return {
                "status": "ok" if community_status == "ok" else "unavailable",
                "reason": community_status,
                "results": community_rows if community_status == "ok" else [],
                "providers_attempted": ["community_browser"],
                "provider_outcomes": [{"provider": "community_browser", "status": community_status}],
            }

        def search_exact(self, query, *, max_results):
            calls.append(("broad", query, max_results))
            return {"status": "ok", "results": broad_rows,
                    "providers_attempted": ["broad"],
                    "provider_outcomes": [{"provider": "broad", "status": "ok"}]}

    def invoke(fn, *, cap_seconds=None):
        caps.append(cap_seconds)
        return fn()

    result = _dispatch_recovery_search(
        _Phase("semantic_query", "topic", 1, gap_reason="missing_community_source",
               gap_host="community.example.org"),
        gateway=Gateway(), invoke=invoke,
    )
    assert calls[0] == ("community", "topic", "community.example.org", 5)
    if community_status == "ok":
        assert calls == [calls[0]]
        assert caps == [12.0]
        assert result["results"] == community_rows
    else:
        assert calls[1:] == [("broad", "topic", 5)]
        assert caps == [12.0, None]
        assert result["results"] == broad_rows
        assert result["community_browser"]["reason"] == community_status
        assert result["providers_attempted"] == ["community_browser", "broad"]
        assert [row["provider"] for row in result["provider_outcomes"]] == [
            "community_browser", "broad",
        ]


@pytest.mark.parametrize("exception_name", ["RecoveryCancelled", "RecoveryDeadline"])
def test_recovery_community_search_does_not_fallback_after_run_stops(exception_name):
    import src.web.research_recovery as recovery

    error = getattr(recovery, exception_name)

    class Gateway:
        def search_community_site(self, *args, **kwargs):
            raise error("stop")

        def search_exact(self, *args, **kwargs):
            pytest.fail("cancelled or expired run must not fallback")

    with pytest.raises(error):
        recovery._dispatch_recovery_search(
            recovery._Phase("semantic_query", "topic", 1,
                            gap_reason="missing_community_source", gap_host="example.org"),
            gateway=Gateway(), invoke=lambda fn, **kwargs: fn(),
        )


@pytest.mark.parametrize("phase,expected", [
    ("user_supplied", (0, 0, 0)),
    ("official_resolver", (1, 0, 0)),
    ("initial", (1, 0, 0)),
    ("semantic_query", (1, 0, 0)),
    ("authoritative_domain", (1, 1, 0)),
    ("query_rewrite", (1, 0, 1)),
    ("page_type_refinement", (1, 1, 1)),
    ("gap_fill", (1, 0, 1)),
])
def test_recovery_phase_accounting_preserves_logical_search_units(phase, expected):
    from src.web.research_recovery import _RecoveryCounters

    counters = _RecoveryCounters()
    counters.record_search_phase(phase)
    assert (counters.searches, counters.authority_queries, counters.rewrites) == expected
    assert counters.reads == counters.used_chars == counters.recovery_reads == 0
    assert counters.provider_failures == counters.duplicate_queries_skipped == 0


def test_recovery_counter_projection_is_detached_and_run_local():
    from src.web.research_recovery import _RecoveryCounters

    first, second = _RecoveryCounters(), _RecoveryCounters()
    first.record_search_phase("page_type_refinement")
    first.reads = 2
    first.used_chars = 4000
    first.recovery_reads = 1
    snapshot = first.activity_fields()
    assert snapshot == {
        "searches": 1, "reads": 2, "used_chars": 4000, "recovery_reads": 1,
        "query_rewrites": 1, "authority_queries": 1,
    }
    first.record_search_phase("gap_fill")
    first.reads += 1
    first.provider_failures += 1
    first.duplicate_queries_skipped += 1
    assert snapshot["searches"] == 1 and snapshot["reads"] == 2
    assert first.activity_fields()["searches"] == 2
    assert all(value == 0 for value in second.activity_fields().values())
    assert second.provider_failures == second.duplicate_queries_skipped == 0


def test_recovery_journal_terminal_checkpoint_does_not_rewrite_history():
    from src.web.recovery_candidates import CandidateScheduler
    from src.web.research_recovery import _RecoveryCounters, _RecoveryJournal

    counters = _RecoveryCounters()
    journal = _RecoveryJournal(
        "topic", STANDARD_BUDGET, 0.0, lambda: 2.0, counters, CandidateScheduler(),
    )
    eligible = "https://example.org/eligible"
    dispatched = "https://example.org/dispatched"
    journal.disposition(eligible, "eligible")
    journal.disposition(dispatched, "dispatched")
    journal.reject(dispatched, "already_attempted_url")
    journal.checkpoint("needs_more_research", "initial", covered=0, required=1, coverage=None)
    earlier = journal.calls[-1]["result"]
    counters.reads += 1
    journal.checkpoint("budget_exhausted", "read_cap", covered=0, required=1, coverage=None)
    terminal = journal.calls[-1]["result"]
    assert earlier["candidate_dispositions"] == [
        {"candidate_id": eligible, "state": "eligible", "reason": ""},
        {"candidate_id": dispatched, "state": "dispatched", "reason": ""},
    ]
    assert terminal["candidate_dispositions"] == [
        {"candidate_id": eligible, "state": "run_blocked", "reason": "read_cap"},
        {"candidate_id": dispatched, "state": "dispatched", "reason": ""},
    ]
    assert earlier["reads"] == 0 and terminal["reads"] == 1
    assert terminal["stop_reason"] == "BUDGET_EXHAUSTED"
    assert terminal["elapsed_seconds"] == 2.0
    assert journal.calls[0]["name"] == "research_candidate"


def test_recovery_journal_gap_rows_and_runs_are_independent():
    from src.web.recovery_candidates import CandidateScheduler
    from src.web.research_recovery import _RecoveryCounters, _RecoveryJournal

    def make():
        return _RecoveryJournal(
            "topic", STANDARD_BUDGET, 0.0, lambda: 0.0,
            _RecoveryCounters(), CandidateScheduler(),
        )

    first, second = make(), make()
    first.gap_steps.append({"query": "old"})
    first.checkpoint("needs_more_research", "initial", covered=0, required=0, coverage=None)
    first.gap_steps[0]["query"] = "new"
    assert first.calls[-1]["result"]["gap_steps"] == [{"query": "old"}]
    assert second.calls == [] and second.dispositions == {} and second.gap_steps == []


@pytest.mark.parametrize("payload,limit,field,expected,truncated", [
    ({"content": "中文abc"}, 3, "content", "中文a", True),
    ({"readme": "abcdef"}, 3, "readme", "abc", True),
    ({"content": "", "readme": "abc"}, 3, "readme", "abc", False),
    ({"content": 42, "readme": "abc"}, 3, "content", "", False),
    ({"ok": False, "content": "partial"}, 3, "content", "par", True),
    ({"content": "abc", "truncated": True}, 3, "content", "abc", True),
    ({}, 3, "readme", "", False),
])
def test_recovery_body_normalization_charges_retained_text(
    payload, limit, field, expected, truncated,
):
    import hashlib

    from src.web.research_recovery import _RecoveryCounters, _normalize_recovery_body

    original = dict(payload)
    counters = _RecoveryCounters(used_chars=7)
    body, content, digest = _normalize_recovery_body(
        payload, limit=limit, counters=counters, read_started_at="start",
    )
    assert payload == original
    assert body is not payload
    assert content == body[field] == expected
    assert counters.used_chars == 7 + len(expected)
    assert bool(body.get("truncated")) is truncated
    assert digest == body["content_sha256"] == hashlib.sha256(expected.encode("utf-8")).hexdigest()
    assert body["read_started_at"] == "start" and body["read_completed_at"]
    assert "answer_eligible" not in body


@pytest.mark.parametrize("proof", [{}, {"content_sha256": "invalid-original-proof"}])
def test_recovery_body_normalization_never_forges_official_proof(proof):
    import hashlib

    from src.web.research_recovery import _RecoveryCounters, _normalize_recovery_body

    counters = _RecoveryCounters()
    payload = {"method": "official_metadata_http_v2", "content": "abcdef", **proof}
    body, content, digest = _normalize_recovery_body(
        payload, limit=3, counters=counters, read_started_at="start",
    )
    assert content == "abc" and body["truncated"] is True
    assert counters.used_chars == 3
    assert digest == hashlib.sha256(b"abc").hexdigest()
    assert ("content_sha256" in body) == ("content_sha256" in proof)
    assert body.get("content_sha256") == proof.get("content_sha256")


@pytest.mark.parametrize("method,version,marker,topic,seen,directness,prior,expected,duplicate", [
    ("official_metadata_http_v2", "0.1", "absent", "missing", True, None, None,
     "requested_official_version_mismatch", False),
    ("plain", "", "absent", "missing", True, None, None,
     "requested_model_version_absent", False),
    ("plain", "", "body", "missing", True, None, None, "literal_topic_absent", False),
    ("plain", "", "body", "", True, None, None, "duplicate_body", True),
    ("plain", "", "", "", True, None, None, "duplicate_body", True),
    ("plain", "", "", "", False, "unrelated", None, "unrelated_body", False),
    ("plain", "", "", "", False, "direct_title", None, None, False),
    ("plain", "", "", "", False, "contextual", False, None, False),
])
def test_recovery_body_refusal_precedence(
    monkeypatch, method, version, marker, topic, seen, directness, prior, expected, duplicate,
):
    import re

    import src.web.research_recovery as recovery
    from src.web.research.official_resolver import OfficialPlan

    def assess(*args, **kwargs):
        assert directness is not None, "higher-priority refusal must short-circuit assessment"
        return ([{"assessment": {"directness": directness}}], [])

    monkeypatch.setattr(recovery, "assess_sources", assess)
    body = {"method": method, "source_version": version}
    if prior is not None:
        body["answer_eligible"] = prior
    history = {"digest"} if seen else set()
    matches, actual_duplicate = recovery._assess_recovery_body(
        body, content="body", digest="digest", url="https://example.org/page",
        phase="initial", query="body", plan=OfficialPlan("python", "3.14", ()),
        markers=[re.compile(marker)] if marker else [], literal_topic=topic,
        body_digests=history,
    )
    assert matches == ({0} if marker == "body" else set())
    assert actual_duplicate is duplicate
    assert history == ({"digest"} if seen else set())
    assert body.get("adequacy_reason") == expected
    assert body.get("answer_eligible") is (False if expected else prior)


def test_recovery_verified_official_matches_all_targets_without_granting_evidence(monkeypatch):
    import re

    from src.web.research import official_resolver
    from src.web.research_recovery import _assess_recovery_body

    calls = []
    for name, result in [
        ("verified_python_identity", True),
        ("verified_opus_identity", False),
        ("verified_release_identity", False),
    ]:
        def verify(*args, _name=name, _result=result):
            calls.append(_name)
            return _result
        monkeypatch.setattr(official_resolver, name, verify)

    body = {"method": "official_metadata_http_v2", "source_version": "old",
            "answer_eligible": False}
    matches, duplicate = _assess_recovery_body(
        body, content="body", digest="digest", url="https://example.org/page",
        phase="official_resolver", query="topic",
        plan=official_resolver.OfficialPlan("python", "3.14", ()),
        markers=[re.compile("missing"), re.compile("other")],
        literal_topic="", body_digests=set(),
    )
    assert calls == ["verified_python_identity", "verified_opus_identity",
                     "verified_release_identity"]
    assert matches == {0, 1} and not duplicate
    assert body["answer_eligible"] is False and "adequacy_reason" not in body


@pytest.mark.parametrize("failure", ["RecoveryCancelled", "RecoveryDeadline"])
def test_admitted_read_interruption_records_attempt_before_terminal(failure):
    import src.web.research_recovery as recovery

    url = "https://example.org/typed"
    gateway = Gateway([], {"typed": getattr(recovery, failure)("stop")})
    calls = recover_public_research(gateway, "read " + url)
    reads = [call for call in calls if call["name"] == "web_read"]
    assert len(reads) == 1
    assert reads[0]["arguments"]["url"] == url
    assert reads[0]["result"]["error_code"] == "read_interrupted"
    assert reads[0]["result"]["read_started_at"] and reads[0]["result"]["read_completed_at"]
    summary = recovery_summary(calls)
    assert summary["reads"] == 1 and summary["used_chars"] == 0
    assert summary["searches"] == 0 and summary["provider_failures"] == 0
    assert summary["status"] == ("cancelled" if failure == "RecoveryCancelled" else "deadline_exhausted")
    assert summary["candidate_dispositions"][-1]["state"] == "dispatched"
    assert evidence_tool_calls(calls) == []


@pytest.mark.parametrize("case", ["provider_failure", "scope_refused", "accepted"])
def test_admitted_reader_preserves_scope_accounting_and_caller_publication(monkeypatch, case):
    import src.web.research_recovery as recovery

    url = "https://example.org/page"
    payload = (TimeoutError("read timeout") if case == "provider_failure"
               else {"ok": True, "url": url, "content": "body evidence"})
    gateway = Gateway([], {"page": payload})
    counters = recovery._RecoveryCounters(reads=1)
    scheduler = recovery.CandidateScheduler()
    scheduler.begin(url)
    journal = recovery._RecoveryJournal(
        "body", STANDARD_BUDGET, 0.0, lambda: 0.0, counters, scheduler,
    )
    initial = recovery._build_initial_search_plan(
        "body", None, STANDARD_BUDGET, multi_facet=False,
    )
    boundary = recovery._BoundedRecoveryCalls(
        gateway=gateway, should_cancel=lambda: False, monotonic=lambda: 0.0, deadline=20.0,
    )
    monkeypatch.setattr(recovery, "platform_read_allowed",
                        lambda *args: case != "scope_refused")
    monkeypatch.setattr(recovery, "assess_sources", lambda *args, **kwargs: (
        [{"assessment": {"directness": "direct_title"}}], [],
    ))
    history = set()
    result = recovery._AdmittedRecoveryReader(boundary, journal, initial, None).read(
        url, limit=500, phase="initial", body_digests=history,
    )
    assert counters.reads == 1 and counters.searches == 0
    assert journal.calls == [] and history == set()
    assert result.body["ok"] is (case == "accepted")
    assert counters.used_chars == (len("body evidence") if case == "accepted" else 0)
    assert counters.provider_failures == (0 if case == "accepted" else 1)
    if case == "scope_refused":
        assert result.body["error_code"] == "outside_platform_scope"
    if case == "provider_failure":
        assert result.body["error"] == "TimeoutError: read timeout"


def test_candidate_selection_filters_scope_and_preserves_rank_and_refusals(monkeypatch):
    import re

    import src.web.research_recovery as recovery

    query = "opus5.5"
    scope = ("test_platform",)
    initial = recovery._build_initial_search_plan(
        query, None, STANDARD_BUDGET, multi_facet=False,
    )
    from dataclasses import replace
    initial = replace(initial, scoped=True, allowed_sites=scope,
                      markers=[re.compile("5[.]5")], domains=())
    scheduler = recovery.CandidateScheduler()
    counters = recovery._RecoveryCounters()
    journal = recovery._RecoveryJournal(
        query, STANDARD_BUDGET, 0.0, lambda: 0.0, counters, scheduler,
    )
    boundary = recovery._BoundedRecoveryCalls(
        gateway=object(), should_cancel=lambda: False, monotonic=lambda: 0.0, deadline=20.0,
    )
    selection = recovery._RecoveryCandidateSelection(boundary, journal, initial, None, False)
    old = {"url": "https://example.org/old", "title": "older model"}
    exact = {"url": "https://example.net/exact", "title": "opus 5.5"}
    refused = {"url": "https://example.net/refused", "title": "unrelated"}
    outside = {"url": "https://outside.example.com/page"}
    monkeypatch.setattr(recovery, "platform_url_allowed",
                        lambda url, keys: keys == scope and url != outside["url"])

    def assess(items, *, canonical_query):
        assert items == [old, exact, refused]
        assert canonical_query == initial.rewritten
        return ([
            {"item": item, "assessment": {"url": item["url"], "worth_reading": True,
                                         "relevance": score}}
            for item, score in [(old, 10), (exact, 1)]
        ], [{"item": refused, "assessment": {"url": refused["url"],
                                             "rejection_reason": "unrelated"}}])

    monkeypatch.setattr(recovery, "assess_sources", assess)
    selected = selection.select(
        {"results": [old, exact, refused, outside, "invalid"]},
        recovery._Phase("semantic_query", query, 1),
    )
    assert [row["item"] for row in selected] == [exact, old]
    assert outside["url"] not in journal.dispositions
    assert journal.dispositions[exact["url"]]["state"] == "eligible"
    assert journal.dispositions[refused["url"]]["state"] == "filtered"
    assert journal.calls[-1]["result"]["reason"] == "unrelated"
    assert counters.reads == counters.searches == 0 and not scheduler.urls


@pytest.mark.parametrize("case,expected", [
    ("private", "unrelated_or_invalid_candidate"),
    ("unworthy", "unrelated_or_invalid_candidate"),
    ("homepage", "generic_homepage_for_version_question"),
    ("attempted", "already_attempted_url"),
    ("official_seed", ""),
    ("normal", ""),
])
def test_candidate_eligibility_does_not_reserve_read_budget(case, expected):
    import re
    from dataclasses import replace

    import src.web.research_recovery as recovery

    query = "opus5.5"
    url = ("http://127.0.0.1/private" if case == "private" else
           "https://example.org/" if case == "homepage" else
           "https://example.org/page")
    initial = replace(recovery._build_initial_search_plan(
        query, None, STANDARD_BUDGET, multi_facet=False,
    ), markers=[re.compile("5[.]5")])
    scheduler = recovery.CandidateScheduler()
    if case == "attempted":
        scheduler.begin(url)
    before = scheduler.snapshot()
    counters = recovery._RecoveryCounters()
    journal = recovery._RecoveryJournal(
        query, STANDARD_BUDGET, 0.0, lambda: 0.0, counters, scheduler,
    )
    boundary = recovery._BoundedRecoveryCalls(
        gateway=object(), should_cancel=lambda: False, monotonic=lambda: 0.0, deadline=20.0,
    )
    plan = recovery.OfficialPlan("opus", "5.5", (url,)) if case == "official_seed" else None
    selection = recovery._RecoveryCandidateSelection(boundary, journal, initial, plan, False)
    candidate = {"assessment": {"url": url, "worth_reading": case not in {"unworthy", "official_seed"}}}
    actual = selection.eligible_url(candidate, "official_resolver" if plan else "initial")
    assert actual == ("" if expected else url)
    assert counters.reads == counters.recovery_reads == counters.used_chars == 0
    assert scheduler.snapshot() == before
    if expected:
        assert journal.calls[-1]["result"]["reason"] == expected
    else:
        assert not journal.calls
    if plan:
        assert candidate["assessment"]["worth_reading"] is True
