"""Reader adequacy classification independent of provider or transport."""

from __future__ import annotations

from typing import Any

import pytest

from src.web.research.read_adequacy import (
    SHORT_CHAR_THRESHOLD,
    classify_reader_result,
    classify_read_outcome,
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


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (None, "failed"),
        ({"ok": False, "content": "partial text"}, "failed"),
        ({"ok": True, "content": "  "}, "empty"),
        ({"ok": True, "content": "short but valid"}, "usable"),
        ({"ok": True, "content": "Please enable JavaScript to continue"}, "unusable"),
        ({"ok": True, "content": "Checking your browser before access"}, "unusable"),
        ({"ok": True, "content": "valid text", "answer_eligible": False}, "unusable"),
        ({"ok": True, "content": "valid text", "read_usable": False}, "unusable"),
        ({"ok": True, "readme": "short repository description"}, "usable"),
        ({"ok": True, "kind": "video_transcript", "content": "discussion of CAPTCHA"}, "usable"),
    ],
)
def test_read_outcome_evidence_boundary(payload, expected) -> None:
    assert classify_read_outcome(payload) == expected
