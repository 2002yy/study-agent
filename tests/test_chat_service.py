from __future__ import annotations

from dataclasses import replace

import pytest

from src.application.chat_service import ChatCommand, ChatDependencies, ChatService
from src.infrastructure.sqlite.database import RuntimeDatabase
from src.mode_manager import RuntimeModes
from src.pedagogy.evaluation import PedagogyEvaluationService
from src.pedagogy.types import (
    AssistantResponseEvaluation,
    LearningState,
    PedagogyTurnPlan,
)
from src.repositories.runtime_repository import RuntimeRepository
from src.repositories.pedagogy_eval_repository import PedagogyEvalRepository
from src.tools.web_agent import WebToolTrace


@pytest.mark.parametrize("transport", ["generate", "stream", "stream_async"])
@pytest.mark.parametrize("capability", [False, True])
@pytest.mark.parametrize(("question", "budget"), [("制作交互示意", 16384), ("解释 final 的含义", 1000), ("做一个简单交互图", 16384), ("制作多面板交互界面", 16384)])
def test_interactive_output_budget_reaches_every_answer_transport(
    tmp_path, transport, capability, question, budget
):
    import asyncio

    service, _ = _service(tmp_path)
    captured = []

    def chat(*args, **kwargs):
        captured.append(kwargs["max_tokens"])
        return "complete interactive answer"

    def stream(*args, **kwargs):
        yield chat(*args, **kwargs)

    async def stream_async(*args, **kwargs):
        yield chat(*args, **kwargs)

    service.dependencies = replace(
        service.dependencies,
        chat=chat,
        stream_chat=stream,
        async_stream_chat=stream_async,
    )
    prepared = service.start_turn(
        ChatCommand(
            user_input=question,
            selected_role="nahida",
            thread_id="interactive-budget",
            rag_enabled=False,
        )
    )
    # A quoted capability in user/history content must not change the ceiling.
    prepared.messages.append(
        {
            "role": "system" if capability else "user",
            "content": "【自由交互界面 v1】",
        }
    )
    if transport == "generate":
        service.generate(prepared)
    elif transport == "stream":
        list(service.stream(prepared))
    else:

        async def collect():
            return [text async for text in service.stream_async(prepared)]

        asyncio.run(collect())
    assert captured == [budget if capability else 1000]


@pytest.mark.parametrize("transport", ["generate", "stream", "stream_async"])
def test_flash_answer_can_use_the_model_window_without_losing_citations(tmp_path, monkeypatch, transport):
    import asyncio

    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny", lambda: None)
    service, _ = _service(tmp_path)
    captured = []
    reference = "https://docs.python.org/3/library/bisect.html"

    def chat(*args, **kwargs):
        captured.append(kwargs["max_tokens"])
        kwargs["on_completion"]("stop")
        return ("step " * 9000 + reference) if kwargs["max_tokens"] > 8192 else "cut short"

    def stream(*args, **kwargs):
        yield chat(*args, **kwargs)

    async def stream_async(*args, **kwargs):
        yield chat(*args, **kwargs)

    service.dependencies = replace(service.dependencies, chat=chat, stream_chat=stream, async_stream_chat=stream_async)
    prepared = service.start_turn(ChatCommand(
        user_input="请查证并给出依据", selected_role="nahida", thread_id="flash-window", rag_enabled=False,
    ))
    prepared.route["model_profile"] = "flash"
    if transport == "generate":
        reply = service.generate(prepared)
    elif transport == "stream":
        reply = "".join(service.stream(prepared))
    else:
        async def collect():
            return "".join([part async for part in service.stream_async(prepared)])
        reply = asyncio.run(collect())
    assert captured == [393216]
    assert prepared.route["output_budget"]["max_tokens"] == captured[0]
    assert reply.endswith(reference)


class FakeRagResult:
    context = "local context"

    def to_dict(self):
        return {
            "status": "found",
            "context": self.context,
            "result_count": 1,
            "results": [],
        }


