"use strict";
// The box behind the "Settings" button, and what goes with it.

async function saveBeside(what, text) {   // asks before it replaces a file
  await settled(); let r = await api(what, { id: film.id, lang: LANGUAGE.code });
  if (r.exists) { if (!await ask(text.again, T.more.there(r.exists), T.more.replace, T.more.cancel)) return; r = await api(what, { id: film.id, lang: LANGUAGE.code, replace: true }); }
  await ask(text.saved, r.file + (text.fits ? "\n\n" + text.fits : ""));
}
function summaryDialog() {
  const page = el("iframe", { src: `/api/summary?id=${film.id}&k=${encodeURIComponent(key)}`, title: T.summary.title, class: "paper" });
  dialog(el("h1", {}, T.summary.title), page, el("p", { class: "dim small" }, T.summary.hint), el("div", { class: "end" }, el("button", { onclick: close }, T.more.close), el("button", { onclick: guard(() => saveBeside("summary", T.summary)) }, T.summary.save),
    el("button", { class: "go", onclick: () => { page.contentWindow.focus(); page.contentWindow.print(); } }, T.summary.print)));
  $("#dlg .end button").focus();   // not the page inside, which keeps the keys to itself
  page.onload = () => page.contentWindow.addEventListener("keydown", e => { if (e.key === "Escape") close(); });
}

// --- what Matinee noticed ---
function suggestion() {
  const s = film.suggest; if (!s) return null;
  const name = s.kind === "word" ? about.catalog.words[s.what][0] : about.catalog.scenes[s.what][1];
  const say_ = yes => guard(async () => { await request("learned", { yes }); });
  return el("div", { class: "advice ask", role: "status" }, el("p", {}, el("b", {}, T.learn.ask[s.way](name, T.strength[s.strength]))), el("p", { class: "small" }, T.learn.why(s.times, s.of, s.films)), el("div", { class: "row" }, el("button", { onclick: say_(true) }, T.learn.yes[s.way]), el("button", { onclick: say_(false) }, T.learn.no)));
}
// --- the newer version, fetched and installed by Matinee itself ---
async function updateDialog() {
  await settled(); await api("update", {});
  const how = el("p", { class: "num", role: "status" }, T.news.part(0)), stop = el("button", { onclick: guard(async () => { await api("stop", {}); }) }, T.news.stop);
  dialog(el("h1", {}, T.news.title(about.update)), el("p", {}, T.news.comes), how, el("div", { class: "end" }, stop));
  for (;;) {
    await new Promise(r => setTimeout(r, 700));
    let j;
    try { j = (await api("about")).job; } catch { return; }   // it has closed
    if (!j || j.kind !== "update") return close();
    if (j.state === "done") { stop.remove(); how.textContent = T.news.soon; return; }
    if (j.state !== "running") { close(); if (j.error) throw new Error(j.error); return; }
    how.textContent = T.news.part(Math.floor(j.part * 100));
  }
}
const newer = () => about.update ? el("div", { class: "busy" }, el("span", { class: "grow" }, about.update_failed ? T.news.failed : T.news.there(about.update)), about.can_update ? el("button", { class: "go", onclick: guard(updateDialog) }, T.news.now) : null, el("button", { class: about.can_update ? "plain" : "", onclick: guard(() => api("website", {})) }, T.news.site), el("button", { class: "plain dim", onclick: guard(async () => { await api("switch", { name: "updates", on: false }); home(); }) }, T.news.off)) : null;

// --- the first question on a new computer, where the installer hasn't asked it ---
const firstLanguage = () => dialog(el("h1", { raw: true }, "Language · Idioma · Langue"), el("div", { class: "row" }, Object.entries(LANGUAGE.names).map(([k, n]) =>
  el("button", { raw: true, lang: k, class: k === LANGUAGE.code ? "go" : "", onclick: guard(async () => { await api("language", { to: k }); location.reload(); }) }, n))));

// --- what is new, once after an update and always in Settings ---
const newThings = () => el("ul", { class: "small" }, T.news.list.map(t => el("li", {}, t)));
const fresher = () => about.fresh ? el("section", { class: "advice", role: "status" }, el("h2", {}, T.news.fresh(about.version)), newThings(), el("button", { onclick: guard(async () => { await api("told", {}); home(); }) }, T.news.read)) : null;

