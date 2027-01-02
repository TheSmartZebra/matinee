"use strict";
// The list of scenes beside the video. A click plays a scene, the arrow keys go through them, and what can be done with the
// chosen one is right there. Only rows that differ are drawn again, so a change doesn't move the list or lose the keyboard.

const ROWS = 40;   // drawn at first; more come with scrolling
let tab = "going", limit = ROWS, chosen = "";   // the list that is shown, how much of it, and the chosen row
const touched = new Set();   // changed since this list was opened: they stay in sight here, wherever they belong now

const isWrong = x => x.ids && x.ids.every(i => film.wrong.includes(i));
const byHand = x => x.ids ? x.ids.some(byHand_) : byHand_(x.id), byHand_ = i => !!film.settings.picks[i];
const own = m => ({ ...m, join: null, joined: m.join, mine: true, ids: [m.id], start: m.a, end: m.b });
let sortedFor = null, sortedAs;   // the same until the film's answer changes
function sorted() {
  if (sortedFor === film) return sortedAs;
  const f = film.found, mine = film.settings.mine.map(own), soft = m => m.way !== "mute" && veiled(m.way), list = (pick, more) => [...moments(f.filter(pick)), ...more].sort((a, b) => a.start - b.start);
  const here = (k, pick) => x => pick(x) || tab === k && touched.has(x.id);
  sortedFor = film;
  sortedAs = [
    ["yours", T.scenes.yours, list(together(x => byHand_(x.id)), mine), T.scenes.noYours],
    ["going", "Removed", list(together(here("going", x => x.on)), mine.filter(m => !soft(m))), "Nothing is removed with these limits."],
    ["veiled", T.ways.tab, list((x, i, all) => together(here("veiled", x => veiled(x.way)))(x, i, all) && !(x.scene && together(y => y.on)(x, i, all)), mine.filter(soft)), ""],
    ["staying", "Kept", list((x, i, all) => x.scene ? !together(y => y.way !== "keep" || byHand_(y.id))(x, i, all) || together(y => tab === "staying" && touched.has(y.id))(x, i, all) : here("staying", y => y.way === "keep" && !byHand_(y.id))(x), []), "Nothing else was found."],
    ["joins", "Joins", film.plan.cuts.map(c => ({ join: c, ids: [c.id], start: c.a / film.fps, end: c.b / film.fps })), "No cuts, so no joins."],
  ].filter(l => l[0] !== "veiled" || l[2].length || tab === "veiled");
  return sortedAs;
}
const keyOf = x => x.join ? "j" + x.ids[0] : x.ids[0];
const count = l => l[0] === "yours" || l[0] === "joins" ? l[2].length : l[2].filter(x => x.mine || !x.ids.every(i => touched.has(i)) || { going: x.on, staying: x.way === "keep" && !byHand(x), veiled: veiled(x.way || "") }[l[0]]).length;
const toCheck = x => x.unsure && !byHand(x);   // the ones Matinee isn't sure of, until the person has said something
let part = "all", leading = false;   // only what is seen or heard; the sliders for the time before
const heard = x => x.mine ? x.way === "mute" : x.kind === "word" || x.kind === "sound";
// Only some kinds or strengths, and another order. A scene counts with each of its parts
const TYPES = ["Violence", "Scary", "Romance", "words", "Substances", "Themes", "More"];
let only = new Set(), strong = new Set(), order = "time", sifting = false, siftOf = "";   // only: types, and single kinds as "type/kind"
const typeOf = p => p.kind === "word" ? "words" : TYPES.includes((about.catalog.scenes[p.what] || [])[0]) ? about.catalog.scenes[p.what][0] : "More";
const strengthOf = p => p.kind === "word" ? about.catalog.weight[p.what] || 1 : p.strength || 1;
const partsOf = x => x.join || x.mine ? [] : x.parts || [x];
const typed = p => !only.size || only.has(typeOf(p)) || only.has(typeOf(p) + "/" + p.what);
const fitting = x => partsOf(x).filter(p => typed(p) && (!strong.size || strong.has(strengthOf(p))));
const sifts = () => tab !== "joins" && (only.size || strong.size);
const first_ = x => Math.min(TYPES.length, ...(sifts() ? fitting(x) : partsOf(x)).map(p => TYPES.indexOf(typeOf(p))));   // where it stands when grouped; one's own cuts come last
const top_ = x => Math.max(0, ...(sifts() ? fitting(x) : partsOf(x)).map(strengthOf));
const doubt = x => byHand(x) || x.mine ? 2 : x.unsure ? x.sure - 1 : x.sure;
const ORDERS = { time: () => 0, strong: (a, b) => top_(b) - top_(a), long: (a, b) => (b.end - b.start) - (a.end - a.start), doubt: (a, b) => doubt(a) - doubt(b), type: (a, b) => first_(a) - first_(b) };
const inOrder = l => { if (siftOf !== film.id) { siftOf = film.id; only = new Set(); strong = new Set(); } if (tab === "joins") return l; if (sifts()) l = l.filter(x => fitting(x).length); return order === "time" ? l : [...l].sort((a, b) => ORDERS[order](a, b) || a.start - b.start); };
const rowsNow = () => inOrder(listed());
const listed = () => { const l = (sorted().find(l => l[0] === tab) || sorted()[1])[2]; return l.filter(x => (part === "all" || tab === "joins" || (part === "unsure" ? toCheck(x) || x.unsure && x.ids.some(i => touched.has(i)) : heard(x) === (part === "sound"))) && !(hiding && looked(x) && keyOf(x) !== chosen)); };
// What was looked at keeps a small mark, so that one can stop and go on another day
let hiding = false, seen = new Set(), seenIn = "";
const looked = x => { if (seenIn !== film.id) { seenIn = film.id; seen = new Set(film.seen); } return x.ids.every(i => seen.has(i)); };
function look_(x) { if (looked(x)) return; for (const i of x.ids) seen.add(i); film.seen = [...seen]; clearTimeout(look_.soon); const these = seen; look_.now = () => { clearTimeout(look_.soon); look_.now = null; request("seen", { ids: [...these] }).catch(e => say(e.message)); }; look_.soon = setTimeout(() => look_.now && look_.now(), 400); }
// What is changed of it: the picture, the sound or both
const changes = x => x.way === "keep" || x.join ? "" : x.kind === "word" && film.settings.word_way !== "cut" || x.kind === "sound" || x.way === "mute" ? T.scenes.sound : ["blur", "soften"].includes(x.way) ? T.scenes.picture : "";
function again_() { limit = ROWS; $("#list").scrollTop = 0; lists(); }
function toggle(set, k) { if (!set.delete(k)) set.add(k); }
// What can be shown, each with how often it is in this list
function sieve() {
  const parts = listed().flatMap(partsOf), n = (f) => parts.filter(f).length, box = (on, name, count, f, cls) => el("label", { class: "tick " + (cls || "") }, el("input", { type: "checkbox", checked: on, onchange: f }), el("span", {}, name, el("span", { class: "dim small num" }, " ", count)));
  const kindName = (t, k) => t === "words" ? (about.catalog.words[k] || [T.goes.own])[0] : (about.catalog.scenes[k] || [0, k.replace(/^custom:/, "")])[1];
  const now = rowsNow(), ids = f => [...new Set(now.flatMap(fitting).filter(f).map(p => p.id))], all = v => guard(async () => { const l = ids(p => v === "keep" ? p.way !== "keep" : !p.on); if (!l.length) return; pick(l, v); later(T.sift.did(l.length)); });
  return el("div", { class: "sieve", role: "group", "aria-label": T.sift.show },
    el("b", { class: "small" }, T.sift.type), TYPES.map(t => {
      const c = n(p => typeOf(p) === t); if (!c && ![...only].some(k => k.split("/")[0] === t)) return null;
      const kinds = [...new Set(parts.filter(p => typeOf(p) === t).map(p => p.what))], open = [...only].some(k => k.startsWith(t + "/"));
      return el("div", {}, box(only.has(t), T.sift.types[t], c, () => { for (const k of [...only]) if (k.startsWith(t + "/")) only.delete(k); toggle(only, t); again_(); }),
        kinds.length > 1 ? el("details", { open }, el("summary", { class: "small", "aria-label": T.sift.in(tr(T.sift.types[t])) }, T.sift.finer), kinds.map(k => box(only.has(t + "/" + k), kindName(t, k), n(p => typeOf(p) === t && p.what === k), () => { only.delete(t); toggle(only, t + "/" + k); again_(); }, "small"))) : null);
    }),
    el("b", { class: "small" }, T.sift.strength), el("div", { class: "seg", role: "group", "aria-label": T.sift.strength }, [1, 2, 3, 4].map(k => el("button", { "aria-pressed": String(strong.has(k)), onclick: () => { toggle(strong, k); again_(); } }, T.strength[k]))),
    sifts() ? el("div", { class: "row wrap" }, el("button", { onclick: all("keep") }, T.sift.keep(ids(() => true).length)), el("button", { onclick: all("remove") }, T.sift.cut(ids(() => true).length)), el("button", { class: "plain link small", onclick: () => { only = new Set(); strong = new Set(); again_(); } }, T.sift.clear)) : null);
}
function sift() {
  const L = about.app.lead, here = (sorted().find(l => l[0] === tab) || sorted()[1])[2], n = here.filter(looked).length, open = here.filter(toCheck).length;
  rebuild($("#sift"), () => $("#sift").replaceChildren(tab === "joins" ? "" : el("div", { class: "seg", role: "group", "aria-label": T.scenes.part }, [["all", T.scenes.all], ["picture", T.scenes.picture], ["sound", T.scenes.sound], ...(open || part === "unsure" ? [["unsure", T.scenes.unsure(open)]] : [])].map(([k, t]) => el("button", { ...(k === "unsure" ? { title: T.scenes.unsureWhy, "aria-label": T.scenes.unsureWhat(open) } : {}), "aria-pressed": String(part === k), onclick: () => { part = k; limit = ROWS; $("#list").scrollTop = 0; lists(); } }, t))),
    el("span", { class: "row" }, n || hiding ? el("button", { class: "small", "aria-pressed": String(hiding), title: T.scenes.hideWhat, "aria-label": T.scenes.hide(n), onclick: () => { hiding = !hiding; limit = ROWS; lists(); } }, T.scenes.hid(n)) : null,
      tab === "joins" ? null : el("button", { class: "small num", "aria-expanded": String(leading), title: T.lead.what, onclick: () => { leading = !leading; sift(); } }, T.lead.open(L.picture, L.sound))), ...(tab === "joins" ? [] : [el("div", { class: "row orders" }, el("button", { class: "small", "aria-expanded": String(sifting), onclick: () => { sifting = !sifting; sift(); } }, sifts() ? T.sift.some(only.size + strong.size) : T.sift.show), el("label", { class: "small" }, T.sift.sort, " ", el("select", { onchange: e => { order = e.target.value; again_(); } }, Object.keys(ORDERS).map(k => el("option", { value: k, selected: order === k }, T.sift.orders[k])))))]), ...(sifting && tab !== "joins" ? [sieve()] : []), ...(leading && tab !== "joins" ? [el("div", { class: "leads" }, leadSliders())] : [])));
}