def _service(tmp_path, *, build_messages=None, chat=None) -> tuple[ChatService, RuntimeRepository]:
    repository = RuntimeRepository(RuntimeDatabase(tmp_path / "runtime.db"))
    dependencies = ChatDependencies(
        load_runtime_modes=lambda: RuntimeModes(
            memory_mode="preview",
            performance_mode="standard",
        ),
        read_memory_bundle=lambda context_mode: {},
        build_role_prompt=lambda role, **kwargs: f"role:{role}",
        route_request=lambda **kwargs: {
            "role": "nahida",
            "mode": "普通",
            "model_profile": "flash",
            "reason": "test",
        },
        retrieve_local_knowledge=lambda *args, **kwargs: FakeRagResult(),
        build_messages=build_messages
        or (
            lambda **kwargs: [
                {"role": "system", "content": kwargs["role_prompt"]},
                {"role": "user", "content": kwargs["user_input"]},
            ]
        ),
        chat=chat or (lambda *args, **kwargs: "complete reply"),
        stream_chat=lambda *args, **kwargs: iter(["part", " two"]),
        chat_max_tokens=lambda performance_mode: 1000,
        resolve_web_tools=lambda *args, **kwargs: WebToolTrace(enabled=False),
    )
    return ChatService(repository, dependencies), repository


def test_restoring_an_older_version_injects_its_saved_source(tmp_path):
    import json

    from src.context_builder import build_messages as real_build_messages
    from src.domain.runtime_entities import ChatTurn
    from src.interactive_history import INTERACTIVE_CAPABILITY_MARKER

    captured = {}

    def chat(messages, **kwargs):
        captured["messages"] = messages
        return "ok"

    def block(revision):
        return (
            "```study-ui\n"
            + json.dumps(
                {
                    "type": "interactive",
                    "id": "java-reference",
                    "revision": revision,
                    "title": "Java 引用关系",
                    "summary": "引用共享与重新赋值实验",
                    "html": f"<div>rv{revision}</div>" + "x" * 1200,
                }
            )
            + "\n```"
        )

    service, repository = _service(
        tmp_path, build_messages=real_build_messages, chat=chat
    )
    repository.ensure_chat_thread("chat_restore")
    for revision in (1, 2, 3):
        repository.add_chat_turn(
            ChatTurn(
                thread_id="chat_restore",
                user_message=f"第 {revision} 轮",
                assistant_message=block(revision),
                status="completed",
            )
        )

    prepared = service.start_turn(
        ChatCommand(
            user_input="在这个版本上再加一步回退",
            thread_id="chat_restore",
            conversation_instruction=INTERACTIVE_CAPABILITY_MARKER,
            interactive_restore={"id": "java-reference", "revision": 1},
        )
    )
    service.generate(prepared)

    sent = "\n".join(str(message["content"]) for message in captured["messages"])
    # V1's source travels, V2/V3 do not, and the new revision cannot collide.
    assert "<div>rv1</div>" in sent
    assert "<div>rv2</div>" not in sent
    assert "expected_new_revision: 4" in sent
    assert "base_revision: 1" in sent
    assert prepared.route["interactive_restore"] == {
        "status": "restored",
        "component_id": "java-reference",
        "base_revision": 1,
        "source_turn_id": repository.list_chat_turns("chat_restore")[0].id,
        "expected_new_revision": 4,
        "detail": "",
    }
    # The saved answer for V1 is still the stored one, not the injected copy.
    stored = repository.list_chat_turns("chat_restore")[0].assistant_message
    assert "<div>rv1</div>" in stored


