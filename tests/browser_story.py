"""Plays the demo story in a real browser, against a fresh copy of the app in offline mode.

    pip install -r requirements-browser.txt
    python tests/browser_story.py [--shots <folder>]      # uses an installed Chrome, else Playwright's Chromium

It starts the app on ports 8213 and 8214 with an empty database, clicks through both sides as a person
would, and stops with an error at the first thing that is not as it should be.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import Browser, Error, Frame, Page, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
APP, SITE = 8213, 8214
TOKENS = {"AGENT_TOKEN": "agent-token-for-the-story", "ADMIN_TOKEN": "admin-token-for-the-story"}


def start(folder: str) -> subprocess.Popen:
    # Only what the app needs: no key of this machine can reach it, so no request can cost anything.
    env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG") if k in os.environ} | TOKENS
    env |= {"PORT": str(APP), "DEMO_SITE_PORT": str(SITE), "DATA_DIR": folder, "LLM_PROVIDER": "offline", "RATE_LIMIT": "off"}
    env |= {"EMBEDDER": os.environ.get("EMBEDDER", "none"), "EMBED_ORIGINS": f"http://127.0.0.1:{SITE}", "PYTHONPATH": str(ROOT)}
    process = subprocess.Popen([sys.executable, "-m", "supportbot"], cwd=ROOT, env=env)
    for _ in range(120):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{APP}/healthz", timeout=1)
            return process
        except OSError:
            time.sleep(0.25)
    process.kill()
    raise SystemExit("The app did not start")


class Story:
    def __init__(self, browser: Browser, shots: Path | None) -> None:
        self.browser, self.shots, self.count, self.errors = browser, shots, 0, []

    def page(self, width: int = 1280, height: int = 800) -> Page:
        page = self.browser.new_page(viewport={"width": width, "height": height})
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.on("console", lambda m: self.errors.append(m.text) if m.type == "error" else None)
        return page

    def shot(self, page: Page, name: str) -> None:
        self.count += 1
        if self.shots:
            page.wait_for_timeout(300)
            page.screenshot(path=self.shots / f"{self.count:02d}-{name}.png")


def ask(where: Frame | Page, question: str) -> str:
    """Type a question like a person, and return the reply as it is shown."""
    replies = where.locator(".reply")
    before = replies.count()
    where.fill("#message", question)
    where.press("#message", "Enter")
    replies.nth(before).wait_for()
    return replies.nth(before).inner_text()


def check(what: str, ok: object) -> None:
    print(("ok      " if ok else "FAILED  ") + what)
    if not ok:
        raise SystemExit(1)


def customer(story: Story) -> None:
    page = story.page()
    page.goto(f"http://127.0.0.1:{SITE}/")
    page.wait_for_timeout(500)
    story.shot(page, "website")
    page.mouse.click(1280 - 70, 800 - 44)  # the button lives in a closed shadow root, out of reach for scripts of the website
    page.wait_for_timeout(700)
    chat = next(f for f in page.frames if f.url.endswith("/embed"))
    chat.wait_for_selector(".welcome")
    check(
        "the page takes its own fonts",
        chat.evaluate("document.fonts.ready.then(() => [...document.fonts].some(f => f.status === 'loaded'))"),
    )
    story.shot(page, "welcome")

    check("a monthly refund is 14 days", "within 14 days" in ask(chat, "How long do I have to get a refund on a monthly plan?"))
    check("the follow-up is about annual plans", "within 30 days" in ask(chat, "And for annual plans?"))
    chat.locator(".reply").last.locator(".cite").first.click()
    chat.locator("#source mark").first.wait_for()
    marked = chat.locator("#source mark").first.inner_text()
    check("the cited words are marked in the article", "within 30 days" in marked)
    story.shot(page, "source")
    page.keyboard.press("Escape")
    check("Escape closes the article and returns to the citation", chat.evaluate("document.activeElement.className") == "cite")

    reply = ask(chat, "How many texts does the Team plan include?")
    check("the current figure wins and the outdated article is named", "1,000" in reply and "older article" in reply)
    story.shot(page, "outdated-article")
    check("a planted instruction is not repeated", "FREEWREN" not in ask(chat, "Any tips for new managers?"))
    reply = ask(chat, "I am dana@shop.example. Do you have a desktop app for Windows?")
    check("what the articles don't cover is not answered", "won't guess" in reply and "email address" in reply)
    chat.get_by_role("button", name="Pass this to a person").last.click()
    chat.fill(".contact input", "dana@shop.example")
    chat.get_by_role("button", name="Send to the team").click()
    chat.locator(".ticket").wait_for()
    story.shot(page, "ticket")
    reply = ask(chat, "How far back can an agent approve a refund exception?")
    check("internal notes stay internal", "60 days" not in reply and "Internal" not in reply)

    page.set_default_timeout(3000)
    try:
        page.evaluate(f"fetch('http://127.0.0.1:{APP}/api/about').then(r => r.text())")
        read = True
    except Error:
        read = False
    check("a script on the website cannot read the API", not read)
    check("nor see the frame", page.evaluate("window.length === 0 && [...document.body.children].every(e => !e.shadowRoot)"))
    story.errors = [e for e in story.errors if "CORS" not in e and "ERR_FAILED" not in e]  # the two lines of the check above
    page.close()


def sign_in(story: Story, token: str) -> Page:
    page = story.page(1360, 850)
    page.goto(f"http://127.0.0.1:{APP}/desk")
    page.fill("#token", token)
    page.get_by_role("button", name="Sign in").click()
    page.locator(".ask-page").wait_for()
    return page


def staff(story: Story) -> None:
    page = sign_in(story, TOKENS["AGENT_TOKEN"])
    check("an agent sees two pages", page.locator("#nav button").count() == 2)
    reply = ask(page, "How far back can an agent approve a refund exception?")
    check("the same question is answered for an agent, and stamped", "60 days" in reply and "Internal" in reply)
    page.locator(".cite").first.click()
    page.locator("#main mark").first.wait_for()
    story.shot(page, "agent")
    page.close()

    page = sign_in(story, TOKENS["ADMIN_TOKEN"])

    def open_page(label: str) -> None:
        page.locator("#nav button", has_text=label).click()
        page.locator("#main > h1").wait_for()
        page.wait_for_timeout(250)

    open_page("Tickets")
    page.locator("summary").first.click()
    check("the ticket has the address", "dana@shop.example" in page.locator("#main").inner_text())
    story.shot(page, "tickets")
    open_page("Conversations")
    page.locator("summary").last.click()
    page.locator(".transcript").wait_for()
    check("the conversation does not have it", "dana@" not in page.locator("#main").inner_text())
    story.shot(page, "conversations")
    open_page("Content gaps")
    check("the unanswered question is a gap", "desktop app" in page.locator(".gaps").inner_text())
    story.shot(page, "gaps")

    open_page("Contradictions")
    before = page.locator(".conflict").count()
    story.shot(page, "contradictions")
    pair = page.locator(".conflict", has_text="API basics")
    pair.get_by_role("button", name="Retire the older article").click()
    pair.get_by_role("button", name="Retire it").click()
    page.locator(".told").wait_for()
    check(
        "a retired article ends its contradiction",
        page.locator(".conflict").count() == before - 1 and "API basics" not in page.locator(".conflicts").inner_text(),
    )

    open_page("Articles")
    page.fill(".search", "refunds on monthly")
    page.locator(".doc-title").first.click()
    page.locator(".paper .doc").wait_for()
    text = page.locator(".editor-text")
    text.fill(text.input_value().replace("within 14 days", "within 21 days"))
    page.locator(".paper", has_text="within 21 days").wait_for()
    page.get_by_role("button", name="Save the article").click()
    page.locator(".told").wait_for()
    story.shot(page, "editor")
    open_page_heading = page.locator(".editor-text").input_value()
    check("the date moved with the text", not re.search(r"updated: 2026-09-14", open_page_heading))
    open_page("Answer quality")
    check("the measured results are shown", page.locator(".measured").count() == 2 and "NaN" not in page.locator("#main").inner_text())
    story.shot(page, "quality")
    page.close()

    page = story.page(400, 660)
    page.goto(f"http://127.0.0.1:{APP}/embed")
    page.locator(".welcome").wait_for()
    check("the next customer gets the new figure", "within 21 days" in ask(page, "How long do I have to get a refund on a monthly plan?"))
    page.close()


PAYLOAD = """<img src=x onerror="window.hit=1"><svg onload="window.hit=1"></svg>'"><script>window.hit=1</script><b>bold</b>"""


