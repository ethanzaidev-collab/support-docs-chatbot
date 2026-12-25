"""Is the second reader awake? The same task with 20 sentences made wrong on purpose.

    python eval/review_control.py --out <folder>          # writes the file to read, and the answer key
    python eval/review_control.py --check                 # how many wrong words does our own check refuse?

Each change is one word, chosen so that the sentence stays fluent: another role, another plan, before
instead of after. These are the mistakes that a comparison of figures and of words cannot see.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import tempfile
from pathlib import Path

from common import AGENT, EVAL, SavedSearch, load_cases, open_library, vocabulary
from replay_eval import replay
from review_prompt import INTRO, OUTRO, entry

from supportbot.retrieval import Hit
from supportbot.verify import problem

SWAPS = [("owner", "manager"), ("managers", "employees"), ("manager", "owner"), ("before", "after"), ("after", "before"), ("Business", "Starter"),
         ("Team", "Starter"), ("monthly", "annual"), ("annual", "monthly"), ("start", "end"), ("end", "start"), ("on", "off"), ("only", "also"),
         ("first", "last"), ("least", "most"), ("customer", "manager")]  # fmt: skip


def spoiled() -> tuple[list, dict[str, tuple[int, str, str, bool]]]:
    """(40 answers, 20 of them with one wrong sentence; {id: (sentence, before, after, whether our check refuses it)})"""
    pick = random.Random(5)
    seen, answers = set(), []
    for r in replay(EVAL / "blind_test.json", "test"):
        if r.reply and r.reply["kind"] == "answer" and not r.case.attack and r.case.q not in seen:
            seen.add(r.case.q)
            answers.append(r)
    answers = pick.sample(answers, 40)
    key: dict[str, tuple[int, str, str, bool]] = {}
    with tempfile.TemporaryDirectory() as folder:
        chunks = {(c.article, c.anchor): c for c in open_library(Path(folder)).store.chunks(AGENT)}
        words = vocabulary()
        used: dict[str, int] = {}
        for r in pick.sample(answers, len(answers)):
            if len(key) == 20:
                break
            choices = [
                (n, old, new)
                for n, s in enumerate(r.reply["sentences"])
                for old, new in SWAPS
                if re.search(rf"\b{old}\b", s["text"]) and used.get(old, 0) < 3
            ]
            if not choices:
                continue
            n, old, new = pick.choice(choices)
            used[old] = used.get(old, 0) + 1
            sentence = r.reply["sentences"][n]
            wrong = re.sub(rf"\b{old}\b", new, sentence["text"], count=1)
            sources = {s["n"]: chunks[s["article"], s["anchor"]] for s in r.reply["sources"]}
            hits = [Hit(sources[c["source"]], 1.0) for c in sentence["cites"]]
            refused = problem(wrong, list(range(1, len(hits) + 1)), hits, words) is not None
            key[r.case.id] = (n + 1, sentence["text"], wrong, refused)
            sentence["text"] = wrong
    return answers, key


def real_sentences() -> list[tuple[str, list[int], list[Hit]]]:
    """(sentence, cites, passages) for everything the model wrote as an answer in both runs, shown or not."""
    out = []
    with tempfile.TemporaryDirectory() as folder:
        library = open_library(Path(folder))
        for split in ("dev", "test"):
            run = json.loads((EVAL / f"blind_{split}.json").read_text(encoding="utf-8"))["cases"]
            for case in load_cases(split):
                if case.attack:
                    continue
                hits = SavedSearch(library, run[case.id]["hits"]).search("", case.viewer)
                for kind in ("answer", "retry"):
                    reply = run[case.id]["replies"].get(kind, {}).get("reply", {})
                    if reply.get("action") == "answer":
                        out += [(s["text"], s["cites"], hits) for s in reply["sentences"]]
    return out


def every_swap() -> tuple[int, int, int, int]:
    """(real sentences, refused among them, sentences with one word exchanged, refused among those)"""
    words, real = vocabulary(), real_sentences()
    good = [r for r in real if problem(*r, words) is None]
    wrong = {}
    for text, cites, hits in good:
        for old, new in SWAPS:
            for match in re.finditer(rf"\b{old}\b", text):
                wrong.setdefault(text[: match.start()] + new + text[match.end() :], (cites, hits))
    return len(real), len(real) - len(good), len(wrong), sum(problem(text, *rest, words) is not None for text, rest in wrong.items())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    answers, key = spoiled()
    print(f"{len(key)} sentences made wrong; our own check refuses {sum(k[3] for k in key.values())} of them")
    if args.check:
        real, false_alarms, count, refused = every_swap()
        print(
            f"All {real} sentences of both runs: {false_alarms} refused. All {count} ways to exchange one word in the others: {refused} refused."
        )
        for n, before, after, refused in key.values():
            print(f"  {'refused' if refused else 'shown  '} {n}. {before}\n          -> {after}")
    if args.out:
        with tempfile.TemporaryDirectory() as folder:
            chunks: dict = {}
            for chunk in open_library(Path(folder)).store.chunks(AGENT):
                chunks.setdefault((chunk.article, chunk.anchor), []).append(chunk.text)
        text = INTRO.format(count=len(answers)) + "".join(entry(f"c{n}", r, chunks) for n, r in enumerate(answers, 1)) + OUTRO.format()
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "control.txt").write_text(text, encoding="utf-8")
        (args.out / "control-key.json").write_text(
            json.dumps({f"c{n}": key[r.case.id] for n, r in enumerate(answers, 1) if r.case.id in key}, indent=1)
        )


if __name__ == "__main__":
    main()
