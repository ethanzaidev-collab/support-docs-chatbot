"""Fill the staff pages with invented conversations, so that there is something to look at.

    python scripts/demo_traffic.py          # uses the same settings as the app, with the offline stand-in

Every question below was made up for this demo. They are put through the real pipeline: what was
answered, declined or passed on is what the app did with them, not something written here.
"""

from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from supportbot.__main__ import build  # noqa: E402
from supportbot.settings import from_env  # noqa: E402
from supportbot.viewer import CUSTOMER  # noqa: E402

HAND_OFF = "(asks for a person)"
CONVERSATIONS: list[list[str]] = [
    ["I forgot my password, how do I reset it?"],
    ["How long do I have to get a refund on a monthly plan?", "And for annual plans?"],
    ["Do you have a desktop app?", HAND_OFF],
    ["How many texts does the Team plan include?", "What do extra texts cost?"],
    ["Can you run payroll for my staff?", HAND_OFF],
    ["Is there a desktop app for Windows?"],
    ["How do I copy last week's schedule?"],
    ["My staff can't see the schedule"],
    ["Can customers book appointments online?"],
    ["How do I turn on 2FA?", "I lost the phone I use for the codes"],
    ["Do you do payroll as well?"],
    ["What does error code RW-415 mean?"],
    ["Is there an app I can install on my Mac desktop?", HAND_OFF],
    ["How do I import my staff from a spreadsheet?"],
    ["What happens when a payment fails?"],
    ["Can I trade a shift with a colleague?"],
    ["Do you offer appointment booking for clients?"],
    ["Which plan has single sign-on?"],
    ["Can the app forecast how busy we will be from the weather?"],
    ["How long is the free trial?"],
    ["Can I clock in without internet?"],
    ["Do you have a referral program?"],
    ["Desktop version for Windows?"],
    ["How do I cancel?"],
    ["Is there a referral bonus if I recommend you to a friend?"],
    ["How do I export timesheets?"],
    ["Will you add built-in payroll?"],
    ["What are your support hours?"],
    ["Can I upload our staff handbook so everyone can read it?"],
    ["Do you have a discount for nonprofits?"],
    ["Where can I store documents like contracts for each employee?"],
    ["Can I set the distance for clocking in?"],
    ["How do I move to annual billing?"],
    ["Can staff message each other in the app?"],
    ["Is there a team chat inside Rosterwren?"],
    ["Which browsers do you support?"],
    ["Can my employees upload files such as a signed contract?"],
    ["Who won the football match yesterday?"],
    ["How many API requests per minute can I make on the Team plan?"],
    ["When do you delete the workspace after the subscription ends?"],
]


def main() -> None:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    settings = replace(from_env(), llm_provider="offline", tickets="none")
    assistant, library = build(settings)
    library.import_folder(settings.articles_dir)
    questions = tickets = 0
    for conversation in CONVERSATIONS:
        current = None
        for message in conversation:
            if message == HAND_OFF:
                assistant.hand_off(current, CUSTOMER)
                tickets += 1
            else:
                current, _ = assistant.ask(message, CUSTOMER, current)
                questions += 1
    print(f"{len(CONVERSATIONS)} invented conversations with {questions} questions, {tickets} tickets")


if __name__ == "__main__":
    main()
