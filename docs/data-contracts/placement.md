# Placement: items, assemblies, objects and generators (T-191)

ADR 0022. The pure code is `backend/packages/design/src/coypu_design/placement/`: `item.py`, `assembly.py`,
`primitives.py`, `pose.py`, `generators.py`, `follow.py`, `snap.py` and the starter catalogue in
`catalogue/`. The rows are `backend/packages/document/src/coypu_document/placement_rows.py`. The commands and
reads are `backend/packages/server/src/coypu_server/placement_*.py`. The wire methods are in
[the protocol reference](../protocol/ipc.md).

## Definitions

Item and assembly texts are definitions in the restricted YAML of
[the definition language](definition-language.md), with its caps (1 MiB, 25 000 nodes, no anchors, aliases,
merge keys or tags). A definition's identity is the SHA-256 of its UTF-8 bytes. A project keeps every
definition one of its objects or generators names in the `definition` table, by that hash, so a project opens
without any catalogue.

### `coypu/item/1`

| Field | Value |
|---|---|
| `name` | `^[a-z_][a-z0-9_]{0,63}$` |
| `kind` | `equipment`, `furniture`, `structure_part`, `vegetation` or `vehicle` |
| `modes` | the modes the item serves (`heavy_rail`, `light_rail_tram`, `trolleybus`, `road_service`) |
| `parameters` | at most 64, each a value with its unit (`5 m`, `90 deg`, `3`) or an expression of the parameters declared before it |
| `geometry` | at most 256 primitives, each one key of the list below plus `translation` [m], `rotation` [deg, about z, then y, then x] and `material` |
| `attach_points` | at most 64 named frames: `translation` and `rotation` as above |
| `anchoring` | `lrs` (on a track, follows it) or `world` (east, north, height, yaw; never follows) |
| `height_ref` | `top_of_rail`, `formation`, `ground` or `absolute`: the default height reference when snapping |
| `follows` | `track_plane` (the item rolls with the cant) or `level` (only the heading) |
| `licence`, `attribution` | required |
| `ifc`, `quantities` | optional: the IFC class and the quantity rules, kept for the export |

Primitives, in item-local axes (x forward along the track, y left, z up), metres:

| Primitive | Shape |
|---|---|
| `box {size: [x, y, z]}` | centred on x and y, from z = 0 up |
| `cylinder {radius, height, segments}` | about z from z = 0 up; a prism of `segments` sides (3 to 256, 16 by default), the first vertex at angle 0 |
| `extrusion {profile: [[u, v], ...], length}` | a simple closed profile in the (y, z) plane, along +x from 0 |
| `sweep {profile, path: [[x, y, z], ...]}` | the profile carried along a polyline, mitred at its corners |
| `model {sha256, transform}` | an imported model's mesh blob, by its SHA-256 ([models](models.md), T-192) |

A size, radius, height or length must be positive, and a profile must not cross itself. Each is checked when
the item loads with its default parameters, and again for every placement's parameters. Refusals carry the
keys `placement.primitive_size`, `placement.primitive_segments`, `placement.profile` and so on.

### `coypu/assembly/1`

```yaml
schema: coypu/assembly/1
name: catenary_mast_assembly
parameters:
  mast_height: 8 m
parts:
  - name: foundation          # the first part is the root
    item: foundation_block
  - name: mast
    item: catenary_mast_h     # or `assembly: <name or sha256>`
    parameters: {height: mast_height}
    attach: {to: foundation.top, point: base}
licence: CC0-1.0
attribution: COYPU Builder project
```

A part's `name` is optional (its index by default) and unique. `attach.to` names an earlier part's attach
point. Flattening places each part so its own `point` lies exactly on the parent's point:
`T_part = T_parent · P_parent_point · Rz(rotation) · P_own_point⁻¹`. `attach.rotation` (T-194, optional,
degrees in [-360, 360], none when 0) turns the part about the z axis of the parent's point. The flattened
assembly is a list of `Instance(item_hash, parameters, local_transform)` and its attach points named
`<part>.<point>`.

Caps and refusals: at most 256 parts, 8 levels and 4096 instances; `placement.cycle`,
`placement.unknown_point`, `placement.missing_part`, `placement.duplicate_part`, `placement.too_many_parts`,
`placement.too_large`, `placement.definition` (anything the definition language refuses).

### The assembly editor's methods (T-194)

The editor holds an assembly's text and changes it only through the backend; the client never composes a
transform. A text need not be imported: it is read against the project's definitions and the built-in
catalogue, and a part that names the edited assembly itself is a `placement.cycle`.

