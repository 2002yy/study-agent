"""Answer publication gate tests (RQ1-C answer batch).

Research-backed turns (carrying a server-owned ``answer_validation`` plan)
publish the generated candidate only when claim/evidence binding validates.
Everything else replaces the learner-facing text with the canonical blocked
copy while the rejected audit truth is persisted in the same commit.
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable, Sequence

import pytest

from src.application.chat_service import (
    RESEARCH_ANSWER_BLOCKED_COPY,
    ChatCommand,
    ChatDependencies,
    ChatService,
)
from src.application.policy_chat_service import (
    ExternalDataPolicyChatService,
    PolicyChatCommand,
)
from src.domain.answer_claims import answer_content_hash
from src.domain.answer_validation import sha256_text
from src.domain.runtime_entities import ChatTurn
from src.infrastructure.sqlite.database import RuntimeDatabase
from src.mode_manager import RuntimeModes
from src.pedagogy.evaluation import PedagogyEvaluationService
from src.repositories.runtime_repository import RuntimeRepository
from src.application.research_delivery import (
    DRAFT_HEADING,
    NO_ANSWER_HEADING,
)
from src.web.research.official_publication import ABSTENTION
from src.tools.web_agent import WebToolTrace

EVIDENCE_ID = "evidence_abc123"
RESEARCH_CLAIM_ID = "research_claim_1"
CANDIDATE = "该版本已正式发布，并修复了已知问题。"
CLAIM_TEXT = "该版本已正式发布。"
ANSWER = "candidate text to publish"


@pytest.fixture(autouse=True)
def _legacy_strict_publication_contract(monkeypatch):
    """Keep the former binder contract exercised explicitly, not as default."""

    monkeypatch.setenv("RESEARCH_PUBLICATION_MODE", "strict")


class _FakeRagResult:
    context = "local context"

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": "found",
            "context": "local",
            "result_count": 0,
            "results": [],
        }


def _row(evidence_id: str = EVIDENCE_ID) -> dict[str, Any]:
    return {
        "evidence_id": evidence_id,
        "claim_id": RESEARCH_CLAIM_ID,
        "title": "Official release",
        "url": "https://official.example/release",
        "source_role": "official_statement",
        "source_cluster_id": "cluster_1",
        "relation": "supports",
        "strength": "strong",
        "locator": "第四段",
        "anchored_spans": ("official confirmation of the release",),
        "caveats": (),
    }


def _segment_entry(
    ref: str,
    *,
    kind: str = "factual",
    status: str = "asserted",
    support: Sequence[str] = (),
) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "segment_ref": ref,
        "kind": kind,
        "evidence_support": list(support),
    }
    if status:
        entry["status"] = status
    return entry


def _binding_payload(
    segments: Sequence[dict[str, Any]],
    *,
    refused: bool = False,
    segment_count: int = 1,
) -> str:
    """Build a v3 payload covering exactly ``segment_count`` server segments."""
    provided = {
        str(entry.get("segment_ref"))
        for entry in segments
        if isinstance(entry, dict)
    }
    entries = [dict(entry) for entry in segments if isinstance(entry, dict)]
    default_support: list[str] = []
    for entry in entries:
        if entry.get("segment_ref") == "s1":
            default_support = list(entry.get("evidence_support") or [])
            break
    for index in range(1, segment_count + 1):
        ref = f"s{index}"
        if ref not in provided:
            entries.append(
                {
                    "segment_ref": ref,
                    "kind": "factual",
                    "status": "asserted",
                    "evidence_support": list(default_support),
                }
            )
    return json.dumps(
        {"refused": refused, "segments": entries}, ensure_ascii=False
    )


def _command(
    *,
    rows: list[dict[str, Any]] | None = None,
    allowed_attempts: int = 1,
    policy_service: bool = False,
) -> ChatCommand | PolicyChatCommand:
    base: dict[str, Any] = dict(
        user_input="该版本发布了吗？",
        selected_role="nahida",
        web_context="source block text",
        web_context_run_id="web_lookup_1",
        answer_validation=(
            {"evidence_rows": rows, "allowed_attempts": allowed_attempts}
            if rows is not None
            else None
        ),
    )
    if policy_service:
        base["research_sources"] = {"run_id": "web_lookup_1"}
        return PolicyChatCommand(**base)
    return ChatCommand(**base)


def _dependencies(
    chat_fn: Callable[..., str],
    *,
    web_tools: WebToolTrace | None = None,
    route: dict[str, Any] | None = None,
) -> ChatDependencies:
    return ChatDependencies(
        load_runtime_modes=lambda: RuntimeModes(
            memory_mode="preview", performance_mode="standard"
        ),
        read_memory_bundle=lambda context_mode: {},
        build_role_prompt=lambda role, **kwargs: f"role:{role}",
        route_request=lambda **kwargs: dict(
            route
            or {
                "role": "nahida",
                "mode": "普通",
                "model_profile": "flash",
                "reason": "test",
            }
        ),
        retrieve_local_knowledge=lambda *args, **kwargs: _FakeRagResult(),
        build_messages=lambda **kwargs: [
            {"role": "system", "content": kwargs["role_prompt"]},
            {"role": "user", "content": kwargs["user_input"]},
        ],
        chat=chat_fn,
        stream_chat=lambda *args, **kwargs: iter(["part", " two"]),
        chat_max_tokens=lambda performance_mode: 1000,
        resolve_web_tools=(
            (lambda *args, **kwargs: web_tools)
            if web_tools is not None
            else (lambda *args, **kwargs: WebToolTrace(enabled=False))
        ),
        pedagogy_evaluation=PedagogyEvaluationService(),
    )


def _service(
    tmp_path,
    chat_fn: Callable[..., str],
    *,
    policy_service: bool = False,
    web_tools: WebToolTrace | None = None,
    route: dict[str, Any] | None = None,
) -> tuple[ChatService, RuntimeRepository]:
    repository = RuntimeRepository(RuntimeDatabase(tmp_path / "runtime.db"))
    service_class = ExternalDataPolicyChatService if policy_service else ChatService
    service = service_class(
        repository, _dependencies(chat_fn, web_tools=web_tools, route=route)
    )
    return service, repository


def _turn(repository: RuntimeRepository, turn_id: str) -> ChatTurn:
    turn = repository.get_chat_turn(turn_id)
    if turn is None:
        raise AssertionError(f"turn not found: {turn_id}")
    return turn


def _audit(turn: ChatTurn) -> dict[str, Any]:
    stored = (turn.rag_snapshot or {}).get("answer_validation_audit")
    if not isinstance(stored, dict):
        raise AssertionError("missing answer_validation_audit")
    return stored


def _delivery(turn: ChatTurn) -> dict[str, Any]:
    stored = (turn.rag_snapshot or {}).get("research_delivery")
    if not isinstance(stored, dict):
        raise AssertionError("missing research_delivery")
    return stored


def _run_turn(
    service: ChatService,
    repository: RuntimeRepository,
    command: ChatCommand | PolicyChatCommand,
) -> tuple[str, ChatTurn]:
    prepared = service.start_turn(command)
    reply = service.generate(prepared)
    return reply, _turn(repository, prepared.turn.id)


def test_default_simple_research_publishes_markdown_without_binder(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.delenv("RESEARCH_PUBLICATION_MODE", raising=False)
    answer = (
        "## 2. 并发风险\n\n"
        "4 个 worker 可能竞争写锁。"
        "[本轮资料](https://official.example/release)\n\n"
        "## 3. 迁移条件\n\n"
        "| 触发条件 | 理由 |\n| --- | --- |\n"
        "| 需要多机共享 | 文件系统约束 |"
    )
    tasks: list[str] = []
    sent_messages: list[dict[str, str]] = []

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        tasks.append(kwargs.get("task_name", ""))
        sent_messages.extend(args[0])
        if kwargs.get("task_name") == "answer_claim_binding":
            raise AssertionError("simple mode must never invoke the binder")
        return answer

    service, repository = _service(tmp_path, chat_fn)
    reply, turn = _run_turn(service, repository, _command(rows=[_row()]))

    assert reply == answer
    assert turn.status == "completed"
    assert tasks == ["single_chat"]
    assert any(
        item.get("role") == "system"
        and "https://official.example/release" in item.get("content", "")
        and "不必逐字引用" in item.get("content", "")
        for item in sent_messages
    )
    assert "2. 并发风险" in reply and "| --- | --- |" in reply
    assert "answer_claim_binding" not in _audit(turn)["phases"]
    assert (turn.rag_snapshot or {})["research_publication_mode"] == "simple"
    assert turn.answer_claim_snapshot["status"] == "unavailable"
    refs = (turn.rag_snapshot or {})["research_evidence_refs"]
    assert [ref["url"] for ref in refs] == ["https://official.example/release"]
    evidence_refs = turn.evidence_snapshot["refs"]
    assert evidence_refs[0]["selection_reason"] == "research_read_cited_unverified"


def test_unmapped_citations_keep_text_without_assigning_numbers_to_urls(tmp_path, monkeypatch):
    monkeypatch.setenv("RESEARCH_PUBLICATION_MODE", "simple")
    original = "第一项[citation:13][citation:1]。第二项[citation:2]。"
    service, repository = _service(tmp_path, lambda *a, **kw: original)
    prepared = service.start_turn(_command(rows=[_row()]))
    prepared.rag["web_tools"]["calls"] = [
        {"name": "web_read", "result": {"url": "https://failed.example/", "ok": False}}
    ]
    reply = service.generate(prepared)
    turn = _turn(repository, prepared.turn.id)
    assert reply.startswith(DRAFT_HEADING) and "第一项" in reply and "第二项" in reply
    assert "citation:" not in reply and "3 处" in reply and "failed.example" not in reply
    assert "https://official.example/release" in reply.split("本轮实际读取的来源")[1]
    assert _delivery(turn)["reason_code"] == "unresolved_citation"
    assert turn.rag_snapshot["answer_gate_candidate"]["text"] == original
    assert not turn.rag_snapshot.get("research_evidence_refs")


def test_simple_research_removes_an_unread_citation_and_publishes(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("RESEARCH_PUBLICATION_MODE", "simple")
    tasks: list[str] = []

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        tasks.append(kwargs.get("task_name", ""))
        return "请看[备份](https://official.example/backup)中的说明。"

    service, repository = _service(tmp_path, chat_fn)
    reply, turn = _run_turn(service, repository, _command(rows=[_row()]))

    assert reply != RESEARCH_ANSWER_BLOCKED_COPY
    assert reply.startswith("【未完整核实的研究草稿】")
    assert "请看备份中的说明。" in reply
    assert "https://official.example/backup" not in reply
    assert "已移除 1 处引用" in reply
    scope = (turn.rag_snapshot or {})["answer_citation_scope"]
    assert scope["outside"] == [{
        "url": "https://official.example/backup",
        "kind": "read_host_page_not_read",
    }]
    assert scope["removed"] == ["https://official.example/backup"]
    assert scope["policy"] == "removed_unbound_citations"
    assert scope["downgraded"] is True
    assert turn.answer_claim_snapshot["status"] != "rejected"


def test_simple_research_keeps_a_valid_citation_after_local_removal(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv("RESEARCH_PUBLICATION_MODE", "simple")

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        return (
            "发布说明见[官方](https://official.example/release)，"
            "备份见[备份](https://official.example/backup)。"
        )

    service, repository = _service(tmp_path, chat_fn)
    reply, turn = _run_turn(service, repository, _command(rows=[_row()]))

    assert reply != RESEARCH_ANSWER_BLOCKED_COPY
    assert reply.startswith("【部分结论尚未核实】")
    assert "[官方](https://official.example/release)" in reply
    assert "https://official.example/backup" not in reply
    assert "已移除 1 处引用" in reply
    scope = (turn.rag_snapshot or {})["answer_citation_scope"]
    assert scope["downgraded"] is False
    assert scope["removed"] == ["https://official.example/backup"]


def test_passed_binding_publishes_candidate_with_full_audit(tmp_path) -> None:
    """Answer generation and a passed binding are both authoritative-audited."""
    calls = [_binding_payload([_segment_entry("s1", support=(EVIDENCE_ID,))])]
    log = {"calls": 0, "tasks": []}

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        log["calls"] += 1
        log["tasks"].append(kwargs.get("task_name", ""))
        return calls.pop(0) if log["calls"] > 1 else CANDIDATE

    service, repository = _service(tmp_path, chat_fn)
    reply, turn = _run_turn(service, repository, _command(rows=[_row()]))
    assert reply == CANDIDATE
    assert turn.status == "completed"
    assert turn.assistant_message == CANDIDATE
    audit = _audit(turn)
    assert audit["schema_version"] == "answer-validation-audit-v1"
    assert audit["candidate_answer_sha256"] == sha256_text(CANDIDATE)
    assert audit["learner_answer_sha256"] == sha256_text(CANDIDATE)
    generation = audit["phases"]["answer_generation"]
    assert generation["outcome"] == "completed"
    assert generation["model_calls"] == 1
    binding = audit["phases"]["answer_claim_binding"]
    assert binding["outcome"] == "passed"
    assert binding["model_calls"] == 1
    assert binding["error_type"] == ""
    assert log["calls"] == 2
    assert log["tasks"] == ["single_chat", "answer_claim_binding"]
    claims = (turn.rag_snapshot or {}).get("answer_claim_snapshot")
    assert claims is not None and claims["status"] == "validated"
    assert claims["answer_hash"] == answer_content_hash(CANDIDATE)


def test_rejected_binding_publishes_a_labelled_draft(tmp_path) -> None:
    calls = [json.dumps({"refused": True, "claims": [], "claim_links": []})]

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        return calls.pop(0) if kwargs.get("task_name") == "answer_claim_binding" else ANSWER

    service, repository = _service(tmp_path, chat_fn)
    reply, turn = _run_turn(service, repository, _command(rows=[_row()]))
    assert reply.startswith(DRAFT_HEADING)
    assert ANSWER in reply
    assert turn.status == "completed"
    assert turn.assistant_message == reply
    audit = _audit(turn)
    assert audit["candidate_answer_sha256"] == sha256_text(ANSWER)
    assert audit["learner_answer_sha256"] == sha256_text(reply)
    assert audit["candidate_answer_sha256"] != audit["learner_answer_sha256"]
    binding = audit["phases"]["answer_claim_binding"]
    assert binding["outcome"] == "rejected"
    assert binding["model_calls"] == 1
    claims = (turn.rag_snapshot or {}).get("answer_claim_snapshot")
    assert claims is not None and claims["status"] == "rejected"
    # The stored snapshot is normalized against the published surface, while
    # the audit keeps the pre-gate candidate hash.
    assert claims["answer_hash"] == answer_content_hash(reply)
    delivery = _delivery(turn)
    assert delivery["outcome"] == "draft"
    assert delivery["verified"] is False
    assert (turn.rag_snapshot or {})["answer_gate_candidate"]["text"] == ANSWER


def test_zero_remaining_budget_makes_zero_binder_calls(tmp_path) -> None:
    calls = {"calls": 0}

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        calls["calls"] += 1
        return ANSWER

    service, repository = _service(tmp_path, chat_fn)
    reply, turn = _run_turn(
        service, repository, _command(rows=[_row()], allowed_attempts=0)
    )
    assert reply.startswith(DRAFT_HEADING)
    assert ANSWER in reply
    assert calls["calls"] == 1
    audit = _audit(turn)
    binding = audit["phases"]["answer_claim_binding"]
    assert binding["outcome"] == "budget_exhausted"
    assert binding["model_calls"] == 0
    assert binding["error_type"] == "budget_exhausted"
    assert _delivery(turn)["reason_code"] == "budget_exhausted"


def test_retry_counts_every_physical_binder_call(tmp_path) -> None:
    calls = {"binding": 0}

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        if kwargs.get("task_name") == "answer_claim_binding":
            calls["binding"] += 1
            if calls["binding"] == 1:
                raise TimeoutError("transient timeout")
            return _binding_payload([_segment_entry("s1", support=(EVIDENCE_ID,))])
        return ANSWER

    service, repository = _service(tmp_path, chat_fn)
    reply, turn = _run_turn(
        service, repository, _command(rows=[_row()], allowed_attempts=2)
    )
    assert reply == ANSWER
    audit = _audit(turn)
    binding = audit["phases"]["answer_claim_binding"]
    assert binding["outcome"] == "passed"
    assert binding["model_calls"] == 2
    assert binding["attempts"] == 2


def test_single_authorized_attempt_does_not_retry(tmp_path) -> None:
    calls = {"binding": 0}

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        if kwargs.get("task_name") == "answer_claim_binding":
            calls["binding"] += 1
            raise TimeoutError("transient timeout")
        return ANSWER

    service, repository = _service(tmp_path, chat_fn)
    reply, turn = _run_turn(service, repository, _command(rows=[_row()]))
    assert reply.startswith(DRAFT_HEADING)
    assert ANSWER in reply
    assert calls["binding"] == 1
    audit = _audit(turn)
    binding = audit["phases"]["answer_claim_binding"]
    assert binding["outcome"] == "rejected"
    assert binding["model_calls"] == 1
    assert binding["error_type"] == "producer_failed:TimeoutError"
    assert _delivery(turn)["reason_code"].startswith("producer_failed")


def test_provider_error_never_leaks_raw_message(tmp_path) -> None:
    def chat_fn(*args: Any, **kwargs: Any) -> str:
        if kwargs.get("task_name") == "answer_claim_binding":
            raise RuntimeError("secret internal provider detail")
        return ANSWER

    service, repository = _service(tmp_path, chat_fn)
    reply, turn = _run_turn(service, repository, _command(rows=[_row()]))
    assert reply.startswith(DRAFT_HEADING)
    assert ANSWER in reply
    persisted = json.dumps(turn.rag_snapshot or {})
    assert "secret internal provider detail" not in persisted
    assert "secret internal provider detail" not in reply
    audit = _audit(turn)
    binding = audit["phases"]["answer_claim_binding"]
    assert binding["error_type"] == "producer_failed:RuntimeError"


def test_missing_evidence_brief_publishes_a_labelled_draft(tmp_path) -> None:
    calls = {"calls": 0}

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        calls["calls"] += 1
        return ANSWER

    service, repository = _service(tmp_path, chat_fn)
    reply, turn = _run_turn(service, repository, _command(rows=[]))
    assert reply.startswith(DRAFT_HEADING)
    assert ANSWER in reply
    assert calls["calls"] == 1
    audit = _audit(turn)
    binding = audit["phases"]["answer_claim_binding"]
    assert binding["outcome"] == "rejected"
    assert binding["model_calls"] == 0
    assert binding["error_type"] == "missing_evidence_brief"
    assert _delivery(turn)["reason_code"] == "missing_evidence_brief"


def test_default_simple_mode_also_fails_closed_without_evidence(
    tmp_path, monkeypatch
) -> None:
    """P0-3 holds in the new default: no read evidence, no published answer."""

    monkeypatch.delenv("RESEARCH_PUBLICATION_MODE", raising=False)
    calls = {"calls": 0}

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        calls["calls"] += 1
        return ANSWER

    service, repository = _service(tmp_path, chat_fn)
    reply, turn = _run_turn(service, repository, _command(rows=[]))

    assert reply.startswith(DRAFT_HEADING)
    assert ANSWER in reply
    assert calls["calls"] == 1
    assert "research_publication_mode" not in (turn.rag_snapshot or {})
    binding = _audit(turn)["phases"]["answer_claim_binding"]
    assert binding["outcome"] == "rejected"
    assert binding["model_calls"] == 0
    assert binding["error_type"] == "missing_evidence_brief"


def test_normal_chat_has_no_validation_audit_at_all(tmp_path) -> None:
    calls = {"calls": 0}

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        calls["calls"] += 1
        return "ordinary reply without research"

    service, repository = _service(tmp_path, chat_fn)
    plain = _command(rows=None)
    assert plain.answer_validation is None
    reply, turn = _run_turn(service, repository, plain)
    assert reply == "ordinary reply without research"
    assert calls["calls"] == 1
    assert "answer_validation_audit" not in (turn.rag_snapshot or {})


def test_client_forged_audit_is_replaced_on_load(tmp_path) -> None:
    calls = [_binding_payload([_segment_entry("s1", support=(EVIDENCE_ID,))])]

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        return calls.pop(0) if kwargs.get("task_name") == "answer_claim_binding" else CANDIDATE

    service, repository = _service(tmp_path, chat_fn)
    prepared = service.start_turn(_command(rows=[_row()]))
    service.generate(prepared)
    forged_rag = {
        "answer_validation_audit": {
            "schema_version": "answer-validation-audit-v1",
            "candidate_answer_sha256": "f" * 64,
            "learner_answer_sha256": "0" * 64,
            "phases": {
                "answer_claim_binding": {
                    "attempted": True,
                    "model_calls": 999,
                    "attempts": 999,
                    "outcome": "made up outcome",
                    "error_type": "made up error with spaces",
                },
                "answer_generation": {
                    "attempted": True,
                    "model_calls": 999,
                    "attempts": 999,
                    "outcome": "completed",
                    "error_type": "",
                },
            },
        }
    }
    repository.update_chat_turn(
        prepared.turn.id,
        assistant_message=CANDIDATE,
        status="completed",
        route_snapshot=prepared.route,
        rag_snapshot=forged_rag,
        operation_id="",
        expected_status="completed",
    )
    reloaded = _turn(repository, prepared.turn.id)
    audit = _audit(reloaded)
    assert audit["schema_version"] == "answer-validation-audit-v1"
    assert audit["learner_answer_sha256"] == sha256_text(CANDIDATE)
    phases = audit["phases"]
    assert "answer_claim_binding" not in phases
    generation = phases["answer_generation"]
    assert generation["model_calls"] == 999
    assert generation["error_type"] == ""


def test_generation_exception_leaves_no_committed_candidate(tmp_path) -> None:
    def chat_fn(*args: Any, **kwargs: Any) -> str:
        if kwargs.get("task_name") == "single_chat":
            raise RuntimeError("generation exploded")
        raise AssertionError("binder must not run without a candidate")

    service, repository = _service(tmp_path, chat_fn)
    prepared = service.start_turn(_command(rows=[_row()]))
    try:
        service.generate(prepared)
    except RuntimeError:
        pass
    else:
        raise AssertionError("generation exception must propagate")
    turn = _turn(repository, prepared.turn.id)
    assert turn.status == "failed"
    assert turn.assistant_message != CANDIDATE
    assert "answer_validation_audit" not in (turn.rag_snapshot or {})


def test_unknown_evidence_id_is_never_published_as_verified(tmp_path) -> None:
    def chat_fn(*args: Any, **kwargs: Any) -> str:
        if kwargs.get("task_name") == "answer_claim_binding":
            return _binding_payload(
                [_segment_entry("s1", support=("evidence_not_in_rows",))]
            )
        return ANSWER

    service, repository = _service(tmp_path, chat_fn)
    reply, turn = _run_turn(service, repository, _command(rows=[_row()]))
    assert reply.startswith(DRAFT_HEADING)
    assert ANSWER in reply
    audit = _audit(turn)
    assert audit["phases"]["answer_claim_binding"]["outcome"] == "rejected"
    assert _delivery(turn)["verified"] is False


def test_strong_factual_claim_without_eligible_binding_is_not_published_as_verified(
    tmp_path,
) -> None:
    def chat_fn(*args: Any, **kwargs: Any) -> str:
        if kwargs.get("task_name") == "answer_claim_binding":
            return _binding_payload(
                [_segment_entry("s1", support=())], segment_count=1
            )
        return ANSWER

    service, repository = _service(tmp_path, chat_fn)
    reply, turn = _run_turn(service, repository, _command(rows=[_row()]))
    # Every statement was withheld by the binder: no candidate text is
    # published, but the pages this turn read are still delivered.
    assert reply.startswith(NO_ANSWER_HEADING)
    assert ANSWER not in reply
    assert "official.example/release" in reply
    audit = _audit(turn)
    binding = audit["phases"]["answer_claim_binding"]
    assert binding["outcome"] == "rejected"
    assert binding["model_calls"] == 1
    claims = (turn.rag_snapshot or {}).get("answer_claim_snapshot")
    assert claims is not None and claims["status"] == "rejected"
    assert _delivery(turn)["outcome"] == "no_answer"


def _offline_policy_service(
    tmp_path, chat_fn: Callable[..., str],
) -> tuple[ExternalDataPolicyChatService, RuntimeRepository]:
    """One fresh, offline policy service per publication or audit scenario."""
    from src.pedagogy.evaluation import SemanticEvaluation
    from src.task_contract import (
        TaskAwarePedagogyEngine,
        TaskAwarePedagogyEvaluationService,
        route_request_with_task_contract,
    )

    class _FailingSemanticEvaluator:
        def evaluate(self, **kwargs: Any) -> SemanticEvaluation:
            raise AssertionError("semantic evaluation must not run in this test")

    def retrieve(_query: str, **kwargs: Any) -> Any:
        return _FakeRagResult()

    repository = RuntimeRepository(RuntimeDatabase(tmp_path / "runtime.db"))
    dependencies = ChatDependencies(
        route_request=route_request_with_task_contract,
        read_memory_bundle=lambda _mode: {},
        retrieve_local_knowledge=retrieve,
        resolve_web_tools=lambda *args, **kwargs: WebToolTrace(enabled=False),
        build_messages=lambda **kwargs: [
            {"role": "system", "content": kwargs.get("rag_context", "")},
            {"role": "user", "content": kwargs["user_input"]},
        ],
        pedagogy_engine=TaskAwarePedagogyEngine(),
        pedagogy_evaluation=TaskAwarePedagogyEvaluationService(
            _FailingSemanticEvaluator()
        ),
        build_role_prompt=lambda *_args, **_kwargs: "ROLE",
        chat=chat_fn,
        chat_max_tokens=lambda performance_mode: 1000,
    )
    service = ExternalDataPolicyChatService(repository, dependencies)
    return service, repository


def test_web_policy_denied_never_calls_the_binder(tmp_path) -> None:
    calls = {"binding": 0, "generation": 0}

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        if kwargs.get("task_name") == "answer_claim_binding":
            calls["binding"] += 1
            raise AssertionError("binder must not run when web is denied")
        calls["generation"] += 1
        return ANSWER

    service, repository = _offline_policy_service(tmp_path, chat_fn)
    base = _command(rows=[_row()], policy_service=True)
    assert isinstance(base, PolicyChatCommand)
    denied_kwargs = {**base.__dict__, "web_policy": "off", "web_consent": False}
    denied = PolicyChatCommand(**denied_kwargs)
    prepared = service.start_turn(denied)
    reply = service.generate(prepared)
    assert reply == ANSWER
    assert calls["binding"] == 0
    assert calls["generation"] == 1
    turn = _turn(repository, prepared.turn.id)
    assert (turn.rag_snapshot or {}).get("answer_validation_audit") is None
    policy = (turn.route_snapshot or {}).get("external_data_policy")
    recorded = [
        item
        for item in (policy or {}).get("external_calls", [])
        if isinstance(item, dict) and item.get("purpose") == "answer_claim_binding"
    ]
    assert recorded == []


def test_policy_service_production_path_publishes_passed_candidate(tmp_path) -> None:
    calls = [_binding_payload([_segment_entry("s1", support=(EVIDENCE_ID,))])]

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        return calls.pop(0) if kwargs.get("task_name") == "answer_claim_binding" else ANSWER

    service, repository = _offline_policy_service(tmp_path, chat_fn)
    reply, turn = _run_turn(
        service, repository, _command(rows=[_row()], policy_service=True)
    )
    assert reply == ANSWER
    audit = _audit(turn)
    assert audit["phases"]["answer_claim_binding"]["outcome"] == "passed"


def test_g16_audit_records_binding_outbound_on_passed_policy_turn(tmp_path) -> None:
    calls = [_binding_payload([_segment_entry("s1", support=(EVIDENCE_ID,))])]

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        return calls.pop(0) if kwargs.get("task_name") == "answer_claim_binding" else ANSWER

    service, repository = _offline_policy_service(tmp_path, chat_fn)
    reply, turn = _run_turn(
        service, repository, _command(rows=[_row()], policy_service=True)
    )
    assert reply == ANSWER
    policy = (turn.route_snapshot or {}).get("external_data_policy")
    assert isinstance(policy, dict)
    calls_recorded = [
        item
        for item in policy.get("external_calls", [])
        if isinstance(item, dict)
    ]
    purposes = [item.get("purpose") for item in calls_recorded]
    assert "answer_claim_binding" in purposes
    binding = next(
        item
        for item in calls_recorded
        if item.get("purpose") == "answer_claim_binding"
    )
    assert binding["status"] == "completed"
    assert binding["provider"]
    assert binding["data_categories"] == [
        "current_question",
        "candidate_answer",
        "web_results",
    ]
    assert binding["data_counts"]["candidate_answer"] == 1
    assert binding["data_counts"]["web_results"] == 1
    assert binding["attempts"] == 1


def test_g16_audit_records_rejected_binding_outcome(tmp_path) -> None:
    def chat_fn(*args: Any, **kwargs: Any) -> str:
        if kwargs.get("task_name") == "answer_claim_binding":
            return json.dumps({"refused": True, "segments": []})
        return ANSWER

    service, repository = _offline_policy_service(tmp_path, chat_fn)
    reply, turn = _run_turn(
        service, repository, _command(rows=[_row()], policy_service=True)
    )
    assert reply.startswith(DRAFT_HEADING)
    assert ANSWER in reply
    policy = (turn.route_snapshot or {}).get("external_data_policy")
    binding = next(
        item
        for item in (policy or {}).get("external_calls", [])
        if isinstance(item, dict) and item.get("purpose") == "answer_claim_binding"
    )
    assert binding["status"] == "rejected"
    assert "producer_refused" not in json.dumps(binding)


# --- BLOCK-only answer reasoning policy (anti-drift invariants) ---------------
#
# Gate=BLOCK is known before generation (no eligible evidence rows, or no
# attempt budget) and the release gate then replaces whatever the model wrote
# with RESEARCH_ANSWER_BLOCKED_COPY. Measured on real production prompts, the
# default answer call spends 1330-2083 hidden reasoning tokens (16-41s) for
# output that is discarded, so the blocked branch must not reason - while any
# other gate outcome must keep the production default.


def _generation_calls(seen: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [item for item in seen if item.get("task_name") == "single_chat"]


def test_block_without_evidence_rows_disables_answer_thinking(tmp_path) -> None:
    seen: list[dict[str, Any]] = []

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        seen.append(dict(kwargs))
        return "candidate text that the release gate will discard"

    service, repository = _service(tmp_path, chat_fn)
    reply, turn = _run_turn(service, repository, _command(rows=[]))

    # The gate no longer discards a generated draft without a trace.
    assert reply.startswith(DRAFT_HEADING)
    assert "candidate text that the release gate will discard" in reply
    assert turn.assistant_message == reply
    assert _audit(turn)["phases"]["answer_claim_binding"]["error_type"] == (
        "missing_evidence_brief"
    )
    generation = _generation_calls(seen)
    assert generation, "expected the blocked branch to still generate"
    assert generation[0].get("extra_body") == {"thinking": {"type": "disabled"}}


def test_block_without_attempt_budget_disables_answer_thinking(tmp_path) -> None:
    seen: list[dict[str, Any]] = []

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        seen.append(dict(kwargs))
        return ANSWER

    service, repository = _service(tmp_path, chat_fn)
    reply, turn = _run_turn(
        service, repository, _command(rows=[_row()], allowed_attempts=0)
    )

    assert reply.startswith(DRAFT_HEADING)
    assert ANSWER in reply
    generation = _generation_calls(seen)
    assert generation[0].get("extra_body") == {"thinking": {"type": "disabled"}}
    binding = _audit(turn)["phases"]["answer_claim_binding"]
    assert binding["outcome"] == "budget_exhausted"


def test_block_disables_thinking_on_the_streaming_surface(tmp_path) -> None:
    seen: list[dict[str, Any]] = []

    def stream_chat(*args: Any, **kwargs: Any) -> Any:
        seen.append(dict(kwargs))
        return iter(["part", " two"])

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        return ANSWER

    repository = RuntimeRepository(RuntimeDatabase(tmp_path / "runtime.db"))
    dependencies = ChatDependencies(
        load_runtime_modes=lambda: RuntimeModes(
            memory_mode="preview", performance_mode="standard"
        ),
        read_memory_bundle=lambda context_mode: {},
        build_role_prompt=lambda role, **kwargs: f"role:{role}",
        route_request=lambda **kwargs: {
            "role": "nahida",
            "mode": "普通",
            "model_profile": "flash",
            "reason": "test",
        },
        retrieve_local_knowledge=lambda *args, **kwargs: _FakeRagResult(),
        build_messages=lambda **kwargs: [
            {"role": "system", "content": kwargs["role_prompt"]},
            {"role": "user", "content": kwargs["user_input"]},
        ],
        chat=chat_fn,
        stream_chat=stream_chat,
        chat_max_tokens=lambda performance_mode: 1000,
        resolve_web_tools=lambda *args, **kwargs: WebToolTrace(enabled=False),
        pedagogy_evaluation=PedagogyEvaluationService(),
    )
    service = ChatService(repository, dependencies)
    prepared = service.start_turn(_command(rows=[]))
    list(service.stream(prepared))

    assert seen and seen[0].get("extra_body") == {"thinking": {"type": "disabled"}}


def test_substantive_answer_keeps_production_thinking_default(tmp_path) -> None:
    """Gate != BLOCK must never inherit the blocked-branch reasoning policy."""

    seen: list[dict[str, Any]] = []

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        seen.append(dict(kwargs))
        if kwargs.get("task_name") == "answer_claim_binding":
            return _binding_payload([_segment_entry("s1", support=(EVIDENCE_ID,))])
        return CANDIDATE

    service, repository = _service(tmp_path, chat_fn)
    reply, _turn = _run_turn(service, repository, _command(rows=[_row()]))

    assert reply == CANDIDATE
    generation = _generation_calls(seen)
    assert generation
    assert generation[0].get("extra_body") is None


@pytest.mark.parametrize("policy_service", [False, True])
def test_reserved_research_answer_keeps_thinking_without_a_retry(tmp_path, monkeypatch, policy_service):
    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    monkeypatch.setenv("RESEARCH_PUBLICATION_MODE", "simple")
    monkeypatch.delenv("RESEARCH_ANSWER_BOUNDED_POLICY", raising=False)
    sent = []

    def chat_fn(*args, **kwargs):
        sent.append(kwargs["task_name"])
        assert kwargs["extra_body"] == {"thinking": {"type": "enabled"}}
        kwargs["on_completion"]("stop")
        return CANDIDATE

    factory = _offline_policy_service if policy_service else _service
    service, repository = factory(tmp_path, chat_fn)
    prepared = service.start_turn(_command(rows=[_row()], policy_service=policy_service))
    prepared.rag["web_tools"]["stop_reason"] = "spend_reserve"
    assert service.generate(prepared) == CANDIDATE
    assert sent == ["single_chat"]
    turn = _turn(repository, prepared.turn.id)
    assert turn.assistant_message == CANDIDATE
    assert turn.route_snapshot["generation"]["finish_reason"] == "stop"


def test_bounded_policy_flag_applies_thinking_off_to_gate_pass_answers(
    tmp_path, monkeypatch
) -> None:
    """§40c diagnostic override: gate-pass answers run bounded thinking-off."""

    monkeypatch.setenv("RESEARCH_ANSWER_BOUNDED_POLICY", "on")
    seen: list[dict[str, Any]] = []

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        seen.append(dict(kwargs))
        if kwargs.get("task_name") == "answer_claim_binding":
            return _binding_payload([_segment_entry("s1", support=(EVIDENCE_ID,))])
        return CANDIDATE

    service, repository = _service(tmp_path, chat_fn)
    reply, _turn = _run_turn(service, repository, _command(rows=[_row()]))

    assert reply == CANDIDATE
    generation = _generation_calls(seen)
    assert generation
    assert generation[0].get("extra_body") == {"thinking": {"type": "disabled"}}
    binding = [
        call for call in seen if call.get("task_name") == "answer_claim_binding"
    ]
    assert binding
    assert binding[0].get("extra_body") == {"thinking": {"type": "disabled"}}


def test_consistency_gate_flags_evidence_denial_despite_valid_binding(
    tmp_path, monkeypatch
) -> None:
    """§40c: an answer that denies evidence must not publish over a supports ledger."""

    monkeypatch.setenv("RESEARCH_ANSWER_CONSISTENCY_GATE", "on")

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        if kwargs.get("task_name") == "answer_claim_binding":
            return _binding_payload([_segment_entry("s1", support=(EVIDENCE_ID,))])
        return "本轮没有任何证据可以支持该结论。"

    service, repository = _service(tmp_path, chat_fn)
    reply, turn = _run_turn(service, repository, _command(rows=[_row()]))

    assert reply.startswith(NO_ANSWER_HEADING)
    assert "本轮没有任何证据可以支持该结论。" not in reply
    assert "official.example/release" in reply
    audit = turn.rag_snapshot.get("answer_validation_audit") or {}
    binding_phase = (audit.get("phases") or {}).get("answer_claim_binding") or {}
    assert binding_phase.get("outcome") == "rejected"
    assert str(binding_phase.get("error_type") or "").startswith("consistency_failed")
    assert _delivery(turn)["outcome"] == "no_answer"


def test_consistency_gate_publishes_clean_answer(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("RESEARCH_ANSWER_CONSISTENCY_GATE", "on")

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        if kwargs.get("task_name") == "answer_claim_binding":
            return _binding_payload([_segment_entry("s1", support=(EVIDENCE_ID,))])
        return CANDIDATE

    service, repository = _service(tmp_path, chat_fn)
    reply, turn = _run_turn(service, repository, _command(rows=[_row()]))

    assert reply == CANDIDATE
    consistency = turn.rag_snapshot.get("answer_consistency") or {}
    assert consistency.get("ok") is True
    assert consistency.get("codes") == []


# --- P1-A: research turns whose inline tool loop read real pages -----------------
#
# A research turn normally receives its publication plan from a ResearchRun. The
# inline tool loop has no claim-engine brief, so it used to fall through to the
# blocked copy without ever calling the model, even after a successful read.
# These controls pin the corrected behaviour without loosening the gate.


def _read_backed_calls(
    url: str = "https://official.example/release",
) -> tuple[dict[str, Any], ...]:
    """The search that discovered the page plus the read of it.

    A read is evidence only when an earlier trusted search discovered the same
    URL, so the fixture must carry both calls exactly like a real tool loop.
    """

    return (
        {
            "name": "web_search",
            "arguments": {"query": "release notes"},
            "result": {
                "status": "ok",
                "providers_attempted": ["duckduckgo_html"],
                "results": [
                    {"title": "Official release notes", "url": url, "snippet": ""}
                ],
            },
        },
        {
            "name": "web_read",
            "arguments": {"url": url},
            "result": {
                "ok": True,
                "url": url,
                "title": "Official release notes",
                # The claim must be verifiable in the body: reading a page is
                # not support, so the fixture page has to state the fact.
                "content": (
                    "Release notes. 该版本已正式发布，并修复了已知问题。"
                    "v9.9.0 released 2026-10-30."
                ),
                "answer_eligible": True,
                "method": "article_http",
            },
        },
    )


def _research_route() -> dict[str, Any]:
    return {
        "role": "nahida",
        "mode": "普通",
        "model_profile": "flash",
        "reason": "test",
        "task_contract": {"task_intent": "research"},
    }


def _research_command() -> PolicyChatCommand:
    return PolicyChatCommand(
        user_input="这个版本什么时候发布的？",
        selected_role="nahida",
        task_intent="research",
    )


def _messages(args: Any, kwargs: Any) -> Any:
    """The binder passes its messages positionally; the answer path by name."""

    if args:
        return args[0]
    return kwargs.get("messages") or []


def _prompt_text(messages: Any) -> str:
    return "\n".join(str(message.get("content") or "") for message in messages)


def _support_id(messages: Any) -> str:
    """The first evidence id the binder was actually shown.

    Rows render as `[evidence_id] | claim=...`; anything else in brackets is
    prose from the question or the answer and must not be mistaken for an id.
    """

    found = re.findall(r"\[([^\]]+)\] \| claim=", _prompt_text(messages))
    return found[0] if found else ""


def test_policy_path_read_backed_research_turn_still_generates_an_answer(
    tmp_path,
) -> None:
    """The production preparation path must build the same plan.

    The external-data-policy pipeline is the one the app actually uses. When it
    skipped the tool-read plan, a turn that had successfully read a page still
    published the blocked copy without ever calling the model.
    """

    seen: dict[str, Any] = {"tasks": [], "binder_prompt": ""}

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        task = str(kwargs.get("task_name", ""))
        seen["tasks"].append(task)
        if task == "answer_claim_binding":
            messages = _messages(args, kwargs)
            seen["binder_prompt"] = _prompt_text(messages)
            return _binding_payload(
                [_segment_entry("s1", support=(_support_id(messages),))]
            )
        seen["writer"] = _prompt_text(_messages(args, kwargs))
        return CANDIDATE

    from src.pedagogy.evaluation import SemanticEvaluation
    from src.task_contract import (
        TaskAwarePedagogyEngine,
        TaskAwarePedagogyEvaluationService,
    )

    class _FailingSemanticEvaluator:
        def evaluate(self, **kwargs: Any) -> SemanticEvaluation:
            raise AssertionError("semantic evaluation must not run in this test")

    repository = RuntimeRepository(RuntimeDatabase(tmp_path / "runtime.db"))
    dependencies = ChatDependencies(
        route_request=lambda **kwargs: _research_route(),
        read_memory_bundle=lambda _mode: {},
        retrieve_local_knowledge=lambda *_args, **_kwargs: _FakeRagResult(),
        resolve_web_tools=lambda *args, **kwargs: WebToolTrace(
            calls=_read_backed_calls(),
            synthesis_review={"draft": "x" * 35000 + "UNVERIFIED_TAIL"},
        ),
        build_messages=lambda **kwargs: [
            {"role": "system", "content": kwargs.get("rag_context", "")},
            {"role": "user", "content": kwargs["user_input"]},
        ],
        pedagogy_engine=TaskAwarePedagogyEngine(),
        pedagogy_evaluation=TaskAwarePedagogyEvaluationService(
            _FailingSemanticEvaluator()
        ),
        build_role_prompt=lambda *_args, **_kwargs: "ROLE",
        chat=chat_fn,
        chat_max_tokens=lambda performance_mode: 1000,
    )
    service = ExternalDataPolicyChatService(repository, dependencies)
    command = PolicyChatCommand(
        user_input="这个版本什么时候发布的？",
        selected_role="nahida",
        task_intent="research",
        web_policy="auto",
        web_consent=True,
    )
    reply, turn = _run_turn(service, repository, command)

    assert seen["tasks"] == ["single_chat", "answer_claim_binding"]
    assert reply == CANDIDATE
    assert "https://official.example/release" in seen["binder_prompt"]
    audit = _audit(turn)
    assert "UNVERIFIED_TAIL" in seen["writer"]
    assert "UNVERIFIED_TAIL" not in seen["binder_prompt"]
    assert audit["phases"]["answer_generation"]["model_calls"] == 1
    assert audit["phases"]["answer_claim_binding"]["outcome"] == "passed"


def test_unverified_sentences_are_deleted_and_disclosed(tmp_path) -> None:
    """The correction loop removes unsupported statements instead of shipping them."""

    candidate = "请先核对官方发布说明。该版本已于上周正式发布。"
    seen = {"binder": ""}

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        if kwargs.get("task_name") == "answer_claim_binding":
            seen["binder"] = _prompt_text(_messages(args, kwargs))
            return json.dumps(
                {
                    "refused": False,
                    "segments": [
                        {"segment_ref": "s1", "kind": "instructional"},
                        {
                            "segment_ref": "s2",
                            "kind": "source_fact",
                            "status": "asserted",
                            "research_claim_id": "inline_tool_read",
                            "evidence_support": [],
                            "support_claims": [],
                        },
                    ],
                },
                ensure_ascii=False,
            )
        return candidate

    service, repository = _service(
        tmp_path,
        chat_fn,
        web_tools=WebToolTrace(calls=_read_backed_calls()),
        route=_research_route(),
    )
    reply, turn = _run_turn(service, repository, _research_command())

    assert "请先核对官方发布说明。" in reply
    assert "该版本已于上周正式发布。" not in reply
    assert "1 处表述因缺少可核实依据未发布" in reply
    assert seen["binder"]
    audit = _audit(turn)
    assert audit["phases"]["answer_claim_binding"]["outcome"] == "passed"
    assert (turn.rag_snapshot or {}).get("answer_withheld_claims")


def test_a_read_backed_research_turn_generates_and_validates_an_answer(tmp_path) -> None:
    seen: dict[str, Any] = {"tasks": [], "binder_prompt": ""}

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        task = str(kwargs.get("task_name", ""))
        seen["tasks"].append(task)
        if task == "answer_claim_binding":
            messages = _messages(args, kwargs)
            seen["binder_prompt"] = _prompt_text(messages)
            return _binding_payload(
                [_segment_entry("s1", support=(_support_id(messages),))]
            )
        return CANDIDATE

    service, repository = _service(
        tmp_path,
        chat_fn,
        web_tools=WebToolTrace(calls=_read_backed_calls()),
        route=_research_route(),
    )
    reply, turn = _run_turn(service, repository, _research_command())

    assert seen["tasks"] == ["single_chat", "answer_claim_binding"]
    assert reply == CANDIDATE
    audit = _audit(turn)
    assert audit["phases"]["answer_generation"]["model_calls"] == 1
    assert audit["phases"]["answer_claim_binding"]["outcome"] == "passed"
    # The rows offered to the binder are the pages the turn actually read.
    assert "https://official.example/release" in seen["binder_prompt"]


def test_a_read_backed_research_turn_publishes_a_labelled_draft(
    tmp_path,
) -> None:
    def chat_fn(*args: Any, **kwargs: Any) -> str:
        if kwargs.get("task_name") == "answer_claim_binding":
            return json.dumps({"refused": True, "segments": []})
        return CANDIDATE

    service, repository = _service(
        tmp_path,
        chat_fn,
        web_tools=WebToolTrace(calls=_read_backed_calls()),
        route=_research_route(),
    )
    reply, turn = _run_turn(service, repository, _research_command())

    assert reply.startswith(DRAFT_HEADING)
    assert CANDIDATE in reply
    assert "https://official.example/release" in reply
    assert turn.assistant_message == reply
    audit = _audit(turn)
    assert audit["candidate_answer_sha256"] == sha256_text(CANDIDATE)
    assert audit["phases"]["answer_claim_binding"]["outcome"] == "rejected"
    assert _delivery(turn)["verified"] is False


def test_a_research_turn_without_readable_pages_blocks_without_a_model_call(
    tmp_path,
) -> None:
    calls: list[str] = []

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        calls.append(str(kwargs.get("task_name", "")))
        return CANDIDATE

    service, repository = _service(
        tmp_path,
        chat_fn,
        web_tools=WebToolTrace(calls=()),
        route=_research_route(),
    )
    reply, turn = _run_turn(service, repository, _research_command())

    assert calls == []
    assert reply == ABSTENTION
    assert (turn.rag_snapshot or {}).get("answer_validation_audit") is None


def test_a_supplied_run_plan_is_not_replaced_by_tool_rows(tmp_path) -> None:
    seen = {"binder_prompt": ""}

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        if kwargs.get("task_name") == "answer_claim_binding":
            seen["binder_prompt"] = _prompt_text(_messages(args, kwargs))
            return _binding_payload([_segment_entry("s1", support=(EVIDENCE_ID,))])
        return CANDIDATE

    service, repository = _service(
        tmp_path,
        chat_fn,
        web_tools=WebToolTrace(calls=_read_backed_calls("https://tool.example/other")),
        route=_research_route(),
    )
    reply, turn = _run_turn(service, repository, _command(rows=[_row()]))

    assert reply == CANDIDATE
    assert "https://official.example/release" in seen["binder_prompt"]
    assert "https://tool.example/other" not in seen["binder_prompt"]
    assert _audit(turn)["phases"]["answer_claim_binding"]["outcome"] == "passed"


def test_a_non_research_turn_still_answers_without_the_publication_gate(
    tmp_path,
) -> None:
    tasks: list[str] = []

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        tasks.append(str(kwargs.get("task_name", "")))
        return CANDIDATE

    service, repository = _service(
        tmp_path,
        chat_fn,
        web_tools=WebToolTrace(calls=_read_backed_calls()),
        route={
            "role": "nahida",
            "mode": "普通",
            "model_profile": "flash",
            "reason": "test",
            "task_contract": {"task_intent": "quick_answer"},
        },
    )
    reply, turn = _run_turn(
        service, repository, ChatCommand(user_input="这个版本什么时候发布的？")
    )

    assert tasks == ["single_chat"]
    assert reply == CANDIDATE
    assert (turn.rag_snapshot or {}).get("answer_validation_audit") is None


def test_reading_a_page_never_labels_it_as_strong_support(tmp_path) -> None:
    """Read eligibility is not support eligibility."""

    from src.application.chat_service import _tool_read_validation_plan

    plan = _tool_read_validation_plan(
        WebToolTrace(calls=_read_backed_calls()), "这个版本什么时候发布的？"
    )

    assert plan is not None
    row = plan["evidence_rows"][0]
    assert row["relation"] != "supports"
    assert row["strength"] == ""
    # The full body is what the server verifies against, not a 300-char head.
    assert "v9.9.0" in row["grounding_text"]
    assert row["anchored_spans"]


def test_a_page_that_does_not_contain_the_claim_cannot_authorize_it(tmp_path) -> None:
    """B01 control: a dictionary page must not authorize a game-build answer."""

    dictionary = (
        "千（汉语汉字）_百度百科：千，数目，十百为千。古文千作人。"
        "相关条目：万、百。"
    )
    claim = "刃在黄泉队里应该使用莳者四件套，主堆暴击率。"
    seen = {"binder_prompt": ""}

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        if kwargs.get("task_name") == "answer_claim_binding":
            messages = _messages(args, kwargs)
            seen["binder_prompt"] = _prompt_text(messages)
            return _binding_payload(
                [_segment_entry("s1", support=(_support_id(messages),))]
            )
        return claim

    calls = list(_read_backed_calls("https://baike.example/千"))
    calls[1] = {
        **calls[1],
        "result": {**calls[1]["result"], "content": dictionary},
    }
    service, repository = _service(
        tmp_path,
        chat_fn,
        web_tools=WebToolTrace(calls=tuple(calls)),
        route=_research_route(),
    )
    reply, turn = _run_turn(service, repository, _research_command())

    assert seen["binder_prompt"] != ""
    assert reply.startswith(DRAFT_HEADING)
    assert claim in reply
    audit = _audit(turn)
    assert audit["phases"]["answer_claim_binding"]["outcome"] == "rejected"
    assert audit["phases"]["answer_claim_binding"]["error_type"] == (
        "ineligible_evidence_support"
    )
    assert not (turn.rag_snapshot or {}).get("research_evidence_refs")


def test_claim_grounding_requires_the_claim_not_just_the_topic() -> None:
    from src.application.answer_claim_binder import claim_grounded_in_text

    node_page = (
        "Node.js 当前 LTS 是 24.11.0，代号 Krypton，支持到 2028 年 4 月。"
        "上一个 LTS 是 22.x。"
    )
    # A whole, literal source statement can be bound even when it occurs
    # beyond the document heading. Rephrasings require claim-level evidence.
    assert claim_grounded_in_text(
        "Node.js 当前 LTS 是 24.11.0，代号 Krypton，支持到 2028 年 4 月。",
        node_page,
    )
    assert not claim_grounded_in_text(
        "Node.js 当前 LTS 是 24.11.0，代号 Krypton", node_page
    )
    # A different patch version is not in the page.
    assert not claim_grounded_in_text("Node.js 当前 LTS 是 24.11.1", node_page)
    # Sharing only the topic word is not support.
    dictionary = "千，数目，十百为千。万、百、千。"
    assert not claim_grounded_in_text("刃在黄泉队里应该使用莳者四件套", dictionary)


def test_a_contradictory_page_never_authorizes_the_claim() -> None:
    """Review reproductions: shared words are not the same assertion."""

    from src.application.answer_claim_binder import claim_grounded_in_text

    # The page says the opposite of the claim.
    assert not claim_grounded_in_text(
        "Node.js 24.11.0 支持 Windows 7", "Node.js 24.11.0 不支持 Windows 7。"
    )
    assert not claim_grounded_in_text(
        "Python 3.14 已发布", "Python 3.14 尚未发布。"
    )
    assert not claim_grounded_in_text(
        "FastAPI 0.120.0 没有安全漏洞", "FastAPI 0.120.0 存在严重安全漏洞。"
    )
    # A literal source statement still passes after punctuation normalization,
    # but semantic equivalence is NOT guessed by polarity/keyword heuristics.
    assert claim_grounded_in_text(
        "Node.js 24.11.0 不支持 Windows 7", "Node.js 24.11.0 不支持 Windows 7。"
    )
    assert not claim_grounded_in_text("Python 3.14 未发布", "Python 3.14 尚未发布。")
    assert claim_grounded_in_text("Python 3.14 尚未发布", "Python 3.14 尚未发布。")


def test_same_polarity_contradictions_are_not_literal_support() -> None:
    """P1: lexical overlap and equal negation cannot prove a fact."""
    from src.application.answer_claim_binder import claim_grounded_in_text

    contradictions = (
        ("2026年10月，A公司收购了B公司", "2026年10月，B公司收购了A公司。"),
        ("2026年第一季度营业收入增长20%", "2026年第一季度营业收入下降20%。"),
        ("Node.js 24.11.0 支持 Windows 7", "Node.js 24.11.0 禁止在 Windows 7 上运行。"),
        ("2026年10月31日会议已通过", "2026年10月31日会议被否决。"),
    )
    for claim, page in contradictions:
        assert not claim_grounded_in_text(claim, page), (claim, page)

    # Quoted assertions embedded in a longer negating sentence are not accepted.
    assert not claim_grounded_in_text(
        "2026年10月，A公司收购了B公司",
        "错误消息声称2026年10月，A公司收购了B公司，事实上并非如此。",
    )


@pytest.mark.parametrize(
    ("page", "claim", "url", "check_outcome"),
    [
        pytest.param("2026年10月，B公司收购了A公司。", "2026年10月，A公司收购了B公司。",
                     "https://example.org/acquisition", False, id="reversed-acquisition"),
        pytest.param("Node.js 24.11.0 不支持 Windows 7，官方已在发布说明中说明。",
                     "Node.js 24.11.0 支持 Windows 7。",
                     "https://nodejs.example/release", True, id="contradictory-support"),
    ],
)
def test_refuting_page_blocks_publication(tmp_path, page, claim, url, check_outcome) -> None:
    """An authentic evidence ID cannot authorize a reversed or negated claim."""

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        if kwargs.get("task_name") == "answer_claim_binding":
            messages = _messages(args, kwargs)
            return _binding_payload(
                [_segment_entry("s1", support=(_support_id(messages),))]
            )
        return claim

    calls = list(_read_backed_calls(url))
    calls[1] = {**calls[1], "result": {**calls[1]["result"], "content": page}}
    service, repository = _service(
        tmp_path, chat_fn, web_tools=WebToolTrace(calls=tuple(calls)),
        route=_research_route(),
    )
    reply, turn = _run_turn(service, repository, _research_command())
    assert reply.startswith(DRAFT_HEADING)
    assert claim in reply
    binding = _audit(turn)["phases"]["answer_claim_binding"]
    if check_outcome:
        assert binding["outcome"] == "rejected"
    assert binding["error_type"] == "ineligible_evidence_support"
    assert not (turn.rag_snapshot or {}).get("research_evidence_refs")


def test_unexpected_gate_exception_publishes_a_labelled_draft(
    tmp_path, monkeypatch
) -> None:
    def chat_fn(*args: Any, **kwargs: Any) -> str:
        return ANSWER

    service, repository = _service(tmp_path, chat_fn)

    def explode(_self: Any, _prepared: Any, _candidate: str) -> Any:
        raise RuntimeError("gate exploded")

    monkeypatch.setattr(ChatService, "_gate_research_answer", explode)
    reply, turn = _run_turn(service, repository, _command(rows=[_row()]))

    assert reply.startswith(DRAFT_HEADING)
    assert ANSWER in reply
    assert "gate exploded" not in reply
    assert turn.status == "completed"
    assert (turn.rag_snapshot or {})["research_gate_error"] == "RuntimeError"
    binding = _audit(turn)["phases"]["answer_claim_binding"]
    assert binding["outcome"] == "rejected"
    assert binding["error_type"] == "gate_exception"


def test_output_limit_marks_a_published_answer_incomplete(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.delenv("RESEARCH_PUBLICATION_MODE", raising=False)

    def chat_fn(*args: Any, **kwargs: Any) -> str:
        if kwargs.get("task_name") == "single_chat":
            callback = kwargs.get("on_completion")
            if callback is not None:
                callback("length")
        return CANDIDATE

    service, repository = _service(tmp_path, chat_fn)
    reply, turn = _run_turn(service, repository, _command(rows=[_row()]))

    assert CANDIDATE in reply
    assert "达到输出上限" in reply
    delivery = _delivery(turn)
    assert delivery["outcome"] == "partial"
    assert delivery["reason_class"] == "truncation"
    assert delivery["generation_status"] == "output_limit"

@pytest.mark.parametrize("index", [9, 27])
def test_late_admitted_citation_survives_in_normal_chat(tmp_path, monkeypatch, index):
    monkeypatch.delenv("RESEARCH_PUBLICATION_MODE", raising=False)
    calls = tuple(call for i in range(1, index + 1)
                  for call in _read_backed_calls(f"https://docs.example/item/{i}"))
    denied = _read_backed_calls("https://denied.example/private")
    denied[-1]["cross_task"] = True
    answer = f"发布说明见[原文](https://docs.example/item/{index})。"
    prompts = []

    def chat_fn(*args, **kwargs):
        prompts.append(_prompt_text(_messages(args, kwargs)))
        return answer

    service, repository = _service(
        tmp_path, chat_fn, web_tools=WebToolTrace(calls=calls + denied), route=_research_route(),
    )
    reply, _ = _run_turn(service, repository, _research_command())
    assert reply == answer
    assert len(prompts) == 1
    scope = prompts[0].split("引用范围：", 1)[1]
    assert f"https://docs.example/item/{index}" in scope
    from src.application.chat_research_publication import _tool_read_validation_plan

    plan = _tool_read_validation_plan(WebToolTrace(calls=calls + denied), "发布")
    assert plan and len(plan["evidence_rows"]) == index
    assert all("denied.example" not in row["url"] for row in plan["evidence_rows"])
    assert "逐项" in scope and "区间" in scope and "无条件" in scope


def test_strict_verification_finds_last_sentence_of_late_page(tmp_path):
    calls = tuple(call for i in range(1, 28)
                  for call in _read_backed_calls(f"https://docs.example/notes/{i}"))
    fact = "精确采样窗口为十七毫秒，前提是连续采样。"
    calls[-1]["result"]["content"] = "普通背景说明。" * 2400 + fact
    seen = []

    def chat_fn(*args, **kwargs):
        if kwargs.get("task_name") == "answer_claim_binding":
            seen.append(_prompt_text(_messages(args, kwargs)))
            return _binding_payload([_segment_entry("s1", support=("tool_read_27",))])
        return fact

    service, repository = _service(
        tmp_path, chat_fn, web_tools=WebToolTrace(calls=calls), route=_research_route(),
    )
    reply, _ = _run_turn(service, repository, _research_command())
    assert len(seen) == 1 and "[tool_read_27]" in seen[0] and fact in seen[0]
    assert "普通背景说明。" * 100 not in seen[0]
    assert reply == fact

def test_resume_after_eight_fresh_reads_only_includes_admitted_history():
    from src.application.chat_research_publication import _tool_read_validation_plan

    fresh = tuple(call for i in range(8) for call in _read_backed_calls(f"https://news.example/{i}"))
    history = tuple({**call, "resumed": True} for path in ("admitted", "unselected", "unrelated")
                    for call in _read_backed_calls(f"https://history.example/{path}"))
    history[-1]["cross_task"] = True
    trace = WebToolTrace(
        calls=fresh, resume_calls=history, evidence_calls=(history[1], history[-1]),
    )
    plan = _tool_read_validation_plan(trace, "发布")
    assert plan
    urls = [row["url"] for row in plan["evidence_rows"]]
    assert urls == [f"https://news.example/{i}" for i in range(8)] + ["https://history.example/admitted"]

@pytest.mark.parametrize(("statement", "source"), [
    ("队列长度必须 >= 50。", "队列长度必须 <= 50。"),
    ("温度为 20 度。", "温度为 -20 度。"),
    ("阈值是 15。", "阈值是 1.5。"),
    ("区间为 [2, 5]。", "区间为 [2, 5)。"),
    ("增幅为 50。", "增幅为 50%。"),
])
def test_literal_support_preserves_quantitative_conditions(statement, source):
    from src.application.answer_claim_binder import claim_grounded_in_text

    assert not claim_grounded_in_text(statement, source)
    assert claim_grounded_in_text(source.rstrip("。"), source)
