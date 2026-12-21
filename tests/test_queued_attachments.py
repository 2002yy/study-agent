"""Queued multimodal questions retain their own server-owned attachment binding."""

import json

import pytest
from fastapi import HTTPException

from src.api.models.chat import ChatRequest
from src.api.models.news import ResearchQueueRequest
from src.api.routes.chat_routes import _chat_command, turn_status_endpoint
from src.api.routes.web_lookup_routes import (
    get_research_run, list_research_runs, pending_research_followups, queue_research_followup,
)
from src.application.chat_service import ChatCommand, ChatService
from src.application.web_lookup_service import WebLookupService
from src.domain.runtime_entities import ChatTurn
from src.repositories.web_lookup_repository import WebLookupRepository
from test_chat_attachment_binding import _context, _ready
from test_chat_turn_cancellation import _dependencies


@pytest.fixture
def queued_context(tmp_path, monkeypatch):
    runtime, attachments = _context(tmp_path)
    import src.application.runtime_repository as factories

    monkeypatch.setattr(factories, "get_session_attachment_service", lambda: attachments)
    repository = WebLookupRepository(runtime.database)
    service = WebLookupService(repository, object())
    run = service.create("first question", owner_thread_id="thread-a")
    return runtime, attachments, repository, service, run


def test_queue_binding_survives_checkpoint_reload_and_later_turn(queued_context):
    runtime, attachments, repository, service, run = queued_context
    ready = _ready(attachments)
    request = ResearchQueueRequest(content="use my notes later", request_id="queue1", attachment_ids=[ready.id])
    operation = service.begin_tool_trace(run.id)
    stale = service.get(run.id)
    queue_research_followup(run.id, request, service)
    queue_research_followup(run.id, request, service)
    repository.checkpoint(
        run.id, operation_id=operation, research_context=stale.research_context,
        query_attempts=[], selected_sources=[], rejected_sources=[], items=[], warnings=[],
    )
    reloaded = WebLookupRepository(runtime.database)
    pending = reloaded.pending_followups("thread-a")
    assert len(pending) == 1
    refs = pending[0]["attachment_refs"]
    assert refs == [{"attachment_id": ready.id, "content_hash": ready.content_hash, "filename": ready.filename}]
    assert reloaded.pending_followups("thread-b") == []
    command = _chat_command(ChatRequest(
        user_input="use my notes later", session_id="thread-a", attachment_ids=[ref["attachment_id"] for ref in refs],
    ), None, attachments)
    runtime.add_chat_turn(ChatTurn(
        id="turn_queue1", thread_id="thread-a", user_message=request.content,
        status="completed", attachment_refs=tuple(command.attachment_refs),
    ))
    assert reloaded.pending_followups("thread-a") == []
    delivered = reloaded.complete_followup(run.id, request_id="queue1", turn_id="turn_queue1")
    assert delivered.research_context["conversation_queue"][0]["status"] == "completed"


def test_queue_does_not_accept_a_ready_but_unreadable_image(queued_context):
    _, attachments, repository, service, run = queued_context
    image = attachments.upload("thread-a", "diagram.png", b"\x89PNG\r\nimage", content_type="image/png")
    assert image.status == "ready"
    with pytest.raises(HTTPException) as error:
        queue_research_followup(
            run.id,
            ResearchQueueRequest(content="请分析图中的数据", request_id="q-image", attachment_ids=[image.id]),
            service,
        )
    assert error.value.status_code == 409
    assert "图片尚未识别" in str(error.value.detail)
    assert repository.pending_followups("thread-a") == []


@pytest.mark.parametrize("invalid", ["foreign", "deleted", "not-ready", "unknown"])
def test_queue_rejects_invalid_selection_without_saving_text_only(queued_context, invalid):
    runtime, attachments, repository, service, run = queued_context
    ready = _ready(attachments, "thread-b" if invalid == "foreign" else "thread-a")
    if invalid == "deleted":
        attachments.delete_attachment(ready.id)
    if invalid == "not-ready":
        with runtime.database.connect() as connection:
            connection.execute("UPDATE session_attachments SET status = 'pending' WHERE id = ?", (ready.id,))
    with pytest.raises(HTTPException) as error:
        queue_research_followup(run.id, ResearchQueueRequest(
            content="use the file", request_id="queue1", attachment_ids=["missing" if invalid == "unknown" else ready.id],
        ), service)
    assert error.value.status_code == 409
    assert repository.pending_followups("thread-a") == []


