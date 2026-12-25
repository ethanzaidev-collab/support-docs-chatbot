"""Import, edits, conversations and tickets, on both databases."""

from __future__ import annotations

import threading
import uuid

import numpy as np
import pytest

from supportbot.embedders import HashingEmbedder
from supportbot.library import Library
from supportbot.retrieval import Retriever
from supportbot.store import Outdated, PostgresStore, Turn
from supportbot.viewer import ADMIN, AGENT, CUSTOMER, Viewer

from .conftest import ARTICLES, PG_DSN, drop


def page(title: str, body: str, audience: str = "public") -> str:
    return f'---\ntitle: "{title}"\naudience: {audience}\nupdated: 2026-01-02\n---\n{body}\n'


@pytest.fixture
def folder(tmp_path):
    made = tmp_path / "articles"
    made.mkdir()
    (made / "refunds.md").write_text(page("Refunds", "## Time\n\nYou have 14 days."))
    (made / "prices.md").write_text(page("Prices", "The plan costs $79."))
    (made / "notes.md").write_text(page("Notes", "Agents may allow 60 days.", "internal"))
    return made


def test_import_reads_only_what_changed(store, folder):
    library = Library(store, HashingEmbedder())
    assert sorted(library.import_folder(folder).added) == ["notes", "prices", "refunds"]
    assert library.import_folder(folder).unchanged == 3
    (folder / "refunds.md").write_text(page("Refunds", "## Time\n\nYou have 21 days."))
    (folder / "prices.md").unlink()
    (folder / "new.md").write_text(page("New", "Hello."))
    report = library.import_folder(folder)
    assert (report.added, report.changed, report.removed, report.unchanged) == (["new"], ["refunds"], ["prices"], 1)
    assert store.article("refunds", CUSTOMER).version == 2


def test_no_old_passage_outlives_an_edit(store, folder):
    library = Library(store, HashingEmbedder())
    library.import_folder(folder)
    retriever = Retriever(store, library.embedder)
    assert "14 days" in retriever.search("refund time", CUSTOMER)[0].chunk.text
    library.edit("refunds", page("Refunds", "## Time\n\nYou have 21 days.\n\n## More\n\nAsk us."), "md")
    for mode in ("keyword", "vector", "hybrid"):
        found = [h.chunk for h in retriever.search("refund time 14 days", CUSTOMER, 50, mode)]
        assert not [c for c in found if "14 days" in c.text]
        assert {c.version for c in found if c.article == "refunds"} == {2}


def test_an_edit_here_survives_the_next_import_until_the_file_changes(store, folder):
    library = Library(store, None)
    library.import_folder(folder)
    library.edit("refunds", page("Refunds", "You have 21 days."), "md")
    assert library.import_folder(folder).changed == []
    assert "21 days" in store.chunks(CUSTOMER)[-1].text
    (folder / "refunds.md").write_text(page("Refunds", "You have 28 days."))
    assert library.import_folder(folder).changed == ["refunds"]


def test_an_article_made_internal_disappears_for_customers(store, folder):
    library = Library(store, HashingEmbedder())
    library.import_folder(folder)
    library.edit("refunds", page("Refunds", "You have 14 days.", "internal"), "md")
    retriever = Retriever(store, library.embedder)
    assert store.article("refunds", CUSTOMER) is None and store.article("refunds", AGENT)
    for mode in ("keyword", "vector", "hybrid"):
        assert "refunds" not in {h.chunk.article for h in retriever.search("refunds 14 days", CUSTOMER, 50, mode)}


def test_a_file_that_cannot_be_read_keeps_its_last_good_version(store, folder):
    library = Library(store, None)
    library.import_folder(folder)
    (folder / "refunds.md").write_text("---\ntitle: Refunds\naudience: publik\nupdated: 2026-01-02\n---\nYou have 21 days.")
    (folder / "prices.md").write_bytes(b"\xff\xfe\x00")
    report = library.import_folder(folder)
    assert set(report.failed) == {"refunds", "prices"} and report.removed == []
    assert store.article("refunds", CUSTOMER).version == 1


def test_a_failed_save_changes_nothing(store, folder):
    library = Library(store, None)
    library.import_folder(folder)
    before = (store.revision(), store.chunks(AGENT))
    bad = HashingEmbedder()
    bad.passages = lambda texts: [object()] * len(texts)
    with pytest.raises(Exception):  # noqa: B017 - which error depends on the database; what matters is the state after it
        Library(store, bad).edit("refunds", page("Refunds", "You have 21 days."), "md")
    assert (store.revision(), store.chunks(AGENT)) == before


