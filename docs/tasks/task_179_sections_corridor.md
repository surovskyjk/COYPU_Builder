# T-179 — Section assemblies and the corridor sweep (backend)

**Milestone:** P2.M3 Tracks, sections, earthworks. **Depends on:** T-171 (params: the loader and expressions),
T-173 (designs as alignments), T-178 (derived tracks, as targets).
**ADRs:** 0018 (sections, corridors, earthworks), 0016 (definition files), 0015 (stations, derived tracks),
0006 (cant), 0001, 0012.

## Context

Phase 1 computes earthworks from one fixed formation template (`docs/data-contracts/earthworks.md`):
- level across;
- cant ignored;
- symmetric;
- one cut and one fill slope;
- daylighting found by walking samples.

D21 asks for section assemblies, and P2.M3's exit for "a double track with a change of section and correct
cant shows in 3D, in cross-section and in the volumes". This task is the backend half: the section
definitions, their evaluation at a station, the sweep along an alignment, the surfaces, and the volumes. The
client half (cross-section view, corridor display, parameter editing) is T-180.

## Deliverables

Paths follow the package layout of ADR 0012 (`docs/architecture/packages.md`).

- `backend/packages/design/src/coypu_design/sections/`:
  - `schema.py` and `section_1.schema.json`: the `section/1` schema, loaded through `coypu_params`;
  - `evaluate.py`: `section_at`, regions and region transitions, targets;
  - `sweep.py`: the sweep, the key stations and span rebuilds;
  - `surfaces.py`: triangulation by link code into mesh chunks;
  - `volumes.py`: average end area;
  - `catalogue/*.yaml`: the built-in sections, as package data.

  `design` is pure, so nothing in it reads a file. It parses text that the server hands it. Add
  `coypu-params` to `design`'s `pyproject.toml`, which ADR 0012's table allows. The existing
  `coypu_design/corridor.py` is the plan-view centreline used for buffers: keep it, and do not reuse its name.
- `backend/packages/design/src/coypu_design/earthworks.py`: the `basis` field (contract 7).
- `backend/packages/document/src/coypu_document/`: storing `section_regions` and the section definitions,
  with a migration if the schema changes.
- `backend/packages/protocol/src/coypu_protocol/`: the messages for `section.*` and `corridor.*`.
- `backend/packages/server/src/coypu_server/`:
  - the handlers and the `corridor.build` job, run in a worker thread through the existing job runner;
  - reading the catalogue files with `importlib.resources`;
  - the `basis` field in `alignment.ground_profile`.

  A process job would need its target in `JOB_PACKAGES`. That set is the architect's: report it if you
  need it, rather than adding to it.
- Tests: `backend/tests/test_sections.py`, `test_corridor_sweep.py`, `test_corridor_volumes.py`.
- Documentation:
  - `docs/data-contracts/sections.md`, new;
  - `docs/data-contracts/earthworks.md`, the basis field;
  - the protocol pages, through `tools/gen_protocol_docs.py`.

## Contract

1. **The schema `section/1`** (a definition file, ADR 0016, loaded through T-171's loader and caps). It holds:
   - `name`;
   - `mode`;
   - `parameters`: named values with units, which may be expressions of other parameters;
   - `components`: an ordered list. Each component has:
     - `side`: `left`, `right` or `both`, where `both` means mirrored;
     - `attach`: where it starts, either `axis` or the code of a point of an earlier component;
     - `plane`: `track` for parts that roll with cant about the track plane's pivot (ballast bed, sleepers,
       rails), or `level` for parts that stay level or follow their own crossfall (formation, ditches,
       slopes);
     - `points`: offsets `(dx, dy)` relative to the attach point, as expressions, each with an optional
       `code`;
     - `links`: point-to-point, each with a `code` such as `top`, `formation`, `ballast` or `slope`.
   - **A daylight component** may close each side. It carries:
     - a cut rule: an optional ditch (width, depth, slopes), then a cut slope to the ground;
     - a fill rule: a fill slope to the ground, with an optional berm every `berm_every_m` of height;
     - `max_reach_m`.
   - **Targets** (optional): a component offset that follows another alignment, written `target:
     <role>`. The role is bound when the section is assigned, for example `other_track` → a derived track
     (T-178). At each station the backend computes the target's lateral offset and level, and uses them for
     the offset.
