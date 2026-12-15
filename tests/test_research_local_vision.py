"""Loopback-only vision delegation; no real model request in tests."""
from __future__ import annotations

import hashlib
import json
import time

import pytest

from src.tools.research_local_vision import LocalVisionConfig, LocalVisionWorker
from src.tools.research_budget import AutonomousBudget, AutonomousToolBudget
from src.web.answer_evidence import assemble_answer_evidence
from src.web.tool_evidence import admit_tool_evidence


URL = "https://www.bilibili.com/video/BV1Va4y167wd?p=1"
FRAME = "F" + "a" * 20
DATA = b"\xff\xd8fixture\xff\xd9"
CONFIG = LocalVisionConfig("http://127.0.0.1:8091/v1/chat/completions", "local-vision")
ARGS = {"url": URL, "timestamps": [12.5], "question": "What is visible?"}


def fake_reader(arguments, deadline):
    return {
        "ok": True, "url": URL,
        "frames": [{
            "frame_id": FRAME, "sha256": hashlib.sha256(DATA).hexdigest(),
            "requested_seconds": 12.5, "clip_offset_seconds": .5,
        }],
        "scope": {"sampled_only": True, "source_time_accuracy": "approximate"},
    }, {FRAME: DATA}


def response(text=None, finish="stop"):
    if text is None:
        text = json.dumps({"observation": "A red sphere is visible.",
                           "uncertainty": "The preceding motion is not shown."})
    return {"choices": [{"finish_reason": finish, "message": {"content": text}}]}


@pytest.mark.parametrize("endpoint", [
    "https://example.com/v1", "http://example.com:8091/v1",
    "http://localhost:8091/v1", "http://127.0.0.1:8091/v1?redirect=1",
    "http://127.0.0.1:8091/other", "http://user@127.0.0.1:8091/v1",
])
def test_configuration_rejects_nonliteral_loopback_or_wrong_path(monkeypatch, endpoint):
    monkeypatch.setenv("WEB_RESEARCH_LOCAL_VISION_URL", endpoint)
    monkeypatch.setenv("WEB_RESEARCH_LOCAL_VISION_MODEL", "local-vision")
    assert LocalVisionConfig.from_env() is None


def test_configuration_requires_both_explicit_settings(monkeypatch):
    monkeypatch.setenv("WEB_RESEARCH_LOCAL_VISION_URL", "http://127.0.0.1:8091/v1")
    monkeypatch.delenv("WEB_RESEARCH_LOCAL_VISION_MODEL", raising=False)
    assert LocalVisionConfig.from_env() is None
    monkeypatch.setenv("WEB_RESEARCH_LOCAL_VISION_MODEL", "local-vision")
    assert LocalVisionConfig.from_env() == CONFIG


def test_worker_delivers_pixels_and_admits_only_labelled_observation():
    requests = []
    def request(config, messages, deadline):
        requests.append((config, messages))
        return response()
    worker = LocalVisionWorker(CONFIG, reader=fake_reader, request=request)
    result = worker.inspect(ARGS, time.monotonic() + 20, lambda: True)
    assert result["ok"]
    assert result["vision_model"] == "local-vision"
    assert result["frames"][0]["frame_id"] == FRAME
    assert "data:image/jpeg;base64," in json.dumps(requests[0][1])
    assert "base64" not in json.dumps(result)
    call = {"name": "video_inspect_local", "arguments": ARGS, "result": result}
    admitted, _ = admit_tool_evidence([call], require_discovery=False)
    assert len(admitted) == 1
    context = assemble_answer_evidence(admitted)
    assert "local-vision" in context and "red sphere" in context and "不是视频原话" in context
    result["delivery"] = "observation_unavailable"
    assert not admit_tool_evidence([call], require_discovery=False)[0]


@pytest.mark.parametrize("reply", [
    response("not json"), response("{}", finish="length"),
    response('{"observation":"x","uncertainty":""}'),
])
def test_invalid_or_truncated_worker_response_is_not_evidence(reply):
    worker = LocalVisionWorker(CONFIG, reader=fake_reader, request=lambda *_: reply)
    result = worker.inspect(ARGS, time.monotonic() + 20, lambda: True)
    assert result["ok"] is False
    assert "content" not in result
    assert result["error_code"] == "local_vision_failed"


def test_gate_counts_delegated_call_and_reserves_next_planner_call():
    sent = []
    budget = AutonomousBudget(4, 4, 4, 4, 12, 60)
    gate = AutonomousToolBudget(lambda *_: {}, budget, time.monotonic() + 60)
    gate.local_vision = LocalVisionWorker(
        CONFIG, reader=fake_reader,
        request=lambda *_: (sent.append(True) or response()),
    )
    gate.planner_calls = lambda: 1
    assert gate("video_inspect_local", ARGS)["ok"]
    assert gate.local_vision_calls() == 1
    assert gate.snapshot()["reads"] == 1
    gate.planner_calls = lambda: 2
    refused = gate("video_inspect_local", ARGS)
    assert refused["reason"] == "model_call_budget"
    assert len(sent) == 1
    assert gate.local_vision_calls() == 1


def test_worker_does_not_send_after_admission_refusal():
    worker = LocalVisionWorker(
        CONFIG, reader=fake_reader,
        request=lambda *_: (_ for _ in ()).throw(AssertionError("unexpected request")),
    )
    result = worker.inspect(ARGS, time.monotonic() + 20, lambda: False)
    assert result["reason"] == "model_call_budget"
