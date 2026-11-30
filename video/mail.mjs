// Screenshot the newest email in the sandbox's Mailpit (the handover email of the recorded run).
// node mail.mjs --out FILE.jpg [--match INC-...]
import fs from "node:fs";
import path from "node:path";
import { setTimeout as sleep } from "node:timers/promises";
import { openPage, navigate } from "./cdp.mjs";

const arg = (name, dflt) => { const i = process.argv.indexOf(`--${name}`); return i > 0 ? process.argv[i + 1] : dflt; };
const out = path.resolve(arg("out", "mail.jpg")), match = arg("match", "");
const list = await (await fetch("http://127.0.0.1:8025/api/v1/messages?limit=50")).json();
const msg = list.messages.find((m) => !match || m.Subject.includes(match));
if (!msg) throw new Error("no matching email");
console.log(`email: ${msg.Subject}`);
const { proc, cdp } = await openPage({ port: 9337, profile: path.join(path.dirname(out), ".mail-profile"), width: 1100, height: 1000, scale: 1.5 });
await navigate(cdp, `http://127.0.0.1:8025/view/${msg.ID}`);
await sleep(2500);
const shot = await cdp.send("Page.captureScreenshot", { format: "jpeg", quality: 92 });
fs.writeFileSync(out, Buffer.from(shot.data, "base64"));
fs.writeFileSync(out.replace(/\.jpg$/, ".json"), JSON.stringify({ subject: msg.Subject, id: msg.ID }));
cdp.close(); proc.kill();
process.exit(0);
