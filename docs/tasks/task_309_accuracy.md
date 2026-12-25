# T-309: Is it accurate enough? An independent check, map scale, and a setting-out table

**Milestone:** Phase 4, quality. **Depends on:** the design core, T-222 to T-226, T-287. **ADRs:** 0004, 0015, 0018, 0024, 0026.
The user asks whether coordinates, models and so on are accurate enough for civil and railway engineering. The repository has good round-trip tests, but most compare the code with itself. Three things are known to be missing: a check by a second method, any word on **map scale** (in central Bohemia a length on the national grid is
about 90 mm/km short by the projection and a further 30 to 40 mm/km by the height, together 1 : 8 000), and a **setting-out table** a surveyor can use.

## Contract, in this order (cut from the end)

1. **A second method.** Under `backend/tests/accuracy/`, a small evaluator that shares no code with the product and uses other formulas (adaptive quadrature with compensated sums for transition curves, closed forms where they exist, exact fractions for polygons). It checks, on synthetic cases with awkward values (large grid coordinates, R 20 m trams, R 10 000 m lines, clothoid, cubic parabola and Bloss transitions,
   reverse curves with no straight between, cant ramps over transitions, 40 ‰ grades, an alignment 30 km from the base point) and on the Kralupy fixture: position, bearing, curvature, station from a point, height on straight grades and in vertical curves (say how far the parabola is from the circle and when that matters), cant and the two rail heads, offset tracks, turnout ends, section
   points, the corridor's surface between its stations, volumes in curves (the end-area error against an exact solid), clearances, platform edges and wire heights.
2. **Through every door.** The same points as written to and read back from LandXML, IFC, DXF, CSV, glTF, the sheets and the reports; and as the client shows and measures them (golden values, no client geometry).
3. **An error budget** in `docs/data-contracts/accuracy.md`: per quantity what practice needs, with a plain reason, what the code guarantees, what was measured, and where the limit lies (distance from the base point, radius, sampling). Repair what misses its need. A repair that changes a golden file or a scenario's numbers is described with old and new values.
4. **Map scale.** `project.map_scale {e?, n?, h?}` answers the projection's scale, the height's and both together, in mm/km, for the project's coordinate system at a point (by default the middle of the design). Shown in the project's Inspector; the measuring tool shows the true length on the ground beside the map length when they differ by more than 1 mm; the manual says plainly that
   stations and design lengths are map lengths.
5. **A setting-out table.** `design.setting_out {design_id, points: "main"|"interval"|"both", interval_m, lines: axis, left rail, right rail, offsets, order: "EN"|"YX", decimals}`: the main points of the horizontal and vertical alignment and of cant by their usual names, and points at an interval: station, both coordinates, height, bearing in gon, radius, cant, grade, and the
   distance to the point before. As CSV, XLSX and a PDF table, from the Export menu. Positive Y and X for the national grid's surveyors on request.
6. **Heights.** A source whose height system differs from the project's, or is unknown, says so at import and in the Inspector, with the usual size of the difference where it is known. The project's height system has a name, which goes to LandXML, IFC, the sheets and the setting-out table.

## Rules

A finding is a number with a case that shows it, not an opinion. Do not widen a tolerance to make a check pass. `engines` stays untouched. No name of a national standard outside the places `CLAUDE.md` and the packs allow: write "practice needs" with the reason.

## Acceptance criteria

1. The accuracy tests run in under 60 s together. Two mutants (a wrong sign in the cant pivot; end areas without the curve's correction) are caught.
2. The budget table is complete for the list in point 1, with no empty "measured" cell.
3. Map scale at three places agrees with an independent computation within 0.5 mm/km. The setting-out table of a hand-computed curve agrees within 0.1 mm, and its files read back.
4. A manual section "How accurate is it?" (en, cs), one page, for engineers.

## As built
