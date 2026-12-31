"""Regression checks for research handoff, with no paid or network calls."""
from __future__ import annotations

import json
from types import SimpleNamespace as N

import pytest

from src.application.chat_service import ChatService
from src.context_builder import build_messages
from src.llm_context import research_messages
from src.tools.research_budget import _answer_spend_reserve_cny
from src.tools.research_total import calculation_notes, research_total
from src.tools.web_agent import WebToolTrace
from src.web.browse_read import _payload
from src.web.research.read_adequacy import classify_read_outcome
from src.web.tool_evidence import admit_tool_evidence
from tests.test_research_focused_evidence import recall
from tests.test_research_passages import gate, read


def test_bounded_notes_keep_five_options_and_the_exact_difference():
    calls = []
    for price in (233500, 239800, 249800, 259500, 256500):
        args = dict(price=price, target=250000, tax_pct=5, included_vat_pct=13,
                    fees_low=7500, fees_high=7500)
        calls.append(dict(name="research_total", arguments=args, result=research_total(args)))
    notes = calculation_notes(calls * 2)
    assert notes.count("基础价") == 5
    assert "268353.10" in notes and "18353.10" in notes and "基础价233500" in notes
    assert "未展示" not in notes and len(notes) <= 600
    for price in range(100000, 100030):
        calls.append(dict(name="research_total", arguments={**args, "price": price}, result={"ok": True}))
    limited = calculation_notes(calls)
    assert "未展示" in limited and "基础价100029" in limited and len(limited) <= 600


def test_flash_reserve_leaves_room_for_research_and_respects_an_explicit_override(monkeypatch):
    from src import llm_spend_guard as guard
    from src.performance_budget import flash_output_tokens

    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    monkeypatch.setenv("LLM_SPEND_INPUT_CNY_PER_MTOK", "2")
    monkeypatch.setenv("LLM_SPEND_OUTPUT_CNY_PER_MTOK", "8")
    monkeypatch.delenv("RESEARCH_ANSWER_BOUNDED_POLICY", raising=False)
    monkeypatch.delenv("WEB_AUTONOMOUS_ANSWER_RESERVE_CNY", raising=False)
    monkeypatch.setattr(guard, "remaining_budget_cny", lambda: 0.834057)
    reserve = _answer_spend_reserve_cny(False)
    assert reserve <= 0.834057 / 2
    assert flash_output_tokens(reserve, 120393) > 16384
    monkeypatch.setenv("RESEARCH_ANSWER_BOUNDED_POLICY", "true")
    assert _answer_spend_reserve_cny(False) == pytest.approx(0.23192)
    monkeypatch.delenv("RESEARCH_ANSWER_BOUNDED_POLICY")
    monkeypatch.setattr(guard, "remaining_budget_cny", lambda: 0.36)
    assert _answer_spend_reserve_cny(False) == pytest.approx(0.23192)
    monkeypatch.setenv("WEB_AUTONOMOUS_ANSWER_RESERVE_CNY", "0.10")
    assert _answer_spend_reserve_cny(False) == 0.10


def test_natural_stop_protects_the_same_writer_room_without_disabling_thinking(monkeypatch):
    from tests.test_answer_evidence import _page, _read

    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    monkeypatch.delenv("WEB_TOOL_CONTEXT_MAX_CHARS", raising=False)
    monkeypatch.delenv("RESEARCH_ANSWER_BOUNDED_POLICY", raising=False)
    monkeypatch.setenv("LLM_SPEND_INPUT_CNY_PER_MTOK", "2")
    monkeypatch.setenv("LLM_SPEND_OUTPUT_CNY_PER_MTOK", "8")
    monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny", lambda: 0.40)
    row = _read("https://docs.example/report", _page("test", paragraphs=1500))
    trace = WebToolTrace(evidence_calls=(row,), query="test", stop_reason="completed")
    block = ChatService._preparation_web_context(
        "", trace, instructions=("instructions" * 500,), route={"model_profile": "flash"},
        rag={"web_tools": {"stop_reason": "completed"}},
        answer_validation={"allowed_attempts": 1, "evidence_rows": [{}]},
    )
    assert "https://docs.example/report" in block
    assert len(block) < len(trace.context_block(for_model=True))


