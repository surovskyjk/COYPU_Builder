# Accuracy budget (T-309)

What each quantity needs in practice, what the code guarantees, and what a second method measured. The second
method is `backend/tests/accuracy/`: `reference.py` evaluates lines, arcs, clothoids, parabolas, cant and
chainage breaks from their textbook definitions by numerical integration, and `krovak.py` the grid from its
published formulas. Neither imports a module of the product. Every row is held by a test of that folder, and
its assertion prints the measured value. A value that misses its need is a fault: change the code, not the need.

*Practice needs* is the largest error that changes nothing on site: a setting-out point is marked to 1–3 mm, a
track is laid and tamped to 1–2 mm across and in height, an existing point is surveyed to 5–20 mm.

## Geometry

| Quantity | Practice needs, and why | The code guarantees | Measured | Where the limit lies |
|---|---|---|---|---|
| Position on a straight, an arc, a transition | 0.1 mm: a tenth of what an instrument marks | 1e-6 m (golden tests) | 9.3e-7 mm | 64-bit E and N resolve 1e-7 mm at 1 000 km |
| Bearing | 1e-4 gon: 0.16 mm at 100 m | 64-bit | 6e-14 gon | none reached |
| Curvature | 1e-9 1/m | 64-bit | 5e-18 1/m | none reached |
| Station of a point near the track | 0.1 mm | 1e-6 m | 1.6e-6 mm | on the inside, not past the curve's centre |
| Position behind a straight of 30 km | 0.1 mm | no error is carried over | 9.3e-7 mm | elements of a file keep the file's own gaps |
| Height on a grade or in a vertical curve | 0.1 mm | 64-bit | 6e-11 mm | see the next row |
| Parabola in place of the circle of the same radius | 1 mm | the parabola, as most design tools draw it | 0.80 mm at R 2 500 m and 80 ‰; 0.49 mm on a tram's R 300 m | grows with the grade change cubed |
| Height of the high rail in cant | 0.5 mm | asin(D/b) about the low rail | 0.112 mm, the cosine of the grade | grade 60 ‰ and more |
| Distance of parallel tracks on straights and arcs | 1 mm: a clearance | exact offset | 1.2e-6 mm | |
| The same in a transition | 10 mm: two tracks are laid to a centimetre of their spacing | the clothoid nearest to the offset line | 0.28 mm on a main line, 5.08 mm on a tram curve of R 25 m | short transitions into small radii |
| Height of a parallel track against its main track, in the cross-section | 2 mm: a track is tamped to 1–2 mm | a vertical curve over each transition, a rounding of at most 2 m at a joint without one | 0.09 mm at R 300 m and 40 ‰ (1.0 mm on Bloss transitions), 0.13 mm without transitions; 0.8 mm on a tram's R 25 m and 80 ‰ | one parabola over a transition |
| The same where a joint lies under a vertical curve | 5 mm | the curve is cut at the joints into curves that touch | 0.3 mm at R 300 m, 1.0 mm on a tram | a joint within 0.2 m of the curve's end is not a cut |
| The same in a chain of parallels | 2 mm to the track beside it | the ends of the curves stand opposite each other | 0.25 mm; 0.33 mm to the first track after two links | grows with each link |
| End of a turnout; its bearing | 0.5 mm; 1e-4 gon | 64-bit | 8.9e-7 mm; 3e-10 gon | |
| Platform edge | 1 mm: the gap to a vehicle's step | 64-bit | 9.3e-7 mm | |
| Contact wire at a support: across; height | 10 mm; 10 mm | laid in the canted plane | 0.41 mm; 7.2 mm | height by a 60 ‰ grade |
| Distance of a mast from the track | 5 mm | 64-bit | 2.6e-11 mm | |
| Station past a chainage break | 0.1 mm | exact | 0 mm | |

**The rule of a parallel track's height.** In each cross-section normal to the main track's axis both tracks have the
same rail level: the low rail and the cant are as each track has them, and `h_p(s_p) = h(s)` at the foot `s_p` of the
cross-section at `s`. The two tracks are not equally long in a curve, so on an arc of radius R at the distance d the parallel's
gradient is `i · R / (R ∓ d)`. `backend/tests/accuracy/test_parallel_heights.py` holds it on both sides, for straights of 100
to 900 m, R 25 to 1 000 m and 5 to 80 ‰.

The imported example line, read from its file and evaluated twice, agrees within 0.73 mm at the elements' ends and
0.54 mm between them: the file itself rounds its coordinates. In height it agrees within 3e-11 mm, except where two of the file's
vertical curves overlap (km 16.531 to 16.792). There the reader shortens both, up to 569 mm from the curves as
written, and now says so when the file is imported.

## Volumes and surfaces

| Quantity | Practice needs, and why | The code guarantees | Measured | Where the limit lies |
|---|---|---|---|---|
| Volume on a straight | 0.1 %: a survey of a cutting is known to 1–2 % | average end area | 1e-12 % on prisms | sections every 1–2 m |
| Volume in a curve | 0.1 % | end area with the centroid's radius (Pappus) | 1e-12 % | the section must not reach the curve's centre |
| Drawn corridor against the true curve | 10 mm | a section where the chord strays 5 mm | 6.25 mm at R 20 m, 5 mm at R 60–300 m | display only; volumes do not use the chord |

