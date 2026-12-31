"""Shared local-reader miss setup; individual remote-provider policies stay explicit."""

from src.news import article_fetcher
from src.news.readers.base import ReaderResult


def patch_empty_local_article(monkeypatch):
    monkeypatch.setattr(article_fetcher, "_ARTICLE_CACHE", {})
    monkeypatch.setattr(article_fetcher, "_is_fetchable_article_url", lambda url, *, deadline=None: True)
    monkeypatch.setattr(
        article_fetcher,
        "_fetch_html_payload",
        lambda url, timeout, max_bytes: ("<html><body>too short</body></html>", url, "text/html", ""),
    )
    monkeypatch.setattr(
        article_fetcher,
        "read_html_locally",
        lambda html, url, max_chars: ReaderResult(),
    )
