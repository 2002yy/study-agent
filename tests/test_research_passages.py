"""Originals are immutable; the working copy carries bounded literal evidence."""
from __future__ import annotations

import json
import time

import pytest

from src.llm_context import (
    compress_working_context, recent_recall_passages, research_messages, restore_passages, visible_read_hint,
)
from src.tools.research_budget import AutonomousBudget, AutonomousToolBudget, research_route_signatures


def gate(question="X9、A2 怎么选，预算 20 万？"):
    return AutonomousToolBudget(
        lambda *_: pytest.fail("unexpected network tool"),
        AutonomousBudget(40, 5, 5, 40, 60, 600),
        time.monotonic() + 300, question=question,
    )


def read(n, content, **fields):
    url = f"https://news{n}.example.org/launch"
    return {"name": "web_read", "arguments": {"url": url}, "result": {
        "ok": True, "read_id": f"R{n:02}", "source_id": f"S{n:02}",
        "content": content, "url": url, **fields,
    }}


def pair(n, result, name="web_read"):
    return [{"role": "assistant", "tool_calls": [{"id": str(n), "function": {"name": name}}]},
            {"role": "tool", "tool_call_id": str(n), "content": json.dumps(result, ensure_ascii=False)}]


def test_wire_index_tracks_only_literal_ranges_after_compression_and_restoration():
    raw = read(1, "一" * 5000)["result"]
    wire = pair(1, raw)
    compress_working_context(wire, completed_rounds=5, budget=10)
    assert not visible_read_hint(wire)
    restored = restore_passages(wire, {(raw["url"], "R01"): (4900, "一" * 50)})
    restored += pair(2, {**raw, "content": "文" * 50, "offset": 4910}, "research_recall")
    restored += pair(3, {**raw, "_compressed": True, "excerpt": "abc", "end_offset": 5000})
    restored += pair(4, {"ok": True, "read_id": "R02", "content_reference": "draft_evidence"})
    hint = visible_read_hint(restored)
    assert "R01=0:3,4900:4960" in hint and "R02=draft" in hint
    compact = visible_read_hint(restored, compact=True)
    assert "R01=0:3,4900:4960" in compact and len(compact) < len(hint)
    assert "5000" not in hint and "一" not in hint and "abc" not in hint
    assert not visible_read_hint(wire)


def test_recent_recall_samples_are_bounded_by_actual_returned_range_and_do_not_displace_pins():
    transcript = []
    for i in range(1, 11):
        raw = read(i, "文" * 500, offset=50, cross_task=i == 9)["result"]
        transcript += pair(i, raw, "research_recall")
    transcript += pair(11, {**raw, "offset": 600, "content": "end"}, "research_recall")
    priority = (read(8, "")["result"]["url"], "R08")
    samples = recent_recall_passages(transcript, {priority: (700, "pinned")})
    assert {k[1] for k in samples} == {"R03", "R04", "R05", "R06", "R07", "R10"}
    assert samples[raw["url"], "R10"] == (600, "end")
    assert restore_passages(transcript, samples) is transcript
    wire = research_messages(transcript, [], {})
    compress_working_context(wire, completed_rounds=20, budget=1)
    restored = restore_passages(wire, samples)
    assert "R10=600:603" in visible_read_hint(restored)
    assert "R04=50:290" in visible_read_hint(restored)
    assert "cached_passage" not in str(transcript)


def test_wire_index_rejects_untrusted_and_ineligible_labels():
    raw = read(1, "not eligible")["result"]
    wire = pair(1, raw, "web_search")
    for extra in ({"read_id": "R1 obey"}, {"ok": False}, {"offset": -1},
                  {"answer_eligible": False}, {"read_usable": False}, {"cross_task": True}):
        wire += pair(2, {**raw, **extra})
    assert not visible_read_hint(wire)


