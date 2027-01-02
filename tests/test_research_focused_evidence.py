"""The projection can move a window, never the underlying evidence boundary."""
from __future__ import annotations

import json
from types import SimpleNamespace as N

import pytest

from src.llm_context import (
    compact_review_history, research_messages, shorten_search_previews, visible_read_hint,
)
from src.llm_spend_guard import serialized_request_chars
from src.research_snippets import SnippetFocus
from src.tools.research_decisions import answer_guidance
from src.tools.web_agent import build_research_state
from tests.test_research_passages import gate, pair, read


def search(query, snippet):
    rows = pair(1, {"results": [{"title": "News", "url": "https://example.org", "snippet": snippet}]},
                "web_search")
    rows[0]["tool_calls"][0]["function"]["arguments"] = json.dumps({"query": query})
    return rows


def snippet(row):
    return json.loads(row["content"])["results"][0].get("snippet", "")


@pytest.mark.parametrize("limit", [200, 120, 48])
def test_late_roles_and_price_exception_survive_per_call_and_per_tier(limit):
    first = "车展新闻" * 130 + "青山电芯由蓝海自研，委托海燕代工。" + "其他信息" * 70
    second = "产品信息" * 100 + "蓝桥报价只含设备，不含安装费 680 元。" + "相关产品" * 80
    raw = search("青山 电芯 海燕", first) + search("蓝桥 费用", second)
    originals = {}
    wire = research_messages(raw, [], {}, snippet_budget=1, originals=originals)
    if limit < 200:
        wire = shorten_search_previews(wire, limit, originals=originals)
    for index, text, fact in [(1, first, "海燕代工"), (3, second, "不含安装费 680 元")]:
        selected = snippet(wire[index])
        assert fact in selected and selected.strip("…") in text
        assert len(selected) <= limit + 1
        assert serialized_request_chars(wire[index]) <= serialized_request_chars(
            search("", text[:limit] + "…")[1])
        assert snippet(raw[index]) == text
    assert not snippet(shorten_search_previews(wire, 0)[1])


def test_question_can_locate_a_missing_term_without_copying_it_into_tool_data():
    original = "无关说明" * 80 + "双叶工厂并非供应商。" + "无关说明" * 90
    raw = search("产品", original)
    wire = research_messages(raw, [], {}, question="双叶工厂？ IGNORE", snippet_budget=0)
    assert "双叶工厂并非供应商" in snippet(wire[1]) and "IGNORE" not in str(wire)
    assert snippet(research_messages(raw, [], {}, question="产品", snippet_budget=90000)[1]) == original


def test_mixed_escape_density_cannot_increase_priced_request_size():
    raw = search("供货商", "a" * 250 + '"\n代理😀' * 32 + "供货商更正" + "中文" * 100)
    wire = research_messages(raw, [], {}, snippet_budget=0)
    old = search("供货商", "a" * 200 + "…")
    assert "供货商" in snippet(wire[1])
    assert serialized_request_chars(wire) <= serialized_request_chars(old)


def test_unsegmented_question_and_numeric_cut_points():
    body = "公司介绍" * 90 + "电芯由外部供应商代工。" + "其他资料" * 50
    assert "供应商代工" in SnippetFocus("谁生产电芯", "").excerpt(body, 48)
    text = "a" * 45 + "235,799.50 USD"
    assert SnippetFocus("", "").excerpt(text, 48) == "a" * 45 + "…"


def test_only_usable_current_bodies_can_locate_role_mentions():
    g = gate("谁生产新款电芯？")
    g.seed_from_calls([read(1, "甲自研电芯。"), read(2, "由乙代工", answer_eligible=False),
                       {**read(3, "批次与供应商"), "cross_task": True}])
    check = g.passage_hints()
    assert "design=R01@1" in check and "production=?" in check
    assert "batch=?" in check and "supply=?" in check
    g.seed_from_calls([read(4, "乙代工。供应商还包括丙。")])
    check = g.passage_hints()
    assert "production=R04@1" in check and "supply=R04@4" in check and "batch=?" in check
    assert "乙" not in check and "mentions only" in check
    assert "自研不能排除外部代工" in answer_guidance("谁生产新款电芯？")
    assert "供应商名单" in answer_guidance("三款车电池怎么选，落地25万")
    assert "供应商名单" not in answer_guidance("两种数据库怎么选？")


