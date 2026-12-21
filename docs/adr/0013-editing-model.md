# ADR 0013 — Commands, the history journal, ghosts and background jobs

Status: accepted (2026-12-10). It follows the user's decisions D30 (unlimited undo, journalled in the file)
and D32 (ghost per frame, commit under 300 ms) of the Phase 2 definition, and it refines ADR 0007.

## Context

Phase 2 makes every part of a project editable: alignments, tracks, sections, junctions, objects, variants,
statuses and stages. The user decided:
- every document change is a command;
- undo is unlimited, survives save and reopen, and covers imports;
- a history list shows the commands (D30);
- MCP and a headless CLI author through the same commands (D36);
- while dragging, the backend computes a ghost at 30–60 Hz, and a committed edit of a span up to 2 km is on
  screen within 300 ms (D32).

ADR 0001 keeps all geometry in the backend. ADR 0007 has the client evaluate baked tables and patch span-local
deltas.

## Decision

1. **Every mutating IPC method is a command.**
   - A command has typed parameters (a msgspec struct), a label for the history list, and an executor.
   - The executor runs inside one document transaction and returns a **change set**: per table, the rows it
     inserted, updated (with their before-images) and deleted (with their before-images).
   - The executor changes the session's in-memory document. The recorder works out which rows the command
     touched: it serialises them through the codec before and after the command, and the difference is the
     change set. The recorder then writes the after-images to the working copy (ADR 0014).
   - Undo writes the before-images and decodes the affected rows back into memory. No command code runs on
     undo.
   - Blobs are referenced by content hash and are immutable. A change set never copies a blob, and a blob
     stays while any history entry references it.
   - Read-only methods are not commands.
   - The T-157 edits (`source.update`, `source.remove`, `alignment.update`), the imports and the re-imports
     become commands.
2. **The inverse is derived, not hand-written.**
   - Undo applies a change set's before-images. Redo re-applies its after-images.
   - A command never writes an inverse of its own. This makes undo correct by construction for every command,
     including imports, and tests prove it once: execute, undo and redo leave the document byte-identical
     table by table.
3. **The history journal** is the `history` table (ADR 0014).
   - It is a linear list of entries. Each entry holds a sequence number, the command name, its parameters, its
     label, its time, its variant and its change set.
   - Undo moves a cursor back; a new command after an undo drops the entries beyond the cursor.
   - Compound edits, such as one drag that becomes one commit, or an import of several files, are one entry.
   - The journal is saved with the file and survives reopen.
   - Only an explicit user action compacts it.
4. **Derived data is never journalled.**
   - Frame tables, meshes, terrain tiles, runs, check results and quantities are recomputed from the document.
   - They are cached by the content hash of their inputs, so an undo that restores the inputs finds them again.
   - **Computed runs (amended 2026-12-13, T-200; 2026-12-21, T-255).** A recompute replaces the earlier
     computed run of the same alignment, trainset, direction, tier and stopping pattern at the same history
     position. Imported runs are never replaced. An undo or a redo serves the runs computed at the position it
     reaches. A computed run is stale while the document is at another history position than its compute
     read, until a new compute finishes.
5. **The document revision** is an integer in `project`. Every commit, undo and redo increments it. Every
   derived result and every notification carries the revision it was computed from.
6. **Ghosts are previews, not commands.**
   - A tool's `<tool>.preview` method evaluates the edit span-locally on a scratch copy of the affected
     entities. It returns the ghost geometry (polylines or small meshes, in local float32 as usual) and its
     readouts, such as length, angle, R, A, gradient and the permitted speed (I2). It writes nothing.
   - **Coalescing.** The client keeps at most one preview in flight per tool, and when it returns sends only
     the newest pointer state. The backend drops a superseded preview that has not started.
   - **Sequence numbers (amended 2026-12-13, T-173, T-188).** Each preview carries a sequence number,
     `max(previous + 1, Time.get_ticks_usec())`. So the number rises within one tool and also across tools, a
     tool reopened, or a scene reloaded. The backend keeps the newest number per design and answers an older
     preview with `superseded` without evaluating it. A view that fetches by cursor, such as the cross-section
     view, numbers its requests the same way and ignores a reply older than the newest it has shown.
   - **Budget:** 16 ms of backend time per preview for a 2 km span; the capture harness measures it (I10).