function turnTo(k) { tab = k; limit = ROWS; chosen = ""; touched.clear(); sortedFor = null; $("#list").scrollTop = 0; lists(); }
function lists() {
  if (!$("#list")) return;
  rebuild($("#tabs"), () => $("#tabs").replaceChildren(...sorted().map(l => el("button", { "aria-pressed": String(tab === l[0]), onclick: () => turnTo(l[0]) }, l[1], " ", el("span", { class: "num" }, String(count(l)))))));
  sift(); rows();
}
function rows() {
  const box = $("#list"), all = rowsNow(), at = all.findIndex(x => keyOf(x) === chosen); if (at >= limit) limit = at + ROWS;
  const had = new Map([...box.children].map(e => [e.dataset.k, e])), a = document.activeElement, was = a && box.contains(a) && a.closest("[data-k]"), who = e => e.dataset.do || e.tagName;
  const next = all.slice(0, limit).map((x, i) => {
    const k = keyOf(x), on = k === chosen, first = on || at < 0 && !i;
    const sign = [x.way, x.on, x.a, x.b, on, first, byHand(x), !x.join && isWrong(x), x.joined, x.names && x.names.join(), x.parts && x.parts.length > 1 && on && x.parts.map(p => [p.id, p.on, p.way]).join(), x.note, looked(x), on && !x.join && !x.mine ? stillSign(x) : "", x.join && [x.join.grade, x.join.a, x.join.b, x.join.line]].join("|"), e = had.get(k);
    if (e && e.sign === sign) return e;
    const n = (x.join ? joinRow : x.mine ? ownRow : sceneRow)(x, on); n.dataset.k = k; n.sign = sign; n.classList.add("scene"); n.setAttribute("role", "listitem");
    if (looked(x)) { n.classList.add("seen"); n.querySelector(".under_").append(el("span", { class: "tick_" }, " ✓", el("span", { class: "unseen" }, " ", T.scenes.seen))); }
    if (on) { n.classList.add("on"); n.setAttribute("aria-current", "true"); }
    if (!first) for (const b of n.querySelectorAll("button,select")) b.tabIndex = -1;   // one stop for the Tab key; the arrows do the rest
    return n;
  });
  if (order === "type" && tab !== "joins") for (let i = next.length - 1; i >= 0; i--) {   // a heading over each group
    const t = first_(all[i]); if (i && first_(all[i - 1]) === t) continue;
    const k = "head-" + t; next.splice(i, 0, had.get(k) || el("div", { "data-k": k, class: "headed" }, TYPES[t] ? T.sift.types[TYPES[t]] : T.scenes.yours));
  }
  if (tab === "yours" && Object.keys(film.settings.picks).length) next.unshift(had.get("clear") || el("div", { "data-k": "clear", class: "clear" }, el("button", { class: "plain link small", onclick: guard(() => change({ picks: Object.fromEntries(Object.keys(film.settings.picks).map(k => [k, null])) })) }, "Clear my choices")));
  if (!all.length) next.push(el("p", { class: "dim none" }, sifts() ? T.sift.none : part === "unsure" ? T.scenes.allSure : (sorted().find(l => l[0] === tab) || [])[3]));
  next.forEach((e, i) => { if (box.children[i] !== e) box.insertBefore(e, box.children[i] || null); });
  while (box.children.length > next.length) box.lastChild.remove();
  if (was && !was.isConnected) { const n = [...box.children].find(e => e.dataset.k === was.dataset.k) || box.querySelector(".scene"); if (n) ([...n.querySelectorAll("button,select")].find(b => who(b) === who(a)) || n.querySelector("button")).focus({ preventScroll: true }); }
}
// The rest of a long list is drawn when it comes near, not before
function reach(e) { const b = e.currentTarget; if (b.scrollTop + b.clientHeight > b.scrollHeight - 900 && limit < rowsNow().length) { limit += ROWS; rows(); } }

