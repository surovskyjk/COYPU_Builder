# T-157 — Document edits: rename, flag edits, hidden sources, source removal

**Milestone:** P1.M4 · **Depends on:** T-130, T-135, T-137, T-145 · **Blocks:** T-142 (Layers panel), T-143
(Inspector panel)

## Context

The Layers panel (T-142) shows one row per imported source and lets the user hide one or remove it. The
Inspector panel (T-143) lets the user rename an alignment or a source, flag an alignment's vertical profile as
idealised, and set a file source's attribution, licence and surface-model flag. The roadmap's M4 defaults
(2026-11-27) list exactly these edits: "Names, the idealised flag, and a source's attribution, licence and
surface-model flag. Nothing geometric."

Today the backend has no method that changes an imported object after its import. This task adds three:
`source.update`, `source.remove` and `alignment.update`. ADR 0009's addendum of 2026-12-03 states the rules.
Read it first.

The terrain is fused in the backend (ADR 0009 decision 6) and the imagery is composed there, so hiding one
source must happen in the backend. The client cannot leave a source out of a fused tile.

## Preconditions

- `server/session.py`:
  - `SourceEntry` (dataset, payloads, warnings, coverage, resolution_m, available, files, raised_on_open);
  - `AlignmentEntry` (alignment, warnings, profile_idealised);
  - `ProjectState` with `_terrain_fingerprint`, `_imagery_fingerprint`, `invalidate_terrain`,
    `invalidate_imagery`;
  - `TerrainCache` and `ImageryCache`.
- `server/handlers.py`:
  - `handle_source_list` and `handle_source_get`;
  - `_terrain_snapshot`, which leaves out a source with `available` false;
  - `_build_terrain` and `_seam_warnings`, whose warnings quote source names;
  - `_prepare_imagery`, which builds the imagery cache's `layers`, `attributions` and `notices`;
  - `_document_of` (save) and `_reopen_source` / `_unavailable` (open);
  - `mark_dirty`, `UNMARKED_METHODS` and the `project.state` push;
  - `project.store.prune(_used_groups(project))`, which an import calls.
- `domain/terrain_surface.py`: `resolution_band` and `order_sources`, which decide terrain precedence:
  resolution band, then a user's file before a provider, then the newest import first.
- `io/project/coypub.py`: `StoredSource` and `_decode_sources`. The `source_dataset.data` JSON is
  `{"dataset", "warnings", "resolution_m", "clip"}`.
- `io/providers/copernicus.py`: a provider class may declare `surface_model = True`. The import records it.
- `protocol/messages.py`: `SourceSummary`, `AlignmentSummary`, `MethodSpec`, `METHODS`.
- Test patterns to copy:
  - `backend/tests/test_project_sources.py` and `test_terrain_tiles.py` for a project with synthetic
    terrain and imagery sources;
  - `test_project_file.py` for save and open;
  - `test_earthworks.py` for `alignment.ground_profile` and the surface-model flags.
- **Read first:**
  - `docs/adr/0009-context-data-import.md`, the whole file and both addenda;
  - `docs/data-contracts/project-file.md`, sections "Schema, version 1", "Dirty state" and "Sources";
  - `docs/protocol/ipc.md`, sections "Stability tiers" and "Error codes".

## Deliverables

| Path | Action |
|---|---|
| `backend/src/coypu_builder/protocol/messages.py` | the new params, the `SourceSummary` fields, three `MethodSpec`s |
| `backend/src/coypu_builder/server/session.py` | `SourceEntry.shown`, `SourceWarning`, the fingerprints |
| `backend/src/coypu_builder/server/handlers.py` | the three handlers, `source.list`'s order and fields, hidden sources left out, warnings rendered with current names, save and open of `shown` |
| `backend/src/coypu_builder/io/project/coypub.py` | `StoredSource.shown`, written and read |
| `backend/tests/test_document_edits.py` | new: every acceptance criterion below |
| existing backend tests | only where `TerrainCache.warnings` changing type breaks them; list each one |
| `docs/data-contracts/project-file.md` | the `shown` key in `source_dataset.data` |
| `docs/data-contracts/import-framework.md` | a short "Editing a source" section after "Records and identity" |
| `docs/protocol/ipc.md` | regenerated with the project's `gen_protocol_docs` (CI runs it with `--check`) |

