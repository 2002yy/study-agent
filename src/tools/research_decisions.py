"""Help the planner locate missing evidence. Only the model can judge sufficiency."""
from __future__ import annotations

import re
from collections.abc import Sequence
from fractions import Fraction
from typing import Any

from src.tools.research_passages import _AMOUNT, _MODEL, _TRIM
from src.tools.research_priorities import _CHOICE, _LIMITED, _PRICE, _QUOTE

_DECISION = re.compile(
    r"推荐|怎么选|对比|比较|适合|能不能|值不值|预算|上限|是否支持|兼容|能否|"
    r"\b(?:recommend|compare|versus|vs|choose|compatible|budget|afford|should I)\b", re.I,
)
_DRIVE_AWAY = re.compile(
    r"落地(?:价|预算|费用|总价|成本|款|不超|大约|约|多少|\s*\d)|上牌费|购置税|"
    r"\b(?:out[- ]the[- ]door|drive[- ]away price)\b", re.I,
)
_VEHICLE = re.compile(
    r"汽车|买车|购车|车价|款车|裸车|上牌|车险|购置税|纯电|油车|混动|公里续航|"
    r"\b(?:car|vehicle|suv|sedan|truck|ev)\b", re.I,
)
_COSTS = {
    "tax": re.compile(r"购置税|免税|税率|销售税|\b(?:sales tax|registration tax|VAT)\b", re.I),
    "insurance": re.compile(
        r"(?:保险费?|保费|交强险|车险)(?!计算|理赔|实际赔付|杠|丝)|\binsurance\b(?! calculator)", re.I,
    ),
    "registration/fees": re.compile(r"上牌(?!城市|地区)|登记费|手续费|服务费|\b(?:registration|fees?)\b", re.I),
}
_BASIS = re.compile(r"\d[\d,.]*\s*(?:万?元|万|%|％)|[¥￥$]\s*\d|免征|减半征收|全免|免费")
_YEAR = re.compile(r"(?<![-\w.])20[0-9]{2}(?![a-zA-Z0-9]|万|元)", re.ASCII)
_CURRENT = re.compile(r"最新|当前|现在|在售|现价|现款|\b(?:latest|current|today)\b", re.I)
_HISTORY = re.compile(r"历史|当年|首发|发售时|上市时|原价|当时|\b(?:historical|at launch|launch price)\b", re.I)
_ISSUER = re.compile(r"官网|厂商|官方|配置表|site:|\b(?:official|manufacturer)\b", re.I)
_ORIGIN = re.compile(
    r"电芯|电池|自研|自产|代工|委托生产|供应商|生产商|制造商|谁生产|谁制造|"
    r"\b(?:batter(?:y|ies)|OEM|suppliers?|manufactur(?:er|ed by)|made by|in-house)\b", re.I,
)
_ROLES = {
    "design": re.compile(r"自研|自主研[发制]|设计方|in-house|designed by", re.I),
    "production": re.compile(r"代工|自产|委托生产|制造商|manufactured by|made by|contract manufactur", re.I),
    "supply": re.compile(r"供货|供应商|双供|供应方|供应链|供应厂家|suppli(?:er|ed by)", re.I),
    "batch": re.compile(r"批次|铭牌|生产日期|出厂编号|\b(?:batch|serial number|VIN)\b", re.I),
}


def _amounts(text: str) -> set[tuple[str, Fraction]]:
    amounts = set()
    for match in _AMOUNT.finditer(text):
        if re.match(r"\s*(?:的)?(?:用户|人|台|辆|公里|订单|名|次|套)", text[match.end():]):
            continue
        number = re.search(r"\d+(?:\.\d+)?", match[0])
        if number:
            currency = "USD" if "$" in match[0] or "USD" in match[0] else "CNY"
            amounts.add((currency, Fraction(number[0]) * (10000 if "万" in match[0] else 1)))
    return amounts


def price_query_hint(question: str, evidence: list[dict[str, Any]], year: int) -> str:
    """Flag narrowing assumptions, without rewriting searches or authorizing new sources."""
    if not (_CHOICE.search(question) or _PRICE.search(question) or _CURRENT.search(question)):
        return ""
    if _LIMITED.search(question) or (_HISTORY.search(question) and not _CURRENT.search(question)):
        return ""
    requested = _amounts(question)
    years = {m[0] for m in _YEAR.finditer(question)}
    if years and max(map(int, years)) < year and not (_CURRENT.search(question) or _CHOICE.search(question)):
        return ""
    pending: dict[tuple[str, str], set[str]] = {}
    for call in evidence:
        if not isinstance(call, dict) or call.get("name") != "web_search" or call.get("cross_task"):
            continue
        args, result = call.get("arguments"), call.get("result")
        if not isinstance(args, dict) or not isinstance(result, dict) or result.get("cross_task"):
            continue
        if result.get("reason") == "duplicate_query" or result.get("ok") is False:
            continue
        query = str(args.get("query") or "")[:500]
        amounts = _amounts(query)
        if not (_PRICE.search(query) or _QUOTE.search(query) or (amounts and _ISSUER.search(query))):
            continue
        models = {m[0].casefold() for m in _MODEL.finditer(query)}
        trim = _TRIM.search(query)
        edition = trim[0].casefold() if trim else ""
        flags = set()
        if any(int(m[0]) < year and m[0] not in years for m in _YEAR.finditer(query)):
            flags.add("older year")
        if amounts - requested:
            flags.add("assumed price")
        for model in models:
            if flags:
                pending.setdefault((model, edition), set()).update(flags)
            elif result.get("results") and (_ISSUER.search(query) or _CURRENT.search(query)):
                pending.pop((model, edition), None)
                pending.pop((model, ""), None)
    if not pending:
        return ""
    reasons = " / ".join(sorted(set().union(*pending.values())))
    return (
        f"Price query check ({reasons}): if decisive, check current manufacturer trims, dates and "
        "prices within scope. Prefer existing leads. Omit unrequested dates/prices."
    )