def test_changing_the_search_model_recomputes_every_vector(store, folder):
    Library(store, None).import_folder(folder)
    assert store.nearest(HashingEmbedder().query("refunds"), AGENT, 5) == []
    report = Library(store, HashingEmbedder()).import_folder(folder)
    assert report.embedded == len(store.chunks(AGENT)) and report.unchanged == 3
    assert len(store.nearest(HashingEmbedder().query("refunds"), AGENT, 5)) == 3
    assert store.nearest(np.ones(7, np.float32), AGENT, 5) == []  # a vector of another size finds nothing, and does not crash


def test_a_viewer_without_any_audience_sees_nothing(store, folder):
    library = Library(store, HashingEmbedder())
    library.import_folder(folder)
    nobody = Viewer("nobody", ())
    assert store.chunks(nobody) == [] and store.article("refunds", nobody) is None
    assert store.nearest(library.embedder.query("refunds"), nobody, 5) == []


def test_conversations_belong_to_who_started_them(store):
    store.start("c1", AGENT, "2026-01-01")
    store.add_turn("c1", Turn("q", "q", {"kind": "no_answer"}), {}, "2026-01-01")
    assert store.conversation("c1", CUSTOMER) is None and store.conversation("c2", AGENT) is None
    assert [t.question for t in store.conversation("c1", AGENT).turns] == ["q"]


