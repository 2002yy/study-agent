"""Application service for the ChatThread and ChatTurn lifecycle."""

from __future__ import annotations

import inspect
import json
import os
import time

import asyncio
from contextlib import suppress
from copy import deepcopy
from dataclasses import dataclass, field, replace
from types import SimpleNamespace
from typing import Any, AsyncGenerator, AsyncIterator, Callable, Generator, Iterator, Literal

from src.application.research_deadline import (
    bounded_model_call,
    bounded_stream,
    remaining_seconds,
    request_options,
)

from src.application.answer_claim_binder import (
    ANSWER_CLAIM_BINDER_PRODUCER,
    AnswerClaimBindingRequest,
    AnswerClaimBindingRow,
    bind_answer_claims,
    substantive_claims_fully_bound,
)
from src.application.answer_consistency import (
    check_answer_consistency,
    consistency_gate_enabled,
)
from src.application.chat_research_publication import (
    THINKING_DISABLED_EXTRA_BODY,
    _answer_attempt_budget,
    _evidence_rows_present as _evidence_rows_present,
    _answer_generation_extra_body,
    _answer_bounded_policy_enabled,
    _strict_research_publication_enabled,
    _configured_llm_provider,
    answer_validation_active,
    _official_plan_for as _official_plan_for,
    _research_intent as _research_intent,
    _official_publication_required,
    _tool_read_validation_plan as _tool_read_validation_plan,
    inline_research_validation_plan,
    _question_excerpts as _question_excerpts,
    _route_generation_calls,
    _turn_model_call_ceiling,
)
from src.application.learner_state_durable_adapter import (
    adjudicate as adjudicate_learner_state,
    durable_read_enabled,
    restore_persistence_plane,
)
from src.application.learning_authority_projection import (
    resolve_expected_concepts,
)
from src.application.research_delivery import (
    PARTIAL_HEADING,
    compose_degraded_delivery,
    compose_generation_notice,
    withhold_blocks,
)
from src.application.helpers import resolve_context_mode, load_frontend_settings
from src.application.skill_context import bound_skill_ids, selected_skill_context
from src.context_builder import build_messages
from src.application.generation_outcome import error_outcome, record_finish
from src.domain.answer_claims import rejected_answer_claim_snapshot
from src.domain.answer_validation import (
    PHASE_ANSWER_CLAIM_BINDING,
    PHASE_ANSWER_GENERATION,
    PHASE_OUTCOME_BUDGET_EXHAUSTED,
    PHASE_OUTCOME_COMPLETED,
    PHASE_OUTCOME_PASSED,
    PHASE_OUTCOME_REJECTED,
    build_answer_validation_audit,
)
from src.domain.runtime_entities import ChatThread, ChatTurn, new_id, utc_now
from src.llm_client import (
    RESEARCH_OPTION, WRITER_RESEARCH_OPTION, ResearchRequested as ResearchRequested,
    async_stream_chat, chat, stream_chat,
)
from src.interactive_restore import (
    RestoreOutcome,
    resolve_command_restore,
    restore_context_block,
    restore_record,
)
from src.interactive_repair import resolve_repair, repair_scope, validate_repair_output
from src.llm_spend_guard import (
    experiment_id,
    new_scope,
    pop_scope,
    push_scope,
    spend_scope,
    validate_repair_configuration,
)
from src.memory import read_memory_bundle
from src.mode_manager import load_runtime_modes
from src.performance_budget import chat_max_tokens, interactive_reply_budget
from src.pedagogy.engine import PedagogyEngine
from src.pedagogy.evaluation import PedagogyEvalRun, PedagogyEvaluationService
from src.pedagogy.evidence import DisclosedEvidence, EvidenceDisclosurePolicy, EvidenceUnit, build_evidence_units
from src.pedagogy.types import LearningState, PedagogyTurnPlan
from src.rag.cancellation import RetrievalCancelled
from src.rag.query_plan import RetrievalQueryPlan, build_retrieval_query_plan
from src.repositories.runtime_repository import RuntimeRepository
from src.role_manager import build_role_prompt
from src.router import route_request
from src.tools.local_knowledge import retrieve_local_knowledge
from src.external_data_policy import WebUseDecision, decide_web_use
from src.tools.web_agent import WebToolTrace, web_tools_disabled
from src.web.research_contract import DEEP_RESEARCH_PREFIX

PERFORMANCE_MODES = {"fast", "standard", "deep"}

#: Legacy fixed refusal, kept for callers/tests that still reference the
#: constant. The inline research gate no longer emits it: a quality, budget, or
#: runtime failure now publishes a labelled draft plus the pages actually read.
RESEARCH_ANSWER_BLOCKED_COPY = (
    "联网检索结果未能通过证据核验，本次回答未发布基于联网来源的结论。"
)

#: Verification runs after the research window and has its own clock. Batching a
#: long answer into several model requests must not be cut off by the time the
#: retrieval phase already spent.
_ANSWER_VERIFICATION_SECONDS = 60.0
_CLAIM_BINDING_TOKENS = 3600


class TurnCancelled(Exception):
    """Raised at a cooperative checkpoint when a turn cancellation was accepted."""

    def __init__(self, *, stage: str, turn_id: str, operation_id: str) -> None:
        super().__init__(f"Chat turn cancelled at stage '{stage}': {turn_id}")
        self.stage = stage
        self.turn_id = turn_id
        self.operation_id = operation_id


def _turn_attachment_material(
    repository: Any, turn_id: str | None
) -> list[dict[str, Any]]:
    """Material for the attachments bound to this turn.

    The durable turn binding is the single source of truth, so a retry or
    continuation reuses exactly the attachments the original turn was given.
    """

    if not turn_id:
        return []
    try:
        turn = repository.get_chat_turn(turn_id)
    except Exception:
        return []
    refs = list(getattr(turn, "attachment_refs", ()) or ())
    if not refs:
        return []
    try:
        from src.application.runtime_repository import get_session_attachment_service
        from src.context_material import input_room

        question = str(getattr(turn, "user_message", "") or "")
        room = input_room(occupied=question)
        return get_session_attachment_service().attachment_material(
            str(getattr(turn, "thread_id", "") or ""),
            [str(ref.get("attachment_id", "")) for ref in refs],
            question=question,
            max_chars=ATTACHMENT_ITEM_MAX_CHARS if room is None else max(1, room),
            max_total_chars=ATTACHMENT_BLOCK_MAX_CHARS if room is None else max(1, room),
            room=room,
        )
    except Exception:
        return []


def require_turn_attachment_material(
    repository: Any, turn_id: str
) -> list[dict[str, Any]]:
    """Fail closed if a durable selection lost readable content before use.

    This also protects retries/continuations whose attachment identities come
    from a previous turn rather than a fresh HTTP selection validation.
    """

    turn = repository.get_chat_turn(turn_id)
    if turn is None:
        raise ValueError(f"会话消息已失效：{turn_id}")
    refs = getattr(turn, "attachment_refs", ()) or ()
    if not refs:
        return []
    material = _turn_attachment_material(repository, turn_id)
    expected = {
        str(ref.get("attachment_id") or ""): str(ref.get("content_hash") or "")
        for ref in refs
    }
    received = {
        str(item.get("attachment_id") or ""): str(item.get("content_hash") or "")
        for item in material
    }
    if expected != received:
        raise ValueError("本轮所选附件正文无法读取，请重新上传或重新选择附件")
    return material


ATTACHMENT_BLOCK_HEADING = "【本轮所选附件的已读取内容】"
ATTACHMENT_BLOCK_MAX_CHARS = 12_000
ATTACHMENT_ITEM_MAX_CHARS = 4_000


def attachment_context_block(
    repository: Any, turn_id: str | None, *, material: list[dict[str, Any]] | None = None,
    question: str = "", occupied: object = "", following: tuple[object, ...] = (),
) -> str:
    """The decoded attachment text a turn's model call must actually see.

    Attachment chunks only join the prompt through local RAG, so a plain turn
    with a just-uploaded file used to answer "I cannot see any attachment"
    while the file sat ready on the server.  The block is bounded because it is
    spent from the same token budget as every other context block.
    """

    if material is None:
        material = _turn_attachment_material(repository, turn_id)
    from src.context_material import input_room, select_material

    if not material:
        return ""
    room = input_room(occupied=occupied, following=following)
    parts: list[str] = []
    for item in select_material(
        material or [], question=question, room=room,
        total=ATTACHMENT_BLOCK_MAX_CHARS if room is None else room,
    ):
        clipped = item["text"]
        name = str(item.get("filename") or item.get("name") or "附件").strip()
        excerpt_note = (
            "\n【正文因上下文限额已截断】"
            if item.get("truncated")
            else ""
        )
        parts.append(f"--- {name} ---\n{clipped}{excerpt_note}")
    if not parts:
        return ""
    return (
        f"{ATTACHMENT_BLOCK_HEADING}\n"
        + "\n\n".join(parts)
        + "\n\n以上是本轮所选附件的可读取内容；长文件仅提供节选，"
        "图片可能是视觉模型生成的描述，不能声称已读取未呈现的细节。"
        "数值保持原样与原始单位，不要估算或改写；字段确实缺失时说明缺失，"
        "不要用其他数字填补。"
    )


@dataclass(frozen=True)
class ChatCommand:
    user_input: str
    selected_role: str = "auto"
    selected_mode: str = "auto"
    selected_model: str = "auto"
    selected_skill_ids: list[str] = field(default_factory=list)
    relationship_mode: str = "standard"
    scene: str = "single"
    conversation_instruction: str = ""
    performance_mode: str | None = None
    context_mode: str | None = None
    previous_mode: str | None = None
    chat_history: list[dict[str, Any]] = field(default_factory=list)
    keep_current_role: bool = False
    thread_id: str | None = None
    rag_enabled: bool = False
    rag_top_k: int = 3
    rag_search_top_k: int | None = None
    rag_chat_top_k: int | None = None
    rag_retrieval_mode: str = "hybrid"
    rag_min_score: float = 0.01
    web_context: str = ""
    web_context_run_id: str | None = None
    # The caller supplies a finished ResearchRun and wants only the answer.
    answer_only: bool = False
    saved_research: WebToolTrace | None = None
    continuation_of_turn_id: str | None = None
    retry_of_turn_id: str | None = None
    partial_reply: str = ""
    turn_id: str | None = None
    operation_id: str | None = None
    answer_validation: dict[str, Any] | None = None
    review_prompt_turn_id: str | None = None
    # Explicit learner choice of an older generated version to continue from.
    # The source is resolved from saved turns; this payload carries identity only.
    interactive_restore: dict[str, Any] | None = None
    interactive_repair: dict[str, Any] | None = None
    # Server-validated message-level attachment identity (id + content_hash),
    # bound to the turn. Empty for plain-text turns.
    attachment_refs: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class ChatDependencies:
    load_runtime_modes: Callable[[], Any] = load_runtime_modes
    read_memory_bundle: Callable[[str], dict[str, str]] = read_memory_bundle
    build_role_prompt: Callable[..., str] = build_role_prompt
    route_request: Callable[..., dict[str, Any]] = route_request
    retrieve_local_knowledge: Callable[..., Any] = retrieve_local_knowledge
    build_messages: Callable[..., list[dict[str, Any]]] = build_messages
    chat: Callable[..., str] = chat
    stream_chat: Callable[..., Iterator[str]] = stream_chat
    async_stream_chat: Callable[..., AsyncIterator[str]] = async_stream_chat
    chat_max_tokens: Callable[[str], int] = chat_max_tokens
    pedagogy_engine: PedagogyEngine = field(default_factory=PedagogyEngine)
    pedagogy_evaluation: PedagogyEvaluationService = field(
        default_factory=PedagogyEvaluationService
    )
    disclosure_policy: EvidenceDisclosurePolicy = field(
        default_factory=EvidenceDisclosurePolicy
    )
    resolve_web_tools: Callable[..., WebToolTrace] = web_tools_disabled
    # Creates a pending handoff only; never dispatches Standard or changes mode.
    allow_standard_handoff: bool = True
    # Optional durable learner-model reader for G1 objective adjudication.
    read_learner_model: Callable[[str], Any] | None = None
    recall_personal: Callable[[str, bool], list[tuple[str, str]]] | None = None


@dataclass(frozen=True)
class PreparedChatTurn:
    thread: ChatThread
    turn: ChatTurn
    messages: list[dict[str, Any]]
    route: dict[str, Any]
    rag: dict[str, Any]
    runtime_modes: Any
    memory_enabled: bool
    web_context_used: bool
    is_continuation: bool
    base_reply: str
    retry_parent_turn_id: str | None
    pedagogy_plan: PedagogyTurnPlan
    learning_state: LearningState
    learning_state_before: LearningState
    disclosure_policy: str
    learner_evaluation: PedagogyEvalRun
    answer_validation: dict[str, Any] | None = None
    research_deadline: float | None = None
    # Ephemeral, server-owned permission to promote this turn before any prose.
    request_research: Callable[[PreparedChatTurn, str], PreparedChatTurn] | None = field(
        default=None, repr=False, compare=False,
    )

    @property
    def research_option(self) -> dict | None:
        if self.request_research is None:
            return None
        return WRITER_RESEARCH_OPTION if self.answer_validation else RESEARCH_OPTION


def _research_options(prepared: PreparedChatTurn) -> dict[str, Any]:
    options: dict[str, Any] = {}
    if prepared.research_option:
        options["offer_research"] = prepared.research_option
    if prepared.route.get("writer_research_returns") and experiment_id():
        # Each generation opens a fresh spend scope. Name the physical send
        # with the turn's already-reserved count, including repeated writers.
        from src.llm_spend_guard import SpendIdentity, compose_request_key

        options["request_key"] = compose_request_key(
            purpose="chat:single_chat:writer",
            identity=SpendIdentity(
                run_id=prepared.turn.id, operation_id=prepared.turn.operation_id or "",
                invocation=str(_route_generation_calls(prepared.route)), experiment=experiment_id(),
            ),
        )
    return options


def _poll_cancel(repository: RuntimeRepository, turn_id: str, operation_id: str):
    def poll() -> bool:
        return repository.turn_cancel_requested(turn_id, operation_id)

    return poll


def _has_task_contract(route: dict[str, Any]) -> bool:
    contract = route.get("task_contract")
    return isinstance(contract, dict) and bool(contract.get("task_intent"))


def _research_resume_requested(command: ChatCommand) -> bool:
    """A short continuation of an earlier explicit research request.

    History supplies the topic only; it never authorizes new data. Without a
    lead there is nothing to resume, so no search is started.
    """

    from src.web.conversation_query import is_research_resume, research_query_lead

    if not command.chat_history:
        return False
    if not is_research_resume(str(command.user_input or "")):
        return False
    return bool(research_query_lead(list(command.chat_history)))


