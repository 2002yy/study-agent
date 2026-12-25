"""Group chat REST resources with legacy action aliases kept compatible."""

from __future__ import annotations

from fastapi.testclient import TestClient

from src.api import app
from src.domain.runtime_entities import GroupMessage, GroupThread


def test_wechat_search_get_and_legacy_post_alias(runtime_test_context):
    thread = runtime_test_context.group_repository.create_thread(GroupThread(title="g"))
    runtime_test_context.group_repository.add_message(
        GroupMessage(thread_id=thread.id, speaker="纳西妲", content="记忆闭环说明", status="committed")
    )
    client = TestClient(app)

    found = client.get(
        "/wechat/messages",
        params={"keyword": "记忆", "max_results": 5, "group_thread_id": thread.id},
    )
    legacy = client.post(
        "/wechat/search",
        json={"keyword": "记忆", "max_results": 5, "group_thread_id": thread.id},
    )

    assert found.status_code == 200
    assert found.json()["keyword"] == "记忆"
    assert found.json()["results"]
    assert legacy.status_code == 200
    assert legacy.json() == found.json()
    assert client.get("/wechat/messages").status_code == 422


def test_wechat_thread_create_and_read_cursor_routes(runtime_test_context):
    client = TestClient(app)
    old = runtime_test_context.group_repository.create_thread(GroupThread(title="old"))
    runtime_test_context.group_service.append_external_message(
        thread_id=old.id,
        speaker="三月七",
        content="一条未读消息",
        message_type="chat",
        unread=True,
    )

    read = client.patch(f"/wechat/threads/{old.id}")
    assert read.status_code == 200
    assert read.json()["unread_count"] == 0

    legacy_read = client.post(f"/wechat/mark-read?group_thread_id={old.id}")
    assert legacy_read.status_code == 200

    legacy_created = client.post(f"/wechat/reset?group_thread_id={old.id}")
    created = client.post("/wechat/threads")
    assert legacy_created.status_code == 200
    assert legacy_created.json()["group_thread_id"] != old.id
    assert created.status_code == 200
    assert created.json()["group_thread_id"] != legacy_created.json()["group_thread_id"]
