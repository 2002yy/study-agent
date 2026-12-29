from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from src.api.app import app
from src.api.routes import side_browser
from src.web import site_login, zhihu_reader

SEARCH = "/runtime/zhihu-searches"
READ = "/runtime/zhihu-answer-reads"
LOGIN = "/runtime/site-logins"
URL = "https://www.zhihu.com/question/11/answer/1234567890123456789"
IDS = {"question_id": "11", "answer_id": "1234567890123456789"}


def request(**kwargs):
    return {"request_id": str(uuid4()), "confirmed": True, **kwargs}


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(side_browser, "load_frontend_settings", lambda: {"web_policy": "ask"})
    monkeypatch.setattr(side_browser, "browser_search_configuration", lambda: "research")
    monkeypatch.setattr(zhihu_reader, "_execute", lambda *a, **kw: pytest.fail("unexpected navigation"))
    monkeypatch.setattr(site_login, "_call", lambda *a, **kw: pytest.fail("unexpected handoff"))
    return TestClient(app)


@pytest.mark.parametrize(("endpoint", "fields"), [
    (SEARCH, {"topic": "Rust"}), (READ, IDS), (LOGIN, {"site": "zhihu"}),
])
def test_browser_permissions(client, monkeypatch, endpoint, fields):
    assert client.get(endpoint).status_code == 405
    assert client.post(endpoint, json=request(**fields, url=URL)).status_code == 422
    assert client.post(endpoint, json=request(**fields, confirmed=False)).status_code == 403
    monkeypatch.setattr(side_browser, "load_frontend_settings", lambda: {"web_policy": "off"})
    assert client.post(endpoint, json=request(**fields)).status_code == 403
    monkeypatch.setenv("STUDY_AGENT_API_TOKEN", "required-test-secret")
    assert client.post(endpoint, json=request(**fields)).status_code == 401


def test_no_custom_destination(client):
    for bad in ("0", "1?x", "1/2", "123\n", "３", 2, "1" * 21):
        assert client.post(READ, json=request(question_id=bad, answer_id="2")).status_code == 422
    assert client.post(SEARCH, json=request(topic="a\nb")).status_code == 422
    assert client.post(LOGIN, json=request(site="https://github.com")).status_code == 422


def test_filter_exact_answers_and_replay(client, monkeypatch):
    calls = []

    def execute(script, url, timeout, **kwargs):
        calls.append(url)
        row = {"title": "Go", "url": URL, "text": "visible", "author": "A", "votes": "\u200b\n赞同 2.4万",
               "secret": "private"}
        return {"value": {"items": [
            dict(row, url=URL.replace("zhihu.com", "zhihu.com.evil")), dict(row, url=URL + "?x"),
            row, row, None, dict(row, text=""),
        ]}}, ""

    monkeypatch.setattr(zhihu_reader, "_execute", execute)
    body = request(topic="C++ & RESULT_SELECTOR")
    res = client.post(SEARCH, json=body)
    expected = {**IDS, "title": "Go", "author": "A", "votes": "2.4万", "text": "visible"}
    assert res.json() == {"items": [expected]}
    assert res.headers["cache-control"] == "no-store"
    assert client.post(SEARCH, json=body).status_code == 409
    assert len(calls) == 1 and calls[0].startswith("https://www.zhihu.com/search?")
    assert parse_qs(urlsplit(calls[0]).query) == {"q": [body["topic"]], "type": ["content"]}
    assert "RESULT_SELECTOR" not in calls[0]
    assert client.post(READ, json=request(**IDS)).json() == expected
    assert calls[-1] == URL
    assert client.post(READ, json=request(question_id="11", answer_id="13")).status_code == 502


@pytest.mark.parametrize(("value", "error", "code"), [
    ({"error": "human_action_required"}, "", 403), (None, "browse:timeout", 504),
    (None, "browse:cli_unavailable", 503), ({"items": []}, "", 200),
    ({"error": "unexpected_page"}, "", 502), ({"items": None}, "", 502),
])
def test_no_blind_retries(client, monkeypatch, value, error, code):
    monkeypatch.setattr(zhihu_reader, "_execute", lambda *a, **kw: ({"value": value}, error))
    assert client.post(SEARCH, json=request(topic="x")).status_code == code


@pytest.mark.parametrize("site", ["zhihu", "bilibili", "juejin", "github", "xiaohongshu", "youtube"])
def test_handoff_only(client, monkeypatch, site):
    calls = []
    def call(tool, timeout, **args):
        calls.append((tool, args))
        if args.get("action") == "new":
            assert urlsplit(args["url"]).scheme == "https"
            return {"id": args["id"], "lent": False, "url": args["url"]}
        return {"outcome": "continued", "private": "must not be returned"}

    monkeypatch.setattr(site_login, "_call", call)
    body = request(site=site)
    res = client.post(LOGIN, json=body)
    assert res.json() == {"outcome": "continued"}
    assert res.headers["cache-control"] == "no-store"
    assert client.post(LOGIN, json=body).status_code == 409
    assert [name for name, args in calls] == ["tabs", "handoff", "tabs"]
    assert calls[1][1]["tab"] == calls[0][1]["id"] == calls[2][1]["tab"]
    assert calls[2][1]["action"] == "close"


def test_reject_foreign_redirect_and_unconfirmed_auto(client, monkeypatch):
    monkeypatch.setattr(side_browser, "load_frontend_settings", lambda: {"web_policy": "auto"})
    assert client.post(LOGIN, json=request(site="zhihu",confirmed=False)).status_code == 403
    def call(tool, timeout, **args):
        assert tool == "tabs"
        return {"id": args.get("id"), "lent": False, "url": "https://www.zhihu.com.fake.test/"}
    monkeypatch.setattr(site_login, "_call", call)
    assert client.post(LOGIN, json=request(site="zhihu")).status_code == 503


@pytest.mark.parametrize(("outcome", "status"), [
    ("timeout", 504), ("closed", 200), ("cancelled", 200), ("unknown", 503),
])
def test_incomplete_login_never_claims_success(client, monkeypatch, outcome, status):
    def call(tool, timeout, **args):
        if tool == "tabs":
            assert args["action"] == "new"
            return {"id": args["id"], "lent": False, "url": args["url"]}
        assert tool == "handoff"
        return {"outcome": outcome}

    monkeypatch.setattr(site_login, "_call", call)
    with site_login._LOGIN:
        assert client.post(LOGIN, json=request(site="zhihu")).status_code == 409
    res = client.post(LOGIN, json=request(site="zhihu"))
    assert res.status_code == status
    if status == 200:
        assert res.json() == {"outcome": outcome}
