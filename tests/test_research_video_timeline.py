"""Cross-modal video navigation without provider calls."""
from __future__ import annotations

import time

from src.tools.research_budget import AutonomousBudget, AutonomousToolBudget
from src.tools.research_video_timeline import VideoTimeline

URL = "https://www.bilibili.com/video/BV1Va4y167wd?p=1"
READ = {
    "ok": True, "kind": "video", "url": URL, "read_id": "R01",
    "read_usable": True, "method": "subtitle", "transcript": [
        {"start": 10, "end": 12, "text": "speaker describes an action"},
        {"start": 40, "end": 42, "text": "later speech"},
    ],
    "ocr": {"ok": True, "segments": [
        {"start": 11, "end": 11.5, "text": "HUD caption"},
    ]},
}
NOTE = {
    "ok": True, "url": URL, "observation_id": "V" + "a" * 20,
    "content": "Two sampled views", "uncertainty": "No intervening frames",
    "frames": [
        {"requested_seconds": 10, "view": "overview"},
        {"requested_seconds": 40, "view": "detail",
         "crop": {"x": .5, "y": 0, "width": .5, "height": .5}},
    ],
}


def test_timeline_aligns_modalities_and_preserves_discrete_scope():
    timeline = VideoTimeline()
    timeline.record("web_read", READ)
    timeline.record("research_visual_note", NOTE)
    timeline.record("web_read", READ)
    page = timeline.inspect({"url": URL, "start_seconds": 10, "end_seconds": 12})
    assert page["total"] == 3
    assert {row["kind"] for row in page["items"]} == {"transcript", "ocr", "visual"}
    assert {row["evidence_ref"] for row in page["items"]} == {"R01", NOTE["observation_id"]}
    visual = next(row for row in page["items"] if row["kind"] == "visual")
    assert visual["sampled_times"] == [10, 40]
    assert visual["sampled_only"] and visual["views"][1]["crop"]["x"] == .5
    gap = timeline.inspect({"url": URL, "start_seconds": 20, "end_seconds": 30})
    assert gap["total"] == 0
    assert timeline.inspect({"url": URL.replace("p=1", "p=2")})["total"] == 0
    first = timeline.inspect({"url": URL, "limit": 1})
    assert first["next_offset"] == 1
    assert timeline.inspect({"url": URL, "kind": "ocr"})["total"] == 1


def test_timeline_seed_and_navigation_do_not_perform_new_reads():
    from tests.test_research_visual_acceptance import _note, _reader, _sample, F1
    from src.tools.research_visual import VisualWorkspace

    budget = AutonomousBudget(4, 4, 4, 4, 12, 60)
    gate = AutonomousToolBudget(
        lambda *_: (_ for _ in ()).throw(AssertionError("unexpected external tool")),
        budget, time.monotonic() + 60,
    )
    workspace = VisualWorkspace(enabled=True, reader=_reader)
    gate.seed_catalog([
        {"name": "web_read", "arguments": {"url": URL}, "result": READ},
        _sample(workspace, 10),
        _note(workspace, F1, "A sampled view."),
    ], same_question=True)
    result = gate("video_timeline", {"url": URL, "start_seconds": 10, "end_seconds": 12})
    assert result["total"] == 3
    assert gate.snapshot()["reads"] == 0
    assert gate.snapshot()["searches"] == 0


def test_unusable_reads_and_wrong_task_are_not_indexed():
    timeline = VideoTimeline()
    timeline.record("web_read", {**READ, "read_usable": False})
    timeline.record("video_frames", NOTE)
    assert timeline.inspect({"url": URL})["total"] == 0
    budget = AutonomousBudget(4, 4, 4, 4, 12, 60)
    gate = AutonomousToolBudget(lambda *_: {}, budget, time.monotonic() + 60)
    gate.seed_catalog([
        {"name": "web_read", "arguments": {"url": URL}, "result": READ},
    ], same_question=False)
    assert gate("video_timeline", {"url": URL})["total"] == 0


def test_excerpt_limit_keeps_both_ends_and_does_not_invent_visual_coverage():
    timeline = VideoTimeline()
    rows = [{"start": n, "end": n + .5, "text": "line\n" + "x"*250} for n in range(40)]
    timeline.record("web_read", dict(READ, transcript=rows, ocr={"ok": True, "segments": rows}))
    timeline.record("research_visual_note", NOTE)
    selected = timeline.excerpts()
    assert len(selected) == 12
    for kind in ("subtitle", "ocr"):
        times = [r["times"][0] for r in selected if r["kind"] == kind]
        assert times[0] == 0 and times[-1] == 39
    assert all(len(r["text"]) <= 180 and "\n" not in r["text"] for r in selected)
    assert next(r for r in selected if r["kind"] == "visual")["times"] == [10, 40]
