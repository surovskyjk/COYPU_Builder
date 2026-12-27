# T-299 — The first hour: from an empty window to a running train

**Milestone:** Phase 4, interface. **Depends on:** T-274, T-286. **ADRs:** 0019, 0020, 0023.

The numbers in brackets are the findings of the audit of 2026-12-23.

## Contract, in this order (cut from the end)

1. **Nothing open (2).** A command that needs a project is disabled without one, its tooltip saying so, by one rule in one place; *Draw design* opens *New project* instead, and drawing starts once the project is made.
   The three English sentences with `project.new` get a wording a user understands.
2. **A run for a line drawn here (7).** The Compute runs dialog offers *Add vehicle…*: the built-in catalogue by title and mode, through the existing `create_trainset`. The Timeline's empty text names Compute runs.
3. **The status bar (5, 10).** After a design is drawn it says its name and length and no old refusal; a refusal goes when its cause is gone. *Build corridor* without a section names the design and offers *Add a section region*.
4. **Where am I (3).** *New project* asks for a place: coordinates in the chosen CRS or "from a file"; the base point is set from it. Drawing without one gives a visible warning once.
5. **Drawing that explains itself (4).** The first view of an empty project fits the template's radius; while drawing, the pointer shows the length and the radius that fits; one short sentence per bad PI, and that PI is marked.
6. **The sample's first view (19):** the camera at the first stop with the whole train on the track.

## Acceptance criteria

1. Client unit tests per item, and one live test that goes the whole way with real clicks: New, draw a tram line, assign the section, build, add a vehicle, compute, play.
2. Captures at 1280 × 800 of the empty start, the pointer read-out and the Compute runs dialog.
3. Manual chapters 2, 5 and 13: the sentences that change (en, cs). T-298 corrects other sentences there; keep yours small.

## As built (2026-12-23)

- **Nothing open.** `Ribbon.set_project_open` is the one rule: `WITHOUT_PROJECT` lists the commands that need no project; every other
  command and the groups with controls of their own are switched off, and their tooltips say so. A command its owner switched off stays
  off when a project opens. The shortcut of a disabled command does nothing. The three sentences share the key `project.none_open`.
- **A vehicle for the line.** `RunComputeDialog` offers the built-in catalogue, the alignment's mode first. Only a vehicle with running
  data is offered: until now no shipped vehicle had any, so six generic ones got a `dynamics` block of round, made-up values
  (`docs/data-contracts/vehicle-catalogue.md`).
- **The status bar.** A new design is reported as "Design 1 made, 412 m."; a refusal is replaced when a point changes. Build corridor
  is refused with `corridor.no_sections`, on which `AddRegionOffer` offers one region over the whole design and builds again.
- **Where am I.** `NewProjectDialog` has a **Place** row for a blank and a template start: E and N, or the middle of a file's extent
  (`import.inspect`). It becomes the `base_point` of `project.new`. Positive Křovák values are taken as Y and X. Without a base point the
  first drawing of a project warns at the pointer.
- **Drawing.** The new read `design.fit_points` (experimental) gives the length, and for each PI the template's radius and the largest that
  fits: the client computes no geometry (ADR 0001). `DrawReadout` shows it at the pointer, with one request in flight. A PI without room
  is red and larger, and `design.create_from_points` refuses with one sentence per PI. The largest radius takes the whole straight towards
  an end and half of it towards another PI, so it is a guide, and the design itself decides.
- **The first view** of an empty project is from above, 1.5 template radii each way (300 m without a template). The sample opens at the
  first moment the whole train is on the track, just out of its first stop; a run chosen in the picker still starts at 0.

**Tests and pictures.** `client/tests/unit/test_first_hour.gd`, `client/tests/integration/test_first_hour_live.gd` (the whole way with
clicks) and the capture scenario `first_hour_1280`.

**Left out.** The generic bus, service car, BEMU, the older generic tram and the diesel unit still have no running data, so they are not
offered. A place from a file is the middle of its extent, not a point on a map. The Sections panel still reads a design's stations as
float32, so its own *Add* can be refused at the design's end; the offer reads them exactly.
