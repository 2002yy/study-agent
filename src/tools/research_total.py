"""Local arithmetic on explicit assumptions. Never establishes a price or tax rule."""
from __future__ import annotations

import re
from fractions import Fraction
from typing import Any, Sequence

_FIELDS = ("target", "price", "fees_low", "fees_high", "tax_pct", "included_vat_pct")
RESEARCH_TOTAL_TOOL = {
    "type": "function",
    "function": {
        "name": "research_total",
        "description": (
            "Compare price + fees range to target before rounding. Yuan, decimal strings (max 2 places). "
            "Optional paired rates (%) add price*tax_pct/(100+included_vat_pct). "
            "Otherwise include applicable tax in fees. Assumptions only."
        ),
        "parameters": {
            "type": "object", "properties": {key: {"type": "string"} for key in _FIELDS},
            "required": list(_FIELDS[:4]), "additionalProperties": False,
        },
    },
}


def _display(amount: Fraction) -> str:
    # Half-up to fen for display. The range classification uses exact rationals.
    cents = int(abs(amount) * 100 + Fraction(1, 2))
    return f"{'-' if amount < 0 else ''}{cents // 100}.{cents % 100:02}"


def research_total(args: dict[str, Any]) -> dict[str, Any]:
    invalid = {"ok": False, "error": "Use nonnegative decimal strings (up to 2 places), "
               "ordered fees, positive target and both or neither rate (0..100)."}
    if not isinstance(args, dict) or set(args) not in (set(_FIELDS[:4]), set(_FIELDS)):
        return invalid
    # Providers can emit whole yuan as JSON integers despite the string
    # schema. Never coerce floats, booleans or unbounded integers.
    args = {k: str(v) if type(v) is int and 0 <= v < 10**10 else v for k, v in args.items()}
    if any(not isinstance(v, str) or not re.fullmatch(r"[0-9]{1,10}(?:\.[0-9]{1,2})?", v)
           for v in args.values()):
        return invalid
    target, price, low, high, tax, vat = (Fraction(args.get(k, "0")) for k in _FIELDS)
    if not target or low > high or max(tax, vat) > 100:
        return invalid
    extra = price * tax / (100 + vat)
    left, right = price + extra + low, price + extra + high
    return {
        "ok": True, "kind": "research_total", "answer_eligible": False,
        "added_tax": _display(extra),
        "totals": [_display(left), _display(right)],
        "total_minus_target": [_display(left - target), _display(right - target)],
        "comparison": "above" if left > target else "within" if right <= target else "straddles",
    }


def calculation_notes(calls: Sequence[dict[str, Any]]) -> str:
    """Recompute bounded numeric notes. Do not copy arbitrary tool text to the writer."""
    def interval(low: object, high: object) -> str:
        return str(low) if str(low) == str(high) else f"{low}~{high}"

    heading = "仅供复核的假设试算（元，非证据。核实各项来源，按未取整值比较，金额显示到分）："
    overflow = "；还有较早试算未展示，勿据此假定已覆盖所有方案。"
    room = 600 - len(heading) - len(overflow)
    notes: list[str] = []
    for call in reversed(calls):
        if not isinstance(call, dict) or call.get("name") != "research_total" or call.get("cross_task"):
            continue
        result = call.get("result")
        if not isinstance(result, dict) or result.get("ok") is not True or result.get("cross_task"):
            continue
        args = call.get("arguments") or {}
        checked = research_total(args)
        if not checked["ok"]:
            continue
        tax = (
            f"含{args['included_vat_pct']}%增值税，按未税价×{args['tax_pct']}%另加税{checked['added_tax']}"
            if "tax_pct" in args else "税额未单列"
        )
        note = (
            f"目标{args['target']}，基础价{args['price']}，{tax}，"
            f"费用{interval(args['fees_low'], args['fees_high'])}，合计{interval(*checked['totals'])}，"
            f"总额减目标{interval(*checked['total_minus_target'])}（{checked['comparison']}）"
        )
        if note in notes:
            continue
        room -= len(note) + 1
        if room < 0:
            return heading + "；".join(notes) + overflow
        notes.append(note)
    return heading + "；".join(notes) if notes else ""
