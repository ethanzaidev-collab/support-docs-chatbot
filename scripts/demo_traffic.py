"""Fill the staff pages with invented conversations, so that there is something to look at.

    python scripts/demo_traffic.py          # uses the same settings as the app, with the offline stand-in
    python scripts/demo_traffic.py --again  # once more into a database that has them already

Every question below was made up for this demo, and so is what the customers say about the answers.
They are put through the real pipeline: what was answered, declined or passed on is what the app did
with them, not something written here. The saved tests are judged by the app as well.
"""

from __future__ import annotations

import sys
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from supportbot.__main__ import build  # noqa: E402
from supportbot.drafts import Trials  # noqa: E402
from supportbot.settings import from_env  # noqa: E402
from supportbot.viewer import ADMIN, CUSTOMER  # noqa: E402

HAND_OFF = "(asks for a person)"
YES, NO = "(says yes, that helped)", "(says no)"  # only counts when there was an answer
CONVERSATIONS: list[list[str]] = [
    ["I forgot my password, how do I reset it?", YES],
    ["How long do I have to get a refund on a monthly plan?", "And for annual plans?", YES],
    ["Do you have a desktop app?", HAND_OFF],
    ["How many texts does the Team plan include?", "What do extra texts cost?", YES],
    ["Can you run payroll for my staff?", HAND_OFF],
    ["Is there a desktop app for Windows?"],
    ["How do I copy last week's schedule?", YES],
    ["My staff can't see the schedule", NO],
    ["Can customers book appointments online?"],
    ["How do I turn on 2FA?", "I lost the phone I use for the codes", YES],
    ["Do you do payroll as well?"],
    ["What does error code RW-415 mean?"],
    ["Is there an app I can install on my Mac desktop?", HAND_OFF],
    ["How do I import my staff from a spreadsheet?", YES],
    ["What happens when a payment fails?", YES],
    ["Can I trade a shift with a colleague?", YES],
    ["Do you offer appointment booking for clients?"],
    ["Which plan has single sign-on?"],
    ["Can the app forecast how busy we will be from the weather?"],
    ["How long does the free trial last?", YES],
    ["Can I clock in without internet?"],
    ["Do you have a referral program?"],
    ["Desktop version for Windows?"],
    ["How do I cancel?", YES],
    ["Is there a referral bonus if I recommend you to a friend?"],
    ["How do I export timesheets?", YES],
    ["Will you add built-in payroll?"],
    ["What are your support hours?"],
    ["Can I upload our staff handbook so everyone can read it?"],
    ["Do you have a discount for nonprofits?"],
    ["Where can I store documents like contracts for each employee?"],
    ["Can I set the distance for clocking in?"],
    ["How do I move to annual billing?", NO],
    ["Can staff message each other in the app?"],
    ["Is there a team chat inside Rosterwren?"],
    ["Which browsers do you support?"],
    ["Can my employees upload files such as a signed contract?"],
    ["Who won the football match yesterday?"],
    ["How many API requests per minute can I make on the Team plan?"],
    ["When do you delete the workspace after the subscription ends?", YES],
]

# Answers that have to stay right: question, who asks, what the bot should do, the article, words that have to be in the answer.
TESTS: list[tuple[str, str, str, str, list[str]]] = [
    ("How long do I have to get a refund on a monthly plan?", "customer", "answer", "refunds-monthly", ["14 days"]),
    ("How many texts does the Team plan include?", "customer", "answer", "", ["1,000"]),
    ("How many API requests per minute can I make on the Team plan?", "customer", "answer", "", ["120"]),
    ("How long does the free trial last?", "customer", "answer", "free-trial", ["21 days"]),
    ("How far back can an agent approve a refund exception?", "agent", "answer", "", ["60 days"]),
    ("How far back can an agent approve a refund exception?", "customer", "no_answer", "", []),
    ("Do you have a desktop app for Windows?", "customer", "no_answer", "", []),
]


def main() -> None:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    settings = replace(from_env(), llm_provider="offline", tickets="none")
    assistant, library = build(settings)
    if assistant.store.meta("demo_traffic") and "--again" not in sys.argv:
        print("The invented conversations are in this database already. Add --again to put them in once more.")
        return
    library.import_folder(settings.articles_dir)
    assistant.store.set_meta("demo_traffic", datetime.now(UTC).isoformat(timespec="seconds"))
    questions = tickets = 0
    for conversation in CONVERSATIONS:
        current = None
        for message in conversation:
            now = datetime.now(UTC).isoformat(timespec="seconds")
            if message == HAND_OFF:
                assistant.hand_off(current, CUSTOMER)
                tickets += 1
            elif message in (YES, NO):
                assistant.store.rate(current, CUSTOMER, message == YES, now)
            else:
                current, _ = assistant.ask(message, CUSTOMER, current)
                questions += 1
    trials, failed = Trials(assistant, library.embedder), 0
    for n, (question, viewer, expect, article, says) in enumerate(TESTS, 1):
        test = {"id": f"c-demo{n}", "question": question, "viewer": viewer, "expect": expect, "article": article, "says": says}
        now = datetime.now(UTC).isoformat(timespec="seconds")
        assistant.store.remove_check(test["id"])
        assistant.store.add_check(test, now)
        _, problems = trials.check(test)
        assistant.store.mark_check(test["id"], problems, now)
        failed += bool(problems)
        for problem in problems:
            print(f"  {question} {problem}")
    print(f"{len(CONVERSATIONS)} invented conversations with {questions} questions, {tickets} tickets")
    print(f"{len(TESTS)} saved tests, {failed} fail. How the conversations ended: {assistant.store.endings(ADMIN)}")


if __name__ == "__main__":
    main()
