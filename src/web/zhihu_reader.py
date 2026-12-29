"""Read visible Zhihu text through the paired browser, with no arbitrary navigation."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlencode

from src.web.browse_search import _execute
from src.web.tool_gateway import browser_site_seconds

_ORIGIN = "https://www.zhihu.com"
_ANSWER = re.compile(r"https://www\.zhihu\.com/question/([1-9][0-9]{0,19})/answer/([1-9][0-9]{0,19})")
_SCRIPT = r"""
await page.goto(SEARCH_URL, {waitUntil:'domcontentloaded', timeout:NAV_TIMEOUT_MS});
try { await page.waitForSelector(WAIT_FOR_SELECTOR, {timeout:WAIT_FOR_MS}); } catch {}
return await page.evaluate((target) => {
  const expected = new URL(target);
  const visible = el => el && el.getClientRects().length && getComputedStyle(el).visibility === "visible";
  const text = el => visible(el) ? el.innerText.trim() : "";
  if (location.origin !== expected.origin) return {error:"unexpected_page"};
  if (/^\/(signin|account|unhuman|captcha)(\/|$)/.test(location.pathname) ||
      [...document.querySelectorAll('.SignFlow,.SignContainer,iframe[src*="captcha"],#captcha-form,input[type=password]')].some(visible))
    return {error:"human_action_required"};
  if (location.pathname !== expected.pathname ||
      (expected.pathname === "/search" && new URL(location.href).searchParams.get("q") !== expected.searchParams.get("q")))
    return {error:"unexpected_page"};
  const item = (card,url,title,limit) => ({
    url, title:title.slice(0,300),
    author:text(card.querySelector(".AuthorInfo-name")).slice(0,100),
    votes:text(card.querySelector(".VoteButton:not(.VoteButton--down)")).slice(0,40),
    text:text(card.querySelector(".RichContent-inner .RichText")).slice(0,limit)
  });
  if (expected.pathname === "/search") {
    const items = [];
    for (const card of document.querySelectorAll(".SearchResult-Card .AnswerItem")) {
      const a = card.querySelector('.ContentItem-title a[href*="/answer/"]');
      if (!visible(a) || a.origin !== expected.origin || !/^\/question\/\d+\/answer\/\d+\/?$/.test(a.pathname)) continue;
      items.push(item(card,a.origin+a.pathname.replace(/\/$/,""),text(a),600));
      if (items.length >= 30) break;
    }
    return {items};
  }
  // Answer pages include other authors' answers. Require an exact permalink on this card.
  const card = [...document.querySelectorAll(".AnswerItem")].find(c =>
    visible(c) && [...c.querySelectorAll('meta[itemprop="url"]')].some(m => m.content === target));
  if (!card) return {error:"unexpected_page"};
  return {items:[item(card,target,text(document.querySelector(".QuestionHeader-title")),24000)]};
},SEARCH_URL);
"""


def _clean(value: object) -> str:
    return value.replace("\u200b", "").strip() if isinstance(value, str) else ""


def _fetch(url: str, *, search: bool) -> tuple[list[dict[str, str]], str]:
    reply, error = _execute(
        _SCRIPT, url, browser_site_seconds(),
        wait_for=".SearchResult-Card .ContentItem-title a[href*='/answer/']" if search
        else ".AnswerItem .RichContent-inner .RichText",
    )
    value: Any = reply.get("value") if reply else None
    if error or not isinstance(value, dict):
        return [], error or "browse:invalid_response"
    if value.get("error"):
        return [], "browse:human_action_required" if value["error"] == "human_action_required" else "browse:unexpected_page"
    if not isinstance(value.get("items"), list):
        return [], "browse:invalid_response"
    items: dict[str, dict[str, str]] = {}
    for row in value["items"]:
        if not isinstance(row, dict):
            continue
        link = _clean(row.get("url"))
        match = _ANSWER.fullmatch(link)
        title, text = _clean(row.get("title")), _clean(row.get("text"))
        if not match or not title or not text or (not search and link != url):
            continue
        votes = re.fullmatch(r"(?:已)?赞同\s*(\d+(?:\.\d+)?[万亿]?\+?)", _clean(row.get("votes")))
        items.setdefault(link, {
            "question_id": match[1], "answer_id": match[2], "title": title[:300],
            "author": _clean(row.get("author"))[:100], "votes": votes[1] if votes else "",
            "text": text[:600 if search else 24000],
        })
    return list(items.values()), ""


def search_answers(topic: str) -> tuple[list[dict[str, str]], str]:
    # Escape underscores as well so a literal browser script placeholder stays data.
    query = urlencode({"type": "content", "q": topic}).replace("_", "%5F")
    return _fetch(f"{_ORIGIN}/search?{query}", search=True)


def read_answer(question_id: str, answer_id: str) -> tuple[list[dict[str, str]], str]:
    url = f"{_ORIGIN}/question/{question_id}/answer/{answer_id}"
    if not _ANSWER.fullmatch(url):
        return [], "browse:invalid_request"
    return _fetch(url, search=False)
