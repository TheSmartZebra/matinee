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
  return { ...s, ...c.settings, picks, mine: [...s.mine.filter(m => !(c.mine_drop || []).includes(m.id)), ...c.mine_add || []] };
}
// What was touched looks changed at once; times, joins and the rest follow with the answer
function touch(f, c) {
  const p = c.picks || {}, found = f.found && Object.values(p).some(Boolean) ? f.found.map(x => p[x.id] ? { ...x, way: p[x.id] === "remove" ? "cut" : p[x.id], on: p[x.id] === "remove" } : x) : f.found;
  return { ...f, settings: foresee(f.settings, c), found };
}
// Resolves once the change is in the film and on the screen. Changes asked for meanwhile finish together with it.
function change(c) {
  waiting_ = both(waiting_, c);
  film = touch(film, c);
  lists();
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
