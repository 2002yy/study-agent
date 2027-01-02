from __future__ import annotations

import base64

import src.web.github_snapshot as github_snapshot
from src.tools.web_agent import WebToolAgent
from src.web.github_snapshot import GitHubRepositorySnapshotter, GitHubSnapshotBudget
from src.web.tool_gateway import GeneralWebGateway


COMMIT_SHA = "a" * 40
TREE_SHA = "tree-sha"


class FakeHistory:
    def resolve_ref(self, _repo_url: str, ref: str = ""):
        return {
            "ok": True,
            "status": "resolved",
            "repository": "openai/example",
            "requested_ref": ref or "main",
            "resolved_type": "branch" if ref else "default_branch",
            "resolved_name": ref or "main",
            "commit_sha": COMMIT_SHA,
            "tree_sha": TREE_SHA,
        }


def test_snapshot_ranks_related_source_and_excludes_generated_content(monkeypatch):
    blobs = {
        "sha-reader": "class GitHubSourceReader:\n    pass\n",
        "sha-service": "def lookup():\n    return 'ok'\n",
        "sha-readme": "# Example repository\n",
    }

    def fake_request_json(url: str, **_kwargs):
        if url.endswith("/repos/openai/example"):
            return {
                "default_branch": "main",
                "description": "Example",
                "language": "Python",
            }
        if "/git/trees/" in url:
            assert TREE_SHA in url
            return {
                "sha": TREE_SHA,
                "truncated": False,
                "tree": [
                    {
                        "path": "src/web/github_reader.py",
                        "type": "blob",
                        "size": 1200,
                        "sha": "sha-reader",
                    },
                    {
                        "path": "src/application/service.py",
                        "type": "blob",
                        "size": 900,
                        "sha": "sha-service",
                    },
                    {
                        "path": "README.md",
                        "type": "blob",
                        "size": 200,
                        "sha": "sha-readme",
                    },
                    {
                        "path": "node_modules/pkg/index.js",
                        "type": "blob",
                        "size": 100,
                        "sha": "sha-vendor",
                    },
                    {
                        "path": "package-lock.json",
                        "type": "blob",
                        "size": 100,
                        "sha": "sha-lock",
                    },
                    {
                        "path": "assets/logo.png",
                        "type": "blob",
                        "size": 100,
                        "sha": "sha-image",
                    },
                ],
            }
        for sha, text in blobs.items():
            if url.endswith(f"/git/blobs/{sha}"):
                return {
                    "sha": sha,
                    "encoding": "base64",
                    "content": base64.b64encode(text.encode()).decode(),
                }
        raise AssertionError(f"unexpected URL: {url}")

    monkeypatch.setattr(github_snapshot, "_request_json", fake_request_json)

    result = GitHubRepositorySnapshotter(history_service=FakeHistory()).snapshot(  # type: ignore[arg-type]
        "https://github.com/openai/example",
        query="github reader",
        budget=GitHubSnapshotBudget(
            max_files=2,
            max_file_chars=1000,
            max_total_chars=2000,
            max_tree_entries=100,
        ),
    )

    assert result["ok"] is True
    assert result["repository"] == "openai/example"
    assert result["requested_ref"] == "main"
    assert result["commit_sha"] == COMMIT_SHA
    assert result["tree_sha"] == TREE_SHA
    assert result["file_count"] == 2
    paths = [item["path"] for item in result["files"]]
    assert paths[0] == "src/web/github_reader.py"
    assert "node_modules/pkg/index.js" not in paths
    assert "package-lock.json" not in paths
    assert "assets/logo.png" not in paths
    assert "GitHubSourceReader" in result["files"][0]["content"]
    assert f"/blob/{COMMIT_SHA}/" in result["files"][0]["url"]


