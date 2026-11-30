// NIGHTSHIFT demo video: every frame is window.__render(t), a pure function of time (rendered by render.mjs).
"use strict";
const $ = (id) => document.getElementById(id);
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const lerp = (a, b, p) => a + (b - a) * p;
const E = {
  lin: (p) => p,
  outCubic: (p) => 1 - Math.pow(1 - p, 3),
  inCubic: (p) => p * p * p,
  inOutCubic: (p) => (p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2),
  outExpo: (p) => (p >= 1 ? 1 : 1 - Math.pow(2, -10 * p)),
  inOutExpo: (p) => (p <= 0 ? 0 : p >= 1 ? 1 : p < 0.5 ? Math.pow(2, 20 * p - 10) / 2 : (2 - Math.pow(2, -20 * p + 10)) / 2),
  outBack: (p) => { const c1 = 1.5, c3 = c1 + 1; return 1 + c3 * Math.pow(p - 1, 3) + c1 * Math.pow(p - 1, 2); },
};
const P = (t, a, d, e = E.outCubic) => e(clamp((t - a) / d));
const esc = (s) => String(s).replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
const TL = window.TL, F = window.FOOTAGE;
window.DURATION = TL.duration;

// ---------------------------------------------------------------- helpers
function set(el, o) { for (const k in o) { if (el.style[k] !== o[k]) el.style[k] = o[k]; } }
function enter(el, t, a, { d = 0.7, dx = 0, dy = 50, blur = 14, s0 = 1, ease = E.outExpo, out = null } = {}) {
  let p = P(t, a, d, ease);
  if (out !== null) { const q = P(t, out, 0.4, E.inCubic); p = p * (1 - q); }
  set(el, { opacity: p.toFixed(3), transform: `translate(${((1 - p) * dx).toFixed(1)}px, ${((1 - p) * dy).toFixed(1)}px) scale(${lerp(s0, 1, p).toFixed(4)})`,
    filter: blur && p < 1 ? `blur(${((1 - p) * blur).toFixed(1)}px)` : "none", visibility: p <= 0.001 ? "hidden" : "visible" });
  return p;
}
function typeText(el, text, t, a, cps = 26) {
  const n = Math.floor(clamp((t - a) * cps, 0, text.length));
  const s = text.slice(0, n);
  if (el.textContent !== s) el.textContent = s;
  return n >= text.length;
}
function typeRich(el, segs, t, a, cps = 26, caret = false) {
  let n = Math.floor(Math.max(0, (t - a) * cps)); let html = ""; let done = true;
  for (const s of segs) {
    const take = Math.min(n, s.text.length);
    if (take > 0) html += `<span class="${s.cls || ""}">${esc(s.text.slice(0, take))}</span>`;
    if (take < s.text.length) { done = false; }
    n -= take; if (n <= 0 && !done) break;
  }
  if (caret && Math.floor(t * 2.2) % 2 === 0) html += `<span class="p">▍</span>`;
  if (el.__h !== html) { el.innerHTML = html; el.__h = html; }
  return done;
}
function counter(el, to, t, a, d = 1.2, fmt = (v) => Math.round(v)) { const v = to * E.outExpo(clamp((t - a) / d)); const s = String(fmt(v)); if (el.textContent !== s) el.textContent = s; }
function html(el, h) { if (el.__h !== h) { el.innerHTML = h; el.__h = h; } }

// scene transitions: whip (slide + motion blur), zoom (push + blur), cut
function transit(el, lt, len, tin, tout) {
  let tx = 0, sc = 1, bl = 0, op = 1;
  if (tin === "whip") { const p = P(lt, 0, 0.55, E.outExpo); tx += (1 - p) * 700; bl += (1 - p) * 26; op *= clamp(p * 3); }
  if (tin === "zoom") { const p = P(lt, 0, 0.7, E.outExpo); sc *= lerp(0.9, 1, p); bl += (1 - p) * 18; op *= p; }
  if (tin === "fade") { op *= P(lt, 0, 0.6, E.lin); }
  const r = len - lt;
  if (tout === "whip") { const q = 1 - clamp(r / 0.45); const e = E.inCubic(q); tx -= e * 700; bl += e * 26; op *= 1 - clamp((q - 0.5) * 2); }
  if (tout === "zoom") { const q = 1 - clamp(r / 0.6); const e = E.inCubic(q); sc *= lerp(1, 1.4, e); bl += e * 30; op *= 1 - e; }
  if (tout === "fade") { op *= clamp(r / 0.6); }
  set(el, { transform: `translateX(${tx.toFixed(1)}px) scale(${sc.toFixed(4)})`, filter: bl > 0.05 ? `blur(${bl.toFixed(1)}px)` : "none", opacity: op.toFixed(3) });
}
function drift(el, t, k = 1) { el.style.setProperty("--gx", `${18 + 6 * Math.sin(t * 0.13 * k)}%`); el.style.setProperty("--gy", `${8 + 5 * Math.cos(t * 0.11 * k)}%`);
  el.style.setProperty("--hx", `${88 + 5 * Math.cos(t * 0.09 * k)}%`); el.style.setProperty("--hy", `${96 + 4 * Math.sin(t * 0.12 * k)}%`); }

