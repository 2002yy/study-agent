"""Thin adapter for the local video-study skill.

Study Agent decides what to read and owns evidence/timeline records. The skill
does the media work (URL metadata/subtitles, bounded sections, frames/crop,
audiotrim, OCR and ASR). This module only passes bounded requests, maps errors
and converts results; it never calls yt-dlp or FFmpeg directly.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

_DEFAULT_SCRIPT = (
    r"C:\Users\Zhang\.config\opencode\skills\z-video-study-webpage\scripts\video_study.py"
)


def _skill_script() -> Path:
    return Path(os.getenv("STUDY_AGENT_VIDEO_STUDY", _DEFAULT_SCRIPT))


def _media_script() -> Path:
    raw = os.getenv("STUDY_AGENT_VIDEO_MEDIA", "")
    if raw:
        return Path(raw)
    return _skill_script().with_name("clip_media.py")


def _python() -> list[str]:
    raw = os.getenv("STUDY_AGENT_VIDEO_PYTHON", "")
    if raw:
        return [raw]
    return ["py", "-3.12"]


def _run_cli(
    operation: str, request: dict[str, Any], *, out_dir: Path | None = None,
    timeout: float,
) -> dict[str, Any]:
    """Call one bounded media operation and parse its JSON reply."""
    script = _media_script()
    if not script.exists():
        return {"ok": False, "error_code": "video_skill_unavailable",
                "error": f"{script.name} is not installed"}
    command = [
        *_python(), str(script), operation,
        "--timeout", f"{max(0.0, float(timeout)):.3f}",
    ]
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        command.extend(["--out-dir", str(out_dir)])
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    try:
        done = subprocess.run(
            command, input=json.dumps(request, ensure_ascii=False),
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=max(1.0, max(0.0, float(timeout)) + 5.0), env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error_code": "video_timeout",
                "error": f"{operation} timed out"}
    raw = (done.stdout or "").strip()
    try:
        data = json.loads(raw)
    except ValueError:
        lines = [line for line in raw.splitlines() if line.strip()]
        try:
            data = json.loads(lines[-1]) if lines else None
        except ValueError:
            data = None
    if not isinstance(data, dict):
        return {"ok": False, "error_code": "video_skill_failed",
                "error": f"media helper returned invalid JSON (exit {done.returncode})"}
    if done.returncode != 0 and data.get("ok") is not False:
        return {"ok": False, "error_code": "video_skill_failed",
                "error": f"media helper exited with {done.returncode}",
                "detail": data}
    return data


def metadata(url: str, *, timeout: float) -> dict[str, Any]:
    return _run_cli("metadata", {"url": url}, timeout=timeout)


def subtitles(
    url: str, kind: str, language: str, out_dir: Path, *, timeout: float,
) -> dict[str, Any]:
    return _run_cli(
        "subtitles", {"url": url, "kind": kind, "language": language},
        out_dir=out_dir, timeout=timeout,
    )


def download_section(
    url: str, work: Path, start: int, seconds: int, *, video: bool,
    visual_height: int | None = None, timeout: float,
) -> dict[str, Any]:
    return _run_cli(
        "download", {
            "url": url, "start_seconds": int(start), "seconds": int(seconds),
            "kind": "video" if video else "audio", "visual_height": visual_height,
        },
        out_dir=work, timeout=timeout,
    )


def frames(request: dict[str, Any], out_dir: Path, *, timeout: float) -> dict[str, Any]:
    return _run_cli("frames", request, out_dir=out_dir, timeout=timeout)


def trim_audio(
    source: Path, out_dir: Path, start: int, seconds: int, *, timeout: float,
) -> dict[str, Any]:
    return _run_cli(
        "trim-audio", {
            "source": str(source), "start_seconds": int(start),
            "seconds": int(seconds),
        },
        out_dir=out_dir, timeout=timeout,
    )


def ocr_transcript(
    video: Path, out_dir: Path, *, timeout: float, interval: float = 3.0,
) -> dict[str, Any]:
    """Read burned-in captions through the skill; no model, no page render."""

    script = _skill_script()
    if not script.exists():
        return {"ok": False, "error_code": "video_ocr_unavailable",
                "error": "video_study.py is not installed"}
    out_dir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    try:
        done = subprocess.run(
            [*_python(), str(script), "--video", str(video), "--out-dir", str(out_dir),
             "--ocr-subtitles", "--ocr-interval", str(interval),
             "--skip-transcribe", "--mock-analysis", "--ocr-engine", "auto"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=max(1, int(timeout)), env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error_code": "video_ocr_timeout",
                "error": "the OCR pipeline timed out"}
    path = out_dir / "transcript-ocr.json"
    if not path.exists():
        return {"ok": False, "error_code": "video_ocr_failed",
                "error": f"OCR produced no transcript (exit {done.returncode})"}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"ok": False, "error_code": "video_ocr_failed",
                "error": "OCR transcript is not valid JSON"}
    segments = []
    for row in data.get("segments") or []:
        if not isinstance(row, dict):
            continue
        text = str(row.get("text") or "").strip()
        if not text:
            continue
        segments.append({
            "start": round(float(row.get("start") or 0), 2),
            "end": round(float(row.get("end") or 0), 2),
            "text": text,
        })
    if not segments:
        return {"ok": False, "error_code": "video_ocr_empty",
                "error": "no burned-in caption was read"}
    return {
        "ok": True,
        "source": "ocr",
        "engine": str(data.get("engine") or ""),
        "segments": segments,
        "text": "\n".join(str(row["text"]) for row in segments),
        "samples": int(data.get("samples") or 0),
        "completeness": data.get("completeness") or {},
        "chart_rows": data.get("chart_rows") or [],
    }