// --- a row ---
const S = ["", "very mild", "mild", "moderate", "severe"];
const STATE = { cut: "Cut", keep: "Stays", mute: "No voices", calm: "Calmer", soften: "Evened out" };
const act = (id, t, x, what, cls) => el("button", { "data-do": id, title: `${tr(t)} (${WAYS.find(w => w.id === id).key.toUpperCase()})`, class: cls || "", "aria-label": `${tr(t)} ${what}`, "aria-pressed": String(wayId(x.way) === id), onclick: () => pick(x.ids, id) }, t);
function face(x, at, title, under, what) {   // what one clicks to see it
  return el("button", { class: "play", "data-do": "play", "aria-label": "Play " + what, onclick: () => choose_(x) }, el("img", { src: still(at), alt: "", loading: "lazy", decoding: "async" }),
    el("span", { class: "txt" }, el("span", { class: "name" }, title), el("span", { class: "dim small num under_" }, under)));
}
function sceneRow(x, on) {
  const word = x.kind === "word", soft = x.kind === "sound", what = (word ? "“" + x.text + "”" : tr(x.names[0][0])) + " at " + clock(x.start);
  const more = WAYS.filter(w => w.look === "more" && w.fits(x)), at = wayId(x.way);
  return el("div", {}, face(x, (x.start + x.end) / 2, word ? el("b", { raw: true }, x.text) : x.names.map(([n, k], i) => [i ? ", " : "", n, el("span", { class: "dim" }, k ? ` (${S[k]})` : "")]), [clock(x.start), x.kind === "scene" ? " · " + long(x.end - x.start) : "", veiled(x.way) ? [" · ", el("b", {}, x.way.startsWith("blur") ? T.ways.blur : STATE[x.way])] : "", changes(x) ? [" · ", changes(x)] : ""], what),
    el("div", { class: "seg" }, act("keep", "Keep", x, what), act("remove", soft ? T.review.soften : word && film.settings.word_way !== "cut" ? T.scenes.mute : T.review.cut, x, what, soft ? "" : "cut")),
    on ? el("div", { class: "open" },
      el("div", { class: "small" }, word ? el("span", { raw: true }, "“" + x.note + "”") : x.scene && x.parts.length > 1 ? null : x.note ? x.note + "." : "", " ", el("span", { class: "dim" }, x.sure < .5 && word ? "Timing is a guess, please check." : x.by === "quick look" && x.sure < .66 ? "(maybe: quick scan, unconfirmed)" : BY[x.by] ? `(${BY[x.by]})` : ""), byHand(x) ? el("b", {}, CHOSEN[soft && x.on ? "calm" : x.way]) : "", stillCut(x)),
      x.scene && x.parts.length > 1 ? kinds(x) : null,
      el("div", { class: "row wrap" }, more.map(w => el("button", { "data-do": w.id, title: `${tr(w.note)} (${w.key.toUpperCase()})`, "aria-pressed": String(at === w.id), "aria-label": `${tr(w.say(x))} ${what}`, onclick: () => pick(x.ids, w.id) }, w.say(x))),
        word && x.on ? el("button", { "data-do": "hear", onclick: preview({ a: x.start, b: x.end }, `“${x.text}” ${LIFT.heard}`) }, "Hear it") : null,
        x.way.startsWith("blur") || at === "calm" || at === "soften" ? el("button", { "data-do": "see", "aria-label": "Preview " + what, onclick: preview({ a: x.start, b: Math.min(x.end, x.start + 20) }, "As it will be in the finished film") }, "Preview") : null,
        el("button", { "data-do": "wrong", title: T.wrong.what, "aria-pressed": String(isWrong(x)), onclick: guard(async () => { const on = !isWrong(x); for (const i of x.ids) touched.add(i); await request("wrong", { ids: x.ids, on }); }) }, isWrong(x) ? T.wrong.was : T.wrong.it),
        byHand(x) ? el("button", { "data-do": "back", class: "plain link small", onclick: () => pick(x.ids, null) }, T.scenes.back) : null),
      options(x, what)) : null);
}
// Every kind in one scene, each with its own time; a click shows just that part
const kinds = x => el("div", { class: "kinds" }, x.parts.map(p => el("button", { "data-do": "kind-" + p.id, onclick: () => peekAt(p) }, el("span", {}, p.name, p.strength ? el("span", { class: "dim" }, ` (${S[p.strength]})`) : null),
  el("span", { class: "dim small num" }, clock(p.start), " · ", long(p.end - p.start), " · ", el("b", {}, p.on ? T.scenes.goes : veiled(p.way) ? (p.way.startsWith("blur") ? T.ways.blur : STATE[p.way]) : T.scenes.stays)), p.note ? el("span", { class: "small" }, p.note + ".") : null)));
