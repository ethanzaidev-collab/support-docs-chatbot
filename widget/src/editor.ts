// Changing an article: the text, what readers will see, and what the change would do to answers before it is published.

import { type Article, Problem, type Reply } from "./api";
import { articlePage } from "./article";
import { button, count, el, moment } from "./dom";
import { type Conflict, type Opened, type Saved, articleLink, aside, attempt, call, desk, leaving, main, page, told } from "./frame";

interface Row { question: string; viewer: string; check: string | null; before: Reply; after: Reply; result: string; problems: string[]; changed: "facts" | "wording" | "" }
type Piece = [string, boolean];
interface Trial { looked_at: number; touched: number; not_run: number; rows: Row[]; lines: { old: Piece[]; new: Piece[] }[]; conflicts: Conflict[]; settled: Conflict[] }
interface Version { version: number; title: string; saved: string }

export function draft(topic: string): Opened {
  const name = topic.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60);
  const today = new Date().toISOString().slice(0, 10);
  return { id: name || "new-article", source: `---\ntitle: ${JSON.stringify(topic.replace(/\?$/, ""))}\ncategory: general\naudience: public\nupdated: ${today}\n---\n\n`, format: "md", version: 0, flags: [] };
}

/** Two texts with the words marked that only one of them has. */
function compared(before: string, after: string): [(Node | string)[], (Node | string)[]] {
  const a = before.match(/\S+\s*/g) ?? [], b = after.match(/\S+\s*/g) ?? [];
  const same = (x?: string, y?: string): boolean => x?.trim() === y?.trim();
  const long: number[][] = Array.from({ length: a.length + 1 }, () => new Array<number>(b.length + 1).fill(0));
  for (let i = a.length - 1; i >= 0; i--) for (let j = b.length - 1; j >= 0; j--) long[i]![j] = same(a[i], b[j]) ? long[i + 1]![j + 1]! + 1 : Math.max(long[i + 1]![j]!, long[i]![j + 1]!);
  if (long[0]![0]! < 0.4 * Math.max(a.length, b.length)) return [[before], [after]]; // too different for marks to help
  const left: (Node | string)[] = [], right: (Node | string)[] = [];
  let i = 0, j = 0;
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && same(a[i], b[j])) { left.push(a[i++]!); right.push(b[j++]!); }
    else if (j >= b.length || (i < a.length && long[i + 1]![j]! >= long[i]![j + 1]!)) left.push(el("s", "", a[i++]!.trimEnd()), " ");
    else right.push(el("mark", "", b[j++]!.trimEnd()), " ");
  }
  return [left, right];
}

const said = (reply: Reply): string => (reply.kind === "answer" ? reply.sentences.map((s) => s.text).join(" ") : reply.message);

function verdict(row: Row): HTMLElement {
  if (row.result === "breaks") return el("span", "stamp", "Breaks a test");
  if (row.result === "still_fails") return el("span", "stamp", "Still fails its test");
  if (row.result === "fixed") return el("span", "verdict", "Fixes a test");
  const what = { facts: "Says something else", wording: "Same facts, other words", "": "Stays the same" }[row.changed];
  return el("span", "verdict", row.result === "passes" ? `${what}, and its test passes` : what);
}

function comparison(row: Row): HTMLElement {
  const [before, after] = compared(said(row.before), said(row.after));
  const box = el("section", "comparison", el("div", "comparison-head", el("h3", "", row.question), verdict(row)));
  if (row.viewer !== "customer") box.append(el("p", "note", `Asked by an ${row.viewer}`));
  box.append(el("div", "sides", el("div", "side", el("p", "note", "Now"), el("p", "", ...before)), el("div", "side", el("p", "note", "After this change"), el("p", "", ...after))));
  for (const problem of row.problems) box.append(el("p", "problem", `${problem}.`));
  return box;
}

