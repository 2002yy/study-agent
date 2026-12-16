"""Test-startup isolation from a developer's production ``.env`` file.

``src.llm_client`` intentionally calls ``load_dotenv()`` at import time for the
real application.  A test process must not inherit that behavior: the project
root in this workspace may contain a live ``.env`` with paid providers enabled
or provider keys present.  This guard runs before any business module is
imported and both sets an explicit environment flag and makes python-dotenv's
file loader a no-op for the rest of the test process.
"""
from __future__ import annotations

import os
from typing import Any

DOTENV_DISABLE_ENV = "STUDY_AGENT_DISABLE_DOTENV"

# Deployment credentials and paid-provider switches must not sit in the test
# process while pytest collects modules.  The per-test hermetic fixture still
# clears them for each test (for values a test or plugin sets later).
AMBIENT_CREDENTIAL_ENV_NAMES: tuple[str, ...] = (
    "DEEPSEEK_API_KEY",
    "OPENAI_API_KEY",
    "OPENROUTER_API_KEY",
    "SILICONFLOW_API_KEY",
    "LOCAL_API_KEY",
    "BRAVE_SEARCH_API_KEY",
    "FIRECRAWL_API_KEY",
    "RAG_EMBEDDING_API_KEY",
    "GITHUB_TOKEN",
    "GH_TOKEN",
    "STUDY_AGENT_API_TOKEN",
    "WEB_RESEARCH_LOCAL_VISION_API_KEY",
    "VOLCENGINE_API_KEY",
    "ARK_API_KEY",
)

AMBIENT_DEPLOYMENT_ENV_NAMES: tuple[str, ...] = (
    "WEB_ENABLE_SEARXNG",
    "NEWS_ENABLE_SEARXNG",
    "WEB_ENABLE_BING_RSS",
    "WEB_ENABLE_DUCKDUCKGO",
    "WEB_DUCKDUCKGO_PROXY",
    "WEB_DEEPSEEK_SEARCH_ENABLED",
    "WEB_DEEPSEEK_SEARCH_MAX_REQUESTS",
    "WEB_DEEPSEEK_SEARCH_AUTHORIZATION_ID",
    "WEB_DEEPSEEK_FETCH_ENABLED",
    "WEB_DEEPSEEK_FETCH_MAX_REQUESTS",
    "WEB_DEEPSEEK_FETCH_AUTHORIZATION_ID",
    "WEB_PAID_TOOL_AUDIT_LOG",
    "SAFE_HTTP_DOH_URL",
    "STUDY_AGENT_ALLOW_TEST_NETWORK",
    "STUDY_AGENT_RUNTIME_DB",
    "STUDY_AGENT_CURRENT_EXPORT_DIR",
    "STUDY_AGENT_ARCHIVE_EXPORT_DIR",
    "LLM_SPEND_CAP_CNY",
    "LLM_SPEND_INPUT_CNY_PER_MTOK",
    "LLM_SPEND_OUTPUT_CNY_PER_MTOK",
    "LLM_SPEND_DEFAULT_MAX_TOKENS",
    "LLM_SPEND_EXPERIMENT_ID",
    "LLM_SPEND_EXPERIMENT_CAP_CNY",
    "LLM_SPEND_LEDGER_DB",
    "LLM_EXPERIMENT_ALLOWED_MODELS",
    "STUDY_AGENT_SETTLEMENT_ADMISSION",
)


def scrub_ambient_environment() -> None:
    """Remove real deployment credentials/switches before test collection."""

    for name in (*AMBIENT_CREDENTIAL_ENV_NAMES, *AMBIENT_DEPLOYMENT_ENV_NAMES):
        os.environ.pop(name, None)


def isolate_test_startup() -> None:
    """Scrub ambient credentials and block dotenv before business imports."""

    scrub_ambient_environment()
    disable_dotenv_loading()


def disable_dotenv_loading() -> None:
    """Prevent python-dotenv from loading a project ``.env`` in this process."""

    os.environ[DOTENV_DISABLE_ENV] = "1"
    try:
        import dotenv
    except ModuleNotFoundError:
        return

    def _disabled_for_tests(*_args: Any, **_kwargs: Any) -> bool:
        return False

    _disabled_for_tests.__name__ = "_dotenv_disabled_for_tests"
    dotenv.load_dotenv = _disabled_for_tests
