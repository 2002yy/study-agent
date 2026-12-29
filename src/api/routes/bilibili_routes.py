"""Explicit, non-model Bilibili searches through the existing paired browser."""

from __future__ import annotations

import re
from threading import Lock
from time import monotonic
from urllib.parse import urlencode
from uuid import UUID

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator

from src.api.errors import bad_gateway, conflict, forbidden, unavailable, upstream_timeout
from src.application.helpers import load_frontend_settings
from src.web.browse_search import search_browse_at
from src.web.tool_gateway import browser_search_configuration, browser_site_seconds

router = APIRouter(tags=["reading"])
_VIDEO = re.compile(r"https://www\.bilibili\.com/video/(BV[A-Za-z0-9]{10})/?(?:[?#].*)?")
_SELECTOR = ".bili-video-card__info--right a"
_recent: dict[UUID, float] = {}
_lock = Lock()


class BilibiliSearch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID
    topic: str = Field(min_length=1, max_length=100)
    page: int = Field(default=1, ge=1, le=1000, strict=True)
    confirmed: StrictBool = False

    @field_validator("topic")
    @classmethod
    def validate_topic(cls, value: str) -> str:
        if not value.strip() or not value.isprintable() or "://" in value:
            raise ValueError("Expected a short, single-line search topic")
        return value.strip()


class VideoChoice(BaseModel):
    bvid: str
    title: str


class BilibiliResults(BaseModel):
    items: list[VideoChoice]


def _claim(request_id: UUID) -> None:
    # Reject duplicate submits in this single-user service without storing topics.
    with _lock:
        now = monotonic()
        for key in list(_recent):
            if _recent[key] <= now:
                del _recent[key]
        if request_id in _recent:
            raise conflict("这次搜索已经提交。")
        if len(_recent) >= 256:
            raise unavailable("浏览器搜索繁忙，请稍后再试。")
        _recent[request_id] = now + 120


@router.post("/runtime/bilibili-searches", response_model=BilibiliResults)
def bilibili_search(request: BilibiliSearch, response: Response) -> BilibiliResults:
    """One explicit page per POST. Replays within two minutes return 409."""
    policy = load_frontend_settings().get("web_policy")
    if policy not in {"ask", "auto"}:
        raise forbidden("联网已关闭，请先在设置中允许联网。")
    if policy == "ask" and not request.confirmed:
        raise forbidden("请先确认本次联网。")
    if browser_search_configuration() not in {"research", "browser_first", "deepseek_first", "browse_sites"}:
        raise unavailable("配对浏览器不可用，请检查浏览器插件和检索设置。")
    _claim(request.request_id)
    query = {"keyword": request.topic}
    if request.page > 1:
        query["page"] = str(request.page)
    rows, error, _ = search_browse_at(
        "https://search.bilibili.com/video?" + urlencode(query),
        limit=40, timeout=browser_site_seconds(), selector=_SELECTOR, wait_for=_SELECTOR,
        pattern=_VIDEO.pattern, require_search_page=True,
    )
    if error in {"browse:human_action_required", "browse:login_required"}:
        raise forbidden("B 站要求登录或验证，请在配对浏览器中完成后重试。")
    if error == "browse:timeout":
        raise upstream_timeout("B 站搜索超时，请稍后重试。")
    if error and error not in {"browse:no_results", "browse:no_valid_results"}:
        raise bad_gateway("未能读取 B 站搜索页，请检查浏览器连接。")
    items: dict[str, VideoChoice] = {}
    for row in rows:
        match = _VIDEO.fullmatch(row["url"])
        title = " ".join(row["title"].split())
        if match and title:
            bvid = match[1]
            items.setdefault(bvid, VideoChoice(bvid=bvid, title=title[:200]))
    response.headers["Cache-Control"] = "no-store"
    return BilibiliResults(items=list(items.values()))
