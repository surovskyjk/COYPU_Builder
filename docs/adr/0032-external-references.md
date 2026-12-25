# ADR 0032: External references, the project's folder, and teams

Status: accepted (2026-12-25). It amends ADR 0005 ("Embedded files") and ADR 0014 (document schema 2 becomes 3).

## Context

A project embeds every file it imports, with the reading made from it (T-145, T-181). A project opens anywhere and never changes
behind the user's back. But a survey of one kilometre is some hundred megabytes, a photogrammetric mesh or a point cloud is some
gigabytes, and each save, copy and mail of the project carries them. A team also works on files that others own and update:
the surveyor's ground, the bridge designer's model, the drawings of the utilities.

The user's words: attach terrain, photogrammetry, point clouds, 3D models and drawings like external references, so that the file
stays small; efficient, open, expandable, and practical for teams and for BIM.

## Options compared

| Criterion | Embed all (today) | A ZIP or folder container instead of the database | One database with linked files | A server for the project |
|---|---|---|---|---|
| Size of the project file | grows with every survey | the same, or split into many files | small: designs and records only | small |
| A save | copies all | rewrites the archive | copies the small database | per change |
| Open format | yes, SQLite | yes | yes, SQLite and the files in their own formats | an interface, not a file |
| Undo history, atomic commands | yes | must be built again | yes | must be built again |
| Others' updates | a new import by hand | by replacing a file | seen, shown, and taken on request | live |
| Works without a network | yes | yes | yes | no |
| Verdict | stays, as a choice per source | rejected | **chosen** | later, on top of this |

## Decision

1. **The project file stays one SQLite 3 database** with the schema this repository documents (`docs/data-contracts/project-file.md`). It
   holds what the design is: designs, variants, definitions, history, and one record per source. SQLite is in the public domain, is
   read by every platform, and needs no program of ours.
2. **Each source of files has a storage: `embedded` or `linked`.** A linked source keeps for each file its name, size, SHA-256 and where to
   look for it. The bytes are not in the project, and neither is the reading made from them: that lives in this computer's cache, by
   content and import options, and is made again where it is missing. The records of the objects (ids, keys, hashes) stay in the project, so overrides, links to
   objects and undo work the same.
3. **The default is by size.** A source of up to 10 MB is embedded, a larger one is linked. The import dialog shows the choice, and it can be changed
   at any time, in both directions. An online source stays a query, as before.
4. **A link is never an absolute path in the project** (the privacy rule of T-145 stays). It is one of:
   - a path relative to the project file's folder, with `/` between its parts;
   - a path relative to a **named root** (`survey`, `shared`). Each computer maps the names to its own folders, in the user's settings. So one
     project works from a synchronised folder on one computer and a network drive on another;
   - neither, when the file lies elsewhere: then only this computer's settings know the place, and the app says that others will have to locate it. It offers to
     copy the file to `<project>_files/` beside the project instead.
5. **Content decides, not the date.** On open, and when asked, a link is checked: size and time first, the SHA-256 when either differs from what this
   computer saw last. Its state is `ok`, `changed`, `missing`, `root_unmapped` or `unchecked`. **Changed content is never taken silently** (the rule of T-302): the project keeps showing
   the recorded reading while the cache holds it, marked as out of date, and *Reload* takes the new content as one undoable command with
   its report of added, changed and removed objects. A file that is missing with no cached reading makes the source unavailable, with a reason and *Locate…*, and a
   corridor on that ground is stale.
6. **Every reference carries the fields a common data environment asks for:** a container code, a revision, a state (work in progress, shared, published, archived), a suitability, a discipline, an
   author and a note (the vocabulary of ISO 19650). All are optional, and all go to the manifest and the reports.
7. **Sending a project.** *Pack project…* writes a folder or a ZIP with the project, its linked files under `references/`, and
   `references.json`, a plain list of the references with paths, hashes, coordinate systems and the fields of point 6. *Embed all* makes one self-contained file, as today.
8. **Teams.** One person edits a project file at a time (the lock of ADR 0014 §3). Work is shared by dividing it into files: each discipline owns its project, and the others
   refer to it. **A project may refer to another `.coypub`** as a source of kind `project`: its preferred variant is drawn as context, read-only, with its ids kept. The
   container of ISO 21597 (ICDD) is the planned form for handing over a project with its documents; point 7's list is written so that it can be turned into one.
9. **Schema 3.** `source_file` gains `storage`, `root` and `path`, and `body` may be null; `source_dataset.data` gains `info`. A step from 2 to 3 marks every file as embedded. An older
   build refuses a schema 3 file with its "made by a newer version" sentence. Unknown tables and columns are still ignored on read.

## Consequences

- A project of a tramway with a gigabyte of survey is a few megabytes, and a save takes the time of its designs.
- Undo of an import whose bytes are no longer in the project takes them from the link when its content is still the recorded one, and is refused with a reason otherwise.
- Readers read a linked file in place. Its hash is checked before, and its size and time after, so a file that changes meanwhile is not half read.
- A link can break. The app says so in one place, the References panel, and never guesses a file by its name alone.

## Alternatives rejected

- **A hidden folder of copies per project.** It hides the size instead of avoiding it, and two copies drift apart.
- **Absolute paths in the project.** They break on every other computer and tell others the user's folders.
- **Taking changed files automatically.** Volumes and checks would change without a decision (see T-302).
- **Merging two people's edits of one file.** SQLite has no merge. Dividing by discipline is how BIM teams work already.
