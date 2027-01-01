"""Bounded GitHub repository snapshots for cross-file source analysis.

A snapshot is not a local git checkout. It records one repository ref, resolves
that moving ref to an immutable commit SHA, obtains a recursive tree, ranks text
files against the current research query, and fetches a bounded set of blobs.
"""

from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from http.client import HTTPException
from pathlib import PurePosixPath
from typing import Any
from urllib.error import HTTPError
from urllib.parse import quote

from src.env_config import env_int as _env_int
from src.web.github_history import GitHubHistoryService
from src.web.github_reader import (
    GitHubTarget,
    _api,
    _query_tokens as _tokens,
    _request_json,
    _text_path,
    parse_github_url,
)

_EXCLUDED_PARTS = {
    ".git",
    ".next",
    ".nuxt",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "__pycache__",
    "build",
    "coverage",
    "dist",
    "generated",
    "node_modules",
    "target",
    "vendor",
}
_LOW_VALUE_SUFFIXES = (
    ".lock",
    ".map",
    ".min.css",
    ".min.js",
    ".snap",
)
_PRIORITY_NAMES = {
    "readme.md",
    "pyproject.toml",
    "package.json",
    "requirements.txt",
    "cargo.toml",
    "go.mod",
    "dockerfile",
    "makefile",
    "compose.yaml",
    "docker-compose.yml",
}
_SOURCE_DIRS = {
    "app",
    "backend",
    "cmd",
    "frontend",
    "lib",
    "server",
    "src",
    "tests",
}


@dataclass(frozen=True)
class GitHubSnapshotBudget:
    max_files: int = 24
    max_file_chars: int = 12000
    max_total_chars: int = 120000
    max_tree_entries: int = 100000

    @classmethod
    def from_env(cls) -> "GitHubSnapshotBudget":
        return cls(
            max_files=_env_int(
                "GITHUB_SNAPSHOT_MAX_FILES", 24, minimum=1, maximum=100
            ),
            max_file_chars=_env_int(
                "GITHUB_SNAPSHOT_MAX_FILE_CHARS",
                12000,
                minimum=1000,
                maximum=50000,
            ),
            max_total_chars=_env_int(
                "GITHUB_SNAPSHOT_MAX_TOTAL_CHARS",
                120000,
                minimum=5000,
                maximum=500000,
            ),
            max_tree_entries=_env_int(
                "GITHUB_SNAPSHOT_MAX_TREE_ENTRIES",
                100000,
                minimum=1000,
                maximum=100000,
            ),
        )

    def to_dict(self) -> dict[str, int]:
        return asdict(self)


@dataclass(frozen=True)
class SnapshotCandidate:
    path: str
    sha: str
    size: int
    score: int


def _is_excluded(path: str) -> bool:
    normalized = path.casefold()
    parts = {part.casefold() for part in PurePosixPath(path).parts}
    if parts & _EXCLUDED_PARTS:
        return True
    return normalized.endswith(_LOW_VALUE_SUFFIXES)


def _path_score(path: str, query_tokens: tuple[str, ...]) -> int:
    lowered = path.casefold()
    name = PurePosixPath(lowered).name
    parts = set(PurePosixPath(lowered).parts)
    score = 0
    if name in _PRIORITY_NAMES:
        score += 45
    if parts & _SOURCE_DIRS:
        score += 12
    if name.startswith("test_") or name.endswith((".test.ts", ".test.tsx", ".spec.ts")):
        score += 4
    for token in query_tokens:
        if token in name:
            score += 30
        elif token in lowered:
            score += 10
    depth = len(PurePosixPath(path).parts)
    score += max(0, 6 - depth)
    return score


def _decode_blob(payload: dict[str, Any]) -> str:
    if str(payload.get("encoding") or "").lower() != "base64":
        return str(payload.get("content") or "")
    raw = str(payload.get("content") or "")
    if not raw:
        return ""
    try:
        return base64.b64decode(raw, validate=False).decode(
            "utf-8", errors="replace"
        )
    except Exception:
        return ""


