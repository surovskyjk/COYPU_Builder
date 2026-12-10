# T-169 — LandXML writer for alignments (P2.M1)

## Context

Phase 2's exit includes "LandXML is exported and COYPU reads it" (ROADMAP, P2.M1 and P2.M2). Builder reads
LandXML 1.2 in every dialect of the COYPU ecosystem (`io/landxml/reader.py`,
`docs/data-contracts/landxml-dialects.md`), but cannot write it. This task adds the writer, the exact inverse
of the reader for every element type the domain has, including T-165's Bloss and cubic-parabola transitions
and Bloss cant ramps.

The base is master plus T-165, which is accepted but not yet committed. Apply T-165 first (see Setup). T-169
lands after T-165, and before the T-164 restructure is re-applied.

## Setup

The worktree starts at master. Before any work, apply T-165:
- `git apply --binary <SP>/arch150/t165pack/t165_tracked.patch`;
- `tar --force-local -xf <SP>/arch150/t165pack/t165_untracked.tar` from the worktree root (6 new files,
  listed in `t165_untracked.txt`).

SP is the architect's scratchpad, named in the brief. Leave T-165's files as they are: they are not yours to
change, unless a reader change below needs one line in them. Report any such line.

## Reference (read-only, outside the repository)

- COYPU Feeder's `src/landxml/builder.py` (location in `CLAUDE.local.md`): the dialect COYPU is known to read.
  Match its element and attribute conventions where LandXML allows a choice.
- COYPU's `readfile.py` (`ParseLandXML`, `discretizeSpiral`): what COYPU needs from a file.
- Copy no code or data from either into the repository.

## Deliverables

- `backend/src/coypu_builder/io/landxml/writer.py` (new), exported from `io/landxml/__init__.py`.
- `backend/src/coypu_builder/io/landxml/reader.py`: only what the round trip needs. That includes reading
  `CantStation@transitionType` into `CantProfile.ramp_shapes`, so Bloss ramps survive.
- `backend/src/coypu_builder/cli/landxml.py` (new) and its subcommand in `__main__.py`.
- `backend/tests/test_landxml_writer.py` (new).
- `backend/tests/test_landxml_coypu_interop.py` (new, opt-in, see acceptance 4).
- `docs/data-contracts/landxml-dialects.md`: a "Builder writes" section, giving the exact elements,
  attributes, units, coordinate convention and number format.

## Contract

- `write_landxml(alignments: Sequence[Alignment], crs: ProjectCRS, *, krovak_tokens: str = "positive",
  application: tuple[str, str] = ("COYPU Builder", <package version>)) -> bytes`
  - UTF-8 with an XML declaration, LF line endings, two-space indentation, the LandXML 1.2 namespace.
  - Shape: `Units` (metric, metres), `CoordinateSystem` (`epsgCode` when the CRS has one), `Application`,
    and one `Alignments` holding one `Alignment` per input.
    - Each `Alignment` has its `name`, `staStart` and `length`.
    - Its children are `CoordGeom`, then `Profile` (`ProfAlign`), then `Cant`, as Feeder writes them.
  - **Numbers.** Every float is written as Python's `repr` (the shortest text that reads back to the same
    float), so every written value reads back bit-identical. Never write `nan` or `inf`: a non-finite value
    raises `ValueError` naming the alignment and the element. A straight end radius is written `INF`, which
    the reader accepts.
  - **Coordinates.** LandXML order is northing then easting.
    - For a Křovák CRS, `krovak_tokens="positive"` (the default) writes the positive engineering values
      (X, Y) = (−N, −E). That is the Czech practice, and what Feeder and COYPU use.
    - `"negative"` writes the true EPSG:5514 values (N, E).
    - For every other CRS the option is ignored, and the tokens are (N, E).
    - The reader's `resolve_coordinates` maps either back to the same (E, N).
  - **Elements.**
    - `Line`: `Start`, `End`, `staStart` and `length`.
    - `Curve`: `rot`, `radius`, `length`, `staStart`, `crvType="arc"`, and the points `Start`, `Center`, `End`
      and `PI`.
    - `Spiral`: `rot`, `length`, `radiusStart`, `radiusEnd`, `staStart`, `spiType`, and the points `Start`,
      `PI` and `End`. The PI is the intersection of the start and end tangents.
      - `spiType` is `clothoid`, `bloss` or `cubicParabola`.
      - A cubic parabola's `length` is its arc length, and its one finite radius is on the arc side, as the
        reader expects.
  - **Profile.** `PVI` for each VPI. A `ParaCurve` (length) for a parabolic vertical curve. A `CircCurve`
    (length and radius) for a circular one.
  - **Cant.**
    - `Cant` has `gauge` (in metres), `superelevationBase` (in metres) and `rotationPoint`, from
      `RotationPivot`.
    - Each `CantStation` has `station`, `appliedCant` (mm) and `curvature` (`cw` or `ccw`, from the
      horizontal curvature at that station). Where `ramp_shapes` says Bloss, it also has
      `transitionType="bloss"` on the station that starts the ramp.
