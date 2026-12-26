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

### A: model, server and files

- **Model** (`coypu_design/timetable/`): `model` holds and checks the values, `resolved` the times and ends of each trip, `duties` generate and
  make duties, `checks` the issues and the summary, `plan` the way to a service plan. Stored forms are one of a kind: times equal to the planned
  ones are null, trips lie by line, direction, departure and number. The first and the last stop served have no dwell, as the stand there is the turnaround's.
- **A run may name a direction** as a service names its run (design, trainset, direction, stops), so it is found again after an edit of the
  track. `timetable.running_times` rounds the computed times up to whole seconds, cumulatively.
- **Kilometres** come from the run's stations where the direction has a run now, else from the stops' stations, else the trip is counted in
  `trips_without_length`. **Vehicle hours** come from the duties, depot to depot: a run's time is not what a vehicle spends.
- **`make_blocks`** joins a trip to the vehicle that has stood longest at its first stop. Vehicles of another mode or trainset are never joined.
  First in, first out gives the fewest vehicles, as every vehicle at a stop can take any later trip from it.
- **Extras of the contract**, all optional: `edit` answers the ids it gave (`trip_ids`, `block_ids`); `check` takes `min_layover_s` (180) and
  `min_gap_s` (0, which leaves the note out); an issue has its English `message` and `day_type`; `export` takes `language` and `overwrite` and answers `pages` and `warnings`;
  `import` answers `skipped_count` beside the first 500 `skipped`; `to_plan` answers `start_s`, the time of day at the plan's zero.
- **CSV and XLSX** (`coypu_io_reports/timetable_grid`, `timetable_files`): the rows of the printed forms, with the station, the planned run and dwell and the
  timing point between a stop's name and its first trip. A stop has two rows where a trip's dwell differs from the planned one. Only the
  trips' numbers and the stops' names are needed to read a table, which then has the medians of its trips as planned times.
- **An import into a timetable** (`timetable_merge`) replaces the lines and the duties of the file on the file's day types. The rest stays, and so do
  ids, runs, stop ids and trainsets, which a table does not hold. A trip that is no longer in the table leaves its duties.
- **GTFS** (`timetable_gtfs`): the standard tables, and `coypu_*.txt` beside them for what the format cannot hold (planned times, day-type codes, duties
  and their depot times). A feed without them is read by its patterns of stops. A direction with a run gives its stops their positions; other
  stops have none, which the export says. The calendar is the current year with guessed weekdays, which it also says.
- **PDF** is drawn by a new `coypu_io_drawings/grid_pdf`, not in `io-reports`: reportlab is an extra of `io-drawings`, and packages of one tier
  do not import each other. The server's `timetable_print` makes its tables: 16 trips to a page, a page for each duty of a full day.
- **Limits of a file**: 32 MB, unpacked 256 MB and 200 times, 2 000 parts, 200 000 rows, 5 200 columns. Names in an archive are only names. A text
  that begins a formula has an apostrophe before it in CSV and GTFS and is a text cell in XLSX.
- **Measured** (220 trips): one cell 8 ms. At 5 000 trips: check 140 ms, CSV 0.9 s, GTFS 1.1 s, XLSX 5.6 s to write and 2.7 s to read, on a worker thread.
- **`to_plan`** leaves out a trip whose direction has no run or that serves a part of the line, and says which. Trips of one run with an even headway
  become one repeated service, the longest groups first.
- **Recipes**: a history with timetables is written as a recipe and builds the same project. An import refuses that by key, as the project keeps the
  timetable and not its file. `timetable.export` is no recipe step.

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

### Repair round, after the review of A and B

- **Reading is apart from writing.** `timetable_grid` writes the tables; `timetable_cells` reads one cell, `timetable_reader` the tables, `timetable_match`
  finds which stored stop, trip or direction a row means, `timetable_merge` joins them and counts.
- **A typed number in a time cell** (630, 705, 7.05), which a spreadsheet program stores as days, is read as it was typed. A whole number as a
  running time is minutes, as a dwell seconds. The model checks the range of every time, so no command stores a timetable that cannot be read again.
- **A stored timetable that cannot be read** stays in `timetable.list` with a `problem`; the others work, and it can be deleted.
- **Nothing is lost for a cell that cannot be read.** The stored value stays, and `skipped` has the sheet, the row, the `column` and `kept`. An import that
  would delete a trip, a stop or a duty because of such a cell, or take its duty from a trip, is refused whole, with the place and the names.
- **An import into a timetable** keeps the lines, directions, days and duties the file does not hold. A renamed stop keeps its id and the runs of its direction.
- **Contract, all optional**: `timetable.import` takes `dry_run` and answers `dry_run`, `from_export`, `changes` (added, changed, removed and the names of the
  removed, for lines, stops, trips and duties) and `notes`; its `id` is null after a look that stores nothing. `to_plan` answers `part_only` beside `without_run`,
  which now has only the trips whose direction has no run. `list` answers `problem`.
- **The client looks at the file first.** "Read it into the open timetable" is on for an export of the open timetable. What an import would delete is shown
  with its names before it is stored.
- **A paste with the stops' names** goes by the names and the trips' numbers (`line_paste.gd`), all or nothing. New stops are asked about.
- **Show as trains...** names its plan by the window each time, unless a person renamed it.
- **Ctrl+S** in an open cell or in the table's own window takes the cell over, waits for the edits and saves.
- **After midnight**: a typed time that is within six hours of the stop before only when it is counted a day later is one of the next night.
