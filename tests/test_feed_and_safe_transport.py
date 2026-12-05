"""Shared RSS/Atom parsing and HTTP transport regressions retained from B-Search."""

from __future__ import annotations

import pytest

from src.web.feed_parser import parse_feed


def test_parse_feed_rss_and_atom():
    rss = "<rss><channel><item><title>A</title><link>https://ex.org/a</link></item></channel></rss>"
    atom = '<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>B</title><link href="https://ex.org/b"/></entry></feed>'
    assert parse_feed(rss) == [{"title": "A", "url": "https://ex.org/a"}]
    assert parse_feed(atom) == [{"title": "B", "url": "https://ex.org/b"}]


def test_safe_fetch_rejects_private_dns_without_requesting(monkeypatch):
    import src.web.safe_http as sh

    requested: list[str] = []

    def fail(_host, **kwargs):
        raise ValueError("unsafe_target")

    monkeypatch.setattr(sh, "resolve_public_ips", fail)
    monkeypatch.setattr(sh, "http_get_pinned", lambda *a, **k: requested.append("x"))
    with pytest.raises(ValueError):
        sh.safe_fetch("https://example.org/feed", timeout=1)
    assert requested == []


def test_safe_fetch_never_contacts_private_redirect_target(monkeypatch):
    import src.web.safe_http as sh

    opened: list[str] = []
    monkeypatch.setattr(sh, "resolve_public_ips", lambda host, **kwargs: ["1.2.3.4"])

    def fake_get(url, host, ip, *, timeout, max_bytes=300_000):
        opened.append(url)
        return (302, {"location": "http://127.0.0.1/x"}, "")

    monkeypatch.setattr(sh, "http_get_pinned", fake_get)
    with pytest.raises(ValueError):
        sh.safe_fetch("https://example.org/feed", timeout=1)
    assert opened == ["https://example.org/feed"]


def test_safe_fetch_result_structured(monkeypatch):
    import gzip

    import src.web.safe_http as sh

    monkeypatch.setattr(sh, "resolve_public_ips", lambda host, **kwargs: ["1.2.3.4"])
    packed = gzip.compress(b"<html>hi</html>")
    monkeypatch.setattr(
        sh, "http_get_raw",
        lambda url, host, ip, *, timeout, max_bytes=sh.MAX_BYTES:
        (200, {"content-type": "text/html", "content-encoding": "gzip"}, packed, False),
    )
    result = sh.safe_fetch_result("https://ex.org/a", timeout=5)
    assert result["status"] == 200 and result["final_url"] == "https://ex.org/a"
    assert result["content_type"] == "text/html" and result["content_encoding"] == "gzip"
    assert result["raw"] == packed and result["truncated"] is False
    assert result["text"] == "<html>hi</html>"      # bounded gzip decode applied


def test_safe_fetch_result_reports_truncation(monkeypatch):
    import src.web.safe_http as sh

    monkeypatch.setattr(sh, "resolve_public_ips", lambda host, **kwargs: ["1.2.3.4"])
    monkeypatch.setattr(sh, "http_get_raw", lambda url, host, ip, *, timeout, max_bytes=300_000: (200, {}, b"x" * 10, True))
    with pytest.raises(sh.SafeFetchRefusal):
        sh.safe_fetch_result("https://ex.org/a", timeout=5)


def test_safe_fetch_result_blocks_private_without_request(monkeypatch):
    import src.web.safe_http as sh

    called: list[int] = []

    def fail(_host, **kwargs):
        raise ValueError("unsafe_target")

    monkeypatch.setattr(sh, "resolve_public_ips", fail)
    monkeypatch.setattr(sh, "http_get_raw", lambda *a, **k: called.append(1))
    with pytest.raises(ValueError):
        sh.safe_fetch_result("https://ex.org/a", timeout=5)
    assert called == []
