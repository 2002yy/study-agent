"""Opt-in paired live research-phase experiment; dry plan unless --execute."""
from __future__ import annotations

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import statistics
import subprocess
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

BASE = "a2b6cc8173c911835fdd383792b66c951714743c"
CANDIDATE = "73a078c80920b6b64f27adf8fa509dabd99fe87f"
ARMS = {
    "A": (BASE, 2, False),
    "C": (CANDIDATE, 8, False),
    "D": (CANDIDATE, 8, True),
}
CASES = {
    "multi_host": "比较 PostgreSQL 和 MySQL 官方文档中的 MVCC 可见性规则，读取原始文档并列出区别。",
    "same_host": "阅读 SQLite 官方 WAL、锁定和事务文档，解释三个机制怎样协作。",
    "multi_query": "对照 Java 官方文档和 OpenJDK JEP，研究虚拟线程的阻塞与 pinning 机制。",
    "site_browser": "在 V2EX 查找关于 SQLite 并发写入的真实讨论，读取讨论正文并区分经验与官方事实。",
}
# A media query must be supplied explicitly: freeze the exact public video URL
# and segment in the case file instead of silently choosing a changing video.

WORKER = r'''
import dataclasses, json, os, sys, time
from pathlib import Path
from threading import Event, Thread
from src.application.runtime_repository import get_web_tool_agent, get_web_lookup_service

query, target = sys.argv[1], Path(sys.argv[2])
if not all(os.getenv(k) for k in ("LLM_SPEND_EXPERIMENT_ID", "LLM_SPEND_LEDGER_DB", "LLM_SPEND_EXPERIMENT_CAP_CNY")):
    raise RuntimeError("missing durable spend configuration")
if any(os.getenv(k) != "false" for k in ("WEB_DEEPSEEK_SEARCH_ENABLED", "WEB_DEEPSEEK_FETCH_ENABLED")):
    raise RuntimeError("independently billed web APIs must remain disabled")
agent = get_web_tool_agent()
for cache_state in ("fresh_process", "warm_repeat"):
    stop = Event()
    samples = []
    try:
        import psutil
        proc = psutil.Process()
    except ImportError:
        proc = None
    def sample():
        while not stop.is_set():
            try:
                samples.append(proc.memory_info().rss)
            except Exception:
                return
            stop.wait(.1)
    sampler = Thread(target=sample, daemon=True) if proc is not None else None
    if sampler:
        sampler.start()
    started = time.monotonic()
    cpu = time.process_time()
    try:
        trace = agent.resolve(query, model_profile="flash", research_intent=True, deep_requested=True)
        elapsed = time.monotonic() - started
        cpu_seconds = time.process_time() - cpu
        run = get_web_lookup_service().get(trace.run_id) if trace.run_id else None
        recorded = dataclasses.asdict(run) if run is not None else {}
        payload = {
            "run": {"id": trace.run_id, "status": recorded.get("status"),
                    "stop_reason": recorded.get("stop_reason"),
                    "research_mode": "deep"},
            "trace_calls": list(trace.calls),
            "selected_sources": recorded.get("selected_sources", []),
            "rejected_sources": recorded.get("rejected_sources", []),
            "warnings": recorded.get("warnings", []),
            "research_seconds": trace.research_seconds or None,
            "usage": trace.usage,
            "model_calls": trace.model_calls,
            "tool_calls": trace.tool_calls,
            "trace_stop_reason": trace.stop_reason,
            "trace_error": trace.error,
            "query": query,
            "wall_seconds": elapsed,
            "cpu_seconds": cpu_seconds,
        }
    finally:
        stop.set()
        if sampler:
            sampler.join()
    payload["peak_process_rss_bytes"] = max(samples) if samples else None
    payload["network_bytes"] = None
    payload["quality_review"] = None
    (target / (cache_state + ".json")).write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
'''


def schedule(cases: dict[str, str], repeats: int) -> list[dict[str, Any]]:
    if not 1 <= repeats <= 20 or not cases or any(not k or not v.strip() for k, v in cases.items()):
        raise ValueError("expected nonempty cases and 1..20 repetitions")
    rows: list[dict[str, Any]] = []
    labels = list(ARMS)
    for case, query in cases.items():
        for repeat in range(repeats):
            for offset in range(len(labels)):
                arm = labels[(repeat + offset) % len(labels)]
                revision, concurrency, parallel = ARMS[arm]
                rows.append({"case": case, "query": query, "repeat": repeat, "arm": arm,
                             "revision": revision, "concurrency": concurrency, "parallel_search": parallel})
    return rows


