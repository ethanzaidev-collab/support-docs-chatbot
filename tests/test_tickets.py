"""Delivery of tickets: a real local receiver for the webhook, recorded messages for Zendesk."""

from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

import supportbot.tickets as tickets
from supportbot.tickets import DeliveryError, Webhook, Zendesk, make_destination
from supportbot.viewer import AGENT, CUSTOMER

TICKET = {
    "id": "T-1", "question": "Do you sell gift cards?", "contact": "dana@shop.example", "reason": "not_in_docs",
    "summary": [{"customer": "Do you sell gift cards?", "outcome": "could not answer", "help_desk": "I can't find that."}],
    "articles_shown": [{"article": "refunds", "title": "Refunds"}],
}  # fmt: skip


@pytest.fixture
def receiver():
    """A small HTTP server that records what arrives and answers as the test wants."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers["Content-Length"]))
            server.got.append((self.path, dict(self.headers), body))
            status, headers, reply = server.answer
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(reply)

        def log_message(self, *args) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.got, server.answer = [], (200, {}, b"")
    server.url = f"http://127.0.0.1:{server.server_port}/tickets"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


SECRET = "a-secret-for-the-test"


def test_the_webhook_is_signed(receiver):
    Webhook(receiver.url, SECRET).send(TICKET)
    [(_, headers, body)] = receiver.got
    expected = hmac.new(SECRET.encode(), headers["X-Timestamp"].encode() + b"." + body, hashlib.sha256).hexdigest()
    assert headers["X-Signature"] == expected and json.loads(body) == TICKET


@pytest.mark.parametrize("answer", [(500, {}, b""), (404, {}, b""), (302, {"Location": "/elsewhere"}, b"")])
def test_anything_but_success_is_a_failure(receiver, answer):
    """A redirect is one too: following it would send the ticket to an address nobody configured."""
    receiver.answer = answer
    with pytest.raises(DeliveryError, match=str(answer[0])):
        Webhook(receiver.url, SECRET).send(TICKET)
    assert len(receiver.got) == 1


def test_an_unreachable_receiver_is_a_failure():
    with pytest.raises(DeliveryError, match="could not be reached"):
        Webhook("http://127.0.0.1:9/x", SECRET).send(TICKET)


@pytest.mark.parametrize(
    "url, secret", [("http://shop.example/x", SECRET), ("ftp://x", SECRET), ("", SECRET), ("https://shop.example/x", "short")]
)
def test_a_webhook_needs_https_and_a_real_secret(url, secret):
    with pytest.raises(ValueError):
        Webhook(url, secret)


def test_a_ticket_is_delivered_once_and_a_failure_can_be_retried(receiver, full_library, make_assistant):
    receiver.answer = (503, {}, b"")
    bot = make_assistant(full_library, destination=Webhook(receiver.url, SECRET))
    conversation, _ = bot.ask("Do you sell gift cards?", CUSTOMER)
    ticket, body = bot.hand_off(conversation, CUSTOMER)
    assert bot.store.tickets(AGENT, ticket)[0]["delivery"].startswith("failed") and len(receiver.got) == 1
    assert bot.hand_off(conversation, CUSTOMER)[0] == ticket and len(receiver.got) == 1  # asked twice, sent once
    receiver.answer = (200, {}, b"")
    assert bot.deliver(ticket, body) == "sent:webhook"
    assert bot.store.tickets(AGENT, ticket)[0]["delivery"] == "sent:webhook"


# --- Zendesk, against its published contract -----------------------------------------------------------


@pytest.fixture
def zendesk(monkeypatch):
    sent = []

    def post(url, body, headers):
        sent.append((url, json.loads(body), headers))
        return post.reply

    post.reply = json.dumps({"ticket": {"id": 35436, "url": "https://shop.zendesk.com/api/v2/tickets/35436.json"}}).encode()
    monkeypatch.setattr(tickets, "_post", post)
    return post, sent


def test_zendesk_request(zendesk):
    _, sent = zendesk
    assert Zendesk("shop", "token").send(TICKET) == "35436"
    [(url, body, headers)] = sent
    assert url == "https://shop.zendesk.com/api/v2/tickets" and headers == {"Authorization": "Bearer token"}
    ticket = body["ticket"]
    assert set(body) == {"ticket"} and set(ticket) == {"subject", "comment", "external_id", "tags", "requester"}
    assert ticket["external_id"] == "T-1" and ticket["requester"]["email"] == "dana@shop.example"
    assert "Do you sell gift cards?" in ticket["comment"]["body"] and "html_body" not in ticket["comment"]


def test_zendesk_without_a_contact_names_no_requester(zendesk):
    _, sent = zendesk
    Zendesk("shop", "token").send({**TICKET, "contact": ""})
    assert "requester" not in sent[0][1]["ticket"]


@pytest.mark.parametrize("reply", [b"", b"<html>", b"{}", b"[]", b'{"ticket": null}'])
def test_zendesk_answers_that_make_no_sense(zendesk, reply):
    zendesk[0].reply = reply
    with pytest.raises(DeliveryError):
        Zendesk("shop", "token").send(TICKET)


@pytest.mark.parametrize("subdomain", ["", "shop.zendesk.com", "shop/evil", "Shop", "evil.example#", "-a"])
def test_a_zendesk_subdomain_is_one_word(subdomain):
    with pytest.raises(ValueError):
        Zendesk(subdomain, "token")


def test_choosing_a_destination():
    nothing = {"webhook_url": "", "webhook_secret": "", "zendesk_subdomain": "", "zendesk_token": ""}
    assert make_destination("none", **nothing) is None
    for kind in ("webhook", "zendesk", "email"):
        with pytest.raises(ValueError):
            make_destination(kind, **nothing)


def test_an_answer_that_is_not_http_is_a_failure_and_not_a_crash(monkeypatch, full_library, make_assistant):
    """A proxy's bare error page: the customer got a server error, and the ticket stayed "waiting" for good."""

    def garbage(*args, **kwargs):
        raise http.client.BadStatusLine("<html>502 Bad Gateway</html>")

    monkeypatch.setattr(tickets._opener, "open", garbage)
    bot = make_assistant(full_library, destination=Webhook("https://tickets.example/hook", SECRET))
    conversation, _ = bot.ask("Do you sell gift cards?", CUSTOMER)
    ticket, _ = bot.hand_off(conversation, CUSTOMER)
    assert bot.store.tickets(AGENT, ticket)[0]["delivery"].startswith("failed:")


def test_another_question_brings_the_ticket_up_to_date(receiver, full_library, make_assistant):
    bot = make_assistant(full_library, destination=Webhook(receiver.url, SECRET))
    conversation, _ = bot.ask("Do you sell gift cards?", CUSTOMER)
    ticket, _ = bot.hand_off(conversation, CUSTOMER)
    bot.store.mark_ticket(ticket, status="solved")
    bot.ask("And can I pay with cowrie shells?", CUSTOMER, conversation)
    again, body = bot.hand_off(conversation, CUSTOMER, "ann@shop.example")
    now = bot.store.tickets(AGENT, ticket)[0]
    assert again == ticket and now["status"] == "open" and body["contact"] == "ann@shop.example" and len(body["summary"]) == 2
    assert len(receiver.got) == 2 and bot.hand_off(conversation, CUSTOMER)[0] == ticket and len(receiver.got) == 2
