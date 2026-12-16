"""Completion judgment: a text-only stop is not proof the task is done."""

from __future__ import annotations

import pytest

from src.tools.web_agent import firsthand_completion_gap, research_completion_gap


def _search(query: str, urls: list[str]) -> dict:
    return {
        "name": "web_search",
        "arguments": {"query": query},
        "result": {
            "status": "ok",
            "results": [
                {"title": f"source {index}", "url": url}
                for index, url in enumerate(urls)
            ],
        },
    }


def _read(url: str, *, ok: bool = True, content: str = "x" * 1200, **extra) -> dict:
    if ok:
        result = {"ok": True, "url": url, "content": content, "kind": "web_page"}
        result.update(extra)
        return {"name": "web_read", "arguments": {"url": url}, "result": result}
    return {
        "name": "web_read",
        "arguments": {"url": url},
        "result": {
            "ok": False,
            "url": url,
            "error": extra.get("error", "read_failed"),
            "error_code": extra.get("error_code", "read_failed"),
        },
    }


def test_a_text_only_first_reply_without_any_tool_is_not_completion() -> None:
    message = research_completion_gap([], "I think the answer is 42.", "stop")
    assert message is not None
    assert "web_search" in message
    assert "memory" in message


def test_an_empty_or_truncated_reply_is_continued() -> None:
    assert research_completion_gap([], "", "stop") is not None
    message = research_completion_gap([_read("https://a.example")], "partial", "length")
    assert message is not None
    assert "cut off" in message


def test_zero_result_search_is_not_proof_of_nonexistence() -> None:
    message = research_completion_gap(
        [_search("obscure thing", [])], "I could not find anything.", "stop"
    )
    assert message is not None
    assert "zero results" in message
    assert "platform" in message


def test_busy_provider_search_is_recoverable_not_zero_results() -> None:
    evidence = [
        {
            "name": "web_search",
            "arguments": {"query": "obscure thing"},
            "result": {
                "status": "unavailable",
                "reason": "providers_busy",
                "recoverable": True,
                "results": [],
            },
        }
    ]
    message = research_completion_gap(
        evidence, "I could not find anything.", "stop"
    )
    assert message is not None
    assert "temporarily busy" in message
    assert "not zero results" in message
    assert "retry" in message and "provider" in message
    assert "All searches returned zero results" not in message


def test_found_candidates_but_read_nothing_is_continued() -> None:
    message = research_completion_gap(
        [_search("godot jolt", ["https://docs.example/jolt"])],
        "I could not find the information.",
        "stop",
    )
    assert message is not None
    assert "https://docs.example/jolt" in message
    assert "have not read" in message


def test_all_reads_failed_points_to_browse_not_to_giving_up() -> None:
    message = research_completion_gap(
        [_read("https://a.example", ok=False, error_code="403")],
        "The site is unavailable.",
        "stop",
    )
    assert message is not None
    assert 'mode="browse"' in message
    assert "not a failed research task" in message


def test_a_missing_claim_with_unread_candidates_is_continued() -> None:
    message = research_completion_gap(
        [
            _search("release notes", ["https://official.example/release"]),
            _read("https://other.example/page"),
        ],
        "资料不足，无法确认该版本。",
        "stop",
    )
    assert message is not None
    assert "https://official.example/release" in message
    assert "never read" in message


def test_a_shell_read_is_an_extraction_failure() -> None:
    message = research_completion_gap(
        [_read("https://a.example", content="Please enable JavaScript to continue.")],
        "The page did not contain the answer.",
        "stop",
    )
    assert message is not None
    assert "extraction failure" in message
    assert 'mode="browse"' in message


def test_a_short_but_normal_read_is_evidence_not_an_extraction_failure() -> None:
    message = research_completion_gap(
        [_read("https://a.example", content="A short but valid answer body.")],
        "The answer is X.",
        "stop",
    )
    assert message is None


def test_one_adequate_read_accepts_a_confident_answer_even_with_unread_candidates() -> None:
    evidence = [
        _search("q", ["https://one.example", "https://two.example"]),
        _read("https://one.example", content="A complete article body. " * 80),
    ]
    assert research_completion_gap(evidence, "The answer is X.", "stop") is None


