"""R50: guard the combined retirement against dangling in-repo references."""

import ast
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REMOVED_MODULES = {
    "learner_state_parity_observer", "learner_state_shadow_seam",
    "shadow_isolation", "shadow_telemetry_sink", "learner_state_parity",
    "rq1c_qualification_guardrails", "run_rq1c_bounded_qualification",
    "run_rq1c_protocol_probes", "run_rq1c_bounded_qualification_core",
    "run_rq1c_protocol_probes_core",
}
REMOVED_SYMBOLS = {
    "PlanningRound", "SemanticQueryPlanner", "bounded_session_factory",
    "plan_backup_query", "semantic_completion", "active_semantic_episode",
    "ResearchSemanticSession", "ResearchEpisode", "ResearchDecision",
    "configured_completion", "episode_context",
    "_observe_turn_shadow", "BestEffortTelemetry", "LearnerStateParityCollector",
    "observe_shadow_for_turn", "publish_shadow_observation", "shadow_read_enabled",
    "LEARNER_STATE_SHADOW_READ", "BSEARCH_STANDARD_SHADOW_LOG",
    "shadow_telemetry", "run_shadow_bounded", "submit_shadow_bounded",
}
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
            issues.append((name, text.count("\n", 0, match.start()) + 1, match.group()))
        if path.suffix != ".py":
            continue
        tree = ast.parse(text, filename=name)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "record_tool_trace":
                for keyword in node.keywords:
                    if keyword.arg in {"semantic_episode", "semantic_events"}:
                        issues.append((name, node.lineno, keyword.arg))
            if isinstance(node, ast.Call) and isinstance(node.func, (ast.Name, ast.Attribute)):
                call_name = node.func.id if isinstance(node.func, ast.Name) else node.func.attr
                if call_name == "recover_public_research":
                    for keyword in node.keywords:
                        if keyword.arg == "semantic_session":
                            issues.append((name, node.lineno, keyword.arg))
            if isinstance(node, ast.Import) and any(alias.name == "src.web.semantic_recovery" for alias in node.names):
                issues.append((name, node.lineno, "src.web.semantic_recovery"))
            if isinstance(node, ast.ImportFrom):
                module = node.module or ""
                if module == "src.web.semantic_recovery":
                    issues.append((name, node.lineno, module))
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
