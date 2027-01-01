"use strict";
// For everyone who reads, hears or steers the page differently.

// Larger text makes everything larger. The rules for small windows have to follow, since they count in unzoomed pixels.
const narrow = [];
function textSize(percent) {
  const z = (percent || 100) / 100, root = document.documentElement;
  if (!narrow.length) for (const s of document.styleSheets) for (const r of s.cssRules) if (r.media && /max-width/.test(r.media.mediaText)) narrow.push([r, r.media.mediaText]);
  for (const [r, was] of narrow) r.media.mediaText = was.replace(/([\d.]+)px/g, (_, n) => n * z + "px");
  root.style.zoom = z === 1 ? "" : z; root.style.setProperty("--z", z);
}
// Said by a screen reader, seen by nobody
const teller = el("div", { class: "unseen", role: "status" }); document.body.append(teller);
function tell(text) { if (teller.textContent !== text) teller.textContent = text; }
// A new page takes the keyboard along, so that reading goes on at its top and not before the header
new MutationObserver(() => {
  const m = $("#main"), a = document.activeElement;
  if (document.querySelector("dialog[open]") || a && a !== document.body) return;
  m.setAttribute("aria-label", $("#crumb").textContent || "Matinee");
  const h = m.querySelector("h1") || m; h.tabIndex = -1; h.focus({ preventScroll: true });
}).observe($("#main"), { childList: true });
const calmly = () => matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth";
