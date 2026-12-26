# ADR 0027 — Quantities and cost: quantity records, the WBS, price lists, the estimate, reports and variant comparison

Status: accepted (2026-12-15). It follows the Phase 2 definition's D2,
D17, D45, D51, D52 and D53, and the user's Phase 4 decision on new dependencies (openpyxl proposed for XLSX).
It builds on ADRs 0013 (jobs, derived data), 0014 (variants, status, stage, `wbs`, definitions), 0016 (definition
files, units), 0018 (sections and volumes), 0020 (junctions), 0022 (items and their quantity rules) and 0024 (IFC
quantity sets read the same records). It amends ADR 0019 for the files the backend writes (§8).

## Context

P4.M0 asks for quantities by WBS, track, station range, variant, status and stage; price lists and a cost
estimate (D45); CSV and XLSX; and a variant comparison. Its exit: totals equal the sum of their parts, and a
variant comparison lists the differences in quantity and cost.

What exists:
- corridor volumes by average end area: cut, fill and topsoil, per region and in total (T-179), with structure
  spans removed (T-195);
- `item/1` declares `quantities`: a map of names to expressions (T-191), for example `steel_length: height`;
- junction solves give rails by role and bearers (T-186); structure layouts give spans, piers, portals, lengths
  (T-195);
- schema 2 has `wbs (id, parent_id, code, name)` and `wbs_id`, `status`, `stage_id`, `variant_id`, `lineage` on
  every entity, but no WBS commands;
- `variant.compare` matches objects across variants by lineage.

Quantities are read by three consumers: the report, the estimate, and the IFC quantity sets (ADR 0024 §8). If
each computed its own, they would disagree.

## Options compared

**Money arithmetic.**

| Criterion | float64 | Decimal, rounded per line | Integer minor units |
|---|---|---|---|
| A total equals the sum of its displayed lines | not always | yes, exactly | yes |
| Prices with fractions of a cent (unit rates) | yes | yes | needs a second scale |
| Readable in code and files | yes | yes | less |
| Verdict | rejected | **chosen** | rejected |

**Where quantity rules live.**

| Criterion | Hard-coded per entity kind | Declared in the definitions (items, sections, families), with built-in measures for what the solvers know | A separate quantity-rule file per project |
|---|---|---|---|
| A user's own item or section brings its own quantities | no | yes | yes, but far from the item |
| Works for solver outputs (junctions, structures, corridors) | yes | yes, as built-in measures | needs the solvers' internals |
| One place per object type | yes | yes | no |
| Verdict | rejected | **chosen** | rejected |

## Decision

### 1. Quantity records are the one source

- A pure engine in `coypu_design.quantities` turns a document view and a variant into **quantity records**:
  `Quantity(entity_id, lineage, code, dimension, value, track_id, s_from, s_to, status, stage_id, wbs_code, mode,
  source)`.
  - `value` is float64 in SI units. `dimension` is one of length, area, volume, mass and count.
  - `track_id`, `s_from` and `s_to` are set when the quantity lies along a track; otherwise null.
  - `source` names the rule that made it (`corridor.volume`, `item:<name>.<quantity>`, …).
- The report, the estimate and the IFC quantity sets read the same records. Nothing else computes quantities.
- The engine runs as a background job, `quantities.compute`, stamped with the history position and the variant (ADR 0013
  §8). Its result is cached by `(variant, history position, WBS template hash, price list hash)`. The history
  position is the one computed runs key theirs by (T-166 B1), so an undo finds the cached result again. The result
  is stale until a new run finishes.

### 2. The built-in measures

| Code | Dimension | From |
|---|---|---|
| `track.length` | length | each track design over its stations |
| `earthworks.cut`, `earthworks.fill`, `earthworks.topsoil` | volume | the corridor volumes per region (T-179), structure spans excluded |
| `layer.<code>.volume` | volume | a section area by code (§3), by average end area; the outline's volume, the sleepers in the ballast included |
| `surface.<code>.area` | area | the corridor surface triangles of a link code |
| `section.<name>` | as declared | a section's own per-length quantities (§3); a count is rounded up to a whole number per region (T-303) |
| `junction.count` | count | one per junction, by family name |
| `junction.rail.<role>.length` | length | the junction's rails by role |
| `junction.bearer.count`, `junction.bearer.length` | count, length | the junction's bearers |
| `layer.ballast.volume` of a junction | volume | the plain beds its range takes from its tracks, and the bed under its bearers beyond them (T-303) |
| `structure.<kind>.length` | length | a bridge, tunnel, culvert or wall |
| `structure.bridge.deck_area`, `structure.bridge.pier.count`, `structure.bridge.pier.height` | area, count, length | the bridge's layout |
| `structure.tunnel.portal.count` | count | the tunnel's layout |
| `structure.wall.face_area` | area | the wall's height along its range |
| `item.<name>.count` | count | one per placed item; for an assembly, one per flattened part |
| `item.<name>.<quantity>` | as declared | the item's `quantities` expressions, with its parameters in scope |

