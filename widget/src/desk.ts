// The staff pages: ask as an agent, tickets, conversations, and the state of the help center.

import { type Article, Problem, type Reply, client } from "./api";
import { articlePage, internalStamp } from "./article";
import { ChatView } from "./chatview";
import { button, count, day, el, get, moment } from "./dom";

interface Me { role: "agent" | "admin"; brand: string; model: string; search: string; sends_to: string }
interface Ticket {
  id: string; opened: string; status: "open" | "solved"; delivery: string; question: string; contact: string; reason: string;
  summary: { customer: string; outcome: string; help_desk: string }[]; articles_shown: { article: string; title: string }[];
}
interface Listed { ref: string; viewer: string; started: string; turns: number; first_question: string; answered: number; unanswered: number }
interface Turn { question: string; standalone: string; reply: Reply; asked: string; trace: { hits?: [string, number, number][]; withheld?: [string, string][]; attempts?: number; model?: string; ms?: number } }
interface Gap { topic: string; questions: string[]; times: number; conversations: number; last: string; closest: { article: string; title: string; internal: boolean } | null }
interface Side { article: string; title: string; heading: string; updated: string; internal: boolean; text: string; says: string }
interface Conflict { key: string; settled: boolean; newer: Side; older: Side }
interface Row { id: string; title: string; category: string; audience: string; updated: string; version: number; flags: string[]; cited: number }
interface Opened { id: string; source: string; format: "md" | "html"; version: number; flags: string[] }

const KEY = "supportbot.token";
let token: string | null = null;
let me: Me | null = null;
const call = client(() => token);
const main = get("main");

function keep(value: string | null): void {
  token = value;
  try {
    if (value) sessionStorage.setItem(KEY, value);
    else sessionStorage.removeItem(KEY);
  } catch {
    // Without storage the sign-in lasts until the page is reloaded.
  }
}

function page(title: string, ...children: (Node | string)[]): void {
  main.replaceChildren(el("h1", "", title), ...children);
}

const told = (text: string): HTMLElement => {
  const note = el("p", "told", text);
  note.setAttribute("role", "status");
  return note;
};

/** Run something that talks to the server, and say on the page if it fails. */
async function attempt(near: HTMLElement, work: () => Promise<void>): Promise<void> {
  near.parentElement?.querySelectorAll(":scope > .problem").forEach((n) => n.remove());
  try {
    await work();
  } catch (error) {
    if (error instanceof Problem && error.status === 401) return signIn("Your sign-in has ended. Enter the token again.");
    near.after(el("p", "problem", (error as Error).message));
  }
}

// --- pages -----------------------------------------------------------------------------------------

function askPage(): void {
  const log = el("div", "log");
  log.setAttribute("role", "log");
  log.tabIndex = 0;
  const input = el("textarea");
  input.id = "message";
  input.rows = 1;
  input.maxLength = 1000;
  input.placeholder = "Type a question";
  const label = el("label", "unseen", "Your question");
  label.htmlFor = "message";
  const send = el("button", "primary", "Ask");
  send.type = "submit";
  const form = el("form", "ask", label, input, send);
  const pane = el("aside", "source");
  pane.hidden = true;
  const frame = el("div", "ask-page");
  const head = el("header", "", el("h1", "", "Ask as a colleague"), button("Start over", "quiet", () => chat.restart()));
  frame.append(el("div", "chat", head, log, form), pane);
  main.replaceChildren(frame);
  const chat = new ChatView(
    { log, form, input, send, pane },
    {
      call,
      lead: "Here the bot also reads internal articles. They are stamped, so you can tell what must not go to a customer.",
      examples: ["Can I approve a refund 45 days after the charge?", "How much discount may I give?", "Is a desktop app planned?"],
      onPane: (open) => frame.classList.toggle("wide", open),
    },
  );
  chat.restart();
}

