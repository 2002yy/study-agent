from src.mode_manager import (
    RuntimeModes,
    build_runtime_profile,
    is_memory_write_allowed,
    run_with_confirm_write,
)
from src.context_builder import MODE_RULES, build_messages, build_system_prompt
from src.role_manager import build_role_prompt
from src.router import RoutingConfig, route_request


def test_route_request_maps_code_error_to_keqing_project_flash(monkeypatch):
    from src import router

    monkeypatch.setattr(
        router,
        "load_routing_config",
        lambda: RoutingConfig(
            rules=[
                (["改代码", "报错"], "keqing", "项目", "pro", "task", 90),
            ],
            default_role="nahida",
            default_mode="普通",
            default_model="flash",
            default_reason="default",
        ),
    )

    result = route_request(
        "帮我改代码报错",
        "auto",
        "auto",
        "auto",
        RuntimeModes(performance_mode="standard"),
    )

    assert result["role"] == "keqing"
    assert result["mode"] == "项目"
    assert result["model_profile"] == "flash"


def test_route_request_maps_mechanism_question_to_nahida(monkeypatch):
    from src import router

    monkeypatch.setattr(
        router,
        "load_routing_config",
        lambda: RoutingConfig(
            rules=[
                (["底层", "机制"], "nahida", "普通", "pro", "mechanism", 100),
            ],
            default_role="march7",
            default_mode="普通",
            default_model="flash",
            default_reason="default",
        ),
    )

    result = route_request(
        "解释底层机制",
        "auto",
        "auto",
        "auto",
        RuntimeModes(performance_mode="standard"),
    )

    assert result["role"] == "nahida"
    assert result["mode"] == "普通"
    assert result["model_profile"] == "flash"


def test_route_request_keeps_previous_role_for_medium_confidence(monkeypatch):
    from src import router

    monkeypatch.setattr(
        router,
        "load_routing_config",
        lambda: RoutingConfig(
            rules=[
                (["change"], "keqing", "项目", "pro", "task", 90),
            ],
            default_role="nahida",
            default_mode="普通",
            default_model="flash",
            default_reason="default",
        ),
    )

    result = route_request(
        "change it",
        "auto",
        "auto",
        "auto",
        RuntimeModes(performance_mode="standard"),
        previous_role="nahida",
    )

    assert result["role"] == "nahida"
    assert result["sticky_role_applied"] is True
    assert result["previous_role"] == "nahida"


def test_route_request_keeps_previous_mode_for_medium_confidence(monkeypatch):
    from src import router

    monkeypatch.setattr(
        router,
        "load_routing_config",
        lambda: RoutingConfig(
            rules=[
                (["change"], "keqing", "项目", "pro", "task", 90),
            ],
            default_role="nahida",
            default_mode="普通",
            default_model="flash",
            default_reason="default",
        ),
    )

    result = route_request(
        "change it",
        "auto",
        "auto",
        "auto",
        RuntimeModes(performance_mode="standard"),
        previous_mode="苏格拉底",
    )

    assert result["mode"] == "苏格拉底"
    assert result["sticky_mode_applied"] is True
    assert result["previous_mode"] == "苏格拉底"


def test_route_request_switches_role_for_high_confidence(monkeypatch):
    from src import router

    monkeypatch.setattr(
        router,
        "load_routing_config",
        lambda: RoutingConfig(
            rules=[
                (["change", "bug"], "keqing", "项目", "pro", "task", 90),
            ],
            default_role="nahida",
            default_mode="普通",
            default_model="flash",
            default_reason="default",
        ),
    )

    result = route_request(
        "change this bug",
        "auto",
        "auto",
        "auto",
        RuntimeModes(performance_mode="standard"),
        previous_role="nahida",
    )

    assert result["role"] == "keqing"
    assert result["sticky_role_applied"] is False


def test_route_request_explicit_keep_current_role_overrides_high_confidence(monkeypatch):
    from src import router

    monkeypatch.setattr(
        router,
        "load_routing_config",
        lambda: RoutingConfig(
            rules=[
                (["change", "bug"], "keqing", "项目", "pro", "task", 90),
            ],
            default_role="nahida",
            default_mode="普通",
            default_model="flash",
            default_reason="default",
        ),
    )

    result = route_request(
        "change this bug",
        "auto",
        "auto",
        "auto",
        RuntimeModes(performance_mode="standard"),
        previous_role="nahida",
        keep_current_role=True,
    )

    assert result["role"] == "nahida"
    assert result["sticky_role_applied"] is True
    assert result["keep_current_role"] is True


