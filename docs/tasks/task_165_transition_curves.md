# T-165 — Cubic parabola and Bloss transitions, and Bloss cant ramps (P2.M1)

## Context

The user chose three transition types for alignment design (Phase 2 definition D23):
- a clothoid with a linear ramp, which exists today;
- a cubic parabola with a linear ramp;
- a Bloss curve with a Bloss ramp.

Every later authoring task evaluates alignments through the kernel, so the new elements must be exact, tested
against independent references and pinned by goldens, like the clothoid.

## Preconditions

- Base: HEAD `2ad1069`. T-164 will later move `domain/geometry` into the `kernel` package with a script. Keep
  your work inside the existing files and folders listed below, so the move carries it.

## Deliverables

- `backend/src/coypu_builder/domain/geometry/bloss.py` and `cubic_parabola.py` (new).
- `domain/geometry/horizontal.py`, only if the new elements need a hook there.
- `domain/geometry/cant.py`: ramp shapes.
- `io/landxml/reader.py`: `spiType="bloss"` and `"cubicParabola"`.
- `backend/tests/test_transitions.py` (new) and `backend/tests/test_cant_ramps.py` (new).
- `tools/make_golden.py` and `shared/golden/transitions.json` (new, generated). No existing golden may
  change.
- `docs/data-contracts/geometry.md`, or the existing doc that describes the elements: the definitions and
  conventions.

## Contract

1. **`BlossCurve`**
   - Fields: `start_x`, `start_y`, `heading_start`, `length`, `curvature_start`, `curvature_end`, the same as
     `Clothoid`. `kind = "bloss"`.
   - Curvature, with t = u / L: κ(u) = κ0 + (κ1 − κ0)·(3t² − 2t³).
   - Heading: θ(u) = θ0 + κ0·u + (κ1 − κ0)·L·(t³ − t⁴/2).
   - Position: the integral of (cos θ, sin θ), evaluated to within 1e-9 m for L ≤ 1 000 m and |κ| ≤ 1/50 m,
     for example by composite Gauss–Legendre on fixed sub-intervals.
   - It must satisfy the `HorizontalSegment` protocol, and fall back to a `Line` or `CircularArc` when
     κ0 = κ1, as `Clothoid` does.
   - It covers entry, exit and compound transitions.
2. **`CubicParabola`**
   - The railway form, in the local frame of its start tangent: y = x³ / (6·R·X), where X is the transition's
     length projected on the start tangent and R the radius it meets. It runs between a straight and an arc,
     so one end's curvature is 0. An exit is the mirrored entry.
   - `length` is the arc length, since stations are arc length everywhere in the domain (CLAUDE.md). The
     element also exposes `projected_length` X. Arc length ↔ x is computed to 1e-12 m, for example by Newton
     on the closed-form integrand.
   - Its curvature at the arc end is (1/R)·(1 + (X/(2R))²)^(−3/2), not 1/R. Keep that exact value, and let the
     existing discontinuity report (`SegmentDiscontinuity`) show the small step to the arc. Document it.
   - `kind = "cubic_parabola"`.
3. **Cant ramps.**
   - `CantProfile` gains an optional per-interval ramp shape, `linear` (the default) or `bloss`. A Bloss ramp
     follows c(t) = c0 + (c1 − c0)·(3t² − 2t³) over its interval.
   - With no shape given, the profile is exactly today's: bit-identical results.
4. **LandXML.**
   - The reader maps `spiType="bloss"` to `BlossCurve` and `spiType="cubicParabola"` to `CubicParabola`.
   - It reads `length` as the arc length, and `radiusStart` and `radiusEnd` as today. State in the doc which
     convention you assumed for the cubic parabola's `length`, and how a file using the projected length
     would differ.
   - Any other `spiType` keeps today's behaviour.
5. **Goldens.** `transitions.json` holds, for each new element (entry, exit and compound Bloss; entry and exit
   cubic parabola, left and right):
   - points, headings and curvatures at fixed parameters;
   - the end point and end heading;
   - for the cubic parabola, X ↔ length.

   Generate it with `make_golden.py`.

## Invariants

- `domain/` stays pure: numpy and scipy only.
- **Existing behaviour is unchanged:**
  - every existing golden and `test_lrs_golden.py` stays bit-identical;
  - a profile without ramp shapes is unchanged.
- Stations are absolute metres. No rail-only assumption: the elements are mode-neutral.

## Acceptance criteria

1. **Independent references:**
   - Bloss positions agree with an independent adaptive quadrature (`scipy.integrate.quad` at tight
     tolerance) to 1e-9 m, over a grid of lengths, radii and compounds.
   - Cubic parabola points agree with the closed form y = x³/(6RX) to 1e-12 m, and its arc length with
     `quad`.
2. **Continuity:**
   - the Bloss curvature and its derivative are continuous with a line and an arc at both ends;
   - the heading at the end equals the closed form to 1e-12 rad;
   - a cubic parabola's start is tangent to its straight.
3. **Alignments:** a horizontal alignment straight → Bloss → arc → Bloss → straight, and one with cubic
   parabolas, both evaluate through `lrs.frames` with continuous positions (1e-9 m) at every joint.
4. **LandXML:** a synthetic LandXML file with both spiral types imports, and its stations match the element
   lengths. Write the fixture in code, or as a small synthetic file under `tests/fixtures` (check it with
   `git check-ignore`).
5. **Cant:** a Bloss cant ramp has zero slope at both ends and passes through the midpoint (c0 + c1)/2.
6. **Mutants** on scratch copies, each failing a test:
   - the t⁴ term's sign;
   - X used as the arc length;
   - the ramp shape ignored;
   - `spiType` "bloss" read as a clothoid.

## Out of scope

- The LandXML writer (a later task).
- Alignment design by PIs (P2.M2).
- COYPU's reading of the new types.
- The client: the elements reach it through the existing frame tables.

## Verification

- `uv run --no-sync pytest -q tests/test_transitions.py tests/test_cant_ramps.py tests/test_lrs_golden.py`,
  and the LandXML reader's tests.
- `uv run --no-sync python ../tools/make_golden.py`, then `git status shared/`: only the new file appears.
- Ruff and format.
- Not the full suite: the architect runs it.
- LF byte checks.

## Report back

- Deviations first.
- The conventions you chose, with their sources: name each standard or reference by its public title, and
  never copy proprietary text.
- The accuracy table, the mutant table, and the files changed with the diff stat.
