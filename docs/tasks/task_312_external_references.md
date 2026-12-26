# T-312: External references: a small project file, linked data, and a pack to send

**Milestone:** Phase 4, interoperability. **Depends on:** T-145, T-156, T-181, T-302. **ADR:** 0032 (read it first; it decides what this file does not).
Two workers: **A** the document, the server and the command line; **B** the client and the manual. The wire contract below is binding for both.

## Wire contract (`messages_references.py`)

    ReferenceFileDTO   name, size, sha256, root: str, path: str, state: str, reason_key: str|None
                       # root: "project" | a root's name | "" (only this computer knows the place); path: relative, "/" between parts; "" when root is ""
                       # state: "embedded" | "ok" | "changed" | "missing" | "root_unmapped" | "unchecked"
    ReferenceInfoDTO   code, revision, status, suitability, discipline, author, note   # all str, "" by default; status: ""|"wip"|"shared"|"published"|"archived"
    ReferenceDTO       source_id, name, kind, format_id, storage: "embedded"|"linked"|"online", state (the worst of its files), files, info, bytes, stored_bytes
    ReferenceListResult revision, references, project_bytes, embedded_bytes, roots: tuple[ReferenceRootDTO{name, mapped}]

| Method | Params | Effect |
|---|---|---|
| `reference.list` | - | the list, no disk access beyond what the last check found |
| `reference.check` | `source_ids?`, `job_id?` | looks at the files (a job); answers as `reference.list` and emits the event `reference.changed {source_ids}` when a state changed |
| `reference.set_storage` | `source_id, storage, folder?` | embeds a linked source, or writes an embedded one's files out and links them. `folder` null is `<project stem>_files` beside the project. One command |
| `reference.locate` | `source_id, folder` or `files: {name: path}` | finds the files by content. Other content is refused with `reference.other_content`, naming the file |
| `reference.reload` | `source_id, job_id?` | takes the changed files: a re-import with the recorded settings, with its change report. One command |
| `reference.set_info` | `source_id, info` | one command |
| `reference.roots` / `reference.set_root` | - / `name, folder: str\|None` | this computer's folders for the named roots; answers the roots with their folders (never stored in a project) |
| `project.pack` | `path, form: "folder"\|"zip"\|"single", job_id?` | ADR 0032 point 7; answers the files written and those left out, with reasons |

`import.run` takes `storage: "auto"|"embedded"|"linked"` (default `auto`, 10 MB) and `place: "beside"|"in_place"` (default `in_place`), and `import.inspect` answers `bytes` and
the storage `auto` would choose. Every refusal is keyed (`reference.*`).

## A: document and server

1. Schema 3 and its migration step, codec, change sets, the sweep, open and save, for sources of every kind that has files.
2. Reading in place, the reading cache per computer (its size bounded, the oldest out first), the states of point 5, and what happens on open when a file is changed, missing or its root is unknown. An open never waits for a slow drive: the check
   runs after the open answers, with a time limit per file.
3. The methods above, `project.pack` and `references.json` (schema in `docs/data-contracts/references.md`), and the command line `coypu-builder-backend references list|check|pack <project>`.
4. **Point 8, a project as a reference**, if time is left: source kind `project`, its designs' centre lines and corridor surfaces as context. Cut first.

## B: client

1. **References panel** (Data sources is its present neighbour: extend it or replace it, one place for all sources): name, kind, storage, size, state with a word and a colour, revision and status. Actions: Embed, Link…, Reload, Locate…, Show in folder,
   Details (the fields of point 6). A line on top: size of the project and how much of it is embedded.
2. Import dialog: Embed or Link with the size and the default marked; for a link, where the file lies seen from the project, and the offer to copy it beside the project when it lies elsewhere. The project must be saved for a relative link: say so and offer Save.
3. A quiet notice in the status bar when a reference changed or is missing, with one click to the panel. No dialog on open.
4. Settings: the named roots and their folders. File menu: *Pack project…*.
5. Manual: chapter 3 or 9 and a new short chapter "Working in a team" (en and cs): dividing by discipline, one editor per file, roots, packing, and what the state words mean.

## Invariants

No absolute path, user name or host name in a project file, a pack, a log line that a report quotes, or a wire answer other than `reference.roots`, `reference.locate` and the pack's own target. A name read from a project becomes a path only after the checks of `store.py`, and a relative path that
leaves the project's folder by `..` is allowed only when the user made the link so, never through a symbolic link or a device name; test it with a hostile project file. A schema 2 file opens and saves as schema 3 with nothing lost.

## Acceptance criteria

1. A synthetic LAS file of at least 60 MB (made by the test, slow mark allowed) linked: the saved project is under 1 MB plus its object rows, opens in under 2 s with a warm cache, and gives the same terrain and volumes as when embedded, bit for bit.
2. Embed → link → embed gives the same bytes and the same records. Undo and redo of each command, also after save and reopen.
3. A changed file: the old ground stays, state `changed`; Reload reports the change; undo restores. A missing file with and without cache; a root mapped to another folder; a project moved together with its files.
4. A pack opens on a "computer" with an empty cache and no roots, all states `ok`. `references.json` validates against its documented schema.
5. B: unit tests with a fake backend for each state; one live test import → link → change → reload; a capture of the panel at 1280 × 800 in both languages.

