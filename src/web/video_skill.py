"""Thin adapter for the local video-study skill.

Study Agent decides what to read and owns evidence/timeline records. The skill
does the media work (URL metadata/subtitles, bounded sections, frames/crop,
audio trim, OCR and ASR). This module only passes bounded requests, maps errors
and converts results; it never calls yt-dlp or FFmpeg directly.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from threading import Lock
from typing import Any

from src.web.media_interrupt import run_media_process

_DEFAULT_SCRIPT = (
    r"C:\Users\Zhang\.config\opencode\skills\z-video-study-webpage\scripts\video_study.py"
)
EXPECTED_INTERFACE = "clip-media/1"
MIN_INTERFACE_VERSION = 1
REQUIRED_OPERATIONS = frozenset({
    "metadata", "subtitles", "download", "frames", "trim-audio", "ocr",
})
_STATUS_CACHE: dict[tuple[str, int | None, int | None], dict[str, Any]] = {}
_STATUS_LOCK = Lock()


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


def _env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    return env


def _parse_json(stdout: str) -> Any:
    raw = (stdout or "").strip()
    try:
        return json.loads(raw)
    except ValueError:
        lines = [line for line in raw.splitlines() if line.strip()]
        try:
            return json.loads(lines[-1]) if lines else None
        except ValueError:
            return None


def _probe_media_script(script: Path) -> dict[str, Any]:
    base = {
        "script": str(script),
        "interface": "",
        "version": None,
        "operations": [],
        "missing_operations": sorted(REQUIRED_OPERATIONS),
    }
    if not script.exists():
        return {
            **base,
            "ok": False,
            "error_code": "video_skill_unavailable",
            "error": f"{script.name} is not installed",
        }
    try:
        done = run_media_process(
            [*_python(), str(script), "describe"],
            input="", capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=10.0, env=_env(),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired:
        return {
            **base,
            "ok": False,
            "error_code": "video_skill_unavailable",
            "error": "media helper interface probe timed out",
        }
    except OSError as exc:
        return {
            **base,
            "ok": False,
            "error_code": "video_skill_unavailable",
            "error": f"media helper could not start: {type(exc).__name__}",
        }
    data = _parse_json(done.stdout)
    if done.returncode != 0 or not isinstance(data, dict):
        return {
            **base,
            "ok": False,
            "error_code": "video_skill_incompatible",
            "error": "media helper does not expose a describe/version contract",
        }
    operations = [
        str(item) for item in data.get("operations") or []
        if isinstance(item, str)
    ]
    missing = sorted(REQUIRED_OPERATIONS - set(operations))
    interface = str(data.get("interface") or "")
    version = data.get("version")
    base.update({
        "interface": interface,
        "version": version,
        "operations": sorted(set(operations)),
        "missing_operations": missing,
    })
    if (
        interface != EXPECTED_INTERFACE
        or isinstance(version, bool)
        or not isinstance(version, int)
        or version < MIN_INTERFACE_VERSION
    ):
        return {
            **base,
            "ok": False,
            "error_code": "video_skill_incompatible",
            "error": (
                f"media helper interface {interface!r} version {version!r} "
                f"is incompatible with {EXPECTED_INTERFACE}/{MIN_INTERFACE_VERSION}"
            ),
        }
    if missing:
        return {
            **base,
            "ok": False,
            "error_code": "video_skill_incompatible",
            "error": "media helper is missing operations: " + ", ".join(missing),
        }
    return {**base, "ok": True, "error_code": "", "error": ""}


def media_skill_status(*, force: bool = False) -> dict[str, Any]:
    """Return cached interface compatibility for the configured media helper."""
    script = _media_script()
    signature: tuple[str, int | None, int | None]
    try:
        stat = script.stat()
        signature = (str(script.resolve()), stat.st_mtime_ns, stat.st_size)
    except OSError:
        signature = (str(script.resolve()), None, None)
    with _STATUS_LOCK:
        if not force and signature in _STATUS_CACHE:
            return dict(_STATUS_CACHE[signature])
    status = _probe_media_script(script)
    with _STATUS_LOCK:
        _STATUS_CACHE[signature] = status
    return dict(status)


def _run_cli(
    operation: str, request: dict[str, Any], *, out_dir: Path | None = None,
    timeout: float,
) -> dict[str, Any]:
    """Call one bounded media operation and parse its JSON reply."""
    script = _media_script()
    status = media_skill_status()
    if not status.get("ok"):
        return {
            **status,
            "supported_operations": status.get("operations") or [],
        }
    if operation not in status.get("operations", []):
        return {
            "ok": False,
            "error_code": "video_skill_incompatible",
            "error": f"media helper does not support {operation}",
            "interface": status.get("interface"),
            "version": status.get("version"),
            "supported_operations": status.get("operations") or [],
            "missing_operations": [operation],
        }
    command = [
        *_python(), str(script), operation,
        "--timeout", f"{max(0.0, float(timeout)):.3f}",
    ]
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        command.extend(["--out-dir", str(out_dir)])
    try:
        done = run_media_process(
            command, input=json.dumps(request, ensure_ascii=False),
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=max(1.0, max(0.0, float(timeout)) + 5.0), env=_env(),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error_code": "video_timeout",
                "error": f"{operation} timed out"}
    data = _parse_json(done.stdout)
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


def _asr_runtime() -> tuple[str, str]:
    asr_python = os.getenv(
        "STUDY_AGENT_ASR_PYTHON", r"D:\video\tools\envs\asr\Scripts\python.exe",
    )
    script = os.getenv(
        "STUDY_AGENT_SENSEVOICE",
        str(_skill_script().with_name("asr_sensevoice.py")),
    )
    return asr_python, script


def asr_transcript(
    media: Path, work: Path, start: int, *, timeout: float, language: str = "zh",
) -> dict[str, Any]:
    """Transcribe one bounded clip through the skill's SenseVoice script."""
    asr_python, script = _asr_runtime()
    if not Path(asr_python).exists() or not Path(script).exists():
        return {"error_code": "video_asr_unavailable",
                "error": "SenseVoice runtime is not installed"}
    done = run_media_process(
        [asr_python, script, "--video", str(media), "--out-dir", str(work / "asr"),
         "--language", language],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=max(1, int(timeout)), env=_env(),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    transcript = work / "asr" / "transcript-asr.json"
    if not transcript.exists():
        return {"error_code": "video_asr_failed",
                "error": f"SenseVoice produced no transcript (exit {done.returncode})"}
    try:
        rows = json.loads(transcript.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"error_code": "video_asr_failed",
                "error": "SenseVoice transcript is not valid JSON"}
    shifted = []
    for row in rows:
        if isinstance(row, dict) and str(row.get("text") or "").strip():
            shifted.append({
                "start": round(start + float(row.get("start") or 0), 2),
                "end": round(start + float(row.get("end") or 0), 2),
                "text": str(row["text"]).strip(),
            })
    return {"rows": shifted}


def ocr_transcript(
    video: Path, out_dir: Path, *, timeout: float, interval: float = 3.0,
) -> dict[str, Any]:
    """Read burned-in captions through the skill; no model, no page render."""

    result = _run_cli(
        "ocr", {"video": str(video), "interval": float(interval), "engine": "auto"},
        out_dir=out_dir, timeout=timeout,
    )
    if not result.get("ok"):
        raw_code = str(result.get("error_code") or "")
        code = {
            "video_timeout": "video_ocr_timeout",
            "video_ocr_timeout": "video_ocr_timeout",
            "video_skill_unavailable": "video_ocr_unavailable",
            "video_ocr_empty": "video_ocr_empty",
        }.get(raw_code, "video_ocr_failed")
        return {
            "ok": False, "error_code": code,
            "error": str(result.get("error") or "OCR failed"),
        }
    segments = []
    for row in result.get("segments") or []:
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
        "engine": str(result.get("engine") or ""),
        "segments": segments,
        "text": "\n".join(str(row["text"]) for row in segments),
        "samples": int(result.get("samples") or 0),
        "completeness": result.get("completeness") or {},
        "chart_rows": result.get("chart_rows") or [],
    }
