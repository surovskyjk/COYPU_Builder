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
