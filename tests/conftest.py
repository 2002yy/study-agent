# ruff: noqa: E402
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from fastapi.testclient import TestClient

# Test-startup isolation must execute before any business module is imported:
# never read a developer/deployment .env and never allow real outbound sockets.
from tests.support.import_isolation import isolate_test_startup
from tests.support.network_guard import install_network_guard

isolate_test_startup()
install_network_guard()

# Cover imports, collection and background work outside a test fixture, too.
_collection_root = TemporaryDirectory(prefix="study-test-")
os.environ["STUDY_AGENT_RUNTIME_DB"] = str(Path(_collection_root.name) / "runtime.db")

from src.api import app
from src.application import runtime_repository as runtime
from src.application.chat_service import ChatDependencies, ChatService
from src.application.group_chat_service import GroupChatService, GroupDependencies
from src.application.news_service import NewsService
from src.application.memory_service import MemoryService
from src.application.rag_run_service import RagRunService
from src.application.web_lookup_service import WebLookupService
from src.application.tool_service import ToolService
from src.application.runtime_repository import (
    get_chat_service,
    get_group_service,
    get_news_service,
    get_memory_service,
    get_rag_run_service,
    get_session_service,
    get_tool_service,
    get_web_lookup_service,
)
from src.application.session_service import SessionService
from src.context_builder import build_messages
from src.infrastructure.sqlite.database import RuntimeDatabase
from src.mode_manager import RuntimeModes
from src.performance_budget import chat_max_tokens
from src.repositories.runtime_repository import RuntimeRepository
from src.repositories.group_repository import GroupRepository
from src.repositories.news_repository import NewsRepository
from src.repositories.memory_repository import MemoryRepository
from src.repositories.rag_repository import RagRepository
from src.repositories.tool_repository import ToolRepository
from src.repositories.web_lookup_repository import WebLookupRepository
from src.router import route_request
from src.tools.registry import create_default_tool_registry
from src.tools.web_agent import WebToolTrace
from src.workflows.store import WorkflowStore
from src.workflows import store as workflow_store_module


class FakeRagResult:
    status = "skipped"
    context = ""

    def to_dict(self):
        return {
            "status": self.status,
            "context": self.context,
            "result_count": 0,
            "results": [],
        }


DEFAULT_TEST_API_TOKEN = "test-api-token"


@pytest.fixture(autouse=True)
def _default_api_token(monkeypatch):
    """Give API tests the header the server now requires.

    The middleware refuses every private request without a token, so a test that
    is not about authentication would otherwise fail at the gate instead of
    testing its own subject. Tests that set their own
    ``STUDY_AGENT_API_TOKEN`` (the auth tests) keep full control: the header is
    only injected while the environment still holds this fixture's value.
    """

    if "STUDY_AGENT_API_TOKEN" not in os.environ:
        monkeypatch.setenv("STUDY_AGENT_API_TOKEN", DEFAULT_TEST_API_TOKEN)

    original_init = TestClient.__init__

    def with_token_header(self, *args, **kwargs):
        if os.environ.get("STUDY_AGENT_API_TOKEN") == DEFAULT_TEST_API_TOKEN:
            headers = dict(kwargs.get("headers") or {})
            headers.setdefault("X-Study-Agent-Token", DEFAULT_TEST_API_TOKEN)
            kwargs["headers"] = headers
        original_init(self, *args, **kwargs)

    monkeypatch.setattr(TestClient, "__init__", with_token_header)
    yield


@dataclass
class RuntimeTestContext:
    repository: RuntimeRepository
    session_service: SessionService
    current_dir: Path
    archive_dir: Path
    group_repository: GroupRepository
    group_service: GroupChatService
    news_repository: NewsRepository
    news_service: NewsService
    memory_repository: MemoryRepository
    memory_service: MemoryService
    rag_repository: RagRepository
    rag_run_service: RagRunService
    tool_repository: ToolRepository
    tool_service: ToolService
    web_lookup_repository: WebLookupRepository
    web_lookup_service: WebLookupService

    def override_chat(self, dependencies: ChatDependencies) -> ChatService:
        service = ChatService(self.repository, dependencies)
        app.dependency_overrides[get_chat_service] = lambda: service
        return service


