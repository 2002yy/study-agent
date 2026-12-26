"""SQLite repositories for runtime entities."""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from src.domain.runtime_entities import ChatThread, ChatTurn, utc_now
from src.infrastructure.sqlite.database import RuntimeDatabase
from src.pedagogy.evaluation import PedagogyEvalRun
from src.repositories.pedagogy_eval_repository import PedagogyEvalRepository


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def completed_turns_by_root(
    connection: sqlite3.Connection, roots: list[tuple[str, str]],
) -> dict[tuple[str, str], sqlite3.Row]:
    """Resolve saved answers in one query, even across several failed retries."""
    if not roots:
        return {}
    # UNION also terminates on cyclic legacy links. Never walk across threads.
    rows = connection.execute(
        """
        WITH RECURSIVE chain(thread_id, root, id) AS (
            SELECT t.thread_id, t.id, t.id FROM json_each(?) r
            JOIN chat_turns t ON t.id = json_extract(r.value, '$[1]')
            WHERE t.thread_id = json_extract(r.value, '$[0]')
            UNION
            SELECT c.thread_id, c.root, t.id FROM chain c
            JOIN chat_turns t ON t.parent_turn_id = c.id AND t.thread_id = c.thread_id
        )
        SELECT c.thread_id, c.root, t.id, t.user_message, t.attachment_refs
        FROM chain c JOIN chat_turns t ON t.id = c.id
        WHERE t.status = 'completed' ORDER BY t.created_at, t.id
        """,
        (_dump(roots),),
    )
    return {(row["thread_id"], row["root"]): row for row in rows}


def _load_object(raw: str) -> dict[str, Any]:
    loaded = json.loads(raw or "{}")
    return loaded if isinstance(loaded, dict) else {}


def _writer_alive(pid: Any) -> bool | None:
    """Only positive process-exit evidence permits immediate local recovery."""
    if type(pid) is not int or not 0 < pid < 2**31:
        return None
    if sys.platform == "win32":
        # Windows os.kill(pid, 0) is destructive. Only request a wait handle.
        import _winapi
        try:
            handle = _winapi.OpenProcess(_winapi.SYNCHRONIZE, False, pid)
        except OSError as exc:
            return False if exc.winerror == 87 else None  # ERROR_INVALID_PARAMETER
        try:
            return _winapi.WaitForSingleObject(handle, 0) == _winapi.WAIT_TIMEOUT
        finally:
            _winapi.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return None
    return True


def _chat_turn_values(turn: ChatTurn) -> tuple[Any, ...]:
    """Shared insert prefix; callers retain their distinct column/write contracts."""
    return (
        turn.id,
        turn.thread_id,
        turn.user_message,
        turn.assistant_message,
        turn.reasoning,
        turn.reasoning_ms,
        turn.status,
        turn.role,
        turn.mode,
        turn.model,
        _dump(turn.route_snapshot),
        _dump(turn.rag_snapshot),
        _dump(turn.pedagogy_snapshot),
        turn.parent_turn_id,
        turn.operation_id,
        turn.conversation_instruction,
        turn.created_at,
        turn.updated_at,
    )


def _touch_thread(
    connection: sqlite3.Connection, updated_at: str, thread_id: str
) -> None:
    connection.execute(
        """
        UPDATE chat_threads
        SET updated_at = ?, version = version + 1
        WHERE id = ?
        """,
        (updated_at, thread_id),
    )