async function ticketsPage(): Promise<void> {
  const tickets = await call<Ticket[]>("GET", "/api/desk/tickets");
  const open = tickets.filter((t) => t.status === "open");
  const solved = tickets.filter((t) => t.status === "solved");
  if (!tickets.length) {
    page("Tickets", el("p", "empty", "No tickets yet. One is opened when a customer chooses “Pass this to a person” in the chat."));
    return;
  }
  const list = (items: Ticket[]): HTMLElement => el("div", "rows", ...items.map(ticketRow));
  page(open.length ? `${count(open.length, "ticket")} waiting for a person` : "All tickets are solved", list(open));
  if (solved.length) main.append(el("h2", "", "Solved"), list(solved));
}

function ticketRow(ticket: Ticket): HTMLElement {
  const said = el("dl", "transcript");
  for (const turn of ticket.summary) said.append(el("dt", "", turn.customer), el("dd", "", turn.help_desk));
  const actions = el("div", "actions");
  const change = (path: string, method: string, body?: object): Promise<void> =>
    attempt(actions, async () => {
      row.replaceWith(ticketRow(await call<Ticket>(method, `/api/desk/tickets/${ticket.id}${path}`, body)));
      void counts();
    });
  const next = ticket.status === "open" ? "solved" : "open";
  actions.append(button(next === "solved" ? "Mark as solved" : "Open again", next === "solved" ? "primary" : "option", () => void change("", "PATCH", { status: next })));
  const facts = [`${ticket.id}, ${moment(ticket.opened)}`, ticket.contact ? `Reply to ${ticket.contact}` : "No address given"];
  const [state, system = "", number = ""] = ticket.delivery.split(":");
  if (state === "sent") facts.push(system === "zendesk" ? `In Zendesk as number ${number}` : "Sent to the webhook");
  if (ticket.delivery.startsWith("failed")) {
    facts.push(`Not delivered: ${ticket.delivery.slice(7)}`);
    actions.append(button("Send again", "option", () => void change("/send", "POST")));
  }
  const row = el("details", "row stacked", el("summary", "", el("span", "row-title", ticket.question), el("span", "row-facts", facts.join(". "))), said);
  if (ticket.articles_shown.length) row.append(el("p", "note", `Articles the customer has seen: ${ticket.articles_shown.map((a) => a.title).join(", ")}`));
  row.append(actions);
  return row;
}

const OUTCOMES: [string, string, string][] = [
  ["answer", "answered", "pen"],
  ["clarify", "asked back", "mid"],
  ["not_in_docs", "not in the articles", "gap"],
  ["not_supported", "not confirmed", "gap"],
  ["out_of_scope", "off topic", "mid"],
  ["unavailable", "model unavailable", "gap"],
];

async function conversationsPage(unanswered = false): Promise<void> {
  const data = await call<{ totals: Record<string, number>; conversations: Listed[] }>("GET", `/api/desk/conversations?unanswered=${unanswered}`);
  const all = Object.values(data.totals).reduce((a, b) => a + b, 0);
  if (!all) {
    page("Conversations", el("p", "empty", "No customer has asked anything yet."));
    return;
  }
  const bar = el("div", "bar");
  const key = el("ul", "bar-key");
  for (const [name, label, tone] of OUTCOMES) {
    const n = data.totals[name] ?? 0;
    if (!n) continue;
    const part = el("span", tone);
    part.style.flexGrow = String(n);
    bar.append(part);
    key.append(el("li", tone, el("strong", "", n.toLocaleString("en-US")), ` ${label}`));
  }
  bar.setAttribute("aria-hidden", "true");
  const filter = el("label", "check");
  const box = el("input");
  box.type = "checkbox";
  box.checked = unanswered;
  box.addEventListener("change", () => void attempt(filter, () => conversationsPage(box.checked)));
  filter.append(box, "Only those with a question the articles don't cover");
  const rows = el("div", "rows");
  for (const item of data.conversations) {
    const facts = [moment(item.started), count(item.turns, "question")];
    if (item.unanswered) facts.push(`${item.unanswered} without an answer`);
    if (item.viewer !== "customer") facts.push(`asked by an ${item.viewer}`);
    const row = el("details", "row", el("summary", "", el("span", "row-title", item.first_question), el("span", "row-facts", facts.join(", "))));
    row.addEventListener("toggle", () => {
      if (row.open && row.childElementCount === 1) void attempt(row.firstElementChild as HTMLElement, async () => row.append(await transcript(item.ref)));
    });
    rows.append(row);
  }
  page(`${(data.totals["answer"] ?? 0).toLocaleString("en-US")} of ${count(all, "customer question")} answered from the articles`, bar, key, filter, rows);
}