def test_compressed_history_is_what_the_provider_receives(tmp_path):
    import json

    from src.context_builder import build_messages as real_build_messages
    from src.interactive_history import INTERACTIVE_CAPABILITY_MARKER

    captured = {}

    def chat(messages, **kwargs):
        captured["messages"] = messages
        return "ok"

    def block(revision):
        return (
            "```study-ui\n"
            + json.dumps(
                {
                    "type": "interactive",
                    "id": "java-reference",
                    "revision": revision,
                    "title": "Java 引用关系",
                    "summary": "引用共享与重新赋值实验",
                    "html": f"<div>rv{revision}</div>" + "x" * 1200,
                }
            )
            + "\n```"
        )

    history = [
        {"role": "user", "content": "生成引用实验"},
        {"role": "assistant", "content": "说明\n\n" + block(1)},
        {"role": "user", "content": "对象出现太早"},
        {"role": "assistant", "content": "说明\n\n" + block(2)},
    ]
    service, _ = _service(
        tmp_path, build_messages=real_build_messages, chat=chat
    )

    prepared = service.start_turn(
        ChatCommand(
            user_input="再加一步回退",
            thread_id="chat_compress",
            chat_history=history,
            conversation_instruction=INTERACTIVE_CAPABILITY_MARKER,
        )
    )
    service.generate(prepared)

    sent = "\n".join(str(message["content"]) for message in captured["messages"])
    assert "<div>rv1</div>" not in sent
    assert "<div>rv2</div>" in sent
    assert "已被后续版本替代" in sent
    assert any(
        message["role"] == "user" and message["content"] == "再加一步回退"
        for message in captured["messages"]
    )


def test_chat_service_persists_pending_streaming_and_completed_turn(tmp_path):
    service, repository = _service(tmp_path)

    prepared = service.start_turn(
        ChatCommand(
            user_input="Explain RAG",
            selected_role="nahida",
            thread_id="chat_test",
            rag_enabled=True,
        )
    )
    streaming = repository.get_chat_turn(prepared.turn.id)
    reply = service.generate(prepared)
    completed = repository.get_chat_turn(prepared.turn.id)

    assert streaming is not None
    assert streaming.status == "streaming"
    assert streaming.operation_id
    assert reply == "complete reply"
    assert completed is not None
    assert completed.status == "completed"
    assert completed.assistant_message == "complete reply"
    assert len(repository.list_chat_turns("chat_test")) == 1
    eval_run = PedagogyEvalRepository(repository.database).get_for_turn(prepared.turn.id)
    assert eval_run is not None
    assert eval_run.learner_input == "Explain RAG"
    assert eval_run.final_decision == "reject"
    assert eval_run.evaluator_version
    assert eval_run.prompt_version
    assert eval_run.schema_version


def test_chat_service_injects_model_selected_web_evidence(tmp_path):
    service, _ = _service(tmp_path)
    trace = WebToolTrace(
        calls=(
            {
                "name": "web_search",
                "arguments": {"query": "FastAPI"},
                "result": {
                    "status": "ok",
                    "results": [
                        {
                            "title": "FastAPI documentation",
                            "url": "https://fastapi.tiangolo.com",
                        }
                    ],
                },
            },
            {
                "name": "web_read",
                "arguments": {"url": "https://fastapi.tiangolo.com"},
                "result": {
                    "ok": True,
                    "url": "https://fastapi.tiangolo.com",
                    "content": "FastAPI documentation body",
                },
            },
        )
    )
    captured: dict = {}
    service = ChatService(
        service.repository,
        replace(
            service.dependencies,
            resolve_web_tools=lambda *args, **kwargs: trace,
            build_messages=lambda **kwargs: captured.setdefault("messages", [
                {"role": "system", "content": kwargs["rag_context"]},
                {"role": "user", "content": kwargs["user_input"]},
            ]),
        ),
    )

    prepared = service.start_turn(ChatCommand(user_input="Find current FastAPI information"))

    assert prepared.rag["web_tools"]["used"] is True
    assert "https://fastapi.tiangolo.com" in captured["messages"][0]["content"]
    assert prepared.web_context_used is True


