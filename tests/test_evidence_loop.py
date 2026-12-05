"""M4-C5: claim extraction, independent verification, gap-driven follow-ups.

Safety (no false support, no forged source, no guessing) and usefulness (a verifier-approved
claim does settle a goal, gaps do produce a next query) are both asserted.
"""
from __future__ import annotations

import json

from src.web.research_claim_verifier import verify_claims
from src.web.research_claims import extract_claims
from src.web.research_gap_planner import plan_followups
from src.web.research_notebook import ResearchNotebook

MECHANISM = ("多版本并发控制通过保留旧版本行来实现一致性：因为每个事务读取自己的快照，"
             "读操作不会阻塞写操作。代价是旧版本必须清理，否则会造成表膨胀。"
             "系统需要定期回收不再可见的行版本，否则查询会逐渐变慢。") * 3


def _completion(actions, seen):
    seq = list(actions)

    def run(**kwargs):
        seen.append(kwargs.get("task_name") or "claim_test")
        return json.dumps(seq.pop(0))

    return run


def _bodies(text: str = MECHANISM) -> tuple[ResearchNotebook, dict]:
    notebook = ResearchNotebook()
    notebook.record("https://example.org/a", "https://example.org/a", text, ["g1"])
    return notebook, dict(notebook.bodies)


def test_extraction_accepts_a_locatable_claim():
    _notebook, bodies = _bodies()
    quote = "代价是旧版本必须清理"
    claims = extract_claims(
        goals={"g1": ("快照", "代价")}, bodies=bodies,
        completion=_completion([{"claims": [{"goal_id": "g1", "source_id": "https://example.org/a",
                                            "claim": "MVCC 需要清理旧版本", "quote": quote}]}], []))
    assert len(claims) == 1
    claim = claims[0]
    assert claim.quote in MECHANISM
    assert MECHANISM[claim.span_start:claim.span_end] == quote


def test_extraction_rejects_forged_source_and_bad_span():
    _notebook, bodies = _bodies()
    forged = extract_claims(
        goals={"g1": ("快照",)}, bodies=bodies,
        completion=_completion([{"claims": [{"goal_id": "g1", "source_id": "https://evil.example",
                                            "claim": "x", "quote": "快照"}]}], []))
    assert forged == []
    unrelated = extract_claims(
        goals={"g1": ("真空",)}, bodies=bodies,
        completion=_completion([{"claims": [{"goal_id": "g1", "source_id": "https://example.org/a",
                                            "claim": "y", "quote": "完全不存在的一段"}]}], []))
    assert unrelated == []


def test_extraction_drops_urls_the_model_writes_into_a_claim():
    _notebook, bodies = _bodies()
    claims = extract_claims(
        goals={"g1": ("快照",)}, bodies=body_safe(),
        completion=_completion([{"claims": [{"goal_id": "g1", "source_id": "https://example.org/a",
                                            "claim": "见 https://evil.example 的说明", "quote": "快照"}]}], []))
    assert claims and "http" not in claims[0].claim


def body_safe() -> dict:
    _notebook, bodies = _bodies()
    return bodies


def _claims(quote: str = "代价是旧版本必须清理"):
    _notebook, bodies = _bodies()
    return extract_claims(
        goals={"g1": ("快照", "代价")}, bodies=bodies,
        completion=_completion([{"claims": [{"goal_id": "g1", "source_id": "https://example.org/a",
                                            "claim": "MVCC 有清理代价", "quote": quote}]}], [])), bodies


def test_verifier_only_model_support_counts_and_abstention_never_supports():
    claims, bodies = _claims()
    supported = verify_claims(claims=claims, goals={"g1": ("快照", "代价")},
                              label_to_id={"g1": "g1"}, bodies=bodies, adopted={},
                              completion=_completion([{"verdicts": [
                                  {"claim_id": "c0", "verdict": "supported", "reason": "states it"}]}], []))
    assert supported[0].internal_supported
    abstained = verify_claims(claims=claims, goals={"g1": ("快照", "代价")},
                              label_to_id={"g1": "g1"}, bodies=bodies, adopted={},
                              completion=_completion([{"verdicts": []}], []))
    assert abstained[0].verdict == "insufficient"


def test_evicted_body_without_enough_excerpt_is_unavailable():
    claims, _bodies_map = _claims()
    verdicts = verify_claims(claims=claims, goals={"g1": ("快照", "代价")},
                             label_to_id={"g1": "g1"}, bodies={}, adopted={},
                             completion=_completion([], []))
    assert verdicts[0].verdict == "unavailable"


def test_gap_planner_is_bounded_and_skips_issued_queries():
    claims, _bodies_map = _claims()
    verdicts = verify_claims(claims=claims, goals={"g1": ("快照", "代价")},
                             label_to_id={"g1": "g1"}, bodies={}, adopted={},
                             completion=_completion([], []))
    planned = plan_followups(verdicts=verdicts, goals={"g1": ("快照", "代价", "清理")},
                             issued=[])
    assert planned and len(planned) <= 2
    assert "代价" in planned[0]["query"] or "清理" in planned[0]["query"]
    again = plan_followups(verdicts=verdicts, goals={"g1": ("快照", "代价", "清理")},
                           issued=[planned[0]["query"]])
    assert all(item["query"] != planned[0]["query"] for item in again)


def test_attribution_uses_the_question_to_avoid_false_rejection():
    """The product named by the QUESTION must not be read as a foreign page's own subject."""
    from src.web.research_claims import attribution_of, question_tokens

    question = "PostgreSQL 的快照和代价"
    foreign = ("MySQL 的快照读基于 undo log 实现 MVCC，MySQL 的代价是版本链与清理。"
               "MySQL 的 read view 决定可见性，MySQL 的 innodb 性能很好，"
               "MySQL 的用户很熟悉 mysql，mysql 的文档也讲了 innodb。")
    legitimate = ("PostgreSQL 使用快照隔离实现 MVCC，因此读操作不会阻塞写操作。"
                  "PostgreSQL 的快照让每个语句看到一致的数据视图，代价是旧版本需要清理。")
    assert attribution_of(foreign, ("快照", "代价"), (),
                          question_tokens(question)) == "foreign_subject"
    assert attribution_of(legitimate, ("快照", "代价"), (),
                          question_tokens(question)) != "foreign_subject"


def test_windows_refuse_a_list_only_passage():
    """A passage that is nothing but itemised names is not offered as a window."""
    body = (" - 快照 - 代价 - 清理 - 版本 - 回收 - 膨胀 - 事务 - 并发 - 阻塞 - 读锁 - 写锁")
    from src.web.research_claims import candidate_windows

    assert candidate_windows(("快照",), {"S1": type("B", (), {"text": body})()}) == []
