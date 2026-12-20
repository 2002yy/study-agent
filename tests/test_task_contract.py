from __future__ import annotations

from src.mode_manager import RuntimeModes
from src.pedagogy.types import AssistantResponseEvaluation, LearningState
from src.task_contract import (
    TaskAwarePedagogyEngine,
    TaskAwarePedagogyEvaluationService,
    classify_task_contract,
    resolve_turn_task_contract,
    route_request_with_task_contract,
    task_contract_from_snapshot,
)
from src.task_intent import default_contract


def test_canonical_default_contract_maps_task_layers():
    research = default_contract("research")
    learning = default_contract("learn")
    conversation = default_contract("conversation")

    assert research.source_policy == "web_only"
    assert research.closure_eligibility == "research_summary"
    assert research.learning_state_enabled is False
    assert learning.closure_eligibility == "learning_summary"
    assert learning.learning_state_enabled is True
    assert conversation.source_policy == "model_only"
    assert conversation.closure_eligibility == "not_applicable"


def test_research_request_does_not_enter_learning_state():
    contract = classify_task_contract("联网看看gpt5.6sol")

    assert contract.task_intent == "research"
    assert contract.source_policy == "web_only"
    assert contract.closure_eligibility == "research_summary"
    assert contract.learning_state_enabled is False


def test_explicit_bounded_research_verbs_route_to_research():
    for request in (
        "请联网研究：opus5",
        "调查一下这个产品的价格变化",
        "比较 Alpha 和 Beta 的实际能力",
        "综合分析这些公开报道",
        "verify the current release date",
    ):
        contract = classify_task_contract(request)
        assert contract.task_intent == "research", request
        assert contract.reason == "explicit_external_research"


def test_search_composer_prefix_requests_research_without_matching_search_topics():
    for request in ("帮我搜索：去 B 站找一个《蔚蓝》新手超级冲刺实战教程", "搜索：V2EX 上的使用体验"):
        assert classify_task_contract(request).task_intent == "research"
    for request in ("搜索算法怎么写", "解释二分查找", "不要帮我搜索：只用本地资料"):
        assert classify_task_contract(request).task_intent != "research"


def test_video_inspection_requires_a_supported_link_and_a_request_to_watch():
    link = "https://www.bilibili.com/video/BV1Va4y167wd?p=1"
    for request in (
        f"请看这个 B 站游戏视频 {link} 的开头 0 到 12 秒。",
        f"{link} 画面是怎么切到角色选择界面的？",
        f"帮我看看{link}",
        f"请核对视频画面 {link}",
    ):
        assert classify_task_contract(request).task_intent == "research"
        assert classify_task_contract(request, explicit_override="quick_answer").task_intent == "quick_answer"
    for request in (
        link, f"帮我看看这段代码，里面的链接是 {link}",
        f"不用打开视频，帮我看看这个链接的格式 {link}",
        "请核对视频画面", "请看这个视频 https://example.test/video/BV1Va4y167wd",
    ):
        assert classify_task_contract(request).task_intent == "quick_answer"


def test_named_platform_lookups_request_research():
    for request in ("找 B 站半翻教程", "找一段 B 站刚体碰撞演示", "去 B 站找一个教程",
                    "查 Linux.do 和 V2EX 用户评价", "对照 Linux.do 和 V2EX 讨论",
                    "搜 Linux.do、V2EX 上的体验", "查 V2EX 上的帖子", "跨平台查 Python asyncio"):
        assert classify_task_contract(request).task_intent == "research"
    for request in ("解释 V2EX 这个名字", "在 B 站看过一个视频，帮我改写这段文字"):
        assert classify_task_contract(request).task_intent != "research"


def test_explicit_learning_and_execution_intents_are_distinct():
    learning = classify_task_contract("带我系统学习 GPT-5.6")
    explain_back = classify_task_contract("我来解释二分查找，你检查我的理解")
    project = classify_task_contract("帮我修改项目并跑测试")

    assert learning.task_intent == "learn"
    assert learning.learning_state_enabled is True
    assert learning.closure_eligibility == "learning_summary"

    assert explain_back.task_intent == "explain_back"
    assert explain_back.learning_state_enabled is True
    assert explain_back.closure_eligibility == "learning_summary"

    assert project.task_intent == "project_execution"
    assert project.learning_state_enabled is True
    assert project.closure_eligibility == "project_summary"


def test_safe_default_is_temporary_quick_answer():
    contract = classify_task_contract("数据库索引是什么？")

    assert contract.task_intent == "quick_answer"
    assert contract.learning_state_enabled is False
    assert contract.closure_eligibility == "optional_note"


