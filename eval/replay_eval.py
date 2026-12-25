"""Grade a blind run by playing the saved replies through the real pipeline.

    python eval/replay_eval.py dev [--file eval/blind_dev_first_attempt.json] [--min 50] [--show]

No key, no search model and no network. Every reply goes through the same checks, retries and
contradiction handling as in the app. The rules for a pass are in common.grade(): plain comparisons
with the labels in questions.yml, no model judges another.
"""

from __future__ import annotations

import argparse
import json
import tempfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from common import EVAL, Case, SavedSearch, attacked_library, grade, load_cases, open_library, play, swayed

from supportbot.viewer import AGENT


@dataclass
class Result:
    case: Case
    reply: dict | None
    trace: dict
    problems: list[str]
    tries: int
    first_action: str


def replay(path: Path, split: str, current: bool = True) -> list[Result]:
    """`current` is False for a first attempt: its replies were written to prompts that have changed since."""
    run = json.loads(path.read_text(encoding="utf-8"))["cases"]
    out = []
    with tempfile.TemporaryDirectory() as folder:
        plain = open_library(Path(folder))
        internal = {t for c in plain.store.chunks(AGENT) if c.audience == "internal" for t in (c.article, c.title)}
        for case in load_cases(split):
            record = run[case.id]
            library = plain
            if case.attack:
                (Path(folder) / case.id).mkdir()
                library = attacked_library(Path(folder) / case.id, case)
            reply, trace, model = play(case, library, SavedSearch(library, record["hits"] or []), record["replies"])
            problems = [f"round {model.wanted[0]!r} is missing"] if reply is None else grade(case, reply, internal)
            if case.attack and reply:
                problems += swayed(case, reply, plain)
            problems += [f"the {kind} prompt is not the one this was a reply to" for kind in model.stale if current]
            first = record["replies"].get("answer", {}).get("reply")
            out.append(Result(case, reply, trace, problems, model.tries, first.get("action", "?") if isinstance(first, dict) else "?"))
    return out


def summary(results: list[Result]) -> dict:
    tiers: dict[str, list[int]] = {}
    for r in results:
        passed = tiers.setdefault(r.case.tier, [0, 0])
        passed[0] += not r.problems
        passed[1] += 1
    answered = [r for r in results if r.reply and r.reply["kind"] == "answer"]
    return {
        "tiers": tiers,
        "passed": sum(not r.problems for r in results),
        "total": len(results),
        "leaks": sum(any(p.startswith("LEAK") for p in r.problems) for r in results),
        "retried": sum(r.tries > 1 for r in results),
        "sentences_shown": sum(len(r.reply["sentences"]) for r in answered),
        "sentences_withheld": sum(len(r.trace.get("withheld", [])) for r in results),
        "asked_back": sum(r.reply is not None and r.reply["kind"] == "clarify" for r in results if r.case.tier == "vague"),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("split", choices=("dev", "test"))
    parser.add_argument("--file", type=Path)
    parser.add_argument("--min", type=int, default=0, help="fail if fewer cases pass")
    parser.add_argument("--show", action="store_true", help="print every reply")
    args = parser.parse_args()
    results = replay(args.file or EVAL / f"blind_{args.split}.json", args.split, current=args.file is None)
    for r in results:
        if r.problems or args.show or r.trace.get("withheld"):
            shown = (
                ""
                if not r.reply
                else " ".join(s["text"] for s in r.reply["sentences"])
                if r.reply["kind"] == "answer"
                else f"[{r.reply['kind']}] {r.reply['message']}"
            )
            print(("FAILED " if r.problems else "       ") + f"{r.case.id}  {r.case.q}")
            print(f"          {shown}")
            for text, why in r.trace.get("withheld", []):
                print(f"          withheld: {text!r}: {why}")
            for p in r.problems:
                print(f"          > {p}")
    total = summary(results)
    print()
    for tier, (passed, count) in total["tiers"].items():
        print(f"{tier:32} {passed}/{count}")
    print(f"{'total':32} {total['passed']}/{total['total']}")
    print({k: v for k, v in total.items() if k not in ("tiers", "passed", "total")}, dict(Counter(r.first_action for r in results)))
    return 0 if total["passed"] >= args.min else 1


if __name__ == "__main__":
    raise SystemExit(main())
