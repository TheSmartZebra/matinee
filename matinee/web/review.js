"use strict";
// Goes through what was found one scene at a time. Used in Matinee's own window and on a paired phone, which differ only in
// where the pictures come from and how a choice is sent.

// The choices on offer. To add one: give it an id that plan.WAYS knows, what its button says, its key, and which findings it
// fits. `is` tells whether a finding is in that state now.
const scene = x => x.kind === "scene" && x.what !== "flashing";
const WAYS = [
  { id: "remove", say: x => x.kind === "word" ? T.review.lift : x.kind === "sound" ? T.review.soften : T.review.cut, key: "c", look: "cut", fits: () => true },
  { id: "keep", say: () => T.review.keep, key: "k", look: "", fits: () => true },
  { id: "blur", say: () => T.ways.blur, note: T.ways.blurNote, now: T.ways.blurred, key: "b", look: "more", fits: scene },
  { id: "mute", say: () => T.review.mute, note: T.review.muteNote, now: T.review.muted, key: "m", look: "more", fits: scene },
  { id: "calm", say: () => T.ways.calm, note: T.ways.calmNote, now: T.ways.calmed, key: "l", look: "more", fits: scene },
  { id: "soften", say: () => T.ways.soften, note: T.ways.softenNote, now: T.ways.softened, key: "s", look: "more", fits: x => x.what === "flashing" },
];
const wayId = w => !w ? "" : w === "cut" ? "remove" : w.split("-")[0];   // a blur can have its sound lowered or off; that is chosen in the editor

/* source: { found(): findings, picks(): {id: way}, choose({id: way or null}): saves (a promise), play(video, x): shows the
   finding (may be a promise), close(): leaves, still(x): a picture's address } */
