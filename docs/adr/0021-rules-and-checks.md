# ADR 0021 — Rule packs, checks and issues

Status: accepted (2026-12-11)

Builds on ADR 0016 (definition files), 0013 (commands, jobs, staleness), 0014 (embedded definitions), 0015
(designs), 0018 (sections), 0020 (junctions). Covers D22, D31, D33's issues, and suggestions I2 and I5.

## Context

P3.M4 asks that a rule pack loaded from a file flags a radius, a gauge infringement and a clash, each linked
to its object. D31 names four check families:
- alignment and speed limits;
- clearance and spacing;
- clashes;
- earthworks and drainage.

D22 says the built-in limits follow the European standards, and national rules come as packs the user keeps.
The definition's performance table asks for live checks on the changed span within the commit's 300 ms, and
full checks in the background.

The limits in standards are the standards bodies' text. The project's rule for built-in content is stricter
than D22's wording: built-in definitions are synthetic examples, never copied from a standard (see open
question O6).

## Decision

1. **A rule pack is a definition file, `rules/1`** (ADR 0016), embedded in the project by hash (ADR 0014).
   - **What it holds:** limits per mode and per speed band, as named values with units. Expressions of other
     values are allowed.
   - **Limit names:** stable identifiers such as `radius.min`, `cant.max`, `cant_deficiency.max`,
     `cant_excess.max`, `cant_ramp.max_gradient`, `gradient.max`, `vertical_radius.min`,
     `element_length.min_curve`, `track_spacing.min`, `cut_slope.max`, `drainage_gradient.min`, `gauge.<name>`
     (structure gauge outlines) and `clearance.min`.
   - **Gauges and clashes (amended 2026-12-13, T-203 Part A).** A pack's outlines live in its `gauges` table,
     as closed `(y, z)` polygons in the track frame. `gauge.default` names the outline a mode uses.
     `gauge.widening` is optional: an expression of the radius `R`, added on each side on a curve. Without
     it, the outline is used as it is, and each issue says so. `clash.tolerance` is the overlap two objects
     may have before they clash.
     - The gauge check cuts each object near a track at least every metre, through `lrs.frames`, so cant
       applies as everywhere else.
     - The clash check exempts the parts of one assembly instance, the outputs of one generator, and objects
       joined at an attach point.
     - Both checks run live after object, generator and structure commits. Their reply names the spans they
       covered (`checks.ranges`).
     - A document without objects needs none of these limits, so it reports no `not checked` for them.
   - **Earthworks, drainage and junctions (amended 2026-12-13, T-203 Part B).**
     - **New limit names:** `fill_slope.max`, `formation.min_width` (m), `drainage.flat_length.max` (m) and
       `junction_spacing.min` (m). The names `cut_slope.max` and `drainage_gradient.min` were reserved before;
       checks now use them.
     - **Slopes are rise over run:** a limit of `1:2` is stored as 0.5. A slope is steeper than its limit
       when it exceeds the limit by more than 1e-9.
     - **Earthworks and drainage** read the corridor build, so they run only in the full run.
       - The results record which build they used. A newer build makes them `stale`, as a newer revision
         does; a build does not move the revision.
       - A design without a current build reports them `not checked` with `checks.corridor_not_built`.
       - Drainage takes each side on its own: that side's ditch invert where it has a ditch, otherwise that
         side's formation edge.
     - **Junction spacing and a junction inside a transition** are span-local, so they run live.
       - The in-transition check needs no pack limit. Any overlap of more than 1 mm is an issue.
     - **The cross-section** (`corridor.section`) carries the gauge outline at the station and each object's
       cut, marking those that infringe.
   - **Which pack applies:** one active pack per mode is a project setting. Changing it is an undoable
     command.
   - **Built-in packs** are labelled examples with round, plausible values for each mode. They are not
     transcriptions of EN or national limits. The user's own pack is the authority, and the issue list always
     names the pack and its hash.
