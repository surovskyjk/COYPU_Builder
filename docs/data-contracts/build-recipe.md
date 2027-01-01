# Build recipe `coypu/build/1` (T-231 A and B, ADR 0028 §1)

A build recipe is a YAML file that describes a project as a list of commands. The headless CLI
(`coypu-builder-backend build`) runs it through the server's own request path, in process, and writes the
`.coypub` project file it describes. The code is `backend/packages/server/src/coypu_server/recipes/`:
`schema.py` (the schema, the static checks and the methods a recipe may not name), `exports.py` (the export
table), `runner.py` (the build), and `build_1.schema.json` (the schema). The file is read by `coypu_params`
(ADR 0016, see `definition-language.md`).

## The file

```yaml
schema: coypu/build/1
project:
  name: kralupy smoke          # the document's name; the output file keeps its own name
  crs: EPSG:5514
  base_point: auto             # or [e, n, h]
  template: ...                # optional
steps:
  - import.landxml:
      path:
        file: kralupy.xml      # a file beside the recipe
    as: track                  # optional: names the step's reply for later steps
  - design.derive:
      alignment_id: $track     # a symbol: the id the step made
    as: main
    wait: true                 # optional: settle the background work before the next step
exports:
  - landxml:
      path: exported.xml
      design_ids: [$main.design_id]
```

- `schema`, `project` and `steps` are required; no other top-level key is allowed.
- A step is a mapping with exactly one method name (its key) and that method's params. `as` names the step's
  reply and `wait` settles the background work of the document before the next step.
- An export is a mapping with one export kind (see `exports.py`) and its options. A build runs the exports after
  the last step and after the background work settles.

## References

