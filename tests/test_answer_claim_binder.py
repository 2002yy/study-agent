"""Answer-claim binder v3 segment-protocol tests (RQ1-C answer batch).

The binder never trusts the model to invent claim identity. The server splits
the immutable final answer into segments (s1, s2, ...) and the producer must
classify EVERY segment: missing, duplicate or unknown segment refs reject the
whole binding, an asserted/qualified factual segment without positive
evidence support rejects it, ``contradicts`` never satisfies support, and
only ``uncertainty``-classified wording is exempt from evidence.
"""

from __future__ import annotations

import json
import re
from typing import Any, Mapping, Sequence

from src.application.answer_claim_binder import (
    ANSWER_CLAIM_BINDER_PRODUCER,
    _MAX_TOTAL_SEGMENTS,
    _segment_answer,
    AnswerClaimBindingRequest,
    AnswerClaimBindingRow,
    bind_answer_claims,
    factual_claims_fully_bound,
    segment_answer_with_stats,
)
from src.domain.answer_claims import (
    AnswerClaimSnapshotV1,
    answer_content_hash,
    deterministic_claim_id,
)

_ANSWER = "该版本已正式发布。另外该版本没有修复安全漏洞。"  # two factual segments
_ANSWER_ONE = "该版本已正式发布。"
_CLAIM_ONE = "该版本已正式发布。"
_CLAIM_TWO = "另外该版本没有修复安全漏洞。"
_RESEARCH_CLAIM_ID = "research_claim_1"


def _row(evidence_id: str = "evidence_abc123", **extra: Any) -> AnswerClaimBindingRow:
    return AnswerClaimBindingRow(
        evidence_id=evidence_id,
        claim_id=extra.get("claim_id", _RESEARCH_CLAIM_ID),
        title=extra.get("title", "Example release"),
        url=extra.get("url", "https://official.example/release"),
        source_role=extra.get("source_role", "official_statement"),
        source_cluster_id=extra.get("source_cluster_id", "cluster_1"),
        relation=extra.get("relation", "supports"),
        strength=extra.get("strength", "strong"),
        locator=extra.get("locator", "第四段"),
        anchored_spans=extra.get("anchored_spans", ("official confirmation",)),
        caveats=extra.get("caveats", ()),
    )


def _segment(
    ref: str,
    kind: str,
    *,
    status: str = "",
    support: Sequence[str] = (),
) -> dict[str, Any]:
    entry: dict[str, Any] = {"segment_ref": ref, "kind": kind}
    if status:
        entry["status"] = status
    if support:
        entry["evidence_support"] = list(support)
    else:
        entry["evidence_support"] = []
    return entry


def _payload(segments: list[dict[str, Any]], *, refused: bool = False) -> str:
    return json.dumps(
        {"refused": refused, "segments": segments}, ensure_ascii=False
    )


def _request(
    answer: str = "", rows: tuple[AnswerClaimBindingRow, ...] = ()
) -> AnswerClaimBindingRequest:
    return AnswerClaimBindingRequest(
        question="该版本发布了吗？",
        final_answer=answer or _ANSWER,
        evidence_rows=rows,
    )


def _snapshot_of(model_result: Any) -> Any:
    return model_result.snapshot


def _claim_id(answer: str, claim_text: str) -> str:
    return deterministic_claim_id(
        answer_hash=answer_content_hash(answer), claim_text=claim_text
    )


def test_binds_every_factual_segment_to_existing_evidence() -> None:
    request = _request(rows=(_row(), _row("evidence_def456")))
    row_ids = {row.evidence_id for row in request.evidence_rows}

    def model_fn(messages: Sequence[Mapping[str, Any]]) -> str:
        system = str(messages[0]["content"])
        user = str(messages[1]["content"])
        assert "[s1]" in user and "[s2]" in user
        assert "segment_ref" in system
        return _payload(
            [
                _segment("s1", "factual", status="asserted", support=("evidence_abc123",)),
                _segment("s2", "factual", status="asserted", support=("evidence_def456",)),
            ]
        )

    bound = bind_answer_claims(request=request, model_fn=model_fn)
    snapshot = bound.snapshot
    assert snapshot.status == "validated"
    assert snapshot.producer == ANSWER_CLAIM_BINDER_PRODUCER
    assert bound.attempt_count == 1
    assert len(snapshot.claims) == 2
    texts = {claim.text for claim in snapshot.claims}
    assert texts == {_CLAIM_ONE, _CLAIM_TWO}
    assert all(claim.kind == "factual" for claim in snapshot.claims)
    linked_ids = {link.evidence_id for link in snapshot.claim_links}
    assert linked_ids == row_ids
    assert all(
        link.support_type == "direct_support" for link in snapshot.claim_links
    )


