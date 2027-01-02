"""Acceptance regression: actual frame -> notes -> timeline -> final evidence.

The model and media downloader are deterministic stand-ins. This exercises the
real autonomous execution loop, admission, coverage, draft and trace paths,
not live model comprehension or Bilibili access.
"""
from __future__ import annotations

import json
import time
from types import SimpleNamespace

from src.application.chat_service import ChatService
from src.llm_client import run_tool_loop
from src.tools.persistent_web_agent import PersistentWebToolAgent
from src.tools.research_budget import AutonomousBudget, AutonomousToolBudget, research_route_signatures
from src.tools.research_visual import VisualWorkspace
from src.tools.web_agent import WebToolTrace, research_completion_gap
from src.web.tool_evidence import admit_tool_evidence
from src.web.video_frames import build_frame_plan
from tests.support.autonomous import FakeService
from tests.test_llm_tool_loop_continuation import _Client, _install, _text_only, _tool_call
from tests.test_video_frames import DATA, DIGEST, URL

F1 = "F" + "1" * 20
F2 = "F" + "2" * 20
F3 = "F" + "3" * 20


def _reader(arguments, deadline):
    timestamp = arguments["timestamps"][0]
    ident = {10: F1, 20: F2, 30: F3}[timestamp]
    return {
        "ok": True, "url": URL, "kind": "video_frames",
        "frames": [{"frame_id": ident, "sha256": DIGEST, "requested_seconds": timestamp,
                    "clip_offset_seconds": 0, "mime_type": "image/jpeg"}],
        "scope": {"sampled_only": True, "source_time_accuracy": "approximate"},
        "delivery": "queued_for_visual_model",
    }, {ident: DATA}


def _note_args(ident, text):
    return {"frame_ids": [ident], "observation": text, "uncertainty": "Discrete samples only."}


def _call(name, args):
    return _tool_call(name, json.dumps(args))


def _sample(workspace, timestamp):
    args = {"url": URL, "timestamps": [timestamp]}
    result = workspace.sample(args, time.monotonic() + 20)
    workspace.acknowledge_delivery()
    return {"name": "video_frames", "arguments": args, "result": result}


def _note(workspace, ident, text):
    args = _note_args(ident, text)
    return {"name": "research_visual_note", "arguments": args, "result": workspace.note(args)}


def test_noted_views_reused_only_for_same_part_times_and_region():
    reads = []

    def reader(args, deadline):
        plan = build_frame_plan(args)
        reads.append(plan)
        result, _ = _reader({"timestamps": [10]}, deadline)
        result["scope"]["crop"] = plan.crop
        result["frames"] = [
            {**result["frames"][0], "frame_id": ident, "requested_seconds": timestamp,
             "view": plan.view, "crop": plan.crop}
            for ident, timestamp in zip((F1, F2), plan.times)
        ]
        return result, {F1: DATA, F2: DATA}

    gate = AutonomousToolBudget(lambda *_: {}, AutonomousBudget(12, 0, 2, 12, 7, 60), time.monotonic() + 60)
    gate.visual = VisualWorkspace(enabled=True, reader=reader)
    crop = {"x": 0, "y": .6, "width": .35, "height": .4}
    args = {"url": URL, "timestamps": [5.1, 5.14], "view": "detail", "crop": crop}
    assert gate("video_frames", args)["ok"]
    assert f"Identical image to {F1}" in str(gate.visual.messages())
    assert "outside the crop" in str(gate.visual.messages())
    gate.visual.acknowledge_delivery()
    one = gate("research_visual_note", _note_args(F1, "One control."))
    # An unnoted second image must still be available, even with identical pixels.
    assert gate("video_frames", args)["ok"]
    gate.visual.acknowledge_delivery()
    two = gate("research_visual_note", _note_args(F2, "Same control."))
    repeated = gate("video_frames", {
        "url": URL + "&t=5", "start_seconds": 5.1, "end_seconds": 5.14,
        "sample_count": 2, "view": "detail", "crop": dict(reversed(list(crop.items()))),
    })
    assert repeated["status"] == "duplicate" and not repeated["ok"]
    assert repeated["observation_ids"] == [one["observation_id"], two["observation_id"]]
    assert "2 noted views, including 2 crops" in gate.catalog_summary()
    assert "optional_comparison" not in repeated
    assert gate.visual.messages() == [] and len(reads) == gate.snapshot()["reads"] == 2
    assert gate.snapshot()["tool_calls"] == 5
    assert gate("video_frames", {**args, "timestamps": [5.14]})["status"] == "duplicate"
    for change in ({"url": URL.replace("p=1", "p=2")}, {"timestamps": [5.0, 5.1]},
                   {"view": "overview"}, {"crop": {**crop, "x": .1}}):
        assert gate.visual.previous_observation({**args, **change}) is None
    assert gate("video_frames", {**args, "timestamps": [5]})["reason"] == "read_quota"
    assert gate("video_frames", args)["status"] == "duplicate"
    assert gate("video_frames", args)["reason"] == "tool_quota"


