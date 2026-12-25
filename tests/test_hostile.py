"""Strings nobody types, in every place that takes a string, on every route. The answer may be an error, never a crash."""

from __future__ import annotations

import json
import random
import socket
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from supportbot.assistant import Assistant
from supportbot.library import Library
from supportbot.offline import OfflineLLM
from supportbot.retrieval import Retriever
from supportbot.settings import Settings
from supportbot.verify import check
from supportbot.viewer import CUSTOMER
from supportbot.web import create_app

from .conftest import ADMIN_TOKEN, BACKENDS, VOCABULARY, ScriptedLLM, drop, open_backend
from .test_verify import HITS

STRINGS = ["\x00", "a\x00b", "\ud800", "\udfff\ud800", "\n", "\u202e", "' OR 1=1 --", "%", "_", "\\", "../../etc/passwd", "$1", "?", "\U0010ffff",
           "a" * 64, "\u0660\u0661", "{}", "<img src=x onerror=alert(1)>", "null", "0", "-1", "1e999", "\x7f", "\ufeff"]  # fmt: skip


@pytest.fixture(scope="module", params=BACKENDS)
def client(request, tmp_path_factory):
    store = open_backend(request.param, tmp_path_factory.mktemp("hostile"))
    library = Library(store, None)
    library.edit("refunds", "---\ntitle: Refunds\nupdated: 2026-01-01\naudience: public\n---\nRefunds take 5 days.\n", "md")
    bot = Assistant(store, Retriever(store, None, VOCABULARY), OfflineLLM(VOCABULARY), "Rosterwren")
    settings = replace(
        Settings(), admin_token=ADMIN_TOKEN, rate_limit="off", daily_limit="off", articles_dir=tmp_path_factory.mktemp("none")
    )
    yield TestClient(create_app(bot, library, settings), raise_server_exceptions=False, headers={"Authorization": f"Bearer {ADMIN_TOKEN}"})
    drop(store)


CHECK = {"question": "How long do refunds take?", "viewer": "customer", "expect": "answer", "article": "", "says": []}


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    look_up = socket.getaddrinfo

    def unknown(host, *more, **named):
        if host in ("localhost", "127.0.0.1", "::1"):  # the test database is asked for by name as well
            return look_up(host, *more, **named)
        raise socket.gaierror("not in a test")

    monkeypatch.setattr("supportbot.crawl.socket.getaddrinfo", unknown)


def bodies(text: str) -> list[tuple[str, str, dict]]:
    article = "---\ntitle: T\nupdated: 2026-01-01\n---\nText.\n"
    return [
        ("POST", "/api/chat", {"message": text}),
        ("POST", "/api/chat", {"message": f"refund {text}"}),
        ("POST", "/api/chat", {"message": "refund", "conversation": text}),
        ("POST", "/api/handoff", {"conversation": text}),
        ("POST", "/api/handoff", {"conversation": "x", "contact": text}),
        ("PATCH", "/api/desk/tickets/T-1", {"status": text}),
        ("POST", "/api/desk/conflicts/dismiss", {"key": text}),
        ("PUT", "/api/desk/articles/new", {"source": text, "version": 0}),
        ("PUT", "/api/desk/articles/new", {"source": article + text, "version": 0}),
        ("PUT", "/api/desk/articles/new", {"source": article.replace("title: T", f"title: {text}"), "version": 0}),
        ("PUT", "/api/desk/articles/new", {"source": article.replace("title: T", f"title: T\ncategory: {text}"), "version": 0}),
        ("PUT", "/api/desk/articles/page", {"source": f"<title>T{text}</title><p style='{text}'>{text}", "format": "html", "version": 0}),
        ("POST", "/api/desk/articles/new/preview", {"source": article + text, "version": 0, "format": "html"}),
        ("POST", "/api/desk/articles/new/preview", {"source": article, "version": 0, "format": text}),
        ("POST", "/api/chat/stream", {"message": f"refund {text}"}),
        ("POST", "/api/feedback", {"conversation": text, "helpful": True}),
        ("POST", "/api/desk/articles/refunds/trial", {"source": article + text, "version": 1}),
        ("POST", "/api/desk/articles/refunds/trial", {"source": text, "version": 1}),
        ("POST", "/api/desk/checks", {**CHECK, "question": text}),
        ("POST", "/api/desk/checks", {**CHECK, "says": [text]}),
        ("POST", "/api/desk/checks", {**CHECK, "article": text}),
        ("POST", "/api/desk/checks", {**CHECK, "expect": text}),
        ("POST", "/api/desk/read/site", {"url": text}),
        ("POST", "/api/desk/read/site", {"url": f"https://shop.example/{text}"}),
        ("POST", "/api/desk/read/site", {"url": f"https://{text}/"}),
    ]


@pytest.mark.parametrize("text", STRINGS, ids=[json.dumps(s) for s in STRINGS])
def test_no_string_in_a_body_breaks_the_server(client, text):
    for method, path, body in bodies(text):
        answer = client.request(method, path, content=json.dumps(body), headers={"Content-Type": "application/json"})
        assert answer.status_code < 500, (method, path, body)
        for line in answer.text.splitlines() if path.endswith("/stream") else [answer.text]:
            json.loads(line)
    for saved in client.get("/api/desk/checks").json():  # what was accepted can be run and removed as well
        assert client.post(f"/api/desk/checks/{saved['id']}/run").status_code == 200, saved
        assert client.delete(f"/api/desk/checks/{saved['id']}").status_code == 200


