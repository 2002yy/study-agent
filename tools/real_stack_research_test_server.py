"""Real-stack server variant for durable ResearchRun cancellation gates."""

from __future__ import annotations

from dataclasses import replace
import time
from typing import Any

from tools.real_stack_test_server import app, _real_stack_chat_service
from src.application.policy_chat_service import ExternalDataPolicyChatService
from src.application.runtime_repository import (
    get_chat_service,
    get_web_lookup_repository,
    get_web_lookup_service,
)
from src.application.web_lookup_service import WebLookupService
from src.tools.persistent_web_agent import PersistentWebToolAgent
from src.tools.web_agent import WebToolTrace

RESEARCH_PREFIX = "请联网研究："
DEEP_RESEARCH_PREFIX = "请深度研究："
DEEP_OBSERVATION_MARKER = "DEEP-OBSERVATION-42"
VIDEO_FIXTURE = "https://www.bilibili.com/video/BV1Va4y167wd?p=2"


class SlowDeterministicResearchGateway:
    """Pause external boundaries so the browser can cancel a running run."""

    def search(
        self,
        query: str,
        *,
        max_items: int = 10,
        max_results: int | None = None,
        **_kwargs: Any,
    ) -> list[dict[str, Any]]:
        time.sleep(2.0)
        return [
            {
                "title": query,
                "url": "https://docs.python.org/3/tutorial/classes.html",
                "source": "Python documentation",
                "snippet": f"Deterministic research evidence for {query}",
            }
        ][: (max_results or max_items)]

    def read(
        self, url: str, *, max_chars: int = 6000, **_kwargs: Any
    ) -> dict[str, Any]:
        time.sleep(0.08)
        content = (
            "Dependency injection keeps object construction outside the code that uses "
            "the dependency, so tests can replace the implementation explicitly."
        )
        return {
            "ok": True,
            "url": url,
            "content": content[:max_chars],
        }

    def warnings(self) -> list[dict[str, str]]:
        return []


def _real_stack_web_lookup_service() -> WebLookupService:
    return WebLookupService(
        get_web_lookup_repository(),
        SlowDeterministicResearchGateway(),
    )


class DeterministicDeepGateway:
    """Two-round fake search: the second page only exists after the first read."""

    def search(
        self,
        query: str,
        *,
        max_items: int = 10,
        max_results: int | None = None,
        **_kwargs: Any,
    ) -> list[dict[str, Any]]:
        time.sleep(1.2)
        if "FOLLOWUP" in query:
            url = "https://example.test/deep-followup"
            title = "Follow-up evidence"
        else:
            url = "https://example.test/deep-baseline"
            title = "Baseline evidence"
        return [
            {
                "title": f"{title} ({query})",
                "url": url,
                "source": "E2E deep source",
                "snippet": f"Deterministic deep result for {query}",
            }
        ][: (max_results or max_items)]

    def read(
        self, url: str, *, max_chars: int = 6000, **_kwargs: Any
    ) -> dict[str, Any]:
        time.sleep(0.08)
        if url == VIDEO_FIXTURE:
            text = "起跳前先确认落脚点。"
            return {
                "ok": True, "kind": "video", "url": url, "title": "动作教学测试样例",
                "content": ("[19.80–20.52] " + text + "这是模拟字幕，不能据此断言实际按键或人物位移。") * 6,
                "method": "subtitle", "transcript": [{"start": 19.8, "end": 20.52, "text": text}],
                "ocr": {"ok": True, "segments": [{"start": 20, "end": 20.4, "text": "第七关"}]},
            }
        if "baseline" in url:
            content = (
                f"{DEEP_OBSERVATION_MARKER} appears only in the page this round read. "
                "It anchors the follow-up query."
            )
        else:
            content = (
                "The follow-up page confirms the baseline table and adds the "
                "independent check the first round asked for."
            )
        title = "Baseline evidence" if "baseline" in url else "Follow-up evidence"
        return {"ok": True, "url": url, "title": title, "content": content[:max_chars]}

    def warnings(self) -> list[dict[str, str]]:
        return []


def _real_stack_deep_lookup_service() -> WebLookupService:
    return WebLookupService(
        get_web_lookup_repository(),
        DeterministicDeepGateway(),
    )


def _deterministic_deep_run_loop(
    messages: list[dict[str, Any]],
    *,
    execute_tool: Any = None,
    should_cancel: Any = None,
    request_context_provider: Any = None,
    on_round: Any = None,
    **_kwargs: Any,
) -> list[dict[str, Any]]:
    """A real autonomous loop shape with no model: search, read, follow up, read."""

    calls: list[dict[str, Any]] = []

    def step(name: str, arguments: dict[str, Any]) -> dict[str, Any] | None:
        if should_cancel is not None and should_cancel():
            return None
        context = request_context_provider(list(calls)) if request_context_provider else ""
        if name == "web_search" and "LATENCY-95" in context:
            arguments = {**arguments, "query": arguments["query"] + " LATENCY-95"}
        time.sleep(1.5)
        result = execute_tool(name, arguments) if execute_tool is not None else {}
        calls.append({"name": name, "arguments": dict(arguments), "result": result})
        if on_round and context:
            on_round(list(calls))
        return result

    if any(VIDEO_FIXTURE in str(row.get("content")) for row in messages):
        step("web_read", {"url": VIDEO_FIXTURE, "mode": "video", "start_seconds": 18, "video_seconds": 15})
        return calls
    if step("web_search", {"query": "OMEGA protocol latency baseline"}) is None:
        return calls
    if step("web_read", {"url": "https://example.test/deep-baseline", "max_chars": 4000}) is None:
        return calls
    if step(
        "web_search",
        {"query": f"FOLLOWUP {DEEP_OBSERVATION_MARKER} second round"},
    ) is None:
        return calls
    step("web_read", {"url": "https://example.test/deep-followup", "max_chars": 4000})
    return calls


