"""Startup isolation and default-deny network guard for ordinary unit tests."""
from __future__ import annotations

import os
from pathlib import Path
import socket
import subprocess
import sys
import threading

import pytest

from tests.support.import_isolation import (
    AMBIENT_CREDENTIAL_ENV_NAMES,
    scrub_ambient_environment,
)
from tests.support.network_guard import (
    ALLOW_EXTERNAL_ENV,
    OutboundNetworkBlocked,
    is_loopback_host,
)


@pytest.mark.parametrize("scrub", [False, True])
def test_internal_services_use_test_database(tmp_path: Path, monkeypatch, scrub: bool) -> None:
    from src.application import runtime_repository as runtime

    expected = tmp_path / "api-runtime" / "runtime.db"
    if scrub:
        scrub_ambient_environment()
    assert runtime.runtime_database_path() == expected
    assert runtime.runtime_current_dir() == expected.parent / "current"
    assert runtime.runtime_archive_dir() == expected.parent / "sessions"
    assert runtime.get_session_attachment_service().repository.database.path == expected

    other = tmp_path / "other.db"
    monkeypatch.setenv("STUDY_AGENT_RUNTIME_DB", str(other))
    runtime.reset_runtime_repository_cache()
    assert runtime.get_session_attachment_service().repository.database.path == other


def test_dotenv_loading_is_blocked_before_business_imports() -> None:
    import dotenv

    assert os.environ.get("STUDY_AGENT_DISABLE_DOTENV") == "1"
    assert getattr(dotenv.load_dotenv, "__name__", "") == "_dotenv_disabled_for_tests"


def test_fresh_process_import_cannot_load_project_dotenv(tmp_path: Path) -> None:
    package = tmp_path / "probe_pkg"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "client.py").write_text(
        "from dotenv import load_dotenv\nload_dotenv()\n", encoding="utf-8"
    )
    (tmp_path / ".env").write_text(
        "STUDY_AGENT_ISOLATION_PROBE=leaked\n", encoding="utf-8"
    )
    repo_root = Path(__file__).resolve().parents[1]
    script = (
        "import os, sys\n"
        f"sys.path.insert(0, {str(tmp_path)!r})\n"
        f"sys.path.insert(0, {str(repo_root)!r})\n"
        "from tests.support.import_isolation import disable_dotenv_loading\n"
        "disable_dotenv_loading()\n"
        "import probe_pkg.client\n"
        "print(os.environ.get('STUDY_AGENT_ISOLATION_PROBE', 'blocked'))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "blocked"


def test_ambient_credentials_are_scrubbed_before_collection(monkeypatch) -> None:
    assert "DEEPSEEK_API_KEY" in AMBIENT_CREDENTIAL_ENV_NAMES
    for name, value in (
        ("DEEPSEEK_API_KEY", "real-secret"),
        ("OPENAI_API_KEY", "real-openai-secret"),
        ("STUDY_AGENT_API_TOKEN", "real-api-token"),
        ("WEB_DEEPSEEK_SEARCH_ENABLED", "true"),
        ("WEB_DEEPSEEK_SEARCH_AUTHORIZATION_ID", "ambient-approval"),
        ("LLM_SPEND_CAP_CNY", "10"),
        ("STUDY_AGENT_RUNTIME_DB", "C:/real/runtime.db"),
    ):
        monkeypatch.setenv(name, value)
    scrub_ambient_environment()
    for name in (
        "DEEPSEEK_API_KEY",
        "OPENAI_API_KEY",
        "STUDY_AGENT_API_TOKEN",
        "WEB_DEEPSEEK_SEARCH_ENABLED",
        "WEB_DEEPSEEK_SEARCH_AUTHORIZATION_ID",
        "LLM_SPEND_CAP_CNY",
        "STUDY_AGENT_RUNTIME_DB",
    ):
        assert name not in os.environ


def test_fresh_process_startup_scrubs_ambient_credentials(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[1]
    script = (
        f"import sys; sys.path.insert(0, {str(repo_root)!r})\n"
        "from tests.support.import_isolation import isolate_test_startup\n"
        "isolate_test_startup()\n"
        "import os\n"
        "names = ['DEEPSEEK_API_KEY', 'STUDY_AGENT_API_TOKEN', "
        "'WEB_DEEPSEEK_SEARCH_AUTHORIZATION_ID']\n"
        "print(','.join(name for name in names if name in os.environ) or 'clean')\n"
    )
    env = {
        **os.environ,
        "DEEPSEEK_API_KEY": "ambient-secret",
        "STUDY_AGENT_API_TOKEN": "ambient-token",
        "WEB_DEEPSEEK_SEARCH_AUTHORIZATION_ID": "ambient-approval",
    }
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        timeout=15,
        env=env,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "clean"


def test_llm_client_honors_explicit_disable_dotenv_flag(monkeypatch) -> None:
    import src.llm_client as llm_client

    calls: list[bool] = []
    monkeypatch.setattr(llm_client, "load_dotenv", lambda: calls.append(True))
    monkeypatch.setenv("STUDY_AGENT_DISABLE_DOTENV", "1")
    llm_client._load_project_dotenv()
    assert calls == []

    monkeypatch.delenv("STUDY_AGENT_DISABLE_DOTENV", raising=False)
    llm_client._load_project_dotenv()
    assert calls == [True]


def test_external_socket_and_dns_are_blocked_by_default() -> None:
    sock = socket.socket()
    try:
        with pytest.raises(OutboundNetworkBlocked, match="non-loopback"):
            sock.connect(("203.0.113.10", 443))
        with pytest.raises(OutboundNetworkBlocked, match="non-loopback"):
            sock.connect_ex(("203.0.113.10", 443))
    finally:
        sock.close()

    with pytest.raises(OutboundNetworkBlocked, match="non-loopback"):
        socket.create_connection(("example.com", 80), timeout=1)
    with pytest.raises(OutboundNetworkBlocked, match="non-loopback"):
        socket.getaddrinfo("example.com", 80)


def test_loopback_network_is_allowed() -> None:
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    server.settimeout(2)
    port = server.getsockname()[1]
    accepted: list[bool] = []

    def accept_one() -> None:
        try:
            connection, _address = server.accept()
        except OSError:
            return
        accepted.append(True)
        connection.close()

    thread = threading.Thread(target=accept_one, daemon=True)
    thread.start()
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=2):
            pass
        thread.join(timeout=2)
        assert accepted == [True]
        assert socket.getaddrinfo("localhost", 80)
    finally:
        server.close()
        thread.join(timeout=2)


def test_loopback_classifier_covers_ipv6_and_mapped_addresses() -> None:
    assert is_loopback_host("localhost")
    assert is_loopback_host("127.0.0.1")
    assert is_loopback_host("::1")
    assert is_loopback_host("::ffff:127.0.0.1")
    assert not is_loopback_host("example.com")
    assert not is_loopback_host("203.0.113.10")
    assert not is_loopback_host("")


def test_explicit_network_opt_in_is_cleared_between_tests(monkeypatch) -> None:
    assert ALLOW_EXTERNAL_ENV not in os.environ
    assert os.environ.get("STUDY_AGENT_ALLOW_TEST_NETWORK") is None