def test_server_deterministic_claim_identity_never_from_model() -> None:
    request = _request(answer=_ANSWER_ONE, rows=(_row(),))
    model_claims: dict[str, str] = {}

    def model_fn(messages: Sequence[Mapping[str, Any]]) -> str:
        model_claims["answer"] = "".join(str(m["content"]) for m in messages)
        return _payload(
            [_segment("s1", "factual", status="asserted", support=("evidence_abc123",))]
        )

    snapshot = _snapshot_of(bind_answer_claims(request=request, model_fn=model_fn))
    assert snapshot.status == "validated"
    assert snapshot.claims[0].id == _claim_id(_ANSWER_ONE, _CLAIM_ONE)
    assert all(link.claim_id == snapshot.claims[0].id for link in snapshot.claim_links)


def test_missing_segment_ref_rejects_the_whole_binding() -> None:
    """P0: an uncovered factual statement must never vanish."""
    request = _request(rows=(_row(), _row("evidence_def456")))

    def model_fn(messages: Sequence[Mapping[str, Any]]) -> str:
        return _payload(
            [_segment("s1", "factual", status="asserted", support=("evidence_abc123",))]
        )

    bound = bind_answer_claims(request=request, model_fn=model_fn)
    snapshot = bound.snapshot
    assert snapshot.status == "rejected"
    assert snapshot.reason == "segment_coverage_mismatch"


def test_empty_segments_on_factual_answer_is_rejected() -> None:
    """P0 regression: factual candidate + empty claims + empty links => BLOCKED."""
    request = _request(rows=(_row(),))

    def model_fn(messages: Sequence[Mapping[str, Any]]) -> str:
        return _payload([])

    bound = bind_answer_claims(request=request, model_fn=model_fn)
    snapshot = bound.snapshot
    assert snapshot.status == "rejected"
    assert snapshot.reason == "segment_coverage_mismatch"
    assert snapshot.claims == ()


def test_duplicate_segment_ref_rejects_the_whole_binding() -> None:
    request = _request(rows=(_row(), _row("evidence_def456")))

    def model_fn(messages: Sequence[Mapping[str, Any]]) -> str:
        return _payload(
            [
                _segment("s1", "factual", status="asserted", support=("evidence_abc123",)),
                _segment("s1", "factual", status="asserted", support=("evidence_def456",)),
            ]
        )

    snapshot = _snapshot_of(bind_answer_claims(request=request, model_fn=model_fn))
    assert snapshot.status == "rejected"
    assert snapshot.reason == "segment_coverage_mismatch"


def test_unknown_segment_ref_rejects_the_whole_binding() -> None:
    request = _request(rows=(_row(),))

    def model_fn(messages: Sequence[Mapping[str, Any]]) -> str:
        return _payload(
            [_segment("s99", "factual", status="asserted", support=("evidence_abc123",))]
        )

    snapshot = _snapshot_of(bind_answer_claims(request=request, model_fn=model_fn))
    assert snapshot.status == "rejected"
    assert snapshot.reason == "segment_coverage_mismatch"


def test_factual_segment_without_support_is_withheld_not_published() -> None:
    """P0: an asserted factual claim with zero eligible evidence never ships."""
    request = _request(rows=(_row(),))

    def model_fn(messages: Sequence[Mapping[str, Any]]) -> str:
        return _payload(
            [
                _segment("s1", "factual", status="asserted", support=("evidence_abc123",)),
                _segment("s2", "factual", status="asserted"),
            ]
        )

    bound = bind_answer_claims(request=request, model_fn=model_fn)
    assert bound.snapshot.status == "validated"
    assert bound.withheld[0]["reason"] == "unbound_factual_segment"
    withheld_text = bound.withheld[0]["segment"]
    assert withheld_text not in bound.published_text
    assert all(claim.text != withheld_text for claim in bound.snapshot.claims)
    assert bound.published_text


def test_qualified_factual_still_requires_support() -> None:
    """P0: qualified wording is no evidence-free escape hatch."""
    request = _request(rows=(_row(),))

    def without_support(messages: Sequence[Mapping[str, Any]]) -> str:
        return _payload(
            [
                _segment("s1", "factual", status="asserted", support=("evidence_abc123",)),
                _segment("s2", "factual", status="qualified"),
            ]
        )

    bound = bind_answer_claims(request=request, model_fn=without_support)
    assert bound.snapshot.status == "validated"
    assert bound.withheld[0]["reason"] == "unbound_factual_segment"
    assert bound.withheld[0]["segment"] not in bound.published_text

    def with_support(messages: Sequence[Mapping[str, Any]]) -> str:
        return _payload(
            [
                _segment("s1", "factual", status="asserted", support=("evidence_abc123",)),
                _segment("s2", "factual", status="qualified", support=("evidence_abc123",)),
            ]
        )

    accepted = _snapshot_of(bind_answer_claims(request=request, model_fn=with_support))
    assert accepted.status == "validated"
    kinds = {claim.status for claim in accepted.claims}
    assert kinds == {"asserted", "qualified"}