2. **Assignment.**
   - A design's `section_regions` are `(station_from, station_to, section_ref, bindings, parameter_overrides)`.
   - A region may name a transition length over which numeric parameters vary linearly from the previous
     region's. A component that exists in only one of the two sections is refused for a transition, with a
     sentence naming it: the user inserts an explicit region instead (ADR 0018 §5).
   - They are stored in the document, ADR 0014's `definition` table holding the section file by SHA-256.
   - They are set by a command: `section.assign`, undoable.
3. **Evaluation at a station:** `section_at(design, s) -> CrossSection`. It returns:
   - the 2D points (offset, height) in the station's cross-section plane, each with its code;
   - the links, with their codes;
   - the daylight points;
   - the ground line used.

   Cant applies through `lrs.frames` (the single place it is applied, `CLAUDE.md`). The `track`-plane
   components are rotated by the frame's roll about the pivot; the `level` components are not. Ground comes
   from the analysis surface, with the same sampling rules as `earthworks.md`.
4. **The sweep:** `corridor.build {design_id, station_from?, station_to?, spacing_m = 1}`, a background job
   (ADR 0013 §8). It evaluates the section at every spacing station and at every key station: element
   boundaries, region boundaries, VPI curve ends and cant ramp ends. It produces:
   - **Surfaces by link code:** `top` (finished ground, I6), `formation`, and the others. They are triangulated
     between consecutive sections by code, and served as tile-local float32 mesh chunks like
     `alignment.track_mesh`.
   - **Volumes:** cut and fill by average end area between consecutive sections, per region, and in total.
     Topsoil strip is optional, by a parameter.
   - **A result stamped with the document revision.** An edit inside a span rebuilds only the sections in
     that span (ADR 0013 §7).
5. **Read methods:** `corridor.section {design_id, station}`, which is one cross-section;
   `corridor.surface_mesh {design_id, code, chunk_index?}`; `corridor.volumes {design_id}`.
6. **Catalogues (D38):** built-in sections as package data:
   - `heavy_rail_ballasted_single`;
   - `heavy_rail_ballasted_double`, which targets `other_track`;
   - `tram_embedded`;
   - `tram_grass`;
   - `trolleybus_road`.

   Their dimensions are generic textbook values, documented in the files; no vendor or operator standard is
   named. `section.list` returns the built-in sections and the user's own, as `template.list` does.
7. **Phase 1 compatibility.** `alignment.ground_profile` keeps its contract. On a design with section regions,
   its cut and fill fields come from the corridor when one is built, and it says so in a new `basis` field
   (`template` or `corridor`).

## Acceptance criteria

1. **Equivalence with Phase 1.** A `section/1` file that reproduces Phase 1's default template gives, on
   Kralupy, the same areas and volumes as `alignment.ground_profile`, within 1e-6 relative. Its daylight
   points agree within 1e-9 m.
2. **Cant.** On a curve with D = 150 mm:
   - the `track`-plane points rotate by exactly the frame's roll about the pivot, within 1e-12;
   - the `level` points do not move;
   - swapping the pivot (centre or low rail) moves the track plane as ADR 0006 says.
3. **Targets.** With `heavy_rail_ballasted_double` bound to a T-178 parallel track that has widening, the
   second track's axis in the section is at the derived track's actual offset at every station, within 1e-6 m.
   This includes the widened arcs.
4. **Region transitions.** A change from one section to another over 50 m varies the parameters linearly.
   The volumes are continuous: no step larger than one section's contribution at the boundary.
5. **Span rebuild.** After a PI drag on a 2 km span of a 10 km corridor, only the sections in the changed span
   are recomputed (count them), and the volumes equal a full rebuild within 1e-9 relative.
6. **Budget.** The Kralupy corridor at 1 m with the double-track section builds within 20 s as a job, and is
   cancellable within 0.5 s.
7. **Hostile input.** T-171's caps apply to section files. Also refused:
   - an expression with a unit error;
   - a component attaching to an unknown code;
   - a cycle between parameters;
   - a daylight that never reaches the ground within `max_reach_m`. That is not an error: the section reports
     the side as open, and its volume is computed to the reach.
8. **Mutants**, each failing at least one test:
   - the `track` plane not rotated;
   - the roll applied to `level` components;
   - the average end area replaced by the end area;
   - the target offset taken at the reference station instead of the projected one.

## Out of scope

- The client: T-180.
- Quantities and prices beyond volumes: Phase 4.
- Structures cutting through the corridor: Phase 3.
- Drainage design.