function quickReview(root, source) {
  const local = {};   // choices on their way, by finding
  const pickOf = i => i in local ? local[i] : source.picks()[i];
  let which = "going", list = [], at = 0, undo = [], sending = Promise.resolve(), busy = 0, turn = 0;
  const chosen = x => x.ids.map(pickOf).find(Boolean) || "";
  const way = x => wayId(chosen(x) || x.way || (x.on ? "remove" : "keep"));
  const fits = { all: () => true, going: x => x.on, staying: x => !x.on, scenes: x => x.kind !== "word", words: x => x.kind === "word" };
  const load = first => {
    const f = source.found();
    list = (on => [...moments(f.filter(on)), ...moments(f.filter((x, i, l) => !on(x, i, l)))])(together(x => x.on)).filter(fits[which]).sort((a, b) => a.start - b.start);
    undo = [];
    at = first ? 0 : Math.max(0, list.findIndex(x => !chosen(x)));
    if (!first && list.length && list.every(chosen)) at = list.length;
  };
  const video = el("video", { playsInline: true, controls: true, tabIndex: 0, "aria-label": T.review.title, disablePictureInPicture: true });
  const stage = el("div", { class: "screen" }, video), wait = el("div", { class: "making", "aria-hidden": "true" });
  stage.append(wait);
  const head = el("h1", { tabIndex: -1 }), facts = el("p", { class: "dim" }), now = el("p", { class: "now" }), note = el("p", { class: "why" });
  const choices = el("div", { class: "ways" }), moves = el("div", { class: "moves" }), count = el("span", { class: "num" }), live = el("div", { class: "unseen", role: "status" });
  const bar = el("div", { class: "bar", role: "progressbar", "aria-label": T.review.title, "aria-valuemin": 0 }, el("i"));
  const lists = el("select", { "aria-label": T.review.which, onchange: e => { which = e.target.value; load(); draw(); } }, ["going", "staying", "all", "scenes", "words"].map(k => el("option", { value: k }, T.review[k])));
  const body = el("div", { class: "card" }, stage, el("div", { class: "what" }, head, facts, note, now, choices, moves));
  root.replaceChildren(el("div", { class: "quick", id: "quick" }, el("div", { class: "top" }, count, bar, lists, el("button", { onclick: leave }, T.review.close)), live, body, el("p", { class: "dim small keys" }, T.review.keys)));

  const title = x => x.kind === "word" ? T.review.word(x.text) : x.names.map(([n, k]) => tr(n) + (k ? ` (${tr(T.strength[k])})` : "")).join(", ");
  const flashing = x => source.found().some(y => y.what === "flashing" && y.strength >= 2 && y.start < x.end + 1.5 && y.end > x.start - 2);   // the preview shows a little around it
  let gate = null, seen = null;
  function play() {
    const x = list[at], mine = ++turn; if (gate) gate.remove(); gate = null; video.controls = true; if (!x) return;
    if (flashing(x) && seen !== x) {
      video.pause(); video.removeAttribute("src"); video.load(); video.controls = false; video.poster = source.still(x); stage.classList.add("ready");
      gate = flashGate(T.flash.scene, [T.flash.risk], T.flash.play, () => { gate = null; seen = x; play(); video.focus(); });
      gate.setAttribute("role", "note"); return stage.append(gate);
    }
    video.poster = source.still(x); wait.textContent = T.review.making; stage.classList.remove("ready");
    Promise.resolve(source.play(video, x)).then(() => { if (mine === turn) stage.classList.add("ready"); }, () => { if (mine === turn) { stage.classList.add("ready"); say(T.review.noPreview, true); } });
    const next = list[at + 1]; if (next && source.ahead) source.ahead(next);
  }
  function draw() {
    const x = list[at], n = list.length, end = !x;
    count.textContent = n ? T.review.place(Math.min(at + 1, n), n) : "";
    bar.setAttribute("aria-valuemax", n); bar.setAttribute("aria-valuenow", Math.min(at, n)); bar.firstChild.style.transform = `scaleX(${n ? Math.min(at, n) / n : 0})`;
    stage.hidden = end; root.querySelector(".keys").hidden = end;
    const had = body.contains(document.activeElement);
    if (end) {
      turn++; if (gate) gate.remove(); gate = null; video.pause(); video.removeAttribute("src"); video.load();
      head.textContent = n ? T.review.done : T.review.nothing;
      const c = { remove: 0, keep: 0, other: 0 }, open = list.filter(x => !chosen(x)).length;
      for (const x of list) c[way(x) in c ? way(x) : "other"]++;
      facts.textContent = n ? T.review.sum(c.remove, c.other, c.keep) + (open ? " " + T.review.left(open) : "") : T.review.nothingMore;
      note.textContent = now.textContent = "";
      choices.replaceChildren(el("button", { class: "go", onclick: leave }, T.review.film), n ? el("button", { onclick: () => { at = 0; draw(); } }, T.review.fromStart) : "");
      moves.replaceChildren(undo.length ? el("button", { onclick: back }, T.review.undo) : "");
      live.textContent = head.textContent + " " + facts.textContent;
      if (had) head.focus();
      return;
    }
    const w = way(x), mine = !!chosen(x), offer = WAYS.filter(c => c.fits(x));
    head.textContent = title(x);
    facts.textContent = T.review.at(clock(x.start)) + (x.kind === "scene" ? `, ${long(x.end - x.start)}` : "");
    note.textContent = x.note ? (x.kind === "word" ? T.review.word(x.note) : x.note) : "";
    now.textContent = ({ remove: T.review.goes, keep: T.review.stays }[w] || WAYS.find(c => c.id === w)?.now || "") + (mine ? `, ${T.review.mine}` : "");
    rebuild(choices, () => choices.replaceChildren(...offer.map(c => el("button", { class: c.look, "aria-pressed": String(w === c.id), "aria-keyshortcuts": c.key, title: c.note || "", onclick: () => decide(c.id) }, c.say(x)))));
    rebuild(moves, () => moves.replaceChildren(el("button", { disabled: !at, onclick: () => go(-1) }, T.review.back), el("button", { disabled: !undo.length, "aria-keyshortcuts": "u", onclick: back }, T.review.undo), el("button", { onclick: play }, T.review.again), el("button", { onclick: () => go(1) }, T.review.skip)));
    live.textContent = `${count.textContent}. ${head.textContent} ${facts.textContent}. ${now.textContent}.`;
    play();
  }
  const go = d => { at = Math.max(0, Math.min(list.length, at + d)); draw(); };
  function send(picks, failed, was) { const asked = source.inOrder ? source.choose(picks, was) : sending.then(() => source.choose(picks, was)); busy++; sending = Promise.all([sending, asked]).then(() => { for (const i in picks) if ((local[i] || null) === (picks[i] || null)) delete local[i]; say(""); }, e => { say(e.message || T.review.failed); for (const i in picks) delete local[i]; failed(); }).finally(() => { busy--; }); }
  function decide(id) {
    const x = list[at]; if (!x || !WAYS.some(c => c.id === id && c.fits(x))) return;
    const was = Object.fromEntries(x.ids.map(i => [i, pickOf(i) || null])), step = { at, was, to: Object.fromEntries(x.ids.map(i => [i, id])) };
    undo.push(step);
    send(Object.fromEntries(x.ids.map(i => [i, id])), () => { undo = undo.filter(u => u !== step); Object.assign(local, was); at = step.at; draw(); });
    for (const i of x.ids) local[i] = id;   // shown at once; the answer follows
    go(1);
  }
  function back() {
    const u = undo.pop(); if (!u) return;
    Object.assign(local, u.was);
    send(u.was, () => { undo.push(u); Object.assign(local, u.to); draw(); }, u.to); at = u.at; draw();
  }
  function leave() { stop(); sending.then(source.close); }
  addEventListener("beforeunload", e => { if (busy && body.isConnected) e.preventDefault(); });
  function stop() { turn++; removeEventListener("keydown", keys); video.pause(); video.removeAttribute("src"); video.load(); }
  function keys(e) {
    if (!body.isConnected) return stop();   // left by another way; a later review listens for itself
    if (e.ctrlKey && e.key.toLowerCase() === "z") { e.preventDefault(); return back(); }
    if (e.ctrlKey || e.metaKey || e.altKey || document.querySelector("dialog[open]") || /INPUT|SELECT/.test(e.target.tagName)) return;
    const k = e.key.toLowerCase(), c = WAYS.find(c => c.key === k);
    if (e.target !== video && e.key === "ArrowLeft") go(-1);
    else if (e.target !== video && e.key === "ArrowRight") { if (list[at]) go(1); }
    else if (e.key === " " && !/BUTTON|VIDEO/.test(e.target.tagName)) gate ? 0 : video.paused ? video.play().catch(() => {}) : video.pause();
    else if (k === "u") back();
    else if (k === "escape") leave();
    else if (c && !e.repeat) decide(c.id);
    else return;
    e.preventDefault();
  }
  addEventListener("keydown", keys);
  load(); draw(); head.focus({ preventScroll: true });
  return { stop };
}
