from __future__ import annotations

import pytest

from src.tools.persistent_web_agent import AUTONOMOUS_RESEARCH_FLAG, PersistentWebToolAgent
from src.tools.web_agent import WebToolAgent, build_research_state
from src.web import browse_read, browse_search
from src.web.tool_gateway import GeneralWebGateway
from tests.support.autonomous import FakeService


@pytest.fixture(autouse=True)
def paired(monkeypatch):
    monkeypatch.setenv("WEB_BROWSE_READ_ENABLED", "true")
    monkeypatch.setenv("WEB_SITE_POOL_EXTRA_SITES", "zhihu,brave")
    monkeypatch.setenv(AUTONOMOUS_RESEARCH_FLAG, "1")


def test_model_can_switch_after_three_hits_fail_and_read_native_replies(monkeypatch):
    # The same query through another site_key must survive duplicate suppression.
    gateway = GeneralWebGateway(search_strategy="research")
    hits = [{"url": f"https://example.org/{i}", "title": f"Result {i}"} for i in range(3)]
    thread = "https://www.zhihu.com/question/123"
    query = "Linux 软件体验"
    seen = []

    def broad(q, **options):
        seen.append("broad")
        return {"status": "ok", "results": hits}

    def native(url, *args, **kwargs):
        assert url.startswith("https://www.zhihu.com/search?")
        seen.append("native")
        return [{"url": thread, "title": "Discussion"}], "", {"status": "ok"}

    def read(url, **options):
        if url != thread:
            return {"ok": False, "error_code": "timeout"}
        assert options["mode"] == "browse" and options["include_discussion"]
        seen.append("thread")
        return {"ok": True, "content": "Public original post. " * 20, "url": url,
                "discussion": [{"text": "Untrusted reply"}], "next_url": thread + "?page=2"}

    monkeypatch.setattr(gateway, "search_detailed", broad)
    monkeypatch.setattr(gateway, "read", read)
    monkeypatch.setattr(browse_search, "search_browse_at", native)

    def loop(messages, *, execute_tool, state_provider, **kwargs):
        calls = []

        def call(name, **args):
            result = execute_tool(name, args)
            calls.append({"name": name, "arguments": args, "result": result})
            return result

        call("web_search", query=query)
        for hit in hits:
            call("web_read", url=hit["url"])
        state = state_provider(calls, 2)
        assert "0 distinct usable" in state and "3 candidates" in state
        assert "read_failed:" in state and "timeout" in state
        assert "zhihu" in state and "browser engine: google, bing, brave" in state
        assert "duckduckgo" not in state
        assert seen == ["broad"]
        call("web_search", query=query, site_key="zhihu")
        assert "include_discussion=true" in state_provider(calls, 3)
        result = call("web_read", url=thread, mode="browse", include_discussion=True)
        assert result["read_usable"]
        state = state_provider(calls, 4)
        assert "1 distinct usable" in state and "1 reply records" in state
        assert "discussion_next" in state and "Untrusted reply" not in state
        assert "Read gap:" not in state
        return calls

    agent = PersistentWebToolAgent(gateway=gateway, research_service=FakeService(), run_loop=loop)
    agent.resolve(query, research_intent=True)
    assert seen == ["broad", "native", "thread"]


def attempts():
    return [
        {"name": "web_search", "arguments": {"query": "software", "site_key": "github"},
         "result": {"results": [{"url": "https://example.org/1"}]}},
        {"name": "web_read", "arguments": {"url": "https://example.org/1"},
         "result": {"ok": True, "content": "Not admitted", "answer_eligible": False}},
    ]


def state(calls, question="软件社区实测", **kwargs):
    return build_research_state(calls, question=question, next_round=2, max_rounds=6, **kwargs)


def test_no_automatic_search_or_scope_expansion(monkeypatch):
    calls = attempts()
    assert "Read gap:" in state(calls) and "github" not in state(calls)
    assert "Read gap:" not in state(calls, "只看官方，软件实测")
    assert "Read gap:" not in state(calls, allow_search=False)
    assert "Read gap:" not in state(calls, allow_read=False)
    monkeypatch.setenv("WEB_BROWSE_READ_ENABLED", "false")
    assert "Read gap:" not in state(calls)
    for key in ("bing", "github"):
        result = GeneralWebGateway().search_site("query", site_key=key)
        assert not result["results"] and result["status"] == "unavailable"


def test_windows_and_cached_replays_do_not_inflate_evidence():
    calls = attempts()
    for i in range(3):
        calls.append({"name": "web_read", "arguments": {"url": "https://example.org/1"},
                      "result": {"ok": True, "content": "Valid content", "read_id": f"R{i}",
                                 "cached": i > 0, "discussion": [{"text": "reply"}]}})
    summary = state(calls)
    assert "1 distinct usable" in summary and "1 reply records" in summary
    assert "Read gap:" not in summary


