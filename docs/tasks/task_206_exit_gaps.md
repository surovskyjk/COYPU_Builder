# T-206 — The exit rehearsal's gaps: the span of a variant change, junction modes, and a crossing on a continued branch

**Milestone:** the Phase 2 and Phase 3 exits (T-204's open gaps).
**Depends on:** T-204 (the rehearsal and its xfails) and T-184 Part A (keyed refusals).
**ADRs:** 0013 (commands), 0015 (spans), 0019 (keyed messages), 0020 (junctions).

## Context

T-204 ran both exits end to end and left two strict xfails and one finding:

- **P2-5.** `variant.compare` names the changed design but not where it changed. `CompareObjectDTO` has no span.
- **P3-6.** A tram branch that continues from a turnout's leg (`continues`, T-187) cannot take a
  `tram_street_crossing` where it crosses the far track.
  - The leg ends 1.96 m off the near track, at 11.31°, and the far track is 3.0 m out.
  - A 25 m curve, the example tram pack's smallest radius, meets the far track at about 20°.
  - The crossing needs 30° to 90°, and a 5 m run of the branch either side of its station. The continuing design
    starts only about 2 m before the crossing point.
- **The finding.** `junction.place` accepts a design of another mode as one of a junction's tracks. A trolleybus
  street was taken as the second track of a tram diamond with status `ok`. `junction_core.solve_placement` never
  compares a design's mode with the family's.

## Deliverables

### A. The span of a variant change

- `CompareObjectDTO` gains `span: SpanDTO | None`, filled for an alignment design that is `changed` between the
  two variants.
  - Its stations are the range where the two designs differ: the start and end in `a`, and the start and end in `b`.
  - Compute it with the span rule of an edit (ADR 0015 §6), applied to the two designs' element lists.
  - It is `None` for an added, removed or unchanged object, and for any object that is not an alignment design.
- Regenerate the protocol docs.
- The Compare dialog shows the span as "km … – km …" in the changed row. Its Go to frames the span, not the whole
  design.
- Remove P2-5's xfail.

### B. A junction takes only designs of its family's mode

- `junction.place` refuses a design whose mode is not the family's, before it solves anything.
  - The refusal is keyed: `junction.mode_mismatch`, with the arguments `design`, `design_mode`, `family` and
    `family_mode`. It lives in the server's message table (T-184 Part A).
- A re-solve, and the opening of a saved project, never fail on such a junction. They flag it (`flagged`), with the
  same key as the reason.
- The finding's probe becomes a test.

### C. A diamond on a continued branch

- **The decision, amending ADR 0020.** A junction may take, as a track, a design that continues from a generated
  leg (`continues`).
  - The solver measures the junction's extent along the leg and the continuation as one path. The two are
    G1-continuous at the leg's end (T-187), so a junction that starts on the leg and ends on the continuation is one
    junction, not two.
  - The mesh exclusion and the junction's rails cover both designs over that extent.
- A new synthetic family, `tram_branch_crossing`, takes 15° to 90°. A branch that leaves a tram turnout crosses
  the other track at a shallow angle.
  - Add it beside `tram_street_crossing` rather than edit that family. A family's id is the SHA-256 of its file
    (`junctions/family.py`), so an edit would change the id that saved projects and tests refer to.
  - It is example data with round values, not taken from a standard.
- Rebuild P3-6's crossing with this family, and remove its xfail.
- Report the rule above as sentences for ADR 0020. The architect amends the ADR.

## Acceptance criteria

1. **The xfails are gone.** P2-5's span and P3-6's crossing pass in `tests/e2e`: P3-6 in the default selection,
   P2-5 under `-m slow`.
2. **The span.** Unit tests:
   - one PI moved in one variant gives the edited span;
   - an added design gives `None`;
   - two variants equal in geometry but not in name give `None`;
   - a mutant that reports the whole design fails a test.
3. **Modes.**
   - A trolleybus design as the second track of a tram diamond is refused with `junction.mode_mismatch`.
   - A saved project holding such a junction opens with it flagged.
   - A mutant that drops the check fails a test.
4. **The continued branch.**
   - A diamond whose extent runs from a continuing design back onto its leg is placed, and its exclusion covers
     both designs.
   - On a design that does not continue from a leg, the same placement is still refused.
   - A mutant that measures the continuation alone fails a test.
   - `tram_street_crossing` is unchanged, byte for byte.
5. **Suites.** The full backend suite, then the full client suite.

## Out of scope

- The commit tails that T-204 measured (F115).
- Any junction family other than `tram_branch_crossing`, or a real tram catalogue.

## Decisions made during the work (2026-12-14)

- **The span.** `variant_span` applies the span rule of an edit to two designs with no shared history: the
  units, cant windows and VPIs that differ, and the profile they touch. The Compare dialog's Go to centres the
  camera on the span's middle in the second variant. It does not zoom to fit the span (F119).
- **The joined track.** Only the second track is joined, and only for a design that continues from a leg's end.
  The rule is in ADR 0020 §5.
- **The crossing search.** When its window holds no sign change, the search for a gauge crossing doubles the
  window, up to four times. A curved branch meets the gauge face further along than a straight one. Only
  placements that were refused before can change.
- **P3-6.** `tram_branch_crossing` is placed at 520.31 m on the far track, where the branch crosses at
  17.16° (1:3.24). Its extent is 514.34–524.34 m on the far track, 14.62–14.97 m on the leg and 0.00–9.65 m on
  the branch. `tram_street_crossing` refuses the same place, at 17.16° against its 30°.
- **The tests.** `test_every_builtin_family_places_on_kralupy` places the tram families on a tram twin of the
  Kralupy design, since a tram junction no longer takes a heavy-rail track.
