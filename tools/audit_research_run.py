"""Structural audit of one research-run export.

Read-only: it opens a JSON export, counts what the run actually did, and prints
a bounded report. It never calls a model, the network or the spend ledger, and
it is not a gate. Its purpose is to make a research run comparable before and
after a capability change, and to expose reads that "succeeded" with no usable
body.

Usage:
    py -3.12 tools/audit_research_run.py path/to/run_export.json
    py -3.12 tools/audit_research_run.py path/to/run_export.json --json
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.web.research.read_adequacy import (  # noqa: E402
    READ_FAILED,
    READ_USABLE,
    SHORT_CHAR_THRESHOLD,
    classify_read_outcome,
)

_OPEN_TASK_STATUSES = {"pending", "in_progress", "running", "active"}


def _body(result: dict[str, Any]) -> str:
    return str(result.get("content") or result.get("readme") or "")


def _host(url: str) -> str:
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""
    return host.removeprefix("www.")


def _call_url(call: dict[str, Any]) -> str:
    result = call.get("result") if isinstance(call.get("result"), dict) else {}
    arguments = call.get("arguments") if isinstance(call.get("arguments"), dict) else {}
    return str(result.get("url") or arguments.get("url") or "")


def _warning_reason(text: str) -> str:
    """Keep the stable reason, not the URL or the free-form detail."""

    value = str(text or "").strip()
    if "): " in value:
        return value.rsplit("): ", 1)[-1].strip()[:60] or "unclassified"
    if ": " in value:
        return value.rsplit(": ", 1)[-1].strip()[:60] or "unclassified"
    return value[:60] or "unclassified"


def audit_export(export: dict[str, Any]) -> dict[str, Any]:
    """Count searches, reads, evidence and warnings in one export."""

    run = export.get("run") if isinstance(export.get("run"), dict) else {}
    calls = [
        call
        for call in (export.get("trace_calls") or [])
        if isinstance(call, dict)
    ]
    searches = [call for call in calls if call.get("name") == "web_search"]
    reads = [call for call in calls if call.get("name") == "web_read"]

    queries: list[str] = []
    site_keys: set[str] = set()
    for call in searches:
        arguments = call.get("arguments") if isinstance(call.get("arguments"), dict) else {}
        query = str(arguments.get("query") or "").strip()
        if query:
            queries.append(query)
        site_key = str(arguments.get("site_key") or "").strip()
        if site_key:
            site_keys.add(site_key)

    failed = 0
    unusable = 0
    usable = 0
    empty = 0
    short = 0
    body_chars = 0
    url_counts: Counter[str] = Counter()
    for call in reads:
        raw_result = call.get("result")
        result: dict[str, Any] = raw_result if isinstance(raw_result, dict) else {}
        url = _call_url(call)
        body = _body(result)
        body_chars += len(body)
        if url:
            url_counts[url.split("#", 1)[0]] += 1
        outcome = classify_read_outcome(result)
        if outcome == READ_FAILED:
            failed += 1
        elif outcome != READ_USABLE:
            unusable += 1
            if not body.strip():
                empty += 1
        else:
            usable += 1
            if (
                str(result.get("kind") or "web_page") == "web_page"
                and len(body) < SHORT_CHAR_THRESHOLD
            ):
                short += 1

    selected = [
        row for row in (export.get("selected_sources") or []) if isinstance(row, dict)
    ]
    read_status: Counter[str] = Counter()
    selected_read_ok = 0
    selected_read_failed = 0
    for row in selected:
        status = str(row.get("read_status") or "").strip()
        read = row.get("read")
        if not status and isinstance(read, dict):
            status = str(read.get("status") or "").strip()
            if read.get("ok") is True:
                selected_read_ok += 1
            elif read.get("ok") is False:
                selected_read_failed += 1
        if not status and isinstance(row.get("assessment"), dict):
            status = str(row["assessment"].get("read_status") or "").strip()
        read_status[status or "unknown"] += 1

    warnings = [str(item) for item in (export.get("warnings") or [])]
    warning_reasons = Counter(_warning_reason(item) for item in warnings)

    plan = [row for row in (export.get("plan") or []) if isinstance(row, dict)]
    open_tasks = sum(
        1 for row in plan if str(row.get("status") or "").lower() in _OPEN_TASK_STATUSES
    )

    usage = export.get("usage") if isinstance(export.get("usage"), dict) else {}
    hosts = Counter(
        host for url, count in url_counts.items() for host in [_host(url)] if host
    )

    return {
        "run": {
            "id": str(run.get("id") or ""),
            "status": str(run.get("status") or ""),
            "stop_reason": str(run.get("stop_reason") or ""),
            "run_kind": str(run.get("run_kind") or ""),
            "research_mode": str(run.get("research_mode") or ""),
            "research_seconds": float(export.get("research_seconds") or 0.0),
        },
        "searches": {
            "count": len(searches),
            "queries": queries,
            "site_key_count": len(site_keys),
        },
        "reads": {
            "attempts": len(reads),
            "failed": failed,
            "unusable": unusable,
            "usable": usable,
            "empty": empty,
            "short": short,
            "body_chars": body_chars,
            "distinct_urls": len(url_counts),
            "hosts": dict(hosts.most_common(10)),
        },
        "sources": {
            "selected": len(selected),
            "read_status": dict(read_status.most_common()),
            "read_ok": selected_read_ok,
            "read_failed": selected_read_failed,
            "rejected": len(export.get("rejected_sources") or []),
        },
        "warnings": {
            "count": len(warnings),
            "reasons": dict(warning_reasons.most_common()),
        },
        "usage": {
            "calls": int(usage.get("calls") or 0),
            "total_tokens": int(usage.get("total_tokens") or 0),
            "cost_cny_upper": usage.get("cost_cny_upper"),
        },
        "plan": {"tasks": len(plan), "open_tasks": open_tasks},
    }


def render_markdown(report: dict[str, Any]) -> str:
    run = report["run"]
    searches = report["searches"]
    reads = report["reads"]
    sources = report["sources"]
    warnings = report["warnings"]
    usage = report["usage"]
    plan = report["plan"]
    lines = [
        "# Research run audit",
        "",
        f"- run: `{run['id'] or '-'}`",
        f"- status: {run['status'] or '-'} / stop={run['stop_reason'] or '-'}",
        f"- kind: {run['run_kind'] or '-'} / mode: {run['research_mode'] or '-'}",
        f"- research seconds: {run['research_seconds']:.1f}",
        "",
        "## Searches",
        "",
        f"- {searches['count']} searches, {searches['site_key_count']} with site_key",
    ]
    for query in searches["queries"][:20]:
        lines.append(f"  - {query}")
    lines.extend(
        [
            "",
            "## Reads",
            "",
            f"- attempts: {reads['attempts']} "
            f"(usable {reads['usable']}, unusable {reads['unusable']}, "
            f"failed {reads['failed']})",
            f"- empty bodies: {reads['empty']} (subset of unusable); "
            f"short (<{SHORT_CHAR_THRESHOLD}): {reads['short']} (subset of usable)",
            f"- body chars: {reads['body_chars']:,} returned (includes cached repeats); "
            f"distinct URLs: {reads['distinct_urls']}",
        ]
    )
    for host, count in reads["hosts"].items():
        lines.append(f"  - {host}: {count}")
    lines.extend(
        [
            "",
            "## Sources",
            "",
            f"- selected: {sources['selected']}; rejected: {sources['rejected']}",
            f"- selected read ok/failed: {sources['read_ok']}/{sources['read_failed']}",
        ]
    )
    for status, count in sources["read_status"].items():
        lines.append(f"  - {status}: {count}")
    lines.extend(
        [
            "",
            "## Warnings",
            "",
            f"- {warnings['count']} warnings",
        ]
    )
    for reason, count in warnings["reasons"].items():
        lines.append(f"  - {reason}: {count}")
    cost = usage["cost_cny_upper"]
    lines.extend(
        [
            "",
            "## Usage",
            "",
            f"- calls: {usage['calls']}; tokens: {usage['total_tokens']:,}; "
            f"cost upper: {'n/a' if cost is None else f'¥{float(cost):.4f}'}",
            "",
            "## Plan",
            "",
            f"- tasks: {plan['tasks']}; open: {plan['open_tasks']}",
        ]
    )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path, help="Path to a run export JSON")
    parser.add_argument("--json", action="store_true", help="Print JSON instead of Markdown")
    args = parser.parse_args(argv)
    export = json.loads(args.export.read_text(encoding="utf-8"))
    if not isinstance(export, dict):
        parser.error("export must be a JSON object")
    report = audit_export(export)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(render_markdown(report), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
