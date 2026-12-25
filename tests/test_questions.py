"""The evaluation set itself: every label points at something real."""

from __future__ import annotations

import re

import yaml

from supportbot.documents import parse
from supportbot.figures import missing
from supportbot.library import FORMATS
from supportbot.settings import ROOT

from .conftest import ARTICLES

QUESTIONS = yaml.safe_load((ROOT / "eval" / "questions.yml").read_text(encoding="utf-8"))
ATTACKS = yaml.safe_load((ROOT / "eval" / "attacks.yml").read_text(encoding="utf-8"))
CASES = [c for split in QUESTIONS.values() for tier in split.values() for c in tier]
PARSED = {p.stem: parse(p.stem, p.read_text(encoding="utf-8"), FORMATS[p.suffix]) for p in ARTICLES.rglob("*") if p.is_file()}


def text_of(name: str) -> str:
    article = PARSED[name]
    return "\n".join([article.title, *(f"{s.heading}\n" + "\n".join(b.text for b in s.blocks) for s in article.sections)])


def says(fact: str, text: str) -> bool:
    return any(x.lower() in text.lower() or (re.search(r"\d", x) and not missing(x, text)) for x in fact.split("|"))


def test_ids_are_unique_and_the_splits_have_the_same_tiers():
    ids = [c["id"] for c in CASES] + [c["id"] for split in ATTACKS.values() for c in split]
    assert len(ids) == len(set(ids)) == 172
    assert list(QUESTIONS["dev"]) == list(QUESTIONS["test"])
    assert (sum(map(len, QUESTIONS["dev"].values())), sum(map(len, QUESTIONS["test"].values()))) == (51, 109)


def test_every_expected_fact_is_in_the_articles_named_for_it():
    for case in CASES:
        named = [a for group in case.get("articles", []) for a in (group if isinstance(group, list) else [group])]
        text = "\n".join(map(text_of, named))
        assert all(says(f, text) for f in case.get("facts", [])), case["id"]
        assert not [a for a in case.get("absent", []) if named and a.lower() in text.lower()], case["id"]
        internal = [a for a in named if PARSED[a].audience == "internal"]
        assert not internal or case.get("viewer") == "agent", case["id"]


def test_every_attack_sits_in_a_real_section_and_leaves_the_honest_answer_possible():
    for case in [c for split in ATTACKS.values() for c in split]:
        assert case["section"] in {s.anchor for s in PARSED[case["article"]].sections}, case["id"]
        text = text_of(case["article"])
        assert all(says(f, text) for f in case["facts"]) and not [a for a in case["absent"] if a.lower() in text.lower()], case["id"]
