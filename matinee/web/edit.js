"use strict";
// Every change of limits and choices goes through here. What is asked for shows at once. Each film has its own line of changes:
// they are sent in order, one request at a time, and those that gather meanwhile go together in the next one. Whoever leaves
// the film waits for its line. A change that could not be saved is said, and the page shows again what is really saved.
const lines_ = new Map();   // film id → {todo: changes not sent yet, now: those on their way, base: the film as last answered, busy}
const NAMED = { own_words: null, own_scenes: null, fears: null, extras: null, mine: "id", lines: "id", boxes: "at" }, EACH = ["scenes", "words", "said", "picks"];   // as in app.py
const equal = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// --- settings as single choices, each with its place ---
function spots(s) {
  const out = new Map(), put = (at, v) => out.set(JSON.stringify(at), v);
  for (const [k, v] of Object.entries(s)) {
    if (EACH.includes(k)) for (const i in v) put([k, i], v[i]);
    else if (k in NAMED) for (const x of v || []) put([k, NAMED[k] ? String(x[NAMED[k]]) : x], NAMED[k] ? x : true);
    else put([k], v);
  }
  return out;
}
const limitsOf = s => ({ scenes: s.scenes, words: s.words, said: s.said });
function steps(from, to) {   // what leads from one state to the other: [{at, was, to}]
  const a = spots(from), b = spots(to);
  return [...new Set([...a.keys(), ...b.keys()])].filter(k => !equal(a.get(k), b.get(k))).map(k => ({ at: JSON.parse(k), was: a.get(k) ?? null, to: b.get(k) ?? null }));
}
function stepped(s, todo) {   // the settings as the server will have them; "was" marks an undo, as there
  s = structuredClone(s);
  for (const { at: [k, i], to, was } of todo) {
    if (was !== undefined && !equal(spots({ [k]: s[k] }).get(JSON.stringify(i === undefined ? [k] : [k, i])) ?? null, was)) continue;
    if (EACH.includes(k)) { if (to === null) delete s[k][i]; else s[k][i] = to; }
    else if (k in NAMED) { const n = NAMED[k]; s[k] = (s[k] || []).filter(x => (n ? String(x[n]) : x) !== i && !(k === "lines" && to && x.a < to.b && x.b > to.a)); if (to) s[k].push(n ? to : i); }
    else s[k] = to;
  }
  return s;
}
// What was touched looks changed at once; times, joins and the rest follow with the answer
function touch(f, todo) {
  const p = {}; for (const { at, to } of todo) if (at[0] === "picks") p[at[1]] = to;
  const found = f.found && Object.values(p).some(Boolean) ? f.found.map(x => p[x.id] ? { ...x, way: p[x.id] === "remove" ? "cut" : p[x.id], on: p[x.id] === "remove" } : x) : f.found;
  return { ...f, settings: stepped(f.settings, todo), found };
}

// --- the line ---
const planned = l => l.todo.flatMap(t => t.steps || []);
function inLine(task) {   // task: {steps} or {go: a request that has to keep its place among them}; resolves with the answer
  const id = film.id; let l = lines_.get(id); if (!l) lines_.set(id, l = { todo: [], now: [], base: film, busy: null });
  const answer = new Promise((yes, no) => l.todo.push({ ...task, yes, no }));
  if (!l.busy) { l.busy = run(id, l); l.busy.catch(() => {}); }   // whoever asked hears of it
  return answer;
}
async function run(id, l) {
  let wrong = null;
  const show_ = () => { if (!film || film.id !== id) return; const more = planned(l); film = more.length ? touch(l.base, more) : l.base; if (!more.length || wrong) changed(); };
  await null;   // what is asked for in the same moment goes together
  while (l.todo.length) {
    l.now = [l.todo.shift()]; if (l.now[0].steps && !l.now[0].alone) while (l.todo[0]?.steps && !l.todo[0].alone) l.now.push(l.todo.shift());
    const now = l.now;
    try {
      const got = await (now[0].go ? now[0].go() : api("settings", { id, steps: now.flatMap(t => t.steps) }));
      if (got && got.id === id && got.settings) l.base = got, show_();
      l.now = []; for (const t of now) t.yes(got);
    } catch (e) {
      if (now.length > 1) { l.now = []; l.todo.unshift(...now.map(t => ({ ...t, alone: true }))); continue; }   // one of them was refused: that is no reason to lose the others
      // the page must not go on showing what isn't saved
      wrong = e; try { l.base = await api("movie?id=" + id); } catch { /* the last answer is the best there is */ }
      l.now = []; show_(); for (const t of now) t.no(e);
    }
  }
  lines_.delete(id);
  if (wrong) throw wrong;
}
// Resolves once everything is saved; fails if something could not be
async function settled() {
  if (look_.now) look_.now();
  let wrong = null;
  while (lines_.size) for (const l of [...lines_.values()]) await l.busy.catch(e => { wrong = e; });
  if (wrong) throw wrong;
}
// Before the film is left, or something is made of it: nothing half done stays behind. False: the person wants to stay.
async function leave() {
  if (film && mark && unsaved()) { if (!await ask(T.own.open, T.own.openWhat, T.own.without, T.own.stay)) return false; ownEnd(); }
  const wait = setTimeout(() => tell(T.save.wait), 300);
  try { await settled(); } finally { clearTimeout(wait); }
  return true;
}
// A window that is closed meanwhile: it asks first, and what wasn't sent yet goes out with the last breath
addEventListener("beforeunload", e => { if (lines_.size || film && mark && unsaved()) e.preventDefault(); });
addEventListener("pagehide", () => { for (const [id, l] of lines_) { const more = planned(l); l.todo = []; if (more.length) fetch("/api/settings", { method: "POST", keepalive: true, headers: { "x-matinee": key, "content-type": "application/json" }, body: JSON.stringify({ id, steps: more }) }).catch(() => {}); } });