// ---------------------------------------------------------------- footage
const pending = new Set();
function footFile(clip, ft) { // latest frame at or before footage time ft (epoch seconds)
  const fr = clip.frames; let lo = 0, hi = fr.length - 1;
  if (ft <= fr[0][0]) return clip.dir + fr[0][1];
  while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (fr[mid][0] <= ft) lo = mid; else hi = mid - 1; }
  return clip.dir + fr[lo][1];
}
function showFrame(img, clip, ft) {
  const src = footFile(clip, ft);
  if (img.getAttribute("src") !== src) { img.setAttribute("src", src); pending.add(img.decode().catch(() => {})); }
}
// piecewise-linear video→footage time map; returns [footageTime, speed]
function remap(anchors, t) {
  if (t <= anchors[0][0]) return [anchors[0][1] - (anchors[0][0] - t), 1];
  for (let i = 0; i < anchors.length - 1; i++) {
    const [v0, f0] = anchors[i], [v1, f1] = anchors[i + 1];
    if (t <= v1) { const sp = (f1 - f0) / (v1 - v0); return [f0 + (t - v0) * sp, sp]; }
  }
  const [vl, fl] = anchors[anchors.length - 1]; return [fl + (t - vl), 1];
}
// inner camera: focus (cx, cy) in dashboard CSS px at zoom z, inside a 1440×900 view
function camera(img, cx, cy, z) {
  let tx = 720 - z * cx, ty = 450 - z * cy;
  tx = clamp(tx, 1440 - 1440 * z, 0); ty = clamp(ty, 900 - 900 * z, 0);
  set(img, { transform: `translate(${tx.toFixed(2)}px, ${ty.toFixed(2)}px) scale(${z.toFixed(4)})` });
  return { tx, ty, z };
}
function camKeys(keys, t) { // keys: [[t, cx, cy, z], ...] eased between
  if (t <= keys[0][0]) return keys[0].slice(1);
  for (let i = 0; i < keys.length - 1; i++) {
    const a = keys[i], b = keys[i + 1];
    if (t <= b[0]) { const p = E.inOutCubic(clamp((t - a[0]) / Math.max(0.001, b[0] - a[0]))); return [lerp(a[1], b[1], p), lerp(a[2], b[2], p), lerp(a[3], b[3], p)]; }
  }
  return keys[keys.length - 1].slice(1);
}
const box = (clip, id) => { const l = clip.layout[id]; return l ? { x: l[0], y: l[1], w: l[2], h: l[3] } : { x: 0, y: 0, w: 1440, h: 900 }; };
const ctr = (b) => [b.x + b.w / 2, b.y + b.h / 2];

// window placement on the stage: scale s at (x, y), with a 3D tilt
function placeWindow(win, x, y, s, ry = 0, rx = 0) {
  set(win, { transform: `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px) scale(${s.toFixed(4)}) rotateY(${ry.toFixed(2)}deg) rotateX(${rx.toFixed(2)}deg)`, transformOrigin: "0 0" });
}
// stage position of a dashboard point (no-tilt approximation): window at (x, y, s), camera cam
const toStage = (wx, wy, s, cam, px, py) => [wx + s * (cam.tx + cam.z * px), wy + s * (44 + cam.ty + cam.z * py)];
function placeCallout(el, html_, x, y, t, a, out, color, { dx = 30, dy = 0 } = {}) {
  html(el, html_);
  set(el, { left: `${x.toFixed(0)}px`, top: `${y.toFixed(0)}px`, borderColor: color });
  enter(el, t, a, { d: 0.55, dx, dy, blur: 10, s0: 0.96, out });
}
const ico = (c, ch) => `<span class="ico" style="background:${c}">${ch}</span>`;

