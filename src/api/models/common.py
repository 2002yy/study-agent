"""Pydantic models for session, tool, workflow, and misc endpoints."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from .chat import ChatMessage


class MemoryAvailabilityResponse(BaseModel):
    available: bool


class CancelArchiveQueueResponse(BaseModel):
    session_id: str
    cancelled: bool


class MemoryConsentRevokeResponse(BaseModel):
    model_config = ConfigDict(extra="allow")
    session_id: str
    memory_consent_granted: bool
    revoked_at: str = ""


class RevalidateClaimResponse(BaseModel):
    model_config = ConfigDict(extra="allow")
    claim_id: str
    outcome: str
    revision_id: str | None = None
    unresolved_reason: str | None = None
    head_commit: str | None = None
    freshness_status: str | None = None


class SessionListResponse(BaseModel):
    sessions: list[dict]
    # G4: total matching sessions for the current query, so clients can
    # page through everything instead of only the newest window.
    total: int = 0


class SessionDetailResponse(BaseModel):
    session_id: str
    kind: str
    path: str
    messages: list[ChatMessage]
    settings: dict = Field(default_factory=dict)
    route: dict = Field(default_factory=dict)
    rag: dict = Field(default_factory=dict)
    learning_state: dict = Field(default_factory=dict)
    summary: dict = Field(default_factory=dict)
    navigation: dict = Field(default_factory=dict)
    pedagogy: dict = Field(default_factory=dict)
    latest_attempted_pedagogy: dict = Field(default_factory=dict)
    conversation_instruction: str = ""
    turns: list[dict] = Field(default_factory=list)
    raw: str = ""


class SessionNewResponse(BaseModel):
    session_id: str
    settings: dict


class SessionArchiveResponse(BaseModel):
    session_id: str
    kind: str
    path: str
    archived: bool
    # G12 decision 15: the archive intent was persisted and will execute once
    # the cancelled operation settles.
    queued: bool = False


class SessionTitleUpdateRequest(BaseModel):
    title: str = Field(default="", max_length=120)


class SessionTitleUpdateResponse(BaseModel):
    session: dict


class ToolInvocationRequest(BaseModel):
    args: dict = Field(default_factory=dict)
    run_id: str | None = None


class ToolInvocationResponse(BaseModel):
    tool_name: str
    status: str
    output: dict
    reason: str
    elapsed_ms: int
    run_id: str


class ToolRunCreateRequest(BaseModel):
    tool_name: str = Field(min_length=1)
    args: dict = Field(default_factory=dict)


class ToolRunResponse(BaseModel):
    id: str
    tool_name: str
    args: dict
    args_hash: str
    status: str
    preview: dict
    result: dict
    reason: str
    elapsed_ms: int
    active_operation_id: str | None
    active_operation_started_at: str | None
    previewed_at: str | None
    completed_at: str | None
    version: int
    created_at: str
    updated_at: str


class ToolRunListResponse(BaseModel):
    runs: list[ToolRunResponse]


class ToolListResponse(BaseModel):
    tools: list[dict]


class WorkflowListResponse(BaseModel):
    runs: list[dict]


class WorkflowRunResponse(BaseModel):
    run: dict


class HealthResponse(BaseModel):
    status: str
    service: str
    rag_index_exists: bool
    video_skill: dict = Field(default_factory=dict)


class SearchProviderHealthItem(BaseModel):
    name: str
    role: str
    enabled: bool
    configured: bool
    reachable: bool | None
    search_capable: bool | None
    status: str
    detail: str
    endpoint: str


class SearchProviderHealthResponse(BaseModel):
    status: str
    preferred_provider: str
    probed: bool
    checked_at: str
    providers: list[SearchProviderHealthItem]


class RoleListResponse(BaseModel):
    roles: list[dict]


class RoleResponse(BaseModel):
    id: str
    label: str
    prompt: str
    summary: str
    description: str
