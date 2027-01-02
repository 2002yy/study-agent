"""Bounded views into a GitHub discussion, always anchored in the original result."""
from __future__ import annotations

import json
import re
from typing import Any, Sequence

from src.web.link_discovery import question_terms
from src.web.delivered_passages import MAX_WINDOW, PassageWindow, passage_windows


def thread_view(
    result: dict[str, Any], terms: Sequence[str], budget: int,
    recalled: Sequence[dict[str, Any]] = (),
) -> dict[str, Any]:
    """Select verbatim slices, keeping proposal, code and dated comments distinct."""
    view = {k: result[k] for k in (
        "merged", "merged_at", "state", "updated_at", "changed_files", "file_count",
        "provider_status", "truncated",
    ) if k in result and not isinstance(result[k], (list, dict))}
    for ref in ("base", "head"):
        obj = result.get(ref)
        if isinstance(obj, dict) and obj.get("commit_sha"):
            view[ref + "_sha"] = obj["commit_sha"]
    pagination = result.get("pagination")
    files = pagination.get("files") if isinstance(pagination, dict) else None
    if isinstance(files, dict) and files.get("stop_reason"):
        view["files_stop_reason"] = files["stop_reason"]
    pages = {}
    for field in ("files", "comments", "issue_comments", "reviews", "inline_comments"):
        rows = result.get(field)
        if not isinstance(rows, list):
            continue
        key = "patch" if field == "files" else "body"
        for index, row in enumerate(rows):
            if isinstance(row, dict) and isinstance(row.get(key), str) and row[key].strip():
                pages[f"/{field}/{index}/{key}"] = row
    if isinstance(result.get("body"), str) and result["body"].strip():
        pages["/body"] = result

    def relevance(path: str) -> int:
        row = pages[path]
        text = str(row.get("filename") or "") + " " + row[path.rsplit("/", 1)[1]]
        return len(question_terms(text).intersection(terms))

    patches = [p for p in pages if p.endswith("/patch")]
    comments = [p for p in pages if p.endswith("/body") and p != "/body"]
    if "files" in result:
        view["patches_with_text"] = len(patches)
    if budget < 640:
        for field in ("base_sha", "head_sha", "merged_at", "updated_at", "state", "provider_status"):
            view.pop(field, None)
    excerpts: list[dict[str, Any]] = []
    view["excerpts"] = excerpts
    room = budget - len(json.dumps(view, ensure_ascii=False))

    def append_slice(path: str, span: PassageWindow | None = None) -> None:
        nonlocal room
        if room < 40:
            return
        row = pages[path]
        key = path.rsplit("/", 1)[1]
        text = row[key]
        item = {k: row[k] for k in ("filename", "created_at", "submitted_at", key + "_truncated")
                if isinstance(row.get(k), (str, bool))}
        item.update(path=path, length=len(text))
        if any(part["path"] == path for part in excerpts):
            item = {"path": path}
        overhead = 32 if span else 40
        size = min(MAX_WINDOW if key == "patch" or span else 360, room - overhead - len(json.dumps(item, ensure_ascii=False)))
        if size <= 0:
            return
        start = 0
        if span:
            size = min(size, span.end - span.start)
        elif key == "patch" and len(text) > size:
            # Prefer an actual added line over hunk headers and unchanged context.
            additions = re.finditer(r"^\+.+", text, re.MULTILINE)
            best = max(additions, key=lambda m: len(question_terms(m.group()).intersection(terms)), default=None)
            if best:
                start = best.start()
        elif len(text) > size:
            lower = text.lower()
            pos = next((p for term in terms if (p := lower.find(term)) >= 0), 0)
            start = max(0, min(len(text) - size, pos - size // 3))
        # JSON escaping can consume the spare room. Re-anchor each smaller
        # slice so trimming leading context never drops the newest lookup.
        def fit(length: int) -> int:
            offset = min(span.anchor, span.end - length) if span else start
            item.update(offset=offset, text=text[offset:offset + length])
            return len(json.dumps(item, ensure_ascii=False)) + 2

        cost = fit(size)
        if cost > room:
            low, high = 0, size
            while high - low > 1:
                mid = (low + high) // 2
                if fit(mid) <= room:
                    low = mid
                else:
                    high = mid
            cost = fit(low)
        if cost <= room and item["text"]:
            excerpts.append(item)
            room -= cost
    # Fit explicit lookups before spending spare room on surrounding text.
    lengths = {p: len(row[p.rsplit("/", 1)[1]]) for p, row in pages.items()}
    for path, bounds in passage_windows(lengths, recalled):
        append_slice(path, bounds)
    selected = dict.fromkeys(part["path"] for part in excerpts)
    patch = max(patches, key=relevance) if patches else None
    if patch and patch not in selected:
        append_slice(patch)
    for path in selected:
        if not path.endswith("/patch"):
            continue
        text = pages[path]["patch"]
        if len(text) > MAX_WINDOW:
            continue
        first = next(part for part in excerpts if part["path"] == path)
        expanded = [part for part in excerpts if part is first or part["path"] != path]
        expanded[expanded.index(first)] = {**first, "offset": 0, "text": text}
        remaining = budget - len(json.dumps({**view, "excerpts": expanded}, ensure_ascii=False))
        if remaining >= 0:
            excerpts[:] = expanded
            room = remaining
    if comments:
        latest = max(comments, key=lambda p: str(pages[p].get("submitted_at") or pages[p].get("created_at") or ""))
        for path in dict.fromkeys((latest, max(comments, key=relevance))):
            if path not in selected:
                append_slice(path)
    if "/body" in pages and "/body" not in selected:
        append_slice("/body")
    return view
