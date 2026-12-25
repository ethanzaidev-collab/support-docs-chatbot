// The page inside the chat window on a client's website.

import { asker, client } from "./api";
import { ChatView } from "./chatview";
import { brandColors } from "./color";
import { get } from "./dom";

// How the website wants the chat to look, passed on by the script tag. It is shown as text and used as a color, nothing else.
// Only inside a page: the server allows that for the listed websites, but anybody can send around a link with a greeting in it.
const look = new URLSearchParams(window.parent === window ? "" : location.hash.slice(1));
const colors = brandColors(look.get("color"));
if (colors) {
  document.documentElement.style.setProperty("--pen", colors.pen);
  document.documentElement.style.setProperty("--pen-dark", colors.dark);
}
const questions = look.getAll("ask").map((q) => q.trim().slice(0, 120)).filter(Boolean).slice(0, 4);

const tellHost = (action: string): void => window.parent.postMessage({ supportbot: action }, "*"); // holds no content

void (async () => {
  const call = client(() => null);
  let brand = "";
  try {
    const about = await call<{ brand: string; offline: boolean }>("GET", "/api/about");
    brand = about.brand;
    get("brand").textContent = `${brand} help`;
    get("mode").hidden = !about.offline;
  } catch {
    // The chat works without the name. The first question will report a real problem.
  }
  const chat = new ChatView(
    { log: get("log"), form: get("form"), input: get("message"), send: get("send"), pane: get("source") },
    {
      call,
      ask: asker(() => null),
      lead: look.get("hello")?.trim().slice(0, 240) || `Ask anything about ${brand || "our product"}. Each answer shows the help article it comes from.`,
      examples: questions.length ? questions : ["How do I reset my password?", "How long do I have to get a refund on a monthly plan?", "What happens when a payment fails?"],
      onPane: (open) => {
        document.body.classList.toggle("wide", open);
        tellHost(open ? "wide" : "narrow");
      },
    },
  );
  get("restart").addEventListener("click", () => chat.restart());
  get("close").addEventListener("click", () => tellHost("close"));
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    if (chat.paneOpen) chat.hideSource();
    else tellHost("close");
  });
  chat.restart();
})();
