// The conversation: questions, checked answers with their sources, and the way to a person.
// Used in the chat window on a client's website and, signed in, on the staff pages.

import { type Article, type Ask, type Call, Problem, type Reply, type Source, type Step } from "./api";
import { articlePage, internalStamp, showMark } from "./article";
import { button, el } from "./dom";

export interface ChatParts {
  log: HTMLElement;
  form: HTMLFormElement;
  input: HTMLTextAreaElement;
  send: HTMLButtonElement;
  pane: HTMLElement;
}

export interface ChatOptions {
  call: Call;
  ask: Ask;
  feedback?: boolean; // whether to ask the customer if the answer helped
  lead: string;
  examples: string[];
  onPane?: (open: boolean) => void;
}

function doing(step: Step): string {
  if (step.step === "search") return "Searching the help articles";
  if (step.step === "again") return "Something in the answer did not match the article. Trying once more";
  const [first = "the articles", ...others] = step.titles;
  return `Reading “${first}”${others.length ? ` and ${others.length} more` : ""}`;
}

export class ChatView {
  private conversation: string | null = null;
  private busy = false;
  private round = 0; // grows with "Start over", so that a late reply to an old question is dropped
  private opener: HTMLElement | null = null; // the citation that opened the source pane, to give the focus back
  private looking = 0; // grows with every article that is asked for: only the last one is shown
  private forms = 0;

