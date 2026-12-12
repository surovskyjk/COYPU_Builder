# T-189 — Rule packs, the check engine, alignment and spacing checks, live and background (backend)

**Milestone:** P3.M4 Checks (its first part). **Depends on:** T-171 (params), T-173 (designs), T-178 Part A
(derived tracks), T-163 Part B (jobs, message keys), T-170 (the shared engines).
**ADRs:** 0021 (rules and checks), 0016, 0014, 0013, 0017.

## Context

ADR 0021 decides the model. This task builds the backend:
- the `rules/1` loader with the example packs;
- the check registry and the issue model;
- the alignment-and-speed family;
- the spacing check of the clearance-and-spacing family;
- live span-local checks inside the commit, and a full run as a job;
- the protocol, so the issue list, overlays and bands (T-190) are only a view.

Earthworks and drainage checks need T-179's sections. Junction checks need T-187. Gauge and clash checks need
the objects of P3.M1 and P3.M3. Each follows in its own task, using this framework unchanged.

## Deliverables

- **`backend/packages/design/src/coypu_design/rules/`:**
  - `schema.py` and `rules_1.schema.json`: the `rules/1` schema through `coypu_params`;
  - `pack.py`: `RulePack`, `load_pack(text)`, and `limit(name, mode, speed_kmh)`, which picks the speed band;
  - `catalogue/example_heavy_rail.yaml`, `example_tram.yaml`, `example_trolleybus.yaml` and
    `example_road_service.yaml`. Each opens with a comment saying it is an example with round values, not
    taken from any standard, and that the user's own pack governs.
- **`backend/packages/design/src/coypu_design/checks/`:**
  - `registry.py`: `Check`, `register`, `run(view, pack, span=None) -> CheckResult`;
  - `issues.py`: `Issue`, `CheckResult`, and stable ids;
  - `alignment.py`: the alignment-and-speed checks;
  - `spacing.py`: track spacing;
  - `speed.py`: `permitted_speed(radius_m, cant_mm, deficiency_mm, base_mm)`.

  `design` stays pure. `DocumentView` is a small protocol that the server implements: designs by id, their
  evaluations, derived-track links and mode.
- **`document`:**
  - the active pack per mode, as a project setting;
  - pack texts in `definition`, by hash;
  - `issue_note` entities;
  - a migration only if the schema changes.
- **`protocol` and `server`:** the methods under contract 5.
  - Live checks run inside the commit path of every design command.
  - The full run is a T-163 Part B job in a worker thread.
  - Read the catalogue through `importlib.resources`.
- **Tests:**
  - `backend/tests/test_rule_packs.py`;
  - `test_checks_alignment.py`;
  - `test_checks_spacing.py`;
  - `test_checks_live.py`.
- **Docs:**
  - `docs/data-contracts/rules-and-checks.md`, new;
  - the protocol pages, through `gen_protocol_docs`.

## Contract

1. **`rules/1`.** A pack holds:
   - `name`;
   - `modes`;
   - `bands`: a list of speed bands, each `{v_max_kmh, limits: {name: value-with-unit}}`;
   - `common`: limits for every band;
   - `gauges`: named outlines, as `(y, z)` polylines, for later checks.

   Limit names are ADR 0021's list. Unknown names are refused, unless they are prefixed `x_`, which keeps them
   as user extensions that no check reads. The T-171 caps apply.
2. **`Issue`** (frozen) holds:
   - `id`: the first 16 hex digits of a SHA-256 over the check id, the sorted object ids and the station
     bucket, where the bucket is `floor(s_from / 10 m)`;
   - `check`, `family` and `severity`;
   - `key` and `args`;
   - `objects`;
   - `s_from` and `s_to`, or `None`;
   - `value`, `limit` and `unit`.

   **`CheckResult`** (frozen) holds:
   - `issues`;
   - `not_checked`: pairs of check id and the missing limit name;
   - `revision`;
   - `pack_hash` per mode;
   - `span`, or `None` for a full run.
