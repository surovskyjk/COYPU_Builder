# T-212 — Price lists, the estimate and the variant comparison (backend)

**Milestone:** P4.M0 Quantities and cost. **Depends on:** T-211 (the records and grouping); T-210 (`Match`).
**ADRs:** 0027 §5 (price lists and the estimate), §7 (comparison), 0016 (definitions), 0014 (variants).
**Estimate:** Part A medium, M, 6–8 h; Part B low, S, 4–6 h.

## Context

D45 asks for quantities by variant and a cost estimate from a unit-price list file. ADR 0027 decides:
- a price list is a definition file, `pricelist/1`, embedded by hash like every definition;
- money is decimal, never float. A line amount is the quantity, as a decimal rounded once, times the unit price,
  rounded half-even to the list's decimals;
- a record is priced by the first item whose `match` holds. A status rule decides what is priced at all;
- what no item matches is listed as unpriced, never dropped.

The comparison of two variants pairs records by `(lineage, code)` rather than by entity id, so that an object
copied into a variant compares with its original (ADR 0014).

## Parts

- **A**: `pricelist/1`, the pricing rules, the estimate and its methods.
- **B**: `quantities.compare`: quantities and amounts of two variants side by side.

## Deliverables

- **A — `backend/packages/design/src/coypu_design/cost/`** (pure):
  - `schema.py` and `pricelist_1.schema.json`;
  - `pricelist.py`: `PriceList`, `PriceItem`, `Adjustment`, `load_pricelist(text)`;
  - `estimate.py`: `estimate(result, pricelist, *, group_by) -> Estimate`;
  - `catalogue/example_prices_eur.yaml` (contract A2).
- **A — `document`:** the active price list per project, by hash in `definition`, as the project setting
  `pricelist.active` (T-210's `project.set_setting`).
- **A — `protocol` and `server`:** `coypu_protocol/messages_cost.py`, `coypu_server/cost_commands.py` and `coypu_server/cost_views.py`; the methods of
  contract A5.
- **B — `coypu_design/quantities/compare.py`**; the method of contract 6 in `messages_quantities.py` and
  `coypu_server/quantity_jobs.py`.
- **Tests:**
  - A: `backend/tests/test_pricelist.py`, `test_estimate.py`, `test_cost_methods.py`;
  - B: `test_quantities_compare.py`.
- **Docs:** `docs/data-contracts/pricelist.md`, new; `quantities.md` gains the comparison (B); the protocol pages.
- **Methods.** Add the feature's tuple to `FEATURE_METHODS` (T-208 D), its server modules (`cost_commands.py` and `cost_views.py`) to T-208 C's map, and every new error sentence to its package's `message_keys` table (ADR 0019; T-184 C's walk checks every module).

## Contract

1. **A — `pricelist/1`.** A file holds:
   - `schema: coypu/pricelist/1`, `name`, `currency` (three upper-case letters), `decimals` (0–4, default 2);
   - `items`: a list of `{code, name, unit, unit_price, match}`:
     - `unit_price` is a decimal **string** (`"125.40"`); a YAML number is refused, `pricelist.price_not_string`;
     - `unit` must have the dimension of the matched records (`m`, `m2`, `m3`, `t`, `pcs`), and the quantity is
       converted into it before pricing;
     - `match` is T-210's `Match` and must carry `quantity`;
   - `adjustments`: an optional list of `{code, name, percent, applies_to}`, applied after the priced lines in file
     order. `applies_to` is `subtotal` (the priced lines) or `running` (the lines and the adjustments before it);
   - `status_rules`: optional, per status: `price` (the default for `new` and `modified`), `skip` (the default
     for `existing`), or `item` with an item code (the default for `to_be_removed` is `skip`; a list may price
     removal with its own item).

   Codes are unique; an unknown item in a status rule is refused, `pricelist.unknown_item`.
2. **A — The example list** opens with a comment that it is synthetic, its prices made up for testing and
   demonstration, and not taken from any published price list. It is in EUR, with round prices, and covers every
   code the built-in measures and starter items produce, except two left unpriced on purpose so that the
   unpriced section is never empty in the scenario demonstrations. Adjustments: 10 % site setup on `subtotal`,
   15 % contingency on `running`.
