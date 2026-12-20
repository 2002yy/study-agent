"""Acceptance regression: actual frame -> notes -> timeline -> final evidence.

The model and media downloader are deterministic stand-ins. This exercises the
real autonomous execution loop, admission, coverage, draft and trace paths,
not live model comprehension or Bilibili access.
"""
from __future__ import annotations

import json
import time

from src.llm_client import run_tool_loop
from src.tools.persistent_web_agent import PersistentWebToolAgent
from src.tools.research_visual import VisualWorkspace
from src.tools.web_agent import research_completion_gap
from src.web.tool_evidence import admit_tool_evidence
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
    assert "do not guess a button from layout" in first_visual_request
    assert "last pointer position" in client.requests[0]["messages"][0]["content"]
    admitted, _ = admit_tool_evidence(list(trace.calls), require_discovery=False)
    assert len([row for row in admitted if row["name"] == "research_visual_note"]) == 2
    timeline = next(row["result"] for row in trace.calls if row["name"] == "video_timeline")
    assert timeline["total"] == 2
    assert all(row["sampled_only"] for row in timeline["items"])
    assert "blue object" in trace.context_block()
    assert "red object" in trace.context_block()
    assert "base64" not in json.dumps(trace.calls)
    assert "base64" not in json.dumps(service.traces)
