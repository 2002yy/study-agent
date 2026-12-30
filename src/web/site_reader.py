"""Paired, explicit site browsing. Return public identifiers and visible text only."""
from __future__ import annotations

from collections import OrderedDict
import os
import re
from threading import Lock
from time import monotonic
from urllib.parse import urlencode

from src.web.browse_search import _execute
from src.web.tool_gateway import browser_site_seconds

# The only navigation paths accepted by the reader. Never forward tracking
# parameters or signed links to the app, the draft or the source list.
_SITES = {
    "juejin": ("https://juejin.cn/search", "query", "https://juejin.cn/post/",
               r"[1-9][0-9]{5,22}", "a.title[href*='/post/']", "#article-root, .article-content"),
    "github": ("https://github.com/search", "q", "https://github.com/",
               r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}",
               "[data-testid='results-list'] h3 a", "article.markdown-body, #readme article"),
    "xiaohongshu": ("https://www.xiaohongshu.com/search_result", "keyword", "https://www.xiaohongshu.com/explore/",
                    r"[0-9a-f]{24}", "section.note-item, .login-container", "#detail-desc, .note-content .desc"),
    "youtube": ("https://www.youtube.com/results", "search_query", "https://www.youtube.com/watch?v=",
                r"[A-Za-z0-9_-]{11}", "ytd-video-renderer a#video-title", ""),
}
_issued: OrderedDict[tuple[str, str], float] = OrderedDict()
_lock = Lock()

_SCRIPT = r"""
await page.goto(SEARCH_URL, {waitUntil:"domcontentloaded",timeout:NAV_TIMEOUT_MS});
try { await page.waitForSelector(WAIT_FOR_SELECTOR,{timeout:Math.min(14000,TIMEOUT_MS/2)}); } catch {}
return await page.evaluate(({target,site,detail})=>{
  const expected = new URL(target);
  const visible = el => el && el.getClientRects().length && getComputedStyle(el).visibility==="visible";
  const txt = (el,sel) => {
    const node = sel ? el?.querySelector(sel) : el;
    return visible(node) ? node.innerText.trim() : "";
  };
  const here = new URL(location.href);
  if (here.origin!==expected.origin || /^\/(login|signin|passport|sorry|account|sessions)(\/|$)/.test(here.pathname) ||
      [...document.querySelectorAll("input[type=password],.login-container,.login-modal,#captcha-form,iframe[src*=captcha],ytd-consent-bump-v2-lightbox")].some(visible))
    return {blocked:true};
  if (here.pathname!==expected.pathname ||
      [...expected.searchParams].some(([key,value])=>here.searchParams.get(key)!==value)) return {unexpected:true};
  if (detail) {
    if (site==="github" && !/^(public(?: archive)?|公开|公共)$/i.test(
        txt(document,"#repo-title-component [class*='prc-Label'], #repository-container-header .Label")))
      return {unverified:true};
    return {body:txt(document,WAIT_FOR_SELECTOR).slice(0,24001)};
  }
  const items=[];
  for (const node of document.querySelectorAll(WAIT_FOR_SELECTOR)) {
    if (!visible(node)) continue;
    const a = site==="xiaohongshu" ? node.querySelector('a[href*="/search_result/"],a[href*="/explore/"]') : node;
    if (!a || a.origin!==expected.origin) continue;
    let key="", title="", author="", text="";
    if (site==="juejin") {
      const card=a.closest(".item, .entry, .entry-link");
      key=/^\/post\/(\d+)\/?$/.exec(a.pathname)?.[1];
      title=txt(a);author=txt(card,".user-message");text=txt(card,".abstract");
    } else if (site==="github") {
      const card=a.closest("[data-testid='results-list'] > div");
      key=a.pathname.slice(1); title=key;
      text=txt(card,"[class*='search-match'], p") || txt(card).split("\n").slice(1,3).join(" ");
    } else if (site==="youtube") {
      if (a.pathname!=="/watch") continue;
      const card=a.closest("ytd-video-renderer");
      key=new URL(a.href).searchParams.get("v");
      title=txt(a); author=txt(card,"ytd-channel-name");text=txt(card,".metadata-snippet-text, #metadata-line");
    } else {
      key=/^\/(?:search_result|explore)\/([a-f0-9]{24})$/.exec(a.pathname)?.[1];
      title=txt(node,".title");author=txt(node,".author .name");text=txt(node,".desc");
    }
    if(key && title) items.push({key,title:title.slice(0,300),author:author.slice(0,100),text:text.slice(0,600)});
    if(items.length>=40) break;
  }
  return {items};
},{target:SEARCH_URL,site:SITE_NAME,detail:IS_DETAIL});
"""


def _fetch(site: str, url: str, detail: bool) -> tuple[dict, str]:
    script = _SCRIPT.replace("SITE_NAME", f'"{site}"').replace("IS_DETAIL", "true" if detail else "false")
    timeout = browser_site_seconds()
    if site == "youtube" and not (os.getenv("WEB_SITE_POOL_SITE_SECONDS") or os.getenv("WEB_BROWSE_SEARCH_TIMEOUT_SECONDS")):
        timeout = 45.0
    response, error = _execute(script, url, timeout, wait_for=_SITES[site][5 if detail else 4])
    result = (response or {}).get("value")
    if error or not isinstance(result, dict):
        return {}, error or "browse:invalid_response"
    if result.get("blocked"):
        return {}, "browse:human_action_required"
    if result.get("unverified"):
        return {}, "browse:unverified_visibility"
    if result.get("unexpected"):
        return {}, "browse:unexpected_page"
    return result, ""


def search_site(site: str, topic: str) -> tuple[list[dict[str, str]], str]:
    path, param, _, pattern, _, _ = _SITES[site]
    params = {param: topic}
    if site == "github":
        if re.search(r'["():]|(?:^|\s)(?:OR|NOT)(?:$|\s)', topic):
            return [], "browse:invalid_keyword"
        params.update(q=topic + " is:public", type="repositories")
    result, error = _fetch(site, path + "?" + urlencode(params).replace("_", "%5F"), False)
    if error or not isinstance(result.get("items"), list):
        return [], error or "browse:invalid_response"
    items: dict[str, dict[str, str]] = {}
    for row in result["items"]:
        if not isinstance(row, dict):
            continue
        key = row.get("key")
        if not isinstance(key, str) or not re.fullmatch(pattern, key) or key.split("/")[-1] in {".", ".."}:
            continue
        if not isinstance(row.get("title"), str) or not row["title"].strip():
            continue
        items.setdefault(key, {"key": key, **{
            field: row[field].strip()[:limit] if isinstance(row.get(field), str) else ""
            for field, limit in (("title", 300), ("text", 600), ("author", 100))
        }})
    # Authorize only previously selected identifiers, without storing queries or page text.
    if site != "youtube":
        with _lock:
            for key in items:
                _issued[site, key] = monotonic() + 1800
                _issued.move_to_end((site, key))
            while len(_issued) > 2048:
                _issued.popitem(last=False)
    return list(items.values()), ""


def read_site(site: str, key: str) -> tuple[str, str]:
    with _lock:
        if _issued.get((site, key), 0) <= monotonic():
            return "", "browse:expired_selection"
    result, error = _fetch(site, _SITES[site][2] + key, True)
    body = result.get("body")
    if error or not isinstance(body, str) or not body.strip():
        return "", error or "browse:empty_body"
    return body.strip()[:24000], ""
