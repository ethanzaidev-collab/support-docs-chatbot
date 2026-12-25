// Bundles the scripts and copies styles, pages and fonts into supportbot/static. The result is committed,
// so running the app needs Python only. CI builds again and fails if the committed files differ.
import { build } from "esbuild";
import { copyFile } from "node:fs/promises";

const out = process.env.OUT ?? "../supportbot/static";
await build({
  entryPoints: { widget: "src/loader.ts", chat: "src/chat.ts", desk: "src/desk.ts" },
  outdir: out,
  bundle: true,
  minify: true,
  format: "iife",
  target: "es2020",
  charset: "utf8",
  legalComments: "none",
});
for (const file of ["base.css", "chat.css", "desk.css", "chat.html", "desk.html", "icon.svg"]) await copyFile(`src/${file}`, `${out}/${file}`);

const fonts = "node_modules/@fontsource-variable";
for (const name of ["schibsted-grotesk", "source-serif-4"]) {
  await copyFile(`${fonts}/${name}/files/${name}-latin-wght-normal.woff2`, `${out}/${name}.woff2`);
  await copyFile(`${fonts}/${name}/LICENSE`, `${out}/${name}.LICENSE.txt`);
}
