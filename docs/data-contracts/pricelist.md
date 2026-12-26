# Price lists and the estimate

ADR 0027 §5, task T-212 Part A. A price list (`coypu/pricelist/1`) prices quantity records (`quantities.md`) by
item. The project embeds the lists it uses as `definition` rows of kind `pricelist`, by the SHA-256 of their text,
and names the active one in the `pricelist.active` project setting. An estimate prices a variant's newest quantity
result with the active list.

## Price list file `coypu/pricelist/1`

| Key | Rule |
|---|---|
| `schema` | `coypu/pricelist/1`, the first key. Another kind or major version is refused (`pricelist.not_a_pricelist`). |
| `name` | text, 1 to 200 characters |
| `description` | optional text |
| `currency` | three upper-case letters (`pricelist.currency`) |
| `decimals` | the places of an amount, 0 to 4; default 2 |
| `items` | a list of `{code, name, unit, unit_price, match}`, at most 4 096 |
| `adjustments` | optional: a list of `{code, name, percent, applies_to}`, at most 64 |
| `status_rules` | optional: per status, `price`, `skip` or `{item: <code>}` |

- `unit_price` is a decimal **text** such as `"125.40"`: up to 15 digits before the point and 8 after it, no sign.
  A YAML number is refused (`pricelist.price_not_string`), and a text of another form too (`pricelist.price_value`).
- `unit` is one of `m`, `m2`, `m3`, `t` and `pcs`: a length, an area, a volume, a mass and a count. A record's
  value (SI) is converted into the unit before it is priced (`t` is 1 000 kg).
- `match` is T-210's match (`wbs.md`, "Match keys") and must carry `quantity` (`pricelist.match_quantity`): the
  record's code, exact or a prefix with a trailing `*`. A match's keys are read from the record's facts, with
  `quantity` the record's code.
- When the built-in measures fix the dimension of the codes a `quantity` names, the item's unit must have one of
  those dimensions (`pricelist.unit_dimension`). `earthworks.*` and `layer.*` are volumes, `surface.*` areas,
  `track.length` and `junction.rail.*` lengths, `*.count` counts, and `structure.*` lengths, areas or counts. A
  section's quantities (`section.*`), an item's own quantities (`item.<name>.<quantity>`) and codes no measure
  produces have their dimension from their declaration, so any unit is accepted for them at load time.
- `percent` is a decimal text or a number, such as `"7.5"` or `15`, and may be negative (`pricelist.percent_value`).
  `applies_to` is `subtotal` (the priced total) or `running` (the priced total and the adjustments before it).
- Item and adjustment codes are unique together (`pricelist.duplicate_code`), and a status rule names an item of
  the list (`pricelist.unknown_item`).
- A refusal of the file carries its line and column, as every definition file's does (`definition-language.md`).

The shipped example is `backend/packages/design/src/coypu_design/cost/catalogue/example_prices_eur.yaml`. It is
synthetic: its prices are round and made up for testing and demonstration, and it names no supplier. It prices
every code the built-in measures and the starter items produce except `surface.slope.area` and
`surface.ditch.area`, which it leaves unpriced on purpose, so that the unpriced section of a demonstration is
never empty. Its adjustments are 10 % site setup on `subtotal` and 15 % contingency on `running`. Its schema is
`backend/packages/design/src/coypu_design/cost/pricelist_1.schema.json`, equal to `PRICELIST_SCHEMA_1` in
`schema.py`.

## Status rules

| Status | Default rule |
|---|---|
| `new` | `price` |
| `modified` | `price` |
| `existing` | `skip` |
| `to_be_removed` | `skip` |

- `skip` counts the record as skipped, by status.
- `price` prices it with the first item, in file order, whose `match` holds and whose unit has the record's
  dimension. A list that prices removal with `price` gives its removal item a `status: to_be_removed` match and
  lists it before the items that would match too.
- `{item: <code>}` prices it with that item alone, when the item's match holds and its unit has the record's
  dimension; otherwise the record is unpriced.
- A record with no status follows the rule of `new`, and is counted under `unassigned`.

## The estimate

`estimate(result, pricelist, *, group_by=(), filters=None) -> Estimate` prices the records of a quantity result
that pass `filters`, by the groups of `group_by` (the keys and filters of `quantities.md`, "Grouping").

