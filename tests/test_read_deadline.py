"""A single read must end inside its own budget, extraction included.

The 2026-11-29 T1 run spent 1178 seconds on one patent PDF: the download had a
timeout, the pypdf extraction that followed did not. These tests cover the
budget that was missing.
"""

from __future__ import annotations

import time
from types import SimpleNamespace

import pypdf
import pytest

from src.news import article_fetcher, raw_content
from src.news.article_fetcher import fetch_article_read_result
from tests.support.dns import install_public_dns


@pytest.fixture(autouse=True)
def _offline_public_dns(monkeypatch):
    install_public_dns(monkeypatch)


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
        return raw_content.PdfTextResult(reason="pdf_parse_timeout")

    monkeypatch.setattr(
        "src.news.article_fetcher.raw_content.extract_pdf_text", _slow_parse
    )

    result = fetch_article_read_result(
        "https://example.com/paper.pdf",
        timeout=60,
        max_chars=4000,
        deadline=time.monotonic() + 0.05,
    )

    assert result.ok is False
    assert result.reason == "pdf_parse_timeout"

def test_a_failed_plain_extraction_is_recovered_by_the_layout_pass(monkeypatch):
    class _LayoutOnlyPage:
        def extract_text(self, *args, **kwargs):
            if kwargs.get("extraction_mode") == "layout":
                return "recovered body " * 20
            raise ValueError("plain extraction failed")

    class _Reader:
        def __init__(self, _data) -> None:
            self.pages = [_LayoutOnlyPage()]
            self.metadata = SimpleNamespace(title="")

    monkeypatch.setattr(pypdf, "PdfReader", _Reader)

    result = raw_content.extract_pdf_text(b"pdf", deadline=time.monotonic() + 1.0)

    assert result.reason == ""
    assert "recovered body" in result.text
    assert result.pages_with_text == 1
    assert result.pages_failed == 0


def test_an_empty_plain_page_is_recovered_by_the_layout_pass(monkeypatch):
    class _Page:
        def extract_text(self, *args, **kwargs):
            if kwargs.get("extraction_mode") == "layout":
                return "layout text"
            return ""

    class _Reader:
        def __init__(self, _data) -> None:
            self.pages = [_Page()]
            self.metadata = SimpleNamespace(title="")

    monkeypatch.setattr(pypdf, "PdfReader", _Reader)

    result = raw_content.extract_pdf_text(b"pdf")

    assert "layout text" in result.text
    assert result.pages_empty == 0


def test_the_recovery_pass_shares_the_read_deadline(monkeypatch):
    layout_calls: list[str] = []

    class _Page:
        def extract_text(self, *args, **kwargs):
            if kwargs.get("extraction_mode") == "layout":
                layout_calls.append("layout")
                return "late recovery"
            time.sleep(0.05)
            return ""

    class _Reader:
        def __init__(self, _data) -> None:
            self.pages = [_Page()]
            self.metadata = SimpleNamespace(title="")

    monkeypatch.setattr(pypdf, "PdfReader", _Reader)

    result = raw_content.extract_pdf_text(b"pdf", deadline=time.monotonic() + 0.01)

    assert layout_calls == []
    assert result.reason == "pdf_parse_timeout"
    assert result.truncated is True


def test_invalid_encrypted_and_scanned_pdfs_are_attributed(monkeypatch):
    class _Invalid:
        def __init__(self, _data) -> None:
            raise ValueError("not a pdf")

    monkeypatch.setattr(pypdf, "PdfReader", _Invalid)
    assert raw_content.extract_pdf_text(b"nope").reason == "pdf_invalid"

    class _Encrypted:
        def __init__(self, _data) -> None:
            self.is_encrypted = True
            self.pages = []

        def decrypt(self, _password) -> int:
            return 0

    monkeypatch.setattr(pypdf, "PdfReader", _Encrypted)
    assert raw_content.extract_pdf_text(b"enc").reason == "pdf_encrypted"

    class _EmptyPage:
        def extract_text(self, *args, **kwargs) -> str:
            return ""

    class _Scanned:
        def __init__(self, _data) -> None:
            self.pages = [_EmptyPage(), _EmptyPage()]
            self.metadata = SimpleNamespace(title="")

    monkeypatch.setattr(pypdf, "PdfReader", _Scanned)
    scanned = raw_content.extract_pdf_text(b"scan")
    assert scanned.reason == "pdf_no_text_layer"
    assert scanned.pages_empty == 2


def test_every_page_raising_is_a_parse_error_not_a_scanned_document(monkeypatch):
    class _BrokenPage:
        def extract_text(self, *args, **kwargs) -> str:
            raise ValueError("broken page")

    class _Reader:
        def __init__(self, _data) -> None:
            self.pages = [_BrokenPage(), _BrokenPage()]
            self.metadata = SimpleNamespace(title="")

    monkeypatch.setattr(pypdf, "PdfReader", _Reader)

    result = raw_content.extract_pdf_text(b"pdf")

    assert result.reason == "pdf_parse_error"
    assert result.pages_failed == 2


def test_truncation_reports_page_coverage_not_only_a_flag(monkeypatch):
    class _Page:
        def extract_text(self, *args, **kwargs) -> str:
            return "text"

    class _Reader:
        def __init__(self, _data) -> None:
            self.pages = [_Page(), _Page(), _Page()]
            self.metadata = SimpleNamespace(title="")

    monkeypatch.setattr(pypdf, "PdfReader", _Reader)

    result = raw_content.extract_pdf_text(b"pdf", max_pages=2)

    assert result.truncated is True
    assert result.total_pages == 3
    assert result.pages_with_text == 2
    assert "only the first 2 pages were parsed" in result.text


def test_a_cached_pdf_read_keeps_its_completeness(monkeypatch):
    article_fetcher._ARTICLE_CACHE.clear()
    monkeypatch.setattr(
        article_fetcher,
        "_fetch_binary_payload",
        lambda url, timeout=8, max_bytes=0: (b"pdf-bytes", url, "application/pdf", ""),
    )
    monkeypatch.setattr(
        article_fetcher.raw_content,
        "extract_pdf_text",
        lambda data, max_chars=0, max_pages=20, deadline=None: raw_content.PdfTextResult(
            text="[pdf] 10 pages; extracted 8/10 as plain text",
            total_pages=10,
            pages_with_text=8,
            truncated=True,
        ),
    )

    first = fetch_article_read_result("https://example.com/paper.pdf", max_chars=4000)
    second = fetch_article_read_result("https://example.com/paper.pdf", max_chars=4000)

    assert first.truncated and second.truncated
    assert second.page_count == 10
    assert second.pages_with_text == 8
