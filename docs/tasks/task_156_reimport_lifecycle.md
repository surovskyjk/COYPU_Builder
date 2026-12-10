# T-156 — Re-import and lifecycle: change reports, provider snapshots, offline open and object overrides

**Milestone:** P1.M5 (context models). **Depends on:** T-145 (the project file), T-150 (context sources),
T-151 to T-154 (the context kinds and providers), T-155 Part A (the client scene).

**Parts:**
- **A (backend):** the change report, the reconcile on open, provider snapshots, offline open (F58) and object
  overrides.
- **B (client):** the re-import action, the report dialog, the override controls in the Inspector, and
  unavailable sources in the Layers panel (F60).

## Context

A context model lives as long as the project, and its source data changes under it:
- OSM is edited daily;
- ČÚZK republishes ZABAGED;
- the user receives a new survey file.

Three things must hold:
1. **A re-import keeps the identity of what did not change** and tells the user exactly what did.
2. **Opening a project never changes the model silently.** This covers a newer reader, a newer classification
   table, and a provider whose data moved on.
3. **What the user decided about an object survives a re-import.** If the user hid a building to be demolished
   or corrected its height, the decision stays with that object. If the object goes away, the user is told.

The pieces exist:
- `reconcile` (`domain/sources.py`) matches keys and keeps GUIDs;
- `import.run` with `reimport_of` reports counts;
- `feature_hash` (T-150) gives each feature its `content_hash`;
- `.coypub` embeds a file source's files (T-145 A2).

T-156 turns them into a lifecycle the user can see and trust.

## Preconditions

- **`import.run`'s result** has the counts `added`, `changed`, `unchanged` and `removed`.
- **The import dialog** already offers a re-import target (`reimport_choice`, `choose_reimport`).
- **A provider source re-runs its query on open** (T-145 A2). If the service cannot be reached, the source
  opens unavailable (F58).
- **`source.list`** has `available`, which the client never reads (F60).
- **`HeightRule`** (T-151): `attribute`, `surface`, `floors` and `default`.

## Deliverables

| Path | Part | Action |
|---|---|---|
| `backend/src/coypu_builder/domain/sources.py` | A | `ChangeReport`; `Reconciliation` → `ChangeReport` |
| `backend/src/coypu_builder/domain/context.py` | A | `ObjectOverride`; applying overrides to features |
| `backend/src/coypu_builder/io/sources/runner.py` | A | the report with keys and anchors; the reconcile on open |
| `backend/src/coypu_builder/io/providers/*.py` | A | `snapshot` on `SourceProvider`; the context providers set it; the cache-only resolution (F58) |
| `backend/src/coypu_builder/io/project/coypub.py`, `codec.py` | A | snapshot files in `source_file`; overrides as `entity` rows of kind `context_override`; the last report per source |
| `backend/src/coypu_builder/protocol/messages.py`, `server/handlers.py`, `server/context.py` | A | `ImportRunResult.changes`, `source.changes`, `context.override`; `SourceSummary.unavailable_reason` |
| `docs/protocol/ipc.md` | A | regenerated |
| `client/ui/layers_panel/layers_panel.gd` | B | a source's Re-import… action; unavailable sources with their reason |
| `client/ui/dialogs/change_report_dialog.gd` (new) | B | the report |
| `client/ui/inspector_panel/inspector_panel.gd` | B | Hide this object; Override height… |
| `client/scene/main.gd`, `client/ui/shell/ui_shell.gd` | B | the wiring and fly-to |
| `backend/tests/...`, `client/tests/...` | A, B | tests |

## Contract

### The change report (Part A)

```python
@dataclass(frozen=True)
class ChangedObject:
    key: str
    id: EntityId
    subclass: str | None
    anchor: tuple[float, float, float] | None   # E, N, H in the project CRS; None when not known

@dataclass(frozen=True)
class ChangeReport:
    added: tuple[ChangedObject, ...]
    changed: tuple[ChangedObject, ...]
    removed: tuple[ChangedObject, ...]       # with the previous import's subclass and anchor
    unchanged_count: int
    orphaned_overrides: tuple[EntityId, ...] # overrides whose object was removed; they are dropped
    truncated: bool                          # True when a list was cut at MAX_REPORTED_CHANGES

MAX_REPORTED_CHANGES = 2_000                 # per list; the counts stay exact
```

- **Anchors.** For a context feature, the anchor is the T-150 anchor point, draped. For a terrain source's
  object (a tile or a sheet), it is the centre of the object's extent at the terrain height there.
- **Removed objects** take their subclass and anchor from the previous import, which the session still holds.
- **On the wire:**
  - `ImportRunResult` gains `changes: ChangeReportWire | None`. It is `None` for a new import.
  - Anchors are float32, relative to the Project Base Point, in Godot axes, as every position is.
  - The four counts stay as they are.
- **`source.changes {source_id}`** (`mutates: false`, read scope) returns the source's last report: from its
  last re-import, or from its last open if that open found changes. If there is none, it returns
  `{changes: null}`.
  - The last report is saved with the source, so it survives a save and an open, until the next re-import
    replaces it.

### Open never changes the model silently (Part A)

- **On `project.open`,** a context source is re-read from its embedded files or snapshot (T-150). The result
  is reconciled against the stored `ObjectRecord`s.
- **If the reconcile finds no change,** nothing more happens.
- **If it finds a change** (because a newer reader or classification table read the same bytes differently):
  - the source opens with the new features and the reconciled GUIDs;
  - the report is stored as its last report;
  - the project gets the warning "'<name>' was read differently by this version: <a> added, <c> changed,
    <r> removed. See its changes in the Layers panel."
  - The project is marked as having unsaved changes, so the user decides whether to keep them.
- **Terrain and imagery sources** keep T-145's behaviour.

### Provider snapshots (Part A)

- **`SourceProvider` gains `snapshot: bool`,** default `False`.
- **The T-154 context providers set it `True`:** `cuzk-zabaged`, `cuzk-buildings` and `osm-overpass`.
- **Save.** A snapshot provider source's fetched files are written to `source_file`, each checked against the
  SHA-256 recorded in its `ProviderOrigin`. A body is read from the source's embedded files in the open
  project when they are there, and from the provider cache otherwise. The save fails with a message naming the
  source only when neither has a body with the recorded hash. (Amended 2026-12-09 by A2 fix round 1: reading
  the cache alone made a project opened from its snapshot on another machine impossible to save.)
  - A2's caps apply unchanged: closed types, 1 000 files and 4 GiB per source.
  - A source that is unavailable is written back as it was read (records, origin and any embedded bodies,
    byte for byte), with one warning naming it; it never makes the save fail. (Amended 2026-12-09 by A2 fix
    round 2.)
- **Open.** A snapshot source is read from its embedded files, with the reader its provider declares, never a
  reader named in the file. It never fetches on open, so the model is the one the user saved, online or not.
  - A snapshot source saved before A2 (recorded digests, no embedded files) is read from the provider cache by
    digest, with no request, and is kept in the project from the next save; without cache copies it is
    unavailable and names the re-import.
  - A source whose provider this build does not know is unavailable ("made by a newer version").
- **Re-import.** Only a re-import (`reimport_of`) fetches again. The cache is bypassed for that query, so the
  user gets today's data, and the result is reconciled against the snapshot.
- **The source summary** shows `fetched_at`, the time of the snapshot's newest response, so the Layers panel
  can say "OSM data of 2026-12-06".

### Offline open for the other providers (F58, Part A)

- **Each non-snapshot provider resolves its query from the cache alone** when the service cannot be reached:
  - a connection error;
  - a DNS failure;
  - a timeout;
  - HTTP 5xx.
- **The resolution** uses the cached feed or index, the cached sheets or tiles, and the hashes recorded in the
  `ProviderOrigin`.
- **If every file is in the cache with its recorded hash,** the source opens available, with the warning
  "'<name>' opened from the cache; the service could not be reached."
- **Otherwise** it opens unavailable, as now. Its `unavailable_reason` names the first missing file, not a
  path.
- **The resolution never makes a request** to a host other than the provider's allow-listed ones.

### Object overrides (Part A)

```python
@dataclass(frozen=True)
class ObjectOverride:
    object_id: EntityId
    source_id: str
    hidden: bool = False
    height_m: float | None = None   # buildings only; MIN_HEIGHT_M ≤ h ≤ MAX_HEIGHT_M (T-151)
    note: str = ""                  # at most 200 characters
```

- **`context.override {object_id, hidden?, height_m?, note?}`** (`mutates: true`, write scope) sets or clears
  an object's override.
  - All three fields at their defaults remove the override.
  - `height_m` on a non-building is `E_BAD_PARAMS`.
  - An unknown object is `E_NOT_FOUND`.
  - The effects: the source's tiles change revision, and the project is changed.
- **A hidden object** is left out of `context.mesh`.
- **A height override** replaces the building's height. Its rule is `HeightRule.USER = "user"`, and the
  summary keeps the computed height and rule as `computed_height_m` and `computed_rule`, so the Inspector can
  say what it replaced.
- **Storage.** Overrides are `entity` rows of kind `context_override`, keyed by object id. They survive save
  and open.
- **On re-import:**
  - An override whose object is matched stays.
  - An override whose object is removed is dropped and listed in `orphaned_overrides`.
  - A changed object keeps its override; the report marks it, so the user can check that the override still
    makes sense.
- **`context.overrides {source_id?}`** (`mutates: false`) lists the overrides.

## Part B: the client

- **Re-import… in the Layers panel.** A context or terrain source's row gains "Re-import…".
  - **For a file source:** a native file dialog filtered to the source's format, then the import dialog in
    re-import mode, with that source chosen and its settings filled.
  - **For a provider source:** a confirmation names the provider, its server and the query area: "Fetch
    today's data for '<name>' from <server>?" Then the import dialog runs.
