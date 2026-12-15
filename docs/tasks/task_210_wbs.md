# T-210 — The WBS: commands, `wbs/1` templates and the effective WBS (backend)

**Milestone:** P4.M0 Quantities and cost (its first part). **Depends on:** Phase 3 on master (schema 2's `wbs`
table and `wbs_id` column, T-166; the entity commands of T-167; definitions by hash, ADR 0014), T-171 (params).
**ADRs:** 0027 §6 (the WBS), 0014 (schema 2), 0016 (definition files), 0013 (commands).
**Estimate:** medium, M, 5–7 h.

## Context

D45 asks for quantities by WBS. Schema 2 already holds a `wbs (id, parent_id, code, name)` table and a `wbs_id`
column on every entity, but nothing writes them. ADR 0027 §6 decides:
- commands for the WBS tree, and `entity.set_wbs`;
- a `wbs/1` definition: a tree of nodes plus rules that assign entities to nodes by what they are;
- the **effective WBS** of an entity: its own `wbs_id`, else the first matching rule of the active template,
  else `unassigned`.

The quantity engine (T-211) groups by the effective WBS. Price items (T-212) use the same `match` keys as the
rules here, so the matcher is written once, in this task.

## Deliverables

- **`backend/packages/design/src/coypu_design/wbs/`** (pure):
  - `schema.py` and `wbs_1.schema.json`: the `wbs/1` schema through `coypu_params`;
  - `template.py`: `WbsTemplate`, `load_template(text)`, `effective_wbs(entity, nodes, template)`;
  - `match.py`: `Match`, `parse_match(data)`, `matches(match, facts) -> bool`. T-212's price items reuse it;
  - `catalogue/example_wbs.yaml`: the synthetic template (contract 4).
- **`document`:**
  - `wbs` rows read and written through the change-set recorder (ADR 0013), so every WBS command is undoable;
  - no schema change: siblings are ordered by the natural order of their codes (`3.2` before `3.10`);
  - the active WBS template per project, as the project setting `wbs.active` (a hash in `definition`).
  - `project_setting (key, value)`: a new table, read and written through the change-set recorder. It is the one
    mechanism for project settings (T-212 and T-234 use it too).
- **`protocol` and `server`:** `coypu_protocol/messages_wbs.py` and `coypu_server/wbs_commands.py`, registered in
  the method table; the methods of contract 5.
- **Tests:**
  - `backend/tests/test_wbs_template.py`;
  - `backend/tests/test_wbs_match.py`;
  - `backend/tests/test_wbs_commands.py`.
- **Docs:** `docs/data-contracts/wbs.md`, new; the protocol pages through `gen_protocol_docs`.
- **Methods.** Add the feature's tuple to `FEATURE_METHODS` (T-208 D), its server modules (`wbs_commands.py` and `wbs_views.py`) to T-208 C's map, and every new error sentence to its package's `message_keys` table (ADR 0019; T-184 C's walk checks every module).

## Contract

1. **`wbs/1`.** A file holds:
   - `schema: coypu/wbs/1`, `name`;
   - `nodes`: a tree of `{code, name, children}`. Codes are unique in the file, match `^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$`,
     and a child's code starts with its parent's code and a dot (`3`, `3.1`, `3.1.2`);
   - `rules`: a list of `{match, wbs}`, where `wbs` names a node code of the same file.

   The T-171 caps apply. An unknown code in a rule, a duplicate code, or a child code outside its parent is
   refused with a key (`wbs.unknown_code`, `wbs.duplicate_code`, `wbs.code_outside_parent`).
2. **`Match`** (frozen) selects entities, and later quantity records, by facts. Every key is optional; all given
   keys must hold:
   - `kind`: an entity kind or a list of them (`alignment_design`, `object`, `junction`, `structure`, …);
   - `item`: an item or assembly name, with a trailing `*` allowed;
   - `ifc_class`: an IFC class name;
   - `mode`: one or more modes;
   - `status`: one or more statuses;
   - `structure_kind`: `bridge`, `tunnel`, `culvert` or `wall`;
   - `quantity`: a quantity code, with a trailing `*` allowed (read by T-212 only; a WBS rule with it is refused,
     `wbs.match_quantity`).

   `matches(match, facts)` is pure and total: a fact that is missing makes a key that names it fail, never raise.
3. **The effective WBS.** `effective_wbs(entity, nodes, template) -> str | None` returns the code of:
   - the entity's own `wbs_id` node, when it is set and still exists;
   - else the node of the first rule, in file order, whose `match` holds and whose code exists in the project's
     tree;
   - else `None`, shown as `unassigned`.

   A generated object (a mast of a generator, a leg of a junction) takes its generator's or junction's own
   `wbs_id` first, then the rules.
