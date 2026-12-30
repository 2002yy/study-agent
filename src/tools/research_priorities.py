"""Navigation hints only. A title or phrase never verifies an answer claim."""
from __future__ import annotations

import re
from typing import Any

from src.web.research.facet_coverage import COMMUNITY_CATEGORIES, DOMAIN_COMMUNITY_KEYS, source_need
from src.web.research.read_adequacy import READ_USABLE
from src.web.site_pool import SITES, host_of

_COMMUNITY = tuple(
    host_of(site.home) for site in SITES
    if site.key != "github" and (site.category in COMMUNITY_CATEGORIES or site.key in DOMAIN_COMMUNITY_KEYS)
)
_LIMITED = re.compile(
    r"(?:仅|只)(?:限|要|允许|使用|从|查|用|看|参考|引用|搜|在|去|官方)|不要|禁止|不得|不准|"
    r"\b(?:only|avoid|exclude|do not|don't|site:)", re.I,
)
_CHOICE = re.compile(
    r"选购|买哪|值得买|怎么选|哪款|购入|最低配|入门款|\b(?:buy|buying|which model|worth buying)\b", re.I,
)
_COMPLAINT = re.compile(r"投诉|召回|通病|质量问题|\b(?:complaints?|recalls?|defects?)\b", re.I)
_PRICE = re.compile(r"价格|报价|预算|售价|落地价?|多少钱|免息|\b(?:price|pricing|budget|costs?)\b", re.I)
_SPECS = re.compile(r"官网|官方|厂商|规格|配置表|技术参数|\b(?:official|specifications?|manufacturer)\b", re.I)
_RECORD = re.compile(r"投诉(?:编号|记录|详情|日期|时间|平台)|召回(?:公告|编号)|\b(?:complaint (?:id|record)|recall notice)\b", re.I)
_QUOTE = re.compile(r"指导价|报价|售价|定价|价格表|起售|\b(?:msrp|pricing|list price)\b", re.I)


def _community(domain: str) -> bool:
    return any(domain == host or domain.endswith("." + host) for host in _COMMUNITY)


def prioritize_sources(
    question: str,
    reads: list[tuple[str, str, str, str, dict[str, Any]]],
    unread: list[tuple[str, str, str]],
) -> str:
    """Promote one existing lead per missing signal; leave verification to the model."""
    if _LIMITED.search(question):
        return ""
    choice = _CHOICE.search(question)
    checks = []
    if choice or source_need(question).official:
        checks.append(("manufacturer or official documentation", _SPECS))
    if _COMPLAINT.search(question):
        checks.append(("complaint records or recall notices", _RECORD))
    if _PRICE.search(question):
        checks.append(("current independent pricing with date and terms", _QUOTE))
    if not checks:
        return ""
    has_reports = False
    for _, domain, outcome, _, result in reads:
        if outcome != READ_USABLE or result.get("cross_task") or not domain:
            continue
        if _community(domain) or result.get("discussion") or (
            domain == "github.com" and re.search(r"/(?:issues|discussions|pull)/\d+", str(result.get("url")))
        ):
            has_reports = True
            continue
        body = str(result.get("content") or "")[:12000]
        checks = [(label, pattern) for label, pattern in checks if not pattern.search(body)]
    if not has_reports or not checks:
        return ""
    promoted: list[tuple[str, str, str]] = []
    for _, pattern in checks:
        # Record numbers and dates often occur only in the preview. Use
        # these to locate an original, never to mark a question answered.
        for field in (0, 2):
            match = next((lead for lead in unread if lead not in promoted
                          and not _community(lead[1]) and pattern.search(lead[field])), None)
            if match:
                promoted.append(match)
                break
    unread[:] = promoted + [lead for lead in unread if lead not in promoted]
    return (
        "Source gaps to check after community reads (heuristic only): "
        + ", ".join(label for label, _ in checks)
        + ". Prefer one relevant unread original within user scope over another opinion. "
        "Verify publisher and applicability. Skip resolved or immaterial gaps."
    )
