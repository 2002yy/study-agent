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


def test_research_divides_only_the_balance_left_after_fixed_input(monkeypatch):
    from src.llm_spend_guard import reservation_cny
    from src.web.semantic_admission import TRANSPORT_REQUEST_OVERHEAD_CHARS

    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    monkeypatch.setenv("LLM_SPEND_INPUT_CNY_PER_MTOK", "2")
    monkeypatch.setenv("LLM_SPEND_OUTPUT_CNY_PER_MTOK", "8")
    fixed = ("说明" * 3000, {"tools": ["web_read"]})
    overhead = serialized_request_chars(fixed) + TRANSPORT_REQUEST_OVERHEAD_CHARS
    reserve = .4
    for free in (0, 4000, 80000, 300000):
        balance = reserve + (overhead * 2 + free) / 1_000_000
        monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny", lambda balance=balance: balance)
        room = input_room(occupied=fixed, reserve_cny=reserve)
        output = min(16384, free // 16)
        assert abs(room - (free - output * 8) // 2) <= 1
        if output:
            cost = reservation_cny(prompt_chars=overhead + room, max_tokens=output, attempts=1)
            assert cost + reserve <= balance + 1e-12
        else:
            assert room == 0