  constructor(private readonly ui: ChatParts, private readonly options: ChatOptions) {
    ui.form.addEventListener("submit", (event) => {
      event.preventDefault();
      const message = ui.input.value;
      if (this.busy || !message.trim()) return;
      ui.input.value = "";
      this.resize();
      void this.ask(message);
    });
    ui.input.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        ui.form.requestSubmit();
      }
    });
    ui.input.addEventListener("input", () => this.resize());
    ui.input.dir = "auto";
  }

  get paneOpen(): boolean {
    return !this.ui.pane.hidden;
  }

  restart(): void {
    this.conversation = null;
    this.round += 1;
    this.setBusy(false);
    if (this.paneOpen) this.hideSource();
    const list = el("div", "options");
    for (const example of this.options.examples) list.append(button(example, "option", () => void this.ask(example)));
    const box = el("div", "welcome", el("p", "lead", this.options.lead), list);
    this.ui.log.replaceChildren(box);
    this.ui.input.focus();
  }

  private resize(): void {
    const { input } = this.ui;
    input.style.height = "auto";
    input.style.height = `${Math.min(input.scrollHeight + 2, 120)}px`;
  }

  private setBusy(busy: boolean): void {
    this.busy = this.ui.send.disabled = busy;
  }

  private add(node: HTMLElement): HTMLElement {
    const { log } = this.ui;
    log.append(node);
    // Bring the latest question to the top, as far as the text below it allows, so that it stays in view with its answer.
    const asked = [...log.querySelectorAll<HTMLElement>(".mine")].pop() ?? node;
    log.scrollTop = asked.offsetTop - log.offsetTop - 14;
    return node;
  }

  private problem(error: unknown): void {
    this.add(el("p", "problem", error instanceof Error ? error.message : "Something went wrong."));
  }

  async ask(message: string): Promise<void> {
    if (this.busy || !message.trim()) return;
    this.setBusy(true);
    const round = this.round;
    this.ui.log.querySelector(".welcome")?.remove();
    this.ui.log.querySelectorAll(".rating").forEach((n) => n.remove());
    this.ui.log.querySelectorAll(".options button").forEach((b) => ((b as HTMLButtonElement).disabled = true));
    const asked = el("p", "mine", message);
    asked.dir = "auto"; // a question in Arabic or Hebrew reads from the right
    this.add(asked);
    const waiting = this.add(el("p", "waiting", "Searching the help articles"));
    try {
      const result = await this.options.ask({ message, conversation: this.conversation }, (step) => { if (round === this.round) waiting.textContent = doing(step); });
      if (round !== this.round) return;
      this.conversation = result.conversation;
      waiting.remove();
      this.show(result.reply);
    } catch (error) {
      if (round !== this.round) return;
      waiting.remove();
      if (error instanceof Problem && error.status === 404) this.conversation = null;
      this.problem(error);
      if (!this.ui.input.value) { // nothing was answered: the question is there to send again
        this.ui.input.value = message;
        this.resize();
      }
    } finally {
      if (round === this.round) {
        this.setBusy(false);
        this.ui.input.focus({ preventScroll: true });
      }
    }
  }

  private show(reply: Reply): void {
    const box = el("div", "reply");
    if (reply.removed?.length) box.append(el("p", "note", `We took this out of your message before reading it: ${reply.removed.join(", ")}.`));
    if (reply.kind === "answer") {
      this.answer(box, reply);
    } else {
      box.append(el("p", "", reply.message));
      if (reply.kind === "clarify") {
        const options = el("div", "options");
        for (const option of reply.options) options.append(button(option, "option", () => void this.ask(option)));
        box.append(options);
      }
    }
    if (reply.handoff) box.append(this.handoff());
    else if (reply.kind === "answer" && this.options.feedback !== false) box.append(this.rating());
    this.add(box);
  }

  private answer(box: HTMLElement, reply: Extract<Reply, { kind: "answer" }>): void {
    const text = el("p", "answer");
    for (const [n, sentence] of reply.sentences.entries()) {
      const part = el("span", "sentence", sentence.text);
      part.style.setProperty("--n", String(n)); // they appear one after the other
      for (const cite of sentence.cites) {
        const source = reply.sources.find((s) => s.n === cite.source);
        if (!source) continue;
        const mark = button(String(source.n), "cite", () => void this.showSource(source, cite.quote, mark));
        mark.setAttribute("aria-label", `Source ${source.n}: ${source.title}`);
        part.append("\u00a0", mark); // stays on the line of the last word
      }
      text.append(part, " ");
    }
    box.append(text);
    for (const notice of reply.notices) box.append(el("p", "notice", notice.text));
    const list = el("ul", "sources");
    for (const source of reply.sources) {
      const quote = reply.sentences.flatMap((s) => s.cites).find((c) => c.source === source.n)?.quote ?? "";
      const open = button("", "source-link", () => void this.showSource(source, quote, open));
      const name = el("span", "name", source.title);
      if (reply.sources.some((s) => s !== source && s.article === source.article) && source.heading) name.append(" ", el("span", "where", source.heading));
      open.append(el("span", "number", String(source.n)), name);
      if (source.internal) open.append(internalStamp());
      list.append(el("li", "", open));
    }
    box.append(list);
    if (reply.handoff) box.append(el("p", "note", "Part of the answer could not be confirmed, so it was left out."));
  }

  private rating(): HTMLElement {
    const box = el("div", "rating", el("span", "", "Did that answer your question?"));
    const say = (helpful: boolean) => async (): Promise<void> => {
      box.querySelectorAll("button").forEach((b) => (b.disabled = true));
      try {
        await this.options.call("POST", "/api/feedback", { conversation: this.conversation, helpful });
      } catch {
        // Not worth an error message: the customer has done us a favor.
      }
      if (helpful) box.replaceChildren(el("span", "", "Good to hear. Thank you."));
      else box.replaceChildren(el("span", "", "Sorry about that. Ask in other words, or let a person help."), this.handoff());
      box.classList.add("rated");
      this.ui.log.scrollTop = this.ui.log.scrollHeight;
    };
    box.append(button("Yes", "quiet", () => void say(true)()), button("No", "quiet", () => void say(false)()));
    return box;
  }

  /** Ask for an address first: a person can only answer if they know where to. */
  private handoff(): HTMLElement {
    const box = el("div", "handoff");
    const open = button("Pass this to a person", "option", () => {
      const email = el("input");
      email.type = "email";
      email.autocomplete = "email";
      email.maxLength = 254;
      email.id = `contact-${++this.forms}`;
      const label = el("label", "", "Email for the reply (optional)");
      label.htmlFor = email.id;
      const send = el("button", "primary", "Send to the team");
      send.type = "submit";
      const form = el("form", "contact", label, email, send);
      form.noValidate = true; // the server's message says what is wrong in the words of this app
      form.addEventListener("submit", (event) => {
        event.preventDefault();
        void this.sendHandoff(box, email.value.trim(), send);
      });
      box.replaceChildren(form);
      email.focus();
      this.ui.log.scrollTop = this.ui.log.scrollHeight;
    });
    box.append(open);
    return box;
  }

  private async sendHandoff(box: HTMLElement, contact: string, send: HTMLButtonElement): Promise<void> {
    if (send.disabled) return;
    box.querySelector(".problem")?.remove();
    if (!this.conversation) {
      box.append(el("p", "problem", "This conversation has ended, so there is nothing to pass on. Ask your question again, then choose this once more."));
      return;
    }
    send.disabled = true;
    try {
      const done = await this.options.call<{ ticket: string; question: string; contact: string }>("POST", "/api/handoff", { conversation: this.conversation, contact });
      const where = done.contact ? `We'll answer at ${done.contact}.` : `Quote ${done.ticket} when you contact us, so we can find it.`;
      box.replaceWith(el("div", "ticket", el("strong", "", `Ticket ${done.ticket} is open`), el("p", "", where), el("p", "note", "The team can see this conversation. You won't have to repeat it.")));
      this.ui.input.focus({ preventScroll: true });
    } catch (error) {
      send.disabled = false;
      box.append(el("p", "problem", (error as Error).message));
      this.ui.log.scrollTop = this.ui.log.scrollHeight;
    }
  }

  private async showSource(source: Source, quote: string, from: HTMLElement): Promise<void> {
    const { pane, log } = this.ui;
    const mine = ++this.looking, round = this.round;
    let article: Article;
    try {
      article = await this.options.call<Article>("GET", `/api/articles/${encodeURIComponent(source.article)}`);
    } catch (error) {
      if (mine === this.looking && round === this.round) this.problem(error);
      return;
    }
    if (mine !== this.looking || round !== this.round) return; // another article was asked for since, or the conversation began anew
    this.opener = from;
    log.querySelectorAll(".sentence.on").forEach((n) => n.classList.remove("on"));
    from.closest(".sentence")?.classList.add("on");
    const shut = button("Close the article", "quiet", () => this.hideSource());
    const page = articlePage(article, { anchor: source.anchor, quote });
    if (article.version !== source.version) page.querySelector(".facts")?.after(el("p", "notice", "This article was changed after the answer was given."));
    pane.replaceChildren(shut, page);
    pane.hidden = false;
    this.options.onPane?.(true);
    showMark(pane);
    shut.focus({ preventScroll: true });
  }

  hideSource(): void {
    this.ui.pane.hidden = true;
    this.ui.log.querySelectorAll(".sentence.on").forEach((n) => n.classList.remove("on"));
    this.options.onPane?.(false);
    this.opener?.focus();
  }
}
