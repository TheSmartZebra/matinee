// Plays films in "Watch edited" on make-believe players. Fails if a picture or sound that should be gone is ever seen or heard, if one
// that should be calmer is seen as it is, or if the film stands still, stays dark or stays silent for no reason.
//   node tests/player_sessions.js <chrome|gain|mac|gtk> <first session> <how many>   random films, seeks, pauses, speeds and changed lists
//   node tests/player_sessions.js <chrome|gain|mac|gtk> cases                        the known traps, each with many timings
// "gain" is Chromium once its sound runs through gain nodes, "chrome" before that.
"use strict";
const fs = require("fs"), vm = require("vm"), path = require("path");
const web = path.join(__dirname, "../matinee/web"), src = ["picture.js", "player.js"].map(f => fs.readFileSync(path.join(web, f), "utf8").replace('"use strict";', "")).join("\n");
const [mode, from, many] = [process.argv[2], +process.argv[3], +process.argv[4]], CHROME = mode === "chrome" || mode === "gain", F = 24, N = F * 60;
let now_ = "";   // the case that runs
const bad = {}, first = {}, note = (what, where) => { if (now_) what += ": " + now_; bad[what] = (bad[what] || 0) + 1; first[what] ??= where; };

function session(seed, direct) {
  let r = seed * 7919 + 1; const rnd = () => (r = (r * 48271) % 2147483647) / 2147483647, ri = (a, b) => a + Math.floor(rnd() * (b - a + 1));
  const stale = CHROME ? 0 : 150;   // how long WebKit still shows the old picture after a jump
  let now = 1000, queue = [];
  const later = (ms, f) => { const o = { t: now + ms, f }; queue.push(o); return o; };
  const slow = direct ? 0 : rnd() < .2, players = [];
  class Level {   // a gain: calling off a ramp that runs falls back to where it began, and .value is a little behind
    constructor() { this.x = 1; this.seen = 1; this.g = null; }
    now() { const g = this.g, t = now / 1000; return !g ? this.x : g.k ? g.v + (g.s - g.v) * Math.exp(-Math.max(0, t - g.t) / g.k) : t >= g.e ? g.v : g.s + (g.v - g.s) * (t - g.t) / (g.e - g.t); }
    get value() { return this.seen; } set value(v) { this.x = this.seen = v; this.g = null; }
    cancelScheduledValues() { const g = this.g; if (g && g.e) { this.x = now / 1000 >= g.e ? g.v : g.s; this.g = null; } }
    setValueAtTime(v) { this.x = v; this.g = null; }
    setTargetAtTime(v, t, k) { this.g = { s: this.now(), v, t, k }; }
    linearRampToValueAtTime(v, e) { this.g = { s: this.now(), v, t: now / 1000, e }; }
  }
  class Sound {
    constructor() { this.state = "suspended"; this.destination = {}; }
    get currentTime() { return now / 1000; }
    resume() { later(ri(5, 300), () => { this.state = "running"; if (this.onstatechange) this.onstatechange(); }); return Promise.resolve(); }
    suspend() { return Promise.resolve(); }
    createGain() { return { gain: new Level, connect() {} }; }
    createMediaElementSource(v) { if (v.led) throw new Error("led twice"); v.led = true; return { connect() {} }; }
  }
  class Video {
    constructor() {
      Object.assign(this, { l: {}, t: 0, paused: true, seeking: false, readyState: 0, duration: NaN, playbackRate: 1, volume: 1, off: false, heard: true, style: { opacity: "1", zIndex: 0 }, videoWidth: 16, videoHeight: 9, clientWidth: 160, clientHeight: 90, seen: 0, run: 0, until: 0, jumps: 0, parentNode: { append() {} } });
      later(ri(20, 200), () => { this.readyState = 4; this.duration = N / F; this.fire("loadedmetadata"); });
    }
    get muted() { return this.off; }
    set muted(x) { this.off = x; if (CHROME) this.heard = !x; else later(ri(20, 80), () => { this.heard = !x; }); }
    addEventListener(k, f) { (this.l[k] ??= []).push(f); }
    fire(k) { for (const f of this.l[k] || []) f({}); }
    setAttribute() {} removeAttribute() {} load() {}
    get currentTime() { return this.t; }
    set currentTime(t) {
      this.t = Math.min(N / F, Math.max(0, t)); this.seeking = true; const id = ++this.jumps;
      later(ri(0, 3), () => this.fire("seeking"));
      later(this.reach ?? ri(15, 200), () => { if (id !== this.jumps) return; this.seeking = false; this.until = now + stale; const at = this.t; if (stale) later(stale, () => { this.seen = at; }); this.fire("seeked"); });   // WebKit shows it even when the next jump has begun
    }
    play() { if (this.paused) { this.paused = false; this.run = now + (this.lag ?? ri(10, slow ? 900 : 120)); later(1, () => this.fire("play")); } return Promise.resolve(); }
    pause() { if (!this.paused) { this.paused = true; later(ri(0, 4), () => this.fire("pause")); } }
    step(ms) {
      if (!this.paused && !this.seeking && now >= this.run && now >= (this.stalled || 0)) { this.t += ms / 1000 * this.playbackRate; if (this.t >= N / F) { this.t = N / F; this.pause(); } }
      if (!this.seeking && now >= this.until) this.seen = this.t;
    }
  }
  const ids = {}, el = (tag, props) => {
    if (tag === "video") { const v = new Video; if (!props.muted) players.push(v); return v; }
    const e = { style: {}, append() {}, remove() {}, setAttribute() {}, textContent: "", className: "" }; if (props && props.id) ids[props.id] = e; return e;
  };
  function plan() {
    const cuts = [], lifts = [], veils = []; let x = ri(0, 2) ? ri(30, 200) : 0, near = false;
    while (x < N) {
      const b = Math.min(N, x + ri(20, 160)), c = { id: "c" + x, a: x, b: N - b < 39 ? N : b, blend: 0, dim_out: 0, dim_in: 0 };
      if (x && c.b < N && !near) { const k = ri(0, 4); if (k === 0) c.blend = ri(4, 16); if (k === 1) c.dim_out = 12; if (k === 2) c.dim_in = 8; }
      cuts.push(c); near = rnd() < .35 && !c.blend && !c.dim_in; x = c.b + (near ? ri(8, 24) : ri(39, 260));
    }
    for (let i = 0; i < 8; i++) { const a = rnd() * 58; lifts.push({ a, b: a + .4 }); }
    for (let i = 0; i < 3; i++) { const a = ri(0, N - 60); veils.push({ way: "blur", a, b: a + ri(20, 60), rise: 8, fall: 8, levels: [], sound: "" }); }
    const e = ri(0, N - 60); return { cuts, lifts, veils, softs: [], covers: [], evened: [{ a: e, b: e + 30, ids: [] }], total: N / F, keep: 1 };
  }
  const page = {
    Math, performance: { now: () => now }, setTimeout: (f, ms) => later(ms || 0, f), clearTimeout: o => { if (o) o.f = () => {}; },
    setInterval: (f, ms) => { const o = { on: true }, again = () => { if (o.on) { f(); later(ms, again); } }; later(ms, again); return o; }, clearInterval: o => { if (o) o.on = false; },
    requestAnimationFrame: f => later(16, f), navigator: { platform: mode === "mac" ? "MacIntel" : "Linux x86_64" }, CSS: { supports: () => false }, addEventListener() {},
    document: { addEventListener(k, f) { if (k === "visibilitychange") page.looked = f; }, activeElement: null, hidden: false }, $: s => ids[s.slice(1)] || null, el, media: () => "", still: () => "", T: { ways: {} }, tr: x => x, clock: x => x,
    film: { fps: F, plan: direct ? direct.plan(rnd, ri) : plan(), settings: {} }, clipMode: null, peek: null, mark: null, watch: "edited", about: { app: {} }, follow() {}, flashAsk() {},
    shade: t => page.film.plan.evened.some(c => t > c.a / F - .5 && t < c.b / F + .5) ? "darker " : "",
  };
  page.window = page; if (CHROME) page.chrome = {};
  if (mode === "gain") page.AudioContext = Sound;
  vm.createContext(page); vm.runInContext(src + "\nthis.player = { screen_, vid, spare, snap, glow, get cross() { return cross; } };", page);
  const front = page.player.vid, did = []; page.player.screen_();
  let changed = 0, want = false, speed = 1, last = { t: -1, v: null, moved: 0, lit: 0, loud: 0, live: front(), swapped: -999, blended: false };
  function step() {
    now += 2; queue.sort((a, b) => a.t - b.t); while (queue.length && queue[0].t <= now) queue.shift().f();
    for (const v of players) v.step(2);
    const p = page.film.plan, cut = t => p.cuts.some(c => t * F >= c.a + .5 && t * F < c.b - .5), where = v => `session ${seed}, ${now} ms, picture ${(v.seen * F).toFixed(1)}, after ${did.slice(-4).join(" ")}`;
    for (const v of players) {
      const on = players.every(w => w === v || +w.style.opacity < 1 || (w.style.zIndex || 0) < (v.style.zIndex || 0)), i = v.seen * F;
      if (v.readyState > 1 && +v.style.opacity > .05 && on) {
        if (cut(v.seen)) note("removed picture seen", where(v));
        if (p.veils.some(x => i >= x.a + 1 && i < x.b - 1) && !/blur\(/.test(v.look || "")) note("picture not blurred", where(v));
        if (p.evened.some(x => i >= x.a && i < x.b) && !/darker/.test(v.look || "")) note("flashing not darkened", where(v));
      }
      const g = v.gain ? v.gain.gain.now() : 1, was = v.was || 0; v.was = g; if (v.gain) v.gain.gain.seen = g;
      if (v.hushed && v.gain && g > was + .02 && was < .98) note("silenced sound gets louder", where(v));
      if (now > changed + 150 && !v.paused && !v.seeking && now > v.run && v.heard && !v.muted && g > .1) {   // a changed list needs a moment to be silent
        if (p.lifts.some(l => v.t > l.a && v.t < l.b)) note("removed word heard", where(v));
        if (cut(v.t)) note("removed sound heard", where(v));
      }
    }
    const v = front(), x = page.player.cross, end = p.cuts.at(-1), stop = end && end.b >= N - 2 ? end.a / F - 1.7 : N / F - .1;
    if (v !== last.live) {
      if (Math.abs(v.seen - v.t) > .3) note("old picture after the change of players", where(v));
      if (v.playbackRate !== speed) note("speed lost", where(v));
      last.live = v; last.swapped = now;
    }
    if (x) { if (last.of !== x.b) { last.of = x.b; last.blended = false; } if (p.cuts.some(c => c.b === x.b && c.blend) && !page.player.spare().muted) last.blended = true; } else if (now > last.swapped + 100) last.blended = false;
    if (last.blended && !v.gain && !v.seeking && now > v.until + 300 && now > last.swapped + 4 && now < last.swapped + 90 && v.muted && !p.lifts.some(l => Math.abs(l.a - v.t) < 1) && !p.cuts.some(c => Math.abs(c.a / F - v.t) < .3)) note("silent again after a blend", where(v));
    if (!v.seeking && now > v.until + 60 && !x && +v.style.opacity > page.player.glow(v.t) + .2) note("stands brighter than its fade", where(v));
    if (page.document.hidden && !v.paused && now > last.hid + 20) note("plays while hidden", where(v));
    if (v.paused && v.t >= stop || end && end.a === 0 && end.b >= N) want = false;
    if (!want || v.t !== last.t || v !== last.v) { last.t = v.t; last.v = v; last.moved = now; }
    if (!want || +v.style.opacity > .05) last.lit = now;
    if (!want || !v.muted && (!v.gain || v.was > .1)) last.loud = now;
    for (const [k, ms, what] of [["moved", 3000, "stands still"], ["lit", 3000, "stays dark"], ["loud", 4000, "stays silent"]]) if (now > last[k] + ms) { note(what, where(v)); last[k] = now; }
  }
  const play = () => { front().play(); want = true; }, change = p => { page.film.plan = p; changed = now; page.player.snap(); };
  while (now < 1400) step();
  if (direct) {
    const until = (f, ms = 9000) => { const end = now + ms; while (!f() && now < end) step(); return f(); };
    direct.run({ page, front, play, change, until, rnd, ri, did, wait: ms => { const end = now + ms; while (now < end) step(); }, spare: () => page.player.spare() || {}, cross: () => page.player.cross,
      go: t => { front().currentTime = t; until(() => !front().seeking); }, rate: x => { front().playbackRate = speed = x; }, stall: ms => { front().stalled = now + ms; }, hide: x => { page.document.hidden = x; last.hid = now; if (x) want = false; page.looked(); } });
    return;
  }
  play();
  for (let next = now + ri(500, 4000), end = now + 45000; now < end;) {
    step(); if (now < next) continue;
    next = now + (rnd() < .3 ? ri(10, 400) : ri(100, 5000)); const v = front(), act = ri(0, 6); did.push(["seek", "seek-near-cut", "pause", "speed", "volume", "change", "play"][act] + "@" + (v.t * F).toFixed(0));
    if (act === 0) v.currentTime = rnd() * 60;
    else if (act === 1) { const c = page.film.plan.cuts[ri(0, page.film.plan.cuts.length - 1)]; if (c) v.currentTime = Math.max(0, c.a / F - rnd() * .6); }
    else if (act === 2) { v.pause(); want = false; later(ri(5, 800), play); }
    else if (act === 3) v.playbackRate = speed = [.5, 1, 1.5, 2][ri(0, 3)];
    else if (act === 4) v.volume = rnd();
    else if (act === 5) change(plan());
    else play();
  }
}

const list = (cuts, more) => ({ cuts: cuts.map(([a, b, x]) => ({ id: "c" + a, a, b, blend: 0, dim_out: 0, dim_in: 0, ...x })), lifts: [], veils: [], softs: [], covers: [], evened: [], total: N / F, keep: 1, ...more });
const blur = (a, b) => ({ way: "blur", a, b, rise: 8, fall: 8, levels: [], sound: "" });
const CASES = {
  "the speed falls while the film waits for a slow player": { plan: () => list([[120, 300]]), run(o) { o.rate(2); o.spare().lag = 500; o.play(); if (o.until(() => o.cross() && o.cross().frozen)) { o.wait(o.ri(2, 200)); o.rate(.5); } o.wait(4500); } },
  "a jump while the film waits for a slow player": { plan: () => list([[120, 300]]), run(o) { o.spare().lag = 600; o.play(); if (o.until(() => o.cross() && o.cross().frozen)) { o.wait(o.ri(2, 300)); o.front().currentTime = 20; } o.wait(4000); } },
  "a changed list while the film waits for a slow player": { plan: () => list([[120, 300]]), run(o) { o.spare().lag = 600; o.play(); if (o.until(() => o.cross() && o.cross().frozen)) { o.wait(o.ri(2, 300)); o.change(list([[500, 600]])); } o.wait(4000); } },
  "a hidden window while the film waits for a slow player": { plan: () => list([[120, 300]]), run(o) { o.spare().lag = 300; o.play(); if (o.until(() => o.cross() && o.cross().frozen)) { o.wait(o.ri(2, 200)); o.hide(true); } o.wait(1500); } },
  "a pause in a fade, just before the change": { plan: () => list([[120, 300, { dim_out: 12 }]]), run(o) { o.spare().lag = 300; o.play(); if (o.until(() => o.cross())) { o.wait(o.ri(2, 24)); o.front().pause(); } o.wait(400); } },
  "a blend": { plan: () => list([[120, 300, { blend: 14 }], [420, 500, { blend: 6 }]]), run(o) { o.spare().lag = o.ri(10, 120); o.play(); o.wait(9000); } },
  "a word that goes in or just after a blend": { plan: (r, ri) => { const a = 120 / F - r() * .5, b = 300 / F + r() * .9; return list([[120, 300, { blend: 16 }]], { lifts: [{ a, b: a + .3 }, { a: b, b: b + .3 }] }); }, run(o) { o.spare().lag = 20; o.play(); o.wait(8000); } },
  "the speed changes in a blend": { plan: () => list([[120, 300, { blend: 16 }]]), run(o) { o.spare().lag = 20; o.rate(2); o.play(); if (o.until(() => o.cross())) { o.wait(o.ri(2, 80)); o.rate(.5); } o.wait(3000); } },
  "the front player stalls in a blend until the other has reached the next cut": { plan: () => list([[120, 300, { blend: 16 }], [340, 400]]), run(o) { o.spare().lag = 20; o.play(); if (o.until(() => o.cross())) { o.wait(o.ri(100, 600)); o.stall(2500); } o.wait(7000); } },
  "a cut right after a jump": { plan: () => list([[200, 300], [700, 800]]), run(o) { o.play(); o.go(20.0); o.wait(900); o.spare().reach = o.ri(15, 60); o.front().reach = 20; o.go(200 / F - o.ri(18, 40) / 100); o.wait(2500); } },
  "a changed list while it jumps": { plan: () => list([[700, 800]], { evened: [] }), run(o) { o.play(); o.go(4 + o.rnd()); o.wait(500); o.front().reach = 150; o.front().currentTime = 20; o.wait(o.ri(4, 280)); o.change([list([[60, 200]]), list([], { veils: [blur(60, 200)] }), list([], { evened: [{ a: 60, b: 200, ids: [] }] })][o.ri(0, 2)]); o.wait(900); } },
  "a changed list right after it left a removed place": { plan: () => list([[700, 800]]), run(o) { o.play(); o.go(4); o.wait(400); o.change(list([[60, 200]])); o.until(() => !o.front().seeking); o.wait(o.ri(0, 150)); o.change(list([[60, 220]])); o.wait(900); } },
  "a changed list after two jumps": { plan: () => list([[700, 800]]), run(o) { o.play(); o.go(20); o.wait(400); o.front().reach = 30; o.go(4 + o.rnd()); o.wait(o.ri(2, 150)); o.front().reach = 120; o.front().currentTime = 12; o.wait(o.ri(4, 130)); o.change([list([[60, 200]]), list([], { veils: [blur(60, 200)] }), list([], { evened: [{ a: 60, b: 200, ids: [] }] })][o.ri(0, 2)]); o.wait(900); } },
  "two jumps out of a changed list": { plan: () => list([[700, 800]]), run(o) { o.play(); o.go(4); o.wait(400); o.change(list([[60, 200]])); o.until(() => !o.front().seeking); o.wait(o.ri(1, 158)); o.front().reach = o.ri(100, 200); o.front().currentTime = 20; o.wait(900); } },
};
if (process.argv[3] === "cases") Object.entries(CASES).forEach(([name, c], i) => { for (let k = 0; k < 40; k++) { now_ = name; session(1000 * (i + 1) + k, c); } });
else for (let s = from; s < from + many; s++) session(s);
for (const k in bad) console.log(`${mode}: ${k} (${bad[k]} times), first in ${first[k]}`);
process.exit(Object.keys(bad).length ? 1 : 0);