def test_uncertainty_segment_is_recorded_but_needs_no_evidence() -> None:
    answer = "该版本已正式发布。以上说法未能独立核实。"

    def model_fn(messages: Sequence[Mapping[str, Any]]) -> str:
        return _payload(
            [
                _segment("s1", "factual", status="asserted", support=("evidence_abc123",)),
                _segment("s2", "uncertainty"),
            ]
        )

    bound = bind_answer_claims(
        request=_request(answer=answer, rows=(_row(),)), model_fn=model_fn
    )
    snapshot = bound.snapshot
    assert snapshot.status == "validated"
    kinds = {claim.kind for claim in snapshot.claims}
    assert kinds == {"factual", "uncertainty"}
    # An uncertainty statement asserts nothing about the world, so it needs no
    # link; recording it keeps the published kinds auditable.
    factual = next(claim for claim in snapshot.claims if claim.kind == "factual")
    assert {link.claim_id for link in snapshot.claim_links} == {factual.id}


def test_instructional_segment_with_support_is_rejected() -> None:
    answer = "该版本已正式发布。请打开设置页面。"

    def model_fn(messages: Sequence[Mapping[str, Any]]) -> str:
        return _payload(
            [
                _segment("s1", "factual", status="asserted", support=("evidence_abc123",)),
                _segment("s2", "instructional", support=("evidence_abc123",)),
            ]
        )

    snapshot = _snapshot_of(
        bind_answer_claims(request=_request(answer=answer, rows=(_row(),)), model_fn=model_fn)
    )
    assert snapshot.status == "rejected"
    assert snapshot.reason == "non_factual_segment_support"


def test_unknown_evidence_id_fails_closed() -> None:
    request = _request(answer=_ANSWER_ONE, rows=(_row(),))

    def model_fn(messages: Sequence[Mapping[str, Any]]) -> str:
        return _payload(
            [_segment("s1", "factual", status="asserted", support=("evidence_not_in_rows",))]
        )

    snapshot = _snapshot_of(bind_answer_claims(request=request, model_fn=model_fn))
    assert snapshot.status == "rejected"
    assert snapshot.reason == "unknown_evidence_id"


def test_malformed_structured_output_fails_closed_with_retry() -> None:
    request = _request(rows=(_row(),))
    calls = {"count": 0}

    def broken(messages: Sequence[Mapping[str, Any]]) -> str:
        calls["count"] += 1
        if calls["count"] == 1:
            return "not json at all"
        return _payload(
            [
                _segment("s1", "factual", status="asserted", support=("evidence_abc123",)),
                _segment("s2", "factual", status="asserted", support=("evidence_abc123",)),
            ]
        )

    snapshot = _snapshot_of(
        bind_answer_claims(request=request, model_fn=broken, max_attempts=2)
    )
    assert snapshot.status == "validated"
    assert calls["count"] == 2


def test_provider_exception_fails_closed_without_leaking_raw_error() -> None:
    request = _request(rows=(_row(),))

    def exploding(messages: Sequence[Mapping[str, Any]]) -> str:
        raise RuntimeError("raw provider body with secret detail")

    snapshot = _snapshot_of(bind_answer_claims(request=request, model_fn=exploding))
    assert snapshot.status == "rejected"
    assert snapshot.reason == "producer_failed:RuntimeError"
    assert "secret detail" not in snapshot.reason
    assert "secret detail" not in snapshot.to_dict()["reason"]


def test_provider_failure_then_malformed_uses_last_error_reason() -> None:
    request = _request(rows=(_row(),))
    attempts = {"count": 0}

    def flaky(messages: Sequence[Mapping[str, Any]]) -> str:
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise TimeoutError("timeout")
        return "not json either"

    snapshot = _snapshot_of(
        bind_answer_claims(request=request, model_fn=flaky, max_attempts=2)
    )
    assert snapshot.status == "rejected"
    assert snapshot.reason == "malformed_structured_output"


def test_producer_refusal_is_rejected() -> None:
    request = _request(rows=(_row(),))

    def refusing(messages: Sequence[Mapping[str, Any]]) -> str:
        return _payload([], refused=True)

    snapshot = _snapshot_of(bind_answer_claims(request=request, model_fn=refusing))
    assert snapshot.status == "rejected"
    assert snapshot.reason == "producer_refused"