def drive_away(question: str) -> bool:
    return bool(_VEHICLE.search(question) and _DRIVE_AWAY.search(question))


def answer_guidance(question: str, evidence: Sequence[dict[str, Any]] = ()) -> str:
    origin = (
        "分别核对设计、生产或代工、零部件供应和总成组装。自研不能排除外部代工，"
        "供应商名单不能确定某台产品的批次。没有同版本原文依据就明确未知，标题和结论也不得排除某家代工方。"
        if _ORIGIN.search(question) else ""
    )
    if origin:
        # Use the planner's role markers only to flag a gap. A mention never
        # confirms a manufacturer, and page text must stay out of instructions.
        roles: set[str] = set()
        for call in evidence:
            if call.get("name") != "web_read" or call.get("cross_task"):
                continue
            result = call.get("result") or {}
            if result.get("cross_task") or result.get("answer_eligible") is False:
                continue
            body = str(result.get("content") or "")
            roles.update(role for role in ("design", "production") if _ROLES[role].search(body))
        if roles == {"design"}:
            origin += (
                "就设计和生产而言，本轮正文索引只定位到设计线索。"
                "若原文仅说改为自研，生产方仍待核实，不能断言原供应商退出。"
            )
    if not (drive_away(question) or _DECISION.search(question) or _CHOICE.search(question)):
        return origin
    advice = (
        "先按用户的实际使用场景给出选择和理由，区分用户偏好、近似目标和硬限制。"
        "明确哪些关键条件已获原文支持。冲突先核对版本、日期与适用范围，优先采用直接对应的原始资料。"
        "缺项或冲突仍会逆转结论时，给出分情况建议和核实办法。"
    )
    if drive_away(question):
        advice += (
            "落地预算须分别列明同版本车价、适用税费、保险和上牌等费用及其依据，区分发布价、在售价与附条件优惠。"
            "标明优惠有效期和适用条件，未核实的优惠只作假设试算。"
            "标出估算假设，缺项未知时给出预算扣完已知项后还能容纳多少，不能按零计。"
            "先用未取整的元金额比较上下界与目标，再四舍五入展示，列出差额到分。"
            "最低值超出也要明确说超出，接近软目标不等于满足硬上限。"
            "区间跨预算或费用未核实，不得承诺有余量或仅凭裸车价排首选。"
            "结论须与逐项试算一致，称某款是唯一选择前核对所有候选的同口径差额。"
        )
    return advice + origin


class DecisionChecks:
    """An index of mentions in usable bodies, never a claim that a cost is covered."""

    def __init__(self, question: str) -> None:
        self.vehicle = drive_away(question)
        self.origin = bool(_ORIGIN.search(question))
        self.roles: dict[str, str] = {}
        self.references: dict[str, str] = {}
        self.with_basis: set[str] = set()

    def observe(self, read_id: str, body: str) -> None:
        if not re.fullmatch(r"R[0-9]+", read_id):
            return
        if self.origin:
            for role, pattern in _ROLES.items():
                if match := pattern.search(body):
                    self.roles[role] = f"{read_id}@{match.start()}"
        if self.vehicle:
            for name, pattern in _COSTS.items():
                for match in pattern.finditer(body):
                    nearby = re.split(r"[。！？；|\n]", body[match.end():match.end() + 40], maxsplit=1)[0]
                    if _BASIS.search(nearby):
                        self.references[name] = read_id
                        self.with_basis.add(name)
                        break
                    if name not in self.with_basis:
                        self.references[name] = read_id

    def hint(self) -> str:
        origin = ""
        if self.origin:
            leads = " ".join(f"{k}={self.roles.get(k, '?')}" for k in _ROLES)
            origin = (
                f"Role mentions only (read@offset): {leads}. In-house design can coexist with outsourcing. "
                "Check component vs assembly, supplier and version. A supplier list cannot identify one unit. "
                "Read conflicting leads in scope or leave unknown."
            )
        if not self.vehicle:
            return origin
        leads = ", ".join(
            f"{name}={self.references.get(name, 'unseen')}"
            + (" (no amount found)" if name in self.references and name not in self.with_basis else "")
            for name in _COSTS
        )
        costs = (
            f"All-in budget check (mentions only): {leads}. Verify amounts for the same trim, date "
            "and location. A list price cannot establish affordability. If a missing fee can flip "
            "the choice, verify it in scope or give the remaining allowance and qualify the ranking."
            " Use research_total on explicit assumptions near the target before rounding."
        )
        return "\n".join(filter(None, (costs, origin)))
