"""Regression checks for actual-frame research, without network or paid models."""
from __future__ import annotations

import hashlib
import json
import time
from types import SimpleNamespace

import pytest

from src.tools.research_visual import VisualWorkspace, visual_model_enabled
from src.web import video_frames, video_skill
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
    seen = {}

    def fake_frames(request, out_dir, *, timeout):
        seen["request"] = request
        path = out_dir / "frame-0.jpg"
        path.write_bytes(DATA)
        return {
            "ok": True,
            "frames": [{
                "requested_seconds": 5400.5, "clip_offset_seconds": .5,
                "clip_requested_start": 5400, "sha256": DIGEST,
                "mime_type": "image/jpeg", "view": "overview", "crop": None,
                "file": str(path),
            }],
            "failed": [{"requested_seconds": 5402, "error": "ValueError"}],
            "windows": [{"clip_requested_start": 5400, "clip_seconds": 15}],
        }

    monkeypatch.setattr(video_skill, "frames", fake_frames)
    result, images = video_frames.read_frames(
        {"url": URL, "timestamps": [5400.5, 5402]}, time.monotonic() + 20
    )
    assert seen["request"]["url"] == URL
    assert seen["request"]["times"] == [5400.5, 5402.0]
    assert result["ok"] and len(images) == 1
    frame = result["frames"][0]
    assert frame["requested_seconds"] == 5400.5
    assert frame["sha256"] == DIGEST
    assert frame["clip_offset_seconds"] == .5
    assert frame["frame_id"] in images
    assert result["failed"] == [{"requested_seconds": 5402, "error": "ValueError"}]
    assert result["scope"]["sampled_only"] is True
    assert result["scope"]["windows"] == [{"clip_requested_start": 5400, "clip_seconds": 15}]
    assert not list(tmp_path.glob("*.work-*"))


def test_sparse_scan_and_bounds_are_validated_in_the_adapter():
    plan = video_frames.build_frame_plan({
        "url": URL, "start_seconds": 0, "end_seconds": 1800, "sample_count": 6,
    })
    assert plan.sampling == "uniform_scan"
    assert plan.times == [0, 360, 720, 1080, 1440, 1800]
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

    def fake_frames(request, out_dir, *, timeout):
        assert request["view"] == "detail"
        assert request["crop"] == {"x": .5, "y": 0, "width": .5, "height": .5}
        paths = []
        for index, requested in ((0, 0), (1, 1200)):
            path = out_dir / f"frame-{index}.jpg"
            path.write_bytes(DATA)
            paths.append({
                "requested_seconds": requested, "clip_offset_seconds": 0.0,
                "clip_requested_start": requested, "sha256": DIGEST,
                "mime_type": "image/jpeg", "view": "detail",
                "crop": {"x": .5, "y": 0, "width": .5, "height": .5},
                "file": str(path),
            })
        return {
            "ok": True, "frames": paths,
            "failed": [{"requested_seconds": 600, "error": "video_no_media"}],
            "windows": [
                {"clip_requested_start": 0, "clip_seconds": 15},
                {"clip_requested_start": 600, "clip_seconds": 15},
                {"clip_requested_start": 1200, "clip_seconds": 15},
            ],
        }

    monkeypatch.setattr(video_skill, "frames", fake_frames)
    result, images = video_frames.read_frames({
        "url": URL, "timestamps": [0, 600, 1200],
        "view": "detail", "crop": {"x": .5, "y": 0, "width": .5, "height": .5},
    }, time.monotonic() + 30)
    assert result["ok"] and len(images) == 2
    assert [f["requested_seconds"] for f in result["frames"]] == [0.0, 1200.0]
    assert result["failed"] == [{"requested_seconds": 600, "error": "video_no_media"}]
    assert result["scope"]["sampled_only"]
    assert len(result["scope"]["windows"]) == 3
    assert result["frames"][1]["clip_requested_start"] == 1200
    assert not list(tmp_path.glob("*.work-*"))


def test_missing_media_skill_fails_loudly_and_cleans_work(monkeypatch, tmp_path):
    monkeypatch.setattr(video_frames, "_cache_root", lambda: tmp_path)
    monkeypatch.setattr(video_skill, "frames", lambda *a, **k: {
        "ok": False, "error_code": "video_skill_unavailable",
        "error": "clip_media.py is not installed",
    })
    result, images = video_frames.read_frames(
        {"url": URL, "timestamps": [0]}, time.monotonic() + 20,
    )
    assert not result["ok"]
    assert result["error_code"] == "video_skill_unavailable"
    assert result["delivery"] == "no_frames"
    assert images == {}
    assert not list(tmp_path.glob("*.work-*"))
