"""Locations of acknowledged tool excerpts. Only admitted originals supply text."""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, NamedTuple, Sequence


# Only structural pointers, never user-supplied keys or literal search terms.
_THREAD_PATH = re.compile(r"/(?:body|files/[0-9]+/patch|(?:comments|issue_comments|reviews|inline_comments)/[0-9]+/body)")

MAX_WINDOW = 640


class PassageWindow(NamedTuple):
    start: int
    end: int
    anchor: int


def passage_windows(
    lengths: dict[str, int], recalled: Sequence[dict[str, Any]],
) -> list[tuple[str, PassageWindow]]:
    """Merge touching slices of the same field, keeping the newest request first."""
    spans = []
    for rank, item in enumerate(recalled):
        path, start, count = item["path"], item["offset"], item["chars"]
        if path in lengths:
            end = min(start + min(count, MAX_WINDOW), lengths[path])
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
        first = max(left, min(anchor, right - MAX_WINDOW))
        for start in range(first, right, MAX_WINDOW):
            windows.append((path, PassageWindow(start, min(start + MAX_WINDOW, right), max(start, anchor))))
        for end in range(first, left, -MAX_WINDOW):
            start = max(left, end - MAX_WINDOW)
            windows.append((path, PassageWindow(start, end, start)))
    return windows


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
        if data.get("kind") in ("recall", "research_find", "video_timeline"):
            rows.extend(_page_views(data, request))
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


def _token(url: str, value: Any) -> str:
    # Bind offsets to the exact URL and text. Read IDs can be reused after a resume.
    return hashlib.sha256(json.dumps([url, value], sort_keys=True).encode()).hexdigest()


def _eligible(data: dict[str, Any]) -> bool:
    return not (data.get("cross_task") or data.get("_compressed") or data.get("error")
                or data.get("read_usable") is False or data.get("answer_eligible") is False)


def _page_views(data: dict[str, Any], request: int) -> list[dict[str, Any]]:
    if data.get("ok") is not True or not _eligible(data):
        return []
    kind = data["kind"]
    items = [data] if kind == "recall" else data.get("items")
    rows = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict) or not _eligible(item):
            continue
        video = kind == "video_timeline"
        rid = item.get("evidence_ref" if video else "read_id")
        url = data.get("url") if video else item.get("url")
        if not isinstance(url, str) or not url or not re.fullmatch(r"R[0-9]{1,8}", str(rid)):
            continue
        row = {"request": request, "kind": "page_" + kind, "read_id": rid}
        if video:
            if item.get("kind") not in ("transcript", "ocr"):
                continue
            row.update(token=_token(url, item))
        else:
            start = item.get("offset" if kind == "recall" else "excerpt_offset")
            text = item.get("content" if kind == "recall" else "excerpt")
            if type(start) is not int or start < 0 or not isinstance(text, str) or not text:
                continue
            row.update(offset=start, chars=len(text), token=_token(url, text))
            match = item.get("match_offset")
            if type(match) is int and start <= match < start + len(text):
                row["match"] = match
        rows.append(row)
    return rows


def page_passages(
    result: dict[str, Any], delivery: Sequence[dict[str, Any]],
) -> tuple[list[PassageWindow], list[str]]:
    """Reconstruct only from an admitted original, never from a tool echo."""
    if not delivery or not _eligible(result) or not result.get("read_id"):
        return [], []
    url = result.get("url")
    body = result.get("content") or result.get("readme")
    if not isinstance(url, str) or not isinstance(body, str) or not body:
        return [], []
    windows: dict[PassageWindow, None] = {}
    video: dict[str, str] = {}
    for item in reversed(delivery):
        if item.get("read_id") != result["read_id"] or not item.get("token"):
            continue
        if item["kind"] == "page_video_timeline":
            video[item["token"]] = ""
            continue
        start, count = item["offset"], item["chars"]
        if _token(url, body[start:start+count]) != item["token"]:
            continue
        # Distinct matches can have overlapping context. Allocate around each
        # hit before merging, so a trim cannot keep the padding and lose the hit.
        windows[PassageWindow(start, start + count, item.get("match", start))] = None
    if video and result.get("kind") == "video":
        from src.tools.research_video_timeline import VideoTimeline

        timeline = VideoTimeline()
        timeline.record("web_read", result)
        for source, row in timeline.text_rows():
            key = _token(source, row)
            if key not in video:
                continue
            seconds = int(row["start_seconds"])
            label = "画面文字 OCR" if row["kind"] == "ocr" else (
                "字幕" if row["method"] == "subtitle" else "语音转写"
            )
            video[key] = (f"[{label} 约{seconds//60:02d}:{seconds%60:02d}] " + row["text"]
                          + ("…" if row["text_truncated"] else ""))
    return list(windows), [line for line in video.values() if line]
