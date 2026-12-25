"""python -m supportbot [serve | import]"""

from __future__ import annotations

import argparse
import ipaddress
import itertools
import logging
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .assistant import Assistant
from .embedders import make_embedder
from .library import Library
from .llm import make_llm
from .retrieval import Retriever
from .settings import ROOT, Settings, from_env
from .store import Store, open_store
from .tickets import make_destination
from .vocabulary import Vocabulary


def build(settings: Settings) -> tuple[Assistant, Library]:
    store = open_store(settings.database_url, settings.data_dir)
    embedder = make_embedder(settings.embedder, settings.models_dir, settings.openai_embedding_model)
    vocabulary = Vocabulary.load(settings.vocabulary)
    llm = make_llm(settings.llm_provider, settings.anthropic_model, settings.openai_model, vocabulary)
    destination = make_destination(
        settings.tickets,
        webhook_url=settings.ticket_webhook_url,
        webhook_secret=settings.ticket_webhook_secret,
        zendesk_subdomain=settings.zendesk_subdomain,
        zendesk_token=settings.zendesk_token,
    )
    return Assistant(store, Retriever(store, embedder, vocabulary), llm, settings.brand, destination), Library(store, embedder)


def _only_here(host: str) -> bool:
    """Whether only this computer can reach the server."""
    try:
        return host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


say = partial(print, flush=True)  # shown at once, also when the output goes to a file


def demo_site(settings: Settings) -> ThreadingHTTPServer:
    """A stand-in for a client's website, on another port than the app and so another origin for the browser.

    One page with the chat window, and under /help/ a few pages for "Bring in pages or files" to read.
    """
    app, folder = f"http://{settings.host}:{settings.port}".encode(), ROOT / "demo_site"
    pages = {f"/{p.relative_to(folder).as_posix()}": p.read_bytes().replace(b"http://127.0.0.1:8210", app) for p in folder.rglob("*.html")}
    pages |= {name.removesuffix("index.html"): page for name, page in pages.items()}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            page = pages.get(self.path.split("?")[0])
            self.send_response(200 if page else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(page or b"Not here")

        def log_message(self, *args) -> None:
            pass

    return ThreadingHTTPServer((settings.host, settings.demo_site_port), Handler)


def forget_old(store: Store, days: int, pause: Callable[[float], object] = time.sleep, times: int | None = None) -> None:
    """Delete conversations and tickets once they are older than `days`. At start, and every hour after that."""
    rounds = itertools.count() if times is None else range(times)
    for _ in rounds:
        try:
            old = store.forget_before((datetime.now(UTC) - timedelta(days=days)).isoformat(timespec="seconds"))
            if old:
                say(f"Deleted {old} conversations older than {days} days.")
        except Exception:  # a database that is away for a moment must not end the clean-up for good
            logging.getLogger(__name__).exception("Old conversations could not be deleted. Trying again in an hour.")
        pause(3600)


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m supportbot")
    parser.add_argument("command", nargs="?", choices=("serve", "import"), default="serve")
    command = parser.parse_args().command
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    settings = from_env()
    if settings.embedder in ("auto", "local") and not settings.models_dir.exists():
        say("First start: downloading the search model (67 MB) from Hugging Face. Set EMBEDDER=none to skip it.")
    made_up = not settings.agent_token and not settings.admin_token and _only_here(settings.host)
    if made_up:  # a trial on one's own computer: tokens that end with this run
        settings = replace(settings, agent_token=secrets.token_urlsafe(24), admin_token=secrets.token_urlsafe(24), read_private_sites=True)
    assistant, library = build(settings)
    report = library.import_folder(settings.articles_dir)
    say(f"Articles: {report.summary()}")
    for name, why in report.failed.items():
        say(f"  not imported: {name}: {why}")
    if command == "import":
        return
    threading.Thread(target=forget_old, args=(assistant.store, settings.keep_days), daemon=True).start()

    import uvicorn

    from .web import create_app

    if settings.demo_site_port:
        threading.Thread(target=demo_site(settings).serve_forever, daemon=True).start()
    say(f"Model: {assistant.llm.name}   Search: {assistant.retriever.mode}")
    if settings.demo_site_port:
        say(f"Open http://{settings.host}:{settings.demo_site_port} for the demo website with the chat window.")
    say(f"Open http://{settings.host}:{settings.port}/desk for the staff pages.")
    if made_up:
        say(f"  Administrator token for this run: {settings.admin_token}")
        say(f"  Agent token for this run:         {settings.agent_token}")
    uvicorn.run(create_app(assistant, library, settings), host=settings.host, port=settings.port, log_level="warning")


if __name__ == "__main__":
    main()
