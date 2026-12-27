# LandXML 1.2 dialects in the COYPU ecosystem

All three producers write `Alignments/Alignment/CoordGeom` with `Line`, `Spiral`, `Curve` children carrying
point elements (`Start`, `PI`, `Center`, `End`) as text `"t1 t2"`, a `Profile/ProfAlign` and a `Cant` block.
Builder's reader (`backend/src/coypu_builder/io/landxml`) handles every dialect through one code path plus a
few detected parameters.

| | Third-party rail CAD export (`Application name="Rail"`) | COYPU Feeder 1.1 | COYPU 2.0 |
|---|---|---|---|
| `Application name` | `Rail` | `COYPU Feeder` | `COYPU` |
| `CoordinateSystem` | absent | `epsgCode="5514"` | `desc="EPSG:5514"`, name/datums |
| Decimals | 6 | 6 | 4 |
| `Line` | Start/End | Start/End | + `length` attr |
| `Spiral` | `length radiusStart radiusEnd rot spiType constant` + PI; `spiType` clothoid, bloss, revBloss or cubicParabola | same (PI approximate, chord relation) | same, no `constant` |
| `Curve` | `radius rot crvType` + Center | same | + `length` attr |
| Vertical | `PVI`, `CircCurve length radius(signed)` | `PVI` + `ParaCurve length` at the same station | `PVI`, `CircCurve length radius` |
| Cant | `gauge="1.435" superelevationBase="1.5" rotationPoint="insideRail" stationType="centreline"` | same, `appliedCant="0"` placeholders | `gauge="1435" rotationPoint="insideRail" equilibriumConstant speed`; `appliedCant` = |mm|, per-station `speed` |

## Coordinate tokens

- The specification order is `northing easting`.
- Czech Křovák practice writes the positive engineering values X (southing) and Y (westing). With a Křovák
  project CRS (EPSG 5514/2065/5513/8353): positive tokens ⇒ `E = −t2, N = −t1`; negative tokens are true
  EPSG:5514 ⇒ `E = t2, N = t1`. (Feeder writes `N E` and strips signs when `force_positive`; COYPU reads
  `E = −t2, N = −t1` unconditionally.)
- Other CRSs: spec order `(N, E)` by default, overridable with `coordinate_order="EN"`. COYPU itself reads
  non-Křovák files as `(E, N)`, so files that round-trip through COYPU in UTM may need the override.
- **Order and sign are separate** (`resolve_coordinates(tokens, crs, coordinate_order, native_order)`):
  - The *order* says which token holds the easting-axis value and which the northing-axis value: `"NE"` =
    `(north-axis, east-axis)`, `"EN"` = `(east-axis, north-axis)`. `"auto"` means the format's native order,
    `"NE"` for LandXML. For Křovák the east-axis value is Y (westing, positive) or E (negative), the north-axis
    value is X (southing, positive) or N (negative).
  - The Křovák *sign* rule then looks at the values only: when every value is positive they are negated into
    `(E, N)`; otherwise they already are East-North. An explicit order therefore also applies to Křovák, so
    `coordinate_order="EN"` with EPSG:5514 `(E, N)` tokens is read as written.
  - For LandXML, `auto` is `"NE"`, so the behaviour above (positive tokens ⇒ `E = −t2, N = −t1`) is unchanged.
    Readers of point clouds and rasters (`io/sources`) declare a native order of `"EN"`.

## Conversion rules (Builder)

- Positions come from each element's own `Start`; only headings are chained. Lines and curves take exact
  headings from their geometry; a spiral inherits the previous element's end heading when it starts on that
  element's end (within 5 cm), otherwise its Start→PI tangent.
- Element length: `length` attribute > chord (Line) / swept angle in `rot` direction (Curve, reflex allowed) /
  `length` (Spiral). Stations follow `staStart` attributes; the alignment's `staStart` is the absolute origin.
- Vertical curves: `ParaCurve` and `CircCurve` are both evaluated as the symmetric parabola; a `PVI` and a curve
  at the same station collapse to one PVI with a curve. A `CircCurve` that gives only its radius takes the length
  `R·|g2 − g1|`. Curves that would overlap are shortened to fit, with a warning that counts them and names the first
  station (T-309).
- Unit (T-309, `units.py`): `Units/Metric` or `Units/Imperial` `linearUnit`, else metres. Coordinates, stations,
  lengths, radii, heights and station equations are converted to metres, with the note `landxml.unit_converted`.
  Known: metre, millimetre, centimetre, kilometre, foot (0.3048 m), US survey foot (1200/3937 m), inch, mile. Any
  other is refused (`landxml.unit_refused`). `elevationUnit`, where given, is the unit of the heights. In a file in
  feet, inches or miles whose gauge is not in metres or millimetres, `appliedCant` is in inches. The reader uses no
  angle and no gradient of the file, so `angularUnit` and `directionUnit` change nothing.
