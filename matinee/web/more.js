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
  const watch = d.film ? el("button", { class: "go", onclick: () => { player = streamPlayer(place, `/watch/${d.film.id}/`, "k=" + encodeURIComponent(key)); player.refused = () => { leave(); guard(home)(); }; watch.hidden = true; player.video.focus(); } }, T.lock.watch) : null;
  page.append(el("h1", { tabIndex: -1 }, d.film ? d.film.name : T.lock.title), el("p", { class: "dim" }, d.film ? T.lock.film : T.lock.none), watch || "", place,
    el("div", { class: "unlock" }, el("h2", {}, T.lock.parents), row, el("button", { onclick: open }, T.lock.open), out));
  shown = { page };
  $("#crumb").textContent = T.lock.title; $("#helper").hidden = $("#more").hidden = true;
  $("#main").replaceChildren(page); (d.film ? watch : input).focus();
}
async function lockNow() { await api("pin", { do: "close", film: film && film.scanned ? film.id : "" }); lockedPage(await api("about")); }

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
  dialog(el("h1", {}, T.more.title), lockPart(), el("div", { class: "end" }, el("button", { onclick: close }, T.more.close)));
}
