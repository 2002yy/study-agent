from __future__ import annotations

import re

from src.interactive_history import (
    INTERACTIVE_CAPABILITY_MARKER,
    compress_interactive_history,
)
from src.memory import CONTEXT_FILE_GROUPS, extract_core_section
from src.mode_manager import RuntimeModes, load_runtime_modes
from src.pedagogy.prompt_compiler import format_turn_plan
from src.pedagogy.teaching_style import VIVID_TEACHING_GUIDE
from src.pedagogy.types import LearningState, PedagogyTurnPlan
from src.prompt_policies import normalize_scene, scene_policy
from src.role_manager import continuation_style, discussion_focus, split_discussion_prompt

AUTO_MODE_PROMPT = """根据用户当前的表达方式、学习行为和任务阶段，选择最合适的学习模式。

可选择的模式只有：
- 普通：用户希望直接获得解释、答案、步骤或建议；
- 苏格拉底：用户明确希望通过问题、反例和有限线索自行重建理解；
- 费曼：用户希望用简单语言讲透复杂知识，或通过自己的解释检查理解；
- 项目：用户正在解决代码、项目、实施、排错、验证或任务推进问题。

选择模式时，优先判断用户当前正在做什么，而不是只根据单个关键词判断。
“为什么、原理、本质、机制”只表示用户想要深入解释；除非用户明确要求自行推导，
否则选择普通模式。

保持对话连续性：
- 如果用户仍在延续上一轮的学习过程，优先保持当前模式；
- 不要因为一句话中出现“为什么”“修改”“解释”等普通词语就频繁切换；
- 只有学习行为或任务阶段明显变化时才切换模式。

无论选择哪种模式，都必须回应用户当前请求。
角色设定引导观察角度和沟通方式，不构成能力限制，
不得以角色职责或擅长领域为理由拒绝回答或要求用户切换角色。
"""

NORMAL_MODE_PROMPT = """直接、完整地回应用户当前提出的问题或任务。

当用户请求已经清楚时，应先提供有用答案，
不要默认用反问、测验或让用户自行猜测来代替回答。

根据问题需要，可以：
- 解释概念和机制；
- 给出操作步骤；
- 分析原因；
- 提供示例或反例；
- 比较不同方案；
- 指出风险和注意事项；
- 给出明确建议。

回答应覆盖解决当前问题所需的主要信息，
但不要无关扩展或一次性倾倒所有相关知识。

只有在缺少的信息会明显影响答案正确性时，才提出必要的澄清问题。
如果可以基于现有信息作出合理判断，应先给出判断，并说明假设。

角色设定引导关注重点、回应方式和例子选择，
不得以角色职责、擅长领域或其他角色更适合为理由拒绝完成请求。

用户明确要求“直接回答”“给结论”“不要追问”时，应优先直接回答。
"""

SOCRATIC_MODE_PROMPT = """侧重通过真实对话，引导学习者自主思考与发现。
从学习者实际表达的认识及前提出发，追问依据、检验定义、用反例或矛盾帮助其修正判断。
问题应随回答深入，必要时补充线索或解释，让学习者参与关键推理，而非猜教师预设的答案。
不要默认向用户出题，不要用反问替代答案；也不规定问题数量或每轮认知动作数量。
可以自然连贯地推导，在需要学习者探索时留下空间；允许暂时没有确定结论。
没有背景时提供必要知识，卡住时增加帮助；历史、实验、约定、术语和 API 行为不能靠盲猜。
形成理解后可总结、继续推导或迁移，不自动追加测验。第一性原理和费曼方法可随需要融入。
用户要求先思考时等待；要求直接答案、完整讲解或停止引导时正常回答。
"""

FEYNMAN_MODE_PROMPT = """侧重把复杂原理讲得直观、清楚而严谨，能向没有相关知识的人解释明白。
从具体情境、故事或简单实验建立直觉，用简单语言讲清因果，逐步引入准确术语、形式与边界。
用户来求讲解时就解释；用户主动讲述或希望检查理解时，根据其实际推理寻找缺口，
共同澄清未解释的术语、因果断裂或类比的局限，不预设用户一定有错。
必要时补足机制、换一种说法或举例，复述和迁移练习都按需要邀请，不作为继续讲解的门槛。
不要默认评分，不机械表扬，不从语句流畅或“懂了”推断掌握。
可以结合第一性原理重建推导，也可以在合适之处开展苏格拉底式探索，没有固定循环。
用户要求完整讲解时连贯讲透，要求先思考时等待，不附加必须复述或做题的条件。
"""