- `StaEquation` (T-309): `staInternal`, `staBack`, `staAhead` become a chainage break of the alignment and of a
  design derived from it. Internal stations stay on the `staStart` basis. A missing `staBack` is the chainage that
  reaches the place. Left out, each with a warning that names the station: an equation without `staInternal` or
  `staAhead`, with `staIncrement="decreasing"`, off the alignment, or at the station of another. One whose `staBack`
  is more than 1 mm from the chainage that reaches it is kept, with a warning.
- Cant: `appliedCant` as |mm|; gauge/superelevation base auto-detected as metres when < 10; `rotationPoint`
  → `RotationPivot`.
- Cant `transitionType` (T-169): the value on a `CantStation` applies to the interval that starts at that
  station. `bloss` gives a Bloss ramp; an empty value or `linear` gives a linear ramp; any other value warns
  (`cant transitionType '<value>' is not modelled`) and reads as linear. The ramp shapes are kept only when some
  interval is Bloss and the stations are strictly increasing; otherwise they are dropped with a warning (for
  unsorted stations) or read as linear (no Bloss interval). A `transitionType` on the last station has no
  interval and is ignored.
- The conversion report records max end-point closure, max heading jump and spiral PI mismatch; the Kralupy
  fixture closes to < 2 mm and matches COYPU's dense polyline within 2 cm (COYPU discretises from the
  approximate PI).

## Builder writes (T-169)

`write_landxml` (`backend/packages/io-landxml/src/coypu_io_landxml/writer.py`; CLI `coypu-builder-backend landxml export`)
is the inverse of the reader above. It writes LandXML 1.2 in the reader's own convention, indented by two
spaces per level.

- Root: `Application name="COYPU Builder" version=<package version>`, `Units/Metric` (`linearUnit="meter"`),
  `CoordinateSystem epsgCode=<n> desc="EPSG:<n>"` for an EPSG CRS, else `CoordinateSystem name=<CRS name>`.
- `Alignments/Alignment` with `name`, `length`, `staStart` (absolute station, metres). Names are XML-escaped
  (`& < > "`), and a name with a control character (code below 0x20, which includes tab and newline) is refused,
  since such a character cannot be carried unchanged.
- `CoordGeom` children, each with `staStart`, Start and the other points as text `"N E"`:
  - `Line`: `length`, Start, End.
  - `Curve`: `crvType="arc"`, `rot` (ccw/cw), `radius` (the positive radius), `length`, Start, Center, PI, End.
    The PI is the tangent intersection; the PI of an arc is informational, since the reader takes the arc from
    Center. A parallel pair of tangents places it at the chord midpoint.
  - `Spiral`: `spiType` (`clothoid`, `bloss` or `cubicParabola`), `rot`, `radiusStart`, `radiusEnd` (`INF`
    where the curvature is zero), `length`, Start, PI, End. The reader takes the spiral's heading from Start to
    PI, so a spiral whose PI does not lie ahead of its Start is refused (see below).
- `Profile/ProfAlign name=<alignment>`: `PVI` (station and elevation), `ParaCurve length` and
  `CircCurve length radius` (radius only when given).
- `CoordinateSystem verticalDatum`: the name of the project's height system (T-309, `accuracy.md`), when it has one.
- `Cant name=<alignment>`: `gauge` and `superelevationBase` in metres, `rotationPoint="insideRail"` for the low
  rail pivot and `"centerline"` for the centreline pivot. One `CantStation` per cant station: `station` (metres),
  `appliedCant` (the magnitude in mm, since `CantProfile` stores magnitudes; the direction is carried by
  `curvature`), `curvature` (`ccw` or `cw`: the sign of the horizontal curvature at that station, so a cant on a
  left-hand curve and on a right-hand curve differ in sign) and `transitionType="bloss"` on a Bloss ramp.
  The `Cant` element is omitted when the cant is zero and the gauge, base and pivot are the reader's defaults
  (1435 mm, 1500 mm, low rail); the reader rebuilds those defaults.
- Numbers: every float is `repr`, the shortest text that reads back to the same float. A non-finite value raises
  `ValueError` naming the element and is never written. `INF` appears only as a radius.
- Coordinates: LandXML order is N then E. For EPSG:5514 the default `krovak_tokens="positive"` writes the
  engineering values (−N, −E), and `"negative"` writes the true (N, E). An element whose tokens the reader would
  take with the wrong sign raises `ValueError` naming the element rather than being written.
- Clothoid through zero curvature: a `Spiral` has one `rot`, so a clothoid whose curvature changes sign is split
  at its zero-curvature point into two clothoids, the first from k0 to 0 and the second from 0 to k1, each with
  its own `Spiral` element. **The element count of such an alignment therefore grows by one per split.** The
  second part's `staStart` is the zero-curvature station.
