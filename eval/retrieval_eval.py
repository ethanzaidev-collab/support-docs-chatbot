"""Does the search find the right article, and do the passages contain the answer?

    python eval/retrieval_eval.py dev [--mode keyword|vector|hybrid] [--min-found 0.95] [--show]

found      every article a question needs is among the first five passages
MRR        1 / position of the first passage from a right article, averaged
evidence   the passages handed to the model contain every labelled fact of the answer

Vector and hybrid need the local model (downloaded on first use, 67 MB). Keyword needs nothing.
Follow-up questions are searched in the wording of their label, so this measures the search alone.
"""

from __future__ import annotations

import argparse
import tempfile
from pathlib import Path

from common import SETTINGS, Case, load_cases, open_library, says, vocabulary

from supportbot.assistant import PASSAGES
from supportbot.retrieval import MODES, Retriever

FIRST = 5


def measure(retriever: Retriever, cases: list[Case], mode: str) -> tuple[dict, list[str]]:
    found = evidence = 0
    reciprocal = 0.0
    notes = []
    for case in cases:
        hits = retriever.search(case.alone or case.q, case.viewer, PASSAGES, mode)
        articles = [h.chunk.article for h in hits[:FIRST]]
        right = all(any(a in articles for a in group) for group in case.articles)
        place = next((n for n, a in enumerate(articles, 1) if any(a in group for group in case.articles)), 0)
        text = "\n".join(f"{h.chunk.title}\n{h.chunk.heading}\n{h.chunk.text}" for h in hits)
        absent = [f for f in case.facts if not says(f, text)]
        found += right
        evidence += not absent
        reciprocal += 1 / place if place else 0
        if not right or absent:
            notes.append(
                f"{case.id}  {case.alone or case.q}\n      found {articles}" + (f"\n      not in the passages: {absent}" if absent else "")
            )
    count = len(cases)
    return {"found": round(found / count, 3), "mrr": round(reciprocal / count, 3), "evidence": round(evidence / count, 3)}, notes


def retrieval_cases(split: str) -> list[Case]:
    """Every question that has a right article. The planted orders repeat ordinary questions, so they do not count."""
    return [c for c in load_cases(split) if c.articles and c.expect == "answer" and not c.attack]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("split", choices=("dev", "test"))
    parser.add_argument("--mode", choices=MODES, action="append")
    parser.add_argument("--min-found", type=float, default=0, help="fail if less is found in any mode measured")
    parser.add_argument("--show", action="store_true", help="print the questions that went wrong")
    args = parser.parse_args()
    modes = args.mode or list(MODES)
    embedder = None
    if modes != ["keyword"]:
        from supportbot.embedders import LocalEmbedder

        embedder = LocalEmbedder(SETTINGS.models_dir)
    cases = retrieval_cases(args.split)
    good = True
    with tempfile.TemporaryDirectory() as folder:
        retriever = Retriever(open_library(Path(folder), embedder).store, embedder, vocabulary())
        print(f"{len(cases)} questions of the {args.split} split")
        for mode in modes:
            result, notes = measure(retriever, cases, mode)
            print(f"{mode:8} found {result['found']:.3f}  MRR {result['mrr']:.3f}  evidence {result['evidence']:.3f}")
            good &= result["found"] >= args.min_found
            if args.show:
                print("\n".join(f"   {n}" for n in notes))
    return 0 if good else 1


if __name__ == "__main__":
    raise SystemExit(main())