/** What a change would do, with everything that needs a second look on top. */
export function trialResult(trial: Trial, self: string): { headline: string; breaks: number; parts: HTMLElement[] } {
  const breaks = trial.rows.filter((r) => r.result === "breaks").length;
  const other = trial.rows.filter((r) => r.changed === "facts").length;
  const headline = breaks ? `${count(breaks, "test")} would break` : other ? `${count(other, "answer")} would change` : "No answer would change";
  const parts: HTMLElement[] = [];
  let looked = `Looked at ${count(trial.looked_at, "question")}: the saved tests, and what was asked lately.`;
  if (trial.looked_at) looked += trial.touched ? ` For ${trial.touched} of them the bot would read something else than now.` : " None of them reads this text.";
  if (trial.not_run) looked += ` ${count(trial.not_run, "more question")} would be affected and ${trial.not_run === 1 ? "was" : "were"} not tried.`;
  parts.push(el("p", "intro", looked));
  const clash = (c: Conflict, text: string): HTMLElement => {
    const [mine, theirs] = c.newer.article === self ? [c.newer, c.older] : [c.older, c.newer];
    return el("p", "notice", text, articleLink(theirs.article, theirs.title), `: “${theirs.says}” there, “${mine.says}” here.`);
  };
  parts.push(...trial.conflicts.map((c) => clash(c, "It would contradict ")), ...trial.settled.filter((c) => !trial.conflicts.some((n) => n.newer.article === c.newer.article && n.older.article === c.older.article)).map((c) => clash(c, "It ends the contradiction with ")));
  const shown = trial.rows.filter((r) => r.changed || r.result === "breaks" || r.result === "still_fails" || r.result === "fixed");
  parts.push(...shown.map(comparison));
  const calm = trial.rows.length - shown.length;
  if (calm) parts.push(el("p", "note", `${count(calm, "answer")} ${calm === 1 ? "stays" : "stay"} the same.`));
  return { headline, breaks, parts };
}

function changedLines(lines: Trial["lines"]): HTMLElement {
  const box = el("div", "changed-lines");
  for (const line of lines.slice(0, 30)) {
    if (line.old.length) box.append(el("p", "", ...line.old.map(([text, changed]) => (changed ? el("s", "", text) : text))));
    if (line.new.length) box.append(el("p", "", ...line.new.map(([text, changed]) => (changed ? el("mark", "", text) : text))));
  }
  if (lines.length > 30) box.append(el("p", "note", `${count(lines.length - 30, "more line")} changed.`));
  return box;
}

/** Take an article out, and offer to put it back while the note is on the page. */
export async function retire(id: string, title: string, back: () => void): Promise<HTMLElement> {
  await call("DELETE", `/api/desk/articles/${id}`);
  desk.counts();
  const note = told(`“${title}” is retired. The bot no longer finds it. `);
  note.append(button("Bring it back", "link", () => void attempt(note, async () => {
    const [last] = await call<Version[]>("GET", `/api/desk/articles/${id}/versions`);
    const old = await call<{ source: string; format: string }>("GET", `/api/desk/articles/${id}/versions/${last?.version}`);
    await call("PUT", `/api/desk/articles/${id}`, { source: old.source, format: old.format, version: 0 });
    desk.counts();
    back();
  })));
  return note;
}