def test_semantic_provider_failure_cannot_advance_mastery_state(tmp_path):
    service, repository = _service(tmp_path)
    thread = repository.ensure_chat_thread("chat_eval_failure")
    repository.acquire_chat_operation(thread.id, "seed-state")
    repository.update_chat_thread_learning_state(
        thread.id,
        LearningState(
            protocol="feynman_diagnosis",
            objective="Explain transactions",
            phase="re_explain",
            turn_count=2,
        ).to_dict(),
        operation_id="seed-state",
    )
    repository.release_chat_operation(thread.id, "seed-state")

    class TransferEngine:
        def plan(self, *, user_input, mode, state):
            return (
                PedagogyTurnPlan(
                    mode="feynman_diagnosis",
                    phase="transfer",
                    knowledge_kind="derivable",
                    move="transfer_test",
                    disclosure_level=2,
                ),
                LearningState.from_dict(
                    {**state.to_dict(), "phase": "transfer", "turn_count": 3}
                ),
            )

        def evaluate_response(self, response, *, plan):
            return AssistantResponseEvaluation(passed=True)

        def apply_transition(self, *, before, planned, evaluation):
            return planned

    class FailingEvaluator:
        def evaluate(self, **_kwargs):
            raise TimeoutError("provider down")

    guarded = ChatService(
        repository,
        replace(
            service.dependencies,
            pedagogy_engine=TransferEngine(),  # type: ignore[arg-type]
            pedagogy_evaluation=PedagogyEvaluationService(FailingEvaluator()),
        ),
    )
    prepared = guarded.start_turn(
        ChatCommand(
            user_input=(
                "So atomicity prevents partial commits because every write succeeds "
                "or every write rolls back."
            ),
            thread_id=thread.id,
        )
    )
    guarded.complete_turn(prepared, "Apply that reasoning to two tables.")

    stored = repository.get_chat_thread(thread.id)
    run = PedagogyEvalRepository(repository.database).get_for_turn(prepared.turn.id)
    assert stored is not None
    assert stored.learning_state["phase"] == "re_explain"
    assert stored.learning_state["turn_count"] == 2
    assert stored.learning_state["payload"]["state_advance_blocked"] is True
    assert run is not None
    assert run.final_decision == "needs_semantic_review"


def test_chat_service_continuation_updates_the_same_interrupted_turn(tmp_path):
    service, repository = _service(tmp_path)
    first = service.start_turn(
        ChatCommand(user_input="question", thread_id="chat_continue")
    )
    interrupted = service.interrupt_turn(first, "partial ")

    continuation = service.start_turn(
        ChatCommand(
            user_input="question",
            thread_id="chat_continue",
            continuation_of_turn_id=first.turn.id,
            turn_id=first.turn.id,
            partial_reply="partial ",
        )
    )
    completed = service.complete_turn(continuation, "suffix")

    turns = repository.list_chat_turns("chat_continue")
    assert interrupted.status == "interrupted"
    assert completed.id == first.turn.id
    assert completed.assistant_message == "partial suffix"
    assert completed.status == "completed"
    assert len(turns) == 1


def test_chat_service_rejects_duplicate_or_completed_turn_reuse(tmp_path):
    service, _ = _service(tmp_path)
    prepared = service.start_turn(
        ChatCommand(user_input="question", thread_id="chat_reuse", turn_id="turn_fixed")
    )
    service.complete_turn(prepared, "done")

    with pytest.raises(ValueError, match="already exists"):
        service.start_turn(
            ChatCommand(user_input="new question", thread_id="chat_reuse", turn_id="turn_fixed")
        )
    with pytest.raises(ValueError, match="cannot be continued"):
        service.start_turn(
            ChatCommand(
                user_input="question",
                thread_id="chat_reuse",
                turn_id="turn_fixed",
                continuation_of_turn_id="turn_fixed",
                partial_reply="done",
            )
        )