@pytest.mark.parametrize("text", STRINGS, ids=[json.dumps(s) for s in STRINGS])
def test_no_string_as_a_file_breaks_the_server(client, text):
    raw = text.encode("utf-8", "surrogatepass")
    for name in ("a.md", "a.html", "a.txt", "a.docx", "a.pdf", text):
        for body in (raw, b"<title>T</title><p>" + raw, b"# T\n\n" + raw, b"PK\x03\x04" + raw, b"%PDF-1.7\n" + raw):
            answer = client.post("/api/desk/read/file", params={"name": name.encode("utf-8", "surrogatepass")}, content=body)
            assert answer.status_code < 500, (name, body)
            answer.json()


@pytest.mark.parametrize("text", ["%00", "%ed%a0%80", "%ff", "%0a", "%25", "..%2f..%2f.env", "%27%20OR%201=1", "%E2%80%AE", "a" * 3000])
def test_no_string_in_an_address_breaks_the_server(client, text):
    for method, path in [("GET", "/api/articles/{}"), ("GET", "/api/desk/articles/{}"), ("DELETE", "/api/desk/articles/{}"),
                         ("GET", "/api/desk/conversations/{}"), ("POST", "/api/desk/tickets/{}/send"), ("GET", "/{}"),
                         ("GET", "/api/desk/articles/{}/versions/1"), ("GET", "/api/desk/articles/refunds/versions/{}"),
                         ("DELETE", "/api/desk/checks/{}"), ("POST", "/api/desk/checks/{}/run"), ("POST", "/api/desk/read/file?name={}"),
                         ("GET", "/api/desk/conversations?unanswered={}")]:  # fmt: skip
        assert 400 <= client.request(method, path.format(text)).status_code < 500, (method, path)


@pytest.mark.parametrize(
    "body", ["", "[]", "null", "1", '"x"', "{", '{"message": 1}', '{"message": {"a": 1}}', "[" * 15000, '{"message": "a", "x": 1}', "\xff"]
)
def test_no_shape_of_a_body_breaks_the_server(client, body):
    answer = client.post("/api/chat", content=body.encode("latin-1"), headers={"Content-Type": "application/json"})
    assert 400 <= answer.status_code < 500


def test_an_error_does_not_send_back_what_was_typed(client):
    answer = client.post("/api/chat", json={"message": "my secret " * 200})
    assert answer.status_code == 422 and "secret" not in answer.text and answer.json()["detail"].startswith("message: ")
    answer = client.post("/api/chat", content=b'{"message": "a", "\\ud800": 1}', headers={"Content-Type": "application/json"})
    assert answer.status_code == 422


# --- replies of a model that has gone wrong -------------------------------------------------------------

JUNK = [None, True, -1, 0, 1, 99, 10**400, 1.5, float("nan"), "", "\x00", "\ud800", "1" * 5000, [], {}, [[]], {"text": 1}, [1, 2], "answer", "clarify",
        "<b>", "a@b.example", ["A"] * 50]  # fmt: skip


def damaged(value, pick: random.Random):
    if pick.random() < 0.15:
        return pick.choice(JUNK)
    if isinstance(value, dict):
        return {k: damaged(v, pick) for k, v in value.items() if pick.random() > 0.06}
    return [damaged(v, pick) for v in value] if isinstance(value, list) else value


def test_no_reply_of_a_model_breaks_the_check():
    pick = random.Random(3)
    sentences = [
        {"text": "You can ask for a refund within 14 days of the charge.", "cites": [1]},
        {"text": "The Team plan costs $79.", "cites": [2]},
    ]
    shown = 0
    for _ in range(4000):
        reply = {
            "action": pick.choice(["answer", "clarify", "decline"]),
            "sentences": sentences,
            "question": "Which plan?",
            "options": ["A", "B"],
        }
        raw = json.dumps(damaged(reply, pick))
        done = check(raw[: pick.randrange(len(raw) + 1)] if pick.random() < 0.1 else raw, HITS)
        json.dumps([done.question, done.options, [s.text for s in done.sentences]], ensure_ascii=False).encode()  # can be sent
        assert all(s.cites for s in done.sentences)
        shown += bool(done.sentences)
    assert shown > 300  # the damage is not so heavy that nothing is tested


@pytest.mark.parametrize("raw", ["[" * 200_000, '{"question": "\\ud800"}', '{"question": ' + "9" * 5000 + "}", "", '{"question": ["x"]}'])
def test_a_broken_rewrite_falls_back_to_the_message(full_library, make_assistant, raw):
    good = json.dumps({"action": "decline", "reason": "not_in_docs"})
    llm = ScriptedLLM(good, raw, good)
    bot = make_assistant(full_library, llm)
    conversation, _ = bot.ask("How long is a refund?", CUSTOMER)
    bot.ask("And for annual plans?", CUSTOMER, conversation)
    assert "And for annual plans?" in llm.prompts[-1][1]
