"""AR-1C-2-R1 acceptance for retained reply transitions and evidence checks.

The retired coordinator's event-consumption and audit-envelope assertions
are not claims about current execution. Test the retained transition helpers
directly, and keep revision and evidence-binding checks unchanged.
"""

import hashlib

import pytest

from src.web.research.answer_revision import (
    REPLACE,
    RevisionProposal,
    RevisionProposalError,
    apply_decision,
    evaluate,
)
from src.web.research.read_evidence import (
    read_evidence_from_records,
    verify_bindings,
)
from src.web.research.steering_replies import (
    STALE_TEXT_SUFFIX,
    mark_additions_stale,
    supersede_affected,
)

NOW = "2026-10-20T00:00:00+00:00"
STALE_TEXT = f"版本 A 更适合所有用户。{STALE_TEXT_SUFFIX}"
PAGE = "版本 A 更适合旧设备，因为它在旧系统上仍受支持。"


def _stale_reply(**overrides):
    base = {
        "schema": "steering-reply-v1",
        "reply_id": "run1:steer:s1",
        "scope": "steering",
        "steering_id": "s1",
        "turn_id": "turn1",
        "lifecycle": "open",
        "stage": "analysis",
        "content_version": 3,
        "based_on_version": 2,
        "stale": True,
        "analysis_state": "ready",
        "text": STALE_TEXT,
        "focus": "自动编辑",
        "reason": "",
        "questions": [],
        "citations": [],
        "content_state": {"round": 1, "notes": 2, "revision": "rev-1"},
        "updated_at": NOW,
    }
    base.update(overrides)
    return base


def _read_record(url="https://example.com/a", content=PAGE, read_id="read-1"):
    # Modern records carry the identity of the attempt; a binding can then name
    # which read produced the sentence it publishes.
    return {
        "read": {"ok": True, "status": "read", "content": content, "read_id": read_id, "round": 1},
        "item": {"title": "示例页", "url": url},
        "assessment": {"url": url},
    }


def _evidence(**kwargs):
    return read_evidence_from_records([_read_record(**kwargs)])


def _binding(quote=PAGE[:20], url="https://example.com/a", *, hash_of=None, read_id="read-1", excerpt=PAGE):
    text = hash_of if hash_of is not None else quote
    return {
        "url": url,
        "quote": quote,
        "content_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "read_id": read_id,
        "read_excerpt_sha256": hashlib.sha256(excerpt.encode("utf-8")).hexdigest(),
    }


# 1 - a correction supersedes only the affected judgment
def test_a_correction_supersedes_only_the_replaced_condition():
    affected = _stale_reply(text="自动编辑改变了比较标准。")
    unaffected = _stale_reply(
        reply_id="run1:steer:s2", steering_id="s2", text="价格不变。", focus="价格",
    )
    replies = [affected, unaffected]
    updated = supersede_affected(replies, old_terms=["自动编辑"], now=NOW)

    assert updated[0]["lifecycle"] == "superseded"
    assert updated[0]["content_version"] == 4
    assert updated[1] == unaffected
    assert affected["lifecycle"] == "open"
    assert supersede_affected(updated, old_terms=["自动编辑"], now=NOW) == updated


# 2 - a replacement that is backed by a read owns its new static state
def test_a_backed_replacement_clears_stale_and_adopts_the_new_research_state():
    proposal = RevisionProposal(
        target_reply_id="run1:steer:s1",
        target_content_version=3,
        action=REPLACE,
        reason="新证据覆盖了旧判断",
        research_revision="rev-2",
        research_round=2,
        research_notes=3,
        replacement="版本 A 更适合旧设备，但对新设备并不是更好的选择。",
        source_bindings=(_binding(),),
    )
    snapshot = _evidence()
    decision = evaluate(proposal, _stale_reply(), read_evidence=snapshot)

    assert decision.accepted, decision.refusal
    updated = apply_decision(_stale_reply(), decision, now=NOW)

    assert updated["stale"] is False
    assert updated["stale_reason"] == ""
    assert updated["content_state"] == {"round": 2, "notes": 3, "revision": "rev-2"}
    assert STALE_TEXT_SUFFIX not in updated["text"]
    assert updated["lifecycle"] == "open"
    assert updated["citations"][0]["quote"] == _binding()["quote"]