- `assembly.preview {text, parameters, seq}` (read-only, coalesced by `seq` per connection: an older one is
  answered `superseded`): the parts as the tree shows them (`name`, `ref_kind`, `ref`, `parent`,
  `parent_point`, `own_point`, `rotation_deg`, the `parameters` it passes down as written, its 1-based
  `line`), the assembly's own `parameters`, one `instances` entry per row of the `transforms` blob (its part
  path, item SHA-256 and mesh key), and the attach points named in `points`, one per row of the `points`
  blob. Both blobs are `<f4` (n, 12), `[R | t]` row by row, in Godot axes about the assembly's origin (no
  base point). A text with `parts: []` gives its parts and nothing to draw. A refused text gives its first
  `refusal`: `key`, `message`, 1-based `line` and `column` (0 when it names none) and `args`.
- `assembly.format {text}` → `{text, sha256}`: the canonical text: keys in schema order, numbers in their
  shortest round-trip form, block style with a two-space indent, LF, comments kept. The starters are their
  own canonical text. Saving is `catalogue.import` of this text: one history entry.
- `assembly.edit {text, op}` → `{text, sha256}`, read-only: one structured edit, with the lines it does not
  touch, comments included, kept byte for byte. `op.kind` is
  - `add_part {ref, parent, parent_point, own_point, name?}`: appended; `ref` names an item or an assembly
    by name or SHA-256; the first part has no `parent`; without `name` it takes the definition's name, made
    unique with `_2`, `_3`, …;
  - `remove_part {name}`: with the comment lines just above it; `placement.part_in_use` (`part`, `by`) while
    another part attaches to it;
  - `set_rotation {name, about_deg}`: kept in (-180, 180]; 0 removes the key; the root has no attach axis
    (`placement.unknown_point`);
  - `set_parameter {name, key, value}`: a parameter the part passes down, or with an empty `name` one of the
    assembly's own; a numeric text is written as a number, an empty or null `value` removes it;
  - `rename {name, to}`: the `attach.to` of the parts attached to it follow.

  The edited text is validated as `assembly.preview` validates it: a refusal (`E_BAD_PARAMS`) carries its key,
  its arguments and, when it names one, `line` and `column` in the edited text; the text sent is unchanged.
  An unknown part is `placement.unknown_part`, an unknown `ref` `placement.unknown_ref` (`E_NOT_FOUND`).

`catalogue.list` gives an assembly entry's `text` (empty for an item), which Edit assembly… opens.

## Objects and generators

Both are design-table rows (`entity` with `kind` `object` or `generator`), so they belong to a variant, carry
a status and are undone with the rest of the design. The `data` column is canonical JSON (sorted keys, no NaN).

Object:

| Key | Value |
|---|---|
| `guid` | kept for the object's life, through moves, follows and regeneration |
| `ref`, `ref_kind` | the SHA-256 of its definition and `item` or `assembly` |
| `refs` | each part name its definition uses, mapped to the hash it resolved to when placed |
| `name` | a label |
| `placement` | `{"kind": "lrs", "alignment_id", "s", "y", "z", "heading_offset"}` or `{"kind": "world", "e", "n", "h", "yaw"}`; angles in radians, `yaw` counter-clockwise from +E |
| `parameters` | SI values by name; a missing parameter takes its default |
| `generator`, `slot` | the generator and slot key of a generated object, else null |
| `overrides` | `placement`, `parameters`: what the user changed on a generated object; regeneration keeps it |
| `flags` | `placement.station_outside` (its station left the track and is kept), `placement.alignment_missing` (its design was deleted) |
| `text` | what the object shows, such as a post's station (T-261); written only when it is not empty, so every other row is unchanged |

Generator:

| Key | Value |
|---|---|
| `guid`, `ref`, `ref_kind`, `refs`, `name`, `parameters` | as an object's; its objects take its parameters |
| `spec` | below |
| `suppressed` | the slot keys of generated objects the user deleted: regeneration makes nothing there |
| `flags` | as an object's |

