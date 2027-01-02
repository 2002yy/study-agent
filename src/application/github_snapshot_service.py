"""Persistent GitHub repository snapshots with bounded follow-up reuse."""

from __future__ import annotations

from typing import Any

from src.domain.runtime_entities import RagRun
from src.env_config import env_int as _env_int
from src.application.github_source_evidence import (
    match_line_range,
    primary_symbol_for_range,
    summarize_commit_ci,
)
from src.repositories.github_snapshot_repository import GitHubSnapshotRepository
from src.web.evidence_pinning import pin_evidence_refs
from src.web.github_code_index import GitHubCodeIndex
from src.web.github_paginated_checks import PaginatedGitHubChecksService
from src.web.github_reader import GitHubTarget, _query_tokens as _tokens, parse_github_url
from src.web.github_snapshot import GitHubRepositorySnapshotter
from src.web.github_structure import RepositoryStructureIndex, evidence_for_range


def _focused(value: str) -> str:
    return " ".join(str(value or "").split())


def _followup_subset(
    result: dict[str, Any],
    *,
    query: str,
    max_files: int,
) -> list[dict[str, Any]]:
    tokens = _tokens(query)
    if not tokens:
        return []
    ranked: list[tuple[int, str, dict[str, Any]]] = []
    for raw in result.get("files", []):
        if not isinstance(raw, dict):
            continue
        path = str(raw.get("path") or "")
        content = str(raw.get("content") or "")
        path_folded = path.casefold()
        content_folded = content.casefold()
        score = sum(
            8 if token in path_folded else 2 if token in content_folded else 0
            for token in tokens
        )
        if score <= 0:
            continue
        ranked.append((score, path, dict(raw)))
    ranked.sort(key=lambda row: (-row[0], row[1]))
    return [item for _score, _path, item in ranked[:max_files]]


def _index_key(snapshot: dict[str, Any]) -> str:
    run_id = str(snapshot.get("snapshot_run_id") or "")
    commit_sha = str(snapshot.get("commit_sha") or "")
    tree_sha = str(snapshot.get("tree_sha") or "")
    files = ",".join(
        f"{item.get('path', '')}:{item.get('sha', '')}"
        for item in snapshot.get("files", [])
        if isinstance(item, dict)
    )
    return f"{run_id}:{commit_sha}:{tree_sha}:{files}"


def _is_pinned(result: dict[str, Any]) -> bool:
    return bool(result.get("commit_sha") and result.get("tree_sha"))


