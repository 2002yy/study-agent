"""Run-local, opt-in deferred media reads. Tickets are not evidence."""
from __future__ import annotations

import json
import time
from uuid import uuid4
from concurrent.futures import Future, ThreadPoolExecutor, TimeoutError as FutureTimeout
from contextvars import copy_context
from copy import deepcopy
from typing import Any, Callable

from src.web.media_interrupt import MediaInterrupted, check_media_interrupt, media_interrupt_scope
from src.web.read_budget import looks_like_media_url
from src.web.tool_evidence import _public_url


def deferred_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Extend only the experimental autonomous tool schema."""
    result = deepcopy(tools)
    read = next(tool["function"] for tool in result if tool["function"]["name"] == "web_read")
    submit = deepcopy(read)
    submit["name"] = "research_media_submit"
    submit["description"] = (
        "Start one bounded video/audio read without waiting. Returns a run-local ticket, "
        "not evidence. Continue independent searches or page reads. To collect, call "
        "web_read with the exact same arguments plus async_ticket. Only one outstanding "
        "media ticket is permitted. Do independent work first, then collect; collection "
        "waits within the existing research deadline. Collect before requesting other media or finishing."
    )
    submit["parameters"]["properties"]["mode"]["enum"] = ["video", "audio"]
    submit["parameters"]["required"] = ["url", "mode"]
    read["parameters"]["properties"]["async_ticket"] = {
        "type": "string",
        "description": "Collect a prior research_media_submit ticket after independent work; "
        "repeat its exact read arguments. Waits within the existing research deadline.",
    }
    result.append({"type": "function", "function": submit})
    return result


class DeferredMedia:
    """One outstanding read per research run; only the coordinator changes ownership."""

    def __init__(
        self,
        execute: Callable[[str, dict[str, Any]], dict[str, Any]],
        admit_control: Callable[[], str],
        cancelled: Callable[[], bool],
        deadline: float,
    ) -> None:
        self.execute = execute
        self.admit_control = admit_control
        self.cancelled = cancelled
        self.deadline = deadline
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="research-media")
        self.future: Future[dict[str, Any]] | None = None
        self.arguments: dict[str, Any] = {}
        self.ticket = ""
        self.run_token = uuid4().hex
        self.sequence = 0
        self.closed = False

    def pending(self) -> bool:
        return self.future is not None

    def state_line(self) -> str:
        """Re-emit the authoritative handle after context compression."""
        if self.future is None:
            return ""
        phase = "ready for collection" if self.future.done() else "running"
        args = {**self.arguments, "async_ticket": self.ticket}
        return (
            f"Deferred media is {phase}; not yet admitted to planner evidence. "
            "Collect with web_read arguments: " + json.dumps(args, ensure_ascii=False)
        )

    def _control(self) -> dict[str, Any] | None:
        if self.cancelled():
            return {"ok": False, "status": "cancelled", "reason": "user_cancelled"}
        reason = self.admit_control()
        return {"ok": False, "status": "budget_exhausted", "reason": reason} if reason else None

    def _run(self, arguments: dict[str, Any]) -> dict[str, Any]:
        if self.cancelled():
            return {"ok": False, "status": "cancelled", "reason": "user_cancelled"}
        try:
            with media_interrupt_scope(self.cancelled, self.deadline):
                check_media_interrupt()
                result = self.execute("web_read", arguments)
                # Preserve a genuine completed result, but don't misreport a
                # swallowed cancellation as an ordinary provider failure.
                if not result.get("ok"):
                    check_media_interrupt()
                return result
        except MediaInterrupted as exc:
            status = "cancelled" if exc.reason == "user_cancelled" else "budget_exhausted"
            return {"ok": False, "status": status, "reason": exc.reason}
        except Exception as exc:
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    def _pending_result(self) -> dict[str, Any]:
        return {"ok": False, "status": "pending", "async_ticket": self.ticket,
                "collect_arguments": {**deepcopy(self.arguments), "async_ticket": self.ticket},
                "reason": "collect_media_ticket",
                "message": "Repeat the submitted web_read arguments with async_ticket to collect."}

    @staticmethod
    def _media(name: str, arguments: dict[str, Any]) -> bool:
        mode = str(arguments.get("mode") or "auto").strip().lower()
        return name in {"video_frames", "video_inspect_local"} or (
            name == "web_read" and (
                mode in {"video", "audio"} or
                (mode in {"auto", "http"} and looks_like_media_url(str(arguments.get("url") or "")))
            )
        )

    def __call__(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if self.closed:
            return {"ok": False, "error": "deferred media run is closed"}
        if name == "research_media_submit":
            refused = self._control()
            if refused is not None:
                return refused
            if self.pending():
                return self._pending_result()
            try:
                valid_url = _public_url(arguments.get("url"))
            except ValueError:
                valid_url = ""
            if arguments.get("mode") not in {"video", "audio"} or not valid_url or "async_ticket" in arguments:
                return {"ok": False, "error": "deferred media requires an explicit public video/audio read"}
            self.sequence += 1
            self.ticket = f"M{self.run_token}-{self.sequence:04d}"
            self.arguments = deepcopy(arguments)
            # The existing gate admits the actual read in the worker; the
            # control call itself never spends or reserves a second read.
            try:
                self.future = self.pool.submit(copy_context().run, self._run, deepcopy(arguments))
            except RuntimeError:
                self.arguments = {}
                self.ticket = ""
                return {"ok": False, "error": "deferred media worker unavailable"}
            return self._pending_result()
        if name == "web_read" and "async_ticket" in arguments:
            refused = self._control()
            if refused is not None:
                return refused
            supplied = {key: value for key, value in arguments.items() if key != "async_ticket"}
            if self.future is None or arguments["async_ticket"] != self.ticket or supplied != self.arguments:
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
                    result = self.future.result(timeout=min(0.25, remaining))
                except FutureTimeout:
                    continue
                if self.cancelled():
                    return {"ok": False, "status": "cancelled", "reason": "user_cancelled"}
                break
            self.future = None
            self.arguments = {}
            self.ticket = ""
            return result
        if self.pending() and self._media(name, arguments):
            refused = self._control()
            return refused if refused is not None else self._pending_result()
        return self.execute(name, arguments)

    def close(self) -> list[dict[str, Any]]:
        """Drain the owned worker before finalizing; preserve uncollected real results."""
        if self.closed:
            return []
        self.closed = True
        try:
            if self.future is None:
                return []
            if self.future.cancel():
                return []
            result = self.future.result()
            return [{"name": "web_read", "arguments": self.arguments, "result": result}]
        finally:
            self.pool.shutdown(wait=True, cancel_futures=True)
            self.future = None
            self.arguments = {}
            self.ticket = ""