class GitHubRepositorySnapshotter:
    def __init__(self, history_service: GitHubHistoryService | None = None) -> None:
        self.history_service = history_service

    def _history(self) -> GitHubHistoryService:
        # Resolve at call time so offline tests can replace this module's request
        # adapter before constructing or invoking the snapshotter.
        return self.history_service or GitHubHistoryService(request_json=_request_json)

    @staticmethod
    def _tree(target: GitHubTarget, ref: str) -> Any:
        return _request_json(
            _api(
                f"/repos/{quote(target.owner)}/{quote(target.repo)}"
                f"/git/trees/{quote(ref, safe='')}",
                recursive=1,
            ),
            max_bytes=8_000_000,
        )

    def snapshot(
        self,
        repo_url: str,
        *,
        query: str = "",
        ref: str = "",
        budget: GitHubSnapshotBudget | None = None,
    ) -> dict[str, Any]:
        target = parse_github_url(repo_url)
        if target is None:
            return {
                "ok": False,
                "error": "unsupported_github_url",
                "url": str(repo_url or ""),
            }
        active_budget = budget or GitHubSnapshotBudget.from_env()
        requested_ref = ref or target.ref
        resolved = self._history().resolve_ref(repo_url, requested_ref)
        if resolved.get("ok") is not True:
            return {
                **resolved,
                "ok": False,
                "kind": "github_snapshot",
                "repository": target.repository,
                "requested_ref": requested_ref,
                "error": str(resolved.get("error") or "github_ref_resolution_failed"),
            }
        commit_sha = str(resolved.get("commit_sha") or "")
        tree_ref = str(resolved.get("tree_sha") or commit_sha)
        display_requested_ref = str(resolved.get("requested_ref") or requested_ref)
        try:
            metadata = dict(
                _request_json(
                    _api(f"/repos/{quote(target.owner)}/{quote(target.repo)}")
                )
            )
            tree = self._tree(target, tree_ref)
            if not isinstance(tree, dict):
                return {
                    "ok": False,
                    "repository": target.repository,
                    "ref": display_requested_ref,
                    "requested_ref": display_requested_ref,
                    "commit_sha": commit_sha,
                    "error": "github_tree_response_invalid",
                }
            candidates = self._rank_candidates(
                list(tree.get("tree") or [])[: active_budget.max_tree_entries],
                query=query,
            )
            files, used_chars, failures = self._read_candidates(
                target,
                candidates,
                ref=commit_sha,
                budget=active_budget,
            )
            return {
                "ok": bool(files),
                "kind": "github_snapshot",
                "repository": target.repository,
                "ref": display_requested_ref,
                "requested_ref": display_requested_ref,
                "resolved_ref_type": str(resolved.get("resolved_type") or ""),
                "resolved_ref_name": str(resolved.get("resolved_name") or ""),
                "commit_sha": commit_sha,
                "query": " ".join(str(query or "").split()),
                "description": str(metadata.get("description") or ""),
                "language": str(metadata.get("language") or ""),
                "default_branch": str(metadata.get("default_branch") or ""),
                "tree_sha": str(tree.get("sha") or resolved.get("tree_sha") or ""),
                "tree_truncated": bool(tree.get("truncated")),
                "candidate_count": len(candidates),
                "files": files,
                "file_count": len(files),
                "used_chars": used_chars,
                "read_failures": failures,
                "budget": active_budget.to_dict(),
                "error": "" if files else "no_text_source_selected",
            }
        except HTTPError as exc:
            return {
                "ok": False,
                "repository": target.repository,
                "ref": display_requested_ref,
                "requested_ref": display_requested_ref,
                "commit_sha": commit_sha,
                "error": f"github_http_{exc.code}",
            }
        except Exception as exc:
            return {
                "ok": False,
                "repository": target.repository,
                "ref": display_requested_ref,
                "requested_ref": display_requested_ref,
                "commit_sha": commit_sha,
                "error": f"{type(exc).__name__}: {exc}",
            }

    def recover_files(
        self, target: GitHubTarget, previous: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Retry missing text on an explicit cache read, never on a moving ref."""
        failures = previous.get("read_failures") or []
        missing = {row["path"] for row in failures if row.get("error") != "ValueError: empty_or_binary_blob"}
        if not missing or previous.get("repository") != target.repository:
            return None
        # Historical failures carry paths, not blob IDs. Resolve them against
        # the same immutable tree; never fall back to the current branch tip.
        tree_sha = previous["tree_sha"]
        try:
            tree = self._tree(target, tree_sha)
        except (OSError, ValueError, HTTPException):
            return None
        if not isinstance(tree, dict) or tree.get("sha") != tree_sha or not isinstance(tree.get("tree"), list):
            return None
        budget = GitHubSnapshotBudget.from_env()
        cached = {item["path"]: item for item in previous["files"]}
        paths = missing.union(cached)
        entries = [row for row in tree["tree"][:budget.max_tree_entries]
                   if isinstance(row, dict) and row.get("path") in paths]
        try:
            candidates = self._rank_candidates(entries, query=previous["query"])
        except (TypeError, ValueError):
            return None
        if len(candidates) != len(paths) or {item.path for item in candidates} != paths or any(
            not item.sha or (item.path in cached and cached[item.path]["sha"] != item.sha)
            for item in candidates
        ):
            return None
        files, used, errors = self._read_candidates(
            target, candidates, ref=previous["commit_sha"], budget=budget, cached=cached,
        )
        retrieved = {item["path"] for item in files}
        if not retrieved.intersection(missing):
            return None
        attempted = retrieved.union(item["path"] for item in errors)
        return {
            **previous, "files": files, "file_count": len(files), "used_chars": used,
            "read_failures": errors + [row for row in failures if row["path"] not in attempted],
            "budget": budget.to_dict(),
        }

    def _rank_candidates(
        self,
        tree_entries: list[Any],
        *,
        query: str,
    ) -> list[SnapshotCandidate]:
        query_tokens = _tokens(query)
        candidates: list[SnapshotCandidate] = []
        for raw in tree_entries:
            if not isinstance(raw, dict) or raw.get("type") != "blob":
                continue
            path = str(raw.get("path") or "")
            if not path or not _text_path(path) or _is_excluded(path):
                continue
            size = int(raw.get("size") or 0)
            if size <= 0 or size > 2_000_000:
                continue
            score = _path_score(path, query_tokens)
            candidates.append(
                SnapshotCandidate(
                    path=path,
                    sha=str(raw.get("sha") or ""),
                    size=size,
                    score=score,
                )
            )
        candidates.sort(key=lambda item: (-item.score, item.path))
        return candidates

    def _read_candidates(
        self,
        target: GitHubTarget,
        candidates: list[SnapshotCandidate],
        *,
        ref: str,
        budget: GitHubSnapshotBudget,
        cached: dict[str, dict[str, Any]] | None = None,
    ) -> tuple[list[dict[str, Any]], int, list[dict[str, str]]]:
        files: list[dict[str, Any]] = []
        failures: list[dict[str, str]] = []
        used_chars = 0
        display_ref = quote(ref, safe="")
        prefix = f"/repos/{quote(target.owner)}/{quote(target.repo)}/git/blobs/"

        def read(candidate: SnapshotCandidate) -> str:
            if cached and candidate.path in cached:
                return str(cached[candidate.path]["content"])
            payload = _request_json(
                _api(prefix + quote(candidate.sha, safe="")),
                max_bytes=min(4_000_000, candidate.size * 2 + 4096),
            )
            if not isinstance(payload, dict):
                raise ValueError("github_blob_response_invalid")
            if (cached is not None or "sha" in payload) and payload.get("sha") != candidate.sha:
                raise ValueError("github_blob_sha_mismatch")
            content = _decode_blob(payload)
            if not content.strip():
                raise ValueError("empty_or_binary_blob")
            return content

        # Only start reads the serial walk would reach even if every earlier
        # file filled its allowance. Consume in rank order, not completion order.
        workers = min(
            _env_int("WEB_TOOL_MAX_PARALLEL_PER_HOST", 3, minimum=1, maximum=3),
            _env_int("WEB_AUTONOMOUS_MAX_PARALLEL_READS", 3, minimum=1, maximum=3),
        )
        start = 0
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="github-blob") as pool:
            while start < len(candidates) and len(files) < budget.max_files:
                remaining = budget.max_total_chars - used_chars
                if remaining <= 0 or budget.max_file_chars <= 0:
                    break
                slots = 1 + (remaining - 1) // budget.max_file_chars
                count = min(workers, budget.max_files - len(files), slots)
                batch = candidates[start:start + count]
                start += len(batch)
                pending = [(candidate, pool.submit(read, candidate)) for candidate in batch]
                rate_limited = False
                for candidate, future in pending:
                    try:
                        content = future.result()
                    except Exception as exc:
                        failures.append({"path": candidate.path, "error": f"{type(exc).__name__}: {exc}"})
                        if isinstance(exc, HTTPError):
                            headers = exc.headers
                            exhausted = headers is not None and (
                                headers.get("X-RateLimit-Remaining") == "0" or "Retry-After" in headers
                            )
                            if exc.code == 429 or (exc.code == 403 and exhausted):
                                rate_limited = True
                        continue
                    limit = min(budget.max_file_chars, budget.max_total_chars - used_chars)
                    excerpt = content[:limit]
                    files.append({
                        "path": candidate.path,
                        "sha": candidate.sha,
                        "size": candidate.size,
                        "score": candidate.score,
                        "content": excerpt,
                        "truncated": len(content) > limit or bool(
                            cached and cached.get(candidate.path, {}).get("truncated")
                        ),
                        "url": (
                            f"https://github.com/{target.repository}/blob/"
                            f"{display_ref}/{quote(candidate.path, safe='/')}"
                        ),
                    })
                    used_chars += len(excerpt)
                if rate_limited:
                    # Stop network requests, but keep earlier successful reads
                    # that are still waiting for their turn in rank order.
                    if not cached:
                        break
                    candidates = [item for item in candidates[start:] if item.path in cached]
                    start = 0
        return files, used_chars, failures