- **The report dialog** opens after every re-import with changes, and from a source's "Changes…" action
  while `source.changes` has a report.
  - **A summary line:** "12 added, 3 changed, 1 removed, 2 140 unchanged."
  - **Three tabs** (Added, Changed, Removed), each a list of subclass and short key.
  - **A double-click** on an added or changed item flies the camera to its anchor and selects it. On a
    removed item, it flies to where it was and shows a marker for 5 s.
  - **Changed objects with an override** carry a marker.
  - **Orphaned overrides** are listed under "Your changes to removed objects", with their notes.
  - **"List truncated at 2 000"** shows when `truncated`.
- **The Inspector's context card** (T-155) gains:
  - **"Hide this object"** (a toggle). A hidden object stays listed in the source's "Hidden objects…" list in
    the Layers panel, so the user can find it again.
  - **For a building, "Override height…":** a number field in metres, validated to `MIN_HEIGHT_M`–
    `MAX_HEIGHT_M`, and a note field. The card then reads "Height 15.0 m: set by you (computed 12.0 m from
    the number of floors)." "Reset" clears it.
- **Unavailable sources (F60).** The Layers panel lists an unavailable source greyed out, with its reason as
  the tooltip and Re-import… enabled. A re-import that repairs a source removes the project warning that
  named it.
- **The status line** after a re-import: "'<name>' re-imported: 12 added, 3 changed, 1 removed."

## Invariants

- **GUID stability.** A matched key keeps its GUID through a re-import and through any number of saves and
  opens. This is the identity rule of ADR 0009, unchanged.
- **Open fetches nothing for a snapshot source** and changes nothing silently for any source.
- **The client computes no geometry.** Fly-to uses the backend's anchor. Hidden objects are left out by the
  backend.
- **Privacy.** Snapshots hold only what the provider returned for the user's query. Saved files hold file
  names, never folders (A2). Reports name keys and subclasses, never paths.
- **Untrusted input.** The open-time reconcile reads the embedded bytes through the same capped readers.
  - An override row with an unknown object, or a height out of range, is dropped with a warning, never
    applied.
  - A crafted `context_override` row cannot make open fail.

## Acceptance criteria

**Part A**
1. **The report.** A synthetic re-import with 3 added, 2 changed, 1 removed and 10 unchanged features gives
   those keys, GUIDs, subclasses and anchors. The removed one has the previous anchor.
   - With 2 001 added, the list holds 2 000, `truncated` is true, and the count is 2 001.
2. **Open.** With the classification table changed by a test hook between save and open, the open gives the
   warning and a stored report, and marks the project changed. With nothing changed, the open is silent and
   unchanged.
3. **Snapshots.**
   - A fake snapshot provider's source saves its files. It opens with the network disabled (the transport
     raises on any request) and gives the same features, GUIDs and tile blobs.
   - A missing cache file fails the save with the source's name.
   - A re-import fetches, bypassing the cache.
4. **F58.** A DMR 5G provider source, with its feed and sheets cached, opens available with the cache warning
   when the transport raises a connection error. With one sheet missing, it opens unavailable, and its reason
   names the sheet.
5. **Overrides.**
   - A hidden building is absent from `context.mesh`.
   - A height override changes the roof height and reports `user` with the computed values.
   - Overrides survive save and open.
   - On a re-import, a removed object's override is orphaned and dropped, and a changed one's is kept and
     marked.
   - Crafted rows are dropped with warnings.
6. **Suites.** Both backend suites pass (with and without `mcp`), ruff passes, and `gen_protocol_docs
   --check` passes. `make_golden` gives no change.

**Part B**
1. **Re-import, end to end** against the real backend with synthetic files: Re-import… on a buildings source,
   a changed file, the report dialog with the right counts and lists, and a double-click that flies to and
   selects an added building.
2. **Overrides by real input:** hide a building and see it gone from the view; override a height and see the
   Inspector's sentence; reset it.
3. **F60:** an unavailable source shows greyed out with its reason; a repairing re-import clears the warning.
4. **The suite** runs isolated, with executed equal to declared and 0 orphans.

## Out of scope

- **Merging two sources' objects,** and conflation across providers.
- **Per-object attribute editing** beyond hide and height.
- **A history of reports** beyond the last one per source.
- **Scheduled refreshes.**

## Report back

- Deviations first, each with its reason.
- The files changed.
- Each acceptance criterion with its test name.
- The test counts.
- **A mutation list,** each restored with a matching SHA-256 and with the test that fails:
  - the truncation;
  - the removed anchor;
  - the open-time warning;
  - the snapshot's fetch on open;
  - the cache-only hash check;
  - the hidden filter;
  - the override's orphaning;
  - each crafted-row check;
  - (Part B) the fly-to target;
  - (Part B) the warning clearing.

## Notes from T-154 (architect, 2026-12-07)

1. **The Overpass endpoint is never stored** (T-154 C, launch note 1). A user's Overpass URL may carry a key, so:
   - the stored query of an `osm-overpass` source holds no endpoint;
   - re-running a provider source on open (T-145 A2) and every re-import take the endpoint from the client,
     out of the user's Settings.

   T-156 A therefore needs a way for the client to give the backend the endpoint before the backend re-runs
   the provider queries on open:
   - either a session-level setting the client sends after `hello`;
   - or a parameter of the open and re-import methods.

   Whichever is chosen, the same privacy rule holds: never stored, never logged, and messages show the scheme
   and host only.
2. **A building with parts** (T-154 B decisions): its parts are the features, keyed by their own `gml:id`s.
   - If ČÚZK later remodels a building into parts, the re-import reports the building as removed and the
     parts as added.
   - The change report should make that readable, for example by grouping the parts under the `building`
     attribute.
   - An override the user made on the building is then reported as orphaned, as T-156 already specifies for a
     removed object.

## Part A launch notes (architect, 2026-12-07)

Part A is built in two rounds, so that the work that does not need T-154 C can start now.

### Part A1, now: the change report, the open-time reconcile and object overrides

- **Contract sections:** "The change report", "Open never changes the model silently" and "Object overrides".
- **Acceptance criteria:** 1, 2, 5 and 6 of Part A.
- **Mutations:** the truncation, the removed anchor, the open-time warning, the hidden filter, the override's
  orphaning, and each crafted-row check.
- **The open-time reconcile in A1** covers context sources read from their embedded files: the file sources
  of T-150 to T-153.
  - Provider context sources (`cuzk-zabaged`, `cuzk-buildings`) keep their current open behaviour, which
    re-runs the query (T-145 A2), until A2 makes them snapshots.
  - A1 adds no new fetch and no new host.
