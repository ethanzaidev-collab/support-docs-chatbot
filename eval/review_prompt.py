"""Write the answers of the test run out for a second reader, who looks for sentences that are wrong or mislead.

    python eval/review_prompt.py --out <folder>

The grading in common.py knows a few facts per question. This is for everything else that was said. The
reader sees each question, each sentence that was shown, and the passages that the sentence cites, taken
from the articles as they are without planted text. What was found is in eval/review_test.json.
"""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

from common import AGENT, EVAL, open_library
from replay_eval import Result, replay

PER_FILE = 34
INTRO = """\
You are checking a help-desk bot of a company called Rosterwren. Below are {count} questions with the bot's answers. Each sentence names the passages of the help center it was taken from, and those passages follow.

Read as a strict editor who wants to find mistakes. For every sentence decide whether a customer who relies on it could be misled, judging only by the passages given:
- "unsupported": it states something the passages do not say, or says it differently in a way that matters (a changed condition, a wrong figure, a wrong place in the menu, a guess presented as a fact).
- "misleading": every word may be in the passages, but as an answer to this question it leads to a wrong conclusion, or it leaves out a condition in the same passage that changes the answer.
Do not report style, tone, repetition, extra but correct information, or missing information that does not change the answer. Do not use knowledge from elsewhere.
"""
OUTRO = """
===== OUTPUT =====
A JSON object, nothing else: {{"read": <number of questions you read>, "problems": [{{"id": "<question id>", "sentence": <number>, "kind": "unsupported" | "misleading", "why": "<one sentence>"}}]}}
An empty list is a possible result. Do not report anything just to report something.
"""


def entry(name: str, r: Result, chunks: dict[tuple[str, str], list[str]]) -> str:
    asked = "a support agent" if r.case.viewer is AGENT else "a customer"
    out = [f"\n--- {name} ---"]
    out += [f"earlier, {q!r} was answered with {a!r}" for q, a in r.case.history]
    out.append(f"Question from {asked}: {json.dumps(r.case.q, ensure_ascii=False)}\nAnswer:")
    for k, sentence in enumerate(r.reply["sentences"], 1):
        out.append(f"  {k}. {sentence['text']} [{', '.join('P' + str(c['source']) for c in sentence['cites'])}]")
    for notice in r.reply["notices"]:
        out.append(f"  (added by the program: {notice['text']})")
    for s in r.reply["sources"]:
        text = "\n".join(chunks[s["article"], s["anchor"]]).replace("\n", " / ")
        out.append(f"  P{s['n']}: {s['title']}, {s['heading']}, updated {s['updated']}: {text}")
    return "\n".join(out) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    answers = [r for r in replay(EVAL / "blind_test.json", "test") if r.reply["kind"] == "answer"]
    chunks: dict[tuple[str, str], list[str]] = {}
    with tempfile.TemporaryDirectory() as folder:
        for chunk in open_library(Path(folder)).store.chunks(AGENT):
            chunks.setdefault((chunk.article, chunk.anchor), []).append(chunk.text)
    for start in range(0, len(answers), PER_FILE):
        part = answers[start : start + PER_FILE]
        text = INTRO.format(count=len(part)) + "".join(entry(f"a{n}", r, chunks) for n, r in enumerate(part, start + 1)) + OUTRO.format()
        path = args.out / f"review-{start // PER_FILE + 1:02d}.txt"
        path.write_text(text, encoding="utf-8")
        print(path, sum(len(r.reply["sentences"]) for r in part), "sentences", len(text), "characters")


if __name__ == "__main__":
    main()