def test_snapshot_enforces_total_character_budget(monkeypatch):
    def fake_request_json(url: str, **_kwargs):
        if url.endswith("/repos/openai/example"):
            return {"default_branch": "main"}
        if "/git/trees/" in url:
            return {
                "sha": TREE_SHA,
                "truncated": False,
                "tree": [
                    {
                        "path": "src/a.py",
                        "type": "blob",
                        "size": 100,
                        "sha": "sha-a",
                    },
                    {
                        "path": "src/b.py",
                        "type": "blob",
                        "size": 100,
                        "sha": "sha-b",
                    },
                ],
            }
        if "/git/blobs/" in url:
            return {
                "encoding": "base64",
                "content": base64.b64encode(("x" * 120).encode()).decode(),
            }
        raise AssertionError(f"unexpected URL: {url}")

    monkeypatch.setattr(github_snapshot, "_request_json", fake_request_json)

    result = GitHubRepositorySnapshotter(history_service=FakeHistory()).snapshot(  # type: ignore[arg-type]
        "https://github.com/openai/example",
        budget=GitHubSnapshotBudget(
            max_files=10,
            max_file_chars=100,
            max_total_chars=150,
            max_tree_entries=100,
        ),
    )

    assert result["used_chars"] == 150
    assert result["file_count"] == 2
    assert len(result["files"][0]["content"]) == 100
    assert len(result["files"][1]["content"]) == 50
    assert result["files"][1]["truncated"] is True


def test_general_gateway_and_agent_dispatch_github_snapshot():
    class FakeSnapshotter:
        def snapshot(self, repo_url: str, *, query: str, ref: str = ""):
            return {
                "ok": True,
                "repository": repo_url,
                "query": query,
                "ref": ref,
                "files": [{"path": "src/app.py"}],
            }

    gateway = GeneralWebGateway(
        github_snapshotter=FakeSnapshotter(),  # type: ignore[arg-type]
    )
    direct = gateway.github_snapshot(
        "https://github.com/openai/example",
        query="routing",
        ref="main",
    )
    agent = WebToolAgent(gateway=gateway)
    via_tool = agent._execute(
        "github_snapshot",
        {
            "repo_url": "https://github.com/openai/example",
            "query": "routing",
            "ref": "main",
        },
    )

    assert direct["files"][0]["path"] == "src/app.py"
    assert via_tool["query"] == "routing"
    assert via_tool["ref"] == "main"


def test_github_search_falls_back_to_snapshot_when_primary_search_fails():
    class FailingReader:
        def search_repository(self, repo_url: str, query: str, *, max_results: int):
            return {
                "ok": False,
                "repository": "openai/example",
                "query": query,
                "error": "github_http_403",
                "results": [],
            }

    class Snapshotter:
        def snapshot(self, repo_url: str, *, query: str, ref: str = ""):
            return {
                "ok": True,
                "repository": "openai/example",
                "default_branch": "main",
                "tree_truncated": False,
                "files": [
                    {
                        "path": "src/router.py",
                        "sha": "sha-router",
                        "url": "https://github.com/openai/example/blob/main/src/router.py",
                        "score": 80,
                    }
                ],
            }

    gateway = GeneralWebGateway(
        github_reader=FailingReader(),  # type: ignore[arg-type]
        github_snapshotter=Snapshotter(),  # type: ignore[arg-type]
    )

    result = gateway.github_search(
        "https://github.com/openai/example",
        "router",
        max_results=5,
    )

    assert result["ok"] is True
    assert result["mode"] == "snapshot_fallback"
    assert result["results"][0]["path"] == "src/router.py"
    assert "github_http_403" in result["warning"]


def test_github_snapshot_and_reader_use_same_query_tokens():
    from src.application.github_snapshot_service import _tokens as followup_tokens
    from src.web.github_reader import _query_tokens

    for tokenize in (_query_tokens, github_snapshot._tokens, followup_tokens):
        assert tokenize("API api src/main.py C++ 中文 中文 v1.2") == (
            "api", "src", "main.py", "c", "中文", "v1.2",
        )
        assert tokenize("  ") == ()