class GitHubSnapshotService:
    def __init__(
        self,
        repository: GitHubSnapshotRepository,
        snapshotter: GitHubRepositorySnapshotter | None = None,
        checks_service: PaginatedGitHubChecksService | None = None,
    ) -> None:
        self.repository = repository
        self.snapshotter = snapshotter or GitHubRepositorySnapshotter()
        self.checks_service = checks_service
        # A custom snapshotter normally means an offline/test/provider-adapter
        # context. Do not silently add live Provider calls there unless a checks
        # service is explicitly injected or the caller asks for CI.
        self._auto_include_ci = snapshotter is None
        self._indexes: dict[str, GitHubCodeIndex] = {}
        self._structure_indexes: dict[str, RepositoryStructureIndex] = {}

    def _recover(self, target: GitHubTarget, run: RagRun) -> RagRun:
        recover = getattr(self.snapshotter, "recover_files", None)
        if not run.result.get("read_failures") or not callable(recover):
            return run
        updated = recover(target, run.result)
        if updated is None:
            return run
        # Old evidence still points to the original run and must remain stable.
        new = self.repository.create({**run.request, "force_refresh": False})
        return self.repository.complete(new.id, {
            **updated, "snapshot_run_id": new.id, "reused_snapshot_id": run.id,
            "cache_hit": False, "cache_mode": "recovered",
        })

    def snapshot(
        self,
        repo_url: str,
        *,
        query: str = "",
        ref: str = "",
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        target = parse_github_url(repo_url)
        if target is None:
            return {
                "ok": False,
                "error": "unsupported_github_url",
                "url": str(repo_url or ""),
            }
        focused_query = _focused(query)
        focused_ref = _focused(ref or target.ref)
        ttl = _env_int(
            "GITHUB_SNAPSHOT_CACHE_TTL_SECONDS",
            1800,
            minimum=0,
            maximum=86400,
        )
        if not force_refresh and ttl > 0:
            exact = self.repository.find_exact(
                repository=target.repository,
                ref=focused_ref,
                query=focused_query,
                max_age_seconds=ttl,
            )
            if exact is not None and _is_pinned(dict(exact.result)):
                recovered = self._recover(target, exact)
                if recovered.id != exact.id:
                    return dict(recovered.result)
                return {
                    **dict(exact.result),
                    "snapshot_run_id": exact.id,
                    "cache_hit": True,
                    "cache_mode": "exact",
                }

            previous = self.repository.find_latest(
                repository=target.repository,
                ref=focused_ref,
                max_age_seconds=ttl,
            )
            if (
                previous is not None
                and focused_query
                and _is_pinned(dict(previous.result))
            ):
                limit = _env_int(
                    "GITHUB_SNAPSHOT_FOLLOWUP_MAX_FILES", 12, minimum=1, maximum=50,
                )
                files = _followup_subset(previous.result, query=focused_query, max_files=limit)
                failures = previous.result.get("read_failures") or []
                missing_match = _followup_subset({"files": failures}, query=focused_query, max_files=1)
                recovered = previous
                if missing_match:
                    recovered = self._recover(target, previous)
                    files = _followup_subset(recovered.result, query=focused_query, max_files=limit)
                if files or missing_match:
                    # A failed path is still a match for this revision. Preserve
                    # its gap instead of resolving the branch a second time.
                    mode = "followup_subset" if files else "partial"
                    files = files or recovered.result["files"][:limit]
                    return {
                        **dict(recovered.result),
                        "query": focused_query,
                        "files": files,
                        "file_count": len(files),
                        "used_chars": sum(
                            len(str(item.get("content") or "")) for item in files
                        ),
                        "snapshot_run_id": recovered.id,
                        "cache_hit": recovered.id == previous.id,
                        "cache_mode": mode,
                        "reused_snapshot_id": previous.id,
                    }

        run = self.repository.create(
            {
                "repository": target.repository,
                "repo_url": str(repo_url or ""),
                "ref": focused_ref,
                "query": focused_query,
                "force_refresh": force_refresh,
            }
        )
        result = self.snapshotter.snapshot(
            repo_url,
            query=focused_query,
            ref=focused_ref,
        )
        result = {
            **dict(result),
            "snapshot_run_id": run.id,
            "cache_hit": False,
            "cache_mode": "fresh",
        }
        if result.get("ok") is True:
            completed = self.repository.complete(run.id, result)
            return dict(completed.result)
        self.repository.fail(run.id, str(result.get("error") or "snapshot_failed"))
        return result

    def _code_index(self, snapshot: dict[str, Any]) -> GitHubCodeIndex:
        key = _index_key(snapshot)
        index = self._indexes.get(key)
        if index is None:
            index = GitHubCodeIndex.from_snapshot(snapshot)
            self._indexes[key] = index
        return index

    def _structure_index(self, snapshot: dict[str, Any]) -> RepositoryStructureIndex:
        key = _index_key(snapshot)
        index = self._structure_indexes.get(key)
        if index is None:
            index = RepositoryStructureIndex(snapshot)
            self._structure_indexes[key] = index
        return index

    def _commit_ci(
        self,
        repo_url: str,
        snapshot: dict[str, Any],
        *,
        include_ci: bool | None,
    ) -> dict[str, Any]:
        commit_sha = str(snapshot.get("commit_sha") or "")
        should_include = self._auto_include_ci if include_ci is None else bool(include_ci)
        if not should_include:
            return {
                "commit_sha": commit_sha.lower(),
                "association": "not_requested",
                "overall_status": "unknown",
                "checks": [],
            }
        service = self.checks_service or PaginatedGitHubChecksService()
        try:
            payload = service.checks(
                repo_url,
                ref=commit_sha,
                max_runs=20,
                max_checks=100,
                max_jobs=1,
                include_jobs=False,
            )
        except Exception as exc:
            payload = {
                "ok": False,
                "status": "unavailable",
                "commit_sha": commit_sha,
                "error": f"{type(exc).__name__}: {exc}",
            }
        return summarize_commit_ci(payload, commit_sha=commit_sha)

    def search_repository(
        self,
        repo_url: str,
        query: str,
        *,
        ref: str = "",
        top_k: int = 12,
        include_ci: bool | None = None,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        focused_query = _focused(query)
        if not focused_query:
            return {
                "ok": False,
                "error": "empty_query",
                "query": focused_query,
                "results": [],
            }
        snapshot = self.snapshot(
            repo_url,
            query=focused_query,
            ref=ref,
            force_refresh=force_refresh,
        )
        if snapshot.get("ok") is not True:
            return {
                **snapshot,
                "query": focused_query,
                "results": [],
            }
        code_index = self._code_index(snapshot)
        structure = self._structure_index(snapshot)
        searched = code_index.search(focused_query, top_k=top_k)
        enriched_results: list[dict[str, Any]] = []
        for raw in searched.get("results", []):
            if not isinstance(raw, dict):
                continue
            result = dict(raw)
            path = str(result.get("path") or "")
            chunk_start_line = int(result.get("start_line") or 1)
            chunk_end_line = int(result.get("end_line") or chunk_start_line)
            match_start_line, match_end_line = match_line_range(
                text=str(result.get("text") or ""),
                chunk_start_line=chunk_start_line,
                chunk_end_line=chunk_end_line,
                query=focused_query,
            )
            structured_file = structure.files.get(path)
            definitions = []
            imports = []
            primary_symbol = None
            if structured_file is not None:
                definitions = [
                    symbol.to_dict()
                    for symbol in structured_file.symbols
                    if symbol.evidence.start_line <= chunk_end_line
                    and symbol.evidence.end_line >= chunk_start_line
                ]
                imports = [
                    edge.to_dict()
                    for edge in structured_file.imports
                    if chunk_start_line <= edge.evidence.start_line <= chunk_end_line
                ]
                primary_symbol = primary_symbol_for_range(
                    structured_file.symbols,
                    start_line=match_start_line,
                    end_line=match_end_line,
                )
            evidence_ref = evidence_for_range(
                snapshot,
                path=path,
                file_sha=str(result.get("sha") or ""),
                start_line=match_start_line,
                end_line=match_end_line,
                symbol=(
                    str(primary_symbol.qualified_name)
                    if primary_symbol is not None
                    else ""
                ),
                kind="search_result",
            )
            if primary_symbol is not None:
                evidence_ref["symbol_kind"] = str(primary_symbol.kind)
            result["evidence_ref"] = evidence_ref
            result["match_line_range"] = f"L{match_start_line}-L{match_end_line}"
            result["primary_symbol"] = (
                primary_symbol.to_dict() if primary_symbol is not None else None
            )
            result["definitions"] = definitions
            result["imports"] = imports
            enriched_results.append(pin_evidence_refs(result, snapshot))
        searched = {**searched, "results": enriched_results}
        ci = self._commit_ci(repo_url, snapshot, include_ci=include_ci)
        failures = snapshot.get("read_failures") or []
        return {
            "ok": True,
            "mode": "local_snapshot_hybrid_structured",
            "repository": str(snapshot.get("repository") or ""),
            "ref": str(snapshot.get("ref") or ""),
            "requested_ref": str(snapshot.get("requested_ref") or snapshot.get("ref") or ""),
            "commit_sha": str(snapshot.get("commit_sha") or ""),
            "tree_sha": str(snapshot.get("tree_sha") or ""),
            "snapshot_run_id": str(snapshot.get("snapshot_run_id") or ""),
            "cache_hit": bool(snapshot.get("cache_hit")),
            "cache_mode": str(snapshot.get("cache_mode") or ""),
            "read_failure_count": len(failures),
            "unread_paths": [item["path"] for item in failures[:8]],
            "structure": structure.stats(),
            "ci_association": ci,
            **searched,
        }

    def inspect_structure(
        self,
        repo_url: str,
        symbol: str,
        *,
        ref: str = "",
        top_k: int = 20,
    ) -> dict[str, Any]:
        focused_symbol = _focused(symbol)
        if not focused_symbol:
            return {
                "ok": False,
                "error": "empty_symbol",
                "symbol": focused_symbol,
            }
        snapshot = self.snapshot(repo_url, query=focused_symbol, ref=ref)
        if snapshot.get("ok") is not True:
            return {**snapshot, "symbol": focused_symbol}
        inspected = self._structure_index(snapshot).inspect(
            focused_symbol,
            top_k=max(1, min(top_k, 50)),
        )
        inspected = pin_evidence_refs(inspected, snapshot)
        return {
            **inspected,
            "requested_ref": str(snapshot.get("requested_ref") or snapshot.get("ref") or ""),
            "commit_sha": str(snapshot.get("commit_sha") or ""),
            "snapshot_run_id": str(snapshot.get("snapshot_run_id") or ""),
            "cache_hit": bool(snapshot.get("cache_hit")),
            "cache_mode": str(snapshot.get("cache_mode") or ""),
        }

    def get(self, run_id: str) -> dict[str, Any]:
        run = self.repository.get(run_id)
        if run is None:
            raise ValueError(f"GitHub snapshot not found: {run_id}")
        return {
            "id": run.id,
            "status": run.status,
            "request": run.request,
            "result": run.result,
            "error": run.error,
            "version": run.version,
            "created_at": run.created_at,
            "updated_at": run.updated_at,
            "completed_at": run.completed_at,
        }

    def list(self, *, limit: int = 20) -> list[dict[str, Any]]:
        return [
            {
                "id": run.id,
                "status": run.status,
                "request": run.request,
                "result": run.result,
                "error": run.error,
                "version": run.version,
                "created_at": run.created_at,
                "updated_at": run.updated_at,
                "completed_at": run.completed_at,
            }
            for run in self.repository.list(limit=limit)
        ]
