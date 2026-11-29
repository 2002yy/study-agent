"""A page this turn read must not be reported as unread when its link is cited.

The 2026-11-30 T1 review found seven citations removed with the message
"unread sources" although all seven had been read; they simply were not bound to
a claim. Allowed citations now include read-backed pages, and the disclosure
names the real reason.
"""

from __future__ import annotations

from src.domain.answer_links import citation_scope, read_status_from_calls


def _read_call(url: str, *, ok: bool, content: str = "body text") -> dict:
    return {
        "name": "web_read",
        "arguments": {"url": url},
        "result": {"ok": ok, "status": "read" if ok else "failed", "content": content},
    }


def test_read_but_unbound_source_is_citable_and_named():
    calls = [
        _read_call("https://iodiot.github.io/guide-webgpu-crowd/", ok=True),
        _read_call("https://example.com/blocked.pdf", ok=False, content=""),
    ]
    answer = (
        "五 pass 管线见 [来源](https://iodiot.github.io/guide-webgpu-crowd/)，"
        "被挡住的一页见 https://example.com/blocked.pdf，"
        "从未读过的见 https://news.example.com/story"
    )

    scope = citation_scope(answer, ["https://github.com/queelius/cosmos-engine"], calls)

    allowed = " ".join(scope["allowed"])
    assert "iodiot.github.io" in allowed
    assert "blocked.pdf" not in allowed
    assert "news.example.com" not in allowed
    # The read-but-unbound page is recorded separately, not as unread.
    assert any("iodiot" in url for url in scope["read_ok_not_bound"])
    assert any("blocked.pdf" in url for url in scope["read_failed"])
    reasons = scope["reasons"]
    assert any(value == "read_failed" for value in reasons.values())
    assert any(value == "not_read" for value in reasons.values())


def test_failed_read_is_not_described_as_never_read():
    status = read_status_from_calls(
        [_read_call("https://example.com/a", ok=False, content="")]
    )

    assert status["example.com/a"] == "read_failed"


def test_successful_read_wins_over_a_later_failure():
    status = read_status_from_calls(
        [
            _read_call("https://example.com/a", ok=True),
            _read_call("https://example.com/a", ok=False, content=""),
        ]
    )

    assert status["example.com/a"] == "read_ok"


def test_evidence_only_answer_keeps_its_citations():
    scope = citation_scope(
        "见 https://github.com/queelius/cosmos-engine",
        ["https://github.com/queelius/cosmos-engine"],
        [],
    )

    assert scope["outside"] == []
    assert scope["removed"] == []
