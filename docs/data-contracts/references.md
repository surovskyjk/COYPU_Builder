# External references

Status: T-312, [ADR 0032](../adr/0032-external-references.md). A source of a project (terrain, imagery, models,
drawings and so on) keeps its files either *embedded* in the project or *linked*. This page describes the link, this
computer's settings, the states of a linked file, and the list `references.json` of a pack. The rows in the
project file are in [project-file.md](project-file.md).

## Storage

- `import.run` takes `storage`: `embedded`, `linked`, or `auto` (the default). `auto` embeds an import of at most
  10 MB (10,000,000 bytes, companion files included) and links a larger one. A re-import of a linked source stays
  linked. `import.inspect` answers the bytes and what `auto` would choose.
- `place` is `in_place` (the default: the file is linked where it is) or `beside`. `beside` copies the files to
  `<project>_files/` beside the saved project first, and links the copies. Where another content has the name
  already, a numbered folder below it is used. Nothing that exists is overwritten.
- The storage belongs to the source, not to its kind, and all files of a source have the same one. A source of an
  online provider has neither: it names its provider's data.
- The reader reads a linked file where it lies, with the companion files beside it. The SHA-256 is taken before
  the read, and the size and time are compared after it: a file that changed meanwhile is refused.

## The link

A link is a root and a path of "/"-separated parts:

| Root | The path starts from | Notes |
|---|---|---|
| `project` | the folder of the project file | may begin with up to 8 `..`; the app writes at most 3, and never one that leads through a drive's own folder or the folder that holds the users' folders |
| a name (`[a-z][a-z0-9_-]{0,39}`, not `project`) | the folder that each computer gives the name | no `..` |
| none | nothing | only the computer that made the link knows the place. The project says so with a null root and path |

A file below the project's folder gets a `project` link, else one below the closest named root, else a `project`
link with `..`, else none. A Save As to another folder writes new `project` links, in the rows and in the history.

A project file is untrusted, so a link becomes a path only after these checks:

- Each part must be a usable name of one component: no separator, drive, stream or control character, no device
  name of any system, and no trailing dot or space.
- A link with `..` is followed only when the user of this computer made it (by import, link, locate, or Save As).
  Until then its state is `root_unmapped` with the reason `reference.link_outside`, and `reference.locate`
  accepts it.
- No part below the root may be a symbolic link or a junction.

A named root without a folder on this computer is no reason to change the link: `reference.locate` then keeps the
file's place in this computer's settings only, and the project is the same for everybody else.

A file with another link, or a link with a missing half, is damaged: the project refuses to open.

## States

| State | Meaning |
|---|---|
| `embedded` | the project holds the bytes |
| `ok` | the linked file has the recorded content |
| `changed` | it has another content, or a file that its reader would read appeared beside it |
| `missing` | the folder answers and the file is not there |
| `root_unmapped` | this computer does not know the place |
| `unchecked` | not looked at yet, its drive did not answer in time, its folder cannot be reached, or it cannot be read now |

- **Content decides.** The size and time are compared with those this computer saw last. When either differs, the
  file is hashed. A touched file with the recorded content is `ok`.
- **An open waits for no drive.** `project.open` answers with the cached readings. The files are looked at after the
  reply, at most 5 s for a folder to answer. `reference.changed` then names the sources with a new state. Only a
  source with no reading on this computer is looked for during the open, for 2 s in total.
- **Changed content is never taken silently.** The project shows the recorded reading. `reference.reload` takes the
  new content as a re-import with a change report, and its undo brings the earlier reading back from the cache.
  For a point cloud and a photogrammetric mesh it also makes the display tiles again, so it runs with an unchanged
  file too; for every other source an unchanged file is refused (`reference.nothing_to_reload`).
- **Missing, with no reading on this computer:** the source is not available and names the reason. Its records
  stay, also through a save.

## Undo and saves

A save leaves out the bytes of a linked file that has the recorded content at that moment, although the history still
names them, so a project shrinks when a source is linked. Each such file is read whole first, and its size and time are
compared once more just before the new project file takes its name. The bytes of a file that is changed, missing or
silent stay in the project, and an embed or a pack uses them when the user's file is gone. An undo that needs bytes that were left out takes them from the link, and is refused with
`reference.undo_needs_file` when no linked place holds the content any more; the project is then as it was.