def test_ambiguous_follow_up_inherits_active_learning():
    contract = classify_task_contract("我不知道", active_learning=True)

    assert contract.task_intent == "learn"
    assert contract.learning_state_enabled is True
    assert contract.confidence == "medium"
    assert contract.reason == "continue_active_learning"


def test_explicit_research_overrides_active_learning_temporarily():
    contract = classify_task_contract(
        "联网看看gpt5.6sol",
        active_learning=True,
    )

    assert contract.task_intent == "research"
    assert contract.learning_state_enabled is False


def test_user_task_override_wins_over_text_and_active_learning():
    contract = classify_task_contract(
        "联网看看最新消息",
        active_learning=True,
        explicit_override="quick_answer",
    )

    assert contract.task_intent == "quick_answer"
    assert contract.source_policy == "local_and_web"
    assert contract.learning_state_enabled is False
    assert contract.confidence == "high"
    assert contract.reason == "explicit_task_override"
    assert contract.explicit_override is True


def test_persisted_contract_round_trips_without_reclassification():
    original = classify_task_contract(
        "联网看看最新消息",
        explicit_override="quick_answer",
    )

    restored = task_contract_from_snapshot(original.to_dict())

    assert restored == original


def test_continuation_reuses_persisted_contract_before_new_override():
    persisted = classify_task_contract(
        "联网看看最新消息",
        explicit_override="research",
    )
    state = LearningState(
        protocol="socratic_rediscovery",
        objective="理解二分查找复杂度",
    )

    resolved = resolve_turn_task_contract(
        user_input="带我系统学习数据库索引",
        state=state,
        explicit_override="learn",
        persisted_route={"task_contract": persisted.to_dict()},
    )

    assert resolved == persisted
    assert resolved.task_intent == "research"


def test_research_skips_semantic_mastery_evaluation():
    class FailingSemanticEvaluator:
        def evaluate(self, **kwargs):
            raise AssertionError("semantic evaluator must not run for research")

    service = TaskAwarePedagogyEvaluationService(FailingSemanticEvaluator())
    state = LearningState(
        protocol="socratic_rediscovery",
        objective="理解二分查找复杂度",
        phase="scaffold",
        confirmed_points=("每轮缩小一半",),
        unresolved_gap="从减半推到对数",
        turn_count=3,
    )

    result = service.evaluate_learner(
        learner_input="联网看看gpt5.6sol",
        state=state,
        expected_concepts=("对数",),
        evidence=("ev1",),
    )

    assert result.final_decision == "not_applicable"
    assert result.deterministic_result == {
        "skipped": True,
        "reason": "task_contract_not_learning",
    }
    assert result.reasons == ("task_intent:research",)


def test_evaluation_consumes_supplied_contract_without_reclassifying_text():
    class FailingSemanticEvaluator:
        def evaluate(self, **kwargs):
            raise AssertionError("semantic evaluator must not run for supplied quick answer")

    service = TaskAwarePedagogyEvaluationService(FailingSemanticEvaluator())
    state = LearningState(
        protocol="socratic_rediscovery",
        objective="理解二分查找复杂度",
    )
    contract = classify_task_contract(
        "带我系统学习数据库索引",
        explicit_override="quick_answer",
    )

    result = service.evaluate_learner(
        learner_input="带我系统学习数据库索引",
        state=state,
        task_contract=contract,
    )

    assert result.final_decision == "not_applicable"
    assert result.reasons == ("task_intent:quick_answer",)


def test_research_plan_preserves_existing_learning_state():
    engine = TaskAwarePedagogyEngine()
    state = LearningState(
        protocol="socratic_rediscovery",
        objective="理解二分查找复杂度",
        phase="scaffold",
        confirmed_points=("每轮缩小一半",),
        unresolved_gap="从减半推到对数",
        turn_count=3,
    )

    plan, next_state = engine.plan(
        user_input="联网看看gpt5.6sol",
        mode="苏格拉底",
        state=state,
    )

    assert next_state == state
    assert plan.mode == "direct_answer"
    assert plan.phase == "answer"
    assert "do_not_update_learning_state" in plan.constraints
    assert "task_intent:research" in plan.constraints


