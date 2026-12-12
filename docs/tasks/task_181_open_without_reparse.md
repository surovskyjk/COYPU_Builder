# T-181 — Open without re-parse: stored parse products and the reading fingerprint (F90)

**Milestone:** P2.M0 (the editing core). **Depends on:** T-163 A (tokens, the parse cache, the `_classes`
memo), T-166 B2 (content-addressed blobs in the working copy, imports as commands).
**ADRs:** 0014 (schema 2, blobs), 0013 §8 (jobs).

## Context

Opening a project today re-reads every snapshot source. `_reopen_source` in `coypu_server/handlers.py` calls
the import runner with the previous dataset, and builds terrain and context from the parse's payloads:
- `TerrainPoints`, `TerrainGrid` and `TerrainTin`;
- the context features, keyed by GUID.

Those payloads are not stored in the file. So a 50 MB Overpass snapshot takes about 42 s to open (F90).

T-163 planned a reading fingerprint to skip the parse. Its worker found that skipping the parse without the
payloads would reopen sources empty, so the fingerprint moved here, together with the payloads it needs.

## Deliverables

- `backend/packages/io-gis/…`:
  - `sources/payload_codec.py` (new): encode and decode every payload type;
  - `sources/runner.py`: store the products after a parse, and load them on open;
  - `READING_VERSION` on each reader.

  Put the codec where `tools/check_deps.py` allows. It needs the payload types and the document's blob API.
- `backend/packages/server/…`: `_reopen_source` uses the stored products when the fingerprint matches.
- `docs/data-contracts/project-file.md`: the `reading` record and the product blobs.
- Tests:
  - `backend/tests/test_payload_codec.py`;
  - `test_open_without_reparse.py` (extend T-163's file).

## Contract

1. **The fingerprint.**
   - After a successful parse, the source's `source_dataset.data` JSON gains an optional key, `reading`:
     ```
     {"reader": ..., "reading_version": ..., "files": [sha256, ...], "options": ...,
      "codec": 1, "products": [{"key": ..., "blob": sha256, "type": ...}, ...]}
     ```
   - `options` is the canonical JSON of the import options that affect the parse.
   - A file without the key, or with an unknown `codec`, re-reads as today.
   - No schema version change.
2. **The products.**
   - Each payload is encoded by `payload_codec` and stored as a blob by content hash, through T-166 B2's blob
     store. A blob referenced by `reading` is kept like any referenced blob.
   - **The codec never uses `pickle`, `marshal` or `eval`.** A project file is untrusted input.
     - Arrays are written with `numpy.save(..., allow_pickle=False)`, or as raw little-endian bytes with dtype
       and shape in a msgspec header.
     - Decoding checks each dtype against a fixed allowed set, checks shapes against the header, and checks
       sizes against the blob length.
     - A product that fails these checks makes that source re-read, with a sentence in the change report. It
       never crashes the open.
   - Products may be compressed with `zlib`. Report the size and time trade-off on the 50 MB snapshot, and
     choose the level by it.
   - A source whose products would exceed 4 × its files' size, or 2 GiB, stores none. It re-reads on open as
     today, and its report says why.
3. **On open.**
   - A source whose `reading` matches all of these loads its payloads from the blobs, with no parse:
     - the current reader;
     - its `READING_VERSION`;
     - the stored files' hashes;
     - the options;
     - the codec.
   - The terrain and context stacks are then built exactly as after a parse.
   - A mismatch re-reads as today, and the change report names the reason: reader changed, reading version
     changed, files changed, or options changed.
   - The open stays cancellable through the token, between sources and between products.
4. **Re-import and undo.** A re-import writes new products and a new `reading`. The old ones stay as long as a
   history entry refers to them, by T-166 B2's blob rule, so undoing a re-import restores the old products
   byte-identical.

## Invariants

- The payloads after a load equal the payloads after a parse. This covers arrays bit for bit, the GUIDs, and
  the context features field by field.
- The resulting terrain, meshes and context are identical whichever way the project was opened.
- Goldens do not move.

## Acceptance criteria

1. **Round trip.** Every payload type round-trips through the codec exactly, including empty arrays, the
   largest dtype and a 2-D grid with NaN holes.
2. **Equality of opens.** For each snapshot source kind in the fixtures, opening with the products and
   opening with a forced re-read give equal payloads, equal terrain samples and equal context features.
3. **Speed.** The 50 MB Overpass snapshot project, built by the test from a synthetic body, opens in under
   5 s, against about 42 s before. Report both numbers, the stored size, and the save time.
4. **Mismatches.** These each re-read, and the report says why:
   - a bumped `READING_VERSION`;
   - changed options;
   - an edited stored file;
   - a removed `reading` key;
   - a corrupted product blob (truncated; a wrong dtype in the header).
5. **Hostile products.** A product claiming a huge shape, a disallowed dtype, or an object dtype is refused
   by size and dtype before any allocation, and that source re-reads.
6. **Undo.** A re-import followed by undo restores the previous `reading` and products, and the next open
   uses them.
7. **Mutants**, each failing a test:
   - the open ignores the fingerprint and always re-reads (the speed test fails);
   - the open skips the re-read on a mismatch;
   - the decoder accepts an object dtype;
   - a product is decoded with the wrong shape.

## Out of scope

- Recovery of a crashed session's working copy.
- Products for live provider sources that are not snapshots. They re-fetch by their own rules.

## Verification

- The full backend suite and the whole client suite, through T-160's runner.
- Ruff, format, `check_deps`, golden.
- LF byte checks, and no local paths in committed files.

## Report back

- Deviations first.
- Each criterion with its evidence.
- The timings and sizes.
- The mutant table.
- The files changed, with the diff stat.
