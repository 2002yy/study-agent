"""Runtime settings endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from src import llm_spend_guard as spend
from src.llm_usage import process_usage
from src.api.models.common import RoleListResponse, RoleResponse
from src.api.models.settings import (
    ReasoningClearResponse,
    ReasoningStorageStatsResponse,
    RuntimeSettingsPatch,
    RuntimeSettingsResponse,
)
from src.constants import (
    ATMOS_OPTIONS,
    ENTRY_OPTIONS,
    MODEL_OPTIONS,
    MODE_OPTIONS,
    PERFORMANCE_OPTIONS,
    ROLE_LABELS,
    ROLE_OPTIONS,
)
from src.application.helpers import (
    load_frontend_settings,
    role_payload,
    runtime_settings_payload,
    validate_choice,
    write_frontend_settings,
)
from src.external_data_policy import (
    CLOUD_CONTEXT_POLICIES,
    WEB_POLICIES,
    normalize_cloud_context_policy,
    normalize_web_policy,
)
from src.mode_manager import (
    set_memory_mode,
    update_debug_mode,
    update_entry_mode,
    update_interaction_mode,
    update_performance_mode,
    update_safe_mode,
)

router = APIRouter(tags=["settings"])


def _budget_snapshot() -> dict[str, int | str]:
    """Display only. A reservation is an upper bound, never a provider charge."""
    try:
        if spend.experiment_id():
            totals = spend.experiment_spend()
            if totals is None:
                return {"scope": "unavailable"}
            return {
                "scope": "experiment",
                **({"gross_reserved_micros": totals["gross_reserved_micros"]}
                   if "gross_reserved_micros" in totals else {}),
                "cap_micros": totals["cap_micros"],
                "reserved_micros": totals["reserved_micros"],
                "remaining_micros": totals["remaining_micros"],
                "calls": totals["calls"],
            }
        cap = spend.spend_cap_cny()
        if cap is None:
            return {"scope": "unconfigured"}
        limit = round(cap * 1_000_000)
        reserved = round(spend.spent_cny() * 1_000_000)
        return {
            "scope": "process",
            "cap_micros": limit,
            "reserved_micros": reserved,
            "remaining_micros": max(0, limit - reserved),
        }
    except Exception:
        # Settings must remain usable if a ledger is busy or not initialized.
        return {"scope": "unavailable"}


def _runtime_settings_with_external_policy() -> RuntimeSettingsResponse:
    response = runtime_settings_payload()
    stored = load_frontend_settings()
    settings = dict(response.settings)
    options = dict(response.options)
    settings["web_policy"] = normalize_web_policy(
        str(stored.get("web_policy", "auto"))
    )
    settings["cloud_context_policy"] = normalize_cloud_context_policy(
        str(stored.get("cloud_context_policy", "allow_local_evidence"))
    )
    options["web_policies"] = list(WEB_POLICIES)
    options["cloud_context_policies"] = list(CLOUD_CONTEXT_POLICIES)
    return RuntimeSettingsResponse(
        settings=settings,
        options=options,
        runtime_profile={
            **response.runtime_profile,
            "budget": _budget_snapshot(),
            "process_usage": process_usage(),
        },
        warnings=response.warnings,
    )


@router.get("/runtime/settings", response_model=RuntimeSettingsResponse)
def get_runtime_settings() -> RuntimeSettingsResponse:
    return _runtime_settings_with_external_policy()


@router.patch("/runtime/settings", response_model=RuntimeSettingsResponse)
def patch_runtime_settings(request: RuntimeSettingsPatch) -> RuntimeSettingsResponse:
    frontend_settings = load_frontend_settings()
    if request.context_mode is not None:
        frontend_settings["context_mode"] = validate_choice(
            request.context_mode, ("", "none", "fast", "light", "deep", "archive"), "context_mode"
        )
    if request.selected_role is not None:
        frontend_settings["selected_role"] = validate_choice(
            request.selected_role, ROLE_OPTIONS, "selected_role"
        )
    if request.selected_mode is not None:
        frontend_settings["selected_mode"] = validate_choice(
            request.selected_mode, MODE_OPTIONS, "selected_mode"
        )
    if request.selected_model is not None:
        validate_choice(request.selected_model, MODEL_OPTIONS, "selected_model")
        frontend_settings["selected_model"] = "flash"
    if request.rag_enabled is not None:
        frontend_settings["rag_enabled"] = request.rag_enabled
    if request.rag_retrieval_mode is not None:
        frontend_settings["rag_retrieval_mode"] = validate_choice(
            request.rag_retrieval_mode,
            ("lexical", "vector", "hybrid", "backend_vector"),
            "rag_retrieval_mode",
        )
    if request.rag_top_k is not None:
        frontend_settings["rag_search_top_k"] = request.rag_top_k
        frontend_settings["rag_chat_top_k"] = request.rag_top_k
    if request.rag_search_top_k is not None:
        frontend_settings["rag_search_top_k"] = request.rag_search_top_k
    if request.rag_chat_top_k is not None:
        frontend_settings["rag_chat_top_k"] = request.rag_chat_top_k
    if request.rag_min_score is not None:
        frontend_settings["rag_min_score"] = request.rag_min_score
    if request.memory_association is not None:
        frontend_settings["memory_association"] = request.memory_association
    if request.memory_policy is not None:
        frontend_settings["memory_policy"] = validate_choice(
            request.memory_policy, ("off", "ask", "auto"), "memory_policy"
        )
    if request.web_policy is not None:
        frontend_settings["web_policy"] = validate_choice(
            request.web_policy, WEB_POLICIES, "web_policy"
        )
    if request.cloud_context_policy is not None:
        frontend_settings["cloud_context_policy"] = validate_choice(
            request.cloud_context_policy,
            CLOUD_CONTEXT_POLICIES,
            "cloud_context_policy",
        )
    if request.show_model_reasoning is not None:
        frontend_settings["show_model_reasoning"] = request.show_model_reasoning
    if request.enter_to_send is not None:
        frontend_settings["enter_to_send"] = request.enter_to_send
    if request.attachment_vision_enabled is not None:
        frontend_settings["attachment_vision_enabled"] = (
            request.attachment_vision_enabled
        )
    if request.reasoning_retention_days is not None:
        frontend_settings["reasoning_retention_days"] = request.reasoning_retention_days
    write_frontend_settings(frontend_settings)

    if request.reasoning_retention_days is not None and request.reasoning_retention_days > 0:
        try:
            from src.application.reasoning_storage import apply_reasoning_retention
            from src.application.runtime_repository import get_runtime_repository

            apply_reasoning_retention(
                get_runtime_repository().database,
                request.reasoning_retention_days,
            )
        except Exception:
            # Saving the preference succeeds; retention retries on next open/startup.
            pass

    if request.relationship_mode is not None:
        update_interaction_mode(
            validate_choice(request.relationship_mode, ATMOS_OPTIONS, "relationship_mode")
        )
    if request.entry_mode is not None:
        update_entry_mode(validate_choice(request.entry_mode, ENTRY_OPTIONS, "entry_mode"))
    if request.performance_mode is not None:
        update_performance_mode(
            validate_choice(request.performance_mode, PERFORMANCE_OPTIONS, "performance_mode")
        )
    if request.memory_mode is not None:
        set_memory_mode(
            validate_choice(
                request.memory_mode,
                ("readonly", "preview", "confirm_write", "locked"),
                "memory_mode",
            )
        )
    if request.debug_mode is not None:
        update_debug_mode(request.debug_mode)
    if request.safe_mode is not None:
        update_safe_mode(request.safe_mode)
    return _runtime_settings_with_external_policy()


@router.get(
    "/runtime/reasoning-storage", response_model=ReasoningStorageStatsResponse
)
def get_reasoning_storage() -> ReasoningStorageStatsResponse:
    from src.application.reasoning_storage import (
        apply_reasoning_retention,
        reasoning_storage_stats,
    )
    from src.application.runtime_repository import get_runtime_repository

    database = get_runtime_repository().database
    retention = int(load_frontend_settings().get("reasoning_retention_days") or 0)
    pruned = apply_reasoning_retention(database, retention)
    stats = reasoning_storage_stats(database)
    stats["retention_days"] = retention
    if pruned["chat_turns_cleared"] or pruned["group_messages_cleared"]:
        stats["pruned"] = pruned
    return ReasoningStorageStatsResponse(**stats)


@router.post(
    "/runtime/reasoning-storage/clear", response_model=ReasoningClearResponse
)
def clear_reasoning_storage() -> ReasoningClearResponse:
    from src.application.reasoning_storage import (
        clear_reasoning,
        reasoning_storage_stats,
        reclaim_reasoning_space,
    )
    from src.application.runtime_repository import get_runtime_repository

    database = get_runtime_repository().database
    cleared = clear_reasoning(database)
    vacuumed = reclaim_reasoning_space(database)
    stats = reasoning_storage_stats(database)
    stats["retention_days"] = int(
        load_frontend_settings().get("reasoning_retention_days") or 0
    )
    return ReasoningClearResponse(
        **cleared,
        vacuumed=vacuumed,
        stats=ReasoningStorageStatsResponse(**stats),
    )


@router.get("/roles", response_model=RoleListResponse)
def get_roles() -> RoleListResponse:
    roles = [
        {"id": role_id, "label": ROLE_LABELS.get(role_id, role_id), "summary": role_payload(role_id).summary}
        for role_id in ROLE_OPTIONS
    ]
    return RoleListResponse(roles=roles)


@router.get("/roles/{role_id}", response_model=RoleResponse)
def get_role(role_id: str) -> RoleResponse:
    return role_payload(role_id)
