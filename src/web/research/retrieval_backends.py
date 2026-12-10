"""Authority boundaries shared by retrieval outcome classification."""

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


__all__ = ["FORBIDDEN_AUTHORITY_FIELDS", "RetrievalContractError"]