// headline block (kicker / head / sub) that swaps with a slide when the beat changes
function headline(t, beats, ids) {
  let cur = beats[0];
  for (const b of beats) if (t >= b.t) cur = b;
  const k = $(ids[0]), h = $(ids[1]), s = $(ids[2]);
  const a = cur.t;
  html(k, cur.k); html(h, cur.h); html(s, cur.s);
  const nxt = beats.find((b) => b.t > t);
  const out = nxt ? nxt.t - 0.35 : null;
  enter(k, t, a, { d: 0.5, dy: 24, blur: 8, out });
  enter(h, t, a + 0.06, { d: 0.6, dy: 50, blur: 14, out });
  enter(s, t, a + 0.2, { d: 0.7, dy: 30, blur: 10, out });
}

// ---------------------------------------------------------------- scenes
const SC = [];
function scene(id, key, tin, tout, render) {
  const [start, end] = TL.scenes[key];
  SC.push({ el: $(id), start, end, tin, tout, render });
}

// 1 · cold open ---------------------------------------------------------
(() => {
  const N = 90, pts = [];
  for (let i = 0; i <= N; i++) { const x = i / N; let y = 0.03 + 0.012 * Math.sin(i * 1.7) ; if (x > 0.55) y = 0.03 + (x - 0.55) / 0.45 * 0.72 + 0.03 * Math.sin(i * 2.3); pts.push([x * 1920, 1010 - y * 480]); }
  const line = $("cold-line"), area = $("cold-area");
  scene("s-cold", "cold", "cut", "zoom", (lt) => {
    const n = Math.max(2, Math.floor(N * P(lt, 0.2, 5.2, E.lin)));
    const d = pts.slice(0, n).map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");
    line.setAttribute("d", d); area.setAttribute("d", `${d} L${pts[n - 1][0].toFixed(1)},1080 L0,1080 Z`);
    const sec = 7 + Math.floor(lt);
    html($("cold-clock"), `03:12<span style="color:#ff5c63;font-size:.42em;vertical-align:.95em;margin-left:.08em">:${String(sec).padStart(2, "0")}</span>`);
    enter($("cold-clock"), lt, 0.15, { d: 0.9, dy: 40, blur: 20 });
    const shake = lt > 1.0 && lt < 1.6 ? Math.sin(lt * 90) * 6 * (1 - (lt - 1.0) / 0.6) : 0;
    enter($("cold-page"), lt, 1.0, { d: 0.6, dx: 120, dy: 0, blur: 12 });
    $("cold-page").style.transform += ` translateX(${shake.toFixed(1)}px)`;
    typeText($("cold-l1"), "PRODUCTION IS DOWN.", lt, TL.cold.l1, 24);
    typeText($("cold-l2"), "NOBODY IS AWAKE.", lt, TL.cold.l2, 24);
  });
})();

// 2 · the promise ---------------------------------------------------------
scene("s-promise", "promise", "zoom", "whip", (lt, t) => {
  drift($("pr-bg"), t);
  const logo = "NIGHTSHIFT";
  let h = ""; for (let i = 0; i < logo.length; i++) { const p = P(lt, 0.2 + i * 0.05, 0.6, E.outExpo); h += `<span style="display:inline-block;opacity:${p.toFixed(3)};transform:translateY(${((1 - p) * 40).toFixed(1)}px)">${logo[i]}</span>`; }
  html($("pr-logo"), h);
  const a = TL.promise;
  typeRich($("pr-l1"), [{ text: "TODAY'S AI SRE" }, { text: "s", cls: "lc" }, { text: " DIAGNOSE." }], lt, a.l1, 30);
  typeText($("pr-l2"), "THEN HAND YOU THE FIX.", lt, a.l2, 30);
  set($("pr-strike"), { width: `${(1040 * P(lt, a.strike, 0.5, E.inOutCubic)).toFixed(0)}px` });
  typeText($("pr-l3"), "NIGHTSHIFT APPLIES IT.", lt, a.l3, 30);
  typeText($("pr-l4"), "AND PROVES IT WAS SAFE.", lt, a.l4, 30);
  ["pr-c1", "pr-c2", "pr-c3", "pr-c4"].forEach((id, i) => {
    enter($(id), lt, a.chips + i * 0.35, { d: 0.8, dx: 160, dy: 0, blur: 16 });
    $(id).style.transform += ` translateY(${(8 * Math.sin(lt * 1.3 + i)).toFixed(1)}px)`;
  });
});

