# Work breakdown structure (WBS)

ADR 0027 §6, task T-210. The project holds a tree of WBS nodes and the design rows point at a node with `wbs_id`.
A template (`coypu/wbs/1`) supplies the tree and the rules that place rows in it. The project keeps the template it
applied as a `definition` row and names it in the `wbs.active` project setting.

## Template file `coypu/wbs/1`

| Key | Rule |
|---|---|
| `schema` | `coypu/wbs/1`, the first key. Another kind or major version is refused (`wbs.not_a_template`). |
| `name` | text, 1 to 200 characters, no control characters |
| `nodes` | a tree of `{code, name, children}`; `children` is optional |
| `rules` | a list of `{match, wbs}`; `wbs` names a code of `nodes` |

- A code matches `^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$`. A child's code starts with its parent's code and a dot
  (`wbs.code_outside_parent`). A code appears once in the tree (`wbs.duplicate_code`).
- A rule names a code of the tree (`wbs.unknown_code`). A rule's `match` does not take `quantity`
  (`wbs.match_quantity`).
- The shipped example is `backend/packages/design/src/coypu_design/wbs/catalogue/example_wbs.yaml` (synthetic, 13
  nodes, 25 rules). Its schema is `backend/packages/design/src/coypu_design/wbs/wbs_1.schema.json`, which is equal to
  `WBS_SCHEMA_1` in `schema.py`.

### Match keys

A rule's `match` gives any of these keys; every given key must hold.

| Key | Holds when the subject's fact |
|---|---|
| `kind` | is one of the given values (a text or a list) |
| `item` | is the name of the object's item; a trailing `*` makes it a prefix |
| `ifc_class` | is the IFC class the item's definition states (exact) |
| `mode` | is one of the alignment design's modes (`MODES`) |
| `status` | is one of the row's statuses (`STATUSES`) |
| `structure_kind` | is the structure family's kind: `bridge`, `tunnel`, `culvert` or `wall` |
| `track_type` | names it among the sleeper, fastening and rail types of a section's quantity (T-279); a trailing `*` makes it a prefix. Only the records `section.*` have the fact, so it is a price item's key |

A missing fact fails the key that names it. Unknown keys and values of the wrong form are refused by the schema or
by `wbs.unknown_match_key` / `wbs.match_value`.

## Effective WBS

`wbs.effective {ids}` answers each design row's node as `{id, code, why}`:

1. The row's own `wbs_id`, when it names a node: `why` is `explicit`.
2. Otherwise, for an object the generator's `wbs_id`, and for a junction's leg the junction's `wbs_id`, when it names a
   node: `explicit`.
3. Otherwise the first rule in file order whose code is in the tree and whose match holds: `why` is `rule <index>`
   (0-based). A rule whose node is missing is skipped.
4. Otherwise `code` is null and `why` is `unassigned`.

An explicit node always wins over every rule. A rule before an explicit node never does.

## Variants

The tree is shared by all variants: its nodes are project-level and a variant copy does not copy them. A design row's
`wbs_id` is copied with the row when a variant is created, so the copy names the same node. `variant.compare` does not
report the tree; a row whose `wbs_id` differs between two variants is reported as a changed `wbs_id` field, like any
other column of the row.

## Natural order

`wbs.list` returns the nodes in natural order of their codes: digit runs compare by value, so `3.2` precedes `3.10`,
and a parent precedes its children. `natural_key` in `coypu_design/wbs/template.py` is the order.

## Methods

| Method | Kind | Effect |
|---|---|---|
| `wbs.list` | read | the nodes with their `explicit` counts (design rows of the active variant), the active template's name and hash |
| `wbs.effective` | read | the effective code of each design row |
| `wbs.create` | command | adds a node; the code must start with the parent's code and a dot, and be unused |
| `wbs.update` | command | renames a node; a new code renames its descendants' prefixes |
| `wbs.move` | command | moves a node and its subtree under a new parent with a new code; refused under its own descendant |
| `wbs.delete` | command | removes a node and its subtree; refused with `wbs.in_use` (count) while design rows of any variant use it, unless `reassign_to` names a node outside the subtree |
| `wbs.apply_template` | command | takes `text` or `hash` (exactly one); embeds the definition by its hash, sets `wbs.active`, and creates the template's nodes whose codes the project lacks |
| `entity.set_wbs` | command | sets `wbs_id` on design rows (null clears it); other rows are refused as not found |
| `project.set_setting` | command | sets or removes (`value` null) one project setting; `also` holds further ones, key to value, in the same undo step |

Every command is undoable (ADR 0013): its row groups are `("wbs", id)`, `("entity", id)`, `("definition", sha)` and
`("setting", key)`.

## Project settings

The `project_setting` table (`key TEXT PRIMARY KEY, value TEXT NOT NULL`) holds the settings. It is not part of the
schema-2 `SCHEMA`: the table is created with the first setting written and dropped when the last one is removed, so a
file that holds no setting opens and saves as it did before T-210.

| Key | Value |
|---|---|
| `wbs.active` | the SHA-256 (64 lowercase hex) of a `wbs` definition the project holds |
| `pricelist.active` | the SHA-256 (64 lowercase hex) of a `pricelist` definition the project holds (T-212, `pricelist.md`) |
| `measure.fill_from`, `measure.ballast_sleepers` | a measuring rule's value (T-322, `quantities.md`); without the row, the rule's default |

An unknown key is refused (`setting.unknown_key`); a value of the wrong form is refused (`setting.bad_value`).

## Keys

Refusals carry the keys in `coypu_server/message_keys.py` and `coypu_document/message_keys.py`; the template's keys
are in `coypu_design/message_keys.py` (`wbs.not_a_template`, `wbs.duplicate_code`, `wbs.code_outside_parent`,
`wbs.unknown_code`, `wbs.match_quantity`, `wbs.unknown_match_key`, `wbs.match_value`).

Code: `backend/packages/design/src/coypu_design/wbs/`, `backend/packages/server/src/coypu_server/wbs_commands.py`,
`wbs_views.py`, `backend/packages/protocol/src/coypu_protocol/messages_wbs.py`.