def verify_worktree(path: Path, revision: str) -> None:
    def git(*args: str) -> str:
        return subprocess.check_output(["git", "-C", str(path), *args], text=True).strip()
    if git("rev-parse", "HEAD") != revision or git("status", "--porcelain", "--untracked-files=no"):
        raise ValueError("worktree must have exact clean tracked revision: " + revision)


def save(path: Path, value: Any) -> None:
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def metric_row(trial: dict[str, Any], cache_state: str, payload: dict[str, Any]) -> dict[str, Any]:
    from tools.audit_research_run import audit_export
    audit = audit_export(payload)
    reads = audit["reads"]
    usage = payload.get("usage") or {}
    run = audit["run"]
    provider_outcomes: Counter[str] = Counter()
    cached_reads = 0
    for call in payload.get("trace_calls", []):
        result = call.get("result") or {}
        if call.get("name") == "web_search":
            for outcome in result.get("provider_outcomes", []):
                provider_outcomes[f"{outcome.get('provider', 'unknown')}:{outcome.get('status', 'unknown')}"] += 1
        elif call.get("name") == "web_read" and result.get("cached") is True:
            cached_reads += 1
    return {
        **trial, "cache_state": cache_state, "run_id": run["id"], "status": run["status"],
        "stop_reason": run["stop_reason"], "trace_stop_reason": payload.get("trace_stop_reason"),
        "trace_error": bool(payload.get("trace_error")) or not bool(run["id"]),
        "wall_seconds": payload.get("wall_seconds"), "research_seconds": payload.get("research_seconds"),
        "searches": audit["searches"]["count"], "reads": reads["attempts"],
        "usable": reads["usable"], "failed": reads["failed"], "unusable": reads["unusable"],
        "distinct_urls": reads["distinct_urls"], "selected_sources": audit["sources"]["selected"],
        "cached_reads": cached_reads, "provider_outcomes": dict(provider_outcomes),
        "model_calls": payload.get("model_calls"), "tokens": usage.get("total_tokens"),
        "cost_cny_upper": usage.get("cost_cny_upper"),
        "cpu_seconds": payload.get("cpu_seconds"), "peak_process_rss_bytes": payload.get("peak_process_rss_bytes"),
        "network_bytes": payload.get("network_bytes"), "quality_review": payload.get("quality_review"),
    }