- **CLI.** `coypu-builder-backend landxml export <source> -o <out.xml> [--crs EPSG:n]
  [--krovak-tokens positive|negative]`.
  - `<source>` is anything Builder's import framework reads as alignments: a LandXML file or a COYPU
    archive.
  - It writes every alignment of the source.
  - It prints one line per alignment: its name, its length, and the counts of each element type.
  - Exit codes: 0 on success, 1 for unusable input, with one sentence explaining why.

## Invariants

- The domain is unchanged. The writer only reads `Alignment`, `HorizontalAlignment`, `VerticalAlignment` and
  `CantProfile`.
- A file written by Builder is read by Builder's reader with no `ConversionReport` warning. The writer's End
  and PI points are the domain's own computed points.
- No local paths, vendor names or proprietary data in fixtures. New fixtures are synthetic, or Builder's own
  written output of the existing open fixtures.

## Acceptance criteria

1. **Round trip, for every alignment Builder has in the repository.** That means:
   - the Kralupy LandXML fixture;
   - the Kralupy COYPU archive (`kralupy_neratovice_092.coypu`, which T-165 rebuilds as clothoids);
   - the alignments the synthetic fixture builders make (`fixtures/synthetic/*.py`, for example
     `build_tram_loop`);
   - T-165's Bloss and cubic-parabola golden alignments, and a built alignment with Bloss cant ramps.

   For the first two, read, then write, then read again. For the rest, which are built in memory, write, then
   read. Compare the alignment read back with the one written:
   - station bounds and the alignment's start and end: equal, `==`;
   - segment types: equal, in order;
   - element lengths, radii and end curvatures, start points, vertical stations, heights, curve lengths and
     kinds, cant stations, values and ramp shapes, gauge, base and pivot: equal, `==`;
   - headings: within 1e-12 rad;
   - the dense polyline (`sample` at 0.5 m): within 1e-9 m;
   - the `ConversionReport`: no warnings.
2. **A second generation is stable.** Writing the re-read alignment gives a file whose numbers differ from the
   first file's by at most 1e-9 m (positions) and 1e-12 rad (headings). Report whether it is byte-identical,
   and if not, which values differ and by how much.
3. **Both Křovák token conventions** read back to the same (E, N): a test with each, and one with a non-Křovák
   CRS (for example EPSG:32633).
4. **COYPU reads the written file.**
   - `test_landxml_coypu_interop.py` is skipped unless `COYPU_SOURCE` (a COYPU checkout) and
     `COYPU_PYTHON` (that checkout's interpreter) are set.
   - It writes Builder's Kralupy round trip and one synthetic clothoid alignment to a temporary folder. In a
     subprocess under `COYPU_PYTHON`, it runs a small driver that calls COYPU's
     `readfile.ParseLandXML(text, "EPSG:5514", 0)` and prints the sampled positions as JSON. It then compares
     them with Builder's own positions at the same stations. Positions must agree within 1 mm, and the total
     length within 1 mm. State the tolerance you reach.
   - Run it once against the COYPU clone the architect names, which has its own `.venv`. Read it only.
     Never write in it, and never put its path into the repository. Report the results.
   - For Bloss and cubic-parabola files, report what COYPU does with them (it may read them as clothoids).
     No requirement there.
5. **Hostile and edge input:**
   - a non-finite value raises `ValueError` naming the element;
   - an empty profile writes nothing for `Profile`, and reads back as the constant profile;
   - a zero cant writes no `Cant`;
   - a single-element alignment, and an alignment starting at a non-zero station (Kralupy's `staStart`), both
     round-trip.
6. **Mutants** in scratch copies, each failing a test:
   - `%.6f` instead of `repr`;
   - N and E swapped;
   - `krovak_tokens` ignored;
   - `spiType` always `clothoid`;
   - `rot` inverted on spirals;
   - Bloss `transitionType` dropped;
   - `CircCurve` written as `ParaCurve`.
7. **The CLI** exports the Kralupy fixture, and the output round-trips as in 1. Bad input exits 1 with a
   sentence.

## Out of scope

- Chainage breaks (`StaEquation`): they live on T-172's `AlignmentDesign`, and come with the P2.M2 export
  command.
- The server method and the client's export button: P2.M2.
- IFC and DXF output.

## Verification

- `test_landxml_writer.py` and `test_landxml_coypu_interop.py` (with the variables set once, then without).
- `test_lrs_golden.py`, `test_transitions.py`, `test_cant_ramps.py`, and the reader's existing test modules
  (`test_landxml*`, `test_coypu*`).
- Ruff and format. Count CR bytes with Python. No full suite: the architect runs it.