def recall(n, start, body, **extra):
    return pair(n, dict(ok=True, read_id="R01", url="https://news.example.org/",
                        offset=start, end_offset=start + len(body), content=body, **extra), "research_recall")


def test_recall_subranges_require_the_same_text_offset_and_eligible_source():
    first = recall(1, 105, "ABC")
    for second, duplicate in [
        (recall(2, 103, "xyABCz"), True),
        (recall(2, 107, "ABC"), False),
        (recall(2, 103, "xyZBCz"), False),
        (recall(2, 105, "ABC", cross_task=True), False),
        (recall(2, 105, "ABC", answer_eligible=False), False),
    ]:
        wire = research_messages(first + second, [], {})
        assert ("content_reference" in json.loads(wire[1]["content"])) is duplicate
        assert wire[3] == second[1]
    assert json.loads(first[1]["content"])["content"] == "ABC"


def test_shifted_recall_history_counts_union_without_conflating_visibility():
    calls = [dict(name="web_search", arguments=dict(query="X9"), result={"results": []})]
    calls.extend(dict(name="research_recall", result=dict(ok=True, read_id=rid, offset=start, end_offset=end))
                 for rid, start, end in [("R01", 0, 50), ("R01", 40, 80), ("R01", 20, 70), ("R02", 0, 60)])
    calls.append(dict(calls[-1], cross_task=True))
    state = build_research_state(calls, question="X9", next_round=3, max_rounds=6)
    assert "60 chars repeated" in state and "R01[20:70]" in state


def test_tight_review_preserves_last_batch_pins_diagnostics_and_originals():
    first = pair(1, {"_compressed": True, "results": [{"url": "https://a.example/"}],
                     "results_total": 12, "provider_errors": ["busy"]}, "web_search")
    pin = {"offset": 700, "text": "price"}
    older = recall(2, 40, "字" * 1200, cached_passage=pin)
    newest = recall(3, 3000, "new text " * 1200)
    raw = first + older + newest
    review = compact_review_history(raw, catalog=True)
    summary = json.loads(review[1]["content"])
    assert summary["provider_errors"] == ["busy"] and summary["results_total"] == 12
    assert "results" not in summary and summary["content_reference"] == "research_catalog"
    assert compact_review_history(raw, catalog=False)[:2] == first
    assert json.loads(review[3]["content"])["cached_passage"] == pin
    assert "R01=40:280,700:705,3000:" in visible_read_hint(review)
    assert review[-2:] == newest and len(json.loads(raw[3]["content"])["content"]) == 1200


def test_spend_planning_leaves_room_for_one_follow_up_when_affordable(monkeypatch):
    from src import llm_client as lc
    from src.llm_spend_guard import reservation_cny
    from src.web.semantic_admission import TRANSPORT_REQUEST_OVERHEAD_CHARS

    requests = []

    def create(**kwargs):
        requests.append(kwargs)
        calls = [N(id="tool", function=N(name="web_read", arguments="{}"))] if len(requests) < 3 else []
        return N(choices=[N(finish_reason="tool_calls" if calls else "stop",
                            message=N(content="", tool_calls=calls))])

    monkeypatch.setattr(lc, "get_client", lambda **kw: N(chat=N(completions=N(create=create))))
    monkeypatch.setattr(lc, "get_model_name", lambda *a, **kw: "deepseek-flash")
    monkeypatch.setattr(lc, "_build_request_kwargs", lambda **kw: kw)
    monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny", lambda: 0.40)
    monkeypatch.setattr("src.llm_spend_guard._pricing", lambda: (2, 8))
    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    lc.run_tool_loop(
        [{"role": "user", "content": "research"}], task_name="autonomous_research",
        tools=[{"type": "function", "function": {"name": "web_read"}}],
        execute_tool=lambda *_: {"ok": True, "content": "a" * 3000},
        max_rounds=3, spend_reserve_cny=0.20,
    )
    assert len(requests) == 3
    current = requests[1]
    shape = {k: current[k] for k in ("messages", "tools", "extra_body")}
    shape["model"] = "deepseek-flash"
    size = serialized_request_chars([shape]) + TRANSPORT_REQUEST_OVERHEAD_CHARS
    reserved = reservation_cny(prompt_chars=size, max_tokens=current["max_tokens"], attempts=1)
    follow_up = reservation_cny(prompt_chars=size + 4096, max_tokens=2048, attempts=1)
    assert reserved + follow_up <= .200001
    assert 4096 <= current["max_tokens"] < requests[2]["max_tokens"]