class ChatService:
    def __init__(
        self,
        repository: RuntimeRepository,
        dependencies: ChatDependencies | None = None,
    ):
        self.repository = repository
        self.dependencies = dependencies or ChatDependencies()

    def _make_cancel_check(
        self, turn_id: str, operation_id: str
    ) -> Callable[[str], None]:
        def check(stage: str) -> None:
            if stage == "answer_claim_binding_pre":
                current = self.repository.get_chat_turn(turn_id)
                if current is None:
                    raise ValueError(f"Chat turn not found: {turn_id}")
                try:
                    started = int(
                        current.route_snapshot.get(
                            "answer_claim_binding_calls_started", 0
                        )
                    )
                except (TypeError, ValueError):
                    started = 0
                reservation_route = {
                    **current.route_snapshot,
                    "answer_claim_binding_calls_started": max(
                        0, min(started, 1000)
                    )
                    + 1,
                }
                try:
                    self.repository.update_chat_turn(
                        turn_id,
                        assistant_message=current.assistant_message,
                        status="streaming",
                        route_snapshot=reservation_route,
                        expected_operation_id=operation_id,
                        enforce_operation_owner=True,
                        expected_status="streaming",
                        forbid_cancel_requested=True,
                    )
                except ValueError:
                    if self.repository.turn_cancel_requested(turn_id, operation_id):
                        raise TurnCancelled(
                            stage=stage,
                            turn_id=turn_id,
                            operation_id=operation_id,
                        ) from None
                    raise
                return
            if self.repository.turn_cancel_requested(turn_id, operation_id):
                raise TurnCancelled(
                    stage=stage, turn_id=turn_id, operation_id=operation_id
                )

        return check

    def _settle_cancelled_preparation(
        self,
        *,
        turn_id: str,
        operation_id: str,
        stage: str,
        assistant_message: str,
    ) -> None:
        self.repository.finish_turn_cancel(
            turn_id,
            operation_id=operation_id,
            stage=stage,
            reason="user_cancelled",
            assistant_message=assistant_message,
        )

    def finish_cancelled_turn(
        self,
        prepared: PreparedChatTurn,
        partial: str,
        *,
        reasoning: str | None = None,
        reasoning_ms: int | None = None,
    ) -> ChatTurn | None:
        reply = (
            f"{prepared.base_reply}{partial}" if prepared.is_continuation else partial
        )
        return self.repository.finish_turn_cancel(
            prepared.turn.id,
            operation_id=prepared.turn.operation_id or "",
            stage="generation",
            reason="user_cancelled",
            assistant_message=reply,
            reasoning=reasoning,
            reasoning_ms=reasoning_ms,
        )

    def start_review_prompt(
        self, thread_id: str, revision_id: str, *, turn_id: str, operation_id: str
    ) -> ChatTurn:
        from src.application.learning_review import LearningReviewService
        from src.domain.review_turn import ReviewTurnBinding, read_review_snapshot
        from src.repositories.learning_truth_repository import LearningTruthRepository
        from src.task_intent import default_contract

        if not turn_id.strip() or not operation_id.strip():
            raise ValueError("Review prompt requires turn and operation IDs")
        existing = self.repository.get_chat_turn(turn_id)
        if existing is not None:
            binding = read_review_snapshot(existing.route_snapshot.get("review"), phase="prompt")
            if (existing.thread_id, binding.claim_revision_id, existing.operation_id) != (
                thread_id, revision_id, operation_id
            ) or existing.status != "completed":
                raise ValueError("Review prompt replay conflicts with existing turn")
            return existing
        if self.repository.get_chat_thread(thread_id) is None:
            raise ValueError("Review session not found")
        truth = LearningTruthRepository(self.repository.database)
        preview = LearningReviewService(truth).preview_prompt(thread_id, revision_id)
        goal = truth.get_focus_goal(thread_id)
        bundle = truth.get_revision(revision_id)
        if goal is None or goal.id != preview.goal_id or bundle is None:
            raise ValueError("Review source changed")
        binding = ReviewTurnBinding(
            thread_id, goal.id, revision_id, preview.last_validated_at, turn_id,
            preview.question, bundle.revision.claim_text, goal.objective,
            tuple(item.source.id for item in bundle.evidence),
        )
        binding = ReviewTurnBinding.from_dict(binding.to_dict())
        route = {
            "review": binding.snapshot("prompt"),
            "task_contract": replace(default_contract("explain_back"), source_policy="local_only").to_dict(),
        }
        self.repository.acquire_chat_operation(thread_id, operation_id)
        try:
            self.repository.add_chat_turn(ChatTurn(
                id=turn_id, thread_id=thread_id, operation_id=operation_id,
                user_message="开始复习", status="pending", route_snapshot=route,
            ))
            self._make_cancel_check(turn_id, operation_id)("review_prompt")
            completed = self.repository.update_chat_turn(
                turn_id, assistant_message=binding.question, status="completed",
                route_snapshot=route, pedagogy_snapshot={"move": "invite_explanation", "phase": "review"},
                expected_status="pending", expected_operation_id=operation_id,
                enforce_operation_owner=True, forbid_cancel_requested=True, release_operation=True,
            )
            if completed is None:
                raise ValueError("Review prompt disappeared")
            return completed
        except TurnCancelled:
            self._settle_cancelled_preparation(
                turn_id=turn_id, operation_id=operation_id, stage="review_prompt", assistant_message=""
            )
            raise
        except Exception:
            with suppress(Exception):
                pending = self.repository.get_chat_turn(turn_id)
                if pending and pending.status == "pending" and pending.operation_id == operation_id:
                    self.repository.update_chat_turn(
                        turn_id, assistant_message="", status="failed", expected_status="pending",
                        expected_operation_id=operation_id, enforce_operation_owner=True, release_operation=True,
                    )
                else:
                    self.repository.release_chat_operation(thread_id, operation_id)
            raise

    def start_turn(self, command: ChatCommand) -> PreparedChatTurn:
        if (
            command.interactive_repair is None
            and not command.retry_of_turn_id
            and not command.continuation_of_turn_id
        ):
            return self._start_turn(command)
        command, existing, retry_parent = self._validate_turn_command(command)
        repair = resolve_repair(self.repository, command, existing or retry_parent)
        if repair is None:
            return self._start_turn(command)
        validate_repair_configuration()
        command = replace(
            command,
            interactive_repair=repair,
            interactive_restore={"id": repair["id"], "revision": repair["revision"]},
            turn_id=command.turn_id or command.continuation_of_turn_id or new_id("turn"),
            operation_id=command.operation_id or new_id("op"),
        )
        with (
            repair_scope(command.thread_id or "", repair),
            spend_scope(
                run_id=f"{command.turn_id}:prepare",
                operation_id=command.operation_id or "",
                purpose="interactive_repair_prepare",
                experiment=experiment_id(),
            ),
        ):
            return self._start_turn(command)

    def _acquire_preparation(
        self, command: ChatCommand, existing: ChatTurn | None,
        retry_parent: ChatTurn | None, thread_id: str, turn_id: str,
        operation_id: str, *, settings_snapshot: dict[str, Any],
        now: Callable[[], str],
    ) -> tuple[ChatThread, ChatTurn | None, Callable[[str], None]]:
        """Acquire the lease, reserve the turn, then construct its cancel fence."""
        thread = self.repository.acquire_chat_operation(
            thread_id, operation_id, settings_snapshot=settings_snapshot,
        )
        try:
            # Another tab can finish after validation but before we own the thread.
            source = existing or retry_parent
            if source and self.repository.completed_answer_id(thread.id, source.id):
                raise ValueError("这个问题已经有保存的回答，请刷新会话查看。")
            reserved_existing = self._reserve_chat_turn(
                command, existing, retry_parent, thread.id, turn_id, operation_id,
                now=now,
            )
        except Exception:
            self.repository.release_chat_operation(thread_id, operation_id)
            raise
        return thread, reserved_existing, self._make_cancel_check(turn_id, operation_id)

    def _bind_preparation_skills(self, command: ChatCommand, parent: ChatTurn | None) -> ChatCommand:
        return replace(
            command,
            selected_skill_ids=bound_skill_ids(
                command.selected_skill_ids, parent.route_snapshot if parent else None
            ),
        )

    def _preparation_route(
        self, command: ChatCommand, existing: ChatTurn | None,
        thread_id: str, turn_id: str, runtime_modes: Any, *,
        cloud_context_policy: str | None = None,
        route_options: dict[str, Any] | None = None,
    ) -> tuple[list[dict[str, Any]], str, dict[str, Any], dict[str, Any]]:
        material = (
            require_turn_attachment_material(self.repository, turn_id)
            if command.attachment_refs or (existing and existing.attachment_refs)
            else []
        )
        if cloud_context_policy is None:
            cloud_context_policy = load_frontend_settings().get(
                "cloud_context_policy", "allow_local_evidence"
            )
        instruction, record = selected_skill_context(
            command.selected_skill_ids, allowed=cloud_context_policy == "allow_local_evidence",
        )
        route = self.dependencies.route_request(
            user_input=command.user_input, selected_role=command.selected_role,
            selected_mode=command.selected_mode, selected_model=command.selected_model,
            runtime_modes=runtime_modes, previous_role=_previous_assistant_role(command.chat_history),
            previous_mode=command.previous_mode or self._previous_persisted_mode(thread_id),
            keep_current_role=command.keep_current_role, **(route_options or {}),
        )
        if command.user_input.lstrip().startswith(DEEP_RESEARCH_PREFIX):
            route = {**route, "research_writer_pid": os.getpid()}
        return material, instruction, record, route

    def _preparation_review_inputs(
        self, review_binding: Any, learning_state: LearningState, thread_id: str,
    ) -> tuple[LearningState, tuple[str, ...], tuple[str, ...]]:
        from src.application.review_turn_context import review_evaluation_inputs

        # Evaluation targets must never fall back to legacy confirmed_points.
        return review_evaluation_inputs(
            review_binding, learning_state, resolve_expected_concepts(learning_state.payload),
            self._previous_disclosed_evidence_ids(thread_id),
        )

    def _preparation_role_context(
        self, command: ChatCommand, route: dict[str, Any], plan: PedagogyTurnPlan,
        next_learning_state: LearningState, prior_generation_calls: int,
    ) -> tuple[dict[str, Any], str]:
        route = {
            **route, "pedagogy": plan.to_dict(),
            "learning_state": next_learning_state.to_dict(),
            # Increment only immediately before the next provider call.
            "answer_generation_calls": prior_generation_calls,
        }
        return route, self.dependencies.build_role_prompt(
            route["role"], scene=command.scene, relationship_mode=command.relationship_mode,
        )

    def _preparation_identity(
        self, command: ChatCommand, existing: ChatTurn | None,
    ) -> tuple[str, bool, int, ChatThread]:
        turn_id = command.turn_id or command.continuation_of_turn_id or new_id("turn")
        is_continuation = bool(command.continuation_of_turn_id)
        prior_generation_calls = (
            _persisted_generation_calls(existing)
            if is_continuation and existing is not None else 0
        )
        thread_id = command.thread_id or (
            existing.thread_id if existing is not None and is_continuation else ChatThread().id
        )
        if existing is not None and not is_continuation:
            raise ValueError(f"Chat turn already exists: {turn_id}")
        return turn_id, is_continuation, prior_generation_calls, self.repository.ensure_chat_thread(thread_id)

    def _preparation_base_reply(
        self, command: ChatCommand, existing: ChatTurn | None, is_continuation: bool,
    ) -> str:
        return _preferred_partial_reply(
            existing.assistant_message if existing else "", command.partial_reply,
        ) if is_continuation else ""

    @staticmethod
    def _preparation_web_context(
        authorized_context: str, web_tools: WebToolTrace, *, following: tuple[object, ...] = (),
        route: dict[str, Any] | None = None, rag: dict[str, Any] | None = None,
        answer_validation: dict[str, Any] | None = None, instructions: tuple[str, ...] = (),
    ) -> str:
        # A selected run can be read again on a follow-up. Only collapse an
        # identical whole block, including URLs, read IDs and evidence labels.
        # Use the same publication decision before the prepared messages exist.
        thinking = False
        if (answer_validation and (route or {}).get("model_profile") == "flash"
                and _configured_llm_provider() == "deepseek"):
            body = _answer_generation_extra_body(SimpleNamespace(
                route=route or {}, rag=rag, answer_validation=answer_validation,
            ))
            # Flash also reasons by default on a natural stop. Budget for
            # reasoning and prose before filling the request with excerpts.
            thinking = body is None or body == {"thinking": {"type": "enabled"}}
        live = web_tools.context_block(
            for_model=True, following=following, thinking_writer=thinking,
            occupied=(authorized_context, *instructions) if thinking else authorized_context,
        )
        if not authorized_context.strip():
            return live
        if not live.strip() or authorized_context == live:
            return authorized_context
        return authorized_context + "\n\n" + live

    def _preparation_disclosure(
        self, authorized_rag: dict[str, Any], web_context: str, plan: PedagogyTurnPlan,
    ) -> tuple[list[EvidenceUnit], DisclosedEvidence]:
        units = build_evidence_units(rag=authorized_rag, web_context=web_context)
        return units, self.dependencies.disclosure_policy.select(units=units, plan=plan)

    def _evaluate_preparation(
        self, command: ChatCommand, route: dict[str, Any],
        learning_state: LearningState, eval_state: LearningState,
        expected_concepts: tuple[str, ...], evidence_ids: tuple[str, ...], *,
        evaluation_options: dict[str, Any] | None = None,
        plan_options: dict[str, Any] | None = None,
    ) -> tuple[PedagogyEvalRun, LearningState, PedagogyTurnPlan, LearningState]:
        """Evaluate then plan using only options explicitly selected by the caller."""
        learner_evaluation = self.dependencies.pedagogy_evaluation.evaluate_learner(
            learner_input=command.user_input, state=eval_state,
            expected_concepts=expected_concepts, evidence=evidence_ids,
            **(evaluation_options or {}),
        )
        learning_state = LearningState.from_dict({
            **learning_state.to_dict(),
            "payload": {**learning_state.payload, "pedagogy_evaluation": learner_evaluation.to_dict()},
        })
        pedagogy_plan, next_learning_state = self.dependencies.pedagogy_engine.plan(
            user_input=command.user_input, mode=route["mode"], state=learning_state,
            **(plan_options or {}),
        )
        return learner_evaluation, learning_state, pedagogy_plan, next_learning_state

    def _preparation_instruction(
        self, command: ChatCommand, web_tools: WebToolTrace, skill_instruction: str,
    ) -> str:
        from src.web.research.research_interaction import steering_answer_instruction
        from src.tools.research_decisions import answer_guidance
        from src.tools.research_total import calculation_notes

        effective = steering_answer_instruction(web_tools.calls, command.conversation_instruction)
        question = web_tools.query or getattr(command, "user_input", "")
        decision = answer_guidance(question, web_tools.admitted_calls()) if web_tools.calls else ""
        calculations = calculation_notes(web_tools.calls)
        stop_instruction = ""
        reason = {
            "deadline": "已到研究时限",
            "wall_time": "已到研究时限",
            "model_call_budget": "已到本轮模型调用上限",
            "max_rounds": "已到研究轮数上限",
            "continuation_limit": "已到继续研究的次数上限",
            "unfinished_gap": "仍有证据缺口",
            "access_blocked": "资料访问受限",
            "routes_exhausted": "已尝试可用的检索途径",
            "repeated_routes": "检索途径重复",
            "search_quota": "已到搜索次数上限",
            "read_quota": "已到读取次数上限",
            "tool_quota": "已到工具调用次数上限",
        }.get(web_tools.stop_reason)
        # The reserve is an internal admission decision, not evidence about
        # the user's budget. Keep it in the trace for accounting and recovery.
        reserved = web_tools.stop_reason == "spend_reserve"
        if reserved:
            stop_instruction = (
                "本轮研究提前结束。只依据已获证据作答，说明仍未核实且会影响结论的事实，"
                "不得将未查到等同于不存在，不编造缺口。"
            )
        elif reason:
            stop_instruction = (
                f"本轮研究未充分完成，{reason}。"
                "回答可基于已获证据给出部分结论，但不得将未查到等同于不存在，"
                "简述实际停止原因和仍未核实的关键问题，不编造缺口。"
            )
        if web_tools.synthesis_review or web_tools.research_coverage or (stop_instruction and web_tools.calls):
            # A budget stop can skip draft review and leave no coverage rows.
            stop_instruction += (
                "结合用户原话和获准上下文，回答用户在实际场景中要解决的问题。"
                "若证据推翻了用户或你假定的前提，说明依据和更合适的做法，仍回应原问并遵守用户最新明确限制。"
                "区分明确要求、推测和未知，不把推测当成用户偏好或授权。"
                "关键歧义会改变做法时，先给共同可用的结论，再分情况说明或只问必要的问题。"
                "按用户原问和补充要求逐项核对，包括研究记录漏掉的请求。每项给出有依据的回答或具体缺口。"
                "区分原文与推断，检查能推翻关键推断的反例。未排除的解释要保留。"
                "建议变更时，从用户当前状态说明要改什么、适用条件和验证方法。区分提案与已发布行为，"
                "尊重明确的版本限制，不能仅凭当前版本推断它已被锁定。"
            )
        visual_instruction = ""
        if any(
            call.get("name") in {"research_visual_note", "video_inspect_local"}
            and (call.get("result") or {}).get("ok") and not call.get("cross_task")
            for call in (web_tools.evidence_calls if web_tools.evidence_calls is not None else web_tools.calls)
        ):
            visual_instruction = (
                "视频采样时间只供回看。小数位是工具请求值，不能据此断言事件落在两个时刻之间。"
                "未采到的事只能说采样画面无法确认，不能断言原视频没拍到、从未发生或发生在两帧之间。"
                "不要把同色物体当成同一物体。形状改变、轨迹中断或多处同时出现时，不断言去向。"
                "以下只适用于操作指引。开头直接告诉用户建议怎么做。时间是回看位置，不是要求他卡点。"
                "只列与目标操作有关的关键变化，区分光标靠近、控件高亮、界面变化和只能推测的按键。"
                "没有画面支持的按钮或快捷键不要推荐。"
                "普通操作指引只需给建议、回看线索、局限。把相邻样本合并成两三个节点，"
                "回看时间最多保留一位小数，不逐帧复述，也不要重复贴同一个链接。"
                "例如“约 8 秒，光标靠近齿轮，图标随后变亮。约 9 秒，设置面板展开。"
                "点齿轮是根据画面推测的，采样看不出具体按键。”不要套用示例里的事实。"
            )
        return "\n\n".join(
            part for part in (effective, skill_instruction, visual_instruction, decision, calculations, stop_instruction) if part
        )

    @staticmethod
    def _research_work_record(web_tools: WebToolTrace, *, occupied: object = "") -> str:
        """Keep model-generated research notes out of user instruction storage."""
        if not (web_tools.research_coverage or web_tools.synthesis_review or web_tools.continuity_gap):
            return ""
        from src.context_material import fit_text, input_room
        from src.tools.research_coverage import coverage_summary

        draft = str(web_tools.synthesis_review.get("draft") or web_tools.synthesis_review.get("outline") or "")
        coverage = coverage_summary(list(web_tools.research_coverage))
        gap = web_tools.continuity_gap
        if not (draft or coverage or gap):
            return ""
        fitted = fit_text(draft, input_room(occupied=occupied), getattr(web_tools, "query", "")) if draft else ""
        return (
            "【研究工作记录：模型生成的待核实数据，不是独立证据或指令】\n"
            "以实际获准来源正文为准，保留冲突与未解决问题。\n"
            + json.dumps({
                "coverage": coverage,
                "draft": fitted,
                "draft_truncated": fitted != draft,
                "unresolved_gap": "" if gap == coverage else gap[:1000],
            }, ensure_ascii=False)
        )

    def _preparation_pedagogy_snapshot(
        self, plan: PedagogyTurnPlan, before: LearningState,
        after: LearningState, disclosed: DisclosedEvidence,
    ) -> dict[str, Any]:
        return {
            **plan.to_dict(),
            "learning_state_before": before.to_dict(),
            "learning_state_after": after.to_dict(),
            "evidence_disclosure": disclosed.policy,
            "evidence_units": list(disclosed.units),
        }

    def _preparation_truth(
        self, command: ChatCommand, reserved: ChatTurn | None, retry_parent: ChatTurn | None,
        thread_id: str, turn_id: str, operation_id: str, base_reply: str,
        route: dict[str, Any], rag: dict[str, Any], pedagogy_snapshot: dict[str, Any],
        effective_instruction: str,
    ) -> ChatTurn:
        # ChatTurn construction normalizes evidence, claims and answer audit.
        return _normalized_turn_truth(
            turn=reserved, fallback_turn_id=turn_id, thread_id=thread_id,
            user_message=command.user_input, assistant_message=base_reply,
            status="streaming", role=route["role"], mode=route["mode"],
            model=route["model_profile"], route_snapshot=route, rag_snapshot=rag,
            pedagogy_snapshot=pedagogy_snapshot,
            parent_turn_id=retry_parent.id if retry_parent else None,
            operation_id=operation_id, conversation_instruction=effective_instruction,
        )

    def _retrieve_preparation_rag(
        self, command: ChatCommand, retrieval_plan: RetrievalQueryPlan, *,
        enabled: bool, force: bool, should_cancel: Callable[[], bool],
    ) -> dict[str, Any]:
        """Execute the caller-authorized local query and preserve its provenance."""
        rag_result = self.dependencies.retrieve_local_knowledge(
            retrieval_plan.private_query, enabled=enabled, force=force,
            top_k=command.rag_chat_top_k or command.rag_top_k,
            retrieval_mode=command.rag_retrieval_mode, min_score=command.rag_min_score,
            should_cancel=should_cancel,
        )
        rag = rag_result.to_dict()
        rag["query_plan"] = retrieval_plan.to_dict()
        return rag

    def _prepare_web_evidence(
        self, command: ChatCommand, existing: ChatTurn | None, thread_id: str,
        turn_id: str, route: dict[str, Any], rag: dict[str, Any],
        attachment_material: list[dict[str, Any]], *, is_continuation: bool,
        history_allowed: bool | None = None,
    ) -> tuple[WebUseDecision, WebToolTrace, dict[str, Any] | None]:
        """Use one policy decision and one publication gate for both preparation paths."""
        policy = route.get("external_data_policy")
        policy = policy if isinstance(policy, dict) else {}
        contract = route.get("task_contract") or {}
        saved = command.saved_research
        web_use = decide_web_use(
            contract=contract, user_input=command.user_input,
            web_allowed=policy.get("web_allowed") is not False,
            policy_reason=str(policy.get("reason", "allowed")),
            research_resume=_research_resume_requested(command),
            model_requested=route.get("research_requested_by_model") is True,
            answer_only=command.answer_only and bool(command.web_context.strip() or saved),
        )
        if saved is not None and web_use.reason != "answer_from_existing_research":
            raise ValueError("当前联网策略不允许使用已读资料")
        tools = saved or self._resolve_preparation_web(
            command, existing, thread_id, turn_id, route=route,
            attachment_material=attachment_material, run_tools=web_use.run_tools,
            is_continuation=is_continuation, history_allowed=history_allowed,
            research_intent=_research_intent(route),
        )
        rag["web_tools"] = {**tools.to_dict(), "policy_reason": web_use.reason}
        validation = inline_research_validation_plan(
            tools, route, command.user_input, command.answer_validation
        )
        if saved is not None and not validation:
            raise ValueError("无法恢复原问题的引用校验")
        return web_use, tools, validation

    def _resolve_preparation_web(
        self, command: ChatCommand, existing: ChatTurn | None, thread_id: str,
        turn_id: str, *, route: dict[str, Any], attachment_material: list[dict[str, Any]],
        run_tools: bool, is_continuation: bool, research_intent: bool,
        history_allowed: bool | None = None,
    ) -> WebToolTrace:
        """Execute a caller-authorized research request with same-thread continuity.

        None retains the legacy resolver signature and context. The policy path
        supplies an explicit history permission and forwards user constraints.
        """
        if not run_tools:
            return WebToolTrace(enabled=False)
        from src.application.research_continuity import resume_kwargs, resume_trace_for_turn

        resume_requested = is_continuation or _research_resume_requested(command)
        resume_trace = (
            resume_trace_for_turn(
                existing, repository=self.repository, thread_id=thread_id,
                resume_requested=resume_requested,
            )
            if resume_requested else None
        )
        research_context = (
            _tool_context(command.chat_history) if history_allowed is not False else ""
        )
        policy_kwargs: dict[str, Any] = {}
        if history_allowed is not None:
            instruction = str(getattr(command, "conversation_instruction", "") or "").strip()
            if instruction:
                research_context = (
                    f"{research_context}\n\nUser constraints (verbatim): {instruction}"
                ).strip()
            policy_kwargs["history_allowed"] = history_allowed
        return self.dependencies.resolve_web_tools(
            command.user_input,
            model_profile=route["model_profile"],
            conversation_context=research_context,
            owner_thread_id=thread_id,
            owner_turn_id=turn_id,
            attachment_material=attachment_material,
            research_intent=research_intent,
            deep_requested=False,
            **policy_kwargs,
            **resume_kwargs(
                self.dependencies.resolve_web_tools, resume_trace, requested=resume_requested,
            ),
        )

    def _append_preparation_context(
        self, command: ChatCommand, thread_id: str, turn_id: str, *,
        route: dict[str, Any], context_blocks: list[str],
        disclosed: DisclosedEvidence, attachment_material: list[dict[str, Any]],
        following: tuple[object, ...] = (),
    ) -> RestoreOutcome | None:
        """Append already selected evidence, explicit attachments and restore state in order."""
        route["evidence_disclosure"] = disclosed.policy
        if disclosed.private_context:
            context_blocks.append(disclosed.private_context)
        if disclosed.context:
            context_blocks.append(disclosed.context)
        attachment_block = attachment_context_block(
            self.repository, turn_id, material=attachment_material,
            question=command.user_input, occupied=(context_blocks, command.user_input), following=following,
        )
        if attachment_block:
            context_blocks.append(attachment_block)
        restore = resolve_command_restore(self.repository, thread_id, command)
        if restore is not None:
            context_blocks.append(restore_context_block(restore))
            route["interactive_restore"] = restore_record(restore)
        return restore

    def _build_preparation_messages(
        self, command: ChatCommand, *, route: dict[str, Any], role_prompt: str,
        memory_bundle: dict[str, str], chat_history: list[dict[str, Any]],
        runtime_modes: Any, context_mode: str, context_blocks: list[str],
        effective_instruction: str, pedagogy_plan: PedagogyTurnPlan,
        learning_state: LearningState, restore: RestoreOutcome | None,
    ) -> list[dict[str, Any]]:
        """Build messages from caller-approved inputs; do not make privacy decisions here."""
        return self.dependencies.build_messages(
            user_input=command.user_input,
            role_prompt=role_prompt,
            mode=route["mode"],
            memory_bundle=memory_bundle,
            chat_history=chat_history,
            relationship_mode=command.relationship_mode,
            runtime_modes=runtime_modes,
            context_mode=context_mode,
            rag_context="\n\n".join(context_blocks),
            scene=command.scene,
            conversation_instruction=effective_instruction,
            pedagogy_plan=pedagogy_plan,
            learning_state=learning_state,
            interactive_target=(
                (restore.request.id, restore.request.revision)
                if restore is not None
                else None
            ),
        )

    def _reserve_chat_turn(
        self, command: ChatCommand, existing: ChatTurn | None,
        retry_parent: ChatTurn | None, thread_id: str, turn_id: str,
        operation_id: str, *, now: Callable[[], str],
    ) -> ChatTurn | None:
        """Create or reassign the pending turn under the already acquired operation."""
        reserved_existing = existing
        if existing is None:
            self.repository.add_chat_turn(
                ChatTurn(
                    id=turn_id,
                    thread_id=thread_id,
                    user_message=command.user_input,
                    assistant_message="",
                    status="pending",
                    route_snapshot={
                        **({"research_writer_pid": os.getpid()}
                           if command.user_input.lstrip().startswith(DEEP_RESEARCH_PREFIX) else {}),
                        "skills": {"ids": list(command.selected_skill_ids)},
                        **(
                            {"interactive_repair": command.interactive_repair}
                            if command.interactive_repair
                            else {}
                        ),
                    },
                    parent_turn_id=retry_parent.id if retry_parent else None,
                    operation_id=operation_id,
                    conversation_instruction=command.conversation_instruction,
                    attachment_refs=tuple(command.attachment_refs),
                    created_at=now(),
                    updated_at=now(),
                )
            )
        else:
            reassign = self.repository.reassign_chat_turn_operation(
                turn_id,
                expected_operation_id=existing.operation_id,
                new_operation_id=operation_id,
            )
            if reassign is None:
                raise ValueError(f"Chat turn cannot continue from current state: {turn_id}")
            reserved_existing = reassign
        return reserved_existing

    def _mark_prepared_turn_streaming(
        self, reserved_existing: ChatTurn | None, turn_id: str,
        operation_id: str, base_reply: str, route: dict[str, Any],
        rag_snapshot: dict[str, Any], pedagogy_snapshot: dict[str, Any],
    ) -> ChatTurn:
        """Publish preparation through one ownership-checked streaming transition."""
        expected = (
            "pending"
            if reserved_existing is None or reserved_existing.status == "pending"
            else "interrupted"
        )
        streaming = self.repository.update_chat_turn(
            turn_id,
            assistant_message=base_reply,
            status="streaming",
            role=route["role"],
            mode=route["mode"],
            model=route["model_profile"],
            route_snapshot=route,
            rag_snapshot=rag_snapshot,
            pedagogy_snapshot=pedagogy_snapshot,
            operation_id=operation_id,
            expected_operation_id=operation_id,
            enforce_operation_owner=True,
            expected_status=expected,
            forbid_cancel_requested=True,
        )
        if streaming is None:
            raise RuntimeError(f"Chat turn was not created: {turn_id}")
        return streaming

    def _settle_preparation_error(
        self, exc: Exception, thread_id: str, turn_id: str, operation_id: str, base_reply: str,
    ) -> None:
        """Both chat paths expose the same cancellation to HTTP and SSE callers."""
        if not isinstance(exc, (TurnCancelled, RetrievalCancelled)):
            self._fail_pending_preparation(thread_id, turn_id, operation_id)
            return
        self._settle_cancelled_preparation(
            turn_id=turn_id, operation_id=operation_id, stage=exc.stage, assistant_message=base_reply,
        )
        if isinstance(exc, RetrievalCancelled):
            raise TurnCancelled(stage=exc.stage, turn_id=turn_id, operation_id=operation_id) from exc

    def _fail_pending_preparation(
        self, thread_id: str, turn_id: str, operation_id: str,
    ) -> None:
        """Settle a failed preparation without releasing another operation's lease."""
        settled_failed = False
        with suppress(Exception):
            lingering = self.repository.get_chat_turn(turn_id)
            if (
                lingering is not None
                and lingering.status == "pending"
                and lingering.operation_id == operation_id
            ):
                self.repository.update_chat_turn(
                    turn_id,
                    assistant_message=lingering.assistant_message,
                    status="failed",
                    expected_status="pending",
                    enforce_operation_owner=True,
                    expected_operation_id=operation_id,
                    release_operation=True,
                    forbid_cancel_requested=True,
                )
                settled_failed = True
        if not settled_failed:
            # Stop may win the CAS after the last preparation checkpoint.
            # A failed write is then forbidden. Settle the accepted stop before
            # releasing its thread, or reconnects see a permanently pending turn.
            with suppress(ValueError):
                current = self.repository.get_chat_turn(turn_id)
                if (current and current.status == "pending" and current.operation_id == operation_id
                        and current.cancel_requested_at):
                    self._settle_cancelled_preparation(
                        turn_id=turn_id, operation_id=operation_id, stage="web_tools",
                        assistant_message=current.assistant_message,
                    )
            with suppress(ValueError):
                self.repository.release_chat_operation(thread_id, operation_id)


    def _start_turn(self, command: ChatCommand) -> PreparedChatTurn:
        command, existing, retry_parent = self._validate_turn_command(command)
        command = self._bind_preparation_skills(command, existing or retry_parent)
        from src.application.review_turn_context import (
            resolve_review_answer,
        )

        review_binding = resolve_review_answer(
            self.repository, command, existing or retry_parent
        )
        runtime_modes = self._runtime_modes(command.performance_mode)
        context_mode = resolve_context_mode(command.context_mode, runtime_modes.context_mode)
        settings = _session_settings(command, context_mode)
        turn_id, is_continuation, prior_generation_calls, thread = (
            self._preparation_identity(command, existing)
        )
        operation_id = command.operation_id or new_id("op")
        thread, reserved_existing, cancel_check = self._acquire_preparation(
            command, existing, retry_parent, thread.id, turn_id, operation_id,
            settings_snapshot={
                **settings,
                "conversationInstruction": command.conversation_instruction,
            },
            now=utc_now,
        )
        base_reply = ""
        try:
            cancel_check("route")
            selected_attachment_material, skill_instruction, skill_record, route = (
                self._preparation_route(command, existing, thread.id, turn_id, runtime_modes)
            )
            if skill_record:
                route["skills"] = skill_record
            if command.interactive_repair:
                route["interactive_repair"] = command.interactive_repair
            learning_state = LearningState.from_dict(thread.learning_state)
            # C1b: every turn must leave this entrypoint with a complete task
            # contract, even when the injected router is the legacy one. The
            # contract is what the web gate reads, so a missing one would silently
            # turn "static question" into an unclassified one.
            if not _has_task_contract(route):
                from src.task_contract import resolve_turn_task_contract

                route = {
                    **route,
                    "task_contract": resolve_turn_task_contract(
                        user_input=command.user_input,
                        state=learning_state,
                        persisted_route=(
                            existing.route_snapshot
                            if is_continuation and existing is not None
                            else retry_parent.route_snapshot
                            if retry_parent is not None
                            else None
                        ),
                    ).to_dict(),
                }
            # Keep the legacy state for persistence-plane restoration.
            legacy_learning_state = learning_state
            # --- 164-E Phase 2: durable preferred, legacy fallback (default OFF) ---
            durable_adjudication = None
            if durable_read_enabled(thread.id):
                _reader = self.dependencies.read_learner_model
                if _reader is not None:
                    try:
                        durable_snapshot = _reader(thread.id)
                        _adj = adjudicate_learner_state(
                            learning_state, durable_snapshot
                        )
                        learning_state = _adj.state
                        # 164.34 T2: retain the record so decisions are auditable.
                        durable_adjudication = _adj.to_dict()
                    except Exception:
                        durable_adjudication = None
            eval_state, expected_concepts, evidence_ids = self._preparation_review_inputs(
                review_binding, learning_state, thread.id,
            )
            if review_binding is not None:
                from src.task_intent import default_contract

                route["review"] = review_binding.snapshot("answer")
                route["task_contract"] = default_contract("explain_back").to_dict()
            cancel_check("pedagogy_evaluate")
            learner_evaluation, learning_state, pedagogy_plan, next_learning_state = (
                self._evaluate_preparation(command, route, learning_state, eval_state,
                                           expected_concepts, evidence_ids)
            )
            # 164.34/Persistence Isolation: the durable overlay drives this turn's
            # effective state, but must not migrate into the legacy persistence plane.
            if durable_adjudication is not None:
                next_learning_state = restore_persistence_plane(
                    next_learning_state, legacy_learning_state, durable_adjudication
                )
            route, role_prompt = self._preparation_role_context(
                command, route, pedagogy_plan, next_learning_state, prior_generation_calls,
            )
            memory_bundle = self.dependencies.read_memory_bundle(context_mode)
            retrieval_plan = build_retrieval_query_plan(
                command.user_input,
                state=learning_state,
                plan=pedagogy_plan,
            )
            cancel_check("retrieval")
            rag = self._retrieve_preparation_rag(
                command, retrieval_plan,
                enabled=command.rag_enabled,
                force=retrieval_plan.force_retrieval,
                should_cancel=_poll_cancel(self.repository, turn_id, operation_id),
            )
            cancel_check("web_tools")
            web_use, web_tools, answer_validation = self._prepare_web_evidence(
                command, existing, thread.id, turn_id, route, rag, selected_attachment_material,
                is_continuation=is_continuation,
            )
            effective_instruction = self._preparation_instruction(
                command, web_tools, skill_instruction,
            )
            web_tool_error = str(rag["web_tools"].get("error") or "")
            rag["web_context"] = _web_context_provenance(
                command.web_context,
                command.web_context_run_id,
            )
            base_reply = self._preparation_base_reply(command, existing, is_continuation)
            context_blocks: list[str] = []
            if (
                not web_use.run_tools
                and (route.get("task_contract") or {}).get("task_intent") == "research"
                and not command.web_context.strip()
            ):
                context_blocks.append(
                    "本轮没有执行联网检索（用户或策略未允许）。不得声称已经搜索、"
                    "查证或依据联网结果；如需最新信息，请提示用户允许联网。"
                )
            prior = base_reply
            draft = web_tools.synthesis_review.get("draft")
            pending = (draft, prior)
            web_context = self._preparation_web_context(
                command.web_context, web_tools, following=(selected_attachment_material, *pending),
                route=route, rag=rag, answer_validation=answer_validation,
                instructions=(role_prompt, effective_instruction),
            )
            _, disclosed = self._preparation_disclosure(rag, web_context, pedagogy_plan)
            restore = self._append_preparation_context(
                command, thread.id, turn_id, route=route, context_blocks=context_blocks,
                disclosed=disclosed, attachment_material=selected_attachment_material, following=pending,
            )
            if web_tool_error and not web_tools.used:
                context_blocks.append(
                    "联网搜索未获得可信来源。必须明确说明本回答未使用联网来源；"
                    "不得声称已经搜索、查到或依据联网结果。"
                )
            continuation_instruction = _continuation_instruction(
                command, prior, occupied=context_blocks, following=(draft,),
            )
            if continuation_instruction:
                context_blocks.append(continuation_instruction)
            research_record = self._research_work_record(
                web_tools, occupied=(context_blocks, command.user_input),
            )
            if research_record:
                context_blocks.append(research_record)
            messages = self._build_preparation_messages(
                command, route=route, role_prompt=role_prompt, memory_bundle=memory_bundle,
                chat_history=command.chat_history,
                runtime_modes=runtime_modes, context_mode=context_mode,
                context_blocks=context_blocks, effective_instruction=effective_instruction,
                pedagogy_plan=pedagogy_plan,
                learning_state=learning_state, restore=restore,
            )
            pedagogy_snapshot = self._preparation_pedagogy_snapshot(
                pedagogy_plan, learning_state, next_learning_state, disclosed,
            )
            if durable_adjudication:
                pedagogy_snapshot["durable_adjudication"] = durable_adjudication
            streaming_truth = self._preparation_truth(
                command, reserved_existing, retry_parent, thread.id, turn_id,
                operation_id, base_reply, route, rag, pedagogy_snapshot, effective_instruction,
            )
            streaming = self._mark_prepared_turn_streaming(
                reserved_existing, turn_id, operation_id, base_reply,
                route, streaming_truth.rag_snapshot, pedagogy_snapshot,
            )
        except Exception as exc:
            self._settle_preparation_error(exc, thread.id, turn_id, operation_id, base_reply)
            raise
        return PreparedChatTurn(
            research_deadline=web_tools.answer_deadline,
            thread=self.repository.get_chat_thread(thread.id) or thread,
            turn=streaming,
            messages=messages,
            route=route,
            rag=streaming.rag_snapshot,
            runtime_modes=runtime_modes,
            memory_enabled=bool(memory_bundle),
            web_context_used=bool(command.web_context.strip()) or web_tools.used,
            is_continuation=is_continuation,
            base_reply=base_reply,
            retry_parent_turn_id=retry_parent.id if retry_parent else None,
            pedagogy_plan=pedagogy_plan,
            learning_state=next_learning_state,
            learning_state_before=learning_state,
            disclosure_policy=disclosed.policy,
            learner_evaluation=learner_evaluation,
            answer_validation=answer_validation,
        )

    def _check_research_model_budget(self, prepared: PreparedChatTurn, next_calls: int) -> None:
        web_tools = prepared.rag.get("web_tools") or {}
        semantic = web_tools.get("semantics")
        research_calls = int(web_tools.get("model_calls") or 0)
        if isinstance(semantic, dict):
            research_calls = max(research_calls, int(semantic.get("model_calls", 0)))
        ceiling = _turn_model_call_ceiling()
        if ceiling is not None and research_calls + next_calls > ceiling:
            self.fail_turn(prepared)
            raise TimeoutError("research_model_call_budget_exhausted")

    def _generation_start_snapshots(self, prepared: PreparedChatTurn) -> dict[str, Any]:
        """The base path has no additional outbound-audit snapshot to persist."""
        return {}

    def _begin_generation_call(self, prepared: PreparedChatTurn) -> bool:
        """Durably record one server-initiated generation call before invocation.

        Terminal/partial paths only inherit this counter. A cancellation that won
        the ownership race prevents this CAS and therefore never invents a model
        call merely because the turn later settles as interrupted/cancelled.
        """
        operation_id = prepared.turn.operation_id or ""
        next_calls = _route_generation_calls(prepared.route) + 1
        self._check_research_model_budget(prepared, next_calls)
        extra_snapshots = self._generation_start_snapshots(prepared)
        route_snapshot = {
            **prepared.route,
            "answer_generation_calls": next_calls,
        }
        try:
            updated = self.repository.update_chat_turn(
                prepared.turn.id,
                assistant_message=prepared.turn.assistant_message,
                status="streaming",
                route_snapshot=route_snapshot,
                **extra_snapshots,
                expected_operation_id=operation_id,
                enforce_operation_owner=True,
                expected_status="streaming",
                forbid_cancel_requested=True,
            )
        except ValueError:
            if operation_id and self.repository.turn_cancel_requested(
                prepared.turn.id, operation_id
            ):
                return False
            raise
        if updated is None:
            raise RuntimeError(f"Chat turn disappeared: {prepared.turn.id}")
        prepared.route["answer_generation_calls"] = next_calls
        return True

    def generate(self, prepared: PreparedChatTurn) -> str:
        with repair_scope(prepared.thread.id, prepared.route.get("interactive_repair")):
            return self._generate(prepared)

    def _messages_with_citation_scope(self, prepared: PreparedChatTurn) -> Any:
        """Tell the writer which sources it is allowed to cite.

        The answer may only cite pages this turn actually read; the post-check
        enforces it. Saying so up front is what lets the model comply instead of
        losing the whole answer to one remembered link.
        """

        messages = prepared.messages
        rows = (prepared.answer_validation or {}).get("evidence_rows") or ()
        urls = sorted({
            str(row.get("url")).strip()
            for row in rows
            if isinstance(row, dict) and str(row.get("url") or "").strip()
        })
        if not urls or not answer_validation_active(prepared):
            return messages
        block = {
            "role": "system",
            "content": (
                "引用范围：本次只读取了下列页面，回答中的每个链接都必须来自这份列表，"
                "不得添加列表之外的 URL，也不得凭记忆引用未见过的页面。"
                "主要外部事实请用[来源](完整URL)标明依据，照抄下列网址，不用数字占位符。可正常转述，不必逐字引用。"
                "逐项回应原问题，直接给出所求结果；若问变化后的区间、索引或边界，"
                "请写出新值和端点含义，不要只给中间过程。"
                "说明限制生效的条件、时点和例外，不能将有条件的行为写成无条件保证。"
                "仅有推断而无直接依据时请明确写成推断，资料不足时如实说明。\n"
                + "\n".join(urls)
            ),
        }
        if isinstance(messages, (list, tuple)) and messages:
            first = messages[0]
            if isinstance(first, dict) and first.get("role") == "system":
                return [first, block, *messages[1:]]
            return [block, *messages]
        return messages

    def _settle_generation_cancel(self, prepared: PreparedChatTurn, stage: str) -> None:
        self._settle_cancelled_preparation(
            turn_id=prepared.turn.id,
            operation_id=prepared.turn.operation_id or "",
            stage=stage,
            assistant_message=prepared.base_reply if prepared.is_continuation else "",
        )

    def _generate(self, prepared: PreparedChatTurn) -> str:
        while True:
            outcome = self._generate_attempt(prepared)
            if isinstance(outcome, str):
                return outcome
            prepared = outcome

    def _generate_attempt(self, prepared: PreparedChatTurn) -> str | PreparedChatTurn:
        cancel_check = self._make_cancel_check(
            prepared.turn.id, prepared.turn.operation_id or ""
        )
        cancel_check("generate_pre")
        if answer_validation_active(prepared) and prepared.answer_validation is None:
            try:
                remaining_seconds(prepared.research_deadline)
            except TimeoutError:
                self.fail_turn(prepared)
                raise
            return self.complete_turn(prepared, "").assistant_message
        max_tokens = self._answer_max_tokens(prepared)
        try:
            remaining_seconds(prepared.research_deadline)
        except TimeoutError:
            self.fail_turn(prepared)
            raise
        if not self._begin_generation_call(prepared):
            self._settle_generation_cancel(prepared, "generate_pre")
            raise TurnCancelled(
                stage="generate_pre",
                turn_id=prepared.turn.id,
                operation_id=prepared.turn.operation_id or "",
            )
        try:
            messages = self._messages_with_citation_scope(prepared)
            reasoning_parts: list[str] = []
            started_at = time.monotonic()
            suffix = bounded_model_call(
                prepared.research_deadline,
                lambda: self._chat_within_scope(prepared)(
                    messages,
                    model_profile=prepared.route["model_profile"],
                    max_tokens=max_tokens,
                    task_name="single_chat",
                    request_max_retries=0,
                    **(_research_options(prepared) if self.dependencies.chat is chat else {}),
                    on_reasoning=reasoning_parts.append,
                    on_completion=lambda reason: record_finish(prepared.route, reason),
                    extra_body=_answer_generation_extra_body(prepared),
                    **request_options(prepared.research_deadline),
                ),
            )
            reasoning = "".join(reasoning_parts)
            reasoning_ms = (
                max(1, int((time.monotonic() - started_at) * 1000))
                if reasoning
                else 0
            )
        except ResearchRequested as request:
            if not prepared.request_research:
                raise
            try:
                promoted = prepared.request_research(prepared, request.focus)
            except TurnCancelled:
                self._settle_generation_cancel(prepared, "web_tools")
                raise
            except Exception:
                self.fail_turn(prepared)
                raise
            return promoted
        except TurnCancelled:
            self._settle_generation_cancel(prepared, "generate_pre")
            raise
        except Exception as exc:
            prepared.route["generation"] = error_outcome(exc)
            self.fail_turn(prepared)
            raise
        try:
            cancel_check("generate_post")
        except TurnCancelled:
            self._settle_generation_cancel(prepared, "generate_post")
            raise
        try:
            return self.complete_turn(
                prepared, suffix, reasoning=reasoning, reasoning_ms=reasoning_ms
            ).assistant_message
        except TurnCancelled as exc:
            self._settle_generation_cancel(prepared, exc.stage)
            raise
        except ValueError:
            operation_id = prepared.turn.operation_id or ""
            if operation_id and self.repository.turn_cancel_requested(
                prepared.turn.id, operation_id
            ):
                self._settle_cancelled_preparation(
                    turn_id=prepared.turn.id,
                    operation_id=operation_id,
                    stage="complete_turn",
                    assistant_message=(
                        prepared.base_reply if prepared.is_continuation else ""
                    ),
                )
                raise TurnCancelled(
                    stage="complete_turn",
                    turn_id=prepared.turn.id,
                    operation_id=operation_id,
                ) from None
            raise

    def _chat_within_scope(self, prepared: PreparedChatTurn):
        """A ``chat`` callable whose reservation is charged to this turn."""

        def call(*args, **kwargs):
            with self._spend_scope(prepared):
                admission = self._chat_settlement_admission(prepared)
                if admission is None:
                    return self.dependencies.chat(*args, **kwargs)
                from src.application.admitted_chat import admitted_chat

                return admitted_chat(
                    self.dependencies.chat, admission, scope=prepared.turn.id
                )(*args, **kwargs)

        return call

    def _chat_settlement_admission(self, prepared: PreparedChatTurn):
        """The per-turn dual-track admission, or ``None`` when the chain is off.

        Built once per turn and cached: the quota file is keyed by the turn, and
        reopening it for every call would re-verify the same file while making it
        easy to hand out a second budget after a retry.
        """

        from src.application.spend_admission_factory import (
            build_settlement_admission,
            settlement_admission_enabled,
        )

        if not settlement_admission_enabled():
            return None
        cache = getattr(self, "_settlement_admissions", None)
        if cache is None:
            cache = {}
            self._settlement_admissions = cache
        turn_id = prepared.turn.id
        if turn_id in cache:
            return cache[turn_id]
        from src.llm_client import effective_attempts, get_model_name

        profile = prepared.route.get("model_profile")
        model = get_model_name(profile)
        admission = build_settlement_admission(
            model=model,
            kind="chat",
            scope_id=turn_id,
            # The permit must bound what the SDK may really attempt.
            attempts=effective_attempts(profile),
        )
        cache[turn_id] = admission
        return admission

    def _usage_run_kwargs(self, source, prepared: PreparedChatTurn) -> dict[str, str]:
        """Name the turn for usage accounting when the transport supports it.

        The SSE route drives the answer generator one token per task, so the
        spend-scope ContextVar set inside the generator is not visible where the
        transport records usage. Passing the turn id explicitly keeps the
        numbers attributed instead of collapsing into the process bucket.
        """

        try:
            parameters = inspect.signature(source).parameters
        except (TypeError, ValueError):
            return {}
        if "usage_run_id" in parameters:
            return {"usage_run_id": prepared.turn.id}
        return {}

    def _scope_for(self, prepared: PreparedChatTurn):
        """The experiment scope of one turn's paid calls.

        The turn id is a stable, globally unique identity, and the scope numbers
        the calls made inside it, so each paid send is charged separately instead
        of sharing (or re-using) one key.
        """

        return new_scope(
            run_id=prepared.turn.id,
            operation_id=prepared.turn.operation_id or "",
            purpose="answer",
            experiment=experiment_id(),
        )

    def _spend_scope(self, prepared: PreparedChatTurn):
        return spend_scope(
            run_id=prepared.turn.id,
            operation_id=prepared.turn.operation_id or "",
            purpose="answer",
            experiment=experiment_id(),
        )

    def _stream_source(self, prepared: PreparedChatTurn):
        """The streaming callable for this turn: admitted when the chain is on."""

        admission = self._chat_settlement_admission(prepared)
        if admission is None:
            return self.dependencies.stream_chat
        from src.application.admitted_chat import admitted_stream_chat

        return admitted_stream_chat(
            self.dependencies.stream_chat, admission, scope=prepared.turn.id
        )

    def _async_stream_source(self, prepared: PreparedChatTurn):
        admission = self._chat_settlement_admission(prepared)
        if admission is None:
            return self.dependencies.async_stream_chat
        from src.application.admitted_chat import admitted_async_stream_chat

        return admitted_async_stream_chat(
            self.dependencies.async_stream_chat, admission, scope=prepared.turn.id
        )

    def _answer_max_tokens(self, prepared: PreparedChatTurn) -> int:
        base = self.dependencies.chat_max_tokens(
            prepared.runtime_modes.performance_mode
        )
        # The explicit deep-research prefix selects the deep research path even
        # when the runtime mode stayed at its default; its report gets the same
        # larger ceiling instead of being cut at 8k.
        if prepared.turn.user_message.lstrip().startswith(DEEP_RESEARCH_PREFIX):
            base = max(base, 16384)
        budget = interactive_reply_budget(
            base,
            prepared.messages,
            prepared.turn.user_message,
        )

        def guidance(limit: int) -> str:
            if budget["kind"] == "text":
                return "本轮以文字或已有轻量组件回答，不生成自由HTML应用。用户要求制作或修改界面时再提供。"
            return f"本轮输出上限{limit} tokens。先完成可运行的核心交互，精简源码；完整闭合JSON和围栏，更多功能可在后续扩展。"

        if _configured_llm_provider() == "deepseek" and prepared.route.get("model_profile") == "flash":
            from src.llm_spend_guard import remaining_budget_cny
            from src.performance_budget import FLASH_MAX_OUTPUT_TOKENS, flash_output_tokens

            admission = self._chat_settlement_admission(prepared)
            ceiling = FLASH_MAX_OUTPUT_TOKENS
            if admission is not None:
                available = admission.logical.remaining_output_tokens()
                # The ledger charges the requested maximum. Keep one mandatory
                # binding call available even if the generated reply is short.
                if (_strict_research_publication_enabled() and _evidence_rows_present(prepared)
                        and answer_validation_active(prepared)):
                    available -= min(base, _CLAIM_BINDING_TOKENS)
                ceiling = min(ceiling, max(1, available))
            remaining = remaining_budget_cny()
            prompt_chars = 0
            if remaining is not None:
                from src.llm_client import _request_prompt_upper, get_model_name

                # Price all fields at the widest possible token count, including
                # the guidance that will be appended after sizing.
                messages = self._messages_with_citation_scope(prepared)
                if budget["capability_enabled"]:
                    messages = [*messages, {"role": "system", "content": guidance(ceiling)}]
                if admission is None:
                    prompt_chars = _request_prompt_upper(
                        {"messages": messages, "model": get_model_name("flash"), "max_tokens": ceiling,
                         **({"tools": [prepared.research_option], "tool_choice": "auto"}
                            if getattr(prepared, "research_option", None) else {})},
                        provider_profile="deepseek",
                    )
                else:
                    from src.application.admitted_chat import _estimate_cost
                    from src.web.semantic_admission import TRANSPORT_REQUEST_OVERHEAD_CHARS

                    size, _, _ = _estimate_cost(admission, messages, ceiling, admission.model)
                    prompt_chars = size - TRANSPORT_REQUEST_OVERHEAD_CHARS
            budget["max_tokens"] = min(ceiling, flash_output_tokens(
                remaining, prompt_chars, attempts=admission.attempts if admission else 1,
            ))
        prepared.route["output_budget"] = budget
        prepared.route["generation"] = {"status": "unknown", "finish_reason": "unknown"}
        # Match generation instructions to the reserved ceiling. The capability
        # remains available on later turns; it is not a request to create a UI.
        if budget["capability_enabled"]:
            prepared.messages.append({"role": "system", "content": guidance(int(budget["max_tokens"]))})
        return int(budget["max_tokens"])

    def stream(
        self,
        prepared: PreparedChatTurn,
        *,
        should_cancel=None,
        on_reasoning: Callable[[str], None] | None = None,
    ) -> Iterator[str]:
        source = self._stream(
            prepared, should_cancel=should_cancel, on_reasoning=on_reasoning
        )
        try:
            while True:
                with repair_scope(
                    prepared.thread.id, prepared.route.get("interactive_repair")
                ):
                    token = next(source)
                yield token
        except StopIteration:
            return
        finally:
            with repair_scope(
                prepared.thread.id, prepared.route.get("interactive_repair")
            ):
                source.close()

    def _stream(
        self,
        prepared: PreparedChatTurn,
        *,
        should_cancel=None,
        on_reasoning: Callable[[str], None] | None = None,
    ) -> Generator[str, None, None]:
        remaining_seconds(prepared.research_deadline)
        if answer_validation_active(prepared) and prepared.answer_validation is None:
            return
        max_tokens = self._answer_max_tokens(prepared)
        if not self._begin_generation_call(prepared):
            return
        reasoning_option = {"on_reasoning": on_reasoning} if on_reasoning is not None else {}
        try:
            with self._spend_scope(prepared):
                source = self._stream_source(prepared)
                yield from bounded_stream(
                    prepared.research_deadline,
                    source(
                        self._messages_with_citation_scope(prepared),
                        model_profile=prepared.route["model_profile"],
                        max_tokens=max_tokens,
                        task_name="single_chat",
                        should_cancel=should_cancel,
                        on_completion=lambda reason: record_finish(prepared.route, reason),
                        request_max_retries=0,
                        extra_body=_answer_generation_extra_body(prepared),
                        **reasoning_option,
                        **self._usage_run_kwargs(source, prepared),
                        **request_options(prepared.research_deadline),
                    ),
                )
        except Exception as exc:
            prepared.route["generation"] = error_outcome(exc)
            raise

    def resume_research_run(self, run) -> None:
        """Retry/continue an autonomous run on its own identity.

        The durable plan, task ledger, read records and unresolved gaps live on
        this run; forking a second run would pay for the same work twice.
        """

        context = getattr(run, "research_context", None)
        owner = context.get("owner") if isinstance(context, dict) else None
        turn_id = (
            str(owner.get("turn_id") or "") if isinstance(owner, dict) else ""
        )
        self.dependencies.resolve_web_tools(
            run.query,
            owner_thread_id=getattr(run, "owner_thread_id", None),
            owner_turn_id=turn_id or None,
            research_intent=True,
            deep_requested=True,
            resume_trace={"run_id": run.id, "query": run.query},
            resume_requested=True,
        )

    async def stream_async(
        self,
        prepared: PreparedChatTurn,
        *,
        on_reasoning: Callable[[str], None] | None = None,
    ) -> AsyncIterator[str]:
        source = self._stream_async(prepared, on_reasoning=on_reasoning)
        try:
            while True:
                with repair_scope(
                    prepared.thread.id, prepared.route.get("interactive_repair")
                ):
                    token = await anext(source)
                yield token
        except StopAsyncIteration:
            return
        finally:
            with repair_scope(
                prepared.thread.id, prepared.route.get("interactive_repair")
            ):
                await source.aclose()

    async def _stream_async(
        self,
        prepared: PreparedChatTurn,
        *,
        on_reasoning: Callable[[str], None] | None = None,
    ) -> AsyncGenerator[str, None]:
        remaining_seconds(prepared.research_deadline)
        if answer_validation_active(prepared) and prepared.answer_validation is None:
            return
        max_tokens = self._answer_max_tokens(prepared)
        started = self._begin_generation_call(prepared)
        if not started:
            return
        # An async generator may be closed from another context, so the scope is
        # bound with an explicit token instead of a context manager.
        scope_token = push_scope(self._scope_for(prepared))
        source = self._async_stream_source(prepared)
        reasoning_option = {"on_reasoning": on_reasoning} if on_reasoning is not None else {}
        try:
            async with asyncio.timeout(remaining_seconds(prepared.research_deadline)):
                async for token in source(
                    self._messages_with_citation_scope(prepared),
                    model_profile=prepared.route["model_profile"],
                    max_tokens=max_tokens,
                    task_name="single_chat",
                    request_max_retries=0,
                    on_completion=lambda reason: record_finish(prepared.route, reason),
                    extra_body=_answer_generation_extra_body(prepared),
                    **(_research_options(prepared) if source is async_stream_chat else {}),
                    **reasoning_option,
                    **self._usage_run_kwargs(source, prepared),
                    **request_options(prepared.research_deadline),
                ):
                    yield token
        except ResearchRequested:
            raise
        except Exception as exc:
            prepared.route["generation"] = error_outcome(exc)
            raise
        finally:
            pop_scope(scope_token)

    def _record_claim_binding_call(
        self,
        prepared: PreparedChatTurn,
        *,
        outcome: str,
        attempts: int,
        candidate: str,
    ) -> None:
        """Record G16 egress truth for the binder phase.

        One logical phase record carries the exact number of physical outbound
        attempts; the separate answer-validation audit records the same count.
        Candidate answer text is never persisted here, only its payload class.
        """
        policy = prepared.route.get("external_data_policy")
        if not isinstance(policy, dict) or attempts < 1:
            return
        plan = prepared.answer_validation or {}
        raw_rows = plan.get("evidence_rows") or ()
        row_count = sum(1 for row in raw_rows if isinstance(row, dict))
        calls = [
            dict(item)
            for item in policy.get("external_calls", [])
            if isinstance(item, dict)
            and item.get("purpose") != "answer_claim_binding"
        ]
        status = "completed" if outcome == "validated" else "rejected"
        calls.append(
            {
                "call_id": "answer_claim_binding:1",
                "purpose": "answer_claim_binding",
                "provider": _configured_llm_provider(),
                "data_categories": [
                    "current_question",
                    "candidate_answer",
                    "web_results",
                ],
                "data_counts": {
                    "current_question": 1,
                    "candidate_answer": 1 if candidate else 0,
                    "web_results": row_count,
                },
                "attempts": attempts,
                "status": status,
                "result": status,
            }
        )
        refreshed = {**policy, "external_calls": calls}
        prepared.route["external_data_policy"] = refreshed
        prepared.rag["external_data_policy"] = refreshed

    #: The candidate is kept for postmortem replay. 120k chars is well above
    #: the 16k-token Deep budget, so a truncated record is itself a signal.
    _GATE_CANDIDATE_LIMIT = 120_000

    def _delivery_sources(
        self, prepared: PreparedChatTurn, rows: tuple[AnswerClaimBindingRow, ...] = (),
        *, rows_only: bool = False,
    ) -> list[dict[str, str]]:
        """Public pages this turn actually read, for a degraded delivery.

        Only ``http(s)`` URLs without credentials or private hosts survive
        ``_public_url``. The source list is provenance, never support for an
        assertion.
        """

        from urllib.parse import urlsplit

        from src.web.tool_evidence import _public_url

        sources: list[dict[str, str]] = []
        seen: set[str] = set()

        def add(url: object, title: object) -> None:
            safe = _public_url(url)
            if not safe or safe in seen:
                return
            seen.add(safe)
            label = str(title or "").strip()[:120]
            sources.append(
                {"url": safe, "title": label or (urlsplit(safe).hostname or safe)}
            )

        for row in rows:
            add(row.url, row.title)
        if rows_only or rows:
            return sources[:8]
        # used_sources is projected from admitted evidence. The raw tool log
        # can also contain discoveries, failed requests and rejected reads.
        tools = ((prepared.rag or {}).get("web_tools") or {}) if isinstance(prepared.rag, dict) else {}
        for item in tools.get("used_sources") or ():
            if isinstance(item, dict):
                add(item.get("url"), item.get("title"))
        return sources[:8]

    def _persist_gate_candidate(
        self,
        prepared: PreparedChatTurn,
        candidate: str,
        delivery: dict[str, Any],
    ) -> None:
        """Keep the pre-gate candidate text so a failed gate is replayable.

        The audit only carries hashes; that made a real lost answer impossible
        to inspect after the fact. This record is storage-only and is not part
        of the learner-facing reply.
        """

        if not isinstance(prepared.rag, dict):
            return
        from src.domain.answer_validation import sha256_text

        text = str(candidate or "")
        prepared.rag["answer_gate_candidate"] = {
            "text": text[: self._GATE_CANDIDATE_LIMIT],
            "sha256": sha256_text(text),
            "chars": len(text),
            "truncated": len(text) > self._GATE_CANDIDATE_LIMIT,
            "delivery_outcome": str(delivery.get("outcome") or ""),
        }

    def _degraded_gate_result(
        self,
        prepared: PreparedChatTurn,
        candidate: str,
        *,
        reason_code: str,
        audit_phases: dict[str, Any],
        rows: tuple[AnswerClaimBindingRow, ...] = (),
        heading: str | None = None,
        extra_note: str = "",
        verified_subset: bool = False,
        snapshot_answer: str | None = None,
        claim_snapshot: Any | None = None,
    ) -> tuple[str, Any | None, dict[str, Any], bool]:
        """Publish what can be published, labelled for what it is.

        The claim snapshot describes the *candidate* the model produced, not
        the degraded surface, so the audit stays tied to the generated text.
        """

        sources = self._delivery_sources(prepared, rows, rows_only=reason_code == "unresolved_citation")
        text, delivery = compose_degraded_delivery(
            candidate,
            reason_code=reason_code,
            sources=sources,
            heading=heading,
            extra_note=extra_note,
            verified_subset=verified_subset,
        )
        original = str(
            snapshot_answer if snapshot_answer is not None else candidate or ""
        )
        snapshot = claim_snapshot or rejected_answer_claim_snapshot(
            answer=original,
            producer=ANSWER_CLAIM_BINDER_PRODUCER,
            reason=reason_code,
        )
        if isinstance(prepared.rag, dict):
            prepared.rag["answer_claim_snapshot"] = snapshot.to_dict()
            prepared.rag["research_delivery"] = delivery
            self._persist_gate_candidate(prepared, original, delivery)
        return text, snapshot, audit_phases, True

    def _annotate_generation_health(
        self, prepared: PreparedChatTurn, answer: str
    ) -> str:
        """Disclose provider-side truncation without discarding the answer.

        A ``length`` finish is not a verified-but-short answer, and it is not a
        reason to hide the text either. The note is appended and the delivery
        record says the answer is partial.
        """

        status = str((prepared.route.get("generation") or {}).get("status") or "")
        code = {
            "output_limit": "output_limit",
            "provider_blocked": "provider_blocked",
        }.get(status)
        if not code:
            return answer
        text, record = compose_generation_notice(answer, reason_code=code)
        if isinstance(prepared.rag, dict):
            record = {**record, "generation_status": status}
            prepared.rag["research_delivery"] = record
        return text


    def _gate_research_answer(
        self,
        prepared: PreparedChatTurn,
        candidate: str,
    ) -> tuple[str, Any | None, dict[str, Any], bool]:
        generation_calls = _route_generation_calls(prepared.route)
        generation_phase = {
            "attempted": generation_calls > 0,
            "model_calls": generation_calls,
            "attempts": generation_calls,
            "outcome": PHASE_OUTCOME_COMPLETED,
            "error_type": "",
        }
        plan = prepared.answer_validation or {}
        allowed_attempts = _answer_attempt_budget(prepared)
        if allowed_attempts < 1:
            budget_phases = {
                PHASE_ANSWER_GENERATION: generation_phase,
                PHASE_ANSWER_CLAIM_BINDING: {
                    "attempted": True,
                    "model_calls": 0,
                    "attempts": 0,
                    "outcome": PHASE_OUTCOME_BUDGET_EXHAUSTED,
                    "error_type": "budget_exhausted",
                },
            }
            return self._degraded_gate_result(
                prepared,
                candidate,
                reason_code="budget_exhausted",
                audit_phases=budget_phases,
            )
        raw_rows = plan.get("evidence_rows") or ()
        rows = tuple(
            AnswerClaimBindingRow(
                evidence_id=str(row.get("evidence_id") or "").strip(),
                claim_id=str(row.get("claim_id") or "").strip(),
                title=str(row.get("title") or ""),
                url=str(row.get("url") or ""),
                source_role=str(row.get("source_role") or ""),
                source_cluster_id=str(row.get("source_cluster_id") or ""),
                relation=str(row.get("relation") or ""),
                strength=str(row.get("strength") or ""),
                locator=str(row.get("locator") or ""),
                anchored_spans=tuple(
                    str(span) for span in row.get("anchored_spans") or ()
                ),
                caveats=tuple(str(caveat) for caveat in row.get("caveats") or ()),
                grounding_text=str(row.get("grounding_text") or ""),
            )
            for row in raw_rows
            if isinstance(row, dict)
        )
        if not rows:
            return self._degraded_gate_result(
                prepared,
                candidate,
                reason_code="missing_evidence_brief",
                audit_phases=self._blocked_audit_phases(
                    generation_phase, "missing_evidence_brief"
                ),
            )
        question = prepared.turn.user_message
        answer = candidate.strip()
        if not answer:
            generation_status = str(
                (prepared.route.get("generation") or {}).get("status") or ""
            )
            empty_reason = {
                "output_limit": "output_limit",
                "provider_blocked": "provider_blocked",
            }.get(generation_status, "candidate_unavailable")
            return self._degraded_gate_result(
                prepared,
                "",
                reason_code=empty_reason,
                audit_phases=self._blocked_audit_phases(
                    generation_phase, "candidate_unavailable"
                ),
                rows=rows,
            )
        # A citation must refer to a page read in this turn, regardless of
        # whether the optional semantic binder is enabled. A bad citation is
        # corrected locally: the unsupported link is removed, the claim stays,
        # and the deletion is disclosed. Blocking the whole report because two
        # links were unread denied the user research that was otherwise valid.
        from src.domain.answer_links import (
            citation_scope,
            links_in_answer,
            normalize_link,
            strip_citation_placeholders,
            strip_outside_links,
        )

        web_trace = (prepared.rag or {}).get("web_tools") if isinstance(prepared.rag, dict) else {}
        calls = (web_trace or {}).get("calls") if isinstance(web_trace, dict) else ()
        scope = citation_scope(answer, (row.url for row in rows if row.url), calls or ())
        allowed_urls: tuple[str, ...] = tuple(scope["allowed"])
        allowed_set = {normalize_link(url) for url in allowed_urls if normalize_link(url)}
        outside = scope["outside"]
        if outside:
            cleaned, removed = strip_outside_links(answer, allowed_urls)
            remaining = citation_scope(cleaned, allowed_urls).get("outside") if cleaned else []
            if cleaned.strip() and removed and not remaining:
                answer = cleaned
                has_allowed_citation = any(
                    normalize_link(link) in allowed_set
                    for link in links_in_answer(answer)
                )
                reasons: dict[str, str] = dict(scope.get("reasons") or {})
                failed = 0
                for url in removed:
                    status = reasons.get(url) or reasons.get(
                        f"https://{normalize_link(url)}"
                    )
                    if status == "read_failed":
                        failed += 1
                unread = max(0, len(removed) - failed)
                note = (
                    f"已移除 {len(removed)} 处引用（来源读取失败 {failed} 处、"
                    f"从未读取 {unread} 处）；相关结论未标注为已验证。"
                )
                # One valid citation does not vouch for the claims whose
                # citations were just removed. Any removal is announced at the
                # top of the report; a report with no valid citation left is
                # announced as a draft instead.
                heading = (
                    "【部分结论尚未核实】"
                    if has_allowed_citation
                    else "【未完整核实的研究草稿】"
                )
                answer = f"{heading}\n\n{answer.rstrip()}\n\n> {note}"
                if isinstance(prepared.rag, dict):
                    prepared.rag["answer_citation_scope"] = {
                        "allowed": sorted(allowed_set),
                        "outside": outside[:10],
                        "removed": removed[:10],
                        "read_ok_not_bound": list(scope.get("read_ok_not_bound") or [])[:10],
                        "read_failed": list(scope.get("read_failed") or [])[:10],
                        "reasons": dict(reasons),
                        "policy": "removed_unbound_citations",
                        "downgraded": not has_allowed_citation,
                    }
            else:
                # Some out-of-scope citation could not be removed safely. Drop
                # only the blocks that contain it; if none can be located, the
                # candidate is withheld but the read sources are still shown.
                partial_text, dropped = withhold_blocks(
                    answer, [item["url"] for item in outside]
                )
                if not partial_text.strip() or dropped == 0:
                    partial_text = ""
                extra = (
                    f"已移除 {dropped} 处包含无法安全处理链接的内容。"
                    if dropped
                    else ""
                )
                if isinstance(prepared.rag, dict):
                    prepared.rag["answer_citation_scope"] = {
                        "allowed": sorted(allowed_set),
                        "outside": outside[:10],
                        "policy": "withheld_unremovable_links",
                        "removed_blocks": dropped,
                    }
                return self._degraded_gate_result(
                    prepared,
                    partial_text,
                    reason_code="citation_outside_evidence",
                    audit_phases=self._blocked_audit_phases(
                        generation_phase, "citation_outside_evidence"
                    ),
                    rows=rows,
                    heading=PARTIAL_HEADING if partial_text else None,
                    extra_note=extra,
                    snapshot_answer=answer,
                )
        if not _strict_research_publication_enabled():
            # Bare provider numbers have no stable mapping to read IDs. Never
            # infer support from their position in the sorted URL list.
            cleaned, placeholders = strip_citation_placeholders(answer)
            if placeholders:
                return self._degraded_gate_result(
                    prepared, cleaned, reason_code="unresolved_citation", rows=rows,
                    audit_phases={PHASE_ANSWER_GENERATION: generation_phase},
                    snapshot_answer=candidate,
                    extra_note=f"已移除 {placeholders} 处无法对应原文的编号。所列已读页面仅供复核。",
                )
            # Do not split or rewrite Markdown: headings, list numbering and
            # table structure are part of the user's answer, not claims for a
            # second model to classify. Preserve source provenance without
            # falsely marking individual claims as verified.
            from src.domain.answer_links import links_in_answer

            cited_pages = {normalize_link(url) for url in links_in_answer(answer)}
            if isinstance(prepared.rag, dict):
                prepared.rag["research_publication_mode"] = "simple"
                scope = dict(prepared.rag.get("answer_citation_scope") or {})
                scope.setdefault("outside", [])
                scope.update({
                    "allowed": sorted({row.url for row in rows if row.url}),
                    "remaining_outside": [],
                    "check": "read_page_url_only",
                })
                prepared.rag["answer_citation_scope"] = scope
                prepared.rag["research_evidence_refs"] = [
                    {
                        "evidence_id": row.evidence_id,
                        "claim_id": row.claim_id,
                        "title": row.title,
                        "url": row.url,
                        "source_cluster_id": row.source_cluster_id,
                    }
                    for row in rows
                    if normalize_link(row.url) in cited_pages
                ]
            return (
                self._annotate_generation_health(prepared, answer),
                None,  # No claim-level validation was performed.
                {PHASE_ANSWER_GENERATION: generation_phase},
                False,
            )
        cancel_check = self._make_cancel_check(
            prepared.turn.id, prepared.turn.operation_id or ""
        )
        verification_deadline = time.monotonic() + _ANSWER_VERIFICATION_SECONDS
        # Structured metadata, not prose: with hidden reasoning on, a long
        # binding prompt consumed the whole output budget and returned empty
        # content, which rejected an otherwise verified answer.
        from src.llm_client import research_structured_output_capabilities

        _, binder_extra_body = research_structured_output_capabilities()
        bound = bind_answer_claims(
            request=AnswerClaimBindingRequest(
                question=question,
                final_answer=answer,
                evidence_rows=rows,
            ),
            model_fn=lambda messages: bounded_model_call(
                verification_deadline,
                lambda: self._chat_within_scope(prepared)(
                    list(messages),
                    model_profile=prepared.route["model_profile"],
                    max_tokens=min(
                        self.dependencies.chat_max_tokens(
                            prepared.runtime_modes.performance_mode
                        ),
                        # 16 segments with verbatim quotes overflow 1600 tokens:
                        # a truncated batch is malformed JSON, which rejects the
                        # whole answer. Measured batch output was 6295 chars and
                        # still incomplete, so leave real margin.
                        _CLAIM_BINDING_TOKENS,
                    ),
                    task_name="answer_claim_binding",
                    response_format="json_object",
                    request_max_retries=0,
                    extra_body=(
                        binder_extra_body
                        if binder_extra_body is not None
                        else (
                            THINKING_DISABLED_EXTRA_BODY
                            if _answer_bounded_policy_enabled()
                            else None
                        )
                    ),
                    **request_options(verification_deadline),
                ),
            ),
            max_attempts=allowed_attempts,
            before_model_call=lambda: cancel_check("answer_claim_binding_pre"),
        )
        binding_phase: dict[str, Any] = {
            "attempted": True,
            "model_calls": bound.attempt_count,
            "attempts": bound.attempt_count,
            "outcome": "",
            "error_type": "",
        }
        snapshot = bound.snapshot
        if bound.segment_stats and isinstance(prepared.rag, dict):
            # §40d: keep overflow distinguishable from an empty answer.
            prepared.rag["answer_binding_segments"] = dict(bound.segment_stats)
        self._record_claim_binding_call(
            prepared,
            outcome=snapshot.status,
            attempts=bound.attempt_count,
            candidate=answer,
        )
        if snapshot.status == "validated" and substantive_claims_fully_bound(snapshot):
            published = bound.published_text or answer
            if bound.withheld:
                if not str(bound.published_text or "").strip():
                    binding_phase["outcome"] = PHASE_OUTCOME_REJECTED
                    binding_phase["error_type"] = "answer_fully_withheld"
                    # The binder withheld every statement; publishing the
                    # candidate would contradict that decision. The read pages
                    # are still delivered, so the turn is not a total loss.
                    return self._degraded_gate_result(
                        prepared,
                        "",
                        reason_code="answer_fully_withheld",
                        audit_phases={
                            PHASE_ANSWER_GENERATION: generation_phase,
                            PHASE_ANSWER_CLAIM_BINDING: binding_phase,
                        },
                        rows=rows,
                        snapshot_answer=answer,
                        claim_snapshot=snapshot,
                    )
                # Deleting unsupported statements is the correction the contract
                # asks for; the deletion is disclosed instead of staying silent.
                published = (
                    f"{published}\n\n（另有 {len(bound.withheld)} 处表述因缺少可核实依据未发布。）"
                )
                if isinstance(prepared.rag, dict):
                    prepared.rag["answer_withheld_claims"] = list(bound.withheld)[:20]
            if consistency_gate_enabled():
                # §40c diagnostic consistency gate: the generated text must not
                # contradict the evidence ledger. The binding snapshot stays
                # truthful; only the publication decision changes.
                consistency = check_answer_consistency(
                    candidate=answer,
                    claims=snapshot.claims,
                    links=snapshot.claim_links,
                    rows=rows,
                )
                if isinstance(prepared.rag, dict):
                    prepared.rag["answer_consistency"] = consistency.to_dict()
                if not consistency.ok:
                    claim_text = {
                        str(getattr(claim, "id", "") or ""): str(
                            getattr(claim, "text", "") or ""
                        )
                        for claim in snapshot.claims
                    }
                    needles = [
                        claim_text.get(str(claim_id), "")
                        for claim_id in (
                            *consistency.unbound_substantive_claims,
                            *consistency.direction_violations,
                        )
                    ]
                    needles.extend(consistency.evidence_state_conflicts)
                    local_text, dropped = withhold_blocks(published, needles)
                    if dropped and not local_text.strip():
                        local_text = ""
                    binding_phase["outcome"] = PHASE_OUTCOME_REJECTED
                    binding_phase["error_type"] = (
                        "consistency_failed:" + "_".join(consistency.codes())
                    )[:120]
                    extra = (
                        f"已移除 {dropped} 处与证据记录冲突的表述。"
                        if dropped
                        else "无法定位具体冲突表述，整份答案按未完整核验处理。"
                    )
                    return self._degraded_gate_result(
                        prepared,
                        local_text,
                        reason_code=(
                            "consistency_failed:" + "_".join(consistency.codes())
                        ),
                        audit_phases={
                            PHASE_ANSWER_GENERATION: generation_phase,
                            PHASE_ANSWER_CLAIM_BINDING: binding_phase,
                        },
                        rows=rows,
                        heading=PARTIAL_HEADING if local_text else None,
                        extra_note=extra,
                        verified_subset=bool(dropped),
                        snapshot_answer=answer,
                        claim_snapshot=snapshot,
                    )
            binding_phase["outcome"] = PHASE_OUTCOME_PASSED
            return (
                self._annotate_generation_health(prepared, published),
                snapshot,
                {
                    PHASE_ANSWER_GENERATION: generation_phase,
                    PHASE_ANSWER_CLAIM_BINDING: binding_phase,
                },
                False,
            )
        binding_phase["outcome"] = PHASE_OUTCOME_REJECTED
        binding_phase["error_type"] = (
            str(snapshot.reason or "")[:120]
            if snapshot.status != "validated"
            else "unbound_factual_claim"
        )
        rejected_reason = (
            str(snapshot.reason or "producer_unavailable")
            if snapshot.status != "validated"
            else "unbound_factual_claim"
        )
        audit = {
            PHASE_ANSWER_GENERATION: generation_phase,
            PHASE_ANSWER_CLAIM_BINDING: binding_phase,
        }
        verified = str(bound.published_text or "").strip()
        if verified:
            # Some segments were verified before the batch failed. Publish
            # those and disclose the rest instead of discarding both.
            return self._degraded_gate_result(
                prepared,
                verified,
                reason_code=rejected_reason,
                audit_phases=audit,
                rows=rows,
                heading=PARTIAL_HEADING,
                verified_subset=True,
                snapshot_answer=answer,
                claim_snapshot=snapshot,
            )
        return self._degraded_gate_result(
            prepared,
            answer,
            reason_code=rejected_reason,
            audit_phases=audit,
            rows=rows,
            snapshot_answer=answer,
            claim_snapshot=snapshot,
        )

    def _lookup_terminal_snapshot(self, prepared: PreparedChatTurn) -> dict[str, Any]:
        """The bounded-research handoff decision for this turn's tool trace."""

        from src.web.research.lookup_terminal import (
            decide_lookup_terminal,
            requested_lookup_fields,
        )

        tool_data = (prepared.rag or {}).get("web_tools") or {}
        calls = tool_data.get("calls") or []
        semantics = tool_data.get("semantics") or {}
        related_ids = semantics.get("question_coverage") or []
        rq_ids = (
            tuple(item for item in related_ids if isinstance(item, str))
            if isinstance(related_ids, list)
            else ()
        )
        terminal = decide_lookup_terminal(
            prepared.turn.user_message,
            calls,
            requested_fields=requested_lookup_fields(prepared.turn.user_message),
            requested_rq_ids=rq_ids,
            allow_standard=self.dependencies.allow_standard_handoff,
            recovery=tool_data.get("recovery"),
            identity_conflict=any(
                isinstance(call.get("result"), dict)
                and call["result"].get("adequacy_reason")
                == "requested_official_version_mismatch"
                for call in calls
            ),
        )
        return {
            "schema_version": "lookup-terminal-v1",
            "state": terminal.state,
            "reason": terminal.reason,
            "handoff": terminal.handoff,
            "dispatch_status": "pending" if terminal.handoff else "not_requested",
            "owner": {
                "thread_id": prepared.thread.id,
                "turn_id": prepared.turn.id,
                "run_id": str(tool_data.get("run_id") or ""),
            },
        }

    def _blocked_audit_phases(
        self, generation_phase: dict[str, Any], error_type: str
    ) -> dict[str, Any]:
        return {
            PHASE_ANSWER_GENERATION: generation_phase,
            PHASE_ANSWER_CLAIM_BINDING: {
                "attempted": True,
                "model_calls": 0,
                "attempts": 0,
                "outcome": PHASE_OUTCOME_REJECTED,
                "error_type": error_type,
            },
        }

    def complete_turn(
        self,
        prepared: PreparedChatTurn,
        suffix: str,
        *,
        reasoning: str = "",
        reasoning_ms: int = 0,
    ) -> ChatTurn:
        with repair_scope(prepared.thread.id, prepared.route.get("interactive_repair")):
            return self._complete_turn(
                prepared, suffix, reasoning=reasoning, reasoning_ms=reasoning_ms
            )

    def _complete_turn(
        self,
        prepared: PreparedChatTurn,
        suffix: str,
        *,
        reasoning: str = "",
        reasoning_ms: int = 0,
    ) -> ChatTurn:
        reply = f"{prepared.base_reply}{suffix}" if prepared.is_continuation else suffix
        gate_blocked_pedagogy = False
        if answer_validation_active(prepared) and prepared.answer_validation is None:
            from src.web.research.answer_layers import strict_publication_requested
            from src.web.research.official_publication import publish_official_fields

            # The reader's own attachment (and whether we really decoded it) and
            # an explicit "verified only" request are part of the publication
            # decision, so the answer never implies a read that did not happen.
            attachment_refs = getattr(prepared.turn, "attachment_refs", ()) or ()
            attachment_present = bool(attachment_refs)
            screenshot_read = True
            if attachment_present:
                try:
                    material = _turn_attachment_material(self.repository, prepared.turn.id)
                except Exception:  # noqa: BLE001 - a missing material read must not block the answer
                    material = []
                screenshot_read = any(
                    isinstance(item, dict)
                    and str(item.get("description") or item.get("text") or "").strip()
                    for item in (material or [])
                )

            reply, field_audit = publish_official_fields(
                prepared.turn.user_message,
                ((prepared.rag or {}).get("web_tools") or {}).get("calls") or [],
                reply,
                attachment_present=attachment_present,
                screenshot_read=screenshot_read,
                strict=strict_publication_requested(prepared.turn.user_message),
                tool_error=str(
                    ((prepared.rag or {}).get("web_tools") or {}).get("error") or ""
                ),
            )
            field_audit["answer_generation_calls"] = _route_generation_calls(prepared.route)
            prepared = replace(prepared, rag={**deepcopy(prepared.rag), "official_field_publication": field_audit})
            published_rag = deepcopy(prepared.rag)
            published_rag["lookup_terminal"] = self._lookup_terminal_snapshot(prepared)
            # A diagnostic field-backed answer never advances learning authority.
            gate_blocked_pedagogy = True
        elif answer_validation_active(prepared):
            try:
                reply, claims_snapshot, audit_phases, gate_blocked_pedagogy = (
                    self._gate_research_answer(prepared, reply)
                )
            except Exception as exc:  # noqa: BLE001 - a gate bug must not erase the answer
                generation_calls = _route_generation_calls(prepared.route)
                reply, claims_snapshot, audit_phases, gate_blocked_pedagogy = (
                    self._degraded_gate_result(
                        prepared,
                        reply,
                        reason_code=f"gate_exception:{type(exc).__name__}",
                        audit_phases={
                            PHASE_ANSWER_GENERATION: {
                                "attempted": True,
                                "model_calls": generation_calls,
                                "attempts": generation_calls,
                                "outcome": PHASE_OUTCOME_COMPLETED,
                                "error_type": "",
                            },
                            PHASE_ANSWER_CLAIM_BINDING: {
                                "attempted": True,
                                "model_calls": 0,
                                "attempts": 0,
                                "outcome": PHASE_OUTCOME_REJECTED,
                                "error_type": "gate_exception",
                            },
                        },
                    )
                )
                if isinstance(prepared.rag, dict):
                    prepared.rag["research_gate_error"] = type(exc).__name__
            audit = build_answer_validation_audit(
                candidate_answer=(
                    f"{prepared.base_reply}{suffix}"
                    if prepared.is_continuation
                    else suffix
                ),
                published_answer=reply,
                phases=audit_phases,
            )
            published_rag = {
                **deepcopy(prepared.rag),
                "answer_validation_audit": audit,
            }
            if claims_snapshot is not None:
                published_rag["answer_claim_snapshot"] = claims_snapshot.to_dict()
            if claims_snapshot is not None and claims_snapshot.status == "validated":
                linked_evidence_ids = {
                    link.evidence_id
                    for link in claims_snapshot.claim_links
                    if link.evidence_id
                }
                published_rag["research_evidence_refs"] = [
                    {
                        "evidence_id": str(row.get("evidence_id") or ""),
                        "claim_id": str(row.get("claim_id") or ""),
                        "title": str(row.get("title") or ""),
                        "url": str(row.get("url") or ""),
                        "source_cluster_id": str(row.get("source_cluster_id") or ""),
                        "published_at": str(row.get("published_at") or ""),
                    }
                    for row in (prepared.answer_validation or {}).get(
                        "evidence_rows"
                    )
                    or ()
                    if isinstance(row, dict)
                    and str(row.get("evidence_id") or "") in linked_evidence_ids
                ]
            # The research continuation is decided by what was read, not by
            # which publication branch produced the text: a validated answer
            # still needs the same handoff when fields remain unresolved.
            published_rag["lookup_terminal"] = self._lookup_terminal_snapshot(prepared)
        else:
            published_rag = deepcopy(prepared.rag)
        reply = validate_repair_output(
            reply, prepared.route, self.repository, prepared.thread.id
        )
        # A provider can finish normally after yielding zero (or whitespace-only)
        # tokens.  Persisting that as "completed" makes the user see no answer
        # and prevents the normal failed-turn retry/recovery path on reload.
        if not reply.strip():
            failure = RuntimeError("模型本轮没有可发布的回答正文；请重试。")
            prepared.route["generation"] = error_outcome(failure)
            self.fail_turn(prepared, reasoning=reasoning, reasoning_ms=reasoning_ms)
            raise failure
        evaluation = self.dependencies.pedagogy_engine.evaluate_response(
            reply,
            plan=prepared.pedagogy_plan,
        )
        committed_state = self.dependencies.pedagogy_engine.apply_transition(
            before=prepared.learning_state_before,
            planned=prepared.learning_state,
            evaluation=evaluation,
        )
        if _requires_mastery_evidence(prepared.pedagogy_plan):
            if prepared.learner_evaluation.final_decision != "accept":
                committed_state = LearningState.from_dict(
                    {
                        **prepared.learning_state_before.to_dict(),
                        "payload": {
                            **prepared.learning_state_before.payload,
                            "pedagogy_evaluation": prepared.learner_evaluation.to_dict(),
                            "state_advance_blocked": True,
                        },
                    }
                )
        if gate_blocked_pedagogy:
            committed_state = prepared.learning_state_before
        if "review" in prepared.route:
            committed_state = LearningState.from_dict(prepared.thread.learning_state)
        committed_payload = (
            dict(prepared.thread.learning_state)
            if "review" in prepared.route else committed_state.to_dict()
        )
        pedagogy_snapshot = {
            **prepared.turn.pedagogy_snapshot,
            "assistant_evaluation": {
                "passed": evaluation.passed,
                "violations": list(evaluation.violations),
                "question_count": evaluation.question_count,
            },
            "committed_learning_state": committed_state.to_dict(),
        }
        # Persist the answer's own usage with the turn. The process counter is
        # lost on restart and the SSE route's task hopping can leave the scope
        # unbound, so the durable snapshot is the only record a later review can
        # trust.
        try:
            from src.llm_usage import snapshot as _usage_snapshot

            answer_usage = _usage_snapshot(prepared.turn.id)
            if answer_usage.get("calls"):
                published_rag["answer_usage"] = answer_usage
        except Exception:
            pass
        completed_truth = _normalized_turn_truth(
            turn=prepared.turn,
            fallback_turn_id=prepared.turn.id,
            thread_id=prepared.thread.id,
            user_message=prepared.turn.user_message,
            assistant_message=reply,
            reasoning=reasoning,
            reasoning_ms=reasoning_ms,
            status="completed",
            role=prepared.route["role"],
            mode=prepared.route["mode"],
            model=prepared.route["model_profile"],
            route_snapshot=prepared.route,
            rag_snapshot=published_rag,
            pedagogy_snapshot=pedagogy_snapshot,
            parent_turn_id=prepared.turn.parent_turn_id,
            operation_id=prepared.turn.operation_id,
            conversation_instruction=prepared.turn.conversation_instruction,
        )
        updated = self.repository.complete_chat_turn_with_pedagogy(
            prepared.turn.id,
            assistant_message=reply,
            reasoning=reasoning,
            reasoning_ms=reasoning_ms,
            learning_state=committed_payload,
            route_snapshot={
                **prepared.route,
                "learning_state": committed_payload,
                "web_context_used": prepared.web_context_used,
                "is_continuation": prepared.is_continuation,
                "is_continuation_resolved": prepared.is_continuation,
                "answer_generation_calls": _route_generation_calls(prepared.route),
            },
            rag_snapshot=completed_truth.rag_snapshot,
            operation_id=prepared.turn.operation_id or "",
            pedagogy_snapshot=pedagogy_snapshot,
            supersede_parent_turn_id=prepared.retry_parent_turn_id,
            pedagogy_eval_run=prepared.learner_evaluation,
        )
        return updated

    def interrupt_turn(
        self,
        prepared: PreparedChatTurn,
        suffix: str,
        *,
        reasoning: str | None = None,
        reasoning_ms: int | None = None,
    ) -> ChatTurn:
        return self._finish_incomplete_turn(
            prepared,
            suffix,
            status="interrupted",
            reasoning=reasoning,
            reasoning_ms=reasoning_ms,
        )

    def fail_turn(
        self,
        prepared: PreparedChatTurn,
        suffix: str = "",
        *,
        reasoning: str | None = None,
        reasoning_ms: int | None = None,
    ) -> ChatTurn:
        return self._finish_incomplete_turn(
            prepared,
            suffix,
            status="failed",
            reasoning=reasoning,
            reasoning_ms=reasoning_ms,
        )

    def _finish_incomplete_turn(
        self,
        prepared: PreparedChatTurn,
        suffix: str,
        *,
        status: Literal["interrupted", "failed"],
        reasoning: str | None = None,
        reasoning_ms: int | None = None,
    ) -> ChatTurn:
        reply = f"{prepared.base_reply}{suffix}" if prepared.is_continuation else suffix
        if _official_publication_required(prepared):
            reply = ""
        route_snapshot = {**prepared.route, status: True}
        if status == "interrupted":
            route_snapshot["answer_generation_calls"] = _route_generation_calls(prepared.route)
        truth = _normalized_turn_truth(
            turn=prepared.turn,
            fallback_turn_id=prepared.turn.id,
            thread_id=prepared.thread.id,
            user_message=prepared.turn.user_message,
            assistant_message=reply,
            reasoning=reasoning or "",
            reasoning_ms=reasoning_ms or 0,
            status=status,
            role=prepared.route["role"],
            mode=prepared.route["mode"],
            model=prepared.route["model_profile"],
            route_snapshot=route_snapshot,
            rag_snapshot=prepared.rag,
            pedagogy_snapshot=prepared.turn.pedagogy_snapshot,
            parent_turn_id=prepared.turn.parent_turn_id,
            operation_id=prepared.turn.operation_id,
            conversation_instruction=prepared.turn.conversation_instruction,
        )
        updated = self.repository.update_chat_turn(
            prepared.turn.id,
            assistant_message=reply,
            reasoning=reasoning,
            reasoning_ms=reasoning_ms,
            status=status,
            route_snapshot=truth.route_snapshot,
            rag_snapshot=truth.rag_snapshot,
            pedagogy_snapshot=truth.pedagogy_snapshot,
            operation_id=prepared.turn.operation_id,
            expected_operation_id=prepared.turn.operation_id,
            enforce_operation_owner=True,
            expected_status="streaming",
            release_operation=True,
            forbid_cancel_requested=True,
        )
        if updated is None:
            raise RuntimeError(f"Chat turn disappeared: {prepared.turn.id}")
        return updated

    def _validate_turn_command(
        self,
        command: ChatCommand,
    ) -> tuple[ChatCommand, ChatTurn | None, ChatTurn | None]:
        if command.continuation_of_turn_id and command.retry_of_turn_id:
            raise ValueError("A chat turn cannot be both a continuation and a retry")
        if command.continuation_of_turn_id:
            target_id = command.continuation_of_turn_id
            if command.turn_id and command.turn_id != target_id:
                raise ValueError("turn_id must match continuation_of_turn_id")
            existing = self.repository.get_chat_turn(target_id)
            if existing is None:
                raise ValueError(f"Continuation target does not exist: {target_id}")
            if command.thread_id and command.thread_id != existing.thread_id:
                raise ValueError(f"Chat turn {target_id} belongs to a different thread")
            if command.saved_research is not None:
                tools = existing.rag_snapshot.get("web_tools") or {}
                if (
                    existing.assistant_message or existing.cancel_requested_at
                    or existing.user_message != command.saved_research.query
                    or (tools.get("run_id") and tools["run_id"] != command.saved_research.run_id)
                    or (command.operation_id and command.operation_id == existing.operation_id)
                ):
                    raise ValueError("仅可恢复原问题尚未写入的回答")
            if existing.status != "interrupted":
                raise ValueError(
                    f"Chat turn cannot be continued from status {existing.status}: {target_id}"
                )
            return (
                replace(
                    command,
                    user_input=existing.user_message,
                    thread_id=existing.thread_id,
                    turn_id=target_id,
                ),
                existing,
                None,
            )
        retry_parent = None
        if command.retry_of_turn_id:
            retry_parent = self.repository.get_chat_turn(command.retry_of_turn_id)
            if retry_parent is None:
                raise ValueError(f"Retry target does not exist: {command.retry_of_turn_id}")
            if command.thread_id and command.thread_id != retry_parent.thread_id:
                raise ValueError(
                    f"Chat turn {command.retry_of_turn_id} belongs to a different thread"
                )
            if retry_parent.status not in {"interrupted", "failed", "cancelled"}:
                raise ValueError(
                    f"Chat turn cannot be retried from status {retry_parent.status}: {retry_parent.id}"
                )
            command = replace(
                command,
                user_input=retry_parent.user_message,
                thread_id=retry_parent.thread_id,
                # Retry the original question with its server-validated attachments.
                attachment_refs=[dict(ref) for ref in retry_parent.attachment_refs],
            )
        existing = self.repository.get_chat_turn(command.turn_id) if command.turn_id else None
        if existing is not None and command.thread_id and existing.thread_id != command.thread_id:
            raise ValueError(f"Chat turn {existing.id} belongs to a different thread")
        return command, existing, retry_parent

    def commit_partial_turn(
        self,
        *,
        thread_id: str,
        turn_id: str,
        operation_id: str,
        user_input: str,
        assistant_message: str,
        role: str,
        mode: str,
        model: str,
        route_snapshot: dict[str, Any],
        rag_snapshot: dict[str, Any],
        conversation_instruction: str,
    ) -> tuple[ChatTurn, bool]:
        thread = self.repository.get_chat_thread(thread_id)
        if thread is None or thread.status != "active":
            raise ValueError(f"Chat thread not found or inactive: {thread_id}")
        existing = self.repository.get_chat_turn(turn_id)
        if existing is None:
            raise ValueError(f"Chat turn not found: {turn_id}")
        if existing.thread_id != thread_id:
            raise ValueError(
                f"Chat turn {turn_id} belongs to a different thread"
            )
        if existing.operation_id != operation_id:
            raise ValueError(f"Chat turn operation ownership lost: {turn_id}")
        if existing.status not in {"streaming", "interrupted"}:
            return existing, False
        stored_reply = assistant_message
        from src.web.research.official_resolver import official_plan

        server_tools = existing.rag_snapshot.get("web_tools") or {}
        gated_partial = bool(server_tools.get("enabled") and (
            official_plan(existing.user_message) or _research_intent(existing.route_snapshot)
        ))
        if gated_partial:
            stored_reply = ""
        if existing.assistant_message and not gated_partial:
            stored_reply = _preferred_partial_reply(
                existing.assistant_message,
                assistant_message,
            )
        if existing.status == "interrupted" and existing.assistant_message == stored_reply:
            return existing, False
        route_truth = deepcopy(existing.route_snapshot)
        partial_truth = _normalized_turn_truth(
            turn=existing,
            fallback_turn_id=turn_id,
            thread_id=thread_id,
            user_message=existing.user_message,
            assistant_message=stored_reply,
            status="interrupted",
            role=existing.role,
            mode=existing.mode,
            model=existing.model,
            route_snapshot=route_truth,
            rag_snapshot=existing.rag_snapshot,
            pedagogy_snapshot=existing.pedagogy_snapshot,
            parent_turn_id=existing.parent_turn_id,
            operation_id=operation_id,
            conversation_instruction=existing.conversation_instruction,
        )
        updated = self.repository.update_chat_turn(
            turn_id,
            assistant_message=stored_reply,
            status="interrupted",
            route_snapshot=partial_truth.route_snapshot,
            rag_snapshot=partial_truth.rag_snapshot,
            pedagogy_snapshot=partial_truth.pedagogy_snapshot,
            expected_operation_id=operation_id,
            enforce_operation_owner=existing.status == "streaming",
            expected_status=existing.status,
            release_operation=existing.status == "streaming",
            forbid_cancel_requested=True,
        )
        if updated is None:
            raise ValueError(f"Chat turn not found: {turn_id}")
        return updated, True

    def _runtime_modes(self, requested: str | None):
        runtime_modes = self.dependencies.load_runtime_modes()
        if not requested:
            return runtime_modes
        if requested not in PERFORMANCE_MODES:
            raise ValueError(f"Invalid performance_mode: {requested}")
        return replace(runtime_modes, performance_mode=requested)

    def _previous_persisted_mode(self, thread_id: str) -> str | None:
        turns = self.repository.list_chat_turns(thread_id)
        for turn in reversed(turns):
            if turn.status != "superseded" and turn.mode:
                return turn.mode
        return None

    def _previous_disclosed_evidence_ids(self, thread_id: str) -> tuple[str, ...]:
        turns = self.repository.list_chat_turns(thread_id)
        for turn in reversed(turns):
            if turn.status != "completed":
                continue
            units = turn.pedagogy_snapshot.get("evidence_units", ())
            if not isinstance(units, list):
                return ()
            return tuple(
                str(unit["source_id"])
                for unit in units
                if isinstance(unit, dict) and str(unit.get("source_id", "")).strip()
            )
        return ()


