# T-176 — Four ways to start a design, project templates, and CSV of PIs and VPIs

**Milestone:** P2.M2 Alignment design. **Depends on:** T-171 (params), T-173 (the design service), T-174 (the
client editing addon).
**ADRs:** 0015 (the design model, derivation), 0016 (definition files), 0013 (commands), 0001.

## Context

Phase 2's exit says that a project starts:
- blank;
- from a template;
- from a COYPU file;
- from LandXML.

In every case, the user ends up with an alignment design to edit. The imports already exist (`import.coypu`,
`import.landxml`) and T-173 adds `design.derive`. What is missing:
- one guided entry point;
- templates;
- drawing a new design from nothing;
- CSV import and export of PIs and VPIs, which is how designers exchange a quick alignment with a
  spreadsheet.

## Deliverables

- **Backend:**
  - `coypu_params` (or the package ADR 0012 assigns): the schema `template/1` and its loader.
  - Built-in templates as YAML definition files, shipped as package data: `heavy_rail_single`,
    `heavy_rail_double`, `tram` and `trolleybus`.
  - `design_csv.py` in the io package that ADR 0012 assigns to tabular formats. If none is assigned, use
    `io-landxml`, and say so. It provides `read_pis_csv`, `write_pis_csv`, `read_vpis_csv` and
    `write_vpis_csv`.
  - Protocol methods:
    - `template.list`;
    - `project.new` gains an optional `template`;
    - `design.create_from_points` (item 3);
    - `design.import_csv`, a command;
    - `design.export_csv`, read-only.
  - Tests: `test_templates.py`, `test_design_csv.py` and `test_design_start.py`.
- **Client** (in `coypu_alignment`, plus a `coypu_shell` dialog):
  - the "New project" dialog with the four starts;
  - the "Draw design" tool;
  - CSV import and export entries on the Alignment ribbon tab;
  - their tests.
- `docs/data-contracts/design-csv.md` (new).
- The manual pages, in `en` and `cs`.

## Contract

1. **A template** (`template/1`, a definition file per ADR 0016, loaded through T-171's loader with its caps)
   holds:
   - `name`;
   - `mode`;
   - `crs`, an EPSG code, optional;
   - `gauge_mm`;
   - `cant_base_mm`;
   - `defaults`:
     - the transition kind and length rule, as an expression such as `max(20 m, 0.01 * R)`;
     - the default radius;
     - the vertical radius;
     - the maximum cant;
     - the design speed;
   - `tracks`: 1 or 2. For 2, the track spacing is stored now for P2.M3.

   An expression is checked statically against its units when the template loads. A bad template is refused
   with `source:line:column: message`. `template.list` returns the built-in templates and the user's own,
   from the per-user templates folder. Each entry gives its `name`, `mode`, `source` (`builtin` or `user`)
   and any load error.
2. **`project.new {crs?, base_point?, template?}`.** With a template, the project records which template it
   came from, by name and SHA-256, in ADR 0014's `definition` table. The CRS defaults to the template's.
3. **Drawing a new design: `design.create_from_points {name, points: [(e, n)...], template?}`.**
   - It makes the first and last points the ends and the others PIs.
   - Each PI gets its radius and transitions from the template's defaults, with the transition length rule
     evaluated through T-171.
   - It sets a flat profile at the ground height under each PI, or 0 without terrain, with VPIs at the ends
     only.
   - It is one command. An infeasible result is refused with its sentence. The client keeps the clicked
     points so the user can fix them.
4. **The four starts in the client's New project dialog.** Each ends in edit mode (T-174) on a design:
   - **Blank:** choose a CRS, then the "Draw design" tool opens. Click to place points, double-click or Enter
     to finish, Esc to cancel, Backspace to remove the last point. While drawing, the polygon is the clicked
     points only. No geometry is computed in the client.
   - **Template:** as Blank, with the template's CRS and defaults.
   - **From a COYPU file:** `import.coypu`, then `design.derive` on its alignment.
   - **From LandXML:** `import.landxml`, then `design.derive` on each alignment. With several, the user picks
     which to derive.
   A derivation refusal shows the report, and the imported alignment stays usable for playback.
5. **CSV of PIs** (`docs/data-contracts/design-csv.md`):
   - UTF-8, with or without a BOM; LF or CRLF on read, LF on write. The separator is `,` or `;`, detected from
     the header line.
   - The decimal separator is `.`. A `,` decimal is accepted only with `;` separators, and the file says so in
     a header comment line `# decimal=,`.
   - Header `id,e,n,radius,l_in,l_out,kind_in,kind_out,cant_mm`. Only `e` and `n` are required. Missing
     values take the template's defaults or the design's existing values. `radius` is empty for the end
     points.
   - Křovák coordinates follow `CLAUDE.md`'s token rules. An explicit `order=EN|NE` and the sign are header
     comment options, defaulting to the project CRS's native order.
   - **VPI CSV:** `id,station,height,radius`.
   - **Errors:** each refused line gives `file:line: message`. A file with any refused line changes nothing.
   - **Caps:** 10 MiB and 100 000 lines. Past them, the file is refused at once.
6. **`design.import_csv {design_id?, pis_path?, vpis_path?, keep_chainage?}`.**
   - Without `design_id`, it creates a design.
   - With one, it replaces the PIs or VPIs as one command, with exact undo.
   - Paths follow `project.save`'s path rules.
   - **`design.export_csv {design_id, pis_path?, vpis_path?, order?}`** writes `repr` floats. Reading back
     what was exported gives an identical design (`==`).

## Acceptance criteria

1. **Each of the four starts**, run in a live integration test, ends with a design selected and editable:
   - blank, with 4 clicked points;
   - the `tram` template;
   - the Kralupy `.coypu` fixture;
   - the Kralupy LandXML fixture.
   The Kralupy-derived design re-evaluates within the derivation tolerances.
2. **Templates.**
   - Every built-in template loads and passes its schema.
   - A template with a unit error (a length rule giving a speed) is refused with its line and column.
   - A user template in the per-user folder is listed.
   - A broken user template is listed with its error and does not stop the others.
3. **CSV round trip.**
   - A design exported to CSV and imported into a new design is equal, field by field.
   - The same holds with `;` separators and `,` decimals, with a BOM, and with CRLF.
   - Both Křovák token conventions read to the same (E, N).
4. **CSV refusals**, each with its `file:line`, changing nothing:
   - a non-numeric `e`;
   - a duplicate `id`;
   - a radius on an end point;
   - an unknown transition kind;
   - a negative cant (F98);
   - a file past either cap (refused within 1 s).
5. **Undo.** `design.import_csv` on an existing design, then Ctrl+Z, restores the design exactly.
6. **Drawing.** `design.create_from_points` with points making a 170° turn is refused with the PI named. The
   client's draw tool shows the sentence and keeps the points.
7. **Mutants**, reported in a table:
   - the separator detection always `,`;
   - the Křovák sign ignored on CSV read;
   - the template defaults not applied to a missing `radius`;
   - `repr` replaced with `%.3f` on export.

## Out of scope

- DXF survey and base maps (P2.M2, a later task).
- Variants: T-167.
- Double track geometry: P2.M3, which only stores `tracks` and its spacing here.
- The plan and profile views: T-175.

## Verification

The backend suite; the client suite through `tools/run_client_tests.py`; and a capture of the New project
dialog and of the draw tool mid-draw.