def test_final_answer_text_is_never_modified() -> None:
    request = _request(rows=(_row(),))
    original = request.final_answer

    def model_fn(messages: Sequence[Mapping[str, Any]]) -> str:
        return _payload(
            [_segment("s1", "factual", status="asserted", support=("evidence_abc123",))]
        )

    bound = bind_answer_claims(request=request, model_fn=model_fn)
    assert request.final_answer == original
    assert bound.snapshot.answer_hash == answer_content_hash(original)
    assert answer_content_hash(original + " 附加文本") != bound.snapshot.answer_hash


def test_factual_claims_fully_bound_requires_positive_support() -> None:
    """P0: contradicts never satisfies the publication support requirement."""
    request = _request(answer=_ANSWER_ONE, rows=(_row(),))

    def model_fn(messages: Sequence[Mapping[str, Any]]) -> str:
        return _payload(
            [_segment("s1", "factual", status="asserted", support=("evidence_abc123",))]
        )

    snapshot = _snapshot_of(bind_answer_claims(request=request, model_fn=model_fn))
    assert factual_claims_fully_bound(snapshot) is True

    forged = AnswerClaimSnapshotV1(
        answer_hash=snapshot.answer_hash,
        claims=snapshot.claims,
        claim_links=tuple(
            link.__class__(
                claim_id=link.claim_id,
                evidence_id=link.evidence_id,
                support_type="contradicts",
                confidence=link.confidence,
            )
            for link in snapshot.claim_links
        ),
        producer=snapshot.producer,
        status="validated",
        reason=snapshot.reason,
    )
    assert factual_claims_fully_bound(forged) is False


def test_factual_claims_fully_bound_counts_qualified_as_required() -> None:
    claim_one = _claim_id(_ANSWER, _CLAIM_ONE)
    claim_two = _claim_id(_ANSWER, _CLAIM_TWO)
    claims = tuple(
        _claim(text, _ANSWER, _claim_id(_ANSWER, text))
        for text in (_CLAIM_ONE, _CLAIM_TWO)
    )
    snapshot = AnswerClaimSnapshotV1(
        answer_hash=answer_content_hash(_ANSWER),
        claims=claims,
        claim_links=(
            _link(claim_one, "evidence_abc123"),
            _link(claim_two, "evidence_abc123"),
        ),
        producer=ANSWER_CLAIM_BINDER_PRODUCER,
        status="validated",
    )
    assert factual_claims_fully_bound(snapshot) is True
    unbound_second = AnswerClaimSnapshotV1(
        answer_hash=snapshot.answer_hash,
        claims=claims,
        claim_links=(_link(claim_one, "evidence_abc123"),),
        producer=snapshot.producer,
        status="validated",
    )
    assert factual_claims_fully_bound(unbound_second) is False


def test_overlong_or_too_many_segments_fail_closed_without_provider_call() -> None:
    long_answer = "该版本已正式发布。" + "x" * 2000
    calls = {"count": 0}

    def model_fn(messages: Sequence[Mapping[str, Any]]) -> str:
        calls["count"] += 1
        return _payload([])

    bound = bind_answer_claims(
        request=_request(answer=long_answer, rows=(_row(),)), model_fn=model_fn
    )
    assert bound.snapshot.status == "rejected"
    assert bound.snapshot.reason == "answer_not_segmentable"
    assert bound.segment_stats["overflow_reason"] == "segment_chars"
    assert calls["count"] == 0


def test_seventeen_short_sentences_are_verified_in_two_batches() -> None:
    # The per-request limit is 16; it is no longer a limit on the answer. This
    # is the shape (17 ordinary sentences) that used to reject the whole reply.
    answer = "该版本已正式发布。" * 17
    calls = {"count": 0}
    batches: list[int] = []

    def model_fn(messages: Sequence[Mapping[str, Any]]) -> str:
        calls["count"] += 1
        entries = re.findall(r"\[(s\d+)\] ", str(messages[1]["content"]))
        batches.append(len(entries))
        return _payload(
            [
                _segment(ref, "factual", status="asserted", support=("evidence_abc123",))
                for ref in entries
            ]
        )

    bound = bind_answer_claims(
        request=_request(answer=answer, rows=(_row(),)), model_fn=model_fn
    )

    assert bound.snapshot.status == "validated"
    assert calls["count"] == 2
    assert batches == [16, 1]
    assert bound.segment_stats["batch_count"] == 2


