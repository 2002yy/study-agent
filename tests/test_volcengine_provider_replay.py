from __future__ import annotations

import argparse
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.rag.volcengine_replay import (
    VOLCENGINE_ARK_BASE_URL,
    VolcengineArkReplayProvider,
)
from tools import run_rag_provider_replay


def _install_fake_openai(monkeypatch, captured: dict) -> None:
    class FakeCompletions:
        def create(self, **kwargs):
            captured["request"] = kwargs
            return SimpleNamespace(
                id="ark-response-1",
                choices=[
                    SimpleNamespace(
                        finish_reason="stop",
                        message=SimpleNamespace(
                            content=(
                                '{"refused":false,"answer":"ok",'
                                '"assertions":[{"text":"ok",'
                                '"cited_sources":["python_requests.md"]}]}'
                            )
                        ),
                    )
                ],
                usage=SimpleNamespace(
                    prompt_tokens=10,
                    completion_tokens=8,
                    total_tokens=18,
                ),
            )

    class FakeOpenAI:
        def __init__(self, **kwargs):
            captured["client"] = kwargs
            self.chat = SimpleNamespace(completions=FakeCompletions())

    monkeypatch.setitem(sys.modules, "openai", SimpleNamespace(OpenAI=FakeOpenAI))


def test_volcengine_replay_keeps_ark_configuration_but_cannot_send(
    monkeypatch,
):
    captured: dict = {}
    _install_fake_openai(monkeypatch, captured)
    monkeypatch.delenv("VOLCENGINE_API_KEY", raising=False)
    monkeypatch.setenv("ARK_API_KEY", "ark-secret")

    provider = VolcengineArkReplayProvider(
        model_profile="pro",
        model_name="ep-20260729-study-agent",
        temperature=0.0,
        max_tokens=700,
        timeout=60.0,
    )
    with pytest.raises(RuntimeError, match="Live replay requires DeepSeek Flash"):
        provider.complete([{"role": "user", "content": "test"}])

    assert provider.provider_profile == "volcengine"
    assert provider.model_name == "ep-20260729-study-agent"
    assert captured["client"]["api_key"] == "ark-secret"
    assert captured["client"]["base_url"] == VOLCENGINE_ARK_BASE_URL
    assert "request" not in captured


def test_volcengine_specific_key_wins_over_ark_alias(monkeypatch):
    captured: dict = {}
    _install_fake_openai(monkeypatch, captured)
    monkeypatch.setenv("VOLCENGINE_API_KEY", "volcengine-secret")
    monkeypatch.setenv("ARK_API_KEY", "ark-secret")

    VolcengineArkReplayProvider(model_name="ep-model")

    assert captured["client"]["api_key"] == "volcengine-secret"


def test_volcengine_replay_rejects_missing_key_and_invalid_identity(monkeypatch):
    captured: dict = {}
    _install_fake_openai(monkeypatch, captured)
    monkeypatch.delenv("VOLCENGINE_API_KEY", raising=False)
    monkeypatch.delenv("ARK_API_KEY", raising=False)

    with pytest.raises(RuntimeError, match="API_KEY"):
        VolcengineArkReplayProvider(model_name="ep-model")

    monkeypatch.setenv("ARK_API_KEY", "ark-secret")
    with pytest.raises(RuntimeError, match="single line"):
        VolcengineArkReplayProvider(model_name="ep-model\nother")
    with pytest.raises(RuntimeError, match="standard Ark"):
        VolcengineArkReplayProvider(
            model_name="ep-model",
            base_url="https://ark.cn-beijing.volces.com/api/plan/v3",
        )
    with pytest.raises(RuntimeError, match="standard Ark"):
        VolcengineArkReplayProvider(
            model_name="ep-model",
            base_url="https://ark.cn-beijing.volces.com/api/coding/v3",
        )


@pytest.mark.parametrize("provider, profile", [("volcengine", "flash"), ("deepseek", "pro")])
def test_runner_rejects_other_models_before_creating_clients(provider, profile):
    args = argparse.Namespace(model_profile=profile, temperature=0, max_tokens=700, timeout=60)
    with pytest.raises(ValueError, match="DeepSeek Flash"):
        run_rag_provider_replay._build_provider(args, provider)


def test_manual_workflow_has_bounded_smoke_and_full_modes():
    workflow = Path(".github/workflows/rag-provider-replay.yml").read_text(
        encoding="utf-8"
    )

    assert "replay_scope:" in workflow
    assert "- smoke" in workflow
    assert "- full" in workflow
    assert "SMOKE_CASE_ID: clean_requests_session" in workflow
    assert 'scope_args=(--case-id "$SMOKE_CASE_ID")' in workflow
    assert "inputs.replay_scope == 'full'" in workflow
    assert "Full replay must execute all 10 gold cases." in workflow
    assert "Smoke replay must execute exactly one case." in workflow


def test_manual_workflow_only_accepts_deepseek_flash():
    import yaml

    workflow = Path(".github/workflows/rag-provider-replay.yml").read_text(encoding="utf-8")
    replay = yaml.safe_load(workflow)["jobs"]["replay"]
    assert replay["env"]["SELECTED_PROVIDER"] == "deepseek"
    assert "secrets.DEEPSEEK_API_KEY" in workflow
    assert "secrets.VOLCENGINE_API_KEY" not in workflow
    assert "secrets.ARK_API_KEY" not in workflow
    assert "inputs.base_url" not in workflow
    assert "--model-profile flash" in workflow
    assert 'provider.get("model_name") != "deepseek-flash"' in workflow
