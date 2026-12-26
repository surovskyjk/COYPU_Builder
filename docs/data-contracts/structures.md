# Structures: bridges, tunnels, culverts and walls over station ranges (T-195)

ADR 0022 (placement and anchoring) and ADR 0018 (sections, corridors, earthworks). The pure code is
`backend/packages/design/src/coypu_design/structures/`: `schema.py`, `family.py`, `layout.py`, `earthworks.py`,
`mesh.py` and the example catalogue in `catalogue/`. The rows are
`backend/packages/document/src/coypu_document/structure_rows.py`. The commands and reads are
`backend/packages/server/src/coypu_server/structure_*.py`. The wire methods are in
[the protocol reference](../protocol/ipc.md). The client is the addon `client/addons/coypu_structures/`.

A structure stands on one design's track over `[s_from, s_to]`, in absolute metres. It is built from a family,
named by the SHA-256 of its text, with the family's parameters, some of them overridden by the placement.

## Families: `coypu/structure/1`

A family is a definition in the restricted YAML of [the definition language](definition-language.md), with its
caps (1 MiB, 25 000 nodes, no anchors, aliases, merge keys or tags). Its identity is the SHA-256 of its UTF-8
bytes. A project keeps the text of every family one of its structures names in the `definition` table, of kind
`structure`, so a project opens without any catalogue.

| Field | Value |
|---|---|
| `schema` | `coypu/structure/1` |
| `name` | `^[a-z_][a-z0-9_]{0,63}$` |
| `description` | one sentence |
| `kind` | `bridge`, `tunnel`, `culvert` or `wall` |
| `modes` | the modes the family serves (`heavy_rail`, `light_rail_tram`, `trolleybus`, `road_service`) |
| `parameters` | the kind's parameters below, each a plain SI number: metres, degrees for the skew |

Each kind needs these parameters and shapes. A placement may override any parameter, and the same rules apply.

| Kind | Parameters | Shapes |
|---|---|---|
| `bridge` | `max_span_m` > 0; `abutment_length_m`, `foundation_depth_m` (below the ground), `formation_depth_m` (top of rail to the formation on the deck), each ≥ 0; optional `max_spans`, a whole number ≥ 1; optional `deck_left_m` and `deck_right_m` > 0, how far the placed deck reaches left and right of the axis (its points on that side scaled across, T-252) | `deck`: a closed polyline `(y, z)` relative to the formation at the axis, whose lowest point is the soffit; `pier`: `width_m` along the track, `length_m` across it |
| `tunnel` | `portal_length_m`, `cover_m` (the ground needed above the crown), each ≥ 0 | `profile`: a closed polyline `(y, z)` relative to the top of rail, whose highest point is the crown |
| `culvert` | `skew_deg` in −60…60 (the angle of its centre line from square across the track); `extension_m` ≥ 0 (beyond each embankment toe) | `opening`: `shape: box` with `width_m` and `height_m`, or `shape: pipe` with `diameter_m` |
| `wall` | `side` 1 (left) or −1 (right); `freeboard_m` ≥ 0 (above the retained ground); `thickness_m` > 0 | none |

A refused family, parameter or placement is a `StructureError` with a stable key and the raw values its
sentence names (ADR 0019): `structure.definition`, `structure.not_text`, `structure.parameter_missing`,
`structure.unknown_parameter`, `structure.parameter`, `structure.shape_missing`, `structure.shape`.

### Forms (T-257)

An optional `form` names how a kind is built; without one a family takes its kind's first form, and the table
above is that form's. A form outside its kind's is refused with `structure.form`.

| Kind | Forms | Parameters of the other forms | Shapes |
|---|---|---|---|
| `bridge` | `bridge` | | as above |
| `tunnel` | `bored`, `cut_and_cover` | `cut_and_cover`: `portal_length_m`, `cover_m`, `floor_depth_m` (top of rail to the inside floor) ≥ 0; `inner_width_m`, `inner_height_m`, `wall_thickness_m`, `roof_thickness_m`, `floor_thickness_m` > 0 | `cut_and_cover`: none, the box is its parameters |
| `culvert` | `culvert`, `underpass` | `underpass`: `skew_deg` and `extension_m` as a culvert's; `clear_width_m`, `clear_height_m`, `wall_thickness_m`, `deck_thickness_m`, `floor_thickness_m` > 0; `formation_depth_m` (top of rail to the deck's top) ≥ 0 | `underpass`: none |
| `wall` | `retaining`, `noise` | `noise`: `side`; `offset_m` (from the axis), `height_m`, `thickness_m`, `post_spacing_m`, `post_width_m`, each > 0 | none |

