"""Regression checks for actual-frame research, without network or paid models."""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import time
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
    for bad in ([float("nan")], [True], [-1], [86401]):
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


def test_sparse_scan_and_dense_samples_use_bounded_windows():
    plan = video_frames.build_frame_plan({
        "url": URL, "start_seconds": 0, "end_seconds": 1800, "sample_count": 6,
    })
    assert plan.sampling == "uniform_scan"
    assert plan.times == [0, 360, 720, 1080, 1440, 1800]
    assert video_frames.sample_groups(plan.times) == [[t] for t in plan.times]
    assert video_frames.sample_groups([5, 5.1, 5.3, 7, 300]) == [[5, 5.1, 5.3, 7], [300]]
    assert video_frames.validate_request({"url": URL, "timestamps": [0, 61]})[1] == [0, 61]


@pytest.mark.parametrize("args", [
    {"timestamps": [1], "start_seconds": 0, "end_seconds": 2, "sample_count": 2},
    {"start_seconds": 2, "end_seconds": 1, "sample_count": 2},
    {"start_seconds": 0, "end_seconds": 1, "sample_count": True},
    {"timestamps": [1], "view": "unknown"},
    {"timestamps": [1], "crop": {"x": .9, "y": 0, "width": .2, "height": .5}},
    {"timestamps": [1], "crop": {"x": 0, "y": 0, "width": 0, "height": .5}},
])
def test_invalid_multiscale_request_is_rejected(args):
    with pytest.raises(ValueError):
        video_frames.build_frame_plan({"url": URL, **args})


def test_sparse_read_preserves_success_after_a_failed_window(monkeypatch, tmp_path):
    monkeypatch.setattr(video_frames, "_cache_root", lambda: tmp_path)
    calls = []
    def download(url, work, start, seconds, **kwargs):
        calls.append((start, seconds, kwargs["visual_height"]))
        if start == 600:
            return {"error_code": "video_no_media"}
        path = work / "clip.mp4"
        path.write_bytes(b"fixture")
        return {"path": path}
    def extract(media, target, offset, deadline, **kwargs):
        assert kwargs["view"] == "detail"
        assert kwargs["crop"] == {"x": .5, "y": 0, "width": .5, "height": .5}
        return DATA
    monkeypatch.setattr(video_frames, "_download_section", download)
    monkeypatch.setattr(video_frames, "extract_frame", extract)
    result, images = video_frames.read_frames({
        "url": URL, "timestamps": [0, 600, 1200],
        "view": "detail", "crop": {"x": .5, "y": 0, "width": .5, "height": .5},
    }, time.monotonic() + 30)
    assert calls == [(0, 15, 1080), (600, 15, 1080), (1200, 15, 1080)]
    assert result["ok"] and len(images) == 2
    assert [f["requested_seconds"] for f in result["frames"]] == [0, 1200]
    assert result["failed"] == [{"requested_seconds": 600, "error": "video_no_media"}]
    assert result["scope"]["sampled_only"]
    assert len(result["scope"]["windows"]) == 3
    assert result["frames"][1]["clip_requested_start"] == 1200
    assert not list(tmp_path.glob("*.work-*"))


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="local media tools unavailable")
def test_crop_is_taken_from_source_before_resize(tmp_path):
    clip = tmp_path / "split.mp4"
    subprocess.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", "color=c=red:s=320x240:r=1:d=2",
        "-vf", "drawbox=x=160:y=0:w=160:h=240:color=blue:t=fill",
        "-c:v", "mpeg4", str(clip),
    ], check=True, timeout=20)
    images = []
    for name, x in (("left", 0.0), ("right", .5)):
        data = video_frames.extract_frame(
            clip, tmp_path / f"{name}.jpg", 0, time.monotonic() + 20,
            view="detail", crop={"x": x, "y": 0, "width": .5, "height": 1},
        )
        images.append(data)
    assert images[0] != images[1]
    # Both regions are 160x240 source pixels, not an upscaled full frame.
    for name in ("left", "right"):
        out = subprocess.run([
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height", "-of", "csv=p=0",
            str(tmp_path / f"{name}.jpg"),
        ], check=True, capture_output=True, text=True, timeout=20)
        assert out.stdout.strip() == "160,240"
