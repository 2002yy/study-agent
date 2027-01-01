"""Offline regressions for the model's next decision and final answer."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from src.application.chat_service import ChatService
from src.llm_context import compress_working_context, research_messages
from src.llm_spend_guard import serialized_request_chars
from src.tools.research_catalog import ResearchCatalog
from src.tools.web_agent import WebToolTrace
from tests.support.autonomous import FakeRunLoop, autonomous_agent
from tests.test_research_efficiency import read, state
from tests.test_research_passages import pair


def test_only_old_indexed_web_searches_trade_navigation_for_evidence_space():
    hits = [{"title": f"Record {i}", "url": f"https://archives.example.org/record/{i}",
             "snippet": f"Archived details {i}"} for i in range(7)]
    result = {"results": hits, "provider_errors": ["timeout"]}
    catalog = ResearchCatalog()
    catalog.record("web_search", {"query": "records"}, result)
    original = pair(1, result, "web_search") + pair(2, result, "github_search") + pair(3, result, "web_search")
    full, lean = [research_messages(original, [], {}) for _ in range(2)]
    for rows, indexed in ((full, False), (lean, True)):
        compress_working_context(rows, completed_rounds=3, keep_rounds=1, budget=1, catalog=indexed)
    assert serialized_request_chars(lean) < serialized_request_chars(full)
    assert lean[2:] == full[2:] and json.loads(lean[-1]["content"]) == result
    assert len(json.loads(full[1]["content"])["results"]) == 5
    old = json.loads(lean[1]["content"])
    assert old["content_reference"] == "research_catalog" and old["results_total"] == 7
    assert old["provider_errors"] == ["timeout"] and old["results"][0]["url"] == hits[0]["url"]
    assert json.loads(original[1]["content"]) == result
    page = catalog.inspect({"view": "candidates", "query": "Record 4"})
    entry = page["items"][0]
    assert entry["url"] == hits[4]["url"]
    restored = catalog.inspect({"view": "snippet", "query": entry["candidate_id"]})
    assert restored["snippet"] == hits[4]["snippet"] and not restored["answer_eligible"]


def test_new_information_precedes_copies_and_keeps_the_provider_order_for_ties():
    copy = "The supplier issued a correction on the warranty period."
    hits = [{"url": f"https://report{i}.example.org", "title": title, "snippet": snippet}
            for i, (title, snippet) in enumerate([
                ("Overview", ""), ("Update", copy), ("More warranty", ""), ("Syndicated", copy),
                ("Revision", copy.replace("warranty", "repair")), ("Analysis", ""),
            ])]
    search = {"name": "web_search", "arguments": {"query": "repair warranty supplier"},
              "result": {"results": hits}}
    body = read("https://first.example.org", "The supplier released an overview.")
    calls = [search, body]
    question = "Compare warranty and repair"
    block = state(calls, question)
    assert block.index("- Update") < block.index("- Revision") < block.index("- More warranty")
    assert block.index("- Overview") < block.index("- Analysis") and "- Syndicated" not in block
    assert copy not in block and "seen_unread: 6" in block and "1 usable read" in block
    assert hits[0]["title"] == "Overview"
    calls.append(read("https://second.example.org", copy))
    after = state(calls, question)
    assert after.index("- Revision") < after.index("- Update")
    for restricted in (state(calls, "Only use approved reports"), state(calls, question, allow_read=False)):
        assert restricted.index("- Overview") < restricted.index("- Revision")


@pytest.mark.parametrize("flags", [{"answer_eligible": False}, {"cross_task": True}, {"ok": False}])
def test_unusable_or_unrelated_history_cannot_hide_a_gap(flags):
    search = {"name": "web_search", "arguments": {"query": "fallback"},
              "result": {"results": [
                  {"title": "Latency", "url": "https://first.example.org"},
                  {"title": "Fallback", "url": "https://next.example.org"},
              ]}}
    calls = [search, read("https://docs.example.org", "Latency is 50 ms.")]
    unrelated = read("https://other.example.org", "Fallback policy", **flags)
    if "cross_task" in flags:
        unrelated["cross_task"] = unrelated["result"].pop("cross_task")
    block = state([*calls, unrelated], "Latency and fallback")
    assert block.index("- Fallback") < block.index("- Latency")


def test_planner_and_budget_stopped_writer_check_inference_and_omissions(monkeypatch):
    monkeypatch.setenv("WEB_AUTONOMOUS_RESEARCH", "1")
    loop = FakeRunLoop()
    question = "Compare guarantees and identify an alternative"
    autonomous_agent(loop).resolve(question, research_intent=True)
    system = loop.messages[0][0]["content"]
    assert "overturn the decisive inference" in system and "including any omitted asks" in system
    assert "Snippets are never evidence" in system and "Never rank on a disputed premise" in system
    command = SimpleNamespace(user_input=question, conversation_instruction="")
    for rows in ((), ({"id": "X", "status": "supported", "question": "UNTRUSTED"},)):
        trace = WebToolTrace(calls=(read("https://docs.example.org", "UNTRUSTED"),),
                             stop_reason="spend_reserve", research_coverage=rows)
        text = ChatService._preparation_instruction(None, command, trace, "")
        assert "研究记录漏掉" in text and "反例" in text and "未核实" in text
        assert not any(s in text for s in ("预留费用", "剩余额度", "实际停止原因", "spend_reserve"))
        assert "UNTRUSTED" not in text
    assert not ChatService._preparation_instruction(None, command, WebToolTrace(), "")
