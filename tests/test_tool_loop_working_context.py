"""Working-context compression keeps recent rounds and shrinks old ones."""

from __future__ import annotations

import json
from types import SimpleNamespace

from tests.support.tool_loop import patch_client as _patch_client
from src.llm_client import run_tool_loop
from src.llm_context import STATE_NOTE


def _tool_call(call_id: str, url: str) -> SimpleNamespace:
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(
            name="web_read", arguments=json.dumps({"url": url})
        ),
    )


def _message(calls=()) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=None, tool_calls=list(calls))
            )
        ]
    )


class FakeCompletions:
    def __init__(self, responses) -> None:
        self.responses = iter(responses)
        self.requests: list[dict] = []

    def create(self, **kwargs):
        self.requests.append(kwargs)
        return next(self.responses)


def _body(label: str, size: int = 5000) -> str:
    return (label * (size // len(label) + 1))[:size]


def _run(monkeypatch, completions, execute, **kwargs):
    _patch_client(monkeypatch, completions)
    kwargs.setdefault("timeout", 5.0)
    return run_tool_loop(
        [
            {"role": "system", "content": "system"},
            {"role": "user", "content": "research"},
        ],
        tools=[{"type": "function", "function": {"name": "web_read"}}],
        execute_tool=execute,
        max_rounds=4,
        **kwargs,
    )


def _tool_messages(request: dict) -> list[dict]:
    return [row for row in request["messages"] if row.get("role") == "tool"]


def test_older_rounds_are_compressed_and_the_recent_one_is_not(monkeypatch):
    completions = FakeCompletions(
        [
            _message([_tool_call("c1", "https://a.example/1"), _tool_call("c2", "https://a.example/2")]),
            _message([_tool_call("c3", "https://b.example/3")]),
            _message(),
        ]
    )

    def execute(_name, arguments):
        return {"ok": True, "url": arguments["url"], "content": _body(arguments["url"])}

    evidence = _run(
        monkeypatch,
        completions,
        execute,
        context_budget=6000,
        context_keep_rounds=1,
    )

    later = _tool_messages(completions.requests[2])
    first_round = later[:2]
    second_round = later[2:]
    assert all('"_compressed": true' in row["content"] for row in first_round)
    assert all('"content_chars": 5000' in row["content"] for row in first_round)
    assert all(len(row["content"]) < 2000 for row in first_round)
    assert "content" in second_round[0]["content"]
    assert [row["tool_call_id"] for row in later] == ["c1", "c2", "c3"]
    # Evidence is untouched: compression only changes what the model re-reads.
    assert [len(row["result"]["content"]) for row in evidence] == [5000, 5000, 5000]


def test_the_original_system_and_user_messages_are_never_rewritten(monkeypatch):
    completions = FakeCompletions(
        [
            _message([_tool_call("c1", "https://a.example/1")]),
            _message([_tool_call("c2", "https://a.example/2")]),
            _message(),
        ]
    )
    _patch_client(monkeypatch, completions)

    def execute(_name, arguments):
        return {"ok": True, "url": arguments["url"], "content": _body("x")}

    run_tool_loop(
        [{"role": "system", "content": "system"}, {"role": "user", "content": "research"}],
        tools=[{"type": "function", "function": {"name": "web_read"}}],
        execute_tool=execute,
        max_rounds=4,
        timeout=5.0,
        context_budget=4000,
        context_keep_rounds=1,
    )

    third = completions.requests[2]["messages"]
    assert third[0] == {"role": "system", "content": "system"}
    assert third[1] == {"role": "user", "content": "research"}


def test_a_large_budget_leaves_the_transcript_untouched(monkeypatch):
    completions = FakeCompletions(
        [
            _message([_tool_call("c1", "https://a.example/1")]),
            _message([_tool_call("c2", "https://a.example/2")]),
            _message(),
        ]
    )

    def execute(_name, arguments):
        return {"ok": True, "url": arguments["url"], "content": _body("y")}

    _run(
        monkeypatch,
        completions,
        execute,
        context_budget=10_000_000,
        context_keep_rounds=1,
    )

    for row in _tool_messages(completions.requests[2]):
        assert '"_compressed"' not in row["content"]


def test_superseded_state_blocks_collapse_to_a_note(monkeypatch):
    completions = FakeCompletions(
        [
            _message([_tool_call("c1", "https://a.example/1")]),
            _message([_tool_call("c2", "https://a.example/2")]),
            _message([_tool_call("c3", "https://a.example/3")]),
            _message(),
        ]
    )

    def execute(_name, arguments):
        return {"ok": True, "url": arguments["url"], "content": _body("z")}

    _run(
        monkeypatch,
        completions,
        execute,
        context_budget=3000,
        context_keep_rounds=1,
        state_provider=lambda _evidence, _round: "研究状态" * 400,
    )

    fourth = completions.requests[3]["messages"]
    states = [
        row
        for row in fourth
        if row.get("role") == "user" and row.get("content") != "research"
    ]
    assert states[0]["content"] == STATE_NOTE
    assert states[-1]["content"].startswith("研究状态")


def test_metadata_only_when_one_pass_is_still_over_budget(monkeypatch):
    completions = FakeCompletions(
        [
            _message(
                [_tool_call(f"c{index}", f"https://a.example/{index}") for index in range(4)]
            ),
            _message([_tool_call("c9", "https://a.example/9")]),
            _message(),
        ]
    )

    def execute(_name, arguments):
        index = arguments["url"].rsplit("/", 1)[-1]
        return {
            "ok": True,
            "url": arguments["url"],
            "content": _body("w"),
            "source_id": f"S{index}",
        }

    _run(
        monkeypatch,
        completions,
        execute,
        context_budget=1200,
        context_keep_rounds=1,
    )

    old = _tool_messages(completions.requests[2])[:4]
    assert all('"excerpt"' not in row["content"] for row in old)
    assert all('"content_chars": 5000' in row["content"] for row in old)
    # Dropping the excerpt must not drop the identity the citation binds.
    assert all('"source_id"' in row["content"] for row in old)

def test_compressed_reads_keep_identity_usability_and_completeness(monkeypatch):
    completions = FakeCompletions(
        [
            _message([_tool_call("c1", "https://a.example/1")]),
            _message([_tool_call("c2", "https://a.example/2")]),
            _message(),
        ]
    )

    def execute(_name, arguments):
        return {
            "ok": True,
            "url": arguments["url"],
            "content": _body("q"),
            "kind": "web_page",
            "source_id": "S03",
            "read_id": "R07",
            "read_usable": True,
            "answer_eligible": True,
            "page_count": 4,
            "pages_with_text": 3,
            "content_truncated": True,
        }

    _run(
        monkeypatch,
        completions,
        execute,
        context_budget=6000,
        context_keep_rounds=1,
    )

    compressed = _tool_messages(completions.requests[2])[0]
    payload = json.loads(compressed["content"])

    assert payload["_compressed"] is True
    assert payload["source_id"] == "S03"
    assert payload["read_id"] == "R07"
    assert payload["read_usable"] is True
    assert payload["answer_eligible"] is True
    assert payload["kind"] == "web_page"
    assert payload["page_count"] == 4
    assert payload["pages_with_text"] == 3
    assert payload["content_truncated"] is True
    assert payload["content_chars"] == 5000


def test_compressed_directory_reads_keep_a_bounded_entry_index(monkeypatch):
    completions = FakeCompletions(
        [
            _message([_tool_call("c1", "https://github.com/o/r/tree/main/src")]),
            _message([_tool_call("c2", "https://a.example/2")]),
            _message(),
        ]
    )

    def execute(_name, arguments):
        return {
            "ok": True,
            "url": arguments["url"],
            "kind": "directory",
            "content": _body("d"),
            "entries": [
                {
                    "name": f"file{index}.py",
                    "path": f"src/file{index}.py",
                    "type": "file",
                }
                for index in range(12)
            ],
        }

    _run(
        monkeypatch,
        completions,
        execute,
        context_budget=6000,
        context_keep_rounds=1,
    )

    payload = json.loads(_tool_messages(completions.requests[2])[0]["content"])

    assert payload["entries_total"] == 12
    assert [row["name"] for row in payload["entries"]] == [
        f"file{index}.py" for index in range(5)
    ]
    assert payload["entries"][0]["type"] == "file"


def test_flash_compresses_earlier_results_as_serialized_room_shrinks(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    monkeypatch.setattr("src.context_material.input_room", lambda **_: 3500)
    client = FakeCompletions([
        _message([_tool_call("a", "https://a.example")]),
        _message([_tool_call("b", "https://b.example")]),
        _message(),
    ])
    _run(
        monkeypatch, client, lambda *_: {"ok": True, "content": "证据" * 1000},
        context_budget=60000, context_keep_rounds=1, task_name="autonomous_research",
    )
    earlier, current = _tool_messages(client.requests[-1])
    assert json.loads(earlier["content"])["_compressed"]
    assert json.loads(current["content"])["content"] == "证据" * 1000

def test_flash_trims_large_search_before_summarizing_the_latest_read(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER_PROFILE", "deepseek")
    monkeypatch.setattr("src.context_material.input_room", lambda **_: 12000)
    monkeypatch.setattr("src.llm_spend_guard.remaining_budget_cny", lambda: None)
    search = _tool_call("a", "https://a.example")
    search.function.name = "web_search"
    client = FakeCompletions([
        _message([search]), _message([_tool_call("b", "https://b.example")]), _message(),
    ])
    results = iter([
        {"status": "ok", "results": [{"url": "https://b.example", "snippet": "字" * 3000}]},
        {"ok": True, "content": "actual body" * 200},
    ])
    evidence = _run(monkeypatch, client, lambda *_: next(results), task_name="autonomous_research",
                    context_budget=60000)
    sent, read = [json.loads(row["content"]) for row in _tool_messages(client.requests[-1])]
    assert sent["results"][0]["snippet"] == "字" * 200 + "…"
    assert read["content"] == "actual body" * 200
    assert evidence[0]["result"]["results"][0]["snippet"] == "字" * 3000


def test_autonomous_request_keeps_latest_state_and_strips_search_audit_only(monkeypatch):
    calls = [_tool_call("a", "https://a.example"), _tool_call("b", "https://b.example")]
    for call in calls:
        call.function.name = "web_search"
    client = FakeCompletions([_message([calls[0]]), _message([calls[1]]), _message()])
    result = {
        "status": "ok", "results": [{"title": "doc", "url": "https://a.example"}],
        "ranked_urls": ["https://a.example"], "merge_traces": [{"rank": 1}],
        "provider_errors": ["provider timeout"],
    }
    evidence = _run(
        monkeypatch, client, lambda *_: result, task_name="autonomous_research",
        state_provider=lambda _, n: f"snapshot {n}", context_budget=500000,
    )
    final = client.requests[-1]
    assert [m["content"] for m in final["messages"] if m["role"] == "user"] == ["research", "snapshot 3"]
    assert "snapshot 2" in str(client.requests[1])
    assert [m["tool_call_id"] for m in _tool_messages(final)] == ["a", "b"]
    sent = json.loads(_tool_messages(final)[0]["content"])
    assert sent == {"status": "ok", "results": result["results"], "provider_errors": ["provider timeout"]}
    assert evidence[0]["result"]["merge_traces"] == [{"rank": 1}]


def test_cached_read_is_shown_once_without_losing_the_latest_body_or_raw_trace(monkeypatch):
    url = "https://docs.example"
    client = FakeCompletions([
        _message([_tool_call("a", url)]), _message([_tool_call("b", url)]), _message(),
    ])
    body = "specific condition " * 500
    result = {"ok": True, "url": url, "read_id": "R01", "source_id": "S01", "content": body}
    evidence = _run(monkeypatch, client, lambda *_: result, task_name="autonomous_research")
    earlier, latest = (json.loads(row["content"]) for row in _tool_messages(client.requests[-1]))
    assert "content" not in earlier and earlier["read_id"] == "R01"
    assert latest["content"] == body and "content" in json.loads(_tool_messages(client.requests[1])[0]["content"])
    assert all(call["result"]["content"] == body for call in evidence)

def test_draft_elides_only_visible_text_and_only_on_that_request(monkeypatch):
    from src.llm_context import ResearchDraft

    url = "https://docs.example"
    body = "Check the last condition." * 90
    client = FakeCompletions([
        _message([_tool_call("a", url)]), _message([_tool_call("b", url)]), _message(),
    ])
    replies = iter([
        {"ok": True, "url": url, "read_id": "R01", "content": body},
        {"ok": True, "url": url, "read_id": "R02", "content": body},
    ])

    def context(rows):
        if len(rows) == 1:
            return ResearchDraft(body, {(url, "R01"): body})
        return ResearchDraft(body[:100], {(url, "R01"): body[:100]})

    _run(monkeypatch, client, lambda *_: next(replies), task_name="autonomous_research",
         request_context_provider=context, context_budget=100000)
    draft = json.loads(_tool_messages(client.requests[1])[0]["content"])
    assert draft["content_reference"] == "draft_evidence" and "content" not in draft
    assert all(json.loads(r["content"])["content"] == body for r in _tool_messages(client.requests[-1]))