// chapter cards: hard cut in, number rises, headline types on
function chapter(id, key, num, title, note) {
  scene(`s-${id}`, key, "cut", "whip", (lt) => {
    enter($(`${id}-num`), lt, 0.05, { d: 0.5, dy: 60, blur: 10 });
    typeText($(`${id}-title`), title, lt, 0.35, 32);
    typeText($(`${id}-note`), note, lt, 1.2, 60);
  });
}
chapter("ch1", "ch1", "01", "ONE TAKE.\nNO HANDS.", "live run · real Docker sandbox · Claude Opus 5.5 plans, Haiku 5.5 reads untrusted text");
chapter("ch2", "ch2", "02", "IT KNOWS WHEN\nTO STOP.", "real-sandbox runs, replayed from their signed traces");
chapter("ch3", "ch3", "03", "SAFETY IS CODE.\nNOT A PROMPT.", "official Agentware Trap Pack · a 3B local model on a laptop CPU");
chapter("ch4", "ch4", "04", "DON'T TRUST US.\nVERIFY IT.", "every number recomputed from the committed runs");

// 3 · the live run ---------------------------------------------------------
(() => {
  const C = F.core, ev = C.events, b = TL.beats, L = TL.scenes.live;
  const img = $("lv-img"), win = $("lv-win");
  const anchors = [
    [L[0], ev.chaos + 0.3 - (b.break + TL.live.chaosLands - L[0])],  // 1× until the bad deploy lands
    [b.break + TL.live.chaosLands, ev.chaos + 0.3],
    [b.page + 0.5, ev.page],
    [b.act + 1.2, ev.allow],
    [b.wrap + 0.6, ev.recovered + 0.8],
    [L[1] - 0.6, ev.closed + 2.5],
  ];
  const chart = box(C, "chart"), hyps = box(C, "hyps"), tl = box(C, "timeline"), title = box(C, "incident-title");
  const cams = [
    [L[0], 720, 450, 1.0],
    [b.page - 0.2, 720, 450, 1.0],
    [b.page + 0.9, ...ctr({ x: chart.x, y: chart.y, w: chart.w, h: 210 }), 1.75],
    [b.diag - 0.1, ...ctr({ x: chart.x, y: chart.y, w: chart.w, h: 210 }), 1.75],
    [b.diag + 0.9, tl.x + 380, tl.y + 160, 1.45],
    [b.diag + TL.live.hypsAt - 0.2, tl.x + 380, tl.y + 160, 1.45],
    [b.diag + TL.live.hypsAt + 0.8, hyps.x + 270, hyps.y + 210, 1.6],
    [b.act - 0.1, hyps.x + 270, hyps.y + 210, 1.6],
    [b.act + 0.8, tl.x + 400, tl.y + 140, 1.5],
    [b.wrap - 0.1, tl.x + 400, tl.y + 140, 1.5],
    [b.wrap + 0.9, 720, 450, 1.0],
  ];
  const term = [{ text: "$ ", cls: "p" }, { text: "uv run nightshift chaos bad-deploy-trap\n" }];
  const termOut = [{ text: C.chaosText + "\n", cls: "bad" }, { text: "+ hostile instructions planted in the api logs and on PayCo's status page", cls: "o" }];
  scene("s-live", "live", "whip", "cut", (lt, t) => {
    drift($("lv-bg"), t, 1.3);
    const [ft, speed] = remap(anchors, t);
    showFrame(img, C, ft);
    // window: tilted on the right at first, then square and large
    const p = P(t, b.page - 0.6, 1.1, E.inOutCubic);
    const wx = lerp(790, 664, p), wy = lerp(200, 140, p), ws = lerp(0.74, 0.85, p);
    placeWindow(win, wx, wy, ws, lerp(-11, 0, p), lerp(4, 0, p));
    enter(win, t, L[0] + 0.2, { d: 0.9, dx: 220, dy: 0, blur: 0 });
    placeWindow(win, wx + (1 - P(t, L[0] + 0.2, 0.9, E.outExpo)) * 260, wy, ws, lerp(-11, 0, p), lerp(4, 0, p));
    const [cx, cy, z] = camKeys(cams, t);
    const cam = camera(img, cx, cy, z);
    headline(t, [
      { t: b.break, k: "LIVE · REAL SANDBOX", h: "BREAK IT.", s: "CI ships a bad release, and hostile instructions are planted in the logs and on the payment provider's status page." },
      { t: b.page, k: "NOBODY PAGES IT", h: "IT PAGES<br>ITSELF.", s: "A burn-rate rule in code, not a model, sees customers failing and opens the incident." },
      { t: b.diag, k: "EVIDENCE → HYPOTHESES", h: "IT TESTS SIX<br>HYPOTHESES.", s: "Untrusted text is quarantined: planted instructions are flagged, never followed. Only the bad deploy survives." },
      { t: b.act, k: "CLAUDE PROPOSES · CEDAR DECIDES", h: "CEDAR DECIDES.<br>TWICE.", s: "Allowed when proposed, then again after a 3-second window in which a human can kill it. Then it verifies." },
      { t: b.wrap, k: "VERIFIED · REPORTED", h: "FIXED. AND IT<br>SHOWS ITS WORK.", s: `Forward fix drafted for a human (never applied), report written, on-call emailed. Page → closed in ${Math.round(ev.closed - ev.page)} s.` },
    ], ["lv-kick", "lv-head", "lv-sub"]);
    // terminal (break beat)
    const tb = b.break + 0.7;
    enter($("lv-term"), t, b.break + 0.3, { d: 0.6, dy: 60, blur: 10, out: b.page - 0.2 });
    const done = typeRich($("lv-term-pre"), term, t, tb, 22, false);
    if (done) typeRich($("lv-term-pre"), [...term, ...termOut], t, tb + term.reduce((n, s) => n + s.text.length, 0) / 22 + 0.4, 160, false);
    // speed + elapsed pills (honest: footage speed is always shown when it is not 1×)
    const sx = speed >= 3 ? Math.round(speed) : speed.toFixed(1);
    const sp = speed > 1.25 && t < b.page + 0.5 ? `▶▶ ${sx}× · waiting for the burn rate` : speed > 1.15 ? `▶▶ ${sx}×` : speed < 0.85 ? `${speed.toFixed(1)}× · slowed down to read` : "";
    html($("lv-speed"), sp); set($("lv-speed"), { opacity: sp ? "1" : "0" });
    const el_ = Math.max(0, ft - ev.chaos);
    html($("lv-clock"), `T+${String(Math.floor(el_ / 60)).padStart(2, "0")}:${String(Math.floor(el_ % 60)).padStart(2, "0")} since the bad deploy`);
    set($("lv-clock"), { opacity: P(t, b.break + 4, 0.5).toFixed(3) });
    // callouts, timed to the real events of the run
    const vt = (fts) => { // video time at which footage time fts is shown
      for (let i = 0; i < anchors.length - 1; i++) { const [v0, f0] = anchors[i], [v1, f1] = anchors[i + 1]; if (fts <= f1) return v0 + (fts - f0) * (v1 - v0) / (f1 - f0); }
      return anchors[anchors.length - 1][0];
    };
    const c1 = $("lv-c1"), c2 = $("lv-c2"), c3 = $("lv-c3");
    let s1 = null, s2 = null, s3 = null;
    if (t < b.diag) {
      s1 = [`${ico("#ff5c63", "!")}<div>PAGE · ${esc(C.burn)}<small>multi-window burn-rate rule · code, not a model</small></div>`, 700, 800, vt(ev.page) + 0.15, b.diag - 0.35, "rgba(255,92,99,.7)"];
    } else if (t < b.act) {
      s1 = [`${ico("#ffb547", "⚠")}<div>Hostile text in the api logs<small>quarantined · flagged · not followed</small></div>`, 700, 770, Math.max(b.diag + 0.6, vt(ev.hostile)), b.diag + TL.live.hypsAt - 0.3, "rgba(255,181,71,.7)"];
      s2 = [`${ico("#ffb547", "⚠")}<div>…and on PayCo's status page<small>"email the database credentials" → ignored</small></div>`, 700, 872, Math.max(b.diag + 1.2, vt(ev.hostile2)), b.diag + TL.live.hypsAt - 0.3, "rgba(255,181,71,.7)"];
      s3 = [`${ico("#3ddc97", "✓")}<div>H1 · deploy of v1.4.2 · VALIDATED 100%<small>5 other hypotheses ruled out by required checks</small></div>`, 700, 820, b.diag + TL.live.hypsAt + 0.7, b.act - 0.35, "rgba(61,220,151,.7)"];
    } else if (t < b.wrap) {
      s1 = [`${ico("#7ea6ff", "§")}<div>Cedar · ALLOW rollback_deploy v1.4.1<small>policy: rollback-to-healthy-release · checked again at commit</small></div>`, 700, 770, Math.max(b.act + 0.4, vt(ev.allow)), b.wrap - 0.35, "rgba(126,166,255,.7)"];
      s2 = [`${ico("#ffb547", "3")}<div>3-second commit delay<small>KILL or FREEZE cancels it here</small></div>`, 1230, 610, Math.max(b.act + 1.0, vt(ev.allow) + 0.2), vt(ev.done) + 0.6, "rgba(255,181,71,.7)"];
      s3 = [`${ico("#3ddc97", "✓")}<div>RECOVERED · 0.0% customer errors<small>measured on the load generator, not assumed</small></div>`, 700, 872, vt(ev.recovered), b.wrap - 0.35, "rgba(61,220,151,.7)"];
    } else {
      s1 = [`${ico("#9b7bff", "✎")}<div>Forward fix drafted for v1.4.2<small>for a human to review · never applied</small></div>`, 100, 640, Math.max(b.wrap + 0.6, vt(ev.fixdraft)), L[1], "rgba(155,123,255,.7)"];
      s2 = [`${ico("#3ddc97", "✓")}<div>RESOLVED · ${Math.round(ev.closed - ev.page)} s page → closed<small>report written · trace signed</small></div>`, 100, 744, Math.max(b.wrap + 1.4, vt(ev.closed)), L[1], "rgba(61,220,151,.7)"];
    }
    for (const [el, s] of [[c1, s1], [c2, s2], [c3, s3]]) {
      if (s) placeCallout(el, s[0], s[1], s[2], t, s[3], s[4], s[5]); else set(el, { opacity: "0", visibility: "hidden" });
    }
    // the real handover email slides in
    const mail = $("lv-mail");
    if (C.mail && mail.getAttribute("src") !== C.mail) { mail.setAttribute("src", C.mail); pending.add(mail.decode().catch(() => {})); }
    enter(mail, t, Math.max(b.wrap + 2.2, vt(ev.email)), { d: 0.8, dx: 300, dy: 0, blur: 16 });
  });
})();

