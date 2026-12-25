"""Passing a ticket on to the system where the team works.

The ticket is always stored here first. Delivery comes after that, so a help desk that is down costs
nothing but a retry. Two destinations are built in: a signed webhook, which fits any system that can
receive one, and Zendesk.

The Zendesk part follows Zendesk's public API reference and is tested against recorded messages. It
has not been run against a real Zendesk account.
"""

from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import re
import time
import urllib.error
import urllib.request
from typing import Protocol

TIMEOUT = 8.0


class DeliveryError(RuntimeError):
    """The message is shown to staff, so it holds a status and never an address with a secret in it."""


class Destination(Protocol):
    name: str

    def send(self, ticket: dict) -> str:
        """Deliver, and return the number the ticket has over there (or an empty string)."""


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # a redirect would carry the credentials to another address
        return None


_opener = urllib.request.build_opener(_NoRedirects)


def _post(url: str, body: bytes, headers: dict[str, str]) -> bytes:
    request = urllib.request.Request(url, data=body, method="POST", headers={"Content-Type": "application/json", **headers})
    try:
        with _opener.open(request, timeout=TIMEOUT) as response:
            return response.read(1_000_000)
    except urllib.error.HTTPError as error:
        raise DeliveryError(f"The other system answered with status {error.code}") from None
    except (urllib.error.URLError, OSError) as error:
        raise DeliveryError(f"The other system could not be reached ({type(error).__name__})") from None
    except http.client.HTTPException as error:  # it answered, but not with HTTP: a proxy's error page, a cut line
        raise DeliveryError(f"The other system gave an answer that could not be read ({type(error).__name__})") from None


def as_text(ticket: dict) -> str:
    """The ticket as a person reads it: the question first, then what was already tried."""
    lines = [f"Question: {ticket['question']}", ""]
    if ticket.get("contact"):
        lines += [f"Reply to: {ticket['contact']}", ""]
    lines.append("Conversation so far:")
    for turn in ticket["summary"]:
        lines += [f"- Customer: {turn['customer']}", f"  Bot ({turn['outcome']}): {turn['help_desk']}"]
    if ticket["articles_shown"]:
        lines += ["", "Articles the customer has seen: " + ", ".join(a["title"] for a in ticket["articles_shown"])]
    return "\n".join(lines)


class Webhook:
    """Posts the ticket as JSON. The receiver checks X-Signature, an HMAC-SHA256 of "<X-Timestamp>.<body>"."""

    name = "webhook"

    def __init__(self, url: str, secret: str) -> None:
        if not re.match(r"https://|http://(127\.0\.0\.1|localhost)[:/]", url):
            raise ValueError("TICKET_WEBHOOK_URL must start with https://")
        if len(secret) < 16:
            raise ValueError("TICKET_WEBHOOK_SECRET must have at least 16 characters")
        self._url, self._secret = url, secret.encode()

    def send(self, ticket: dict) -> str:
        body = json.dumps(ticket, ensure_ascii=False).encode()
        now = str(int(time.time()))
        signature = hmac.new(self._secret, now.encode() + b"." + body, hashlib.sha256).hexdigest()
        _post(self._url, body, {"X-Timestamp": now, "X-Signature": signature, "X-Ticket": ticket["id"]})
        return ""


class Zendesk:
    """POST /api/v2/tickets with an OAuth access token that has the tickets:write scope."""

    name = "zendesk"

    def __init__(self, subdomain: str, token: str) -> None:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", subdomain) or not token:
            raise ValueError("ZENDESK_SUBDOMAIN is the first part of your Zendesk address, and ZENDESK_TOKEN must be set")
        self._url, self._token = f"https://{subdomain}.zendesk.com/api/v2/tickets", token

    def send(self, ticket: dict) -> str:
        fields: dict = {
            "subject": ticket["question"][:150],
            "comment": {"body": as_text(ticket)},
            "external_id": ticket["id"],
            "tags": ["support-docs-chatbot", ticket["reason"].replace(" ", "_")],
        }
        if ticket.get("contact"):
            fields["requester"] = {"name": ticket["contact"], "email": ticket["contact"]}
        raw = _post(self._url, json.dumps({"ticket": fields}).encode(), {"Authorization": f"Bearer {self._token}"})
        try:
            return str(json.loads(raw)["ticket"]["id"])
        except (ValueError, KeyError, TypeError):
            raise DeliveryError("The other system gave an answer that could not be read") from None


def make_destination(kind: str, *, webhook_url: str, webhook_secret: str, zendesk_subdomain: str, zendesk_token: str) -> Destination | None:
    if kind in ("", "none"):
        return None
    if kind == "webhook":
        return Webhook(webhook_url, webhook_secret)
    if kind == "zendesk":
        return Zendesk(zendesk_subdomain, zendesk_token)
    raise ValueError(f"TICKETS must be none, webhook or zendesk, not {kind!r}")
