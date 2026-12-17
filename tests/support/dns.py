"""Deterministic public DNS answers for offline reader tests."""
from __future__ import annotations

from collections.abc import Mapping

from src.web import safe_http

DEFAULT_PUBLIC_ANSWERS: dict[str, str] = {
    "example.com": "93.184.216.34",
    "example.org": "93.184.216.34",
    "www.mdpi.com": "93.184.216.34",
}


def install_public_dns(
    monkeypatch, answers: Mapping[str, str] | None = None
) -> None:
    """Mock the public resolver so URL safety checks need no real DNS."""

    mapping = {
        str(host).strip().casefold().rstrip("."): str(ip)
        for host, ip in (answers or DEFAULT_PUBLIC_ANSWERS).items()
    }

    def resolve_public_ips(
        host: str, *, deadline: float | None = None
    ) -> list[str]:
        del deadline
        address = mapping.get(str(host or "").strip().casefold().rstrip("."))
        if not address:
            raise ValueError("dns_failed")
        return [address]

    monkeypatch.setattr(safe_http, "resolve_public_ips", resolve_public_ips)
