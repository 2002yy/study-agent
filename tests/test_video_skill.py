"""Adapter boundary and interface contract for the local video-study skill."""
from __future__ import annotations

import json
import subprocess
from types import SimpleNamespace

from src.web import video_skill

URL = "https://www.bilibili.com/video/BV1Va4y167wd"
OPERATIONS = [
    "metadata", "subtitles", "download", "frames", "trim-audio", "ocr",
]


def _describe(operations=None, *, interface="clip-media/1", version=1):
    return json.dumps({
        "ok": True, "interface": interface, "version": version,
        "operations": OPERATIONS if operations is None else operations,
    })


def _script(tmp_path):
    script = tmp_path / "clip_media.py"
    script.write_text("# stub\n", encoding="utf-8")
    return script


def test_missing_media_helper_is_explicit(monkeypatch, tmp_path):
    monkeypatch.setattr(video_skill, "_media_script", lambda: tmp_path / "clip_media.py")
    result = video_skill.metadata(URL, timeout=1)
    assert result["ok"] is False
    assert result["error_code"] == "video_skill_unavailable"
    assert sorted(result["missing_operations"]) == sorted(OPERATIONS)


def test_incompatible_interface_version_is_reported(monkeypatch, tmp_path):
    script = _script(tmp_path)
    monkeypatch.setattr(video_skill, "_media_script", lambda: script)
    monkeypatch.setattr(video_skill.subprocess, "run", lambda *a, **k: SimpleNamespace(
        returncode=0, stdout=_describe(interface="clip-media/99", version=2), stderr="",
    ))
    status = video_skill.media_skill_status(force=True)
    assert status["ok"] is False
    assert status["error_code"] == "video_skill_incompatible"
    assert status["interface"] == "clip-media/99"
    assert status["version"] == 2


def test_missing_capability_is_diagnosed(monkeypatch, tmp_path):
    script = _script(tmp_path)
    monkeypatch.setattr(video_skill, "_media_script", lambda: script)
    monkeypatch.setattr(video_skill.subprocess, "run", lambda *a, **k: SimpleNamespace(
        returncode=0, stdout=_describe(OPERATIONS[:-1]), stderr="",
    ))
    status = video_skill.media_skill_status(force=True)
    assert status["ok"] is False
    assert status["error_code"] == "video_skill_incompatible"
    assert status["missing_operations"] == ["ocr"]
    assert "ocr" in status["error"]


def test_old_helper_without_describe_is_incompatible(monkeypatch, tmp_path):
    script = _script(tmp_path)
    monkeypatch.setattr(video_skill, "_media_script", lambda: script)
    monkeypatch.setattr(video_skill.subprocess, "run", lambda *a, **k: SimpleNamespace(
        returncode=2, stdout="", stderr="unrecognized arguments: describe",
    ))
    status = video_skill.media_skill_status(force=True)
    assert status["error_code"] == "video_skill_incompatible"
    assert "unrecognized arguments" not in json.dumps(status)


def test_invalid_helper_json_is_reported(monkeypatch, tmp_path):
    script = _script(tmp_path)
    monkeypatch.setattr(video_skill, "_media_script", lambda: script)

    def fake_run(args, **kwargs):
        if "describe" in args:
            return SimpleNamespace(returncode=0, stdout=_describe(), stderr="")
        return SimpleNamespace(returncode=0, stdout="not-json", stderr="private")

    monkeypatch.setattr(video_skill.subprocess, "run", fake_run)
    result = video_skill.metadata(URL, timeout=1)
    assert result["ok"] is False
    assert result["error_code"] == "video_skill_failed"
    assert "private" not in str(result)


def test_helper_timeout_is_mapped(monkeypatch, tmp_path):
    script = _script(tmp_path)
    monkeypatch.setattr(video_skill, "_media_script", lambda: script)

    def fake_run(args, **kwargs):
        if "describe" in args:
            return SimpleNamespace(returncode=0, stdout=_describe(), stderr="")
        raise subprocess.TimeoutExpired("py", 1)

    monkeypatch.setattr(video_skill.subprocess, "run", fake_run)
    result = video_skill.metadata(URL, timeout=1)
    assert result["ok"] is False
    assert result["error_code"] == "video_timeout"


def test_asr_transcript_missing_runtime_is_explicit(monkeypatch, tmp_path):
    monkeypatch.setenv("STUDY_AGENT_ASR_PYTHON", str(tmp_path / "missing-python.exe"))
    monkeypatch.setenv("STUDY_AGENT_SENSEVOICE", str(tmp_path / "missing-asr.py"))
    result = video_skill.asr_transcript(
        tmp_path / "clip.mp4", tmp_path, 10, timeout=5, language="auto",
    )
    assert result["error_code"] == "video_asr_unavailable"


def test_ocr_transcript_converts_skill_rows(monkeypatch, tmp_path):
    monkeypatch.setattr(video_skill, "_run_cli", lambda op, request, **kw: {
        "ok": True, "engine": "rapidocr",
        "segments": [
            {"start": 1.234, "end": 2.345, "text": "  Add node  "},
            {"start": 3, "end": 4, "text": "   "},
        ],
        "text": "Add node", "samples": 5,
        "completeness": {"actual_samples": 5}, "chart_rows": 0,
    })
    result = video_skill.ocr_transcript(tmp_path / "clip.mp4", tmp_path, timeout=10)
    assert result["ok"] is True
    assert result["source"] == "ocr"
    assert result["engine"] == "rapidocr"
    assert result["segments"] == [{"start": 1.23, "end": 2.35, "text": "Add node"}]
    assert result["text"] == "Add node"
    assert result["samples"] == 5


def test_ocr_failure_codes_are_mapped(monkeypatch, tmp_path):
    for raw, expected in (
        ("video_timeout", "video_ocr_timeout"),
        ("video_ocr_timeout", "video_ocr_timeout"),
        ("video_skill_unavailable", "video_ocr_unavailable"),
        ("skill_internal_error", "video_ocr_failed"),
    ):
        monkeypatch.setattr(video_skill, "_run_cli", lambda op, request, **kw: {
            "ok": False, "error_code": raw, "error": "failed",
        })
        result = video_skill.ocr_transcript(tmp_path / "clip.mp4", tmp_path, timeout=10)
        assert result["error_code"] == expected
    monkeypatch.setattr(video_skill, "_run_cli", lambda op, request, **kw: {
        "ok": True, "engine": "rapidocr", "segments": [], "text": "",
    })
    empty = video_skill.ocr_transcript(tmp_path / "clip.mp4", tmp_path, timeout=10)
    assert empty["error_code"] == "video_ocr_empty"
