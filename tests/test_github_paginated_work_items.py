from __future__ import annotations

from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse

import pytest

from src.web.github_history import GitHubHistoryService
from src.web.github_paginated_work_items import PaginatedGitHubWorkItemService
from src.web.github_provider_pagination import GitHubProviderRequestBudget
from src.web.github_reader import parse_github_url

REPO = "https://github.com/openai/example"
FORK_REPO = "https://github.com/contributor/example-fork"
BASE_SHA = "a" * 40
HEAD_SHA = "b" * 40


class FakeHistory:
    request_graphql = None

    def resolve_ref(self, repo_url: str, ref: str = "") -> dict:
        return {
            "ok": True,
            "status": "resolved",
            "repository": repo_url.rsplit("/", 2)[-2]
            + "/"
            + repo_url.rsplit("/", 1)[-1],
            "requested_ref": ref or "main",
            "resolved_type": "commit",
            "resolved_name": ref or "main",
            "commit_sha": ref or HEAD_SHA,
            "tree_sha": "tree-" + (ref or HEAD_SHA)[:8],
        }

    @staticmethod
    def patch_hunks(patch: str) -> list[dict[str, int]]:
        return GitHubHistoryService.patch_hunks(patch)


def _page(url: str) -> int:
    return int(parse_qs(urlparse(url).query).get("page", ["1"])[0])


def _http_404(url: str) -> HTTPError:
    return HTTPError(url, 404, "not found", None, None)


def _commit_payload(sha: str) -> dict:
    return {
        "sha": sha,
        "html_url": f"https://github.com/example/commit/{sha}",
        "commit": {
            "message": "commit",
            "tree": {"sha": "tree-" + sha[:8]},
            "author": {
                "name": "Author",
                "email": "author@example.com",
                "date": "2026-07-14T00:00:00Z",
            },
            "committer": {
                "name": "Committer",
                "email": "committer@example.com",
                "date": "2026-07-14T00:00:00Z",
            },
            "verification": {"verified": True, "reason": "valid"},
        },
        "parents": [],
        "stats": {"additions": 1, "deletions": 0, "total": 1},
        "author": {"login": "author"},
        "committer": {"login": "committer"},
    }


def _pr_payload(*, cross_fork: bool = False) -> dict:
    return {
        "number": 7,
        "title": "Paginate provider evidence",
        "body": "Body",
        "state": "open",
        "draft": False,
        "merged": False,
        "mergeable": True,
        "mergeable_state": "clean",
        "html_url": "https://github.com/openai/example/pull/7",
        "user": {"login": "author", "id": 1, "type": "User"},
        "base": {
            "ref": "main",
            "label": "openai:main",
            "sha": BASE_SHA,
            "repo": {"full_name": "openai/example"},
        },
        "head": {
            "ref": "feature",
            "label": (
                "contributor:feature" if cross_fork else "openai:feature"
            ),
            "sha": HEAD_SHA,
            "repo": {
                "full_name": (
                    "contributor/example-fork" if cross_fork else "openai/example"
                )
            },
        },
        "commits": 2,
        "changed_files": 4,
        "additions": 8,
        "deletions": 2,
    }