- A **line** is one item in one group. Its records' SI values are summed with `math.fsum`, converted into the
  item's unit, and rounded once to 6 decimals as a `Decimal` made from the float's `repr`.
- A line's amount is `(quantity × unit_price).quantize(10^-decimals, ROUND_HALF_EVEN)`.
- A group's subtotal, the priced total and the total are exact `Decimal` sums of the rounded amounts, so each
  equals the sum of the lines it shows. Because a line is rounded once per group, two groupings of the same
  records may differ in their totals by the rounding of their lines.
- The adjustments follow the priced total in file order. Each amount is its percent of its base, rounded as a
  line is; the total is the priced total and every adjustment.
- A record that should be priced and that no item prices is **unpriced**: it is listed by `(code, dimension)`
  with its summed value and its count, and counted by status. It is never priced at zero.
- A **zone of a fill** (`earthworks.fill.<code>`, T-322) is priced by the first item that names it closer than the fill, else by
  the item of `earthworks.fill`. So cutting a fill into zones never changes a total. The line then holds those codes in `as_fill`, and the
  panel and the report say "priced as fill".

`Estimate` (frozen) holds `currency`, `decimals`, `pricelist_hash`, `keys`, `lines` (labels, item code, name,
unit, quantity, unit price, amount, record count), `subtotals`, `priced_total`, `adjustments` (code, name,
percent, applies-to, base, amount), `total`, `unpriced`, `unpriced_counts` and `skipped`. No float is held in it:
every quantity, price and amount is a `Decimal`.

## Methods

| Method | Kind | Notes |
|---|---|---|
| `pricelist.list` | read | The lists the project embeds (by name, then hash), the active hash, and the built-in examples. |
| `pricelist.import {path or text}` | command | Validates a list and embeds it by its hash; `added` is false when the project held it. |
| `pricelist.set_active {hash or null}` | command | One history entry. A built-in example is embedded in the same entry. |
| `estimate.get {variant?, group_by, filters}` | read | The newest held quantity result of the variant, priced with the active list. |

- `pricelist.import` takes exactly one of `path` and `text` (`pricelist.import_one_of`). A path follows ADR 0010's
  read rules: it is absolute (`pricelist.path_not_absolute`) and names a file (`pricelist.no_file`, not found) of
  at most 1 MiB (`pricelist.too_large`) of UTF-8 text (`pricelist.not_text`). A refusal of a value carries the
  loader's key with `line` and `column` among its args; any other refusal of the file is `pricelist.definition`.
- `pricelist.set_active` refuses a hash that is neither embedded nor a built-in example (`pricelist.unknown`, not
  found). `project.set_setting {key: "pricelist.active"}` takes only a list the project embeds.
- `estimate.get` refuses a variant that holds no quantity result with `E_NOT_FOUND` and `estimate.no_quantities`,
  before it looks for a list. With no active list it answers `E_NOT_FOUND` and `pricelist.none_active`. `stale`
  passes through from the quantity result (`quantities.get`). On the wire every quantity, price, percent and
  amount is a decimal text, such as `"1250.40"`.

The active list is the project setting `pricelist.active`: the SHA-256 (64 lowercase hex) of a `pricelist`
definition the project holds (`wbs.md`, "Project settings"). The lists and the setting are saved in the project
file and survive a reopen. The comparison of two variants, with or without amounts, is in `quantities.md`.

## Budgets

`estimate.get` at most 200 ms on the Kralupy model at scenario-1 size. `tests/test_estimate.py` holds it to
100 ms, so the read runs on the event loop (ADR 0003's addendum).

## Keys

The file's refusals are keyed in `coypu_design/message_keys.py` (`pricelist.not_a_pricelist`,
`pricelist.currency`, `pricelist.price_not_string`, `pricelist.price_value`, `pricelist.percent_value`,
`pricelist.duplicate_code`, `pricelist.match_quantity`, `pricelist.unit_dimension`, `pricelist.unknown_item`); the
methods' in `coypu_server/message_keys.py`.

Code: `backend/packages/design/src/coypu_design/cost/`, `backend/packages/server/src/coypu_server/cost_commands.py`,
`cost_views.py`, `backend/packages/protocol/src/coypu_protocol/messages_cost.py`.