Optional portals: a `bored` or `cut_and_cover` tunnel may give `headwall_width_m`, `headwall_height_m` and
`headwall_thickness_m` (> 0, all three or none, else `structure.parameter_missing`), and with them
`wing_length_m` ≥ 0 and `wing_splay_deg` in 0…80. An `underpass` may give the two wing values. The family's
parameters are listed by name.

Optional lining (T-269): a `bored` tunnel may give `lining_thickness_m` (> 0, else `structure.parameter`). Its
lining is then the profile's face and the face offset outwards by the thickness, each edge moved out and the
moved edges meeting at their mitres (`family.lining_rings`). The mesh sweeps the ring and closes it at both
ends, the IFC lining is that solid, the plan's lines are the outer face's extent across the track, and the
quantities give `structure.tunnel.lining`, a volume: the ring's area times the lining's length (the crown's
stations, from headwall to headwall where there are headwalls). Without the field the lining is the face,
as before, and has no volume.

### The example catalogue

The seven families in `catalogue/` are examples. Their values are round numbers made up for the files, not
taken from any standard or rule book, and each file opens with a header that says so:
`bridge_beam_spans_max30`, `bridge_frame_single_span`, `tunnel_single_track`, `tunnel_double_track`,
`culvert_box_2x2`, `culvert_pipe_1_2` and `retaining_wall_l`. A family a project holds in its `definition`
table, under another hash, is listed beside them.

T-257 adds four, made up the same way: `noise_wall_3m` (wall, `noise`), `cut_and_cover_box` (tunnel,
`cut_and_cover`), `underpass_box_single_track` and `underpass_box_road` (culvert, `underpass`). The two bored
tunnels gain headwalls and wing walls. T-269 adds `tunnel_single_track_lined`: `tunnel_single_track` with a
lining 0.5 m thick.

### Import (T-257)

`catalogue.import` takes a family's text when it opens with `schema: coypu/structure/1`. The text is checked
as a catalogue family is; a refusal carries its `StructureError` key. The text goes into the `definition`
table, kind `structure`, as one history entry, and the reply's `definition` is `structure`. The same text
twice adds nothing. `structure.list` lists it with `source: project`, and the Structure tool lists those
families under "Imported". A family may share a built-in's name: its hash tells them apart.

## Layout

`layout(family, params, alignment, ground, s_from, s_to, toes=, sections=)` is pure. Every position is the
backend's: the client draws it and computes none of it.

