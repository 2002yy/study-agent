from __future__ import annotations

ROLE_LABELS = {
    "auto": "自动",
    "march7": "三月七",
    "keqing": "刻晴",
    "nahida": "纳西妲",
    "firefly": "流萤",
    "dafeiyu": "大肥鱼",
}

ROLE_ICONS = {
    "auto": "🎭",
    "march7": "🌸",
    "keqing": "⚡",
    "nahida": "🍃",
    "firefly": "🦋",
    "dafeiyu": "🐳",
}

MODE_LABELS = {
    "auto": "自动",
    "普通": "普通",
    "苏格拉底": "苏格拉底",
    "费曼": "费曼",
    "项目": "项目",
}

MODE_ICONS = {
    "auto": "🧭",
    "普通": "💬",
    "苏格拉底": "❓",
    "费曼": "🧠",
    "项目": "🛠",
}

MODEL_LABELS = {"auto": "自动", "flash": "Flash（快速）", "pro": "Pro（高质量）"}

MODEL_ICONS = {"auto": "🧩", "flash": "⚡", "pro": "💎"}

PERF_LABELS = {"fast": "快速", "standard": "标准", "deep": "深度"}

PERF_ICONS = {"fast": "🚀", "standard": "🎯", "deep": "🔍"}

ATMOS_LABELS = {"standard": "自然", "warm": "温和", "close": "贴近"}

ATMOS_ICONS = {"standard": "🌿", "warm": "☀️", "close": "💞"}

ENTRY_LABELS = {"wechat": "微信群", "single": "单人主讲"}

ENTRY_ICONS = {"wechat": "👥", "single": "🧑‍🏫"}

WECHAT_MODE_LABELS = {
    "unread_feedback": "未读反馈",
    "first_user_join": "首次进群",
    "interactive_group": "互动群聊",
}

WECHAT_MODE_ICONS = {
    "unread_feedback": "📨",
    "first_user_join": "✨",
    "interactive_group": "🗨️",
}

ROLE_OPTIONS = list(ROLE_LABELS)
MODE_OPTIONS = ["auto", "普通", "苏格拉底", "费曼", "项目"]
FLASH_MODEL_ID = "deepseek-flash"
# Accept legacy settings on input only.
MODEL_OPTIONS = ["auto", "flash", "pro"]
PERFORMANCE_OPTIONS = ["fast", "standard", "deep"]
ENTRY_OPTIONS = ["wechat", "single"]
ATMOS_OPTIONS = ["standard", "warm", "close"]