def test_chat_service_partial_commit_is_idempotent_by_turn_id(tmp_path):
    service, repository = _service(tmp_path)
    prepared = service.start_turn(
        ChatCommand(
            user_input="question",
            thread_id="chat_partial",
            turn_id="turn_partial",
        )
    )
    service.interrupt_turn(prepared, "")

    first, first_changed = service.commit_partial_turn(
        thread_id="chat_partial",
        turn_id="turn_partial",
        operation_id=prepared.turn.operation_id or "",
        user_input="question",
        assistant_message="partial",
        role="nahida",
        mode="普通",
        model="flash",
        route_snapshot={},
        rag_snapshot={},
        conversation_instruction="",
    )
    updated, updated_changed = service.commit_partial_turn(
        thread_id="chat_partial",
        turn_id="turn_partial",
        operation_id=prepared.turn.operation_id or "",
        user_input="question",
        assistant_message="partial plus",
        role="nahida",
        mode="普通",
        model="flash",
        route_snapshot={},
        rag_snapshot={},
        conversation_instruction="",
    )
    duplicate, duplicate_changed = service.commit_partial_turn(
        thread_id="chat_partial",
        turn_id="turn_partial",
        operation_id=prepared.turn.operation_id or "",
        user_input="question",
        assistant_message="partial plus",
        role="nahida",
        mode="普通",
        model="flash",
        route_snapshot={},
        rag_snapshot={},
        conversation_instruction="",
    )

    assert first_changed is True
    assert updated_changed is True
    assert duplicate_changed is False
    assert first.id == updated.id == duplicate.id
    assert updated.assistant_message == "partial plus"
    assert len(repository.list_chat_turns("chat_partial")) == 1


def test_partial_commit_rejects_missing_thread_and_turn(tmp_path):
    service, repository = _service(tmp_path)

    with pytest.raises(ValueError, match="thread not found"):
        service.commit_partial_turn(
            thread_id="chat_missing",
            turn_id="turn_missing",
            operation_id="op_missing",
            user_input="question",
            assistant_message="partial",
            role="nahida",
            mode="普通",
            model="flash",
            route_snapshot={},
            rag_snapshot={},
            conversation_instruction="",
        )

    repository.ensure_chat_thread("chat_existing")
    with pytest.raises(ValueError, match="turn not found"):
        service.commit_partial_turn(
            thread_id="chat_existing",
            turn_id="turn_missing",
            operation_id="op_missing",
            user_input="question",
            assistant_message="partial",
            role="nahida",
            mode="普通",
            model="flash",
            route_snapshot={},
            rag_snapshot={},
            conversation_instruction="",
        )

    assert repository.get_chat_thread("chat_missing") is None
    assert repository.get_chat_turn("turn_missing") is None


def test_partial_commit_interrupts_streaming_turn_without_overwriting_server_metadata(tmp_path):
    service, repository = _service(tmp_path)
    prepared = service.start_turn(
        ChatCommand(
            user_input="server question",
            thread_id="chat_streaming_partial",
            turn_id="turn_streaming_partial",
        )
    )

    stored, changed = service.commit_partial_turn(
        thread_id="chat_streaming_partial",
        turn_id="turn_streaming_partial",
        operation_id=prepared.turn.operation_id or "",
        user_input="client replacement",
        assistant_message="partial",
        role="client-role",
        mode="client-mode",
        model="client-model",
        route_snapshot={"role": "client-role"},
        rag_snapshot={"result_count": 999},
        conversation_instruction="client replacement",
    )

    thread = repository.get_chat_thread("chat_streaming_partial")
    expected_route = {
        **prepared.turn.route_snapshot,
        "answer_generation_calls": 0,
    }
    assert changed is True
    assert stored.status == "interrupted"
    assert stored.user_message == "server question"
    assert stored.role == prepared.turn.role
    assert stored.route_snapshot == expected_route
    assert stored.route_snapshot["role"] != "client-role"
    assert stored.rag_snapshot == prepared.turn.rag_snapshot
    assert thread is not None
    assert thread.active_operation_id is None


