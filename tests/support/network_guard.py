"""Default-deny outbound network guard for hermetic unit tests.

Ordinary unit tests must not reach public providers even when production code
forgets to mock a boundary.  Loopback connections are allowed because local test
servers legitimately use ``127.0.0.1`` / ``localhost``.  External hosts, public
IP literals and DNS lookups for those hosts fail loudly before a socket is
created.  A single test may opt in explicitly with
``STUDY_AGENT_ALLOW_TEST_NETWORK=1`` when it truly needs external I/O.
"""
from __future__ import annotations

import ipaddress
import os
import socket
from typing import Any

ALLOW_EXTERNAL_ENV = "STUDY_AGENT_ALLOW_TEST_NETWORK"

_ORIGINAL_CONNECT = socket.socket.connect
_ORIGINAL_CONNECT_EX = socket.socket.connect_ex
_ORIGINAL_CREATE_CONNECTION = socket.create_connection
_ORIGINAL_GETADDRINFO = socket.getaddrinfo
_INSTALLED = False


class OutboundNetworkBlocked(RuntimeError):
    """Raised when a test attempts real non-loopback network access."""


def _external_network_allowed() -> bool:
    return os.getenv(ALLOW_EXTERNAL_ENV, "").strip().lower() in {
        "1", "true", "yes", "on",
    }


def is_loopback_host(host: object) -> bool:
    if isinstance(host, bytes):
        try:
            host = host.decode("ascii")
        except UnicodeDecodeError:
            return False
    if not isinstance(host, str):
        return False
    value = host.strip().strip("[]").split("%", 1)[0].casefold()
    if not value:
        return False
    if value == "localhost" or value.endswith(".localhost"):
        return True
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False
    if address.is_loopback:
        return True
    if (
        isinstance(address, ipaddress.IPv6Address)
        and address.ipv4_mapped is not None
        and address.ipv4_mapped.is_loopback
    ):
        return True
    return False


def _host_of(address: object) -> object | None:
    if isinstance(address, tuple) and address:
        return address[0]
    return None


def _check_host(host: object, action: str) -> None:
    if host is None or host in ("", b""):
        return
    if _external_network_allowed() or is_loopback_host(host):
        return
    port = ""
    if isinstance(host, tuple):  # pragma: no cover - defensive shape guard
        port = f":{host[1]}"
    raise OutboundNetworkBlocked(
        f"{action} blocked for non-loopback host {host!r}{port} in tests; "
        f"use mocks or set {ALLOW_EXTERNAL_ENV}=1 only for an explicit network test"
    )


def _checked_connect(self: socket.socket, address: Any) -> Any:
    host = _host_of(address)
    if host is None:
        return _ORIGINAL_CONNECT(self, address)
    port = address[1] if isinstance(address, tuple) and len(address) > 1 else ""
    _check_host(host, f"socket connect {port}")
    return _ORIGINAL_CONNECT(self, address)


def _checked_connect_ex(self: socket.socket, address: Any) -> Any:
    host = _host_of(address)
    if host is None:
        return _ORIGINAL_CONNECT_EX(self, address)
    port = address[1] if isinstance(address, tuple) and len(address) > 1 else ""
    _check_host(host, f"socket connect_ex {port}")
    return _ORIGINAL_CONNECT_EX(self, address)


def _checked_create_connection(address: Any, *args: Any, **kwargs: Any) -> Any:
    host = _host_of(address)
    port = address[1] if isinstance(address, tuple) and len(address) > 1 else ""
    _check_host(host, f"socket create_connection {port}")
    return _ORIGINAL_CREATE_CONNECTION(address, *args, **kwargs)


def _checked_getaddrinfo(host: Any, port: Any, *args: Any, **kwargs: Any) -> Any:
    _check_host(host, f"DNS lookup {port}")
    return _ORIGINAL_GETADDRINFO(host, port, *args, **kwargs)


def install_network_guard() -> None:
    """Install the process-wide guard once; safe to call repeatedly."""

    global _INSTALLED
    if _INSTALLED:
        return
    socket.socket.connect = _checked_connect  # type: ignore[method-assign]
    socket.socket.connect_ex = _checked_connect_ex  # type: ignore[method-assign]
    socket.create_connection = _checked_create_connection
    socket.getaddrinfo = _checked_getaddrinfo
    _INSTALLED = True