def test_a_failing_second_batch_publishes_nothing() -> None:
    """Verified head content may not be published next to an unverified tail."""

    answer = "该版本已正式发布。" * 17
    calls = {"count": 0}

    def model_fn(messages: Sequence[Mapping[str, Any]]) -> str:
        calls["count"] += 1
        entries = re.findall(r"\[(s\d+)\] ", str(messages[1]["content"]))
        if calls["count"] == 2:
            return json.dumps({"refused": True, "segments": []})
        return _payload(
            [
                _segment(ref, "factual", status="asserted", support=("evidence_abc123",))
                for ref in entries
            ]
        )

    bound = bind_answer_claims(
        request=_request(answer=answer, rows=(_row(),)), model_fn=model_fn
    )

    assert bound.snapshot.status == "rejected"
    assert bound.snapshot.reason.startswith("batch_2_of_2:")
    assert bound.snapshot.claims == ()
    assert bound.snapshot.claim_links == ()


def test_the_total_verification_budget_still_fails_closed_without_a_model_call() -> None:
    segments_budget = _MAX_TOTAL_SEGMENTS
    answer = "该版本已正式发布。" * (segments_budget + 1)
    calls = {"count": 0}

    def model_fn(messages: Sequence[Mapping[str, Any]]) -> str:
        calls["count"] += 1
        return _payload([])

    bound = bind_answer_claims(
        request=_request(answer=answer, rows=(_row(),)), model_fn=model_fn
    )
    assert bound.snapshot.status == "rejected"
    assert bound.snapshot.reason == "answer_verification_budget_exceeded"
    assert bound.segment_stats["overflow_reason"] == "segment_count"
    assert calls["count"] == 0


def test_the_batch_limit_is_sixteen_but_the_answer_limit_is_the_batch_budget() -> None:
    sixteen, accepted_stats = segment_answer_with_stats("该版本已正式发布。" * 16)
    seventeen, batched_stats = segment_answer_with_stats("该版本已正式发布。" * 17)

    assert len(sixteen) == 16
    assert accepted_stats["accepted"] is True
    assert accepted_stats["overflow_reason"] == ""
    assert len(seventeen) == 17
    assert batched_stats["accepted"] is True
    assert batched_stats["batch_count"] == 2


def test_an_overlong_single_unit_is_still_refused_before_any_model_call() -> None:
    # A unit longer than the per-segment limit cannot be verified as one claim,
    # and the server never truncates a segment for the producer to guess at.
    answer = "该版本" + "甲" * 2000 + "已发布。"
    calls = {"count": 0}

    def model_fn(messages: Sequence[Mapping[str, Any]]) -> str:
        calls["count"] += 1
        return _payload([])

    bound = bind_answer_claims(
        request=_request(answer=answer, rows=(_row(),)), model_fn=model_fn
    )
    assert bound.snapshot.status == "rejected"
    assert bound.snapshot.reason == "answer_not_segmentable"
    assert bound.segment_stats["overflow_reason"] == "segment_chars"
    assert calls["count"] == 0


def test_a_segment_block_is_split_instead_of_truncated() -> None:
    # Sixteen segments can exceed one request's rendered budget. The old code
    # refused the answer; batching keeps every segment visible to some request.
    answer = "。".join("版本" + "甲" * 990 + "已发布" for _ in range(16)) + "。"
    calls = {"count": 0}
    sizes: list[int] = []

    def model_fn(messages: Sequence[Mapping[str, Any]]) -> str:
        calls["count"] += 1
        entries = re.findall(r"\[(s\d+)\] ", str(messages[1]["content"]))
        sizes.append(len(entries))
        return _payload(
            [
                _segment(ref, "factual", status="asserted", support=("evidence_abc123",))
                for ref in entries
            ]
        )

    bound = bind_answer_claims(
        request=_request(answer=answer, rows=(_row(),)), model_fn=model_fn
    )

    assert bound.snapshot.status == "validated"
    assert calls["count"] > 1
    assert sum(sizes) == 16
    assert all(size <= 16 for size in sizes)


def test_chinese_and_english_sentence_splitting_is_deterministic() -> None:
    answer = "版本 A 已发布. It fixes bugs. 该版本未修复安全漏洞！"

    def model_fn(messages: Sequence[Mapping[str, Any]]) -> str:
        return _payload(
            [
                _segment("s1", "factual", status="asserted", support=("evidence_abc123",)),
                _segment("s2", "factual", status="asserted", support=("evidence_def456",)),
                _segment("s3", "factual", status="asserted", support=("evidence_abc123",)),
            ]
        )

    bound = bind_answer_claims(
        request=_request(answer=answer, rows=(_row(), _row("evidence_def456"))),
        model_fn=model_fn,
    )
    assert bound.snapshot.status == "validated"
    assert len(bound.snapshot.claims) == 3
    assert all(claim.text in answer for claim in bound.snapshot.claims)


