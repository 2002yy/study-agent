"""Navigation hints only. A title or phrase never verifies an answer claim."""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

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


_GOV = re.compile(r"(?:^|\.)(?:gov|gov\.cn|gov\.uk|gov\.au|go\.jp|gouv\.fr)$")
_REPRINT = re.compile(r"转载|转自|据.{1,15}报道|reprinted|republished|syndicated", re.I)
_ISSUER = re.compile(r"发文机关\s*[|：:]\s*([^|\r\n]{2,80})")
_SOURCE = re.compile(r"来源\s*[：:]\s*([^\s|]{0,100})")
_NOTICE = re.compile(r"公告|公报|通告|召回通知|press release|release notes|advisory", re.I)
_USER_PAGE = re.compile(r"/(?:community|koubei|forums?|discussion[s]?|comments?|bbs|posts?)(?:/|$)", re.I)


def publisher_lead(url: str, title: str, snippet: str, terms: set[str]) -> tuple[int, str]:
    """Rank directions only. An issuer's community post is still user content."""
    parsed = urlsplit(url)
    host = (parsed.hostname or "").rstrip(".")
    if not re.fullmatch(r"[a-z0-9.-]{1,100}", host) or not terms:
        return 0, ""
    if _community(host) or _USER_PAGE.search(parsed.path) or host.split(".")[0] in {"club", "bbs", "forum"}:
        return 0, "community"
    text = (title + " " + snippet[:600]).lower()
    # Government Q&A pages often credit the issuing agency in their own
    # source field. A quoted regulation does not make the Q&A an announcement.
    government = _GOV.search(host)
    issuer = _ISSUER.search(text) if government else None
    credits = _SOURCE.findall(text)
    if _REPRINT.search(text) or (credits and (not issuer or any(
        credit != issuer[1].strip() for credit in credits
    ))):
        return 0, "reprint"
    words = set(re.findall(r"[a-z0-9]+", text))
    if not any(term in words if term.isascii() else term in text for term in terms):
        return 0, ""
    if government:
        return 4, "government notice" if _NOTICE.search(title) else "government"
    # A match between the host and publisher name is a reason to inspect
    # authorship, not a trust grant. Do not match a brand in an arbitrary subdomain.
    labels = host.split(".")
    if len(labels) < 2:
        return 0, ""
    root = labels[-3] if len(labels) >= 3 and labels[-2] in {"com", "co", "org"} else labels[-2]
    tokens = set(re.findall(r"[a-z0-9-]+", title.lower()))
    # A byline or site's own name in an article title does not identify a
    # manufacturer. Require an organization named in the question or a
    # publisher page with matching host and page structure.
    named = len(root) >= 3 and root in terms
    publisher = len(root) >= 3 and root in tokens
    notice = re.search(r"/(?:press|releases?|announcements?)/", parsed.path, re.I)
    product = re.search(r"/(?:products?|models?|specifications|pricing|support)/", parsed.path, re.I)
    home = re.fullmatch(r"([a-z0-9-]+) (?:global home|official site|official website)", title.lower())
    if (named and _NOTICE.search(text)) or ((named or publisher) and notice):
        return 3, "issuer announcement"
    if named or (publisher and product) or (home and len(root) >= 2 and home[1].endswith(root)):
        return 2, "publisher/product"
    return 0, ""


def _prefer_new_leads(
    question: str,
    reads: list[tuple[str, str, str, str, dict[str, Any]]],
    unread: list[tuple[str, str, str]],
    searches: list[tuple[str, int]],
    focus: str,
    followups: tuple[str, ...],
) -> bool:
    """Reorder navigation and report whether a fresh lead matches the model's focus."""
    from src.web.link_discovery import question_terms

    if len(unread) < 2:
        return False
    bodies = [
        str(row["content"])[:12000].lower() for _, _, status, _, row in reads
        if status == READ_USABLE and row.get("content") and not row.get("cross_task")
        and row.get("answer_eligible") is not False
    ]
    focus_terms = question_terms(focus)
    if not bodies and not focus_terms:
        return False
    # Conversational bigrams match incidental prose in long snippets. Use the
    # model's recent search terms there, including any corrected names.
    query_terms = question_terms(" ".join(q for q, _ in searches[-12:]))
    missing = question_terms(question[:1000]) | query_terms
    for body in bodies:
        missing.difference_update(question_terms(body))
    seen: set[str] = set()
    suggested: set[str] = set()
    ranked = []
    directions = [question_terms(q) for q in followups] if bodies and not focus_terms else []
    best: dict[int, tuple[int, int]] = {}
    focused = False
    for index, (title, _, snippet) in enumerate(unread):
        sample = " ".join((snippet or title).lower().split())
        repeated = len(sample) >= 24 and (sample in seen or any(sample in body for body in bodies))
        seen.add(sample)
        title_terms, preview_terms = question_terms(title), question_terms(snippet)
        candidate_terms = title_terms | preview_terms
        relevant = focus_terms & candidate_terms
        terms = title_terms | (preview_terms & query_terms)
        matches = missing & terms
        # Give the first lead per gap a boost so a single topic cannot fill
        # the shortlist as easily. Keep ties in provider order.
        fresh = matches - suggested
        if not repeated:
            focused |= bool(relevant)
            suggested.update(matches)
            # A long query must not crowd shorter investigations out of
            # the shortlist. Tie-break by the original candidate order.
            for route, direction in enumerate(directions):
                score = len(direction & candidate_terms)
                if score > best.get(route, (0, 0))[0]:
                    best[route] = (score, index)
        ranked.append((repeated, -len(relevant), -min(3, len(fresh)), -min(3, len(matches)), index))
    promoted = [best[key][1] for key in sorted(best)]
    order = dict.fromkeys(promoted + [index for *_, index in sorted(ranked)])
    unread[:] = [unread[index] for index in order]
    return focused or bool(best)


def prioritize_sources(
    question: str,
    reads: list[tuple[str, str, str, str, dict[str, Any]]],
    unread: list[tuple[str, str, str]],
    searches: list[tuple[str, int]],
    *, focus: str = "", followups: tuple[str, ...] = (),
) -> str:
    """Promote one existing lead per missing signal; leave verification to the model."""
    if _LIMITED.search(question):
        # A constraint can concern the method rather than the sources. Never
        # suggest a different publisher here. Allow local navigation among
        # pages on the same host when the model supplies a direction.
        if (focus or followups) and unread and unread[0][1] and all(host == unread[0][1] for _, host, _ in unread):
            _prefer_new_leads(question, reads, unread, searches, focus, followups)
        return ""
    focused = _prefer_new_leads(question, reads, unread, searches, focus, followups)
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
    # Generic source hints can fill a gap, but should not override a
    # matching investigation the model already chose.
    if not focused:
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