def default_chat_dependencies() -> ChatDependencies:
    async def async_tokens(*args, **kwargs):
        yield "Hello"
        yield " stream"

    return ChatDependencies(
        load_runtime_modes=lambda: RuntimeModes(performance_mode="fast"),
        read_memory_bundle=lambda context_mode: {},
        build_role_prompt=lambda role, **kwargs: f"role prompt for {role}",
        route_request=route_request,
        retrieve_local_knowledge=lambda *args, **kwargs: FakeRagResult(),
        build_messages=build_messages,
        chat=lambda messages, **kwargs: f"reply:{messages[-1]['content']}",
        stream_chat=lambda *args, **kwargs: iter(["Hello", " stream"]),
        async_stream_chat=async_tokens,
        chat_max_tokens=chat_max_tokens,
        resolve_web_tools=lambda *args, **kwargs: WebToolTrace(enabled=False),
    )


@pytest.fixture(autouse=True)
def _hermetic_deployment_env(monkeypatch):
    """A developer/deployment .env must never change test behaviour."""

    for name in (
        "WEB_DEEP_MODEL_PLANNER",
        # Provider egress belongs to the deployment, not to the suite: the DDG
        # cases monkeypatch urlopen, and a configured proxy takes a different
        # opener path, so an ambient value would both defeat the monkeypatch and
        # send real traffic from tests.
        "WEB_DUCKDUCKGO_PROXY",
        "WEB_ENABLE_SEARXNG",
        "NEWS_ENABLE_SEARXNG",
        "WEB_ENABLE_BING_RSS",
        "WEB_ENABLE_DUCKDUCKGO",
        # A local .env with paid Search/Fetch enabled or a model key must not
        # make a unit test spend money or hit a real provider.
        "WEB_DEEPSEEK_SEARCH_ENABLED",
        "WEB_DEEPSEEK_SEARCH_MAX_REQUESTS",
        "WEB_DEEPSEEK_SEARCH_AUTHORIZATION_ID",
        "WEB_DEEPSEEK_FETCH_ENABLED",
        "WEB_DEEPSEEK_FETCH_MAX_REQUESTS",
        "WEB_DEEPSEEK_FETCH_AUTHORIZATION_ID",
        "WEB_PAID_TOOL_AUDIT_LOG",
        "STUDY_AGENT_ALLOW_TEST_NETWORK",
        "DEEPSEEK_API_KEY",
        "OPENAI_API_KEY",
        "LLM_SPEND_CAP_CNY",
        "LLM_SPEND_INPUT_CNY_PER_MTOK",
        "LLM_SPEND_OUTPUT_CNY_PER_MTOK",
        "LLM_SPEND_DEFAULT_MAX_TOKENS",
        "LLM_SPEND_EXPERIMENT_ID",
        "LLM_SPEND_EXPERIMENT_CAP_CNY",
        "LLM_SPEND_LEDGER_DB",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def runtime_test_context(tmp_path, monkeypatch):
    # Local developer .env files may enable a loopback SearXNG instance. Tests
    # remain hermetic unless a case explicitly opts a provider back in.
    monkeypatch.delenv("WEB_ENABLE_SEARXNG", raising=False)
    monkeypatch.delenv("NEWS_ENABLE_SEARXNG", raising=False)
    monkeypatch.delenv("SEARXNG_ALLOW_LOOPBACK", raising=False)
    monkeypatch.delenv("SEARXNG_ALLOW_LOCAL", raising=False)
    monkeypatch.delenv("SEARXNG_ALLOW_PRIVATE_NETWORK", raising=False)
    monkeypatch.setenv(
        "WEB_PAID_TOOL_AUDIT_LOG", str(tmp_path / "paid-tool-calls.jsonl")
    )
    api_root = tmp_path / "api-runtime"
    current_dir = api_root / "current"
    archive_dir = api_root / "sessions"
    # Internal callers bypass FastAPI overrides. Cover both inherited environment
    # and the fallback paths used when a test scrubs the environment.
    runtime.reset_runtime_repository_cache()
    for setting, default, path in (
        ("RUNTIME_DB", "DEFAULT_RUNTIME_DB", api_root / "runtime.db"),
        ("CURRENT_EXPORT_DIR", "DEFAULT_CURRENT_DIR", current_dir),
        ("ARCHIVE_EXPORT_DIR", "DEFAULT_ARCHIVE_DIR", archive_dir),
    ):
        monkeypatch.setenv(f"STUDY_AGENT_{setting}", str(path))
        monkeypatch.setattr(runtime, default, path)
    repository = RuntimeRepository(RuntimeDatabase(api_root / "runtime.db"))
    group_repository = GroupRepository(RuntimeDatabase(api_root / "runtime.db"))
    session_service = SessionService(
        repository,
        current_dir=current_dir,
        archive_dir=archive_dir,
    )
    chat_service = ChatService(repository, default_chat_dependencies())
    group_dependencies = GroupDependencies(
        retrieve_local_knowledge=lambda *args, **kwargs: FakeRagResult(),
        generate_opening=lambda **kwargs: "【纳西妲】\nopening",
        generate_reply=lambda *args, **kwargs: "【纳西妲】\ngroup reply",
        generate_reply_stream=lambda *args, **kwargs: (
            iter(["【纳西妲】\n", "stream reply"]),
            False,
        ),
        normalize_reply=lambda content: content,
        resolve_web_tools=lambda *args, **kwargs: WebToolTrace(enabled=False),
    )
    group_service = GroupChatService(
        group_repository,
        group_file=api_root / "chat" / "wechat_group.md",
        unread_file=api_root / "chat" / "wechat_unread.md",
        state_file=api_root / "chat" / "wechat_state.md",
        archive_dir=api_root / "group-archive",
        dependencies=group_dependencies,
    )
    news_repository = NewsRepository(RuntimeDatabase(api_root / "runtime.db"))
    news_service = NewsService(news_repository, group_service)
    memory_repository = MemoryRepository(RuntimeDatabase(api_root / "runtime.db"))
    memory_service = MemoryService(memory_repository)
    rag_repository = RagRepository(RuntimeDatabase(api_root / "runtime.db"))
    rag_run_service = RagRunService(rag_repository)
    tool_repository = ToolRepository(RuntimeDatabase(api_root / "runtime.db"))
    tool_service = ToolService(
        tool_repository,
        create_default_tool_registry(),
        workflow_store_factory=lambda: WorkflowStore(workflow_store_module.DEFAULT_WORKFLOW_DIR),
    )
    web_lookup_repository = WebLookupRepository(RuntimeDatabase(api_root / "runtime.db"))
    web_lookup_service = WebLookupService(web_lookup_repository)
    app.dependency_overrides[get_chat_service] = lambda: chat_service
    app.dependency_overrides[get_session_service] = lambda: session_service
    app.dependency_overrides[get_group_service] = lambda: group_service
    app.dependency_overrides[get_news_service] = lambda: news_service
    app.dependency_overrides[get_memory_service] = lambda: memory_service
    app.dependency_overrides[get_rag_run_service] = lambda: rag_run_service
    app.dependency_overrides[get_tool_service] = lambda: tool_service
    app.dependency_overrides[get_web_lookup_service] = lambda: web_lookup_service
    context = RuntimeTestContext(
        repository=repository,
        session_service=session_service,
        current_dir=current_dir,
        archive_dir=archive_dir,
        group_repository=group_repository,
        group_service=group_service,
        news_repository=news_repository,
        news_service=news_service,
        memory_repository=memory_repository,
        memory_service=memory_service,
        rag_repository=rag_repository,
        rag_run_service=rag_run_service,
        tool_repository=tool_repository,
        tool_service=tool_service,
        web_lookup_repository=web_lookup_repository,
        web_lookup_service=web_lookup_service,
    )
    yield context
    runtime.reset_runtime_repository_cache()
    app.dependency_overrides.pop(get_chat_service, None)
    app.dependency_overrides.pop(get_session_service, None)
    app.dependency_overrides.pop(get_group_service, None)
    app.dependency_overrides.pop(get_news_service, None)
    app.dependency_overrides.pop(get_memory_service, None)
    app.dependency_overrides.pop(get_rag_run_service, None)
    app.dependency_overrides.pop(get_tool_service, None)
    app.dependency_overrides.pop(get_web_lookup_service, None)
