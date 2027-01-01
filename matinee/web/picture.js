"use strict";
// Scenes that stay but are made easier to bear: how "Watch edited" shows them, and the choices in the list.
const DARK = .8, PALE = .55, MOST_SOFT = .355;   // the same numbers as in the finished film

// --- while it plays ---
function share(v, i) {   // how much of its effect a stretch has at frame i, as in the finished film
  if (i >= v.a && i < v.b) return 1;
  const x = i < v.a ? (i - v.a + v.rise + 1) / (v.rise + 1) : (v.b + v.fall - i) / (v.fall + 1);
  return x > 0 && x < 1 ? .5 - .5 * Math.cos(Math.PI * x) : 0;
}
function loudness(t) {   // 1: as it is in the film
  let g = 1;
  for (const s of film.plan.softs) if (t > s.a - .05 && t < s.b) g *= MOST_SOFT;
  for (const v of film.plan.veils) {
    const l = v.levels; if (!l.length || t <= l[0][0] || t >= l.at(-1)[0]) continue;
    const k = l.findIndex(p => p[0] > t), [t0, a] = l[k - 1], [t1, b] = l[k];
    g *= 10 ** ((a + (b - a) * (t - t0) / (t1 - t0)) / 20);
  }
  return g;
}
function temper(v) {
  const on = filtering(), t = v.currentTime;
  const m = on ? Math.max(0, ...film.plan.veils.map(x => x.way === "calm" ? share(x, t * film.fps) : 0)) : 0;
  const look = m ? `brightness(${(1 - (1 - DARK) * m).toFixed(3)}) saturate(${(1 - (1 - PALE) * m).toFixed(3)})` : "";
  if (v.look !== look) v.style.filter = v.look = look;
  const g = on ? loudness(t + .02) : 1;
  if (Math.abs(g - (v.level ?? 1)) < .01) return;
  v.level = g; if (v.gain && !v.hushed) v.gain.gain.setTargetAtTime(g, tone.currentTime, .008);
}
const WATCHING = () => window.chrome ? "Skips, silences and softens as it plays, in a light copy of the picture. To judge a join, use “Preview join”."
  : "Skips and silences as it plays, in a light copy of the picture. Loud sounds aren’t turned down here. To judge a join, use “Preview join”.";

// --- in the list ---
const VEILED = "Made calmer";
const MINE = { cut: "Your own cut", mute: "Your own silence", calm: "Made calmer by you" };
const CHOSEN = { cut: " Removed by you.", calm: " Made calmer by you.", keep: " Kept by you." };
const WAYS = [["cut", "Cut", "remove", "Cut it out"], ["calm", "Calmer", "calm", "Keep it, a little darker and paler, with its sudden loud sounds turned down"], ["keep", "Keep", "keep", "Keep it as it is"]];
const mineIn = k => film.settings.mine.filter(m => k === (m.way === "calm" ? "veiled" : "going"));
function softened() {   // a list of its own, as long as there is something in it
  const l = moments(film.found.filter(x => x.way === "calm")), more = mineIn("veiled").length;
  if (l.length + more) return [["veiled", VEILED, l, more]];
  if (tab === "veiled") tab = "going";
  return [];
}
function choices(x, what) {
  const seg = l => el("div", { class: "seg" }, l.map(([k, t, v, title]) => el("button", { class: k === "cut" ? "cut" : "", title, "aria-label": `${t}: ${what}`, "aria-pressed": String(x.way === k), onclick: () => pick(x.ids, v) }, t)));
  if (x.kind === "word") return seg([["cut", "Remove", "remove"], ["keep", "Keep", "keep"]]);
  if (x.kind === "sound") return el("div", { class: "seg" }, [["Softer", "remove", x.on], ["Keep", "keep", !x.on]].map(([t, v, on]) => el("button", { "aria-label": `${t}: ${what}`, "aria-pressed": String(on), onclick: () => pick(x.ids, v) }, t)));
  return [x.way === "calm" ? el("button", { "aria-label": "Preview " + what, onclick: preview({ a: x.start, b: Math.min(x.end, x.start + 20) }, "As it will be in the finished film") }, "Preview") : null, seg(WAYS)];
}
// A scene that was to stay can still lie in a cut for another reason. Better said than found out.
function stillCut(x) {
  if (x.way === "cut" || x.kind !== "scene") return "";
  const c = film.plan.cuts.find(c => Math.min(c.b / film.fps, x.end) - Math.max(c.a / film.fps, x.start) > .5); if (!c) return "";
  const other = c.ids.map(i => film.found.find(y => y.id === i)).filter(y => y && y.kind === "scene" && y.end > x.start && y.start < x.end); if (!other.length) return "";
  return [` ${c.a / film.fps <= x.start + .1 && c.b / film.fps >= x.end - .1 ? "It is" : "Part of it is"} cut all the same, because of: ${[...new Set(other.map(y => y.name))].join(", ")}. `,
    el("button", { class: "plain link", onclick: () => pick(other.map(y => y.id), WAYS.find(w => w[0] === x.way)[2]) }, "Do the same with those")];
}
const ownWays = () => [el("option", { value: "calm" }, "Make it calmer")];
