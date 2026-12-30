"""Article text extraction from HTML sources."""

from __future__ import annotations

import gzip
from io import BytesIO
import re
from html.parser import HTMLParser
import zlib

# Bounded transport decompression. The fetcher never sends ``Accept-Encoding`` on its
# own, but servers (e.g. the official Python release pages) may still answer with
# ``Content-Encoding: gzip``; without undoing it the body reached the HTML decoder as
# binary garbage. The cap bounds a decompression bomb.
_MAX_DECOMPRESSED_BYTES = 8_000_000
_GZIP_ENCODINGS = {"gzip", "x-gzip"}


def decompress_transport_payload(
    payload: bytes,
    content_encoding: str,
    *,
    max_bytes: int = _MAX_DECOMPRESSED_BYTES,
) -> bytes:
    """Undo a transport Content-Encoding, bounded. Best-effort; never raises.

    Returns the payload unchanged when it was not encoded, when the encoding is
    unknown, or when decompression fails - a corrupt body must not become a crash.
    """

    normalized = (content_encoding or "").strip().lower()
    if not payload or normalized in {"", "identity"}:
        return payload
    try:
        if normalized in _GZIP_ENCODINGS:
            with gzip.GzipFile(fileobj=BytesIO(payload)) as stream:
                decompressed = stream.read(max_bytes)
        elif normalized == "deflate":
            try:
                decompressed = zlib.decompressobj(-zlib.MAX_WBITS).decompress(payload, max_bytes)
            except zlib.error:
                decompressed = zlib.decompressobj().decompress(payload, max_bytes)
        else:
            return payload
    except Exception:
        return payload
    return decompressed[:max_bytes]


class ArticleTextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self._skip_stack: list[str] = []
        self._chunks: list[str] = []

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in {
            "script",
            "style",
            "noscript",
            "svg",
            "canvas",
            "form",
            "nav",
            "header",
            "footer",
            "aside",
        }:
            self._skip_stack.append(tag)

        if tag in {"p", "br", "div", "section", "article", "h1", "h2", "h3", "li"}:
            self._chunks.append("\n")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if self._skip_stack and self._skip_stack[-1] == tag:
            self._skip_stack.pop()

        if tag in {"p", "div", "section", "article", "li"}:
            self._chunks.append("\n")

    def handle_data(self, data):
        if self._skip_stack:
            return

        text = data.strip()
        if text:
            self._chunks.append(text)

    def get_text(self) -> str:
        raw = " ".join(self._chunks)
        raw = re.sub(r"[ \t]+", " ", raw)
        raw = re.sub(r"\n\s*\n\s*\n+", "\n\n", raw)
        raw = re.sub(r"\s*\n\s*", "\n", raw)
        return raw.strip()


def clean_article_text(text: str, max_chars: int = 5000) -> str:
    text = re.sub(r"\s+", " ", (text or "").strip())
    if len(text) < 180:
        return ""

    noise_keywords = [
        "cookie",
        "cookies",
        "subscribe",
        "sign in",
        "log in",
        "广告",
        "订阅",
        "登录",
        "注册",
        "隐私政策",
        "版权所有",
    ]

    parts = re.split(r"(?<=[。！？.!?])\s+", text)
    useful_parts = []
    for part in parts:
        lower = part.lower()
        if any(keyword in lower for keyword in noise_keywords) and len(part) < 120:
            continue
        useful_parts.append(part)

    cleaned = " ".join(useful_parts).strip()
    return cleaned[:max_chars]


def decode_html_payload(payload: bytes, content_type: str) -> str:
    match = re.search(r"""charset\s*=\s*["']?([\w-]+)""", content_type or "", re.I)
    encodings: list[str] = []
    if match:
        encodings.append(match.group(1))
    elif "html" in (content_type or "").lower() and not payload.startswith(b"\xef\xbb\xbf"):
        # A GB-encoded page often declares its encoding only in the head.
        # Lossy UTF-8 would keep ASCII markup while discarding the article.
        head = re.split(rb"</head\s*>|<body\b", payload[:4096], maxsplit=1, flags=re.I)[0]
        meta = re.search(rb"""<meta\b[^>]*?\bcharset\s*=\s*["']?([\w-]+)""", head, re.I)
        if meta and meta.group(1).lower() in {b"gb2312", b"gbk", b"gb18030"}:
            encodings.append("gb18030")

    encodings.extend(["utf-8", "gb18030", "gbk"])

    seen: set[str] = set()
    for encoding in encodings:
        normalized = (encoding or "").strip().lower()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        try:
            decoded = payload.decode(normalized, errors="ignore")
            if decoded.strip():
                return decoded
        except Exception:
            continue

    return payload.decode("utf-8", errors="ignore")


