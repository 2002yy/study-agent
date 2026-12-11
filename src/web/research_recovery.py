"""Bounded search/read recovery. Relevance is not semantic support or truth."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import partial
import hashlib
import os
import re
import time
from typing import Any, Callable
from urllib.parse import urlparse

from src.web.source_assessment import assess_sources
from src.web.recovery_candidates import CandidateScheduler
from src.web.tool_evidence import _public_url, evidence_tool_calls
from src.web.research.official_resolver import OfficialPlan, official_plan
from src.web.research.official_doc_index import (
    OFFICIAL_DOCUMENT_INDEXES,
    discover_official_index,
    has_facet_document,
    parse_official_index_links,
)
from src.web.research.facet_coverage import (
    GapStep,
    assess_coverage,
    community_hosts_for,
    next_gap_step,
    plan_facets,
)
from src.web.query_normalizer import normalize_web_query
from src.web.read_budget import (
    looks_like_media_url,
    looks_like_pdf_url,
    read_budget_seconds,
)
from src.web.site_pool import platform_read_allowed, platform_url_allowed


class RecoveryCancelled(RuntimeError):
    pass


class RecoveryDeadline(TimeoutError):
    """The research window ended; provider timeouts are separately recoverable."""


@dataclass(frozen=True)
class RecoveryBudget:
    mode: str
    hard_seconds: float
    finalization_reserve: float
    base_reads: int
    recovery_reads: int
    max_queries: int
    max_source_chars: int
    max_total_chars: int

    @property
    def max_reads(self) -> int:
        return self.base_reads + self.recovery_reads


@dataclass(frozen=True)
class _Phase:
    """One bounded search step.

    ``facet_id`` links a planned question's step to the coverage check, so a
    step whose question was already answered by earlier reads can be pointed at
    a question that is still missing instead of repeating itself.
    """

    kind: str
    query: str
    cap: int
    facet_id: str = ""
    gap_reason: str = ""
    gap_host: str = ""
    site_key: str = ""


LOOKUP_BUDGET = RecoveryBudget("lookup", 60, 10, 2, 1, 2, 6000, 16000)
#: Standard research is allowed to follow more than one lead. The old 180s /
#: 5-read window made a multi-facet question stop while sources were still
#: readable. The spend ledger remains the hard cost boundary; these are time and
#: volume guards, not quality targets.
STANDARD_BUDGET = RecoveryBudget("standard", 300, 15, 8, 12, 12, 6000, 48000)

#: A source the user typed is not a search result: read it first, bounded.
USER_SUPPLIED_MAX_URLS = 3


def recovery_summary(calls: list[dict[str, Any]]) -> dict[str, Any] | None:
    return next(
        (
            dict(call["result"])
            for call in reversed(calls)
            if call.get("name") == "research_recovery"
            and isinstance(call.get("result"), dict)
        ),
        None,
    )


def model_targets(query: str) -> list[tuple[str, str]]:
    # Unicode word boundaries would miss names immediately next to Chinese.
    return list(
        dict.fromkeys(
            (m.group(1), m.group(2))
            for m in re.finditer(
                r"(?<![A-Za-z0-9])([A-Za-z][A-Za-z_-]*?)[\s_-]*(\d+(?:\.\d+)+)(?![\d.])",
                query,
            )
        )
    )


def recovery_budget(
    query: str, query_plan: list[dict[str, str]] | None = None
) -> RecoveryBudget:
    # A typed media/PDF source needs room for download + transcription/parse,
    # not the ordinary page window. The total window still caps the read.
    if any(
        looks_like_media_url(url) or looks_like_pdf_url(url)
        for url in _user_supplied_urls(query)
    ):
        return STANDARD_BUDGET
    if len(model_targets(query)) > 1 or re.search(
        r"比较|对比|区别|优缺点|多来源|综合|调查|compare|versus|\bvs\b",
        query,
        re.IGNORECASE,
    ):
        return STANDARD_BUDGET
    # A question can be multi-facet without naming two versions or saying
    # "compare" ("keep WAL or migrate, and tell me the triggers and steps").
    # The interpreter's own plan is the honest signal: two or more distinct
    # research questions need the standard window, otherwise the second facet
    # is never searched at all.
    if planned_questions(query_plan) >= 2 or (
        query_plan and len(query_plan) > LOOKUP_BUDGET.max_queries
        and any(row.get("site_key") for row in query_plan)
    ):
        return STANDARD_BUDGET
    return LOOKUP_BUDGET


def _coverage_stop_enabled() -> bool:
    """Early completion is opt-in until a real run measures it.

    Retargeting a search slot and reporting coverage are always on: they cannot
    make a run read less. Stopping early can, so it needs its own measurement
    before it becomes the default.
    """

    return (os.getenv("WEB_RESEARCH_COVERAGE_STOP", "") or "").strip().casefold() in {
        "1", "true", "yes", "on",
    }


def _user_supplied_urls(query: str) -> tuple[str, ...]:
    """Public URLs the user typed, in order, bounded and de-duplicated.

    These are read addresses, not search terms. Trailing prose punctuation and
    markdown wrappers are stripped; private/local targets stay excluded by the
    same ``_public_url`` rule the gateway uses.
    """

    found: list[str] = []
    for raw in re.findall(r"https?://[^\s<>\"'）)，。；;、\]]+", str(query or "")):
        candidate = raw.rstrip(".,;:!?)]}>")
        url = _public_url(candidate)
        if url and url not in found:
            found.append(url)
        if len(found) >= USER_SUPPLIED_MAX_URLS:
            break
    return tuple(found)


def user_supplied_urls(query: str) -> tuple[str, ...]:
    """Public URLs the user typed, for admission by the evidence gate."""

    return _user_supplied_urls(query)


def _strip_user_urls(query: str) -> str:
    """Drop typed URLs from the search surface; they are read, not searched."""

    cleaned = re.sub(
        r"https?://[^\s<>\"'）)，。；;、\]]+", " ", str(query or "")
    )
    cleaned = " ".join(cleaned.split())
    return cleaned or str(query or "").strip()


def _provider_call_seconds(gateway: Any) -> float:
    """Per-call ceiling for one provider invocation.

    The site pool visits several sites inside one call, so the 8s single-provider
    ceiling aborted every pool search with ``provider_call_timeout`` and the turn
    fell back to "no evidence". The ceiling must cover what the pool is allowed to
    spend (its budget plus the fallback reserve), otherwise the outer timer cuts a
    legal search short. Every other strategy keeps 8s.
    """

    seconds = 8.0
    if getattr(gateway, "search_strategy", "") != "browse_sites":
        return seconds
    try:
        pool = float(os.getenv("WEB_SITE_POOL_TOTAL_SECONDS", "20"))
        reserve = float(os.getenv("WEB_SEARCH_FALLBACK_RESERVE_SECONDS", "4"))
    except ValueError:
        pool, reserve = 20.0, 4.0
    return max(seconds, min(30.0, pool + reserve + 1.0))


def planned_questions(query_plan: list[dict[str, str]] | None) -> int:
    """How many distinct research questions a plan actually asks for."""

    if not query_plan:
        return 0
    rows = [row for row in query_plan if isinstance(row, dict)]
    ids = {str(row.get("rq_id") or "").strip() for row in rows}
    ids.discard("")
    if ids:
        return len(ids)
    queries = {str(row.get("query") or "").strip() for row in rows}
    queries.discard("")
    return len(queries)


def target_identity_pattern(target: tuple[str, str]) -> re.Pattern[str]:
    """Match one named version, allowing only a canonical zero-patch alias.

    A two-component target such as Python 3.14 may appear in release material
    as Python 3.14.0. Non-zero patches and adjacent minor versions remain
    distinct identities.
    """
    name, version = target
    parts = version.split(".")
    digits = r"[\s._-]*".join(re.escape(part) for part in parts)
    if len(parts) == 2:
        digits += r"(?:[\s._-]+0)?"
    return re.compile(
        rf"(?<![A-Za-z0-9]){re.escape(name.rstrip('_-'))}[\s._-]*{digits}(?![\d.])",
        re.IGNORECASE,
    )


#: Official documentation homes for technologies a research question names.
#: This is a discovery hint (one scoped query), not an answer: a page still has
#: to be read and judged before it can support anything.
_DOC_DOMAINS: dict[str, str] = {
    "sqlite": "sqlite.org",
    "postgresql": "postgresql.org",
    "postgres": "postgresql.org",
    "fastapi": "fastapi.tiangolo.com",
    "python": "docs.python.org",
    "docker": "docs.docker.com",
    "redis": "redis.io",
    "nginx": "nginx.org",
    "kubernetes": "kubernetes.io",
}

_STOPWORDS = {
    "the", "and", "or", "for", "with", "from", "this", "that", "should", "what",
    "how", "why", "when", "which", "are", "is", "to", "of", "in", "on", "vs",
    "a", "an", "do", "does", "can", "my", "we", "i",
}


def documentation_domains(query: str, rewritten: str = "") -> tuple[str, ...]:
    """Domains worth one scoped query for the technologies this question names."""

    text = f"{query} {rewritten}".casefold()
    found: list[str] = []
    for name, domain in _DOC_DOMAINS.items():
        if re.search(rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])", text):
            if domain not in found:
                found.append(domain)
    return tuple(found[:2])


def ascii_topics(query: str, limit: int = 6) -> str:
    """English/ASCII tokens of a mixed-language question, for a scoped query.

    A Chinese question sent to ``site:sqlite.org`` finds dictionary pages; the
    product names (SQLite, WAL, FastAPI) are what the engine can match.
    """

    tokens: list[str] = []
    for token in re.findall(r"[A-Za-z][A-Za-z0-9.+#-]{1,}", str(query or "")):
        if token.casefold() in _STOPWORDS or token in tokens:
            continue
        tokens.append(token)
        if len(tokens) >= limit:
            break
    return " ".join(tokens)


#: Names that identify a product rather than the topic being asked about.
_TECH_NAMES = {name.casefold() for name in _DOC_DOMAINS} | {"postgres"}
_GENERIC_TOPICS = {
    "worker", "workers", "app", "application", "database", "index",
    "indexing", "service", "server", "backend",
}


def documentation_query(domain: str, query: str) -> str:
    """A focused ``site:`` query: the product name plus the question's topic.

    ``site:sqlite.org FastAPI SQLite worker WAL PostgreSQL`` returns nothing;
    ``site:sqlite.org SQLite WAL`` returns the WAL page. Everything that names
    *other* products or the deployment shape is noise for a scoped query.
    """

    label = next(
        (name for name, mapped in _DOC_DOMAINS.items() if mapped == domain), ""
    )
    topics = [
        token for token in ascii_topics(query, limit=12).split()
        if token.casefold() not in _TECH_NAMES
        and token.casefold() not in _GENERIC_TOPICS
    ]
    parts = [label.capitalize() if label else "", *topics[:2]]
    return f"site:{domain} {' '.join(part for part in parts if part)}".strip()


def _rewrite(query: str) -> tuple[str, tuple[str, ...]]:
    spaced = re.sub(r"(?<=[A-Za-z])(?=\d)", " ", query)
    if model_targets(spaced):
        # Keep named models/comparison subjects while removing standalone
        # question clauses that swamp a search engine's entity lookup. The
        # full original question remains the answer target and durable query.
        spaced = re.sub(
            r"(?:是什么|性能如何|表现如何|性能怎么样|对比(?:如何)?)"
            r"(?=[？?，,；;。]|$)",
            " ",
            spaced,
        )
        spaced = " ".join(re.sub(r"[？?，,；;。]+", " ", spaced).split())
    if re.search(r"opus|claude|sonnet|haiku", spaced, re.IGNORECASE):
        if "claude" not in spaced.casefold():
            if spaced.startswith("site:") and " " in spaced:
                scope, topic = spaced.split(" ", 1)
                spaced = f"{scope} Claude {topic}"
            else:
                spaced = f"Claude {spaced}"
        return spaced, ("anthropic.com", "platform.claude.com")
    return spaced, ()


def _recover_official_index_candidates(
    candidates: list[dict[str, Any]],
    *,
    search_query: str,
    calls: list[dict[str, Any]],
    official_index_cache: dict[str, dict[str, object]],
    invoke: Callable[..., Any],
) -> list[dict[str, Any]]:
    """Expand one missing facet from a known official directory.

    Mutate only the caller-owned trace and per-run index cache; the caller
    retains search/read accounting and all evidence decisions.
    """
    facet_domains = documentation_domains(search_query)
    for doc_domain in facet_domains:
        if doc_domain not in OFFICIAL_DOCUMENT_INDEXES:
            continue
        previous = [
            {"url": str(call.get("arguments", {}).get("url") or ""),
             "title": str(call.get("result", {}).get("content") or "")[:120]}
            for call in calls
            if call.get("name") == "web_read"
            and call.get("result", {}).get("ok") is True
            and call.get("result", {}).get("answer_eligible") is not False
        ]
        if has_facet_document(
            [*candidates, *previous],
            domain=doc_domain,
            facet_query=search_query,
        ):
            continue
        cached = official_index_cache.get(doc_domain)
        if cached is None:
            try:
                cached = invoke(
                    partial(
                        discover_official_index,
                        doc_domain,
                        search_query,
                    )
                )
            except (RecoveryCancelled, RecoveryDeadline):
                raise
            except Exception as exc:
                cached = {"status": "unavailable", "reason": type(exc).__name__}
            official_index_cache[doc_domain] = cached
        index_html = cached.get("html")
        found = parse_official_index_links(
            str(index_html),
            index_url=str(cached.get("index_url") or ""),
            domain=doc_domain,
            facet_query=search_query,
        ) if isinstance(index_html, str) else []
        if not found:
            continue
        calls.append({
            "name": "web_search",
            "arguments": {
                "query": search_query,
                "recovery_stage": "official_document_index",
                "index_url": cached["index_url"],
            },
            "result": {
                "status": "ok",
                "reason": "links_parsed_from_official_document_index",
                "source_index_url": cached["index_url"],
                "results": found,
            },
        })
        # The directory's own URL is a discovery aid, not a
        # substitute for the child evidence it points to.
        candidates = [
            *found,
            *(item for item in candidates
              if str(item.get("url") or item.get("link") or "")
              != str(cached["index_url"])),
        ]
        break  # one official index per facet, not a broad crawl
    return candidates


@dataclass(frozen=True)
class _InitialSearchPlan:
    user_urls: tuple[str, ...]
    rewritten: str
    domains: tuple[str, ...]
    doc_domains: tuple[str, ...]
    markers: list[re.Pattern[str]]
    literal_topic: str
    phases: list[_Phase]
    scoped: bool
    allowed_sites: tuple[str, ...]
    query_plan: list[dict[str, str]] | None


def _build_initial_search_plan(
    query: str,
    query_plan: list[dict[str, str]] | None,
    budget: RecoveryBudget,
    *,
    multi_facet: bool,
) -> _InitialSearchPlan:
    """Construct search advice and source bounds without performing any reads."""
    user_urls = _user_supplied_urls(query)
    search_topic = normalize_web_query(_strip_user_urls(query)).canonical_query
    rewritten, domains = _rewrite(search_topic)
    doc_domains = () if domains else documentation_domains(query, rewritten)
    markers = [target_identity_pattern(target) for target in model_targets(rewritten)]
    # A bare short Chinese topic must appear whole in the body. Matching only
    # one character (e.g. a surname dictionary entry) is not topic evidence.
    literal_topic = search_topic.strip() if re.fullmatch(r"[\u3400-\u9fff]{2,4}", search_topic.strip()) else ""
    if domains:
        # An official release plan already knows its exact homes; keep the
        # existing OR scope over them.
        authority_query = f"({' OR '.join(f'site:{d}' for d in domains)}) {rewritten}"
    elif doc_domains:
        # A documentation question needs the product name and one topic, not
        # the whole sentence (which may be Chinese).
        authority_query = documentation_query(doc_domains[0], query)
    else:
        authority_query = f"{rewritten} official documentation"
    # Initial/alternate reads cannot consume the final authority recovery slots.
    phases = [_Phase("initial", search_topic, 2)]
    if budget.mode == "lookup":
        phases.append(_Phase("authoritative_domain", f"{authority_query} release models documentation", 1))
    else:
        phases.extend([
            _Phase("query_rewrite", f"{rewritten} official", 1),
            _Phase("authoritative_domain", authority_query, 1),
            _Phase("page_type_refinement", f"{authority_query} models release API documentation", 1),
        ])
    scoped = any(row.get("site_key") for row in query_plan or [])
    allowed_sites = (
        tuple(dict.fromkeys(row["site_key"] for row in query_plan))
        if query_plan and all(row.get("site_key") for row in query_plan) else ()
    )
    if query_plan and scoped:
        # A scoped plan is already a statement of source intent. Automatic
        # authority and gap searches could widen it beyond the user's request.
        phases = [
            _Phase("semantic_query", row["query"], 1, facet_id=row["rq_id"],
                   site_key=row.get("site_key", ""))
            for row in query_plan
        ]
    elif query_plan:
        # Apply the existing entity spelling normalizer to *search advice*, not
        # the immutable original question. Official recovery runs before the
        # comparison tail can consume all remaining reads.
        query_plan = [{**row, "query": _rewrite(normalize_web_query(row["query"]).canonical_query)[0]}
                      for row in query_plan]
        planned = query_plan[: min(3, budget.max_queries - 1)]
        official_query = next(
            (row["query"] for row in query_plan if re.match(r"^site:[A-Za-z0-9.-]+\s", row["query"])),
            f"site:{domains[0]} {rewritten}" if domains
            else documentation_query(doc_domains[0], query) if doc_domains
            else authority_query,
        )
        # The live RSS fallback returned generic homepages when release/date/
        # schedule padding was appended, but found the exact official release
        # for the scoped entity/version. This is a discovery query only: the
        # immutable original question and its requested facets stay intact.
        scope = re.match(r"^(site:[A-Za-z0-9.-]+)\s", official_query)
        if scope and model_targets(query):
            entities = " ".join(f"{name} {version}" for name, version in model_targets(query))
            official_query = _rewrite(f"{scope.group(1)} {entities}")[0]
        # A multi-question plan should not spend two reads on its first facet
        # before other facets get their own search/read opportunity.
        phases = [_Phase("semantic_query", planned[0]["query"],
                         cap=1 if multi_facet else 2,
                         facet_id=str(planned[0].get("rq_id") or "")),
                  _Phase("authoritative_domain", official_query, 1)] + [
                      _Phase("semantic_query", row["query"], 1,
                             facet_id=str(row.get("rq_id") or ""))
                      for row in planned[1:] if row["query"] != official_query]
    return _InitialSearchPlan(
        user_urls=user_urls,
        rewritten=rewritten,
        domains=domains,
        doc_domains=doc_domains,
        markers=markers,
        literal_topic=literal_topic,
        phases=phases,
        scoped=scoped,
        allowed_sites=allowed_sites,
        query_plan=query_plan,
    )


@dataclass(frozen=True)
class _BoundedRecoveryCalls:
    """Per-run call boundary; no ownership of trace, evidence or spend counters."""

    gateway: Any
    should_cancel: Callable[[], bool]
    monotonic: Callable[[], float]
    deadline: float

    def active(self) -> None:
        if self.should_cancel():
            raise RecoveryCancelled("Research cancelled by user")
        if self.monotonic() >= self.deadline:
            raise RecoveryDeadline("finalization_reserve_preserved")

    def invoke(self, fn: Callable[[], Any], *, cap_seconds: float | None = None) -> Any:
        self.active()
        call_deadline = min(
            self.deadline, self.monotonic() + (
                cap_seconds if cap_seconds is not None else _provider_call_seconds(self.gateway)
            )
        )
        # Only the caller owns trace/persistence. A late network worker cannot
        # publish, and a new request never waits behind an old blocked worker.
        pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="research-recovery")
        future = pool.submit(fn)
        try:
            while True:
                self.active()
                remaining = call_deadline - self.monotonic()
                if remaining <= 0:
                    raise TimeoutError("provider_call_timeout")
                try:
                    return future.result(timeout=min(0.1, remaining))
                except FutureTimeout:
                    if future.done():
                        raise
        finally:
            future.cancel()
            pool.shutdown(wait=False, cancel_futures=True)


def _dispatch_recovery_search(
    step: _Phase,
    *,
    gateway: Any,
    invoke: Callable[..., Any],
) -> dict[str, Any]:
    """One search slot: use a real community page, then a fast fallback.

    The browser search does not create evidence; the caller still runs the
    regular candidate assessment and ``web_read``. The old gateway protocol
    stays valid for fixtures and deployments without a community adapter.
    """

    if step.site_key:
        search_site = getattr(gateway, "search_site", None)
        if not callable(search_site):
            return {"status": "unavailable", "reason": "site_search_unavailable", "results": []}
        return invoke(lambda: search_site(step.query, site_key=step.site_key, max_results=5))
    browser = getattr(gateway, "search_community_site", None)
    if (
        step.gap_reason != "missing_community_source"
        or not step.gap_host
        or not callable(browser)
    ):
        return invoke(lambda: gateway.search_exact(step.query, max_results=5))
    try:
        community = invoke(
            lambda: browser(step.query, host=step.gap_host, max_results=5),
            cap_seconds=12.0,
        )
        if not isinstance(community, dict):
            raise ValueError("invalid_community_search_result")
    except (RecoveryCancelled, RecoveryDeadline):
        raise
    except Exception as exc:
        failure = "timeout" if isinstance(exc, TimeoutError) else "provider_error"
        community = {
            "status": "unavailable", "reason": failure,
            "results": [], "providers_attempted": ["community_browser"],
            "provider_outcomes": [{"provider": "community_browser", "status": "failed",
                                   "reason": failure, "result_count": 0}],
        }
    if community.get("status") == "ok" and community.get("results"):
        return community
    # A login wall, zero results, or a provider error on the *one* selected
    # community site must not suppress the old broad-discovery fallback.
    fallback = invoke(lambda: gateway.search_exact(step.query, max_results=5))
    if not isinstance(fallback, dict):
        raise ValueError("invalid_search_result")
    return {
        **fallback,
        "community_browser": {
            "status": community.get("status"),
            "reason": community.get("reason"),
            "host": step.gap_host,
        },
        "site_outcomes": community.get("site_outcomes", []),
        "providers_attempted": [
            *community.get("providers_attempted", []),
            *fallback.get("providers_attempted", []),
        ],
        "provider_outcomes": [
            *community.get("provider_outcomes", []),
            *fallback.get("provider_outcomes", []),
        ],
    }


@dataclass
class _RecoveryCounters:
    """Caller-owned counters for one recovery run, never shared with workers."""

    searches: int = 0
    reads: int = 0
    used_chars: int = 0
    recovery_reads: int = 0
    authority_queries: int = 0
    rewrites: int = 0
    provider_failures: int = 0
    duplicate_queries_skipped: int = 0

    def record_search_phase(self, phase: str) -> None:
        # Count logical phases, not physical provider calls. Typed URLs are
        # reads; official resolver phases still consume the existing slot.
        if phase != "user_supplied":
            self.searches += 1
        if phase in {"authoritative_domain", "page_type_refinement"}:
            self.authority_queries += 1
        if phase in {"query_rewrite", "page_type_refinement", "gap_fill"}:
            self.rewrites += 1

    def activity_fields(self) -> dict[str, int]:
        """Project scalar counters into a detached checkpoint payload."""
        return {
            "searches": self.searches,
            "reads": self.reads,
            "used_chars": self.used_chars,
            "recovery_reads": self.recovery_reads,
            "query_rewrites": self.rewrites,
            "authority_queries": self.authority_queries,
        }


@dataclass
class _RecoveryJournal:
    """Run-local trace and dispositions; checkpoint payloads own their rows."""

    query: str
    budget: RecoveryBudget
    started: float
    monotonic: Callable[[], float]
    counters: _RecoveryCounters
    scheduler: CandidateScheduler
    calls: list[dict[str, Any]] = field(default_factory=list)
    dispositions: dict[str, dict[str, str]] = field(default_factory=dict)
    gap_steps: list[dict[str, str]] = field(default_factory=list)

    def disposition(self, url: str, state: str, reason: str = "") -> None:
        if url and self.dispositions.get(url, {}).get("state") != "dispatched":
            self.dispositions[url] = {"candidate_id": url, "state": state, "reason": reason}

    def record_gap(self, gap: GapStep, cap: int) -> _Phase:
        self.gap_steps.append(gap.to_dict())
        return _Phase("gap_fill", gap.query, cap, facet_id=gap.facet_id,
                      gap_reason=gap.reason, gap_host=gap.host)

    def checkpoint(
        self, state: str, reason: str, *,
        covered: int, required: int, coverage: Any, coverage_stop: bool = False,
    ) -> None:
        if state != "needs_more_research":
            for row in self.dispositions.values():
                if row["state"] in {"eligible", "discovered"}:
                    row.update(state="run_blocked", reason=reason)
        self.calls.append(
            {
                "name": "research_recovery",
                "arguments": {"query": self.query},
                "result": {
                    "query": self.query,
                    "status": state,
                    "reason": reason,
                    "mode": self.budget.mode,
                    **self.counters.activity_fields(),
                    "target_coverage": {
                        "covered": covered,
                        "required": required,
                    },
                    "question_coverage": "not_semantically_evaluated",
                    "facet_coverage": (
                        coverage.to_dict() if coverage is not None else None
                    ),
                    "gap_steps": [dict(row) for row in self.gap_steps],
                    "coverage_stop": coverage_stop,
                    "duplicate_queries_skipped": self.counters.duplicate_queries_skipped,
                    "candidate_scheduler": self.scheduler.snapshot(),
                    "candidate_dispositions": [dict(row) for row in self.dispositions.values()],
                    "provider_failures": self.counters.provider_failures,
                    "stop_reason": {
                        "evidence_saturation": "EVIDENCE_SATURATED",
                        "provider_exhausted": "PROVIDER_EXHAUSTED",
                        "deadline_exhausted": "DEADLINE_EXHAUSTED",
                        "candidate_exhausted": "CANDIDATE_EXHAUSTED",
                        "budget_exhausted": "BUDGET_EXHAUSTED",
                        "hard_tool_failure": "BLOCKED_EXTERNAL",
                        "cancelled": "CANCELLED",
                        "read_backed": "READ_BACKED_PROGRESS",
                    }.get(state, "NEEDS_MORE_RESEARCH"),
                    "limits": {
                        "reads": self.budget.max_reads,
                        "queries": self.budget.max_queries,
                        "chars": self.budget.max_total_chars,
                        "source_chars": self.budget.max_source_chars,
                        "hard_seconds": self.budget.hard_seconds,
                        "finalization_reserve": self.budget.finalization_reserve,
                    },
                    "elapsed_seconds": round(self.monotonic() - self.started, 3),
                },
            }
        )

    def reject(self, url: str, reason: str) -> None:
        self.disposition(url, "filtered", reason)
        self.calls.append(
            {
                "name": "research_candidate",
                "arguments": {"url": url},
                "result": {"status": "rejected", "reason": reason},
            }
        )


def _normalize_recovery_body(
    body: dict[str, Any],
    *,
    limit: int,
    counters: _RecoveryCounters,
    read_started_at: str,
) -> tuple[dict[str, Any], str, str]:
    """Bound the returned body, charge its retained text, and preserve proof.

    The digest returned for duplicate detection is local to the retained text.
    An official reader's own integrity proof is deliberately not replaced.
    This helper does not decide evidence eligibility.
    """
    content = body.get("content") or body.get("readme") or ""
    content = content if isinstance(content, str) else ""
    field = "content" if body.get("content") else "readme"
    body = {**body, field: content[:limit]}
    if len(content) > limit:
        body["truncated"] = True
    content = content[:limit]
    counters.used_chars += len(content)
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
    # Preserve reader-owned integrity proof. Rehashing an official
    # result here would erase an invalid/truncated source digest.
    if body.get("method") != "official_metadata_http_v2":
        body["content_sha256"] = digest
    body.update(
        read_started_at=read_started_at,
        read_completed_at=datetime.now(timezone.utc).isoformat(),
    )
    return body, content, digest


def _assess_recovery_body(
    body: dict[str, Any],
    *,
    content: str,
    digest: str,
    url: str,
    phase: str,
    query: str,
    plan: OfficialPlan | None,
    markers: list[re.Pattern[str]],
    literal_topic: str,
    body_digests: set[str],
) -> tuple[set[int], bool]:
    """Apply existing body refusals in order, without granting evidence.

    Mutate the caller's normalized body only. Return target matches and
    whether the duplicate-body branch won; the caller owns novelty accounting
    and the history of observed digests.
    """
    duplicate = False
    matches = {
        i for i, marker in enumerate(markers) if marker.search(content)
    }
    from src.web.research.official_resolver import verified_opus_identity, verified_python_identity, verified_release_identity

    verified_python = bool(phase == "official_resolver" and plan
                           and verified_python_identity(plan, url, body))
    verified_opus = bool(phase == "official_resolver" and plan
                         and verified_opus_identity(plan, url, body))
    verified_release = bool(phase == "official_resolver" and plan
                            and verified_release_identity(plan, url, body))
    verified_official = verified_python or verified_opus or verified_release
    if verified_official:
        matches.update(range(len(markers)))
    if plan and body.get("method") == "official_metadata_http_v2" and plan.version and body.get("source_version") != plan.version and not verified_official:
        body.update(answer_eligible=False, adequacy_reason="requested_official_version_mismatch")
    elif markers and not matches and not verified_official:
        body.update(
            answer_eligible=False,
            adequacy_reason="requested_model_version_absent",
        )
    elif literal_topic and literal_topic not in content:
        body.update(
            answer_eligible=False, adequacy_reason="literal_topic_absent"
        )
    elif content and digest in body_digests:
        body.update(answer_eligible=False, adequacy_reason="duplicate_body")
        duplicate = True
    elif phase != "official_resolver" and not markers:
        assessed, _ = assess_sources(
            [{"title": content, "url": url}], canonical_query=query
        )
        if not assessed or assessed[0]["assessment"]["directness"] not in {
            "direct_title", "direct_snippet", "contextual"
        }:
            body.update(
                answer_eligible=False, adequacy_reason="unrelated_body"
            )
    return matches, duplicate


@dataclass(frozen=True)
class _RecoveryReadResult:
    body: dict[str, Any]
    content: str
    digest: str
    matches: set[int]
    duplicate: bool


@dataclass(frozen=True)
class _AdmittedRecoveryReader:
    """Execute a dispatched candidate without owning phase admission or evidence."""

    boundary: _BoundedRecoveryCalls
    journal: _RecoveryJournal
    initial_plan: _InitialSearchPlan
    official_plan: OfficialPlan | None

    def read(
        self, url: str, *, limit: int, phase: str, body_digests: set[str],
    ) -> _RecoveryReadResult:
        read_started_at = datetime.now(timezone.utc).isoformat()
        read_seconds = read_budget_seconds(
            url,
            remaining=self.boundary.deadline - self.boundary.monotonic(),
            page_seconds=8.0,
        )
        try:
            body = self.boundary.invoke(
                lambda: self.boundary.gateway.read(
                    url,
                    max_chars=limit,
                    timeout=read_seconds,
                ),
                cap_seconds=read_seconds,
            )
            if not isinstance(body, dict):
                raise ValueError("invalid_read_result")
        except (RecoveryCancelled, RecoveryDeadline):
            self.journal.calls.append({"name": "web_read", "arguments": {"url": url, "max_chars": limit},
                          "result": {"ok": False, "url": url, "error_code": "read_interrupted",
                                     "read_started_at": read_started_at,
                                     "read_completed_at": datetime.now(timezone.utc).isoformat()}})
            raise
        except Exception as exc:
            body = {
                "ok": False,
                "url": url,
                "error": f"{type(exc).__name__}: {exc}",
            }
        if body.get("ok") is True and not platform_read_allowed(body, url, self.initial_plan.allowed_sites):
            body = {"ok": False, "url": url, "error_code": "outside_platform_scope"}
        if self.journal.scheduler.finish(url, body):
            self.journal.counters.provider_failures += 1
        body, content, digest = _normalize_recovery_body(
            body, limit=limit, counters=self.journal.counters,
            read_started_at=read_started_at,
        )
        matches, duplicate = _assess_recovery_body(
            body, content=content, digest=digest, url=url,
            phase=phase, query=self.journal.query, plan=self.official_plan,
            markers=self.initial_plan.markers,
            literal_topic=self.initial_plan.literal_topic, body_digests=body_digests,
        )
        return _RecoveryReadResult(body, content, digest, matches, duplicate)


@dataclass
class _RecoveryCandidateSelection:
    """Own discovery fallback and candidate ranking; never reserve a read slot."""

    boundary: _BoundedRecoveryCalls
    journal: _RecoveryJournal
    initial_plan: _InitialSearchPlan
    official_plan: OfficialPlan | None
    multi_facet: bool
    official_index_cache: dict[str, dict[str, object]] = field(default_factory=dict)

    def select(self, result: dict[str, Any], step: _Phase) -> list[dict[str, Any]]:
        items = result.get("results")
        candidates = (
            [v for v in items if isinstance(v, dict)
             and platform_url_allowed(str(v.get("url") or v.get("link") or ""), self.initial_plan.allowed_sites)]
            if isinstance(items, list)
            else []
        )
        # An official directory is a bounded discovery fallback when a
        # planned facet has no discovered, topic-specific official page.
        # Search errors stay visible in the original web_search event.
        # Directory HTML is never evidence and never enters the writer.
        if not self.initial_plan.scoped and step.kind == "semantic_query" and self.initial_plan.query_plan:
            candidates = _recover_official_index_candidates(
                candidates, search_query=step.query, calls=self.journal.calls,
                official_index_cache=self.official_index_cache, invoke=self.boundary.invoke,
            )
        for item in candidates:
            self.journal.disposition(str(item.get("url") or item.get("link") or ""), "discovered")
        # Rank this phase's results against the question it searched for.
        # The full multi-facet user question dilutes short, exact hits such
        # as an official backup page with unrelated deployment terms.
        selected, rejected = assess_sources(
            candidates,
            canonical_query=step.query if self.multi_facet else self.initial_plan.rewritten,
        )
        for row in selected:
            self.journal.disposition(str(row["assessment"].get("url") or ""), "eligible")
        for candidate in rejected:
            self.journal.reject(
                str(candidate["assessment"].get("url", "")),
                candidate["assessment"]["rejection_reason"],
            )
        selected = self.journal.scheduler.order(selected, self.initial_plan.domains)
        if self.initial_plan.markers:
            # Exact named versions outrank adjacent versions.
            selected.sort(key=lambda row: not any(marker.search(
                str(row["item"].get("title", "")) + " " + str(row["item"].get("snippet", ""))
                + " " + str(row["assessment"].get("url", ""))) for marker in self.initial_plan.markers))
        return selected

    def eligible_url(self, candidate: dict[str, Any], phase: str) -> str:
        """Return a readable candidate URL, or record the existing refusal."""
        assessment = candidate["assessment"]
        url = _public_url(assessment.get("url"))
        # Registry seeds use exact project/paper identity, not lexical
        # overlap between a human paper title and its numeric arXiv URL.
        if phase == "official_resolver" and self.official_plan and url in self.official_plan.urls:
            assessment["worth_reading"] = True
        if not url or not assessment.get("worth_reading"):
            self.journal.reject(url, "unrelated_or_invalid_candidate")
            return ""
        if self.initial_plan.markers and urlparse(url).path.rstrip("/") in {"", "/en", "/zh-CN"}:
            self.journal.reject(url, "generic_homepage_for_version_question")
            return ""
        if rejection := self.journal.scheduler.rejection(url):
            self.journal.reject(url, rejection)
            return ""
        return url


def recover_public_research(
    gateway: Any,
    query: str,
    *,
    should_cancel: Callable[[], bool] = lambda: False,
    budget: RecoveryBudget | None = None,
    monotonic: Callable[[], float] = time.monotonic,
    started_at: float | None = None,
    answer_deadline: float | None = None,
    query_plan: list[dict[str, str]] | None = None,
) -> list[dict[str, Any]]:
    budget = budget or recovery_budget(query, query_plan)
    multi_facet = planned_questions(query_plan) >= 2
    started = monotonic() if started_at is None else started_at
    deadline = min(started + budget.hard_seconds, answer_deadline or float("inf")) - budget.finalization_reserve
    scheduler = CandidateScheduler()
    body_digests: set[str] = set()
    covered: set[int] = set()
    counters = _RecoveryCounters()
    journal = _RecoveryJournal(query, budget, started, monotonic, counters, scheduler)
    calls = journal.calls
    disposition = journal.disposition
    record_gap = journal.record_gap
    initial_plan = _build_initial_search_plan(
        query, query_plan, budget, multi_facet=multi_facet,
    )
    user_urls = initial_plan.user_urls
    domains = initial_plan.domains
    doc_domains = initial_plan.doc_domains
    markers = initial_plan.markers
    phases = initial_plan.phases
    scoped = initial_plan.scoped
    query_plan = initial_plan.query_plan

    bounded_calls = _BoundedRecoveryCalls(
        gateway=gateway, should_cancel=should_cancel,
        monotonic=monotonic, deadline=deadline,
    )
    active = bounded_calls.active
    invoke = bounded_calls.invoke

    plan = None if scoped else official_plan(query)
    if plan and getattr(gateway, "supports_official_metadata", False) is True:
        phases.insert(0, _Phase("official_resolver", query, 2))
    reader = _AdmittedRecoveryReader(bounded_calls, journal, initial_plan, plan)
    candidate_selection = _RecoveryCandidateSelection(
        bounded_calls, journal, initial_plan, plan, multi_facet,
    )

    # Coverage of the *planned questions* and of the *kind* of source the
    # question asks for. Both signals are lexical and advisory: they can stop a
    # search or point it at a missing part of the question, but they never
    # promote a snippet to evidence.
    facets = plan_facets(query_plan, query) if query_plan else ()
    official_hosts = tuple(
        dict.fromkeys(
            host
            for host in (
                *domains,
                *doc_domains,
                *(urlparse(url).hostname or "" for url in (plan.urls if plan else ())),
            )
            if host
        )
    )
    community_hosts = community_hosts_for(query)
    covered_bodies: list[tuple[str, str]] = []
    searched_queries: set[str] = set()
    searched_sites: set[tuple[str, str]] = set()
    blocked_sites: set[str] = set()
    coverage: Any = None
    gap_used = False

    def refresh_coverage() -> Any:
        nonlocal coverage
        if not facets:
            return None
        coverage = assess_coverage(
            facets,
            covered_bodies,
            question=query,
            official_hosts=official_hosts,
            community_hosts=community_hosts,
        )
        return coverage

    def checkpoint(state: str, reason: str, *, coverage_stop: bool = False) -> None:
        journal.checkpoint(
            state, reason, covered=len(covered), required=len(markers),
            coverage=coverage, coverage_stop=coverage_stop,
        )

    last_novel = 0
    last_search_ok = False
    try:
        bounded_phases = phases[: budget.max_queries]
        if user_urls:
            # A typed source is not a search result and must not consume a
            # search slot: read it first, then continue the planned searches.
            bounded_phases.insert(0, _Phase(
                "user_supplied", query, max(1, len(user_urls)),
            ))
        phase_index = 0
        while phase_index < len(bounded_phases):
            step = bounded_phases[phase_index]
            if step.site_key in blocked_sites:
                phase_index += 1
                continue
            # A planned question already answered by earlier reads must not
            # spend its search slot repeating itself; point it at the part of
            # the question that no read has addressed yet. When nothing is
            # missing, the planned query still runs: a lexical hit is a hint,
            # not proof that a better page for this facet does not exist.
            if (
                not scoped
                and step.kind == "semantic_query"
                and step.facet_id
                and coverage is not None
                and len(facets) >= 2
            ):
                status = coverage.status_for(step.facet_id)
                if status is not None and status.covered:
                    gap = next_gap_step(
                        coverage,
                        facets=facets,
                        question=query,
                        official_hosts=official_hosts,
                        searched=searched_queries,
                        skip_facet_ids={step.facet_id},
                    )
                    if gap is not None:
                        step = record_gap(gap, step.cap)
                        bounded_phases[phase_index] = step
            phase, search_query, phase_cap = step.kind, step.query, step.cap
            normalized_query = " ".join(search_query.split()).casefold()
            site_query = (step.site_key, normalized_query)
            already_searched = site_query in searched_sites if step.site_key else normalized_query in searched_queries
            if phase not in {"official_resolver", "user_supplied"} and already_searched:
                # The same query inside one run returns the same rows; a
                # retargeted slot that lands on an already-searched phrase adds
                # nothing and costs a provider round trip. The official resolver
                # does not search the question, so its phase never claims it.
                counters.duplicate_queries_skipped += 1
                phase_index += 1
                continue
            # Phase caps reserve future opportunities; at the final phase there
            # is no later phase to reserve for. Spend unused slots on novel
            # candidates rather than strand a discovered release behind a
            # regional docs redirect. The run's read/char/deadline caps remain.
            if phase_index == len(bounded_phases) - 1:
                phase_cap = budget.max_reads - counters.reads
            active()
            if counters.reads >= budget.max_reads or budget.max_total_chars - counters.used_chars < 500:
                checkpoint("budget_exhausted", "read_or_text_limit")
                return calls
            checkpoint("needs_more_research", phase)
            if step.site_key:
                searched_sites.add(site_query)
            elif phase not in {"official_resolver", "user_supplied"}:
                searched_queries.add(normalized_query)
            counters.record_search_phase(phase)
            try:
                if phase == "official_resolver" and plan:
                    result = {"status": "ok", "reason": "known_official_addresses_not_search_results",
                              "results": [{"url": url, "title": f"{plan.entity} {plan.version} official metadata", "snippet": ""}
                                          for url in plan.urls]}
                elif phase == "user_supplied":
                    result = {
                        "status": "ok",
                        "reason": "user_supplied_sources_not_search_results",
                        "results": [
                            {"url": url, "title": url, "snippet": "user supplied source"}
                            for url in user_urls
                        ],
                    }
                else:
                    result = _dispatch_recovery_search(step, gateway=gateway, invoke=invoke)
                if not isinstance(result, dict):
                    raise ValueError("invalid_search_result")
            except (RecoveryCancelled, RecoveryDeadline):
                raise
            except Exception as exc:
                result = {
                    "status": "unavailable",
                    "reason": f"{type(exc).__name__}: {exc}",
                    "results": [],
                }
            calls.append(
                {
                    "name": (
                        "official_resolve" if phase == "official_resolver"
                        else "user_supplied_sources" if phase == "user_supplied"
                        else "web_search"
                    ),
                    "arguments": {
                        "query": search_query,
                        "max_results": 5,
                        "recovery_stage": phase,
                        "rq_ids": [row["rq_id"] for row in query_plan or []
                                   if row["query"] == search_query and row.get("site_key", "") == step.site_key]
                        or ([step.facet_id] if step.gap_reason and step.facet_id else []),
                        **({"gap_reason": step.gap_reason} if step.gap_reason else {}),
                        **({"gap_host": step.gap_host} if step.gap_host else {}),
                        **({"site_key": step.site_key} if step.site_key else {}),
                    },
                    "result": result,
                }
            )
            if step.site_key and result.get("reason") in {"login_required", "human_action_required"}:
                blocked_sites.add(step.site_key)
            last_search_ok = result.get("status") in {"ok", "empty"}
            if not last_search_ok:
                counters.provider_failures += 1
            if result.get("reason") == "no_search_provider_enabled":
                checkpoint("hard_tool_failure", "no_search_provider_enabled")
                return calls
            if not callable(getattr(gateway, "read", None)):
                checkpoint("hard_tool_failure", "reader_unavailable")
                return calls
            selected = candidate_selection.select(result, step)
            phase_reads = last_novel = 0
            for candidate_index, candidate in enumerate(selected):
                active()
                url = candidate_selection.eligible_url(candidate, phase)
                if not url:
                    continue
                if phase_reads >= phase_cap or counters.reads >= budget.max_reads:
                    for pending in selected[candidate_index:]:
                        disposition(str(pending["assessment"].get("url") or ""), "run_blocked", "read_cap")
                    break
                limit = min(
                    budget.max_source_chars, budget.max_total_chars - counters.used_chars
                )
                if limit < 500:
                    checkpoint("budget_exhausted", "text_limit")
                    return calls
                if counters.reads >= budget.base_reads:
                    counters.recovery_reads += 1
                scheduler.begin(url)
                disposition(url, "dispatched")
                counters.reads += 1
                phase_reads += 1
                last_novel += 1
                result_read = reader.read(
                    url, limit=limit, phase=phase, body_digests=body_digests,
                )
                body = result_read.body
                content = result_read.content
                digest = result_read.digest
                matches = result_read.matches
                duplicate = result_read.duplicate
                if duplicate:
                    last_novel -= 1
                body_digests.add(digest)
                calls.append(
                    {
                        "name": "web_read",
                        "arguments": {"url": url, "max_chars": limit},
                        "result": body,
                    }
                )
                if content and body.get("answer_eligible") is not False:
                    covered_bodies.append((url, content))
                evidence = evidence_tool_calls(calls)
                if evidence and evidence[-1].get("arguments", {}).get("url") == url:
                    covered.update(matches)
                if phase == "official_resolver" and body.get("method") == "official_metadata_http_v2" and evidence:
                    checkpoint("read_backed", "official_fields_read_not_answer_authority")
                    return calls
                enough_targets = not markers or len(covered) == len(markers)
                # Related reads are progress only, not semantic question coverage.
                if (
                    # Multi-facet plans must reach the end-of-phase coverage
                    # refresh and gap planning, even in the last planned phase.
                    not multi_facet
                    and (not scoped or phase_index == len(bounded_phases) - 1)
                    and evidence
                    and enough_targets
                    and (budget.mode == "lookup" or len(evidence) >= 2)
                ):
                    checkpoint("read_backed", "related_discovery_linked_bodies")
                    return calls
            # End of one search step: ask what the read bodies actually cover.
            refresh_coverage()
            if (
                _coverage_stop_enabled()
                and (not scoped or phase_index == len(bounded_phases) - 1)
                and coverage is not None
                and len(facets) >= 2
                and coverage.complete
                and evidence_tool_calls(calls)
            ):
                # Every planned question has a body that mentions it and the
                # source kind is present. Spending the remaining searches on
                # generic padding would add pages, not answers.
                checkpoint("read_backed", "coverage_satisfied_for_planned_questions",
                           coverage_stop=True)
                return calls
            if (
                not scoped
                and not gap_used
                and coverage is not None
                and len(facets) >= 2
                and len(bounded_phases) < budget.max_queries
                and counters.searches < budget.max_queries
                and phase_index + 1 == len(bounded_phases)
            ):
                gap = next_gap_step(
                    coverage,
                    facets=facets,
                    question=query,
                    official_hosts=official_hosts,
                    searched=searched_queries,
                )
                if gap is not None:
                    gap_used = True
                    bounded_phases.append(record_gap(gap, 1))
            phase_index += 1
    except RecoveryDeadline:
        checkpoint("deadline_exhausted", "finalization_reserve_preserved")
        return calls
    except RecoveryCancelled:
        checkpoint("cancelled", "user_cancelled")
        return calls
    evidence = evidence_tool_calls(calls)
    if not evidence and counters.provider_failures:
        checkpoint("provider_exhausted", "external_paths_failed")
    elif not last_novel and last_search_ok and counters.authority_queries:
        checkpoint(
            "evidence_saturation" if evidence else "candidate_exhausted",
            "bounded_evidence_repeated" if evidence else "no_novel_usable_candidates",
        )
    else:
        checkpoint("budget_exhausted", "query_or_read_limit")
    return calls
