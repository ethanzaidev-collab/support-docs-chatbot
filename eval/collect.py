"""Put the stand-in's replies into eval/blind_<split>.json, unchanged.

    python eval/collect.py dev --prompts <folder> --model "<who answered>" <replies.json> [<replies.json> ...]

Refuses replies for requests that were not open and a set that is not complete.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from common import EVAL


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("split", choices=("dev", "test"))
    parser.add_argument("replies", nargs="+", type=Path)
    parser.add_argument("--prompts", type=Path, required=True)
    parser.add_argument("--model", required=True)
    args = parser.parse_args()
    pending = json.loads((args.prompts / f"{args.split}-pending.json").read_text())
    run, kind, prompts, names = pending["run"], pending["kind"], pending["prompts"], pending["names"]
    given: dict[str, object] = {}
    for file in args.replies:
        for item in json.loads(file.read_text(encoding="utf-8")):
            name = names.get(item["id"])
            assert name and name not in given, f"{file.name}: unexpected {item['id']}"
            given[name] = item["reply"]
    assert set(given) == set(prompts), f"missing: {sorted(set(prompts) - set(given))}"
    for name, reply in given.items():
        run["cases"][name]["replies"][kind] = {"prompt": prompts[name], "reply": reply}
    run["model"] = args.model
    (EVAL / f"blind_{args.split}.json").write_text(json.dumps(run, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(given)} {kind} replies saved")


if __name__ == "__main__":
    main()
