"""Thin HTTP adapters for server-owned NewsRun workflows."""

from __future__ import annotations

from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends

from src.api.errors import bad_gateway, conflict, not_found, unprocessable_entity
from src.api.models.news import (
    NewsRunCreateRequest,
    NewsRunDigestRequest,
    NewsRunDiscussRequest,
    NewsRunEnrichRequest,
    NewsRunListResponse,
    NewsRunResponse,
    NewsRunSearchRequest,
)
from src.application.helpers import request_performance_mode, validate_choice
from src.application.news_service import NewsService
from src.application.runtime_repository import get_news_service
from src.constants import ATMOS_OPTIONS, MODEL_OPTIONS

router = APIRouter(tags=["news"])
NewsServiceDependency = Annotated[NewsService, Depends(get_news_service)]


def _response(run) -> NewsRunResponse:
    return NewsRunResponse(**asdict(run))


@router.post("/news/runs", response_model=NewsRunResponse)
def create_news_run_endpoint(
    request: NewsRunCreateRequest,
    service: NewsServiceDependency,
) -> NewsRunResponse:
    try:
        return _response(service.create(request.query))
    except ValueError as exc:
        raise unprocessable_entity(str(exc)) from exc


@router.post("/news/runs/{run_id}/search", response_model=NewsRunResponse)
def search_news_run_endpoint(
    run_id: str,
    request: NewsRunSearchRequest,
    service: NewsServiceDependency,
) -> NewsRunResponse:
    try:
        return _response(service.search(run_id, max_items=request.max_items))
    except ValueError as exc:
        raise conflict(str(exc)) from exc
    except Exception as exc:
        raise bad_gateway(f"News search failed: {exc}") from exc


@router.get("/news/runs", response_model=NewsRunListResponse)
def list_news_runs_endpoint(
    service: NewsServiceDependency, limit: int = 20
) -> NewsRunListResponse:
    return NewsRunListResponse(runs=[_response(run) for run in service.list(limit=limit)])


@router.get("/news/runs/{run_id}", response_model=NewsRunResponse)
def get_news_run_endpoint(run_id: str, service: NewsServiceDependency) -> NewsRunResponse:
    try:
        return _response(service.get(run_id))
    except ValueError as exc:
        raise not_found(str(exc)) from exc


@router.post("/news/runs/{run_id}/enrich", response_model=NewsRunResponse)
def enrich_news_run_endpoint(
    run_id: str,
    request: NewsRunEnrichRequest,
    service: NewsServiceDependency,
) -> NewsRunResponse:
    try:
        return _response(
            service.enrich(
                run_id,
                max_articles=request.max_articles,
                max_chars_per_article=request.max_chars_per_article,
                safe_mode=request.safe_mode,
            )
        )
    except ValueError as exc:
        raise conflict(str(exc)) from exc
    except Exception as exc:
        raise bad_gateway(f"News enrich failed: {exc}") from exc


@router.post("/news/runs/{run_id}/digest", response_model=NewsRunResponse)
def digest_news_run_endpoint(
    run_id: str,
    request: NewsRunDigestRequest,
    service: NewsServiceDependency,
) -> NewsRunResponse:
    validate_choice(request.selected_model, MODEL_OPTIONS, "selected_model")
    try:
        return _response(
            service.digest(
                run_id,
                performance_mode=request_performance_mode(request.performance_mode),
                selected_model=request.selected_model,
            )
        )
    except ValueError as exc:
        raise conflict(str(exc)) from exc
    except Exception as exc:
        raise bad_gateway(f"News digest failed: {exc}") from exc


@router.post("/news/runs/{run_id}/discuss", response_model=NewsRunResponse)
def discuss_news_run_endpoint(
    run_id: str,
    request: NewsRunDiscussRequest,
    service: NewsServiceDependency,
) -> NewsRunResponse:
    validate_choice(request.selected_model, MODEL_OPTIONS, "selected_model")
    validate_choice(request.relationship_mode, ATMOS_OPTIONS, "relationship_mode")
    try:
        return _response(
            service.discuss(
                run_id,
                group_thread_id=request.group_thread_id,
                interaction_mode=request.relationship_mode,
                performance_mode=request_performance_mode(request.performance_mode),
                selected_model=request.selected_model,
            )
        )
    except ValueError as exc:
        raise conflict(str(exc)) from exc
    except Exception as exc:
        raise bad_gateway(f"News discuss failed: {exc}") from exc
