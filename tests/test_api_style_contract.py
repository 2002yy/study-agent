"""API style helpers and typed response contracts."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from src.api import app
from src.api.errors import (
    bad_gateway,
    bad_request,
    client_closed,
    conflict,
    forbidden,
    gone,
    not_found,
    payload_too_large,
    reading_unavailable,
    request_timeout,
    unavailable,
    unprocessable_entity,
    upstream_timeout,
)
from src.application.document_reading import ReadingUnavailable


def test_error_helpers_use_consistent_status_codes():
    assert not_found("x").status_code == 404
    assert conflict("x").status_code == 409
    assert bad_request("x").status_code == 400
    assert forbidden("x").status_code == 403
    assert request_timeout("x").status_code == 408
    assert gone("x").status_code == 410
    assert payload_too_large("x").status_code == 413
    assert unprocessable_entity("x").status_code == 422
    assert bad_gateway("x").status_code == 502
    assert upstream_timeout("x").status_code == 504
    assert unavailable("x").status_code == 503
    assert client_closed("x").status_code == 499
    assert not_found("x").detail == "x"


def test_reading_unavailable_maps_domain_categories_to_helpers():
    for status_code, category, expected in (
        (404, "not_found", 404),
        (409, "conflict", 409),
        (413, "payload_too_large", 413),
        (422, "unprocessable_entity", 422),
    ):
        exc = ReadingUnavailable(status_code, "reading failed")
        assert exc.category == category
        error = reading_unavailable(exc)
        assert error.status_code == expected
        assert error.detail == "reading failed"
    assert ReadingUnavailable(500, "unknown").category == ""
    assert reading_unavailable(ReadingUnavailable(500, "unknown")).status_code == 500


def test_routes_do_not_construct_http_exceptions_directly():
    route_dir = Path(__file__).resolve().parents[1] / "src" / "api" / "routes"
    offenders = [
        path.name
        for path in sorted(route_dir.glob("*.py"))
        if "HTTPException(" in path.read_text(encoding="utf-8")
    ]
    assert offenders == []


def test_typed_response_models_are_published_in_openapi():
    schemas = app.openapi()["paths"]
    abandon = schemas["/sessions/{session_id}/turns/{turn_id}/abandon"]["post"]
    revoke = schemas["/sessions/{session_id}/memory-consent/revoke"]["post"]
    memory = schemas["/memory/availability"]["get"]
    archive_queue = schemas["/sessions/{session_id}/archive-queue"]["delete"]
    revalidate = schemas["/sessions/{session_id}/claims/{claim_id}/revalidate"]["post"]

    for operation, model_name in (
        (abandon, "AbandonTurnResponse"),
        (revoke, "MemoryConsentRevokeResponse"),
        (memory, "MemoryAvailabilityResponse"),
        (archive_queue, "CancelArchiveQueueResponse"),
        (revalidate, "RevalidateClaimResponse"),
    ):
        ref = operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"]
        assert ref.endswith("/" + model_name), (operation, ref)


def test_memory_availability_returns_typed_boolean(runtime_test_context):
    client = TestClient(app)
    response = client.get("/memory/availability?context_mode=light")
    assert response.status_code == 200
    assert set(response.json()) == {"available"}
    assert isinstance(response.json()["available"], bool)
