# T-244 — Partial derived tracks: a station extent on `design.add_parallel` (backend and client)

**Milestone:** P4.M4 Presentation and VR, as a precondition of scenario 1 (T-241). It can run in any batch.
**Depends on:** Phase 3 on master (T-178 derived tracks, T-186 and T-187 junctions).
**ADRs:** 0015 (alignment designs), 0020 (junctions), 0013 (commands).
**Estimate:** medium, M, 5–7 h.

## Context

D41's scenario 1 doubles a section of an existing line: a second track runs beside the existing one over a few
kilometres, and crossovers join the two at each end. T-178 derives a parallel track over the reference's whole
length only. Its `overrides` (station ranges with their own spacing) are still refused, and `design.detach`
followed by deleting PIs would leave a track that no longer follows its reference when the reference changes.

The smallest change that makes the doubling possible, and keeps it live, is an optional station **extent** on
the derived track: the track is the same parallel, cut to the reference stations `[from, to]`. Both ends must lie
on reference straights, so the cut track still has a PI polygon of its own. A crossover (T-186) placed inside the
extent joins the two tracks. This adds one optional field to `DesignAddParallelParams` and `DerivedDTO`, and one
command. Nothing existing changes when the extent is absent.

## Deliverables

- **`design`:** `coypu_design/alignment/parallel.py`: `DerivedTrack.extent`, and the end-cut rule of contract 2 in
  `derive_parallel_full`, `regenerate`, `derive_span_local` (a partial track re-derives fully, or maps its PI indices,
  since `derive_span_local` pairs PI k with PI k) and `respace`; `design_commands.regenerated`.
- **`protocol` and `server`:** `ParallelExtentDTO`; the optional `extent` field on `DesignAddParallelParams` and
  `DerivedDTO`; `DesignSetParallelExtentParams`/`Result` and the `design.set_parallel_extent` method in
  `design_commands.py`;
  the refusal keys of contract 3 with their English sentences (ADR 0019).
- **`document`:** the extent stored with the derived track's spacing rule, in the same row and the same JSON, so no
  schema change. `coypu_document/design_codec.py` accepts the `extent` key (its exact-key check refuses any other set than
  `{reference, side, rule}` today) and writes `extent` only when it is set, so files without it stay byte-identical.
- **Client:** `client/addons/coypu_alignment/parallel_track_dialog.gd`: an optional pair of fields, "From
  station" and "To station". Each can take the shared cursor's station with one button. Empty fields mean the
  whole length.
- **Tests:** `backend/tests/test_parallel_extent.py`; `client/tests/unit/test_parallel_tracks.gd`, extended.
- **Docs:** the protocol pages, through `gen_protocol_docs`. Derived tracks are documented in ADR 0015 §8 (below).
- **ADR 0015 §8:** the station extent of a derived track, as the amendment note in the ADR says (T-244).
- **Methods.** Add the feature's tuple to `FEATURE_METHODS` (T-208 D), its server modules (`design_commands.py`) to T-208 C's map, and every new error sentence to its package's `message_keys` table (ADR 0019; T-184 C's walk checks every module).

## Contract

1. **`ParallelExtentDTO {station_from: float, station_to: float}`**, in reference stations (absolute metres).
   - `DesignAddParallelParams.extent: ParallelExtentDTO | None = None`. `None` keeps today's behaviour exactly.
   - `DerivedDTO.extent: ParallelExtentDTO | None = None` is served by `design.get` and stored with the rule.
   - `design.set_parallel_extent {design_id, extent: ParallelExtentDTO | None}` is a command, one history entry,
     undoable. Its result has the shape of `DesignSetSpacingRuleResult` (the spans of the track and of every
     track derived from it).
2. **The cut.**
   - The partial track is the full derived track of T-178, cut by the normals of the reference at `station_from`
     and `station_to`.
   - Each end must lie on a reference straight, at least 1 m from the straight's tangent points, and outside the full
     derived track's vertical curves and cant ramps. Its derived end
     point is the reference point at that station, moved by s·d along the straight's left normal, where d is the
     spacing on straights there.
   - The partial PI polygon is: the start point, the derived PIs of every reference curve that lies wholly
     inside the extent, then the end point. Radii, transitions and cant are those of the full derived track for those
     curves. The partial profile is the full track's VPIs inside the extent, plus an end VPI at each cut with the full
     profile's height.
   - The partial track's LRS starts at `station_from`, the reference station of its first point, and is
     continuous. `reference_station` and its inverse work over the extent, and clip a station outside it to the
     extent, as `design.reference_station` clips today.
