"use strict";
// The parent lock, and the box behind the "Settings" button.

// --- locked ---
// Not a password field: a browser would offer to remember it, for the next child as well
function pinField(label) { const i = el("input", { type: "text", inputMode: "numeric", autocomplete: "one-time-code", maxLength: 12, class: "pin" }); return [i, field(label, i)]; }
const later = t => setTimeout(() => say(t, true));   // guard() clears the line once it is through
let shown = null;   // the locked page's player
function lockedPage(d) {
  if (shown && shown.page.isConnected) return;
  film = null; stopPlayer(); clearTimeout(poll); for (const x of document.querySelectorAll("dialog[open]")) x.close();
  const [input, row] = pinField(T.lock.pin), out = el("p", { role: "alert", class: "small warn" }), place = el("div"), page = el("div", { class: "locked" });
  let player = null;
  const open = async () => { try { await api("pin", { do: "open", pin: input.value }); leave(); guard(home)(); } catch (e) { out.textContent = e.message; input.value = ""; input.focus(); } };
  const leave = () => { if (player) player.stop(); shown = null; };
  input.addEventListener("keydown", e => { if (e.key === "Enter") open(); });
  const watch = d.film ? el("button", { class: "go", onclick: () => { player = streamPlayer(place, `/watch/${d.film.id}/`, "k=" + encodeURIComponent(key)); player.refused = () => { leave(); guard(home)(); }; watch.hidden = true; place.append(captionButton(player)); player.video.focus(); } }, T.lock.watch) : null;
  page.append(el("h1", { tabIndex: -1 }, d.film ? d.film.name : T.lock.title), el("p", { class: "dim" }, d.film ? T.lock.film : T.lock.none), watch || "", place,
    el("div", { class: "unlock" }, el("h2", {}, T.lock.parents), row, el("button", { onclick: open }, T.lock.open), out));
  shown = { page };
  $("#crumb").textContent = T.lock.title; $("#helper").hidden = $("#more").hidden = true;
  $("#main").replaceChildren(page); (d.film ? watch : input).focus();
}
async function lockNow() { await api("pin", { do: "close", film: film && film.scanned ? film.id : "" }); lockedPage(await api("about")); }

async function saveSubtitles() {
  let r = await api("subtitles", { id: film.id });
  if (r.exists) { if (!await ask(T.captions.again, T.captions.there(r.exists), T.captions.replace, T.captions.cancel)) return; r = await api("subtitles", { id: film.id, replace: true }); }
  await ask(T.captions.saved, r.file + "\n\n" + T.captions.fits);
}

// --- settings ---
function moreDialog() {
  const L = about.lock, draw = () => moreDialog();
  const part = (title, ...kids) => el("section", {}, el("h2", {}, title), ...kids);
  const lockPart = () => {
    const [a, ra] = pinField(L.on ? T.lock.new : T.lock.choose), [b, rb] = pinField(T.lock.again), [c, rc] = pinField(T.lock.now);
    const set = guard(async () => { if (a.value !== b.value) throw new Error(T.lock.differ); await api("pin", { do: "set", pin: a.value, old: c.value }); about = await api("about"); draw(); later(T.lock.saved); });
    const drop = guard(async () => { await api("pin", { do: "drop", pin: c.value }); about = await api("about"); draw(); later(T.lock.dropped); });
    return part(T.lock.head, el("p", { class: "small" }, T.lock.what), el("p", { class: "dim small" }, T.lock.reset(L.file)),
      L.on ? el("div", { class: "row" }, el("button", { class: "go", onclick: guard(lockNow) }, T.lock.lockNow), el("span", { class: "dim small" }, film && film.scanned ? T.lock.stays(film.name) : T.lock.nothing)) : null,
      el("details", {}, el("summary", {}, L.on ? T.lock.change : T.lock.turnOn), L.on ? rc : null, ra, rb, el("div", { class: "row", style: { marginTop: "12px" } }, el("button", { onclick: set }, L.on ? T.lock.save : T.lock.turnOn), L.on ? el("button", { onclick: drop }, T.lock.turnOff) : null)));
  };
  const home = el("section", { id: "athome" });
  dialog(el("h1", {}, T.more.title), lockPart(), home, el("div", { class: "end" }, el("button", { onclick: close }, T.more.close)));
  guard(async () => homePart(home, await api("home", {})))();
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
      el("p", { class: "dim small" }, T.share.wall), el("p", { class: "dim small" }, T.share.tv_note)]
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
