"""Open a fixed first-party login in a new paired tab and yield it to the user."""

import json
import shutil
import subprocess
from threading import Lock
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

from src.web.browse_search import _run_mcp

_SITES = {
    "zhihu": ("知乎", "https://www.zhihu.com/signin", {"www.zhihu.com"}),
    "bilibili": ("B 站", "https://passport.bilibili.com/login", {"passport.bilibili.com", "www.bilibili.com"}),
    "juejin": ("掘金", "https://juejin.cn/", {"juejin.cn"}),
    "github": ("GitHub", "https://github.com/login", {"github.com"}),
    "xiaohongshu": ("小红书", "https://www.xiaohongshu.com/", {"www.xiaohongshu.com"}),
    "youtube": ("YouTube", "https://www.youtube.com/", {"www.youtube.com", "accounts.google.com"}),
}
_LOGIN = Lock()


def _call(tool: str, timeout: int, **args: object) -> dict[str, Any]:
    executable = shutil.which("browse")
    if not executable:
        return {}
    messages = (
        {"id": 1, "method": "initialize", "params": {
            "protocolVersion": "2024-11-05", "capabilities": {},
            "clientInfo": {"name": "study-agent", "version": "1"},
        }},
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/call", "params": {"name": tool, "arguments": args}},
    )
    try:
        raw = _run_mcp(
            [executable, "mcp"], timeout=timeout,
            input="".join(json.dumps({"jsonrpc": "2.0", **msg}) + "\n" for msg in messages),
        )
        result = json.loads(raw)["result"]
        if result.get("isError"):
            return {}
        value = json.loads(result["content"][0]["text"])
        return value if isinstance(value, dict) else {}
    except (ValueError, KeyError, IndexError, AttributeError, TypeError, OSError, subprocess.TimeoutExpired):
        return {}


def site_login(site: str) -> str:
    if not _LOGIN.acquire(blocking=False):
        return "busy"
    tab = "study-login-" + uuid4().hex
    try:
        name, url, hosts = _SITES[site]
        opened = _call("tabs", 40, action="new", url=url, id=tab, allowedOrigins=["https://" + h for h in sorted(hosts)])
        if opened.get("id") != tab or opened.get("lent") is not False:
            return "unavailable"
        try:
            landed = urlsplit(str(opened.get("url", "")))
            safe = landed.scheme == "https" and landed.netloc in hosts
        except ValueError:
            safe = False
        if not safe:
            _call("tabs", 10, action="close", tab=tab)
            return "unavailable"
        # No snapshots, form access, script execution or post-login inspection.
        reply = _call("handoff", 315, tab=tab, timeoutSeconds=300,
                      message=f"请在{name}官网自行登录或验证。完成后点击 Continue，登录页会关闭。")
        outcome = reply.get("outcome")
        if outcome == "continued":
            _call("tabs", 10, action="close", tab=tab)
            return "continued"
        if outcome in ("cancelled", "closed", "timeout"):
            return str(outcome)
        return "unavailable"
    finally:
        _LOGIN.release()