`array {alignment, s_from, s_to, side, offset_y, z, spacing}`: `side` is 1 (left) or −1 (right, the object
turned by π). `spacing` is metres, or a table `[{radius_min_m, spacing_m}]` with a row for radius 0: the row
with the largest `radius_min_m` not above |R| at the station the march leaves (a straight's |R| is infinite).
The march starts at `s_from` and steps by that spacing; a station is placed only at or before `s_to`. Slot
keys are `array:<i>`.

`scatter {polygon, density_per_ha, min_distance_m, seed}`: Poisson-disc samples inside a simple polygon in
project coordinates, no two closer than `min_distance_m`, the same for the same seed. Sampling stops at
`round(area_ha · density_per_ha)` points, or after thirty times that many tries when `min_distance_m` leaves no
room for more. Each takes the terrain height and a yaw from the seed. Slot keys are `scatter:<i>`.

`rule {rule, tracks: [[design, s_from, s_to]], side, road}` (T-197): a layout rule's run, its `ref` the
rule's hash and `ref_kind` `layout`. Its objects each take their role's definition, and the generator's `refs`
hold every definition they name. See `systems.md`.

A run is matched to the generator's objects by slot key: a kept slot keeps its object, an updated one keeps
its id, GUID and overrides, a new slot makes an object, and a slot that is gone deletes its object. A run
with unchanged inputs writes nothing.

## Follow

A design edit runs the follow in the same command, so the edit is one history entry. Each changed span
`(a, b)` with length change Δ remaps a station on that design (ADR 0015): `s ≤ a` stays,
`a < s ≤ b` maps to `a + (s − a)(b + Δ − a)/(b − a)`, `s > b` maps to `s + Δ`. Free LRS objects and generated
objects with a placement override are remapped; arrays have `s_from` and `s_to` remapped, then run again and
matched. A station outside the new track is flagged and kept. World anchors and objects on other tracks are
never touched. Deleting a design flags its objects `placement.alignment_missing`; they are kept and not drawn.

## Snapping

`object.preview` snaps a pointer `(e, n, h)`: to an existing object's attach point within 0.5 m (3D), else to
the nearest design within 20 m in plan (`(s, y)` from `parallel.project_stations`, rounded to
`station_step` and `offset_step`), else to the pointer itself. An LRS item needs a track
(`placement.no_track`). Heights: `top_of_rail` is the track plane (`z = 0`); `formation` needs a section and is
`placement.formation_not_available` until one exists; `ground` samples the terrain
(`placement.ground_not_available` where there is none); `absolute` is the pointer's height.

## Wire

Every position is float32, relative to the project base point, in Godot axes (`x = E − E0`, `y = H − H0`,
`z = −(N − N0)`). `object.preview` and `object.instances` send `transforms`, `<f4` of shape (n, 12): each row
is the 3 × 4 matrix `[R | t]` row by row in Godot axes. `object.instances` groups the rows by mesh key and 512 m
context tile (`tile`), and each group carries its tile's south-west corner as `origin`: the group's rows are
relative to that origin, not to the base point, so every translation stays within one tile of it (T-233,
ADR 0026 §3). A client adds `origin` to a row's translation in float64 to get the base-point position.
`object.mesh` sends one item mesh in its local axes (x forward, y left, z up), wound clockwise from outside:
`positions` and `normals` `<f4` (n, 3), `indices` `<u4`, `material` `<u2` per triangle. A mesh key is the
SHA-256 of the item hash and its SI parameter values, so the server meshes each pair once. An item's `model`
geometry appends the model's mesh blob, and `colors` gives the RGBA of its materials ([models](models.md)).

## Starter catalogue

`coypu_design/placement/catalogue/*.yaml`: catenary_mast_h, foundation_block, cantilever_simple,
insulator_simple, catenary_mast_assembly, signal_post, platform_edge_block, fence_panel, bollard, bench,
tree_simple, trolleybus_pole and tram_pole_bracket, and, for the example layout rules (T-197, `systems.md`),
contact_wire, platform_section, crossing_deck and barrier_arm. Each is original and procedural with round
example values, `CC0-1.0`, attribution "COYPU Builder project".

## The drawing member (T-216 A, contract A7)

An item may carry an optional `drawing` member; an item without one, and every starter catalogue file, keeps its
text and its hash. The member has three fields, each checked by the schema (`additionalProperties` is false):

- `plan_symbol`: the name of a symbol in the drawing style's symbol library (a name pattern), or absent. A symbol the
  style lacks gives `drawing.plan_symbol_unknown` when the plan is composed; the object is then drawn as the hull of its
  outline.
- `layer`: the layer the object is drawn in, default `object`; it matches `^[a-z0-9_.-]{1,64}$`.
- `label`: a label template of up to 200 characters, used by the labelling of Part B; absent when there is none.

`DrawingMember` is the loaded form (`coypu_design.placement.item`); `Item.drawing` is `None` when the member is absent.
