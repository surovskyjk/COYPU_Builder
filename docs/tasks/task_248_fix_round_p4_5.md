# T-248 — Fix round after P4-5: VPI kinds, failed sends, script errors, tabs, a stale plan (backend, client, tools)

**Milestone:** Phase 4, fix rounds. **Depends on:** batch P4-5 on master.
**ADRs:** 0015 (design and its anchors), 0003 (the event loop), 0028 §5 (review topics), 0026 (sheets and their
composition).
**Estimate:** small to medium, M, 4–6 h.

## Context

The reviews of batch P4-5 found five small defects, each with its cause known, and the landing of the F209 fix found a sixth:

1. **The VPI kind is lost.** A VPI stores its kind, `circular` or `parabolic` (`VPI_KINDS`). `derive_vpis` reads it
   from a profile, but `_finish` in `alignment_design.py` never passes it to `vertical_design.build_vertical`,
   which builds every vertical curve as `circular`. So the IFC export writes a parabolic curve as a circular arc
   (F193). The heights differ by less than 1e-6 m.
2. **A failed send waits out the timeout.** When the backend dies, the WebSocket peer can still read OPEN for a
   moment. A request sent then fails inside the peer, but `Backend.request` has already registered it, so it
   waits the whole `REQUEST_TIMEOUT_SEC` (30 s). `test_run_import.gd`'s
   `test_fetch_run_table_after_backend_killed_resolves_without_hanging` bounds the wait by that same 30 s, and it
   failed once at 30.005 s (F203).
3. **`tools/capture.ps1` does not read Godot's own output.** A scenario whose script fails to parse still exits 0,
   because the script error is only in `godot_stdout.log` (F199).
4. **Tabs in comments.** A BCF import keeps a tab in a comment, but `review.comment` refuses a tab, so an imported
   comment cannot be edited as it stands. T-230 already lets a comment keep its line breaks (F182); a tab is the
   same kind of harmless whitespace (F205).
5. **A plan may be served stale after a corridor build.** `content_key` (in `drawing_context.py`) covers a
   variant's rows, its names, and the terrain, context and imagery revisions, but not the corridor builds. The
   plan view draws the corridor's feature lines from the build, so a plan composed before `corridor.build` may be
   served from the cache after it (F195). This has not been shown by a test yet.
6. **A bare `StopIteration`.** The fixture comparison added for F209 fails with a bare `StopIteration` instead of
   a message when one text is the other plus lines at its end. The test still fails, but says nothing useful.

## Deliverables

- `backend/packages/design/src/coypu_design/alignment/vertical_design.py`,
  `backend/packages/design/src/coypu_design/alignment/alignment_design.py`, and their tests
  (`backend/tests/test_alignment_design.py`, `backend/tests/test_design_derive.py`) (contract 1).
- `client/addons/coypu_core/core/backend.gd`, the WebSocket client it uses, a unit test, and
  `client/tests/**/test_run_import.gd` (contract 2).
- `tools/capture.ps1` (contract 3).
- `backend/tests/test_ifc_alignment_import.py`'s `_step_mismatch` (contract 6).
- `backend/packages/server/src/coypu_server/review_commands.py`, `message_keys.py`,
  `docs/protocol/messages.md` (regenerated), `backend/tests/test_review_commands.py` (contract 4).
- `backend/packages/server/src/coypu_server/drawing_context.py` if contract 5's test fails, and the test in
  `backend/tests/` beside the composition tests (contract 5).

## Contract

1. **The VPI kind.**
   - `build_vertical` takes the VPIs' kinds, one per VPI, and builds each curve with its own kind.
   - `_finish` passes them.
   - A design derived from a profile and built again keeps every curve's kind.
   - Every existing caller and golden keeps its values: no golden changes. If one does, report it as a finding.
