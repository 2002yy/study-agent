import pytest

from src.performance_budget import interactive_reply_budget

CAPABILITY = {"role": "system", "content": "【自由交互界面 v1】"}
UI = {
    "role": "assistant",
    "content": '```study-ui\n{"id":"stock", "type":"interactive", "html":"..."}\n```',
}


@pytest.mark.parametrize(
    ("question", "history", "expected"),
    [
        ("Java final 为什么不能重新赋值？", [], 700),
        ("请解释如何制作交互界面", [], 700),
        ("不要生成界面，只用文字解释", [UI], 700),
        ("Explain how to create an interactive dashboard", [], 700),
        ("制作一个简单交互图，只有一个滑块", [], 16384),
        ("做一个引用关系交互执行画布", [], 16384),
        ("给我一个能拖动参数的界面", [], 16384),
        ("让我逐行执行代码观察引用变化", [], 16384),
        ("解释引用关系，并做一个交互画布", [], 16384),
        ("构建多面板联动界面", [], 16384),
        ("把按钮改成蓝色", [UI], 16384),
        (
            "刚才的交互界面没有完整生成，请给出精简、自包含的完整版本，保留原来的核心功能与参数。",
            [UI],
            16384,
        ),
        ("请解释这个按钮的作用", [UI], 700),
        ("继续", [UI], 16384),
        ("继续", [], 700),
    ],
)
def test_current_task_not_capability_controls_budget(question, history, expected):
    messages = [CAPABILITY, *history, {"role": "user", "content": question}]
    budget = interactive_reply_budget(700, messages)
    assert budget["max_tokens"] == expected
    assert budget["kind"] == ("interactive" if expected == 16384 else "text")


def test_history_and_user_cannot_enable_capability():
    for role in ("assistant", "user"):
        messages = [{"role": role, "content": CAPABILITY["content"]}, UI]
        assert (
            interactive_reply_budget(1100, messages, "构建多面板交互界面")["max_tokens"]
            == 1100
        )


def test_large_current_version_has_room_for_a_complete_replacement():
    large = {**UI, "content": UI["content"] + "x" * 16001}
    assert (
        interactive_reply_budget(700, [CAPABILITY, large], "修改标题")["max_tokens"]
        == 16384
    )


@pytest.mark.parametrize("default", [700, 1100, 1600])
def test_plain_chat_keeps_each_performance_mode(default):
    assert (
        interactive_reply_budget(default, [CAPABILITY], "你好")["max_tokens"] == default
    )


def test_flash_size_follows_price_input_and_remaining_balance(monkeypatch):
    from src.performance_budget import flash_output_tokens
    from src.web.semantic_admission import TRANSPORT_REQUEST_OVERHEAD_CHARS

    monkeypatch.setenv("LLM_SPEND_INPUT_CNY_PER_MTOK", "2")
    monkeypatch.setenv("LLM_SPEND_OUTPUT_CNY_PER_MTOK", "8")
    assert flash_output_tokens(None, 0) == 393216
    assert flash_output_tokens(10, 50000) == 393216
    assert flash_output_tokens(0.20, 20000 - TRANSPORT_REQUEST_OVERHEAD_CHARS) == 20000
    assert flash_output_tokens(0.20, 60000 - TRANSPORT_REQUEST_OVERHEAD_CHARS) == 10000
    assert flash_output_tokens(0.0, 60000) == 1
