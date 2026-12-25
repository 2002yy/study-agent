"""Group chat shows, streams and persists model reasoning like single chat."""

from __future__ import annotations

from dataclasses import replace

from fastapi.testclient import TestClient

from src.api import app


def test_group_stream_emits_and_persists_reasoning(runtime_test_context):
    service = runtime_test_context.group_service

    def stream_factory(*args, **kwargs):
        on_reasoning = kwargs["on_reasoning"]

        def tokens():
            on_reasoning("先看群聊上下文")
            on_reasoning("，再回答")
            yield "【纳西妲】\n群聊答案"

        return tokens(), False

    service.dependencies = replace(
        service.dependencies, generate_reply_stream=stream_factory
    )
    client = TestClient(app)

    response = client.post(
        "/wechat/message/stream",
        json={"message": "群里问一句", "selected_model": "flash"},
    )

    assert response.status_code == 200
    body = response.text
    assert 'event: reasoning\ndata: {"text": "先看群聊上下文"}' in body
    assert 'event: reasoning\ndata: {"text": "，再回答"}' in body
    assert body.index("event: reasoning") < body.index("event: token")
    assert '"reasoning": "先看群聊上下文，再回答"' in body

    thread = runtime_test_context.group_repository.list_threads()[0]
    messages = runtime_test_context.group_repository.list_messages(thread.id)
    assistant = [m for m in messages if m.speaker != "用户"][-1]
    assert assistant.content.strip() == "群聊答案"
    assert assistant.reasoning == "先看群聊上下文，再回答"
    assert assistant.reasoning_ms >= 1

    state = service.get_state(thread.id)
    stored = [m for m in state["messages"] if m["speaker"] == "纳西妲"]
    assert stored and stored[-1]["reasoning"] == "先看群聊上下文，再回答"
    assert stored[-1]["reasoning_ms"] >= 1


def test_group_non_stream_returns_and_persists_reasoning(runtime_test_context):
    service = runtime_test_context.group_service

    def generate_reply(*args, **kwargs):
        kwargs["on_reasoning"]("非流式群聊思考")
        return "【三月七】\n群聊答案"

    service.dependencies = replace(service.dependencies, generate_reply=generate_reply)
    client = TestClient(app)

    response = client.post(
        "/wechat/message",
        json={"message": "非流式问一句", "selected_model": "flash"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["reasoning"] == "非流式群聊思考"
    assert data["reasoning_ms"] >= 1
    stored = [m for m in data["messages"] if m["speaker"] == "三月七"]
    assert stored and stored[-1]["reasoning"] == "非流式群聊思考"

    thread = runtime_test_context.group_repository.list_threads()[0]
    messages = runtime_test_context.group_repository.list_messages(thread.id)
    assistant = [m for m in messages if m.speaker == "三月七"][-1]
    assert assistant.reasoning == "非流式群聊思考"
