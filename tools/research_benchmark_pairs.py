"""Offline paired research measurements; never calls a provider."""
from __future__ import annotations

import math
import statistics
from typing import Any

STATES = ("fresh_process", "warm_repeat")
COMPARISONS = (("A", "C"), ("A", "D"), ("C", "D"))


def paired_summary(
    rows: list[dict[str, Any]], plan: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    groups: dict[tuple[str, int, str], dict[str, dict[str, Any]]] = {}
    expected: dict[tuple[str, int, str, str], dict[str, Any]] = {}
    for trial in plan or []:
        for state in STATES:
            key = (trial["case"], trial["repeat"], state)
            identity = (*key, trial["arm"])
            if identity in expected:
                raise ValueError("duplicate planned arm")
            expected[identity] = trial
            groups.setdefault(key, {})
    ids: set[str] = set()
    for row in rows:
        key = (row["case"], row["repeat"], row["cache_state"])
        arm = row["arm"]
        if key[2] not in STATES or arm not in {"A", "C", "D"}:
            raise ValueError("unknown arm or cache state")
        if plan is not None:
            trial = expected.get((*key, arm))
            if trial is None or any(row.get(field) != trial.get(field) for field in
                                    ("query", "revision", "concurrency", "parallel_search")):
                raise ValueError("observation does not match frozen plan")
        group = groups.setdefault(key, {})
        if arm in group or (row["run_id"] and row["run_id"] in ids):
            raise ValueError("duplicate run identity or duplicate arm")
        if row["run_id"]:
            ids.add(row["run_id"])
        group[arm] = row

    def invalid(row: dict[str, Any] | None) -> str:
        if row is None:
            return "missing"
        if not row["run_id"]:
            return "missing_run_id"
        if row["trace_error"]:
            return "trace_error"
        if row["status"] != "completed":
            return "partial" if row["status"] == "partial" else "not_completed"
        value = row["wall_seconds"]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
            return "invalid_duration"
        return ""

    pairs: list[dict[str, Any]] = []
    incomplete: list[dict[str, Any]] = []
    for (case, repeat, state), group in groups.items():
        for base_arm, arm in COMPARISONS:
            identity = {"case": case, "repeat": repeat, "cache_state": state,
                        "base_arm": base_arm, "arm": arm}
            a, b = group.get(base_arm), group.get(arm)
            left, right = invalid(a), invalid(b)
            if left or right or a is None or b is None:
                incomplete.append({**identity, "base_reason": left, "candidate_reason": right})
                continue
            if a.get("query") != b.get("query"):
                raise ValueError("paired questions differ")
            pairs.append({**identity,
                          "wall_reduction_pct": 100 * (1 - b["wall_seconds"] / a["wall_seconds"]),
                          "usable_delta": b["usable"] - a["usable"],
                          "failed_delta": b["failed"] - a["failed"],
                          "quality_reviewed": False})
    summary = []
    for state in STATES:
        for base_arm, arm in COMPARISONS:
            group = [p for p in pairs if p["cache_state"] == state
                     and p["base_arm"] == base_arm and p["arm"] == arm]
            summary.append({"base_arm": base_arm, "arm": arm, "cache_state": state,
                            "n": len(group),
                            "median_wall_reduction_pct": statistics.median(p["wall_reduction_pct"] for p in group) if group else None})
    return {"pairs": pairs, "incomplete_pairs": incomplete, "summary": summary,
            "authority": "completed-run timing only; human evidence review required"}
