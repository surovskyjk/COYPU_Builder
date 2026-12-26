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
| `parameters` | at most 64, each a value with its unit (`5 m`, `90 deg`, `3`) or an expression of the parameters declared before it; or a text ([text parameters](#text-parameters)) |
| `geometry` | at most 256 primitives, each one key of the list below plus `translation` [m], `rotation` [deg, about z, then y, then x], `material` and, optional, a `part` name for the [aspects](#aspects-t-281) |
| `attach_points` | at most 64 named frames: `translation` and `rotation` as above |
| `anchoring` | `lrs` (on a track, follows it) or `world` (east, north, height, yaw; never follows) |
| `height_ref` | `top_of_rail`, `formation`, `ground` or `absolute`: the default height reference when snapping |
| `follows` | `track_plane` (the item rolls with the cant) or `level` (only the heading) |
| `on_track` | optional, `true` for an item meant to stand on the track, such as a buffer stop or a crossing's deck: the checks do not hold it against the track it stands on (T-292) |
| `licence`, `attribution` | required |
| `aspects` | optional: the materials a text parameter switches ([aspects](#aspects-t-281)) |
| `title` | optional: `{en, cs}`, what the interface calls the item, 1 to 60 characters each ([titles](#titles-t-289)) |
| `keywords` | optional: at most 24 other names of up to 60 characters, in any language, which the library's search finds |
| `ifc`, `quantities` | optional: the IFC class and the quantity rules, kept for the export |
| `library`, `limits` | optional: how the library shows the item, and what its parameters may be ([below](#library-and-limits-t-286)) |

Primitives, in item-local axes (x forward along the track, y left, z up), metres:

| Primitive | Shape |
|---|---|
| `box {size: [x, y, z]}` | centred on x and y, from z = 0 up |
| `cylinder {radius, height, segments}` | about z from z = 0 up; a prism of `segments` sides (3 to 256, 16 by default), the first vertex at angle 0 |
| `extrusion {profile: [[u, v], ...], length}` | a simple closed profile in the (y, z) plane, along +x from 0 |
| `sweep {profile, path: [[x, y, z], ...]}` | the profile carried along a polyline, mitred at its corners |
| `model {sha256, transform}` | an imported model's mesh blob, by its SHA-256 ([models](models.md), T-192) |
| `frustum`, `sphere`, `tube`, `plate`, `text` | [below](#cones-spheres-tubes-plates-and-letters-t-273) |

A size, radius, height or length must be positive, and a profile must not cross itself. Each is checked when
the item loads with its default parameters, and again for every placement's parameters. Refusals carry the
keys `placement.primitive_size`, `placement.primitive_segments`, `placement.profile` and so on.

### Cones, spheres, tubes, plates and letters (T-273)

Every value is a number (metres, degrees, a count) or an expression, as in the older primitives, and each
primitive takes `translation`, `rotation` and `material` beside it. All are closed solids, so quantities,
checks and the IFC and glTF exports take them.

```yaml
# A cone, or a cut one, about z from z = 0 up. One radius may be 0. `segments` 3 to 256, 16 by default.
- frustum: {radius_bottom: 0.12, radius_top: 0, height: 0.3, segments: 16}
  material: paint_orange

# A sphere about its own centre. `from` and `to` [deg] are angles from +z: 0 is the top, 90 the equator, 180 the
# bottom. A cut is closed flat. Defaults: segments 16, rings 8 (1 to 128; a whole sphere needs 2), from 0, to 180.
- sphere: {radius: 0.1}
- sphere: {radius: 0.1, segments: 16, rings: 4, from: 0, to: 90}   # a dome, flat side at z = 0

# A pipe or a ring about z from z = 0 up. 0 < inner_radius < radius.
- tube: {radius: 0.11, inner_radius: 0.1, height: 0.15, segments: 24}

# A board in the (y, z) plane: its face at x = 0 looks towards -x, its back is at x = thickness.
# `corner` is the radius of its rounded corners, 0 by default; it must fit every edge, and a circle takes none.
- plate: {outline: {rectangle: {width: 0.6, height: 0.4}}, thickness: 3 mm, corner: 30 mm}
- plate: {outline: {circle: {radius: 0.3, segments: 32}}, thickness: 3 mm}         # segments 32 by default
- plate: {outline: {triangle: {width: 0.9, height: 0.78}}, thickness: 3 mm, corner: 40 mm}   # point up
- plate: {outline: {diamond: {width: 0.6, height: 0.6}}, thickness: 3 mm}
- plate: {outline: {polygon: [[0.3, 0], [0, 0.4], [-0.3, 0]]}, thickness: 3 mm}    # [y, z], 3 to 64 corners

# Raised letters in the (y, z) plane, from x = 0 to x = -depth, standing on z = 0 and read from the -x side.
# `height` is a capital letter's height; accents rise above it (Ž 1.3 of it, Ů 1.4) and tails go below 0 (g).
# `align` (centre by default) puts the start, the middle or the end of the letters at y = 0. `max_width`
# narrows a longer text to that width and leaves a shorter one as it is. Quote a number: value: "80".
- text: {value: "ŽĎÁR 8", height: 0.2, depth: 3 mm, align: centre, max_width: 1.5}
```

**Facing.** The face of a plate and the letters look towards **-x**: an item placed along a track with no turn
shows them to a train that runs with rising stations. For the other direction turn the primitive with
`rotation: [0, 0, 180]`. Looking at the face, **+y is on the left** and -y on the right, so a polygon's points
are given mirrored: the arrow above is symmetric, but one that points to the reader's right has its tip at -y.
All outlines but `polygon` are centred on (0, 0) by their bounds. A triangle points down with
`rotation: [180, 0, 0]`; its face stays towards -x.

**Stacking.** Letters and a plate at the same `translation` touch: the letters stand on the plate's face, with
nothing between them to flicker. To centre capitals on a plate, move the text down by half its height:
`height: 0.2` and `translation: [0, 0, -0.1]`. A coloured field on a border is a second, smaller plate moved
towards the reader by its own thickness: `translation: [-2 mm, 0, 0]` with `thickness: 2 mm`.

**Letters.** The outlines are Noto Sans Bold (SIL Open Font License), as data in `glyph_data.py`, written by
`tools/make_glyphs.py`; no font is read at run time. It holds the basic Latin letters, digits and signs,
Latin-1 and Latin Extended-A (Czech, Slovak, Polish, German and most other Latin alphabets), and
`– — ‘ ’ ‚ “ ” „ • … € № ™`. It has no arrows (make one from a polygon plate) and no Greek or Cyrillic;
another character is refused with `placement.glyph`. A text holds at most 200 characters, in one line; two lines are two `text`
primitives. Letters are placed by their widths without kerning.

**Triangles.** Frustum `4n - 4` (a cone `2n - 2`), tube `8n`, whole sphere `2n(rings - 1)`, plate `4c - 4` for
`c` corners (a rounded right angle has 5 points), and a letter 20 (L) to 330 (@), mostly about 150. Keep small
round parts at 8 to 12 segments, and keep long texts for things people read from near by.

### Library and limits (T-286)

```yaml
limits:                       # parameter: [least, most], each a value with its unit
  length: [3 m, 6 m]
library:
  group: platform             # track, platform, street, vegetation or a name of a pack's own
  view: [310, 15]             # where the thumbnail's eye stands: azimuth from +x towards +y, and elevation, degrees
```

A value outside its limits is refused with `placement.parameter {parameter, value, minimum, maximum}`: a
default when the item loads, any other when it is placed or set. A limit names a number parameter of the item
in that parameter's unit. An item without `limits` takes any value its geometry allows, and one without
`library` is in the group of its IFC class (`signs`, `signals`) or in none. `catalogue.list` sends `group`,
`keywords` and `view` per entry (an assembly's are its root item's) and `limits` per parameter.

#### Titles (T-289)

An item or an assembly may carry `title: {en: Platform lamp, cs: Osvětlovací stožár}`. The interface shows it in
its language; the `name` stays the identity. The shipped definitions carry none: theirs are in two tables by name,
`coypu_design/placement/titles.json` and, by pack, `coypu_design/packs/titles.json`, so that a better wording moves
no hash. A definition's own title wins. `catalogue.list` sends `title`, null without one, and `pack`, the bundled
pack that ships a definition of this name, or empty.

**The equipment** of the built-in catalogue (T-286) is in four groups: `track`, `platform`, `street` and
`vegetation`. Furniture has its length along x and its front towards −y, so on the left of a track with no turn,
or on the right turned by π, it faces the track. A clock and a display read along the track, from both ends.

#### Text parameters

```yaml
parameters:
  letter_height: 0.2 m
  station_name: {text: "Praha", max_length: 40}   # max_length 1 to 200, 80 by default
geometry:
  - text: {value: station_name, height: letter_height, depth: 3 mm, max_width: 2.4}
```

`value` is a text, or exactly the name of a text parameter. The name of a number parameter is refused, so a
number a sign shows is a text parameter too (`speed: {text: "80", max_length: 3}`). An expression cannot use a
text. An empty text draws nothing.

A placement overrides a text like a number: `object.place {parameters: {station_name: "Kolín"}}`. The project
file, the mesh key, `object.preview`, `generator.create` and the Inspector carry it. A number for a text, a
text for a number and a text over `max_length` are `placement.parameter`; a name the item lacks is
`placement.unknown_parameter`. In `catalogue.list` a text parameter has `dimension: "text"`, its text in
`text`, `default` 0 and its `max_length`.

An assembly has text parameters of its own, and a part passes one on by its name or gives a text:

```yaml
parameters: {place: {text: "Kolín"}}
parts:
  - {name: near, item: name_board, parameters: {station_name: place}}
  - {name: far, item: name_board, parameters: {station_name: {text: "Brno"}}}
```

In the assembly editor's fields a text stands in double quotes (`"Kolín"`), which sets it apart from an
expression.

#### Materials

A primitive's `material` is one of these names. Any other draws grey. They are the same in `object_meshes.gd`,
`presentation_materials.json`, `io-render`'s `materials.json` and `shared/materials.json`, and a test holds
them together.

| Group | Names |
|---|---|
| Paints | `paint_white`, `paint_black`, `paint_red`, `paint_blue`, `paint_yellow`, `paint_green`, `paint_orange`, `paint_grey`, `paint_dark_grey`, `paint_brown` |
| Sign faces, slightly brighter | `retro_white`, `retro_yellow`, `retro_red`, `retro_blue` |
| Metals | `galvanised`, `cast_iron`, `aluminium` |
| Others | `glass` (see-through), `plastic_black`, `porcelain`, `rubber` |
| Lamps, which glow | `lamp_red`, `lamp_yellow`, `lamp_green`, `lamp_blue`, `lamp_white`; `lamp_off` is dark |
| From before, unchanged | `steel`, `concrete`, `wood`, `bark`, `foliage`, `insulator`, `mesh`, `signal_head`, `sign_white`, `sign_yellow`, `sign_red`, `sign_black` |

The four `sign_*` names also mark a board on which the client writes an object's own `text` (T-264). For
letters made by the `text` primitive use a `retro_*` or `paint_*` face, or the client's label may cover them.

#### Aspects (T-281)

An item can show several **aspects**: the same shapes in other materials, chosen by a text parameter. A signal's
lamps are the case it is made for, and the marks of a distance board another.

```yaml
parameters:
  aspect: {text: "stop", max_length: 24}
geometry:
  - sphere: {radius: 0.1, from: 0, to: 90}
    part: green
    material: lamp_off
  - sphere: {radius: 0.1, from: 0, to: 90}
    translation: [0, 0, -0.28]
    part: red
    material: lamp_off
aspects:
  parameter: aspect
  states:
    stop: {red: lamp_red}
    clear: {green: lamp_green}
    "off": {}
```

- `part` names a primitive, once in the item. `states` holds up to 64 aspects, each the material of the parts it
  changes; every other part keeps its own `material`.
- `parameter` is a text parameter of the item, and its default is one of the states. A placement chooses another as
  it chooses any text: `object.set {parameters: {aspect: "clear"}}`. A text that is no state is refused
  (`placement.aspect`, with the states it knows).
- `catalogue.list` gives the states as the parameter's `choices`, which the Inspector offers as a list, and an
  aspect is part of the mesh key like every parameter.
- A group of `object.instances` whose item has aspects sends `aspect_keys`, the mesh key of each. The client uses it
  for one thing: while a run plays, a signal that has the two aspects `stop` and `clear` shows `stop` behind the
  train's front and `clear` ahead of it. That is a picture only: the object keeps its own aspect, and
  shows it while it is selected.
- A flashing lamp is drawn lit.

#### An example of all of them

```yaml
schema: coypu/item/1
name: palette_example
description: Every primitive of T-273 on one post, to try the names and the axes.
kind: equipment
modes: [heavy_rail, light_rail_tram]
parameters:
  height: 2.4 m
  station_name: {text: "ŽĎÁR 8", max_length: 30}
geometry:
  - frustum: {radius_bottom: 0.14, radius_top: 0.07, height: 0.2}
    material: cast_iron
  - tube: {radius: 0.05, inner_radius: 0.045, height: height}
    material: galvanised
  - sphere: {radius: 0.05, segments: 12, rings: 3, from: 0, to: 90}
    translation: [0, 0, height]
    material: plastic_black
  - plate: {outline: {rectangle: {width: 1.2, height: 0.36}}, thickness: 20 mm, corner: 40 mm}
    translation: [-0.07, 0, height - 0.5 m]
    material: retro_blue
  - text: {value: station_name, height: 0.18, depth: 3 mm, max_width: 1.08}
    translation: [-0.07, 0, height - 0.59 m]
    material: retro_white
  - plate: {outline: {triangle: {width: 0.5, height: 0.44}}, thickness: 3 mm, corner: 30 mm}
    translation: [-0.06, 0.3, height - 1 m]
    material: retro_red
  - plate: {outline: {triangle: {width: 0.34, height: 0.3}}, thickness: 2 mm, corner: 15 mm}
    translation: [-0.062, 0.3, height - 1.01 m]
    material: retro_white
  - tube: {radius: 0.1, inner_radius: 0.09, height: 0.14, segments: 20}
    translation: [-0.06, -0.3, height - 1 m]
    rotation: [0, -90, 0]
    material: plastic_black
  - sphere: {radius: 0.09, segments: 20, rings: 4, from: 0, to: 90}
    translation: [-0.06, -0.3, height - 1 m]
    rotation: [0, -90, 0]
    material: lamp_green
ifc: {class: IfcSign, predefined_type: PICTORAL}
anchoring: lrs
height_ref: top_of_rail
follows: level
licence: CC0-1.0
attribution: COYPU Builder project
```

Give every item its `ifc` class: the IFC export leaves an item without one out, as unmapped. A lamp's axis is z
until it is turned: `rotation: [0, -90, 0]` points a dome's or a hood's +z towards -x, to the reader.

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
| `around` | T-317, a rule's only, and written only when there is some: a digest of what the last run read beside its tracks, by `track`, `platform` and `structure` (`systems.md`) |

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
(`placement.ground_not_available` where there is none, `ground.terrain_not_available` while a terrain of the project
is not available, T-317); `absolute` is the pointer's height.

## Wire

Every position is float32, relative to the project base point, in Godot axes (`x = E − E0`, `y = H − H0`,
`z = −(N − N0)`). `object.preview` and `object.instances` send `transforms`, `<f4` of shape (n, 12): each row
is the 3 × 4 matrix `[R | t]` row by row in Godot axes. `object.instances` groups the rows by mesh key and 512 m
context tile (`tile`), and each group carries its tile's south-west corner as `origin`: the group's rows are
relative to that origin, not to the base point, so every translation stays within one tile of it (T-233,
ADR 0026 §3). A client adds `origin` to a row's translation in float64 to get the base-point position.
`object.mesh` sends one item mesh in its local axes (x forward, y left, z up), wound clockwise from outside:
`positions` and `normals` `<f4` (n, 3), `indices` `<u4`, `material` `<u2` per triangle. A mesh key is the
SHA-256 of the item hash and its SI parameter values and texts, so the server meshes each pair once.
`catalogue.list` gives each entry its `keywords` and its library `group`: `signs` for the IFC class `IfcSign`,
`signals` for `IfcSignal`, else the `library` member's (T-286) or empty. An item's `model`
geometry appends the model's mesh blob, and `colors` gives the RGBA of its materials ([models](models.md)).

An object may have materials of the project as its own (T-278, [materials](materials.md)): its row's `materials` maps a
material name of its mesh, or `*` for all of them, to the SHA-256 of a `coypu/material/1` definition. A row without any
has no such field.

## Starter catalogue

`coypu_design/placement/catalogue/*.yaml`: catenary_mast_h, foundation_block, cantilever_simple,
insulator_simple, catenary_mast_assembly, signal_post, platform_edge_block, fence_panel, bollard, bench,
tree_simple, trolleybus_pole and tram_pole_bracket, and, for the example layout rules (T-197, `systems.md`),
contact_wire, platform_section, crossing_deck, barrier_arm and the `crossing_*` parts of a whole level crossing
(T-280). T-281 adds signs and light signals of no country:
speed_board, speed_warning_board, kilometre_board, gradient_board, whistle_board, stop_board, no_entry_board,
power_off_board, power_on_board, platform_number_board, station_name_board and stop_post, and main_signal_two_lamps,
main_signal_three_lamps, main_signal_five_lamps, distant_signal and shunting_signal. A sign's words are text
parameters (`text`, and `length_text` on the gradient board, whose `direction` is 1 for a rise and -1 for a fall),
and its face looks to -x. Each is original and procedural with round
example values, `CC0-1.0`, attribution "COYPU Builder project".

T-287 added the street and tram signs, each an `IfcSign` or `IfcSignal` whose face looks to -x:

- beside a road: give_way_sign, stop_sign, priority_road_sign, speed_limit_sign, no_overtaking_sign,
  tram_warning_sign, pedestrian_crossing_sign, one_way_sign, parking_sign and direction_board (a level
  crossing's own signs are T-280's `crossing_*` items);
- along a tram line: tram_stop_post, tram_stop_name_board, tram_speed_sign, tram_speed_warning_sign,
  tram_speed_end_sign, tram_gradient_sign, tram_signal, tram_signal_stop, tram_switch_signal and
  tram_section_board.

What a sign says is a text parameter: `text` (a speed, a name, a number), `lines` on a stop post and
`length_text` on a gradient sign. The direction board mirrors with `side: -1`.

## The drawing member (T-216 A, contract A7)

An item may carry an optional `drawing` member; an item without one, and every starter catalogue file, keeps its
text and its hash. The member has three fields, each checked by the schema (`additionalProperties` is false):

- `plan_symbol`: the name of a symbol in the drawing style's symbol library (a name pattern), or absent. A symbol the
  style lacks gives `drawing.plan_symbol_unknown` when the plan is composed; the object is then drawn as the hull of its
  outline.
- `layer`: the layer the object is drawn in, default `object`; it matches `^[a-z0-9_.-]{1,64}$`.
- `label`: a label template of up to 200 characters, used by the labelling of Part B; absent when there is none.

`DrawingMember` is the loaded form (`coypu_design.placement.item`); `Item.drawing` is `None` when the member is absent.
