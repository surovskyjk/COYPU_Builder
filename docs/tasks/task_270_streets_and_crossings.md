# T-270 — Streets and tram crossings: the strip cut where a tram crosses, a street over falling ground, widths from the sections, and scenario 2's crossing (backend, client)

**Milestone:** Phase 4, fix round. **Depends on:** T-268 on master.
**Findings:** F363, F364, F366, F367.
**ADRs:** 0001 (the client is a view), 0006 (modes on the LRS model), 0020 (junction families), 0018
(sections and corridors), 0013 (commands).
**Estimate:** medium, M, 5–8 h.

## Context

T-265 drew trolleybus and service-road designs as carriageway strips (`alignment.paved_widths`,
`coypu_server/paved_widths.py`, `coypu_viewport/scene/track/road_strips.gd`) and let the tram street crossing
take a street as its second track. Its review left four findings, in `ROADMAP.md` under their numbers:

| Finding | What the user sees |
|---|---|
| F363 | Where a tram crosses a street, the street's strip lies 5 cm over the profile and covers the tram's rails |
| F364 | A street without a built corridor is a flat strip at its profile; where the ground falls away its side shows as a wall |
| F366 | Scenario 2's recipe places no `tram_street_crossing`, though the family now takes a street |
| F367 | A street with no section is drawn 7.0 m (trolleybus) or 6.0 m (service road) wide, fixed numbers in the server |

## Deliverables

- `backend/packages/server/src/coypu_server/paved_widths.py` and `road_views.py`; the protocol module of
  `alignment.paved_widths` (`coypu_protocol/messages_roads.py`) if its reply gains a member.
- `client/addons/coypu_viewport/scene/track/road_strips.gd`, and the layer that draws the crossing if
  contract 1 needs it.
- `backend/tests/fixtures/scenarios/scenario_2/` (`recipe.yaml`, `README.md`, `expected.json` and the other
  files a changed count moves), and the scenario's manual chapter (en, cs) with its pictures captured again
  where they change.
- Tests beside the existing paved-width, road-strip, crossing and scenario 2 tests.

## Contract

1. **The strip cut at a crossing (F363).** Where a placed tram street crossing takes a street, the street's
   strip leaves out the crossing's extent along the street: `alignment.paved_widths` gives the strip's
   spans with a gap there (the extent the solver lays the tram's rails over, `0.5 · width / sin(angle)`
   either side of the crossing on the tram, measured along the street), and the client draws the spans it
   is sent. The tram's rails show over the whole crossing in the 3D view, and no hole down to the ground
   shows where the strip is cut: the tram's own track bed fills it, or the gap is drawn as a paved panel at
   the rail head's height, whichever the 3D capture shows right. A street with no crossing is drawn as
   today.
2. **A street over falling ground (F364).** First establish, in a capture and in the report, what shows as a
   wall: the strip's edge, the terrain's draped tiles, or another layer. Then make a street without a built
   corridor read as a street on an embankment or in a cut, not as a slab with a vertical side, without the
   client computing geometry the backend owns. If the honest fix is the backend's (for example simple side
   slopes in the paved spans), report it with its cost first and build it only if it is small; otherwise
   draw nothing below the strip and record the rest as a finding.
3. **Widths from the sections (F367).** A stretch of a street design with no section region, and an imported
   street, take their width from the carriageway edges (`carriageway_edge`) of the section that Draw design
   gives a new design of that mode (the project template's, else the built-in example's). Only where that
   section has no such points does a fixed width apply, and the reply says which one applied. The built-in
   examples stay byte-identical.
4. **Scenario 2's crossing (F366).** The recipe places a `tram_street_crossing` where the cross street crosses
   the tram line. The scenario's expected counts, quantities, cost and drawings are updated to what the
   build gives, and the README says what the crossing adds. Every changed number is listed in the report
   with its old and new value; a change you cannot explain by the crossing is a finding.

## Acceptance criteria

1. Tests, each named in the report:
   - a street crossed by a tram has a gap in its spans over the crossing's extent within 1e-6 m; without the
     crossing it has none;
   - the client builds no chunk inside the gap, and keeps the spans' stations as sent;
   - a design with no region and an imported street take the mode's section's edges; a section without
     edge points falls back to the fixed width, and the reply names it;
   - scenario 2 places the crossing, and its expected file matches the build.
2. Captures, run with `COYPU_CAPTURE_SCREEN=0`: `tutorial_tram_1280`, `tutorial_tram_plan_1280` and a shot of
   the crossing up close in the 3D view (a new shot in one of them); you view every picture that changed.
