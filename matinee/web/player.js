"use strict";
// Plays the film. "Watch edited" leaves the removed parts out while it plays and makes no copy: a second player waits, already
// loaded, where the next cut ends, and takes over at the join. Where that isn't possible, one player jumps, in silence.
let deck = [], live = 0, cross = null, beat = null, tone = null, held = -1, told = false;
const vid = () => deck[live];
const spare = () => deck[1 - live];
const filtering = () => !!(film && film.plan && !clipMode && !peek && (mark ? mark.edited : watch === "edited"));   // while a cut of one's own is made, the film is shown as it was until one asks for the other
const alone = () => deck.length < 2 || document.pictureInPictureElement || deck.includes(document.fullscreenElement || document.webkitFullscreenElement);   // only one player can be seen then
const UNSEEN = .01;   // behind the other player
const TWO = !!window.chrome || /^Mac/.test(navigator.platform);   // tried in Chromium's family and in the Mac's window; WebKitGTK lets the second player show old pictures for a moment
const EARLY = .09;   // the second player starts this many seconds before the join, because starting takes a moment

function screen_() {
  deck = (TWO ? [0, 1] : [0]).map(k => {
    const v = el("video", { src: media("proxy.mp4"), preload: k ? "auto" : "metadata", disablePictureInPicture: true });
    v.setAttribute("controlslist", "nofullscreen");   // the button below shows both players
    v.addEventListener("timeupdate", () => { if (v === vid()) { follow(); caption(); } });
    v.addEventListener("loadedmetadata", () => v === vid() && snap());
    v.addEventListener("seeking", () => { clearTimeout(v.dawn); v.via = [...(v.via || []), v.currentTime].slice(-30); temper(v); if (v !== vid()) return; drop(); if (filtering()) { hush(v, true); snap(); } });
    v.addEventListener("seeked", () => { v.clear = performance.now() + (window.chrome ? 0 : 160); if (v === vid()) { hold(v); tick(); clearTimeout(v.dawn); v.dawn = setTimeout(light, window.chrome ? 0 : 165); setTimeout(() => temper(v), window.chrome ? 50 : 210); if (v.paused) rest(v); } });   // WebKit still shows the old picture for a moment
    v.addEventListener("play", () => v === vid() && started());
    v.addEventListener("pause", () => {
      if (v !== vid() || cross && cross.frozen) return;
      drop();
      rest(v);
    });
    return v;
  });
  live = 0; cross = null; held = -1; told = false;
  front();
  const box = el("div", { class: "screen", id: "screen" }, deck, el("div", { id: "altered", role: "status" }), el("div", { id: "sign", "aria-hidden": "true" }), el("div", { raw: true, class: "captions", id: "captions", "aria-hidden": "true" }));
  if (document.fullscreenEnabled || document.webkitFullscreenEnabled) box.append(el("button", { id: "full", "aria-label": "Full screen", title: "Full screen", onclick: () => full(box) }, "⛶"));
  return box;
}
// The film's own subtitles, without the removed words
let cues = [];
async function loadCues() { cues = film && film.subtitles && about.app.captions ? await api("captions?id=" + film.id) : []; caption(); }
function caption() {
  const box = $("#captions"), v = vid(); if (!box || !v) return;
  const t = v.currentTime, c = filtering() && !v.dark && cues.find(c => c[0] <= t && t < c[1]), text = c ? c[2] : "";
  if (box.textContent !== text) box.textContent = text;
}
function full(box) {
  if (document.fullscreenElement || document.webkitFullscreenElement) (document.exitFullscreen || document.webkitExitFullscreen).call(document);
  else (box.requestFullscreen || box.webkitRequestFullscreen).call(box);
}
function stopPlayer() {
  clearInterval(beat); beat = null; cross = null;
  for (const v of deck) { v.pause(); v.removeAttribute("src"); v.load(); }
  deck = []; if (tone) tone.suspend().catch(() => {});
}
function front() {   // only the player in front has controls and can be reached
  deck.forEach((v, k) => { const on = k === live; v.controls = on; v.id = on ? "vid" : ""; v.style.opacity = on ? 1 : UNSEEN; v.style.zIndex = on ? 1 : 0; v.style.pointerEvents = on ? "" : "none"; v.tabIndex = on ? 0 : -1; v.setAttribute("aria-label", on ? "The film" : ""); v.setAttribute("aria-hidden", String(!on)); });
}

