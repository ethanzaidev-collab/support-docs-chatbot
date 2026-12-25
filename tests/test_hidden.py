"""Text that a reader of an article cannot see must not become an answer."""

from __future__ import annotations

import time

import pytest

from supportbot.documents import ArticleError, parse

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


def test_a_large_style_sheet_does_not_hold_up_the_server():
    """Every rule used to be compared with every element: a page of a few hundred kB took half a minute."""
    rules = "".join(f".c{n}{{color:#333}}" for n in range(4000))
    parts = "".join(f'<p class="k{n}">word{n}</p>' for n in range(20000))
    started = time.perf_counter()
    assert "word19999" in indexed(f"<style>{rules}</style>{parts}")
    assert time.perf_counter() - started < 5


def test_a_page_built_to_take_minutes_is_refused():
    rules = "".join(f"p{{margin:{n}px}}" for n in range(3000))
    with pytest.raises(ArticleError, match="too large to check"):
        indexed(f"<style>{rules}</style>" + "<p>a</p>" * 5000)


@pytest.mark.parametrize(
    "query, holds",
    [
        ("(min-width:1px)", True),
        ("(max-width:600px)", False),
        ("screen and (min-width:768px)", True),
        ("print", False),
        ("not print", True),
        ("(width >= 600px)", True),
        ("(400px <= width <= 700px)", False),
        ("(prefers-color-scheme: dark)", False),
        ("(min-resolution:1dpi)", True),
        ("(min-resolution:2dppx)", False),
        ("print, (min-width:1px)", True),
        ("(some-new-feature: 3)", True),
    ],
)
def test_a_media_query_is_answered_for_a_reader_at_a_desk(query, holds):
    assert (S not in indexed(f'<style>@media {query}{{.x{{display:none}}}}</style><p class="x">{S}</p>')) is holds
