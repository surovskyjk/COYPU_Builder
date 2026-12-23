# T-285 — Checks from the building rules, and rule packs for trams and trolleybuses (backend, client texts)

**Milestone:** Phase 4, checks. **Depends on:** T-262, T-266. **ADRs:** 0016, 0021, 0030. **Estimate:** medium, M.

## Contract

1. **Generic checks** in `coypu_design/checks`, each reading its limits from the active rule pack (a limit that a pack does
   not give runs no check). Each has a title, a sentence, a value, a limit and a place, as today's checks do:
   - the distance between parallel tracks, on the line and within a station range;
   - the least curve radius by category, speed, and at a platform;
   - the greatest gradient on the line, in a station and at a platform, and of a road at a level crossing;
   - the ballast's thickness under the sleeper and its crown, and the formation's width, from the section in force;
   - a platform's edge height and its distance from the track axis, on a straight and in a curve;
   - a level crossing: allowed at this line speed at all; the protection it needs; its angle; the road's width;
     the clear distance of anything placed beside the track;
   - masts, signals and other objects within the free space beside a track;
   - a track that ends without a buffer stop.
   Reuse a check that exists; extend it where it only lacks a limit.
2. **Track categories.** A design may carry a category (`main`, `regional`, `siding`, `tram`, …) and a station range list, each
   optional and undoable; the packs' limits may depend on them. Without them the general limit applies. If the model
   already has a fitting field, use that.
3. **The Czech packs.** Heavy rail gains the limits, tram and trolleybus packs are new, in the bundled packs. In a limit's
   source, a value of a decree or law is an **error** when broken; a value from any other source is `typical` and a
   **warning**. A limit may have `valid_from`, so a rule that changes at a date is chosen by the project's date (two
   values given: before and from 2027-01-01).
4. **Chapter 35** (en, cs) lists the checks with values and sources; the rule-pack chooser offers the new packs for their
   modes.

## Acceptance criteria

1. Each check: quiet at the limit, an issue 1 mm (or the last digit) beyond it, its place correct; severities by source.
2. A project with no pack, and scenarios 1 and 2, behave as today; if a scenario's example packs gain a limit, list it.
3. The dated limit on both sides of its date.
4. One capture of the Issues panel with three of the new checks in a small Czech project.

## Out of scope

Checks that need data the model does not hold: list them as findings with what they would need.

## As built

- **Checks.** 17 optional checks in `coypu_design/checks/{stations,platforms,trackbed,crossings,free_space}.py`: a check
  whose limit the active pack lacks does not run and is not listed as not checked. The spacing, radius, grade and
  formation checks that existed keep their code and read the packs' new limits. The data contract
  `rules-and-checks.md` has the table of limits, checks, values and places.
- **Severity.** An error against a limit whose source is `typical` becomes a warning, in every check, the ones that existed
  included. A pack without `sources` behaves as before.
- **Packs.** The rule schema gained `categories:` (limits by track category), `dated:` (limits from `valid_from` on) and
  the new limits, among them those of level crossings: `crossing.max_speed`,
  `crossing.cross_only.max_speed`, `crossing.angle.min`, `crossing.road_width.min`, `crossing.road_gradient.max` (within
  `crossing.road_gradient.reach_m`) and `crossing.equipment_distance.min`. `cz_tram` and
  `cz_trolleybus` are new bundled packs with one rule pack each.
- **Date.** The project setting `rules.date` (ISO date) picks the dated limits; unset means today. It has no control in
  the client yet.
- **Track use.** The command `design.set_track_use {design_id, category, station_ranges}` stores both on the design
  (undoable, saved, absent from the file when empty). The ranges follow a design's edits as its other stations do. The
  Inspector edits them beside the line speed.
- **Level crossings.** The checks read crossings placed by a rule; a rail and a road axis that cross at grade without
  one count as an unprotected crossing. The protection is read from the roles of what the rule places: a role whose
  name contains `barrier`, else `light` or `signal`, else crosses alone.
- **Chooser.** `rules.list` lists the bundled packs with the source `bundled`; choosing one copies its text into the
  project, so a project never depends on the app's copy.
- **Left out.** The track spacing above 200 km/h, the spacing growth in sharp curves, the traffic moment and the sight
  triangle of a crossing, new against rebuilt lines and stations (the packs hold the milder value).
- **Place in the view.** An issue at one station, such as a crossing's, is now a marker; its band had no length and was
  not seen.
- **Capture.** `building_checks` (1280 × 800, one shot per issue) and `tutorial_35_building_checks` (a taller window, the
  three issues in one list) open the project of `tools/write_building_rules_sample.py`. A shot's `panel_issue` names the
  check whose first issue the list selects. At 1280 × 800 the list shows about one issue at a time.