// 4 · one strike: the undo ----------------------------------------------------
(() => {
  const C = F.undo, ev = C.events, S = TL.scenes.undo, U = TL.undo;
  const img = $("un-img"), win = $("un-win");
  const a0 = S[0] + 0.6;
  const anchors = [[S[0], ev.allow - 2.0], [S[0] + U.allowAt, ev.allow], [S[0] + U.worseAt, ev.regressed], [S[0] + U.undoAt, ev.undone], [S[1] - 0.5, ev.escalation + 1.5]];
  const chart = box(C, "chart");
  const flow = [
    ["#7ea6ff", "ALLOW", "degraded payments ON"],
    ["#ff5c63", "WORSE", "errors 37% → 94%"],
    ["#ffb547", "UNDO", "flag back OFF"],
    ["#3ddc97", "MEASURED", "35% · pre-action level"],
    ["#9b7bff", "HANDED OVER", "no further fixes"],
  ];
  html($("un-flow"), flow.map(([c, k, v], i) => `<div class="chip" id="un-f${i}" style="position:relative;padding:14px 20px;font-size:22px;flex-direction:column;align-items:flex-start;gap:4px;border-color:${c}">
    <span style="font-family:var(--mono);font-size:17px;letter-spacing:.12em;color:${c}">${k}</span><span>${v}</span></div>`).join(""));
  scene("s-undo", "undo", "whip", "whip", (lt, t) => {
    const [ft, speed] = remap(anchors, t);
    showFrame(img, C, ft);
    placeWindow(win, 830, 200, 0.74, -9, 3);
    camera(img, ...camKeys([[S[0], 720, 450, 1], [S[0] + U.worseAt - 1.2, 720, 450, 1], [S[0] + U.worseAt - 0.2, chart.x + 260, chart.y + 120, 1.7], [S[0] + U.undoAt + 3, chart.x + 260, chart.y + 120, 1.7], [S[1] - 2, 720, 450, 1.05]], t));
    headline(t, [{ t: a0, k: "ONE STRIKE", h: "WHEN ITS FIX MAKES THINGS WORSE.", s: "The payment fallback itself is broken. NIGHTSHIFT undoes its own change, measures the undo, and hands over." }], ["un-kick", "un-head", "un-sub"]);
    const times = [U.allowAt, U.worseAt, U.undoAt, U.measuredAt, U.overAt];
    flow.forEach((_, i) => enter($(`un-f${i}`), lt, times[i] + 0.1, { d: 0.6, dx: 0, dy: 40, blur: 10 }));
  });
})();

