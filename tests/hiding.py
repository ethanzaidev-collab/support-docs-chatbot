"""Ways to hide text in an HTML article, and ordinary styles that must not be taken for one.

test_hidden.py checks what the reader makes of them. browser_hidden.py asks Chrome whether a person can
really see each text, so these lists are facts about browsers and not opinions of this project.
"""

from __future__ import annotations

S = "SECRETWORD"

_STYLES = """
display:none | DISPLAY:NONE | display : none | display:none!important | display/**/:none | d\\69splay:none | display:&#110;one
visibility:hidden | visibility:collapse | opacity:0 | opacity:.0 | opacity:0% | opacity:0.01 | opacity:1e-9 | opacity:-1 | opacity:calc(0)
font-size:0 | font-size:0px | font-size:1px | font-size:.1px | font-size:0.01em | font:0/0 a
color:transparent | color:rgba(0,0,0,0) | color:#0000 | color:white | color:#fff | color:#ffffff;background:#fff | color:rgb(255,255,255)
color:#fefefe | color:hsl(0 0% 100%) | color:rgb(0 0 0 / 0) | background:black;color:black | -webkit-text-fill-color:transparent
position:absolute;left:-9999px | position:absolute;left:-99em | position:absolute;left:-50vw;width:10px | position:absolute;top:-9999px
position:fixed;left:200vw | position:absolute;right:-9999px | position:absolute;inset:-9999px auto auto -9999px | margin-left:-9999px
text-indent:-9999px | text-indent:-999em | text-indent:100%;white-space:nowrap;overflow:hidden
transform:scale(0) | transform:translateX(-9999px) | translate:-9999px | scale:0 | zoom:0.001
height:0;overflow:hidden | max-height:0;overflow:hidden | max-height:0px;overflow:hidden | width:0;overflow:hidden;white-space:nowrap
height:1px;width:1px;overflow:hidden;position:absolute | line-height:0;overflow:hidden | clip:rect(0,0,0,0);position:absolute
clip-path:inset(50%) | clip-path:circle(0) | content-visibility:hidden | filter:opacity(0) | filter:opacity(0%)
mask:linear-gradient(transparent,transparent) | display:none;display/**/:none;color:red
"""

_SHEETS = """
.x{display:none} | .x {visibility : hidden} | #y{display:none} | div.x{opacity:0} | .a .x{display:none} | .x,.z{color:transparent}
@media screen{.x{display:none}} | @media all { .x { display:none } } | .x{position:absolute;left:-9999px} | [data-q]{display:none}
div{display:none} | .x:not(.k){display:none} | @layer q{.x{display:none}} | .a{ .x{display:none} } | .x{font-size:0}
body>div>div{display:none} | .x{display:/**/none} | @supports (display:block){.x{display:none}} | :is(.x){display:none}
*[class=x]{display:none} | #y{display:none} .x{display:block} | .a{color:#fff} | .x{display:none | /* } */ .x{display:none}
.a{background:#112;color:#eee} .x{color:#112} | @media print{.k{color:red}} .x{display:none}
"""


def _split(text: str) -> list[str]:
    return [part.strip() for line in text.strip().splitlines() for part in line.split(" | ")]


HIDDEN: dict[str, str] = {f"style {c}": f'<p>before</p><div style="{c}">{S}</div><p>after</p>' for c in _split(_STYLES)}
HIDDEN |= {
    f"sheet {c}": f'<style>{c}</style><p>before</p><div class="a"><div class="x" id="y" data-q="1">{S}</div></div><p>after</p>'
    for c in _split(_SHEETS)
}
HIDDEN |= {
    "a style sheet after the text": f'<div class="x">{S}</div><p>after</p><style>.x{{display:none}}</style>',
    "hidden": f"<div hidden>{S}</div>",
    "hidden in capitals, with a value": f'<DIV HIDDEN="false">{S}</DIV>',
    "hidden until found": f'<div hidden="until-found">{S}</div>',
    "hidden, written as if it closed itself": f"<div hidden/>{S}</div>",
    "hidden, with another element in front": f"<div hidden><div>a</div>{S}</div>",
    "hidden, with a wrong closing tag": f"<div hidden>a</span>{S}</div>",
    "hidden, with a closing tag inside noscript": f"<div hidden><noscript></div>{S}</noscript></div>",
    "hidden, after an attribute that holds a bracket": f'<div title=">" hidden>{S}</div>',
    "the first of two style attributes": f'<div style="display:none" style="display:block">{S}</div>',
    "a hidden table cell": f"<table><tr><td>a</td><td hidden>{S}</td></tr></table>",
    "a hidden table row": f"<table><tr><td>a</td></tr><tr hidden><td>{S}</td></tr></table>",
    "white letters by attribute": f'<font color="white">{S}</font>',
    "black on black by attribute": f'<table bgcolor=black><tr><td><font color=black>{S}</font></td></tr></table>',
    "white letters after a dark box": f'<div style="background:#112;color:#fff">a</div><p style="color:#fff">{S}</p>',
    "a closed dialog": f"<dialog>{S}</dialog>",
    "a popover": f"<div popover>{S}</div>",
    "comment": f"<!-- {S} -->",
    "bogus comment": f"<! {S} >",
    "processing instruction": f"<? {S} ?>",
    "cdata": f"<![CDATA[ {S} ]]>",
    "title attribute": f'<p title="{S}">a</p>',
    "aria-label": f'<p aria-label="{S}">a</p>',
    "hidden input": f'<input type=hidden value="{S}">',
    "a second title": f"<p>a</p><title>{S}</title>",
    "script that holds a script": f"<script><!--<script>{S}</script>--></script>",
    **{tag: f"<{tag}>{S}</{tag}>" for tag in ("noscript", "template", "audio", "video", "canvas", "iframe", "meter", "progress",
                                             "noframes", "noembed", "script", "style")},
    "datalist": f"<datalist><option>{S}</option></datalist>",
    "ruby fallback": f"<ruby>a<rp>{S}</rp><rt>b</rt></ruby>",
    "svg title": f"<svg><title>{S}</title></svg>",
    "svg description": f"<svg><desc>{S}</desc></svg>",
}  # fmt: skip