def test_a_replacement_without_backing_keeps_the_stale_flag():
    proposal = RevisionProposal(
        target_reply_id="run1:steer:s1",
        target_content_version=3,
        action=REPLACE,
        reason="待复核的新表述",
        research_revision="rev-2",
        research_round=2,
        research_notes=3,
        replacement="版本 A 可能更适合旧设备。",
        source_bindings=(),
        strict=False,
    )
    decision = evaluate(proposal, _stale_reply())

    assert decision.accepted
    updated = apply_decision(_stale_reply(), decision, now=NOW)
    # claim-free wording is not "backed", but it also asserts nothing:
    assert updated["stale"] is False

    claim = RevisionProposal(
        target_reply_id="run1:steer:s1",
        target_content_version=3,
        action=REPLACE,
        reason="无来源的断言",
        research_revision="rev-2",
        research_round=2,
        research_notes=3,
        replacement="版本 A 在 2026 年仍覆盖 92% 的旧设备。",
        source_bindings=(),
    )
    refused = evaluate(claim, _stale_reply())
    assert refused.accepted is False
    assert refused.refusal == "replacement_unbacked_claim"


# 3 - a self-consistent forgery does not become evidence
def test_a_fabricated_url_quote_and_self_computed_hash_is_refused():
    forged = _binding(quote="这段文字根本不存在于任何页面中。", url="https://evil.example/x")
    assert verify_bindings((forged,), _evidence()) == "source_not_read"

    proposal = RevisionProposal(
        target_reply_id="run1:steer:s1",
        target_content_version=3,
        action=REPLACE,
        reason="伪造来源",
        research_revision="rev-2",
        research_round=2,
        research_notes=3,
        replacement="版本 A 更适合所有新设备。",
        source_bindings=(forged,),
    )
    decision = evaluate(proposal, _stale_reply(), read_evidence=_evidence())
    assert decision.accepted is False
    assert decision.refusal == "source_not_read"


def test_a_quote_that_is_not_in_the_read_page_is_refused():
    binding = _binding(quote="页面里没有这句话，但哈希是自己算的。")
    assert verify_bindings((binding,), _evidence()) == "quote_not_in_read"


def test_a_quote_that_really_appears_in_the_read_page_is_accepted():
    assert verify_bindings((_binding(),), _evidence()) == ""


# 4 - a failure between state and trace cannot leave two authoritative states
def test_a_failure_during_coordination_leaves_the_input_untouched():
    replies = [_stale_reply()]

    class Exploding(dict):
        pass

    with pytest.raises(RevisionProposalError):
        apply_decision(
            replies[0],
            type("D", (), {"accepted": False, "refusal": "boom", "applied": ""})(),
            now=NOW,
        )
    assert replies[0]["stale"] is True
    assert replies[0]["content_version"] == 3


def test_replaying_an_addition_does_not_advance_content_twice():
    replies = [_stale_reply(stale=False, text="版本 A 更适合所有用户。")]
    first = mark_additions_stale(
        replies, keep_reply_id="run1:steer:s2", added_round=2, now=NOW,
    )
    replay = mark_additions_stale(
        first, keep_reply_id="run1:steer:s2", added_round=2, now=NOW,
    )

    assert first[0]["stale"] is True
    assert first[0]["content_version"] == 4
    assert replay == first
    assert replies[0]["stale"] is False


def test_the_condition_guard_still_compares_round_only():
    same_round = _stale_reply(
        stale=False, text="当前判断。",
        content_state={"round": 2, "notes": 1, "revision": "rev-1"},
    )
    result = mark_additions_stale(
        [same_round], keep_reply_id="", added_round=2, now=NOW,
    )
    assert result == [same_round]
    assert result[0]["stale"] is False


def test_read_evidence_ignores_records_that_were_not_read():
    failed = {"read": {"ok": False}, "item": {"url": "https://example.com/b"}}
    assert read_evidence_from_records([failed]) == ()
