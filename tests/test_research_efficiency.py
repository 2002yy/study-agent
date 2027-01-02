"""Offline planner controls. No paid or browser requests."""
from __future__ import annotations

import json

import pytest

from src.llm_context import research_messages
from src.tools.web_agent import build_research_state
from src.web.browse_read import _payload
from src.web.research.read_adequacy import READ_UNUSABLE, READ_USABLE, classify_read_outcome
from src.web.tool_evidence import admit_tool_evidence

SHELL = (
    "example.org 正在进行安全验证\n本网站使用安全服务防护恶意自动程序。"
    "在验证您不是自动程序期间，将显示此页面。验证成功。正在等待 example.org 响应"
)


def read(url, content, **fields):
    return {"name": "web_read", "arguments": {"url": url},
            "result": {"ok": True, "url": url, "content": content, **fields}}


def state(calls, question="两款相机怎么选？在意投诉和价格", **options):
    return build_research_state(calls, next_round=3, max_rounds=None, question=question, **options)


def test_waiting_page_is_not_a_source_even_if_older_reader_marked_it_usable():
    assert classify_read_outcome({"ok": True, "content": SHELL, "read_usable": True}) == READ_UNUSABLE
    payload = _payload({"text": SHELL, "challenge": False}, "https://example.org/", 500,
                       include_discussion=True, max_comments=3)
    assert not payload["ok"] and payload["error_code"] == "browse_challenge"
    assert "content" not in payload and "links" not in payload


def test_historical_shell_cannot_authorize_a_link_or_reach_the_answer():
    url, link = "https://example.org/thread", "https://example.org/linked"
    calls = [read(url, SHELL, read_usable=True, links=[{"url": link}]), read(link, "not discovered")]
    admitted, rejected = admit_tool_evidence(calls, user_urls=[url])
    assert not admitted and rejected[0]["reason"] == "verification_shell"
    assert calls[0]["result"]["read_usable"] is True


@pytest.mark.parametrize("text", ["安全验证已通过。", "如何排查验证问题？" + SHELL + " 请核对时间设置。"])
def test_legitimate_short_document_or_quoted_message_is_still_usable(text):
    assert classify_read_outcome({"ok": True, "content": text}) == READ_USABLE


def test_suggest_missing_evidence_types_and_promote_unread_originals_without_counting_them():
    hits = [{"title": "更多口碑", "url": f"https://www.zhihu.com/question/{i}"} for i in range(8)]
    hits += [{"title": title, "url": f"https://source{i}.example.org/doc"}
             for i, title in enumerate(["厂商技术参数", "镜头无法对焦", "当前售价"])]
    hits[-2]["snippet"] = "投诉编号 12345 不应输出"
    search = {"name": "web_search", "arguments": {"query": "选购", "site_key": "zhihu"},
              "result": {"results": hits}}
    calls = [search, read(hits[0]["url"], "用户提到官网、投诉编号、售价。")]
    block = state(calls)
    assert "1 distinct usable" in block and "Source gaps" in block
    assert "include_discussion" not in block
    assert "12345" not in block
    for hit in hits[-3:]:
        assert hit["title"] in block
    calls.append(read(hits[-3]["url"], "厂商技术参数"))
    block = state(calls)
    assert "manufacturer" not in block and "complaint records" in block and "pricing" in block
    calls.append(read(hits[-2]["url"], "投诉编号和售价", answer_eligible=False))
    assert "complaint records" in state(calls)
    calls.append(read(hits[-1]["url"], "投诉编号和售价"))
    assert "Source gaps" not in state(calls)


def test_no_new_source_advice_for_restricted_tasks_or_unusable_reports():
    calls = [read("https://www.reddit.com/r/example", "user report")]
    for question in ("仅参考社区，怎么选？", "Only use Reddit. Which model should I buy?", "锅怎么清理？"):
        assert "Source gaps" not in state(calls, question)
    assert "Source gaps" not in state(calls, allow_read=False)
    calls[0]["result"]["content"] = SHELL
    assert "Source gaps" not in state(calls)


