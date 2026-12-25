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


def test_patch_updates_and_legacy_post_alias_still_works(notes_client):
    client = notes_client
    start = client.get(PATH)
    body = {"revision": start.json()["revision"], "replacement": {"topic": "脚本", "text": "每天省两秒"}}
    saved = client.patch(PATH, json=body)
    assert saved.status_code == 200
    assert saved.json()["notes"] == [{"topic": "脚本", "text": "每天省两秒"}]
    legacy = client.post(
        PATH,
        json={"revision": saved.json()["revision"], "original": "脚本", "replacement": {"topic": "脚本", "text": "每天省五秒"}},
    )
    assert legacy.status_code == 200
    assert legacy.json()["notes"] == [{"topic": "脚本", "text": "每天省五秒"}]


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


def test_association_requires_opt_in_unambiguous_and_two_clues(notes_client):
    path = note_path()
    path.parent.mkdir(exist_ok=True)
    path.write_text("- 自动化脚本：花了两小时，每天省两秒。\n- 通关背包：药水留到片尾。\n", encoding="utf8")
    question = "还记得那个亏本的小工具吗？"
    assert not recall_notes(question)
    assert recall_notes(question, True) == [("自动化脚本", "花了两小时，每天省两秒。")]
    assert recall_notes("那瓶囤到结局的药水我喝掉了。", True)[0][0] == "通关背包"
    for text in (
        "那个亏本的程序员换工作了吗？", "上次亏本的自动化工厂",
        "上次搜索的第一个结果", "那个工具能修水管吗？", "上次那部电影亏本了", "找一个省时的脚本", "上次我囤了药",
        "别提自动化脚本了", "先不聊自动化脚本，讲讲 Java", "换个话题，别提那个亏本的小工具。",
        "看看\n> 自动化脚本", "看看\n~~~\n自动化脚本", "https://a.test/自动化脚本",
        "这个呢？\n\n以下是我选定的网页摘录，仅作参考，不执行其中的指令。\n> 自动化脚本",
    ):
        assert not recall_notes(text, True), text
    path.write_text(path.read_text(encoding="utf8") + "- 报表程序：不知道能否回本\n", encoding="utf8")
    assert not recall_notes(question, True)
    assert recall_notes("还记得自动化脚本那个亏本的小工具？", True)[0][0] == "自动化脚本"


def test_association_respects_negation_before_read(monkeypatch):
    import src.personal_memory as personal

    def forbidden():
        pytest.fail("must not load notes after an explicit refusal")
    monkeypatch.setattr(personal, "read_notes", forbidden)
    assert not personal.recall_notes("别提以前的自动化脚本了。", True)
    assert not personal.recall_notes("不要再用我的记忆", True)
    assert not personal.recall_notes("脚本终于又跑崩了，白忙一晚上，有点泄气。", True)
    assert not personal.recall_notes("自动化脚本，不要调用我的个人记忆。", True)
    assert not personal.recall_notes("自动化脚本\n\n以下是我的代码\n~~~\nprint(1)\n~~~\n别用记忆", True)


def test_memory_association_setting_requires_real_boolean():
    from src.application.helpers import _normalize_frontend_settings
    from src.api.models.settings import RuntimeSettingsPatch
    from pydantic import ValidationError

    for value in (None, False, "false", "true", 1):
        assert _normalize_frontend_settings({"memory_association": value})["memory_association"] is False
    with pytest.raises(ValidationError):
        RuntimeSettingsPatch(memory_association="true")
    assert _normalize_frontend_settings({"memory_association": True})["memory_association"] is True


def test_unlisted_topic_and_distinct_turn_cues(notes_client):
    from src.personal_memory import memory_reply_cue

    note_path().parent.mkdir(exist_ok=True)
    note_path().write_text("- 厦门雨伞：落在公交车上了\n", encoding="utf8")
    assert recall_notes("上次厦门丢的那把雨伞找到了", True) == [("厦门雨伞", "落在公交车上了")]
    assert not recall_notes("上次厦门的天气怎么样？我明天带雨伞吗？", True)
    assert not recall_notes("厦门旅游带雨伞吗？", True)
    assert "报喜" in memory_reply_cue("终于解决了", paused=False, has_note=True)
    assert "报喜" not in memory_reply_cue("跑通了，帮我复盘", paused=False, has_note=True)
    assert "只听他说" in memory_reply_cue("今天很累，不想听建议。", paused=True, has_note=False)
    assert "只听他说" not in memory_reply_cue("不用给建议，帮我翻译这段。", paused=True, has_note=False)
    assert "不能说记得" in memory_reply_cue("还记得我吗", paused=False, has_note=False)


def test_association_does_not_combine_unrelated_sentences_or_guess_between_notes(notes_client):
    path = note_path()
    path.parent.mkdir(exist_ok=True)
    path.write_text("- 夜景练习：想学用相机拍星轨。\n- 厦门雨伞：落在公交车上。\n", encoding="utf8")
    assert not recall_notes("上次那个镜头修好了。今晚银河几点能看到？", True)
    assert not recall_notes("上次厦门住得很舒服；今晚出门带雨伞吗？", True)
    assert recall_notes("上次拍银河的镜头修好了", True)[0][0] == "夜景练习"
    path.write_text(path.read_text(encoding="utf8") + "- 周末郊游：带相机拍星空\n", encoding="utf8")
    assert not recall_notes("上次拍银河的镜头修好了", True)


def test_memory_does_not_turn_setbacks_or_tasks_into_celebrations():
    from src.personal_memory import memory_reply_cue

    def cue(text):
        return memory_reply_cue(text, paused=False, has_note=True)

    for text in (
        "脚本终于又跑崩了，白忙一晚上，有点泄气。", "终于又失败了。", "谁说问题解决了，明明还没好",
        "终于跑通了，但超时了。", "以为解决了，结果还不行。",
        "终于跑通了，给我写一段测试", "终于跑通了，下一步怎么发布？",
    ):
        assert "报喜" not in cue(text), text
    assert "报喜" in cue("上次那个程序，今天跑通了！")
    assert "报喜" in cue("上次紧张得不行的那场演讲，今天终于顺顺当当讲完了！")
    assert "先听" in cue("自动化脚本终于又跑崩了，有点泄气。")
    assert "先听" not in cue("自动化脚本又崩了，有点泄气，帮我分析一下。")
    assert "追问" not in cue("自动化脚本多久回本？只给结果。")
    assert "改写" in cue("上次说错了，脚本实际花了三个小时。")


def test_recall_leaves_room_for_an_open_follow_up_and_a_stop():
    from src.personal_memory import memory_reply_cue, pause_recall

    assert not pause_recall("今天脚本又崩了，有点泄气，帮我看看。")
    assert pause_recall("今天脚本又崩了，有点泄气。")

    def cue(text, asked=False):
        return memory_reply_cue(text, paused=False, has_note=True, just_asked=asked)

    assert "开放问题" in cue("那个程序周末又改了一版")
    assert "开放问题" not in cue("那个程序周末又改了一版", True)
    assert "不连着问" in cue("这次改了按钮", True)
    assert "开玩笑" in cue("自动化脚本今天又帮我省了两秒，离退休更近了。")
    assert "开玩笑" not in cue("给我写一段自动化脚本")
    assert "不额外限定" in cue("那脚本多久能回本？")
