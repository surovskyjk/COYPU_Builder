# T-324: A helper for connecting the headset

**Milestone:** P4.M4. **Depends on:** T-313. **ADRs:** 0011, 0026. **Beside it:** T-325 is the tour inside VR; it owns `guide/`, you own `desktop/`.
Today *Enter VR* says what is missing one message at a time, after a restart. The user asks for a helper that leads from "headset in its box" to "I am in
VR", and that finds the fault when it does not work.

## Contract, in this order (cut from the end)

1. **One window**, *Connect a headset…*, beside **VR** in the ribbon, in the Help menu, and as a button in every message that says why VR did
   not start. It has five steps with a mark each (done, to do, a fault, not known), and *Check again*:
   1. **The headset's software on this PC.** Which OpenXR runtimes are installed and which one is active, by the names their own manifests
      give. None: what to install. A manifest whose file is missing: said, with its path.
   2. **The connection.** Cable or wireless, chosen by the user, with short instructions for each. What can be known is checked: whether the
      runtime's program runs, and for the wireless way the PC's network (wired or not). The rest is told, not claimed.
   3. **The headset answers.** *Test the connection* starts a small separate process of the app in VR mode, which asks the runtime for
      the headset and ends by itself. The app and its project stay open. Its answer: the runtime's name and version, the
      headset's system name, the picture size per eye, the refresh rates, whether a session began; or the fault in plain words with
      what to do. It says beforehand that this starts the headset's own software. It ends within 60 s in every case; the
      user has 20 s to put the headset on, counted from the runtime's answer.
   4. **The controllers.** Seen by the same test or not, with their profile's name; how to wake them.
   5. **This PC.** Graphics card and its free memory, main memory, mains power. Each with a plain verdict and what to do: *Little memory is
      free. Restart the PC before a long session.*
   Then **Enter VR**, which restarts with the same project and view, as it does today.
2. **It never changes the system.** It writes no registry key, starts nothing without the button, installs nothing, and asks for no
   administrator rights. To change the active runtime it says where the runtime's own setting is.
3. **Facts apart from words.** One pure function turns the facts (registry, manifests, processes, the test's answer, the PC) into steps,
   states and advice. Everything that reads the system is behind one small class that the tests replace.
4. **The reference headset by name.** For the headset the manual names, the step 2 texts give the exact order of what to press on the PC
   and in the headset, for the cable and for wireless. Any other: the general text. Where a program's menus may have changed, the text
   names the goal, not only the button.
5. **A report to copy.** *Copy the report* puts the facts as plain text on the clipboard, without the user's name, folders under their
   profile, or serial numbers.
6. **When VR is on**, the window shows what the running session tells: runtime, refresh rate asked for and given, frame times, controllers.

## Limits

Windows first; on Linux the runtime's manifest is found at its standard places and unknown facts say *not known*. No product names in code
paths: names are data in one table. Nothing blocks the interface: slow reads run off the main thread. No new dependency.

## Acceptance criteria

1. A table test of contract 3 over at least 25 combinations of facts, each with its sentence, in English and Czech.
2. The test process against no runtime, a manifest that points nowhere, one that is no JSON, a runtime that never answers (stand-in), and a
   prepared good answer. **Never against the PC's own runtime.** No process is left behind.
3. Pictures: all good, no runtime, headset asleep, little memory; en and cs. Chapter 30 (en, cs): *Connect a headset* leads with the
   helper. `docs/xr/headset_sessions.md`: its first checks go through the helper.

## As built

Everything is in `client/addons/coypu_xr/desktop/`. `XrHeadsetHelper` owns the window, the reader and the test, and opens on `vr.connect`.

- **Facts apart from words** (contract 3). `headset_facts.gd` and `headset_probe.gd` read, `headset_advice.gd` turns facts into steps, and
  `headset_names.gd` is the one table of product names. An advice line has a key, a state and a text; a step's mark is its worst line.
- **The line at the top** (`next_of`) is what makes VR impossible, else what the running session or a fresh answer of the test says, else the first
  thing to do. What only makes VR run better (memory, a refresh rate) never stands before *Enter VR*. The sentence is not repeated in its step, and
  the blue button is the one that does it. The PC's own Wi-Fi and a public network are notes; the public network is not mentioned where the
  firewall's rules let the runtime's programs in.
- **The system is read by one hidden PowerShell process** which only reads and writes its answer to `user://headset`. It takes 3 to 5 s here, so
  the window opens at once and fills in. Each part is tried by itself: what cannot be read is *not known*. On Linux the manifest comes from its
  standard places, and the programs, the network, the cable and the power are *not known*.
- **The test** is the app's own program with `--xr-mode on` and the scene `headset_test.tscn`, because the engine asks for the runtime only when it
  starts. It writes what it knows to a file four times a second. `XrHeadsetProbe` reads the file and the engine's log, ends the process after
  57 s, on *Stop the test*, when the window closes and when the app closes, always by its own process id. The process also ends by itself
  4 s before that limit, for an app that crashed. The last log stays as `user://headset/last_test.log`. Windows refuses to replace the file
  while the app reads it, so the last word is tried again for a second and is also read from the file beside it. A runtime that closes
  under the test leaves no last word: the test has failed, and the headset does not count as asleep.
- **While Builder itself holds the runtime** (it was started in VR mode) the test's button is off, and the steps read the running session.
- **The 20 s to put the headset on** count from the runtime's answer, so a first start of the runtime of up to 33 s takes nothing from them. Only both
  controllers end the test sooner, because a runtime may call a headset on the desk worn.
- **After each answer,** and when the user comes back to Builder from another program (at most every 5 s), the PC is read again. *Check
  again* drops an answer after 5 minutes, or once the runtime's program has ended. Coming back drops only an answer that found the headset.
- **The test's button stands beside *Enter VR*,** so it is seen without scrolling, and the keyboard's focus is on the blue button.
- **A runtime that refuses to begin** is taken for a missing headset where step 1 finds no fault; nobody is sent to install it again first.
- **Once the headset has answered,** step 2 is done whatever Windows shows of the cable, and the list of what to press folds; after any
  other answer it stays open. While step 1 is
  not done, step 2 says so and gives no list.
- **The way of connecting is the user's choice,** cable first; nothing guesses it. It lasts as long as the app runs.
- **The report** leaves out the user's and the computer's name, the profile folder in all its spellings, and words of ten or more digits
  and capital letters that look like a serial number.
- **The tests never reach the PC's runtime:** each test process gets `XR_RUNTIME_JSON` with a manifest of the suite's own.

Not proven without a headset: everything after the runtime has started. `docs/xr/headset_sessions.md`, *Connecting*, lists what to look at.