function ownRow(m, on) {
  const what = tr(MINE[m.way]) + " at " + clock(m.a);
  return el("div", {}, face(m, (m.a + m.b) / 2, MINE[m.way], `${clock(m.a)} to ${clock(m.b)}`, what),
    el("button", { "data-do": "drop", "aria-label": tr("Delete") + " " + what, onclick: guard(() => change({ mine_drop: [m.id] })) }, "Delete"), on ? ownOpen(m, what) : null);
}
const ownOpen = (m, what) => el("div", { class: "open" }, m.way === "cut" ? el("div", { class: "dim small" }, T.own.joins[m.joined] || T.own.before) : null, el("div", { class: "row wrap" },
  el("button", { "data-do": "edit", "aria-label": T.own.edit + ": " + what, onclick: () => ownCut(film.settings.mine.find(x => x.id === m.id)) }, T.own.edit),
  el("button", { "data-do": "see", onclick: e => { const c = film.plan.cuts.find(c => c.ids.includes(m.id)); return preview(c ? { cut: c.id } : { a: Math.max(0, m.a - 2), b: Math.min(m.b, m.a + 20) }, "The finished join, exactly as it will be")(e); } }, m.way === "cut" ? "Preview join" : "Preview")));
function joinRow(x, on) {
  const c = x.join, [k, t] = grade(c), why = [...new Set(c.ids.map(i => (film.found.find(x => x.id === i) || { name: "Your own cut" }).name).map(tr))].join(", ");
  return el("div", {}, face(x, x.end + .3, el("span", { class: "grade " + k }, t), [clock(x.start), " · ", long(x.end - x.start)], "from before " + clock(x.start)),
    el("button", { "data-do": "see", onclick: preview({ cut: c.id }, "The finished join, exactly as it will be") }, "Preview join"),
    on ? el("div", { class: "open" }, el("div", { class: "small" }, why), el("div", { class: "dim small" }, c.a === 0 ? "Start of the film" : (c.clean ? "On camera cuts" : c.blend ? "Short blend inside a shot" : "Inside a shot") + `, ${c.fade >= .4 ? "slow" : "quick"} sound fade`), lineNote(c),
      el("div", { class: "row wrap" }, lineButton(c), el("button", { "data-do": "keep", "aria-label": `Keep the part at ${clock(x.start)}`, onclick: guard(() => change({ picks: Object.fromEntries(c.ids.map(i => [i, "keep"])), mine_drop: c.ids, ...(c.line ? { line_drop: [c.line] } : {}) })) }, "Keep this part"))) : null);
}
const stillSign = x => { const c = x.kind === "scene" && x.way !== "cut" && film.plan.cuts.find(c => Math.min(c.b / film.fps, x.end) - Math.max(c.a / film.fps, x.start) > .5); return c ? c.ids.join() : ""; };