## As built

Part A (document, server, command line). Point 8 (a project as a reference) is cut: a source kind is part of the file format and needs a
layer in the client, so it should have a specification of its own.

- **Where it is.** `coypu_document`: `links.py` (the text of a link and its checks), `link_settings.py` (this computer), `readings.py` (the
  cache), `link_rows.py` (rows and change sets). `coypu_server`: `reference_*.py` and `project_pack.py`. The contract of the link, the
  states, the pack and `references.json` is `docs/data-contracts/references.md`; the storage knows no source kind.
- **A linked source keeps its reading record.** The record names the products by content, and only the products are in this computer's cache.
  So embed, link and embed again give the same rows, and a change of storage touches the file rows alone.
- **A project becomes small although its history names the bytes.** A save leaves out the bytes that a linked file holds with the recorded
  content at that moment (each is read whole for this), in the copy that becomes the file; the session's copy follows only when that is in place. A file that is changed,
  missing or silent gives nothing away. An undo takes the bytes from the link, or is refused and changes nothing.
- **The save rebuilds the file** (SQLite's `VACUUM`) when at least 1 MiB went to a link, and otherwise when a quarter of it is empty.
  Before, a removed source left its space in the file until something else used it.
- **Save As renews the links**, also those the history names.
- **A link with `..`** works on the computer that made it. On another one it is `root_unmapped` until the user locates the file, so a project from somebody
  else cannot make the app look outside its folder. A link that would name a user's folder is never written.
- **The open** looks for files only for a source without a reading here, 2 s in total. Everything else is checked after the reply, 5 s for a
  folder to answer; a drive that did not answer is not asked again in that turn. An undo that brings back unknown files starts the same check.
- **`import.run`** with `auto` keeps a re-imported link a link. `reference.reload` is a re-import with the recorded settings, so its undo
  shows the old ground from the cache; on a computer without that reading it is refused, unless the file has its old content again.
- **One change to the contract:** `reference.set_info` has no `E_BUSY`, since it writes no file.

Synthetic survey of 63.8 MB (2.1 million points), bytes of the saved project:

| Storage | Project file |
|---|---|
| embedded | 100,970,496 |
| linked at import | 106,496 |
| embedded, then linked | 122,880 |

The ground and the corridor's volumes are equal bit for bit. With a warm cache the linked project opens in 0.4 s.

**After the review:**

- `project.pack` replaces a file only with `overwrite` (`--overwrite`), never the session's own project or one that is open anywhere.
  The pack is written beside its target and renamed. The finished project file is rebuilt, since SQLite keeps old text in its gaps.
- A save compares the size and time of each linked file once more just before the rename, and keeps the bytes of one that differs.
- A file that *Link…* writes is flushed to the disk before it gets its name.
- `references.json` is changed behind a guard file. A read error refuses the change, and a damaged file is kept beside a new one.
- Embed and the pack use the bytes the project still holds when the user's file is missing or changed.
- `missing` needs a folder that answers. Anything else is `unchecked` with `reference.root_unreachable` or `reference.unreadable`.
- A hash that passes its time limit goes on and answers the next look; one runs for each file at a time.
- Save As names the linked files that stay in the old folder (`reference.stays_behind`), and the client shows it.

### Part B, the client

Built on 56ca6797, against the wire contract of part A; the code is in `client/addons/coypu_shell/ui/references/`.

- **One place.** `ReferencesUi` is owned by the shell and holds a `ReferenceStore` (the only place that asks and sends), the References
  window, *Pack project…*, the notice of the status bar and the button in the Data sources window. The window lists every source, also the
  embedded and the online ones. The Data sources window stays what it was, the attribution of what is on screen, and leads to the new one.
- **Ways in.** The ribbon (Import: References; File: Pack project…), a source's menu in the Layers panel, its card in the Inspector, the
  Data sources window and the notice. In the compact ribbon of the sandbox style the two buttons are left out: with them a tab would keep
  less than 150 px.
- **Words.** `ReferenceText` holds them all: the state, where a file is, who else sees it, and what to do. A link that names a folder not
  set here says *Folder not set*, one that only another computer knew says *Place not known*. A link that leads outside the project's
  folder, or through another link on the disk, says so.
- **Checks.** The files are looked at when the app's window gets the focus again and on *Check now*; `reference.changed` reads the list
  again. No dialog opens by itself.
- **Reload** opens the change report of the source, as a re-import does, when something changed.
- **Import dialog.** The row *Keep the data* takes the size and the default from `import.inspect`. A link in place is allowed in a project
  that was never saved; the row then says that only this computer will know the place, and offers *Save project*. A re-import keeps the
  storage of its source.
- **Drawings (T-308).** A linked drawing takes its state and its refresh from its reference. The folders kept in the settings under
  `[drawings]` answer only for a drawing without one.
- **Show in folder** of a link that only this computer knows asks `source.get` for the place, since such a link names no folder.
- **Tests.** `ReferenceFake` (`client/tools/capture/`) is the fake backend of the unit tests and of the captures `references_1280` and
  `references_1280_cs`. `test_references_live.gd` runs every command against a real backend, and tests nothing where the backend has no
  `reference.list`.
