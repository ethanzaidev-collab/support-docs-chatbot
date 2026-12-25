// The script a website includes: <script src="https://help.shop.example/widget.js" async></script>
//
// It adds a button and, once somebody clicks it, an iframe that is served from the bot's own address.
// The conversation lives inside that iframe. The browser keeps the two origins apart, so no script on
// the website can read it.

// Attributes of the script tag, all optional:
//   data-color="#0a7d5a"          color of buttons and links; made darker if white could not be read on it
//   data-label="Get help"         text of the button
//   data-greeting="Hi! ..."       first line of the chat
//   data-questions="One? | Two?"  up to four questions to start with
//   data-side="left"              corner of the page

import { brandColors } from "./color";

const script = document.currentScript as HTMLScriptElement | null;
const origin = script ? new URL(script.src).origin : "";

const given = (name: string): string => script?.dataset[name]?.trim() ?? "";
const colors = brandColors(given("color")) ?? { pen: "#2a3c9b", dark: "#1f2d78" };
const side = given("side") === "left" ? "left" : "right";

function address(): string {
  const look = new URLSearchParams();
  if (given("color")) look.set("color", given("color"));
  if (given("greeting")) look.set("hello", given("greeting"));
  for (const question of given("questions").split("|")) if (question.trim()) look.append("ask", question.trim());
  return `${origin}/embed#${look}`;
}

const STYLE = `
:host { all: initial; }
button { position: fixed; ${side}: 20px; bottom: 20px; z-index: 2147483000; display: flex; align-items: center; gap: 8px;
  height: 48px; padding: 0 20px 0 16px; border: 0; border-radius: 24px; background: ${colors.pen}; color: #fff; cursor: pointer;
  font: 600 15px/1 system-ui, sans-serif; box-shadow: 0 2px 10px rgba(20, 24, 50, .25); }
button:hover { background: ${colors.dark}; }
button:focus-visible { outline: 3px solid #ffe04a; outline-offset: 2px; }
button[hidden], iframe[hidden] { display: none; }
iframe { position: fixed; ${side}: 20px; bottom: 20px; z-index: 2147483000; width: 400px; height: min(660px, calc(100vh - 40px));
  border: 0; border-radius: 12px; background: #fff; box-shadow: 0 8px 40px rgba(20, 24, 50, .28); color-scheme: light; }
iframe.wide { width: min(900px, calc(100vw - 40px)); }
@media (max-width: 520px) {
  iframe, iframe.wide { inset: 0; width: 100%; height: 100%; border-radius: 0; }
}`;

function start(): void {
  const host = document.createElement("div");
  const root = host.attachShadow({ mode: "closed" });
  const style = document.createElement("style");
  style.textContent = STYLE;

  const button = document.createElement("button");
  button.type = "button";
  button.setAttribute("aria-expanded", "false");
  const icon = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  icon.setAttribute("width", "20");
  icon.setAttribute("height", "20");
  icon.setAttribute("viewBox", "0 0 20 20");
  icon.setAttribute("aria-hidden", "true");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", "M3 3h14v11H9l-4 3.5V14H3z");
  path.setAttribute("fill", "none");
  path.setAttribute("stroke", "currentColor");
  path.setAttribute("stroke-width", "1.8");
  path.setAttribute("stroke-linejoin", "round");
  icon.append(path);
  button.append(icon, given("label").slice(0, 40) || "Get help");
  root.append(style, button);
  document.body.append(host);

  let frame: HTMLIFrameElement | null = null;

  const open = (): void => {
    if (!frame) {
      frame = document.createElement("iframe");
      frame.title = "Help chat";
      frame.src = address();
      frame.setAttribute("sandbox", "allow-scripts allow-same-origin allow-forms");
      root.append(frame);
    }
    frame.hidden = false;
    button.hidden = true;
    button.setAttribute("aria-expanded", "true");
    frame.focus();
  };

  const close = (): void => {
    if (frame) frame.hidden = true;
    button.hidden = false;
    button.setAttribute("aria-expanded", "false");
    button.focus();
  };

  button.addEventListener("click", open);
  window.addEventListener("message", (event) => {
    if (!frame || event.origin !== origin || event.source !== frame.contentWindow) return;
    const action = (event.data as { supportbot?: unknown } | null)?.supportbot;
    if (action === "close") close();
    else if (action === "wide") frame.classList.add("wide");
    else if (action === "narrow") frame.classList.remove("wide");
  });
}

if (origin) {
  if (document.body) start();
  else document.addEventListener("DOMContentLoaded", start);
}

