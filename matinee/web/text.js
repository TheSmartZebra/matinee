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
  more: { title: "Settings", open: "Settings", close: "Close" },
  tv: {
    film: "The edited film", full: "Full screen", altered: "This film is altered from what its director or copyright holder intended.",
    failed: "The film can’t be shown right now.", cant: "This browser can’t play the film. Try another one, such as Chrome, Firefox or Safari.", lost: "Lost the connection to Matinee. Trying again…",
  },
  lock: {
    title: "Locked", head: "Parent lock", pin: "PIN", open: "Unlock", parents: "For parents",
    film: "Only the edited film can be watched while Matinee is locked.", none: "Enter the PIN to use Matinee.", watch: "Watch edited",
    what: "With a PIN, children can watch the edited film but not the original, change what goes, save a copy or open other films. Matinee locks when it starts and after 15 minutes without use.",
    reset: f => `It stops children, not experts. If you forget the PIN, close Matinee and delete this file: ${f}`,
    choose: "PIN, 4 to 12 digits", new: "New PIN, 4 to 12 digits", again: "The same once more", now: "Your PIN now",
    turnOn: "Set a PIN", turnOff: "Turn the lock off", change: "Change the PIN or turn the lock off", save: "Change the PIN", lockNow: "Lock now",
    stays: f => `“${f}” can then still be watched, edited.`, nothing: "No film can be watched then. Open one first to allow it.",
    differ: "The two PINs aren’t the same.", saved: "The PIN is set. Use “Lock now” when you hand the computer over.", dropped: "The lock is off.",
  },
};
