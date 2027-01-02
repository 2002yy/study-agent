"""SQLite repository for durable, recoverable WebLookupRun results."""

from __future__ import annotations

import logging

import builtins
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hashlib
import json
import sqlite3
import time
from typing import Any

from src.domain.runtime_entities import WebLookupRun, new_id, parse_utc_timestamp as _parse_timestamp, utc_now
from src.infrastructure.sqlite.database import RuntimeDatabase
from src.repositories.runtime_repository import completed_turns_by_root
from src.web.research.failure_contracts import require_research_stop_reason
from src.web.research_contract import ResearchOperationConflict
from src.web.research.steering import (
    append_active_steering,
    is_active_claim_engine_context,
    merge_active_steering_context,
    merge_deep_steering_context,
    merge_queued_followups,
)
from src.web.source_assessment import assess_sources


_LOGGER = logging.getLogger(__name__)
OPERATION_TIMEOUT_SECONDS = 120


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _monotonic() -> float:
    return time.perf_counter()


def _short_hash(value: str) -> str:
    """Identity of one serialized section, without keeping its content."""

    return hashlib.sha1(value.encode("utf-8")).hexdigest()[:16]


def _validated_stop_reason(value: str) -> str:
    if not value:
        return ""
    return require_research_stop_reason(value)


#: Stated in the run's warnings when an accepted supplement is not in the answer.
UNEXECUTED_SUPPLEMENT_WARNING = (
    "本轮研究结果未包含部分追加要求（已接受但未执行）；请排队下一轮继续。"
)


def _unexecuted_supplements(context: dict[str, Any]) -> list[dict[str, Any]]:
    """Supplements this run accepted but never executed.

    Acceptance is durable (the receipt and its reply were written atomically), so
    a requirement can be genuinely accepted and still miss the answer. The final
    write has to say so instead of letting the reader assume it was covered.
    """
    deep = context.get("deep")
    if not isinstance(deep, dict):
        return []
    return [
        entry
        for entry in (deep.get("steering") or [])
        if isinstance(entry, dict) and entry.get("executed_in_round") is None
    ]


def _freeze_replies_for_terminal(
    context: dict[str, Any], *, run_id: str, run_status: str
) -> dict[str, Any]:
    """Freeze provisional replies in the *same* write that ends the run.

    A reply marked ``closed``/``run_terminal`` while the run row is still
    ``running`` is a state that never actually happened: readers would see a
    finished conversation while the run can still accept work. So the freeze is
    applied to the context being written by the terminal transition itself, and
    never by an earlier checkpoint.

    A supplement the model call never covered is also reported here, because
    "no task understanding was generated" only becomes true once the run ends.
    """
    from src.web.research.steering_replies import (
        close_replies,
        find_reply,
        mark_analysis_not_covered,
        mark_result_not_included,
        reply_id_for_steering,
    )

    replies = [
        dict(item)
        for item in (context.get("steering_replies") or [])
        if isinstance(item, dict)
    ]
    if not replies:
        return context
    now = utc_now()
    deep = context.get("deep")
    for entry in (deep.get("steering") or []) if isinstance(deep, dict) else []:
        if not isinstance(entry, dict) or not entry.get("id"):
            continue
        reply_id = reply_id_for_steering(run_id, str(entry["id"]))
        current = find_reply(replies, reply_id)
        if current is None:
            continue
        if entry.get("executed_in_round") is None:
            # The answer cannot honestly claim to cover a requirement it never ran.
            replies = mark_result_not_included(replies, reply_id=reply_id, now=now)
        if current.get("analysis_state") == "ready":
            continue
        replies = mark_analysis_not_covered(replies, reply_id=reply_id, now=now)
    context["steering_replies"] = close_replies(
        replies, now=now, run_status=run_status
    )
    return context


def _is_assessed_source(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and isinstance(value.get("item"), dict)
        and isinstance(value.get("assessment"), dict)
    )


def _operation_state(context: dict[str, Any]) -> dict[str, Any]:
    value = context.get("operation")
    return dict(value) if isinstance(value, dict) else {}


def _with_operation(context: dict[str, Any], **updates: Any) -> dict[str, Any]:
    result = dict(context)
    operation = _operation_state(result)
    operation.update(updates)
    result["operation"] = operation
    return result


def _merge_concurrent_context(
    pending: dict[str, Any], durable: dict[str, Any]
) -> dict[str, Any]:
    """Keep API-thread supplements, queued follow-ups and provisional replies.

    The order matters: steering and follow-ups are merged before their replies,
    and equal-version reply conflicts must still be raised by the reply merger.
    Every checkpoint and completion/failure CAS attempt uses the current row.
    """
    from src.web.research.steering_replies import merge_steering_replies

    merged = merge_active_steering_context(pending, durable)
    merged = merge_deep_steering_context(merged, durable)
    merged = merge_queued_followups(merged, durable)
    merged = merge_steering_replies(merged, durable)
    from src.web.research.deferred_journal import merge_deferred_journal

    return merge_deferred_journal(merged, durable)


def _terminal_operation_context(
    context: dict[str, Any], *, max_items: int
) -> dict[str, Any]:
    """Clear completion/failure ownership; cancellation has its own contract."""
    return _with_operation(
        context,
        active_operation_id=None,
        active_operation_started_at=None,
        heartbeat_at=None,
        stage_started_at=None,
        cancel_requested_at=None,
        max_items=max_items,
    )


def _operation_is_stale(context: dict[str, Any], seconds: int) -> bool:
    op = _operation_state(context)
    last_seen = _parse_timestamp(op.get("heartbeat_at")) or _parse_timestamp(op.get("active_operation_started_at"))
    if last_seen is None:
        return True
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=max(1, seconds))
    return last_seen < cutoff


