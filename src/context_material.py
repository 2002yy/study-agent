"""Plan transient model input. No reads of unselected files or network calls."""

from __future__ import annotations

import os
from typing import Any

from src.performance_budget import FLASH_MAX_OUTPUT_TOKENS, chat_max_tokens

# Flash advertises 1M shared tokens. Use conservative serialized characters
# for planning, just as the spend guard does. The wire reservation still rules.
FLASH_CONTEXT = 1_000_000
GAP = "\n【中间已省略】\n"


def input_room(
    *, occupied: object = "", reserve_cny: float = 0.0, following: tuple[object, ...] = (),
    thinking_writer: bool = False,
) -> int | None:
    """Available Flash input, accounting for the answer and current balance."""
    if os.getenv("LLM_PROVIDER_PROFILE", "").strip().lower() != "deepseek":
        return None
    from src.llm_spend_guard import remaining_budget_cny, reservation_cny, serialized_request_chars
    from src.web.semantic_admission import TRANSPORT_REQUEST_OVERHEAD_CHARS

    room = FLASH_CONTEXT - FLASH_MAX_OUTPUT_TOKENS
    overhead = serialized_request_chars(occupied) + TRANSPORT_REQUEST_OVERHEAD_CHARS
    remaining = remaining_budget_cny()
    if remaining is not None:
        # Keep a useful output allowance even when a full window is unaffordable.
        # Reasoning and prose share the output window. Plan a share for each,
        # leaving at least half for input. The final send reprices the actual prompt.
        output = chat_max_tokens("deep") * (2 if thinking_writer else 1)
        fixed = reservation_cny(prompt_chars=0, max_tokens=output, attempts=1)
        per_million = reservation_cny(prompt_chars=1_000_000, max_tokens=output, attempts=1) - fixed
        if per_million > 0:
            available = max(0.0, remaining - reserve_cny)
            # Research with a separate answer reserve and the thinking writer
            # both need their instructions and tools before any excerpt fits.
            flexible = available
            if thinking_writer or reserve_cny > 0:
                flexible = max(0.0, available - overhead * per_million / 1_000_000)
            affordable = (available - min(flexible / 2, fixed)) * 1_000_000 / per_million
            room = min(room, max(0, int(affordable)))
    room = max(0, room - overhead)
    # An earlier block must not crowd out later files, caveats or a continuation.
    other = [part for part in following if part]
    share = room // (len(other) + 1)
    return room - sum(min(share, serialized_request_chars(part)) for part in other)


def excerpt(text: str, limit: int, question: str = "") -> str:
    """Keep literal text at both ends and a question-bearing middle window."""
    if len(text) <= limit:
        return text
    if limit < 2 * len(GAP) + 6:
        return text[:max(0, limit)]
    available = limit - 2 * len(GAP)
    edge = available // 4
    middle = available - 2 * edge
    center = len(text) // 2
    if question:
        from src.web.link_discovery import question_terms

        # Bound matching work even for a pasted codebase or a very long query.
        terms = sorted(question_terms(question[:2048]), key=lambda t: (-len(t), t))
        lower = text.lower()
        for term in terms[:32]:
            match = lower.find(term, edge, len(text) - edge)
            if match >= 0:
                center = match + len(term) // 2
                break
    start = max(edge, min(center - middle // 2, len(text) - edge - middle))
    return GAP.join((text[:edge], text[start:start + middle], text[-edge:]))


def select_material(
    items: list[dict[str, Any]], *, question: str, total: int,
    per_file: int | None = None, room: int | None = None,
) -> list[dict[str, Any]]:
    """Return bounded copies. Short files give their surplus to longer ones."""
    from src.web.answer_evidence import _water_fill

    valid = []
    bodies = []
    for item in items:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or item.get("description") or "").strip()
        if text:
            valid.append(item)
            bodies.append(text)
    lengths = [min(len(text), per_file if per_file is not None else total) for text in bodies]
    limits = _water_fill(lengths, total)
    excerpts = [excerpt(text, limit, question) for text, limit in zip(bodies, limits)]
    if room is not None and excerpts:
        from src.llm_spend_guard import serialized_request_chars

        shares = _water_fill([serialized_request_chars(text) for text in excerpts], room)
        excerpts = [fit_text(text, share, question) for text, share in zip(excerpts, shares)]
    selected = []
    for item, text, clipped in zip(valid, bodies, excerpts):
        selected.append({
            **item, "text": clipped,
            "truncated": bool(item.get("truncated")) or clipped != text,
        })
    return selected


def fit_text(text: str, room: int | None, question: str = "") -> str:
    """Fit a single block in serialized space, preserving the ending."""
    if room is None or not text:
        return text
    from src.llm_spend_guard import serialized_request_chars

    if serialized_request_chars(text) > room:
        low, high = 0, len(text)
        while low < high:
            mid = (low + high + 1) // 2
            if serialized_request_chars(excerpt(text, mid, question)) <= room:
                low = mid
            else:
                high = mid - 1
        return excerpt(text, low, question)
    return text