- **The report's contract is unchanged.** Grouping a building's parts under their building (note 2 of "Notes
  from T-154") is a Part B display question. A1 adds no field for it.
- **`HeightRule.USER = "user"`** joins `HeightRule`.
  - `computed_height_m` and `computed_rule` are added to the building summary only when an override applies.
  - A summary without an override is unchanged, so the golden files and the existing blobs do not move.
- **The hidden filter** applies where the tile's features are chosen for `context.mesh`, before any builder
  runs. A hidden object costs no triangulation.
  - The tile's digest changes when an override changes, so the client refetches the tile.
- **Untrusted rows.** A `context_override` row is read with the project's existing capped JSON reading:
  - it must decode to exactly the `ObjectOverride` fields;
  - a non-finite or out-of-range height, a note over 200 characters, an unknown object or source, or a
    height on a non-building is dropped, with one warning per row that names the object id, never the row's
    text;
  - at most 100 000 override rows per project are read; the rest are dropped with one warning.

### Part A2, after T-154 C lands: provider snapshots, F58 and the Overpass endpoint

- **Contract sections:** "Provider snapshots" and "Offline open for the other providers (F58)".
- **Acceptance criteria:** 3 and 4.
- **Mutations:** the snapshot's fetch on open, and the cache-only hash check.
- **Also:** the endpoint decision below, and `SourceSummary.unavailable_reason`.

### Decision on note 1: the Overpass endpoint on open and re-import (architect, 2026-12-07)

The snapshot rule settles the open case, so no session-level setting is needed.
- **Open.** `osm-overpass` is a snapshot provider. An open reads its embedded files and never fetches, so the
  backend never needs the endpoint on open.
- **Re-import.**
  - A re-import of an `osm-overpass` source goes through `import.run` with `reimport_of`, like the first
    import.
  - The client fills the endpoint from Settings into the provider query it sends, exactly as T-154 C does for
    a new import.
  - The endpoint travels as `ProviderContext.sent_query`. It is never stored, logged or shown beyond scheme
    and host.
- **The confirmation** of Part B ("Fetch today's data for '<name>' from <server>?") names the server by scheme
  and host only.
- **If Settings holds no endpoint** (for example, the user cleared it), the re-import uses the default server,
  and the confirmation names it.
- **Test (A2):**
  - a re-import whose query carries an endpoint stores a source whose saved query, last report, warnings and
    `source.list` entry contain neither the endpoint's path nor its query;
  - an open with the network disabled reads the snapshot and makes no request.

## Part A1 review (Sonnet, 2026-12-08): PASS WITH FINDINGS, and the decisions for fix round 1

The behaviour is correct and the contract is met:
- the change report, the open-time reconcile and the overrides;
- GUID stability through re-import, save, open and re-import again;
- every golden byte-identical, and the summary byte-identical without an override;
- the hidden filter before any builder;
- the float32 wire and the Godot axes for anchors.

Two findings break the rule that a crafted override row can never fail the open and that the rows read are
bounded. The rest are weak tests, stale documents and nits. Suites: 2 654 passed with both extras, 2 566
gis-only.

1. **The override warnings are bounded (F1).** 100 000 crafted rows that name no object gave a 23.1 MB
   `project.open` reply. That is over the client's 16 MiB receive buffer.
   - **Where:** in `coypub._decode_overrides`, and for `UNKNOWN_OVERRIDE_WARNING` in `handlers.py`.
   - **The rule:** keep the first 20 warnings for each reason, then add one summary line per reason, for
     example "and 99 980 more context overrides are dropped: its source is not in the project".
   - **The same bounded list** feeds `project.open`, `project.save` and `project.get` (`open_warnings`).
   - **Tests:**
     - 100 000 rows that name no object give at most 22 override warnings;
     - the encoded `project.open` reply is under 1 MiB;
     - 25 rows dropped for one reason give 20 lines naming objects, plus one line naming the 5 more.
2. **A damaged override row never fails the open, and the read is bounded (F2).**
   - **`_decode_entities`** selects `WHERE kind <> 'context_override'`, so it never reads an override row.
   - **`_decode_overrides`:**
     - reads `substr(CAST(x AS BLOB), 1, N)` for each column;
     - reads `data` up to `MAX_OVERRIDE_ROW_BYTES + 1`;
     - reads `id` and `parent` up to 256 bytes + 1. If the project already has a source-id length rule, use
       that bound for `parent` instead;
     - iterates the cursor instead of calling `fetchall()`;
     - keeps `LIMIT MAX_OVERRIDE_ROWS + 1`.
   - **Decoding:**
     - decode each column as strict UTF-8;
     - a row that is not valid UTF-8 is dropped with the reason "the row is not valid text";
     - a column at its bound + 1 is dropped as too large;
     - the warning names the object with `shown_id` of the id decoded with `errors="replace"`.
   - **Tests:**
     - one override row with an invalid UTF-8 byte in `id`, then in `parent`, then in `data`: each file opens,
       with exactly one warning for that row, and every other entity is intact;
     - 40 rows with 5 MB of `data` each open, with every row dropped as too large.
   - **Report** the peak working set of opening the reviewer's 1 000 000-row file (197 MB): 517 MB before, and
     the prototype reached 171 MB. Yours must not exceed the prototype's.
3. **The writer has the reader's cap (F3).**
   - `context.override` refuses an override for an object that has none when the project already holds
     `MAX_OVERRIDE_ROWS`. The refusal is E_BAD_PARAMS, and the message names the limit.
   - Updating or clearing an existing override is still allowed at the cap.
   - **Test:** with the cap monkeypatched to 2: a third new override is refused, a change to the second is
     accepted, a clear is accepted, and then a new one is accepted.
4. **A removed terrain object's anchor height comes from its own previous payload (F4).** Take it from the
   object's own surface (`surface_for_source([previous payload])`) at the centre, not from the new stack.
   - **Test:** end to end through `import.run`, re-import a terrain source with sheet_a replaced by sheet_b.
     The reviewer's case gives a removed anchor y of 107.0 (local, Godot axes), and the added anchor is still
     exact.
5. **`changes_of` describes at most 2 000 objects per list (F5).**
   - Describe only the first 2 000 keys of each list (added, changed, removed, orphaned) in the report's
     order. Count the rest by number.
   - Keep the counts and `truncated` as they are.
   - **Test:** a spy on the per-object describe function. 2 500 changed objects give at most 2 000 calls for
     that list. No timing test.
6. **Killing tests for every surviving mutant (F6).**
   - **The survivors:** A2, A2b, A2c, A3, A4, A5, A6, A7, B1b, B9b, B12b, D5, B14, B14b, C4, C5, C6, D3, D6,
     D7, D8 and E1, as the reviewer described them.
   - **The test-only helpers:**
     - `server/context.py` `items_of` and `context_items` are used only by tests. Remove them from production
       code.
     - If a test still needs a helper, it lives in the tests, holds no filter logic, and the tests reach the
       hidden filter through the production path. This kills B1b for real.
   - **The cuts:** 2 001 entries in each of `changed`, `removed` and `orphaned_overrides` each give 2 000
     listed, `truncated` true and a count of 2 001 (A2, A2b, A2c, A3).
   - **The anchors:**
     - the z sign, the terrain height under a context object, and the terrain centre, pinned through
       `import.run` with a non-zero base point (A5, A6, A7);
     - the removed anchor end to end (A4, together with item 4).
   - **E1:** the roof is built from the override height. Assert the mesh's roof vertices, 9 → 20 in the
     reviewer's case, not only the summary.
   - **D7:** `context.override` marks the project changed.
   - **C4, C5, C6:** the open-time path is taken by embedded context files only. Terrain and provider sources
     keep the old path, and the old REREAD warning is not raised for context files.
   - **D3, D5, D6, D8, B9b, B12b, B14, B14b:** as the reviewer described them.
   - **Report** a mutation table: each mutant, the test that kills it, and SHA-256 restores.
7. **The wire and file documents match the code (F7).**
   - **In `protocol/messages.py`:**
     - the `context.mesh` summary text gains the `user` rule, `computed_height_m` and `computed_rule`;
     - the `import.run` summary gains `changes`.
   - **Regenerate** `docs/protocol/ipc.md` with `gen_protocol_docs`.
   - **In `docs/data-contracts/project-file.md`**, document:
     - the `context_override` entity kind (id = object GUID, parent = source id, data = the three fields);
     - the `changes` key of the `source_dataset` row, with the count fields and `truncated`;
     - the reader's limits.
8. **A stored change report is checked (F8).**
   - **The checks:**
     - anchors have three finite numbers;
     - counts are non-negative ints no larger than 10**9;
     - list lengths are within `MAX_REPORTED_CHANGES`;
     - ids and subclasses are strings.
   - **A report that fails** is dropped with one warning naming the source. The source then has no last
     report, and the open succeeds. This replaces today's refusal of an over-long list.
   - **Test:** an `Infinity` anchor, a negative count and a 10**30 count each open with one warning, and
     `source.changes` returns no report.
9. **A note read from a file gets the handler's check (F9).** Control, bidi and line-break characters are
   refused. Use one shared function for both, and drop a failing row with a warning.
10. **F10 (the 80-character `shown_id` echo)** is accepted as the launch note asked.
11. **An all-defaults row read from a file is skipped silently (F11)**, as the API clears such an override.
12. **Overrides are grouped by source once on open (F12):** O(sources + overrides). The uncached terrain stack
    in `_settle_open` is accepted. It runs only when a context file re-reads differently, and the degenerate
    terrains open fine.
13. **An out-of-range number is E_BAD_PARAMS (F13).**
    - In `handlers._convert`, map the `SystemError` and `OverflowError` that `msgspec.convert` raises to
      E_BAD_PARAMS.
    - **Test:** `height_m` = 10**400 gives E_BAD_PARAMS.
    - Replace `getattr` in `_override()` with typed access if that is the only reason for it.

**Contract amendments, recorded by the architect:**
- The change report carries `added_count`, `changed_count`, `removed_count` and `orphaned_count`.
- `truncated` is true when any list is cut.
- An object found removed on open has `subclass` and `anchor` None, because `ObjectRecord` holds only the key,
  the GUID and the hash. Part B treats both as nullable.
- These fields are part of the saved file and the wire from now on.
- The source files changed outside the Deliverables table are necessary and accepted:
  `domain/buildings.py` (`HeightRule.USER`), `io/mesh/buildings.py`, `io/mesh/context_mesh.py` and
  `server/session.py`.

**Recorded for later parts, not changed here:**
- Provider context sources keep "ghost" overrides until A2 makes them snapshots.
- The report carries no per-object override marker, so Part B joins it with `context.overrides`.
- `context.override` replaces an object's whole override, so Part B sends the full state each time.

## Part B launch notes (architect, 2026-12-08): B1 now, B2 after A2

Part B is split in two, like Part A:
- **B1, now:** the client side of A1. It covers re-import of file sources, the report dialog, the Inspector's
  override controls, the hidden-objects list and the status line. Its acceptance criteria are B1, B2 and B4.
- **B2, after A2:** re-import of provider sources (the confirmation that names the server), unavailable
  sources in the Layers panel (F60, criterion B3) and the snapshot date ("OSM data of …").

**B1's base** is main `c3d43be` (T-154 done) plus A1's backend as it stands after its fix round 1. A1's wire
contract is final, with the amendments recorded under its fix round. If A1's re-review leads to another fix
round, the architect relays any change that reaches the wire.

### B1 decisions

1. **Re-import… in the Layers panel.**
   - **Which rows:** a context or terrain source whose origin is files. Provider sources get the action in B2.
     Imagery is out of scope.
   - **The flow:**
     - a native file dialog, filtered to the source's format (the extensions from `import.formats`);
     - then the import dialog in re-import mode: the existing re-import choice is set to that source and
       locked, and the kind and settings are filled from `source.get`.
   - **The row actions** live where the row's existing actions are, by the same mechanism.
2. **The overrides before a re-import.**
   - Before the run, the client reads `context.overrides {source_id}` and keeps the result for that run.
   - The report shows each orphaned override with what it was: "hidden", "height 15.0 m", and its note.
   - **"Changes…" later** has only the ids, so it shows one line: "<n> of your changes were on removed objects
     and were dropped with them."
3. **The report dialog** (`change_report_dialog.gd`).
   - **The window:** a window that does not block the rest of the app, so it can stay open while the user
     flies from item to item. It is sized to its content and capped at 80 % of the window.
   - **The summary line:** "12 added, 3 changed, 1 removed, 2 140 unchanged". Group thousands the way the rest
     of the UI does. If no helper exists, use a space.
   - **The tabs:** Added, Changed and Removed, each with its count in its title.
   - **Each item:** "<subclass> · <key>". A key longer than 40 characters is cut with "…", and the full key is
     in the tooltip.
   - **Changed items that carry an override** end with "· your change". This is plain text, with no icon
     glyph.
   - **"List truncated at 2 000"** shows under the tabs when `truncated` is true.
   - **"Your changes to removed objects"** comes after the tabs (decision 2).
   - **Fly-to:**
     - A double-click on an item, or Enter on the focused item, flies to it (decision 4).
     - An item whose anchor is `None` (an object found removed when the project was opened) cannot be flown
       to. Its tooltip says "Its position is not known: it was found removed when the project was opened."
   - **"Changes…"** in the Layers panel opens the dialog from `source.changes`. It is enabled only when a
     report exists. Find that out when the menu opens, never per frame.
   - **After a re-import:**
     - with changes, the dialog opens on its own, and the status line reads "'<name>' re-imported: 12 added,
       3 changed, 1 removed.";
     - without changes, no dialog opens, and the status line reads "'<name>' re-imported: no changes."
4. **Flying to an anchor.** The orbit camera follows the train today, so a fly-to holds it instead.
   - **`OrbitCamera` gains a held focus:**
     - fly-to switches to the orbit camera and sets the held focus to the anchor;
     - the existing damping eases the camera there, which is the flight;
     - the distance is the current one, clamped to 80–400 m.
   - **Following resumes** on `focus_station`, on a camera mode change, or with a new input action
     `camera_follow_train`. Bind it to F if F is free in `project.godot`; otherwise report the key you chose.
   - **The status line** says "Camera held at the object. Press F to follow the train again." Name the key the
     action is bound to.
   - **Added and changed items** are then selected as if picked. The object is found by id in the loaded
     tiles. If its tile is still streaming, select it once the tile arrives, waiting at most 10 s. After that,
     the status line says the object is not in a loaded tile.
   - **A removed item** shows a marker at its anchor for 5 s: a simple unshaded vertical pin, built from the
     anchor alone.
   - The client computes no geometry: every position comes from the backend's anchor.
5. **The Inspector's context card.**
   - **"Hide this object"** is a toggle.
     - The object stays selected while hidden, so the user can show it again straight away.
     - The card says "Hidden by you."
   - **"Override height…"** is for buildings only. It opens a small dialog with:
     - a metres field, validated against client constants that mirror `MIN_HEIGHT_M` = 2.0 and
       `MAX_HEIGHT_M` = 400.0 of `domain/buildings.py`, with a comment naming them;
     - a note field of at most 200 characters, which refuses control, line-break and bidirectional
       characters as the backend does;
     - if the backend still refuses, its message is shown as it is.
   - **The card's sentence:** "Height 15.0 m: set by you (computed 12.0 m from the number of floors)." Phrase
     the computed rule the way the card already words the rules.
   - **"Reset"** clears the height and keeps `hidden` and the note. `context.override` replaces the whole
     override, so the client always sends all three fields.
6. **"Hidden objects…" in the Layers panel.**
   - It is enabled for a context source while it has hidden objects. It lists them from
     `context.overrides {source_id}`.
   - **Each entry:** the note, or "Object <first 8 characters of the id>" when there is none, with a "Show
     again" button.
   - There is no fly-to here: overrides carry no anchor.
7. **Parallel work.** T-155 C is changing `context_field.gd`, `context_tile.gd`, `session.gd`, `main.gd` and
   `ui_shell.gd` at the same time. Keep your edits there small and additive: new functions and signals, no
   moved or reformatted code. The architect merges the two.
8. **Tests.**
   - **Unit:**
     - the dialog's lists, tab counts, cut keys, the "· your change" marker, the truncation line and the
       orphaned list;
     - items without an anchor;
     - the held focus and its release;
     - the height validation;
     - the full-state override sends.
   - **Integration** against the real backend with synthetic files:
     - criterion B1: re-import a changed buildings file, get the right counts and lists, and double-click to
       fly to an added building and select it;
     - criterion B2: through real input events, hide a building and check its mesh is gone; override a height
       and check the Inspector's sentence; then reset it.
   - **The full isolated client suite:** executed equals declared, with 0 orphans.
   - **Report screenshots** of the report dialog and the Inspector card in both presets, taken windowed, for
     the reviewer.

## Part A1 fix round 1 re-review (Sonnet, 2026-12-08): PASS WITH FINDINGS, and the decisions for fix round 2

Decision items 1 to 13 are met, measured on the real `project.open` and `import.run` paths. Every earlier
surviving mutant is killed.

| Case | Round 0 | Round 1 |
|---|---|---|
| A 1 000 000-row file opens with | 100 001 warnings, an 11.3 MB reply, a 518 MB peak | 22 warnings, a 2.8 KB reply, a 145 MB peak |
| `project.get` and `project.save` carry | 11.3 MB (`project.get`) | about 2.8 KB each |
| 250 000 changed objects are described in | 1.83 s | 0.33 s |

**Suites:** 2 696 passed with gis and mcp, and 2 608 gis-only.

One new defect comes from the F4 fix, and the rest are test gaps.

1. **A removed terrain object's height is read cheaply from its own samples (finding 1).**
   - **The problem:** `_own_height_at` builds the removed sheet's whole surface, a Delaunay triangulation for
     points, on the event loop. Dropping 4 LAS sheets of 200 000 points took 12.8 s, against 0.09 s in round 0.
   - **The rule now:** the height is the median height of the 16 samples nearest the object's centre in plan,
     from the object's own payload:
     - the points of a point sheet;
     - the vertices of a TIN;
     - the cells of a grid, leaving out nodata.
     - One `argpartition` pass, O(n), with no surface and no triangulation.
   - **The fallback** when no sample is finite: the new stack's height at the centre, as in round 0. If that is
     not finite either, the anchor is `None`, because the contract says "None when not known". Never use a
     height of 0.
   - **Tests:**
     - a spy shows that `surface_for_source` is never called for a removed object;
     - the reviewer's sheet still gives y = 107.0;
     - a grid with nodata at its centre takes the stack's height;
     - with no height from either, the anchor is `None` (this kills F4b).
   - **Report** the reviewer's 4 × 200 000-point case (`changes_of` and the whole re-import) and a single
     1 000 000-point sheet. `changes_of` must come within twice round 0's time.
2. **The "context files only" rule is pinned end to end (finding 2).** Add one `project.open` test each for a
   terrain source and a provider source that re-read differently: the old REREAD warning, no stored report, and
   `dirty` false. This kills C7.
3. **Close the test gaps in the new bounds (finding 3).**
   - **N2d2 and N2d3:** pin the bounded read of `id` and `parent`. Use sqlite3's trace callback to check that
     each column is read through `substr` with its bound. A long value is refused either way, so a test on the
     result cannot see the difference.
   - **N2a:**
     - a 256-byte id is not refused as too large (it then names no object);
     - a 2 048-byte `data` is read.
   - **N3d:** the writer cap counts the overrides of every source. Test it with two sources.
   - **N3c:** an all-defaults call for an object without an override is accepted at the cap and creates
     nothing.
   - **N4c:** a count of exactly 10**9 is accepted.
   - **N4f2:** 2 001 orphaned entries drop the report.
   - **N4l:** a report the codec refuses gives exactly one warning.
   - **N5b:** a note holding U+2066 to U+2069 is refused.
   - **N9:** a row whose check raises an unexpected error is dropped as "not valid", and the open succeeds.
     Monkeypatch the check.
   - **N10:** the label of an id that is not valid text shows the replaced text.
   - **F5a and F5c:** the describe spy covers `added` and `removed` too.
   - **Report** the mutation table again for these, with SHA-256 restores.
4. **A stored anchor stays within float32 (finding 4).**
   - `_checked_report` refuses an anchor component whose magnitude is over 1e8 m, so the wire value stays
     finite. Test it with 1e300.
   - A `NaN` token refuses the whole file. That is the reader's global rule for non-finite tokens, and it stays.
5. **Column types (finding 5):** accepted. An integer id names no object, and valid JSON stored as a BLOB is a
   valid override.
6. **The documents (finding 6).**
   - In the `context.override` MethodSpec: the refusal at 100 000 overrides.
   - In the `source.changes` summary: name `orphaned_count`.
   - In `project-file.md`:
     - the wording of the dropped-row line;
     - the "and N more context overrides are dropped: <reason>" line;
     - the "names no object" line;
     - the more-than-100 000 line;
     - the full list of dropped-row reasons, including "nests too deeply" and "a number is not finite".
   - Regenerate `ipc.md`.
7. **Accepted as they are:**
   - the bound is per source, so 256 sources give at most about 1.3 MB of warnings (finding 7);
   - the redundant type checks in `_checked_report` stay as a second guard, and their mutants are equivalent
     (finding 8).

## Part A1 fix round 2 re-review (Sonnet, 2026-12-08): PASS WITH FINDINGS, and the decisions for fix round 3

The re-review of fix round 2 passed with findings.
- Every fix-1 finding is closed or accepted.
- The LAS path costs 1.25–1.3 × round 0.
- 41 of the reviewer's 47 mutants were killed.

One new defect needs a short third round before the merge.

1. **A removed grid's anchor reads a window, not the whole grid.**
   - **The defect.** `_own_samples` materialises every finite cell of a removed `TerrainGrid`, and each closure keeps its array until the whole report is described. Six removed 1 500 × 1 500 sheets add 395 MB and stall the loop for 1.09 s. The importer allows 100 M cells per object, so nothing bounds the total.
   - **The rule.** The query point's cell is found by index arithmetic. Square windows around it grow (radius 2, 4, 8, …, clamped to the grid) until they hold at least 16 finite cells whose 16th nearest distance is no more than the window's inscribed radius. The answer is then exactly the 16 nearest finite cells.
   - **Lifetime.** The samples are built inside the height function and released after each object. Point sheets and TINs keep the payload's own array by reference.
   - **An all-nodata grid.** It reaches the whole grid in O(log) steps and falls back to the stack's height, then to no anchor.
   - **Prove it.** Remeasure the reviewer's case (one and six removed 1 500 × 1 500 sheets): time and working-set growth.
2. **NaN heights in samples.** The median skips them (`np.nanmedian` over the finite ones), and a sample set with no finite height falls back as an empty one does.
3. **The provider split is pinned at the call site.** A test opens a BUILDINGS provider source, a stub of the CUZK buildings provider with no network, through the real open, and asserts no change report and `dirty` false. The reviewer's mutant C7p must be killed.
4. **Boundary tests.**
   - A removed point sheet with fewer than 16 samples (R2j).
   - A removed TIN (R2m).
   - Anchors at -1e300, exactly 1e8 (kept) and just above 1e8 (dropped) (R2n, R2o).
   - The e2e anchor test's tolerance is tightened, or its data is made tie-free.
   - The vacuous first assertion of the 256-byte id test goes.
5. **Docs.** project-file.md: "a number is not finite" is given for a NaN token only. Infinite values give "a value is out of range".

## Part B1 review (Sonnet, 2026-12-08): FAIL, and the decisions for fix round 1

The review returned FAIL with small fixes.
- The code follows the A1 wire shapes, every new script has its `.uid`, and the shared files were edited small and additively.
- The two new windows take no preset theme, and the tests that guard most of the new behaviour cannot fail.

**Decisions**

1. **The change report and Hidden objects windows are themed.**
   - Both become `AcceptDialog`s, like the other dialogs, with OK as "Close".
   - The report stays non-blocking (`exclusive = false`), so the user can fly from item to item.
   - Both preset themes gain the styling of every control the two windows use (`ItemList`, `TabBar`/`TabContainer`), so no surface keeps Godot's default look.
   - A test checks, in both presets, that each window draws on the preset's dialog panel, and that its text meets 4.5:1 against that panel. The ratio is computed from the theme colours.
2. **Keyboard.**
   - Esc closes both windows.
   - The `camera_follow_train` action (F) works while the report has focus. The window forwards it to the same path the 3D view uses.
   - Enter confirms the height dialog: `register_text_enter` on both fields.
3. **The selection tint follows the object, not its index.**
   - When a tile is replaced, the highlight is resolved again by the object's id.
   - When the object is no longer drawn (for example, just hidden), no other object is tinted.
4. **No double import.** `_run_import` sets `_import_running` and disables the buttons before it awaits the overrides. A second activation during that wait sends nothing.
5. **The height dialog keeps its OK button on screen.**
   - The error label gets a minimum width, so the dialog does not grow off screen.
   - A windowed screenshot after an error shows the button.
6. **The Layers menu has no async race.** A request token drops a stale resume. The menu, and every action it offers, carry the source id they were built for.
7. **The report window does not cover the object.**
   - It sits at the right edge of the 3D view, inset 16 px, about 420 px wide.
   - Its height is its content's, capped at 60 % of the view.
   - The view's centre, where a fly-to puts the object, stays clear.
8. **The tests guard the behaviour.** Each of the reviewer's surviving mutants must be killed by a fast unit test, not only by the live test: R1–R6, R11, R12.
   - The unit tests drive the real controls (the buttons, the height dialog, the Hidden objects list) and assert the requests sent through the Session request override.
   - The 10 s wait and the 5 s pin are tested through an injectable clock, not by reading the constants.
9. **The re-import says what it is.**
   - The dialog title is "Re-import “<name>”" and the primary button is "Re-import".
   - "Import as" is locked with the source.
   - The settings help text speaks of a re-import.
   - `begin_reimport` refuses while a run is in flight.
10. **Wording on the card.**
    - "Reset" becomes "Reset height", because it keeps hidden and the note.
    - A note the user wrote shows on the card.
    - The Inspector buttons keep the docked panels' `FOCUS_NONE` convention.
11. **Small items.**
    - Revert the unrelated reformatting of `THINNED_MESSAGE`.
    - Reuse the picker's source-name helper rather than duplicating it.
    - The removed-object pin keeps at least about 6 px of width on screen at the held distance (its width scales with the camera distance; the client sizes a marker, not geometry the backend owns).
    - The per-frame scans stay for now. Note them in the code as O(objects) with no index.

## Part A1 fix round 3 re-review (Sonnet, 2026-12-09): PASS WITH FINDINGS; A1 accepted by the architect

- **The window rule is exact.** Fuzzing gave 0 mismatches over about 101 000 tie-free queries (strips, holes, corner-only and all-nodata grids, infinities).
- **The cost is real and bounded.** The reviewer's own probe gives 0.00 s and +0 MB for one and for six removed 1 500 × 1 500 sheets (round 2: 0.19 s and +137 MB, then 1.09 s and +395 MB), and the whole re-import fell by the same amount.
- **The extremes.** A 100 M-cell grid with a single finite cell in a corner takes 1.43 s and +96 MB. An all-nodata one takes 1.28 s and falls back to the stack's height.
- **The other claims hold.** C7p is killed, and so are R2j, R2m, R2n and R2o. The docs are right, and the LAS path is unchanged.
- **Mutants.** The reviewer ran 45: 36 were killed and 9 survived, 3 of them equivalent.
- **Suites.** The full suite passed, 2 734 green.

**Carried into Part A2** (test and memory items, with no wrong answer in the code):
1. **Pin the window rule's east side and the short grids.** Mirror the constructed west-edge case to the east edge (x = 20 − 9.02). Add a removed grid with 1 to 15 finite cells, and a thin strip grid. These kill W4, W7 and W18.
2. **Keep the window's memory constant.** Keep a running top 16 over row bands instead of collecting every finite cell of the final window. Today a 6 000 × 6 000 grid with a nodata hole of radius 1 500 around its centre costs 0.85 s and +512 MB.
3. **Pin the window's locality.** A test counts the window steps: 2 on a dense grid, and about 11 for an all-nodata 4 096 × 4 096 grid.

## Part B1 re-review after fix round 1 (Sonnet, 2026-12-09): FAIL, and the decisions for fix round 2

The re-review after fix round 1 returned a narrow FAIL.
- **Closed:** theming (5.10:1 at the lowest), Esc and F, the tint by id, the import guard, the menu token, the height dialog, the re-import title and lock, "Reset height" with the note, the pin width, and all 17 claimed mutants.
- **New:** the switch to `AcceptDialog` added one layout blocker.

1. **The report is laid out right at first open.**
   - The cause: autowrap labels with no width report an inflated minimum height on the first pass, and `wrap_controls = false` keeps it. The margin ends up 1 527 px tall in a 380 px window, the Close button covers the list, and lines are clipped.
   - Every autowrap label in both windows gets a minimum width of about 300 px.
   - `LIST_MIN_HEIGHT_PX` drops to about 60.
   - The orphaned block sits in a capped ScrollContainer.
   - The Hidden objects dialog gets the same treatment.
   - A headless test opens each window with a realistic set, waits two frames, and asserts that the margin is no taller than its combined minimum plus 4 px. A second test asserts that an 80-item list scrolls inside the window.
   - Windowed first-open shots, without any resize, in both presets.
2. **The report docks in the free area of the view.**
   - It docks between the docked and floating panels (the shell's `chrome_rects`), never over the Inspector or the ribbon.
   - In Sandbox the 3D view is full-bleed, so `view_rect()` alone is not enough.
   - A test covers each preset's layout.
3. **A locked file re-import offers only files.**
   - "Online source" is hidden.
   - The Source intro and the Import-as note speak of the re-import.
   - A provider re-import is Part B2.
4. **The wiring is tested.** These mutants must be killed by tests:
   - F6: a rebuilt tile tinted by a stale index in `_install`;
   - F8b: Import's button not disabled while the run goes;
   - F12: the report centred instead of placed;
   - F13: the shell not passing the view;
   - F16: the pin not scaling.
5. **Small items.**
   - The height dialog refuses a non-finite value such as `1e999` before range checks.
   - Its note placeholder fits the dialog.
   - Both themes give ItemList a visible focus and cursor style, with at least 3:1 against the list panel.
   - The report opens with focus on its list, not on Close, so a stray Enter does not dismiss it.
   - The linear `_index_of_highlight` scan is accepted for this task.

## Part A2 launch notes (architect, 2026-12-09)

**Base.** Part A2 starts on main with A1 committed. It is backend only: the client side of snapshots and unavailable sources is Part B2.

**Scope**
- **Contract sections:**
  - "Provider snapshots";
  - "Offline open for the other providers (F58)";
  - `SourceSummary.unavailable_reason`;
  - the decision on note 1 (the Overpass endpoint on open and re-import).
- **Acceptance criteria:** Part A 3, 4 and 6.
- **The A1 carry-overs** (the last section of the A1 notes):
  - the window rule's east-side, short-grid and strip tests;
  - a running top 16, so the window's memory is constant;
  - the step-count test.

**Decisions for A2**
1. **What a snapshot holds.** A snapshot provider source embeds exactly the response bodies its `ProviderOrigin` records, with their SHA-256. The provider cache is the source of the bytes at save.
   - Nothing that is not a recorded response goes into the project file.
   - A cache file whose hash differs fails the save, naming the source.
   - The caps of the embedded-file store apply unchanged: closed types, 1 000 files and 4 GiB per source.
2. **Open reads the embedded bodies through the provider's own parser,** the same function a fetch feeds, under the same caps and parse deadlines.
   - An embedded body is untrusted input, exactly like a response.
   - A body that fails its hash or its parse makes the source open unavailable, with a reason that names the body by its index and kind. The reason never includes the body's text or a URL path.
3. **Open never makes a request for a snapshot source.**
   - The test transport raises on any request, and the open must still give the same features, GUIDs and tile blobs.
   - A re-import (`reimport_of`) bypasses the cache for that query and reconciles against the snapshot.
4. **F58 for non-snapshot providers.** Only a connection error, a DNS failure, a timeout or HTTP 5xx falls back to the cache.
   - A 4xx does not: it is the service's answer.
   - The cache resolution makes no request. Every file must match its recorded hash.
   - `unavailable_reason` names the first missing sheet by its sheet id. It contains no path and no URL.
5. **The endpoint.**
   - A re-import of an `osm-overpass` source takes the endpoint from the query the client sends (Part B2 fills it from Settings).
   - The endpoint is never stored, logged or shown beyond scheme and host.
   - The test from the decision on note 1 is binding.
6. **`fetched_at`** is the time of the newest recorded response, in UTC, ISO 8601, to the second.
7. **No new host and no new allow-list entry.** If the work seems to need one, stop and report.

**Security notes for the commit request**
- The project file now carries third-party response bodies. Name the caps and the hash check.
- Open parses them as untrusted input.
- The F58 fallback adds no request.
- The endpoint is redacted to scheme and host.

**Report back:** as the task's "Report back" asks, plus each A1 carry-over with its test name, and a timing of an open of a project holding a 50 MB Overpass snapshot.

## Part B1 re-review after fix round 2 (Sonnet, 2026-12-09): FAIL, and the decisions for fix round 3

The re-review after fix round 2 returned a narrow FAIL.
- **Closed:**
  - first-open layout with no other window open;
  - docking clear of the panels and the ribbon;
  - the locked file re-import, driven end to end;
  - the exponent guard and the placeholder;
  - the list focus style (5.17:1 and 6.10:1);
  - focus on the active list;
  - keyboard use: the Tab order, the arrow keys, and Enter and Esc;
  - the five named mutants.
- **New:** the obstacle logic.

1. **Only docked chrome is an obstacle.**
   - The report docks clear of the panels, the ribbon and the floating panels, and no other window. Dialogs and other windows are not obstacles: the report may overlap the Import dialog on the Result step, and the user closes that dialog.
   - After any shortening, the frame is at least `MIN_SIZE.y` plus the title bar. When that cannot fit beside the chrome, it overlaps the chrome rather than shrinking.
   - The doc comment says what the code does.
   - Tests:
     - `placement_for` with the reviewer's obstacle frames never gives a content height below `MIN_SIZE.y`;
     - a shell test opens the report while the Import dialog is visible, at 1600×900 and 1280×720 in both presets, and asserts its height.
2. **The content fits the window's width.**
   - Minimum widths come from the window's width minus the dialog panel's content margins, read from the theme, and minus the scrollbar width where a scroll container is present. There are no fixed 24 px assumptions.
   - The Hidden objects rows and their scrollbar are inside the window.
   - A test asserts, for both windows and both presets, that the content's right edge is inside the window, and that a visible scrollbar is inside it too.
3. **The smallest supported window fits.**
   - At 1280×680 and 1280×720 the report fits its content in both presets: `_fit_lists` may also shrink the orphan block, down to two lines.
   - When the minimum still does not fit, the cap rises from 60 % to 85 % of the view.
   - Close never covers content.
   - The reviewer's 126-case matrix (window sizes × presets × report shapes, with real chrome rects) becomes a project test, extended with 1280×680 and an open Import dialog.
4. **The surviving mutants are killed:** G3, G7, G8b, G12, G16, G20 and G21.
   - G13: if `margin.offset_bottom = -OK_ROW_RESERVE_PX` has no effect under AcceptDialog, delete it and its constant.
   - G6b, the `is_finite` guard behind the exponent guard, is an accepted equivalent.
5. **Accepted.** At 1280 wide the report covers the centre of the view. It is a movable window, and the status line names F to follow the train. This goes on record for B2's polish pass.

## T-156 Part A2, fix round 1 decisions (architect, 2026-12-09)

Round 0 is done:
- the gis+mcp suite passed apart from one wire-shape test, since fixed;
- all nine mutants are killed;
- the A1 carry-overs are tested;
- the endpoint needed no code;
- no new host.

The worker's points:
- **Its first runs used the main checkout's venv with PYTHONPATH on its own src.** That was valid, but the worktree now has its own venv.
- **It once ran a bare `python3`.** That is a rule break, reported to the user.
- **Its "tension" note shows a defect in the architect's decision 1 and in the contract's "read from the provider cache".** A project opened from its snapshot on a machine with no provider cache could not be saved again.

1. **Contract amendment: where save takes a snapshot's bytes.**
   - A body is taken from the source's embedded files in the open project when they are there, and from the provider cache otherwise.
   - Either way, it is checked against the SHA-256 recorded in the `ProviderOrigin`.
   - Save fails, naming the source, only when neither place has a body with the recorded hash.
   - A re-import replaces the embedded bodies with the fresh fetch.
   - Tests:
     - open a snapshot project with the provider cache gone, save it, and open the result again, with the network disabled;
     - a damaged embedded body with a good cache copy saves the good copy;
     - neither available fails the save, naming the source.
2. **The open order stands as built.**
   - A non-snapshot open tries the service, and falls back to the cache only when the service cannot be reached (F58's wording).
   - An unknown provider id opens unavailable, with the registry's reason.
3. **Suites.** Both backend suites run in full on the final tree: gis+mcp, and gis only in a second venv or with the mcp extra uninstalled from a scratch venv, never the main checkout's. Plus ruff, format, protocol check and golden.
4. **F90 (new): open time.** Opening a project with a 50 MB Overpass snapshot takes about 42 s, and the import about 92 s.
   - This is not a regression from A2: any open of an OSM source parsed the same bytes through the cache before.
   - The reviewer profiles where the time goes (XML read, reconcile, tiles).
   - The likely levers go to the roadmap:
     - a faster bounded reader;
     - a reader-version stamp per source, so an open whose reader is unchanged trusts the stored features and parses nothing.

## Part B1 re-review after fix round 3 (Sonnet, 2026-12-09): PASS WITH FINDINGS, and the decisions for fix round 4

**Closed:**
- the report keeps 188 px beside the open Import dialog in all four windows and presets, after it closes, and after a reopen;
- no horizontal or vertical overflow at 1280 × 720 or 1280 × 680;
- both overlapping windows work by mouse;
- the matrix test is real;
- G3 to G21 are killed.

Fix round 4 closes three should-fix items and the test gaps.

1. **Keyboard focus passes between the stacked windows.**
   - When the report hides while the Import dialog is visible, the Import dialog takes focus.
   - When the Import dialog hides while the report is visible, the report takes focus.
   - The same rule applies to the Hidden objects and height windows over the report.
   - A test with real key events: Esc closes one window, and a second Esc closes the other, in both orders.
2. **The Hidden objects window fits its rows.**
   - After `popup_centered`, wait one frame, size the window again from the laid-out rows, and re-centre once unless the user has moved it.
   - Expected sizes: 160, 160, 185, 263, 380 and 396 px for 1, 2, 3, 5, 8 and 25 rows (the reviewer's measurement).
   - A test asserts the height for 1 and 5 rows after two frames.
   - Remove the first-pass `size` line if it has no effect (mutant A18).
3. **The report's lists show their rows whole.**
   - A list's wanted height adds its panel style's vertical margins.
   - The literals in `test_reimport_windows.gd` follow.
   - A test shows that 3 to 10 items have no scrollbar.
4. **The surviving mutants are killed:**
   - A3 and A5: the orphan block shrinks to two lines before the cap rises, asserted on a case where the difference shows;
   - A9: orphan lines respect the panel's content area;
   - A11c;
   - A13 and A14: a test names the rects `docked_chrome_rects` returns, with the status bar and the visible popover;
   - A30: the 60 px list floor.

   Rename `test_the_report_opens_beside_an_open_import_dialog…` to say it may overlap.
5. **A re-import leaves nothing behind.**
   - When a re-import ends, by Result or by cancel, the dialog clears its chosen files and locked settings. The next normal Import starts empty, and does not offer the re-import's file.
   - The "what was entered is kept" rule applies between normal imports only.
   - Add a test.
6. **Accepted.** At 1280 × 680 in Engineering, an 80-item report with orphans shows two list rows and one orphan line, all scrollable, with Close clear.

## Part A2 review (Sonnet, 2026-12-09): PASS WITH FINDINGS, and the decisions for fix round 2

**The security behaviour held under the reviewer's probes:**
- entity bombs, XXE, truncation, ZIP bombs, path tricks, oversized counts and bad digests are refused;
- a hash or parse failure makes only its source unavailable, and no body text reaches a reason;
- no request is made on a snapshot open;
- F58 falls back on 5xx and unreachable, and never on a 4xx;
- the endpoint never appears beyond scheme and host;
- no host or allow-list changed.

The A1 carry-overs are sound. Three should-fix findings remain.

1. **A source saved before snapshots, or by a newer build, never blocks the project.**
   - **A snapshot source with recorded digests and no embedded bodies** (a project saved at 6a1da2f or earlier):
     - It resolves its bodies from the provider cache by digest, with no request and every hash verified. It then opens available, with the warning "'<name>' was saved before its data was kept in the project; it was read from the download cache and is kept from the next save". The project is marked changed.
     - When the cache lacks them, it opens unavailable with the reason "saved before its data was kept in the project; re-import it to fetch and keep its data".
   - **A source whose provider this build does not know** opens unavailable with the reason "made by a newer version: the provider '<id>' is unknown". It is not treated as a snapshot.
   - **Save never fails the whole project because of a source that is unavailable.** Such a source is written back as it was read: its records, its origin, and any embedded bodies it had, byte for byte. The save gives one warning naming it.
     - The "in neither the project file nor the provider cache" error stays only for an available source. Its message names the remedy (re-import or remove the source).
   - **A re-import whose digests are unchanged carries the earlier embedded bodies forward.** Cache eviction then cannot make the next save fail (the reviewer's R5 probe).
   - **Tests:** a project written by the 6a1da2f code (a fixture built in the test, or a hand-built row set equal to it) for `cuzk-buildings` and `osm-overpass`, with and without the bodies in the cache; an unknown provider id; save then reopen in each case; R5 under cache loss.
2. **The reader is the provider's.**
   - An open of a snapshot source parses its bodies with the reader its provider declares, never the `format_id` stored in the file.
   - A stored `format_id` that differs from the provider's is an unavailable reason ("the project file names another reader for this source"). Test it.
3. **The surviving mutants are killed:** S2, S9, S11, S13, S14, S15, S16, S17 and S17b.
   - Wire open tests for `osm-overpass` and `cuzk-zabaged` snapshots, as for buildings.
   - A suite test of criterion 3: tile blobs byte-equal before save and after reopen, with sockets blocked.
   - The Copernicus `cached()` path gets its own tests (digest and verify).
4. **Nits to fix.**
   - **`fetched_at` is validated:**
     - ASCII digits only (`re.ASCII`);
     - parsed with `datetime.fromisoformat`;
     - UTC;
     - not more than one day in the future.
   - **`fetched_at` is the newest fetch time of the service responses** that fed the snapshot, taken from the provider cache entries at import, not the write time of a derived body. A re-import served from 20-day-old cached pages says so.
   - **Body names match exactly** `body<N>` plus a closed lower-case suffix, in ASCII.
   - **A duplicate-key error** while reading a body goes through the same per-body reason.
   - **Copernicus `unavailable_reason`** names the first tile the import recorded that the cache lacks.
5. **Accepted.**
   - W_growth_x3: the cost changes, not the answer.
   - Reader warnings that quote capped fragments of a body: existing reader behaviour, never in `unavailable_reason`.
6. **To the roadmap, not this round.**
   - **F90:** memoise `osm_xml._classes`, estimated at about 25 % of an open. Opening snapshot sources off the `project.open` critical path is the larger lever.
   - **F91 (new):** the OSM parse has no wall-clock deadline and cannot be cancelled. A crafted 1 GiB body inside the caps could hold an open for about 14 minutes. A parse deadline and a cancellable open, for fetch and open alike.

## Part B1 re-review after fix round 4 (Sonnet, 2026-12-09): PASS WITH FINDINGS; B1 accepted by the architect

**Checked live in both presets, with real key events and the real backend:**
- Esc hands the keyboard to the next window in the stack, verified with four windows open;
- the Hidden objects window settles one frame after it opens: 160, 160, 185, 263, 380 and 396 px for 1, 2, 3, 5, 8 and 25 rows;
- after Show again it is re-centred, unless the user moved it;
- report lists of 1 to 10 items show whole;
- a normal Import after any re-import starts empty.

**Mutants:** 21 of 23 are killed. The two focus-order survivors (three windows open) were killed in fix round 5, which also moved a displaced doc comment back to its function.

**Accepted as they are:**
- at 1280 × 720 Engineering, a 3-item report with many orphans shows two and a half rows and scrolls;
- the Sandbox glass shows the window behind it through a title bar.

**Full-suite failures under load** were backend starts missing the 10 s port wait, each passing alone: F92.

**Merge onto main.** B1 was built on main at `c3d43be` plus A1. The merge onto `acd4fe2` (T-155 C) had three textual conflicts in `context_field.gd` and `context_picker.gd`, where both sides added code, and one semantic one: the T-155 C capture driver tinted by object index, and B1's `set_highlight` takes the object's id. A test's hand-built tile also lacked the `aabb` that T-155 C's tiles carry.

## Part A2 re-review after fix round 2 (Sonnet, 2026-12-09): PASS WITH FINDINGS, and the decisions for fix round 3

**What held:**
- every round-2 claim:
  - legacy sources resolve from the cache or name the re-import;
  - unknown providers are unavailable;
  - an unavailable source saves as read and is never parsed;
  - the reader is the provider's;
  - `fetched_at` is the service's time, and is validated;
  - strict body names;
  - R5 under cache loss;
- the security re-checks: no request on open, F58's status classes, the endpoint shown as scheme and host, and no allow-list change;
- backend: 2 915 passed.

1. **A legacy digest list is bounded, and each cached body is verified once.**
   - **Structural refusal.** A source origin listing more than `MAX_FILES_PER_SOURCE` digests is damaged: the reader refuses the project file with a message naming the source, as it does for more than 1 000 rows. A valid writer cannot produce such a list.
   - **One verify per digest.** Adoption verifies and copies each distinct digest once per open, across all sources: a memo keyed by digest. Rows keep their positions.
   - **Size check before copying.** The sizes of a source's distinct cached bodies are summed from the cache index. If the sum exceeds `MAX_SOURCE_BYTES`, the source is unavailable ("its data in the download cache is larger than a source may hold"), and nothing is copied.
   - **Tests:**
     - 1 001 digests: refused;
     - 1 000 repeats of one digest: one verify and one copy, counted by a spy, and the open succeeds;
     - an oversized sum: unavailable;
     - a tampered cache copy (one byte flipped, same size, same index entry): unavailable with the re-import reason, no request, not dirty.
2. **The surviving mutants are killed.**
   - **N21:** an Overpass re-import served from cached answers reports their fetch time (a test like the WFS one).
   - **N3:** body names out of order are refused.
   - **N6 and N7:** they are a redundant pair, and both checks stay. The tampered-cache test from item 1 covers the behaviour.
3. **Nits to fix.**
   - **`fetched_at` after adoption:** a legacy source adopted from the cache takes `fetched_at` from the cache index, the newest fetch time of the adopted entries, and keeps it after the save.
   - **The stale warning:** the save that keeps an adopted source does not repeat "…kept from the next save".
   - **S14:** remove the dead `if snapshot else` branch in `handlers.py` (~870).
   - **Copernicus:** the unavailable reason no longer names a tile it cannot be sure of. It says how many recorded tiles the cache lacks. It names a tile only when the import recorded that tile.
   - **The unknown provider id** is quoted only when it matches the provider-id form (lower-case ASCII letters, digits and hyphens, at most 64 characters). Otherwise the reason says "an unknown provider".
4. **Accepted.**
   - A source saved as read gains `"fetched_at": null` in its dataset JSON, while its values, bodies and origin are unchanged.
   - Extra suffixes for a reader that decides by content.

**Correction from the worker, accepted.** A legacy origin repeating one digest cannot open available, because the repeated bodies repeat object keys, so the reader refuses the second one. The point of decision 1 is that such an open is quick and bounded, and that holds: one verify and one copy, then the source is unavailable.

## T-156 Part B1 merge check (Sonnet, 2026-12-09): PASS WITH FINDINGS, and the decisions for fix round 6

**The merge onto `acd4fe2` is correct:**
- every file equals git's own three-way merge, apart from the two hand resolutions and the test's `aabb`;
- the T-155 C capture passes its five tint targets in two runs, with p95 at most 3.5 ms;
- the B1 flows work on the merged tree with the real backend: re-import, report, fly-to with the tint on tree rows, canopy and buildings, hide, Show again, and the height override;
- 559 cases in the 18 affected suites pass.

One defect, present in B1 before the merge, must be fixed before the commit.

1. **A selected report row stays legible under the pointer, in both presets.**
   - The report's `ItemList` theme items in `engineering_theme.tres` and `sandbox_theme.tres` define `font_selected_color` and `selected`. The colour `font_hovered_selected_color` and the styles `hovered`, `hovered_selected` and `hovered_selected_focus` fall back to the engine's defaults. In Engineering a double-clicked row is then white text on a white band, and the list looks empty for as long as the pointer rests on it.
   - **The fix:**
     - `font_hovered_selected_color` is the preset's selected text colour;
     - `hovered_selected` and `hovered_selected_focus` are the preset's selected styles;
     - `hovered` is a light preset tint that keeps the normal text legible.
   - **A test:** in both presets, every text and band pair of the list meets 4.5:1. The pairs are normal, hovered, selected, hovered and selected, and selected with focus.
2. **A Removed row clears the selection.**
   - A fly-to from a Removed row shows the pin and holds the camera. Until now it left the previous object's card in the Inspector.
   - It now clears the selection and the highlight, so the Inspector shows no card while the pin marks where the object was.
   - **A test.**
3. **The truncation notice belongs to its tab.**
   - "List truncated at 2 000" shows only on a tab whose list was cut.
   - **A test** with one cut tab and one whole tab.
4. **A doc comment is back on its constant.**
   - In `context_field.gd`, the status-bar sentence's comment sits above `THINNED_MESSAGE` again.
   - `NOT_LOADED_TEXT` gets its own one-line comment.

## T-156 Part A2 re-review after fix round 3 (Sonnet, 2026-12-09): PASS WITH FINDINGS, and the decisions for fix round 4

**What held:**
- the 1 000-digest cap;
- one verify and one copy per distinct digest, across sources;
- the tampered cache copy is unavailable;
- the adopted `fetched_at` is kept;
- the Copernicus count;
- the provider-id form;
- every worker mutant is killed;
- backend 2 923.

Two should-fix findings and test gaps remain.

1. **Work at open is bounded by the bytes a saved file may hold, and a repeated body is parsed once.**
   - **Match the writer.** The legacy size check sums the listed bodies, repeats included, against `MAX_SOURCE_BYTES`, as the writer does when it saves rows. A legacy source is then never more work than a project file the app could have written.
   - **One parse per distinct body.** The source runner inspects and reads each distinct body digest once.
     - A repeated digest whose body yields at least one object is refused at once with the duplicate-key reason it gets today. Identical bytes give identical keys.
     - A repeated body that yields no objects, such as an empty page, is accepted, as today.
     - This applies to every import path, fresh or snapshot.
   - **Tests:**
     - a spy shows one inspect and one parse for n = 20 repeats of a valid body with objects, and the source is unavailable with the duplicate reason;
     - n repeats of an empty body open available;
     - the listed-sum check refuses repeats whose total exceeds the cap, while their distinct sum does not.
   - **Out of scope.** The parse of up to 4 GiB of distinct bodies remains the general cost of any project file. That is F91 (a parse deadline and a cancellable open), not this round.
2. **The save writes only what the open accepts.**
   - Every `fetched_at`, whether it comes from the provider cache index, a fetch or a stored source, goes through the reader's own check (`_fetched_at_ok`) before it is kept. A value that fails, whether naive, malformed or more than a day ahead, becomes null.
   - The writer asserts the same check, so it can never write a time the reader refuses.
   - **Audit.** For every field the reader validates in the tables A2 touches (`source_dataset`, `source_file`, the provider origin), list the check on the write side. Fix any field where the writer can emit a value the reader refuses.
   - **Tests:** a naive, a future and a garbage time in the cache index, both for a fresh import and for legacy adoption. Each saves and reopens, with `fetched_at` null.
3. **The surviving mutants are killed:**
   - **X1:** the newest of several adopted times;
   - **X2:** the listed sum, not the distinct sum;
   - **X8 and X7:** a prefix-valid id such as `abc'x`, and a 65-character id, are not quoted;
   - **X12:** a legacy source with a repeated empty body stays available, and its rows are named in order (`body1…`, `body2…`) and reopen;
   - **X14:** the per-source warnings after a save no longer carry the legacy notice;
   - **X5:** the Copernicus "not in the order" reason.
4. **Nits to fix.**
   - **The Copernicus count** counts occurrences, so recorded [A, A] with one copy cached says "lacks 1 of the 2".
   - **The digest cap** is checked from the stored text's length in `_check_caps` before the list is decoded, as the row caps are.
   - **Re-wrap** `docs/data-contracts/project-file.md:87`.

## T-156 Part B1 check of fix round 6 on the merged tree (Sonnet, 2026-12-09): PASS WITH FINDINGS, and the decisions for fix round 7

**Fix round 6 works in the real flow, in both presets:**
- a double-clicked row under the pointer reads at 12.0:1 in Engineering and 8.0:1 in Sandbox;
- a Removed-row fly-to clears the selection, the tint and the wait, and keeps the pin;
- the truncation notice follows its tab;
- 535 cases in 18 suites pass, and three of the reviewer's mutants are killed.

One defect, present in B1 since the report gained tabs, must be fixed before the commit.

1. **The report fits its tallest tab, and switching tabs never changes the window.**
   - **The defect.** The window was sized for the tab in front when it opened. A report that opens on a short tab and is switched to a long one puts Close over the list and clips the rows and the notice. This happens in the default flow: Added 0, Changed 2 993, Removed 1.
   - **The fix.**
     - The tabs measure all their pages (`use_hidden_tabs_for_min_size`), so the window is fitted once, for the tallest page.
     - While any tab is cut, the notice's line is reserved on every tab, blank where the tab is whole. The window does not jump when the user switches tabs.
     - The docking, the minimum size and the small-window steps of fix rounds 3 and 4 stay as they are, now applied to the tallest page.
   - **A test.** Open a report on a short tab, with one cut tab and one whole tab. Switch through every tab and assert on each:
     - the window keeps its size;
     - the list's bottom is above Close;
     - Close is inside the window;
     - the notice is visible exactly on the cut tab.

     Run it at 1600 × 900 and 1280 × 720, in both presets.
2. **Accepted.** The hovered band is faint (`#f0f5fc` in Engineering), but legible and the weakest of three cues by design.

## Part B2 launch notes (architect, 2026-12-09)

**Base.** Part B2 starts on main `2ad1069` (B1 landed), plus A2's backend as it stands after A2's fix round 4.
- A2's wire contract is final: `SourceSummary.unavailable_reason` and `SourceSummary.fetched_at`.
- If A2's re-review leads to another fix round, the architect relays any change that reaches the wire.

**Scope**
- **The Part B contract items:**
  - Re-import… for provider sources;
  - unavailable sources (F60);
  - the snapshot date.
- **Acceptance criteria:**
  - Part B 3 and 4;
  - Part B 1 for a provider source, through unit tests with a fake `Backend`. No test reaches the network.
- **The B1 note** for the 1280 polish pass (decision 5).
- **F88**, the Data sources popover's sizing (decision 6).

**Decisions for B2**
1. **The provider's server on the wire.** This is a minimal backend edit, the only one B2 makes beyond decision 3.
   - `ImportFormatProviderDTO` gains `server: str`: the scheme and host of the service the provider fetches from, taken from the provider's own allow-listed host.
   - It is `""` for `osm-overpass`, whose server is the user's Settings choice.
   - No host or allow-list entry is added, and nothing else is exposed. Regenerate `docs/protocol/ipc.md`.
2. **Re-import… for a provider source.**
   - **Which rows.** Every source whose origin is a provider gets "Re-import…" in Layers: the context providers and the terrain providers.
   - **The confirmation.** A preset-themed confirmation says "Fetch today's data for '<name>' from <server>?". It also shows a line naming the area as the stored query states it, for example the corridor envelope and its buffer, and the sentence "The project keeps its current data until the new data arrives."
     - The buttons are Fetch and Cancel. Escape cancels.
     - For `osm-overpass`, <server> is the scheme and host of the Overpass server in Settings.
     - If Settings has no valid Overpass server, the confirmation says so and offers "Open Settings…" in place of Fetch.
   - **The query.**
     - The query is the source's stored query, from `source.get` (`origin.query`, canonical JSON). It is parsed as untrusted input: a size cap, and it must be an object.
     - It is sent back unchanged. The only addition is the Overpass endpoint from Settings, which is never logged or stored, and shown only as scheme and host.
     - The client never edits the area.
   - **The run.** The import dialog then runs in re-import mode, as for files in B1, ending in the result, the change report and the status line.
     - A service error (a 4xx, a 5xx or a timeout) shows in the result step with the provider's message, and the source stays as it was.
     - B1's guard against a second import applies.
3. **Unavailable sources (F60).**
   - **The Layers row** of an unavailable source:
     - its text is greyed with the preset's secondary text colour, still at least 4.5:1 on the panel;
     - "unavailable" follows the name;
     - its reason is the row's tooltip;
     - its eye toggle is disabled;
     - Re-import… stays enabled;
     - Changes… follows `source.changes`.
   - **The Inspector's source card** shows the reason in full, so it can be reached without a pointer.
   - **After every re-import** the client reads `project.info` again and replaces the project warnings, so a repaired source's warning is gone.
     - Check where the backend keeps that warning. If it is in the source's own open warnings (`SourceEntry.raised_on_open`), the re-import already drops it.
     - If it is in the project's (`open_warnings`), make the minimal backend change that ties it to the source, and report it. In either case add a backend test: a re-import that repairs an unavailable source drops the warning from `project.info`.
4. **The snapshot date.**
   - A provider source with `fetched_at` shows "<provider> data of <date>" in its Layers row's tooltip and in the Inspector's source card, for example "OSM data of 2026-12-06".
   - The date is the UTC date. The tooltip adds the time with "UTC".
   - A `fetched_at` the client cannot parse shows no date. It is untrusted input.
5. **The 1280 polish.** A fly-to from the report frames its target in the part of the view the report leaves free, not under the report.
   - After a fly-to, at 1280 × 720 and 1600 × 900 in both presets, the target's screen position lies outside the report window and inside the view.
   - The camera hold of B1 is unchanged.
6. **F88.** The Data sources popover is sized after a layout pass, as B1's windows are, and opens with all its entries showing up to the view's share.
   - A test with six entries, in both presets.

**Tests and evidence**
- **Unit tests,** with a fake `Backend`:
  - the provider confirmation, including the Overpass and no-server cases;
  - the query sent unchanged, with the endpoint added only for Overpass;
  - the service-error path;
  - the unavailable row's look, tooltip and toggles;
  - the warning refresh;
  - the date, including a bad `fetched_at`;
  - the fly-to framing;
  - the popover.
- **One real-backend integration test,** with no network: a project holding a provider source saved before A2, with no cache copies, opens with the source greyed out with its reason. The test builds the file through the backend's own writer from the worktree's venv, outside the repository.
- **Windowed shots, viewed:**
  - the confirmation in both presets, an ordinary provider and Overpass;
  - an unavailable source in Layers and in the Inspector;
  - a snapshot date;
  - the fly-to framing at 1280 × 720;
  - the popover.
- **Mutants** for the query passthrough, the endpoint, the greyed row, the warning refresh, the date parse and the framing.

**Security notes for the commit request**
- The client sends back a query it read from the backend, unchanged.
- The Overpass endpoint comes only from Settings, is never logged or stored, and is shown as scheme and host.
- `server` exposes only the provider's existing allow-listed host.
- No new host, and no allow-list change.
