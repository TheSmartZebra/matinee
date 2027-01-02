# Matinee

Makes a family version of a film you own. Matinee watches and listens to the whole film, shows you everything it found, and saves a new copy without the parts you don't want. The original is never changed.

- **Scenes**: about 40 kinds, from fighting, blood and monsters to kissing and drinking. Pick an age, or set each kind yourself. What was found stands in a list beside the film, and every change can be undone.
- **Not only cutting**: a scene can also stay blurred, without voices, or a little darker and quieter. A line the story needs can stay while another picture of the film is shown.
- **Language**: 11 levels, from the F-word down to "oh my goodness". A word is lifted out of the voices while music and background carry on. If you like, "oh my God" keeps its "oh my".
- **Your own cuts**: mark the first and the last picture, frame by frame if you like. Matinee hides the joins as it does its own.
- **Flashing lights** (switch it on in Settings): measured against the limits used for television, with a warning before you watch; cut them or even out the light. A help only, not a medical test.
- **"My child is scared of…"** (switch it on in Settings): spiders, snakes, clowns, the dark and more, on top of the limits. Some of these are only rough help, and marked so.
- **Joins**: cuts land on the film's own camera cuts where possible, the film's own dissolves and fades stay whole, and the sound is carried across; loud music rings out instead of stopping dead. Each join gets a grade and a preview.
- **Watch edited**: plays the film without the parts you don't want and saves nothing. It uses Matinee's small working copy of the picture.
- **Quick review**: goes through what was found one scene at a time, in the window or on a phone at home. A TV or tablet at home can play the edited film in its browser. While watching, words known only from the subtitles are silenced at an estimated moment.
- **Ten minutes first**: try your limits on a short stretch before the whole film.
- **For parents**: a one-page summary to print, subtitles without the removed words, and a skip list for Kodi.
- **Rough guides**: says when so much would go that the film is probably not for that age, and lists the biggest gaps. Both can be wrong, and saying nothing is no approval.
- **Private**: it all runs on your computer. A more careful second look can use a free model on your computer, your Claude Code sign-in, or an Anthropic, OpenAI, Gemini or compatible key. Only an online second look sends anything about your films: small still pictures and lines of dialogue. Apart from that, Matinee itself goes online only to ask for the number of the newest version, to download that version when you choose "Update now", and to fetch the optional on-device second look if you choose it. Its window is a browser part: Microsoft WebView2 on Windows, and on Linux the Chromium-type browser you have. These may contact their makers (Microsoft, Google) by themselves, for updates or settings for example. Matinee switches off what it can and gives them nothing about your films.

## Install

| | File | First start |
|---|---|---|
| Windows 10/11 | [MatineeSetup.exe](https://github.com/TheSmartZebra/matinee/releases/latest/download/MatineeSetup.exe) | Windows may say "Windows protected your PC": More info > Run anyway. If Smart App Control blocks it, there is no such button |
| macOS 13+, Apple or Intel chip | [Matinee.dmg](https://github.com/TheSmartZebra/matinee/releases/latest/download/Matinee.dmg) | System Settings > Privacy & Security > Open Anyway |
| Linux, 64-bit | [Matinee-linux.run](https://github.com/TheSmartZebra/matinee/releases/latest/download/Matinee-linux.run) | Run `sh Matinee-linux.run`; no root needed. `--uninstall` removes it |

Both warnings appear because the files aren't signed with a paid certificate. Everything needed is inside the file, and it takes about 5 GB of space in all. Matinee opens in its own window. On Windows that uses WebView2, which is part of Windows 11 and nearly every Windows 10; on Linux, an installed Chromium-type browser or WebKitGTK. The on-device second look is a separate 3.4 GB download, offered in the app.

To check a download, compare it with `SHA256SUMS` from the [same page](https://github.com/TheSmartZebra/matinee/releases/latest): `certutil -hashfile MatineeSetup.exe SHA256` on Windows, `shasum -a 256 Matinee.dmg` on a Mac, `sha256sum -c --ignore-missing SHA256SUMS` on Linux.

## Good to know

- Speech is checked for swearing in English. Lists for Spanish and French films are included too, but they haven't been checked by native speakers, and hearing those languages hasn't been tested much. Matinee's window speaks English, Spanish and French; the two translations haven't been checked by native speakers either. Corrections to `matinee/web/languages.txt` and `matinee/tongues.py` are welcome.
- No scan is perfect. Look through the lists before showing a film to a child.
- A cut can't always be hidden: continuous music or a single long shot may give it away. Matinee marks those joins "Worth checking".
- Once a day, Matinee asks GitHub for the number of the newest version. Nothing about you or your films is in that request, and it can be turned off in Settings. "Phone and TV at home" is off until you switch it on; it isn't encrypted and is meant for your own home network.
- For films you own, for your own use at home. Don't share, sell or publicly show edited copies; you are responsible for having the right to make one. In the US, the Family Movie Act covers skipping and muting while you watch, as long as no edited copy is saved. A saved copy falls outside it, and other countries differ. "Watch edited" and the Kodi skip list make no copy. This isn't legal advice.
- Matinee is not affiliated with or endorsed by any film studio or rating body.
- Films with copy protection can't be opened, and Matinee doesn't remove protection.

## From the command line

    matinee cli FILM --age kid --review local --out "Film (family).mkv"
    matinee cli FILM --age toddler --list

## Build

    python pack/build.py windows
    python pack/build.py linux
    python pack/build.py mac      # then pack/stage-mac/make-dmg.sh on a Mac

Tests, as tried on Ubuntu 24.04 with Python 3.12:

    pip install -r tests/requirements.txt
    python -m unittest discover -s tests -t .

They also need `ffmpeg` 8 (with Ubuntu's own 6.1 some sound and colour checks fail) and, for a few, `node`. Tests for which something is missing say so and are skipped.

MIT licence; parts by others are listed in `THIRD-PARTY.md`.
