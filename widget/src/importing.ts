// Taking over help pages that already exist, from a website or from files.

import { button, count, el } from "./dom";
import { attempt, call, choice, desk, field, page, staff, told } from "./frame";
import { Problem } from "./api";

interface Candidate { id: string; title: string; place: string; source: string; version: number; state: "new" | "changed" | "same"; audience: string; words: number; sections: number; flags: string[] }
interface Visit { articles: Candidate[]; skipped: Record<string, string>; stopped: string }

const WHO: [string, string][] = [["public", "Customers and staff"], ["internal", "Staff only"]];

async function readFile(file: File): Promise<Candidate> {
  const response = await fetch(`/api/desk/read/file?name=${encodeURIComponent(file.name)}`, { method: "POST", headers: { Authorization: `Bearer ${staff.token}` }, body: file })
    .catch(() => { throw new Problem(`${file.name} could not be sent. Check your connection and try again.`, 0); });
  const answer = (await response.json().catch(() => ({}))) as Candidate & { detail?: string };
  if (!response.ok) throw new Problem(answer.detail ?? `${file.name} could not be read.`, response.status);
  return answer;
}

export function importPage(): void {
  const found = el("section", "found");
  const address = el("input");
  address.type = "url";
  address.placeholder = "https://www.shop.example/help";
  const read = el("button", "primary", "Read the pages");
  read.type = "submit";
  const site = el("form", "from-site", field("Address of the help pages", address, "import-address"), read);
  site.noValidate = true;
  site.addEventListener("submit", (event) => {
    event.preventDefault();
    void attempt(site, async () => {
      if (!address.value.trim()) throw new Problem("Enter the address where the help pages start.", 0);
      read.disabled = true;
      read.textContent = "Reading, up to a minute";
      try {
        const visit = await call<Visit>("POST", "/api/desk/read/site", { url: address.value.trim() });
        show(visit.articles, visit.skipped, visit.stopped);
      } finally {
        read.disabled = false;
        read.textContent = "Read the pages";
      }
    });
  });

  const files = el("input", "unseen");
  files.type = "file";
  files.multiple = true;
  files.accept = ".pdf,.docx,.md,.markdown,.txt,.html,.htm";
  files.id = "import-files";
  const drop = el("label", "drop", el("strong", "", "Choose files"), el("span", "", "or drop them here. PDF, Word, Markdown, HTML or text."));
  drop.htmlFor = files.id;
  const take = (list: FileList | null | undefined): Promise<void> => attempt(drop, async () => {
    const chosen = [...(list ?? [])];
    if (!chosen.length) return;
    const articles: Candidate[] = [], skipped: Record<string, string> = {}, names = new Set<string>();
    for (const file of chosen) {
      found.replaceChildren(el("p", "waiting", `Reading ${file.name}`));
      try {
        const read = await readFile(file);
        let id = read.id; // handbook.docx and handbook.pdf are two articles
        for (let n = 2; names.has(id); n++) id = `${read.id.slice(0, 96)}-${n}`;
        names.add(id);
        articles.push(id === read.id ? read : { ...read, id, version: 0, state: "new" });
      } catch (error) {
        if (error instanceof Problem && error.status === 401) throw error;
        skipped[file.name] = (error as Error).message;
      }
    }
    files.value = "";
    show(articles, skipped, "");
  });
  files.addEventListener("change", () => void take(files.files));
  drop.addEventListener("dragover", (event) => { event.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (event) => { event.preventDefault(); drop.classList.remove("over"); void take(event.dataTransfer?.files); });

  const show = (articles: Candidate[], skipped: Record<string, string>, stopped: string): void => {
    const fresh = articles.filter((a) => a.state !== "same"), same = articles.length - fresh.length;
    const picked = new Map(fresh.map((a) => [a, true]));
    let added = 0;
    const who = choice(WHO, fresh[0]?.audience);
    const list = el("div", "rows");
    const add = button("", "primary", () => void attempt(ends, save));
    const ends = el("div", "actions", add);
    const label = (): void => {
      const n = [...picked.values()].filter(Boolean).length;
      add.textContent = `Add ${count(n, "article")}`;
      add.disabled = !n;
    };
    const rows = new Map<Candidate, HTMLElement>();
    for (const article of fresh) {
      const box = el("input");
      box.type = "checkbox";
      box.checked = true;
      box.addEventListener("change", () => { picked.set(article, box.checked); label(); });
      const facts = [article.state === "changed" ? "Replaces the article of this name" : "New", count(article.sections, "section"), count(article.words, "word")];
      const row = el("label", "row import-row", box, el("span", "", el("span", "row-title doc-title", article.title), el("span", "note", `${facts.join(", ")}. ${article.place}`)));
      rows.set(article, row);
      for (const flag of article.flags) row.lastElementChild?.append(el("span", "notice", flag));
      list.append(row);
    }
    const save = async (): Promise<void> => {
      const chosen = fresh.filter((a) => picked.get(a));
      add.disabled = who.disabled = true;
      try {
        for (const [n, a] of chosen.entries()) {
          add.textContent = `Adding ${n + 1} of ${chosen.length}`;
          await call("PUT", `/api/desk/articles/${a.id}`, { source: a.source.replace(/^audience: .*$/m, `audience: ${who.value}`), format: "md", version: a.version })
            .catch((error: Problem) => { throw new Problem(`${a.title}: ${error.message}${added ? ` The ${count(added, "article")} before it went in.` : ""}`, error.status); });
          added += 1;
          picked.delete(a); // if one of the next ones fails, this one is not sent again
          rows.get(a)?.remove();
        }
      } finally {
        who.disabled = false;
        label();
      }
      found.replaceChildren(told(`Added ${count(added, "article")}. The next answer can use ${added === 1 ? "it" : "them"}.`),
        el("div", "actions", button("See all articles", "option", () => desk.go("articles")), button("Look for contradictions", "quiet", () => desk.go("conflicts"))));
      desk.counts();
    };
    label();
    found.replaceChildren(el("h2", "", fresh.length ? `Found ${count(fresh.length, "article")} to add` : same ? "Everything there is here already" : "Nothing could be read"));
    if (same && fresh.length) found.append(el("p", "note", `${count(same, "article")} ${same === 1 ? "has" : "have"} not changed.`));
    if (fresh.length) found.append(el("div", "import-who", field("Who may read them", who, "import-who")), list, ends);
    if (stopped) found.append(el("p", "notice", stopped));
    const left = Object.entries(skipped);
    if (left.length) {
      const why = el("details", "explain", el("summary", "", `${count(left.length, "page or file", "pages or files")} could not be read`));
      for (const [name, reason] of left) why.append(el("p", "note", reason.startsWith(name) ? reason : `${name}: ${reason}`));
      found.append(why);
    }
  };

  page("Bring in what you already have", el("p", "intro", "You see everything that was read before it goes in. Text that a reader could not see, or that gives orders to an AI, is left out, and you are told."),
    el("h2", "", "From a website"), site, el("h2", "", "From files"), files, drop, found);
}
