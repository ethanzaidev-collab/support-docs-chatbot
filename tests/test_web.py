"""The HTTP side: headers, limits, and the page in the frame."""

from __future__ import annotations

import re
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from supportbot.settings import ROOT, Settings, from_env
from supportbot.web import create_app


@pytest.fixture
def client(full_library, make_assistant, settings):
    return TestClient(create_app(make_assistant(full_library), full_library, settings))


def test_a_conversation_over_http(client):
    first = client.post("/api/chat", json={"message": "How long do I have to get a refund on a monthly plan?"}).json()
    second = client.post("/api/chat", json={"message": "And for annual plans?", "conversation": first["conversation"]}).json()
    assert second["conversation"] == first["conversation"] and len(first["conversation"]) >= 32
    assert "30 days" in second["reply"]["sentences"][0]["text"]
    ticket = client.post("/api/handoff", json={"conversation": first["conversation"]}).json()
    assert ticket["ticket"].startswith("T-") and ticket["question"].endswith("And for annual plans?")
    assert client.post("/api/handoff", json={"conversation": first["conversation"]}).json() == ticket


@pytest.mark.parametrize(
    "body",
    [{}, {"message": ""}, {"message": "x" * 1001}, {"message": 5}, {"message": "\u200b"}, {"message": "x", "conversation": "c" * 65}],
)
def test_bad_requests(client, body):
    assert client.post("/api/chat", json=body).status_code == 422


def test_unknown_conversations(client):
    assert client.post("/api/chat", json={"message": "hi", "conversation": "nope"}).status_code == 404
    assert client.post("/api/handoff", json={"conversation": "nope"}).status_code == 404


def test_an_article_is_sent_as_data(client):
    article = client.get("/api/articles/plans-and-prices").json()
    row = next(b for s in article["sections"] for b in s["blocks"] if b["kind"] == "row" and b["cells"][0] == "Team")
    assert row["cells"][1] == "$79"
    assert "flags" not in article and "source" not in article


def test_the_page_may_only_be_framed_by_the_listed_sites(full_library, make_assistant, settings):
    app = create_app(make_assistant(full_library), full_library, replace(settings, embed_origins=("https://www.shop.example",)))
    policy = TestClient(app).get("/embed").headers["content-security-policy"]
    assert "frame-ancestors 'self' https://www.shop.example" in policy
    assert "default-src 'none'" in policy and "unsafe" not in policy


def test_other_sites_get_no_permission_to_read_the_api(client):
    for headers in ({"Origin": "https://evil.example"}, {"Origin": "http://127.0.0.1:8211"}):
        reply = client.post("/api/chat", json={"message": "hi"}, headers=headers)
        assert "access-control-allow-origin" not in reply.headers
        preflight = client.options("/api/chat", headers={**headers, "Access-Control-Request-Method": "POST"})
        assert preflight.status_code == 405


@pytest.mark.parametrize("path", ["/chat.html", "/..%2fweb.py", "/web.py", "/docs", "/openapi.json", "/.env", "/static/chat.js"])
def test_nothing_else_is_served(client, path):
    assert client.get(path).status_code == 404


def test_common_headers(client):
    for path in ("/embed", "/widget.js", "/api/about", "/nope"):
        assert client.get(path).headers["x-content-type-options"] == "nosniff"
    assert client.get("/widget.js").headers["content-type"].startswith("text/javascript")


def test_the_page_never_inserts_markup():
    for name in ("chat.ts", "loader.ts"):
        code = re.sub(r"//.*", "", (ROOT / "widget" / "src" / name).read_text())
        assert not re.search(
            r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\b|createContextualFragment|srcdoc|\.href\b", code
        )


@pytest.mark.parametrize(
    "origin", ["*", "https://*.shop.example", "shop.example", "https://shop.example/", "https://a.example; script-src *", "'none'"]
)
def test_an_embed_origin_must_be_exact(origin):
    with pytest.raises(ValueError):
        Settings(embed_origins=(origin,))


def test_settings_from_the_environment(monkeypatch):
    monkeypatch.setenv("EMBED_ORIGINS", "https://a.example, https://b.example")
    monkeypatch.setenv("PORT", "8219")
    monkeypatch.setenv("AGENT_TOKEN", "x" * 24)
    made = from_env()
    assert made.embed_origins == ("https://a.example", "https://b.example") and made.port == 8219
    assert "x" * 24 not in repr(made)
    monkeypatch.setenv("AGENT_TOKEN", "short")
    with pytest.raises(ValueError):
        from_env()


def test_every_setting_is_in_the_example_file():
    documented = set(re.findall(r"^#? ?([A-Z_]+)=", (ROOT / ".env.example").read_text(), re.M))
    code = "".join((ROOT / "supportbot" / f).read_text() for f in ("settings.py", "llm.py"))
    assert set(re.findall(r'(?:text\(|env\.get\(|environ\.get\()"([A-Z_]+)"', code)) <= documented
