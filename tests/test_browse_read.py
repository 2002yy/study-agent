from __future__ import annotations

from types import SimpleNamespace

from src.web import browse_read, tool_gateway
from src.web.browse_read import read_browse
from src.web.tool_gateway import GeneralWebGateway


def test_obvious_repeated_lines_are_collapsed():
    text = "标题\n\n首页\n首页\n正文一\n正文一\n\n\n正文二"
    assert browse_read._tidy(text) == "标题\n\n首页\n正文一\n\n正文二"
    assert browse_read._tidy("a    b") == "a b"


def test_a_private_url_is_never_opened(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("browse must not open a private URL")

    monkeypatch.setattr(browse_read, "_execute", refuse)
    result = read_browse("http://127.0.0.1:8080/admin")
    assert result["ok"] is False
    assert result["error_code"] == "browse_unsafe_url"


def test_a_read_reports_the_final_url_and_size(monkeypatch):
    def run(script, url, timeout, **kwargs):
        assert "https://example.com/story" in script
        return ({"value": {
            "url": "https://example.com/story?from=app",
            "title": "Story",
            "login": False,
            "text": "正文" * 200,
        }}, "")

    monkeypatch.setattr(browse_read, "_execute", run)
    result = read_browse("https://example.com/story", max_chars=1200, timeout=5)
    assert result["ok"] is True
    assert result["url"] == "https://example.com/story?from=app"
    assert result["method"] == "browse"
    assert result["chars"] == len(result["content"]) == 400


def test_a_missing_final_url_is_a_failure_not_the_requested_url(monkeypatch):
    monkeypatch.setattr(browse_read, "_execute", lambda *args, **kwargs: ({
        "value": {"url": "", "title": "T", "login": False, "text": "正文" * 100},
    }, ""))
    result = read_browse("https://example.com/story")
    assert result["ok"] is False
    assert result["error_code"] == "browse_invalid_final_url"
    assert "content" not in result


def test_zhihu_uses_public_heading_only_even_if_relay_supplies_account_title(monkeypatch):
    import json

    value = {
        "url": "https://www.zhihu.com/question/123",
        "title": "(7 封私信 / 3 条消息) 投稿标题 - 知乎",
        "text": "公开正文" * 50,
    }
    monkeypatch.setattr(browse_read, "_execute", lambda *a, **kw: ({"value": value}, ""))
    for host in ("www.zhihu.com", "zhihu.com", "zhuanlan.zhihu.com"):
        value["url"] = f"https://{host}/question/123"
        for heading in ("", "公开标题"):
            value["publicHeading"] = heading
            result = read_browse(value["url"])
            assert result["ok"] and result["content"] == value["text"]
            assert result["title"] == heading
            assert "私信" not in json.dumps(result, ensure_ascii=False)
    value.pop("publicHeading")
    assert read_browse(value["url"])["title"] == ""


def test_a_login_wall_with_no_body_is_reported(monkeypatch):
    monkeypatch.setattr(browse_read, "_execute", lambda *args, **kwargs: ({
        "value": {"url": "https://example.com/", "title": "Sign in", "login": True,
                  "text": "请登录"},
    }, ""))
    result = read_browse("https://example.com/")
    assert result["ok"] is False
    assert result["error_code"] == "browse_login_wall"


def test_a_short_budget_does_not_inflate_the_timeout(monkeypatch):
    calls: list[float] = []

    def run(script, url, timeout, **kwargs):
        calls.append(timeout)
        return ({"value": {"url": "https://example.com/", "login": False,
                           "text": "正文" * 100}}, "")

    monkeypatch.setattr(browse_read, "_execute", run)
    assert read_browse("https://example.com/", timeout=0.2)["error_code"] == "browse_no_budget"
    assert calls == []
    read_browse("https://example.com/", timeout=3)
    assert calls and calls[0] <= 3


def test_an_interstitial_is_followed_once(monkeypatch):
    calls: list[str] = []

    def run(script, url, timeout, **kwargs):
        calls.append(script)
        if len(calls) == 1:
            return ({"value": {
                "url": "https://bbs.nga.cn/misc/adpage_insert_2.html"
                       "?https://bbs.nga.cn/read.php?tid=17326655&rand=7",
                "login": False, "text": "",
            }}, "")
        return ({"value": {
            "url": "https://bbs.nga.cn/read.php?tid=17326655",
            "login": False, "text": "主楼正文" * 100,
        }}, "")

    monkeypatch.setattr(browse_read, "_execute", run)
    result = read_browse("https://bbs.nga.cn/read.php?tid=17326655")
    assert result["ok"] is True
    assert len(calls) == 2
    assert "read.php?tid=17326655" in calls[1]


def _failing_read(url: str, **kwargs):
    return SimpleNamespace(
        ok=False, reason="page_read_failed", requested_url=url,
        final_url="", method="", text="", author="", links=(),
    )


def _ok_browse(url: str, max_chars: int, timeout: float, **kwargs) -> dict:
    return {"ok": True, "kind": "web_page", "url": url, "method": "browse",
            "content": "浏览器正文" * 100, "title": "T", "chars": 500}


def test_a_discussion_hint_is_used_only_for_that_site():
    assert browse_read._discussion_selector(
        "https://www.miyoushe.com/sr/article/1"
    ) == ".reply-card__content"
    assert browse_read._discussion_card_selector(
        "https://www.miyoushe.com/sr/article/1"
    ) == ".reply-card"
    assert browse_read._discussion_selector(
        "https://www.v2ex.com/t/1"
    ) == browse_read._DISCUSSION_SELECTOR
    assert browse_read._discussion_card_selector("https://www.v2ex.com/t/1") == ""


def test_discussion_is_optional_and_reported_as_partial(monkeypatch):
    def run(script, url, timeout, **kwargs):
        assert "INCLUDE_DISCUSSION" not in script
        return ({"value": {
            "url": "https://www.v2ex.com/t/1", "title": "T", "login": False,
            "text": "正文" * 100,
            "discussion": [
                {"text": "评论一", "author": "a", "time": "1h", "depth": 0},
                {"text": "评论一", "author": "a", "time": "1h", "depth": 0},
                {"text": "评论二", "author": "b", "time": "2h", "depth": 1},
            ],
            "next_url": "https://www.v2ex.com/t/1?p=2",
        }}, "")

    monkeypatch.setattr(browse_read, "_execute", run)
    result = read_browse(
        "https://www.v2ex.com/t/1", include_discussion=True, max_comments=5
    )
    assert result["discussion_scope"]["may_be_partial"] is True
    assert [item["text"] for item in result["discussion"]] == ["评论一", "评论二"]
    assert result["next_url"].endswith("?p=2")


def test_discussion_is_absent_unless_requested(monkeypatch):
    monkeypatch.setattr(browse_read, "_execute", lambda *args, **kwargs: ({
        "value": {"url": "https://example.com/", "login": False, "text": "正文" * 100},
    }, ""))
    result = read_browse("https://example.com/")
    assert "discussion" not in result
    assert "discussion_scope" not in result


def test_comments_mode_uses_the_comment_reader(monkeypatch):
    monkeypatch.setattr(
        tool_gateway, "_read_comments",
        lambda url, page, limit, timeout: {
            "ok": True, "kind": "comments", "url": url, "page": page,
            "read": 1, "total": 1, "comments": [{"text": "评论"}],
        },
    )
    result = GeneralWebGateway(search_strategy="fallback").read(
        "https://www.bilibili.com/video/BV1oV4y187A1",
        mode="comments", comment_page=3, timeout=10,
    )
    assert result["kind"] == "comments"
    assert result["page"] == 3


def test_video_mode_uses_the_video_reader(monkeypatch):
    def unexpected(*args, **kwargs):
        raise AssertionError("video mode must not run the article reader")

    monkeypatch.setattr(tool_gateway, "fetch_article_read_result", unexpected)
    monkeypatch.setattr(
        tool_gateway, "_read_video",
        lambda url, max_chars, timeout, **kwargs: {
            "ok": True, "kind": "video", "url": url, "method": "sensevoice",
            "transcript": [{"start": 0, "end": 1, "text": "视频"}], "chars": 2,
        },
    )
    result = GeneralWebGateway(search_strategy="fallback").read(
        "https://www.bilibili.com/video/BV1Va4y167wd", mode="video", timeout=20
    )
    assert result["kind"] == "video"
    assert result["transcript"][0]["text"] == "视频"


def test_discussion_requires_the_browser(monkeypatch):
    monkeypatch.setattr(tool_gateway, "_browse_read_available", lambda: True)

    def unexpected(*args, **kwargs):
        raise AssertionError("plain HTTP cannot read a discussion")

    monkeypatch.setattr(tool_gateway, "fetch_article_read_result", unexpected)
    monkeypatch.setattr(
        tool_gateway, "_browse_read",
        lambda *args, **kwargs: {"ok": True, "kind": "web_page",
                                 "url": "https://www.v2ex.com/t/1",
                                 "method": "browse", "content": "正文", "chars": 2,
                                 "discussion": [], "discussion_scope": {"page": 1}},
    )
    result = GeneralWebGateway(search_strategy="fallback").read(
        "https://www.v2ex.com/t/1", timeout=5,
        include_discussion=True, max_comments=3,
    )
    assert result["method"] == "browse"


def test_a_failed_static_read_falls_back_to_browse(monkeypatch):
    monkeypatch.setattr(tool_gateway, "_browse_read_available", lambda: True)
    monkeypatch.setattr(tool_gateway, "fetch_article_read_result", _failing_read)
    monkeypatch.setattr(tool_gateway, "_browse_read", _ok_browse)
    result = GeneralWebGateway(search_strategy="fallback").read(
        "https://example.com/story", timeout=5
    )
    assert result["ok"] is True
    assert result["method"] == "browse"


def test_extension_read_window_reaches_plugin_but_not_http(monkeypatch):
    from src.tools.web_agent import WebToolAgent

    monkeypatch.setenv("WEB_BROWSE_READ_TIMEOUT_SECONDS", "35")
    monkeypatch.setattr(tool_gateway, "_browse_read_available", lambda: True)
    browser_times, http_times = [], []

    def browser(url, max_chars, timeout, **kwargs):
        browser_times.append(timeout)
        return _ok_browse(url, max_chars, timeout, **kwargs)

    def http(url, **kwargs):
        http_times.append(kwargs["timeout"])
        return _failing_read(url, **kwargs)

    monkeypatch.setattr(tool_gateway, "_browse_read", browser)
    monkeypatch.setattr(tool_gateway, "fetch_article_read_result", http)
    gateway = GeneralWebGateway(search_strategy="research")
    agent = WebToolAgent(gateway=gateway)
    url = "https://example.com/story"
    for mode, limit in (("browse", 100), ("auto", 100), ("browse", 5)):
        agent._read_tool({"url": url, "mode": mode}, timeout=limit)
    assert len(browser_times) == 3
    assert all(33 < value <= 35 for value in browser_times[:2])
    assert 4 < browser_times[2] <= 5
    assert len(http_times) == 1 and 0 < http_times[0] <= 15


def test_http_mode_never_opens_the_browser(monkeypatch):
    monkeypatch.setattr(tool_gateway, "_browse_read_available", lambda: True)
    monkeypatch.setattr(tool_gateway, "fetch_article_read_result", _failing_read)

    def unexpected(*args, **kwargs):
        raise AssertionError("mode=http must not use the browser")

    monkeypatch.setattr(tool_gateway, "_browse_read", unexpected)
    result = GeneralWebGateway(search_strategy="browser_first").read(
        "https://example.com/story", timeout=5, mode="http"
    )
    assert result["ok"] is False


def test_browse_mode_does_not_try_http_first(monkeypatch):
    monkeypatch.setattr(tool_gateway, "_browse_read_available", lambda: True)

    def unexpected(*args, **kwargs):
        raise AssertionError("mode=browse must not run the HTTP reader first")

    monkeypatch.setattr(tool_gateway, "fetch_article_read_result", unexpected)
    monkeypatch.setattr(tool_gateway, "_browse_read", _ok_browse)
    result = GeneralWebGateway(search_strategy="fallback").read(
        "https://www.zhihu.com/question/1", timeout=5, mode="browse"
    )
    assert result["method"] == "browse"


def test_browser_first_strategy_reads_with_the_browser_first(monkeypatch):
    monkeypatch.setattr(tool_gateway, "_browse_read_available", lambda: True)

    def unexpected(*args, **kwargs):
        raise AssertionError("browser_first must not read over plain HTTP first")

    monkeypatch.setattr(tool_gateway, "fetch_article_read_result", unexpected)
    monkeypatch.setattr(tool_gateway, "_browse_read", _ok_browse)
    result = GeneralWebGateway(search_strategy="browser_first").read(
        "https://www.miyoushe.com/sr/article/1", timeout=5
    )
    assert result["method"] == "browse"


def test_a_disabled_browser_is_not_used(monkeypatch):
    monkeypatch.setenv("WEB_BROWSE_READ_ENABLED", "0")
    monkeypatch.setattr(tool_gateway, "fetch_article_read_result", _failing_read)

    def unexpected(*args, **kwargs):
        raise AssertionError("an explicit off switch must win")

    monkeypatch.setattr(tool_gateway, "_browse_read", unexpected)
    result = GeneralWebGateway(search_strategy="browser_first").read(
        "https://example.com/story", timeout=5
    )
    assert result["ok"] is False


def test_a_short_static_read_is_upgraded_when_browse_has_more(monkeypatch):
    monkeypatch.setenv("WEB_BROWSE_READ_ENABLED", "1")
    monkeypatch.setattr(tool_gateway, "_browse_read_available", lambda: True)
    monkeypatch.setattr(
        tool_gateway, "fetch_article_read_result",
        lambda url, **kwargs: SimpleNamespace(
            ok=True, reason="", requested_url=url, final_url=url, method="local_html",
            text="导航 首页 登录", author="", links=(),
        ),
    )
    monkeypatch.setattr(tool_gateway, "_browse_read", _ok_browse)
    result = GeneralWebGateway(search_strategy="fallback").read(
        "https://example.com/story", timeout=5
    )
    assert result["method"] == "browse"
    assert result["chars"] == 500

def test_a_js_shell_is_upgraded_without_the_short_read_switch(monkeypatch):
    monkeypatch.delenv("WEB_BROWSE_READ_ENABLED", raising=False)
    monkeypatch.setattr(tool_gateway, "_browse_read_available", lambda: True)
    monkeypatch.setattr(
        tool_gateway, "fetch_article_read_result",
        lambda url, **kwargs: SimpleNamespace(
            ok=True, reason="", requested_url=url, final_url=url,
            method="local_html", text="Please enable JavaScript to continue.",
            author="", links=(),
        ),
    )
    monkeypatch.setattr(tool_gateway, "_browse_read", _ok_browse)
    result = GeneralWebGateway(search_strategy="fallback").read(
        "https://example.com/app", timeout=5
    )
    assert result["method"] == "browse"
    assert result["chars"] == 500


def test_a_short_but_real_page_does_not_launch_the_browser(monkeypatch):
    monkeypatch.delenv("WEB_BROWSE_READ_ENABLED", raising=False)
    monkeypatch.setattr(tool_gateway, "_browse_read_available", lambda: True)
    monkeypatch.setattr(
        tool_gateway, "fetch_article_read_result",
        lambda url, **kwargs: SimpleNamespace(
            ok=True, reason="", requested_url=url, final_url=url,
            method="local_html", text="A short but real page body.",
            author="", links=(),
        ),
    )

    def unexpected(*args, **kwargs):
        raise AssertionError("a short non-shell page must not open the browser")

    monkeypatch.setattr(tool_gateway, "_browse_read", unexpected)
    result = GeneralWebGateway(search_strategy="fallback").read(
        "https://example.com/short", timeout=5
    )
    assert result["method"] == "local_html"


def test_browser_first_does_not_spend_the_http_fallback_window(monkeypatch):
    from types import SimpleNamespace

    now = [100.0]
    monkeypatch.setattr(tool_gateway, "time", SimpleNamespace(monotonic=lambda: now[0]))
    monkeypatch.setattr(tool_gateway, "_browse_read_available", lambda: True)
    monkeypatch.setenv("WEB_DEEPSEEK_FETCH_ENABLED", "0")
    deadlines = []

    def slow_browser(*args, **kwargs):
        now[0] += 16
        return {"ok": False}

    def http(url, **kwargs):
        deadlines.append(kwargs["deadline"])
        return _failing_read(url, **kwargs)

    monkeypatch.setattr(tool_gateway, "_browse_read", slow_browser)
    monkeypatch.setattr(tool_gateway, "fetch_article_read_result", http)
    gateway = GeneralWebGateway(search_strategy="browser_first")
    for limit in (35, 20):
        now[0] = 100.0
        gateway.read("https://example.com/story", timeout=limit)
    assert deadlines == [131.0, 120.0]


def test_failed_browser_first_attempt_is_not_repeated_after_http_failure(monkeypatch):
    monkeypatch.setattr(tool_gateway, "_browse_read_available", lambda: True)
    monkeypatch.setattr(tool_gateway, "fetch_article_read_result", _failing_read)
    monkeypatch.setenv("WEB_DEEPSEEK_FETCH_ENABLED", "0")
    calls = []

    def failed_browse(url, max_chars, timeout, **kwargs):
        calls.append((url, max_chars, timeout, kwargs))
        return {"ok": False, "url": url, "error": "browser failed"}

    monkeypatch.setattr(tool_gateway, "_browse_read", failed_browse)
    url = "https://example.com/story"
    result = GeneralWebGateway(search_strategy="browser_first").read(
        url, timeout=5, max_chars=1234, include_discussion=True, max_comments=7,
    )
    assert result["ok"] is False
    assert len(calls) == 1
    actual_url, chars, remaining, options = calls[0]
    assert actual_url == url and chars == 1234
    assert 0 < remaining <= 5
    assert options == {"include_discussion": True, "max_comments": 7}


def test_bounded_browser_view_returns_real_links_and_pagination(monkeypatch):
    calls = []
    def run(script, url, timeout, **kwargs):
        calls.append(script)
        assert '"scroll_steps": 3' in script
        assert '"expand_details": true' in script
        assert 'normalized.slice(500, 500 + limit)' in script
        return {"value": {
            "url": "https://example.com/thread?page=2",
            "text": "Rendered body " * 60, "total_text_chars": 3000,
            "browser_view": {"scroll_steps": 3, "expanded_details": 2, "text_offset": 500},
            "links": [
                {"url": "https://example.com/reply", "title": "Read reply"},
                {"url": "http://127.0.0.1/admin", "title": "Private"},
            ],
            "next_url": "https://example.com/thread?page=3",
        }}, ""
    monkeypatch.setattr(browse_read, "_execute", run)
    result = read_browse("https://example.com/thread?page=2", max_chars=500,
                         include_discussion=True,
                         browser_view={"scroll_steps": 3, "expand_details": True, "text_offset": 500})
    assert result["ok"]
    assert result["browser_view"]["next_text_offset"] == 1000
    assert result["browser_view"]["expanded_details"] == 2
    assert result["links"] == [{"url": "https://example.com/reply", "title": "Read reply"}]
    assert result["discussion_scope"]["page"] == 2
    assert len(calls) == 1


def test_browser_view_rejects_unbounded_or_executable_options(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("invalid view must never execute")
    monkeypatch.setattr(browse_read, "_execute", refuse)
    for view in ({"scroll_steps": 13}, {"scroll_steps": True}, {"text_offset": -1},
                 {"expand_details": "true"}, {"code": "alert(1)"}):
        assert read_browse("https://example.com/", browser_view=view)["error_code"] == "browse_invalid_view"


def test_challenge_never_returns_body_or_links(monkeypatch):
    monkeypatch.setattr(browse_read, "_execute", lambda *a, **kw: ({
        "value": {"url": "https://example.com/", "challenge": True,
                  "text": "challenge " * 100,
                  "links": [{"url": "https://example.com/other", "title": "Other"}]},
    }, ""))
    result = read_browse("https://example.com/", browser_view={"scroll_steps": 1})
    assert not result["ok"]
    assert result["error_code"] == "browse_challenge"
    assert "links" not in result and "content" not in result


def test_explicit_browse_view_bypasses_platform_reader(monkeypatch):
    from src.web import platform_readers
    monkeypatch.setattr(tool_gateway, "_browse_read_available", lambda: True)
    monkeypatch.setattr(platform_readers, "detect", lambda _: True)
    def unexpected(*args, **kwargs):
        raise AssertionError("explicit browser request must not use platform reader")
    monkeypatch.setattr(platform_readers, "read", unexpected)
    def browser(url, max_chars, timeout, **kwargs):
        assert kwargs["browser_view"] == {"scroll_steps": 2}
        return {"ok": True, "url": url, "method": "browse", "content": "body " * 100}
    monkeypatch.setattr(tool_gateway, "_browse_read", browser)
    gateway = GeneralWebGateway()
    assert gateway.read("https://example.com/article", mode="browse",
                        browser_view={"scroll_steps": 2})["ok"]
    assert gateway.read("https://example.com/article", mode="http",
                        browser_view={"scroll_steps": 2})["error_code"] == "invalid_mode"
