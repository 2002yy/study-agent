"""Live model reasoning display: opt-in, separate from the answer, never stored."""

from __future__ import annotations

import ast
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from src import llm_client
from src.api import app
from src.mode_manager import RuntimeModes
from src.performance_budget import chat_max_tokens


def _reasoning_chunks():
    """Two reasoning deltas followed by the answer, in provider order."""

    def chunk(*, content=None, reasoning=None, extra=None):
        delta = SimpleNamespace(content=content, reasoning_content=reasoning)
        if extra is not None:
            delta = SimpleNamespace(content=content, model_extra=extra)
        return SimpleNamespace(choices=[SimpleNamespace(delta=delta)])

    return [
        chunk(reasoning="先看条件，"),
        chunk(reasoning="再算结果。"),
        chunk(content="答案"),
    ]


def test_research_real_stack_wrapper_accepts_reasoning_callback():
    path = (
        Path(__file__).resolve().parents[1]
        / "tools"
        / "real_stack_research_test_server.py"
    )
    tree = ast.parse(path.read_text(encoding="utf-8"))
    service = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef) and node.name == "_ResearchChatService"
    )
    method = next(
        node
        for node in service.body
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "stream_async"
    )
    assert "on_reasoning" in [arg.arg for arg in method.args.args]
    super_call = next(
        node
        for node in ast.walk(method)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "stream_async"
    )
    assert any(kw.arg == "on_reasoning" for kw in super_call.keywords)


def test_sync_stream_forwards_reasoning_only_to_the_callback(monkeypatch):
    class _FakeResponse:
        def __iter__(self):
            yield from _reasoning_chunks()

        def close(self):
            pass

    class _FakeCompletions:
        def create(self, **kwargs):
            return _FakeResponse()

    fake_client = SimpleNamespace(
        chat=SimpleNamespace(completions=_FakeCompletions())
    )
    monkeypatch.setattr(llm_client, "get_client", lambda provider_profile=None: fake_client)
    monkeypatch.setattr(
        llm_client,
        "get_model_name",
        lambda model_profile=None, provider_profile=None: "fake-model",
    )

    reasoning: list[str] = []
    content = list(
        llm_client.stream_chat(
            [{"role": "user", "content": "hi"}],
            temperature=None,
            model_profile="flash",
            timeout=10.0,
            task_name="single_chat",
            on_reasoning=reasoning.append,
        )
    )

    assert content == ["答案"]
    assert "".join(reasoning) == "先看条件，再算结果。"


def test_async_stream_accepts_reasoning_in_model_extra_and_omits_it_from_content(monkeypatch):
    class _FakeResponse:
        async def __aiter__(self):
            for item in _reasoning_chunks():
                yield item
            yield SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        delta=SimpleNamespace(
                            content=None,
                            model_extra={"reasoning_content": "补充"},
                        )
                    )
                ]
            )

        async def close(self):
            pass

    class _FakeCompletions:
        async def create(self, **kwargs):
            return _FakeResponse()

    fake_client = SimpleNamespace(
        chat=SimpleNamespace(completions=_FakeCompletions())
    )
    monkeypatch.setattr(
        llm_client,
        "get_async_client",
        lambda provider_profile=None: fake_client,
    )
    monkeypatch.setattr(
        llm_client,
        "get_model_name",
        lambda model_profile=None, provider_profile=None: "fake-model",
    )

    reasoning: list[str] = []

    async def consume():
        return [
            chunk
            async for chunk in llm_client.async_stream_chat(
                [{"role": "user", "content": "hi"}],
                temperature=None,
                model_profile="flash",
                timeout=10.0,
                task_name="single_chat",
                on_reasoning=reasoning.append,
            )
        ]

    content = asyncio.run(consume())

    assert content == ["答案"]
    assert "".join(reasoning) == "先看条件，再算结果。补充"