4. **The example template** opens with a comment that it is a synthetic example, not taken from any standard or
   organisation, and that the user's own template governs. Nodes: `1` Earthworks, `2` Track, `3` Junctions,
   `4` Structures, `5` Overhead line, `6` Signalling and lineside, `7` Stations and platforms, `8` Roads and
   crossings, `9` Other. Rules cover every built-in entity kind and every starter item.
5. **Methods.** Every mutating method is a command, one history entry, undoable.

   | Method | Kind | Notes |
   |---|---|---|
   | `wbs.list` | read | The tree in natural code order: id, parent, code, name, the number of entities assigned explicitly; the active template's name and hash. |
   | `wbs.create {parent_id?, code, name}` | mutate | The code must be unique and start with its parent's code and a dot. |
   | `wbs.update {id, code?, name?}` | mutate | Renaming a code renames its descendants' prefixes in the same command. |
   | `wbs.move {id, parent_id?, code}` | mutate | Moves a node under a new parent with a new code; its descendants' prefixes follow. Refused if it would put a node under its own descendant. |
   | `wbs.delete {id, reassign_to?}` | mutate | Refused with `wbs.in_use {count}` while entities use the node or a descendant, unless `reassign_to` is given. |
   | `wbs.apply_template {text or hash}` | mutate | Embeds the template by hash, makes it active, and creates the nodes it names that the project lacks, keeping existing nodes. |
   | `entity.set_wbs {ids, wbs_id or null}` | mutate | Null clears the explicit assignment. |
   | `wbs.effective {ids}` | read | Per entity: the effective code and why (`explicit`, `rule <index>`, `unassigned`). |
   | `project.set_setting {key, value}` | mutate | Sets one project setting: an undoable command on the `project_setting` row. |

   Built-in templates are read through `importlib.resources`.

## Acceptance criteria

1. **The template.** The example loads, its hash equals the SHA-256 of its text, and it carries the example
   comment. Refusals, each with its key and line: a duplicate code, an unknown rule target, a child outside its
   parent, a `quantity` key in a rule, a 2 MiB file, an alias.
2. **Matching.** Each key of contract 2 is tested alone and in combination, with the trailing `*`, and with a
   missing fact. 500 seeded random facts give the same answer as a straightforward reference written in the test.
3. **The effective WBS.** On a Kralupy design with its derived track, a catenary array, two turnouts and a
   bridge, after `wbs.apply_template` of the example:
   - every entity has an effective code, and none is `unassigned`;
   - an explicit `entity.set_wbs` wins over a rule;
   - a mast of a generator takes the generator's explicit node;
   - deleting the explicit node with `reassign_to` moves the entities, and undo restores both.
4. **Commands and undo.** For every method of contract 5: undo restores the document byte for byte, redo repeats
   it, and save and reopen keep the tree and the active template.
5. **Variants.** The WBS tree is shared by all variants (it is context-like). `entity.set_wbs` on a design object
   is copied with the object when a variant is created, and `variant.compare` does not report the WBS tree.
6. **Budget.** `wbs.effective` for 5 000 entities takes at most 100 ms.
7. **Mutants:**
   - a rule applied before the explicit `wbs_id`;
   - the last matching rule taken instead of the first;
   - a missing fact treated as a match;
   - `wbs.delete` allowed while the node is in use;
   - a renamed code not renaming its descendants.

   Each must be killed by a named test.

## Out of scope

- Quantities by WBS (T-211) and prices (T-212).
- The client's WBS editor (T-214 B).
- Importing a WBS from a spreadsheet.

## Verification

The Phase 4 conventions in `docs/tasks/README.md` apply to every check below.

- From `backend/`: `uv sync --extra gis`, then the full backend suite (`uv run pytest`).
- `ruff check` and `ruff format --check` on `. ../tools`, `check_deps.py`, and `gen_protocol_docs.py --check`
  when the protocol changed.
- `tools/make_golden.py` only when the task adds a golden; any other golden change is a finding.

## Report back

Deviations from the contract first, each with its reason; files changed outside the deliverables;
each acceptance criterion with its evidence (a test name or a measured number); the mutant table.

## Outcome (2026-12-15)

Landed with batch P4-1 (7fe1a79):
- The `wbs/1` template, its matching (`coypu_design.wbs`) and the example template. The loader's own refusals of
  a file over 1 MiB and of a YAML anchor are unkeyed (F141).
- The WBS commands and `project.set_setting`, each undoable, and the two reads. `wbs.list` counts the rows of
  the active variant; `wbs.delete` refuses while any variant uses the node, because the tree is shared.
- The effective WBS: the explicit node, then the first matching rule, then the generator's or the junction's
  node. Checked on the Kralupy station in `tests/e2e/test_exit_phase3.py` (p3_9 to p3_11).
- `variant.compare` reports a row's own `wbs_id` when two variants differ, and never the tree.
- `project_setting` is created with the first setting (ADR 0014, amended). Node ids are `str(new_id())` (F142).
