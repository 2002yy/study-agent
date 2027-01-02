"""Offline controls for Windows desktop proxy routing and pinned TLS."""
from __future__ import annotations

import io
import os
import threading
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.news import article_fetcher as af
from src.web import safe_http as sh, system_proxy as proxy
from src.web.tool_gateway import GeneralWebGateway

_DEFAULT_RESOLVER = type(sh._RESOLVER_TUNNEL)


@pytest.fixture(autouse=True)
def vpn(monkeypatch):
    for key in list(os.environ):
        if key.casefold().endswith("_proxy"):
            monkeypatch.delenv(key)
    monkeypatch.setattr(proxy, "_WINDOWS", True)
    monkeypatch.setattr(sh, "_RESOLVER_TUNNEL", proxy.ResolverTunnel())
    monkeypatch.setenv("SAFE_HTTP_DOH_URL", "https://doh.example/resolve")
    monkeypatch.setenv("NO_PROXY", "localhost,skip.example")
    monkeypatch.setenv("WEB_DUCKDUCKGO_PROXY", "http://127.0.0.1:9001")
    monkeypatch.setattr(urllib.request, "getproxies", urllib.request.getproxies_environment)
    monkeypatch.setattr(urllib.request, "getproxies_registry",
                        lambda: {"https": "http://127.0.0.1:9002"}, raising=False)
    monkeypatch.setattr(urllib.request, "proxy_bypass_registry",
                        lambda host: host == "direct.example", raising=False)
    sh.reset_dns_stats()
    yield
    sh.reset_dns_stats()


def test_site_only_setting_does_not_mask_windows_proxy_or_override_bypass(monkeypatch):
    before = dict(os.environ)
    assert proxy.windows_settings("doh.example") == {
        "https": "http://127.0.0.1:9002", "no": "localhost,skip.example",
    }
    assert proxy.local_https_proxy("site.example") == ("127.0.0.1", 9002)
    assert proxy.local_https_proxy("skip.example") is None
    assert proxy.local_https_proxy("direct.example") is None
    assert proxy.windows_settings("direct.example") == {}
    assert dict(os.environ) == before
    monkeypatch.delenv("SAFE_HTTP_DOH_URL")
    assert proxy.local_https_proxy("site.example") is None


@pytest.mark.parametrize("url", ["https://127.0.0.1:9003", "http://proxy.example:8888",
                                 "http://user@127.0.0.1:9001", "http://127.0.0.1:99999"])
def test_pinned_tunnel_only_uses_supported_local_http_relay(monkeypatch, url):
    monkeypatch.setattr(urllib.request, "getproxies_registry", lambda: {"https": url})
    assert proxy.local_https_proxy("site.example") is None


def test_doh_uses_local_opener_for_both_families_and_reloads_settings(monkeypatch):
    monkeypatch.setattr(proxy, "local_https_proxy", lambda host: None)
    opened = []

    def build(handler):
        def send(req, timeout):
            opened.append((handler.proxies.get("https"), req.full_url, timeout))
            if req.full_url.endswith("type=A"):
                return io.BytesIO(b'{"Answer":[{"type":1,"data":"1.1.1.1"}]}')
            return io.BytesIO(b'{"Answer":[]}')
        return SimpleNamespace(open=send)

    monkeypatch.setattr(urllib.request, "build_opener", build)
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: pytest.fail("global opener"))
    assert sh.resolve_public_ips("site.example") == ["1.1.1.1"]
    assert [row[0] for row in opened] == ["http://127.0.0.1:9002"] * 2
    monkeypatch.setenv("HTTPS_PROXY", "http://explicit.example:8000")
    sh.resolve_public_ips("other.example")
    assert [row[0] for row in opened[-2:]] == ["http://explicit.example:8000"] * 2
    assert proxy.local_https_proxy("other.example") is None


@pytest.mark.parametrize("ip,authority", [("1.1.1.1", "1.1.1.1:443"),
                                         ("2606:4700:4700::1111", "[2606:4700:4700::1111]:443")])