3. **Alignment and speed checks.** Each runs per design, against the speed band that applies at each station.
   - **The speed** is the design's line speed, if it has one, else the permitted speed at that station, from
     `permitted_speed` and the pack's `cant_deficiency.max`.
   - **`radius.min`:** circular radius below the limit.
   - **`cant.max`.**
   - **`cant_deficiency.max`:** at the line speed, against the actual cant.
   - **`cant_excess.max`:** at the pack's `x_min_speed_kmh`, when present. Otherwise the check is not run.
   - **`cant_ramp.max_gradient`:** the ramp gradient in mm/m.
   - **`gradient.max`:** per mil, over each grade between VPI curves.
   - **`vertical_radius.min`.**
   - **`element_length.min_curve`:** the arc length of a circular curve, and the straight between two curves
     (`element_length.min_straight`).
   - Each issue names the PI or VPI index in its `args`, and its station range.
4. **Track spacing.**
   - For every derived track, and for every pair of designs in a mode whose centre lines come within
     `track_spacing.max_search_m` (default 10 m) of each other, the spacing is sampled every 5 m and at every
     key station of either track.
   - Spacing below `track_spacing.min` gives one issue per contiguous run, with the worst value.
   - The sampling uses T-178's `cross_stations`.
5. **Methods:**

   | Method | Kind | Notes |
   |---|---|---|
   | `rules.list` | read | The built-in packs and the project's packs: name, modes, hash, and which is active per mode. |
   | `rules.import {text}` | mutate | Undoable. A refusal carries its key. |
   | `rules.set_active {mode, hash}` | mutate | Undoable. |
   | `checks.run {job_id}` | job | The full run: progress per design, cancellable, and the result cached by revision. |
   | `checks.issues {mode?, family?, severity?, object?}` | read | The newest result, filtered, with `stale: bool` and its revision. |
   | `checks.note {issue_id, text, accepted}` | mutate | Undoable, stored as an `issue_note`. |

   Every design command's reply carries `checks: {issues_in_span, not_checked}` from the live run on its span.
   An event `checks.updated {revision, counts_by_severity}` is sent when a full run finishes.
6. **Budgets:**
   - the live checks on a 2 km span of Kralupy add at most 30 ms (median) to a commit;
   - a full run on Kralupy with its derived track takes at most 2 s in a worker thread;
   - a cancel takes effect within 0.5 s.
7. **The permitted speed agrees with COYPU.**
   - `permitted_speed` is the closed form `V = sqrt(R·(D + I) / C)`, with `C` derived from the base (11.8 for
     1500 mm).
   - A test in `backend/tests` imports `coypu_engines.geometry_engine` and checks that its `calculateSpeed`, with
     rounding off, gives the same speed on 200 seeded random inputs (relative 1e-12).
   - If the engine's signature makes that impossible, report it. Do not change the vendored engine.

## Acceptance criteria

1. **The packs.**
   - Every example pack loads, its hash equals the SHA-256 of its text, and it carries the example comment.
   - Hostile input is refused: an unknown limit name, a wrong unit, a speed band out of order, a 2 MiB file,
     and an alias bomb.
   - `limit()` picks the band by speed, with the boundaries tested on both sides.
2. **Alignment checks, on synthetic designs with known violations** (one per check):
   - each check gives exactly one issue, with the right station range (1e-6 m), value and limit;
   - a design inside every limit gives none;
   - a limit missing from the pack gives `not_checked`, never a pass.
3. **Spacing.** Kralupy's derived track at 4.0 m against a pack with `track_spacing.min = 4.2 m` gives one issue
   over the whole parallel run. With a widening row, the issue disappears on the widened arc.
4. **Stable ids.** An edit outside an issue's span leaves its id unchanged. An edit that moves the issue by
   less than one bucket keeps the id; one that moves it further changes it. A note on an issue survives a
   re-run.
5. **Live checks.**
   - A PI drag commit that makes a radius too small returns that issue in its reply.
   - Undo removes the issue.
   - The span-local result equals the full run's issues restricted to that span.
6. **The full run as a job:**
   - progress events;
   - a cancel within 0.5 s gives E_CANCELLED and records nothing;
   - `checks.issues` reports `stale` until the job for the current revision finishes.
7. **Budgets**, as in contract 6, measured and reported.
8. **COYPU agreement**, as in contract 7.
9. **Mutants:**
   - the band chosen by the lower speed;
   - a missing limit treated as a pass;
   - live checks run on the whole document;
   - the issue id built over unsorted objects;
   - the cant deficiency's sign flipped.

   Each must be killed by a named test.

## Out of scope

- The client: the issue list, overlays and bands (T-190).
- Earthworks, drainage, junction, gauge and clash checks.
- BCF (P4.M3).
- Real national or EN packs: these are the user's.
