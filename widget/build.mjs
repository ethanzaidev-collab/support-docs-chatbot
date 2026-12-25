// Bundles the two scripts and the stylesheet into supportbot/static. The result is committed, so
// running the app needs Python only. CI builds again and fails if the committed files differ.
import { build } from "esbuild";
import { copyFile } from "node:fs/promises";

const out = "../supportbot/static";
await build({
  entryPoints: { widget: "src/loader.ts", chat: "src/chat.ts" },
  outdir: out,
  bundle: true,
  minify: true,
  format: "iife",
  target: "es2020",
  charset: "utf8",
  legalComments: "none",
});
await copyFile("src/chat.css", `${out}/chat.css`);
await copyFile("src/chat.html", `${out}/chat.html`);