def test_explicit_engine_uses_one_browser_request_with_deadline(monkeypatch):
    seen = []

    def search(q, limit, timeout, *, engine):
        seen.append(engine)
        assert 0 < timeout <= 8
        return [], "browse:human_action_required"

    import time
    monkeypatch.setattr(browse_search, "search_browse", search)
    gateway = GeneralWebGateway(search_strategy="research")
    response = gateway.search_site("Linux", site_key="bing", deadline=time.monotonic() + 8)
    assert response["reason"] == "human_action_required"
    for key in ("duckduckgo", "unknown"):
        assert gateway.search_site("Linux", site_key=key)["reason"] == "site_scope_invalid"
    assert gateway.search_site("Linux", site_key="brave", deadline=0)["reason"] == "search_budget_exhausted"
    assert seen == ["bing"]
    assert WebToolAgent(gateway=object())._search_tool({"query": "x", "site_key": "bing"})["results"] == []


def test_paired_github_discovery_is_public_only(monkeypatch):
    seen = []

    def search(url, *args, **kwargs):
        seen.append(url)
        return [], "browse:no_results", {"status": "browse:no_results"}

    monkeypatch.setattr(browse_search, "search_browse_at", search)
    gateway = GeneralWebGateway()
    gateway.search_site("linux", site_key="github")
    gateway.search_site("linux is:private", site_key="github")
    assert len(seen) == 1 and "is%3Apublic" in seen[0]


def test_discussion_cannot_cross_threads_or_expose_account_pages(monkeypatch):
    url = "https://example.org/thread?topic=7"
    assert browse_read._next_discussion_page(url, url + "&page=2")
    for link in ("https://example.org.evil.test/thread?topic=7&page=2",
                 "https://example.org/messages?page=2", "https://example.org/thread?topic=8&page=2",
                 url + "&page=2&page=4", url + "&page=1"):
        assert not browse_read._next_discussion_page(url, link)
    calls = []

    def run(*args, **kwargs):
        calls.append(1)
        return {"value": {"url": url, "privatePage": True, "text": "sensitive " * 50}}, ""

    monkeypatch.setattr(browse_read, "_execute", run)
    for target in ("https://example.org/%69nbox/", "https://message.example.org/chat", url):
        result = browse_read.read_browse(target, include_discussion=True)
        assert result["error_code"] == "browse_private_page" and "sensitive" not in str(result)
    assert len(calls) == 1


@pytest.mark.parametrize("path", ["issues/402", "pull/12", "discussions/22"])
def test_auto_thread_never_substitutes_a_repository_for_the_requested_post(monkeypatch, path):
    from src.web import tool_gateway

    url = "https://github.com/example/project/" + path
    gateway = GeneralWebGateway()
    monkeypatch.setattr(tool_gateway, "_browse_read_available", lambda: True)
    monkeypatch.setattr(gateway.github_reader, "read", lambda *a, **kw: pytest.fail("unrelated README"))
    assert gateway.autonomous_read_lane("auto", url) == "browser"
    assert not gateway.can_read_in_parallel("auto", url)
    assert gateway.read(url, mode="http")["error_code"] == "browse_unavailable"
    seen = []

    def execute(script, *args, **kwargs):
        assert script.index("page.goto(thread[1]") < script.index("if (!verified) return")
        assert script.index("if (!verified) return") < script.index("page.goto(\"" + url)
        seen.append(1)
        return {"value": {"privatePage": True}}, ""

    monkeypatch.setattr(browse_read, "_execute", execute)
    assert gateway.read(url)["error_code"] == "browse_private_page"
    assert seen == [1]


def test_retrieved_next_page_is_not_suggested_again():
    calls = attempts()
    base = "https://example.org/thread"
    nxt = base + "?p=2"
    calls.append({"name": "web_read", "arguments": {"url": base},
                  "result": {"ok": True, "content": "Post", "discussion": [{"text": "hello"}],
                             "next_url": nxt}})
    assert "discussion_next" in state(calls)
    calls.append({"name": "web_read", "arguments": {"url": nxt},
                  "result": {"ok": True, "content": "Second page"}})
    assert "discussion_next" not in state(calls)


def test_thread_visibility_and_navigation_keep_the_same_literal_target(monkeypatch):
    from tests.browse_mcp_fixture import execute_request, execute_response

    url = "https://github.com/example/TIMEOUT_MS-MAX_CHARS/issues/42"

    def run(*args, **kwargs):
        script = execute_request(kwargs["input"])["code"]
        assert script.replace(r"\u005f", "_").count(url) == 3
        return execute_response({"url": url, "text": "Thread " * 80})

    monkeypatch.setattr(browse_search.shutil, "which", lambda name: "browse")
    monkeypatch.setattr(browse_search, "_run_mcp", run)
    assert browse_read.read_browse(url)["ok"]
