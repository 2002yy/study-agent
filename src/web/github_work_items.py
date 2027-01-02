"""Bounded GitHub pull request, issue, checks, and CI-log research.

The service is read-only. It pins mutable refs through ``GitHubHistoryService``,
keeps Provider failures explicit, bounds every collection, and redacts common
credential forms from workflow logs before returning them to a model or API.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import re
import time
from typing import Any, Callable
from urllib.error import HTTPError
from urllib.parse import quote

from src.env_config import env_int as _env_int
from src.repositories.provider_cache_repository import (
    ProviderCacheRepository,
    provider_cache_key,
)
from src.web.github_history import GitHubHistoryService
from src.web.github_reader import (
    _api,
    _request_json,
    _request_text,
    _target_or_failure,
)

_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_SECRET_PATTERNS = (
    re.compile(r"(?i)(authorization:\s*(?:bearer|token)\s+)[^\s]+"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"(?i)([\"']?(?:token|api[_-]?key|secret)[\"']?\s*[:=]\s*[\"'])[^\"'\s]+"),
)


def _http_error(exc: HTTPError) -> str:
    if exc.code == 404:
        return "not_found"
    if exc.code in {401, 403}:
        return "unavailable"
    if exc.code == 422:
        return "invalid"
    return f"github_http_{exc.code}"


def _actor(value: Any) -> dict[str, Any]:
    item = value if isinstance(value, dict) else {}
    return {
        "login": str(item.get("login") or ""),
        "id": int(item.get("id") or 0),
        "type": str(item.get("type") or ""),
        "url": str(item.get("html_url") or ""),
    }


def _bounded_text(value: Any, *, max_chars: int = 8_000) -> tuple[str, bool]:
    text = str(value or "")
    limit = max(0, int(max_chars))
    return text[:limit], len(text) > limit


def _provider_error(operation: str, error: str) -> dict[str, str]:
    return {"operation": operation, "error": error}


def _interrupted_read(value: dict[str, Any]) -> bool:
    # _safe_json records the exception type on transport failures, including
    # in older persistent entries. HTTP responses and budget stops are distinct.
    # A PR can contain partial checks even when checks.ok is true.
    for result in (value, value.get("checks")):
        if not isinstance(result, dict):
            continue
        for error in result.get("provider_errors") or ():
            if isinstance(error, dict) and str(error.get("error")).startswith((
                "URLError:", "TimeoutError:", "ConnectionResetError:", "RemoteDisconnected:",
                "SSLEOFError:", "IncompleteRead:",
            )):
                return True
    return False


@dataclass(frozen=True)
class GitHubWorkItemBudget:
    max_files: int = 50
    max_patch_chars: int = 120_000
    max_comments: int = 100
    max_reviews: int = 100
    max_events: int = 100
    max_runs: int = 20
    max_checks: int = 100
    max_jobs: int = 100
    max_log_chars: int = 40_000
    max_log_lines: int = 400

    @classmethod
    def from_env(cls) -> "GitHubWorkItemBudget":
        return cls(
            max_files=_env_int("GITHUB_PR_MAX_FILES", 50, minimum=1, maximum=100),
            max_patch_chars=_env_int(
                "GITHUB_PR_MAX_PATCH_CHARS", 120_000, minimum=1_000, maximum=1_000_000
            ),
            max_comments=_env_int("GITHUB_ITEM_MAX_COMMENTS", 100, minimum=1, maximum=100),
            max_reviews=_env_int("GITHUB_PR_MAX_REVIEWS", 100, minimum=1, maximum=100),
            max_events=_env_int("GITHUB_ISSUE_MAX_EVENTS", 100, minimum=1, maximum=100),
            max_runs=_env_int("GITHUB_CHECKS_MAX_RUNS", 20, minimum=1, maximum=100),
            max_checks=_env_int("GITHUB_CHECKS_MAX_CHECKS", 100, minimum=1, maximum=100),
            max_jobs=_env_int("GITHUB_CHECKS_MAX_JOBS", 100, minimum=1, maximum=300),
            max_log_chars=_env_int(
                "GITHUB_CI_LOG_MAX_CHARS", 40_000, minimum=1_000, maximum=200_000
            ),
            max_log_lines=_env_int(
                "GITHUB_CI_LOG_MAX_LINES", 400, minimum=20, maximum=2_000
            ),
        )

    def to_dict(self) -> dict[str, int]:
        return asdict(self)


class GitHubWorkItemPrimitives:
    """Shared transport, cache, evidence conversion and redacted CI-log reading."""

    def __init__(
        self,
        history_service: GitHubHistoryService | None = None,
        *,
        request_json: Callable[..., Any] | None = None,
        request_text: Callable[..., str] | None = None,
        request_graphql: Callable[[str, dict[str, Any]], Any] | None = None,
        cache_repository: ProviderCacheRepository | None = None,
    ) -> None:
        self.history_service = history_service or GitHubHistoryService()
        self.request_json = request_json or _request_json
        self.request_text = request_text or _request_text
        self.request_graphql = request_graphql or getattr(
            self.history_service, "request_graphql", None
        )
        self.cache_repository = cache_repository
        self._cache: dict[str, tuple[float, dict[str, Any]]] = {}

    @staticmethod
    def _persistent_cache_identity(key: str) -> tuple[str, str, str]:
        parts = key.split(":", 2)
        raw_kind = parts[0]
        kind = {
            "checks": "checks",
            "checks-v2": "checks",
            "pr": "work-item",
            "pr-v2": "work-item",
            "issue": "work-item",
            "issue-v2": "work-item",
            "ci-log": "ci-log",
        }.get(raw_kind, raw_kind)
        repository = parts[1].lower() if len(parts) > 1 else ""
        stable_key = provider_cache_key(
            kind=kind,
            repository=repository,
            request={"cache_scope": key},
        )
        return stable_key, kind, repository

    _target = staticmethod(_target_or_failure)

    def _cache_get(self, key: str) -> dict[str, Any] | None:
        ttl = _env_int(
            "GITHUB_WORK_ITEM_CACHE_TTL_SECONDS", 300, minimum=0, maximum=86_400
        )
        if ttl <= 0:
            return None
        item = self._cache.get(key)
        if item is not None and item[0] >= time.monotonic():
            return {**item[1], "cache_hit": True}
        if item is not None:
            self._cache.pop(key, None)
        if self.cache_repository is None:
            return None
        stable_key, kind, _ = self._persistent_cache_identity(key)
        # Checks are safe to reuse because their key is built only after the
        # requested ref has been resolved to a commit SHA. Moving work items
        # remain memory-only until their immutable refs are re-resolved.
        if kind != "checks":
            return None
        entry = self.cache_repository.get(stable_key)
        if entry is None or _interrupted_read(entry.payload):
            return None
        return {
            **entry.payload,
            "cache_hit": True,
            "cache_mode": "persistent",
            "cache_schema_version": entry.schema_version,
        }

    def _cache_put(self, key: str, value: dict[str, Any]) -> dict[str, Any]:
        # Return the useful partial evidence now. Only an explicit new read
        # may spend another request budget recovering the interrupted pages.
        if _interrupted_read(value):
            return {**value, "cache_hit": False}
        ttl = _env_int(
            "GITHUB_WORK_ITEM_CACHE_TTL_SECONDS", 300, minimum=0, maximum=86_400
        )
        if ttl > 0 and value.get("status") not in {"unavailable", "failed"}:
            self._cache[key] = (time.monotonic() + ttl, dict(value))
            if self.cache_repository is not None:
                stable_key, kind, repository = self._persistent_cache_identity(key)
                commit_sha = str(value.get("commit_sha") or "")
                if kind == "checks" and re.fullmatch(r"[0-9a-fA-F]{40}", commit_sha):
                    provider_status = str(value.get("provider_status") or "complete")
                    reuse_class = "partial" if provider_status == "partial" else "complete"
                    budget = value.get("provider_request_budget") or value.get("budget") or {}
                    self.cache_repository.put(
                        cache_key=stable_key,
                        kind=kind,
                        repository=repository,
                        payload=dict(value),
                        immutable_refs={"commit_sha": commit_sha.lower()},
                        provider_status=provider_status,
                        budget=budget if isinstance(budget, dict) else {},
                        reuse_class=reuse_class,
                        ttl_seconds=ttl,
                    )
        return {**value, "cache_hit": False}

    def _json(self, url: str, *, max_bytes: int = 8_000_000) -> Any:
        return self.request_json(url, max_bytes=max_bytes)

    def _text(self, url: str, *, max_bytes: int) -> str:
        return self.request_text(url, max_bytes=max_bytes)

    def _safe_json(
        self, operation: str, url: str, *, max_bytes: int = 8_000_000
    ) -> tuple[Any | None, dict[str, str] | None]:
        try:
            return self._json(url, max_bytes=max_bytes), None
        except HTTPError as exc:
            return None, _provider_error(operation, _http_error(exc))
        except Exception as exc:
            return None, _provider_error(operation, f"{type(exc).__name__}: {exc}")

    def _patch_file(
        self, item: dict[str, Any], *, patch_budget: int
    ) -> dict[str, Any]:
        patch = str(item.get("patch") or "")
        limit = max(0, int(patch_budget))
        excerpt = patch[:limit]
        return {
            "filename": str(item.get("filename") or ""),
            "previous_filename": str(item.get("previous_filename") or ""),
            "status": str(item.get("status") or ""),
            "additions": int(item.get("additions") or 0),
            "deletions": int(item.get("deletions") or 0),
            "changes": int(item.get("changes") or 0),
            "sha": str(item.get("sha") or ""),
            "blob_url": str(item.get("blob_url") or ""),
            "raw_url": str(item.get("raw_url") or ""),
            "contents_url": str(item.get("contents_url") or ""),
            "patch": excerpt,
            "patch_truncated": len(patch) > len(excerpt),
            "hunks": self.history_service.patch_hunks(excerpt),
        }

    @staticmethod
    def _review(item: dict[str, Any]) -> dict[str, Any]:
        body, truncated = _bounded_text(item.get("body"), max_chars=8_000)
        return {
            "id": int(item.get("id") or 0),
            "node_id": str(item.get("node_id") or ""),
            "state": str(item.get("state") or ""),
            "body": body,
            "body_truncated": truncated,
            "submitted_at": str(item.get("submitted_at") or ""),
            "commit_sha": str(item.get("commit_id") or ""),
            "author_association": str(item.get("author_association") or ""),
            "url": str(item.get("html_url") or ""),
            "user": _actor(item.get("user")),
        }

    @staticmethod
    def _comment(item: dict[str, Any], *, inline: bool = False) -> dict[str, Any]:
        body, truncated = _bounded_text(item.get("body"), max_chars=8_000)
        result: dict[str, Any] = {
            "id": int(item.get("id") or 0),
            "node_id": str(item.get("node_id") or ""),
            "body": body,
            "body_truncated": truncated,
            "created_at": str(item.get("created_at") or ""),
            "updated_at": str(item.get("updated_at") or ""),
            "author_association": str(item.get("author_association") or ""),
            "url": str(item.get("html_url") or ""),
            "user": _actor(item.get("user")),
        }
        if inline:
            result.update(
                {
                    "path": str(item.get("path") or ""),
                    "line": int(item.get("line") or 0),
                    "side": str(item.get("side") or ""),
                    "start_line": int(item.get("start_line") or 0),
                    "start_side": str(item.get("start_side") or ""),
                    "position": int(item.get("position") or 0),
                    "original_line": int(item.get("original_line") or 0),
                    "commit_sha": str(item.get("commit_id") or ""),
                    "original_commit_sha": str(item.get("original_commit_id") or ""),
                    "in_reply_to_id": int(item.get("in_reply_to_id") or 0),
                    "diff_hunk": _bounded_text(
                        item.get("diff_hunk"), max_chars=4_000
                    )[0],
                }
            )
        return result

    @staticmethod
    def _check_run(item: dict[str, Any]) -> dict[str, Any]:
        output = item.get("output") if isinstance(item.get("output"), dict) else {}
        summary, summary_truncated = _bounded_text(
            output.get("summary"), max_chars=6_000
        )
        text, text_truncated = _bounded_text(output.get("text"), max_chars=6_000)
        app = item.get("app") if isinstance(item.get("app"), dict) else {}
        return {
            "id": int(item.get("id") or 0),
            "name": str(item.get("name") or ""),
            "status": str(item.get("status") or ""),
            "conclusion": str(item.get("conclusion") or ""),
            "started_at": str(item.get("started_at") or ""),
            "completed_at": str(item.get("completed_at") or ""),
            "details_url": str(item.get("details_url") or ""),
            "external_id": str(item.get("external_id") or ""),
            "app": {
                "id": int(app.get("id") or 0),
                "name": str(app.get("name") or ""),
                "slug": str(app.get("slug") or ""),
            },
            "output": {
                "title": str(output.get("title") or ""),
                "summary": summary,
                "summary_truncated": summary_truncated,
                "text": text,
                "text_truncated": text_truncated,
                "annotations_count": int(output.get("annotations_count") or 0),
            },
        }

    @staticmethod
    def _workflow_run(item: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": int(item.get("id") or 0),
            "name": str(item.get("name") or ""),
            "display_title": str(item.get("display_title") or ""),
            "event": str(item.get("event") or ""),
            "status": str(item.get("status") or ""),
            "conclusion": str(item.get("conclusion") or ""),
            "workflow_id": int(item.get("workflow_id") or 0),
            "run_number": int(item.get("run_number") or 0),
            "run_attempt": int(item.get("run_attempt") or 0),
            "head_branch": str(item.get("head_branch") or ""),
            "head_sha": str(item.get("head_sha") or ""),
            "created_at": str(item.get("created_at") or ""),
            "updated_at": str(item.get("updated_at") or ""),
            "run_started_at": str(item.get("run_started_at") or ""),
            "url": str(item.get("html_url") or ""),
            "jobs_url": str(item.get("jobs_url") or ""),
            "logs_url": str(item.get("logs_url") or ""),
            "artifacts_url": str(item.get("artifacts_url") or ""),
            "actor": _actor(item.get("actor")),
            "triggering_actor": _actor(item.get("triggering_actor")),
        }

    @staticmethod
    def _job(item: dict[str, Any]) -> dict[str, Any]:
        steps = []
        for raw in item.get("steps", []):
            if not isinstance(raw, dict):
                continue
            steps.append(
                {
                    "name": str(raw.get("name") or ""),
                    "number": int(raw.get("number") or 0),
                    "status": str(raw.get("status") or ""),
                    "conclusion": str(raw.get("conclusion") or ""),
                    "started_at": str(raw.get("started_at") or ""),
                    "completed_at": str(raw.get("completed_at") or ""),
                }
            )
        runner = item.get("runner_group_id")
        return {
            "id": int(item.get("id") or 0),
            "run_id": int(item.get("run_id") or 0),
            "name": str(item.get("name") or ""),
            "status": str(item.get("status") or ""),
            "conclusion": str(item.get("conclusion") or ""),
            "started_at": str(item.get("started_at") or ""),
            "completed_at": str(item.get("completed_at") or ""),
            "head_sha": str(item.get("head_sha") or ""),
            "url": str(item.get("html_url") or ""),
            "runner_name": str(item.get("runner_name") or ""),
            "runner_group_id": int(runner or 0),
            "labels": [str(value) for value in item.get("labels", [])],
            "steps": steps,
        }

    @staticmethod
    def _redact_log(text: str) -> str:
        sanitized_lines: list[str] = []
        for line in _ANSI.sub("", str(text or "").replace("\r\n", "\n")).splitlines():
            if "::add-mask::" in line:
                prefix = line.split("::add-mask::", 1)[0]
                sanitized_lines.append(f"{prefix}::add-mask::***")
                continue
            sanitized = line
            for pattern in _SECRET_PATTERNS:
                if pattern.groups:
                    sanitized = pattern.sub(r"\1***", sanitized)
                else:
                    sanitized = pattern.sub("***", sanitized)
            sanitized_lines.append(sanitized)
        return "\n".join(sanitized_lines)

    def ci_logs(
        self,
        repo_url: str,
        job_id: int,
        *,
        max_chars: int | None = None,
        max_lines: int | None = None,
    ) -> dict[str, Any]:
        target, failure = self._target(repo_url)
        if failure is not None or target is None:
            return failure or {"ok": False, "status": "invalid"}
        safe_job_id = int(job_id)
        if safe_job_id <= 0:
            return {"ok": False, "status": "invalid", "error": "invalid_workflow_job_id"}
        budget = GitHubWorkItemBudget.from_env()
        char_limit = max(
            1_000, min(int(max_chars or budget.max_log_chars), 200_000)
        )
        line_limit = max(20, min(int(max_lines or budget.max_log_lines), 2_000))
        cache_key = f"ci-log:{target.repository}:{safe_job_id}:{char_limit}:{line_limit}"
        cached = self._cache_get(cache_key)
        if cached is not None:
            return cached

        job_payload, job_error = self._safe_json(
            "workflow_job",
            _api(
                f"/repos/{quote(target.owner)}/{quote(target.repo)}"
                f"/actions/jobs/{safe_job_id}"
            ),
        )
        if not isinstance(job_payload, dict):
            return self._cache_put(
                cache_key,
                {
                    "ok": False,
                    "status": job_error["error"] if job_error else "failed",
                    "repository": target.repository,
                    "job_id": safe_job_id,
                    "error": "github_workflow_job_unavailable",
                    "provider_errors": [job_error] if job_error else [],
                },
            )
        try:
            raw = self._text(
                _api(
                    f"/repos/{quote(target.owner)}/{quote(target.repo)}"
                    f"/actions/jobs/{safe_job_id}/logs"
                ),
                max_bytes=max(char_limit * 8, 100_000),
            )
        except HTTPError as exc:
            return self._cache_put(
                cache_key,
                {
                    "ok": False,
                    "status": _http_error(exc),
                    "repository": target.repository,
                    "job_id": safe_job_id,
                    "error": f"github_http_{exc.code}",
                },
            )
        except Exception as exc:
            return self._cache_put(
                cache_key,
                {
                    "ok": False,
                    "status": "unavailable",
                    "repository": target.repository,
                    "job_id": safe_job_id,
                    "error": f"{type(exc).__name__}: {exc}",
                },
            )

        sanitized = self._redact_log(raw)
        all_lines = sanitized.splitlines()
        selected_lines = all_lines[-line_limit:]
        excerpt = "\n".join(selected_lines)
        chars_truncated = len(excerpt) > char_limit
        if chars_truncated:
            excerpt = excerpt[-char_limit:]
        job = self._job(job_payload)
        result = {
            "ok": True,
            "status": "resolved",
            "repository": target.repository,
            "job_id": safe_job_id,
            "run_id": int(job.get("run_id") or 0),
            "head_sha": str(job.get("head_sha") or ""),
            "job": job,
            "log": excerpt,
            "line_count": len(selected_lines),
            "provider_line_count": len(all_lines),
            "truncated": len(all_lines) > line_limit or chars_truncated,
            "redacted": True,
            "budget": {"max_chars": char_limit, "max_lines": line_limit},
        }
        return self._cache_put(cache_key, result)