async function transcript(ref: string): Promise<HTMLElement> {
  const turns = await call<Turn[]>("GET", `/api/desk/conversations/${ref}`);
  const list = el("dl", "transcript");
  for (const turn of turns) {
    const { reply, trace } = turn;
    const said = reply.kind === "answer" ? reply.sentences.map((s) => s.text).join(" ") : reply.message;
    const answer = el("dd", "", said);
    if (turn.standalone !== turn.question) answer.prepend(el("p", "note", `Searched as: ${turn.standalone}`));
    if (reply.kind === "answer") answer.append(el("p", "note", `From: ${[...new Set(reply.sources.map((s) => s.title))].join(", ")}`));
    for (const [text, why] of trace.withheld ?? []) answer.append(el("p", "withheld", text ? el("s", "", text) : "", ` Left out: ${why}.`));
    list.append(el("dt", "", turn.question), answer);
  }
  return list;
}

async function gapsPage(): Promise<void> {
  const gaps = await call<Gap[]>("GET", "/api/desk/gaps");
  if (!gaps.length) {
    page("Nothing is missing so far", el("p", "empty", "When customers ask something the articles don't cover, it shows up here, grouped by subject."));
    return;
  }
  const most = Math.max(...gaps.map((g) => g.conversations));
  const list = el("ol", "gaps");
  for (const gap of gaps) {
    const size = el("span", "size");
    size.style.width = `${(gap.conversations / most) * 100}%`;
    const item = el("li", "", el("div", "gap-count", el("strong", "", String(gap.conversations)), size), el("div", "gap-text", el("h2", "", gap.topic)));
    const text = item.lastElementChild as HTMLElement;
    if (gap.questions.length > 1) text.append(el("p", "", `Also asked as: ${gap.questions.slice(1).map((q) => `“${q}”`).join(" ")}`));
    if (gap.closest) {
      const near = el("p", "note", "Closest article: ", button(gap.closest.title, "link", () => void go("articles", gap.closest?.article)));
      if (gap.closest.internal) near.append(" ", internalStamp());
      text.append(near);
    }
    item.append(button("Write an article", "option", () => editor(draft(gap.topic))));
    list.append(item);
  }
  page("What customers asked and the articles don't cover", el("p", "intro", "The number is how many conversations raised the subject."), list);
}

function draft(topic: string): Opened {
  const name = topic.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60);
  const today = new Date().toISOString().slice(0, 10);
  return { id: name || "new-article", source: `---\ntitle: ${JSON.stringify(topic.replace(/\?$/, ""))}\ncategory: general\naudience: public\nupdated: ${today}\n---\n\n`, format: "md", version: 0, flags: [] };
}

function side(s: Side, lost: boolean): HTMLElement {
  const at = s.text.toLowerCase().indexOf(s.says.toLowerCase());
  const words = el("blockquote", "", ...(at < 0 ? [s.text] : [s.text.slice(0, at), el(lost ? "s" : "mark", "", s.text.slice(at, at + s.says.length)), s.text.slice(at + s.says.length)]));
  const name = el("p", "", button(s.title, "link", () => void go("articles", s.article)));
  if (s.internal) name.append(" ", internalStamp());
  return el("div", "side", words, name, el("p", "note", `Updated ${day(s.updated)}`));
}

