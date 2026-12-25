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
    env |= {"READ_PRIVATE_SITES": "on"}  # the help pages it reads are on this computer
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
        self.asked: list[str] = []  # what the page asked the reader, who says yes unless `stay` is set
        self.stay = False
        page.on("dialog", lambda d: (self.asked.append(d.message), d.dismiss() if self.stay else d.accept()))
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
    chat = next(f for f in page.frames if "/embed" in f.url)
    chat.wait_for_selector(".welcome")
    look = chat.evaluate(
        "[getComputedStyle(document.documentElement).getPropertyValue('--pen'), document.querySelector('.welcome').innerText]"
    )
    check(
        "the script tag sets the color, the greeting and the questions",
        look[0] == "#0b6e4f" and "Hi!" in look[1] and "trade a shift" in look[1],
    )
    check(
        "the page takes its own fonts",
        chat.evaluate("document.fonts.ready.then(() => [...document.fonts].some(f => f.status === 'loaded'))"),
    )
    story.shot(page, "welcome")

    chat.evaluate("""() => { window.steps = []; const log = document.querySelector("#log");
        new MutationObserver(() => { const now = log.querySelector(".waiting")?.textContent; if (now && now !== window.steps.at(-1)) window.steps.push(now); })
          .observe(log, { childList: true, subtree: true, characterData: true }); }""")
    check("a monthly refund is 14 days", "within 14 days" in ask(chat, "How long do I have to get a refund on a monthly plan?"))
    steps = chat.evaluate("window.steps")
    check(f"it says what it is doing: {steps}", any("Reading “Refunds on monthly plans”" in s for s in steps))
    story.shot(page, "answer")
    chat.get_by_role("button", name="Yes", exact=True).click()
    check("the customer can say that it helped", chat.locator(".rated").inner_text() == "Good to hear. Thank you.")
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
    check("only the latest answer asks whether it helped", chat.locator(".rating").count() == 1)
    story.shot(page, "outdated-article")
    chat.get_by_role("button", name="No", exact=True).click()
    check("after a No there is a way to a person", "Pass this to a person" in chat.locator(".rated").inner_text())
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
    check("it ended with a person", "1 passed to a person" in page.locator("#main").inner_text())
    first = page.locator(".turn-tools").first
    first.locator("summary").click()
    first.locator(".checked").wait_for()
    check(
        "the answer can be traced: what was found, what it rests on, which figure was compared",
        first.locator(".passages .used").count() >= 1 and "“14 days” is there" in first.locator(".checked").inner_text(),
    )
    story.shot(page, "why")
    first.get_by_role("button", name="Save as a test").click()
    first.locator(".check-form").wait_for()
    check("the test is filled in from the answer", first.get_by_label("It has to say").input_value() == "14 days")
    first.get_by_role("button", name="Save the test").click()
    first.locator(".told").wait_for()

    open_page("Tests")
    page.get_by_role("button", name="Add a test").click()
    page.get_by_label("Question").fill("How far back can an agent approve a refund exception?")
    page.get_by_label("The bot should").select_option("no_answer")
    page.get_by_role("button", name="Save the test").click()
    page.locator(".told").wait_for()
    page.get_by_role("button", name="Run all tests").click()
    page.locator("#main > h1", has_text="All 2 tests pass").wait_for()
    held: list = []
    page.route("**/run", held.append)
    page.get_by_role("button", name="Run all tests").click()
    page.wait_for_function("document.querySelector('.actions .primary').textContent.startsWith('Running 1')")
    open_page("Articles")
    heading = page.locator("#main > h1").inner_text()
    held[0].continue_()
    page.wait_for_timeout(500)
    check("who leaves the page stops the run, and keeps the heading", len(held) == 1 and page.locator("#main > h1").inner_text() == heading)
    page.unroute("**/run")
    open_page("Tests")
    story.shot(page, "tests")
    open_page("Content gaps")
    check("the unanswered question is a gap", "desktop app" in page.locator(".gaps").inner_text())
    story.shot(page, "gaps")

    open_page("Contradictions")
    before = page.locator(".conflict").count()
    story.shot(page, "contradictions")
    pair = page.locator(".conflict", has_text="API basics")
    pair.get_by_role("button", name="Retire the older article").click()
    pair.locator(".confirm strong").wait_for()
    pair.get_by_role("button", name="Retire it").click()
    page.locator(".told").wait_for()
    check(
        "a retired article ends its contradiction",
        page.locator(".conflict").count() == before - 1 and "API basics" not in page.locator(".conflicts").inner_text(),
    )
    page.get_by_role("button", name="Bring it back").click()
    page.locator(".conflict", has_text="API basics").wait_for()
    check("brought back, it contradicts again", page.locator(".conflict").count() == before)
    page.locator(".conflict", has_text="API basics").get_by_role("button", name="Correct the older article").click()
    page.locator(".trial h2").wait_for()
    check("correcting it is prepared and tried out", "It ends the contradiction with" in page.locator(".trial").inner_text())
    story.shot(page, "correction")
    page.get_by_role("button", name="Publish", exact=True).click()
    page.locator(".told", has_text="Published").wait_for()
    open_page("Contradictions")
    check("the corrected article ends its contradiction", page.locator(".conflict").count() == before - 1)

    def open_refunds() -> None:
        open_page("Articles")
        page.fill(".search", "refunds on monthly")
        page.locator(".doc-title").first.click()
        page.locator(".paper .doc").wait_for()

    open_refunds()
    text = page.locator(".editor-text")
    text.fill(text.input_value().replace("within 14 days", "within 21 days"))
    page.locator(".paper", has_text="within 21 days").wait_for()
    held.clear()
    page.route("**/trial", held.append)
    page.get_by_role("button", name="See what changes").click()
    page.locator(".actions", has_text="Asking the bot again").wait_for()
    text.fill(text.input_value().replace("within 21 days", "within 99 days"))
    held[0].continue_()
    page.locator(".trial h2", has_text="The text has changed").wait_for()
    check("a result for another text cannot be published", page.locator(".trial button").count() == 0)
    page.unroute("**/trial")
    text.fill(text.input_value().replace("within 99 days", "within 21 days"))
    page.locator(".paper", has_text="within 21 days").wait_for()
    page.get_by_role("button", name="See what changes").click()
    page.locator(".trial h2", has_text="would break").wait_for()
    trial = page.locator(".trial").inner_text()
    check("a change that breaks a test says so before it is published", "1 test would break" in trial and "Does not say “14 days”" in trial)
    story.shot(page, "trial")
    check("nothing is published yet", "within 14 days" in customer_hears(story))
    page.get_by_role("button", name="Publish anyway").click()
    page.locator(".told").wait_for()
    story.shot(page, "editor")
    check("the date moved with the text", not re.search(r"updated: 2026-09-14", page.locator(".editor-text").input_value()))
    check("the next customer gets the new figure", "within 21 days" in customer_hears(story))

    page.get_by_role("button", name="Earlier versions").click()
    page.locator(".versions li", has_text="Version 1").get_by_role("button", name="Bring this text back").click()
    page.locator(".trial h2", has_text="would").wait_for()
    check("an old text is tried out as well", "Fixes a test" in page.locator(".trial").inner_text())
    page.get_by_role("button", name="Publish", exact=True).click()
    page.locator(".told").wait_for()
    check("and the old figure is back", "within 14 days" in customer_hears(story))

    open_page("Articles")
    page.get_by_role("button", name="Bring in pages or files").click()
    page.fill("#import-address", f"http://127.0.0.1:{SITE}/help/")
    page.get_by_role("button", name="Read the pages").click()
    page.locator(".import-row").first.wait_for()
    found = page.locator(".found").inner_text()
    check("a website is read, without what its readers cannot see", "Referral program" in found and "Hidden text left out" in found)
    page.locator(".import-row", has_text="New in Rosterwren").locator("input").uncheck()
    story.shot(page, "import")
    page.route("**/articles/documents", lambda route: route.fulfill(status=503, json={"detail": "The database is away."}))
    page.get_by_role("button", name="Add 2 articles").click()
    problem = page.locator(".found .problem").inner_text()
    check(
        f"if one article fails, it says which: {problem}",
        "Documents for each employee" in problem and page.locator(".import-row").count() == 2,
    )
    page.unroute("**/articles/documents")
    page.get_by_role("button", name="Add 1 article").click()
    page.locator(".told", has_text="Added 2 articles").wait_for()
    reply = customer_hears(story, "Do you have a referral program?")
    check("and the bot answers from it", "both of you get a credit" in reply and "$500" not in reply)
    word = (ROOT / "tests" / "files" / "gift-cards.docx").read_bytes()
    files = {
        "gift-cards.docx": word,
        "scan.pdf": b"%PDF-1.4 no",
        "Gift cards.md": b"# Gift card rules\n\nA gift card cannot be exchanged for cash.",
    }
    page.set_input_files("#import-files", [{"name": n, "mimeType": "", "buffer": b} for n, b in files.items()])
    page.locator(".import-row", has_text="Gift card rules").wait_for()
    check("a Word file is read, a broken one is named", "1 page or file could not be read" in page.locator(".found").inner_text())
    check("what comes from a file is for staff until somebody says otherwise", page.locator("#import-who").input_value() == "internal")
    page.get_by_role("button", name="Add 2 articles").click()
    page.locator(".told", has_text="Added 2 articles").wait_for()
    check("two files with one name become two articles", True)
    open_page("Articles")
    page.get_by_role("button", name="New article").click()
    page.fill("#article-id", "loyalty-card")
    header = '---\ntitle: "Loyalty card"\naudience: public\nupdated: 2026-12-01\n---\n\n'
    for n in (1, 2):  # the second time it is no longer new, and still has the name that was typed
        text.fill(f"{header}The loyalty card gives {n} free coffees.")
        page.get_by_role("button", name="Publish without checking").click()
        page.locator(".told", has_text=f"Published as version {n}").wait_for()
    check("a new article keeps the name it was given", "2 free coffees" in customer_hears(story, "What does the loyalty card give?"))

    open_page("Answer quality")
    check("the measured results are shown", page.locator(".measured").count() == 2 and "NaN" not in page.locator("#main").inner_text())
    story.shot(page, "quality")
    page.close()

    page = story.page(400, 660)
    page.goto(f"http://127.0.0.1:{APP}/embed#hello=Call%20555%200100&ask=Pay%20here")
    page.locator(".welcome").wait_for()
    check(
        "a greeting in a link that was sent around is not shown",
        "555" not in page.inner_text("body") and "Pay here" not in page.inner_text("body"),
    )
    page.close()