// --- choosing one ---
function choose_(x, play = true) {
  const old = rowsNow().find(y => keyOf(y) === chosen); if (old && keyOf(x) !== chosen) look_(old);   // one that was left again has been looked at
  const again = chosen === keyOf(x), v = vid(); chosen = keyOf(x); rows(); inView();
  if (!play) return;
  if (again && !v.paused) return v.pause();
  if (x.join) return seek(x.start - about.app.lead.picture);
  peekAt(x);
}
function inView() { const e = $("#list .on"); if (e) e.scrollIntoView({ block: "nearest", behavior: calmly() }); }
function step(d) {
  const l = rowsNow(), i = l.findIndex(x => keyOf(x) === chosen), x = l[Math.max(0, Math.min(l.length - 1, i < 0 ? 0 : i + d))]; if (!x || i >= 0 && keyOf(x) === chosen) return;
  choose_(x); const b = $("#list .on .play"); if (b) b.focus({ preventScroll: true });
}
function pick(ids, v) { for (const i of ids) touched.add(i); change({ picks: Object.fromEntries(ids.map(i => [i, v])) }).catch(e => say(e.message)); }
function listKeys(e) {
  if (e.ctrlKey || e.metaKey || e.altKey || e.target.tagName === "SELECT") return;
  if (e.key === "ArrowDown") step(1); else if (e.key === "ArrowUp") step(-1); else return;
  e.preventDefault(); e.stopPropagation();
}