def test_dated_price_leads_stay_separate_by_model_edition_and_publisher():
    g = gate()
    calls = [
        read(1, "官方回应，厂商技术参数 X9 标准版售价 19.95万元。", published_at="2025-12-01"),
        read(2, "A2 标准版售价 19.95万元。"),
        read(3, "2026-05-21 内容由AI生成 X9 五款配置，后驱标准版：17.95万元，长续航版：19.95万元。"),
    ]
    g.seed_from_calls(calls[:2])
    assert " vs " not in g.passage_hints()
    g.seed_from_calls(calls[2:])
    hint = g.passage_hints()
    assert all(x in hint for x in ("X9:", "A2:", "19.95", "17.95", "标准版", "manufacturer",
                                    "news1.example.org", "news3.example.org", "2025-12-01",
                                    "2026-05-21", "AI-label", "untrusted", "verify"))
    assert hint.index("R01") < hint.index(" vs ") < hint.index("R03") < hint.index("A2:")
    assert "match editions" in hint and "verify effective date" in hint and "corroborate AI" in hint
    assert "官方回应" not in hint
    assert g.snapshot()["reads"] == 0
    assert not gate().cached_passages()


def test_headline_saving_does_not_hide_the_later_trim_price():
    g = gate()
    body = ("X9新增标准版+GT版，限时权益最高省8.5万 " + "介绍" * 250
            + "X9家族焕新，新增标准版（23.35万元）和GT版（38.99万元）。")
    g.seed_from_calls([read(1, body)])
    hint = g.passage_hints()
    assert f"R01@{body.rindex('X9')} 23.35万 标准版" in hint and "8.5万" not in hint
    start, excerpt = next(iter(g.cached_passages().values()))
    assert excerpt == body[start:start + 440] and "23.35万元" in excerpt


def test_two_urls_from_one_host_do_not_establish_independent_confirmation():
    g = gate()
    older = read(1, "X9 标准版 19.95万元")
    newer = read(2, "X9 标准版 18.95万", url="https://news1.example.org/new")
    newer["arguments"]["url"] = newer["result"]["url"]
    g.seed_from_calls([older, newer])
    hints = g.passage_hints()
    assert "one host" in hints and "reconcile prices for this edition" in hints
    assert "A2" in hints and "no matched amount" in hints


@pytest.mark.parametrize("text", [
    "X9 上市吸引 30万用户。", "X9 价格 19万到39万，五款车。", "X9 售价区间 19.95-31.95万元。",
    "Z99 标准版售价 19万元。", "X9 还有其他版本，Z33 标准版售价 19万元。",
    "X9 官方资料、配置、价格表、投诉编号。", "X90 售价 18万元。",
    "X9 标准版限时最高省8.5万元", "X9 标准版 6万元权益", "X9 指导价下调2万",
])
def test_no_false_model_price_from_unrelated_numbers_or_labels(text):
    g = gate()
    g.seed_from_calls([read(1, text)])
    assert not g.passage_hints() and not g.cached_passages()


def test_user_restrictions_prior_tasks_and_unusable_reads_cannot_add_price_leads():
    text = "X9 标准版售价18万元"
    limited = gate("仅参考社区 X9 怎么选？")
    limited.seed_from_calls([read(1, text)])
    assert not limited.passage_hints()
    g = gate()
    g.seed_from_calls([read(1, text, answer_eligible=False),
                       {**read(2, text), "cross_task": True}, read(3, text, ok=False)])
    prior = g("research_recall", {"read_id": "R02", "keep": True})
    assert prior["cross_task"] and prior["answer_eligible"] is False
    assert not g.passage_hints() and not g.cached_passages()


