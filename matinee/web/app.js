"use strict";
const key = location.hash.slice(1) || sessionStorage.key0 || "";
sessionStorage.key0 = key;
let about, film, poll, clipMode = null, dir = "";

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
const later = t => say(t, true);   // good news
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
  if (!await leave()) return;
  film = null; stopPlayer(); clearTimeout(poll);
  about = await api("about"); textSize(about.app.text);
  $("#helper").hidden = $("#more").hidden = false; helper();
  $("#crumb").textContent = "";
  if (about.ask_language) firstLanguage();
  $("#main").replaceChildren(el("div", { class: "start" },
    el("div", {}, el("h1", {}, "Pick a film to make family-friendly"),
      el("p", { class: "lead" }, "Matinee watches and listens to a film you own, shows you everything it found, and makes a new copy without the parts you don’t want. Your original is never changed, and the film is never sent online. Only an online reviewer, if you choose one, gets small stills and lines of dialogue.")),
    newer(), fresher(),
    about.job && about.job.state === "running" && about.job.movie ? el("div", { class: "busy" }, el("span", { class: "grow" }, `${TITLES[about.job.kind]}: ${about.job.name}, ${Math.floor(about.job.part * 100)}%`), el("button", { onclick: guard(() => openId(about.job.movie)) }, "Show progress")) : null,
    about.movies.length ? el("div", {}, el("div", { class: "row", style: { marginBottom: "10px" } }, el("h2", {}, "Films you’ve opened"), el("span", { class: "dim small" }, size(about.space) + " of working files"), about.movies.length > 4 ? el("button", { class: "plain link small", style: { marginLeft: "auto" }, onclick: e => { $(".lib").classList.remove("few"); e.currentTarget.remove(); } }, `Show all ${about.movies.length}`) : null),
      el("div", { class: "lib few" }, about.movies.map(m => el("div", {},
        el("button", { class: "pic", "aria-label": "Open " + m.name, style: m.scanned ? { backgroundImage: `url("/media/${m.id}/stills/${String(Math.round(m.duration * .3) * 2).padStart(6, "0")}.jpg?k=${encodeURIComponent(key)}")` } : {}, onclick: guard(() => openId(m.id)) }),
        el("div", { class: "cap" }, el("div", {}, el("span", { raw: true }, m.name), el("div", { class: "dim small" }, clock(m.duration) + (m.here ? m.scanned ? "" : ", not scanned yet" : m.changed ? ", file has changed" : ", file moved or deleted"))),
          el("button", { class: "plain dim", title: "Forget this film and delete Matinee’s working files. The film itself stays.", "aria-label": "Forget " + m.name, onclick: guard(async () => { if (await ask(`Forget “${m.name}”?`, "Matinee’s working files and your choices for it are deleted. The film itself stays.", "Forget", "Cancel")) { await api("forget", { id: m.id }); home(); } }) }, "✕")))))) : null,
    el("div", { class: "browser", id: "browser" })));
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
async function openPath(p) { await opening(() => api("open", { path: p })); }
async function openId(id) { await opening(() => api("movie?id=" + id)); }
async function opening(asked) { if (!await leave()) return; const next = await asked(); await settled(); film = next; show(); }   // something may have been changed while it was fetched

// --- one film ---
function show() {
  tab = "going"; limit = ROWS; clipMode = null; $("#crumb").textContent = film.name; helper();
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
    el("button", { class: "go", disabled: !film.here, onclick: guard(async () => { await settled(); film = await api("scan", { id: film.id, ...(tracks ? { track: +tracks.value } : {}) }); show(); }) }, film.begun ? "Carry on" : film.of ? T.ten.go : "Scan the film"),
    film.scanned ? el("button", { style: { marginLeft: "9px" }, onclick: show }, "Back") : null, tenMinutes()));
}
const name = id => id === "none" ? "Quick scan only" : (about.providers.find(p => p.id === id) || {}).name;
// How a removed word is described. SEPARATOR: does this version carry a model that takes the voice out and leaves the music?
const SEPARATOR = true;
const LIFT = SEPARATOR
  ? { way: "Remove the voice, keep the background sound", own: "Remove the voices", key: "Word removed", one: "word removed", many: "words removed", heard: "removed", note: "" }
  : { way: "Silence the word", own: "Silence it", key: "Word silenced", one: "word silenced", many: "words silenced", heard: "silenced", note: "Music and other sounds under a removed word go silent with it for that moment." };