| Reference | Resolves to |
|---|---|
| `$name` | the id the step named `name` made (its reply's `id`, or the first entity it added) |
| `$name.field` | that field of the reply, such as `$main.design_id`; a missing field is `recipe.symbol_no_field` |
| `$name#n` | the `n`-th id (from 0) the step named `name` made, in the order its ids were made; `$name#nx` is the same id in hex form (32 digits). It needs a seeded build (`recipe.symbol_needs_seed` under `--id-seed random`) |
| `$variant/$row` | the copy, in the variant `$variant` made, of the design row `$row`: a variant's copies are named by the two ids (`design_tables.copy_id`). A chain `$a/$b/$c` is the copy in `$a` of the copy of `$c` in `$b` |
| `$base` | the project's Base variant, which the project makes and no step does; a step may not name itself `base` |
| `{file: rel}` | a file beside the recipe. For a parameter named `text` (or ending `_text`) its text; otherwise its absolute path |
| `${COYPU_DATA}/...` | a path in the data folder named by the environment variable `COYPU_DATA`; it must be set |

A symbol must be named by an earlier step (`recipe.symbol_undefined`), and a symbol is named once
(`recipe.symbol_duplicate`). A `{file}` path may not leave the recipe's folder (`recipe.path_outside`), and the file
must exist (`recipe.file_missing`).

## Methods a recipe may not name

`RECIPE_EXCLUDED` in `schema.py` lists each method a recipe refuses, with its reason: the session's control
(`session.hello`, `session.ping`), the job control (`job.cancel`), the project's own file commands
(`project.new`, `project.open`, `project.save`), every method that writes a file (`alignment.envelope`,
`design.export_landxml`, `design.export_csv`, `ifc.export`, `gltf.export`, `review.export_bcf`, `report.export`,
`export.model_dxf`, `checks.export_report`, `project.pack`, `reference.set_root`, `history.export_recipe`; exports go
under `exports`, and a test checks that every method marked `file_write` is here), the history's movement (`history.goto`, `history.undo`, `history.redo`), the view's capture, and the binary reads the client uses.
A refused method is `recipe.method_excluded` with its reason. An unknown method is `recipe.unknown_method`.

## Ids

The ids a build makes come from a seeded id source (`coypu_kernel/ids.py`). Each command's ids are keyed by the
history position at the start of the command, the method and the canonical params, and a per-command counter, so
one recipe with one seed always builds the same ids. The seed is the recipe's text by default, so a copy of the
recipe at another path builds the same ids. `--id-seed SEED` gives the seed; `--id-seed random` turns the seeded
source off, and the ids then differ between builds.

The params of the key are the params the history journal keeps (`coypu_server/id_scope.py`, T-231 B): an import's
`path`, `paths`, `stops_path` and `query`, and every request's `job_id`, are left out. So the app's import of a file
and a recipe's import of the same file at another path make the same ids, and the app's backend, started with
`COYPU_BUILDER_ID_SEED` set, makes the ids the CLI makes from the app's exported recipe with the same seed.

A command that adds no history entry (a refusal, a read, a preview) keeps none of the ids it made, so the next
command at the same position, which makes the same ids when its method and params are the same, finds none of them
taken (F147, `test_i11_backend.py`).

## The output and the exports

The build writes to a scratch folder beside the output, named `.building-<token>` and holding the output's file name,
and replaces the output only when every step and export succeeds. A failed build writes nothing unless
`--keep-partial` is given, in which case the file holds the project as it stood after the last step that succeeded.
The scratch folder is removed in every case. An existing output needs `--force`. The output name must end `.coypub`.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | the build (and every export) is done |
| 1 | a step failed |
| 2 | a usage or file error: an unreadable or invalid recipe, a missing file, an existing output without `--force` |
| 3 | an export's validation failed |

`--json` prints the report (or the failure) as JSON on stdout. Progress lines go to stderr.

## Exports

`EXPORTS` in `exports.py` is the export table: one row for each export kind, with its option type and the function
that runs it. A later export is a row here, and the recipe runner and the CLI's `export` pick it up without code of
their own.

| Kind | Method | Options |
|---|---|---|
| `landxml` | `design.export_landxml` | `path`, `design_ids`, `krovak_tokens` |
| `report` | `report.export` (T-213), after `quantity.compute` | `path`, `format`, `sections`, `group_by`, `compare_with`, `language` |
| `ifc` | `ifc.export`, then `ifc.validate` | `path`, `variant`, `terrain`, `terrain_buffer_m`, `sleepers`, `time`, `validate` (default true) |
| `gltf` | `gltf.export` | `path`, `variant`, `box` (min E, min N, max E, max N), `layers`, `terrain` |
| `bcf` | `review.export_bcf` | `path`, `topics`, `issues`, `include_open_issues` |

An `ifc` export is validated after it is written. A verdict with findings fails the export with
`build.validation_failed` (the count and the first finding's sentence), and the build or the CLI's `export` exits 3.

## The CLI's `export`

```text
coypu-builder-backend export <project.coypub> [--variant ID] [--landxml PATH] [--design ID ...] [--report PATH]
                             [--ifc PATH] [--gltf PATH] [--bcf PATH] [--force] [--json]
```

Each flag is a row's key, so the quantity report is `--report` (the T-231 specification named it `--quantities`).
The command opens the project read-only, unless `--variant` activates a variant, which needs its lock; an export
whose options have a `variant` takes it too. It writes each export named, in the table's order, and exits as the
build does: 0 done, 1 the session failed, 2 a usage or file error, 3 an export failed or its validation found faults.

## `history.export_recipe` (T-231 B, contract 7)

`history.export_recipe {path, overwrite}` writes the applied history (entries 1 to the cursor) as a `build/1`
recipe. It is a file-writing read: `path` is absolute, outside the repository, ends `.yaml` or `.yml`
(`recipe.export_suffix`), and an existing file needs `overwrite` (`recipe.export_exists`). The reply is
`{path, entries, steps, files, literal_ids}`.

- `project` takes the name, the CRS and the base point the project had before its first entry (`base_point: auto`
  when it had none). A project with no CRS is `recipe.no_crs`.
- Each entry is one step with the params the journal stored (an import's without its path and job id). Before an
  entry made in another variant than the one active, a `variant.activate` step activates it.
- A command that read something no step makes, a built corridor, has written what it read into its journal params
  (`commands.JOURNAL_KEY`; T-330): `drainage.from_sections` its `ditches`, `drainage.insert_node` its `placed`. The step
  carries them, so the build needs no corridor. They are no part of the key of the ids (`id_scope.DERIVED_PARAMS`),
  because the app's request did not have them.
- An id an earlier entry created is written as a reference to that entry's step, `$s<seq>` (`$s<seq>#<n>` when the
  entry made several, `$variant/$row` for a variant's copy, `$base` for the Base variant), and that step gets
  `as: s<seq>`. An id no reference can name stays literal and is counted in `literal_ids`: under a random id
  source the order of a step's ids is not known.
- An import's file (its kept text, or the source file's body and its companions) and a definition given as text
  (a YAML text starting `schema: coypu/`) are written beside the recipe as `files/<sha256>.<ext>` and named with
  `{file: …}`. A file the history does not hold is `recipe.file_unavailable`.
- An untracked entry, one no command made (T-166 B1), refuses the export with `recipe.untracked_entry {seq}`.

Built with the app's seed, the recipe gives a project whose canonical dump equals the app's (I11,
`test_export_recipe.py`, `test_i11_backend.py` and the client's `test_i11_headless_equal.gd`).

## The canonical dump (T-231 B, contract 6)

`coypu_document.canonical.dump(project) -> bytes` takes a path or an open connection and writes every table but
`history` as JSON lines `{"table": …, "row": {…}}`, the tables in name order and the rows by their key. Keys are
sorted, floats are written by `repr` (so a last-bit change shows), a text column that holds JSON is parsed and
written with sorted keys, and blob and file bodies are written as their SHA-256. Volatile columns are left out:
the project's `created_at`, `saved_at`, `revision` and `name`, a variant's `created` and the IFC map's
`exported_at`. The project's name is left out because a save sets it from the file's name, which says where the
file was saved, not what was built. Two documents of the same content give the same bytes.

## Known limits

- The ids of a command are keyed by `(position, method, journal params)`. Two identical commands at one position
  (an import of the same file after an undo, say) make the same ids; F147 holds because a command that adds no
  entry keeps none of its ids.
- The project's own id follows from `project.new`'s params, which the journal does not keep; the recipe's
  `project` block gives `{crs}` or `{crs, base_point}`, so a project started from a template or with no CRS does
  not rebuild with its ids.
- `import.coypu` (a group of parts) is not exported: its file is `recipe.file_unavailable`.
