// Offers the right file for this device. Without this script all three downloads and all steps simply show.
(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const box = $("download"), other = $("other"), note = $("device-note"), share = $("share"), after = $("after");
  if (!box) return;

  const PHONE = "Matinee needs a computer with Windows, macOS or Linux, so it won’t run on ";
  const ARM = "This computer seems to have an ARM chip. Matinee is made for Intel and AMD chips and hasn’t been tried on ARM, so it may be slow or not work.";
  // Returns [what to offer, a sentence for the visitor or nothing]
  function detect(ua, platform, touch) {
    if (/Windows NT/.test(ua)) {
      if (/Windows NT [1-6]\./.test(ua)) return ["none", "Matinee needs Windows 10 or 11. This computer seems to have an older version."];
      return /\bARM/i.test(ua) ? ["windows", ARM] : ["windows"];
    }
    if (/iPhone|iPod/.test(ua)) return ["phone", PHONE + "this phone."];
    // An iPad says it is a Mac, but no Mac has a touch screen
    if (/iPad/.test(ua) || /Macintosh/.test(ua) && touch > 1) return ["phone", PHONE + "an iPad or iPhone."];
    if (/Android|Mobile|Tablet|Silk/.test(ua)) return ["phone", PHONE + "a phone or tablet."];
    if (/CrOS/.test(ua)) return ["phone", PHONE + "a Chromebook."];
    if (/Macintosh/.test(ua)) return ["mac"];
    if (/Linux/.test(ua)) {
      if (/aarch64|\barm/i.test(ua + " " + platform)) return ["phone", "The Linux version needs a 64-bit Intel or AMD computer. This device seems to have an ARM chip, so it won’t run here."];
      if (/i[3-6]86/.test(ua) && !/x86_64/.test(ua + platform)) return ["none", "The Linux version needs a 64-bit computer. This one seems to be 32-bit."];
      return ["linux"];
    }
    return ["none"];
  }

  const details = () => document.querySelectorAll("details[data-os]");
  function steps(os) { for (const d of details()) d.open = d.dataset.os === os; }
  function offer([pick, text]) {
    const known = pick !== "phone" && pick !== "none";
    box.dataset.pick = pick;
    if (note) { note.textContent = text || ""; note.hidden = !text; }
    if (other) other.hidden = !known;
    if (share) share.hidden = !(pick === "phone" && navigator.share);
    if (known) steps(pick);
  }

  offer(detect(navigator.userAgent, navigator.platform || "", navigator.maxTouchPoints || 0));
  // Windows hides an ARM chip from the plain user agent; Chrome and Edge tell when asked
  const hints = navigator.userAgentData;
  if (box.dataset.pick === "windows" && hints && hints.getHighEntropyValues)
    hints.getHighEntropyValues(["architecture"]).then(h => { if (h.architecture === "arm") offer(["windows", ARM]); }).catch(() => {});

  if (other) other.addEventListener("click", () => other.setAttribute("aria-expanded", String(box.classList.toggle("all"))));
  if (share) share.addEventListener("click", () => navigator.share({ title: "Matinee", url: location.href.split("#")[0] }).catch(() => {}));

  // After a click: the steps for that system, right where the visitor is looking
  box.addEventListener("click", e => {
    const link = e.target.closest("a.get"), ticket = link && link.closest("[data-os]");
    if (!ticket || !after) return;
    const os = ticket.dataset.os, list = document.querySelector(`details[data-os="${os}"] ol`);
    if (!list) return;
    const head = document.createElement("h2"), wait = document.createElement("p");
    head.textContent = "When the download is done";
    wait.textContent = "It’s a big file, so it may take a while. If nothing started, click the button again.";
    after.replaceChildren(head, wait, list.cloneNode(true));
    after.hidden = false;
    steps(os);
    after.focus({ preventScroll: true });
    after.scrollIntoView({ block: "nearest" });
  });
})();