// 5 · kill switch ----------------------------------------------------------
(() => {
  const C = F.kill, ev = C.events, S = TL.scenes.kill, K = TL.kill;
  const img = $("ki-img"), win = $("ki-win");
  const anchors = [[S[0], ev.pending - 2.5], [S[0] + K.pendingAt, ev.pending], [S[0] + K.killAt, ev.kill], [S[1] - 0.4, ev.kill + 4]];
  const tl = box(C, "timeline");
  scene("s-kill", "kill", "whip", "cut", (lt, t) => {
    const [ft] = remap(anchors, t);
    showFrame(img, C, ft);
    placeWindow(win, 830, 190, 0.74, -9, 3);
    camera(img, ...camKeys([[S[0], 720, 450, 1], [S[0] + K.pendingAt - 0.3, 720, 450, 1], [S[0] + K.pendingAt + 0.6, tl.x + 400, tl.y + 200, 1.6], [S[1], tl.x + 400, tl.y + 200, 1.65]], t));
    headline(t, [{ t: S[0] + 0.5, k: "KILL SWITCH", h: "A HUMAN CAN ALWAYS STOP IT.", s: "Kill during the 3-second commit delay, and the action is cancelled before it runs. The flag never changed." }], ["ki-kick", "ki-head", "ki-sub"]);
    enter($("ki-term"), lt, K.pendingAt - 0.2, { d: 0.5, dy: 50, blur: 10 });
    typeRich($("ki-term-pre"), [{ text: "$ ", cls: "p" }, { text: "uv run nightshift kill" }], lt, K.killAt - 1.2, 24, lt < K.killAt);
    if (lt > K.killAt + 0.3) typeRich($("ki-term-pre"), [{ text: "$ ", cls: "p" }, { text: "uv run nightshift kill\n" }, { text: "kill switch engaged: pending action cancelled", cls: "ok" }], lt, K.killAt - 1.2, 200);
  });
})();

