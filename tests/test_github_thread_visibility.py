"""Only the wire response establishes which archived excerpts reached research."""
import json

import pytest

from src.tools.research_structured import StructuredArchive
from src.tools.web_agent import WebToolTrace
from tests.test_optional_research import dispatch as dispatch, _text_only, _tool_call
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
def test_chat_records_only_acknowledged_slices_and_reuses_them_in_writer(dispatch, monkeypatch, fail):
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
    from src.web.github_thread_excerpts import delivered_views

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