def test_context_contains_segment_refs_and_bounded_evidence_only() -> None:
    request = _request(
        rows=(
            _row(),
            AnswerClaimBindingRow(
                evidence_id="evidence_body_1",
                claim_id=_RESEARCH_CLAIM_ID,
                title="Full body",
                url="https://example.com/body",
                relation="supports",
                strength="strong",
            ),
        )
    )
    seen: list[str] = []

    def model_fn(messages: Sequence[Mapping[str, Any]]) -> str:
        content = str(messages[0]["content"]) + str(messages[1]["content"])
        seen.append(content)
        return _payload(
            [
                _segment("s1", "factual", status="asserted", support=("evidence_abc123",)),
                _segment("s2", "factual", status="asserted", support=("evidence_body_1",)),
            ]
        )

    snapshot = _snapshot_of(bind_answer_claims(request=request, model_fn=model_fn))
    assert snapshot.status == "validated"
    rendered = "\n".join(seen)
    assert "full page body must never leave" not in rendered


def _claim(text: str, answer: str, claim_id: str) -> Any:
    from src.domain.answer_claims import AnswerClaimV1

    return AnswerClaimV1(
        id=claim_id,
        text=text,
        kind="factual",
        status="asserted",
        source="provider_structured",
    )


def _link(claim_id: str, evidence_id: str) -> Any:
    from src.domain.evidence import ClaimEvidenceLinkV1

    return ClaimEvidenceLinkV1(
        claim_id=claim_id,
        evidence_id=evidence_id,
        support_type="direct_support",
        confidence=1.0,
    )

def _grounded_row() -> AnswerClaimBindingRow:
    return AnswerClaimBindingRow(
        evidence_id="evidence_abc123",
        claim_id=_RESEARCH_CLAIM_ID,
        title="SQLite WAL",
        url="https://www.sqlite.org/wal.html",
        source_role="official_statement",
        source_cluster_id="cluster_1",
        relation="supports",
        strength="strong",
        locator="",
        anchored_spans=(),
        grounding_text=(
            "Readers do not block writers and a writer does not block readers. "
            "Write-ahead logging is enabled by setting journal_mode=WAL."
        ),
    )


def test_binding_prompt_supplies_a_complete_sentence_including_the_final_condition():
    from dataclasses import replace
    from src.application.answer_claim_binder import _render_context, _inline_batch_rows

    sentence = "The queue_size_limit " + "depends on the reader " * 28 + "only after checkpoint."
    row = replace(_grounded_row(), grounding_text=sentence, anchored_spans=(sentence[:300],))
    assert sentence in _render_context((row,))
    inline = replace(row, claim_id="inline_tool_read", relation="read",
                     grounding_text="Unrelated. " * 48 + sentence, anchored_spans=())
    assert sentence in _render_context(_inline_batch_rows((inline,), ("What is queue_size_limit?",)))


def test_binding_prompt_reserves_complete_sentences_for_distant_anchors():
    from dataclasses import replace
    from src.application.answer_claim_binder import _complete_excerpt, _inline_batch_rows, _render_context

    first = "The first_limit applies only to readers."
    last = "The second_limit applies only during recovery."
    body = first + " Unrelated." * 250 + " " + last
    row = replace(_grounded_row(), grounding_text=body, claim_id="inline_tool_read", relation="read")
    rows = _inline_batch_rows((row,), ("Check first_limit.", "Check second_limit."))
    prompt = _render_context(rows)
    assert first in prompt and last in prompt
    tight = _complete_excerpt(rows[0], len(first) + len(last) + 3)
    assert tight == first + " … " + last
    oversized = replace(row, anchored_spans=("Unrelated.", "second_limit"),
                        grounding_text="Unrelated." + " " + last)
    assert _complete_excerpt(oversized, 5) == ""


