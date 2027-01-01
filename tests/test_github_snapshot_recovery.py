"""Recovery from partial GitHub reads without mixing commits or repeating good blobs."""
from __future__ import annotations

from collections import Counter
import json
from types import SimpleNamespace

import pytest

from src.application.github_snapshot_service import GitHubSnapshotService
from src.infrastructure.sqlite.database import RuntimeDatabase
from src.repositories.github_snapshot_repository import GitHubSnapshotRepository
from src.repositories.rag_repository import RagRepository
from src.web import github_snapshot as gh
from src.web.persistent_tool_gateway import PersistentGeneralWebGateway
from tests.test_optional_research import dispatch as dispatch, _text_only, _tool_call

REPO = "https://github.com/openai/example"
COMMIT = "a" * 40
TREE = "b" * 40
FILES = {"adapter.py": "1" * 40, "client.py": "2" * 40, "worker.py": "3" * 40}


@pytest.fixture
def repo(tmp_path, monkeypatch):
    state = SimpleNamespace(fail={"adapter.py"}, reads=Counter(), refs=[], trees=[], tree=TREE,
                            commit=COMMIT, broken_tree=False, invalid=False)
    monkeypatch.setenv("GITHUB_SNAPSHOT_CACHE_TTL_SECONDS", "1800")
    monkeypatch.setenv("GITHUB_SNAPSHOT_MAX_FILES", "3")

    def resolve(url, ref):
        state.refs.append(ref)
        return dict(ok=True, commit_sha=state.commit, tree_sha=TREE, requested_ref=ref or "main")

    def request(url, **kwargs):
        if url.endswith("/repos/openai/example"):
            return {"default_branch": "main"}
        if "/git/trees/" in url:
            state.trees.append(url.split("/git/trees/")[1].split("?")[0])
            if state.broken_tree:
                raise TimeoutError("tree")
            return {"sha": state.tree, "tree": [
                dict(type="blob", path=path, size=100, sha=sha) for path, sha in FILES.items()
            ]}
        name = next(name for name, sha in FILES.items() if url.endswith("/git/blobs/" + sha))
        state.reads[name] += 1
        if name in state.fail:
            if state.invalid:
                return {"content": ""}
            raise TimeoutError("offline")
        return {"sha": FILES[name], "content": "def " + name[:-3] + "_fix(): pass\n# client adapter\n"}

    monkeypatch.setattr(gh, "_request_json", request)
    db = RuntimeDatabase(tmp_path / "runtime.db")

    def restart():
        return GitHubSnapshotService(GitHubSnapshotRepository(RagRepository(db)),
                                     gh.GitHubRepositorySnapshotter(SimpleNamespace(resolve_ref=resolve)))

    state.restart = restart
    state.service = restart()
    return state


def test_restart_recovers_only_missing_at_pinned_commit_and_keeps_previous_version(repo):
    old = repo.service.snapshot(REPO, query="adapter")
    assert old["file_count"] == 2 and old["read_failures"][0]["path"] == "adapter.py"
    repo.fail.clear()
    repo.commit = "c" * 40
    service = repo.restart()
    new = service.snapshot(REPO, query="adapter")
    assert new["file_count"] == 3 and not new["read_failures"] and not new["cache_hit"]
    assert new["commit_sha"] == COMMIT and new["tree_sha"] == TREE
    assert all(COMMIT in f["url"] for f in new["files"])
    assert new["snapshot_run_id"] != old["snapshot_run_id"]
    assert service.get(old["snapshot_run_id"])["result"] == old
    again = repo.restart().snapshot(REPO, query="adapter")
    assert again["snapshot_run_id"] == new["snapshot_run_id"] and again["cache_hit"]
    assert repo.reads == Counter({"adapter.py": 2, "client.py": 1, "worker.py": 1})
    assert repo.refs == [""] and set(repo.trees) == {TREE}


def test_followup_cannot_hide_missing_source_behind_a_keyword_match(repo):
    first = repo.service.snapshot(REPO, query="client")
    repo.fail.clear()
    more = repo.service.snapshot(REPO, query="adapter")
    assert "adapter.py" in {f["path"] for f in more["files"]}
    assert more["commit_sha"] == first["commit_sha"]
    assert repo.service.snapshot(REPO, query="client")["file_count"] == 3
    assert repo.reads["client.py"] == 1 and repo.reads["adapter.py"] == 2


@pytest.mark.parametrize("failure", ["blob", "tree", "wrong_tree"])
def test_unsuccessful_repair_preserves_known_files_without_new_completed_snapshot(repo, failure):
    old = repo.service.snapshot(REPO, query="adapter")
    if failure == "tree":
        repo.broken_tree = True
    elif failure == "wrong_tree":
        repo.tree = "c" * 40
        repo.fail.clear()
    current = repo.service.snapshot(REPO, query="adapter")
    assert current["files"] == old["files"] and current["read_failures"]
    assert current["snapshot_run_id"] == old["snapshot_run_id"]
    assert repo.reads["adapter.py"] == (2 if failure == "blob" else 1)
    assert repo.reads["client.py"] == 1
    assert len(repo.service.repository.list()) == 1


