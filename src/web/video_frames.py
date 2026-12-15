"""Multi-scale real frame extraction for a public Bilibili video.

Separate from ASR/OCR: silent video is valid. Frames are sampled, not a
continuous motion record. The requested clip start is an approximate source
time because the downloader may cut at a nearby keyframe.
"""
from __future__ import annotations

import hashlib
import math
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from src.web.media_cache import new_media_work
from src.web.read_budget import MAX_MEDIA_START_SECONDS
from src.web.tool_evidence import _public_url
from src.web.video_read import _bvid, _cache_root, _download_section, _part, _run

MAX_FRAMES = 6
MAX_WINDOW_SECONDS = 60
MAX_FRAME_BYTES = 120_000
MAX_DETAIL_FRAME_BYTES = 400_000
MAX_GROUP_GAP_SECONDS = 15

VIDEO_FRAMES_TOOL: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "video_frames",
        "description": (
            "Inspect real pictures from a public Bilibili video. Choose 1–6 absolute "
            "timestamps anywhere in the video, or scan a range evenly with start_seconds, "
            "end_seconds and sample_count. Distant timestamps use separate short clips. "
            "Start with overview; zoom into a few seconds with closer timestamps, or "
            "use detail and an optional normalized crop for small UI or code. "
            "Images are discrete samples, source times approximate, not continuous motion. "
            "Use one batch per model turn. Do not infer unseen inputs or actions."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "timestamps": {
                    "type": "array", "minItems": 1, "maxItems": MAX_FRAMES,
                    "items": {"type": "number", "minimum": 0, "maximum": MAX_MEDIA_START_SECONDS},
                },
                "start_seconds": {"type": "number", "minimum": 0, "maximum": MAX_MEDIA_START_SECONDS},
                "end_seconds": {"type": "number", "minimum": 0, "maximum": MAX_MEDIA_START_SECONDS},
                "sample_count": {"type": "integer", "minimum": 2, "maximum": MAX_FRAMES},
                "view": {"type": "string", "enum": ["overview", "detail"]},
                "crop": {
                    "type": "object",
                    "description": "Optional region in original frame coordinates normalized to 0–1; crop before resizing.",
                    "properties": {
                        name: {"type": "number", "minimum": 0, "maximum": 1}
                        for name in ("x", "y", "width", "height")
                    },
                    "required": ["x", "y", "width", "height"],
                    "additionalProperties": False,
                },
            },
            "required": ["url"],
            "additionalProperties": False,
        },
    },
}


@dataclass(frozen=True)
class FramePlan:
    url: str
    times: list[float]
    view: str
    crop: dict[str, float] | None
    sampling: str


