"""Explicit, non-model Bilibili searches through the existing paired browser."""

from __future__ import annotations

import re
from urllib.parse import urlencode

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field

from src.api.errors import bad_gateway, forbidden, upstream_timeout
from src.web.browse_search import search_browse_at
from src.web.tool_gateway import browser_site_seconds

from .side_browser import TopicRequest, authorize_browser

router = APIRouter(tags=["reading"])
_VIDEO = re.compile(r"https://www\.bilibili\.com/video/(BV[A-Za-z0-9]{10})/?(?:[?#].*)?")
_SELECTOR = ".bili-video-card__info--right a"


class BilibiliSearch(TopicRequest):
    page: int = Field(default=1, ge=1, le=1000, strict=True)


class VideoChoice(BaseModel):
    bvid: str
    title: str


class BilibiliResults(BaseModel):
    items: list[VideoChoice]


@router.post("/runtime/bilibili-searches", response_model=BilibiliResults)
def bilibili_search(request: BilibiliSearch, response: Response) -> BilibiliResults:
    """One explicit page per POST. Replays within two minutes return 409."""
    authorize_browser(request)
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
