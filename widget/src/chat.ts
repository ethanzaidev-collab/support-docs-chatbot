// The page inside the chat window. Everything that came from a person, an article or the model is
// written with textContent. There is no innerHTML in this file, and no links are made from text.

interface Cite { source: number; quote: string }
interface Sentence { text: string; cites: Cite[] }
interface Source { n: number; article: string; title: string; heading: string; anchor: string; updated: string; version: number; internal: boolean }
type Reply =
  | { kind: "answer"; sentences: Sentence[]; sources: Source[]; handoff: boolean }
  | { kind: "clarify"; message: string; options: string[]; handoff: boolean }
  | { kind: "no_answer"; reason: string; message: string; handoff: boolean };
interface Block { kind: string; text: string; cells: string[] }
interface Article { id: string; title: string; updated: string; version: number; internal: boolean; sections: { heading: string; anchor: string; blocks: Block[] }[] }

const EXAMPLES = ["How do I reset my password?", "How long do I have to get a refund on a monthly plan?", "What happens when a payment fails?"];
const KEY = "supportbot.conversation";

const get = <T extends HTMLElement>(id: string): T => document.getElementById(id) as T;
const log = get("log");
const form = get<HTMLFormElement>("form");
const input = get<HTMLTextAreaElement>("message");
const send = get<HTMLButtonElement>("send");
const pane = get("source");

let conversation: string | null = null;
let busy = false;
let opener: HTMLElement | null = null; // the citation that opened the source pane, to give the focus back

function el(tag: string, className = "", ...children: (Node | string)[]): HTMLElement {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.append(...children);
  return node;
}

function button(label: string, className: string, onClick: () => void): HTMLButtonElement {
  const node = el("button", className, label) as HTMLButtonElement;
  node.type = "button";
  node.addEventListener("click", onClick);
  return node;
}

function day(iso: string): string {
  const [year, month, date] = iso.split("-").map(Number);
  return new Date(Date.UTC(year ?? 0, (month ?? 1) - 1, date ?? 1)).toLocaleDateString("en-US", {
    year: "numeric", month: "long", day: "numeric", timeZone: "UTC",
  });
}

const tellHost = (action: string): void => window.parent.postMessage({ supportbot: action }, "*");

async function call<T>(path: string, body?: object): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {});
  } catch {
    throw new Error("The help desk can't be reached. Check your connection and try again.");
  }
  if (!response.ok) {
    if (response.status === 404 && body) remember(null);
    const detail = ((await response.json().catch(() => null)) as { detail?: unknown } | null)?.detail;
    throw new Error(typeof detail === "string" ? detail : "Something went wrong on our side. Try again in a minute.");
  }
  return (await response.json()) as T;
}

function remember(id: string | null): void {
  conversation = id;
  try {
    if (id) sessionStorage.setItem(KEY, id);
    else sessionStorage.removeItem(KEY);
  } catch {
    // Storage can be blocked inside a frame. The conversation then lasts until the page is reloaded.
  }
}

function add(node: HTMLElement): HTMLElement {
  log.append(node);
  node.scrollIntoView({ block: node.offsetHeight > log.clientHeight ? "start" : "end" });
  return node;
}

// --- replies ---------------------------------------------------------------------------------------

function answer(reply: Extract<Reply, { kind: "answer" }>): HTMLElement {
  const box = el("div", "reply");
  const text = el("p", "answer");
  for (const sentence of reply.sentences) {
    const part = el("span", "sentence", sentence.text);
    for (const cite of sentence.cites) {
      const source = reply.sources.find((s) => s.n === cite.source);
      if (!source) continue;
      const mark = button(String(source.n), "cite", () => void showSource(source, cite.quote, mark));
      mark.setAttribute("aria-label", `Source ${source.n}: ${source.title}`);
      part.append(mark);
    }
    text.append(part, " ");
  }
  const list = el("ol", "sources");
  for (const source of reply.sources) {
    const quote = reply.sentences.flatMap((s) => s.cites).find((c) => c.source === source.n)?.quote ?? "";
    const open = button("", "source-link", () => void showSource(source, quote, open));
    open.append(el("span", "number", String(source.n)), el("span", "name", source.title));
    if (source.internal) open.append(el("span", "internal", "Internal"));
    list.append(el("li", "", open));
  }
  box.append(text, list);
  if (reply.handoff) box.append(el("p", "note", "Part of the answer was left out because it could not be confirmed."), handoffButton());
  return box;
}

function show(reply: Reply): void {
  if (reply.kind === "answer") {
    add(answer(reply));
    return;
  }
  const box = el("div", "reply", el("p", "", reply.message));
  if (reply.kind === "clarify") {
    const options = el("div", "options");
    for (const option of reply.options) options.append(button(option, "option", () => void ask(option)));
    box.append(options);
  } else if (reply.handoff) {
    box.append(handoffButton());
  }
  add(box);
}

