"""Uploaded files are task material inside the autonomous loop, not web evidence."""

from __future__ import annotations

from types import SimpleNamespace

from src.tools.persistent_web_agent import (
    ATTACHMENT_MATERIAL_CHARS,
    PersistentWebToolAgent,
    attachment_prompt_block,
)
from tests.test_autonomous_research import FakeRunLoop, FakeService


def _material(text: str = "def add(a, b):\n    return a + b\n", name: str = "code.py"):
    return [
        {
            "attachment_id": "att-1",
            "filename": name,
            "content_hash": "hash-1",
            "text": text,
            "truncated": False,
        }
    ]


def _agent(loop, service):
    return PersistentWebToolAgent(
        gateway=SimpleNamespace(),
        research_service=service,
        semantic_completion=None,
        run_loop=loop,
    )


def test_attachment_text_reaches_the_research_prompt():
    service = FakeService()
    loop = FakeRunLoop()

    _agent(loop, service).resolve(
        "结合附件说明这个函数的边界",
        research_intent=True,
        attachment_material=_material(),
    )

    prompt = loop.messages[0][0]["content"]
    assert "附件：code.py" in prompt
    assert "return a + b" in prompt
    assert "not web evidence" in prompt
    # The durable run keeps exactly the material the turn was given.
    assert service.created[0][1]["attachment_material"] == _material()


def test_empty_material_adds_no_block():
    assert attachment_prompt_block(None) == ""
    assert attachment_prompt_block([]) == ""
    assert attachment_prompt_block([{"filename": "empty.txt", "text": "   "}]) == ""


def test_material_is_bounded_and_marks_truncation():
    block = attachment_prompt_block(
        [
            {
                "filename": "long.md",
                "text": "Z" * (ATTACHMENT_MATERIAL_CHARS + 500),
                "truncated": True,
            }
        ]
    )

    assert "附件：long.md（已截断）" in block
    # The prompt block never exceeds its own budget regardless of input size.
    assert block.count("Z") == ATTACHMENT_MATERIAL_CHARS


def test_resume_reuses_the_durable_attachment_material():
    run = SimpleNamespace(
        id="web_lookup_att",
        query="结合附件说明这个函数的边界",
        research_context={
            "run_kind": "autonomous_research",
            "research_mode": "deep",
            "attachment_material": _material(),
        },
    )

    class _Service(FakeService):
        def get(self, run_id: str):
            assert run_id == run.id
            return run

        def latest_owned_by_turn(self, _turn_id: str):
            return None

    loop = FakeRunLoop()
    trace = _agent(loop, _Service()).resolve(
        "结合附件说明这个函数的边界",
        research_intent=True,
        deep_requested=True,
        resume_trace={"run_id": run.id, "query": run.query},
        resume_requested=True,
    )

    assert trace.run_id == run.id
    assert "return a + b" in loop.messages[0][0]["content"]