// Everything the page says about the fast look and the second look, and how strongly it asks for one, is here.
const LOOK = {
  needed: () => !film.reviewed && film.beats > 0,   // true: the headline says that only the fast look has judged the pictures
  headline: "Pictures checked by the quick scan only", part: "Second look not finished",
  ask: "Want a second look at the pictures?",
  why: "With the settings for young children, the quick scan finds most violent and frightening scenes by itself, but it also cuts harmless ones. For older children it lets more through. A second look, by a model that understands pictures better, gives back much of that harmless film, but it also clears some scenes that should go. For a young child the quick scan alone is the stricter choice. Either way, look through the list yourself.",
  local: " The one that runs on this computer is free and keeps everything here; it is one download of about 3.4 GB.",
  choose: "Choose a second look",
  joins: "The joins should be well hidden. Look through the scenes yourself, or run a second look.",
  nothing: "The quick scan found nothing to cut with these limits, but it can miss scenes.",
  note: "Only the quick scan has checked the pictures. It can miss scenes and cut harmless ones, so check the list before showing this to a child.",
  nobody: "Quick scan only. It cuts more harmless scenes and can miss some.",
};
const TITLES = { scan: "Scanning the film", review: "Checking the scenes again", export: "Making your film", download: "Downloading", update: "Downloading" };
function waiting(j) {
  stopPlayer(); const ending = j.kind === "scan" ? "Stopping. What is done so far is kept, so this can take a minute." : "Stopping at the next safe moment…";
  const left = el("p", { class: "dim num" }), note = el("p", { class: "dim small", style: { minHeight: "20px" } }), stop = el("button", { onclick: guard(async () => { stop.disabled = true; stop.textContent = "Stopping…"; left.textContent = ending; await api("stop", {}); }) }, "Stop");
  const now = el("p", { class: "now" }), rows = j.stages.map(s => ({ row: el("div", { class: "stage" }), say: el("span", { class: "dim small" }), pc: el("span", { class: "dim num", style: { textAlign: "right" } }), bar: el("i") }));
  $("#main").replaceChildren(el("div", { class: "wait" }, el("h1", {}, TITLES[j.kind]), el("p", { raw: true }, film.name), now, left, j.stages.map((s, i) => { rows[i].row.append(el("span", {}, s.name, " ", rows[i].say), rows[i].pc, el("div", { class: "bar" }, rows[i].bar)); return rows[i].row; }), note, stop));
  const draw = j => {
    left.textContent = j.stopping || stop.disabled ? ending : j.left == null ? "Working out how long this takes…" : "About " + long(j.left) + " left";
    j.stages.forEach((s, i) => { rows[i].pc.textContent = s.part >= 1 ? "Done" : Math.floor(s.part * 100) + "%"; rows[i].bar.style.transform = `scaleX(${s.part})`; });
    // Several steps run at once: each says so, and the line above goes from one to the next
    const on = j.stages.filter(s => s.part > 0 && s.part < 1), busy = on.length ? on : j.stages.filter(s => s.part < 1).slice(0, 1);
    j.stages.forEach((s, i) => { const is = busy.includes(s); rows[i].row.className = "stage" + (is ? " busy" : s.part >= 1 ? " done" : ""); rows[i].say.textContent = is ? T.now.doing : s.part >= 1 ? "" : T.now.later; });
    now.textContent = j.stopping || stop.disabled || !busy.length ? "" : T.now.line(busy[Math.floor(Date.now() / 5000) % busy.length].name);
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
let face_ = "scenes";   // what stands beside the video: the scenes, or the limits
function editor() {
  stopPlayer();   // a film opened over another one: the old players would go on holding their connections
  peek = null; mark = null; gone = null; chosen = ""; touched.clear(); sortedFor = null;
  $("#main").replaceChildren(el("div", { class: "edit" },
    el("section", { class: "panel", id: "panel", "aria-label": T.scenes.head },
      el("div", { class: "seg faces", id: "faces" }),
      el("div", { class: "scenes", id: "scenes" }, el("div", { class: "tabs", id: "tabs", role: "group", "aria-label": T.scenes.which }), el("div", { class: "sift", id: "sift" }), el("div", { class: "list", id: "list", role: "list", onscroll: reach, onkeydown: listKeys })),
      el("div", { class: "limits", id: "limits" })),
    el("section", { class: "work", "aria-label": T.tv.film },
      el("div", { class: "stagebox" }, screen_()),
      el("div", { class: "under" }, el("div", { class: "seg", id: "how" }), el("div", { class: "seg", id: "cc" }), el("span", { class: "dim small", id: "clipnote" }), el("span", { class: "num", id: "pos" }), el("button", { id: "addown", title: T.own.keys.a, onclick: () => ownCut() }, T.scenes.add)),
      el("div", { class: "strip", id: "strip", tabIndex: 0, role: "slider", "aria-label": "Place in the film", "aria-valuemin": 0, "aria-valuemax": Math.round(film.duration), onpointerdown: scrub, onpointermove: e => e.buttons && scrub(e) }),
      el("div", { class: "ownbox", id: "ownbox", hidden: true, role: "group", "aria-label": T.own.head }),
      el("div", { class: "sum", id: "sum" }), el("div", { class: "again", id: "again", hidden: true }))));
  $(".work").style.setProperty("--ar", film.width && film.height ? Math.min(2.4, Math.max(1.2, film.width / film.height)).toFixed(3) : 1.778);   // the picture as large as it can be, without black bars
  faces(); limits(); results(); how(); undoButtons(); loadCues().catch(e => say(e.message));
}
function faces() {
  const C = about.catalog.presets[film.settings.preset], go = k => { face_ = k; faces(); limits(); };
  rebuild($("#faces"), () => $("#faces").replaceChildren(...[["scenes", [T.scenes.head]], ["limits", C ? [T.scenes.limits, ": ", C.name] : [T.scenes.limits]]].map(([k, t]) => el("button", { "data-face": k, "aria-pressed": String(face_ === k), onclick: () => go(k) }, t))));
  $("#scenes").hidden = face_ !== "scenes"; $("#limits").hidden = face_ !== "limits"; $("#panel").dataset.face = face_;
}
let watch = "edited";
function how() {
  const sign = $("#sign"); if (sign) { sign.textContent = clipMode ? T.keys.clip : filtering() ? T.keys.edited : T.keys.original; sign.className = clipMode || filtering() ? "" : "as_"; }
  $("#how").replaceChildren(...[["edited", "Watch edited"], ["original", "Watch original"]].map(([k, t]) => el("button", { "aria-pressed": String((mark ? (mark.edited ? "edited" : "original") : watch) === k && !clipMode), title: T.keys.flip + " (E)", onclick: () => { if (clipMode) leaveClip(); if (k === "original" ? filtering() : !filtering()) flip(); } }, t)));
  $("#cc").replaceChildren(...film.subtitles ? [el("button", { "aria-pressed": String(about.app.captions), onclick: guard(async () => { about.app = (await api("switch", { name: "captions", on: !about.app.captions })).app; how(); await loadCues(); }) }, T.captions.show)] : []);
  $("#clipnote").title = $("#clipnote").textContent = clipMode ? clipMode : peek ? T.scenes.peek : (mark ? mark.edited : watch === "edited") ? WATCHING() : "";
}
const still = t => media("stills/" + String(Math.min(film.stills - 1, Math.max(0, Math.floor(t * film.fps / film.every)))).padStart(6, "0") + ".jpg");
const grade = c => c.grade >= 80 ? ["a", "Well hidden"] : c.grade >= 55 ? ["b", "May show a little"] : ["d", "Worth checking"];
const foreign = () => { const l = film.language; if (!l || l.startsWith("en") || l === "und") return ""; try { return new Intl.DisplayNames([document.documentElement.lang || "en"], { type: "language" }).of(l) || l; } catch { return l; } };
const BY = { review: "second look", "quick look": "quick scan, unconfirmed", heard: "heard", subtitles: "from the subtitles", measured: "measured", you: "your choice" };
function results() {
  const p = film.plan, lifted = p.lifts.filter(l => l.text).length, n = p.cuts.length, [loud, text] = state();
  $("#make").disabled = film.of ? false : !film.here || !p.keep; $("#make").textContent = film.of ? T.ten.whole : "Make the film";
  rebuild($("#sum"), () => $("#sum").replaceChildren(...[el("span", { class: "num" }, el("b", { class: "big" }, clock(p.keep)), " ", el("span", { class: "dim small" }, `was ${clock(p.total)}`)), el("span", { class: "dim small num" }, `${n} ${n === 1 ? "cut" : "cuts"}, ${long(p.total - p.keep)} in all`),
    lifted ? el("span", { class: "dim small num" }, `${lifted} ${lifted === 1 ? LIFT.one : LIFT.many}`) : null, el("button", { class: "state" + (loud ? " loud" : ""), onclick: filmDialog }, el("span", {}, text), el("span", { class: "dim" }, "›"))].filter(Boolean)));
  tell(T.text.now(clock(p.keep), pl(n, ...T.text.cut)));
  strip(); lists(); side(); againLine(); follow();
}
// The one thing about this film that matters most now, in a few words. All of it stands behind the button.
function state() {
  const p = film.plan, weak = p.cuts.filter(c => c.grade < 55).length, some = p.cuts.filter(c => c.grade < 80).length, flash = strobes().filter(x => !calmed(x)).length;
  return film.changed ? [1, "This file has changed"] : !film.here ? [1, "The film has moved"] : film.short ? [1, "The film seems incomplete"] : flash ? [1, T.film.flash(flash)] : foreign() && !film.own_words_known ? [1, T.film.foreign] : film.story && film.story.level ? [1, film.story.head]
    : film.suggest ? [0, T.film.asks] : LOOK.needed() ? [0, LOOK.headline] : weak ? [0, "A few joins to look at"] : film.reviewed && film.reviewed < film.beats ? [0, LOOK.part] : some ? [0, T.film.some(some)] : [0, "Ready when you are"];
}
function side() {
  if (!$("#side")) return;
  const p = film.plan, weak = p.cuts.filter(c => c.grade < 55).length, some = p.cuts.filter(c => c.grade < 80).length;
  const unseen = LOOK.needed();
  $("#side").replaceChildren(...el("div", {}, film.of ? el("div", { class: "advice" }, el("b", {}, T.ten.only), el("p", { class: "small" }, T.ten.comes)) : null, el("h2", { style: { marginBottom: "6px" } }, film.changed ? "This file has changed" : !film.here ? "The film has moved" : film.short ? "The film seems incomplete" : unseen ? LOOK.headline : weak ? "A few joins to look at" : film.reviewed && film.reviewed < film.beats ? LOOK.part : "Ready when you are"),
    el("p", {}, film.changed ? `The file at ${film.path} isn’t the one Matinee went through, so these cuts would land in the wrong places.` : !film.here ? `It was at ${film.path}. Put it back, or open it from its new place.` : weak ? `${weak} of ${pl(p.cuts.length, "join", "joins")} ${weak === 1 ? "is" : "are"} worth checking. Preview ${weak === 1 ? "it" : "them"}, or keep that moment.` : some ? `${some} of ${pl(p.cuts.length, "join", "joins")} may show a little. Preview ${some === 1 ? "it" : "them"} under Joins.` : p.cuts.length ? unseen ? LOOK.joins : "Every join should be well hidden." : unseen ? LOOK.nothing : "Nothing needs cutting with these limits."),
    suggestion(), flashWarning(), advice(),
    film.changed ? el("div", { class: "row" }, el("button", { class: "go", onclick: guard(() => openPath(film.path)) }, "Open the new file")) : null,
    film.short ? el("p", { style: { color: "var(--cut)", fontWeight: 600 } }, `This film should last ${clock(film.short[1])}, but only ${clock(film.short[0])} could be read. The file may not have been downloaded or copied completely.`) : null,
    film.old ? el("p", { style: { fontWeight: 600 } }, "An older Matinee went through this film. This version finds more. Choose “Scan again”. Your choices stay.") : null,
    film.own_words_known ? ownWords() : foreign() ? el("p", { style: { color: "var(--cut)", fontWeight: 600 } }, `This film seems to be in ${foreign()}. Matinee doesn’t know its swear words, so ${film.subtitles ? "only the English subtitles were checked for them, not what is said" : "words were not checked"}.` + (film.tracks.length > 1 ? " It has other sound tracks: “Scan again” lets you choose one." : "")) : null,
    el("p", { class: "dim small" }, "No scan is perfect. Look through the lists before showing this to a child."),
    film.reviewed >= film.beats ? null : el("div", { class: "row" }, el("button", { onclick: guard(async () => { if (about.app.provider === "none") return helperDialog(about.can_run_local ? "local" : null); close(); if (!await leave()) return; film = await api("scan", { id: film.id, only_review: true }); show(); }) }, film.reviewed ? "Continue second look" : "Run second look")),
    gaps(),
    fold("checked", T.side.checked, el("p", { class: "dim small" }, film.reviewed ? `The second look covered ${film.reviewed} of ${film.beats} moments.` : LOOK.note), film.subtitles ? null : el("p", { class: "dim small" }, "No text subtitles were found, so words come from listening alone."), film.left_behind ? el("p", { class: "dim small" }, film.left_behind) : null)).childNodes);
}
const advice = () => { const s = film.story; return s && s.level ? el("div", { class: "advice" }, el("b", {}, s.head), s.text.map(t => el("p", { class: "small" }, t))) : null; };
// A part that stays folded until it is wanted, and stays open once it is
const unfolded = new Set();
const fold = (id, title, ...kids) => el("details", { class: "fold " + id, open: unfolded.has(id), ontoggle: e => unfolded[e.target.open ? "add" : "delete"](id) }, el("summary", {}, title), ...kids);
const gaps = () => { const g = film.story ? film.story.gaps : []; return g.length ? fold("gaps", `Biggest gaps (${g.length})`, el("p", { class: "dim small" }, "Places to check, not mistakes in the story. Click one to play the film from just before it."),
  g.map(x => el("button", { class: "plain", onclick: () => { close(); seek(Math.max(0, x.at - 5)); } }, el("b", { class: "num" }, clock(x.at)), " ", x.text))) : null; };
function strip() {
  const p = film.plan, n = 28, box = $("#strip"), f = film.fps, pc = t => (t / p.total * 100).toFixed(3) + "%";
  const mark = (k, a, b) => `<div class="${k}" style="left:${pc(a)}${b == null ? "" : ";width:" + pc(b - a)}"></div>`;
  if (!box.firstChild) box.append(el("div", { class: "pics" }, Array.from({ length: n }, (_, i) => el("i", { style: { backgroundImage: `url("${still((i + .5) / n * p.total)}")` } }))), el("div", { class: "marks" }), el("div", { class: "now", id: "now" }));
  box.querySelector(".marks").innerHTML = [...p.cuts.map(c => mark("c", c.a / f, c.b / f)), ...p.lifts.map(l => mark("w", l.a, l.b)), ...p.softs.map(l => mark("s", l.a)), ...p.veils.map(v => mark("v", v.a / f, v.b / f)), ...p.evened.map(c => mark("s", c.a / f))].join("");   // numbers only
}
// --- one at a time ---
function reviewPage() {
  stopPlayer(); let end = null;
  const back = () => { if (film) editor(); };
  quickReview($("#main"), {
    found: () => film.found, picks: () => film.settings.picks, still: x => still((x.start + x.end) / 2), close: back,
    inOrder: true, choose: (picks, was) => was ? send(Object.keys(picks).map(i => ({ at: ["picks", i], to: picks[i], was: was[i] ?? null })), () => {}) : change({ picks }),
    play(v, x) {   // the light copy is right here, so nothing has to be made
      if (!v.getAttribute("src")) { v.src = media("proxy.mp4"); v.addEventListener("timeupdate", () => { if (end != null && v.currentTime > end) { v.pause(); end = null; } }); }
      v.currentTime = Math.max(0, x.start - 1.5); end = x.end + 1; v.play().catch(() => {});
    },
  });
}

// --- playing ---
function seek(t) { peek = null; if (clipMode) leaveClip(); how(); const v = vid(); v.currentTime = Math.max(0, t); v.play().catch(() => {}); }
function scrub(e) { if (clipMode) leaveClip(); if (peek) { peek = null; how(); } const r = $("#strip").getBoundingClientRect(); vid().currentTime = Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)) * film.plan.total; }
function follow() { if (!film || clipMode || !$("#now")) return; peeking(); ownNow(); const t = vid().currentTime; $("#now").style.left = t / film.plan.total * 100 + "%"; $("#pos").textContent = clock(t); $("#strip").setAttribute("aria-valuenow", Math.round(t)); $("#strip").setAttribute("aria-valuetext", clock(t)); }
let back = 0;
const preview = (what, note) => guard(async e => {
  const b = e.currentTarget, t = b.textContent; b.disabled = true; b.textContent = "Making…";
  try { await playing(what, note); }
  catch (e) { await fresh(); throw e; }
  finally { b.disabled = false; b.textContent = t; }
});
async function playing(what, note) { const c = what.cut && film.plan.cuts.find(c => c.id === what.cut); if (!await flashClear(c ? c.a / film.fps : what.a, c ? c.b / film.fps : what.b)) return; await settled(); const r = await api("clip", { id: film.id, ...what }); if (!clipMode) back = vid().currentTime; drop(); peek = null; clipMode = note; const v = vid(); hush(v, false); v.dark = false; v.style.opacity = 1; v.src = r.url + "?k=" + encodeURIComponent(key); v.play().catch(() => {}); how(); }
function leaveClip() { clipMode = null; const v = vid(); v.src = media("proxy.mp4"); v.currentTime = back; how(); }

