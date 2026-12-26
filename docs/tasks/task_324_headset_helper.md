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
      what to do. It says beforehand that this starts the headset's own software. It ends within 30 s in every case.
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
