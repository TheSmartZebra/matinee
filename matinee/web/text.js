"use strict";
// What the newer pages say, in one place, so that it can be translated. Sentences with a value in them are functions.
// Other languages: every English sentence on screen is looked up in languages.txt, wherever it was written.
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
  scenes: {
    head: "Scenes", limits: "What goes", part: "Picture or sound", all: "All", picture: "Picture", sound: "Sound", both: "Picture and sound", mix: "Your own mix", which: "Which scenes", yours: "Yours", noYours: "What you cut, keep or change by hand is listed here.",
    back: "Leave it to the limits", peek: "This scene as it is in the film, whatever you chose", add: "Add your own cut",
  },
  goes: {   // what goes, in six rows
    rows: { words: "Language", Romance: "Romance and nudity", Violence: "Violence", Scary: "Scary", Substances: "Alcohol and drugs", More: "More" },
    levels: { 0: "Keep", 2: "Only the strongest", 3: "Most", 4: "All" }, extreme: "Only the most extreme", mixed: "Mixed", as: age => `As for ${age}`, how: what => `How much of ${what} goes`,
    none: "None in this film", count: (n, go) => `${n} found, ${go} ${go === 1 ? "goes" : "go"}`, times: n => `${n}×`, not: n => `Not in this film (${n})`, own: "Your own words", second: " · needs a second look",
    sound: "Sound", picture: "Picture", changed: age => `${age}, with your own changes.`, back: age => `Back to ${age}`,
    save: "Save as my usual settings", saving: "New films begin with these. Films you already opened stay as they are.", saved: "Saved. New films begin with these settings.",
  },
  lead: { open: "Lead time", picture: "Before a picture", sound: "Before a sound", after: "Goes on after", sec: n => `${n} s` },
  film: {
    open: "More", head: "About this film", todo: "More to do with this film", summary: "One page to print, with what goes and what stays", second: "Second look", off: "Off", settings: "Text size, language, phone and TV, and more",
    flash: n => `${n} ${n === 1 ? "place flashes" : "places flash"} strongly`, foreign: "Words were not all checked", asks: "Matinee has a question", some: n => `${n} ${n === 1 ? "join" : "joins"} may show a little`,
  },
  half: { ask: "Phrases like “oh my God”", all: "Take out the whole phrase", half: "Keep “oh my”, take out “God”" },
  ways: {   // what else can happen to a scene
    blur: "Blur", blurNote: "It stays, with the picture hidden behind a heavy blur", blurred: "Blurred now",
    calm: "Calmer", calmNote: "It stays, a little darker and paler, with its sudden loud sounds turned down", calmed: "Calmer now",
    soften: "Even out the light", softenNote: "It stays, and the flashing light is evened out", softened: "Light evened out now",
    another: "Another way…", of: what => `Another way for ${what}`, tab: "Changed", key: "Blurred, calmer or evened out",
  },
  more: { title: "Settings", open: "Settings", close: "Close", there: f => `There already is a file with this name: ${f}`, replace: "Replace", cancel: "Cancel" },
  summary: { title: "Parent’s summary", hint: "One page to print: what goes, what stays and may still need a talk, and the biggest gaps. No removed word is written out.", print: "Print", save: "Save as a file", saved: "Summary saved", again: "Replace the summary?" },
  flash: {
    title: "This film has flashing lights", when: t => `They come at ${t} and can trigger seizures in people with photosensitive epilepsy.`, watch: "Watch anyway",
    scene: "This scene has flashing lights", risk: "They can trigger seizures in people with photosensitive epilepsy. The preview shows them as they are.", play: "Play anyway",
    care: "This is a help only. It can miss flashes, and it doesn’t look for striped patterns. It isn’t medical advice and no guarantee that the film is safe. If someone watching has epilepsy or has ever had a seizure, ask their doctor first.",
  },
  tv: {
    film: "The edited film", full: "Full screen", altered: "This film is altered from what its director or copyright holder intended.",
    failed: "The film can’t be shown right now.", cant: "This browser can’t play the film. Try another one, such as Chrome, Firefox or Safari.", lost: "Lost the connection to Matinee. Trying again…",
  },
  side: { checked: "How this film was checked" },
  kodi: {
    save: "Save Kodi skip list", what: "A skip list Kodi can use with your original, so no copy is made", saved: "Skip list saved", again: "Replace the skip list?",
    fits: "Kodi uses it by itself when it plays the original film. It skips and silences, but it can’t soften bangs or make scenes calmer. Scenes you chose to blur, flashing lights you chose to soften and lines you kept from a cut are skipped, and words known only from the subtitles are silenced at a guessed moment.",
  },
  captions: {
    show: "Subtitles", save: "Save subtitles", what: "The film’s own subtitles, without the removed words and timed for the edited film",
    saved: "Subtitles saved", fits: "They fit the edited film with the choices you have now. A film Matinee saves already has them inside.",
    again: "Replace the subtitles?",
  },
  language: { head: "Language of this window", system: "As on this computer", unchecked: "This translation hasn’t been checked by a native speaker yet. Where something has no translation, it is in English." },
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
    only: "A try of ten minutes", comes: "Change what you like. Your limits and choices are used for the whole film.", whole: "Go on to the whole film", tried: "You have tried ten minutes of this film. What you chose there comes along.",
  },
  plainHome: ["Use this address?", "This connection isn’t encrypted. Others on your home network could see the stills and lines it sends.", "Use it", "Cancel"],   // asked once for each such address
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
    words: "Words known only from the subtitles are silenced at an estimated moment, so part of one may still be heard.",
    phone: "Add a phone for going through scenes", tv: "Add a TV or tablet for watching",
    scan: "Point the phone’s camera at this, or open the address in its browser and type the code.", type: "Open this address in the TV’s or tablet’s browser and type the code.",
    code: "Code", left: s => `It works once, for ${Math.max(1, Math.round(s / 60))} more ${Math.round(s / 60) > 1 ? "minutes" : "minute"}.`, qr: "QR code with the address and the code",
    paired: "Paired devices", none: "No device is paired.", role: { review: "goes through scenes and watches", watch: "watches only" }, seen: d => `last here ${d}`, remove: "Remove", use: a => `Use ${a} instead`,
    tv_note: "The TV gets the edited film only; the removed parts are never sent. A phone for going through scenes does show what was found.",
  },
};
