"use strict";
// Keys for the editor. Characters are asked for, not places on the keyboard, because , . and ? lie elsewhere on Spanish and
// French ones. They never act while something is typed, in a dialog, or together with Ctrl, Alt or Cmd, apart from undo and redo.
const typing = t => t.isContentEditable || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.tagName === "INPUT" && !["range", "checkbox", "radio", "button"].includes(t.type);
const MAC = /^Mac/.test(navigator.platform);

// The same moment, edited or as it was. Someone who was inside a cut comes back there.
let gone = null;
function flip() {
  const v = vid(); if (!v) return; if (clipMode) leaveClip();
  const t = v.currentTime;
  if (filtering()) {
    if (mark) mark.edited = false; else watch = "original"; const back = gone && t >= gone.to - .3 && t < gone.to + 10 ? gone.from : null; gone = null;
    drop(); how(); if (back !== null) vid().currentTime = back; v.dark = false; light();
  } else {
    peek = null; if (mark) mark.edited = true; else watch = "edited"; const c = within(t); gone = c ? { from: t, to: c.b / film.fps } : null; how(); snap();
  }
  caption(); tell($("#sign").textContent);
}
function again() {
  const x = rowsNow().find(x => keyOf(x) === chosen); if (!x) return;
  if (x.join) seek(x.start - about.app.lead.picture); else peekAt(x);
}
const KEYS = {
  e: flip, r: () => face_ === "scenes" && again(), i: () => hereIs("a"), o: () => hereIs("b"), "?": () => keySheet(),
  ",": () => nudge(-1), ".": () => nudge(1), "<": () => nudge(-10), ">": () => nudge(10),
};
function keySheet() {
  const K = T.keys, row = ([k, t]) => el("tr", {}, el("td", {}, [k].flat().map(x => el("kbd", {}, x))), el("td", {}, t));
  const ways = WAYS.filter(w => w.id !== "soften" || film.extras.includes("flashing")).map(w => [w.key.toUpperCase(), K.ways[w.id]]), c = MAC ? "⌘" : "Ctrl";
  dialog(el("h1", {}, K.title), about.app.keys ? null : el("p", { class: "dim small" }, K.off), el("div", { class: "keys_" }, [[K.watch, [["E", K.flip], [K.space, K.play], [[",", "."], K.step], [["<", ">"], K.ten]]], [K.scene, [[["↑", "↓"], K.next], ["R", K.again], ...ways]], [K.own, [["I", K.i], ["O", K.o]]], [K.undo, [[c + " Z", K.back], [c + " Y", K.on], ["?", K.sheet]]]].map(([h, l]) => el("section", {}, el("h2", {}, h), el("table", {}, l.map(row))))),
    el("div", { class: "end" }, el("button", { onclick: close }, T.more.close)));
}
addEventListener("keydown", e => {
  if (!film || !film.scanned || !$("#sum") || document.querySelector("dialog[open]") || e.isComposing || typing(e.target)) return;
  const v = vid(), k = e.key.length === 1 ? e.key.toLowerCase() : e.key, held = e.ctrlKey || e.metaKey; if (!v) return;
  const does = f => { e.preventDefault(); f(); };
  // Where the keys give no Latin letters, as on a Russian or Greek keyboard, their places count
  const z = /^\p{L}$/u.test(k) && !/\p{Script=Latin}/u.test(k) && /^Key[A-Z]$/.test(e.code) ? e.code[3].toLowerCase() : k;
  if (held && !e.altKey && !(e.ctrlKey && e.metaKey)) { if (z === "z") does(e.shiftKey ? redo : undo); else if (z === "y" && !e.shiftKey) does(redo); return; }
  if (held || e.altKey) return;
  const control = /INPUT|BUTTON|SUMMARY/.test(e.target.tagName) || e.target.getAttribute("role") === "slider" && e.target.id !== "strip";
  if (k === " ") { if (!control && e.target.tagName !== "VIDEO") does(() => v.paused ? v.play().catch(() => {}) : v.pause()); return; }
  if (k === "Escape" && mark) return does(ownEnd);
  if (k === "ArrowDown" || k === "ArrowUp") { if (face_ === "scenes" && !control && e.target.id !== "strip") does(() => step(k === "ArrowDown" ? 1 : -1)); return; }
  if (k === "ArrowLeft" || k === "ArrowRight") { if (!control && e.target.tagName !== "VIDEO") does(() => { v.currentTime += k === "ArrowLeft" ? -5 : 5; }); return; }
  if (!about.app.keys) return;
  // Shift with , and . where these lie together on one key with ; and :
  const far = e.shiftKey && (e.code === "Comma" && k === ";" ? "<" : e.code === "Period" && k === ":" ? ">" : "");
  if (KEYS[far || k]) return does(KEYS[far || k]);
  if (face_ !== "scenes") return;   // the list can't be seen, so nothing in it may change
  const x = !e.repeat && rowsNow().find(x => keyOf(x) === chosen), w = x && !x.mine && !x.join && WAYS.find(w => w.key === k && w.fits(x));
  if (w) does(() => pick(x.ids, w.id));
});
