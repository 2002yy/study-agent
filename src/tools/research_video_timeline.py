"""Time-indexed navigation over already retrieved video evidence.

This is not an independent source or an automated consistency verdict.
Rows preserve read/observation identities and the limits of discrete samples.
"""
from __future__ import annotations

import math
from typing import Any, Iterator

from src.web.video_frames import build_frame_plan

VIDEO_TIMELINE_TOOL: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "video_timeline",
        "description": (
            "Find existing timestamped subtitles/transcription, OCR and actual-frame "
            "observations for one Bilibili video part. Compare modalities in the same "
            "approximate time window, identify contradictions or missing evidence, "
            "then decide whether to inspect more. This is local navigation, not a new "
            "read or independent verification. Use original read/observation IDs."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "start_seconds": {"type": "number", "minimum": 0},
                "end_seconds": {"type": "number", "minimum": 0},
                "kind": {"type": "string", "enum": ["transcript", "ocr", "visual"]},
                "offset": {"type": "integer", "minimum": 0},
                "limit": {"type": "integer", "minimum": 1, "maximum": 20},
            },
            "required": ["url"],
            "additionalProperties": False,
        },
    },
}


def _time(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("numeric timestamp required")
    result = float(value)
    if not math.isfinite(result) or result < 0:
        raise ValueError("finite nonnegative timestamp required")
    return result


def _url(value: Any) -> str:
    return build_frame_plan({"url": value, "timestamps": [0]}).url


class VideoTimeline:
    """Keep only references and bounded text from real tool results."""

    def __init__(self) -> None:
        self._records: dict[tuple[str, str], list[dict[str, Any]]] = {}

    def record(self, name: str, result: dict[str, Any]) -> None:
        if result.get("ok") is not True:
            return
        if name == "web_read":
            if result.get("kind") != "video" or result.get("read_usable") is not True:
                return
            ident = str(result.get("read_id") or "")
        elif name in {"research_visual_note", "video_inspect_local"}:
            ident = str(result.get("observation_id") or "")
        else:
            return
        if not ident:
            return
        try:
            url = _url(result.get("url"))
        except (ValueError, OverflowError, TypeError):
            return
        rows: list[dict[str, Any]] = []
        if name == "web_read":
            ocr = result.get("ocr")
            streams = (
                ("transcript", result.get("transcript"), str(result.get("method") or "unknown")),
                ("ocr", ocr.get("segments") if isinstance(ocr, dict) and ocr.get("ok") else None, "ocr"),
            )
            for kind, segments, method in streams:
                if not isinstance(segments, list):
                    continue
                for segment in segments:
                    if not isinstance(segment, dict):
                        continue
                    try:
                        start = _time(segment.get("start"))
                        end = _time(segment.get("end", start))
                    except (ValueError, OverflowError):
                        continue
                    body = str(segment.get("text") or "").strip()
                    if not body or end < start:
                        continue
                    rows.append({
                        "kind": kind, "start_seconds": start, "end_seconds": end,
                        "method": method, "evidence_ref": ident, "text": body[:1000],
                        "text_truncated": len(body) > 1000,
                    })
        else:
            frames = [f for f in result.get("frames") or [] if isinstance(f, dict)]
            times = []
            for frame in frames:
                try:
                    times.append(_time(frame.get("requested_seconds")))
                except (ValueError, OverflowError):
                    continue
            if times:
                rows.append({
                    "kind": "visual", "start_seconds": min(times), "end_seconds": max(times),
                    "sampled_times": sorted(set(times)), "sampled_only": True,
                    "source_time_accuracy": "approximate", "evidence_ref": ident,
                    "method": str(result.get("method") or "visual_observation"),
                    "vision_model": result.get("vision_model") or "",
                    "views": [{"time": f.get("requested_seconds"), "view": f.get("view", "overview"),
                               "crop": f.get("crop")} for f in frames],
                    "text": str(result.get("content") or "")[:1000],
                    "uncertainty": str(result.get("uncertainty") or "")[:1000],
                })
        if rows:
            self._records[(url, ident)] = rows

    def text_rows(self) -> Iterator[tuple[str, dict[str, Any]]]:
        """Recheck timed text against the same sanitized rows used for navigation."""
        for (url, _), rows in self._records.items():
            for row in rows:
                if row["kind"] in ("ocr", "transcript"):
                    yield url, row

    def excerpts(self, limit: int = 12) -> list[dict[str, Any]]:
        """Offer a small choice across videos and modalities, without raw tool payloads."""
        streams: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for (url, _), rows in self._records.items():
            for row in rows:
                if row["text"].strip() and row["end_seconds"] < 86400:
                    streams.setdefault((url, row["kind"]), []).append(row)
        # Allocate before sampling so competing streams still reach the end of a clip.
        keys = sorted(streams, key=lambda key: key[1] != "visual")[:limit]
        counts = dict.fromkeys(keys, 0)
        remaining = limit
        for _ in range(limit):
            for key in keys:
                if remaining and counts[key] < len(streams[key]):
                    counts[key] += 1
                    remaining -= 1
            if not remaining:
                break
        result = []
        for (url, kind), count in counts.items():
            rows = sorted(streams[url, kind], key=lambda row: row["start_seconds"])
            for i in range(count):
                row = rows[round(i * (len(rows) - 1) / max(1, count - 1))]
                source = kind
                if kind == "transcript":
                    source = {"subtitle": "subtitle", "sensevoice": "asr"}.get(row["method"], kind)
                result.append({
                    "url": url, "kind": source,
                    "times": row.get("sampled_times") or sorted({row["start_seconds"], row["end_seconds"]}),
                    "text": _excerpt_text(row["text"]),
                    "uncertainty": _excerpt_text(row.get("uncertainty", "")),
                })
        return sorted(result, key=lambda item: (item["url"], item["times"][0]))

    def inspect(self, arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            url = _url(arguments.get("url"))
            start = _time(arguments.get("start_seconds", 0))
            end = _time(arguments["end_seconds"]) if "end_seconds" in arguments else float("inf")
            offset = max(0, int(arguments.get("offset", 0)))
            limit = min(20, max(1, int(arguments.get("limit", 12))))
            kind = arguments.get("kind")
            if end < start or kind not in (None, "transcript", "ocr", "visual"):
                raise ValueError("invalid time window or kind")
        except (ValueError, TypeError, OverflowError) as exc:
            return {"ok": False, "error": str(exc)}
        rows = []
        for (source, _), items in self._records.items():
            if source != url:
                continue
            for row in items:
                if kind and row["kind"] != kind:
                    continue
                if row["kind"] == "visual":
                    # Do not confuse two isolated samples with coverage of the gap.
                    matches = any(start <= t <= end for t in row["sampled_times"])
                else:
                    matches = row["start_seconds"] <= end and row["end_seconds"] >= start
                if matches:
                    rows.append(row)
        rows.sort(key=lambda row: (row["start_seconds"], row["kind"], row["evidence_ref"]))
        page = rows[offset:offset + limit]
        return {
            "ok": True, "kind": "video_timeline", "url": url, "total": len(rows),
            "offset": offset, "items": page,
            "next_offset": offset + len(page) if offset + len(page) < len(rows) else None,
            "note": "Approximate timing; sampled visual observations do not establish events between frames. "
                    "Use original evidence IDs; absence from this index is not evidence of absence.",
        }


def _excerpt_text(text: str) -> str:
    clean = " ".join(text.split())
    return clean if len(clean) <= 180 else clean[:179] + "…"
