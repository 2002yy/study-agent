"""Read-size policy: normal technical documents fit, without unbounded fetches."""

from __future__ import annotations

import pytest

from src.news import article_fetcher
from src.web import safe_http
from tests.support.dns import install_public_dns


@pytest.fixture(autouse=True)
def _offline_public_dns(monkeypatch):
    install_public_dns(monkeypatch)


def test_document_caps_are_tiered_and_bounded():
    assert safe_http.MAX_BYTES < safe_http.MAX_BYTES_HTML < safe_http.MAX_BYTES_LARGE
    assert safe_http.MAX_BYTES_HTML == 2 * 1024 * 1024
    assert safe_http.MAX_BYTES_LARGE == 4 * 1024 * 1024
    assert safe_http.MAX_DECOMPRESSED >= 4 * 1024 * 1024


def test_article_fetch_uses_the_html_document_cap(monkeypatch):
    seen: dict[str, int] = {}

    def fetch(url, timeout, max_bytes):
        seen["max_bytes"] = max_bytes
        return "", url, "text/html", "fetch_failed"

    monkeypatch.setattr(article_fetcher, "_fetch_html_payload", fetch)
    article_fetcher.fetch_article_read_result("https://example.com/doc", timeout=5)

    assert seen["max_bytes"] >= 2 * 1024 * 1024


def test_a_five_mib_text_payload_is_not_a_decompression_bomb(monkeypatch):
    raw = b"x" * (5 * 1024 * 1024)

    def transport(url, *, timeout, deadline=None, max_bytes=0):
        return {
            "raw": raw,
            "final_url": url,
            "content_type": "text/plain; charset=utf-8",
            "content_encoding": "",
            "truncated": False,
        }

    monkeypatch.setattr(article_fetcher, "safe_fetch_result", transport)
    text, _url, _ct, reason = article_fetcher._fetch_text_payload(
        "https://example.com/big.txt", timeout=5, max_bytes=4 * 1024 * 1024
    )

    assert reason == ""
    assert len(text) == 5 * 1024 * 1024


def test_a_ten_mib_pdf_payload_keeps_the_explicit_binary_cap(monkeypatch):
    raw = b"x" * (10 * 1024 * 1024)

    def transport(url, *, timeout, deadline=None, max_bytes=0):
        return {
            "raw": raw,
            "final_url": url,
            "content_type": "application/pdf",
            "content_encoding": "",
            "truncated": False,
        }

    monkeypatch.setattr(article_fetcher, "safe_fetch_result", transport)
    payload, _url, _ct, reason = article_fetcher._fetch_binary_payload(
        "https://example.com/paper.pdf", timeout=10, max_bytes=12 * 1024 * 1024
    )

    assert reason == ""
    assert len(payload) == 10 * 1024 * 1024


def test_a_pdf_endpoint_without_a_dot_pdf_suffix_is_fetched_as_a_binary(monkeypatch):
    article_fetcher._ARTICLE_CACHE.clear()
    seen: dict[str, int] = {}

    def binary(url, timeout, max_bytes):
        seen["max_bytes"] = max_bytes
        return b"pdf-bytes", url, "application/pdf", ""

    def html(*_args, **_kwargs):
        raise AssertionError("a /pdf endpoint must not be probed as HTML")

    monkeypatch.setattr(article_fetcher, "_fetch_binary_payload", binary)
    monkeypatch.setattr(article_fetcher, "_fetch_html_payload", html)
    monkeypatch.setattr(
        article_fetcher.raw_content,
        "extract_pdf_text",
        lambda data, **kwargs: article_fetcher.raw_content.PdfTextResult(text="pdf body"),
    )

    result = article_fetcher.fetch_article_read_result(
        "https://www.mdpi.com/2673-3951/7/1/27/pdf#2#3#2", timeout=5
    )

    assert result.ok is True
    assert result.method == "pdf_text"
    assert seen["max_bytes"] >= 12_000_000


def test_a_pdf_content_type_seen_after_the_html_probe_gets_the_binary_cap(monkeypatch):
    article_fetcher._ARTICLE_CACHE.clear()
    seen: dict[str, int] = {}

    def html(url, timeout, max_bytes):
        return b"", url, "application/pdf", "non_html_resource"

    def binary(url, timeout, max_bytes):
        seen["max_bytes"] = max_bytes
        return b"pdf-bytes", url, "application/pdf", ""

    monkeypatch.setattr(article_fetcher, "_fetch_html_payload", html)
    monkeypatch.setattr(article_fetcher, "_fetch_binary_payload", binary)
    monkeypatch.setattr(
        article_fetcher.raw_content,
        "extract_pdf_text",
        lambda data, **kwargs: article_fetcher.raw_content.PdfTextResult(text="pdf body"),
    )

    result = article_fetcher.fetch_article_read_result(
        "https://example.com/download?id=7", timeout=5
    )

    assert result.ok is True
    assert result.method == "pdf_text"
    assert seen["max_bytes"] >= 12_000_000


def test_the_pdf_url_detector_does_not_match_a_pdfs_directory():
    assert article_fetcher._looks_like_pdf_url("https://example.com/paper/pdf#page=2")
    assert article_fetcher._looks_like_pdf_url("https://example.com/pdf/123")
    assert article_fetcher._looks_like_pdf_url("https://example.com/report.PDF")
    assert not article_fetcher._looks_like_pdf_url("https://example.com/pdfs/index")
