"""Text that a reader of an article cannot see must not become an answer."""

from __future__ import annotations

import pytest

from supportbot.documents import parse

from .hiding import HIDDEN, SHOWN, S, page


def indexed(html: str) -> str:
    article = parse("a", page(html), "html")
    return "\n".join(
        [article.title, *(f"{s.heading}\n" + "\n".join(b.text or " ".join(b.cells) for b in s.blocks) for s in article.sections)]
    )


@pytest.mark.parametrize("name", HIDDEN)
def test_hidden_text_is_not_indexed(name):
    assert S not in indexed(HIDDEN[name])


@pytest.mark.parametrize("name", SHOWN)
def test_ordinary_styles_do_not_cost_text(name):
    assert S in indexed(SHOWN[name])


def test_text_hidden_by_a_style_is_reported_to_the_owners():
    article = parse("a", page(f'<style>.x{{opacity:0}}</style><p>Hello.</p><p class="x">{S}</p>'), "html")
    assert article.flags == (f"Hidden text left out: {S}",)


def test_markdown_goes_through_the_same_reader():
    source = f'---\ntitle: T\nupdated: 2026-01-01\n---\nHello.\n\n<p style="color:#fff">{S}</p>\n'
    assert S not in str(parse("a", source, "md").sections)
