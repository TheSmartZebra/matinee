"use strict";
// Small helpers every page of Matinee uses: the window, and the pages for a phone or a TV at home.
const $ = (s, r = document) => r.querySelector(s);
// --- other languages: the same lookup as in languages.py ---
const WORDS = new Map(Object.entries(typeof LANGUAGE === "undefined" ? {} : LANGUAGE.words)), HOLE = /\{([#~]?)(\d)\}/g, KNOWN = new Map();
const quote = s => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const SHAPES = [...WORDS].filter(([k]) => k.search(HOLE) >= 0).map(([k, v]) => {
  let out = "", at = 0; const holes = [];
  for (const m of k.matchAll(HOLE)) { out += quote(k.slice(at, m.index)) + (m[1] === "#" ? "([\\d.,:]+)" : "(.+?)"); holes.push([m[2], m[1] === "~" || k[m.index - 1] !== "“"]); at = m.index + m[0].length; }
  return [new RegExp("^" + out + quote(k.slice(at)) + "$", "s"), holes, k.replace(HOLE, "").length, v];
}).sort((a, b) => b[2] - a[2]);
function tr(s) {
  if (!WORDS.size || typeof s !== "string" || !/[A-Za-z]/.test(s)) return s;
  if (!KNOWN.has(s)) { if (KNOWN.size > 4000) KNOWN.clear(); const t = s.trim(), at = s.indexOf(t); const d = s.slice(0, at) + (inWords(t) || t) + s.slice(at + t.length); KNOWN.set(s, d); if (d !== s) KNOWN.set(d, d); }   // once is enough
  return KNOWN.get(s);
}
function inWords(t) {
  if (t.includes("\n")) return t.split("\n").map(tr).join("\n");
  t = t.replaceAll("'", "’"); if (WORDS.has(t)) return WORDS.get(t);
  for (const [rx, holes, n, v] of SHAPES) {
    const m = (n > 8 || t.length < 60) && rx.exec(t); if (!m) continue;
    const got = {}; holes.forEach(([n, deep], i) => { got[n] = deep ? tr(m[i + 1]) : m[i + 1]; });
    return v.replace(HOLE, (_, k, n) => got[n]);
  }
  const big = t[0].toUpperCase() + t.slice(1);
  if (big !== t && WORDS.has(big)) { const v = WORDS.get(big); return v[0].toLowerCase() + v.slice(1); }
  for (const cut of [/(?<=[.!?]) +/, /(?<=[,;]) +/]) { const l = t.split(cut); if (l.length > 1) return l.map(tr).join(" "); }
  return t.length > 1 && ".,;:".includes(t.at(-1)) ? tr(t.slice(0, -1)) + t.at(-1) : null;
}
// Text that is set later is caught here, before it is painted. What comes from a film, or is a name, stands in an element marked raw.
if (WORDS.size) {
  const own = n => !(n.nodeType === 1 ? n : n.parentElement)?.closest("[data-raw],script,style"), SAID = ["title", "aria-label", "aria-valuetext", "placeholder", "alt"];
  const text = n => { if (own(n)) { const t = tr(n.data); if (t !== n.data) n.data = t; } };
  const said = (n, k) => { const v = n.getAttribute(k), t = v && own(n) ? tr(v) : v; if (t !== v) n.setAttribute(k, t); };
  const all = n => { if (n.nodeType === 3) return text(n); if (n.nodeType !== 1) return; for (const k of SAID) said(n, k); n.childNodes.forEach(all); };
  new MutationObserver(l => { for (const m of l) m.type === "childList" ? m.addedNodes.forEach(all) : m.type === "attributes" ? said(m.target, m.attributeName) : text(m.target); })
    .observe(document.documentElement, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: SAID });
}
// All text from films and folders goes in as text, never as HTML.
function el(tag, props, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "raw") e.dataset.raw = "";
    else if (k === "class") e.className = v;
    else if (k === "style") Object.assign(e.style, v);
    else if (k in e && k !== "list" && !k.startsWith("aria")) e[k] = k === "title" || k === "placeholder" || k === "alt" ? tr(v) : v;
    else e.setAttribute(k, k === "aria-label" ? tr(v) : v);
  }
  e.append(...kids.flat(9).filter(k => k != null && k !== false).map(k => props && props.raw ? k : tr(k)));
  return e;
}
const pl = (n, one, many) => `${n} ${n === 1 ? one : many}`;
// Lists are rebuilt after each change; the keyboard's place in them must survive that.
function rebuild(root, make) {
  const all = () => [...root.querySelectorAll("button,input,select,summary")], who = e => e.tagName + (e.getAttribute("aria-label") || e.closest("label")?.textContent || e.textContent);
  const was = all(), i = was.indexOf(document.activeElement), id = i < 0 ? "" : who(was[i]), top = root.scrollTop;
  make(); root.scrollTop = top;
  if (i >= 0) { const l = all(); (l.find(e => who(e) === id) || l[Math.min(i, l.length - 1)] || root).focus({ preventScroll: true }); }
}
const clock = s => { s = Math.max(0, s); const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, x = Math.floor(s) % 60; return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(x).padStart(2, "0"); };
const long = s => { const m = Math.round(s / 60); return s < 120 ? Math.round(s) + " sec" : m < 60 ? m + " min" : Math.floor(m / 60) + " h " + (m % 60) + " min"; };
// The same few seconds often count as several things; they are one decision, so one row.
// Kinds that the server found to be one scene ("scene") are always together, whatever becomes of each.
const together = pick => (x, i, all) => x.scene ? all.some(y => y.scene === x.scene && pick(y)) : pick(x);
function moments(l) {
  const out = [], by = new Map();
  for (const x of l) {
    const m = x.scene && by.get(x.scene) || x.kind === "scene" && out.slice(-6).find(m => m.kind === "scene" && m.by === x.by && !(x.scene && m.scene) && Math.min(m.end, x.end) - Math.max(m.start, x.start) > .6 * (Math.max(m.end, x.end) - Math.min(m.start, x.start)));
    if (!m) { const n = { ...x, ids: [x.id], names: [[x.name, x.strength]], parts: [x] }; out.push(n); if (x.scene) by.set(x.scene, n); continue; }
    if (x.scene && !m.scene) { m.scene = x.scene; by.set(x.scene, m); }
    if (x.on && !m.on) { m.on = true; m.way = x.way; }
    m.unsure = m.unsure && x.unsure; m.sure = Math.max(m.sure, x.sure); m.parts.push(x); m.ids.push(x.id); m.start = Math.min(m.start, x.start); m.end = Math.max(m.end, x.end);
    if (x.note && !m.note.includes(x.note)) m.note = (m.note ? m.note.replace(/\.$/, "") + "; " : "") + x.note;
    if (!m.names.some(n => n[0] === x.name)) m.names.push([x.name, x.strength]);
  }
  return out;
}

// Flashing lights: nothing moves before the person has read this and said yes
const times = l => l.slice(0, 8).map(x => clock(x.start)).join(", ") + (l.length > 8 ? ` and ${l.length - 8} more` : "");
function flashGate(title, lines, yes, then) {
  const gate = el("div", { class: "gate", role: "alertdialog", "aria-label": title }, el("b", {}, title), lines.map(t => el("p", {}, t)), el("button", { onclick: () => { gate.remove(); then(); } }, yes));
  return gate;
}
