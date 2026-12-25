"""Inspect and prune persisted model reasoning without touching answers.

Reasoning is display-only metadata on chat turns and group messages. Clearing
or retaining it never deletes a conversation row, answer text, citation or
research record.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
from typing import Any

from src.infrastructure.sqlite.database import RuntimeDatabase

_REASONING_BYTES = "COALESCE(SUM(LENGTH(CAST(reasoning AS BLOB))), 0)"


def _file_bytes(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def reasoning_storage_stats(database: RuntimeDatabase) -> dict[str, Any]:
    """Count stored reasoning rows and estimate their byte share."""

    database.initialize()
    connection = database.connect()
    try:
        chat = connection.execute(
            f"""
            SELECT COUNT(*) AS count, {_REASONING_BYTES} AS bytes,
                   MIN(created_at) AS oldest
            FROM chat_turns WHERE reasoning <> ''
            """
        ).fetchone()
        group = connection.execute(
            f"""
            SELECT COUNT(*) AS count, {_REASONING_BYTES} AS bytes,
                   MIN(created_at) AS oldest
            FROM group_messages WHERE reasoning <> ''
            """
        ).fetchone()
    finally:
        connection.close()
    oldest_values = [
        value for value in (chat["oldest"], group["oldest"]) if value
    ]
    path = database.path
    return {
        "chat_turns": int(chat["count"] or 0),
        "group_messages": int(group["count"] or 0),
        "chat_reasoning_bytes": int(chat["bytes"] or 0),
        "group_reasoning_bytes": int(group["bytes"] or 0),
        "reasoning_bytes": int(chat["bytes"] or 0) + int(group["bytes"] or 0),
        "database_bytes": _file_bytes(path) + _file_bytes(Path(f"{path}-wal")),
        "oldest_created_at": min(oldest_values) if oldest_values else None,
    }


def clear_reasoning(
    database: RuntimeDatabase, *, before: str | None = None
) -> dict[str, Any]:
    """Clear reasoning fields, optionally only rows created before ``before``.

    Answer content, citations, turn rows and group message rows are preserved.
    """

    database.initialize()
    cutoff_sql = "" if before is None else " AND created_at < ?"
    params: tuple[Any, ...] = () if before is None else (before,)
    connection = database.connect()
    try:
        chat_row = connection.execute(
            f"""
            SELECT COUNT(*) AS count, {_REASONING_BYTES} AS bytes
            FROM chat_turns WHERE reasoning <> ''{cutoff_sql}
            """,
            params,
        ).fetchone()
        group_row = connection.execute(
            f"""
            SELECT COUNT(*) AS count, {_REASONING_BYTES} AS bytes
            FROM group_messages WHERE reasoning <> ''{cutoff_sql}
            """,
            params,
        ).fetchone()
        connection.execute(
            f"""
            UPDATE chat_turns SET reasoning = '', reasoning_ms = 0
            WHERE reasoning <> ''{cutoff_sql}
            """,
            params,
        )
        connection.execute(
            f"""
            UPDATE group_messages SET reasoning = '', reasoning_ms = 0
            WHERE reasoning <> ''{cutoff_sql}
            """,
            params,
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
    chat_bytes = int(chat_row["bytes"] or 0)
    group_bytes = int(group_row["bytes"] or 0)
    return {
        "chat_turns_cleared": int(chat_row["count"] or 0),
        "group_messages_cleared": int(group_row["count"] or 0),
        "bytes_cleared": chat_bytes + group_bytes,
    }


def apply_reasoning_retention(
    database: RuntimeDatabase,
    retention_days: int,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Clear reasoning older than ``retention_days``; 0 or less keeps forever."""

    if type(retention_days) is not int or retention_days <= 0:
        return {
            "chat_turns_cleared": 0,
            "group_messages_cleared": 0,
            "bytes_cleared": 0,
        }
    cutoff = (
        (now or datetime.now(timezone.utc)) - timedelta(days=retention_days)
    ).isoformat()
    return clear_reasoning(database, before=cutoff)


def reclaim_reasoning_space(database: RuntimeDatabase) -> bool:
    """Best-effort VACUUM after an explicit clear; failure never undoes the clear."""

    connection = database.connect()
    try:
        connection.isolation_level = None
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        connection.execute("VACUUM")
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        return True
    except sqlite3.Error:
        return False
    finally:
        connection.close()
