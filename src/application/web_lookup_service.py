"""Application service for durable, resumable general-web research."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import logging
import sqlite3
from threading import Event, Thread
import time
from typing import Any, Protocol, Sequence

from src.domain.runtime_entities import WebLookupRun, new_id
from src.application.web_lookup_evidence import (
    _INHERITED_ITEM_FIELDS as _INHERITED_ITEM_FIELDS,
    _INHERITED_ASSESSMENT_FIELDS as _INHERITED_ASSESSMENT_FIELDS,
    _FOLLOW_UP_STOPWORDS as _FOLLOW_UP_STOPWORDS,
    _canonical_source_url,
    _follow_up_tokens,
    _safe_inherited_source,
    _bounded_inherited_notes,
    ResearchReadBudget,
    _source_url,
    _read_excerpt as _read_excerpt,
)
from src.repositories.web_lookup_repository import OPERATION_TIMEOUT_SECONDS, WebLookupRepository
from src.web.research_contract import (
    ResearchOperationConflict,
    build_research_context,
)
from src.web.research_gateway import ResearchWebGateway
from src.web.tool_evidence import (
    diagnostic_tool_calls,
    evidence_tool_calls,
    exploration_read_records,
    tool_evidence_items,
    trusted_tool_calls,
    tool_call_errors,
    tool_source_items,
)
from src.web.research_recovery import recovery_summary
from src.web.research.candidate_funnel import candidate_funnel


HEARTBEAT_SECONDS = OPERATION_TIMEOUT_SECONDS / 4


class WebLookupGateway(Protocol):
    def search(self, query: str, *, max_items: int = 10) -> list[dict[str, Any]]: ...

    def read(self, url: str, *, max_chars: int = 6000) -> dict[str, Any]: ...

    def warnings(self) -> list[dict[str, str]]: ...


class ResearchCancelled(RuntimeError):
    pass


class WebLookupService:
    def __init__(
        self,
        repository: WebLookupRepository,
        gateway: WebLookupGateway | None = None,
        compute_registry: Any = None,
    ):
        self.repository = repository
        self.gateway = gateway or ResearchWebGateway()
        # Slice B: compute tools reuse the shared tool registry; built lazily so
        # a service without computation never pays for it.
        self._compute_registry = compute_registry

    @property
    def compute_registry(self) -> Any:
        if self._compute_registry is None:
            from src.tools.registry import create_default_tool_registry

            self._compute_registry = create_default_tool_registry()
        return self._compute_registry

    def create(
        self,
        query: str,
        *,
        max_items: int = 8,
        owner_thread_id: str | None = None,
        owner_turn_id: str | None = None,
        run_kind: str = "standalone",
        research_mode: str = "standard",
        parent_run_id: str | None = None,
        create_request_id: str | None = None,
        suggestion_status: str = "not_checked",
        reader_capabilities: list[str] | None = None,
        reader_session_id: str | None = None,
        reader_setup_url: str | None = None,
        attachment_material: list[dict[str, Any]] | None = None,
        accept_supplements: bool = False,
    ) -> WebLookupRun:
        normalized = query.strip()
        if not normalized:
            raise ValueError("Web lookup query is required")
        if parent_run_id:
            return self.create_follow_up(
                normalized,
                max_items=max_items,
                owner_thread_id=owner_thread_id,
                owner_turn_id=owner_turn_id,
                parent_run_id=parent_run_id,
                create_request_id=create_request_id,
                suggestion_status=suggestion_status,
            )
        context = build_research_context(normalized).to_dict()
        # Message-level attachment material: user-provided task material only.
        # It never becomes web evidence and never enters the source block.
        if attachment_material:
            from src.context_material import select_material
            from src.application.session_attachment_service import MAX_FILES_PER_THREAD

            # Keep the previous aggregate persistence budget, shared by all
            # selected files. Live model input is planned separately.
            excerpts = select_material(
                attachment_material[:MAX_FILES_PER_THREAD],
                question=normalized, total=16_000, per_file=4_000,
            )
            context["attachments"] = [
                {
                    "attachment_id": str(item.get("attachment_id", "")),
                    "filename": str(item.get("filename", "")),
                    "content_hash": str(item.get("content_hash", "")),
                    "text": item["text"],
                    "truncated": item["truncated"],
                }
                for item in excerpts
            ]
        context.update(
            {
                "source_truth_version": 2,
                "candidate_items": [],
                "read_summary": {
                    "attempted": 0,
                    "successful": 0,
                    "failed": 0,
                    "skipped": 0,
                    "used_chars": 0,
                    "budget": ResearchReadBudget.from_env().to_dict(),
                },
                "run_attempt": 0,
                "run_kind": run_kind,
                "follow_up_suggestion": suggestion_status,
            }
        )
        if research_mode not in {"standard", "deep"}:
            raise ValueError(f"Unsupported research_mode: {research_mode}")
        context["research_mode"] = research_mode
        if accept_supplements and run_kind == "autonomous_research" and research_mode == "deep":
            context["autonomous_supplements"] = True
        # Research opening ("研究开场"): project the *lookup query plan* into a
        # short, honest direction and persist it with the run so the everyday
        # Lookup path actually shows an opening.  Deterministic, no model call,
        # display-only; a failure keeps the pending seed and never blocks
        # research.  See src/web/research/research_approach.py.
        from src.web.research.research_approach import (
            seed_approach,
            summarize_lookup_query,
        )

        try:
            context["approach"] = summarize_lookup_query(
                query=normalized,
                canonical_query=context.get("canonical_query", ""),
                query_variants=context.get("query_variants") or (),
                entity_aliases=context.get("entity_aliases") or (),
                freshness_requested=bool(context.get("freshness_requested")),
                mode=research_mode,
                turn_id=owner_turn_id or "",
            )
        except Exception:
            context["approach"] = seed_approach(
                mode=research_mode, turn_id=owner_turn_id or ""
            )
        if research_mode == "deep":
            context["deep"] = {
                "plan": [],
                "round_index": 0,
                "notes": [],
                "memo": "",
                "steering": [],
                "steps": [],
            }
        if owner_thread_id or owner_turn_id:
            context["owner"] = {
                "thread_id": owner_thread_id or "",
                "turn_id": owner_turn_id or "",
            }
        run = WebLookupRun(
            query=normalized,
            stage="planned",
            status="pending",
            research_context=context,
            max_items=max(1, min(int(max_items), 20)),
            owner_thread_id=owner_thread_id or None,
            create_request_id=create_request_id or None,
        )
        return self.repository.create(run)

    def follow_up_candidate(self, *, thread_id: str, query: str) -> dict[str, Any]:
        normalized_thread = thread_id.strip()
        normalized_query = query.strip()
        if not normalized_thread or not normalized_query:
            raise ValueError("Thread ID and follow-up query are required")
        if self.repository.thread_status(normalized_thread) != "active":
            raise ValueError(f"Chat thread is not active: {normalized_thread}")
        query_tokens = _follow_up_tokens(normalized_query)
        if not query_tokens:
            return {"available": False, "reason": "no_relevance_tokens"}
        for run in self.repository.list_by_owner_thread(normalized_thread, limit=50):
            overlap = sorted(query_tokens & _follow_up_tokens(run.query))
            if not overlap:
                continue
            if run.status in {"pending", "running"}:
                return {
                    "available": False,
                    "reason": "active_parent_requires_steering",
                    "parent_run_id": run.id,
                    "parent_query": run.query,
                    "parent_status": run.status,
                    "source_count": len(run.selected_sources),
                    "overlap_tokens": overlap[:12],
                    "steering_required": True,
                }
            if run.status not in {"completed", "partial", "failed", "cancelled"}:
                continue
            if int(run.lineage_summary.get("child_count") or 0) >= 20:
                continue
            deep = run.research_context.get("deep")
            notes = deep.get("notes") if isinstance(deep, dict) else []
            if not run.selected_sources and not (isinstance(notes, list) and notes):
                continue
            inherited_notes = _bounded_inherited_notes(run)
            return {
                "available": True,
                "reason": "deterministic_query_overlap",
                "parent_run_id": run.id,
                "parent_query": run.query,
                "parent_status": run.status,
                "source_count": len(run.selected_sources),
                "note_count": len(inherited_notes),
                "overlap_tokens": overlap[:12],
                "requires_explicit_confirmation": run.status in {"failed", "cancelled"},
            }
        return {"available": False, "reason": "no_related_terminal_run"}

    def create_follow_up(
        self,
        query: str,
        *,
        max_items: int,
        owner_thread_id: str | None,
        owner_turn_id: str | None,
        parent_run_id: str,
        create_request_id: str | None,
        suggestion_status: str = "accepted",
    ) -> WebLookupRun:
        thread_id = str(owner_thread_id or "").strip()
        request_id = str(create_request_id or "").strip()
        if not thread_id or not request_id:
            raise ValueError(
                "Follow-up child requires owner_thread_id and create_request_id"
            )
        parent = self.get(parent_run_id)
        if (
            parent.status in {"failed", "cancelled"}
            and suggestion_status != "accepted"
        ):
            raise ValueError(
                "Failed or cancelled research parent requires explicit confirmation"
            )
        safe_sources = [
            safe
            for record in parent.selected_sources[:20]
            if (safe := _safe_inherited_source(record)) is not None
        ]
        notes = _bounded_inherited_notes(parent)
        notes_by_url = {
            _canonical_source_url(note["url"]): note for note in notes
        }
        for source in safe_sources:
            note = notes_by_url.get(_canonical_source_url(_source_url(source)))
            if note is not None:
                source["inherited_note_seed"] = note
        context = build_research_context(query).to_dict()
        context.update(
            {
                "source_truth_version": 2,
                "candidate_items": [],
                "read_summary": {
                    "attempted": 0,
                    "successful": 0,
                    "failed": 0,
                    "skipped": 0,
                    "used_chars": 0,
                    "budget": ResearchReadBudget.from_env().to_dict(),
                },
                "run_attempt": 0,
                "run_kind": "follow_up",
                "research_mode": "standard",
                "follow_up_suggestion": suggestion_status,
                "owner": {
                    "thread_id": thread_id,
                    "turn_id": owner_turn_id or "",
                },
                "lineage": {
                    "parent_run_id": parent.id,
                    "root_run_id": parent.root_run_id or parent.id,
                    "parent_query": parent.query,
                    "parent_status": parent.status,
                    "inherited_candidates": safe_sources,
                    "inherited_note_count": len(notes),
                    "evidence_counts": {
                        "inherited_candidate": len(safe_sources),
                        "revalidated": 0,
                        "new": 0,
                        "invalid_or_rejected": 0,
                    },
                },
            }
        )
        # Follow-up children project their **own** query plan into an opening
        # (never the parent's possibly-stale text) so the child run is
        # self-describing; failure keeps the pending seed.
        from src.web.research.research_approach import (
            seed_approach,
            summarize_lookup_query,
        )

        try:
            context["approach"] = summarize_lookup_query(
                query=query,
                canonical_query=context.get("canonical_query", ""),
                query_variants=context.get("query_variants") or (),
                entity_aliases=context.get("entity_aliases") or (),
                freshness_requested=bool(context.get("freshness_requested")),
                mode="standard",
                turn_id=owner_turn_id or "",
            )
        except Exception:
            context["approach"] = seed_approach(
                mode="standard", turn_id=owner_turn_id or ""
            )
        return self.repository.create_child(
            WebLookupRun(
                query=query,
                stage="planned",
                status="pending",
                research_context=context,
                max_items=max(1, min(int(max_items), 20)),
                owner_thread_id=thread_id,
                parent_run_id=parent.id,
                create_request_id=request_id,
            ),
            max_descendants=20,
        )

    def record_tool_trace(
        self,
        run_id: str,
        *,
        calls: list[dict[str, Any]],
        source_block: str,
        error: str = "",
        operation_id: str | None = None,
        final: bool = True,
        stop_reason: str = "",
        user_urls: Sequence[str] = (),
        require_discovery: bool = True,
        continuity: dict[str, Any] | None = None,
    ) -> WebLookupRun:
        explicit_operation = operation_id is not None
        operation_id = operation_id or new_id("web_tool")
        run = self.get(run_id)
        if run.status != "running" or run.active_operation_id != operation_id:
            if explicit_operation:
                if run.status != "cancelled":
                    raise ResearchOperationConflict("研究执行权已变更，本次结果已丢弃。")
                raise ResearchCancelled("Stale tool trace operation")
            run = self.repository.begin_operation(
                run_id,
                operation_id=operation_id,
                stage="searching",
            )
        display_calls = trusted_tool_calls(
            calls, user_urls=user_urls, require_discovery=require_discovery
        )
        evidence_calls = evidence_tool_calls(
            calls, user_urls=user_urls, require_discovery=require_discovery
        )
        provider_errors = tool_call_errors(calls)
        items = tool_source_items(
            display_calls,
            user_urls=user_urls,
            require_discovery=require_discovery,
        )
        evidence_items = tool_evidence_items(
            calls, user_urls=user_urls, require_discovery=require_discovery
        )
        read_urls = {
            _canonical_source_url(
                str(
                    (call.get("result") or {}).get("url")
                    or (call.get("arguments") or {}).get("url")
                    or ""
                )
            )
            for call in evidence_calls
            if call.get("name") == "web_read"
            and isinstance(call.get("result"), dict)
            and isinstance(call.get("arguments"), dict)
        }
        selected_sources = [
            {
                "item": item,
                "assessment": {
                    "url": item.get("url", ""),
                    "title": item.get("title", ""),
                    "worth_reading": True,
                    "selection_reason": (
                        "read_backed_tool_evidence"
                        if _canonical_source_url(str(item.get("url") or "")) in read_urls
                        else "structured_tool_evidence"
                    ),
                },
                "read_status": (
                    "read"
                    if _canonical_source_url(str(item.get("url") or "")) in read_urls
                    else "structured"
                ),
            }
            for item in evidence_items
        ]
        recovery = recovery_summary(calls)
        dispositions = (recovery or {}).get("candidate_dispositions", [])
        context = {
            **run.research_context,
            "source_truth_version": 2,
            "candidate_dispositions": dispositions,
            "candidate_funnel": candidate_funnel(calls, dispositions),
            "tool_trace": {
                "calls": display_calls,
                "evidence_calls": evidence_calls,
                "recovery": recovery,
                "evidence_status": (
                    "read_backed"
                    if evidence_calls
                    else "candidate_only" if display_calls else "empty"
                ),
                "diagnostic_calls": (
                    diagnostic_tool_calls(calls)
                    if len(display_calls) != len(calls)
                    else []
                ),
                # Successful reads that never became answer evidence. Bodies
                # used to live only in process memory; they are bounded here so
                # a reviewer can tell exploration from evidence.
                "exploration_reads": exploration_read_records(
                    calls,
                    user_urls=user_urls,
                    require_discovery=require_discovery,
                ),
                "provider_errors": provider_errors,
            },
            "run_attempt": int(run.research_context.get("run_attempt") or 0) + 1,
        }
        if continuity is not None:
            # Body-free progress state for a resume: task ledger and source /
            # read identities. The read bodies stay in `tool_trace.calls`.
            context["continuity"] = continuity
            if context.get("autonomous_supplements"):
                for entry in context["deep"]["steering"]:
                    delivery = continuity.get("supplement_rounds", {}).get(entry["id"])
                    if delivery:
                        entry["delivered_in_round"] = delivery["delivered"]
                        if delivery.get("executed"):
                            entry["executed_in_round"] = delivery["executed"]
        # New tool traces no longer create semantic episodes. Preserve stored history.
        context["semantic_episode_barrier"] = False
        attempts = [
            *run.query_attempts,
            {
                "query": run.query,
                "status": "provider_failed" if error else "completed",
                "kind": "chat_tool_loop",
                "run_attempt": context["run_attempt"],
            },
        ]
        provider_status = (
            "found"
            if evidence_calls
            else "candidates_only" if display_calls else "empty"
        )
        derived_stop = (
            "read_backed_tool_evidence_found"
            if evidence_calls
            else "search_candidates_only"
            if display_calls
            else "providers_returned_no_results"
            if calls
            else "no_tool_calls"
        )
        effective_stop = stop_reason or derived_stop

        def save_partial(reason: str) -> WebLookupRun:
            return self.repository.checkpoint(
                run_id,
                operation_id=operation_id,
                research_context=context,
                query_attempts=attempts,
                selected_sources=selected_sources,
                rejected_sources=[],
                items=items,
                warnings=provider_errors,
                provider_status=provider_status,
                stop_reason=reason,
            )

        if self.repository.cancel_requested(run_id, operation_id=operation_id):
            if calls:
                save_partial("user_cancelled")
            return self.repository.finish_cancel(
                run_id, operation_id=operation_id
            )
        if not final:
            return save_partial(effective_stop)
        if error or (provider_errors and not display_calls):
            failure = error or "; ".join(provider_errors)
            if calls:
                save_partial(stop_reason or "chat_tool_loop_failed")
            return self.repository.fail(
                run_id,
                failure,
                research_context=context,
                query_attempts=attempts,
                provider_status="provider_failed",
                stop_reason="chat_tool_loop_failed",
                operation_id=operation_id,
            )
        return self.repository.complete(
            run_id,
            items=items,
            source_block=source_block if evidence_calls else "",
            warnings=provider_errors,
            research_context=context,
            query_attempts=attempts,
            selected_sources=selected_sources,
            rejected_sources=[],
            provider_status=provider_status,
            stop_reason=effective_stop,
            operation_id=operation_id,
        )

    def record_deferred_read_request(
        self, run_id: str, *, operation_id: str, ticket: str, arguments: dict[str, Any],
    ) -> None:
        self.repository.record_deferred_read_request(
            run_id, operation_id=operation_id, ticket=ticket, arguments=arguments,
        )

    def record_deferred_read_disposition(
        self, run_id: str, *, operation_id: str, ticket: str, disposition: str,
    ) -> None:
        self.repository.record_deferred_read_disposition(
            run_id, operation_id=operation_id, ticket=ticket, disposition=disposition,
        )

    def record_deferred_read_completion(
        self, run_id: str, *, operation_id: str, ticket: str, call: dict[str, Any],
    ) -> None:
        """Durably retain usable bodies without marking them reviewed or selected."""
        result = call.get("result")
        if (
            call.get("name") != "web_read" or not isinstance(result, dict)
            or result.get("ok") is not True or not result.get("read_id")
            or result.get("read_usable") is not True
            or not result.get("content")
        ):
            return
        self.repository.record_deferred_read_completion(
            run_id, operation_id=operation_id, ticket=ticket, call=call,
        )

    def continue_writer_trace(self, checkpoint: WebLookupRun, writer_operation_id: str) -> str:
        operation_id = new_id("web_tool")
        self.repository.begin_operation(
            checkpoint.id, operation_id=operation_id, stage="searching",
            writer_checkpoint=checkpoint, writer_operation_id=writer_operation_id,
        )
        return operation_id

    def begin_tool_trace(self, run_id: str) -> str:
        operation_id = new_id("web_tool")
        self.repository.begin_operation(
            run_id,
            operation_id=operation_id,
            stage="searching",
        )
        return operation_id

    @contextmanager
    def keep_tool_trace_alive(
        self, run_id: str, operation_id: str, *, deadline: float,
    ) -> Iterator[None]:
        """Cover blocking reads and model waits, bounded by the existing run deadline."""
        stopped = Event()

        def renew() -> None:
            while not stopped.wait(HEARTBEAT_SECONDS):
                if time.monotonic() >= deadline:
                    return
                try:
                    if not self.repository.renew_operation(run_id, operation_id=operation_id):
                        return
                except sqlite3.OperationalError:
                    # Retry on the next tick. An expired lease cannot be resurrected.
                    logging.getLogger(__name__).warning("Research heartbeat failed for %s", run_id, exc_info=True)

        worker = Thread(target=renew, name="research-heartbeat", daemon=True)
        worker.start()
        try:
            yield
        finally:
            stopped.set()
            worker.join()

    def tool_trace_cancel_requested(self, run_id: str, operation_id: str) -> bool:
        return self.repository.cancel_requested(run_id, operation_id=operation_id)

    def finish_tool_trace_cancel(self, run_id: str, operation_id: str) -> WebLookupRun:
        return self.repository.finish_cancel(run_id, operation_id=operation_id)

    def cancel_owned_by_turn(
        self,
        turn_id: str,
        *,
        wait_seconds: float = 0.0,
    ) -> list[WebLookupRun]:
        normalized = turn_id.strip()
        if not normalized:
            raise ValueError("Owner turn ID is required")
        deadline = time.monotonic() + max(0.0, min(float(wait_seconds), 10.0))
        while True:
            active = [
                run
                for run in self.repository.list_by_owner_turn(normalized)
                if run.status in {"pending", "running", "failed", "partial"}
            ]
            if active:
                return [self.cancel(run.id) for run in active]
            if time.monotonic() >= deadline:
                return []
            time.sleep(0.05)

    def latest_owned_by_turn(
        self, turn_id: str, *, observed: tuple[str, int] | None = None,
    ) -> WebLookupRun | None:
        normalized = turn_id.strip()
        if not normalized:
            raise ValueError("Owner turn ID is required")
        runs = self.repository.list_by_owner_turn(normalized, limit=1, observed=observed)
        return runs[0] if runs else None

    def latest_owned_by_thread(self, thread_id: str) -> WebLookupRun | None:
        """Newest run for a thread.

        Lets the chat stream surface an opening during preparation (before the
        turn id is known to the client) instead of only after the research ends.
        """

        normalized = thread_id.strip()
        if not normalized:
            return None
        runs = self.repository.list_by_owner_thread(normalized, limit=1)
        return runs[0] if runs else None

    def lookup(self, query: str, *, max_items: int) -> WebLookupRun:
        """Retired: ordinary research runs on the autonomous engine now.

        Kept as an explicit failure for callers compiled against the old API
        (the frozen benchmark replay) instead of silently running a different
        pipeline.
        """

        raise ValueError(
            "旧普通研究执行器已退役：请通过聊天研究（自主引擎）发起研究。"
        )

    def steer(
        self,
        run_id: str,
        *,
        content: str,
        operation_id: str | None = None,
        request_id: str | None = None,
        attachment_refs: list[dict[str, Any]] | None = None,
        attachment_material: list[dict[str, Any]] | None = None,
    ) -> WebLookupRun:
        """G18 decision 12: inject a mid-run steering message.

        Text and attachments share one ``request_id`` so a retry is idempotent
        and the attachment can never arrive on an unrelated path.

        Older autonomous runs have no consumer for incoming requirements.
        """

        run = self.get(run_id)
        context = run.research_context if isinstance(run.research_context, dict) else {}
        if context.get("run_kind") == "autonomous_research" and not context.get("autonomous_supplements"):
            raise ValueError(
                "自主研究暂不支持研究中途转向：请先停止本次研究，"
                "再用“继续研究”提出新的要求。"
            )

        steered = self.repository.append_steering(
            run_id,
            operation_id=operation_id,
            content=content,
            request_id=request_id,
            attachment_refs=attachment_refs,
            attachment_material=attachment_material,
        )
        if steered is None:
            raise ValueError(
                f"WebLookupRun cannot be steered (not running): {run_id}"
            )
        return steered

    def cancel(self, run_id: str, *, operation_id: str | None = None) -> WebLookupRun:
        return self.repository.request_cancel(run_id, operation_id=operation_id)

    def get(self, run_id: str) -> WebLookupRun:
        run = self.repository.get(run_id)
        if run is None:
            raise ValueError(f"WebLookupRun not found: {run_id}")
        return run

    def list(self, *, limit: int = 20) -> list[WebLookupRun]:
        return self.repository.list(limit=limit)