7. **A commit returns span-local deltas (ADR 0007).**
   - The command's result names, per affected alignment, the station range whose frame tables changed. The
     client then fetches only that range.
   - It also names the mesh tiles to refetch and the entities added, changed or removed.
   - Target: 300 ms from the request to the patched view for a 2 km span. Undo and redo meet the same target.
   - **What follows a moved design, in one order (amended 2026-12-13, T-187, T-191, T-195, T-197).** A command
     that moves a design runs everything that depends on it in the same command, and so in one revision:
     1. The tracks derived from the design are rebuilt. `regenerate` takes the reference's previous
        evaluation when it has one and derives span-locally (ADR 0015 §8, amended 2026-12-14,
        T-205). Without it, it derives from the whole reference.
     2. The design is stored with its section regions moved through the changed span, and the derived tracks
        with theirs.
     3. The junctions on the moved spans are solved again. Their legs, and the designs that continue from
        those legs, are stored with their regions moved.
     4. The placed objects and the generators follow every span: the design's own, its followers', the legs'
        and the continuations'.
     5. The signals generators run again on the new network, for the modes whose junctions were solved again.
     6. The structures follow.
     7. `commands.run` commits, appends the changed spans and the structures' ranges to the corridor builds,
        and adds the live checks of ADR 0021.

     Steps 4–6 are `design_commands.follow_solved`. The design commands reach it through `follow_changes`,
     which runs step 3 first. The junction commands (`junction.place`, `junction.set`, `junction.delete`) solve
     their junction themselves and then call `follow_solved`. So their replies carry the same spans, corridor
     spans and live checks as `design.edit`. A command is refused (a derived track, a locked leg) before any of
     these steps runs.
   - **A group commits its spans once (amended 2026-12-13, T-200).** A group of commands, such as one drag or
     one import, collects the spans and corridor ranges of its parts and appends them when it closes. It goes
     through the same `commands._committed_spans` path as a single command.
   - **The client's commit ends when the edited track is drawn (amended 2026-12-13, T-196).** For a derived
     track, the 300 ms target ends when the derived span is patched. The tail chunks outside it are rebuilt
     in later frames. They share one per-frame build budget (`TrackCorridor.BUILD_FRAME_BUDGET_USEC`, 4 ms)
     with every other mesh build, so a long rebuild never drops a frame.
8. **Background jobs.**
   - Kinematics re-runs, full checks and quantities are jobs. A job is stamped with the revision it started
     from, can be cancelled, and is superseded by a newer revision.
   - Results that are older than the document are marked stale in the client until the next job finishes.
   - Jobs use the cancel-and-deadline machinery of T-163.
9. **One writer.**
   - The session that holds the project lock (ADR 0014) is the only one that can run commands.
   - MCP with `--allow-writes` (ADR 0010) sends commands through the same path, and they appear in the same
     history with their origin recorded.

## Alternatives rejected

- **Hand-written inverses per command.** Every new command adds a chance of an undo bug, and imports are hard
  to invert by hand.
- **Snapshots of the whole document per step.** Simple, but too large for unlimited history with embedded
  terrain and models.
- **Client-side ghosts.** They would violate ADR 0001: the client would compute geometry the backend owns,
  and the ghost and the commit could differ.
- **Event sourcing as the document's source of truth.** Replaying from the start on open is slow. The
  journal sits beside a current state instead.

## Consequences

- The repository layer must route every write through a change-set recorder. A direct write outside a
  command becomes a test failure.
- Undo and redo are as fast as a commit, because they are commits of before- or after-images.
- The history list, MCP authoring, the CLI and the client all use one path, so a CLI build can equal an app
  build (I11).
