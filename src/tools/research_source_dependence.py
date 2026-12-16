"""Observable source-dependence hints, never an independence or truth verdict."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from src.news.url_normalizer import canonicalize_url
from src.web.tool_evidence import _public_url


@dataclass(frozen=True)
class _Read:
    url: str
    ref: str
    host: str
    digest: str
    chars: int
    passages: frozenset[str]
    links: frozenset[str]


def _url(value: Any) -> str:
    try:
        public = _public_url(value)
        return (canonicalize_url(public) or public) if public else ""
    except ValueError:
        return ""


def source_dependence_summary(
    admitted: list[dict[str, Any]], *, max_reads: int = 48, max_hints: int = 12,
) -> str:
    """Inspect only already admitted bodies, not search candidates.

    Limit work and prompt length; preserve distinct sources and read scopes.
    Identical stored text, long shared passages and observed link edges are
    clues for model review, never grounds to discard or promote evidence.
    """
    reads: list[_Read] = []
    seen: set[tuple[str, str, str]] = set()
    truncated = False
    for call in admitted:
        if call.get("name") != "web_read" or call.get("cross_task"):
            continue
        result = call.get("result")
        args = call.get("arguments")
        if not isinstance(result, dict) or not isinstance(args, dict):
            continue
        if result.get("answer_eligible") is False or result.get("read_usable") is False:
            continue
        url = _url(result.get("url") or args.get("url"))
        body = result.get("content") or result.get("readme")
        if not url or not isinstance(body, str):
            continue
        normalized = " ".join(body.split())
        if not normalized:
            continue
        digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        ref = str(result.get("read_id") or url)
        key = (url, ref, digest)
        if key in seen:
            continue
        if len(reads) >= max(1, max_reads):
            truncated = True
            break
        seen.add(key)
        # Long exact passages only; a common sentence or shared short quote
        # cannot establish substantial overlap. Inspect at most 30k chars.
        passages = frozenset(
            part for part in (
                " ".join(chunk.split())
                for chunk in re.split(r"[\n。！？；]+|(?<=[.!?;])\s+", body[:30000])
            ) if len(part) >= 80
        )
        raw_links = result.get("links")
        links = frozenset(
            _url(link.get("url") or link.get("link"))
            for link in (raw_links if isinstance(raw_links, list) else [])[:200]
            if isinstance(link, dict)
        ) - {""}
        reads.append(_Read(url, ref, urlsplit(url).hostname or "", digest,
                           len(normalized), passages, links))
    if len(reads) < 2:
        return ""

    hints: list[str] = []
    distinct_pairs: set[tuple[str, str, str]] = set()

    def add(kind: str, left: _Read, right: _Read, description: str) -> None:
        first, second = sorted((left.url, right.url))
        pair = (kind, first, second)
        if pair not in distinct_pairs:
            distinct_pairs.add(pair)
            if len(hints) < max_hints:
                hints.append(f"{left.ref[:180]} / {right.ref[:180]}: {description}")

    for i, left in enumerate(reads):
        for right in reads[i + 1:]:
            if left.url == right.url:
                continue
            if left.digest == right.digest and min(left.chars, right.chars) >= 200:
                add("identical", left, right, "identical stored bodies; check common origin or republication")
            elif min(left.chars, right.chars) >= 600:
                shared = left.passages & right.passages
                shared_chars = sum(len(part) for part in shared)
                if len(shared) >= 3 and shared_chars >= 0.7 * max(left.chars, right.chars):
                    add("overlap", left, right, "substantial shared long passages; check quotation or common origin")
            if right.url in left.links and left.url in right.links:
                add("mutual", left, right, "observed links in both directions; check whether support is circular")
            elif right.url in left.links:
                add("link", left, right, "first read links to second; inspect attribution before treating as independent")
            elif left.url in right.links:
                add("link", right, left, "first read links to second; inspect attribution before treating as independent")
    urls = {read.url for read in reads}
    hosts = {read.host for read in reads}
    lines = [
        f"Source dependence review (observations, not verdicts): {len(reads)} reads, "
        f"{len(urls)} document URLs, {len(hosts)} hostnames. "
        "Counts do not measure independent sources. Multiple windows of one document are not independent corroboration.",
        *hints,
    ]
    if truncated or len(distinct_pairs) > len(hints):
        lines.append("Review is bounded; additional reads or hints may be omitted.")
    if not hints:
        lines.append("No matching-body or observed-link hints in this sample; independence is still unknown.")
    return "\n".join(lines)
