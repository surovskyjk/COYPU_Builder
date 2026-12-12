# T-196 — Track mesh latency: deferred tails for derived tracks, pipelined loading, no head-of-line blocking

**Milestone:** P2.M3 (a budget fix that P3 depends on). **Depends on:** T-185 (chunk-local baking and the
deferred tail refresh), T-178 Part B (the derived tracks drawn beside a design), T-189 (the live checks).
**ADRs:** 0013 (the 300 ms commit budget, ghosts and patches), 0003 (IPC), 0007 (evaluation locality).

## Context

T-178 Part B measured two problems on Kralupy, an 18 km line cut into 73 chunks.

**1. A PI drag on a design with a derived track commits in 30–32 s.**
- The reference keeps its downstream chainage, so T-185 refreshes only its span.
- The derived track's span changes its length (`Δ ≠ 0`), so the client fetches every chunk from the edit to
  the end. That is 76 requests, each about 0.35 s, sent one after another.
- The derived track's geometry downstream of its span does not move in the world. Only its station numbers
  shift by `Δ`. The meshes already drawn there are still correct.

**2. Loading a track pages every chunk sequentially:** about 25 s for Kralupy.

There is a third problem. `design.reference_station`, a small read, waits behind the chunks still being sent:
the backend answers in order on one connection.

D32's budgets are a commit within 300 ms on a 2 km span, and a ghost at 30–60 Hz. Problem 1 breaks the first.

## Deliverables

- **Client:**
  - `coypu_alignment/parallel_tracks.gd`: the derived track's patch;
  - `coypu_viewport/scene/track/track_corridor.gd`: the deferred tail;
  - `coypu_core/core/backend.gd` or `session.gd`: pipelined chunk requests;
  - wherever T-185's tail refresh lives today.
- **Backend:**
  - `server/handlers.py`, `app.py` or the track-mesh path: chunk bakes run off the event loop, through the
    existing offload, so other requests are answered meanwhile;
  - the per-connection dispatch must not hold small reads behind a bake.
- **Tests:**
  - `client/tests/integration/test_derived_track_commit_latency.gd`;
  - `client/tests/unit/test_track_corridor.gd` additions;
  - `backend/tests/test_track_mesh_concurrency.py`.

## Contract

1. **A derived track's downstream refresh is deferred, the same way as T-185's tail refresh.**
   - After a reference edit, the derived track's span chunks are patched before the commit counts as done.
   - Chunks downstream of the derived track's span keep their meshes. They are re-keyed by `Δ` at once, so
     picks, the station cursor and labels read the new stations.
   - Those chunks are then re-fetched in the background, in T-185's pages, within T-185's per-frame budget.
   - A newer change supersedes the refresh, using the same generation counter.
   - The commit's measured latency (`last_commit_ms`) covers only what must finish before the view is
     correct.
2. **Chunk requests are pipelined.** Loading a track keeps up to 4 chunk requests in flight, the nearest to
   the camera first. A track change cancels the requests still queued.
3. **No head-of-line blocking.**
   - A chunk bake runs in a worker thread, through the server's existing offload.
   - Replies go out as they finish. Each reply carries its request id, so their order does not matter.
   - A small read (`design.reference_station`, `design.preview`) that is sent while chunks bake is answered
     within 50 ms.
   - Coalescing and the order guarantees of ADR 0003 are kept. If a guarantee forbids reordering, report it
     before changing anything.

4. **The live spacing check reuses what did not change** (T-189, ADR 0021).
   - Outside the reference's edited span, a reference edit moves neither track; only the stations shift, by
     `Δ`. So the live spacing check computes its samples inside the span, plus one sample beyond each end.
   - It reuses the last run's samples outside the span, re-keyed by `Δ`, and merges the runs.
   - The issues and their ids equal those of a full run over the whole pair.
   - T-189 measured 152 ms when the spacing is met and 749 ms when a run spans the whole track, against
     ADR 0021's 30 ms.

## Acceptance criteria

1. **Commit budget with a derived track.** On Kralupy's derived design with its parallel track (T-178), a
   scripted PI drag commits within 300 ms (median of five), measured as T-174 measures it.
   - The derived track's span is drawn correctly at commit time: its drawn table equals a full fetch over the
     span.
   - Within 10 s the whole track equals a full fetch, chunk by chunk.
2. **Downstream correctness before the refresh.** Between the commit and the end of the background refresh:
   - a pick on the derived track downstream returns the new station, `old + Δ`, to 1e-6;
   - the drawn geometry equals the old geometry, which equals the new geometry, to 1e-6 m.
3. **Load time.** A cold load of Kralupy's track takes at most 6 s, against about 25 s before. A warm load,
   with the server's cache filled, takes at most 2 s. Report both.
4. **No blocking.** With 8 chunk bakes in flight, `design.reference_station` answers within 50 ms
   (median of 20).
5. **Live spacing beside a derived track.** On Kralupy with its 4 m derived track and the example pack at
   4.2 m, which breaks the whole run, a 2 km span's live check takes at most 30 ms (median of 10). Its
   issues and ids equal a full run's.
6. **Frame budget.** During the background refresh and the pipelined load, the frame p95 stays at or below
   16.7 ms in the capture, as T-185 measured it.
7. **Mutants:**
   - the derived tail refreshed synchronously;
   - downstream chunks not re-keyed by `Δ`;
   - pipelining depth 1;
   - bakes run on the event loop;
   - a superseded refresh not cancelled;
   - the live spacing check recomputing the whole pair.

   Each must be killed by a named test.

## Out of scope

- Changing chunk boundaries to follow the reference's stations. That is a possible later refinement; report
  if it turns out to be needed.
- Junction and object meshes. They follow the same pattern in their own tasks.