def _number(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("numeric values required")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("finite numeric values required")
    return number


def build_frame_plan(arguments: dict[str, Any]) -> FramePlan:
    try:
        url = _public_url(arguments.get("url"))
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        path = parsed.path
    except ValueError:
        url, host, path = "", "", ""
    bvid = _bvid(path)
    if not url or not bvid or host not in {"bilibili.com", "www.bilibili.com", "m.bilibili.com"} or not path.startswith("/video/"):
        raise ValueError("only public Bilibili video URLs are supported for frame extraction")
    url = f"https://www.bilibili.com/video/{bvid}?p={_part(url)}"
    range_keys = {"start_seconds", "end_seconds", "sample_count"}
    if "timestamps" in arguments:
        if range_keys.intersection(arguments):
            raise ValueError("choose timestamps or a scan range, not both")
        values = arguments.get("timestamps")
        if not isinstance(values, list) or not 1 <= len(values) <= MAX_FRAMES:
            raise ValueError("request 1–6 timestamps")
        raw_times = [_number(v) for v in values]
        sampling = "explicit"
    else:
        if not range_keys.issubset(arguments):
            raise ValueError("supply timestamps or start_seconds, end_seconds and sample_count")
        begin = _number(arguments["start_seconds"])
        end = _number(arguments["end_seconds"])
        count = arguments["sample_count"]
        if type(count) is not int or not 2 <= count <= MAX_FRAMES or end <= begin:
            raise ValueError("scan requires an increasing range and 2–6 samples")
        raw_times = [begin + (end - begin) * i / (count - 1) for i in range(count)]
        sampling = "uniform_scan"
    if any(not 0 <= v <= MAX_MEDIA_START_SECONDS for v in raw_times):
        raise ValueError("timestamp out of range")
    times = sorted(set(round(v, 3) for v in raw_times))
    view = arguments.get("view", "overview")
    if view not in ("overview", "detail"):
        raise ValueError("view must be overview or detail")
    crop = None
    if "crop" in arguments:
        region = arguments["crop"]
        if not isinstance(region, dict) or set(region) != {"x", "y", "width", "height"}:
            raise ValueError("crop requires x, y, width and height")
        crop = {key: _number(region[key]) for key in ("x", "y", "width", "height")}
        x, y, w, h = (crop[key] for key in ("x", "y", "width", "height"))
        if x < 0 or y < 0 or w < .02 or h < .02 or x + w > 1.000000001 or y + h > 1.000000001:
            raise ValueError("crop must stay inside the frame and cover at least 2% in each dimension")
    return FramePlan(url, times, view, crop, sampling)


def validate_request(arguments: dict[str, Any]) -> tuple[str, list[float]]:
    plan = build_frame_plan(arguments)
    return plan.url, plan.times


def sample_groups(times: list[float]) -> list[list[float]]:
    """Bound download length; a sparse scan never downloads the entire gap."""
    groups: list[list[float]] = []
    for timestamp in times:
        if (not groups or timestamp - groups[-1][0] > MAX_WINDOW_SECONDS
                or timestamp - groups[-1][-1] > MAX_GROUP_GAP_SECONDS):
            groups.append([timestamp])
        else:
            groups[-1].append(timestamp)
    return groups


def frame_filter(view: str, crop: dict[str, float] | None) -> str:
    width, height = (1280, 960) if view == "detail" else (640, 480)
    filters = []
    if crop is not None:
        # Crop on decoded source pixels, before scale. Exact ROI is rounded
        # by FFmpeg to pixel/chroma boundaries, not an invented new image.
        x, y, w, h = (crop[key] for key in ("x", "y", "width", "height"))
        filters.append(f"crop=iw*{w:.8f}:ih*{h:.8f}:iw*{x:.8f}:ih*{y:.8f}")
    filters.append(
        f"scale=w='min(iw,{width})':h='min(ih,{height})':force_original_aspect_ratio=decrease"
    )
    return ",".join(filters)


def extract_frame(
    media: Path, target: Path, offset: float, deadline: float, *,
    view: str = "overview", crop: dict[str, float] | None = None,
) -> bytes:
    """Decode one actual video frame, never a thumbnail or OCR projection."""
    remaining = deadline - time.monotonic()
    if remaining < 1:
        raise TimeoutError("frame deadline exhausted")
    done = _run([
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
        "-ss", f"{offset:.3f}", "-i", str(media), "-map", "0:v:0",
        "-frames:v", "1", "-vf", frame_filter(view, crop),
        "-q:v", "5", "-y", str(target),
    ], remaining)
    if done.returncode or not target.exists():
        raise ValueError("no frame at the requested clip offset")
    max_bytes = MAX_DETAIL_FRAME_BYTES if view == "detail" else MAX_FRAME_BYTES
    if target.stat().st_size > max_bytes:
        raise ValueError("frame exceeds image size limit")
    data = target.read_bytes()
    if not data.startswith(b"\xff\xd8") or not data.endswith(b"\xff\xd9"):
        raise ValueError("invalid JPEG frame")
    return data


def read_frames(arguments: dict[str, Any], deadline: float) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Sample bounded clips independently; preserve partial failures and provenance."""
    try:
        plan = build_frame_plan(arguments)
    except (ValueError, OverflowError) as exc:
        return {"ok": False, "error": str(exc), "error_code": "frame_request_invalid"}, {}
    url, times = plan.url, plan.times
    identity = hashlib.sha256(repr(plan).encode()).hexdigest()[:20]
    work = new_media_work(_cache_root() / ("frames-" + identity))
    images: dict[str, bytes] = {}
    frames: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    windows: list[dict[str, Any]] = []
    try:
        for group_index, group in enumerate(sample_groups(times)):
            start = int(group[0])
            seconds = max(15, math.ceil(group[-1] - start) + 2)
            window = {"clip_requested_start": start, "clip_seconds": seconds}
            windows.append(window)
            section = work / f"window-{group_index}"
            section.mkdir()
            if deadline - time.monotonic() < 1:
                failures.extend({"requested_seconds": t, "error": "deadline"} for t in group)
                continue
            try:
                download = _download_section(
                    url, section, start, seconds, video=True, deadline=deadline,
                    visual_height=1080 if plan.view == "detail" else 480,
                )
                if "error_code" in download:
                    failures.extend({"requested_seconds": t, "error": str(download["error_code"])} for t in group)
                    continue
                for index, requested in enumerate(group):
                    offset = requested - start
                    try:
                        options: dict[str, Any] = {} if plan.view == "overview" and plan.crop is None else {
                            "view": plan.view, "crop": plan.crop,
                        }
                        data = extract_frame(download["path"], section / f"frame-{index}.jpg", offset, deadline, **options)
                    except (OSError, ValueError, TimeoutError, subprocess.SubprocessError) as exc:
                        failures.append({"requested_seconds": requested, "error": type(exc).__name__})
                        continue
                    digest = hashlib.sha256(data).hexdigest()
                    frame_id = "F" + hashlib.sha256(
                        repr((url, requested, digest, plan.view, plan.crop)).encode()
                    ).hexdigest()[:20]
                    images[frame_id] = data
                    frames.append({
                        "frame_id": frame_id, "requested_seconds": requested,
                        "clip_offset_seconds": offset, "clip_requested_start": start,
                        "sha256": digest, "mime_type": "image/jpeg",
                        "view": plan.view, "crop": plan.crop,
                    })
            except (OSError, ValueError, TimeoutError, subprocess.SubprocessError) as exc:
                failures.extend(
                    {"requested_seconds": t, "error": type(exc).__name__} for t in group
                    if not any(f["requested_seconds"] == t for f in frames + failures)
                )
            finally:
                shutil.rmtree(section, ignore_errors=True)
        scope: dict[str, Any] = {
            "windows": windows, "sampling": plan.sampling,
            "requested_timestamps": times, "source_time_accuracy": "approximate",
            "sampled_only": True, "view": plan.view, "crop": plan.crop,
        }
        if len(windows) == 1:
            scope.update(windows[0])
        return {
            "ok": bool(frames), "kind": "video_frames", "url": url,
            "frames": frames, "failed": failures, "scope": scope,
            "method": "ffmpeg_sampled_frames",
            "delivery": "queued_for_visual_model" if frames else "no_frames",
        }, images
    finally:
        shutil.rmtree(work, ignore_errors=True)
