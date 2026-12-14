# T-205 — Commit margin: a cheaper design edit, corridor chunks that survive an edit, a faster corridor build

**Milestone:** P2.M2 and P2.M3 targets, held with margin for Phase 4. **Depends on:** batch 7 (T-196, T-200,
T-180 landed). **Beside:** T-204, whose recorded timings this task re-measures at its end.
**ADRs:** 0013 §6–8 (previews, commits, jobs), 0007 (span-local deltas), 0015 (span mapping), 0018
(corridors), 0003 (off-loop work and the bake gate).

## Context

The 300 ms commit target (ADR 0013 §7) holds, but with little margin.

| What | Now | Where the time goes |
|---|---|---|
| A PI commit on a derived track (T-196's test) | median 257–276 ms alone, about 300 ms under load | `derive_parallel_full` about 86 ms, the live checks, the derived span's mesh |
| A PI drag that changes the length | 51 of the Kralupy corridor's 73 chunks marked changed | chunks are cut at fixed stations from the first section, so every chunk after the span changes when its length changes |
| A full corridor build on Kralupy | 17–22 s | sections every metre over about 20 km, the same spacing on straights as in transitions |
| The junction meshes on load | fetched one after another | — |
| A 400-mast array commit (T-193's test) | 328–345 ms of its 500 ms limit | 100–180 ms of it are the live gauge and clash checks building the new objects (T-203) |

Phase 4 adds quantities, sheets and IFC on top of these paths. They need the margin.

## Deliverables

### A. A cheaper derived-track commit

- Derive the parallel track span-locally. Re-derive only the span the edit changed, plus the margin that
  the offset rules need, then splice it into the stored derived track. Its stations after the span move by
  the span's `Δ`, as ADR 0015 maps them.
- `derive_parallel_full` stays as the reference. A test compares the span-local result with the full one on
  the fixtures and on random edits. They agree within 1e-9 m in position and 1e-12 in station.
- Any other step of the commit path that the profile shows over 10 ms on T-196's test is either made cheaper
  or named in the report with its reason.

### B. Corridor chunks that survive an edit

- A chunk's bounds follow the alignment through an edit, like any station: they are mapped through the
  span with ADR 0015's rule.
  - A chunk that lies wholly before or after the span keeps its key and its mesh, and is not refetched.
    Its world geometry is unchanged; only its stations move.
  - A chunk that the span touches is rebuilt.
  - After the rebuild, a chunk longer than 2 × `chunk_length_m` is split, and one shorter than
    0.5 × `chunk_length_m` is merged with its neighbour. The rule is deterministic, so the same document
    gives the same chunks after a save and reopen.
- `changed_chunks` and the client's refetch keep their contract. Only fewer chunks are named.

### C. A faster corridor build

- **Adaptive section spacing.** Sections are spaced by what changes along the track:
  - at most 1 m where the curvature, the cant, the section or a structure boundary changes, and in
    transitions;
  - up to 5 m on straights and in circular arcs where nothing changes, and where the ground's slope across
    the track is uniform. The ground is sampled to decide this.
  - Every section boundary, structure end, region boundary and key point still gets a section at its exact
    station.
- **The error bound.** Against the 1 m build, on Kralupy and on the synthetic fixtures:
  - the cut and fill volumes per 100 m bin differ by at most 0.5 %;
  - the daylight lines differ by at most 0.05 m in plan.
- The spacing rule lives in `coypu_design` with its constants named. The 1 m build stays available as
  `corridor.build {uniform: true}` for the comparison tests.

### D. Live checks on a large generator commit

- The check objects of a generator's outputs are built once per definition and pose batch, and reused by the
  live gauge and clash checks and by the scene. Profile the 400-mast commit and remove repeated work.

### E. Junction meshes in parallel

- The client fetches junction meshes up to 4 at a time, the same limit as corridor chunks (T-180). They are
  built within the shared per-frame build budget (T-196).

## Acceptance criteria

1. **A.** T-196's derived-track commit test: median ≤ 200 ms, and at least 90 % ≤ 300 ms (the timing
   rule). Run it 10 times alone and once inside the full client suite.
2. **A.** The span-local derivation equals the full one, as above, on 200 random edits with a fixed seed,
   including edits at the track's ends and edits that remove or add a PI.
3. **B.** A PI drag on Kralupy that changes the length rebuilds at most the chunks the span touches plus one
   on each side. The test counts them.
4. **B.** After 50 random edits with a fixed seed, every chunk is between 0.5 × and 2 × `chunk_length_m`,
   except the last. A save and reopen gives the same chunk keys.
5. **C.** The full corridor build on Kralupy takes ≤ 8 s on the dev laptop (median of 3), within the error
   bound above.
6. **D.** T-193's 400-mast array commit: median ≤ 250 ms (now 328–345 ms), at least 90 % ≤ 375 ms.
7. **E.** On a project with at least six junctions, built by the test as T-204 P3-1 builds its station,
   every junction mesh shows at least 30 % sooner than with one-at-a-time fetching. The test measures both
   ways.
8. **Mutants**, each killed by a named test:
   - the span-local derivation ignores the margin;
   - a chunk after the span takes a new key;
   - the spacing skips a section boundary;
   - the check objects of a generator's outputs are built per instance again;
   - the client fetches junction meshes one at a time.
9. Goldens unchanged. The golden corridor tests that need 1 m spacing ask for `uniform: true`.
10. Both full suites pass: the backend's, and then the client's (never at the same time).

## Decisions made during the work (2026-12-14)

- **Criterion 2's tolerance.** Profile stations agree within 1e-9, not 1e-12: they come from a Newton
  projection. Positions agree within 1e-9 m.
- **Criterion 1 is open.** The backend's part fell from 67 to 23–30 ms, but the client's median is
  239 ms (100 of 100 within 300 ms). The rest is client round trips: roadmap finding F107.
- **Criterion 4.** Chunk keys are not saved. A reopened project builds fresh keys, and two equal
  documents give equal keys; the test checks that instead.
- **The error bound** is 0.5 % of the bin, or of 1 % of the largest bin when the bin is smaller than that,
  so a near-empty bin cannot fail it.
- **Spacing.** The fine spacing is the smaller of the requested spacing and 1 m; the coarse one is 5 m.
  The server builds adaptively by default; the library's `sweep()` stays uniform by default.
- Criterion 5 times the whole `corridor.build` (3.1 s adaptive, 5.6 s uniform, under the machine
  lock), not only the sweep.
- Integration 9 found that the client fetched the whole corridor after every edit (F108). The fix
  landed in this task's commit.

## Out of scope

- Track-mesh bakes in a process pool. The GIL limits bake threads to one (ADR 0003); processes are a later
  task, if the timings show the need.
- New targets. This task buys margin under the existing ones.
