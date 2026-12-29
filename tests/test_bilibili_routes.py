from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from src.api.app import app
from src.api.routes import bilibili_routes as routes, side_browser


PATH = "/runtime/bilibili-searches"


def body(**kwargs):
    return {"request_id": str(uuid4()), "topic": "二分查找", **kwargs}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(side_browser, "load_frontend_settings", lambda: {"web_policy": "auto"})
    monkeypatch.setattr(side_browser, "browser_search_configuration", lambda: "research")
    monkeypatch.setattr(routes, "search_browse_at", lambda *_a, **_kw: pytest.fail("unexpected browser call"))
    return TestClient(app)


def test_fixed_destination_and_minimal_video_data(client, monkeypatch):
    seen = []
    def search(url, **options):
        seen.append(url)
        assert options["require_search_page"]
        return [
            {"url": "https://www.bilibili.com/video/BV1234567890/?foo=bar", "title": "  First  answer ", "private": "x"},
            {"url": "https://www.bilibili.com/video/BV1234567890", "title": "duplicate"},
            {"url": "https://www.bilibili.com.example.org/video/BV1234567891", "title": "false"},
            {"url": "https://www.bilibili.com/video/BV1234567890x", "title": "invalid"},
        ], "", {}

    monkeypatch.setattr(routes, "search_browse_at", search)
    payload = body(topic="C++ & Rust", page=2)
    response = client.post(PATH, json=payload)
    assert response.status_code == 200
    assert response.json() == {"items": [{"bvid": "BV1234567890", "title": "First answer"}]}
    assert response.headers["cache-control"] == "no-store"
    assert client.post(PATH, json=payload).status_code == 409
    assert len(seen) == 1
    assert seen[0].startswith("https://search.bilibili.com/video?")
    assert parse_qs(urlsplit(seen[0]).query) == {"keyword": ["C++ & Rust"], "page": ["2"]}


def test_gates_before_navigation(client, monkeypatch):
    assert client.get(PATH).status_code == 405
    for bad in (body(topic=" "), body(topic="a\nb"), body(topic="https://example.org"),
                body(topic="x"*101), body(page=0), body(url="https://example.org"), body(confirmed="false")):
        assert client.post(PATH, json=bad).status_code == 422
    for policy in ("off", "ask", "unknown"):
        monkeypatch.setattr(side_browser, "load_frontend_settings", lambda: {"web_policy": policy})
        assert client.post(PATH, json=body()).status_code == 403
    monkeypatch.setattr(side_browser, "load_frontend_settings", lambda: {"web_policy": "off"})
    assert client.post(PATH, json=body(confirmed=True)).status_code == 403
    monkeypatch.setattr(side_browser, "load_frontend_settings", lambda: {"web_policy": "ask"})
    monkeypatch.setattr(side_browser, "browser_search_configuration", lambda: "provider_disabled")
    assert client.post(PATH, json=body(confirmed=True)).status_code == 503


@pytest.mark.parametrize(("error","code"), [
    ("browse:login_required",403), ("browse:human_action_required",403),
    ("browse:timeout",504), ("browse:unexpected_page",502), ("browse:no_results",200),
])
def test_browser_outcomes(client, monkeypatch, error, code):
    monkeypatch.setattr(side_browser, "load_frontend_settings", lambda: {"web_policy": "ask"})
    monkeypatch.setattr(routes, "search_browse_at", lambda *_a, **_kw: ([], error, {}))
    res = client.post(PATH, json=body(confirmed=True))
    assert res.status_code == code
    if code == 200:
        assert res.json() == {"items":[]}
