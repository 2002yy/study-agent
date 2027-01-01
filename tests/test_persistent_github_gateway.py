from __future__ import annotations

from src.web.persistent_tool_gateway import PersistentGeneralWebGateway


class FakeSnapshotService:
    def __init__(self, *, result_count: int = 1) -> None:
        self.result_count = result_count
        self.search_calls: list[tuple[str, str, int]] = []
        self.snapshot_calls: list[tuple[str, str, str]] = []

    def search_repository(
        self,
        repo_url: str,
        query: str,
        *,
        ref: str = "",
        top_k: int = 12,
        include_ci: bool | None = None,
    ) -> dict:
        assert include_ci is False
        self.search_calls.append((repo_url, query, top_k))
        results = (
            [
                {
                    "path": "src/app.py",
                    "line_range": "L10-L20",
                    "sha": "sha-app",
                    "score": 12.0,
                }
            ]
            if self.result_count
            else []
        )
        return {
            "ok": True,
            "mode": "local_snapshot_hybrid",
            "repository": "openai/example",
            "query": query,
            "result_count": len(results),
            "results": results,
        }

    def snapshot(self, repo_url: str, *, query: str = "", ref: str = "") -> dict:
        self.snapshot_calls.append((repo_url, query, ref))
        return {
            "ok": True,
            "repository": "openai/example",
            "ref": ref or "main",
            "tree_sha": "tree-123",
            "snapshot_run_id": "rag_snapshot_1",
            "cache_hit": True,
            "cache_mode": "exact",
            "files": [
                {
                    "path": "src/app.py",
                    "sha": "sha-app",
                    "content": "def prepare_chat_turn(message):\n    return helper(message)\n\ndef helper(message):\n    return message\n",
                },
                {
                    "path": "tests/test_app.py",
                    "sha": "sha-test-app",
                    "content": "from src.app import prepare_chat_turn\n\ndef test_prepare_chat_turn():\n    assert prepare_chat_turn('x') == 'x'\n",
                },
            ],
        }


def test_gateway_returns_local_hybrid_results_without_remote_search():
    service = FakeSnapshotService()
    gateway = PersistentGeneralWebGateway(service)  # type: ignore[arg-type]

    result = gateway.github_search(
        "https://github.com/openai/example",
        "prepare_chat_turn",
        max_results=6,
    )

    assert result["mode"] == "local_snapshot_hybrid"
    assert result["results"][0]["line_range"] == "L10-L20"
    assert service.search_calls == [
        ("https://github.com/openai/example", "prepare_chat_turn", 6)
    ]


def test_gateway_snapshot_uses_persistent_service():
    service = FakeSnapshotService()
    gateway = PersistentGeneralWebGateway(service)  # type: ignore[arg-type]

    result = gateway.github_snapshot(
        "https://github.com/openai/example",
        query="architecture",
        ref="main",
    )

    assert result["ok"] is True
    assert service.snapshot_calls == [
        ("https://github.com/openai/example", "architecture", "main")
    ]


def test_gateway_structure_builds_semantic_graph_from_persistent_snapshot():
    service = FakeSnapshotService()
    gateway = PersistentGeneralWebGateway(service)  # type: ignore[arg-type]

    result = gateway.github_structure(
        "https://github.com/openai/example",
        "prepare_chat_turn",
        ref="main",
        max_results=9,
    )

    assert result["definitions"][0]["name"] == "prepare_chat_turn"
    assert result["callees"][0]["callee"] == "helper"
    assert result["resolution"]["status"] == "resolved"
    assert result["symbol_identities"][0]["id"].startswith("symbol_")
    assert result["stats"]["parser"] == "tree_sitter+legacy_fallback"
    assert service.snapshot_calls == [
        (
            "https://github.com/openai/example",
            "prepare_chat_turn",
            "main",
        )
    ]


def test_gateway_impact_reuses_snapshot_and_maps_tests():
    service = FakeSnapshotService()
    gateway = PersistentGeneralWebGateway(service)  # type: ignore[arg-type]

    result = gateway.github_impact(
        "https://github.com/openai/example",
        "helper",
        ref="main",
        depth=3,
        max_files=12,
        max_edges=40,
    )

    assert result["resolution"]["status"] == "resolved"
    assert any(edge.get("caller") == "prepare_chat_turn" for edge in result["edges"])
    assert {item["path"] for item in result["files"]} >= {"src/app.py"}
    assert {item["path"] for item in result["tests"]} == {"tests/test_app.py"}
    assert service.snapshot_calls == [
        ("https://github.com/openai/example", "helper", "main")
    ]
