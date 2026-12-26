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

The numbers are in `docs/data-contracts/accuracy.md`; every row has a test in `backend/tests/accuracy/` (135 tests, 37 s).

- **Second method.** `reference.py` (chains of lines, arcs, clothoids, Bloss and cubic parabolas by quadrature with
  compensated sums, parabolas and circles, exact ring sectors) and `krovak.py` (the grid from its formulas). A test
  holds that neither imports the product.
- **Repaired**, old and new values:
  - volumes in curves use the centroid's path: the fill of R 20 m was 10.8 % short, R 60 m 3.9 %, R 300 m 0.8 %; now exact. The
    test case's fill 36 534.9 → 36 538.9 m³, its sub-ballast 1 998.8 → 1 998.66 m³;
  - the corridor's surface takes a section where the chord would stray 5 mm: 156 mm at R 20 m → 6 mm;
  - contact wires, messengers and portals lean with the track: at 150 mm of cant a wire hung 0.55 m to the outside of the
    collector's middle, now 0.4 mm;
  - the IFC rail axis: in right-hand curves it leaned to the left, up to 596 mm in height 3.2 m from the axis; now 0.06 mm;
  - Czech places south of 49.61° N in the east took the Slovak datum operation, 0.6–1.1 m off with a step of 0.44 m
    inside a data set; the operation now follows the border (`coypu_kernel/datum.py`);
  - a LandXML `CircCurve` with a radius alone was dropped; curves shortened by an overlap now give a warning;
  - stations reach the client in 64 bits (`station_rest`), and the section regions, structures, the design's patch and the plan's labels
    send them back unrounded (F464: a region at 300 km ended 31 mm past the design);
  - a radius on a sheet is never rounded by more than 0.5 mm (303.75 was printed 304).
- **F266.** IFC 4.3's `RailHeadDistance` is along the slope, so asin(D/b), as the kernel has it. atan would be 0.029° less at
  150 mm: 0.7 mm on the outer rail, 2.7 mm on a wire at 5.5 m.
- **Map scale** `project.map_scale`; `measure.points` answers `ground_length`; the Inspector's Map scale.
- **Setting out** `design.setting_out` (a read, 64-bit E and N) and `design.export_setting_out` (a job; `order`,
  `decimals`, `language`), the dialog under **IFC ▾ › Setting-out table…**, where the exports are.
- **Heights** the setting `heights.system`, else the name the grid implies; `import.heights_*` warnings; the name in LandXML
  (`verticalDatum`), IFC, a profile's and a cross-section's datum on a sheet, and the setting-out table.
- **Not repaired, with their numbers in the budget:** a parallel on the right of a reverse curve without a straight, refused for an overlap of 10 mm shown
  as 0.0 m; ETRS89 read as WGS 84 (0.8–1.05 m in Slovakia); heights to 10 mm and grades to 0.1 ‰ on the sheets.

### Second repair round (heights of parallels, chainage, units)

- **Parallel tracks (F495).** `coypu_design/alignment/parallel_profile.py`: in each cross-section normal to the main track both
  tracks have the same rail level. `tests/accuracy/test_parallel_heights.py` measures it by the second method, both sides:

  | Case | Before | Now |
  |---|---|---|
  | R 300 m, 40 ‰, straights 500 m (Bloss transitions) | 86 mm | 0.08 mm (1.0 mm) |
  | Tram R 25 m, 80 ‰, straights 900 m | 154 mm | 0.8 mm |
  | The audit's tram line, vertical curves over joints | 178 mm | 1.1 mm |
  | R 300 m, vertical curve over a joint | 78 mm | 0.3 mm |
  | The imported example line | 17.3 mm | under 1 mm |

  - A transition on a grade is one vertical curve, a joint without a transition is rounded over at most 2 m, and a vertical curve
    of the main track is cut at the joints under it. The curves touch: the gradient never turns at a point, which the IFC export
    refuses (1e-9). One that strays more than 1 mm is halved. An arc and a level track get nothing.
  - No point is set inside a vertical curve. A joint nearer than 0.2 m to the curve's end is no cut.
  - `VPI.derived` marks a point of the derivation, in the design, the file and `VPIDTO`. `gradient.max` reports a grade line once,
    where it is steepest, and `vertical_radius.min` touching curves once, without the roundings. There is no check
    of profile angles or of the least length of a gradient. An edit after detaching makes a point the designer's.
  - An older project: opening derives nothing. `project.open` names each track that is off, `DerivedDTO.outdated_mm` says how far,
    and **Derive again** sends the track's own rule (`design.set_spacing_rule`), one step that undo takes back.
  - A drawn long section labels the designer's points only (`VpiRow.derived`), and the short pieces of the derivation's own shape
    count as no missing labels in its band and get no ticks (`VerticalRow.derived`).
- **Station equations.** `StoredAlignment.chainage_breaks`: an import keeps the file's `StaEquation`s, a derived design takes them,
  the bands, sheets, setting-out table and exports show them. 12 750 now reads 20 250. Five keyed warnings, each with its station.
- **Units.** `coypu_io_landxml/units.py` converts lengths, coordinates, radii, stations and heights; an unknown unit is refused. A
  file in feet gives its cant in inches unless its gauge is metric: an assumption, with no real file to prove it. The text of a
  file in another unit is not kept for COYPU's engines, which read it as metres.
- **Setting out.** Y, X is refused outside the Křovák grid (`setting_out.order_not_krovak`), and the dialog does not offer it.