// --- ten minutes first ---
function tenMinutes() {
  if (!film.can_try || !film.here) return null;
  const at = el("input", { type: "text", value: clock(Math.floor(film.duration / 3 / 60) * 60), inputMode: "numeric" });
  return el("section", { class: "ten" }, el("h2", {}, T.ten.title), el("p", { class: "small" }, film.scanned ? T.ten.again : T.ten.what), el("div", { class: "row" }, el("div", {}, field(T.ten.from, at)),
    el("button", { onclick: guard(async () => { if (!await leave()) return; film = await api("try", { id: film.id, at: seconds(at.value) }); show(); }) }, T.ten.start)));
}
async function wholeFilm() { if (!await leave()) return; stopPlayer(); film = await api("whole", { id: film.id }); $("#crumb").textContent = film.name; before(); }

// --- finds that were not right ---
async function wrongDialog(names = false) {
  const d = await api("wrong-list", { names: names === true }), text = el("textarea", { rows: 10, "aria-label": T.wrong.head }); text.value = d.text;
  dialog(el("h1", {}, T.wrong.head), el("p", { class: "small" }, T.wrong.text), text, el("label", { class: "tick" }, el("input", { type: "checkbox", checked: names === true, onchange: e => wrongDialog(e.target.checked) }), T.wrong.names),
    el("div", { class: "row wrap" }, el("button", { onclick: guard(async () => later(T.wrong.saved((await api("wrong-save", { text: text.value })).file))) }, T.wrong.save), el("button", { onclick: guard(() => api("wrong-page", { text: text.value })) }, T.wrong.page)), el("p", { class: "dim small", style: { marginTop: "8px" } }, T.wrong.pageWhat),
    el("div", { class: "end" }, el("button", { onclick: guard(async () => { if (!await ask(T.wrong.forget, T.wrong.sure, T.wrong.forget, "Cancel")) return; await api("wrong-drop", {}); if (film && film.wrong) { film.wrong = []; if ($("#sum")) lists(); } moreDialog(); }) }, T.wrong.forget), el("button", { onclick: () => moreDialog() }, T.review.back)));
}