## Contract

### Wire

```python
class SourceSummary(msgspec.Struct, frozen=True):
    ...                                    # the existing fields, unchanged and in their order
    shown: bool = True                     # T-157: false while the source is hidden
    resolution_m: float | None = None      # T-157: a terrain source's recorded resolution [m]; None otherwise
    read_only: tuple[str, ...] = ()        # T-157: the fields source.update refuses for this source


class SourceUpdateParams(msgspec.Struct, frozen=True):
    source_id: str
    name: str | None = None                # None = leave as it is
    attribution: str | None = None
    licence: str | None = None
    surface_model: bool | None = None
    shown: bool | None = None


class SourceRemoveParams(msgspec.Struct, frozen=True):
    source_id: str


class SourceRemoveResult(msgspec.Struct, frozen=True):
    source_id: str
    kind: str                              # the removed source's kind: "terrain", "imagery", ...


class AlignmentUpdateParams(msgspec.Struct, frozen=True):
    alignment_id: str
    name: str | None = None
    profile_idealised: bool | None = None
```

| Method | Params | Result | Stability | Mutates | Errors |
|---|---|---|---|---|---|
| `source.update` | `SourceUpdateParams` | `SourceSummary` (as it is now) | experimental | yes | `E_BAD_PARAMS`, `E_NO_SESSION`, `E_NO_PROJECT`, `E_NOT_FOUND` |
| `source.remove` | `SourceRemoveParams` | `SourceRemoveResult` | experimental | yes | the same four |
| `alignment.update` | `AlignmentUpdateParams` | `AlignmentSummary` (as it is now) | experimental | yes | the same four |

Write each `MethodSpec.summary` as one plain paragraph, like the existing ones. It says what changes, what
gives a new terrain or imagery revision, and that the project becomes unsaved. Place the three specs after
`source.get` (the source methods) and after `alignment.envelope` (`alignment.update`).

### Field rules

Check every given field before changing anything. A refused call changes nothing and leaves the project's
dirty flag as it was.

- **Refused characters** in every text field: Unicode categories `Cc`, `Zl` and `Zp`, and the bidi controls
  U+202A to U+202E and U+2066 to U+2069 (review decision 5).
- **`name`** (source and alignment): after `strip()`, 1 to 120 characters, none refused, and at least one
  character that is neither whitespace nor category `Cf`, so a name of zero-width characters is refused
  (review decision 5). The stored value is the stripped text.
- **`attribution`:** after `strip()`, 0 to 500 characters, none refused. Empty is allowed.
- **`licence`:** after `strip()`, 0 to 120 characters, none refused. Empty is allowed.
- **All fields `None`:** `E_BAD_PARAMS`, "nothing to change".
- **Unknown id:** `E_NOT_FOUND`, naming the id, as `source.get` does.
- **`read_only`** of a source, in this order, for the fields that apply:
  - `"attribution"` and `"licence"`, when the source's origin is a `ProviderOrigin`;
  - `"surface_model"`, when the source comes from a provider, or is not a terrain source.

  A given field that is in the source's `read_only` is `E_BAD_PARAMS`, even when its value equals the
  current one. The sentence names the source and the field in words (review decision 6):
  - a provider's field: "'<name>': its attribution comes from its provider and cannot be changed", and
    likewise "licence" and "surface-model flag";
  - a source that is not terrain: "'<name>' is not a terrain source, so it has no surface-model flag".
- **A value equal to the current one** is otherwise accepted. For `shown` and `surface_model` it gives no new
  revision. It still marks the project dirty, as every successful mutating call does.