def test_ranked_blob_requests_overlap_without_reading_past_character_budget(monkeypatch):
    from threading import Event

    monkeypatch.setenv("WEB_TOOL_MAX_PARALLEL_PER_HOST", "3")
    monkeypatch.setenv("WEB_AUTONOMOUS_MAX_PARALLEL_READS", "3")
    started_second = Event()
    requested = []

    def fetch(url, **kwargs):
        key = url.rsplit("/", 1)[1]
        requested.append(key)
        if key == "a":
            assert started_second.wait(timeout=2), "serialized blob requests"
        if key == "b":
            started_second.set()
        return {"content": key * 80}

    monkeypatch.setattr(github_snapshot, "_request_json", fetch)
    target = github_snapshot.parse_github_url("https://github.com/openai/example")
    candidates = [github_snapshot.SnapshotCandidate(k + ".py", k, 80, 1) for k in "abc"]
    files, used, failures = GitHubRepositorySnapshotter()._read_candidates(
        target, candidates, ref=COMMIT_SHA,
        budget=GitHubSnapshotBudget(max_files=3, max_file_chars=80, max_total_chars=81),
    )
    assert not failures and sorted(requested) == ["a", "b"]
    assert [f["content"] for f in files] == ["a" * 80, "b"]
    assert files[1]["truncated"] and used == 81


def test_blob_failure_only_fills_remaining_file_slot(monkeypatch):
    requested = []

    def fetch(url, **kwargs):
        key = url.rsplit("/", 1)[1]
        requested.append(key)
        if key == "a":
            raise TimeoutError("first")
        return {"content": key}

    monkeypatch.setattr(github_snapshot, "_request_json", fetch)
    target = github_snapshot.parse_github_url("https://github.com/openai/example")
    candidates = [github_snapshot.SnapshotCandidate(k + ".py", k, 1, 1) for k in "abcd"]
    files, used, failures = GitHubRepositorySnapshotter()._read_candidates(
        target, candidates, ref=COMMIT_SHA, budget=GitHubSnapshotBudget(max_files=2),
    )
    assert sorted(requested) == ["a", "b", "c"]
    assert [f["sha"] for f in files] == ["b", "c"] and used == 2
    assert failures == [{"path": "a.py", "error": "TimeoutError: first"}]


def test_rate_limit_respects_host_cap_and_stops_new_batches(monkeypatch):
    from urllib.error import HTTPError

    monkeypatch.setenv("WEB_TOOL_MAX_PARALLEL_PER_HOST", "2")
    monkeypatch.setenv("WEB_AUTONOMOUS_MAX_PARALLEL_READS", "4")
    requested = []

    def fetch(url, **kwargs):
        key = url.rsplit("/", 1)[1]
        requested.append(key)
        if key == "a":
            raise HTTPError(url, 403, "limit", {"X-RateLimit-Remaining": "0"}, None)
        return {"content": key}

    monkeypatch.setattr(github_snapshot, "_request_json", fetch)
    target = github_snapshot.parse_github_url("https://github.com/openai/example")
    candidates = [github_snapshot.SnapshotCandidate(k + ".py", k, 1, 1) for k in "abcd"]
    files, used, failures = GitHubRepositorySnapshotter()._read_candidates(
        target, candidates, ref=COMMIT_SHA, budget=GitHubSnapshotBudget(),
    )
    assert sorted(requested) == ["a", "b"] and failures[0]["path"] == "a.py"
    assert [f["sha"] for f in files] == ["b"] and used == 1
    requested.clear()
    monkeypatch.setenv("WEB_AUTONOMOUS_MAX_PARALLEL_READS", "1")
    GitHubRepositorySnapshotter()._read_candidates(
        target, candidates, ref=COMMIT_SHA, budget=GitHubSnapshotBudget(),
    )
    assert requested == ["a"]
