# T-311: Timetables in tables: the line's and the vehicle's

**Milestone:** Phase 4, operation. **Depends on:** T-295 (service plans), T-255. **ADRs:** 0017, 0019, 0028.
The user wants to enter many trips in tables like the two a transport company uses: the **line timetable** (*linkový jízdní řád*: stops in rows, trips in columns, both directions)
and the **vehicle timetable** (*vozový jízdní řád*: what one vehicle duty does all day, from the depot to the depot). A service plan (T-295) stays what is played; a timetable is where it comes from.
Two workers: **A** the model, the server and the files; **B** the client's tables and the manual. The wire contract is binding for both.

## Model (`coypu_design/timetable/`, entity kind `timetable`, stored as `run_plan` is)

    DayTypeDTO     code (1-8 characters), name
    LineStopDTO    stop_id: str|None, name, station: float|None, run_s (planned time from the stop before, 0 at the first), dwell_s, timing_point: bool
    LineDirectionDTO name, stops, run: PlanRunDTO|None       # the project's run that plays this direction, if any
    TimetableLineDTO id, number: str, name, mode, colour, directions (1 or 2)
    TripTimeDTO    arrival_s, departure_s
    TripDTO        id, line_id, direction: 0|1, number: int, day_types: tuple[str], departure_s, times: tuple[TripTimeDTO|None]|None, trainset_id: str|None, note
                   # times null: the line's planned times from departure_s; an entry null: the trip passes that stop without a stop
    BlockDTO       id, number: str, name, day_type, trainset_id: str|None, pull_out_s: float|None, pull_in_s: float|None, trips: tuple[str], note
                   # a duty of one vehicle on one day type; its trips in order of departure
    TimetableDTO   name, day_types, lines, trips, blocks

Times are seconds from midnight of the service day, up to 30 h, so 25:10 is ten past one of the next night. Limits: 40 lines, 5 000 trips, 1 000 blocks.

| Method | Params | Answer |
|---|---|---|
| `timetable.list` / `.get` / `.delete` | - / `id` / `id` | names, counts / the whole / revision |
| `timetable.set` | `timetable, id?` | makes or replaces it whole. One command |
| `timetable.edit` | `id, name?, day_types?, lines?, put_trips, drop_trips, put_blocks, drop_blocks` | a change of cells. One command, checked as a whole |
| `timetable.running_times` | `run_id` | per stop of the run: name, station, `run_s`, `dwell_s` as computed, to fill a line's planned times |
| `timetable.generate` | `id, line_id, direction, day_types, first_s, last_s, headway_s, number_from, number_step, trainset_id?` | the trips, **not stored** (the client shows and then puts them) |
| `timetable.make_blocks` | `id, day_type, line_ids, min_layover_s` | proposed duties covering every trip with the fewest vehicles, first in first out at each end; not stored |
| `timetable.check` | `id` | issues `{key, args, severity, trip_id?, block_id?, stop_index?}` and a summary per day type: trips, vehicles needed, vehicle hours, kilometres |
| `timetable.to_plan` | `id, day_type, from_s, to_s, plan_id?` | makes or replaces a service plan with the trips of the window that have a run; says which had none |
| `timetable.import` | `path, format: "auto"\|"csv"\|"xlsx"\|"gtfs", id?` | what was read, with a line and a reason for each row that was not; stored as one command |
| `timetable.export` | `id, path, format: "csv"\|"xlsx"\|"gtfs"\|"pdf", form: "line"\|"vehicle"\|"all", line_id?, day_type?` | the file |

Checks: a trip faster than its run was computed (with the seconds), arrival after departure, times that go back, two trips of one number, a duty whose trips overlap or start where the last did not end (by stop name), a layover below the minimum, a trip in no duty, and two vehicles
at one end stop closer than a stated gap (a note, not an error).

## A

1. Model, checks, commands, history texts, generate and make_blocks. 2. CSV and XLSX in the layout of the two printed forms, so that a table copied out of a spreadsheet reads back; `H:MM`, `H.MM`, `HHMM`, `|` and `-` for a stop passed by. 3. GTFS (the open exchange format: `stops, routes, trips, stop_times, calendar`; `block_id` is the
vehicle duty), written by the standard library's `zipfile` and `csv`, read with limits on size and rows. 4. PDF of both forms through `io-reports`. 5. `to_plan`. The plan's limits (60 services, 300 trains) stay; trips of equal run and headway become one repeated service. Cut from the end of 3 and 4.