class RuntimeRepository:
    def __init__(self, database: RuntimeDatabase):
        self.database = database
        self.database.initialize()
        self.recover_stale_archives()
        self.recover_stale_chat_operations()

    def create_chat_thread(self, thread: ChatThread) -> ChatThread:
        with self.database.connect() as connection:
            connection.execute(
                """
                INSERT INTO chat_threads(
                    id, status, settings_snapshot, learning_state, created_at, updated_at,
                    archived_at, export_path, active_operation_id,
                    active_operation_started_at,
                    archive_operation_id, archive_started_at, version
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    thread.id,
                    thread.status,
                    _dump(thread.settings_snapshot),
                    _dump(thread.learning_state),
                    thread.created_at,
                    thread.updated_at,
                    thread.archived_at,
                    thread.export_path,
                    thread.active_operation_id,
                    thread.active_operation_started_at,
                    thread.archive_operation_id,
                    thread.archive_started_at,
                    thread.version,
                ),
            )
        return thread

    def ensure_chat_thread(
        self,
        thread_id: str,
        *,
        settings_snapshot: dict[str, Any] | None = None,
    ) -> ChatThread:
        current = self.get_chat_thread(thread_id)
        if current is not None:
            if current.status != "active":
                raise ValueError(f"Chat thread is not writable: {thread_id}")
            if settings_snapshot is not None and settings_snapshot != current.settings_snapshot:
                return self.update_chat_thread_settings(thread_id, settings_snapshot)
            return current
        return self.create_chat_thread(
            ChatThread(id=thread_id, settings_snapshot=settings_snapshot or {})
        )

    def get_chat_thread(self, thread_id: str) -> ChatThread | None:
        with self.database.connect() as connection:
            row = connection.execute("SELECT * FROM chat_threads WHERE id = ?", (thread_id,)).fetchone()
        if row is None:
            return None
        return _chat_thread_from_row(row)

    def list_chat_threads(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
        query: str = "",
    ) -> list[ChatThread]:
        """List threads, newest first, with G4 server-side paging/search.

        `query` matches thread id, the user's manual title (when present),
        or any text inside learning_state (task/goal/gap live there), so
        older sessions stay reachable from the UI.
        """
        safe_limit = max(1, min(limit, 100))
        safe_offset = max(0, offset)
        normalized_query = (query or "").strip()
        with self.database.connect() as connection:
            if normalized_query:
                pattern = f"%{normalized_query}%"
                rows = connection.execute(
                    """
                    SELECT t.* FROM chat_threads AS t
                    LEFT JOIN session_navigation_metadata AS m
                        ON m.thread_id = t.id
                    WHERE t.id LIKE ?
                       OR COALESCE(m.manual_title, '') LIKE ?
                       OR COALESCE(t.learning_state, '') LIKE ?
                    ORDER BY t.updated_at DESC, t.id DESC
                    LIMIT ? OFFSET ?
                    """,
                    (pattern, pattern, pattern, safe_limit, safe_offset),
                ).fetchall()
            else:
                rows = connection.execute(
                    """
                    SELECT * FROM chat_threads
                    ORDER BY updated_at DESC, id DESC LIMIT ? OFFSET ?
                    """,
                    (safe_limit, safe_offset),
                ).fetchall()
        return [_chat_thread_from_row(row) for row in rows]

    def count_chat_threads(self, *, query: str = "") -> int:
        normalized_query = (query or "").strip()
        with self.database.connect() as connection:
            if normalized_query:
                pattern = f"%{normalized_query}%"
                row = connection.execute(
                    """
                    SELECT COUNT(*) FROM chat_threads AS t
                    LEFT JOIN session_navigation_metadata AS m
                        ON m.thread_id = t.id
                    WHERE t.id LIKE ?
                       OR COALESCE(m.manual_title, '') LIKE ?
                       OR COALESCE(t.learning_state, '') LIKE ?
                    """,
                    (pattern, pattern, pattern),
                ).fetchone()
            else:
                row = connection.execute(
                    "SELECT COUNT(*) FROM chat_threads"
                ).fetchone()
        return int(row[0]) if row is not None else 0

    def update_chat_thread_settings(
        self,
        thread_id: str,
        settings_snapshot: dict[str, Any],
    ) -> ChatThread:
        updated_at = utc_now()
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE chat_threads
                SET settings_snapshot = ?, updated_at = ?, version = version + 1
                WHERE id = ? AND status = 'active' AND active_operation_id IS NULL
                """,
                (_dump(settings_snapshot), updated_at, thread_id),
            )
        if cursor.rowcount != 1:
            raise ValueError(f"Chat thread is not writable: {thread_id}")
        thread = self.get_chat_thread(thread_id)
        if thread is None:
            raise ValueError(f"Chat thread not found: {thread_id}")
        return thread

    # G16 decisions 6/11: memory consent mutates exactly one key inside the
    # JSON snapshot via json_set, so concurrent snapshot writers can never
    # clobber it (and vice versa) — no read-modify-write race exists.
    def grant_session_memory_consent(self, thread_id: str) -> ChatThread:
        return self._set_memory_consent(thread_id, granted=True)

    def revoke_session_memory_consent(self, thread_id: str) -> ChatThread:
        return self._set_memory_consent(thread_id, granted=False)

    def _set_memory_consent(self, thread_id: str, *, granted: bool) -> ChatThread:
        now = utc_now()
        # Two explicit json_set shapes instead of CASE-on-json(): SQLite has
        # no boolean literal context inside json_set args, and keeping the
        # counterpart timestamp untouched preserves the audit history.
        if granted:
            mutation = (
                "json_set(COALESCE(settings_snapshot, '{}'), "
                "'$.memory_consent_granted', json('true'), "
                "'$.memory_consent_granted_at', ?)"
            )
            params: tuple[Any, ...] = (now,)
        else:
            mutation = (
                "json_set(COALESCE(settings_snapshot, '{}'), "
                "'$.memory_consent_granted', json('false'), "
                "'$.memory_consent_revoked_at', ?)"
            )
            params = (now,)
        with self.database.connect() as connection:
            cursor = connection.execute(
                f"""
                UPDATE chat_threads
                SET settings_snapshot = {mutation},
                    updated_at = ?, version = version + 1
                WHERE id = ?
                """,
                (*params, now, thread_id),
            )
        if cursor.rowcount != 1:
            raise ValueError(f"Chat thread is not writable: {thread_id}")
        thread = self.get_chat_thread(thread_id)
        if thread is None:
            raise ValueError(f"Chat thread not found: {thread_id}")
        return thread

    def update_chat_thread_learning_state(
        self,
        thread_id: str,
        learning_state: dict[str, Any],
        *,
        operation_id: str,
    ) -> ChatThread:
        updated_at = utc_now()
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE chat_threads
                SET learning_state = ?, updated_at = ?, version = version + 1
                WHERE id = ? AND status = 'active' AND active_operation_id = ?
                """,
                (_dump(learning_state), updated_at, thread_id, operation_id),
            )
        if cursor.rowcount != 1:
            raise ValueError(f"Chat operation ownership lost: {operation_id}")
        thread = self.get_chat_thread(thread_id)
        if thread is None:
            raise ValueError(f"Chat thread not found: {thread_id}")
        return thread

    def archive_chat_thread(self, thread_id: str, *, export_path: str = "") -> ChatThread:
        operation_id = f"archive_{thread_id}"
        self.begin_archive_chat_thread(thread_id, operation_id=operation_id)
        return self.finish_archive_chat_thread(
            thread_id,
            operation_id=operation_id,
            export_path=export_path,
        )

    def begin_archive_chat_thread(self, thread_id: str, *, operation_id: str) -> ChatThread:
        updated_at = utc_now()
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE chat_threads
                SET status = 'archiving', archive_operation_id = ?,
                    archive_started_at = ?, updated_at = ?, version = version + 1
                WHERE id = ? AND status = 'active' AND active_operation_id IS NULL
                """,
                (operation_id, updated_at, updated_at, thread_id),
            )
        if cursor.rowcount != 1:
            current = self.get_chat_thread(thread_id)
            if current is not None and current.status == "archived":
                return current
            if current is not None and current.status == "archiving":
                raise ValueError(f"Chat thread is already being archived: {thread_id}")
            if current is not None and current.active_operation_id:
                raise ValueError(f"Chat thread has an active operation: {thread_id}")
            raise ValueError(f"Chat thread not found or not writable: {thread_id}")
        thread = self.get_chat_thread(thread_id)
        if thread is None:
            raise ValueError(f"Chat thread not found: {thread_id}")
        return thread

    def finish_archive_chat_thread(
        self,
        thread_id: str,
        *,
        operation_id: str,
        export_path: str,
    ) -> ChatThread:
        updated_at = utc_now()
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE chat_threads
                SET status = 'archived', archived_at = ?, export_path = ?,
                    archive_operation_id = NULL, archive_started_at = NULL,
                    updated_at = ?, version = version + 1
                WHERE id = ? AND status = 'archiving' AND archive_operation_id = ?
                """,
                (updated_at, export_path, updated_at, thread_id, operation_id),
            )
        if cursor.rowcount != 1:
            current = self.get_chat_thread(thread_id)
            if current is not None and current.status == "archived":
                return current
            raise ValueError(f"Chat thread is not being archived: {thread_id}")
        thread = self.get_chat_thread(thread_id)
        if thread is None:
            raise ValueError(f"Chat thread not found: {thread_id}")
        return thread

    def cancel_archive_chat_thread(self, thread_id: str, *, operation_id: str) -> ChatThread:
        updated_at = utc_now()
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE chat_threads
                SET status = 'active', archive_operation_id = NULL,
                    archive_started_at = NULL, export_path = '',
                    updated_at = ?, version = version + 1
                WHERE id = ? AND status = 'archiving' AND archive_operation_id = ?
                """,
                (updated_at, thread_id, operation_id),
            )
        if cursor.rowcount != 1:
            raise ValueError(f"Chat thread is not being archived: {thread_id}")
        thread = self.get_chat_thread(thread_id)
        if thread is None:
            raise ValueError(f"Chat thread not found: {thread_id}")
        return thread

    def reserve_archive_path(
        self,
        thread_id: str,
        *,
        operation_id: str,
        export_path: str,
    ) -> None:
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE chat_threads
                SET export_path = ?
                WHERE id = ? AND status = 'archiving' AND archive_operation_id = ?
                """,
                (export_path, thread_id, operation_id),
            )
        if cursor.rowcount != 1:
            raise ValueError(f"Archive operation ownership lost: {operation_id}")

    def recover_stale_archives(self, *, stale_after_seconds: int = 300) -> int:
        cutoff = (
            datetime.now(timezone.utc) - timedelta(seconds=stale_after_seconds)
        ).isoformat()
        updated_at = utc_now()
        recovered = 0
        with self.database.connect() as connection:
            rows = connection.execute(
                """
                SELECT id, export_path FROM chat_threads
                WHERE status = 'archiving'
                  AND archive_started_at IS NOT NULL
                  AND archive_started_at < ?
                """,
                (cutoff,),
            ).fetchall()
            for row in rows:
                export_path = str(row["export_path"] or "")
                archive_exists = bool(export_path and Path(export_path).is_file())
                if archive_exists:
                    connection.execute(
                        """
                        UPDATE chat_threads
                        SET status = 'archived', archived_at = ?,
                            archive_operation_id = NULL, archive_started_at = NULL,
                            updated_at = ?, version = version + 1
                        WHERE id = ? AND status = 'archiving'
                        """,
                        (updated_at, updated_at, row["id"]),
                    )
                else:
                    connection.execute(
                        """
                        UPDATE chat_threads
                        SET status = 'active', export_path = '',
                            archive_operation_id = NULL, archive_started_at = NULL,
                            updated_at = ?, version = version + 1
                        WHERE id = ? AND status = 'archiving'
                        """,
                        (updated_at, row["id"]),
                    )
                recovered += 1
        return recovered

    def queue_archive_after_cancel(
        self, thread_id: str, *, operation_id: str
    ) -> ChatThread | None:
        """Persist an "archive once this operation settles" intent (decision 15).

        Bound to the owning operation so a stale marker can never fire for a
        later operation. Survives refresh, close, and restart.
        """
        updated_at = utc_now()
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE chat_threads
                SET archive_after_cancel_operation_id = ?, updated_at = ?,
                    version = version + 1
                WHERE id = ? AND active_operation_id = ? AND status = 'active'
                """,
                (operation_id, updated_at, thread_id, operation_id),
            )
            if cursor.rowcount != 1:
                return None
            row = connection.execute(
                "SELECT * FROM chat_threads WHERE id = ?", (thread_id,)
            ).fetchone()
        return _chat_thread_from_row(row) if row is not None else None

    def cancel_queued_archive(self, thread_id: str) -> bool:
        """User-visible "cancel the pending archive" (decision 15)."""
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE chat_threads
                SET archive_after_cancel_operation_id = NULL,
                    updated_at = ?, version = version + 1
                WHERE id = ? AND archive_after_cancel_operation_id IS NOT NULL
                """,
                (utc_now(), thread_id),
            )
        return cursor.rowcount == 1

    def pop_archive_after_cancel(self, thread_id: str, *, operation_id: str) -> bool:
        """Exactly-once consumption of the queued archive marker."""
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE chat_threads
                SET archive_after_cancel_operation_id = NULL,
                    updated_at = ?, version = version + 1
                WHERE id = ?
                  AND archive_after_cancel_operation_id = ?
                """,
                (utc_now(), thread_id, operation_id),
            )
        return cursor.rowcount == 1

    def archive_queue_due(self, thread_id: str) -> str | None:
        """Return the bound operation id when the queue is ready to execute.

        Ready means: a marker exists, that operation no longer owns the thread,
        and its turn reached a terminal state (no pending/streaming remains).
        """
        with self.database.connect() as connection:
            row = connection.execute(
                """
                SELECT t.id AS thread_id,
                       t.archive_after_cancel_operation_id AS op_id
                FROM chat_threads t
                WHERE t.id = ? AND t.archive_after_cancel_operation_id IS NOT NULL
                """,
                (thread_id,),
            ).fetchone()
            if row is None:
                return None
            operation_id = row["op_id"]
            active = connection.execute(
                "SELECT 1 FROM chat_turns WHERE thread_id = ? AND operation_id = ? "
                "AND status IN ('pending', 'streaming') LIMIT 1",
                (thread_id, operation_id),
            ).fetchone()
        if active is not None:
            return None
        return operation_id

    def list_threads_with_queued_archive(self) -> list[str]:
        with self.database.connect() as connection:
            rows = connection.execute(
                """
                SELECT id FROM chat_threads
                WHERE archive_after_cancel_operation_id IS NOT NULL
                ORDER BY updated_at
                """
            ).fetchall()
        return [row["id"] for row in rows]

    def acquire_chat_operation(
        self,
        thread_id: str,
        operation_id: str,
        *,
        settings_snapshot: dict[str, Any] | None = None,
    ) -> ChatThread:
        updated_at = utc_now()
        serialized_settings = (
            _dump(settings_snapshot) if settings_snapshot is not None else None
        )
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE chat_threads
                SET active_operation_id = ?, active_operation_started_at = ?,
                    settings_snapshot = CASE
                        WHEN ? IS NULL THEN settings_snapshot
                        ELSE json_patch(COALESCE(settings_snapshot, '{}'), ?)
                    END,
                    updated_at = ?, version = version + 1
                WHERE id = ? AND status = 'active' AND active_operation_id IS NULL
                """,
                (
                    operation_id,
                    updated_at,
                    serialized_settings,
                    serialized_settings,
                    updated_at,
                    thread_id,
                ),
            )
        if cursor.rowcount != 1:
            raise ValueError(f"Chat thread already has an active operation: {thread_id}")
        thread = self.get_chat_thread(thread_id)
        if thread is None:
            raise ValueError(f"Chat thread not found: {thread_id}")
        return thread

    def release_chat_operation(self, thread_id: str, operation_id: str) -> None:
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE chat_threads
                SET active_operation_id = NULL, active_operation_started_at = NULL
                WHERE id = ? AND active_operation_id = ?
                """,
                (thread_id, operation_id),
            )
        if cursor.rowcount != 1:
            raise ValueError(f"Chat operation ownership lost: {operation_id}")

    def recover_stale_chat_operations(self, *, stale_after_seconds: int = 300) -> int:
        cutoff = (
            datetime.now(timezone.utc) - timedelta(seconds=stale_after_seconds)
        ).isoformat()
        updated_at = utc_now()
        recovered = 0
        with self.database.connect() as connection:
            # Do not race a commit or let an old observation release a new owner.
            connection.execute("BEGIN IMMEDIATE")
            rows = connection.execute(
                """
                SELECT t.id, t.active_operation_id, t.active_operation_started_at < ? AS expired,
                       c.assistant_message, c.cancel_requested_at,
                       json_extract(c.route_snapshot, '$.research_writer_pid') AS writer_pid
                FROM chat_threads t LEFT JOIN chat_turns c
                  ON c.thread_id = t.id AND c.operation_id = t.active_operation_id
                 AND c.status IN ('pending', 'streaming', 'interrupted')
                WHERE t.status = 'active' AND t.active_operation_id IS NOT NULL
                """,
                (cutoff,),
            ).fetchall()
            for row in rows:
                alive = _writer_alive(row["writer_pid"])
                if alive is True or (alive is None and not row["expired"]):
                    continue
                owner = (row["id"], row["active_operation_id"])
                cancelled = row["cancel_requested_at"] is not None
                terminal = "cancelled" if cancelled and not (row["assistant_message"] or "").strip() else "interrupted"
                connection.execute(
                    """
                    UPDATE chat_turns
                    SET status = ?,
                        cancel_stage = CASE WHEN cancel_requested_at IS NOT NULL THEN 'recovery'
                                            ELSE cancel_stage END,
                        cancel_reason = CASE WHEN cancel_requested_at IS NOT NULL THEN 'stale_recovery'
                                             ELSE cancel_reason END,
                        updated_at = ?
                    WHERE thread_id = ? AND operation_id = ? AND status IN ('pending', 'streaming')
                    """,
                    (terminal, updated_at, *owner),
                )
                recovered += connection.execute(
                    """
                    UPDATE chat_threads
                    SET active_operation_id = NULL, active_operation_started_at = NULL,
                        updated_at = ?, version = version + 1
                    WHERE id = ? AND active_operation_id = ?
                    """,
                    (updated_at, *owner),
                ).rowcount
        return recovered

    def request_turn_cancel(
        self,
        turn_id: str,
        *,
        expected_operation_id: str,
        reason: str = "user_cancelled",
    ) -> tuple[str, ChatTurn | None]:
        """Register a cooperative cancellation request for an active turn.

        Returns ``(outcome, turn)``. Outcomes:
        - ``accepted``: request registered; worker checkpoints will observe it
        - ``already_completed``: the operation committed ``completed`` first
        - ``already_terminal``: the turn is already in another terminal state
        - ``not_found``: the turn row does not exist yet (pre-reservation)
        - ``operation_mismatch``: the turn belongs to a different operation
        """
        now = utc_now()
        with self.database.connect() as connection:
            row = connection.execute(
                "SELECT * FROM chat_turns WHERE id = ?", (turn_id,)
            ).fetchone()
            if row is None:
                return "not_found", None
            turn = _chat_turn_from_row(row)
            if turn.operation_id != expected_operation_id:
                return "operation_mismatch", turn
            if turn.status in {"pending", "streaming"}:
                if turn.cancel_requested_at is not None:
                    return "accepted", turn
                cursor = connection.execute(
                    """
                    UPDATE chat_turns
                    SET cancel_requested_at = ?, cancel_reason = ?, updated_at = ?
                    WHERE id = ? AND operation_id = ?
                      AND status IN ('pending', 'streaming')
                      AND cancel_requested_at IS NULL
                    """,
                    (now, reason, now, turn_id, expected_operation_id),
                )
                if cursor.rowcount == 1:
                    refreshed = connection.execute(
                        "SELECT * FROM chat_turns WHERE id = ?", (turn_id,)
                    ).fetchone()
                    return "accepted", _chat_turn_from_row(refreshed)
                resolved = connection.execute(
                    "SELECT * FROM chat_turns WHERE id = ?", (turn_id,)
                ).fetchone()
                resolved_turn = _chat_turn_from_row(resolved)
                if resolved_turn.status == "completed":
                    return "already_completed", resolved_turn
                return "already_terminal", resolved_turn
            if turn.status == "completed":
                return "already_completed", turn
            return "already_terminal", turn

    def turn_cancel_requested(self, turn_id: str, operation_id: str) -> bool:
        """Cooperative cancellation poll for worker checkpoints."""
        with self.database.connect() as connection:
            row = connection.execute(
                """
                SELECT cancel_requested_at FROM chat_turns
                WHERE id = ? AND operation_id = ?
                """,
                (turn_id, operation_id),
            ).fetchone()
        return row is not None and row["cancel_requested_at"] is not None

    def finish_turn_cancel(
        self,
        turn_id: str,
        *,
        operation_id: str,
        stage: str,
        reason: str,
        assistant_message: str,
        reasoning: str | None = None,
        reasoning_ms: int | None = None,
    ) -> ChatTurn | None:
        """Atomically settle an accepted cancellation into a durable terminal state.

        ``cancelled`` when no partial output is visible, ``interrupted`` when a
        partial reply must be preserved. The thread operation lock is released
        in the same transaction. Returns ``None`` when the CAS fails (the turn
        already reached a terminal state, e.g. ``completed`` won the race).
        """
        now = utc_now()
        terminal = "interrupted" if assistant_message.strip() else "cancelled"
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE chat_turns
                SET status = ?, assistant_message = ?,
                    reasoning = COALESCE(?, reasoning),
                    reasoning_ms = COALESCE(?, reasoning_ms),
                    cancel_stage = ?, cancel_reason = ?, updated_at = ?
                WHERE id = ? AND operation_id = ?
                  AND status IN ('pending', 'streaming')
                  AND cancel_requested_at IS NOT NULL
                """,
                (
                    terminal,
                    assistant_message,
                    reasoning,
                    reasoning_ms,
                    stage,
                    reason,
                    now,
                    turn_id,
                    operation_id,
                ),
            )
            if cursor.rowcount != 1:
                return None
            connection.execute(
                """
                UPDATE chat_threads
                SET active_operation_id = NULL, active_operation_started_at = NULL,
                    updated_at = ?, version = version + 1
                WHERE id = (SELECT thread_id FROM chat_turns WHERE id = ?)
                  AND active_operation_id = ?
                """,
                (now, turn_id, operation_id),
            )
            row = connection.execute(
                "SELECT * FROM chat_turns WHERE id = ?", (turn_id,)
            ).fetchone()
        if row is None:
            return None
        return _chat_turn_from_row(row)

    def reassign_chat_turn_operation(
        self,
        turn_id: str,
        *,
        expected_operation_id: str | None,
        new_operation_id: str,
    ) -> ChatTurn | None:
        """Move an interrupted turn to a fresh operation and clear stale cancel flags.

        A new operation never inherits an old cancellation mark (G12 decision 8).
        """
        now = utc_now()
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE chat_turns
                SET operation_id = ?, cancel_requested_at = NULL,
                    route_snapshot = CASE WHEN json_extract(route_snapshot, '$.research_writer_pid') IS NULL
                        THEN route_snapshot ELSE json_set(route_snapshot, '$.research_writer_pid', ?) END,
                    cancel_stage = NULL, cancel_reason = NULL, updated_at = ?
                WHERE id = ? AND status = 'interrupted' AND operation_id IS ?
                """,
                (new_operation_id, os.getpid(), now, turn_id, expected_operation_id),
            )
            if cursor.rowcount != 1:
                return None
            row = connection.execute(
                "SELECT * FROM chat_turns WHERE id = ?", (turn_id,)
            ).fetchone()
        if row is None:
            return None
        return _chat_turn_from_row(row)

    def add_chat_turn(self, turn: ChatTurn) -> ChatTurn:
        with self.database.connect() as connection:
            _require_active_thread(connection, turn.thread_id)
            if turn.status in {"pending", "streaming"}:
                owner = connection.execute(
                    "SELECT active_operation_id FROM chat_threads WHERE id = ?",
                    (turn.thread_id,),
                ).fetchone()
                if owner is None or owner["active_operation_id"] != turn.operation_id:
                    raise ValueError(f"Chat operation ownership lost: {turn.operation_id}")
            connection.execute(
                """
                INSERT INTO chat_turns(
                    id, thread_id, user_message, assistant_message, reasoning, reasoning_ms,
                    status, role, mode, model,
                    route_snapshot, rag_snapshot, pedagogy_snapshot, parent_turn_id, operation_id,
                    conversation_instruction, created_at, updated_at,
                    cancel_requested_at, cancel_stage, cancel_reason, attachment_refs
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    *_chat_turn_values(turn),
                    turn.cancel_requested_at,
                    turn.cancel_stage,
                    turn.cancel_reason,
                    _dump([dict(item) for item in turn.attachment_refs]),
                ),
            )
            _touch_thread(connection, turn.updated_at, turn.thread_id)
        return turn

    def upsert_chat_turn(self, turn: ChatTurn) -> ChatTurn:
        with self.database.connect() as connection:
            _require_active_thread(connection, turn.thread_id)
            connection.execute(
                """
                INSERT INTO chat_turns(
                    id, thread_id, user_message, assistant_message, reasoning, reasoning_ms,
                    status, role, mode, model,
                    route_snapshot, rag_snapshot, pedagogy_snapshot, parent_turn_id, operation_id,
                    conversation_instruction, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    assistant_message = excluded.assistant_message,
                    reasoning = excluded.reasoning,
                    reasoning_ms = excluded.reasoning_ms,
                    status = excluded.status,
                    role = excluded.role,
                    mode = excluded.mode,
                    model = excluded.model,
                    route_snapshot = excluded.route_snapshot,
                    rag_snapshot = excluded.rag_snapshot,
                    pedagogy_snapshot = excluded.pedagogy_snapshot,
                    operation_id = excluded.operation_id,
                    conversation_instruction = excluded.conversation_instruction,
                    updated_at = excluded.updated_at
                """,
                _chat_turn_values(turn),
            )
            _touch_thread(connection, turn.updated_at, turn.thread_id)
        stored = self.get_chat_turn(turn.id)
        if stored is None:
            raise ValueError(f"Chat turn was not persisted: {turn.id}")
        return stored

    def bind_turn_attachments(
        self, turn_id: str, refs: list[dict[str, Any]]
    ) -> ChatTurn:
        """Persist the server-validated attachment identity for one turn.

        Retries and continuations must reuse the stored binding, so this is the
        only writer of ``chat_turns.attachment_refs``.
        """

        payload = _dump([dict(item) for item in refs])
        with self.database.connect() as connection:
            cursor = connection.execute(
                "UPDATE chat_turns SET attachment_refs = ?, updated_at = ? WHERE id = ?",
                (payload, utc_now(), turn_id),
            )
            if cursor.rowcount != 1:
                raise ValueError(f"ChatTurn not found: {turn_id}")
            row = connection.execute(
                "SELECT * FROM chat_turns WHERE id = ?", (turn_id,)
            ).fetchone()
        return _chat_turn_from_row(row)

    def update_chat_turn(
        self,
        turn_id: str,
        *,
        assistant_message: str,
        status: str,
        reasoning: str | None = None,
        reasoning_ms: int | None = None,
        role: str | None = None,
        mode: str | None = None,
        model: str | None = None,
        route_snapshot: dict[str, Any] | None = None,
        rag_snapshot: dict[str, Any] | None = None,
        pedagogy_snapshot: dict[str, Any] | None = None,
        operation_id: str | None = None,
        expected_operation_id: str | None = None,
        enforce_operation_owner: bool = False,
        expected_status: str | None = None,
        release_operation: bool = False,
        supersede_parent_turn_id: str | None = None,
        forbid_cancel_requested: bool = False,
    ) -> ChatTurn | None:
        current = self.get_chat_turn(turn_id)
        if current is None:
            return None
        updated_at = utc_now()
        conditions = [
            "id = ?",
            "EXISTS (SELECT 1 FROM chat_threads "
            "WHERE chat_threads.id = chat_turns.thread_id "
            "AND chat_threads.status = 'active')",
        ]
        condition_values: list[Any] = [turn_id]
        if enforce_operation_owner:
            conditions.append("operation_id IS ?")
            condition_values.append(expected_operation_id)
        if expected_status is not None:
            conditions.append("status = ?")
            condition_values.append(expected_status)
        if forbid_cancel_requested:
            # Monotonic fence: an operation whose cancellation was accepted can
            # never advance again (G12 decision 6).
            conditions.append("cancel_requested_at IS NULL")
        with self.database.connect() as connection:
            cursor = connection.execute(
                f"""
                UPDATE chat_turns
                SET assistant_message = ?, reasoning = ?, reasoning_ms = ?,
                    status = ?, role = ?, mode = ?, model = ?,
                    route_snapshot = ?, rag_snapshot = ?, pedagogy_snapshot = ?,
                    operation_id = ?, updated_at = ?
                WHERE {' AND '.join(conditions)}
                """,
                (
                    assistant_message,
                    current.reasoning if reasoning is None else reasoning,
                    current.reasoning_ms if reasoning_ms is None else reasoning_ms,
                    status,
                    current.role if role is None else role,
                    current.mode if mode is None else mode,
                    current.model if model is None else model,
                    _dump(current.route_snapshot if route_snapshot is None else route_snapshot),
                    _dump(current.rag_snapshot if rag_snapshot is None else rag_snapshot),
                    _dump(
                        current.pedagogy_snapshot
                        if pedagogy_snapshot is None
                        else pedagogy_snapshot
                    ),
                    current.operation_id if operation_id is None else operation_id,
                    updated_at,
                    *condition_values,
                ),
            )
            if cursor.rowcount != 1:
                raise ValueError(f"Chat turn operation ownership lost: {turn_id}")
            if supersede_parent_turn_id is not None:
                superseded = connection.execute(
                    """
                    UPDATE chat_turns
                    SET status = 'superseded', updated_at = ?
                    WHERE id = ? AND thread_id = ?
                      AND status IN ('interrupted', 'failed', 'cancelled')
                    """,
                    (updated_at, supersede_parent_turn_id, current.thread_id),
                )
                if superseded.rowcount != 1:
                    raise ValueError(
                        f"Retry parent is not supersedable: {supersede_parent_turn_id}"
                    )
            _touch_thread(connection, updated_at, current.thread_id)
            if release_operation:
                released = connection.execute(
                    """
                    UPDATE chat_threads
                    SET active_operation_id = NULL, active_operation_started_at = NULL
                    WHERE id = ? AND active_operation_id = ?
                    """,
                    (current.thread_id, expected_operation_id),
                )
                if released.rowcount != 1:
                    raise ValueError(
                        f"Chat operation ownership lost: {expected_operation_id}"
                    )
        return self.get_chat_turn(turn_id)

    def update_chat_turn_status(self, turn_id: str, *, status: str) -> ChatTurn:
        current = self.get_chat_turn(turn_id)
        if current is None:
            raise ValueError(f"Chat turn not found: {turn_id}")
        updated = self.update_chat_turn(
            turn_id,
            assistant_message=current.assistant_message,
            status=status,
        )
        if updated is None:
            raise ValueError(f"Chat turn not found: {turn_id}")
        return updated

    def complete_chat_turn_with_pedagogy(
        self,
        turn_id: str,
        *,
        assistant_message: str,
        learning_state: dict[str, Any],
        pedagogy_snapshot: dict[str, Any],
        route_snapshot: dict[str, Any],
        rag_snapshot: dict[str, Any],
        operation_id: str,
        supersede_parent_turn_id: str | None = None,
        pedagogy_eval_run: PedagogyEvalRun | None = None,
        reasoning: str | None = None,
        reasoning_ms: int | None = None,
    ) -> ChatTurn:
        current = self.get_chat_turn(turn_id)
        if current is None:
            raise ValueError(f"Chat turn not found: {turn_id}")
        now = utc_now()
        with self.database.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE chat_turns
                SET assistant_message = ?, reasoning = ?, reasoning_ms = ?,
                    status = 'completed',
                    route_snapshot = ?, rag_snapshot = ?,
                    pedagogy_snapshot = ?, updated_at = ?
                WHERE id = ? AND status = 'streaming' AND operation_id = ?
                  AND cancel_requested_at IS NULL
                """,
                (
                    assistant_message,
                    current.reasoning if reasoning is None else reasoning,
                    current.reasoning_ms if reasoning_ms is None else reasoning_ms,
                    _dump(route_snapshot),
                    _dump(rag_snapshot),
                    _dump(pedagogy_snapshot),
                    now,
                    turn_id,
                    operation_id,
                ),
            )
            if cursor.rowcount != 1:
                raise ValueError(f"Chat turn operation ownership lost: {turn_id}")
            thread_cursor = connection.execute(
                """
                UPDATE chat_threads
                SET learning_state = ?, active_operation_id = NULL,
                    active_operation_started_at = NULL, updated_at = ?,
                    version = version + 1
                WHERE id = ? AND status = 'active' AND active_operation_id = ?
                """,
                (_dump(learning_state), now, current.thread_id, operation_id),
            )
            if thread_cursor.rowcount != 1:
                raise ValueError(f"Chat operation ownership lost: {operation_id}")
            if supersede_parent_turn_id is not None:
                superseded = connection.execute(
                    """
                    UPDATE chat_turns
                    SET status = 'superseded', updated_at = ?
                    WHERE id = ? AND thread_id = ?
                      AND status IN ('interrupted', 'failed', 'cancelled')
                    """,
                    (now, supersede_parent_turn_id, current.thread_id),
                )
                if superseded.rowcount != 1:
                    raise ValueError(
                        f"Retry parent is not supersedable: {supersede_parent_turn_id}"
                    )
            if pedagogy_eval_run is not None:
                PedagogyEvalRepository.insert(
                    connection,
                    run=pedagogy_eval_run,
                    thread_id=current.thread_id,
                    turn_id=turn_id,
                    created_at=now,
                )
        completed = self.get_chat_turn(turn_id)
        if completed is None:
            raise ValueError(f"Chat turn not found after completion: {turn_id}")
        return completed

    def completed_answer_id(self, thread_id: str, turn_id: str) -> str | None:
        with self.database.connect() as connection:
            root = (thread_id, turn_id)
            row = completed_turns_by_root(connection, [root]).get(root)
        return str(row["id"]) if row else None

    def turn_status(self, turn_id: str) -> dict[str, Any] | None:
        """Read the recovery fields without materializing the turn's evidence or prompts."""
        with closing(self.database.connect()) as connection:
            row = connection.execute(
                """
                SELECT t.thread_id, t.status, t.operation_id, t.cancel_requested_at,
                       t.cancel_stage, t.cancel_reason, t.assistant_message,
                       h.archive_after_cancel_operation_id IS NOT NULL AS archive_pending
                FROM chat_turns t JOIN chat_threads h ON h.id = t.thread_id
                WHERE t.id = ?
                """, (turn_id,),
            ).fetchone()
        return dict(row) if row else None

    def get_chat_turn(self, turn_id: str) -> ChatTurn | None:
        with self.database.connect() as connection:
            row = connection.execute("SELECT * FROM chat_turns WHERE id = ?", (turn_id,)).fetchone()
        if row is None:
            return None
        return _chat_turn_from_row(row)

    def draft_context(self, thread_id: str) -> list[sqlite3.Row]:
        with self.database.connect() as connection:
            return connection.execute(
                "SELECT id, status, substr(user_message,1,101) AS prompt, "
                "substr(assistant_message,-600) AS answer FROM chat_turns "
                "WHERE thread_id = ? ORDER BY created_at DESC, id DESC LIMIT 4",
                (thread_id,),
            ).fetchall()

    def list_chat_turns(self, thread_id: str) -> list[ChatTurn]:
        with self.database.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM chat_turns WHERE thread_id = ? ORDER BY created_at, id",
                (thread_id,),
            ).fetchall()
        return [_chat_turn_from_row(row) for row in rows]