def test_video_or_audio_reads_are_not_judged_as_short_pages() -> None:
    reading = _read(
        "https://video.example/watch",
        content="short transcript",
        kind="video",
    )
    assert research_completion_gap([reading], "The video says X.", "stop") is None

def test_an_ok_read_with_an_empty_body_is_not_usable_evidence():
    reading = _read("https://a.example", content="")
    message = research_completion_gap([reading], "The answer is X.", "stop")
    assert message is not None
    assert "no usable body" in message


def test_unusable_reads_with_unread_candidates_point_elsewhere():
    evidence = [
        _search("q", ["https://other.example/page"]),
        _read("https://a.example", content="Just a moment... checking your browser"),
    ]
    message = research_completion_gap(evidence, "The answer is X.", "stop")
    assert message is not None
    assert "no usable body" in message
    assert "anti_bot_or_error" in message
    assert "https://other.example/page" in message


def test_repeated_failed_attempts_keep_count_and_first_unread_candidate_url():
    url = "https://dead.example/page"
    other = "https://other.example/page"
    evidence = [
        _search("first", [url, other, other]),
        _read(url, ok=False, error_code="timeout"),
        _read(url, ok=False, error_code="403"),
    ]
    message = research_completion_gap(evidence, "资料不足", "stop")
    assert message is not None
    assert "2 read attempt(s)" in message
    assert "timeout" in message and "403" in message
    assert message.count(other) == 1


def test_malformed_trace_entries_do_not_hide_unread_candidates():
    evidence = [
        {"name": "web_read", "arguments": ["invalid"], "result": {}},
        {"name": "web_read", "result": "invalid"},
        _search("q", ["https://other.example/page"]),
    ]
    message = research_completion_gap(evidence, "资料不足", "stop")
    assert message is not None
    assert "have not read" in message
    assert "https://other.example/page" in message


@pytest.mark.parametrize(
    ("question", "draft", "finished"),
    [
        ("只查官方文档，有没有实测？", "没有找到实测。", "stop"),
        ("找真实项目的实测。", "已经核对了实测结果。", "stop"),
        ("官方手册怎么配置？", "没有找到实测。", "stop"),
        ("找 original threads。", "Measured latency at no cost.", "stop"),
        ("找真实项目的实测。", "没有找到实测。", "length"),
    ],
)
def test_firsthand_advisory_does_not_override_scope_or_adequate_results(question, draft, finished):
    assert firsthand_completion_gap(question, [_read("https://docs.example/item")], draft, finished) is None


@pytest.mark.parametrize(
    "route",
    [
        {"arguments": {"query": "Godot", "site_key": "github"}},
        {"arguments": {"query": "platform:v2ex Godot"}},
        {"result": {"site_outcomes": [{"site": "v2ex", "status": "browse:login_required"}]}},
    ],
)
def test_firsthand_advisory_does_not_repeat_a_community_attempt(route):
    evidence = [_read("https://docs.example/item"), {"name": "web_search", **route}]
    assert firsthand_completion_gap("找真实项目的实测。", evidence, "没有找到实测。", "stop") is None


def test_coverage_upsert_preserves_unmentioned_claims_and_rejects_fake_refs():
    from src.tools.research_coverage import ResearchCoverage

    ledger = ResearchCoverage()
    assert ledger.update([
        {"id": "a", "question": "API", "status": "open", "assessment": "Read docs"},
        {"id": "b", "question": "Latency", "status": "open", "assessment": "Find benchmark"},
    ])["ok"]
    assert ledger.update([
        {"id": "a", "question": "API", "status": "supported", "assessment": "Read original",
         "evidence_refs": ["R01"]},
    ])["ok"]
    assert [item["id"] for item in ledger.snapshot()] == ["a", "b"]
    assert [item["id"] for item in ledger.unresolved({"R01"})] == ["b"]
    gaps = ledger.unresolved(set())
    assert gaps[0]["invalid_refs"] == ["R01"]
    assert gaps[0]["status"] == "open"
    assert not ledger.update([
        {"id": "b", "question": "Latency", "status": "supported", "assessment": "No references"},
    ])["ok"]
    assert ledger.snapshot()[1]["status"] == "open"