### Effects

- **`name`, `attribution`, `licence` are metadata.**
  - Replace `entry.dataset` (or `entry.alignment`) on the same entry object, with `dataclasses.replace`. Do
    not replace the entry: the terrain and imagery fingerprints use `id(entry)`.
  - No new terrain or imagery revision, and nothing is rebuilt.
  - `source.list`, `source.get`, `project.get` and `imagery.tiles` (`attributions`) give the new value on
    their next call. When the imagery cache is filled, update its `attributions` entry for that source in
    place.
  - `terrain.tiles.warnings` names the source by its new name (see `SourceWarning`).
- **`shown`** sets `SourceEntry.shown` (new field, default `True`).
  - A terrain source: `project.invalidate_terrain()`, which also gives a new imagery revision through the
    imagery fingerprint.
  - An imagery source: `project.invalidate_imagery()` only. The terrain revision stays.
  - A hidden terrain source is left out of `_terrain_snapshot`, as an unavailable one is. So it is out of the
    display tiles, `source_ids`, the source map, the seam warnings and `alignment.ground_profile`.
  - A hidden imagery source is left out of the imagery `layers`.
  - `imagery.tiles.attributions` and `notices` leave hidden sources out (review decision 3, ADR 0009
    decision 9: a hidden source contributes nothing to the view). Hiding already gives a new imagery
    revision, so the filled cache is never stale.
  - A re-import (`import.run` with `reimport_of`) keeps the source's `shown` (review decision 2).
- **`surface_model`:** replace `entry.dataset` with its `settings.surface_model` changed, then
  `project.invalidate_terrain()`.
- **Fingerprints:**
  - `_terrain_fingerprint` adds `entry.shown` and `entry.dataset.settings.surface_model` to each terrain
    source's tuple;
  - `_imagery_fingerprint` adds `entry.shown` to each imagery source's tuple.

  So a test that sets the flag directly still gets a new revision.
- **`source.remove`:**
  - deletes the entry from `project.sources`;
  - a terrain source gives `invalidate_terrain()`, an imagery source `invalidate_imagery()`, any other kind
    neither;
  - then, when `project.store` exists, it calls `project.store.prune(_used_groups(project))`, as an import
    does. The project file on disk is untouched until the next save, so reopening without saving brings the
    source back.
- **`alignment.update`:**
  - `name` replaces `entry.alignment` with `dataclasses.replace(entry.alignment, name=...)`;
  - `profile_idealised` sets `entry.profile_idealised`;
  - no geometry changes: `alignment.frame_table` and `alignment.track_mesh` give bit-identical results
    before and after.
- **Dirty:** the three methods are `mutates=True`. The dispatcher's existing `mark_dirty` marks the project
  dirty after each success and pushes `project.state`. Do not add a second path.

### `SourceWarning`, so a rename reaches the terrain warnings

```python
@dataclass(frozen=True)
class SourceWarning:           # server/session.py
    template: str              # str.format text: {0}, {1}, ... stand for the names of source_ids, in order
    source_ids: tuple[str, ...]
    built_names: tuple[str, ...] = ()   # the names at build time, for the fallback (round 1, accepted)

    def render(self, names: Mapping[str, str]) -> str:
        """The text with each id's current name; an id missing from `names` keeps its build-time name."""
```

- `TerrainCache.warnings` becomes `tuple[SourceWarning, ...]`.
- `_build_terrain` and `_seam_warnings` produce them: the skip warning has one id and the seam warning two.
- Store the build-time names too, so `render` can fall back.
- `handle_terrain_tiles` renders them with the current names from `project.sources`.
- The wire stays `warnings: tuple[str, ...]` with today's exact text for unchanged names.
- A template must survive a name that holds `{` or `}`. Pass names as `format` arguments, never inside the
  template.

### `source.list`: order and the new fields

