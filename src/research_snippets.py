"""Select contiguous discovery text. A snippet is never an admitted read."""
from __future__ import annotations

import json
import re
from itertools import islice

_TERM = re.compile(r"[\u4e00-\u9fff]{2,16}|[a-z][a-z0-9_-]{1,31}", re.I | re.ASCII)
_CONTRAST = re.compile(
    r"并非|不是|不再|尚未|改为|改成|切换|更正|撤回|澄清|仅限|不含|除外|截至|截止|"
    r"\b(?:not|except|excludes?|instead|revised|correction|until|only)\b", re.I,
)
_ROLE = re.compile(r"代工|电芯|自研|制造商|供应商|授权方|受托|生产商|\b(?:supplier|manufacturer|licensed|assembled)\b", re.I)
_FIGURE = re.compile(r"[$¥￥]\s*\d|\d[\d,.]{0,20}\s*(?:万|元|%|％|年|款|公里|kwh|km|usd|gb|ms|days?\b)", re.I)
_GENERIC = {"最低配", "官方", "官网", "价格", "配置", "售价", "最新", "the", "and", "for", "with", "price"}


def search_query(function: dict) -> str:
    args = function.get("arguments")
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            return ""
    return str(args.get("query") or "") if isinstance(args, dict) else ""


class SnippetFocus:
    def __init__(self, query: str, question: str) -> None:
        # The model may have normalized a misspelling or an alias in the search.
        words = _TERM.findall(query[:400].lower())
        direct = set(words[:20])
        terms = direct | set(_TERM.findall(question[:600].lower())[:40])
        self.weights = {
            word: 1 if word in _GENERIC else 3 if word not in direct else 6 + min(6, len(word) - 2) * 3
            for word in terms
        }
        topic = query[:400] + " " + question[:600]
        self.roles = bool(_ROLE.search(topic) or "电池" in topic)
        self.numbers = bool(re.search(r"价格|预算|价钱|费用|金额|税|报价|售价|price|cost|budget", query, re.I))

    def excerpt(self, text: str, limit: int) -> str:
        if len(text) <= limit:
            return text
        stop = limit
        while stop > 0 and _inside_number(text, stop):
            stop -= 1
        prefix = text[:stop] + "…"
        if not self.weights or limit < 16:
            return prefix
        # Score nearby evidence, not the frequency of repeated keywords.
        probe = text[:6000]
        anchors = {0: 0}
        for term, weight in self.weights.items():
            if weight < 2:
                continue
            hits = list(islice(re.finditer(re.escape(term), probe, re.I), 4))
            # A rare entity is usually more discriminating than a model name
            # repeated in every headline, navigation label and specification.
            bonus = weight + (6 if len(hits) <= 2 and weight > 6 else 0)
            for match in hits:
                anchors[match.start()] = max(anchors.get(match.start(), 0), bonus)
        if len(anchors) == 1 and not (self.numbers or self.roles):
            return prefix
        for pattern in ((_CONTRAST, _FIGURE, _ROLE) if self.roles else (_CONTRAST, _FIGURE)):
            for i, match in enumerate(pattern.finditer(probe)):
                anchors.setdefault(match.start(), 0)
                if i == 7:
                    break
        best = 0
        center = 0
        for pos in sorted(anchors):
            radius = min(70, max(45, limit // 2))
            local = probe[max(0, pos - radius):pos + radius].lower()
            score = sum(w for term, w in self.weights.items() if term in local)
            figure = bool(_FIGURE.search(local))
            roles = len(set(_ROLE.findall(local))) if self.roles else 0
            if score < 2 and not (roles or (figure and self.numbers)):
                continue
            score += 4 * bool(_CONTRAST.search(local)) + (7 if self.numbers else 3) * figure
            score += 4 * roles
            # Prefer the more specific query term at the centre over peripheral hits.
            score += anchors[pos]
            if score > best:
                best, center = score, pos
        if center < limit // 2:
            return prefix
        # Escaped CJK, quotes and emoji can cost more than an equally long
        # ASCII prefix. Keep both the character and serialized ceilings.
        ceiling = _wire_size(prefix)
        size = limit - 1
        while size >= 12:
            start = max(0, min(len(text) - size, center - size * 2 // 5))
            end = start + size
            # Don't turn a split price or version into a different number.
            while start > 0 and start < center and _inside_number(text, start):
                start += 1
            while end > center and end < len(text) and _inside_number(text, end):
                end -= 1
            if end <= center or (start and _inside_number(text, start)):
                return prefix
            candidate = ("…" if start else "") + text[start:end] + ("…" if end < len(text) else "")
            over = _wire_size(candidate) - ceiling
            if over <= 0:
                return candidate
            size -= max(1, (over + 5) // 6)
        return prefix


def _wire_size(text: str) -> int:
    # Tool result JSON is itself a string inside the priced request.
    return len(json.dumps(json.dumps(text, ensure_ascii=False), ensure_ascii=True))


def _inside_number(text: str, pos: int) -> bool:
    return text[pos - 1] in "0123456789.," and text[pos] in "0123456789.,"
