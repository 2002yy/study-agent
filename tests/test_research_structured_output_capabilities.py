"""Shared provider structured-output capability and gateway contract tests."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from src.llm_client import research_structured_output_capabilities
from src.web.research.model_gateway import (
    ResearchModelGateway,
    merge_research_extra_body,
    with_json_object_contract,
)

_THINKING_OFF = {"thinking": {"type": "disabled"}}


class _FakeCompletions:
    def __init__(self, response: Any = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self._response = response

    def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        return self._response


class _FakeChat:
    def __init__(self, response: Any = None) -> None:
        self.completions = _FakeCompletions(response)


class _FakeClient:
    def __init__(self, response: Any = None) -> None:
        self.chat = _FakeChat(response)

    def with_options(self, **_kwargs: Any) -> "_FakeClient":
        return self


def _ok_response(content: str = '{"ok": true}') -> Any:
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=content, reasoning_content=None),
                finish_reason="stop",
            )
        ],
        usage=SimpleNamespace(
            prompt_tokens=1, completion_tokens=1, total_tokens=2
        ),
    )


def _base_messages() -> list[dict[str, str]]:
    return [
        {"role": "system", "content": "system prompt"},
        {"role": "user", "content": "user payload"},
    ]


def test_capability_lookup_is_key_free_and_profile_scoped() -> None:
    assert research_structured_output_capabilities("deepseek") == (
        "json_object",
        _THINKING_OFF,
    )
    assert research_structured_output_capabilities("openai") == ("json_schema", None)


def test_gateway_extra_body_passthrough_is_transparent_by_default() -> None:
    gateway = ResearchModelGateway(
        provider_profile="openai",
        client=_FakeClient(_ok_response()),
        model_name="shared-model",
        timeout_seconds=20.0,
        max_attempts=1,
    )
    gateway.complete_structured(
        logical_call_id="call:none",
        purpose="purpose",
        messages=_base_messages(),
        audit_payload={},
        response_schema_version="v1",
        parse=lambda raw: raw,
    )
    call = gateway._client.chat.completions.calls[0]  # noqa: SLF001
    assert "extra_body" not in call

    gateway = ResearchModelGateway(
        provider_profile="openai",
        client=_FakeClient(_ok_response()),
        model_name="shared-model",
        timeout_seconds=20.0,
        max_attempts=1,
    )
    gateway.complete_structured(
        logical_call_id="call:extra",
        purpose="purpose",
        messages=_base_messages(),
        audit_payload={},
        response_schema_version="v1",
        parse=lambda raw: raw,
        extra_body=_THINKING_OFF,
    )
    call = gateway._client.chat.completions.calls[0]  # noqa: SLF001
    assert call["extra_body"] == _THINKING_OFF


def test_json_object_contract_helpers() -> None:
    messages = _base_messages()
    contracted = with_json_object_contract(messages, {"type": "object"})
    assert messages[0]["content"] == "system prompt"  # input untouched
    assert contracted[0]["content"].startswith("system prompt")
    assert '"type": "object"' in contracted[0]["content"]
    assert contracted[1] == messages[1]

    with pytest.raises(ValueError, match="leading system message"):
        with_json_object_contract([{"role": "user", "content": "u"}], {})

    assert merge_research_extra_body(None, None) is None
    assert merge_research_extra_body(None, _THINKING_OFF) == _THINKING_OFF
    assert merge_research_extra_body({"a": 1}, _THINKING_OFF) == {
        "thinking": {"type": "disabled"},
        "a": 1,
    }
    assert merge_research_extra_body(_THINKING_OFF, None) == _THINKING_OFF
