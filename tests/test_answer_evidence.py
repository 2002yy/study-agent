"""Answer evidence is allocated per source, not cut at a global prefix."""

from __future__ import annotations

from src.tools.web_agent import WebToolTrace
from src.web.answer_evidence import assemble_answer_evidence


def _read(url: str, body: str, *, title: str = "") -> dict:
    return {
        "name": "web_read",
        "arguments": {"url": url},
        "result": {
            "ok": True,
            "status": "read",
            "url": url,
            "title": title or url,
            "content": body,
            "method": "read",
        },
    }


def _page(name: str, *, paragraphs: int = 120, key: str = "") -> str:
    lines = [
        f"{name} 第{index}段：这是一段测试正文，说明背景信息与细节。"
        for index in range(paragraphs)
    ]
    if key:
        lines[paragraphs // 2] = key
    return "\n".join(lines)


def test_the_last_long_source_is_not_dropped_by_the_first_two():
    calls = [
        _read("https://a.example/1", _page("A")),
        _read("https://b.example/2", _page("B")),
        _read(
            "https://c.example/3",
            _page("C", key="最后指出 alpha 方案的反例与限制，不可忽略。"),
        ),
    ]

    block = assemble_answer_evidence(
        calls, query="alpha 与 beta 的机制", limit=9000
    )

    assert len(block) <= 9000
    assert all(host in block for host in ("a.example", "b.example", "c.example"))
    assert "反例与限制" in block


def test_a_short_source_keeps_its_whole_body_before_long_ones_share():
    short = "短页开头。\n" + ("短页正文内容。" * 40) + "\n短页结尾标记ALPHAEND。"
    calls = [
        _read("https://short.example/s", short),
        _read("https://long.example/1", _page("L1", paragraphs=400)),
        _read("https://long.example/2", _page("L2", paragraphs=400)),
    ]

    block = assemble_answer_evidence(calls, query="alpha", limit=12000)

    assert len(block) <= 12000
    assert "短页结尾标记ALPHAEND" in block
    assert "L1 第350段" not in block  # a long page is trimmed, the short one is not
    assert "long.example/1" in block and "long.example/2" in block


def test_identical_bodies_spend_the_budget_once():
    shared = _page("S", paragraphs=300, key="重复正文中的 alpha 结论。")
    calls = [
        _read("https://one.example/doc", shared),
        _read("https://mirror.example/doc", shared),
        _read(
            "https://other.example/doc",
            _page("O", paragraphs=300, key="另一个来源的 beta 反例。"),
        ),
    ]

    block = assemble_answer_evidence(calls, query="alpha beta", limit=9000)

    assert len(block) <= 9000
    assert "正文与来源 1 相同" in block
    assert "beta 反例" in block


def test_head_and_tail_survive_a_page_without_matching_terms():
    body = "\n".join(
        ["开头定义：这一页先给出背景。"]
        + [f"中段 {index}：普通说明文字，不含任何关键词。" for index in range(300)]
        + ["结论在最后：最后一段仍然保留。"],
    )
    calls = [_read("https://plain.example/doc", body)]

    block = assemble_answer_evidence(calls, query="完全无关的问题", limit=3000)

    assert len(block) <= 3000
    assert "开头定义" in block
    assert "结论在最后" in block


def test_cross_language_page_fills_space_in_document_order():
    body = "\n".join(
        f"Section {index}: the article explains concurrency and locking in detail."
        for index in range(80)
    )
    calls = [_read("https://en.example/doc", body)]

    block = assemble_answer_evidence(calls, query="如何避免死锁", limit=4000)

    assert len(block) <= 4000
    assert "Section 40" in block


def _search(urls: list[str]) -> dict:
    return {
        "name": "web_search",
        "arguments": {"query": "alpha"},
        "result": {
            "status": "ok",
            "results": [{"title": url, "url": url} for url in urls],
        },
    }


def test_context_block_uses_the_query_and_keeps_every_admitted_url():
    reads = [
        _read(f"https://source.example/{index}", _page(f"S{index}"))
        for index in range(1, 4)
    ]
    trace = WebToolTrace(
        calls=(_search([row["result"]["url"] for row in reads]), *reads),
        query="alpha 机制",
    )

    block = trace.context_block()

    assert len(block) <= 30000
    assert all(f"source.example/{index}" in block for index in range(1, 4))


def test_trace_keeps_the_raw_bodies_that_the_block_compressed(monkeypatch):
    monkeypatch.setenv("WEB_TOOL_CONTEXT_MAX_CHARS", "5000")
    body = _page("R", paragraphs=300, key="alpha 原始正文。")
    url = "https://raw.example/doc"
    read = _read(url, body)
    trace = WebToolTrace(
        calls=(_search([url]), read), query="alpha", evidence_calls=(read,)
    )

    block = trace.context_block()
    stored = next(
        call["result"]["content"]
        for call in trace.to_dict()["calls"]
        if call["name"] == "web_read"
    )

    assert len(block) < len(stored)
    assert stored == body


def test_block_never_exceeds_its_limit_even_with_many_headers():
    calls = [
        _read(
            f"https://source-{index}.example/{'x' * 60}",
            _page(f"S{index}", paragraphs=80),
        )
        for index in range(8)
    ]

    block = assemble_answer_evidence(calls, query="alpha", limit=1000)

    assert len(block) <= 1000


def test_long_research_retains_ledger_linked_body_instead_of_only_headers():
    reads = [
        _read(f"https://source-{index}.example/{'x' * 80}", _page(f"S{index}", paragraphs=120))
        for index in range(90)
    ]
    first = reads[0]
    first["result"]["read_id"] = "R01"
    first["result"]["content"] = "Critical measured result: 20 ms.\n" + first["result"]["content"]
    block = assemble_answer_evidence(reads, query="measured result", limit=5000, priority_refs=["R01"])
    assert len(block) <= 5000
    assert "Critical measured result: 20 ms." in block
    assert "[R01]" in block
    assert "完整读取仍保留在研究记录" in block


def test_manual_and_live_research_only_share_an_identical_evidence_block():
    from src.application.chat_service import ChatService

    url = "https://a.example/guide"
    trace = WebToolTrace(evidence_calls=(_read(url, _page("A")),))
    block = trace.context_block()
    assert url in block
    merge = ChatService._preparation_web_context
    assert merge(block, trace) == block
    for other in (block.replace(url, "https://b.example/guide"), block + " updated"):
        assert merge(other, trace) == other + "\n\n" + block


def test_flash_model_projection_expands_while_saved_preview_and_explicit_limit_remain_bounded(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    monkeypatch.delenv("WEB_TOOL_CONTEXT_MAX_CHARS", raising=False)
    monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny", lambda: None)
    url = "https://source.example/doc"
    row = _read(url, _page("research", paragraphs=1800))
    trace = WebToolTrace(evidence_calls=(row,), query="report")
    assert len(trace.context_block()) <= 30000
    expanded = trace.context_block(for_model=True)
    assert len(expanded) > 30000 and "第1799段" in expanded
    monkeypatch.setenv("WEB_TOOL_CONTEXT_MAX_CHARS", "6000")
    assert len(trace.context_block(for_model=True)) <= 6000
    monkeypatch.setenv("LLM_SPEND_INPUT_CNY_PER_MTOK", "2")
    monkeypatch.setenv("LLM_SPEND_OUTPUT_CNY_PER_MTOK", "8")
    monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny", lambda: 0.0)
    assert trace.context_block(for_model=True) == ""
    assert trace.context_block()

def test_thinking_writer_shares_spare_balance_with_evidence_and_keeps_originals(monkeypatch):
    from src.application.chat_service import ChatService
    from src.llm_spend_guard import serialized_request_chars
    from src.web.semantic_admission import TRANSPORT_REQUEST_OVERHEAD_CHARS

    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    monkeypatch.delenv("WEB_TOOL_CONTEXT_MAX_CHARS", raising=False)
    monkeypatch.delenv("RESEARCH_ANSWER_BOUNDED_POLICY", raising=False)
    monkeypatch.setenv("LLM_SPEND_INPUT_CNY_PER_MTOK", "2")
    monkeypatch.setenv("LLM_SPEND_OUTPUT_CNY_PER_MTOK", "8")
    monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny", lambda: .40)
    urls = ["https://docs.example/a", "https://docs.example/b"]
    rows = tuple(_read(url, _page(url[-1], paragraphs=900, key="alpha " + url[-1])) for url in urls)
    trace = WebToolTrace(evidence_calls=rows, query="alpha", stop_reason="spend_reserve")
    instructions = ("role" * 2500, "instructions" * 500)
    plan = {"allowed_attempts": 1, "evidence_rows": [{}]}

    def prepare(validation):
        return ChatService._preparation_web_context(
            "", trace, instructions=instructions, route={"model_profile": "flash"},
            rag={"web_tools": {"stop_reason": trace.stop_reason}}, answer_validation=validation,
        )

    ordinary = trace.context_block(for_model=True)
    block = prepare(plan)
    occupied = serialized_request_chars((("", *instructions), trace.query)) + TRANSPORT_REQUEST_OVERHEAD_CHARS
    assert serialized_request_chars(block) <= (200000 - occupied) // 2 < serialized_request_chars(ordinary)
    assert all(url in block and "alpha " + url[-1] in block for url in urls)
    assert prepare(None) == prepare({"allowed_attempts": 0}) == ordinary
    monkeypatch.setenv("RESEARCH_ANSWER_BOUNDED_POLICY", "1")
    assert prepare(plan) == ordinary
    monkeypatch.delenv("RESEARCH_ANSWER_BOUNDED_POLICY")
    monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny", lambda: None)
    assert prepare(plan) == trace.context_block(for_model=True)
    assert all("第899段" in row["result"]["content"] for row in rows)


def test_flash_draft_shares_the_balance_with_prompt_tools_and_final_answer(monkeypatch):
    from src.llm_spend_guard import reservation_cny, serialized_request_chars
    from src.web.semantic_admission import TRANSPORT_REQUEST_OVERHEAD_CHARS

    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    monkeypatch.delenv("WEB_TOOL_CONTEXT_MAX_CHARS", raising=False)
    monkeypatch.setenv("LLM_SPEND_INPUT_CNY_PER_MTOK", "2")
    monkeypatch.setenv("LLM_SPEND_OUTPUT_CNY_PER_MTOK", "8")
    monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny", lambda: .40)
    row = _read("https://docs.example/report", _page("research", paragraphs=1800))
    trace = WebToolTrace(evidence_calls=(row,), query="report")
    base = ([{"role": "user", "content": "x" * 8000}], [{"schema": "y" * 6000}])
    draft = trace.context_block(for_model=True, occupied=base, reserve_cny=.232)
    assert draft and len(draft) < len(trace.context_block(for_model=True))
    prompt = serialized_request_chars([base, draft]) + TRANSPORT_REQUEST_OVERHEAD_CHARS
    assert reservation_cny(prompt_chars=prompt, max_tokens=4096, attempts=1) + .232 <= .40


def test_draft_passages_are_rebuilt_after_budget_shrink_and_never_mark_unseen_text(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    monkeypatch.delenv("WEB_TOOL_CONTEXT_MAX_CHARS", raising=False)
    monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny", lambda: None)
    url = "https://docs.example/article"
    body = "开始。" + "资料正文。" * 3000 + "结束。"
    call = _read(url, body)
    call["result"]["read_id"] = "R01"
    trace = WebToolTrace(evidence_calls=(call,), query="资料")
    passages = {}
    assert body in trace.context_block(for_model=True, projected=passages)
    assert passages == {(url, "R01"): body}
    monkeypatch.setattr("src.context_material.input_room", lambda **_: 8000)
    block = trace.context_block(for_model=True, projected=passages)
    assert passages and body not in block
    assert passages[url, "R01"] in block
    monkeypatch.setattr("src.context_material.input_room", lambda **_: 0)
    assert not trace.context_block(for_model=True, projected=passages)
    assert passages == {}
