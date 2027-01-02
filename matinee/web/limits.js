"use strict";
// What goes, in six rows: one choice in words for each, with what it means in this film. Details are one step further in.
// A limit counts from 0 (keep everything) to 4 (any hint goes), as in catalog.py.
const LEVELS = [0, 2, 3, 4];
const WORD_LEVELS = { 0: [], 2: ["fword", "slurs", "strong"], 3: ["fword", "slurs", "strong", "sexual", "deity", "mild"] };
const PLAINLY = ["threat", "substance", "body", "insult", "gentle", "custom"];   // the others are shown with a dash
const dashed = x => PLAINLY.includes(x.what) ? x.text : x.text.replace(/[\p{L}\p{N}*@#$!'’-]+/gu, w => w.length < 3 || /^(?:oh|my|the|god|what|in|you)$/i.test(w) && !/^god$/i.test(w) ? w : w[0] + "—" + (w.length > 3 ? w.at(-1) : ""));

let foundOf = null, foundBy;   // what was found, by kind; the same until the film's answer changes
function byKind() {
  if (foundOf === film.found) return foundBy;
  foundOf = film.found; foundBy = {};
  for (const x of film.found) (foundBy[x.what] ||= []).push(x);
  return foundBy;
}
const number = l => { const go = l.filter(x => x.on).length; return !l.length ? T.goes.none : T.goes.count(l.length, go); };
const sceneRows = () => {
  const by = {}; for (const [id, [g, n, d]] of Object.entries(about.catalog.scenes)) (by[g === "Themes" ? "More" : g] ||= []).push([id, n, d]);
  const senses = by.Senses || []; delete by.Senses;
  for (const x of senses) if (film.extras.includes(x[0]) && x[0] === "flashing") by.More.push(x);
  return ["Romance", "Violence", "Scary", "Substances", "More"].map(g => [g, T.goes.rows[g], by[g]]);
};

const opened = new Set();   // rows that were opened stay open
function limits() {
  const root = $("#limits"); if (!root || root.hidden) return;
  const s = film.settings, C = about.catalog, base = C.presets[s.base] || C.presets.little, by = byKind();
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  const as = v => !Object.keys(v.said).length && same(v.scenes, base.scenes) && same(v.words, base.words) ? s.base : "custom";
  const set = guard(ch => { const now = { ...film.settings, ...ch }; return change({ settings: { ...ch, ...(ch.scenes || ch.words || ch.said ? { preset: ch.preset || as(now) } : {}) } }); });
  const option = (v, t, now) => el("option", { value: v, selected: String(now) === String(v) }, t);
  const choice = (label, now, usual, f) => el("select", { "aria-label": T.goes.how(tr(label)), class: +now === 0 ? "" : "on", onchange: e => f(e.target.value === "base" ? "base" : +e.target.value) },
    now === "mixed" ? el("option", { value: "", selected: true, disabled: true }, T.goes.mixed) : null, now === 1 ? option(1, T.goes.extreme, 1) : null,
    usual ? option("base", T.goes.as(tr(base.name)), now) : null, LEVELS.map(n => option(n, T.goes.levels[n], now)));
  const fold = (id, head, l, pick, body) => el("div", { class: "what" + (opened.has(id) ? " open_" : "") },
    el("button", { class: "more_", "data-do": id, "aria-expanded": String(opened.has(id)), onclick: () => { opened.has(id) ? opened.delete(id) : opened.add(id); limits(); } }, el("span", {}, el("b", {}, head), el("span", { class: "dim small num" }, number(l)))), pick, opened.has(id) ? el("div", { class: "in" }, body()) : null);
  const own = (kind, label, hint) => { const i = el("input", { type: "text", placeholder: hint, "aria-label": label, onkeydown: e => { if (e.key !== "Enter" || !i.value.trim()) return; const w = i.value.trim().toLowerCase(), hits = () => film.found.some(x => kind === "own_scenes" ? x.what === "custom:" + w : x.what === "custom" && x.text); set({ [kind]: [...s[kind], w] }).then(() => { const again = $(`#limits [data-own=${kind}] input`); if (again) again.focus(); if (!hits()) say(`Nothing like “${w}” was found in this film.`, true); }); } });
    return el("div", { "data-own": kind, style: { marginTop: "8px" } }, i, el("div", { class: "tags" }, s[kind].map(w => el("button", { raw: true, title: "Remove from the list", onclick: () => set({ [kind]: s[kind].filter(x => x !== w) }) }, w + " ✕")))); };
  const rest = (id, l, draw) => l.length ? el("details", { class: "fold", open: opened.has("none" + id), ontoggle: e => e.target.open ? opened.add("none" + id) : opened.delete("none" + id) }, el("summary", {}, T.goes.not(l.length)), l.map(draw)) : null;

  // Words: groups, and under each the words that are really said
  const wordsNow = () => { const on = Object.keys(C.words).filter(k => s.words[k]), is = Object.values(WORD_LEVELS).findIndex(l => same([...l].sort(), [...on].sort()));
    const fits = v => spoken.every(x => x.on === (v === 4 || x.what === "custom" || WORD_LEVELS[v].includes(x.what)));   // judged by what is in this film
    return !Object.keys(s.said).length && (on.length === Object.keys(C.words).length ? 4 : is >= 0 ? String(LEVELS[is]) : same(s.words, base.words) ? "base" : null) || (spoken.length ? LEVELS.slice().reverse().find(fits) ?? "mixed" : "mixed"); };
  const wordsTo = v => set({ said: {}, words: v === "base" ? { ...base.words } : Object.fromEntries(Object.keys(C.words).map(k => [k, v === 4 || WORD_LEVELS[v].includes(k)])) });
  const group = ([k, [n, ex]]) => {
    const l = by[k] || [], each = new Map(); for (const x of l) { const e = each.get(x.key) || each.set(x.key, { x, n: 0 }).get(x.key); e.n++; }
    const goes = key => key in s.said ? s.said[key] : k === "custom" || !!s.words[k], some = [...each.keys()].map(goes), mixed = some.includes(true) && some.includes(false), on = some.length ? some.every(Boolean) : !!s.words[k];
    const box = el("input", { type: "checkbox", checked: on, onchange: e => set({ ...(k === "custom" ? {} : { words: { ...s.words, [k]: e.target.checked } }), said: { ...Object.fromEntries(Object.entries(s.said).filter(([w]) => !each.has(w))), ...(k === "custom" && !e.target.checked ? Object.fromEntries([...each.keys()].map(w => [w, false])) : {}) } }) }); box.indeterminate = mixed;
    return el("div", { class: "group" }, el("label", { class: "tick" }, box, el("span", {}, n, l.length ? el("span", { class: "dim small num" }, " ", number(l)) : el("span", { class: "dim small" }, " ", (film.own_words_known && C.examples[film.language] || {})[k] || ex))),
      each.size ? el("div", { class: "said" }, [...each].sort((a, b) => b[1].n - a[1].n).map(([key, { x, n }]) => el("label", {}, el("input", { type: "checkbox", checked: goes(key), onchange: e => { const said = { ...s.said, [key]: e.target.checked }; if (e.target.checked === (k === "custom" || !!s.words[k])) delete said[key]; set({ said }); } }), el("span", { raw: true }, dashed(x)), el("span", { class: "dim num" }, T.goes.times(n))))) : null);
  };
  const W = [...(by.custom ? [["custom", [T.goes.own, ""]]] : []), ...Object.entries(C.words)], spoken = W.flatMap(([k]) => by[k] || []);
  const language = fold("words", T.goes.rows.words, spoken, choice(T.goes.rows.words, wordsNow(), true, wordsTo), () => [
    W.filter(([k]) => by[k]).map(group), rest("words", W.filter(([k]) => !by[k]), group),
    field("Your own words or phrases (* matches any ending)", own("own_words", "Add a word", "Type one and press Enter")),
    field("How to remove words", el("select", { onchange: e => set({ word_way: e.target.value }) }, [["lift", LIFT.way], ["cut", "Cut the moment out"]].map(([v, t]) => option(v, t, s.word_way)))),
    s.word_way === "cut" || !s.words.deity && !s.words.mild ? null : field(T.half.ask, el("select", { onchange: e => set({ phrase_way: e.target.value }) }, [["all", T.half.all], ["half", T.half.half]].map(([v, t]) => option(v, t, s.phrase_way))))]);

  const kind = ([id, n, d]) => el("div", { class: "kind", title: d }, el("div", {}, n, el("div", { class: "dim small num" }, number(by[id] || []), s.scenes[id] && !film.reviewed && (s.scenes[id] === 4 || C.blind.includes(id)) ? [" · ", T.goes.second] : "")), choice(n, s.scenes[id], false, v => set({ scenes: { ...s.scenes, [id]: v } })));
  const film_ = items => { const l = items.flatMap(([id]) => by[id] || []).filter(x => !s.picks[x.id]); return l.length ? LEVELS.slice().reverse().find(v => l.every(x => x.on === (v > 0 && x.strength > 4 - v))) ?? "mixed" : "mixed"; };
  const row = ([g, head, items]) => {
    const vals = [...new Set(items.map(([id]) => s.scenes[id]))], now = vals.length === 1 ? vals[0] : items.every(([id]) => s.scenes[id] === base.scenes[id]) ? "base" : film_(items);
    return fold(g, head, items.flatMap(([id]) => by[id] || []), choice(head, now, true, v => set({ scenes: { ...s.scenes, ...Object.fromEntries(items.map(([id]) => [id, v === "base" ? base.scenes[id] : v])) } })),
      () => [items.filter(([id]) => by[id]).map(kind), g === "More" && film.extras.includes("flashing") ? flashWay(s, set) : null, rest(g, items.filter(([id]) => !by[id]), kind)]);
  };
  const loud = film.extras.includes("loud") && C.scenes.loud, open = new Set([...root.querySelectorAll("details[data-g][open]")].map(d => d.dataset.g));
  rebuild(root, () => root.replaceChildren(...[el("h2", {}, "Who is watching?"),
    el("div", { class: "chips" }, Object.entries(C.presets).map(([k, p]) => el("button", { "aria-pressed": String(s.preset === k), onclick: () => set({ preset: k, base: k, scenes: p.scenes, words: p.words, said: {} }) }, p.name))),
    el("p", { class: "dim small" }, s.preset === "custom" ? [T.goes.changed(tr(base.name)), " ", el("button", { class: "plain link small", onclick: () => set({ preset: s.base, scenes: base.scenes, words: base.words, said: {} }) }, T.goes.back(tr(base.name)))] : base.note),
    el("h2", { class: "part" }, T.goes.sound), language, loud ? fold("loud", loud[1], by.loud || [], choice(loud[1], s.scenes.loud, false, v => set({ scenes: { ...s.scenes, loud: v } })), () => el("p", { class: "dim small" }, loud[2])) : null,
    el("h2", { class: "part" }, T.goes.picture), sceneRows().map(row),
    film.extras.includes("fears") ? scaredOf(s, set, open) : null,
    el("section", {}, el("h2", {}, "Something else"), el("p", { class: "dim small", style: { margin: "4px 0 0" } }, "Describe anything you can see, like “clowns” or “a dentist”."), own("own_scenes", "Describe something to remove", "Type it and press Enter")),
    el("section", {}, el("button", { onclick: guard(async () => { await settled(); about.app = (await api("usual", { id: film.id })).app; later(T.goes.saved); }) }, T.goes.save), el("p", { class: "dim small", style: { marginTop: "6px" } }, T.goes.saving))].flat(3).filter(Boolean)));
}

// --- how much is played before and after a scene ---
function leadSliders() {
  const one = (k, label) => { const out = el("output", { class: "num" }), v = about.app.lead[k], text = n => T.lead.sec(+n); out.textContent = text(v);
    return el("label", { class: "before" }, el("span", {}, label), el("input", { type: "range", min: 0, max: 10, step: 1, value: v, "aria-valuetext": text(v),
      oninput: e => { out.textContent = text(e.target.value); e.target.setAttribute("aria-valuetext", text(e.target.value)); about.app.lead[k] = +e.target.value; },
      onchange: guard(async () => { await api("lead", about.app.lead); }) }), out); };
  return [one("picture", T.lead.picture), one("sound", T.lead.sound), one("after", T.lead.after)];
}
