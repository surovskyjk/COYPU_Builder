# Drainage: parts, nodes, links, levels, checks and what the views show (T-330)

[ADR 0033](../adr/0033-drainage.md). The pure code is
`backend/packages/design/src/coypu_design/drainage/`, the rows
`backend/packages/document/src/coypu_document/drainage_rows.py`, the commands and reads
`backend/packages/server/src/coypu_server/drainage_*.py`. The wire methods are in
[the protocol reference](../protocol/ipc.md). The client is the addon `client/addons/coypu_drainage/`. Nothing here
computes a discharge: that is COYPU Designer's.

## Parts: `coypu/drainage_part/1`

A definition in the restricted YAML of [the definition language](definition-language.md), named by the SHA-256 of
its UTF-8 bytes. A project keeps the text of every part its nodes and links name in the `definition` table, of
kind `drainage_part`. The built-in parts are synthetic, with round values.

| `form` | Parameters (metres; slopes are the `n` of 1 : n) |
|---|---|
| `ditch` | `bottom_width_m`, `depth_m`, `slope_left`, `slope_right`, `lining_m` (0: none) |
| `channel` | `inner_width_m`, `inner_depth_m`, `wall_m`, `base_m`, `cover_m` |
| `pipe` | `inner_diameter_m`, `wall_m`, `trench_width_m`, `bed_m`, `surround_m` |
| `drain` | as `pipe`, with `filter_top_m`: the filter ends so far below the surface |
| `manhole`, `inlet` | `inner_diameter_m`, or `inner_width_m` and `inner_length_m`; `wall_m`, `base_m`, `sump_m`, `cover_m` |
| `soakaway` | `length_m`, `width_m`, `depth_m`, `porosity` |
| `outfall` | `headwall_width_m`, `headwall_height_m`, `headwall_thickness_m`; none of them for an open end |

A node or a link may override any parameter of its part. Dimensions that do not fit into each other are refused
(`drainage.parts_too_large`).

## Rows

Two entity kinds, `drainage_node` and `drainage_link`, whose payload is canonical JSON. No height, length, gradient
or depth is stored.

**A node** has a `kind` (`manhole`, `inlet`, `soakaway`, `outfall`, `joint`), a `name`, a `part` and its
`parameters`, a place, an `invert`, a `top`, and for an outfall `receives` (free text). A joint has no part. The place
is `alignment_id`, `s` and `y` (left positive), or `e` and `n`. A level is a rule, `{from, value}`: `value` metres
over what `from` names.

| Level | `from` | Over |
|---|---|---|
| `invert` | `absolute` | nothing: it is the height itself |
| | `track` | the design's own level at the node's station |
| | `ditch` | the bottom of the section's ditch on the node's side |
| `top` | `surface` | the finished ground of a current corridor, else the bare ground |
| | `absolute`, `track` | as above |

**A link** runs from `from_id` to `to_id`, in the direction of flow. Its `kind` is `section_ditch`, `ditch`,
`channel`, `drain`, `pipe` or `culvert`. `drop_from_m` and `drop_to_m` say how far its ends lie above its nodes'
inverts. `course` is `straight`, or `along`: beside the design both nodes stand on, at an offset that is linear in
the station between theirs. A straight ditch or channel may have `points` (E, N). A `section_ditch` has a `side`
(`L`, `R`), and its line and levels are those of the corridor's own sections. A `culvert` has a `structure_id`, and its
line and levels are those of that structure's barrel.

An outfall keeps a height, for its stream does not follow the design (ADR 0033 §2): an invert given over the track is
stored as the `absolute` one it has at that moment. `ditch` stays, where the outfall ends a section's ditch.

A design that is edited takes its nodes along: `s` goes through the edit's remap, `y` stays. A copy of a variant
gets a copy of its network with new ids.

## Levels and lengths

- The bottom of a link is linear in plan length between its two ends.
- Length is the length in plan. Beside a design it is the integral of `sqrt((1 − κ·y)² + y'²) ds`, so an arc agrees
  with `r·α` within 1 mm.
- The gradient is the fall over that length in ‰, negative where the link rises in the direction of flow.
- Depths are measured from the surface to the bottom: at every section for a `section_ditch`, from the ditch's lower
  edge, and at least every 2 m for the others.
- What cannot be known is `null` with a `reason`: `lost_track`, `no_corridor`, `no_ditch` or `no_culvert`.

## Commands

