# T-211 — The quantity engine: records, grouping, exact partitions and the built-in measures (backend)

**Milestone:** P4.M0 Quantities and cost. **Depends on:** T-210 (the effective WBS); Phase 3 on master: T-179
(sections, the sweep, volumes), T-191 (items, assemblies, objects), T-186 and T-187 (junction solves), T-195
(structures), T-197 (generated systems), T-163 Part B (jobs).
**ADRs:** 0027 (quantities and cost), 0018 (sections and codes), 0016 (definitions and units), 0013 (jobs,
derived data), 0014 (variant, status, stage).
**Estimate:** Part A high, L, 8–10 h; Part B medium, L, 7–9 h.

## Context

ADR 0027 makes quantity records the one source for the report, the estimate and the IFC quantity sets. This task
builds the pure engine in `coypu_design.quantities`, the section extension that lets a section bring its own
quantities, and the job and the read method that serve the records.

P4.M0's exit asks that totals equal the sum of their parts. The engine is built so that every grouping is a
partition of the same records, summed exactly.

## Parts

- **A**: the records, grouping and partitions; the measures of tracks, corridors (with the section `areas` and
  `quantities` members), objects and items.
- **B**: the measures of junctions, structures and assembly parts; station-range splits; the
  `quantities.compute` job and `quantities.get`.

## Deliverables

- **A — `backend/packages/design/src/coypu_design/quantities/`** (pure):
  - `records.py`: `Quantity`, `Dimension`, `QuantityResult`;
  - `view.py`: `QuantityView`, the small protocol the server implements (designs and their evaluations, corridor
    sweeps and volumes, objects with their items and parameters, junction solves, structure layouts, the
    effective WBS, statuses and stages of one variant);
  - `measures_track.py`: `track.length`, the corridor measures, the section measures;
  - `measures_items.py`: `item.<name>.count` and the item quantity expressions;
  - `group.py`: `group(records, keys, filters) -> Grouping`, with exact sums;
  - `engine.py`: `compute(view, variant_id, *, measures=ALL) -> QuantityResult`.
- **A — sections:** `coypu_design/sections/` reads the optional `areas` and `quantities` members of `section/1`
  (contract A4). The five built-in sections gain both, with round example values and a comment that says so.
- **A — params:** the units `m2` (area), `m3` (volume) and `pcs` (count), with their dimensions and tests. `kg` and `t`
  already exist.
- **B — `coypu_design/quantities/`:** `measures_junctions.py`, `measures_structures.py`, `split.py` (station
  ranges).
- **B — `protocol` and `server`:** `coypu_protocol/messages_quantities.py`, `coypu_server/quantity_view.py` (the
  `QuantityView` over the session's document and caches) and `coypu_server/quantity_jobs.py`; the methods of
  contract B4.
- **Tests:**
  - A: `backend/tests/test_quantity_records.py`, `test_quantity_grouping.py`, `test_quantities_track.py`,
    `test_quantities_items.py`, `test_section_areas.py`;
  - B: `test_quantities_junctions.py`, `test_quantities_structures.py`, `test_quantity_split.py`,
    `test_quantities_job.py`.
- **Docs:** `docs/data-contracts/quantities.md`, new (A, extended in B); `sections.md` gains `areas` and
  `quantities` (A); the protocol pages (B).
- **Methods.** Add the feature's tuple to `FEATURE_METHODS` (T-208 D), its server modules (`quantity_jobs.py` and `quantity_view.py`) to T-208 C's map, and every new error sentence to its package's `message_keys` table (ADR 0019; T-184 C's walk checks every module).

## Contract