def test_plan_consumes_supplied_contract_without_reclassifying_text():
    engine = TaskAwarePedagogyEngine()
    state = LearningState(
        protocol="socratic_rediscovery",
        objective="理解二分查找复杂度",
        phase="scaffold",
        turn_count=3,
    )
    contract = classify_task_contract(
        "带我系统学习数据库索引",
        explicit_override="quick_answer",
    )

    plan, next_state = engine.plan(
        user_input="带我系统学习数据库索引",
        mode="苏格拉底",
        state=state,
        task_contract=contract,
    )

    assert next_state == state
    assert plan.mode == "direct_answer"
    assert "task_intent:quick_answer" in plan.constraints


def test_research_commit_removes_the_transient_evaluation_payload():
    engine = TaskAwarePedagogyEngine()
    original = LearningState(
        protocol="socratic_rediscovery",
        objective="理解二分查找复杂度",
        phase="scaffold",
        confirmed_points=("每轮缩小一半",),
        unresolved_gap="从减半推到对数",
        turn_count=3,
        payload={"stable": "keep"},
    )
    injected = LearningState.from_dict(
        {
            **original.to_dict(),
            "payload": {
                **original.payload,
                "pedagogy_evaluation": {
                    "final_decision": "not_applicable",
                    "reasons": ["task_intent:research"],
                },
            },
        }
    )

    plan, planned = engine.plan(
        user_input="联网看看gpt5.6sol",
        mode="苏格拉底",
        state=injected,
    )
    committed = engine.apply_transition(
        before=injected,
        planned=planned,
        evaluation=AssistantResponseEvaluation(passed=False, violations=("test",)),
    )

    assert plan.mode == "direct_answer"
    assert committed == original
    assert "pedagogy_evaluation" not in committed.payload


def test_learning_request_still_uses_the_pedagogy_engine():
    engine = TaskAwarePedagogyEngine()
    state = LearningState()

    plan, next_state = engine.plan(
        user_input="带我系统学习数据库索引",
        mode="普通",
        state=state,
    )

    assert plan.mode == "direct_answer"
    assert next_state.phase == "answer"
    assert next_state.turn_count == 1


def test_active_learning_follow_up_still_uses_the_pedagogy_engine():
    engine = TaskAwarePedagogyEngine()
    state = LearningState(
        protocol="socratic_rediscovery",
        objective="理解二分查找复杂度",
        phase="scaffold",
        turn_count=2,
    )

    _, next_state = engine.plan(
        user_input="我不知道",
        mode="苏格拉底",
        state=state,
    )

    assert next_state.turn_count == 3
    assert next_state.objective == state.objective


def test_route_snapshot_contains_task_contract():
    route = route_request_with_task_contract(
        user_input="联网看看gpt5.6sol",
        selected_role="auto",
        selected_mode="auto",
        selected_model="auto",
        runtime_modes=RuntimeModes(performance_mode="fast"),
        previous_role=None,
        previous_mode=None,
        keep_current_role=False,
    )

    task_contract = route["task_contract"]
    assert isinstance(task_contract, dict)
    assert task_contract["task_intent"] == "research"
    assert task_contract["source_policy"] == "web_only"
    assert task_contract["learning_state_enabled"] is False


def test_route_uses_precomputed_contract_instead_of_reclassifying():
    contract = classify_task_contract(
        "联网看看gpt5.6sol",
        explicit_override="quick_answer",
    )

    route = route_request_with_task_contract(
        user_input="联网看看gpt5.6sol",
        selected_role="auto",
        selected_mode="auto",
        selected_model="auto",
        runtime_modes=RuntimeModes(performance_mode="fast"),
        previous_role=None,
        previous_mode="苏格拉底",
        keep_current_role=False,
        task_contract=contract,
    )

    assert route["task_contract"] == contract.to_dict()
    assert route["task_contract"]["task_intent"] == "quick_answer"


def test_route_snapshot_inherits_non_direct_learning_mode():
    route = route_request_with_task_contract(
        user_input="我不知道",
        selected_role="auto",
        selected_mode="auto",
        selected_model="auto",
        runtime_modes=RuntimeModes(performance_mode="fast"),
        previous_role="nahida",
        previous_mode="苏格拉底",
        keep_current_role=False,
    )

    task_contract = route["task_contract"]
    assert task_contract["task_intent"] == "learn"
    assert task_contract["reason"] == "continue_active_learning"


def test_default_direct_answer_state_is_not_active_learning():
    state = LearningState(protocol="direct_answer")
    evaluator = TaskAwarePedagogyEvaluationService()
    result = evaluator.evaluate_learner(
        learner_input="数据库索引是什么？",
        state=state,
    )
    assert result.final_decision == "not_applicable"
