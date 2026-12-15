# Build recipe `coypu/build/1` (T-231 A, ADR 0028 §1)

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
| `{file: rel}` | a file beside the recipe. For a parameter named `text` (or ending `_text`) its text; otherwise its absolute path |
| `${COYPU_DATA}/...` | a path in the data folder named by the environment variable `COYPU_DATA`; it must be set |

A symbol must be named by an earlier step (`recipe.symbol_undefined`), and a symbol is named once
(`recipe.symbol_duplicate`). A `{file}` path may not leave the recipe's folder (`recipe.path_outside`), and the file
must exist (`recipe.file_missing`).

## Methods a recipe may not name

`RECIPE_EXCLUDED` in `schema.py` lists each method a recipe refuses, with its reason: the session's control
(`session.hello`, `session.ping`), the job control (`job.cancel`), the project's own file commands
(`project.new`, `project.open`, `project.save`), the exports' file writes (`alignment.envelope`,
`design.export_landxml`, `design.export_csv`; exports go under `exports`), the history's movement
(`history.goto`, `history.undo`, `history.redo`), the view's capture, and the binary reads the client uses.
A refused method is `recipe.method_excluded` with its reason. An unknown method is `recipe.unknown_method`.

## Ids

The ids a build makes come from a seeded id source (`coypu_kernel/ids.py`). Each command's ids are keyed by the
history position at the start of the command, the method and the canonical params, and a per-command counter, so
one recipe with one seed always builds the same ids. The seed is the recipe's text by default, so a copy of the
recipe at another path builds the same ids. `--id-seed SEED` gives the seed; `--id-seed random` turns the seeded
source off, and the ids then differ between builds.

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
that runs it. `landxml` is the first row: `design.export_landxml`, with `path` and `design_ids`. A later export is a
row here, and the recipe runner and the CLI's `export` pick it up without code of their own.

`coypu-builder-backend export <project.coypub> --landxml PATH --design ID` opens the project read-only (unless
`--variant` activates a variant, which needs its lock) and writes the same export.

## Known limit

Within one history position, a group of identical commands keeps the same key `(position, method, params)`, so
the counter alone separates their ids. The contract key does not carry a group ordinal, so a recipe that repeats an
identical command at one position relies on the counter. This is recorded in the T-231 report as a finding.
