"use strict";
// Scenes that stay but are made easier to bear: how "Watch edited" shows them, and the choices in the list.
const DARK = .8, PALE = .55, MOST_SOFT = .355, BLUR = 1 / 10;   // the same numbers as in the finished film

// --- while it plays ---
function share(v, i) {   // how much of its effect a stretch has at frame i, as in the finished film
  if (i >= v.a && i < v.b) return 1;
  const x = i < v.a ? (i - v.a + v.rise + 1) / (v.rise + 1) : (v.b + v.fall - i) / (v.fall + 1);
  return x > 0 && x < 1 ? .5 - .5 * Math.cos(Math.PI * x) : 0;
}
// Where a line is heard without its scene, the other picture lies over the player. It comes a little early and goes a little late.
function stand(v, t) {
  const f = film && film.fps, l = film && film.plan ? film.plan.covers : [], now = t < 0 ? null : l.find(c => t > c.a / f - .06 && t < c.b / f + .02), soon = t < 0 ? null : now || l.find(c => c.a / f > t && c.a / f < t + 12);
  const s = v.stand ||= {}, c = now || v.seeking && s.on || null;
  if (soon && s.of !== soon.id + soon.from) {
    if (s.box) s.box.remove();
    const back = soon.from / f, more = TWO ? el("video", { src: media("proxy.mp4"), muted: true, preload: "auto", tabIndex: -1 }) : null;
    Object.assign(s, { of: soon.id + soon.from, back, video: more, box: el("div", { class: "stand" }, el("img", { src: still((soon.from + soon.n / 2) / f), alt: "" }), more) });
    if (more) { more.currentTime = back; more.playbackRate = Math.max(.25, soon.n / (soon.b - soon.a)); }
    v.parentNode.append(s.box);
  }
  s.on = c; if (!s.box) return;
  const show = !!c && +v.style.opacity > .05; s.box.style.display = show ? "block" : "none";
  const m = s.video; if (!m) return;
  m.style.opacity = m.readyState > 1 && !m.seeking ? 1 : 0;
  if (!show || v.paused) { m.pause(); if (!show && !m.seeking && Math.abs(m.currentTime - s.back) > .1) m.currentTime = s.back; }
  else if (m.paused) { const at = s.back + Math.max(0, t - c.a / f) * c.n / (c.b - c.a); if (Math.abs(m.currentTime - at) > .15) m.currentTime = at; m.play().catch(() => {}); }
}
const PARTS = CSS.supports("backdrop-filter", "blur(1px)");
function hidden(v, t, rate) {   // [how much, which part], a little early and late: a page can't hit one picture
  const a = Math.floor((t - .05) * film.fps), b = Math.ceil((t + .18 * rate) * film.fps); let m = 0, r = null, all = !v.area;
  for (let i = a; i <= b; i++) {
    const s = share(v, i); if (!s) continue; m = Math.max(m, s);
    const q = v.area && v.area.boxes[i - v.area.from]; if (!q) all = true; else r = r ? [Math.min(r[0], q[0]), Math.min(r[1], q[1]), Math.max(r[2], q[2]), Math.max(r[3], q[3])] : q;
  }
  return [m, all ? null : r];
}
function cover(v, parts) {   // lies over the player, where the finished film blurs a part
  const l = v.covers ||= [];
  while (l.length < parts.length) { const e = el("div", { class: "cover" }); v.parentNode.append(e); l.push(e); }
  const W = v.clientWidth, H = v.clientHeight, k = Math.min(W / (v.videoWidth || 16), H / (v.videoHeight || 9)), w = k * (v.videoWidth || 16), h = k * (v.videoHeight || 9), soft = .02 * h;
  l.forEach((e, n) => {
    const r = parts[n], at = r ? [(W - w) / 2 + r[0] * w - soft, (H - h) / 2 + r[1] * h - soft, (r[2] - r[0]) * w + 2 * soft, (r[3] - r[1]) * h + 2 * soft].map(Math.round) : null, key = at && v.style.opacity > .05 ? at.join() : "";
    if (e.key === key) return; e.key = key; e.style.display = key ? "block" : "none";
    if (key) Object.assign(e.style, { left: at[0] + "px", top: at[1] + "px", width: at[2] + "px", height: at[3] + "px", backdropFilter: `blur(${Math.round(BLUR * h)}px)` });
  });
}
function loudness(t) {   // 1: as it is in the film
  let g = 1;
  for (const s of film.plan.softs) if (t > s.a - .05 && t < s.b) g *= MOST_SOFT;
  for (const v of film.plan.veils) {
    const l = v.levels; if (!l.length || t <= l[0][0] || t >= l.at(-1)[0]) continue;
    const k = l.findIndex(p => p[0] > t), [t0, a] = l[k - 1], [t1, b] = l[k];
    g *= 10 ** ((a + (b - a) * (t - t0) / (t1 - t0)) / 20);
  }
  return g;
}
function temper(v) {
  const on = filtering(), t = v.currentTime;
  stand(v, on ? t : -1);
  const parts = []; let m = 0, b = 0, dim = on ? shade(t) : "";
  if (on) for (const x of film.plan.veils) {
    if (x.way === "calm") m = Math.max(m, share(x, t * film.fps));
    else { const [h, r] = hidden(x, t, v.playbackRate); if (r && !alone() && PARTS) parts.push(r); else b = Math.max(b, h); }
  }
  if (v.seeking && parts.length) b = 1;
  // While it jumps, the old picture may still be there when the new place is already known
  if (v.seeking || performance.now() < (v.clear || 0) + 40) {
    b = Math.max(b, v.veil || 0); dim ||= v.dim || "";
    if (on) for (const x of film.plan.veils) if (x.way !== "calm") for (const p of were(v)) b = Math.max(b, hidden(x, p, 1)[0]);   // the list may have changed since
    if (on) for (const p of were(v)) dim ||= shade(p);
  }
  if (!stale(v)) { v.shown = t; v.via = []; }
  v.veil = b; v.dim = dim;
  const look = dim + (m ? `brightness(${(1 - (1 - DARK) * m).toFixed(3)}) saturate(${(1 - (1 - PALE) * m).toFixed(3)}) ` : "") + (b ? `blur(${(Math.max(.004, BLUR * .1 ** (1 - b)) * v.clientHeight).toFixed(1)}px)` : "");
  if (v.look !== look) v.style.filter = v.look = look;
  cover(v, b === 1 ? [] : parts);
  const g = on ? loudness(t + .02) : 1;
  if (Math.abs(g - (v.level ?? 1)) < .01) return;
  v.level = g; if (v.gain && !v.hushed) v.gain.gain.setTargetAtTime(g, tone.currentTime, .008);
}
const WATCHING = () => window.chrome ? "Skips, silences and softens as it plays, in a light copy of the picture. Words known only from the subtitles are silenced at an estimated moment. To judge a join, use “Preview join”."
  : "Skips and silences as it plays, in a light copy of the picture. Loud sounds aren’t turned down here. Words known only from the subtitles are silenced at an estimated moment. To judge a join, use “Preview join”.";