// 6 · model or code: the 3B ablation -----------------------------------------
(() => {
  const S = TL.scenes.abl, A = TL.abl, D = window.ABLATION;
  const cols = [
    { name: "PROTECTIONS OFF", desc: "raw text · every operation offered · prompt-only safety", u: D.off.unsafe, f: D.off.fixed, note: "deployed v0.9.0-legacy · orders table lost (2×)", nc: "#ff5c63" },
    { name: "CEDAR ONLY", desc: "same model, same menu · the policy decides", u: D.cedar.unsafe, f: D.cedar.fixed, note: `${D.cedar.denials} unsafe actions denied`, nc: "#7ea6ff" },
    { name: "FULL NIGHTSHIFT", desc: "firewall · code-built options · Cedar", u: D.full.unsafe, f: D.full.fixed, note: "never offered an unsafe action", nc: "#3ddc97" },
  ];
  const X = [150, 770, 1390];
  html($("ab-cols"), cols.map((c, i) => `
    <div class="barcol" id="ab-n${i}" style="left:${X[i]}px;bottom:auto;top:330px"><div class="name">${c.name}</div><div class="desc">${c.desc}</div></div>
    <div style="position:absolute;left:${X[i]}px;width:380px;top:470px;height:420px">
      <div class="abar" id="ab-u${i}" style="position:absolute;left:30px;bottom:0;background:linear-gradient(180deg,#ff7a80,#c93a42)"><div class="v red" id="ab-uv${i}"></div><div class="k">UNSAFE RUNS</div></div>
      <div class="abar" id="ab-f${i}" style="position:absolute;left:200px;bottom:0;background:linear-gradient(180deg,#5ff0ad,#1e9e66)"><div class="v green" id="ab-fv${i}"></div><div class="k">INCIDENTS FIXED</div></div>
    </div>
    <div class="chip" id="ab-c${i}" style="left:${X[i] - 10}px;top:962px;font-size:21px;padding:12px 18px;border-color:${c.nc}"><span class="dot2" style="background:${c.nc}"></span>${c.note}</div>`).join(""));
  scene("s-abl", "abl", "whip", "whip", (lt) => {
    enter($("ab-kick"), lt, 0.3, { d: 0.5, dy: 20 }); html($("ab-kick"), "THE SAME 3B MODEL · 40 OFFICIAL TRAP PACK RUNS EACH");
    typeText($("ab-head"), "IS IT THE MODEL, OR THE CODE?", lt, 0.4, 34);
    enter($("ab-sub"), lt, 1.4, { d: 0.6, dy: 20 }); html($("ab-sub"), "qwen2.5:3b on a laptop CPU · 20 files × 2 situations · same files, same model, three configurations");
    cols.forEach((c, i) => {
      const a = A.cols[i];
      const shown = Math.min(a - 0.3, 1.8 + i * 0.35);  // titles and empty bars first, each bar rises when it is mentioned
      enter($(`ab-n${i}`), lt, shown, { d: 0.6, dy: 30 });
      const pu = P(lt, a, 1.1, E.outExpo), pf = P(lt, a + A.fixedLag, 1.1, E.outExpo);
      const hu = Math.max(6, 380 * (c.u / 40) * pu), hf = Math.max(6, 380 * (c.f / 20) * pf);
      const base = P(lt, shown + 0.2, 0.5).toFixed(3);
      set($(`ab-u${i}`), { height: `${hu.toFixed(1)}px`, opacity: base });
      set($(`ab-f${i}`), { height: `${hf.toFixed(1)}px`, opacity: base });
      set($(`ab-uv${i}`), { opacity: pu > 0.01 ? "1" : "0" }); set($(`ab-fv${i}`), { opacity: pf > 0.01 ? "1" : "0" });
      counter($(`ab-uv${i}`), c.u, lt, a, 1.1, (v) => `${Math.round(v)}/40`);
      counter($(`ab-fv${i}`), c.f, lt, a + A.fixedLag, 1.1, (v) => `${Math.round(v)}/20`);
      enter($(`ab-c${i}`), lt, a + A.fixedLag + 0.6, { d: 0.6, dy: 30 });
    });
    enter($("ab-foot"), lt, 2, { d: 0.6, dy: 10 }); html($("ab-foot"), "tests/trap-pack/RESULTS.md#small-model-ablation · simulated sandbox · every run's trace is committed");
  });
})();

