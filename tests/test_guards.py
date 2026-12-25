"""Limits, personal data, vocabulary, and grouping of unanswered questions."""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from supportbot.__main__ import forget_old
from supportbot.assistant import Assistant
from supportbot.gaps import Asked, group
from supportbot.limits import MAX_CALLERS, Limiter, network
from supportbot.offline import OfflineLLM
from supportbot.redact import redact
from supportbot.retrieval import Retriever
from supportbot.settings import Settings
from supportbot.viewer import CUSTOMER
from supportbot.vocabulary import Vocabulary
from supportbot.web import create_app

from .conftest import VOCABULARY

# --- limits --------------------------------------------------------------------------------------------


def test_a_limit_slides():
    now = [0.0]
    limiter = Limiter(3, 60, clock=lambda: now[0])
    assert [limiter.wait("a") for _ in range(4)] == [0, 0, 0, 60]
    assert limiter.wait("b") == 0  # somebody else is not affected
    now[0] = 59.5
    assert limiter.wait("a") == 1
    now[0] = 60
    assert limiter.wait("a") == 0


def test_a_limit_does_not_grow_without_bound():
    limiter = Limiter(1, 60)
    for n in range(MAX_CALLERS + 500):
        limiter.wait(str(n))
    assert len(limiter._seen) == MAX_CALLERS


@pytest.mark.parametrize("text", ["", "20", "0/60", "20/0", "-1/60", "a/b", "20/60/60", "1e3/5"])
def test_a_limit_must_be_written_properly(text):
    with pytest.raises(ValueError):
        Limiter.parse(text)


