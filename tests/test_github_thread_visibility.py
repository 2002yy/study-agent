"""Only the wire response establishes which archived excerpts reached research."""
import json

import pytest

from src.tools.research_structured import StructuredArchive
from src.tools.web_agent import WebToolTrace
from tests.test_optional_research import dispatch as dispatch, _text_only, _tool_call
from tests.test_optional_research import stored_research as stored_research
from tests.test_thread_publication import ARGS, REPO

URL = REPO + "/pull/17"


def pr():
    return dict(ok=True, repository="example/client", number=17, url=URL, merged=True,
                body="Initial proposal: old_hook() " + "old " * 5000,
                changed_files=2, file_count=2, files=[
                    {"filename": "misc.py", "patch": "+pass"},
                    {"filename": "adapter.py", "patch": "+def current_hook()", "patch_truncated": True},
                ], issue_comments=[
                    {"body": "Latest update", "created_at": "2026-12-04"},
                    {"body": "adapter was changed", "created_at": "2026-11-02"},
                    {"body": "other " * 1800 + "specific correction" + " " * 300, "created_at": "2025-02-02"},
                ])


def test_compressed_writer_preserves_patch_and_later_discussion():
    call = dict(name="github_pr", arguments=ARGS, result=pr())
    from src.web.answer_evidence import assemble_answer_evidence

    block = assemble_answer_evidence([call], query="adapter", limit=1800)
    assert len(block) <= 1800
    assert "current_hook" in block and "/files/1/patch" in block
    assert "Latest update" in block and "2026-12-04" in block
    assert "patch_truncated" in block and "merged" in block


def test_preview_can_expand_the_actual_paths_and_never_mutates_the_archive():
    ar = StructuredArchive()
    full = ar.record("github_pr", ARGS, pr())
    preview = ar.preview(full, question="adapter")
    assert "current_hook" in str(preview) and "Latest update" in str(preview)
    assert "patch_truncated" in str(preview) and "adapter.py" in str(preview)
    for item in preview["excerpts"]:
        page = ar.inspect(dict(result_id=preview["archive_id"], path=item["path"], offset=item["offset"]))
        assert page["text"].startswith(item["text"])
    assert ar.hydrate(preview) == full and "excerpts" not in full


@pytest.mark.parametrize("fail", [True, False])
def test_chat_records_only_acknowledged_slices_and_reuses_them_in_writer(dispatch, stored_research, monkeypatch, fail):
    gateway = dispatch.service.dependencies.resolve_web_tools.__self__.gateway
    monkeypatch.setattr(gateway, "github_pr", lambda *a, **kw: pr(), raising=False)
    monkeypatch.setenv("WEB_TOOL_CONTEXT_MAX_CHARS", "5000")
    reply = f"见[讨论]({URL})。"
    dispatch.model.responses.extend([
        _tool_call("github_pr", json.dumps(ARGS)), _text_only(reply), _text_only(reply), _text_only(reply),
    ])
    send = dispatch.model.chat.completions.create

    def respond(**kwargs):
        response = send(**kwargs)
        if dispatch.model.calls == 2:
            data = json.loads([m["content"] for m in kwargs["messages"] if m["role"] == "tool"][-1])
            return _tool_call("research_result", json.dumps(dict(
                result_id=data["archive_id"], path="/issue_comments/2/body", offset=10800, limit=19,
            )))
        if fail and dispatch.model.calls == 3:
            raise RuntimeError("offline provider unavailable")
        return response

    monkeypatch.setattr(dispatch.model.chat.completions, "create", respond)
    response = dispatch.client.post("/chat", json=dict(
        user_input=f"查一下 adapter 的讨论 {URL}", task_intent="research", web_policy="auto",
    ))
    assert response.status_code == 200
    web = response.json()["rag"]["web_tools"]
    delivery = web["structured_delivery"]
    assert len(delivery) == (1 if fail else 2)
    assert delivery[0]["kind"] == "preview" and "/files/1/patch" in str(delivery[0])
    assert "specific correction" not in str(delivery) and "current_hook" not in str(delivery)
    assert "current_hook" in str(dispatch.model.requests[1]["messages"])
    if not fail:
        assert delivery[1]["ranges"] == [{"path": "/issue_comments/2/body", "offset": 10800, "chars": 19}]
        assert "specific correction" in str(dispatch.model.requests[3]["messages"])
        assert "current_hook" in str(dispatch.model.requests[3]["messages"])
        assert [c["name"] for c in web["calls"]] == ["github_pr"]
        assert dispatch.model.calls == 4
        from src.application.research_continuity import selected_answer_trace

        data = response.json()
        run = stored_research.repository.list_by_owner_turn(data["turn_id"])[0]
        restored = selected_answer_trace(run, question=f"查一下 adapter 的讨论 {URL}",
                                          thread_id=data["session_id"], turn_id=data["turn_id"])
        assert list(restored.structured_delivery) == delivery
        assert "specific correction" in restored.context_block()


