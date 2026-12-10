# T-171 — The `params` package: strict YAML, schemas and safe expressions (P2.M3 groundwork)

## Context

ADR 0016 (read it first; it is binding) makes every declarative definition a restricted YAML file with a
declared schema and a small, safe expression language. Section assemblies (P2.M3), junction families (P3.M0),
catalogue items, rule packs (P3.M4) and price lists (P4.M0) all build on this package. It is a leaf: it
depends on no other Builder package (ADR 0012).

## Preconditions

- Base: HEAD `2ad1069`. T-164 is turning `backend/` into a workspace in another worktree. Create this package
  directly as a new workspace member in `backend/packages/params/`, wired into the current
  `backend/pyproject.toml` as a path dependency. Either layout can then adopt it.

## Deliverables

- `backend/packages/params/pyproject.toml`: the distribution `coypu-params`, with dependencies `ruamel.yaml`
  and `jsonschema`.
- `backend/packages/params/src/coypu_params/`:
  - `__init__.py`;
  - `loader.py`: the restricted loader and the round-trip writer;
  - `schema.py`: the schema registry, validation, versions and migration hooks;
  - `expr.py`: the tokenizer, Pratt parser, AST and evaluator;
  - `units.py`: dimensions, SI conversion and unit suffixes;
  - `errors.py`;
  - `schemas/example_section.json`: one example schema, for tests and documentation only.
- `backend/tests/test_params_loader.py`, `test_params_expr.py` and `test_params_units.py` (new).
- `docs/data-contracts/definition-language.md` (new): the format, the expression grammar, units, caps and
  errors, with examples.

## Contract

- `load(text: str, *, source: str) -> Definition`.
  - It refuses every construct ADR 0016 §1 bans, with `DefinitionError(source, line, column, message)`.
  - `Definition` holds `schema` (the kind and major version), the validated data, and the round-trip
    document for writing back.
- `dump(definition) -> str` writes the file back, keeping comments, order and formatting of untouched parts.
  A value changed through `set(path, value)` is written in place.
- `Schema` registry:
  - `register(kind, major, json_schema, migrate_from=None)`;
  - `validate(definition)` raises `DefinitionError` with the JSON pointer and the line of the offending node.
- `Definition.set(path, value)` writes a value in place. It dumps and re-loads internally, and refuses with
  `DefinitionError`, leaving the document unchanged, when the result would not load or would read back
  differently. `/schema` cannot be set. (Amended after the review: there is no separate `PathError`.)
- Expressions:
  - `compile_expr(text) -> Expr`;
  - `Expr.check(scope) -> Dimension`: the static dimension check of ADR 0016 §3, over every branch. It takes
    the scope rather than a mapping of dimensions, because a dimensioned base's exponent is evaluated;
  - `Expr.evaluate(scope: Mapping[str, Quantity]) -> Quantity` and `Expr.test(scope) -> bool`, each running
    `check` first;
  - `Expr.names -> frozenset[str]`, for dependency ordering.
  - The grammar, the whitelist and the caps are ADR 0016 §3.
  - `Quantity` holds a float in SI and a dimension vector.
  - Errors carry the offset in the expression text.
- Units:
  - at least `mm cm m km`, `deg rad gon`, `%`, `‰`, ratios `1:n`, `s min h`, `km/h m/s m/s^2`, `kN`, `t kg g`;
  - a `Unit` holds an exact ratio (numerator, denominator) to SI, applied by division for decimal units;
  - angles are dimensionless (SI): `rad` is 1, and `deg` and `gon` are scale factors;
  - dimension checks on `+`, `-`, comparisons and function arguments;
  - `sqrt` halves dimensions.

## Invariants

- No `eval`, `exec`, `compile` (Python's), `__import__` or attribute access anywhere in the evaluator. A test
  greps the package for them.
- No I/O in the evaluator. The loader takes text, not paths.
- Caps hold for adversarial input: the size, depth and node caps of ADR 0016, with no quadratic blow-ups.
  Test them with generated hostile files: deep nesting, huge flow sequences, long expressions, alias bombs.

## Acceptance criteria

1. **Every banned construct is refused** with its line: anchors, aliases, merge keys, tags, multiple
   documents, non-string keys, YAML 1.1 booleans as values, octal-looking numbers. Valid YAML 1.2 core forms
   load.
2. **Round trip:** load, then dump, gives the identical text for a set of hand-written examples with comments,
   and changing one value changes only that token.
3. **Expressions:**
   - a table of at least 60 cases, both valid and invalid, with exact results;
   - dimension errors;
   - division by zero gives a clear error, not a crash;
   - the caps hold.
   - **Property tests:** random ASTs printed and reparsed give the same value.
4. **Hostile inputs** are refused quickly: an alias bomb, depth 10 000, a file over 1 MiB, a run of more than
   25 000 lines or comments, and an expression over the node cap. A valid file at each cap loads. Every
   timing is asserted against one named generous bound (20 s, for slower CI machines), and the report
   gives the measured times. (Amended after the review: ADR 0016's caps are 1 MiB, 25 000 lines and 25 000
   nodes, depth 32.)
5. **Mutants**, each failing a test:
   - aliases allowed;
   - a whitelisted function swapped;
   - a unit factor wrong (mm as 1e-2);
   - the depth cap removed.

## Out of scope

- Any real schema (section, family, rule pack): later tasks own them.
- The app's forms.
- Embedding in projects (T-166 and after).

## Verification

- The three new test modules.
- Ruff and format.
- No full suite: the architect runs it.
- LF byte checks.

## Report back

- Deviations first.
- The grammar as implemented.
- The case table summary.
- The hostile-input timings.
- The mutant table.
- The files, with the diff stat.