1. **A — `Quantity`** (frozen) holds, as ADR 0027 §1:
   - `entity_id`, `lineage`, `code`, `dimension` (`length`, `area`, `volume`, `mass`, `count`), `value` (float64,
     SI);
   - `track_id`, `s_from`, `s_to`: set for a quantity along a track, else `None`; a point quantity has
     `s_from == s_to`;
   - `status`, `stage_id`, `wbs_code` (the effective WBS of T-210, `None` for unassigned), `mode`;
   - `source`: the rule that made it, such as `corridor.volume`, `section:<hash>.rail_length`,
     `item:catenary_mast_h.steel_length`;
   - `facts`: the match facts of T-210 (`kind`, `item`, `ifc_class`, `mode`, `status`, `structure_kind`), so that
     T-212's price items match without another lookup.

   **`QuantityResult`** (frozen) holds `variant_id`, `history_position`, `records` (sorted by `entity_id`, `code`,
   `s_from`), `not_measured` (`NotMeasured(key, entity_id, kind, reason)`: an entity whose kind declares no measure,
   reason `no_measure`, or a part that cannot be measured, such as a pier with no ground under it, reason
   `no_ground`; the reasons are codes the client translates), and the hashes of the WBS
   template and the sections it read.
2. **A — The measures of tracks, corridors and items**, with the codes of ADR 0027 §2:
   - `track.length` for every track design over its station range;
   - `earthworks.cut`, `earthworks.fill`, `earthworks.topsoil` per region, from the corridor volumes, with
     structure spans excluded as T-195 does;
   - `layer.<code>.volume` from a section area (A4), by average end area between consecutive sweep sections, with
     the same pairing rules as cut and fill (no-ground and structure pairs skipped);
   - `surface.<code>.area`: the summed area of the corridor surface triangles of that link code;
   - `section.<name>` from the section's `quantities` expressions, per region, with `length` the region's length;
   - `item.<name>.count`: one per placed object of that item, and for an assembly one per flattened part with the
     part's item name;
   - `item.<name>.<quantity>` from the item's `quantities` expressions with the object's parameters in scope; for
     an assembly, each part with its own parameters.

   Along-track records carry their range: a region's range, an object's station (`s_from == s_to`), or `None`
   for a world-anchored object.
3. **A — Grouping.** `group(records, keys, filters)` where `keys` is an ordered tuple of `wbs` (with a depth),
   `track`, `range`, `variant`, `status`, `stage`, `mode` and `code`, and `filters` uses the same keys.
   - Each group's sum per `(code, dimension)` uses `math.fsum` over its records.
   - The total of a grouping is `math.fsum` over all its records, never over subtotals.
   - Groups are sorted by their keys; `None` sorts last and is labelled `unassigned` or `no station`.
4. **A — Section areas and quantities.** `section/1` gains two optional members:
   - `areas: [{code, points: [point codes in order]}]`: a closed polygon of the section's coded points, evaluated
     at every swept section. Fewer than three points, or a point code the section lacks, is refused with
     `section.area_points`;
   - `quantities: {name: expression}`, with `length` and the section's parameters in scope. A quantity whose
     dimension is not length, area, volume, mass or count is refused with `section.quantity_unit`.

   A file without either member sweeps and hashes exactly as before.
5. **B — The measures of junctions, structures and generated systems**, with the codes of ADR 0027 §2:
   - per junction: `junction.count`, `junction.rail.<role>.length`, `junction.bearer.count`,
     `junction.bearer.length`, at the junction's station on its main track;
   - per structure: `structure.<kind>.length`, and for a bridge `structure.bridge.deck_area`,
     `structure.bridge.pier.count`, `structure.bridge.pier.height` (the sum of the pier heights); for a tunnel
     `structure.tunnel.portal.count`; for a wall `structure.wall.face_area`;
   - objects of generators (catenary, platforms, wires, crossings) measure as items, through A.
6. **B — Station-range splits.** `split(records, track_id, breakpoints) -> records`:
   - a volume by average end area is split at a breakpoint inside a pair of sections, with the area at the
     breakpoint interpolated linearly in station between the two sections. The two parts sum to the pair's
     volume;
   - a per-length quantity (`track.length`, `section.*`, `surface.*`) is split in proportion to length;
   - a point quantity goes to the range holding its station; a station on a breakpoint goes to the range that
     starts there;
   - a record on another track, or with no station, is kept whole, in the `no station` row.

   To make the first rule possible, a volume record keeps its per-pair areas in a compact form (`pairs`:
   stations and areas as float64 arrays), dropped from the wire unless asked for.
