"""长期记忆写入统一入口。

写入层级：
  application service → memory_writer → safe_writer → 文件
  runtime settings API → mode_manager._write_keyvalue → 状态文件

所有 memory/ 和 logs/ 下的正式写入都通过本模块，附带权限检查。
"""

import time
from pathlib import Path
from src.safe_writer import safe_write_text, append_text_safely
from src.mode_manager import load_runtime_modes, is_memory_write_allowed
from src.task_events import TaskEventCallback, emit_task_event

ROOT = Path(__file__).resolve().parent.parent

MEMORY_TARGETS = {
    "index": ROOT / "memory" / "index.md",
    "summary": ROOT / "memory" / "summary.md",
    "archive_summary": ROOT / "memory" / "archive_summary.md",
    "progress": ROOT / "memory" / "progress.md",
    "current_focus": ROOT / "memory" / "current_focus.md",
    "learner_profile": ROOT / "memory" / "learner_profile.md",
    "project_context": ROOT / "memory" / "project_context.md",
    "revision_notes": ROOT / "logs" / "revision_notes.md",
    "session_archive": ROOT / "logs" / "session_archive.md",
}


def _check_write_permission() -> str | None:
    modes = load_runtime_modes()
    if not is_memory_write_allowed(modes):
        if modes.safe_mode:
            return "安全模式，禁止写入"
        return f"不允许写入 (mode={modes.memory_mode})"
    return None


def write_current_focus(
    content: str,
    event_callback: TaskEventCallback | None = None,
) -> str:
    started_at = time.perf_counter()
    emit_task_event(
        event_callback,
        "memory_write",
        "started",
        data={"target": "current_focus"},
        started_at=started_at,
    )
    err = _check_write_permission()
    if err:
        emit_task_event(
            event_callback,
            "memory_write",
            "failed",
            message=err,
            data={"target": "current_focus"},
            started_at=started_at,
        )
        return f"[{err}]"
    safe_write_text(MEMORY_TARGETS["current_focus"], content + "\n")
    emit_task_event(
        event_callback,
        "memory_write",
        "completed",
        data={"target": "current_focus", "path": str(MEMORY_TARGETS["current_focus"])},
        started_at=started_at,
    )
    return str(MEMORY_TARGETS["current_focus"])


def append_memory(
    target: str,
    content: str,
    *,
    learner_pending: bool = False,
    event_callback: TaskEventCallback | None = None,
) -> str:
    started_at = time.perf_counter()
    emit_task_event(
        event_callback,
        "memory_write",
        "started",
        data={"target": target, "learner_pending": learner_pending},
        started_at=started_at,
    )
    err = _check_write_permission()
    if err:
        emit_task_event(
            event_callback,
            "memory_write",
            "failed",
            message=err,
            data={"target": target},
            started_at=started_at,
        )
        return f"[{err}]"
    file = MEMORY_TARGETS.get(target)
    if not file:
        emit_task_event(
            event_callback,
            "memory_write",
            "failed",
            message="unknown_target",
            data={"target": target},
            started_at=started_at,
        )
        return f"[未知目标: {target}]"
    if learner_pending:
        content = f"### 待确认观察\n\n{content}"
    else:
        content = f"## 课后更新\n\n{content}"
    append_text_safely(file, content)
    emit_task_event(
        event_callback,
        "memory_write",
        "completed",
        data={"target": target, "path": str(file)},
        started_at=started_at,
    )
    return str(file)


def change_personal_note(
    revision: str, original: str | None, replacement: tuple[str, str] | None,
) -> None:
    """Caller serializes the revision check and replacement across workers."""
    from src.personal_memory import MAX_NOTES, clean_note, note_path, read_notes

    error = _check_write_permission()
    if error:
        raise PermissionError(error)
    current, notes = read_notes()
    if current != revision or (original is not None and original not in notes):
        raise FileExistsError("记忆已变化，请刷新后再操作。")
    if original is not None:
        del notes[original]
    if replacement is not None:
        topic, text = clean_note(*replacement)
        if any(key.casefold() == topic.casefold() for key in notes):
            raise ValueError("已有相同话题，请编辑原记忆。")
        if len(notes) >= MAX_NOTES:
            raise ValueError("已保存 40 条，请先整理已有记忆。")
        notes = {topic: text, **notes}
    elif original is None:
        raise ValueError("请指定要删除的记忆。")
    safe_write_text(note_path(), "".join(f"- {key}：{value}\n" for key, value in notes.items()))