def test_failed_files_keep_failure_visible_in_compressed_writer():
    result = dict(pr(), files=[], file_count=0, provider_status="partial",
                  head={"commit_sha": "a" * 40}, pagination={"files": {"stop_reason": "provider_error"}})
    call = dict(name="github_pr", arguments=ARGS, result=result)
    from src.web.answer_evidence import assemble_answer_evidence

    block = assemble_answer_evidence([call], query="adapter", limit=1500)
    for marker in ('"file_count": 0', '"patches_with_text": 0', "provider_error", "a" * 40):
        assert marker in block
    assert "/patch" not in block


def test_issue_preview_preserves_dates_and_does_not_assume_list_order():
    ar = StructuredArchive()
    full = ar.record("github_issue", ARGS, dict(
        ok=True, title="Client", body="initial " * 3000, comments=pr()["issue_comments"],
    ))
    preview = ar.preview(full, question="adapter")
    assert "Latest update" in str(preview)
    assert "2026-12-04" in str(preview) and "/comments/0/body" in str(preview)
    assert "patches_with_text" not in preview
    small = ar.record("github_issue", ARGS, dict(ok=True, body="short"))
    assert ar.preview(small) == small


def test_delivery_does_not_copy_search_text_or_claim_a_compressed_page_was_open():
    from src.web.delivered_passages import delivered_views

    ar = StructuredArchive()
    full = ar.record("github_pr", ARGS, pr())
    search = ar.inspect(dict(result_id=full["archive_id"], query="specific correction"))

    def tool(data):
        return {"role": "tool", "tool_call_id": "id", "content": json.dumps(data)}

    wire = [tool(full), {"role": "assistant"}, tool(search)]
    event, = delivered_views(wire, 2, {"id"})
    assert "specific correction" not in str(event)
    assert event["ranges"][0]["path"] == "/issue_comments/2/body"
    assert event["ranges"][0]["offset"] == 10620
    assert delivered_views(wire, 2, {"missing"}) == []
    event, = delivered_views([tool(dict(search, _compressed=True))], 3, {"id"})
    assert event["kind"] == "compressed" and not event["ranges"]
    private = dict(search, type="string", path="/arbitrary-secret", offset=0, text="never log me")
    event, = delivered_views([tool(private)], 4, {"id"})
    assert not event["ranges"] and "secret" not in str(event)


def test_delivery_has_no_evidence_authority_or_cross_archive_effect(monkeypatch):
    monkeypatch.setenv("WEB_TOOL_CONTEXT_MAX_CHARS", "5000")
    ar = StructuredArchive()
    full = ar.record("github_pr", ARGS, pr())
    call = dict(name="github_pr", arguments=ARGS, result=full)
    event = {"archive_id": "G" + "0" * 20, "kind": "recall",
             "ranges": [{"path": "/issue_comments/2/body", "offset": 10800, "chars": 19}]}
    trace = WebToolTrace(calls=(call,), evidence_calls=(call,), query="adapter", structured_delivery=(event,))
    assert "specific correction" not in trace.context_block()
    event["archive_id"] = full["archive_id"]
    assert "specific correction" in trace.context_block()
    assert WebToolTrace(calls=(call,), evidence_calls=(), structured_delivery=(event,)).context_block() == ""


@pytest.mark.parametrize("missing", [True, False])
def test_small_writer_share_keeps_changed_lines_or_read_failure(missing):
    from src.web.github_thread_excerpts import thread_view

    result = dict(pr(), file_count=int(not missing), changed_files=1, truncated=True,
                  head={"commit_sha": "a" * 40}, base={"commit_sha": "b" * 40},
                  pagination={"files": {"stop_reason": "provider_error" if missing else "provider_exhausted"}},
                  files=[] if missing else [dict(filename="src/adapter.py", patch_truncated=False,
                          patch="@@ adapter\n" + "   unchanged\n" * 50 + "+def active_hook():\n+    pass\n")])
    view = thread_view(result, ("adapter",), 406)
    assert len(json.dumps(view, ensure_ascii=False)) <= 406
    assert view["file_count"] == int(not missing)
    if missing:
        assert view["patches_with_text"] == 0 and "provider_error" in str(view)
    else:
        assert "+def active_hook()" in view["excerpts"][0]["text"]


