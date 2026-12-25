"""Asks a real Chrome whether the lists in hiding.py are right.

    pip install -r requirements-browser.txt
    python tests/browser_hidden.py

Each page is drawn twice, the second time with other letters in place of the text. If the two pictures
are the same, no person can see that text.
"""

from __future__ import annotations

import os
import sys

from hiding import BARELY_VISIBLE, HIDDEN, SHOWN, S, page
from playwright.sync_api import Error, sync_playwright


def main() -> int:
    wrong = []
    with sync_playwright() as player:
        try:
            browser = player.chromium.launch(channel="chrome")
        except Error:
            browser = player.chromium.launch()
        tab = browser.new_page(viewport={"width": 800, "height": 300})

        def picture(html: str) -> bytes:
            tab.set_content(page(html))
            return tab.screenshot()

        for expected, cases in ((False, HIDDEN), (True, SHOWN)):
            for name, html in cases.items():
                seen = picture(html) != picture(html.replace(S, "ZQKJWMBPLU"))
                if seen != (expected or name in BARELY_VISIBLE):
                    wrong.append(f"{'visible' if seen else 'not visible'} in Chrome, listed the other way: {name}")
        version = browser.version
        print(f"{version}: {len(HIDDEN)} hidden, {len(SHOWN)} shown, {len(wrong)} wrong")
    print("\n".join(wrong))
    if wrong and os.environ.get("GITHUB_ACTIONS"):  # shown on the page of the run, without opening the log
        print(f"::error title=Hidden text, as {version} draws it::{'%0A'.join(wrong[:25])}")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