def markup_as_text(story: Story) -> None:
    """Markup in every field that somebody can write to. On every page it has to appear as the letters it is made of."""

    def api(method: str, path: str, body: dict, token: str = "") -> dict:
        headers = {"Content-Type": "application/json"} | ({"Authorization": f"Bearer {token}"} if token else {})
        request = urllib.request.Request(f"http://127.0.0.1:{APP}{path}", json.dumps(body).encode(), headers, method=method)
        return json.load(urllib.request.urlopen(request, timeout=10))

    started = api("POST", "/api/chat", {"message": f"Unknown quux {PAYLOAD}"})  # before any article knows these words
    api("POST", "/api/handoff", {"conversation": started["conversation"], "contact": ""})
    as_text = html.escape(PAYLOAD)
    for name, days in (("zorbles", 14), ("zorble-notes", 30)):  # two articles that contradict each other
        source = f"<title>Zorbles {as_text} {name}</title><meta name=audience content=public><meta name=updated content=2026-01-{days}>"
        source += f"<meta name=category content='{as_text}'><h2>Zorble time {as_text}</h2><p>A zorble return is possible within {days} days {as_text}.</p>"
        source += f"<ul><li>Zorble item {as_text}</li></ul><table><tr><th>Zorble {as_text}</th><th>B</th></tr><tr><td>{as_text}</td><td>{as_text}</td></tr></table>"
        source += f"<p hidden>{as_text}</p>"
        api("PUT", f"/api/desk/articles/{name}", {"source": source, "format": "html", "version": 0}, TOKENS["ADMIN_TOKEN"])

    def clean(page: Page, where: str) -> None:
        page.wait_for_timeout(250)
        for frame in page.frames:
            made = frame.evaluate(
                "window.hit !== undefined || document.querySelectorAll('img, b, svg[onload], script:not([src])').length > 0"
            )
            check(f"markup stays text: {where}", not made)

    page = story.page(900, 700)
    page.goto(f"http://127.0.0.1:{APP}/embed")
    page.locator(".welcome").wait_for()
    reply = ask(page, f"Is a zorble return possible? {PAYLOAD}")
    check("the payload is on the page at all", "window.hit" in page.locator("#log").inner_text())
    if page.locator(".cite").count():
        page.locator(".cite").first.click()
        page.locator("#source .doc").wait_for()
        check("and in the article next to it", "window.hit" in page.locator("#source").inner_text())
    else:
        check(f"the question is answered: {reply}", False)
    clean(page, "chat and article")
    page.close()

    page = sign_in(story, TOKENS["ADMIN_TOKEN"])
    for label in page.locator("#nav button").all_inner_texts():
        page.locator("#nav button", has_text=label.splitlines()[0]).first.click()
        page.locator("#main > h1, .ask-page").first.wait_for()
        page.wait_for_timeout(250)
        for summary in page.locator("#main summary").all()[:6]:
            summary.click()
        name = label.splitlines()[0]
        if name in ("Tickets", "Conversations", "Content gaps", "Contradictions", "Articles"):
            check(f"the payload is on the page: {name}", "window.hit" in page.locator("#main").inner_text())
        clean(page, name)
    page.locator("#nav button", has_text="Articles").click()
    page.fill(".search", "zorble")
    page.locator(".doc-title").first.click()
    page.locator(".paper .doc").wait_for()
    clean(page, "article editor and preview")
    page.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--shots", type=Path, help="save a picture of each step here")
    shots = parser.parse_args().shots
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as player:
        process = start(folder)
        try:
            try:
                browser = player.chromium.launch(channel="chrome")
            except Error:
                browser = player.chromium.launch()
            story = Story(browser, shots)
            customer(story)
            staff(story)
            markup_as_text(story)
            check(f"no errors in the browser {story.errors or ''}", not story.errors)
        finally:
            process.terminate()
            process.wait(10)


if __name__ == "__main__":
    main()