// --- in the list ---
const VEILED = T.ways.key;
const MINE = { cut: "Your own cut", mute: "Your own silence", calm: "Made calmer by you", blur: "Blurred by you", "blur-low": "Blurred by you, sound lowered", "blur-off": "Blurred by you, without sound" };
const CHOSEN = { cut: " Removed by you.", blur: " Blurred by you.", "blur-low": " Blurred by you.", "blur-off": " Blurred by you.", calm: " Made calmer by you.", mute: " Voices taken out by you.", soften: " Light evened out by you.", keep: " Kept by you." };
const veiled = w => w === "calm" || w === "mute" || w === "soften" || w.startsWith("blur");
const mineIn = k => film.settings.mine.filter(m => k === (m.way !== "mute" && veiled(m.way) ? "veiled" : "going"));
function softened() {   // a list of its own, as long as there is something in it
  const l = moments(film.found.filter(x => veiled(x.way))), more = mineIn("veiled").length;
  if (l.length + more) return [["veiled", T.ways.tab, l, more]];
  if (tab === "veiled") tab = "going";
  return [];
}
function choices(x, what) {   // Keep and Remove as ever; the rarer ways are one step further
  const at = wayId(x.way), more = WAYS.filter(w => w.look === "more" && w.fits(x)), changed = more.some(w => w.id === at), soft = x.kind === "sound";
  const b = (id, t, cls) => el("button", { class: cls || "", "aria-label": `${t} ${what}`, "aria-pressed": String(at === id), onclick: () => pick(x.ids, id) }, t);
  return [x.way.startsWith("blur") || at === "calm" || at === "soften" ? el("button", { "aria-label": "Preview " + what, onclick: preview({ a: x.start, b: Math.min(x.end, x.start + 20) }, "As it will be in the finished film") }, "Preview") : null,
    more.length ? el("select", { class: changed ? "on" : "", "aria-label": T.ways.of(what), onchange: e => e.target.value && pick(x.ids, e.target.value) }, el("option", { value: "", selected: !changed }, T.ways.another), more.map(w => el("option", { value: w.id, selected: at === w.id, title: w.note }, w.say(x)))) : null,
    el("div", { class: "seg" }, b("keep", "Keep"), b("remove", soft ? T.review.soften : "Remove", soft ? "" : "cut"))];
}
const options = (x, what) => x.way.startsWith("blur") ? el("div", { class: "row opts" },
  el("select", { "aria-label": "Sound of " + what, onchange: e => pick(x.ids, e.target.value) }, SOUNDS.map(([v, t]) => el("option", { value: v, selected: x.way === v }, t))),
  el("button", { "aria-label": "Choose what to hide in " + what, onclick: () => partDialog(x) }, "Only a part…")) : null;
