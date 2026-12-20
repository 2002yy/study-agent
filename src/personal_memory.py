"""Short user-authored facts. Read only in policy-approved single chat."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from pathlib import Path

from src import memory

MAX_NOTES = 40


def note_path() -> Path:
    return memory.MEMORY_DIR / "conversation_notes.md"


def clean_note(topic: str, text: str) -> tuple[str, str]:
    topic, text = topic.strip(), text.strip()
    if not (2 <= len(topic) <= 32 and 1 <= len(text) <= 240):
        raise ValueError("话题需 2–32 字，记忆需 1–240 字。")
    if "：" in topic or not any(c.isalnum() for c in topic):
        raise ValueError("请用具体词语作话题，不含中文冒号。")
    if any(unicodedata.category(c) in {"Cc", "Cf", "Zl", "Zp"} for c in topic + text):
        raise ValueError("请写成单行，去掉不可见字符。")
    return topic, text


def read_notes() -> tuple[str, dict[str, str]]:
    path = note_path()
    if path.is_symlink():
        raise ValueError("不支持链接文件。")
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        data = b""
    notes: dict[str, str] = {}
    for line in data.decode("utf-8").splitlines():
        topic, separator, text = line.removeprefix("- ").partition("：")
        if not line.startswith("- ") or not separator or len(notes) >= MAX_NOTES:
            raise ValueError("记忆文件有未识别的内容，已停止读取。")
        topic, text = clean_note(topic, text)
        if any(key.casefold() == topic.casefold() for key in notes):
            raise ValueError("话题重复，已停止读取。")
        notes[topic] = text
    return hashlib.sha256(data).hexdigest(), notes


def recall_notes(question: str) -> list[tuple[str, str]]:
    # Never match against earlier answers, web excerpts, quoted messages or code.
    direct = question.split("\n\n以下是我", 1)[0].split("\x60\x60\x60", 1)[0]
    direct = "\n".join(line for line in direct.splitlines() if not line.lstrip().startswith(">"))
    if not direct.strip():
        return []
    try:
        _, notes = read_notes()
    except (OSError, ValueError):
        return []
    matches = []
    for topic, text in notes.items():
        literal = re.escape(topic)
        if topic[0].isascii() and topic[0].isalnum():
            literal = r"(?<![a-z0-9_])" + literal
        if topic[-1].isascii() and topic[-1].isalnum():
            literal += r"(?![a-z0-9_])"
        if re.search(literal, direct, re.IGNORECASE):
            matches.append((topic, text))
    return sorted(matches, key=lambda pair: -len(pair[0]))[:2]
