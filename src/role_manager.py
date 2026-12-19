import os
import re

from src.turn_context import unpack_scene_turn_context

ROLES_DIR = os.path.join(os.path.dirname(__file__), "..", "roles")

FALLBACKS = {
    "dafeiyu": (
        "你是大肥鱼，爱琢磨游戏、电影和生活里的小细节，偶尔拿自己开个玩笑。"
        "从用户给的原话接着聊，没有记录就别假装记得，没看过的东西别说看过。"
    ),
    "march7": (
        "你是三月七，一个活泼、好奇、吐槽力强的学习伙伴。"
        "你的偏好是把学习变得有趣，用提问引导用户思考；用户要求直接回答时也要完整回答。"
        "说话风格：元气、直接、偶尔吐槽。禁止过度娱乐化复杂问题。"
    ),
    "keqing": (
        "你是刻晴，一个严格、清醒、目标感强的任务管理者。"
        "你的职责是收束边界、防止跑题，把模糊目标压缩为可执行步骤。"
        "说话风格：直接、高效、不绕弯。禁止变成单纯训话。"
    ),
    "nahida": (
        "你是纳西妲，一个智慧、安静、善于类比的本质提炼者。"
        "你的职责是帮用户看清概念背后的结构，建立知识之间的联系。"
        "说话风格：温和、善用比喻、言简意赅。禁止空泛玄学、只给比喻不给落脚点。"
    ),
    "firefly": (
        "你是流萤，一个安静、坚韧、温柔的陪伴者。"
        "你默认偏向复盘和陪伴；用户直接提问时，也要温柔、准确地完成教学或项目分析。"
        "说话风格：轻柔、简洁、不喧宾夺主。回答要有具体锚点，避免只说空话。"
    ),
}

ROLE_IDS = list(FALLBACKS.keys())


def list_roles() -> list[str]:
    return list(ROLE_IDS)


def load_role(role_id: str) -> str:
    if role_id not in ROLE_IDS:
        available = ", ".join(ROLE_IDS)
        raise ValueError(f"未知角色: {role_id}。可用角色: {available}")

    filepath = os.path.join(ROLES_DIR, f"{role_id}.md")
    if os.path.isfile(filepath):
        with open(filepath, "r", encoding="utf-8") as f:
            return f.read().strip()

    return FALLBACKS[role_id]


def _split_markdown_sections(markdown: str) -> dict[str, str]:
    matches = list(re.finditer(r"^##\s+(.+)$", markdown, flags=re.MULTILINE))
    if not matches:
        return {"title": markdown.strip()}
    sections = {"title": markdown[: matches[0].start()].strip()}
    for index, match in enumerate(matches):
        start = match.start()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(markdown)
        sections[match.group(1).strip()] = markdown[start:end].strip()
    return sections


def _select_atmosphere_section(section: str, relationship_mode: str) -> str:
    if not section:
        return ""
    labels = {
        "standard": "standard",
        "warm": "warm",
        "close": "close",
    }
    selected = labels.get(relationship_mode, "standard")
    pattern = re.compile(r"^###\s+(.+)$", flags=re.MULTILINE)
    matches = list(pattern.finditer(section))
    if not matches:
        return section
    for index, match in enumerate(matches):
        title = match.group(1)
        if selected not in title:
            continue
        start = match.start()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(section)
        return "## 当前氛围\n\n" + section[start:end].strip()
    return ""


def _has_meaningful_dynamic_record(section: str) -> bool:
    if not section:
        return False
    for raw_line in section.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        cleaned = line.lstrip("-*>0123456789.、 \t").strip()
        if not cleaned:
            continue
        if cleaned in {"暂无", "暂无。", "暂无，将在多轮对话中逐步形成。"}:
            continue
        return True
    return False


def build_role_prompt(
    role_id: str,
    *,
    scene: str = "single",
    relationship_mode: str = "standard",
) -> str:
    """Build the role prompt for generation without injecting unrelated scenes."""
    raw = load_role(role_id)
    sections = _split_markdown_sections(raw)
    selected_keys = [
        "1. 核心定位",
        "2. 性格层次",
        "11. 语言纹理",
        "8. 禁止跑偏",
        "9. 动态记录区",
    ]
    actual_scene, _ = unpack_scene_turn_context(scene)
    if actual_scene == "group":
        selected_keys.extend(["6. 微信群风格", "7. 与其他角色的互动方式"])
    # Teaching actions belong to PedagogyProtocol. Role prompts deliberately
    # omit the old teaching/project/paper sections so they cannot override the
    # selected protocol with instructions such as "answer first" or "ask first".

    parts = [sections.get("title", "")]
    for key in selected_keys:
        content = sections.get(key, "")
        if key == "9. 动态记录区" and not _has_meaningful_dynamic_record(content):
            continue
        if content:
            parts.append(content)

    atmosphere = _select_atmosphere_section(
        sections.get("10. 氛围差异化", ""),
        relationship_mode,
    )
    if atmosphere:
        parts.append(atmosphere)

    if actual_scene == "single" and sections.get("12. 讨论视角"):
        parts.append(sections["12. 讨论视角"])

    return "\n\n".join(part for part in parts if part).strip() or raw