## B

1. A **table editor** in the Trains area, as large as the bottom dock allows and also in its own window: tabs *Line* and *Vehicle*, a choice of line, direction and day type. Only the visible cells are drawn: 80 stops by 300 trips scroll at the display's rate.
2. **Typing as in a spreadsheet:** arrows, Tab, Enter, F2, Esc, Shift for a range, Ctrl+C, Ctrl+X and Ctrl+V as tab-separated text to and from any spreadsheet program, Delete, Ctrl+D fills down or right, `+5` on a selection shifts it by five minutes. `630`, `6:30` and `6.30` are half past six. A wrong value is marked in its cell and never stored.
3. *Add trips…* (first, last, every, numbers) with a preview, *Shift…*, *Copy to the other direction…*, *Times from a run…*, *Make duties…*. Vehicle tab: one duty per row group with its trips, depot times and layovers; a trip is moved by drag and drop or by typing the duty's number.
4. Issues beside the table; a click goes to the cell. The summary (vehicles, trips, kilometres) stays in sight. *Show as trains* makes the plan and opens the diagram of T-295. Import and Export with a report of rows not read.
5. Every edit is one step of undo. Texts Czech and English; manual chapter in both languages with one worked example.

## Acceptance criteria

1. A: a synthetic tram line, 24 stops each way, 220 trips, 11 duties: set, edit one cell (under 100 ms), check, export and import of each format gives the same timetable. A duty overlap, a trip too fast and a passed stop are each found. `make_blocks` gives the smallest number of vehicles on three hand-checked cases.
2. A: a hostile file (a ZIP bomb, a CSV formula, 10⁶ rows, a path in a ZIP name) is refused or made harmless. An exported cell never begins a formula.
3. B: unit tests of the parser, ranges, paste of 200 × 24 cells as one command, undo; the frame time of scrolling; captures of both tabs at 1280 × 800, English and Czech.
4. A plan made from the window 7:00 to 8:00 plays with the right number of trains.

## As built

### B, the client

- `client/addons/coypu_trains/sheet/`: `SheetGrid`, a table widget that knows nothing of timetables, on a `SheetModel`; `SheetPane` draws its cells on tiles of 8 x 16 cells that move with the scrolling, so a frame draws only what comes into sight; `SheetText` reads and writes the clipboard's tab-separated text with quoted cells.
- `client/addons/coypu_trains/timetable/`: `LineSheet` and `VehicleSheet` are the two models; `TimetableData` is the client's copy, `TimetableStore` changes it at once and sends the edits one after the other, each one `timetable.edit` and so one step of undo. A refused edit is told and the timetable is read again. The panel, its window and nine dialogs are beside them.
- The dock's tab is **Timetable**, 400 px high and at most half the window: `UiShell.add_bottom_tab` takes a height and a share. The panel is one node that moves into the window (**View > Own window**) and back.
- A trip on planned times has `times` null and stays so when its first stop's time, a shift or a drag moves it whole. Any other typed time gives it times of its own, which become null again when they equal the plan.
- A range of cells takes `+5` and Ctrl+Enter; Ctrl+D fills down, or right when the range is one row. A wrong value stays in its cell, red, until it is changed or another table is shown; the good cells of the same paste are stored.
- **Show as trains...** replaces the plan it made before from the same timetable while the app runs.
- Measured in the window at 1280 x 800, 80 stops by 300 trips, without waiting for the display: a frame takes 8.5 ms while it scrolls 60 px a frame (95 % within 17.5 ms) and 5.5 ms when it stands, on a PC busy with other runs. A paste of 200 x 24 cells is one command.
- Captures `timetable_1280` and `timetable_cs_1280`; the project is `run_plans.coypub`, the line is made up in the scenario. Manual: chapter 39.
- Not built: a trip's stop is not dragged with the mouse, columns keep their width, and a duty's trips are told by the texts in the table, not drawn as a bar.