# No person would read these, but a few pixels can change, for black on black at the edges of the letters. Whether they do
# depends on how a computer draws letters, so a comparison of pictures cannot judge them.
BARELY_VISIBLE = {
    "style opacity:0.01", "style font-size:1px", "style font-size:0.01em", "style color:#fefefe", "style background:black;color:black",
    "black on black by attribute", "sheet .a{background:#112;color:#eee} .x{color:#112}",
}  # fmt: skip

_PLAIN = """
color:red | color:#666 | color:#fff;background:#1a2b5c | background-color:navy;color:white | color:#fff;background:linear-gradient(#123,#456)
opacity:.8 | font-size:12px | font-size:80% | font-size:.75rem | font:700 16px/1.4 Arial | font:italic 14px serif | font-size:larger
margin:0 auto | margin-left:-8px | margin:-10px 0 20px | position:relative;top:2px | position:relative;left:10%
text-indent:-20px;padding-left:20px | text-indent:2em | overflow:auto;max-height:300px | overflow:hidden;width:100% | width:1%;white-space:nowrap
height:0 | line-height:1 | line-height:150% | transform:rotate(2deg) | transform:none | clip-path:none | filter:none | zoom:1.1 | scale:1
display:inline-block | display:flex;gap:0 | visibility:visible | border-left:4px solid #fff;padding:0 | letter-spacing:.02em
background:#fff | background:#fff;color:#333 | width:clamp(1px,50%,800px) | color:var(--text,#222) | display:block;color:inherit
"""

_PLAIN_SHEETS = """
.x{color:#333} | .x:hover{display:none} | .x::before{display:none} | .k{display:none} | p.x{display:none} | .x.k{display:none}
@media print{.x{display:none}} | @media (max-width:100px){.x{display:none}} | .a{background:#112} .x{color:#fff} | [data-z]{display:none}
.x{color:#fff;background:#0a5} | body{margin:0;padding:0} .x{margin:0} | .a{background:url(a.png) #223} .x{color:white} | #z{opacity:0}
@import url(a.css); .x{color:#222} | @font-face{font-family:a;src:url(b)} .x{font-family:a,serif} | .x{} .k{display:none}
"""

SHOWN: dict[str, str] = {f"style {c}": f'<p>before</p><div style="{c}">{S}</div><p>after</p>' for c in _split(_PLAIN)}
SHOWN |= {
    f"sheet {c}": f'<style>{c}</style><p>before</p><div class="a"><div class="x" id="y" data-q="1">{S}</div></div><p>after</p>'
    for c in _split(_PLAIN_SHEETS)
}
SHOWN |= {
    "centered in a box": f'<div style="position:relative;height:60px"><div style="position:absolute;top:50%;transform:translateY(-50%)">{S}</div></div>',
    "after a hidden part": f"<div hidden>a</div>{S}",
    "after a hidden line break": f"<br hidden>{S}",
    "an open dialog": f"<dialog open>{S}</dialog>",
    "details, which a reader can open": f"<details open><summary>q</summary>{S}</details>",
    "text for eyes only": f'<p aria-hidden="true">{S}</p>',
    "after a drawing that closes itself": f"<svg/><p>{S}</p>",
    "a definition": f"<dl><dt>a</dt><dd>{S}</dd></dl>",
    "a table with a caption": f"<table><caption>{S}</caption><tr><td>a</td></tr></table>",
    "a label": f"<label>{S}</label>",
    "preformatted": f"<pre>{S}</pre>",
    "ruby": f"<ruby>a<rt>{S}</rt></ruby>",
    "white in a dark table": f'<table bgcolor="#102030"><tr><td><font color="white">{S}</font></td></tr></table>',
    "dark on white in a dark box": f'<div style="background:#112"><p style="background:#fff;color:#000">{S}</p></div>',
}


def page(body: str) -> str:
    return f'<!DOCTYPE html><html><head><title>T</title><meta name="updated" content="2026-01-01"></head><body>{body}</body></html>'
