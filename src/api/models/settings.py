"""Pydantic models for runtime settings endpoints."""

from __future__ import annotations

from pydantic import BaseModel, Field


class RuntimeSettingsPatch(BaseModel):
    selected_role: str | None = None
    selected_mode: str | None = None
    selected_model: str | None = None
    relationship_mode: str | None = None
    entry_mode: str | None = None
    performance_mode: str | None = None
    context_mode: str | None = None
    memory_mode: str | None = None
    debug_mode: bool | None = None
    safe_mode: bool | None = None
    rag_enabled: bool | None = None
    rag_retrieval_mode: str | None = None
    rag_search_top_k: int | None = Field(default=None, ge=1, le=20)
    rag_chat_top_k: int | None = Field(default=None, ge=1, le=20)
    rag_top_k: int | None = Field(default=None, ge=1, le=20)
    rag_min_score: float | None = Field(default=None, ge=0)
    web_policy: str | None = None
    memory_policy: str | None = None
    memory_association: bool | None = Field(default=None, strict=True)
    cloud_context_policy: str | None = None
    show_model_reasoning: bool | None = Field(default=None, strict=True)
    enter_to_send: bool | None = Field(default=None, strict=True)
    attachment_vision_enabled: bool | None = Field(default=None, strict=True)
    reasoning_retention_days: int | None = Field(
        default=None, ge=0, le=3650, strict=True
    )


class RuntimeSettingsResponse(BaseModel):
    settings: dict
    options: dict
    runtime_profile: dict
    warnings: list[str]


class ReasoningStorageStatsResponse(BaseModel):
    chat_turns: int = 0
    group_messages: int = 0
    chat_reasoning_bytes: int = 0
    group_reasoning_bytes: int = 0
    reasoning_bytes: int = 0
    database_bytes: int = 0
    oldest_created_at: str | None = None
    retention_days: int = 0
    pruned: dict | None = None


class ReasoningClearResponse(BaseModel):
    chat_turns_cleared: int = 0
    group_messages_cleared: int = 0
    bytes_cleared: int = 0
    vacuumed: bool = False
    stats: ReasoningStorageStatsResponse
