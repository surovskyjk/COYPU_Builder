# ADR 0017 — Shared kinematics: COYPU's engines in one package, fed bit-identical inputs

Status: accepted (2026-12-10). It follows the Phase 2 definition's D13 and D55. Tasks T-170 Part A (the
package) and Part B (Builder's adapter) carry it out.

## Context

COYPU computes the permissible speeds, the cant design and the vehicle runs for an alignment. Builder
imports those runs today. D13 and D55 ask for one implementation shared by both tools, so that after an edit
Builder gives exactly COYPU's results. The user's condition is that **COYPU's results must not change**.

**Why bit-identical inputs are needed.** The two engines, `geometry_engine.py` and `vehicle_engine.py`,
are discontinuous functions of their inputs:
- speeds are rounded down to the iteration step, 5 km/h by default;
- cant is rounded down and cant deficiency up;
- node stations and curvatures are compared with `==`.

A difference in the last bit of an input can therefore move a speed by a whole step. Only bit-identical
inputs give identical outputs.

**COYPU's inputs.** COYPU builds the inputs with `readfile.ParseLandXML` from the text of a LandXML file:
- curvature from each element's `radius` attributes;
- the sign from an exact lowercase `rot="ccw"`;
- cant made signed by its element;
- the vertical from the `PVI` and `CircCurve` texts only.

**Builder's `Alignment` differs from that.** It computes an arc's curvature from its points, uses the
opposite sign convention, stores cant unsigned, includes `ParaCurve` stations, and keeps the exact spiral
shapes. Feeding the engines from `Alignment` would differ in the last bits, and sometimes by more.

## Options compared

| Option | Identity with COYPU | Cost | Risk |
|---|---|---|---|
| A. Port the engines into Builder's domain | none: two copies drift | high | the user's condition cannot be proven |
| B. Shared package; feed it from `Alignment` directly | float-level, so occasional 5 km/h steps | low | answers differ from COYPU on the same file |
| C. Shared package; feed it LandXML **text** through a port of COYPU's input stage | bit-identical, by construction and by test | medium | the port must track COYPU's input stage |
| D. Shared package, plus COYPU's input stage moved into the package too | bit-identical, one copy | medium now, plus a COYPU change | needs the COYPU-first change rule and COYPU's gate |

## Decision

1. **The engines live in `backend/packages/engines` (`coypu-engines`).**
   - They are COYPU v0.4.0's two files, byte-identical and pinned by SHA-256.
   - COYPU imports them from there, through shims (T-170 A).
   - They depend on no Builder package, and they are tier 0 and pure in ADR 0012's table.
2. **They change only by the rule in their README.**
   - A change is made in COYPU first and proven equal by COYPU's equivalence gate.
   - It is then carried here with the pins updated in the same change.
   - Behaviour, performance and style stay as COYPU has them, including the 20 s wall-clock budget per
     descent.
3. **Builder feeds them text (option C).**
   - **The adapter** lives in `coypu_io_coypu`, where km already lives. It reads LandXML text through a port
     of COYPU's engine-relevant input stage (`engine_inputs`), keeping COYPU's quirks.
   - **For an imported alignment that has not been edited,** the text is the source file stored in the
     project.
   - **For a design or an edited alignment,** the text is what Builder's LandXML writer (T-169) produces.
     The writer prints every float with `repr`, so the text carries Builder's numbers exactly, and a file
     exported to COYPU gives the same speeds there.
   - **Vehicles, stops and settings.** Vehicles and stops from COYPU keep their raw rows and km values.
     Settings are COYPU v0.4.0's defaults, or the settings carried by an imported archive.
   - **The project keeps these inputs (amended 2026-12-13, T-170 B2c).** The import that reads them records
     the source texts, the vehicle rows, the stop rows and the settings in the `engine_sources` row of the
     project file. So a compute after a save and a reopen reads the same bytes and gives bit-identical runs.
     An undo of the import drops them.
     - "Not edited" means the alignment's content key (`engine_sources.alignment_key`) still equals the
       key the import recorded. The key leaves the name out, so a rename is not an edit.
     - A text is kept up to the cap of one stored product, and the project's kept texts up to the cap of
       all its products (ADR 0014, T-181).
     - When an imported alignment's text is not kept, the compute reads Builder's writer instead. It warns
       with `kinematics.source_text_fallback`, which names the reason: a project saved before texts were
       kept, a file with several alignments, an archive's optimised geometry, a text over a cap, or a
       damaged record.
   - **Where the port departs from COYPU, on purpose.** The port refuses, with a sentence, where COYPU raises,
     and also where COYPU's result is undefined:
     - non-finite numbers;
     - horizontal stations that decrease;
     - a span over 1,000 km.

     For such input COYPU's arrays depend on the numpy version, because `searchsorted` runs over unsorted
     data, or it fails deep inside the engines. The port also does not sample the map geometry, so it does
     not refuse where COYPU's clothoid sampling fails on inconsistent coordinates.
4. **Identity is proven, not assumed.**
   - An equivalence gate runs COYPU's own input stage and engines beside the adapter on the same text, when a
     COYPU checkout is available. It requires bit-identical arrays for every tier that converged.
   - Without COYPU, the converged outputs on Kralupy are pinned by SHA-256 in an ordinary test, and the vehicle
     runs by summaries with a relative tolerance of 1e-9.
   - These pins catch a change to the engines or the port, but not a one-ulp change to the input: the
     engines' floors and ceilings absorb it, so the discrete outputs move only for changes of about 0.1 % to 1 %
     of a curvature sample.
5. **A tier that did not converge within the engines' budget** is returned with a warning naming it, and is
   never claimed equal.
6. **Option D is the planned successor.** When COYPU's input stage next changes, it moves into the package by
   the README's rule, and Builder's port is deleted. Until then, the port's comments name COYPU's line ranges,
   and the gate catches drift.
7. **The kinematics runs as a background job** (ADR 0013 §8). Results are stamped with the revision they read
   and marked stale when it moves.
   - The engines run in a child process of the backend, which a cancel kills. They cannot be interrupted
     from inside, and a long corridor with several vehicles takes minutes. The process start and the transfer
     of the arrays cost about a second, which is small beside the run.

## Consequences

- Builder's speeds equal COYPU's on the same file. A user can verify that by exporting and opening the file
  in COYPU.
- A run computed from a design goes through the writer, which costs one serialisation per compute,
  milliseconds for a 20 km alignment.
- Builder's own exact geometry (Bloss and cubic shapes) does not reach the engines: they use node
  curvatures only, as in COYPU. Curve resistance between nodes is interpolated linearly, as COYPU does.
- Vehicles from Builder's own catalogue compute, but are marked as not COYPU-comparable, because COYPU never
  saw them.
- The engines cannot be interrupted from inside, so a cancel kills their child process (§7).
- COYPU compares `rot` with exactly `"ccw"`, so a file that writes `CCW` makes it read a left curve as a right
  one. LandXML's schema allows only lower case, so such a file is invalid. The port keeps the quirk, and the
  gate holds a case for it.
