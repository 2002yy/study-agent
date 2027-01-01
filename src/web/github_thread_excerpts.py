"""Bounded views into a GitHub discussion, always anchored in the original result."""
from __future__ import annotations

import json
import re
from typing import Any, Sequence

from src.web.link_discovery import question_terms


# Only structural pointers, never user-supplied keys or literal search terms.
_THREAD_PATH = re.compile(r"/(?:body|files/[0-9]+/patch|(?:comments|issue_comments|reviews|inline_comments)/[0-9]+/body)")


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
    choices: dict[str, tuple[int, int] | None] = {}
    seen: dict[str, tuple[int, int]] = {}
    for item in recalled:
        path = item["path"]
        if path in pages:
            seen.setdefault(path, (item["offset"], item["chars"]))
    if seen:
        first = next(iter(seen))
        choices[first] = seen[first]
    if patches:
        choices.setdefault(max(patches, key=relevance), None)
    choices.update(seen)
    if comments:
        choices.setdefault(max(comments, key=lambda p: str(pages[p].get("created_at") or "")), None)
        choices.setdefault(max(comments, key=relevance), None)
    if "/body" in pages:
        choices.setdefault("/body", None)
    excerpts: list[dict[str, Any]] = []
    view["excerpts"] = excerpts
    room = budget - len(json.dumps(view, ensure_ascii=False))
    for path, span in choices.items():
        row = pages[path]
        key = path.rsplit("/", 1)[1]
        text = row[key]
        item = {k: row[k] for k in ("filename", "created_at", key + "_truncated")
                if isinstance(row.get(k), (str, bool))}
        item.update(path=path, length=len(text))
        size = min(640 if key == "patch" or span else 360, room - 40 - len(json.dumps(item, ensure_ascii=False)))
        if size <= 0:
            continue
        start = 0
        if span:
            start, count = span
            size = min(size, count)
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