def extract_article_author(html: str, url: str = "") -> str:
    """Best-effort article byline. Deterministic and bounded; never fabricated.

    Returns ``""`` when no author can be established - a missing byline is reported as
    missing, never guessed. Tables and release pages usually have no author, so this is
    genuinely empty for them.
    """

    candidate = ""
    try:
        import trafilatura

        metadata = trafilatura.extract_metadata(html, default_url=url or None)
        if metadata is not None:
            candidate = str(getattr(metadata, "author", "") or "")
    except Exception:
        candidate = ""
    if not candidate.strip():
        candidate = _author_from_meta_tags(html)
    return _clean_author(candidate)


def _author_from_meta_tags(html: str) -> str:
    patterns = (
        r'<meta[^>]+name=["\']author["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\']author["\']',
        r'<meta[^>]+property=["\']article:author["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+property=["\']og:article:author["\'][^>]+content=["\']([^"\']+)["\']',
    )
    for pattern in patterns:
        match = re.search(pattern, html or "", re.I)
        if match and match.group(1).strip():
            return match.group(1)
    return ""


def _clean_author(value: str) -> str:
    text = re.sub(r"\s+", " ", (value or "").strip())
    # Bound the field; a byline is short. Reject an obvious non-byline blob.
    if not text or len(text) > 200:
        return ""
    return text


def extract_article_text_with_trafilatura(
    html: str,
    url: str = "",
    max_chars: int = 5000,
) -> str:
    try:
        import trafilatura

        text = trafilatura.extract(
            html,
            url=url or None,
            include_comments=False,
            # Release / download pages carry their version information in tables; the
            # previous ``include_tables=False`` dropped exactly that content.
            include_tables=True,
            favor_precision=True,
        )
        return clean_article_text(text or "", max_chars=max_chars)
    except Exception:
        return ""


def extract_article_text_with_readability(
    html: str,
    max_chars: int = 5000,
) -> str:
    try:
        from readability import Document  # type: ignore[import-untyped]

        doc = Document(html)
        summary_html = doc.summary(html_partial=True)

        extractor = ArticleTextExtractor()
        extractor.feed(summary_html)
        text = extractor.get_text()
        return clean_article_text(text, max_chars=max_chars)
    except Exception:
        return ""


def extract_article_text_with_fallback_parser(
    html: str,
    max_chars: int = 5000,
) -> str:
    try:
        extractor = ArticleTextExtractor()
        extractor.feed(html)
        text = extractor.get_text()
        return clean_article_text(text, max_chars=max_chars)
    except Exception:
        return ""


def extract_article_text(
    html: str,
    url: str = "",
    max_chars: int = 5000,
) -> tuple[str, str]:
    text = extract_article_text_with_trafilatura(
        html,
        url=url,
        max_chars=max_chars,
    )
    if text:
        return text, "trafilatura"

    text = extract_article_text_with_readability(
        html,
        max_chars=max_chars,
    )
    if text:
        return text, "readability"

    text = extract_article_text_with_fallback_parser(
        html,
        max_chars=max_chars,
    )
    if text:
        return text, "fallback_parser"

    return "", ""


def article_method_label(method: str) -> str:
    return {
        "trafilatura": "trafilatura",
        "readability": "readability-lxml",
        "fallback_parser": "HTMLParser",
        "local_trafilatura": "本地 trafilatura",
        "local_readability": "本地 readability-lxml",
        "local_fallback_parser": "本地 HTMLParser",
        "firecrawl": "Firecrawl",
        "jina_reader": "Jina Reader",
    }.get(method, method or "未知方法")
