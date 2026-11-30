// Record a page (the NIGHTSHIFT dashboard) as timestamped JPEG frames via the DevTools screencast.
// node capture.mjs --url http://127.0.0.1:8765 --out DIR [--width 1440 --height 900 --scale 1.5]
//      [--max SECONDS] [--stop-file PATH] [--kill-after-pending SECONDS] [--port 9334]
import fs from "node:fs";
import path from "node:path";
import { setTimeout as sleep } from "node:timers/promises";
import { openPage, navigate } from "./cdp.mjs";

const arg = (name, dflt) => { const i = process.argv.indexOf(`--${name}`); return i > 0 ? process.argv[i + 1] : dflt; };
const url = arg("url", "http://127.0.0.1:8765");
const out = path.resolve(arg("out", "capture"));
const width = +arg("width", 1440), height = +arg("height", 900), scale = +arg("scale", 1.5);
const maxS = +arg("max", 300), stopFile = arg("stop-file", ""), killAfter = arg("kill-after-pending", "");
const port = +arg("port", 9334);
fs.mkdirSync(path.join(out, "frames"), { recursive: true });

const { proc, cdp } = await openPage({ port, profile: path.join(out, ".profile"), width, height, scale });
// Log when the dashboard receives each event (exact overlay timing, also for replays, whose trace times are old).
await cdp.send("Page.addScriptToEvaluateOnNewDocument", { source: `(() => { const ES = window.EventSource; window.__evlog = [];
  window.EventSource = function (url, opts) { const es = new ES(url, opts); es.addEventListener('message', (m) => {
    try { const d = JSON.parse(m.data); window.__evlog.push([Date.now() / 1000, d.type, d.seq ?? null, d.ts ?? null]); } catch (e) {} });
    return es; }; window.EventSource.prototype = ES.prototype; })();` });
// Chrome is ready first; wait for the server, then load and record at once (a replay starts 1.5 s after its server).
for (let i = 0; i < 600; i++) {
  try { if ((await fetch(url)).ok) break; } catch { /* not up yet */ }
  await sleep(100);
}
await navigate(cdp, url);

const IDS = ["status", "chart", "hyps", "timeline", "pending", "kill", "freeze", "outcome", "incident-title", "inc-id",
  "k-err", "k-burn", "k-mttr", "k-traps", "firewall", "spend", "ckpt", "mode", "engine"];
const layout = async () => cdp.eval(`(() => { const o = {}; for (const id of ${JSON.stringify(IDS)}) {
  const e = document.getElementById(id); if (!e) continue; const r = e.getBoundingClientRect();
  o[id] = [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height), getComputedStyle(e).display]; }
  const panels = [...document.querySelectorAll('section, .panel, .card')].map(e => { const r = e.getBoundingClientRect();
  return [e.className, Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; });
  return {ids: o, panels, w: innerWidth, h: innerHeight}; })()`);

const frames = [];
let n = 0;
cdp.on("Page.screencastFrame", async ({ data, metadata, sessionId }) => {
  const file = `f${String(++n).padStart(5, "0")}.jpg`;
  fs.writeFileSync(path.join(out, "frames", file), Buffer.from(data, "base64"));
  frames.push({ file, t: metadata.timestamp, wall: Date.now() / 1000 });
  cdp.send("Page.screencastFrameAck", { sessionId }).catch(() => {});
});
await cdp.send("Page.startScreencast", { format: "jpeg", quality: 90, maxWidth: Math.round(width * scale), maxHeight: Math.round(height * scale), everyNthFrame: 1 });
const layouts = [{ at: Date.now() / 1000, ...(await layout()) }];
console.log(`recording ${url} → ${out}`);

const t0 = Date.now();
let killed = false, pendingSince = 0;
while ((Date.now() - t0) / 1000 < maxS && !(stopFile && fs.existsSync(stopFile))) {
  await sleep(250);
  if (killAfter && !killed) {
    const visible = await cdp.eval(`(() => { const p = document.getElementById('pending'); return !!p && getComputedStyle(p).display !== 'none' && p.offsetHeight > 0; })()`).catch(() => false);
    if (visible && !pendingSince) { pendingSince = Date.now(); layouts.push({ at: Date.now() / 1000, note: "pending", ...(await layout()) }); }
    if (pendingSince && (Date.now() - pendingSince) / 1000 >= +killAfter) {
      await cdp.eval(`document.getElementById('kill').click(), true`);
      killed = true;
      console.log(`clicked KILL ${(Date.now() - pendingSince) / 1000}s into the commit delay`);
      fs.writeFileSync(path.join(out, "kill.json"), JSON.stringify({ clicked_at: Date.now() / 1000 }));
    }
  }
  if ((Date.now() - t0) % 15000 < 250) layouts.push({ at: Date.now() / 1000, ...(await layout().catch(() => ({}))) });
}
await sleep(600);
await cdp.send("Page.stopScreencast").catch(() => {});
layouts.push({ at: Date.now() / 1000, note: "end", ...(await layout().catch(() => ({}))) });
const evlog = await cdp.eval("window.__evlog || []").catch(() => []);
fs.writeFileSync(path.join(out, "frames.json"), JSON.stringify({ width, height, scale, frames, layouts, evlog }, null, 1));
console.log(`${frames.length} frames in ${((Date.now() - t0) / 1000).toFixed(1)}s`);
cdp.close(); proc.kill();
process.exit(0);