def test_duplicate_crop_suggests_only_nearby_whole_frame_times_from_same_part():
    workspace = VisualWorkspace(enabled=True, reader=_reader)
    crop = {"x": .1, "y": .1, "width": .2, "height": .2}
    for seconds, region, url in (
        (8, None, URL), (9.5, None, URL), (9.6, None, URL.replace("p=1", "p=2")),
        (9.7, None, URL), (9.7, crop, URL), (10, crop, URL),
    ):
        result, _ = _reader({"timestamps": [10]}, 0)
        workspace.delivered[F1] = {**result["frames"][0], "url": url,
                                   "requested_seconds": seconds, "crop": region}
        assert workspace.note(_note_args(F1, "Sample."))["ok"]
    duplicate = workspace.previous_observation({"url": URL, "timestamps": [10], "crop": crop})
    assert duplicate["optional_comparison"]["timestamps"] == [9.5, 10]
    assert workspace.messages() == []


def test_changing_regions_at_fixed_times_suggests_missing_temporal_detail_only():
    workspace = VisualWorkspace(enabled=True, reader=_reader)
    for x in (0, .5):
        for ident, timestamp in ((F1, 4.8), (F2, 5.0), (F3, 5.04)):
            workspace.delivered[ident] = {
                "frame_id": ident, "url": URL, "requested_seconds": timestamp,
                "crop": {"x": x, "y": 0, "width": .5, "height": .5},
            }
        workspace.note({**_note_args(F1, "Transition."), "frame_ids": [F1, F2, F3]})
        assert ("timestamps [4.9]" in workspace.progress()) == (x == .5)
        assert "5.02" not in workspace.progress()
    assert workspace.messages() == []


def test_paraphrasing_the_same_images_is_not_new_research():
    workspace = VisualWorkspace(enabled=True, reader=_reader)
    _sample(workspace, 10)
    first = _note(workspace, F1, "A pointer approaches.")
    second = _note(workspace, F1, "A pointer moves closer.")
    assert research_route_signatures([first]) == research_route_signatures([second])
    _sample(workspace, 20)
    assert research_route_signatures([first]) != research_route_signatures([_note(workspace, F2, "Same.")])


def test_visual_answer_guidance_is_scoped_and_preserves_stop_disclosure():
    def instruction(call, reason="max_rounds"):
        return ChatService._preparation_instruction(
            None, SimpleNamespace(conversation_instruction="short"),
            WebToolTrace(calls=(call,), stop_reason=reason), "",
        )

    row = {"name": "research_visual_note", "result": {"ok": True}}
    assert "光标" in instruction(row) and "已到研究轮数上限" in instruction(row)
    assert "max_rounds" not in instruction(row)
    assert "多处同时出现" in instruction(row)
    assert "光标" not in instruction({**row, "cross_task": True})
    assert "光标" not in instruction({**row, "result": {"ok": False}})
    assert "光标" not in instruction({**row, "name": "web_read"})
    for reason, label in (
        ("deadline", "已到研究时限"),
        ("model_call_budget", "已到本轮模型调用上限"),
        ("access_blocked", "资料访问受限"),
    ):
        text = instruction({"name": "web_read", "result": {"ok": True}}, reason)
        assert label in text and reason not in text
    reserved = instruction(row, "spend_reserve")
    assert "光标" in reserved and "未核实" in reserved and "未查到" in reserved
    assert "费用" not in reserved and "额度" not in reserved


