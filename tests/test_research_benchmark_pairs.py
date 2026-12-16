"""Offline paired benchmark summarizer: no provider or network access."""
from __future__ import annotations

import pytest

from tools.research_benchmark_pairs import paired_summary


def _row(arm: str, seconds: float, **extra):
    return {
        "case": "q",
        "repeat": 0,
        "cache_state": "fresh_process",
        "arm": arm,
        "run_id": arm,
        "status": "completed",
        "trace_error": False,
        "wall_seconds": seconds,
        "usable": 2,
        "failed": 0,
        **extra,
    }


def _plan() -> list[dict]:
    return [
        {
            "case": "q",
            "query": "question",
            "repeat": 0,
            "arm": arm,
            "revision": "base" if arm == "A" else "candidate",
            "concurrency": 2 if arm == "A" else 8,
            "parallel_search": arm == "D",
        }
        for arm in ("A", "C", "D")
    ]


def test_paired_comparison_excludes_failed_and_missing_runs():
    rows = [_row("A", 10), _row("C", 5), _row("D", 1)]
    rows[2]["trace_error"] = True
    result = paired_summary(rows)
    assert len(result["pairs"]) == 1
    assert result["pairs"][0]["wall_reduction_pct"] == 50
    assert result["incomplete_pairs"][0]["arm"] == "D"
    assert not result["pairs"][0]["quality_reviewed"]


def test_duplicate_run_identity_is_rejected():
    a, b = _row("A", 10), _row("C", 5)
    b["run_id"] = a["run_id"]
    with pytest.raises(ValueError):
        paired_summary([a, b])


def test_unstarted_and_missing_identity_pairs_remain_visible():
    plan = _plan()
    a = {**_row("A", 10), **plan[0]}
    a["run_id"] = ""
    result = paired_summary([a], plan)
    assert result["pairs"] == []
    assert len(result["incomplete_pairs"]) == 6


def test_direct_search_parallel_comparison_and_partial_exclusion():
    rows = [_row("A", 10), _row("C", 8), _row("D", 4)]
    result = paired_summary(rows)
    direct = next(p for p in result["pairs"] if p["base_arm"] == "C")
    assert direct["arm"] == "D"
    assert direct["wall_reduction_pct"] == 50
    rows[2]["status"] = "partial"
    result = paired_summary(rows)
    assert len(result["pairs"]) == 1
    assert len(result["incomplete_pairs"]) == 2
    assert all(
        pair["candidate_reason"] == "partial"
        for pair in result["incomplete_pairs"]
    )


def test_plan_identity_mismatch_is_rejected():
    plan = _plan()
    sample = {**_row("A", 10), **plan[0]}
    sample["revision"] = "wrong"
    with pytest.raises(ValueError, match="frozen plan"):
        paired_summary([sample], plan)