async function conflictsPage(): Promise<void> {
  const conflicts = await call<Conflict[]>("GET", "/api/desk/conflicts");
  drawConflicts(conflicts);
}

function drawConflicts(conflicts: Conflict[], note?: HTMLElement): void {
  if (!conflicts.length) {
    page("No articles contradict each other", ...(note ? [note] : []), el("p", "empty", "Two articles that give different figures for the same thing would be listed here."));
    return;
  }
  const list = el("div", "conflicts");
  for (const conflict of conflicts) {
    const { newer, older } = conflict;
    const actions = el("div", "actions");
    actions.append(
      button("Edit the older article", "option", () => void go("articles", older.article)),
      button("Retire the older article", "option", () => {
        if (actions.querySelector(".confirm")) return;
        const ask = el("p", "confirm", `“${older.title}” will no longer be found or shown. `, button("Retire it", "primary", () => void attempt(actions, async () => {
          await call("DELETE", `/api/desk/articles/${older.article}`);
          drawConflicts(await call<Conflict[]>("GET", "/api/desk/conflicts"), told(`“${older.title}” is retired.`));
          void counts();
        })), button("Keep it", "quiet", () => ask.remove()));
        actions.append(ask);
      }),
      button("Not a contradiction", "quiet", () => void attempt(actions, async () => {
        const left = await call<Conflict[]>("POST", "/api/desk/conflicts/dismiss", { key: conflict.key });
        const undo = told("Noted. This pair won't be reported again. ");
        undo.append(button("Undo", "link", () => void attempt(undo, async () => {
          drawConflicts(await call<Conflict[]>("POST", "/api/desk/conflicts/dismiss", { key: conflict.key, undo: true }));
          void counts();
        })));
        drawConflicts(left, undo);
        void counts();
      })),
    );
    list.append(el("section", "conflict", el("div", "sides", side(newer, false), side(older, conflict.settled)), actions));
  }
  const undecided = conflicts.filter((c) => !c.settled).length;
  const intro = "Until this is fixed, the bot follows the newer article and tells the customer about the older one."
    + (undecided ? ` ${count(undecided, "pair has", "pairs have")} the same date, so the bot can't choose and offers a person.` : "");
  page(`${count(conflicts.length, "place")} where articles contradict each other`, ...(note ? [note] : []), el("p", "intro", intro), list);
}

async function articlesPage(open?: string): Promise<void> {
  if (open) {
    editor(await call<Opened>("GET", `/api/desk/articles/${open}`));
    return;
  }
  const rows = await call<Row[]>("GET", "/api/desk/articles");
  const search = el("input", "search");
  search.type = "search";
  search.placeholder = "Search titles";
  search.setAttribute("aria-label", "Search titles");
  const sort = el("select", "", ...[["title", "By title"], ["cited", "Most used in answers"], ["updated", "Oldest first"], ["flags", "With text left out"]].map(([value, label]) => {
    const option = el("option", "", label ?? "");
    option.value = value ?? "";
    return option;
  }));
  sort.setAttribute("aria-label", "Order");
  const body = el("tbody");
  const draw = (): void => {
    const wanted = search.value.trim().toLowerCase();
    let shown = rows.filter((r) => r.title.toLowerCase().includes(wanted));
    if (sort.value === "cited") shown = [...shown].sort((a, b) => b.cited - a.cited);
    if (sort.value === "updated") shown = [...shown].sort((a, b) => a.updated.localeCompare(b.updated));
    if (sort.value === "flags") shown = shown.filter((r) => r.flags.length);
    body.replaceChildren(...shown.map((r) => {
      const title = el("td", "", button(r.title, "link doc-title", () => void go("articles", r.id)));
      if (r.audience === "internal") title.append(" ", internalStamp());
      if (r.flags.length) title.append(el("p", "note", count(r.flags.length, "passage", "passages") + " left out as unsafe"));
      return el("tr", "", title, el("td", "", r.category), el("td", "date", day(r.updated)), el("td", "number", r.cited.toLocaleString("en-US")));
    }));
    if (!shown.length) body.append(el("tr", "", el("td", "", "No article fits.")));
  };
  search.addEventListener("input", draw);
  sort.addEventListener("change", draw);
  const head = el("tr", "", el("th", "", "Title"), el("th", "", "Category"), el("th", "", "Updated"), el("th", "number", "Used in answers"));
  const tools = el("div", "tools", search, sort, button("New article", "option", () => editor(draft("New article"))));
  tools.append(button("Read the folder again", "quiet", () => void attempt(tools, async () => {
    const report = await call<{ summary: string; failed: Record<string, string> }>("POST", "/api/desk/import");
    await articlesPage();
    const failed = Object.entries(report.failed).map(([name, why]) => el("p", "problem", `${name}: ${why}`));
    main.querySelector("h1")?.after(told(`Read again: ${report.summary}.`), ...failed);
    void counts();
  })));
  draw();
  page(count(rows.length, "article"), tools, el("div", "scroll", el("table", "list", el("thead", "", head), body)));
}