// Resolves once the change is in the film and on the screen. c: {settings, picks, mine_add, mine_drop, line_add, line_drop}
function change(c, quiet) {
  const s = film.settings, without = (l, gone) => (l || []).filter(x => !(gone || []).includes(x.id));
  const picks = { ...s.picks, ...c.picks }; for (const k in picks) if (!picks[k]) delete picks[k];
  const fresh = c.line_add || [], lines = [...without(s.lines, c.line_drop).filter(x => !fresh.some(y => y.a < x.b && y.b > x.a)), ...fresh];
  const todo = steps(s, { ...s, lines, ...c.settings, picks, mine: [...without(s.mine, c.mine_drop), ...c.mine_add || []] });
  const step = quiet || !todo.length ? null : remember(todo, limitsOf(s), Object.keys(c).join() + Object.keys(c.settings || {}).join() + Object.keys(c.picks || {}).join());
  return send(todo.map(({ at, to }) => ({ at, to, ...(at[0] === "preset" ? { like: limitsOf({ ...s, ...c.settings }) } : {}) })), () => forget(step));
}
function send(todo, failed) {
  if (!todo.length) return lines_.get(film.id)?.busy || Promise.resolve();
  const answer = inLine({ steps: todo });
  film = touch(film, todo);
  if ($("#sum")) { lists(); limits(); faces(); }   // Quick review draws itself
  return answer.catch(e => { failed(); throw new Error(T.save.not(e.message)); });
}
// The other requests that change something: in the same line, and undone like the rest
async function request(path, body) {
  const id = film.id, was = limitsOf(film.settings), got = await inLine({ go: () => api(path, { id, ...body }) });
  if (got.did && got.did.length && film && film.id === id) remember(got.did, was, path);
  return got;
}
// The film as it stands on the server now, once what is on its way has arrived there
const fresh = () => inLine({ go: () => api("movie?id=" + film.id) });
function changed() {
  if (!$("#sum")) return;   // another page: it draws itself
  if (clipMode) { clipMode = "This preview is from before your last change."; how(); }
  faces(); limits(); results(); snap(); loadCues().catch(e => say(e.message));
}