- **Bridge.** The abutments are `[s_from, s_from + abutment]` and `[s_to − abutment, s_to]`. Between them the
  spans are equal and as few as fit `max_span_m` (`span_stations`: equal to 1e-9). A pier stands at each inner
  span boundary, none at an abutment. Its top is the soffit (rail − `formation_depth_m` − the deck's depth),
  and its foot is the ground there minus `foundation_depth_m`. A pier with no ground under it has no foot and
  is reported with `structure.no_ground`. While a terrain of the project is not available no ground is known at
  all, and the layout's first warning is `ground.terrain_not_available` (T-317). `max_spans` refuses a range that needs more spans
  (`structure.too_long`).
- **Tunnel.** The portals are `portal_length_m` at each end. Wherever the ground lies less than `cover_m` above
  the crown, the layout warns `structure.low_cover` over that run of stations, with the run's ends as its
  arguments.
- **Culvert.** Its centre line crosses the track at `s_from`, turned by the skew. It reaches the embankment's
  toes on the corridor's section there, plus `extension_m` beyond each. Its length is reported. Without a built
  corridor it warns `structure.no_corridor`.
- **Wall.** One row per corridor section in the range: the station, the offset of the formation edge, and the
  wall from the lower of the edge and the ground up to the higher plus `freeboard_m`.
- **Noise wall (T-257).** One row per corridor section in the range: its face at `side × offset_m`, its foot
  on the section's earthwork surface there (the formation, a slope or the ground), its top `height_m` above.
  Without a built corridor the foot is the top of rail and the layout warns `structure.no_corridor`. Its posts
  stand at equal spacing, as many spans as `post_spacing_m` needs, a post at each end (`posts`: station, foot,
  top).
- **Portals (T-257).** A tunnel with headwalls reports them (`headwalls`: the station and the outward
  direction, −1 at `s_from`, 1 at `s_to`). Each headwall frames the opening, `headwall_thickness_m` thick
  outward from the tunnel's end, and its wing walls run back from its outer corners, splayed by
  `wing_splay_deg`.
- **Wing walls (T-269).** The layout gives each wing wall, a tunnel's and an underpass's, as its footprint in
  plan (`wings`, each `WingWall`: its mesh name `wing.<end>.<side>`, its side `L` or `R`, the centre (E, N),
  the unit direction it runs in, its half length and half thickness, and its foot and top heights). The mesh
  builds each wing's box from it, and a cross-section cuts it where the section's line crosses it.
- **Cut-and-cover (T-257).** The crown is the top of the roof: top of rail − `floor_depth_m` +
  `inner_height_m` + `roof_thickness_m`. The cover check uses it. The **backfill** (`backfill_m3`) is the
  outer width (`inner_width_m` + 2 × `wall_thickness_m`) times the area between the crown and the ground over
  the cleared range, by the trapezoid rule on a 1 m grid, the ground below the crown counting 0. The
  quantities list it as `structure.tunnel.backfill` (a volume).
- **Underpass (T-257).** It crosses as a culvert does, with its checks and warnings. Its deck's top lies
  `formation_depth_m` under the top of rail, and the floor of its opening `deck_thickness_m` +
  `clear_height_m` under that. Its parts are the deck, two walls, the floor and the wing walls at each face.

A range must lie on the track (`structure.station_range`) and be longer than the two abutments or portals
(`structure.too_short`).

## Earthworks (contract 3)

- **A bridge or a tunnel** clears the corridor's earthworks over its cleared range: `[s_from + abutment,
  s_to − abutment]` for a bridge, the range minus its portals for a tunnel. A section strictly inside the
  cleared range is flagged 32 (`structure`, [sections](sections.md)): its areas are 0 and the ground stays.
  Volumes skip a pair with a flag-32 section, as they skip flag 1, and report the runs as `structure_spans`.
  The sweep puts a key station at each end of a cleared range.
- **Abutments and portals** keep their earthworks.
- **A culvert** leaves the earthworks as they are and reports its own length.
- **A wall** replaces the slope on its side by a vertical face over its range: the daylight ends at the
  formation edge's offset, at the ground's height. The volume uses that walled section. A noise wall (T-257)
  leaves the earthworks as they are.
- `alignment.ground_profile` applies the same: a station inside a cleared range is flag 32 with zero areas.

## Storage

A structure is a design row (ADR 0014 §5): an `entity` row of kind `structure` in a variant, with a lineage and
a status. Its `data` is canonical JSON (sorted keys, no NaN):

| Member | Value |
|---|---|
| `guid` | the structure's GUID |
| `name` | its name |
| `alignment_id` | the design it stands on, in the same variant |
| `s_from`, `s_to` | the range, absolute metres |
| `family` | the SHA-256 of the family's text, or null |
| `parameters` | the overrides of the family's parameters |
| `model` | the SHA-256 of an imported model (T-192), or null. It is stored and read back; until T-192 a placement with a model is refused with `structure.model_not_available` |
| `flags` | the keys of what is wrong with it: `structure.station_outside`, `structure.alignment_missing` |

The project file check refuses a structure whose family hash is not in the `definition` table.

## Follow (contract 4, ADR 0022 §6)

A design edit (`design.edit`, `design.set_spacing_rule`, a CSV import onto a design) runs these steps, in this
order, in one revision:

1. the derived tracks regenerate;
2. the section regions follow;
3. the rows are stored;
4. the placed objects follow (T-191), and the structures follow next to them;
5. the revision commits;
6. the corridor's span rebuild gets each moved structure's old and new range, so the sweep rebuilds them;
7. the live checks run.

A structure's ends are remapped through the edit's span: an end before the span stays, an end inside it moves
in proportion, and an end after it moves by the span's change of length. A range that leaves the track is
flagged `structure.station_outside` and kept; a change that puts it back on the track clears the flag. Deleting
a design flags its structures `structure.alignment_missing`, in the same change. A flagged structure is neither
drawn nor applied to the earthworks.

The junction commands (`junction.place`, `junction.set`, `junction.delete`) run the same follow after they
solve their junctions (integration 8). A regenerated leg and a carried continuation each change as one span
over their whole length, so a structure on a leg that a new family shortens moves in proportion and stays on
the leg. A leg dropped with its junction flags its structures `structure.alignment_missing`. The replies carry
`spans` and the live checks, as a design edit's do.

## Profile and bands (contract 5)

- `alignment.ground_profile` returns `structures`: for each structure on the design, its kind, name, range and
  cleared range, and the lines the profile draws: the deck `soffit` as `(station, height)` points, the `piers`
  (`station`, `top_h`, `bottom_h`, `ground_h`), the `abutments`, the tunnel's `portals` and `crown`, its
  `low_cover` runs, and the wall's `wall_top`.
- `alignment.bands` returns `structures`: `id`, `kind`, `name`, `s0`, `s1` and `flags` for each structure in its
  range. The client's bands strip draws them as the Structures row.
- The profile draws the soffit and the crown as lines, each pier as a vertical from its top to its foot (to the
  ground when it has no foot), and leaves the earthworks unshaded where a structure clears them.

## Meshes

`structure.mesh` and `structure.preview` send a mesh as three blobs: `vertices` and `normals` (`<f4`, n × 3) and
`indices` (`<i4`). The vertices are in Godot axes, relative to `mesh.origin`, a 512 m tile corner relative to
the Project Base Point, and the triangles are wound clockwise seen from outside, Godot's front face.
`structure.preview` is coalesced: one runs at a time, a newer request supersedes an older one, and a range the
family cannot take answers with its key and sentence instead of a mesh.

T-257: a noise wall's mesh is its panel and its posts; a tunnel's adds its headwalls and wing walls; a
cut-and-cover box is its roof, floor and two walls over the cleared range; an underpass is its deck, walls,
floor and wing walls along its centre line.

## Authoring from the app (T-257)

- `structure.list`'s families carry `form` and `specs`: per parameter its `name`, `default`, `unit` (`m`,
  `deg` or empty), `low` and `high` (null where open), `strict` (the lower bound excluded), `whole` and
  `choices`. The Structure tool's card shows them before the clicks.
- `structure.preview` and `structure.place` carry `parameters`: the values that differ from the family's. A
  wall whose side the user left to the click gets the side of the track the first click lands on, left (1) or
  right (−1) of the track's direction.
- The Inspector's Edit sends `structure.set` with the range (snapped to the whole metre) and all the overrides,
  one history entry; the edit's ghost is `structure.preview`.
- `structure.get`'s layout carries `headwalls` and `posts` (their stations) and `backfill_m3` (null but for a
  cut-and-cover box).

## Drawings and IFC (T-257)

- The plan draws a noise wall's line and posts (`noise_wall`), a portal's headwall and wing walls (`portal`),
  a cut-and-cover box's outer lines (`box`) and an underpass's outline and wings (`box`). A cross-section cuts
  a noise wall, a cut-and-cover box (its outer and inner outline), a portal's headwall seen in its approach,
  and an underpass's deck and floor. The two neutral styles have the layers `structure.noise_wall`,
  `structure.portal` and `structure.box`.
- A part a style hatches that is thinner on paper than its `solid_fill_below_mm` is filled solid in its pen's
  colour (T-269, [drawings](drawings.md)): at 1:500 a noise wall's 0.2 m footprint is solid, at 1:50 hatched.
- The parts the app's cross-section draws of each structure, a portal's headwall and wing walls, a culvert's
  barrel and a lined tunnel's ring among them, are listed under `corridor.section` in
  [sections](sections.md) (T-262, T-269).
- IFC 4.3 (ADR 0024): a noise wall is an `IfcWall` `USERDEFINED`, object type `NOISEBARRIER`, in the railway
  part. A headwall and a wing wall are `IfcWall` `USERDEFINED` (`HEADWALL`, `WINGWALL`). A cut-and-cover box is
  an `IfcSlab` `ROOF`, an `IfcSlab` `BASESLAB` and two `IfcWall` `SOLIDWALL` under its tunnel's facility. An
  underpass is an `IfcBridge` with a deck `IfcSlab`, `IfcWall` `SOLIDWALL` walls, a `BASESLAB` floor and
  `WINGWALL` wings.
