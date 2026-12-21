"""Offline recovery of visual evidence across chat snapshots and run checkpoints."""
from __future__ import annotations

import json
import time
from types import SimpleNamespace

import pytest

from src.application.chat_research_publication import inline_research_validation_plan
from src.application.research_continuity import prior_web_trace
from src.application.web_lookup_service import WebLookupService
from src.infrastructure.sqlite.database import RuntimeDatabase
from src.repositories.web_lookup_repository import WebLookupRepository
from src.tools.persistent_web_agent import _resume_plan
from src.tools.research_budget import AutonomousBudget, AutonomousToolBudget
from src.tools.research_visual import VisualWorkspace
from src.tools.web_agent import WebToolTrace, research_completion_gap
from tests.support.autonomous import autonomous_agent
from tests.test_research_visual_acceptance import F1, URL, _note, _note_args, _reader, _sample


QUESTION = "Research this video " + URL
REQUEST = {"url": URL, "timestamps": [10]}


def _saved_calls():
    visual = VisualWorkspace(enabled=True, reader=_reader)
    return [_sample(visual, 10), _note(visual, F1, "A blue button lights up.")]


def _restore(calls, *, same=True):
    gate = AutonomousToolBudget(lambda *_: {}, AutonomousBudget(12, 1, 4, 12, 12, 60), time.monotonic()+60)
    gate.visual = VisualWorkspace(enabled=True, reader=_reader)
    gate.seed_catalog(json.loads(json.dumps(calls)), same_question=same)
    return gate


def test_only_observed_views_resume_without_read_or_permission_to_write_new_notes():
    calls = _saved_calls()
    gate = _restore(calls)
    assert gate.snapshot()["tool_calls"] == 0
    assert gate.visual.messages() == [] and not gate.visual.delivered
    assert not gate("research_visual_note", _note_args(F1, "Fabricated."))["ok"]
    note = gate("video_timeline", {"url": URL})["items"][0]
    duplicate = gate("video_frames", REQUEST)
    assert duplicate["status"] == "duplicate"
    assert duplicate["observation_ids"] == [note["evidence_ref"]]
    assert gate.snapshot()["reads"] == 0 and not gate.visual.messages()
    assert gate("video_frames", {**REQUEST, "view": "detail"})["ok"]


@pytest.mark.parametrize("case", [
    "missing_delivery", "queued", "not_noted", "different_question", "cross_task_frame",
    "cross_task_note", "wrong_digest", "wrong_time", "wrong_crop", "invalid_note", "reversed",
])
def test_incomplete_or_unrelated_history_never_blocks_a_fresh_read(case):
    calls = _saved_calls()
    sample, note = calls
    if case == "missing_delivery":
        calls = [note]
    elif case == "queued":
        sample["result"]["delivery"] = "queued_for_visual_model"
    elif case == "not_noted":
        calls = [sample]
    elif case == "cross_task_frame":
        sample["cross_task"] = True
    elif case == "cross_task_note":
        note["cross_task"] = True
    elif case == "wrong_digest":
        note["result"]["frames"][0]["sha256"] = "a"*64
    elif case == "wrong_time":
        sample["result"]["frames"][0]["requested_seconds"] = 12
    elif case == "wrong_crop":
        sample["result"]["frames"][0]["crop"] = {"x": 0, "y": 0, "width": .5, "height": .5}
    elif case == "invalid_note":
        note["result"]["observation_id"] = ""
    elif case == "reversed":
        calls.reverse()
    gate = _restore(calls, same=case != "different_question")
    assert gate("video_timeline", {"url": URL})["total"] == 0
    assert gate("video_frames", REQUEST)["ok"]
    assert gate.snapshot()["reads"] == 1
    gate.visual.acknowledge_delivery()
    assert gate("research_visual_note", _note_args(F1, "Rechecked."))["ok"]


def test_new_question_does_not_inherit_old_evidence_on_second_resume():
    saved = _saved_calls()
    changed = _resume_plan({"query": "another topic", "calls": saved}, {}, QUESTION)
    assert changed.checkpoint_calls == []
    snapshot = {"query": QUESTION, "resume_calls": changed.calls}
    plan = _resume_plan(snapshot, {}, QUESTION)
    assert not plan.checkpoint_calls
    assert not _restore(plan.calls)("video_timeline", {"url": URL})["items"]
    # Identical samples newly read by the new task must survive a turn snapshot merge.
    snapshot["calls"] = saved
    turn = SimpleNamespace(rag_snapshot={"web_tools": snapshot})
    current = _resume_plan(prior_web_trace(turn), {}, QUESTION)
    assert len(current.checkpoint_calls) == 2
    assert _restore(current.calls)("video_frames", REQUEST)["status"] == "duplicate"