2. **A check is a pure function** in `coypu_design.checks`: `(document view, pack, span) → issues`. Checks are
   grouped in the four D31 families. Each check declares:
   - the entity kinds it reads;
   - the limit names it needs;
   - whether it can run on a station span (span-local) or only on the whole document.

   A check whose limit the pack lacks is skipped, and the issue list reports it as `not checked`. It is never
   treated as passing.
   - **Existing conditions (amended 2026-12-20, T-252).** A finding of a check that reads only alignment
     designs, all of whose objects are `existing` designs, is a `warning` with `existing: true` in its args.
     The project did not design that geometry: it finds the condition and does not make it.
     - A check that reads anything else keeps its severity: corridors, earthworks, drainage, objects,
       structures and junctions. So does a finding that names a `new` design.
     - The rule applies where a check's issues are collected, so the live checks and the full run agree.
   - **Tracks a junction joins (amended 2026-12-20, T-252).**
     - A junction's generated legs are not compared with the designs the junction joins.
     - A design that continues from a leg is compared with the leg's other track only from where their
       spacing reaches `track_spacing.min` or stops growing. A siding that runs on too close is still an issue.
     - The element-length checks leave out the legs, whose geometry is the junction family's (ADR 0020), and
       report them `not checked` with `junction_geometry`.
   - **A diamond's tracks (amended 2026-12-21, T-242).**
     - The two designs a diamond crossing crosses are compared with each other only from where, going away
       from the crossing point on each side, their spacing reaches `track_spacing.min` or stops growing.
     - A junction leg that one of them continues from is compared with the other design in the same way,
       along the leg and the design together.
     - Two tracks that run on too close beyond that point are still an issue.
   - **Street crossings (amended 2026-12-22, T-270).**
     - A tram crossing a street at grade has no switch and no frog, so the junction spacing rule does not
       apply to it. A junction one of whose tracks is a street (a design of a mode that is not rail) is left
       out of `junction.spacing` on all its tracks.
     - Instead, `junction.street_crossing_overlap` is an error where such a crossing's extent on a rail track
       overlaps another junction's extent on that track by more than 1 mm (limit 0).
     - Two crossings of one street by the two tracks of a double line meet only on the street, so they are
       never an issue.
   - **Building rules (amended 2026-12-23, T-285).**
     - A pack may give the limits of stations, platforms, the ballast bed, the free space beside a track, a
       track's end and level crossings. The checks that read them are **optional**: a pack without such a limit,
       and a mode without a pack, runs none of them and reports no `not checked` for them. So a pack written
       before them gives the results it gave.
     - **Severity follows the source.** An issue against a limit marked `typical` (ADR 0030) is a warning, any
       other an error. The gauge check's and the clash check's tolerances are settings, not rule values, so
       their issues keep their severity.
     - **Track category and stations.** A design may carry a track category (`main`, `regional`, `siding`,
       `tram`) and a list of station ranges, both optional and undoable (`design.set_track_use`). A pack's
       `categories` table replaces its general and band limits for a design of that category; the station limits
       apply within the ranges. Without them the general limits apply.
     - **Dated limits.** A pack's `dated` entries replace its common limits from a date on. The date is the
       project setting `rules.date`, unset the current date, so one pack holds a rule before and after a change.
     - **Bundled packs.** The rule packs of the bundled catalogue packs are listed beside the examples, with
       the source `bundled`, and one is copied into the project when it is made active.
   - **Drainage in fill (amended 2026-12-20, T-252).** A side whose section daylights in fill at a station
     drains over its slope, so that station breaks a flat run, as a structure's cleared range does. In cut, the
     side's ditch invert, or its formation edge where it has no ditch, is checked as before.
3. **An issue is derived data, never edited.** It holds:
   - `id`: a stable hash of the check, the object ids and the station bucket, so it survives re-runs and can
     become a BCF topic;
   - `check`, `family` and `severity` (`error`, `warning` or `info`);
   - `key` and `args`, a message key in T-163 Part B's form;
   - `objects`: entity ids and GUIDs;
   - `station range`, when the issue has one;
   - `value` and `limit`, with units.

   Issues are cached by document revision. A user can mark an issue `accepted` with a note, stored as a small
   `issue_note` entity keyed by issue id (an undoable command), so it survives regeneration.
4. **When checks run:**
   - **Live:** after each commit, the span-local checks run on the commit's span (ADR 0013) inside the
     commit's budget, and the result goes out with the commit's patch.
   - **Full:** all checks run as a background job (T-163 Part B) whenever the revision moves. Until a run
     finishes, its results are `stale`.
   - The client shows the newest results and their revision.
5. **The permitted speed** (I2) is computed by the shared engines (ADR 0017), with the pack's cant-deficiency
   limit as input. Alignment checks and the ghost readout use that same function, so they never disagree.
6. **Showing issues** (I5): in the issue list, on the object in 3D and plan, and in the bands as limit bands,
   reusing the T-144 diagnostics overlay. BCF export is P4.M3.

## Alternatives considered

| Option | For | Against | Verdict |
|---|---|---|---|
| Rules as Python plug-ins | Unlimited expressiveness | Runs user code; ADR 0016 rejects executable definitions | Rejected: limits are data, checks are ours |
| Issues stored as entities | Persist across sessions | They go stale with every edit; they double the undo surface | Derived, with only notes stored |
| Ship EN limit values as defaults | Matches D22's wording | Reproduces standards text; values differ by edition and country | Example packs, clearly labelled; the user's pack governs |
| Full checks on every commit | Simplest | Breaks the 300 ms commit budget on long lines | Span-local live plus a background full run |

## Consequences

- `coypu_design.rules` holds the `rules/1` loader. `coypu_design.checks` holds the check registry and the four
  families.
- Clearance and clash checks need objects and structures (P3.M1, P3.M3). Their framework, track spacing, and
  junction-to-junction distances come first. Gauge infringement and clashes follow when objects exist.
- Open question O6 stays with the user: which real pack to use.