def test_https_tunnel_uses_numeric_target_and_original_tls_host(monkeypatch, ip, authority):
    sock = Mock()
    sock.makefile.side_effect = [
        io.BytesIO(b"HTTP/1.1 200 Connection established\r\n\r\n"),
        io.BytesIO(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok"),
    ]
    tcp = Mock(return_value=sock)
    tls = Mock()
    tls.wrap_socket.return_value = sock
    monkeypatch.setattr(sh.socket, "create_connection", tcp)
    monkeypatch.setattr(sh.ssl, "create_default_context", lambda: tls)
    status, _, body, _ = sh.http_get_raw("https://docs.example/item", "docs.example", ip, timeout=5)
    assert status == 200 and body == b"ok"
    assert tcp.call_count == 1 and tcp.call_args.args[0] == ("127.0.0.1", 9002)
    connect, get = [call.args[0].decode("ascii") for call in sock.sendall.call_args_list]
    assert connect.startswith(f"CONNECT {authority} ") and "docs.example" not in connect
    assert "Host: docs.example" in get and "GET /item " in get
    tls.wrap_socket.assert_called_once_with(sock, server_hostname="docs.example")
    assert sock.close.called


def test_tunnel_failure_never_retries_direct_or_sends_page_request(monkeypatch):
    sock = Mock()
    sock.makefile.return_value = io.BytesIO(b"HTTP/1.1 403 Forbidden\r\n\r\n")
    tcp = Mock(return_value=sock)
    monkeypatch.setattr(sh.socket, "create_connection", tcp)
    with pytest.raises(OSError):
        sh.http_get_raw("https://docs.example/item", "docs.example", "1.1.1.1", timeout=5)
    assert tcp.call_count == 1 and sock.sendall.call_count == 1 and sock.close.called
    with pytest.raises(sh.SafeFetchRefusal):
        sh.http_get_raw("https://docs.example/item", "docs.example", "127.0.0.1", timeout=5)
    assert tcp.call_count == 1


@pytest.mark.parametrize("error,code", [
    (ValueError("dns_timeout"), "dns_timeout"), (ValueError("dns_empty"), "dns_empty"),
    (ValueError("unsafe_target"), "blocked"), (RuntimeError("secret detail"), "dns_failed"),
])
def test_dns_refusals_are_distinct_sanitized_and_never_trigger_other_readers(monkeypatch, error, code):
    def resolve(host, *, deadline):
        assert deadline is not None
        raise error

    monkeypatch.setattr(sh, "resolve_public_ips", resolve)
    monkeypatch.setattr(af, "_try_firecrawl", lambda *a, **k: pytest.fail("firecrawl"))
    monkeypatch.setattr(af, "_try_jina", lambda *a, **k: pytest.fail("jina"))
    monkeypatch.setattr("src.web.tool_gateway._browse_read_available", lambda: True)
    monkeypatch.setattr("src.web.tool_gateway._browse_read", lambda *a, **k: pytest.fail("browse"))
    monkeypatch.setattr("src.web.tool_gateway.fetch_deepseek", lambda *a, **k: pytest.fail("fetch"))
    monkeypatch.setenv("WEB_DEEPSEEK_FETCH_ENABLED", "true")
    gateway = GeneralWebGateway(github_reader=SimpleNamespace(supports=lambda url: False),
                                github_snapshotter=object(), search_strategy="research")
    result = gateway.read("https://docs.example/item", mode="auto")
    assert result["error_code"] == code and result["error"].startswith("security_refused:")
    assert "secret" not in str(result)


def test_partial_dns_timeout_through_proxy_is_never_cached(monkeypatch):
    monkeypatch.setattr(proxy, "local_https_proxy", lambda host: None)
    def send(req, timeout):
        if req.full_url.endswith("type=A"):
            return io.BytesIO(b'{"Answer":[{"type":1,"data":"1.1.1.1"}]}')
        raise urllib.error.URLError(TimeoutError("private detail"))

    monkeypatch.setattr(urllib.request, "build_opener", lambda *_: SimpleNamespace(open=send))
    with pytest.raises(ValueError, match="^dns_timeout$"):
        sh.resolve_public_ips("docs.example")
    assert not sh._DOH_CACHE and sh.get_dns_stats()["doh_failures"] == 1


def _mock_resolver(monkeypatch, answers):
    factory = Mock()

    def new(*args, **kwargs):
        conn = Mock()
        conn.sock = None
        conn.connect.side_effect = lambda: setattr(conn, "sock", Mock())

        def response():
            payload = next(answers)
            if isinstance(payload, Exception):
                raise payload
            resp = io.BytesIO(payload)
            resp.status, resp.will_close, resp.length = 200, False, 0
            return resp

        conn.getresponse.side_effect = response
        connections.append(conn)
        return conn

    connections = []
    factory.side_effect = new
    monkeypatch.setattr(proxy.http.client, "HTTPSConnection", factory)
    monkeypatch.setattr(proxy.ssl, "create_default_context", Mock())
    monkeypatch.setattr(urllib.request, "build_opener", lambda *_: pytest.fail("unexpected fallback"))
    return factory, connections


_PUBLIC = b'{"Status":0,"Answer":[{"type":1,"data":"1.1.1.1"}]}'
_EMPTY = b'{"Status":0,"Answer":[]}'


def test_one_stalled_relay_response_does_not_block_another_public_host(monkeypatch):
    resolver = _DEFAULT_RESOLVER()
    monkeypatch.setattr(sh, "_RESOLVER_TUNNEL", resolver)
    entered, release = threading.Event(), threading.Event()

    class Answers(threading.local):
        def __next__(self):
            if not entered.is_set():
                entered.set()
                assert release.wait(4)
            if getattr(self, "answered", False):
                return _EMPTY
            self.answered = True
            return _PUBLIC

    _, sessions = _mock_resolver(monkeypatch, Answers())
    with ThreadPoolExecutor(2) as pool:
        slow = pool.submit(sh.resolve_public_ips, "slow.example")
        assert entered.wait(2)
        try:
            fast = pool.submit(sh.resolve_public_ips, "fast.example")
            assert fast.result(timeout=1) == ["1.1.1.1"]
        finally:
            release.set()
        assert slow.result(timeout=2) == ["1.1.1.1"]
    assert len(sessions) == 2
    for conn in sessions:
        conn.set_tunnel.assert_called_once_with("doh.example", 443)


@pytest.mark.parametrize("deadline,expected", [(None, [10, 4]), (107, [7, 1])])
def test_slow_connect_borrows_only_from_same_dual_stack_budget(monkeypatch, deadline, expected):
    now = [100.0]
    seen = []

    def read(url, relay, timeout):
        seen.append(timeout)
        if url.endswith("type=A"):
            now[0] += 6
            return _PUBLIC
        assert url.endswith("type=AAAA")
        return _EMPTY

    monkeypatch.setattr(sh._RESOLVER_TUNNEL, "read", read)
    monkeypatch.setattr(proxy.time, "monotonic", lambda: now[0])
    assert sh.resolve_public_ips("cold.example", deadline=deadline) == ["1.1.1.1"]
    assert seen == expected


def test_exhausted_relay_pair_cannot_admit_only_the_first_address_family(monkeypatch):
    now = [100.0]

    def read(url, relay, timeout):
        assert url.endswith("type=A")
        now[0] += 10
        return _PUBLIC

    monkeypatch.setattr(sh._RESOLVER_TUNNEL, "read", read)
    monkeypatch.setattr(proxy.time, "monotonic", lambda: now[0])
    with pytest.raises(ValueError, match="dns_timeout"):
        sh.resolve_public_ips("slow.example")
    assert not sh._DOH_CACHE


def test_resolver_capacity_wait_counts_against_deadline_and_releases_after_failure(monkeypatch):
    resolver = proxy.ResolverPool()
    idle = resolver._idle
    taken = [idle.get_nowait() for _ in range(4)]
    args = ("https://doh.example/resolve?type=A", ("127.0.0.1", 9002))
    with pytest.raises(TimeoutError):
        resolver.read(*args, 0.01)
    tunnel = taken.pop()
    idle.put_nowait(tunnel)
    read = Mock(side_effect=[ConnectionError, _PUBLIC])
    monkeypatch.setattr(tunnel, "read", read)
    clock = iter([0, 3, 4, 5, 9, 9])
    monkeypatch.setattr(proxy, "time", SimpleNamespace(monotonic=lambda: next(clock)))
    with pytest.raises(TimeoutError):
        resolver.read(*args, 2)
    read.assert_not_called()
    with pytest.raises(ConnectionError):
        resolver.read(*args, 2)
    read.assert_called_once_with(*args, 1)
    assert resolver.read(*args, 2) == _PUBLIC


def test_reuse_verified_resolver_until_proxy_changes_or_socket_closes(monkeypatch):
    factory, sessions = _mock_resolver(monkeypatch, iter([
        _PUBLIC, _EMPTY, _PUBLIC, _EMPTY, _PUBLIC, _EMPTY, ConnectionResetError(), _PUBLIC, _EMPTY,
    ]))
    for host in ("one.example", "two.example"):
        assert sh.resolve_public_ips(host) == ["1.1.1.1"]
    assert factory.call_count == 1 and factory.call_args.args == ("127.0.0.1", 9002)
    sessions[0].set_tunnel.assert_called_once_with("doh.example", 443)
    assert sessions[0].request.call_count == 4
    assert sessions[0].request.call_args.args == ("GET", "/resolve?name=two.example&type=AAAA")
    monkeypatch.setattr(urllib.request, "getproxies_registry", lambda: {"https": "http://127.0.0.1:9003"})
    assert sh.resolve_public_ips("three.example") == ["1.1.1.1"]
    assert sessions[0].close.called and factory.call_args.args == ("127.0.0.1", 9003)
    assert sh.resolve_public_ips("four.example") == ["1.1.1.1"]
    assert sessions[1].close.called and len(sessions) == 3
    assert factory.call_args.args == ("127.0.0.1", 9003)


@pytest.mark.parametrize("partial,reason", [
    (TimeoutError(), "dns_timeout"), (b'{"Status":2}', "dns_failed"),
    (b'{"TC":true}', "dns_failed"), pytest.param(b"x" * 65537, "dns_failed", id="oversized"),
    (b'{"Answer":[{"type":28,"data":"::1"}]}', "unsafe_target"),
])
def test_relay_partial_response_fails_closed(monkeypatch, partial, reason):
    factory, _ = _mock_resolver(monkeypatch, iter([_PUBLIC, partial]))
    with pytest.raises(ValueError, match=f"^{reason}$"):
        sh.resolve_public_ips("docs.example")
    assert not sh._DOH_CACHE and factory.call_count == 1


@pytest.mark.parametrize("body_seconds", [0.5, 1.1])
def test_slow_headers_leave_only_remaining_time_for_body(monkeypatch, body_seconds):
    now = [100.0]
    monkeypatch.setattr(proxy, "time", SimpleNamespace(monotonic=lambda: now[0]))
    conn, sock = Mock(), Mock()
    conn.sock = sock
    monkeypatch.setattr(proxy.http.client, "HTTPSConnection", lambda *a, **kw: conn)
    monkeypatch.setattr(proxy.ssl, "create_default_context", Mock())

    def headers():
        now[0] += 4
        conn.sock = None  # http.client detaches the socket on Connection: close.
        response = io.BytesIO(_PUBLIC)
        response.status, response.will_close, response.length = 200, True, 0

        def read(limit):
            now[0] += body_seconds
            return _PUBLIC

        response.read = read
        return response

    conn.getresponse.side_effect = headers
    args = ("https://doh.example/resolve?type=A", ("127.0.0.1", 9002), 5.0)
    if body_seconds > 1:
        with pytest.raises(TimeoutError):
            sh._RESOLVER_TUNNEL.read(*args)
    else:
        assert sh._RESOLVER_TUNNEL.read(*args) == _PUBLIC
    assert sock.settimeout.call_args.args == (1.0,)
    assert conn.close.called and not sh._RESOLVER_TUNNEL._lock.locked()


@pytest.mark.parametrize("route", ["rest", "raw", "graphql"])
def test_github_uses_system_proxy_with_live_no_proxy(monkeypatch, route):
    from src.web import github_history, github_reader

    monkeypatch.setenv("GITHUB_TOKEN", "synthetic")
    monkeypatch.setattr(urllib.request, "_opener", None)
    seen = []

    def stop_before_network(conn):
        seen.append((conn.host, conn.port, conn._tunnel_host))
        raise RuntimeError("offline")

    monkeypatch.setattr("http.client.HTTPSConnection.connect", stop_before_network)
    host = "raw.githubusercontent.com" if route == "raw" else "api.github.com"
    with pytest.raises(RuntimeError, match="offline"):
        if route == "graphql":
            github_history._request_graphql("query {}", {})
        else:
            github_reader._request_text(f"https://{host}/example")
    assert seen == [("127.0.0.1", 9002, host)]


@pytest.mark.parametrize(("env", "target"), [
    ({"NO_PROXY": "api.github.com"}, "api.github.com"),
    ({"HTTPS_PROXY": ""}, "api.github.com"),
    ({"HTTPS_PROXY": "http://127.0.0.1:9100"}, "127.0.0.1"),
])
def test_github_honors_explicit_route_without_fallback(monkeypatch, env, target):
    from src.web import github_reader

    for key, value in env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(urllib.request, "_opener", None)
    seen = []

    def offline(conn):
        seen.append((conn.host, conn.port))
        raise OSError("no connectivity")

    monkeypatch.setattr("http.client.HTTPSConnection.connect", offline)
    with pytest.raises(urllib.error.URLError):
        github_reader._request_json("https://api.github.com/example")
    assert seen == [(target, 9100 if target == "127.0.0.1" else 443)]


@pytest.mark.parametrize("url", [
    "http://api.github.com/repos/public/sample",
    "https://api.github.com:8443/repos/public/sample",
    "https://api.github.com@example.invalid/",
])
def test_github_refuses_other_origins_before_transport(monkeypatch, url):
    from src.web import github_reader

    monkeypatch.setattr("http.client.HTTPConnection.connect", lambda *_: pytest.fail("unexpected connection"))
    monkeypatch.setattr("http.client.HTTPSConnection.connect", lambda *_: pytest.fail("unexpected TLS"))
    with pytest.raises(ValueError, match="unsupported_github_host"):
        github_reader._request_text(url)
    redirect = github_reader._GitHubRedirect()
    original = urllib.request.Request("https://api.github.com/old")
    with pytest.raises(ValueError, match="unsupported_github_redirect"):
        redirect.redirect_request(original, None, 301, "moved", {}, url)
    assert redirect.redirect_request(
        original, None, 301, "moved", {}, "https://api.github.com/new",
    ).full_url == "https://api.github.com/new"
