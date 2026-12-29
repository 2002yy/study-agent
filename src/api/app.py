"""FastAPI application — middleware, CORS, security, mounting.

This is the application assembly point.
Routes are registered on the `app` instance from their respective route modules.
"""

from __future__ import annotations

import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from src.tools.registry import create_default_tool_registry

from .cors import (
    add_cors_headers,
    build_cors_preflight_response,
    is_cors_preflight,
    resolve_cors_policy,
)

ROOT = Path(__file__).resolve().parent.parent.parent
ASSETS_DIR = ROOT / "assets"

@asynccontextmanager
async def _app_lifespan(_app: FastAPI):
    """Warn when the API token is not configured."""

    import logging

    logger = logging.getLogger(__name__)
    if not _api_token():
        logger.warning(
            "STUDY_AGENT_API_TOKEN is not set: every private API request will be "
            "rejected with 401 (code=api_token_not_configured). Set it before "
            "starting the server and paste the same value once in the app's "
            "settings (访问令牌)."
        )
    try:
        from src.web.video_skill import media_skill_status

        status = media_skill_status()
        if not status.get("ok"):
            logger.warning(
                "video-study skill interface unavailable: %s (%s)",
                status.get("error"), status.get("error_code"),
            )
    except Exception as exc:  # pragma: no cover - startup warning only
        logger.warning(
            "video-study skill interface probe failed: %s", type(exc).__name__,
        )
    try:
        from src.application.helpers import load_frontend_settings
        from src.application.reasoning_storage import apply_reasoning_retention
        from src.application.runtime_repository import get_runtime_repository

        retention = load_frontend_settings().get("reasoning_retention_days", 0)
        if type(retention) is int and retention > 0:
            apply_reasoning_retention(get_runtime_repository().database, retention)
    except Exception as exc:  # pragma: no cover - startup maintenance only
        logger.warning(
            "reasoning retention sweep failed: %s", type(exc).__name__,
        )
    yield


app = FastAPI(title="Study Agent API", version="0.1.0", lifespan=_app_lifespan)
if ASSETS_DIR.is_dir():
    app.mount("/assets", StaticFiles(directory=str(ASSETS_DIR)), name="assets")

TOOL_REGISTRY = create_default_tool_registry()

# Register all route modules (each module's router is auto-included on import)
from .routes.health_routes import router as _health_router
from .routes.settings_routes import router as _settings_router
from .routes.memory_routes import router as _memory_router
from .routes.skill_routes import router as _skill_router
from .routes.learning_closure_routes import router as _learning_closure_router
from .routes.tool_routes import router as _tool_router
from .routes.session_routes import router as _session_router
from .routes.session_attachment_routes import (
    router as _session_attachment_router,
)
from .routes.wechat_routes import router as _wechat_router
from .routes.news_routes import router as _news_router
from .routes.rag_routes import router as _rag_router
from .routes.chat_routes import router as _chat_router
from .routes.web_lookup_routes import router as _web_lookup_router
from .routes.bilibili_routes import router as _bilibili_router
from .routes.zhihu_routes import router as _zhihu_router
from .routes.side_browser import router as _side_browser_router
from .routes.site_reader_routes import router as _site_reader_router
from .routes.reading_routes import router as _reading_router
from .routes.github_routes import router as _github_router
from .routes.github_review_routes import router as _github_review_router
from .routes.interactive_state_routes import router as _interactive_state_router

app.include_router(_health_router)
app.include_router(_settings_router)
app.include_router(_memory_router)
app.include_router(_skill_router)
app.include_router(_learning_closure_router)
app.include_router(_tool_router)
app.include_router(_session_router)
app.include_router(_session_attachment_router)
app.include_router(_wechat_router)
app.include_router(_news_router)
app.include_router(_rag_router)
app.include_router(_chat_router)
app.include_router(_web_lookup_router)
app.include_router(_reading_router)
app.include_router(_bilibili_router)
app.include_router(_zhihu_router)
app.include_router(_side_browser_router)
app.include_router(_site_reader_router)
app.include_router(_github_router)
app.include_router(_github_review_router)
app.include_router(_interactive_state_router)

# ── Security helpers ──────────────────────────────────────────────────


def _api_token() -> str:
    return os.getenv("STUDY_AGENT_API_TOKEN", "").strip()


def _request_token(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.headers.get("x-study-agent-token", "").strip()


def _is_authorized(request: Request) -> bool:
    required_token = _api_token()
    if not required_token:
        # A2: no configured token means no API access, not open access. A shared
        # token cannot be a boundary between users, but its absence must never be
        # read as "this deployment is private". Loopback is not a boundary either
        # (a reverse proxy can make a remote request look local), so the only
        # safe answer without a configured secret is "refuse".
        return False
    supplied_token = _request_token(request)
    return bool(supplied_token) and secrets.compare_digest(supplied_token, required_token)


def _auth_failure(request: Request) -> JSONResponse:
    """401 with a code the client can act on: configure vs. supply the token."""

    if not _api_token():
        detail = "API token is not configured; set STUDY_AGENT_API_TOKEN on the server"
        code = "api_token_not_configured"
    else:
        detail = "Missing or invalid API token"
        code = "api_token_required"
    response = JSONResponse({"detail": detail, "code": code}, status_code=401)
    return response


@app.middleware("http")
async def api_security_middleware(request: Request, call_next):
    cors_policy = resolve_cors_policy()
    origin = request.headers.get("origin", "")

    if is_cors_preflight(request):
        return build_cors_preflight_response(request, cors_policy)

    public_path = request.url.path == "/health" or request.url.path.startswith("/assets/")
    if not public_path and not _is_authorized(request):
        response = _auth_failure(request)
        add_cors_headers(response, origin, cors_policy)
        return response

    response = await call_next(request)
    add_cors_headers(response, origin, cors_policy)
    return response
