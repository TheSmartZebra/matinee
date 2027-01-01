"use strict";
// The page on a paired phone, tablet or TV. What it may ask for is decided in share.py.
const main = $("#main"), plain = { "x-matinee": "1", "content-type": "application/json" };
const say = t => $("#notice").replaceChildren(...(t ? [el("div", { class: "note", role: "alert" }, el("span", {}, t))] : []));
async function ask(path, body) {
  let r;
  try { r = await fetch(path, body === undefined ? {} : { method: "POST", headers: plain, body: JSON.stringify(body) }); } catch { throw Object.assign(new Error(T.home.off), { off: true }); }
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(d.error || T.home.off), { code: r.status });
  return d;
}
async function begin() {
  say("");
  const token = location.hash.slice(1); if (token) history.replaceState(null, "", "/");   // it works once, and doesn't belong in the history
  try {
    if (token) await ask("/pair", { code: token }).catch(e => { if (e.code !== 429) throw e; });
    start(await ask("/me"));
  } catch (e) { e.code === 401 ? pairing() : off(e); }
}
function off(e) { main.replaceChildren(el("div", { class: "door" }, el("p", { role: "alert" }, e.message), el("button", { class: "go", onclick: begin }, T.home.retry))); $("button", main).focus(); }
function pairing() {
  const i = el("input", { type: "text", inputMode: "numeric", autocomplete: "one-time-code", maxLength: 7, class: "code" }), out = el("p", { role: "alert", class: "warn" }); i.id = "code";
  const go = async () => { if (!i.value.trim()) return; try { await ask("/pair", { code: i.value }); start(await ask("/me")); } catch (e) { out.textContent = e.code === 429 ? T.home.wrong : e.message; i.value = ""; i.focus(); } };
  i.addEventListener("keydown", e => { if (e.key === "Enter") go(); });
  main.replaceChildren(el("div", { class: "door" }, el("h1", {}, T.home.pair), el("p", {}, T.home.how), el("label", { htmlFor: "code" }, T.home.code), i, el("button", { class: "go", onclick: go }, T.home.go), out)); i.focus();
}
function start(me) {
  const watch = el("button", { class: "go", onclick: watching }, T.home.watch), review = me.role === "review" ? el("button", { disabled: me.locked, onclick: () => scenes().catch(back) }, T.home.review) : null;
  main.replaceChildren(el("div", { class: "door" }, el("h1", {}, me.film), me.locked && review ? el("p", { role: "status" }, T.home.locked) : null, review, watch)); (review && !me.locked ? review : watch).focus();
}
const back = e => { if (e && e.code === 401) { pairing(); return say(T.home.removed); } begin().then(() => { if (e && e.message) say(e.message); }); };
function watching() {
  const place = el("div", { class: "theatre" }), row = el("div", { class: "row under" });
  main.replaceChildren(place, row); const p = streamPlayer(place, "/watch/", "");
  p.refused = () => back({ code: 401 });
  row.append(el("button", { onclick: () => { p.stop(); back(); } }, T.home.stop), captionButton(p)); p.video.focus();
}
async function scenes() {
  const d = await ask("/found"), at = (x, what) => `/scene/${x.ids.slice(0, 40).join(".")}/${what}`;
  const q = quickReview(main, {
    found: () => d.found, picks: () => d.picks, still: x => at(x, "still.jpg"), close: () => back(),
    play(v, x) { v.src = at(x, "clip.mp4"); return v.play().catch(e => { if (e.name !== "AbortError" && e.name !== "NotAllowedError") throw e; }); },   // some phones want a press first
    ahead: x => { fetch(at(x, "ready")).catch(() => {}); },
    choose: async picks => {
      try { const r = await ask("/choose", { picks }), on = new Set(r.on); d.picks = r.picks; for (const x of d.found) x.on = on.has(x.id); }
      catch (e) { if (e.code === 401 || e.code === 423) { q.stop(); back(e); } throw e; }
    },
  });
}
begin();
