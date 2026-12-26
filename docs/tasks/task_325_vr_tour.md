# T-325: A guided tour inside VR

**Milestone:** P4.M4. **Depends on:** T-313. **ADR:** 0026. **Beside it:** T-324 owns `coypu_xr/desktop/`, you own `coypu_xr/guide/`; T-323 is the desktop's tour.
*Show me how* teaches five hand movements. What is missing is the next ten minutes: what one does in VR with a railway design, with the
user's own hands, and without taking the headset off to read.

## Contract, in this order (cut from the end)

1. **Take the tour**, on the welcome panel and on *Help*, after *Show me how*. Chapters that can be started one by one and left at any time:

   | Chapter | What the user does |
   |---|---|
   | 1. On the track | stands beside the line at true scale, jumps 20 m along it, turns, comes back with *Recentre* |
   | 2. The ride | enters the cab, starts and stops the train, goes to the next stop, gets out beside the train |
   | 3. Measuring | measures between the two rails and is told what the distance should be about, then clears it |
   | 4. A remark | marks an object, picks a category and a text, saves it, sees its marker, and is told where it is on the desktop |
   | 5. The model | puts the line on the table, moves, turns and scales it, picks a place on it and walks there |
   | 6. Comfort | tries the turning, the dark edges, sitting, the text size, and keeps what suits |

2. **One card, always in reach.** The step's text stands on a panel that follows calmly: it stays 1.2 to 1.6 m away, a little below eye height
   and to the side of the free hand, never on what the user must look at, and never glued to the head. It holds at most two short
   sentences, the step's button drawn as on the controller (`XrActions`), *Skip*, *Back* and *End*.
3. **Pointed out in the world.** What the step speaks of is marked where it is: a ring on the ground for the jump, an outline or an arrow for the
   object to mark, the two rails for the measurement. If it is outside the view, an arrow at the card's edge shows the way.
4. **The step ends by the deed**, with a short tap in the hand, never by time. A step that the project does not allow is left out with one
   sentence: no run, no cab chapter. Nothing in the tour changes the project except the remark, and the tour offers to delete it again.
5. **For everyone.** Left-handed, seated, the three text sizes, both languages. A user who takes the headset off comes back to the same step.
6. **The desktop's mirror** shows the step's title, so a person beside the user can help.

## Limits

ADR 0026 stands: nothing moves the view but the user; at most 0.6 ms of GPU time and 40 draw calls more. Text at least 1.0° high, targets at
least 2.5° wide. The five steps of *Show me how* stay as they are. The recorded route plays without any of it.

## Acceptance criteria

1. Unit and live tests with the mock headset: every chapter done from start to end by scripted hands, right and left; every step's condition
   true only after the deed; a chapter left out for each missing thing; headset off and on again in the middle of a step.
2. The card's place over a grid of head poses, seated and standing, in walk, cab and table: in reach, legible by its angles, and off the
   marked thing.
3. Pictures through the mock's eye of one step per chapter, en and cs. Chapter 30 (en, cs) gains *The tour*; `docs/xr/headset_sessions.md` its checks.

## As built

- **Files** (`coypu_xr/guide/`). `xr_tour.gd` runs the chapters, `xr_tour_chapters.gd` holds their steps and every word, `xr_tour_steps.gd`
  what each step waits for, needs and points out, `xr_tour_card.gd` where the card stands, `xr_tour_card_ui.gd` what is on it,
  `xr_button_glyph.gd` the drawn controller, `xr_tour_marks.gd` the marks and `xr_tour_line.gd` the places along the line.
  `pointed_surface.gd` is what the wrist panel and the card share: a quad with a viewport that the ray can press.
- **Taking it.** *Take the tour* opens a page with the six chapters. A chapter that the project does not allow is grey there with its reason, and
  is passed over when the tour comes to it, with every reason; the card names the next chapter that can be taken. One skipped as a whole is not taken. The fourth is called *A markup*, the word of the panel's button.
