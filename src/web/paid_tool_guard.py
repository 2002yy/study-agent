"""Explicit authorization and append-only call records for paid web tools.

DeepSeek Search/Fetch are billed independently from model tokens.  A feature
flag and request cap alone are not enough: every paid tool call also needs an
operator-supplied authorization id, and each admitted attempt is recorded in an
append-only JSONL audit log *before* it leaves the process.  Default deny: a
missing authorization id, missing cap, missing API key or unwritable audit log
refuses the call.  Records contain opaque hashes and outcome codes, never the
API key, query text or full target URL.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

AUDIT_SCHEMA = "paid-tool-call/1"
AUDIT_LOG_ENV = "WEB_PAID_TOOL_AUDIT_LOG"
_AUDIT_LOCK = threading.Lock()


def authorization(kind: str) -> tuple[str, str]:
    """Return ``(authorization_id, refusal_reason)`` for one tool kind."""

    raw = os.getenv(f"WEB_DEEPSEEK_{kind.upper()}_AUTHORIZATION_ID", "")
    value = raw.strip()
    if not value:
        return "", "authorization_missing"
    if len(value) > 128 or any(not ch.isprintable() for ch in value):
        return "", "authorization_invalid"
    return value, ""


def new_call_id() -> str:
    return uuid.uuid4().hex


def request_digest(payload: dict[str, Any]) -> str:
    canonical = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def audit_log_path() -> Path:
    override = os.getenv(AUDIT_LOG_ENV, "").strip()
    if override:
        return Path(override).expanduser()
    from src.application.runtime_repository import runtime_database_path

    return runtime_database_path().expanduser().parent / "paid_tool_calls.jsonl"


def _append(record: dict[str, Any]) -> None:
    path = audit_log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(
        {"schema": AUDIT_SCHEMA, **record},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    with _AUDIT_LOCK:
        with path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(line + "\n")
            handle.flush()
            os.fsync(handle.fileno())


def record_admitted(
    *,
    call_id: str,
    kind: str,
    authorization_id: str,
    request_digest: str,
    max_requests: int,
    used_after: int,
) -> None:
    _append({
        "event": "admitted",
        "call_id": call_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "kind": kind,
        "provider": "deepseek",
        "authorization_id": authorization_id,
        "request_digest": request_digest,
        "max_requests": int(max_requests),
        "used_after": int(used_after),
    })


def record_completed(
    *,
    call_id: str,
    kind: str,
    authorization_id: str,
    outcome: str,
    duration_ms: int,
) -> None:
    _append({
        "event": "completed",
        "call_id": call_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "kind": kind,
        "provider": "deepseek",
        "authorization_id": authorization_id,
        "outcome": outcome,
        "duration_ms": int(duration_ms),
    })
