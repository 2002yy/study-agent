"""Single-attempt request/result contracts for standalone reader adapters.

The old multi-backend orchestration and routing policy are retired.
The standalone browser executor still exchanges the original immutable types.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol


class BackendExecutor(Protocol):
    """One backend's ability to perform a single attempt."""

    name: str

    def execute(self, request: "ChainAttemptRequest") -> "ChainStepResult":
        ...


@dataclass(frozen=True)
class ChainAttemptRequest:
    """What one backend attempt is told. Invocation-local, never durable."""

    candidate_id: str
    url: str
    host: str
    backend: str
    chain_step: int
    outer_attempt_number: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "url": self.url,
            "host": self.host,
            "backend": self.backend,
            "chain_step": self.chain_step,
            "outer_attempt_number": self.outer_attempt_number,
        }


@dataclass(frozen=True)
class ChainStepResult:
    """One backend attempt's outcome, as the executor reports it."""

    backend: str
    retrieval_state: str
    attempted: bool = True
    usable_content: bool = False
    content: str = ""
    adequacy_reason: str = ""
    cost: Mapping[str, Any] = field(default_factory=dict)
    policy: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "backend": self.backend,
            "retrieval_state": self.retrieval_state,
            "attempted": bool(self.attempted),
            "usable_content": bool(self.usable_content),
            "adequacy_reason": self.adequacy_reason,
            "cost": dict(self.cost),
        }


__all__ = ["BackendExecutor", "ChainAttemptRequest", "ChainStepResult"]
