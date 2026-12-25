"""Health check endpoint."""

from __future__ import annotations

from fastapi import APIRouter

from src.api.models.common import HealthResponse, SearchProviderHealthResponse
from src.web.provider_health import inspect_web_search_providers

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    from src.rag.index import DEFAULT_RAG_INDEX_PATH
    from src.web.video_skill import media_skill_status

    status = media_skill_status()
    video_skill = {
        "ok": bool(status.get("ok")),
        "interface": str(status.get("interface") or ""),
        "version": status.get("version"),
        "operations": list(status.get("operations") or []),
        "missing_operations": list(status.get("missing_operations") or []),
        "error_code": str(status.get("error_code") or ""),
        "error": str(status.get("error") or ""),
    }
    return HealthResponse(
        status="ok",
        service="study-agent",
        rag_index_exists=DEFAULT_RAG_INDEX_PATH.exists(),
        video_skill=video_skill,
    )


@router.get("/health/providers", response_model=SearchProviderHealthResponse)
def provider_health() -> SearchProviderHealthResponse:
    """Read-only provider configuration/status; no network probe on GET."""

    return SearchProviderHealthResponse.model_validate(
        inspect_web_search_providers(probe=False, timeout_seconds=5.0)
    )


@router.post("/health/providers/probe", response_model=SearchProviderHealthResponse)
def probe_provider_health() -> SearchProviderHealthResponse:
    """Run the explicit bounded live reachability probe."""

    return SearchProviderHealthResponse.model_validate(
        inspect_web_search_providers(probe=True, timeout_seconds=5.0)
    )
