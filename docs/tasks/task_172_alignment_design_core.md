# T-172 — `AlignmentDesign`: the PI/VPI evaluator, derivation from an import, and span-local edits (P2.M2 groundwork)

## Context

ADR 0015 (read it first; it is binding) defines alignment design by PI and VPI. This task builds the pure
backend core:
- the data types;
- the evaluator to the existing `Alignment`;
- feasibility;
- the derivation from an imported `Alignment`;
- the edit operations with their changed span and Δ.

There is no protocol, client or document storage: those are the next tasks of P2.M2.

## Preconditions

- Base: HEAD `2ad1069`. T-164 will move packages with a script. Put your code under
  `backend/src/coypu_builder/domain/design/` (new); the architect adds it to the restructure map.
- T-165 (Bloss and cubic parabola) is in flight elsewhere. Implement the solver against a **transition
  interface**, and plug in the clothoid and "none" now. The other two plug in when T-165 lands, as a small
  follow-up.

## Deliverables

- `backend/src/coypu_builder/domain/design/`:
  - `__init__.py`;
  - `alignment_design.py`: types, the evaluator, feasibility;
  - `pi_solver.py`: horizontal per-PI geometry;
  - `vertical_design.py`: VPIs and circular vertical curves;
  - `cant_design.py`: the curve cant to a `CantProfile`;
  - `derive.py`: from an `Alignment` to an `AlignmentDesign`, with the deviation report;
  - `edits.py`: `move_pi`, `set_radius`, `set_transition`, `insert_pi`, `delete_pi`, `move_vpi`,
    `set_vertical_radius`, `set_cant`, each returning the new design and an `EditSpan`.
- `backend/tests/test_alignment_design.py`, `test_pi_solver.py`, `test_design_derive.py` and
  `test_design_edits.py` (new).
- `tools/make_golden.py` and `shared/golden/alignment_design.json` (new, generated): the Kralupy derivation
  and two synthetic designs. No existing golden may change.

## Contract

- **`TransitionSpec(kind, length)`**, with kind one of `none`, `clothoid`, `cubic_parabola`, `bloss`.
- **`PI(e, n, radius | None, entry: TransitionSpec, exit: TransitionSpec, locks: frozenset[str])`**.
- **`VPI(station, height, radius | None, kind = "circular")`**: the kind is a label for exchange (fix round 1).
- **`CurveCant(pi_index, cant_mm, ramp_in, ramp_out)`**, where a ramp is
  `(length | None = follows the transition, shape | None = matches the transition)`.
- **`ChainageBreak(station, back, ahead)`**.
- **`AlignmentDesign(id, name, mode, station_start, pis, vpis, cant, chainage_breaks, pivot, gauge_mm,
  base_mm)`**: frozen and hashable.
- **`evaluate(design) -> Alignment`**, or it raises `Infeasible(items)`.
  - Each item names the PI or VPI index and a sentence, such as "the curves at PI 4 and PI 5 overlap by
    23.4 m".
  - `evaluate` is deterministic: the same input gives a bit-identical output.
- **`EditSpan(alignment_id, before: (s0, s1), after: (s0, s1'), delta)`**, as in ADR 0015 §6.
- **Edits** (fix round 1) take `base: Evaluation | None = None` and return
  `EditResult(design, span, evaluation)`, so a preview from the committed head costs one span evaluation.
- **`derive(alignment, *, pos_tol=1e-3, sta_tol=1e-3, sta_rel=1e-7, h_tol=1e-4, id=None) -> Derivation(design | None,
  max_deviation, unrepresented: list[str], element_report, station_drift)`**. The station check allows
  `sta_tol + sta_rel · (s − station_start)` (fix round 1, ADR 0015 §7).

## Invariants

- `domain/` stays pure: numpy and scipy, no I/O, no protocol.
- The evaluator's output is today's `Alignment`. `lrs`, `frames`, `sampling` and the existing goldens are
  untouched and bit-identical.
- Mode-neutral. No rail-only assumption in the evaluator: for roads, a `cant_mm` is read as crossfall per the
  mode, and that mapping stays a stub until the road rule pack exists.

## Acceptance criteria

1. **Construction.** For symmetric and asymmetric clothoids, left and right, small and large deflections:
   - the evaluated tangents pass through their PIs (1e-9 m);
   - positions are continuous at TS, SC, CS and ST (1e-9 m);
   - headings are continuous (1e-12 rad);
   - curvature equals 0, then 1/R, then 0 at the right points;
   - the arc length equals R(Δ − τ1 − τ2).
2. **Feasibility.**
   - Overlapping curves, a negative arc length, a radius under the transition's need, and two PIs at one
     point are each reported with the right index and a sentence.
   - A feasible design never raises.
3. **Vertical.** Grade lines through the VPIs, vertical curves (the kernel's parabola of length R·|Δg|, ADR 0015 §3) tangent at both ends (1e-9), heights at the
   VPI stations as designed outside the curves.
4. **Cant.** The ramps follow the transitions by default, and explicit ramps are honoured. `lrs.frames` on the
   evaluated `Alignment` gives roll consistent with CLAUDE.md's rule.
5. **Derivation.**
   - The Kralupy LandXML (`tests/fixtures/kralupy/…092.xml`) derives a design whose re-evaluation is within
     1 mm in position and station, and 0.1 mm in height, of the import.
   - Report the max deviations. If they exceed the tolerance, report which elements and why; don't loosen the
     tolerance.
   - A golden pins the derived PIs.
6. **Edits.** Each edit gives a correct `EditSpan`:
   - geometry outside [s0, s1] is unchanged (the positions of downstream frames equal at shifted stations,
     to 1e-9 m);
   - Δ equals the length change exactly.
7. **Performance:**
   - evaluating a 30 km design with 60 PIs takes under 50 ms;
   - re-evaluating after one `move_pi` takes under 16 ms for the changed span. That needs a span-local path:
     report the timing on this machine.
8. **Mutants**, each failing a test:
   - the sign of the shift term p;
   - T1 and T2 swapped in an asymmetric curve;
   - Δ off by the arc;
   - the derivation skipping a tangent.

## Out of scope

- Protocol methods, previews, document tables, client tools (later P2.M2 tasks).
- Chainage display.
- Derived tracks (P2.M3).
- Bloss and cubic parabola plug-ins: an interface stub only, until T-165 lands.

## Verification

- The new modules plus `test_lrs_golden.py`.
- `make_golden.py` with `git status shared/`: one new file.
- Ruff and format.
- No full suite.
- LF byte checks.

## Report back

- Deviations first.
- The formulas used, with their references by public title.
- The accuracy and timing tables.
- The Kralupy derivation's deviations.
- The mutant table.
- The files, with the diff stat.
