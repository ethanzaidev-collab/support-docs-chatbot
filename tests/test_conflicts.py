"""Contradicting articles: found when they are about the same thing, and only then."""

from __future__ import annotations

import json

import pytest

from supportbot.conflicts import find, statements
from supportbot.documents import Chunk
from supportbot.retrieval import Retriever
from supportbot.settings import ROOT
from supportbot.viewer import AGENT, CUSTOMER
from supportbot.vocabulary import Vocabulary

VOCABULARY = Vocabulary.load(ROOT / "content" / "vocabulary.yml")
PLANTED = json.loads((ROOT / "eval" / "planted.json").read_text())["conflicts"]


def chunk(article: str, text: str, updated: str = "2026-01-01", title: str = "", heading: str = "", audience: str = "public") -> Chunk:
    return Chunk(f"{article}#x", article, title or article, heading, "x", "c", audience, updated, 1, text)


def test_statements_of_text_and_tables():
    assert statements("One thing. Another thing!\n1. Open Settings. Then close it.") == [
        "One thing.",
        "Another thing!",
        "Open Settings.",
        "Then close it.",
    ]
    assert statements("Team. Price: $79; Staff: 60.") == ["Team. Price: $79", "Team. Staff: 60"]


def test_the_planted_contradictions_are_found_and_nothing_else(full_library):
    """All five outdated articles, no false alarm among 119 articles."""
    found = {(c.older.chunk.article, c.newer.chunk.article) for c in find(full_library.store.chunks(CUSTOMER), VOCABULARY)}
    assert {(p["outdated"], p["current"]) for p in PLANTED} <= found
    assert {older for older, _ in found} == {p["outdated"] for p in PLANTED}


def test_a_contradiction_with_an_internal_article_is_not_known_to_customers(full_library):
    customer = find(full_library.store.chunks(CUSTOMER), VOCABULARY)
    assert not [c for c in customer if "internal" in (c.newer.chunk.audience, c.older.chunk.audience)]
    assert len(find(full_library.store.chunks(AGENT), VOCABULARY)) >= len(customer)


# Written before the detector was run on them. (current statement, outdated statement in other words)
PARAPHRASED = [
    ("An invitation link works for 7 days.", "Invitation links expire after 3 days."),
    ("The link works for 60 minutes and can be used once.", "The password reset link can be used for 24 hours."),
    ("A password needs at least 12 characters.", "Passwords must have 8 characters or more."),
    ("People can clock in up to 10 minutes before the shift starts.", "Staff can clock in 5 minutes before their shift starts."),
    ("Texts above the allowance cost $0.04 each.", "Each text above your allowance costs $0.06."),
    ("Registered nonprofits get 25% off any plan.", "Nonprofits get 15% off every plan."),
    ("You can extend a trial once, by 7 days.", "A trial can be extended once by 14 days."),
    ("A key expires after 365 days.", "API keys expire after 90 days."),
    ("The default radius is 150 meters.", "The geofence has a default radius of 200 meters."),
    ("We make a backup every night and keep it for 35 days.", "Backups are kept for 14 days."),
    ("Restoring a full workspace from a backup costs $150.", "A full restore of a workspace costs $99."),
    ("A single shift can last up to 16 hours.", "A shift can last at most 12 hours."),
    ("On the Business plan we commit to 99.9% uptime in each calendar month.", "The Business plan has a 99.5% uptime commitment."),
    ("One file can hold up to 2,000 rows.", "A CSV file can hold 500 rows."),
    ("Unless your manager has set something else, requests need 14 days' notice.", "Time off requests need 7 days' notice."),
    ("After 8 wrong passwords in a row we lock the account for 30 minutes.", "We lock the account after 5 wrong passwords."),
]
# Same words, different things. None of these is a contradiction.
UNRELATED = [
    ("The free trial lasts 21 days.", "We keep your schedules for 30 days after the trial ends."),
    ("Monthly plans can be refunded within 14 days.", "Annual plans can be refunded within 30 days."),
    ("The Team plan includes 60 staff.", "The Business plan includes 250 staff."),
    ("An invitation link works for 7 days.", "The password link works for 60 minutes."),
    ("The Team plan costs $79 a month.", "The Team plan costs $790 a year."),
    ("You can have up to three billing admins.", "Add up to five email addresses."),
    ("Refunds arrive in 5 to 10 business days.", "You can ask for a refund within 14 days."),
    ("The Team plan includes 60 staff per workspace.", "The Team plan includes 5 locations per workspace."),
    ("Timesheets are kept for 7 years.", "Timesheets can be edited up to 45 days back."),
]  # fmt: skip


def seen(current: str, outdated: str) -> bool:
    noise = [
        chunk(f"n{n}", t)
        for n, t in enumerate(["Open Settings and choose a plan.", "The schedule shows each shift.", "Staff see the app.", "Ask support."])
    ]
    return bool(find([chunk("new", current, "2026-05-01"), chunk("old", outdated, "2024-05-01"), *noise], VOCABULARY))


def test_reworded_contradictions():
    """11 of 16 on the first run, and the detector was not changed afterwards. The README gives this number."""
    assert sum(seen(*pair) for pair in PARAPHRASED) == 11


@pytest.mark.parametrize("pair", UNRELATED)
def test_different_things_are_not_contradictions(pair):
    assert not seen(*pair)


def test_the_current_article_comes_along_when_only_the_outdated_one_is_found(full_library, monkeypatch):
    """A customer who uses the words of the old article must still get the new figure."""
    retriever = Retriever(full_library.store, None, VOCABULARY)
    question = "Texting your team: how many texts you get"
    with monkeypatch.context() as plain:
        plain.setattr(Retriever, "_settle", staticmethod(lambda index, hits: hits))
        assert [h.chunk.article for h in retriever.search(question, CUSTOMER, 1)] == ["texting-your-team-2024"]
    hits = retriever.search(question, CUSTOMER, 1)
    assert any("1,000" in h.chunk.text and h.conflicts for h in hits)
    assert not any("500" in h.chunk.text.replace("5,000", "") for h in hits)
