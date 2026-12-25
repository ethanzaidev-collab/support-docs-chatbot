// A help article as a page, with the cited words marked.

import type { Article, Block } from "./api";
import { day, el } from "./dom";

export const internalStamp = (): HTMLElement => el("span", "stamp", "Internal");

function marked(text: string, quote: string): (Node | string)[] {
  const at = quote ? text.indexOf(quote) : -1;
  if (at < 0) return [text];
  return [text.slice(0, at), el("mark", "", quote), text.slice(at + quote.length)];
}

function blocks(items: Block[], quote: string): HTMLElement[] {
  const out: HTMLElement[] = [];
  let kind = ""; // of the list or table that is being filled
  let holder: HTMLElement = el("ul");
  const into = (wanted: string, tag: "ul" | "ol" | "table"): void => {
    if (kind === wanted) return;
    kind = wanted;
    holder = el(tag);
    out.push(tag === "table" ? el("div", "scroll", holder) : holder);
  };
  for (const block of items) {
    if (block.kind === "item") {
      into("item", "ul");
      holder.append(el("li", "", ...marked(block.text, quote)));
    } else if (block.kind === "step") {
      into("step", "ol");
      const bare = (t: string): string => t.replace(/^\d+\. /, ""); // the list draws its own numbers
      holder.append(el("li", "", ...marked(bare(block.text), bare(quote))));
    } else if (block.kind === "header" || block.kind === "row") {
      into("table", "table");
      const hit = block.kind === "row" && quote !== "" && block.text.includes(quote);
      holder.append(el("tr", hit ? "hit" : "", ...block.cells.map((c) => el(block.kind === "header" ? "th" : "td", "", c))));
    } else {
      kind = "";
      out.push(el("p", "", ...marked(block.text, quote)));
    }
  }
  return out;
}

export function articlePage(article: Article, cited?: { anchor: string; quote: string }): HTMLElement {
  const facts = el("p", "facts", `Updated ${day(article.updated)}`);
  if (article.internal) facts.append(internalStamp());
  const page = el("article", "doc", el("h2", "", article.title), facts);
  for (const section of article.sections) {
    const here = section.anchor === cited?.anchor;
    const part = el("section", here ? "here" : "");
    if (section.heading) part.append(el("h3", "", section.heading));
    part.append(...blocks(section.blocks, here ? (cited?.quote ?? "") : ""));
    page.append(part);
  }
  return page;
}

/** Bring the marked words into view, or at least their section. */
export function showMark(pane: HTMLElement): void {
  (pane.querySelector("mark, tr.hit") ?? pane.querySelector(".here"))?.scrollIntoView({ block: "center" });
}