function handoffButton(): HTMLElement {
  const node = button("Pass this to a person", "handoff", async () => {
    if (!conversation) return;
    node.disabled = true;
    try {
      const { ticket, question } = await call<{ ticket: string; question: string }>("/api/handoff", { conversation });
      node.remove();
      add(el("div", "ticket", el("strong", "", `Ticket ${ticket} is open`), el("p", "", `Your question: ${question}`),
        el("p", "", "The team can see this conversation, so you won't have to repeat it.")));
    } catch (error) {
      node.disabled = false;
      add(el("p", "problem", (error as Error).message));
    }
  });
  return node;
}

async function ask(message: string): Promise<void> {
  if (busy || !message.trim()) return;
  busy = send.disabled = true;
  document.getElementById("welcome")?.remove();
  add(el("p", "mine", message));
  const waiting = add(el("p", "waiting", "Reading the help articles"));
  try {
    const result = await call<{ conversation: string; reply: Reply }>("/api/chat", { message, conversation });
    remember(result.conversation);
    waiting.remove();
    show(result.reply);
  } catch (error) {
    waiting.remove();
    add(el("p", "problem", (error as Error).message));
  } finally {
    busy = send.disabled = false;
    input.focus();
  }
}

// --- the source pane -------------------------------------------------------------------------------

function marked(text: string, quote: string): (Node | string)[] {
  const at = quote ? text.indexOf(quote) : -1;
  if (at < 0) return [text];
  return [text.slice(0, at), el("mark", "", quote), text.slice(at + quote.length)];
}

function blocks(items: Block[], quote: string): HTMLElement[] {
  const out: HTMLElement[] = [];
  let kind = ""; // of the list or table that is being filled
  let holder = el("ul");
  const into = (wanted: string, tag: string): void => {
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

async function showSource(source: Source, quote: string, from: HTMLElement): Promise<void> {
  opener = from;
  document.querySelectorAll(".sentence.on").forEach((n) => n.classList.remove("on"));
  from.closest(".sentence")?.classList.add("on");
  let article: Article;
  try {
    article = await call<Article>(`/api/articles/${encodeURIComponent(source.article)}`);
  } catch (error) {
    add(el("p", "problem", (error as Error).message));
    return;
  }
  const body = el("div", "article", el("h2", "", article.title));
  const facts = el("p", "facts", `Updated ${day(article.updated)}`);
  if (article.internal) facts.append(el("span", "internal", "Internal"));
  body.append(facts);
  if (article.version !== source.version) body.append(el("p", "note", "This article was changed after the answer was given."));
  for (const section of article.sections) {
    const here = section.anchor === source.anchor;
    const part = el("section", here ? "here" : "");
    if (section.heading) part.append(el("h3", "", section.heading));
    part.append(...blocks(section.blocks, here ? quote : ""));
    body.append(part);
  }
  const shut = button("Back to the chat", "quiet", hideSource);
  pane.replaceChildren(shut, body);
  pane.hidden = false;
  document.body.classList.add("wide");
  tellHost("wide");
  (pane.querySelector("mark, tr.hit") ?? pane.querySelector(".here"))?.scrollIntoView({ block: "center" });
  shut.focus({ preventScroll: true });
}

function hideSource(): void {
  pane.hidden = true;
  document.body.classList.remove("wide");
  document.querySelectorAll(".sentence.on").forEach((n) => n.classList.remove("on"));
  tellHost("narrow");
  opener?.focus();
}

// --- start -----------------------------------------------------------------------------------------

function welcome(brand: string): void {
  const box = el("div", "", el("p", "lead", `Ask anything about ${brand}. Every answer shows the help article it comes from.`));
  box.id = "welcome";
  const list = el("div", "options");
  for (const example of EXAMPLES) list.append(button(example, "option", () => void ask(example)));
  box.append(list);
  log.replaceChildren(box);
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const message = input.value;
  if (busy || !message.trim()) return;
  input.value = "";
  resize();
  void ask(message);
});
input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    form.requestSubmit();
  }
});
function resize(): void {
  input.style.height = "auto";
  input.style.height = `${Math.min(input.scrollHeight, 120)}px`;
}
input.addEventListener("input", resize);
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  if (pane.hidden) tellHost("close");
  else hideSource();
});

let brand = "our product";
get("restart").addEventListener("click", () => {
  remember(null);
  if (!pane.hidden) hideSource();
  welcome(brand);
  input.focus();
});
get("close").addEventListener("click", () => tellHost("close"));

void (async () => {
  // A stored conversation is not shown again: only its id is kept, and "Start over" is the honest state.
  remember(null);
  try {
    const about = await call<{ brand: string; offline: boolean }>("/api/about");
    brand = about.brand;
    get("brand").textContent = `${brand} help`;
    if (about.offline) {
      const mode = get("mode");
      mode.textContent = "Demo mode: no AI model is connected. Answers are sentences picked from the articles.";
      mode.hidden = false;
    }
  } catch {
    // The welcome text still works without the name; the first question will report a real problem.
  }
  welcome(brand);
  input.focus();
})();

export {};