def test_one_ticket_per_conversation_even_when_asked_at_once(store):
    store.start("c1", CUSTOMER, "2026-01-01")
    results, barrier = [], threading.Barrier(8)

    def ask(n: int) -> None:
        barrier.wait()
        results.append(store.open_ticket(f"T-{n}", "c1", {"question": "q"}, "2026-01-01"))

    threads = [threading.Thread(target=ask, args=(n,)) for n in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(results) == 8 and len({r[0] for r in results}) == 1 and sum(r[2] for r in results) == 1  # sent on once
    assert sum(r[2] for r in results) == 1  # exactly one of them opened it, so it is delivered once


def test_both_databases_find_the_same(full_library, tmp_path):
    """PostgreSQL is compared with SQLite: same chunks, same neighbours, same ranking in every mode."""
    if not isinstance(full_library.store, PostgresStore):
        pytest.skip("this is the reference side")
    from supportbot.store import SQLiteStore

    reference = Library(SQLiteStore(tmp_path / "r.sqlite3"), HashingEmbedder())
    reference.import_folder(ARTICLES)
    here, there = Retriever(full_library.store, full_library.embedder), Retriever(reference.store, reference.embedder)
    for viewer in (CUSTOMER, AGENT):
        assert full_library.store.chunks(viewer) == reference.store.chunks(viewer)
        for question in ("refund on an annual plan", "clock in without internet", "api limit", "who may give a discount", "zzz"):
            for mode in ("keyword", "vector", "hybrid"):
                assert [h.chunk.id for h in here.search(question, viewer, 6, mode)] == [
                    h.chunk.id for h in there.search(question, viewer, 6, mode)
                ], (question, mode)


@pytest.mark.parametrize("viewer, allowed", [(CUSTOMER, set()), (AGENT, {"tickets"}), (ADMIN, None)])
def test_the_store_itself_refuses_what_a_viewer_may_not_read(store, viewer, allowed):
    """The routes check the role first. This is the second lock, for a route that forgets."""
    reads = {
        "tickets": lambda: store.tickets(viewer),
        "list_conversations": lambda: store.list_conversations(viewer),
        "read_conversation": lambda: store.read_conversation(viewer, "x"),
        "unanswered": lambda: store.unanswered(viewer),
        "list_articles": lambda: store.list_articles(viewer),
        "totals": lambda: store.totals(viewer),
    }
    for name, read in reads.items():
        if allowed is None or name in allowed:
            read()
        else:
            with pytest.raises(PermissionError):
                read()


def test_old_conversations_are_forgotten_with_everything_that_hangs_on_them(store):
    for name, day in (("old", "2026-01-01"), ("new", "2026-06-01")):
        store.start(name, CUSTOMER, day)
        store.add_turn(name, Turn("q", "q", {"kind": "answer", "sources": [{"article": "a"}]}), {}, day)
        store.open_ticket(f"T-{name}", name, {}, day)
    store.mark_ticket("T-old", status="solved")
    assert store.forget_before("2026-03-01") == 1
    assert store.conversation("old", CUSTOMER) is None and store.conversation("new", CUSTOMER)
    with store._transaction() as run:
        assert [run(f"SELECT COUNT(*) FROM {table}")[0][0] for table in ("conversations", "turns", "cited", "tickets")] == [1, 1, 1, 1]


def test_nobody_who_waits_for_a_person_is_forgotten(store):
    """A copy of a ticket that went to another system is no reason to keep anything: it is never closed here."""
    states = {"here": "local", "failed": "failed:status 500", "waiting": "waiting", "there": "sent:zendesk:42", "webhook": "sent:webhook"}
    for name, delivery in states.items():
        store.start(name, CUSTOMER, "2026-01-01")
        store.add_turn(name, Turn("q", "q", {"kind": "no_answer", "reason": "not_in_docs"}), {}, "2026-01-01")
        store.open_ticket(f"T-{name}", name, {}, "2026-01-01", delivery)
    assert store.forget_before("2026-03-01") == 2
    assert {t["id"] for t in store.tickets(AGENT)} == {"T-here", "T-failed", "T-waiting"}
    store.mark_ticket("T-here", status="solved")
    assert store.forget_before("2026-03-01") == 1 and store.conversation("here", CUSTOMER) is None


def test_open_tickets_come_first_however_old_they_are(store):
    for day in (1, 2, 3):
        store.start(f"c{day}", CUSTOMER, "2026-01-01")
        store.open_ticket(f"T-{day}", f"c{day}", {}, f"2026-01-0{day}")
    store.mark_ticket("T-2", status="solved")
    store.mark_ticket("T-3", status="solved")
    assert [t["id"] for t in store.tickets(AGENT)] == ["T-1", "T-3", "T-2"]


def test_people_who_save_one_article_at_once_get_an_answer_each(store):
    """One of them wins each round. The others are told that the article has changed; nobody sees a database error."""
    library = Library(store, None)

    def source(n: int) -> str:
        return f"---\ntitle: T\nupdated: 2026-01-01\n---\n## A\n\nText {n}.\n\n## B\n\nMore {n}.\n"

    library.edit("a", source(0), "md")
    results: list[object] = []

    def save(n: int) -> None:
        for _ in range(15):
            version = store.article("a", ADMIN).version
            try:
                results.append(library.edit("a", source(n), "md", version).version)
            except Outdated:
                results.append("outdated")
            except Exception as error:
                results.append(error)

    threads = [threading.Thread(target=save, args=(n,)) for n in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    versions = [r for r in results if isinstance(r, int)]
    assert len(results) == 60 and not [r for r in results if isinstance(r, Exception)]
    assert len(versions) == len(set(versions)) and store.article("a", ADMIN).version == max(versions) == len(versions) + 1
    texts = {c.text for c in store.chunks(ADMIN)}
    assert len(texts) == 2 and len({t.split()[-1] for t in texts}) == 1  # both passages come from the same save


def test_an_edited_article_that_was_retired_and_brought_back_keeps_its_edit(store, folder):
    """The folder is read at every start. Its older text must not come back that way."""
    library = Library(store, None)
    library.import_folder(folder)
    library.edit("refunds", page("Refunds", "You have 21 days."), "md", 1)
    store.remove("refunds", retire=True)
    assert library.import_folder(folder).added == []
    library.edit("refunds", store.versions("refunds", ADMIN)[0]["source"], "md", 0)
    assert library.import_folder(folder).unchanged == 3 and "21 days" in store.article("refunds", ADMIN).source


def test_a_retired_text_from_before_the_history_can_be_brought_back(store, folder):
    Library(store, None).import_folder(folder)
    with store._transaction(write=True) as run:
        run("DELETE FROM versions")
    store.remove("refunds", retire=True)
    [kept] = store.versions("refunds", ADMIN)
    assert kept["version"] == 1 and "14 days" in kept["source"]


def test_a_lost_connection_is_replaced(store):
    if not isinstance(store, PostgresStore):
        pytest.skip("only a server can go away")
    import psycopg

    def cut() -> None:
        with store._transaction() as run:
            number = run("SELECT pg_backend_pid()")[0][0]
        with psycopg.connect(store.dsn, autocommit=True) as other:
            other.execute("SELECT pg_terminate_backend(%s)", (number,))

    cut()
    with pytest.raises(psycopg.OperationalError):  # it was used a moment ago, so nobody looked first
        store.revision()
    assert store.revision() == 0
    cut()
    store._idle.queue[:] = [(con, used - 60) for con, used in store._idle.queue]  # after a quiet minute it is asked before it is used
    assert store.revision() == 0


def test_many_threads_share_a_few_connections(store):
    if not isinstance(store, PostgresStore):
        pytest.skip("SQLite is a file, not a server with a limit")
    import psycopg

    most = [0]

    def work() -> None:
        for _ in range(15):
            with store._transaction() as run:
                most[0] = max(
                    most[0], run("SELECT COUNT(*) FROM pg_stat_activity WHERE application_name = ?", (f"supportbot {store.schema}",))[0][0]
                )

    threads = [threading.Thread(target=work) for _ in range(40)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert 2 <= most[0] <= 10 and store._idle.qsize() == most[0]
    store.close()
    with psycopg.connect(store.dsn, autocommit=True) as other:
        assert (
            other.execute("SELECT COUNT(*) FROM pg_stat_activity WHERE application_name = %s", (f"supportbot {store.schema}",)).fetchone()[
                0
            ]
            == 0
        )


def test_a_ticket_follows_the_conversation(store):
    """A second "pass this to a person" was dropped without a word, also when the first ticket had been solved."""
    store.start("c1", CUSTOMER, "2026-01-01")
    ticket, _, send = store.open_ticket("T-1", "c1", {"question": "first", "contact": ""}, "2026-01-01")
    assert send and store.open_ticket("T-2", "c1", {"question": "first", "contact": ""}, "2026-01-02") == (
        ticket,
        {"question": "first", "contact": ""},
        False,
    )
    store.mark_ticket(ticket, status="solved", delivery="sent:webhook")
    again = store.open_ticket("T-3", "c1", {"question": "second", "contact": "ann@shop.example"}, "2026-01-03", "waiting")
    assert again == (ticket, {"question": "second", "contact": "ann@shop.example"}, True)
    now = store.tickets(AGENT, ticket)[0]
    assert (now["status"], now["delivery"], now["question"], now["contact"]) == ("open", "waiting", "second", "ann@shop.example")
    kept = store.open_ticket("T-4", "c1", {"question": "third", "contact": ""}, "2026-01-04")
    assert kept[1]["contact"] == "ann@shop.example"  # the address given earlier stays


def test_a_ticket_is_sent_by_one_person_at_a_time(store):
    store.start("c1", CUSTOMER, "2026-01-01")
    ticket, _, _ = store.open_ticket("T-1", "c1", {"question": "q"}, "2026-01-01", "failed:timeout")
    assert store.claim_ticket(ticket, "2026-01-01T10:00:00+00:00", "2026-01-01T09:59:00+00:00")
    assert not store.claim_ticket(ticket, "2026-01-01T10:00:05+00:00", "2026-01-01T09:59:05+00:00")
    assert store.claim_ticket(ticket, "2026-01-01T10:02:00+00:00", "2026-01-01T10:01:00+00:00")  # the first sender never finished
    store.mark_ticket(ticket, delivery="sent:webhook")
    assert not store.claim_ticket(ticket, "2026-01-01T10:05:00+00:00", "2026-01-01T10:04:00+00:00")


@pytest.mark.skipif(not PG_DSN, reason="SUPPORTBOT_TEST_PG_DSN is not set")
def test_several_copies_can_start_on_a_new_database_at_once():
    schema, made, failed = f"t_{uuid.uuid4().hex[:12]}", [], []

    def start() -> None:
        try:
            made.append(PostgresStore(PG_DSN, schema=schema))
        except Exception as error:
            failed.append(error)

    threads = [threading.Thread(target=start) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    try:
        assert not failed and len(made) == 6
    finally:
        for store in made[1:]:
            store.close()
        if made:
            drop(made[0])


def test_a_search_model_that_is_away_is_one_kind_of_error(store):
    """Saving an article then gave a bare server error. Now the page can say what is wrong."""
    from supportbot.library import SearchModelDown

    class Away(HashingEmbedder):
        def passages(self, texts):
            raise ConnectionError("no route to host")

    with pytest.raises(SearchModelDown):
        Library(store, Away()).edit("a", "---\ntitle: A\naudience: public\nupdated: 2026-01-01\n---\nText.\n", "md")
    assert store.article("a", ADMIN) is None
