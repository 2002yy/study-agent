"""Application service for durable, resumable general-web research."""

from __future__ import annotations
from collections.abc import Callable

import inspect
import time
from typing import Any, Protocol, Sequence

from src.domain.runtime_entities import WebLookupRun, new_id, utc_now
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
    _is_read_ok,
    _bounded_read_result,
    _read_excerpt as _read_excerpt,
    _format_research_source_block,
    _dedupe,
)
from src.application.research_shadow_seam import observe_shadow, shadow_enabled
from src.application.shadow_telemetry_sink import shadow_telemetry
from src.repositories.web_lookup_repository import WebLookupRepository
from src.web.research_contract import (
    build_research_context,
    failed_attempt,
    successful_attempt,
)
from src.web.research_gateway import ResearchWebGateway
from src.web.source_assessment import assess_sources, evidence_confidence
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


class WebLookupGateway(Protocol):
    def search(self, query: str, *, max_items: int = 10) -> list[dict[str, Any]]: ...

    def read(self, url: str, *, max_chars: int = 6000) -> dict[str, Any]: ...

    def warnings(self) -> list[dict[str, str]]: ...


class ResearchCancelled(RuntimeError):
    pass


class _SearchGateway(Protocol):
    """The part of a research gateway this module calls directly."""

    def search(self, query: str, *, max_items: int) -> list[dict[str, Any]]: ...


def _accepts_keyword(function: Any, name: str) -> bool:
    """Whether a callable accepts one optional keyword.

    Legacy gateways and scripted test doubles keep their old signatures; only
    the ones that actually declare the parameter receive a deadline/timeout.
    """

    try:
        parameters = inspect.signature(function).parameters
    except (TypeError, ValueError):
        return False
    return name in parameters or any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in parameters.values()
    )


def _remaining_call_timeout(deadline: float, cap: float = 120.0) -> float:
    """A bounded timeout for one model call inside the Deep window."""

    return max(1.0, min(cap, deadline - time.monotonic()))