def test_old_observation_must_be_both_trusted_and_admitted_to_the_current_answer():
    sample, note = _resume_plan({"query": QUESTION, "calls": _saved_calls()}, {}, QUESTION).calls
    route = {"task_contract": {"task_intent": "research"}}
    for history, admitted in (
        ((sample, note), ()),
        ((note,), (note,)),
        ((sample, {**note, "cross_task": True}), (note,)),
        (({**sample, "cross_task": True}, note), (note,)),
    ):
        trace = WebToolTrace(resume_calls=history, evidence_calls=admitted, require_discovery=False)
        assert inline_research_validation_plan(trace, route, QUESTION, None) is None


def test_only_previously_noted_subset_of_a_batch_can_be_reused():
    sample, note = _saved_calls()
    sample["arguments"]["timestamps"].append(11)
    second = {**sample["result"]["frames"][0], "frame_id": "F" + "0" * 20, "requested_seconds": 11}
    sample["result"]["frames"].append(second)
    gate = _restore([sample, note])
    assert gate("video_frames", REQUEST)["status"] == "duplicate"
    assert gate("video_frames", sample["arguments"])["ok"]
    assert gate.snapshot()["reads"] == 1


@pytest.mark.parametrize("current_layer", ["turn", "run"])
def test_turn_and_run_checkpoint_may_span_a_question_change(current_layer):
    turn = {"query": "old", "calls": _saved_calls(), "research_tasks": [{"content": "old task"}]}
    run = {"query": "old", "calls": _saved_calls(), "tasks": [{"content": "old task"}]}
    active = turn if current_layer == "turn" else run
    active["query"] = QUESTION
    active["research_tasks" if current_layer == "turn" else "tasks"] = [{"content": "current task"}]
    plan = _resume_plan(turn, run, QUESTION)
    assert len(plan.checkpoint_calls) == 2 and len(plan.calls) == 4
    assert plan.tasks == [{"content": "current task"}]
    assert _restore(plan.calls)("video_frames", REQUEST)["status"] == "duplicate"


@pytest.mark.parametrize("by_run_id", [False, True])
def test_recovered_evidence_reaches_the_writer_without_new_tool_reads(tmp_path, monkeypatch, by_run_id):
    monkeypatch.setenv("WEB_AUTONOMOUS_RESEARCH", "1")
    monkeypatch.setattr("src.tools.persistent_web_agent.visual_model_enabled", lambda _: True)
    monkeypatch.setattr("src.llm_client.get_model_name", lambda *_: "deepseek-flash")
    calls = _saved_calls()

    def reopen():
        db = RuntimeDatabase(tmp_path / "resume.db")
        db.initialize()
        return WebLookupService(WebLookupRepository(db), SimpleNamespace(warnings=lambda: []))

    service = reopen()
    latest = service.create(QUESTION, owner_thread_id="thread", owner_turn_id="turn",
                            run_kind="autonomous_research", research_mode="standard")
    service.record_tool_trace(
        latest.id, calls=calls, source_block="", operation_id=service.begin_tool_trace(latest.id),
        error="simulated disconnect" if by_run_id else "", final=by_run_id,
        require_discovery=False, continuity={"question": QUESTION},
    )

    def loop(messages, *, execute_tool, **kwargs):
        assert "video_timeline" in messages[1]["content"]
        assert execute_tool("video_frames", REQUEST)["status"] == "duplicate"
        assert execute_tool("video_timeline", {"url": URL})["total"] == 1
        return []

    def resume():
        return autonomous_agent(loop, reopen()).resolve(
            QUESTION, research_intent=True, owner_turn_id=None if by_run_id else "turn",
            resume_trace={"query": QUESTION, "run_id": latest.id} if by_run_id else {
                "query": QUESTION, "calls": calls[:1],
            },
            resume_requested=True,
        )

    if not by_run_id:
        # A checkpoint alone does not prove the previous executor died.
        with pytest.raises(ValueError, match="无法接手"):
            resume()
        with service.repository.database.connect() as connection:
            connection.execute(
                """UPDATE web_lookup_runs SET research_context = json_set(
                       research_context, '$.operation.active_operation_started_at', '2000-01-01T00:00:00Z')
                   WHERE id = ?""", (latest.id,),
            )
    trace = resume()
    assert not trace.error and trace.used and not trace.calls
    assert trace.run_id == latest.id
    assert "blue button" in trace.context_block()
    assert research_completion_gap(list(trace.resume_calls), "Complete.", "stop") is None
    plan = inline_research_validation_plan(
        trace, {"task_contract": {"task_intent": "research"}}, QUESTION, None,
    )
    assert plan and len(plan["evidence_rows"]) == 1
    assert "blue button" in plan["evidence_rows"][0]["grounding_text"]
    assert "base64" not in json.dumps(trace.to_dict())
    stored = reopen().get(trace.run_id).research_context["tool_trace"]
    assert len(stored["evidence_calls"]) == 1
    assert len(stored["calls"]) == 2
