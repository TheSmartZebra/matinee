"use strict";
// Every change of limits and choices goes through here. What is asked for shows at once; while the server works on one
// change, the next ones are gathered into a single one, so that a slider moved quickly never leaves a queue behind.
let waiting_ = null, sending = null;

function both(a, b) {   // two changes, one after the other, as one
  if (!a) return b;
  const out = { ...a, ...b, settings: { ...a.settings, ...b.settings }, picks: { ...a.picks, ...b.picks } };
  for (const k of ["mine", "line"]) {
    const gone = b[k + "_drop"] || [];
    out[k + "_drop"] = [...a[k + "_drop"] || [], ...gone]; out[k + "_add"] = [...(a[k + "_add"] || []).filter(x => !gone.includes(x.id)), ...b[k + "_add"] || []];
  }
  return out;
}
function foresee(s, c) {   // the settings as the server will have them
  const picks = { ...s.picks, ...c.picks }; for (const k in picks) if (!picks[k]) delete picks[k];
  const lines = [...(s.lines || []).filter(x => !(c.line_drop || []).includes(x.id)), ...c.line_add || []];
  return { ...s, lines, ...c.settings, picks, mine: [...s.mine.filter(m => !(c.mine_drop || []).includes(m.id)), ...c.mine_add || []] };
}
// What was touched looks changed at once; times, joins and the rest follow with the answer
function touch(f, c) {
  const p = c.picks || {}, found = f.found && Object.values(p).some(Boolean) ? f.found.map(x => p[x.id] ? { ...x, way: p[x.id] === "remove" ? "cut" : p[x.id], on: p[x.id] === "remove" } : x) : f.found;
  return { ...f, settings: foresee(f.settings, c), found };
}
// Resolves once the change is in the film and on the screen. Changes asked for meanwhile finish together with it.
function change(c, known) {
  if (!known) remember(Object.keys(c).join() + Object.keys(c.settings || {}).join() + Object.keys(c.picks || {}).join());
  waiting_ = both(waiting_, c);
  film = touch(film, c);
  lists(); limits(); faces();
  if (!sending) sending = (async () => {
    const id = film.id;
    try {
      while (waiting_) {
        const now = waiting_; waiting_ = null;
        const next = await api("settings", { id, ...now });
        if (!film || film.id !== id) { waiting_ = null; return; }
        film = waiting_ ? touch(next, waiting_) : next;   // more is on its way: that stays in sight
        if (!waiting_) changed();
      }
    } catch (e) {   // the screen must not go on showing what didn't work
      waiting_ = null;
      try { const was = await api("movie?id=" + id); if (film && film.id === id) { film = was; changed(); } } catch { /* said below */ }
      throw e;
    } finally { sending = null; }
  })();
  return sending;
}
function changed() {
  if (!$("#sum")) return;   // another page: it draws itself
  if (clipMode) { clipMode = "This preview is from before your last change."; how(); }
  faces(); limits(); results(); snap(); loadCues().catch(e => say(e.message));
}

// --- undo and redo: many steps, kept while the film is open ---
let past = [], ahead = [], last_ = ["", 0], undoFor = "";
function remember(what) {   // before something is changed; what: dragging one slider is one step
  if (undoFor !== film.id) { undoFor = film.id; past = []; ahead = []; }
  const now = performance.now(), on = what === last_[0] && now - last_[1] < 700 && !ahead.length; last_ = [what, now];
  if (!on) { past.push(film.settings); if (past.length > 300) past.shift(); }
  ahead = []; undoButtons();
}
function between(now, then) {   // the change that leads from one to the other
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b), c = { settings: {}, picks: {} };
  for (const k of Object.keys(then)) if (!["picks", "mine", "lines", "extras", "quality"].includes(k) && !same(now[k], then[k])) c.settings[k] = then[k];
  for (const k of new Set([...Object.keys(now.picks), ...Object.keys(then.picks)])) if (now.picks[k] !== then.picks[k]) c.picks[k] = then.picks[k] || null;
  for (const k of ["mine", "lines"]) {
    const a = now[k] || [], b = then[k] || [], n = k === "mine" ? k : "line";
    c[n + "_drop"] = a.filter(x => !b.some(y => same(x, y))).map(x => x.id); c[n + "_add"] = b.filter(x => !a.some(y => same(x, y)));
  }
  return c;
}
function travel(from, to, said) {
  if (undoFor !== film.id || !from.length) return;
  const then = from.pop(), c = between(film.settings, then); to.push(film.settings); last_ = ["", 0]; undoButtons(); tell(said);
  for (const i of Object.keys(c.picks)) touched.add(i);
  change(c, true).catch(e => say(e.message));
}
const undo = () => travel(past, ahead, T.keys.undone), redo = () => travel(ahead, past, T.keys.redone);
function undoButtons() { const on = film && undoFor === film.id; $("#undo").disabled = !on || !past.length; $("#redo").disabled = !on || !ahead.length; }