def customer_hears(story: Story, question: str = "How long do I have to get a refund on a monthly plan?") -> str:
    page = story.page(400, 660)
    page.goto(f"http://127.0.0.1:{APP}/embed")
    page.locator(".welcome").wait_for()
    reply = ask(page, question)
    page.close()
    return reply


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

    wanted = {
        "question": f"Is a zorble test? {PAYLOAD}",
        "viewer": "customer",
        "expect": "answer",
        "article": "zorbles",
        "says": [PAYLOAD[:60]],
    }
    test = api("POST", "/api/desk/checks", wanted, TOKENS["ADMIN_TOKEN"])[-1]
    api("POST", f"/api/desk/checks/{test['id']}/run", {}, TOKENS["ADMIN_TOKEN"])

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
        for summary in page.locator("#main details:not(.explain) > summary").all()[:6]:
            summary.click()
        name = label.splitlines()[0]
        if name == "Conversations":
            page.locator(".transcript").first.wait_for()
            page.locator("#main .explain summary").first.click()
        if name in ("Tickets", "Conversations", "Content gaps", "Contradictions", "Articles", "Tests"):
            check(f"the payload is on the page: {name}", "window.hit" in page.locator("#main").inner_text())
        clean(page, name)
    page.locator("#nav button", has_text="Articles").click()
    page.fill(".search", "zorble")
    page.locator(".doc-title").first.click()
    page.locator(".paper .doc").wait_for()
    clean(page, "article editor and preview")
    text = page.locator(".editor-text")
    text.fill(text.input_value().replace(" days", " weeks"))
    page.get_by_role("button", name="See what changes").click()
    page.locator(".comparison").first.wait_for()
    check("the payload is on the page: trying out a change", "window.hit" in page.locator(".trial").inner_text())
    clean(page, "trying out a change")
    page.get_by_role("button", name="Earlier versions").click()
    page.locator(".versions").wait_for()
    clean(page, "earlier versions")
    page.locator("#nav button", has_text="Articles").click()
    page.get_by_role("button", name="Bring in pages or files").click()
    file = (
        f"<title>Wumpus {html.escape(PAYLOAD)}</title><p>A wumpus {html.escape(PAYLOAD)}</p><p hidden>Not seen {html.escape(PAYLOAD)}</p>"
    )
    broken = PAYLOAD.replace("/", "") + ".pdf"
    page.set_input_files(
        "#import-files",
        [{"name": "w.html", "mimeType": "", "buffer": file.encode()}, {"name": broken, "mimeType": "", "buffer": b"no"}],
    )
    page.locator(".import-row").wait_for()
    page.locator(".found summary").click()
    check("the payload is on the page: import", page.locator(".found").inner_text().count("window.hit") >= 3)
    clean(page, "import")
    page.close()


