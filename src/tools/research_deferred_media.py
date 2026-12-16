"""Run-local, opt-in deferred reads. Tickets are not evidence."""
from __future__ import annotations

import json
import time
from uuid import uuid4
from concurrent.futures import Future, ThreadPoolExecutor, TimeoutError as FutureTimeout
from contextvars import copy_context
from copy import deepcopy
from dataclasses import dataclass
from threading import Event
from typing import Any, Callable
from urllib.parse import urlparse

from src.web.media_interrupt import MediaInterrupted, check_media_interrupt, media_interrupt_scope
from src.web.read_budget import looks_like_media_url
from src.web.tool_evidence import _public_url


def deferred_tools(
    tools: list[dict[str, Any]], max_pending: int = 1, *, allow_pages: bool = False,
) -> list[dict[str, Any]]:
    """Extend only the experimental autonomous tool schema."""
    result = deepcopy(tools)
    read = next(tool["function"] for tool in result if tool["function"]["name"] == "web_read")
    submit = deepcopy(read)
    submit["name"] = "research_media_submit"
    submit["description"] = (
        "Start one bounded video/audio read without waiting. Returns a run-local ticket, "
        "not evidence. Continue independent searches or page reads. To collect, call "
        "web_read with the exact same arguments plus async_ticket. "
        f"Up to {max_pending} outstanding tickets share one media worker. "
        "Do independent work first, collect ready tickets first, and collect all before finishing. "
        "Collection waits within the existing research deadline."
    )
    submit["parameters"]["properties"]["mode"]["enum"] = ["video", "audio"]
    submit["parameters"]["required"] = ["url", "mode"]
    read["parameters"]["properties"]["async_ticket"] = {
        "type": "string",
        "description": "Collect a prior research_media_submit ticket after independent work; "
        "repeat its exact read arguments. Waits within the existing research deadline.",
    }
    result.append({"type": "function", "function": submit})
    if allow_pages:
        page = deepcopy(submit)
        page["name"] = "research_page_submit"
        page["description"] = (
            "Start an independent public page read in explicit http or browse mode. "
            "Shares the bounded deferred queue with media. No browser_view, automatic "
            "routing or standalone comments mode. Continue independent work, then collect "
            "with web_read and the exact original arguments plus async_ticket."
        )
        page["parameters"]["properties"]["mode"]["enum"] = ["http", "browse"]
        page["parameters"]["properties"].pop("browser_view", None)
        result.append({"type": "function", "function": page})
    result.append({
        "type": "function",
        "function": {
            "name": "research_media_cancel",
            "description": "Request cancellation of one deferred ticket, not the whole research. "
                           "Collect the ticket afterwards; completed evidence is preserved. "
                           "Running page reads may need to finish within their original timeout.",
            "parameters": {
                "type": "object",
                "properties": {"async_ticket": {"type": "string"}},
                "required": ["async_ticket"],
                "additionalProperties": False,
            },
        },
    })
    return result


@dataclass
class _MediaJob:
    arguments: dict[str, Any]
    future: Future[dict[str, Any]]
    cancel: Event


