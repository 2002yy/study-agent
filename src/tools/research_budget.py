"""Retrieval scheduling and budget limits for the autonomous research loop.

The gate owns per-kind quotas, duplicate suppression, read identity, the
source/read table and the task ledger. The agent only calls it; the loop only
sees a callable. Keeping it here separates retrieval scheduling from run state,
model calls and publication.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from dataclasses import dataclass, replace
from typing import Any, Callable
from urllib.parse import urlsplit

from src.env_config import optional_limit, research_turn_model_call_ceiling
from src.tools.research_catalog import ResearchCatalog
from src.tools.research_decisions import DecisionChecks
from src.tools.research_total import research_total
from src.tools.research_find import find_passages
from src.tools.research_passages import PassageIndex
from src.tools.research_structured import StructuredArchive
from src.tools.research_visual import VisualWorkspace
from src.tools.research_video_timeline import VideoTimeline
from src.tools.research_local_vision import LocalVisionWorker
from src.tools.research_coverage import MAX_UNDERSTANDING_CHARS, ResearchCoverage, coverage_summary
from src.tools.web_agent import _env_flag, _env_int

@dataclass(frozen=True)
class AutonomousBudget:
    max_rounds: int | None
    max_searches: int | None
    max_reads: int | None
    max_model_calls: int | None
    max_tool_calls: int | None
    max_seconds: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "max_rounds": self.max_rounds,
            "max_searches": self.max_searches,
            "max_reads": self.max_reads,
            "max_model_calls": self.max_model_calls,
            "max_tool_calls": self.max_tool_calls,
            "max_seconds": self.max_seconds,
        }



def autonomous_deep_enabled() -> bool:
    return _env_flag("WEB_AUTONOMOUS_DEEP_ENABLED", True)

def autonomous_budget(deep: bool) -> AutonomousBudget:
    """Let the model decide when to finish within time and spending limits."""
    prefix = "WEB_AUTONOMOUS_DEEP" if deep else "WEB_AUTONOMOUS"
    turn = research_turn_model_call_ceiling()
    calls = optional_limit(f"{prefix}_MAX_MODEL_CALLS")
    if turn is not None:
        calls = min(calls, turn - 4) if calls is not None else turn - 4
    rounds = optional_limit(f"{prefix}_MAX_ROUNDS")
    if calls is not None:
        rounds = min(rounds, calls) if rounds is not None else calls
    return AutonomousBudget(
        max_rounds=rounds,
        max_searches=optional_limit(f"{prefix}_MAX_SEARCHES"),
        max_reads=optional_limit(f"{prefix}_MAX_READS"),
        max_model_calls=calls,
        max_tool_calls=optional_limit(f"{prefix}_MAX_TOOL_CALLS"),
        max_seconds=float(
            _env_int(
                f"{prefix}_MAX_SECONDS",
                3600 if deep else 1200,
                minimum=30,
                maximum=7200,
            )
        ),
    )


def _answer_spend_reserve_cny(deep: bool) -> float:
    """Money the research loop must leave for the final answer.

    The default is computed from the actual model price, a conservative answer
    context and an initial answer allowance. An explicit env value still wins
    for experiments; without pricing it falls back to a small fixed reserve.
    """

    env_name = (
        "WEB_AUTONOMOUS_DEEP_ANSWER_RESERVE_CNY"
        if deep
        else "WEB_AUTONOMOUS_ANSWER_RESERVE_CNY"
    )
    raw = os.getenv(env_name)
    if raw is not None and raw != "":
        try:
            return max(0.0, min(float(raw), 10.0))
        except (TypeError, ValueError):
            pass
    try:
        from src.llm_spend_guard import remaining_budget_cny, reservation_cny
        from src.performance_budget import chat_max_tokens

        output = chat_max_tokens("deep" if deep else "standard")
        dynamic = reservation_cny(
            prompt_chars=60_000,
            max_tokens=output,
            attempts=1,
        )
        reserve = max(0.01, dynamic * 1.25)
    except Exception:  # noqa: BLE001 - no pricing configured
        return 0.30 if deep else 0.10
    if (os.getenv("LLM_PROVIDER_PROFILE", "").strip().lower() == "deepseek"
            and not _env_flag("RESEARCH_ANSWER_BOUNDED_POLICY", False)):
        # Reasoning shares the writer's output window. Only raise the default
        # when the run can still spend at least half its balance on research.
        remaining = remaining_budget_cny()
        if remaining is not None and remaining > 2 * reserve:
            thinking = reservation_cny(
                prompt_chars=60_000, max_tokens=output + chat_max_tokens("deep"), attempts=1,
            )
            reserve = max(reserve, min(remaining / 2, thinking * 1.25))
    return reserve

class AutonomousToolBudget:
    """Wrap the existing tools with search/read/wall/tool limits.

    Only the blocked kind is refused: after the search quota the model can still
    read what it found. The wall clock refuses everything. Reads and searches
    receive the remaining wall time so a 5-second remainder cannot start a
    30-second fetch.
    """

    def __init__(
        self,
        execute_tool: Callable[[str, dict[str, Any]], dict[str, Any]],
        budget: AutonomousBudget,
        deadline: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        question: str = "",
        read_execute: Callable[[dict[str, Any], float], dict[str, Any]]
        | None = None,
        search_execute: Callable[[dict[str, Any], float], dict[str, Any]]
        | None = None,
    ) -> None:
        self._execute_tool = execute_tool
        self.recall_room: Callable[[], int | None] | None = None
        self._budget = budget
        self._deadline = deadline
        self._clock = clock
        self._read_execute = read_execute
        self._search_execute = search_execute
        self._lock = threading.Lock()
        self._searches = 0
        self._reads = 0
        self._tool_calls = 0
        self._search_queries: set[str] = set()
        self._resumed_searches: dict[str, dict[str, Any]] = {}
        self._searches_in_flight: set[str] = set()
        self._reads_in_flight: set[tuple[tuple[Any, ...], int]] = set()
        # Attempt-local. Do not carry transient access failures across runs.
        self._read_failures: dict[tuple[Any, ...], tuple[int, float]] = {}
        self._read_cache: dict[tuple[Any, ...], tuple[dict[str, Any], int]] = {}
        self._sources: dict[str, dict[str, Any]] = {}
        self._source_by_url: dict[str, str] = {}
        self._source_counter = 0
        self._reads_by_id: dict[str, dict[str, Any]] = {}
        self._passages = PassageIndex(question)
        self._checks = DecisionChecks(question)
        self._recalled: dict[str, int] = {}
        self._read_counter = 0
        self._coverage = ResearchCoverage()
        self._catalog = ResearchCatalog(question)
        self._structured = StructuredArchive()
        self._question = question
        self.visual = VisualWorkspace()
        self._video_timeline = VideoTimeline()
        self.local_vision = LocalVisionWorker(None)
        self._local_vision_calls = 0
        self.planner_calls: Callable[[], int] = lambda: 0
        self.cancel_requested: Callable[[], bool] = lambda: False
        self._skipped_reads: list[dict[str, Any]] = []
        self._tasks: list[dict[str, str]] = []
        self._task_understanding = ""

    @staticmethod
    def _query_key(arguments: dict[str, Any]) -> str:
        query = " ".join(str(arguments.get("query") or "").split()).casefold()
        site = str(arguments.get("site_key") or "").strip().casefold()
        return f"{site}\x00{query}" if query else ""

    @staticmethod
    def _url_key(arguments: dict[str, Any]) -> str:
        raw = str(arguments.get("url") or "").strip()
        if not raw:
            return ""
        try:
            parts = urlsplit(raw)
        except ValueError:
            return raw.casefold()
        path = parts.path.rstrip("/") or "/"
        query = f"?{parts.query}" if parts.query else ""
        return f"{parts.scheme.casefold()}://{parts.netloc.casefold()}{path}{query}"

    @staticmethod
    def _read_identity(arguments: dict[str, Any]) -> tuple[Any, ...]:
        """The effective read request, not just the URL.

        A section anchor, browser/HTTP mode, video window, OCR toggle, comment
        page and discussion request all change what is being read. Reusing one
        URL must not make those deeper reads impossible.
        """

        raw = str(arguments.get("url") or "")
        try:
            anchor = urlsplit(raw).fragment
        except ValueError:
            anchor = ""

        def integer(name: str, default: int) -> int:
            try:
                return int(arguments.get(name, default) or default)
            except (TypeError, ValueError):
                return default

        return (
            AutonomousToolBudget._url_key(arguments),
            anchor,
            str(arguments.get("mode") or "auto").strip().lower(),
            integer("start_seconds", 0),
            integer("video_seconds", 180),
            bool(arguments.get("include_ocr", False)),
            integer("comment_page", 1),
            bool(arguments.get("include_discussion", False)),
            integer("max_comments", 0),
            integer("audio_seconds", 240),
            json.dumps(arguments.get("browser_view"), sort_keys=True, default=str),
        )

    def _record_read(
        self,
        result: dict[str, Any],
        arguments: dict[str, Any],
        *,
        usable: bool,
        read_id: str | None = None,
    ) -> None:
        """Record one concrete read request under its source.

        A source is one public page or video (S01). A read is one request
        against it: the full page, a section anchor, a video window, an OCR
        pass or a comment page (R01, R02...). Every usable read keeps its own
        body, so recalling a source never silently returns only the newest
        section. A short shell/JS/challenge body is an attempted read, not a
        source, and never enters the source table.

        ``read_id`` is supplied only when rebuilding a persisted trace; the
        original id must survive so a model's earlier note still points at the
        same body.
        """

        url = str(result.get("url") or arguments.get("url") or "").strip()
        key = self._url_key(arguments)
        content = str(result.get("content") or result.get("readme") or "")
        if not url or not key:
            return
        with self._lock:
            if not usable or not content:
                self._skipped_reads.append(
                    {
                        "url": url,
                        "chars": len(content),
                        "reason": str(
                            result.get("error_code")
                            or result.get("error")
                            or "inadequate_content"
                        )[:80],
                    }
                )
                self._skipped_reads = self._skipped_reads[-20:]
                result["read_usable"] = False
                # The retrieval gate already decided this body cannot support
                # the answer (short shell, anti-bot page, no body). Admission
                # must see the same decision; otherwise a read that never
                # entered the source table could still be cited as evidence.
                result["answer_eligible"] = False
                return
            source_id = str(result.get("source_id") or "").strip()
            if not source_id:
                source_id = self._source_by_url.get(key, "")
            if not source_id:
                self._source_counter += 1
                source_id = f"S{self._source_counter:02d}"
                self._source_by_url[key] = source_id
            else:
                # A seeded read carries its old source id; the URL map still
                # has to learn it, or the next read of the same document would
                # look like a new source.
                self._source_by_url.setdefault(key, source_id)
            try:
                anchor = urlsplit(url).fragment
            except ValueError:
                anchor = ""
            entry = self._sources.setdefault(
                source_id,
                {
                    "source_id": source_id,
                    "url": url,
                    "title": str(result.get("title") or url),
                    "content": "",
                    "latest_read_id": "",
                    "reads": [],
                },
            )
            if str(entry.get("title") or "") in {"", url} and result.get("title"):
                entry["title"] = str(result.get("title"))
            if read_id:
                read_id = str(read_id).strip().upper()
            if not read_id or read_id in self._reads_by_id:
                self._read_counter += 1
                read_id = f"R{self._read_counter:02d}"
            self._reads_by_id[read_id] = {
                "read_id": read_id,
                "source_id": source_id,
                "url": url,
                "anchor": anchor,
                "title": str(result.get("title") or entry["title"]),
                "cross_task": bool(result.get("cross_task")),
                "mode": str(arguments.get("mode") or "auto").strip().lower(),
                "start_seconds": arguments.get("start_seconds"),
                "video_seconds": arguments.get("video_seconds"),
                "include_ocr": bool(arguments.get("include_ocr", False)),
                "comment_page": arguments.get("comment_page"),
                "chars": len(content),
                # Keep the already acquired string. Paging belongs at delivery,
                # otherwise even an explicit recall cannot recover the tail.
                "content": content,
            }
            self._passages.observe(self._reads_by_id[read_id], str(result.get("published_at") or ""))
            if not result.get("cross_task") and result.get("answer_eligible") is not False:
                self._checks.observe(read_id, content)
            if read_id not in entry["reads"]:
                entry["reads"].append(read_id)
            entry["latest_read_id"] = read_id
            # Kept for older readers/state blocks; recall uses per-read bodies.
            entry["content"] = content
            result["source_id"] = source_id
            result["read_id"] = read_id
            result["read_usable"] = True
            if read_id.startswith("R") and read_id[1:].isdigit():
                self._read_counter = max(self._read_counter, int(read_id[1:]))

    def _recall_reads(self, entry: dict[str, Any] | None) -> list[dict[str, Any]]:
        if entry is None:
            return []
        return [
            self._reads_by_id[read_id]
            for read_id in entry.get("reads") or []
            if read_id in self._reads_by_id
        ]

    @staticmethod
    def _read_match(read: dict[str, Any], needle: str) -> bool:
        if not needle:
            return False
        lowered = needle.casefold()
        return lowered in str(read.get("content") or "").casefold() or lowered in str(
            read.get("anchor") or ""
        ).casefold()

    def seed_from_calls(self, calls: list[dict[str, Any]]) -> int:
        """Rebuild the source/read table from a previous attempt's trace.

        The trace already stores every admitted read body, so a resumed run
        needs no new storage. Cached duplicates are skipped: the original read
        is in the trace and counting both would inflate the source table.
        Returns how many reads were restored.
        """

        from src.web.research.read_adequacy import READ_USABLE, classify_read_outcome

        restored = 0
        seen: set[tuple[Any, ...]] = set()
        # A prior question can reuse a read ID. Current evidence owns that ID.
        ordered = sorted((c for c in calls if isinstance(c, dict)), key=lambda c: bool(c.get("cross_task")))
        for call in ordered:
            if call.get("name") != "web_read":
                continue
            arguments = call.get("arguments")
            arguments = dict(arguments) if isinstance(arguments, dict) else {}
            result = call.get("result")
            if not isinstance(result, dict):
                continue
            if result.get("cached") and result.get("duplicate"):
                continue
            identity = self._read_identity(arguments)
            old_read_id = str(result.get("read_id") or "").strip().upper()
            body = str(result.get("content") or result.get("readme") or "")
            try:
                requested = int(arguments.get("max_chars", 8000) or 8000)
            except (TypeError, ValueError):
                requested = 8000
            if old_read_id:
                # A persisted read id is the identity. Two depths of the same
                # document have different ids and must both survive.
                dedupe: tuple[Any, ...] = ("read", old_read_id)
            else:
                # Legacy traces have no id. Keep the depth and a body digest so
                # a 6k read and a 20k read of the same URL are not collapsed.
                dedupe = (
                    "legacy",
                    identity,
                    requested,
                    hashlib.sha256(body.encode("utf-8", "ignore")).hexdigest()[:12],
                )
            if dedupe in seen:
                continue
            if classify_read_outcome(result) != READ_USABLE:
                continue
            seen.add(dedupe)
            seeded = dict(result)
            if call.get("cross_task"):
                seeded["cross_task"] = True
            if call.get("recovered_unreviewed"):
                # This saved read has never reached the planner. Its first
                # cache replay is a new delivery, not a duplicate of a trace row.
                seeded["recovered_unreviewed"] = True
            self._record_read(
                seeded,
                arguments,
                usable=True,
                read_id=old_read_id or None,
            )
            with self._lock:
                previous = self._read_cache.get(identity)
                # Keep the deepest cached body for this request identity.
                if not seeded.get("cross_task") and (previous is None or requested >= previous[1]):
                    self._read_cache[identity] = (seeded, requested)
                self._catalog.record("web_read", arguments, seeded)
            restored += 1
        with self._lock:
            for source_id in self._sources:
                if source_id.startswith("S") and source_id[1:].isdigit():
                    self._source_counter = max(
                        self._source_counter, int(source_id[1:])
                    )
        return restored

    @staticmethod
    def _normalize_tasks(raw: Any) -> list[dict[str, str]]:
        allowed = {"pending", "in_progress", "completed", "cancelled"}
        tasks: list[dict[str, str]] = []
        for item in (raw if isinstance(raw, list) else [])[:12]:
            if not isinstance(item, dict):
                continue
            content = " ".join(str(item.get("content") or "").split())[:200]
            status = str(item.get("status") or "").strip().lower()
            if not content or status not in allowed:
                continue
            tasks.append({"content": content, "status": status})
        return tasks

    def seed_tasks(self, tasks: Any) -> None:
        normalized = self._normalize_tasks(tasks)
        if normalized:
            with self._lock:
                self._tasks = normalized

    def _update_tasks(self, arguments: dict[str, Any]) -> dict[str, Any]:
        raw = arguments.get("tasks")
        if not isinstance(raw, list):
            return {
                "ok": False,
                "kind": "tasks",
                "error": "tasks must be a list of {content, status}",
            }
        tasks = self._normalize_tasks(raw)
        if len(tasks) != len(raw):
            return {"ok": False, "kind": "tasks",
                    "error": "Plan unchanged. Send at most 12 tasks with nonempty content and a valid status."}
        with self._lock:
            self._tasks = tasks
        done = sum(task["status"] == "completed" for task in tasks)
        active = [task["content"] for task in tasks if task["status"] == "in_progress"]
        summary = f"Tasks updated: {done}/{len(tasks)} completed"
        if active:
            summary += ". In progress: " + "; ".join(active[:3])
        return {
            "ok": True,
            "kind": "tasks",
            "tasks": [dict(task) for task in tasks],
            "summary": summary,
        }

    def seed_coverage(self, items: Any) -> None:
        if isinstance(items, list):
            with self._lock:
                self._coverage.update(items)

    def coverage_snapshot(self) -> list[dict[str, Any]]:
        with self._lock:
            return self._coverage.snapshot()

    def coverage_gaps(self, known_refs: set[str]) -> list[dict[str, Any]]:
        with self._lock:
            return self._coverage.unresolved(known_refs)

    def reviewed_coverage(self, known_refs: set[str]) -> list[dict[str, Any]]:
        with self._lock:
            return self._coverage.reviewed(known_refs)

    def clear_task_understanding(self) -> None:
        self.set_task_understanding("")

    def set_task_understanding(self, note: str) -> bool:
        with self._lock:
            if len(note) > MAX_UNDERSTANDING_CHARS or note.strip() == self._task_understanding:
                return False
            self._task_understanding = note.strip()
            return True

    def _update_coverage(self, arguments: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            result = self._coverage.update(arguments.get("items"))
            if not result.get("ok"):
                return result
            public = arguments.get("understanding")
            if arguments.get("items") and isinstance(public, str) and len(public) <= MAX_UNDERSTANDING_CHARS:
                self._task_understanding = public.strip()
            items = self._coverage.snapshot()
        try:
            offset = max(0, int(arguments.get("offset") or 0))
        except (TypeError, ValueError):
            offset = 0
        # Full rows are pageable so long research does not lose older claims.
        # The compact overview is independent of the page.
        page = items[offset:offset + 4]
        return {
            "ok": True,
            "kind": "research_coverage",
            "count": len(items),
            "summary": coverage_summary(items, max_chars=2000),
            **({"rejected": result["rejected"]} if result.get("rejected") else {}),
            "items": page,
            "next_offset": offset + len(page) if offset + len(page) < len(items) else None,
        }

    def tasks_snapshot(self) -> list[dict[str, str]]:
        with self._lock:
            return [dict(task) for task in self._tasks]

    def task_state_line(self) -> str:
        with self._lock:
            tasks = [dict(task) for task in self._tasks]
        if not tasks:
            return ""
        counts: dict[str, int] = {}
        for task in tasks:
            counts[task["status"]] = counts.get(task["status"], 0) + 1
        parts = [
            f"{count} {status.replace('_', ' ')}"
            for status, count in counts.items()
            if count
        ]
        active = [task["content"] for task in tasks if task["status"] == "in_progress"]
        line = f"tasks: {len(tasks)} total ({', '.join(parts)})"
        if active:
            line += "; in_progress: " + "; ".join(active[:3])
        return line

    def seed_catalog(self, calls: list[dict[str, Any]], *, same_question: bool) -> None:
        from src.web.research.read_adequacy import READ_USABLE, classify_read_outcome

        with self._lock:
            if same_question:
                for note in self.visual.restore_observations(calls):
                    self._video_timeline.record("research_visual_note", note)
            for call in calls:
                name = str(call.get("name") or "")
                arguments = call.get("arguments")
                result = call.get("result")
                if not isinstance(arguments, dict) or not isinstance(result, dict):
                    continue
                current = same_question and not call.get("cross_task")
                if current and name != "research_visual_note":
                    self._video_timeline.record(name, result)
                if name == "web_search":
                    self._catalog.record(name, arguments, result, current=current)
                    key = self._query_key(arguments)
                    if current and key and self._search_completed(result):
                        self._search_queries.add(key)
                        self._resumed_searches[key] = dict(result)
                elif name == "web_read" and classify_read_outcome(result) != READ_USABLE:
                    self._catalog.record(name, arguments, {
                        **result, "read_usable": False, "cross_task": not current or bool(result.get("cross_task")),
                    })
                elif current and name.startswith("github_"):
                    call["result"] = self._structured.record(name, arguments, result)

    @staticmethod
    def _search_completed(result: dict[str, Any]) -> bool:
        # Network/verification failures may be transient. Repeating them is
        # allowed if useful; completed searches still reject exact duplicates.
        return (
            result.get("status") in {"ok", "empty"}
            and not result.get("provider_errors")
            and not result.get("error")
        )

    def catalog_summary(self, *, suggest_read: bool = False) -> str:
        with self._lock:
            visual = self.visual.progress()
            leads = self._catalog.reading_hint() if suggest_read else ""
            return (
                f"Local catalog: {len(self._catalog.searches)} search outcomes, "
                f"{len(self._catalog.candidates)} candidate URLs, "
                f"{len(self._catalog.read_attempts)} read records, "
                f"{len(self._structured.records)} structured results. "
                "Use research_catalog or research_result to inspect older entries."
                + ("\n" + leads if leads else "")
                + ("\n" + visual if visual else "")
            )

    def _resume_index(self, question: str, gap: str, *, brief: bool = False) -> dict[str, list[str]]:
        """Rank metadata only. Keep the latest read and one best lead per source first."""
        from src.web.link_discovery import question_terms

        active = {
            ref for item in self._coverage.snapshot()
            if item["status"] in {"open", "conflicting", "blocked"}
            for ref in item["evidence_refs"]
        }
        terms, needed = question_terms(question), question_terms(gap)
        ranked = []
        for read_id, read in reversed(self._reads_by_id.items()):
            words = question_terms(f"{read['title']} {read['url']}")
            referenced = read_id in active or read["url"] in active or read["source_id"] in active
            score = (referenced, len(needed & words), len(terms & words))
            ranked.append((read_id, score))
        # Stable ties prefer recent reads. Keep the latest current read even without a match.
        latest = next((rid for rid, _ in ranked if not self._reads_by_id[rid]["cross_task"]), None)
        ranked.sort(key=lambda pair: (
            not self._reads_by_id[pair[0]]["cross_task"], pair[0] == latest, pair[1]
        ), reverse=True)
        index: dict[str, list[str]] = {}
        for read_id, score in ranked:
            if brief and len(index) >= 3 and not any(score):
                continue
            source = self._reads_by_id[read_id]["source_id"]
            index.setdefault(source, []).append(read_id)
        return index

    def source_state_line(self, *, question: str = "", gap: str = "") -> str:
        with self._lock:
            rows = []
            index = self._resume_index(question, gap, brief=True)
            if not index:
                return ""
            # Only the initial navigation hint is short. The catalog holds every read.
            remaining = 600
            for source_id, ids in index.items():
                read = self._reads_by_id[ids[0]]
                title = " ".join(read["title"].split())[:60]
                labels = [
                    rid + (" prior lead" if self._reads_by_id[rid]["cross_task"] else "")
                    for rid in ids[:2]
                ]
                row = f"{source_id} {title} ({','.join(labels)})"
                if len(row) > remaining:
                    break
                rows.append(row)
                remaining -= len(row) + 2
            hint = ""
            if len(rows) < len(self._reads_by_id):
                hint = (
                    f"\nPreview of {len(self._sources)} sources, {len(self._reads_by_id)} reads. "
                    "Use research_catalog(view='reads') to filter/page all IDs, research_find for text."
                )
            return "stored_sources: " + "; ".join(rows) + hint

    def preview_read(self, result: dict[str, Any], read_id: str) -> None:
        """Bound what the model sees; the stored read keeps the full body."""

        content = str(result.get("content") or "")
        limit = _env_int(
            "WEB_TOOL_PREVIEW_CHARS", 6000, minimum=1000, maximum=12000
        )
        if len(content) <= limit:
            return
        result["content"] = content[:limit]
        result["preview"] = True
        result["full_chars"] = len(content)
        result["recall_hint"] = (
            f"Preview [0:{limit}]. Use research_find for a specific detail or "
            f"research_recall(read_id={read_id}, offset={limit}) to continue."
        )

    def hydrate_calls(self, calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Replace previews with stored full bodies for durable traces/answers."""

        hydrated: list[dict[str, Any]] = []
        with self._lock:
            records = dict(self._reads_by_id)
        for call in calls:
            if isinstance(call, dict) and str(call.get("name") or "").startswith("github_"):
                result = call.get("result")
                if isinstance(result, dict):
                    with self._lock:
                        full = self._structured.hydrate(result)
                    hydrated.append({**call, "result": full})
                    continue
            if not isinstance(call, dict) or call.get("name") != "web_read":
                hydrated.append(call)
                continue
            result = call.get("result")
            result = result if isinstance(result, dict) else {}
            record = records.get(str(result.get("read_id") or ""))
            if record is None or bool(call.get("cross_task")) != record["cross_task"]:
                hydrated.append(call)
                continue
            copy = dict(call)
            copy["result"] = {
                **result,
                "content": str(record.get("content") or ""),
            }
            copy["result"].pop("preview", None)
            copy["result"].pop("recall_hint", None)
            hydrated.append(copy)
        return hydrated

    def continuity_state(self, *, question: str = "", gap: str = "") -> dict[str, Any]:
        """A small, body-free snapshot persisted with each round checkpoint."""

        with self._lock:
            sources = []
            index = self._resume_index(question, gap)
            for source_id in list(index)[:20]:
                entry = self._sources[source_id]
                sources.append(
                    {
                        "source_id": source_id,
                        "url": entry.get("url") or "",
                        "title": entry.get("title") or "",
                        "reads": [
                            {
                                "read_id": read_id,
                                "anchor": self._reads_by_id[read_id].get("anchor") or "",
                                "mode": self._reads_by_id[read_id].get("mode") or "auto",
                                "chars": self._reads_by_id[read_id].get("chars") or 0,
                            }
                            for read_id in index[source_id]
                        ],
                    }
                )
            return {
                "tasks": [dict(task) for task in self._tasks],
                **({"task_understanding": self._task_understanding} if self._task_understanding else {}),
                "coverage": self._coverage.snapshot(),
                "sources": sources,
                "source_count": len(index),
                "read_count": len(self._reads_by_id),
                "read_ids": list(self._reads_by_id)[-60:],
                "unusable_reads": len(self._skipped_reads),
            }

    def passage_hints(self) -> str:
        with self._lock:
            return "\n".join(filter(None, (self._checks.hint(), self._passages.hint())))

    def cached_passages(self) -> dict[tuple[str, str], tuple[int, str]]:
        with self._lock:
            return self._passages.passages(self._reads_by_id)

    def _recall(self, arguments: dict[str, Any]) -> dict[str, Any]:
        source_id = str(arguments.get("source_id") or "").strip().upper()
        read_id = str(arguments.get("read_id") or "").strip().upper()
        url_key = self._url_key(arguments)
        query = str(arguments.get("query") or "").strip()
        anchor = str(arguments.get("anchor") or "").strip()
        explicit_offset = arguments.get("offset")
        try:
            offset = max(0, int(explicit_offset)) if explicit_offset is not None else None
        except (TypeError, ValueError):
            return {"ok": False, "error": "invalid body offset"}
        try:
            max_chars = max(500, int(arguments.get("max_chars") or 8000))
        except (TypeError, ValueError, OverflowError):
            max_chars = 8000
        from src.context_material import input_room

        room = self.recall_room() if self.recall_room is not None else input_room()
        if room is None:
            max_chars = min(max_chars, 30000)
        else:
            max_chars = min(max_chars, room)
        with self._lock:
            entry = self._sources.get(source_id) if source_id else None
            if entry is None and url_key:
                entry = self._sources.get(self._source_by_url.get(url_key, ""))
            chosen = self._reads_by_id.get(read_id) if read_id else None
            if read_id and (chosen is None or (source_id and chosen["source_id"] != source_id)):
                return {
                    "ok": False, "error": "read_not_found", "read_id": read_id,
                    "hint": "Check the read and source IDs with research_catalog(view='reads').",
                }
            if chosen is not None:
                entry = self._sources[chosen["source_id"]]
            reads = self._recall_reads(entry)
            if entry is None and query:
                needle = query.casefold()
                for candidate in self._sources.values():
                    haystack = " ".join(
                        [str(candidate.get("title") or ""), str(candidate.get("content") or "")]
                    ).casefold()
                    if needle in haystack or any(
                        self._read_match(read, query)
                        for read in self._recall_reads(candidate)
                    ):
                        entry = candidate
                        reads = self._recall_reads(candidate)
                        break
            # A keyword is resolved against every stored read of the source,
            # not only the newest body, then narrowed to the section anchor.
            if chosen is None and query:
                for candidate in reads:
                    if self._read_match(candidate, query):
                        chosen = candidate
                        break
            if chosen is None and anchor:
                for candidate in reads:
                    if anchor.casefold() in str(candidate.get("anchor") or "").casefold():
                        chosen = candidate
                        break
            if chosen is None and reads:
                chosen = next((row for row in reversed(reads) if not row["cross_task"]), reads[-1])
            if chosen is None or entry is None:
                return {
                    "ok": False,
                    "error": "source_not_found",
                    "skipped": list(self._skipped_reads[-5:]),
                    "hint": "Use research_catalog(view='reads') for all stored IDs.",
                    "available": [
                        {"source_id": key, "reads": ids[:1]}
                        for key, ids in list(self._resume_index(query, anchor).items())[:3]
                    ],
                }
            preview = [chosen] if read_id else reads[-12:]
            if chosen not in preview:
                preview[0] = chosen
            body = str(chosen.get("content") or "")
            needle = anchor or query
            start = offset if offset is not None else 0
            match_offset = None
            if offset is None and needle and body:
                # Search original text; casefolding can change character offsets.
                import re

                match = re.search(re.escape(needle), body, re.IGNORECASE)
                if match:
                    match_offset = match.start()
                    start = max(0, match_offset - 200)
            rid = chosen["read_id"]
            if start >= len(body):
                return {"ok": False, "status": "end_of_read", "read_id": rid,
                        "stored_chars": len(body), "next_offset": None,
                        "hint": "No text at this offset. Use research_find or an earlier offset."}
            # A repeated implicit recall should not evict other originals.
            # Explicit ranges and larger requested windows remain available.
            if explicit_offset is None and not arguments.get("max_chars"):
                if needle:
                    max_chars = min(max_chars, 800)
                elif rid in self._recalled:
                    # A pinned offset can redirect the next read once. Then
                    # advance the cursor independently of the cached excerpt.
                    start = self._recalled[rid]
                    max_chars = min(max_chars, 500)
            end = min(len(body), start + max_chars)
            if room is not None:
                # A recall is a contiguous range. Never use head/tail excerpts
                # here: next_offset must point to the first unseen character.
                from src.llm_spend_guard import serialized_request_chars

                if serialized_request_chars(body[start:end]) > room:
                    low, high = start, end
                    while low < high:
                        mid = (low + high + 1) // 2
                        if serialized_request_chars(body[start:mid]) <= room:
                            low = mid
                        else:
                            high = mid - 1
                    end = low
                if end == start and start < len(body):
                    return {"ok": False, "status": "budget_exhausted", "reason": "recall_context"}
            # Advance an unqualified follow-up while there is unseen text.
            # Once at the end, revisit a pin or the last window on request.
            self._recalled[rid] = end if end < len(body) else self._passages.focus(rid, start)
            if arguments.get("keep") is True and not chosen["cross_task"]:
                self._passages.pin(rid, start)
                if explicit_offset is not None:
                    self._recalled[rid] = start
            return {
                "ok": True,
                "kind": "recall",
                "method": "research_recall",
                "source_id": entry["source_id"],
                "read_id": chosen["read_id"],
                "url": chosen["url"],
                "title": chosen["title"],
                **({"cross_task": True, "answer_eligible": False} if chosen["cross_task"] else {}),
                "read_count": len(reads),
                **({"catalog_hint": f"research_catalog(view='reads', query='{entry['source_id']}')"}
                   if len(preview) < len(reads) else {}),
                "content": body[start:end],
                "offset": start,
                **({"match_offset": match_offset} if match_offset is not None and start <= match_offset < end else {}),
                "end_offset": end,
                "stored_chars": len(body),
                "next_offset": end if end < len(body) else None,
                "reads": [
                    {
                        "read_id": read["read_id"],
                        **({"cross_task": True} if read["cross_task"] else {}),
                        "anchor": read.get("anchor") or "",
                        "mode": read.get("mode") or "auto",
                        "chars": read.get("chars") or 0,
                    }
                    for read in preview
                ],
                "cached": True,
            }

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "tool_calls": self._tool_calls,
                "max_tool_calls": self._budget.max_tool_calls,
                "searches": self._searches,
                "reads": self._reads,
                "local_vision_calls": self._local_vision_calls,
                "unusable_reads": len(self._skipped_reads),
                "max_searches": self._budget.max_searches,
                "max_reads": self._budget.max_reads,
                "remaining_seconds": max(0, int(self._deadline - self._clock())),
            }

    def _refusal(self, name: str, *, cached: bool = False) -> str:
        if self._clock() >= self._deadline:
            return "wall_time"
        if self._budget.max_tool_calls is not None and self._tool_calls >= self._budget.max_tool_calls:
            return "tool_quota"
        if (
            name == "web_search" and not cached
            and self._budget.max_searches is not None and self._searches >= self._budget.max_searches
        ):
            return "search_quota"
        if (
            name == "web_read"
            and not cached
            and self._budget.max_reads is not None and self._reads >= self._budget.max_reads
        ):
            return "read_quota"
        return ""

    def admit_deferred_control(self) -> str:
        """Charge submit/collect control calls without charging a network read."""
        with self._lock:
            reason = self._refusal("research_media_control", cached=True)
            if not reason:
                self._tool_calls += 1
            return reason

    def local_vision_calls(self) -> int:
        with self._lock:
            return self._local_vision_calls

    def limit_model_calls(self, ceiling: int | None) -> None:
        """A returning writer may have used some of the shared turn limit."""
        if ceiling is not None and (
            self._budget.max_model_calls is None or ceiling < self._budget.max_model_calls
        ):
            self._budget = replace(self._budget, max_model_calls=ceiling)

    def _local_vision_has_room(self) -> bool:
        # Leave one planner call to interpret the worker result. The local
        # worker and planner share the same model-call ceiling.
        limit = self._budget.max_model_calls
        return self._clock() < self._deadline and (
            limit is None or self.planner_calls() + self._local_vision_calls + 1 < limit
        )

    def _admit_local_vision(self) -> bool:
        if self.cancel_requested():
            return False
        with self._lock:
            if not self._local_vision_has_room():
                return False
            self._local_vision_calls += 1
            return True

    def __call__(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if name == "video_inspect_local":
            if self.local_vision.config is None:
                return {"ok": False, "error": "local_vision_not_configured"}
            if self.cancel_requested():
                return {"ok": False, "status": "cancelled", "reason": "user_cancelled"}
            with self._lock:
                reason = self._refusal("web_read")
                if not reason and not self._local_vision_has_room():
                    reason = "model_call_budget"
                if not reason:
                    self._tool_calls += 1
                    self._reads += 1
            if reason:
                return {"ok": False, "status": "budget_exhausted", "reason": reason}
            result = self.local_vision.inspect(arguments, self._deadline, self._admit_local_vision)
            with self._lock:
                self._video_timeline.record(name, result)
            return result
        if name in {"video_frames", "research_visual_note"}:
            if not self.visual.enabled:
                return {"ok": False, "error": "vision_model_not_configured"}
            with self._lock:
                prior = self.visual.previous_observation(arguments) if name == "video_frames" else None
                reason = self._refusal("web_read" if name == "video_frames" else name, cached=prior is not None)
                if not reason:
                    self._tool_calls += 1
                    if prior is not None:
                        return prior
                    if name == "video_frames":
                        self._reads += 1
            if reason:
                return {"ok": False, "status": "budget_exhausted", "reason": reason}
            if name == "video_frames":
                return self.visual.sample(arguments, self._deadline)
            result = self.visual.note(arguments)
            with self._lock:
                self._video_timeline.record(name, result)
            return result
        if name in {"research_recall", "research_tasks", "research_coverage", "research_catalog",
                    "research_find", "research_result", "research_total", "video_timeline"}:
            with self._lock:
                reason = self._refusal(name, cached=True)
                if not reason:
                    self._tool_calls += 1
            if reason:
                return {
                    "ok": False,
                    "status": "budget_exhausted",
                    "reason": reason,
                    "error": f"research_budget_exhausted:{reason}",
                    "budget": self.snapshot(),
                }
            if name == "research_total":
                return research_total(arguments)
            if name == "research_recall":
                return self._recall(arguments)
            if name == "research_coverage":
                return self._update_coverage(dict(arguments or {}))
            if name == "research_catalog":
                from src.context_material import input_room

                room = self.recall_room() if self.recall_room is not None else input_room()
                with self._lock:
                    return self._catalog.inspect(arguments, room=room)
            if name == "research_find":
                with self._lock:
                    reads = list(self._reads_by_id.values())
                return find_passages(reads, arguments)
            if name == "video_timeline":
                with self._lock:
                    return self._video_timeline.inspect(arguments)
            if name == "research_result":
                with self._lock:
                    return self._structured.inspect(arguments)
            return self._update_tasks(dict(arguments or {}))
        query_key = self._query_key(arguments) if name == "web_search" else ""
        identity = self._read_identity(arguments) if name == "web_read" else ()
        try:
            requested_chars = int(arguments.get("max_chars", 8000) or 8000)
        except (TypeError, ValueError):
            requested_chars = 8000
        read_key = (identity, requested_chars) if identity else None
        with self._lock:
            cached_entry = self._read_cache.get(identity) if identity else None
            cache_hit = bool(
                cached_entry is not None
                and requested_chars <= cached_entry[1]
            )
            # A cached body costs no network read. It may bypass the read
            # quota, but never the wall clock or the overall tool cap.
            prior_search = self._resumed_searches.get(query_key) if query_key else None
            reason = self._refusal(name, cached=cache_hit or prior_search is not None)
            # A resumed planner may intentionally ask for a result from its
            # prior attempt. Replay the real candidates, without a network
            # call or a provider warning. Current-attempt duplicate requests
            # retain the normal duplicate-suppression contract.
            if not reason and prior_search is not None:
                self._tool_calls += 1
                return {**prior_search, "cached": True, "resumed": True}
            if not reason and cache_hit and cached_entry is not None:
                # The body was already read at this depth or deeper. Return it
                # again: after context compression the model may no longer have
                # it, and a pointer to "the old body" is not usable evidence.
                self._tool_calls += 1
                cached = dict(cached_entry[0])
                first_recovery = bool(cached_entry[0].pop("recovered_unreviewed", False))
                cached.pop("recovered_unreviewed", None)
                cached["cached"] = True
                cached["duplicate"] = not first_recovery
                if first_recovery:
                    cached["recovered_replay"] = True
                # Cache delivery follows the same preview contract. Never
                # accidentally dump the entire archive on a repeated read.
                read_id = str(cached.get("read_id") or "")
                if read_id in self._reads_by_id:
                    self.preview_read(cached, read_id)
                return cached
            if not reason and query_key and query_key in self._search_queries:
                reason = "duplicate_query"
            if not reason and query_key and query_key in self._searches_in_flight:
                reason = "search_in_flight"
            if not reason and read_key is not None and read_key in self._reads_in_flight:
                reason = "read_in_flight"
            if not reason and identity:
                failures, last_failure = self._read_failures.get(identity, (0, 0.0))
                if failures >= 2 and self._clock() - last_failure < 30:
                    return {
                        "ok": False,
                        "status": "duplicate",
                        "reason": "repeated_read_failure",
                        "error": (
                            "This route failed twice recently. Do not wait or change only max_chars. "
                            "Try an independent source or a different permitted reader, recall an "
                            "existing passage, or report the gap if nothing more can be verified."
                        ),
                    }
            if not reason:
                self._tool_calls += 1
                if name == "web_search":
                    self._searches += 1
                    if query_key:
                        self._searches_in_flight.add(query_key)
                elif name == "web_read":
                    self._reads += 1
                    if read_key is not None:
                        self._reads_in_flight.add(read_key)
        if reason in {"search_in_flight", "read_in_flight"}:
            return {
                "ok": False,
                "status": "duplicate",
                "reason": reason,
                "error": f"{reason}: identical request is already running; retry only if needed after its result.",
            }
        if reason == "duplicate_query":
            with self._lock:
                leads = self._catalog.unread_for_search(arguments)
            return {
                "ok": False,
                "status": "duplicate",
                "reason": "duplicate_query",
                **({"unread_candidates": leads} if leads else {}),
                "error": (
                    "duplicate_query: this exact query already ran. Change the "
                    "keywords, language or site_key, or read an unread candidate."
                ),
                "results": [],
            }
        if reason:
            return {
                "ok": False,
                "status": "budget_exhausted",
                "reason": reason,
                "error": f"research_budget_exhausted:{reason}",
                "budget": self.snapshot(),
            }
        try:
            remaining = max(0.0, self._deadline - self._clock())
            if name == "web_read" and self._read_execute is not None:
                result = self._read_execute(arguments, remaining)
            elif name == "web_search" and self._search_execute is not None:
                result = self._search_execute(arguments, self._deadline)
            else:
                result = self._execute_tool(name, arguments)
            if isinstance(result, dict):
                if query_key and self._search_completed(result):
                    with self._lock:
                        self._search_queries.add(query_key)
                if identity:
                    from src.web.research.read_adequacy import (
                        READ_FAILED,
                        READ_USABLE,
                        classify_read_outcome,
                    )

                    outcome = classify_read_outcome(result)
                    with self._lock:
                        if outcome == READ_USABLE:
                            self._read_failures.pop(identity, None)
                        elif result.get("status") not in {"pending", "duplicate", "budget_exhausted"}:
                            now = self._clock()
                            count, last = self._read_failures.get(identity, (0, 0.0))
                            self._read_failures[identity] = (count + 1 if now - last < 30 else 1, now)
                    if outcome != READ_FAILED:
                        self._record_read(
                            result,
                            arguments,
                            usable=outcome == READ_USABLE,
                        )
                    if outcome == READ_USABLE:
                        with self._lock:
                            # The cache keeps the full body; only the copy returned
                            # to the model is shortened to a preview.
                            previous = self._read_cache.get(identity)
                            if previous is None or requested_chars >= previous[1]:
                                self._read_cache[identity] = (dict(result), requested_chars)
                        read_id = str(result.get("read_id") or "")
                        if read_id:
                            self.preview_read(result, read_id)
                with self._lock:
                    self._catalog.record(name, arguments, result)
                    self._video_timeline.record(name, result)
                    if name.startswith("github_"):
                        result = self._structured.preview(
                            self._structured.record(name, arguments, result), question=self._question,
                        )
            return result
        finally:
            with self._lock:
                if query_key:
                    self._searches_in_flight.discard(query_key)
                if read_key is not None:
                    self._reads_in_flight.discard(read_key)


#: The retrieval window and the writing window are different budgets. A 16k
#: Deep answer needs more than the old 60 seconds, so the reserve is wider than
#: the retrieval loop and never counts against `max_seconds`.
ANSWER_GENERATION_RESERVE_SECONDS = 180.0


def research_route_signatures(calls: list[dict[str, Any]]) -> frozenset[tuple[str, str, str]]:
    """Effective attempted routes and outcomes, not raw tool-call counts.

    Failed but genuinely different attempts count as progress in investigation.
    Duplicate/refused work does not; a changed outcome on a retried route does.
    Local recall may advance the investigation after context compression.
    """
    signatures: set[tuple[str, str, str]] = set()
    for row in calls:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "")
        arguments = row.get("arguments")
        result = row.get("result")
        if not isinstance(arguments, dict) or not isinstance(result, dict):
            continue
        if not (name in {"web_search", "web_read", "research_recall", "research_find", "video_frames", "research_visual_note", "video_inspect_local"} or name.startswith("github_")):
            continue
        if result.get("status") in {"duplicate", "budget_exhausted", "pending"}:
            continue
        if name == "web_read" and result.get("cached") and result.get("duplicate"):
            continue
        if name == "web_search":
            route = AutonomousToolBudget._query_key(arguments)
            outcome: Any = sorted({
                str(item.get("url") or item.get("link") or "")
                for item in result.get("results") or []
                if isinstance(item, dict)
            })
        elif name == "research_recall" and result.get("ok") and result.get("read_id"):
            # Equivalent selectors and max_chars can deliver the same range.
            route = json.dumps([result["read_id"], result.get("offset"), result.get("end_offset")])
            outcome = result.get("content")
        elif name == "research_find":
            # The same literal may yield a different page after more reads.
            # Changing a limit without changing the hits is not progress.
            route = json.dumps([
                str(arguments.get(key) or "").strip().casefold()
                for key in ("query", "source_id", "read_id")
            ])
            outcome = (result.get("total"), result.get("next_offset"), result.get("items"))
        elif name == "research_visual_note" and result.get("ok"):
            # Rephrasing an observation of the same images does not advance the search.
            route = json.dumps(sorted(set(arguments.get("frame_ids") or [])))
            outcome = result.get("url")
        elif name == "web_read":
            try:
                chars = int(arguments.get("max_chars") or 8000)
            except (TypeError, ValueError):
                chars = 8000
            route = json.dumps((AutonomousToolBudget._read_identity(arguments), chars), default=str)
            outcome = str(result.get("content") or result.get("readme") or "")
        else:
            route = json.dumps(arguments, sort_keys=True, default=str)
            outcome = (
                {key: value for key, value in result.items()
                 if key not in {"seconds", "duration_ms", "usage", "elapsed_seconds"}}
                if name.startswith("github_") or name in {"video_frames", "research_visual_note", "video_inspect_local"}
                else result.get("content") or result.get("readme") or result.get("read_id") or ""
            )
        summary = (
            result.get("status"), result.get("ok"), result.get("reason"),
            result.get("error_code"), result.get("error"), outcome,
        )
        digest = hashlib.sha256(json.dumps(summary, sort_keys=True, default=str).encode("utf-8")).hexdigest()
        signatures.add((name, route, digest))
    return frozenset(signatures)