def _range(path, offset, chars):
    return {"path": path, "offset": offset, "chars": chars}


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("budget", [406, 1184])
def test_short_patch_scattered_recalls_keep_version_and_hook(budget, reverse):
    from src.web.github_thread_excerpts import thread_view

    patch = "@@ -6,3 +6,8 @@\n" + " context\n" * 15 + "+ version 3.2.1\n" + "+ comment\n" * 8
    patch += "+ def changed_connection_with_context():\n+     return old()"
    result = dict(merged=True, changed_files=1, file_count=1, truncated=True,
                  pagination={"files": {"stop_reason": "provider_exhausted"}},
                  files=[dict(filename="transport/protocol/connection.py", patch=patch, patch_truncated=False)])
    path = "/files/0/patch"
    terms = ["3.2.1", "changed_connection_with_context"]
    recalled = [_range(path, patch.index(term), len(term)) for term in terms]
    view = thread_view(result, (), budget, recalled[::-1] if reverse else recalled)
    assert len(json.dumps(view, ensure_ascii=False)) <= budget
    shown = [row["text"] for row in view["excerpts"]]
    assert all(any(term in part for part in shown) for term in terms)
    if budget > 1000:
        assert shown == [patch]


def test_reopening_one_line_does_not_shrink_an_available_patch():
    from src.web.github_thread_excerpts import thread_view

    result = pr()
    page = thread_view(result, ("adapter",), 1800, [_range("/files/1/patch", 1, 3)])
    assert "current_hook" in str(page) and "Latest update" in str(page)


def test_distant_matches_same_comment_and_overlaps_remain_verbatim():
    from src.web.delivered_passages import delivered_views
    from src.web.github_thread_excerpts import thread_view

    text = "before fix " + " filler" * 200 + "after fix" + " later" * 150
    archive = StructuredArchive()
    data = archive.record("github_issue", ARGS, dict(ok=True, comments=[dict(body=text)]))
    found = archive.inspect({"result_id": data["archive_id"], "query": "fix"})
    wire = [{"role": "tool", "tool_call_id": "q", "content": json.dumps(found)}]
    delivery, = delivered_views(wire, 2, {"q"})
    spans = delivery["ranges"] * 2 + [_range("/comments/0/body", 5, 30)]
    view = thread_view(data, (), 1800, spans)
    items = view["excerpts"]
    assert len(items) == 2
    for item, span in zip(items, delivery["ranges"], strict=True):
        start = span["offset"]
        assert item["offset"] == start
        assert item["text"] == text[start:start + span["chars"]]


def test_adjacent_and_overlapping_recalls_leave_distinct_source_paths_intact():
    from src.web.github_thread_excerpts import thread_view

    result = dict(comments=[{"body": "0123456789" * 200}, {"body": "abcdefghij" * 200}])
    spans = [_range("/comments/0/body", i, n) for i, n in [(100, 20), (80, 25), (120, 8), (100, 20)]]
    spans.append(_range("/comments/1/body", 100, 20))
    items = thread_view(result, (), 1500, spans)["excerpts"]
    assert [(row["offset"], row["text"]) for row in items] == [
        (80, result["comments"][0]["body"][80:128]), (100, "abcdefghij" * 2),
    ]


def test_chat_passes_both_parts_of_one_long_thread_to_writer(dispatch, monkeypatch):
    result = pr()
    path = "/issue_comments/2/body"
    first, second = "prior claim", "later correction"
    body = "a" * 3050 + first + "b" * 3060 + second + "c" * 4500
    result["issue_comments"][2]["body"] = body
    gateway = dispatch.service.dependencies.resolve_web_tools.__self__.gateway
    monkeypatch.setattr(gateway, "github_pr", lambda *a, **kw: result, raising=False)
    monkeypatch.setenv("WEB_TOOL_CONTEXT_MAX_CHARS", "5000")
    reply = f"见[讨论]({URL})。"
    dispatch.model.responses.extend([_tool_call("github_pr", json.dumps(ARGS))] + [_text_only(reply)] * 4)
    send = dispatch.model.chat.completions.create
    archive_id = ""

    def respond(**kwargs):
        nonlocal archive_id
        response = send(**kwargs)
        if dispatch.model.calls == 2:
            data = json.loads([m["content"] for m in kwargs["messages"] if m["role"] == "tool"][-1])
            archive_id = data["archive_id"]
        if dispatch.model.calls in (2, 3):
            term = first if dispatch.model.calls == 2 else second
            return _tool_call("research_result", json.dumps(dict(
                result_id=archive_id, path=path, offset=body.index(term), limit=len(term),
            )))
        return response

    monkeypatch.setattr(dispatch.model.chat.completions, "create", respond)
    response = dispatch.client.post("/chat", json=dict(
        user_input=f"查一下 adapter 的讨论 {URL}", task_intent="research", web_policy="auto",
    ))
    assert response.status_code == 200 and dispatch.model.calls == 5
    web = response.json()["rag"]["web_tools"]
    assert [e["kind"] for e in web["structured_delivery"]] == ["preview", "recall", "recall"]
    assert [c["name"] for c in web["calls"]] == ["github_pr"]
    writer = str(dispatch.model.requests[-1]["messages"])
    assert first in writer and second in writer and "current_hook" in writer


