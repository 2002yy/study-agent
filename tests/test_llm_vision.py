"""Native DeepSeek image input reservation: no provider calls."""
from __future__ import annotations

import base64
import copy
import json
from types import SimpleNamespace

import pytest

from src.llm_vision import (
    DEEPSEEK_IMAGE_TOKEN_UPPER,
    deepseek_native_vision,
    request_prompt_upper,
)
from src.tools.research_visual import visual_model_enabled

BASE = "https://api.deepseek.com/v1"
MODEL = "deepseek-flash"
IMAGE = "data:image/jpeg;base64," + base64.b64encode(b"x" * 90000).decode("ascii")


def payload(count=1):
    return {"model": MODEL, "messages": [{"role": "user", "content": [
        {"type": "text", "text": "Check the frames"},
        *[{"type": "image_url", "image_url": {"url": IMAGE}} for _ in range(count)],
    ]}], "tools": [{"name": "example"}]}


def raw(value):
    return len(json.dumps([value], ensure_ascii=True, sort_keys=True, default=str))


@pytest.mark.parametrize("model", ["deepseek-flash", "deepseek-v4-flash", "deepseek-v4-flash-vision-exp"])
def test_official_flash_is_native_vision(model):
    assert deepseek_native_vision(model, BASE)
    assert deepseek_native_vision(model, "https://api.deepseek.com/")
    assert not deepseek_native_vision(model, "https://proxy.example/v1")


def test_only_image_transport_field_is_replaced_and_each_occurrence_counts():
    actual = payload(6)
    actual["messages"][0]["content"][0]["text"] = "literal text: " + IMAGE
    original = copy.deepcopy(actual)
    expected = copy.deepcopy(actual)
    for part in expected["messages"][0]["content"][1:]:
        part["image_url"]["url"] = "<inline image>"
    upper = request_prompt_upper(actual, model=MODEL, base_url=BASE)
    assert upper == raw(expected) + 6 * DEEPSEEK_IMAGE_TOKEN_UPPER
    assert upper < raw(actual)
    assert actual == original


def test_unknown_endpoint_or_model_is_not_discounted():
    actual = payload()
    for model, base in [("deepseek-v4-pro", BASE), (MODEL, "http://127.0.0.1:8091/v1"),
                        (MODEL, "https://api.deepseek.com.evil.example/v1")]:
        assert request_prompt_upper(actual, model=model, base_url=base) == raw(actual)
    actual["extra_body"] = {"messages": []}
    assert request_prompt_upper(actual, model=MODEL, base_url=BASE) == raw(actual)


def test_external_image_retains_url_count_plus_token_bound():
    actual = payload()
    actual["messages"][0]["content"][1]["image_url"]["url"] = "https://example.org/image.png"
    assert request_prompt_upper(actual, model=MODEL, base_url=BASE) == raw(actual) + 1024


def test_native_capability_selection_and_disable(monkeypatch):
    monkeypatch.setenv("WEB_RESEARCH_VISION_ENABLED", "1")
    monkeypatch.delenv("WEB_RESEARCH_VISION_MODEL", raising=False)
    monkeypatch.setattr("src.llm_client.get_provider_settings", lambda: SimpleNamespace(
        profile_name="deepseek", base_url=BASE))
    monkeypatch.setattr("src.llm_client.get_model_name", lambda p: MODEL if p == "flash" else "deepseek-v4-pro")
    assert visual_model_enabled("flash")
    assert not visual_model_enabled("pro")
    monkeypatch.setenv("WEB_RESEARCH_VISION_MODEL", "deepseek:deepseek-v4-pro")
    assert not visual_model_enabled("pro")
    monkeypatch.setenv("WEB_RESEARCH_VISION_ENABLED", "0")
    assert not visual_model_enabled("flash")


def test_actual_reservation_uses_documented_upper_bound(monkeypatch):
    from src.llm_client import _build_request_kwargs
    reserved = []
    monkeypatch.setattr("src.llm_client.get_provider_settings", lambda *_: SimpleNamespace(base_url=BASE))
    monkeypatch.setattr("src.llm_client.get_model_name", lambda *_, **kw: MODEL)
    monkeypatch.setattr("src.llm_spend_guard.require_allowed_model", lambda *_, **kw: None)
    monkeypatch.setattr("src.llm_spend_guard.enforce_output_limit", lambda n: n)
    monkeypatch.setattr("src.llm_spend_guard.reserve_call", lambda **kw: reserved.append(kw))
    messages = payload(6)["messages"]
    wire = _build_request_kwargs(
        messages=messages, temperature=0.0, model_profile="flash",
        provider_profile="deepseek", task_name="autonomous_research", max_tokens=4096,
        timeout=20, response_format=None, stream=False, tools=[],
        request_max_retries=0,
    )
    assert reserved[0]["prompt_chars"] == request_prompt_upper(wire, model=MODEL, base_url=BASE)
    assert reserved[0]["prompt_chars"] < 10000
    assert reserved[0]["attempts"] == 1
    assert wire["messages"] == messages
