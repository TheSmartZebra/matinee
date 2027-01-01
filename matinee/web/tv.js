"use strict";
// Plays the edited film as it is made: the removed parts never reach this page. Used for a TV, tablet or phone at home.
// Most browsers put the pieces together themselves; Apple's play a list (HLS).
function streamPlayer(root, base, query) {
  const q = query ? "?" + query : "", AHEAD = 24, BEHIND = 40, Source = window.MediaSource;
  const video = el("video", { controls: true, playsInline: true, autoplay: true, tabIndex: 0, "aria-label": T.tv.film, disablePictureInPicture: true });
  const altered = el("div", { class: "altered", role: "status" }), words = el("div", { raw: true, class: "captions", "aria-hidden": "true" }), trouble = el("p", { role: "alert" });
  const box = el("div", { class: "screen" }, video, words, altered);
  if (document.fullscreenEnabled || document.webkitFullscreenEnabled) {   // the whole box, so that the notice and the subtitles are seen there too
    video.setAttribute("controlslist", "nofullscreen");
    box.append(el("button", { class: "full", "aria-label": T.tv.full, title: T.tv.full, onclick: () => document.fullscreenElement || document.webkitFullscreenElement ? (document.exitFullscreen || document.webkitExitFullscreen).call(document) : (box.requestFullscreen || box.webkitRequestFullscreen).call(box) }, "⛶"));
  }
  let info, parts = [], over = false, timer, tries = 0, told = false, agreed = false, url = "";
  root.replaceChildren(box, trouble);
  video.addEventListener("play", () => { if (info && info.altered && (!told || video.currentTime < 1)) notice(); });
  video.addEventListener("seeking", () => fill());
  video.addEventListener("timeupdate", () => { fill(); caption(); });
  video.addEventListener("error", () => { if (video.getAttribute("src")) again(); });
  video.addEventListener("playing", () => { trouble.textContent = ""; tries = 0; });
  function notice() {   // 15 U.S.C. 1114(3)(B): at the beginning of each performance
    told = true; altered.textContent = T.tv.altered; altered.classList.add("on");
    clearTimeout(notice.off); notice.off = setTimeout(() => altered.classList.remove("on"), 7000);
  }
  function caption() {
    const t = video.currentTime, c = player.captions && info && (info.cues || []).find(c => c[0] <= t && t < c[1]), text = c ? c[2] : "";
    if (words.textContent !== text) words.textContent = text;
  }
  async function start(at = 0) {
    const r = await fetch(base + "about.json" + q); if (over) return;
    const d = await r.json(); if (!r.ok) throw Object.assign(new Error(d.error || T.tv.failed), { refused: r.status === 401 });
    info = d; parts = []; player.info = d; if (player.ready) player.ready(d);
    if (d.flashes.length && !agreed) {   // flashing lights are still in it: asked before anything plays
      video.pause(); video.hidden = true;
      const gate = flashGate(T.flash.title, [T.flash.when(times(d.flashes.map(start => ({ start })))), T.flash.care], T.flash.watch, () => { agreed = true; video.hidden = false; video.focus(); start(at).catch(again); });
      box.querySelector(".gate")?.remove(); box.append(gate); return gate.querySelector("button").focus();
    }
    if (video.getAttribute("src")) at = video.currentTime || at;   // someone may have moved on meanwhile
    at = Math.min(at, Math.max(0, d.long - 2));
    if (Source && Object.values(d.tracks).every(t => Source.isTypeSupported(t.type))) {
      const m = new Source(); URL.revokeObjectURL(url); url = video.src = URL.createObjectURL(m);
      await new Promise(ok => m.addEventListener("sourceopen", ok, { once: true })); if (over) return;
      m.duration = d.long;
      parts = Object.entries(d.tracks).map(([k, t]) => ({ k, ...t, m, key: d.key, to: m.addSourceBuffer(t.type), busy: false, head: false }));
      if (at) video.currentTime = at;
      fill(); clearInterval(timer); timer = setInterval(fill, 1000);
    } else if (video.canPlayType("application/vnd.apple.mpegurl")) {
      video.src = base + "film.m3u8" + q; if (at) video.addEventListener("loadedmetadata", () => { video.currentTime = at; }, { once: true });
    } else throw new Error(T.tv.cant);
    video.play().catch(() => {});   // some browsers want a press first; the controls are there
  }
  const settled = p => new Promise((ok, no) => { if (!p.to.updating) return ok(); p.to.addEventListener("updateend", ok, { once: true }); p.to.addEventListener("error", no, { once: true }); });
  const has = (p, t) => { const b = p.to.buffered; for (let i = 0; i < b.length; i++) if (b.start(i) <= t + .05 && b.end(i) > t + .05) return b.end(i); return 0; };
  function next(p) {   // the first piece missing between here and a little ahead
    let t = video.currentTime;
    for (let e = has(p, t), k = 0; e && k < 9; e = has(p, t), k++) t = e;
    const n = Math.floor((t + .06) / p.long);
    return t - video.currentTime > AHEAD || n >= p.count || t >= info.long - .08 ? -1 : n;
  }
  function fill() { for (const p of parts) if (!p.busy) feed(p); }
  async function feed(p) {
    p.busy = true;
    try {
      for (let n; !over && parts.includes(p) && p.m.readyState !== "closed" && (n = next(p)) >= 0;) {
        for (const name of p.head ? [p.k + n + ".m4s"] : [p.k + ".mp4", p.k + n + ".m4s"]) {
          const r = await fetch(base + p.key + "/" + name + q); if (over || !parts.includes(p)) return;
          if (!r.ok) throw Object.assign(new Error(), { changed: r.status === 410, refused: r.status === 401 });
          const b = await r.arrayBuffer(); await settled(p); if (over || !parts.includes(p)) return;
          if (b.byteLength) { p.to.appendBuffer(b); await settled(p); }
          p.head = true;
          if (name.endsWith("m4s") && !has(p, n * p.long + .1) && !has(p, video.currentTime)) { if (p.last === n) return; p.last = n; }   // nothing came of it: don't ask for it for ever
        }
        const old = video.currentTime - BEHIND, b = p.to.buffered;
        if (b.length && old - b.start(0) > 20) { p.to.remove(0, old); await settled(p); }
      }
      if (parts.length && parts[0].m.readyState === "open" && parts.every(p => !p.to.updating && has(p, video.currentTime) >= info.long - .3)) parts[0].m.endOfStream();
    } catch (e) { if (!over && parts.includes(p)) again(e); } finally { p.busy = false; }
  }
  let waiting = false;
  function again(e = {}) {   // the edit changed, the line broke, or Matinee was closed
    if (over || waiting) return;
    const at = video.currentTime; parts = []; waiting = true; clearInterval(timer);
    if (e.refused) { stop(); return player.refused && player.refused(e); }
    if (!e.changed) { trouble.textContent = e instanceof TypeError ? T.tv.lost : e.message || T.tv.lost; tries++; }
    setTimeout(() => { waiting = false; if (!over) start(video.currentTime || at).catch(again); }, e.changed ? 50 : Math.min(15000, 1000 * 2 ** tries));
  }
  function stop() { over = true; clearInterval(timer); parts = []; video.pause(); video.removeAttribute("src"); video.load(); URL.revokeObjectURL(url); }
  const player = { video, box, stop, captions: false, redraw: caption };
  setTimeout(() => start().catch(again));
  return player;
}
// Shown once it is known that the film has subtitles
function captionButton(p) {
  const b = el("button", { hidden: true, "aria-pressed": "false", onclick: () => { p.captions = !p.captions; b.setAttribute("aria-pressed", String(p.captions)); p.redraw(); } }, T.captions.show);
  p.ready = d => { b.hidden = !(d.cues || []).length; };
  return b;
}
