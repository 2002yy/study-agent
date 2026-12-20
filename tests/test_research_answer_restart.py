"""Recover the answer on a fresh server without repeating the reading."""

from dataclasses import replace
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock

import pytest

from src.api.models.chat import ChatRequest
from src.api.routes.chat_routes import _chat_command
from src.application.policy_chat_service import PolicyChatCommand
from src.application.web_lookup_service import WebLookupService
from src.repositories.web_lookup_repository import WebLookupRepository
from src.tools.web_agent import WebToolTrace
from tests.test_chat_search_gating import _policy_service


QUESTION = "请深度研究：OMEGA protocol latency comparison"


def _lookup(harness):
    return WebLookupService(
        WebLookupRepository(harness.service.repository.database), object()
    )


def _prepare(path, crash_stage=None):
    harness = _policy_service(path)
    lookup = _lookup(harness)

    def research(query, **kwargs):
        run = lookup.create(
            query.split("：")[-1],
            owner_thread_id=kwargs["owner_thread_id"],
            owner_turn_id=kwargs["owner_turn_id"],
            run_kind="autonomous_research",
            research_mode="deep",
            accept_supplements=True,
        )
        calls = [
            {
                "name": "web_read",
                "arguments": {"url": "https://example.org/a"},
                "result": {
                    "url": "https://example.org/a",
                    "ok": True,
                    "content": "OMEGA measured latency was 42 ms.",
                    "title": "Timing",
                },
            }
        ]
        operation = lookup.begin_tool_trace(run.id)
        steered = lookup.steer(
            run.id, content="只讨论有线连接", operation_id=operation, request_id="req"
        )
        entry = steered.research_context["deep"]["steering"][0]
        lookup.record_tool_trace(
            run.id,
            calls=calls,
            source_block="saved source",
            continuity={
                "supplement_rounds": {entry["id"]: {"delivered": 1, "executed": 1}},
                "research_stop": {
                    "model_calls": 3,
                    "usage": {"tool_calls": 2},
                    "synthesis_draft": "unverified draft",
                },
                "usage": {"calls": 3},
            },
            operation_id=operation,
            require_discovery=False,
        )
        if crash_stage == "pending":
            os._exit(7)
        return WebToolTrace(
            query=query, run_id=run.id, calls=tuple(calls), require_discovery=False
        )

    harness.service.dependencies = replace(
        harness.service.dependencies, resolve_web_tools=research
    )
    prepared = harness.service.start_turn(
        PolicyChatCommand(
            user_input=QUESTION,
            thread_id="chat",
            turn_id="turn",
            operation_id="first",
        )
    )
    assert lookup.latest_owned_by_turn("turn").status == "completed"
    return harness, prepared


def _request(run, **changes):
    return ChatRequest(
        user_input=QUESTION,
        session_id="chat",
        turn_id="turn",
        continuation_of_turn_id="turn",
        web_context_run_id=run.id,
        answer_only=True,
    ).model_copy(update=changes)


@pytest.mark.parametrize("stage", ["pending", "streaming"])
def test_restart_recovers_empty_answer_once_without_search(tmp_path, stage):
    child = subprocess.run(
        [
            sys.executable,
            "-m",
            "tests.test_research_answer_restart",
            str(tmp_path),
            stage,
        ],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        timeout=45,
    )
    assert child.returncode == 7, child.stderr
    harness = _policy_service(tmp_path)
    lookup = _lookup(harness)
    service = harness.service
    run = lookup.latest_owned_by_turn("turn")
    assert service.repository.get_chat_turn("turn").status == "interrupted"
    build = Mock(wraps=service.dependencies.build_messages)
    service.dependencies = replace(service.dependencies, build_messages=build)
    command = _chat_command(_request(run), lookup)
    prepared = service.start_turn(command)
    assert harness.captured["web_calls"] == 0
    assert "42 ms" in prepared.messages[0]["content"]
    assert "只讨论有线连接" in build.call_args.kwargs["conversation_instruction"]
    assert "只讨论有线连接" not in str(prepared.answer_validation)
    tools = prepared.rag["web_tools"]
    assert tools["run_id"] == run.id
    assert tools["model_calls"] == 3 and tools["tool_calls"] == 2
    assert tools["usage"]["attribution"] == f"research_run:{run.id}"
    assert "unverified draft" not in str(prepared.messages)
    assert (
        prepared.answer_validation["evidence_rows"][0]["url"] == "https://example.org/a"
    )
    with pytest.raises(ValueError):
        service.start_turn(command)
    service.complete_turn(prepared, "OMEGA measured latency was 42 ms.")
    with pytest.raises(ValueError):
        service.start_turn(command)
    assert len(service.repository.list_chat_turns("chat")) == 1
    assert service.repository.get_chat_turn("turn").status == "completed"
    assert len(lookup.repository.list_by_owner_turn("turn")) == 1
    assert harness.captured["web_calls"] == 0


def test_reopen_live_owner_and_reject_wrong_evidence(tmp_path):
    harness, prepared = _prepare(tmp_path)
    lookup = _lookup(harness)
    run = lookup.latest_owned_by_turn("turn")
    other = _policy_service(tmp_path).service
    assert other.repository.recover_stale_chat_operations(stale_after_seconds=-1) == 0
    assert other.repository.get_chat_turn("turn").status == "streaming"
    with pytest.raises(ValueError):
        other.start_turn(_chat_command(_request(run), lookup))
    harness.service.interrupt_turn(prepared, "")
    for change in [
        {"session_id": "other"},
        {"turn_id": "other", "continuation_of_turn_id": "other"},
        {"user_input": QUESTION + " changed"},
        {"operation_id": "first"},
        {"web_context_run_id": "wrong"},
        {"partial_reply": "client draft"},
        {"web_context": "client evidence"},
    ]:
        with pytest.raises(ValueError):
            other.start_turn(_chat_command(_request(run, **change), lookup))
    assert other.repository.get_chat_turn("turn").status == "interrupted"


def test_no_search_fallback_for_denied_or_missing_reads(tmp_path):
    harness, prepared = _prepare(tmp_path)
    lookup = _lookup(harness)
    run = lookup.latest_owned_by_turn("turn")
    harness.service.interrupt_turn(prepared, "")
    with pytest.raises(ValueError, match="联网策略"):
        harness.service.start_turn(
            _chat_command(_request(run, web_policy="off"), lookup)
        )
    assert harness.service.repository.get_chat_turn("turn").status == "interrupted"
    assert harness.captured["web_calls"] == 0
    from src.application.research_continuity import saved_answer_trace

    with pytest.raises(ValueError, match="不匹配"):
        saved_answer_trace(
            replace(run, status="partial"),
            question=QUESTION,
            thread_id="chat",
            turn_id="turn",
        )
    trace = run.research_context["tool_trace"]
    trace["evidence_calls"][0]["cross_task"] = True
    with pytest.raises(ValueError, match="已读资料"):
        saved_answer_trace(run, question=QUESTION, thread_id="chat", turn_id="turn")


if __name__ == "__main__":
    _prepare(Path(sys.argv[1]), sys.argv[2])
    os._exit(7)