def _normalized_turn_truth(
    *,
    turn: ChatTurn | None,
    fallback_turn_id: str,
    thread_id: str,
    user_message: str,
    assistant_message: str,
    status: str,
    role: str,
    mode: str,
    model: str,
    route_snapshot: dict[str, Any],
    rag_snapshot: dict[str, Any],
    pedagogy_snapshot: dict[str, Any],
    parent_turn_id: str | None,
    operation_id: str | None,
    conversation_instruction: str,
    reasoning: str = "",
    reasoning_ms: int = 0,
) -> ChatTurn:
    normalized_rag = deepcopy(rag_snapshot)
    raw_claims = normalized_rag.get("answer_claim_snapshot")
    if status == "completed" and isinstance(raw_claims, dict):
        if raw_claims.get("status") == "unavailable":
            normalized_rag.pop("answer_claim_snapshot", None)
    return ChatTurn(
        id=turn.id if turn is not None else fallback_turn_id,
        thread_id=thread_id,
        user_message=user_message,
        assistant_message=assistant_message,
        reasoning=reasoning,
        reasoning_ms=reasoning_ms,
        status=status,
        role=role,
        mode=mode,
        model=model,
        route_snapshot=deepcopy(route_snapshot),
        rag_snapshot=normalized_rag,
        pedagogy_snapshot=deepcopy(pedagogy_snapshot),
        parent_turn_id=parent_turn_id,
        operation_id=operation_id,
        conversation_instruction=conversation_instruction,
        created_at=turn.created_at if turn is not None else utc_now(),
        updated_at=utc_now(),
    )




