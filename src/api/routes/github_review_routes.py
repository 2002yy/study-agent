"""Source-backed GitHub pull-request review-context endpoint."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from src.api.errors import bad_gateway, conflict, not_found, unprocessable_entity
from src.api.models.github import (
    GitHubPRReviewContextQueryRequest,
    GitHubSnapshotResultResponse,
)
from src.api.routes.github_routes import (
    get_github_history_service,
    get_github_work_item_service,
)
from src.application.github_snapshot_service import GitHubSnapshotService
from src.application.runtime_repository import get_github_snapshot_service
from src.web.github_change_impact import GitHubChangeImpactService
from src.web.github_history import GitHubHistoryService
from src.web.github_paginated_work_items import PaginatedGitHubWorkItemService
from src.web.github_pr_review_context import GitHubPRReviewContextService

router = APIRouter(tags=["github-research"])
GitHubSnapshotServiceDependency = Annotated[
    GitHubSnapshotService,
    Depends(get_github_snapshot_service),
]
GitHubHistoryServiceDependency = Annotated[
    GitHubHistoryService,
    Depends(get_github_history_service),
]
GitHubWorkItemServiceDependency = Annotated[
    PaginatedGitHubWorkItemService,
    Depends(get_github_work_item_service),
]


def _http_error(result: dict):
    status = str(result.get("status") or "")
    detail = {
        "error": str(result.get("error") or "GitHub review context failed"),
        "status": status,
        "result": result,
    }
    if status == "ambiguous":
        return conflict(detail)
    if status in {"invalid", "invalid_ref", "unresolved_ref"}:
        return unprocessable_entity(detail)
    if status == "not_found":
        return not_found(detail)
    return bad_gateway(detail)


@router.post(
    "/github-pr-review-context",
    response_model=GitHubSnapshotResultResponse,
)
def inspect_github_pr_review_context(
    request: GitHubPRReviewContextQueryRequest,
    snapshot_service: GitHubSnapshotServiceDependency,
    history_service: GitHubHistoryServiceDependency,
    work_item_service: GitHubWorkItemServiceDependency,
) -> GitHubSnapshotResultResponse:
    result = GitHubPRReviewContextService(
        work_item_service,
        GitHubChangeImpactService(
            history_service,
            snapshot_service,
            getattr(work_item_service, "cache_repository", None),
        ),
    ).build(
        request.repo_url,
        request.number,
        max_files=request.max_files,
        max_symbols=request.max_symbols,
        max_comments=request.max_comments,
        max_reviews=request.max_reviews,
        depth=request.depth,
        max_impact_files=request.max_impact_files,
        max_edges=request.max_edges,
        max_provider_requests=request.max_provider_requests,
        max_pages_per_collection=request.max_pages_per_collection,
    )
    if result.get("ok") is not True:
        raise _http_error(result)
    return GitHubSnapshotResultResponse(result=result)
