"""Small shared HTTP error helpers for consistent route status codes.

Routes keep FastAPI's ``{"detail": ...}`` error body while expressing the
semantic category (not found / conflict / validation / upstream timeout)
through one place.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException


def not_found(detail: Any) -> HTTPException:
    return HTTPException(status_code=404, detail=detail)


def conflict(detail: Any) -> HTTPException:
    return HTTPException(status_code=409, detail=detail)


def bad_request(detail: Any) -> HTTPException:
    return HTTPException(status_code=400, detail=detail)


def forbidden(detail: Any) -> HTTPException:
    return HTTPException(status_code=403, detail=detail)


def request_timeout(detail: Any) -> HTTPException:
    return HTTPException(status_code=408, detail=detail)


def gone(detail: Any) -> HTTPException:
    return HTTPException(status_code=410, detail=detail)


def payload_too_large(detail: Any) -> HTTPException:
    return HTTPException(status_code=413, detail=detail)


def unprocessable_entity(detail: Any) -> HTTPException:
    return HTTPException(status_code=422, detail=detail)


def bad_gateway(detail: Any) -> HTTPException:
    return HTTPException(status_code=502, detail=detail)


def upstream_timeout(detail: Any) -> HTTPException:
    return HTTPException(status_code=504, detail=detail)


def unavailable(detail: Any) -> HTTPException:
    return HTTPException(status_code=503, detail=detail)


def client_closed(detail: Any) -> HTTPException:
    """Non-standard 499 for requests the client cancelled while in flight."""
    return HTTPException(status_code=499, detail=detail)


_READING_CATEGORY_HELPERS = {
    "not_found": not_found,
    "conflict": conflict,
    "payload_too_large": payload_too_large,
    "unprocessable_entity": unprocessable_entity,
}


def reading_unavailable(exc: Any) -> HTTPException:
    """Map ``ReadingUnavailable``'s domain category to the shared helpers."""
    helper = _READING_CATEGORY_HELPERS.get(str(getattr(exc, "category", "") or ""))
    if helper is not None:
        return helper(str(exc))
    return HTTPException(
        status_code=int(getattr(exc, "status_code", 503)),
        detail=str(exc),
    )