2. **A failed send fails at once.**
   - When the peer refuses or fails a send, the request is answered at once, as on a closed connection:
     `EventBus.backend_error`, and the caller's result is null.
   - Nothing waits for `REQUEST_TIMEOUT_SEC` because of a failed send.
   - The test's bound becomes 5 s, a fast failure rather than "under the timeout".
3. **The capture's script errors.**
   - After Godot exits, `capture.ps1` reads `godot_stdout.log` and `godot_stderr.log`.
   - Any line with `SCRIPT ERROR` fails the scenario: a non-zero exit code, and the first such line printed.
4. **Tabs in comments.**
   - A comment (`review.comment` and the edit of a comment) may hold a tab, as it may hold a line break.
   - Every other control character is still refused.
   - `review.bad_text`'s sentence says which characters are allowed.
5. **The plan after a corridor build.**
   - Add a test: compose a plan sheet, build the corridor, compose the sheet again. The second sheet must show
     the corridor's feature lines.
   - If it does not, the content key gains the corridor builds' revision for the variant, and the test then
     passes.
   - Either way, report what the test found.
6. **The fixture comparison's message.** `_step_mismatch` in `backend/tests/test_ifc_alignment_import.py` raises a
   bare `StopIteration` when one text is the other plus lines at its end. It names that case instead: "text
   differs: N lines against M".

## Acceptance criteria

1. **VPI kind.**
   - A design with one parabolic and one circular VPI builds a profile whose curves have those kinds.
   - Its IFC export writes `PARABOLICARC` and `CIRCULARARC` for them. (Corrected 2026-12-19: ADR 0024's mapping
     writes every vertical curve as `PARABOLICARC` and keeps a circular curve's kind in
     `COYPU_Design.VerticalCurveKind`. The worker followed the mapping.)
   - The Kralupy derive-and-build round trip keeps every kind.
   - `tests/test_lrs_golden.py` and every golden test pass unchanged.
2. **Failed send.**
   - A unit test makes the send fail, and the request answers within 1 s with `backend_error`.
   - `test_run_import.gd`'s case passes with its 5 s bound, ten runs in a row under the lock.
3. **Capture.**
   - A scenario copied to a fictional temporary folder with a deliberate parse error in a script it loads makes
     `capture.ps1` exit non-zero, naming the error.
   - The scenarios `review_topics` and `output_kralupy` still exit 0.
4. **Tabs.**
   - A comment with a tab is stored and read back with the tab.
   - A comment with `\x07` is refused with `review.bad_text`.
   - An imported BCF comment holding a tab can be edited and saved unchanged.
5. **Plan.** The new test passes, and the report says whether the key had to change.
6. **Fixture message.** A text with an extra last line gives the line counts, not `StopIteration`.
7. **Mutants**, each killed by a named test:
   - `build_vertical` ignoring the kinds;
   - the send's failure ignored;
   - the capture's scan removed;
   - tabs refused again.

## Out of scope

- The clearances of a section sheet of another variant (`sections.corridor_design` reads the active variant's):
  T-218 B.
- The Output and Measure panels' overlap, and terrain outside its extent that never settles: T-235 B.

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply. The backend suite, the gates, the client unit and
integration tests touched, and the two captures under the lock.

## Report back

Deviations first; the criterion numbers; what contract 5's test found; the mutant table.

## As built (2026-12-19)

The review accepted these readings of the contract:

- `build_vertical` takes the kinds as its last parameter, `kinds=None` keeping every caller. A parabolic curve has
  no radius, as the readers give it.
- A LandXML export of a design derived from Kralupy's profile now writes `ParaCurve` where it wrote `CircCurve`:
  the same geometry, the right kind.
- `Backend.request` also answers at once while the connection is reconnecting or has failed, the second route
  to F203.
- `capture.ps1` exits 5 when Godot's logs hold a `SCRIPT ERROR` and nothing else failed. A parse error already
  gave exit 4.
- Contract 5's test showed the stale plan. `content_key` gains `corridors`: the design id, the build's revision,
  its request and its terrain revision, for each design of the variant.