// --- settings ---
function moreDialog() {
  const draw = () => moreDialog();
  const part = (title, ...kids) => el("section", {}, el("h2", {}, title), ...kids);
  const home = el("section", { id: "athome" });
  const tick = (name, label) => el("label", { class: "tick" }, el("input", { type: "checkbox", checked: about.app[name], onchange: guard(async e => { about.app = (await api("switch", { name, on: e.target.checked })).app; if (film) await fresh(); }) }), el("span", {}, label));
  const sizes = part(T.text.head, el("div", { class: "seg", role: "group", "aria-label": T.text.head }, Object.entries(T.text.sizes).map(([n, t]) => el("button", { "aria-pressed": String(about.app.text === +n), onclick: guard(async () => { about.app = (await api("text", { size: +n })).app; textSize(+n); draw(); [...$("#dlg").querySelectorAll(".seg button")].find(b => b.textContent === tr(t)).focus(); }) }, t))));
  const speech = part(T.language.head, el("select", { "aria-label": T.language.head, onchange: guard(async e => { if (!await leave()) return draw(); await api("language", { to: e.target.value }); location.reload(); }) }, el("option", { value: "" }, T.language.system), Object.entries(LANGUAGE.names).map(([k, n]) => el("option", { raw: true, value: k, lang: k, selected: about.app.language === k }, n))),
    LANGUAGE.code === "en" ? null : el("p", { class: "dim small" }, T.language.unchecked));
  const some = k => !film && !(k in about.app.extras) && about.used[k] > 0;   // off for new films, and on where it was part of an older edit
  const extra = k => el("label", { class: "tick" }, el("input", { type: "checkbox", ...(some(k) ? { "data-some": "" } : {}), checked: film && film.extras ? film.extras.includes(k) : !!about.app.extras[k], onchange: guard(async e => { about.app = (await api("extra", { name: k, on: e.target.checked })).app; if (film) await fresh(); }) }), el("span", {}, T.extras[k], el("div", { class: "dim small" }, T.extras[k + "What"]), some(k) ? el("div", { class: "small" }, T.extras.some(about.used[k])) : null));
  const wrong = el("section", {}); const wrongs = guard(async () => { const d = await api("wrong-list", {}); wrong.replaceChildren(el("h2", {}, T.wrong.head), el("p", { class: "small" }, T.wrong.about), d.list.length ? el("button", { onclick: wrongDialog }, T.wrong.look(d.list.length)) : el("p", { class: "dim small" }, T.wrong.none)); });
  const rest = [part(T.extras.head, el("p", { class: "small" }, T.extras.what), ["flashing", "loud", "fears"].map(extra)), speech, sizes,
    part(T.lead.what, leadSliders()), part(T.keys.head, el("p", { class: "small" }, T.keys.what), tick("keys", T.keys.use), el("button", { onclick: keySheet }, T.keys.show)),
    about.app.usual ? part(T.goes.usual, el("button", { onclick: guard(async () => { about.app = (await api("usual", {})).app; draw(); later(T.goes.again); }) }, T.goes.forget)) : null, home, wrong, part(T.learn.head, el("p", { class: "small" }, T.learn.what), tick("learn", T.learn.on), about.learned ? el("button", { onclick: guard(async () => { about = await api("unlearn", {}); draw(); later(T.learn.forgotten); }) }, T.learn.forget(about.learned)) : null),
    part(T.news.head, el("p", { class: "small" }, T.news.what), tick("updates", T.news.on), el("p", { class: "dim small" }, T.news.here(about.version)), el("details", {}, el("summary", {}, T.news.what_new), newThings()))];
  dialog(el("h1", {}, T.more.title), rest, el("div", { class: "end" }, el("button", { onclick: close }, T.more.close)));
  for (const i of document.querySelectorAll("#dlg [data-some]")) i.indeterminate = true;
  wrongs(); guard(async () => homePart(home, await api("home", {})))();
}
function homePart(box, h) {
  const does = body => guard(async () => { const d = await api("home", body); if (box.isConnected) homePart(box, d); });
  const mine = film && film.scanned ? film : null, c = h.code;
  rebuild(box, () => box.replaceChildren(...[el("h2", {}, T.share.head), el("p", { class: "small" }, T.share.what), el("p", { class: "dim small" }, T.share.care),
    h.on ? [el("p", {}, T.share.film(h.film.name)), el("div", { class: "row", style: { flexWrap: "wrap" } },
      el("button", { onclick: does({ do: "invite", role: "review" }) }, T.share.phone), el("button", { onclick: does({ do: "invite", role: "watch" }) }, T.share.tv),
      mine && mine.id !== h.film.id ? el("button", { onclick: does({ do: "film", film: mine.id }) }, T.share.other(mine.name)) : null,
      h.others.map(a => el("button", { onclick: does({ do: "on", ip: a }) }, T.share.use(a))), el("button", { onclick: does({ do: "off" }) }, T.share.off)),
      c ? el("div", { class: "invite", role: "status" }, c.role === "review" ? qrCode(c.qr) : null, el("div", { class: "grow" }, el("p", {}, c.role === "review" ? T.share.scan : T.share.type), el("p", {}, el("b", {}, h.address)), el("p", {}, T.share.code + " ", el("span", { class: "big num" }, c.code)), el("p", { class: "dim small" }, T.share.left(c.left)))) : null,
      el("p", { class: "dim small" }, T.share.words), el("p", { class: "dim small" }, T.share.wall), el("p", { class: "dim small" }, T.share.tv_note)]
      : mine ? el("button", { onclick: does({ do: "on", film: mine.id }) }, T.share.on(mine.name)) : el("p", { class: "dim small" }, T.share.first),
    h.on || h.devices.length ? [el("h2", { style: { marginTop: "14px" } }, T.share.paired), h.devices.length ? el("ul", { class: "devices" }, h.devices.map(d => el("li", {}, el("span", {}, d.name, el("div", { class: "dim small" }, `${T.share.role[d.role]}, ${T.share.seen(new Date(d.seen * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }))}`)),
      el("button", { "aria-label": `${T.share.remove} ${d.name}`, onclick: does({ do: "remove", device: d.id }) }, T.share.remove)))) : el("p", { class: "dim small" }, T.share.none)] : null].flat(3).filter(Boolean)));
  clearTimeout(homePart.soon); if (c) homePart.soon = setTimeout(async () => { if (!box.isConnected || !$("#dlg").open) return; try { homePart(box, await api("home", {})); } catch { /* the next one may work */ } }, 2000);   // until the device is there or the code is too old
}
function qrCode(rows) {
  const n = rows.length, NS = "http://www.w3.org/2000/svg", s = document.createElementNS(NS, "svg"), p = document.createElementNS(NS, "path");
  s.setAttribute("viewBox", `0 0 ${n} ${n}`); p.setAttribute("d", rows.map((r, y) => [...r].map((b, x) => b === "1" ? `M${x} ${y}h1v1h-1z` : "").join("")).join("")); s.append(p);
  return el("div", { class: "qr", role: "img", "aria-label": T.share.qr }, s);
}
