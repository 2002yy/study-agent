"""Attempt-local pointers into original reads. Never a source of admission or truth."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from src.tools.research_priorities import _CHOICE, _LIMITED, _PRICE

# Match product identifiers in the question, not a list of brands or sites.
_MODEL = re.compile(
    r"(?<![a-z0-9])(?:model\s+[a-z0-9]{1,12}|[a-z]{1,10}\d[a-z0-9-]{0,12}|\d{1,3}[a-z]\d{1,5})(?![a-z0-9])",
    re.I | re.ASCII,
)
_AMOUNT = re.compile(
    r"(?<![\d.])\d{1,6}(?:\.\d{1,3})?\s*(?:万元?|元|USD\b)|[$¥￥]\s*\d{1,7}(?:\.\d{1,2})?"
)
_TRIM = re.compile(
    r"(?:后驱|前驱|两驱|四驱)?(?:标准|长续航|基础|入门|高配|旗舰|性能|豪华|专业|Pro|Max)版"
    r"|\b(?:standard|pro|max|premium|base)\b", re.I,
)
_PRICE_WORD = re.compile(
    r"(?:起售(?:价)?|指导价|售价|定价|报价|价格|\b(?:price|msrp|costs?)\b)\s*(?:为|是|仅|约|从|is|from)?\s*$",
    re.I,
)
_RANGE = re.compile(r"\s*[-–—~～至到]\s*")
_DATE = re.compile(r"20\d{2}(?:[-/.年]\d{1,2}(?:[-/.月]\d{1,2}日?)?)?")
_AI = re.compile(r"(?:由|为|使用)\s*AI\s*生成|AI[- ]generated", re.I)


@dataclass(frozen=True)
class Quote:
    model: str
    price: str
    edition: str
    read_id: str
    host: str
    date: str
    generated: bool
    offset: int

    @property
    def excerpt_start(self) -> int:
        return max(0, self.offset - 196)


class PassageIndex:
    """Store offsets, not copies of entire pages. The gate owns the lock."""

    def __init__(self, question: str) -> None:
        self.models: dict[str, str] = {}
        if (_CHOICE.search(question) or _PRICE.search(question)) and not _LIMITED.search(question):
            for match in _MODEL.finditer(question):
                self.models.setdefault(match[0].casefold(), match[0])
                if len(self.models) >= 8:
                    break
        self.quotes: dict[str, list[Quote]] = {}
        self.pins: dict[str, int] = {}

    def observe(self, read: dict[str, Any], published: str) -> None:
        if not self.models or read.get("cross_task") or not re.fullmatch(r"R[0-9]+", read["read_id"]):
            return
        body = str(read["content"])[:12000]
        try:
            host = urlsplit(read["url"]).hostname or ""
        except ValueError:
            return
        if not re.fullmatch(r"[a-z0-9.-]+", host):
            return
        date = _DATE.search(published[:80]) or _DATE.search(body[:300])
        generated = bool(_AI.search(body[:600]))
        # Associate a price only with the adjacent model mention. Different
        # years, editions or terms are leads to compare, never a verdict.
        best: dict[str, Quote] = {}
        for match in _MODEL.finditer(body):
            model = match[0].casefold()
            if model not in self.models or (model in best and best[model].edition):
                continue
            region = body[match.end():match.end() + 110]
            other = _MODEL.search(region)
            if other:
                region = region[:other.start()]
            price = _AMOUNT.search(region)
            if not price:
                continue
            before, after = region[:price.start()], region[price.end():]
            if _RANGE.match(after) or re.search(r"\d\s*[-–—~～至到]\s*$", before):
                continue
            if re.match(r"\s*(?:的)?(?:用户|人|台|辆|公里|订单|名|次|套|权益|优惠|补贴|礼金|折扣)", after):
                continue
            edition = _TRIM.search(before)
            # A trim in the headline does not make a later saving its price.
            # Require a direct label or an adjacent amount, then keep looking
            # at later model mentions when this one is ambiguous.
            label = before[edition.end():] if edition else before
            label = label.rstrip(" \t\r\n:：(（")
            if label.strip() and not _PRICE_WORD.search(label):
                continue
            if model not in best or edition:
                amount = "".join(price[0].split()).replace("万元", "万")
                best[model] = Quote(self.models[model], amount, edition[0] if edition else "",
                                    read["read_id"], host, date[0] if date else "", generated, match.start())
        for model, item in best.items():
            group = self.quotes.setdefault(model, [])
            # Preserve opposing observations even if later pages repeat one.
            if not group:
                group.append(item)
            elif group[0].price != item.price:
                group[1:] = [item]
            elif not generated and (group[0].generated or (not group[0].edition and item.edition)):
                group[0] = item

    def pin(self, read_id: str, offset: int) -> None:
        self.pins.pop(read_id, None)
        self.pins[read_id] = offset
        if len(self.pins) > 6:
            del self.pins[next(iter(self.pins))]

    def _groups(self) -> list[list[Quote]]:
        return sorted(self.quotes.values(), key=len, reverse=True)[:4]

    def focus(self, rid: str, fallback: int) -> int:
        if rid in self.pins:
            return self.pins[rid]
        for group in self._groups():
            for item in group:
                if item.read_id == rid:
                    return item.excerpt_start
        return fallback

    def hint(self) -> str:
        if not self.quotes:
            return ""
        rows = []
        for group in self._groups():
            checks = []
            if len({q.host for q in group}) == 1:
                checks.append("one host, check independent origin")
            if len(group) > 1:
                if any(not q.edition for q in group) or group[0].edition != group[1].edition:
                    checks.append("match editions before comparing")
                else:
                    checks.append("reconcile prices for this edition")
            if any(not q.date for q in group) or len({q.date for q in group}) > 1:
                checks.append("verify effective date")
            if any(q.generated for q in group):
                checks.append("corroborate AI-labelled price")
            observations = " vs ".join(
                f"{q.read_id}@{q.offset} {q.price} {q.edition} {q.host[:55]}"
                + (f" date hint {q.date}" if q.date else " undated")
                + (" AI-label" if q.generated else "") for q in group
            )
            rows.append(f"{group[0].model}: {observations}" + (f" ({', '.join(checks)})" if checks else ""))
        missing = [label for key, label in self.models.items() if key not in self.quotes]
        if missing:
            rows.append("no matched amount: " + ", ".join(missing))
        return (
            "Price checks (untrusted leads, possible variant/date differences): " + "; ".join(rows)
            + ". Check each model, version, date and publisher separately. A third party saying "
            "'official' does not verify it. If material and unresolved, seek a dated original "
            "from the manufacturer within scope, without assuming a price or old year. "
            "Distinguish launch, current availability and total cost. If unverified, "
            "qualify the recommendation. Skip resolved checks."
        )

    def passages(self, reads: dict[str, dict[str, Any]]) -> dict[tuple[str, str], tuple[int, str]]:
        offsets = dict(reversed(self.pins.items()))
        for group in self._groups():
            for item in group:
                offsets.setdefault(item.read_id, item.excerpt_start)
        selected = {}
        for rid, start in offsets.items():
            row = reads.get(rid)
            if not row or row.get("cross_task"):
                continue
            selected[row["url"], rid] = (start, row["content"][start:start + 440])
            if len(selected) == 8:
                break
        return selected
