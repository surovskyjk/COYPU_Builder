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
- **Save.** A snapshot provider source's fetched files are written to `source_file`, read from the provider
  cache and checked against the SHA-256 recorded in its `ProviderOrigin`. A file missing from the cache or
  with a different hash fails the save with a message naming the source.
  - A2's caps apply unchanged: closed types, 1 000 files and 4 GiB per source.
- **Open.** A snapshot source is read from its embedded files. It never fetches on open, so the model is the
  one the user saved, online or not.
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
