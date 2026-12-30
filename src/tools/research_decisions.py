"""Help the planner locate missing evidence. Only the model can judge sufficiency."""
from __future__ import annotations

import re

from src.tools.research_priorities import _CHOICE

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


def drive_away(question: str) -> bool:
    return bool(_VEHICLE.search(question) and _DRIVE_AWAY.search(question))


def answer_guidance(question: str) -> str:
    if not (drive_away(question) or _DECISION.search(question) or _CHOICE.search(question)):
        return ""
    advice = (
        "先核对什么事实会改变选择。区分用户偏好、近似目标和硬限制。"
        "同口径比较，明确哪些关键条件已获原文支持。若缺项或冲突会逆转结论，给出分情况建议和核实办法。"
    )
    if drive_away(question):
        advice += (
            "落地预算须分别列明同版本车价、适用税费、保险和上牌等费用及其依据，区分发布价、在售价与附条件优惠。"
            "标出估算假设，缺项未知时给出预算扣完已知项后还能容纳多少，不能按零计。"
            "区间跨预算或费用未核实，不得承诺有余量或仅凭裸车价排首选。"
        )
    return advice


class DecisionChecks:
    """An index of mentions in usable bodies, never a claim that a cost is covered."""

    def __init__(self, question: str) -> None:
        self.vehicle = drive_away(question)
        self.references: dict[str, str] = {}
        self.with_basis: set[str] = set()

    def observe(self, read_id: str, body: str) -> None:
        if self.vehicle and re.fullmatch(r"R[0-9]+", read_id):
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
        if not self.vehicle:
            return ""
        leads = ", ".join(
            f"{name}={self.references.get(name, 'unseen')}"
            + (" (no amount found)" if name in self.references and name not in self.with_basis else "")
            for name in _COSTS
        )
        return (
            f"All-in budget check (mentions only): {leads}. Verify amounts for the same trim, date "
            "and location. A list price cannot establish affordability. If a missing fee can flip "
            "the choice, verify it in scope or give the remaining allowance and qualify the ranking."
        )
