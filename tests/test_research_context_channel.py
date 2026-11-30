"""The autonomous research prompt must carry the user's own constraints.

Before this change the resolver accepted `conversation_context` and never used
it, so a preference such as "Godot only, no Unity 6" silently vanished and the
planner substituted its own default stack (Unity), exactly as the T1 review
found.
"""

from __future__ import annotations

from types import SimpleNamespace

from src.application.chat_service import ChatDependencies
from src.application.policy_chat_service import (
    ExternalDataPolicyChatService,
    PolicyChatCommand,
)
from src.infrastructure.sqlite.database import RuntimeDatabase
from src.mode_manager import RuntimeModes
from src.repositories.runtime_repository import RuntimeRepository
from src.task_contract import (
    TaskAwarePedagogyEngine,
    TaskAwarePedagogyEvaluationService,
    route_request_with_task_contract,
)
from src.tools.persistent_web_agent import DEEP_RESEARCH_PREFIX
from src.tools.web_agent import WebToolTrace
from tests.support.autonomous import (
    FakeRunLoop,
    FakeService,
    autonomous_agent as _agent,
)

CONSTRAINT = "工程约束：优先 Godot 4.x，不考虑 Unity 6"


def test_autonomous_prompt_carries_conversation_context(monkeypatch):
    monkeypatch.delenv("WEB_DEEP_BACKEND", raising=False)
    monkeypatch.setenv("AUTONOMOUS_RESEARCH_FLAG", "1")
    loop = FakeRunLoop()
    agent = _agent(loop, FakeService())

    agent.resolve(
        f"{DEEP_RESEARCH_PREFIX}百万单位战争模拟器如何实现",
        research_intent=True,
        conversation_context=CONSTRAINT,
    )

    system = loop.messages[0][0]["content"]
    assert CONSTRAINT in system
    assert "Research question:" in system
    assert "never as external evidence" in system


def test_policy_service_hands_the_instruction_to_research(tmp_path):
    captured: dict[str, object] = {}

    def resolve_web(_query: str, **kwargs):
        captured.update(kwargs)
        return WebToolTrace(enabled=False)

    repository = RuntimeRepository(RuntimeDatabase(tmp_path / "runtime.db"))
    service = ExternalDataPolicyChatService(
        repository,
        ChatDependencies(
            load_runtime_modes=lambda: RuntimeModes(performance_mode="fast"),
            read_memory_bundle=lambda _mode: {},
            build_role_prompt=lambda role, **_kwargs: f"role:{role}",
            route_request=route_request_with_task_contract,
            retrieve_local_knowledge=lambda *_a, **_k: SimpleNamespace(
                to_dict=lambda: {
                    "status": "found",
                    "context": "",
                    "result_count": 0,
                    "results": [],
                }
            ),
            build_messages=lambda **kwargs: [
                {"role": "system", "content": kwargs["rag_context"]},
                {"role": "user", "content": kwargs["user_input"]},
            ],
            chat=lambda *_a, **_k: "reply",
            chat_max_tokens=lambda _mode: 100,
            resolve_web_tools=resolve_web,
            pedagogy_engine=TaskAwarePedagogyEngine(),
            pedagogy_evaluation=TaskAwarePedagogyEvaluationService(),
        ),
    )

    service.start_turn(
        PolicyChatCommand(
            user_input="帮我深度研究百万单位战争模拟器",
            conversation_instruction=CONSTRAINT,
            task_intent="research",
            web_policy="allow",
            web_consent=True,
        )
    )

    assert CONSTRAINT in str(captured.get("conversation_context") or "")