def test_recovery_respects_rank_and_file_limit_when_already_full(repo, monkeypatch):
    monkeypatch.setenv("GITHUB_SNAPSHOT_MAX_FILES", "2")
    first = repo.service.snapshot(REPO, query="adapter")
    repo.fail.clear()
    new = repo.service.snapshot(REPO, query="adapter")
    assert first["file_count"] == new["file_count"] == 2
    assert [f["path"] for f in new["files"]] == ["adapter.py", "client.py"]
    assert new["used_chars"] == sum(len(f["content"]) for f in new["files"])


def test_empty_file_is_not_repeated_as_a_transient_failure(repo):
    repo.invalid = True
    repo.service.snapshot(REPO, query="adapter")
    again = repo.service.snapshot(REPO, query="adapter")
    assert again["cache_hit"] and repo.reads["adapter.py"] == len(repo.trees) == 1


@pytest.mark.parametrize("query", ["client", "adapter"])
def test_default_ref_cannot_use_an_explicit_unrelated_branch(repo, query):
    repo.service.snapshot(REPO, ref="legacy", query="client")
    repo.fail.clear()
    repo.commit = "c" * 40
    new = repo.service.snapshot(REPO, query=query)
    assert new["commit_sha"] == repo.commit and repo.refs == ["legacy", ""]


def test_chat_search_shows_gap_then_new_pinned_source_on_model_reread(repo, dispatch, monkeypatch):
    agent = dispatch.service.dependencies.resolve_web_tools.__self__
    gateway = PersistentGeneralWebGateway(repo.service)
    monkeypatch.setattr(agent, "gateway", gateway)
    original = gateway.github_search

    def lookup(*args, **kwargs):
        result = original(*args, **kwargs)
        repo.fail.clear()
        return result

    monkeypatch.setattr(gateway, "github_search", lookup)
    args = json.dumps({"repo_url": REPO, "query": "adapter"})
    dispatch.model.responses.extend([
        _tool_call("github_search", args), _tool_call("github_search", args),
        _text_only("已查阅实现。"), _text_only("已查阅实现。"),
    ])
    response = dispatch.client.post("/chat", json=dict(
        user_input=f"查一下 {REPO} 的 adapter 实现", task_intent="research", web_policy="auto",
    ))
    assert response.status_code == 200
    first, second = [json.loads([m for m in request["messages"] if m["role"] == "tool"][-1]["content"])
                     for request in dispatch.model.requests[1:3]]
    assert first["read_failure_count"] == 1 and first["unread_paths"] == ["adapter.py"]
    assert second["read_failure_count"] == 0 and second["commit_sha"] == first["commit_sha"] == COMMIT
    assert any(row["path"] == "adapter.py" for row in second["results"])
    assert repo.reads["adapter.py"] == 2 and repo.reads["worker.py"] == 1


def test_large_results_keep_missing_file_visibility():
    from src.tools.research_structured import StructuredArchive

    archive = StructuredArchive()
    full = archive.record("github_search", {}, dict(
        ok=True, results=[{"excerpt": "data" * 5000}], read_failure_count=1,
        unread_paths=["adapter.py"], commit_sha=COMMIT,
    ))
    preview = archive.preview(full)
    assert preview["archive_preview"] and preview["read_failure_count"] == 1
    assert preview["unread_paths"] == ["adapter.py"] and archive.hydrate(preview) == full


def test_followup_matching_only_missing_path_never_falls_through_to_another_branch(repo):
    repo.fail = {"worker.py"}
    repo.service.snapshot(REPO, query="client")
    repo.commit = "d" * 40
    retry = repo.service.snapshot(REPO, query="worker")
    assert retry["commit_sha"] == COMMIT and repo.refs == [""]
    assert retry["read_failures"][0]["path"] == "worker.py"


def test_partial_progress_does_not_refetch_previously_repaired_files(repo):
    repo.fail.add("worker.py")
    original = repo.service.snapshot(REPO, query="adapter")
    repo.fail.remove("adapter.py")
    second = repo.service.snapshot(REPO, query="adapter")
    assert second["file_count"] == 2 and second["read_failures"][0]["path"] == "worker.py"
    repo.fail.clear()
    final = repo.service.snapshot(REPO, query="adapter")
    assert final["file_count"] == 3 and not final["read_failures"]
    assert repo.reads == Counter({"adapter.py": 2, "worker.py": 3, "client.py": 1})
    assert repo.service.get(original["snapshot_run_id"])["result"] == original


def test_explicit_refresh_is_allowed_to_resolve_a_new_commit(repo):
    repo.service.snapshot(REPO, query="client")
    repo.commit = "d" * 40
    repo.fail.clear()
    fresh = repo.service.snapshot(REPO, query="client", force_refresh=True)
    assert fresh["commit_sha"] == repo.commit and fresh["cache_mode"] == "fresh"
    assert repo.reads == Counter({key: 2 for key in FILES})