## This computer

Two things are kept per user and never in a project:

- `references.json` in the config folder: the folder of each named root, the places that no project link can say,
  the links with `..` the user made, and the size, time and SHA-256 last seen of each file. One process at a time
  changes it, behind a guard file. A file that holds no settings is kept as `references.damaged-<id>.json`.
- `readings/` in the cache folder: the stored readings of linked sources, at most 10 GB, the oldest out first. Each
  product is checked against its content id when it is read. Deleting the folder costs a new read, nothing else.

## The pack

`project.pack` writes the project as it is in the session, saved or not:

| Form | Result |
|---|---|
| `folder` | an empty or new folder with `<project>.coypub`, the linked files as `references/<source>/<name>`, and `references.json` |
| `zip` | the same as one ZIP |
| `single` | one `.coypub` with every linked file embedded |

The links of the packed project lead to the packed files, in its history too. A file that is not `ok` is left out
and named in the answer (`left_out`), and its link stays as it was. The pack appears under its name only when it is
whole, and replaces a file only with `overwrite`. The session's own project, and one that is open anywhere, are never
replaced. It holds no absolute path, user or host name of the computer that made it. The link of a file that was left out
can name folders beside the project's, and the history can hold the bytes of embedded sources that were removed.

## `references.json`

UTF-8 JSON, for the systems that receive the pack. `files[].path` is relative to the list, and null for a file that
is embedded or left out. `info` holds the container fields. The schema:

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "coypu-references",
  "type": "object",
  "additionalProperties": false,
  "required": ["format", "version", "created_at", "application", "project", "references"],
  "properties": {
    "format": {"const": "coypu-references"},
    "version": {"const": 1},
    "created_at": {"type": "string"},
    "application": {
      "type": "object",
      "additionalProperties": false,
      "required": ["name", "version"],
      "properties": {"name": {"type": "string"}, "version": {"type": "string"}}
    },
    "project": {
      "type": "object",
      "additionalProperties": false,
      "required": ["id", "name", "file"],
      "properties": {
        "id": {"type": "string"},
        "name": {"type": "string"},
        "file": {"type": "string", "pattern": "^[^/\\\\]+\\.coypub$"}
      }
    },
    "references": {"type": "array", "items": {"$ref": "#/$defs/reference"}}
  },
  "$defs": {
    "reference": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "id", "name", "kind", "format", "storage", "coordinate_system", "licence", "attribution", "info", "files"
      ],
      "properties": {
        "id": {"type": "string"},
        "name": {"type": "string"},
        "kind": {"type": "string"},
        "format": {"type": "string"},
        "storage": {"enum": ["embedded", "linked", "online"]},
        "coordinate_system": {"type": "string"},
        "licence": {"type": "string"},
        "attribution": {"type": "string"},
        "info": {
          "type": "object",
          "additionalProperties": false,
          "required": ["code", "revision", "status", "suitability", "discipline", "author", "note"],
          "properties": {
            "code": {"type": "string", "maxLength": 200},
            "revision": {"type": "string", "maxLength": 200},
            "status": {"enum": ["", "wip", "shared", "published", "archived"]},
            "suitability": {"type": "string", "maxLength": 200},
            "discipline": {"type": "string", "maxLength": 200},
            "author": {"type": "string", "maxLength": 200},
            "note": {"type": "string", "maxLength": 2000}
          }
        },
        "files": {"type": "array", "items": {"$ref": "#/$defs/file"}}
      }
    },
    "file": {
      "type": "object",
      "additionalProperties": false,
      "required": ["name", "size", "sha256", "path"],
      "properties": {
        "name": {"type": "string"},
        "size": {"type": "integer", "minimum": 0},
        "sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        "path": {"type": ["string", "null"], "pattern": "^references/"}
      }
    }
  }
}
```

## Command line

`coypu-builder-backend references list|check|pack <project>` opens the project for reading. `check` exits with 3
when a linked file is not as recorded, and `pack --out <path>` when it left a file out. `--json` prints the answer.