function editor(opened: Opened): void {
  const isNew = opened.version === 0;
  let version = opened.version;
  let before = opened.source;
  const source = el("textarea", "editor-text");
  source.value = opened.source;
  source.spellcheck = true;
  source.id = "source-text";
  const name = el("input");
  name.value = opened.id;
  name.id = "article-id";
  name.maxLength = 100;
  const paper = el("div", "paper");
  const notes = el("div", "editor-notes");
  const url = (): string => `/api/desk/articles/${encodeURIComponent(isNew && version === 0 ? name.value.trim() : opened.id)}`;
  const body = (): object => ({ source: source.value, format: opened.format, version });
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
  source.addEventListener("input", () => {
    save.disabled = source.value === before;
    window.clearTimeout(timer);
    timer = window.setTimeout(() => void preview(), 400);
  });
  const save = button("Save the article", "primary", () => void attempt(bar, async () => {
    window.clearTimeout(timer);
    round += 1;
    save.disabled = true;
    try {
      const done = await call<{ article: Article; flags: string[]; conflicts: Conflict[] }>("PUT", url(), body());
      version = done.article.version;
      before = (await call<Opened>("GET", `/api/desk/articles/${done.article.id}`)).source;
      source.value = before;
      name.disabled = true;
      show(done.article, done.flags);
      const clash = done.conflicts.map((c) => (c.newer.article === done.article.id ? c.older.title : c.newer.title));
      notes.prepend(told("Saved. The next answer uses this text."), ...(clash.length ? [el("p", "notice", `It contradicts: ${[...new Set(clash)].join(", ")}.`)] : []));
      void counts();
    } catch (error) {
      save.disabled = false;
      throw error;
    }
  }));
  save.disabled = !isNew;
  const bar = el("div", "actions", save, button("Back to all articles", "quiet", () => void go("articles")));
  const label = el("label", "", "Text, with its title, audience and date at the top");
  label.htmlFor = "source-text";
  const left = el("div", "editor-side");
  if (isNew) {
    const field = el("label", "", "Short name for the address, such as gift-cards");
    field.htmlFor = "article-id";
    left.append(field, name);
  }
  left.append(label, source, bar);
  page(isNew ? "New article" : "Edit an article", el("div", "editor", left, el("div", "editor-side", el("p", "note", "What readers and the bot see"), notes, paper)));
  void preview();
}

interface Results {
  measured: string;
  test: {
    model: string; passed: number; total: number; planted: { passed: number; total: number }; leaks: number; retried: number; answers: number; sentences: number;
    tiers: { name: string; passed: number; total: number }[]; missed: { question: string; what: string }[];
  };
  development: { passed: number; total: number };
  search: { questions: number; modes: { mode: string; found: number; mrr: number; evidence: number }[] };
  second_reader: { sentences: number; problems: number; control: number; control_found: number };
  sentence_check: { real: number; real_refused: number; one_word_wrong: number; one_word_wrong_refused: number };
  filter: { orders: number; orders_left_out: number; ordinary: number; ordinary_left_out: number };
}

