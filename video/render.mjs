// Render the motion-graphics composition frame by frame (deterministic: every frame is window.__render(t)).
// node render.mjs --comp DIR/index.html --out DIR/frames [--fps 30] [--from 0] [--to END] [--port 9335] [--profile DIR]
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { openPage, navigate } from "./cdp.mjs";

const arg = (name, dflt) => { const i = process.argv.indexOf(`--${name}`); return i > 0 ? process.argv[i + 1] : dflt; };
const comp = path.resolve(arg("comp", "index.html"));
const out = path.resolve(arg("out", "frames"));
const fps = +arg("fps", 30), port = +arg("port", 9335);
fs.mkdirSync(out, { recursive: true });

const { proc, cdp } = await openPage({ port, profile: path.resolve(arg("profile", path.join(out, "..", ".render-profile"))), width: 1920, height: 1080, scale: 1 });
await navigate(cdp, pathToFileURL(comp).href);
const duration = await cdp.eval("window.__ready.then(() => window.DURATION)");
const times = arg("times", "");
if (times) { // preview stills: --times 3,12.5,40
  for (const t of times.split(",").map(Number)) {
    await cdp.eval(`window.__render(${t})`);
    const shot = await cdp.send("Page.captureScreenshot", { format: "jpeg", quality: 88 });
    fs.writeFileSync(path.join(out, `still_${t.toFixed(1).padStart(6, "0")}.jpg`), Buffer.from(shot.data, "base64"));
  }
  console.log(`${times.split(",").length} stills`);
  cdp.close(); proc.kill(); process.exit(0);
}
const from = +arg("from", 0), to = Math.min(+arg("to", duration), duration);
const first = Math.round(from * fps), last = Math.round(to * fps);
console.log(`rendering frames ${first}..${last - 1} of ${comp} (${duration}s at ${fps} fps)`);
const t0 = Date.now();
for (let i = first; i < last; i++) {
  await cdp.eval(`window.__render(${(i / fps).toFixed(5)})`);
  const shot = await cdp.send("Page.captureScreenshot", { format: "jpeg", quality: 94, optimizeForSpeed: true });
  fs.writeFileSync(path.join(out, `frame_${String(i).padStart(5, "0")}.jpg`), Buffer.from(shot.data, "base64"));
  if ((i - first) % 150 === 0) console.log(`  frame ${i} (${((Date.now() - t0) / 1000).toFixed(0)}s)`);
}
console.log(`done: ${last - first} frames in ${((Date.now() - t0) / 1000).toFixed(0)}s`);
cdp.close(); proc.kill();
process.exit(0);