## Coordinates

| Quantity | Practice needs, and why | The code guarantees | Measured | Where the limit lies |
|---|---|---|---|---|
| WGS 84 to the Křovák grid | 1 mm against the same published operation | the operation named in the import | 0.73 mm | the operation itself is good to **1 m** |
| Middle of the Czech Republic and east of it | the same operation everywhere | chosen once for the project, not point by point | no step | before T-309 a step of 0.44 m lay across the east |
| Map scale at three places | 0.5 mm/km | the projection's formulas and the mean Earth radius | 0.0014 mm/km | heights stand for heights above the ellipsoid: 7 mm/km at most |
| Setting-out table; its files | 0.1 mm | one rounding, at the end | 1.2e-7 mm; 0.048 mm at 4 decimals | 3 decimals round by up to 0.5 mm |

A coordinate converted from WGS 84 or from a satellite receiver is **not** a survey coordinate: the operation is
good to a metre. Points for setting out come from the national grid, measured in it or converted by the
surveyor's own key.

## Through every door

| Way out | Practice needs | The code guarantees | Measured | Remark |
|---|---|---|---|---|
| LandXML, written and read back | 0.1 mm | shortest text that reads back equal | 9.4e-7 mm | names the height system in `verticalDatum`; station equations come back exactly |
| LandXML in feet, US survey feet, mm, cm or km | 0.1 mm | each length times the unit's metres | under 0.01 mm | any other unit is refused |
| IFC, read back by the product | 0.1 mm | 64-bit | 9.3e-7 mm | |
| IFC, evaluated by another program's kernel | 1 mm on the rails | the rail axis along the slope | 0.056 mm; 0.63 mm in cant ramps | in a ramp the rail heads lie 1–10 mm along the track, by the format's own ramp direction |
| DXF | 0.1 mm | 64-bit text | 0 mm | |
| CSV of a design; the report workbooks | exact | shortest text; the stored number | 0 mm | the shown number format rounds, the cell does not |
| glTF | 1 mm | 32-bit, each mesh about its own origin | 0.045 mm | |
| Sheets | what the style prints | heights and lengths to 10 mm, grades to 0.1 ‰, a radius to the metre, or to the mm where it is not whole | R 303.75 printed as 303.75 | the setting-out table, not the sheet, gives coordinates |
| The 3D view | 5 mm | 32-bit, about the base point | 0.125 mm near it, 0.99 mm at 30 km | move the base point for a design more than 100 km off |
| Stations the client reads | 0.01 mm | a 32-bit station and its remainder | 4.7e-7 mm at 400 km | the 32-bit part alone was 10 mm off |

## Map lengths and ground lengths

Coordinates, stations and design lengths are lengths on the map. `project.map_scale` gives the difference for a
place in millimetres per kilometre of ground: the projection's scale `m − 1`, the height's `−H / (R + H)` with
the ellipsoid's mean radius of curvature R, and `m · R / (R + H) − 1` together (`coypu_kernel/map_scale.py`).

| Place | Projection | Height | Together |
|---|---|---|---|
| 50.24° N 14.31° E, 180 m | −89.8 | −28.2 | −118.0 mm/km |
| 49.83° N 18.26° E, 220 m | +23.5 | −34.5 | −10.9 mm/km |
| 49.22° N 17.67° E, 230 m | −94.5 | −36.1 | −130.6 mm/km |

A 25 m rail differs by 3 mm there, a 300 m bridge by 35 mm. The measuring tool gives the ground length
beside the map length when they differ by more than 1 mm.

## Heights

`coypu_kernel/heights.py` names the height systems by their EPSG codes. A project's system is its setting
`heights.system`, else the one its grid implies (`Bpv` for the Křovák grid). A terrain or a model whose system differs, or is
not named, is read as it is, with a warning at import and in the Inspector that gives the usual difference where it is
known: 42 to 48 m between a height above the ellipsoid and a levelled one in Central Europe, and 0.05 to 0.2 m
between two levelled systems. No height is ever changed.

## The angle of the canted frame

The cant D is measured along the vertical and the base b along the canted plane, so the roll is `asin(D/b)`. IFC 4.3
defines it the same way: `RailHeadDistance` is the distance of the rail heads along the slope. `atan(D/b)`
would be 0.029° less at 150 mm on 1 500 mm: 0.7 mm on the outer rail and 2.7 mm across on a wire at 5.5 m.

## Known limits

- A parallel track that an earlier version of Builder derived keeps its old heights until it is derived again. They
  are up to 86 mm off at R 300 m and 40 ‰, and 178 mm on a tram. The project names each such track when it opens.
- A place in ETRS89 is read as WGS 84: 0.05–0.07 m in the Czech Republic, 0.8–1.05 m in Slovakia.
- A cant given further than 250 m from any curve turns no section, since it has no low side.
