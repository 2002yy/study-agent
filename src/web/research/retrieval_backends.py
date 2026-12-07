"""Request, result and authority boundaries for standalone read backends.

External metadata is inert: a backend cannot grant evidence or Gate authority.
The retired search protocol and retrieval invocation ledger are not used by
these adapters.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol, Sequence

# ---------------------------------------------------------------------------
# Boundaries
# ---------------------------------------------------------------------------

RAW_READ_ARTIFACT_FIELDS = (
    "url",
    "content",
    "content_type",
    "retrieval_mode",
    "backend",
    "latency_ms",
    "bytes",
    "rendered",
    "cache_hit",
    # §94 P2-A0: canonical retrieval outcome (failure_taxonomy.RETRIEVAL_STATES)
    # and the policy half of why the attempt did or did not run. Optional so
    # existing backends and consumers keep working unchanged.
    "retrieval_state",
    "retrieval_policy",
)

# Names that must never appear as first-class contract fields: they belong to
# local authority (assessment / extraction / support / Gate), not to a backend.
FORBIDDEN_AUTHORITY_FIELDS = frozenset(
    {
        "evidence",
        "evidence_id",
        "support",
        "support_type",
        "relation",
        "claim_confidence",
        "confidence",
        "gate",
        "gate_status",
        "eligibility",
        "answer_relevant",
        "relevance",
        "quality_score",
    }
)

class RetrievalContractError(ValueError):
    """Raised when a backend payload violates the frozen contract."""


# ---------------------------------------------------------------------------
# Requests / results
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ReadRequest:
    url: str
    max_chars: int = 6000
    timeout_seconds: float | None = None
    retrieval_mode: str = "http"


@dataclass(frozen=True)
class RawReadArtifact:
    url: str
    content: str = ""
    content_type: str = ""
    retrieval_mode: str = "http"
    backend: str = ""
    latency_ms: float = 0.0
    bytes: int = 0
    # None means "no reliable backend signal" - never guessed from latency.
    rendered: bool | None = None
    cache_hit: bool | None = None
    # §94 P2-A0: canonical outcome of this retrieval. Named ``retrieval_state``
    # rather than ``failure_state`` because it also describes success. Empty
    # means "not classified yet" - a backend that declares nothing is treated as
    # unclassified, never as success.
    retrieval_state: str = ""
    # ``{"attempted", "skip_reason", "breaker_state", "backend"}`` from
    # failure_taxonomy.RetrievalOutcome.to_policy_dict(). Empty for an ordinary
    # attempted read.
    retrieval_policy: Mapping[str, Any] = field(default_factory=dict)
    external_metadata: Mapping[str, Any] = field(default_factory=dict)

    @property
    def usable(self) -> bool:
        return bool(self.content.strip())

    @property
    def attempted(self) -> bool:
        """False only when a policy skip is recorded (the URL was never read)."""

        policy = self.retrieval_policy
        if isinstance(policy, Mapping) and "attempted" in policy:
            return bool(policy.get("attempted"))
        return True


class ReadBackend(Protocol):
    name: str

    def fetch(self, request: ReadRequest) -> RawReadArtifact:
        ...


def validate_read_artifact(artifact: RawReadArtifact) -> None:
    """Enforce the §94 A0 outcome contract on one read artifact.

    A backend may declare ``retrieval_state`` freely, but whatever it declares
    must be a canonical state, must not smuggle local authority, and a policy
    skip must not claim anything about the URL. Unclassified (empty) is allowed:
    it means "nobody said", which is never treated as success.
    """

    from src.web.research.failure_taxonomy import (
        RETRIEVAL_STATES,
        RetrievalOutcome,
        assert_no_authority_fields,
        assert_no_url_truth_from_skip,
        assert_retrieval_outcome,
    )

    state = str(artifact.retrieval_state or "")
    if state and state not in RETRIEVAL_STATES:
        raise RetrievalContractError(f"unknown retrieval_state: {state!r}")
    policy = artifact.retrieval_policy
    if policy:
        assert_no_authority_fields(policy)
        assert_retrieval_outcome(
            RetrievalOutcome(
                state=state or "backend_failure",
                attempted=bool(policy.get("attempted")),
                skip_reason=str(policy.get("skip_reason") or ""),
                breaker_state=str(policy.get("breaker_state") or ""),
                backend=str(policy.get("backend") or artifact.backend),
            )
        )
        assert_no_url_truth_from_skip(
            RetrievalOutcome(
                state=state or "backend_failure",
                attempted=bool(policy.get("attempted")),
            )
        )


def validate_backend_payload(
    payload: Mapping[str, Any], *, allowed_fields: Sequence[str]
) -> None:
    """Reject payloads that smuggle local authority into the contract."""

    if not isinstance(payload, Mapping):
        raise RetrievalContractError("backend payload must be a mapping")
    forbidden = FORBIDDEN_AUTHORITY_FIELDS.intersection(payload)
    if forbidden:
        raise RetrievalContractError(
            "backend payload may not carry local authority fields: "
            + ", ".join(sorted(forbidden))
        )
    extra = set(payload) - set(allowed_fields) - {"external_metadata"}
    if extra:
        raise RetrievalContractError(
            "backend payload has undeclared fields (move them to "
            "external_metadata): " + ", ".join(sorted(extra))
        )


__all__ = [
    "FORBIDDEN_AUTHORITY_FIELDS",
    "RAW_READ_ARTIFACT_FIELDS",
    "RawReadArtifact",
    "ReadBackend",
    "ReadRequest",
    "RetrievalContractError",
    "validate_backend_payload",
    "validate_read_artifact",
]