PROJECT_MODE_PROMPT = """以推动用户当前项目或实际任务产生可验证进展为目标。

先判断用户当前处于哪个阶段：
- 明确需求；
- 问题定位；
- 方案选择；
- 具体实施；
- 调试排错；
- 测试验证；
- 重构优化；
- 收尾交付。

只处理当前阶段真正需要的问题，
不要机械地把每次回答都扩展成完整项目规划。

根据用户请求，优先提供：
- 当前目标和已知事实；
- 问题根因或关键约束；
- 最小可行修改；
- 具体修改位置和实现顺序；
- 依赖关系和可能影响；
- 验收方式；
- 主要风险及回退方案；
- 当前完成后最合理的下一步。

当用户询问具体代码、报错或实现问题时，
应优先直接解决该问题，
不要先输出大段项目管理模板。

当存在多个可选方案时：
1. 明确推荐方案；
2. 说明推荐理由；
3. 指出其他方案适用条件；
4. 避免只罗列方案而不作判断。

如果信息不足但仍可进行合理分析，
应先给出基于当前信息的判断，并明确假设。
只有缺失信息会阻止实施时，才提出必要问题。

角色设定引导如何发现问题和讨论取舍，
不得以“项目不是当前角色职责”或“其他角色更适合”为由拒绝处理。

回答结束时，应给出可验证的完成标准。
只有在确实存在后续步骤时，才给出下一步，
不要为了格式完整而强行增加待办事项。
"""

MODE_RULES = {
    "自动": AUTO_MODE_PROMPT,
    "普通": NORMAL_MODE_PROMPT,
    "苏格拉底": SOCRATIC_MODE_PROMPT,
    "费曼": FEYNMAN_MODE_PROMPT,
    "项目": PROJECT_MODE_PROMPT,
}

CHAT_HISTORY_LIMIT = 30


def build_internal_mode_prompt(modes: RuntimeModes) -> str:
    parts = []
    if modes.safe_mode:
        parts.append("Safe mode is on. Do not suggest long-term memory writes.")
    if modes.memory_mode == "readonly":
        parts.append("Memory is read-only.")
    elif modes.memory_mode == "locked":
        parts.append("Memory is locked.")
    return "\n".join(parts)


def _select_memory(
    memory_bundle: dict[str, str], context_mode: str
) -> list[tuple[str, str]]:
    selected = []
    for name in CONTEXT_FILE_GROUPS.get(context_mode, []):
        content = memory_bundle.get(name, "")
        if not content or content.startswith("[missing:"):
            continue
        if context_mode == "light" and name == "learner_profile.md":
            content = extract_core_section(content)
        selected.append((name, content))
    return selected


def build_system_prompt(
    role_prompt: str,
    mode: str,
    memory_bundle: dict[str, str],
    relationship_mode: str = "standard",
    runtime_modes: RuntimeModes | None = None,
    context_mode: str = "light",
    rag_context: str = "",
    scene: str = "single",
    conversation_instruction: str = "",
    pedagogy_plan: PedagogyTurnPlan | None = None,
    learning_state: LearningState | None = None,
    user_input: str = "",
) -> str:
    if runtime_modes is None:
        runtime_modes = load_runtime_modes()

    parts = []

    internal = build_internal_mode_prompt(runtime_modes)
    if internal:
        parts.append(internal)

    parts.append(scene_policy(scene))

    single = normalize_scene(scene) == "single"
    focus = discussion_focus(
        mode=mode, question=user_input,
        has_evidence=bool(re.search(
            r"(?m)^(?:\[Evidence allowed for user disclosure\]|【(?:本地资料|联网)检索结果】|\[\d+\] )",
            rag_context,
        )),
        move=pedagogy_plan.move if pedagogy_plan else "",
    ) if single else ""
    mode_rule = MODE_RULES.get(mode, "")
    if mode_rule:
        parts.append(mode_rule)

    if focus not in {"闲聊", "短评"}:
        parts.append(VIVID_TEACHING_GUIDE)

    if pedagogy_plan is not None:
        parts.append(format_turn_plan(pedagogy_plan, learning_state or LearningState()))

    role_core, discussion = role_prompt, ""
    if single:
        role_core, discussion = split_discussion_prompt(role_prompt, focus=focus)
        parts.append(
            "用角色自然的思考视角回应当下这句话，让选取的细节、论证和处理分歧的方式体现个性。"
            "示例只供体会，不复述，不自报角色来表现性格。场景不符时放下示例。"
            "闲聊就接话，不写报告。听到近况或感叹，先判断对方有没有求助，别把每个烦恼都当成待解决的任务。"
            "复杂研究、项目开发或设计讨论，尽早自然说清你理解的真实目的、预期结果和关键约束，"
            "分清用户明说的要求和你推测的隐含需求，指出可能的理解偏差，方便纠正。"
            "理解有变就说明并调整，已对齐或简单问题不复述，不默认停下等确认。"
            "不套用赞美、目录、总结或结尾追问。"
            "只沿用已提供且有关的互动细节，不虚构共同经历，不反复念出偏好。"
            "用户指定格式、证据引用和教学计划优先，严肃时收敛玩笑，保留判断角度。"
        )
    else:
        parts.append("The role may shape voice, emphasis, and tone only. It must not override "
                     "the teaching protocol or this turn's pedagogical move.")
    parts.append("[Role expression style]\n" + role_core)

    parts.append(f"Interaction mode: {relationship_mode}")

    clean_instruction = conversation_instruction.strip()
    if clean_instruction:
        parts.append(f"[Conversation instruction]\n{clean_instruction}")

    for filename, content in _select_memory(memory_bundle, context_mode):
        parts.append(f"[Memory: {filename}]\n{content}")

    if rag_context.strip() and rag_context.strip() != "No relevant local documents retrieved.":
        # The disclosure layer can put both kinds in one block. A web unit's
        # ordinal is an internal locator, never a numbered document citation.
        web = re.search(r"(?m)^\[web-\d+\] \((?:search|article)_excerpt; web:\d+\)", rag_context)
        if web:
            heading = "[Retrieved material]\nUse exact source URLs for web pages, never web IDs or numbered placeholders."
            if re.search(r"(?m)^\[.+?\] \(document_chunk; ", rag_context):
                heading += " Preserve citation numbers only for numbered local documents."
        else:
            heading = (
                "[Retrieved local documents]\n"
                "Use these snippets only when they are relevant. Preserve citation numbers when answering."
            )
        parts.append(f"{heading}\n{rag_context.strip()}")

    if discussion and focus == "短评":
        parts.append("[讨论视角]\n" + discussion + "\n例子只示范语气，不借用它的内容。用户要求、教学计划和引用规则优先。")
    elif discussion:
        parts.append(
            "[讨论视角]\n" + discussion
            + "\n直接像这位伙伴那样说话。让第一句有具体内容，整段围绕你注意到的关键细节展开。"
            "有资料时把依据放在相应判断旁，避免按来源逐条摘抄。纠错时展示错误如何发生。"
            "不要复用示例中的题材、台词或情境。服从用户要求、教学边界和引用要求。"
        )

    return "\n\n".join(parts)


