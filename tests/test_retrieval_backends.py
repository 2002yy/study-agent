"""Standalone read backend request, artifact and authority boundaries."""

from __future__ import annotations

import pytest

from src.web.research.retrieval_backends import (
    FORBIDDEN_AUTHORITY_FIELDS,
    RAW_READ_ARTIFACT_FIELDS,
    RawReadArtifact,
    ReadRequest,
    RetrievalContractError,
    validate_backend_payload,
)


def test_read_artifact_carries_no_local_authority() -> None:
    artifact = RawReadArtifact(
        url="https://docs.example.com/pulls",
        content="pull limits",
        content_type="text/html",
        retrieval_mode="rendered",
        backend="wigolo",
        latency_ms=2600,
        bytes=180000,
        rendered=True,
    )
    assert artifact.usable is True
    assert not FORBIDDEN_AUTHORITY_FIELDS.intersection(artifact.__dict__)
    assert set(artifact.__dict__) - {"external_metadata"} == set(
        RAW_READ_ARTIFACT_FIELDS
    )


def test_payload_validation_rejects_smuggled_authority() -> None:
    validate_backend_payload(
        {"url": "https://x.example/", "title": "t"}, allowed_fields=("url", "title")
    )
    with pytest.raises(RetrievalContractError, match="authority"):
        validate_backend_payload(
            {"url": "https://x.example/", "confidence": 0.9},
            allowed_fields=("url", "title"),
        )
    with pytest.raises(RetrievalContractError, match="undeclared"):
        validate_backend_payload(
            {"url": "https://x.example/", "snippet": "s"},
            allowed_fields=("url", "title"),
        )


def test_requests_are_declared_and_immutable() -> None:
    read = ReadRequest(url="https://x.example/", max_chars=1200)
    assert read.max_chars == 1200
    assert read.retrieval_mode == "http"
    with pytest.raises(Exception):
        read.url = "https://other.example/"  # type: ignore[misc]
