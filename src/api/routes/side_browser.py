"""Common consent and replay guard for paired side-pane requests."""

from __future__ import annotations

from threading import Lock
from time import monotonic
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator

from src.api.errors import conflict, forbidden, unavailable, upstream_timeout
from src.application.helpers import load_frontend_settings
from src.web.site_login import site_login
from src.web.tool_gateway import browser_search_configuration

_recent: dict[UUID, float] = {}
_lock = Lock()


class BrowserRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID
    confirmed: StrictBool = False


class TopicRequest(BrowserRequest):
    topic: str = Field(min_length=1, max_length=100)

    @field_validator("topic")
    @classmethod
    def validate_topic(cls, value: str) -> str:
        if not value.strip() or not value.isprintable() or "://" in value:
            raise ValueError("Expected a short, single-line search topic")
        return value.strip()


def _claim(request_id: UUID, lifetime: int) -> None:
    # Reject duplicate submits in this single-user service without storing topics.
    with _lock:
        now = monotonic()
        for key in list(_recent):
            if _recent[key] <= now:
                del _recent[key]
        if request_id in _recent:
            raise conflict("这次请求已经提交。")
        if len(_recent) >= 256:
            raise unavailable("浏览器搜索繁忙，请稍后再试。")
        _recent[request_id] = now + lifetime


def authorize_browser(request: BrowserRequest, *, lifetime: int = 120) -> None:
    policy = load_frontend_settings().get("web_policy")
    if policy not in {"ask", "auto"}:
        raise forbidden("联网已关闭，请先在设置中允许联网。")
    if policy == "ask" and not request.confirmed:
        raise forbidden("请先确认本次联网。")
    if browser_search_configuration() not in {"research", "browser_first", "deepseek_first", "browse_sites"}:
        raise unavailable("配对浏览器不可用，请检查浏览器插件和检索设置。")
    _claim(request.request_id, lifetime)


router = APIRouter(tags=["reading"])


class LoginRequest(BrowserRequest):
    site: Literal["zhihu", "bilibili", "juejin", "github", "xiaohongshu", "youtube"]


class LoginResult(BaseModel):
    outcome: Literal["continued", "closed", "cancelled"]


@router.post("/runtime/site-logins", response_model=LoginResult)
def login(request: LoginRequest, response: Response) -> LoginResult:
    if not request.confirmed:
        raise forbidden("请点击登录按钮，确认打开网站。")
    authorize_browser(request, lifetime=420)
    outcome = site_login(request.site)
    if outcome == "busy":
        raise conflict("请先完成配对浏览器中正在进行的登录。")
    if outcome == "timeout":
        raise upstream_timeout("登录等待已结束。请检查浏览器中的登录页。")
    if outcome not in ("continued", "closed", "cancelled"):
        raise unavailable("未能打开登录页，请检查配对浏览器和插件。")
    response.headers["Cache-Control"] = "no-store"
    return LoginResult.model_validate({"outcome": outcome})
