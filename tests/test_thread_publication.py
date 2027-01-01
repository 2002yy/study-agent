"""Structured community evidence from the tool loop through publication."""
import json

import pytest

from src.application.chat_research_publication import _tool_read_validation_plan
from src.tools.web_agent import WebToolTrace, research_completion_gap
from tests.test_optional_research import dispatch as dispatch, _text_only, _tool_call

REPO = "https://github.com/example/client"
URL = REPO + "/issues/17"
ARGS = {"repo_url": REPO, "number": 17}
SEARCH = dict(name="web_search", arguments={"query": "client update"},
              result={"results": [{"url": URL, "title": "Update"}]})


def thread():
    return dict(ok=True, url=URL, number=17, repository="example/client",
                comments=[{"body": "Maintainer confirms version 3.5 fixes the crash."}])


@pytest.mark.parametrize(("tool", "path", "field"), [
    ("github_issue", "issues", "comments"), ("github_pr", "pull", "issue_comments"),
    ("github_pr", "pull", "reviews"), ("github_pr", "pull", "inline_comments"),
])
def test_thread_reply_is_citable_but_not_automatic_support(tool, path, field):
    url = f"{REPO}/{path}/17"
    result = thread()
    result[field] = result.pop("comments")
    result.update(url=url, truncated=True)
    calls = [SEARCH, dict(name=tool, arguments=ARGS, result=result)]
    assert research_completion_gap(calls, "The report identifies 3.5.", "stop") is None
    plan = _tool_read_validation_plan(WebToolTrace(calls=tuple(calls)), "client update")
    row, = plan["evidence_rows"]
    assert row["url"] == url and "3.5" in row["grounding_text"]
    assert not row["strength"] and row["relation"] == "read"


@pytest.mark.parametrize("change", [
    dict(number=18), dict(repository="other/client"), dict(url=REPO + "/pull/17"),
    dict(url=URL + "/elsewhere"), dict(cross_task=True), dict(archive_preview=True),
    dict(ok=False), dict(answer_eligible=False), dict(read_usable=False),
    dict(comments=[], inline_comments=[{"body": "wrong tool"}]),
    dict(comments=[], title="Version 3.5", content="not a fetched thread body"),
])
def test_thread_identity_and_body_are_required(change):
    calls = [SEARCH, dict(name="github_issue", arguments=ARGS, result={**thread(), **change})]
    assert research_completion_gap(calls, "claim", "stop")
    assert _tool_read_validation_plan(WebToolTrace(calls=tuple(calls)), "client update") is None


def test_chat_preserves_read_thread_after_archive_preview_without_requiring_another_page(dispatch, monkeypatch):
    gateway = dispatch.service.dependencies.resolve_web_tools.__self__.gateway
    result = thread()
    result.update(body="Client crash reproduction. " * 550, truncated=True)
    monkeypatch.setattr(gateway, "github_issue", lambda *a, **kw: result, raising=False)
    monkeypatch.setattr(gateway, "search", lambda *a, **kw: SEARCH["result"]["results"], raising=False)
    reply = f"故障复现记录见[讨论原帖]({URL})。"
    dispatch.model.responses.extend([
        _tool_call("web_search", json.dumps(SEARCH["arguments"])),
        _tool_call("github_issue", json.dumps(ARGS)),
        _text_only(reply), _text_only(reply),
    ])
    response = dispatch.client.post("/chat", json=dict(
        user_input="查一下客户端崩溃的讨论原帖。", task_intent="research", web_policy="auto",
    ))
    assert response.status_code == 200
    data = response.json()
    assert data["reply"] == reply and dispatch.model.calls == 4
    assert "archive_preview" in str(dispatch.model.requests[2]["messages"])
    assert [row["url"] for row in data["rag"]["research_evidence_refs"]] == [URL]
    assert not dispatch.reads


@pytest.mark.parametrize("available", [False, True])
def test_chat_shows_actual_files_separately_from_pr_description(dispatch, monkeypatch, available):
    gateway = dispatch.service.dependencies.resolve_web_tools.__self__.gateway
    url = REPO + "/pull/17"
    result = dict(ok=True, repository="example/client", number=17, url=url,
                  body="Initial proposal. " * 900, changed_files=1, file_count=int(available),
                  files=[{"patch": "+actual_fix()"}] if available else [],
                  provider_status="partial", truncated=True,
                  pagination={"files": {"stop_reason": "provider_exhausted" if available else "provider_error"}})
    monkeypatch.setattr(gateway, "github_pr", lambda *a, **kw: result, raising=False)
    reply = f"可核对[原始讨论]({url})。"
    dispatch.model.responses.extend([
        _tool_call("github_pr", json.dumps(ARGS)), _text_only(reply), _text_only(reply),
    ])
    response = dispatch.client.post("/chat", json=dict(
        user_input=f"查一下这个修复的讨论 {url}", task_intent="research", web_policy="auto",
    ))
    assert response.status_code == 200
    tools = [m for m in dispatch.model.requests[1]["messages"] if m["role"] == "tool"]
    text = tools[-1]["content"]
    assert "archive_preview" in text
    preview = json.loads(text)
    assert preview["file_count"] == int(available) and preview["changed_files"] == 1
    assert preview["files_stop_reason"] == result["pagination"]["files"]["stop_reason"]
    assert response.json()["reply"] == reply
