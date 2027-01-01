# T-326: VR in every project, and closing the VR software costs nothing

**Milestone:** P4.M4. **Depends on:** T-313, T-325. **ADR:** 0003, 0014, 0026. **Beside it:** T-327 owns the driver's cab.

## Context

The first real session with a headset showed six faults.

1. The VR software was closed. It told Builder to quit and ended the process 5 s later, with the user's project in it.
2. The backend lived on, with 1.1 GB of memory, although `serve --exit-with-parent` exists. There is no autosave.
3. Nobody knows what that memory holds, or whether it grows.
4. The sample project has no terrain, so jumps and markups in VR had nothing to land on.
5. The button labels sometimes missed their button.
6. The user started inside a vehicle.

The engine gives a script no way to let go of the VR runtime: its OpenXR instance ends with the process. So *staying open on the desktop*
means a new process that takes over the project before the old one is ended.

## Preconditions

T-313 (Enter VR restarts the app, `XrRestart`), T-325 (the tour), T-166 (the working copy), T-146 (the app's session).

## Deliverables

- `coypu_document/recovery.py`, `coypu_protocol/messages_recovery.py`, `coypu_server/recovery_handlers.py`, `paths.recovery_dir()`.
- `coypu_cli/__main__.py`, `coypu_server/{watchdog,app,handlers,session,features}.py`, `coypu_document/{store,working_copy}.py`, `coypu_mcp/exclusions.py`.
- `coypu_protocol/messages.py`, the link context in `coypu_server/{session,steps,reference_*,project_pack}.py`, `coypu_server/message_keys.py`, `coypu_viewport/playback/playback_controller.gd`.
- `coypu_core/{core/backend,core/cli_args,ipc/process_supervisor}.gd`, `coypu_shell/ui/shell/project_files.gd`,
  `coypu_shell/ui/dialogs/recovery_offer.gd`.
- `coypu_xr/{xr_session,xr_start_place,xr_rig,level_ground,pointing_collision,teleport_arc}.gd`, `modes/walk_mode.gd`,
  `desktop/{xr_desktop,xr_restart}.gd`, `guide/{xr_tour,xr_tour_ground}.gd`,
  `hands/{xr_button_labels,xr_runtime_models,xr_hand_model}.gd`, `testing/mock_xr_interface.gd`, `client/scene/main.gd`.
- Tests, ADR 0003, 0014 and 0026, the manual (en, cs), `docs/xr/headset_sessions.md`, both catalogues, the generated protocol documents.

## Contract, in this order

1. **The backend ends with the app.** The supervisor starts it with `--exit-with-parent <the app's pid>`. A backend that a launcher stands
   between (`uv run`) watches the app itself, not its own parent; a process that has ended but was not collected yet counts as gone.
2. **The recovery copy.** Unsaved work of the *app's* session outlives every end that the user did not choose.
   - While a project is open, its store holds `session.json`: name, path, the file's size and time, and the history position the file holds.
   - *Unsaved* means that the working copy's position is another one than that. What an open read differently is not the user's work.
   - When the session ends (the app closed or died) or a later start finds the store of a dead backend, unsaved work moves to
     `<app data>/recovery/<id>/`: `project.coypub`, a complete project file, and `record.json`.
   - *Don't save* in the close prompt keeps nothing, and neither does opening another project after the prompt.
   - A copy is kept 30 days, and at most the 10 newest are.
   - Methods, for the app's connection only and never for a program over MCP:

     | Method | Params | Result |
     |---|---|---|
     | `project.close` | `keep: bool` | `kept: bool`, `recovery_id`, `unkept` |
     | `recovery.list` | none | `copies: [{recovery_id, name, path, kept_at, size_bytes, file_state}]`, newest first; `waiting: int` |
     | `recovery.open` | `recovery_id` | the project, as `project.open` gives it; unsaved |
     | `recovery.delete` | `recovery_id` | `deleted: bool` |

     `file_state` is `same`, `changed`, `missing` or `none` (never saved). `recovery.open` opens at the original path when the file is as it was
     and its lock is free; otherwise it opens without a path and says why, so a save never overwrites a newer file unasked. Linked files are found from
     the original folder either way. The copy goes once
     the project is open: the open project keeps it safe from then on.
   - At the next start, and after a backend that ended by itself, the app offers the newest copy: *Open it*, *Delete it*, *Later*.
3. **The VR software closes.** `XrSession.runtime_quit` comes once, in VR or on the desktop, when the runtime ends its session for good. Builder
   leaves VR, keeps the view, has the project's unsaved work kept, starts itself again as a normal desktop app and ends, all within 5 s. The new
   app opens the unsaved work, or the file, shows the same view and says what happened. It asks nothing. When the backend does not answer
   within 2 s, the copy is made by the next start instead.
4. **Memory.** Measured with the sample: opening and closing, entering and leaving VR, long play. Growth is repaired and held by short tests.
   Libraries that reserve memory for each processor core are told to use one thread, for the whole process tree.
5. **Ground everywhere.** In a project without terrain, a ray in VR that hits nothing else meets a level plane at the height of the line VR
   is on, at its point nearest to where the ray lands. A jump and a markup take it. In a project with terrain nothing changes. While the
   tour runs in a project without terrain, a made-up ground is drawn beside the line; it is never part of the project.
6. **Labels on the drawn button.** With the runtime's own controller drawn, a label points at that model's button. When the model does not say
   where its buttons are, our own controller is drawn on that hand instead.
7. **The start.** VR begins beside the track with the train in view, and never inside a vehicle, a building or a structure. A VR that the
   runtime only interrupted goes on where the user was, as before.

## Invariants

- The working copy and the save are as in ADR 0014. A recovery copy never touches the user's file.
- The client computes no geometry of the project. The level plane and the tour's ground are display only.
- No session token in a file, a log or an argument.

## Acceptance criteria

1. A backend whose app is killed ends within a few seconds, directly and under a launcher, and leaves a copy of the unsaved work and none of saved work.
2. A copy opens with the same content, history and links; a changed or missing original is not overwritten; a damaged copy is refused by name.
3. The mock runtime's quit leads to exactly one hand-over, in VR and on the desktop, within 5 s, also with a backend that hangs.
4. Ten rounds of open and close, and ten of entering and leaving VR, leave the counted objects where they were.
5. In the sample: a jump lands and a markup is placed in VR; the tour runs from start to end on its ground; the project's revision is unchanged by both.
6. Labels meet the drawn button on a model whose buttons stand elsewhere than ours, and a model without named buttons is not drawn.
7. With the camera in the cab, above the train, and far away, VR begins outside every car's box, beside the track, facing the train.

## As built

- **Work without a copy is told apart from saved work.** `project.close` answers `unkept`: `waiting` when unsaved work could not be moved and stays in its store for
  the next start, `lost` when not even a note of it could be written, and an empty text when nothing was unsaved. `recovery.list` counts in `waiting` the
  projects whose work could not be moved yet. The app that takes over says so in a dialog, and says that the project is as it was only when it is.
- **The note is kept in memory too.** One that could not be written is written again before the next change and at the end. A store with unsaved work is
  never discarded: it is left where it is when the work cannot be moved.
- **A change without a history entry.** When a write of the working copy failed, the copy is written from memory later, without an entry. The note then has no
  position, so the work counts as unsaved. The end of the app writes such a change before it makes the copy.
- **Not kept:** a new project without a change (its coordinate system or its template alone are not a change; the app that takes over says so), and what an open
  read differently from the file, which is not the user's work and is read the same way again.
- **The user's files are looked at for 2 s in all.** One whose drive does not answer counts as `missing`, so its copy opens without a path.
- **The app that takes over has used up the offer.** Copies of an earlier time are offered at the next start, never over the project just opened.
- On Windows the locks of a killed process are let go some milliseconds after it is gone. A rescue in that moment leaves its store for the next one.

## Out of scope

Autosave while working; more than one copy offered at a time; moving to another runtime without a new process; the driver's cab (T-327).

## Verification

The CI gates; the tests of `coypu_xr`, `coypu_core`, `coypu_shell`, the store and the server. What only a headset shows is listed in
`docs/xr/headset_sessions.md`.

## Report back

The decisions taken, the memory measured, what was found, and the checks that need the headset.