def test_chat_stream_emits_and_persists_reasoning_apart_from_the_answer(
    runtime_test_context,
):
    from src.application.chat_service import ChatDependencies
    from src.context_builder import build_messages
    from src.router import route_request

    class FakeRagResult:
        status = "skipped"
        context = ""

        def to_dict(self):
            return {"status": self.status, "context": self.context, "result_count": 0}

    async def async_tokens(messages, **kwargs):
        on_reasoning = kwargs.get("on_reasoning")
        assert callable(on_reasoning)
        on_reasoning("先核对条件")
        on_reasoning("，再作答")
        yield "最终"
        yield "答案"

    runtime_test_context.override_chat(
        ChatDependencies(
            load_runtime_modes=lambda: RuntimeModes(
                memory_mode="preview",
                performance_mode="fast",
            ),
            read_memory_bundle=lambda context_mode: {},
            build_role_prompt=lambda role, **kwargs: f"role prompt for {role}",
            route_request=route_request,
            retrieve_local_knowledge=lambda *args, **kwargs: FakeRagResult(),
            build_messages=build_messages,
            chat=lambda *args, **kwargs: "unused",
            stream_chat=lambda *args, **kwargs: iter(["unused"]),
            async_stream_chat=async_tokens,
            chat_max_tokens=chat_max_tokens,
        )
    )
    client = TestClient(app)

    response = client.post(
        "/chat/stream",
        json={
            "user_input": "显示思考过程",
            "selected_role": "march7",
            "selected_mode": "普通",
            "selected_model": "flash",
            "session_id": "reasoning-session",
        },
    )

    assert response.status_code == 200
    body = response.text
    assert 'event: reasoning\ndata: {"text": "先核对条件"}' in body
    assert 'event: reasoning\ndata: {"text": "，再作答"}' in body
    assert body.index("event: reasoning") < body.index("event: token")
    assert 'data: {"text": "最终"}' in body
    assert 'data: {"text": "答案"}' in body
    assert '"reply": "最终答案"' in body
    assert '"reasoning": "先核对条件，再作答"' in body

    turns = runtime_test_context.repository.list_chat_turns("reasoning-session")
    assert len(turns) == 1
    assert turns[0].assistant_message == "最终答案"
    assert turns[0].reasoning == "先核对条件，再作答"
    assert turns[0].reasoning_ms >= 1
    assert turns[0].status == "completed"
    assert "先核对条件" not in turns[0].assistant_message
    assert "先核对条件" not in json.dumps(turns[0].route_snapshot, ensure_ascii=False)

    restored = client.get("/sessions/reasoning-session")
    assert restored.status_code == 200
    detail = restored.json()
    assistant = next(m for m in detail["messages"] if m["role"] == "assistant")
    assert assistant["content"] == "最终答案"
    assert assistant["reasoning"] == "先核对条件，再作答"
    assert assistant["reasoningMs"] >= 1
    assert detail["turns"][0]["reasoning"] == "先核对条件，再作答"
    assert detail["turns"][0]["reasoning_ms"] >= 1
    # The reasoning never substitutes for or leaks into the persisted answer.
    assert json.dumps(detail["messages"], ensure_ascii=False).count("先核对条件") == 1


