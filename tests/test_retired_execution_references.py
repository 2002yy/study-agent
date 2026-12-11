"""R50: guard the combined retirement against dangling in-repo references."""

import ast
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REMOVED_MODULES = {
    "failure_taxonomy", "retrieval_backends", "test_failure_taxonomy",
    "ANSWER_SHAPE_CONTRACT",
    "GROUNDED_INPUT_ENV",
    "RESEARCH_ANSWER_GROUNDED_INPUT",
    "browser_honesty",
    "conflict_producer",
    "crawl4ai_browser_executor",
    "crawl4ai_specialist",
    "crawl4ai_worker",
    "feed_parser",
    "grounded_excerpt",
    "grounded_excerpts",
    "grounded_input_enabled",
    "test_browser_honesty",
    "test_crawl4ai_worker_protocol",
    "test_wigolo_http_executor",
    "wigolo_backend",
    "wigolo_http_executor",
    "learner_state_parity_observer", "learner_state_shadow_seam",
    "shadow_isolation", "shadow_telemetry_sink", "learner_state_parity",
    "rq1c_qualification_guardrails", "run_rq1c_bounded_qualification",
    "llm_proposal", "LLM_PROPOSAL_ENV", "RESEARCH_LLM_PROPOSAL",
    "LLM_PROPOSAL_SYSTEM_PROMPT", "llm_proposal_enabled", "parse_proposal_response",
    "parse_followup_proposal", "build_proposal_payload", "proposal_messages",
    "tier1_miss_reason",
    "run_rq1c_protocol_probes", "run_rq1c_bounded_qualification_core",
    "run_rq1c_protocol_probes_core", "semantic_recovery", "research_stop_gate",
    "research_selection_observability", "active_research_evidence_projection",
    "research_read_candidate_factory", "gap_planner", "timing_ledger",
    "answer_coordinator",
}
REMOVED_SYMBOLS = {
    "_apply_pending_active_steering", "_steering_graph_ids",
    "_format_research_source_block",
    "RetrievalOutcome", "RetrievalContractError", "FORBIDDEN_AUTHORITY_FIELDS",
    "assert_retrieval_outcome", "assert_no_url_truth_from_skip",
    "RawReadArtifact", "RAW_READ_ARTIFACT_FIELDS",
    "validate_read_artifact", "validate_backend_payload",
    "test_retrieval_backends",
    "WigoloHttpExecutionPlan", "wigolo_http_execution_plan",
    "reset_run_envelope", "charge_run_envelope",
    "run_envelope_remaining_ms", "run_envelope_spent_ms",
    "RESEARCH_WIGOLO_ESCALATION", "WIGOLO_BROWSER_ESCALATION",
    "RESEARCH_WIGOLO_HTTP_MIN_HARD_SECONDS_LEFT",
    "RESEARCH_WIGOLO_HTTP_RUN_ENVELOPE_SECONDS",
    "ChainAttemptRequest", "ChainStepResult",
    "test_read_escalation_budget", "test_wigolo_reader_policy",
    "CRAWL4AI_SPECIALIST_ENABLED",
    "ConflictClaim",
    "Crawl4AIBridge",
    "Crawl4AIBrowserBackendExecutor",
    "HONESTY_DETAIL",
    "HONESTY_DOWNGRADES",
    "HONESTY_PREFIX_CHARS",
    "PdfDownloadDeadline",
    "WIGOLO_DEFAULT_BASE_URL",
    "WIGOLO_FETCH_MAX_CHARS",
    "WIGOLO_FETCH_PATH",
    "WIGOLO_HEALTH_PATH",
    "WigoloHttpBackendExecutor",
    "WigoloShadowReadBackend",
    "_bounded_pdf_fetch",
    "build_conflict_event",
    "crawl4ai_specialist_status",
    "honesty_outcome",
    "invoke_crawl4ai_specialist",
    "rendered_content_judgement",
    "reset_crawl4ai_specialist",
    "shutdown_crawl4ai_specialist",
    "PlanningRound", "SemanticQueryPlanner", "bounded_session_factory",
    "plan_backup_query", "semantic_completion", "active_semantic_episode",
    "_recover_public_research", "ResearchSemanticSession", "ResearchEpisode",
    "ResearchStopGate", "ResearchStopDecision", "ResearchStopSignal",
    "ResearchStopDecisionKind", "ResearchStopReasonOrEmpty",
    "ResearchSelectionTraceContext", "SelectionAuthorityDiagnostics",
    "CandidatePoolBatchResult", "CandidatePoolCancelled", "CandidatePoolItem",
    "CandidatePoolProgress", "QuerySearchOutcome", "execute_candidate_pool_batch",
    "merge_candidate_pool",
    "GapQueryBatch", "GapSearchIntent", "PlannedGapQuery",
    "focus_claim_surface", "plan_gap_queries", "DEFAULT_QUERIES_PER_GAP",
    "MIN_QUERIES_PER_GAP", "MAX_QUERIES_PER_GAP",
    "SelectionTraceCollector", "SelectionTraceEntry", "SELECTION_TRACE_VERSION",
    "TimingLedger", "RuntimePhaseTiming", "TimedGateway",
    "_record_checkpoint_timing", "_checkpoint_now_ms",
    "CoordinatorResult", "SKIP_DUPLICATE_EVENT",
    "BackendHealthPolicy", "counts_towards_health", "health_key",
    "ResearchModelGateway", "ResearchModelAttemptStart", "ResearchModelCallAudit",
    "ResearchModelResult", "with_json_object_contract", "merge_research_extra_body",
    "MAX_RESEARCH_MODEL_ATTEMPTS", "RESEARCH_MODEL_AUDIT_SCHEMA_VERSION",
    "DiscoveryBackend", "DiscoveryCandidate", "DiscoveryRequest",
    "assert_retrieval_invocations_terminal", "create_retrieval_invocation",
    "finalize_retrieval_invocation", "retrieval_attempt_row", "retrieval_invocation_id",
    "DISCOVERY_CANDIDATE_FIELDS", "RUNNING_RETRIEVAL_STATE", "TERMINAL_RETRIEVAL_STATES",
    "RESEARCH_MODEL_AUDIT_STATUSES",
    "record_selection_authority", "select_candidates_with_model",
    "selection_authority_mode", "parse_selection_response",
    "SELECTION_AUTHORITY_ENV", "SELECTION_AUTHORITY_SYSTEM_PROMPT",
    "SELECTION_SYSTEM_PROMPT", "RESEARCH_SELECTION_AUTHORITY",
    "_observe_turn_shadow", "BestEffortTelemetry", "LearnerStateParityCollector",
    "observe_shadow_for_turn", "publish_shadow_observation", "shadow_read_enabled",
    "LEARNER_STATE_SHADOW_READ", "BSEARCH_STANDARD_SHADOW_LOG",
    "shadow_telemetry", "run_shadow_bounded", "submit_shadow_bounded",
}
REMOVED_MODULES.update({"domain_targeted", "entry_selection"})
REMOVED_SYMBOLS.update({
    "RESEARCH_DOMAIN_TARGETED", "DOMAIN_TARGETED_ENV", "domain_targeted_enabled",
    "rank_domain_urls", "parse_domain_proposal", "domain_proposal_messages",
    "prioritise_sitemap_children",
})
# These module names can also occur as historical payload keys. Check imports,
# not raw tokens, for their names.
RETIRED_RESEARCH_IMPORTS = {
    "computation_step", "atomic_routing", "incremental_budget",
    "read_escalation", "chain_executor",
}
REMOVED_SYMBOLS.update({
    "ComputeRequestError", "parse_compute_request", "build_isolated_program",
    "RESEARCH_ATOMIC_ROUTING", "ATOMIC_ROUTING_ENV", "atomic_routing_enabled",
    "route_missing_atomic_claims", "WEB_RESEARCH_STEERING_BUDGET_POLICY",
    "load_incremental_policy",
})
REMOVED_LOOKUP_HELPERS = {
    "_accepts_keyword", "_remaining_call_timeout", "_gateway_search",
    "_usable_read_count", "_next_unused_variant", "_ask_backup_query",
    "_gateway_warning_text", "_selected_items", "_read_summary", "_SearchGateway",
}


