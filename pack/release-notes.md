Matinee finds the scary, romantic, violent or sweary parts of a film you own and makes a family version. It runs on your own computer.

| Your computer | File |
|---|---|
| Windows 10 or 11, 64-bit | `MatineeSetup.exe` |
| Mac, macOS 13 or newer | `Matinee.dmg` |
| Linux, 64-bit Intel or AMD | `Matinee-linux.run` |

Windows and macOS warn the first time because Matinee isn't signed with a paid certificate. [What to do](https://thesmartzebra.github.io/matinee/#install)

**New in 1.1.1**
- The parent's summary is laid out anew: what is in the film and what is left after your edit at a glance, what parents should know, and questions to talk about afterwards. It has some color on the screen, and hardly any ink is needed to print it in black and white.
- **Update now**: when there is a newer version, Matinee can download it, check it, install it and open again by itself. Nothing is downloaded before you say so. To get from an older version to this one, run the installer once more.
- You choose the language of the window when you install Matinee on Windows, or when you first open it on a Mac or Linux. Matinee still hears by itself which language a film is in.
- **Show and Sort** above the list of scenes: show only some types, such as violence or sexual scenes, or only some strengths. Sort by time, strength, length, how sure Matinee is, or type. "Keep all" and "Cut all" change everything that is shown, and undo takes it back.
- Fixed: "Save as my usual settings" saved them, but then showed an error.
- Clearer names, as film guides use them: violence and gore, sex, romance and nudity, bad language, and very mild, mild, moderate or severe. While a film is scanned, Matinee says what it is doing right now.
- After an update, Matinee shows once what is new. You find it again in Settings.

**New in 1.1.0**
- Changes after a scan show at once, also on a long film. Before, each one could take seconds.
- The scenes stand in a list beside the film. What you changed yourself comes first, and what you have looked at gets a small tick.
- "What goes" is much shorter and begins with what is in the film. It shows the words really said in the film, each with a tick.
- Undo and redo, and keys for nearly everything. Press ? to see them.
- Your own cuts: set both ends picture by picture, change them later, and let Matinee hide the joins. What you marked always goes.
- You choose how many seconds are played before and after a scene, apart for picture and sound.
- Flashing lights, sudden loud sounds and "My child is scared of…" are off in new films until you switch them on in Settings. **If someone watching has epilepsy, switch on Flashing lights.** It is a help only.
- Age 6 is a little gentler with mild words in new films. Films you opened before keep their settings.
- "Not right" marks a find that was wrong. Nothing is sent by itself; you can save the list or open a report page.
- New scans make fewer mistakes, and pieces of one scene are shown as one. **A film you scanned before keeps its finds and its cut exactly as they are.** Under the film, Matinee offers to check it again. It first shows how many finds would go and how much more of the film would stay. Nothing changes before you say yes, and you can bring everything back, also another day.
- Your choices from earlier versions stay, and a copy of them is kept before the first change.
- Scanning a new film is quicker on Linux when the computer has a suitable graphics chip and more than 14 GB of memory: a film of 2 hours 20 minutes took 25 minutes instead of 43 on our test laptop. Matinee first checks that the chip gives the same results, and otherwise works without it. On Windows and Mac only a smaller part is quicker, and we haven't timed it there.

**New in 1.0.1**
- On Linux, 1.0.0 sent usage data to Microsoft, although we had said that Matinee does no such thing. We are sorry. It came from a Microsoft library inside Matinee (onnxruntime). 1.0.1 switches this off. 0.1.1 has the same version of the library, so it is very likely affected too. We found no sign of it in the Windows and Mac versions.
- What we saw in the messages we could read, one at installation and one at each start: a lasting id for the computer (hashed), an id for the session, the full path of Matinee's Python, which normally contains your user name, the versions of the system and the library, processor, memory and kind of connection. Microsoft also sees your internet address. No film name or folder was in these three messages. We couldn't read other connections.
- The library keeps that id in `~/.cache/Microsoft/DeveloperTools/.onnxruntime`. Other programs may use the same file, so Matinee leaves it alone. You can delete it by hand.
- Matinee's window is made by a browser part from Google or Microsoft, which may contact its maker by itself. 1.0.1 switches off what it can of that, and the README and help now say so.
- If your second look goes to an address of your own that starts with http://: on this computer nothing changes. For another computer on your home network, Matinee now asks once, because the connection isn't encrypted. Over the internet it needs https, and so does an address in a private network such as Tailscale.
- The window no longer comes up empty after you look at the summary and then change the language.
- On Linux, "Make the film" and "Preview join" work again when your other programs hold many pipes. Before, they said you had no permission.
- When something fails, the reason stays on the screen until you close it or the next thing works.
- Stop works much faster while a film is being made (usually within seconds, 37 seconds in one test of the Windows version), and a preview that fails leaves nothing running.
- Smaller things: the Kodi message says that kept lines are skipped there too, and `Matinee.exe --help` shows its text.

