"""Export the T1 record into an auditable bundle (read-only)."""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

REPO = Path(r"C:\Users\Zhang\Desktop\study agent")
DB = REPO / "logs" / "runtime" / "study_agent.db"
RUN_ID = "web_lookup_21ad219e113f4ab19d82b77e919ade60"
TURN_ID = "turn_daa6da5670184efab5535d2d38e9254c"
OUT = REPO / "_evidence" / "t1" / "attribution"
OUT.mkdir(parents=True, exist_ok=True)

connection = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
connection.row_factory = sqlite3.Row
run = dict(connection.execute("SELECT * FROM web_lookup_runs WHERE id=?", (RUN_ID,)).fetchone())
context = json.loads(run["research_context"])
deep = context.get("deep") or {}
attempts = json.loads(run["query_attempts"] or "[]")
selected = json.loads(run["selected_sources"] or "[]")
rejected = json.loads(run["rejected_sources"] or "[]")
items = json.loads(run["items"] or "[]")
warnings = json.loads(run["warnings"] or "[]")
turn = dict(connection.execute("SELECT * FROM chat_turns WHERE id=?", (TURN_ID,)).fetchone())
rag = json.loads(turn["rag_snapshot"] or "{}")
web = rag.get("web_tools") or {}

bundle = {
    "run": {
        "id": run["id"],
        "status": run["status"],
        "provider_status": run["provider_status"],
        "stop_reason": run["stop_reason"],
        "research_mode": context.get("research_mode"),
        "run_kind": context.get("run_kind"),
        "query": run["query"],
        "source_block_chars": len(run["source_block"] or ""),
        "version": run["version"],
    },
    "plan": deep.get("plan") or [],
    "plan_revisions": context.get("revision_events") or [],
    "search_attempts": attempts,
    "candidates": context.get("candidate_items") or items,
    "selected_sources": selected,
    "rejected_sources": rejected,
    "notes": deep.get("notes") or [],
    "steps": deep.get("steps") or [],
    "memo": deep.get("memo") or "",
    "steering": deep.get("steering") or [],
    "warnings": warnings,
    "trace_calls": web.get("calls") or [],
    "usage": web.get("usage") or {},
    "research_seconds": web.get("research_seconds"),
}

(OUT / "run_export.json").write_text(
    json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8"
)

# ---- human-readable summary -------------------------------------------------

lines: list[str] = []
lines.append(f"# T1 run export\n\n- run: `{RUN_ID}`")
lines.append(f"- status: {run['status']} / {run['provider_status']} / stop={run['stop_reason']}")
lines.append(f"- mode: {context.get('research_mode')} kind={context.get('run_kind')}")
lines.append(f"- source block: {len(run['source_block'] or '')} chars")
lines.append(f"- plan tasks: {len(bundle['plan'])}; notes: {len(bundle['notes'])}")
lines.append("")

lines.append("## Search attempts (in order)\n")
for index, attempt in enumerate(attempts, start=1):
    lines.append(
        f"{index}. round={attempt.get('round')} status={attempt.get('status')} "
        f"results={attempt.get('result_count')} provider={attempt.get('provider')} "
        f"query=`{attempt.get('query')}`"
    )
lines.append("")

lines.append("## Candidates in ranked order (as the run stored them)\n")
for index, item in enumerate(bundle["candidates"], start=1):
    lines.append(
        f"{index}. [{item.get('source')}] {str(item.get('title'))[:90]} — "
        f"{str(item.get('url'))[:120]}"
    )
lines.append("")

lines.append("## Reads (attempted / ok / error)\n")
ok = 0
for item in selected:
    read = item.get("read") or {}
    status = read.get("status") or ("ok" if read.get("ok") else "")
    if status == "read" or read.get("ok") is True:
        ok += 1
    lines.append(
        f"- {status or '-'} method={read.get('method') or '-'} "
        f"chars={len(str(read.get('content') or ''))} "
        f"err={read.get('error_code') or read.get('error') or '-'} "
        f"{str(item.get('url') or item.get('assessment', {}).get('url'))[:110]}"
    )
lines.append(f"\nRead success: {ok}/{len(selected)}")
lines.append("")

lines.append("## Plan revisions\n")
if not bundle["plan_revisions"]:
    lines.append("(none recorded)")
for event in bundle["plan_revisions"]:
    lines.append(f"- {json.dumps(event, ensure_ascii=False)[:400]}")
lines.append("")

lines.append("## Steps\n")
for step in bundle["steps"]:
    lines.append(f"- {step.get('at')} [{step.get('kind')}] {str(step.get('text'))[:160]}")
lines.append("")

lines.append("## Warnings\n")
for warning in warnings:
    lines.append(f"- {str(warning)[:200]}")
lines.append("")

(OUT / "run_summary.md").write_text("\n".join(lines), encoding="utf-8")

# ---- keyword scan -----------------------------------------------------------

haystack = json.dumps(bundle, ensure_ascii=False).lower()
for needle in (
    "godot",
    "github",
    "youtube",
    "bilibili",
    "b站",
    "compute_battle_sim",
    "biped-potato",
    "explosion squad",
    "godotmancer",
    "max_per_cell",
    "bevy",
    "rust",
):
    print(f"{needle}: {haystack.count(needle)}")

print("exported", OUT / "run_export.json")
print("summary", OUT / "run_summary.md")