def test_wrong_blob_cannot_replace_a_missing_source(repo, monkeypatch):
    first = repo.service.snapshot(REPO, query="client")
    request = gh._request_json

    def mismatch(url, **kwargs):
        if url.endswith(FILES["adapter.py"]):
            return {"sha": FILES["worker.py"], "content": "wrong"}
        return request(url, **kwargs)

    monkeypatch.setattr(gh, "_request_json", mismatch)
    after = repo.service.snapshot(REPO, query="client")
    assert after["snapshot_run_id"] == first["snapshot_run_id"]
    assert after["files"] == first["files"] and after["read_failures"]


def test_unrelated_cached_file_followup_needs_no_remote_request(repo):
    repo.service.snapshot(REPO, query="client")
    followup = repo.service.snapshot(REPO, query="worker")
    assert [f["path"] for f in followup["files"]] == ["worker.py"]
    assert repo.reads == Counter({key: 1 for key in FILES}) and len(repo.trees) == 1


def test_pinned_gap_is_not_overwritten_by_remote_default_branch(repo, monkeypatch):
    repo.fail = {"worker.py"}
    repo.service.snapshot(REPO, query="client")
    repo.commit = "d" * 40
    gateway = PersistentGeneralWebGateway(repo.service)
    monkeypatch.setattr(gateway.github_reader, "search_repository", lambda *a, **kw: pytest.fail("branch moved"))
    result = gateway.github_search(REPO, "worker")
    assert result["cache_mode"] == "partial" and result["commit_sha"] == COMMIT
    assert result["unread_paths"] == ["worker.py"] and not result["results"]


def test_new_followup_limit_does_not_inflate_old_excerpt(repo, monkeypatch):
    monkeypatch.setenv("GITHUB_SNAPSHOT_MAX_FILE_CHARS", "1000")
    request = gh._request_json

    def large_file(url, **kwargs):
        response = request(url, **kwargs)
        if "/git/blobs/" in url:
            response["content"] = "a" * 4000
        return response

    monkeypatch.setattr(gh, "_request_json", large_file)
    old = repo.service.snapshot(REPO, query="adapter")
    repo.fail.clear()
    monkeypatch.setenv("GITHUB_SNAPSHOT_MAX_FILE_CHARS", "4000")
    monkeypatch.setenv("GITHUB_SNAPSHOT_MAX_TOTAL_CHARS", "5500")
    new = repo.service.snapshot(REPO, query="adapter")
    assert old["files"][0]["truncated"] and new["files"][1]["truncated"]
    assert new["files"][1]["content"] == old["files"][0]["content"]
    assert new["used_chars"] == 5500 and len(new["files"][-1]["content"]) == 500


def test_large_snapshot_preview_identifies_missing_files_without_exposing_error_text():
    from src.tools.research_structured import StructuredArchive

    archive = StructuredArchive()
    full = archive.record("github_snapshot", {}, dict(
        ok=True, files=[{"content": "data" * 5000}], commit_sha=COMMIT,
        read_failures=[{"path": f"src/{n}.py", "error": "internal failure details"} for n in range(10)],
    ))
    preview = archive.preview(full)
    assert preview["read_failure_count"] == 10
    assert preview["unread_paths"] == [f"src/{n}.py" for n in range(8)]
    assert "internal failure details" not in json.dumps(preview)
    assert archive.hydrate(preview) == full


def test_rate_limit_during_repair_keeps_old_files_and_unattempted_failures(repo, monkeypatch):
    from urllib.error import HTTPError

    monkeypatch.setenv("WEB_TOOL_MAX_PARALLEL_PER_HOST", "2")
    repo.fail = {"adapter.py", "client.py"}
    first = repo.service.snapshot(REPO, query="adapter")
    assert first["files"][0]["path"] == "worker.py"
    repo.fail.clear()
    request = gh._request_json

    def limited(url, **kwargs):
        if url.endswith(FILES["client.py"]):
            raise HTTPError(url, 429, "limited", {}, None)
        return request(url, **kwargs)

    monkeypatch.setattr(gh, "_request_json", limited)
    current = repo.service.snapshot(REPO, query="adapter")
    assert {f["path"] for f in current["files"]} == {"adapter.py", "worker.py"}
    assert repo.reads["worker.py"] == 1 and current["read_failures"][0]["path"] == "client.py"


def test_invalid_tree_on_retry_cannot_discard_the_cached_result(repo, monkeypatch):
    first = repo.service.snapshot(REPO, query="adapter")
    monkeypatch.setattr(gh, "_request_json", lambda *a, **kw: {"sha": TREE, "tree": {"invalid": True}})
    current = repo.service.snapshot(REPO, query="adapter")
    assert current["snapshot_run_id"] == first["snapshot_run_id"] and current["files"] == first["files"]
