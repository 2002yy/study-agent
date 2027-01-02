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
    assert "what actually shipped" in system and "user's starting point" in system
    command = SimpleNamespace(user_input=question, conversation_instruction="")
    for rows in ((), ({"id": "X", "status": "supported", "question": "UNTRUSTED"},)):
        trace = WebToolTrace(calls=(read("https://docs.example.org", "UNTRUSTED"),),
                             stop_reason="spend_reserve", research_coverage=rows)
        text = ChatService._preparation_instruction(None, command, trace, "")
        assert "研究记录漏掉" in text and "反例" in text and "未核实" in text
        assert "用户当前状态" in text and "提案与已发布行为" in text and "验证方法" in text
        assert "尊重明确的版本限制" in text and "仅凭当前版本" in text
        assert not any(s in text for s in ("预留费用", "剩余额度", "实际停止原因", "spend_reserve"))
        assert "UNTRUSTED" not in text
    assert not ChatService._preparation_instruction(None, command, WebToolTrace(), "")


def test_small_context_overflow_retires_only_the_necessary_older_excerpt():
    from src.llm_context import transcript_chars, visible_read_hint

    messages = []
    for n in range(1, 4):
        messages.extend(pair(n, dict(ok=True, read_id=f"R0{n}", url=f"https://lab.example.org/{n}",
                                    content=f"report {n} " * 400)))

    def compress(limit):
        wire = [dict(row) for row in messages]
        stats = compress_working_context(wire, completed_rounds=3, keep_rounds=1, budget=limit)
        assert stats["after"] == transcript_chars(wire)
        return wire

    first_pass = compress(6000)
    assert "R02=0:700" in visible_read_hint(first_pass)
    # One extra character of pressure should not erase both older sources.
    limit = transcript_chars(first_pass) - 1
    limited = compress(limit)
    assert transcript_chars(limited) <= limit
    assert "R01=" not in visible_read_hint(limited)
    assert "R02=0:700" in visible_read_hint(limited)
    assert limited[-1] == messages[-1]
    assert "R02=" not in visible_read_hint(compress(100))
    assert all("_compressed" not in m["content"] for m in messages[1::2])


def test_last_resort_page_compaction_preserves_identity_pins_and_the_whole_latest_batch():
    from src.llm_context import compact_review_history

    page = dict(ok=True, url="https://lab.example.org/a", read_id="R02", content="old " * 500,
                cached_passage={"offset": 1500, "text": "old "})
    older = pair(1, page)
    for i, fields in enumerate([{"read_id": ""}, {"cross_task": True}, {"read_usable": False},
                                {"answer_eligible": False}, {"url": ""}], 2):
        older.extend(pair(i, {**page, **fields}))
    latest = pair(7, {**page, "read_id": "R07"})
    second = pair(8, {**page, "read_id": "R08"})
    latest[0]["tool_calls"].extend(second[0]["tool_calls"])
    latest.append(second[1])
    raw = older + latest
    original = json.dumps(raw)
    assert compact_review_history(raw, catalog=True) == raw
    review = compact_review_history(raw, catalog=True, compact_pages=True)
    summary = json.loads(review[1]["content"])
    assert summary["url"] == page["url"] and summary["read_id"] == "R02"
    assert summary["cached_passage"] == page["cached_passage"]
    assert summary["excerpt"] == page["content"][:240]
    assert review[2:] == raw[2:] and json.dumps(raw) == original


@pytest.mark.parametrize("snippet_budget", [None, 10000])
def test_search_metadata_deduplication_leaves_distinct_queries_and_diagnostics(snippet_budget):
    term = "同名项目 Linux 发布记录"
    hit = {"title": "更正", "url": "https://docs.example.org/update", "snippet": "不同发行版"}
    base = dict(status="ok", raw_query=term, canonical_query=term, adopted_query=term,
                query_variants=[term], attempted_queries=[term], results=[hit], provider_errors=["busy"])
    changed = dict(base, raw_query=term + "?", canonical_query="linux", query_variants=["linux", term],
                   attempted_queries=[term, term])
    failed = dict(base, status="error", results=[])
    original = pair(1, base, "web_search") + pair(2, changed, "web_search") + pair(3, failed, "web_search")
    saved = json.dumps(original)
    reduced = research_messages(original, [], {}, snippet_budget=snippet_budget)
    first, second, third = (json.loads(m["content"]) for m in reduced if m["role"] == "tool")
    assert first["adopted_query"] == term and first["provider_errors"] == ["busy"]
    assert not ({"raw_query", "canonical_query", "query_variants", "attempted_queries"} & first.keys())
    assert second == changed and third == failed and json.dumps(original) == saved
    assert serialized_request_chars(reduced) < serialized_request_chars(original)
