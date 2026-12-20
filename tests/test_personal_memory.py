from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from src import memory, memory_writer, safe_writer
from src.api import app
from src.api.routes import memory_routes
from src.mode_manager import RuntimeModes
from src.personal_memory import note_path, recall_notes

PATH = "/memory/personal"


@pytest.fixture()
def notes_client(runtime_test_context, tmp_path, monkeypatch):
    monkeypatch.setattr(memory, "MEMORY_DIR", tmp_path / "notes")
    monkeypatch.setattr(safe_writer, "BACKUP_DIR", tmp_path / "backup")
    for module in (memory_writer, memory_routes):
        monkeypatch.setattr(module, "load_runtime_modes", lambda: RuntimeModes(memory_mode="confirm_write", safe_mode=False))
    return TestClient(app)


def test_saved_corrected_forgotten_and_stale(notes_client):
    client = notes_client
    start = client.get(PATH)
    assert start.headers["cache-control"] == "no-store"
    assert start.json()["writable"] is True
    assert not client.get("/memory/availability?context_mode=light").json()["available"]
    body = {"revision": start.json()["revision"], "replacement": {"topic": "脚本", "text": "每天省两秒"}}
    saved = client.post(PATH, json=body)
    assert saved.status_code == 200
    assert client.get("/memory/availability?context_mode=light").json() == {"available": True}
    assert not client.get("/memory/availability?context_mode=fast").json()["available"]
    assert recall_notes("说说我的脚本") == [("脚本", "每天省两秒")]
    assert not recall_notes("这个呢？\n\n以下是我引用的对话\n> 脚本")
    assert not recall_notes("其他话题\n> 脚本")
    assert client.post(PATH, json=body).status_code == 409
    edit = {"revision": saved.json()["revision"], "original": "脚本", "replacement": {"topic": "脚本", "text": "每天省五秒"}}
    changed = client.post(PATH, json=edit).json()
    assert recall_notes("脚本") == [("脚本", "每天省五秒")]
    assert client.post(PATH, json={"revision": changed["revision"], "original": "脚本", "replacement": None}).json()["notes"] == []
    assert not recall_notes("脚本")
    assert client.get(PATH).json()["notes"] == []


def test_readonly_and_invalid_input_cannot_overwrite(notes_client, monkeypatch):
    client = notes_client
    body = {"revision": client.get(PATH).json()["revision"], "replacement": {"topic": "脚本", "text": "换行\n- 注入：内容"}}
    assert client.post(PATH, json=body).status_code == 400
    monkeypatch.setattr(memory_writer, "load_runtime_modes", lambda: RuntimeModes(memory_mode="confirm_write", safe_mode=True))
    body["replacement"]["text"] = "写入"
    assert client.post(PATH, json=body).status_code == 403
    assert not note_path().exists()
    note_path().parent.mkdir(exist_ok=True)
    note_path().write_text("其他格式的笔记", encoding="utf-8")
    assert client.get(PATH).status_code == 409
    assert not recall_notes("笔记")


def test_competing_updates_serialize(notes_client):
    client = notes_client
    revision = client.get(PATH).json()["revision"]

    def save(topic):
        return client.post(PATH, json={"revision": revision, "replacement": {"topic": topic, "text": "内容"}}).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(save, ["Java", "Python"])) == [200, 409]
    assert len(client.get(PATH).json()["notes"]) == 1


def test_literal_relevance_specific_first_bounded(notes_client):
    note_path().parent.mkdir(exist_ok=True)
    note_path().write_text("- Java：用例子\n- 脚本：计时\n- 自动化脚本：每天省两秒\n", encoding="utf-8")
    assert not recall_notes("JavaScript")
    assert recall_notes("JAVA") == [("Java", "用例子")]
    assert recall_notes("Java 自动化脚本") == [("自动化脚本", "每天省两秒"), ("Java", "用例子")]


def test_permission_and_scope_previews(notes_client, monkeypatch):
    from src.api.models.chat import ChatRequest
    from pydantic import ValidationError

    monkeypatch.setattr(memory_routes, "load_runtime_modes", lambda: RuntimeModes(memory_mode="preview", safe_mode=False))
    assert notes_client.get(PATH).json()["preview_only"] is True
    monkeypatch.setattr(memory_routes, "load_runtime_modes", lambda: RuntimeModes(memory_mode="preview", safe_mode=True))
    assert notes_client.get(PATH).json()["preview_only"] is False
    assert not ChatRequest(user_input="测试").memory_consent
    with pytest.raises(ValidationError):
        ChatRequest(user_input="测试", memory_consent="true")