`source.list` returns:
1. **Terrain sources, in precedence order.** All of them, hidden and unavailable included. Use the stack's
   key `(resolution_band(entry.resolution_m), from_provider, -recency)`, where `recency` is the import order
   (the index in `project.sources`) and `from_provider` is whether the origin is a `ProviderOrigin`. Use the
   recorded `resolution_m` (`None` is the coarsest band). Share the key with `order_sources` through one small
   function in `domain/terrain_surface.py` (`precedence_key`). Do not copy it.
2. **Imagery sources, in composition order.** A source ranks by the finest `resolution_m` of its payloads'
   layers (`layer_for_payload(...).resolution_m`; it reads no pixels). A source with no payload ranks last.
   The newest import comes first among equals. Hidden imagery sources are included.
3. **Every other kind,** in import order.

Each summary fills `shown`, `resolution_m` (terrain only) and `read_only`.

### The project file

- `StoredSource` gains `shown: bool = True`.
- The writer always writes `"shown": <bool>` into `source_dataset.data`.
- The reader takes `data.get("shown", True)`. A file saved before T-157 has no key and opens with every
  source shown. A value that is not a JSON boolean is refused as damaged, with the existing
  `_damaged(name, "source_dataset", ...)` and the reason "a source's shown flag is not true or false".
- No schema version bump. The project-file contract already says later versions may add keys, and an older
  build that ignores the key shows the source, which loses nothing.
- Save carries every edit: names, attribution, licence, surface model, `shown`, `profile_idealised`, removed
  sources. Open restores them.

## Invariants

- **`domain/` stays pure.** `precedence_key` is plain Python on numbers and booleans.
- **The client never fuses terrain.** Hiding is a backend fact, not a client mask.
- **No geometric edit.** No method here changes a payload, the import settings other than `surface_model`, a
  CRS, a clip or a station.
- **Multi-modal:** `alignment.update` treats every `Mode` alike.
- **Privacy:** test names and sources are synthetic (`"Synthetic cutting"`, `"Fine survey"`). No vendor
  names.
- **No paths that look local** in any file, tests included: no drive letters, even in made-up sample paths.
  Use `tmp_path`, or `/projects/…` for a string that is never opened (the user, 2026-12-02).
- **LF line endings.** Write files with the Edit and Write tools. A Python script that writes a repo file must
  write bytes with `\n`.
- **Scratch:** your scratch files go in `scratchpad/w157/` under the architect's scratchpad directory, which
  the prompt names. Run no script you did not write, and stop no process you did not start.

## Acceptance criteria

Each item is at least one test in `backend/tests/test_document_edits.py`. Each test drives the server through
its dispatcher, as `test_project_sources.py` does, not the handler functions directly.

1. **Rename a source.** It shows in `source.list` and `source.get`.
   - The `terrain.tiles` revision and the `imagery.tiles` revision are the same before and after.
   - With two overlapping terrain sources, a seam warning names the source by its new name.
   - The project is dirty, and a `project.state` event reported it.
   - A name of `"a{0}b}"` renders literally.
2. **Attribution and licence of a file source** show in `source.list`, `source.get` and
   `imagery.tiles.attributions`. Neither revision changes.
3. **A provider source:**
   - `read_only == ("attribution", "licence", "surface_model")`;
   - each of those three fields is `E_BAD_PARAMS`, and so is a call that gives one of them with a valid
     `name`;
   - after such a call the name is unchanged and the project is clean;
   - `name` and `shown` succeed.

   Build the source in `ProjectState` directly with a `ProviderOrigin`. No network.
4. **An imagery file source:** `read_only == ("surface_model",)`, and `surface_model` is `E_BAD_PARAMS`.
5. **Refusals, each with nothing changed and the project clean:**
   - a name that is empty, only spaces, 121 characters long, holds `"\n"` or holds `"\x07"`;
   - an attribution of 501 characters;
   - a licence of 121 characters;
   - all fields `None`;
   - an unknown id (`E_NOT_FOUND`);
   - no project (`E_NO_PROJECT`);
   - 120, 500 and 120 characters are accepted.