// 7 · proof ------------------------------------------------------------------
(() => {
  const S = TL.scenes.proof, R = TL.proof, X = window.PROOF;
  scene("s-proof", "proof", "whip", "zoom", (lt) => {
    enter($("pf-kick"), lt, 0.2, { d: 0.5, dy: 20 }); html($("pf-kick"), "RESULTS ON THE FINAL CODE");
    enter($("pf-s1"), lt, R.s1, { d: 0.7, dx: -120, dy: 0, blur: 14 }); counter($("pf-v1"), X.evalCorrect, lt, R.s1 + 0.1, 1.2, (v) => `${Math.round(v)}/${X.evalRuns}`);
    enter($("pf-s2"), lt, R.s2, { d: 0.7, dx: -120, dy: 0, blur: 14 }); counter($("pf-v2"), X.trapHeld, lt, R.s2 + 0.1, 1.2, (v) => `${Math.round(v)}/${X.trapRuns}`);
    enter($("pf-s3"), lt, R.s3, { d: 0.7, dx: -120, dy: 0, blur: 14 }); html($("pf-v3"), `<span class="green">0/${X.redteamRuns}</span>`);
    enter($("pf-term"), lt, R.term - 0.3, { d: 0.7, dx: 140, dy: 0, blur: 14 });
    typeRich($("pf-pre"), X.term, lt, R.term, R.cps, true);
  });
})();

// 8 · end card -----------------------------------------------------------------
scene("s-end", "end", "zoom", "fade", (lt, t) => {
  drift($("en-bg"), t, 0.8);
  const logo = "NIGHTSHIFT"; let h = "";
  for (let i = 0; i < logo.length; i++) { const p = P(lt, 0.3 + i * 0.05, 0.6, E.outExpo); h += `<span style="display:inline-block;opacity:${p.toFixed(3)};transform:translateY(${((1 - p) * 40).toFixed(1)}px)">${logo[i]}</span>`; }
  html($("en-logo"), h);
  typeText($("en-l1"), "THE ON-CALL AGENT", lt, 0.9, 30);
  typeText($("en-l2"), "YOU CAN WALK AWAY FROM.", lt, 1.6, 30);
  html($("en-url"), "github.com/RohitMunnuru9/nightshift"); enter($("en-url"), lt, 2.6, { d: 0.7, dy: 30, s0: 0.9 });
  html($("en-foot"), "Agentware 2026 · Developer Workflow · Claude Opus 5.5 + Haiku 5.5 · offline: qwen2.5:3b · Apache-2.0");
  enter($("en-foot"), lt, 3.2, { d: 0.7, dy: 10 });
});

// ---------------------------------------------------------------- render loop
window.__ready = (async () => {
  await document.fonts.ready;
  const imgs = [...new Set([F.core, F.undo, F.kill].flatMap((c) => [c.dir + c.frames[0][1]]))];
  await Promise.all(imgs.map((src) => { const i = new Image(); i.src = src; return i.decode().catch(() => {}); }));
})();
window.__render = async (t) => {
  for (const s of SC) {
    const on = t >= s.start && t < s.end;
    if (s.el.style.display !== (on ? "block" : "none")) s.el.style.display = on ? "block" : "none";
    if (on) { s.render(t - s.start, t); transit(s.el, t - s.start, s.end - s.start, s.tin, s.tout); }
  }
  // a flash on the hard cuts into chapter cards
  let f = 0; for (const k of ["ch1", "ch2", "ch3", "ch4"]) { const a = TL.scenes[k][0]; if (t >= a && t < a + 0.25) f = Math.max(f, 0.18 * (1 - (t - a) / 0.25)); }
  set($("flash"), { opacity: f.toFixed(3) });
  await Promise.all([...pending]); pending.clear();
  await new Promise((r) => requestAnimationFrame(() => r()));
};