def test_queue_identity_cannot_be_reused_for_other_attachments(queued_context):
    _, attachments, _, service, run = queued_context
    first = _ready(attachments)
    second = attachments.upload("thread-a", "second.txt", b"different content", content_type="text/plain")
    queue_research_followup(run.id, ResearchQueueRequest(content="same text", request_id="queue1", attachment_ids=[first.id]), service)
    with pytest.raises(HTTPException) as error:
        queue_research_followup(run.id, ResearchQueueRequest(content="same text", request_id="queue1", attachment_ids=[second.id]), service)
    assert error.value.status_code == 409


def test_attachment_disappearing_during_binding_does_not_queue_text_only(queued_context, monkeypatch):
    _, attachments, repository, service, run = queued_context
    ready = _ready(attachments)
    monkeypatch.setattr(attachments, "selection_refs", lambda *_: [])
    with pytest.raises(HTTPException) as error:
        queue_research_followup(run.id, ResearchQueueRequest(content="later", request_id="queue1", attachment_ids=[ready.id]), service)
    assert error.value.status_code == 409
    assert repository.pending_followups("thread-a") == []


def test_deleted_queued_file_is_rejected_at_delivery(queued_context):
    _, attachments, repository, service, run = queued_context
    ready = _ready(attachments)
    queue_research_followup(run.id, ResearchQueueRequest(content="later", request_id="queue1", attachment_ids=[ready.id]), service)
    attachments.delete_attachment(ready.id)
    refs = repository.pending_followups("thread-a")[0]["attachment_refs"]
    with pytest.raises(ValueError, match="附件不可用"):
        _chat_command(ChatRequest(user_input="later", session_id="thread-a", attachment_ids=[ref["attachment_id"] for ref in refs]), None, attachments)


@pytest.mark.parametrize("wrong_binding", ["none", "other-file", "other-version"])
def test_text_only_or_wrong_file_turn_does_not_complete_queued_file_question(queued_context, wrong_binding):
    runtime, attachments, repository, service, run = queued_context
    ready = _ready(attachments)
    wrong_refs = [] if wrong_binding == "none" else [{
        "attachment_id": ready.id if wrong_binding == "other-version" else "other",
        "content_hash": "other",
    }]
    queue_research_followup(run.id, ResearchQueueRequest(content="later", request_id="queue1", attachment_ids=[ready.id]), service)
    runtime.add_chat_turn(ChatTurn(id="turn_queue1", thread_id="thread-a", user_message="later", status="completed"))
    with runtime.database.connect() as connection:
        connection.execute("UPDATE chat_turns SET attachment_refs = ? WHERE id = 'turn_queue1'", (json.dumps(wrong_refs),))
    assert len(repository.pending_followups("thread-a")) == 1
    assert get_research_run(run.id, service).research_context["conversation_queue"][0]["status"] == "pending"
    with pytest.raises(ValueError, match="matching attachments"):
        repository.complete_followup(run.id, request_id="queue1", turn_id="turn_queue1")