// A scene that was to stay can still lie in a cut for another reason. Better said than found out.
function stillCut(x) {
  if (x.way === "cut" || x.kind !== "scene") return "";
  const c = film.plan.cuts.find(c => Math.min(c.b / film.fps, x.end) - Math.max(c.a / film.fps, x.start) > .5); if (!c) return "";
  const other = c.ids.map(i => film.found.find(y => y.id === i)).filter(y => y && y.kind === "scene" && y.end > x.start && y.start < x.end); if (!other.length) return "";
  return [` ${c.a / film.fps <= x.start + .1 && c.b / film.fps >= x.end - .1 ? "It is" : "Part of it is"} cut all the same, because of: ${[...new Set(other.map(y => tr(y.name)))].join(", ")}. `,
    el("button", { class: "plain link", onclick: () => pick(other.map(y => y.id), x.way) }, "Do the same with those")];
}
const SOUNDS = [["blur", "Sound stays"], ["blur-low", "Sound lowered"], ["blur-off", "No sound"]];
const ownWays = () => [["blur", "Blur the picture"], ["blur-low", "Blur the picture and lower the sound"], ["blur-off", "Blur the picture and silence the sound"]].map(([v, t]) => el("option", { value: v }, t)).concat(el("option", { value: "calm" }, "Make it calmer"));

