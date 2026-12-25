"""SQLite runtime database and ordered schema migrations."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from src.infrastructure.sqlite.learning_semantic_schema import LEARNING_SEMANTIC_MIGRATION_V18
from src.infrastructure.sqlite.learning_truth_schema import LEARNING_TRUTH_MIGRATION_V17
from src.infrastructure.sqlite.interactive_state_schema import (
    INTERACTIVE_STATE_MIGRATION_V31,
)
from src.infrastructure.sqlite.research_authorization_schema import (
    RESEARCH_TIER_MIGRATION_V29,
)
from src.infrastructure.sqlite.research_event_schema import RESEARCH_EVENT_MIGRATION_V28
from src.infrastructure.sqlite.research_state_schema import RESEARCH_STATE_MIGRATION_V27
from src.infrastructure.sqlite.spend_settlement_schema import (
    LLM_SPEND_SETTLEMENT_MIGRATION_V30,
)

SCHEMA_VERSION = 34

MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        1,
        """
        CREATE TABLE runtime_meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE chat_threads (
            id TEXT PRIMARY KEY,
            status TEXT NOT NULL,
            settings_snapshot TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            version INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE chat_turns (
            id TEXT PRIMARY KEY,
            thread_id TEXT NOT NULL REFERENCES chat_threads(id),
            user_message TEXT NOT NULL,
            assistant_message TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT '',
            mode TEXT NOT NULL DEFAULT '',
            model TEXT NOT NULL DEFAULT '',
            route_snapshot TEXT NOT NULL DEFAULT '{}',
            rag_snapshot TEXT NOT NULL DEFAULT '{}',
            parent_turn_id TEXT REFERENCES chat_turns(id),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE INDEX idx_chat_turns_thread_created
            ON chat_turns(thread_id, created_at);

        CREATE TABLE group_threads (
            id TEXT PRIMARY KEY,
            status TEXT NOT NULL,
            title TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            archived_at TEXT,
            version INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE group_messages (
            id TEXT PRIMARY KEY,
            thread_id TEXT NOT NULL REFERENCES group_threads(id),
            speaker TEXT NOT NULL,
            content TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE INDEX idx_group_messages_thread_created
            ON group_messages(thread_id, created_at);

        CREATE TABLE news_runs (
            id TEXT PRIMARY KEY,
            query TEXT NOT NULL,
            stage TEXT NOT NULL,
            status TEXT NOT NULL,
            safe_mode INTEGER NOT NULL DEFAULT 0,
            items TEXT NOT NULL DEFAULT '[]',
            digest TEXT NOT NULL DEFAULT '',
            warnings TEXT NOT NULL DEFAULT '[]',
            group_thread_id TEXT REFERENCES group_threads(id),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE tool_runs (
            id TEXT PRIMARY KEY,
            tool_name TEXT NOT NULL,
            args TEXT NOT NULL DEFAULT '{}',
            args_hash TEXT NOT NULL,
            status TEXT NOT NULL,
            preview TEXT NOT NULL DEFAULT '{}',
            result TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE operations (
            id TEXT PRIMARY KEY,
            scope TEXT NOT NULL,
            owner_id TEXT,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """,
    ),
    (
        2,
        """
        ALTER TABLE chat_threads ADD COLUMN archived_at TEXT;
        ALTER TABLE chat_threads ADD COLUMN export_path TEXT NOT NULL DEFAULT '';
        ALTER TABLE chat_turns ADD COLUMN operation_id TEXT;
        ALTER TABLE chat_turns ADD COLUMN conversation_instruction TEXT NOT NULL DEFAULT '';

        CREATE INDEX idx_chat_threads_status_updated
            ON chat_threads(status, updated_at DESC);
        CREATE INDEX idx_chat_turns_operation
            ON chat_turns(operation_id);
        """,
    ),
    (
        3,
        """
        ALTER TABLE chat_threads ADD COLUMN active_operation_id TEXT;
        ALTER TABLE chat_threads ADD COLUMN active_operation_started_at TEXT;
        ALTER TABLE chat_threads ADD COLUMN archive_operation_id TEXT;
        ALTER TABLE chat_threads ADD COLUMN archive_started_at TEXT;

        UPDATE chat_turns
        SET status = 'interrupted'
        WHERE status IN ('pending', 'streaming');

        UPDATE chat_threads
        SET status = 'active'
        WHERE status = 'archiving';

        CREATE INDEX idx_chat_threads_active_operation
            ON chat_threads(active_operation_id);
        CREATE INDEX idx_chat_threads_archive_operation
            ON chat_threads(archive_operation_id);
        """,
    ),
    (
        4,
        """
        ALTER TABLE group_threads ADD COLUMN updated_at TEXT NOT NULL DEFAULT '';
        ALTER TABLE group_threads ADD COLUMN settings_snapshot TEXT NOT NULL DEFAULT '{}';
        ALTER TABLE group_threads ADD COLUMN active_operation_id TEXT;
        ALTER TABLE group_threads ADD COLUMN active_operation_started_at TEXT;
        ALTER TABLE group_threads ADD COLUMN unread_count INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE group_threads ADD COLUMN archive_operation_id TEXT;
        ALTER TABLE group_threads ADD COLUMN archive_started_at TEXT;
        ALTER TABLE group_threads ADD COLUMN export_path TEXT NOT NULL DEFAULT '';

        ALTER TABLE group_messages ADD COLUMN updated_at TEXT NOT NULL DEFAULT '';
        ALTER TABLE group_messages ADD COLUMN message_type TEXT NOT NULL DEFAULT 'chat';
        ALTER TABLE group_messages ADD COLUMN operation_id TEXT;
        ALTER TABLE group_messages ADD COLUMN error TEXT NOT NULL DEFAULT '';

        UPDATE group_threads SET updated_at = created_at WHERE updated_at = '';
        UPDATE group_messages SET updated_at = created_at WHERE updated_at = '';

        CREATE INDEX idx_group_threads_status_updated
            ON group_threads(status, updated_at DESC);
        CREATE INDEX idx_group_threads_active_operation
            ON group_threads(active_operation_id);
        CREATE INDEX idx_group_threads_archive_operation
            ON group_threads(archive_operation_id);
        CREATE INDEX idx_group_messages_operation
            ON group_messages(operation_id);
        """,
    ),
    (
        5,
        """
        ALTER TABLE group_threads ADD COLUMN last_read_message_id TEXT;

        CREATE INDEX idx_group_messages_thread_status
            ON group_messages(thread_id, status);
        """,
    ),
    (
        6,
        """
        ALTER TABLE news_runs ADD COLUMN source_block TEXT NOT NULL DEFAULT '';
        ALTER TABLE news_runs ADD COLUMN article_coverage TEXT NOT NULL DEFAULT '{}';
        ALTER TABLE news_runs ADD COLUMN discussion TEXT NOT NULL DEFAULT '';
        ALTER TABLE news_runs ADD COLUMN error TEXT NOT NULL DEFAULT '';
        ALTER TABLE news_runs ADD COLUMN version INTEGER NOT NULL DEFAULT 1;
        ALTER TABLE news_runs ADD COLUMN active_operation_id TEXT;
        ALTER TABLE news_runs ADD COLUMN active_operation_started_at TEXT;
        ALTER TABLE news_runs ADD COLUMN stage_started_at TEXT;
        ALTER TABLE news_runs ADD COLUMN completed_at TEXT;

        CREATE INDEX idx_news_runs_stage_updated
            ON news_runs(stage, updated_at DESC);
        CREATE INDEX idx_news_runs_active_operation
            ON news_runs(active_operation_id);
        """,
    ),
    (
        7,
        """
        ALTER TABLE tool_runs ADD COLUMN reason TEXT NOT NULL DEFAULT '';
        ALTER TABLE tool_runs ADD COLUMN elapsed_ms INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE tool_runs ADD COLUMN version INTEGER NOT NULL DEFAULT 1;
        ALTER TABLE tool_runs ADD COLUMN active_operation_id TEXT;
        ALTER TABLE tool_runs ADD COLUMN active_operation_started_at TEXT;
        ALTER TABLE tool_runs ADD COLUMN previewed_at TEXT;
        ALTER TABLE tool_runs ADD COLUMN completed_at TEXT;

        CREATE INDEX idx_tool_runs_status_updated
            ON tool_runs(status, updated_at DESC);
        CREATE INDEX idx_tool_runs_active_operation
            ON tool_runs(active_operation_id);
        """,
    ),
    (
        8,
        """
        ALTER TABLE chat_threads
            ADD COLUMN learning_state TEXT NOT NULL DEFAULT '{}';
        ALTER TABLE chat_turns
            ADD COLUMN pedagogy_snapshot TEXT NOT NULL DEFAULT '{}';
        """,
    ),
    (
        9,
        """
        CREATE TABLE web_lookup_runs (
            id TEXT PRIMARY KEY,
            query TEXT NOT NULL,
            status TEXT NOT NULL,
            items TEXT NOT NULL DEFAULT '[]',
            source_block TEXT NOT NULL DEFAULT '',
            warnings TEXT NOT NULL DEFAULT '[]',
            error TEXT NOT NULL DEFAULT '',
            version INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            completed_at TEXT
        );

        CREATE INDEX idx_web_lookup_runs_status_updated
            ON web_lookup_runs(status, updated_at DESC);
        """,
    ),
    (
        10,
        """
        CREATE TABLE memory_runs (
            id TEXT PRIMARY KEY,
            status TEXT NOT NULL,
            updates TEXT NOT NULL DEFAULT '[]',
            updates_hash TEXT NOT NULL,
            preview TEXT NOT NULL DEFAULT '{}',
            result TEXT NOT NULL DEFAULT '{}',
            reason TEXT NOT NULL DEFAULT '',
            active_operation_id TEXT,
            active_operation_started_at TEXT,
            previewed_at TEXT,
            completed_at TEXT,
            version INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE INDEX idx_memory_runs_status_updated
            ON memory_runs(status, updated_at DESC);
        CREATE INDEX idx_memory_runs_active_operation
            ON memory_runs(active_operation_id);
        """,
    ),
    (
        11,
        """
        CREATE TABLE rag_runs (
            id TEXT PRIMARY KEY,
            kind TEXT NOT NULL,
            status TEXT NOT NULL,
            request TEXT NOT NULL DEFAULT '{}',
            result TEXT NOT NULL DEFAULT '{}',
            error TEXT NOT NULL DEFAULT '',
            index_version INTEGER NOT NULL DEFAULT 0,
            version INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            completed_at TEXT
        );

        CREATE INDEX idx_rag_runs_kind_updated
            ON rag_runs(kind, updated_at DESC);
        CREATE INDEX idx_rag_runs_status_updated
            ON rag_runs(status, updated_at DESC);
        """,
    ),
    (
        12,
        """
        CREATE TABLE rag_index_states (
            index_path TEXT PRIMARY KEY,
            active_version INTEGER NOT NULL DEFAULT 0,
            staging_version INTEGER,
            status TEXT NOT NULL DEFAULT 'idle',
            document_count INTEGER NOT NULL DEFAULT 0,
            chunk_count INTEGER NOT NULL DEFAULT 0,
            error TEXT NOT NULL DEFAULT '',
            version INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT NOT NULL
        );

        CREATE INDEX idx_rag_index_states_status
            ON rag_index_states(status, updated_at DESC);
        """,
    ),
    (
        13,
        """
        CREATE TABLE pedagogy_eval_runs (
            id TEXT PRIMARY KEY,
            thread_id TEXT NOT NULL REFERENCES chat_threads(id),
            turn_id TEXT NOT NULL UNIQUE REFERENCES chat_turns(id),
            learner_input TEXT NOT NULL,
            objective TEXT NOT NULL DEFAULT '',
            protocol TEXT NOT NULL DEFAULT '',
            expected_concepts TEXT NOT NULL DEFAULT '[]',
            evidence TEXT NOT NULL DEFAULT '[]',
            deterministic_result TEXT NOT NULL DEFAULT '{}',
            semantic_result TEXT,
            confidence REAL NOT NULL DEFAULT 0,
            final_decision TEXT NOT NULL,
            reasons TEXT NOT NULL DEFAULT '[]',
            evaluator_version TEXT NOT NULL,
            prompt_version TEXT NOT NULL,
            schema_version TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE INDEX idx_pedagogy_eval_runs_thread_created
            ON pedagogy_eval_runs(thread_id, created_at DESC);
        CREATE INDEX idx_pedagogy_eval_runs_decision
            ON pedagogy_eval_runs(final_decision, created_at DESC);
        """,
    ),
    (
        14,
        """
        ALTER TABLE web_lookup_runs
            ADD COLUMN stage TEXT NOT NULL DEFAULT 'created';
        ALTER TABLE web_lookup_runs
            ADD COLUMN research_context TEXT NOT NULL DEFAULT '{}';
        ALTER TABLE web_lookup_runs
            ADD COLUMN query_attempts TEXT NOT NULL DEFAULT '[]';
        ALTER TABLE web_lookup_runs
            ADD COLUMN selected_sources TEXT NOT NULL DEFAULT '[]';
        ALTER TABLE web_lookup_runs
            ADD COLUMN rejected_sources TEXT NOT NULL DEFAULT '[]';
        ALTER TABLE web_lookup_runs
            ADD COLUMN provider_status TEXT NOT NULL DEFAULT '';
        ALTER TABLE web_lookup_runs
            ADD COLUMN stop_reason TEXT NOT NULL DEFAULT '';
        ALTER TABLE web_lookup_runs
            ADD COLUMN answer_confidence TEXT NOT NULL DEFAULT '';

        UPDATE web_lookup_runs
        SET stage = CASE status
            WHEN 'completed' THEN 'completed'
            WHEN 'failed' THEN 'failed'
            ELSE 'created'
        END;

        UPDATE web_lookup_runs
        SET selected_sources = items
        WHERE status = 'completed' AND items <> '[]';

        UPDATE web_lookup_runs
        SET provider_status = CASE
            WHEN status = 'failed' THEN 'provider_failed'
            WHEN items = '[]' THEN 'empty'
            ELSE 'found'
        END;

        UPDATE web_lookup_runs
        SET stop_reason = CASE
            WHEN status = 'failed' THEN 'providers_failed'
            WHEN items = '[]' THEN 'providers_returned_no_results'
            ELSE 'direct_results_found'
        END;

        CREATE INDEX idx_web_lookup_runs_stage_updated
            ON web_lookup_runs(stage, updated_at DESC);
        """,
    ),
    (
        15,
        """
        UPDATE web_lookup_runs
        SET stage = 'failed',
            status = 'failed',
            provider_status = 'unknown',
            stop_reason = 'legacy_run_interrupted',
            error = CASE
                WHEN error = '' THEN 'Web lookup was interrupted before staged recovery was available'
                ELSE error
            END,
            completed_at = COALESCE(completed_at, updated_at),
            version = version + 1
        WHERE status = 'running';
        """,
    ),
    (
        16,
        """
        CREATE TABLE provider_cache_entries (
            cache_key TEXT PRIMARY KEY,
            schema_version INTEGER NOT NULL,
            kind TEXT NOT NULL,
            repository TEXT NOT NULL,
            payload TEXT NOT NULL,
            immutable_refs TEXT NOT NULL DEFAULT '{}',
            provider_status TEXT NOT NULL DEFAULT '',
            budget TEXT NOT NULL DEFAULT '{}',
            reuse_class TEXT NOT NULL,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE INDEX idx_provider_cache_repository_kind_expiry
            ON provider_cache_entries(repository, kind, expires_at);
        CREATE INDEX idx_provider_cache_expiry
            ON provider_cache_entries(expires_at);
        """,
    ),
    (17, LEARNING_TRUTH_MIGRATION_V17),
    (18, LEARNING_SEMANTIC_MIGRATION_V18),
    (
        19,
        """
        ALTER TABLE pedagogy_eval_runs
            ADD COLUMN semantic_review_status TEXT NOT NULL DEFAULT 'legacy_unknown';
        ALTER TABLE pedagogy_eval_runs
            ADD COLUMN semantic_review_provider TEXT NOT NULL DEFAULT '';
        ALTER TABLE pedagogy_eval_runs
            ADD COLUMN semantic_review_data_categories TEXT NOT NULL DEFAULT '[]';
        """,
    ),
    (
        20,
        """
        ALTER TABLE chat_turns ADD COLUMN cancel_requested_at TEXT;
        ALTER TABLE chat_turns ADD COLUMN cancel_stage TEXT;
        ALTER TABLE chat_turns ADD COLUMN cancel_reason TEXT;
        """,
    ),
    (
        21,
        """
        ALTER TABLE chat_threads ADD COLUMN archive_after_cancel_operation_id TEXT;
        """,
    ),
    (
        22,
        """
        CREATE TABLE session_attachments (
            id TEXT PRIMARY KEY,
            thread_id TEXT NOT NULL,
            filename TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            mime_type TEXT NOT NULL DEFAULT '',
            size_bytes INTEGER NOT NULL,
            storage_path TEXT NOT NULL,
            status TEXT NOT NULL,
            stage_error TEXT NOT NULL DEFAULT '',
            stage_history TEXT NOT NULL DEFAULT '[]',
            retry_count INTEGER NOT NULL DEFAULT 0,
            promoted_rag_run_id TEXT NOT NULL DEFAULT '',
            external_calls TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            version INTEGER NOT NULL DEFAULT 1
        );

        CREATE INDEX idx_session_attachments_thread_status
            ON session_attachments(thread_id, status);
        CREATE INDEX idx_session_attachments_thread_hash
            ON session_attachments(thread_id, content_hash);
        """,
    ),
    (
        23,
        """
        ALTER TABLE web_lookup_runs ADD COLUMN owner_thread_id TEXT;
        ALTER TABLE web_lookup_runs ADD COLUMN parent_run_id TEXT;
        ALTER TABLE web_lookup_runs ADD COLUMN root_run_id TEXT;
        ALTER TABLE web_lookup_runs
            ADD COLUMN lineage_depth INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE web_lookup_runs ADD COLUMN create_request_id TEXT;

        UPDATE web_lookup_runs
        SET root_run_id = id
        WHERE root_run_id IS NULL OR root_run_id = '';

        UPDATE web_lookup_runs
        SET owner_thread_id = json_extract(research_context, '$.owner.thread_id')
        WHERE COALESCE(json_extract(research_context, '$.owner.thread_id'), '') <> ''
          AND EXISTS (
              SELECT 1 FROM chat_threads
              WHERE chat_threads.id = json_extract(
                  web_lookup_runs.research_context,
                  '$.owner.thread_id'
              )
          );

        CREATE INDEX idx_web_lookup_runs_thread_created
            ON web_lookup_runs(owner_thread_id, created_at DESC);
        CREATE INDEX idx_web_lookup_runs_parent
            ON web_lookup_runs(parent_run_id, created_at ASC);
        CREATE INDEX idx_web_lookup_runs_root
            ON web_lookup_runs(root_run_id, lineage_depth, created_at ASC);
        CREATE UNIQUE INDEX idx_web_lookup_runs_create_request
            ON web_lookup_runs(create_request_id)
            WHERE create_request_id IS NOT NULL;
        """,
    ),
    (
        24,
        """
        CREATE TABLE research_memory_threads (
            owner_thread_id TEXT PRIMARY KEY REFERENCES chat_threads(id),
            version INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE research_memory_revisions (
            revision_id TEXT PRIMARY KEY,
            owner_thread_id TEXT NOT NULL REFERENCES chat_threads(id),
            source_run_id TEXT NOT NULL REFERENCES web_lookup_runs(id),
            source_run_version INTEGER NOT NULL,
            state_digest TEXT NOT NULL,
            schema_version TEXT NOT NULL,
            generated_at TEXT NOT NULL,
            payload TEXT NOT NULL,
            UNIQUE(source_run_id, source_run_version)
        );

        CREATE INDEX idx_research_memory_thread_recent
            ON research_memory_revisions(
                owner_thread_id, generated_at DESC, revision_id DESC
            );
        """,
    ),
    (
        25,
        """
        ALTER TABLE chat_turns ADD COLUMN attachment_refs TEXT NOT NULL DEFAULT '[]';
        """,
    ),
    (
        26,
        """
        CREATE TABLE llm_spend_experiments (
            experiment_id TEXT PRIMARY KEY,
            cap_micros INTEGER NOT NULL,
            pricing_fingerprint TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE llm_spend_reservations (
            reservation_id INTEGER PRIMARY KEY AUTOINCREMENT,
            experiment_id TEXT NOT NULL,
            request_key TEXT NOT NULL,
            request_fingerprint TEXT NOT NULL,
            purpose TEXT NOT NULL DEFAULT '',
            model TEXT NOT NULL DEFAULT '',
            identity TEXT NOT NULL DEFAULT '',
            amount_micros INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(experiment_id, request_key)
        );

        CREATE INDEX idx_llm_spend_reservations_experiment
            ON llm_spend_reservations(experiment_id);
        """,
    ),
    # CL-M3 execution and read APIs are retired. Keep 27–29 byte-for-byte
    # as historical migrations: version numbers are permanent and existing
    # databases (including pre-30 settlement fixtures) must upgrade unchanged.
    (27, RESEARCH_STATE_MIGRATION_V27),
    # 28 is the durable research event log: the cursor a reconnecting client uses to
    # learn what it missed while it was away.
    (28, RESEARCH_EVENT_MIGRATION_V28),
    # 29 is QD-3d's termination and authorisation: the cancellation timestamp, the
    # in-flight call count, and the tier-upgrade request/authorisation tables.
    (29, RESEARCH_TIER_MIGRATION_V29),
    # 30 is CL-M3-S1's settlement audit: what was later learned about each send. It
    # appends observations and never moves money - the reservation tables are untouched
    # (see the contract's §12 and the module docstring for the epoch watermark).
    (30, LLM_SPEND_SETTLEMENT_MIGRATION_V30),
    # 31 is the interactive-UI state snapshot: the host-owned record of where a
    # learner left a generated document, keyed by component id so a restore can
    # refuse state that belongs to a different revision.
    (31, INTERACTIVE_STATE_MIGRATION_V31),
    # Turn ownership also exists on legacy runs without an owner_thread_id.
    # A malformed historical context must not prevent the whole database opening.
    (
        32,
        """
        CREATE INDEX idx_web_lookup_runs_turn ON web_lookup_runs(
            json_extract(research_context, '$.owner.turn_id'), created_at DESC
        ) WHERE json_valid(research_context);
        """,
    ),
    # 33 stores the model's own reasoning alongside the assistant answer so the
    # collapsible thinking block can be restored after reload. Display-only:
    # never sent back to the model, cited or treated as published answer text.
    (
        33,
        """
        ALTER TABLE chat_turns ADD COLUMN reasoning TEXT NOT NULL DEFAULT '';
        ALTER TABLE chat_turns ADD COLUMN reasoning_ms INTEGER NOT NULL DEFAULT 0;
        """,
    ),
    # 34 mirrors the display-only reasoning block on group messages.
    (
        34,
        """
        ALTER TABLE group_messages ADD COLUMN reasoning TEXT NOT NULL DEFAULT '';
        ALTER TABLE group_messages ADD COLUMN reasoning_ms INTEGER NOT NULL DEFAULT 0;
        """,
    ),
)


class RuntimeDatabase:
    def __init__(self, path: Path | str):
        self.path = Path(path)

    def connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=30.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 30000")
        return connection

    def initialize(self) -> None:
        with self.connect() as connection:
            apply_migrations(connection)


def schema_version(connection: sqlite3.Connection) -> int:
    meta_exists = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'runtime_meta'"
    ).fetchone()
    if meta_exists is None:
        return 0
    row = connection.execute(
        "SELECT value FROM runtime_meta WHERE key = 'schema_version'"
    ).fetchone()
    return int(row[0]) if row else 0


def apply_migrations(
    connection: sqlite3.Connection,
    *,
    after_statement: Callable[[int, int], None] | None = None,
) -> None:
    _ensure_migration_ledger(connection)
    current = schema_version(connection)
    if current > SCHEMA_VERSION:
        raise RuntimeError(
            f"Runtime database schema {current} is newer than supported {SCHEMA_VERSION}"
        )
    for version, sql in MIGRATIONS:
        # An up-to-date reader must not contend with an active research writer.
        # Recheck under the lock below for concurrently pending upgrades.
        if version <= current:
            continue
        try:
            connection.execute("BEGIN IMMEDIATE")
            current = schema_version(connection)
            if version <= current:
                connection.commit()
                continue
            started_at = _utc_now()
            connection.execute(
                """
                INSERT OR REPLACE INTO runtime_migrations(
                    version, status, started_at, completed_at, error
                ) VALUES (?, 'applying', ?, NULL, '')
                """,
                (version, started_at),
            )
            for index, statement in enumerate(_migration_statements(sql)):
                connection.execute(statement)
                if after_statement is not None:
                    after_statement(version, index)
            connection.execute(
                "INSERT OR REPLACE INTO runtime_meta(key, value) VALUES('schema_version', ?)",
                (str(version),),
            )
            connection.execute(
                """
                UPDATE runtime_migrations
                SET status = 'completed', completed_at = ?, error = ''
                WHERE version = ?
                """,
                (_utc_now(), version),
            )
            connection.commit()
            current = version
        except Exception as exc:
            connection.rollback()
            connection.execute(
                """
                INSERT OR REPLACE INTO runtime_migrations(
                    version, status, started_at, completed_at, error
                ) VALUES (?, 'failed', ?, ?, ?)
                """,
                (version, _utc_now(), _utc_now(), str(exc)),
            )
            connection.commit()
            raise


def _ensure_migration_ledger(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS runtime_migrations (
            version INTEGER PRIMARY KEY,
            status TEXT NOT NULL,
            started_at TEXT NOT NULL,
            completed_at TEXT,
            error TEXT NOT NULL DEFAULT ''
        )
        """
    )
    connection.commit()


def _migration_statements(sql: str) -> list[str]:
    statements: list[str] = []
    buffer = ""
    for line in sql.splitlines():
        buffer = f"{buffer}\n{line}" if buffer else line
        if sqlite3.complete_statement(buffer):
            statement = buffer.strip()
            if statement:
                statements.append(statement)
            buffer = ""
    if buffer.strip():
        raise RuntimeError("Migration contains an incomplete SQL statement")
    return statements


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
