"""Figures: the same amount written differently matches, a different amount never does."""

from __future__ import annotations

import pytest

from supportbot.figures import figures, missing


@pytest.mark.parametrize(
    "sentence, source",
    [
        ("within 14 days", "a 14-day period"),
        ("within fourteen days", "within 14 days"),
        ("within 14 calendar days", "within 14 days"),
        ("It costs $1,890.", "Annual price: $1890"),
        ("It costs 29 dollars.", "Price: $29"),
        ("It costs 4 cents.", "$0.04 each"),
        ("It costs $29.00.", "$29"),
        ("99.9 percent uptime", "99.9% uptime"),
        ("from 8 am", "from 08:00"),
        ("until 8:00 PM", "until 20:00 UTC"),
        ("on 14 September 2026", "Updated 2026-09-14"),
        ("on September 14th, 2026", "2026-09-14"),
        ("5-10 business days", "5 to 10 business days"),
        ("60 requests per minute", "you can make 60 requests per minute"),
        ("120 requests per minute", "Team. Requests per minute: 120."),
        ("at least 12 characters", "12-character minimum"),
        ("error RW-415", "RW-415. Meaning: read-only"),
        ("two weeks", "2 weeks"),
        ("the limit is 30", "within 30 days"),
        ("One of your coworkers can take it.", "no figures here"),
    ],
)
def test_supported(sentence, source):
    assert missing(sentence, source) == []


@pytest.mark.parametrize(
    "sentence, source",
    [
        ("within 14 days", "within 140 days"),
        ("within 14 days", "within 30 days of the 14 September"),
        ("within 14 days", "14 seats, and wait some days"[:8]),
        ("within 14 days", "within 14 business days"),
        ("within 2 business hours", "within 2 hours"),
        ("within 14 weeks", "within 14 days"),
        ("It costs $29.", "29 people"),
        ("It costs $29.", "It costs $290."),
        ("It costs $1,890.", "It costs $189."),
        ("99.9% uptime", "99.0% uptime"),
        ("25%", "25 people"),
        ("from 08:00", "from 09:00"),
        ("until 8 pm", "from 08:00"),
        ("on 14 September 2026", "14 October 2026"),
        ("in March 2027", "in March 2026"),
        ("error RW-415", "RW-451"),
        ("TLS 1.2", "TLS 1.3"),
        ("three months", "two months"),
        ("5 to 10 business days", "5 to 7 business days"),
        ("up to 600", "up to 60"),
    ],
)
def test_not_supported(sentence, source):
    assert missing(sentence, source)


def test_every_changed_digit_is_noticed():
    """Take each figure of a real passage and change one digit at a time."""
    source = "You can ask within 14 days. The Team plan costs $1,890 a year, 99.9% uptime, from 08:00, code RW-310, 2026-09-14."
    changed = 0
    for at, char in enumerate(source):
        if char.isdigit():
            for digit in "0123456789":
                if digit != char:
                    assert missing(source[:at] + digit + source[at + 1 :], source), source[:at] + digit + source[at + 1 :]
                    changed += 1
    assert changed == 9 * sum(c.isdigit() for c in source)


def test_reading_is_one_figure_each():
    kinds = [f.kind for f in figures("On 14 May 2026 at 08:00 we charge $79 (10%) for 3 days, code RW-101, 5 people.")]
    assert sorted(kinds) == ["amount", "code", "date", "money", "number", "percent", "time"]


def test_noon_and_midnight():
    """12 pm is noon. Counted like the other hours it came out as midnight of the next day."""
    assert [f.value for f in figures("from 12 pm to 12 am, and from 12:30 am to 1 pm")] == ["12:00", "00:00", "00:30", "13:00"]
