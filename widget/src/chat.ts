// The page inside the chat window on a client's website.

import { client } from "./api";
import { ChatView } from "./chatview";
import { get } from "./dom";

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
      lead: `Ask anything about ${brand || "our product"}. Each answer shows the help article it comes from.`,
      examples: ["How do I reset my password?", "How long do I have to get a refund on a monthly plan?", "What happens when a payment fails?"],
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