// --- a look at one scene as it is in the film, also where it is going to be cut ---
let peek = null;
async function peekAt(x) {
  if (clipMode) leaveClip();
  const as = x.mine || ["cut", "keep"].includes(x.way) || x.kind !== "scene", L = about.app.lead, from = Math.max(0, x.start - (heard(x) ? L.sound : L.picture)), to = x.end + L.after, v = vid();
  if (as && film.found.some(y => y.what === "flashing" && y.strength >= 2 && y.start < to + .5 && y.end > from - .5) && !await ask(T.flash.scene, T.flash.risk + "\n\n" + T.flash.care, T.flash.play, "Don’t play")) return;
  drop(); peek = as ? { a: from, b: to } : null; v.dark = false; v.currentTime = from; how(); v.play().catch(() => {});
}
function unpeek() { if (!peek) return; peek = null; how(); snap(); }
function peeking() {   // called while it plays
  const v = vid(); if (!peek || v.seeking) return; const t = v.currentTime;
  if (t >= peek.b) { if (t < peek.b + 1) v.pause(); unpeek(); } else if (t < peek.a - 1) unpeek();
}

// --- the one place for everything else about this film ---
function filmDialog() {
  dialog(el("h1", {}, T.film.head), el("div", { id: "side", class: "side" }), el("section", {}, el("h2", {}, T.film.todo), el("div", { class: "cards" }, deeds())), el("div", { class: "end" }, el("button", { onclick: close }, T.more.close)));
  side();
}
const deed = (t, hint, f) => el("button", { class: "deed", onclick: f }, el("b", {}, t), hint ? el("span", { class: "dim small" }, hint) : null);
const deeds = () => [
  film.found.length ? deed(T.review.open, T.review.hint, guard(async () => { close(); if (await leave()) reviewPage(); })) : null,
  film.again ? el("div", { class: "deed still" }, el("b", {}, film.again === "ask" ? T.again.line : T.again.done), el("div", { class: "row wrap" }, againButtons())) : null,
  film.of ? null : deed(T.summary.title, T.film.summary, summaryDialog),
  film.subtitles && !film.of ? deed(T.captions.save, T.captions.what, guard(() => saveBeside("subtitles", T.captions))) : null,
  film.of ? null : deed(T.kodi.save, T.kodi.what, guard(() => saveBeside("edl", T.kodi))),
  deed(T.film.second, about.app.provider === "none" ? T.film.off : name(about.app.provider), () => helperDialog()),
  deed("Scan again", "", guard(async () => { close(); if (await leave()) { stopPlayer(); before(); } })),
  deed(T.more.title, T.film.settings, guard(async () => { about = await api("about"); moreDialog(); })),
];
