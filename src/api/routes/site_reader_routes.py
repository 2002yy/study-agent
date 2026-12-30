"""Topic-based side reading, independent of agent/model calls."""
from typing import Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field

from src.api.errors import bad_gateway, forbidden, unavailable, upstream_timeout
from src.web.site_reader import read_site, search_site

from .side_browser import BrowserRequest, TopicRequest, authorize_browser

router = APIRouter(tags=["reading"])


class SiteSearch(TopicRequest):
    site: Literal["juejin", "github", "xiaohongshu", "youtube"]


class SiteRead(BrowserRequest):
    site: Literal["juejin", "github", "xiaohongshu"]
    key: str = Field(min_length=1, max_length=140, pattern=r"^[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)?$")


class SiteItem(BaseModel):
    key: str
    title: str
    author: str
    text: str


class SiteItems(BaseModel):
    items: list[SiteItem]


class SiteBody(BaseModel):
    key: str
    text: str


def _check(error: str, response: Response) -> None:
    if error == "browse:unverified_visibility":
        raise forbidden("无法确认仓库公开，已停止读取 README。")
    if error == "browse:invalid_keyword":
        raise forbidden("仅搜索公开仓库，请使用普通关键词。")
    if error in {"browse:human_action_required", "browse:login_required"}:
        raise forbidden("网站需要登录或验证，请用下方登录入口完成后重试。")
    if error == "browse:expired_selection":
        raise forbidden("条目未在最近的搜索结果中，请重新搜索。")
    if error == "browse:timeout":
        raise upstream_timeout("网站响应超时，请稍后重试。")
    if error == "browse:cli_unavailable":
        raise unavailable("请检查配对浏览器与插件。")
    if error:
        raise bad_gateway("未能读取可见内容，请重试或前往原站。")
    response.headers["Cache-Control"] = "no-store"


@router.post("/runtime/site-searches", response_model=SiteItems)
def search(request: SiteSearch, response: Response) -> SiteItems:
    authorize_browser(request)
    rows, error = search_site(request.site, request.topic)
    _check(error, response)
    return SiteItems(items=[SiteItem(**row) for row in rows])


@router.post("/runtime/site-reads", response_model=SiteBody)
def read(request: SiteRead, response: Response) -> SiteBody:
    authorize_browser(request)
    text, error = read_site(request.site, request.key)
    _check(error, response)
    return SiteBody(key=request.key, text=text)