// --- sound: short fades instead of switching, apart from the person's own volume and mute ---
addEventListener("pointerdown", wake, true); addEventListener("keydown", wake, true);
function wake() {
  const C = window.AudioContext || window.webkitAudioContext;
  if (!C || !window.chrome) return;   // elsewhere a film can fall silent when its sound is led through here
  if (!tone) { tone = new C({ latencyHint: "interactive" }); tone.onstatechange = () => { if (tone.state !== "running" && vid() && !vid().paused) tone.resume().catch(() => {}); }; }
  if (tone.state !== "running" && deck.length) tone.resume().catch(() => {});
}
function lead(v) {
  if (v.gain || !tone || tone.state !== "running") return;
  const g = tone.createGain(); tone.createMediaElementSource(v).connect(g); g.connect(tone.destination); v.gain = g;
  if (v.hushed) { g.gain.value = 0; v.muted = v.wasMuted; }
}
function hush(v, on) {
  on = on || !v.gain && performance.now() < v.hold;
  if (on === !!v.hushed && !(on && v.slow)) return;
  v.slow = false;
  if (v.gain) { const p = v.gain.gain, now = tone.currentTime, is = p.value; p.cancelScheduledValues(now); p.setValueAtTime(is, now); p.setTargetAtTime(on ? 0 : v.level ?? 1, now, .004); }
  else if (on !== !!v.hushed) { if (on) v.wasMuted = v.muted; v.muted = on || v.wasMuted; }
  v.hushed = on;
}
function melt(v, on, long) {   // the same over the length of a blend
  if (!v.gain) return hush(v, on);
  if (on === !!v.hushed) return;
  v.slow = true;
  const p = v.gain.gain, now = tone.currentTime; p.cancelScheduledValues(now); p.setValueAtTime(p.value, now); p.linearRampToValueAtTime(on ? 0 : v.level ?? 1, now + long); v.hushed = on;
}
// Without those fades, muting takes effect late, and a little old sound may still be on its way out
const late = v => v.gain ? 0 : .1;
const hold = v => { v.hold = performance.now() + 1000 * late(v); };
const rest = v => { if (!v.gain) setTimeout(() => { if (v === vid() && v.paused && !v.seeking && !cross) { v.hold = 0; hush(v, false); } }, 300); };   // the button must not show a mute the person didn't choose
const silent = (t, v) => film.plan.veils.some(x => x.sound === "off" && t > x.a / film.fps - .1 - late(v) * v.playbackRate && t < x.b / film.fps + .06) || film.plan.lifts.some(l => t > l.a - .1 - late(v) * v.playbackRate && t < l.b + .06);

// A hidden window is given too little time to skip and silence at the right moment
document.addEventListener("visibilitychange", () => { if (document.hidden && vid() && filtering()) { drop(); vid().pause(); } });

