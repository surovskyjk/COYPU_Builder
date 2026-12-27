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

## As built

- **`coypu_tour`** (uses `core` and `shell`): `TourLessons` reads `lessons/*.json`, `TourRegistry` holds the names of targets,
  conditions and actions, `GuidedTour` runs a lesson, `TourCard`, `TourRing` and `TourPlacement` draw it. The names a feature alone knows
  come from `client/scene/tour_wiring.gd` (project, view, drawing, corridor) and `tour_work_steps.gd` (lessons 3 to 7).
- **A step ends by a condition only.** A condition with a `start` compares with what it was as the step began; one without can hold already,
  and the card then says so and offers *Next*. A step whose `requires` fails says what is missing, and its *Show me* is disabled.
- **The user's work is safe by one rule**, `GuidedTour.may_touch()`: the tour sends a command only while the open project is the one the
  lesson opened or the tour is making, by its id, and never while another is coming in. `TourRegistry.run` asks it before every action and
  `TourWiring.wait` after every wait. Let past it are only *New*, the three that open a project through `ProjectFiles`, and the headset helper.
- **A project the user makes in lesson 2 is taken over** only when it was made with *New* after the step began, has no file and nothing in it.
  *End* also ends the making of the practice project, which then stays with the user as it is.
- ***Show me* presses only what the user could press** (`TourRegistry.press`); else the card says why not.
- **The user's settings go back** as the user leaves a lesson: the look, the camera, the page, the tab under the view and the train's play.
  They also go back when the window is closed in the middle of one.
- **The state lives in statics**, because the scene is made new with every project. Entering VR starts the program again: a step marked
  `restarts` is kept in the settings until the lesson goes on.
- **The practice project** is a tram line of about 550 m in an empty project. It is made after a yes on the card, and the project files ask
  about unsaved changes. Another project opened in the middle of a lesson is left alone: the card offers to go back to the practice.
  It is the tour's only as long as it is open: saved, closed and opened again it is the user's.
- **Lesson 3 begins with ground**: *Show me* writes a small made-up surface to the app's own folder and imports it, so cut, fill and slab
  are real amounts. The line keeps the tram section: the Inspector lists only sections of the line's own mode.
  Then a dimension changes along the track (T-321): the user finds *Formation below rail*, chooses *Change from here to there…*, types
  +20 cm and follows the stretch, marked in the profile. That takes no region of its own, so the lesson no longer splits one.
- **The card** goes to the first side of the target with room, then to the corner that hides least of it. The tests of every step
  allow no overlap. The map's card (T-328) gives way: the card goes beside it while it can, and else the map folds. Every text is laid out at its full height, so the card grows and its text is not cut.
- **Things along the line** has one step more than the table above: the user asks for a speed the curves are too sharp for, so the checks
  have something to show.
- **Drawings**: the app shows the first sheet by itself, so the step asks for another one, on the low *Timeline* tab, which leaves a
  sheet more height. Every sheet has its legend already, so the user adds a key plan.
- **A dialog that a step points into** gives up its hold on all clicks, so that the card beside it works; it gets the hold back
  when it closes.
- **Help menu**: the lessons with a tick, *Forget the finished lessons* (the contract's *Start again*),
  *Connect a headset…* (the ribbon's command `vr.connect`) and *Manual (F1)*.
- **Chapter 41** is written by `tools/gen_walkthrough.py` from the lessons; `backend/tests/test_walkthrough_doc.py` checks it and
  its pictures (`client/tools/capture/scenarios/tour_manual_1280.json`).
- **Faults of the app found by the lessons and fixed here**: a scene that opened after the project's runs were read had no train
  (`main.gd`); the Inspector kept saying that a design has no section region after the offered one was added, and *Parameter
  overrides* freed its own button inside its press (`coypu_cross_section`).
