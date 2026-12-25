// Calls to the server, and the shapes of what it sends.

export interface Cite { source: number; quote: string }
export interface Sentence { text: string; cites: Cite[] }
export interface Source { n: number; article: string; title: string; heading: string; anchor: string; updated: string; version: number; internal: boolean }
export interface Notice { text: string; article: string; title: string; settled: boolean }
export type Reply = { handoff: boolean; removed?: string[] } & (
  | { kind: "answer"; sentences: Sentence[]; sources: Source[]; notices: Notice[] }
  | { kind: "clarify"; message: string; options: string[] }
  | { kind: "no_answer"; reason: string; message: string }
);
export interface Block { kind: string; text: string; cells: string[] }
export interface Article {
  id: string; title: string; updated: string; version: number; internal: boolean;
  sections: { heading: string; anchor: string; blocks: Block[] }[];
}

export class Problem extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

export type Call = <T>(method: string, path: string, body?: object) => Promise<T>;

export type Step = { step: "search" } | { step: "read"; titles: string[] } | { step: "again" };
export type Ask = (body: object, onStep: (step: Step) => void) => Promise<{ conversation: string; reply: Reply }>;

const LOST = "The help desk can't be reached. Check your connection and try again.";

/** A question whose steps are reported on the way: one line of JSON for each, and the reply in the last one. */
export function asker(token: () => string | null): Ask {
  return async (body, onStep) => {
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    const secret = token();
    if (secret) headers["Authorization"] = `Bearer ${secret}`;
    const response = await fetch("/api/chat/stream", { method: "POST", headers, body: JSON.stringify(body) }).catch(() => { throw new Problem(LOST, 0); });
    if (!response.ok || !response.body) {
      const detail = ((await response.json().catch(() => null)) as { detail?: unknown } | null)?.detail;
      throw new Problem(typeof detail === "string" ? detail : "Something went wrong on our side. Try again in a minute.", response.status);
    }
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    for (let rest = ""; ;) {
      const { value, done } = await reader.read().catch(() => { throw new Problem(LOST, 0); });
      const lines = (rest + (value ?? "")).split("\n");
      rest = lines.pop() ?? "";
      for (const line of lines) {
        let event: Step | { conversation: string; reply: Reply } | { status: number; detail: string };
        try {
          event = JSON.parse(line) as typeof event;
        } catch {
          throw new Problem("Something went wrong on our side. Try again in a minute.", 502); // a line that is no JSON: something between us and the server wrote it
        }
        if ("reply" in event) return event;
        if ("detail" in event) throw new Problem(event.detail, event.status);
        onStep(event);
      }
      if (done) throw new Problem(LOST, 0);
    }
  };
}

/** The token, if there is one, travels in a header. There are no cookies, so no other site can act in its name. */
export function client(token: () => string | null): Call {
  return async <T>(method: string, path: string, body?: object): Promise<T> => {
    const headers: Record<string, string> = {};
    const secret = token();
    if (secret) headers["Authorization"] = `Bearer ${secret}`;
    if (body) headers["Content-Type"] = "application/json";
    let response: Response;
    try {
      response = await fetch(path, { method, headers, ...(body ? { body: JSON.stringify(body) } : {}) });
    } catch {
      throw new Problem(LOST, 0);
    }
    if (!response.ok) {
      const detail = ((await response.json().catch(() => null)) as { detail?: unknown } | null)?.detail;
      throw new Problem(typeof detail === "string" ? detail : "Something went wrong on our side. Try again in a minute.", response.status);
    }
    return (await response.json()) as T;
  };
}
