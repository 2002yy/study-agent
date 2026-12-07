"""Provider capability and option forwarding on the live transport."""

from types import SimpleNamespace

import pytest

from src import llm_client

_THINKING_OFF = {"thinking": {"type": "disabled"}}


def test_capability_lookup_is_key_free_and_profile_scoped() -> None:
    assert llm_client.research_structured_output_capabilities("deepseek") == (
        "json_object", _THINKING_OFF,
    )
    assert llm_client.research_structured_output_capabilities("openai") == (
        "json_schema", None,
    )


@pytest.mark.parametrize("extra_body", [None, _THINKING_OFF])
def test_live_chat_preserves_optional_extra_body(monkeypatch, extra_body):
    calls = []

    def create(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(
            choices=[SimpleNamespace(
                message=SimpleNamespace(content='{"ok": true}'),
                finish_reason="stop",
            )],
            usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1, total_tokens=2),
        )

    client = SimpleNamespace(chat=SimpleNamespace(
        completions=SimpleNamespace(create=create),
    ))
    monkeypatch.setattr(llm_client, "get_client", lambda **_kw: client)
    monkeypatch.setattr(llm_client, "get_model_name", lambda *_a, **_kw: "test-model")
    result = llm_client.chat(
        [{"role": "system", "content": "Return JSON"},
         {"role": "user", "content": "test"}],
        provider_profile="openai", timeout=20.0, max_tokens=40,
        response_format="json_object", extra_body=extra_body,
        task_name="unconfigured_test_task",
    )
    assert result == '{"ok": true}'
    assert len(calls) == 1
    assert calls[0]["response_format"] == {"type": "json_object"}
    if extra_body is None:
        assert "extra_body" not in calls[0]
    else:
        assert calls[0]["extra_body"] == extra_body
