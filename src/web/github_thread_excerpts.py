"""Bounded views into a GitHub discussion, always anchored in the original result."""
from __future__ import annotations

import json
import re
from typing import Any, NamedTuple, Sequence

from src.web.link_discovery import question_terms


# Only structural pointers, never user-supplied keys or literal search terms.
_THREAD_PATH = re.compile(r"/(?:body|files/[0-9]+/patch|(?:comments|issue_comments|reviews|inline_comments)/[0-9]+/body)")
_WINDOW = 640


class _Window(NamedTuple):
    start: int
    end: int
    anchor: int


def _windows(
    pages: dict[str, dict[str, Any]], recalled: Sequence[dict[str, Any]],
) -> list[tuple[str, _Window]]:
    """Merge touching slices of the same field, keeping the newest request first."""
    spans = []
    for rank, item in enumerate(recalled):
        path, start, count = item["path"], item["offset"], item["chars"]
        if path in pages:
            end = min(start + min(count, _WINDOW), len(pages[path][path.rsplit("/", 1)[1]]))
            if 0 <= start < end:
                spans.append((path, start, end, rank))
    merged: list[tuple[str, int, int, int, int]] = []
    for path, start, end, rank in sorted(spans):
        anchor = start
        if merged and merged[-1][0] == path and start <= merged[-1][2]:
            _, left, right, prior, previous = merged.pop()
            start, end = left, max(right, end)
            if prior < rank:
                rank, anchor = prior, previous
        merged.append((path, start, end, rank, anchor))

    # Split only after merging. Otherwise an older overlap can split the
    # newest passage in two before we know where its window should start.
    windows = []
    for path, left, right, _, anchor in sorted(merged, key=lambda x: x[3]):
        first = max(left, min(anchor, right - _WINDOW))
        for start in range(first, right, _WINDOW):
            windows.append((path, _Window(start, min(start + _WINDOW, right), max(start, anchor))))
        for end in range(first, left, -_WINDOW):
            start = max(left, end - _WINDOW)
            windows.append((path, _Window(start, end, start)))
    return windows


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

    def append_slice(path: str, span: _Window | None = None) -> None:
        nonlocal room
        if room < 40:
            return
        row = pages[path]
        key = path.rsplit("/", 1)[1]
        text = row[key]
        item = {k: row[k] for k in ("filename", "created_at", key + "_truncated")
                if isinstance(row.get(k), (str, bool))}
        item.update(path=path, length=len(text))
        if any(part["path"] == path for part in excerpts):
            item = {"path": path}
        overhead = 32 if span else 40
        size = min(_WINDOW if key == "patch" or span else 360, room - overhead - len(json.dumps(item, ensure_ascii=False)))
        if size <= 0:
            return
        start = 0
        if span:
            size = min(size, span.end - span.start)
            start = min(span.anchor, span.end - size)
        elif key == "patch" and len(text) > size:
            # Prefer an actual added line over hunk headers and unchanged context.
            additions = re.finditer(r"^\+.+", text, re.MULTILINE)
            best = max(additions, key=lambda m: len(question_terms(m.group())), default=None)
            if best:
                start = best.start()
        elif len(text) > size:
            lower = text.lower()
            pos = next((p for term in terms if (p := lower.find(term)) >= 0), 0)
            start = max(0, min(len(text) - size, pos - size // 3))
        item.update(offset=start, text=text[start:start + size])
        cost = len(json.dumps(item, ensure_ascii=False)) + 2
        if cost > room:
            item["text"] = item["text"][:max(0, size - (cost - room))]
            cost = len(json.dumps(item, ensure_ascii=False)) + 2
        if cost <= room and item["text"]:
            excerpts.append(item)
            room -= cost
    # Fit explicit lookups before spending spare room on surrounding text.
    for path, bounds in _windows(pages, recalled):
        append_slice(path, bounds)
    selected = dict.fromkeys(part["path"] for part in excerpts)
    patch = max(patches, key=relevance) if patches else None
    if patch and patch not in selected:
        append_slice(patch)
    for path in selected:
        if not path.endswith("/patch"):
            continue
        text = pages[path]["patch"]
        if len(text) > _WINDOW:
            continue
        first = next(part for part in excerpts if part["path"] == path)
        expanded = [part for part in excerpts if part is first or part["path"] != path]
        expanded[expanded.index(first)] = {**first, "offset": 0, "text": text}
        remaining = budget - len(json.dumps({**view, "excerpts": expanded}, ensure_ascii=False))
        if remaining >= 0:
            excerpts[:] = expanded
            room = remaining
    if comments:
        latest = max(comments, key=lambda p: str(pages[p].get("created_at") or ""))
        for path in dict.fromkeys((latest, max(comments, key=relevance))):
            if path not in selected:
                append_slice(path)
    if "/body" in pages and "/body" not in selected:
        append_slice("/body")
    return view


def delivered_views(messages: list[dict[str, Any]], request: int, pending: set[str]) -> list[dict[str, Any]]:
    """Describe the newest tool batch after a successful send, never its prose or query."""
    rows = []
    for message in reversed(messages):
        if message.get("role") == "assistant":
            break
        if message.get("role") != "tool" or message.get("tool_call_id") not in pending:
            continue
        try:
            data = json.loads(message["content"])
        except (KeyError, ValueError, TypeError):
            continue
        if not isinstance(data, dict) or data.get("error"):
            continue
        recall = data.get("kind") == "research_result"
        key = data.get("result_id" if recall else "archive_id")
        if not isinstance(key, str) or not re.fullmatch(r"G[0-9a-f]{20}", key):
            continue
        ranges = []
        items: list[dict[str, Any]] = []
        if data.get("_compressed"):
            kind = "compressed"
        elif recall:
            kind = "recall"
            items = data.get("items", []) if data.get("type") == "matches" else [data]
        elif data.get("archive_preview"):
            kind = "preview"
            items = data.get("excerpts", [])
        else:
            kind = "full"
        if isinstance(items, list):
            for item in items:
                if not isinstance(item, dict):
                    continue
                path = item.get("path", "")
                text = item.get("text", item.get("excerpt"))
                start = item.get("offset", item.get("excerpt_offset"))
                if (isinstance(path, str) and _THREAD_PATH.fullmatch(path)
                        and type(start) is int and start >= 0 and isinstance(text, str) and text):
                    ranges.append({"path": path, "offset": start, "chars": len(text)})
        rows.append({"request": request, "archive_id": key, "kind": kind, "ranges": ranges})
    return rows[::-1]