def _gateway_search(
    gateway: _SearchGateway, query: str, *, max_items: int
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Run one search and return its results together with its own trace.

    The trace has to travel with the call. Fetching it from the gateway
    afterwards is a second read of shared state: another run can search on the
    same gateway in between and its evidence would be persisted against this
    run's answer. Gateways that cannot describe a search report no trace rather
    than borrowing one.
    """

    reader = getattr(gateway, "search_with_trace", None)
    if callable(reader):
        results, trace = reader(query, max_items=max_items)
        return list(results), dict(trace) if isinstance(trace, dict) else {}
    return list(gateway.search(query, max_items=max_items)), {}


def _usable_read_count(records: list[dict[str, Any]]) -> int:
    """Sources whose body was read and whose topic actually matches the query.

    Read success alone is not usable content: a dictionary page or a navigation
    page reads fine and answers nothing. The assessor already classifies that in
    ``directness`` (``weak``/``unmatched``/``unknown`` mean the source shares no
    meaningful topic with the query), so this reuses its judgement instead of
    inventing a second relevance scorer.
    """

    usable = 0
    for record in records:
        if not isinstance(record, dict):
            continue
        raw_read = record.get("read")
        read = raw_read if isinstance(raw_read, dict) else {}
        if str(read.get("status") or "") != "read":
            continue
        raw_assessment = record.get("assessment")
        assessment = raw_assessment if isinstance(raw_assessment, dict) else {}
        if str(assessment.get("directness") or "") in {
            "",
            "weak",
            "unmatched",
            "unknown",
        }:
            continue
        usable += 1
    return usable


def _next_unused_variant(
    context: dict[str, Any], query_attempts: list[dict[str, Any]]
) -> str:
    """The first planned variant this run has not searched yet."""

    variants = [
        str(value)
        for value in context.get("query_variants", []) or []
        if str(value).strip()
    ]
    attempted = {
        str(attempt.get("query") or "")
        for attempt in query_attempts
        if isinstance(attempt, dict)
    }
    for variant in variants:
        if variant not in attempted:
            return variant
    return ""


def _ask_backup_query(
    planner: Callable[[str], str],
    query: str,
    query_attempts: list[dict[str, Any]],
    warnings: list[str],
) -> tuple[str, str]:
    """Ask the semantic planner for one different query; never re-search a used one."""

    attempted = {
        str(attempt.get("query") or "").strip().casefold()
        for attempt in query_attempts
        if isinstance(attempt, dict)
    }
    try:
        candidate = " ".join(str(planner(query) or "").split())
    except Exception as exc:  # noqa: BLE001 - planning is optional, not authoritative
        warnings.append(f"backup query planning failed: {type(exc).__name__}: {exc}")
        return "", ""
    if not candidate or len(candidate) > 400:
        return "", ""
    if candidate.casefold() in attempted:
        return "", ""
    return candidate, "backup_planner"


def _gateway_warning_text(items: list[dict[str, str]]) -> list[str]:
    result: list[str] = []
    for item in items:
        text = ": ".join(
            part
            for part in (
                str(item.get("source", "")).strip(),
                str(item.get("error_type", "")).strip(),
                str(item.get("message", "")).strip(),
            )
            if part
        )
        if text:
            result.append(text)
    return result


def _selected_items(selected_sources: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        dict(record["item"])
        for record in selected_sources
        if isinstance(record.get("item"), dict)
    ]


def _read_summary(
    selected_sources: list[dict[str, Any]],
    budget: ResearchReadBudget,
) -> dict[str, Any]:
    attempted = successful = failed = skipped = used_chars = 0
    for record in selected_sources:
        read = record.get("read")
        if not isinstance(read, dict):
            continue
        status = str(read.get("status") or "")
        if status == "read":
            attempted += 1
            successful += 1
        elif status == "failed":
            attempted += 1
            failed += 1
        elif status == "skipped":
            skipped += 1
        for key in ("content", "readme"):
            value = read.get(key)
            if isinstance(value, str):
                used_chars += len(value)
    return {
        "attempted": attempted,
        "successful": successful,
        "failed": failed,
        "skipped": skipped,
        "used_chars": used_chars,
        "budget": budget.to_dict(),
    }


def _resume_stage(run: WebLookupRun) -> str:
    context = run.research_context
    if run.status == "running" and run.stage in {
        "searching",
        "assessing",
        "reading",
        "synthesizing",
    }:
        return run.stage
    if run.selected_sources:
        needs_read = any(
            isinstance(record.get("assessment"), dict)
            and record["assessment"].get("worth_reading") is True
            and not (
                isinstance(record.get("read"), dict)
                and record["read"].get("status") == "read"
            )
            for record in run.selected_sources
        )
        return "reading" if needs_read else "synthesizing"
    candidate_items = context.get("candidate_items")
    if isinstance(candidate_items, list) and candidate_items:
        return "assessing"
    return "searching"


def stop_reason_from_payloads(attempts: list[dict[str, Any]]) -> str:
    if any(int(attempt.get("result_count") or 0) > 0 for attempt in attempts):
        return "direct_results_found"
    if attempts and all(
        attempt.get("status") == "provider_failed" for attempt in attempts
    ):
        return "providers_failed"
    return "providers_returned_no_results"


def _observe_lookup_shadow(query: str) -> None:
    """Best-effort, non-blocking, read-only B-Search shadow for the Lookup phase.

    Submitted, never awaited, and its result cannot be read by the research below.
    Flag OFF makes this a no-op, so the production path stays unchanged.
    """
    if not shadow_enabled("lookup"):
        return
    try:
        observe_shadow(phase="lookup", query=query, telemetry=shadow_telemetry())
    except Exception:  # noqa: BLE001 - shadow must never break the main chain
        return


class WebLookupService:
    def __init__(
        self,
        repository: WebLookupRepository,
        gateway: WebLookupGateway | None = None,
        compute_registry: Any = None,
        backup_query: Callable[[str], str] | None = None,
    ):
        self.repository = repository
        self.gateway = gateway or ResearchWebGateway()
        # Slice B: compute tools reuse the shared tool registry; built lazily so
        # a service without computation never pays for it.
        self._compute_registry = compute_registry
        # Search-3A: the deterministic normalizer often yields one query, so a
        # failed first batch can leave nothing to retry. This callable asks the
        # existing semantic planner for one different query wording. It is only
        # called when the retry gate fires, so the normal path spends nothing.
        self.backup_query = backup_query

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
            context["attachments"] = [
                {
                    "attachment_id": str(item.get("attachment_id", "")),
                    "filename": str(item.get("filename", "")),
                    "content_hash": str(item.get("content_hash", "")),
                    "text": str(item.get("text", ""))[:4_000],
                }
                for item in attachment_material[:4]
                if str(item.get("text", "")).strip()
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
        # §143-P1 transport: express explicit reader-capability intent on the run
        # context. The read site owns routing authority; this layer only records
        # the canonical, adapter-validated declaration (never infers it).
        if reader_capabilities or reader_session_id or reader_setup_url:
            from src.application.reader_task_request import from_request_field

            reader_request = from_request_field(
                {
                    "reader_capabilities": reader_capabilities or [],
                    "session_id": reader_session_id,
                    "setup_url": reader_setup_url,
                }
            )
            if reader_request.reader_capabilities:
                context["reader_capabilities"] = sorted(reader_request.reader_capabilities)
                context["reader_capabilities_source"] = reader_request.hint_source
                context["reader_session_id"] = reader_request.session_id or ""
                context["reader_setup_url"] = reader_request.setup_url or ""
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
        semantic_episode: dict[str, Any] | None = None,
        semantic_events: list[dict[str, Any]] | None = None,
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
        context = {
            **run.research_context,
            "source_truth_version": 2,
            "candidate_dispositions": (recovery_summary(calls) or {}).get("candidate_dispositions", []),
            "candidate_funnel": candidate_funnel(calls, (recovery_summary(calls) or {}).get("candidate_dispositions", [])),
            "tool_trace": {
                "calls": display_calls,
                "evidence_calls": evidence_calls,
                "recovery": recovery_summary(calls),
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
        if semantic_episode is not None:
            from dataclasses import replace
            from src.web.semantic_recovery import ResearchEpisode

            episode = ResearchEpisode.parse(semantic_episode, thread_id=run.owner_thread_id or "")
            if episode.task_id != run.id:
                parent = self.get(episode.source_run_id)
                prior = parent.research_context.get("semantic_episode")
                if parent.owner_thread_id != run.owner_thread_id or parent.version != episode.source_run_version:
                    raise ValueError("Episode source owner/version mismatch")
                if not isinstance(prior, dict) or prior.get("task_id") != episode.task_id or prior.get("original_sha256") != semantic_episode["original_sha256"]:
                    raise ValueError("Episode original identity mismatch")
            context["semantic_episode"] = replace(episode, source_run_id=run.id,
                                                   source_run_version=run.version + 1).to_dict()
        # Absence is a barrier: never revive an older episode behind a newer turn.
        context["semantic_episode_barrier"] = semantic_events is not None
        if semantic_events is not None:
            context["semantic_events"] = semantic_events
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
            if calls and semantic_episode is None:
                save_partial("user_cancelled")
            return self.repository.finish_cancel(
                run_id, operation_id=operation_id
            )
        if not final:
            return save_partial(effective_stop)
        if error or (provider_errors and not display_calls):
            failure = error or "; ".join(provider_errors)
            if calls and semantic_episode is None:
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

    def active_semantic_episode(self, thread_id: str):
        from src.web.semantic_recovery import ResearchEpisode

        if not thread_id:
            return None
        for run in self.repository.list_by_owner_thread(thread_id, limit=20):
            if run.research_context.get("run_kind") != "chat_tool_loop":
                continue
            raw = run.research_context.get("semantic_episode")
            if raw is None:
                return None
            try:
                episode = ResearchEpisode.parse(raw, thread_id=thread_id)
                if episode.source_run_id != run.id or episode.source_run_version != run.version:
                    return None
                return episode
            except ValueError:
                return None
        return None

    def begin_tool_trace(self, run_id: str) -> str:
        operation_id = new_id("web_tool")
        self.repository.begin_operation(
            run_id,
            operation_id=operation_id,
            stage="searching",
        )
        return operation_id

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

    def latest_owned_by_turn(self, turn_id: str) -> WebLookupRun | None:
        normalized = turn_id.strip()
        if not normalized:
            raise ValueError("Owner turn ID is required")
        runs = self.repository.list_by_owner_turn(normalized, limit=1)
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
        run = self.create(query, max_items=max_items)
        return self.execute(run.id, raise_on_error=True)

    def execute(
        self,
        run_id: str,
        *,
        raise_on_error: bool = False,
        stale_after_seconds: int = 120,
    ) -> WebLookupRun:
        existing = self.get(run_id)
        if existing.status == "completed" and existing.provider_status == "found":
            raise ValueError(f"WebLookupRun is already complete: {run_id}")
        if str((existing.research_context or {}).get("research_mode") or "") == "deep":
            # The RQCE/G18 Deep executor is retired. Say so instead of silently
            # running the standard pipeline under a deep run's identity.
            raise ValueError(
                "旧深度研究引擎已退役：这次研究不能继续执行。"
                "请新建自主深度研究，或用已有资料重新生成答案（answer_only）。"
            )
        operation_id = new_id("web_research")
        stage = _resume_stage(existing)
        run = self.repository.begin_operation(
            run_id,
            operation_id=operation_id,
            stage=stage,
            stale_after_seconds=stale_after_seconds,
        )
        context = dict(run.research_context)
        context["run_attempt"] = int(context.get("run_attempt") or 0) + 1
        query_attempts = list(run.query_attempts)
        selected_sources = list(run.selected_sources)
        rejected_sources = list(run.rejected_sources)
        items = list(run.items)
        warnings = list(run.warnings)
        provider_status = run.provider_status
        reason = run.stop_reason
        answer_confidence = run.answer_confidence

        # M4-B read-only shadow for the Lookup phase: submitted, never awaited, and
        # its result cannot be read by the research below. Flag OFF makes this a no-op.
        _observe_lookup_shadow(run.query)

        def checkpoint() -> WebLookupRun:
            return self.repository.checkpoint(
                run_id,
                operation_id=operation_id,
                research_context=context,
                query_attempts=query_attempts,
                selected_sources=selected_sources,
                rejected_sources=rejected_sources,
                items=items,
                warnings=_dedupe(warnings),
                provider_status=provider_status,
                stop_reason=reason,
                answer_confidence=answer_confidence,
            )

        def ensure_active() -> None:
            if self.repository.cancel_requested(run_id, operation_id=operation_id):
                raise ResearchCancelled("Research cancelled by user")

        try:
            ensure_active()
            if stage == "searching":
                candidate_items: list[dict[str, Any]] = []
                current_attempts: list[dict[str, Any]] = []
                last_error: Exception | None = None
                variants = [
                    str(value)
                    for value in context.get("query_variants", [])
                    if str(value).strip()
                ] or [run.query]
                for search_query in variants:
                    ensure_active()
                    try:
                        results, trace = _gateway_search(
                            self.gateway,
                            search_query,
                            max_items=run.max_items,
                        )
                        payload = successful_attempt(search_query, len(results)).to_dict()
                        payload.update(
                            {
                                "run_attempt": context["run_attempt"],
                                "operation_id": operation_id,
                            }
                        )
                        if trace:
                            # Persisted with the attempt it describes. Read from
                            # the call, never from the gateway: a shared gateway
                            # can serve another run between the search and a
                            # later read.
                            payload["search_trace"] = trace
                        query_attempts.append(payload)
                        current_attempts.append(payload)
                        warnings.extend(_gateway_warning_text(self.gateway.warnings()))
                        if results:
                            candidate_items = [dict(item) for item in results]
                            context["candidate_items"] = candidate_items
                            checkpoint()
                            break
                    except Exception as exc:
                        last_error = exc
                        payload = failed_attempt(search_query, exc).to_dict()
                        payload.update(
                            {
                                "run_attempt": context["run_attempt"],
                                "operation_id": operation_id,
                            }
                        )
                        failure_trace = getattr(exc, "search_trace", None)
                        if isinstance(failure_trace, dict) and failure_trace:
                            payload["search_trace"] = dict(failure_trace)
                        query_attempts.append(payload)
                        current_attempts.append(payload)
                        warnings.append(f"research query failed ({search_query}): {exc}")
                    context["candidate_items"] = candidate_items
                    checkpoint()
                    ensure_active()
                reason = stop_reason_from_payloads(current_attempts)
                if current_attempts and all(
                    attempt.get("status") == "provider_failed"
                    for attempt in current_attempts
                ):
                    error = last_error or RuntimeError("All web lookup providers failed")
                    failed = self.repository.fail(
                        run_id,
                        str(error),
                        research_context=context,
                        query_attempts=query_attempts,
                        provider_status="provider_failed",
                        stop_reason=reason,
                        operation_id=operation_id,
                    )
                    if raise_on_error:
                        raise error
                    return failed
                self.repository.transition_stage(
                    run_id,
                    expected_stage="searching",
                    stage="assessing",
                    operation_id=operation_id,
                )
                stage = "assessing"

            ensure_active()
            if stage == "assessing":
                candidate_items = [
                    dict(item)
                    for item in context.get("candidate_items", [])
                    if isinstance(item, dict)
                ]
                selected_sources, rejected_sources = assess_sources(
                    candidate_items,
                    canonical_query=str(context.get("canonical_query") or run.query),
                )
                lineage = context.get("lineage")
                if isinstance(lineage, dict):
                    raw_inherited = lineage.get("inherited_candidates")
                    inherited = [
                        dict(record)
                        for record in raw_inherited
                        if isinstance(record, dict)
                    ] if isinstance(raw_inherited, list) else []
                    inherited_by_url = {
                        _canonical_source_url(_source_url(record)): record
                        for record in inherited
                        if _canonical_source_url(_source_url(record))
                    }
                    matched_urls: set[str] = set()
                    annotated: list[dict[str, Any]] = []
                    for record in selected_sources:
                        current = dict(record)
                        canonical_url = _canonical_source_url(_source_url(current))
                        inherited_record = inherited_by_url.get(canonical_url)
                        if inherited_record is None:
                            current["evidence_state"] = "new"
                        else:
                            matched_urls.add(canonical_url)
                            current["evidence_state"] = "inherited_candidate"
                            seed = inherited_record.get("inherited_note_seed")
                            if isinstance(seed, dict):
                                current["inherited_note_seed"] = dict(seed)
                        annotated.append(current)
                    selected_sources = annotated
                    for canonical_url, inherited_record in inherited_by_url.items():
                        if canonical_url in matched_urls:
                            continue
                        stale = dict(inherited_record)
                        stale["evidence_state"] = "invalid_or_rejected"
                        assessment = dict(stale.get("assessment") or {})
                        assessment["selected"] = False
                        assessment["rejection_reason"] = "inherited_source_not_rediscovered"
                        stale["assessment"] = assessment
                        stale.pop("inherited_note_seed", None)
                        rejected_sources.append(stale)
                items = _selected_items(selected_sources)
                if candidate_items and not items:
                    reason = "insufficient_valid_sources"
                answer_confidence = evidence_confidence(selected_sources)
                checkpoint()
                self.repository.transition_stage(
                    run_id,
                    expected_stage="assessing",
                    stage="reading",
                    operation_id=operation_id,
                )
                stage = "reading"

            ensure_active()
            if stage == "reading":
                read_method = getattr(self.gateway, "read", None)
                budget = ResearchReadBudget.from_env()

                def read_source(index: int) -> None:
                    """Read one selected source, inside the run's read budget."""

                    ensure_active()
                    reader = read_method
                    if reader is None:  # pragma: no cover - caller checked
                        return
                    record = selected_sources[index]
                    assessment = dict(record.get("assessment") or {})
                    existing_read = record.get("read")
                    if (
                        isinstance(existing_read, dict)
                        and existing_read.get("status") == "read"
                    ):
                        return
                    summary = _read_summary(selected_sources, budget)
                    url = _source_url(record)
                    if assessment.get("worth_reading") is not True or not url:
                        selected_sources[index] = {
                            **record,
                            "item": dict(record.get("item") or {}),
                            "assessment": assessment,
                            "read": {
                                "ok": False,
                                "status": "skipped",
                                "reason": (
                                    "not_worth_reading"
                                    if assessment.get("worth_reading") is not True
                                    else "missing_url"
                                ),
                            },
                        }
                        checkpoint()
                        return
                    if (
                        int(summary["attempted"]) >= budget.max_reads
                        or int(summary["used_chars"]) >= budget.max_total_chars
                    ):
                        selected_sources[index] = {
                            **record,
                            "item": dict(record.get("item") or {}),
                            "assessment": assessment,
                            "read": {
                                "ok": False,
                                "status": "skipped",
                                "reason": "read_budget_exhausted",
                            },
                        }
                        checkpoint()
                        return
                    remaining = budget.max_total_chars - int(summary["used_chars"])
                    source_limit = min(budget.max_chars_per_source, remaining)
                    try:
                        raw_result = reader(url, max_chars=source_limit)
                        read_result, _ = _bounded_read_result(
                            dict(raw_result or {}),
                            max_chars=source_limit,
                        )
                        read_result["status"] = (
                            "read" if _is_read_ok(read_result) else "failed"
                        )
                        if not _is_read_ok(read_result):
                            read_reason = str(
                                read_result.get("error")
                                or read_result.get("reason")
                                or "read_failed"
                            )
                            warnings.append(
                                f"source read failed ({url}): {read_reason}"
                            )
                    except Exception as exc:
                        read_result = {
                            "ok": False,
                            "status": "failed",
                            "url": url,
                            "error": f"{type(exc).__name__}: {exc}",
                        }
                        warnings.append(
                            f"source read failed ({url}): {type(exc).__name__}: {exc}"
                        )
                    from src.web.research.read_evidence import (
                        normalize_read_result,
                        with_attempt_recorded,
                    )

                    read_round = int(context.get("run_round") or 0)
                    read_result = normalize_read_result(
                        read_result,
                        run_id=run_id,
                        url=url,
                        round_index=read_round,
                        record=record,
                        at=utc_now(),
                    )
                    updated_record = with_attempt_recorded(
                        {
                            **record,
                            "item": dict(record.get("item") or {}),
                            "assessment": assessment,
                        },
                        read_result,
                    )
                    if record.get("evidence_state") == "inherited_candidate":
                        if read_result.get("status") == "read":
                            updated_record["evidence_state"] = "revalidated"
                            seed = updated_record.pop("inherited_note_seed", None)
                            if isinstance(seed, dict):
                                updated_record["inherited_note"] = seed
                        else:
                            updated_record["evidence_state"] = "invalid_or_rejected"
                            updated_record.pop("inherited_note_seed", None)
                    selected_sources[index] = updated_record
                    self._record_read_event(
                        context,
                        run_id=run_id,
                        records=selected_sources,
                        record=updated_record,
                        round_index=int(context.get("run_round") or 0),
                    )
                    context["read_summary"] = _read_summary(
                        selected_sources,
                        budget,
                    )
                    checkpoint()
                    ensure_active()

                if callable(read_method):
                    for index in range(len(list(selected_sources))):
                        read_source(index)

                    # Search-3A: a non-empty result set is not an answer. When
                    # the first query's batch produced no usable content (every
                    # read failed, was skipped as irrelevant, or only reached an
                    # unrelated page), spend one unused query variant instead of
                    # synthesising from junk. Once per run, and only while the
                    # read budget still allows a read: this moves a wasted
                    # opportunity to a better query instead of adding queries.
                    retry_summary = _read_summary(selected_sources, budget)
                    if (
                        not context.get("search_retry")
                        and selected_sources
                        and _usable_read_count(selected_sources) == 0
                        and int(retry_summary["attempted"]) < budget.max_reads
                        and int(retry_summary["used_chars"]) < budget.max_total_chars
                    ):
                        retry_query = _next_unused_variant(context, query_attempts)
                        retry_source = "planned_variant"
                        if not retry_query and self.backup_query is not None:
                            retry_query, retry_source = _ask_backup_query(
                                self.backup_query,
                                run.query,
                                query_attempts,
                                warnings,
                            )
                        if retry_query:
                            context["search_retry"] = {
                                "used": True,
                                "variant": retry_query,
                                "source": retry_source,
                                "reason": "no_usable_read_content",
                            }
                            ensure_active()
                            retry_results: list[dict[str, Any]] = []
                            try:
                                retry_results, retry_trace = _gateway_search(
                                    self.gateway,
                                    retry_query,
                                    max_items=run.max_items,
                                )
                                retry_payload = successful_attempt(
                                    retry_query, len(retry_results)
                                ).to_dict()
                                if retry_trace:
                                    retry_payload["search_trace"] = retry_trace
                            except Exception as exc:
                                retry_payload = failed_attempt(
                                    retry_query, exc
                                ).to_dict()
                                failure_trace = getattr(exc, "search_trace", None)
                                if isinstance(failure_trace, dict) and failure_trace:
                                    retry_payload["search_trace"] = dict(failure_trace)
                                warnings.append(
                                    f"research query failed ({retry_query}): {exc}"
                                )
                            retry_payload.update(
                                {
                                    "run_attempt": context["run_attempt"],
                                    "operation_id": operation_id,
                                }
                            )
                            query_attempts.append(retry_payload)
                            warnings.extend(
                                _gateway_warning_text(self.gateway.warnings())
                            )
                            if retry_results:
                                retry_items = [dict(item) for item in retry_results]
                                context["candidate_items"] = [
                                    dict(item)
                                    for item in context.get("candidate_items", [])
                                    if isinstance(item, dict)
                                ] + retry_items
                                retry_selected, retry_rejected = assess_sources(
                                    retry_items,
                                    canonical_query=str(
                                        context.get("canonical_query") or run.query
                                    ),
                                )
                                first_retry_index = len(selected_sources)
                                existing_urls = {
                                    _canonical_source_url(_source_url(record))
                                    for record in selected_sources
                                }
                                for record in retry_selected:
                                    url_key = _canonical_source_url(_source_url(record))
                                    if url_key and url_key in existing_urls:
                                        continue
                                    selected_sources.append(
                                        {**record, "evidence_state": "new"}
                                    )
                                    if url_key:
                                        existing_urls.add(url_key)
                                rejected_sources.extend(retry_rejected)
                                checkpoint()
                                for index in range(
                                    first_retry_index, len(selected_sources)
                                ):
                                    read_source(index)
                            checkpoint()
                else:
                    context["read_summary"] = _read_summary(
                        selected_sources,
                        ResearchReadBudget.from_env(),
                    )
                    checkpoint()
                self.repository.transition_stage(
                    run_id,
                    expected_stage="reading",
                    stage="synthesizing",
                    operation_id=operation_id,
                )
                stage = "synthesizing"

            ensure_active()
            if stage == "synthesizing":
                invalid_inherited = [
                    record
                    for record in selected_sources
                    if record.get("evidence_state")
                    in {"inherited_candidate", "invalid_or_rejected"}
                ]
                if invalid_inherited:
                    for record in invalid_inherited:
                        rejected = dict(record)
                        rejected["evidence_state"] = "invalid_or_rejected"
                        assessment = dict(rejected.get("assessment") or {})
                        assessment["selected"] = False
                        assessment["rejection_reason"] = "inherited_source_revalidation_failed"
                        rejected["assessment"] = assessment
                        rejected_sources.append(rejected)
                    selected_sources = [
                        record
                        for record in selected_sources
                        if record.get("evidence_state")
                        not in {"inherited_candidate", "invalid_or_rejected"}
                    ]
                items = _selected_items(selected_sources)
                read_summary = _read_summary(
                    selected_sources,
                    ResearchReadBudget.from_env(),
                )
                context["read_summary"] = read_summary
                had_provider_failure = any(
                    attempt.get("status") == "provider_failed"
                    for attempt in query_attempts
                )
                had_read_failure = int(read_summary.get("failed") or 0) > 0
                candidate_items = context.get("candidate_items", [])
                successful_reads = int(read_summary.get("successful") or 0)
                if items and successful_reads > 0:
                    provider_status = (
                        "partial"
                        if had_provider_failure or had_read_failure
                        else "found"
                    )
                elif items:
                    provider_status = "candidates_only"
                elif candidate_items:
                    provider_status = "insufficient"
                else:
                    provider_status = "partial" if had_provider_failure else "empty"
                if successful_reads > 0:
                    reason = (
                        "sources_partially_read"
                        if had_read_failure
                        else "sources_read"
                    )
                elif had_read_failure:
                    reason = "source_reading_failed"
                elif provider_status in {"candidates_only", "insufficient"}:
                    reason = "search_candidates_only"
                elif not reason:
                    reason = (
                        "providers_returned_no_results"
                        if provider_status == "empty"
                        else "direct_results_found"
                    )
                answer_confidence = (
                    evidence_confidence(selected_sources)
                    if successful_reads > 0
                    else "none"
                )
                lineage = context.get("lineage")
                if isinstance(lineage, dict):
                    lineage["evidence_counts"] = {
                        "inherited_candidate": sum(
                            1
                            for record in selected_sources
                            if record.get("evidence_state") == "inherited_candidate"
                        ),
                        "revalidated": sum(
                            1
                            for record in selected_sources
                            if record.get("evidence_state") == "revalidated"
                        ),
                        "new": sum(
                            1
                            for record in selected_sources
                            if record.get("evidence_state") == "new"
                        ),
                        "invalid_or_rejected": sum(
                            1
                            for record in rejected_sources
                            if record.get("evidence_state") == "invalid_or_rejected"
                        ),
                    }
                    context["lineage"] = lineage
                checkpoint()
                return self.repository.complete(
                    run_id,
                    operation_id=operation_id,
                    items=items,
                    source_block=_format_research_source_block(
                        run.query,
                        items,
                        selected_sources,
                    ),
                    warnings=_dedupe(warnings),
                    research_context=context,
                    query_attempts=query_attempts,
                    selected_sources=selected_sources,
                    rejected_sources=rejected_sources,
                    provider_status=provider_status,
                    stop_reason=reason,
                    answer_confidence=answer_confidence,
                )
            raise ValueError(f"Unsupported ResearchRun stage: {stage}")
        except ResearchCancelled:
            return self.repository.finish_cancel(
                run_id,
                operation_id=operation_id,
            )
        except Exception as exc:
            latest = self.get(run_id)
            if latest.status == "running" and latest.active_operation_id == operation_id:
                failed = self.repository.fail(
                    run_id,
                    str(exc),
                    research_context=context,
                    query_attempts=query_attempts,
                    provider_status=(provider_status or "unknown"),
                    stop_reason=(reason or "research_stage_failed"),
                    operation_id=operation_id,
                )
            else:
                failed = latest
            if raise_on_error:
                raise
            return failed


    def steer(
        self,
        run_id: str,
        *,
        content: str,
        request_id: str | None = None,
        attachment_refs: list[dict[str, Any]] | None = None,
        attachment_material: list[dict[str, Any]] | None = None,
    ) -> WebLookupRun:
        """G18 decision 12: inject a mid-run steering message.

        Text and attachments share one ``request_id`` so a retry is idempotent
        and the attachment can never arrive on an unrelated path.

        Only the retired deep executor consumed steering. Storing one for an
        autonomous run would look accepted while changing nothing, so it is
        refused with the action that actually works.
        """

        run = self.get(run_id)
        context = run.research_context if isinstance(run.research_context, dict) else {}
        if str(context.get("run_kind") or "") == "autonomous_research":
            raise ValueError(
                "自主研究暂不支持研究中途转向：请先停止本次研究，"
                "再用“继续研究”提出新的要求。"
            )

        steered = self.repository.append_steering(
            run_id,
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

    def _record_read_event(
        self,
        context: dict[str, Any],
        *,
        run_id: str,
        records: list[dict[str, Any]],
        record: dict[str, Any],
        round_index: int,
    ) -> None:
        """Record what one read attempt actually produced.

        One event per attempt: the movement layer must be able to say which read
        brought which material. A skipped page produced no attempt and gets no
        event, and the event never claims the read changed a conclusion.
        """

        from src.web.research.motion_events import record_event
        from src.web.research.read_evidence import build_read_event

        interim = (
            context.get("interim_state")
            if isinstance(context.get("interim_state"), dict)
            else {}
        )
        event = build_read_event(
            run_id=run_id,
            records=records,
            record=record,
            round_index=round_index,
            notes=len((context.get("deep") or {}).get("notes") or [])
            if isinstance(context.get("deep"), dict)
            else 0,
            revision=str(interim.get("revision") or ""),
            at=utc_now(),
        )
        if event is not None:
            record_event(context, event)

    def retry(self, run_id: str) -> WebLookupRun:
        return self.execute(run_id, raise_on_error=False)

    def resume(self, run_id: str) -> WebLookupRun:
        return self.execute(run_id, raise_on_error=False)

    def cancel(self, run_id: str) -> WebLookupRun:
        return self.repository.request_cancel(run_id)

    def get(self, run_id: str) -> WebLookupRun:
        run = self.repository.get(run_id)
        if run is None:
            raise ValueError(f"WebLookupRun not found: {run_id}")
        return run

    def list(self, *, limit: int = 20) -> list[WebLookupRun]:
        return self.repository.list(limit=limit)
