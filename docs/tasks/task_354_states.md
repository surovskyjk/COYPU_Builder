# T-354 · States: empty, working, out of date, refused, failed

Part 4e of the redesign to the COYPU manual (T-345 to T-353), with its parts *Nothing here yet*, *Out of date*, *Messages* and *Signs of a
state*. Builds on T-353.

## Why

Every panel says in its own way that it has nothing yet, that it is waiting, that its numbers are old or that something went wrong: a grey
sentence, an orange one, one word. An error is told from a warning by its colour alone. A failed save is a window that one click closes, and
after it nothing says that the work is not on the disk.

## Contract

- `StateNote` (`coypu_core/look/state_note.gd`), one note for the five states:
  `kind` (`EMPTY`, `WORKING`, `OUTDATED`, `WARNING`, `FAILED`), `title`, `text`, `say(kind, text)` (hidden without words),
  `add_action(button)`, `fade(tree, old)`.
  - Empty: quiet ground, no sign. Working: the sign *running*. Out of date: dashed edge, the circular arrow, no colour. Warning: triangle.
    Failed: octagon.
- `CoypuLook.sign_of(state)`: the manual's signs, copied by `tools/update_look.py` into `coypu_core/look/signs/`.
- `SignBox` gives the theme's `ErrorLabel`, `WarningLabel` and `SuccessLabel` their sign, so every label of these kinds in the app has it
  without a change of its panel. A label without words is hidden; `ThemeText.say(label, text)` does both.
- `OutdatedTree`, a table whose numbers are out of date, in grey.
- `SaveNotice` (`coypu_shell/ui/shell/save_notice.gd`): a failed save stands above the work until the project is saved, with **Save again** and
  **Save As…**. `ProjectFiles.save_failure()` and `save_failure_changed` carry the reason. The window stays only for a user who is leaving the
  project, by closing, New or Open, or who saves from a window that would hide the notice. **Save again** repeats the same save, after Save As
  to the same new file. Without unsaved changes the notice can be closed.

## Where

History, Layers, Review, Library, the cable and the drainage table, the list of issues, the check report, the checks under the properties, the
cross-section, the quantities with their estimate and comparison. The place of each note is the one its sentence had.

The quantities and both lists of the checks offer the way on in the note: **Compute again** and **Run checks**. They call what the ribbon calls.

The rows of the issues and of the check report carry the manual's signs in place of a coloured disc: octagon, triangle, and the outlined
triangle with a tick for an issue accepted with a reason. News has no sign in the manual and stays a disc.

## Decisions

- *Out of date* was *zastaralé* in Czech; the manual says *neaktuální*. The interface and the Czech user manual now say it everywhere.
  Exported reports and drawings keep their words.
- An old result can still be exported. The manual forbids it, but that would take away something people can do today, so Jakub decides.
- The Profile, Trains and Timetable tabs keep their sentences: their new arrangement waits for an answer.
- The headset checklist keeps its round marks; it only gains the signs in its sentences.

## Acceptance

1. Each state is told by a sign or an edge and by words, never by a colour alone; words 4.5 : 1 and signs 3 : 1 on the note in all four themes.
2. No sign stands without words.
3. Old numbers stay, in grey, with the way to compute them beside them.
4. After a failed save the message stays through other messages and changes, and goes with a save that succeeds.
5. No calculated value, file or setting changes.
