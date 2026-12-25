// How one answer came about, for the people who have to stand behind it.

import type { Reply } from "./api";
import { internalStamp } from "./article";
import { articleTitles, checkForm } from "./checks";
import { button, count, el } from "./dom";
import { attempt, desk, told } from "./frame";

export interface Turn {
  question: string; standalone: string; reply: Reply; asked: string; helpful: boolean | null; viewer: string;
  trace: { withheld?: [string, string][]; attempts?: number; model?: string; ms?: number };
  why: {
    passages: { article: string; title: string; heading: string; score: number; internal: boolean; used: boolean; state: string }[];
    sentences: { text: string; sources: number[]; figures: string[] }[];
    suggested: string[];
  };
}

function reasons(turn: Turn): HTMLElement {
  const { why, trace, reply } = turn;
  const box = el("div", "why");
  if (turn.standalone !== turn.question) box.append(el("h4", "", "The question was understood as"), el("p", "", turn.standalone));
  const used = why.passages.filter((p) => p.used).length;
  if (why.passages.length) {
    box.append(el("h4", "", `The search found ${count(why.passages.length, "passage")}${reply.kind === "answer" ? `, and the answer rests on ${used}` : ""}`));
    const list = el("ol", "passages");
    for (const p of why.passages) {
      const name = el("span", "", button(p.title, "link doc-title", () => desk.go("articles", p.article)));
      if (p.heading) name.append(el("span", "note", ` ${p.heading}`));
      if (p.internal) name.append(" ", internalStamp());
      if (p.state === "changed") name.append(el("span", "note", " (changed since)"));
      if (p.state === "gone") name.append(el("span", "note", " (no longer there)"));
      list.append(el("li", p.used ? "used" : "", name));
    }
    box.append(list);
  }
  if (why.sentences.length) {
    box.append(el("h4", "", "Each sentence was compared with its passage"));
    const list = el("ul", "checked");
    for (const s of why.sentences) {
      const found = s.figures.length ? `${s.figures.map((f) => `“${f}”`).join(" and ")} ${s.figures.length === 1 ? "is" : "are"} there, word for word or as the same figure.` : "Its words are there. It holds no figure.";
      list.append(el("li", "", s.text, el("span", "note", ` ${found}`)));
    }
    box.append(list);
  }
  if (trace.withheld?.length) {
    box.append(el("h4", "", "This was left out"));
    for (const [text, why] of trace.withheld) box.append(el("p", "withheld", text ? el("s", "", text) : "", ` ${why.charAt(0).toUpperCase()}${why.slice(1)}.`));
  }
  const facts = [trace.model === "offline" ? "No model was used" : trace.model ?? "", trace.attempts ? count(trace.attempts, "try", "tries") : "", trace.ms === undefined ? "" : `${(trace.ms / 1000).toFixed(1)} s`];
  box.append(el("p", "note", facts.filter(Boolean).join(", ")));
  return box;
}

export function explained(turn: Turn): HTMLElement {
  const open = el("details", "explain", el("summary", "", "Why this answer?"));
  open.addEventListener("toggle", () => { if (open.open && open.childElementCount === 1) open.append(reasons(turn)); });
  const box = el("div", "turn-tools", open);
  const save = button("Save as a test", "link", () => void attempt(save, async () => {
    if (box.querySelector(".check-form")) return;
    const titles = await articleTitles();
    const { reply } = turn;
    const form = checkForm(
      { question: turn.standalone, viewer: turn.viewer === "customer" ? "customer" : "agent", expect: reply.kind, article: reply.kind === "answer" ? reply.sources[0]?.article ?? "" : "", says: turn.why.suggested },
      titles, () => form.replaceWith(told("Saved. It is asked again whenever an article changes.")), () => form.remove());
    box.append(form);
  }));
  open.after(save);
  return box;
}
