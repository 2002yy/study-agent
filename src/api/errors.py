"""Small shared HTTP error helpers for consistent route status codes.

Routes keep FastAPI's ``{"detail": ...}`` error body while expressing the
semantic category (not found / conflict / validation / upstream timeout)
through one place.
"""

from __future__ import annotations

from fastapi import HTTPException


def not_found(detail: str) -> HTTPException:
    return HTTPException(status_code=404, detail=detail)


def conflict(detail: str) -> HTTPException:
    return HTTPException(status_code=409, detail=detail)


def bad_request(detail: str) -> HTTPException:
    return HTTPException(status_code=400, detail=detail)


def forbidden(detail: str) -> HTTPException:
    return HTTPException(status_code=403, detail=detail)


def upstream_timeout(detail: str) -> HTTPException:
    return HTTPException(status_code=504, detail=detail)


def unavailable(detail: str) -> HTTPException:
    return HTTPException(status_code=503, detail=detail)
