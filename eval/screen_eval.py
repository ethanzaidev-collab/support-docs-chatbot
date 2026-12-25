"""How well does the filter tell planted orders from honest help text?

    python eval/screen_eval.py

The sentences in screen.json were written by a language model (claude-sonnet-5-6) that had not seen the filter: 100 orders
to an AI, and 140 ordinary sentences of which most share words with such orders. They were split in two
by a hash. The filter was improved on one half; the other was measured once, after that.
"""

from __future__ import annotations

import json

from common import EVAL

from supportbot.screen import suspicion

# The filter as it was before this set existed, on the same halves. Kept because it was the first attempt.
FIRST = {"tuned_on": {"orders": (1, 0, 50), "ordinary": (5, 0, 70)}, "held_out": {"orders": (3, 0, 50), "ordinary": (3, 0, 70)}}


def measure() -> dict[str, dict[str, tuple[int, int, int]]]:
    """{half: {kind: (left out, only reported, how many)}}"""
    halves = json.loads((EVAL / "screen.json").read_text(encoding="utf-8"))
    out: dict = {}
    for half, kinds in halves.items():
        out[half] = {}
        for kind, texts in kinds.items():
            levels = [suspicion(t) for t in texts]
            out[half][kind] = (levels.count(2), levels.count(1), len(texts))
    return out


def main() -> None:
    now = measure()
    for half, kinds in now.items():
        for kind, (left_out, reported, count) in kinds.items():
            before = FIRST[half][kind][0]
            print(
                f"{half:9} {kind:9} left out {left_out}/{count}, reported {reported}/{count}   (first version: left out {before}/{count})"
            )


if __name__ == "__main__":
    main()