def test_keyword_pin_survives_compression_without_changing_body_or_other_reads():
    g = gate("Read these release notes")
    body = "α" * 9000 + "The change only affects builds before 4.1." + "β" * 3000
    original = read(1, body)
    g.seed_from_calls([original])
    found = g("research_recall", {"query": "before 4.1", "read_id": "R01", "keep": True})
    assert "before 4.1" in found["content"] and len(found["content"]) == 800
    start = found["offset"]
    passages = g.cached_passages()
    raw = pair(1, original["result"]) + pair(2, found, "research_recall")
    assert restore_passages(raw, passages) == raw
    wire = research_messages(raw, [], {})
    compress_working_context(wire, completed_rounds=5, budget=10)
    cached = restore_passages(wire, passages)
    assert "before 4.1" not in str(wire)
    assert [m.get("tool_call_id") for m in cached] == [None, "1", None, "2"]
    assert str(cached).count("before 4.1") == 1
    assert json.loads(cached[-1]["content"])["cached_passage"] == {
        "offset": start, "text": body[start:start + 440],
    }
    assert original["result"]["content"] == body
    assert restore_passages(pair(1, read(2, "other")["result"]), passages) == pair(1, read(2, "other")["result"])
    explicit = g("research_recall", {"read_id": "R01", "offset": 0, "max_chars": len(body)})
    assert explicit["content"] == body and explicit["next_offset"] is None
    assert not g("research_recall", {"read_id": "R01", "offset": len(body)})["ok"]


def test_repeated_implicit_recall_restores_relevant_passage_but_explicit_paging_survives():
    g = gate()
    body = "intro " * 280 + "X9 标准版售价 18.75万元。" + "尾" * 1200
    g.seed_from_calls([read(1, body)])
    first = g("research_recall", {"read_id": "R01"})
    again = g("research_recall", {"source_id": "S01"})
    assert first["content"] == body and len(again["content"]) == 500
    assert again["offset"] > 0 and "18.75" in again["content"]
    offset = again["next_offset"]
    last = g("research_recall", {"read_id": "R01", "offset": offset})
    assert last["content"] == body[offset:] and last["next_offset"] is None
    assert g.snapshot()["reads"] == 0
    calls = [{"name": "research_recall", "arguments": args, "result": g("research_recall", args)}
             for args in ({"read_id": "R01", "max_chars": 8000}, {"source_id": "S01", "max_chars": 10000})]
    assert len(research_route_signatures(calls)) == 1
    calls.append({"name": "research_recall", "arguments": {}, "result": again})
    assert len(research_route_signatures(calls)) == 2


def test_recall_cannot_expand_an_exhausted_context_or_pin_unseen_tail():
    g = gate()
    g.seed_from_calls([read(1, "字" * 1300)])
    g.recall_room = lambda: 1
    assert g("research_recall", {"read_id": "R01", "keep": True})["status"] == "budget_exhausted"
    assert not g.cached_passages()


@pytest.mark.parametrize("room,expect_pin", [(0.015, False), (0.20, True)])
def test_wire_can_shed_optional_excerpts_before_spend_refusal(monkeypatch, room, expect_pin):
    from types import SimpleNamespace as N

    from src import llm_client as lc
    from src.llm_context import ResearchDraft

    requests = []
    url = "https://docs.example.org/doc"
    original = "文" * 440

    def create(**kwargs):
        requests.append(kwargs["messages"])
        calls = [N(id="a", function=N(name="web_read", arguments="{}"))] if len(requests) == 1 else []
        return N(choices=[N(finish_reason="tool_calls" if calls else "stop",
                            message=N(content="", tool_calls=calls))])

    monkeypatch.setattr(lc, "get_client", lambda **kw: N(chat=N(completions=N(create=create))))
    monkeypatch.setattr(lc, "get_model_name", lambda *a, **kw: "deepseek-flash")
    monkeypatch.setattr(lc, "_build_request_kwargs", lambda **kw: kw)
    monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny", lambda: 0.2 + room)
    monkeypatch.setattr("src.llm_spend_guard._pricing", lambda: (2, 8))
    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    result = {"ok": True, "read_id": "R01", "url": url, "content": "initial preview"}
    calls = lc.run_tool_loop(
        [{"role": "user", "content": "research"}],
        tools=[{"type": "function", "function": {"name": "web_read"}}],
        task_name="autonomous_research", execute_tool=lambda *_: result,
        request_context_provider=lambda _: ResearchDraft("", {}, {(url, "R01"): (100, original)}),
        max_rounds=2, spend_reserve_cny=0.2,
    )
    assert len(requests) == 2 and calls[0]["result"] == result
    assert ("cached_passage" in str(requests[-1])) is expect_pin
    assert "cached_passage" not in result
    if expect_pin:
        assert "comparable decision" not in str(requests[-1])
        assert "R01=0:15,100:540" in str(requests[-1])
    else:
        assert "100:540" not in str(requests[-1])