7. **B — Methods.**

   | Method | Kind | Notes |
   |---|---|---|
   | `quantities.compute {job_id, variant?}` | job | Computes the active variant's records in a worker thread (another variant is refused with `quantities.variant_not_active`: activate it first), with progress per measure family; cached by `(variant, history position, WBS template hash)`, the history position being the one computed runs key theirs by (T-166 B1). A second run for a cached key answers from the cache. |
   | `quantities.get {variant?, group_by, filters, breakpoints?, include_records?}` | read | The newest result held for that variant, active or not (a variant other than the active one with no held result is refused with `quantities.no_result`; the active one answers empty): the grouping, the total, `not_measured`, `stale: bool` and the history position. `breakpoints` (track and stations) applies contract 6 before grouping. Records are sent only with `include_records`. |

   An event `quantities.updated {variant_id, history_position}` is sent when a job finishes. A design command marks the
   cached result stale and starts no job itself; the client asks for it (T-214), as with checks.

## Acceptance criteria

1. **A — Exact partitions.** On Kralupy's design with its derived track, a section change and a catenary array:
   for every single key and every pair of keys of contract 3, the total equals the `math.fsum` of the group sums
   within 1e-12 relative, and every record appears in exactly one group.
2. **A — Corridor measures.** The sum of `earthworks.cut` and `earthworks.fill` per region equals
   `corridor.volumes` for that region to 1e-9 relative. A synthetic section with a 2 m × 0.5 m ballast `area` on a
   1 000 m straight gives `layer.ballast.volume` = 1 000 m³ (1e-9 relative).
3. **A — Items.** A `catenary_mast_assembly` array of 50 gives `item.catenary_mast_h.count` = 50 and
   `item.catenary_mast_h.steel_length` = 50 × its height (1e-12); an assembly's part counts follow its parts.
4. **A — Sections.** The five built-in sections load with their new members, sweep to the same volumes as before
   (byte for byte), and give non-zero `layer.*` and `section.*` records. Refusals of contract 4 carry their keys.
5. **B — Junctions and structures.** A turnout gives bearer counts and rail lengths equal to the solver's
   (1e-9 m). The 300 m bridge of T-195's acceptance gives `structure.bridge.length` = 300 m (1e-9 m), its
   pier count equal to the layout's, and `pier.height` equal to the sum of the layout's heights (1e-9 m).
6. **B — Splits.** For 200 seeded random breakpoint sets on Kralupy's corridor, the split parts of every volume
   sum to the unsplit volume within 1e-9 relative, and per-length quantities within 1e-12 relative. A turnout on a
   breakpoint goes to the range starting there.
7. **B — The job.** Progress events; a cancel within 0.5 s gives `E_CANCELLED` and caches nothing; a design edit
   makes `quantities.get` report `stale` until a new run finishes; undo of the edit finds the cached result again
   (ADR 0013 §4).
8. **B — Budgets**, measured on the scenario-1-sized Kralupy model and reported: `quantities.compute` at most 3 s
   with the corridor already swept; `quantities.get` with two grouping keys at most 100 ms. Part A measured
   about 10 s on the two-track model, nearly all in `sections.surfaces.region_surface_areas` (F163), so that is
   the first thing Part B makes fast.
9. **Mutants:**
   - A: a total summed from subtotals with `+`; a structure span counted in `layer.*` volumes; an assembly
     counted as one item instead of its parts;
   - B: a split that uses the nearer section's area instead of interpolating; a point quantity on a breakpoint
     put in the range that ends there; a cached result served after an edit without `stale`.

   Each must be killed by a named test.

## Out of scope

- Prices and the estimate (T-212), the comparison (T-212 B), reports (T-213), the client (T-214).
- IFC quantity sets (T-224 B), which read `QuantityResult`.
- Prismoidal corrections (ADR 0018 keeps average end area).

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- From `backend/`: `uv sync --extra gis`, then the full backend suite (`uv run pytest`).
- `ruff check` and `ruff format --check` on `. ../tools`, `check_deps.py`, and `gen_protocol_docs.py --check`
  when the protocol changed.
- `tools/make_golden.py` only when the task adds a golden; any other golden change is a finding.

## Report back

Deviations from the contract first, each with its reason; files changed outside the deliverables;
each acceptance criterion with its evidence (a test name or a measured number); the mutant table.