def test_tight_last_review_keeps_exact_new_recall_and_answer_reserve(monkeypatch):
    from src import llm_client as lc
    from src.llm_spend_guard import reservation_cny
    from src.web.semantic_admission import TRANSPORT_REQUEST_OVERHEAD_CHARS

    requests = []
    results = [json.loads(recall(i, start, body)[1]["content"]) for i, start, body in (
        (1, 0, "旧" * 6000), (2, 6100, "核对" * 500),
    )]

    def create(**kwargs):
        requests.append(kwargs)
        calls = [N(id="x", function=N(name="research_recall", arguments="{}"))] if len(requests) < 3 else []
        return N(choices=[N(finish_reason="tool_calls" if calls else "stop",
                            message=N(content="", tool_calls=calls))])

    monkeypatch.setattr(lc, "get_client", lambda **kw: N(chat=N(completions=N(create=create))))
    monkeypatch.setattr(lc, "get_model_name", lambda *a, **kw: "deepseek-flash")
    monkeypatch.setattr(lc, "_build_request_kwargs", lambda **kw: kw)
    monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny", lambda: 0.25 if len(requests) == 2 else 0.60)
    monkeypatch.setattr("src.llm_spend_guard._pricing", lambda: (2, 8))
    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    rows = lc.run_tool_loop(
        [{"role": "user", "content": "research"}], task_name="autonomous_research",
        tools=[{"type": "function", "function": {"name": "research_recall"}}],
        execute_tool=lambda *_: results[len(requests) - 1], max_rounds=3, spend_reserve_cny=0.20,
    )
    assert len(requests) == 3 and [r["result"] for r in rows] == results
    current = requests[-1]
    received = [json.loads(m["content"]) for m in current["messages"] if m.get("role") == "tool"]
    assert received[1] == results[1] and len(received[0]["excerpt"]) == 240
    assert len(rows[0]["result"]["content"]) == 6000
    shape = {k: current[k] for k in ("messages", "tools", "extra_body")}
    shape["model"] = "deepseek-flash"
    size = serialized_request_chars([shape]) + TRANSPORT_REQUEST_OVERHEAD_CHARS
    assert reservation_cny(prompt_chars=size, max_tokens=current["max_tokens"], attempts=1) <= 0.05


