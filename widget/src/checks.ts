// Questions that are asked again after every change, with what the answer has to say.

import type { Reply } from "./api";
import { button, count, el, moment } from "./dom";
import { articleLink, attempt, call, choice, field, page, told } from "./frame";

export interface Check { id: string; question: string; viewer: string; expect: string; article: string; says: string[]; made: string; ran: string; problems: string[] }
type Wanted = Pick<Check, "question" | "viewer" | "expect" | "article" | "says">;

const EXPECT: [string, string][] = [["answer", "Answer it"], ["no_answer", "Not answer it"], ["clarify", "Ask back"]];

/** `titles` gives the articles to choose from. `done` gets the new list of tests. */
export function checkForm(start: Partial<Wanted>, titles: [string, string][], done: (all: Check[]) => void, cancel: () => void): HTMLElement {
  const question = el("input");
  question.maxLength = 1000;
  question.value = start.question ?? "";
  const viewer = choice([["customer", "A customer"], ["agent", "An agent, with internal articles"]], start.viewer);
  const expect = choice(EXPECT, start.expect);
  const article = choice([["", "Any article"], ...titles], start.article);
  const says = el("input");
  says.value = (start.says ?? []).join("; ");
  says.placeholder = "14 days; in writing";
  const id = `check-${Math.random().toString(36).slice(2, 8)}`;
  const only = el("div", "field-pair", field("It has to say (separate with ;)", says, `${id}-says`), field("Resting on", article, `${id}-article`));
  const sync = (): void => { only.hidden = expect.value !== "answer"; };
  expect.addEventListener("change", sync);
  sync();
  const send = el("button", "primary", "Save the test");
  send.type = "submit";
  const ends = el("div", "actions", send, button("Cancel", "quiet", cancel));
  const form = el("form", "check-form",
    field("Question", question, `${id}-question`),
    el("div", "field-pair", field("Asked by", viewer, `${id}-viewer`), field("The bot should", expect, `${id}-expect`)),
    only, ends);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const answered = expect.value === "answer";
    void attempt(ends, async () => done(await call<Check[]>("POST", "/api/desk/checks", {
      question: question.value, viewer: viewer.value, expect: expect.value, article: answered ? article.value : "",
      says: answered ? says.value.split(";").map((s) => s.trim()).filter(Boolean) : [],
    })));
  });
  return form;
}

export async function articleTitles(): Promise<[string, string][]> {
  return (await call<{ id: string; title: string }[]>("GET", "/api/desk/articles")).map((a) => [a.id, a.title]);
}

function wanted(check: Check, titles: Map<string, string>): HTMLElement {
  const line = el("p", "note", check.viewer === "agent" ? "Asked by an agent. " : "");
  if (check.expect !== "answer") {
    line.append(check.expect === "clarify" ? "The bot should ask back." : "The bot should not answer.");
    return line;
  }
  line.append("Should be answered");
  if (check.says.length) line.append(` and say ${check.says.map((s) => `“${s}”`).join(" and ")}`);
  if (check.article) line.append(", from ", articleLink(check.article, titles.get(check.article) ?? check.article));
  line.append(".");
  return line;
}

export async function checksPage(note?: HTMLElement): Promise<void> {
  const [checks, names] = await Promise.all([call<Check[]>("GET", "/api/desk/checks"), articleTitles()]);
  draw(checks, names, note);
}

function draw(checks: Check[], names: [string, string][], note?: HTMLElement): void {
  const titles = new Map(names);
  const tools = el("div", "actions");
  const place = el("div");
  const add = button(checks.length ? "Add a test" : "Add the first test", checks.length ? "option" : "primary", () => {
    if (place.childElementCount) return;
    place.append(checkForm({}, names, (all) => draw(all, names, told("Saved. Run it to see whether it passes.")), () => place.replaceChildren()));
    place.querySelector("input")?.focus();
  });
  if (!checks.length) {
    tools.append(add);
    page("No tests yet", ...(note ? [note] : []),
      el("p", "empty", "Save questions whose answer must stay right, such as the refund period. They are asked again whenever you change an article, before the change is published."), tools, place);
    return;
  }
  const rows = new Map<string, HTMLElement>();
  const list = el("div", "rows");
  const row = (check: Check, reply?: Reply): HTMLElement => {
    const state = !check.ran ? el("span", "row-facts", "Not run yet") : check.problems.length ? el("span", "stamp", "Fails") : el("span", "row-facts", `Passed ${moment(check.ran)}`);
    const made = el("div", "row check-row", el("div", "check-head", el("span", "row-title", check.question), state), wanted(check, titles));
    if (check.ran && check.problems.length) {
      for (const problem of check.problems) made.append(el("p", "problem", `${problem}.`));
      if (reply) made.append(el("p", "note", `The bot said: ${reply.kind === "answer" ? reply.sentences.map((s) => s.text).join(" ") : reply.message}`));
    }
    const once = button("Run", "quiet", () => {
      if (once.disabled) return;
      once.disabled = true; // every run is a question to the bot
      void attempt(ends, () => run(check)).finally(() => { once.disabled = false; });
    });
    const ends = el("div", "actions", once,
      button("Remove", "quiet", () => void attempt(ends, async () => draw(await call<Check[]>("DELETE", `/api/desk/checks/${check.id}`), names))));
    made.append(ends);
    rows.get(check.id)?.replaceWith(made);
    rows.set(check.id, made);
    return made;
  };
  const run = async (check: Check): Promise<void> => {
    const { reply, ...done } = await call<Check & { reply: Reply }>("POST", `/api/desk/checks/${check.id}/run`);
    checks = checks.map((c) => (c.id === done.id ? done : c));
    row(done, reply);
    const head = document.querySelector("#main > h1");
    if (head && list.isConnected) head.textContent = title();
  };
  const title = (): string => {
    const ran = checks.filter((c) => c.ran), failed = ran.filter((c) => c.problems.length);
    if (!ran.length) return `${count(checks.length, "test")}, not run yet`;
    return failed.length ? `${failed.length} of ${count(ran.length, "test")} ${failed.length === 1 ? "fails" : "fail"}` : `All ${count(ran.length, "test")} pass`.replace("All 1 test pass", "The test passes");
  };
  const all = button("Run all tests", "primary", () => void attempt(tools, async () => {
    all.disabled = true;
    try {
      let n = 0;
      for (const check of [...checks]) {
        if (!tools.isConnected) return; // somebody went to another page: each test costs an answer
        all.textContent = `Running ${++n} of ${checks.length}`;
        await run(check);
      }
      const head = document.querySelector("#main > h1");
      if (head && tools.isConnected) head.textContent = title();
    } finally {
      all.disabled = false;
      all.textContent = "Run all tests";
    }
  }));
  tools.append(all, add);
  for (const check of checks) list.append(row(check));
  page(title(), ...(note ? [note] : []), el("p", "intro", "These questions are asked again whenever you change an article, before the change is published. An answer is judged by comparing it with what you wrote here, not by another AI."), tools, place, list);
}