def test_fast_mode_does_not_trigger_llm_router(monkeypatch):
    from src import router

    monkeypatch.setattr(router, "_match", lambda *args, **kwargs: None)

    result = route_request(
        "totally unmatched prompt",
        "auto",
        "auto",
        "auto",
        RuntimeModes(performance_mode="fast", route_mode="hybrid"),
    )

    assert result["llm_router_used"] is False
    assert result["model_profile"] == "flash"


def test_llm_router_requests_json_mode(monkeypatch):
    from src import llm_router

    captured = {}

    def fake_chat(messages, **kwargs):
        captured["kwargs"] = kwargs
        return (
            '{"role":"nahida","mode":"普通","model_profile":"pro",'
            '"confidence":"medium","reason":"ok"}'
        )

    monkeypatch.setattr(llm_router, "chat", fake_chat)
    monkeypatch.setattr(llm_router, "record_llm_router_call", lambda *args, **kwargs: None)
    monkeypatch.setattr(llm_router, "estimate_tokens", lambda text: 10)

    result = llm_router.route_by_llm("解释一下底层机制", model_profile="pro")

    assert result is not None
    assert result["model_profile"] == captured["kwargs"]["model_profile"] == "flash"
    assert captured["kwargs"]["task_name"] == "llm_router"
    assert captured["kwargs"]["temperature"] is None


def test_memory_write_permissions_respect_safe_and_locked():
    assert is_memory_write_allowed(
        RuntimeModes(memory_mode="confirm_write", safe_mode=False)
    ) is True
    assert is_memory_write_allowed(
        RuntimeModes(memory_mode="confirm_write", safe_mode=True)
    ) is False
    assert is_memory_write_allowed(
        RuntimeModes(memory_mode="locked", safe_mode=False)
    ) is False


def test_runtime_profile_centralizes_effective_permissions():
    profile = build_runtime_profile(
        RuntimeModes(
            performance_mode="fast",
            route_mode="hybrid",
            memory_mode="confirm_write",
            safe_mode=True,
        )
    )

    assert profile.memory_write_allowed is False
    assert profile.memory_write_reason == "safe_mode"
    assert profile.allow_llm_router is False
    assert profile.llm_router_reason == "fast_mode"
    assert profile.allow_article_network_read is False
    assert profile.article_network_read_reason == "safe_mode"
    assert profile.preferred_model is None
    assert profile.context_mode == "light"


def test_run_with_confirm_write_restores_original_mode(monkeypatch):
    from src import mode_manager

    writes = []

    monkeypatch.setattr(
        mode_manager,
        "load_runtime_modes",
        lambda: RuntimeModes(memory_mode="preview"),
    )
    monkeypatch.setattr(mode_manager, "set_memory_mode", lambda mode: writes.append(mode))

    result = run_with_confirm_write(lambda: "ok")

    assert result == "ok"
    assert writes == ["confirm_write", "preview"]


def test_build_messages_includes_rag_context_with_citations():
    messages = build_messages(
        user_input="Explain routing",
        role_prompt="You are a tutor.",
        mode="普通",
        memory_bundle={},
        rag_context="[1] notes (notes.md:L1-L2, score=3.000)\nRouting uses rules.",
    )

    system_prompt = messages[0]["content"]

    assert "[Retrieved local documents]" in system_prompt
    assert "Preserve citation numbers" in system_prompt
    assert "notes.md:L1-L2" in system_prompt


def test_build_messages_omits_empty_rag_context():
    messages = build_messages(
        user_input="Explain routing",
        role_prompt="You are a tutor.",
        mode="普通",
        memory_bundle={},
        rag_context="No relevant local documents retrieved.",
    )

    assert "[Retrieved local documents]" not in messages[0]["content"]


def test_build_messages_deduplicates_current_user_input_from_history():
    messages = build_messages(
        user_input="这个问题怎么修？",
        role_prompt="You are a tutor.",
        mode="普通",
        memory_bundle={},
        chat_history=[
            {"role": "user", "content": "前一个问题"},
            {"role": "assistant", "content": "前一个回答"},
            {"role": "user", "content": "这个问题怎么修？"},
        ],
    )

    current_question_count = sum(
        1 for message in messages if message["content"] == "这个问题怎么修？"
    )
    assert current_question_count == 1
    assert messages[-1] == {"role": "user", "content": "这个问题怎么修？"}