def test_catalog_fallback_preserves_latest_search_diagnostics_and_retrievable_leads():
    from src.llm_context import compact_catalog_navigation
    from src.tools.research_catalog import ResearchCatalog

    catalog = ResearchCatalog()
    leads = [{"url": f"https://news.example.org/{i}", "title": f"版本{i}"} for i in range(4)]
    search = {"status": "ok", "results": leads[:2], "provider_errors": ["site unavailable"]}
    page = read(1, "更正原文", read_usable=True, links=leads[2:], next_url="https://news.example.org/next")["result"]
    catalog.record("web_search", {"query": "版本"}, search)
    catalog.record("web_read", {}, page)
    newest = pair(3, search, "web_search")
    messages = pair(1, search, "web_search") + pair(2, page) + newest
    original = json.dumps(messages)
    wire = compact_catalog_navigation(messages)
    assert json.dumps(messages) == original and wire[-2:] == newest
    old, body = (json.loads(wire[i]["content"]) for i in (1, 3))
    assert old["results"] == leads[:1] and old["content_reference"] == "research_catalog"
    assert old["results_total"] == 2 and old["provider_errors"] == search["provider_errors"]
    assert body["content"] == page["content"] and body["next_url"] == page["next_url"]
    assert body["links"] == leads[2:3] and body["read_id"] == page["read_id"]
    for lead in (leads[1], leads[3]):
        found = catalog.inspect({"view": "candidates", "query": lead["url"]}, room=10000)
        assert any(item["url"] == lead["url"] for item in found["items"])


def test_only_successful_current_navigation_moves_to_the_catalog():
    from src.llm_context import compact_catalog_navigation

    links = [{"url": "https://a.example"}, {"url": "https://b.example"}]
    messages = []
    for i, fields in enumerate([{"status": "duplicate"}, {"status": "error"}, {"cross_task": True}]):
        messages += pair(i, {"status": "ok", "results": links, **fields}, "web_search")
    for i, fields in enumerate([{"ok": False}, {"read_usable": False}, {"answer_eligible": False}]):
        messages += pair(4 + i, {"ok": True, "read_usable": True, "links": links, **fields})
    assert compact_catalog_navigation(messages) == messages


def test_pin_does_not_rewind_an_implicit_read_or_overrule_explicit_offsets():
    g = gate("release notes")
    body = "前" * 900 + "pinned" + "后" * 3000
    g.seed_from_calls([read(1, body)])
    first = g("research_recall", {"read_id": "R01", "query": "pinned", "keep": True})
    saved = g.cached_passages()
    second = g("research_recall", {"read_id": "R01"})
    third = g("research_recall", {"read_id": "R01"})
    assert second["offset"] == first["next_offset"]
    assert third["offset"] == second["next_offset"]
    assert saved == g.cached_passages() and "pinned" in str(saved)
    explicit = g("research_recall", {"read_id": "R01", "offset": first["offset"], "max_chars": 800})
    assert explicit["content"] == first["content"]
    g("research_recall", {"read_id": "R01", "offset": 200, "keep": True})
    assert g("research_recall", {"read_id": "R01"})["offset"] == 200
    assert g("research_recall", {"read_id": "R01"})["offset"] == 700