6. **Hide a terrain source.** Use a fine source over a coarse one.
   - New terrain and imagery revisions.
   - `source_ids` lacks the hidden source.
   - A tile that it covered now has the coarse source's heights and `source_index`.
   - `alignment.ground_profile` reads the coarse ground there.
   - Shown again: the heights equal the first revision's bit for bit, and `source_ids` is as before.
7. **Hide an imagery source:** a new imagery revision, the same terrain revision, and `imagery.tiles`'
   `source_ids` lack it.
8. **Surface model on a file terrain source:**
   - a new terrain revision;
   - a station that only it covers gets `alignment.ground_profile` flags 1 + 8;
   - switched off again, the flags go.
9. **Same value:** `shown=True` on a shown source, and `surface_model` equal to the current value, give no new
   revision.
10. **Remove:**
    - a terrain source leaves `source.list`, and the terrain revision changes;
    - an imagery source gives a new imagery revision and the same terrain revision;
    - a removed id is `E_NOT_FOUND` on a second remove and on `source.get`;
    - after a file source is removed and the project saved, the file has no `source_dataset` or
      `source_file` row for it.
11. **`alignment.update`:**
    - `name` and `profile_idealised` show in `project.get` and in the returned `AlignmentSummary`;
    - `alignment.frame_table` before and after are bit-identical, blobs included;
    - a heavy-rail and a tram alignment both work.
12. **Save and open** round-trip every edit:
    - names, attribution, licence, `surface_model`, `shown=False`, a removed source, and an alignment's
      name and `profile_idealised`;
    - after open, the hidden terrain source is still out of `source_ids`;
    - a file written without the `shown` key opens with every source shown. Make it by deleting the key
      with `sqlite3` in the test;
    - `"shown": "no"` is refused as damaged.
13. **Order of `source.list`:**
    - three terrain sources: a 1 m file, a 30 m provider, and a 1 m file imported later. The order is the
      later 1 m file, the earlier 1 m file, then the provider;
    - a hidden source keeps its place;
    - imagery follows terrain, finest first;
    - `resolution_m` is filled for terrain and `None` for imagery.
14. **No regressions:**
    - `uv run pytest` is green;
    - `ruff check` and `ruff format --check` pass on `.` and `../tools`;
    - `gen_protocol_docs --check` passes after regenerating;
    - the golden files are unchanged (`git status shared/golden` is clean).

## Out of scope

- **The client:** T-142 and T-143.
- **Undo and redo** (Phase 2). Reopening without saving is the only way back.
- **Re-import, and the reason a source is unavailable** (T-156, F60).
- **Removing or renaming runs, trainsets, stops or alignments' geometry.**
- **Keeping the previous terrain stack,** so that showing a source again is instant. A toggle rebuilds.
- **Opacity per source, and a manual precedence order.** The roadmap keeps precedence automatic.

## Verification

```bash
cd backend
uv run pytest
uv run pytest tests/test_document_edits.py -v
uv run ruff check . ../tools ; uv run ruff format --check . ../tools
```

Regenerate the protocol docs with `uv run python ../tools/gen_protocol_docs.py`, then run it again with
`--check`, as CI does. `git status` must show only the Deliverables, plus any test you list in the Report back.

## Report back

- Any contract deviation first, with its reason.
- The files changed, with every edit outside the Deliverables marked.
- Each acceptance criterion with its test name.
- The full test counts: before and after, passed and skipped.
- The time from a `shown` toggle on the larger synthetic terrain source to the first answered
  `terrain.tile` of the new revision, median of 5. This is measured, not gated.
- A mutation list. For each item below, the one-line removal and the test that fails:
  - the `shown` filter in `_terrain_snapshot`;
  - the `shown` filter in the imagery layers;
  - `invalidate_terrain` on a `shown` change;
  - the `read_only` check;
  - the `Cc` check;
  - the `shown` key in the writer;
  - the `shown` key in the reader;
  - `SourceWarning.render` with current names.

  Restore each one, and show that the tree is back to the final state.