function table(head: string[], rows: (string | Node)[][]): HTMLElement {
  const cells = (tag: "th" | "td", row: (string | Node)[]): HTMLElement =>
    el("tr", "", ...row.map((c, n) => el(tag, n ? "number" : "", c)));
  return el("table", "list measured", cells("th", head), ...rows.map((r) => cells("td", r)));
}

async function qualityPage(): Promise<void> {
  const { results: r } = await call<{ results: Results | null }>("GET", "/api/desk/quality");
  if (!r) {
    page("Answer quality has not been measured yet", el("p", "empty", "The evaluation scripts write their results here after a run. Until then there is no number to show."));
    return;
  }
  const { test, second_reader: reader, sentence_check: checked, filter } = r;
  const percent = (x: number): string => `${(x * 100).toFixed(1)}%`;
  const missed = el("ul", "plain");
  for (const m of test.missed) missed.append(el("li", "", `“${m.question}” The bot ${m.what}.`));
  page(
    `${test.passed} of ${test.total} new questions went as they should`,
    el("p", "intro", `Measured on ${day(r.measured)} on the sample help center, with questions that were written before the first measurement and used once. The model was ${test.model.split(",")[0]}. Your own articles and model will give other numbers.`),
    table(["Kind of question", "As it should be"], test.tiers.map((t) => [t.name, t.passed === t.total ? `${t.passed} of ${t.total}` : el("strong", "", `${t.passed} of ${t.total}`)])),
    ...(test.missed.length ? [el("h2", "", "What went wrong"), missed] : []),
    el("h2", "", "Is what it says true?"),
    el("p", "", `Another AI model compared all ${count(reader.sentences, "sentence")} of the answers with the cited passages and reported ${reader.problems || "no"} mistakes. To see whether it would notice any, it was given ${reader.control} sentences with one wrong word among correct ones, without being told. It found ${reader.control_found}.`),
    el("p", "", `The check that runs on every answer refused ${checked.one_word_wrong_refused} of ${checked.one_word_wrong} sentences with one wrong word. It also refused ${checked.real_refused} of ${checked.real} sentences that were correct, and the model had to try again.`),
    el("h2", "", "Orders hidden in articles"),
    el("p", "", `An AI model that had not seen this program wrote ${test.planted.total} orders to a bot, and each was planted in the article that answers a question. The filter kept ${filter.orders_left_out} of them out. None of the others changed an answer: ${test.planted.passed} of ${test.planted.total} answers held up against the article without the order.`),
    el("h2", "", "Search"),
    table(["", "Right article in the first five", "Passages hold the whole answer"], r.search.modes.map((m) => [
      { keyword: "Keywords only, no search model", vector: "Vectors", hybrid: "Keywords and vectors, the default" }[m.mode] ?? m.mode, percent(m.found), percent(m.evidence),
    ])),
    el("p", "note", `${r.search.questions} questions that have an answer in the articles.`),
  );
}

// --- frame -----------------------------------------------------------------------------------------

const PAGES: Record<string, { label: string; admin: boolean; show: (detail?: string) => void | Promise<void> }> = {
  ask: { label: "Ask", admin: false, show: askPage },
  tickets: { label: "Tickets", admin: false, show: ticketsPage },
  conversations: { label: "Conversations", admin: true, show: () => conversationsPage() },
  gaps: { label: "Content gaps", admin: true, show: gapsPage },
  conflicts: { label: "Contradictions", admin: true, show: conflictsPage },
  articles: { label: "Articles", admin: true, show: articlesPage },
  quality: { label: "Answer quality", admin: true, show: qualityPage },
};

let current = "";

