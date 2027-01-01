"use strict";
// Flashing lights: the warning before watching, and what to do about them. And what a child is scared of.
const strobes = () => film.found.filter(x => x.what === "flashing" && x.strength >= 2);
const calmed = x => film.plan.calm.some(c => c.ids.includes(x.id)) || film.plan.cuts.some(c => c.a / film.fps <= x.start + .05 && c.b / film.fps >= x.end - .05);
const FLASH_CARE = "This is a help only. It can miss flashes, and it doesn’t look for striped patterns. It isn’t medical advice and no guarantee that the film is safe. If someone watching has epilepsy or has ever had a seizure, ask their doctor first.";
const times = l => l.slice(0, 8).map(x => clock(x.start)).join(", ") + (l.length > 8 ? ` and ${l.length - 8} more` : "");

function flashWarning() {
  const all = film.found ? strobes() : []; if (!all.length) return null;
  const left = all.filter(x => !calmed(x)), soft = all.filter(x => film.plan.calm.some(c => c.ids.includes(x.id))).length, cut = all.length - left.length - soft;
  const go = (level, way) => guard(async () => {
    const s = film.settings, scenes = level && s.scenes.flashing >= 3 || s.scenes.flashing === level ? {} : { preset: "custom", scenes: { ...s.scenes, flashing: level } };
    await change({ settings: { ...scenes, flash_way: way }, picks: Object.fromEntries(all.map(x => [x.id, null])) }); limits();
  });
  return el("div", { class: "advice" }, el("b", {}, "Flashing lights"),
    el("p", { class: "small" }, `${pl(all.length, "place in this film flashes", "places in this film flash")} in a way that can trigger seizures in people with photosensitive epilepsy: ${times(all)}.`),
    el("p", { class: "small" }, el("b", {}, left.length ? `${left.length === all.length ? (all.length === 1 ? "It is" : "They are all") : left.length + (left.length === 1 ? " is" : " are")} still in the film.` : [cut ? `${cut} cut out` : "", soft ? `${soft} softened` : ""].filter(Boolean).join(", ") + ".")),
    el("div", { class: "row", style: { flexWrap: "wrap" } }, el("button", { "aria-pressed": String(cut === all.length), onclick: go(3, "cut") }, "Cut out"), el("button", { "aria-pressed": String(soft === all.length), title: "Evens out the light in those moments. The film keeps its length.", onclick: go(3, "soften") }, "Soften"), el("button", { onclick: go(0, film.settings.flash_way) }, "Leave in")),
    el("details", {}, el("summary", { class: "small" }, "What this can and can’t do"), el("p", { class: "small" }, "Matinee measures every picture against the limits used for television: more than three flashes in a second over at least a quarter of the picture, or strong red. Sitting close to a large screen makes smaller flashes count too. " + FLASH_CARE)));
}
const flashWay = (s, set) => field("Flashing lights that go are", el("select", { onchange: e => set({ flash_way: e.target.value }) }, [["cut", "Cut out"], ["soften", "Softened: the light is evened out"]].map(([v, t]) => el("option", { value: v, selected: s.flash_way === v }, t))));

// Asked once for each film and way of watching, before the first picture of it moves
let flashTold = "";
function flashAsk(v) {
  if (clipMode || !film || !film.found) return;
  const left = strobes().filter(x => watch !== "edited" || !calmed(x)), key = film.id + watch;
  if (!left.length || flashTold === key) return;
  v.pause();
  ask("This film has flashing lights", `They come at ${times(left)} and can trigger seizures in people with photosensitive epilepsy.\n\n${FLASH_CARE}`, "Watch anyway", "Don’t play").then(yes => { if (yes) { flashTold = key; v.play().catch(() => {}); } });
}
// While watching here the moment is only darkened, which keeps it below the limit too; the finished film is done with more care
const shade = (v, t) => { const f = film && film.plan && !clipMode && watch === "edited" && film.plan.calm.some(c => t > c.a / film.fps - .5 && t < c.b / film.fps + .5) ? "brightness(.35) saturate(.2)" : ""; if (v.style.filter !== f) v.style.filter = f; };

function flashDone(r) {
  const c = r.calm || [], bad = c.filter(x => x.still); if (!c.length) return null;
  return el("p", {}, `${pl(c.length, "place", "places")} with flashing lights ${c.length === 1 ? "was" : "were"} softened and measured again in the finished film. ` + (bad.length ? `${bad.length === 1 ? "One is" : bad.length + " are"} still over the limit, at ${bad.map(x => clock(x.at)).join(", ")}. Cut ${bad.length === 1 ? "it" : "them"} out instead. ` : "They are below the limit now. ") + "This is a help, not a guarantee.");
}

// "My child is scared of…": each tick adds to the limits below, and changes none of them
function scaredOf(s, set, open) {
  const F = about.catalog.fears, on = [...s.fears || []], turn = (id, yes) => { on.splice(0, on.length, ...on.filter(y => y !== id), ...(yes ? [id] : [])); set({ fears: [...on] }); };   // kept here, so that quick ticks don't undo each other
  const here = id => film.found ? film.found.filter(x => x.on && (x.what === "fear:" + id || F[id].kinds.includes(x.what))).length : 0;
  return el("section", {}, el("details", { "data-g": "fears", open: open.has("fears") }, el("summary", {}, "My child is scared of…", el("span", { class: "dim small" }, on.length ? `${on.length} chosen` : "nothing chosen")),
    Object.entries(F).map(([id, x]) => el("label", { class: "tick" }, el("input", { type: "checkbox", checked: on.includes(id), onchange: e => turn(id, e.target.checked) }),
      el("span", {}, x.name, el("div", { class: "dim small" }, x.hint + (x.rough ? ". Rough help" : "") + (on.includes(id) ? ` · ${here(id) ? here(id) + (id === "loud" ? " softened" : " taken out") + " in this film" : "nothing found in this film"}` : ""))))),
    el("p", { class: "dim small" }, "What you tick is taken out on top of the limits below. “Rough help” misses a good part of these scenes and brings up some harmless ones, so look through the Scenes list. Matinee can’t reliably tell ghosts, drowning, thunderstorms or the sight of a hurt animal, so they aren’t offered here.")));
}

// A Spanish or French film
const ownWords = () => el("p", {}, el("b", {}, `This film is in ${foreign()}. `), `Matinee looks for ${foreign()} swear words in what is said${film.own_subtitles ? " and in its subtitles" : ""}. No native speaker has checked its list yet, so look through the Words list and add what is missing as your own words. What is said in another language can be missed.`);