def test_chat_service_rejects_cross_thread_turn_reuse(tmp_path):
    service, repository = _service(tmp_path)
    prepared = service.start_turn(
        ChatCommand(user_input="question", thread_id="chat-owner-a", turn_id="turn-owned")
    )
    service.interrupt_turn(prepared, "partial")

    with pytest.raises(ValueError, match="different thread"):
        service.start_turn(
            ChatCommand(
                user_input="question",
                thread_id="chat-owner-b",
                turn_id="turn-owned",
                continuation_of_turn_id="turn-owned",
                partial_reply="partial",
            )
        )
    assert repository.get_chat_thread("chat-owner-b") is None


def test_chat_service_rejects_missing_or_conflicting_continuation_target(tmp_path):
    service, repository = _service(tmp_path)

    with pytest.raises(ValueError, match="does not exist"):
        service.start_turn(
            ChatCommand(
                user_input="question",
                thread_id="chat_missing",
                continuation_of_turn_id="turn_missing",
            )
        )
    assert repository.get_chat_thread("chat_missing") is None

    with pytest.raises(ValueError, match="must match"):
        service.start_turn(
            ChatCommand(
                user_input="question",
                continuation_of_turn_id="turn_a",
                turn_id="turn_b",
            )
        )


def test_chat_service_non_stream_failure_moves_turn_to_failed(tmp_path):
    service, repository = _service(tmp_path)

    def fail_chat(*args, **kwargs):
        raise RuntimeError("provider timeout")

    service.dependencies = replace(service.dependencies, chat=fail_chat)
    prepared = service.start_turn(
        ChatCommand(user_input="question", thread_id="chat_failure")
    )

    with pytest.raises(RuntimeError, match="provider timeout"):
        service.generate(prepared)

    failed = repository.get_chat_turn(prepared.turn.id)
    assert failed is not None
    assert failed.status == "failed"


@pytest.mark.parametrize("empty_reply", ["", " \n\t "])
def test_empty_model_reply_is_not_a_completed_chat_turn(tmp_path, empty_reply):
    service, repository = _service(tmp_path, chat=lambda *args, **kwargs: empty_reply)
    prepared = service.start_turn(
        ChatCommand(user_input="请给出一个解释", thread_id="chat-empty-final")
    )

    with pytest.raises(RuntimeError, match="没有可发布的回答正文"):
        service.generate(prepared)

    failed = repository.get_chat_turn(prepared.turn.id)
    thread = repository.get_chat_thread(prepared.thread.id)
    assert failed is not None and failed.status == "failed"
    assert failed.assistant_message == ""
    assert failed.route_snapshot["generation"]["status"] == "error"
    assert thread is not None and thread.active_operation_id is None

    # The zero-token terminal must remain recoverable after a fresh operation.
    service.dependencies = replace(
        service.dependencies, chat=lambda *args, **kwargs: "重新生成的回答"
    )
    retry = service.start_turn(ChatCommand(
        user_input="重新生成", thread_id="chat-empty-final",
        retry_of_turn_id=prepared.turn.id,
    ))
    assert service.generate(retry) == "重新生成的回答"
    assert repository.get_chat_turn(prepared.turn.id).status == "superseded"


def test_chat_service_retry_records_parent_and_supersedes_it_on_success(tmp_path):
    service, repository = _service(tmp_path)
    first = service.start_turn(
        ChatCommand(user_input="question", thread_id="chat_retry")
    )
    service.interrupt_turn(first, "partial")

    retry = service.start_turn(
        ChatCommand(
            user_input="client copy is ignored",
            thread_id="chat_retry",
            retry_of_turn_id=first.turn.id,
        )
    )
    completed = service.complete_turn(retry, "replacement")

    original = repository.get_chat_turn(first.turn.id)
    assert retry.turn.parent_turn_id == first.turn.id
    assert retry.turn.user_message == "question"
    assert completed.status == "completed"
    assert original is not None
    assert original.status == "superseded"
    assert len(repository.list_chat_turns("chat_retry")) == 2