**New in 1.0.0**

Choosing
- Quick review goes through what was found one scene at a time, with a short preview, here or on a phone at home.
- A scene can stay but blurred (all of the picture or a part), without its voices, or calmer. All of this is off until you choose it.
- A line the story needs can be kept over another picture of the film.
- "Oh my God" can keep its "oh my", if you like. This is new: our test films hardly say it, so listen to the finished film.
- Ten minutes first: see on a short stretch whether your limits fit. Your choices come along to the whole film.
- If you keep deciding the same way, Matinee can ask whether that should be the rule. It never changes anything by itself.

For parents
- A warning before a film or scene with flashing lights plays. They can be cut, or their light evened out. This is a help only, not a medical test.
- "My child is scared of…" takes out spiders, clowns, the dark and more. Some entries are only rough help, and say so.
- A note when a film is probably not for the age you chose, and why. It missed films whose theme is the problem, so saying nothing is no approval. It never stops you.
- "Biggest gaps" lists the longest stretches that go, with a line that is lost. These are places to check, not proof that the story has a hole: on a film kept aside for testing it pointed at 9 of 27 lost key moments.
- A one-page summary to print, subtitles without the removed words, and a skip list for Kodi.

Watching
- "Watch edited" is smoother. In our tests the joins were nearly seamless, with less than a tenth of a second between the two sides, apart from blends, which take as long as in the finished film: on Linux with a Chromium-type browser, on a virtual Mac with macOS 26, and in the Windows version running in Wine. On Linux without a Chromium-type browser there is a short pause at each join. It plays Matinee's small working copy of the picture, saves nothing, and stops when the window is hidden.
- A TV, tablet or phone at home can play the edited film in its browser. This is off until you switch it on.
- While watching, words known only from the subtitles are silenced at an estimated moment.
- The film's own dissolves and fades are no longer cut in half, except where something marked lies in them: then they go too. Loud music rings out instead of stopping dead.

Languages
- The window speaks English, Spanish and French, and there are word lists for Spanish and French films. No native speaker has checked them yet.

Also
- Once a day, Matinee asks GitHub for the number of the newest version. It says nothing about you or your films, and you can turn it off in Settings.
- A scan stopped while finding camera cuts now really carries on where it was, and long speech that the first listen missed is listened to again to its end.
- If the computer stops while a film is being saved, the unfinished file is cleared away the next time you open that film.
- Other users of a shared Mac or Linux computer can't look into Matinee's working files.

To update, close Matinee and install it over the old version. Your films, scans and choices stay. An English film needs no new scan: flashing lights are measured when you open it, and "My child is scared of…" uses the scan you have. For a Spanish or French film, choose "Scan again" so that its swear words are looked for.

**Good to know**
- No scan is perfect. Look through the lists before showing a film to a child.
- Not yet tried on a Mac with an Apple chip, or on a real Windows computer (only in Wine, which runs Windows programs on Linux).
- On a Mac, open only films you trust: three security fixes of the video tool FFmpeg aren't in the Mac version yet, because its publisher has no build with them. The Windows and Linux versions have them.
- New scans may miss scenes in which an animal is hurt more often than before: in four of our test films 1.1.0 found one of four, 1.0.1 found all four. If this matters to you, look through the film yourself.
- Copy-protected films can't be opened.
