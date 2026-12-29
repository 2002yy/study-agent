"""Explicit, non-persistent Zhihu searches and answer reads."""

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field

from src.api.errors import bad_gateway, forbidden, unavailable, upstream_timeout
from src.web.zhihu_reader import read_answer, search_answers

from .side_browser import BrowserRequest, TopicRequest, authorize_browser

router = APIRouter(tags=["reading"])


class AnswerRequest(BrowserRequest):
    question_id: str = Field(pattern=r"^[1-9][0-9]{0,19}$")
    answer_id: str = Field(pattern=r"^[1-9][0-9]{0,19}$")


class Answer(BaseModel):
    question_id: str
    answer_id: str
    title: str
    author: str
    votes: str
    text: str


class AnswerList(BaseModel):
    items: list[Answer]


def _results(result: tuple[list[dict[str, str]], str], response: Response) -> list[Answer]:
    rows, error = result
    if error in {"browse:human_action_required", "browse:login_required"}:
        raise forbidden("知乎需要登录或验证，请在配对浏览器完成后重试。")
    if error == "browse:timeout":
        raise upstream_timeout("知乎加载超时，请稍后重试。")
    if error == "browse:cli_unavailable":
        raise unavailable("配对浏览器不可用，请检查浏览器插件。")
    if error:
        raise bad_gateway("未能确认知乎页面，请检查浏览器连接或查看原文。")
    response.headers["Cache-Control"] = "no-store"
    return [Answer(**row) for row in rows]


@router.post("/runtime/zhihu-searches", response_model=AnswerList)
def search(request: TopicRequest, response: Response) -> AnswerList:
    authorize_browser(request)
    return AnswerList(items=_results(search_answers(request.topic), response))


@router.post("/runtime/zhihu-answer-reads", response_model=Answer)
def read(request: AnswerRequest, response: Response) -> Answer:
    authorize_browser(request)
    answers = _results(read_answer(request.question_id, request.answer_id), response)
    if not answers:
        raise bad_gateway("没有读到这条回答的正文，请在知乎查看原文。")
    return answers[0]