def test_skipped_batch_reappears_once_without_displacing_new_images():
    workspace = VisualWorkspace(enabled=True, reader=_reader)
    first = _sample(workspace, 10)
    args = {"url": URL, "timestamps": [20]}
    result = workspace.sample(args, time.monotonic() + 20)
    current = json.dumps(workspace.messages())
    assert F2 in current and F1 not in current
    assert not workspace.note(_note_args(F2, "Not yet delivered."))["ok"]
    workspace.acknowledge_delivery()
    calls = [first, {"name": "video_frames", "arguments": args, "result": result},
             _note(workspace, F2, "Second batch.")]
    assert F1 in research_completion_gap(calls, "Done.", "stop")
    assert not workspace.note(_note_args(F1, ""))["ok"]
    reminder = json.dumps(workspace.messages())
    assert F1 in reminder and F2 not in reminder
    assert "Replayed skipped frame batch" in reminder
    assert "data:image/jpeg;base64," in reminder
    assert "base64" not in json.dumps(calls)
    workspace.acknowledge_delivery()
    assert workspace.messages() == []
    assert F1 in research_completion_gap(calls, "Done.", "stop")
    calls.append(_note(workspace, F1, "First batch revisited."))
    assert research_completion_gap(calls, "Done.", "stop") is None


def test_late_note_cancels_skipped_batch_reminder():
    workspace = VisualWorkspace(enabled=True, reader=_reader)
    _sample(workspace, 10)
    _sample(workspace, 20)
    assert workspace.note(_note_args(F1, "First batch."))["ok"]
    assert workspace.messages() == []


def test_revisiting_already_noted_frame_does_not_trigger_an_extra_image_charge():
    workspace = VisualWorkspace(enabled=True, reader=_reader)
    _sample(workspace, 10)
    assert workspace.note(_note_args(F1, "Already covered."))["ok"]
    _sample(workspace, 10)
    _sample(workspace, 20)
    assert workspace.note(_note_args(F2, "Second batch."))["ok"]
    assert workspace.messages() == []


def test_answer_keeps_times_attached_to_views():
    from src.web.answer_evidence import assemble_answer_evidence

    workspace = VisualWorkspace(enabled=True, reader=_reader)
    for timestamp in [10, 20, 30]:
        _sample(workspace, timestamp)
    note = workspace.note({"frame_ids": [F1, F2, F3], "observation": "100 then 90",
                           "uncertainty": "Exact time unknown."})
    note["frames"][1].update(view="detail", crop={"x": 0.25})
    context = assemble_answer_evidence([{"name": "research_visual_note", "result": note}])
    assert "overview crop=全画面 · 10s, 30s" in context
    assert "detail crop={'x': 0.25} · 20s" in context
    assert "Exact time unknown." in context


def test_each_delivered_batch_needs_its_own_observation():
    workspace = VisualWorkspace(enabled=True, reader=_reader)
    first = _sample(workspace, 10)
    note = _note(workspace, F1, "Overview locates a possible event.")
    second = _sample(workspace, 20)
    calls = [first, note, second]
    gap = research_completion_gap(calls, "The research is complete.", "stop")
    assert gap and F2 in gap and F1 not in gap
    # Re-inspecting an identical frame is not a new evidence obligation.
    calls.append(_note(workspace, F2, "Detail inconclusive; no further evidence."))
    assert research_completion_gap(calls, "The research is complete.", "stop") is None
    # A historical batch from a different question does not block a new task.
    calls.append({**_sample(workspace, 30), "cross_task": True})
    assert research_completion_gap(calls, "The research is complete.", "stop") is None



