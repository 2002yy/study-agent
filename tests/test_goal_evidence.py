"""The candidate rule can NEVER grant support; only the claim verifier can (see
tests/test_evidence_loop.py). These tests pin the narrowed contract."""
from __future__ import annotations

from src.web.link_discovery import classify_goal_candidate

MECHANISM = (
    "多版本并发控制通过保留旧版本行来实现一致性：因为每个事务读取自己的快照，"
    "读操作不会阻塞写操作。代价是旧版本需要清理，否则会造成表膨胀。"
) * 2
KEYWORDS_ONLY = "漏斗 投掷器 传输 比较器 排序 漏斗" * 3


def test_candidate_rule_never_returns_support():
    for terms, text in ((("快照", "阻塞", "代价"), MECHANISM),
                        (("漏斗", "投掷器", "排序"), KEYWORDS_ONLY)):
        status, _evidence = classify_goal_candidate(terms, text)
        assert status in {"missing", "explored"}, status


def test_unrelated_body_is_missing():
    status, _evidence = classify_goal_candidate(("真空", "膨胀"), "这是一段与目标毫无关系的文字。" * 5)
    assert status == "missing"


def test_partial_terms_stay_explored():
    status, _evidence = classify_goal_candidate(
        ("快照", "vacuum", "膨胀"), "因为需要快照，所以一致性得到保证。" * 3)
    assert status == "explored"


def test_conflicting_wording_is_only_a_candidate_signal():
    text = "有说法认为快照会阻塞，但这种说法是错误的：因为多版本并发控制恰恰避免了阻塞。" * 4
    status, evidence = classify_goal_candidate(("快照", "阻塞"), text)
    assert status == "explored"                     # a flag, never a verdict
    assert evidence.get("conflict")