def test_pull_request_paginates_rest_and_graphql_collections(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    monkeypatch.setenv("GITHUB_PROVIDER_PAGE_SIZE", "2")
    provider_calls: list[str] = []

    def provider(url: str, **_kwargs):
        provider_calls.append(url)
        if url.endswith("/repos/openai/example/pulls/7"):
            return _pr_payload()
        if "/pulls/7/files?" in url:
            pages = {
                1: [
                    {"filename": "src/a.py", "patch": "@@ -1 +1 @@\n-a\n+b"},
                    {"filename": "src/b.py", "patch": "@@ -1 +1 @@\n-a\n+b"},
                ],
                2: [
                    {"filename": "src/c.py", "patch": "@@ -1 +1 @@\n-a\n+b"},
                    {"filename": "src/d.py", "patch": "@@ -1 +1 @@\n-a\n+b"},
                ],
            }
            return pages.get(_page(url), [])
        if any(
            marker in url
            for marker in (
                "/pulls/7/reviews?",
                "/pulls/7/comments?",
                "/issues/7/comments?",
            )
        ):
            return []
        if url.endswith(f"/repos/openai/example/commits/{BASE_SHA}"):
            return _commit_payload(BASE_SHA)
        if url.endswith(f"/repos/openai/example/commits/{HEAD_SHA}"):
            return _commit_payload(HEAD_SHA)
        raise AssertionError(f"unexpected URL: {url}")

    graphql_calls: list[dict] = []

    def graphql(_query: str, variables: dict) -> dict:
        graphql_calls.append(dict(variables))
        after = variables.get("after")
        node = {
            "id": "thread-1" if after is None else "thread-2",
            "isResolved": False,
            "isOutdated": False,
            "path": "src/a.py",
            "line": 1,
            "startLine": 1,
            "diffSide": "RIGHT",
            "comments": {
                "totalCount": 1,
                "pageInfo": {"hasNextPage": False, "endCursor": None},
                "nodes": [
                    {
                        "databaseId": 10 if after is None else 11,
                        "body": "review",
                        "createdAt": "2026-07-14T00:00:00Z",
                        "updatedAt": "2026-07-14T00:00:00Z",
                        "url": "url",
                        "author": {"login": "reviewer"},
                    }
                ],
            },
        }
        return {
            "data": {
                "repository": {
                    "pullRequest": {
                        "reviewThreads": {
                            "totalCount": 2,
                            "pageInfo": {
                                "hasNextPage": after is None,
                                "endCursor": "cursor-1" if after is None else None,
                            },
                            "nodes": [node],
                        }
                    }
                }
            }
        }

    result = PaginatedGitHubWorkItemService(
        FakeHistory(),  # type: ignore[arg-type]
        request_json=provider,
        request_graphql=graphql,
    ).pull_request(
        REPO,
        7,
        max_files=3,
        max_comments=3,
        max_reviews=3,
        include_checks=False,
        max_provider_requests=12,
        max_pages_per_collection=4,
    )

    assert result["ok"] is True
    assert [item["filename"] for item in result["files"]] == [
        "src/a.py",
        "src/b.py",
        "src/c.py",
    ]
    assert result["pagination"]["files"]["pages_fetched"] == 2
    assert result["pagination"]["files"]["stop_reason"] == "item_budget_reached"
    assert result["review_threads"]["thread_count"] == 2
    assert result["review_threads"]["pagination"]["pages_fetched"] == 2
    assert graphql_calls[1]["after"] == "cursor-1"
    assert result["base"]["commit"]["commit_sha"] == BASE_SHA
    assert result["head"]["commit"]["commit_sha"] == HEAD_SHA
    assert result["provider_request_budget"]["used_requests"] == 10
    assert result["provider_request_budget"]["scope"] == (
        "pull_request_rest_graphql_calls"
    )
    assert len(provider_calls) == 8
    assert result["truncated"] is True


def test_review_thread_comments_follow_nested_cursor_with_shared_budget(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    monkeypatch.setenv("GITHUB_PROVIDER_PAGE_SIZE", "2")

    def provider(url: str, **_kwargs):
        if url.endswith("/repos/openai/example/pulls/7"):
            return _pr_payload()
        if any(
            marker in url
            for marker in (
                "/pulls/7/files?",
                "/pulls/7/reviews?",
                "/pulls/7/comments?",
                "/issues/7/comments?",
            )
        ):
            return []
        if url.endswith(f"/repos/openai/example/commits/{BASE_SHA}"):
            return _commit_payload(BASE_SHA)
        if url.endswith(f"/repos/openai/example/commits/{HEAD_SHA}"):
            return _commit_payload(HEAD_SHA)
        raise AssertionError(f"unexpected URL: {url}")

    graphql_calls: list[dict] = []

    def comment(comment_id: int) -> dict:
        return {
            "databaseId": comment_id,
            "body": f"review-{comment_id}",
            "createdAt": "2026-07-14T00:00:00Z",
            "updatedAt": "2026-07-14T00:00:00Z",
            "url": f"url-{comment_id}",
            "author": {"login": "reviewer"},
        }

    def graphql(_query: str, variables: dict) -> dict:
        graphql_calls.append(dict(variables))
        if variables.get("threadId"):
            assert variables["after"] == "comment-cursor-1"
            return {
                "data": {
                    "node": {
                        "comments": {
                            "totalCount": 3,
                            "pageInfo": {
                                "hasNextPage": False,
                                "endCursor": None,
                            },
                            "nodes": [comment(3)],
                        }
                    }
                }
            }
        return {
            "data": {
                "repository": {
                    "pullRequest": {
                        "reviewThreads": {
                            "totalCount": 1,
                            "pageInfo": {
                                "hasNextPage": False,
                                "endCursor": None,
                            },
                            "nodes": [
                                {
                                    "id": "thread-1",
                                    "isResolved": False,
                                    "isOutdated": False,
                                    "path": "src/a.py",
                                    "line": 1,
                                    "startLine": 1,
                                    "diffSide": "RIGHT",
                                    "comments": {
                                        "totalCount": 3,
                                        "pageInfo": {
                                            "hasNextPage": True,
                                            "endCursor": "comment-cursor-1",
                                        },
                                        "nodes": [comment(1), comment(2)],
                                    },
                                }
                            ],
                        }
                    }
                }
            }
        }

    result = PaginatedGitHubWorkItemService(
        FakeHistory(),  # type: ignore[arg-type]
        request_json=provider,
        request_graphql=graphql,
    ).pull_request(
        REPO,
        7,
        max_comments=3,
        include_checks=False,
        max_provider_requests=12,
        max_pages_per_collection=4,
    )

    thread = result["review_threads"]["threads"][0]
    assert [item["id"] for item in thread["comments"]] == [1, 2, 3]
    assert thread["comments_truncated"] is False
    assert thread["comments_pagination"]["pages_fetched"] == 2
    assert thread["comments_pagination"]["nested_requests"] == 1
    assert result["review_threads"]["pagination"][
        "nested_comment_pages_fetched"
    ] == 2
    assert result["provider_request_budget"]["operations"][
        "pull_request_review_thread_comments:thread-1"
    ] == 1
    assert len(graphql_calls) == 2


def test_nested_review_comment_cursor_stops_at_shared_request_budget(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")

    def graphql(_query: str, _variables: dict) -> dict:
        return {
            "data": {
                "repository": {
                    "pullRequest": {
                        "reviewThreads": {
                            "totalCount": 1,
                            "pageInfo": {
                                "hasNextPage": False,
                                "endCursor": None,
                            },
                            "nodes": [
                                {
                                    "id": "thread-budget",
                                    "comments": {
                                        "totalCount": 2,
                                        "pageInfo": {
                                            "hasNextPage": True,
                                            "endCursor": "comment-cursor",
                                        },
                                        "nodes": [],
                                    },
                                }
                            ],
                        }
                    }
                }
            }
        }

    target = parse_github_url(REPO)
    assert target is not None
    budget = GitHubProviderRequestBudget(max_requests=1, max_pages_per_collection=4)
    result = PaginatedGitHubWorkItemService(
        FakeHistory(),  # type: ignore[arg-type]
        request_graphql=graphql,
    )._review_threads_paginated(
        target,
        7,
        limit=2,
        request_budget=budget,
    )

    thread = result["threads"][0]
    assert thread["comments"] == []
    assert thread["comments_truncated"] is True
    assert thread["comments_pagination"]["stop_reason"] == (
        "request_budget_exhausted"
    )
    assert result["pagination"]["nested_comments_truncated"] is True
    assert budget.exhausted_operations == [
        "pull_request_review_thread_comments:thread-budget"
    ]


def test_pull_request_budget_exhaustion_keeps_partial_evidence(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    calls: list[str] = []

    def provider(url: str, **_kwargs):
        calls.append(url)
        if url.endswith("/repos/openai/example/pulls/7"):
            return _pr_payload()
        if "/pulls/7/files?" in url:
            return [{"filename": "src/a.py", "patch": "@@ -1 +1 @@\n-a\n+b"}]
        raise AssertionError("request budget should prevent later provider calls")

    result = PaginatedGitHubWorkItemService(
        FakeHistory(),  # type: ignore[arg-type]
        request_json=provider,
    ).pull_request(
        REPO,
        7,
        include_checks=False,
        max_provider_requests=2,
        max_pages_per_collection=4,
    )

    assert result["ok"] is True
    assert result["provider_status"] == "partial"
    assert result["file_count"] == 1
    assert len(calls) == 2
    assert result["provider_request_budget"]["used_requests"] == 2
    assert result["provider_request_budget"]["exhausted_operations"] == [
        "pull_request_reviews",
        "pull_request_review_comments",
        "pull_request_issue_comments",
        "pull_request_base_commit:openai/example",
        "pull_request_head_commit:openai/example",
    ]
    assert result["pagination"]["reviews"]["stop_reason"] == (
        "request_budget_exhausted"
    )
    assert result["truncated"] is True


def test_pull_request_marks_late_commit_detail_budget_exhaustion_as_truncated(
    monkeypatch,
):
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")

    def provider(url: str, **_kwargs):
        if url.endswith("/repos/openai/example/pulls/7"):
            return _pr_payload()
        if any(
            marker in url
            for marker in (
                "/pulls/7/files?",
                "/pulls/7/reviews?",
                "/pulls/7/comments?",
                "/issues/7/comments?",
            )
        ):
            return []
        raise AssertionError(f"unexpected URL: {url}")

    def graphql(_query: str, _variables: dict) -> dict:
        return {
            "data": {
                "repository": {
                    "pullRequest": {
                        "reviewThreads": {
                            "totalCount": 0,
                            "pageInfo": {
                                "hasNextPage": False,
                                "endCursor": None,
                            },
                            "nodes": [],
                        }
                    }
                }
            }
        }

    result = PaginatedGitHubWorkItemService(
        FakeHistory(),  # type: ignore[arg-type]
        request_json=provider,
        request_graphql=graphql,
    ).pull_request(
        REPO,
        7,
        include_checks=False,
        max_provider_requests=6,
    )

    assert result["provider_request_budget"]["exhausted_operations"] == [
        "pull_request_base_commit:openai/example",
        "pull_request_head_commit:openai/example",
    ]
    assert result["provider_status"] == "partial"
    assert result["truncated"] is True


def test_cross_fork_pr_prefers_source_repo_for_head_checks(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)

    def provider(url: str, **_kwargs):
        if url.endswith("/repos/openai/example/pulls/7"):
            return _pr_payload(cross_fork=True)
        if any(
            marker in url
            for marker in (
                "/pulls/7/files?",
                "/pulls/7/reviews?",
                "/pulls/7/comments?",
                "/issues/7/comments?",
            )
        ):
            return []
        if f"/repos/contributor/example-fork/commits/{HEAD_SHA}/check-runs?" in url:
            return {
                "total_count": 1,
                "check_runs": [
                    {
                        "id": 21,
                        "name": "fork-ci",
                        "status": "completed",
                        "conclusion": "success",
                    }
                ],
            }
        if "/repos/contributor/example-fork/actions/runs?" in url:
            return {"total_count": 0, "workflow_runs": []}
        if url.endswith(f"/repos/openai/example/commits/{BASE_SHA}"):
            return _commit_payload(BASE_SHA)
        if url.endswith(
            f"/repos/contributor/example-fork/commits/{HEAD_SHA}"
        ):
            return _commit_payload(HEAD_SHA)
        raise AssertionError(f"unexpected URL: {url}")

    result = PaginatedGitHubWorkItemService(
        FakeHistory(),  # type: ignore[arg-type]
        request_json=provider,
    ).pull_request(
        REPO,
        7,
        include_checks=True,
        max_provider_requests=20,
    )

    assert result["ok"] is True
    assert result["cross_repository"] is True
    assert result["head"]["repository"] == "contributor/example-fork"
    assert result["head"]["repository_url"] == FORK_REPO
    assert result["head"]["is_cross_repository"] is True
    assert result["head"]["commit"]["repository"] == (
        "contributor/example-fork"
    )
    assert result["head"]["commit"]["commit_sha"] == HEAD_SHA
    assert result["checks"]["ok"] is True
    assert result["checks_repository"] == "contributor/example-fork"
    assert result["checks"]["check_runs"][0]["name"] == "fork-ci"
    assert result["checks_resolution"]["preferred_repository"] == (
        "contributor/example-fork"
    )
    assert result["checks_resolution"]["candidate_repositories"] == [
        "contributor/example-fork",
        "openai/example",
    ]
    assert result["checks_resolution"]["attempts"] == [
        {
            "repository": "contributor/example-fork",
            "status": "resolved",
            "reason": "",
            "used_requests": 2,
            "provider_errors": [],
        }
    ]
    assert result["checks_resolution"]["shared_provider_request_budget"] is True


def test_cross_fork_checks_fallback_shares_the_same_request_budget(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)

    def provider(url: str, **_kwargs):
        if url.endswith("/repos/openai/example/pulls/7"):
            return _pr_payload(cross_fork=True)
        if any(
            marker in url
            for marker in (
                "/pulls/7/files?",
                "/pulls/7/reviews?",
                "/pulls/7/comments?",
                "/issues/7/comments?",
            )
        ):
            return []
        if url.startswith("https://api.github.com/repos/contributor/example-fork/") and (
            "/check-runs?" in url or "/actions/runs?" in url
        ):
            raise _http_404(url)
        if f"/repos/openai/example/commits/{HEAD_SHA}/check-runs?" in url:
            return {
                "total_count": 1,
                "check_runs": [
                    {
                        "id": 22,
                        "name": "base-ci",
                        "status": "completed",
                        "conclusion": "success",
                    }
                ],
            }
        if "/repos/openai/example/actions/runs?" in url:
            return {"total_count": 0, "workflow_runs": []}
        if url.endswith(f"/repos/openai/example/commits/{BASE_SHA}"):
            return _commit_payload(BASE_SHA)
        if url.endswith(
            f"/repos/contributor/example-fork/commits/{HEAD_SHA}"
        ):
            return _commit_payload(HEAD_SHA)
        raise AssertionError(f"unexpected URL: {url}")

    result = PaginatedGitHubWorkItemService(
        FakeHistory(),  # type: ignore[arg-type]
        request_json=provider,
    ).pull_request(
        REPO,
        7,
        include_checks=True,
        max_provider_requests=20,
    )

    assert result["checks"]["ok"] is True
    assert result["checks_repository"] == "openai/example"
    assert result["checks"]["fallback_from_repository"] == (
        "contributor/example-fork"
    )
    assert [item["repository"] for item in result["checks_resolution"]["attempts"]] == [
        "contributor/example-fork",
        "openai/example",
    ]
    assert [item["used_requests"] for item in result["checks_resolution"]["attempts"]] == [
        2,
        2,
    ]
    assert result["provider_request_budget"]["operations"][
        "check_runs:contributor/example-fork"
    ] == 1
    assert result["provider_request_budget"]["operations"][
        "check_runs:openai/example"
    ] == 1


def test_cross_fork_checks_fallback_when_source_repo_has_no_checks(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)

    def provider(url: str, **_kwargs):
        if url.endswith("/repos/openai/example/pulls/7"):
            return _pr_payload(cross_fork=True)
        if any(
            marker in url
            for marker in (
                "/pulls/7/files?",
                "/pulls/7/reviews?",
                "/pulls/7/comments?",
                "/issues/7/comments?",
            )
        ):
            return []
        if f"/repos/contributor/example-fork/commits/{HEAD_SHA}/check-runs?" in url:
            return {"total_count": 0, "check_runs": []}
        if "/repos/contributor/example-fork/actions/runs?" in url:
            return {"total_count": 0, "workflow_runs": []}
        if f"/repos/openai/example/commits/{HEAD_SHA}/check-runs?" in url:
            return {
                "total_count": 1,
                "check_runs": [
                    {
                        "id": 23,
                        "name": "base-ci",
                        "status": "completed",
                        "conclusion": "failure",
                    }
                ],
            }
        if "/repos/openai/example/actions/runs?" in url:
            return {"total_count": 0, "workflow_runs": []}
        if url.endswith(f"/repos/openai/example/commits/{BASE_SHA}"):
            return _commit_payload(BASE_SHA)
        if url.endswith(
            f"/repos/contributor/example-fork/commits/{HEAD_SHA}"
        ):
            return _commit_payload(HEAD_SHA)
        raise AssertionError(f"unexpected URL: {url}")

    result = PaginatedGitHubWorkItemService(
        FakeHistory(),  # type: ignore[arg-type]
        request_json=provider,
    ).pull_request(
        REPO,
        7,
        include_checks=True,
        max_provider_requests=20,
    )

    assert result["checks_repository"] == "openai/example"
    assert result["checks"]["check_runs"][0]["conclusion"] == "failure"
    assert result["checks"]["fallback_from_repository"] == (
        "contributor/example-fork"
    )
    assert result["checks_resolution"]["attempts"][0]["reason"] == (
        "no_checks_found_trying_base_repository"
    )
    assert [item["repository"] for item in result["checks_resolution"]["attempts"]] == [
        "contributor/example-fork",
        "openai/example",
    ]


def test_checks_paginates_jobs_across_pages(monkeypatch):
    monkeypatch.setenv("GITHUB_PROVIDER_PAGE_SIZE", "2")

    def provider(url: str, **_kwargs):
        if f"/commits/{HEAD_SHA}/check-runs?" in url:
            return {"total_count": 0, "check_runs": []}
        if "/actions/runs?" in url:
            return {
                "total_count": 1,
                "workflow_runs": [{"id": 31, "name": "CI", "head_sha": HEAD_SHA}],
            }
        if "/actions/runs/31/jobs?" in url:
            pages = {
                1: {
                    "total_count": 4,
                    "jobs": [
                        {"id": 41, "run_id": 31, "name": "job-1"},
                        {"id": 42, "run_id": 31, "name": "job-2"},
                    ],
                },
                2: {
                    "total_count": 4,
                    "jobs": [
                        {"id": 43, "run_id": 31, "name": "job-3"},
                        {"id": 44, "run_id": 31, "name": "job-4"},
                    ],
                },
            }
            return pages[_page(url)]
        raise AssertionError(f"unexpected URL: {url}")

    result = PaginatedGitHubWorkItemService(
        FakeHistory(),  # type: ignore[arg-type]
        request_json=provider,
    ).checks(
        REPO,
        ref=HEAD_SHA,
        max_runs=2,
        max_checks=2,
        max_jobs=3,
        max_provider_requests=8,
        max_pages_per_collection=4,
    )

    assert result["ok"] is True
    assert [item["name"] for item in result["jobs"]] == [
        "job-1",
        "job-2",
        "job-3",
    ]
    assert result["pagination"]["workflow_jobs"][0]["pages_fetched"] == 2
    assert result["pagination"]["workflow_jobs"][0]["truncated"] is True
    assert result["provider_request_budget"]["used_requests"] == 4


def test_failed_pr_files_can_be_retrieved_on_model_requested_reread(monkeypatch):
    from urllib.error import URLError

    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.setenv("GITHUB_WORK_ITEM_CACHE_TTL_SECONDS", "300")
    reads = []

    def provider(url, **kwargs):
        if url.endswith("/pulls/7"):
            return {**_pr_payload(), "changed_files": 1}
        if "/pulls/7/files?" in url:
            reads.append(url)
            if len(reads) == 1:
                raise URLError("SSL EOF")
            return [{"filename": "src/a.py", "patch": "@@ -1 +1 @@\n-a\n+b"}]
        return []

    service = PaginatedGitHubWorkItemService(FakeHistory(), request_json=provider)
    first = service.pull_request(REPO, 7, include_checks=False)
    assert first["ok"] and first["file_count"] == 0 and len(reads) == 1
    assert first["pagination"]["files"]["stop_reason"] == "provider_error"
    second = service.pull_request(REPO, 7, include_checks=False)
    assert second["file_count"] == 1 and not second["cache_hit"]
    assert service.pull_request(REPO, 7, include_checks=False)["cache_hit"]
    assert len(reads) == 2


@pytest.mark.parametrize("collection", ["events", "inline_comments", "check_runs", "workflow_runs"])
def test_interrupted_collection_recovers_only_on_requested_reread(monkeypatch, collection):
    from urllib.error import URLError

    monkeypatch.setenv("GITHUB_WORK_ITEM_CACHE_TTL_SECONDS", "300")
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    interrupted = {"events": "/issues/7/events", "inline_comments": "/pulls/7/comments",
                   "check_runs": "/check-runs", "workflow_runs": "/actions/runs"}[collection]
    attempts = []

    def provider(url, **kwargs):
        path = urlparse(url).path
        if path.endswith(interrupted):
            attempts.append(url)
            if len(attempts) == 1:
                raise URLError("SSL EOF")
        if path.endswith("/issues/7"):
            return {"number": 7, "title": "issue"}
        if path.endswith("/pulls/7"):
            return _pr_payload()
        if path.endswith("/issues/7/comments"):
            return [{"id": 2, "body": "still useful"}]
        if path.endswith("/issues/7/events"):
            return [{"id": 3, "event": "closed"}]
        if path.endswith("/pulls/7/comments"):
            return [{"id": 4, "body": "review"}]
        if path.endswith("/check-runs"):
            return {"check_runs": [{"id": 5, "name": "tests"}]}
        if path.endswith("/actions/runs"):
            return {"workflow_runs": [{"id": 6, "name": "build"}]}
        return []

    service = PaginatedGitHubWorkItemService(FakeHistory(), request_json=provider)
    read = service.issue if collection == "events" else service.pull_request
    first = read(REPO, 7)
    nested = collection in {"check_runs", "workflow_runs"}
    assert first["ok"] and len(attempts) == 1
    assert "still useful" in str(first)
    assert not (first["checks"] if nested else first)[collection]
    second = read(REPO, 7)
    assert not second["cache_hit"] and len(attempts) == 2
    assert (second["checks"] if nested else second)[collection]
    assert read(REPO, 7)["cache_hit"] and len(attempts) == 2
