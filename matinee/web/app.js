"use strict";
const key = location.hash.slice(1) || sessionStorage.key0 || "";
sessionStorage.key0 = key;
let about, film, tab = "going", poll, clipMode = null, limit = 150, dir = "";

async function api(path, body, asked) {
  const r = await fetch("/api/" + path, body === undefined ? { headers: { "x-matinee": key } } : { method: "POST", headers: { "x-matinee": key, "content-type": "application/json" }, body: JSON.stringify(body) });
  const d = await r.json();
  if (d.home && !asked && await ask(...T.plainHome)) { await api("home-http", { url: d.home }); return api(path, body, true); }
  if (!r.ok || d.failed) throw new Error(d.error || "Something went wrong.");
  return d;
}
const media = p => `/media/${film ? film.id : ""}/${p}?k=${encodeURIComponent(key)}`;
// A message stays until the next thing works or it is closed. While a dialog is open it shows there, since the page behind can't be read.
let said = 0;
const say = (t, calm) => {
  said++;
  const d = $("#dlg"), n = $("#notice"), note = () => el("div", { class: "note" + (calm ? " calm" : ""), role: "alert" }, el("span", {}, t), el("button", { class: "plain", "aria-label": "Close this message", onclick: () => say("") }, "✕"));
  for (const x of document.querySelectorAll(".note")) x.remove();
  if (t) d.open ? d.append(note()) : n.append(note());
};
// What works clears the message from before, but never one that came up meanwhile.
const guard = f => async (...a) => { const n = said; try { const x = await f(...a); if (said === n) say(""); return x; } catch (e) { say(e.message); } };
// A question in the window itself. Gives true or false; Escape is always the harmless answer. Without "no" it only tells something.
function ask(title, text, yes = "OK", no = null) {
  const d = $("#ask"), was = document.activeElement;
  return new Promise(done => {
    const b = el("button", { class: "go", onclick: () => d.close("yes") }, yes), c = no ? el("button", { onclick: () => d.close("") }, no) : null;
    d.replaceChildren(el("h1", { id: "askt" }, title), el("p", { id: "askp", style: { overflowWrap: "anywhere", whiteSpace: "pre-line" } }, text), el("div", { class: "end" }, c || "", b));
    d.returnValue = "";
    d.onclose = () => { if (was && was.isConnected) was.focus({ preventScroll: true }); done(d.returnValue === "yes"); };
    d.showModal(); (c || b).focus();
  });
}
// The Tab key stays inside an open box
addEventListener("keydown", e => {
  const d = e.key === "Tab" && [...document.querySelectorAll("dialog[open]")].pop(); if (!d) return;
  const l = [...d.querySelectorAll("button,input,select,a[href]")].filter(x => !x.disabled && x.getClientRects().length), i = l.indexOf(document.activeElement);
  if (l.length && (i < 0 || i === (e.shiftKey ? 0 : l.length - 1))) { e.preventDefault(); l[e.shiftKey ? l.length - 1 : 0].focus(); }
});
let fields = 0;
const field = (label, input) => { input.id = "f" + ++fields; return [el("label", { class: "f", htmlFor: input.id }, label), input]; };
const size = b => b > 1e9 ? (b / 1e9).toFixed(1) + " GB" : Math.round(b / 1e6) + " MB";