3. **Refusals**, each with the station and the nearest straight's range in the sentence:
   - `design.parallel.extent_order`: `station_from ≥ station_to`, or the extent is shorter than 50 m;
   - `design.parallel.extent_outside`: a station outside the reference's range;
   - `design.parallel.extent_not_on_straight`: an end in a transition, in an arc, within 1 m of a tangent
     point, or inside a vertical curve or a cant ramp of the full track.
   - A curve that the extent cuts through is impossible by construction: both ends lie on straights.
4. **Regeneration.** A change to the reference regenerates the partial track with the same extent, as it does a
   full one. If the change puts an end off a straight, the track is handled exactly as T-178 handles an
   infeasible derivation, with the key `design.parallel.extent_not_on_straight`.
5. **Junctions.** A crossover between the reference and a partial track solves only inside the extent. Outside
   it, T-186's existing `junction.outside_track` applies. No junction code changes.
6. `design.detach` on a partial track keeps its cut geometry as an independent design.

## Acceptance criteria

1. With `extent` absent, every existing parallel-track test and golden is unchanged, bit for bit.
2. On the Kralupy fixture's main design, a partial track over a 3 km extent that contains at least one curve with
   transitions:
   - its positions equal the full derived track's at the same reference stations within 1e-9 m, sampled every
     1 m over the extent;
   - its first station equals `station_from` to 1e-9, and its length equals the full track's chainage between
     the two cut points to 1e-9 m.
3. Each refusal of contract 3 is returned with its key: an end inside an arc, an end inside a transition, an end
   0.5 m from a tangent point, a reversed extent, a 40 m extent, and an end beyond the reference.
4. `design.set_parallel_extent` widens, narrows and removes the extent. Undo and redo restore each state, and save and
   reopen keep it (compared by `design.get`).
5. A crossover between the reference and the partial track, placed 100 m inside each end of the extent, solves
   with no flag. One placed so that its extent reaches 10 m beyond the partial track's end is refused with
   `junction.outside_track`.
6. Moving a reference PI outside the extent regenerates the partial track: its ends stay at their reference
   stations within 1e-9 m. Moving a PI so that a curve reaches an end gives the infeasible path of contract 4.
7. Client: the dialog sends `extent` when both fields are filled and omits it when both are empty, and refuses
   one filled field with a sentence. A GdUnit test covers the three cases.
8. Mutants, each killed by a named test:
   - the end point moved along the reference instead of the normal;
   - a curve outside the extent kept in the polygon;
   - the LRS starting at the reference's start instead of `station_from`;
   - the 1 m margin dropped.

## Out of scope

- Spacing overrides by station range (T-178's deferred `overrides`), and a varying spacing at the ends.
- A track whose ends curve away from the reference (a turnout's diverging leg continued by a design): T-187's
  `continues` already covers that, and scenario 1 does not need it.
- Automatic crossovers at the ends of an extent: the recipe places them.

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- From `backend/`: `uv sync --extra gis`, then the full backend suite (`uv run pytest`).
- `ruff check` and `ruff format --check` on `. ../tools`, `check_deps.py`, and `gen_protocol_docs.py --check`
  when the protocol changed.
- The client suite in an isolated run: `uv run python ../tools/run_client_tests.py -a tests`, and
  `check_strings.py` for new user-visible text.
- `tools/make_golden.py` only when the task adds a golden; any other golden change is a finding.

## Report back

Deviations from the contract first, each with its reason; files changed outside the deliverables;
each acceptance criterion with its evidence (a test name or a measured number); the mutant table.

## Outcome (2026-12-15)

Landed with batch P4-1 (3099442):
- A station extent on `design.add_parallel` and `design.set_parallel_extent`, in `DISPATCH`, with its refusals
  and undo. A whole track's record omits the extent.
- Junctions keep T-186's rule: a crossover reaching 10 m past a partial track's end is refused with
  `junction.outside_track`.
- ADR 0015 §8 records the extent.
