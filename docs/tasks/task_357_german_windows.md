# T-357 German, part 2: every other window, VR and the tutorial

Part 1 (T-356) brought a third language and the 2,249 texts of the main window. This part translates the 3,219 texts that were left,
so the German interface is complete on the client's side. Part 3 is the 1,929 messages of the backend.

## Contract

- `client/locale/de.po` holds all 5,468 texts of the client. The check still allows it to miss some until part 3 is in, so that a
  repair made meanwhile needs no German text to pass.
- `# check: ...` marks the terms to confirm, as in part 1.
- Settings says what is still English: the messages of the calculations and the names of the library.
- Two faults of the layout that the pictures showed are repaired, in every language: the hint of the strip along the line wraps
  instead of running out of its panel, and a dock whose body grows is laid out again, because the checks lay over the last rows of
  the properties of a corridor surface.

- A third fault, older than this task, came out in the pull request's own checks: the Inspector made an addon's section again while
  somebody typed in it, and the number was lost or went to another field. The panel now waits until Enter, or until the field is
  left, as it did for its own fields.

## Acceptance

- `check_catalogue.py`: 0 problems, 5,468 of 5,468 texts in German.
- A text that names a button quotes the German name of that button, and the `[Button]` references of the tutorial are unchanged.
- `test_german_catalogue.py`, `test_language.gd`, `test_czech_fits.gd` and the tests of the tutorial pass.
- Pictures of the windows in German at 1280 × 720.

## Decisions

- The tutorial tells the user to search for "street lamp": the library's names come from the backend, which has them in English and
  Czech only. Part 3 may add German ones; they are a change of the backend.
- "Duty" is Umlauf, "layover" is Wendezeit, "stagger" is Seitenverschiebung.
- Where the full term does not fit its column, a shorter word stands there: Verzerrung (map scale), Höhen (height system), "Alle" for
  all tracks, "Jeder Verkehr" for all modes, "Umkehren" for flip direction.
- Names of other programs and formats (IFC, LandXML, OpenXR, FFmpeg) stay as they are.
- No translation service and no new dependency were used.