def test_progress_retains_actual_search_and_bounded_recall_ranges():
    calls = [
        {"name": "web_search", "arguments": {"query": "official release"},
         "result": {"results": [{"url": "https://example.org/doc"}]}},
        {"name": "web_search", "result": {"reason": "duplicate_query", "status": "duplicate"}},
        *[{"name": "research_recall", "result": {"ok": True, "read_id": "R01", "content": "private",
                                               "offset": offset, "end_offset": offset + 100}}
          for offset in (0, 100, 0)],
    ]
    block = state(calls)
    assert "Skipped 1 duplicate" in block and "official release -> 1" in block
    assert "1 searches" in block and "seen_unread: 1" in block
    assert block.count("R01[0:100]") == 1 and "R01[100:200]" in block
    assert "private" not in block and "research_find" in block


def tool(name, result):
    return [
        {"role": "assistant", "tool_calls": [{"id": "x", "function": {"name": name}}]},
        {"role": "tool", "tool_call_id": "x", "content": json.dumps(result)},
    ]


def test_remove_preview_only_when_later_recall_contains_it_for_same_read():
    result = {"ok": True, "read_id": "R03", "url": "https://example.org/doc", "content": "first"}
    before = tool("web_read", dict(result, preview=True))
    for offset, read_id, body, elide in [(0, "R03", "first part", True), (1, "R03", "first part", False),
                                         (0, "R02", "first part", False), (0, "R03", "different", False)]:
        after = tool("research_recall", dict(result, offset=offset, read_id=read_id, content=body))
        wire = research_messages(before + after, [], {})
        assert ("content_reference" in json.loads(wire[1]["content"])) is elide
        assert json.loads(wire[-1]["content"])["content"] == body
    assert json.loads(before[1]["content"])["content"] == "first"


def test_local_find_keeps_latest_page_and_does_not_merge_different_scopes():
    from src.tools.research_find import find_passages

    read = {"source_id": "S01", "read_id": "R01", "content": "word " * 100}
    args = {"query": "word", "limit": 1}
    first = find_passages([read], args)
    second = find_passages([read], {**args, "offset": 1})
    private = find_passages([{**read, "cross_task": True}], args)
    raw = [row for page in (first, second, private, first) for row in tool("research_find", page)]
    wire = research_messages(raw, [], {})
    results = [json.loads(row["content"]) for row in wire if row["role"] == "tool"]
    assert "items" not in results[0] and results[0]["content_reference"] == "later_tool_result"
    assert results[0]["next_offset"] == 1 and results[1:] == [second, private, first]
    assert json.loads(raw[1]["content"]) == first


def test_tight_input_prefers_bodies_and_preserves_candidate_identity_and_diagnostics():
    row = {"url": "https://example.org/doc", "title": "Release", "snippet": "示例" * 500}
    original = {"results": [row], "provider_errors": ["timeout"]}
    transcript = tool("web_search", original) + tool("web_read", {"ok": True, "content": "body" * 2000})
    for room, trimmed in [(200, True), (50000, False), (None, False)]:
        wire = research_messages(transcript, [], {}, snippet_budget=room)
        sent = json.loads(wire[1]["content"])
        candidate = sent["results"][0]
        assert (len(candidate["snippet"]) < len(row["snippet"])) is trimmed
        assert candidate["url"] == row["url"] and candidate["title"] == row["title"]
        assert sent["provider_errors"] == ["timeout"]
        assert json.loads(wire[-1]["content"])["content"] == "body" * 2000
    assert json.loads(transcript[1]["content"]) == original


def test_generic_source_suggestions_do_not_displace_an_open_investigation():
    hits = [{"title": title, "url": f"https://lab.example.org/{i}"}
            for i, title in enumerate(["官方参数", "投诉编号", "售价", "夜间对焦复测"])]
    calls = [{"name": "web_search", "arguments": {"query": "两款相机"},
              "result": {"results": hits}}, read("https://www.reddit.com/r/example", "夜间失焦")]
    assert state(calls).split("seen_unread: 4\n")[1].startswith("- 官方参数")
    assert state(calls, focus="镜头维护").split("seen_unread: 4\n")[1].startswith("- 官方参数")
    focused = state(calls, focus="夜间对焦")
    assert "Source gaps" in focused
    assert focused.split("seen_unread: 4\n")[1].startswith("- 夜间对焦复测")