def test_build_messages_history_window_is_independent_of_legacy_speed_mode():
    history = [
        {"role": "user" if index % 2 == 0 else "assistant", "content": f"m{index}"}
        for index in range(40)
    ]

    fast_messages = build_messages(
        user_input="now",
        role_prompt="role",
        mode="普通",
        memory_bundle={},
        chat_history=history,
        runtime_modes=RuntimeModes(performance_mode="fast"),
    )
    standard_messages = build_messages(
        user_input="now",
        role_prompt="role",
        mode="普通",
        memory_bundle={},
        chat_history=history,
        runtime_modes=RuntimeModes(performance_mode="standard"),
    )
    deep_messages = build_messages(
        user_input="now",
        role_prompt="role",
        mode="普通",
        memory_bundle={},
        chat_history=history,
        runtime_modes=RuntimeModes(performance_mode="deep"),
    )

    assert [message["content"] for message in fast_messages[1:-1]] == [f"m{index}" for index in range(10, 40)]
    assert [message["content"] for message in standard_messages[1:-1]] == [f"m{index}" for index in range(10, 40)]
    assert [message["content"] for message in deep_messages[1:-1]] == [f"m{index}" for index in range(10, 40)]


def test_mode_rules_are_real_prompts_and_exclude_removed_modes():
    assert set(MODE_RULES) == {"自动", "普通", "苏格拉底", "费曼", "项目"}
    assert "论文" not in MODE_RULES
    assert "概念地图" not in MODE_RULES
    assert "直接、完整地回应用户当前提出的问题或任务" in MODE_RULES["普通"]
    assert "不要默认向用户出题，不要用反问替代答案" in MODE_RULES["苏格拉底"]
    assert "不要默认评分" in MODE_RULES["费曼"]
    assert "可验证进展" in MODE_RULES["项目"]
    assert "不要因为一句话中出现“为什么”“修改”“解释”等普通词语就频繁切换" in MODE_RULES["自动"]


def test_single_chat_policy_and_conversation_instruction_override_role_limits():
    prompt = build_system_prompt(
        role_prompt="角色偏好：遇到项目问题倾向让刻晴收束。",
        mode="普通",
        memory_bundle={},
        scene="single",
        conversation_instruction="不要转交给其他角色，直接回答我的问题。",
    )

    assert "当前场景是用户与所选角色的单人对话" in prompt
    assert "所有角色都具备处理一般学习、概念解释、代码、项目、写作" in prompt
    assert "不构成能力限制" in prompt
    assert "学习模式决定本轮如何与用户互动" in prompt
    assert "用户明确提出“直接回答”“不要追问”“不要切换角色”" in prompt
    assert "[Conversation instruction]\n不要转交给其他角色，直接回答我的问题。" in prompt


def test_group_chat_policy_keeps_group_scene_separate():
    prompt = build_system_prompt(
        role_prompt="群聊角色资料",
        mode="普通",
        memory_bundle={},
        scene="group",
    )

    assert "当前场景是群聊" in prompt
    assert "开场、提炼、收束、收尾" in prompt
    assert "当前场景是单人对话" not in prompt


def test_role_prompt_builder_keeps_only_current_scene_and_atmosphere():
    single_prompt = build_role_prompt("march7", scene="single", relationship_mode="warm")
    group_prompt = build_role_prompt("march7", scene="group", relationship_mode="standard")

    assert "## 6. 微信群风格" not in single_prompt
    assert "## 7. 与其他角色的互动方式" not in single_prompt
    assert "### warm" in single_prompt
    assert "### standard" not in single_prompt
    assert "### close" not in single_prompt
    assert "## 6. 微信群风格" in group_prompt
def test_role_prompt_builder_skips_empty_dynamic_records(monkeypatch):
    from src import role_manager

    monkeypatch.setattr(
        role_manager,
        "load_role",
        lambda role_id: """# 测试角色

## 1. 核心定位

保持清楚。

## 9. 动态记录区

### 最近观察

暂无，将在多轮对话中逐步形成。

### 偏好

- 暂无。

## 10. 氛围差异化

### standard

自然表达。
""",
    )

    prompt = role_manager.build_role_prompt("march7", scene="single", relationship_mode="standard")

    assert "## 9. 动态记录区" not in prompt
    assert "暂无" not in prompt
    assert "保持清楚" in prompt
