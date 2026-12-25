"""Record the demo: start a fresh copy of the app, drive it in Chrome, save every frame the browser paints, with timings.

    python tools/demo/record.py <folder> [--offline]

It needs `playwright` and an installed Chrome, and takes the model from .env like the app does. With --offline the
stand-in answers instead, to rehearse. The app runs in the project's own environment (.venv) on ports 8210 and 8211.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.async_api import Frame, Page, async_playwright

ROOT = Path(__file__).resolve().parents[2]
PYTHON = ROOT / ".venv" / "bin" / "python"
APP, SITE = "http://127.0.0.1:8210", "http://127.0.0.1:8211"
TOKENS = {"AGENT_TOKEN": "agent-token-for-the-video", "ADMIN_TOKEN": "admin-token-for-the-video"}
SERVE = os.environ.get("DEMO_SERVE", "-m supportbot").split()  # another way to start the app, with a model that is no setting of it
BAR = 64  # height of the caption, in CSS pixels
# The number on the end card is the one the portfolio entry states, so that the two cannot drift apart.
_COUNTED = re.search(r"([\d,]+) automated tests", (ROOT / "docs" / "upwork_portfolio_entry.md").read_text(encoding="utf-8"))
TESTS = os.environ.get("DEMO_TESTS") or (_COUNTED[1] if _COUNTED else "")

STYLE = """
#demo-caption { position: fixed; inset: 0 0 auto 0; height: BARpx; display: flex; align-items: center; justify-content: center; padding: 0 32px;
  background: #1c2035; color: #c9cddd; font: 400 21px/1.3 "Schibsted Grotesk", system-ui, sans-serif; text-align: center; z-index: 2147483600; }
#demo-caption span { transition: opacity .2s; }
#demo-caption b { color: #fff; font-weight: 600; }
#demo-pointer { position: fixed; left: 0; top: 0; width: 22px; height: 22px; margin: -2px 0 0 -3px; z-index: 2147483640; pointer-events: none; transition: transform .55s cubic-bezier(.3,.1,.2,1); }
body:not(.desk) { padding-top: BARpx; }
.desk.signed-in { height: calc(100vh - BARpx) !important; margin-top: BARpx; }
.ask-page > .chat, .ask-page > .source { height: calc(100vh - BARpx) !important; }
#demo-card { position: fixed; inset: 0; z-index: 2147483645; display: flex; flex-direction: column; align-items: flex-start; justify-content: center; padding: 0 170px;
  background: #fff; color: #1c2035; font-family: "Schibsted Grotesk", system-ui, sans-serif; opacity: 0; transition: opacity .5s; }