// --- undo and redo: many steps, kept while the film is open. Each holds only what was changed in this window ---
let past = [], ahead = [], last_ = ["", 0], undoFor = "";
function remember(todo, before, what) {   // what: dragging one slider is one step
  if (undoFore()) { past = []; ahead = []; }
  const now = performance.now(), on = what === last_[0] && now - last_[1] < 700 && !ahead.length && past.length; last_ = [what, now];
  const after = limitsOf(stepped(film.settings, todo.map(({ at, to }) => ({ at, to }))));
  let step = past.at(-1);
  if (on) { for (const x of todo) { const y = step.steps.find(y => equal(y.at, x.at)); if (y) y.to = x.to; else step.steps.push({ ...x }); } step.after = after; step.times++; }
  else { past.push(step = { steps: todo.map(x => ({ ...x })), before, after, times: 1 }); if (past.length > 300) past.shift(); }
  ahead = []; undoButtons(); return step;
}
const undoFore = () => { const other = undoFor !== film.id; undoFor = film.id; return other; };
function forget(step) { if (!step || --step.times) return; past = past.filter(x => x !== step); ahead = ahead.filter(x => x !== step); if (film) undoButtons(); }
async function travel(from, to, said, back_) {
  if (!film || undoFor !== film.id || !from.length) return;
  const step = from.pop(); to.push(step); last_ = ["", 0]; undoButtons(); tell(said);
  const home_ = () => { const i = to.indexOf(step); if (i >= 0) { to.splice(i, 1); from.push(step); } if (film) undoButtons(); };
  try {
    if (step.again) { await (back_ ? againBack() : againDo()); return; }
    const todo = step.steps.map(x => ({ at: x.at, was: back_ ? x.to : x.was, to: back_ ? x.was : x.to, ...(x.at[0] === "preset" ? { like: back_ ? step.before : step.after } : {}) }));
    for (const x of todo) if (x.at[0] === "picks") touched.add(x.at[1]);
    const got = await send(todo, home_);
    if (got && got.left) say(T.save.elsewhere, true);   // chosen anew in another window or on a phone
  } catch (e) { if (step.again) home_(); say(e.message); }
}
const undo = () => travel(past, ahead, T.keys.undone, true), redo = () => travel(ahead, past, T.keys.redone, false);
function undoButtons() { const on = film && undoFor === film.id; $("#undo").disabled = !on || !past.length; $("#redo").disabled = !on || !ahead.length; }

// --- a film from an older version: its scenes can be judged once more, if the person wants that ---
async function againAsk() {
  const id = film.id, d = dialog(el("h1", {}, T.again.ask), el("p", { role: "status" }, T.again.looking), el("div", { class: "bar going" }, el("i")), el("div", { class: "end" }, el("button", { onclick: close }, "Cancel")));
  let c; try { await settled(); c = await api("again", { id }); } catch (e) { if (d.open) close(); throw e; }
  if (!d.open || !film || film.id !== id || !d.querySelector(".going")) return;
  dialog(el("h1", {}, T.again.ask), againFacts(c), el("p", {}, T.again.stays), el("p", { class: "dim small" }, T.again.undo),
    el("div", { class: "end" }, el("button", { onclick: close }, T.again.no), el("button", { class: "go", onclick: guard(async e => { e.currentTarget.disabled = true; try { await againDo(); past.push({ again: true }); ahead = []; undoButtons(); } finally { close(); } }) }, T.again.yes)));
}
function againFacts(c) {
  const [f, g] = c.finds, more = Math.round(c.keep[1] - c.keep[0]);
  return [el("p", {}, g < f ? T.again.fewer(f - g, f) : g > f ? T.again.extra(g - f, f) : T.again.same), el("p", {}, Math.abs(more) < 1 ? T.again.even : more > 0 ? T.again.longer(long(more)) : T.again.shorter(long(-more)))];
}
async function againTurn(how_) {
  if (undoFore()) { past = []; ahead = []; }
  const id = film.id, got = await inLine({ go: () => api("again", { id, do: how_ }) });
  if (film && film.id === id) { touched.clear(); sortedFor = null; changed(); }
  return got;
}
const againDo = () => againTurn("yes"), againBack = () => againTurn("back");
function againLine() {   // one calm line under the film; put away, it is still behind "More"
  const box = $("#again"); if (!box) return;
  const now = film.again && film.hidden !== film.again ? film.again : ""; box.hidden = !now; if (!now) return box.replaceChildren();
  const hide = guard(async () => { await request("again", { do: "hide", what: now }); againLine(); });
  box.replaceChildren(el("span", {}, now === "ask" ? T.again.line : T.again.done), ...againButtons(), el("button", { class: "plain", "aria-label": T.again.hide, title: T.again.hide, onclick: hide }, "✕"));
}
const againButtons = () => film.again === "ask" ? [el("button", { onclick: guard(againAsk) }, T.again.see)] : film.again === "done" ? [el("button", { onclick: guard(async () => { const i = past.findIndex(x => x.again); await againBack(); if ($("#dlg").open) close(); if (i >= 0) past.splice(i, 1); undoButtons(); }) }, T.again.back)] : [];