## Review decisions (the architect, 2026-12-03)

Round 1 passed review with findings. The worker's deviations are accepted: `SourceWarning.built_names`; the
ground profile rendering warnings with current names; unpinning a removed provider source's cache file; a
same-value edit marking the project dirty; the edits outside the Deliverables (`precedence_key`, and the tests
the new types and fields break); and the check order in `source.update`. The fix round makes these changes.

1. **An emptied licence survives save and open.** `_reopen_source` rebuilt the dataset from the re-read and
   kept the reader's licence (or "unknown") when the recorded one was empty. Open restores the recorded name,
   attribution and licence exactly, empty strings included. A test saves and opens `licence=""` and
   `attribution=""`.
2. **A re-import keeps `shown`.** `_store_import` built a fresh `SourceEntry`, so a hidden source came back
   shown. When `project.sources` already holds the dataset's id, the new entry takes the old `shown`. A test
   hides a source, re-imports it, and checks it is still hidden and still out of `source_ids`.
3. **Hidden sources leave `imagery.tiles.attributions` and `notices`.** `_prepare_imagery` skips a hidden
   source, as `alignment.ground_profile` already does through the stack. A test hides a terrain and an imagery
   source, checks both are gone from both maps, shows them again and checks they are back. The ADR addendum
   now says so.
4. **`source.list` documents its order and fields.** Its `MethodSpec.summary` states: terrain in precedence
   order, imagery finest first, other kinds in import order; hidden and unavailable sources keep their place;
   and what `shown`, `resolution_m` and `read_only` mean. Regenerate the protocol docs.
5. **Text rules.** The name, attribution and licence refuse categories `Cc`, `Zl` and `Zp` and the bidi
   controls (U+202A–U+202E, U+2066–U+2069). A name needs at least one character that is neither whitespace
   nor `Cf`. Tests: U+2028 inside a name, U+202E, a name of U+200B only, and a name with a zero-width joiner
   between letters, which is accepted.
6. **Read-only refusals say why, in words.** See Field rules. Tests check each sentence.
7. **The unpin on `source.remove` has a test.** Pin the provider source in its `ProviderCache`, hide it and
   check it is still pinned, remove it and check `pinned()` is empty. Fix the autouse fixture's docstring.
8. **`content_snapshot`'s docstring** says that `source.update` and `alignment.update` change entries in place,
   so the dirty-after-failure check cannot see them, and that both handlers therefore check every field before
   the first assignment. Each of the two handlers says the same in one line where it starts to change things.
9. **Tests:** an unavailable source can be hidden and the flag survives save and open; remove the leftover
   assertion at `tests/test_document_edits.py` around line 462 if it can never fail, or say what it guards.

Left as they are:
- An unavailable source's open-time warning keeps the old name inside `source.get.warnings` until the next
  open. It is an open-time message and is not saved.
- `import.run` applies none of these text rules. T-143 sends only changed fields, so an imported name longer
  than 120 characters is refused only if the user edits it.
- A `shown` toggle rebuilds the terrain stack, and a superseded build is not cancelled. T-142 keeps a source's
  eye disabled until the terrain field has listed the new revision.

## Commit hold (the Commits chat, 2026-12-03)

The first commit request was held. `test_document_edits.py` carried its test characters (U+2028, U+2029,
U+202E, U+2066, U+200B, U+2060, U+200D) as literal characters in the source. Bidi controls in source are the
"Trojan Source" pattern, and editors may strip separators silently. The architect converted them to `\u`
escapes, which give the same strings at runtime, and did the same for a literal byte-order mark that
`test_repo_hygiene.py` has held since T-127. Ruff now selects PLE2502. The remaining drive-letter literals in
client tests, and a repo-wide hidden-character test, are F64, planned in T-142.