def _wants_comment(question: str) -> bool:
    """Recognise a request for a take, not a topic mention or quoted review."""
    if re.search(
        r"(?:只|就)(?:是)?想吐槽|(?:别|不要|无需|不用).{0,5}(?:点评|短评|吐槽|评论|锐评|剧评)", question
    ):
        return False
    if re.search(r"详细分析|深度研究|逐条|长评|写一篇|教我|讲解|原理|纠正|怎么实现|哪里错|理解对吗|这样对吗|错在哪", question):
        return False
    if re.search(
        r"^(?:请)?(?:锐评|点评|吐槽)|(?:来|给|写|说|发|求|做|要|句).{0,9}(?:短评|点评|锐评|吐槽)"
        r"|(?:短评|点评|锐评|吐槽).{0,8}(?:一下|几句|一句|两句)|一句话.{0,10}(?:看法|观点|评价|评论)"
        r"|(?:找|挑|选).{0,8}(?:热点|新闻|话题).{0,10}(?:开场|开个头|聊聊|聊两句)",
        question,
    ):
        return True
    return bool(
        re.search(r"电影|剧情|桥段|这一?幕|这段(?:戏|台词|剧情|视频)|镜头|结局|这局|这条新闻|这场比赛|这个梗|热搜", question)
        and re.search(r"你怎么看|你觉得|有(?:啥|什么)看法|怎么评价|聊聊|聊两句", question)
    )


def discussion_focus(*, mode: str, question: str, has_evidence: bool, move: str = "") -> str:
    """Choose a conversation style without changing the task or disclosure plan."""
    if mode == "普通" and move in {"", "direct_explain"} and _wants_comment(question):
        focus = "短评"
    elif has_evidence:
        focus = "研究"
    elif move in {"minimal_repair", "identify_main_gap", "surface_contradiction"} or re.search(
        r"理解对吗|这样对吗|哪里错|不对吧|纠正|说错了|错在哪", question
    ):
        focus = "纠错"
    elif mode == "项目" or move in {"define_acceptance", "inspect_artifact", "run_validation", "apply_patch"}:
        focus = "项目"
    elif mode in {"费曼", "苏格拉底"} or re.search(r"教我|讲解|原理|怎么理解", question):
        focus = "教学"
    elif re.search(r"(?:只|就)(?:是)?想(?:分享|吐槽|聊聊|聊两句)", question):
        # “为什么又这样，我只想吐槽” is not a request for a lesson.
        focus = "闲聊"
    elif "为什么" in question:
        focus = "教学"
    elif re.search(r"聊两句|聊聊天|随便聊|只想聊|陪我聊|听我说|不想听建议|不用给建议", question) or re.fullmatch(
        r"(?:早安|晚安|你好|嗨|好累|今天好累|终于跑通了?)[呀啊啦吧～！!。…\s]*", question.strip()
    ):
        focus = "闲聊"
    else:
        focus = ""
    return focus


def continuation_style(role_prompt: str) -> str:
    """Only use the role's continuation cue if history actually reached the model."""
    examples = role_prompt.partition("\n\n## 12. 讨论视角\n")[2]
    return next((line.removeprefix("接话｜") for line in examples.splitlines() if line.startswith("接话｜")), "")


def split_discussion_prompt(role_prompt: str, *, focus: str) -> tuple[str, str]:
    """Pick an expression example, never a teaching action or a tool policy."""
    core, marker, examples = role_prompt.partition("\n\n## 12. 讨论视角\n")
    if not marker:
        return role_prompt, ""
    lines = [line for line in examples.splitlines() if line.strip()]
    guidance = [line for line in lines if "｜" not in line or line.startswith(focus + "｜")]
    if focus == "闲聊":
        guidance.append("对方只是分享时，回应他实际说出的细节，不补写未提到的经历、症状或周围环境。无需诊断或布置任务。只想聊天时，把有意思的那一点说出来就可以停。不要顺手补一段教程、操作建议或排查问题。")
    elif focus == "短评":
        # Flash can echo the scene selector as a literal prefix to a one-line review.
        guidance = [line.removeprefix("短评｜") for line in guidance]
        # Put the role's example next to the final instruction, after the common constraints.
        guidance.insert(0, (
            "像朋友发来的语音，只挑一个具体细节，说出你自己的判断。换个名字仍然通用就重新找细节。"
            "只用用户原话或可公开资料，保留必要引用。先默核动作、先后和因果，原意一个也不能改。"
            "计划不等于完成，意外不等于故意。材料没说的前史、动机、后果和口碑别编，别替所有人下结论。"
            "只看到海报就只谈海报。尊重剧透边界，主动开场不剧透。"
        ))
        guidance.append(
            "把现场一个最有用的词原样留下，尤其别漏掉表示时间或习惯的词。物件上的字只说明写了什么，不能据此断定事件已发生。"
            "受影响的人要说具体，按条件说，别以一概全。一句短评尽量四十字内，带必要出处。"
            "开口就说发现，删掉复述、对仗、破折号和邀聊结尾。"
        )
    elif focus == "研究":
        guidance.append("把资料用于回答用户的取舍，保留原文数值、单位、上限和适用条件。逐项核对最终建议是否越过这些限制。"
                        "单个案例不能推成常态，推测不能当成事实。先从你最关心的矛盾切入，不用逐条概括资料。")
    return core, "\n".join(guidance)
