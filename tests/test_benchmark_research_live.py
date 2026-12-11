"""Offline contract for the paid research benchmark; no provider access."""
import pytest

from tools.benchmark_research_live import BASE, CANDIDATE, schedule, paired_summary


def test_rotation_and_revision_identity():
    plan = schedule({"q": "question"}, 3)
    assert [x["arm"] for x in plan] == ["A", "C", "D", "C", "D", "A", "D", "A", "C"]
    assert all(x["revision"] == (BASE if x["arm"] == "A" else CANDIDATE) for x in plan)
    assert all(x["parallel_search"] == (x["arm"] == "D") for x in plan)


def row(arm, seconds, **extra):
    return {"case": "q", "repeat": 0, "cache_state": "fresh_process",
            "arm": arm, "run_id": arm, "status": "completed", "trace_error": False,
            "wall_seconds": seconds, "usable": 2, "failed": 0, **extra}


def test_paired_comparison_does_not_mix_missing_or_failed_runs():
    rows = [row("A", 10), row("C", 5), row("D", 1)]
    rows[2]["trace_error"] = True
    result = paired_summary(rows)
    assert len(result["pairs"]) == 1
    assert result["pairs"][0]["wall_reduction_pct"] == 50
    assert result["incomplete_pairs"][0]["arm"] == "D"
    assert not result["pairs"][0]["quality_reviewed"]


def test_duplicate_run_identity_rejected():
    a, b = row("A", 10), row("C", 5)
    b["run_id"] = a["run_id"]
    with pytest.raises(ValueError):
        paired_summary([a, b])


def test_unstarted_and_missing_identity_pairs_remain_visible():
    plan = schedule({"q": "question"}, 1)
    a = row("A", 10)
    a["run_id"] = ""
    result = paired_summary([a], plan)
    assert result["pairs"] == []
    assert len(result["incomplete_pairs"]) == 4