3. **A — Pricing.** For each record whose status the rules price:
   - the first item in file order whose `match` holds prices it. No match puts it in `unpriced`, with its code,
     dimension and value;
   - the quantity is converted to the item's unit and rounded to 6 decimals once, as a `Decimal` from its
     `repr`;
   - `amount = (quantity × unit_price).quantize(10^-decimals, ROUND_HALF_EVEN)` per **line**. A line is one item
     in one group of `group_by`; records of the same item in the same group are summed (with `math.fsum`) before
     rounding.

   A group's subtotal, and the estimate's total, are sums of rounded line amounts in `Decimal`, so a total is
   always the sum of the lines shown.
4. **A — `Estimate`** (frozen) holds:
   - `currency`, `decimals`, the price list hash;
   - `lines`: group keys, item code, name, unit, quantity, unit price and amount, as decimal strings on the wire;
   - group subtotals, adjustments with their amounts, and the total;
   - `unpriced` and `skipped` counts, by status.
5. **A — Methods.**

   | Method | Kind | Notes |
   |---|---|---|
   | `pricelist.list` | read | The embedded lists, the active one, and the built-in example. |
   | `pricelist.import {path or text}` | mutate | Validates and embeds a list by hash (ADR 0010's read rules for paths). |
   | `pricelist.set_active {hash or null}` | mutate | One history entry. |
   | `estimate.get {variant?, group_by, filters}` | read | Prices the newest `quantities.get` result of the variant with the active list. `stale` passes through; `E_NOT_FOUND` with key `estimate.no_quantities` before any compute. |

6. **B — `quantities.compare {variant_a, variant_b, group_by, filters, with_amounts?}`** (read):
   - pairs records by `(lineage, code)`, summing records of one pair within each variant;
   - per group: the quantity in `a`, in `b`, the difference `b − a`, and with `with_amounts` the amounts from the
     active list and their difference;
   - rows only in `a` or only in `b` show zero for the other side;
   - needs a computed result for both variants; a missing one answers `E_NOT_FOUND`, key
     `quantities.compare_missing {variant}`, and a stale one sets `stale` on the answer.

## Acceptance criteria

1. **A — The list.** The example loads and carries its comment. Refusals, each with its key and line: a numeric
   price, a unit of the wrong dimension, a duplicate code, a missing `quantity` in a match, an unknown status
   item, a currency of two letters.
2. **A — Money is exact.** Prices with `0.005` cases on a half-even boundary round as `Decimal` does (`2.665` → `2.66`,
   `2.675` → `2.68` at two decimals). A seeded random set of 1 000 lines gives a total equal to the `Decimal` sum
   of the line amounts exactly, and no `float` appears in the estimate's money (a test walks it).
3. **A — Status rules.** On a variant with existing, new, modified and to-be-removed track: existing is skipped,
   new and modified are priced, to-be-removed is skipped by default and priced with a removal item when the list
   says so. Counts of `skipped` match.
4. **A — The scenario-1-sized model.** With the example list on Kralupy's design: every built-in code but the
   two left unpriced on purpose is priced; the unpriced section lists exactly those; adjustments compute as
   10 % then 15 % of the running sum; `estimate.get` takes at most 200 ms.
5. **B — Comparison.** Two variants that differ by one moved catenary array, one added turnout and one raised
   VPI: the comparison shows the turnout only in `b`, the mast counts equal, the earthworks volume difference
   equal to the difference of the two variants' totals within 1e-9 relative, and the amount differences equal to
   the difference of the two estimates' lines exactly. A variant against itself is all zero differences.
6. **B — Budget.** `quantities.compare` with two grouping keys at most 1 s on the scenario-1-sized model.
7. **Mutants:**
   - A: rounding per record instead of per line; `ROUND_HALF_UP`; the last matching item taken; existing priced by
     default; an adjustment on `running` computed on the subtotal;
   - B: pairing by entity id instead of lineage; a row only in `a` dropped.

   Each must be killed by a named test.

## Out of scope

- Time-based cost, cash flow, escalation and currency conversion.
- Reports to files (T-213) and the client (T-214).
- Import of price lists from spreadsheets.

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- From `backend/`: `uv sync --extra gis`, then the full backend suite (`uv run pytest`).
- `ruff check` and `ruff format --check` on `. ../tools`, `check_deps.py`, and `gen_protocol_docs.py --check`
  when the protocol changed.
- `tools/make_golden.py` only when the task adds a golden; any other golden change is a finding.

## Report back

Deviations from the contract first, each with its reason; files changed outside the deliverables;
each acceptance criterion with its evidence (a test name or a measured number); the mutant table.
