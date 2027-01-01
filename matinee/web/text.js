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
    goes: "Goes now", stays: "Stays now", muted: "Voices go now", mine: "your choice",
    nothing: "There is nothing to go through here.", nothingMore: "Choose another list above, or change your limits in the editor.",
    done: "You’ve been through them all",
    sum: (cut, mute, keep) => `${cut} ${cut === 1 ? "goes" : "go"}, ${keep} ${keep === 1 ? "stays" : "stay"}${mute ? `, ${mute} without voices` : ""}.`,
    left: n => `${n} skipped.`,
    keys: "Keys: C cut, M voices out, K keep, U undo, left and right arrow, space plays.",
    noPreview: "The preview couldn’t be shown. You can still choose.", making: "Getting the preview…", failed: "That choice wasn’t saved. Try again.",
  },
};
