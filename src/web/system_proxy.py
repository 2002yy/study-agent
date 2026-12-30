"""Windows proxy selection for trusted endpoints and pinned HTTPS reads."""
from __future__ import annotations

import http.client
import ipaddress
import os
import queue
import ssl
import sys
import threading
import time
import urllib.request
from urllib.parse import urlsplit

_WINDOWS = sys.platform == "win32"
_GLOBAL_KEYS = {"http_proxy", "https_proxy", "all_proxy"}


def explicit_proxy() -> bool:
    # An explicitly empty global proxy disables registry fallback. Site-specific
    # keys such as WEB_DUCKDUCKGO_PROXY are not global transport settings.
    return any(key.casefold() in _GLOBAL_KEYS for key in os.environ)


def windows_settings(host: str = "") -> dict[str, str]:
    if explicit_proxy():
        return urllib.request.getproxies_environment()
    configured = urllib.request.getproxies()
    if any(configured.get(key) for key in ("http", "https", "all")):
        return configured
    # urllib chooses environment OR registry. NO_PROXY alone (or a private
    # application key ending in _PROXY) can therefore hide the Windows proxy.
    registry = getattr(urllib.request, "getproxies_registry", None)
    if not callable(registry):
        return configured
    try:
        system = registry()
    except OSError:
        return configured
    if not isinstance(system, dict):
        return configured
    if host and _system_bypass(host):
        return {}
    return {**system, **{k: v for k, v in configured.items() if k == "no"}}


def _system_bypass(host: str) -> bool:
    bypass = getattr(urllib.request, "proxy_bypass_registry", None)
    return bool(bypass and bypass(host))


def local_https_proxy(host: str) -> tuple[str, int] | None:
    """Only use a local Windows HTTP relay with an explicit port for CONNECT.

    Other configurations keep the existing pinned transport. Never copy proxy
    credentials into an article request or pass a target name to the relay.
    """
    if not _WINDOWS or not os.getenv("SAFE_HTTP_DOH_URL", "").strip() or explicit_proxy():
        return None
    settings = windows_settings(host)
    proxy = settings.get("https")
    if not proxy or urllib.request.proxy_bypass(host) or _system_bypass(host):
        return None
    try:
        parts = urlsplit(proxy)
        if (parts.scheme != "http" or not parts.hostname or not parts.port
                or parts.username is not None or parts.password is not None
                or parts.path not in ("", "/") or parts.query or parts.fragment
                or not ipaddress.ip_address(parts.hostname).is_loopback):
            return None
        return parts.hostname, parts.port
    except ValueError:
        return None


class ResolverTunnel:
    """One short-lived TLS session for the operator's DoH endpoint only."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._conn: http.client.HTTPSConnection | None = None
        self._key: tuple[str, tuple[str, int]] | None = None
        self._expires = 0.0

    def _drop(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def read(self, url: str, proxy: tuple[str, int], timeout: float) -> bytes:
        endpoint = urlsplit(url)
        if endpoint.scheme != "https" or not endpoint.hostname or endpoint.username is not None:
            raise ValueError("dns_failed")
        until = time.monotonic() + timeout

        def remaining() -> float:
            left = until - time.monotonic()
            if left <= 0:
                raise TimeoutError
            return left

        if not self._lock.acquire(timeout=timeout):
            raise TimeoutError
        try:
            key = (endpoint.netloc, proxy)
            if self._key != key or time.monotonic() >= self._expires:
                self._drop()
            # A relay may have discarded an idle socket. Reconnect once on
            # stale reuse only, through the same relay and inside this budget.
            reused = self._conn is not None
            for attempt in range(2):
                if self._conn is None:
                    self._conn = http.client.HTTPSConnection(*proxy, timeout=remaining(),
                                                             context=ssl.create_default_context())
                    self._conn.set_tunnel(endpoint.hostname, endpoint.port or 443)
                    self._key = key
                conn = self._conn
                try:
                    if conn.sock is None:
                        conn.timeout = remaining()
                        conn.connect()
                    assert conn.sock is not None
                    conn.sock.settimeout(remaining())
                    conn.request("GET", (endpoint.path or "/") + "?" + endpoint.query,
                                 headers={"Host": endpoint.netloc, "Accept": "application/dns-json"})
                    # getresponse detaches conn.sock for Connection: close,
                    # while the response file still owns the underlying socket.
                    sock = conn.sock
                    sock.settimeout(remaining())
                    with conn.getresponse() as response:
                        if response.status != 200:
                            raise ValueError("dns_failed")
                        sock.settimeout(remaining())
                        body = response.read(65537)
                        remaining()  # Discard a late body even if the read succeeded.
                        if len(body) > 65536 or response.length:
                            raise ValueError("dns_failed")
                        if response.will_close:
                            self._drop()
                    self._expires = time.monotonic() + 20
                    return body
                except (ConnectionError, ssl.SSLEOFError):
                    if not reused or attempt:
                        raise
                    self._drop()
            raise ValueError("dns_failed")
        except Exception:
            self._drop()
            raise
        finally:
            self._lock.release()


class ResolverPool:
    """Bound simultaneous DoH reads without queuing every host behind one TLS socket."""

    def __init__(self) -> None:
        # Match a four-page research batch. Connections are opened on demand;
        # LIFO reuses the warm tunnel for serial lookups.
        self._idle: queue.LifoQueue[ResolverTunnel] = queue.LifoQueue(maxsize=4)
        for _ in range(self._idle.maxsize):
            self._idle.put_nowait(ResolverTunnel())

    def read(self, url: str, proxy: tuple[str, int], timeout: float) -> bytes:
        if timeout <= 0:
            raise TimeoutError
        until = time.monotonic() + timeout
        try:
            tunnel = self._idle.get(timeout=timeout)
        except queue.Empty as exc:
            raise TimeoutError from exc
        try:
            remaining = until - time.monotonic()
            if remaining <= 0:
                raise TimeoutError
            return tunnel.read(url, proxy, remaining)
        finally:
            self._idle.task_done()
            self._idle.put_nowait(tunnel)
