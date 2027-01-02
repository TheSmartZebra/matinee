"use strict";
// A cut of one's own: made and changed beside the film. Its two ends lie on exact pictures, and the handles on the magnified
// strip, the keys and the buttons all move the same two numbers. Nothing is in the film before "Save".
let mark = null;   // {id, a, b, way, join, from, span}: a is the first picture that goes, b the first that stays; from and span: what the strip shows, in seconds
const frame = () => Math.round((vid().currentTime - .25 / film.fps) * film.fps);   // the picture that is on the screen
const onto = n => { const v = vid(); if (mark && mark.edited) { mark.edited = false; how(); drop(); } n = Math.min(Math.floor(film.plan.total * film.fps) - 1, Math.max(0, n)); v.goal = (n + .25) / film.fps; if (!v.seeking) v.currentTime = v.goal; else if (!v.waits) { v.waits = true; v.addEventListener("seeked", () => { v.waits = false; v.currentTime = v.goal; }, { once: true }); } };   // never more than one jump waiting
const exact = s => clock(s) + "." + String(Math.floor(s % 1 * 100 + 1e-6)).padStart(2, "0");

function nudge(d) {   // one picture or ten, back or on
  const v = vid(); if (clipMode) leaveClip(); v.pause();
  let n = (v.seeking && v.goal != null ? Math.floor(v.goal * film.fps) : frame()) + d;
  if (filtering()) { const c = within((n + .25) / film.fps); if (c) n = d < 0 ? c.a - 1 : c.b; if (n < 0) return; }
  onto(n); if (mark) ownNow();
}
function ownCut(m, at) {   // m: one to change; otherwise a new one from here
  const f = film.fps; if (clipMode) leaveClip(); peek = null; vid().pause();
  const now = at ?? frame();
  mark = m ? { id: m.id, a: Math.floor(m.a * f + .02), b: Math.ceil(m.b * f - .02), way: m.way, join: m.join || (m.way === "cut" ? "smooth" : ""), old: true } : { id: "m" + Date.now().toString(36), a: now, b: now + Math.round(3 * f), way: "cut", join: "smooth" };
  mark.b = Math.min(mark.b, Math.floor(film.plan.total * f)); mark.first = [mark.a, mark.b, mark.way, mark.join]; frameIn(); onto(mark.a); how(); ownDraw();
  const h = $("#ownbox [role=slider]"); if (h) h.focus({ preventScroll: true });
}
function frameIn() { const f = film.fps, long_ = (mark.b - mark.a) / f; mark.span = Math.min(film.plan.total, Math.max(12, long_ * 1.8)); mark.from = Math.min(film.plan.total - mark.span, Math.max(0, (mark.a + mark.b) / 2 / f - mark.span / 2)); }
function zoom(k) { const mid = mark.from + mark.span / 2; mark.span = Math.min(film.plan.total, Math.max(2, mark.span * k)); mark.from = Math.min(film.plan.total - mark.span, Math.max(0, mid - mark.span / 2)); ownDraw(); }
// Something would be lost if the box were closed now
const unsaved = () => !mark.old || !equal([mark.a, mark.b, mark.way, mark.join], mark.first);
function ownEnd() { mark = null; how(); ownDraw(); snap(); }
function setEnd(which, n, show = true) {
  const end = Math.floor(film.plan.total * film.fps), least = Math.max(1, Math.round(film.fps / 12));
  if (which === "a") mark.a = Math.max(0, Math.min(n, mark.b - least)); else mark.b = Math.min(end, Math.max(n, mark.a + least));
  if (show) onto(which === "a" ? mark.a : mark.b - 1);
  ownPlace();
}
function hereIs(which) {   // the picture on the screen becomes the first or the last one that goes
  const n = frame(); if (!mark) { ownCut(null, which === "a" ? n : Math.max(0, n - Math.round(3 * film.fps))); if (which === "b") { setEnd("b", n + 1); } return; }
  const least = Math.round(film.fps);
  if (which === "a") { if (n >= mark.b) mark.b = n + least; setEnd("a", n, false); } else { if (n < mark.a) mark.a = Math.max(0, n + 1 - least); setEnd("b", n + 1, false); }
  if (mark.a / film.fps < mark.from || mark.b / film.fps > mark.from + mark.span) frameIn(), ownDraw(); else ownPlace();
}
async function saveOwn() {
  const f = film.fps, m = mark, { id, way, join } = m;
  await change({ ...(m.old ? { mine_drop: [id] } : {}), mine_add: [{ id, way, a: (m.a + .01) / f, b: (m.b - .01) / f, ...(way === "cut" ? { join } : {}) }] });
  ownEnd(); face_ = "scenes"; tab = "yours"; part = "all"; limit = ROWS; chosen = id; faces(); lists(); inView();
}
function ownDraw() {
  const box = $("#ownbox"); if (!box) return;
  box.hidden = !mark; $("#strip").hidden = !!mark; $("#addown").hidden = !!mark; if (!mark) { box.replaceChildren(); return; }
  const handle = (k, label) => el("div", { class: "handle " + k, "data-do": k, role: "slider", tabIndex: 0, "aria-label": label, onkeydown: e => {
      const d = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1, PageDown: -10, PageUp: 10 }[e.key]; if (!d || e.ctrlKey || e.altKey || e.metaKey) return; e.preventDefault(); e.stopPropagation(); setEnd(k, mark[k] + d * (e.shiftKey ? 10 : 1)); },
    onpointerdown: e => { e.preventDefault(); e.stopPropagation(); e.target.setPointerCapture(e.pointerId); e.target.focus({ preventScroll: true }); vid().pause(); },
    onpointermove: e => { if (e.target.hasPointerCapture(e.pointerId)) setEnd(k, Math.round(there(e) * film.fps)); } });
  const there = e => { const r = $("#zoomed").getBoundingClientRect(); return mark.from + Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)) * mark.span; };
  const point = k => el("span", { class: "row end_" }, el("button", { title: T.own.keys[k], onclick: () => hereIs(k) }, T.own.here[k]), el("button", { class: "num plain", id: "own" + k, title: T.own.show, onclick: () => onto(k === "a" ? mark.a : mark.b - 1) }));
  rebuild(box, () => box.replaceChildren(
    el("div", { class: "zoomed", id: "zoomed", onpointerdown: e => { e.currentTarget.setPointerCapture(e.pointerId); onto(Math.floor(there(e) * film.fps)); }, onpointermove: e => e.buttons && e.currentTarget.hasPointerCapture(e.pointerId) && onto(Math.floor(there(e) * film.fps)) },
      el("div", { class: "pics" }, Array.from({ length: 12 }, (_, i) => el("i", { style: { backgroundImage: `url("${still(mark.from + (i + .5) / 12 * mark.span)}")` } }))), el("div", { class: "goes", id: "goes" }), handle("a", T.own.start), handle("b", T.own.end), el("div", { class: "now", id: "ownnow" })),
    el("div", { class: "row wrap" }, point("a"), point("b"), el("span", { class: "dim small num", id: "ownlong" }),
      el("span", { class: "row steps" }, [[-10, "−10"], [-1, "−1"], [1, "+1"], [10, "+10"]].map(([d, t]) => el("button", { title: T.own.keys.step, "aria-label": T.own.step(d), onclick: () => nudge(d) }, t)))),
    el("div", { class: "row wrap" },
      el("select", { "aria-label": "What to do", onchange: e => { mark.way = e.target.value; ownDraw(); } }, [["cut", "Cut it out"], ["mute", LIFT.own]].map(([v, t]) => el("option", { value: v, selected: mark.way === v }, t)), ownWays().map(o => { o.selected = o.value === mark.way; return o; })),
      mark.way === "cut" ? el("select", { "aria-label": T.own.join, title: T.own.joinWhat, onchange: e => { mark.join = e.target.value; } }, ["smooth", "exact"].map(v => el("option", { value: v, selected: mark.join === v }, T.own.joins[v]))) : null,
      el("span", { class: "row steps" }, el("button", { "aria-label": T.own.closer, title: T.own.closer, onclick: () => zoom(.5) }, "+"), el("button", { "aria-label": T.own.wider, title: T.own.wider, onclick: () => zoom(2) }, "−")),
      el("span", { class: "do" }, mark.old ? el("button", { onclick: guard(async () => { const id = mark.id; ownEnd(); await change({ mine_drop: [id] }); }) }, "Delete") : null, el("button", { onclick: ownEnd }, "Cancel"), el("button", { class: "go", onclick: guard(saveOwn) }, T.own.save)))));
  ownPlace();
}
function ownPlace() {
  if (!mark || !$("#goes")) return;
  const f = film.fps, at = n => Math.min(100, Math.max(0, (n / f - mark.from) / mark.span * 100)), a = at(mark.a), b = at(mark.b);
  Object.assign($("#goes").style, { left: a + "%", width: b - a + "%" }); $(".handle.a").style.left = a + "%"; $(".handle.b").style.left = b + "%";
  for (const k of ["a", "b"]) { const h = $(".handle." + k), t = exact(mark[k] / f); h.setAttribute("aria-valuemin", 0); h.setAttribute("aria-valuemax", Math.floor(film.plan.total * f)); h.setAttribute("aria-valuenow", mark[k]); h.setAttribute("aria-valuetext", t); $("#own" + k).textContent = t; }
  $("#ownlong").textContent = T.own.long(((mark.b - mark.a) / f).toFixed(1), mark.b - mark.a); ownNow();
}
function ownNow() { const e = $("#ownnow"); if (!mark || !e) return; const x = (vid().currentTime - mark.from) / mark.span; e.hidden = x < 0 || x > 1; e.style.left = x * 100 + "%"; }