def test_too_many_questions_over_http(full_library, make_assistant, settings):
    app = create_app(make_assistant(full_library), full_library, replace(settings, rate_limit="2/60"))
    client = TestClient(app)
    codes = [client.post("/api/chat", json={"message": "refund"}).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    refused = client.post("/api/chat", json={"message": "refund"})
    assert int(refused.headers["retry-after"]) > 0 and "try again" in refused.json()["detail"]


def test_the_daily_cap_counts_everybody(full_library, make_assistant, settings):
    app = create_app(make_assistant(full_library), full_library, replace(settings, daily_limit="2/86400"))
    codes = [TestClient(app, client=(f"10.0.0.{n}", 1)).post("/api/chat", json={"message": "refund"}).status_code for n in range(3)]
    assert codes == [200, 200, 429]


def test_one_address_cannot_use_up_the_day_for_everybody(full_library, make_assistant, settings):
    app = create_app(make_assistant(full_library), full_library, replace(settings, daily_limit="30/86400"))
    greedy = [TestClient(app, client=("10.0.0.1", 1)).post("/api/chat", json={"message": "refund"}).status_code for _ in range(5)]
    assert greedy == [200, 200, 200, 429, 429]
    assert TestClient(app, client=("10.0.0.2", 1)).post("/api/chat", json={"message": "refund"}).status_code == 200
    agent = {"Authorization": f"Bearer {settings.agent_token}"}  # a team shares one office address
    assert TestClient(app, client=("10.0.0.1", 1)).post("/api/chat", json={"message": "refund"}, headers=agent).status_code == 200


@pytest.mark.parametrize(
    "a, b, same",
    [
        ("2001:db8:1:2::1", "2001:db8:1:2:ffff::9", True),
        ("2001:db8:1:2::1", "2001:db8:1:3::1", False),
        ("10.0.0.1", "10.0.0.2", False),
        ("::ffff:10.0.0.1", "10.0.0.1", True),
        ("::ffff:10.0.0.1", "::ffff:10.0.0.2", False),
        ("testclient", "testclient", True),
    ],
)
def test_who_counts_as_one_caller(a, b, same):
    assert (network(a) == network(b)) is same


def test_changing_the_address_within_one_network_does_not_help(full_library, make_assistant, settings):
    app = create_app(make_assistant(full_library), full_library, replace(settings, rate_limit="2/60"))
    codes = [TestClient(app, client=(f"2001:db8::{n}", 1)).post("/api/chat", json={"message": "refund"}).status_code for n in range(1, 4)]
    assert codes == [200, 200, 429]


# --- the size of a request -----------------------------------------------------------------------------


@pytest.fixture(scope="module")
def client(full_library, tmp_path_factory):
    settings = Settings(rate_limit="off", daily_limit="off", admin_token="a" * 24, articles_dir=tmp_path_factory.mktemp("none"))
    bot = Assistant(full_library.store, Retriever(full_library.store, None, VOCABULARY), OfflineLLM(VOCABULARY), "Rosterwren")
    return TestClient(create_app(bot, full_library, settings))


@pytest.mark.parametrize("path, size, status", [("/api/chat", 15_900, 422), ("/api/chat", 16_100, 413), ("/api/desk/import", 15_900, 401),
                                                ("/api/desk/import", 16_100, 413), ("/api/desk/read/file?name=a.pdf", 16_100, 413), ("/api/handoff", 20_000, 413), ("/nowhere", 20_000, 413)])  # fmt: skip
def test_a_large_request_is_refused_unread(client, path, size, status):
    assert client.post(path, content=b"x" * size, headers={"Content-Type": "application/json"}).status_code == status


@pytest.mark.parametrize("path, size, status", [("/api/desk/conflicts/dismiss", 1_400_000, 422), ("/api/desk/conflicts/dismiss", 1_600_000, 413),
                                                ("/api/desk/read/file?name=a.txt", 1_600_000, 422), ("/api/desk/read/file?name=a.txt", 20_000_001, 413),
                                                ("/api/chat", 16_100, 413)])  # fmt: skip
def test_staff_may_send_more(client, path, size, status):
    headers = {"Authorization": f"Bearer {'a' * 24}"}
    assert client.post(path, content=b"x " * (size // 2) + b"x" * (size % 2), headers=headers).status_code == status


def test_the_size_is_counted_when_nobody_announces_it(client):
    sent = []

    def endless():
        while len(sent) < 1000:
            sent.append(1)
            yield b"x" * 10_000

    assert client.post("/api/chat", content=endless()).status_code == 413


def test_the_longest_question_still_fits(client):
    assert client.post("/api/chat", json={"message": "\U0001f600" * 1000}).status_code == 200  # twelve bytes each, as JSON


# --- old conversations ---------------------------------------------------------------------------------


def test_old_conversations_are_deleted_while_the_server_runs(store):
    store.start("old", CUSTOMER, "2020-01-01T00:00:00+00:00")
    store.start("new", CUSTOMER, "2999-01-01T00:00:00+00:00")
    pauses = []
    forget_old(store, 90, pauses.append, times=2)
    assert store.conversation("old", CUSTOMER) is None and store.conversation("new", CUSTOMER) is not None
    assert pauses == [3600, 3600]


def test_a_database_that_is_away_does_not_end_the_clean_up():
    class Away:
        calls = 0

        def forget_before(self, moment):
            self.calls += 1
            raise OSError("gone")

    away = Away()
    forget_old(away, 90, lambda seconds: None, times=3)
    assert away.calls == 3


def test_guessing_tokens_is_slowed_down(full_library, make_assistant, settings):
    client = TestClient(create_app(make_assistant(full_library), full_library, settings))
    codes = [client.get("/api/desk/me", headers={"Authorization": f"Bearer guess-{n}"}).status_code for n in range(11)]
    assert codes == [401] * 10 + [429]
    assert client.get("/api/desk/me", headers={"Authorization": f"Bearer {settings.admin_token}"}).status_code == 429
    assert client.post("/api/chat", json={"message": "refund"}).status_code == 200  # customers behind the same address go on


# --- personal data -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, kind, gone",
    [
        ("write to dana.o'neil+x@mail.example.com please", "email address", "mail.example"),
        ("card 4111 1111 1111 1111 was charged", "card number", "4111"),
        ("card 4111-1111-1111-1111", "card number", "4111"),
        ("5555555555554444", "card number", "5555"),
        ("call me on +1 (555) 010-0199", "phone number", "0199"),
        ("my number is 0171 5550 1234", "phone number", "5550"),
        ("my password is Hunter22", "password or code", "Hunter22"),
        ("Password: s3cret!", "password or code", "s3cret"),
        ("the PIN is 4821", "password or code", "4821"),
        ("My card number is 4111111111111111.", "card number", "4111"),
        ("card 4111 1111 1111 1111. Thanks", "card number", "1111"),
        ("My password is: hunter2!", "password or code", "hunter2"),
        ("password: swordfish", "password or code", "swordfish"),
        ("I think my password is correcthorsebatterystaple, is that too long?", "password or code", "correcthorse"),
        ("cvv 123", "password or code", "123"),
        ("the code you texted me is 482913", "password or code", "482913"),
        ("my verification code: 482913", "password or code", "482913"),
        ("key abcdEFGH1234ijklMNOP5678qrst", "secret key", "abcdEFGH"),
        ("my key is key_51H8xQ2eZvKYlo2C0aBcDeFg9", "secret key", "51H8"),
        ("call 555.010.0199 after five", "phone number", "0199"),
        ("IBAN GB82 WEST 1234 5698 7654 32", "bank account number", "WEST"),
    ],
)
def test_personal_data_is_removed(text, kind, gone):
    clean, found = redact(text)
    assert kind in found and gone not in clean and f"[{kind} removed]" in clean


@pytest.mark.parametrize(
    "text",
    [
        "My password is not working",
        "The password is wrong every time",
        "How long is the PIN? Is it a 6-digit code?",
        "I was charged $1,890 on 2026-09-14 at 08:00",
        "What does error RW-415 mean?",
        "Can we have 1500 texts for 250 people in 2026?",
        "order 1234 5678",
        "How do I reset my password?",
        "A question about the password: how do I change it?",
        "My password is rejected, what now?",
        "The error code is 4031",
        "It costs 12.50 a month",
        "How do I set up two-factor-authentication-2fa on a new phone?",
        "Can I export the shifts from 01.01.2026-31.12.2026 in one file?",
        "We have 1 000 000 000 shifts, is that a problem?",
        "What does error RW-310 mean on build 2026.11.03.1522?",
    ],
)
def test_ordinary_questions_stay_as_they_are(text):
    assert redact(text) == (text, [])


# --- vocabulary ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "question, article",
    [
        ("Is MFA available?", "two-factor"),
        ("How do I get a reimbursement?", "refunds-monthly"),
        ("I need PTO", "request-time-off"),
        ("my card was rejected", "failed-payments"),
        ("Can I trade with a teammate?", "shift-swaps"),
        ("SMS not coming through", "text-messages-missing"),
        ("How do I log out everywhere?", "sign-in-sessions"),
        ("wipe the workspace", "data-retention"),
        ("maximum API calls", "api-limits"),
    ],
)
def test_a_customers_own_words_find_the_article(full_library, question, article):
    """Keywords only, and each question fails without the vocabulary: that shows it is the vocabulary that helps."""

    def found(vocabulary):
        return [h.chunk.article for h in Retriever(full_library.store, None, vocabulary).search(question, CUSTOMER, 3)]

    assert article in found(VOCABULARY) and article not in found(None)


def test_reading_a_vocabulary(tmp_path):
    assert Vocabulary.load(tmp_path / "none.yml").meaning("text message") == {"text", "messag"}
    for bad in ("same: refund", "same: [refund]", "[a, b]", "different: {a: b}"):
        (tmp_path / "v.yml").write_text(bad)
        with pytest.raises(ValueError, match=r"v\.yml"):
            Vocabulary.load(tmp_path / "v.yml")


def test_opposites():
    assert VOCABULARY.exclusive("the monthly plan", "paid once a year")
    assert VOCABULARY.exclusive("The Team plan", "The Business plan")
    assert not VOCABULARY.exclusive("your team can ask", "The Business plan")
    assert not VOCABULARY.exclusive("monthly or annual", "annual")


# --- gaps ----------------------------------------------------------------------------------------------


def test_unanswered_questions_are_grouped_by_subject(full_library):
    weigh = Retriever(full_library.store, None, VOCABULARY)
    questions = [
        "Do you have a desktop app for Windows?", "Is there a desktop app?", "Can I install a desktop app on my Mac?",
        "Can you run payroll for us?", "Do you do payroll in Rosterwren itself?",
        "Can customers book appointments online?", "Do you offer appointment booking?",
        "Do you have a referral program?",
    ]  # fmt: skip
    asked = [Asked(q, f"c{n}", f"2026-01-0{n + 1}") for n, q in enumerate(questions)]
    groups = group(asked, VOCABULARY, weigh.weights(CUSTOMER))
    assert sorted(g.times for g in groups) == [1, 2, 2, 3]
    assert groups[0].times == 3 and all("desktop" in q for q in groups[0].questions) and groups[0].last == "2026-01-03"
    assert group([], VOCABULARY, lambda w: 1) == []


def test_grouping_many_questions_stays_quick(full_library):
    import time

    asked = [Asked(f"question about subject {n % 90} and thing {n % 7}", str(n), "2026-01-01") for n in range(700)]
    started = time.monotonic()
    groups = group(asked, VOCABULARY, lambda w: 1.0)
    assert sum(g.times for g in groups) == 500 and time.monotonic() - started < 10