def test_replayed_request_supersedes_old_unrecorded_frame():
    def reader(arguments, deadline):
        result, images = _reader(arguments, deadline)
        ident = result["frames"][0]["frame_id"]
        replacement = "F" + "9" * 20
        result["frames"][0]["frame_id"] = replacement
        return result, {replacement: images[ident]}

    workspace = VisualWorkspace(enabled=True, reader=_reader)
    older = _sample(workspace, 20)
    replacement = VisualWorkspace(enabled=True, reader=reader)
    replay = _sample(replacement, 20)
    note = _note(replacement, "F" + "9" * 20, "Re-inspected after resume.")
    assert research_completion_gap([older, replay, note], "Complete.", "stop") is None


def test_real_autonomous_loop_retains_both_batches_through_draft(monkeypatch):
    from src.tools import research_budget

    monkeypatch.setattr("src.tools.persistent_web_agent.visual_model_enabled", lambda _: True)
    monkeypatch.setattr(research_budget, "VisualWorkspace",
                        lambda: VisualWorkspace(reader=_reader))
    monkeypatch.delenv("WEB_RESEARCH_LOCAL_VISION_URL", raising=False)
    monkeypatch.delenv("WEB_RESEARCH_LOCAL_VISION_MODEL", raising=False)
    client = _Client([
        _call("video_frames", {"url": URL, "timestamps": [10]}),
        _call("research_visual_note", _note_args(F1, "Overview locates the blue object.")),
        _call("video_frames", {"url": URL, "timestamps": [20]}),
        _text_only("RESEARCH_COMPLETE: overview already explains the event."),
        _call("research_visual_note", _note_args(F2, "Detail shows a red object instead.")),
        _call("video_timeline", {"url": URL, "start_seconds": 0, "end_seconds": 30}),
        _text_only("RESEARCH_COMPLETE: sampled views differ."),
        _text_only("RESEARCH_READY: The overview is blue; the detail is red. Intermediate motion is unknown."),
    ])
    _install(monkeypatch, client)
    service = FakeService()
    agent = PersistentWebToolAgent(gateway=object(), research_service=service, run_loop=run_tool_loop)
    trace = agent.resolve("Research visible events in " + URL, research_intent=True)
    assert not client.responses and not trace.error
    assert trace.stop_reason == "completed"
    assert len(service.created) == 1 and len(service.begun) == 1
    assert trace.synthesis_review["ready"]
    assert F2 in json.dumps(client.requests[4]["messages"])
    media_requests = [req for req in client.requests if "data:image/jpeg;base64," in json.dumps(req["messages"])]
    assert len(media_requests) == 2
    for req in client.requests:
        names = [tool["function"]["name"] for tool in req["tools"]]
        if req in media_requests:
            assert names == ["research_visual_note"]
        else:
            assert "video_frames" in names
    first_visual_request = json.dumps(media_requests[0]["messages"])
    assert "just before the change" in first_visual_request
    assert "unobserved physical input" in first_visual_request
    assert "including edges for the pointer" in first_visual_request
    assert "coexist in any frame" in first_visual_request
    assert "do not guess a button from layout" in first_visual_request
    assert "last pointer position" in client.requests[0]["messages"][0]["content"]
    assert "2 noted views" in json.dumps(client.requests[5]["messages"])
    admitted, _ = admit_tool_evidence(list(trace.calls), require_discovery=False)
    assert len([row for row in admitted if row["name"] == "research_visual_note"]) == 2
    timeline = next(row["result"] for row in trace.calls if row["name"] == "video_timeline")
    assert timeline["total"] == 2
    assert all(row["sampled_only"] for row in timeline["items"])
    assert "blue object" in trace.context_block()
    assert "red object" in trace.context_block()
    assert "base64" not in json.dumps(trace.calls)
    assert "base64" not in json.dumps(service.traces)