3. Gates clean: ruff, the format check, `check_deps.py`, the generators' `--check`, `extract_strings.py
   --check` and `check_strings.py`. The full backend suite, the scenario suite, the client unit suite and
   the live suites of the roads and junctions pass.
4. **Mutants**, each killed by a named test: the gap measured along the tram instead of the street; the client
   building across a gap; the fixed width taken although the section gives edges.

## Out of scope

- A built corridor's street surfaces, and `trolleybus_road`'s one-sided crossfall (F305).
- A road crossing a road (refused since T-265), and street junction geometry.
- The structure findings (T-269).

## As built (2026-12-22)

- **The strip cut at a crossing (contract 1).**
  - `paved_widths.crossing_gaps` reads the variant's placed junctions (`junction_core.rows`) and, for each
    solved tram street crossing whose second track is the street, takes the solver's own rails (their
    gauge-face points in the tram's LRS) and the outer edge of each rail's head (the family's
    `head_width_m`), and projects them onto the street (`project_xy`). The gap runs from the least to the
    greatest of those stations, clipped to the street's range: the solver's exact rail ends, so no rail lies
    under the strip at any angle. Gaps that overlap merge into one. `cut` leaves the spans out of the gaps.
  - For straight tracks that is `0.5 · width / tan(angle) + (gauge / 2 + head) · sin(angle)` either side of
    the crossing, not the architect's `… + (gauge / 2 + head) / sin(angle)`: the solver ends both rails
    `0.5 · width / sin(angle)` along the tram from the crossing, so a rail's end lies `(gauge / 2 + head) ·
    sin(angle)` along the street beyond the axis's; the `/ sin` form is the footprint of rails extended to
    both street edges. At 81.9° on a 7.0 m street the gap is 1.269 m either side (it was 3.535 m in the first
    round, the solver's extent on the tram); at 30° it is 6.451 m (it was 7.0 m, which covered the solver's
    rails; finding 3 of the first round reckoned them by the `/ sin` form, 7.617 m, and was wrong).
  - Each gap carries the carriageway's reach and `rise_m`: the tram's rail head over the street's profile at
    the gap's four corners (`to_xyz` of the street's corners projected onto the tram). The reply gains `gaps`
    (`PavedGapDTO`) and keeps its old members.
  - `RoadStrips` builds its chunks over each stretch of spans that join (`runs`), from the spans' own
    stations, and draws each gap as one paved panel in the road material, 5 mm under the rail head, the
    street's rows offset by the gap's reach and lifted by the rise taken linearly between the corners. A
    riser at each end of the panel closes the step up to the strip's surface (the strip is 5 cm over the
    profile, the rail head 3 to 5 cm under it in scenario 2), which a first capture showed as a light seam.
  - A strip is built again when a change names a gap's crossing or tram track, or adds anything that is not
    a shown strip (a new crossing names only itself).
- **A street over falling ground (contract 2).** The wall was the strip's own shadow. The strip lies on its
  profile with nothing under it; where the profile is a metre over the ground, its shadow lies on the ground
  beside it and, seen from low, reads as the strip's vertical side. A level shot (`service_side_level`)
  shows the band apart from the strip, on the ground. The strip and its panels now cast no shadow. Side
  slopes down to the ground are not built: they need the terrain in `paved_widths` and a daylight line per
  station on each side, a new reply member and a new client face, which is not small. It is recorded as a
  finding.
- **Widths from the sections (contract 3).** `paved_widths.mode_section` is the project's own section of the
  mode (its section definitions of that mode, by name), else the first built-in of that mode. Draw design
  assigns no section and the templates name none, so this is the section a new design of the mode would
  take if one were assigned (the regions panel's **Add region** takes the first of the mode too). A stretch
  with no region, a region whose section has no edge on a side, and an imported street take its
  `carriageway_edge` points. Only a side neither gives takes the fixed width (7.0 m trolleybus, 6.0 m road),
  and each span's `source` says `section`, `mode_section` or `fixed`; the reply's `mode_section` names the
  section. `import_spans` takes the project and the alignment. No built-in file changed.
- **Street crossings in the checks (architect's decision after the first round).** A tram crossing a street
  at grade has no switch and no frog: a junction one of whose tracks is a street (a design of a mode that is
  not rail) is left out of `junction.spacing` on all its tracks. Its extent on a rail track overlapping
  another junction's there by more than 1 mm is the new error `junction.street_crossing_overlap` (limit 0,
  arguments `design`, `crossing`, `junction`), with its English sentence in `check_view`, its title and
  sentence in `checks_session.gd`, a row in the data contract and a dated note in ADR 0021. Two crossings of
  one street by a double line meet only on the street, which is not checked, so they give nothing.
- **Scenario 2 (contract 4).** The recipe places a `tram_street_crossing` on Track 1 and on Track 2 at 347 m
  with the cross street second, both in Stage 1. The final checks give no error. The expected numbers that
  change: junctions 2 → 4, `TURNOUTTRACK`, `TURNOUTPANEL` and `SLEEPER` 2 → 4, `IfcRail` 40 → 48,
  `IfcCourse` and `IfcEarthworksFill` 16 → 18, estimate 7 314 089.69 → 7 451 056.99. The street's gaps are
  94.158 to 96.697 m and 97.189 to 99.727 m.
- **Pictures.** A new shot, `tutorial_tram_crossing` (32-crossing.png), shows the crossings up close.
