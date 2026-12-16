"""Run-local, opt-in deferred reads. Tickets are not evidence."""
from __future__ import annotations

import json
import time
from uuid import uuid4
from concurrent.futures import Future, ThreadPoolExecutor, TimeoutError as FutureTimeout
from contextvars import Context, copy_context
from contextlib import ExitStack
from copy import deepcopy
from dataclasses import dataclass
from threading import Event, RLock
from typing import Any, Callable

from src.tools.research_read_admission import ReadAdmission, read_resource_keys
from src.web.media_interrupt import MediaInterrupted, check_media_interrupt, media_interrupt_scope
from src.web.read_budget import looks_like_media_url
from src.web.tool_evidence import _public_url


def deferred_tools(
    tools: list[dict[str, Any]], max_pending: int = 1, *, allow_pages: bool = False,
    workers: int = 1,
) -> list[dict[str, Any]]:
    """Extend only the experimental autonomous tool schema."""
    result = deepcopy(tools)
    read = next(tool["function"] for tool in result if tool["function"]["name"] == "web_read")
    submit = deepcopy(read)
    submit["name"] = "research_read_submit"
    modes = ["video", "audio", "http", "browse"] if allow_pages else ["video", "audio"]
    submit["description"] = (
        "Start a bounded independent public read without waiting, in an explicit allowed mode. "
        f"Up to {max_pending} outstanding tickets share {workers} background execution slots. "
        "A ticket is not evidence. Do independent work, collect ready tickets first using "
        "web_read with the exact original arguments plus async_ticket, and collect all before finishing. "
        "No automatic routing, standalone comments or browser_view. "
        "Collection waits within the existing research deadline."
    )
    submit["parameters"]["properties"]["mode"]["enum"] = modes
    submit["parameters"]["properties"].pop("browser_view", None)
    submit["parameters"]["required"] = ["url", "mode"]
    read["parameters"]["properties"]["async_ticket"] = {
        "type": "string",
        "description": "Collect a research_read_submit ticket after independent work; "
        "repeat its exact read arguments. Waits within the existing research deadline.",
    }
    result.append({"type": "function", "function": submit})
    result.append({
        "type": "function",
        "function": {
            "name": "research_read_cancel",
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
class _ReadJob:
    arguments: dict[str, Any]
    future: Future[dict[str, Any]]
    cancel: Event
    context: Context
    ticket: str


class DeferredReads:
    """Run-local tickets and resource-aware, work-conserving background dispatch."""

    def __init__(
        self,
        execute: Callable[[str, dict[str, Any]], dict[str, Any]],
        admit_control: Callable[[], str],
        cancelled: Callable[[], bool],
        deadline: float,
        max_pending: int = 1,
        *,
        allow_pages: bool = False,
        host_limit: int = 4,
        workers: int = 1,
        on_completed: Callable[[str, dict[str, Any]], None] | None = None,
        on_submitted: Callable[[str, dict[str, Any]], None] | None = None,
        on_cancelled: Callable[[str], None] | None = None,
    ) -> None:
        self.execute = execute
        self.admit_control = admit_control
        self.cancelled = cancelled
        self.deadline = deadline
        self.max_pending = max(1, min(4, max_pending))
        self.workers = max(1, min(self.max_pending, workers)) if allow_pages else 1
        self.pool = ThreadPoolExecutor(max_workers=self.workers, thread_name_prefix="research-deferred-read")
        self._lock = RLock()
        self._running = 0
        self.on_completed = on_completed
        self.on_submitted = on_submitted
        self.on_cancelled = on_cancelled
        self.allow_pages = allow_pages
        self.admission = ReadAdmission(host_limit)
        self._jobs: dict[str, _ReadJob] = {}
        self.run_token = uuid4().hex
        self.sequence = 0
        self.closed = False

    def pending(self) -> bool:
        return bool(self._jobs)

    def _phase(self, job: _ReadJob) -> str:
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
    def _cancelled_result() -> dict[str, Any]:
        return {"ok": False, "status": "cancelled", "reason": "read_ticket_cancelled"}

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

    def _execute_reserved(self, job: _ReadJob, lease: ExitStack) -> None:
        """Only dispatched jobs own a worker and a resource lease."""
        try:
            result = job.context.run(self._run, deepcopy(job.arguments), job.cancel)
        except Exception as exc:
            result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        except BaseException as exc:
            with self._lock:
                lease.close()
                self._running -= 1
                job.future.set_exception(exc)
                self._dispatch_locked()
            return
        # Keep IO outside the scheduler mutex. Publish the future only
        # after the journal write has succeeded or the failure is reported.
        if self.on_completed is not None and result.get("ok") is True:
            try:
                self.on_completed(job.ticket, {
                    "name": "web_read", "arguments": deepcopy(job.arguments), "result": deepcopy(result),
                })
            except Exception as exc:
                result = {**result, "deferred_checkpoint_error": f"{type(exc).__name__}: {exc}"}
        with self._lock:
            lease.close()
            self._running -= 1
            job.future.set_result(result)
            self._dispatch_locked()

    def _dispatch_locked(self) -> None:
        """Scan queued jobs in order, skipping saturated resource keys.

        The caller holds _lock. Reserve before handing work to the pool, so
        workers never wait for a resource held by a different job.
        """
        if self.closed:
            return
        for job in list(self._jobs.values()):
            if self._running >= self.workers:
                break
            if job.future.done() or job.future.running():
                continue
            lease = ExitStack()
            reason = lease.enter_context(self.admission.acquire(
                read_resource_keys("web_read", job.arguments), deadline=self.deadline,
                cancelled=lambda: self.cancelled() or job.cancel.is_set(), wait=False,
            ))
            if reason:
                lease.close()
                if reason == "deferred_resource_busy":
                    continue
                if not job.future.set_running_or_notify_cancel():
                    continue
                if reason == "user_cancelled" and job.cancel.is_set() and not self.cancelled():
                    job.future.set_result(self._cancelled_result())
                else:
                    job.future.set_result({
                        "ok": False, "status": "cancelled" if reason == "user_cancelled" else "budget_exhausted",
                        "reason": reason,
                    })
                continue
            if not job.future.set_running_or_notify_cancel():
                lease.close()
                continue
            self._running += 1
            try:
                self.pool.submit(self._execute_reserved, job, lease)
            except RuntimeError:
                self._running -= 1
                lease.close()
                job.future.set_result({"ok": False, "error": "deferred read worker unavailable"})

    def _dispatch(self) -> None:
        with self._lock:
            self._dispatch_locked()

    def _pending_result(self, ticket: str) -> dict[str, Any]:
        job = self._jobs[ticket]
        return {"ok": False, "status": "pending", "async_ticket": ticket,
                "phase": self._phase(job),
                "collect_arguments": {**deepcopy(job.arguments), "async_ticket": ticket},
                "reason": "collect_read_ticket",
                "message": "Repeat the submitted web_read arguments with async_ticket to collect."}

    def _capacity_result(self) -> dict[str, Any]:
        return {"ok": False, "status": "pending", "reason": "read_tickets_full",
                "pending_tickets": [self._pending_result(ticket) for ticket in self._jobs],
                "message": "Collect outstanding tickets before adding more or doing competing synchronous work."}

    def _foreground(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        keys = read_resource_keys(name, arguments)
        if not keys:
            return self.execute(name, arguments)
        try:
            with self.admission.acquire(
                keys, deadline=self.deadline, cancelled=self.cancelled, wait=False,
            ) as reason:
                if not reason:
                    return self.execute(name, arguments)
        finally:
            # Foreground leases may have been the last obstacle to queued work.
            self._dispatch()
        refused = self._control()
        if refused is not None:
            return refused
        if reason == "user_cancelled":
            return {"ok": False, "status": "cancelled", "reason": reason}
        if reason == "wall_time":
            return {"ok": False, "status": "budget_exhausted", "reason": reason}
        conflicts = [
            self._pending_result(ticket)
            for ticket, job in self._jobs.items()
            if not job.future.done() and set(keys).intersection(
                read_resource_keys("web_read", job.arguments)
            )
        ]
        return {"ok": False, "status": "pending", "reason": reason,
                "pending_tickets": conflicts,
                "message": "Resource capacity is currently occupied; collect relevant ready tickets or retry after independent work."}

    def __call__(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if self.closed:
            return {"ok": False, "error": "deferred read run is closed"}
        if name == "research_read_submit":
            refused = self._control()
            if refused is not None:
                return refused
            try:
                valid_url = _public_url(arguments.get("url"))
            except ValueError:
                valid_url = ""
            mode = arguments.get("mode")
            if not valid_url or "async_ticket" in arguments or "browser_view" in arguments:
                return {"ok": False, "error": "deferred read requires an independent public URL and no ticket/browser_view"}
            if mode not in {"video", "audio"}:
                if not self.allow_pages or mode not in {"http", "browse"}:
                    return {"ok": False, "error": "deferred read mode not enabled"}
                if mode == "http" and looks_like_media_url(str(arguments.get("url") or "")):
                    return {"ok": False, "error": "use explicit media mode for media URLs"}
            for existing_ticket, existing_job in self._jobs.items():
                if existing_job.arguments == arguments:
                    return self._pending_result(existing_ticket)
            if len(self._jobs) >= self.max_pending:
                return self._capacity_result()
            self.sequence += 1
            ticket = f"M{self.run_token}-{self.sequence:04d}"
            original = deepcopy(arguments)
            cancel = Event()
            # Submission intent is durable before dispatch. Failure is explicit
            # and no network work starts for an unrecorded intent.
            if self.on_submitted is not None:
                try:
                    self.on_submitted(ticket, deepcopy(original))
                except Exception as exc:
                    return {"ok": False, "error": f"deferred submission checkpoint failed: {type(exc).__name__}: {exc}"}
            with self._lock:
                future: Future[dict[str, Any]] = Future()
                self._jobs[ticket] = _ReadJob(original, future, cancel, copy_context(), ticket)
                self._dispatch_locked()
                return self._pending_result(ticket)
        if name == "research_read_cancel":
            refused = self._control()
            if refused is not None:
                return refused
            cancel_ticket = arguments.get("async_ticket")
            cancel_job = self._jobs.get(cancel_ticket) if isinstance(cancel_ticket, str) else None
            if cancel_job is None or not isinstance(cancel_ticket, str):
                return {"ok": False, "error": "unknown read ticket"}
            checkpoint_error = ""
            if not cancel_job.future.done() and self.on_cancelled is not None:
                try:
                    self.on_cancelled(cancel_ticket)
                except Exception as exc:
                    checkpoint_error = f"{type(exc).__name__}: {exc}"
            with self._lock:
                if not cancel_job.future.done():
                    cancel_job.cancel.set()
                    cancel_job.future.cancel()
                self._dispatch_locked()
                response = self._pending_result(cancel_ticket)
                if checkpoint_error:
                    response["deferred_checkpoint_error"] = checkpoint_error
                return response
        if name == "web_read" and "async_ticket" in arguments:
            refused = self._control()
            if refused is not None:
                return refused
            supplied = {key: value for key, value in arguments.items() if key != "async_ticket"}
            collect_ticket = arguments["async_ticket"]
            collect_job = self._jobs.get(collect_ticket) if isinstance(collect_ticket, str) else None
            if not isinstance(collect_ticket, str) or collect_job is None or supplied != collect_job.arguments:
                return {"ok": False, "error": "unknown read ticket or changed read arguments"}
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
            with self._lock:
                del self._jobs[collect_ticket]
                self._dispatch_locked()
            return result
        return self._foreground(name, arguments)

    def close(self) -> list[dict[str, Any]]:
        """Cancel queued work first, drain started work, preserve real results."""
        with self._lock:
            if self.closed:
                return []
            self.closed = True
            jobs = list(self._jobs.values())
            for job in jobs:
                job.future.cancel()
        rows = []
        try:
            for job in jobs:
                if job.future.cancelled():
                    continue
                rows.append({"name": "web_read", "arguments": job.arguments,
                             "result": job.future.result()})
            return rows
        finally:
            self.pool.shutdown(wait=True, cancel_futures=True)
            with self._lock:
                self._jobs.clear()