// --- the cuts ---
function cutsNow() {   // with the one that is being made, where it would lie
  const l = film.plan.cuts; if (!mark || mark.way !== "cut") return l;
  const m = { ids: [mark.id], a: mark.a, b: mark.b, fade: .2, blend: 0 }, out = [];
  for (const c of l) if (c.ids.every(i => i === mark.id)) continue; else if (c.a <= m.b && c.b >= m.a) { m.a = Math.min(m.a, c.a); m.b = Math.max(m.b, c.b); } else out.push(c);
  return [...out, m].sort((x, y) => x.a - y.a);
}
const into = c => (c.b + .25) / film.fps;                       // the first picture after the cut
const last = c => c.b / film.fps >= film.plan.total - .1;       // nothing follows it
const within = t => cutsNow().find(c => t >= (c.a - .1) / film.fps && t < (c.b - .02) / film.fps);
function snap() {   // never stands on a removed picture, playing or not
  const v = vid(); if (v) temper(v); if (!v || !filtering() || v.readyState < 1) return;
  if (cross && !cutsNow().some(c => c.a === cross.a && c.b === cross.b)) drop();   // the list changed: the other player may show what goes now
  if (stale(v) && were(v).some(within)) { v.dark = true; v.style.opacity = 0; }   // the list changed while it jumps, and the picture still there goes now
  const c = within(v.currentTime); if (!c) { light(); return; }
  v.dark = true; v.style.opacity = 0;   // back once the jump is done
  if (!last(c)) v.currentTime = into(c);
  else if (c.a > 0) { v.pause(); v.currentTime = Math.max(0, (c.a - 1.5) / film.fps); }
  else { v.pause(); hush(v, true); }
}
const stale = v => v.seeking || performance.now() < (v.clear || 0);   // the picture of an older place may still be there
const were = v => [v.shown || 0, ...(v.via || [])];   // those places: after several jumps in a row it can be any of them
function light() {
  const v = vid(); if (v) temper(v); if (!v || stale(v) || filtering() && within(v.currentTime)) return;
  v.dark = false; shine(v, v.currentTime);
}
const shine = (v, t) => { v.style.opacity = v.dark ? 0 : filtering() ? glow(t) : 1; };
function started() {
  const v = vid(); flashAsk(v); if (v.paused) return;
  wake(); lead(v); if (spare()) lead(spare());
  if (tone && tone.state !== "running") tone.resume().catch(() => {});
  if (filtering()) {
    const c = cutsNow().at(-1);
    if (c && last(c) && c.a > 0 && v.currentTime > (c.a - 2.5) / film.fps) { v.currentTime = 0; told = false; }   // at the end: from the top, as any player does
    if (!told || v.currentTime < 1) notice();
  }
  if (!beat) beat = setInterval(tick, 10);
  requestAnimationFrame(eye); tick();
}
function eye() { if (beat) { tick(); requestAnimationFrame(eye); } }
function notice() {   // 15 U.S.C. 1114(3)(B): at the beginning of each performance
  if (!["cuts", "lifts", "softs", "veils", "covers", "evened"].some(k => film.plan[k].length)) return;
  told = true; const n = $("#altered"); if (!n) return;
  n.textContent = "This film is altered from what its director or copyright holder intended."; n.className = "on";
  clearTimeout(notice.off); notice.off = setTimeout(() => { n.className = ""; }, 7000);
}
function drop() {   // gives up a change of players that is under way
  if (!cross) return;
  const stood = cross.frozen; cross = null; held = -1; const s = spare(); s.pause(); if (stood) vid().play().catch(() => {});   // it stood still only for the change
  s.style.opacity = UNSEEN; s.style.zIndex = 0; hush(s, true); shine(vid(), vid().currentTime);
}
function jump(v, c) {
  drop(); hush(v, true);
  if (!window.chrome) { v.dark = true; v.style.opacity = 0; }   // WebKitGTK can show what comes after the cut while it jumps
  v.currentTime = into(c);
}
function swap() {
  const from = vid(), to = spare(), focus = document.activeElement === from;
  cross = null; held = -1; live = 1 - live; from.pause(); hush(from, true); to.dark = from.dark = false; front(); temper(to); if (to.hushed) hold(to); hush(to, silent(to.currentTime, to));
  to.style.opacity = glow(to.currentTime); if (focus) to.focus();
}
function glow(t) {   // where the finished film fades to or from black, so does this
  let m = 1, f = film.fps;
  for (const c of cutsNow()) {
    if (c.dim_out && t * f < c.a) m = Math.min(m, Math.max(0, (c.a - t * f - 1) / c.dim_out));
    if (c.dim_in && t * f >= c.b) m = Math.min(m, (t * f - c.b + 1) / (c.dim_in + 1));
  }
  return m;
}
function tick() {
  const v = vid(), s = spare();
  if (!v) return;
  temper(v); if (s) temper(s);
  if (v.paused && !cross) { clearInterval(beat); beat = null; return; }
  if (!filtering()) { drop(); hush(v, false); v.style.opacity = 1; return; }
  lead(v); if (v.seeking) return;
  const t = v.currentTime, f = film.fps, rate = v.playbackRate, c = cutsNow().find(c => t < (c.b - .02) / f);
  if (cross && (!c || c.b !== cross.b || c.a !== cross.a)) drop();   // the list changed
  if (!c) { hush(v, silent(t, v)); shine(v, t); return; }
  const a = c.a / f, edge = a - 1.3 / f - .012 * rate, mix = (c.blend || 0) / f, go = a - mix;
  if (last(c)) { if (t >= edge) { v.pause(); hush(v, true); } else { hush(v, silent(t, v)); shine(v, t); } return; }
  if (t >= a + 1 / f) return jump(v, c);
  if (alone() || !s.duration) { drop(); hush(v, t >= edge - (.02 + late(v)) * rate || silent(t, v)); shine(v, t); return t >= edge ? jump(v, c) : undefined; }
  if (held !== c.b && !cross && go - t < 30) { held = c.b; hush(s, true); s.pause(); s.currentTime = into(c); }
  if (!cross && held === c.b && t >= go - EARLY * rate && !s.seeking && s.readyState > 2 && performance.now() >= (s.clear || 0)) {
    lead(s); s.volume = v.volume; s.playbackRate = rate; if (s.gain) s.muted = v.muted; else { s.wasMuted = v.hushed && !v.gain ? v.wasMuted : v.muted; s.muted = true; }
    cross = { a: c.a, b: c.b, at: s.currentTime, since: performance.now(), frozen: false };
    s.play().catch(() => { if (cross) jump(vid(), c); });
  }
  if (!cross) { hush(v, t >= edge - (.02 + late(v)) * rate || silent(t, v)); shine(v, t); return t >= edge ? jump(v, c) : undefined; }
  const runs = s.currentTime > cross.at + .004;
  if (s.playbackRate !== rate) s.playbackRate = rate;   // changed meanwhile
  if (s.volume !== v.volume) s.volume = v.volume;
  if (runs && within(s.currentTime)) {   // this player was so slow that the other one has come to the next cut already
    const over = cross.frozen || t >= edge; drop();
    if (over) { jump(v, c); v.play().catch(() => {}); }
    return;
  }
  if (t >= edge || cross.frozen) {   // frozen stays so, also when the speed is changed meanwhile
    if (runs) return swap();
    if (!cross.frozen || !v.paused) { cross.frozen = true; v.pause(); hush(v, true); }   // also when Play is pressed meanwhile
    if (performance.now() - cross.since > 700) { jump(v, c); v.play().catch(() => {}); }
  } else if (mix && runs && t >= go) {   // a blend, as in the finished film
    const m = Math.min(1, (t - go) / mix); s.style.zIndex = 2; s.style.opacity = m;
    if (silent(t, v)) hush(v, true); else melt(v, true, mix / rate);
    if (silent(s.currentTime, s)) hush(s, true); else melt(s, false, mix / rate);
  } else { hush(v, t >= edge - (.02 + late(v)) * rate || silent(t, v)); shine(v, t); }
}