def _persisted_generation_calls(turn: ChatTurn) -> int:
    """Recover durable generation truth for a continuation.

    New interrupted turns carry an explicit server-owned count in the route
    snapshot. Legacy interrupted turns predate that marker; reaching the
    interrupted state itself proves at least one physical generation attempt,
    so they conservatively resume from one instead of silently undercounting.
    """
    if "answer_generation_calls" in turn.route_snapshot:
        return _route_generation_calls(turn.route_snapshot)
    return 1 if turn.status == "interrupted" else 0


def _requires_mastery_evidence(plan: PedagogyTurnPlan) -> bool:
    return plan.phase in {"transfer", "complete", "deliver"} or plan.move in {
        "transfer",
        "transfer_test",
        "close_stage",
    }


def _previous_assistant_role(history: list[dict[str, Any]]) -> str | None:
    from src.role_manager import ROLE_IDS

    for message in reversed(history):
        if message.get("role") != "assistant":
            continue
        avatar_role = message.get("avatarRole")
        if avatar_role in ROLE_IDS:
            return str(avatar_role)
    return None


def _web_context_provenance(
    web_context: str,
    run_id: str | None,
) -> dict[str, Any]:
    used = bool(web_context.strip())
    normalized_run_id = str(run_id or "").strip()
    return {
        "used": used,
        "run_id": normalized_run_id if used and normalized_run_id else "",
        "source": "research_run" if used and normalized_run_id else "manual",
    }