**The measuring rules (amended 2026-12-26, T-322).** Which ground a fill is measured from, and whether a ballast bed holds the
space of its sleepers, differ between contracts, so the user decides, per project (`measure.fill_from`,
`measure.ballast_sleepers`); the defaults are what the table says.
- A code stays one quantity: the rule changes its value, not its name, so a price list, a WBS rule and a comparison need no second
  code, and nothing can be priced twice.
- Every record measured by a rule names it and holds the other value too. So a change of mind costs no new sweep, and a reader of any
  output can tell what a number is.
- Every consumer reads the value of the rule. IFC writes a bed's gross and net volume side by side, for its readers do not see our setting.
- `earthworks.fill.<code>`, a zone of the fill by material, takes the place of `earthworks.fill` where a section has zones.
- Rejected: a code of its own for each way (every price list would have to know both, and a total could hold both), and a factor
  or a deduction the user types (nothing could check it).

A design kind added later declares its measures in this table, or reports nothing.

### 3. Sections declare areas and per-length quantities

`section/1` gains two optional members, so a section file brings its own quantities (additive in the same major
version, ADR 0016 §2):
- `areas`: a list of `{code, points: [point codes in order]}`, each a closed polygon evaluated at every swept
  section; its volume is integrated by average end area as cut and fill are;