def test_chat_service_rejects_divergent_partial_instead_of_appending_suffix_twice(tmp_path):
    service, repository = _service(tmp_path)
    prepared = service.start_turn(
        ChatCommand(user_input="question", thread_id="chat_partial_conflict")
    )
    service.interrupt_turn(prepared, "stored partial")

    with pytest.raises(ValueError, match="conflicts"):
        service.start_turn(
            ChatCommand(
                user_input="question",
                thread_id="chat_partial_conflict",
                continuation_of_turn_id=prepared.turn.id,
                partial_reply="suffix only",
            )
        )

    stored = repository.get_chat_turn(prepared.turn.id)
    assert stored is not None
    assert stored.assistant_message == "stored partial"
    assert stored.status == "interrupted"


def test_chat_service_allows_only_one_active_turn_per_thread(tmp_path):
    service, repository = _service(tmp_path)
    first = service.start_turn(
        ChatCommand(user_input="first", thread_id="chat_single_active")
    )

    with pytest.raises(ValueError, match="active operation"):
        service.start_turn(
            ChatCommand(user_input="second", thread_id="chat_single_active")
        )

    service.interrupt_turn(first, "partial")
    second = service.start_turn(
        ChatCommand(user_input="second", thread_id="chat_single_active")
    )
    service.complete_turn(second, "answer")

    assert [turn.status for turn in repository.list_chat_turns("chat_single_active")] == [
        "interrupted",
        "completed",
    ]


def test_losing_request_does_not_prepare_or_overwrite_settings(tmp_path):
    service, repository = _service(tmp_path)
    first = service.start_turn(
        ChatCommand(
            user_input="first",
            thread_id="chat_settings_owner",
            selected_role="nahida",
        )
    )
    route_calls = 0

    def count_route(**kwargs):
        nonlocal route_calls
        route_calls += 1
        return {
            "role": "march7",
            "mode": "普通",
            "model_profile": "flash",
            "reason": "test",
        }

    service.dependencies = replace(service.dependencies, route_request=count_route)
    with pytest.raises(ValueError, match="active operation"):
        service.start_turn(
            ChatCommand(
                user_input="second",
                thread_id="chat_settings_owner",
                selected_role="march7",
            )
        )

    stored = repository.get_chat_thread("chat_settings_owner")
    assert route_calls == 0
    assert stored is not None
    assert stored.settings_snapshot["selectedRole"] == "nahida"
    service.interrupt_turn(first, "partial")


def test_stale_operation_cannot_overwrite_continuation_owner(tmp_path):
    service, repository = _service(tmp_path)
    first = service.start_turn(
        ChatCommand(user_input="question", thread_id="chat_cas")
    )
    service.interrupt_turn(first, "partial")
    continuation = service.start_turn(
        ChatCommand(
            user_input="question",
            thread_id="chat_cas",
            continuation_of_turn_id=first.turn.id,
            partial_reply="partial",
        )
    )

    with pytest.raises(ValueError, match="ownership lost"):
        service.complete_turn(first, "stale suffix")

    completed = service.complete_turn(continuation, " fresh suffix")
    assert completed.assistant_message == "partial fresh suffix"
    assert repository.get_chat_thread("chat_cas").active_operation_id is None


def test_partial_commit_cannot_revive_superseded_turn(tmp_path):
    service, repository = _service(tmp_path)
    first = service.start_turn(
        ChatCommand(user_input="question", thread_id="chat_terminal_partial")
    )
    service.interrupt_turn(first, "old partial")
    retry = service.start_turn(
        ChatCommand(
            user_input="question",
            thread_id="chat_terminal_partial",
            retry_of_turn_id=first.turn.id,
        )
    )
    service.complete_turn(retry, "replacement")

    stored, changed = service.commit_partial_turn(
        thread_id="chat_terminal_partial",
        turn_id=first.turn.id,
        operation_id=first.turn.operation_id or "",
        user_input="question",
        assistant_message="late partial",
        role="nahida",
        mode="普通",
        model="flash",
        route_snapshot={},
        rag_snapshot={},
        conversation_instruction="",
    )

    assert changed is False
    assert stored.status == "superseded"
    assert repository.get_chat_turn(first.turn.id).status == "superseded"


