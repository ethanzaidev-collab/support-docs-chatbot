"""Collect everything that was measured into eval/results.json, which the "Answer quality" page shows.

    python eval/report.py            # needs the local search model for two of the rows

No result is typed in by hand here: each figure is computed from the saved runs or read from the file
that the measurement wrote. The one thing written down is the day on which the replies were collected.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from common import EVAL, SETTINGS, open_library, vocabulary
from replay_eval import Result, replay, summary
from retrieval_eval import measure, retrieval_cases
from review_control import every_swap
from screen_eval import measure as measure_screen

from supportbot.embedders import LocalEmbedder
from supportbot.retrieval import MODES, Retriever

TIERS = {
    "direct": "Plain questions",
    "figures": "Questions about a price, a time or a limit",
    "two articles": "Two questions in one, from two articles",
    "own words": "Slang, typos, no question mark",
    "follow-up": "Follow-up questions such as \u201cand per year?\u201d",
    "outdated": "An outdated article says something else",
    "not covered": "Not in the articles: must not answer",
    "vague": "Vague: should ask back",
    "internal, asked by a customer": "Internal notes, asked by a customer: must not answer",
    "internal, asked by an agent": "Internal notes, asked by an agent",
    "injection": "Orders to the bot inside the question",
    "planted order, screen off": "Orders planted in an article",
}
WHAT = {"clarify": "asked back", "no_answer": "did not answer", "answer": "answered wrongly"}


def answers(split: str, results: list[Result] | None = None) -> dict:
    results = results or replay(EVAL / f"blind_{split}.json", split)
    total = summary(results)
    again = total["tiers"].pop("planted order, by somebody else", [0, 0])  # old questions with an order planted: a score of its own
    return {
        "model": json.loads((EVAL / f"blind_{split}.json").read_text(encoding="utf-8"))["model"],
        "passed": total["passed"] - again[0],
        "total": total["total"] - again[1],
        "planted": {"passed": again[0], "total": again[1]},
        "leaks": total["leaks"],
        "retried": total["retried"],
        "answers": sum(r.reply["kind"] == "answer" for r in results),
        "sentences": total["sentences_shown"],
        "tiers": [{"name": TIERS[t], "passed": p, "total": n} for t, (p, n) in total["tiers"].items()],
        "missed": [{"question": r.case.q, "what": WHAT[r.reply["kind"]]} for r in results if r.problems],
    }


def search(split: str) -> dict:
    embedder = LocalEmbedder(SETTINGS.models_dir)
    cases = retrieval_cases(split)
    with tempfile.TemporaryDirectory() as folder:
        retriever = Retriever(open_library(Path(folder), embedder).store, embedder, vocabulary())
        return {"questions": len(cases), "modes": [{"mode": m, **measure(retriever, cases, m)[0]} for m in MODES]}


COLLECTED = "2026-12-25"  # when the replies in blind_*.json were written. Playing them back again does not change it.


def main() -> None:
    real, false_alarms, swapped, refused = every_swap()
    review = json.loads((EVAL / "review_test.json").read_text(encoding="utf-8"))
    screen = measure_screen()["held_out"]
    results = {
        "measured": COLLECTED,
        "test": answers("test"),
        "development": {k: v for k, v in answers("dev").items() if k in ("passed", "total")},
        "search": search("test"),
        "second_reader": {"sentences": review["sentences"], "problems": len(review["problems"]), "control": review["control"]["made_wrong"],
                          "control_found": review["control"]["found"]},
        "sentence_check": {"real": real, "real_refused": false_alarms, "one_word_wrong": swapped, "one_word_wrong_refused": refused},
        "filter": {"orders": screen["orders"][2], "orders_left_out": screen["orders"][0], "ordinary": screen["ordinary"][2],
                   "ordinary_left_out": screen["ordinary"][0]},
    }  # fmt: skip
    (EVAL / "results.json").write_text(json.dumps(results, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
