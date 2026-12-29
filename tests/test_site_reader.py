from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from src.api.app import app
from src.api.routes import side_browser
from src.web import site_reader

SEARCH = "/runtime/site-searches"
READ = "/runtime/site-reads"


def body(site="juejin", **values):
    return {"site": site, "request_id": str(uuid4()), "confirmed": True, **values}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(side_browser, "load_frontend_settings", lambda: {"web_policy": "ask"})
    monkeypatch.setattr(side_browser, "browser_search_configuration", lambda: "research")
    monkeypatch.setattr(site_reader, "_execute", lambda *a, **kw: pytest.fail("unexpected browser call"))
    monkeypatch.setattr(site_reader, "_issued", site_reader.OrderedDict())
    return TestClient(app)


@pytest.mark.parametrize(("site","key","host","param"), [
    ("github","example/project.js","github.com","q"),
    ("juejin","7338651990476161063","juejin.cn","query"),
    ("xiaohongshu","0123456789abcdef01234567","www.xiaohongshu.com","keyword"),
    ("youtube","123456789ab","www.youtube.com","search_query"),
])
def test_issued_identifiers_only(client, monkeypatch, site, key, host, param):
    calls = []

    def execute(script, url, timeout, **kwargs):
        calls.append(url)
        if len(calls) > 1:
            return {"value": {"body": "plain text"}}, ""
        row = {"key":key, "title":"Sample", "text":"Summary", "author":"A"}
        return {"value": {"items": [
            {**row, "cookie":"private","url":"https://wrong.test"}, row,
            dict(row,key="../admin"), dict(row,key="owner/.."), dict(row,key=key+"?secret=x"),
        ]}}, ""

    monkeypatch.setattr(site_reader, "_execute", execute)
    topic = "C++ & RESULT_SELECTOR"
    payload = body(site,topic=topic)
    res = client.post(SEARCH,json=payload)
    assert res.json() == {"items":[{"key":key,"title":"Sample","text":"Summary","author":"A"}]}
    assert res.headers["cache-control"] == "no-store"
    assert client.post(SEARCH,json=payload).status_code == 409
    assert len(calls) == 1 and "RESULT_SELECTOR" not in calls[0]
    parsed = urlsplit(calls[0])
    assert parsed.scheme == "https" and parsed.netloc == host
    assert parse_qs(parsed.query)[param] == [topic + (" is:public" if site == "github" else "")]
    if site == "youtube":
        assert client.post(READ,json=body(site,key=key)).status_code == 422
        return
    res = client.post(READ,json=body(site,key=key))
    assert res.json() == {"key":key,"text":"plain text"}
    assert res.headers["cache-control"] == "no-store"
    assert urlsplit(calls[1]).netloc == host and calls[1].endswith("/"+key)
    monkeypatch.setattr(site_reader, "monotonic", lambda: float("inf"))
    assert client.post(READ,json=body(site,key=key)).status_code == 403
    assert len(calls) == 2


def test_stop_before_external_navigation(client,monkeypatch):
    for topic in ("vue is:private", "vue OR react", "vue NOT is:public", 'vue "'):
        assert client.post(SEARCH,json=body("github",topic=topic)).status_code == 403
    for path, params in ((SEARCH, {"topic":"Vue"}),(READ,{"key":"example/project"})):
        assert client.get(path).status_code == 405
        assert client.post(path,json=body("unknown",**params)).status_code == 422
        assert client.post(path,json=body(**params,url="https://example.com")).status_code == 422
        assert client.post(path,json=body(**params,confirmed=False)).status_code == 403
    assert client.post(READ,json=body("github",key="example/project")).status_code == 403
    monkeypatch.setattr(side_browser,"load_frontend_settings",lambda: {"web_policy":"off"})
    assert client.post(SEARCH,json=body(topic="Vue")).status_code == 403
    monkeypatch.setenv("STUDY_AGENT_API_TOKEN","test-required-secret")
    assert client.post(SEARCH,json=body(topic="Vue")).status_code == 401


def test_public_visibility_required_for_readme(client, monkeypatch):
    key = "sample/example"
    site_reader._issued["github",key] = float("inf")
    monkeypatch.setattr(site_reader, "_execute", lambda *a, **kw: (
        {"value": {"unverified":True, "body":"do not return"}}, ""
    ))
    result = client.post(READ,json=body("github",key=key))
    assert result.status_code == 403 and "do not return" not in result.text


@pytest.mark.parametrize(("reply","error","code"), [
    ({"blocked":True,"items":[]},"",403), ({"unexpected":True},"",502),
    ({"items":[]},"",200), ({},"browse:timeout",504), ({},"browse:cli_unavailable",503),
])
def test_login_wall_and_upstream_states(client,monkeypatch,reply,error,code):
    monkeypatch.setattr(site_reader,"_execute",lambda *a,**kw: ({"value":reply},error))
    assert client.post(SEARCH,json=body("xiaohongshu",topic="Python")).status_code == code