def test_the_explicit_deep_prefix_gets_the_larger_answer_ceiling():
    from types import SimpleNamespace

    from src.application.chat_service import ChatService

    service = object.__new__(ChatService)
    service.dependencies = SimpleNamespace(chat_max_tokens=lambda _mode: 8192)
    prepared = SimpleNamespace(
        messages=[],
        turn=SimpleNamespace(user_message="请深度研究：Godot Jolt 限制"),
        runtime_modes=SimpleNamespace(performance_mode="standard"),
        route={},
    )

    assert service._answer_max_tokens(prepared) == 16384


def test_continuation_passes_the_prior_research_trace_to_the_resolver(tmp_path):
    service, _ = _service(tmp_path)
    trace = WebToolTrace(
        calls=(
            {
                "name": "web_read",
                "arguments": {"url": "https://docs.example/guide"},
                "result": {
                    "ok": True,
                    "url": "https://docs.example/guide",
                    "content": "stored body " * 120,
                    "source_id": "S01",
                    "read_id": "R01",
                },
            },
        ),
        research_tasks=(
            {"content": "read official docs", "status": "in_progress"},
        ),
        stop_reason="deadline",
        require_discovery=False,
    )
    seen: dict = {}

    def resolver(*_args, **kwargs):
        seen.update(kwargs)
        return trace

    service = ChatService(
        service.repository,
        replace(service.dependencies, resolve_web_tools=resolver),
    )
    first = service.start_turn(
        ChatCommand(user_input="Find current FastAPI information", thread_id="chat_resume")
    )
    interrupted = service.interrupt_turn(first, "partial ")

    service.start_turn(
        ChatCommand(
            user_input="Find current FastAPI information",
            thread_id="chat_resume",
            continuation_of_turn_id=first.turn.id,
            turn_id=first.turn.id,
            partial_reply="partial ",
        )
    )

    resume = seen["resume_trace"]
    assert interrupted.status == "interrupted"
    assert resume["stop_reason"] == "deadline"
    assert resume["calls"][0]["result"]["read_id"] == "R01"
    assert resume["research_tasks"][0]["status"] == "in_progress"


def test_a_keep_researching_turn_reuses_the_latest_trace_in_the_thread(tmp_path):
    service, _ = _service(tmp_path)
    trace = WebToolTrace(
        calls=(
            {
                "name": "web_read",
                "arguments": {"url": "https://docs.example/guide"},
                "result": {
                    "ok": True,
                    "url": "https://docs.example/guide",
                    "content": "stored body " * 120,
                    "source_id": "S01",
                    "read_id": "R01",
                },
            },
        ),
        research_tasks=(
            {"content": "finish the comparison", "status": "pending"},
        ),
        stop_reason="deadline",
        require_discovery=False,
    )
    seen: dict = {}

    def resolver(*_args, **kwargs):
        seen.update(kwargs)
        return trace

    service = ChatService(
        service.repository,
        replace(service.dependencies, resolve_web_tools=resolver),
    )
    first = service.start_turn(
        ChatCommand(
            user_input="Find current FastAPI information", thread_id="chat_keep"
        )
    )
    service.interrupt_turn(first, "partial ")

    service.start_turn(
        ChatCommand(
            user_input="继续",
            thread_id="chat_keep",
            chat_history=[
                {"role": "user", "content": "研究：FastAPI 官方文档"}
            ],
        )
    )

    resume = seen["resume_trace"]
    assert resume["calls"][0]["result"]["read_id"] == "R01"
    assert resume["research_tasks"][0]["status"] == "pending"