def test_non_stream_chat_returns_and_persists_reasoning(runtime_test_context):
    from src.application.chat_service import ChatDependencies
    from src.context_builder import build_messages
    from src.router import route_request

    class FakeRagResult:
        status = "skipped"
        context = ""

        def to_dict(self):
            return {"status": self.status, "context": self.context, "result_count": 0}

    def fake_chat(messages, **kwargs):
        kwargs["on_reasoning"]("非流式思考")
        return "答案"

    runtime_test_context.override_chat(
        ChatDependencies(
            load_runtime_modes=lambda: RuntimeModes(
                memory_mode="preview",
                performance_mode="fast",
            ),
            read_memory_bundle=lambda context_mode: {},
            build_role_prompt=lambda role, **kwargs: f"role prompt for {role}",
            route_request=route_request,
            retrieve_local_knowledge=lambda *args, **kwargs: FakeRagResult(),
            build_messages=build_messages,
            chat=fake_chat,
            stream_chat=lambda *args, **kwargs: iter(["unused"]),
            chat_max_tokens=chat_max_tokens,
        )
    )
    client = TestClient(app)

    response = client.post(
        "/chat",
        json={
            "user_input": "非流式显示思考过程",
            "selected_role": "march7",
            "selected_mode": "普通",
            "selected_model": "flash",
            "session_id": "reasoning-nonstream",
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["reply"] == "答案"
    assert data["reasoning"] == "非流式思考"
    assert data["reasoning_ms"] >= 1
    turn = runtime_test_context.repository.list_chat_turns("reasoning-nonstream")[0]
    assert turn.assistant_message == "答案"
    assert turn.reasoning == "非流式思考"


def test_async_stream_without_subscriber_ignores_reasoning(monkeypatch):
    class _FakeResponse:
        async def __aiter__(self):
            for item in _reasoning_chunks():
                yield item

        async def close(self):
            pass

    class _FakeCompletions:
        async def create(self, **kwargs):
            return _FakeResponse()

    fake_client = SimpleNamespace(
        chat=SimpleNamespace(completions=_FakeCompletions())
    )
    monkeypatch.setattr(
        llm_client,
        "get_async_client",
        lambda provider_profile=None: fake_client,
    )
    monkeypatch.setattr(
        llm_client,
        "get_model_name",
        lambda model_profile=None, provider_profile=None: "fake-model",
    )

    async def consume():
        return [
            chunk
            async for chunk in llm_client.async_stream_chat(
                [{"role": "user", "content": "hi"}],
                temperature=None,
                model_profile="flash",
                timeout=10.0,
                task_name="single_chat",
            )
        ]

    assert asyncio.run(consume()) == ["答案"]


@pytest.mark.parametrize(
    ("payload", "expected"), [({"show_model_reasoning": True}, True), ({"show_model_reasoning": False}, False)]
)
def test_show_model_reasoning_setting_defaults_off_and_persists(
    monkeypatch, tmp_path, payload, expected
):
    from src.application import helpers

    monkeypatch.setattr(
        helpers, "FRONTEND_SETTINGS_PATH_DEFAULT", tmp_path / "frontend_settings.yaml"
    )
    client = TestClient(app)

    initial = client.get("/runtime/settings")
    assert initial.status_code == 200
    assert initial.json()["settings"]["show_model_reasoning"] is False

    patched = client.patch("/runtime/settings", json=payload)
    assert patched.status_code == 200
    assert patched.json()["settings"]["show_model_reasoning"] is expected

    loaded = client.get("/runtime/settings")
    assert loaded.json()["settings"]["show_model_reasoning"] is expected


@pytest.mark.parametrize(
    ("key", "value"),
    [("enter_to_send", False), ("attachment_vision_enabled", True)],
)
def test_adjacent_frontend_settings_persist_through_patch(
    monkeypatch, tmp_path, key, value
):
    from src.application import helpers

    monkeypatch.setattr(
        helpers, "FRONTEND_SETTINGS_PATH_DEFAULT", tmp_path / "frontend_settings.yaml"
    )
    client = TestClient(app)

    patched = client.patch("/runtime/settings", json={key: value})
    assert patched.status_code == 200
    assert patched.json()["settings"][key] is value

    loaded = client.get("/runtime/settings")
    assert loaded.json()["settings"][key] is value


def test_frontend_boolean_settings_reject_non_boolean_strings(monkeypatch, tmp_path):
    from src.application import helpers

    monkeypatch.setattr(
        helpers, "FRONTEND_SETTINGS_PATH_DEFAULT", tmp_path / "frontend_settings.yaml"
    )
    client = TestClient(app)

    for key in ("enter_to_send", "attachment_vision_enabled", "show_model_reasoning"):
        assert client.patch("/runtime/settings", json={key: "true"}).status_code == 422