class WebLookupRepository:
    def __init__(self, database: RuntimeDatabase):
        self.database = database
        self.database.initialize()

    def create(self, run: WebLookupRun) -> WebLookupRun:
        stop_reason = _validated_stop_reason(run.stop_reason)
        run = replace(run, root_run_id=run.root_run_id or run.id)
        context = _with_operation(
            run.research_context,
            max_items=max(1, min(int(run.max_items), 20)),
            active_operation_id=run.active_operation_id,
            active_operation_started_at=run.active_operation_started_at,
            stage_started_at=run.stage_started_at,
            cancel_requested_at=run.cancel_requested_at,
        )
        with self.database.connect() as connection:
            connection.execute(
                """
                INSERT INTO web_lookup_runs(
                    id, query, stage, status, research_context, query_attempts,
                    selected_sources, rejected_sources, provider_status,
                    stop_reason, answer_confidence, items, source_block,
                    warnings, error, owner_thread_id, parent_run_id, root_run_id,
                    lineage_depth, create_request_id, version, created_at,
                    updated_at, completed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run.id,
                    run.query,
                    run.stage,
                    run.status,
                    _dump(context),
                    _dump(run.query_attempts),
                    _dump(run.selected_sources),
                    _dump(run.rejected_sources),
                    run.provider_status,
                    stop_reason,
                    run.answer_confidence,
                    _dump(run.items),
                    run.source_block,
                    _dump(run.warnings),
                    run.error,
                    run.owner_thread_id,
                    run.parent_run_id,
                    run.root_run_id,
                    run.lineage_depth,
                    run.create_request_id,
                    run.version,
                    run.created_at,
                    run.updated_at,
                    run.completed_at,
                ),
            )
        return self._required(run.id)

    def create_child(
        self,
        run: WebLookupRun,
        *,
        max_descendants: int = 20,
    ) -> WebLookupRun:
        """Atomically validate lineage authority and create one idempotent child."""

        request_id = str(run.create_request_id or "").strip()
        parent_id = str(run.parent_run_id or "").strip()
        thread_id = str(run.owner_thread_id or "").strip()
        if not request_id or not parent_id or not thread_id:
            raise ValueError(
                "Follow-up child requires create_request_id, parent_run_id and owner_thread_id"
            )
        stop_reason = _validated_stop_reason(run.stop_reason)
        context = _with_operation(
            run.research_context,
            max_items=max(1, min(int(run.max_items), 20)),
            active_operation_id=run.active_operation_id,
            active_operation_started_at=run.active_operation_started_at,
            stage_started_at=run.stage_started_at,
            cancel_requested_at=run.cancel_requested_at,
        )
        created_id = run.id
        with self.database.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            existing = connection.execute(
                "SELECT * FROM web_lookup_runs WHERE create_request_id = ?",
                (request_id,),
            ).fetchone()
            if existing is not None:
                if (
                    existing["query"] != run.query
                    or existing["parent_run_id"] != parent_id
                    or existing["owner_thread_id"] != thread_id
                ):
                    connection.rollback()
                    raise ValueError(
                        f"Research child idempotency conflict: {request_id}"
                    )
                created_id = str(existing["id"])
                connection.commit()
            else:
                thread = connection.execute(
                    "SELECT status FROM chat_threads WHERE id = ?",
                    (thread_id,),
                ).fetchone()
                if thread is None or thread["status"] != "active":
                    connection.rollback()
                    raise ValueError(f"Chat thread is not active: {thread_id}")
                parent_row = connection.execute(
                    "SELECT * FROM web_lookup_runs WHERE id = ?",
                    (parent_id,),
                ).fetchone()
                if parent_row is None:
                    connection.rollback()
                    raise ValueError(f"WebLookupRun parent not found: {parent_id}")
                parent = _from_row(parent_row)
                if parent.owner_thread_id != thread_id:
                    connection.rollback()
                    raise ValueError("Research parent belongs to another thread")
                if parent.status not in {"completed", "partial", "failed", "cancelled"}:
                    connection.rollback()
                    raise ValueError("Research parent is not terminal")
                deep = parent.research_context.get("deep")
                notes = deep.get("notes") if isinstance(deep, dict) else []
                if parent.status in {"failed", "cancelled"} and not (
                    parent.selected_sources or (isinstance(notes, list) and notes)
                ):
                    connection.rollback()
                    raise ValueError("Research parent has no persisted checkpoint evidence")
                root_id = parent.root_run_id or parent.id
                descendant_row = connection.execute(
                    """
                    SELECT COUNT(*) AS count
                    FROM web_lookup_runs
                    WHERE root_run_id = ? AND parent_run_id IS NOT NULL
                    """,
                    (root_id,),
                ).fetchone()
                descendant_count = int(descendant_row["count"] if descendant_row else 0)
                if descendant_count >= max(1, int(max_descendants)):
                    connection.rollback()
                    raise ValueError("Research lineage descendant limit reached")
                child = replace(
                    run,
                    root_run_id=root_id,
                    lineage_depth=parent.lineage_depth + 1,
                )
                connection.execute(
                    """
                    INSERT INTO web_lookup_runs(
                        id, query, stage, status, research_context, query_attempts,
                        selected_sources, rejected_sources, provider_status,
                        stop_reason, answer_confidence, items, source_block,
                        warnings, error, owner_thread_id, parent_run_id, root_run_id,
                        lineage_depth, create_request_id, version, created_at,
                        updated_at, completed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        child.id,
                        child.query,
                        child.stage,
                        child.status,
                        _dump(context),
                        _dump(child.query_attempts),
                        _dump(child.selected_sources),
                        _dump(child.rejected_sources),
                        child.provider_status,
                        stop_reason,
                        child.answer_confidence,
                        _dump(child.items),
                        child.source_block,
                        _dump(child.warnings),
                        child.error,
                        child.owner_thread_id,
                        child.parent_run_id,
                        child.root_run_id,
                        child.lineage_depth,
                        child.create_request_id,
                        child.version,
                        child.created_at,
                        child.updated_at,
                        child.completed_at,
                    ),
                )
                connection.commit()
        return self._required(created_id)

    def operation_is_stale(
        self, run_id: str | WebLookupRun, *, stale_after_seconds: int = OPERATION_TIMEOUT_SECONDS,
    ) -> bool:
        """Whether a running run's operation owner has gone stale.

        A read-only view of the same authority ``begin_operation`` uses for stale recovery, so a
        caller can tell "another owner is live" from "the owner died" without taking the lease.
        Taking the lease to probe would make the subsequent real acquisition fail.
        """

        run = self._required(run_id) if isinstance(run_id, str) else run_id
        if run.status != "running":
            return False
        return _operation_is_stale(run.research_context, stale_after_seconds)

    def renew_operation(self, run_id: str, *, operation_id: str) -> bool:
        """Renew only the live owner. Version fences stale context writes.

        Leave updated_at, stage and progress alone. An observer or a queued
        message cannot prolong a lease. Serialize with begin_operation.
        """
        if not operation_id:
            return False
        # SQLite's connection context only commits or rolls back. Close each
        # timer connection explicitly instead of waiting for cyclic GC.
        with closing(self.database.connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                """SELECT json_extract(research_context, '$.operation') AS operation
                   FROM web_lookup_runs WHERE id = ? AND status = 'running'""",
                (run_id,),
            ).fetchone()
            if not row or not row["operation"]:
                return False
            op = json.loads(row["operation"])
            if (op.get("active_operation_id") != operation_id or op.get("cancel_requested_at")
                    or _operation_is_stale({"operation": op}, OPERATION_TIMEOUT_SECONDS)):
                return False
            connection.execute(
                """UPDATE web_lookup_runs SET version = version + 1,
                          research_context = json_set(research_context, '$.operation.heartbeat_at', ?)
                   WHERE id = ?""",
                (utc_now(), run_id),
            )
            return True

    def attach_pending_context(
        self,
        run_id: str,
        *,
        expected_version: int,
        research_context: dict[str, Any],
    ) -> WebLookupRun | None:
        """Attach a first-admission context to a pending run, compare-and-swap on version.

        Deliberately narrow: only ``research_context``, ``updated_at`` and ``version`` move, and
        only while the run is still ``pending``. It starts no operation, touches no sources and
        creates no child, so two concurrent first admissions cannot both win - the loser gets
        ``None`` and reloads.
        """

        dumped = _dump(research_context)
        with self.database.connect() as connection:
            result = connection.execute(
                """
                UPDATE web_lookup_runs
                SET research_context = ?, updated_at = ?, version = version + 1
                WHERE id = ? AND status = 'pending' AND version = ?
                """,
                (dumped, utc_now(), run_id, int(expected_version)),
            )
            if int(result.rowcount or 0) != 1:
                return None
        return self.get(run_id)

    def _select_runs(
        self, sql: str, parameters: tuple[Any, ...], *, include_lineage: bool = True,
    ) -> list[WebLookupRun]:
        with closing(self.database.connect()) as connection, connection:
            if include_lineage:
                # Page membership and its totals must describe the same snapshot.
                connection.execute("BEGIN")
            rows = connection.execute(sql, parameters).fetchall()
            roots = {row["root_run_id"] or row["id"] for row in rows} if include_lineage else set()
            summaries = self._lineage_summaries(connection, roots)
        return [_from_row(row, summaries=summaries) for row in rows]

    def get(self, run_id: str) -> WebLookupRun | None:
        runs = self._select_runs("SELECT * FROM web_lookup_runs WHERE id = ?", (run_id,))
        return runs[0] if runs else None

    def list(self, *, limit: int = 20) -> list[WebLookupRun]:
        return self._select_runs(
            "SELECT * FROM web_lookup_runs ORDER BY updated_at DESC, id DESC LIMIT ?",
            (max(1, min(limit, 100)),),
        )

    def list_by_owner_thread(
        self,
        thread_id: str,
        *,
        limit: int = 20,
        include_lineage: bool = True,
    ) -> builtins.list[WebLookupRun]:
        return self._select_runs(
            """
            SELECT * FROM web_lookup_runs
            WHERE owner_thread_id = ?
            ORDER BY created_at DESC, id DESC LIMIT ?
            """,
            (thread_id, max(1, min(int(limit), 100))),
            include_lineage=include_lineage,
        )

    def thread_status(self, thread_id: str) -> str | None:
        with self.database.connect() as connection:
            row = connection.execute(
                "SELECT status FROM chat_threads WHERE id = ?",
                (thread_id,),
            ).fetchone()
        return str(row["status"]) if row is not None else None

    def lineage_summary(self, root_run_id: str) -> dict[str, int]:
        with closing(self.database.connect()) as connection:
            return self._lineage_summaries(connection, {root_run_id})[root_run_id]

    @staticmethod
    def _lineage_summaries(
        connection: sqlite3.Connection, roots: set[str],
    ) -> dict[str, dict[str, int]]:
        if not roots:
            return {}
        totals = {
            root: {"search_count": 0, "read_count": 0, "elapsed_ms": 0, "child_count": 0}
            for root in roots
        }
        # Include relatives outside the page. Keep timestamps in Python for
        # identical timezone handling and per-run millisecond truncation.
        rows = connection.execute(
            """
            SELECT root_run_id, created_at, completed_at, parent_run_id,
                   json_array_length(NULLIF(query_attempts, '')) AS searches,
                   json_extract(NULLIF(research_context, ''), '$.read_summary.attempted') AS reads
            FROM web_lookup_runs
            WHERE root_run_id IN (SELECT value FROM json_each(?))
            """,
            (_dump(sorted(roots)),),
        )
        for row in rows:
            summary = totals[row["root_run_id"]]
            summary["search_count"] += row["searches"] or 0
            summary["read_count"] += int(row["reads"] or 0)
            started = _parse_timestamp(row["created_at"])
            ended = _parse_timestamp(row["completed_at"])
            if started is not None and ended is not None:
                summary["elapsed_ms"] += max(0, int((ended - started).total_seconds() * 1000))
            if row["parent_run_id"]:
                summary["child_count"] += 1
        return totals

    def unchanged_active_run(self, run_id: str, version: int) -> bool:
        """Only a live operation can reuse a snapshot. Queue receipts may lag chat commits."""
        with closing(self.database.connect()) as connection:
            row = connection.execute(
                """
                SELECT json_extract(research_context, '$.operation') AS operation
                FROM web_lookup_runs WHERE id = ? AND version = ? AND status = 'running'
                  AND json_type(research_context, '$.conversation_queue') IS NULL
                  AND json_type(research_context, '$.operation') = 'object'
                """, (run_id, version),
            ).fetchone()
        if not row:
            return False
        return not _operation_is_stale({"operation": json.loads(row["operation"])}, OPERATION_TIMEOUT_SECONDS)

    def step_log(
        self, run_id: str, known_version: int | None = None,
    ) -> tuple[str, int, builtins.list[dict]] | None:
        """Read only the SSE log, leaving unchanged steps in SQLite."""
        with closing(self.database.connect()) as connection:
            row = connection.execute(
                """
                SELECT status, version,
                       CASE WHEN version IS NOT ? THEN
                           CASE WHEN json_type(research_context, '$.deep.steps') = 'array'
                                THEN json_extract(research_context, '$.deep.steps') END
                       END AS steps
                FROM web_lookup_runs WHERE id = ?
                """, (known_version, run_id),
            ).fetchone()
        if row is None:
            return None
        return row["status"], row["version"], json.loads(row["steps"]) if row["steps"] else []

    def list_by_owner_turn(
        self,
        turn_id: str,
        *,
        limit: int = 20,
        observed: tuple[str, int] | None = None,
    ) -> builtins.list[WebLookupRun]:
        # Choose the latest IDs before filtering the observed version. Otherwise
        # an unchanged run could make an older attempt look like new progress.
        return self._select_runs(
            """
            SELECT * FROM web_lookup_runs WHERE id IN (
                SELECT id FROM web_lookup_runs
                WHERE json_valid(research_context)
                  AND json_extract(research_context, '$.owner.turn_id') = ?
                ORDER BY created_at DESC LIMIT ?
            ) AND (id IS NOT ? OR version IS NOT ?)
            ORDER BY created_at DESC
            """,
            (turn_id, max(1, min(int(limit), 100)), *(observed or (None, None))),
            include_lineage=False,
        )

    def begin_operation(
        self,
        run_id: str,
        *,
        operation_id: str,
        stage: str,
        stale_after_seconds: int = OPERATION_TIMEOUT_SECONDS,
        writer_checkpoint: WebLookupRun | None = None,
        writer_operation_id: str = "",
    ) -> WebLookupRun:
        """Acquire one run operation without allowing stale-owner writeback."""

        if not operation_id.strip() or not stage.strip():
            raise ValueError("Research operation and stage must be non-empty")
        with self.database.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM web_lookup_runs WHERE id = ?", (run_id,)
            ).fetchone()
            if row is None:
                connection.rollback()
                raise ValueError(f"WebLookupRun not found: {run_id}")
            run = _from_row(row)
            resumable_completed = run.status == "completed" and run.provider_status in {
                "empty",
                "partial",
                "insufficient",
            }
            recoverable_running = run.status == "running" and _operation_is_stale(
                run.research_context,
                stale_after_seconds,
            )
            if writer_checkpoint is not None:
                # Only the still-streaming chat writer holding this exact
                # checkpoint can reopen a successful run. Check both owners
                # under the same write lock, before clearing operation state.
                owner = run.research_context.get("owner") or {}
                allowed = (
                    run.id == writer_checkpoint.id and run.version == writer_checkpoint.version
                    and run.status == "completed" and run.provider_status == "found"
                    and run.research_context.get("run_kind") == "autonomous_research"
                    and owner.get("thread_id") == run.owner_thread_id
                    and writer_operation_id
                    and connection.execute(
                        """SELECT 1 FROM chat_turns WHERE id = ? AND thread_id = ?
                           AND operation_id = ? AND status = 'streaming'
                           AND cancel_requested_at IS NULL AND assistant_message = ''
                           AND json_extract(rag_snapshot, '$.web_tools.run_id') = ?""",
                        (owner.get("turn_id"), run.owner_thread_id, writer_operation_id, run_id),
                    ).fetchone()
                )
                if not allowed:
                    raise ResearchOperationConflict("Answer writer no longer owns this checkpoint")
            elif not (
                run.status in {"pending", "failed", "cancelled", "partial"}
                or resumable_completed
                or recoverable_running
            ):
                connection.rollback()
                raise ResearchOperationConflict(f"WebLookupRun is not resumable: {run_id}")
            now = utc_now()
            context = _with_operation(
                run.research_context,
                active_operation_id=operation_id,
                active_operation_started_at=now,
                heartbeat_at=None,
                stage_started_at=now,
                cancel_requested_at=None,
                max_items=run.max_items,
            )
            cursor = connection.execute(
                """
                UPDATE web_lookup_runs
                SET stage = ?, status = 'running', research_context = ?,
                    stop_reason = '', error = '', completed_at = NULL, updated_at = ?,
                    version = version + 1
                WHERE id = ? AND version = ?
                """,
                (stage, _dump(context), now, run_id, run.version),
            )
            if cursor.rowcount != 1:
                connection.rollback()
                raise ValueError(f"WebLookupRun operation acquisition conflicted: {run_id}")
            connection.commit()
        return self._required(run_id)

    def transition_stage(
        self,
        run_id: str,
        *,
        expected_stage: str,
        stage: str,
        operation_id: str | None = None,
    ) -> WebLookupRun:
        if not expected_stage.strip() or not stage.strip():
            raise ValueError("Research stages must be non-empty")
        run = self._required(run_id)
        self._assert_running_owner(run, operation_id)
        if run.stage != expected_stage:
            raise ValueError(
                f"WebLookupRun stage is not transitionable: {run_id} "
                f"({expected_stage} -> {stage})"
            )
        now = utc_now()
        context = _with_operation(run.research_context, stage_started_at=now)
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE web_lookup_runs
                SET stage = ?, research_context = ?, updated_at = ?,
                    version = version + 1
                WHERE id = ? AND status = 'running' AND stage = ? AND version = ?
                """,
                (stage, _dump(context), now, run_id, expected_stage, run.version),
            )
        if cursor.rowcount != 1:
            raise ValueError(
                f"WebLookupRun stage transition conflicted: {run_id} "
                f"({expected_stage} -> {stage})"
            )
        return self._required(run_id)

    def set_stage(
        self,
        run_id: str,
        *,
        stage: str,
        operation_id: str,
    ) -> WebLookupRun:
        """Owner-scoped unconditional stage write for the G18 round loop.

        The deep-research loop revisits the same stages across rounds, so the
        strict expected-stage CAS of ``transition_stage`` does not fit; the
        running-owner + version guards are the concurrency contract here.
        """
        if not stage.strip():
            raise ValueError("Research stage must be non-empty")
        run = self._required(run_id)
        self._assert_running_owner(run, operation_id)
        now = utc_now()
        context = _with_operation(run.research_context, stage_started_at=now)
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE web_lookup_runs
                SET stage = ?, research_context = ?, updated_at = ?,
                    version = version + 1
                WHERE id = ? AND status = 'running' AND version = ?
                """,
                (stage, _dump(context), now, run_id, run.version),
            )
        if cursor.rowcount != 1:
            raise ValueError(f"WebLookupRun stage write conflicted: {run_id}")
        return self._required(run_id)

    def append_steering(
        self,
        run_id: str,
        *,
        content: str,
        operation_id: str | None = None,
        request_id: str | None = None,
        attachment_refs: builtins.list[dict[str, Any]] | None = None,
        attachment_material: builtins.list[dict[str, Any]] | None = None,
    ) -> WebLookupRun | None:
        """G18 decision 12: inject a mid-run steering message into a running run.

        The message is metadata attached to the active run (never a new
        ChatTurn); the iteration loop consumes it at the next round boundary.
        """
        normalized = " ".join((content or "").strip().split())
        if not normalized:
            raise ValueError("Steering content is required")
        entry_id = new_id("steering")
        received_at = utc_now()
        for _attempt in range(4):
            with self.database.connect() as connection:
                row = connection.execute(
                    "SELECT * FROM web_lookup_runs WHERE id = ?", (run_id,)
                ).fetchone()
                # Steering is valid while queued (pending) as well as running:
                # the user may refine direction before the worker starts.
                if row is None or row["status"] not in {"running", "pending"}:
                    return None
                current = _from_row(row)
                if operation_id and current.active_operation_id != operation_id:
                    raise ValueError("研究已重新启动，请刷新后再追加要求。")
                context = dict(current.research_context)
                if request_id:
                    entries = context.get("claim_engine_steering", []) if is_active_claim_engine_context(context) else (context.get("deep") or {}).get("steering", [])
                    prior = next((entry for entry in entries if entry.get("request_id") == request_id), None)
                    if prior:
                        if (prior.get("content") != normalized[:2000]
                                or prior.get("attachment_refs", []) != (attachment_refs or [])):
                            raise ValueError("Steering request identity already belongs to another message")
                        return current
                # Do not acknowledge a queue that the owning executor cannot consume.
                from src.web.research.research_interaction import steering_supported

                if not steering_supported(context):
                    raise ValueError("This research executor does not support mid-run steering")
                if context.get("autonomous_supplements"):
                    if current.status != "running" or _operation_is_stale(context, OPERATION_TIMEOUT_SECONDS):
                        raise ValueError("研究已暂停，请先继续研究。")
                    if attachment_refs or attachment_material:
                        raise ValueError("含附件的补充请暂存到下一轮。")
                    # These instructions accompany every subsequent request.
                    # Bound the repeated text, not the number of short corrections.
                    instructions = [item["content"] for item in context["deep"]["steering"]]
                    if len(_dump([*instructions, normalized])) > 16_000:
                        raise ValueError("本轮补充内容过长，请暂存到下一轮。")
                from src.web.research.steering_plan import steering_intent

                intent = steering_intent(normalized)
                if intent["kind"] == "correction" and is_active_claim_engine_context(context):
                    raise ValueError("当前 active 执行器尚不支持约束替换，请排队下一轮")
                if current.cancel_requested_at:
                    raise ValueError("Research cancellation is pending; steering was not accepted")
                if is_active_claim_engine_context(context):
                    context = append_active_steering(
                        context,
                        entry_id=entry_id,
                        content=normalized[:2000],
                        received_at=received_at,
                    )
                    if request_id:
                        context["claim_engine_steering"][-1]["request_id"] = request_id
                    if attachment_refs or attachment_material:
                        context["claim_engine_steering"][-1]["attachment_refs"] = list(attachment_refs or [])
                        context["claim_engine_steering"][-1]["attachment_material"] = list(attachment_material or [])
                else:
                    # Preserve the delivered legacy deep-research envelope.
                    deep = dict(context.get("deep") or {})
                    steering = [
                        dict(item)
                        for item in deep.get("steering", [])
                        if isinstance(item, dict)
                    ]
                    steering.append(
                        {
                            "content": normalized[:2000],
                            "id": entry_id,
                            "request_id": request_id,
                            "received_at": received_at,
                            "incorporated_in_round": None,
                            "attachment_refs": list(attachment_refs or []),
                            "attachment_material": list(attachment_material or []),
                        }
                    )
                    deep["steering"] = steering
                    context["deep"] = deep
                    # The receipt and its provisional reply are written in the same
                    # atomic update: a successful steer must already be durable and
                    # visible, never a state the caller has to guess about.
                    from src.web.research.steering_replies import (
                        acknowledgement_reply,
                    )

                    owner = context.get("owner")
                    turn_id = (
                        str(owner.get("turn_id") or "")
                        if isinstance(owner, dict)
                        else ""
                    )
                    replies = [
                        dict(item)
                        for item in (context.get("steering_replies") or [])
                        if isinstance(item, dict)
                    ]
                    replies.append(
                        acknowledgement_reply(
                            run_id=run_id,
                            steering_id=entry_id,
                            turn_id=turn_id,
                            now=received_at,
                        )
                    )
                    context["steering_replies"] = replies
                cursor = connection.execute(
                    """
                    UPDATE web_lookup_runs
                    SET research_context = ?, updated_at = ?, version = version + 1
                    WHERE id = ? AND status IN ('running', 'pending') AND version = ?
                    """,
                    (_dump(context), utc_now(), run_id, current.version),
                )
            if cursor.rowcount == 1:
                return self._required(run_id)
        # The row is still steerable: losing every CAS race is a concurrency
        # conflict the caller may retry with the same request_id, never a claim
        # that research has stopped.
        raise ValueError(
            "Steering write conflicted with a concurrent checkpoint; retry with the same request_id"
        )

    @staticmethod
    def _matches_delivery(entry: dict[str, Any], turn: sqlite3.Row | None) -> bool:
        if turn is None or turn["user_message"].strip() != entry["content"]:
            return False

        def binding(refs: builtins.list[dict[str, Any]]) -> builtins.list[tuple[str, str]]:
            return sorted((ref["attachment_id"], ref["content_hash"]) for ref in refs)

        return binding(entry.get("attachment_refs", [])) == binding(json.loads(turn["attachment_refs"] or "[]"))

    def project_followups(
        self, entries: builtins.list[tuple[str, dict[str, Any]]],
        *, connection: sqlite3.Connection | None = None,
    ) -> None:
        """Annotate detached queue entries only. A read is never a durable receipt."""
        pending = [
            ((thread, "turn_" + entry["id"]), entry) for thread, entry in entries
            if thread and entry.get("status") == "pending" and entry.get("id")
        ]
        if not pending:
            return
        roots = [root for root, _ in pending]
        if connection is None:
            with self.database.connect() as reader:
                answers = completed_turns_by_root(reader, roots)
        else:
            answers = completed_turns_by_root(connection, roots)
        for root, entry in pending:
            turn = answers.get(root)
            if turn is not None and self._matches_delivery(entry, turn):
                entry.update(status="completed", turn_id=turn["id"])

    def pending_followups(self, thread_id: str) -> builtins.list[dict[str, Any]]:
        with self.database.connect() as connection:
            connection.execute("BEGIN")
            rows = connection.execute(
                """
                SELECT r.id AS run_id, j.value AS entry
                FROM web_lookup_runs r, json_each(r.research_context, '$.conversation_queue') j
                WHERE r.owner_thread_id = ? AND json_extract(j.value, '$.status') = 'pending'
                ORDER BY r.created_at, r.id, j.key
                """, (thread_id,),
            )
            entries = [{**json.loads(row["entry"]), "run_id": row["run_id"]} for row in rows]
            self.project_followups([(thread_id, entry) for entry in entries], connection=connection)
        return [entry for entry in entries if entry["status"] == "pending"]

    def queue_followup(
        self, run_id: str, *, content: str, request_id: str,
        attachment_refs: builtins.list[dict[str, Any]] | None = None,
        operation_id: str | None = None,
    ) -> WebLookupRun:
        if not content.strip():
            raise ValueError("Follow-up content is required")
        for _attempt in range(4):
            run = self._required(run_id)
            if operation_id and run.active_operation_id != operation_id:
                raise ValueError("研究执行状态已改变，请刷新后再排队。")
            if run.cancel_requested_at or run.status in {"failed", "cancelled"}:
                raise ValueError("Research is stopping; follow-up was not queued")
            context = dict(run.research_context)
            queue = [dict(item) for item in context.get("conversation_queue", []) if isinstance(item, dict)]
            prior = next((item for item in queue if item.get("id") == request_id), None)
            if prior:
                if prior.get("content") != content.strip() or prior.get("attachment_refs", []) != (attachment_refs or []):
                    raise ValueError("Queue request identity already belongs to another message")
                return run
            if len(queue) >= 32:
                raise ValueError("Follow-up queue is full")
            queue.append({
                "id": request_id, "content": content.strip(), "status": "pending",
                "received_at": utc_now(), "attachment_refs": attachment_refs or [],
            })
            context["conversation_queue"] = queue
            with self.database.connect() as connection:
                cursor = connection.execute(
                    "UPDATE web_lookup_runs SET research_context = ?, updated_at = ?, version = version + 1 WHERE id = ? AND version = ?",
                    (_dump(context), utc_now(), run_id, run.version),
                )
            if cursor.rowcount == 1:
                return self._required(run_id)
        raise ValueError("Follow-up queue conflicted")

    def complete_followup(self, run_id: str, *, request_id: str, turn_id: str) -> WebLookupRun:
        for _attempt in range(4):
            run = self._required(run_id)
            context = dict(run.research_context)
            queue = [dict(item) for item in context.get("conversation_queue", []) if isinstance(item, dict)]
            entry = next((item for item in queue if item.get("id") == request_id), None)
            if entry is None:
                raise ValueError("Queued follow-up not found")
            with self.database.connect() as connection:
                root = (run.owner_thread_id or "", "turn_" + request_id)
                turn = completed_turns_by_root(connection, [root]).get(root)
                if turn is None or turn["id"] != turn_id or turn["user_message"].strip() != entry["content"]:
                    raise ValueError("Follow-up delivery requires a completed matching turn")
                if not self._matches_delivery(entry, turn):
                    raise ValueError("Follow-up delivery requires matching attachments")
                if entry.get("status") == "completed":
                    if entry.get("turn_id") != turn_id:
                        raise ValueError("Follow-up already delivered to another turn")
                    return run
                entry["status"] = "completed"
                entry["turn_id"] = turn_id
                context["conversation_queue"] = queue
                cursor = connection.execute(
                    "UPDATE web_lookup_runs SET research_context = ?, updated_at = ?, version = version + 1 WHERE id = ? AND version = ?",
                    (_dump(context), utc_now(), run_id, run.version),
                )
            if cursor.rowcount == 1:
                return self._required(run_id)
        raise ValueError("Follow-up completion conflicted")

    def record_deferred_read_completion(
        self, run_id: str, *, operation_id: str, ticket: str, call: dict[str, Any],
    ) -> None:
        """Append one completed read without replacing planner-owned trace or status."""
        self._record_deferred_event(
            run_id, operation_id=operation_id, ticket=ticket,
            field="deferred_read_completions", payload={"call": call},
        )

    def record_deferred_read_request(
        self, run_id: str, *, operation_id: str, ticket: str, arguments: dict[str, Any],
    ) -> None:
        self._record_deferred_event(
            run_id, operation_id=operation_id, ticket=ticket,
            field="deferred_read_requests", payload={"arguments": arguments},
        )

    def record_deferred_read_disposition(
        self, run_id: str, *, operation_id: str, ticket: str, disposition: str,
    ) -> None:
        self._record_deferred_event(
            run_id, operation_id=operation_id, ticket=ticket,
            field="deferred_read_dispositions", payload={"disposition": disposition},
        )

    def _record_deferred_event(
        self, run_id: str, *, operation_id: str, ticket: str,
        field: str, payload: dict[str, Any],
    ) -> None:
        event = {"operation_id": operation_id, "ticket": ticket, **payload}
        # Serialize concurrent writers under the same row/version protocol as
        # normal checkpoints. No read/compute/model work is performed here.
        for _attempt in range(8):
            run = self._required(run_id)
            self._assert_running_owner(run, operation_id)
            context = dict(run.research_context)
            existing = context.get(field)
            journal = dict(existing) if isinstance(existing, dict) else {}
            if ticket in journal:
                if journal[ticket] != event:
                    raise ValueError("Conflicting deferred read completion")
                return
            journal[ticket] = event
            context[field] = journal
            with self.database.connect() as connection:
                cursor = connection.execute(
                    """
                    UPDATE web_lookup_runs
                    SET research_context = ?, updated_at = ?, version = version + 1
                    WHERE id = ? AND status = 'running' AND version = ?
                    """,
                    (_dump(context), utc_now(), run_id, run.version),
                )
                connection.commit()
                if cursor.rowcount == 1:
                    return
        raise RuntimeError("Deferred read completion version conflict")

    def checkpoint(
        self,
        run_id: str,
        *,
        operation_id: str,
        research_context: dict[str, Any],
        query_attempts: list[dict[str, Any]],
        selected_sources: list[dict[str, Any]],
        rejected_sources: list[dict[str, Any]],
        items: list[dict[str, Any]],
        warnings: list[str],
        provider_status: str = "",
        stop_reason: str = "",
        answer_confidence: str = "",
        diagnostics: dict[str, Any] | None = None,
    ) -> WebLookupRun:
        """Persist one research checkpoint.

        ``diagnostics`` is an optional, purely observational sink (F2-O4a): when
        given, it receives how long serialization took versus how long the actual
        write took, the serialized size per section, and how many version
        conflicts the optimistic-concurrency loop hit. Nothing about behaviour,
        durability or recovery semantics changes, and callers that pass nothing
        keep their exact previous behaviour.
        """

        stop_reason = _validated_stop_reason(stop_reason)
        checkpoint_context = dict(research_context)
        repo_started = _monotonic()
        conflicts = 0
        serialize_ms = 0.0
        write_ms = 0.0
        load_ms = 0.0
        attempts_used = 0
        section_sizes: dict[str, int] = {}
        # Loop-invariant sections are serialized once, outside the retry loop.
        invariant_started = _monotonic()
        dumped_query_attempts = _dump(query_attempts)
        dumped_selected_sources = _dump(selected_sources)
        dumped_rejected_sources = _dump(rejected_sources)
        dumped_items = _dump(items)
        dumped_warnings = _dump(warnings)
        invariant_ms = (_monotonic() - invariant_started) * 1000.0
        for _attempt in range(4):
            load_started = _monotonic()
            run = self._required(run_id)
            load_ms += (_monotonic() - load_started) * 1000.0
            self._assert_running_owner(run, operation_id)
            checkpoint_context = _merge_concurrent_context(
                checkpoint_context, run.research_context
            )
            if run.cancel_requested_at:
                # A persisted cancel freezes the opening: keep the durable one.
                # Legitimate cleanup/diagnostic writes still proceed.
                durable_approach = run.research_context.get("approach")
                if durable_approach is None:
                    checkpoint_context.pop("approach", None)
                else:
                    checkpoint_context["approach"] = durable_approach
            context = _with_operation(
                checkpoint_context,
                **_operation_state(run.research_context),
            )
            now = utc_now()
            attempts_used = _attempt + 1
            serialize_started = _monotonic()
            dumped_context = _dump(context)
            serialize_ms = (
                invariant_ms + (_monotonic() - serialize_started) * 1000.0
            )
            section_sizes = {
                "research_context": len(dumped_context),
                "query_attempts": len(dumped_query_attempts),
                "selected_sources": len(dumped_selected_sources),
                "rejected_sources": len(dumped_rejected_sources),
                "items": len(dumped_items),
                "warnings": len(dumped_warnings),
            }
            write_started = _monotonic()
            with self.database.connect() as connection:
                cursor = connection.execute(
                """
                UPDATE web_lookup_runs
                SET research_context = ?, query_attempts = ?,
                    selected_sources = ?, rejected_sources = ?, items = ?,
                    warnings = ?, provider_status = ?, stop_reason = ?,
                    answer_confidence = ?, updated_at = ?, version = version + 1
                WHERE id = ? AND status = 'running' AND version = ?
                """,
                (
                    dumped_context,
                    dumped_query_attempts,
                    dumped_selected_sources,
                    dumped_rejected_sources,
                    dumped_items,
                    dumped_warnings,
                    provider_status,
                    stop_reason,
                    answer_confidence,
                    now,
                    run_id,
                    run.version,
                ),
                )
            write_ms = (_monotonic() - write_started) * 1000.0
            if cursor.rowcount == 1:
                hash_started = _monotonic()
                section_hashes = {
                    "research_context": _short_hash(dumped_context),
                    "query_attempts": _short_hash(dumped_query_attempts),
                    "selected_sources": _short_hash(dumped_selected_sources),
                    "rejected_sources": _short_hash(dumped_rejected_sources),
                    "items": _short_hash(dumped_items),
                    "warnings": _short_hash(dumped_warnings),
                }
                hash_ms = (_monotonic() - hash_started) * 1000.0
                load_started = _monotonic()
                persisted = self._required(run_id)
                load_ms += (_monotonic() - load_started) * 1000.0
                if diagnostics is not None:
                    repo_ms = (_monotonic() - repo_started) * 1000.0
                    diagnostics.update(
                        {
                            "attempts": attempts_used,
                            "conflicts": conflicts,
                            "repo_ms": round(repo_ms, 1),
                            "load_ms": round(load_ms, 1),
                            "serialize_ms": round(serialize_ms, 1),
                            "write_ms": round(write_ms, 1),
                            "hash_ms": round(hash_ms, 1),
                            "repo_other_ms": round(
                                max(
                                    0.0,
                                    repo_ms - load_ms - serialize_ms - write_ms,
                                ),
                                1,
                            ),
                            "bytes_by_section": dict(section_sizes),
                            "section_hashes": section_hashes,
                            "bytes_total": int(sum(section_sizes.values())),
                            "write_targets": 1,
                            "files": 0,
                        }
                    )
                return persisted
            conflicts += 1
            checkpoint_context = context
        raise ValueError(f"WebLookupRun checkpoint conflicted: {run_id}")

    def request_cancel(self, run_id: str, *, operation_id: str | None = None) -> WebLookupRun:
        run = self._required(run_id)
        # A concurrent heartbeat can advance the version between read and write.
        # Retry against the same owner only, even for callers without an ID.
        for _ in range(3):
            if self._try_cancel(run, operation_id):
                return self._required(run_id)
            latest = self._required(run_id)
            if latest.status == "cancelled" or (latest.status == "running" and latest.cancel_requested_at):
                return latest
            if latest.active_operation_id != run.active_operation_id:
                break
            run = latest
        raise ValueError(f"WebLookupRun cancellation conflicted: {run_id}")

    def _try_cancel(self, run: WebLookupRun, operation_id: str | None) -> bool:
        run_id = run.id
        if operation_id and run.active_operation_id != operation_id and run.status != "cancelled":
            raise ValueError("研究执行状态已改变，请刷新后再停止。")
        if run.status == "cancelled" or (run.status == "running" and run.cancel_requested_at):
            return True
        if run.status not in {"pending", "running", "failed", "partial"}:
            raise ValueError(f"WebLookupRun is not cancellable: {run_id}")
        now = utc_now()
        context = _with_operation(run.research_context, cancel_requested_at=now)
        if run.status == "running":
            next_status = "running"
            next_stage = run.stage
            completed_at = run.completed_at
        else:
            next_status = "cancelled"
            next_stage = "cancelled"
            completed_at = now
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE web_lookup_runs
                SET status = ?, stage = ?, research_context = ?,
                    stop_reason = 'user_cancelled', completed_at = ?,
                    updated_at = ?, version = version + 1
                WHERE id = ? AND version = ?
                """,
                (
                    next_status,
                    next_stage,
                    _dump(context),
                    completed_at,
                    now,
                    run_id,
                    run.version,
                ),
            )
        return cursor.rowcount == 1

    def cancel_requested(self, run_id: str, *, operation_id: str) -> bool:
        run = self._required(run_id)
        self._assert_running_owner(run, operation_id)
        return bool(run.cancel_requested_at)

    def finish_cancel(self, run_id: str, *, operation_id: str) -> WebLookupRun:
        run = self._required(run_id)
        self._assert_running_owner(run, operation_id)
        now = utc_now()
        context = _with_operation(
            run.research_context,
            active_operation_id=None,
            active_operation_started_at=None,
            heartbeat_at=None,
            stage_started_at=None,
        )
        # A cancelled run is terminal: provisional replies are frozen in the same
        # atomic write, so a late checkpoint or SSE can never reopen one.
        try:
            context = _freeze_replies_for_terminal(
                context, run_id=run_id, run_status="cancelled"
            )
        except Exception:  # noqa: BLE001 - the cancellation write must still land
            # The freeze is best-effort bookkeeping, but a failure must be
            # observable instead of silently leaving replies looking live.
            _LOGGER.warning(
                "steering reply freeze failed during cancellation: run=%s",
                run_id,
                exc_info=True,
            )
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE web_lookup_runs
                SET status = 'cancelled', stage = 'cancelled',
                    research_context = ?, stop_reason = 'user_cancelled',
                    completed_at = ?, updated_at = ?, version = version + 1
                WHERE id = ? AND status = 'running' AND version = ?
                """,
                (_dump(context), now, now, run_id, run.version),
            )
        if cursor.rowcount != 1:
            raise ValueError(f"WebLookupRun cancellation finalization conflicted: {run_id}")
        return self._required(run_id)

    def complete(
        self,
        run_id: str,
        *,
        items: list[dict[str, Any]],
        source_block: str,
        warnings: list[str],
        research_context: dict[str, Any] | None = None,
        query_attempts: list[dict[str, Any]] | None = None,
        selected_sources: list[dict[str, Any]] | None = None,
        rejected_sources: list[dict[str, Any]] | None = None,
        provider_status: str = "",
        stop_reason: str = "",
        answer_confidence: str = "",
        operation_id: str | None = None,
        final_status: str | None = None,
    ) -> WebLookupRun:
        stop_reason = _validated_stop_reason(stop_reason)
        run = self._required(run_id)
        if operation_id is not None:
            self._assert_running_owner(run, operation_id)
        elif run.status != "running":
            raise ValueError(f"WebLookupRun is not completable: {run_id}")

        raw_context = merge_queued_followups(research_context or run.research_context, run.research_context)
        attempts = query_attempts if query_attempts is not None else run.query_attempts
        current_attempt = int(raw_context.get("run_attempt") or 0)
        supplied_context = research_context
        current_provider_failure = any(
            attempt.get("status") == "provider_failed"
            and int(attempt.get("run_attempt") or 0) == current_attempt
            for attempt in attempts
        )
        read_summary = raw_context.get("read_summary")
        had_read_failure = (
            isinstance(read_summary, dict)
            and int(read_summary.get("failed") or 0) > 0
        )
        reads_failed = int(read_summary.get("failed") or 0) if isinstance(
            read_summary, dict
        ) else 0
        reads_succeeded = int(read_summary.get("successful") or 0) if isinstance(
            read_summary, dict
        ) else 0
        if (
            provider_status == "partial"
            and not current_provider_failure
            and not had_read_failure
        ):
            provider_status = "found" if items else "empty"

        now = utc_now()
        # "completed" means the run produced research content. A run whose every
        # read failed has only candidate links: it is a partial result with a
        # preserved reason, not a success with an empty body.
        reads_attempted_and_all_failed = (
            reads_failed > 0
            and reads_succeeded == 0
            and not str(source_block or "").strip()
        )
        status = final_status or (
            "partial"
            if provider_status == "insufficient" or reads_attempted_and_all_failed
            else "completed"
        )
        # The terminal write is the only place replies may be frozen, and it must
        # not drop a reply another writer appended meanwhile. So each attempt
        # re-reads the row, merges the reply section, freezes it for the status
        # actually being written, and only then commits under a version CAS.
        for _attempt in range(4):
            run = self._required(run_id)
            if operation_id is not None:
                self._assert_running_owner(run, operation_id)
            elif run.status != "running":
                raise ValueError(f"WebLookupRun is not completable: {run_id}")
            # The same merge chain a checkpoint uses: a supplement the API thread
            # accepted after the executor's last snapshot must survive the
            # terminal write, in the plan history as well as in its reply.
            merged_context = _merge_concurrent_context(
                supplied_context or run.research_context, run.research_context
            )
            # A supplement accepted after the executor's snapshot is only visible
            # here, in the merged context. If it never executed, the answer must
            # not read as if it covered it.
            unexecuted = _unexecuted_supplements(merged_context)
            attempt_status = "partial" if (unexecuted and status == "completed") else status
            attempt_warnings = (
                list(dict.fromkeys([*warnings, UNEXECUTED_SUPPLEMENT_WARNING]))
                if unexecuted
                else warnings
            )
            context = _terminal_operation_context(merged_context, max_items=run.max_items)
            try:
                context = _freeze_replies_for_terminal(
                    context, run_id=run_id, run_status=attempt_status
                )
            except Exception:  # noqa: BLE001 - completion must still be recorded
                _LOGGER.warning(
                    "steering reply freeze failed on completion: run=%s",
                    run_id,
                    exc_info=True,
                )
            with self.database.connect() as connection:
                cursor = connection.execute(
                    """
                    UPDATE web_lookup_runs
                        SET stage = 'completed', status = ?, research_context = ?,
                    query_attempts = ?, selected_sources = ?, rejected_sources = ?,
                    provider_status = ?, stop_reason = ?, answer_confidence = ?,
                    items = ?, source_block = ?, warnings = ?, error = '',
                    completed_at = ?, updated_at = ?, version = version + 1
                    WHERE id = ? AND status = 'running' AND version = ?
                    """,
                    (
                        attempt_status,
                        _dump(context),
                        _dump(
                            query_attempts
                            if query_attempts is not None
                            else run.query_attempts
                        ),
                        _dump(
                            selected_sources
                            if selected_sources is not None
                            else (run.selected_sources or items)
                        ),
                        _dump(
                            rejected_sources
                            if rejected_sources is not None
                            else run.rejected_sources
                        ),
                        provider_status,
                        stop_reason,
                        answer_confidence,
                        _dump(items),
                        source_block,
                        _dump(attempt_warnings),
                        now,
                        now,
                        run_id,
                        run.version,
                    ),
                )
            if cursor.rowcount == 1:
                return self._required(run_id)
        raise ValueError(f"WebLookupRun completion conflicted: {run_id}")

    def fail(
        self,
        run_id: str,
        error: str,
        *,
        research_context: dict[str, Any] | None = None,
        query_attempts: list[dict[str, Any]] | None = None,
        provider_status: str = "provider_failed",
        stop_reason: str = "providers_failed",
        operation_id: str | None = None,
    ) -> WebLookupRun:
        stop_reason = _validated_stop_reason(stop_reason)
        now = utc_now()
        # Like completion: re-read, merge what the API thread accepted meanwhile,
        # freeze for the terminal status, then commit under a version CAS.
        for _attempt in range(4):
            run = self._required(run_id)
            if operation_id is not None:
                self._assert_running_owner(run, operation_id)
            elif run.status != "running":
                raise ValueError(f"WebLookupRun is not fail-able: {run_id}")
            merged_context = _merge_concurrent_context(
                research_context or run.research_context, run.research_context
            )
            context = _terminal_operation_context(merged_context, max_items=run.max_items)
            # The freeze belongs to this transition, never to an earlier checkpoint.
            try:
                context = _freeze_replies_for_terminal(
                    context, run_id=run_id, run_status="failed"
                )
            except Exception:  # noqa: BLE001 - a failed run must still be recorded
                _LOGGER.warning(
                    "steering reply freeze failed while failing the run: run=%s",
                    run_id,
                    exc_info=True,
                )
            with self.database.connect() as connection:
                cursor = connection.execute(
                    """
                    UPDATE web_lookup_runs
                    SET stage = 'failed', status = 'failed', error = ?,
                        research_context = ?, query_attempts = ?,
                        provider_status = ?, stop_reason = ?, completed_at = ?,
                        updated_at = ?, version = version + 1
                    WHERE id = ? AND status = 'running' AND version = ?
                    """,
                    (
                        error,
                        _dump(context),
                        _dump(
                            query_attempts
                            if query_attempts is not None
                            else run.query_attempts
                        ),
                        provider_status,
                        stop_reason,
                        now,
                        now,
                        run_id,
                        run.version,
                    ),
                )
            if cursor.rowcount == 1:
                return self._required(run_id)
        raise ValueError(f"WebLookupRun failure conflicted: {run_id}")

    @staticmethod
    def _assert_running_owner(run: WebLookupRun, operation_id: str | None) -> None:
        if run.status != "running":
            raise ResearchOperationConflict(f"WebLookupRun is not running: {run.id}")
        if operation_id is not None and run.active_operation_id != operation_id:
            raise ResearchOperationConflict(f"WebLookupRun operation lost ownership: {run.id}")
        if (
            operation_id and not run.cancel_requested_at
            and run.research_context.get("run_kind") == "autonomous_research"
            and _operation_is_stale(run.research_context, OPERATION_TIMEOUT_SECONDS)
        ):
            raise ResearchOperationConflict(f"WebLookupRun operation expired: {run.id}")

    def _required(self, run_id: str) -> WebLookupRun:
        run = self.get(run_id)
        if run is None:
            raise ValueError(f"WebLookupRun not found: {run_id}")
        return run