- `quantities`: a map of names to expressions with `length` (the region's length) and the section's parameters
  in scope, for example `rail_length: 2 * length` or `sleepers: length / 0.6 m`.

The built-in sections gain both, with round example values.

### 4. Grouping, and why totals equal the sum of their parts

- Records can be grouped by any of: WBS code (at any depth), track, station range, variant, status, stage,
  mode, code. Filters use the same keys.
- **Station ranges** are given as breakpoints on one track. A record along that track is split at the
  breakpoints:
  - by average end area, with the area at a breakpoint interpolated linearly between the two sections around
    it. This split is exact: the two parts of a pair sum to the pair's volume;
  - a per-length quantity in proportion to length, a whole count into whole counts that sum to it;
  - a point quantity (an object, a junction) by its station;
  - a record with no station, or on another track, falls into a "no station" row.
- Every grouping is a partition of the same records. Sums use `math.fsum`. A total is computed from the records,
  not from the subtotals, and a test checks that it equals the sum of the subtotals within 1e-9 relative.
- The status (D51) is reported, never used to drop a record: `existing` and `to_be_removed` quantities are listed
  under their status.

### 5. Price lists and the estimate

- **`pricelist/1`** is a definition file (ADR 0016), embedded by hash. It holds:
  - `schema`, `name`, `currency` (three upper-case letters), `decimals` (0 to 4, 2 by default);
  - `items`: each `{code, name, unit, unit_price, match}`. `unit_price` is a decimal string, never a float; a
    YAML number is refused. `unit` has the dimension of the matched records (`m`, `m2`, `m3`, `t`, `pcs`), and
    the quantity is converted into it before pricing. `match` selects records by quantity code (exact or with a
    trailing `*`), and optionally by mode, item name, IFC class, WBS code prefix and status, and carries the
    quantity code;
  - `adjustments`: each `{code, name, percent, applies_to}`, for example a contingency, applied after the priced
    lines in file order. `applies_to` is `subtotal` (the priced lines) or `running` (the lines and the adjustments
    before it);
  - `status_rules`: optional, per status: `price` (the default for `new` and `modified`), `skip` (the default for
    `existing` and `to_be_removed`), or an item code, so that a list may price a removal with its own item.
- **Matching**: each record takes the first item, in file order, whose `match` fits. The units must agree in
  dimension, checked when the file loads. A record that no item matches is listed as unpriced, with its code,
  dimension and value. It is never dropped, and never priced at zero silently.
- **Money is decimal.** The quantity is converted to the item's unit and rounded once, to 6 decimals, as a
  `Decimal` from its `repr`. A line is one item in one group; the records of one item in one group are summed
  with `math.fsum` before rounding. The line amount is `quantity × unit price`, rounded half-even to the list's
  decimals. A subtotal and the total are the exact sums of the rounded lines, so a total equals the sum of its
  displayed parts to the cent.
- **The estimate** has lines per price item and group (group keys, code, name, unit, quantity, unit price and
  amount), subtotals per group, the adjustments with their amounts, the grand total, and the counts of unpriced
  and skipped records by status.
- **The active list** is one per project. It is stored as the project setting `pricelist.active` (the mechanism
  of T-210), and changed by an undoable command. The shipped example lists are synthetic, with made-up prices,
  and say so in their first line.

### 6. The WBS

- **Commands** for the `wbs` table: `wbs.create`, `wbs.update`, `wbs.move`, `wbs.delete` (refused while an entity
  uses the node, unless reassigned), and `entity.set_wbs`. All undoable.
- **`wbs/1`** is a definition file: a tree of `{code, name, children}` and `rules`, each `{match, wbs}` with the
  same `match` keys as price items. `wbs.apply_template` creates the tree's nodes in one command.
- **The effective WBS** of an entity is its own `wbs_id` when set, else the first rule of the active template
  that matches, else `unassigned`. Quantities group by the effective WBS.
- The shipped template is synthetic: earthworks, track, junctions, structures, overhead line, signalling and
  lineside, stations and platforms, roads and crossings, other.

### 7. Variant comparison

- `quantities.compare {variant_a, variant_b, group_by, filters, with_amounts?}` reads both variants' computed
  results and pairs records by `(lineage, code)`, summing the records of one pair within each variant, so that an
  object copied into a variant compares with its original. Per group it reports the quantity in each variant, the
  difference `b − a`, and with `with_amounts` the amounts from the active list and their difference. A row that is
  on one side only shows zero for the other. A missing result for either variant answers `E_NOT_FOUND` with the key
  `quantities.compare_missing`; a stale one sets `stale` on the answer.
- Aggregates by code and by WBS come from the matched rows, so the comparison's totals equal the difference of the
  two variants' totals.

### 8. Reports: CSV and XLSX

- A new I/O package, `io-reports`, writes the report:
  - **CSV**: one file per section, UTF-8 with a byte-order mark, a comma, a decimal point, RFC 4180 quoting;
  - **XLSX**: one workbook with sheets for the summary (project, variant, revision, the hashes of the rule pack,
    the WBS template and the price list), the records, each grouping asked for, the estimate, the comparison and
    the unpriced. Values, not formulas; amounts as numbers with the currency's format. Through openpyxl
    (MIT), imported lazily behind an `xlsx` extra, approved by the user (P4-D5, P4-D11).
- Exports are deterministic: the workbook's document properties and its zip entries carry a fixed date
  (1980-01-01), never the clock, so a test can compare bytes.
- **Language** (P4-D12): English by default, Czech on request. The Czech report has Czech column labels from a
  keyed table in `io-reports` (the same keys as the English one), and its CSV uses a semicolon and a decimal
  comma, as Czech spreadsheet programs expect. XLSX numbers stay numbers in both. This amends ADR 0019 for the
  files the backend writes: a report's labels come from `io-reports`' keyed table for the request's `language`;
  IPC replies stay untranslated. The values that are words (a dimension, a status, a mode, `pcs`) and the names of the
  workbook's sheets are Czech too (T-315); quantity codes and names stay as they are.
- `report.export` is a method with the `file_write` effect, under ADR 0010's rules. The CLI has the same.

### 9. Budgets

- Quantities for scenario 1's preferred variant: at most 3 s as a job, with the corridor already swept; the
  estimate adds at most 0.5 s.
- A variant comparison of two computed variants: at most 1 s.
- An XLSX report of scenario 1: at most 5 s.

## Alternatives rejected

- **Quantities computed by each consumer.** The report, the estimate and IFC would disagree.
- **Price lists as spreadsheets.** A spreadsheet cannot be embedded by hash with a schema, and it would bring
  formulas. A CSV import into `pricelist/1` can come later.
- **Formulas in the XLSX.** A file written by a library has no computed values until a spreadsheet program
  recalculates it, and some readers never do.
- **Pricing existing objects by default.** An estimate is for what is built or removed.

## Consequences

- `coypu_design` gains `quantities` and `cost` (pure). Decimal arithmetic is in the standard library, and a pure
  package may use it.
- `params` gains area (`m2`), volume (`m3`) and count (`pcs`) units with their dimensions. `kg` and `t` exist.
- Sections gain `areas` and `quantities`; the built-in sections are updated.
- IFC quantity sets (ADR 0024 §8) read these records, so a quantity in the IFC file is the quantity in the
  report.