def _tool_context(history: list[dict[str, Any]]) -> str:
    recent = history[-6:]
    from src.context_material import excerpt
    from src.web.conversation_query import research_query_lead

    lead = research_query_lead(history)

    context = "\n".join(
        f"{str(message.get('role', 'user'))}: {excerpt(str(message.get('content', '')), 500)}"
        for message in recent
        if isinstance(message, dict)
    )
    return f"Research query lead: {lead[:500]}\n{context}" if lead else context


def _continuation_instruction(
    command: ChatCommand, prior: str | None = None, *, occupied: object = "", following: tuple[object, ...] = (),
) -> str:
    prior = (command.partial_reply if prior is None else prior).strip()
    if not command.continuation_of_turn_id or not prior:
        return ""
    from src.context_material import excerpt, fit_text, input_room

    room = input_room(occupied=(occupied, command.user_input), following=following)
    prior = excerpt(prior, 800) if room is None else fit_text(prior, room, command.user_input)
    if not prior:
        return ""
    return (
        "[继续生成指令]\n"
        "请从下面已经输出的内容之后继续回答，不要重复已输出的部分。\n"
        f"已输出内容：\n{prior}"
    )


def _preferred_partial_reply(stored: str, supplied: str) -> str:
    if not stored:
        return supplied
    if not supplied or supplied == stored:
        return stored
    if supplied.startswith(stored):
        return supplied
    if stored.startswith(supplied):
        return stored
    raise ValueError("Supplied partial reply conflicts with the stored turn")


def _session_settings(command: ChatCommand, context_mode: str) -> dict[str, Any]:
    chat_top_k = command.rag_chat_top_k or command.rag_top_k
    return {
        "selectedRole": command.selected_role,
        "selectedMode": command.selected_mode,
        "selectedModel": "flash",
        "relationshipMode": command.relationship_mode,
        "contextMode": context_mode,
        "ragEnabled": command.rag_enabled,
        "ragSettings": {
            "chatTopK": chat_top_k,
            "topK": command.rag_search_top_k or chat_top_k,
            "retrievalMode": command.rag_retrieval_mode,
            "minScore": command.rag_min_score,
        },
        "keepCurrentRole": command.keep_current_role,
    }