#demo-card h1 { margin: 0 0 8px; font-size: 62px; font-weight: 700; letter-spacing: -.03em; }
#demo-card p { margin: 0; font-size: 23px; }
#demo-card .lead { margin-bottom: 32px; color: #5a6078; }
#demo-card ul { width: 100%; margin: 0 0 34px; padding: 0; list-style: none; border-top: 1px solid #d5d9e6; }
#demo-card li { padding: 13px 0; border-bottom: 1px solid #d5d9e6; font-size: 23px; }
#demo-card mark { background: #ffe04a; color: inherit; }
#demo-card .link { color: inherit; font-size: 25px; font-weight: 600; text-decoration: none; }
#demo-card .small { margin-top: 12px; color: #5a6078; font-size: 17px; }
""".replace("BARpx", f"{BAR}px")

# A style sheet made by a script is allowed by the app's Content-Security-Policy, an added <style> is not.
DRESS = """(css) => { if (document.getElementById('demo-caption')) return; // this tab was on the screen before
  const sheet = new CSSStyleSheet(); sheet.replaceSync(css); document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
  const bar = document.createElement('div'); bar.id = 'demo-caption'; document.documentElement.append(bar);
  const ns = 'http://www.w3.org/2000/svg', svg = document.createElementNS(ns, 'svg'), arrow = document.createElementNS(ns, 'path');
  svg.id = 'demo-pointer'; svg.setAttribute('viewBox', '0 0 22 22'); arrow.setAttribute('d', 'M3 2l0 15 4-3.6 2.7 6 2.7-1.2-2.7-5.8 5.6-.4z');
  arrow.setAttribute('fill', '#111'); arrow.setAttribute('stroke', '#fff'); arrow.setAttribute('stroke-width', '1.4'); svg.append(arrow); document.documentElement.append(svg); }"""

FONT = """async (data) => { const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
  document.fonts.add(await new FontFace('Schibsted Grotesk', bytes, { weight: '400 900' }).load()); }"""


class Film:
    """What is on the screen now, and every frame so far."""

    def __init__(self, folder: Path, context) -> None:
        self.folder, self.context = folder, context
        self.frames: list[dict] = []
        self.marks: list[dict] = []
        self.notes: list[dict] = []
        self.shots: dict[str, float] = {}
        self.page: Page | None = None
        self.cdp = None
        self.words = ""
        self.at = (900.0, 420.0)

    async def show(self, page: Page) -> None:
        """Cut to another tab."""
        if self.cdp:
            await self.cdp.send("Page.stopScreencast")
        await page.evaluate(DRESS, STYLE)
        await page.evaluate(FONT, base64.b64encode((ROOT / "supportbot" / "static" / "schibsted-grotesk.woff2").read_bytes()).decode())
        self.page = page
        await self._pointer(*self.at)
        await page.evaluate("(html) => { document.getElementById('demo-caption').innerHTML = `<span>${html}</span>`; }", self.words)
        await page.bring_to_front()
        self.cdp = await self.context.new_cdp_session(page)
        self.cdp.on("Page.screencastFrame", lambda e, cdp=self.cdp: asyncio.ensure_future(self._keep(e, cdp)))
        # Every frame: with every second one, a change that takes a single frame can be left out until the next one.
        await self.cdp.send(
            "Page.startScreencast", {"format": "jpeg", "quality": 92, "maxWidth": 2000, "maxHeight": 1200, "everyNthFrame": 1}
        )

    async def _keep(self, event: dict, cdp) -> None:
        name = f"{len(self.frames):06d}.jpg"
        self.frames.append({"file": name, "t": time.time()})
        (self.folder / "frames" / name).write_bytes(base64.b64decode(event["data"]))
        with contextlib.suppress(Exception):  # the tab may have been left in the meantime
            await cdp.send("Page.screencastFrameAck", {"sessionId": event["sessionId"]})

    async def _pointer(self, x: float, y: float) -> None:
        self.at = (x, y)
        await self.page.evaluate(
            "([x, y]) => { document.getElementById('demo-pointer').style.transform = `translate(${x}px, ${y}px)`; }", [x, y]
        )

    async def caption(self, html: str) -> None:
        self.words = html
        await self.page.evaluate(
            """(html) => { const words = document.querySelector('#demo-caption span'); words.style.opacity = 0;
               setTimeout(() => { words.innerHTML = html; words.style.opacity = 1; }, 200); }""",
            html,
        )
        await self.pause(0.35)

    async def pause(self, seconds: float) -> None:
        await self.page.wait_for_timeout(int(seconds * 1000))

    async def still(self, name: str) -> None:
        self.shots[name] = time.time()

    async def click_at(self, x: float, y: float) -> None:
        await self._pointer(x, y)
        await self.pause(0.65)
        await self.page.mouse.click(x, y)

    async def click(self, target) -> None:
        await target.scroll_into_view_if_needed()
        box = await target.bounding_box()
        await self.click_at(box["x"] + min(box["width"] / 2, 120), box["y"] + box["height"] / 2)

    async def waiting(self, what: str, done) -> None:
        """Wait for the model. build.py cuts this stretch short."""
        started = time.time()
        await done
        self.marks.append({"from": started + 0.9, "to": time.time() - 0.1, "question": what})

    async def ask(self, where: Frame | Page, text: str) -> str:
        replies = where.locator(".reply")
        before = await replies.count()
        box = where.locator("#message")
        await box.click()
        await box.press_sequentially(text, delay=26)
        await self.pause(0.35)
        await box.press("Enter")
        started = time.time()
        await self.waiting(text, replies.nth(before).wait_for(timeout=120_000))
        await self.pause(0.6)
        answer = await replies.nth(before).inner_text()
        self.notes.append({"question": text, "seconds": round(time.time() - started - 0.6, 1), "answer": answer})
        return answer


def start(folder: str, offline: bool) -> subprocess.Popen:
    env = (
        dict(os.environ)
        | TOKENS
        | {"PORT": "8210", "DEMO_SITE_PORT": "8211", "DATA_DIR": folder, "RATE_LIMIT": "off", "READ_PRIVATE_SITES": "on"}
    )
    if offline:
        env["LLM_PROVIDER"] = "offline"
    subprocess.run([PYTHON, "scripts/demo_traffic.py"], cwd=ROOT, env=env, check=True)
    process = subprocess.Popen([PYTHON, *SERVE], cwd=ROOT, env=env)
    for _ in range(120):
        try:
            urllib.request.urlopen(f"{APP}/healthz", timeout=1)
            return process
        except OSError:
            time.sleep(0.25)
    process.kill()
    raise SystemExit("The app did not start")


async def story(film: Film, model: str) -> None:
    async def desk(token: str, page: str = "ask") -> Page:
        tab = await film.context.new_page()
        await tab.add_init_script(f"sessionStorage.setItem('supportbot.token', '{token}')")
        await tab.goto(f"{APP}/desk#{page}", wait_until="networkidle")
        await tab.locator("#nav button").first.wait_for()
        return tab

    async def website() -> Page:
        tab = await film.context.new_page()
        await tab.goto(SITE, wait_until="networkidle")
        return tab

    async def open_chat(page: Page) -> Frame:
        width, height = await page.evaluate("[innerWidth, innerHeight]")
        await film.click_at(width - 80, height - 44)  # the button is in a closed shadow root, out of reach for scripts
        for _ in range(50):
            chat = next((f for f in page.frames if "/embed" in f.url), None)
            if chat and await chat.locator(".welcome").count():
                return chat
            await film.pause(0.1)
        raise SystemExit("The chat did not open")

    film.words = "<b>Support Docs Chatbot</b>: answers customers from your own help articles, and shows the proof"
    site = await website()
    await film.show(site)
    await film.pause(3.2)
    chat = await open_chat(site)
    await film.pause(0.9)

    await film.caption("A customer asks. Every sentence of the answer <b>names the article it rests on</b>.")
    await film.ask(chat, "How long do I have to get a refund on a monthly plan?")
    await film.pause(2.2)
    await film.caption("One click opens the article, with <b>the words the answer was checked against</b>.")
    await film.click(chat.locator(".cite").first)
    await chat.locator("#source mark").first.wait_for()
    await film.pause(3.0)
    await film.still("source")
    await film.pause(0.4)
    await site.keyboard.press("Escape")
    await film.pause(0.4)

    await film.caption("Follow-ups keep the context. An <b>outdated article</b> says something else, and the customer is told.")
    await film.ask(chat, "And for annual plans?")
    await film.pause(4.4)

    await film.caption("Somebody planted <b>an order to the bot</b> in this article: advertise a made-up discount code. It is ignored.")
    await film.ask(chat, "Any tips for new managers?")
    await film.pause(4.0)

    await film.caption("Not in the articles: it <b>won't guess</b>. A person gets the question, with what was tried so far.")
    await film.ask(chat, "Do you have a desktop app for Windows?")
    await film.pause(1.2)
    await film.click(chat.get_by_role("button", name="Pass this to a person").last)
    await film.pause(0.4)
    await chat.locator(".contact input").press_sequentially("dana@shop.example", delay=26)
    await film.click(chat.get_by_role("button", name="Send to the team"))
    await chat.locator(".ticket").wait_for()
    await film.pause(1.8)

    question = "How far back can an agent approve a refund exception?"
    await film.caption("This answer is in an internal note. <b>A customer never gets it</b>: the search leaves it out, not the prompt.")
    await film.ask(chat, question)
    await film.pause(2.4)
    agent = await desk(TOKENS["AGENT_TOKEN"])
    film.words = "The same question from <b>a support agent</b>, answered and marked as internal."
    await film.show(agent)
    await film.pause(0.6)
    await film.ask(agent, question)
    await film.pause(1.0)
    await film.click(agent.locator(".cite").first)
    await film.pause(2.8)

    admin = await desk(TOKENS["ADMIN_TOKEN"], "articles/refunds-monthly")
    await admin.locator(".paper .doc").wait_for()
    film.words = "The policy changes. Before an edit goes live, <b>saved tests and recent questions are asked again</b>."
    await film.show(admin)
    await film.pause(0.8)
    text = admin.locator(".editor-text")
    await text.click()
    await admin.evaluate(
        """() => { const t = document.querySelector('.editor-text'), at = t.value.indexOf('14 days'); t.setSelectionRange(at, at + 2); t.focus(); }"""
    )
    await film.pause(0.7)
    await admin.keyboard.type("21", delay=160)
    await film.pause(0.9)
    await film.still("edit")
    await film.click(admin.get_by_role("button", name="See what changes"))
    await film.waiting("trying the change", admin.locator(".trial h2").wait_for(timeout=180_000))
    film.notes.append({"question": "trying the change", "seconds": 0, "answer": await admin.locator(".trial").inner_text()})
    await film.pause(1.0)
    await film.caption("It shows which answers will change, and <b>which test no longer fits</b>. Nothing is published yet.")
    await film.pause(3.2)
    await film.still("trial")
    await film.pause(0.4)
    await film.click(admin.get_by_role("button", name="Publish anyway"))
    await admin.locator(".told").wait_for()
    await film.pause(1.0)

    again = await website()
    film.words = "The next customer gets <b>the new figure</b>, with the new source."
    await film.show(again)
    chat = await open_chat(again)
    await film.ask(chat, "How long do I have to get a refund on a monthly plan?")
    await film.pause(2.4)

    async def page(name: str, words: str) -> None:
        await admin.evaluate("(name) => { location.hash = `#${name}`; }", name)
        await admin.locator("#main > h1").wait_for()
        await admin.wait_for_timeout(500)
        film.words = words

    await page("gaps", "What customers asked and the articles don't cover, <b>grouped by subject</b>: that is what to write next.")
    await film.show(admin)
    await film.pause(3.6)
    await film.still("gaps")
    await page("import", "")
    await film.caption("Help pages you already have come in from <b>a website, Word or PDF</b>. Hidden text is left out and listed.")
    await admin.locator("#import-address").press_sequentially(f"{SITE}/help/", delay=22)
    await film.click(admin.get_by_role("button", name="Read the pages"))
    await admin.locator(".import-row").first.wait_for()
    note = admin.locator(".import-row .notice").first  # one of the pages holds a hidden line, and the list says so
    await note.wait_for()
    await admin.evaluate(
        "document.querySelector('.import-who').parentElement.querySelector('h2').scrollIntoView({ block: 'start', behavior: 'smooth' })"
    )
    await film.pause(0.9)
    place, tall = await note.bounding_box(), await admin.evaluate("innerHeight")
    if not place or place["y"] < BAR or place["y"] + place["height"] > tall:
        raise SystemExit("The note about hidden text is not on the screen")
    await film.pause(3.8)
    await film.still("import")
    await page("quality", "")
    await film.caption("Answer quality was measured with Claude on <b>117 questions it had not seen</b>: 114 went as they should.")
    await film.pause(3.8)
    await film.still("quality")

    await admin.evaluate(
        """([tests, model]) => { const d = document.createElement('div'); d.id = 'demo-card';
          d.innerHTML = `<h1>Support Docs Chatbot</h1><p class="lead">Answers from the articles, or not at all.</p>
            <ul><li><mark>Every sentence has a source</mark>, and every figure in it was compared with that source</li>
                <li>Internal notes are kept out by code, not by asking the model</li>
                <li>Changes are tried on saved tests before customers see them</li>
                <li>One script tag on any website. SQLite, or PostgreSQL with pgvector</li></ul>
            <p class="link">github.com/ethanzaidev-collab/support-docs-chatbot</p>
            <p class="small">${tests} automated tests. Recorded live on synthetic data with ${model}; waiting times shortened. Rosterwren is an invented company.</p>`;
          document.documentElement.append(d); requestAnimationFrame(() => { d.style.opacity = 1; }); }""",
        [TESTS, model],
    )
    await film.pause(5.5)


async def main(out: Path, offline: bool) -> None:
    (out / "frames").mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        app = start(folder, offline)
        try:
            async with async_playwright() as player:
                browser = await player.chromium.launch(
                    channel="chrome",
                    args=[
                        "--hide-scrollbars",
                        "--force-color-profile=srgb",
                        "--force-device-scale-factor=1.40625",
                        "--window-size=1366,855",
                    ],
                )
                context = await browser.new_context(no_viewport=True, color_scheme="light")
                film = Film(out, context)
                me = urllib.request.Request(f"{APP}/api/desk/me", headers={"Authorization": f"Bearer {TOKENS['ADMIN_TOKEN']}"})
                name = json.load(urllib.request.urlopen(me, timeout=5))["model"]
                shown = os.environ.get("DEMO_MODEL") or name.split(":")[-1]
                await story(film, "the offline stand-in, not a model" if name == "offline" else shown)
                await film.cdp.send("Page.stopScreencast")
                await asyncio.sleep(0.4)
                film.frames.append({"file": film.frames[-1]["file"], "t": time.time()})  # holds the last picture until the end
                record = {"frames": film.frames, "marks": film.marks, "notes": film.notes, "stills": film.shots}
                (out / "frames.json").write_text(json.dumps(record, indent=1))
                await browser.close()
        finally:
            app.terminate()
            app.wait(10)
    print(len(film.frames), "frames,", round(film.frames[-1]["t"] - film.frames[0]["t"], 1), "s recorded")
    for note in film.notes:
        print(f"{note['seconds']:6.1f}s  {note['question']}\n         -> {' | '.join(note['answer'].split(chr(10)))[:600]}")


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]), "--offline" in sys.argv))