def _normalized_source_records(row) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    selected = json.loads(row["selected_sources"] or "[]")
    rejected = json.loads(row["rejected_sources"] or "[]")
    if all(_is_assessed_source(item) for item in selected) and all(
        _is_assessed_source(item) for item in rejected
    ):
        return selected, rejected

    legacy_items = json.loads(row["items"] or "[]")
    candidates = legacy_items or [
        item for item in selected if isinstance(item, dict)
    ]
    normalized_selected, normalized_rejected = assess_sources(
        candidates,
        canonical_query=row["query"],
    )
    return normalized_selected, normalized_rejected


def _from_row(row, *, summaries: dict[str, dict[str, int]] | None = None) -> WebLookupRun:
    root = row["root_run_id"] or row["id"]
    selected_sources, rejected_sources = _normalized_source_records(row)
    context = json.loads(row["research_context"] or "{}")
    operation = _operation_state(context)
    return WebLookupRun(
        id=row["id"],
        query=row["query"],
        stage=row["stage"],
        status=row["status"],
        research_context=context,
        query_attempts=json.loads(row["query_attempts"] or "[]"),
        selected_sources=selected_sources,
        rejected_sources=rejected_sources,
        provider_status=row["provider_status"],
        stop_reason=row["stop_reason"],
        answer_confidence=row["answer_confidence"],
        items=json.loads(row["items"] or "[]"),
        source_block=row["source_block"],
        warnings=json.loads(row["warnings"] or "[]"),
        error=row["error"],
        max_items=max(1, min(int(operation.get("max_items") or 8), 20)),
        active_operation_id=operation.get("active_operation_id"),
        active_operation_started_at=operation.get("active_operation_started_at"),
        stage_started_at=operation.get("stage_started_at"),
        cancel_requested_at=operation.get("cancel_requested_at"),
        owner_thread_id=row["owner_thread_id"],
        parent_run_id=row["parent_run_id"],
        root_run_id=root,
        lineage_summary=summaries[root].copy() if summaries else {},
        lineage_depth=int(row["lineage_depth"] or 0),
        create_request_id=row["create_request_id"],
        version=row["version"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        completed_at=row["completed_at"],
    )
