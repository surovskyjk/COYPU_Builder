# T-323: A guided tour of the app

**Milestone:** Phase 4, interface. **Depends on:** T-299, T-306, T-315. **ADRs:** 0010, 0019. **Beside it:** T-325 is the tour inside VR.
The manual is a reference. The user asks for a walkthrough beside it: a person who has never seen the app learns it by doing, inside the app.

## Contract, in this order (cut from the end)

1. **An engine for lessons**, in its own addon `coypu_tour`. A lesson is data (one JSON file each): steps with a title and a text (keys of
   the catalogue), a target control, and a condition that ends the step. Targets and conditions are names in one registry, each with a
   test that it exists. No step ends by a timer.
2. **How a step looks.** A card beside the target, a ring around the target, the rest of the window a little darker but usable. The card
   shows *step 3 of 8*, the text in at most three short sentences, *Back*, *Skip this step*, *Show me* (the app does the step itself
   where it can), and *End the tour*. It never covers its target, follows it when the window or a dock changes, and stays inside the
   window at 1280 × 680. If the target is hidden, the card says how to bring it back.
3. **It never harms work.** A lesson that needs a project works in a new, unsaved one or in the sample, and asks before it leaves an open
   one, by the usual question about unsaved changes. Escape hides the card, and a small button brings it back.
4. **The lessons**, each 2 to 5 minutes, in this order:

   | Lesson | What the user does |
   |---|---|
   | 1. Look around | opens the sample, moves, turns and zooms the view, plays the train, rides in the cab, picks a look |
   | 2. A line of your own | starts a project with a place, draws a line, sets a radius, reads the profile, gives it a section, builds the corridor |
   | 3. Section and volumes | reads the cross-section at the cursor, changes a parameter in one region, rebuilds, computes quantities |
   | 4. Things along the line | places an object, puts signs or masts by a rule, runs the checks, goes to an issue |
   | 5. Trains and timetables | adds a vehicle, computes a run, opens the timetable's tables |
   | 6. Drawings and exports | makes a sheet, adds a legend, saves a PDF, exports IFC |
   | 7. VR | checks the headset with the helper (T-324), learns the buttons, enters VR |

5. **Where it is found.** *Tutorial* on the Start card, first for a person who has no recent file, and in the Help menu with a tick beside
   each finished lesson. It is offered once, never opened by itself. The progress is kept in the user's settings; *Start again* resets it.
6. **The same words outside.** A new manual chapter 41, *Walkthrough* (en, cs), is written by a tool from the lessons' own data, with one
   picture per lesson, and a gate checks that it is fresh.

## Limits

Plain words, short sentences, no jargon that the step does not explain. Texts through `tr()` with their Czech, numbers through `Fmt`. No logic in
`.tscn`. The tour adds nothing to the start-up time beyond 5 ms and holds no reference to a feature's private members.

## Acceptance criteria

1. One live test per lesson that performs each step's real action (clicks and keys) and sees the tour advance by itself; it fails when a
   control is renamed or a command changes. *Show me* of every step that offers it is run once.
2. Placement tests of the card over the window sizes, the interface scales and both languages; no text cut off.
3. Pictures of three steps in each language, at 1280 × 800 and 1920 × 1080.