/** `proposed` is a text to start from instead of the saved one. It is tried out at once. */
export function editor(opened: Opened, proposed?: string): void {
  const isNew = opened.version === 0;
  let id = opened.id;
  let version = opened.version;
  let before = opened.source;
  let format = opened.format;
  const source = el("textarea", "editor-text");
  const kept = aside.get(opened.id); // written before the sign-in ended
  aside.delete(opened.id);
  source.value = kept ?? proposed ?? opened.source;
  source.spellcheck = true;
  source.id = "source-text";
  const name = el("input");
  name.value = opened.id;
  name.id = "article-id";
  name.maxLength = 100;
  const paper = el("div", "paper");
  const notes = el("div", "editor-notes");
  const below = el("section", "trial");
  below.hidden = true;
  const url = (): string => {
    const short = version === 0 ? name.value.trim() : id;
    if (!short) throw new Problem("Give the article a short name first. It becomes part of its address: letters, digits and hyphens.", 422);
    return `/api/desk/articles/${encodeURIComponent(short)}`;
  };
  leaving.unsaved = () => source.isConnected && source.value !== before;
  leaving.putAside = () => { if (source.value !== before) aside.set(id, source.value); };
  const body = (): object => ({ source: source.value, format, version });
  const show = (article: Article, flags: string[]): void => {
    paper.replaceChildren(articlePage(article));
    notes.replaceChildren(...flags.map((f) => el("p", "notice", f)));
  };
  let round = 0;
  const preview = async (): Promise<void> => {
    const mine = ++round;
    try {
      const shown = await call<{ article: Article; flags: string[] }>("POST", `${url()}/preview`, body());
      if (mine === round) show(shown.article, shown.flags);
    } catch (error) {
      if (mine === round) notes.replaceChildren(el("p", "problem", (error as Error).message));
    }
  };
  let timer = 0;
  const changed = (): void => {
    below.hidden = true; // what was tried is not what stands here any more
    compare.disabled = publishNow.disabled = !isNew && source.value === before;
    window.clearTimeout(timer);
    timer = window.setTimeout(() => void preview(), 400);
  };
  source.addEventListener("input", changed);
  name.addEventListener("input", changed);

  let saving = false;
  const publish = async (): Promise<void> => {
    if (saving) return; // a second click while the first is on its way
    saving = true;
    try {
      await publishOnce();
    } finally {
      saving = false;
    }
  };
  const publishOnce = async (): Promise<void> => {
    window.clearTimeout(timer);
    round += 1;
    const done = await call<Saved>("PUT", url(), body());
    id = done.article.id;
    version = done.article.version;
    before = (await call<Opened>("GET", `/api/desk/articles/${done.article.id}`)).source;
    source.value = before;
    name.disabled = true;
    changed();
    window.clearTimeout(timer);
    show(done.article, done.flags);
    const clash = done.conflicts.map((c) => (c.newer.article === done.article.id ? c.older.title : c.newer.title));
    notes.prepend(told(`Published as version ${version}. The next answer uses this text.`), ...(clash.length ? [el("p", "notice", `It contradicts: ${[...new Set(clash)].join(", ")}.`)] : []));
    main.scrollTop = 0;
    desk.counts();
  };

  const open = (...children: Node[]): void => {
    below.replaceChildren(...children);
    below.hidden = false;
    below.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  };

  const takeOut = async (): Promise<void> => {
    const title = paper.querySelector("h2")?.textContent ?? opened.id;
    page("Article retired", await retire(opened.id, title, () => void call<Opened>("GET", `/api/desk/articles/${opened.id}`).then((back) => editor(back))),
      el("div", "actions", button("Back to all articles", "option", () => desk.go("articles"))));
  };

  /** Ask the saved and recent questions again, with this text or with no such article at all. */
  const tryOut = (without = false): Promise<void> => attempt(bar, async () => {
    const pressed = without ? out : compare, label = pressed.textContent;
    pressed.disabled = true;
    pressed.textContent = "Asking the bot again";
    const [tried, at] = [source.value, url()];
    try {
      const trial = await call<Trial>("POST", `${at}/trial`, without ? { source: null, version } : body());
      if (source.value !== tried || url() !== at) { // the button below the result would publish something that was never tried
        open(el("h2", "", "The text has changed in the meantime"), el("p", "intro", "What was tried is not what stands here now. Select “See what changes” again when you are done."));
        return;
      }
      const { headline, breaks, parts } = trialResult(trial, opened.id);
      const doing = `${without ? "Retire it" : "Publish"}${breaks ? " anyway" : ""}`;
      const go = button(doing, breaks ? "option" : "primary", () => void attempt(ends, without ? takeOut : publish));
      const ends = el("div", "actions", go, button("Go on editing", breaks ? "primary" : "quiet", () => { below.hidden = true; source.focus(); }));
      open(el("h2", "", without ? `Without this article, ${headline.replace(/^No /, "no ")}` : headline), parts[0]!,
        ...(trial.lines.length && !isNew && !without ? [changedLines(trial.lines)] : []), ...parts.slice(1), ends);
    } finally {
      pressed.disabled = false;
      pressed.textContent = label;
    }
  });
  const compare = button("See what changes", "primary", () => void tryOut());
  const out = button("Retire this article", "quiet", () => void tryOut(true));
  const publishNow = button("Publish without checking", "quiet", () => void attempt(bar, publish));
  compare.disabled = publishNow.disabled = !isNew && source.value === before;

  const history = async (): Promise<void> => {
    const versions = await call<Version[]>("GET", `/api/desk/articles/${opened.id}/versions`);
    const list = el("ul", "versions");
    for (const v of versions) {
      const item = el("li", "", el("span", "", el("strong", "", `Version ${v.version}`), `, saved ${moment(v.saved)}`));
      if (v.version === version) item.append(el("span", "note", "This is what the bot reads now"));
      else item.append(button("Bring this text back", "option", () => void attempt(item, async () => {
        const old = await call<{ source: string; format: "md" | "html" }>("GET", `/api/desk/articles/${opened.id}/versions/${v.version}`);
        source.value = old.source;
        format = old.format;
        changed();
        await tryOut();
      })));
      list.append(item);
    }
    open(el("h2", "", "Earlier versions"), el("p", "intro", "A text that comes back is tried out first, like any other change."), list);
  };

  const bar = el("div", "actions", compare, publishNow);
  if (!isNew) bar.append(button("Earlier versions", "quiet", () => void attempt(bar, history)), out);
  const label = el("label", "", "Text, with its title, audience and date at the top");
  label.htmlFor = "source-text";
  const left = el("div", "editor-side");
  if (isNew) {
    const short = el("label", "", "Short name for the address, such as gift-cards");
    short.htmlFor = "article-id";
    left.append(short, name);
  }
  left.append(label, source, bar);
  page(isNew ? "New article" : "Edit an article", button("Back to all articles", "link back", () => desk.go("articles")), el("div", "editor", left, el("div", "editor-side", el("p", "note", "What readers and the bot see"), notes, paper)), below);
  void preview();
  if (proposed !== undefined) void tryOut();
}