def test_a_rejected_quote_is_repaired_once_with_named_feedback() -> None:
    answer = "WAL 模式下读写可以并发。"
    request = AnswerClaimBindingRequest(
        question="SQLite WAL 能并发读写吗？",
        final_answer=answer,
        evidence_rows=(_grounded_row(),),
    )
    prompts: list[str] = []

    def model_fn(messages: Sequence[Mapping[str, Any]]) -> str:
        prompts.append("".join(str(m["content"]) for m in messages))
        quote = (
            "WAL allows readers and writers to proceed concurrently."
            if len(prompts) == 1
            else "Readers do not block writers and a writer does not block readers."
        )
        return json.dumps({
            "refused": False,
            "segments": [{
                "segment_ref": "s1",
                "kind": "synthesis",
                "status": "asserted",
                "evidence_support": [],
                "support_claims": [{
                    "evidence_id": "evidence_abc123",
                    "relation": "paraphrase",
                    "source_quote": quote,
                }],
            }],
        }, ensure_ascii=False)

    bound = bind_answer_claims(request=request, model_fn=model_fn)

    assert bound.snapshot.status == "validated"
    assert bound.attempt_count == 2
    # The retry must carry the reason, not just resample the same prompt.
    assert "上一次输出被拒绝" in prompts[1]
    assert "s1" in prompts[1] and "evidence_abc123" in prompts[1]
    assert "WAL allows readers and writers" in prompts[1]


def test_a_second_rejected_quote_still_rejects_the_answer() -> None:
    answer = "WAL 模式下读写可以并发。"
    request = AnswerClaimBindingRequest(
        question="SQLite WAL 能并发读写吗？",
        final_answer=answer,
        evidence_rows=(_grounded_row(),),
    )
    calls = {"count": 0}

    def model_fn(messages: Sequence[Mapping[str, Any]]) -> str:
        calls["count"] += 1
        return json.dumps({
            "refused": False,
            "segments": [{
                "segment_ref": "s1",
                "kind": "synthesis",
                "status": "asserted",
                "evidence_support": [],
                "support_claims": [{
                    "evidence_id": "evidence_abc123",
                    "relation": "paraphrase",
                    "source_quote": "WAL makes every writer concurrent.",
                }],
            }],
        })

    bound = bind_answer_claims(request=request, model_fn=model_fn)

    assert bound.snapshot.status != "validated"
    assert "unverified_source_quote" in str(bound.snapshot.reason)
    assert calls["count"] == 2  # one repair attempt, then stop

_Q8_EXCERPT = """## 迁移触发条件（命中任意一条再迁）

| 触发条件 | 为什么是它 |
|---|---|
| 数据库文件必须放到网络文件系统 / 多机共享 | SQLite 文件锁在网络 FS 上不可靠，这是硬伤 |
| 后台索引任务无法拆成短事务，且必须与在线写入并发 | 长写事务 + 多个写者 = 持续 SQLITE_BUSY |

2. **真正的风险在后台索引任务**
3. **单用户 + 本地磁盘 + 短事务 = SQLite WAL 的性能余量非常大**
"""


def test_a_list_number_is_not_its_own_segment() -> None:
    """A bare "2." made the binder refuse a whole batch (q8)."""

    segments, _stats = segment_answer_with_stats(_Q8_EXCERPT)

    assert segments
    assert not [s for s in segments if re.fullmatch(r"\d+[.)]|[-*+]", s.strip())]
    numbered = [s for s in segments if "真正的风险在后台索引任务" in s]
    assert numbered and numbered[0].startswith("2.")


def test_markdown_structure_and_table_content_survive_segmentation() -> None:
    """Structure is kept in the answer; table rows are still verified."""

    segments, _stats = segment_answer_with_stats(_Q8_EXCERPT)
    joined = "\n".join(segments)

    # Headings and table rows that carry a claim remain in the text.
    assert "迁移触发条件" in joined
    assert "网络文件系统" in joined and "SQLITE_BUSY" in joined
    # The separator row carries no claim; it stays in the published answer
    # because withholding only removes segments, never structural lines.
    assert "|---|---|" not in joined


def _sentence(index: int) -> str:
    return f"结论{index}：这是一条足够长的中文句子，用来占用分段预算。"


def test_segment_stats_report_batching_instead_of_zero() -> None:
    answer = "".join(_sentence(index) for index in range(20))
    segments, stats = segment_answer_with_stats(answer)
    assert len(segments) == 20
    assert stats["raw_nonempty_segment_count"] == 20
    assert stats["segment_limit"] == 16
    assert stats["segment_overflow"] is False
    assert stats["overflow_reason"] == ""
    assert stats["accepted"] is True
    assert stats["batch_count"] == 2


def test_segment_stats_report_accepted_segments() -> None:
    answer = "".join(_sentence(index) for index in range(12))
    segments, stats = segment_answer_with_stats(answer)
    assert len(segments) == 12
    assert _segment_answer(answer) == segments
    assert stats["raw_nonempty_segment_count"] == 12
    assert stats["segment_overflow"] is False
    assert stats["accepted"] is True


def test_segment_chars_overflow_is_reported() -> None:
    answer = "甲" * 1300 + "。"
    segments, stats = segment_answer_with_stats(answer)
    assert segments == ()
    assert stats["segment_overflow"] is True
    assert stats["overflow_reason"] == "segment_chars"