def test_retired_execution_has_no_remaining_tracked_code_references():
    files = subprocess.check_output(
        ["git", "ls-files", "-z"], cwd=ROOT, text=True, encoding="utf-8",
    ).split("\0")
    tokens = re.compile(r"\b(?:" + "|".join(
        sorted(REMOVED_MODULES | REMOVED_SYMBOLS)
    ) + r")\b")
    issues = []
    scanned = 0
    for name in files:
        path = ROOT / name
        if path == Path(__file__) or not path.is_file():
            continue
        if not (
            name.startswith(("src/", "tests/", "tools/", "frontend/", "config/", ".github/"))
            or name in {".env.example", "pyproject.toml", "Dockerfile", "docker-compose.yml"}
        ):
            continue
        if path.suffix not in {".py", ".ts", ".tsx", ".js", ".jsx", ".json",
                               ".yml", ".yaml", ".toml", ".sh", ".ps1", ".bat", ".example"}:
            continue
        # Python accepts a UTF-8 BOM in source; strip it before parsing text.
        text = path.read_text(encoding="utf-8-sig")
        scanned += 1
        # Only report file/line/symbol, never arbitrary configuration or prompt text.
        for match in tokens.finditer(text):
            line_no = text.count("\n", 0, match.start()) + 1
            line = text.splitlines()[line_no - 1].strip()
            # Frozen provenance and a named qualification gate are data, not
            # execution references. Keep the exception to these exact entries.
            if match.group() == "semantic_recovery" and (
                (name == "config/rp1_reviewed_hash_findings.json"
                 and line == '"json_key": "src/web/semantic_recovery.py",')
                or (name == "tests/stage_gates.json"
                    and line == '"semantic_recovery": [')
            ):
                continue
            issues.append((name, line_no, match.group()))
        if path.suffix != ".py":
            continue
        tree = ast.parse(text, filename=name)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                call_name = (
                    func.id if isinstance(func, ast.Name)
                    else func.attr if isinstance(func, ast.Attribute)
                    else ""
                )
                retired_keywords = (
                    {"semantic_episode", "semantic_events"}
                    if call_name == "record_tool_trace"
                    else {"semantic_session"} if call_name == "recover_public_research"
                    else set()
                )
                for keyword in node.keywords:
                    if keyword.arg in retired_keywords:
                        issues.append((name, node.lineno, keyword.arg))
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name in {
                        f"src.web.research.{name}" for name in RETIRED_RESEARCH_IMPORTS
                    } or alias.name in {
                        "src.web.research.selection_authority",
                        "src.web.research.candidate_pool",
                        "src.web.research.selection_trace",
                        "src.web.research.model_gateway",
                    }:
                        issues.append((name, node.lineno, alias.name))
            if isinstance(node, ast.ImportFrom):
                module = node.module or ""
                if module in {
                    f"src.web.research.{name}" for name in RETIRED_RESEARCH_IMPORTS
                } or (
                    module == "src.web.research"
                    and any(alias.name in RETIRED_RESEARCH_IMPORTS for alias in node.names)
                ):
                    issues.append((name, node.lineno, "retired research execution import"))
                if module in {
                    "src.web.research.selection_authority",
                    "src.web.research.candidate_pool",
                    "src.web.research.selection_trace",
                    "src.web.research.model_gateway",
                } or (
                    module == "src.web.research"
                    and any(alias.name in {"selection_authority", "candidate_pool", "selection_trace", "model_gateway"}
                            for alias in node.names)
                ):
                    issues.append((name, node.lineno, "retired selection/pool module"))
                forbidden = (
                    REMOVED_LOOKUP_HELPERS if module.endswith("web_lookup_service")
                    else {"plan_queries"} if module.endswith("semantic_planner")
                    else set()
                )
                for alias in node.names:
                    if alias.name in forbidden or alias.name in REMOVED_MODULES:
                        issues.append((name, node.lineno, alias.name))
            elif isinstance(node, ast.Attribute) and node.attr in REMOVED_LOOKUP_HELPERS | {"plan_queries"}:
                if isinstance(node.value, ast.Name) and node.value.id in {"web_lookup_service", "semantic_planner"}:
                    issues.append((name, node.lineno, node.attr))
    assert scanned > 500, f"unexpectedly incomplete checkout: {scanned} files"
    assert not issues, f"remaining retirement references ({scanned} files scanned): {issues}"