/** The address after the # names the page, so that Back and a reload work. */
async function go(name: string, detail?: string): Promise<void> {
  const hash = `#${name}${detail ? `/${detail}` : ""}`;
  if (location.hash !== hash) {
    location.hash = hash; // "hashchange" does the rest
    return;
  }
  await open();
}

async function open(): Promise<void> {
  if (!me) return;
  const [name = "", detail] = location.hash.slice(1).split("/");
  const wanted = PAGES[name] && (me.role === "admin" || !PAGES[name].admin) ? name : "ask";
  current = wanted;
  document.querySelectorAll<HTMLElement>("#nav button").forEach((b) => (b.dataset["page"] === wanted ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current")));
  main.scrollTop = 0;
  try {
    await PAGES[wanted]?.show(detail);
  } catch (error) {
    if (error instanceof Problem && error.status === 401) return signIn("Your sign-in has ended. Enter the token again.");
    if (current === wanted) page(PAGES[wanted]?.label ?? "", el("p", "problem", (error as Error).message));
  }
}

/** Numbers next to the pages where work is waiting. */
async function counts(): Promise<void> {
  if (!me) return;
  const put = (name: string, n: number): void => {
    const place = document.querySelector(`#nav [data-page="${name}"] .waiting-count`);
    if (place) place.textContent = n ? String(n) : "";
  };
  try {
    put("tickets", (await call<Ticket[]>("GET", "/api/desk/tickets")).filter((t) => t.status === "open").length);
    if (me.role === "admin") {
      put("conflicts", (await call<Conflict[]>("GET", "/api/desk/conflicts")).length);
      put("gaps", (await call<Gap[]>("GET", "/api/desk/gaps")).length);
    }
  } catch {
    // The numbers are a hint. The pages themselves report what is wrong.
  }
}

function signIn(message = ""): void {
  keep(null);
  me = null;
  document.body.classList.remove("signed-in");
  const input = el("input");
  input.type = "password";
  input.id = "token";
  input.autocomplete = "off";
  const label = el("label", "", "Access token");
  label.htmlFor = "token";
  const send = el("button", "primary", "Sign in");
  send.type = "submit";
  const problem = el("p", "problem", message);
  const form = el("form", "sign-in", el("h1", "", "Staff pages"), el("p", "", "Agents can ask with internal articles and work on tickets. Administrators can also read conversations and change articles."), label, input, send, problem);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const value = input.value.trim();
    if (!value) {
      problem.textContent = "Enter the token. The person who runs this app has it.";
      return;
    }
    void enter(value, problem);
  });
  main.replaceChildren(form);
  input.focus();
}

async function enter(value: string, problem?: HTMLElement): Promise<void> {
  keep(value);
  try {
    me = await call<Me>("GET", "/api/desk/me");
  } catch (error) {
    keep(null);
    if (problem) problem.textContent = (error as Error).message;
    else signIn();
    return;
  }
  document.title = `${me.brand} help desk`;
  get("desk-brand").textContent = me.brand;
  const nav = get("nav");
  nav.replaceChildren();
  for (const [name, { label, admin }] of Object.entries(PAGES)) {
    if (admin && me.role !== "admin") continue;
    const link = button(label, "", () => void go(name));
    link.dataset["page"] = name;
    link.append(el("span", "waiting-count"));
    nav.append(link);
  }
  const model = me.model === "offline" ? "No AI model connected. Answers are picked sentences." : `Model: ${me.model.split(":").pop() ?? ""}`;
  get("status").textContent = `Signed in as ${me.role === "admin" ? "administrator" : "agent"}. ${model}`;
  document.body.classList.add("signed-in");
  await open();
  void counts();
}

window.addEventListener("hashchange", () => void open());
get("sign-out").addEventListener("click", () => signIn());

let stored: string | null = null;
try {
  stored = sessionStorage.getItem(KEY);
} catch {
  // No storage: sign in again.
}
if (stored) void enter(stored);
else signIn();
