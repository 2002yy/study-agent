"""Reasoning storage management: inspect, clear, retention, no answer loss."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from src.api import app
from src.domain.runtime_entities import ChatThread, ChatTurn, GroupMessage, GroupThread


def _seed_reasoning(runtime_test_context, *, created_at: str) -> tuple[str, str]:
    chat_thread = runtime_test_context.repository.create_chat_thread(
        ChatThread(settings_snapshot={})
    )
    runtime_test_context.repository.add_chat_turn(
        ChatTurn(
            thread_id=chat_thread.id,
            user_message="问题",
            assistant_message="回答正文",
            reasoning="单聊思考内容",
            reasoning_ms=1500,
            status="completed",
            created_at=created_at,
            updated_at=created_at,
        )
    )
    group_thread = runtime_test_context.group_repository.create_thread(
        GroupThread(title="group")
    )
    runtime_test_context.group_repository.add_message(
        GroupMessage(
            thread_id=group_thread.id,
            speaker="纳西妲",
            content="群聊回答正文",
            reasoning="群聊思考内容",
            reasoning_ms=2000,
            status="committed",
            created_at=created_at,
            updated_at=created_at,
        )
    )
    return chat_thread.id, group_thread.id


def test_reasoning_storage_stats_and_clear_preserve_answers(runtime_test_context):
    now = datetime.now(timezone.utc).isoformat()
    chat_id, group_id = _seed_reasoning(runtime_test_context, created_at=now)
    client = TestClient(app)

    stats = client.get("/runtime/reasoning-storage")
    assert stats.status_code == 200
    data = stats.json()
    assert data["chat_turns"] == 1
    assert data["group_messages"] == 1
    assert data["chat_reasoning_bytes"] == len("单聊思考内容".encode("utf-8"))
    assert data["group_reasoning_bytes"] == len("群聊思考内容".encode("utf-8"))
    assert data["reasoning_bytes"] == data["chat_reasoning_bytes"] + data["group_reasoning_bytes"]
    assert data["database_bytes"] > 0
    assert data["oldest_created_at"] == now

    cleared = client.delete("/runtime/reasoning-storage")
    assert cleared.status_code == 200
    outcome = cleared.json()
    assert outcome["chat_turns_cleared"] == 1
    assert outcome["group_messages_cleared"] == 1
    assert outcome["bytes_cleared"] == data["reasoning_bytes"]
    assert isinstance(outcome["vacuumed"], bool)
    assert outcome["stats"]["reasoning_bytes"] == 0

    turn = runtime_test_context.repository.list_chat_turns(chat_id)[0]
    assert turn.assistant_message == "回答正文"
    assert turn.reasoning == ""
    assert turn.reasoning_ms == 0
    group_message = runtime_test_context.group_repository.list_messages(group_id)[0]
    assert group_message.content == "群聊回答正文"
    assert group_message.reasoning == ""
    assert group_message.reasoning_ms == 0


def test_reasoning_retention_clears_only_old_reasoning(
    runtime_test_context, monkeypatch, tmp_path
):
    from src.application import helpers

    monkeypatch.setattr(
        helpers, "FRONTEND_SETTINGS_PATH_DEFAULT", tmp_path / "frontend_settings.yaml"
    )
    now = datetime.now(timezone.utc)
    old = (now - timedelta(days=40)).isoformat()
    fresh = (now - timedelta(days=2)).isoformat()
    old_chat_id, old_group_id = _seed_reasoning(runtime_test_context, created_at=old)
    new_chat_id, new_group_id = _seed_reasoning(runtime_test_context, created_at=fresh)
    client = TestClient(app)

    patched = client.patch(
        "/runtime/settings", json={"reasoning_retention_days": 30}
    )
    assert patched.status_code == 200
    assert patched.json()["settings"]["reasoning_retention_days"] == 30

    old_turn = runtime_test_context.repository.list_chat_turns(old_chat_id)[0]
    new_turn = runtime_test_context.repository.list_chat_turns(new_chat_id)[0]
    assert old_turn.reasoning == "" and old_turn.assistant_message == "回答正文"
    assert new_turn.reasoning == "单聊思考内容"
    old_group = runtime_test_context.group_repository.list_messages(old_group_id)[0]
    new_group = runtime_test_context.group_repository.list_messages(new_group_id)[0]
    assert old_group.reasoning == "" and old_group.content == "群聊回答正文"
    assert new_group.reasoning == "群聊思考内容"

    stats = client.get("/runtime/reasoning-storage").json()
    assert stats["retention_days"] == 30
    assert stats["chat_turns"] == 1
    assert stats["group_messages"] == 1


def test_reasoning_storage_get_is_read_only(
    runtime_test_context, monkeypatch, tmp_path
):
    from src.application import helpers

    settings_path = tmp_path / "frontend_settings.yaml"
    settings_path.write_text("reasoning_retention_days: 30\n", encoding="utf-8")
    monkeypatch.setattr(helpers, "FRONTEND_SETTINGS_PATH_DEFAULT", settings_path)
    old = (datetime.now(timezone.utc) - timedelta(days=40)).isoformat()
    chat_id, group_id = _seed_reasoning(runtime_test_context, created_at=old)
    client = TestClient(app)

    response = client.get("/runtime/reasoning-storage")

    assert response.status_code == 200
    assert response.json()["retention_days"] == 30
    assert runtime_test_context.repository.list_chat_turns(chat_id)[0].reasoning == "单聊思考内容"
    assert (
        runtime_test_context.group_repository.list_messages(group_id)[0].reasoning
        == "群聊思考内容"
    )


def test_reasoning_retention_setting_rejects_invalid_values(
    runtime_test_context, monkeypatch, tmp_path
):
    from src.application import helpers

    monkeypatch.setattr(
        helpers, "FRONTEND_SETTINGS_PATH_DEFAULT", tmp_path / "frontend_settings.yaml"
    )
    client = TestClient(app)

    assert client.patch(
        "/runtime/settings", json={"reasoning_retention_days": "30"}
    ).status_code == 422
    assert client.patch(
        "/runtime/settings", json={"reasoning_retention_days": -1}
    ).status_code == 422
    assert client.patch(
        "/runtime/settings", json={"reasoning_retention_days": 3651}
    ).status_code == 422
