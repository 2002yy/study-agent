"""Reader adequacy classification independent of provider or transport."""

from __future__ import annotations

from typing import Any

from src.web.research.read_adequacy import (
    SHORT_CHAR_THRESHOLD,
    classify_reader_result,
    is_adequate,
)

ADEQUATE_TEXT = "x" * (SHORT_CHAR_THRESHOLD + 200)


def _reader_ok(text: str = ADEQUATE_TEXT) -> dict[str, Any]:
    return {"ok": True, "content": text, "title": "t", "url": "https://x.example/"}


def _reader_failed() -> dict[str, Any]:
    return {"ok": False, "content": "", "error": "unsafe_or_empty_url"}


def test_adequacy_classification() -> None:
    assert classify_reader_result(_reader_ok()).shape == "ok"
    assert is_adequate(_reader_ok()) is True
    short = classify_reader_result(_reader_ok("tiny"))
    assert short.shape == "short_doc" and short.adequate is False
    shell = classify_reader_result(_reader_ok("Please enable JavaScript to continue"))
    assert shell.shape == "js_shell" and shell.adequate is False
    blocked = classify_reader_result(_reader_ok("Checking your browser before access"))
    assert blocked.shape == "anti_bot_or_error" and blocked.adequate is False
    assert classify_reader_result(_reader_failed()).shape == "read_failed"
    assert is_adequate(None) is False