@pytest.mark.parametrize("title,path,body", [
    ("404 您访问的页面找不到了", "static/babyhome.htm", "404您访问的页面走丢在寻找梦想的路上了" + "公益活动" * 22),
    ("404,您访问的页面已经不存在!", "404.html", "您访问的页面不见了！\n2秒后您将去首页\n" + "账号密码登录" * 14),
    ("404 Not Found", "gone", "404 Not Found\n" + "try again\n" * 10),
])
def test_error_landing_cannot_be_read_replayed_or_authorize_links(title, path, body):
    url = "https://docs.example.org/" + path
    other = "https://docs.example.org/unseen"
    payload = _payload(dict(title=title, text=body), url, 800, include_discussion=False, max_comments=0)
    assert payload["error_code"] == "browse_not_found"
    old = read(1, body, title=title, url=url, read_usable=True, links=[{"url": other}])
    old["arguments"]["url"] = url
    next_read = read(2, "Content from a new page.", url=other)
    next_read["arguments"]["url"] = other
    assert classify_read_outcome(old["result"]) == "unusable"
    admitted, rejected = admit_tool_evidence([old, next_read], user_urls=(url,))
    assert not admitted and rejected[0]["reason"] == "not_found_shell"
    trace = WebToolTrace(calls=(old,), evidence_calls=(old,), require_discovery=False)
    assert not trace.used and not trace.context_block() and not trace.to_dict()["used_sources"]


@pytest.mark.parametrize("text", ["404 Not Found 是 HTTP 状态码。", "配置错误页时先检查路径。", "A 404 example."])
def test_real_short_article_about_not_found_survives(text):
    row = read(1, text, title="404 错误处理指南", url="https://docs.example.org/404.html")
    assert classify_read_outcome(row["result"]) == "usable"
    assert admit_tool_evidence([row], require_discovery=False)[0]


def test_unusable_read_cannot_become_a_source_even_without_an_eligibility_flag():
    call = read(1, "Discarded response", read_usable=False)
    admitted, rejected = admit_tool_evidence([call], require_discovery=False)
    assert not admitted and rejected[0]["reason"] == "not_answer_eligible"
    for prior in (None, (call,)):
        trace = WebToolTrace(calls=(call,), evidence_calls=prior, require_discovery=False)
        assert not trace.used and not trace.to_dict()["used_sources"]
    assert "answer_eligible" not in call["result"]


def test_degraded_sources_stay_in_the_admitted_set():
    good = {"url": "https://example.org/ok", "title": "Document"}
    failed = read(1, "", ok=False)
    rejected = read(2, "Forbidden", answer_eligible=False)
    other = read(3, "Exploration only")
    tools = {"calls": [failed, rejected, other], "used_sources": [good]}
    prepared = N(rag={"web_tools": tools})
    assert ChatService._delivery_sources(None, prepared) == [good]
    assert not ChatService._delivery_sources(None, prepared, rows_only=True)
    row = N(url="https://example.org/selected", title="Selected")
    assert ChatService._delivery_sources(None, prepared, (row,)) == [vars(row)]
    tools["used_sources"] = []
    assert not ChatService._delivery_sources(None, prepared)


def test_web_and_local_references_have_distinct_instructions():
    from src.pedagogy.evidence import EvidenceDisclosurePolicy, build_evidence_units

    def prompt(rag):
        units = build_evidence_units(rag=rag, web_context="A fact from https://docs.example.org/a")
        material = EvidenceDisclosurePolicy().select(units=units, plan=N(disclosure_level=5))
        return build_messages("请核对", "Explain", "普通", {}, rag_context=material.context)[0]["content"]

    web = prompt({})
    assert "exact source URLs" in web and "Preserve citation numbers" not in web
    mixed = prompt({"results": [{"chunk": {"source_path": "notes.md", "text": "Local record"}}]})
    assert "exact source URLs" in mixed and "only for numbered local documents" in mixed
    assert "notes.md" in mixed and "https://docs.example.org/a" in mixed


def test_implicit_recall_advances_but_explicit_rechecks_and_pins_win():
    g = gate()
    body = "a" * 8000 + "b" * 1500
    g.seed_from_calls([read(1, body)])
    def get(**kw):
        return g("research_recall", {"read_id": "R01", **kw})
    assert get()["next_offset"] == 8000
    assert get()["content"] == "b" * 500
    assert get(offset=0, max_chars=500)["content"] == "a" * 500
    assert get(offset=1200, keep=True)["offset"] == get()["offset"] == 1200


@pytest.mark.parametrize("start,text,kept,offset", [
    (103, "DEFghi", "ABC", 100), (97, "xyzABC", "DEF", 103),
    (103, "ZZZghi", "ABCDEF", 100), (101, "BCD", "ABCDEF", 100),
])
def test_overlap_removes_only_matching_edges_of_older_wire_copy(start, text, kept, offset):
    old, new = recall(1, 100, "ABCDEF"), recall(2, start, text)
    wire = research_messages(old + new, [], {})
    earlier = json.loads(wire[1]["content"])
    assert earlier["content"] == kept and earlier["offset"] == offset
    assert earlier["end_offset"] == offset + len(kept)
    assert wire[-1] == new[-1] and json.loads(old[1]["content"])["content"] == "ABCDEF"