def paired_summary(
    rows: list[dict[str, Any]], plan: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    groups: dict[tuple[str, int, str], dict[str, dict[str, Any]]] = {}
    for trial in plan or []:
        for state in ("fresh_process", "warm_repeat"):
            groups.setdefault((trial["case"], trial["repeat"], state), {})
    ids: set[str] = set()
    for row in rows:
        key = (row["case"], row["repeat"], row["cache_state"])
        arm = row["arm"]
        group = groups.setdefault(key, {})
        if arm in group or (row["run_id"] and row["run_id"] in ids):
            raise ValueError("duplicate run identity or duplicate arm")
        if row["run_id"]:
            ids.add(row["run_id"])
        group[arm] = row
    pairs: list[dict[str, Any]] = []
    incomplete = []
    for (case, repeat, state), group in groups.items():
        for arm in ("C", "D"):
            a, b = group.get("A"), group.get(arm)
            if not a or not b or any(
                not x["run_id"] or x["trace_error"] or x["status"] not in {"completed", "partial"}
                or not isinstance(x["wall_seconds"], (int, float))
                or not math.isfinite(x["wall_seconds"]) or x["wall_seconds"] <= 0
                for x in (a, b)
            ):
                incomplete.append({"case": case, "repeat": repeat, "cache_state": state, "arm": arm})
                continue
            pairs.append({"case": case, "repeat": repeat, "cache_state": state, "arm": arm,
                          "wall_reduction_pct": 100 * (1 - b["wall_seconds"] / a["wall_seconds"]),
                          "usable_delta": b["usable"] - a["usable"],
                          "failed_delta": b["failed"] - a["failed"],
                          "status_match": a["status"] == b["status"],
                          "quality_reviewed": False})
    summary = []
    for state in ("fresh_process", "warm_repeat"):
        for arm in ("C", "D"):
            group = [p for p in pairs if p["cache_state"] == state and p["arm"] == arm]
            summary.append({"arm": arm, "cache_state": state, "n": len(group),
                            "median_wall_reduction_pct": statistics.median(p["wall_reduction_pct"] for p in group) if group else None})
    return {"pairs": pairs, "incomplete_pairs": incomplete, "summary": summary,
            "authority": "observed research timing only; human evidence review required"}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base", type=Path)
    p.add_argument("--candidate", type=Path)
    p.add_argument("--cases", type=Path)
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--artifact-dir", type=Path)
    p.add_argument("--attempt", default="trial-1")
    p.add_argument("--experiment-id")
    p.add_argument("--config", type=Path)
    p.add_argument("--budget-cny", type=float)
    p.add_argument("--execute", action="store_true")
    p.add_argument("--allow-paid", action="store_true")
    a = p.parse_args()
    cases = json.loads(a.cases.read_text(encoding="utf-8")) if a.cases else CASES
    if not isinstance(cases, dict) or any(not isinstance(k, str) or not isinstance(v, str) for k, v in cases.items()):
        p.error("cases must map IDs to question strings")
    plan = schedule(cases, a.repeats)
    if not a.execute:
        print(json.dumps({"execution": "not_started", "trials": plan, "research_runs": 2 * len(plan)}, ensure_ascii=False, indent=2))
        return 0
    if not (a.allow_paid and a.budget_cny and math.isfinite(a.budget_cny) and a.budget_cny > 0 and
            a.base and a.candidate and a.config and a.artifact_dir and a.experiment_id):
        p.error("execution requires both worktrees, config, artifact directory, stable experiment ID, --allow-paid and positive --budget-cny")
    if Path(a.attempt).name != a.attempt or a.attempt in {"", ".", ".."}:
        p.error("attempt must be a single directory name")
    from dotenv import dotenv_values
    from tools.studyctl_live import live_environment
    from src.infrastructure.sqlite.database import RuntimeDatabase
    from src.infrastructure.sqlite.spend_ledger import SpendLedger, SpendLedgerError

    verify_worktree(a.base, BASE)
    verify_worktree(a.candidate, CANDIDATE)
    root = a.artifact_dir.resolve()
    root.mkdir(parents=True, exist_ok=True)
    out = root / a.attempt
    out.mkdir()
    ledger = root / "spend.db"
    RuntimeDatabase(ledger).initialize()
    config = dict(dotenv_values(a.config))
    # Validate provider and pricing configuration before any child can start.
    live_environment(config, out, a.experiment_id, a.budget_cny)
    save(out / "plan.json", {"experiment_id": a.experiment_id, "budget_cny": a.budget_cny, "trials": plan})
    rows: list[dict[str, Any]] = []
    receipts = []
    for index, trial in enumerate(plan):
        worktree = a.base if trial["arm"] == "A" else a.candidate
        trial_dir = out / f"{index:03d}-{trial['arm']}"
        trial_dir.mkdir()
        env = live_environment(config, trial_dir, a.experiment_id, a.budget_cny)
        env.update({
            "LLM_SPEND_LEDGER_DB": str(ledger),
            "STUDY_AGENT_MEDIA_CACHE": str(trial_dir / "media"),
            "WEB_TOOL_ENABLED": "true", "WEB_AUTONOMOUS_DEEP": "true",
            "WEB_AUTONOMOUS_RESEARCH": "true",
            "WEB_AUTONOMOUS_MAX_PARALLEL_READS": str(trial["concurrency"]),
            "WEB_TOOL_MAX_PARALLEL_READS": str(trial["concurrency"]),
            "WEB_TOOL_MAX_PARALLEL_PER_HOST": "2",
            "WEB_AUTONOMOUS_PARALLEL_SEARCH": str(trial["parallel_search"]).lower(),
            "WEB_DEEPSEEK_SEARCH_ENABLED": "false", "WEB_DEEPSEEK_FETCH_ENABLED": "false",
        })
        env.pop("PYTHONPATH", None)
        receipt = {"trial": trial, "execution": "started"}
        try:
            with (trial_dir / "worker.log").open("w", encoding="utf-8") as log:
                done = subprocess.run([sys.executable, "-c", WORKER, trial["query"], str(trial_dir)],
                                      cwd=worktree, env=env, stdout=log, stderr=subprocess.STDOUT,
                                      timeout=900, check=False)
            receipt["returncode"] = done.returncode
        except subprocess.TimeoutExpired:
            receipt["execution"] = "timeout"
        for state in ("fresh_process", "warm_repeat"):
            path = trial_dir / (state + ".json")
            if path.exists():
                rows.append(metric_row(trial, state, json.loads(path.read_text(encoding="utf-8"))))
        receipts.append(receipt)
        save(trial_dir / "receipt.json", receipt)
        try:
            spend = SpendLedger(ledger).experiment_spend(a.experiment_id)
        except SpendLedgerError:
            # Fail closed rather than guessing whether the paid cap is active.
            break
        if receipt.get("returncode") != 0 or spend["remaining_micros"] <= 0:
            break
    save(out / "observations.json", rows)
    save(out / "receipts.json", receipts)
    report = paired_summary(rows, plan)
    report["planned_trials"] = len(plan)
    report["recorded_runs"] = len(rows)
    save(out / "summary.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if len(rows) == 2 * len(plan) and not report["incomplete_pairs"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