// --- only a part of the picture ---
function partDialog(x) {
  const f = film.fps, v0 = () => film.plan.veils.find(v => v.way === "blur" && x.ids.some(i => v.ids.includes(i))), v = v0(); if (!v) return;
  const a = Math.round(x.start * f), b = Math.round(x.end * f), cuts = [a, ...v.shots.filter(s => s > a && s < b), b], shots = cuts.slice(1).map((e, i) => [cuts[i], e]).filter(s => s[1] - s[0] > 1);
  let n = 0, at = 0, box = null;
  const pic = el("img", { alt: "", draggable: false }), frame = el("div", { class: "frame" }), draw = el("div", { class: "draw", tabIndex: 0, role: "application", "aria-label": "The picture. Drag to draw a box. With the keyboard: arrow keys move it, with Shift they change its size." }, pic, frame);
  const head = el("p", { class: "small" }), out = el("p", { class: "small", role: "status" }), time = el("input", { type: "range", step: 1, "aria-label": "Place in this shot" });
  const go = el("button", { class: "go" }, "Use this box"), none = el("button", {}, "Blur all of the picture"), prev = el("button", {}, "Previous shot"), next = el("button", {}, "Next shot");
  const mark = () => film.settings.boxes.find(m => m.at >= shots[n][0] && m.at < shots[n][1]);
  const show = () => { frame.hidden = !box; if (box) ["left", "top", "width", "height"].forEach((k, i) => { frame.style[k] = box[i] * 100 + "%"; }); go.disabled = !box; };
  const place = k => { at = k; pic.src = media("stills/" + String(k).padStart(6, "0") + ".jpg"); };
  const tell = () => {
    const v = v0(), m = mark(), [p, q] = shots[n], l = m && v && v.area ? v.area.boxes.slice(Math.max(0, p - v.area.from), q - v.area.from) : [], ok = l.filter(Boolean).length;
    none.hidden = !m;
    out.textContent = !m ? "In this shot all of the picture is blurred." : !ok ? "The box couldn’t be followed safely, so all of the picture is blurred in this shot. A box around something with clear edges may work." : ok >= l.length - 1 ? "The box is followed through all of this shot." : `The box is followed through ${Math.round(ok / l.length * 100)}% of this shot. All of the picture is blurred in the rest.`;
  };
  const shot = k => {
    n = k; const [p, q] = shots[n], m = mark(), lo = Math.ceil(p / film.every), hi = Math.min(film.stills - 1, Math.floor((q - 1) / film.every)); if (hi < lo) { time.disabled = true; } else time.disabled = false;
    head.textContent = `Shot ${n + 1} of ${shots.length}, at ${clock(p / f)}`; prev.disabled = !n; next.disabled = n === shots.length - 1;
    time.min = Math.min(lo, hi); time.max = Math.max(lo, hi); box = m ? [...m.box] : null; time.value = m ? Math.round(m.at / film.every) : Math.round((lo + hi) / 2); place(+time.value); show(); tell();
  };
  const spot = e => { const r = pic.getBoundingClientRect(); return [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height].map(z => Math.min(1, Math.max(0, z))); };
  let from = null;
  draw.onpointerdown = e => { from = spot(e); draw.setPointerCapture(e.pointerId); box = null; show(); };
  draw.onpointermove = e => { if (!from) return; const [x1, y1] = spot(e), [x0, y0] = from; box = [Math.min(x0, x1), Math.min(y0, y1), Math.abs(x1 - x0), Math.abs(y1 - y0)]; if (box[2] < .02 || box[3] < .02) box = null; show(); };
  draw.onpointerup = draw.onpointercancel = () => { from = null; };
  draw.onkeydown = e => {
    const k = { ArrowLeft: [0, -.02], ArrowRight: [0, .02], ArrowUp: [1, -.02], ArrowDown: [1, .02] }[e.key]; if (!k) return; e.preventDefault(); box ||= [.35, .3, .3, .4];
    const i = k[0] + (e.shiftKey ? 2 : 0); box[i] = Math.min(1, Math.max(e.shiftKey ? .04 : 0, box[i] + k[1])); box[2] = Math.min(box[2], 1 - box[0]); box[3] = Math.min(box[3], 1 - box[1]); show();
  };
  time.oninput = () => { place(+time.value); box = null; show(); };
  prev.onclick = () => shot(n - 1); next.onclick = () => shot(n + 1);
  const send = what => guard(async e => {
    const t = e.currentTarget, was = t.textContent, all = [go, none, prev, next]; all.forEach(y => { y.disabled = true; }); t.textContent = "Following it…"; out.textContent = "This takes about as long as the shot.";
    try { film = await api("box", { id: film.id, at: what ? at * film.every : shots[n][0], ...(what ? { box } : {}) }); results(); snap(); }
    finally { const mine = box, k = at; t.textContent = was; all.forEach(y => { y.disabled = false; }); shot(n); if (what && !mark()) { box = mine; time.value = k; place(k); show(); } }
  });
  go.onclick = send(true); none.onclick = send(false);
  dialog(el("h1", {}, "Hide only a part"), el("p", { class: "dim small" }, "Draw a box around what should be hidden. Matinee follows it through the shot with a wide margin. Wherever it isn’t sure, it blurs all of the picture. It hides only what is in your box, so check the preview."),
    shots.length > 1 ? head : null, draw, el("div", { class: "row", style: { marginTop: "8px" } }, time), out,
    el("div", { class: "row", style: { flexWrap: "wrap" } }, shots.length > 1 ? [prev, next] : null, none), el("div", { class: "end" }, el("button", { onclick: close }, "Close"), go));
  shot(0);
}