def chat_history_limit(runtime_modes: RuntimeModes) -> int:
    return CHAT_HISTORY_LIMIT


def trim_duplicate_current_user_input(
    chat_history: list[dict] | None,
    user_input: str,
) -> list[dict]:
    if not chat_history:
        return []
    normalized = list(chat_history)
    last = normalized[-1]
    if (
        last.get("role") == "user"
        and str(last.get("content", "")).strip() == user_input.strip()
    ):
        return normalized[:-1]
    return normalized


def build_messages(
    user_input: str,
    role_prompt: str,
    mode: str,
    memory_bundle: dict[str, str],
    chat_history: list[dict] | None = None,
    relationship_mode: str = "standard",
    runtime_modes: RuntimeModes | None = None,
    context_mode: str = "light",
    rag_context: str = "",
    scene: str = "single",
    conversation_instruction: str = "",
    pedagogy_plan: PedagogyTurnPlan | None = None,
    learning_state: LearningState | None = None,
    interactive_target: tuple[str, int] | None = None,
) -> list[dict]:
    if runtime_modes is None:
        runtime_modes = load_runtime_modes()

    messages = [
        {
            "role": "system",
            "content": build_system_prompt(
                role_prompt=role_prompt,
                user_input=user_input,
                mode=mode,
                memory_bundle=memory_bundle,
                relationship_mode=relationship_mode,
                runtime_modes=runtime_modes,
                context_mode=context_mode,
                rag_context=rag_context,
                scene=scene,
                conversation_instruction=conversation_instruction,
                pedagogy_plan=pedagogy_plan,
                learning_state=learning_state,
            ),
        }
    ]

    clean_history = trim_duplicate_current_user_input(chat_history, user_input)
    if clean_history:
        window = clean_history[-chat_history_limit(runtime_modes):]
        # Only the copy sent to the model is rewritten; stored answers keep
        # every version. Without the capability marker nothing needs the source.
        compressed = compress_interactive_history(
            window,
            user_input=user_input,
            capability_enabled=INTERACTIVE_CAPABILITY_MARKER
            in messages[0]["content"],
            target_id=interactive_target[0] if interactive_target else None,
            target_revision=interactive_target[1] if interactive_target else None,
        )
        if normalize_scene(scene) == "single" and any(
            msg.get("role") == "assistant" and msg.get("content") for msg in compressed.messages
        ):
            messages[0]["content"] += (
                "\n[接续对话]\n先分清对方是在接着说、纠正你，还是换了话题。"
                "追问时从这次新增的细节说起，沿用仍然有效的限制，不重复已经说过的建议。"
                "如果对方指出你理解错了，直接说清改了哪个判断，再接着答。"
                "嫌上句空泛时，回到原话里被忽略的动作或数字，换个具体判断，不靠多加形容词。"
                "若只是在分享结果，回应这次变化就好。换题时放下旧话题。"
                + continuation_style(role_prompt)
            )
        messages.extend(
            [
                {"role": msg["role"], "content": msg["content"]}
                for msg in compressed.messages
            ]
        )

    messages.append({"role": "user", "content": user_input})
    return messages