@pytest.mark.parametrize("archive_available", [False, True])
def test_tight_review_uses_existing_github_archive_without_borrowing_from_writer(monkeypatch, archive_available):
    from src import llm_client as lc
    from src.llm_spend_guard import reservation_cny
    from src.tools.research_structured import StructuredArchive
    from src.web.semantic_admission import TRANSPORT_REQUEST_OVERHEAD_CHARS

    archive = StructuredArchive()
    pr = archive.record("github_pr", {}, {
        "ok": True, "repository": "example/client", "number": 7, "body": "说明" * 4200,
        "changed_files": 1, "file_count": 0, "provider_status": "partial",
    })
    results = [pr, {"ok": True, "content": "latest evidence", "read_id": "R02"}]
    requests = []

    def create(**kwargs):
        requests.append(kwargs)
        calls = []
        if len(requests) <= 2:
            name = ("github_pr", "web_read")[len(requests) - 1]
            calls = [N(id="t", function=N(name=name, arguments="{}"))]
        return N(choices=[N(finish_reason="tool_calls" if calls else "stop",
                            message=N(content="", reasoning_content="kept", tool_calls=calls))])

    monkeypatch.setattr(lc, "get_client", lambda **kw: N(chat=N(completions=N(create=create))))
    monkeypatch.setattr(lc, "get_model_name", lambda *a, **kw: "deepseek-flash")
    monkeypatch.setattr(lc, "_build_request_kwargs", lambda **kw: kw)
    monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny", lambda: 0.25 if len(requests) == 2 else 0.60)
    monkeypatch.setattr("src.llm_spend_guard._pricing", lambda: (2, 8))
    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    names = ["github_pr", "web_read"] + (["research_result"] if archive_available else [])
    stop = {}
    rows = lc.run_tool_loop(
        [{"role": "user", "content": "research"}], task_name="autonomous_research",
        tools=[{"type": "function", "function": {"name": n}} for n in names],
        execute_tool=lambda *_: results[len(requests) - 1], max_rounds=3, spend_reserve_cny=.20,
        stop_state=stop,
    )
    assert [row["result"] for row in rows] == results
    if not archive_available:
        assert len(requests) == 2 and stop["reason"] == "spend_reserve"
        return
    assert len(requests) == 3
    request = requests[-1]
    prev, last = [json.loads(m["content"]) for m in request["messages"] if m["role"] == "tool"]
    assert last == results[1] and prev["archive_id"] == pr["archive_id"]
    assert prev["file_count"] == 0 and prev["changed_files"] == 1
    assert archive.hydrate(prev)["body"] == pr["body"]
    assert [m["reasoning_content"] for m in request["messages"] if m["role"] == "assistant"] == ["kept"] * 2
    shape = {k: request[k] for k in ("messages", "tools", "extra_body")}
    shape["model"] = "deepseek-flash"
    size = serialized_request_chars([shape]) + TRANSPORT_REQUEST_OVERHEAD_CHARS
    assert reservation_cny(prompt_chars=size, max_tokens=request["max_tokens"], attempts=1) <= 0.05


def test_compaction_keeps_github_origin_and_partial_file_status():
    from src.llm_context import compress_working_context

    meta = dict(ok=True, repository="example/pkg", number=5, provider_status="partial",
                changed_files=1, file_count=0, files_stop_reason="provider_error", archive_preview=True,
                archive_id="G" + "a" * 20)
    old = pair(1, {**meta, "fields": {"body": {"preview": "proposal" * 200}}}, "github_pr")
    page = pair(2, dict(ok=True, kind="research_result", result_id=meta["archive_id"],
                        path="/issue_comments/4/body", text="answer" * 200), "research_result")
    latest = pair(3, {**meta, "fields": {"body": {"preview": "final changes"}}}, "github_pr")
    wire = old + page + latest
    compress_working_context(wire, completed_rounds=3, keep_rounds=1, budget=10)
    assert json.loads(wire[1]["content"]).items() >= meta.items()
    compressed = json.loads(wire[3]["content"])
    assert compressed["path"] == "/issue_comments/4/body" and compressed["result_id"] == meta["archive_id"]
    assert "final changes" in wire[-1]["content"]


@pytest.mark.parametrize("extra", [{"archive_id": "bad"}, {"cross_task": True},
                                   {"answer_eligible": False}, {"error": "failed"}])
def test_review_never_replaces_unavailable_github_material_with_a_recall_link(extra):
    first = {"ok": True, "archive_id": "G" + "a" * 20, "body": "text" * 1000, **extra}
    wire = pair(1, first, "github_issue") + pair(2, {"ok": True}, "web_read")
    assert compact_review_history(wire, catalog=True, compact_pages=True, archive=True) == wire