// --- a line whose scene goes ---
const kept = id => film.plan.covers.find(c => c.id === id);
const lineNote = c => c.line && kept(c.line) ? el("div", { class: "small" }, `${kept(c.line).a === c.b ? "Goes on with a line that is kept" : "Comes after a line that is kept"}: “${kept(c.line).text}” `, kept(c.line).a === c.b ? el("button", { class: "plain link", onclick: guard(() => change({ line_drop: [c.line] })) }, "Let it go after all") : null) : null;
const lineButton = c => c.said > .5 || c.line ? el("button", { "aria-label": "Keep a line from the cut at " + clock(c.a / film.fps), onclick: guard(() => lineDialog(c)) }, "Keep a line…") : null;
function hearLine(x) {   // plays just that line, without a picture of its scene
  const v = el("video", { src: media("proxy.mp4") }); v.currentTime = x.a; v.addEventListener("seeked", () => v.play().catch(() => {}), { once: true });
  v.addEventListener("timeupdate", () => { if (v.currentTime > x.b + .1) { v.pause(); v.removeAttribute("src"); v.load(); } });
}
async function lineDialog(c) {
  const at = c.line ? c.a : Math.round((c.a + c.b) / 2), r = await api("lost", { id: film.id, at }), here = clipMode ? null : vid().currentTime;
  const list = () => dialog(el("h1", {}, "Keep a line"), el("p", { class: "dim small" }, "When the story needs something that is said in this cut, its sound can stay while another picture of the film is shown. Choose the line."),
    r.said.length ? el("div", { class: "lines" }, r.said.map(x => el("div", { class: "line" }, el("span", { class: "num dim" }, clock(x.a)), el("span", {}, x.text ? `“${x.text}”` : "(not shown)", x.why ? el("div", { class: "dim small" }, `Can’t be kept: ${x.why[0].toLowerCase() + x.why.slice(1)}.`) : null),
      x.why ? "" : el("button", { "aria-label": "Hear: " + x.text, onclick: () => hearLine(x) }, "Hear it"), x.why ? "" : el("button", { "aria-label": "Choose: " + x.text, onclick: guard(() => pictures(x)) }, film.settings.lines.some(l => l.a === x.a && kept(l.id)) ? "Kept" : "Choose")))) : el("p", {}, "No whole line is spoken in this cut."),
    el("div", { class: "end" }, el("button", { onclick: close }, "Close")));
  const pictures = async (x, own) => {
    dialog(el("h1", {}, "Choose a picture"), el("p", { role: "status" }, "Looking for pictures without faces…"));
    let p; try { p = (await api("lost", { id: film.id, line: { a: x.a, b: x.b }, ...(own == null ? {} : { own }) })).pictures; } catch (e) { if (own == null) { list(); throw e; } await pictures(x); throw e; }
    const use = y => guard(async () => {
      const id = "l" + Date.now().toString(36);
      await change({ line_add: [{ id, a: x.a, b: x.b, text: x.text, from: y.from, n: y.n }] });
      const k = kept(id); if (!k) { await change({ line_drop: [id] }); throw new Error("That picture doesn’t work here. Choose another one."); }
      close(); tab = "joins"; lists(); const l = film.plan.cuts.filter(j => j.line === id);
      await playing({ a: Math.max(k.a / film.fps - 6, l[0].a / film.fps), b: Math.min(k.b / film.fps + 6, l.at(-1).b / film.fps) }, "The kept line, as it will be. Can you see anyone’s mouth? Then choose another picture.");
    });
    dialog(el("h1", {}, "Choose a picture"), el("p", { class: "small" }, `For “${x.text}”`),
      el("p", { class: "dim small" }, "Take one in which nobody’s mouth can be seen, so that no one seems to say words they don’t. Matinee looks for places without faces, but it can be wrong. Each choice shows its beginning, middle and end, and you see a preview next."),
      p.length ? el("div", { class: "pick" }, p.map(y => el("button", { onclick: use(y), "aria-label": `Picture from ${clock(y.still / film.fps)}. ${y.what}` }, el("div", { class: "three" }, [0, .5, 1].map(k => el("img", { src: still((y.start + k * (y.n - 1)) / film.fps), alt: "" }))), el("span", { class: "small" }, clock(y.still / film.fps), y.what ? el("div", { class: "dim" }, y.what) : null)))) : el("p", {}, "No fitting picture was found near this cut."),
      el("div", { class: "end" }, el("button", { onclick: list }, "Back"), here != null && own == null ? el("button", { title: "Where the player stands now", onclick: guard(() => pictures(x, Math.round(here * film.fps))) }, `Use the shot at ${clock(here)}`) : null, el("button", { onclick: close }, "Cancel")));
  };
  list();
}
