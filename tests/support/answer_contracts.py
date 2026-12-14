"""Fresh answer-state and cancellation fixtures shared by related contract tests."""

import json
from typing import Any

NOW = "2026-10-20T00:00:00+00:00"


def reply(**overrides):
    base = {
        "schema": "steering-reply-v1",
        "reply_id": "run1:research",
        "scope": "research",
        "steering_id": "",
        "turn_id": "turn1",
        "lifecycle": "open",
        "stage": "evidence_update",
        "content_version": 3,
        "stale": False,
        "analysis_state": "ready",
        "text": "GIMP 的批量导出依赖命令行。",
        "citations": [{"url": "https://gimp.org/", "quote": "batch"}],
        "content_state": {"round": 2, "notes": 4, "revision": "rev-1"},
        "updated_at": NOW,
    }
    base.update(overrides)
    return base


class FakeRagResult:
    context = ""

    def to_dict(self) -> dict[str, Any]:
        return {"status": "skipped", "context": "", "result_count": 0}


def binder_row(evidence_id: str, claim_id: str, cluster_id: str) -> dict[str, Any]:
    return {
        "evidence_id": evidence_id,
        "claim_id": claim_id,
        "title": "Official release",
        "url": "https://official.example/release",
        "source_role": "official_statement",
        "source_cluster_id": cluster_id,
        "relation": "supports",
        "strength": "strong",
        "locator": "paragraph 1",
        "anchored_spans": ("official confirmation",),
        "caveats": (),
    }


def binder_payload(evidence_id: str, claim_id: str) -> str:
    return json.dumps(
        {
            "refused": False,
            "segments": [
                {
                    "segment_ref": "s1",
                    "kind": "factual",
                    "research_claim_id": claim_id,
                    "status": "asserted",
                    "evidence_support": [evidence_id],
                }
            ],
        },
        ensure_ascii=False,
    )
