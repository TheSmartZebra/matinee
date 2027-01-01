"use strict";
// What the newer pages say, in one place, so that it can be translated. Sentences with a value in them are functions.
// The words of the editor itself are still in app.js.
const T = {
  strength: ["", "hint", "mild", "strong", "extreme"],
  review: {
    open: "Quick review", title: "Quick review",
    hint: "One scene at a time, with a short preview.",
    which: "Show", going: "What goes", staying: "What stays", all: "Everything found", scenes: "Only scenes", words: "Only words",
    cut: "Cut", lift: "Take the word out", soften: "Soften", mute: "No voices", keep: "Keep",
    muteNote: "The picture stays and the voices are lifted out. While you watch here, it is silent instead.",
    back: "Back", skip: "Skip", undo: "Undo", again: "Play again", close: "Close", film: "Back to the film", fromStart: "Go through them again",
    place: (i, n) => `${i} of ${n}`, at: t => `at ${t}`, word: w => `“${w}”`,
    goes: "Goes now", stays: "Stays now", muted: "Stays without voices now", mine: "your choice",
    nothing: "There is nothing to go through here.", nothingMore: "Choose another list above, or change your limits in the editor.",
    done: "You’ve been through them all",
    sum: (cut, other, keep) => `${cut} ${cut === 1 ? "goes" : "go"}, ${keep} ${keep === 1 ? "stays" : "stay"}${other ? `, ${other} ${other === 1 ? "stays" : "stay"} changed` : ""}.`,
    left: n => `${n} skipped.`,
    keys: "Keys: C cut, K keep, B blur, M no voices, L calmer, S even out flashing, U undo, left and right arrow, space plays.",
    noPreview: "The preview couldn’t be shown. You can still choose.", making: "Getting the preview…", failed: "That choice wasn’t saved. Try again.",
  },
  ways: {   // what else can happen to a scene
    blur: "Blur", blurNote: "It stays, with the picture hidden behind a heavy blur", blurred: "Blurred now",
    calm: "Calmer", calmNote: "It stays, a little darker and paler, with its sudden loud sounds turned down", calmed: "Calmer now",
    soften: "Even out the light", softenNote: "It stays, and the flashing light is evened out", softened: "Light evened out now",
    another: "Another way…", of: what => `Another way for ${what}`, tab: "Changed", key: "Blurred, calmer or evened out",
  },
  more: { title: "Settings", open: "Settings", close: "Close", there: f => `There already is a file with this name: ${f}`, replace: "Replace", cancel: "Cancel" },
  summary: { title: "Parent’s summary", hint: "One page to print: what goes, what stays and may still need a talk, and the biggest gaps. No removed word is written out.", print: "Print", save: "Save as a file", saved: "Summary saved", again: "Replace the summary?" },
  tv: {
    film: "The edited film", full: "Full screen", altered: "This film is altered from what its director or copyright holder intended.",
    failed: "The film can’t be shown right now.", cant: "This browser can’t play the film. Try another one, such as Chrome, Firefox or Safari.", lost: "Lost the connection to Matinee. Trying again…",
  },
  captions: {
    show: "Subtitles", save: "Save subtitles", what: "The film’s own subtitles, without the removed words and timed for the edited film",
    saved: "Subtitles saved", fits: "They fit the edited film with the choices you have now. A film Matinee saves already has them inside.",
    again: "Replace the subtitles?",
  },
  text: { head: "Text size", sizes: { 100: "Normal", 125: "Larger", 150: "Largest" }, now: (left, cuts) => `The film is now ${left} long, with ${cuts}.`, cut: ["cut", "cuts"] },
  learn: {
    head: "Learning from your choices", what: "When you keep deciding the same way in several films, Matinee asks whether that should be the rule. It never changes anything by itself, and what it remembers stays on this computer.",
    on: "Notice what I usually choose", forget: n => `Forget what was noticed (${n})`, forgotten: "Forgotten.",
    ask: { keep: (what, how) => `You usually keep “${what}”${how ? ` (${how})` : ""}. Keep it from now on?`, remove: (what, how) => `You usually remove “${what}”${how ? ` (${how})` : ""}. Remove it from now on?` },
    why: (n, of, films) => `That was your choice ${n} of ${of} times, in ${films} films. A yes counts for this film and as the start for new ones.`,
    yes: { keep: "Yes, keep it", remove: "Yes, remove it" }, no: "No",
  },
  news: {
    head: "Newer versions", what: "Once a day, Matinee asks the public list of releases on GitHub for the newest version number. It sends nothing about you, your films or this computer, though GitHub sees the internet address, as any website does. Nothing is downloaded by itself.",
    on: "Tell me when there is a newer version", here: v => `This is version ${v}.`, there: v => `There is a newer Matinee: version ${v}.`, site: "Open the website", off: "Don’t tell me any more",
  },
  ten: {
    title: "Try ten minutes first", what: "See on a short stretch whether your limits fit. What Matinee sees there is used again for the whole film, and your choices come along.",
    again: "See on a short stretch how your limits work out. The result you have stays.", from: "From (hours:minutes:seconds)", start: "Try ten minutes", go: "Go through these ten minutes",
    only: "A try of ten minutes", comes: "Change what you like. Your limits and choices are used for the whole film.", whole: "Go on to the whole film",
  },
  home: {   // the page on a paired phone or TV
    pair: "Pair this device", how: "On the computer, open Matinee, choose Settings, then “Phone and TV at home”, and add a device. Type the six digits it shows.",
    code: "Code", go: "Pair", wrong: "That code doesn’t fit, or it is too old. Ask for a new one on the computer.",
    off: "Matinee can’t be reached. Is it open on the computer, and is “Phone and TV at home” switched on?", retry: "Try again",
    watch: "Watch edited", review: "Go through the scenes", stop: "Back",
    removed: "This device isn’t paired any more.",
  },
  share: {   // the same, in Matinee's own window
    head: "Phone and TV at home", what: "Go through the scenes on your phone, or watch the edited film in the browser of a TV or tablet. Only the film you choose, and only while Matinee is open.",
    care: "Use it in your home network only, not in a hotel or café: the connection isn’t encrypted, so someone in the same network could look in. Paired devices get nothing else from this computer.",
    wall: "If a device can’t connect, this computer’s firewall may be in the way. Allow Matinee for private networks.",
    on: f => `Switch on for “${f}”`, off: "Switch off", first: "Open a film first. It is switched on for one film.", film: f => `Shows “${f}”.`, other: f => `Show “${f}” instead`,
    phone: "Add a phone for going through scenes", tv: "Add a TV or tablet for watching",
    scan: "Point the phone’s camera at this, or open the address in its browser and type the code.", type: "Open this address in the TV’s or tablet’s browser and type the code.",
    code: "Code", left: s => `It works once, for ${Math.max(1, Math.round(s / 60))} more ${Math.round(s / 60) > 1 ? "minutes" : "minute"}.`, qr: "QR code with the address and the code",
    paired: "Paired devices", none: "No device is paired.", role: { review: "goes through scenes and watches", watch: "watches only" }, seen: d => `last here ${d}`, remove: "Remove", use: a => `Use ${a} instead`,
    tv_note: "The TV gets the edited film only; the removed parts are never sent. A phone for going through scenes does show what was found.",
  },
};
