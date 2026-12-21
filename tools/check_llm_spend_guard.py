"""Zero-cost live check: the paid-run cap must stop a call before it is sent.

Runs the real FastAPI app in-process (no network server, no provider call) with
``LLM_SPEND_CAP_CNY`` set to a tiny value and asserts the chat route fails with
the spend guard instead of contacting a provider.

    python tools/check_llm_spend_guard.py            # cap = 0
    python tools/check_llm_spend_guard.py 0.000001   # cap = 1e-6 CNY
"""

from __future__ import annotations

import os
import secrets
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        return _check(Path(directory))


def _check(directory: Path) -> int:
    cap = sys.argv[1] if len(sys.argv) > 1 else "0"
    os.environ["LLM_SPEND_CAP_CNY"] = cap
    os.environ.setdefault("LLM_SPEND_INPUT_CNY_PER_MTOK", "2.5")
    os.environ.setdefault("LLM_SPEND_OUTPUT_CNY_PER_MTOK", "9.0")
    token = secrets.token_urlsafe(24)
    os.environ.update(
        STUDY_AGENT_API_TOKEN=token,
        STUDY_AGENT_RUNTIME_DB=str(directory / "test.db"),
        STUDY_AGENT_CURRENT_EXPORT_DIR=str(directory / "current"),
        STUDY_AGENT_ARCHIVE_EXPORT_DIR=str(directory / "archive"),
        LLM_SPEND_EXPERIMENT_ID="", DEEPSEEK_API_KEY="offline-test",
        LLM_PROVIDER_PROFILE="deepseek", DEEPSEEK_BASE_URL="https://api.deepseek.com",
    )

    from fastapi.testclient import TestClient

    from src.api import app
    from src.llm_spend_guard import reset_spend

    reset_spend()
    with TestClient(app, headers={"X-Study-Agent-Token": token}) as client, patch(
        "openai.resources.chat.completions.Completions.create", side_effect=AssertionError
    ) as sync, patch(
        "openai.resources.chat.completions.AsyncCompletions.create", side_effect=AssertionError
    ) as asynchronous:
        response = client.post(
            "/chat/stream",
            json={
                "user_input": "spend guard live check",
                "selected_role": "auto",
                "selected_mode": "auto",
                "selected_model": "auto",
                "web_policy": "off", "rag_enabled": False,
            },
        )
        sync.assert_not_called()
        asynchronous.assert_not_called()
    body = response.text
    tail = body[-800:].replace("\n", " ")
    print("status", response.status_code)
    print("tail", tail)
    stopped = "spend cap reached" in body or "SpendLimitExceeded" in body
    failed_turn = '"status": "failed"' in body or "event: error" in body
    print("SPEND_GUARD_STOPPED_BEFORE_PROVIDER:", stopped)
    print("TURN_FAILED_FAST:", failed_turn)
    return 0 if stopped else 1


if __name__ == "__main__":
    raise SystemExit(main())
