"""Changing an article: what a trial shows beforehand, saved checks, and the way back."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from supportbot.drafts import MAX_RUNS, DraftStore, Remembering, judge
from supportbot.embedders import HashingEmbedder
from supportbot.library import Library
from supportbot.retrieval import Retriever
from supportbot.store import KEEP_VERSIONS, SQLiteStore, StoreError
from supportbot.viewer import ADMIN, AGENT, CUSTOMER
from supportbot.web import create_app

from .conftest import ADMIN_TOKEN, VOCABULARY, ScriptedLLM

HEAD = {"Authorization": f"Bearer {ADMIN_TOKEN}"}


def article(title: str, body: str, updated: str = "2026-01-02", audience: str = "public") -> str:
    return f"---\ntitle: {title}\naudience: {audience}\nupdated: {updated}\n---\n{body}\n"


REFUNDS = article("Refunds", "You can ask for a refund within 14 days of the charge.")


@pytest.fixture
def library(store):
    made = Library(store, HashingEmbedder())
    made.edit("refunds", REFUNDS, "md")
    made.edit("kiosk", article("Kiosk", "The kiosk accepts a PIN with 4 digits."), "md")
    made.edit("notes", article("Notes", "Agents may allow a refund after 60 days.", audience="internal"), "md")
    return made


@pytest.fixture
def client(library, make_assistant, settings):
    return TestClient(create_app(make_assistant(library), library, settings))


def ask(client, message: str, **headers) -> dict:
    return client.post("/api/chat", json={"message": message}, headers=headers).json()


def trial(client, name: str, source: str | None, version: int = 1) -> dict:
    return client.post(f"/api/desk/articles/{name}/trial", json={"source": source, "version": version}, headers=HEAD).json()


def add(client, **check) -> list[dict]:
    done = client.post("/api/desk/checks", json=check, headers=HEAD)
    assert done.status_code == 200, done.text
    return done.json()


# --- the draft is the knowledge base with one article changed -------------------------------------------


@pytest.mark.parametrize("viewer", [CUSTOMER, AGENT, ADMIN])
@pytest.mark.parametrize("audience", ["public", "internal"])
def test_a_draft_searches_exactly_like_the_saved_article(library, tmp_path, viewer, audience):
    """The whole point: a trial must not show something else than what happens after the save."""
    source = article("Refunds", "## Time\n\nYou can ask for a refund within 30 days.\n\n## Way\n\nOpen Billing.", audience=audience)
    from supportbot.documents import parse

    draft = Retriever(DraftStore(library.store, "refunds", parse("refunds", source, "md"), library.embedder), library.embedder, VOCABULARY)
    questions = ["refund within how many days?", "kiosk PIN", "open billing", "allow a refund after 60 days", "nothing"]
    before = [[(h.chunk.id, h.chunk.text, round(h.score, 6)) for h in draft.search(q, viewer)] for q in questions]
    library.edit("refunds", source, "md")
    saved = Retriever(library.store, library.embedder, VOCABULARY)
    assert before == [[(h.chunk.id, h.chunk.text, round(h.score, 6)) for h in saved.search(q, viewer)] for q in questions]


def test_a_draft_without_the_article_is_like_a_retired_one(library):
    draft = Retriever(DraftStore(library.store, "refunds", None, library.embedder), library.embedder, VOCABULARY)
    before = [h.chunk.id for h in draft.search("refund", AGENT)]
    library.store.remove("refunds", retire=True)
    assert before == [h.chunk.id for h in Retriever(library.store, library.embedder, VOCABULARY).search("refund", AGENT)]
    assert "refunds#top" not in before


def test_the_places_of_the_old_text_are_filled_by_other_articles(library):
    """The database returns so many passages and no more. Those of the old text must not use up the places."""
    many = "\n\n".join(f"## Refund {n}\n\nA refund takes {n} days." for n in range(1, 9))
    library.edit("refunds", article("Refunds", many), "md")
    vector = library.embedder.query("A refund takes 3 days")
    assert {i.partition("#")[0] for i, _ in library.store.nearest(vector, CUSTOMER, 3)} == {"refunds"}
    draft = DraftStore(library.store, "refunds", None, library.embedder)
    assert [i.partition("#")[0] for i, _ in draft.nearest(vector, CUSTOMER, 3)] == ["kiosk"]


# --- a trial -------------------------------------------------------------------------------------------


def test_a_trial_shows_what_breaks_and_changes_nothing(client, store):
    add(client, question="refund within how many days?", article="refunds", says=["14 days"])
    ask(client, "Which PIN does the kiosk accept?")
    ask(client, "How long can I ask for a refund?")
    revision = store.revision()
    shown = trial(client, "refunds", REFUNDS.replace("14 days", "41 days"))
    assert store.revision() == revision and store.article("refunds", ADMIN).version == 1
    assert (shown["looked_at"], shown["touched"], shown["not_run"]) == (3, 3, 0)  # with three articles, every question gets them all
    first, second, third = shown["rows"]
    assert "kiosk" in third["question"] and (third["changed"], third["result"]) == ("", "")
    internal = trial(client, "notes", article("Notes", "Agents may allow a refund after 90 days.", audience="internal"))
    assert (internal["looked_at"], internal["touched"], internal["rows"]) == (3, 0, [])  # none of these questions can see it
    assert (first["result"], first["changed"], first["problems"]) == ("breaks", "facts", ["Does not say \u201c14 days\u201d"])
    assert "14 days" in json.dumps(first["before"]) and "41 days" in json.dumps(first["after"])
    assert (second["result"], second["check"], second["changed"]) == ("", None, "facts")
    assert shown["lines"] == [{"old": [["You can ask for a refund within ", False], ["14", True], [" days of the charge.", False]],
                               "new": [["You can ask for a refund within ", False], ["41", True], [" days of the charge.", False]]}]  # fmt: skip


def test_a_trial_says_what_is_fixed_and_what_still_fails(client):
    add(client, question="refund within how many days?", says=["30 days"])
    assert [r["result"] for r in trial(client, "refunds", REFUNDS.replace("14 days", "30 days"))["rows"]] == ["fixed"]
    assert [r["result"] for r in trial(client, "refunds", REFUNDS.replace("14 days", "21 days"))["rows"]] == ["still_fails"]
    assert trial(client, "refunds", REFUNDS)["rows"] == []


def test_a_trial_of_retiring_an_article(client):
    ask(client, "refund within how many days?")
    [row] = trial(client, "refunds", None)["rows"]
    assert (row["before"]["kind"], row["after"]["kind"], row["changed"]) == ("answer", "no_answer", "facts")


def test_a_trial_never_shows_a_customer_question_with_internal_text(client):
    """An internal article that is changed touches the agents' question, not the customer's."""
    ask(client, "allow a refund after 60 days?")
    ask(client, "allow a refund after 60 days?", Authorization=f"Bearer {ADMIN_TOKEN}")
    rows = trial(client, "notes", article("Notes", "Agents may allow a refund after 90 days.", audience="internal"))["rows"]
    assert [r["viewer"] for r in rows] == ["admin"]


def test_a_trial_names_new_contradictions(client):
    clash = article("Money back", "You can ask for a refund within 7 days of the charge.")
    shown = trial(client, "money-back", clash, 0)
    assert [(c["newer"]["says"], c["older"]["says"]) for c in shown["conflicts"]] == [("14 days", "7 days")]
    client.put("/api/desk/articles/money-back", json={"source": clash, "version": 0}, headers=HEAD)
    assert len(trial(client, "money-back", None)["settled"]) == 1


def test_a_trial_of_an_outdated_text_is_refused(client):
    assert client.post("/api/desk/articles/refunds/trial", json={"source": REFUNDS, "version": 9}, headers=HEAD).status_code == 409
    assert client.post("/api/desk/articles/nothing/trial", json={"source": None, "version": 0}, headers=HEAD).status_code == 409
    assert client.post("/api/desk/articles/refunds/trial", json={"source": "x", "version": 1}, headers=HEAD).status_code == 422


def test_a_trial_asks_the_model_only_what_is_new(library, make_assistant, settings):
    llm = ScriptedLLM(json.dumps({"action": "decline", "reason": "not_in_docs"}))
    client = TestClient(create_app(make_assistant(library, llm), library, settings))
    for n in range(MAX_RUNS + 5):
        add(client, question=f"refund number {n}?", expect="no_answer")
    changed = REFUNDS.replace("14 days", "30 days")
    shown = trial(client, "refunds", changed)
    assert (shown["touched"], shown["not_run"], len(shown["rows"]), len(llm.prompts)) == (MAX_RUNS + 5, 5, MAX_RUNS, 2 * MAX_RUNS)
    trial(client, "refunds", changed)
    assert len(llm.prompts) == 2 * MAX_RUNS  # the same trial again costs nothing


def test_trials_and_checks_count_towards_the_daily_limit(library, make_assistant, settings):
    client = TestClient(create_app(make_assistant(library), library, replace(settings, daily_limit="3/86400")))
    made = [add(client, question=f"refund number {n}?")[-1]["id"] for n in range(2)]
    changed = {"source": REFUNDS.replace("14 days", "30 days"), "version": 1}
    assert client.post("/api/desk/articles/refunds/trial", json=changed, headers=HEAD).status_code == 200
    codes = [client.post(f"/api/desk/checks/{c}/run", headers=HEAD).status_code for c in made]
    assert codes == [200, 429]


def test_a_trial_lists_only_contradictions_that_start_or_end(client, library):
    library.edit("old", article("Refunds before", "You can ask for a refund within 30 days of the charge.", updated="2024-01-01"), "md")
    more = trial(client, "refunds", REFUNDS + "\nRefunds go to your card.\n")
    assert (more["conflicts"], more["settled"]) == ([], [])  # there is one, but it was there before
    ended = trial(client, "refunds", REFUNDS.replace("14 days", "30 days"))
    assert ended["conflicts"] == [] and [c["older"]["article"] for c in ended["settled"]] == ["old"]


def test_a_trial_turns_each_question_into_a_vector_once(store, make_assistant, settings):
    """With a search model behind an API, every one of them is a request."""

    class Counting(HashingEmbedder):
        seen: list[str] = []

        def query(self, text):
            Counting.seen.append(text)
            return super().query(text)

        def queries(self, texts):
            Counting.seen += texts
            return super().queries(texts)

    library = Library(store, Counting())
    library.edit("refunds", REFUNDS, "md")
    client = TestClient(create_app(make_assistant(library), library, settings))
    for n in range(6):
        ask(client, f"refund within how many days for parcel {n}?")
    Counting.seen.clear()
    assert len(trial(client, "refunds", REFUNDS.replace("14 days", "41 days"))["rows"]) == 6
    assert len(Counting.seen) == len(set(Counting.seen)) == 6


def test_the_memory_of_a_trial_is_limited():
    llm = ScriptedLLM("{}")
    kept = Remembering(llm, size=3)
    for n in (1, 2, 3, 1, 4, 1):
        kept.complete("s", str(n), {})
    assert len(llm.prompts) == 5  # 1 was pushed out by 4 and is asked again


def test_the_memory_tells_two_kinds_of_request_apart():
    llm = ScriptedLLM("first", "second")
    kept = Remembering(llm)
    assert [kept.complete(system, "the same words", {}) for system in ("rewrite", "answer", "rewrite")] == ["first", "second", "first"]


# --- saved checks --------------------------------------------------------------------------------------


def answer(text: str, article: str = "refunds") -> dict:
    return {"kind": "answer", "sentences": [{"text": text}], "sources": [{"article": article}]}


@pytest.mark.parametrize(
    "reply, problems",
    [
        (answer("Within 14 days, in writing."), 0),
        (answer("Within fourteen days, in writing."), 0),  # the same figure
        (answer("Within 14 weeks, in writing."), 1),
        (answer("Within 14 days."), 1),
        (answer("Within 14 days, in writing.", "other"), 1),
        (answer("Soon.", "other"), 3),
        ({"kind": "no_answer", "message": "x"}, 1),
        ({"kind": "clarify", "message": "x"}, 1),
    ],
)
def test_how_a_check_is_judged(reply, problems):
    check = {"expect": "answer", "article": "refunds", "says": ["14 days", "in writing"]}
    assert len(judge(check, reply)) == problems


def test_checks_are_kept_run_and_removed(client):
    [made] = add(client, question="  refund within\u200b how many days? ", says=["14 days"], article="refunds")
    assert made["question"] == "refund within how many days?" and made["ran"] == ""
    done = client.post(f"/api/desk/checks/{made['id']}/run", headers=HEAD).json()
    assert done["problems"] == [] and done["reply"]["kind"] == "answer" and done["ran"]
    client.put("/api/desk/articles/refunds", json={"source": REFUNDS.replace("14", "21"), "version": 1}, headers=HEAD)
    assert client.post(f"/api/desk/checks/{made['id']}/run", headers=HEAD).json()["problems"] == ["Does not say \u201c14 days\u201d"]
    assert client.get("/api/desk/checks", headers=HEAD).json()[0]["problems"]  # the result is kept
    assert client.delete(f"/api/desk/checks/{made['id']}", headers=HEAD).json() == []
    assert client.post(f"/api/desk/checks/{made['id']}/run", headers=HEAD).status_code == 404


def test_a_check_holds_no_personal_data(client):
    [check] = add(client, question="I am dana@shop.example, how long do refunds take?")
    assert check["question"] == "I am [email address removed], how long do refunds take?"  # as a customer's question would be searched


def test_checks_stay_in_the_order_they_were_added(client):
    for n in range(12):  # all within a second
        add(client, question=f"question {n}")
    assert [c["question"] for c in client.get("/api/desk/checks", headers=HEAD).json()] == [f"question {n}" for n in range(12)]


def test_a_check_as_a_customer_does_not_see_internal_text(client):
    [customer, agent] = [
        add(client, question="allow a refund after 60 days?", viewer=v, expect="answer", says=["60 days"])[-1]
        for v in ("customer", "agent")
    ]
    results = {c["viewer"]: client.post(f"/api/desk/checks/{c['id']}/run", headers=HEAD).json() for c in (customer, agent)}
    assert results["customer"]["problems"] and "60 days" not in json.dumps(results["customer"]["reply"])
    assert results["agent"]["problems"] == []


@pytest.mark.parametrize("bad", [{"question": "x"}, {"question": "long enough", "viewer": "admin"}, {"question": "long enough", "says": ["a"] * 6},
                                 {"question": "long enough", "article": "../x"}, {"question": "long enough", "expect": "maybe"}])  # fmt: skip
def test_a_check_that_makes_no_sense_is_refused(client, bad):
    assert client.post("/api/desk/checks", json=bad, headers=HEAD).status_code == 422


# --- versions ------------------------------------------------------------------------------------------


def test_every_text_is_kept_and_an_old_one_can_come_back(client, store):
    client.put("/api/desk/articles/refunds", json={"source": REFUNDS.replace("14", "41"), "version": 1}, headers=HEAD)
    listed = client.get("/api/desk/articles/refunds/versions", headers=HEAD).json()
    assert [v["version"] for v in listed] == [2, 1] and "source" not in listed[0]
    old = client.get("/api/desk/articles/refunds/versions/1", headers=HEAD).json()
    assert old["source"] == REFUNDS
    client.put("/api/desk/articles/refunds", json={"source": old["source"], "version": 2}, headers=HEAD)
    assert store.article("refunds", ADMIN).source == REFUNDS and store.article("refunds", ADMIN).version == 3
    assert "14 days" in json.dumps(ask(client, "refund within how many days?"))
    assert client.get("/api/desk/articles/refunds/versions/9", headers=HEAD).status_code == 404


def test_a_retired_article_keeps_its_history_and_its_count(client, store):
    client.delete("/api/desk/articles/refunds", headers=HEAD)
    assert [v["version"] for v in client.get("/api/desk/articles/refunds/versions", headers=HEAD).json()] == [1]
    assert client.put("/api/desk/articles/refunds", json={"source": REFUNDS, "version": 0}, headers=HEAD).json()["article"]["version"] == 2


def test_the_history_does_not_grow_without_end(library, store):
    for n in range(KEEP_VERSIONS + 5):
        library.edit("refunds", REFUNDS.replace("14", str(100 + n)), "md")
    kept = store.versions("refunds", ADMIN)
    assert len(kept) == KEEP_VERSIONS and kept[0]["version"] == KEEP_VERSIONS + 6


def test_a_database_from_before_there_was_a_history_opens(tmp_path):
    path = tmp_path / "a.sqlite3"
    library = Library(SQLiteStore(path), None)
    library.edit("refunds", REFUNDS, "md")
    library.store.close()
    with sqlite3.connect(path) as con:
        for table in ("versions", "checks", "feedback"):
            con.execute(f"DROP TABLE {table}")
        con.execute("UPDATE meta SET value = '2' WHERE key = 'schema'")
    again = Library(SQLiteStore(path), None)
    again.edit("refunds", REFUNDS.replace("14", "41"), "md")
    assert [v["version"] for v in again.store.versions("refunds", ADMIN)] == [2, 1]
    assert again.store.versions("refunds", ADMIN)[1]["source"] == REFUNDS
    again.store.close()
    with sqlite3.connect(path) as con:
        con.execute("UPDATE meta SET value = '9' WHERE key = 'schema'")
    with pytest.raises(StoreError):
        SQLiteStore(path)


# --- what customers say about an answer ---------------------------------------------------------------


def test_how_conversations_end(client):
    def end(*helpful, ticket: bool = False, question: str = "refund within how many days?") -> None:
        conversation = ask(client, question)["conversation"]
        for value in helpful:
            assert client.post("/api/feedback", json={"conversation": conversation, "helpful": value}).status_code == 200
        if ticket:
            client.post("/api/handoff", json={"conversation": conversation})

    end(True)
    end(False, True)  # changed their mind
    end(False)
    end(False, ticket=True)
    end()
    end(question="Do you sell gift cards?")
    ask(client, "refund?", Authorization=f"Bearer {ADMIN_TOKEN}")  # staff are not counted
    endings = client.get("/api/desk/conversations", headers=HEAD).json()["endings"]
    assert endings == {"said_yes": 2, "said_no": 1, "passed_on": 1, "left_after_answer": 1, "left_without_answer": 1}


def test_feedback_is_about_an_answer_of_ones_own(client):
    conversation = ask(client, "Do you sell gift cards?")["conversation"]
    assert client.post("/api/feedback", json={"conversation": conversation, "helpful": True}).status_code == 404  # there was no answer
    conversation = ask(client, "refund within how many days?")["conversation"]
    assert client.post("/api/feedback", json={"conversation": conversation, "helpful": True}, headers=HEAD).status_code == 404
    assert client.post("/api/feedback", json={"conversation": "x", "helpful": True}).status_code == 404
    assert client.post("/api/feedback", json={"conversation": conversation, "helpful": "maybe"}).status_code == 422


# --- why an answer is what it is ----------------------------------------------------------------------


def test_the_record_of_an_answer_says_where_it_comes_from(client):
    ask(client, "refund within how many days?")
    ref = client.get("/api/desk/conversations", headers=HEAD).json()["conversations"][0]["ref"]
    why = client.get(f"/api/desk/conversations/{ref}", headers=HEAD).json()[0]["why"]
    assert [(p["title"], p["used"], p["state"]) for p in why["passages"] if p["used"]] == [("Refunds", True, "")]
    assert why["sentences"][0]["figures"] == ["14 days"] == why["suggested"]
    client.put("/api/desk/articles/refunds", json={"source": REFUNDS.replace("14", "21"), "version": 1}, headers=HEAD)
    assert client.get(f"/api/desk/conversations/{ref}", headers=HEAD).json()[0]["why"]["passages"][0]["state"] == "changed"
    client.delete("/api/desk/articles/refunds", headers=HEAD)
    assert client.get(f"/api/desk/conversations/{ref}", headers=HEAD).json()[0]["why"]["passages"][0]["state"] == "gone"


# --- progress -----------------------------------------------------------------------------------------


def lines(client, message: str, **more) -> list[dict]:
    done = client.post("/api/chat/stream", json={"message": message, **more})
    assert done.headers["content-type"].startswith("application/x-ndjson")
    return [json.loads(line) for line in done.text.splitlines()]


def test_the_steps_of_an_answer_arrive_before_it(client):
    *steps, last = lines(client, "refund within how many days?")
    assert [s["step"] for s in steps] == ["search", "read"] and steps[1]["titles"][0] == "Refunds"
    assert last["reply"]["kind"] == "answer" and last["conversation"]
    assert "Notes" not in json.dumps([steps, last])  # an internal title is not named to a customer
    assert client.post("/api/feedback", json={"conversation": last["conversation"], "helpful": True}).status_code == 200


def test_a_second_try_is_announced_without_the_rejected_text(library, make_assistant, settings):
    wrong = json.dumps({"action": "answer", "sentences": [{"text": "You have 99 days for a refund.", "cites": [1]}]})
    right = json.dumps(
        {"action": "answer", "sentences": [{"text": "You can ask for a refund within 14 days of the charge.", "cites": [1]}]}
    )
    client = TestClient(create_app(make_assistant(library, ScriptedLLM(wrong, right)), library, settings))
    got = lines(client, "refund within how many days?")
    assert [g.get("step") for g in got] == ["search", "read", "again", None] and "99 days" not in json.dumps(got)


def test_problems_on_the_way_are_told_in_the_stream(library, make_assistant, settings):
    client = TestClient(create_app(make_assistant(library, ScriptedLLM(RuntimeError("secret detail"))), library, settings))
    assert lines(client, "refund?", conversation="unknown") == [{"status": 404, "detail": "This conversation has ended. Start a new one."}]
    last = lines(client, "refund?")[-1]
    assert last["status"] == 500 and "secret" not in json.dumps(last)
    limited = TestClient(create_app(make_assistant(library), library, replace(settings, rate_limit="1/60")))
    assert [limited.post("/api/chat/stream", json={"message": "refund?"}).status_code for _ in range(2)] == [200, 429]
