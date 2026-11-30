// Synthesise the soundtrack (music bed + sound effects) from the same timeline the visuals use. No samples, no downloads.
// node audio.mjs VID_DIR  →  VID_DIR/music.wav, VID_DIR/sfx.wav (48 kHz stereo)
import fs from "node:fs";
import vm from "node:vm";

const VID = process.argv[2];
const ctx = { window: {} }; vm.createContext(ctx);
vm.runInContext(fs.readFileSync(`${VID}/footage.js`, "utf8"), ctx);
vm.runInContext(fs.readFileSync(`${VID}/timeline.js`, "utf8"), ctx);
const TL = ctx.window.TL, F = ctx.window.FOOTAGE;
const SR = 48000, DUR = TL.duration + 2, N = Math.ceil(DUR * SR);
const bus = () => [new Float32Array(N), new Float32Array(N)];
const music = bus(), sfx = bus();
let seed = 12345; const rnd = () => ((seed = (seed * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff) * 2 - 1;
const mtof = (m) => 440 * Math.pow(2, (m - 69) / 12);

function add(b, i, l, r) { if (i >= 0 && i < N) { b[0][i] += l; b[1][i] += r; } }
// soft saw (6 harmonics) through a one-pole low-pass, attack/release envelope, stereo pan
function pad(b, t0, dur, f, amp, { atk = 1.2, rel = 1.6, pan = 0, cut = 1400, det = 0.004 } = {}) {
  const i0 = Math.floor(t0 * SR), n = Math.floor((dur + rel) * SR), a = 1 - Math.exp(-2 * Math.PI * cut / SR);
  let y = 0, p1 = Math.random() * 6, p2 = Math.random() * 6;
  for (let k = 0; k < n; k++) {
    const t = k / SR; let s = 0;
    for (let h = 1; h <= 6; h++) s += (Math.sin(p1 * h) + Math.sin(p2 * h)) / h;
    p1 += 2 * Math.PI * f * (1 + det) / SR; p2 += 2 * Math.PI * f * (1 - det) / SR;
    y += a * (s - y);
    const env = Math.min(1, t / atk) * (t > dur ? Math.max(0, 1 - (t - dur) / rel) : 1);
    const v = y * env * amp * 0.12;
    add(b, i0 + k, v * (1 - pan) , v * (1 + pan));
  }
}
function sine(b, t0, dur, f, amp, { atk = 0.005, decay = 0.3, pan = 0, glide = 0 } = {}) {
  const i0 = Math.floor(t0 * SR), n = Math.floor(dur * SR); let ph = 0;
  for (let k = 0; k < n; k++) {
    const t = k / SR, ff = f * (1 + glide * Math.exp(-t * 30));
    ph += 2 * Math.PI * ff / SR;
    const env = Math.min(1, t / atk) * Math.exp(-t / decay);
    const v = Math.sin(ph) * env * amp; add(b, i0 + k, v * (1 - pan), v * (1 + pan));
  }
}
function kick(b, t0, amp = 0.5) { // pitch-dropping sine
  const i0 = Math.floor(t0 * SR), n = Math.floor(0.45 * SR); let ph = 0;
  for (let k = 0; k < n; k++) { const t = k / SR; ph += 2 * Math.PI * (45 + 90 * Math.exp(-t * 28)) / SR;
    const v = Math.sin(ph) * Math.exp(-t * 7) * amp; add(b, i0 + k, v, v); }
}
function noise(b, t0, dur, amp, { lo = 200, hi = 6000, sweep = "up", shape = "swell", pan = 0 } = {}) { // band-limited sweep
  const i0 = Math.floor(t0 * SR), n = Math.floor(dur * SR); let lp = 0, hp = 0, prev = 0;
  for (let k = 0; k < n; k++) {
    const p = k / n, x = rnd();
    const fc = sweep === "up" ? lo * Math.pow(hi / lo, p) : sweep === "down" ? hi * Math.pow(lo / hi, p) : hi;
    const a = 1 - Math.exp(-2 * Math.PI * fc / SR); lp += a * (x - lp);
    hp = 0.97 * (hp + lp - prev); prev = lp;
    const env = shape === "swell" ? Math.sin(Math.PI * Math.pow(p, 0.7)) : shape === "hit" ? Math.exp(-p * 8) : Math.pow(1 - p, 2);
    const v = hp * env * amp; add(b, i0 + k, v * (1 - pan), v * (1 + pan));
  }
}
const whoosh = (t, amp = 0.55) => noise(sfx, t - 0.18, 0.55, amp, { lo: 300, hi: 7000, sweep: "up" });
const tick = (t, amp = 0.16) => noise(sfx, t, 0.018, amp, { lo: 3000, hi: 9000, sweep: "flat", shape: "hit" });
const thump = (t) => { kick(sfx, t, 0.75); noise(sfx, t, 0.5, 0.25, { lo: 80, hi: 900, sweep: "down", shape: "hit" }); };
const beep = (t, f = 880, amp = 0.22) => { sine(sfx, t, 0.16, f, amp, { decay: 0.08 }); sine(sfx, t + 0.18, 0.16, f * 1.25, amp, { decay: 0.08 }); };
const chime = (t, amp = 0.2) => [84, 88, 91, 96].forEach((m, i) => sine(sfx, t + i * 0.07, 1.4, mtof(m), amp * (1 - i * 0.12), { decay: 0.5, pan: (i - 1.5) * 0.25 }));
const buzz = (t, amp = 0.22) => { const i0 = Math.floor(t * SR), n = Math.floor(0.22 * SR);
  for (let k = 0; k < n; k++) { const s = Math.sign(Math.sin(2 * Math.PI * 110 * k / SR)) * 0.6 + Math.sin(2 * Math.PI * 220 * k / SR) * 0.4; const v = s * amp * Math.exp(-k / n * 2.5); add(sfx, i0 + k, v, v); } };
const typing = (t0, chars, cps, amp = 0.09) => { for (let i = 0; i < chars; i++) tick(t0 + i / cps + rnd() * 0.004, amp * (0.75 + 0.25 * Math.abs(rnd()))); };

// ---------------------------------------------------------------- music: A minor pad, bass, pulse, arpeggio
const S = TL.scenes, beat = 60 / 92, bar = 4 * beat;
const prog = [[57, 64, 67, 71, 72], [53, 60, 64, 69, 72], [48, 55, 64, 67, 74], [52, 59, 67, 71, 74]]; // Am9 Fmaj7 Cadd9 Em7
const musicStart = S.promise[0] - 0.4, musicEnd = TL.duration;
// cold open: a dark drone and a heartbeat
pad(music, 0, S.cold[1] + 0.5, mtof(33), 1.4, { atk: 0.8, rel: 1.2, cut: 300 });
for (let t = 0.6; t < S.cold[1]; t += 0.86) { kick(music, t, 0.32); kick(music, t + 0.22, 0.18); }
for (let c = 0, t = musicStart; t < musicEnd; c++, t += 2 * bar) {
  const ch = prog[c % 4], d = 2 * bar;
  ch.forEach((m, i) => pad(music, t, d, mtof(m), 0.9 - i * 0.08, { pan: (i - 2) * 0.22, cut: 1300 }));
  pad(music, t, d, mtof(ch[0] - 12), 0.9, { cut: 400 });
}
const drive = [[S.live[0] + 0.4, S.live[1]], [S.undo[0], S.kill[1]], [S.abl[0] + 0.4, S.proof[1]]];
for (const [a, z] of drive) {
  for (let t = musicStart + Math.ceil((a - musicStart) / beat) * beat; t < z - 0.2; t += beat) {
    kick(music, t, 0.28);
    noise(music, t + beat / 2, 0.05, 0.05, { lo: 6000, hi: 12000, sweep: "flat", shape: "hit" });
    const c = Math.floor((t - musicStart) / (2 * bar)) % 4, ch = prog[c];
    const step = Math.round((t - musicStart) / (beat / 2));
    sine(music, t, 0.4, mtof(ch[step % ch.length] + 12), 0.05, { decay: 0.18, pan: step % 2 ? 0.3 : -0.3 });
    sine(music, t + beat / 2, 0.4, mtof(ch[(step + 2) % ch.length] + 12), 0.04, { decay: 0.18, pan: step % 2 ? -0.3 : 0.3 });
  }
}
// ---------------------------------------------------------------- sound effects on the real cues
const live = S.live, b = TL.beats, ev = F.core.events, br = b.break;
const anchors = [[live[0], ev.chaos + 0.3 - (br + TL.live.chaosLands - live[0])], [br + TL.live.chaosLands, ev.chaos + 0.3],
  [b.page + 0.5, ev.page], [b.act + 1.2, ev.allow], [b.act + TL.live.recoveredAt, ev.recovered], [live[1] - 0.6, ev.closed + 2.5]];
const vt = (f) => { for (let i = 0; i < anchors.length - 1; i++) { const [v0, f0] = anchors[i], [v1, f1] = anchors[i + 1]; if (f <= f1) return v0 + (f - f0) * (v1 - v0) / (f1 - f0); } return anchors[anchors.length - 1][0]; };
// cold open: a low rumble, two pager buzzes, an alarm when production goes down
noise(sfx, 0.1, 1.4, 0.3, { lo: 60, hi: 500, sweep: "up" });
buzz(S.cold[0] + TL.cold.l1 - 0.05, 0.2); buzz(S.cold[0] + TL.cold.l1 + 0.3, 0.2);
noise(sfx, S.cold[1] - 0.9, 1.1, 0.45, { lo: 150, hi: 9000, sweep: "up" });
// promise: the particles assemble into the wordmark
noise(sfx, S.promise[0] + TL.promise.l3 - 0.4, 1.8, 0.32, { lo: 200, hi: 8000, sweep: "up" });
chime(S.promise[0] + TL.promise.l3 + 1.2, 0.12);
// chapter turns: a riser into a soft hit, a whoosh out
for (const k of ["ch1", "ch2", "ch3", "ch4"]) {
  noise(sfx, S[k][0] - 0.7, 0.8, 0.22, { lo: 300, hi: 6000, sweep: "up" }); thump(S[k][0] + 0.05); whoosh(S[k][1] - 0.1, 0.4);
}
// live run: cues on the nine beats
const d6 = TL.vo[5][2] - TL.vo[5][1], land = br + TL.live.chaosLands, hy0 = b.diag + TL.live.hypsAt - 0.6, cd0 = b.act + 0.3 * d6, rb0 = b.act + 0.62 * d6;
whoosh(S.live[0] + 0.2, 0.35);
noise(sfx, land - 1.4, 1.4, 0.3, { lo: 6000, hi: 300, sweep: "down" });            // the release falls
kick(sfx, land, 0.9); noise(sfx, land, 0.6, 0.4, { lo: 80, hi: 2500, sweep: "down", shape: "hit" });  // impact
whoosh(land + 1.3, 0.3);
[0, 1].forEach((i) => { const x = land + 1.3 + 0.9 + i * 1.1; for (let k = 0; k < 5; k++) noise(sfx, x + k * 0.05, 0.03, 0.2, { lo: 1500, hi: 6000, sweep: "flat", shape: "hit" }); });
whoosh(b.page, 0.3); beep(b.page + 0.45, 880, 0.24);
whoosh(b.diag, 0.3); [0, 1].forEach((i) => kick(sfx, b.diag + 1.6 + i * 0.03, 0.35)); thump(b.diag + 2.1);
whoosh(hy0, 0.3);
for (let i = 0; i < 6; i++) sine(sfx, hy0 + 0.3 + i * 0.16, 0.25, mtof(72 + i * 2), 0.07, { decay: 0.08 });
const ruled0 = hy0 + 0.42 * (b.act - hy0), win = hy0 + 0.62 * (b.act - hy0);
for (let i = 1; i < 6; i++) sine(sfx, ruled0 + (i - 1) * 0.22, 0.3, mtof(62 - i), 0.11, { decay: 0.1 });
chime(win + 0.2, 0.17);
whoosh(b.act, 0.3); noise(sfx, b.act + 1.4, 1.2, 0.18, { lo: 400, hi: 5000, sweep: "up" }); chime(b.act + 2.7, 0.14);
whoosh(cd0, 0.3);
{ const c0 = cd0 + 0.9, dur = Math.min(3, rb0 - c0 - 1.2); for (let i = 0; i < 3; i++) tick(c0 + i * dur / 3, 0.26); chime(c0 + dur + 0.05, 0.13); }
whoosh(rb0, 0.3); chime(rb0 + 1.2, 0.16);
whoosh(b.wrap, 0.3); noise(sfx, b.wrap + 1.5, 0.6, 0.3, { lo: 500, hi: 8000, sweep: "up" });
for (let i = 0; i < 3; i++) tick(b.wrap + 2.6 + i * 0.45, 0.14);
chime(b.wrap + 0.5, 0.13);
// undo
const U = TL.undo, u0 = S.undo[0];
sine(sfx, u0 + U.allowAt + 0.1, 0.4, mtof(76), 0.12, { decay: 0.15 });
buzz(u0 + U.worseAt + 0.1, 0.2);
noise(sfx, u0 + U.undoAt, 0.6, 0.35, { lo: 6000, hi: 300, sweep: "down" });
chime(u0 + U.measuredAt + 0.1, 0.1);
sine(sfx, u0 + U.overAt + 0.1, 0.8, mtof(69), 0.14, { decay: 0.4 });
// kill
const K = TL.kill, k0 = S.kill[0];
for (let i = 0; i < 2; i++) tick(k0 + K.pendingAt + i * 0.75, 0.22);
kick(sfx, k0 + K.killAt, 0.85); noise(sfx, k0 + K.killAt, 0.5, 0.45, { lo: 100, hi: 2000, sweep: "down", shape: "hit" }); buzz(k0 + K.killAt + 0.05, 0.16);
// ablation: a swell per column, ticks as the tiles turn
TL.abl.cols.forEach((c, i) => { noise(sfx, S.abl[0] + c - 0.2, 1.1, 0.16, { lo: 200, hi: 2500, sweep: "up" });
  for (let j = 0; j < (i === 0 ? 14 : 6); j++) tick(S.abl[0] + c + j * 0.07, i === 0 ? 0.09 : 0.05);
  sine(sfx, S.abl[0] + c + TL.abl.fixedLag + 0.6, 0.5, mtof(i === 0 ? 62 : 74 + i * 3), 0.1, { decay: 0.2 }); });
// proof: stats land, the chain links, the seal
const P0 = S.proof[0], PR = TL.proof;
for (let i = 0; i < 3; i++) { whoosh(P0 + PR.s1 + i * 0.35 + 0.15, 0.22); kick(sfx, P0 + PR.s1 + i * 0.35 + 0.2, 0.25); }
for (let i = 0; i < 6; i++) tick(P0 + PR.term + 0.55 + i * 0.22, 0.14);
chime(P0 + PR.term + 0.6 + 6 * 0.22, 0.14);
// dawn: a long swell as the sun comes up, a soft hit on the wordmark
noise(sfx, S.end[0] - 0.5, 3.5, 0.3, { lo: 80, hi: 5000, sweep: "up" });
thump(S.end[0] + 0.4); chime(S.end[0] + 2.0, 0.12);

// ---------------------------------------------------------------- reverb (Schroeder) on music, light on sfx; write WAVs
function reverb([l, r], wet) {
  const combs = [1557, 1617, 1491, 1422].map((d) => ({ d, buf: new Float32Array(d), i: 0 })), aps = [225, 556].map((d) => ({ d, buf: new Float32Array(d), i: 0 }));
  for (const ch of [l, r]) {
    combs.forEach((c) => c.buf.fill(0)); aps.forEach((a) => a.buf.fill(0));
    for (let k = 0; k < N; k++) {
      const x = ch[k]; let y = 0;
      for (const c of combs) { const o = c.buf[c.i]; c.buf[c.i] = x + o * 0.82; c.i = (c.i + 1) % c.d; y += o; }
      for (const a of aps) { const o = a.buf[a.i]; const v = y + o * 0.5; a.buf[a.i] = v; a.i = (a.i + 1) % a.d; y = o - v * 0.5; }
      ch[k] = x + y * wet * 0.25;
    }
  }
}
reverb(music, 0.9); reverb(sfx, 0.35);
function writeWav(path, [l, r], gain) {
  let peak = 0; for (let k = 0; k < N; k++) peak = Math.max(peak, Math.abs(l[k]), Math.abs(r[k]));
  const g = gain / Math.max(peak, 1e-6), buf = Buffer.alloc(44 + N * 4);
  buf.write("RIFF", 0); buf.writeUInt32LE(36 + N * 4, 4); buf.write("WAVEfmt ", 8); buf.writeUInt32LE(16, 16); buf.writeUInt16LE(1, 20);
  buf.writeUInt16LE(2, 22); buf.writeUInt32LE(SR, 24); buf.writeUInt32LE(SR * 4, 28); buf.writeUInt16LE(4, 32); buf.writeUInt16LE(16, 34);
  buf.write("data", 36); buf.writeUInt32LE(N * 4, 40);
  for (let k = 0; k < N; k++) {
    const fade = Math.min(1, (DUR - k / SR) / 2.5);
    buf.writeInt16LE(Math.round(Math.max(-1, Math.min(1, l[k] * g * fade)) * 32767), 44 + k * 4);
    buf.writeInt16LE(Math.round(Math.max(-1, Math.min(1, r[k] * g * fade)) * 32767), 46 + k * 4);
  }
  fs.writeFileSync(path, buf);
}
writeWav(`${VID}/music.wav`, music, 0.89); writeWav(`${VID}/sfx.wav`, sfx, 0.89);
console.log(`music.wav + sfx.wav: ${DUR.toFixed(1)} s`);