- **Pressing a chapter puts the user where it happens**, since that is what they pressed for, and stops the train: beside the track clear
  of the train; for the measuring at the sleepers' ends, facing the rails, because from 3.5 m away the ray skims over them; for the markup
  9 m before a mast or a sign. After that nothing moves the user but themselves. A step they left the place of, or whose tool they put away,
  says so and offers *Take me there* or *Switch it on*.
- **Deeds.** A step reads the state of the rig, not the buttons: a jump that came farther along the line, a train the user (not the taken-off
  headset) started or stopped, two points on two rails straight across. A second of *Well done* follows, then the next step.
  What is done within it counts for the next step, but for *Stop*, which counts from a second after its card. The measured result stays until *Next*.
- **The card** is in the tracking space, 1.4 m away and 9° below the eyes, on the free hand's side or beside what is marked. It stands
  still while it is looked at. After 0.7 s out of sight (over 62° aside, 14° too high or low, out of reach) it comes, at 45°/s at the most
  where it can be seen, and round the back rather than across the view. It gives way when it hides a mark, and fades before a head
  that walks through it. *Leave VR* is on every card beside *Back*, *Skip* and *End*.
- **Marks** are at most four, drawn over everything in one orange, which also frames the next button on the panel. An object's frame goes round
  the lowest 2.6 m of its tallest part, which is what the ray meets. `ObjectLayer.box_of` gives it.
- **Breaks.** With the headset off the tour waits. A VR that the runtime ended goes on at the same step; the user's own *Leave VR* forgets it.
- **A fault found on the way:** the table-top scaled the track and the ground only. The objects, the structures, the junctions and the cables hang
  beside the world node, so they stood at full size around the user. `XrTableMode` now takes those layers along, and `Origin`'s check allows it.
- **The markup** needs a project that is not open read-only. The tour knows every one it made, also after *Back*, and *Delete* on the last card, or
  later on the page with the chapters, deletes them all. A refusal is said on the card and the offer stays. A long error of the backend goes to the log only.
- **The second entry was black** (T-237): the headset's shading rates were taken once, and a target made later had none. `view_look.gd` takes them
  every frame (`VRS_UPDATE_ALWAYS`), since a new entry, render scale or sample count each makes the target anew. A capture now fails on a dark picture.
- **After VR** the 3D view kept the headset's size until the window changed, so clicks met other places: `XrSession` gives it its box's size again.
  In VR the view draws no 2D (`canvas_cull_mask` 0): labels, checks, plan marks and the tools' cards lie on the desktop's picture, not in the scene.
- **The desktop at the table.** `table_guard.gd` keeps clicks from the 3D view, with the reason in the status bar: a dragged handle would be committed
  at 1:500 of its way. A drag begun before ends as with Esc. The tools' ghosts are hidden there. The table is drawn behind everything (`table_top.gdshader`), so it covers no low ground.
- **Not done:** VR's ray meets no cable, at the table or at full scale: cables are no source of its collision. Structures are met, at the table too.
- **The drawn controller** has the stick on the outer side and the two buttons on the inner, after photographs; T-313 had them the other way round.
- **Tests.** `test_vr_tour.gd` takes every chapter by a scripted person (`testing/tour_user.gd`), right- and left-handed and 6 km from the base point;
  `test_vr_tour_card.gd` has the grid of 2 160 poses; `integration/test_vr_tour.gd` takes chapters 1 to 3 and 5 on the Kralupy line, and
  `test_vr_markup_bcf.gd` chapter 4 on the smoke project. The capture `vr_tour_1280` takes all six in the app itself, and checks each step.
- **Cost** in the app through the mock's eyes, medians: the card and the marks add 0.17 ms of graphics time and 5 draws, the layers now on the
  table 0.2 to 0.7 ms of the processor's time and 35 draws. The card's viewport draws only when something on it changes. What only the headset shows is in `docs/xr/headset_sessions.md`, *The tour*.
