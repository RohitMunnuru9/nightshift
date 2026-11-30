// Debug helper: render the composition at time T and print layout boxes for a CSS selector.
// node probe.mjs --comp DIR/index.html --t 102 --sel ".window .bar, .window .url, .window .badge"
import path from "node:path";
import { pathToFileURL } from "node:url";
import { openPage, navigate } from "./cdp.mjs";

const arg = (name, dflt) => { const i = process.argv.indexOf(`--${name}`); return i > 0 ? process.argv[i + 1] : dflt; };
const comp = path.resolve(arg("comp", "index.html"));
const { proc, cdp } = await openPage({ port: 9338, profile: path.join(path.dirname(comp), ".probe-profile"), width: 1920, height: 1080, scale: 1 });
await navigate(cdp, pathToFileURL(comp).href);
await cdp.eval("window.__ready");
await cdp.eval(`window.__render(${+arg("t", 0)})`);
const out = await cdp.eval(`[...document.querySelectorAll(${JSON.stringify(arg("sel", "body"))})].filter(e => e.offsetParent || e.getClientRects().length)
  .map(e => { const r = e.getBoundingClientRect(); const cs = getComputedStyle(e); return { cls: e.className, id: e.id,
  rect: [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)], display: cs.display, width: cs.width, font: cs.fontSize }; })`);
console.log(JSON.stringify(out, null, 1));
cdp.close(); proc.kill(); process.exit(0);