def _chat_turn_from_row(row: sqlite3.Row) -> ChatTurn:
    return ChatTurn(
        id=row["id"],
        thread_id=row["thread_id"],
        user_message=row["user_message"],
        assistant_message=row["assistant_message"],
        reasoning=row["reasoning"] or "",
        reasoning_ms=int(row["reasoning_ms"] or 0),
        status=row["status"],
        role=row["role"],
        mode=row["mode"],
        model=row["model"],
        route_snapshot=_load_object(row["route_snapshot"]),
        rag_snapshot=_load_object(row["rag_snapshot"]),
        pedagogy_snapshot=_load_object(row["pedagogy_snapshot"]),
        attachment_refs=_load_refs(row["attachment_refs"]),
        parent_turn_id=row["parent_turn_id"],
        operation_id=row["operation_id"],
        conversation_instruction=row["conversation_instruction"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        cancel_requested_at=row["cancel_requested_at"],
        cancel_stage=row["cancel_stage"],
        cancel_reason=row["cancel_reason"],
    )


def _load_refs(raw: Any) -> tuple[dict[str, Any], ...]:
    """Parse the durable attachment-ref list; malformed data degrades to empty."""

    try:
        value = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return ()
    if not isinstance(value, list):
        return ()
    return tuple(dict(item) for item in value if isinstance(item, dict))


def _chat_thread_from_row(row: sqlite3.Row) -> ChatThread:
    return ChatThread(
        id=row["id"],
        status=row["status"],
        settings_snapshot=_load_object(row["settings_snapshot"]),
        learning_state=_load_object(row["learning_state"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        archived_at=row["archived_at"],
        export_path=row["export_path"],
        active_operation_id=row["active_operation_id"],
        active_operation_started_at=row["active_operation_started_at"],
        archive_operation_id=row["archive_operation_id"],
        archive_started_at=row["archive_started_at"],
        archive_after_cancel_operation_id=row["archive_after_cancel_operation_id"],
        version=row["version"],
    )

def _require_active_thread(connection: sqlite3.Connection, thread_id: str) -> None:
    row = connection.execute(
        "SELECT status FROM chat_threads WHERE id = ?",
        (thread_id,),
    ).fetchone()
    if row is None or row["status"] != "active":
        raise ValueError(f"Chat thread is not writable: {thread_id}")