class DeferredMedia:
    """Bounded tickets sharing one media worker; coordinator owns the registry."""

    def __init__(
        self,
        execute: Callable[[str, dict[str, Any]], dict[str, Any]],
        admit_control: Callable[[], str],
        cancelled: Callable[[], bool],
        deadline: float,
        max_pending: int = 1,
        *,
        allow_pages: bool = False,
    ) -> None:
        self.execute = execute
        self.admit_control = admit_control
        self.cancelled = cancelled
        self.deadline = deadline
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="research-media")
        self.max_pending = max(1, min(4, max_pending))
        self.allow_pages = allow_pages
        self._jobs: dict[str, _MediaJob] = {}
        self.run_token = uuid4().hex
        self.sequence = 0
        self.closed = False

    def pending(self) -> bool:
        return bool(self._jobs)

    def _phase(self, job: _MediaJob) -> str:
        if job.future.done():
            return "ready for collection"
        if job.cancel.is_set():
            return "cancellation requested"
        return "running" if job.future.running() else "queued"

    def state_line(self) -> str:
        """Re-emit all authoritative handles after context compression."""
        return "\n".join(
            f"Deferred {self._kind(job.arguments)} is {self._phase(job)}; not yet admitted to planner evidence. "
            "Collect with web_read arguments: "
            + json.dumps({**job.arguments, "async_ticket": ticket}, ensure_ascii=False)
            for ticket, job in self._jobs.items()
        )

    @staticmethod
    def _kind(arguments: dict[str, Any]) -> str:
        return "page" if arguments.get("mode") in {"http", "browse"} else "media"

    @staticmethod
    def _host(arguments: dict[str, Any]) -> str:
        try:
            return (urlparse(str(arguments.get("url") or "")).hostname or "").casefold().rstrip(".")
        except ValueError:
            return ""

    @staticmethod
    def _cancelled_result() -> dict[str, Any]:
        return {"ok": False, "status": "cancelled", "reason": "media_ticket_cancelled"}

    def _control(self) -> dict[str, Any] | None:
        if self.cancelled():
            return {"ok": False, "status": "cancelled", "reason": "user_cancelled"}
        reason = self.admit_control()
        return {"ok": False, "status": "budget_exhausted", "reason": reason} if reason else None

    def _run(self, arguments: dict[str, Any], cancel: Event) -> dict[str, Any]:
        if self.cancelled():
            return {"ok": False, "status": "cancelled", "reason": "user_cancelled"}
        def interrupted() -> bool:
            return self.cancelled() or cancel.is_set()

        try:
            with media_interrupt_scope(interrupted, self.deadline):
                check_media_interrupt()
                result = self.execute("web_read", arguments)
                # Preserve a genuine completed result, but don't misreport a
                # swallowed cancellation as an ordinary provider failure.
                if not result.get("ok"):
                    check_media_interrupt()
                return result
        except MediaInterrupted as exc:
            if exc.reason == "user_cancelled" and cancel.is_set() and not self.cancelled():
                return self._cancelled_result()
            status = "cancelled" if exc.reason == "user_cancelled" else "budget_exhausted"
            return {"ok": False, "status": status, "reason": exc.reason}
        except Exception as exc:
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    def _pending_result(self, ticket: str) -> dict[str, Any]:
        job = self._jobs[ticket]
        return {"ok": False, "status": "pending", "async_ticket": ticket,
                "phase": self._phase(job),
                "collect_arguments": {**deepcopy(job.arguments), "async_ticket": ticket},
                "reason": "collect_media_ticket",
                "message": "Repeat the submitted web_read arguments with async_ticket to collect."}

    def _capacity_result(self) -> dict[str, Any]:
        return {"ok": False, "status": "pending", "reason": "media_tickets_full",
                "pending_tickets": [self._pending_result(ticket) for ticket in self._jobs],
                "message": "Collect outstanding tickets before adding more or doing competing synchronous work."}

    @staticmethod
    def _media(name: str, arguments: dict[str, Any]) -> bool:
        mode = str(arguments.get("mode") or "auto").strip().lower()
        return name in {"video_frames", "video_inspect_local"} or (
            name == "web_read" and (
                mode in {"video", "audio"} or
                (mode in {"auto", "http"} and looks_like_media_url(str(arguments.get("url") or "")))
            )
        )

    def _conflicting_page_jobs(self, name: str, arguments: dict[str, Any]) -> list[str]:
        """Keep deferred page reads inside the original per-run resource limits.

        Explicit HTTP reads can overlap other hosts; auto may upgrade to browse.
        Reserve the whole matching lane rather than inventing a second host counter.
        """
        if not self.allow_pages or name != "web_read":
            return []
        mode = str(arguments.get("mode") or "auto").strip().lower()
        host = self._host(arguments)
        conflicts = []
        for ticket, job in self._jobs.items():
            if job.future.done() or self._kind(job.arguments) != "page":
                continue
            deferred_mode = job.arguments["mode"]
            if deferred_mode == "browse" and mode in {"auto", "browse"}:
                conflicts.append(ticket)
            elif deferred_mode == "http" and mode in {"auto", "http", "comments"}:
                job_host = self._host(job.arguments)
                if not host or not job_host or host == job_host:
                    conflicts.append(ticket)
        return conflicts

    def __call__(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if self.closed:
            return {"ok": False, "error": "deferred media run is closed"}
        if name == "research_page_submit" and not self.allow_pages:
            return {"ok": False, "error": "deferred page reads are disabled"}
        if name in {"research_media_submit", "research_page_submit"}:
            refused = self._control()
            if refused is not None:
                return refused
            try:
                valid_url = _public_url(arguments.get("url"))
            except ValueError:
                valid_url = ""
            mode = arguments.get("mode")
            if not valid_url or "async_ticket" in arguments:
                return {"ok": False, "error": "deferred read requires a public URL without an existing ticket"}
            if name == "research_media_submit":
                if mode not in {"video", "audio"}:
                    return {"ok": False, "error": "deferred media requires explicit video/audio mode"}
            elif (
                mode not in {"http", "browse"} or "browser_view" in arguments
                or (mode == "http" and looks_like_media_url(str(arguments.get("url") or "")))
            ):
                return {"ok": False, "error": "deferred page requires independent explicit http/browse mode"}
            for existing_ticket, existing_job in self._jobs.items():
                if existing_job.arguments == arguments:
                    return self._pending_result(existing_ticket)
            if len(self._jobs) >= self.max_pending:
                return self._capacity_result()
            self.sequence += 1
            ticket = f"M{self.run_token}-{self.sequence:04d}"
            original = deepcopy(arguments)
            cancel = Event()
            try:
                future = self.pool.submit(copy_context().run, self._run, deepcopy(original), cancel)
            except RuntimeError:
                return {"ok": False, "error": "deferred media worker unavailable"}
            self._jobs[ticket] = _MediaJob(original, future, cancel)
            return self._pending_result(ticket)
        if name == "research_media_cancel":
            refused = self._control()
            if refused is not None:
                return refused
            cancel_ticket = arguments.get("async_ticket")
            cancel_job = self._jobs.get(cancel_ticket) if isinstance(cancel_ticket, str) else None
            if cancel_job is None or not isinstance(cancel_ticket, str):
                return {"ok": False, "error": "unknown media ticket"}
            if not cancel_job.future.done():
                cancel_job.cancel.set()
                cancel_job.future.cancel()
            return self._pending_result(cancel_ticket)
        if name == "web_read" and "async_ticket" in arguments:
            refused = self._control()
            if refused is not None:
                return refused
            supplied = {key: value for key, value in arguments.items() if key != "async_ticket"}
            collect_ticket = arguments["async_ticket"]
            collect_job = self._jobs.get(collect_ticket) if isinstance(collect_ticket, str) else None
            if not isinstance(collect_ticket, str) or collect_job is None or supplied != collect_job.arguments:
                return {"ok": False, "error": "unknown media ticket or changed read arguments"}
            # An explicit collect means the planner is ready to use the
            # result. Wait within the existing run deadline, not in repeated
            # model/tool rounds. Poll internally only to observe cancellation.
            while True:
                if self.cancelled():
                    return {"ok": False, "status": "cancelled", "reason": "user_cancelled"}
                remaining = self.deadline - time.monotonic()
                if remaining <= 0:
                    return {"ok": False, "status": "budget_exhausted", "reason": "wall_time"}
                try:
                    result = (self._cancelled_result() if collect_job.future.cancelled() else
                              collect_job.future.result(timeout=min(0.25, remaining)))
                except FutureTimeout:
                    continue
                if self.cancelled():
                    return {"ok": False, "status": "cancelled", "reason": "user_cancelled"}
                break
            del self._jobs[collect_ticket]
            return result
        if self.pending() and self._media(name, arguments):
            refused = self._control()
            return refused if refused is not None else self._capacity_result()
        conflicts = self._conflicting_page_jobs(name, arguments)
        if conflicts:
            refused = self._control()
            if refused is not None:
                return refused
            return {"ok": False, "status": "pending", "reason": "deferred_resource_busy",
                    "pending_tickets": [self._pending_result(ticket) for ticket in conflicts]}
        return self.execute(name, arguments)

    def close(self) -> list[dict[str, Any]]:
        """Cancel queued work first, drain started work, preserve real results."""
        if self.closed:
            return []
        self.closed = True
        rows = []
        try:
            for job in self._jobs.values():
                job.future.cancel()
            for job in self._jobs.values():
                if job.future.cancelled():
                    continue
                rows.append({"name": "web_read", "arguments": job.arguments,
                             "result": job.future.result()})
            return rows
        finally:
            self.pool.shutdown(wait=True, cancel_futures=True)
            self._jobs.clear()
