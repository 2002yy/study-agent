"""Offline checks of the shared context allocation policy."""

from src.context_material import fit_text, input_room, select_material
from src.llm_spend_guard import serialized_request_chars
from src.tools.persistent_web_agent import _working_context_budget


def test_large_material_keeps_query_hit_and_both_ends_without_changing_originals():
    source = "第一章" + "甲" * 10000 + "见 P99latency=33ms" + "乙" * 30000 + "末页"
    items = [{"text": source}, {"text": "small"}]
    result = select_material(items, question="P99latency", total=2000, room=3600)
    assert result[0]["truncated"] and not result[1]["truncated"]
    assert sum(serialized_request_chars(x["text"]) for x in result) <= 3600
    assert all(part in result[0]["text"] for part in ("第一章", "P99latency=33ms", "末页"))
    assert items == [{"text": source}, {"text": "small"}]


def test_working_room_tracks_price_occupied_space_and_limits(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    monkeypatch.delenv("WEB_TOOL_WORKING_CONTEXT_CHARS", raising=False)
    monkeypatch.setenv("LLM_SPEND_INPUT_CNY_PER_MTOK", "2")
    monkeypatch.setenv("LLM_SPEND_OUTPUT_CNY_PER_MTOK", "8")
    monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny", lambda: None)
    assert _working_context_budget() > 60000
    monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny", lambda: .20)
    assert 0 < input_room(occupied="甲" * 1000) < _working_context_budget() < 60000
    assert input_room(reserve_cny=.20) == 0
    monkeypatch.setenv("WEB_TOOL_WORKING_CONTEXT_CHARS", "9000")
    assert _working_context_budget() == 9000
    assert fit_text("A" * 9000, 0) == ""


def test_large_web_block_cannot_take_the_last_file_and_draft_shares(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny", lambda: None)
    room = input_room()
    assert room is not None
    assert input_room(following=("f" * room, "d" * room)) == room - 2 * (room // 3)
    assert input_room(following=("", None)) == room
