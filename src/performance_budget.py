from __future__ import annotations

from typing import Any
import re

from src.interactive_history import INTERACTIVE_CAPABILITY_MARKER


def normalize_performance_mode(mode: str | None) -> str:
    if mode in {"fast", "standard", "deep"}:
        return mode
    return "standard"


# DeepSeek Flash API maximum, including reasoning. The provider also enforces
# the shared context window. Keep internal cost estimates separate from it.
FLASH_MAX_OUTPUT_TOKENS = 393_216


def flash_output_tokens(
    remaining_cny: float | None, prompt_chars: int, *, attempts: int = 1, complete_request: bool = False,
) -> int:
    """Offer the model its full window within the caller's spending authority.

    This is a sizing hint only. The transport still reserves the exact request
    atomically and refuses a send if even the minimum cannot be afforded.
    """
    if remaining_cny is None:
        return FLASH_MAX_OUTPUT_TOKENS
    from src.llm_spend_guard import reservation_cny
    from src.web.semantic_admission import TRANSPORT_REQUEST_OVERHEAD_CHARS

    size = prompt_chars if complete_request else prompt_chars + TRANSPORT_REQUEST_OVERHEAD_CHARS

    def cost(tokens: int) -> float:
        return reservation_cny(
            prompt_chars=size,
            max_tokens=tokens, attempts=attempts,
        )

    low, high = 1, FLASH_MAX_OUTPUT_TOKENS
    while low < high:
        mid = (low + high + 1) // 2
        if cost(mid) <= remaining_cny:
            low = mid
        else:
            high = mid - 1
    return low


def chat_max_tokens(mode: str | None) -> int:
    # Fallback for other providers and a planning estimate for answer reserves.
    if normalize_performance_mode(mode) == "deep":
        return 16384
    return 8192


def interactive_reply_budget(
    default: int, messages: list[dict[str, Any]], user_input: str | None = None
) -> dict[str, Any]:
    """Select a bounded output size from this request, without a classifier call.

    Capability alone is not intent. This is a conservative initial policy, not
    a claim of optimal token sizes or semantic understanding of every request.
    """
    enabled = any(
        message.get("role") == "system"
        and INTERACTIVE_CAPABILITY_MARKER in str(message.get("content", ""))
        for message in messages
    )
    current = (
        user_input
        if user_input is not None
        else next(
            (
                str(m.get("content", ""))
                for m in reversed(messages)
                if m.get("role") == "user"
            ),
            "",
        )
    )
    text = current.lower()
    previous = next(
        (
            str(m.get("content", ""))
            for m in reversed(messages)
            if m.get("role") == "assistant"
        ),
        "",
    )
    existing = bool(
        re.search(
            r'```study-ui\s*\{[\s\S]{0,96000}?"type"\s*:\s*"interactive"', previous
        )
    )
    text_only = bool(
        re.search(
            r"(不要|不用|无需).{0,8}(界面|交互|图表|可视化)|只(用|要)?文字|text.only|no (ui|interactive)",
            text,
        )
    )
    explanation = bool(
        re.match(
            r"\s*(请|please )?(解释|为什么|如何|怎么|什么是|explain|how (to|does)|what is)",
            text,
        )
    )
    create = bool(
        re.search(
            r"(制作|生成|做|创建|构建|设计|实现|画|给我|想要|需要|提供|展示|演示|build|create|make|generate|show|give me).{0,45}(界面|交互|画布|图表|可视化|模拟器|仪表盘|canvas|svg|html|interactive|dashboard)",
            text,
        )
    )
    explore = bool(
        re.search(r"(让我|我想|可以|能否).{0,12}(拖动|调节|逐步运行|逐行执行)", text)
    )
    if re.search(r"(并|再|同时|and).{0,6}(做|制作|生成|create|build)", text):
        explanation = False
    modify = existing and bool(
        re.search(
            r"修改|调整|增加|添加|改成|改为|修复|重做|继续|完整版本|重新生成|按钮|滑块|change|modify|add|fix|continue",
            text,
        )
    )
    kind = "text"
    if enabled and not text_only and not explanation and (modify or create or explore):
        kind = "interactive"
    ceiling = 16384 if kind == "interactive" else default
    return {
        "kind": kind,
        "max_tokens": max(default, ceiling),
        "capability_enabled": enabled,
    }


def wechat_history_lines(mode: str | None) -> int:
    mode = normalize_performance_mode(mode)
    return {
        "fast": 16,
        "standard": 28,
        "deep": 40,
    }[mode]


def wechat_reply_max_tokens(mode: str | None) -> int:
    mode = normalize_performance_mode(mode)
    return {
        "fast": 520,
        "standard": 760,
        "deep": 1050,
    }[mode]


def wechat_opening_max_tokens(mode: str | None) -> int:
    mode = normalize_performance_mode(mode)
    return {
        "fast": 420,
        "standard": 620,
        "deep": 850,
    }[mode]


def news_digest_max_tokens(mode: str | None) -> int:
    mode = normalize_performance_mode(mode)
    return {
        "fast": 650,
        "standard": 950,
        "deep": 1300,
    }[mode]


def news_discussion_max_tokens(mode: str | None) -> int:
    mode = normalize_performance_mode(mode)
    return {
        "fast": 520,
        "standard": 760,
        "deep": 1000,
    }[mode]