// --- start ---
async function home() {
  film = null; stopPlayer(); clearTimeout(poll);
  about = await api("about"); textSize(about.app.text);
  $("#helper").hidden = $("#more").hidden = false; helper();
  $("#crumb").textContent = "";
  $("#main").replaceChildren(el("div", { class: "start" },
    el("div", {}, el("h1", {}, "Pick a film to make family-friendly"),
      el("p", { class: "lead" }, "Matinee watches and listens to a film you own, shows you everything it found, and makes a new copy without the parts you don’t want. Your original is never changed, and the film is never sent online. Only an online reviewer, if you choose one, gets small stills and lines of dialogue.")),
    newer(),
    el("div", { class: "browser", id: "browser" }),
    about.job && about.job.state === "running" && about.job.movie ? el("div", { class: "busy" }, el("span", { class: "grow" }, `${TITLES[about.job.kind]}: ${about.job.name}, ${Math.floor(about.job.part * 100)}%`), el("button", { onclick: guard(() => openId(about.job.movie)) }, "Show progress")) : null,
    about.movies.length ? el("div", {}, el("div", { class: "row", style: { marginBottom: "10px" } }, el("h2", {}, "Films you’ve opened"), el("span", { class: "dim small" }, size(about.space) + " of working files")),
      el("div", { class: "lib" }, about.movies.map(m => el("div", {},
        el("button", { class: "pic", "aria-label": "Open " + m.name, style: m.scanned ? { backgroundImage: `url("/media/${m.id}/stills/${String(Math.round(m.duration * .3) * 2).padStart(6, "0")}.jpg?k=${encodeURIComponent(key)}")` } : {}, onclick: guard(() => openId(m.id)) }),
        el("div", { class: "cap" }, el("div", {}, el("span", { raw: true }, m.name), el("div", { class: "dim small" }, clock(m.duration) + (m.here ? m.scanned ? "" : ", not scanned yet" : m.changed ? ", file has changed" : ", file moved or deleted"))),
          el("button", { class: "plain dim", title: "Forget this film and delete Matinee’s working files. The film itself stays.", "aria-label": "Forget " + m.name, onclick: guard(async () => { if (await ask(`Forget “${m.name}”?`, "Matinee’s working files and your choices for it are deleted. The film itself stays.", "Forget", "Cancel")) { await api("forget", { id: m.id }); home(); } }) }, "✕")))))) : null));
  guard(browse)(dir);
  if (about.job && about.job.state === "running" && about.job.kind === "download") helperDialog();
}
async function browse(d) {
  const b = await api("browse?dir=" + encodeURIComponent(d || "")); dir = b.path;
  const box = $("#browser"); if (!box) return;
  const path = el("input", { type: "text", value: b.path, "aria-label": "Folder or film path", onkeydown: guard(async e => { if (e.key === "Enter") /\.\w{2,4}["'\s]*$/.test(path.value) ? await openPath(path.value) : await browse(path.value); }) });
  box.replaceChildren(el("div", { class: "places" }, b.places.map(p => el("button", { onclick: guard(() => browse(p.path)) }, p.name))),
    el("div", { class: "files" }, el("div", { class: "where" }, el("button", { disabled: !b.up, onclick: guard(() => browse(b.up)) }, "Up"), path, about.picker ? el("button", { onclick: guard(async e => { const p = await choose(e.currentTarget, { where: dir }); if (p) await openPath(p); }) }, "Choose a film…") : null),
      el("div", { class: "list" }, b.files.map(f => el("button", { class: "film", onclick: guard(() => openPath(f.path)) }, el("span", { raw: true }, f.name), el("span", { class: "dim num" }, size(f.size)))),
        b.dirs.map(p => el("button", { onclick: guard(() => browse(p.path)) }, el("span", { raw: true }, p.name + "/"))),
        b.files.length + b.dirs.length ? null : el("p", { class: "dim", style: { padding: "12px" } }, "No films here."))));
}
// The system's own file window. Nothing chosen gives "".
async function choose(b, what) { b.disabled = true; try { return (await api("pick", what)).path; } finally { b.disabled = false; b.focus(); } }
async function openPath(p) { film = await api("open", { path: p }); show(); }
async function openId(id) { film = await api("movie?id=" + id); show(); }

// --- one film ---
function show() {
  limit = 150; clipMode = null; $("#crumb").textContent = film.name; helper();
  const j = film.job;
  if (j && j.state === "running") return waiting(j);
  film.scanned ? editor() : before();
}
function before() {
  const h = film.duration / 3600, none = about.app.provider === "none";
  const tracks = film.tracks.length > 1 ? el("select", {}, film.tracks.map(t => el("option", { value: t.index, selected: t.index === film.track }, t.name))) : null;
  $("#main").replaceChildren(el("div", { class: "wait" }, el("h1", { raw: true }, film.name),
    el("p", { class: "dim" }, `${long(film.duration)}, ${film.width} × ${film.height}${film.hdr ? ", HDR" : ""}`),
    el("p", {}, "First, Matinee goes through the whole film once: every word, every camera cut, every picture and sound. After that, changing what to remove is instant."),
    tracks ? field("Sound track to listen to and keep", tracks) : null,
    none ? el("div", { class: "opt first" }, el("div", {}, el("h2", {}, LOOK.ask),
      el("p", { class: "small", style: { marginTop: "6px" } }, LOOK.why + (about.can_run_local ? LOOK.local : "")),
      el("button", { onclick: () => helperDialog(about.can_run_local ? "local" : null) }, LOOK.choose))) : el("p", {}, `Then ${name(about.app.provider)} takes a careful second look at the moments that matter. `, el("button", { class: "plain", style: { textDecoration: "underline" }, onclick: () => helperDialog() }, "Change")),
    film.job && film.job.error ? el("p", { style: { color: "var(--cut)" } }, film.job.error) : null,
    film.here ? null : el("p", { style: { color: "var(--cut)" } }, film.changed ? "This file has changed since you opened it. " : `It isn’t at ${film.path} any more. Put it back, or open it from its new place.`, film.changed ? el("button", { onclick: guard(() => openPath(film.path)) }, "Open the new file") : null),
    film.begun ? el("p", {}, el("b", {}, "This film is partly done. "), "Matinee carries on where it stopped.") : null, film.tried ? el("p", {}, T.ten.tried) : null,
    el("p", { class: "dim small" }, h > .5 ? "A long film can take an hour or more on a laptop. You can use the computer meanwhile." : ""),
    el("button", { class: "go", disabled: !film.here, onclick: guard(async () => { film = await api("scan", { id: film.id, ...(tracks ? { track: +tracks.value } : {}) }); show(); }) }, film.begun ? "Carry on" : film.of ? T.ten.go : "Go through the film"),
    film.scanned ? el("button", { style: { marginLeft: "9px" }, onclick: show }, "Back") : null, tenMinutes()));
}
const name = id => id === "none" ? "Fast look only" : (about.providers.find(p => p.id === id) || {}).name;
// How a removed word is described. SEPARATOR: does this version carry a model that takes the voice out and leaves the music?
const SEPARATOR = true;
const LIFT = SEPARATOR
  ? { way: "Lift the voice out, keep the background", own: "Lift out the voices", key: "Word lifted out", one: "word lifted out", many: "words lifted out", heard: "lifted out", note: "" }
  : { way: "Silence the word", own: "Silence it", key: "Word silenced", one: "word silenced", many: "words silenced", heard: "silenced", note: "Music and other sounds under a removed word go silent with it for that moment." };
// Everything the page says about the fast look and the second look, and how strongly it asks for one, is here.
const LOOK = {
  needed: () => !film.reviewed && film.beats > 0,   // true: the headline says that only the fast look has judged the pictures
  headline: "Pictures checked by the fast look only", part: "Second look not finished",
  ask: "Want a second look at the pictures?",
  why: "With the settings for young children, the fast look finds most violent and frightening scenes by itself, but it also cuts harmless ones. For older children it lets more through. A second look, by a model that understands pictures better, gives back much of that harmless film, but it also clears some scenes that should go. For a young child the fast look alone is the stricter choice. Either way, look through the list yourself.",
  local: " The one that runs on this computer is free and keeps everything here; it is one download of about 3.4 GB.",
  choose: "Choose a second look",
  joins: "The joins should be well hidden. Look through the scenes yourself, or run a second look.",
  nothing: "The fast look found nothing to cut with these limits, but it can miss scenes.",
  note: "Only the fast look has judged the pictures. It can miss scenes and cut harmless ones, so check the list before showing this to a child.",
  nobody: "Fast look only. It cuts more harmless scenes and can miss some.",
};
const TITLES = { scan: "Going through the film", review: "Taking a second look", export: "Making your film", download: "Downloading" };
function waiting(j) {
  stopPlayer(); const ending = j.kind === "scan" ? "Stopping. What is done so far is kept, so this can take a minute." : "Stopping at the next safe moment…";
  const left = el("p", { class: "dim num" }), note = el("p", { class: "dim small", style: { minHeight: "20px" } }), stop = el("button", { onclick: guard(async () => { stop.disabled = true; stop.textContent = "Stopping…"; left.textContent = ending; await api("stop", {}); }) }, "Stop");
  const rows = j.stages.map(s => ({ pc: el("span", { class: "dim num", style: { textAlign: "right" } }), bar: el("i") }));
  $("#main").replaceChildren(el("div", { class: "wait" }, el("h1", {}, TITLES[j.kind]), left, j.stages.map((s, i) => el("div", { class: "stage" }, el("span", {}, s.name), rows[i].pc, el("div", { class: "bar" }, rows[i].bar))), note, stop));
  const draw = j => {
    left.textContent = j.stopping || stop.disabled ? ending : j.left == null ? "Working out how long this takes…" : "About " + long(j.left) + " left";
    j.stages.forEach((s, i) => { rows[i].pc.textContent = s.part >= 1 ? "Done" : Math.floor(s.part * 100) + "%"; rows[i].bar.style.transform = `scaleX(${s.part})`; });
    note.textContent = j.note; if (j.stopping) { stop.disabled = true; stop.textContent = "Stopping…"; }
  };
  draw(j);
  const id = film.id;
  const step = async () => {
    if (!film || film.id !== id) return;
    try {
      const x = (await api("job")).job;
      if (x && x.state === "running") { draw(x); poll = setTimeout(step, 800); return; }
      film = await api("movie?id=" + id); show();
      if (x && x.state === "failed") say(x.error); else if (x && x.note && x.state === "done") say(x.note, true);
      if (x && x.kind === "export" && x.state === "done") finished();
    } catch { poll = setTimeout(step, 2500); }
  };
  clearTimeout(poll); poll = setTimeout(step, 800);
}

// --- the editor ---
const HOW = ["Keep all", "Remove extreme", "Remove strong", "Remove mild", "Remove any hint"];
// Some kinds, and "extreme", only a second look can tell. Flashes and bangs are measured, and never extreme.
const how_far = (id, n) => ["flashing", "loud"].includes(id) && +n === 1 ? "Keep all" : HOW[n] + (+n && !film.reviewed && (+n === 1 || about.catalog.blind.includes(id)) ? " (needs a second look)" : "");
function editor() {
  $("#main").replaceChildren(el("div", { class: "edit" }, el("aside", { class: "limits", id: "limits" }), el("div", { class: "work" },
    el("div", { class: "sum", id: "sum" }),
    el("div", { class: "stagebox" },
      el("div", {}, screen_(),
        el("div", { class: "under" }, el("div", { class: "seg", id: "how" }), el("div", { class: "seg", id: "cc" }), el("span", { class: "dim small", id: "clipnote" }))),
      el("div", { class: "side", id: "side" })),
    el("div", { class: "strip", id: "strip", tabIndex: 0, role: "slider", "aria-label": "Place in the film", "aria-valuemin": 0, "aria-valuemax": Math.round(film.duration), onpointerdown: scrub, onpointermove: e => e.buttons && scrub(e) }),
    el("div", { class: "key" }, el("span", {}, el("b", { style: { background: "var(--cut)" } }), "Taken out"), el("span", {}, el("b", { style: { background: "var(--word)" } }), LIFT.key), el("span", {}, el("b", { style: { background: "var(--soft)" } }), "Bang softened"), el("span", {}, el("b", { style: { background: "var(--veil)" } }), VEILED), el("span", { class: "num", id: "pos" })),
    el("div", { class: "tabs", id: "tabs" }), el("div", { id: "list" }))));
  limits(); results(); how(); loadCues().catch(e => say(e.message));
}
let watch = "edited";
function how() {
  $("#how").replaceChildren(...[["edited", "Watch edited"], ["original", "Watch original"]].map(([k, t]) => el("button", { "aria-pressed": String(watch === k && !clipMode), onclick: () => { watch = k; if (clipMode) leaveClip(); how(); snap(); caption(); } }, t)));
  $("#cc").replaceChildren(...film.subtitles ? [el("button", { "aria-pressed": String(about.app.captions), onclick: guard(async () => { about.app = (await api("switch", { name: "captions", on: !about.app.captions })).app; how(); await loadCues(); }) }, T.captions.show)] : []);
  $("#clipnote").textContent = clipMode ? clipMode : watch === "edited" ? WATCHING() : "";
}
async function change(ch) { film = await api("settings", { id: film.id, ...ch }); if (clipMode) { clipMode = "This preview is from before your last change."; how(); } results(); snap(); loadCues(); }
function limits() {
  const s = film.settings, C = about.catalog, open = new Set([...document.querySelectorAll("#limits details[open]")].map(d => d.dataset.g));
  const set = guard(async ch => { await change({ settings: ch }); limits(); });
  const groups = {};
  for (const [id, [g, n, d]] of Object.entries(C.scenes)) (groups[g] ||= []).push([id, n, d]);
  const own = (kind, label, hint) => { const i = el("input", { type: "text", placeholder: hint, "aria-label": label, onkeydown: e => { if (e.key !== "Enter" || !i.value.trim()) return; const w = i.value.trim().toLowerCase(), hits = () => film.found.some(x => kind === "own_scenes" ? x.what === "custom:" + w : x.what === "custom" && x.text); set({ [kind]: [...s[kind], w] }).then(() => { const again = [...document.querySelectorAll("#limits input[type=text]")][kind === "own_words" ? 0 : 1]; if (again) again.focus(); if (!hits()) say(`Nothing like “${w}” was found in this film.`, true); }); } });
    return el("div", { style: { marginTop: "8px" } }, i, el("div", { class: "tags" }, s[kind].map(w => el("button", { raw: true, title: "Remove from the list", onclick: () => set({ [kind]: s[kind].filter(x => x !== w) }) }, w + " ✕")))); };
  rebuild($("#limits"), () => $("#limits").replaceChildren(el("h2", {}, "Who is watching?"),
    el("div", { class: "chips" }, Object.entries(C.presets).map(([k, p]) => el("button", { "aria-pressed": String(s.preset === k), onclick: () => set({ preset: k, scenes: p.scenes, words: p.words }) }, p.name)), s.preset === "custom" ? el("button", { "aria-pressed": "true" }, "Your own mix") : null),
    el("p", { class: "dim small" }, s.preset === "custom" ? "Your own mix of limits." : C.presets[s.preset].note),
    scaredOf(s, set, open),
    el("section", {}, el("details", { "data-g": "words", open: open.has("words") || !open.size }, el("summary", {}, "Language", el("span", { class: "dim small" }, `${Object.values(s.words).filter(Boolean).length} of ${Object.keys(s.words).length} removed`)),
      Object.entries(C.words).map(([k, [n, ex]]) => el("label", { class: "tick" }, el("input", { type: "checkbox", checked: s.words[k], onchange: e => set({ preset: "custom", words: { ...s.words, [k]: e.target.checked } }) }), el("span", {}, n, el("div", { class: "dim small" }, (film.own_words_known && C.examples[film.language] || {})[k] || ex)))),
      el("label", { class: "f" }, "Your own words or phrases (* matches any ending)"), own("own_words", "Add a word", "Type one and press Enter"),
      field("How to remove words", el("select", { onchange: e => set({ word_way: e.target.value }) }, [["lift", LIFT.way], ["cut", "Cut the moment out"]].map(([v, t]) => el("option", { value: v, selected: s.word_way === v }, t)))),
      s.word_way === "cut" || !s.words.deity && !s.words.mild ? null : field(T.half.ask, el("select", { onchange: e => set({ phrase_way: e.target.value }) }, [["all", T.half.all], ["half", T.half.half]].map(([v, t]) => el("option", { value: v, selected: s.phrase_way === v }, t)))))),
    ...Object.entries(groups).map(([g, items]) => el("section", {}, el("details", { "data-g": g, open: open.has(g) }, el("summary", {}, g, el("span", { class: "dim small" }, (n => n ? `${n} of ${items.length} limited` : "all kept")(items.filter(([id]) => s.scenes[id]).length))),
      items.map(([id, n, d]) => { const v = el("span", { class: "v" + (s.scenes[id] ? " on" : "") }, how_far(id, s.scenes[id]));
        return el("div", { class: "lim", title: d }, el("div", {}, n, el("div", {}, v)), el("input", { type: "range", min: 0, max: 4, value: s.scenes[id], "aria-label": n, "aria-valuetext": how_far(id, s.scenes[id]), oninput: e => { v.textContent = how_far(id, e.target.value); v.className = "v" + (+e.target.value ? " on" : ""); }, onchange: e => set({ preset: "custom", scenes: { ...s.scenes, [id]: +e.target.value } }) })); }), g === "Senses" ? flashWay(s, set) : null))),
    el("section", {}, el("h2", {}, "Something else"), el("p", { class: "dim small", style: { margin: "4px 0 0" } }, "Describe anything you can see, like “clowns” or “a dentist”."), own("own_scenes", "Describe something to remove", "Type it and press Enter"))));
}
const pick = guard((ids, v) => change({ picks: Object.fromEntries(ids.map(i => [i, v])) }));
const still = t => media("stills/" + String(Math.min(film.stills - 1, Math.max(0, Math.floor(t * film.fps / film.every)))).padStart(6, "0") + ".jpg");
const grade = c => c.grade >= 80 ? ["a", "Well hidden"] : c.grade >= 55 ? ["b", "May show a little"] : ["d", "Worth checking"];
const foreign = () => { const l = film.language; if (!l || l.startsWith("en") || l === "und") return ""; try { return new Intl.DisplayNames([document.documentElement.lang || "en"], { type: "language" }).of(l) || l; } catch { return l; } };
const BY = { review: "second look", "quick look": "fast look, unconfirmed", heard: "heard", subtitles: "from the subtitles", measured: "measured", you: "your choice" };
function results() {
  const p = film.plan, lifted = p.lifts.filter(l => l.text).length, gone = p.total - p.keep, weak = p.cuts.filter(c => c.grade < 55).length, some = p.cuts.filter(c => c.grade < 80).length;
  $("#sum").replaceChildren(el("div", {}, el("div", { class: "big num" }, clock(p.keep)), el("div", { class: "dim small num" }, `was ${clock(p.total)}`)),
    el("div", {}, el("div", { class: "big num" }, String(p.cuts.length)), el("div", { class: "dim small" }, `${p.cuts.length === 1 ? "cut" : "cuts"}, ${long(gone)} in all`)),
    el("div", {}, el("div", { class: "big num" }, String(lifted)), el("div", { class: "dim small" }, lifted === 1 ? LIFT.one : LIFT.many), foreign() && !film.own_words_known ? el("div", { class: "small", style: { color: "var(--cut)" } }, film.subtitles ? "subtitles only" : "not checked") : null),
    el("div", { class: "do" }, film.found.length ? el("button", { title: T.review.hint, onclick: reviewPage }, T.review.open) : null, el("button", { class: "go", disabled: !film.here || !p.keep, onclick: film.of ? guard(wholeFilm) : exportDialog }, film.of ? T.ten.whole : "Make the film")));
  tell(T.text.now(clock(p.keep), pl(p.cuts.length, ...T.text.cut)));
  const unseen = LOOK.needed(); if (film.old || foreign() && !film.own_words_known) unfolded.add("more");   // it speaks of "Scan again"
  $("#side").replaceChildren(...el("div", {}, film.of ? el("div", { class: "advice" }, el("b", {}, T.ten.only), el("p", { class: "small" }, T.ten.comes)) : null, el("h2", { style: { marginBottom: "6px" } }, film.changed ? "This file has changed" : !film.here ? "The film has moved" : film.short ? "The film seems incomplete" : unseen ? LOOK.headline : weak ? "A few joins to look at" : film.reviewed && film.reviewed < film.beats ? LOOK.part : "Ready when you are"),
    el("p", {}, film.changed ? `The file at ${film.path} isn’t the one Matinee went through, so these cuts would land in the wrong places.` : !film.here ? `It was at ${film.path}. Put it back, or open it from its new place.` : weak ? `${weak} of ${pl(p.cuts.length, "join", "joins")} ${weak === 1 ? "is" : "are"} worth checking. Preview ${weak === 1 ? "it" : "them"}, or keep that moment.` : some ? `${some} of ${pl(p.cuts.length, "join", "joins")} may show a little. Preview ${some === 1 ? "it" : "them"} under Joins.` : p.cuts.length ? unseen ? LOOK.joins : "Every join should be well hidden." : unseen ? LOOK.nothing : "Nothing needs cutting with these limits."),
    suggestion(), flashWarning(), advice(),
    film.changed ? el("div", { class: "row" }, el("button", { class: "go", onclick: guard(() => openPath(film.path)) }, "Open the new file")) : null,
    film.short ? el("p", { style: { color: "var(--cut)", fontWeight: 600 } }, `This film should last ${clock(film.short[1])}, but only ${clock(film.short[0])} could be read. The file may not have been downloaded or copied completely.`) : null,
    film.old ? el("p", { style: { fontWeight: 600 } }, "An older Matinee went through this film. This version finds more: choose “Scan again”. Your choices stay.") : null,
    film.own_words_known ? ownWords() : foreign() ? el("p", { style: { color: "var(--cut)", fontWeight: 600 } }, `This film seems to be in ${foreign()}. Matinee doesn’t know its swear words, so ${film.subtitles ? "only the English subtitles were checked for them, not what is said" : "words were not checked"}.` + (film.tracks.length > 1 ? " It has other sound tracks: “Scan again” lets you choose one." : "")) : null,
    el("p", { class: "dim small" }, "No scan is perfect. Look through the lists before showing this to a child."),
    film.reviewed >= film.beats ? null : el("div", { class: "row" }, el("button", { onclick: guard(async () => { if (about.app.provider === "none") return helperDialog(about.can_run_local ? "local" : null); film = await api("scan", { id: film.id, only_review: true }); show(); }) }, film.reviewed ? "Continue second look" : "Run second look")),
    gaps(),
    fold("checked", T.side.checked, el("p", { class: "dim small" }, film.reviewed ? `The second look covered ${film.reviewed} of ${film.beats} moments.` : LOOK.note), film.subtitles ? null : el("p", { class: "dim small" }, "No text subtitles were found, so words come from listening alone."), film.left_behind ? el("p", { class: "dim small" }, film.left_behind) : null),
    fold("more", T.side.more, el("div", { class: "row", style: { flexWrap: "wrap" } },
      film.of ? null : el("button", { title: T.summary.hint, onclick: summaryDialog }, T.summary.title),
      film.subtitles && !film.of ? el("button", { title: T.captions.what, onclick: guard(() => saveBeside("subtitles", T.captions)) }, T.captions.save) : null,
      film.of ? null : el("button", { title: T.kodi.what, onclick: guard(() => saveBeside("edl", T.kodi)) }, T.kodi.save),
      el("button", { onclick: () => { stopPlayer(); before(); } }, "Scan again")))).childNodes);
  strip(); lists(); follow();
}
const advice = () => { const s = film.story; return s && s.level ? el("div", { class: "advice" }, el("b", {}, s.head), s.text.map(t => el("p", { class: "small" }, t))) : null; };
// A part that stays folded until it is wanted, and stays open once it is
const unfolded = new Set();
const fold = (id, title, ...kids) => el("details", { class: "fold " + id, open: unfolded.has(id), ontoggle: e => unfolded[e.target.open ? "add" : "delete"](id) }, el("summary", {}, title), ...kids);
const gaps = () => { const g = film.story ? film.story.gaps : []; return g.length ? fold("gaps", `Biggest gaps (${g.length})`, el("p", { class: "dim small" }, "Places to check, not mistakes in the story. Click one to play the film from just before it."),
  g.map(x => el("button", { class: "plain", onclick: () => seek(Math.max(0, x.at - 5)) }, el("b", { class: "num" }, clock(x.at)), " ", x.text))) : null; };
function strip() {
  const p = film.plan, n = 28, pc = t => (t / p.total * 100) + "%";
  const cut = (a, b) => el("div", { class: "c", style: { left: pc(a), width: pc(b - a) } });
  $("#strip").replaceChildren(el("div", { class: "pics" }, Array.from({ length: n }, (_, i) => el("i", { style: { backgroundImage: `url("${still((i + .5) / n * p.total)}")` } }))),
    ...p.cuts.map(c => cut(c.a / film.fps, c.b / film.fps)), ...p.lifts.map(l => el("div", { class: "w", style: { left: pc(l.a), width: pc(l.b - l.a) } })), ...p.softs.map(l => el("div", { class: "s", style: { left: pc(l.a) } })), ...p.veils.map(v => el("div", { class: "v", style: { left: pc(v.a / film.fps), width: pc((v.b - v.a) / film.fps) } })), ...p.evened.map(c => el("div", { class: "s", style: { left: pc(c.a / film.fps) } })), el("div", { class: "now", id: "now" }));
}
function lists() { rebuild($("#tabs"), tabs); rebuild($("#list"), rows); }
const sorted = () => [["going", "Going", moments(film.found.filter(x => x.on)), mineIn("going").length], ...softened(), ["staying", "Staying", moments(film.found.filter(x => x.way === "keep")), 0], ["joins", "Joins", film.plan.cuts, 0]];
function tabs() {
  const mine = Object.keys(film.settings.picks).length;
  $("#tabs").replaceChildren(...sorted().map(([k, t, l, more]) => el("button", { "aria-pressed": String(tab === k), onclick: () => { tab = k; limit = 150; lists(); } }, `${t} (${l.length + more})`)), el("div", { class: "do" }, mine ? el("button", { title: "Forget every Keep and Remove you chose by hand", onclick: guard(() => change({ picks: Object.fromEntries(Object.keys(film.settings.picks).map(k => [k, null])) })) }, "Clear my choices") : "", el("button", { onclick: mineDialog }, "Add your own cut")));
}
const thumb = (at, to, label) => el("button", { class: "thumb", "aria-label": label, onclick: () => seek(to) }, el("img", { src: still(at), alt: "", loading: "lazy" }));
function rows() {
  const all = sorted().find(t => t[0] === tab)[2], mine = mineIn(tab);
  $("#list").replaceChildren(...mine.map(m => el("div", { class: "item" }, thumb(m.a, m.a, "Play from " + clock(m.a)), el("span", { class: "t num" }, clock(m.a)), el("div", { class: "txt" }, MINE[m.way], el("div", { class: "dim small num" }, `${clock(m.a)} to ${clock(m.b)}`)), el("div", { class: "row" }, el("button", { "aria-label": "Delete your own cut at " + clock(m.a), onclick: guard(() => change({ mine_drop: [m.id] })) }, "Delete")))),
    ...all.slice(0, limit).map(tab === "joins" ? join : item),
    all.length > limit ? el("button", { style: { marginTop: "12px" }, onclick: () => { limit += 300; lists(); } }, `Show more (${all.length - limit} left)`) : "",
    all.length + mine.length ? "" : el("p", { class: "dim", style: { padding: "14px 6px" } }, { going: "Nothing goes with these limits.", staying: "Nothing else was found.", joins: "No cuts, so no joins.", veiled: "" }[tab]));
}
function item(x) {
  const S = ["", "hint", "mild", "strong", "extreme"], what = (x.kind === "word" ? "“" + x.text + "”" : tr(x.names[0][0])) + " at " + clock(x.start), chosen = x.ids.some(i => film.settings.picks[i]);
  return el("div", { class: "item" + (x.way === "keep" ? " off" : "") }, thumb((x.start + x.end) / 2, x.start - 1.5, "Play " + what), el("span", { class: "t num" }, clock(x.start), el("br"), " ", x.kind === "scene" ? long(x.end - x.start) : ""),
    el("div", { class: "txt" }, x.kind === "word" ? el("b", { raw: true }, x.text) : x.names.map(([n, k], i) => [i ? ", " : "", n, el("span", { class: "dim" }, k ? ` (${S[k]})` : "")]), el("div", { class: "dim small" }, x.kind === "word" ? el("span", { raw: true }, "“" + x.note + "”") : x.note ? x.note + "." : "", " ", (x.sure < .5 && x.kind === "word" ? "Timing is a guess, please check." : x.by === "quick look" && x.sure < .66 ? "(maybe: fast look, unconfirmed)" : BY[x.by] ? `(${BY[x.by]})` : ""), chosen ? el("b", {}, CHOSEN[x.kind === "sound" && x.on ? "calm" : x.way]) : "", stillCut(x)), options(x, what)),
    el("div", { class: "row" }, x.kind === "word" && x.on ? el("button", { onclick: preview({ a: x.start, b: x.end }, `“${x.text}” ${LIFT.heard}`) }, "Hear it") : null, choices(x, what)));
}
function join(c) {
  const [k, t] = grade(c), a = c.a / film.fps, b = c.b / film.fps;
  const why = [...new Set(c.ids.map(i => (film.found.find(x => x.id === i) || { name: "Your own cut" }).name).map(tr))].join(", ");
  return el("div", { class: "item" }, thumb(b + .3, a - 3, "Play from before " + clock(a)), el("span", { class: "t num" }, clock(a), el("br"), " ", long(b - a)),
    el("div", { class: "txt" }, el("span", { class: "grade " + k }, t), el("div", { class: "dim small" }, why), el("div", { class: "dim small" }, c.a === 0 ? "Start of the film" : (c.clean ? "On camera cuts" : c.blend ? "Short blend inside a shot" : "Inside a shot") + `, ${c.fade >= .4 ? "slow" : "quick"} sound fade`), lineNote(c)),
    el("div", { class: "row" }, el("button", { onclick: preview({ cut: c.id }, "The finished join, exactly as it will be") }, "Preview join"), lineButton(c), el("button", { "aria-label": `Keep the part at ${clock(a)}`, onclick: guard(() => change({ picks: Object.fromEntries(c.ids.map(i => [i, "keep"])), mine_drop: c.ids, ...(c.line ? { line_drop: [c.line] } : {}) })) }, "Keep this part")));
}

// --- one at a time ---
function reviewPage() {
  stopPlayer(); let end = null;
  const back = () => { if (film) editor(); };
  quickReview($("#main"), {
    found: () => film.found, picks: () => film.settings.picks, still: x => still((x.start + x.end) / 2), close: back,
    choose: async picks => { film = await api("settings", { id: film.id, picks }); },
    play(v, x) {   // the light copy is right here, so nothing has to be made
      if (!v.getAttribute("src")) { v.src = media("proxy.mp4"); v.addEventListener("timeupdate", () => { if (end != null && v.currentTime > end) { v.pause(); end = null; } }); }
      v.currentTime = Math.max(0, x.start - 1.5); end = x.end + 1; v.play().catch(() => {});
    },
  });
}

// --- playing ---
function seek(t) { if (clipMode) leaveClip(); const v = vid(); v.currentTime = Math.max(0, t); v.play().catch(() => {}); toFilm(); }
const toFilm = () => vid().scrollIntoView({ block: "center", behavior: calmly() });
function scrub(e) { if (clipMode) leaveClip(); const r = $("#strip").getBoundingClientRect(); vid().currentTime = Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)) * film.plan.total; }
function follow() { if (!film || clipMode || !$("#now")) return; const t = vid().currentTime; $("#now").style.left = t / film.plan.total * 100 + "%"; $("#pos").textContent = clock(t); $("#strip").setAttribute("aria-valuenow", Math.round(t)); $("#strip").setAttribute("aria-valuetext", clock(t)); }
let back = 0;
const preview = (what, note) => guard(async e => {
  const b = e.currentTarget, t = b.textContent; b.disabled = true; b.textContent = "Making…";
  try { await playing(what, note); }
  catch (e) { film = await api("movie?id=" + film.id); limits(); results(); throw e; }
  finally { b.disabled = false; b.textContent = t; }
});
async function playing(what, note) { const c = what.cut && film.plan.cuts.find(c => c.id === what.cut); if (!await flashClear(c ? c.a / film.fps : what.a, c ? c.b / film.fps : what.b)) return; const r = await api("clip", { id: film.id, ...what }); if (!clipMode) back = vid().currentTime; drop(); clipMode = note; const v = vid(); hush(v, false); v.dark = false; v.style.opacity = 1; v.src = r.url + "?k=" + encodeURIComponent(key); v.play().catch(() => {}); how(); toFilm(); }
function leaveClip() { clipMode = null; const v = vid(); v.src = media("proxy.mp4"); v.currentTime = back; how(); }

// --- dialogs ---
function dialog(...kids) { const d = $("#dlg"); d.replaceChildren(...kids.flat(9).filter(Boolean)); d.setAttribute("aria-label", d.querySelector("h1").textContent); d.onkeydown = e => { const go = d.querySelector(".end .go"); if (e.key === "Enter" && e.target.matches("input") && go && !e.isComposing) { e.preventDefault(); go.click(); } };
  if (!d.open) d.showModal(); return d; }
const close = () => $("#dlg").close();
const seconds = s => { const p = s.trim().split(":").map(x => x.trim() === "" ? NaN : Number(x)); if (p.some(x => !(x >= 0)) || p.length > 3) throw new Error("Write times like 1:23:45."); return p.reduce((x, y) => x * 60 + y, 0); };
function mineDialog() {
  const now = clipMode ? 0 : vid().currentTime, a = el("input", { type: "text", value: clock(now) }), b = el("input", { type: "text", value: clock(now + 5) }), w = el("select", {}, el("option", { value: "cut" }, "Cut it out"), el("option", { value: "mute" }, LIFT.own), ownWays());
  dialog(el("h1", {}, "Add your own cut"), el("p", { class: "dim" }, "A cut may stretch a little to the nearest camera cut, so the join stays hidden."), field("From", a), field("To", b), field("What to do", w),
    el("div", { class: "end" }, el("button", { onclick: close }, "Cancel"), el("button", { class: "go", onclick: guard(async () => { const x = seconds(a.value), y = seconds(b.value); if (y <= x) throw new Error("The end must be after the start."); if (x >= film.plan.total) throw new Error(`The film is only ${clock(film.plan.total)} long.`); await change({ mine_add: [{ id: "m" + Date.now().toString(36), way: w.value, a: x, b: Math.min(y, film.plan.total) }] }); close(); }) }, "Add")));
}
function exportDialog() {
  const sep = film.path.includes("\\") ? "\\" : "/", base = film.path.slice(0, film.path.lastIndexOf(sep) + 1);
  const to = el("input", { type: "text", value: base + film.name + " (Matinee)" + about.ending }), q = el("select", {}, [["best", "Best: closest to the original, slowest"], ["good", "Good: hard to tell apart, much faster"], ["small", "Small: for tablets and phones"]].map(([v, t]) => el("option", { value: v, selected: film.settings.quality === v }, t)));
  dialog(el("h1", {}, "Make the film"), el("p", {}, `A new file of ${clock(film.plan.keep)}. The original stays as it is.`), advice(),
    field("Save as (.mkv or .mp4)", to), about.picker ? el("div", { style: { marginTop: "8px" } }, el("button", { onclick: guard(async e => { const p = await choose(e.currentTarget, { save: true, where: to.value.trim() }); if (p) to.value = p; }) }, "Choose where…")) : null, field("Quality", q),
    LIFT.note && film.plan.lifts.length ? el("p", { style: { marginTop: "14px" } }, LIFT.note) : null,
    el("p", { class: "dim small", style: { marginTop: "14px" } }, "For films you own, for your own use at home; don’t share, sell or publicly show edited copies. You are responsible for having the right to make one. In the US the Family Movie Act covers skipping and muting while you watch, as long as no edited copy is saved. A saved copy falls outside it, and rules differ elsewhere. Watching edited here, or the Kodi skip list, makes no copy. This isn’t legal advice."),
    el("div", { class: "end" }, el("button", { onclick: close }, "Cancel"), el("button", { class: "go", onclick: guard(async () => { await api("settings", { id: film.id, settings: { quality: q.value } }); film = await api("export", { id: film.id, dest: to.value.trim() }); close(); show(); }) }, "Start")));
}
const places = l => el("ul", {}, l.map(x => el("li", { class: "num" }, `${clock(x.at)} ${x.text ? `“${x.text}”` : "a stretch you marked"}`)));
function finished() {
  const r = film.result, w = r.words || [], bad = w.filter(x => x.state === "check this one"), guess = w.filter(x => x !== bad.find(b => b === x) && !x.state.startsWith("removed")), good = w.length - bad.length - guess.length, own = w.filter(x => x.text === "" && x.state.startsWith("removed")).length, sure = good - own;
  dialog(el("h1", {}, "Your film is ready"), el("p", { raw: true, style: { overflowWrap: "anywhere" } }, r.file), el("p", {}, `${clock(r.seconds)} long. Picture and sound were checked and are complete.`),
    sure ? el("p", {}, `Matinee listened back to ${pl(sure, "removed word", "removed words")} and couldn’t hear ${sure === 1 ? "it" : "them"} any more.`) : null,
    flashDone(r),
    own ? el("p", {}, `No word could be heard any more in ${pl(own, "stretch", "stretches")} you marked. Sounds that aren’t words weren’t checked.`) : null,
    bad.length ? el("p", {}, `${pl(bad.length, "place", "places")} may still be heard. Please check:`) : null, bad.length ? places(bad) : null,
    guess.length ? el("p", {}, `${pl(guess.length, "word", "words")} came from the subtitles alone, so the moment is a guess. Please check:`) : null, guess.length ? places(guess) : null,
    el("div", { class: "end" }, el("button", { onclick: close }, "Close"), el("button", { class: "go", onclick: guard(() => api("show", { id: film.id })) }, "Show in folder")));
}
function helper() { $("#helper").textContent = "Second look: " + (about.app.provider === "none" ? "off" : name(about.app.provider)); }
function helperDialog(first) {
  const A = about.app, P = about.providers; let cur = first || A.provider;
  const draw = () => {
    const p = P.find(p => p.id === cur), keyed = ["anthropic", "openai", "gemini", "custom"].includes(cur), online = cur !== "none" && cur !== "local";
    const k = el("input", { type: "password", placeholder: p && p.ready && cur !== "custom" ? "Saved. Type to replace it" : "Paste your key", autocomplete: "off" }), m = el("input", { type: "text", value: p ? p.model : "", placeholder: "Model name" }), u = el("input", { type: "text", value: A.url, placeholder: "http://localhost:11434/v1" });
    const depth = el("select", {}, [["balanced", "Look again where something might be"], ["thorough", "Look again at everything (slower, safest)"]].map(([v, t]) => el("option", { value: v, selected: A.depth === v }, t)));
    const out = el("p", { class: "small", role: "status" });
    const ask = () => ({ provider: cur, depth: depth.value, ...(p ? { model: m.value } : {}), ...(k.value ? { key: k.value } : {}), ...(cur === "custom" ? { url: u.value } : {}) });
    const save = async () => { if (p && ["anthropic", "openai", "gemini"].includes(cur) && !p.ready && !k.value.trim()) throw new Error("Paste your API key first."); if (cur === "custom" && !u.value.trim()) throw new Error("Type the address first."); about = await api("app", ask()); Object.assign(A, about.app); helper(); };
    const job = about.job && about.job.kind === "download" && about.job.state === "running" ? about.job : null;
    dialog(el("h1", {}, "Who takes the second look?"), el("p", { class: "dim" }, "The fast models on this computer find candidates. A model that really understands pictures then confirms or rejects them."),
      [{ id: "none", name: "Nobody", note: LOOK.nobody }, ...P].map(o => el("label", { class: "opt" }, el("input", { type: "radio", name: "who", checked: o.id === cur, onchange: () => { cur = o.id; rebuild($("#dlg"), draw); } }), el("span", {}, o.name, el("div", { class: "dim small" }, o.note + (o.id === "claude-code" && !o.ready ? " Not found on this computer." : ""))))),
      cur === "local" && !p.ready ? el("div", {}, el("p", {}, about.can_run_local ? "This needs one download of about 3.4 GB. After that it works without internet." : "The on-device reviewer can’t run on this computer. Another choice below may."),
        job ? el("p", { class: "num", id: "dl" }, `Downloading… ${Math.floor(job.part * 100)}%`) : el("button", { disabled: !about.can_run_local, onclick: guard(async () => { await api("download", {}); watchDownload(); }) }, "Download")) : null,
      online ? el("p", { class: "small" }, "Small stills and the lines spoken around them are sent to this provider. The film itself is never sent.") : null,
      keyed ? [cur === "custom" ? field("Address", u) : null, field(cur === "custom" ? "API key, if it needs one" : "API key", k)] : null,
      online ? field("Model", m) : null,
      cur !== "none" ? field("How carefully", depth) : null, out,
      el("div", { class: "end" }, online ? el("button", { onclick: async e => { e.target.disabled = true; out.textContent = "Trying…"; try { const r = await api("test", ask()); out.textContent = "It works." + (r.models ? " Models: " + r.models.slice(0, 14).join(", ") : ""); } catch (x) { out.textContent = x.message; } e.target.disabled = false; } }, "Try it") : null,
        el("button", { onclick: close }, "Cancel"), el("button", { class: "go", disabled: cur === "local" && !p.ready, onclick: guard(async () => { await save(); close(); if (film) show(); }) }, "Save")));
  };
  const watchDownload = async () => { if (!$("#dlg").open) return; about = await api("about"); P.splice(0, 9, ...about.providers); const on = about.job && about.job.state === "running";
    // Only the number changes while it runs: a key being typed for another choice must stay
    if (on && $("#dl")) $("#dl").textContent = `Downloading… ${Math.floor(about.job.part * 100)}%`; else if (cur === "local") rebuild($("#dlg"), draw);
    if (about.job && about.job.state === "running") setTimeout(() => watchDownload().catch(e => say(e.message)), 1500); else if (about.job && about.job.error) say(about.job.error); };
  draw(); if (about.job && about.job.kind === "download" && about.job.state === "running") watchDownload();
}
$("#dlg").onclose = () => { for (const n of document.querySelectorAll("#dlg .note")) n.remove(); };
$("#home").onclick = guard(home); $("#helper").onclick = () => helperDialog(); $("#more").textContent = T.more.open; $("#more").onclick = guard(async () => { about = await api("about"); moreDialog(); });
addEventListener("keydown", e => { if (!film || !film.scanned || $("#dlg").open || $("#ask").open || /INPUT|SELECT|BUTTON|VIDEO|SUMMARY/.test(e.target.tagName)) return; const v = vid(); if (!v) return; if (e.code === "Space") { e.preventDefault(); v.paused ? v.play() : v.pause(); } else if (e.key === "ArrowLeft") v.currentTime -= 5; else if (e.key === "ArrowRight") v.currentTime += 5; });
setInterval(() => fetch("/api/job", { headers: { "x-matinee": key } }).then(r => r.json()).catch(() => say("Matinee has stopped. Close this window and open it again.")), 3000);

// --- being an app ---
// A film dropped on the window. Only the app's own windows may know where a file lies; a browser keeps that to itself.
const host = window.chrome && chrome.webview;
const take = guard(async p => { if (document.querySelector("dialog[open]")) throw new Error("Close this box first, then drop the film again."); await openPath(p); });
const files = e => e.dataTransfer && [...e.dataTransfer.types].includes("Files");
addEventListener("dragover", e => { if (files(e)) { e.preventDefault(); e.dataTransfer.dropEffect = "copy"; document.body.classList.add("drop"); } });
addEventListener("dragleave", e => { if (!e.relatedTarget) document.body.classList.remove("drop"); });
addEventListener("drop", e => {
  document.body.classList.remove("drop"); if (!files(e)) return; e.preventDefault();
  const at = (e.dataTransfer.getData("text/uri-list") || "").split("\r\n").find(x => x.startsWith("file://"));
  if (host && host.postMessageWithAdditionalObjects) host.postMessageWithAdditionalObjects("drop", e.dataTransfer.files);
  else if (at) take(decodeURIComponent(new URL(at).pathname));
  else say(about && about.picker ? "This window can’t see where that file is. Use “Choose a film…” instead." : "This window can’t see where that file is. Find it in the list, or paste its path.", true);
});
if (host) host.addEventListener("message", e => take(e.data));
// In an app window of a browser: no "Reload" or "Inspect" on right click or by key. A normal tab keeps them.
const app = () => about && about.window === "app";
addEventListener("contextmenu", e => { if (app() && !e.target.closest("input[type=text],input[type=password]") && getSelection().isCollapsed) e.preventDefault(); });
addEventListener("keydown", e => { const k = e.key.toLowerCase(), c = e.ctrlKey || e.metaKey; if (app() && (["f5", "f7", "f12"].includes(k) || c && (["r", "p", "s", "u", "g", "j", "o", "f"].includes(k) || e.shiftKey && ["i", "c"].includes(k)))) e.preventDefault(); });
// Tells Matinee that this window is still open, brings films given to it from outside, and says when a new window takes over
// It starts once the first page is drawn: a film given earlier would be opened and then painted over.
function listen() {
  const line = new EventSource("/api/here?k=" + encodeURIComponent(key));
  line.onmessage = e => take(JSON.parse(e.data));
  line.addEventListener("bye", () => { line.close(); localStorage.again = JSON.stringify([film ? film.id : "", Date.now()]); window.close(); });
}
guard(async () => { await home(); if (host) host.postMessage("ready"); const j = about.job; if (j && j.state === "running" && j.movie) return openId(j.movie); const [id, at] = JSON.parse(localStorage.again || "[]"); delete localStorage.again; if (id && Date.now() - at < 2e4) await openId(id); })().finally(listen);