def _deterministic_standard_run_loop(
    messages: list[dict[str, Any]],
    *,
    execute_tool: Any = None,
    should_cancel: Any = None,
    **_kwargs: Any,
) -> list[dict[str, Any]]:
    """One search and one read, slow enough for the browser to stop it."""

    calls: list[dict[str, Any]] = []

    def step(name: str, arguments: dict[str, Any]) -> dict[str, Any] | None:
        if should_cancel is not None and should_cancel():
            return None
        result = execute_tool(name, arguments) if execute_tool is not None else {}
        calls.append({"name": name, "arguments": dict(arguments), "result": result})
        return result

    if step("web_search", {"query": "Python object construction boundaries"}) is None:
        return calls
    step(
        "web_read",
        {"url": "https://docs.python.org/3/tutorial/classes.html", "max_chars": 4000},
    )
    return calls


def _resolve_deterministic_autonomous(
    user_input: str,
    *,
    deep: bool,
    loop: Any,
    owner_thread_id: str | None = None,
    owner_turn_id: str | None = None,
    resume_trace: dict[str, Any] | None = None,
    resume_requested: bool = False,
    **_kwargs: Any,
) -> WebToolTrace:
    agent = PersistentWebToolAgent(
        gateway=(
            DeterministicDeepGateway() if deep else SlowDeterministicResearchGateway()
        ),
        research_service=(
            _real_stack_deep_lookup_service() if deep else _real_stack_web_lookup_service()
        ),
        run_loop=loop,
    )
    return agent.resolve(
        user_input,
        owner_thread_id=owner_thread_id,
        owner_turn_id=owner_turn_id,
        research_intent=True,
        history_allowed=True,
        deep_requested=deep,
        resume_trace=resume_trace,
        resume_requested=resume_requested,
    )


def _resolve_deterministic_deep_research(
    user_input: str,
    *,
    owner_thread_id: str | None = None,
    owner_turn_id: str | None = None,
    resume_trace: dict[str, Any] | None = None,
    resume_requested: bool = False,
    **_kwargs: Any,
) -> WebToolTrace:
    return _resolve_deterministic_autonomous(
        user_input,
        deep=True,
        loop=_deterministic_deep_run_loop,
        owner_thread_id=owner_thread_id,
        owner_turn_id=owner_turn_id,
        resume_trace=resume_trace,
        resume_requested=resume_requested,
    )


def _resolve_deterministic_research(
    user_input: str,
    *,
    owner_thread_id: str | None = None,
    owner_turn_id: str | None = None,
    **kwargs: Any,
) -> WebToolTrace:
    """Replace only explicit research planning and preserve other chat fixtures."""

    text = user_input.strip()
    if text.startswith(DEEP_RESEARCH_PREFIX):
        return _resolve_deterministic_deep_research(
            user_input,
            owner_thread_id=owner_thread_id,
            owner_turn_id=owner_turn_id,
            **kwargs,
        )
    if not text.startswith(RESEARCH_PREFIX) and not kwargs.get("resume_trace"):
        return WebToolTrace(enabled=False)

    # A retry/resume re-enters with the run's stored query (no prefix). The
    # durable run's own research_mode decides which deterministic loop replays.
    run_id = str((kwargs.get("resume_trace") or {}).get("run_id") or "")
    deep = False
    if run_id:
        stored = get_web_lookup_repository().get(run_id)
        context = getattr(stored, "research_context", None)
        deep = isinstance(context, dict) and context.get("research_mode") == "deep"
    return _resolve_deterministic_autonomous(
        user_input,
        deep=deep,
        loop=_deterministic_deep_run_loop if deep else _deterministic_standard_run_loop,
        owner_thread_id=owner_thread_id,
        owner_turn_id=owner_turn_id,
        **kwargs,
    )


class _ResearchChatService(ExternalDataPolicyChatService):
    async def stream_async(self, prepared, on_reasoning=None):
        # Stand in for losing the writer after durable reads, before the first
        # token. The restart test separately terminates an actual subprocess.
        if prepared.turn.user_message.endswith(" [interrupt-answer]") and not prepared.is_continuation:
            from src.api.routes.chat_routes import _ClientDisconnected

            raise _ClientDisconnected()
        async for token in super().stream_async(prepared, on_reasoning=on_reasoning):
            yield token


def _real_stack_research_chat_service() -> ExternalDataPolicyChatService:
    base = _real_stack_chat_service()
    return _ResearchChatService(
        base.repository,
        replace(
            base.dependencies,
            resolve_web_tools=_resolve_deterministic_research,
        ),
    )


app.dependency_overrides[get_web_lookup_service] = _real_stack_web_lookup_service
app.dependency_overrides[get_chat_service] = _real_stack_research_chat_service
