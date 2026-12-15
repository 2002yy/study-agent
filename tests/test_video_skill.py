"""Adapter boundary for the local video-study media helper."""
from __future__ import annotations

import subprocess
from types import SimpleNamespace

from src.web import video_skill

URL = "https://www.bilibili.com/video/BV1Va4y167wd"


def test_missing_media_helper_is_explicit(monkeypatch, tmp_path):
    monkeypatch.setattr(video_skill, "_media_script", lambda: tmp_path / "clip_media.py")
    result = video_skill.metadata(URL, timeout=1)
    assert result["ok"] is False
    assert result["error_code"] == "video_skill_unavailable"


def test_invalid_helper_json_is_reported(monkeypatch, tmp_path):
    script = tmp_path / "clip_media.py"
    script.write_text("# stub\n", encoding="utf-8")
    monkeypatch.setattr(video_skill, "_media_script", lambda: script)
    monkeypatch.setattr(video_skill.subprocess, "run", lambda *a, **k: SimpleNamespace(
        returncode=0, stdout="not-json", stderr="private",
    ))
    result = video_skill.metadata(URL, timeout=1)
    assert result["ok"] is False
    assert result["error_code"] == "video_skill_failed"
    assert "private" not in str(result)


def test_helper_timeout_is_mapped(monkeypatch, tmp_path):
    script = tmp_path / "clip_media.py"
    script.write_text("# stub\n", encoding="utf-8")
    monkeypatch.setattr(video_skill, "_media_script", lambda: script)
    monkeypatch.setattr(
        video_skill.subprocess, "run",
        lambda *a, **k: (_ for _ in ()).throw(subprocess.TimeoutExpired("py", 1)),
    )
    result = video_skill.metadata(URL, timeout=1)
    assert result["ok"] is False
    assert result["error_code"] == "video_timeout"
