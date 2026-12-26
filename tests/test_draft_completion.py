from types import SimpleNamespace
from unittest.mock import Mock

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from src import llm_client
from src.api.routes.chat_routes import get_chat_service, router
from src.application import draft_completion
from src.domain.runtime_entities import ChatThread, ChatTurn
from src.infrastructure.sqlite.database import RuntimeDatabase
from src.repositories.runtime_repository import RuntimeRepository
from tests.support.spend import clean_spend_environment, configure_spend_environment


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    yield from clean_spend_environment(monkeypatch, extra_names=("STUDY_DRAFT_EXPERIMENT",))


def test_draft_api_private_bounded_and_replay_safe(tmp_path, monkeypatch):
    repo = RuntimeRepository(RuntimeDatabase(tmp_path / "runtime.db"))
    repo.create_chat_thread(ChatThread(id="s"))
    repo.add_chat_turn(ChatTurn(id="t", thread_id="s", status="completed", user_message="讲讲二分",
                                assistant_message="每轮区间减半\n直到相遇", reasoning="hidden"))
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_chat_service] = lambda: SimpleNamespace(repository=repo)
    client = TestClient(app)
    transport = Mock()
    transport.with_options.return_value = transport
    transport.chat.completions.create.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="的边界条件？"))])
    monkeypatch.setattr(llm_client, "get_client", lambda **kw: transport)
    monkeypatch.setattr(llm_client, "get_model_name", lambda *a, **kw: "deepseek-flash")
    monkeypatch.setattr(llm_client, "record_usage", lambda *a, **kw: None)
    monkeypatch.setattr(llm_client, "research_structured_output_capabilities", lambda *_: (True, True))

    def post(**values):
        return client.post("/chat/turns/t/draft-completions", json={
            "draft": "怎么判断二分查找", "request_id": 1, "session_id": "s", "consent": True, **values,
        })

    assert post(consent=False).status_code == post(request_id=3).status_code == 422
    assert post(draft="").status_code == post(zero_prefix=True).status_code == 422
    assert post(draft="", zero_prefix=True, request_id=2).status_code == 422
    assert post(session_id="other").status_code == 404
    assert not post().json()["available"]
    monkeypatch.setenv("STUDY_DRAFT_EXPERIMENT", "test")
    assert not post().json()["available"]
    configure_spend_environment(monkeypatch, tmp_path / "runtime.db", experiment="test")
    monkeypatch.setenv("STUDY_DRAFT_EXPERIMENT", "other")
    assert not post().json()["available"]
    monkeypatch.setenv("STUDY_DRAFT_EXPERIMENT", "test")
    monkeypatch.setenv("LLM_SPEND_CAP_CNY", "0")
    assert not post().json()["available"]
    assert not post(draft="", zero_prefix=True).json()["available"]
    monkeypatch.delenv("LLM_SPEND_CAP_CNY")
    assert post(draft="我的密码是123456").json()["suffix"] == ""
    send = transport.chat.completions.create
    send.assert_not_called()
    assert post().json()["suffix"] == "的边界条件？"
    payload = send.call_args.kwargs
    assert payload["model"] == "deepseek-flash" and payload["timeout"] == 1.5
    assert "讲讲二分" in str(payload) and "直到相遇" in str(payload) and "hidden" not in str(payload)
    # The SDK client is configured before admission, including the zero-budget refusal.
    assert transport.with_options.called
    assert all(call.kwargs == {"max_retries": 0} for call in transport.with_options.call_args_list)
    assert send.call_count == 1
    assert post().status_code == 409
    assert post(draft="", zero_prefix=True).status_code == 409
    assert send.call_count == 1
    send.side_effect = RuntimeError("offline")
    assert not post(request_id=2).json()["available"]
    assert len(repo.list_chat_turns("s")) == 1
    repo.update_chat_turn_status("t", status="interrupted")
    assert post().status_code == 409
    assert post(draft="", zero_prefix=True).status_code == 409
    repo.add_chat_turn(ChatTurn(id="u", thread_id="s", status="completed", user_message="讲讲边界",
                                assistant_message="左闭右开", created_at="2099-01-01"))
    send.side_effect = None
    send.return_value.choices[0].message.content = '["举个例子？","边界怎么判断？","举个例子","确认付款","讲讲边界"]'
    body = {"session_id": "s", "request_id": 1, "zero_prefix": True, "draft": "", "consent": True}
    url = "/chat/turns/u/draft-completions"
    assert client.post(url, json=body).json()["candidates"] == ["举个例子？", "边界怎么判断？"]
    assert client.post(url, json=body).status_code == 409
    assert send.call_count == 3
    assert len(repo.list_chat_turns("s")) == 2


@pytest.mark.parametrize("raw", ["no json", "{}", '["密码是什么","NONE",4]', '["' + "一"*31 + '"]'])
def test_invalid_predictions(monkeypatch, raw):
    monkeypatch.setattr(llm_client, "chat", lambda *a, **kw: raw)
    assert draft_completion.predict([], "举例", "test") == []


@pytest.mark.parametrize("result", ["NONE", "怎么判断二分条件", "确认付款", "一" * 31, "x\ny"])
def test_filters(monkeypatch, result):
    monkeypatch.setattr(llm_client, "chat", lambda *a, **kw: result)
    assert not draft_completion.complete("怎么判断", [], "", "test")
