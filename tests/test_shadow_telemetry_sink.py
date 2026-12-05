"""Shared telemetry persistence and lifecycle contracts."""

from __future__ import annotations

import json

from src.application import shadow_telemetry_sink as sink


def test_shadow_jsonl_sink_is_append_only_and_best_effort(tmp_path):
    from src.application.shadow_telemetry_sink import JsonlShadowSink

    path = tmp_path / "observations.jsonl"
    target = JsonlShadowSink(path)
    target.record({"a": 1})
    target.record({"b": [1, 2]})
    assert [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] == [
        {"a": 1}, {"b": [1, 2]},
    ]
    assert target.written == 2

    unavailable = JsonlShadowSink(tmp_path)
    unavailable.record({"c": 3})
    assert unavailable.written == 0


def test_shared_sink_is_used_across_phases(monkeypatch):
    monkeypatch.setattr(sink, "_SHARED", None)
    assert sink.shadow_telemetry() is sink.shadow_telemetry()
    sink.close_shadow_telemetry()
