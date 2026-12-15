"""Bounded real frame extraction for a public Bilibili video.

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

VIDEO_FRAMES_TOOL: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "video_frames",
        "description": (
            "Inspect real sampled pictures from one short public Bilibili video window. "
            "Choose 1–6 absolute timestamps within a 60-second interval. The next "
            "model request receives actual images, labelled with requested and clip "
            "time. Samples are not continuous footage and source timing is approximate. "
            "Use one batch per model turn. For precise motion, ask for closer samples; "
            "do not infer unseen inputs or actions."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "timestamps": {
                    "type": "array", "minItems": 1, "maxItems": MAX_FRAMES,
                    "items": {"type": "number", "minimum": 0, "maximum": MAX_MEDIA_START_SECONDS},
                },
            },
            "required": ["url", "timestamps"],
            "additionalProperties": False,
        },
    },
}


def validate_request(arguments: dict[str, Any]) -> tuple[str, list[float]]:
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
    # Keep just the video and requested part. Arbitrary query options must not
    # turn a bounded sampling request into a playlist or another operation.
    url = f"https://www.bilibili.com/video/{bvid}?p={_part(url)}"
    values = arguments.get("timestamps")
    if not isinstance(values, list) or not 1 <= len(values) <= MAX_FRAMES:
        raise ValueError("request 1–6 timestamps")
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in values):
        raise ValueError("timestamps must be numbers")
    times = sorted(set(round(float(v), 3) for v in values))
    if any(not math.isfinite(v) or not 0 <= v <= MAX_MEDIA_START_SECONDS for v in times):
        raise ValueError("timestamp out of range")
    if times[-1] - times[0] > MAX_WINDOW_SECONDS:
        raise ValueError("request separate batches for windows wider than 60 seconds")
    return url, times


def extract_frame(media: Path, target: Path, offset: float, deadline: float) -> bytes:
    """Decode one actual video frame, never a thumbnail or OCR projection."""
    remaining = deadline - time.monotonic()
    if remaining < 1:
        raise TimeoutError("frame deadline exhausted")
    done = _run([
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
        "-ss", f"{offset:.3f}", "-i", str(media), "-map", "0:v:0",
        "-frames:v", "1", "-vf", "scale=640:480:force_original_aspect_ratio=decrease",
        "-q:v", "5", "-y", str(target),
    ], remaining)
    if done.returncode or not target.exists():
        raise ValueError("no frame at the requested clip offset")
    if target.stat().st_size > MAX_FRAME_BYTES:
        raise ValueError("frame exceeds image size limit")
    data = target.read_bytes()
    if not data.startswith(b"\xff\xd8") or not data.endswith(b"\xff\xd9"):
        raise ValueError("invalid JPEG frame")
    return data


def read_frames(arguments: dict[str, Any], deadline: float) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Return small provenance metadata and image bytes separately.

    Images are process-local and never inserted into the persisted tool result.
    The source clip and temporary pictures are deleted even on partial failure.
    """
    try:
        url, times = validate_request(arguments)
    except (ValueError, OverflowError) as exc:
        return {"ok": False, "error": str(exc), "error_code": "frame_request_invalid"}, {}
    start = int(times[0])
    seconds = max(15, math.ceil(times[-1] - start) + 2)
    identity = hashlib.sha256(repr((url, times)).encode()).hexdigest()[:20]
    work = new_media_work(_cache_root() / ("frames-" + identity))
    images: dict[str, bytes] = {}
    frames = []
    failures = []
    try:
        download = _download_section(url, work, start, seconds, video=True, deadline=deadline)
        if "error_code" in download:
            return {"ok": False, "url": url, **download}, {}
        for index, requested in enumerate(times):
            offset = requested - start
            try:
                data = extract_frame(download["path"], work / f"frame-{index}.jpg", offset, deadline)
            except (OSError, ValueError, TimeoutError, subprocess.SubprocessError) as exc:
                failures.append({"requested_seconds": requested, "error": type(exc).__name__})
                continue
            digest = hashlib.sha256(data).hexdigest()
            frame_id = "F" + hashlib.sha256(
                repr((url, requested, digest)).encode()
            ).hexdigest()[:20]
            images[frame_id] = data
            frames.append({
                "frame_id": frame_id, "requested_seconds": requested,
                "clip_offset_seconds": offset, "sha256": digest,
                "mime_type": "image/jpeg",
            })
        return {
            "ok": bool(frames), "kind": "video_frames", "url": url,
            "frames": frames, "failed": failures,
            "scope": {"clip_requested_start": start, "clip_seconds": seconds,
                      "source_time_accuracy": "approximate", "sampled_only": True},
            "method": "ffmpeg_sampled_frames",
            "delivery": "queued_for_visual_model" if frames else "no_frames",
        }, images
    except (OSError, ValueError, TimeoutError, subprocess.SubprocessError) as exc:
        return {"ok": False, "url": url, "error": type(exc).__name__, "error_code": "frame_read_failed"}, {}
    finally:
        shutil.rmtree(work, ignore_errors=True)
