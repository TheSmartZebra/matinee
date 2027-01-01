// Plays random films in "Watch edited" on make-believe players: random seeks, pauses, speeds, slow second players and changed
// plans. Fails if a picture or sound that should be gone is ever seen or heard, or one that should be calmer is seen as it is.
//   node tests/player_sessions.js <chrome|mac|gtk> <first session> <how many>
"use strict";
const fs = require("fs"), vm = require("vm"), path = require("path");
const web = path.join(__dirname, "../matinee/web"), src = ["picture.js", "player.js"].map(f => fs.readFileSync(path.join(web, f), "utf8").replace('"use strict";', "")).join("\n");
const [mode, from, many] = [process.argv[2], +process.argv[3], +process.argv[4]], F = 24, N = F * 60;
const bad = {}, first = {}, note = (what, where) => { bad[what] = (bad[what] || 0) + 1; first[what] ??= where; };

function session(seed) {
  let r = seed * 7919 + 1; const rnd = () => (r = (r * 48271) % 2147483647) / 2147483647, ri = (a, b) => a + Math.floor(rnd() * (b - a + 1));
  const stale = mode === "chrome" ? 0 : 150;   // how long WebKit still shows the old picture after a jump
  let now = 1000, queue = [];
  const later = (ms, f) => { const o = { t: now + ms, f }; queue.push(o); return o; };
  const slow = rnd() < .2, players = [];
  class Video {
    constructor() {
      Object.assign(this, { l: {}, t: 0, paused: true, seeking: false, readyState: 0, duration: NaN, playbackRate: 1, volume: 1, off: false, heard: true, style: { opacity: "1", zIndex: 0 }, videoWidth: 16, videoHeight: 9, clientWidth: 160, clientHeight: 90, seen: 0, run: 0, until: 0, jumps: 0, parentNode: { append() {} } });
      later(ri(20, 200), () => { this.readyState = 4; this.duration = N / F; this.fire("loadedmetadata"); });
    }
    get muted() { return this.off; }
    set muted(x) { this.off = x; if (mode === "chrome") this.heard = !x; else later(ri(20, 80), () => { this.heard = !x; }); }
    addEventListener(k, f) { (this.l[k] ??= []).push(f); }
    fire(k) { for (const f of this.l[k] || []) f({}); }
    setAttribute() {} removeAttribute() {} load() {}
    get currentTime() { return this.t; }
    set currentTime(t) {
      this.t = Math.min(N / F, Math.max(0, t)); this.seeking = true; const id = ++this.jumps;
      later(ri(0, 3), () => this.fire("seeking"));
      later(ri(15, 200), () => { if (id !== this.jumps) return; this.seeking = false; this.until = now + stale; this.fire("seeked"); });
    }
    play() { if (this.paused) { this.paused = false; this.run = now + ri(10, slow ? 900 : 120); later(1, () => this.fire("play")); } return Promise.resolve(); }
    pause() { if (!this.paused) { this.paused = true; later(ri(0, 4), () => this.fire("pause")); } }
    step(ms) {
      if (!this.paused && !this.seeking && now >= this.run) { this.t += ms / 1000 * this.playbackRate; if (this.t >= N / F) { this.t = N / F; this.pause(); } }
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
    document: { addEventListener() {}, activeElement: null, hidden: false }, $: s => ids[s.slice(1)] || null, el, media: () => "", still: () => "", T: { ways: {} }, tr: x => x, clock: x => x,
    film: { fps: F, plan: plan(), settings: {} }, clipMode: null, watch: "edited", about: { app: {} }, follow() {}, flashAsk() {},
    shade: t => page.film.plan.evened.some(c => t > c.a / F - .5 && t < c.b / F + .5) ? "darker " : "",
  };
  page.window = page; if (mode === "chrome") page.chrome = {};
  vm.createContext(page); vm.runInContext(src + "\nthis.player = { screen_, vid, snap };", page);
  const front = page.player.vid, did = []; page.player.screen_(); let changed = 0;
  function step() {
    now += 2; queue.sort((a, b) => a.t - b.t); while (queue.length && queue[0].t <= now) queue.shift().f();
    for (const v of players) v.step(2);
    if (now < changed + 150) return;   // the person has just seen this very picture, before they changed what goes
    const p = page.film.plan, cut = t => p.cuts.some(c => t * F >= c.a + .5 && t * F < c.b - .5), where = v => `session ${seed}, ${now} ms, picture ${(v.seen * F).toFixed(1)}, after ${did.slice(-4).join(" ")}`;
    for (const v of players) {
      const on = players.every(w => w === v || +w.style.opacity < 1 || (w.style.zIndex || 0) < (v.style.zIndex || 0)), i = v.seen * F;
      if (v.readyState > 1 && +v.style.opacity > .05 && on) {
        if (cut(v.seen)) note("removed picture seen", where(v));
        if (p.veils.some(x => i >= x.a + 1 && i < x.b - 1) && !/blur\(/.test(v.look || "")) note("picture not blurred", where(v));
        if (p.evened.some(x => i >= x.a && i < x.b) && !/darker/.test(v.look || "")) note("flashing not darkened", where(v));
      }
      if (!v.paused && !v.seeking && now > v.run && v.heard && !v.muted) {
        if (p.lifts.some(l => v.t > l.a && v.t < l.b)) note("removed word heard", where(v));
        if (cut(v.t)) note("removed sound heard", where(v));
      }
    }
  }
  while (now < 1400) step();
  front().play();
  for (let next = now + ri(500, 4000), end = now + 45000; now < end;) {
    step(); if (now < next) continue;
    next = now + ri(100, 5000); const v = front(), act = ri(0, 6); did.push(["seek", "seek-near-cut", "pause", "speed", "volume", "change", "play"][act] + "@" + (v.t * F).toFixed(0));
    if (act === 0) v.currentTime = rnd() * 60;
    else if (act === 1) { const c = page.film.plan.cuts[ri(0, page.film.plan.cuts.length - 1)]; if (c) v.currentTime = Math.max(0, c.a / F - rnd() * .6); }
    else if (act === 2) { v.pause(); later(ri(5, 800), () => front().play()); }
    else if (act === 3) v.playbackRate = [.5, 1, 1.5, 2][ri(0, 3)];
    else if (act === 4) v.volume = rnd();
    else if (act === 5) { page.film.plan = plan(); changed = now; page.player.snap(); }
    else v.play();
  }
}
for (let s = from; s < from + many; s++) session(s);
for (const k in bad) console.log(`${mode}: ${k} (${bad[k]} times), first in ${first[k]}`);
process.exit(Object.keys(bad).length ? 1 : 0);
