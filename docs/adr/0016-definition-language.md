# ADR 0016 — The definition language: strict YAML, a schema, and safe expressions

Status: accepted (2026-12-10). It follows the Phase 2 definition's D5, D11, D21, D22, D24 and D45, and it
answers open question O2 (YAML or TOML), which the architect was asked to decide.

## Context

Sections, assemblies, junction families, catalogue items, rule packs, price lists, templates and drawing
standards are all declarative files (D11). They are edited both in the app's forms and in a text editor, and
both edit the same file (D5). They must never run code. Projects embed every definition they use, by hash
(ADR 0014). Some are user data that never enters the repository, such as national rule packs, real turnout
catalogues and unit prices (D22, D24, D45).

## Options compared

| Criterion | YAML (strict subset) | TOML |
|---|---|---|
| Nested trees (assemblies of subassemblies, families with components) | natural | awkward: `[[a.b.c]]` headers, deep paths |
| Round-trip editing that keeps comments and order | `ruamel.yaml` round-trip mode | `tomlkit` |
| Ambiguity | implicit typing (`no`, `010`), anchors, tags: must be banned | none |
| Safety | unsafe loaders can build objects, so a safe, restricted loader is required | safe by design |
| Familiarity to engineers | high (CI, configs) | medium |
| Reading in the standard library | no | `tomllib` (read only) |

## Decision

1. **The files are YAML 1.2, restricted.** One loader in the `params` package (ADR 0012) reads every
   definition, on `ruamel.yaml` in round-trip mode. It refuses each of the following with a message naming
   the line:
   - anchors, aliases and merge keys;
   - tags (`!…`);
   - multiple documents;
   - non-string keys;
   - a file over 1 MiB, or over 25 000 lines;
   - nesting deeper than 32;
   - over 25 000 nodes;
   - an integer of more than 18 digits, or a float of more than 17 significant digits.

   Booleans are only `true` and `false`, and numbers are only YAML 1.2 core forms: the "Norway" and octal
   traps cannot occur.
   - The size and line caps are checked by a linear pass before the YAML parser runs: the parser is
     quadratic on long comment runs. At the caps a file loads in a few seconds on a laptop, and real
     definitions are hundreds of lines. A kind that needs more (a price list) splits across files.
   - Every failure is a `DefinitionError` with a line and a column. No other exception escapes the loader,
     the writer or the evaluator, and text quoted from the file in a message is cut to 80 characters.
2. **Every file declares its schema and version** in its first key: `schema: coypu/<kind>/<major>`.
   `kind` is lower-case letters, digits, `-` and `_`, starting with a letter (amended 2026-12-15, T-215 A).
   - Each kind has a JSON Schema in `params`, which documents the format.
   - A file is validated before use.
   - A newer major version is refused with a message, and an older one is migrated in memory and kept as it
     is on disk until the user saves it.
   - An older file is first validated against its own version's schema, so errors point at its own lines.
     It is then migrated step by step, with a failing migration reported as a `DefinitionError`, and the
     result is validated against the newest schema.
3. **Expressions are strings in a small language,** parsed by `params`'s own parser into an AST and
   evaluated by a whitelist. Python's `eval` is never used.
   - Allowed:
     - numbers with units: `1500 mm`, `2.5 m`, `1:12`, `3.5 %`, `20 ‰`, `45 deg`;
     - the parameters and named values in scope;
     - `+ - * / ^`, comparisons, `and`, `or`, `not`, and `if … then … else …`;
     - `min`, `max`, `abs`, `sqrt`, `sin`, `cos`, `tan`, `atan2`, `round`, `clamp`, `lerp`;
     - a lookup into a table of the same file.
   - Disallowed: no attribute access, no calls outside the whitelist, no loops, no strings except table
     keys.
   - Caps: 1 000 nodes per expression, and nesting depth 32.
   - Units are checked dimensionally, and values are stored in SI.
   - **Dimensions are checked statically,** before any value is computed: both branches of an `if` must have
     the same dimension, the operands of `+`, `-`, comparisons, `min`, `max`, `clamp` and `round` must
     agree, and every name in every branch must be in scope. A rule that is dimensionally wrong in a branch
     that rarely runs is refused when it is loaded, not on the day the branch runs.
   - **Angles are dimensionless,** as in SI: `rad` is 1, and `deg` and `gon` are scale factors, so
     R · θ is a length. To catch `sin(30)` meant as degrees, a trigonometric argument that is a bare
     number literal is refused ("write 30 deg or 0.52 rad").
   - **Exact unit factors and tolerant comparisons.** Decimal factors are applied as exact ratios
     (700 mm is 700/1000 m, exactly 0.7), and `==`, `!=`, `<=` and `>=` compare with a relative tolerance of
     1e-12, so a value at a limit is at the limit. `round` rounds halves away from zero without the
     `floor(x + 0.5)` error.
   - The exponent of a dimensioned base is at most 16 in magnitude.
4. **One file per definition, with the app as its editor.**
   - The app's forms read and write the same file in round-trip mode, so comments and ordering survive.
   - **The round-trip guarantee:**
     - no comment is ever lost, including a header before `---`;
     - a file the writer wrote dumps back to the identical text;
     - a hand-written file keeps its indentation, its key order, its quoting, its header, `---` and
       directives. It may be normalised once on its first save in the documented ways only: flow spacing
       (`[1,2]` becomes `[1, 2]`), multi-line plain scalars joined, `+5` written as `5`.
     - A value set by a form is checked by dumping and re-loading: if the file would not load back with
       the same value, the change is refused. The `schema` key is never set by a form.
   - A form never writes a value the schema would refuse.
5. **Embedding.** A project stores the exact bytes of each definition it uses, keyed by SHA-256 (ADR 0014).
   - It opens with those bytes, even if the file on disk changed.
   - A newer file on disk is offered as an update, never applied silently.
6. **Shipped content is synthetic or public.** The repository ships:
   - EN default rule packs: facts and limits from public standards, written in our own words;
   - synthetic turnout families;
   - example price lists with made-up prices;
   - a CC0 starter set (D46).

   National packs, real catalogues and real prices stay the user's.

## Alternatives rejected

- **TOML.** Safe and unambiguous, but deep assemblies and families read poorly. The editor would fight the
  format exactly where users edit most.
- **JSON.** No comments, and noisy to hand-edit.
- **Python scripts.** They run code, and the user excluded them (N4).
- **A node-graph language.** Excluded from the MVP (N4).

## Consequences

- `params` depends on `ruamel.yaml` and `jsonschema`, and on nothing else of Builder's.
- Every later feature that reads a definition goes through one loader and one expression evaluator, and so
  inherits the same safety caps and tests.
- The reader is pure Python and takes 40 to 90 ms an item. The items and assemblies a release ships are therefore
  read beforehand (T-288): `tools/gen_prepared_items.py` writes their checked values beside them, by the hash of
  their text. The YAML stays the source, and any other text goes through the loader.
