"""python -m supportbot [serve | import]"""

from __future__ import annotations

import argparse
import logging
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from .assistant import Assistant
from .embedders import make_embedder
from .library import Library
from .llm import make_llm
from .retrieval import Retriever
from .settings import ROOT, Settings, from_env
from .store import open_store


def build(settings: Settings) -> tuple[Assistant, Library]:
    store = open_store(settings.database_url, settings.data_dir)
    embedder = make_embedder(settings.embedder, settings.models_dir, settings.openai_embedding_model)
    llm = make_llm(settings.llm_provider, settings.anthropic_model, settings.openai_model)
    return Assistant(store, Retriever(store, embedder), llm, settings.brand), Library(store, embedder)


say = partial(print, flush=True)  # shown at once, also when the output goes to a file


class _DemoSite(SimpleHTTPRequestHandler):
    def log_message(self, *args) -> None:
        pass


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
    assistant, library = build(settings)
    report = library.import_folder(settings.articles_dir)
    say(f"Articles: {report.summary()}")
    for name, why in report.failed.items():
        say(f"  not imported: {name}: {why}")
    if command == "import":
        return

    import uvicorn

    from .web import create_app

    site = ThreadingHTTPServer((settings.host, settings.demo_site_port), partial(_DemoSite, directory=str(ROOT / "demo_site")))
    threading.Thread(target=site.serve_forever, daemon=True).start()
    say(f"Model: {assistant.llm.name}   Search: {assistant.retriever.mode}")
    say(f"Open http://{settings.host}:{settings.demo_site_port} for the demo website with the chat window.")
    uvicorn.run(create_app(assistant, settings), host=settings.host, port=settings.port, log_level="warning")


if __name__ == "__main__":
    main()
