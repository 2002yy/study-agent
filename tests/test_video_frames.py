"""Regression checks for actual-frame research, without network or paid models."""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.tools.research_visual import VisualWorkspace, visual_model_enabled
from src.web import video_frames
from src.web.tool_evidence import admit_tool_evidence
from src.web.answer_evidence import assemble_answer_evidence


URL = "https://www.bilibili.com/video/BV1Va4y167wd?p=1"
DATA = b"\xff\xd8test-frame\xff\xd9"
DIGEST = hashlib.sha256(DATA).hexdigest()
FRAME = "F" + "a" * 20


def fake_reader(arguments, deadline):
    return {
        "ok": True, "url": URL, "kind": "video_frames",
        "frames": [{"frame_id": FRAME, "sha256": DIGEST,
                    "requested_seconds": 5400.5, "clip_offset_seconds": .5,
                    "mime_type": "image/jpeg"}],
        "scope": {"sampled_only": True, "source_time_accuracy": "approximate"},
        "delivery": "queued_for_visual_model",
    }, {FRAME: DATA}


def test_frame_request_preserves_long_fractional_time_and_canonical_part():
    url, times = video_frames.validate_request(
        {"url": URL.replace("p=1", "p=2&tracking=123"), "timestamps": [5400.5, 5400.2, 5400.5]}
    )
    assert url.endswith("?p=2")
    assert times == [5400.2, 5400.5]
    for bad in ([float("nan")], [True], [0, 61], [-1], [86401]):
        with pytest.raises(ValueError):
            video_frames.validate_request({"url": URL, "timestamps": bad})
    with pytest.raises(ValueError):
        video_frames.validate_request({"url": "http://localhost/video/BV1Va4y167wd", "timestamps": [0]})


def test_frame_notes_require_successful_image_delivery_and_are_labelled():
    workspace = VisualWorkspace(enabled=True, reader=fake_reader)
    args = {"frame_ids": [FRAME], "observation": "A blue ball is visible", "uncertainty": "Motion between frames is unknown."}
    assert not workspace.note(args)["ok"]
    result = workspace.sample({"url": URL, "timestamps": [5400.5]}, time.monotonic() + 20)
    assert not workspace.note(args)["ok"]
    messages = workspace.messages()
    image_parts = [part for part in messages[0]["content"] if part["type"] == "image_url"]
    assert image_parts[0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert "base64" not in json.dumps(result)
    assert not workspace.sample({}, time.monotonic() + 20)["ok"]
    workspace.acknowledge_delivery()
    assert workspace.messages() == []
    note = workspace.note(args)
    assert note["ok"] and note["frames"][0]["sha256"] == DIGEST
    assert result["delivery"] == "model_received"
    calls = [
        {"name": "video_frames", "arguments": {}, "result": result},
        {"name": "research_visual_note", "arguments": args, "result": note},
    ]
    admitted, _ = admit_tool_evidence(calls, require_discovery=False)
    assert [call["name"] for call in admitted] == ["research_visual_note"]
    context = assemble_answer_evidence(admitted)
    assert "A blue ball is visible" in context
    assert "不是视频原话" in context and "近似" in context
    assert admit_tool_evidence(calls[1:], require_discovery=False)[0] == []
    result["delivery"] = "queued_for_visual_model"
    assert admit_tool_evidence(calls, require_discovery=False)[0] == []


def test_vision_requires_exact_explicit_model_opt_in(monkeypatch):
    monkeypatch.setenv("WEB_RESEARCH_VISION_ENABLED", "1")
    monkeypatch.delenv("WEB_RESEARCH_VISION_MODEL", raising=False)
    monkeypatch.setattr("src.llm_client.get_provider_settings", lambda: SimpleNamespace(profile_name="local"))
    monkeypatch.setattr("src.llm_client.get_model_name", lambda _: "qwen-vision")
    assert not visual_model_enabled("flash")
    monkeypatch.setenv("WEB_RESEARCH_VISION_MODEL", "local:qwen-vision")
    assert visual_model_enabled("flash")
    monkeypatch.setenv("WEB_RESEARCH_VISION_MODEL", "openai:qwen-vision")
    assert not visual_model_enabled("flash")
    assert not VisualWorkspace().sample({}, time.monotonic() + 20)["ok"]


def test_frame_reader_keeps_partial_failures_and_cleans_work(monkeypatch, tmp_path):
    monkeypatch.setattr(video_frames, "_cache_root", lambda: tmp_path)
    def download(url, work, start, seconds, **kwargs):
        assert start == 5400
        path = work / "clip.mp4"
        path.write_bytes(b"fixture")
        return {"path": path}
    def extract(media, target, offset, deadline):
        if offset > 1:
            raise ValueError("no frame")
        return DATA
    monkeypatch.setattr(video_frames, "_download_section", download)
    monkeypatch.setattr(video_frames, "extract_frame", extract)
    result, images = video_frames.read_frames(
        {"url": URL, "timestamps": [5400.5, 5402]}, time.monotonic() + 20
    )
    assert result["ok"] and len(images) == 1
    assert result["frames"][0]["requested_seconds"] == 5400.5
    assert result["failed"][0]["requested_seconds"] == 5402
    assert not list(tmp_path.glob("*.work-*"))


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="local ffmpeg unavailable")
def test_extract_frame_reads_different_actual_frames(tmp_path):
    clip = tmp_path / "clip.mp4"
    subprocess.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", "color=c=red:s=160x120:r=10:d=1",
        "-f", "lavfi", "-i", "color=c=blue:s=160x120:r=10:d=1",
        "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[out]",
        "-map", "[out]", "-c:v", "mpeg4", str(clip),
    ], check=True, timeout=20)
    first = video_frames.extract_frame(clip, tmp_path / "first.jpg", .3, time.monotonic() + 20)
    second = video_frames.extract_frame(clip, tmp_path / "second.jpg", 1.3, time.monotonic() + 20)
    assert first.startswith(b"\xff\xd8") and second.startswith(b"\xff\xd8")
    assert first != second
