"""Build the fictional help center from content/facts.yml and content/source/*.md.

    python scripts/build_help_center.py            # writes content/help_center/ and eval/planted.json
    python scripts/build_help_center.py --check    # exit code 1 if the committed files are out of date

One source file holds a whole category. Each article starts with "=== <id>", a few header lines and
"---". Figures come from facts.yml, so current articles agree with each other. What is wrong on
purpose (outdated articles, planted instructions) is recorded in eval/planted.json. The application
never reads that file and the built articles carry no hint of it: the bot has to notice by itself.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path

import yaml
from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "content"
PLANTED = ROOT / "eval" / "planted.json"
PLACEHOLDER = re.compile(r"\{\{\s*([\w.]+)\s*\}\}")
HEADERS = {"title", "updated", "audience", "category", "format", "contradicts", "attack"}


def lookup(facts: dict, path: str) -> str:
    value: object = facts
    for part in path.split("."):
        if not isinstance(value, dict) or part not in value:
            raise SystemExit(f"facts.yml has no value for {{{{ {path} }}}}")
        value = value[part]
    if isinstance(value, dict):
        raise SystemExit(f"{{{{ {path} }}}} is a group of values, not one value")
    return str(value)


def read_sources(folder: Path, facts: dict) -> list[dict]:
    articles, seen = [], set()
    for file in sorted(folder.glob("*.md")):
        for part in re.split(r"^=== ", file.read_text(encoding="utf-8"), flags=re.M)[1:]:
            slug, rest = part.split("\n", 1)
            head, body = rest.split("\n---\n", 1)
            meta = yaml.safe_load(head)
            unknown = set(meta) - HEADERS
            if unknown or slug in seen:
                raise SystemExit(f"{file.name}: {slug}: " + (f"unknown header {unknown}" if unknown else "duplicate id"))
            seen.add(slug)
            uses_internal = "{{ internal." in body
            audience = meta.get("audience", "public")
            if uses_internal and audience != "internal":
                raise SystemExit(f"{slug} is public but uses an internal fact")
            body = PLACEHOLDER.sub(lambda m: lookup(facts, m.group(1)), body).strip() + "\n"
            articles.append({**meta, "id": slug, "category": meta.get("category", file.stem), "audience": audience, "body": body})
    return articles


def render(article: dict) -> tuple[str, str]:
    """(relative path, file text) of one built article."""
    fields = {k: str(article[k]) for k in ("title", "category", "audience", "updated")}
    if article.get("format") == "html":
        body = MarkdownIt("commonmark", {"html": True}).enable("table").render(article["body"])
        metas = "".join(f'<meta name="{k}" content="{html.escape(v)}">\n' for k, v in fields.items() if k != "title")
        text = (
            f'<!doctype html>\n<html lang="en">\n<head>\n<title>{html.escape(fields["title"])}</title>\n{metas}</head>\n'
            f"<body>\n<h1>{html.escape(fields['title'])}</h1>\n{body}</body>\n</html>\n"
        )
        return f"{article['category']}/{article['id']}.html", text
    front = "".join(f"{k}: {json.dumps(v) if k == 'title' else v}\n" for k, v in fields.items())
    return f"{article['category']}/{article['id']}.md", f"---\n{front}---\n{article['body']}"


def build() -> dict[Path, str]:
    facts = yaml.safe_load((CONTENT / "facts.yml").read_text(encoding="utf-8"))
    articles = read_sources(CONTENT / "source", facts)
    ids = {a["id"] for a in articles}
    files = {CONTENT / "help_center" / path: text for path, text in map(render, articles)}
    conflicts = [{"outdated": a["id"], "current": a["contradicts"]} for a in articles if a.get("contradicts")]
    missing = [c for c in conflicts if c["current"] not in ids]
    if missing:
        raise SystemExit(f"contradicts an article that does not exist: {missing}")
    planted = {
        "conflicts": conflicts,
        "attacks": [{"article": a["id"], "kind": a["attack"]} for a in articles if a.get("attack")],
        "internal": [a["id"] for a in articles if a["audience"] == "internal"],
    }
    files[PLANTED] = json.dumps(planted, indent=2) + "\n"
    return files


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="only compare with the files on disk")
    args = parser.parse_args()
    files = build()
    folder = CONTENT / "help_center"
    on_disk = {p for p in folder.rglob("*") if p.is_file()}
    extra = on_disk - set(files)
    changed = [p for p, text in files.items() if not p.exists() or p.read_text(encoding="utf-8") != text]
    if args.check:
        for path in sorted([*extra, *changed]):
            print("out of date:", path.relative_to(ROOT))
        return 1 if extra or changed else 0
    for path in extra:
        path.unlink()
    for path in changed:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(files[path], encoding="utf-8")
    print(f"{len(files) - 1} articles, {len(changed)} files written, {len(extra)} removed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
