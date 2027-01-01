"use strict";
// Small helpers every page of Matinee uses: the window, and the pages for a phone or a TV at home.
const $ = (s, r = document) => r.querySelector(s);
// All text from films and folders goes in as text, never as HTML.
function el(tag, props, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "class") e.className = v;
    else if (k === "style") Object.assign(e.style, v);
    else if (k in e && k !== "list" && !k.startsWith("aria")) e[k] = v;
    else e.setAttribute(k, v);
  }
  e.append(...kids.flat(9).filter(k => k != null && k !== false));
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
function moments(l) {
  const out = [];
  for (const x of l) {
    const m = x.kind === "scene" && out.slice(-6).find(m => m.kind === "scene" && m.by === x.by && Math.min(m.end, x.end) - Math.max(m.start, x.start) > .6 * (Math.max(m.end, x.end) - Math.min(m.start, x.start)));
    if (!m) { out.push({ ...x, ids: [x.id], names: [[x.name, x.strength]] }); continue; }
    m.ids.push(x.id); m.start = Math.min(m.start, x.start); m.end = Math.max(m.end, x.end);
    if (x.note && !m.note.includes(x.note)) m.note = (m.note ? m.note.replace(/\.$/, "") + "; " : "") + x.note;
    if (!m.names.some(n => n[0] === x.name)) m.names.push([x.name, x.strength]);
  }
  return out;
}