- Refused with `ValueError` naming the element:
  - a Bloss whose curvature changes sign (no split is written for a Bloss);
  - a spiral whose PI does not lie ahead of its Start on the start tangent (`t <= 0`), or whose tangents are
    parallel (a turn of pi, as `Clothoid(1000, 2000, 0.3, 400, 0, 1/50)` has, or more);
  - a name with a control character;
  - an application name the reader reads as a dialect (`COYPU`, anything containing `feeder`, `Rail`), since the
    reader keys dialects on that name. The default `COYPU Builder` is accepted.
- Not written: `Mode` (LandXML carries no mode), and the cant stations of a zero cant with default parameters.
- CLI (`landxml export`): refuses a geographic CRS (EPSG:4326 and the like) with one sentence; refuses an
  output that is the source file, even with `--force`; refuses an existing output unless `--force`, using the
  same `check_overwrite` as `envelope`.

### Round-trip precision and tolerances

The reader rebuilds a curvature as sign / radius, and a span as end minus start, so a few values are not
bit-equal after a round trip. The writer writes the plain `repr` values and does not search for a neighbouring
float: that search was removed because it never changed an output. Every tolerance below is the one the test
asserts, with the measured figure beside it.

| Round trip | Compared | Asserted | Measured |
|---|---|---|---|
| Kralupy XML | kinds, stations, lengths, starts, curvatures, radii, headings, dense positions | exact (`==`) | all exact; dense 0 m |
| Kralupy COYPU archive | the same | exact (`==`) | all exact |
| T-165 goldens (8 elements; 2 Bloss refused) | parameters | exact | exact; dense positions up to 4.3e-14 m |
| T-165 goldens, dense positions | positions | 1e-13 m | up to 4.3e-14 m |
| Tram loop, EPSG:32633 | heading, curvature, radius | heading 2e-15 rad, relative 1e-15 | heading 1.8e-15 rad (one arc one ulp off in radius) |
| Tram loop, dense positions | positions | 1e-13 m | up to 6.7e-14 m |
| Chain, EPSG:32633 (small coordinates) | headings | 1e-12 rad | 4.4e-16 rad |
| Chain, EPSG:32633, dense positions | positions | 1e-9 m | 1.6e-13 m |
| Chain at Křovák (−732000, −1024000) | headings | 1e-12 rad | 6.1e-13 rad |
| Chain at Křovák | radius | relative 1e-12 | 2.1e-13 |
| Chain at Křovák | dense positions | 1e-9 m | 1.6e-10 m |
| Clothoid split at zero curvature | dense positions, headings | 1e-9 m, 1e-12 rad | passes |
| Kralupy, second generation | the written bytes | byte-identical | byte-identical |
| Chain, second generation (UTM) | dense positions, headings | 1e-12 m, 1e-12 rad | 0 m, 0 rad |

Measured, not asserted, facts about the precision:

- Random curvatures: `sign / (sign / k)` differs from `k` for 12.1% of 200 000 samples drawn uniformly from
  1e-4 to 5e-2 with random sign. On the test fixtures 0 of the 32 Kralupy spiral curvatures differ.
- Arc radius: read from `Center`, so it can differ from the written radius by about 3e-10 m at 5.5e6 m
  coordinates (the chain at Křovák coordinates reads back at 2.1e-13 relative).
- Headings: within 1e-12 rad for test coordinates of a few hundred metres; 3.4e-12 rad at 5.5e6 m.
- Limitation: a spiral that the reader cannot place from its PI is refused (above), so no file is written that
  the reader would read backwards.

### COYPU and the written files

Measured on 2026-12-10 against a read-only COYPU checkout, with COYPU's own `ParseLandXML` and its internal
Křovák positions (E = −y, N = −x). The test asserts 1 mm.

- Kralupy fixture: largest difference 0.66 mm over 18.2 km, length difference 0 m. The original Feeder file gives
  0.33 mm at the same stations, so most of the 0.66 mm is COYPU's spiral model, not the writer.
- Synthetic clothoid alignment: 1.6e-10 m.
- Through WGS84 and pyproj twice, both files show about 1.3 to 1.4 mm; that is pyproj's own round-trip error on the
  Křovák path, not geometry. It is reported, not asserted.
- PIs against the Kralupy source: the 32 spirals that carry a PI in the source agree with the written PIs to a
  largest difference of 0.73 mm (mean 0.27 mm); the source carries no PI on its curves.
- Bloss and cubic parabola elements are not read as written. COYPU's `discretizeSpiral` always uses its clothoid
  model; `spiType` is parsed and stored but not used. A 180 m Bloss entry therefore deviates by 1.8 m, and a
  120 m cubic entry by up to 4 cm.
- COYPU negates Křovák values unconditionally for EPSG:5514 (`readfile.py`, `transformToLatLon`). By that code, a
  file written with `krovak_tokens="negative"` would be read with the wrong sign; this was not run. The writer's
  default (positive) is the form COYPU reads.
- The interop test reads COYPU without writing bytecode into its checkout (`python -B`, with
  `PYTHONDONTWRITEBYTECODE=1`), and asserts that no `.pyc` file appears there.