// --- dialogs ---
function dialog(...kids) { const d = $("#dlg"); d.replaceChildren(...kids.flat(9).filter(Boolean)); d.setAttribute("aria-label", d.querySelector("h1").textContent); d.onkeydown = e => { const go = d.querySelector(".end .go"); if (e.key === "Enter" && e.target.matches("input") && go && !e.isComposing) { e.preventDefault(); go.click(); } };
  if (!d.open) d.showModal(); return d; }
const close = () => $("#dlg").close();
const seconds = s => { const p = s.trim().split(":").map(x => x.trim() === "" ? NaN : Number(x)); if (p.some(x => !(x >= 0)) || p.length > 3) throw new Error("Write times like 1:23:45."); return p.reduce((x, y) => x * 60 + y, 0); };
async function exportDialog() {
  if (!await leave()) return;
  const sep = film.path.includes("\\") ? "\\" : "/", base = film.path.slice(0, film.path.lastIndexOf(sep) + 1);
  const to = el("input", { type: "text", value: base + film.name + " (Matinee)" + about.ending }), q = el("select", {}, [["best", "Best: closest to the original, slowest"], ["good", "Good: hard to tell apart, much faster"], ["small", "Small: for tablets and phones"]].map(([v, t]) => el("option", { value: v, selected: film.settings.quality === v }, t)));
  dialog(el("h1", {}, "Make the film"), el("p", {}, `A new file of ${clock(film.plan.keep)}. The original stays as it is.`), advice(),
    field("Save as (.mkv or .mp4)", to), about.picker ? el("div", { style: { marginTop: "8px" } }, el("button", { onclick: guard(async e => { const p = await choose(e.currentTarget, { save: true, where: to.value.trim() }); if (p) to.value = p; }) }, "Choose where…")) : null, field("Quality", q),
    LIFT.note && film.plan.lifts.length ? el("p", { style: { marginTop: "14px" } }, LIFT.note) : null,
    el("p", { class: "dim small", style: { marginTop: "14px" } }, "For films you own, for your own use at home; don’t share, sell or publicly show edited copies. You are responsible for having the right to make one. In the US the Family Movie Act covers skipping and muting while you watch, as long as no edited copy is saved. A saved copy falls outside it, and rules differ elsewhere. Watching edited here, or the Kodi skip list, makes no copy. This isn’t legal advice."),
    el("div", { class: "end" }, el("button", { onclick: close }, "Cancel"), el("button", { class: "go", onclick: guard(async () => { await change({ settings: { quality: q.value } }, true); await settled(); film = await api("export", { id: film.id, dest: to.value.trim() }); close(); show(); }) }, "Start")));
}
const places = l => el("ul", {}, l.map(x => el("li", { class: "num" }, `${clock(x.at)} ${x.text ? `“${x.text}”` : "a part you marked"}`)));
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
    dialog(el("h1", {}, "Who takes the second look?"), el("p", { class: "dim" }, "First, a quick scan on this computer finds scenes that might matter. A model that really understands pictures then confirms or rejects them."),
      [{ id: "none", name: "Nobody", note: LOOK.nobody }, ...P].map(o => el("label", { class: "opt" }, el("input", { type: "radio", name: "who", checked: o.id === cur, onchange: () => { cur = o.id; rebuild($("#dlg"), draw); } }), el("span", {}, o.name, el("div", { class: "dim small" }, o.note + (o.id === "claude-code" && !o.ready ? " Not found on this computer." : ""))))),
      cur === "local" && !p.ready ? el("div", {}, el("p", {}, about.can_run_local ? "This needs one download of about 3.4 GB. After that it works without internet." : "The on-device reviewer can’t run on this computer. Another choice below may."),
        job ? el("p", { class: "num", id: "dl" }, `Downloading… ${Math.floor(job.part * 100)}%`) : el("button", { disabled: !about.can_run_local, onclick: guard(async () => { await api("download", {}); watchDownload(); }) }, "Download")) : null,
      online ? el("p", { class: "small" }, "Small stills and the lines spoken around them are sent to this provider. The film itself is never sent.") : null,
      keyed ? [cur === "custom" ? field("Address", u) : null, field(cur === "custom" ? "API key, if it needs one" : "API key", k)] : null,
      online ? field("Model", m) : null,
      cur !== "none" ? field("How carefully", depth) : null, out,
      el("div", { class: "end" }, online ? el("button", { onclick: async e => { e.target.disabled = true; out.textContent = "Trying…"; try { const r = await api("test", ask()); out.textContent = "It works." + (r.models ? " Models: " + r.models.slice(0, 14).join(", ") : ""); } catch (x) { out.textContent = x.message; } e.target.disabled = false; } }, "Try it") : null,
        el("button", { onclick: close }, "Cancel"), el("button", { class: "go", disabled: cur === "local" && !p.ready, onclick: guard(async () => { await save(); close(); if (film && await leave()) show(); }) }, "Save")));
  };
  const watchDownload = async () => { if (!$("#dlg").open) return; about = await api("about"); P.splice(0, 9, ...about.providers); const on = about.job && about.job.state === "running";
    // Only the number changes while it runs: a key being typed for another choice must stay
    if (on && $("#dl")) $("#dl").textContent = `Downloading… ${Math.floor(about.job.part * 100)}%`; else if (cur === "local") rebuild($("#dlg"), draw);
    if (about.job && about.job.state === "running") setTimeout(() => watchDownload().catch(e => say(e.message)), 1500); else if (about.job && about.job.error) say(about.job.error); };
  draw(); if (about.job && about.job.kind === "download" && about.job.state === "running") watchDownload();
}
$("#dlg").onclose = () => { for (const n of document.querySelectorAll("#dlg .note")) n.remove(); };
$("#home").onclick = guard(home); $("#helper").onclick = () => helperDialog(); $("#more").textContent = T.more.open; $("#more").onclick = guard(async () => { about = await api("about"); moreDialog(); });
for (const [id, f, t, k] of [["undo", undo, T.keys.back, MAC ? "⌘Z" : "Ctrl+Z"], ["redo", redo, T.keys.on, MAC ? "⇧⌘Z" : "Ctrl+Y"]]) Object.assign($("#" + id), { onclick: f, title: `${t} (${k})`, ariaLabel: t });
$("#film").textContent = T.film.open; $("#film").onclick = filmDialog; $("#make").onclick = () => guard(film.of ? wholeFilm : exportDialog)();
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
  line.addEventListener("bye", async () => { line.close(); await settled().catch(() => {}); localStorage.again = JSON.stringify([film ? film.id : "", Date.now()]); window.close(); });
}
guard(async () => { await home(); if (host) host.postMessage("ready"); const j = about.job; if (j && j.state === "running" && j.movie) return openId(j.movie); const [id, at] = JSON.parse(localStorage.again || "[]"); delete localStorage.again; if (id && Date.now() - at < 2e4) await openId(id); })().finally(listen);