def late_answers(story: Story) -> None:
    """What an independent review found on the staff pages: answers that arrive late, and text lost without a word."""
    page = sign_in(story, TOKENS["ADMIN_TOKEN"])
    held: list = []
    page.route("**/api/desk/conversations*", held.append)
    page.locator('#nav [data-page="conversations"]').click()
    page.wait_for_timeout(300)
    page.locator('#nav [data-page="tickets"]').click()
    page.wait_for_function("/ticket/i.test(document.querySelector('#main > h1')?.textContent ?? '')")
    tickets = page.locator("#main > h1").inner_text()
    check("the slow page was really held back", len(held) == 1)
    [route.continue_() for route in held]
    page.wait_for_timeout(600)
    check("a slow page does not write itself over the page opened after it", page.locator("#main > h1").inner_text() == tickets)
    held.clear()
    page.locator('#nav [data-page="conversations"]').click()
    page.wait_for_timeout(300)
    page.get_by_role("button", name="Sign out").click()
    page.locator("#token").wait_for()
    [route.continue_() for route in held]
    page.wait_for_timeout(600)
    check(
        "an answer that arrives after signing out is not shown", page.locator("#token").count() == 1 and page.locator(".row").count() == 0
    )
    page.unroute("**/api/desk/conversations*")
    page.fill("#token", TOKENS["ADMIN_TOKEN"])
    page.press("#token", "Enter")
    page.locator("#nav").wait_for()

    page.evaluate("location.hash = '#articles/refunds-monthly'")
    page.locator(".editor-text").wait_for()
    page.locator(".editor-text").fill(page.locator(".editor-text").input_value() + "\nA line nobody saved.\n")
    story.stay, story.asked[:] = True, []
    page.locator('#nav [data-page="tickets"]').click()
    page.wait_for_timeout(400)
    check("leaving a changed text asks first", len(story.asked) == 1 and "not been published" in story.asked[0])
    check(
        "and staying keeps the text",
        "A line nobody saved." in page.locator(".editor-text").input_value() and page.url.endswith("#articles/refunds-monthly"),
    )
    page.route("**/api/desk/articles/refunds-monthly/trial", lambda route: route.fulfill(status=401, json={"detail": "Sign in."}))
    page.get_by_role("button", name="See what changes").click()
    page.locator("#token").wait_for()
    page.unroute("**/api/desk/articles/refunds-monthly/trial")
    page.fill("#token", TOKENS["ADMIN_TOKEN"])
    page.press("#token", "Enter")
    page.locator(".editor-text").wait_for()
    check("the text is back after signing in again", "A line nobody saved." in page.locator(".editor-text").input_value())
    saves: list[int] = []
    page.on("response", lambda r: saves.append(r.status) if r.request.method == "PUT" else None)
    page.get_by_role("button", name="Publish without checking").dblclick()
    page.locator(".told").wait_for()
    page.wait_for_timeout(400)
    check("two clicks publish once", saves == [200] and page.locator(".problem").count() == 0)
    story.stay = False
    page.locator('#nav [data-page="tickets"]').click()
    page.locator("#main > h1").wait_for()
    check("a published text is left without a question", len(story.asked) == 1)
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
            late_answers(story)
            # the browser's note on the broken files, on the database that was away, and on the sign-in that ended
            broken = ("status of 422", "status of 503", "status of 401")
            story.errors = [e for e in story.errors if not any(b in e for b in broken)]
            check(f"no errors in the browser {story.errors or ''}", not story.errors)
        finally:
            process.terminate()
            process.wait(10)


if __name__ == "__main__":
    main()
