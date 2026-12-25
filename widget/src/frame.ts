// What all staff pages share: who is signed in, calls to the server, and the parts every page is built from.

import { type Article, Problem, client } from "./api";
import { button, el, get } from "./dom";

export interface Me { role: "agent" | "admin"; brand: string; model: string; search: string; sends_to: string }
export interface Side { article: string; title: string; heading: string; updated: string; internal: boolean; text: string; says: string }
export interface Conflict { key: string; settled: boolean; newer: Side; older: Side }
export interface Opened { id: string; source: string; format: "md" | "html"; version: number; flags: string[] }
export interface Saved { article: Article; flags: string[]; conflicts: Conflict[] }

const KEY = "supportbot.token";
export const staff: { token: string | null; me: Me | null } = { token: null, me: null };
export const call = client(() => staff.token);
export const main = get("main");

/** What the pages need from desk.ts, which knows them all. It fills this in when it starts. */
export const desk: { go: (name: string, detail?: string) => void; signIn: (message?: string) => void; counts: () => void } = {
  go: () => undefined, signIn: () => undefined, counts: () => undefined,
};

export function keep(value: string | null): void {
  staff.token = value;
  try {
    if (value) sessionStorage.setItem(KEY, value);
    else sessionStorage.removeItem(KEY);
  } catch {
    // Without storage the sign-in lasts until the page is reloaded.
  }
}

export function kept(): string | null {
  try {
    return sessionStorage.getItem(KEY);
  } catch {
    return null; // no storage: sign in again
  }
}

export function page(title: string, ...children: (Node | string)[]): void {
  main.replaceChildren(el("h1", "", title), ...children);
}

export const told = (text: string): HTMLElement => {
  const note = el("p", "told", text);
  note.setAttribute("role", "status");
  return note;
};

/** Run something that talks to the server, and say on the page if it fails. */
export async function attempt(near: HTMLElement, work: () => Promise<void>): Promise<void> {
  near.parentElement?.querySelectorAll(":scope > .problem").forEach((n) => n.remove());
  try {
    await work();
  } catch (error) {
    if (error instanceof Problem && error.status === 401) return desk.signIn("Your sign-in has ended. Enter the token again.");
    near.after(el("p", "problem", (error as Error).message));
  }
}

export function field(label: string, input: HTMLElement, id: string): HTMLElement {
  const name = el("label", "", label);
  name.htmlFor = input.id = id;
  return el("div", "field", name, input);
}

export function choice(options: [string, string][], value = ""): HTMLSelectElement {
  const select = el("select");
  for (const [key, label] of options) {
    const option = el("option", "", label);
    option.value = key;
    select.append(option);
  }
  if (value) select.value = value;
  return select;
}

export const articleLink = (id: string, title: string): HTMLElement => button(title, "link", () => desk.go("articles", id));