@pytest.mark.parametrize("initial", ["failed", "interrupted"])
def test_lost_ack_recovers_nested_retry_and_replays_without_writes(queued_context, initial):
    runtime, attachments, repository, service, run = queued_context
    ready = _ready(attachments)
    queue_research_followup(run.id, ResearchQueueRequest(
        content="later", request_id="queue_chain", attachment_ids=[ready.id],
    ), service)
    refs = tuple(repository.pending_followups("thread-a")[0]["attachment_refs"])
    for turn_id, parent, status in [
        ("turn_queue_chain", None, initial),
        ("child", "turn_queue_chain", "superseded"),
        ("grandchild", "child", "completed"),
    ]:
        runtime.add_chat_turn(ChatTurn(
            id=turn_id, thread_id="thread-a", user_message="later", parent_turn_id=parent,
            status=status, attachment_refs=refs,
        ))
    reloaded = WebLookupRepository(runtime.database)
    assert reloaded.pending_followups("thread-a") == []
    chat = ChatService(runtime, _dependencies())
    status = turn_status_endpoint("turn_queue_chain", chat, None)
    assert status.completed_retry_turn_id == "grandchild"
    with pytest.raises(ValueError, match="已经有保存的回答"):
        chat.start_turn(ChatCommand(
            user_input="later", thread_id="thread-a", turn_id="another-retry", retry_of_turn_id="turn_queue_chain",
        ))
    if initial == "interrupted":
        with pytest.raises(ValueError, match="已经有保存的回答"):
            chat.start_turn(ChatCommand(
                user_input="later", thread_id="thread-a", continuation_of_turn_id="turn_queue_chain",
            ))
    assert runtime.get_chat_turn("another-retry") is None
    assert runtime.get_chat_thread("thread-a").active_operation_id is None
    first = reloaded.complete_followup(run.id, request_id="queue_chain", turn_id="grandchild")
    replay = repository.complete_followup(run.id, request_id="queue_chain", turn_id="grandchild")
    assert first.version == replay.version
    assert replay.research_context["conversation_queue"][0]["turn_id"] == "grandchild"

    # A deliberately new question with identical text is independent.
    fresh = chat.start_turn(ChatCommand(user_input="later", thread_id="thread-a", turn_id="fresh"))
    assert chat.complete_turn(fresh, "different answer").id == "fresh"
    assert repository.pending_followups("thread-a") == []


def test_same_text_cannot_confirm_a_different_queued_turn(queued_context):
    runtime, _, repository, _, run = queued_context
    repository.queue_followup(run.id, content="same", request_id="queue_x")
    runtime.add_chat_turn(ChatTurn(id="unrelated", thread_id="thread-a", user_message="same", status="completed"))
    with pytest.raises(ValueError, match="matching turn"):
        repository.complete_followup(run.id, request_id="queue_x", turn_id="unrelated")
    assert len(repository.pending_followups("thread-a")) == 1


def test_duplicate_queue_ack_does_not_change_version(queued_context):
    runtime, _, repository, _, run = queued_context
    repository.queue_followup(run.id, content="later", request_id="queue_x")
    runtime.add_chat_turn(ChatTurn(id="turn_queue_x", thread_id="thread-a", user_message="later", status="completed"))
    first = repository.complete_followup(run.id, request_id="queue_x", turn_id="turn_queue_x")
    again = repository.complete_followup(run.id, request_id="queue_x", turn_id="turn_queue_x")
    assert again.version == first.version
    with pytest.raises(ValueError):
        repository.complete_followup(run.id, request_id="queue_x", turn_id="another")


def test_unconfirmed_delivery_is_consistent_across_reads_without_mutating_the_run(queued_context):
    runtime, _, repository, service, run = queued_context
    other = service.create("second session", owner_thread_id="thread-b")
    for target in (run, other):
        repository.queue_followup(target.id, content="same", request_id="shared")
    before = repository.queue_followup(run.id, content="same", request_id="next")
    runtime.add_chat_turn(ChatTurn(
        id="turn_shared", thread_id="thread-a", status="failed", user_message="same",
    ))
    runtime.add_chat_turn(ChatTurn(
        id="retry", parent_turn_id="turn_shared", thread_id="thread-a", status="completed",
        user_message="same", assistant_message="saved",
    ))

    detail = get_research_run(run.id, service)
    listed = {item.id: item for item in list_research_runs(service).runs}
    visible = detail.research_context["conversation_queue"]
    assert [(item["status"], item.get("turn_id")) for item in visible] == [
        ("completed", "retry"), ("pending", None),
    ]
    assert listed[run.id].research_context["conversation_queue"] == visible
    assert listed[other.id].research_context["conversation_queue"][0]["status"] == "pending"
    assert [m["id"] for m in pending_research_followups("thread-a", service)["messages"]] == ["next"]
    assert [m["id"] for m in pending_research_followups("thread-b", service)["messages"]] == ["shared"]
    assert detail.version == listed[run.id].version == before.version
    assert repository.get(run.id) == before
    # A real receipt may still arrive later. It is the only write.
    delivered = repository.complete_followup(run.id, request_id="shared", turn_id="retry")
    assert delivered.version == before.version + 1
    assert delivered.research_context["conversation_queue"] == visible
