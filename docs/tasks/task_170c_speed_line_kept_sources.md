# T-170 Parts B2b and B2c — The speed line in the profile, and the project keeps what a re-run needs

**Milestone:** P2.M1 Kernel and kinematics. **Depends on:** T-170 B2a (computed runs and `speeds.get`), T-175
(the profile and bands), T-181 (stored products), T-200 (computed runs by history position).
**ADRs:** 0017 (shared kinematics), 0014 (the document), 0013 (stale results).

## Context

B2a computes runs and speeds in a killable child and serves them with `run.get` and `speeds.get`. Two things
are left from `task_170b_engine_adapter.md`:
- **B2b:** the profile shows the permissible-speed line, per tier, with a tier selector.
- **B2c:** contract 2 says an imported alignment that has not been edited is read from "the stored source
  file's text from the project". Today `ProjectState.engine_sources` keeps that text, and the COYPU vehicle
  rows and settings, in memory only. After a save and reopen, a re-run falls back to Builder's own LandXML.
  That text is exact for Builder, but it is not the bytes COYPU read, so equivalence with COYPU is lost.

## Deliverables

- **B2b, the client.** In `coypu_profile`:
  - a speed band, or a line in the profile with its own axis;
  - a tier selector;
  - the design's line speed (T-190) beside it;
  - stale marking when the revision moves past the speeds';
  - a "Compute speeds" action when there are none.

  Values come from `speeds.get` and are interpolated per frame, never computed.
- **B2c, the backend.** `engine_sources`, meaning the kept LandXML text with its index, the COYPU vehicle
  rows and the settings, become stored products of their source (T-181's content-addressed blobs). They are
  written with the import, read back on open, and dropped with their source. Documents saved before this task
  open unchanged and keep today's fallback, which the result reports as a warning.
- Tests, `ipc.md` if the protocol changes, and the manual's runs chapter, in `en` and `cs`.

## Contract

1. **The speed line.**
   - One polyline per tier, in m/s converted to km/h in the display. The tier selector shows one tier or all.
   - Hovering a point reads its station, speed and tier.
   - The line follows the shared station cursor.
   - With no speeds computed, the band says so and offers the action.
2. **Kept sources survive.** After an import of a `.coypu` archive or a LandXML file, then a save and a
   reopen, `kinematics.compute` on the unedited alignment reads the same bytes as before the save. Its runs
   and speeds are bit-identical to those computed before the save.
3. **Editing still switches to the writer.** Once the alignment is edited or replaced by a design, the writer's
   text is used, as today, and the kept text stays stored for undo. An undo back to the imported state uses the
   kept text again.
4. **The size cap.** Kept texts count against the project's blob budget, like other products. A text over the
   existing per-entry cap is not kept, and the fallback warning says why.

## Acceptance criteria

1. **The round trip.** Import Kralupy's `.coypu`, compute, save, close, reopen, compute again: the run arrays
   and the speed arrays are bit-identical, compared by SHA-256.
2. **Undo.** An edit, then an undo to the imported state: the kept text is read again (the adapter's input
   hash equals the first one).
3. **Old documents.** A document saved before this task opens and computes with the fallback warning.
4. **The client.**
   - The speed line draws the tiers of `speeds.get` at their stations, within the band's pixel rounding.
   - The selector filters them.
   - After an edit, the line is shown stale until the next compute.
   - The test goes through the live backend.
5. **Mutants:**
   - the kept text not written at save;
   - the kept text read even after an edit;
   - the stale mark dropped;
   - the selector ignored.

   Each one fails a named test.
6. The gates, hygiene, the LF check, and both full suites, run separately, pass. The capture `profile_vpi_drag`
   shows the band.

## Out of scope

- Automatic re-computation after each edit.
- Changing the engines, or which COYPU sources are pinned.