def test_patch_context_precedes_extra_automatic_comment_excerpts():
    from src.web.github_thread_excerpts import thread_view

    patch = "@@\n+version 2.7\n" + "+ other code\n" * 27 + "+def resolve()"
    result = dict(files=[{"filename": "src/lib.py", "patch": patch}],
                  issue_comments=[{"body": "filler " * 120, "created_at": "2025-01-01"},
                                  {"body": "more text " * 200, "created_at": "2025-01-02"}])
    view = thread_view(result, ("filler",), 820, [_range("/files/0/patch", patch.index("resolve"), 7)])
    assert view["excerpts"][0]["text"] == patch
    assert len(json.dumps(view, ensure_ascii=False)) <= 820


@pytest.mark.parametrize("starts", [(0, 350), (350, 0), (400, 0, 200)])
def test_overlapping_large_windows_keep_the_latest_location_without_duplicate_text(starts):
    from src.web.github_thread_excerpts import thread_view

    text = "abc" * 800
    view = thread_view(dict(body=text), (), 1800, [_range("/body", offset, 2000) for offset in starts])
    parts = view["excerpts"]
    assert parts[0]["offset"] == starts[0] and len(parts[0]["text"]) == 640
    covered = [i for part in parts for i in range(part["offset"], part["offset"] + len(part["text"]))]
    assert len(covered) == len(set(covered)) == 640 + max(starts)


def test_recalled_spans_on_two_different_patches_have_priority_over_expansion():
    from src.web.github_thread_excerpts import thread_view

    files = [{"filename": str(i), "patch": "abc " * 110 + suffix}
             for i, suffix in enumerate(("original()", "replacement()"))]
    view = thread_view(dict(files=files), (), 690, [_range(f"/files/{i}/patch", 440, 20) for i in (1, 0)])
    assert [row["text"] for row in view["excerpts"]] == [files[1]["patch"], "original()"]
    assert len(json.dumps(view, ensure_ascii=False)) <= 690


def test_exact_fit_projection_survives_the_writer_separator(monkeypatch):
    from src.web import answer_evidence

    def exact_fit(result, terms, budget, recalled):
        view = {"excerpts": [{"path": "/body", "offset": 0, "text": ""}]}
        view["excerpts"][0]["text"] = result["body"][:budget - len(json.dumps(view))]
        assert len(json.dumps(view)) == budget
        return view

    monkeypatch.setattr(answer_evidence, "thread_view", exact_fit)
    call = dict(name="github_pr", arguments=ARGS, result=pr())
    block = answer_evidence.assemble_answer_evidence([call], query="adapter", limit=1200)
    assert len(block) <= 1200 and '"/body"' in block


def test_tight_share_keeps_recent_lookup_inside_older_long_read():
    from src.web.github_thread_excerpts import thread_view

    body = "a" * 500 + "critical" + "z" * 900
    view = thread_view({"body": body}, (), 280, [_range("/body", 500, 8), _range("/body", 0, 640)])
    item, = view["excerpts"]
    assert "critical" in item["text"]
    assert body.startswith(item["text"], item["offset"])


def test_review_submission_time_wins_over_an_earlier_comment():
    from src.web.github_thread_excerpts import thread_view

    result = dict(
        reviews=[dict(body="Outdated", submitted_at="2026-12-01T00:00:00Z"),
                 dict(body="Correction", submitted_at="2026-12-03T00:00:00Z")],
        issue_comments=[dict(body="Question", created_at="2026-12-02T00:00:00Z")],
    )
    latest = thread_view(result, (), 440)["excerpts"][0]
    assert latest["text"] == "Correction"
    assert latest["submitted_at"] == result["reviews"][1]["submitted_at"]


def test_patch_additions_rank_by_question_overlap_before_length():
    from src.web.github_thread_excerpts import thread_view

    patch = "+target_hook()\n" + " context\n" * 130 + "+configure verbose unrelated logging format"
    result = {"files": [{"filename": "test.py", "patch": patch}]}
    excerpt = thread_view(result, ("target",), 340)["excerpts"][0]
    assert "+target_hook()" in excerpt["text"]
    assert patch.startswith(excerpt["text"], excerpt["offset"])


@pytest.mark.parametrize("padding", ["normal line\n", '\n"\\'])
def test_json_escape_cost_does_not_evict_newest_recall(padding):
    from src.web.github_thread_excerpts import thread_view

    body = (padding * 630)[:630] + "critical" + "z" * 900
    view = thread_view({"body": body}, (), 280, [_range("/body", 630, 8), _range("/body", 0, 640)])
    item, = view["excerpts"]
    assert "critical" in item["text"]
    assert body.startswith(item["text"], item["offset"])
    assert len(json.dumps(view, ensure_ascii=False)) <= 280
