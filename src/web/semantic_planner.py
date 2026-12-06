"""Stable planning identity retained for semantic call admission."""

from __future__ import annotations

from dataclasses import dataclass

SESSION_STAGE = "research_turn_interpretation"


@dataclass(frozen=True)
class PlanningIdentity:
    """Stable identity for one planning round of one operation."""

    operation_id: str
    round_index: int
    stage: str = SESSION_STAGE

    def __post_init__(self) -> None:
        if not isinstance(self.operation_id, str) or not self.operation_id.strip():
            raise ValueError("identity_operation")
        if type(self.round_index) is not int or self.round_index < 0:
            raise ValueError("identity_round")
        if not isinstance(self.stage, str) or not self.stage.strip():
            raise ValueError("identity_stage")

    @property
    def key(self) -> str:
        """Stable, order-independent key for admission and de-duplication."""
        return f"{self.operation_id}#r{self.round_index}#{self.stage}"