| Method | Does |
|---|---|
| `drainage.add_path` | adds nodes and the links between them, or between nodes that exist |
| `drainage.set_node`, `drainage.set_link` | replace one row's values |
| `drainage.insert_node` | splits a link at its point nearest to `e`, `n` (0.5 m from its ends at least), or `at_m` metres from its upper end; no line and no level changes, and the upper part keeps the id. The new node's `invert` is of the kind both nodes beside it have, else over the track |
| `drainage.from_sections` | makes a `section_ditch` for each stretch of a design's ditches between a high and a low point; a stretch that is there already is left out |
| `drainage.delete` | deletes rows; `join` makes one link of the two at a node. `straightened` names the joined links that pass more than 0.05 m beside the place of a node that went; a ditch drawn through points keeps the corner |

Each is one history entry. `drainage.list` gives the rows with their values as they are now, the parts, the systems
with their outlets, the ends of the corridors' ditches (`ditch_ends`, for the drawing tool), the issues and what was
not checked. `drainage.preview` gives the rows and the meshes of nodes and links as they would be; a newer preview
supersedes an older one. It alone takes an `invert` over the `surface`, for a point drawn by its depth below the ground,
and answers it as the `absolute` one to store; without ground it answers `drainage.no_ground`.

**Limits.** A node beside no track needs both `e` and `n` (`drainage.no_place`). A link with a line of its own is at most
10 km long (`drainage.link_too_long`); that of a `section_ditch` or a `culvert` ends with its design or its structure. A
longer one that a file holds is still listed and drawn, in at most 10 000 steps and with at most 500 arrows.

**What a history step holds besides the request.** A corridor is a result that no step of a recipe makes. So
`drainage.from_sections` writes the stretches it found into its step as `ditches` (side, and the station and offset of
both ends), and `drainage.insert_node` writes the place it found as `placed` (the place, the `invert`, and how many of the
link's points lie before and after it). A request that has them reads no corridor and no ground, so a recipe rebuilds the
same rows (`build-recipe.md`).

`drainage.list` answers a variant without drainage at once, with the parts and no `ditch_ends`. The drawing tool asks for
them there with `ditch_ends: true`.

## Checks

They need no limit and no rule pack. `drainage.list` gives them as `issues`, and the full check run as the family
`drainage` (`rules-and-checks.md`).

| Key | When | Severity |
|---|---|---|
| `drainage.no_outlet` | no link of the system runs into an outfall or a soakaway | error |
| `drainage.loop` | links carry the water round in a circle | error |
| `drainage.runs_back` | a link rises more than 1 mm in the direction of flow | error |
| `drainage.low_point` | a joint is lower than every neighbour, or a section's ditch sinks more than 1 cm below both its ends | error |
| `drainage.above_ground` | a pipe, a drain or a shaft comes out of the ground; the last 5 m before an outfall or an open ditch are left out, and a top may stand 0.05 m proud | warning |
| `drainage.cut_by_structure` | a link beside a design runs through the range a bridge or a tunnel clears, or through a retaining wall | error |
| `drainage.lost_track` | a node's design or station, or a culvert's structure, is gone | warning |
| `drainage.no_corridor` | the levels depend on a ditch, and the design has no current corridor | warning |
| `drainage.no_ditch` | a node's level depends on a ditch the section does not have there | warning |

## 3D scene

`drainage.scene` gives one mesh per kind and 512 m tile, float32 in Godot axes relative to the group's origin, its
triangles clockwise seen from outside. A group's `elements` say which indices belong to which node or link, in their
order, so one mesh is drawn and one element can be picked.

- Always shown: `ditch`, `lining`, `channel`, `cover`, `grating`, `outfall`, `bore`, `flow` (a strip on the bottom of a
  ditch or a channel).
- With the Drainage layer and in X-ray: `trench`, `pipe`, `drain`, `manhole`, `inlet`, `soakaway`, `arrow` (every 25 m,
  in the direction of flow).

The earth of a `section_ditch` is the corridor's own surface, so it has only its `flow` and its arrows.

## Cross-section

`corridor.section` has a `drainage` list beside `structures` and `cables`: for each node or link the section cuts, its
parts with a closed outline of (offset, height) and a material. A link that lies in the plane of the section is drawn
lengthwise. Parts: `ditch`, `lining`, `channel`, `cover`, `trench`, `filter`, `surround`, `pipe`, `bore`, `shaft`,
`soakaway`, `headwall`.

## What is not here yet

Gradients along a path and a longitudinal section (T-331), sizes from COYPU Designer (T-336, T-337), quantities (T-333), sheets
(T-332), IFC (T-333). Until then both exports name the nodes and the links they leave out, glTF as `gltf.drainage` and IFC
as `ifc.unmapped`, and the quantities list the rows as having no measure.
