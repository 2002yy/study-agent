"""A single read must end inside its own budget, extraction included.

The 2026-11-29 T1 run spent 1178 seconds on one patent PDF: the download had a
timeout, the pypdf extraction that followed did not. These tests cover the
budget that was missing.
"""

from __future__ import annotations

import time
from types import SimpleNamespace

import pypdf

from src.news import raw_content
from src.news.article_fetcher import fetch_article_read_result


def _slow_page(index: int, seconds: float):
    def extract() -> str:
        time.sleep(seconds)
        return (f"page text {index} " * 20).strip()

    return SimpleNamespace(extract_text=extract)


class _SlowPages(list):
    def __init__(self, count: int, seconds_per_page: float) -> None:
        super().__init__(
            _slow_page(index, seconds_per_page) for index in range(count)
        )


class _FakeReader:
    def __init__(self, _data) -> None:
        self.pages = _SlowPages(20, 0.08)
        self.metadata = SimpleNamespace(title="Patent")


def test_pdf_text_stops_at_the_deadline_and_keeps_what_it_read(monkeypatch):
    monkeypatch.setattr(pypdf, "PdfReader", _FakeReader)

    started = time.monotonic()
    text = raw_content.pdf_text(b"pdf", deadline=time.monotonic() + 0.2)
    elapsed = time.monotonic() - started

    assert elapsed < 1.0
    assert text.startswith("[pdf] 20 pages")
    assert "[page 1]" in text
    assert "stopped at the read budget" in text
    # It stopped early instead of walking all twenty pages.
    assert "[page 20]" not in text


def test_pdf_text_stops_when_the_character_budget_is_reached(monkeypatch):
    monkeypatch.setattr(pypdf, "PdfReader", _FakeReader)

    text = raw_content.pdf_text(b"pdf", max_chars=500, deadline=None)

    assert "[page 1]" in text
    assert "[page 3]" not in text
    assert "stopped at the read budget" in text


def test_pdf_text_without_a_deadline_still_reads_every_page(monkeypatch):
    class _InstantReader(_FakeReader):
        def __init__(self, _data) -> None:
            self.pages = [SimpleNamespace(extract_text=lambda i=i: f"text {i}") for i in range(3)]
            self.metadata = SimpleNamespace(title="")

    monkeypatch.setattr(pypdf, "PdfReader", _InstantReader)

    text = raw_content.pdf_text(b"pdf")

    assert "extracted 3" in text
    assert "stopped at the read budget" not in text


def test_article_read_reports_pdf_parse_timeout_instead_of_hanging(monkeypatch):
    monkeypatch.setattr(
        "src.news.article_fetcher._fetch_binary_payload",
        lambda url, timeout=8, max_bytes=0: (b"pdf-bytes", url, "application/pdf", ""),
    )

    def _slow_parse(data, max_chars=0, max_pages=20, deadline=None):
        time.sleep(0.3)
        assert deadline is not None, "the parser must receive the read deadline"
        assert time.monotonic() >= deadline
        return ""

    monkeypatch.setattr(
        "src.news.article_fetcher.raw_content.pdf_text", _slow_parse
    )

    result = fetch_article_read_result(
        "https://example.com/paper.pdf",
        timeout=60,
        max_chars=4000,
        deadline=time.monotonic() + 0.05,
    )

    assert result.ok is False
    assert result.reason == "pdf_parse_timeout"
