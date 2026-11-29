"""The answer call's usage must be attributable and durable.

The SSE route drives the answer generator one token per task. A ContextVar set
inside that generator does not survive the next task's copied context, so the
transport's usage record used to land in the process bucket and the turn showed
no usage at all. The turn id is now passed explicitly, and the completed turn
stores the snapshot.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from src import llm_usage
from src.application.chat_service import ChatCommand, ChatDependencies, ChatService
from src.infrastructure.sqlite.database import RuntimeDatabase
from src.mode_manager import RuntimeModes
from src.repositories.runtime_repository import RuntimeRepository
from src.task_contract import route_request_with_task_contract


def _chunk(text: str, *, usage=None):
    return SimpleNamespace(
        choices=[SimpleNamespace(delta=SimpleNamespace(content=text), finish_reason=None)],
        usage=usage,
    )


def _fake_async_client(chunks):
    async def _iterator():
        for chunk in chunks:
            yield chunk

    async def create(**_kwargs):
        return _iterator()

    return SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create))
    )


def _patch_transport(monkeypatch, chunks):
    monkeypatch.setattr(
        "src.llm_client.research_structured_output_capabilities",
        lambda *_a, **_k: ("", False),
    )
    monkeypatch.setattr(
        "src.llm_client.get_async_client",
        lambda **_kwargs: _fake_async_client(chunks),
    )
    monkeypatch.setattr(
        "src.llm_client._build_request_kwargs",
        lambda **kwargs: {
            "model": "test-model",
            "messages": kwargs["messages"],
            "stream": True,
        },
    )


def test_async_stream_attributes_usage_across_task_hops(monkeypatch):
    from src.llm_client import async_stream_chat

    _patch_transport(
        monkeypatch,
        [
            _chunk("hello "),
            _chunk("world", usage=SimpleNamespace(prompt_tokens=50, completion_tokens=5)),
        ],
    )
    llm_usage.reset()

    async def drive():
        generator = async_stream_chat(
            [{"role": "user", "content": "hi"}],
            usage_run_id="turn-hop",
            task_name="single_chat",
        )
        tokens = []
        while True:
            # One task per token, exactly like the SSE route.
            try:
                tokens.append(await asyncio.create_task(anext(generator)))
            except StopAsyncIteration:
                break
        return tokens

    tokens = asyncio.run(drive())

    assert tokens[0] == "hello "
    assert llm_usage.snapshot("turn-hop")["calls"] == 1
    assert llm_usage.snapshot("turn-hop")["prompt_tokens"] == 50
    assert llm_usage.snapshot()["calls"] == 0, "no unattributed bucket expected"


def _service(tmp_path, stream):
    repository = RuntimeRepository(RuntimeDatabase(tmp_path / "runtime.db"))
    dependencies = ChatDependencies(
        load_runtime_modes=lambda: RuntimeModes(performance_mode="fast"),
        read_memory_bundle=lambda _mode: {},
        build_role_prompt=lambda role, **_kwargs: f"role:{role}",
        route_request=route_request_with_task_contract,
        retrieve_local_knowledge=lambda *_a, **_k: SimpleNamespace(
            to_dict=lambda: {
                "status": "found",
                "context": "",
                "result_count": 0,
                "results": [],
            }
        ),
        build_messages=lambda **kwargs: [
            {"role": "system", "content": kwargs["rag_context"]},
            {"role": "user", "content": kwargs["user_input"]},
        ],
        chat=lambda *_a, **_k: "reply",
        chat_max_tokens=lambda _mode: 100,
        async_stream_chat=stream,
    )
    return ChatService(repository, dependencies), repository


def test_completed_turn_persists_answer_usage(tmp_path):
    async def stream(messages, **kwargs):
        llm_usage.record_usage(
            {"prompt_tokens": 120, "completion_tokens": 12, "total_tokens": 132},
            task_name=kwargs.get("task_name") or "single_chat",
            run_id=kwargs.get("usage_run_id"),
        )
        yield "answer body"

    llm_usage.reset()
    service, repository = _service(tmp_path, stream)
    prepared = service.start_turn(ChatCommand(user_input="解释一下 JVM"))

    async def drive():
        return [token async for token in service.stream_async(prepared)]

    assert asyncio.run(drive()) == ["answer body"]
    completed = service.complete_turn(prepared, "answer body")

    stored = repository.get_chat_turn(completed.id)
    usage = (stored.rag_snapshot or {}).get("answer_usage") or {}
    assert usage.get("calls") == 1
    assert usage.get("prompt_tokens") == 120


def test_transport_without_the_kwarg_still_runs(tmp_path):
    seen: dict[str, object] = {}

    async def stream(messages, **kwargs):
        seen.update(kwargs)
        yield "ok"

    service, _ = _service(tmp_path, stream)
    prepared = service.start_turn(ChatCommand(user_input="解释一下 JVM"))

    async def drive():
        return [token async for token in service.stream_async(prepared)]

    assert asyncio.run(drive()) == ["ok"]
    assert "usage_run_id" not in seen