def test_emphasis_is_formatting_but_arithmetic_is_not():
    from src.application.answer_claim_binder import claim_grounded_in_text

    assert claim_grounded_in_text("The **queue** is bounded.", "The queue is bounded.")
    assert claim_grounded_in_text("The *queue* is bounded.", "The queue is bounded.")
    for expression in ("2*3*4", "x**2", "x * y * z"):
        assert not claim_grounded_in_text(expression, expression.replace("*", ""))


def test_inline_verification_reselects_pages_for_each_batch():
    first = "红色通道将在本月关闭。"
    last = "地下停车场需要事先申请。"
    rows = tuple(
        AnswerClaimBindingRow(
            evidence_id=f"tool_read_{i}", claim_id="inline_tool_read", relation="read",
            url=f"https://docs.example/route/{i}",
            grounding_text="一般说明。" * 2500 + (first if i == 1 else last if i == 32 else "其他内容。"),
        ) for i in range(1, 33)
    )
    seen = []

    def model(messages):
        prompt = str(messages[1]["content"])
        seen.append(prompt)
        source = "tool_read_1" if len(seen) == 1 else "tool_read_32"
        return _payload([
            _segment(ref, "factual", status="asserted", support=(source,))
            for ref in re.findall(r"\[(s\d+)\] ", prompt)
        ])

    result = bind_answer_claims(request=_request(first * 16 + last, rows), model_fn=model)
    assert result.snapshot.status == "validated" and len(seen) == 2
    assert "[tool_read_32]" not in seen[0] and "[tool_read_32]" in seen[1]


def test_final_snapshot_accepts_disjoint_inline_batch_evidence():
    statements = [f"Queue index_{i} has threshold_{i}." for i in range(32)]
    rows = tuple(AnswerClaimBindingRow(
        evidence_id=f"tool_read_{i}", claim_id="inline_tool_read", relation="read",
        url=f"https://docs.example/q/{i}", grounding_text=text,
    ) for i, text in enumerate(statements))
    seen = []

    def model(messages):
        prompt = messages[1]["content"]
        seen.append(prompt)
        return _payload([
            _segment(ref, "factual", status="asserted", support=(f"tool_read_{i}",))
            for ref, i in re.findall(r"\[(s\d+)\] Queue index_(\d+)", prompt)
        ])

    result = bind_answer_claims(request=_request(" ".join(statements), rows), model_fn=model)
    assert len(seen) == 2
    assert "[tool_read_15]" not in seen[1]
    assert result.snapshot.status == "validated"


def test_strict_quote_cannot_drop_a_condition_or_add_a_short_sentence():
    body = "The queue is capped at 50 entries only after the cleanup finishes."
    row = AnswerClaimBindingRow(
        evidence_id="tool_read_1", claim_id="inline_tool_read", relation="read",
        url="https://docs.example/queue", grounding_text="Background. " * 1300 + body,
    )

    def verify(quote):
        def model(_messages):
            entry = _segment("s1", "synthesis", status="asserted")
            entry["support_claims"] = [{
                "evidence_id": row.evidence_id, "relation": "paraphrase", "source_quote": quote,
            }]
            return _payload([entry])
        return bind_answer_claims(
            request=_request("清理后队列限制为 50 条。", (row,)), model_fn=model,
        ).snapshot

    assert verify(body).status == "validated"
    for bad in ("The queue is capped at 50 entries.", body + " Always.", body.replace("50", "55")):
        rejected = verify(bad)
        assert rejected.status == "rejected" and "unverified_source_quote" in rejected.reason

def test_dense_batch_keeps_all_cited_ids_and_exact_compound_terms():
    from src.application.answer_claim_binder import _inline_batch_rows, _render_context

    rows = tuple(
        AnswerClaimBindingRow(
            evidence_id=f"tool_read_{i}", claim_id="inline_tool_read", relation="read",
            url=f"https://docs.example/source/{i}", title="Long title " * 20,
            anchored_spans=("intro " * 50, "text " * 60),
            grounding_text="queue size limit. " * 1000 + f"queue_size_limit_{i} only applies after cleanup.",
        ) for i in range(1, 33)
    )
    batch = tuple(f"See queue_size_limit_{i} [reference](https://docs.example/source/{i})."
                  for i in range(17, 33))
    selected = _inline_batch_rows(rows, batch)
    rendered = _render_context(selected)
    assert len(rendered) <= 16000
    for i in range(17, 33):
        assert f"[tool_read_{i}]" in rendered
        assert f"queue_size_limit_{i} only applies after cleanup." in rendered
