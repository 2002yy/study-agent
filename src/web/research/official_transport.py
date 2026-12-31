"""Keep Windows system proxies when NO_PROXY is the only environment setting.

CPython's Windows getproxies() returns environment settings *or* registry
settings. A NO_PROXY-only environment therefore hides the actual system proxy.
Do not mutate process environment or override explicit proxy/bypass choices.
"""
from __future__ import annotations

import sys
import urllib.request

from src.web.system_proxy import windows_settings

_WINDOWS = sys.platform == "win32"


def official_proxy_settings(host: str = "") -> dict[str, str]:
    return windows_settings(host) if _WINDOWS else urllib.request.getproxies()
